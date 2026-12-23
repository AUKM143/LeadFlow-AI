"""FastAPI application entrypoint for LeadFlow AI HVAC Lead Follow-Up Demo."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_db, init_db
from app.routers import leads, pages
from app.schemas import HealthResponse

STATIC_DIR = Path(__file__).resolve().parent / "static"


def _configure_logging() -> None:
    settings = get_settings()
    level = getattr(logging, settings.log_level, logging.INFO)
    logging.basicConfig(
        level=level,
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    )


def _friendly_field_errors(exc: RequestValidationError) -> list[dict[str, str]]:
    """Return structured, safe validation error details without exposing internals."""
    errors: list[dict[str, str]] = []
    for err in exc.errors():
        loc_parts = [str(part) for part in err.get("loc", ()) if part != "body"]
        field = ".".join(loc_parts) if loc_parts else "request"
        msg = str(err.get("msg", "Invalid value."))
        # Strip Pydantic's "Value error, " prefix for cleaner user-facing copy.
        if msg.startswith("Value error, "):
            msg = msg[len("Value error, ") :]
        errors.append({"field": field, "message": msg})
    return errors


def create_app() -> FastAPI:
    """Build and configure the FastAPI application."""
    _configure_logging()
    settings = get_settings()

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        init_db()
        mode = "smtp" if settings.smtp_configured else "console (simulated)"
        logging.getLogger("leadflow").info(
            "LeadFlow AI demo started | business=%s | notifications=%s",
            settings.business_name,
            mode,
        )
        yield

    application = FastAPI(
        title="LeadFlow AI — HVAC Lead Follow-Up Demo",
        description=(
            "Local demo application for Northstar Heating & Air (fictional). "
            "No authentication is enabled; do not expose publicly."
        ),
        version="1.0.0",
        lifespan=lifespan,
    )

    @application.middleware("http")
    async def enforce_request_limits_and_headers(request: Request, call_next):
        if request.method in {"POST", "PUT", "PATCH"}:
            content_length = request.headers.get("content-length")
            if content_length is not None:
                try:
                    length = int(content_length)
                except ValueError:
                    return JSONResponse(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        content={"detail": "Invalid Content-Length header."},
                    )
                if length > settings.max_request_body_bytes:
                    return JSONResponse(
                        status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                        content={"detail": "Request body exceeds the maximum allowed size."},
                    )

        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        return response

    @application.exception_handler(RequestValidationError)
    async def validation_exception_handler(
        _request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        errors = _friendly_field_errors(exc)
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            content={
                "detail": "Please review the highlighted fields and try again.",
                "errors": errors,
            },
        )

    @application.exception_handler(HTTPException)
    async def http_exception_handler(
        _request: Request, exc: HTTPException
    ) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={"detail": exc.detail if isinstance(exc.detail, str) else "Request failed."},
        )

    @application.exception_handler(Exception)
    async def unhandled_exception_handler(
        _request: Request, exc: Exception
    ) -> JSONResponse:
        logging.getLogger("leadflow").error(
            "Unhandled server error (%s)", type(exc).__name__
        )
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={"detail": "An unexpected server error occurred. Please try again."},
        )

    @application.get("/health", response_model=HealthResponse, tags=["health"])
    def health_check(db: Session = Depends(get_db)) -> HealthResponse:
        """Verify application availability and database connectivity."""
        active_settings = get_settings()
        db.execute(text("SELECT 1"))
        return HealthResponse(
            status="ok",
            app=active_settings.app_name,
            database="ok",
            notification_mode="smtp" if active_settings.smtp_configured else "console",
        )

    application.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")
    application.include_router(pages.router)
    application.include_router(leads.router)
    return application


app = create_app()
