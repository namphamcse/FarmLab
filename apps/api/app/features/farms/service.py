"""Farm persistence and the edit guard shared with lifecycle assignment."""

from uuid import UUID

from fastapi import HTTPException
from sqlalchemy.orm import Session

from farmlab_shared.db.models.runs import SimulationRun
from farmlab_shared.db.repositories import RunRepository

from . import repository
from .models import Farm
from .schemas import FarmConfig, FarmOpenRun, FarmPatch, FarmRead, SimulationConfig, SoilConfig


def read_farm(row: Farm, open_run: SimulationRun | None = None) -> FarmRead:
    return FarmRead(
        id=row.id, name=row.name, area_m2=row.area_m2, weather=row.weather,
        soil=SoilConfig(type=row.soil_type, initial_moisture_percent=row.initial_moisture_percent),
        simulation=SimulationConfig(
            speed_multiplier=row.speed_multiplier, random_seed=int(row.random_seed)
        ),
        created_at=row.created_at, updated_at=row.updated_at,
        open_run=FarmOpenRun(
            status=open_run.status,
            worker_id=open_run.worker_id,
            has_pending_command=open_run.pending_command_id is not None,
        ) if open_run is not None else None,
    )


def _values(config: FarmConfig) -> dict:
    return {
        "name": config.name, "area_m2": config.area_m2, "weather": config.weather,
        "soil_type": config.soil.type,
        "initial_moisture_percent": config.soil.initial_moisture_percent,
        "speed_multiplier": config.simulation.speed_multiplier,
        "random_seed": config.simulation.random_seed,
    }


def require_farm(session: Session, farm_id: UUID, *, lock: bool = False) -> Farm:
    row = repository.get_farm(session, farm_id, lock=lock)
    if row is None:
        raise HTTPException(404, ("FARM_NOT_FOUND", "Farm does not exist"))
    return row


def create_farm(session: Session, config: FarmConfig) -> FarmRead:
    with session.begin():
        row = Farm(**_values(config))
        session.add(row)
        session.flush()
        result = read_farm(row)
    return result


def update_farm(session: Session, farm_id: UUID, patch: FarmPatch) -> FarmRead:
    with session.begin():
        row = require_farm(session, farm_id, lock=True)
        if repository.has_active_run(session, farm_id):
            raise HTTPException(409, ("FARM_ACTIVE", "Farm has an active or pending simulation"))
        current = read_farm(row).model_dump(exclude={"id", "created_at", "updated_at", "open_run"})
        changes = patch.model_dump(exclude_unset=True)
        for key in ("soil", "simulation"):
            if key in changes:
                changes[key] = current[key] | changes[key]
        config = FarmConfig.model_validate(current | changes)
        for key, value in _values(config).items():
            setattr(row, key, value)
        session.flush()
        result = read_farm(row, RunRepository.get_open_run_for_farm(session, farm_id))
    return result


def delete_farm(session: Session, farm_id: UUID) -> None:
    with session.begin():
        require_farm(session, farm_id, lock=True)
        if repository.has_active_run(session, farm_id):
            raise HTTPException(
                409, ("FARM_ACTIVE", "Farm has an active or pending simulation")
            )
        repository.delete_farms_cascade(session, [farm_id])
