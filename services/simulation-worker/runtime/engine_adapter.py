"""Engine adapter decoupling F3 Worker runtime from F1/F2 physics models.

Contract tick order (shared/contracts/README.md):
``weather (F1) -> soil (F2) -> nutrients (F2) -> advance simulated_time``

 Telemetry conversions:
- ``soil_moisture_percent = soil_water_mm / soil_depth_mm * 100``
- ``nutrient_mg_kg = elemental_grams * 1000 / dry_soil_mass_kg``
"""

from __future__ import annotations

import math
from datetime import datetime, timedelta, timezone
from typing import Any, Protocol

import numpy as np

from engine.core import (
    FarmConfig,
    NutrientStock,
    SimulationState,
    SoilType,
    WeatherPreset,
    WeatherReading,
)

VALID_WEATHER_PRESETS: tuple[WeatherPreset, ...] = ("sunny", "cloudy", "rainy", "storm")
VALID_SOIL_TYPES: tuple[SoilType, ...] = ("sandy", "loam", "clay")

# TODO(F2-integration): Replace with F2's physical parameter config in services/simulation-worker/config/.
DEFAULT_SOIL_DEPTH_MM = 200.0
SOIL_BULK_DENSITY_KG_M3: dict[SoilType, float] = {
    "sandy": 1550.0,
    "loam": 1350.0,
    "clay": 1200.0,
}
INITIAL_NPK_MG_KG = (120.0, 45.0, 180.0)
P2O5_TO_ELEMENTAL_P = 0.4364
K2O_TO_ELEMENTAL_K = 0.8301

# TODO(F1-integration): Replace preset baselines with F1's weather model.
_WEATHER_BASELINES: dict[WeatherPreset, tuple[float, float, float, float, float]] = {
    # (temp_c, air_humidity_pct, peak_light_lux, rainfall_mm_h, wind_speed_m_s)
    "sunny": (31.5, 62.0, 62000.0, 0.0, 2.2),
    "cloudy": (27.0, 74.0, 24000.0, 0.0, 3.1),
    "rainy": (24.5, 88.0, 9500.0, 6.0, 4.5),
    "storm": (22.5, 94.0, 3500.0, 22.0, 9.8),
}


class ActionValidationError(ValueError):
    """Raised when an action command fails domain validation on the Worker."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class EngineAdapter(Protocol):
    """Interface between F3's session runner and the F1/F2 simulation models."""

    @property
    def soil_depth_mm(self) -> float: ...

    def initial_state(
        self,
        config: FarmConfig,
        *,
        simulated_time: datetime,
    ) -> SimulationState: ...

    def step(
        self,
        state: SimulationState,
        *,
        config: FarmConfig,
        rng: np.random.Generator,
        dt_seconds: float,
    ) -> SimulationState: ...

    def apply_action(
        self,
        state: SimulationState,
        *,
        config: FarmConfig,
        action_type: str,
        payload: dict[str, Any],
    ) -> SimulationState: ...

    def to_sensors(
        self,
        state: SimulationState,
        *,
        config: FarmConfig,
    ) -> dict[str, float]: ...


