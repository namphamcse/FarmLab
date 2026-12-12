"""F2: command repository for PostgreSQL (SQLAlchemy) and in-memory testing."""

from __future__ import annotations

import json
import threading
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from typing import Any, Literal, Protocol
from uuid import UUID

from sqlalchemy import func, select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app.core.errors import ApiError
from farmlab_shared.db.repositories import DEFAULT_OFFLINE_THRESHOLD_SECONDS, WorkerRepository
from .models import SimulationCommand

ACTION_TYPES: tuple[str, ...] = ("IRRIGATE", "FERTILIZE", "CHANGE_WEATHER")


class RepositoryError(ApiError):
    """Base domain error raised by ActionRepository."""

    def __init__(self, code: str, message: str, *, details: dict[str, Any] | None = None) -> None:
        super().__init__(status_code=self.http_status, code=code, message=message, details=details)


class SimulationNotFoundError(RepositoryError):
    """Raised when the target simulation_id does not exist."""

    http_status = 404


class SimulationConflictError(RepositoryError):
    """Raised on invalid lifecycle state or command_id payload/simulation mismatch."""

    http_status = 409


class WorkerOfflineError(RepositoryError):
    """Raised when the run's assigned worker has exceeded its heartbeat timeout."""

    http_status = 503


@dataclass(frozen=True, slots=True)
class SimulationRunSnapshot:
    """Minimal read projection of `simulation_runs` needed by F2."""

    id: UUID
    status: str
    worker_id: str | None
    pending_command_id: UUID | None


@dataclass(frozen=True, slots=True)
class CommandRecord:
    """Persisted `simulation_commands` record."""

    command_id: UUID
    simulation_id: UUID
    type: str
    payload: dict[str, Any]
    status: str
    created_at: datetime
    finished_at: datetime | None = None
    failure_source: str | None = None
    error_code: str | None = None
    error_message: str | None = None


@dataclass(frozen=True, slots=True)
class PrepareActionResult:
    """Outcome of preparing/deduplicating an action command before broker publish."""

    decision: Literal["publish", "return_existing"]
    command: CommandRecord
    worker_id: str | None


def _numbers_equal(a: Any, b: Any) -> bool:
    if isinstance(a, bool) or isinstance(b, bool):
        return type(a) is type(b) and a == b
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return float(a) == float(b)
    return False


def payloads_equal(left: Any, right: Any) -> bool:
    """Compare JSON command payloads treating ints/floats numerically equivalent."""
    if _numbers_equal(left, right):
        return True
    if type(left) is not type(right):
        return False
    if isinstance(left, dict):
        if left.keys() != right.keys():
            return False
        return all(payloads_equal(left[k], right[k]) for k in left)
    if isinstance(left, list):
        if len(left) != len(right):
            return False
        return all(payloads_equal(a, b) for a, b in zip(left, right))
    return left == right


def _to_command_record(row: SimulationCommand) -> CommandRecord:
    return CommandRecord(
        command_id=row.command_id,
        simulation_id=row.simulation_id,
        type=row.type,
        payload=dict(row.payload),
        status=row.status,
        created_at=row.created_at,
        finished_at=row.finished_at,
        failure_source=row.failure_source,
        error_code=row.error_code,
        error_message=row.error_message,
    )


class ActionRepository(Protocol):
    """Persistence contract for simulation action commands."""

    def prepare_action(
        self,
        *,
        simulation_id: UUID,
        command_id: UUID,
        action_type: str,
        payload: dict[str, Any],
    ) -> PrepareActionResult:
        """Validate run state, deduplicate by command_id, and persist pending_publish."""

    def mark_queued(self, command_id: UUID) -> CommandRecord:
        """Transition pending_publish -> queued without overwriting terminal Consumer updates."""

    def mark_publish_failed(
        self,
        command_id: UUID,
        *,
        error_code: str,
        error_message: str,
    ) -> CommandRecord:
        """Transition pending_publish -> failed (failure_source='publish') if still pending."""

    def list_actions(
        self,
        *,
        simulation_id: UUID,
        limit: int,
        offset: int,
    ) -> tuple[list[CommandRecord], int]:
        """Return paginated action commands for a simulation ordered by created_at, command_id."""


