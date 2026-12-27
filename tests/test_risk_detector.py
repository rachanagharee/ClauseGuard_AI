"""Tests for rule-based contract risk detection."""

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker

import backend.risk_detector as risk_detector
from database.db import Base
from database.models import Clause, Contract, RiskFinding


@pytest.fixture
def test_engine(monkeypatch):
    """Provide an isolated in-memory database to the risk detector."""
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(bind=engine)
    test_session_factory = sessionmaker(bind=engine)
    monkeypatch.setattr(risk_detector, "SessionLocal", test_session_factory)

    yield engine

    engine.dispose()


def _create_contract(engine, clause_texts=None, preamble=None):
    """Save a contract and its clauses, returning the contract ID."""
    clause_texts = clause_texts or []
    with Session(engine) as session:
        contract = Contract(
            document_name="risk-review.pdf",
            document_type="pdf",
            preamble=preamble,
        )
        contract.clauses = [
            Clause(
                clause_index=index,
                section_number=str(index),
                heading="Section {}".format(index),
                text=text,
                document_order=index,
            )
            for index, text in enumerate(clause_texts, start=1)
        ]
        session.add(contract)
        session.commit()
        return contract.id


def _findings_for_contract(engine, contract_id):
    """Load a contract's findings using a separate test session."""
    with Session(engine) as session:
        return session.scalars(
            select(RiskFinding)
            .where(RiskFinding.contract_id == contract_id)
            .order_by(RiskFinding.id)
        ).all()


def _clauses_for_contract(engine, contract_id):
    """Load a contract's clauses in document order."""
    with Session(engine) as session:
        return session.scalars(
            select(Clause)
            .where(Clause.contract_id == contract_id)
            .order_by(Clause.document_order)
        ).all()


def test_detects_unlimited_liability_and_preserves_exact_evidence(test_engine):
    """An explicit unlimited-liability statement creates a clause finding."""
    evidence = "The Supplier's liability under this Agreement is unlimited."
    contract_id = _create_contract(test_engine, [evidence])

    findings = risk_detector.analyze_contract_risks(contract_id)
    liability_finding = next(
        finding for finding in findings
        if finding.risk_category == "Liability"
    )

    assert liability_finding.clause_id is not None
    assert liability_finding.evidence == evidence
    assert liability_finding.severity == "High"
    assert liability_finding.status == "Open"


def test_detects_one_sided_termination_right(test_engine):
    """An explicit exclusive termination right creates a clause finding."""
    evidence = "Only the Customer may terminate this Agreement for convenience."
    contract_id = _create_contract(test_engine, [evidence])

    findings = risk_detector.analyze_contract_risks(contract_id)
    termination_finding = next(
        finding for finding in findings
        if finding.risk_category == "Termination"
    )

    assert termination_finding.evidence == evidence
    assert termination_finding.clause_id is not None


def test_flags_payment_obligation_without_a_deadline(test_engine):
    """A payment obligation without a recognized deadline is identified."""
    evidence = "The Customer shall pay all invoices."
    contract_id = _create_contract(test_engine, [evidence])

    findings = risk_detector.analyze_contract_risks(contract_id)
    payment_finding = next(
        finding for finding in findings
        if finding.risk_category == "Payment"
    )

    assert payment_finding.evidence == evidence
    assert payment_finding.clause_id is not None


def test_payment_deadline_in_another_clause_prevents_finding(test_engine):
    """A payment-linked deadline elsewhere in the contract is considered."""
    contract_id = _create_contract(
        test_engine,
        [
            "The Customer shall pay all invoices.",
            "All invoices are due within 30 days of receipt.",
        ],
    )

    findings = risk_detector.analyze_contract_risks(contract_id)

    assert not any(finding.risk_category == "Payment" for finding in findings)


def test_unrelated_date_does_not_hide_missing_payment_deadline(test_engine):
    """A date about services is not treated as a payment deadline."""
    contract_id = _create_contract(
        test_engine,
        [
            "The Customer shall pay all invoices.",
            "The services begin by January 15.",
        ],
    )

    findings = risk_detector.analyze_contract_risks(contract_id)

    assert any(finding.risk_category == "Payment" for finding in findings)


@pytest.mark.parametrize(
    "deadline_clause",
    [
        "Invoices are due within 30 days.",
        "Payment must be completed within 15 business days.",
        "The outstanding balance is payable upon receipt.",
    ],
)
def test_recognizes_payment_deadline_wording_in_another_clause(
    test_engine,
    deadline_clause,
):
    """Common payment-timing language elsewhere prevents a false finding."""
    contract_id = _create_contract(
        test_engine,
        [
            "The Customer shall pay the invoices.",
            deadline_clause,
        ],
    )

    findings = risk_detector.analyze_contract_risks(contract_id)

    assert not any(finding.risk_category == "Payment" for finding in findings)


