"""
pdf_utils.py

WHY this file exists: PDFs are a binary file format, not plain text.
"Reading" a PDF programmatically means using a library that understands
that binary structure and pulls the text back out for us.

WHY pypdf specifically: it's pure Python (no extra system dependencies to
install), actively maintained, and good enough for text-based PDFs (ones
that were created digitally, not scanned images). Scanned/image PDFs need
OCR (a "Future Feature" from your original plan) - that's a different tool
for a different problem, so we're not solving it in Milestone 1.
"""

from pypdf import PdfReader


def extract_text_from_pdf(file_path: str) -> str:
    """
    Takes a path to a PDF file, returns ALL its text as one big string.

    WHY return one big string instead of a list of pages here?
    Because chunking (next file) needs to work across page boundaries too -
    a sentence can start on page 2 and finish on page 3. If we chunk
    page-by-page, we'd sometimes cut sentences awkwardly. Joining everything
    first, then chunking the combined text, gives cleaner chunks.
    """
    reader = PdfReader(file_path)

    # reader.pages is a list of page objects. We loop through every page,
    # pull its text out with .extract_text(), and collect the pieces.
    page_texts = []
    for page in reader.pages:
        text = page.extract_text()
        if text:  # some pages might be blank or have no extractable text
            page_texts.append(text)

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