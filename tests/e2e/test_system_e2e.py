"""End-to-end distributed system evaluation suite for Virtual Farm Lab (F1 + F2 + F3).

Guarded by ``RUN_E2E=1`` so default ``pytest`` runs skip this module without
requiring Docker, PostgreSQL or RabbitMQ.

Usage (PowerShell, with Docker Compose stack running):
    $env:RUN_E2E = "1"
    .\\.venv\\Scripts\\python.exe -m pytest tests/e2e/test_system_e2e.py -v
"""

from __future__ import annotations

import asyncio
import json
import os
import time
import uuid
from collections.abc import Callable
from typing import Any

import httpx
import pytest

from farmlab_shared.contracts import validate_contract

pytestmark = [
    pytest.mark.e2e,
    pytest.mark.skipif(
        os.getenv("RUN_E2E") != "1",
        reason="Set RUN_E2E=1 with Docker Compose services running to execute E2E tests.",
    ),
]

API_BASE_URL = os.getenv("E2E_API_URL", "http://localhost:8000").rstrip("/")
WS_BASE_URL = os.getenv("E2E_WS_URL", "ws://localhost:8000").rstrip("/")

EXPECTED_SENSOR_KEYS = {
    "temperature_c",
    "air_humidity_percent",
    "light_lux",
    "rainfall_mm_h",
    "wind_speed_m_s",
    "soil_moisture_percent",
    "nitrogen_mg_kg",
    "phosphorus_mg_kg",
    "potassium_mg_kg",
}


def _poll_until(
    predicate: Callable[[], Any],
    *,
    timeout_s: float = 20.0,
    interval_s: float = 0.4,
    description: str = "condition",
) -> Any:
    """Poll ``predicate`` until it returns a truthy value or raise AssertionError."""

    deadline = time.monotonic() + timeout_s
    last_error: Exception | None = None
    while time.monotonic() < deadline:
        try:
            value = predicate()
            if value:
                return value
        except Exception as exc:  # pragma: no cover - diagnostic capture
            last_error = exc
        time.sleep(interval_s)
    detail = f" (last error: {last_error})" if last_error else ""
    raise AssertionError(f"Timed out after {timeout_s:.1f}s waiting for {description}{detail}")


def _create_farm(
    client: httpx.Client,
    *,
    name_prefix: str = "E2E Farm",
    area_m2: float = 100.0,
    weather: str = "sunny",
    soil_type: str = "loam",
    initial_moisture_percent: float = 25.0,
    speed_multiplier: int = 60,
    random_seed: int = 42,
) -> dict[str, Any]:
    resp = client.post(
        "/api/farms",
        json={
            "name": f"{name_prefix} {uuid.uuid4().hex[:6]}",
            "area_m2": area_m2,
            "weather": weather,
            "soil": {
                "type": soil_type,
                "initial_moisture_percent": initial_moisture_percent,
            },
            "simulation": {
                "speed_multiplier": speed_multiplier,
                "random_seed": random_seed,
            },
        },
    )
    assert resp.status_code == 201, f"Expected 201 creating farm, got {resp.status_code}: {resp.text}"
    body = resp.json()
    assert "id" in body
    return body


def _start_new_simulation(
    client: httpx.Client,
    farm_id: str,
    *,
    command_id: str | None = None,
) -> dict[str, Any]:
    cmd_id = command_id or str(uuid.uuid4())
    resp = client.post(
        f"/api/farms/{farm_id}/simulations",
        json={"command_id": cmd_id},
    )
    assert resp.status_code == 202, f"Expected 202 starting run, got {resp.status_code}: {resp.text}"
    return resp.json()


def _wait_for_run_status(
    client: httpx.Client,
    simulation_id: str,
    expected_status: str,
    *,
    require_no_pending: bool = True,
    timeout_s: float = 20.0,
) -> dict[str, Any]:
    def _check() -> dict[str, Any] | None:
        resp = client.get(f"/api/simulations/{simulation_id}")
        assert resp.status_code == 200
        detail = resp.json()
        if detail["status"] != expected_status:
            return None
        if require_no_pending and detail["pending_command_id"] is not None:
            return None
        return detail

    return _poll_until(
        _check,
        timeout_s=timeout_s,
        description=f"simulation {simulation_id} to reach status={expected_status}",
    )


