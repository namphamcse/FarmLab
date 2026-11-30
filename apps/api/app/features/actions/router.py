"""TODO F2: POST /api/simulations/{simulation_id}/actions."""

from fastapi import APIRouter

router = APIRouter(prefix="/api/simulations", tags=["actions"])
