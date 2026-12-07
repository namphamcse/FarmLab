"""FastAPI realtime fanout listener and WebSocket subscription hub (Step 9, owner: F3).

Architecture:
- Each API process declares its own server-named ``exclusive=True, auto_delete=True``
  queue bound to ``farm.realtime`` (``fanout``).
- ``RealtimeListener`` maintains an outer reconnect loop with exponential backoff
  so the API process starts cleanly even when RabbitMQ is offline and automatically
  re-binds a fresh exclusive queue if the broker restarts.
- ``RealtimeHub`` maps ``simulation_id`` -> active ``WebSocket`` connections
  protected by an ``asyncio.Lock``, forwarding only envelopes matching the
  subscribed ``simulation_id`` (heartbeats have ``simulation_id=None`` and are
  never forwarded over ``/ws/simulations/{simulation_id}``).
"""

from __future__ import annotations

import asyncio
import json
import logging
from typing import Any

import aio_pika
from fastapi import WebSocket

from farmlab_shared.messaging import declare_realtime_listener_queue

logger = logging.getLogger(__name__)


class RealtimeHub:
    """In-memory per-process registry of WebSocket subscribers keyed by ``simulation_id``."""

    def __init__(self) -> None:
        self._subscribers: dict[str, set[WebSocket]] = {}
        self._lock = asyncio.Lock()

    async def subscribe(self, simulation_id: str, websocket: WebSocket) -> None:
        """Accept ``websocket`` and subscribe it to updates for ``simulation_id``."""

        await websocket.accept()
        async with self._lock:
            self._subscribers.setdefault(simulation_id, set()).add(websocket)

    async def unsubscribe(self, simulation_id: str, websocket: WebSocket) -> None:
        """Remove ``websocket`` from ``simulation_id`` subscribers."""

        async with self._lock:
            clients = self._subscribers.get(simulation_id)
            if clients is not None:
                clients.discard(websocket)
                if not clients:
                    self._subscribers.pop(simulation_id, None)

    async def subscriber_count(self, simulation_id: str) -> int:
        async with self._lock:
            return len(self._subscribers.get(simulation_id, ()))

    async def broadcast(self, envelope: dict[str, Any]) -> None:
        """Forward ``envelope`` exclusively to WebSockets subscribed to its ``simulation_id``."""

        simulation_id = envelope.get("simulation_id")
        if not isinstance(simulation_id, str) or not simulation_id:
            return

        async with self._lock:
            targets = list(self._subscribers.get(simulation_id, ()))

        if not targets:
            return

        stale: list[WebSocket] = []
        for ws in targets:
            try:
                await ws.send_json(envelope)
            except Exception:
                stale.append(ws)

        for ws in stale:
            await self.unsubscribe(simulation_id, ws)

    async def close_all(self) -> None:
        """Close all active WebSocket connections on API shutdown."""

        async with self._lock:
            all_sockets = [
                ws for sockets in self._subscribers.values() for ws in sockets
            ]
            self._subscribers.clear()

        for ws in all_sockets:
            try:
                await ws.close()
            except Exception:
                pass


class RealtimeListener:
    """Background task consuming ``farm.realtime`` into a process-local ``RealtimeHub``."""

    def __init__(
        self,
        *,
        amqp_url: str,
        hub: RealtimeHub,
        initial_backoff_seconds: float = 1.0,
        max_backoff_seconds: float = 30.0,
    ) -> None:
        self._amqp_url = amqp_url
        self._hub = hub
        self._initial_backoff = initial_backoff_seconds
        self._max_backoff = max_backoff_seconds
        self._stop_event = asyncio.Event()
        self._task: asyncio.Task[None] | None = None

    def start(self) -> asyncio.Task[None]:
        """Spawn the non-blocking listener loop on the running event loop."""

        if self._task is None or self._task.done():
            self._stop_event = asyncio.Event()
            self._task = asyncio.create_task(
                self._run_forever(),
                name="api-realtime-listener",
            )
        return self._task

    async def stop(self) -> None:
        """Signal the listener loop to exit and close open WebSockets."""

        self._stop_event.set()
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None
        await self._hub.close_all()

    async def _run_forever(self) -> None:
        delay = self._initial_backoff
        while not self._stop_event.is_set():
            connection = None
            try:
                # Use a plain (non-robust) connection inside our own reconnect loop
                # because exclusive auto-delete server-named queues must be freshly
                # re-declared after every broker disconnect.
                connection = await aio_pika.connect(self._amqp_url)
                async with connection:
                    channel = await connection.channel()
                    queue = await declare_realtime_listener_queue(channel)
                    logger.info(
                        "RealtimeListener bound exclusive queue %s to farm.realtime",
                        queue.name,
                    )
                    delay = self._initial_backoff

                    async with queue.iterator(no_ack=True) as queue_iter:
                        async for message in queue_iter:
                            if self._stop_event.is_set():
                                break
                            try:
                                parsed = json.loads(message.body.decode("utf-8"))
                                if isinstance(parsed, dict):
                                    await self._hub.broadcast(parsed)
                            except Exception as exc:
                                logger.warning(
                                    "Ignoring malformed realtime message: %s",
                                    exc,
                                )
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                if self._stop_event.is_set():
                    break
                logger.warning(
                    "RealtimeListener disconnected (%s); reconnecting in %.1fs",
                    exc,
                    delay,
                )
                try:
                    await asyncio.wait_for(self._stop_event.wait(), timeout=delay)
                    break
                except TimeoutError:
                    delay = min(delay * 2.0, self._max_backoff)
            finally:
                if connection is not None and not connection.is_closed:
                    try:
                        await connection.close()
                    except Exception:
                        pass
