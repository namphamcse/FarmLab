"""API environment settings for DB, RabbitMQ, CORS and runtime configuration.

# TODO(F1-integration): Merge or align with F1's shared API settings if F1 adds
# additional fields to Settings.
"""

from __future__ import annotations

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Configuration loaded from environment variables."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+psycopg://farmlab:farmlab_dev@127.0.0.1:5432/farmlab"
    amqp_url: str = "amqp://farmlab:farmlab_dev@127.0.0.1:5672/"
    cors_origins: str = "http://localhost:3000,http://127.0.0.1:3000"
    worker_offline_threshold_seconds: int = 15

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached API settings."""

    return Settings()
