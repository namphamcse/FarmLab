"""TODO F1: POST/GET /api/farms and GET/PATCH /api/farms/{farm_id}."""

from fastapi import APIRouter

router = APIRouter(prefix="/api/farms", tags=["farms"])
