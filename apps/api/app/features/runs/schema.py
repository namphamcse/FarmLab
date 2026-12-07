"""Pydantic request and response schemas for F3 simulation lifecycle and Workers."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

RunStatusLiteral = Literal["READY", "RUNNING", "PAUSED", "STOPPED"]
StopReasonLiteral = Literal["user_stop", "worker_lost"]
CommandStatusLiteral = Literal["pending_publish", "queued", "applied", "failed"]
WorkerOnlineLiteral = Literal["ONLINE", "OFFLINE"]


def _validate_utc_datetime(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None or value.utcoffset() != timedelta(0):
        raise ValueError("Timestamp must be timezone-aware UTC (e.g. ending with 'Z').")
    return value.astimezone(timezone.utc)


class StartSimulationRequest(BaseModel):
    """Body for ``POST /api/farms/{farm_id}/simulations`` and ``POST /api/simulations/{id}/start``."""

    model_config = ConfigDict(extra="forbid")

    command_id: uuid.UUID = Field(default_factory=uuid.uuid4)
    simulated_time: datetime | None = None

    @field_validator("simulated_time")
    @classmethod
    def _ensure_utc(cls, value: datetime | None) -> datetime | None:
        return _validate_utc_datetime(value)

    @property
    def simulated_time_provided(self) -> bool:
        return "simulated_time" in self.model_fields_set and self.simulated_time is not None


class LifecycleCommandRequest(BaseModel):
    """Body for ``POST /api/simulations/{id}/pause|resume|stop``."""

    model_config = ConfigDict(extra="forbid")

    command_id: uuid.UUID = Field(default_factory=uuid.uuid4)


class ResetSimulationRequest(BaseModel):
    """Optional body for ``POST /api/simulations/{id}/reset``."""

    model_config = ConfigDict(extra="forbid")

    simulated_time: datetime | None = None

    @field_validator("simulated_time")
    @classmethod
    def _ensure_utc(cls, value: datetime | None) -> datetime | None:
        return _validate_utc_datetime(value)


class SensorValuesSchema(BaseModel):
    """Nine sensor metrics defined in ``telemetry.schema.json``."""

    temperature_c: float
    air_humidity_percent: float
    light_lux: float
    rainfall_mm_h: float
    wind_speed_m_s: float
    soil_moisture_percent: float
    nitrogen_mg_kg: float
    phosphorus_mg_kg: float
    potassium_mg_kg: float


class LatestTelemetrySchema(BaseModel):
    """Most recent telemetry snapshot persisted for a simulation run."""

    event_id: uuid.UUID
    sequence: int
    simulated_time: str
    sensors: SensorValuesSchema


class SimulationCommandAcceptedResponse(BaseModel):
    """202 Accepted payload returned by lifecycle command endpoints."""

    simulation_id: uuid.UUID
    command_id: uuid.UUID
    farm_id: uuid.UUID
    worker_id: str | None
    status: RunStatusLiteral
    pending_command_id: uuid.UUID | None
    command_status: CommandStatusLiteral | None
    stop_reason: StopReasonLiteral | None = None


class SimulationDetailResponse(BaseModel):
    """Simulation run status, snapshot metadata and latest persisted sensors."""

    simulation_id: uuid.UUID
    farm_id: uuid.UUID
    worker_id: str | None
    status: RunStatusLiteral
    farm_config: dict[str, Any]
    initial_simulated_time: str
    pending_command_id: uuid.UUID | None
    last_lifecycle_sequence: int | None
    created_at: str
    started_at: str | None
    stopped_at: str | None
    stop_reason: StopReasonLiteral | None
    latest_telemetry: LatestTelemetrySchema | None = None


class SimulationListResponse(BaseModel):
    """Paginated list of simulation runs for a farm."""

    items: list[SimulationDetailResponse]
    total: int
    limit: int
    offset: int


class WorkerAssignedRunSchema(BaseModel):
    """Summary of an open simulation run assigned to a Worker."""

    simulation_id: uuid.UUID
    farm_id: uuid.UUID
    farm_name: str
    status: RunStatusLiteral
    pending_command_id: uuid.UUID | None
    created_at: str
    started_at: str | None


class WorkerNodeSchema(BaseModel):
    """Worker node online status and assigned active runs."""

    worker_id: str
    online: bool
    status: WorkerOnlineLiteral
    last_seen_at: str | None
    last_heartbeat_at: str | None
    run_count: int
    runs: list[WorkerAssignedRunSchema]


class WorkerListResponse(BaseModel):
    """Paginated Worker monitor response."""

    items: list[WorkerNodeSchema]
    total: int
    limit: int
    offset: int