def test_unrelated_service_deadline_does_not_hide_payment_finding(test_engine):
    """A non-payment 30-day deadline is not associated with invoice payment."""
    payment_obligation = "The Customer shall pay all invoices."
    contract_id = _create_contract(
        test_engine,
        [
            payment_obligation,
            "The Supplier shall deliver the materials within 30 days.",
        ],
    )

    findings = risk_detector.analyze_contract_risks(contract_id)
    payment_finding = next(
        finding for finding in findings
        if finding.risk_category == "Payment"
    )

    assert payment_finding.evidence == payment_obligation


def test_detects_explicitly_one_sided_indemnification(test_engine):
    """An expressly exclusive indemnity obligation creates a finding."""
    evidence = "Only the Supplier shall indemnify the Customer."
    contract_id = _create_contract(test_engine, [evidence])

    findings = risk_detector.analyze_contract_risks(contract_id)
    indemnity_finding = next(
        finding for finding in findings
        if finding.risk_category == "Indemnification"
    )

    assert indemnity_finding.evidence == evidence
    assert indemnity_finding.clause_id is not None


def test_flags_missing_confidentiality_obligation(test_engine):
    """A confidentiality reference without an obligation creates a review note."""
    contract_id = _create_contract(
        test_engine,
        ["Confidentiality is referenced in the draft."],
    )

    findings = risk_detector.analyze_contract_risks(contract_id)
    confidentiality_finding = next(
        finding for finding in findings
        if finding.risk_category == "Confidentiality"
    )

    assert confidentiality_finding.clause_id is None
    assert confidentiality_finding.evidence == (
        "Confidentiality is referenced in the draft."
    )
    assert "does not determine" in confidentiality_finding.risk_description


def test_flags_intellectual_property_without_clear_ownership(test_engine):
    """IP mentioned without an ownership allocation gets a clause finding."""
    evidence = "The project includes intellectual property and source code."
    contract_id = _create_contract(test_engine, [evidence])

    findings = risk_detector.analyze_contract_risks(contract_id)
    ip_finding = next(
        finding for finding in findings
        if finding.risk_category == "Intellectual Property"
    )

    assert ip_finding.evidence == evidence
    assert ip_finding.clause_id is not None


def test_ip_ownership_is_evaluated_per_clause(test_engine):
    """Clear ownership in one clause does not hide unclear ownership in another."""
    clear_clause = (
        "All intellectual property created under this Agreement is owned "
        "by the Supplier."
    )
    unclear_clause = (
        "Ownership of the intellectual property will be determined later."
    )
    contract_id = _create_contract(
        test_engine,
        [clear_clause, unclear_clause],
    )

    findings = risk_detector.analyze_contract_risks(contract_id)
    ip_findings = [
        finding for finding in findings
        if finding.risk_category == "Intellectual Property"
    ]
    clauses = _clauses_for_contract(test_engine, contract_id)

    assert len(ip_findings) == 1
    assert ip_findings[0].clause_id == clauses[1].id
    assert ip_findings[0].evidence == unclear_clause


@pytest.mark.parametrize(
    "clear_ownership_text",
    [
        "The Supplier retains all pre-existing intellectual property.",
        "The Customer owns all deliverables created under this Agreement.",
        "Each party retains ownership of its background intellectual property.",
    ],
)
def test_clear_ip_ownership_wording_is_not_flagged(
    test_engine,
    clear_ownership_text,
):
    """Explicit retention or ownership wording does not create an IP risk."""
    contract_id = _create_contract(test_engine, [clear_ownership_text])

    findings = risk_detector.analyze_contract_risks(contract_id)

    assert not any(
        finding.risk_category == "Intellectual Property"
        for finding in findings
    )


def test_flags_missing_governing_law(test_engine):
    """A governing-law reference without a selection creates a review note."""
    contract_id = _create_contract(
        test_engine,
        ["The applicable law is mentioned but not selected."],
    )

    findings = risk_detector.analyze_contract_risks(contract_id)
    governing_law_finding = next(
        finding for finding in findings
        if finding.risk_category == "Governing Law"
    )

    assert governing_law_finding.clause_id is None
    assert governing_law_finding.evidence == (
        "The applicable law is mentioned but not selected."
    )
    assert "not detected" in governing_law_finding.risk_description


