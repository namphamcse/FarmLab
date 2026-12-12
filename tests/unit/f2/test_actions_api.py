"""Unit tests for F2 Actions API, RabbitMQ routing, idempotency, and error contracts."""

from __future__ import annotations

import json
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator, FormatChecker
from referencing import Registry, Resource

from app.core.messaging import CommandPublishError, InMemoryCommandPublisher
from app.features.actions.repository import (
    CommandRecord,
    InMemoryActionRepository,
    SimulationRunSnapshot,
)
from app.features.actions.router import get_actions_service
from app.features.actions.service import ActionService
from app.main import app

CONTRACTS = Path(__file__).resolve().parents[3] / "shared" / "contracts"


def _command_validator() -> Draft202012Validator:
    schemas = [json.loads(path.read_text(encoding="utf-8")) for path in CONTRACTS.glob("*.schema.json")]
    registry = Registry().with_resources(
        (schema["$id"], Resource.from_contents(schema)) for schema in schemas
    )
    schema = json.loads((CONTRACTS / "command.schema.json").read_text(encoding="utf-8"))
    return Draft202012Validator(schema, registry=registry, format_checker=FormatChecker())


@pytest.fixture()
def api_harness():
    repo = InMemoryActionRepository()
    publisher = InMemoryCommandPublisher(routable_workers={"worker_01", "worker_02"})
    service = ActionService(repository=repo, publisher=publisher)
    sim_id = uuid4()
    repo.seed_run(
        SimulationRunSnapshot(
            id=sim_id,
            status="RUNNING",
            worker_id="worker_01",
            pending_command_id=None,
        )
    )
    app.dependency_overrides[get_actions_service] = lambda: service
    try:
        with TestClient(app) as client:
            yield client, repo, publisher, sim_id
    finally:
        app.dependency_overrides.clear()


def test_post_actions_queues_and_publishes_to_assigned_worker(api_harness):
    client, repo, publisher, sim_id = api_harness
    validator = _command_validator()
    cmd_id = str(uuid4())

    resp = client.post(
        f"/api/simulations/{sim_id}/actions",
        json={
            "command_id": cmd_id,
            "type": "IRRIGATE",
            "payload": {"water_liters": 50},
        },
    )
    assert resp.status_code == 202
    body = resp.json()
    assert body["command_id"] == cmd_id
    assert body["simulation_id"] == str(sim_id)
    assert body["status"] == "queued"
    assert body["created_at"].endswith("Z")

    assert len(publisher.published) == 1
    published = publisher.published[0]
    assert published.worker_id == "worker_01"
    validator.validate(published.command)
    assert repo.commands[next(iter(repo.commands))].status == "queued"


def test_post_action_idempotency_and_conflict(api_harness):
    client, repo, publisher, sim_id = api_harness
    cmd_id = uuid4()
    payload = {
        "command_id": str(cmd_id),
        "type": "FERTILIZE",
        "payload": {
            "fertilizer_kg": 5,
            "n_percent": 16,
            "p2o5_percent": 16,
            "k2o_percent": 8,
        },
    }

    first = client.post(f"/api/simulations/{sim_id}/actions", json=payload)
    assert first.status_code == 202
    assert len(publisher.published) == 1

    # Replay with equivalent numeric payload (5.0 vs 5) -> returns queued without republishing.
    replay = client.post(
        f"/api/simulations/{sim_id}/actions",
        json={
            "command_id": str(cmd_id),
            "type": "FERTILIZE",
            "payload": {
                "fertilizer_kg": 5.0,
                "n_percent": 16.0,
                "p2o5_percent": 16.0,
                "k2o_percent": 8.0,
            },
        },
    )
    assert replay.status_code == 202
    assert replay.json()["status"] == "queued"
    assert len(publisher.published) == 1

    # Simulate Worker/Consumer completing command -> replay returns 200 applied.
    repo.simulate_consumer_outcome(cmd_id, status="applied")
    after_applied = client.post(f"/api/simulations/{sim_id}/actions", json=payload)
    assert after_applied.status_code == 200
    assert after_applied.json()["status"] == "applied"

    # Reusing command_id with different payload -> 409 contract error.
    conflict = client.post(
        f"/api/simulations/{sim_id}/actions",
        json={
            "command_id": str(cmd_id),
            "type": "IRRIGATE",
            "payload": {"water_liters": 25},
        },
    )
    assert conflict.status_code == 409
    err = conflict.json()
    assert err["error"]["code"] == "COMMAND_ID_CONFLICT"
    assert "request_id" in err


def test_publish_failure_returns_503_and_retry_same_command_id_recovers(api_harness):
    client, repo, publisher, sim_id = api_harness
    cmd_id = str(uuid4())
    publisher.next_error = CommandPublishError("BROKER_UNAVAILABLE", "Broker down")

    request_body = {
        "command_id": cmd_id,
        "type": "CHANGE_WEATHER",
        "payload": {"weather": "rainy"},
    }
    failed_resp = client.post(f"/api/simulations/{sim_id}/actions", json=request_body)
    assert failed_resp.status_code == 503
    assert failed_resp.json()["error"]["code"] == "BROKER_UNAVAILABLE"

    stored = repo.commands[next(iter(repo.commands))]
    assert stored.status == "failed"
    assert stored.failure_source == "publish"

    # Retrying with the exact same command_id republishes and transitions to queued.
    retried = client.post(f"/api/simulations/{sim_id}/actions", json=request_body)
    assert retried.status_code == 202
    assert retried.json()["status"] == "queued"
    assert retried.json()["failure_source"] is None
    assert len(publisher.published) == 1


