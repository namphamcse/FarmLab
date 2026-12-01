"""TODO F1: GET /api/simulations/{simulation_id}/history; see shared/contracts."""

from fastapi import APIRouter

router = APIRouter(prefix="/api/simulations", tags=["history"])
