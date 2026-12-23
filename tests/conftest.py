"""Shared pytest fixtures using an isolated temporary SQLite database."""

from __future__ import annotations

from collections.abc import Generator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from app.config import get_settings
from app.database import create_db_engine, get_db, init_db
from app.main import create_app


@pytest.fixture(autouse=True)
def clear_settings_cache() -> Generator[None, None, None]:
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.fixture()
def test_db_session_factory(tmp_path: Path) -> Generator[sessionmaker[Session], None, None]:
    db_file = tmp_path / "test_leadflow.db"
    engine = create_db_engine(f"sqlite:///{db_file}")
    init_db(engine)
    session_factory = sessionmaker(
        bind=engine, autoflush=False, autocommit=False, expire_on_commit=False
    )
    try:
        yield session_factory
    finally:
        engine.dispose()


@pytest.fixture()
def client(
    monkeypatch: pytest.MonkeyPatch,
    test_db_session_factory: sessionmaker[Session],
) -> Generator[TestClient, None, None]:
    # Ensure tests never attempt real SMTP delivery.
    monkeypatch.delenv("SMTP_HOST", raising=False)
    monkeypatch.delenv("SMTP_USERNAME", raising=False)
    monkeypatch.delenv("SMTP_PASSWORD", raising=False)
    monkeypatch.delenv("SMTP_FROM_EMAIL", raising=False)
    monkeypatch.delenv("BUSINESS_NOTIFICATION_EMAIL", raising=False)
    get_settings.cache_clear()

    application = create_app()

    def override_get_db() -> Generator[Session, None, None]:
        db = test_db_session_factory()
        try:
            yield db
        finally:
            db.close()

    application.dependency_overrides[get_db] = override_get_db
    with TestClient(application) as test_client:
        yield test_client
    application.dependency_overrides.clear()


@pytest.fixture()
def valid_lead_payload() -> dict[str, object]:
    return {
        "full_name": "  Jordan Ellis  ",
        "email": "  Jordan.Ellis@Example.COM ",
        "phone": "(206) 555-0148",
        "zip_code": "98101",
        "service_type": "AC repair",
        "message": "The central AC blows warm air on the second floor.",
        "consent_to_acknowledgement": True,
    }
