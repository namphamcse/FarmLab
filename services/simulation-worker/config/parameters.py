"""Physical soil parameters, unit conversions, and state/telemetry helpers."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime
from types import MappingProxyType

from engine.core import (
    FarmConfig,
    NutrientStock,
    SimulationState,
    SoilType,
    WeatherReading,
)


@dataclass(frozen=True, slots=True)
class SoilProfile:
    """Soil-type specific hydraulic and retention characteristics."""

    bulk_density_kg_m3: float
    saturation_percent: float
    field_capacity_percent: float
    wilting_point_percent: float
    drainage_rate_per_hour: float
    leaching_multiplier: float


DEFAULT_SOIL_PROFILES: Mapping[SoilType, SoilProfile] = MappingProxyType(
    {
        "sandy": SoilProfile(
            bulk_density_kg_m3=1550.0,
            saturation_percent=38.0,
            field_capacity_percent=18.0,
            wilting_point_percent=8.0,
            drainage_rate_per_hour=0.60,
            leaching_multiplier=1.35,
        ),
        "loam": SoilProfile(
            bulk_density_kg_m3=1300.0,
            saturation_percent=46.0,
            field_capacity_percent=32.0,
            wilting_point_percent=14.0,
            drainage_rate_per_hour=0.30,
            leaching_multiplier=1.00,
        ),
        "clay": SoilProfile(
            bulk_density_kg_m3=1200.0,
            saturation_percent=52.0,
            field_capacity_percent=40.0,
            wilting_point_percent=22.0,
            drainage_rate_per_hour=0.12,
            leaching_multiplier=0.70,
        ),
    }
)


@dataclass(frozen=True, slots=True)
class SoilModelParams:
    """Shared physical constants and assumptions used across initialization, ticks, and telemetry."""

    soil_depth_mm: float = 200.0
    initial_nitrogen_mg_kg: float = 120.0
    initial_phosphorus_mg_kg: float = 45.0
    initial_potassium_mg_kg: float = 180.0
    # Elemental conversion factors from oxide label percentages:
    # P = 2 * 30.974 / 141.945 = 0.43642...
    # K = 2 * 39.098 / 94.196  = 0.83014...
    p_from_p2o5: float = 0.4364
    k_from_k2o: float = 0.8301
    reference_et_mm_h: float = 0.55
    nitrogen_uptake_per_hour: float = 0.0012
    phosphorus_uptake_per_hour: float = 0.0005
    potassium_uptake_per_hour: float = 0.0009
    nitrogen_leach_coeff: float = 0.45
    phosphorus_leach_coeff: float = 0.04
    potassium_leach_coeff: float = 0.20
    profiles: Mapping[SoilType, SoilProfile] = field(default=DEFAULT_SOIL_PROFILES)

    def profile_for(self, soil_type: SoilType) -> SoilProfile:
        """Return the soil profile for the given soil type."""
        try:
            return self.profiles[soil_type]
        except KeyError as exc:
            raise ValueError(f"Unsupported soil type: {soil_type!r}") from exc


DEFAULT_SOIL_PARAMS = SoilModelParams()


def dry_soil_mass_kg(
    config: FarmConfig,
    params: SoilModelParams = DEFAULT_SOIL_PARAMS,
) -> float:
    """Compute the dry mass (kg) of the simulated topsoil layer."""
    area_m2 = float(config["area_m2"])
    if area_m2 <= 0.0 or area_m2 == float("inf"):
        raise ValueError("config['area_m2'] must be positive and finite")
    if params.soil_depth_mm <= 0.0 or params.soil_depth_mm == float("inf"):
        raise ValueError("params.soil_depth_mm must be positive and finite")
    profile = params.profile_for(config["soil"]["type"])
    volume_m3 = area_m2 * (params.soil_depth_mm / 1000.0)
    return volume_m3 * profile.bulk_density_kg_m3


def initial_nutrient_stock(
    config: FarmConfig,
    params: SoilModelParams = DEFAULT_SOIL_PARAMS,
) -> NutrientStock:
    """Compute initial elemental N/P/K stock (grams) matching baseline mg/kg concentrations."""
    mass_kg = dry_soil_mass_kg(config, params)
    return NutrientStock(
        nitrogen_g=params.initial_nitrogen_mg_kg * mass_kg / 1000.0,
        phosphorus_g=params.initial_phosphorus_mg_kg * mass_kg / 1000.0,
        potassium_g=params.initial_potassium_mg_kg * mass_kg / 1000.0,
    )


def initialize_simulation_state(
    config: FarmConfig,
    *,
    simulated_time: datetime,
    params: SoilModelParams = DEFAULT_SOIL_PARAMS,
) -> SimulationState:
    """Initialize SimulationState using a single consistent SoilModelParams set."""
    return SimulationState.from_config(
        config,
        simulated_time=simulated_time,
        soil_depth_mm=params.soil_depth_mm,
        initial_nutrients=initial_nutrient_stock(config, params),
    )


def to_telemetry_sensors(
    state: SimulationState,
    config: FarmConfig,
    *,
    weather: WeatherReading | None = None,
    params: SoilModelParams = DEFAULT_SOIL_PARAMS,
) -> dict[str, float]:
    """Convert SimulationState into the 9 telemetry sensor measurements."""
    active_weather = weather if weather is not None else state.weather_reading
    if active_weather is None:
        raise ValueError("WeatherReading is required to emit telemetry sensors")

    mass_kg = dry_soil_mass_kg(config, params)
    soil_moisture_percent = max(
        0.0,
        min(100.0, (state.soil_water_mm / params.soil_depth_mm) * 100.0),
    )
    return {
        "temperature_c": float(active_weather.temperature_c),
        "air_humidity_percent": float(active_weather.air_humidity_percent),
        "light_lux": float(active_weather.light_lux),
        "rainfall_mm_h": float(active_weather.rainfall_mm_h),
        "wind_speed_m_s": float(active_weather.wind_speed_m_s),
        "soil_moisture_percent": soil_moisture_percent,
        "nitrogen_mg_kg": max(0.0, state.nutrients.nitrogen_g * 1000.0 / mass_kg),
        "phosphorus_mg_kg": max(0.0, state.nutrients.phosphorus_g * 1000.0 / mass_kg),
        "potassium_mg_kg": max(0.0, state.nutrients.potassium_g * 1000.0 / mass_kg),
    }
