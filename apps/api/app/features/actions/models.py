"""F2: SQLAlchemy model for the `simulation_commands` table (migration 003_commands)."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, Index, JSON, Text, UniqueConstraint, Uuid, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

try:
    from farmlab_shared.db import Base as SharedBase
except ImportError:

    class SharedBase(DeclarativeBase):
        """Fallback DeclarativeBase until F1 delivers farmlab_shared.db."""


class SimulationCommand(SharedBase):
    """ORM mapping matching `003_commands.py` and `mvp_schema.sql`."""

    __tablename__ = "simulation_commands"
    __table_args__ = (
        CheckConstraint(
            "type IN ("
            "'SIMULATION_START', 'SIMULATION_PAUSE', 'SIMULATION_RESUME', 'SIMULATION_STOP', "
            "'IRRIGATE', 'FERTILIZE', 'CHANGE_WEATHER'"
            ")",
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

    command_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True)
    simulation_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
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
