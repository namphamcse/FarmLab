"""Environment configuration for the distributed Simulation Worker (owner: F3)."""

from __future__ import annotations

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from farmlab_shared.messaging import validate_worker_id


class WorkerSettings(BaseSettings):
    """Settings loaded from environment variables for a Simulation Worker node.

    Notice there is intentionally NO ``database_url`` here: Workers never
    connect to PostgreSQL in the MVP architecture.
    """

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    worker_id: str = "worker_01"
    amqp_url: str = "amqp://farmlab:farmlab_dev@127.0.0.1:5672/"
    tick_interval_seconds: float = 2.0
    heartbeat_interval_seconds: float = 5.0

    @field_validator("worker_id")
    @classmethod
    def _check_worker_id(cls, value: str) -> str:
        return validate_worker_id(value)

    @field_validator("tick_interval_seconds", "heartbeat_interval_seconds")
    @classmethod
    def _check_positive_interval(cls, value: float) -> float:
        if not 0.1 <= value <= 3600.0:
            raise ValueError("Interval must be between 0.1 and 3600 seconds.")
        return value
