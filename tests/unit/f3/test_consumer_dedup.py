"""Unit tests for F3 Telemetry Consumer event_id deduplication and sequence ordering."""

from __future__ import annotations

import json
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any

import pytest

import handlers
from farmlab_shared.db.models.command import SimulationCommand
from farmlab_shared.db.models.runs import SensorReading, SimulationRun, WorkerNode
from farmlab_shared.db.repositories import (
    CommandRepository,
    EventRepository,
    RunRepository,
    WorkerRepository,
)
from handlers import PoisonMessageError, process_message_sync


class _ConsumerMemDB:
    def __init__(self) -> None:
        self.workers: dict[str, WorkerNode] = {}
        self.runs: dict[uuid.UUID, SimulationRun] = {}
        self.commands: dict[uuid.UUID, SimulationCommand] = {}
        self.events: set[uuid.UUID] = set()
        self.readings: dict[uuid.UUID, SensorReading] = {}

    def get(self, model: Any, key: Any) -> Any:
        if model is WorkerNode:
            return self.workers.get(key)
        return None


@pytest.fixture
def consumer_db(monkeypatch: pytest.MonkeyPatch) -> tuple[_ConsumerMemDB, SimulationRun]:
    db = _ConsumerMemDB()
    farm_id = uuid.UUID("acb83f9f-f078-4c42-b514-445ea19802b6")
    sim_id = uuid.UUID("bb04a714-d2f3-4989-b414-a6eafb7bb240")
    now = datetime(2026, 10, 24, 12, 0, 0, tzinfo=timezone.utc)

    db.workers["worker_01"] = WorkerNode(
        id="worker_01",
        last_seen_at=now,
        last_heartbeat_at=now,
    )
    run = SimulationRun(
        id=sim_id,
        farm_id=farm_id,
        worker_id="worker_01",
        status="READY",
        farm_config={"name": "Farm A"},
        initial_simulated_time=now,
        pending_command_id=None,
        last_lifecycle_sequence=None,
        created_at=now,
    )
    db.runs[sim_id] = run

    @contextmanager
    def _fake_scope(_factory: Any):
        yield db

    monkeypatch.setattr(handlers, "session_scope", _fake_scope)
    monkeypatch.setattr(
        WorkerRepository,
        "ensure_worker_exists",
        staticmethod(
            lambda s, wid: s.workers.setdefault(wid, WorkerNode(id=wid))
        ),
    )
    monkeypatch.setattr(
        WorkerRepository,
        "upsert_heartbeat",
        staticmethod(lambda _s, *, worker_id, occurred_at: None),
    )
    monkeypatch.setattr(
        RunRepository,
        "get_by_id",
        staticmethod(lambda s, sid, for_update=False: s.runs.get(sid)),
    )

    def _insert_event(
        s: _ConsumerMemDB,
        *,
        event_id: uuid.UUID,
        worker_id: str,
        simulation_id: uuid.UUID | None,
        sequence: int | None,
        event_type: str,
    ) -> bool:
        if event_id in s.events:
            return False
        s.events.add(event_id)
        return True

    def _insert_reading(
        s: _ConsumerMemDB,
        *,
        event_id: uuid.UUID,
        simulated_time: datetime,
        sensors: dict[str, Any],
    ) -> SensorReading:
        reading = SensorReading(
            event_id=event_id,
            simulated_time=simulated_time,
            temperature_c=float(sensors["temperature_c"]),
            air_humidity_percent=float(sensors["air_humidity_percent"]),
            light_lux=float(sensors["light_lux"]),
            rainfall_mm_h=float(sensors["rainfall_mm_h"]),
            wind_speed_m_s=float(sensors["wind_speed_m_s"]),
            soil_moisture_percent=float(sensors["soil_moisture_percent"]),
            nitrogen_mg_kg=float(sensors["nitrogen_mg_kg"]),
            phosphorus_mg_kg=float(sensors["phosphorus_mg_kg"]),
            potassium_mg_kg=float(sensors["potassium_mg_kg"]),
        )
        s.readings[event_id] = reading
        return reading

    def _apply_status(
        s: _ConsumerMemDB,
        *,
        simulation_id: uuid.UUID,
        command_id: uuid.UUID,
        new_status: str,
        sequence: int,
        occurred_at: datetime,
    ) -> SimulationRun | None:
        r = s.runs[simulation_id]
        if r.status == "STOPPED":
            return None
        if r.last_lifecycle_sequence is not None and sequence <= r.last_lifecycle_sequence:
            return None
        r.status = new_status
        r.last_lifecycle_sequence = sequence
        if r.pending_command_id == command_id:
            r.pending_command_id = None
        if new_status == "STOPPED":
            r.stop_reason = "user_stop"
            r.stopped_at = occurred_at
            r.pending_command_id = None
        return r

    monkeypatch.setattr(EventRepository, "insert_event_idempotent", staticmethod(_insert_event))
    monkeypatch.setattr(EventRepository, "insert_sensor_reading", staticmethod(_insert_reading))
    monkeypatch.setattr(RunRepository, "apply_status_changed", staticmethod(_apply_status))
    monkeypatch.setattr(
        RunRepository,
        "clear_pending_if_matches",
        staticmethod(lambda _s, *, simulation_id, command_id: None),
    )
    monkeypatch.setattr(
        CommandRepository,
        "mark_applied",
        staticmethod(lambda _s, *, command_id: None),
    )
    monkeypatch.setattr(
        CommandRepository,
        "mark_failed",
        staticmethod(lambda _s, **kwargs: None),
    )
    return db, run


