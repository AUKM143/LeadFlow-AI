"""Tests for lead creation, validation, filtering, idempotency, and notifications."""

from __future__ import annotations

import logging
from email.message import EmailMessage

import pytest
from fastapi.testclient import TestClient

from app.config import Settings, get_settings
from app.services import notifications


def test_valid_lead_creation_normalizes_and_records_activity(
    client: TestClient,
    valid_lead_payload: dict[str, object],
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO, logger="leadflow.notifications")
    response = client.post("/api/leads", json=valid_lead_payload)

    assert response.status_code == 201
    data = response.json()
    assert data["lead_saved"] is True
    assert data["idempotent_replay"] is False

    lead = data["lead"]
    assert lead["id"] >= 1
    assert lead["full_name"] == "Jordan Ellis"
    assert lead["email"] == "jordan.ellis@example.com"
    assert lead["zip_code"] == "98101"
    assert lead["service_type"] == "AC repair"
    assert lead["status"] == "new"
    assert lead["consent_to_acknowledgement"] is True
    assert lead["created_at"].endswith("Z")
    assert lead["updated_at"].endswith("Z")

    # Lead creation records a lead_created activity event.
    assert len(lead["activities"]) == 1
    activity = lead["activities"][0]
    assert activity["event_type"] == "lead_created"
    assert activity["new_value"] == "new"
    assert activity["old_value"] is None

    # Default console mode logs a simulated notification without unnecessary PII.
    notification = data["notification"]
    assert notification["mode"] == "console"
    assert notification["business_notification_status"] == "simulated"
    assert notification["business_notification_sent"] is False
    assert notification["customer_acknowledgement_sent"] is False

    log_text = "\n".join(record.getMessage() for record in caplog.records)
    assert "SIMULATED BUSINESS NOTIFICATION" in log_text
    assert f"Lead ID={lead['id']}" in log_text
    assert "Jordan Ellis" in log_text
    assert "AC repair" in log_text
    assert "98101" in log_text
    assert "jordan.ellis@example.com" not in log_text
    assert "(206) 555-0148" not in log_text
    assert "blows warm air" not in log_text


def test_missing_required_fields_rejected(client: TestClient) -> None:
    response = client.post("/api/leads", json={})
    assert response.status_code == 422
    data = response.json()
    error_fields = {item["field"] for item in data["errors"]}
    assert {"full_name", "email", "zip_code", "service_type", "message"}.issubset(
        error_fields
    )


@pytest.mark.parametrize(
    "bad_email",
    [
        "not-an-email",
        "missing-domain@",
        "@missing-local.com",
        "two@@example.com",
        "bad space@example.com",
        "no-tld@localhost",
        ".leading@example.com",
        "trailing.@example.com",
    ],
)
def test_invalid_email_rejected(
    client: TestClient,
    valid_lead_payload: dict[str, object],
    bad_email: str,
) -> None:
    payload = {**valid_lead_payload, "email": bad_email}
    response = client.post("/api/leads", json=payload)
    assert response.status_code == 422
    error_fields = {item["field"] for item in response.json()["errors"]}
    assert "email" in error_fields


@pytest.mark.parametrize(
    "bad_zip",
    ["1234", "123456", "9810A", "98101-12", "98101 1234", "ABCDE"],
)
def test_invalid_zip_rejected(
    client: TestClient,
    valid_lead_payload: dict[str, object],
    bad_zip: str,
) -> None:
    payload = {**valid_lead_payload, "zip_code": bad_zip}
    response = client.post("/api/leads", json=payload)
    assert response.status_code == 422
    error_fields = {item["field"] for item in response.json()["errors"]}
    assert "zip_code" in error_fields


def test_zip_plus_4_accepted_and_optional_phone_blank(
    client: TestClient,
    valid_lead_payload: dict[str, object],
) -> None:
    payload = {**valid_lead_payload, "zip_code": "98101-1234", "phone": "   "}
    response = client.post("/api/leads", json=payload)
    assert response.status_code == 201
    lead = response.json()["lead"]
    assert lead["zip_code"] == "98101-1234"
    assert lead["phone"] is None


