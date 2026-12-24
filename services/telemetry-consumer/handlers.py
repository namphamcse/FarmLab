"""Message validation, deduplicated PostgreSQL persistence and state updates (Step 8).

Strict contract invariants enforced here:
1. Validate raw payload against ``shared/contracts/`` JSON Schema based on
   ``farm.events`` routing key (``telemetry``, ``event.<type>``, ``worker.heartbeat``).
2. Deduplicate every message persistently via ``worker_events.event_id``
   (``INSERT ... ON CONFLICT (event_id) DO NOTHING``) inside a single DB
   transaction alongside all state mutations.
3. If ``event_id`` is a duplicate replay (from a Consumer restart prior to ACK),
   skip DB mutations and still return the realtime envelope so the caller
   publishes to ``farm.realtime`` before ACKing.
4. Never allow an older ``sequence`` to overwrite newer lifecycle state on
   ``simulation_runs``, never revive a ``STOPPED`` run, and never downgrade a
   terminal ``simulation_commands`` row back to ``queued``.
"""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Protocol

from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session, sessionmaker

from farmlab_shared.contracts import ContractValidationError, validate_contract
from farmlab_shared.db import session_scope
from farmlab_shared.db.models.runs import WorkerNode
from farmlab_shared.db.repositories import (
    CommandRepository,
    EventRepository,
    RunRepository,
    WorkerRepository,
)
from farmlab_shared.messaging import (
    build_realtime_envelope,
    classify_event_routing_key,
    event_routing_key,
)


class PoisonMessageError(ValueError):
    """Permanent schema or domain integrity error; must be rejected without requeue."""


class TransientConsumerError(RuntimeError):
    """Temporary infrastructure error (e.g. PostgreSQL unavailable); must be requeued."""


class HeartbeatTracker(Protocol):
    """Interface implemented by ``WorkerOfflineSweeper`` for orphan tracking."""

    def record_worker_heartbeat(
        self,
        worker_id: str,
        active_simulation_ids: list[uuid.UUID],
        *,
        occurred_at: datetime | None = None,
    ) -> None: ...


@dataclass(frozen=True, slots=True)
class ProcessedEventResult:
    """Result of validating and persisting one ``farm.events.persist`` message."""

    event_id: str
    deduplicated: bool
    realtime_envelope: dict[str, Any]


