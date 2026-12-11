"""Unit tests for F3 SimulationSession command deduplication, sequence ordering and determinism."""

from __future__ import annotations

import asyncio
import uuid
from typing import Any

import pytest

from farmlab_shared.contracts import validate_contract
from runtime.manager import SimulationManager


class _RecordingSink:
    def __init__(self) -> None:
        self.telemetry: list[dict[str, Any]] = []
        self.events: list[dict[str, Any]] = []

    async def publish_telemetry(self, payload: dict[str, Any]) -> None:
        validate_contract("telemetry", payload)
        self.telemetry.append(payload)

    async def publish_domain_event(self, payload: dict[str, Any]) -> None:
        validate_contract("event", payload)
        self.events.append(payload)


def _sample_farm_config(seed: int = 42) -> dict[str, Any]:
    return {
        "name": "Farm A",
        "weather": "sunny",
        "soil": {"type": "loam", "initial_moisture_percent": 30.0},
        "area_m2": 100.0,
        "simulation": {"speed_multiplier": 60, "random_seed": seed},
    }


@pytest.mark.asyncio
async def test_session_command_dedup_sequence_and_lifecycle() -> None:
    sink = _RecordingSink()
    manager = SimulationManager(
        worker_id="worker_01",
        sink=sink,
        tick_interval_seconds=2.0,
        auto_tick=False,
    )

    sim_id = str(uuid.uuid4())
    farm_id = str(uuid.uuid4())
    start_cmd_id = str(uuid.uuid4())
    start_cmd = {
        "command_id": start_cmd_id,
        "simulation_id": sim_id,
        "type": "SIMULATION_START",
        "payload": {
            "farm_id": farm_id,
            "farm_config": _sample_farm_config(seed=42),
            "simulated_time": "2026-10-24T12:00:00Z",
        },
        "created_at": "2026-10-24T12:00:00Z",
    }

    await manager.handle_command(start_cmd)
    assert manager.active_simulation_ids() == [sim_id]
    assert len(sink.events) == 1
    assert sink.events[0]["sequence"] == 1
    assert sink.events[0]["payload"] == {"command_id": start_cmd_id, "status": "RUNNING"}

    # Duplicate SIMULATION_START with same command_id is deduplicated (no extra event).
    await manager.handle_command(start_cmd)
    assert len(sink.events) == 1

    # Deterministic tick -> sequence 2
    session = manager.get_session(sim_id)
    assert session is not None
    await session.trigger_tick()
    assert len(sink.telemetry) == 1
    assert sink.telemetry[0]["sequence"] == 2

    # IRRIGATE action + duplicate IRRIGATE dedup -> sequence 3
    irrigate_id = str(uuid.uuid4())
    irrigate_cmd = {
        "command_id": irrigate_id,
        "simulation_id": sim_id,
        "type": "IRRIGATE",
        "payload": {"water_liters": 50.0},
        "created_at": "2026-10-24T12:00:05Z",
    }
    await manager.handle_command(irrigate_cmd)
    await manager.handle_command(irrigate_cmd)
    assert len(sink.events) == 2
    assert sink.events[1]["type"] == "ACTION_APPLIED"
    assert sink.events[1]["sequence"] == 3

    # STOP -> sequence 4 and removed from active_simulation_ids
    stop_cmd = {
        "command_id": str(uuid.uuid4()),
        "simulation_id": sim_id,
        "type": "SIMULATION_STOP",
        "payload": {},
        "created_at": "2026-10-24T12:00:10Z",
    }
    await manager.handle_command(stop_cmd)
    assert sink.events[2]["sequence"] == 4
    assert sink.events[2]["payload"]["status"] == "STOPPED"
    assert manager.active_simulation_ids() == []

    # A replay delivered after the actor has been removed must not start a new one.
    await manager.handle_command(start_cmd)
    assert manager.get_session(sim_id) is None
    assert len(sink.events) == 3


@pytest.mark.asyncio
async def test_start_replay_queued_during_stop_is_released() -> None:
    stopping = asyncio.Event()
    confirm_stop = asyncio.Event()

    class DelayedStopSink(_RecordingSink):
        async def publish_domain_event(self, payload: dict[str, Any]) -> None:
            if payload["payload"].get("status") == "STOPPED":
                stopping.set()
                await confirm_stop.wait()
            await super().publish_domain_event(payload)

    sink = DelayedStopSink()
    manager = SimulationManager(worker_id="worker_01", sink=sink, auto_tick=False)
    sim_id = str(uuid.uuid4())
    timestamp = "2026-10-24T12:00:00Z"
    start = {
        "command_id": str(uuid.uuid4()),
        "simulation_id": sim_id,
        "type": "SIMULATION_START",
        "created_at": timestamp,
        "payload": {
            "farm_id": str(uuid.uuid4()),
            "farm_config": _sample_farm_config(),
            "simulated_time": timestamp,
        },
    }
    await manager.handle_command(start)
    stop = asyncio.create_task(manager.handle_command({
        **start, "command_id": str(uuid.uuid4()), "type": "SIMULATION_STOP", "payload": {},
    }))
    await asyncio.wait_for(stopping.wait(), timeout=1)
    replay = asyncio.create_task(manager.handle_command(start))
    await asyncio.sleep(0)
    assert not replay.done()
    confirm_stop.set()
    await asyncio.wait_for(asyncio.gather(stop, replay), timeout=1)
    assert manager.get_session(sim_id) is None
    assert [event["payload"]["status"] for event in sink.events] == ["RUNNING", "STOPPED"]


@pytest.mark.asyncio
async def test_identical_seed_produces_deterministic_telemetry() -> None:
    readings: list[dict[str, float]] = []
    for _ in range(2):
        sink = _RecordingSink()
        manager = SimulationManager(
            worker_id="worker_01",
            sink=sink,
            tick_interval_seconds=5.0,
            auto_tick=False,
        )
        sim_id = str(uuid.uuid4())
        await manager.handle_command(
            {
                "command_id": str(uuid.uuid4()),
                "simulation_id": sim_id,
                "type": "SIMULATION_START",
                "payload": {
                    "farm_id": str(uuid.uuid4()),
                    "farm_config": _sample_farm_config(seed=99),
                    "simulated_time": "2026-10-24T12:00:00Z",
                },
                "created_at": "2026-10-24T12:00:00Z",
            }
        )
        session = manager.get_session(sim_id)
        assert session is not None
        await session.trigger_tick()
        readings.append(sink.telemetry[0]["sensors"])
        await manager.shutdown_all()

    assert readings[0] == readings[1]
