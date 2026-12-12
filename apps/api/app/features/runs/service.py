"""F3 Simulation Lifecycle and Worker Monitoring service.

Never executes simulation physics in the API process. All state transitions
follow the contract rule:
1. Tx1 (sync SQLAlchemy in worker thread): advisory lock + row lock, validate
   transition, assign online Worker (for START), insert ``simulation_commands``
   as ``pending_publish`` and set ``simulation_runs.pending_command_id``.
2. Publish persistent message to ``farm.commands`` (routing key = ``worker_id``)
   with publisher confirms and ``mandatory=True``.
3. Tx2: transition command ``pending_publish -> queued`` (without clobbering
   any faster Consumer outcome), or on publish error mark command ``failed``
   (``failure_source='publish'``) and release ``pending_command_id`` so the
   client can retry with the exact same ``command_id``.
"""

from __future__ import annotations

import asyncio
import copy
import logging
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session, sessionmaker

from app.core.errors import ApiError
from app.features.runs.repository import RunsApiRepository
from app.features.runs.scheduler import WorkerScheduler
from app.features.runs.schema import (
    LatestTelemetrySchema,
    LifecycleCommandRequest,
    ResetSimulationRequest,
    SensorValuesSchema,
    SimulationCommandAcceptedResponse,
    SimulationDetailResponse,
    SimulationListResponse,
    StartSimulationRequest,
    WorkerAssignedRunSchema,
    WorkerListResponse,
    WorkerNodeSchema,
)
from farmlab_shared.contracts import ContractValidationError, validate_contract
from farmlab_shared.db import session_scope
from farmlab_shared.db.models.command import SimulationCommand
from farmlab_shared.db.models.farm import farm_to_config
from farmlab_shared.db.models.runs import SensorReading, SimulationRun
from farmlab_shared.db.repositories import DEFAULT_OFFLINE_THRESHOLD_SECONDS
from farmlab_shared.messaging import (
    CommandPublisher,
    PublishError,
    build_realtime_envelope,
    format_utc_iso,
)

logger = logging.getLogger(__name__)

LocalRealtimeCallback = Callable[[dict[str, Any]], Awaitable[None]]


@dataclass(slots=True)
class _PublishPlan:
    needs_publish: bool
    worker_id: str | None = None
    simulation_id: uuid.UUID | None = None
    command_id: uuid.UUID | None = None
    envelope: dict[str, Any] | None = None
    immediate_response: SimulationCommandAcceptedResponse | None = None
    realtime_notice: dict[str, Any] | None = None


def _build_accepted_response(
    run: SimulationRun,
    command: SimulationCommand,
) -> SimulationCommandAcceptedResponse:
    return SimulationCommandAcceptedResponse(
        simulation_id=run.id,
        command_id=command.command_id,
        farm_id=run.farm_id,
        worker_id=run.worker_id,
        status=run.status,  # type: ignore[arg-type]
        pending_command_id=run.pending_command_id,
        command_status=command.status,  # type: ignore[arg-type]
        stop_reason=run.stop_reason,  # type: ignore[arg-type]
    )


def _build_detail_response(
    run: SimulationRun,
    latest: tuple[SensorReading, int] | None,
) -> SimulationDetailResponse:
    latest_schema: LatestTelemetrySchema | None = None
    if latest is not None:
        reading, sequence = latest
        latest_schema = LatestTelemetrySchema(
            event_id=reading.event_id,
            sequence=sequence,
            simulated_time=format_utc_iso(reading.simulated_time),
            sensors=SensorValuesSchema(
                temperature_c=reading.temperature_c,
                air_humidity_percent=reading.air_humidity_percent,
                light_lux=reading.light_lux,
                rainfall_mm_h=reading.rainfall_mm_h,
                wind_speed_m_s=reading.wind_speed_m_s,
                soil_moisture_percent=reading.soil_moisture_percent,
                nitrogen_mg_kg=reading.nitrogen_mg_kg,
                phosphorus_mg_kg=reading.phosphorus_mg_kg,
                potassium_mg_kg=reading.potassium_mg_kg,
            ),
        )

    return SimulationDetailResponse(
        simulation_id=run.id,
        farm_id=run.farm_id,
        worker_id=run.worker_id,
        status=run.status,  # type: ignore[arg-type]
        farm_config=run.farm_config,
        initial_simulated_time=format_utc_iso(run.initial_simulated_time),
        pending_command_id=run.pending_command_id,
        last_lifecycle_sequence=run.last_lifecycle_sequence,
        created_at=format_utc_iso(run.created_at),
        started_at=format_utc_iso(run.started_at) if run.started_at else None,
        stopped_at=format_utc_iso(run.stopped_at) if run.stopped_at else None,
        stop_reason=run.stop_reason,  # type: ignore[arg-type]
        latest_telemetry=latest_schema,
    )


