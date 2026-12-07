"""Background sweeper for offline Workers and orphaned runs (Step 4, owner: F3).

Responsibilities:
1. Every ``sweep_interval_seconds`` (default 5s), find Workers whose
   ``last_seen_at`` is older than ``offline_threshold_seconds`` (default 15s,
   evaluated with PostgreSQL ``now()``) and finalize any ``RUNNING``, ``PAUSED``
   or pending-``START`` runs owned by them as ``STOPPED`` with
   ``stop_reason='worker_lost'``.
2. Track the latest ``active_simulation_ids`` reported by each online Worker's
   ``WORKER_HEARTBEAT`` and finalize any ``RUNNING``/``PAUSED`` run missing from
   that report **only when** ``started_at < now() - 15s`` (grace window avoiding
   false positives on newly started simulations).
3. Publish a ``run_update`` realtime notification onto ``farm.realtime`` for
   each finalized simulation run.
"""

from __future__ import annotations

import asyncio
import logging
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from threading import Lock
from typing import Any

from sqlalchemy.orm import Session, sessionmaker

from farmlab_shared.db import session_scope
from farmlab_shared.db.models.runs import SimulationRun
from farmlab_shared.db.repositories import (
    DEFAULT_OFFLINE_THRESHOLD_SECONDS,
    RunRepository,
    WorkerRepository,
)
from farmlab_shared.messaging import build_realtime_envelope, format_utc_iso

logger = logging.getLogger(__name__)

RealtimePublishFn = Callable[[dict[str, Any]], Awaitable[None]]


@dataclass(frozen=True, slots=True)
class FinalizedRunNotice:
    """Summary of a run finalized due to ``worker_lost``."""

    simulation_id: uuid.UUID
    farm_id: uuid.UUID
    worker_id: str | None
    stopped_at_iso: str
    reason: str

    def to_realtime_envelope(self) -> dict[str, Any]:
        event_id = str(uuid.uuid4())
        return build_realtime_envelope(
            event_id=event_id,
            kind="run_update",
            simulation_id=str(self.simulation_id),
            routing_key="event.SIMULATION_STATUS_CHANGED",
            data={
                "event_id": event_id,
                "type": "SIMULATION_STATUS_CHANGED",
                "simulation_id": str(self.simulation_id),
                "farm_id": str(self.farm_id),
                "worker_id": self.worker_id,
                "status": "STOPPED",
                "stop_reason": self.reason,
                "pending_command_id": None,
                "stopped_at": self.stopped_at_iso,
            },
        )


def _runs_to_notices(runs: list[SimulationRun]) -> list[FinalizedRunNotice]:
    notices: list[FinalizedRunNotice] = []
    for run in runs:
        stopped_iso = (
            format_utc_iso(run.stopped_at)
            if run.stopped_at is not None
            else ""
        )
        notices.append(
            FinalizedRunNotice(
                simulation_id=run.id,
                farm_id=run.farm_id,
                worker_id=run.worker_id,
                stopped_at_iso=stopped_iso,
                reason=run.stop_reason or "worker_lost",
            )
        )
    return notices


def sweep_stale_workers_sync(
    session: Session,
    *,
    offline_threshold_seconds: int = DEFAULT_OFFLINE_THRESHOLD_SECONDS,
) -> list[FinalizedRunNotice]:
    """Finalize runs owned by Workers exceeding the heartbeat offline threshold."""

    stale_workers = WorkerRepository.find_stale_worker_ids(
        session,
        offline_threshold_seconds=offline_threshold_seconds,
    )
    if not stale_workers:
        return []

    notices: list[FinalizedRunNotice] = []
    for worker_id in stale_workers:
        finalized = RunRepository.finalize_worker_lost(
            session,
            worker_id=worker_id,
            error_message=(
                f"Worker {worker_id!r} exceeded {offline_threshold_seconds}s heartbeat timeout"
            ),
        )
        if finalized:
            logger.warning(
                "Finalized %d run(s) as worker_lost for offline worker %s",
                len(finalized),
                worker_id,
            )
            notices.extend(_runs_to_notices(finalized))
    return notices


