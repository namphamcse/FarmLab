"""Periodic Worker heartbeat publisher (every 5 seconds, owner: F3)."""

from __future__ import annotations

import asyncio
import logging
import uuid
from collections.abc import Callable
from typing import Any, Protocol

from farmlab_shared.messaging import utc_now_iso

logger = logging.getLogger(__name__)


class HeartbeatSink(Protocol):
    async def publish_heartbeat(self, payload: dict[str, Any]) -> None: ...


class HeartbeatPublisher:
    """Emits ``WORKER_HEARTBEAT`` messages containing ``active_simulation_ids``."""

    def __init__(
        self,
        *,
        worker_id: str,
        sink: HeartbeatSink,
        get_active_simulation_ids: Callable[[], list[str]],
        interval_seconds: float = 5.0,
    ) -> None:
        self._worker_id = worker_id
        self._sink = sink
        self._get_active_simulation_ids = get_active_simulation_ids
        self._interval_seconds = interval_seconds
        self._task: asyncio.Task[None] | None = None

    def build_heartbeat_payload(self) -> dict[str, Any]:
        return {
            "event_id": str(uuid.uuid4()),
            "type": "WORKER_HEARTBEAT",
            "worker_id": self._worker_id,
            "occurred_at": utc_now_iso(),
            "payload": {
                "active_simulation_ids": self._get_active_simulation_ids(),
            },
        }

    async def send_once(self) -> None:
        """Publish a single heartbeat immediately."""

        await self._sink.publish_heartbeat(self.build_heartbeat_payload())

    async def run(self, stop_event: asyncio.Event) -> None:
        """Send an initial heartbeat immediately, then repeat every ``interval_seconds``."""

        logger.info(
            "HeartbeatPublisher started for %s (interval=%.1fs)",
            self._worker_id,
            self._interval_seconds,
        )
        while not stop_event.is_set():
            try:
                await self.send_once()
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.warning("Heartbeat publish failed on %s: %s", self._worker_id, exc)

            try:
                await asyncio.wait_for(stop_event.wait(), timeout=self._interval_seconds)
            except TimeoutError:
                continue

        logger.info("HeartbeatPublisher stopped for %s", self._worker_id)

    def start(self, stop_event: asyncio.Event) -> asyncio.Task[None]:
        if self._task is None or self._task.done():
            self._task = asyncio.create_task(
                self.run(stop_event),
                name=f"worker-heartbeat-{self._worker_id}",
            )
        return self._task
