"""Tests for DOCX and PDF ingestion into an isolated SQLite database."""

from unittest.mock import Mock

import pytest
import pymupdf
from docx import Document
from sqlalchemy import create_engine, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

import backend.contract_ingestion as contract_ingestion
from database.db import Base
from database.models import Clause, Contract


@pytest.fixture
def test_engine(monkeypatch):
    """Create a fresh in-memory database and use it for contract ingestion."""
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(bind=engine)
    test_session_factory = sessionmaker(bind=engine)

    # The ingestion function will use this test factory instead of the app DB.
    monkeypatch.setattr(
        contract_ingestion,
        "SessionLocal",
        test_session_factory,
    )

    yield engine

    engine.dispose()


def _create_docx(docx_path, paragraphs):
    """Create a real DOCX file containing the supplied paragraphs."""
    document = Document()
    for paragraph in paragraphs:
        document.add_paragraph(paragraph)
    document.save(docx_path)
    return docx_path


def _create_text_pdf(pdf_path, page_texts):
    """Create a real PDF with the supplied text on each page."""
    pdf = pymupdf.open()
    try:
        for page_text in page_texts:
            page = pdf.new_page()
            if page_text:
                page.insert_text((72, 72), page_text)
        pdf.save(str(pdf_path))
    finally:
        pdf.close()

    return pdf_path


def test_ingests_docx_with_preamble_and_multiple_clauses(tmp_path, test_engine):
    """Preamble, document metadata, clauses, and their order are saved."""
    docx_path = tmp_path / "agreement.DOCX"
    document = Document()
    document.add_paragraph("This agreement is made by the parties.")
    document.add_paragraph("1. PAYMENT TERMS")
    document.add_paragraph("Payment is due within 30 days.")

    # Include a table to check that its text is combined in document order.
    table = document.add_table(rows=1, cols=2)
    table.cell(0, 0).text = "Payment method"
    table.cell(0, 1).text = "Bank transfer"

    document.add_paragraph("2. TERMINATION")
    document.add_paragraph("Either party may terminate with written notice.")
    document.save(docx_path)

    contract_id = contract_ingestion.ingest_contract(docx_path)

    with Session(test_engine) as session:
        contract = session.get(Contract, contract_id)

        assert contract is not None
        assert contract.document_name == "agreement.DOCX"
        assert contract.document_type == "docx"
        assert contract.source_type == "docx"
        assert contract.preamble == "This agreement is made by the parties."

        clauses = contract.clauses
        assert [clause.clause_index for clause in clauses] == [1, 2]
        assert [clause.section_number for clause in clauses] == ["1", "2"]
        assert [clause.heading for clause in clauses] == [
            "PAYMENT TERMS",
            "TERMINATION",
        ]
        assert [clause.document_order for clause in clauses] == [1, 2]
        assert clauses[0].text == (
            "Payment is due within 30 days.\n\n"
            "Payment method | Bank transfer"
        )
        assert clauses[1].text == "Either party may terminate with written notice."

        for clause in clauses:
            assert clause.contract_id == contract.id
            assert clause.contract.id == contract.id
            assert clause.page_number is None


def test_ingests_docx_without_a_preamble(tmp_path, test_engine):
    """A document starting with a numbered heading stores no preamble."""
    docx_path = _create_docx(
        tmp_path / "no-preamble.docx",
        ["1. PAYMENT TERMS", "Payment is due."],
    )

    contract_id = contract_ingestion.ingest_contract(docx_path)

    with Session(test_engine) as session:
        contract = session.get(Contract, contract_id)

        assert contract is not None
        assert contract.preamble is None
        assert len(contract.clauses) == 1
        assert contract.clauses[0].heading == "PAYMENT TERMS"


def test_ingests_empty_docx_safely(tmp_path, test_engine):
    """An empty DOCX creates a contract with no preamble or clauses."""
    docx_path = tmp_path / "empty.docx"
    Document().save(docx_path)

    contract_id = contract_ingestion.ingest_contract(docx_path)

    with Session(test_engine) as session:
        contract = session.get(Contract, contract_id)

        assert contract is not None
        assert contract.preamble is None
        assert contract.clauses == []


@pytest.mark.parametrize("file_path", ["", " \t\n"])
def test_empty_or_whitespace_path_raises_value_error(file_path, test_engine):
    """An empty or whitespace-only path is rejected clearly."""
    with pytest.raises(ValueError, match="empty or whitespace-only"):
        contract_ingestion.ingest_contract(file_path)


@pytest.mark.parametrize("file_path", [None, 123, object()])
def test_invalid_path_type_raises_type_error(file_path, test_engine):
    """Values that are not valid string paths raise TypeError."""
    with pytest.raises(TypeError, match="string or path-like object"):
        contract_ingestion.ingest_contract(file_path)


def test_missing_docx_path_raises_file_not_found_error(tmp_path, test_engine):
    """A nonexistent DOCX path raises FileNotFoundError."""
    missing_path = tmp_path / "missing.docx"

    with pytest.raises(FileNotFoundError, match="Contract file not found"):
        contract_ingestion.ingest_contract(missing_path)


