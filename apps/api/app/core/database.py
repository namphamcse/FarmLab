"""SQLAlchemy Base, engine, session lifecycle and request dependencies.

# TODO(F1-integration): Delegates to farmlab_shared.db. When F1 provides its
# canonical session/Base setup, align imports here.
"""

from __future__ import annotations

from collections.abc import Generator
from functools import lru_cache

from sqlalchemy import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings
from farmlab_shared.db import Base, create_db_engine, create_session_factory, session_scope

__all__ = [
    "Base",
    "get_db",
    "get_engine",
    "get_session_factory",
    "session_scope",
]


@lru_cache(maxsize=1)
def get_engine() -> Engine:
    """Return the cached sync SQLAlchemy engine for the API process."""

    return create_db_engine(get_settings().database_url)


@lru_cache(maxsize=1)
def get_session_factory() -> sessionmaker[Session]:
    """Return the cached sessionmaker for the API process."""

    return create_session_factory(get_engine())


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency yielding a scoped SQLAlchemy Session."""

    with session_scope(get_session_factory()) as session:
        yield session
