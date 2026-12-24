"""Telemetry Consumer service entrypoint (Step 8 + Step 4 sweeper, owner: F3)."""

from __future__ import annotations

import asyncio
import logging
import signal
from typing import Any

from consumer import TelemetryConsumerRunner
from farmlab_shared.db import create_db_engine, create_session_factory
from settings import ConsumerSettings
from sweeper import WorkerOfflineSweeper

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("telemetry-consumer")


def _install_signal_handlers(
    loop: asyncio.AbstractEventLoop,
    stop_event: asyncio.Event,
) -> None:
    def _request_stop(*_args: Any) -> None:
        if not stop_event.is_set():
            logger.info("Shutdown signal received; stopping Telemetry Consumer...")
            loop.call_soon_threadsafe(stop_event.set)

    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, _request_stop)
        except NotImplementedError:
            signal.signal(sig, _request_stop)


async def run_consumer(settings: ConsumerSettings) -> None:
    stop_event = asyncio.Event()
    loop = asyncio.get_running_loop()
    _install_signal_handlers(loop, stop_event)

    engine = create_db_engine(settings.database_url)
    session_factory = create_session_factory(engine)
    sweeper = WorkerOfflineSweeper(
        session_factory,
        sweep_interval_seconds=settings.sweep_interval_seconds,
        offline_threshold_seconds=settings.worker_offline_threshold_seconds,
        auto_failover_enabled=settings.auto_failover_enabled,
    )
    runner = TelemetryConsumerRunner(
        settings=settings,
        engine=engine,
        session_factory=session_factory,
        sweeper=sweeper,
    )

    try:
        await runner.start(stop_event)
        if not stop_event.is_set():
            await stop_event.wait()
    finally:
        stop_event.set()
        if sweeper._task is not None and not sweeper._task.done():
            sweeper._task.cancel()
            try:
                await sweeper._task
            except asyncio.CancelledError:
                pass
        await runner.close()
        logger.info("Telemetry Consumer shut down cleanly.")


def main() -> None:
    settings = ConsumerSettings()
    try:
        asyncio.run(run_consumer(settings))
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
