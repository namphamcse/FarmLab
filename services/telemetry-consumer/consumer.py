"""RabbitMQ ``farm.events.persist`` consumer loop (Step 8, owner: F3).

Strict processing pipeline per message:
1. Receive AMQP message from ``farm.events.persist`` (``prefetch_count=20``).
2. Validate against Shared Contracts & persist/commit PostgreSQL in a worker
   thread (``asyncio.to_thread``), deduplicating by ``event_id``.
3. Publish realtime envelope onto ``farm.realtime`` (even on ``event_id`` replay
   so un-ACKed redeliveries still reach WebSocket clients).
4. Wait for RabbitMQ Publisher Confirm on ``farm.realtime``.
5. ``ACK`` the source ``farm.events.persist`` message.

Error handling (no DLQ per MVP contract):
- ``PoisonMessageError`` (invalid schema or permanent DB constraint): log full
  raw payload + reason and ``reject(requeue=False)``.
- ``TransientConsumerError`` / ``RealtimePublishError`` (DB or broker down):
  exponential backoff (``1s -> 30s``) without ACK, then ``nack(requeue=True)``.
"""

from __future__ import annotations

import asyncio
import logging

from aio_pika.abc import (
    AbstractChannel,
    AbstractIncomingMessage,
    AbstractQueue,
    AbstractRobustConnection,
)
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session, sessionmaker

from farmlab_shared.messaging import CommandPublisher, connect_with_retry, declare_all
from handlers import PoisonMessageError, TransientConsumerError, process_message_sync
from realtime_publisher import RealtimePublisher, RealtimePublishError
from settings import ConsumerSettings
from sweeper import WorkerOfflineSweeper

logger = logging.getLogger(__name__)


async def wait_for_postgres(
    engine: Engine,
    *,
    stop_event: asyncio.Event,
    initial_delay: float = 1.0,
    max_delay: float = 30.0,
) -> None:
    """Ping PostgreSQL with exponential backoff until ready or ``stop_event`` is set."""

    delay = initial_delay
    attempt = 0

    def _ping() -> None:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))

    while not stop_event.is_set():
        attempt += 1
        try:
            await asyncio.to_thread(_ping)
            logger.info("PostgreSQL connection verified on attempt %d.", attempt)
            return
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.warning(
                "PostgreSQL not ready on attempt %d (%s); retrying in %.1fs",
                attempt,
                exc,
                delay,
            )
            try:
                await asyncio.wait_for(stop_event.wait(), timeout=delay)
                return
            except TimeoutError:
                delay = min(delay * 2.0, max_delay)


