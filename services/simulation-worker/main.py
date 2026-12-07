"""Distributed Simulation Worker entrypoint (owner: F3).

Connects to RabbitMQ with retry/backoff, declares worker command queue
``farm.commands.<WORKER_ID>``, emits ``WORKER_HEARTBEAT`` every 5s and runs
independent serialized ``SimulationSession`` actors per assigned simulation.
Never connects to PostgreSQL.
"""

from __future__ import annotations

import asyncio
import logging
import signal
from typing import Any

from runtime import (
    HeartbeatPublisher,
    MockEngine,
    SimulationManager,
    WorkerSettings,
    WorkerTransport,
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("simulation-worker")


def _install_signal_handlers(
    loop: asyncio.AbstractEventLoop,
    stop_event: asyncio.Event,
) -> None:
    def _request_stop(*_args: Any) -> None:
        if not stop_event.is_set():
            logger.info("Shutdown signal received; stopping Simulation Worker...")
            loop.call_soon_threadsafe(stop_event.set)

    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, _request_stop)
        except NotImplementedError:
            signal.signal(sig, _request_stop)


async def run_worker(settings: WorkerSettings) -> None:
    stop_event = asyncio.Event()
    loop = asyncio.get_running_loop()
    _install_signal_handlers(loop, stop_event)

    transport = WorkerTransport(
        amqp_url=settings.amqp_url,
        worker_id=settings.worker_id,
    )
    manager = SimulationManager(
        worker_id=settings.worker_id,
        sink=transport,
        engine=MockEngine(),
        tick_interval_seconds=settings.tick_interval_seconds,
        auto_tick=True,
    )
    heartbeat = HeartbeatPublisher(
        worker_id=settings.worker_id,
        sink=transport,
        get_active_simulation_ids=manager.active_simulation_ids,
        interval_seconds=settings.heartbeat_interval_seconds,
    )

    await transport.connect(stop_event=stop_event)
    heartbeat_task = heartbeat.start(stop_event)
    await transport.start_consuming(manager.handle_command)

    logger.info(
        "Simulation Worker %s is ready (tick_interval=%.1fs, heartbeat_interval=%.1fs)",
        settings.worker_id,
        settings.tick_interval_seconds,
        settings.heartbeat_interval_seconds,
    )

    try:
        await stop_event.wait()
    finally:
        stop_event.set()
        await transport.stop_consuming()
        heartbeat_task.cancel()
        try:
            await heartbeat_task
        except asyncio.CancelledError:
            pass
        await manager.shutdown_all()
        await transport.close()
        logger.info("Simulation Worker %s shut down cleanly.", settings.worker_id)


def main() -> None:
    settings = WorkerSettings()
    try:
        asyncio.run(run_worker(settings))
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
