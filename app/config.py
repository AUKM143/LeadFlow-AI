"""Environment-based application configuration."""

from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(PROJECT_ROOT / ".env", override=False)


def _parse_bool(value: str | None, default: bool = False) -> bool:
    if value is None or value.strip() == "":
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _parse_int(value: str | None, default: int, minimum: int = 1, maximum: int = 65535) -> int:
    if value is None or value.strip() == "":
        return default
    try:
        parsed = int(value.strip())
    except ValueError:
        return default
    if minimum <= parsed <= maximum:
        return parsed
    return default


@dataclass(frozen=True)
class Settings:
    """Immutable application settings loaded from environment variables."""

    app_name: str = "LeadFlow AI"
    business_name: str = "Northstar Heating & Air"
    app_env: str = "development"
    app_host: str = "127.0.0.1"
    app_port: int = 8000
    log_level: str = "INFO"
    database_url: str = "sqlite:///./data/leadflow_demo.db"
    max_request_body_bytes: int = 65536  # 64 KB

    # Optional SMTP settings
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_username: str = ""
    smtp_password: str = ""
    smtp_from_email: str = ""
    business_notification_email: str = ""
    smtp_use_tls: bool = True
    smtp_timeout_seconds: int = 10

    @property
    def smtp_configured(self) -> bool:
        """Return True when the minimum required SMTP settings are present."""
        return bool(
            self.smtp_host.strip()
            and self.smtp_from_email.strip()
            and self.business_notification_email.strip()
        )

    @property
    def is_sqlite(self) -> bool:
        return self.database_url.strip().lower().startswith("sqlite")


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Load and cache settings from the current environment."""
    return Settings(
        app_env=os.getenv("APP_ENV", "development").strip() or "development",
        app_host=os.getenv("APP_HOST", "127.0.0.1").strip() or "127.0.0.1",
        app_port=_parse_int(os.getenv("APP_PORT"), default=8000),
        log_level=(os.getenv("LOG_LEVEL", "INFO").strip() or "INFO").upper(),
        database_url=(
            os.getenv("DATABASE_URL", "sqlite:///./data/leadflow_demo.db").strip()
            or "sqlite:///./data/leadflow_demo.db"
        ),
        smtp_host=os.getenv("SMTP_HOST", "").strip(),
        smtp_port=_parse_int(os.getenv("SMTP_PORT"), default=587),
        smtp_username=os.getenv("SMTP_USERNAME", "").strip(),
        smtp_password=os.getenv("SMTP_PASSWORD", ""),
        smtp_from_email=os.getenv("SMTP_FROM_EMAIL", "").strip(),
        business_notification_email=os.getenv("BUSINESS_NOTIFICATION_EMAIL", "").strip(),
        smtp_use_tls=_parse_bool(os.getenv("SMTP_USE_TLS"), default=True),
        smtp_timeout_seconds=_parse_int(
            os.getenv("SMTP_TIMEOUT_SECONDS"), default=10, minimum=1, maximum=60
        ),
    )
