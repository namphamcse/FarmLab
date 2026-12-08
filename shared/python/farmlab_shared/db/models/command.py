"""Shared access to the ``simulation_commands`` ORM mapping (migration 003_commands).

When imported inside ``apps/api`` (or ``pytest``), re-exports F2's canonical
``app.features.actions.models.SimulationCommand`` so ``Base.metadata`` contains
only a single mapping for ``simulation_commands``. When imported inside
``services/telemetry-consumer`` (which does not ship ``apps/api``), defines the
equivalent mapping on the shared ``Base``.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
     JSON,
    CheckConstraint,
    DateTime,
    Index,
    Text,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from farmlab_shared.db import Base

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

try:
    from app.features.actions.models import SimulationCommand
except ImportError:

    class SimulationCommand(Base):  # type: ignore[no-redef]
        """ORM mapping for ``simulation_commands`` when running outside ``apps/api``."""

        __tablename__ = "simulation_commands"
        __table_args__ = (
            CheckConstraint(
                "type IN ('SIMULATION_START', 'SIMULATION_PAUSE', 'SIMULATION_RESUME', "
                "'SIMULATION_STOP', 'IRRIGATE', 'FERTILIZE', 'CHANGE_WEATHER')",
                name="simulation_commands_type_check",
            ),
            CheckConstraint(
                "status IN ('pending_publish', 'queued', 'applied', 'failed')",
                name="simulation_commands_status_check",
            ),
            CheckConstraint(
                "failure_source IN ('publish', 'worker', 'worker_lost')",
                name="simulation_commands_failure_source_check",
            ),
            CheckConstraint(
                "(status IN ('pending_publish', 'queued') AND finished_at IS NULL "
                "AND failure_source IS NULL AND error_code IS NULL AND error_message IS NULL) "
                "OR (status = 'applied' AND finished_at IS NOT NULL "
                "AND failure_source IS NULL AND error_code IS NULL AND error_message IS NULL) "
                "OR (status = 'failed' AND finished_at IS NOT NULL "
                "AND failure_source IS NOT NULL AND error_code IS NOT NULL)",
                name="command_outcome_consistent",
            ),
            UniqueConstraint("simulation_id", "command_id", name="command_in_run"),
            Index("simulation_commands_run_history", "simulation_id", "created_at", "command_id"),
        )

        command_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True)
        simulation_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
        type: Mapped[str] = mapped_column(Text, nullable=False)
        payload: Mapped[dict[str, Any]] = mapped_column(
            JSON().with_variant(JSONB(), "postgresql"),
            nullable=False,
        )
        status: Mapped[str] = mapped_column(Text, nullable=False, default="pending_publish")
        created_at: Mapped[datetime] = mapped_column(
            DateTime(timezone=True),
            nullable=False,
            server_default=func.now(),
        )
        finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
        failure_source: Mapped[str | None] = mapped_column(Text, nullable=True)
        error_code: Mapped[str | None] = mapped_column(Text, nullable=True)
        error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
