"""Minimal Farm ORM model matching migration 001_farms.

# TODO(F1-integration): Replace this minimal read-only/snapshot adapter with
# F1's canonical Farm model once F1 implements shared/python/farmlab_shared/db/.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import CheckConstraint, DateTime, Float, Numeric, SmallInteger, Text, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from farmlab_shared.db.base import Base


class Farm(Base):
    """ORM mapping for ``farms`` (001_farms)."""

    __tablename__ = "farms"
    __table_args__ = (
        CheckConstraint("name ~ '[^[:space:]]'", name="farms_name_nonblank"),
        CheckConstraint("area_m2 > 0 AND area_m2 < 'Infinity'", name="farms_area_positive"),
        CheckConstraint("weather IN ('sunny', 'cloudy', 'rainy', 'storm')", name="farms_weather_valid"),
        CheckConstraint("soil_type IN ('sandy', 'loam', 'clay')", name="farms_soil_type_valid"),
        CheckConstraint(
            "initial_moisture_percent BETWEEN 0 AND 100",
            name="farms_initial_moisture_range",
        ),
        CheckConstraint("speed_multiplier IN (1, 60, 360)", name="farms_speed_valid"),
        CheckConstraint(
            "random_seed >= 0 AND random_seed < 'Infinity'::numeric AND random_seed = trunc(random_seed)",
            name="farms_random_seed_valid",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    area_m2: Mapped[float] = mapped_column(Float(precision=53), nullable=False)
    weather: Mapped[str] = mapped_column(Text, nullable=False)
    soil_type: Mapped[str] = mapped_column(Text, nullable=False)
    initial_moisture_percent: Mapped[float] = mapped_column(Float(precision=53), nullable=False)
    speed_multiplier: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    random_seed: Mapped[int] = mapped_column(Numeric, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    def to_farm_config(self) -> dict[str, Any]:
        """Convert row columns into the nested ``farm-config.schema.json`` structure."""

        return {
            "name": self.name,
            "weather": self.weather,
            "soil": {
                "type": self.soil_type,
                "initial_moisture_percent": float(self.initial_moisture_percent),
            },
            "area_m2": float(self.area_m2),
            "simulation": {
                "speed_multiplier": int(self.speed_multiplier),
                "random_seed": int(self.random_seed),
            },
        }
