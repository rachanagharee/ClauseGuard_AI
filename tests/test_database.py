"""Tests for the SQLAlchemy contract and clause models."""

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

from database.db import Base
from database.models import Clause, Contract


@pytest.fixture
def session():
    """Provide a fresh in-memory database session for each test."""
    # This engine exists only for the current test and does not use the app DB.
    test_engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(bind=test_engine)
    TestSession = sessionmaker(bind=test_engine)

    with TestSession() as test_session:
        yield test_session

    test_engine.dispose()


def test_contract_can_be_created(session):
    """A contract can be saved with its required document details."""
    contract = Contract(
        document_name="agreement.pdf",
        document_type="pdf",
    )
    session.add(contract)
    session.commit()

    assert contract.id is not None
    assert contract.document_name == "agreement.pdf"
    assert contract.document_type == "pdf"


def test_multiple_clauses_can_belong_to_one_contract(session):
    """Multiple clause records can reference the same contract."""
    contract = Contract(
        document_name="agreement.pdf",
        document_type="pdf",
    )
    session.add(contract)
    session.flush()

    first_clause = Clause(
        contract_id=contract.id,
        clause_index=1,
        text="Payment is due.",
        document_order=1,
    )
    second_clause = Clause(
        contract_id=contract.id,
        clause_index=2,
        text="Either party may terminate.",
        document_order=2,
    )
    session.add_all([first_clause, second_clause])
    session.commit()

    assert first_clause.contract_id == contract.id
    assert second_clause.contract_id == contract.id
    assert first_clause.id != second_clause.id


def test_contract_clauses_relationship_returns_associated_clauses(session):
    """The contract relationship returns its clauses in document order."""
    contract = Contract(
        document_name="agreement.pdf",
        document_type="pdf",
        clauses=[
            Clause(
                clause_index=2,
                text="Second clause.",
                document_order=2,
            ),
            Clause(
                clause_index=1,
                text="First clause.",
                document_order=1,
            ),
        ],
    )
    session.add(contract)
    session.commit()
    session.expire(contract, ["clauses"])

    assert [clause.text for clause in contract.clauses] == [
        "First clause.",
        "Second clause.",
    ]


def test_clause_contract_relationship_points_to_owning_contract(session):
    """Each clause's contract relationship points to its contract."""
    contract = Contract(
        document_name="agreement.pdf",
        document_type="pdf",
    )
    clause = Clause(
        contract=contract,
        clause_index=1,
        text="Payment is due.",
        document_order=1,
    )
    session.add(clause)
    session.commit()
    session.expire(clause, ["contract"])

    assert clause.contract.id == contract.id
    assert clause.contract.document_name == "agreement.pdf"


def test_optional_clause_fields_can_be_none(session):
    """Page number, heading, and section number may be left empty."""
    contract = Contract(
        document_name="agreement.docx",
        document_type="docx",
    )
    clause = Clause(
        contract=contract,
        clause_index=1,
        section_number=None,
        heading=None,
        text="Contract clause text.",
        page_number=None,
        document_order=1,
    )
    session.add(clause)
    session.commit()

    assert clause.page_number is None
    assert clause.heading is None
    assert clause.section_number is None


def test_invalid_document_type_is_rejected(session):
    """The database rejects document types other than PDF and DOCX."""
    contract = Contract(
        document_name="agreement.txt",
        document_type="txt",
    )
    session.add(contract)

    with pytest.raises(IntegrityError):
        session.commit()


def test_deleting_contract_deletes_its_clauses(session):
    """Deleting a contract also deletes its associated clause records."""
    contract = Contract(
        document_name="agreement.pdf",
        document_type="pdf",
        clauses=[
            Clause(
                clause_index=1,
                text="Payment is due.",
                document_order=1,
            ),
            Clause(
                clause_index=2,
                text="Either party may terminate.",
                document_order=2,
            ),
        ],
    )
    session.add(contract)
    session.commit()

    session.delete(contract)
    session.commit()

    remaining_clauses = session.scalars(select(Clause)).all()
    assert remaining_clauses == []


def test_contract_preamble_is_preserved_when_saved(session):
    """A preamble string is stored and retrieved from the database."""
    expected_preamble = "This agreement is made by the parties."
    contract = Contract(
        document_name="agreement.pdf",
        document_type="pdf",
        preamble=expected_preamble,
    )
    session.add(contract)
    session.commit()
    contract_id = contract.id

    session.expire_all()
    saved_contract = session.get(Contract, contract_id)

    assert saved_contract.preamble == expected_preamble


def test_contract_preamble_can_be_none(session):
    """A contract can be saved and retrieved with no preamble."""
    contract = Contract(
        document_name="agreement.pdf",
        document_type="pdf",
        preamble=None,
    )
    session.add(contract)
    session.commit()
    contract_id = contract.id

    session.expire_all()
    saved_contract = session.get(Contract, contract_id)

    assert saved_contract.preamble is None