def _safe_stop_simulation(client: httpx.Client, simulation_id: str) -> None:
    try:
        resp = client.get(f"/api/simulations/{simulation_id}")
        if resp.status_code != 200:
            return
        detail = resp.json()
        if detail["status"] in ("RUNNING", "PAUSED"):
            # Wait briefly if a lifecycle command is still pending
            if detail["pending_command_id"] is not None:
                time.sleep(1.5)
            client.post(
                f"/api/simulations/{simulation_id}/stop",
                json={"command_id": str(uuid.uuid4())},
            )
            _wait_for_run_status(client, simulation_id, "STOPPED", timeout_s=15.0)
    except Exception:
        pass


def _drain_existing_open_runs(client: httpx.Client) -> None:
    """Stop any pre-existing open simulations so Worker load counts start at 0."""

    resp = client.get("/api/workers")
    assert resp.status_code == 200
    for worker in resp.json()["items"]:
        for run in worker.get("runs", []):
            sim_id = run["simulation_id"]
            if run["status"] == "READY" and run["pending_command_id"] is None:
                client.post(
                    f"/api/simulations/{sim_id}/start",
                    json={"command_id": str(uuid.uuid4())},
                )
                _wait_for_run_status(client, sim_id, "RUNNING", timeout_s=15.0)
            _safe_stop_simulation(client, sim_id)


@pytest.fixture(scope="module")
def http_client() -> Any:
    with httpx.Client(base_url=API_BASE_URL, timeout=15.0) as client:
        health = client.get("/health")
        assert health.status_code == 200, f"API /health failed: {health.text}"

        # Wait until both worker_01 and worker_02 report ONLINE via heartbeat.
        def _two_workers_online() -> list[dict[str, Any]] | None:
            r = client.get("/api/workers")
            if r.status_code != 200:
                return None
            online = [w for w in r.json()["items"] if w["online"]]
            return online if len(online) >= 2 else None

        _poll_until(
            _two_workers_online,
            timeout_s=20.0,
            description="at least 2 online workers in GET /api/workers",
        )
        yield client


def test_t01_t02_two_farms_and_fair_worker_load_balancing(http_client: httpx.Client) -> None:
    """T01 & T02: Create 2 farms (F1), start 2 simulations (F3), verify Scheduler splits across worker_01 & worker_02."""

    _drain_existing_open_runs(http_client)

    farm_1 = _create_farm(http_client, name_prefix="E2E FairLoad 1", random_seed=101)
    farm_2 = _create_farm(http_client, name_prefix="E2E FairLoad 2", random_seed=202)

    sim_1_Id: str | None = None
    sim_2_Id: str | None = None
    try:
        accepted_1 = _start_new_simulation(http_client, farm_1["id"])
        sim_1_Id = accepted_1["simulation_id"]

        accepted_2 = _start_new_simulation(http_client, farm_2["id"])
        sim_2_Id = accepted_2["simulation_id"]

        detail_1 = _wait_for_run_status(http_client, sim_1_Id, "RUNNING")
        detail_2 = _wait_for_run_status(http_client, sim_2_Id, "RUNNING")

        # Tie-breaker picks worker_01 first when both are at load 0, then worker_02 for the second run.
        assert detail_1["worker_id"] == "worker_01"
        assert detail_2["worker_id"] == "worker_02"
        assert {detail_1["worker_id"], detail_2["worker_id"]} == {"worker_01", "worker_02"}

        workers_resp = http_client.get("/api/workers")
        assert workers_resp.status_code == 200
        by_id = {w["worker_id"]: w for w in workers_resp.json()["items"]}
        assert by_id["worker_01"]["run_count"] >= 1
        assert by_id["worker_02"]["run_count"] >= 1
    finally:
        if sim_1_Id:
            _safe_stop_simulation(http_client, sim_1_Id)
        if sim_2_Id:
            _safe_stop_simulation(http_client, sim_2_Id)


