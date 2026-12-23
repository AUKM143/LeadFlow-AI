"""Database engine, session management, and safe schema initialization."""

from __future__ import annotations

from collections.abc import Generator
from pathlib import Path

from sqlalchemy import Engine, create_engine, event
from sqlalchemy.engine import make_url
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import PROJECT_ROOT, get_settings


class Base(DeclarativeBase):
    """Declarative base for all SQLAlchemy ORM models."""


def _ensure_sqlite_parent_dir(database_url: str) -> str:
    """Create the parent directory for file-backed SQLite databases if needed."""
    url = make_url(database_url)
    if url.get_backend_name() != "sqlite":
        return database_url

    db_path = url.database
    if not db_path or db_path == ":memory:":
        return database_url

    resolved = Path(db_path)
    if not resolved.is_absolute():
        resolved = PROJECT_ROOT / resolved
    resolved.parent.mkdir(parents=True, exist_ok=True)
    return str(url.set(database=str(resolved)))


def create_db_engine(database_url: str) -> Engine:
    """Create a SQLAlchemy engine compatible with SQLite and PostgreSQL."""
    normalized_url = _ensure_sqlite_parent_dir(database_url)
    is_sqlite = make_url(normalized_url).get_backend_name() == "sqlite"

    connect_args: dict[str, object] = {}
    if is_sqlite:
        connect_args["check_same_thread"] = False

    db_engine = create_engine(
        normalized_url,
        connect_args=connect_args,
        future=True,
        pool_pre_ping=not is_sqlite,
    )

    if is_sqlite:
        @event.listens_for(db_engine, "connect")
        def _set_sqlite_pragma(dbapi_connection, _connection_record) -> None:
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

    return db_engine


settings = get_settings()
engine = create_db_engine(settings.database_url)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)


def init_db(target_engine: Engine | None = None) -> None:
    """Create database tables if they do not already exist."""
    from app import models  # noqa: F401 — ensure ORM models are registered on Base.metadata

    Base.metadata.create_all(bind=target_engine or engine)


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency providing a scoped database session."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
