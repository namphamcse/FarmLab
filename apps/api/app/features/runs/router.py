"""F3 Simulation Lifecycle and Worker Monitor HTTP routes.

WebSocket endpoint ``WS /ws/simulations/{simulation_id}`` is mounted on this
router in Step 9. History queries belong to F1 (``features/history``).
"""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Body, Depends, Query, Request, WebSocket, WebSocketDisconnect, status

from app.core.config import get_settings
from app.core.database import get_session_factory
from app.features.runs.realtime import RealtimeHub
from app.features.runs.schema import (
    LifecycleCommandRequest,
    ResetSimulationRequest,
    SimulationCommandAcceptedResponse,
    SimulationDetailResponse,
    SimulationListResponse,
    StartSimulationRequest,
    WorkerListResponse,
)
from app.features.runs.service import SimulationLifecycleService
from farmlab_shared.messaging import CommandPublisher

router = APIRouter(tags=["simulations"])


def get_command_publisher(request: Request) -> CommandPublisher:
    """Resolve the shared ``CommandPublisher`` from ``app.state`` (or create a lazy fallback)."""

    publisher = getattr(request.app.state, "command_publisher", None)
    if publisher is None:
        publisher = CommandPublisher(get_settings().amqp_url)
        request.app.state.command_publisher = publisher
    return publisher


def get_lifecycle_service(
    request: Request,
    publisher: Annotated[CommandPublisher, Depends(get_command_publisher)],
) -> SimulationLifecycleService:
    """Build a ``SimulationLifecycleService`` wired to DB session factory and realtime hub."""

    settings = get_settings()
    realtime_hub = getattr(request.app.state, "realtime_hub", None)
    notify_cb = realtime_hub.broadcast if realtime_hub is not None else None
    return SimulationLifecycleService(
        session_factory=get_session_factory(),
        publisher=publisher,
        offline_threshold_seconds=settings.worker_offline_threshold_seconds,
        local_realtime_notify=notify_cb,
    )


