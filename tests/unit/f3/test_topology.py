"""Unit tests for F3 RabbitMQ topology, routing keys and contract validator."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

import pytest

from farmlab_shared.contracts import (
    ContractValidationError,
    resolve_contracts_dir,
    validate_contract,
)
from farmlab_shared.messaging import (
    COMMANDS_EXCHANGE,
    EVENTS_EXCHANGE,
    EVENTS_PERSIST_BINDING_KEY,
    EVENTS_PERSIST_QUEUE,
    HEARTBEAT_ROUTING_KEY,
    REALTIME_EXCHANGE,
    TELEMETRY_ROUTING_KEY,
    classify_event_routing_key,
    declare_all,
    declare_realtime_listener_queue,
    event_routing_key,
    get_command_queue_name,
    validate_worker_id,
)


@dataclass
class _FakeExchange:
    name: str
    exchange_type: Any
    durable: bool
    auto_delete: bool


@dataclass
class _FakeQueue:
    name: str
    durable: bool
    exclusive: bool
    auto_delete: bool
    bindings: list[tuple[str, str | None]] = field(default_factory=list)

    async def bind(self, exchange: _FakeExchange, routing_key: str | None = None) -> None:
        self.bindings.append((exchange.name, routing_key))


class _FakeChannel:
    def __init__(self) -> None:
        self.exchanges: dict[str, _FakeExchange] = {}
        self.queues: list[_FakeQueue] = []

    async def declare_exchange(
        self,
        name: str,
        exchange_type: Any,
        *,
        durable: bool = False,
        auto_delete: bool = False,
    ) -> _FakeExchange:
        ex = _FakeExchange(
            name=name,
            exchange_type=exchange_type,
            durable=durable,
            auto_delete=auto_delete,
        )
        self.exchanges[name] = ex
        return ex

    async def declare_queue(
        self,
        name: str | None = None,
        *,
        durable: bool = False,
        exclusive: bool = False,
        auto_delete: bool = False,
    ) -> _FakeQueue:
        q = _FakeQueue(
            name=name or "amq.gen-ephemeral-1",
            durable=durable,
            exclusive=exclusive,
            auto_delete=auto_delete,
        )
        self.queues.append(q)
        return q


def test_worker_queue_naming_and_validation() -> None:
    assert get_command_queue_name("worker_01") == "farm.commands.worker_01"
    assert validate_worker_id("worker-2_a") == "worker-2_a"

    for invalid in ("", "worker/01", "worker 01", "a" * 65):
        with pytest.raises(ValueError):
            get_command_queue_name(invalid)


def test_routing_key_classification() -> None:
    assert classify_event_routing_key(TELEMETRY_ROUTING_KEY) == "telemetry"
    assert classify_event_routing_key(HEARTBEAT_ROUTING_KEY) == "heartbeat"
    assert classify_event_routing_key(event_routing_key("ACTION_APPLIED")) == "event"

    with pytest.raises(ValueError):
        classify_event_routing_key("unknown.key")
    with pytest.raises(ValueError):
        classify_event_routing_key(None)


@pytest.mark.asyncio
async def test_declare_all_and_realtime_listener_queue() -> None:
    channel = _FakeChannel()
    topo = await declare_all(
        channel,  # type: ignore[arg-type]
        worker_ids=["worker_01", "worker_02", "worker_01"],
    )

    assert set(channel.exchanges.keys()) == {
        COMMANDS_EXCHANGE,
        EVENTS_EXCHANGE,
        REALTIME_EXCHANGE,
    }
    assert channel.exchanges[COMMANDS_EXCHANGE].durable is True
    assert channel.exchanges[EVENTS_EXCHANGE].durable is True
    assert channel.exchanges[REALTIME_EXCHANGE].durable is True

    assert topo.events_persist_queue.name == EVENTS_PERSIST_QUEUE
    assert topo.events_persist_queue.durable is True
    assert (EVENTS_EXCHANGE, EVENTS_PERSIST_BINDING_KEY) in topo.events_persist_queue.bindings

    assert list(topo.worker_queues.keys()) == ["worker_01", "worker_02"]
    assert topo.worker_queues["worker_01"].bindings == [(COMMANDS_EXCHANGE, "worker_01")]
    assert topo.worker_queues["worker_02"].bindings == [(COMMANDS_EXCHANGE, "worker_02")]

    ephemeral = await declare_realtime_listener_queue(channel)  # type: ignore[arg-type]
    assert ephemeral.exclusive is True
    assert ephemeral.auto_delete is True
    assert ephemeral.durable is False
    assert (REALTIME_EXCHANGE, None) in ephemeral.bindings


def test_official_contract_examples_validate() -> None:
    examples_dir = resolve_contracts_dir() / "examples"
    mapping = {
        "command": ["simulation-start.json", "command.json"],
        "telemetry": ["telemetry.json"],
        "event": ["event.json"],
        "heartbeat": ["heartbeat.json"],
        "farm-config": ["farm-config.json"],
        "weather-reading": ["weather-reading.json"],
    }
    for schema_key, filenames in mapping.items():
        for filename in filenames:
            sample = json.loads((examples_dir / filename).read_text(encoding="utf-8"))
            validate_contract(schema_key, sample)

    bad_telemetry = json.loads((examples_dir / "telemetry.json").read_text(encoding="utf-8"))
    bad_telemetry["sensors"]["soil_moisture_percent"] = 150.0
    with pytest.raises(ContractValidationError):
        validate_contract("telemetry", bad_telemetry)
