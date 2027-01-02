"""Tests for the ClauseGuard AI risk analysis API."""

from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from database.db import Base
from database.models import Contract, RiskFinding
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


@pytest.fixture
def risk_database(monkeypatch):
    """Replace the API session factory with an isolated in-memory database."""
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    test_session_local = sessionmaker(bind=engine)
    monkeypatch.setattr(
        "backend.api_routes.SessionLocal",
        test_session_local,
    )

    with test_session_local() as session:
        contract = Contract(
            id=42,
            document_name="agreement.pdf",
            document_type="pdf",
        )
        session.add(contract)
        session.add_all(
            [
                RiskFinding(
                    id=17,
                    contract_id=42,
                    risk_category="Liability",
                    severity="High",
                    risk_title="High risk",
                    risk_description="High severity finding.",
                    reason="A reason.",
                    status="Open",
                    created_at=datetime(2026, 1, 2, 12, 30, tzinfo=timezone.utc),
                ),
                RiskFinding(
                    id=18,
                    contract_id=42,
                    risk_category="Payment",
                    severity="Medium",
                    risk_title="Medium risk",
                    risk_description="Medium severity finding.",
                    reason="A reason.",
                    status="Accepted",
                    created_at=datetime(2026, 1, 2, 12, 30, tzinfo=timezone.utc),
                ),
                RiskFinding(
                    id=19,
                    contract_id=42,
                    risk_category="Termination",
                    severity="High",
                    risk_title="Resolved high risk",
                    risk_description="Resolved finding.",
                    reason="A reason.",
                    status="Resolved",
                    created_at=datetime(2026, 1, 1, 12, 30, tzinfo=timezone.utc),
                ),
            ]
        )
        session.commit()

    yield test_session_local
    engine.dispose()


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


def test_list_risks_returns_all_findings_in_requested_order(client, risk_database):
    """Saved findings are returned newest-first with ID as the tie-breaker."""
    response = client.get("/api/contracts/42/risks")

    assert response.status_code == 200
    result = response.json()
    assert result["contract_id"] == 42
    assert result["total_risks"] == 3
    assert [finding["id"] for finding in result["findings"]] == [18, 17, 19]


def test_list_risks_filters_by_severity(client, risk_database):
    """The severity filter only returns findings with that severity."""
    response = client.get("/api/contracts/42/risks?severity=High")

    assert response.status_code == 200
    result = response.json()
    assert result["total_risks"] == 2
    assert [finding["id"] for finding in result["findings"]] == [17, 19]


def test_list_risks_filters_by_status(client, risk_database):
    """The status filter only returns findings with that status."""
    response = client.get("/api/contracts/42/risks?status=Accepted")

    assert response.status_code == 200
    result = response.json()
    assert result["total_risks"] == 1
    assert [finding["id"] for finding in result["findings"]] == [18]


def test_list_risks_filters_by_severity_and_status(client, risk_database):
    """Both filters are applied to the saved findings."""
    response = client.get(
        "/api/contracts/42/risks?severity=High&status=Resolved"
    )

    assert response.status_code == 200
    result = response.json()
    assert result["total_risks"] == 1
    assert [finding["id"] for finding in result["findings"]] == [19]


def test_list_risks_returns_empty_findings_when_no_match(client, risk_database):
    """An existing contract with no matching findings returns an empty list."""
    response = client.get("/api/contracts/42/risks?severity=Critical")

    assert response.status_code == 200
    assert response.json() == {
        "contract_id": 42,
        "total_risks": 0,
        "findings": [],
    }


def test_list_risks_returns_not_found_for_missing_contract(
    client,
    risk_database,
):
    """Risk listing reports 404 when the requested contract does not exist."""
    response = client.get("/api/contracts/999/risks")

    assert response.status_code == 404
    assert response.json() == {
        "detail": "Contract with ID 999 does not exist."
    }


def test_list_risks_rejects_invalid_severity(client, risk_database):
    """FastAPI rejects severity values outside the supported set."""
    response = client.get("/api/contracts/42/risks?severity=Urgent")

    assert response.status_code == 422


def test_list_risks_rejects_invalid_status(client, risk_database):
    """FastAPI rejects status values outside the supported set."""
    response = client.get("/api/contracts/42/risks?status=Closed")

    assert response.status_code == 422


def test_list_risks_rejects_non_integer_contract_id(client):
    """FastAPI rejects a non-integer contract ID in the path."""
    response = client.get("/api/contracts/not-an-integer/risks")

    assert response.status_code == 422