def test_directory_path_raises_is_a_directory_error(tmp_path, test_engine):
    """A directory cannot be used as a contract file."""
    with pytest.raises(IsADirectoryError, match="path is a directory"):
        contract_ingestion.ingest_contract(tmp_path)


def test_unsupported_file_extension_raises_value_error(tmp_path, test_engine):
    """An existing file with an unsupported extension is rejected."""
    unsupported_path = tmp_path / "agreement.txt"
    unsupported_path.write_text("Not a supported contract file.", encoding="utf-8")

    with pytest.raises(
        ValueError,
        match="only .docx and .pdf files are supported",
    ):
        contract_ingestion.ingest_contract(unsupported_path)


def test_failed_clause_insert_rolls_back_contract_and_clauses(
    tmp_path,
    test_engine,
):
    """A clause insert failure leaves no partial database records."""
    docx_path = _create_docx(
        tmp_path / "rollback.docx",
        ["1. PAYMENT TERMS", "Payment is due."],
    )

    # Fail when SQLAlchemy tries to insert a clause after inserting its contract.
    with test_engine.begin() as connection:
        connection.exec_driver_sql(
            "CREATE TRIGGER fail_clause_insert "
            "BEFORE INSERT ON clauses "
            "BEGIN "
            "SELECT RAISE(ABORT, 'forced clause insert failure'); "
            "END;"
        )

    with pytest.raises(IntegrityError):
        contract_ingestion.ingest_contract(docx_path)

    with Session(test_engine) as session:
        assert session.scalars(select(Contract)).all() == []
        assert session.scalars(select(Clause)).all() == []


def test_ingests_digital_pdf_with_preamble_and_multiple_clauses(
    tmp_path,
    test_engine,
    monkeypatch,
):
    """Native text is saved for every page without calling OCR."""
    ocr_mock = Mock()
    monkeypatch.setattr(
        contract_ingestion,
        "extract_text_from_scanned_pdf",
        ocr_mock,
    )
    pdf_path = tmp_path / "agreement.pdf"
    _create_text_pdf(
        pdf_path,
        [
            "This agreement is made by the parties.\n"
            "1. PAYMENT TERMS\n"
            "Payment is due within 30 days.",
            "2. TERMINATION\n"
            "Either party may terminate with written notice.",
        ],
    )

    contract_id = contract_ingestion.ingest_contract(pdf_path)

    ocr_mock.assert_not_called()

    with Session(test_engine) as session:
        contract = session.get(Contract, contract_id)

        assert contract is not None
        assert contract.document_name == "agreement.pdf"
        assert contract.document_type == "pdf"
        assert contract.source_type == "digital_pdf"
        assert contract.preamble == "This agreement is made by the parties."

        clauses = contract.clauses
        assert [clause.clause_index for clause in clauses] == [1, 2]
        assert [clause.section_number for clause in clauses] == ["1", "2"]
        assert [clause.heading for clause in clauses] == [
            "PAYMENT TERMS",
            "TERMINATION",
        ]
        assert [clause.document_order for clause in clauses] == [1, 2]
        assert [clause.text for clause in clauses] == [
            "Payment is due within 30 days.",
            "Either party may terminate with written notice.",
        ]

        for clause in clauses:
            assert clause.contract_id == contract.id
            assert clause.contract.id == contract.id
            assert clause.page_number is None


def test_pdf_without_extractable_text_raises_value_error_without_saving(
    tmp_path,
    test_engine,
    monkeypatch,
):
    """A PDF still empty after OCR raises an error and saves no records."""
    ocr_mock = Mock(return_value=[{"page_number": 1, "text": ""}])
    monkeypatch.setattr(
        contract_ingestion,
        "extract_text_from_scanned_pdf",
        ocr_mock,
    )
    pdf_path = tmp_path / "scanned.pdf"
    _create_text_pdf(pdf_path, [""])

    with pytest.raises(
        ValueError,
        match="No usable text could be extracted.*OCR",
    ):
        contract_ingestion.ingest_contract(pdf_path)

    ocr_mock.assert_called_once_with(pdf_path)

    with Session(test_engine) as session:
        assert session.scalars(select(Contract)).all() == []
        assert session.scalars(select(Clause)).all() == []


def test_ingests_uppercase_pdf_extension(tmp_path, test_engine, monkeypatch):
    """A PDF file with an uppercase extension is accepted."""
    ocr_mock = Mock()
    monkeypatch.setattr(
        contract_ingestion,
        "extract_text_from_scanned_pdf",
        ocr_mock,
    )
    pdf_path = tmp_path / "uppercase.PDF"
    _create_text_pdf(
        pdf_path,
        ["1. PAYMENT TERMS\nPayment is due."],
    )

    contract_id = contract_ingestion.ingest_contract(pdf_path)

    ocr_mock.assert_not_called()

    with Session(test_engine) as session:
        contract = session.get(Contract, contract_id)

        assert contract is not None
        assert contract.document_name == "uppercase.PDF"
        assert contract.document_type == "pdf"
        assert contract.source_type == "digital_pdf"
        assert [clause.heading for clause in contract.clauses] == [
            "PAYMENT TERMS"
        ]


