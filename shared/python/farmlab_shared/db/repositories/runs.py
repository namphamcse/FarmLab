"""Repositories for simulation runs and sensor readings."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import func, or_, select, update
from sqlalchemy.orm import Session

from farmlab_shared.db.models.command import SimulationCommand
from farmlab_shared.db.models.runs import SensorReading, SimulationRun, WorkerEvent

ASSIGNMENT_ADVISORY_LOCK_KEY = 730101


class RunRepository:
    """Data access methods for ``simulation_runs`` and latest readings."""

    @staticmethod
    def acquire_assignment_lock(session: Session) -> None:
        """Serialize worker assignment across concurrent API transactions."""

        session.execute(select(func.pg_advisory_xact_lock(ASSIGNMENT_ADVISORY_LOCK_KEY)))

    @staticmethod
    def get_by_id(
        session: Session,
        simulation_id: uuid.UUID,
        *,
        for_update: bool = False,
    ) -> SimulationRun | None:
        stmt = select(SimulationRun).where(SimulationRun.id == simulation_id)
        if for_update:
            stmt = stmt.with_for_update()
        return session.execute(stmt).scalar_one_or_none()

    @staticmethod
    def get_open_run_for_farm(
        session: Session,
        farm_id: uuid.UUID,
        *,
        for_update: bool = False,
    ) -> SimulationRun | None:
        stmt = select(SimulationRun).where(
            SimulationRun.farm_id == farm_id,
            SimulationRun.status != "STOPPED",
        )
        if for_update:
            stmt = stmt.with_for_update()
        return session.execute(stmt).scalar_one_or_none()

    @staticmethod
    def create_run(
        session: Session,
        *,
        simulation_id: uuid.UUID,
        farm_id: uuid.UUID,
        worker_id: str | None,
        farm_config: dict[str, Any],
        initial_simulated_time: datetime,
        status: str = "READY",
    ) -> SimulationRun:
        run = SimulationRun(
            id=simulation_id,
            farm_id=farm_id,
            worker_id=worker_id,
            status=status,
            farm_config=farm_config,
            initial_simulated_time=initial_simulated_time,
        )
        session.add(run)
        session.flush()
        return run

    @staticmethod
    def set_pending_command(
        session: Session,
        *,
        simulation_id: uuid.UUID,
        command_id: uuid.UUID | None,
        worker_id: str | None = None,
    ) -> None:
        values: dict[str, Any] = {"pending_command_id": command_id}
        if worker_id is not None:
            values["worker_id"] = worker_id
        session.execute(
            update(SimulationRun)
            .where(SimulationRun.id == simulation_id)
            .values(**values)
        )

    @staticmethod
    def clear_pending_if_matches(
        session: Session,
        *,
        simulation_id: uuid.UUID,
        command_id: uuid.UUID,
    ) -> None:
        session.execute(
            update(SimulationRun)
            .where(
                SimulationRun.id == simulation_id,
                SimulationRun.pending_command_id == command_id,
            )
            .values(pending_command_id=None)
        )

    @staticmethod
    def apply_status_changed(
        session: Session,
        *,
        simulation_id: uuid.UUID,
        command_id: uuid.UUID,
        new_status: str,
        sequence: int,
        occurred_at: datetime,
    ) -> SimulationRun | None:
        """Apply ``SIMULATION_STATUS_CHANGED`` guarding against stale sequences and terminal runs."""

        values: dict[str, Any] = {
            "status": new_status,
            "last_lifecycle_sequence": sequence,
        }
        if new_status == "RUNNING":
            values["started_at"] = func.coalesce(SimulationRun.started_at, occurred_at)
        elif new_status == "STOPPED":
            values["stopped_at"] = func.now()
            values["stop_reason"] = "user_stop"
            values["pending_command_id"] = None

        stmt = (
            update(SimulationRun)
            .where(
                SimulationRun.id == simulation_id,
                SimulationRun.status != "STOPPED",
                or_(
                    SimulationRun.last_lifecycle_sequence.is_(None),
                    SimulationRun.last_lifecycle_sequence < sequence,
                ),
            )
            .values(**values)
            .returning(SimulationRun)
        )
        updated = session.execute(stmt).scalar_one_or_none()
        if updated is not None and new_status != "STOPPED":
            session.execute(
                update(SimulationRun)
                .where(
                    SimulationRun.id == simulation_id,
                    SimulationRun.pending_command_id == command_id,
                )
                .values(pending_command_id=None)
            )
            session.refresh(updated)
        return updated

    @staticmethod
    def finalize_worker_lost(
        session: Session,
        *,
        worker_id: str | None = None,
        simulation_ids: list[uuid.UUID] | None = None,
        error_message: str = "Worker offline or lost simulation state",
    ) -> list[SimulationRun]:
        """Finalize active or pending-start runs as ``STOPPED`` with ``worker_lost``.

        Uses ``WHERE status IN (...)`` so concurrent user stops or normal
        completions are not overwritten.
        """

        conditions = [
            or_(
                SimulationRun.status.in_(("RUNNING", "PAUSED")),
                (SimulationRun.status == "READY") & (SimulationRun.pending_command_id.is_not(None)),
            )
        ]
        if worker_id is not None:
            conditions.append(SimulationRun.worker_id == worker_id)
        if simulation_ids is not None:
            if not simulation_ids:
                return []
            conditions.append(SimulationRun.id.in_(simulation_ids))

        stmt = (
            update(SimulationRun)
            .where(*conditions)
            .values(
                status="STOPPED",
                stopped_at=func.now(),
                stop_reason="worker_lost",
                pending_command_id=None,
            )
            .returning(SimulationRun)
        )
        finalized = list(session.execute(stmt).scalars().all())
        if not finalized:
            return []

        finalized_ids = [run.id for run in finalized]
        session.execute(
            update(SimulationCommand)
            .where(
                SimulationCommand.simulation_id.in_(finalized_ids),
                SimulationCommand.status.in_(("pending_publish", "queued")),
            )
            .values(
                status="failed",
                finished_at=func.now(),
                failure_source="worker_lost",
                error_code="WORKER_LOST",
                error_message=error_message,
            )
        )
        return finalized

    @staticmethod
    def get_latest_sensor_reading(
        session: Session,
        simulation_id: uuid.UUID,
    ) -> tuple[SensorReading, int] | None:
        stmt = (
            select(SensorReading, WorkerEvent.sequence)
            .join(WorkerEvent, SensorReading.event_id == WorkerEvent.event_id)
            .where(
                WorkerEvent.simulation_id == simulation_id,
                WorkerEvent.type == "TELEMETRY",
            )
            .order_by(WorkerEvent.sequence.desc())
            .limit(1)
        )
        row = session.execute(stmt).first()
        if row is None:
            return None
        reading, sequence = row
        return reading, int(sequence)
