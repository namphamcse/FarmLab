"""Farm configuration REST endpoints."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.orm import Session

from app.core.database import get_db
from farmlab_shared.db.repositories import RunRepository
from . import repository, service
from .schemas import FarmConfig, FarmPage, FarmPatch, FarmRead

router = APIRouter(prefix="/api/farms", tags=["farms"])
DB = Annotated[Session, Depends(get_db)]


@router.post("", status_code=201)
def create(config: FarmConfig, db: DB) -> FarmRead:
    return service.create_farm(db, config)


@router.get("")
def list_farms(
    db: DB, limit: Annotated[int, Query(ge=1, le=1000)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> FarmPage:
    rows, total = repository.list_farms(db, limit, offset)
    return FarmPage(
        items=[service.read_farm(farm, run) for farm, run in rows],
        total=total, limit=limit, offset=offset,
    )


@router.get("/{farm_id}")
def get(farm_id: UUID, db: DB) -> FarmRead:
    return service.read_farm(
        service.require_farm(db, farm_id), RunRepository.get_open_run_for_farm(db, farm_id),
    )


@router.patch("/{farm_id}")
def update(farm_id: UUID, patch: FarmPatch, db: DB) -> FarmRead:
    return service.update_farm(db, farm_id, patch)


@router.delete("/{farm_id}", status_code=204)
def delete(farm_id: UUID, db: DB) -> Response:
    service.delete_farm(db, farm_id)
    return Response(status_code=204)
