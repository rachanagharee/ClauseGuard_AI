"""Tests for the ClauseGuard AI risk analysis API."""

from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient

from main import app


@pytest.fixture
def client():
    """Create a test client for the FastAPI application."""
    return TestClient(app)


def _mock_finding():
    """Build a finding with all fields required by the response schema."""
    return SimpleNamespace(
        id=17,
        contract_id=42,
        clause_id=8,
        risk_category="Liability",
        severity="High",
        risk_title="Potentially uncapped liability",
        risk_description="The clause appears to leave liability uncapped.",
        evidence="The Supplier's liability is unlimited.",
        reason="The clause uses unlimited-liability wording.",
        suggested_action="Review whether a liability cap is intended.",
        confidence=0.9,
        status="Open",
        created_at=datetime(2026, 1, 2, 12, 30, tzinfo=timezone.utc),
    )


def test_health_endpoint_returns_healthy_status(client):
    """The health endpoint reports that the application is healthy."""
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "healthy",
        "application": "ClauseGuard AI",
    }


def test_analyze_contract_returns_risk_findings(client, monkeypatch):
    """Successful analysis returns a count and serialized finding details."""
    finding = _mock_finding()
    analyze_mock = Mock(return_value=[finding])
    monkeypatch.setattr(
        "backend.api_routes.analyze_contract_risks",
        analyze_mock,
    )

    response = client.post("/api/contracts/42/analyze")

    assert response.status_code == 200
    assert response.json() == {
        "contract_id": 42,
        "total_risks": 1,
        "findings": [
            {
                "id": 17,
                "contract_id": 42,
                "clause_id": 8,
                "risk_category": "Liability",
                "severity": "High",
                "risk_title": "Potentially uncapped liability",
                "risk_description": (
                    "The clause appears to leave liability uncapped."
                ),
                "evidence": "The Supplier's liability is unlimited.",
                "reason": "The clause uses unlimited-liability wording.",
                "suggested_action": "Review whether a liability cap is intended.",
                "confidence": 0.9,
                "status": "Open",
                "created_at": "2026-01-02T12:30:00Z",
            }
        ],
    }
    analyze_mock.assert_called_once_with(42)


def test_missing_contract_returns_not_found(client, monkeypatch):
    """A detector ValueError is returned as an HTTP 404."""
    analyze_mock = Mock(
        side_effect=ValueError("Contract with ID 999 does not exist.")
    )
    monkeypatch.setattr(
        "backend.api_routes.analyze_contract_risks",
        analyze_mock,
    )

    response = client.post("/api/contracts/999/analyze")

    assert response.status_code == 404
    assert response.json() == {
        "detail": "Contract with ID 999 does not exist."
    }
    analyze_mock.assert_called_once_with(999)


def test_non_integer_contract_id_returns_unprocessable_entity(client):
    """FastAPI rejects a path value that is not an integer."""
    response = client.post("/api/contracts/not-an-integer/analyze")

    assert response.status_code == 422
