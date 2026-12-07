"""JSON Schema validator backed by ``shared/contracts/``."""

from __future__ import annotations

import json
import os
from functools import lru_cache
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator, FormatChecker, ValidationError
from referencing import Registry, Resource

SCHEMA_FILENAMES = {
    "command": "command.schema.json",
    "event": "event.schema.json",
    "farm-config": "farm-config.schema.json",
    "heartbeat": "heartbeat.schema.json",
    "telemetry": "telemetry.schema.json",
    "weather-reading": "weather-reading.schema.json",
}


class ContractValidationError(ValueError):
    """Raised when a message fails JSON Schema contract validation."""


def resolve_contracts_dir() -> Path:
    """Locate ``shared/contracts`` in both local dev and Docker containers."""

    env_dir = os.getenv("CONTRACTS_DIR")
    if env_dir:
        candidate = Path(env_dir)
        if candidate.is_dir():
            return candidate

    local_candidate = Path(__file__).resolve().parents[3] / "contracts"
    if local_candidate.is_dir():
        return local_candidate

    docker_candidate = Path("/shared/contracts")
    if docker_candidate.is_dir():
        return docker_candidate

    raise FileNotFoundError(
        "Could not locate shared/contracts directory; set CONTRACTS_DIR environment variable."
    )


@lru_cache(maxsize=4)
def _load_validators(contracts_dir_str: str) -> dict[str, Draft202012Validator]:
    contracts_dir = Path(contracts_dir_str)
    resources: list[tuple[str, Resource[Any]]] = []
    schemas_by_key: dict[str, dict[str, Any]] = {}

    for key, filename in SCHEMA_FILENAMES.items():
        schema_path = contracts_dir / filename
        schema = json.loads(schema_path.read_text(encoding="utf-8"))
        schemas_by_key[key] = schema
        schema_id = schema.get("$id")
        if schema_id:
            resources.append((schema_id, Resource.from_contents(schema)))

    registry: Registry[Any] = Registry().with_resources(resources)
    format_checker = FormatChecker()

    return {
        key: Draft202012Validator(
            schema,
            registry=registry,
            format_checker=format_checker,
        )
        for key, schema in schemas_by_key.items()
    }


def validate_contract(schema_key: str, payload: dict[str, Any]) -> None:
    """Validate ``payload`` against the named JSON Schema in ``shared/contracts/``.

    Raises :class:`ContractValidationError` on invalid payloads.
    """

    if schema_key not in SCHEMA_FILENAMES:
        raise KeyError(f"Unknown contract schema key: {schema_key!r}")
    contracts_dir = resolve_contracts_dir()
    validator = _load_validators(str(contracts_dir))[schema_key]
    try:
        validator.validate(payload)
    except ValidationError as exc:
        path = ".".join(str(part) for part in exc.absolute_path) or "<root>"
        raise ContractValidationError(f"{schema_key} validation failed at {path}: {exc.message}") from exc
