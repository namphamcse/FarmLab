"""Unit tests for F3 SimulationLifecycleService transitions, pending_command_id and retries."""

from __future__ import annotations

import copy
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any

import pytest

import app.features.runs.service as service_module
from app.core.errors import ApiError
from app.features.runs.repository import RunsApiRepository
from app.features.runs.schema import (
    LifecycleCommandRequest,
    ResetSimulationRequest,
    StartSimulationRequest,
)
from app.features.runs.service import SimulationLifecycleService
from farmlab_shared.db.models.command import SimulationCommand
from farmlab_shared.db.models.farm import Farm
from farmlab_shared.db.models.runs import SimulationRun
from farmlab_shared.messaging import BrokerUnavailableError


class _InMemoryStore:
    def __init__(self) -> None:
        self.farms: dict[uuid.UUID, Farm] = {}
        self.runs: dict[uuid.UUID, SimulationRun] = {}
        self.commands: dict[uuid.UUID, SimulationCommand] = {}
        self.online_workers: list[str] = ["worker_01", "worker_02"]


class _FakePublisher:
    def __init__(self) -> None:
        self.published: list[tuple[str, dict[str, Any]]] = []
        self.fail_next: bool = False

    async def publish_command(self, *, worker_id: str, command: dict[str, Any]) -> None:
        if self.fail_next:
            self.fail_next = False
            raise BrokerUnavailableError("Simulated RabbitMQ outage")
        self.published.append((worker_id, copy.deepcopy(command)))


