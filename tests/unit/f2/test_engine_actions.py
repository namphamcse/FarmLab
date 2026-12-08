"""Unit tests for F2 sequential action application and command_id deduplication."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

import pytest

from config.parameters import DEFAULT_SOIL_PARAMS, initialize_simulation_state
from engine import nutrients, soil
from engine.actions import apply_action
from engine.core import FarmConfig, WeatherReading


def _config(area_m2: float = 100.0) -> FarmConfig:
    return {
        "name": "Action Test Farm",
        "area_m2": area_m2,
        "weather": "sunny",
        "soil": {"type": "loam", "initial_moisture_percent": 30.0},
        "simulation": {"speed_multiplier": 60, "random_seed": 42},
    }


def test_irrigate_adds_liters_divided_by_area_and_deduplicates_command_id():
    cfg = _config(area_m2=100.0)
    state = initialize_simulation_state(cfg, simulated_time=datetime(2026, 10, 24, 12, 0, tzinfo=UTC))
    processed: set[str] = set()
    cmd_id = str(uuid4())
    command = {
        "command_id": cmd_id,
        "simulation_id": str(uuid4()),
        "type": "IRRIGATE",
        "payload": {"water_liters": 500.0},
        "created_at": "2026-10-24T12:00:00Z",
    }

    first = apply_action(state, command, config=cfg, processed_command_ids=processed)
    assert first.status == "applied"
    assert first.event_type == "ACTION_APPLIED"
    # 500 L / 100 m2 = 5.0 mm added to 60.0 mm
    assert first.state.soil_water_mm == pytest.approx(65.0)

    replay = apply_action(first.state, command, config=cfg, processed_command_ids=processed)
    assert replay.status == "duplicate"
    assert replay.event_type is None
    assert replay.state.soil_water_mm == pytest.approx(65.0)


def test_irrigate_caps_soil_column_at_depth_and_leaches_overflow():
    cfg = _config(area_m2=100.0)
    state = initialize_simulation_state(cfg, simulated_time=datetime(2026, 10, 24, 12, 0, tzinfo=UTC))
    processed: set[str] = set()
    command = {
        "command_id": str(uuid4()),
        "simulation_id": str(uuid4()),
        "type": "IRRIGATE",
        "payload": {"water_liters": 25_000.0},  # 250 mm > remaining 140 mm capacity
        "created_at": "2026-10-24T12:00:00Z",
    }

    outcome = apply_action(state, command, config=cfg, processed_command_ids=processed)
    assert outcome.status == "applied"
    assert outcome.state.soil_water_mm == pytest.approx(DEFAULT_SOIL_PARAMS.soil_depth_mm)
    assert outcome.state.nutrients.nitrogen_g < state.nutrients.nitrogen_g


def test_fertilize_and_change_weather_sequential_with_tick():
    cfg = _config(area_m2=100.0)
    state = initialize_simulation_state(cfg, simulated_time=datetime(2026, 10, 24, 12, 0, tzinfo=UTC))
    processed: set[str] = set()

    fert_outcome = apply_action(
        state,
        {
            "command_id": str(uuid4()),
            "simulation_id": str(uuid4()),
            "type": "FERTILIZE",
            "payload": {
                "fertilizer_kg": 5.0,
                "n_percent": 16.0,
                "p2o5_percent": 16.0,
                "k2o_percent": 8.0,
            },
            "created_at": "2026-10-24T12:00:00Z",
        },
        config=cfg,
        processed_command_ids=processed,
    )
    assert fert_outcome.status == "applied"
    assert fert_outcome.state.nutrients.nitrogen_g == pytest.approx(state.nutrients.nitrogen_g + 800.0)

    weather_outcome = apply_action(
        fert_outcome.state,
        {
            "command_id": str(uuid4()),
            "simulation_id": str(uuid4()),
            "type": "CHANGE_WEATHER",
            "payload": {"weather": "rainy"},
            "created_at": "2026-10-24T12:00:01Z",
        },
        config=cfg,
        processed_command_ids=processed,
    )
    assert weather_outcome.status == "applied"
    assert weather_outcome.state.weather_preset == "rainy"

    weather = WeatherReading(25.0, 85.0, 12_000.0, 6.0, 3.0)
    soil_balance = soil.step(weather_outcome.state, weather, 1800.0, config=cfg)
    nutrient_stock = nutrients.step(weather_outcome.state, soil_balance, 1800.0, config=cfg)
    assert soil_balance.soil_water_mm > weather_outcome.state.soil_water_mm
    assert nutrient_stock.nitrogen_g < weather_outcome.state.nutrients.nitrogen_g


def test_invalid_action_emits_action_failed_and_deduplicates_retries():
    cfg = _config()
    state = initialize_simulation_state(cfg, simulated_time=datetime(2026, 10, 24, 12, 0, tzinfo=UTC))
    processed: set[str] = set()
    cmd_id = str(uuid4())
    bad_cmd = {
        "command_id": cmd_id,
        "simulation_id": str(uuid4()),
        "type": "FERTILIZE",
        "payload": {
            "fertilizer_kg": 5.0,
            "n_percent": 60.0,
            "p2o5_percent": 30.0,
            "k2o_percent": 20.0,
        },
        "created_at": "2026-10-24T12:00:00Z",
    }

    first = apply_action(state, bad_cmd, config=cfg, processed_command_ids=processed)
    assert first.status == "failed"
    assert first.event_type == "ACTION_FAILED"
    assert first.error_code == "INVALID_ACTION_PAYLOAD"
    assert first.state == state

    replay = apply_action(state, bad_cmd, config=cfg, processed_command_ids=processed)
    assert replay.status == "duplicate"
    assert replay.event_type is None
