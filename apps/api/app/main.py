"""Application bootstrap only; no business endpoints are implemented."""

import os

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.features.actions.router import router as actions_router
from app.features.farms.router import router as farms_router
from app.features.history.router import router as history_router
from app.features.runs.router import router as runs_router

cors_origins = [
    origin.strip()
    for origin in os.getenv(
        "CORS_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000"
    ).split(",")
    if origin.strip()
]

app = FastAPI(title="Virtual Farm Lab", version="0.1.0", description="Project scaffold")
app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(farms_router)
app.include_router(actions_router)
app.include_router(runs_router)
app.include_router(history_router)


@app.get("/health", tags=["health"])
def health() -> dict[str, str]:
    """Process liveness only, not database/broker readiness."""
    return {"status": "ok", "stage": "scaffold"}
