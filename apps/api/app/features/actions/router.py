"""F2: POST and GET /api/simulations/{simulation_id}/actions."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Response

from app.core.config import get_settings
from app.core.database import get_session_factory
from app.core.messaging import SharedCommandPublisher
from .repository import SqlAlchemyActionRepository
from .schemas import ActionCommandListResponse, ActionCommandResponse, ActionCreateRequest
from .service import ActionService


def get_actions_service(request: Request) -> ActionService:
    settings = get_settings()
    repository = SqlAlchemyActionRepository(
        get_session_factory(),
        offline_threshold_seconds=settings.worker_offline_threshold_seconds,
    )
    publisher = SharedCommandPublisher(getattr(request.app.state, "command_publisher", None))
    return ActionService(repository=repository, publisher=publisher)


router = APIRouter(prefix="/api/simulations", tags=["actions"])


@router.post(
    "/{simulation_id}/actions",
    response_model=ActionCommandResponse,
    status_code=202,
    summary="Queue or idempotently inspect a simulation action command",
)
async def create_simulation_action(
    simulation_id: UUID,
    body: ActionCreateRequest,
    response: Response,
    service: Annotated[ActionService, Depends(get_actions_service)],
) -> ActionCommandResponse:
    result = await service.submit_action(simulation_id=simulation_id, request=body)
    response.status_code = result.status_code
    return result.command


@router.get(
    "/{simulation_id}/actions",
    response_model=ActionCommandListResponse,
    status_code=200,
    summary="List action commands for a simulation",
)
async def list_simulation_actions(
    simulation_id: UUID,
    service: Annotated[ActionService, Depends(get_actions_service)],
    limit: Annotated[int, Query(ge=1, le=1000)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> ActionCommandListResponse:
    items, total = await service.list_actions(
        simulation_id=simulation_id,
        limit=limit,
        offset=offset,
    )
    return ActionCommandListResponse(
        items=items,
        total=total,
        limit=limit,
        offset=offset,
    )
