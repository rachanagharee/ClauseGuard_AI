"""PDF text extraction for ClauseGuard AI."""

import os

import pymupdf


def extract_text_from_pdf(pdf_path):
    """Extract text from each page of a PDF.

    Returns a list of dictionaries. Each dictionary contains a one-based
    page number and the text found on that page.
    """
    # Convert string-like paths, such as pathlib.Path objects, to strings.
    try:
        pdf_path = os.fspath(pdf_path)
    except TypeError as exc:
        raise TypeError("pdf_path must be a string or path-like object") from exc

    # Check for missing files and paths that point to folders.
    if not os.path.exists(pdf_path):
        raise FileNotFoundError("PDF file not found: {}".format(pdf_path))
    if not os.path.isfile(pdf_path):
        raise IsADirectoryError("The provided PDF path is not a file: {}".format(pdf_path))

    pdf = None

    try:
        # Open the PDF only after the path has been validated.
        pdf = pymupdf.open(pdf_path)

        extracted_pages = []

        # enumerate starts at zero, so we add one for human-readable page numbers.
        for page_index in range(pdf.page_count):
            page = pdf.load_page(page_index)
            page_text = page.get_text("text")

            extracted_pages.append(
                {
                    "page_number": page_index + 1,
                    "text": page_text.strip() if page_text else "",
                }
            )

        return extracted_pages

    except pymupdf.FileDataError as exc:
        raise ValueError("The file is not a valid readable PDF: {}".format(pdf_path)) from exc
    except RuntimeError as exc:
        raise ValueError("Could not extract text from the PDF: {}".format(pdf_path)) from exc
    finally:
        # close releases the PDF file even if extraction raises an exception.
        if pdf is not None:
            pdf.close()
