"""
Tests for deadline extraction and calendar export (with a mocked LLM).
"""

import io
import json
from datetime import date

import pytest
from fastapi.testclient import TestClient
from icalendar import Calendar
from reportlab.pdfgen import canvas

from app.core.config import settings
from app.main import app
from app.services import generate
from app.services.calendar_export import _repeat_rule, build_calendar
from app.services.deadlines import (
    DateRule,
    DocumentTooLongError,
    describe,
    dates_in_text,
    extract_deadlines,
    resolve,
)

PAGES = [
    "This lease starts on 1 January 2026 and runs for 12 months.",
    "The Tenant must give 60 days' notice before the end of the term. "
    "Rent is due on the 1st of each month.",
]
NOTICE = {
    "title": "Last day to give notice", "category": "notice", "action": "Tell the landlord.",
    "quote": "give 60 days\u2019 notice before the end of the term", "page": 2,
    "when": {"start": "2026-01-01", "offsets": [
        {"amount": 12, "unit": "months"}, {"amount": -1, "unit": "days"}, {"amount": -60, "unit": "days"}]},
}
RENT = {
    "title": "Rent due", "category": "payment", "quote": "Rent is due on the 1st of each month",
    "page": 2, "when": {"start": "2026-01-01"}, "repeats": "monthly",
}
INVOICE = {
    "title": "Pay the invoice", "category": "payment", "quote": "Pay within 10 days of the invoice",
    "when": None, "depends_on": "Receiving an invoice",
}
INVENTED = {
    "title": "Inspection", "category": "other", "quote": "runs for 12 months",
    "page": 1, "when": {"start": "2026-05-05"},
}


def rule(start, *offsets):
    return DateRule(start=start, offsets=[{"amount": a, "unit": u} for a, u in offsets])


class TestDates:
    def test_month_end_is_clamped(self):
        assert resolve(rule(date(2026, 1, 31), (1, "months"))) == date(2026, 2, 28)
        assert resolve(rule(date(2024, 2, 29), (1, "years"))) == date(2025, 2, 28)

    def test_offsets_apply_in_order(self):
        assert resolve(rule(date(2026, 1, 1), (12, "months"), (-1, "days"), (-60, "days"))) == date(2026, 11, 1)

    def test_business_days_skip_weekends(self):
        assert resolve(rule(date(2026, 1, 2), (1, "business_days"))) == date(2026, 1, 5)  # Fri → Mon
        assert resolve(rule(date(2026, 1, 5), (-1, "business_days"))) == date(2026, 1, 2)

    def test_describe(self):
        assert describe(rule(date(2026, 1, 1))) == ""
        assert describe(rule(date(2026, 1, 1), (12, "months"), (-1, "days"))) == \
            "1 January 2026, plus 12 months, minus 1 day"

    def test_written_dates_are_found(self):
        found = dates_in_text("From 1st of January, 2026 to March 5, 2026; signed 2026-07-15.")
        assert found == {date(2026, 1, 1): False, date(2026, 3, 5): False, date(2026, 7, 15): False}

    def test_numeric_dates_are_ambiguous_until_the_document_settles_it(self):
        assert dates_in_text("Due 03/04/2026.") == {date(2026, 4, 3): True, date(2026, 3, 4): True}
        assert dates_in_text("Due 03/04/2026, signed 25/04/2026.") == \
            {date(2026, 4, 3): False, date(2026, 4, 25): False}

    def test_quote_page(self, llm):
        llm.deadlines = [{**RENT, "page": 1}, {**NOTICE, "quote": "for 12 months. The Tenant must"}]
        rent, notice = extract_deadlines("s1", PAGES)
        assert rent["page"] == 2  # corrected
        assert (notice["page"], notice["page_end"]) == (1, 2)  # across a page break
        assert notice["quote"] == "for 12 months. The Tenant must"


@pytest.fixture
def llm(monkeypatch):
    """Set llm.deadlines to choose the model's answer; llm.calls counts requests."""
    class FakeLLM:
        deadlines = [NOTICE, RENT, INVOICE, INVENTED]
        calls = 0

        def __call__(self, client, prompt, **kwargs):
            self.calls += 1
            if isinstance(self.deadlines, str):
                return self.deadlines
            return "Here you go:\n" + json.dumps({"deadlines": self.deadlines})

    fake = FakeLLM()
    monkeypatch.setattr(generate, "_generate_with_retry", fake)
    monkeypatch.setattr(generate, "GEMINI_API_KEY", "test-key")
    return fake