class MockEngine:
    """Deterministic contract-compliant engine used until F1 and F2 models are merged.

    # TODO(F1-integration): Delegate weather generation and clock progression to F1's engine module.
    # TODO(F2-integration): Delegate soil water balance, NPK dynamics and action application to F2's engine module.
    """

    def __init__(self, *, soil_depth_mm: float = DEFAULT_SOIL_DEPTH_MM) -> None:
        self._soil_depth_mm = soil_depth_mm

    @property
    def soil_depth_mm(self) -> float:
        return self._soil_depth_mm

    def dry_soil_mass_kg(self, config: FarmConfig) -> float:
        """Compute dry soil mass (kg) of the simulated soil layer."""

        soil_type = config["soil"]["type"]
        density = SOIL_BULK_DENSITY_KG_M3[soil_type]
        volume_m3 = float(config["area_m2"]) * (self._soil_depth_mm / 1000.0)
        return volume_m3 * density

    def initial_state(
        self,
        config: FarmConfig,
        *,
        simulated_time: datetime,
    ) -> SimulationState:
        dry_mass = self.dry_soil_mass_kg(config)
        n_mg, p_mg, k_mg = INITIAL_NPK_MG_KG
        initial_nutrients = NutrientStock(
            nitrogen_g=n_mg * dry_mass / 1000.0,
            phosphorus_g=p_mg * dry_mass / 1000.0,
            potassium_g=k_mg * dry_mass / 1000.0,
        )
        return SimulationState.from_config(
            config,
            simulated_time=simulated_time.astimezone(timezone.utc),
            soil_depth_mm=self._soil_depth_mm,
            initial_nutrients=initial_nutrients,
        )

    def _generate_weather(
        self,
        preset: WeatherPreset,
        simulated_time: datetime,
        rng: np.random.Generator,
    ) -> WeatherReading:
        # TODO(F1-integration): Replace with F1's weather generator.
        base_temp, base_hum, peak_lux, base_rain, base_wind = _WEATHER_BASELINES[preset]
        hour = simulated_time.hour + simulated_time.minute / 60.0

        # Daylight curve between 06:00 and 18:00 UTC; 0 lux at night.
        if 6.0 <= hour <= 18.0:
            daylight_factor = math.sin(math.pi * (hour - 6.0) / 12.0)
        else:
            daylight_factor = 0.0

        temp_c = round(
            base_temp + 2.5 * daylight_factor + float(rng.normal(0.0, 0.3)),
            2,
        )
        air_humidity = round(
            min(100.0, max(0.0, base_hum - 5.0 * daylight_factor + float(rng.normal(0.0, 1.0)))),
            2,
        )
        light_lux = (
            round(max(0.0, peak_lux * daylight_factor * float(rng.uniform(0.95, 1.05))), 1)
            if daylight_factor > 0.0
            else 0.0
        )
        if base_rain > 0.0:
            rainfall = round(max(0.0, base_rain * float(rng.uniform(0.85, 1.15))), 2)
        else:
            rainfall = 0.0
        wind_speed = round(max(0.0, base_wind + float(rng.normal(0.0, 0.25))), 2)

        return WeatherReading(
            temperature_c=temp_c,
            air_humidity_percent=air_humidity,
            light_lux=light_lux,
            rainfall_mm_h=rainfall,
            wind_speed_m_s=wind_speed,
        )

    def step(
        self,
        state: SimulationState,
        *,
        config: FarmConfig,
        rng: np.random.Generator,
        dt_seconds: float,
    ) -> SimulationState:
        next_time = state.simulated_time + timedelta(seconds=dt_seconds)
        hours = max(0.0, dt_seconds / 3600.0)

        # 1. Weather (TODO F1)
        weather = self._generate_weather(state.weather_preset, next_time, rng)

        # 2. Soil water balance (TODO F2)
        rain_in_mm = weather.rainfall_mm_h * hours
        evap_mm_per_hour = max(0.05, 0.18 * (weather.temperature_c / 30.0))
        evap_mm = evap_mm_per_hour * hours
        raw_water_mm = state.soil_water_mm + rain_in_mm - evap_mm
        drainage_mm = max(0.0, raw_water_mm - self._soil_depth_mm)
        next_water_mm = min(self._soil_depth_mm, max(0.0, raw_water_mm))

        # 3. Nutrients (TODO F2)
        leach_ratio = min(0.05, drainage_mm / (self._soil_depth_mm * 5.0)) if drainage_mm > 0 else 0.0
        uptake_factor = 0.0004 * hours
        next_nutrients = NutrientStock(
            nitrogen_g=max(0.0, state.nutrients.nitrogen_g * (1.0 - uptake_factor - leach_ratio)),
            phosphorus_g=max(
                0.0, state.nutrients.phosphorus_g * (1.0 - uptake_factor * 0.4 - leach_ratio * 0.2)
            ),
            potassium_g=max(
                0.0, state.nutrients.potassium_g * (1.0 - uptake_factor * 0.7 - leach_ratio * 0.5)
            ),
        )

        return state.with_updates(
            simulated_time=next_time,
            weather_reading=weather,
            soil_water_mm=next_water_mm,
            nutrients=next_nutrients,
        )

    def apply_action(
        self,
        state: SimulationState,
        *,
        config: FarmConfig,
        action_type: str,
        payload: dict[str, Any],
    ) -> SimulationState:
        # TODO(F2-integration): Replace IRRIGATE and FERTILIZE formulas with F2's action model.
        if action_type == "IRRIGATE":
            water_liters = payload.get("water_liters")
            if (
                not isinstance(water_liters, (int, float))
                or isinstance(water_liters, bool)
                or not math.isfinite(float(water_liters))
                or float(water_liters) <= 0.0
            ):
                raise ActionValidationError(
                    "INVALID_WATER_AMOUNT",
                    "water_liters must be a finite positive number.",
                )
            area_m2 = float(config["area_m2"])
            added_mm = float(water_liters) / area_m2
            new_water_mm = min(self._soil_depth_mm, state.soil_water_mm + added_mm)
            return state.with_updates(soil_water_mm=new_water_mm)

        if action_type == "FERTILIZE":
            kg = payload.get("fertilizer_kg")
            n_pct = payload.get("n_percent")
            p2o5_pct = payload.get("p2o5_percent")
            k2o_pct = payload.get("k2o_percent")
            values = (kg, n_pct, p2o5_pct, k2o_pct)
            if any(
                not isinstance(v, (int, float))
                or isinstance(v, bool)
                or not math.isfinite(float(v))
                for v in values
            ):
                raise ActionValidationError(
                    "INVALID_FERTILIZER_PAYLOAD",
                    "Fertilizer values must be finite numbers.",
                )
            kg_f = float(kg)  # type: ignore[arg-type]
            n_f = float(n_pct)  # type: ignore[arg-type]
            p2o5_f = float(p2o5_pct)  # type: ignore[arg-type]
            k2o_f = float(k2o_pct)  # type: ignore[arg-type]
            if kg_f <= 0.0:
                raise ActionValidationError(
                    "INVALID_FERTILIZER_AMOUNT",
                    "fertilizer_kg must be greater than 0.",
                )
            if any(pct < 0.0 or pct > 100.0 for pct in (n_f, p2o5_f, k2o_f)):
                raise ActionValidationError(
                    "INVALID_NPK_PERCENT",
                    "Each nutrient percentage must be between 0 and 100.",
                )
            if n_f + p2o5_f + k2o_f > 100.0 + 1e-9:
                raise ActionValidationError(
                    "NPK_SUM_EXCEEDED",
                    "Sum of n_percent, p2o5_percent and k2o_percent must not exceed 100.",
                )

            total_grams = kg_f * 1000.0
            added_n_g = total_grams * (n_f / 100.0)
            added_p_g = total_grams * (p2o5_f / 100.0) * P2O5_TO_ELEMENTAL_P
            added_k_g = total_grams * (k2o_f / 100.0) * K2O_TO_ELEMENTAL_K

            return state.with_updates(
                nutrients=NutrientStock(
                    nitrogen_g=state.nutrients.nitrogen_g + added_n_g,
                    phosphorus_g=state.nutrients.phosphorus_g + added_p_g,
                    potassium_g=state.nutrients.potassium_g + added_k_g,
                )
            )

        if action_type == "CHANGE_WEATHER":
            # TODO(F1-integration): Coordinate weather preset transition with F1's weather engine.
            preset = payload.get("weather")
            if preset not in VALID_WEATHER_PRESETS:
                raise ActionValidationError(
                    "INVALID_WEATHER_PRESET",
                    f"Unsupported weather preset: {preset!r}.",
                )
            return state.with_updates(weather_preset=preset)

        raise ActionValidationError(
            "UNSUPPORTED_ACTION",
            f"Unsupported action command type: {action_type!r}.",
        )

    def to_sensors(
        self,
        state: SimulationState,
        *,
        config: FarmConfig,
    ) -> dict[str, float]:
        dry_mass = self.dry_soil_mass_kg(config)
        weather = state.weather_reading
        if weather is None:
            base_temp, base_hum, peak_lux, base_rain, base_wind = _WEATHER_BASELINES[
                state.weather_preset
            ]
            weather = WeatherReading(
                temperature_c=base_temp,
                air_humidity_percent=base_hum,
                light_lux=peak_lux * 0.5,
                rainfall_mm_h=base_rain,
                wind_speed_m_s=base_wind,
            )

        moisture_pct = min(
            100.0,
            max(0.0, (state.soil_water_mm / self._soil_depth_mm) * 100.0),
        )
        n_mg_kg = max(0.0, state.nutrients.nitrogen_g * 1000.0 / dry_mass)
        p_mg_kg = max(0.0, state.nutrients.phosphorus_g * 1000.0 / dry_mass)
        k_mg_kg = max(0.0, state.nutrients.potassium_g * 1000.0 / dry_mass)

        return {
            "temperature_c": round(float(weather.temperature_c), 2),
            "air_humidity_percent": round(
                min(100.0, max(0.0, float(weather.air_humidity_percent))), 2
            ),
            "light_lux": round(max(0.0, float(weather.light_lux)), 2),
            "rainfall_mm_h": round(max(0.0, float(weather.rainfall_mm_h)), 2),
            "wind_speed_m_s": round(max(0.0, float(weather.wind_speed_m_s)), 2),
            "soil_moisture_percent": round(moisture_pct, 2),
            "nitrogen_mg_kg": round(n_mg_kg, 2),
            "phosphorus_mg_kg": round(p_mg_kg, 2),
            "potassium_mg_kg": round(k_mg_kg, 2),
        }
