"""Virtual Farm Lab HTTP application."""

from __future__ import annotations

import logging
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import get_settings
from app.core.errors import register_error_handlers
from app.features.actions.router import router as actions_router
from app.features.farms.router import router as farms_router
from app.features.history.router import router as history_router
from app.features.lab.router import router as lab_router
from app.features.runs.realtime import RealtimeHub, RealtimeListener
from app.features.runs.router import router as runs_router
from farmlab_shared.messaging import CommandPublisher, PublishError

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(application: FastAPI) -> AsyncIterator[None]:
    """Manage shared CommandPublisher and RealtimeListener without blocking liveness."""

    settings = get_settings()
    amqp_url = os.getenv("AMQP_URL", settings.amqp_url)
    publisher = CommandPublisher(amqp_url)
    realtime_hub = RealtimeHub()
    realtime_listener = RealtimeListener(amqp_url=amqp_url, hub=realtime_hub)

    application.state.command_publisher = publisher
    application.state.realtime_hub = realtime_hub
    application.state.realtime_listener = realtime_listener

    try:
        await publisher.start(max_attempts=1)
    except PublishError as exc:
        logger.warning(
            "RabbitMQ not reachable at API startup (%s); publisher will connect lazily.",
            exc,
        )

    realtime_listener.start()

    try:
        yield
    finally:
        await realtime_listener.stop()
        await publisher.close()


cors_origins = [
    origin.strip()
    for origin in os.getenv(
        "CORS_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000"
    ).split(",")
    if origin.strip()
]

app = FastAPI(
    title="Virtual Farm Lab",
    version="0.1.0",
    lifespan=lifespan,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
register_error_handlers(app)

app.include_router(farms_router)
app.include_router(actions_router)
app.include_router(runs_router)
app.include_router(history_router)
app.include_router(lab_router)


@app.get("/health", tags=["health"])
def health() -> dict[str, str]:
    """Process liveness only, not database/broker readiness."""
    return {"status": "ok"}
