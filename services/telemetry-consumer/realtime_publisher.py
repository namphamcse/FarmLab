"""Confirmed fanout publisher for ``farm.realtime`` (Step 8, owner: F3).

Exposes ``publish(envelope)`` matching ``sweeper.RealtimePublishFn`` so both
persisted ``farm.events`` messages and ``worker_lost`` sweeper notices are
delivered with publisher confirms over a dedicated channel.
"""

from __future__ import annotations

import asyncio
from typing import Any

import aio_pika
from aio_pika.abc import AbstractChannel, AbstractExchange, AbstractRobustConnection

from farmlab_shared.messaging import declare_realtime_exchange, serialize_json


class RealtimePublishError(RuntimeError):
    """Raised when publishing to ``farm.realtime`` fails or is not confirmed."""


class RealtimePublisher:
    """Publishes realtime update envelopes onto ``farm.realtime`` with confirms."""

    def __init__(self, connection: AbstractRobustConnection) -> None:
        self._connection = connection
        self._channel: AbstractChannel | None = None
        self._exchange: AbstractExchange | None = None
        self._lock = asyncio.Lock()

    async def start(self) -> None:
        """Open the confirmed publish channel and declare ``farm.realtime``."""

        async with self._lock:
            await self._ensure_exchange_locked()

    async def _ensure_exchange_locked(self) -> AbstractExchange:
        if self._connection.is_closed:
            raise RealtimePublishError("RabbitMQ connection is closed.")
        if (
            self._channel is None
            or self._channel.is_closed
            or self._exchange is None
        ):
            self._channel = await self._connection.channel(publisher_confirms=True)
            self._exchange = await declare_realtime_exchange(self._channel)
        return self._exchange

    async def publish(self, envelope: dict[str, Any]) -> None:
        """Publish a realtime envelope and await broker confirmation."""

        event_id = str(envelope.get("event_id", ""))
        message = aio_pika.Message(
            body=serialize_json(envelope),
            content_type="application/json",
            delivery_mode=aio_pika.DeliveryMode.NOT_PERSISTENT,
            message_id=event_id,
        )
        async with self._lock:
            try:
                exchange = await self._ensure_exchange_locked()
                await exchange.publish(message, routing_key="", timeout=10.0)
            except Exception as exc:
                self._channel = None
                self._exchange = None
                raise RealtimePublishError(
                    f"Failed to publish event {event_id} to farm.realtime: {exc}"
                ) from exc

    async def close(self) -> None:
        async with self._lock:
            if self._channel is not None and not self._channel.is_closed:
                try:
                    await self._channel.close()
                except Exception:
                    pass
            self._channel = None
            self._exchange = None
