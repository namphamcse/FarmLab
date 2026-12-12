"""Verify F1 against migrated PostgreSQL in a private schema."""

import os
from pathlib import Path
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.schema import CreateSchema, DropSchema

from app.core.database import get_session_factory
from app.main import app

pytestmark = pytest.mark.integration
ROOT = Path(__file__).resolve().parents[2]
CONFIG = {
    "name": "North Plot", "area_m2": 100, "weather": "sunny",
    "soil": {"type": "loam", "initial_moisture_percent": 30},
    "simulation": {"speed_multiplier": 60, "random_seed": 42},
}


@pytest.fixture
def postgres(monkeypatch):
    database = os.environ.get("F1_TEST_DATABASE_URL")
    if not database:
        pytest.skip("Set F1_TEST_DATABASE_URL to run PostgreSQL integration tests")
    url = make_url(database)
    if url.drivername in {"postgres", "postgresql"}:
        url = url.set(drivername="postgresql+psycopg")
    engine = create_engine(url)
    schema = f"test_f1_{uuid4().hex}"
    with engine.begin() as connection:
        connection.execute(CreateSchema(schema))
    try:
        scoped = url.update_query_dict({"options": f"-csearch_path={schema}"})
        monkeypatch.setenv("DATABASE_URL", scoped.render_as_string(hide_password=False))
        command.upgrade(Config(str(ROOT / "apps/api/alembic.ini")), "head")
        yield get_session_factory()
    finally:
        get_session_factory().kw["bind"].dispose()
        with engine.begin() as connection:
            connection.execute(DropSchema(schema, cascade=True))
        engine.dispose()


def test_farm_persists_and_history_isolated_by_run(postgres):
    client = TestClient(app)
    created = client.post("/api/farms", json=CONFIG)
    assert created.status_code == 201, created.text
    farm_id = created.json()["id"]
    assert TestClient(app).get("/api/farms").json()["items"][0]["id"] == farm_id
    changed = client.patch(f"/api/farms/{farm_id}", json={"soil": {"type": "clay"}})
    assert changed.json()["soil"] == {"type": "clay", "initial_moisture_percent": 30}
    assert client.patch(f"/api/farms/{farm_id}", json={"name": None}).status_code == 422

    run, previous_run, first, second, other, cmd = (uuid4() for _ in range(6))
    with postgres.begin() as db:
        db.execute(text("INSERT INTO worker_nodes (id) VALUES ('worker_01')"))
        db.execute(text("""
            INSERT INTO simulation_runs
                (id, farm_id, worker_id, status, farm_config, initial_simulated_time, stopped_at, stop_reason)
            VALUES
                (:run, :farm, 'worker_01', 'PAUSED', '{}', now(), NULL, NULL),
                (:other, :farm, 'worker_01', 'STOPPED', '{}', now(), now(), 'user_stop')
        """), {"run": run, "other": previous_run, "farm": farm_id})
        for event, belongs, sequence, timestamp in (
            (first, run, 1, "2026-10-24T12:00:00Z"),
            (second, run, 2, "2026-10-24T13:00:00Z"),
            (other, previous_run, 1, "2026-10-24T13:00:00Z"),
        ):
            db.execute(text("""
                INSERT INTO worker_events (event_id, worker_id, simulation_id, sequence, type, received_at)
                VALUES (:id, 'worker_01', :run, :sequence, 'TELEMETRY', :timestamp)
            """), {"id": event, "run": belongs, "sequence": sequence, "timestamp": timestamp})
            db.execute(text("""
                INSERT INTO sensor_readings VALUES (:id, now(), 30, 60, 40000, 6, 2, 30, 15, 10, 20)
            """), {"id": event})
        db.execute(text("""
            INSERT INTO simulation_commands (command_id, simulation_id, type, payload, created_at)
            VALUES (:id, :run, 'IRRIGATE', '{"water_liters": 50}', '2026-10-24T13:00:00Z')
        """), {"id": cmd, "run": run})

    assert client.patch(f"/api/farms/{farm_id}", json={"name": "Blocked"}).status_code == 409
    assert client.get("/api/farms").json()["items"][0]["open_run"] == {
        "status": "PAUSED", "worker_id": "worker_01", "has_pending_command": False,
    }
    assert client.get(f"/api/farms/{farm_id}/simulations").json()["total"] == 2
    path = f"/api/simulations/{run}/history"
    filtered = client.get(path, params={"from": "2026-10-24T12:30:00Z"})
    assert filtered.status_code == 200, filtered.text
    body = filtered.json()
    assert [item["sequence"] for item in body["sensor_readings"]] == [2]
    assert body["sensor_readings"][0]["sensors"]["soil_moisture_percent"] == 30
    assert [item["command_id"] for item in body["commands"]] == [str(cmd)]
    newest = client.get(path, params={"newest_readings_first": True, "limit": 1})
    assert newest.status_code == 200, newest.text
    assert [item["sequence"] for item in newest.json()["sensor_readings"]] == [2]
    assert client.get(path, params={"limit": 1, "offset": 1}).json()["commands"] == []
    actions = client.get(f"/api/simulations/{run}/actions")
    assert actions.status_code == 200, actions.text
    assert [item["command_id"] for item in actions.json()["items"]] == [str(cmd)]

    with postgres.begin() as db:
        pending = db.execute(text("""
            INSERT INTO simulation_commands (command_id, simulation_id, type, payload)
            VALUES (gen_random_uuid(), :run, 'SIMULATION_START', '{}')
            RETURNING command_id
        """), {"run": run}).scalar_one()
        db.execute(text("""
            UPDATE simulation_runs SET status = 'READY', pending_command_id = :pending
            WHERE id = :run
        """), {"pending": pending, "run": run})
    assert client.patch(f"/api/farms/{farm_id}", json={"name": "Blocked"}).status_code == 409
    with postgres.begin() as db:
        db.execute(text("UPDATE simulation_runs SET pending_command_id = NULL WHERE id = :run"),
                   {"run": run})
    assert client.patch(f"/api/farms/{farm_id}", json={"name": "Updated"}).status_code == 200
