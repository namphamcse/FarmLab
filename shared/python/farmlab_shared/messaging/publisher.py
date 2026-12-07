"""Shared RabbitMQ publishers with persistent delivery and publisher confirms."""

from __future__ import annotations

import asyncio
import logging
from typing import Any

import aio_pika
from aio_pika.abc import AbstractChannel, AbstractExchange, AbstractRobustConnection
from aio_pika.exceptions import DeliveryError

from farmlab_shared.messaging.envelopes import serialize_json
from farmlab_shared.messaging.topology import (
    COMMANDS_EXCHANGE,
    EVENTS_EXCHANGE,
    REALTIME_EXCHANGE,
    declare_commands_exchange,
    declare_events_exchange,
    declare_realtime_exchange,
    validate_worker_id,
)

logger = logging.getLogger(__name__)


class PublishError(RuntimeError):
    """Base error raised when publishing to RabbitMQ fails."""


class BrokerUnavailableError(PublishError):
    """Raised when the RabbitMQ connection or channel is unavailable."""


class UnroutableCommandError(PublishError):
    """Raised when ``farm.commands`` returns a mandatory command message."""


async def connect_with_retry(
    amqp_url: str,
    *,
    max_attempts: int | None = None,
    initial_delay: float = 1.0,
    max_delay: float = 30.0,
    stop_event: asyncio.Event | None = None,
) -> AbstractRobustConnection:
    """Connect to RabbitMQ with exponential backoff.

    If ``max_attempts`` is ``None``, retries until connected or ``stop_event``
    is set.
    """

    attempt = 0
    delay = initial_delay
    while True:
        attempt += 1
        try:
            return await aio_pika.connect_robust(amqp_url)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            if max_attempts is not None and attempt >= max_attempts:
                raise BrokerUnavailableError(
                    f"Failed to connect to RabbitMQ after {attempt} attempts: {exc}"
                ) from exc
            if stop_event is not None and stop_event.is_set():
                raise BrokerUnavailableError("Stopped while connecting to RabbitMQ") from exc
            logger.warning(
                "RabbitMQ connection attempt %s failed (%s); retrying in %.1fs",
                attempt,
                exc,
                delay,
            )
            if stop_event is not None:
                try:
                    await asyncio.wait_for(stop_event.wait(), timeout=delay)
                    raise BrokerUnavailableError("Stopped while waiting to reconnect to RabbitMQ")
                except TimeoutError:
                    pass
            else:
                await asyncio.sleep(delay)
            delay = min(delay * 2.0, max_delay)


class CommandPublisher:
    """Shared publisher for ``farm.commands`` used by both F3 lifecycle and F2 actions.

    Uses ``delivery_mode=PERSISTENT``, ``publisher_confirms=True`` and
    ``mandatory=True`` (with ``on_return_raises=True``) so unroutable commands
    or broker NACKs fail loudly instead of silently dropping messages.
    """

    def __init__(self, amqp_url: str) -> None:
        self._amqp_url = amqp_url
        self._connection: AbstractRobustConnection | None = None
        self._channel: AbstractChannel | None = None
        self._exchange: AbstractExchange | None = None
        self._lock = asyncio.Lock()

    @property
    def is_connected(self) -> bool:
        return (
            self._connection is not None
            and not self._connection.is_closed
            and self._channel is not None
            and not self._channel.is_closed
        )

    async def start(self, *, max_attempts: int = 3) -> None:
        """Open connection/channel and declare ``farm.commands``."""

        async with self._lock:
            await self._ensure_channel_locked(max_attempts=max_attempts)

    async def close(self) -> None:
        """Close the underlying channel and connection."""

        async with self._lock:
            if self._channel is not None and not self._channel.is_closed:
                await self._channel.close()
            if self._connection is not None and not self._connection.is_closed:
                await self._connection.close()
            self._channel = None
            self._exchange = None
            self._connection = None

    async def _ensure_channel_locked(self, *, max_attempts: int = 2) -> AbstractExchange:
        if (
            self._connection is None
            or self._connection.is_closed
            or self._channel is None
            or self._channel.is_closed
            or self._exchange is None
        ):
            if self._connection is None or self._connection.is_closed:
                self._connection = await connect_with_retry(
                    self._amqp_url,
                    max_attempts=max_attempts,
                    initial_delay=0.5,
                    max_delay=2.0,
                )
            self._channel = await self._connection.channel(
                publisher_confirms=True,
                on_return_raises=True,
            )
            self._exchange = await declare_commands_exchange(self._channel)
        return self._exchange

    async def publish_command(
        self,
        *,
        worker_id: str,
        command: dict[str, Any],
    ) -> None:
        """Publish a command envelope to ``farm.commands.<worker_id>``.

        Parameters
        ----------
        worker_id:
            Target Worker ID used as the direct exchange routing key.
        command:
            Command dict conforming to ``command.schema.json``.
        """

        validate_worker_id(worker_id)
        command_id = str(command["command_id"])
        body = serialize_json(command)
        message = aio_pika.Message(
            body=body,
            content_type="application/json",
            delivery_mode=aio_pika.DeliveryMode.PERSISTENT,
            message_id=command_id,
            type=str(command["type"]),
        )

        async with self._lock:
            try:
                exchange = await self._ensure_channel_locked(max_attempts=2)
                await exchange.publish(
                    message,
                    routing_key=worker_id,
                    mandatory=True,
                    timeout=5.0,
                )
            except DeliveryError as exc:
                raise UnroutableCommandError(
                    f"Command {command_id} could not be routed to worker {worker_id!r}: {exc}"
                ) from exc
            except BrokerUnavailableError:
                raise
            except Exception as exc:
                # Reset channel so the next attempt re-establishes cleanly.
                self._channel = None
                self._exchange = None
                raise BrokerUnavailableError(
                    f"Failed to publish command {command_id} to {COMMANDS_EXCHANGE}: {exc}"
                ) from exc


class TopicRealtimePublisher:
    """Helper for publishing persistent messages to ``farm.events`` or ``farm.realtime``."""

    def __init__(self, channel: AbstractChannel) -> None:
        self._channel = channel
        self._events_exchange: AbstractExchange | None = None
        self._realtime_exchange: AbstractExchange | None = None

    async def ensure_exchanges(self) -> None:
        self._events_exchange = await declare_events_exchange(self._channel)
        self._realtime_exchange = await declare_realtime_exchange(self._channel)

    async def publish_event(
        self,
        *,
        routing_key: str,
        payload: dict[str, Any],
        message_id: str | None = None,
    ) -> None:
        if self._events_exchange is None:
            self._events_exchange = await declare_events_exchange(self._channel)
        message = aio_pika.Message(
            body=serialize_json(payload),
            content_type="application/json",
            delivery_mode=aio_pika.DeliveryMode.PERSISTENT,
            message_id=message_id or str(payload.get("event_id", "")),
        )
        await self._events_exchange.publish(message, routing_key=routing_key, timeout=5.0)

    async def publish_realtime(
        self,
        *,
        payload: dict[str, Any],
        message_id: str | None = None,
    ) -> None:
        if self._realtime_exchange is None:
            self._realtime_exchange = await declare_realtime_exchange(self._channel)
        message = aio_pika.Message(
            body=serialize_json(payload),
            content_type="application/json",
            delivery_mode=aio_pika.DeliveryMode.NOT_PERSISTENT,
            message_id=message_id or str(payload.get("event_id", "")),
        )
        await self._realtime_exchange.publish(message, routing_key="", timeout=5.0)