def test_telemetry_event_id_deduplication_still_emits_realtime(consumer_db) -> None:
    db, run = consumer_db
    event_id = str(uuid.uuid4())
    telemetry_msg = {
        "event_id": event_id,
        "farm_id": str(run.farm_id),
        "simulation_id": str(run.id),
        "worker_id": "worker_01",
        "sequence": 1,
        "simulated_time": "2026-10-24T12:01:00Z",
        "sensors": {
            "temperature_c": 30.0,
            "air_humidity_percent": 65.0,
            "light_lux": 50000.0,
            "rainfall_mm_h": 0.0,
            "wind_speed_m_s": 2.1,
            "soil_moisture_percent": 31.0,
            "nitrogen_mg_kg": 120.0,
            "phosphorus_mg_kg": 45.0,
            "potassium_mg_kg": 180.0,
        },
    }
    raw = json.dumps(telemetry_msg).encode("utf-8")

    first = process_message_sync(None, routing_key="telemetry", raw_body=raw)  # type: ignore[arg-type]
    assert first.deduplicated is False
    assert len(db.readings) == 1
    assert first.realtime_envelope["simulation_id"] == str(run.id)

    # Re-delivering the exact same event_id skips DB write but still returns realtime envelope.
    second = process_message_sync(None, routing_key="telemetry", raw_body=raw)  # type: ignore[arg-type]
    assert second.deduplicated is True
    assert len(db.readings) == 1
    assert second.realtime_envelope["event_id"] == event_id


def test_stale_sequence_and_terminal_status_do_not_overwrite_run(consumer_db) -> None:
    _db, run = consumer_db

    def _status_event(seq: int, status: str) -> bytes:
        return json.dumps(
            {
                "event_id": str(uuid.uuid4()),
                "type": "SIMULATION_STATUS_CHANGED",
                "worker_id": "worker_01",
                "simulation_id": str(run.id),
                "sequence": seq,
                "occurred_at": "2026-10-24T12:05:00Z",
                "payload": {
                    "command_id": str(uuid.uuid4()),
                    "status": status,
                },
            }
        ).encode("utf-8")

    process_message_sync(
        None,  # type: ignore[arg-type]
        routing_key="event.SIMULATION_STATUS_CHANGED",
        raw_body=_status_event(5, "PAUSED"),
    )
    assert run.status == "PAUSED"
    assert run.last_lifecycle_sequence == 5

    # Older sequence (3) arrives out-of-order -> must NOT overwrite PAUSED back to RUNNING.
    process_message_sync(
        None,  # type: ignore[arg-type]
        routing_key="event.SIMULATION_STATUS_CHANGED",
        raw_body=_status_event(3, "RUNNING"),
    )
    assert run.status == "PAUSED"
    assert run.last_lifecycle_sequence == 5

    # Once STOPPED, even a higher sequence must NOT revive the terminal run.
    process_message_sync(
        None,  # type: ignore[arg-type]
        routing_key="event.SIMULATION_STATUS_CHANGED",
        raw_body=_status_event(6, "STOPPED"),
    )
    assert run.status == "STOPPED"

    process_message_sync(
        None,  # type: ignore[arg-type]
        routing_key="event.SIMULATION_STATUS_CHANGED",
        raw_body=_status_event(7, "RUNNING"),
    )
    assert run.status == "STOPPED"


def test_invalid_schema_raises_poison_message_error(consumer_db) -> None:
    with pytest.raises(PoisonMessageError):
        process_message_sync(
            None,  # type: ignore[arg-type]
            routing_key="telemetry",
            raw_body=b'{"not": "valid telemetry"}',
        )