def test_t03_lifecycle_state_machine_and_reset_creates_new_ready_run(
    http_client: httpx.Client,
) -> None:
    """T03: READY -> RUNNING -> PAUSED -> RUNNING -> STOPPED -> RESET (201 READY new run) -> START."""

    farm = _create_farm(http_client, name_prefix="E2E Lifecycle")
    sim_1: str | None = None
    sim_2: str | None = None
    try:
        started = _start_new_simulation(http_client, farm["id"])
        sim_1 = started["simulation_id"]
        _wait_for_run_status(http_client, sim_1, "RUNNING")

        # RUNNING -> PAUSED
        pause_res = http_client.post(
            f"/api/simulations/{sim_1}/pause",
            json={"command_id": str(uuid.uuid4())},
        )
        assert pause_res.status_code == 202
        _wait_for_run_status(http_client, sim_1, "PAUSED")

        # PAUSED -> RUNNING
        resume_res = http_client.post(
            f"/api/simulations/{sim_1}/resume",
            json={"command_id": str(uuid.uuid4())},
        )
        assert resume_res.status_code == 202
        _wait_for_run_status(http_client, sim_1, "RUNNING")

        # RUNNING -> STOPPED
        stop_res = http_client.post(
            f"/api/simulations/{sim_1}/stop",
            json={"command_id": str(uuid.uuid4())},
        )
        assert stop_res.status_code == 202
        stopped_detail = _wait_for_run_status(http_client, sim_1, "STOPPED")
        assert stopped_detail["stop_reason"] == "user_stop"

        # STOPPED -> RESET returns 201 Created with a NEW simulation_id in READY state and worker_id=None
        reset_res = http_client.post(f"/api/simulations/{sim_1}/reset", json={})
        assert reset_res.status_code == 201, f"Expected 201 on reset, got {reset_res.status_code}: {reset_res.text}"
        reset_detail = reset_res.json()
        sim_2 = reset_detail["simulation_id"]
        assert sim_2 != sim_1
        assert reset_detail["status"] == "READY"
        assert reset_detail["worker_id"] is None

        # Old run remains preserved in STOPPED state
        old_check = http_client.get(f"/api/simulations/{sim_1}").json()
        assert old_check["status"] == "STOPPED"

        # Start the newly reset READY run
        start_reset_res = http_client.post(
            f"/api/simulations/{sim_2}/start",
            json={"command_id": str(uuid.uuid4())},
        )
        assert start_reset_res.status_code == 202
        restarted_detail = _wait_for_run_status(http_client, sim_2, "RUNNING")
        assert restarted_detail["worker_id"] in {"worker_01", "worker_02"}
    finally:
        if sim_1:
            _safe_stop_simulation(http_client, sim_1)
        if sim_2:
            _safe_stop_simulation(http_client, sim_2)


def test_t04_t05_command_idempotency_invalid_transitions_and_f1_farm_patch_guard(
    http_client: httpx.Client,
) -> None:
    """T04 & T05: Duplicate command_id idempotency, 409 on conflict/invalid state, and 409 FARM_ACTIVE on F1 PATCH."""

    farm = _create_farm(http_client, name_prefix="E2E Guard & Idempotency")
    sim_id: str | None = None
    try:
        started = _start_new_simulation(http_client, farm["id"])
        sim_id = started["simulation_id"]
        _wait_for_run_status(http_client, sim_id, "RUNNING")

        # T05: F1 PATCH /api/farms/{id} must return 409 FARM_ACTIVE while run is RUNNING
        blocked_patch = http_client.patch(
            f"/api/farms/{farm['id']}",
            json={"name": "Should Be Blocked"},
        )
        assert blocked_patch.status_code == 409
        blocked_err = blocked_patch.json()
        assert "error" in blocked_err and "request_id" in blocked_err
        assert blocked_err["error"]["code"] == "FARM_ACTIVE"

        # T04a: Duplicate pause with identical command_id is idempotent (202)
        pause_cmd_id = str(uuid.uuid4())
        p1 = http_client.post(
            f"/api/simulations/{sim_id}/pause",
            json={"command_id": pause_cmd_id},
        )
        p2 = http_client.post(
            f"/api/simulations/{sim_id}/pause",
            json={"command_id": pause_cmd_id},
        )
        assert p1.status_code == 202
        assert p2.status_code == 202
        assert p1.json()["command_id"] == p2.json()["command_id"] == pause_cmd_id

        # T04b: Reusing the same command_id for a DIFFERENT command type (/resume) -> 409
        conflict_res = http_client.post(
            f"/api/simulations/{sim_id}/resume",
            json={"command_id": pause_cmd_id},
        )
        assert conflict_res.status_code == 409
        assert conflict_res.json()["error"]["code"] == "COMMAND_CONFLICT"

        _wait_for_run_status(http_client, sim_id, "PAUSED")

        # T04c: Invalid transition (pausing an already PAUSED run with a new command_id) -> 409
        bad_pause = http_client.post(
            f"/api/simulations/{sim_id}/pause",
            json={"command_id": str(uuid.uuid4())},
        )
        assert bad_pause.status_code == 409
        assert bad_pause.json()["error"]["code"] == "INVALID_TRANSITION"

        # Stop the run -> verify F1 PATCH is now permitted (200 OK)
        http_client.post(
            f"/api/simulations/{sim_id}/stop",
            json={"command_id": str(uuid.uuid4())},
        )
        _wait_for_run_status(http_client, sim_id, "STOPPED")

        allowed_patch = http_client.patch(
            f"/api/farms/{farm['id']}",
            json={"name": "Edited After Stop"},
        )
        assert allowed_patch.status_code == 200
        assert allowed_patch.json()["name"] == "Edited After Stop"
    finally:
        if sim_id:
            _safe_stop_simulation(http_client, sim_id)


