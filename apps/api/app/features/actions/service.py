"""F2: action command service orchestrating DB persistence and RabbitMQ publishing."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from app.core.messaging import CommandPublishError, CommandPublisher
from .repository import (
    ActionRepository,
    CommandRecord,
)
from .schemas import ActionCommandResponse, ActionCreateRequest, build_command_envelope


class BrokerUnavailableError(Exception):
    """Raised when publishing a persisted command fails (maps to HTTP 503)."""

    def __init__(self, code: str, message: str, *, details: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = details or {}


@dataclass(frozen=True, slots=True)
class SubmitActionResult:
    """Service result indicating HTTP status code (202 or 200) and command state."""

    command: ActionCommandResponse
    status_code: int


def _to_response(record: CommandRecord) -> ActionCommandResponse:
    return ActionCommandResponse(
        command_id=record.command_id,
        simulation_id=record.simulation_id,
        type=record.type,  # type: ignore[arg-type]
        payload=record.payload,
        status=record.status,  # type: ignore[arg-type]
        created_at=record.created_at,
        finished_at=record.finished_at,
        failure_source=record.failure_source,  # type: ignore[arg-type]
        error_code=record.error_code,
        error_message=record.error_message,
    )


class ActionService:
    """Coordinates persistence-before-publish and idempotency for F2 actions."""

    def __init__(
        self,
        repository: ActionRepository,
        publisher: CommandPublisher,
    ) -> None:
        self._repository = repository
        self._publisher = publisher

    async def submit_action(
        self,
        *,
        simulation_id: UUID,
        request: ActionCreateRequest,
    ) -> SubmitActionResult:
        payload_dict = request.payload.model_dump()
        prepared = await asyncio.to_thread(
            self._repository.prepare_action,
            simulation_id=simulation_id,
            command_id=request.command_id,
            action_type=request.type,
            payload=payload_dict,
        )

        if prepared.decision == "return_existing":
            http_status = 202 if prepared.command.status in {"pending_publish", "queued"} else 200
            return SubmitActionResult(
                command=_to_response(prepared.command),
                status_code=http_status,
            )

        assert prepared.worker_id is not None
        envelope = build_command_envelope(
            command_id=prepared.command.command_id,
            simulation_id=prepared.command.simulation_id,
            action_type=prepared.command.type,  # type: ignore[arg-type]
            payload=prepared.command.payload,
            created_at=prepared.command.created_at,
        )

        try:
            await self._publisher.publish(envelope, worker_id=prepared.worker_id)
        except CommandPublishError as exc:
            failed_record = await asyncio.to_thread(
                self._repository.mark_publish_failed,
                prepared.command.command_id,
                error_code=exc.code,
                error_message=exc.message,
            )
            # If the Worker/Consumer already recorded a terminal result before publish confirm failed,
            # preserve that result instead of masking it as a 503.
            if failed_record.status != "failed" or failed_record.failure_source != "publish":
                return SubmitActionResult(
                    command=_to_response(failed_record),
                    status_code=200,
                )
            raise BrokerUnavailableError(
                exc.code,
                exc.message,
                details={
                    "command_id": str(failed_record.command_id),
                    "simulation_id": str(failed_record.simulation_id),
                    "worker_id": prepared.worker_id,
                    "status": failed_record.status,
                    "failure_source": failed_record.failure_source,
                },
            ) from exc

        queued_record = await asyncio.to_thread(
            self._repository.mark_queued,
            prepared.command.command_id,
        )
        http_status = 202 if queued_record.status in {"pending_publish", "queued"} else 200
        return SubmitActionResult(
            command=_to_response(queued_record),
            status_code=http_status,
        )

    async def list_actions(
        self,
        *,
        simulation_id: UUID,
        limit: int = 100,
        offset: int = 0,
    ) -> tuple[list[ActionCommandResponse], int]:
        records, total = await asyncio.to_thread(
            self._repository.list_actions,
            simulation_id=simulation_id,
            limit=limit,
            offset=offset,
        )
        return [_to_response(record) for record in records], total
