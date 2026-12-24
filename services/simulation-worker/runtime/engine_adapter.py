"""Worker interface to the F1 weather and F2 soil models."""

from __future__ import annotations

from datetime import datetime, timedelta
from random import Random
from typing import Any, Protocol

from config.parameters import (
    DEFAULT_SOIL_PARAMS,
    SoilModelParams,
    dry_soil_mass_kg,
    initialize_simulation_state,
    to_telemetry_sensors,
)
from engine import actions, nutrients, soil, weather
from engine.core import FarmConfig, NutrientStock, SimulationState, WeatherReading


class EngineAdapter(Protocol):
    def initial_state(
        self, config: FarmConfig, *, simulated_time: datetime,
    ) -> SimulationState: ...

    def step(
        self, state: SimulationState, *, config: FarmConfig, rng: Random, dt_seconds: float,
    ) -> SimulationState: ...

    def apply_action(
        self, state: SimulationState, *, config: FarmConfig, rng: Random,
        action_type: str, payload: dict[str, Any],
    ) -> SimulationState: ...

    def to_sensors(
        self, state: SimulationState, *, config: FarmConfig,
    ) -> dict[str, float]: ...


class PhysicsEngineAdapter:
    def __init__(self, *, params: SoilModelParams = DEFAULT_SOIL_PARAMS) -> None:
        self._params = params

    def initial_state(
        self, config: FarmConfig, *, simulated_time: datetime,
    ) -> SimulationState:
        state = initialize_simulation_state(
            config, simulated_time=simulated_time, params=self._params,
        )
        reading = weather.step(state, 0, rng=Random(config["simulation"]["random_seed"]))
        return state.with_updates(weather_reading=reading)

    def step(
        self, state: SimulationState, *, config: FarmConfig, rng: Random, dt_seconds: float,
    ) -> SimulationState:
        reading = weather.step(state, dt_seconds, rng=rng)
        balance = soil.step(state, reading, dt_seconds, config=config, params=self._params)
        stock = nutrients.step(state, balance, dt_seconds, config=config, params=self._params)
        return state.with_updates(
            simulated_time=state.simulated_time + timedelta(seconds=dt_seconds),
            weather_reading=reading,
            soil_water_mm=balance.soil_water_mm,
            nutrients=stock,
        )

    def apply_action(
        self, state: SimulationState, *, config: FarmConfig, rng: Random,
        action_type: str, payload: dict[str, Any],
    ) -> SimulationState:
        updated = actions.apply_action_payload(
            state, action_type, payload, config=config, params=self._params,
        )
        if action_type == "CHANGE_WEATHER":
            # Sample the new preset without consuming the next tick's draws.
            sample_rng = Random()
            sample_rng.setstate(rng.getstate())
            updated = updated.with_updates(weather_reading=weather.step(updated, 0, rng=sample_rng))
        return updated

    def to_sensors(
        self, state: SimulationState, *, config: FarmConfig,
    ) -> dict[str, float]:
        return to_telemetry_sensors(state, config, params=self._params)

    def state_from_checkpoint(
        self, config: FarmConfig, *, checkpoint: dict[str, Any],
    ) -> SimulationState:
        """Restore SimulationState from a persisted telemetry checkpoint dict."""
        raw_time = str(checkpoint["simulated_time"])
        sim_time = datetime.fromisoformat(raw_time.replace("Z", "+00:00"))
        mass_kg = dry_soil_mass_kg(config, self._params)
        moisture_pct = max(0.0, min(100.0, float(checkpoint["soil_moisture_percent"])))
        soil_water_mm = self._params.soil_depth_mm * moisture_pct / 100.0
        nutrient_stock = NutrientStock(
            nitrogen_g=max(0.0, float(checkpoint["nitrogen_mg_kg"]) * mass_kg / 1000.0),
            phosphorus_g=max(0.0, float(checkpoint["phosphorus_mg_kg"]) * mass_kg / 1000.0),
            potassium_g=max(0.0, float(checkpoint["potassium_mg_kg"]) * mass_kg / 1000.0),
        )
        reading = WeatherReading(
            temperature_c=float(checkpoint["temperature_c"]),
            air_humidity_percent=float(checkpoint["air_humidity_percent"]),
            light_lux=float(checkpoint["light_lux"]),
            rainfall_mm_h=float(checkpoint["rainfall_mm_h"]),
            wind_speed_m_s=float(checkpoint["wind_speed_m_s"]),
        )
        return SimulationState(
            simulated_time=sim_time,
            weather_preset=config["weather"],
            soil_water_mm=soil_water_mm,
            nutrients=nutrient_stock,
            weather_reading=reading,
        )