def _parse_iso_utc(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def decode_and_validate_message(
    *,
    routing_key: str | None,
    raw_body: bytes,
) -> tuple[str, dict[str, Any]]:
    """Decode JSON bytes, classify by routing key and validate against JSON Schema."""

    try:
        kind = classify_event_routing_key(routing_key)
    except ValueError as exc:
        raise PoisonMessageError(str(exc)) from exc

    try:
        text = raw_body.decode("utf-8")
        payload = json.loads(text)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise PoisonMessageError(f"Malformed UTF-8/JSON payload: {exc}") from exc

    if not isinstance(payload, dict):
        raise PoisonMessageError("Message root must be a JSON object.")

    try:
        validate_contract(kind, payload)
    except ContractValidationError as exc:
        raise PoisonMessageError(str(exc)) from exc

    if kind == "event":
        expected_rk = event_routing_key(str(payload["type"]))
        if routing_key != expected_rk:
            raise PoisonMessageError(
                f"Routing key {routing_key!r} does not match event.type {payload['type']!r}"
            )

    return kind, payload


def _persist_heartbeat_in_tx(
    session: Session,
    payload: dict[str, Any],
) -> tuple[bool, bool, str, list[uuid.UUID]]:
    event_id = uuid.UUID(str(payload["event_id"]))
    worker_id = str(payload["worker_id"])
    occurred_at = _parse_iso_utc(str(payload["occurred_at"]))
    active_ids = [
        uuid.UUID(str(sim_id))
        for sim_id in payload["payload"]["active_simulation_ids"]
    ]

    # Ensure worker_nodes row exists prior to inserting worker_events FK.
    WorkerRepository.ensure_worker_exists(session, worker_id)

    inserted = EventRepository.insert_event_idempotent(
        session,
        event_id=event_id,
        worker_id=worker_id,
        simulation_id=None,
        sequence=None,
        event_type="WORKER_HEARTBEAT",
    )
    if not inserted:
        return True, False, worker_id, active_ids

    existing_worker = session.get(WorkerNode, worker_id)
    is_fresh = (
        existing_worker is None
        or existing_worker.last_heartbeat_at is None
        or existing_worker.last_heartbeat_at < occurred_at
    )
    WorkerRepository.upsert_heartbeat(
        session,
        worker_id=worker_id,
        occurred_at=occurred_at,
    )
    return False, is_fresh, worker_id, active_ids


def _persist_telemetry_in_tx(
    session: Session,
    payload: dict[str, Any],
) -> bool:
    event_id = uuid.UUID(str(payload["event_id"]))
    farm_id = uuid.UUID(str(payload["farm_id"]))
    simulation_id = uuid.UUID(str(payload["simulation_id"]))
    worker_id = str(payload["worker_id"])
    sequence = int(payload["sequence"])
    simulated_time = _parse_iso_utc(str(payload["simulated_time"]))

    run = RunRepository.get_by_id(session, simulation_id)
    if run is None:
        raise PoisonMessageError(f"Telemetry references unknown simulation_id {simulation_id}.")
    if run.farm_id != farm_id:
        raise PoisonMessageError(
            f"Telemetry farm_id {farm_id} mismatches simulation run farm_id {run.farm_id}."
        )
    if run.worker_id != worker_id:
        raise PoisonMessageError(
            f"Telemetry worker_id {worker_id!r} mismatches run owner {run.worker_id!r}."
        )

    inserted = EventRepository.insert_event_idempotent(
        session,
        event_id=event_id,
        worker_id=worker_id,
        simulation_id=simulation_id,
        sequence=sequence,
        event_type="TELEMETRY",
    )
    if not inserted:
        return True

    # Late telemetry after STOPPED is still stored in sensor_readings for history,
    # without altering terminal run state.
    EventRepository.insert_sensor_reading(
        session,
        event_id=event_id,
        simulated_time=simulated_time,
        sensors=payload["sensors"],
    )
    return False


def _persist_domain_event_in_tx(
    session: Session,
    payload: dict[str, Any],
) -> bool:
    event_id = uuid.UUID(str(payload["event_id"]))
    event_type = str(payload["type"])
    worker_id = str(payload["worker_id"])
    simulation_id = uuid.UUID(str(payload["simulation_id"]))
    sequence = int(payload["sequence"])
    occurred_at = _parse_iso_utc(str(payload["occurred_at"]))
    inner = payload["payload"]

    run = RunRepository.get_by_id(session, simulation_id, for_update=True)
    if run is None:
        raise PoisonMessageError(
            f"Event {event_type} references unknown simulation_id {simulation_id}."
        )
    if run.worker_id != worker_id:
        raise PoisonMessageError(
            f"Event worker_id {worker_id!r} mismatches run owner {run.worker_id!r}."
        )

    inserted = EventRepository.insert_event_idempotent(
        session,
        event_id=event_id,
        worker_id=worker_id,
        simulation_id=simulation_id,
        sequence=sequence,
        event_type=event_type,
    )
    if not inserted:
        return True

    command_id = uuid.UUID(str(inner["command_id"]))

    if event_type == "SIMULATION_STATUS_CHANGED":
        new_status = str(inner["status"])
        CommandRepository.mark_applied(session, command_id=command_id)
        updated_run = RunRepository.apply_status_changed(
            session,
            simulation_id=simulation_id,
            command_id=command_id,
            new_status=new_status,
            sequence=sequence,
            occurred_at=occurred_at,
        )
        if updated_run is None and run.status != "STOPPED":
            RunRepository.clear_pending_if_matches(
                session,
                simulation_id=simulation_id,
                command_id=command_id,
            )
    elif event_type == "COMMAND_FAILED":
        CommandRepository.mark_failed(
            session,
            command_id=command_id,
            failure_source="worker",
            error_code=str(inner["code"]),
            error_message=str(inner["message"]),
        )
        RunRepository.clear_pending_if_matches(
            session,
            simulation_id=simulation_id,
            command_id=command_id,
        )
    elif event_type == "ACTION_APPLIED":
        CommandRepository.mark_applied(session, command_id=command_id)
    elif event_type == "ACTION_FAILED":
        CommandRepository.mark_failed(
            session,
            command_id=command_id,
            failure_source="worker",
            error_code=str(inner["code"]),
            error_message=str(inner["message"]),
        )
    else:
        raise PoisonMessageError(f"Unsupported domain event type: {event_type!r}")

    return False


def process_message_sync(
    session_factory: sessionmaker[Session],
    *,
    routing_key: str | None,
    raw_body: bytes,
    heartbeat_tracker: HeartbeatTracker | None = None,
) -> ProcessedEventResult:
    """Validate and persist one incoming message in a single synchronous DB transaction."""

    kind, payload = decode_and_validate_message(
        routing_key=routing_key,
        raw_body=raw_body,
    )
    effective_rk = routing_key or ""
    event_id_str = str(payload["event_id"])

    fresh_heartbeat_info: tuple[str, list[uuid.UUID], datetime] | None = None

    try:
        with session_scope(session_factory) as session:
            if kind == "heartbeat":
                deduplicated, is_fresh, worker_id, active_ids = _persist_heartbeat_in_tx(
                    session, payload
                )
                if not deduplicated and is_fresh:
                    fresh_heartbeat_info = (
                        worker_id,
                        active_ids,
                        _parse_iso_utc(str(payload["occurred_at"])),
                    )
                simulation_id_str: str | None = None
            elif kind == "telemetry":
                deduplicated = _persist_telemetry_in_tx(session, payload)
                simulation_id_str = str(payload["simulation_id"])
            else:
                deduplicated = _persist_domain_event_in_tx(session, payload)
                simulation_id_str = str(payload["simulation_id"])
    except PoisonMessageError:
        raise
    except IntegrityError as exc:
        raise PoisonMessageError(f"Database integrity constraint violated: {exc}") from exc
    except OperationalError as exc:
        raise TransientConsumerError(f"Database operational error: {exc}") from exc

    # Update in-memory heartbeat cache only after the DB transaction has committed.
    if fresh_heartbeat_info is not None and heartbeat_tracker is not None:
        hb_worker_id, hb_active_ids, hb_occurred_at = fresh_heartbeat_info
        heartbeat_tracker.record_worker_heartbeat(
            hb_worker_id,
            hb_active_ids,
            occurred_at=hb_occurred_at,
        )

    realtime_envelope = build_realtime_envelope(
        event_id=event_id_str,
        kind=kind,  # type: ignore[arg-type]
        simulation_id=simulation_id_str,
        routing_key=effective_rk,
        data=payload,
    )
    return ProcessedEventResult(
        event_id=event_id_str,
        deduplicated=deduplicated,
        realtime_envelope=realtime_envelope,
    )
