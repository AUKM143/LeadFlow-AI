"""Pydantic v2 request and response schemas with strict server-side validation."""

from __future__ import annotations

import re
from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, field_serializer, field_validator

from app.models import ensure_utc

US_ZIP_RE = re.compile(r"^\d{5}(-\d{4})?$")
EMAIL_LOCAL_RE = re.compile(r"^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+$")
EMAIL_DOMAIN_LABEL_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?$")
EMAIL_TLD_RE = re.compile(r"^[A-Za-z]{2,63}$")
PHONE_ALLOWED_RE = re.compile(r"^\+?[\d\s().-]+$")
CONTROL_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
HEADER_UNSAFE_RE = re.compile(r"[\r\n]")


class ServiceType(StrEnum):
    AC_REPAIR = "AC repair"
    HEATING_REPAIR = "Heating repair"
    NEW_INSTALLATION = "New installation"
    MAINTENANCE = "Maintenance"
    OTHER = "Other"


class LeadStatus(StrEnum):
    NEW = "new"
    CONTACTED = "contacted"
    ESTIMATE_SENT = "estimate_sent"
    BOOKED = "booked"
    CLOSED = "closed"


STATUS_LABELS: dict[str, str] = {
    LeadStatus.NEW.value: "New",
    LeadStatus.CONTACTED.value: "Contacted",
    LeadStatus.ESTIMATE_SENT.value: "Estimate sent",
    LeadStatus.BOOKED.value: "Booked",
    LeadStatus.CLOSED.value: "Closed",
}

ALL_STATUSES: list[str] = [status.value for status in LeadStatus]
ALL_SERVICE_TYPES: list[str] = [service.value for service in ServiceType]


def _strip_and_check_control_chars(value: str, allow_newlines: bool = False) -> str:
    cleaned = value.strip()
    if CONTROL_CHARS_RE.search(cleaned):
        raise ValueError("Input contains invalid control characters.")
    if not allow_newlines and HEADER_UNSAFE_RE.search(cleaned):
        raise ValueError("Input must be a single line.")
    return cleaned


def _validate_email(value: str) -> str:
    cleaned = _strip_and_check_control_chars(value).lower()
    if not cleaned:
        raise ValueError("Email address is required.")
    if len(cleaned) > 254:
        raise ValueError("Email address must be 254 characters or fewer.")
    if " " in cleaned or cleaned.count("@") != 1:
        raise ValueError("Please enter a valid email address.")

    local, domain = cleaned.split("@", 1)
    if not local or len(local) > 64 or not domain or len(domain) > 253:
        raise ValueError("Please enter a valid email address.")
    if local.startswith(".") or local.endswith(".") or ".." in local:
        raise ValueError("Please enter a valid email address.")
    if not EMAIL_LOCAL_RE.match(local):
        raise ValueError("Please enter a valid email address.")

    labels = domain.split(".")
    if len(labels) < 2:
        raise ValueError("Please enter a valid email address.")
    if not all(EMAIL_DOMAIN_LABEL_RE.match(label) for label in labels):
        raise ValueError("Please enter a valid email address.")
    if not EMAIL_TLD_RE.match(labels[-1]):
        raise ValueError("Please enter a valid email address.")

    return cleaned