def test_ingests_fully_scanned_pdf_using_ocr_once(
    tmp_path,
    test_engine,
    monkeypatch,
):
    """OCR text is saved when every page has empty native text."""
    ocr_pages = [
        {
            "page_number": 1,
            "text": (
                "Scanned introductory text.\n"
                "1. PAYMENT TERMS\n"
                "Payment is due."
            ),
        },
        {
            "page_number": 2,
            "text": (
                "2. TERMINATION\n"
                "Either party may terminate."
            ),
        },
    ]
    ocr_mock = Mock(return_value=ocr_pages)
    monkeypatch.setattr(
        contract_ingestion,
        "extract_text_from_scanned_pdf",
        ocr_mock,
    )
    pdf_path = tmp_path / "scanned-multiple-pages.pdf"
    _create_text_pdf(pdf_path, ["", ""])

    contract_id = contract_ingestion.ingest_contract(pdf_path)

    ocr_mock.assert_called_once_with(pdf_path)

    with Session(test_engine) as session:
        contract = session.get(Contract, contract_id)

        assert contract is not None
        assert contract.source_type == "scanned_pdf"
        assert contract.preamble == "Scanned introductory text."
        assert [clause.heading for clause in contract.clauses] == [
            "PAYMENT TERMS",
            "TERMINATION",
        ]
        assert [clause.text for clause in contract.clauses] == [
            "Payment is due.",
            "Either party may terminate.",
        ]


def test_mixed_pdf_uses_native_and_ocr_text_in_page_order(
    tmp_path,
    test_engine,
    monkeypatch,
):
    """Native text wins on page one and OCR fills page two."""
    ocr_mock = Mock(
        return_value=[
            {
                "page_number": 1,
                "text": "OCR version of page one that must not replace native text.",
            },
            {
                "page_number": 2,
                "text": "2. TERMINATION\nOCR text for page two.",
            },
        ]
    )
    monkeypatch.setattr(
        contract_ingestion,
        "extract_text_from_scanned_pdf",
        ocr_mock,
    )
    pdf_path = tmp_path / "mixed.pdf"
    _create_text_pdf(
        pdf_path,
        [
            "Digital preamble.\n"
            "1. PAYMENT TERMS\n"
            "Native text from page one.",
            "",
        ],
    )

    contract_id = contract_ingestion.ingest_contract(pdf_path)

    ocr_mock.assert_called_once_with(pdf_path)

    with Session(test_engine) as session:
        contract = session.get(Contract, contract_id)

        assert contract is not None
        assert contract.source_type == "scanned_pdf"
        assert contract.preamble == "Digital preamble."
        assert [clause.heading for clause in contract.clauses] == [
            "PAYMENT TERMS",
            "TERMINATION",
        ]
        assert [clause.text for clause in contract.clauses] == [
            "Native text from page one.",
            "OCR text for page two.",
        ]
        assert [clause.document_order for clause in contract.clauses] == [1, 2]
        assert all(clause.page_number is None for clause in contract.clauses)
        assert all(
            clause.contract_id == contract.id for clause in contract.clauses
        )


def test_ocr_page_number_mismatch_raises_error_without_saving(
    tmp_path,
    test_engine,
    monkeypatch,
):
    """OCR output with unexpected page numbers is rejected safely."""
    ocr_mock = Mock(
        return_value=[
            {"page_number": 1, "text": "OCR page one."},
            {"page_number": 3, "text": "Unexpected OCR page."},
        ]
    )
    monkeypatch.setattr(
        contract_ingestion,
        "extract_text_from_scanned_pdf",
        ocr_mock,
    )
    pdf_path = tmp_path / "mismatched-pages.pdf"
    _create_text_pdf(pdf_path, ["", ""])

    with pytest.raises(
        ValueError,
        match="OCR page numbers do not match native PDF page numbers",
    ):
        contract_ingestion.ingest_contract(pdf_path)

    ocr_mock.assert_called_once_with(pdf_path)

    with Session(test_engine) as session:
        assert session.scalars(select(Contract)).all() == []
        assert session.scalars(select(Clause)).all() == []


def test_duplicate_ocr_page_numbers_are_rejected_without_saving(
    tmp_path,
    test_engine,
    monkeypatch,
):
    """Duplicate OCR page numbers cannot be associated with PDF pages."""
    ocr_mock = Mock(
        return_value=[
            {"page_number": 1, "text": "First OCR result."},
            {"page_number": 1, "text": "Duplicate OCR result."},
        ]
    )
    monkeypatch.setattr(
        contract_ingestion,
        "extract_text_from_scanned_pdf",
        ocr_mock,
    )
    pdf_path = tmp_path / "duplicate-ocr-pages.pdf"
    _create_text_pdf(pdf_path, [""])

    with pytest.raises(ValueError, match="OCR returned duplicate page numbers"):
        contract_ingestion.ingest_contract(pdf_path)

    ocr_mock.assert_called_once_with(pdf_path)

    with Session(test_engine) as session:
        assert session.scalars(select(Contract)).all() == []
        assert session.scalars(select(Clause)).all() == []
