"""History response types."""

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel


class RunSummary(BaseModel):
    id: UUID
    status: str
    created_at: datetime


class RunPage(BaseModel):
    items: list[RunSummary]
    total: int
    limit: int
    offset: int


class SensorReading(BaseModel):
    event_id: UUID
    sequence: int
    simulated_time: datetime
    received_at: datetime
    sensors: dict[str, float]


class HistoryCommand(BaseModel):
    command_id: UUID
    type: str
    payload: dict[str, Any]
    status: str
    created_at: datetime
    finished_at: datetime | None


class RunHistory(BaseModel):
    simulation_id: UUID
    sensor_readings: list[SensorReading]
    commands: list[HistoryCommand]
    limit: int
    offset: int
