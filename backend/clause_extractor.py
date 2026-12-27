import re


def extract_clauses(text):
    """Split contract text into a preamble and numbered clauses.

    Numbered headings must be on their own line. The original wording and
    paragraph breaks in the preamble and clause text are preserved.

    Args:
        text (str): The cleaned contract text to split into clauses.

    Returns:
        list: Preamble and clause dictionaries in document order.

    Raises:
        TypeError: If text is not a string.
    """
    # Check the input type before trying to process the contract text.
    if not isinstance(text, str):
        raise TypeError("text must be a string")

    # There are no clauses to return when the input has no non-whitespace text.
    if not text.strip():
        return []

    # A single-level section number needs its period (like "1."), while a
    # nested number (like "1.1") already contains a period. Requiring that
    # format avoids mistaking a year such as "2026 is..." for a heading.
    # The final punctuation check helps reject lines that look like sentences.
    heading_pattern = re.compile(
        r"^[ \t]*(?:(?P<simple_section>\d+)\.|"
        r"(?P<nested_section>\d+(?:\.\d+)+))[ \t]+"
        r"(?P<heading>.+?)(?<![.!?])[ \t]*$"
    )

    # Keep each line ending so the text can be put back together unchanged.
    lines = text.splitlines(keepends=True)
    headings = []

    for line_index, line in enumerate(lines):
        # Remove only the line-ending characters before checking the heading.
        line_without_ending = line.rstrip("\r\n")
        match = heading_pattern.match(line_without_ending)

        if match:
            # Choose the section-number form that matched, without its delimiter.
            section_number = (
                match.group("simple_section") or match.group("nested_section")
            )
            headings.append(
                {
                    "line_index": line_index,
                    "section_number": section_number,
                    "heading": match.group("heading"),
                }
            )

    # If no numbered heading was found, keep the complete input as a preamble.
    if not headings:
        return [{"type": "preamble", "text": text}]

    results = []
    first_heading_line = headings[0]["line_index"]
    preamble = "".join(lines[:first_heading_line]).strip()

    # Include any text before the first heading as its own preamble entry.
    if preamble:
        results.append({"type": "preamble", "text": preamble})

    for heading_index, heading_info in enumerate(headings):
        # The clause content starts on the line after its heading.
        content_start = heading_info["line_index"] + 1

        # Stop the clause just before the next recognized heading.
        if heading_index + 1 < len(headings):
            content_end = headings[heading_index + 1]["line_index"]
        else:
            content_end = len(lines)

        clause_text = "".join(lines[content_start:content_end]).strip()

        results.append(
            {
                "type": "clause",
                "clause_index": heading_index + 1,
                "section_number": heading_info["section_number"],
                "heading": heading_info["heading"],
                "text": clause_text,
            }
        )

    return results