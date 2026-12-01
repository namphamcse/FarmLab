"""TODO F3: start, pause/resume/stop/reset, worker monitor and WebSocket. History belongs to F1.

POST /api/farms/{farm_id}/simulations
POST /api/simulations/{simulation_id}/start|pause|resume|stop|reset
GET /api/simulations/{simulation_id}
GET /api/workers
WS /ws/simulations/{simulation_id}
"""

from fastapi import APIRouter

router = APIRouter(tags=["simulations"])
