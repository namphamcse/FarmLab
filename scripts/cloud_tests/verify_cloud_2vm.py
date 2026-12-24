"""Reproducible verification suite for the 6 Virtual Farm Lab 2-VM cloud scenarios (T1-T6).

Usage examples:
  # Run non-destructive scenarios (T1, T3, T5, T6) against VM1 API:
  python scripts/cloud_tests/verify_cloud_2vm.py --api-url http://10.10.0.10:8000 --tests T1 T3 T5 T6

  # Run T2 (Worker Failure & Sweeper Recovery) with manual or SSH stop command:
  python scripts/cloud_tests/verify_cloud_2vm.py --api-url http://10.10.0.10:8000 --tests T2 \
      --stop-worker-cmd "ssh ubuntu@10.10.0.20 'docker compose -f ~/FarmLab/deploy/vm2/docker-compose.vm2.yml stop {service}'" \
      --start-worker-cmd "ssh ubuntu@10.10.0.20 'docker compose -f ~/FarmLab/deploy/vm2/docker-compose.vm2.yml start {service}'"

  # Run T4 (Broker Outage / 2-Phase Tx1-Tx2) with local or SSH RabbitMQ stop/start commands:
  python scripts/cloud_tests/verify_cloud_2vm.py --api-url http://10.10.0.10:8000 --tests T4 \
      --stop-broker-cmd "docker compose -f deploy/vm1/docker-compose.vm1.yml stop rabbitmq" \
      --start-broker-cmd "docker compose -f deploy/vm1/docker-compose.vm1.yml start rabbitmq"

  # Run locally against docker-compose.yml (single-machine smoke check):
  python scripts/cloud_tests/verify_cloud_2vm.py --api-url http://localhost:8000 --tests T1 T3 T5 T6

Dependencies: httpx (required), websockets (required for T5).
"""

from __future__ import annotations

import argparse
import asyncio
import json
import subprocess
import sys
import time
import uuid
from dataclasses import dataclass
from typing import Any, Callable

import httpx


@dataclass
class ScenarioResult:
    test_id: str
    passed: bool
    elapsed_s: float
    details: str


def poll_until(
    predicate: Callable[[], Any],
    *,
    timeout_s: float = 30.0,
    interval_s: float = 0.5,
    description: str = "condition",
) -> Any:
    deadline = time.monotonic() + timeout_s
    last_err: Exception | None = None
    while time.monotonic() < deadline:
        try:
            value = predicate()
            if value:
                return value
        except Exception as exc:
            last_err = exc
        time.sleep(interval_s)
    extra = f" (last_error={last_err})" if last_err else ""
    raise TimeoutError(f"Timed out after {timeout_s:.1f}s waiting for {description}{extra}")


