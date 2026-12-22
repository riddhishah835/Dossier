"""
ocr.py

Reads text from pictures of pages: scanned PDFs and phone photos.

WHY RapidOCR: it installs with pip alone and its models ship inside the
package, so there is no separate program to install, and private documents are
read on this computer instead of being sent to an online service.
"""

import io
import threading
from functools import lru_cache

import pypdfium2 as pdfium
from PIL import Image, ImageOps, UnidentifiedImageError
from pillow_heif import register_heif_opener

register_heif_opener()  # iPhones save photos as HEIC, which Pillow can't open alone

IMAGE_EXTENSIONS = (".jpg", ".jpeg", ".png", ".webp", ".heic", ".heif", ".tif", ".tiff")

RENDER_DPI = 200
# Longest side of a page image. Enough for small print on A4 and Letter pages,
# while keeping memory use bounded for posters and very large photos.
MAX_SIDE_PX = 3000

# The engine is shared and is not documented as safe for simultaneous calls.
_engine_lock = threading.Lock()


@lru_cache(maxsize=1)
def _get_engine():
    # Imported on first use: loading it is slow, and most PDFs never need it.
    from rapidocr import RapidOCR

    return RapidOCR(params={
        "Global.log_level": "warning",
        # Keep faint text that the default (0.5) would silently drop.
        "Global.text_score": 0.4,
        "Global.max_side_len": MAX_SIDE_PX,
    })


def image_to_pdf(contents: bytes) -> bytes:
    """
    Turn a photo into a PDF, one page per frame (a TIFF scan can hold several).

    Storing photos as PDFs means the rest of the app only handles one format.
    Raises ValueError if the contents are not a readable image.
    """
    pages = []
    try:
        with Image.open(io.BytesIO(contents)) as image:
            for frame in range(getattr(image, "n_frames", 1)):
                image.seek(frame)
                # Phones store photos sideways plus a "rotate me" note.
                page = ImageOps.exif_transpose(image)
                if page.has_transparency_data:
                    page = page.convert("RGBA")
                    white = Image.new("RGBA", page.size, "white")
                    page = Image.alpha_composite(white, page)
                page = page.convert("RGB")
                page.thumbnail((MAX_SIDE_PX, MAX_SIDE_PX))
                pages.append(page)
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError) as e:
        raise ValueError("not a readable image") from e

    output = io.BytesIO()
    pages[0].save(
        output, "PDF", save_all=True, append_images=pages[1:],
        resolution=RENDER_DPI, quality=90,
    )
    return output.getvalue()


def ocr_pdf_page(page: pdfium.PdfPage) -> str:
    """Read the text in a picture of one PDF page."""
    scale = min(RENDER_DPI / 72, MAX_SIDE_PX / max(page.get_size()))
    image = page.render(scale=scale).to_pil().convert("RGB")
    with _engine_lock:
        result = _get_engine()(image)
    if result.boxes is None:
        return ""
    return _boxes_to_text(result.boxes, result.txts)


def _boxes_to_text(boxes, texts) -> str:
    """
    Join recognised pieces into lines, top to bottom and left to right.

    The engine returns "Monthly rent" and "$1,200" from one table row as two
    pieces. Keeping them on one line keeps the amount next to its label.
    """
    pieces = []
    for box, text in zip(boxes, texts):
        ys = [point[1] for point in box]
        pieces.append((min(ys), max(ys), min(point[0] for point in box), text))
    pieces.sort(key=lambda p: (p[0] + p[1]) / 2)

    lines: list[list[tuple]] = []
    for piece in pieces:
        top, bottom = piece[0], piece[1]
        if lines:
            last_top, last_bottom = lines[-1][-1][0], lines[-1][-1][1]
            overlap = min(bottom, last_bottom) - max(top, last_top)
            if overlap > 0.5 * min(bottom - top, last_bottom - last_top):
                lines[-1].append(piece)
                continue
        lines.append([piece])

    return "\n".join(
        " ".join(p[3] for p in sorted(line, key=lambda p: p[2])) for line in lines
    )
