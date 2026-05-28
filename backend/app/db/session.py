"""SQLAlchemy session factory + Base.

We use a sync engine with SQLite — single user, no need for async DB.
Async stays at the HTTP layer (httpx) where it actually saves time.
"""
from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path

from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from app.config import settings


class Base(DeclarativeBase):
    """Inherit this for all ORM models."""
    pass


# Ensure SQLite file's directory exists before engine connects
db_path = settings.database_url.replace("sqlite:///", "")
Path(db_path).parent.mkdir(parents=True, exist_ok=True)

engine = create_engine(
    settings.database_url,
    echo=False,
    future=True,
)


@event.listens_for(engine, "connect")
def _enable_sqlite_fk(dbapi_connection, _connection_record):
    """Foreign keys are off in SQLite by default. Turn them on."""
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()


SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)


@contextmanager
def get_session():
    """Use with `with get_session() as s: ...` — commits on success, rolls back on error."""
    session = SessionLocal()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def init_db():
    """Create all tables if they don't exist. Idempotent."""
    # Import models so they register on Base.metadata
    from app.db import models  # noqa: F401
    Base.metadata.create_all(bind=engine)
