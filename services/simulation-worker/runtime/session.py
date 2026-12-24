"""Per-simulation session actor serializing ticks and commands (owner: F3)."""

from __future__ import annotations

import asyncio
import copy
import logging
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from random import Random
from typing import Any, Literal, Protocol

from engine.actions import ActionValidationError
from engine.clock import advance
from engine.core import FarmConfig, SimulationState
from farmlab_shared.messaging import format_utc_iso, utc_now_iso
from runtime.engine_adapter import EngineAdapter

logger = logging.getLogger(__name__)

SessionStatus = Literal["READY", "RUNNING", "PAUSED", "STOPPED"]
ACTION_COMMAND_TYPES = ("IRRIGATE", "FERTILIZE", "CHANGE_WEATHER")


class SessionEventSink(Protocol):
    """Transport sink used by a ``SimulationSession`` to publish events & telemetry."""

    async def publish_telemetry(self, payload: dict[str, Any]) -> None: ...

    async def publish_domain_event(self, payload: dict[str, Any]) -> None: ...


@dataclass(slots=True)
class _CommandItem:
    command: dict[str, Any]
    done: asyncio.Future[None]


@dataclass(slots=True)
class _TickItem:
    done: asyncio.Future[None] | None = None


@dataclass(slots=True)
class _ShutdownItem:
    pass


_InboxItem = _CommandItem | _TickItem | _ShutdownItem


