"""Tests for the ClauseGuard AI risk analysis API."""

from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError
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


def test_update_risk_status_only(client, risk_database):
    """Updating status leaves the suggested action unchanged."""
    response = client.patch(
        "/api/risks/17",
        json={"status": "Accepted"},
    )

    assert response.status_code == 200
    result = response.json()
    assert result["id"] == 17
    assert result["status"] == "Accepted"
    assert result["suggested_action"] is None


def test_update_risk_suggested_action_only(client, risk_database):
    """Updating suggested action leaves the status unchanged."""
    response = client.patch(
        "/api/risks/17",
        json={"suggested_action": "Review the liability cap."},
    )

    assert response.status_code == 200
    result = response.json()
    assert result["id"] == 17
    assert result["status"] == "Open"
    assert result["suggested_action"] == "Review the liability cap."


def test_update_risk_status_and_suggested_action_together(client, risk_database):
    """Both editable fields can be changed in one request."""
    response = client.patch(
        "/api/risks/17",
        json={
            "status": "Accepted",
            "suggested_action": "Discuss a liability cap.",
        },
    )

    assert response.status_code == 200
    result = response.json()
    assert result["status"] == "Accepted"
    assert result["suggested_action"] == "Discuss a liability cap."


def test_update_risk_can_clear_suggested_action(client, risk_database):
    """A null suggested action clears the optional field."""
    initial_response = client.patch(
        "/api/risks/17",
        json={"suggested_action": "Existing action."},
    )
    assert initial_response.status_code == 200

    response = client.patch(
        "/api/risks/17",
        json={"suggested_action": None},
    )

    assert response.status_code == 200
    assert response.json()["suggested_action"] is None


def test_update_risk_reopens_resolved_finding(client, risk_database):
    """A resolved finding can be changed back to Open."""
    response = client.patch(
        "/api/risks/19",
        json={"status": "Open"},
    )

    assert response.status_code == 200
    assert response.json()["status"] == "Open"


def test_update_risk_returns_not_found_for_missing_id(client, risk_database):
    """Updating an unknown risk ID returns 404."""
    response = client.patch(
        "/api/risks/999",
        json={"status": "Accepted"},
    )

    assert response.status_code == 404
    assert response.json() == {
        "detail": "Risk finding with ID 999 does not exist."
    }


def test_update_risk_rejects_invalid_status(client, risk_database):
    """Status values outside the supported set return 422."""
    response = client.patch(
        "/api/risks/17",
        json={"status": "Closed"},
    )

    assert response.status_code == 422


def test_update_risk_rejects_null_status(client, risk_database):
    """Status cannot be cleared with null."""
    response = client.patch(
        "/api/risks/17",
        json={"status": None},
    )

    assert response.status_code == 422


@pytest.mark.parametrize(
    ("field", "value", "expected"),
    [
        ("risk_title", "Client-edited title", "High risk"),
        (
            "risk_description",
            "Client-edited description",
            "High severity finding.",
        ),
        ("severity", "Low", "High"),
        ("confidence", 0.1, None),
        ("evidence", "Client-edited evidence", None),
        ("reason", "Client-edited reason", "A reason."),
    ],
)
def test_update_risk_rejects_unexpected_ai_generated_fields(
    client,
    risk_database,
    field,
    value,
    expected,
):
    """AI-generated fields cannot be included in an update request."""
    updates = {"status": "Accepted", field: value}
    response = client.patch(
        "/api/risks/17",
        json=updates,
    )

    assert response.status_code == 422

    unchanged_response = client.get("/api/contracts/42/risks")
    unchanged = next(
        finding
        for finding in unchanged_response.json()["findings"]
        if finding["id"] == 17
    )
    assert unchanged[field] == expected
    assert unchanged["status"] == "Open"


def test_update_risk_rejects_empty_patch(client, risk_database):
    """A PATCH request must include at least one editable field."""
    response = client.patch("/api/risks/17", json={})

    assert response.status_code == 422


def test_update_risk_rejects_non_integer_id(client):
    """FastAPI rejects a non-integer risk ID in the path."""
    response = client.patch(
        "/api/risks/not-an-integer",
        json={"status": "Accepted"},
    )

    assert response.status_code == 422


def test_update_risk_records_status_change_and_actor_timestamp(
    client,
    risk_database,
):
    """A changed status creates an audit entry with actor and UTC time."""
    before_update = datetime.now(timezone.utc)
    response = client.patch(
        "/api/risks/17",
        json={"status": "Accepted"},
        headers={"X-Actor-ID": "reviewer-42"},
    )
    after_update = datetime.now(timezone.utc)

    assert response.status_code == 200
    history_response = client.get("/api/risks/17/history")

    assert history_response.status_code == 200
    result = history_response.json()
    assert result["risk_id"] == 17
    assert result["total_changes"] == 1
    entry = result["history"][0]
    assert entry["previous_status"] == "Open"
    assert entry["new_status"] == "Accepted"
    assert entry["previous_suggested_action"] is None
    assert entry["new_suggested_action"] is None
    assert entry["actor_id"] == "reviewer-42"

    changed_at = datetime.fromisoformat(
        entry["changed_at"].replace("Z", "+00:00")
    )
    assert changed_at.tzinfo == timezone.utc
    assert before_update <= changed_at <= after_update