class SqlAlchemyActionRepository:
    """PostgreSQL-backed ActionRepository using SQLAlchemy 2.0 sessions."""

    def __init__(
        self,
        session_factory: sessionmaker[Session],
        *,
        offline_threshold_seconds: int = DEFAULT_OFFLINE_THRESHOLD_SECONDS,
    ) -> None:
        self._session_factory = session_factory
        self._offline_threshold_seconds = offline_threshold_seconds

    def _lock_run(self, session: Session, simulation_id: UUID) -> SimulationRunSnapshot:
        row = session.execute(
            text(
                "SELECT id, status, worker_id, pending_command_id "
                "FROM simulation_runs WHERE id = :simulation_id FOR UPDATE"
            ),
            {"simulation_id": simulation_id},
        ).mappings().first()
        if row is None:
            raise SimulationNotFoundError(
                "SIMULATION_NOT_FOUND",
                f"Simulation '{simulation_id}' does not exist",
                details={"simulation_id": str(simulation_id)},
            )
        return SimulationRunSnapshot(
            id=row["id"],
            status=row["status"],
            worker_id=row["worker_id"],
            pending_command_id=row["pending_command_id"],
        )

    def _assert_run_accepts_action(self, session: Session, run: SimulationRunSnapshot) -> str:
        if run.status != "RUNNING":
            raise SimulationConflictError(
                "SIMULATION_NOT_RUNNING",
                f"Actions require simulation status RUNNING (current: {run.status})",
                details={"simulation_id": str(run.id), "status": run.status},
            )
        if run.pending_command_id is not None:
            raise SimulationConflictError(
                "LIFECYCLE_COMMAND_PENDING",
                "Cannot queue action while a lifecycle command is pending",
                details={
                    "simulation_id": str(run.id),
                    "pending_command_id": str(run.pending_command_id),
                },
            )
        if not run.worker_id:
            raise SimulationConflictError(
                "WORKER_NOT_ASSIGNED",
                "Simulation does not have an assigned worker",
                details={"simulation_id": str(run.id)},
            )
        if not WorkerRepository.is_worker_online(
            session,
            run.worker_id,
            offline_threshold_seconds=self._offline_threshold_seconds,
        ):
            raise WorkerOfflineError(
                "WORKER_OFFLINE",
                (
                    f"Assigned worker {run.worker_id!r} is offline. Stop the simulation "
                    "to finalize it as worker_lost."
                ),
                details={"simulation_id": str(run.id), "worker_id": run.worker_id},
            )
        return run.worker_id

    def prepare_action(
        self,
        *,
        simulation_id: UUID,
        command_id: UUID,
        action_type: str,
        payload: dict[str, Any],
    ) -> PrepareActionResult:
        with self._session_factory() as session:
            with session.begin():
                run = self._lock_run(session, simulation_id)
                existing = session.get(SimulationCommand, command_id, with_for_update=True)

                if existing is not None:
                    if existing.simulation_id != simulation_id:
                        raise SimulationConflictError(
                            "COMMAND_ID_CONFLICT",
                            "command_id already belongs to another simulation",
                            details={"command_id": str(command_id)},
                        )
                    if existing.type != action_type or not payloads_equal(existing.payload, payload):
                        raise SimulationConflictError(
                            "COMMAND_ID_CONFLICT",
                            "command_id already exists with a different type or payload",
                            details={"command_id": str(command_id)},
                        )

                    if existing.status == "failed" and existing.failure_source == "publish":
                        worker_id = self._assert_run_accepts_action(session, run)
                        existing.status = "pending_publish"
                        existing.finished_at = None
                        existing.failure_source = None
                        existing.error_code = None
                        existing.error_message = None
                        session.flush()
                        return PrepareActionResult(
                            decision="publish",
                            command=_to_command_record(existing),
                            worker_id=worker_id,
                        )

                    if existing.status == "pending_publish":
                        worker_id = self._assert_run_accepts_action(session, run)
                        return PrepareActionResult(
                            decision="publish",
                            command=_to_command_record(existing),
                            worker_id=worker_id,
                        )

                    return PrepareActionResult(
                        decision="return_existing",
                        command=_to_command_record(existing),
                        worker_id=run.worker_id,
                    )

                worker_id = self._assert_run_accepts_action(session, run)
                new_row = SimulationCommand(
                    command_id=command_id,
                    simulation_id=simulation_id,
                    type=action_type,
                    payload=json.loads(json.dumps(payload)),
                    status="pending_publish",
                    created_at=datetime.now(UTC),
                )
                session.add(new_row)
                try:
                    session.flush()
                except IntegrityError as exc:
                    raise SimulationConflictError(
                        "COMMAND_ID_CONFLICT",
                        "command_id conflict detected during persistence",
                        details={"command_id": str(command_id)},
                    ) from exc

                session.refresh(new_row)
                return PrepareActionResult(
                    decision="publish",
                    command=_to_command_record(new_row),
                    worker_id=worker_id,
                )

    def mark_queued(self, command_id: UUID) -> CommandRecord:
        with self._session_factory() as session:
            with session.begin():
                updated = session.execute(
                    update(SimulationCommand)
                    .where(
                        SimulationCommand.command_id == command_id,
                        SimulationCommand.status == "pending_publish",
                    )
                    .values(status="queued")
                    .returning(SimulationCommand)
                ).scalar_one_or_none()
                if updated is not None:
                    return _to_command_record(updated)

                current = session.get(SimulationCommand, command_id)
                if current is None:
                    raise SimulationNotFoundError(
                        "COMMAND_NOT_FOUND",
                        f"Command '{command_id}' not found",
                    )
                return _to_command_record(current)

    def mark_publish_failed(
        self,
        command_id: UUID,
        *,
        error_code: str,
        error_message: str,
    ) -> CommandRecord:
        with self._session_factory() as session:
            with session.begin():
                updated = session.execute(
                    update(SimulationCommand)
                    .where(
                        SimulationCommand.command_id == command_id,
                        SimulationCommand.status == "pending_publish",
                    )
                    .values(
                        status="failed",
                        finished_at=datetime.now(UTC),
                        failure_source="publish",
                        error_code=error_code,
                        error_message=error_message,
                    )
                    .returning(SimulationCommand)
                ).scalar_one_or_none()
                if updated is not None:
                    return _to_command_record(updated)

                current = session.get(SimulationCommand, command_id)
                if current is None:
                    raise SimulationNotFoundError(
                        "COMMAND_NOT_FOUND",
                        f"Command '{command_id}' not found",
                    )
                return _to_command_record(current)

    def list_actions(
        self,
        *,
        simulation_id: UUID,
        limit: int,
        offset: int,
    ) -> tuple[list[CommandRecord], int]:
        with self._session_factory() as session:
            run_exists = session.execute(
                text("SELECT 1 FROM simulation_runs WHERE id = :simulation_id"),
                {"simulation_id": simulation_id},
            ).first()
            if run_exists is None:
                raise SimulationNotFoundError(
                    "SIMULATION_NOT_FOUND",
                    f"Simulation '{simulation_id}' does not exist",
                    details={"simulation_id": str(simulation_id)},
                )

            total = session.execute(
                select(func.count())
                .select_from(SimulationCommand)
                .where(
                    SimulationCommand.simulation_id == simulation_id,
                    SimulationCommand.type.in_(ACTION_TYPES),
                )
            ).scalar_one()

            rows = session.execute(
                select(SimulationCommand)
                .where(
                    SimulationCommand.simulation_id == simulation_id,
                    SimulationCommand.type.in_(ACTION_TYPES),
                )
                .order_by(SimulationCommand.created_at.asc(), SimulationCommand.command_id.asc())
                .limit(limit)
                .offset(offset)
            ).scalars().all()

            return [_to_command_record(row) for row in rows], int(total)


