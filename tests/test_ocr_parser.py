"""Tests for OCR text extraction from scanned PDF files."""

from io import BytesIO

import pymupdf
import pytest
import pytesseract
from PIL import Image, ImageDraw, ImageFont

from backend.ocr_parser import extract_text_from_scanned_pdf


def _require_tesseract():
    """Fail clearly instead of skipping OCR tests when Tesseract is missing."""
    try:
        pytesseract.get_tesseract_version()
    except (pytesseract.TesseractNotFoundError, OSError) as exc:
        pytest.fail(
            "OCR tests require Tesseract to be installed and available on PATH: "
            "{}".format(exc),
            pytrace=False,
        )


def _create_scanned_pdf(pdf_path, page_texts):
    """Create an image-only PDF whose pages contain the supplied text."""
    pdf = pymupdf.open()

    try:
        for page_text in page_texts:
            # Draw text into an image instead of adding digital PDF text.
            image = Image.new("RGB", (1400, 300), color="white")
            if page_text:
                draw = ImageDraw.Draw(image)
                font = ImageFont.load_default(size=68)
                draw.text((60, 90), page_text, fill="black", font=font)

            # Save the image to memory so it can be embedded in the PDF page.
            image_bytes = BytesIO()
            image.save(image_bytes, format="PNG")

            # Match the page's physical size to the image at 300 DPI.
            page = pdf.new_page(width=336, height=72)
            page.insert_image(page.rect, stream=image_bytes.getvalue())

            # Confirm the generated PDF page has no selectable text layer.
            assert page.get_text().strip() == ""

        pdf.save(str(pdf_path))
    finally:
        pdf.close()


def test_extracts_text_from_image_only_pdf(tmp_path):
    """OCR recognizes text embedded as an image and numbers the page from 1."""
    _require_tesseract()
    pdf_path = tmp_path / "scanned.pdf"
    expected_text = "Payment is due within thirty days"
    _create_scanned_pdf(pdf_path, [expected_text])

    result = extract_text_from_scanned_pdf(pdf_path)

    assert result[0]["page_number"] == 1
    assert expected_text.lower() in result[0]["text"].lower()


def test_extracts_text_and_page_numbers_from_two_page_pdf(tmp_path):
    """OCR processes each image-based page and preserves its page number."""
    _require_tesseract()
    pdf_path = tmp_path / "two_pages.pdf"
    expected_texts = ["First page contract text", "Second page contract text"]
    _create_scanned_pdf(pdf_path, expected_texts)

    result = extract_text_from_scanned_pdf(pdf_path)

    assert [page["page_number"] for page in result] == [1, 2]
    for page_result, expected_text in zip(result, expected_texts):
        assert expected_text.lower() in page_result["text"].lower()


def test_blank_scanned_page_returns_empty_text(tmp_path):
    """A blank image page is retained with empty or whitespace-only text."""
    _require_tesseract()
    pdf_path = tmp_path / "blank.pdf"
    _create_scanned_pdf(pdf_path, [""])

    result = extract_text_from_scanned_pdf(pdf_path)

    assert result == [{"page_number": 1, "text": ""}]


def test_missing_pdf_raises_file_not_found_error(tmp_path):
    """A missing path raises a clear file-not-found error."""
    with pytest.raises(FileNotFoundError, match="PDF file not found"):
        extract_text_from_scanned_pdf(tmp_path / "missing.pdf")


def test_directory_path_raises_is_a_directory_error(tmp_path):
    """A directory cannot be used as the PDF file path."""
    with pytest.raises(IsADirectoryError, match="path is not a file"):
        extract_text_from_scanned_pdf(tmp_path)


def test_corrupt_pdf_raises_value_error(tmp_path):
    """A file that is not a valid PDF raises a clear value error."""
    pdf_path = tmp_path / "corrupt.pdf"
    pdf_path.write_bytes(b"This is not a PDF file")

    with pytest.raises(ValueError, match="not a valid readable PDF"):
        extract_text_from_scanned_pdf(pdf_path)


@pytest.mark.parametrize(
    "invalid_dpi",
    [0, -1, True, False, float("nan"), float("inf"), float("-inf"), "300"],
)
def test_invalid_dpi_raises_value_error(tmp_path, invalid_dpi):
    """Zero, negative, Boolean, non-finite, and non-numeric DPI values fail."""
    pdf_path = tmp_path / "valid.pdf"
    _create_scanned_pdf(pdf_path, ["DPI validation"])

    with pytest.raises(ValueError, match="dpi must be a finite positive number"):
        extract_text_from_scanned_pdf(pdf_path, dpi=invalid_dpi)


def test_valid_custom_dpi_extracts_text(tmp_path):
    """A positive custom DPI value is accepted for OCR."""
    _require_tesseract()
    pdf_path = tmp_path / "custom_dpi.pdf"
    expected_text = "Custom resolution OCR test"
    _create_scanned_pdf(pdf_path, [expected_text])

    result = extract_text_from_scanned_pdf(pdf_path, dpi=200)

    assert result[0]["page_number"] == 1
    assert expected_text.lower() in result[0]["text"].lower()
