"""
Tests for the contract brief (with a mocked LLM).
"""

import io
import json

import pytest
from fastapi.testclient import TestClient
from reportlab.pdfgen import canvas

from app.core import database
from app.core.config import settings
from app.main import app
from app.services import generate
from app.services.brief import QuoteFinder, create_brief

PAGES = [
    "1. Rent\nThe Tenant shall pay $1,500 per\nmonth in ad-\nvance.",
    "",
    "7. Term\nThis Lease renews auto\u00admatically for one year unless the Tenant\u2019s "
    "notice is\nreceived 90 days before the end date.",
]
RENT = {"text": "Rent is $1,500.", "clause": "1", "page": 1,
        "quote": "The Tenant shall pay $1,500 per month in advance."}
RENEWAL = {"text": "It renews by itself.", "clause": "7", "page": 3, "kind": "auto_renewal",
           "severity": "high", "quote": "renews automatically for one year unless the Tenant's notice"}


def reply(**fields):
    return json.dumps({
        "is_contract": True, "document_type": "Lease", "summary": "A one-year lease.",
        "costs": [], "obligations": [], "cancellation": [], "penalties": [], "red_flags": [],
        **fields,
    })


@pytest.fixture
def llm(monkeypatch):
    """Set llm.reply to choose the model's answer; llm.prompts has what it was sent."""
    class FakeLLM:
        reply = reply(costs=[RENT], red_flags=[RENEWAL])
        prompts = []

        def __call__(self, client, prompt, **kwargs):
            self.prompts = [*self.prompts, prompt]
            if isinstance(self.reply, Exception):
                raise self.reply
            return self.reply

    fake = FakeLLM()
    monkeypatch.setattr(generate, "_generate_with_retry", fake)
    monkeypatch.setattr(generate, "GEMINI_API_KEY", "test-key")
    return fake


class TestQuoteFinder:
    def test_ignores_line_breaks_hyphens_and_quote_styles(self):
        finder = QuoteFinder(PAGES)
        assert finder.find(RENT["quote"], 1) == (
            "The Tenant shall pay $1,500 per month in ad- vance.", 1)
        assert finder.find(RENEWAL["quote"], 3)[1] == 3

    def test_corrects_a_wrong_page(self):
        assert QuoteFinder(PAGES).find(RENT["quote"], 3)[1] == 1

    def test_prefers_the_claimed_page_when_repeated(self):
        assert QuoteFinder(["Same sentence here."] * 3).find("Same sentence here.", 2)[1] == 2

    def test_quote_running_onto_the_next_page(self):
        finder = QuoteFinder(["The deposit is", "not refundable."])
        assert finder.find("The deposit is not refundable.", 1) == (
            "The deposit is not refundable.", 1)

    @pytest.mark.parametrize("quote", [
        "The Tenant shall pay $15.00 per month in advance.",
        "The Tenant shall pay a pet fee.",
        "the Tenant",
        "",
    ])
    def test_rejects_wording_that_is_not_there(self, quote):
        assert QuoteFinder(PAGES).find(quote, 1) is None


class TestCreateBrief:
    def test_invented_points_are_left_out_and_counted(self, llm):
        llm.reply = reply(costs=[RENT, {**RENT, "quote": "A $99 admin fee applies monthly."}])
        brief = create_brief(PAGES)
        assert [p["page"] for p in brief["costs"]] == [1]
        assert brief["dropped_points"] == 1

    def test_serious_red_flags_come_first(self, llm):
        llm.reply = reply(red_flags=[{**RENEWAL, "severity": "medium"}, RENEWAL])
        assert [f["severity"] for f in create_brief(PAGES)["red_flags"]] == ["high", "medium"]

    def test_blank_pages_are_reported_and_keep_numbering(self, llm):
        assert create_brief(PAGES)["blank_pages"] == [2]
        assert "[PAGE 3]\n7. Term" in llm.prompts[0]

    def test_long_document_is_cut_at_a_page_and_says_so(self, llm, monkeypatch):
        monkeypatch.setattr(settings, "brief_max_chars", len(PAGES[0]))
        brief = create_brief(PAGES)
        assert (brief["pages_read"], brief["page_count"]) == (2, 3)
        assert "7. Term" not in llm.prompts[0]
        assert brief["red_flags"] == []

    def test_non_contract_has_no_points(self, llm):
        llm.reply = reply(is_contract=False, costs=[RENT])
        brief = create_brief(PAGES)
        assert not brief["is_contract"] and brief["costs"] == []

    def test_unreadable_reply(self, llm):
        llm.reply = '{"is_contract": true'
        with pytest.raises(generate.LLMError):
            create_brief(PAGES)


@pytest.fixture
def client(tmp_path, monkeypatch, llm):
    # Undo the suite-wide stub: here the model itself is faked instead
    monkeypatch.setattr("app.services.brief.create_brief", create_brief)
    monkeypatch.setattr(settings, "upload_dir", str(tmp_path))
    with TestClient(app) as test_client:
        yield test_client


def upload(client):
    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer)
    for text in ("Cover page of the lease.", RENT["quote"], RENEWAL["quote"]):
        pdf.drawString(40, 700, text)
        pdf.showPage()
    pdf.save()
    response = client.post("/upload", files={"file": ("lease.pdf", buffer.getvalue())})
    assert response.status_code == 200
    return response.json()["session_id"]


class TestBriefRoutes:
    def test_upload_writes_a_brief_with_real_pages(self, client):
        state = client.get(f"/sessions/{upload(client)}/brief").json()
        assert state["status"] == "ready"
        assert state["brief"]["costs"][0]["page"] == 2
        assert state["brief"]["red_flags"][0]["page"] == 3

    def test_failure_keeps_the_upload_and_can_be_retried(self, client, llm):
        good, llm.reply = llm.reply, generate.MissingAPIKeyError("no key")
        session_id = upload(client)
        state = client.get(f"/sessions/{session_id}/brief").json()
        assert state["status"] == "failed" and "GEMINI_API_KEY" in state["error"]

        llm.reply = good
        assert client.post(f"/sessions/{session_id}/brief").status_code == 202
        assert client.get(f"/sessions/{session_id}/brief").json()["status"] == "ready"

    def test_a_pending_brief_is_not_started_twice(self, client, llm):
        session_id = upload(client)
        assert database.start_brief(session_id)
        calls = len(llm.prompts)
        assert client.post(f"/sessions/{session_id}/brief").json()["status"] == "pending"
        assert len(llm.prompts) == calls

    def test_restart_frees_an_interrupted_brief(self, client):
        session_id = upload(client)
        database.start_brief(session_id)
        with TestClient(app) as restarted:
            assert restarted.get(f"/sessions/{session_id}/brief").json()["status"] == "failed"

    def test_older_document(self, client, tmp_path):
        session_id = upload(client)
        (tmp_path / f"{session_id}.pdf").unlink()
        assert client.post(f"/sessions/{session_id}/brief").status_code == 409

    def test_deleted_document_takes_its_brief_along(self, client):
        session_id = upload(client)
        client.delete(f"/sessions/{session_id}")
        database.finish_brief(session_id, error="finished too late")
        assert database.get_brief(session_id)["status"] == "none"
        assert client.get(f"/sessions/{session_id}/brief").status_code == 404
        assert client.post(f"/sessions/{session_id}/brief").status_code == 404
