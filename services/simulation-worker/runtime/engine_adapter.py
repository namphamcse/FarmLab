"""Worker interface to the F1 weather and F2 soil models."""

from __future__ import annotations

from datetime import datetime, timedelta
from random import Random
from typing import Any, Protocol

from config.parameters import (
    DEFAULT_SOIL_PARAMS,
    SoilModelParams,
    initialize_simulation_state,
    to_telemetry_sensors,
)
from engine import actions, nutrients, soil, weather
from engine.core import FarmConfig, SimulationState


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
