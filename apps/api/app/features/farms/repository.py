"""Farm queries against the tables owned by the MVP migrations."""

from uuid import UUID

from sqlalchemy import and_, func, select, text
from sqlalchemy.orm import Session

from farmlab_shared.db.models.runs import SimulationRun

from .models import Farm


def get_farm(session: Session, farm_id: UUID, *, lock: bool = False) -> Farm | None:
    query = select(Farm).where(Farm.id == farm_id)
    if lock:
        query = query.with_for_update()
    return session.scalar(query)


def list_farms(
    session: Session, limit: int, offset: int,
) -> tuple[list[tuple[Farm, SimulationRun | None]], int]:
    query = (
        select(Farm, SimulationRun)
        .outerjoin(SimulationRun, and_(
            SimulationRun.farm_id == Farm.id,
            SimulationRun.status != "STOPPED",
        ))
        .order_by(Farm.created_at, Farm.id)
        .limit(limit)
        .offset(offset)
    )
    rows = [(farm, run) for farm, run in session.execute(query)]
    total = session.scalar(select(func.count()).select_from(Farm)) or 0
    return rows, total


def has_active_run(session: Session, farm_id: UUID) -> bool:
    return bool(session.scalar(
        text(
            "SELECT EXISTS (SELECT 1 FROM simulation_runs WHERE farm_id = :farm_id "
            "AND (status IN ('RUNNING', 'PAUSED') OR pending_command_id IS NOT NULL))"
        ),
        {"farm_id": farm_id},
    ))
