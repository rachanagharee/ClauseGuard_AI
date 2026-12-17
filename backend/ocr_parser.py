"""OCR text extraction from scanned PDF documents for ClauseGuard AI."""

import math
import os

import pymupdf
import pytesseract
from PIL import Image


def extract_text_from_scanned_pdf(pdf_path, language="eng", dpi=300):
    """Extract text from every page of a scanned PDF using Tesseract OCR.

    Args:
        pdf_path: A string path or path-like object for the PDF file.
        language: Tesseract language code to use, such as "eng".
        dpi: Resolution used to render each PDF page before OCR.

    Returns:
        A list of dictionaries. Each dictionary contains a one-based page
        number and the text recognized on that page. Pages with no recognized
        text are included with an empty string.

    Raises:
        TypeError: If pdf_path is not a string or path-like object.
        FileNotFoundError: If the PDF file does not exist.
        IsADirectoryError: If pdf_path points to a directory.
        ValueError: If the PDF is invalid or dpi is not positive.
        RuntimeError: If Tesseract is unavailable or OCR fails.
    """
    # Convert path-like objects, such as pathlib.Path, into a string path.
    try:
        pdf_path = os.fspath(pdf_path)
    except TypeError as exc:
        raise TypeError("pdf_path must be a string or path-like object") from exc

    # Check that the path points to an existing file before opening it.
    if not os.path.exists(pdf_path):
        raise FileNotFoundError("PDF file not found: {}".format(pdf_path))
    if not os.path.isfile(pdf_path):
        raise IsADirectoryError("The provided PDF path is not a file: {}".format(pdf_path))

    # DPI must be a finite positive number and Boolean values are not accepted.
    if (
        isinstance(dpi, bool)
        or not isinstance(dpi, (int, float))
        or not math.isfinite(dpi)
        or dpi <= 0
    ):
        raise ValueError("dpi must be a finite positive number")

    pdf = None

    try:
        # Open the PDF only after validating the path and resolution.
        pdf = pymupdf.open(pdf_path)
        extracted_pages = []

        # Render and OCR each page separately so page numbers are preserved.
        for page_index in range(pdf.page_count):
            page = pdf.load_page(page_index)

            # PDF pages use points (72 per inch), so scale by the requested DPI.
            scale = dpi / 72
            try:
                pixmap = page.get_pixmap(
                    matrix=pymupdf.Matrix(scale, scale),
                    colorspace=pymupdf.csRGB,
                    alpha=False,
                )
            except RuntimeError as exc:
                raise ValueError(
                    "Could not render page {} of the PDF: {}".format(
                        page_index + 1, pdf_path
                    )
                ) from exc

            # Build a Pillow RGB image from the rendered pixel bytes.
            image = Image.frombytes("RGB", (pixmap.width, pixmap.height), pixmap.samples)

            try:
                # Pass the selected language to Tesseract and trim extra whitespace.
                page_text = pytesseract.image_to_string(image, lang=language)
            except pytesseract.TesseractNotFoundError as exc:
                raise RuntimeError(
                    "Tesseract was not found. Install Tesseract and make sure it is available."
                ) from exc
            except pytesseract.TesseractError as exc:
                raise RuntimeError(
                    "Tesseract OCR failed on page {} using language {!r}.".format(
                        page_index + 1, language
                    )
                ) from exc

            extracted_pages.append(
                {
                    "page_number": page_index + 1,
                    "text": page_text.strip() if page_text else "",
                }
            )

        return extracted_pages

    except pymupdf.FileDataError as exc:
        raise ValueError("The file is not a valid readable PDF: {}".format(pdf_path)) from exc
    finally:
        # Always close the PDF, including when rendering or OCR raises an error.
        if pdf is not None:
            pdf.close()
