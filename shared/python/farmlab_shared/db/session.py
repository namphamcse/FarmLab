"""Sync SQLAlchemy engine and session helpers for API and Consumer.

# TODO(F1-integration): Replace or alias with F1's session factory once
# shared/python/farmlab_shared/db/ is finalized by F1.
"""

from __future__ import annotations

from collections.abc import Generator
from contextlib import contextmanager

from sqlalchemy import Engine, create_engine
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session, sessionmaker


def normalize_database_url(raw_url: str) -> str:
    """Ensure PostgreSQL URLs use the psycopg3 driver."""

    url = make_url(raw_url)
    if url.drivername in {"postgres", "postgresql"}:
        url = url.set(drivername="postgresql+psycopg")
    return url.render_as_string(hide_password=False)


def create_db_engine(database_url: str, *, echo: bool = False) -> Engine:
    """Create a sync SQLAlchemy Engine with pre-ping enabled."""

    return create_engine(
        normalize_database_url(database_url),
        pool_pre_ping=True,
        echo=echo,
    )


def create_session_factory(engine: Engine) -> sessionmaker[Session]:
    """Create a configured sessionmaker bound to ``engine``."""

    return sessionmaker(
        bind=engine,
        autoflush=False,
        expire_on_commit=False,
        class_=Session,
    )


@contextmanager
def session_scope(session_factory: sessionmaker[Session]) -> Generator[Session, None, None]:
    """Provide a transactional scope around a series of operations."""

    session = session_factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
