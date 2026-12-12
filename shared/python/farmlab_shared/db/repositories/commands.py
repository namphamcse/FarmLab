"""Repository for simulation commands."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from farmlab_shared.db.models.command import SimulationCommand


class CommandRepository:
    """Data access methods for ``simulation_commands``."""

    @staticmethod
    def get_by_id(
        session: Session,
        command_id: uuid.UUID,
        *,
        for_update: bool = False,
    ) -> SimulationCommand | None:
        stmt = select(SimulationCommand).where(SimulationCommand.command_id == command_id)
        if for_update:
            stmt = stmt.with_for_update().execution_options(populate_existing=True)
        return session.execute(stmt).scalar_one_or_none()

    @staticmethod
    def create_command(
        session: Session,
        *,
        command_id: uuid.UUID,
        simulation_id: uuid.UUID,
        command_type: str,
        payload: dict[str, Any],
        status: str = "pending_publish",
    ) -> SimulationCommand:
        command = SimulationCommand(
            command_id=command_id,
            simulation_id=simulation_id,
            type=command_type,
            payload=payload,
            status=status,
        )
        session.add(command)
        session.flush()
        return command

    @staticmethod
    def mark_queued_if_pending(session: Session, *, command_id: uuid.UUID) -> None:
        """Transition ``pending_publish`` → ``queued`` without overwriting terminal outcomes."""

        session.execute(
            update(SimulationCommand)
            .where(
                SimulationCommand.command_id == command_id,
                SimulationCommand.status == "pending_publish",
            )
            .values(status="queued")
        )

    @staticmethod
    def mark_retrying_publish(session: Session, *, command_id: uuid.UUID) -> None:
        """Reset a publish-failed command back to ``pending_publish`` for retry."""

        session.execute(
            update(SimulationCommand)
            .where(
                SimulationCommand.command_id == command_id,
                SimulationCommand.status == "failed",
                SimulationCommand.failure_source == "publish",
            )
            .values(
                status="pending_publish",
                finished_at=None,
                failure_source=None,
                error_code=None,
                error_message=None,
            )
        )

    @staticmethod
    def mark_applied(session: Session, *, command_id: uuid.UUID) -> None:
        """Mark an in-flight command as ``applied`` (never overwrites terminal states)."""

        session.execute(
            update(SimulationCommand)
            .where(
                SimulationCommand.command_id == command_id,
                SimulationCommand.status.in_(("pending_publish", "queued")),
            )
            .values(
                status="applied",
                finished_at=func.now(),
                failure_source=None,
                error_code=None,
                error_message=None,
            )
        )

    @staticmethod
    def mark_failed(
        session: Session,
        *,
        command_id: uuid.UUID,
        failure_source: str,
        error_code: str,
        error_message: str,
    ) -> None:
        """Mark an in-flight command as ``failed`` (never overwrites terminal states)."""

        session.execute(
            update(SimulationCommand)
            .where(
                SimulationCommand.command_id == command_id,
                SimulationCommand.status.in_(("pending_publish", "queued")),
            )
            .values(
                status="failed",
                finished_at=func.now(),
                failure_source=failure_source,
                error_code=error_code,
                error_message=error_message,
            )
        )