class TelemetryConsumerRunner:
    """Coordinates AMQP event consumption, DB persistence, realtime fanout and offline sweeper."""

    def __init__(
        self,
        *,
        settings: ConsumerSettings,
        engine: Engine,
        session_factory: sessionmaker[Session],
        sweeper: WorkerOfflineSweeper,
    ) -> None:
        self._settings = settings
        self._engine = engine
        self._session_factory = session_factory
        self._sweeper = sweeper

        self._connection: AbstractRobustConnection | None = None
        self._consume_channel: AbstractChannel | None = None
        self._persist_queue: AbstractQueue | None = None
        self._consumer_tag: str | None = None
        self._realtime_publisher: RealtimePublisher | None = None
        self._command_publisher: CommandPublisher | None = None
        self._transient_delay = settings.retry_initial_delay_seconds

    async def start(self, stop_event: asyncio.Event) -> None:
        """Connect to PostgreSQL & RabbitMQ, start sweeper and begin consuming events."""

        await wait_for_postgres(
            self._engine,
            stop_event=stop_event,
            initial_delay=self._settings.retry_initial_delay_seconds,
            max_delay=self._settings.retry_max_delay_seconds,
        )
        if stop_event.is_set():
            return

        self._connection = await connect_with_retry(
            self._settings.amqp_url,
            max_attempts=None,
            initial_delay=self._settings.retry_initial_delay_seconds,
            max_delay=self._settings.retry_max_delay_seconds,
            stop_event=stop_event,
        )

        self._realtime_publisher = RealtimePublisher(self._connection)
        await self._realtime_publisher.start()
        self._sweeper.set_realtime_publisher(self._realtime_publisher.publish)
        if self._settings.auto_failover_enabled:
            self._command_publisher = CommandPublisher(self._settings.amqp_url)
            await self._command_publisher.start(max_attempts=3)
            self._sweeper.set_command_publisher(
                lambda worker_id, envelope: self._command_publisher.publish_command(
                    worker_id=worker_id, command=envelope
                )
            )
            logger.info("AUTO_FAILOVER_ENABLED=true; sweeper will migrate worker_lost runs.")

        self._consume_channel = await self._connection.channel()
        await self._consume_channel.set_qos(prefetch_count=self._settings.prefetch_count)
        topology = await declare_all(self._consume_channel)
        self._persist_queue = topology.events_persist_queue

        self._sweeper.start(stop_event)
        self._consumer_tag = await self._persist_queue.consume(
            lambda msg: self._handle_message(msg, stop_event),
            no_ack=False,
        )
        logger.info(
            "Telemetry Consumer listening on %s (prefetch=%d)",
            self._persist_queue.name,
            self._settings.prefetch_count,
        )

    async def _handle_message(
        self,
        message: AbstractIncomingMessage,
        stop_event: asyncio.Event,
    ) -> None:
        raw_body = bytes(message.body)
        routing_key = message.routing_key

        try:
            # Steps 1-3: Validate contract + Persist & Commit PostgreSQL (with event_id dedup)
            result = await asyncio.to_thread(
                process_message_sync,
                self._session_factory,
                routing_key=routing_key,
                raw_body=raw_body,
                heartbeat_tracker=self._sweeper,
            )

            # Steps 4-5: Publish to farm.realtime and await Publisher Confirm
            assert self._realtime_publisher is not None
            await self._realtime_publisher.publish(result.realtime_envelope)

            # Step 6: ACK source message only after DB commit AND realtime confirm
            await message.ack()
            self._transient_delay = self._settings.retry_initial_delay_seconds

        except PoisonMessageError as exc:
            raw_text = raw_body.decode("utf-8", errors="replace")
            logger.error(
                "Rejecting poison message from farm.events.persist "
                "(routing_key=%r, reason=%s, payload=%s)",
                routing_key,
                exc,
                raw_text,
            )
            await message.reject(requeue=False)

        except asyncio.CancelledError:
            raise

        except (TransientConsumerError, RealtimePublishError, Exception) as exc:
            delay = self._transient_delay
            self._transient_delay = min(
                self._transient_delay * 2.0,
                self._settings.retry_max_delay_seconds,
            )
            logger.warning(
                "Transient error processing message (routing_key=%r, error=%s); "
                "requeueing after %.1fs backoff",
                routing_key,
                exc,
                delay,
            )
            try:
                await asyncio.wait_for(stop_event.wait(), timeout=delay)
            except TimeoutError:
                pass
            if not message.processed:
                await message.nack(requeue=True)

    async def close(self) -> None:
        """Cancel queue consumption and close RabbitMQ/PostgreSQL resources."""

        if self._persist_queue is not None and self._consumer_tag is not None:
            try:
                await self._persist_queue.cancel(self._consumer_tag)
            except Exception:
                pass
            self._consumer_tag = None

        if self._realtime_publisher is not None:
            await self._realtime_publisher.close()
            self._realtime_publisher = None

        if self._command_publisher is not None:
            await self._command_publisher.close()
            self._command_publisher = None

        if self._consume_channel is not None and not self._consume_channel.is_closed:
            try:
                await self._consume_channel.close()
            except Exception:
                pass
            self._consume_channel = None

        if self._connection is not None and not self._connection.is_closed:
            try:
                await self._connection.close()
            except Exception:
                pass
            self._connection = None

        await asyncio.to_thread(self._engine.dispose)
