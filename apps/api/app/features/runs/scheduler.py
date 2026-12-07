"""Worker assignment scheduler for simulation runs (Step 5, owner: F3).

Selects the online Worker with the lowest active load:
- Load = count of ``RUNNING`` runs + ``PAUSED`` runs + ``READY`` runs with a
  pending ``SIMULATION_START`` command.
- Tie-breaker: ascending ``worker_id`` (e.g. ``worker_01`` before ``worker_02``).
- Concurrency: serialized inside the caller's DB transaction via a PostgreSQL
  transaction-level advisory lock so concurrent ``START`` requests never read
  stale load counts or double-assign a simulation.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import timedelta

from sqlalchemy import case, func, or_, select
from sqlalchemy.orm import Session

from farmlab_shared.db.models.command import SimulationCommand
from farmlab_shared.db.models.runs import SimulationRun, WorkerNode
from farmlab_shared.db.repositories import (
    DEFAULT_OFFLINE_THRESHOLD_SECONDS,
    RunRepository,
    WorkerLoadCandidate,
)


def pick_worker(candidates: Sequence[WorkerLoadCandidate]) -> str | None:
    """Pure load-balancing selector: minimum load, tie-breaking by ``worker_id`` ASC.

    Returns ``None`` when no online Worker candidates are available.
    """

    if not candidates:
        return None
    best = min(candidates, key=lambda item: (item.active_run_count, item.worker_id))
    return best.worker_id


def query_online_worker_loads(
    session: Session,
    *,
    offline_threshold_seconds: int = DEFAULT_OFFLINE_THRESHOLD_SECONDS,
) -> list[WorkerLoadCandidate]:
    """Query online Workers and their RUNNING/PAUSED + pending-START load counts."""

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

    is_counted_run = or_(
        SimulationRun.status.in_(("RUNNING", "PAUSED")),
        (SimulationRun.status == "READY")
        & SimulationRun.pending_command_id.is_not(None)
        & is_pending_start,
    )
    load_expr = func.count(case((is_counted_run, SimulationRun.id)))

    stmt = (
        select(WorkerNode.id, load_expr.label("load"))
        .outerjoin(
            SimulationRun,
            (SimulationRun.worker_id == WorkerNode.id) & (SimulationRun.status != "STOPPED"),
        )
        .where(
            WorkerNode.last_seen_at.is_not(None),
            WorkerNode.last_seen_at >= cutoff,
        )
        .group_by(WorkerNode.id)
        .order_by(load_expr.asc(), WorkerNode.id.asc())
    )

    rows = session.execute(stmt).all()
    return [
        WorkerLoadCandidate(worker_id=str(row.id), active_run_count=int(row.load))
        for row in rows
    ]


class WorkerScheduler:
    """Transactional scheduler assigning a simulation run to an online Worker."""

    def __init__(
        self,
        *,
        offline_threshold_seconds: int = DEFAULT_OFFLINE_THRESHOLD_SECONDS,
    ) -> None:
        self._offline_threshold_seconds = offline_threshold_seconds

    def assign_worker(self, session: Session) -> str | None:
        """Acquire the transaction advisory lock and choose the least-loaded online Worker."""

        RunRepository.acquire_assignment_lock(session)
        candidates = query_online_worker_loads(
            session,
            offline_threshold_seconds=self._offline_threshold_seconds,
        )
        return pick_worker(candidates)
