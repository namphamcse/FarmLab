"""Message envelope and routing-key helpers for FarmLab (owner: F3)."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any, Literal

TELEMETRY_ROUTING_KEY = "telemetry"
HEARTBEAT_ROUTING_KEY = "worker.heartbeat"

RealtimeKind = Literal["telemetry", "event", "heartbeat", "run_update"]


def utc_now_iso() -> str:
    """Return current UTC timestamp formatted as ISO 8601 with trailing ``Z``."""

    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def format_utc_iso(value: datetime) -> str:
    """Format a timezone-aware UTC datetime as ISO 8601 with trailing ``Z``."""

    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    else:
        value = value.astimezone(timezone.utc)
    return value.isoformat().replace("+00:00", "Z")


def event_routing_key(event_type: str) -> str:
    """Return the ``farm.events`` topic routing key for a domain event."""

    return f"event.{event_type}"


def classify_event_routing_key(routing_key: str | None) -> Literal["telemetry", "event", "heartbeat"]:
    """Classify an incoming ``farm.events.persist`` message by routing key.

    ``telemetry.schema.json`` does not include a ``type`` field, so routing key
    is the canonical discriminator on ``farm.events``.
    """

    if routing_key == TELEMETRY_ROUTING_KEY:
        return "telemetry"
    if routing_key == HEARTBEAT_ROUTING_KEY:
        return "heartbeat"
    if routing_key and routing_key.startswith("event."):
        return "event"
    raise ValueError(f"Unsupported farm.events routing key: {routing_key!r}")


def build_realtime_envelope(
    *,
    event_id: str,
    kind: RealtimeKind,
    simulation_id: str | None,
    routing_key: str,
    data: dict[str, Any],
) -> dict[str, Any]:
    """Build the JSON payload published to ``farm.realtime``."""

    return {
        "event_id": event_id,
        "kind": kind,
        "simulation_id": simulation_id,
        "routing_key": routing_key,
        "data": data,
    }


def serialize_json(payload: dict[str, Any]) -> bytes:
    """Encode a JSON payload as UTF-8 bytes."""

    return json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