def test_flags_missing_dispute_resolution(test_engine):
    """A dispute-resolution reference without a process creates a review note."""
    contract_id = _create_contract(
        test_engine,
        ["The draft refers to dispute resolution but states no process."],
    )

    findings = risk_detector.analyze_contract_risks(contract_id)
    dispute_finding = next(
        finding for finding in findings
        if finding.risk_category == "Dispute Resolution"
    )

    assert dispute_finding.clause_id is None
    assert dispute_finding.evidence == (
        "The draft refers to dispute resolution but states no process."
    )
    assert "does not determine" in dispute_finding.risk_description


def test_flags_missing_contract_duration(test_engine):
    """An unclear duration reference creates a cautious review note."""
    contract_id = _create_contract(
        test_engine,
        ["The term of this Agreement is not specified."],
    )

    findings = risk_detector.analyze_contract_risks(contract_id)

    duration_finding = next(
        finding for finding in findings
        if finding.risk_category == "Contract Duration"
    )
    assert duration_finding.clause_id is None
    assert duration_finding.evidence == (
        "The term of this Agreement is not specified."
    )
    assert "does not determine" in duration_finding.risk_description


def test_omits_missing_provision_notes_without_topic_context(test_engine):
    """Generic contracts are not flagged for all four absent topics."""
    contract_id = _create_contract(
        test_engine,
        ["The parties will cooperate to deliver the requested services."],
    )

    findings = risk_detector.analyze_contract_risks(contract_id)

    missing_provision_categories = {
        "Confidentiality",
        "Governing Law",
        "Dispute Resolution",
        "Contract Duration",
    }
    assert not any(
        finding.risk_category in missing_provision_categories
        for finding in findings
    )


def test_returns_no_findings_for_contract_with_clear_provisions(test_engine):
    """A contract meeting the defined rules is not flagged."""
    contract_text = (
        "Each party's aggregate liability shall not exceed the fees paid "
        "during the prior year. Either party may terminate this Agreement "
        "upon 30 days' written notice. The Customer shall pay each invoice "
        "within 30 days. Each party shall indemnify the other party against "
        "third-party claims caused by its breach. Each party shall keep "
        "Confidential Information confidential. All intellectual property "
        "created under this Agreement is owned by the Supplier. This "
        "Agreement is governed by the laws of New York. Any disputes shall "
        "be resolved by binding arbitration. The term of this Agreement is "
        "one year and expires on its anniversary."
    )
    contract_id = _create_contract(test_engine, [contract_text])

    findings = risk_detector.analyze_contract_risks(contract_id)

    assert findings == []
    assert _findings_for_contract(test_engine, contract_id) == []


def test_nonexistent_contract_id_raises_value_error(test_engine):
    """A missing contract is reported instead of silently ignored."""
    with pytest.raises(ValueError, match="does not exist"):
        risk_detector.analyze_contract_risks(9999)


def test_reanalysis_does_not_create_duplicate_findings(test_engine):
    """Running the analyzer twice reuses existing matching findings."""
    contract_id = _create_contract(
        test_engine,
        ["Only the Customer may terminate this Agreement."],
    )

    first_run = risk_detector.analyze_contract_risks(contract_id)
    second_run = risk_detector.analyze_contract_risks(contract_id)

    assert [finding.id for finding in second_run] == [
        finding.id for finding in first_run
    ]
    assert len(_findings_for_contract(test_engine, contract_id)) == len(first_run)


def test_reanalysis_preserves_accepted_and_resolved_findings(test_engine):
    """Existing review statuses are not reset during re-analysis."""
    contract_id = _create_contract(
        test_engine,
        [
            "Only the Customer may terminate this Agreement.",
            "Ownership of the intellectual property will be determined later.",
        ],
    )

    initial_findings = risk_detector.analyze_contract_risks(contract_id)
    termination_finding = next(
        finding for finding in initial_findings
        if finding.risk_category == "Termination"
    )
    another_finding = next(
        finding for finding in initial_findings
        if finding.risk_category == "Intellectual Property"
    )
    with Session(test_engine) as session:
        session.get(RiskFinding, termination_finding.id).status = "Accepted"
        session.get(RiskFinding, another_finding.id).status = "Resolved"
        session.commit()

    risk_detector.analyze_contract_risks(contract_id)

    saved = _findings_for_contract(test_engine, contract_id)
    status_by_id = {finding.id: finding.status for finding in saved}
    assert status_by_id[termination_finding.id] == "Accepted"
    assert status_by_id[another_finding.id] == "Resolved"