def sweep_orphan_runs_for_worker_sync(
    session: Session,
    *,
    worker_id: str,
    active_simulation_ids: list[uuid.UUID],
    grace_seconds: int = DEFAULT_OFFLINE_THRESHOLD_SECONDS,
) -> list[FinalizedRunNotice]:
    """Finalize RUNNING/PAUSED runs missing from an online Worker's heartbeat.

    Applies strictly to runs whose ``started_at`` is older than ``grace_seconds``
    (15s) to protect newly started runs whose ``SIMULATION_START`` was still
    in flight when the heartbeat was emitted.
    """

    if not WorkerRepository.is_worker_online(
        session,
        worker_id,
        offline_threshold_seconds=grace_seconds,
    ):
        return []

    orphan_ids = WorkerRepository.find_orphan_run_ids(
        session,
        worker_id=worker_id,
        active_simulation_ids=active_simulation_ids,
        grace_seconds=grace_seconds,
    )
    if not orphan_ids:
        return []

    finalized = RunRepository.finalize_worker_lost(
        session,
        worker_id=worker_id,
        simulation_ids=orphan_ids,
        error_message=(
            f"Run missing from online worker {worker_id!r} active_simulation_ids after restart"
        ),
    )
    if finalized:
        logger.warning(
            "Finalized %d orphaned run(s) as worker_lost for restarted worker %s",
            len(finalized),
            worker_id,
        )
    return _runs_to_notices(finalized)


class WorkerOfflineSweeper:
    """Periodic asyncio task sweeping offline Workers and orphaned runs."""

    def __init__(
        self,
        session_factory: sessionmaker[Session],
        *,
        publish_realtime: RealtimePublishFn | None = None,
        sweep_interval_seconds: float = 5.0,
        offline_threshold_seconds: int = DEFAULT_OFFLINE_THRESHOLD_SECONDS,
    ) -> None:
        self._session_factory = session_factory
        self._publish_realtime = publish_realtime
        self._sweep_interval_seconds = sweep_interval_seconds
        self._offline_threshold_seconds = offline_threshold_seconds
        self._latest_active_by_worker: dict[str, list[uuid.UUID]] = {}
        self._cache_lock = Lock()
        self._task: asyncio.Task[None] | None = None

    def set_realtime_publisher(self, publish_realtime: RealtimePublishFn | None) -> None:
        """Attach or replace the async callback publishing to ``farm.realtime``."""

        self._publish_realtime = publish_realtime

    def record_worker_heartbeat(
        self,
        worker_id: str,
        active_simulation_ids: list[uuid.UUID],
    ) -> None:
        """Cache the latest ``active_simulation_ids`` reported by ``worker_id``."""

        with self._cache_lock:
            self._latest_active_by_worker[worker_id] = list(active_simulation_ids)

    def _snapshot_cached_heartbeats(self) -> dict[str, list[uuid.UUID]]:
        with self._cache_lock:
            return {k: list(v) for k, v in self._latest_active_by_worker.items()}

    def _run_sweep_tx(self) -> list[FinalizedRunNotice]:
        cached_heartbeats = self._snapshot_cached_heartbeats()
        notices: list[FinalizedRunNotice] = []

        with session_scope(self._session_factory) as session:
            notices.extend(
                sweep_stale_workers_sync(
                    session,
                    offline_threshold_seconds=self._offline_threshold_seconds,
                )
            )
            for worker_id, active_ids in cached_heartbeats.items():
                notices.extend(
                    sweep_orphan_runs_for_worker_sync(
                        session,
                        worker_id=worker_id,
                        active_simulation_ids=active_ids,
                        grace_seconds=self._offline_threshold_seconds,
                    )
                )

        return notices

    async def sweep_once(self) -> list[FinalizedRunNotice]:
        """Execute one sweep pass in a worker thread and publish realtime notices."""

        notices = await asyncio.to_thread(self._run_sweep_tx)
        if notices and self._publish_realtime is not None:
            for notice in notices:
                try:
                    await self._publish_realtime(notice.to_realtime_envelope())
                except Exception as exc:
                    logger.warning(
                        "Failed to publish worker_lost realtime update for run %s: %s",
                        notice.simulation_id,
                        exc,
                    )
        return notices

    async def run(self, stop_event: asyncio.Event) -> None:
        """Loop until ``stop_event`` is set, sweeping every ``sweep_interval_seconds``."""

        logger.info(
            "WorkerOfflineSweeper started (interval=%.1fs, threshold=%ds)",
            self._sweep_interval_seconds,
            self._offline_threshold_seconds,
        )
        while not stop_event.is_set():
            try:
                await self.sweep_once()
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.exception("WorkerOfflineSweeper iteration failed: %s", exc)

            try:
                await asyncio.wait_for(
                    stop_event.wait(),
                    timeout=self._sweep_interval_seconds,
                )
            except TimeoutError:
                continue

        logger.info("WorkerOfflineSweeper stopped")

    def start(self, stop_event: asyncio.Event) -> asyncio.Task[None]:
        """Spawn the background sweeper task on the current event loop."""

        if self._task is None or self._task.done():
            self._task = asyncio.create_task(self.run(stop_event), name="worker-offline-sweeper")
        return self._task
