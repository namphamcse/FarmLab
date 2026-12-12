"""F3 API repository facade over shared DB models and repositories."""

from __future__ import annotations

import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from farmlab_shared.db.models.farm import Farm
from farmlab_shared.db.models.runs import SimulationRun
from farmlab_shared.db.repositories import (
    CommandRepository,
    RunRepository,
    WorkerRepository,
)


class RunsApiRepository:
    """Database operations required by the F3 Simulation Lifecycle & Worker API."""

    runs = RunRepository
    workers = WorkerRepository
    commands = CommandRepository

    @staticmethod
    def get_farm_for_update(session: Session, farm_id: uuid.UUID) -> Farm | None:
        """Row-lock the farm before a lifecycle transaction locks one of its runs."""

        stmt = select(Farm).where(Farm.id == farm_id).with_for_update()
        return session.execute(stmt).scalar_one_or_none()

    @staticmethod
    def get_farm_id_for_run(session: Session, simulation_id: uuid.UUID) -> uuid.UUID | None:
        return session.scalar(select(SimulationRun.farm_id).where(SimulationRun.id == simulation_id))

    @classmethod
    def lock_farm_and_run(cls, session: Session, simulation_id: uuid.UUID) -> SimulationRun | None:
        farm_id = cls.get_farm_id_for_run(session, simulation_id)
        if farm_id is None or cls.get_farm_for_update(session, farm_id) is None:
            return None
        return cls.runs.get_by_id(session, simulation_id, for_update=True)

    @staticmethod
    def farm_exists(session: Session, farm_id: uuid.UUID) -> bool:
        stmt = select(Farm.id).where(Farm.id == farm_id)
        return session.execute(stmt).scalar_one_or_none() is not None

    @staticmethod
    def list_runs_for_farm(
        session: Session,
        farm_id: uuid.UUID,
        *,
        limit: int = 100,
        offset: int = 0,
    ) -> tuple[list[SimulationRun], int]:
        total = int(
            session.execute(
                select(func.count(SimulationRun.id)).where(SimulationRun.farm_id == farm_id)
            ).scalar_one()
        )
        rows = (
            session.execute(
                select(SimulationRun)
                .where(SimulationRun.farm_id == farm_id)
                .order_by(SimulationRun.created_at.desc(), SimulationRun.id.desc())
                .limit(limit)
                .offset(offset)
            )
            .scalars()
            .all()
        )
        return list(rows), total
