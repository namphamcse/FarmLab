"""F2: POST and GET /api/simulations/{simulation_id}/actions."""

from __future__ import annotations

import os
from functools import lru_cache
from typing import Annotated, Any
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Query, Request, Response
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from sqlalchemy import create_engine
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session, sessionmaker

from app.core.messaging import RabbitMQCommandPublisher
from .repository import (
    SimulationConflictError,
    SimulationNotFoundError,
    SqlAlchemyActionRepository,
)
from .schemas import ActionCommandListResponse, ActionCommandResponse, ActionCreateRequest
from .service import ActionService, BrokerUnavailableError

DEFAULT_DATABASE_URL = "postgresql+psycopg://farmlab:farmlab_dev@localhost:5432/farmlab"


def _error_response(
    *,
    status_code: int,
    code: str,
    message: str,
    request: Request,
    details: dict[str, Any] | None = None,
) -> JSONResponse:
    request_id = request.headers.get("x-request-id") or str(uuid4())
    return JSONResponse(
        status_code=status_code,
        content={
            "error": {
                "code": code,
                "message": message,
                "details": details or {},
            },
            "request_id": request_id,
        },
    )


class ContractErrorRoute(APIRoute):
    """Route class formatting F2 domain, validation, and broker errors to the API contract."""

    def get_route_handler(self):
        original_route_handler = super().get_route_handler()

        async def custom_route_handler(request: Request) -> Response:
            try:
                return await original_route_handler(request)
            except RequestValidationError as exc:
                return _error_response(
                    status_code=422,
                    code="VALIDATION_ERROR",
                    message="Request validation failed",
                    request=request,
                    details={"errors": jsonable_encoder(exc.errors())},
                )
            except SimulationNotFoundError as exc:
                return _error_response(
                    status_code=404,
                    code=exc.code,
                    message=exc.message,
                    request=request,
                    details=exc.details,
                )
            except SimulationConflictError as exc:
                return _error_response(
                    status_code=409,
                    code=exc.code,
                    message=exc.message,
                    request=request,
                    details=exc.details,
                )
            except BrokerUnavailableError as exc:
                return _error_response(
                    status_code=503,
                    code=exc.code,
                    message=exc.message,
                    request=request,
                    details=exc.details,
                )

        return custom_route_handler


@lru_cache(maxsize=4)
def _get_session_factory(database_url: str) -> sessionmaker[Session]:
    url = make_url(database_url)
    if url.drivername in {"postgres", "postgresql"}:
        url = url.set(drivername="postgresql+psycopg")
    engine = create_engine(url, pool_pre_ping=True)
    return sessionmaker(bind=engine, expire_on_commit=False)


def get_actions_service() -> ActionService:
    """Lazy-construct the default PostgreSQL + RabbitMQ ActionService when an endpoint runs."""
    database_url = os.getenv("DATABASE_URL", DEFAULT_DATABASE_URL)
    amqp_url = os.getenv("AMQP_URL")
    session_factory = _get_session_factory(database_url)
    repository = SqlAlchemyActionRepository(session_factory)
    publisher = RabbitMQCommandPublisher(amqp_url=amqp_url)
    return ActionService(repository=repository, publisher=publisher)


router = APIRouter(
    prefix="/api/simulations",
    tags=["actions"],
    route_class=ContractErrorRoute,
)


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
