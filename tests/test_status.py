"""Tests for lead retrieval, status updates, 404s, and activity history."""

from __future__ import annotations

from fastapi.testclient import TestClient


def test_valid_status_update_persists_and_records_activity(
    client: TestClient,
    valid_lead_payload: dict[str, object],
) -> None:
    created = client.post("/api/leads", json=valid_lead_payload).json()["lead"]
    lead_id = created["id"]

    updated = client.patch(
        f"/api/leads/{lead_id}/status",
        json={"status": "estimate_sent"},
    )
    assert updated.status_code == 200
    body = updated.json()
    assert body["changed"] is True
    assert body["lead"]["status"] == "estimate_sent"

    activities = body["lead"]["activities"]
    assert len(activities) == 2
    assert activities[0]["event_type"] == "lead_created"
    assert activities[1]["event_type"] == "status_changed"
    assert activities[1]["old_value"] == "new"
    assert activities[1]["new_value"] == "estimate_sent"

    # Confirm persistence via GET and HTML detail view.
    fetched = client.get(f"/api/leads/{lead_id}")
    assert fetched.status_code == 200
    assert fetched.json()["status"] == "estimate_sent"

    detail_page = client.get(f"/dashboard/leads/{lead_id}")
    assert detail_page.status_code == 200
    assert "Estimate sent" in detail_page.text
    assert "Status changed" in detail_page.text


def test_invalid_status_rejected(
    client: TestClient,
    valid_lead_payload: dict[str, object],
) -> None:
    lead_id = client.post("/api/leads", json=valid_lead_payload).json()["lead"]["id"]
    response = client.patch(
        f"/api/leads/{lead_id}/status",
        json={"status": "scheduled_tomorrow"},
    )
    assert response.status_code == 422


def test_unknown_lead_returns_404(client: TestClient) -> None:
    assert client.get("/api/leads/999999").status_code == 404
    assert (
        client.patch("/api/leads/999999/status", json={"status": "contacted"}).status_code
        == 404
    )
    assert client.get("/dashboard/leads/999999").status_code == 404


def test_unchanged_status_does_not_create_duplicate_activity(
    client: TestClient,
    valid_lead_payload: dict[str, object],
) -> None:
    lead_id = client.post("/api/leads", json=valid_lead_payload).json()["lead"]["id"]

    # Same as initial status ("new") -> no new activity.
    same_initial = client.patch(f"/api/leads/{lead_id}/status", json={"status": "new"})
    assert same_initial.status_code == 200
    assert same_initial.json()["changed"] is False
    assert len(same_initial.json()["lead"]["activities"]) == 1

    # Change to contacted -> 2 activities.
    first_change = client.patch(
        f"/api/leads/{lead_id}/status", json={"status": "contacted"}
    )
    assert first_change.status_code == 200
    assert first_change.json()["changed"] is True
    assert len(first_change.json()["lead"]["activities"]) == 2

    # Repeat contacted -> still 2 activities.
    repeat_change = client.patch(
        f"/api/leads/{lead_id}/status", json={"status": "contacted"}
    )
    assert repeat_change.status_code == 200
    assert repeat_change.json()["changed"] is False
    assert len(repeat_change.json()["lead"]["activities"]) == 2
