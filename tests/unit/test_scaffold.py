"""Executable checks for the existing bootstrap and shared contract examples."""

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator, FormatChecker, ValidationError
from referencing import Registry, Resource

from app.main import app
from engine.core import NutrientStock, SimulationState

CONTRACTS = Path(__file__).resolve().parents[2] / "shared" / "contracts"


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def validator_for(name):
    schemas = [read_json(path) for path in CONTRACTS.glob("*.schema.json")]
    registry = Registry().with_resources(
        (schema["$id"], Resource.from_contents(schema)) for schema in schemas
    )
    schema = read_json(CONTRACTS / f"{name}.schema.json")
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema, registry=registry, format_checker=FormatChecker())



def test_api_bootstrap_without_external_services():
    with TestClient(app) as client:
        response = client.get("/health")
        assert response.status_code == 200
        assert response.json() == {"status": "ok", "stage": "scaffold"}
        assert client.get("/docs").status_code == 200
        assert {"/health", "/api/simulations/{simulation_id}/actions"} <= set(
            client.get("/openapi.json").json()["paths"]
        )


@pytest.mark.parametrize(
    ("schema", "example"),
    [
        ("farm-config", "farm-config"),
        ("weather-reading", "weather-reading"),
        ("command", "command"),
        ("command", "simulation-start"),
        ("telemetry", "telemetry"),
        ("event", "event"),
        ("heartbeat", "heartbeat"),
    ],
)
def test_contract_example_validates_against_its_schema(schema, example):
    validator_for(schema).validate(read_json(CONTRACTS / "examples" / f"{example}.json"))


@pytest.mark.parametrize(
    ("schema", "example", "change"),
    [
        ("command", "command", {"type": "SIMULATION_RESET"}),
        ("command", "command", {"payload": {"water_liters": -50}}),
        ("command", "command", {"created_at": "2026-10-24T19:00:00+07:00"}),
        ("command", "simulation-start", {"payload": {"simulated_time": "2026-10-24T12:00:00Z"}}),
        (
            "command",
            "command",
            {"type": "FERTILIZE", "payload": {
                "fertilizer_kg": 5, "n_percent": 101, "p2o5_percent": 16, "k2o_percent": 8
            }},
        ),
        ("weather-reading", "weather-reading", {"rainfall_mm_h": -1}),
        ("telemetry", "telemetry", {"simulation_id": None}),
        ("event", "event", {"type": "ACTION_FAILED"}),
        ("heartbeat", "heartbeat", {"sequence": 1}),
    ],
)
def test_contract_rejects_malformed_messages(schema, example, change):
    sample = read_json(CONTRACTS / "examples" / f"{example}.json")
    with pytest.raises(ValidationError):
        validator_for(schema).validate(sample | change)


def test_state_initializes_water_from_volumetric_moisture():
    config = read_json(CONTRACTS / "examples" / "farm-config.json")
    state = SimulationState.from_config(
        config,
        simulated_time=datetime(2026, 10, 24, 12, tzinfo=UTC),
        soil_depth_mm=200,
        initial_nutrients=NutrientStock(120, 45, 180),
    )
    assert state.weather_preset == "sunny"
    assert state.weather_reading is None
    assert state.soil_water_mm == 60
    assert state.with_updates(weather_preset="rainy").weather_preset == "rainy"
    assert state.weather_preset == "sunny"
