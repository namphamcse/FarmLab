"""Farm queries against the tables owned by the MVP migrations."""

from uuid import UUID

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from .models import Farm


def get_farm(session: Session, farm_id: UUID, *, lock: bool = False) -> Farm | None:
    query = select(Farm).where(Farm.id == farm_id)
    if lock:
        query = query.with_for_update()
    return session.scalar(query)


def list_farms(session: Session, limit: int, offset: int) -> tuple[list[Farm], int]:
    query = select(Farm).order_by(Farm.created_at, Farm.id).limit(limit).offset(offset)
    return list(session.scalars(query)), session.scalar(select(func.count()).select_from(Farm)) or 0


def has_active_run(session: Session, farm_id: UUID) -> bool:
    return bool(session.scalar(
        text(
            "SELECT EXISTS (SELECT 1 FROM simulation_runs WHERE farm_id = :farm_id "
            "AND (status IN ('RUNNING', 'PAUSED') OR pending_command_id IS NOT NULL))"
        ),
        {"farm_id": farm_id},
    ))
