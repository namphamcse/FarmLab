"""Validate filters and assemble paginated sensor and command history."""

from datetime import datetime
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy.orm import Session

from . import repository
from .schemas import HistoryCommand, RunHistory, SensorReading

SENSOR_FIELDS = (
    "temperature_c", "air_humidity_percent", "light_lux", "rainfall_mm_h",
    "wind_speed_m_s", "soil_moisture_percent", "nitrogen_mg_kg",
    "phosphorus_mg_kg", "potassium_mg_kg",
)


def get_history(
    db: Session, simulation_id: UUID, start: datetime | None, end: datetime | None,
    limit: int, offset: int,
    *, newest_readings_first: bool = False,
) -> RunHistory:
    if start is not None and end is not None and start > end:
        raise HTTPException(422, ("INVALID_TIME_RANGE", "from must be before or equal to to"))
    if not repository.run_exists(db, simulation_id):
        raise HTTPException(404, ("SIMULATION_NOT_FOUND", "Simulation does not exist"))
    readings, commands = repository.read_history(db, {
        "id": simulation_id, "start": start, "end": end, "limit": limit, "offset": offset,
    }, newest_readings_first=newest_readings_first)
    return RunHistory(
        simulation_id=simulation_id, limit=limit, offset=offset,
        sensor_readings=[
            SensorReading(
                event_id=row["event_id"], sequence=row["sequence"],
                simulated_time=row["simulated_time"], received_at=row["received_at"],
                sensors={key: row[key] for key in SENSOR_FIELDS},
            )
            for row in readings
        ],
        commands=[HistoryCommand.model_validate(row) for row in commands],
    )
