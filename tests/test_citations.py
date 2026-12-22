"""
Tests for page citations: finding quotes, page-aware chunks and /chat.
"""

import io
import json

import pytest
from fastapi.testclient import TestClient
from reportlab.pdfgen import canvas

from app.core.config import settings
from app.main import app
from app.services import generate
from app.services.chunking_tokens import chunk_pages
from app.services.citations import QuoteFinder, check_quotes

PAGES = [
    "1. Rent\nThe Tenant shall pay $1,500 per\nmonth in ad-\nvance.",
    "",
    "7. Term\nThis Lease renews auto\u00admatically for one year unless the Tenant\u2019s "
    "notice is\nreceived 90 days before the end date.",
]
RENT = "The Tenant shall pay $1,500 per month in advance."
RENEWAL = "renews automatically for one year unless the Tenant's notice"


class TestQuoteFinder:
    def test_ignores_line_breaks_hyphens_and_quote_styles(self):
        finder = QuoteFinder(PAGES)
        assert finder.find(RENT, 1) == {
            "quote": "The Tenant shall pay $1,500 per month in ad- vance.", "page": 1, "page_end": 1}
        assert finder.find(RENEWAL, 3)["page"] == 3

    def test_corrects_a_wrong_page(self):
        assert QuoteFinder(PAGES).find(RENT, 3)["page"] == 1

    def test_prefers_the_claimed_page_when_repeated(self):
        assert QuoteFinder(["Same sentence here."] * 3).find("Same sentence here.", 2)["page"] == 2
        assert QuoteFinder(["Same sentence here."] * 3).find("Same sentence here.")["page"] == 1

    def test_quote_running_onto_the_next_page(self):
        finder = QuoteFinder(["The deposit is", "not refundable."])
        assert finder.find("The deposit is not refundable.", 1) == {
            "quote": "The deposit is not refundable.", "page": 1, "page_end": 2}

    @pytest.mark.parametrize("quote", [
        "The Tenant shall pay $15.00 per month in advance.",
        "The Tenant shall pay a pet fee.",
        "the Tenant",
        "",
    ])
    def test_rejects_wording_that_is_not_there(self, quote):
        assert QuoteFinder(PAGES).find(quote, 1) is None

    def test_chunk_with_page_offsets(self):
        text = "end of page four. Start of page five here."
        finder = QuoteFinder.for_chunk(text, {"page_offsets": json.dumps([[0, 4], [18, 5]])})
        assert finder.find("Start of page five")["page"] == 5
        assert finder.find("page four. Start of") == {
            "quote": "page four. Start of", "page": 4, "page_end": 5}

    def test_chunk_saved_before_page_numbers(self):
        finder = QuoteFinder.for_chunk("An old chunk with no pages.", {"source": "x.pdf"})
        assert finder.find("old chunk with no pages") == {
            "quote": "old chunk with no pages", "page": None, "page_end": None}


class TestCheckQuotes:
    CHUNKS = ["Rent is $900 a month, due on the first.", "Notice must be given in writing."]
    METAS = [{"page_offsets": "[[0, 2]]"}, {"page_offsets": "[[0, 6]]"}]

    def test_quotes_are_checked_and_deduplicated(self):
        quotes = [
            {"excerpt": 2, "quote": "notice must be given in writing"},
            {"excerpt": 1, "quote": "Rent is $900 a month"},
            {"excerpt": 1, "quote": "Rent is $900 a month"},
            {"excerpt": 1, "quote": "Rent is $1000 a month"},
        ]
        assert check_quotes(quotes, self.CHUNKS, self.METAS) == [
            {"quote": "Notice must be given in writing", "page": 6, "page_end": 6},
            {"quote": "Rent is $900 a month", "page": 2, "page_end": 2},
        ]

    def test_wrong_or_missing_excerpt_number_still_finds_the_quote(self):
        for excerpt in (1, 7, None):
            found = check_quotes([{"excerpt": excerpt, "quote": "given in writing"}], self.CHUNKS, self.METAS)
            assert found == [{"quote": "given in writing", "page": 6, "page_end": 6}]


class TestChunkPages:
    def test_pages_are_tracked_across_chunks(self):
        pages = [" ".join(f"p{n}w{i}" for i in range(60)) for n in (1, 3, 4)]
        pages.insert(1, "   ")  # blank page 2 is skipped but keeps the numbering
        chunks = chunk_pages(pages, chunk_size=80, overlap=10)

        assert len(chunks) > 3
        assert chunks[0]["page"] == 1 and chunks[-1]["page_end"] == 4
        for chunk in chunks:
            for at, page in chunk["page_offsets"]:
                assert page in (1, 3, 4)
                piece = chunk["text"][at:].lstrip()
                assert piece.startswith(f"p{page}") or at == 0
            assert chunk["page_offsets"][0] == [0, chunk["page"]]
            assert chunk["page_offsets"][-1][1] == chunk["page_end"]
        assert any(c["page"] != c["page_end"] for c in chunks)  # some cross a page

    def test_blank_document(self):
        assert chunk_pages(["", "  \n"]) == []

    def test_short_document_is_one_chunk(self):
        assert chunk_pages(["Hello there.", "Page two."]) == [{
            "text": "Hello there.\n\nPage two.", "page": 1, "page_end": 2,
            "page_offsets": [[0, 1], [14, 2]],
        }]


@pytest.fixture
def llm(monkeypatch):
    """Set llm.reply to choose the model's answer."""
    class FakeLLM:
        reply = json.dumps({"answer": "Give 90 days' notice.", "quotes": [
            {"excerpt": 1, "quote": "notice is received 90 days before the end date"},
            {"excerpt": 1, "quote": "a sentence the model made up"},
        ]})

        def __call__(self, client, prompt, **kwargs):
            return self.reply

    fake = FakeLLM()
    monkeypatch.setattr(generate, "_generate_with_retry", fake)
    monkeypatch.setattr(generate, "GEMINI_API_KEY", "test-key")
    return fake


@pytest.fixture
def client(tmp_path, monkeypatch, llm):
    monkeypatch.setattr(settings, "upload_dir", str(tmp_path))
    with TestClient(app) as test_client:
        yield test_client


def upload(client):
    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer)
    for text in ("The Tenant shall pay rent monthly.", "",
                 "The lease ends unless notice is received 90 days before the end date."):
        pdf.drawString(40, 700, text)
        pdf.showPage()
    pdf.save()
    response = client.post("/upload", files={"file": ("lease.pdf", buffer.getvalue())})
    assert response.status_code == 200
    return response.json()["session_id"]


class TestChat:
    def test_answer_comes_with_checked_citations(self, client):
        session_id = upload(client)
        response = client.post("/chat", json={"question": "How much notice?", "session_id": session_id})
        assert response.status_code == 200
        assert response.json()["answer"] == "Give 90 days' notice."
        assert response.json()["citations"] == [
            {"quote": "notice is received 90 days before the end date", "page": 3, "page_end": 3}]

        history = client.get(f"/sessions/{session_id}").json()["history"]
        assert history[-1]["citations"] == response.json()["citations"]

    def test_reply_that_is_not_json_is_shown_without_citations(self, client, llm):
        llm.reply = "Plain answer."
        response = client.post("/chat", json={"question": "Notice?", "session_id": upload(client)})
        assert response.json()["answer"] == "Plain answer."
        assert response.json()["citations"] == []
