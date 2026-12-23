"""Health check and HTML page smoke tests."""

from __future__ import annotations

from fastapi.testclient import TestClient


def test_health_returns_200(client: TestClient) -> None:
    response = client.get("/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["database"] == "ok"
    assert body["notification_mode"] == "console"


def test_public_enquiry_and_dashboard_pages_render(client: TestClient) -> None:
    home = client.get("/")
    assert home.status_code == 200
    assert "How can we help with your HVAC needs?" in home.text
    assert "Northstar Heating &amp; Air" in home.text or "Northstar Heating & Air" in home.text
    assert "LeadFlow AI" in home.text

    dashboard = client.get("/dashboard")
    assert dashboard.status_code == 200
    assert "Demo mode" in dashboard.text
    assert "no authentication; do not expose publicly" in dashboard.text
