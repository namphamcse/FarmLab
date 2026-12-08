"""F2: soil water balance model (rain, evapotranspiration, capacity, and drainage)."""

from __future__ import annotations

import math

from config.parameters import DEFAULT_SOIL_PARAMS, SoilModelParams
from .core import FarmConfig, SimulationState, SoilBalance, WeatherReading


def _require_finite_non_negative(value: float, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError(f"{name} must be a finite number")
    if value < 0.0:
        raise ValueError(f"{name} must be >= 0")
    return float(value)


def compute_evapotranspiration_mm(
    soil_water_mm: float,
    weather: WeatherReading,
    delta_sim_seconds: float,
    *,
    config: FarmConfig,
    params: SoilModelParams = DEFAULT_SOIL_PARAMS,
) -> float:
    """Estimate actual evapotranspiration (mm) over delta_sim_seconds."""
    dt_seconds = _require_finite_non_negative(delta_sim_seconds, "delta_sim_seconds")
    if dt_seconds == 0.0 or soil_water_mm <= 0.0:
        return 0.0

    dt_hours = dt_seconds / 3600.0
    profile = params.profile_for(config["soil"]["type"])
    field_capacity_mm = params.soil_depth_mm * profile.field_capacity_percent / 100.0

    temp_factor = max(0.0, (float(weather.temperature_c) + 5.0) / 30.0)
    humidity_clamped = max(0.0, min(100.0, float(weather.air_humidity_percent)))
    humidity_factor = max(0.05, 1.0 - 0.75 * (humidity_clamped / 100.0))
    light_clamped = max(0.0, min(100_000.0, float(weather.light_lux)))
    light_factor = 0.4 + 0.6 * (light_clamped / 100_000.0)
    wind_clamped = max(0.0, min(15.0, float(weather.wind_speed_m_s)))
    wind_factor = 1.0 + 0.08 * wind_clamped
    moisture_factor = min(1.0, max(0.0, soil_water_mm / field_capacity_mm))

    potential_et_mm = (
        params.reference_et_mm_h
        * temp_factor
        * humidity_factor
        * light_factor
        * wind_factor
        * moisture_factor
        * dt_hours
    )
    return min(soil_water_mm, max(0.0, potential_et_mm))


def step(
    state: SimulationState,
    weather: WeatherReading,
    delta_sim_seconds: float,
    *,
    config: FarmConfig,
    params: SoilModelParams = DEFAULT_SOIL_PARAMS,
) -> SoilBalance:
    """Advance soil water balance for one simulation tick.

    Mass balance invariant:
        state.soil_water_mm + rainfall_mm == soil_water_mm + drainage_mm + et_mm
    """
    dt_seconds = _require_finite_non_negative(delta_sim_seconds, "delta_sim_seconds")
    rainfall_mm_h = _require_finite_non_negative(weather.rainfall_mm_h, "weather.rainfall_mm_h")
    initial_water_mm = _require_finite_non_negative(state.soil_water_mm, "state.soil_water_mm")

    dt_hours = dt_seconds / 3600.0
    rain_mm = rainfall_mm_h * dt_hours
    water_in_mm = initial_water_mm + rain_mm

    et_mm = compute_evapotranspiration_mm(
        water_in_mm,
        weather,
        dt_seconds,
        config=config,
        params=params,
    )
    water_after_et_mm = max(0.0, water_in_mm - et_mm)

    profile = params.profile_for(config["soil"]["type"])
    saturation_mm = params.soil_depth_mm * profile.saturation_percent / 100.0
    field_capacity_mm = params.soil_depth_mm * profile.field_capacity_percent / 100.0

    # Water exceeding saturation porosity leaves immediately as saturation excess.
    overflow_mm = max(0.0, water_after_et_mm - saturation_mm)
    water_capped_mm = water_after_et_mm - overflow_mm

    if dt_hours > 0.0 and water_capped_mm > field_capacity_mm:
        gravity_drain_mm = (water_capped_mm - field_capacity_mm) * (
            1.0 - math.exp(-profile.drainage_rate_per_hour * dt_hours)
        )
    else:
        gravity_drain_mm = 0.0

    drainage_mm = overflow_mm + gravity_drain_mm
    final_water_mm = max(0.0, min(params.soil_depth_mm, water_after_et_mm - drainage_mm))
    return SoilBalance(soil_water_mm=final_water_mm, drainage_mm=drainage_mm)
