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
from datetime import datetime, timedelta
from threading import Lock
from typing import Any

from sqlalchemy import case, func, or_, select
from sqlalchemy.orm import Session, sessionmaker

from farmlab_shared.db import session_scope
from farmlab_shared.db.models.command import SimulationCommand
from farmlab_shared.db.models.runs import SensorReading, SimulationRun, WorkerEvent, WorkerNode
from farmlab_shared.db.repositories import (
    DEFAULT_OFFLINE_THRESHOLD_SECONDS,
    RunRepository,
    WorkerRepository,
)
from farmlab_shared.messaging import build_realtime_envelope, format_utc_iso, utc_now_iso

logger = logging.getLogger(__name__)

RealtimePublishFn = Callable[[dict[str, Any]], Awaitable[None]]
CommandPublishFn = Callable[[str, dict[str, Any]], Awaitable[None]]


REPLAYABLE_ACTION_TYPES = ("IRRIGATE", "FERTILIZE", "CHANGE_WEATHER")


@dataclass(frozen=True, slots=True)
class FailoverDispatch:
    """New run and SIMULATION_START (+ replayed action) commands for a worker_lost run."""

    old_simulation_id: uuid.UUID
    new_simulation_id: uuid.UUID
    farm_id: uuid.UUID
    target_worker_id: str
    command_id: uuid.UUID
    command_envelope: dict[str, Any]
    followup_commands: tuple[dict[str, Any], ...] = ()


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


def _build_latest_checkpoint(
    session: Session,
    simulation_id: uuid.UUID,
) -> dict[str, Any] | None:
    """Read the latest persisted telemetry row for ``simulation_id`` as a resume checkpoint."""
    stmt = (
        select(SensorReading)
        .join(WorkerEvent, WorkerEvent.event_id == SensorReading.event_id)
        .where(
            WorkerEvent.simulation_id == simulation_id,
            WorkerEvent.type == "TELEMETRY",
        )
        .order_by(WorkerEvent.sequence.desc())
        .limit(1)
    )
    reading = session.execute(stmt).scalar_one_or_none()
    if reading is None:
        return None
    return {
        "simulated_time": format_utc_iso(reading.simulated_time),
        "soil_moisture_percent": float(reading.soil_moisture_percent),
        "nitrogen_mg_kg": float(reading.nitrogen_mg_kg),
        "phosphorus_mg_kg": float(reading.phosphorus_mg_kg),
        "potassium_mg_kg": float(reading.potassium_mg_kg),
        "temperature_c": float(reading.temperature_c),
        "air_humidity_percent": float(reading.air_humidity_percent),
        "light_lux": float(reading.light_lux),
        "rainfall_mm_h": float(reading.rainfall_mm_h),
        "wind_speed_m_s": float(reading.wind_speed_m_s),
    }


def _pick_failover_worker(
    session: Session,
    *,
    excluded_worker_id: str | None,
    offline_threshold_seconds: int,
) -> str | None:
    """Select the least-loaded online worker excluding ``excluded_worker_id``."""
    cutoff = func.now() - timedelta(seconds=offline_threshold_seconds)
    is_pending_start = (
        select(SimulationCommand.command_id)
        .where(
            SimulationCommand.command_id == SimulationRun.pending_command_id,
            SimulationCommand.simulation_id == SimulationRun.id,
            SimulationCommand.type == "SIMULATION_START",
        )
        .exists()
    )
    is_counted = or_(
        SimulationRun.status.in_(("RUNNING", "PAUSED")),
        (SimulationRun.status == "READY")
        & SimulationRun.pending_command_id.is_not(None)
        & is_pending_start,
    )
    load_expr = func.count(case((is_counted, SimulationRun.id)))
    stmt = (
        select(WorkerNode.id)
        .outerjoin(
            SimulationRun,
            (SimulationRun.worker_id == WorkerNode.id) & (SimulationRun.status != "STOPPED"),
        )
        .where(
            WorkerNode.last_seen_at.is_not(None),
            WorkerNode.last_seen_at >= cutoff,
        )
    )
    if excluded_worker_id is not None:
        stmt = stmt.where(WorkerNode.id != excluded_worker_id)
    stmt = stmt.group_by(WorkerNode.id).order_by(load_expr.asc(), WorkerNode.id.asc()).limit(1)
    return session.execute(stmt).scalar_one_or_none()