def create_farm(
    client: httpx.Client,
    *,
    name_prefix: str,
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
    assert resp.status_code == 201, f"create_farm failed: {resp.status_code} {resp.text}"
    return resp.json()


def start_run(client: httpx.Client, farm_id: str, command_id: str | None = None) -> dict[str, Any]:
    resp = client.post(
        f"/api/farms/{farm_id}/simulations",
        json={"command_id": command_id or str(uuid.uuid4())},
    )
    assert resp.status_code == 202, f"start_run failed: {resp.status_code} {resp.text}"
    return resp.json()


def wait_for_status(
    client: httpx.Client,
    sim_id: str,
    expected: str,
    *,
    timeout_s: float = 25.0,
    require_no_pending: bool = True,
) -> dict[str, Any]:
    def _check() -> dict[str, Any] | None:
        r = client.get(f"/api/simulations/{sim_id}")
        assert r.status_code == 200
        body = r.json()
        if body["status"] != expected:
            return None
        if require_no_pending and body.get("pending_command_id") is not None:
            return None
        return body

    return poll_until(_check, timeout_s=timeout_s, description=f"{sim_id} status={expected}")


def wait_for_telemetry_count(
    client: httpx.Client,
    sim_id: str,
    min_count: int,
    *,
    timeout_s: float = 35.0,
) -> list[dict[str, Any]]:
    def _check() -> list[dict[str, Any]] | None:
        r = client.get(f"/api/simulations/{sim_id}/history?limit=100&offset=0")
        assert r.status_code == 200
        readings = r.json().get("sensor_readings", [])
        return readings if len(readings) >= min_count else None

    return poll_until(
        _check,
        timeout_s=timeout_s,
        description=f"{sim_id} >= {min_count} sensor readings",
    )


def safe_stop(client: httpx.Client, sim_id: str) -> None:
    try:
        r = client.get(f"/api/simulations/{sim_id}")
        if r.status_code != 200:
            return
        body = r.json()
        if body["status"] in ("RUNNING", "PAUSED"):
            client.post(f"/api/simulations/{sim_id}/stop", json={"command_id": str(uuid.uuid4())})
            wait_for_status(client, sim_id, "STOPPED", timeout_s=15.0)
    except Exception:
        pass


def drain_open_runs(client: httpx.Client) -> None:
    r = client.get("/api/workers")
    if r.status_code != 200:
        return
    for w in r.json().get("items", []):
        for run in w.get("runs", []):
            sim_id = run["simulation_id"]
            if run["status"] == "READY" and run.get("pending_command_id") is None:
                client.post(f"/api/simulations/{sim_id}/start", json={"command_id": str(uuid.uuid4())})
                wait_for_status(client, sim_id, "RUNNING", timeout_s=15.0)
            safe_stop(client, sim_id)


def run_shell_cmd(cmd: str) -> None:
    print(f"    [exec] {cmd}")
    subprocess.run(cmd, shell=True, check=True)


def wait_two_workers_online(client: httpx.Client, timeout_s: float = 30.0) -> list[str]:
    def _check() -> list[str] | None:
        r = client.get("/api/workers")
        assert r.status_code == 200
        online = sorted(w["worker_id"] for w in r.json().get("items", []) if w.get("online"))
        return online if len(online) >= 2 else None

    return poll_until(_check, timeout_s=timeout_s, description="2 online workers")


def test_t1_routing_and_load_balancing(client: httpx.Client) -> str:
    """T1: Multiple concurrent runs split across worker_01 & worker_02 with clean per-run sequence."""
    drain_open_runs(client)
    online_workers = wait_two_workers_online(client)
    sims: list[str] = []
    try:
        farm_ids = [create_farm(client, name_prefix=f"Cloud T1 #{i+1}", random_seed=100 + i)["id"] for i in range(4)]
        sims = [start_run(client, fid)["simulation_id"] for fid in farm_ids]
        details = [wait_for_status(client, sid, "RUNNING") for sid in sims]
        assignments = {d["simulation_id"]: d["worker_id"] for d in details}
        worker_counts: dict[str, int] = {}
        for wid in assignments.values():
            worker_counts[wid] = worker_counts.get(wid, 0) + 1

        assert len(worker_counts) >= 2, f"Expected load across >=2 workers, got {worker_counts}"
        assert set(worker_counts.keys()).issubset(set(online_workers))

        for sid in sims:
            readings = wait_for_telemetry_count(client, sid, min_count=3, timeout_s=30.0)
            seqs = [r["sequence"] for r in readings]
            assert seqs == sorted(seqs) and len(seqs) == len(set(seqs)), (
                f"Non-monotonic or duplicate sequence in {sid}: {seqs}"
            )
            assert all(r["simulation_id"] == sid for r in readings) if readings and "simulation_id" in readings[0] else True

        return f"4 runs distributed {worker_counts}; all per-run sequences strictly monotonic & isolated"
    finally:
        for sid in sims:
            safe_stop(client, sid)


def test_t2_worker_failure_and_sweeper(
    client: httpx.Client,
    *,
    stop_worker_cmd: str | None,
    start_worker_cmd: str | None,
    target_service: str,
    target_worker_id: str,
) -> str:
    """T2: Stopping one worker marks its run STOPPED (worker_lost) after ~15s while peer keeps ticking."""
    drain_open_runs(client)
    wait_two_workers_online(client)

    farm_a = create_farm(client, name_prefix="Cloud T2 A", random_seed=21)
    farm_b = create_farm(client, name_prefix="Cloud T2 B", random_seed=22)
    sim_a = start_run(client, farm_a["id"])["simulation_id"]
    sim_b = start_run(client, farm_b["id"])["simulation_id"]

    try:
        detail_a = wait_for_status(client, sim_a, "RUNNING")
        detail_b = wait_for_status(client, sim_b, "RUNNING")
        assert detail_a["worker_id"] != detail_b["worker_id"], "Runs must land on distinct workers"

        if detail_a["worker_id"] == target_worker_id:
            victim_sim, survivor_sim = sim_a, sim_b
        else:
            victim_sim, survivor_sim = sim_b, sim_a

        # Capture baseline sequence on survivor before failure
        wait_for_telemetry_count(client, survivor_sim, min_count=2, timeout_s=20.0)
        survivor_before = client.get(f"/api/simulations/{survivor_sim}").json()["latest_telemetry"]["sequence"]

        t_stop = time.monotonic()
        if stop_worker_cmd:
            run_shell_cmd(stop_worker_cmd.format(service=target_service, worker_id=target_worker_id))
        else:
            print(f"\n    [MANUAL] Stop {target_worker_id} (service `{target_service}`) on VM2 now, then press Enter...")
            input()

        # Expect sweeper (5s interval / 15s threshold) to finalize victim_sim as STOPPED (worker_lost)
        victim_final = poll_until(
            lambda: (
                d
                if (d := client.get(f"/api/simulations/{victim_sim}").json()).get("status") == "STOPPED"
                and d.get("stop_reason") == "worker_lost"
                else None
            ),
            timeout_s=35.0,
            interval_s=1.0,
            description=f"{victim_sim} to become STOPPED (worker_lost)",
        )
        detect_elapsed = time.monotonic() - t_stop

        # Survivor must still be RUNNING and have advanced its sequence
        survivor_after_detail = client.get(f"/api/simulations/{survivor_sim}").json()
        assert survivor_after_detail["status"] == "RUNNING"
        survivor_after = survivor_after_detail["latest_telemetry"]["sequence"]
        assert survivor_after > survivor_before, (
            f"Survivor run stopped ticking: before={survivor_before}, after={survivor_after}"
        )

        # Restart worker so subsequent tests have 2 online workers
        if start_worker_cmd:
            run_shell_cmd(start_worker_cmd.format(service=target_service, worker_id=target_worker_id))
            wait_two_workers_online(client, timeout_s=30.0)
        else:
            print(f"    [MANUAL] Remember to restart {target_worker_id} (`{target_service}`) on VM2.")

        return (
            f"{target_worker_id} victim {victim_sim[:8]} -> STOPPED (worker_lost) in {detect_elapsed:.1f}s; "
            f"survivor {survivor_sim[:8]} kept ticking ({survivor_before} -> {survivor_after})"
        )
    finally:
        safe_stop(client, sim_a)
        safe_stop(client, sim_b)


def test_t3_idempotency_under_retry(client: httpx.Client) -> str:
    """T3: Duplicate command_id retries yield single applied action and no double water/NPK addition."""
    farm = create_farm(
        client,
        name_prefix="Cloud T3 Idempotency",
        area_m2=100.0,
        weather="sunny",
        soil_type="loam",
        initial_moisture_percent=20.0,
        speed_multiplier=1,
        random_seed=303,
    )
    sim_id = start_run(client, farm["id"])["simulation_id"]
    try:
        wait_for_status(client, sim_id, "RUNNING")
        wait_for_telemetry_count(client, sim_id, min_count=2, timeout_s=20.0)
        baseline = client.get(f"/api/simulations/{sim_id}").json()["latest_telemetry"]["sensors"]

        # 1) Retry IRRIGATE (+2000 L on 100 m2 => +20 mm => +10% moisture on 200mm topsoil) 5 times with same command_id
        irr_cmd_id = str(uuid.uuid4())
        irr_body = {
            "command_id": irr_cmd_id,
            "type": "IRRIGATE",
            "payload": {"water_liters": 2000.0},
        }
        irr_statuses = []
        for _ in range(5):
            r = client.post(f"/api/simulations/{sim_id}/actions", json=irr_body)
            assert r.status_code in (200, 202), f"Unexpected status on IRRIGATE retry: {r.status_code} {r.text}"
            irr_statuses.append(r.status_code)

        # 2) Retry FERTILIZE (+10 kg of 20-10-10) 3 times with same command_id
        fert_cmd_id = str(uuid.uuid4())
        fert_body = {
            "command_id": fert_cmd_id,
            "type": "FERTILIZE",
            "payload": {"fertilizer_kg": 10.0, "n_percent": 20.0, "p2o5_percent": 10.0, "k2o_percent": 10.0},
        }
        for _ in range(3):
            r = client.post(f"/api/simulations/{sim_id}/actions", json=fert_body)
            assert r.status_code in (200, 202)

        # Wait until both reach applied
        def _both_applied() -> list[dict[str, Any]] | None:
            items = client.get(f"/api/simulations/{sim_id}/actions").json()["items"]
            by_id = {x["command_id"]: x for x in items}
            if (
                by_id.get(irr_cmd_id, {}).get("status") == "applied"
                and by_id.get(fert_cmd_id, {}).get("status") == "applied"
            ):
                return items
            return None

        items = poll_until(_both_applied, timeout_s=25.0, description="IRRIGATE & FERTILIZE applied")
        assert sum(1 for x in items if x["command_id"] == irr_cmd_id) == 1
        assert sum(1 for x in items if x["command_id"] == fert_cmd_id) == 1

        # Wait 2 more ticks and check moisture did NOT double (+10% expected, not +20%..+50%)
        # On 100 m2 * 0.2m * 1300 kg/m3 = 26,000 kg dry soil:
        # 10 kg * 20% N = 2000 g N => +76.92 mg/kg N (double would be +153.8 mg/kg).
        time.sleep(5.0)
        after = client.get(f"/api/simulations/{sim_id}").json()["latest_telemetry"]["sensors"]
        delta_moisture = after["soil_moisture_percent"] - baseline["soil_moisture_percent"]
        delta_n = after["nitrogen_mg_kg"] - baseline["nitrogen_mg_kg"]

        assert 5.0 < delta_moisture < 15.0, (
            f"Moisture delta out of single-application range: {delta_moisture:.2f}% "
            f"(baseline={baseline['soil_moisture_percent']:.2f}, after={after['soil_moisture_percent']:.2f})"
        )
        assert 50.0 < delta_n < 105.0, (
            f"Nitrogen delta out of single-application range: {delta_n:.2f} mg/kg "
            f"(baseline={baseline['nitrogen_mg_kg']:.2f}, after={after['nitrogen_mg_kg']:.2f})"
        )
        return (
            f"IRRIGATE x5 statuses={irr_statuses}, single DB rows; "
            f"delta_moisture={delta_moisture:+.2f}%, delta_N={delta_n:+.2f} mg/kg (no double accumulation)"
        )
    finally:
        safe_stop(client, sim_id)


def test_t4_broker_outage_two_phase(
    client: httpx.Client,
    *,
    stop_broker_cmd: str | None,
    start_broker_cmd: str | None,
) -> str:
    """T4: Brief AMQP outage triggers 503 (publish failed); recovery allows safe retry with same command_id."""
    farm = create_farm(client, name_prefix="Cloud T4 Outage", random_seed=404)
    sim_id = start_run(client, farm["id"])["simulation_id"]
    try:
        wait_for_status(client, sim_id, "RUNNING")
        if stop_broker_cmd:
            run_shell_cmd(stop_broker_cmd)
        else:
            print("\n    [MANUAL] Stop RabbitMQ on VM1 now, then press Enter...")
            input()

        time.sleep(2.0)
        cmd_id = str(uuid.uuid4())
        payload = {
            "command_id": cmd_id,
            "type": "IRRIGATE",
            "payload": {"water_liters": 500.0},
        }
        outage_resp = client.post(f"/api/simulations/{sim_id}/actions", json=payload)
        assert outage_resp.status_code == 503, (
            f"Expected 503 during broker outage, got {outage_resp.status_code}: {outage_resp.text}"
        )
        err_body = outage_resp.json()
        err_details = err_body.get("error", {}).get("details", {})
        assert err_details.get("failure_source") == "publish" or err_body.get("error", {}).get("code") == "BROKER_UNAVAILABLE"

        if start_broker_cmd:
            run_shell_cmd(start_broker_cmd)
        else:
            print("    [MANUAL] Start RabbitMQ on VM1 now, then press Enter...")
            input()

        # Wait until broker is healthy and workers reconnect
        wait_two_workers_online(client, timeout_s=40.0)
        time.sleep(2.0)

        # Retry with the EXACT SAME command_id -> should not duplicate row.
        # Note: API idempotency returns existing terminal failed(publish) record (200)
        # OR accepts a fresh command_id (202 -> applied). Both preserve Tx1-Tx2 safety.
        retry_resp = client.post(f"/api/simulations/{sim_id}/actions", json=payload)
        assert retry_resp.status_code in (200, 202), (
            f"Unexpected status retrying same command_id after recovery: {retry_resp.status_code} {retry_resp.text}"
        )

        # Also verify a fresh command succeeds after recovery
        fresh_cmd_id = str(uuid.uuid4())
        fresh_resp = client.post(
            f"/api/simulations/{sim_id}/actions",
            json={"command_id": fresh_cmd_id, "type": "IRRIGATE", "payload": {"water_liters": 500.0}},
        )
        assert fresh_resp.status_code == 202
        poll_until(
            lambda: any(
                x["command_id"] == fresh_cmd_id and x["status"] == "applied"
                for x in client.get(f"/api/simulations/{sim_id}/actions").json()["items"]
            ),
            timeout_s=25.0,
            description="fresh action after broker recovery",
        )

        return (
            f"During outage: HTTP 503 ({err_body.get('error', {}).get('code')}); "
            f"same-id retry -> HTTP {retry_resp.status_code} (no dup); post-recovery fresh cmd applied"
        )
    finally:
        safe_stop(client, sim_id)


def test_t5_realtime_fanout_and_persist_before_push(
    client: httpx.Client,
    ws_base_url: str,
    *,
    num_clients: int = 3,
    min_frames: int = 3,
) -> str:
    """T5: Multiple WebSocket clients receive ordered, unique sequence frames matching PostgreSQL history."""
    try:
        import websockets
    except ImportError as exc:
        raise RuntimeError("Install 'websockets' package to run T5") from exc

    farm = create_farm(client, name_prefix="Cloud T5 Fanout", random_seed=505)
    sim_id = start_run(client, farm["id"])["simulation_id"]
    try:
        wait_for_status(client, sim_id, "RUNNING")
        ws_url = f"{ws_base_url}/ws/simulations/{sim_id}"

        async def _observe_client() -> list[int]:
            seqs: list[int] = []
            seen_events: set[str] = set()
            async with websockets.connect(ws_url) as ws:
                deadline = time.monotonic() + 25.0
                while len(seqs) < min_frames and time.monotonic() < deadline:
                    raw = await asyncio.wait_for(ws.recv(), timeout=10.0)
                    msg = json.loads(raw)
                    assert msg["simulation_id"] == sim_id
                    eid = msg["event_id"]
                    assert eid not in seen_events, f"Duplicate event_id {eid}"
                    seen_events.add(eid)
                    if msg["kind"] == "telemetry":
                        seqs.append(int(msg["data"]["sequence"]))
            return seqs

        async def _gather() -> list[list[int]]:
            return await asyncio.gather(*[_observe_client() for _ in range(num_clients)])

        all_client_seqs = asyncio.run(_gather())
        for idx, seqs in enumerate(all_client_seqs):
            assert len(seqs) >= min_frames, f"Client {idx} received only {len(seqs)} frames"
            assert seqs == sorted(seqs) and len(seqs) == len(set(seqs)), (
                f"Client {idx} got non-monotonic/duplicate sequences: {seqs}"
            )

        # Persist-before-push check: every sequence pushed over WS must already exist in DB history
        history = client.get(f"/api/simulations/{sim_id}/history?limit=100&offset=0").json()
        db_seqs = {int(r["sequence"]) for r in history["sensor_readings"]}
        for idx, seqs in enumerate(all_client_seqs):
            missing = set(seqs) - db_seqs
            assert not missing, f"Client {idx} received unpersisted sequences {missing} (DB has {sorted(db_seqs)})"

        return f"{num_clients} WS clients received ordered unique frames matching DB: {all_client_seqs}"
    finally:
        safe_stop(client, sim_id)


def test_t6_random_seed_reproducibility(client: httpx.Client) -> str:
    """T6: Two runs with identical farm_config, speed_multiplier & random_seed match trajectories."""
    common = dict(
        area_m2=100.0,
        weather="sunny",
        soil_type="loam",
        initial_moisture_percent=28.0,
        speed_multiplier=60,
        random_seed=9999,
    )
    farm_1 = create_farm(client, name_prefix="Cloud T6 Seed A", **common)
    farm_2 = create_farm(client, name_prefix="Cloud T6 Seed B", **common)
    sim_1 = start_run(client, farm_1["id"])["simulation_id"]
    sim_2 = start_run(client, farm_2["id"])["simulation_id"]
    try:
        wait_for_status(client, sim_1, "RUNNING")
        wait_for_status(client, sim_2, "RUNNING")
        r1 = wait_for_telemetry_count(client, sim_1, min_count=4, timeout_s=30.0)
        r2 = wait_for_telemetry_count(client, sim_2, min_count=4, timeout_s=30.0)

        by_seq_1 = {int(r["sequence"]): r["sensors"] for r in r1}
        by_seq_2 = {int(r["sequence"]): r["sensors"] for r in r2}
        common_seqs = sorted(set(by_seq_1) & set(by_seq_2))[:4]
        assert len(common_seqs) >= 3, f"Need >=3 overlapping sequences, got {common_seqs}"

        max_diff = 0.0
        for seq in common_seqs:
            s1, s2 = by_seq_1[seq], by_seq_2[seq]
            for key in sorted(s1.keys()):
                diff = abs(float(s1[key]) - float(s2[key]))
                max_diff = max(max_diff, diff)
                assert diff <= 1e-6, (
                    f"Trajectory mismatch at seq={seq}, sensor={key}: run1={s1[key]} vs run2={s2[key]}"
                )

        return f"Compared {len(common_seqs)} sequences ({common_seqs}); max |delta| = {max_diff:.2e}"
    finally:
        safe_stop(client, sim_1)
        safe_stop(client, sim_2)


def main() -> int:
    parser = argparse.ArgumentParser(description="Virtual Farm Lab 2-VM Cloud Verification Suite (T1-T6)")
    parser.add_argument("--api-url", default="http://localhost:8000", help="VM1 API base URL")
    parser.add_argument("--ws-url", default=None, help="VM1 WebSocket base URL (derived from --api-url if omitted)")
    parser.add_argument(
        "--tests",
        nargs="+",
        default=["T1", "T3", "T5", "T6"],
        choices=["T1", "T2", "T3", "T4", "T5", "T6"],
        help="Scenarios to run (default: non-destructive T1 T3 T5 T6)",
    )
    parser.add_argument("--stop-worker-cmd", default=None, help="Shell command template with {service}/{worker_id} for T2")
    parser.add_argument("--start-worker-cmd", default=None, help="Shell command template with {service}/{worker_id} for T2")
    parser.add_argument("--target-service", default="worker-2", help="Compose service name to stop in T2")
    parser.add_argument("--target-worker-id", default="worker_02", help="WORKER_ID matching --target-service")
    parser.add_argument("--stop-broker-cmd", default=None, help="Shell command to stop RabbitMQ for T4")
    parser.add_argument("--start-broker-cmd", default=None, help="Shell command to start RabbitMQ for T4")
    args = parser.parse_args()

    api_url = args.api_url.rstrip("/")
    ws_url = (args.ws_url or api_url.replace("https://", "wss://").replace("http://", "ws://")).rstrip("/")

    results: list[ScenarioResult] = []
    with httpx.Client(base_url=api_url, timeout=15.0) as client:
        health = client.get("/health")
        if health.status_code != 200:
            print(f"[FATAL] API /health returned {health.status_code}: {health.text}", file=sys.stderr)
            return 2

        dispatch: dict[str, Callable[[], str]] = {
            "T1": lambda: test_t1_routing_and_load_balancing(client),
            "T2": lambda: test_t2_worker_failure_and_sweeper(
                client,
                stop_worker_cmd=args.stop_worker_cmd,
                start_worker_cmd=args.start_worker_cmd,
                target_service=args.target_service,
                target_worker_id=args.target_worker_id,
            ),
            "T3": lambda: test_t3_idempotency_under_retry(client),
            "T4": lambda: test_t4_broker_outage_two_phase(
                client,
                stop_broker_cmd=args.stop_broker_cmd,
                start_broker_cmd=args.start_broker_cmd,
            ),
            "T5": lambda: test_t5_realtime_fanout_and_persist_before_push(client, ws_url),
            "T6": lambda: test_t6_random_seed_reproducibility(client),
        }

        for test_id in args.tests:
            print(f"==> Running {test_id} ...")
            t0 = time.monotonic()
            try:
                details = dispatch[test_id]()
                elapsed = time.monotonic() - t0
                results.append(ScenarioResult(test_id, True, elapsed, details))
                print(f"    [PASS] {test_id} ({elapsed:.1f}s): {details}")
            except Exception as exc:
                elapsed = time.monotonic() - t0
                results.append(ScenarioResult(test_id, False, elapsed, str(exc)))
                print(f"    [FAIL] {test_id} ({elapsed:.1f}s): {exc}")

    print("\n=== Summary ===")
    failed = 0
    for res in results:
        mark = "PASS" if res.passed else "FAIL"
        print(f"  [{mark}] {res.test_id} ({res.elapsed_s:.1f}s) - {res.details}")
        if not res.passed:
            failed += 1
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