class LeadCreateRequest(BaseModel):
    """Validated payload for creating a new HVAC enquiry."""

    model_config = ConfigDict(extra="forbid")

    full_name: str = Field(..., min_length=1, max_length=120)
    email: str = Field(..., min_length=1, max_length=254)
    phone: str | None = Field(default=None, max_length=30)
    zip_code: str = Field(..., min_length=1, max_length=10)
    service_type: ServiceType
    message: str = Field(..., min_length=1, max_length=2000)
    consent_to_acknowledgement: bool = False

    @field_validator("full_name", mode="before")
    @classmethod
    def validate_full_name(cls, value: object) -> str:
        if not isinstance(value, str):
            raise ValueError("Full name must be text.")
        cleaned = _strip_and_check_control_chars(value)
        cleaned = re.sub(r"\s+", " ", cleaned)
        if len(cleaned) < 2:
            raise ValueError("Full name must be at least 2 characters.")
        if len(cleaned) > 120:
            raise ValueError("Full name must be 120 characters or fewer.")
        return cleaned

    @field_validator("email", mode="before")
    @classmethod
    def validate_email_field(cls, value: object) -> str:
        if not isinstance(value, str):
            raise ValueError("Email address must be text.")
        return _validate_email(value)

    @field_validator("phone", mode="before")
    @classmethod
    def validate_phone(cls, value: object) -> str | None:
        if value is None:
            return None
        if not isinstance(value, str):
            raise ValueError("Phone number must be text.")
        cleaned = _strip_and_check_control_chars(value)
        if not cleaned:
            return None
        if len(cleaned) > 30:
            raise ValueError("Phone number must be 30 characters or fewer.")
        if not PHONE_ALLOWED_RE.match(cleaned):
            raise ValueError("Phone number contains invalid characters.")
        digits = re.sub(r"\D", "", cleaned)
        if len(digits) < 7 or len(digits) > 15:
            raise ValueError("Phone number must contain between 7 and 15 digits.")
        return cleaned

    @field_validator("zip_code", mode="before")
    @classmethod
    def validate_zip_code(cls, value: object) -> str:
        if not isinstance(value, str):
            raise ValueError("ZIP code must be text.")
        cleaned = _strip_and_check_control_chars(value)
        if not US_ZIP_RE.match(cleaned):
            raise ValueError("Enter a valid US ZIP code (e.g. 98101 or 98101-1234).")
        return cleaned

    @field_validator("service_type", mode="before")
    @classmethod
    def trim_service_type(cls, value: object) -> object:
        if isinstance(value, str):
            return _strip_and_check_control_chars(value)
        return value

    @field_validator("message", mode="before")
    @classmethod
    def validate_message(cls, value: object) -> str:
        if not isinstance(value, str):
            raise ValueError("Message must be text.")
        cleaned = _strip_and_check_control_chars(value, allow_newlines=True)
        if len(cleaned) < 10:
            raise ValueError("Please provide at least 10 characters describing your enquiry.")
        if len(cleaned) > 2000:
            raise ValueError("Message must be 2,000 characters or fewer.")
        return cleaned


class LeadStatusUpdateRequest(BaseModel):
    """Payload for updating a lead's follow-up status."""

    model_config = ConfigDict(extra="forbid")

    status: LeadStatus

    @field_validator("status", mode="before")
    @classmethod
    def trim_status(cls, value: object) -> object:
        if isinstance(value, str):
            return value.strip().lower()
        return value


class LeadActivityResponse(BaseModel):
    """Serialized activity timeline entry."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    lead_id: int
    event_type: str
    description: str
    old_value: str | None = None
    new_value: str | None = None
    created_at: datetime

    @field_serializer("created_at")
    def serialize_created_at(self, value: datetime) -> str:
        return ensure_utc(value).isoformat().replace("+00:00", "Z")


class NotificationOutcome(BaseModel):
    """Distinguishes lead persistence from simulated or SMTP email dispatch."""

    mode: str
    business_notification_status: str
    business_notification_sent: bool
    customer_acknowledgement_status: str
    customer_acknowledgement_sent: bool
    message: str


class LeadSummaryResponse(BaseModel):
    """Serialized lead summary used in list and dashboard responses."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    full_name: str
    email: str
    phone: str | None = None
    zip_code: str
    service_type: str
    message: str
    consent_to_acknowledgement: bool
    status: str
    status_label: str = ""
    created_at: datetime
    updated_at: datetime

    @field_serializer("created_at", "updated_at")
    def serialize_dt(self, value: datetime) -> str:
        return ensure_utc(value).isoformat().replace("+00:00", "Z")

    def model_post_init(self, __context: object) -> None:
        if not self.status_label:
            object.__setattr__(
                self, "status_label", STATUS_LABELS.get(self.status, self.status)
            )


class LeadDetailResponse(LeadSummaryResponse):
    """Serialized lead including its full activity timeline."""

    activities: list[LeadActivityResponse] = Field(default_factory=list)


class LeadCreateResponse(BaseModel):
    """Structured response after saving a lead."""

    lead: LeadDetailResponse
    lead_saved: bool = True
    idempotent_replay: bool = False
    notification: NotificationOutcome


class LeadStatusUpdateResponse(BaseModel):
    """Structured response after updating a lead's status."""

    lead: LeadDetailResponse
    changed: bool


class LeadListResponse(BaseModel):
    """Paginated list of leads along with aggregate status counts."""

    items: list[LeadSummaryResponse]
    total: int
    limit: int
    offset: int
    status_counts: dict[str, int]
    filtered_total: int


class HealthResponse(BaseModel):
    """Health check response."""

    status: str
    app: str
    database: str
    notification_mode: str
