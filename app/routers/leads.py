"""JSON API routes for creating, listing, inspecting, and updating leads."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response, status
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.config import get_settings
from app.database import get_db
from app.models import Lead, LeadActivity, utc_now
from app.schemas import (
    ALL_STATUSES,
    STATUS_LABELS,
    LeadCreateRequest,
    LeadCreateResponse,
    LeadDetailResponse,
    LeadListResponse,
    LeadStatus,
    LeadStatusUpdateRequest,
    LeadStatusUpdateResponse,
    LeadSummaryResponse,
    NotificationOutcome,
)
from app.services.notifications import notify_for_new_lead

router = APIRouter(prefix="/api", tags=["leads"])


def escape_like(value: str) -> str:
    """Escape SQL LIKE wildcard characters so searches treat input literally."""
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def get_status_counts(db: Session) -> dict[str, int]:
    """Return lead counts keyed by every allowed status plus an accurate total."""
    rows = db.execute(
        select(Lead.status, func.count(Lead.id)).group_by(Lead.status)
    ).all()
    counts: dict[str, int] = {status_key: 0 for status_key in ALL_STATUSES}
    for lead_status, count in rows:
        if lead_status in counts:
            counts[lead_status] = int(count)
    return counts


def query_leads(
    db: Session,
    status_filter: str | None = None,
    search: str | None = None,
    limit: int = 25,
    offset: int = 0,
) -> tuple[list[Lead], int, int, dict[str, int]]:
    """Query leads newest-first with optional status filter, search, and pagination."""
    status_counts = get_status_counts(db)
    total = sum(status_counts.values())

    filters = []
    if status_filter:
        filters.append(Lead.status == status_filter)

    if search and search.strip():
        escaped = escape_like(search.strip())
        pattern = f"%{escaped}%"
        filters.append(
            or_(
                Lead.full_name.ilike(pattern, escape="\\"),
                Lead.email.ilike(pattern, escape="\\"),
                Lead.zip_code.ilike(pattern, escape="\\"),
            )
        )

    count_stmt = select(func.count(Lead.id))
    list_stmt = select(Lead)
    if filters:
        count_stmt = count_stmt.where(*filters)
        list_stmt = list_stmt.where(*filters)

    filtered_total = int(db.execute(count_stmt).scalar_one())
    items = list(
        db.execute(
            list_stmt.order_by(Lead.created_at.desc(), Lead.id.desc())
            .offset(offset)
            .limit(limit)
        ).scalars()
    )
    return items, total, filtered_total, status_counts


def get_lead_with_activities(db: Session, lead_id: int) -> Lead | None:
    """Fetch a single lead along with its ordered activity timeline."""
    stmt = (
        select(Lead)
        .options(selectinload(Lead.activities))
        .where(Lead.id == lead_id)
        .execution_options(populate_existing=True)
    )
    return db.execute(stmt).scalar_one_or_none()


def _normalize_idempotency_key(raw_key: str | None) -> str | None:
    if raw_key is None:
        return None
    cleaned = raw_key.strip()
    if not cleaned:
        return None
    if len(cleaned) > 128:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Idempotency-Key header must be 128 characters or fewer.",
        )
    return cleaned


def _replay_response(lead: Lead) -> LeadCreateResponse:
    settings = get_settings()
    mode = "smtp" if settings.smtp_configured else "console"
    return LeadCreateResponse(
        lead=LeadDetailResponse.model_validate(lead),
        lead_saved=True,
        idempotent_replay=True,
        notification=NotificationOutcome(
            mode=mode,
            business_notification_status="replayed",
            business_notification_sent=False,
            customer_acknowledgement_status="replayed",
            customer_acknowledgement_sent=False,
            message="This enquiry was already received. Returning the saved record without sending duplicate notifications.",
        ),
    )


@router.post(
    "/leads",
    response_model=LeadCreateResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_lead(
    payload: LeadCreateRequest,
    response: Response,
    db: Session = Depends(get_db),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
) -> LeadCreateResponse:
    """Validate, persist a new HVAC lead, log its creation, and trigger notification."""
    normalized_key = _normalize_idempotency_key(idempotency_key)

    if normalized_key:
        existing = db.execute(
            select(Lead)
            .options(selectinload(Lead.activities))
            .where(Lead.idempotency_key == normalized_key)
        ).scalar_one_or_none()
        if existing is not None:
            response.status_code = status.HTTP_200_OK
            response.headers["X-Idempotent-Replay"] = "true"
            return _replay_response(existing)

    now = utc_now()
    lead = Lead(
        full_name=payload.full_name,
        email=payload.email,
        phone=payload.phone,
        zip_code=payload.zip_code,
        service_type=payload.service_type.value,
        message=payload.message,
        consent_to_acknowledgement=payload.consent_to_acknowledgement,
        status=LeadStatus.NEW.value,
        idempotency_key=normalized_key,
        created_at=now,
        updated_at=now,
    )
    lead.activities.append(
        LeadActivity(
            event_type="lead_created",
            description=f"Enquiry received for {lead.service_type} (ZIP {lead.zip_code}).",
            old_value=None,
            new_value=LeadStatus.NEW.value,
            created_at=now,
        )
    )

    db.add(lead)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        if normalized_key:
            existing = db.execute(
                select(Lead)
                .options(selectinload(Lead.activities))
                .where(Lead.idempotency_key == normalized_key)
            ).scalar_one_or_none()
            if existing is not None:
                response.status_code = status.HTTP_200_OK
                response.headers["X-Idempotent-Replay"] = "true"
                return _replay_response(existing)
        raise

    saved_lead = get_lead_with_activities(db, lead.id)
    assert saved_lead is not None

    # Notification runs strictly after commit so mail errors can never roll back the lead.
    notification = notify_for_new_lead(saved_lead)

    return LeadCreateResponse(
        lead=LeadDetailResponse.model_validate(saved_lead),
        lead_saved=True,
        idempotent_replay=False,
        notification=notification,
    )


@router.get("/leads", response_model=LeadListResponse)
def list_leads(
    status_filter: LeadStatus | None = Query(default=None, alias="status"),
    q: str | None = Query(default=None, max_length=120),
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> LeadListResponse:
    """List leads newest-first with optional status filtering, search, and pagination."""
    status_value = status_filter.value if status_filter is not None else None
    items, total, filtered_total, status_counts = query_leads(
        db=db,
        status_filter=status_value,
        search=q,
        limit=limit,
        offset=offset,
    )
    return LeadListResponse(
        items=[LeadSummaryResponse.model_validate(item) for item in items],
        total=total,
        limit=limit,
        offset=offset,
        status_counts=status_counts,
        filtered_total=filtered_total,
    )


@router.get("/leads/{lead_id}", response_model=LeadDetailResponse)
def retrieve_lead(
    lead_id: int,
    db: Session = Depends(get_db),
) -> LeadDetailResponse:
    """Retrieve a single lead and its full activity timeline."""
    lead = get_lead_with_activities(db, lead_id)
    if lead is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Lead {lead_id} was not found.",
        )
    return LeadDetailResponse.model_validate(lead)


@router.patch("/leads/{lead_id}/status", response_model=LeadStatusUpdateResponse)
def update_lead_status(
    lead_id: int,
    payload: LeadStatusUpdateRequest,
    db: Session = Depends(get_db),
) -> LeadStatusUpdateResponse:
    """Update a lead's status and append a status_changed event only when changed."""
    lead = get_lead_with_activities(db, lead_id)
    if lead is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Lead {lead_id} was not found.",
        )

    old_status = lead.status
    new_status = payload.status.value
    if old_status == new_status:
        return LeadStatusUpdateResponse(
            lead=LeadDetailResponse.model_validate(lead),
            changed=False,
        )

    now = utc_now()
    lead.status = new_status
    lead.updated_at = now
    old_label = STATUS_LABELS.get(old_status, old_status)
    new_label = STATUS_LABELS.get(new_status, new_status)
    lead.activities.append(
        LeadActivity(
            event_type="status_changed",
            description=f"Status updated from {old_label} to {new_label}.",
            old_value=old_status,
            new_value=new_status,
            created_at=now,
        )
    )
    db.commit()

    refreshed = get_lead_with_activities(db, lead_id)
    assert refreshed is not None
    return LeadStatusUpdateResponse(
        lead=LeadDetailResponse.model_validate(refreshed),
        changed=True,
    )