def _schedule_failovers_sync(
    session: Session,
    finalized_runs: list[SimulationRun],
    *,
    offline_threshold_seconds: int,
) -> list[FailoverDispatch]:
    """Create replacement runs + SIMULATION_START commands for worker_lost runs."""
    if not finalized_runs:
        return []
    RunRepository.acquire_assignment_lock(session)
    dispatches: list[FailoverDispatch] = []
    for old_run in finalized_runs:
        target_worker = _pick_failover_worker(
            session,
            excluded_worker_id=old_run.worker_id,
            offline_threshold_seconds=offline_threshold_seconds,
        )
        if target_worker is None:
            logger.warning(
                "No online failover worker available for lost run %s (farm=%s)",
                old_run.id,
                old_run.farm_id,
            )
            continue

        # Skip if another open run already exists for this farm.
        existing_open = session.execute(
            select(SimulationRun.id)
            .where(
                SimulationRun.farm_id == old_run.farm_id,
                SimulationRun.status != "STOPPED",
            )
            .limit(1)
        ).scalar_one_or_none()
        if existing_open is not None:
            continue

        checkpoint = _build_latest_checkpoint(session, old_run.id)
        sim_time_iso = (
            checkpoint["simulated_time"]
            if checkpoint is not None
            else format_utc_iso(old_run.initial_simulated_time)
        )
        sim_time_dt = datetime.fromisoformat(sim_time_iso.replace("Z", "+00:00"))
        new_sim_id = uuid.uuid4()
        cmd_id = uuid.uuid4()
        created_at_iso = utc_now_iso()

        start_payload: dict[str, Any] = {
            "farm_id": str(old_run.farm_id),
            "simulated_time": sim_time_iso,
            "farm_config": old_run.farm_config,
        }
        if checkpoint is not None:
            start_payload["checkpoint"] = checkpoint

        new_run = SimulationRun(
            id=new_sim_id,
            farm_id=old_run.farm_id,
            worker_id=target_worker,
            status="READY",
            farm_config=old_run.farm_config,
            initial_simulated_time=sim_time_dt,
            pending_command_id=None,
        )
        session.add(new_run)
        session.flush()

        cmd_row = SimulationCommand(
            command_id=cmd_id,
            simulation_id=new_sim_id,
            type="SIMULATION_START",
            payload=start_payload,
            status="queued",
        )
        session.add(cmd_row)
        session.flush()

        new_run.pending_command_id = cmd_id
        session.flush()

        envelope = {
            "command_id": str(cmd_id),
            "simulation_id": str(new_sim_id),
            "type": "SIMULATION_START",
            "payload": start_payload,
            "created_at": created_at_iso,
        }

        # Forward any unexecuted user actions (IRRIGATE / FERTILIZE / CHANGE_WEATHER)
        # that were queued on the dead worker so the replacement worker executes them.
        # Because they are persisted as queued SimulationCommands on new_sim_id,
        # they will also chain automatically if target_worker itself later fails.
        lost_actions = session.execute(
            select(SimulationCommand)
            .where(
                SimulationCommand.simulation_id == old_run.id,
                SimulationCommand.type.in_(REPLAYABLE_ACTION_TYPES),
                SimulationCommand.status == "failed",
                SimulationCommand.failure_source == "worker_lost",
            )
            .order_by(SimulationCommand.created_at.asc(), SimulationCommand.command_id.asc())
        ).scalars().all()

        followup_envelopes: list[dict[str, Any]] = []
        for lost_action in lost_actions:
            replay_cmd_id = uuid.uuid4()
            replay_created_at = utc_now_iso()
            replay_row = SimulationCommand(
                command_id=replay_cmd_id,
                simulation_id=new_sim_id,
                type=lost_action.type,
                payload=lost_action.payload,
                status="queued",
            )
            session.add(replay_row)
            session.flush()
            followup_envelopes.append(
                {
                    "command_id": str(replay_cmd_id),
                    "simulation_id": str(new_sim_id),
                    "type": lost_action.type,
                    "payload": lost_action.payload,
                    "created_at": replay_created_at,
                }
            )

        dispatches.append(
            FailoverDispatch(
                old_simulation_id=old_run.id,
                new_simulation_id=new_sim_id,
                farm_id=old_run.farm_id,
                target_worker_id=target_worker,
                command_id=cmd_id,
                command_envelope=envelope,
                followup_commands=tuple(followup_envelopes),
            )
        )
        logger.warning(
            "Scheduled AUTO-FAILOVER: run %s (%s) -> new run %s on %s (checkpoint=%s, replayed_actions=%d)",
            old_run.id,
            old_run.worker_id,
            new_sim_id,
            target_worker,
            checkpoint is not None,
            len(followup_envelopes),
        )
    return dispatches