@pytest.fixture
def lifecycle_env(monkeypatch: pytest.MonkeyPatch) -> tuple[_InMemoryStore, _FakePublisher, SimulationLifecycleService]:
    store = _InMemoryStore()
    farm_id = uuid.UUID("acb83f9f-f078-4c42-b514-445ea19802b6")
    now = datetime(2026, 10, 24, 12, 0, 0, tzinfo=timezone.utc)
    store.farms[farm_id] = Farm(
        id=farm_id,
        name="Farm A",
        area_m2=100.0,
        weather="sunny",
        soil_type="loam",
        initial_moisture_percent=30.0,
        speed_multiplier=60,
        random_seed=42,
        created_at=now,
        updated_at=now,
    )

    @contextmanager
    def _fake_session_scope(_factory: Any):
        yield store

    monkeypatch.setattr(service_module, "session_scope", _fake_session_scope)

    monkeypatch.setattr(
        RunsApiRepository,
        "get_farm_for_update",
        staticmethod(lambda s, fid: s.farms.get(fid)),
    )
    monkeypatch.setattr(
        RunsApiRepository,
        "get_farm_id_for_run",
        staticmethod(lambda s, sid: s.runs[sid].farm_id if sid in s.runs else None),
    )
    monkeypatch.setattr(
        RunsApiRepository,
        "farm_exists",
        staticmethod(lambda s, fid: fid in s.farms),
    )
    monkeypatch.setattr(
        RunsApiRepository.runs,
        "acquire_assignment_lock",
        staticmethod(lambda _s: None),
    )
    monkeypatch.setattr(
        RunsApiRepository.runs,
        "get_by_id",
        staticmethod(lambda s, sid, for_update=False: s.runs.get(sid)),
    )
    monkeypatch.setattr(
        RunsApiRepository.runs,
        "get_open_run_for_farm",
        staticmethod(
            lambda s, fid, for_update=False: next(
                (r for r in s.runs.values() if r.farm_id == fid and r.status != "STOPPED"),
                None,
            )
        ),
    )

    def _create_run(
        s: _InMemoryStore,
        *,
        simulation_id: uuid.UUID,
        farm_id: uuid.UUID,
        worker_id: str | None,
        farm_config: dict[str, Any],
        initial_simulated_time: datetime,
        status: str = "READY",
    ) -> SimulationRun:
        run = SimulationRun(
            id=simulation_id,
            farm_id=farm_id,
            worker_id=worker_id,
            status=status,
            farm_config=copy.deepcopy(farm_config),
            initial_simulated_time=initial_simulated_time,
            pending_command_id=None,
            last_lifecycle_sequence=None,
            created_at=datetime.now(timezone.utc),
            started_at=None,
            stopped_at=None,
            stop_reason=None,
        )
        s.runs[simulation_id] = run
        return run

    def _set_pending(
        s: _InMemoryStore,
        *,
        simulation_id: uuid.UUID,
        command_id: uuid.UUID | None,
        worker_id: str | None = None,
    ) -> None:
        run = s.runs[simulation_id]
        run.pending_command_id = command_id
        if worker_id is not None:
            run.worker_id = worker_id

    def _clear_pending(
        s: _InMemoryStore,
        *,
        simulation_id: uuid.UUID,
        command_id: uuid.UUID,
    ) -> None:
        run = s.runs[simulation_id]
        if run.pending_command_id == command_id:
            run.pending_command_id = None

    def _finalize_lost(
        s: _InMemoryStore,
        *,
        worker_id: str | None = None,
        simulation_ids: list[uuid.UUID] | None = None,
        error_message: str = "lost",
    ) -> list[SimulationRun]:
        out: list[SimulationRun] = []
        for run in s.runs.values():
            if simulation_ids is not None and run.id not in simulation_ids:
                continue
            if worker_id is not None and run.worker_id != worker_id:
                continue
            if run.status in ("RUNNING", "PAUSED") or (
                run.status == "READY" and run.pending_command_id is not None
            ):
                run.status = "STOPPED"
                run.stop_reason = "worker_lost"
                run.stopped_at = datetime.now(timezone.utc)
                run.pending_command_id = None
                out.append(run)
        return out

    monkeypatch.setattr(RunsApiRepository.runs, "create_run", staticmethod(_create_run))
    monkeypatch.setattr(RunsApiRepository.runs, "set_pending_command", staticmethod(_set_pending))
    monkeypatch.setattr(
        RunsApiRepository.runs, "clear_pending_if_matches", staticmethod(_clear_pending)
    )
    monkeypatch.setattr(
        RunsApiRepository.runs, "finalize_worker_lost", staticmethod(_finalize_lost)
    )
    monkeypatch.setattr(
        RunsApiRepository.runs,
        "get_latest_sensor_reading",
        staticmethod(lambda _s, _sid: None),
    )

    monkeypatch.setattr(
        RunsApiRepository.workers,
        "is_worker_online",
        staticmethod(
            lambda s, wid, offline_threshold_seconds=15: wid in s.online_workers
        ),
    )

    def _create_cmd(
        s: _InMemoryStore,
        *,
        command_id: uuid.UUID,
        simulation_id: uuid.UUID,
        command_type: str,
        payload: dict[str, Any],
        status: str = "pending_publish",
    ) -> SimulationCommand:
        cmd = SimulationCommand(
            command_id=command_id,
            simulation_id=simulation_id,
            type=command_type,
            payload=copy.deepcopy(payload),
            status=status,
            created_at=datetime.now(timezone.utc),
        )
        s.commands[command_id] = cmd
        return cmd

    def _mark_queued(s: _InMemoryStore, *, command_id: uuid.UUID) -> None:
        cmd = s.commands[command_id]
        if cmd.status == "pending_publish":
            cmd.status = "queued"

    def _mark_retrying(s: _InMemoryStore, *, command_id: uuid.UUID) -> None:
        cmd = s.commands[command_id]
        if cmd.status == "failed" and cmd.failure_source == "publish":
            cmd.status = "pending_publish"
            cmd.finished_at = None
            cmd.failure_source = None
            cmd.error_code = None
            cmd.error_message = None

    def _mark_failed(
        s: _InMemoryStore,
        *,
        command_id: uuid.UUID,
        failure_source: str,
        error_code: str,
        error_message: str,
    ) -> None:
        cmd = s.commands[command_id]
        if cmd.status in ("pending_publish", "queued"):
            cmd.status = "failed"
            cmd.finished_at = datetime.now(timezone.utc)
            cmd.failure_source = failure_source
            cmd.error_code = error_code
            cmd.error_message = error_message

    monkeypatch.setattr(
        RunsApiRepository.commands,
        "get_by_id",
        staticmethod(lambda s, cid, for_update=False: s.commands.get(cid)),
    )
    monkeypatch.setattr(RunsApiRepository.commands, "create_command", staticmethod(_create_cmd))
    monkeypatch.setattr(
        RunsApiRepository.commands, "mark_queued_if_pending", staticmethod(_mark_queued)
    )
    monkeypatch.setattr(
        RunsApiRepository.commands, "mark_retrying_publish", staticmethod(_mark_retrying)
    )
    monkeypatch.setattr(RunsApiRepository.commands, "mark_failed", staticmethod(_mark_failed))

    publisher = _FakePublisher()
    service = SimulationLifecycleService(
        session_factory=None,  # type: ignore[arg-type]
        publisher=publisher,  # type: ignore[arg-type]
    )
    monkeypatch.setattr(
        service._scheduler,
        "assign_worker",
        lambda s: sorted(s.online_workers)[0] if s.online_workers else None,
    )
    return store, publisher, service


