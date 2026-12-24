"""Environment configuration for the Telemetry Consumer service (owner: F3)."""

from __future__ import annotations

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class ConsumerSettings(BaseSettings):
    """Settings loaded from environment variables for Telemetry Consumer."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+psycopg://farmlab:farmlab_dev@127.0.0.1:5432/farmlab"
    amqp_url: str = "amqp://farmlab:farmlab_dev@127.0.0.1:5672/"
    prefetch_count: int = 20
    sweep_interval_seconds: float = 5.0
    worker_offline_threshold_seconds: int = 15
    auto_failover_enabled: bool = False
    retry_initial_delay_seconds: float = 1.0
    retry_max_delay_seconds: float = 30.0

    @field_validator("prefetch_count")
    @classmethod
    def _check_prefetch(cls, value: int) -> int:
        if not 1 <= value <= 500:
            raise ValueError("prefetch_count must be between 1 and 500.")
        return value
