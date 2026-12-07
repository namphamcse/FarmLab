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
        """Fetch and row-lock a Farm so lifecycle Start/Reset serializes with F1 PATCH.

        # TODO(F1-integration): Switch to F1's canonical Farm model/repository
        # if F1 exposes a dedicated lock helper.
        """

        stmt = select(Farm).where(Farm.id == farm_id).with_for_update()
        return session.execute(stmt).scalar_one_or_none()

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
