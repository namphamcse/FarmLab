"""Multi-session Simulation Manager for a single Worker process (owner: F3)."""

from __future__ import annotations

import logging
import math
import uuid
from datetime import datetime, timedelta
from typing import Any

from config.parameters import DEFAULT_SOIL_PROFILES
from engine.actions import VALID_WEATHER_PRESETS
from engine.core import FarmConfig
from farmlab_shared.messaging import utc_now_iso
from runtime.engine_adapter import EngineAdapter, PhysicsEngineAdapter
from runtime.session import SessionEventSink, SimulationSession

logger = logging.getLogger(__name__)


def _parse_uuid_str(value: Any, field_name: str) -> str:
    if not isinstance(value, str):
        raise ValueError(f"{field_name} must be a UUID string.")
    return str(uuid.UUID(value))


def _parse_utc_timestamp(value: Any, field_name: str) -> datetime:
    if not isinstance(value, str) or not value.endswith("Z"):
        raise ValueError(f"{field_name} must be an ISO 8601 UTC timestamp ending with 'Z'.")
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None or parsed.utcoffset() != timedelta(0):
        raise ValueError(f"{field_name} must be timezone-aware UTC.")
    return parsed


def _validate_farm_config(raw: Any) -> FarmConfig:
    if not isinstance(raw, dict):
        raise ValueError("farm_config must be an object.")
    name = raw.get("name")
    if not isinstance(name, str) or not name.strip():
        raise ValueError("farm_config.name must be a non-blank string.")

    weather = raw.get("weather")
    if not isinstance(weather, str) or weather not in VALID_WEATHER_PRESETS:
        raise ValueError(f"Unsupported weather preset: {weather!r}.")

    area = raw.get("area_m2")
    if (
        not isinstance(area, (int, float))
        or isinstance(area, bool)
        or not math.isfinite(float(area))
        or float(area) <= 0.0
    ):
        raise ValueError("farm_config.area_m2 must be a finite positive number.")

    soil = raw.get("soil")
    if not isinstance(soil, dict):
        raise ValueError("farm_config.soil must be an object.")
    soil_type = soil.get("type")
    if not isinstance(soil_type, str) or soil_type not in DEFAULT_SOIL_PROFILES:
        raise ValueError(f"Unsupported soil.type: {soil_type!r}.")
    moisture = soil.get("initial_moisture_percent")
    if (
        not isinstance(moisture, (int, float))
        or isinstance(moisture, bool)
        or not (0.0 <= float(moisture) <= 100.0)
    ):
        raise ValueError("soil.initial_moisture_percent must be between 0 and 100.")

    sim = raw.get("simulation")
    if not isinstance(sim, dict):
        raise ValueError("farm_config.simulation must be an object.")
    speed = sim.get("speed_multiplier")
    if isinstance(speed, bool) or speed not in (1, 60, 360):
        raise ValueError("simulation.speed_multiplier must be one of 1, 60, 360.")
    seed = sim.get("random_seed")
    if isinstance(seed, bool) or not isinstance(seed, int) or seed < 0:
        raise ValueError("simulation.random_seed must be a non-negative integer.")

    return {
        "name": name,
        "area_m2": float(area),
        "weather": weather,
        "soil": {
            "type": soil_type,
            "initial_moisture_percent": float(moisture),
        },
        "simulation": {
            "speed_multiplier": speed,  # type: ignore[typeddict-item]
            "random_seed": int(seed),
        },
    }


