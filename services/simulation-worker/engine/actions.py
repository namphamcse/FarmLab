"""F2: apply IRRIGATE, FERTILIZE, and CHANGE_WEATHER actions once per command_id."""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Literal

from config.parameters import DEFAULT_SOIL_PARAMS, SoilModelParams
from .core import FarmConfig, NutrientStock, SimulationState, WeatherPreset
from .nutrients import fertilizer_to_nutrients, leach_nutrients

VALID_WEATHER_PRESETS: frozenset[str] = frozenset({"sunny", "cloudy", "rainy", "storm"})
VALID_ACTION_TYPES: frozenset[str] = frozenset({"IRRIGATE", "FERTILIZE", "CHANGE_WEATHER"})


class ActionValidationError(ValueError):
    """Raised when an action command payload violates domain rules."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True, slots=True)
class ActionOutcome:
    """Result of processing a single action command on SimulationState."""

    command_id: str
    status: Literal["applied", "duplicate", "failed"]
    state: SimulationState
    event_type: Literal["ACTION_APPLIED", "ACTION_FAILED"] | None
    error_code: str | None = None
    error_message: str | None = None


def _require_finite_number(value: Any, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ActionValidationError("INVALID_ACTION_PAYLOAD", f"{name} must be a finite number")
    return float(value)


def _apply_irrigate(
    state: SimulationState,
    payload: Mapping[str, Any],
    *,
    config: FarmConfig,
    params: SoilModelParams,
) -> SimulationState:
    if set(payload.keys()) != {"water_liters"}:
        raise ActionValidationError(
            "INVALID_ACTION_PAYLOAD",
            "IRRIGATE payload must contain only water_liters",
        )
    water_liters = _require_finite_number(payload["water_liters"], "water_liters")
    if water_liters <= 0.0:
        raise ActionValidationError(
            "INVALID_ACTION_PAYLOAD",
            "water_liters must be > 0",
        )

    area_m2 = _require_finite_number(config["area_m2"], "area_m2")
    if area_m2 <= 0.0:
        raise ActionValidationError("INVALID_FARM_CONFIG", "area_m2 must be > 0")

    added_mm = water_liters / area_m2
    total_mm = state.soil_water_mm + added_mm
    profile = params.profile_for(config["soil"]["type"])
    saturation_mm = params.soil_depth_mm * profile.saturation_percent / 100.0

    if total_mm > saturation_mm:
        immediate_overflow_mm = total_mm - saturation_mm
        capped_water_mm = saturation_mm
        leached_nutrients = leach_nutrients(
            state.nutrients,
            soil_water_mm=capped_water_mm,
            drainage_mm=immediate_overflow_mm,
            soil_type=config["soil"]["type"],
            params=params,
        )
        return state.with_updates(soil_water_mm=capped_water_mm, nutrients=leached_nutrients)

    return state.with_updates(soil_water_mm=total_mm)


def _apply_fertilize(
    state: SimulationState,
    payload: Mapping[str, Any],
    *,
    params: SoilModelParams,
) -> SimulationState:
    required_keys = {"fertilizer_kg", "n_percent", "p2o5_percent", "k2o_percent"}
    if set(payload.keys()) != required_keys:
        raise ActionValidationError(
            "INVALID_ACTION_PAYLOAD",
            "FERTILIZE payload must contain fertilizer_kg, n_percent, p2o5_percent, k2o_percent",
        )
    fertilizer_kg = _require_finite_number(payload["fertilizer_kg"], "fertilizer_kg")
    n_percent = _require_finite_number(payload["n_percent"], "n_percent")
    p2o5_percent = _require_finite_number(payload["p2o5_percent"], "p2o5_percent")
    k2o_percent = _require_finite_number(payload["k2o_percent"], "k2o_percent")

    try:
        added = fertilizer_to_nutrients(
            fertilizer_kg=fertilizer_kg,
            n_percent=n_percent,
            p2o5_percent=p2o5_percent,
            k2o_percent=k2o_percent,
            params=params,
        )
    except ValueError as exc:
        raise ActionValidationError("INVALID_ACTION_PAYLOAD", str(exc)) from exc

    updated_nutrients = NutrientStock(
        nitrogen_g=state.nutrients.nitrogen_g + added.nitrogen_g,
        phosphorus_g=state.nutrients.phosphorus_g + added.phosphorus_g,
        potassium_g=state.nutrients.potassium_g + added.potassium_g,
    )
    return state.with_updates(nutrients=updated_nutrients)


def _apply_change_weather(
    state: SimulationState,
    payload: Mapping[str, Any],
) -> SimulationState:
    if set(payload.keys()) != {"weather"}:
        raise ActionValidationError(
            "INVALID_ACTION_PAYLOAD",
            "CHANGE_WEATHER payload must contain only weather",
        )
    weather = payload["weather"]
    if not isinstance(weather, str) or weather not in VALID_WEATHER_PRESETS:
        raise ActionValidationError(
            "INVALID_ACTION_PAYLOAD",
            f"weather must be one of {sorted(VALID_WEATHER_PRESETS)}",
        )
    preset: WeatherPreset = weather  # type: ignore[assignment]
    return state.with_updates(weather_preset=preset)


def apply_action_payload(
    state: SimulationState,
    action_type: object,
    payload: object,
    *,
    config: FarmConfig,
    params: SoilModelParams = DEFAULT_SOIL_PARAMS,
) -> SimulationState:
    """Apply the model once after the caller has checked command identity."""
    if not isinstance(action_type, str) or action_type not in VALID_ACTION_TYPES:
        raise ActionValidationError(
            "UNSUPPORTED_ACTION_TYPE",
            f"Unsupported action type: {action_type!r}",
        )
    if not isinstance(payload, Mapping):
        raise ActionValidationError("INVALID_ACTION_PAYLOAD", "payload must be an object")
    if action_type == "IRRIGATE":
        return _apply_irrigate(state, payload, config=config, params=params)
    if action_type == "FERTILIZE":
        return _apply_fertilize(state, payload, params=params)
    return _apply_change_weather(state, payload)


def apply_action(
    state: SimulationState,
    command: Mapping[str, Any],
    *,
    config: FarmConfig,
    processed_command_ids: set[str],
    params: SoilModelParams = DEFAULT_SOIL_PARAMS,
) -> ActionOutcome:
    """Apply an action command sequentially and idempotently by command_id."""
    raw_command_id = command.get("command_id")
    if not isinstance(raw_command_id, str) or not raw_command_id.strip():
        raise ActionValidationError("INVALID_COMMAND_ENVELOPE", "command_id must be a non-empty string")
    command_id = raw_command_id

    if command_id in processed_command_ids:
        return ActionOutcome(
            command_id=command_id,
            status="duplicate",
            state=state,
            event_type=None,
        )

    try:
        next_state = apply_action_payload(
            state, command.get("type"), command.get("payload"), config=config, params=params,
        )

        processed_command_ids.add(command_id)
        return ActionOutcome(
            command_id=command_id,
            status="applied",
            state=next_state,
            event_type="ACTION_APPLIED",
        )
    except ActionValidationError as exc:
        processed_command_ids.add(command_id)
        return ActionOutcome(
            command_id=command_id,
            status="failed",
            state=state,
            event_type="ACTION_FAILED",
            error_code=exc.code,
            error_message=exc.message,
        )
