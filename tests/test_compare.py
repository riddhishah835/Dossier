"""
Tests for comparing two documents (with a mocked LLM).
"""

import io
import json
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw, ImageFont
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas

from app.core.database import init_db, save_session_sync
from app.main import app, upload_path
from app.services.compare import (
    DocumentsTooLongError,
    compare_documents,
    drop_identical,
    split_into_clauses,
)
from app.services.generate import LLMError
from app.services.ocr import image_to_pdf

OLD = [
    "RESIDENTIAL LEASE\n1. Rent\nThe rent is $1,500 per month.\n2. Pets\nPets are allowed.",
    "3. Notice\nEither party may end this lease with\n30 days notice.\nPage 2 of 2",
]
NEW = [
    "RESIDENTIAL LEASE\n1. Rent\nThe rent is $1,650 per month.\n2. Pets\nPets are allowed.",
    "3. Notice\nEither party may end this lease with\n60 days notice.\n4. Late fee\nA late fee of $75 applies.",
]


def reply(*differences):
    return json.dumps({"overview": "Rent went up.", "differences": list(differences)})


def compare_with(llm_reply, a=OLD, b=NEW):
    with patch("app.services.generate._generate_with_retry", return_value=llm_reply) as llm:
        return compare_documents(a, b), llm


class TestClauses:
    def test_labels_and_pages(self):
        clauses = split_into_clauses(OLD, "A")
        assert [(c.id, c.label, c.page) for c in clauses] == [
            ("A1", "RESIDENTIAL LEASE", 1), ("A2", "1", 1), ("A3", "2", 1), ("A4", "3", 2),
        ]
        assert clauses[3].text == "3. Notice Either party may end this lease with 30 days notice."

    def test_clause_that_crosses_a_page_keeps_its_first_page(self):
        clauses = split_into_clauses(["1. Rent is due on", "the first of the month."], "A")
        assert [(c.page, c.text) for c in clauses] == [(1, "1. Rent is due on the first of the month.")]

    def test_wrapped_sentence_ending_in_a_number_is_not_a_clause(self):
        clauses = split_into_clauses(["1. Notice\nThe notice period in days is\n30. The tenant must write."], "A")
        assert len(clauses) == 1

    def test_long_unnumbered_text_is_split(self):
        page = "\n".join("The tenant must keep the property clean and tidy." for _ in range(60))
        clauses = split_into_clauses([page], "A")
        assert len(clauses) > 2
        assert " ".join(c.text for c in clauses) == " ".join(page.split())

    def test_identical_clauses_are_dropped_even_when_moved(self):
        a = split_into_clauses(["ALPHA PART\nSame text.\nBRAVO PART\nOld text."], "A")
        b = split_into_clauses(["BRAVO PART\nNew text.\nALPHA PART\nSame text."], "B")
        left_a, left_b, unchanged = drop_identical(a, b)
        assert unchanged == 1
        assert [c.text for c in left_a + left_b] == ["BRAVO PART Old text.", "BRAVO PART New text."]