def test_update_risk_records_suggested_action_only(client, risk_database):
    """An action-only update preserves status in the audit snapshot."""
    response = client.patch(
        "/api/risks/17",
        json={"suggested_action": "Review the liability cap."},
    )

    assert response.status_code == 200
    entry = client.get("/api/risks/17/history").json()["history"][0]
    assert entry["previous_status"] == "Open"
    assert entry["new_status"] == "Open"
    assert entry["previous_suggested_action"] is None
    assert entry["new_suggested_action"] == "Review the liability cap."
    assert entry["actor_id"] == "anonymous"


def test_update_risk_records_both_changed_fields_in_one_entry(
    client,
    risk_database,
):
    """Changing both editable fields creates one complete audit snapshot."""
    response = client.patch(
        "/api/risks/17",
        json={
            "status": "Accepted",
            "suggested_action": "Review the liability cap.",
        },
    )

    assert response.status_code == 200
    result = client.get("/api/risks/17/history").json()
    assert result["total_changes"] == 1
    assert result["history"][0]["previous_status"] == "Open"
    assert result["history"][0]["new_status"] == "Accepted"
    assert result["history"][0]["previous_suggested_action"] is None
    assert (
        result["history"][0]["new_suggested_action"]
        == "Review the liability cap."
    )


def test_no_op_risk_update_does_not_create_history(client, risk_database):
    """Submitting the existing values does not append an audit entry."""
    response = client.patch(
        "/api/risks/17",
        json={"status": "Open", "suggested_action": None},
    )

    assert response.status_code == 200
    history = client.get("/api/risks/17/history").json()
    assert history == {
        "risk_id": 17,
        "total_changes": 0,
        "history": [],
    }


def test_failed_audit_insert_rolls_back_risk_update(client, risk_database):
    """A failed audit insert leaves the risk's original status unchanged."""
    with risk_database() as session:
        session.execute(
            text(
                """
                CREATE TRIGGER reject_risk_history_insert
                BEFORE INSERT ON risk_finding_history
                BEGIN
                    SELECT RAISE(ABORT, 'audit insert failed');
                END
                """
            )
        )
        session.commit()

    with pytest.raises(IntegrityError):
        client.patch(
            "/api/risks/17",
            json={"status": "Accepted"},
        )

    with risk_database() as session:
        finding = session.get(RiskFinding, 17)
        assert finding.status == "Open"
        assert finding.history_records == []


def test_multiple_risk_updates_preserve_chronological_history(
    client,
    risk_database,
):
    """Every actual update is retained and returned in chronological order."""
    first_update = client.patch(
        "/api/risks/17",
        json={"status": "Accepted"},
        headers={"X-Actor-ID": "first-reviewer"},
    )
    second_update = client.patch(
        "/api/risks/17",
        json={"suggested_action": "Review clause 4."},
        headers={"X-Actor-ID": "second-reviewer"},
    )
    third_update = client.patch(
        "/api/risks/17",
        json={"status": "Resolved"},
        headers={"X-Actor-ID": "third-reviewer"},
    )

    assert [
        first_update.status_code,
        second_update.status_code,
        third_update.status_code,
    ] == [200, 200, 200]

    result = client.get("/api/risks/17/history").json()
    assert result["total_changes"] == 3
    assert [entry["new_status"] for entry in result["history"]] == [
        "Accepted",
        "Accepted",
        "Resolved",
    ]
    assert [
        entry["new_suggested_action"] for entry in result["history"]
    ] == [
        None,
        "Review clause 4.",
        "Review clause 4.",
    ]
    assert [entry["previous_status"] for entry in result["history"]] == [
        "Open",
        "Accepted",
        "Accepted",
    ]
    assert [
        entry["previous_suggested_action"] for entry in result["history"]
    ] == [
        None,
        None,
        "Review clause 4.",
    ]
    assert [entry["actor_id"] for entry in result["history"]] == [
        "first-reviewer",
        "second-reviewer",
        "third-reviewer",
    ]
    assert [
        entry["id"] for entry in result["history"]
    ] == sorted(entry["id"] for entry in result["history"])
    changed_at_values = [
        datetime.fromisoformat(entry["changed_at"].replace("Z", "+00:00"))
        for entry in result["history"]
    ]
    assert changed_at_values == sorted(changed_at_values)


def test_risk_history_returns_not_found_for_missing_risk(
    client,
    risk_database,
):
    """History retrieval for an unknown risk ID returns 404."""
    response = client.get("/api/risks/999/history")

    assert response.status_code == 404
    assert response.json() == {
        "detail": "Risk finding with ID 999 does not exist."
    }
