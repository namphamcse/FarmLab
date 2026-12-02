"""State and data passed between the MVP simulation models."""

from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from typing import Literal, Self, TypedDict, Unpack

WeatherPreset = Literal["sunny", "cloudy", "rainy", "storm"]
SoilType = Literal["sandy", "loam", "clay"]


class FarmSoilConfig(TypedDict):
    type: SoilType
    initial_moisture_percent: float


class FarmSimulationConfig(TypedDict):
    speed_multiplier: Literal[1, 60, 360]
    random_seed: int


class FarmConfig(TypedDict):
    name: str
    area_m2: float
    weather: WeatherPreset
    soil: FarmSoilConfig
    simulation: FarmSimulationConfig


@dataclass(frozen=True, slots=True)
class WeatherReading:
    temperature_c: float
    air_humidity_percent: float
    light_lux: float
    rainfall_mm_h: float
    wind_speed_m_s: float


@dataclass(frozen=True, slots=True)
class NutrientStock:
    """Elemental mass of N, P and K in the entire simulated soil layer."""

    nitrogen_g: float
    phosphorus_g: float
    potassium_g: float


@dataclass(frozen=True, slots=True)
class SoilBalance:
    """Water stored at the end of a tick and water drained during that tick."""

    soil_water_mm: float
    drainage_mm: float


class StateUpdates(TypedDict, total=False):
    simulated_time: datetime
    weather_preset: WeatherPreset
    weather_reading: WeatherReading | None
    soil_water_mm: float
    nutrients: NutrientStock


@dataclass(frozen=True, slots=True)
class SimulationState:
    simulated_time: datetime
    weather_preset: WeatherPreset
    soil_water_mm: float
    nutrients: NutrientStock
    weather_reading: WeatherReading | None = None

    @classmethod
    def from_config(
        cls,
        config: FarmConfig,
        *,
        simulated_time: datetime,
        soil_depth_mm: float,
        initial_nutrients: NutrientStock,
    ) -> Self:
        """Initialize from a validated farm snapshot and the chosen soil profile."""
        if simulated_time.utcoffset() != timedelta(0):
            raise ValueError("simulated_time must be timezone-aware UTC")
        if not 0 < soil_depth_mm < float("inf"):
            raise ValueError("soil_depth_mm must be positive and finite")
        return cls(
            simulated_time=simulated_time,
            weather_preset=config["weather"],
            soil_water_mm=soil_depth_mm * config["soil"]["initial_moisture_percent"] / 100,
            nutrients=initial_nutrients,
        )

    def with_updates(self, **changes: Unpack[StateUpdates]) -> Self:
        return replace(self, **changes)
