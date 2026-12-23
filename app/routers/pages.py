"""Server-rendered HTML page routes for the public form and business dashboard."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_db
from app.models import ensure_utc
from app.routers.leads import get_lead_with_activities, query_leads
from app.schemas import ALL_SERVICE_TYPES, ALL_STATUSES, STATUS_LABELS

TEMPLATES_DIR = Path(__file__).resolve().parent.parent / "templates"
templates = Jinja2Templates(directory=str(TEMPLATES_DIR))


def format_utc_datetime(value: datetime | None) -> str:
    """Format a datetime consistently in UTC for display."""
    if value is None:
        return "—"
    return ensure_utc(value).strftime("%b %d, %Y %H:%M UTC")


templates.env.filters["utc_dt"] = format_utc_datetime

router = APIRouter(tags=["pages"])


def _base_context(request: Request) -> dict[str, object]:
    settings = get_settings()
    return {
        "request": request,
        "app_name": settings.app_name,
        "business_name": settings.business_name,
        "notification_mode": "smtp" if settings.smtp_configured else "console",
        "status_labels": STATUS_LABELS,
        "all_statuses": ALL_STATUSES,
        "all_service_types": ALL_SERVICE_TYPES,
    }


@router.get("/", response_class=HTMLResponse)
def enquiry_form_page(request: Request) -> HTMLResponse:
    """Render the public HVAC enquiry form."""
    context = _base_context(request)
    context["active_nav"] = "enquiry"
    return templates.TemplateResponse(request, "enquiry.html", context)


@router.get("/dashboard", response_class=HTMLResponse)
def dashboard_page(
    request: Request,
    status_filter: str | None = Query(default=None, alias="status"),
    q: str | None = Query(default=None, max_length=120),
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> HTMLResponse:
    """Render the business lead follow-up dashboard."""
    normalized_status = (status_filter or "").strip().lower()
    if normalized_status and normalized_status not in STATUS_LABELS:
        invalid_status_filter = normalized_status
        active_status = None
    else:
        invalid_status_filter = None
        active_status = normalized_status or None

    search_query = (q or "").strip()
    leads, total, filtered_total, status_counts = query_leads(
        db=db,
        status_filter=active_status,
        search=search_query or None,
        limit=limit,
        offset=offset,
    )

    context = _base_context(request)
    context.update(
        {
            "active_nav": "dashboard",
            "leads": leads,
            "total_leads": total,
            "filtered_total": filtered_total,
            "status_counts": status_counts,
            "selected_status": active_status or "",
            "invalid_status_filter": invalid_status_filter,
            "search_query": search_query,
            "limit": limit,
            "offset": offset,
            "has_prev": offset > 0,
            "prev_offset": max(0, offset - limit),
            "has_next": offset + limit < filtered_total,
            "next_offset": offset + limit,
        }
    )
    return templates.TemplateResponse(request, "dashboard.html", context)


@router.get("/dashboard/leads/{lead_id}", response_class=HTMLResponse)
def lead_detail_page(
    request: Request,
    lead_id: int,
    db: Session = Depends(get_db),
) -> HTMLResponse:
    """Render the detail and status management view for a single lead."""
    lead = get_lead_with_activities(db, lead_id)
    context = _base_context(request)
    context["active_nav"] = "dashboard"

    if lead is None:
        context["lead_id"] = lead_id
        return templates.TemplateResponse(
            request, "not_found.html", context, status_code=404
        )

    context["lead"] = lead
    return templates.TemplateResponse(request, "lead_detail.html", context)