@router.post(
    "/api/farms/{farm_id}/simulations",
    response_model=SimulationCommandAcceptedResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def create_farm_simulation(
    farm_id: uuid.UUID,
    service: Annotated[SimulationLifecycleService, Depends(get_lifecycle_service)],
    body: Annotated[StartSimulationRequest | None, Body()] = None,
) -> SimulationCommandAcceptedResponse:
    """Create a new simulation run for ``farm_id`` and publish ``SIMULATION_START``."""

    return await service.create_and_start_simulation(
        farm_id=farm_id,
        req=body or StartSimulationRequest(),
    )


@router.get(
    "/api/farms/{farm_id}/simulations",
    response_model=SimulationListResponse,
)
async def list_farm_simulations(
    farm_id: uuid.UUID,
    service: Annotated[SimulationLifecycleService, Depends(get_lifecycle_service)],
    limit: Annotated[int, Query(ge=1, le=1000)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> SimulationListResponse:
    """List simulation runs belonging to ``farm_id`` (newest first)."""

    return await service.list_farm_simulations(farm_id=farm_id, limit=limit, offset=offset)


@router.post(
    "/api/simulations/{simulation_id}/start",
    response_model=SimulationCommandAcceptedResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def start_simulation(
    simulation_id: uuid.UUID,
    service: Annotated[SimulationLifecycleService, Depends(get_lifecycle_service)],
    body: Annotated[StartSimulationRequest | None, Body()] = None,
) -> SimulationCommandAcceptedResponse:
    """Start a ``READY`` simulation run (such as one created via ``/reset``)."""

    return await service.start_ready_simulation(
        simulation_id=simulation_id,
        req=body or StartSimulationRequest(),
    )


@router.post(
    "/api/simulations/{simulation_id}/pause",
    response_model=SimulationCommandAcceptedResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def pause_simulation(
    simulation_id: uuid.UUID,
    service: Annotated[SimulationLifecycleService, Depends(get_lifecycle_service)],
    body: Annotated[LifecycleCommandRequest | None, Body()] = None,
) -> SimulationCommandAcceptedResponse:
    """Publish ``SIMULATION_PAUSE`` for a ``RUNNING`` simulation."""

    return await service.pause_simulation(
        simulation_id=simulation_id,
        req=body or LifecycleCommandRequest(),
    )


@router.post(
    "/api/simulations/{simulation_id}/resume",
    response_model=SimulationCommandAcceptedResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def resume_simulation(
    simulation_id: uuid.UUID,
    service: Annotated[SimulationLifecycleService, Depends(get_lifecycle_service)],
    body: Annotated[LifecycleCommandRequest | None, Body()] = None,
) -> SimulationCommandAcceptedResponse:
    """Publish ``SIMULATION_RESUME`` for a ``PAUSED`` simulation."""

    return await service.resume_simulation(
        simulation_id=simulation_id,
        req=body or LifecycleCommandRequest(),
    )


@router.post(
    "/api/simulations/{simulation_id}/stop",
    response_model=SimulationCommandAcceptedResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def stop_simulation(
    simulation_id: uuid.UUID,
    service: Annotated[SimulationLifecycleService, Depends(get_lifecycle_service)],
    body: Annotated[LifecycleCommandRequest | None, Body()] = None,
) -> SimulationCommandAcceptedResponse:
    """Publish ``SIMULATION_STOP`` (or finalize ``worker_lost`` immediately if Worker is offline)."""

    return await service.stop_simulation(
        simulation_id=simulation_id,
        req=body or LifecycleCommandRequest(),
    )


@router.post(
    "/api/simulations/{simulation_id}/reset",
    response_model=SimulationDetailResponse,
    status_code=status.HTTP_201_CREATED,
)
async def reset_simulation(
    simulation_id: uuid.UUID,
    service: Annotated[SimulationLifecycleService, Depends(get_lifecycle_service)],
    body: Annotated[ResetSimulationRequest | None, Body()] = None,
) -> SimulationDetailResponse:
    """Create a fresh ``READY`` simulation run from a ``STOPPED`` run's config snapshot."""

    return await service.reset_simulation(
        simulation_id=simulation_id,
        req=body or ResetSimulationRequest(),
    )


@router.get(
    "/api/simulations/{simulation_id}",
    response_model=SimulationDetailResponse,
)
async def get_simulation(
    simulation_id: uuid.UUID,
    service: Annotated[SimulationLifecycleService, Depends(get_lifecycle_service)],
) -> SimulationDetailResponse:
    """Return current simulation status, pending command, assigned Worker and latest sensors."""

    return await service.get_simulation(simulation_id=simulation_id)


@router.get(
    "/api/workers",
    response_model=WorkerListResponse,
)
async def list_workers(
    service: Annotated[SimulationLifecycleService, Depends(get_lifecycle_service)],
    limit: Annotated[int, Query(ge=1, le=1000)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> WorkerListResponse:
    """Return Worker nodes, online/offline status, active run counts and assigned runs."""

    return await service.list_workers(limit=limit, offset=offset)


@router.websocket("/ws/simulations/{simulation_id}")
async def simulation_realtime_ws(
    websocket: WebSocket,
    simulation_id: uuid.UUID,
) -> None:
    """Stream realtime telemetry and lifecycle events exclusively for ``simulation_id``."""

    hub: RealtimeHub | None = getattr(websocket.app.state, "realtime_hub", None)
    if hub is None:
        hub = RealtimeHub()
        websocket.app.state.realtime_hub = hub

    sim_key = str(simulation_id)
    await hub.subscribe(sim_key, websocket)
    try:
        while True:
            # Keep socket open until client disconnects; ignore client keepalive text.
            await websocket.receive_text()
    except WebSocketDisconnect:
        pass
    except Exception:
        pass
    finally:
        await hub.unsubscribe(sim_key, websocket)
