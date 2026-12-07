"""Minimal SimulationCommand ORM model matching migration 003_commands.

# TODO(F2-integration): Replace or share with F2's canonical SimulationCommand
# model once F2 implements its DB model layer.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from farmlab_shared.db.base import Base

COMMAND_TYPES = (
    "SIMULATION_START",
    "SIMULATION_PAUSE",
    "SIMULATION_RESUME",
    "SIMULATION_STOP",
    "IRRIGATE",
    "FERTILIZE",
    "CHANGE_WEATHER",
)

LIFECYCLE_COMMAND_TYPES = (
    "SIMULATION_START",
    "SIMULATION_PAUSE",
    "SIMULATION_RESUME",
    "SIMULATION_STOP",
)

COMMAND_STATUSES = ("pending_publish", "queued", "applied", "failed")
FAILURE_SOURCES = ("publish", "worker", "worker_lost")


class SimulationCommand(Base):
    """ORM mapping for ``simulation_commands`` (003_commands)."""

    __tablename__ = "simulation_commands"
    __table_args__ = (
        CheckConstraint(
            "type IN ('SIMULATION_START', 'SIMULATION_PAUSE', 'SIMULATION_RESUME', "
            "'SIMULATION_STOP', 'IRRIGATE', 'FERTILIZE', 'CHANGE_WEATHER')",
            name="simulation_commands_type_valid",
        ),
        CheckConstraint("jsonb_typeof(payload) = 'object'", name="simulation_commands_payload_object"),
        CheckConstraint(
            "status IN ('pending_publish', 'queued', 'applied', 'failed')",
            name="simulation_commands_status_valid",
        ),
        CheckConstraint(
            "failure_source IN ('publish', 'worker', 'worker_lost')",
            name="simulation_commands_failure_source_valid",
        ),
        UniqueConstraint("simulation_id", "command_id", name="command_in_run"),
        CheckConstraint(
            "(status IN ('pending_publish', 'queued') AND finished_at IS NULL "
            "AND failure_source IS NULL AND error_code IS NULL AND error_message IS NULL) "
            "OR (status = 'applied' AND finished_at IS NOT NULL "
            "AND failure_source IS NULL AND error_code IS NULL AND error_message IS NULL) "
            "OR (status = 'failed' AND finished_at IS NOT NULL "
            "AND failure_source IS NOT NULL AND error_code IS NOT NULL)",
            name="command_outcome_consistent",
        ),
        Index("simulation_commands_run_history", "simulation_id", "created_at", "command_id"),
    )

    command_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    simulation_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("simulation_runs.id"),
        nullable=False,
    )
    type: Mapped[str] = mapped_column(Text, nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="pending_publish")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    failure_source: Mapped[str | None] = mapped_column(Text, nullable=True)
    error_code: Mapped[str | None] = mapped_column(Text, nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