class TestExtract:
    def test_dates_are_worked_out_and_checked(self, llm):
        llm.deadlines = [NOTICE, RENT, INVOICE, INVENTED, RENT, {"title": ""}]
        found = extract_deadlines("s1", PAGES)

        assert [d["title"] for d in found] == ["Rent due", "Inspection", "Last day to give notice", "Pay the invoice"]
        rent, invented, notice, invoice = found
        assert notice["date"] == "2026-11-01" and notice["page"] == 2 and notice["checks"] == []
        assert notice["quote"] == "give 60 days' notice before the end of the term"  # document's wording
        assert notice["calculation"] == "1 January 2026, plus 12 months, minus 1 day, minus 60 days"
        assert rent["repeats"] == "monthly" and rent["checks"] == []
        assert invented["checks"] == ["5 May 2026 was not found in the document."]
        assert invoice["date"] is None and invoice["page"] is None
        assert invoice["depends_on"] == "Receiving an invoice"
        assert invoice["checks"] == ["This wording was not found in the document."]

    def test_ids_are_stable(self, llm):
        assert [d["id"] for d in extract_deadlines("s1", PAGES)] == \
            [d["id"] for d in extract_deadlines("s1", PAGES)]

    @pytest.mark.parametrize("reply", ["no json here", '{"deadlines": {}}', '{"deadlines": [{"title": ""}]}'])
    def test_unreadable_reply(self, llm, reply):
        llm.deadlines = reply
        with pytest.raises(generate.LLMError):
            extract_deadlines("s1", PAGES)

    def test_no_deadlines(self, llm):
        llm.deadlines = []
        assert extract_deadlines("s1", PAGES) == []

    def test_too_long(self, llm, monkeypatch):
        monkeypatch.setattr("app.services.deadlines.MAX_DOCUMENT_CHARS", 10)
        with pytest.raises(DocumentTooLongError):
            extract_deadlines("s1", PAGES)
        assert llm.calls == 0


class TestCalendar:
    def test_dated_deadlines_become_all_day_events(self, llm):
        deadlines = extract_deadlines("s1", PAGES)
        cal = Calendar.from_ical(build_calendar(deadlines, "lease.pdf"))
        events = {str(e["summary"]): e for e in cal.walk("VEVENT")}

        assert set(events) == {"Rent due", "Inspection", "Last day to give notice"}
        notice = events["Last day to give notice"]
        assert notice.decoded("dtstart") == date(2026, 11, 1)
        assert notice.decoded("dtend") == date(2026, 11, 2)
        assert len(notice.walk("VALARM")) == 2
        assert "lease.pdf, page 2" in str(notice["description"])
        assert "Found by AI" in str(notice["description"])
        assert events["Rent due"]["rrule"]["FREQ"] == ["MONTHLY"]
        assert len(events["Rent due"].walk("VALARM")) == 1

    def test_repeats_on_the_31st_fall_back_to_the_months_last_day(self):
        rule = _repeat_rule({"repeats": "quarterly", "repeat_until": "2027-01-31"}, date(2026, 1, 31))
        assert rule == {"FREQ": "MONTHLY", "INTERVAL": 3, "BYMONTHDAY": [28, 29, 30, 31],
                        "BYSETPOS": -1, "UNTIL": date(2027, 1, 31)}


@pytest.fixture
def client(tmp_path, monkeypatch, llm):
    monkeypatch.setattr(settings, "upload_dir", str(tmp_path))
    with TestClient(app) as test_client:
        yield test_client


def upload(client):
    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer)
    for text in PAGES:
        pdf.drawString(40, 700, text[:90])
        pdf.drawString(40, 680, text[90:])
        pdf.showPage()
    pdf.save()
    response = client.post("/upload", files={"file": ("lease.pdf", buffer.getvalue())})
    assert response.status_code == 200
    return response.json()["session_id"]


class TestRoutes:
    def test_found_once_then_saved(self, client, llm):
        session_id = upload(client)
        first = client.post(f"/sessions/{session_id}/deadlines")
        assert first.status_code == 200
        assert first.json()["filename"] == "lease.pdf"
        assert len(first.json()["deadlines"]) == 4

        assert client.post(f"/sessions/{session_id}/deadlines").json() == first.json()
        assert llm.calls == 1
        client.post(f"/sessions/{session_id}/deadlines?refresh=true")
        assert llm.calls == 2

    def test_model_failure(self, client, llm):
        llm.deadlines = "nonsense"
        assert client.post(f"/sessions/{upload(client)}/deadlines").status_code == 502

    def test_export(self, client):
        session_id = upload(client)
        assert client.get(f"/sessions/{session_id}/deadlines.ics").status_code == 404

        deadlines = client.post(f"/sessions/{session_id}/deadlines").json()["deadlines"]
        response = client.get(f"/sessions/{session_id}/deadlines.ics")
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/calendar")
        assert len(Calendar.from_ical(response.content).walk("VEVENT")) == 3

        notice = next(d for d in deadlines if d["category"] == "notice")
        one = client.get(f"/sessions/{session_id}/deadlines.ics", params={"ids": [notice["id"]]})
        assert [str(e["summary"]) for e in Calendar.from_ical(one.content).walk("VEVENT")] == [notice["title"]]

        undated = next(d for d in deadlines if d["date"] is None)
        assert client.get(f"/sessions/{session_id}/deadlines.ics", params={"ids": [undated["id"]]}).status_code == 400

    def test_unknown_or_deleted_session(self, client):
        assert client.post("/sessions/nope/deadlines").status_code == 404
        session_id = upload(client)
        client.post(f"/sessions/{session_id}/deadlines")
        assert client.delete(f"/sessions/{session_id}").status_code == 200
        assert client.get(f"/sessions/{session_id}/deadlines.ics").status_code == 404
