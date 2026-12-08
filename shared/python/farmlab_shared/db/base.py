"""Re-export F1's canonical SQLAlchemy DeclarativeBase so all models share one MetaData."""

from __future__ import annotations

from farmlab_shared.db import Base

__all__ = ["Base"]