class WorkerOfflineSweeper:
    """Periodic asyncio task sweeping offline Workers, orphaned runs, and optional auto-failover."""

    def __init__(
        self,
        session_factory: sessionmaker[Session],
        *,
        publish_realtime: RealtimePublishFn | None = None,
        publish_command: CommandPublishFn | None = None,
        sweep_interval_seconds: float = 5.0,
        offline_threshold_seconds: int = DEFAULT_OFFLINE_THRESHOLD_SECONDS,
        auto_failover_enabled: bool = False,
    ) -> None:
        self._session_factory = session_factory
        self._publish_realtime = publish_realtime
        self._publish_command = publish_command
        self._sweep_interval_seconds = sweep_interval_seconds
        self._offline_threshold_seconds = offline_threshold_seconds
        self._auto_failover_enabled = auto_failover_enabled
        self._latest_active_by_worker: dict[str, tuple[datetime | None, list[uuid.UUID]]] = {}
        self._cache_lock = Lock()
        self._task: asyncio.Task[None] | None = None

    def set_realtime_publisher(self, publish_realtime: RealtimePublishFn | None) -> None:
        """Attach or replace the async callback publishing to ``farm.realtime``."""

        self._publish_realtime = publish_realtime

    def set_command_publisher(self, publish_command: CommandPublishFn | None) -> None:
        """Attach or replace the async callback publishing failover commands."""

        self._publish_command = publish_command

    def record_worker_heartbeat(
        self,
        worker_id: str,
        active_simulation_ids: list[uuid.UUID],
        *,
        occurred_at: datetime | None = None,
    ) -> None:
        """Cache the latest ``active_simulation_ids`` reported by ``worker_id``."""

        with self._cache_lock:
            existing = self._latest_active_by_worker.get(worker_id)
            if (
                existing is not None
                and existing[0] is not None
                and occurred_at is not None
                and occurred_at < existing[0]
            ):
                return
            self._latest_active_by_worker[worker_id] = (
                occurred_at,
                list(active_simulation_ids),
            )

    def _snapshot_cached_heartbeats(
        self,
    ) -> dict[str, tuple[datetime | None, list[uuid.UUID]]]:
        with self._cache_lock:
            return {k: (ts, list(ids)) for k, (ts, ids) in self._latest_active_by_worker.items()}

    def _run_sweep_tx(self) -> tuple[list[FinalizedRunNotice], list[FailoverDispatch]]:
        cached_heartbeats = self._snapshot_cached_heartbeats()
        notices: list[FinalizedRunNotice] = []
        dispatches: list[FailoverDispatch] = []

        with session_scope(self._session_factory) as session:
            stale_workers = WorkerRepository.find_stale_worker_ids(
                session,
                offline_threshold_seconds=self._offline_threshold_seconds,
            )
            finalized_all: list[SimulationRun] = []
            for worker_id in stale_workers:
                finalized = RunRepository.finalize_worker_lost(
                    session,
                    worker_id=worker_id,
                    error_message=(
                        f"Worker {worker_id!r} exceeded {self._offline_threshold_seconds}s heartbeat timeout"
                    ),
                )
                if finalized:
                    logger.warning(
                        "Finalized %d run(s) as worker_lost for offline worker %s",
                        len(finalized),
                        worker_id,
                    )
                    finalized_all.extend(finalized)
                    notices.extend(_runs_to_notices(finalized))

            for worker_id, (cached_occurred_at, active_ids) in cached_heartbeats.items():
                if not WorkerRepository.is_worker_online(
                    session,
                    worker_id,
                    offline_threshold_seconds=self._offline_threshold_seconds,
                ):
                    continue
                # In multi-consumer deployments (e.g. VM1 + VM2), heartbeats are
                # load-balanced across consumers. Skip orphan checks when another
                # consumer has already persisted a newer heartbeat in PostgreSQL so
                # a stale local cache never falsely kills healthy running simulations.
                if cached_occurred_at is not None:
                    worker_node = session.get(WorkerNode, worker_id)
                    if (
                        worker_node is not None
                        and worker_node.last_heartbeat_at is not None
                        and cached_occurred_at < worker_node.last_heartbeat_at
                    ):
                        continue
                orphan_ids = WorkerRepository.find_orphan_run_ids(
                    session,
                    worker_id=worker_id,
                    active_simulation_ids=active_ids,
                    grace_seconds=self._offline_threshold_seconds,
                )
                if not orphan_ids:
                    continue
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
                    finalized_all.extend(finalized)
                    notices.extend(_runs_to_notices(finalized))

            if self._auto_failover_enabled and finalized_all:
                dispatches.extend(
                    _schedule_failovers_sync(
                        session,
                        finalized_all,
                        offline_threshold_seconds=self._offline_threshold_seconds,
                    )
                )

        return notices, dispatches

    async def sweep_once(self) -> list[FinalizedRunNotice]:
        """Execute one sweep pass in a worker thread and publish realtime/failover messages."""

        notices, dispatches = await asyncio.to_thread(self._run_sweep_tx)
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
        if dispatches and self._publish_command is not None:
            for dispatch in dispatches:
                try:
                    await self._publish_command(
                        dispatch.target_worker_id,
                        dispatch.command_envelope,
                    )
                except Exception as exc:
                    logger.error(
                        "Failed to publish failover SIMULATION_START %s -> %s: %s",
                        dispatch.new_simulation_id,
                        dispatch.target_worker_id,
                        exc,
                    )
                    continue
                for followup in dispatch.followup_commands:
                    try:
                        await self._publish_command(
                            dispatch.target_worker_id,
                            followup,
                        )
                    except Exception as exc:
                        logger.error(
                            "Failed to publish replayed failover action %s (%s) -> %s: %s",
                            followup.get("type"),
                            followup.get("command_id"),
                            dispatch.target_worker_id,
                            exc,
                        )
        return notices

    async def run(self, stop_event: asyncio.Event) -> None:
        """Loop until ``stop_event`` is set, sweeping every ``sweep_interval_seconds``."""

        startup_grace = float(self._offline_threshold_seconds)
        logger.info(
            "WorkerOfflineSweeper started (interval=%.1fs, threshold=%ds, startup_grace=%.1fs)",
            self._sweep_interval_seconds,
            self._offline_threshold_seconds,
            startup_grace,
        )
        # Allow a newly started Consumer to drain queued heartbeats (e.g. after T9 outage)
        # before evaluating stale workers so healthy simulations are not falsely stopped.
        if startup_grace > 0 and not stop_event.is_set():
            try:
                await asyncio.wait_for(stop_event.wait(), timeout=startup_grace)
                logger.info("WorkerOfflineSweeper stopped during startup grace period")
                return
            except TimeoutError:
                pass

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
