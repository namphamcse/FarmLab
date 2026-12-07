"""RabbitMQ transport layer for the Simulation Worker (owner: F3).

Separates AMQP connection, queue consumption and confirmed persistent
publishing from ``SimulationSession`` and ``EngineAdapter``.
"""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import Awaitable, Callable
from typing import Any

import aio_pika
from aio_pika.abc import (
    AbstractChannel,
    AbstractExchange,
    AbstractIncomingMessage,
    AbstractQueue,
    AbstractRobustConnection,
)

from farmlab_shared.messaging import (
    HEARTBEAT_ROUTING_KEY,
    TELEMETRY_ROUTING_KEY,
    connect_with_retry,
    declare_all,
    event_routing_key,
    serialize_json,
    validate_worker_id,
)

logger = logging.getLogger(__name__)

CommandHandlerFn = Callable[[dict[str, Any]], Awaitable[None]]


class TransportPublishError(RuntimeError):
    """Raised when the Worker fails to publish an event/telemetry message."""


class WorkerTransport:
    """Manages ``farm.commands.<worker_id>`` consumption and ``farm.events`` publishing."""

    def __init__(self, *, amqp_url: str, worker_id: str) -> None:
        self._amqp_url = amqp_url
        self._worker_id = validate_worker_id(worker_id)
        self._connection: AbstractRobustConnection | None = None
        self._consume_channel: AbstractChannel | None = None
        self._publish_channel: AbstractChannel | None = None
        self._events_exchange: AbstractExchange | None = None
        self._worker_queue: AbstractQueue | None = None
        self._consumer_tag: str | None = None
        self._publish_lock = asyncio.Lock()

    @property
    def worker_id(self) -> str:
        return self._worker_id

    async def connect(self, *, stop_event: asyncio.Event | None = None) -> None:
        """Connect to RabbitMQ with retry/backoff and declare idempotent topology."""

        self._connection = await connect_with_retry(
            self._amqp_url,
            max_attempts=None,
            initial_delay=1.0,
            max_delay=30.0,
            stop_event=stop_event,
        )
        self._consume_channel = await self._connection.channel()
        await self._consume_channel.set_qos(prefetch_count=10)

        topology = await declare_all(self._consume_channel, worker_ids=[self._worker_id])
        self._worker_queue = topology.worker_queues[self._worker_id]

        self._publish_channel = await self._connection.channel(publisher_confirms=True)
        pub_topology = await declare_all(self._publish_channel)
        self._events_exchange = pub_topology.events_exchange

        logger.info(
            "WorkerTransport connected (worker_id=%s, queue=%s)",
            self._worker_id,
            self._worker_queue.name,
        )

    async def _ensure_publish_exchange(self) -> AbstractExchange:
        if (
            self._connection is None
            or self._connection.is_closed
            or self._publish_channel is None
            or self._publish_channel.is_closed
            or self._events_exchange is None
        ):
            if self._connection is None or self._connection.is_closed:
                raise TransportPublishError("RabbitMQ connection is closed.")
            self._publish_channel = await self._connection.channel(publisher_confirms=True)
            pub_topology = await declare_all(self._publish_channel)
            self._events_exchange = pub_topology.events_exchange
        return self._events_exchange

    async def _publish_to_events(
        self,
        *,
        routing_key: str,
        payload: dict[str, Any],
    ) -> None:
        event_id = str(payload.get("event_id", ""))
        message = aio_pika.Message(
            body=serialize_json(payload),
            content_type="application/json",
            delivery_mode=aio_pika.DeliveryMode.PERSISTENT,
            message_id=event_id,
        )
        async with self._publish_lock:
            try:
                exchange = await self._ensure_publish_exchange()
                await exchange.publish(message, routing_key=routing_key, timeout=10.0)
            except Exception as exc:
                self._publish_channel = None
                self._events_exchange = None
                raise TransportPublishError(
                    f"Failed publishing to farm.events ({routing_key}): {exc}"
                ) from exc

    async def publish_telemetry(self, payload: dict[str, Any]) -> None:
        """Publish a persistent telemetry payload (``routing_key='telemetry'``)."""

        await self._publish_to_events(routing_key=TELEMETRY_ROUTING_KEY, payload=payload)

    async def publish_domain_event(self, payload: dict[str, Any]) -> None:
        """Publish a persistent domain event (``routing_key='event.<type>'``)."""

        event_type = str(payload["type"])
        await self._publish_to_events(
            routing_key=event_routing_key(event_type),
            payload=payload,
        )

    async def publish_heartbeat(self, payload: dict[str, Any]) -> None:
        """Publish a persistent Worker heartbeat (``routing_key='worker.heartbeat'``)."""

        await self._publish_to_events(routing_key=HEARTBEAT_ROUTING_KEY, payload=payload)

    async def start_consuming(self, handler: CommandHandlerFn) -> None:
        """Begin consuming commands from ``farm.commands.<worker_id>``."""

        if self._worker_queue is None:
            raise RuntimeError("WorkerTransport.connect() must be called before start_consuming().")

        async def _on_message(message: AbstractIncomingMessage) -> None:
            raw_text = message.body.decode("utf-8", errors="replace")
            try:
                parsed = json.loads(message.body.decode("utf-8"))
                if not isinstance(parsed, dict):
                    raise ValueError("Command payload root must be a JSON object.")
            except Exception as exc:
                logger.error(
                    "Rejecting malformed command on %s (reason=%s, payload=%s)",
                    self._worker_id,
                    exc,
                    raw_text,
                )
                await message.reject(requeue=False)
                return

            try:
                await handler(parsed)
                await message.ack()
            except TransportPublishError as exc:
                logger.warning(
                    "Transient publish failure while handling command %s; requeueing: %s",
                    parsed.get("command_id"),
                    exc,
                )
                await asyncio.sleep(1.0)
                await message.nack(requeue=True)
            except Exception as exc:
                logger.error(
                    "Rejecting unprocessable command on %s (reason=%s, payload=%s)",
                    self._worker_id,
                    exc,
                    raw_text,
                )
                await message.reject(requeue=False)

        self._consumer_tag = await self._worker_queue.consume(_on_message, no_ack=False)

    async def stop_consuming(self) -> None:
        """Cancel command queue consumption before shutting down sessions."""

        if self._worker_queue is not None and self._consumer_tag is not None:
            try:
                await self._worker_queue.cancel(self._consumer_tag)
            except Exception as exc:
                logger.debug("Ignoring error cancelling consumer tag: %s", exc)
            self._consumer_tag = None

    async def close(self) -> None:
        """Close channels and broker connection gracefully."""

        await self.stop_consuming()
        for channel in (self._consume_channel, self._publish_channel):
            if channel is not None and not channel.is_closed:
                try:
                    await channel.close()
                except Exception:
                    pass
        if self._connection is not None and not self._connection.is_closed:
            try:
                await self._connection.close()
            except Exception:
                pass
        self._consume_channel = None
        self._publish_channel = None
        self._events_exchange = None
        self._worker_queue = None
        self._connection = None