def test_consent_false_prevents_customer_acknowledgement_in_smtp_mode(
    client: TestClient,
    valid_lead_payload: dict[str, object],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sent_messages: list[EmailMessage] = []

    def fake_send(message: EmailMessage, _settings: Settings) -> None:
        sent_messages.append(message)

    monkeypatch.setenv("SMTP_HOST", "smtp.example.test")
    monkeypatch.setenv("SMTP_FROM_EMAIL", "demo@northstar.example.test")
    monkeypatch.setenv("BUSINESS_NOTIFICATION_EMAIL", "owner@northstar.example.test")
    get_settings.cache_clear()
    monkeypatch.setattr(notifications, "send_email_via_smtp", fake_send)

    payload = {**valid_lead_payload, "consent_to_acknowledgement": False}
    response = client.post("/api/leads", json=payload)
    assert response.status_code == 201

    notif = response.json()["notification"]
    assert notif["mode"] == "smtp"
    assert notif["business_notification_sent"] is True
    assert notif["customer_acknowledgement_sent"] is False
    assert notif["customer_acknowledgement_status"] == "skipped_no_consent"

    assert len(sent_messages) == 1
    assert sent_messages[0]["To"] == "owner@northstar.example.test"


def test_consent_true_sends_fixed_acknowledgement_template_in_smtp_mode(
    client: TestClient,
    valid_lead_payload: dict[str, object],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sent_messages: list[EmailMessage] = []

    def fake_send(message: EmailMessage, _settings: Settings) -> None:
        sent_messages.append(message)

    monkeypatch.setenv("SMTP_HOST", "smtp.example.test")
    monkeypatch.setenv("SMTP_FROM_EMAIL", "demo@northstar.example.test")
    monkeypatch.setenv("BUSINESS_NOTIFICATION_EMAIL", "owner@northstar.example.test")
    get_settings.cache_clear()
    monkeypatch.setattr(notifications, "send_email_via_smtp", fake_send)

    response = client.post("/api/leads", json=valid_lead_payload)
    assert response.status_code == 201

    notif = response.json()["notification"]
    assert notif["business_notification_sent"] is True
    assert notif["customer_acknowledgement_sent"] is True
    assert len(sent_messages) == 2

    ack = sent_messages[1]
    assert ack["To"] == "jordan.ellis@example.com"
    assert ack["Subject"] == "We received your HVAC service enquiry"
    body = ack.get_content()
    assert "Hello Jordan," in body
    assert "Northstar Heating & Air" in body
    assert "AC repair" in body
    assert "not a confirmed appointment" in body


def test_email_failure_does_not_delete_saved_lead(
    client: TestClient,
    valid_lead_payload: dict[str, object],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def failing_send(_message: EmailMessage, _settings: Settings) -> None:
        raise RuntimeError("Simulated SMTP outage")

    monkeypatch.setenv("SMTP_HOST", "smtp.example.test")
    monkeypatch.setenv("SMTP_FROM_EMAIL", "demo@northstar.example.test")
    monkeypatch.setenv("BUSINESS_NOTIFICATION_EMAIL", "owner@northstar.example.test")
    get_settings.cache_clear()
    monkeypatch.setattr(notifications, "send_email_via_smtp", failing_send)

    response = client.post("/api/leads", json=valid_lead_payload)
    assert response.status_code == 201

    data = response.json()
    lead_id = data["lead"]["id"]
    assert data["lead_saved"] is True
    assert data["notification"]["business_notification_sent"] is False
    assert data["notification"]["business_notification_status"] == "failed"
    assert data["notification"]["customer_acknowledgement_sent"] is False
    assert data["notification"]["customer_acknowledgement_status"] == "failed"
    assert "traceback" not in response.text.lower()
    assert "Simulated SMTP outage" not in response.text

    # Confirm the lead and its lead_created event remain persisted in the database.
    fetched = client.get(f"/api/leads/{lead_id}")
    assert fetched.status_code == 200
    assert fetched.json()["email"] == "jordan.ellis@example.com"
    assert len(fetched.json()["activities"]) == 1
    assert fetched.json()["activities"][0]["event_type"] == "lead_created"


def test_idempotency_key_prevents_duplicate_leads(
    client: TestClient,
    valid_lead_payload: dict[str, object],
) -> None:
    headers = {"Idempotency-Key": "attempt-12345"}
    first = client.post("/api/leads", json=valid_lead_payload, headers=headers)
    second = client.post("/api/leads", json=valid_lead_payload, headers=headers)

    assert first.status_code == 201
    assert second.status_code == 200
    assert second.headers.get("X-Idempotent-Replay") == "true"
    assert second.json()["idempotent_replay"] is True
    assert first.json()["lead"]["id"] == second.json()["lead"]["id"]

    listing = client.get("/api/leads")
    assert listing.json()["total"] == 1


def test_search_and_status_filters_and_pagination(client: TestClient) -> None:
    lead_a = client.post(
        "/api/leads",
        json={
            "full_name": "Alice Carter",
            "email": "alice@example.com",
            "zip_code": "98101",
            "service_type": "AC repair",
            "message": "Air conditioner makes a clicking noise outdoors.",
            "consent_to_acknowledgement": False,
        },
    ).json()["lead"]
    lead_b = client.post(
        "/api/leads",
        json={
            "full_name": "Ben Morales",
            "email": "ben@example.org",
            "zip_code": "60611",
            "service_type": "Heating repair",
            "message": "Furnace shuts off shortly after igniting.",
            "consent_to_acknowledgement": True,
        },
    ).json()["lead"]
    client.post(
        "/api/leads",
        json={
            "full_name": "Carla Nguyen",
            "email": "carla@example.com",
            "zip_code": "98109",
            "service_type": "Maintenance",
            "message": "Looking for an annual fall tune-up inspection.",
            "consent_to_acknowledgement": True,
        },
    )

    client.patch(f"/api/leads/{lead_a['id']}/status", json={"status": "contacted"})
    client.patch(f"/api/leads/{lead_b['id']}/status", json={"status": "booked"})

    # Newest first + bounded pagination.
    page = client.get("/api/leads?limit=2&offset=0").json()
    assert page["total"] == 3
    assert page["filtered_total"] == 3
    assert len(page["items"]) == 2
    assert page["items"][0]["full_name"] == "Carla Nguyen"
    assert page["status_counts"]["new"] == 1
    assert page["status_counts"]["contacted"] == 1
    assert page["status_counts"]["booked"] == 1

    # Filter by status.
    booked = client.get("/api/leads?status=booked").json()
    assert booked["filtered_total"] == 1
    assert booked["items"][0]["full_name"] == "Ben Morales"

    # Search by name, email, and ZIP.
    assert client.get("/api/leads?q=alice").json()["filtered_total"] == 1
    assert client.get("/api/leads?q=example.org").json()["filtered_total"] == 1
    assert client.get("/api/leads?q=981").json()["filtered_total"] == 2

    # LIKE wildcard characters must not match unrelated rows.
    assert client.get("/api/leads?q=%25").json()["filtered_total"] == 0


def test_html_escaping_prevents_script_injection(
    client: TestClient,
    valid_lead_payload: dict[str, object],
) -> None:
    payload = {
        **valid_lead_payload,
        "full_name": "<script>alert('xss')</script>",
        "message": "Testing safe HTML escaping <b>bold</b> & symbols.",
    }
    lead_id = client.post("/api/leads", json=payload).json()["lead"]["id"]

    dashboard_html = client.get("/dashboard").text
    assert "<script>alert('xss')</script>" not in dashboard_html
    assert "&lt;script&gt;alert(&#39;xss&#39;)&lt;/script&gt;" in dashboard_html

    detail_html = client.get(f"/dashboard/leads/{lead_id}").text
    assert "<script>alert('xss')</script>" not in detail_html
    assert "&lt;b&gt;bold&lt;/b&gt;" in detail_html