def test_t06_t07_t09_f2_actions_telemetry_effect_and_f1_history(
    http_client: httpx.Client,
) -> None:
    """T06, T07 & T09: F2 IRRIGATE/FERTILIZE/CHANGE_WEATHER -> applied -> sensor changes -> F1 History."""

    farm = _create_farm(
        http_client,
        name_prefix="E2E Actions & History",
        area_m2=100.0,
        weather="sunny",
        soil_type="loam",
        initial_moisture_percent=20.0,
        speed_multiplier=1,
        random_seed=77,
    )
    sim_id: str | None = None
    try:
        started = _start_new_simulation(http_client, farm["id"])
        sim_id = started["simulation_id"]

        # Wait for RUNNING and at least 1 initial telemetry reading
        def _running_with_telemetry() -> dict[str, Any] | None:
            d = http_client.get(f"/api/simulations/{sim_id}").json()
            if d["status"] == "RUNNING" and d["latest_telemetry"] is not None:
                return d
            return None

        baseline_detail = _poll_until(
            _running_with_telemetry,
            timeout_s=20.0,
            description="initial telemetry reading on RUNNING simulation",
        )
        baseline_seq = baseline_detail["latest_telemetry"]["sequence"]
        baseline_moisture = baseline_detail["latest_telemetry"]["sensors"]["soil_moisture_percent"]
        baseline_n = baseline_detail["latest_telemetry"]["sensors"]["nitrogen_mg_kg"]

        # Validation check: NPK percentage sum > 100 must return 422
        invalid_npk = http_client.post(
            f"/api/simulations/{sim_id}/actions",
            json={
                "command_id": str(uuid.uuid4()),
                "type": "FERTILIZE",
                "payload": {
                    "fertilizer_kg": 5.0,
                    "n_percent": 50.0,
                    "p2o5_percent": 40.0,
                    "k2o_percent": 20.0,
                },
            },
        )
        assert invalid_npk.status_code == 422
        assert invalid_npk.json()["error"]["code"] == "VALIDATION_ERROR"

        # Submit IRRIGATE (+2000 L on 100 m^2 = +20 mm water -> +10% volumetric moisture on 200mm layer)
        irrigate_cmd_id = str(uuid.uuid4())
        irrigate_payload = {
            "command_id": irrigate_cmd_id,
            "type": "IRRIGATE",
            "payload": {"water_liters": 2000.0},
        }
        irr_res = http_client.post(f"/api/simulations/{sim_id}/actions", json=irrigate_payload)
        assert irr_res.status_code == 202

        # Idempotent retry of the exact same action command_id
        irr_dup = http_client.post(f"/api/simulations/{sim_id}/actions", json=irrigate_payload)
        assert irr_dup.status_code in (200, 202)
        assert irr_dup.json()["command_id"] == irrigate_cmd_id

        # Submit FERTILIZE (+20 kg of 25-10-10)
        fert_cmd_id = str(uuid.uuid4())
        fert_res = http_client.post(
            f"/api/simulations/{sim_id}/actions",
            json={
                "command_id": fert_cmd_id,
                "type": "FERTILIZE",
                "payload": {
                    "fertilizer_kg": 20.0,
                    "n_percent": 25.0,
                    "p2o5_percent": 10.0,
                    "k2o_percent": 10.0,
                },
            },
        )
        assert fert_res.status_code == 202

        # Submit CHANGE_WEATHER -> rainy
        weather_cmd_id = str(uuid.uuid4())
        weather_res = http_client.post(
            f"/api/simulations/{sim_id}/actions",
            json={
                "command_id": weather_cmd_id,
                "type": "CHANGE_WEATHER",
                "payload": {"weather": "rainy"},
            },
        )
        assert weather_res.status_code == 202

        # Wait until all 3 F2 actions reach status == "applied"
        def _all_actions_applied() -> bool:
            listing = http_client.get(f"/api/simulations/{sim_id}/actions").json()
            statuses = {item["command_id"]: item["status"] for item in listing["items"]}
            return all(
                statuses.get(cid) == "applied"
                for cid in (irrigate_cmd_id, fert_cmd_id, weather_cmd_id)
            )

        _poll_until(
            _all_actions_applied,
            timeout_s=20.0,
            description="all 3 F2 action commands to reach status='applied'",
        )

        # Wait for a post-action telemetry tick reflecting increased soil moisture and nitrogen
        def _updated_telemetry() -> dict[str, Any] | None:
            d = http_client.get(f"/api/simulations/{sim_id}").json()
            lt = d.get("latest_telemetry")
            if not lt or lt["sequence"] <= baseline_seq + 3:
                return None
            if (
                lt["sensors"]["soil_moisture_percent"] > baseline_moisture + 5.0
                and lt["sensors"]["nitrogen_mg_kg"] > baseline_n + 10.0
            ):
                return lt
            return None

        updated_lt = _poll_until(
            _updated_telemetry,
            timeout_s=20.0,
            description="post-action telemetry reflecting higher moisture & nitrogen",
        )
        assert set(updated_lt["sensors"].keys()) == EXPECTED_SENSOR_KEYS

        # T09: Verify F1 History endpoints reflect runs, sensor_readings and commands
        runs_page = http_client.get(f"/api/farms/{farm['id']}/simulations")
        assert runs_page.status_code == 200
        run_ids = [item["id"] for item in runs_page.json()["items"]]
        assert sim_id in run_ids

        history_resp = http_client.get(f"/api/simulations/{sim_id}/history?limit=100&offset=0")
        assert history_resp.status_code == 200
        history = history_resp.json()
        assert history["simulation_id"] == sim_id
        assert len(history["sensor_readings"]) >= 2

        sequences = [r["sequence"] for r in history["sensor_readings"]]
        assert sequences == sorted(sequences)
        assert len(sequences) == len(set(sequences))
        for reading in history["sensor_readings"]:
            assert set(reading["sensors"].keys()) == EXPECTED_SENSOR_KEYS

        recorded_cmd_ids = {c["command_id"]: c for c in history["commands"]}
        assert started["command_id"] in recorded_cmd_ids
        assert recorded_cmd_ids[irrigate_cmd_id]["status"] == "applied"
        assert recorded_cmd_ids[fert_cmd_id]["status"] == "applied"
        assert recorded_cmd_ids[weather_cmd_id]["status"] == "applied"
    finally:
        if sim_id:
            _safe_stop_simulation(http_client, sim_id)


