"""
pdf_utils.py

WHY this file exists: PDFs are a binary file format, not plain text.
"Reading" a PDF programmatically means using a library that understands
that binary structure and pulls the text back out for us.

WHY pypdf specifically: it's pure Python (no extra system dependencies to
install), actively maintained, and good enough for text-based PDFs (ones
that were created digitally, not scanned images). Pages that are pictures of
text have nothing for pypdf to pull out, so those go through OCR (see ocr.py).
"""

import pypdfium2 as pdfium
from pypdf import PdfReader

from app.core.config import settings
from app.services.ocr import ocr_pdf_page

# A page with less text than this may be a scan carrying only a stamp or a
# header, such as an e-signature ID, so OCR gets a chance to find more.
MIN_PAGE_CHARS = 200


class TooManyScannedPagesError(Exception):
    """The PDF has more scanned pages than we are willing to OCR."""


def extract_pages(file_path: str) -> list[str]:
    """
    Returns the text of every page in order, with "" for a blank page, so the
    page number is always the list index + 1. Scanned pages are read with OCR.
    """
    pages = [page.extract_text() or "" for page in PdfReader(file_path).pages]

    sparse = [i for i, text in enumerate(pages) if len(text.strip()) < MIN_PAGE_CHARS]
    if not sparse:
        return pages

    pdf = pdfium.PdfDocument(file_path)
    try:
        to_read = [i for i in sparse if _needs_ocr(pdf[i], pages[i])]
        if len(to_read) > settings.ocr_max_pages:
            raise TooManyScannedPagesError(len(to_read))
        for i in to_read:
            ocr_text = ocr_pdf_page(pdf[i])
            # The PDF's own text is exact, so only replace it for a real gain.
            if len(ocr_text) > 1.5 * len(pages[i].strip()):
                pages[i] = ocr_text
    finally:
        pdf.close()
    return pages


def _needs_ocr(page: pdfium.PdfPage, text: str) -> bool:
    """Skip OCR on short pages that are ordinary text with no pictures."""
    if not text.strip():
        return True
    images = page.get_objects(filter=[pdfium.raw.FPDF_PAGEOBJ_IMAGE])
    return next(iter(images), None) is not None


def extract_text_from_pdf(file_path: str) -> str:
    """
    Takes a path to a PDF file, returns ALL its text as one big string.

    WHY return one big string instead of a list of pages here?
    Because chunking (next file) needs to work across page boundaries too -
    a sentence can start on page 2 and finish on page 3. If we chunk
    page-by-page, we'd sometimes cut sentences awkwardly. Joining everything
    first, then chunking the combined text, gives cleaner chunks.
    """
    # Some pages might be blank, so leave those out.
    page_texts = [text for text in extract_pages(file_path) if text.strip()]

    # "\n\n".join(...) glues all page texts together with a blank line
    # between them, so pages don't visually run into each other.
    full_text = "\n\n".join(page_texts)
    return full_text


if __name__ == "__main__":
    # This block only runs if you execute `python3 pdf_utils.py` directly -
    # it won't run if this file is imported by another script (like ingest.py).
    # This pattern lets a file be BOTH a reusable module AND a quick standalone test.
    text = extract_text_from_pdf("data/sample.pdf")
    print(f"Extracted {len(text)} characters.\n")
    print(text[:500])