"""Read existing F2/F3 tables without declaring duplicate mappings."""

from uuid import UUID

from sqlalchemy import text
from sqlalchemy.orm import Session


def run_exists(db: Session, simulation_id: UUID) -> bool:
    return bool(db.scalar(
        text("SELECT EXISTS (SELECT 1 FROM simulation_runs WHERE id = :id)"),
        {"id": simulation_id},
    ))


def list_runs(db: Session, farm_id: UUID, limit: int, offset: int):
    params = {"id": farm_id, "limit": limit, "offset": offset}
    total = db.scalar(text("SELECT count(*) FROM simulation_runs WHERE farm_id = :id"), params)
    rows = db.execute(text(
        "SELECT id, status, created_at FROM simulation_runs WHERE farm_id = :id "
        "ORDER BY created_at DESC, id DESC LIMIT :limit OFFSET :offset"
    ), params).mappings().all()
    return rows, total or 0


def _history_rows(db: Session, *, source: str, time_column: str, order: str, params: dict):
    conditions = ["simulation_id = :id"]
    for bound, operator in (("start", ">="), ("end", "<=")):
        if params[bound] is not None:
            conditions.append(f"{time_column} {operator} :{bound}")
    where = " AND ".join(conditions)
    return db.execute(text(
        f"{source} WHERE {where} ORDER BY {order} LIMIT :limit OFFSET :offset"
    ), params).mappings().all()


def read_history(db: Session, params: dict, *, newest_readings_first: bool = False):
    readings = _history_rows(
        db,
        source=(
            "SELECT s.*, e.sequence, e.received_at FROM sensor_readings s "
            "JOIN worker_events e USING (event_id)"
        ),
        time_column="e.received_at",
        order="e.sequence DESC" if newest_readings_first else "e.sequence",
        params=params,
    )
    commands = _history_rows(
        db,
        source=(
            "SELECT command_id, type, payload, status, created_at, finished_at "
            "FROM simulation_commands"
        ),
        time_column="created_at", order="created_at, command_id", params=params,
    )
    return readings, commands
