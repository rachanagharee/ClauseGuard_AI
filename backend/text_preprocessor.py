import re


def clean_extracted_text(text):
    """Clean whitespace in extracted contract text without changing its wording.

    Args:
        text (str): Contract text extracted from a document.

    Returns:
        str: The cleaned text.

    Raises:
        TypeError: If text is not a string.
    """
    # A contract text value must be a string before it can be cleaned.
    if not isinstance(text, str):
        raise TypeError("text must be a string")

    # If the text is empty or has only whitespace, there is nothing to clean.
    if not text.strip():
        return ""

    cleaned_lines = []

    for line in text.splitlines():
        # Strip removes spaces from the beginning and end of a line.
        line = line.strip()

        # Replace repeated spaces or tabs within this line with one space.
        line = re.sub(r"[ \t]+", " ", line)

        cleaned_lines.append(line)

    # Join text first so blank lines can be checked in the next loop.
    cleaned_text = []

    for line in cleaned_lines:
        # If this is a blank line, add it only when the previous line was not blank.
        if line == "":
            if cleaned_text and cleaned_text[-1] != "":
                cleaned_text.append("")
        else:
            cleaned_text.append(line)

    # Remove blank lines from the beginning and end.
    while cleaned_text and cleaned_text[0] == "":
        cleaned_text.pop(0)

    while cleaned_text and cleaned_text[-1] == "":
        cleaned_text.pop()

    # Keep paragraph breaks by joining lines with newline characters.
    return "\n".join(cleaned_text)