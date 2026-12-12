"""Read-only history endpoints."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from pydantic import AwareDatetime
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.features.farms.service import require_farm
from . import repository, service
from .schemas import RunHistory, RunPage, RunSummary

router = APIRouter(prefix="/api", tags=["history"])
DB = Annotated[Session, Depends(get_db)]
Limit = Annotated[int, Query(ge=1, le=1000)]
Offset = Annotated[int, Query(ge=0)]


@router.get("/farms/{farm_id}/simulations")
def list_runs(farm_id: UUID, db: DB, limit: Limit = 100, offset: Offset = 0) -> RunPage:
    require_farm(db, farm_id)
    rows, total = repository.list_runs(db, farm_id, limit, offset)
    return RunPage(
        items=[RunSummary.model_validate(row) for row in rows],
        total=total, limit=limit, offset=offset,
    )


@router.get("/simulations/{simulation_id}/history")
def get_history(
    simulation_id: UUID, db: DB,
    start: Annotated[AwareDatetime | None, Query(alias="from")] = None,
    end: Annotated[AwareDatetime | None, Query(alias="to")] = None,
    limit: Limit = 100, offset: Offset = 0,
    newest_readings_first: bool = False,
) -> RunHistory:
    return service.get_history(
        db, simulation_id, start, end, limit, offset,
        newest_readings_first=newest_readings_first,
    )
