"""Repositories for worker events and sensor readings."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from farmlab_shared.db.models.runs import SensorReading, WorkerEvent


class EventRepository:
    """Data access methods for ``worker_events`` and ``sensor_readings``."""

    @staticmethod
    def insert_event_idempotent(
        session: Session,
        *,
        event_id: uuid.UUID,
        worker_id: str,
        simulation_id: uuid.UUID | None,
        sequence: int | None,
        event_type: str,
    ) -> bool:
        """Insert a ``worker_events`` row once.

        Returns ``True`` if inserted, or ``False`` when ``event_id`` already exists.
        """

        stmt = (
            pg_insert(WorkerEvent)
            .values(
                event_id=event_id,
                worker_id=worker_id,
                simulation_id=simulation_id,
                sequence=sequence,
                type=event_type,
            )
            .on_conflict_do_nothing(index_elements=[WorkerEvent.event_id])
            .returning(WorkerEvent.event_id)
        )
        inserted = session.execute(stmt).scalar_one_or_none()
        return inserted is not None

    @staticmethod
    def insert_sensor_reading(
        session: Session,
        *,
        event_id: uuid.UUID,
        simulated_time: datetime,
        sensors: dict[str, Any],
    ) -> SensorReading:
        reading = SensorReading(
            event_id=event_id,
            simulated_time=simulated_time,
            temperature_c=float(sensors["temperature_c"]),
            air_humidity_percent=float(sensors["air_humidity_percent"]),
            light_lux=float(sensors["light_lux"]),
            rainfall_mm_h=float(sensors["rainfall_mm_h"]),
            wind_speed_m_s=float(sensors["wind_speed_m_s"]),
            soil_moisture_percent=float(sensors["soil_moisture_percent"]),
            nitrogen_mg_kg=float(sensors["nitrogen_mg_kg"]),
            phosphorus_mg_kg=float(sensors["phosphorus_mg_kg"]),
            potassium_mg_kg=float(sensors["potassium_mg_kg"]),
        )
        session.add(reading)
        session.flush()
        return reading