def _build_command_envelope(command: SimulationCommand) -> dict[str, Any]:
    envelope = {
        "command_id": str(command.command_id),
        "simulation_id": str(command.simulation_id),
        "type": command.type,
        "payload": command.payload,
        "created_at": format_utc_iso(command.created_at),
    }
    try:
        validate_contract("command", envelope)
    except ContractValidationError as exc:
        raise ApiError(
            status_code=422,
            code="INVALID_COMMAND_PAYLOAD",
            message=str(exc),
        ) from exc
    return envelope


class SimulationLifecycleService:
    """Application service orchestrating simulation lifecycle and Worker queries."""

    def __init__(
        self,
        session_factory: sessionmaker[Session],
        publisher: CommandPublisher,
        *,
        offline_threshold_seconds: int = DEFAULT_OFFLINE_THRESHOLD_SECONDS,
        local_realtime_notify: LocalRealtimeCallback | None = None,
    ) -> None:
        self._session_factory = session_factory
        self._publisher = publisher
        self._offline_threshold_seconds = offline_threshold_seconds
        self._scheduler = WorkerScheduler(offline_threshold_seconds=offline_threshold_seconds)
        self._local_realtime_notify = local_realtime_notify

    async def _run_db(self, fn: Callable[[Session], Any]) -> Any:
        def _wrapped() -> Any:
            try:
                with session_scope(self._session_factory) as session:
                    return fn(session)
            except ApiError:
                raise
            except IntegrityError as exc:
                msg = str(exc.orig) if exc.orig else str(exc)
                if "one_open_run_per_farm" in msg:
                    raise ApiError(
                        status_code=409,
                        code="OPEN_RUN_EXISTS",
                        message="Farm already has a non-STOPPED simulation run.",
                    ) from exc
                if "simulation_commands_pkey" in msg or "command_in_run" in msg:
                    raise ApiError(
                        status_code=409,
                        code="COMMAND_CONFLICT",
                        message="command_id already exists with a conflicting command.",
                    ) from exc
                raise
            except OperationalError as exc:
                raise ApiError(
                    status_code=503,
                    code="DATABASE_UNAVAILABLE",
                    message="Database is temporarily unavailable.",
                ) from exc

        return await asyncio.to_thread(_wrapped)

    async def _execute_publish_plan(
        self,
        plan: _PublishPlan,
    ) -> SimulationCommandAcceptedResponse:
        if plan.realtime_notice is not None and self._local_realtime_notify is not None:
            try:
                await self._local_realtime_notify(plan.realtime_notice)
            except Exception as exc:
                logger.warning("Failed to notify local realtime hub: %s", exc)

        if not plan.needs_publish:
            assert plan.immediate_response is not None
            return plan.immediate_response

        assert plan.worker_id is not None
        assert plan.simulation_id is not None
        assert plan.command_id is not None
        assert plan.envelope is not None

        try:
            await self._publisher.publish_command(
                worker_id=plan.worker_id,
                command=plan.envelope,
            )
        except (PublishError, Exception) as exc:
            error_text = str(exc) or exc.__class__.__name__

            def _record_publish_failure(session: Session) -> None:
                RunsApiRepository.runs.clear_pending_if_matches(
                    session,
                    simulation_id=plan.simulation_id,  # type: ignore[arg-type]
                    command_id=plan.command_id,  # type: ignore[arg-type]
                )
                RunsApiRepository.commands.mark_failed(
                    session,
                    command_id=plan.command_id,  # type: ignore[arg-type]
                    failure_source="publish",
                    error_code="BROKER_UNAVAILABLE",
                    error_message=error_text,
                )

            await self._run_db(_record_publish_failure)
            raise ApiError(
                status_code=503,
                code="BROKER_UNAVAILABLE",
                message=(
                    "Failed to publish command to RabbitMQ. Retry the request with the "
                    "same command_id."
                ),
                details={
                    "simulation_id": str(plan.simulation_id),
                    "command_id": str(plan.command_id),
                    "worker_id": plan.worker_id,
                    "reason": error_text,
                },
            ) from exc

        def _mark_queued(session: Session) -> SimulationCommandAcceptedResponse:
            RunsApiRepository.commands.mark_queued_if_pending(
                session,
                command_id=plan.command_id,  # type: ignore[arg-type]
            )
            run = RunsApiRepository.runs.get_by_id(session, plan.simulation_id)  # type: ignore[arg-type]
            cmd = RunsApiRepository.commands.get_by_id(session, plan.command_id)  # type: ignore[arg-type]
            assert run is not None and cmd is not None
            return _build_accepted_response(run, cmd)

        return await self._run_db(_mark_queued)

    # ------------------------------------------------------------------
    # POST /api/farms/{farm_id}/simulations
    # ------------------------------------------------------------------
    async def create_and_start_simulation(
        self,
        farm_id: uuid.UUID,
        req: StartSimulationRequest,
    ) -> SimulationCommandAcceptedResponse:
        def _tx1(session: Session) -> _PublishPlan:
            RunsApiRepository.runs.acquire_assignment_lock(session)
            farm = RunsApiRepository.get_farm_for_update(session, farm_id)
            if farm is None:
                raise ApiError(
                    status_code=404,
                    code="FARM_NOT_FOUND",
                    message=f"Farm {farm_id} does not exist.",
                )

            farm_config = farm_to_config(farm)
            try:
                validate_contract("farm-config", farm_config)
            except ContractValidationError as exc:
                raise ApiError(
                    status_code=422,
                    code="INVALID_FARM_CONFIG",
                    message=str(exc),
                ) from exc

            existing_cmd = RunsApiRepository.commands.get_by_id(
                session,
                req.command_id,
            )
            if existing_cmd is not None:
                return self._handle_existing_create_start_cmd(
                    session,
                    farm_id=farm_id,
                    farm_config=farm_config,
                    req=req,
                    existing_cmd=existing_cmd,
                )

            open_run = RunsApiRepository.runs.get_open_run_for_farm(
                session,
                farm_id,
                for_update=True,
            )
            if open_run is not None:
                raise ApiError(
                    status_code=409,
                    code="OPEN_RUN_EXISTS",
                    message=(
                        "Farm already has a non-STOPPED simulation run. Use "
                        "/api/simulations/{id}/start, /resume or /stop on that run."
                    ),
                    details={
                        "simulation_id": str(open_run.id),
                        "status": open_run.status,
                    },
                )

            worker_id = self._scheduler.assign_worker(session)
            if worker_id is None:
                raise ApiError(
                    status_code=503,
                    code="NO_WORKER_AVAILABLE",
                    message="No online simulation worker is currently available.",
                )

            sim_time = (
                req.simulated_time
                if req.simulated_time is not None
                else datetime.now(timezone.utc)
            )
            simulation_id = uuid.uuid4()
            RunsApiRepository.runs.create_run(
                session,
                simulation_id=simulation_id,
                farm_id=farm_id,
                worker_id=worker_id,
                farm_config=farm_config,
                initial_simulated_time=sim_time,
                status="READY",
            )

            payload = {
                "farm_id": str(farm_id),
                "farm_config": farm_config,
                "simulated_time": format_utc_iso(sim_time),
            }
            command = RunsApiRepository.commands.create_command(
                session,
                command_id=req.command_id,
                simulation_id=simulation_id,
                command_type="SIMULATION_START",
                payload=payload,
                status="pending_publish",
            )
            RunsApiRepository.runs.set_pending_command(
                session,
                simulation_id=simulation_id,
                command_id=req.command_id,
                worker_id=worker_id,
            )
            envelope = _build_command_envelope(command)
            return _PublishPlan(
                needs_publish=True,
                worker_id=worker_id,
                simulation_id=simulation_id,
                command_id=req.command_id,
                envelope=envelope,
            )

        plan = await self._run_db(_tx1)
        return await self._execute_publish_plan(plan)

    def _handle_existing_create_start_cmd(
        self,
        session: Session,
        *,
        farm_id: uuid.UUID,
        farm_config: dict[str, Any],
        req: StartSimulationRequest,
        existing_cmd: SimulationCommand,
    ) -> _PublishPlan:
        payload_matches = (
            existing_cmd.type == "SIMULATION_START"
            and existing_cmd.payload.get("farm_id") == str(farm_id)
            and existing_cmd.payload.get("farm_config") == farm_config
        )
        if req.simulated_time_provided and req.simulated_time is not None:
            payload_matches = payload_matches and (
                existing_cmd.payload.get("simulated_time")
                == format_utc_iso(req.simulated_time)
            )
        if not payload_matches:
            raise ApiError(
                status_code=409,
                code="COMMAND_CONFLICT",
                message="command_id was already used with a different target or payload.",
            )

        run = RunsApiRepository.runs.get_by_id(
            session,
            existing_cmd.simulation_id,
            for_update=True,
        )
        assert run is not None
        # Consumer and Actions API lock the run before touching its command.
        existing_cmd = RunsApiRepository.commands.get_by_id(
            session,
            req.command_id,
            for_update=True,
        )
        assert existing_cmd is not None

        if existing_cmd.status == "failed" and existing_cmd.failure_source == "publish":
            if run.pending_command_id is not None and run.pending_command_id != req.command_id:
                raise ApiError(
                    status_code=409,
                    code="LIFECYCLE_PENDING",
                    message="Another lifecycle command is currently pending confirmation.",
                    details={"pending_command_id": str(run.pending_command_id)},
                )
            if run.status != "READY":
                raise ApiError(
                    status_code=409,
                    code="INVALID_TRANSITION",
                    message=f"Cannot retry SIMULATION_START when run status is {run.status!r}.",
                )
            worker_id = self._scheduler.assign_worker(session)
            if worker_id is None:
                raise ApiError(
                    status_code=503,
                    code="NO_WORKER_AVAILABLE",
                    message="No online simulation worker is currently available.",
                )
            RunsApiRepository.commands.mark_retrying_publish(
                session,
                command_id=req.command_id,
            )
            RunsApiRepository.runs.set_pending_command(
                session,
                simulation_id=run.id,
                command_id=req.command_id,
                worker_id=worker_id,
            )
            envelope = _build_command_envelope(existing_cmd)
            return _PublishPlan(
                needs_publish=True,
                worker_id=worker_id,
                simulation_id=run.id,
                command_id=req.command_id,
                envelope=envelope,
            )

        return _PublishPlan(
            needs_publish=False,
            immediate_response=_build_accepted_response(run, existing_cmd),
        )

    # ------------------------------------------------------------------
    # POST /api/simulations/{simulation_id}/start
    # ------------------------------------------------------------------
    async def start_ready_simulation(
        self,
        simulation_id: uuid.UUID,
        req: StartSimulationRequest,
    ) -> SimulationCommandAcceptedResponse:
        def _tx1(session: Session) -> _PublishPlan:
            RunsApiRepository.runs.acquire_assignment_lock(session)
            run = RunsApiRepository.lock_farm_and_run(session, simulation_id)
            if run is None:
                raise ApiError(
                    status_code=404,
                    code="SIMULATION_NOT_FOUND",
                    message=f"Simulation {simulation_id} does not exist.",
                )
            existing_cmd = RunsApiRepository.commands.get_by_id(
                session,
                req.command_id,
                for_update=True,
            )
            if existing_cmd is not None:
                matches = (
                    existing_cmd.simulation_id == simulation_id
                    and existing_cmd.type == "SIMULATION_START"
                )
                if req.simulated_time_provided and req.simulated_time is not None:
                    matches = matches and (
                        existing_cmd.payload.get("simulated_time")
                        == format_utc_iso(req.simulated_time)
                    )
                if not matches:
                    raise ApiError(
                        status_code=409,
                        code="COMMAND_CONFLICT",
                        message="command_id was already used with a different target or payload.",
                    )

                if existing_cmd.status == "failed" and existing_cmd.failure_source == "publish":
                    if (
                        run.pending_command_id is not None
                        and run.pending_command_id != req.command_id
                    ):
                        raise ApiError(
                            status_code=409,
                            code="LIFECYCLE_PENDING",
                            message="Another lifecycle command is currently pending confirmation.",
                            details={"pending_command_id": str(run.pending_command_id)},
                        )
                    if run.status != "READY":
                        raise ApiError(
                            status_code=409,
                            code="INVALID_TRANSITION",
                            message=f"Cannot START simulation in status {run.status!r}.",
                        )
                    worker_id = self._scheduler.assign_worker(session)
                    if worker_id is None:
                        raise ApiError(
                            status_code=503,
                            code="NO_WORKER_AVAILABLE",
                            message="No online simulation worker is currently available.",
                        )
                    RunsApiRepository.commands.mark_retrying_publish(
                        session,
                        command_id=req.command_id,
                    )
                    RunsApiRepository.runs.set_pending_command(
                        session,
                        simulation_id=run.id,
                        command_id=req.command_id,
                        worker_id=worker_id,
                    )
                    envelope = _build_command_envelope(existing_cmd)
                    return _PublishPlan(
                        needs_publish=True,
                        worker_id=worker_id,
                        simulation_id=run.id,
                        command_id=req.command_id,
                        envelope=envelope,
                    )

                return _PublishPlan(
                    needs_publish=False,
                    immediate_response=_build_accepted_response(run, existing_cmd),
                )

            if run.pending_command_id is not None:
                raise ApiError(
                    status_code=409,
                    code="LIFECYCLE_PENDING",
                    message="Another lifecycle command is currently pending confirmation.",
                    details={"pending_command_id": str(run.pending_command_id)},
                )
            if run.status != "READY":
                raise ApiError(
                    status_code=409,
                    code="INVALID_TRANSITION",
                    message=f"Cannot START simulation in status {run.status!r}; expected 'READY'.",
                )

            worker_id = self._scheduler.assign_worker(session)
            if worker_id is None:
                raise ApiError(
                    status_code=503,
                    code="NO_WORKER_AVAILABLE",
                    message="No online simulation worker is currently available.",
                )

            sim_time = (
                req.simulated_time
                if (req.simulated_time_provided and req.simulated_time is not None)
                else run.initial_simulated_time
            )
            if req.simulated_time_provided and req.simulated_time is not None:
                run.initial_simulated_time = sim_time

            payload = {
                "farm_id": str(run.farm_id),
                "farm_config": run.farm_config,
                "simulated_time": format_utc_iso(sim_time),
            }
            command = RunsApiRepository.commands.create_command(
                session,
                command_id=req.command_id,
                simulation_id=run.id,
                command_type="SIMULATION_START",
                payload=payload,
                status="pending_publish",
            )
            RunsApiRepository.runs.set_pending_command(
                session,
                simulation_id=run.id,
                command_id=req.command_id,
                worker_id=worker_id,
            )
            envelope = _build_command_envelope(command)
            return _PublishPlan(
                needs_publish=True,
                worker_id=worker_id,
                simulation_id=run.id,
                command_id=req.command_id,
                envelope=envelope,
            )

        plan = await self._run_db(_tx1)
        return await self._execute_publish_plan(plan)

    # ------------------------------------------------------------------
    # POST /api/simulations/{simulation_id}/pause | resume | stop
    # ------------------------------------------------------------------
    async def pause_simulation(
        self,
        simulation_id: uuid.UUID,
        req: LifecycleCommandRequest,
    ) -> SimulationCommandAcceptedResponse:
        return await self._transition_simulation(
            simulation_id=simulation_id,
            command_type="SIMULATION_PAUSE",
            allowed_from=("RUNNING",),
            req=req,
        )

    async def resume_simulation(
        self,
        simulation_id: uuid.UUID,
        req: LifecycleCommandRequest,
    ) -> SimulationCommandAcceptedResponse:
        return await self._transition_simulation(
            simulation_id=simulation_id,
            command_type="SIMULATION_RESUME",
            allowed_from=("PAUSED",),
            req=req,
        )

    async def stop_simulation(
        self,
        simulation_id: uuid.UUID,
        req: LifecycleCommandRequest,
    ) -> SimulationCommandAcceptedResponse:
        return await self._transition_simulation(
            simulation_id=simulation_id,
            command_type="SIMULATION_STOP",
            allowed_from=("RUNNING", "PAUSED"),
            req=req,
        )

    async def _transition_simulation(
        self,
        *,
        simulation_id: uuid.UUID,
        command_type: str,
        allowed_from: tuple[str, ...],
        req: LifecycleCommandRequest,
    ) -> SimulationCommandAcceptedResponse:
        def _tx1(session: Session) -> _PublishPlan:
            run = RunsApiRepository.runs.get_by_id(session, simulation_id, for_update=True)
            if run is None:
                raise ApiError(
                    status_code=404,
                    code="SIMULATION_NOT_FOUND",
                    message=f"Simulation {simulation_id} does not exist.",
                )

            existing_cmd = RunsApiRepository.commands.get_by_id(
                session,
                req.command_id,
                for_update=True,
            )
            if existing_cmd is not None:
                if (
                    existing_cmd.simulation_id != simulation_id
                    or existing_cmd.type != command_type
                    or existing_cmd.payload != {}
                ):
                    raise ApiError(
                        status_code=409,
                        code="COMMAND_CONFLICT",
                        message="command_id was already used with a different target or payload.",
                    )

                if existing_cmd.status == "failed" and existing_cmd.failure_source == "publish":
                    return self._retry_existing_transition_cmd(
                        session,
                        run=run,
                        existing_cmd=existing_cmd,
                        command_type=command_type,
                        allowed_from=allowed_from,
                    )

                return _PublishPlan(
                    needs_publish=False,
                    immediate_response=_build_accepted_response(run, existing_cmd),
                )

            # Immediate worker_lost finalization when STOP targets a run whose Worker is offline.
            if command_type == "SIMULATION_STOP" and (
                run.status in ("RUNNING", "PAUSED")
                or (run.status == "READY" and run.pending_command_id is not None)
            ):
                worker_online = bool(
                    run.worker_id
                    and RunsApiRepository.workers.is_worker_online(
                        session,
                        run.worker_id,
                        offline_threshold_seconds=self._offline_threshold_seconds,
                    )
                )
                if not worker_online:
                    return self._finalize_offline_stop_in_tx(
                        session,
                        run=run,
                        command_id=req.command_id,
                    )

            if run.pending_command_id is not None:
                raise ApiError(
                    status_code=409,
                    code="LIFECYCLE_PENDING",
                    message="Another lifecycle command is currently pending confirmation.",
                    details={"pending_command_id": str(run.pending_command_id)},
                )

            if run.status not in allowed_from:
                raise ApiError(
                    status_code=409,
                    code="INVALID_TRANSITION",
                    message=(
                        f"Cannot execute {command_type} when simulation status is {run.status!r}; "
                        f"allowed: {', '.join(allowed_from)}."
                    ),
                )

            if not run.worker_id or not RunsApiRepository.workers.is_worker_online(
                session,
                run.worker_id,
                offline_threshold_seconds=self._offline_threshold_seconds,
            ):
                raise ApiError(
                    status_code=503,
                    code="WORKER_OFFLINE",
                    message=(
                        f"Assigned worker {run.worker_id!r} is offline. Stop the simulation "
                        "to finalize it as worker_lost."
                    ),
                )

            command = RunsApiRepository.commands.create_command(
                session,
                command_id=req.command_id,
                simulation_id=run.id,
                command_type=command_type,
                payload={},
                status="pending_publish",
            )
            RunsApiRepository.runs.set_pending_command(
                session,
                simulation_id=run.id,
                command_id=req.command_id,
            )
            envelope = _build_command_envelope(command)
            return _PublishPlan(
                needs_publish=True,
                worker_id=run.worker_id,
                simulation_id=run.id,
                command_id=req.command_id,
                envelope=envelope,
            )

        plan = await self._run_db(_tx1)
        return await self._execute_publish_plan(plan)

    def _retry_existing_transition_cmd(
        self,
        session: Session,
        *,
        run: SimulationRun,
        existing_cmd: SimulationCommand,
        command_type: str,
        allowed_from: tuple[str, ...],
    ) -> _PublishPlan:
        worker_online = bool(
            run.worker_id
            and RunsApiRepository.workers.is_worker_online(
                session,
                run.worker_id,
                offline_threshold_seconds=self._offline_threshold_seconds,
            )
        )
        if command_type == "SIMULATION_STOP" and not worker_online and run.status != "STOPPED":
            return self._finalize_offline_stop_in_tx(
                session,
                run=run,
                command_id=existing_cmd.command_id,
            )

        if (
            run.pending_command_id is not None
            and run.pending_command_id != existing_cmd.command_id
        ):
            raise ApiError(
                status_code=409,
                code="LIFECYCLE_PENDING",
                message="Another lifecycle command is currently pending confirmation.",
                details={"pending_command_id": str(run.pending_command_id)},
            )
        if run.status not in allowed_from:
            raise ApiError(
                status_code=409,
                code="INVALID_TRANSITION",
                message=f"Cannot retry {command_type} when simulation status is {run.status!r}.",
            )
        if not worker_online or run.worker_id is None:
            raise ApiError(
                status_code=503,
                code="WORKER_OFFLINE",
                message=f"Assigned worker {run.worker_id!r} is offline.",
            )

        RunsApiRepository.commands.mark_retrying_publish(
            session,
            command_id=existing_cmd.command_id,
        )
        RunsApiRepository.runs.set_pending_command(
            session,
            simulation_id=run.id,
            command_id=existing_cmd.command_id,
        )
        envelope = _build_command_envelope(existing_cmd)
        return _PublishPlan(
            needs_publish=True,
            worker_id=run.worker_id,
            simulation_id=run.id,
            command_id=existing_cmd.command_id,
            envelope=envelope,
        )

    def _finalize_offline_stop_in_tx(
        self,
        session: Session,
        *,
        run: SimulationRun,
        command_id: uuid.UUID,
    ) -> _PublishPlan:
        finalized = RunsApiRepository.runs.finalize_worker_lost(
            session,
            simulation_ids=[run.id],
            error_message="Assigned worker was offline when SIMULATION_STOP was requested",
        )
        updated = finalized[0] if finalized else run
        event_id = str(uuid.uuid4())
        realtime_notice = build_realtime_envelope(
            event_id=event_id,
            kind="run_update",
            simulation_id=str(updated.id),
            routing_key="event.SIMULATION_STATUS_CHANGED",
            data={
                "event_id": event_id,
                "type": "SIMULATION_STATUS_CHANGED",
                "simulation_id": str(updated.id),
                "farm_id": str(updated.farm_id),
                "worker_id": updated.worker_id,
                "status": "STOPPED",
                "stop_reason": "worker_lost",
                "pending_command_id": None,
                "stopped_at": format_utc_iso(updated.stopped_at) if updated.stopped_at else None,
            },
        )
        return _PublishPlan(
            needs_publish=False,
            immediate_response=SimulationCommandAcceptedResponse(
                simulation_id=updated.id,
                command_id=command_id,
                farm_id=updated.farm_id,
                worker_id=updated.worker_id,
                status="STOPPED",
                pending_command_id=None,
                command_status=None,
                stop_reason="worker_lost",
            ),
            realtime_notice=realtime_notice,
        )

    # ------------------------------------------------------------------
    # POST /api/simulations/{simulation_id}/reset -> 201 Created
    # ------------------------------------------------------------------
    async def reset_simulation(
        self,
        simulation_id: uuid.UUID,
        req: ResetSimulationRequest,
    ) -> SimulationDetailResponse:
        def _tx(session: Session) -> SimulationDetailResponse:
            old_run = RunsApiRepository.lock_farm_and_run(session, simulation_id)
            if old_run is None:
                raise ApiError(
                    status_code=404,
                    code="SIMULATION_NOT_FOUND",
                    message=f"Simulation {simulation_id} does not exist.",
                )
            if old_run.status != "STOPPED" or old_run.pending_command_id is not None:
                raise ApiError(
                    status_code=409,
                    code="INVALID_TRANSITION",
                    message=(
                        "Only a STOPPED simulation without pending commands can be reset "
                        f"(current status={old_run.status!r})."
                    ),
                )

            existing_open = RunsApiRepository.runs.get_open_run_for_farm(
                session,
                old_run.farm_id,
                for_update=True,
            )
            if existing_open is not None:
                raise ApiError(
                    status_code=409,
                    code="OPEN_RUN_EXISTS",
                    message="Farm already has an open simulation run.",
                    details={
                        "simulation_id": str(existing_open.id),
                        "status": existing_open.status,
                    },
                )

            snapshot = copy.deepcopy(old_run.farm_config)
            sim_time = (
                req.simulated_time
                if req.simulated_time is not None
                else old_run.initial_simulated_time
            )
            new_run = RunsApiRepository.runs.create_run(
                session,
                simulation_id=uuid.uuid4(),
                farm_id=old_run.farm_id,
                worker_id=None,
                farm_config=snapshot,
                initial_simulated_time=sim_time,
                status="READY",
            )
            return _build_detail_response(new_run, latest=None)

        return await self._run_db(_tx)

    # ------------------------------------------------------------------
    # GET /api/simulations/{simulation_id} & GET /api/farms/{farm_id}/simulations
    # ------------------------------------------------------------------
    async def get_simulation(self, simulation_id: uuid.UUID) -> SimulationDetailResponse:
        def _tx(session: Session) -> SimulationDetailResponse:
            run = RunsApiRepository.runs.get_by_id(session, simulation_id)
            if run is None:
                raise ApiError(
                    status_code=404,
                    code="SIMULATION_NOT_FOUND",
                    message=f"Simulation {simulation_id} does not exist.",
                )
            latest = RunsApiRepository.runs.get_latest_sensor_reading(session, simulation_id)
            return _build_detail_response(run, latest)

        return await self._run_db(_tx)

    async def list_farm_simulations(
        self,
        farm_id: uuid.UUID,
        *,
        limit: int = 100,
        offset: int = 0,
    ) -> SimulationListResponse:
        def _tx(session: Session) -> SimulationListResponse:
            if not RunsApiRepository.farm_exists(session, farm_id):
                raise ApiError(
                    status_code=404,
                    code="FARM_NOT_FOUND",
                    message=f"Farm {farm_id} does not exist.",
                )
            runs, total = RunsApiRepository.list_runs_for_farm(
                session,
                farm_id,
                limit=limit,
                offset=offset,
            )
            items = [
                _build_detail_response(
                    run,
                    RunsApiRepository.runs.get_latest_sensor_reading(session, run.id),
                )
                for run in runs
            ]
            return SimulationListResponse(
                items=items,
                total=total,
                limit=limit,
                offset=offset,
            )

        return await self._run_db(_tx)

    # ------------------------------------------------------------------
    # GET /api/workers
    # ------------------------------------------------------------------
    async def list_workers(
        self,
        *,
        limit: int = 100,
        offset: int = 0,
    ) -> WorkerListResponse:
        def _tx(session: Session) -> WorkerListResponse:
            records = RunsApiRepository.workers.list_workers_with_runs(
                session,
                offline_threshold_seconds=self._offline_threshold_seconds,
            )
            total = len(records)
            sliced = records[offset : offset + limit]
            items = [
                WorkerNodeSchema(
                    worker_id=record.worker_id,
                    online=record.online,
                    status="ONLINE" if record.online else "OFFLINE",
                    last_seen_at=(
                        format_utc_iso(record.last_seen_at) if record.last_seen_at else None
                    ),
                    last_heartbeat_at=(
                        format_utc_iso(record.last_heartbeat_at)
                        if record.last_heartbeat_at
                        else None
                    ),
                    run_count=len(record.runs),
                    runs=[
                        WorkerAssignedRunSchema(
                            simulation_id=run.id,
                            farm_id=run.farm_id,
                            farm_name=str(run.farm_config.get("name", "")),
                            status=run.status,  # type: ignore[arg-type]
                            pending_command_id=run.pending_command_id,
                            created_at=format_utc_iso(run.created_at),
                            started_at=format_utc_iso(run.started_at) if run.started_at else None,
                        )
                        for run in record.runs
                    ],
                )
                for record in sliced
            ]
            return WorkerListResponse(
                items=items,
                total=total,
                limit=limit,
                offset=offset,
            )

        return await self._run_db(_tx)
