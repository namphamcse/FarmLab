"""Executable checks for the existing bootstrap and shared contract examples."""

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator, FormatChecker

from app.main import app

CONTRACTS = Path(__file__).resolve().parents[2] / "shared" / "contracts"


def test_api_bootstrap_without_external_services():
    with TestClient(app) as client:
        response = client.get("/health")
        assert response.status_code == 200
        assert response.json() == {"status": "ok", "stage": "scaffold"}
        assert client.get("/docs").status_code == 200
        assert set(client.get("/openapi.json").json()["paths"]) == {"/health"}


@pytest.mark.parametrize("name", ["command", "telemetry"])
def test_contract_example_validates_against_its_schema(name):
    schema = json.loads((CONTRACTS / f"{name}.schema.json").read_text(encoding="utf-8"))
    sample = json.loads((CONTRACTS / "examples" / f"{name}.json").read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    validator = Draft202012Validator(schema, format_checker=FormatChecker())
    validator.validate(sample)
    # Required identity fields and dates must not silently accept malformed data.
    invalid = {**sample}
    del invalid["simulation_id"]
    assert not validator.is_valid(invalid)
    date_field = "created_at" if name == "command" else "simulated_time"
    assert not validator.is_valid({**sample, date_field: "not-a-timestamp"})
