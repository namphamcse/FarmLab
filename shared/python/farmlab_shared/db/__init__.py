"""SQLAlchemy foundation shared by the API and telemetry consumer."""

from __future__ import annotations

from functools import lru_cache

from sqlalchemy import create_engine
from sqlalchemy.engine import make_url
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from farmlab_shared.db.session import (
    create_db_engine,
    create_session_factory,
    normalize_database_url,
    session_scope,
)


class Base(DeclarativeBase):
    """Canonical declarative base shared across F1, F2 and F3 models."""


@lru_cache(maxsize=4)
def session_factory(database_url: str) -> sessionmaker[Session]:
    url = make_url(database_url)
    if url.drivername in {"postgres", "postgresql"}:
        url = url.set(drivername="postgresql+psycopg")
    engine = create_engine(url, pool_pre_ping=True)
    return sessionmaker(bind=engine, expire_on_commit=False)


__all__ = [
    "Base",
    "create_db_engine",
    "create_session_factory",
    "normalize_database_url",
    "session_factory",
    "session_scope",
]
