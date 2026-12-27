"""Ingest DOCX and digital PDF contracts and save their content."""

import os
from pathlib import Path

from backend.clause_extractor import extract_clauses
from backend.document_parser import extract_text_from_pdf
from backend.docx_parser import extract_text_from_docx
from backend.text_preprocessor import clean_extracted_text
from database.db import SessionLocal
from database.models import Clause, Contract


def ingest_contract(file_path: str | os.PathLike[str]) -> int:
    """Extract a DOCX or digital PDF, save it and its clauses, and return its ID."""
    # Convert strings and path-like values to a standard string path.
    try:
        path_string = os.fspath(file_path)
    except TypeError as exc:
        raise TypeError(
            "file_path must be a string or path-like object"
        ) from exc

    # This function accepts text paths, as specified by its type annotation.
    if not isinstance(path_string, str):
        raise TypeError("file_path must resolve to a string path")
    if not path_string.strip():
        raise ValueError("file_path must not be empty or whitespace-only")

    path = Path(path_string)

    # Check the path before asking a parser to open it.
    if not path.exists():
        raise FileNotFoundError("Contract file not found: {}".format(path))
    if path.is_dir():
        raise IsADirectoryError("Contract path is a directory: {}".format(path))
    if not path.is_file():
        raise ValueError("Contract path must point to a file: {}".format(path))

    file_extension = path.suffix.lower()
    if file_extension not in (".docx", ".pdf"):
        raise ValueError(
            "Unsupported file extension {!r}; only .docx and .pdf files are supported."
            .format(path.suffix)
        )

    if file_extension == ".docx":
        # Keep paragraph and table text in the DOCX parser's original order.
        extracted_blocks = extract_text_from_docx(path)
        combined_text = "\n\n".join(block["text"] for block in extracted_blocks)
        document_type = "docx"
        source_type = "docx"
    else:
        # PDF pages are returned in order, so joining their text preserves order.
        extracted_pages = extract_text_from_pdf(path)
        combined_text = "\n\n".join(page["text"] for page in extracted_pages)
        document_type = "pdf"
        source_type = "digital_pdf"

    # Clean the complete document before looking for numbered clause headings.
    cleaned_text = clean_extracted_text(combined_text)

    # Native PDF extraction cannot read scanned pages; OCR support is separate.
    if file_extension == ".pdf" and not cleaned_text:
        raise ValueError(
            "No usable text could be extracted from the PDF. It may be scanned; "
            "OCR support will be handled separately."
        )

    extracted_sections = extract_clauses(cleaned_text)

    # Keep introductory text separately; whitespace-only preambles are empty.
    preamble = next(
        (
            section["text"]
            for section in extracted_sections
            if section["type"] == "preamble"
        ),
        None,
    )
    if preamble is not None and not preamble.strip():
        preamble = None

    clause_records = []
    for section in extracted_sections:
        if section["type"] != "clause":
            continue

        # DOCX parsing does not provide page numbers, so leave them unset.
        clause_records.append(
            Clause(
                clause_index=section["clause_index"],
                section_number=section["section_number"],
                heading=section["heading"],
                text=section["text"],
                page_number=None,
                document_order=len(clause_records) + 1,
            )
        )

    # Attach clauses through the relationship so SQLAlchemy links their contract.
    contract = Contract(
        document_name=path.name,
        document_type=document_type,
        source_type=source_type,
        preamble=preamble,
        clauses=clause_records,
    )

    # The context manager commits on success and rolls back if saving fails.
    with SessionLocal.begin() as session:
        session.add(contract)
        session.flush()
        contract_id = contract.id

    return contract_id
