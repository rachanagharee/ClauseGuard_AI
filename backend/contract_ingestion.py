"""Ingest DOCX and PDF contracts and save their content."""

import os
from pathlib import Path

from backend.clause_extractor import extract_clauses
from backend.document_parser import extract_text_from_pdf
from backend.docx_parser import extract_text_from_docx
from backend.ocr_parser import extract_text_from_scanned_pdf
from backend.text_preprocessor import clean_extracted_text
from database.db import SessionLocal
from database.models import Clause, Contract


def ingest_contract(file_path: str | os.PathLike[str]) -> int:
    """Extract a DOCX or PDF, save it and its clauses, and return its ID."""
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
        # First use native PDF text extraction, which is best for digital PDFs.
        extracted_pages = extract_text_from_pdf(path)
        document_type = "pdf"

        # OCR is unnecessary when every page already has usable native text.
        if all(page["text"].strip() for page in extracted_pages):
            combined_text = "\n\n".join(
                page["text"] for page in extracted_pages
            )
            source_type = "digital_pdf"
        else:
            # OCR processes the whole PDF; use its text only for empty native pages.
            ocr_pages = extract_text_from_scanned_pdf(path)
            native_page_numbers = [
                page.get("page_number") for page in extracted_pages
            ]

            if any(
                not isinstance(page_number, int) or isinstance(page_number, bool)
                for page_number in native_page_numbers
            ):
                raise ValueError(
                    "Native PDF extraction returned invalid page numbers; "
                    "cannot safely match OCR pages."
                )
            if len(set(native_page_numbers)) != len(native_page_numbers):
                raise ValueError(
                    "Native PDF extraction returned duplicate page numbers; "
                    "cannot safely match OCR pages."
                )

            ocr_text_by_page = {}
            for page in ocr_pages:
                page_number = page.get("page_number")
                if (
                    not isinstance(page_number, int)
                    or isinstance(page_number, bool)
                ):
                    raise ValueError(
                        "OCR returned an invalid page number; "
                        "cannot safely match OCR pages."
                    )
                if page_number in ocr_text_by_page:
                    raise ValueError(
                        "OCR returned duplicate page numbers; "
                        "cannot safely match OCR pages."
                    )
                ocr_text_by_page[page_number] = page["text"]

            if set(ocr_text_by_page) != set(native_page_numbers):
                raise ValueError(
                    "OCR page numbers do not match native PDF page numbers; "
                    "cannot safely combine the pages."
                )

            # Follow native page order and prefer native text when it is present.
            combined_text = "\n\n".join(
                page["text"]
                if page["text"].strip()
                else ocr_text_by_page[page["page_number"]]
                for page in extracted_pages
            )
            source_type = "scanned_pdf"

    # Clean the complete document before looking for numbered clause headings.
    cleaned_text = clean_extracted_text(combined_text)

    # Do not save a contract if neither native extraction nor OCR found text.
    if file_extension == ".pdf" and not cleaned_text:
        raise ValueError(
            "No usable text could be extracted from the PDF, even after OCR "
            "when needed."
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

        # Clause extraction does not preserve source-page locations yet.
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
