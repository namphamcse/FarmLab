"""F2: Pydantic v2 schemas for action command validation, responses, and errors."""

from __future__ import annotations

import math
from datetime import UTC, datetime
from typing import Annotated, Any, Literal, Union
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_serializer, field_validator, model_validator

ActionType = Literal["IRRIGATE", "FERTILIZE", "CHANGE_WEATHER"]
CommandStatus = Literal["pending_publish", "queued", "applied", "failed"]
FailureSource = Literal["publish", "worker", "worker_lost"]
WeatherPreset = Literal["sunny", "cloudy", "rainy", "storm"]


def _validate_finite_number(value: Any, *, field_name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{field_name} must be a finite number")
    numeric = float(value)
    if not math.isfinite(numeric):
        raise ValueError(f"{field_name} must be finite")
    return numeric


def _format_utc_z(dt: datetime) -> str:
    utc_dt = dt.astimezone(UTC) if dt.tzinfo is not None else dt.replace(tzinfo=UTC)
    return utc_dt.isoformat().replace("+00:00", "Z")


class IrrigatePayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    water_liters: float = Field(..., gt=0)

    @field_validator("water_liters", mode="before")
    @classmethod
    def check_finite_water(cls, value: Any) -> float:
        return _validate_finite_number(value, field_name="water_liters")


class FertilizePayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    fertilizer_kg: float = Field(..., gt=0)
    n_percent: float = Field(..., ge=0, le=100)
    p2o5_percent: float = Field(..., ge=0, le=100)
    k2o_percent: float = Field(..., ge=0, le=100)

    @field_validator("fertilizer_kg", "n_percent", "p2o5_percent", "k2o_percent", mode="before")
    @classmethod
    def check_finite_fields(cls, value: Any, info) -> float:
        return _validate_finite_number(value, field_name=info.field_name or "value")

    @model_validator(mode="after")
    def check_percentage_sum(self) -> FertilizePayload:
        total = self.n_percent + self.p2o5_percent + self.k2o_percent
        if total <= 0.0:
            raise ValueError("n_percent + p2o5_percent + k2o_percent must be > 0")
        if total > 100.0 + 1e-9:
            raise ValueError("n_percent + p2o5_percent + k2o_percent must be <= 100")
        return self


class ChangeWeatherPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    weather: WeatherPreset


class IrrigateActionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    command_id: UUID
    type: Literal["IRRIGATE"]
    payload: IrrigatePayload


class FertilizeActionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    command_id: UUID
    type: Literal["FERTILIZE"]
    payload: FertilizePayload


class ChangeWeatherActionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    command_id: UUID
    type: Literal["CHANGE_WEATHER"]
    payload: ChangeWeatherPayload


ActionCreateRequest = Annotated[
    Union[IrrigateActionRequest, FertilizeActionRequest, ChangeWeatherActionRequest],
    Field(discriminator="type"),
]


class ActionCommandResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    command_id: UUID
    simulation_id: UUID
    type: ActionType
    payload: dict[str, Any]
    status: CommandStatus
    created_at: datetime
    finished_at: datetime | None = None
    failure_source: FailureSource | None = None
    error_code: str | None = None
    error_message: str | None = None

    @field_validator("created_at", "finished_at", mode="before")
    @classmethod
    def ensure_utc_datetime(cls, value: datetime | None) -> datetime | None:
        if value is None:
            return None
        if isinstance(value, str):
            return datetime.fromisoformat(value.replace("Z", "+00:00"))
        if value.tzinfo is None:
            return value.replace(tzinfo=UTC)
        return value.astimezone(UTC)

    @field_serializer("created_at", "finished_at", when_used="json")
    def serialize_utc_z(self, value: datetime | None) -> str | None:
        if value is None:
            return None
        return _format_utc_z(value)


class ActionCommandListResponse(BaseModel):
    items: list[ActionCommandResponse]
    total: int
    limit: int
    offset: int


class ApiErrorDetail(BaseModel):
    code: str
    message: str
    details: dict[str, Any] = Field(default_factory=dict)


class ApiErrorResponse(BaseModel):
    error: ApiErrorDetail
    request_id: str


def build_command_envelope(
    *,
    command_id: UUID,
    simulation_id: UUID,
    action_type: ActionType,
    payload: dict[str, Any],
    created_at: datetime,
) -> dict[str, Any]:
    """Build the RabbitMQ command envelope conforming to `command.schema.json`."""
    return {
        "command_id": str(command_id),
        "simulation_id": str(simulation_id),
        "type": action_type,
        "payload": payload,
        "created_at": _format_utc_z(created_at),
    }
