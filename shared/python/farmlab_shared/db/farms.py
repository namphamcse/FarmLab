"""Mapping for the farms table created by Alembic revision 001."""

from datetime import datetime
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import DateTime, Double, Numeric, SmallInteger, Text, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column

from . import Base


class Farm(Base):
    __tablename__ = "farms"

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    name: Mapped[str] = mapped_column(Text)
    area_m2: Mapped[float] = mapped_column(Double)
    weather: Mapped[str] = mapped_column(Text)
    soil_type: Mapped[str] = mapped_column(Text)
    initial_moisture_percent: Mapped[float] = mapped_column(Double)
    speed_multiplier: Mapped[int] = mapped_column(SmallInteger)
    random_seed: Mapped[Decimal] = mapped_column(Numeric)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
