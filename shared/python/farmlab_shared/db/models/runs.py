"""F3 ORM models matching migrations 002_runs_workers_readings and 003_commands."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from farmlab_shared.db.base import Base

RUN_STATUSES = ("READY", "RUNNING", "PAUSED", "STOPPED")
STOP_REASONS = ("user_stop", "worker_lost")
EVENT_TYPES = (
    "TELEMETRY",
    "ACTION_APPLIED",
    "ACTION_FAILED",
    "SIMULATION_STATUS_CHANGED",
    "COMMAND_FAILED",
    "WORKER_HEARTBEAT",
)


class WorkerNode(Base):
    """ORM mapping for ``worker_nodes`` (002_runs_workers_readings)."""

    __tablename__ = "worker_nodes"
    __table_args__ = (
        CheckConstraint("id ~ '^[A-Za-z0-9_-]{1,64}$'", name="worker_nodes_id_format"),
    )

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_heartbeat_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class SimulationRun(Base):
    """ORM mapping for ``simulation_runs`` (002_runs_workers_readings + 003_commands)."""

    __tablename__ = "simulation_runs"
    __table_args__ = (
        CheckConstraint(
            "status IN ('READY', 'RUNNING', 'PAUSED', 'STOPPED')",
            name="simulation_runs_status_valid",
        ),
        CheckConstraint("jsonb_typeof(farm_config) = 'object'", name="simulation_runs_config_object"),
        CheckConstraint("last_lifecycle_sequence > 0", name="simulation_runs_seq_positive"),
        CheckConstraint(
            "stop_reason IN ('user_stop', 'worker_lost')",
            name="simulation_runs_stop_reason_valid",
        ),
        CheckConstraint(
            "(status NOT IN ('RUNNING', 'PAUSED') AND pending_command_id IS NULL) "
            "OR worker_id IS NOT NULL",
            name="run_has_owner_when_active",
        ),
        CheckConstraint(
            "(status = 'STOPPED' AND stopped_at IS NOT NULL AND stop_reason IS NOT NULL "
            "AND pending_command_id IS NULL) "
            "OR (status <> 'STOPPED' AND stopped_at IS NULL AND stop_reason IS NULL)",
            name="run_stop_fields_consistent",
        ),
        UniqueConstraint("id", "worker_id", name="run_event_owner_key"),
        ForeignKeyConstraint(
            ["id", "pending_command_id"],
            ["simulation_commands.simulation_id", "simulation_commands.command_id"],
            name="pending_command_in_same_run",
            use_alter=True,
        ),
        Index(
            "one_open_run_per_farm",
            "farm_id",
            unique=True,
            postgresql_where=text("status <> 'STOPPED'"),
        ),
        Index("simulation_runs_farm_history", "farm_id", "created_at", "id"),
        Index(
            "simulation_runs_worker_open",
            "worker_id",
            postgresql_where=text("status <> 'STOPPED' AND worker_id IS NOT NULL"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    farm_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("farms.id"),
        nullable=False,
    )
    worker_id: Mapped[str | None] = mapped_column(
        Text,
        ForeignKey("worker_nodes.id"),
        nullable=True,
    )
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="READY")
    farm_config: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    initial_simulated_time: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    pending_command_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    last_lifecycle_sequence: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    stopped_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    stop_reason: Mapped[str | None] = mapped_column(Text, nullable=True)


class WorkerEvent(Base):
    """ORM mapping for ``worker_events`` (002_runs_workers_readings)."""

    __tablename__ = "worker_events"
    __table_args__ = (
        CheckConstraint("sequence > 0", name="worker_events_seq_positive"),
        CheckConstraint(
            "type IN ('TELEMETRY', 'ACTION_APPLIED', 'ACTION_FAILED', "
            "'SIMULATION_STATUS_CHANGED', 'COMMAND_FAILED', 'WORKER_HEARTBEAT')",
            name="worker_events_type_valid",
        ),
        CheckConstraint(
            "(type = 'WORKER_HEARTBEAT' AND simulation_id IS NULL AND sequence IS NULL) "
            "OR (type <> 'WORKER_HEARTBEAT' AND simulation_id IS NOT NULL AND sequence IS NOT NULL)",
            name="worker_event_scope",
        ),
        ForeignKeyConstraint(
            ["simulation_id", "worker_id"],
            ["simulation_runs.id", "simulation_runs.worker_id"],
            name="worker_event_run_owner",
        ),
        UniqueConstraint("simulation_id", "sequence", name="worker_event_run_sequence"),
    )

    event_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    worker_id: Mapped[str] = mapped_column(
        Text,
        ForeignKey("worker_nodes.id"),
        nullable=False,
    )
    simulation_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    sequence: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    type: Mapped[str] = mapped_column(Text, nullable=False)
    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class SensorReading(Base):
    """ORM mapping for ``sensor_readings`` (002_runs_workers_readings)."""

    __tablename__ = "sensor_readings"
    __table_args__ = (
        CheckConstraint(
            "temperature_c > '-Infinity' AND temperature_c < 'Infinity'",
            name="sensor_readings_temp_finite",
        ),
        CheckConstraint(
            "air_humidity_percent BETWEEN 0 AND 100",
            name="sensor_readings_air_humidity_range",
        ),
        CheckConstraint(
            "light_lux >= 0 AND light_lux < 'Infinity'",
            name="sensor_readings_light_nonneg",
        ),
        CheckConstraint(
            "rainfall_mm_h >= 0 AND rainfall_mm_h < 'Infinity'",
            name="sensor_readings_rainfall_nonneg",
        ),
        CheckConstraint(
            "wind_speed_m_s >= 0 AND wind_speed_m_s < 'Infinity'",
            name="sensor_readings_wind_nonneg",
        ),
        CheckConstraint(
            "soil_moisture_percent BETWEEN 0 AND 100",
            name="sensor_readings_soil_moisture_range",
        ),
        CheckConstraint(
            "nitrogen_mg_kg >= 0 AND nitrogen_mg_kg < 'Infinity'",
            name="sensor_readings_nitrogen_nonneg",
        ),
        CheckConstraint(
            "phosphorus_mg_kg >= 0 AND phosphorus_mg_kg < 'Infinity'",
            name="sensor_readings_phosphorus_nonneg",
        ),
        CheckConstraint(
            "potassium_mg_kg >= 0 AND potassium_mg_kg < 'Infinity'",
            name="sensor_readings_potassium_nonneg",
        ),
    )

    event_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("worker_events.event_id"),
        primary_key=True,
    )
    simulated_time: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    temperature_c: Mapped[float] = mapped_column(Float(precision=53), nullable=False)
    air_humidity_percent: Mapped[float] = mapped_column(Float(precision=53), nullable=False)
    light_lux: Mapped[float] = mapped_column(Float(precision=53), nullable=False)
    rainfall_mm_h: Mapped[float] = mapped_column(Float(precision=53), nullable=False)
    wind_speed_m_s: Mapped[float] = mapped_column(Float(precision=53), nullable=False)
    soil_moisture_percent: Mapped[float] = mapped_column(Float(precision=53), nullable=False)
    nitrogen_mg_kg: Mapped[float] = mapped_column(Float(precision=53), nullable=False)
    phosphorus_mg_kg: Mapped[float] = mapped_column(Float(precision=53), nullable=False)
    potassium_mg_kg: Mapped[float] = mapped_column(Float(precision=53), nullable=False)
