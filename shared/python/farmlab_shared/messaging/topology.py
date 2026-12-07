"""Shared RabbitMQ topology for FarmLab (owner: F3).

Every declaration is idempotent: API, Worker, Consumer and the setup script
may call these helpers on every start. All processes must use this module so
exchange/queue properties stay identical; RabbitMQ rejects a re-declaration
with different properties (PRECONDITION_FAILED).

Topology (shared/contracts/README.md, section "RabbitMQ và realtime"):

- ``farm.commands``: durable direct exchange. One durable queue per Worker,
  ``farm.commands.<worker_id>``, bound with routing key ``<worker_id>``.
  No competing queue for stateful Workers.
- ``farm.events``: durable topic exchange. Durable queue
  ``farm.events.persist`` bound with ``#``. Routing keys: ``telemetry``,
  ``event.<type>`` and ``worker.heartbeat``.
- ``farm.realtime``: fanout exchange. Each API process owns a server-named,
  exclusive, auto-delete queue bound to it.

DLQ is intentionally not declared (Advanced in the MVP contract). Invalid
messages are rejected without requeue and logged by the Consumer.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass, field

import aio_pika
from aio_pika.abc import AbstractChannel, AbstractExchange, AbstractQueue

COMMANDS_EXCHANGE = "farm.commands"
EVENTS_EXCHANGE = "farm.events"
REALTIME_EXCHANGE = "farm.realtime"

COMMAND_QUEUE_PREFIX = "farm.commands."
EVENTS_PERSIST_QUEUE = "farm.events.persist"
EVENTS_PERSIST_BINDING_KEY = "#"

WORKER_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


def validate_worker_id(worker_id: str) -> str:
    """Return ``worker_id`` if it matches the contract pattern, else raise ValueError."""

    if not isinstance(worker_id, str) or not WORKER_ID_PATTERN.fullmatch(worker_id):
        raise ValueError(
            f"Invalid worker_id {worker_id!r}; expected pattern {WORKER_ID_PATTERN.pattern}"
        )
    return worker_id


def get_command_queue_name(worker_id: str) -> str:
    """Generate a dedicated queue name for each Worker."""

    return f"{COMMAND_QUEUE_PREFIX}{validate_worker_id(worker_id)}"


async def declare_commands_exchange(channel: AbstractChannel) -> AbstractExchange:
    """Declare the durable direct command exchange."""

    return await channel.declare_exchange(
        COMMANDS_EXCHANGE,
        aio_pika.ExchangeType.DIRECT,
        durable=True,
        auto_delete=False,
    )


async def declare_worker_queue(channel: AbstractChannel, worker_id: str) -> AbstractQueue:
    """Declare and bind the command queue of a Worker."""

    exchange = await declare_commands_exchange(channel)

    queue = await channel.declare_queue(
        get_command_queue_name(worker_id),
        durable=True,
        exclusive=False,
        auto_delete=False,
    )

    await queue.bind(
        exchange,
        routing_key=worker_id,
    )

    return queue


async def declare_events_exchange(channel: AbstractChannel) -> AbstractExchange:
    """Declare the durable topic exchange for telemetry, events and heartbeat."""

    return await channel.declare_exchange(
        EVENTS_EXCHANGE,
        aio_pika.ExchangeType.TOPIC,
        durable=True,
        auto_delete=False,
    )


async def declare_events_persist_queue(channel: AbstractChannel) -> AbstractQueue:
    """Declare ``farm.events.persist`` (durable, no extra arguments) bound with ``#``."""

    exchange = await declare_events_exchange(channel)

    queue = await channel.declare_queue(
        EVENTS_PERSIST_QUEUE,
        durable=True,
        exclusive=False,
        auto_delete=False,
    )

    await queue.bind(exchange, routing_key=EVENTS_PERSIST_BINDING_KEY)

    return queue


async def declare_realtime_exchange(channel: AbstractChannel) -> AbstractExchange:
    """Declare the fanout exchange used to push persisted updates to API processes.

    Declared durable so the exchange survives a broker restart and the Consumer
    never publishes to a missing exchange; the queues bound to it are transient.
    """

    return await channel.declare_exchange(
        REALTIME_EXCHANGE,
        aio_pika.ExchangeType.FANOUT,
        durable=True,
        auto_delete=False,
    )


async def declare_realtime_listener_queue(channel: AbstractChannel) -> AbstractQueue:
    """Declare a server-named exclusive auto-delete queue bound to ``farm.realtime``.

    Each API process calls this once per (re)connection, so every process
    receives every realtime update for its own WebSocket clients.
    """

    exchange = await declare_realtime_exchange(channel)

    queue = await channel.declare_queue(
        None,
        durable=False,
        exclusive=True,
        auto_delete=True,
    )

    await queue.bind(exchange)

    return queue


@dataclass(slots=True)
class DeclaredTopology:
    """Handles returned by :func:`declare_all`."""

    commands_exchange: AbstractExchange
    events_exchange: AbstractExchange
    realtime_exchange: AbstractExchange
    events_persist_queue: AbstractQueue
    worker_queues: dict[str, AbstractQueue] = field(default_factory=dict)


async def declare_all(
    channel: AbstractChannel,
    worker_ids: Iterable[str] = (),
) -> DeclaredTopology:
    """Declare the complete MVP topology. Safe to call repeatedly.

    ``worker_ids`` is optional: Workers declare their own queue on start, and
    the setup script may pre-create queues for configured Workers. The number
    of Workers is never hard-coded here.
    """

    commands_exchange = await declare_commands_exchange(channel)
    events_exchange = await declare_events_exchange(channel)
    realtime_exchange = await declare_realtime_exchange(channel)
    events_persist_queue = await declare_events_persist_queue(channel)

    worker_queues: dict[str, AbstractQueue] = {}
    for worker_id in dict.fromkeys(worker_ids):
        worker_queues[worker_id] = await declare_worker_queue(channel, worker_id)

    return DeclaredTopology(
        commands_exchange=commands_exchange,
        events_exchange=events_exchange,
        realtime_exchange=realtime_exchange,
        events_persist_queue=events_persist_queue,
        worker_queues=worker_queues,
    )