class SimulationManager:
    """Hosts multiple independent ``SimulationSession`` actors in one Worker."""

    def __init__(
        self,
        *,
        worker_id: str,
        sink: SessionEventSink,
        engine: EngineAdapter | None = None,
        tick_interval_seconds: float = 2.0,
        auto_tick: bool = True,
    ) -> None:
        self._worker_id = worker_id
        self._sink = sink
        self._engine: EngineAdapter = engine if engine is not None else PhysicsEngineAdapter()
        self._tick_interval_seconds = tick_interval_seconds
        self._auto_tick = auto_tick
        self._sessions: dict[str, SimulationSession] = {}
        self._stopped_simulation_ids: set[str] = set()

    @property
    def worker_id(self) -> str:
        return self._worker_id

    def get_session(self, simulation_id: str) -> SimulationSession | None:
        return self._sessions.get(simulation_id)

    def active_simulation_ids(self) -> list[str]:
        """Return sorted UUIDs of currently RUNNING or PAUSED sessions."""

        return sorted(
            sim_id for sim_id, session in list(self._sessions.items()) if session.is_active
        )

    def _on_session_stopped(self, simulation_id: str) -> None:
        # Reset creates a new run ID. Keep the old ID after freeing the actor
        # so delayed RabbitMQ deliveries cannot recreate a terminal run.
        self._stopped_simulation_ids.add(simulation_id)
        self._sessions.pop(simulation_id, None)
        logger.info(
            "Session %s stopped and removed from active pool on %s",
            simulation_id,
            self._worker_id,
        )

    async def handle_command(self, command: dict[str, Any]) -> None:
        """Route an incoming command envelope to its session (or spawn on START)."""

        command_id = _parse_uuid_str(command.get("command_id"), "command_id")
        simulation_id = _parse_uuid_str(command.get("simulation_id"), "simulation_id")
        cmd_type = command.get("type")
        if not isinstance(cmd_type, str) or not cmd_type:
            raise ValueError("Command type must be a non-empty string.")
        _parse_utc_timestamp(command.get("created_at"), "created_at")
        payload = command.get("payload")
        if not isinstance(payload, dict):
            raise ValueError("Command payload must be a JSON object.")

        if simulation_id in self._stopped_simulation_ids:
            logger.info(
                "Ignoring command %s for stopped simulation %s", command_id, simulation_id
            )
            return

        normalized_command = {
            "command_id": command_id,
            "simulation_id": simulation_id,
            "type": cmd_type,
            "payload": payload,
            "created_at": command["created_at"],
        }

        existing = self._sessions.get(simulation_id)
        if existing is not None:
            await existing.submit_command(normalized_command)
            return

        if cmd_type != "SIMULATION_START":
            # Per contract, Worker restart does not auto-resume old runs.
            # Log and acknowledge; Consumer's orphan sweeper finalizes worker_lost.
            logger.warning(
                "Worker %s received %s (command_id=%s) for unknown/inactive simulation %s; "
                "ignoring without emitting conflicting sequence.",
                self._worker_id,
                cmd_type,
                command_id,
                simulation_id,
            )
            return

        try:
            farm_id = _parse_uuid_str(payload.get("farm_id"), "payload.farm_id")
            simulated_time = _parse_utc_timestamp(
                payload.get("simulated_time"),
                "payload.simulated_time",
            )
            farm_config = _validate_farm_config(payload.get("farm_config"))
            raw_checkpoint = payload.get("checkpoint")
            checkpoint = raw_checkpoint if isinstance(raw_checkpoint, dict) else None
        except ValueError as exc:
            logger.error(
                "Invalid SIMULATION_START payload for simulation %s: %s",
                simulation_id,
                exc,
            )
            await self._sink.publish_domain_event(
                {
                    "event_id": str(uuid.uuid4()),
                    "type": "COMMAND_FAILED",
                    "worker_id": self._worker_id,
                    "simulation_id": simulation_id,
                    "sequence": 1,
                    "occurred_at": utc_now_iso(),
                    "payload": {
                        "command_id": command_id,
                        "code": "INVALID_START_PAYLOAD",
                        "message": str(exc),
                    },
                }
            )
            return

        session = SimulationSession(
            simulation_id=simulation_id,
            farm_id=farm_id,
            worker_id=self._worker_id,
            farm_config=farm_config,
            initial_simulated_time=simulated_time,
            engine=self._engine,
            sink=self._sink,
            tick_interval_seconds=self._tick_interval_seconds,
            auto_tick=self._auto_tick,
            on_stopped=self._on_session_stopped,
            initial_checkpoint=checkpoint,
        )
        self._sessions[simulation_id] = session
        session.start_actor()
        logger.info(
            "Worker %s initialized session %s (farm_id=%s, speed=%sx, seed=%d)",
            self._worker_id,
            simulation_id,
            farm_id,
            farm_config["simulation"]["speed_multiplier"],
            farm_config["simulation"]["random_seed"],
        )
        await session.submit_command(normalized_command)

    async def shutdown_all(self) -> None:
        """Stop all live session tasks cleanly on Worker process exit."""

        sessions = list(self._sessions.values())
        self._sessions.clear()
        for session in sessions:
            await session.shutdown()