@pytest.mark.asyncio
async def test_t08_websocket_realtime_stream_filtering_and_monotonic_sequence(
    http_client: httpx.Client,
) -> None:
    """T08: WebSocket /ws/simulations/{id} streams only matching simulation_id with unique event_ids & ascending sequence."""

    websockets = pytest.importorskip("websockets")

    farm_a = _create_farm(http_client, name_prefix="E2E WS Target", random_seed=11)
    farm_b = _create_farm(http_client, name_prefix="E2E WS Noise", random_seed=22)

    sim_a: str | None = None
    sim_b: str | None = None
    try:
        sim_a = _start_new_simulation(http_client, farm_a["id"])["simulation_id"]
        sim_b = _start_new_simulation(http_client, farm_b["id"])["simulation_id"]
        _wait_for_run_status(http_client, sim_a, "RUNNING")
        _wait_for_run_status(http_client, sim_b, "RUNNING")

        ws_url = f"{WS_BASE_URL}/ws/simulations/{sim_a}"
        telemetry_frames: list[dict[str, Any]] = []
        seen_event_ids: set[str] = set()

        async with websockets.connect(ws_url) as ws:
            deadline = time.monotonic() + 18.0
            while len(telemetry_frames) < 3 and time.monotonic() < deadline:
                raw = await asyncio.wait_for(ws.recv(), timeout=10.0)
                envelope = json.loads(raw)

                # Must strictly belong to sim_a (never sim_b and never null-simulation heartbeat)
                assert envelope["simulation_id"] == sim_a
                assert envelope["kind"] != "heartbeat"

                event_id = envelope["event_id"]
                assert event_id not in seen_event_ids, f"Duplicate event_id over WS: {event_id}"
                seen_event_ids.add(event_id)

                if envelope["kind"] == "telemetry":
                    validate_contract("telemetry", envelope["data"])
                    telemetry_frames.append(envelope["data"])

        assert len(telemetry_frames) >= 3
        seqs = [frame["sequence"] for frame in telemetry_frames]
        assert seqs == sorted(seqs) and len(seqs) == len(set(seqs))
    finally:
        if sim_a:
            _safe_stop_simulation(http_client, sim_a)
        if sim_b:
            _safe_stop_simulation(http_client, sim_b)