class InMemoryActionRepository:
    """Thread-safe in-memory repository for unit testing without PostgreSQL."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.runs: dict[UUID, SimulationRunSnapshot] = {}
        self.commands: dict[UUID, CommandRecord] = {}
        self.offline_workers: set[str] = set()

    def set_worker_online(self, worker_id: str, online: bool) -> None:
        with self._lock:
            if online:
                self.offline_workers.discard(worker_id)
            else:
                self.offline_workers.add(worker_id)

    def seed_run(self, run: SimulationRunSnapshot) -> None:
        with self._lock:
            self.runs[run.id] = run

    def simulate_consumer_outcome(
        self,
        command_id: UUID,
        *,
        status: Literal["applied", "failed"],
        error_code: str | None = None,
        error_message: str | None = None,
        failure_source: str | None = "worker",
    ) -> CommandRecord:
        """Simulate Worker/Consumer finalizing a command asynchronously."""
        with self._lock:
            current = self.commands[command_id]
            if status == "applied":
                updated = replace(
                    current,
                    status="applied",
                    finished_at=datetime.now(UTC),
                    failure_source=None,
                    error_code=None,
                    error_message=None,
                )
            else:
                updated = replace(
                    current,
                    status="failed",
                    finished_at=datetime.now(UTC),
                    failure_source=failure_source or "worker",
                    error_code=error_code or "ACTION_FAILED",
                    error_message=error_message or "Worker rejected action",
                )
            self.commands[command_id] = updated
            return updated

    def prepare_action(
        self,
        *,
        simulation_id: UUID,
        command_id: UUID,
        action_type: str,
        payload: dict[str, Any],
    ) -> PrepareActionResult:
        with self._lock:
            run = self.runs.get(simulation_id)
            if run is None:
                raise SimulationNotFoundError(
                    "SIMULATION_NOT_FOUND",
                    f"Simulation '{simulation_id}' does not exist",
                    details={"simulation_id": str(simulation_id)},
                )

            existing = self.commands.get(command_id)
            if existing is not None:
                if existing.simulation_id != simulation_id:
                    raise SimulationConflictError(
                        "COMMAND_ID_CONFLICT",
                        "command_id already belongs to another simulation",
                        details={"command_id": str(command_id)},
                    )
                if existing.type != action_type or not payloads_equal(existing.payload, payload):
                    raise SimulationConflictError(
                        "COMMAND_ID_CONFLICT",
                        "command_id already exists with a different type or payload",
                        details={"command_id": str(command_id)},
                    )

                if existing.status == "failed" and existing.failure_source == "publish":
                    worker_id = self._assert_run_accepts_action(run)
                    reset = replace(
                        existing,
                        status="pending_publish",
                        finished_at=None,
                        failure_source=None,
                        error_code=None,
                        error_message=None,
                    )
                    self.commands[command_id] = reset
                    return PrepareActionResult(
                        decision="publish",
                        command=reset,
                        worker_id=worker_id,
                    )

                if existing.status == "pending_publish":
                    worker_id = self._assert_run_accepts_action(run)
                    return PrepareActionResult(
                        decision="publish",
                        command=existing,
                        worker_id=worker_id,
                    )

                return PrepareActionResult(
                    decision="return_existing",
                    command=existing,
                    worker_id=run.worker_id,
                )

            worker_id = self._assert_run_accepts_action(run)
            created = CommandRecord(
                command_id=command_id,
                simulation_id=simulation_id,
                type=action_type,
                payload=json.loads(json.dumps(payload)),
                status="pending_publish",
                created_at=datetime.now(UTC),
            )
            self.commands[command_id] = created
            return PrepareActionResult(
                decision="publish",
                command=created,
                worker_id=worker_id,
            )

    def _assert_run_accepts_action(self, run: SimulationRunSnapshot) -> str:
        if run.status != "RUNNING":
            raise SimulationConflictError(
                "SIMULATION_NOT_RUNNING",
                f"Actions require simulation status RUNNING (current: {run.status})",
                details={"simulation_id": str(run.id), "status": run.status},
            )
        if run.pending_command_id is not None:
            raise SimulationConflictError(
                "LIFECYCLE_COMMAND_PENDING",
                "Cannot queue action while a lifecycle command is pending",
                details={
                    "simulation_id": str(run.id),
                    "pending_command_id": str(run.pending_command_id),
                },
            )
        if not run.worker_id:
            raise SimulationConflictError(
                "WORKER_NOT_ASSIGNED",
                "Simulation does not have an assigned worker",
                details={"simulation_id": str(run.id)},
            )
        if run.worker_id in self.offline_workers:
            raise WorkerOfflineError(
                "WORKER_OFFLINE",
                (
                    f"Assigned worker {run.worker_id!r} is offline. Stop the simulation "
                    "to finalize it as worker_lost."
                ),
                details={"simulation_id": str(run.id), "worker_id": run.worker_id},
            )
        return run.worker_id

    def mark_queued(self, command_id: UUID) -> CommandRecord:
        with self._lock:
            current = self.commands.get(command_id)
            if current is None:
                raise SimulationNotFoundError(
                    "COMMAND_NOT_FOUND",
                    f"Command '{command_id}' not found",
                )
            if current.status == "pending_publish":
                current = replace(current, status="queued")
                self.commands[command_id] = current
            return current

    def mark_publish_failed(
        self,
        command_id: UUID,
        *,
        error_code: str,
        error_message: str,
    ) -> CommandRecord:
        with self._lock:
            current = self.commands.get(command_id)
            if current is None:
                raise SimulationNotFoundError(
                    "COMMAND_NOT_FOUND",
                    f"Command '{command_id}' not found",
                )
            if current.status == "pending_publish":
                current = replace(
                    current,
                    status="failed",
                    finished_at=datetime.now(UTC),
                    failure_source="publish",
                    error_code=error_code,
                    error_message=error_message,
                )
                self.commands[command_id] = current
            return current

    def list_actions(
        self,
        *,
        simulation_id: UUID,
        limit: int,
        offset: int,
    ) -> tuple[list[CommandRecord], int]:
        with self._lock:
            if simulation_id not in self.runs:
                raise SimulationNotFoundError(
                    "SIMULATION_NOT_FOUND",
                    f"Simulation '{simulation_id}' does not exist",
                    details={"simulation_id": str(simulation_id)},
                )
            matching = [
                cmd
                for cmd in self.commands.values()
                if cmd.simulation_id == simulation_id and cmd.type in ACTION_TYPES
            ]
            matching.sort(key=lambda item: (item.created_at, item.command_id))
            total = len(matching)
            return matching[offset : offset + limit], total
