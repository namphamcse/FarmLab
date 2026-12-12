"""RabbitMQ command publisher and in-memory test double for FarmLab API."""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Protocol

from farmlab_shared.messaging import CommandPublisher as SharedPublisher
from farmlab_shared.messaging import PublishError, UnroutableCommandError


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


class SharedCommandPublisher:
    """Adapt the API lifespan's publisher to the actions transport interface."""

    def __init__(self, publisher: SharedPublisher | None) -> None:
        self._publisher = publisher

    async def publish(self, command: Mapping[str, Any], *, worker_id: str) -> None:
        if self._publisher is None:
            raise CommandPublishError("BROKER_UNAVAILABLE", "Command publisher is not running")
        try:
            await self._publisher.publish_command(worker_id=worker_id, command=dict(command))
        except UnroutableCommandError as exc:
            raise CommandPublishError("COMMAND_UNROUTABLE", str(exc)) from exc
        except PublishError as exc:
            raise CommandPublishError("BROKER_UNAVAILABLE", str(exc)) from exc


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
