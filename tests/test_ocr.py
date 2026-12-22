"""
Tests for reading scanned PDFs and photos of documents.
"""

import io

import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw, ImageFont
from pypdf import PdfReader
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

from app import main
from app.core.config import settings
from app.services import pdf_utils
from app.services.ocr import image_to_pdf

LEASE = [
    ("RESIDENTIAL LEASE AGREEMENT", None),
    ("Monthly rent", "$1,250.00"),
    ("Security deposit", "$2,500.00"),
    ("This lease renews automatically unless the tenant", None),
    ("gives 60 days written notice before June 30, 2027.", None),
]


def page_image(lines=LEASE):
    image = Image.new("RGB", (1240, 1754), "white")
    draw = ImageDraw.Draw(image)
    font = ImageFont.load_default(size=34)
    for i, (label, amount) in enumerate(lines):
        draw.text((120, 150 + i * 80), label, fill="black", font=font)
        if amount:
            draw.text((850, 150 + i * 80), amount, fill="black", font=font)
    return image


def image_bytes(image, fmt, **options):
    out = io.BytesIO()
    image.save(out, fmt, **options)
    return out.getvalue()


def make_pdf(path, pages):
    """Each page is (image or None, text or None)."""
    pdf = canvas.Canvas(str(path), pagesize=(595, 842))
    for image, text in pages:
        if image:
            pdf.drawImage(ImageReader(image), 0, 0, 595, 842)
        for i, line in enumerate((text or "").splitlines()):
            pdf.drawString(50, 800 - i * 14, line)
        pdf.showPage()
    pdf.save()
    return str(path)


def assert_lease_was_read(text):
    assert "Monthly rent $1,250.00" in text
    assert "Security deposit $2,500.00" in text
    assert "60 days written notice" in text


def test_pages_stay_in_order_when_scans_and_text_are_mixed(tmp_path):
    long_text = "\n".join(["This page was created digitally and needs no OCR."] * 6)
    path = make_pdf(tmp_path / "mixed.pdf", [(None, long_text), (page_image(), None), (None, None)])

    pages = pdf_utils.extract_pages(path)

    assert len(pages) == 3
    assert "created digitally" in pages[0]
    assert_lease_was_read(pages[1])
    assert pages[2] == ""


def test_scan_with_a_text_stamp_is_still_read(tmp_path):
    stamp = "DocuSign Envelope ID: 7F3A1B2C-0D4E-4F5A-9B6C"
    path = make_pdf(tmp_path / "stamped.pdf", [(page_image(), stamp)])
    assert_lease_was_read(pdf_utils.extract_pages(path)[0])


def test_digital_pdf_never_runs_ocr(tmp_path, monkeypatch):
    monkeypatch.setattr(pdf_utils, "ocr_pdf_page", lambda page: pytest.fail("OCR ran"))
    path = make_pdf(tmp_path / "digital.pdf", [(None, "A short digital page.")])
    assert "short digital page" in pdf_utils.extract_pages(path)[0]


@pytest.mark.parametrize("fmt", ["JPEG", "PNG", "WEBP", "HEIF", "TIFF"])
def test_photo_formats(tmp_path, fmt):
    path = tmp_path / "photo.pdf"
    path.write_bytes(image_to_pdf(image_bytes(page_image(), fmt)))
    assert_lease_was_read(pdf_utils.extract_text_from_pdf(str(path)))


def test_sideways_phone_photo_is_turned_upright(tmp_path):
    exif = Image.Exif()
    exif[0x0112] = 6  # stored sideways, "rotate 90 degrees clockwise to view"
    sideways = page_image().rotate(90, expand=True)
    path = tmp_path / "photo.pdf"
    path.write_bytes(image_to_pdf(image_bytes(sideways, "JPEG", exif=exif)))
    assert_lease_was_read(pdf_utils.extract_text_from_pdf(str(path)))


def test_multi_page_tiff_keeps_every_page():
    tiff = image_bytes(page_image(), "TIFF", save_all=True, append_images=[page_image()])
    assert len(PdfReader(io.BytesIO(image_to_pdf(tiff))).pages) == 2


class TestUpload:
    @pytest.fixture
    def client(self):
        return TestClient(main.app)

    def stored_files(self):
        return set(main.upload_path("x").parent.glob("*"))

    def test_photo_upload(self, client, monkeypatch):
        saved = []
        monkeypatch.setattr(main, "save_session", lambda **session: saved.append(session))
        photo = image_bytes(page_image(), "JPEG")

        response = client.post("/upload", files={"file": ("Lease.JPG", photo, "image/jpeg")})

        assert response.status_code == 200, response.text
        assert saved[0]["filename"] == "Lease.JPG"
        session_id = response.json()["session_id"]
        assert main.upload_path(session_id).read_bytes().startswith(b"%PDF")
        stored = main.client.get_collection(main.COLLECTION_NAME, embedding_function=main.embedding_fn)
        assert_lease_was_read(stored.get(where={"session_id": session_id})["documents"][0])

    @pytest.mark.parametrize("name, contents, detail", [
        ("fake.jpg", b"not an image", "COULD NOT READ THIS PHOTO"),
        ("blank.png", image_bytes(Image.new("RGB", (800, 1000), "white"), "PNG"), "NO READABLE TEXT"),
    ])
    def test_unreadable_photos_are_rejected(self, client, name, contents, detail):
        before = self.stored_files()
        response = client.post("/upload", files={"file": (name, contents, "image/*")})
        assert response.status_code == 400
        assert detail in response.json()["detail"]
        assert self.stored_files() == before

    def test_too_many_scanned_pages(self, client, tmp_path, monkeypatch):
        monkeypatch.setattr(settings, "ocr_max_pages", 1)
        path = make_pdf(tmp_path / "long.pdf", [(page_image(), None)] * 2)
        before = self.stored_files()
        with open(path, "rb") as pdf:
            response = client.post("/upload", files={"file": ("long.pdf", pdf, "application/pdf")})
        assert response.status_code == 400
        assert "THE LIMIT IS 1" in response.json()["detail"]
        assert self.stored_files() == before
