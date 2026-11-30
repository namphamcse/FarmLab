"""Application bootstrap only; no business endpoints are implemented."""

from fastapi import FastAPI

from app.features.actions.router import router as actions_router
from app.features.farms.router import router as farms_router
from app.features.runs.router import router as runs_router

app = FastAPI(title="Virtual Farm Lab", version="0.1.0", description="Project scaffold")
app.include_router(farms_router)
app.include_router(actions_router)
app.include_router(runs_router)


@app.get("/health", tags=["health"])
def health() -> dict[str, str]:
    """Process liveness only, not database/broker readiness."""
    return {"status": "ok", "stage": "scaffold"}