def test_worker_terminal_outcome_before_confirm_is_preserved(api_harness):
    client, repo, _publisher, sim_id = api_harness
    cmd_id = uuid4()

    class RacingPublisher(InMemoryCommandPublisher):
        async def publish(self, command, *, worker_id: str) -> None:
            await super().publish(command, worker_id=worker_id)
            repo.simulate_consumer_outcome(cmd_id, status="applied")

    racing_service = ActionService(
        repository=repo,
        publisher=RacingPublisher(routable_workers={"worker_01"}),
    )
    app.dependency_overrides[get_actions_service] = lambda: racing_service

    resp = client.post(
        f"/api/simulations/{sim_id}/actions",
        json={
            "command_id": str(cmd_id),
            "type": "IRRIGATE",
            "payload": {"water_liters": 25},
        },
    )
    assert resp.status_code == 200
    assert resp.json()["status"] == "applied"


def test_lifecycle_guards_and_validation_errors(api_harness):
    client, repo, _publisher, sim_id = api_harness

    # Non-existent simulation -> 404
    not_found = client.post(
        f"/api/simulations/{uuid4()}/actions",
        json={
            "command_id": str(uuid4()),
            "type": "IRRIGATE",
            "payload": {"water_liters": 25},
        },
    )
    assert not_found.status_code == 404
    assert not_found.json()["error"]["code"] == "SIMULATION_NOT_FOUND"

    # Paused simulation -> 409
    paused_id = uuid4()
    repo.seed_run(SimulationRunSnapshot(id=paused_id, status="PAUSED", worker_id="worker_01", pending_command_id=None))
    paused_resp = client.post(
        f"/api/simulations/{paused_id}/actions",
        json={
            "command_id": str(uuid4()),
            "type": "IRRIGATE",
            "payload": {"water_liters": 25},
        },
    )
    assert paused_resp.status_code == 409
    assert paused_resp.json()["error"]["code"] == "SIMULATION_NOT_RUNNING"

    # Pending lifecycle command -> 409
    pending_id = uuid4()
    repo.seed_run(SimulationRunSnapshot(id=pending_id, status="RUNNING", worker_id="worker_01", pending_command_id=uuid4()))
    pending_resp = client.post(
        f"/api/simulations/{pending_id}/actions",
        json={
            "command_id": str(uuid4()),
            "type": "IRRIGATE",
            "payload": {"water_liters": 25},
        },
    )
    assert pending_resp.status_code == 409
    assert pending_resp.json()["error"]["code"] == "LIFECYCLE_COMMAND_PENDING"

    # Sum of N + P2O5 + K2O > 100 -> 422 contract error
    bad_npk = client.post(
        f"/api/simulations/{sim_id}/actions",
        json={
            "command_id": str(uuid4()),
            "type": "FERTILIZE",
            "payload": {
                "fertilizer_kg": 5,
                "n_percent": 50,
                "p2o5_percent": 30,
                "k2o_percent": 25,
            },
        },
    )
    assert bad_npk.status_code == 422
    assert bad_npk.json()["error"]["code"] == "VALIDATION_ERROR"

    # Sum of N + P2O5 + K2O == 0 -> 422 contract error
    zero_npk = client.post(
        f"/api/simulations/{sim_id}/actions",
        json={
            "command_id": str(uuid4()),
            "type": "FERTILIZE",
            "payload": {
                "fertilizer_kg": 5,
                "n_percent": 0,
                "p2o5_percent": 0,
                "k2o_percent": 0,
            },
        },
    )
    assert zero_npk.status_code == 422
    assert zero_npk.json()["error"]["code"] == "VALIDATION_ERROR"

    # Offline worker -> 503 WORKER_OFFLINE without persisting or publishing command
    repo.set_worker_online("worker_01", False)
    offline_cmd_id = uuid4()
    offline_resp = client.post(
        f"/api/simulations/{sim_id}/actions",
        json={
            "command_id": str(offline_cmd_id),
            "type": "IRRIGATE",
            "payload": {"water_liters": 25},
        },
    )
    assert offline_resp.status_code == 503
    assert offline_resp.json()["error"]["code"] == "WORKER_OFFLINE"
    assert offline_cmd_id not in repo.commands
    repo.set_worker_online("worker_01", True)


def test_get_actions_paginates_and_filters_out_lifecycle_commands(api_harness):
    client, repo, _publisher, sim_id = api_harness
    # Seed a lifecycle command directly to verify GET /actions excludes it.
    from datetime import UTC, datetime

    start_cmd_id = uuid4()
    repo.commands[start_cmd_id] = CommandRecord(
        command_id=start_cmd_id,
        simulation_id=sim_id,
        type="SIMULATION_START",
        payload={},
        status="applied",
        created_at=datetime(2026, 10, 24, 11, 59, tzinfo=UTC),
        finished_at=datetime(2026, 10, 24, 11, 59, 1, tzinfo=UTC),
    )

    for amount in (25, 50, 100):
        resp = client.post(
            f"/api/simulations/{sim_id}/actions",
            json={
                "command_id": str(uuid4()),
                "type": "IRRIGATE",
                "payload": {"water_liters": amount},
            },
        )
        assert resp.status_code == 202

    page = client.get(f"/api/simulations/{sim_id}/actions?limit=2&offset=1")
    assert page.status_code == 200
    data = page.json()
    assert data["total"] == 3
    assert data["limit"] == 2
    assert data["offset"] == 1
    assert [item["payload"]["water_liters"] for item in data["items"]] == [50.0, 100.0]
