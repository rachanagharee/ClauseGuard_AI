"""Tests for splitting contract text into a preamble and numbered clauses."""

import pytest

from backend.clause_extractor import extract_clauses


def test_recognizes_simple_payment_heading():
    """A simple numbered payment heading is returned as a clause."""
    result = extract_clauses("1. PAYMENT TERMS\nPayment is due.")

    assert result[0]["type"] == "clause"
    assert result[0]["heading"] == "PAYMENT TERMS"


def test_recognizes_simple_termination_heading():
    """A second simple numbered heading is returned as a clause."""
    result = extract_clauses("2. TERMINATION\nEither party may terminate.")

    assert result[0]["type"] == "clause"
    assert result[0]["heading"] == "TERMINATION"


def test_recognizes_nested_heading():
    """A heading with a two-part section number is recognized."""
    result = extract_clauses("1.1 Payment Deadline\nPayment is due.")

    assert result[0]["type"] == "clause"
    assert result[0]["section_number"] == "1.1"


def test_recognizes_multi_level_heading():
    """A heading with a multi-level section number is recognized."""
    result = extract_clauses(
        "2.3.1 Limitation of Liability\nLiability is limited."
    )

    assert result[0]["type"] == "clause"
    assert result[0]["section_number"] == "2.3.1"


def test_extracts_section_number_and_heading():
    """The section number and heading text are returned separately."""
    result = extract_clauses("1.1 Payment Deadline\nPayment is due.")

    assert result[0]["section_number"] == "1.1"
    assert result[0]["heading"] == "Payment Deadline"


def test_clause_text_continues_until_the_next_heading():
    """A clause includes its content and stops before the next heading."""
    result = extract_clauses(
        "1. PAYMENT TERMS\nPayment is due.\n"
        "Additional payment details.\n"
        "2. TERMINATION\nEither party may terminate."
    )

    assert result[0]["text"] == (
        "Payment is due.\nAdditional payment details."
    )


def test_clause_indexes_start_at_one():
    """Clauses are numbered in order, starting with index one."""
    result = extract_clauses(
        "1. PAYMENT TERMS\nPayment is due.\n"
        "2. TERMINATION\nEither party may terminate."
    )

    assert [clause["clause_index"] for clause in result] == [1, 2]


def test_preserves_paragraph_breaks_inside_clause_text():
    """A blank line between paragraphs remains in the clause text."""
    result = extract_clauses(
        "1. PAYMENT TERMS\nFirst paragraph.\n\nSecond paragraph."
    )

    assert result[0]["text"] == "First paragraph.\n\nSecond paragraph."


def test_returns_text_before_first_heading_as_preamble():
    """Text that appears before the first heading is returned as a preamble."""
    result = extract_clauses(
        "This agreement is made by the parties.\n"
        "1. PAYMENT TERMS\nPayment is due."
    )

    assert result[0] == {
        "type": "preamble",
        "text": "This agreement is made by the parties.",
    }


def test_returns_entire_text_as_preamble_when_no_headings_exist():
    """Text without numbered headings is returned in one preamble entry."""
    contract_text = "The parties agree to the terms of this agreement."

    result = extract_clauses(contract_text)

    assert result == [{"type": "preamble", "text": contract_text}]


def test_empty_input_returns_empty_list():
    """An empty string has no preamble or clauses."""
    assert extract_clauses("") == []


def test_whitespace_only_input_returns_empty_list():
    """Input containing only whitespace has no preamble or clauses."""
    assert extract_clauses(" \t\n  ") == []


def test_non_string_input_raises_type_error():
    """A value that is not a string is rejected."""
    with pytest.raises(TypeError):
        extract_clauses(123)


def test_year_sentence_is_not_recognized_as_a_heading():
    """A sentence beginning with a year is kept as preamble text."""
    sentence = "2026 is the year this agreement begins."

    result = extract_clauses(sentence)

    assert result == [{"type": "preamble", "text": sentence}]


def test_multiple_clauses_remain_in_document_order():
    """Returned clauses follow the order in which they appear in the text."""
    result = extract_clauses(
        "1. PAYMENT TERMS\nPayment is due.\n"
        "2. TERMINATION\nEither party may terminate.\n"
        "2.3.1 Limitation of Liability\nLiability is limited."
    )

    assert [clause["section_number"] for clause in result] == [
        "1",
        "2",
        "2.3.1",
    ]
    assert [clause["heading"] for clause in result] == [
        "PAYMENT TERMS",
        "TERMINATION",
        "Limitation of Liability",
    ]


def test_clause_contains_all_required_fields():
    """A clause has exactly the required keys and values."""
    result = extract_clauses(
        "1. PAYMENT TERMS\nPayment is due within 30 days."
    )
    clause = result[0]

    assert set(clause.keys()) == {
        "type",
        "clause_index",
        "section_number",
        "heading",
        "text",
    }
    assert clause == {
        "type": "clause",
        "clause_index": 1,
        "section_number": "1",
        "heading": "PAYMENT TERMS",
        "text": "Payment is due within 30 days.",
    }
