"""TODO F3: start, pause/resume/stop/reset, history, worker monitor and WebSocket.

POST /api/farms/{farm_id}/simulations
POST /api/simulations/{simulation_id}/pause|resume|stop|reset
GET /api/simulations/{simulation_id}/history
GET /api/workers
WS /ws/simulations/{simulation_id}
"""

from fastapi import APIRouter

router = APIRouter(tags=["simulations"])
