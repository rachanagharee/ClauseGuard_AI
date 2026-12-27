"""Tests for cleaning whitespace in extracted contract text."""

import pytest

from backend.text_preprocessor import clean_extracted_text


def test_reduces_multiple_spaces_between_words():
    """Repeated spaces within a line become one space."""
    result = clean_extracted_text("The    parties    agree.")

    assert result == "The parties agree."


def test_reduces_multiple_tabs_between_words():
    """Repeated tabs within a line become one space."""
    result = clean_extracted_text("The\t\tparties\tagree.")

    assert result == "The parties agree."


def test_removes_leading_and_trailing_whitespace_from_lines():
    """Whitespace around each line is removed without changing its words."""
    result = clean_extracted_text("  First line  \n\tSecond line \t")

    assert result == "First line\nSecond line"


def test_reduces_consecutive_blank_lines_to_one():
    """A group of blank lines is reduced to one paragraph break."""
    result = clean_extracted_text("First paragraph\n\n\n\nSecond paragraph")

    assert result == "First paragraph\n\nSecond paragraph"


def test_preserves_paragraph_breaks():
    """A single blank line between paragraphs remains in the result."""
    result = clean_extracted_text("First paragraph\n\nSecond paragraph")

    assert result == "First paragraph\n\nSecond paragraph"


def test_empty_string_returns_empty_string():
    """An empty input produces an empty result."""
    assert clean_extracted_text("") == ""


def test_whitespace_only_input_returns_empty_string():
    """An input containing only whitespace produces an empty result."""
    assert clean_extracted_text(" \t\n  \t ") == ""


def test_non_string_input_raises_type_error():
    """A non-string input is rejected with TypeError."""
    with pytest.raises(TypeError, match="text must be a string"):
        clean_extracted_text(123)


def test_preserves_legal_wording_and_contract_details():
    """Legal wording, punctuation, section numbers, dates, and currency stay intact."""
    contract_text = (
        "Section 2.1: The Licensee shall pay $1,250.00 on 2026-12-27; "
        "the Indemnification obligation survives termination."
    )

    result = clean_extracted_text(contract_text)

    assert result == contract_text
