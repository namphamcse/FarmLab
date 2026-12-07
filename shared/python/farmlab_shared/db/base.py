"""SQLAlchemy declarative base for FarmLab shared models.

# TODO(F1-integration): F1 owns shared/python/farmlab_shared/db/. When F1
# introduces its own Base, merge or re-export it here so all feature models
# share a single MetaData instance.
"""

from __future__ import annotations

from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    """Shared declarative base for all MVP tables."""