class SimulationSession:
    """Isolated actor owning one simulation run's state, RNG, sequence and dedup set.

    All mutations of ``state``, ``status``, ``sequence``, ``rng`` and
    ``processed_command_ids`` execute strictly inside ``_run_loop`` from a
    single ``asyncio.Queue``, guaranteeing zero race conditions between
    periodic ticks and incoming commands.
    """

    def __init__(
        self,
        *,
        simulation_id: str,
        farm_id: str,
        worker_id: str,
        farm_config: FarmConfig,
        initial_simulated_time: datetime,
        engine: EngineAdapter,
        sink: SessionEventSink,
        tick_interval_seconds: float = 2.0,
        auto_tick: bool = True,
        on_stopped: Callable[[str], None] | None = None,
        initial_checkpoint: dict[str, Any] | None = None,
    ) -> None:
        self.simulation_id = simulation_id
        self.farm_id = farm_id
        self.worker_id = worker_id
        self.farm_config: FarmConfig = copy.deepcopy(farm_config)
        self._engine = engine
        self._sink = sink
        self._tick_interval_seconds = tick_interval_seconds
        self._auto_tick = auto_tick
        self._on_stopped = on_stopped

        seed = int(self.farm_config["simulation"]["random_seed"])
        self._rng = Random(seed)
        restore_fn = getattr(self._engine, "state_from_checkpoint", None)
        if initial_checkpoint and callable(restore_fn):
            self._state = restore_fn(self.farm_config, checkpoint=initial_checkpoint)
            logger.info(
                "Restored simulation %s from checkpoint (simulated_time=%s)",
                self.simulation_id,
                initial_checkpoint.get("simulated_time"),
            )
        else:
            self._state = self._engine.initial_state(
                self.farm_config,
                simulated_time=initial_simulated_time,
            )
        self._status: SessionStatus = "READY"
        self._sequence: int = 0
        self._processed_command_ids: set[str] = set()

        self._inbox: asyncio.Queue[_InboxItem] = asyncio.Queue()
        self._tick_queued = False
        self._loop_task: asyncio.Task[None] | None = None
        self._ticker_task: asyncio.Task[None] | None = None
        self._closed = False

    @property
    def status(self) -> SessionStatus:
        return self._status

    @property
    def sequence(self) -> int:
        return self._sequence

    @property
    def state(self) -> SimulationState:
        return self._state

    @property
    def is_active(self) -> bool:
        return self._status in ("RUNNING", "PAUSED") and not self._closed

    def start_actor(self) -> None:
        """Start the session inbox consumer (and background ticker if enabled)."""

        if self._loop_task is None:
            self._loop_task = asyncio.create_task(
                self._run_loop(),
                name=f"sim-session-{self.simulation_id}",
            )
        if self._auto_tick and self._ticker_task is None:
            self._ticker_task = asyncio.create_task(
                self._ticker_loop(),
                name=f"sim-ticker-{self.simulation_id}",
            )

    async def submit_command(self, command: dict[str, Any]) -> None:
        """Enqueue a command and await its serialized processing."""

        if self._closed:
            logger.warning(
                "Ignoring command %s for closed session %s",
                command.get("command_id"),
                self.simulation_id,
            )
            return
        loop = asyncio.get_running_loop()
        done: asyncio.Future[None] = loop.create_future()
        await self._inbox.put(_CommandItem(command=command, done=done))
        await done

    async def trigger_tick(self) -> None:
        """Enqueue a single deterministic tick and await completion (useful for tests)."""

        if self._closed:
            return
        loop = asyncio.get_running_loop()
        done: asyncio.Future[None] = loop.create_future()
        await self._inbox.put(_TickItem(done=done))
        await done

    async def shutdown(self) -> None:
        """Gracefully stop actor tasks without emitting a fake user_stop event."""

        if self._closed:
            return
        self._closed = True
        if self._ticker_task is not None:
            self._ticker_task.cancel()
            try:
                await self._ticker_task
            except asyncio.CancelledError:
                pass
            self._ticker_task = None

        if self._loop_task is not None and not self._loop_task.done():
            await self._inbox.put(_ShutdownItem())
            try:
                await self._loop_task
            except asyncio.CancelledError:
                pass
        self._loop_task = None

    async def _ticker_loop(self) -> None:
        try:
            while not self._closed and self._status != "STOPPED":
                await asyncio.sleep(self._tick_interval_seconds)
                if self._closed or self._status == "STOPPED":
                    break
                if self._status == "RUNNING" and not self._tick_queued:
                    self._tick_queued = True
                    await self._inbox.put(_TickItem())
        except asyncio.CancelledError:
            raise

    async def _run_loop(self) -> None:
        try:
            while True:
                item = await self._inbox.get()
                if isinstance(item, _ShutdownItem):
                    break

                if isinstance(item, _TickItem):
                    self._tick_queued = False
                    try:
                        if self._status == "RUNNING" and not self._closed:
                            await self._execute_tick()
                        if item.done is not None and not item.done.done():
                            item.done.set_result(None)
                    except Exception as exc:
                        if item.done is not None and not item.done.done():
                            item.done.set_exception(exc)
                        else:
                            logger.warning(
                                "Tick failed for simulation %s: %s",
                                self.simulation_id,
                                exc,
                            )
                    continue

                if isinstance(item, _CommandItem):
                    try:
                        should_stop = await self._execute_command(item.command)
                        if not item.done.done():
                            item.done.set_result(None)
                        if should_stop:
                            break
                    except Exception as exc:
                        if not item.done.done():
                            item.done.set_exception(exc)
        finally:
            self._closed = True
            if self._ticker_task is not None and not self._ticker_task.done():
                self._ticker_task.cancel()
            if self._status == "STOPPED" and self._on_stopped is not None:
                self._on_stopped(self.simulation_id)
            # A delivery can arrive while STOP is waiting for its publish confirm.
            # Release its waiter so the transport can acknowledge the stale delivery.
            while not self._inbox.empty():
                queued = self._inbox.get_nowait()
                if isinstance(queued, (_CommandItem, _TickItem)):
                    if queued.done is not None and not queued.done.done():
                        queued.done.set_result(None)

    def _next_sequence(self) -> int:
        self._sequence += 1
        return self._sequence

    async def _execute_tick(self) -> None:
        prev_state = self._state
        prev_seq = self._sequence
        prev_rng_state = self._rng.getstate()

        speed = int(self.farm_config["simulation"]["speed_multiplier"])
        dt_simulated_seconds = advance(self._tick_interval_seconds, speed)

        try:
            next_state = self._engine.step(
                self._state,
                config=self.farm_config,
                rng=self._rng,
                dt_seconds=dt_simulated_seconds,
            )
            await self._publish_telemetry(next_state)
            self._state = next_state
        except Exception:
            self._state = prev_state
            self._sequence = prev_seq
            self._rng.setstate(prev_rng_state)
            raise

    async def _publish_telemetry(self, state: SimulationState) -> None:
        sensors = self._engine.to_sensors(state, config=self.farm_config)
        await self._sink.publish_telemetry({
            "event_id": str(uuid.uuid4()),
            "farm_id": self.farm_id,
            "simulation_id": self.simulation_id,
            "worker_id": self.worker_id,
            "sequence": self._next_sequence(),
            "simulated_time": format_utc_iso(state.simulated_time),
            "sensors": sensors,
        })

    async def _execute_command(self, command: dict[str, Any]) -> bool:
        """Process one command. Returns ``True`` if the session transitioned to STOPPED."""

        command_id = str(command["command_id"])
        cmd_type = str(command["type"])
        payload = command.get("payload") or {}

        if command_id in self._processed_command_ids:
            logger.info(
                "Deduplicated duplicate command %s (%s) on simulation %s",
                command_id,
                cmd_type,
                self.simulation_id,
            )
            return False

        prev_state = self._state
        prev_status = self._status
        prev_seq = self._sequence

        try:
            if cmd_type == "SIMULATION_START":
                if self._status == "READY":
                    self._status = "RUNNING"
                    await self._emit_status_changed(command_id=command_id, status="RUNNING")
                    self._processed_command_ids.add(command_id)
                    if self._auto_tick and not self._tick_queued:
                        self._tick_queued = True
                        await self._inbox.put(_TickItem())
                    return False

                await self._emit_command_failed(
                    command_id=command_id,
                    code="INVALID_STATE",
                    message=f"Simulation is already in state {self._status}.",
                )
                self._processed_command_ids.add(command_id)
                return False

            if cmd_type == "SIMULATION_PAUSE":
                if self._status == "RUNNING":
                    self._status = "PAUSED"
                    await self._emit_status_changed(command_id=command_id, status="PAUSED")
                    self._processed_command_ids.add(command_id)
                    return False

                await self._emit_command_failed(
                    command_id=command_id,
                    code="INVALID_STATE",
                    message=f"Cannot pause simulation while in state {self._status}.",
                )
                self._processed_command_ids.add(command_id)
                return False

            if cmd_type == "SIMULATION_RESUME":
                if self._status == "PAUSED":
                    self._status = "RUNNING"
                    await self._emit_status_changed(command_id=command_id, status="RUNNING")
                    self._processed_command_ids.add(command_id)
                    return False

                await self._emit_command_failed(
                    command_id=command_id,
                    code="INVALID_STATE",
                    message=f"Cannot resume simulation while in state {self._status}.",
                )
                self._processed_command_ids.add(command_id)
                return False

            if cmd_type == "SIMULATION_STOP":
                if self._status in ("RUNNING", "PAUSED"):
                    self._status = "STOPPED"
                    await self._emit_status_changed(command_id=command_id, status="STOPPED")
                    self._processed_command_ids.add(command_id)
                    return True

                await self._emit_command_failed(
                    command_id=command_id,
                    code="INVALID_STATE",
                    message=f"Cannot stop simulation while in state {self._status}.",
                )
                self._processed_command_ids.add(command_id)
                return False

            if cmd_type in ACTION_COMMAND_TYPES:
                if self._status != "RUNNING":
                    await self._emit_action_failed(
                        command_id=command_id,
                        code="SIMULATION_NOT_RUNNING",
                        message=f"Actions require RUNNING status (current: {self._status}).",
                    )
                    self._processed_command_ids.add(command_id)
                    return False

                try:
                    updated_state = self._engine.apply_action(
                        self._state,
                        config=self.farm_config,
                        rng=self._rng,
                        action_type=cmd_type,
                        payload=payload,
                    )
                except ActionValidationError as exc:
                    await self._emit_action_failed(
                        command_id=command_id,
                        code=exc.code,
                        message=exc.message,
                    )
                    self._processed_command_ids.add(command_id)
                    return False

                self._state = updated_state
                await self._emit_action_applied(command_id=command_id)
                self._processed_command_ids.add(command_id)
                try:
                    await self._publish_telemetry(updated_state)
                except Exception:
                    # The action is already confirmed. The next tick can publish its state.
                    logger.exception(
                        "Could not publish immediate telemetry for action %s on simulation %s",
                        command_id,
                        self.simulation_id,
                    )
                return False

            await self._emit_command_failed(
                command_id=command_id,
                code="UNKNOWN_COMMAND_TYPE",
                message=f"Unsupported command type: {cmd_type!r}.",
            )
            self._processed_command_ids.add(command_id)
            return False

        except Exception:
            self._state = prev_state
            self._status = prev_status
            self._sequence = prev_seq
            raise

    async def _emit_status_changed(self, *, command_id: str, status: str) -> None:
        event = {
            "event_id": str(uuid.uuid4()),
            "type": "SIMULATION_STATUS_CHANGED",
            "worker_id": self.worker_id,
            "simulation_id": self.simulation_id,
            "sequence": self._next_sequence(),
            "occurred_at": utc_now_iso(),
            "payload": {
                "command_id": command_id,
                "status": status,
            },
        }
        await self._sink.publish_domain_event(event)

    async def _emit_command_failed(self, *, command_id: str, code: str, message: str) -> None:
        event = {
            "event_id": str(uuid.uuid4()),
            "type": "COMMAND_FAILED",
            "worker_id": self.worker_id,
            "simulation_id": self.simulation_id,
            "sequence": self._next_sequence(),
            "occurred_at": utc_now_iso(),
            "payload": {
                "command_id": command_id,
                "code": code,
                "message": message,
            },
        }
        await self._sink.publish_domain_event(event)

    async def _emit_action_applied(self, *, command_id: str) -> None:
        event = {
            "event_id": str(uuid.uuid4()),
            "type": "ACTION_APPLIED",
            "worker_id": self.worker_id,
            "simulation_id": self.simulation_id,
            "sequence": self._next_sequence(),
            "occurred_at": utc_now_iso(),
            "payload": {
                "command_id": command_id,
            },
        }
        await self._sink.publish_domain_event(event)

    async def _emit_action_failed(self, *, command_id: str, code: str, message: str) -> None:
        event = {
            "event_id": str(uuid.uuid4()),
            "type": "ACTION_FAILED",
            "worker_id": self.worker_id,
            "simulation_id": self.simulation_id,
            "sequence": self._next_sequence(),
            "occurred_at": utc_now_iso(),
            "payload": {
                "command_id": command_id,
                "code": code,
                "message": message,
            },
        }
        await self._sink.publish_domain_event(event)