@pytest.mark.asyncio
async def test_no_worker_online_returns_503_without_orphan_run(lifecycle_env) -> None:
    store, publisher, service = lifecycle_env
    store.online_workers.clear()
    farm_id = next(iter(store.farms.keys()))

    with pytest.raises(ApiError) as exc_info:
        await service.create_and_start_simulation(farm_id, StartSimulationRequest())

    assert exc_info.value.status_code == 503
    assert exc_info.value.code == "NO_WORKER_AVAILABLE"
    assert len(store.runs) == 0
    assert len(publisher.published) == 0


@pytest.mark.asyncio
async def test_publish_failure_keeps_ready_run_and_allows_idempotent_retry(lifecycle_env) -> None:
    store, publisher, service = lifecycle_env
    farm_id = next(iter(store.farms.keys()))
    cmd_id = uuid.uuid4()
    publisher.fail_next = True

    with pytest.raises(ApiError) as exc_info:
        await service.create_and_start_simulation(
            farm_id, StartSimulationRequest(command_id=cmd_id)
        )

    assert exc_info.value.status_code == 503
    assert exc_info.value.code == "BROKER_UNAVAILABLE"
    assert len(store.runs) == 1
    created_run = next(iter(store.runs.values()))
    assert created_run.status == "READY"
    assert created_run.pending_command_id is None
    assert store.commands[cmd_id].status == "failed"
    assert store.commands[cmd_id].failure_source == "publish"

    # Retry with the exact same command_id succeeds and queues the command.
    accepted = await service.create_and_start_simulation(
        farm_id, StartSimulationRequest(command_id=cmd_id)
    )
    assert accepted.simulation_id == created_run.id
    assert accepted.command_status == "queued"
    assert accepted.pending_command_id == cmd_id
    assert len(publisher.published) == 1

    # Duplicate retry after queued is idempotent and does NOT republish.
    duplicate = await service.create_and_start_simulation(
        farm_id, StartSimulationRequest(command_id=cmd_id)
    )
    assert duplicate.command_id == cmd_id
    assert len(publisher.published) == 1


@pytest.mark.asyncio
async def test_pending_lock_offline_stop_and_reset_creates_new_ready_run(lifecycle_env) -> None:
    store, _publisher, service = lifecycle_env
    farm_id = next(iter(store.farms.keys()))

    accepted = await service.create_and_start_simulation(farm_id, StartSimulationRequest())
    run = store.runs[accepted.simulation_id]

    # While pending_command_id is set, another lifecycle transition is rejected with 409.
    with pytest.raises(ApiError) as pending_err:
        await service.pause_simulation(run.id, LifecycleCommandRequest())
    assert pending_err.value.status_code == 409
    assert pending_err.value.code == "LIFECYCLE_PENDING"

    # Simulate Consumer confirming RUNNING
    run.status = "RUNNING"
    run.pending_command_id = None

    # Assigned worker goes offline -> STOP finalizes worker_lost immediately.
    store.online_workers.clear()
    stopped = await service.stop_simulation(run.id, LifecycleCommandRequest())
    assert stopped.status == "STOPPED"
    assert stopped.stop_reason == "worker_lost"

    # Reset creates a brand new READY run with worker_id=None and keeps the old STOPPED run.
    new_detail = await service.reset_simulation(run.id, ResetSimulationRequest())
    assert new_detail.simulation_id != run.id
    assert new_detail.status == "READY"
    assert new_detail.worker_id is None
    assert store.runs[run.id].status == "STOPPED"
