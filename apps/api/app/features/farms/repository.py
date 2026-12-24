"""Farm queries against the tables owned by the MVP migrations."""

from uuid import UUID

from sqlalchemy import and_, delete, func, select, text, update
from sqlalchemy.orm import Session

from farmlab_shared.db.models.command import SimulationCommand
from farmlab_shared.db.models.runs import SensorReading, SimulationRun, WorkerEvent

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


def delete_farms_cascade(session: Session, farm_ids: list[UUID]) -> int:
    """Delete farms and all dependent runs, commands, events, and sensor readings."""
    if not farm_ids:
        return 0
    run_ids_sq = select(SimulationRun.id).where(SimulationRun.farm_id.in_(farm_ids))
    event_ids_sq = select(WorkerEvent.event_id).where(WorkerEvent.simulation_id.in_(run_ids_sq))

    session.execute(
        update(SimulationRun)
        .where(SimulationRun.farm_id.in_(farm_ids))
        .values(pending_command_id=None)
    )
    session.execute(delete(SensorReading).where(SensorReading.event_id.in_(event_ids_sq)))
    session.execute(delete(WorkerEvent).where(WorkerEvent.simulation_id.in_(run_ids_sq)))
    session.execute(delete(SimulationCommand).where(SimulationCommand.simulation_id.in_(run_ids_sq)))
    session.execute(delete(SimulationRun).where(SimulationRun.farm_id.in_(farm_ids)))
    result = session.execute(delete(Farm).where(Farm.id.in_(farm_ids)))
    return int(result.rowcount or 0)
