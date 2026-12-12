"""Farm configuration and REST response schemas."""

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, StringConstraints, model_validator

def json_number(value):
    if type(value) not in (int, float):
        raise ValueError("Expected a JSON number")
    return value


Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
Area = Annotated[float, Field(gt=0, allow_inf_nan=False), BeforeValidator(json_number)]
Moisture = Annotated[float, Field(ge=0, le=100, allow_inf_nan=False), BeforeValidator(json_number)]
Seed = Annotated[int, Field(ge=0, strict=True)]
Weather = Literal["sunny", "cloudy", "rainy", "storm"]
Soil = Literal["sandy", "loam", "clay"]
Speed = Annotated[Literal[1, 60, 360], BeforeValidator(json_number)]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SoilConfig(Input):
    type: Soil
    initial_moisture_percent: Moisture


class SimulationConfig(Input):
    speed_multiplier: Speed
    random_seed: Seed


class FarmConfig(Input):
    name: Name
    area_m2: Area
    weather: Weather
    soil: SoilConfig
    simulation: SimulationConfig


class PartialInput(Input):
    @model_validator(mode="after")
    def reject_null(self):
        if any(getattr(self, key) is None for key in self.model_fields_set):
            raise ValueError("Omit fields that should stay unchanged")
        return self


class SoilPatch(PartialInput):
    type: Soil | None = None
    initial_moisture_percent: Moisture | None = None


class SimulationPatch(PartialInput):
    speed_multiplier: Speed | None = None
    random_seed: Seed | None = None


class FarmPatch(PartialInput):
    name: Name | None = None
    area_m2: Area | None = None
    weather: Weather | None = None
    soil: SoilPatch | None = None
    simulation: SimulationPatch | None = None


class FarmOpenRun(BaseModel):
    status: Literal["READY", "RUNNING", "PAUSED"]
    worker_id: str | None
    has_pending_command: bool


class FarmRead(FarmConfig):
    id: UUID
    created_at: datetime
    updated_at: datetime
    open_run: FarmOpenRun | None = None


class FarmPage(BaseModel):
    items: list[FarmRead]
    total: int
    limit: int
    offset: int
