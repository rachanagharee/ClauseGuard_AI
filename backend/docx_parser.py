"""DOCX text extraction for ClauseGuard AI."""

import os
import zipfile

from docx import Document
from docx.opc.exceptions import PackageNotFoundError
from docx.table import Table
from docx.text.paragraph import Paragraph


def extract_text_from_docx(docx_path):
    """Extract paragraphs and tables from a DOCX file.

    Returns a list of dictionaries. Paragraphs and tables are kept in the
    order in which they appear in the document.
    """
    # Accept normal strings and path-like objects such as pathlib.Path.
    try:
        docx_path = os.fspath(docx_path)
    except TypeError as exc:
        raise TypeError("docx_path must be a string or path-like object") from exc

    # Check the path before trying to open the document.
    if not os.path.exists(docx_path):
        raise FileNotFoundError("DOCX file not found: {}".format(docx_path))
    if not os.path.isfile(docx_path):
        raise IsADirectoryError("The provided DOCX path is not a file: {}".format(docx_path))

    try:
        # Document() loads and validates the DOCX package.
        document = Document(docx_path)

        extracted_content = []

        # iter_inner_content returns paragraphs and tables in document order.
        for item in document.iter_inner_content():
            if isinstance(item, Paragraph):
                extracted_content.append(
                    {
                        "type": "paragraph",
                        "text": item.text.strip(),
                    }
                )
            elif isinstance(item, Table):
                table_rows = []

                # Each table row is converted into readable pipe-separated text.
                for row in item.rows:
                    row_text = " | ".join(
                        cell.text.strip().replace("\n", " ") for cell in row.cells
                    )
                    table_rows.append(row_text)

                extracted_content.append(
                    {
                        "type": "table",
                        "text": "\n".join(table_rows),
                    }
                )

        return extracted_content

    except (PackageNotFoundError, zipfile.BadZipFile) as exc:
        raise ValueError("The file is not a valid readable DOCX: {}".format(docx_path)) from exc
    except (OSError, ValueError) as exc:
        raise ValueError("Could not read the DOCX file: {}".format(docx_path)) from exc
