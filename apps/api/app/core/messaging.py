"""RabbitMQ command publisher and in-memory test double for FarmLab API."""

from __future__ import annotations

import json
import os
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Protocol

import aio_pika
from aio_pika.exceptions import AMQPException

try:
    from farmlab_shared.messaging.topology import (
        COMMANDS_EXCHANGE,
        declare_commands_exchange,
    )
except ImportError:
    COMMANDS_EXCHANGE = "farm.commands"

    async def declare_commands_exchange(channel: aio_pika.abc.AbstractChannel):
        return await channel.declare_exchange(
            COMMANDS_EXCHANGE,
            aio_pika.ExchangeType.DIRECT,
            durable=True,
            auto_delete=False,
        )


DEFAULT_AMQP_URL = "amqp://farmlab:farmlab_dev@localhost:5672/"


class CommandPublishError(Exception):
    """Raised when publishing a command to RabbitMQ fails or is unroutable."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class CommandPublisher(Protocol):
    """Transport interface for delivering validated commands to an owning Worker."""

    async def publish(self, command: Mapping[str, Any], *, worker_id: str) -> None:
        """Publish a persistent command message routed by worker_id."""


@dataclass(frozen=True, slots=True)
class PublishedCommand:
    """Recorded message captured by InMemoryCommandPublisher."""

    worker_id: str
    command: dict[str, Any]


class RabbitMQCommandPublisher:
    """Publish persistent commands to `farm.commands` with confirms and mandatory routing."""

    def __init__(self, amqp_url: str | None = None, *, timeout_seconds: float = 5.0) -> None:
        self.amqp_url = amqp_url or os.getenv("AMQP_URL", DEFAULT_AMQP_URL)
        self.timeout_seconds = timeout_seconds

    async def publish(self, command: Mapping[str, Any], *, worker_id: str) -> None:
        if not worker_id or not isinstance(worker_id, str):
            raise CommandPublishError("WORKER_NOT_ASSIGNED", "Simulation has no assigned worker_id")

        payload_bytes = json.dumps(dict(command), separators=(",", ":")).encode("utf-8")
        message = aio_pika.Message(
            body=payload_bytes,
            content_type="application/json",
            delivery_mode=aio_pika.DeliveryMode.PERSISTENT,
            message_id=str(command["command_id"]),
        )

        try:
            connection = await aio_pika.connect_robust(
                self.amqp_url,
                timeout=self.timeout_seconds,
            )
        except (AMQPException, OSError, TimeoutError) as exc:
            raise CommandPublishError(
                "BROKER_UNAVAILABLE",
                f"Failed to connect to RabbitMQ broker: {exc}",
            ) from exc

        async with connection:
            try:
                channel = await connection.channel(
                    publisher_confirms=True,
                    on_return_raises=True,
                )
                exchange = await declare_commands_exchange(channel)
                await exchange.publish(
                    message,
                    routing_key=worker_id,
                    mandatory=True,
                    timeout=self.timeout_seconds,
                )
            except aio_pika.exceptions.DeliveryError as exc:
                raise CommandPublishError(
                    "COMMAND_UNROUTABLE",
                    f"Command could not be routed to worker '{worker_id}': {exc}",
                ) from exc
            except (AMQPException, OSError, TimeoutError) as exc:
                raise CommandPublishError(
                    "BROKER_PUBLISH_FAILED",
                    f"Failed to publish command to RabbitMQ: {exc}",
                ) from exc


class InMemoryCommandPublisher:
    """In-memory command publisher for unit tests and offline verification."""

    def __init__(self, *, routable_workers: set[str] | None = None) -> None:
        self.published: list[PublishedCommand] = []
        self.routable_workers = routable_workers
        self.next_error: CommandPublishError | None = None

    async def publish(self, command: Mapping[str, Any], *, worker_id: str) -> None:
        if self.next_error is not None:
            err = self.next_error
            self.next_error = None
            raise err
        if self.routable_workers is not None and worker_id not in self.routable_workers:
            raise CommandPublishError(
                "COMMAND_UNROUTABLE",
                f"No bound queue for worker '{worker_id}'",
            )
        self.published.append(
            PublishedCommand(
                worker_id=worker_id,
                command=json.loads(json.dumps(dict(command))),
            )
        )
