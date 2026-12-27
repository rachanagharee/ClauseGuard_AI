"""Tests for extracting text from DOCX documents."""

import pytest
from docx import Document

from backend.docx_parser import extract_text_from_docx


def test_extracts_normal_paragraphs(tmp_path):
    """Paragraph text is returned with surrounding whitespace removed."""
    docx_path = tmp_path / "paragraphs.docx"
    document = Document()
    document.add_paragraph("First paragraph")
    document.add_paragraph("  Second paragraph  ")
    document.save(docx_path)

    result = extract_text_from_docx(docx_path)

    assert result == [
        {"type": "paragraph", "text": "First paragraph"},
        {"type": "paragraph", "text": "Second paragraph"},
    ]


def test_extracts_table_rows_and_cell_contents(tmp_path):
    """A table is returned as rows with cell contents separated by pipes."""
    docx_path = tmp_path / "table.docx"
    document = Document()
    table = document.add_table(rows=2, cols=2)
    table.cell(0, 0).text = "Name"
    table.cell(0, 1).text = "Role"
    table.cell(1, 0).text = "Avery"
    table.cell(1, 1).text = "Reviewer"
    document.save(docx_path)

    result = extract_text_from_docx(docx_path)

    assert result == [
        {"type": "table", "text": "Name | Role\nAvery | Reviewer"}
    ]


def test_keeps_paragraphs_and_tables_in_document_order(tmp_path):
    """Paragraphs and tables follow the order in which they were added."""
    docx_path = tmp_path / "ordered-content.docx"
    document = Document()
    document.add_paragraph("Before the table")
    table = document.add_table(rows=1, cols=1)
    table.cell(0, 0).text = "Inside the table"
    document.add_paragraph("After the table")
    document.save(docx_path)

    result = extract_text_from_docx(docx_path)

    assert result == [
        {"type": "paragraph", "text": "Before the table"},
        {"type": "table", "text": "Inside the table"},
        {"type": "paragraph", "text": "After the table"},
    ]


def test_keeps_empty_paragraphs_as_empty_text(tmp_path):
    """An empty paragraph is included with an empty string as its text."""
    docx_path = tmp_path / "empty-paragraph.docx"
    document = Document()
    document.add_paragraph("")
    document.add_paragraph("Has text")
    document.save(docx_path)

    result = extract_text_from_docx(docx_path)

    assert result == [
        {"type": "paragraph", "text": ""},
        {"type": "paragraph", "text": "Has text"},
    ]


def test_missing_file_raises_file_not_found_error(tmp_path):
    """A path that does not exist raises FileNotFoundError."""
    missing_path = tmp_path / "missing.docx"

    with pytest.raises(FileNotFoundError):
        extract_text_from_docx(missing_path)


def test_directory_path_raises_is_a_directory_error(tmp_path):
    """A directory path is rejected with IsADirectoryError."""
    with pytest.raises(IsADirectoryError):
        extract_text_from_docx(tmp_path)


def test_invalid_docx_file_raises_value_error(tmp_path):
    """A file that is not a valid DOCX package raises ValueError."""
    docx_path = tmp_path / "invalid.docx"
    docx_path.write_text("This is not a DOCX document.", encoding="utf-8")

    with pytest.raises(ValueError):
        extract_text_from_docx(docx_path)
