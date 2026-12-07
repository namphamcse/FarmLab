"""Repositories for Worker nodes, heartbeats and load queries."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import case, func, or_, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from farmlab_shared.db.models.runs import SimulationRun, WorkerNode

DEFAULT_OFFLINE_THRESHOLD_SECONDS = 15


@dataclass(frozen=True, slots=True)
class WorkerLoadCandidate:
    """Online worker and its current active/pending-start simulation count."""

    worker_id: str
    active_run_count: int


@dataclass(frozen=True, slots=True)
class WorkerStatusRecord:
    """Worker node status and its currently assigned open runs."""

    worker_id: str
    online: bool
    last_seen_at: datetime | None
    last_heartbeat_at: datetime | None
    runs: list[SimulationRun]


class WorkerRepository:
    """Data access methods for ``worker_nodes``."""

    @staticmethod
    def ensure_worker_exists(session: Session, worker_id: str) -> None:
        stmt = (
            pg_insert(WorkerNode)
            .values(id=worker_id)
            .on_conflict_do_nothing(index_elements=[WorkerNode.id])
        )
        session.execute(stmt)

    @staticmethod
    def upsert_heartbeat(
        session: Session,
        *,
        worker_id: str,
        occurred_at: datetime,
    ) -> None:
        """Record a heartbeat using PostgreSQL server UTC ``now()`` for ``last_seen_at``.

        Ignores stale/replayed heartbeats whose ``occurred_at`` is not newer than
        ``last_heartbeat_at``.
        """

        table = WorkerNode.__table__
        stmt = (
            pg_insert(table)
            .values(
                id=worker_id,
                last_seen_at=func.now(),
                last_heartbeat_at=occurred_at,
            )
            .on_conflict_do_update(
                index_elements=[table.c.id],
                set_={
                    "last_seen_at": func.now(),
                    "last_heartbeat_at": occurred_at,
                },
                where=or_(
                    table.c.last_heartbeat_at.is_(None),
                    table.c.last_heartbeat_at < occurred_at,
                ),
            )
        )
        session.execute(stmt)

    @staticmethod
    def is_worker_online(
        session: Session,
        worker_id: str,
        *,
        offline_threshold_seconds: int = DEFAULT_OFFLINE_THRESHOLD_SECONDS,
    ) -> bool:
        cutoff = func.now() - timedelta(seconds=offline_threshold_seconds)
        stmt = select(WorkerNode.id).where(
            WorkerNode.id == worker_id,
            WorkerNode.last_seen_at.is_not(None),
            WorkerNode.last_seen_at >= cutoff,
        )
        return session.execute(stmt).scalar_one_or_none() is not None

    @staticmethod
    def list_online_worker_loads(
        session: Session,
        *,
        offline_threshold_seconds: int = DEFAULT_OFFLINE_THRESHOLD_SECONDS,
    ) -> list[WorkerLoadCandidate]:
        """Return online Workers and their count of RUNNING, PAUSED and pending-START runs."""

        cutoff = func.now() - timedelta(seconds=offline_threshold_seconds)
        is_counted_run = or_(
            SimulationRun.status.in_(("RUNNING", "PAUSED")),
            (SimulationRun.status == "READY") & (SimulationRun.pending_command_id.is_not(None)),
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

    @staticmethod
    def list_workers_with_runs(
        session: Session,
        *,
        offline_threshold_seconds: int = DEFAULT_OFFLINE_THRESHOLD_SECONDS,
    ) -> list[WorkerStatusRecord]:
        cutoff = func.now() - timedelta(seconds=offline_threshold_seconds)
        online_expr = (
            WorkerNode.last_seen_at.is_not(None) & (WorkerNode.last_seen_at >= cutoff)
        ).label("online")

        workers_rows = session.execute(
            select(WorkerNode, online_expr).order_by(WorkerNode.id.asc())
        ).all()

        open_runs = (
            session.execute(
                select(SimulationRun)
                .where(
                    SimulationRun.status != "STOPPED",
                    SimulationRun.worker_id.is_not(None),
                )
                .order_by(SimulationRun.created_at.asc(), SimulationRun.id.asc())
            )
            .scalars()
            .all()
        )

        runs_by_worker: dict[str, list[SimulationRun]] = {}
        for run in open_runs:
            if run.worker_id is not None:
                runs_by_worker.setdefault(run.worker_id, []).append(run)

        return [
            WorkerStatusRecord(
                worker_id=worker.id,
                online=bool(is_online),
                last_seen_at=worker.last_seen_at,
                last_heartbeat_at=worker.last_heartbeat_at,
                runs=runs_by_worker.get(worker.id, []),
            )
            for worker, is_online in workers_rows
        ]

    @staticmethod
    def find_stale_worker_ids(
        session: Session,
        *,
        offline_threshold_seconds: int = DEFAULT_OFFLINE_THRESHOLD_SECONDS,
    ) -> list[str]:
        """Return IDs of Workers past the offline threshold that still own open runs."""

        cutoff = func.now() - timedelta(seconds=offline_threshold_seconds)
        has_open_runs = (
            select(SimulationRun.id)
            .where(
                SimulationRun.worker_id == WorkerNode.id,
                or_(
                    SimulationRun.status.in_(("RUNNING", "PAUSED")),
                    (SimulationRun.status == "READY")
                    & (SimulationRun.pending_command_id.is_not(None)),
                ),
            )
            .exists()
        )
        stmt = select(WorkerNode.id).where(
            or_(WorkerNode.last_seen_at.is_(None), WorkerNode.last_seen_at < cutoff),
            has_open_runs,
        )
        return list(session.execute(stmt).scalars().all())

    @staticmethod
    def find_orphan_run_ids(
        session: Session,
        *,
        worker_id: str,
        active_simulation_ids: list[uuid.UUID],
        grace_seconds: int = DEFAULT_OFFLINE_THRESHOLD_SECONDS,
    ) -> list[uuid.UUID]:
        """Find RUNNING/PAUSED runs owned by ``worker_id`` missing from its heartbeat.

        Only considers runs whose ``started_at`` is older than ``grace_seconds``
        so newly started runs are never falsely terminated by an in-flight heartbeat.
        """

        cutoff = func.now() - timedelta(seconds=grace_seconds)
        conditions = [
            SimulationRun.worker_id == worker_id,
            SimulationRun.status.in_(("RUNNING", "PAUSED")),
            SimulationRun.started_at.is_not(None),
            SimulationRun.started_at < cutoff,
        ]
        if active_simulation_ids:
            conditions.append(SimulationRun.id.not_in(active_simulation_ids))
        stmt = select(SimulationRun.id).where(*conditions)
        return list(session.execute(stmt).scalars().all())
