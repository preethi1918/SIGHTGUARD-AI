"""SQLAlchemy engine and session management supporting SQLite and PostgreSQL (Neon)."""

from collections.abc import Generator
from typing import Any, Dict

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.core.config import get_settings


class Base(DeclarativeBase):
    """Declarative base class for all SIGHTGUARD AI ORM models."""


@event.listens_for(Engine, "connect")
def _set_sqlite_pragmas(dbapi_connection, _connection_record) -> None:
    """Enable SQLite foreign keys and WAL journal mode when using SQLite connections."""
    module_name = getattr(type(dbapi_connection), "__module__", "")
    if "sqlite3" in module_name:
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON;")
        cursor.execute("PRAGMA journal_mode=WAL;")
        cursor.execute("PRAGMA busy_timeout=5000;")
        cursor.execute("PRAGMA synchronous=NORMAL;")
        cursor.close()


def create_db_engine(database_url: str | None = None) -> Engine:
    """Build a dialect-aware SQLAlchemy engine for SQLite or PostgreSQL."""
    url = database_url or get_settings().resolved_database_url
    kwargs: Dict[str, Any] = {"future": True}
    if url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False}
    else:
        # Neon Serverless PostgreSQL suspends idle compute and pools TCP sockets:
        # pre-ping and recycle prevent stale connection errors cleanly.
        kwargs["pool_pre_ping"] = True
        kwargs["pool_recycle"] = 300
        kwargs["pool_size"] = 5
        kwargs["max_overflow"] = 10
        kwargs["connect_args"] = {"connect_timeout": 15}
    return create_engine(url, **kwargs)


engine = create_db_engine()
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)


def reconfigure_database(database_url: str) -> None:
    """Rebind global engine and SessionLocal (useful for isolated tests)."""
    global engine
    engine.dispose()
    engine = create_db_engine(database_url)
    SessionLocal.configure(bind=engine)


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency yielding a scoped SQLAlchemy session."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
