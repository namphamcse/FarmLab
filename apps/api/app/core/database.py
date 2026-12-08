"""Request-level access to the shared database factory."""

import os
from collections.abc import Iterator

from sqlalchemy.orm import Session, sessionmaker

from farmlab_shared.db import Base, session_factory, session_scope

DEFAULT_DATABASE_URL = "postgresql+psycopg://farmlab:farmlab_dev@localhost:5432/farmlab"

__all__ = [
    "Base",
    "DEFAULT_DATABASE_URL",
    "get_db",
    "get_session_factory",
    "session_scope",
]


def get_session_factory() -> sessionmaker[Session]:
    return session_factory(os.getenv("DATABASE_URL", DEFAULT_DATABASE_URL))


def get_db() -> Iterator[Session]:
    factory = get_session_factory()
    with factory() as session:
        yield session