class TestCompareDocuments:
    def test_quotes_and_pages_come_from_the_documents(self):
        result, llm = compare_with("```json\n" + reply(
            {"topic": "Late fee", "summary": "New fee.", "importance": "low",
             "better_for_reader": "a", "clauses_a": [], "clauses_b": ["B5"]},
            {"topic": "Notice", "summary": "30 to 60 days.", "importance": "high",
             "better_for_reader": "neither", "clauses_a": ["A4"], "clauses_b": ["[B4]"]},
        ) + "\n```")

        notice, fee = result["differences"]  # most important first
        assert notice["kind"] == "changed"
        assert notice["clauses_a"] == [{
            "label": "3", "page": 2,
            "quote": "3. Notice Either party may end this lease with 30 days notice.",
        }]
        assert fee["kind"] == "only_in_b"
        assert result["unchanged_clauses"] == 2
        # The rent change was not reported, so the reader is told about it
        assert [c["label"] for c in result["other_changes"]["a"]] == ["1"]
        assert [c["label"] for c in result["other_changes"]["b"]] == ["1"]
        assert "Pets are allowed" not in llm.call_args.args[1]

    def test_difference_without_a_real_clause_is_dropped(self):
        result, _ = compare_with(reply(
            {"topic": "Invented", "summary": "Made up.", "clauses_a": ["A99"], "clauses_b": None},
        ))
        assert result["differences"] == []

    def test_same_wording_skips_the_model(self):
        result, llm = compare_with("", a=OLD, b=OLD)
        llm.assert_not_called()
        assert result["differences"] == []

    @pytest.mark.parametrize("bad", ["not json", "{}", '{"differences": "none"}', '{"differences": ['])
    def test_unreadable_reply(self, bad):
        with pytest.raises(LLMError):
            compare_with(bad)

    def test_too_long(self):
        with patch("app.services.compare.MAX_PROMPT_CHARS", 100), pytest.raises(DocumentsTooLongError):
            compare_with(reply())


def store_pdf(session_id, pages):
    path = upload_path(session_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    pdf = canvas.Canvas(str(path), pagesize=letter)
    for page in pages:
        for i, line in enumerate(page.splitlines()):
            pdf.drawString(72, 720 - 16 * i, line)
        pdf.showPage()
    pdf.save()


def store_scan(session_id, page):
    """Store a page as a picture, with no text inside the PDF."""
    image = Image.new("RGB", (1700, 1100), "white")
    ImageDraw.Draw(image).text((150, 150), page, fill="black", font=ImageFont.load_default(40), spacing=20)
    buffer = io.BytesIO()
    image.save(buffer, "PNG")
    upload_path(session_id).write_bytes(image_to_pdf(buffer.getvalue()))


@pytest.fixture(scope="module")
def client():
    init_db()
    for session_id in ("cmp-old", "cmp-new", "cmp-no-file", "cmp-blank", "cmp-scan"):
        save_session_sync(session_id, f"{session_id}.pdf", 1, "2026-01-01")
    store_pdf("cmp-old", OLD)
    store_pdf("cmp-new", NEW)
    store_pdf("cmp-blank", [" "])
    store_scan("cmp-scan", NEW[0])
    return TestClient(app)


class TestCompareEndpoint:
    def test_compare(self, client):
        answer = reply({"topic": "Rent", "summary": "Up $150.", "importance": "high",
                        "better_for_reader": "a", "clauses_a": ["A2"], "clauses_b": ["B2"]})
        with patch("app.services.generate._generate_with_retry", return_value=answer):
            response = client.post("/compare", json={"session_id_a": "cmp-old", "session_id_b": "cmp-new"})
        assert response.status_code == 200
        data = response.json()
        assert (data["filename_a"], data["filename_b"]) == ("cmp-old.pdf", "cmp-new.pdf")
        assert "$1,650" in data["differences"][0]["clauses_b"][0]["quote"]

    def test_scanned_document(self, client):
        with patch("app.services.generate._generate_with_retry", return_value=reply()) as llm:
            response = client.post("/compare", json={"session_id_a": "cmp-old", "session_id_b": "cmp-scan"})
        assert response.status_code == 200
        assert "1,650" in llm.call_args.args[1].split("=== DOCUMENT B ===")[1]

    @pytest.mark.parametrize("other, status", [
        ("cmp-old", 400), ("missing", 404), ("cmp-no-file", 409), ("cmp-blank", 400),
    ])
    def test_unusable_documents(self, client, other, status):
        response = client.post("/compare", json={"session_id_a": "cmp-old", "session_id_b": other})
        assert response.status_code == status

    def test_model_failure(self, client):
        with patch("app.services.generate._generate_with_retry", side_effect=LLMError("down")):
            response = client.post("/compare", json={"session_id_a": "cmp-old", "session_id_b": "cmp-new"})
        assert response.status_code == 502
