"""
Tests for FastAPI endpoints.
"""

import pytest
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))
from fastapi.testclient import TestClient
from app.core.config import settings
from app.core.security import check_bind_is_safe
from app.main import app


@pytest.fixture
def client():
    """Create a test client."""
    with TestClient(app) as test_client:  # "with" runs startup, which creates the DB
        yield test_client


class TestHealthEndpoint:
    def test_health_check(self, client):
        response = client.get("/health")
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "ok"
        assert "chromadb" in data


class TestSessionsEndpoints:
    def test_list_sessions_empty(self, client):
        response = client.get("/sessions")
        assert response.status_code == 200
        data = response.json()
        assert "sessions" in data
        assert isinstance(data["sessions"], list)

    def test_get_session_not_found(self, client):
        response = client.get("/sessions/nonexistent")
        assert response.status_code == 404

    def test_delete_session_not_found(self, client):
        response = client.delete("/sessions/nonexistent")
        assert response.status_code == 404


class TestUploadEndpoint:
    def test_upload_non_pdf_rejected(self, client):
        files = {"file": ("test.txt", b"not a pdf", "text/plain")}
        response = client.post("/upload", files=files)
        assert response.status_code == 400
        assert "ONLY PDF FILES" in response.json()["detail"]

    def test_upload_empty_file(self, client):
        files = {"file": ("empty.pdf", b"", "application/pdf")}
        response = client.post("/upload", files=files)
        # Should fail because no readable text
        assert response.status_code == 400


class TestChatEndpoint:
    def test_chat_missing_session(self, client):
        response = client.post("/chat", json={
            "question": "test question",
            "session_id": "nonexistent"
        })
        assert response.status_code == 400
        assert "NO DOCUMENT LOADED" in response.json()["detail"]

    def test_chat_invalid_request(self, client):
        response = client.post("/chat", json={})
        assert response.status_code == 422  # Validation error


class TestExplainEndpoint:
    def test_explain_empty_text(self, client):
        response = client.post("/explain", json={"text": ""})
        assert response.status_code == 400
        assert "NO TEXT PROVIDED" in response.json()["detail"]

    def test_explain_whitespace_only(self, client):
        response = client.post("/explain", json={"text": "   \n\t  "})
        assert response.status_code == 400


def make_pdf(text="Rent is 900, due on the first."):
    import io
    from reportlab.pdfgen import canvas

    buffer = io.BytesIO()
    page = canvas.Canvas(buffer)
    page.drawString(50, 700, text)
    page.save()
    return buffer.getvalue()


@pytest.fixture
def uploads(tmp_path, monkeypatch):
    """Point uploads at a folder that doesn't exist yet, and create the DB."""
    from app.core.database import init_db

    init_db()
    folder = tmp_path / "files" / "uploads"
    monkeypatch.setattr(settings, "upload_dir", str(folder))
    return folder


class TestUploadStorage:
    def test_filename_cannot_escape_upload_folder(self, client, uploads, tmp_path):
        response = client.post(
            "/upload", files={"file": ("../escaped.pdf", make_pdf(), "application/pdf")}
        )
        assert response.status_code == 200
        stored = [p for p in tmp_path.rglob("*") if p.is_file()]
        assert stored == [uploads / f"{response.json()['session_id']}.pdf"]

    def test_delete_removes_the_file(self, client, uploads):
        response = client.post(
            "/upload", files={"file": ("a.pdf", make_pdf(), "application/pdf")}
        )
        session_id = response.json()["session_id"]
        assert client.delete(f"/sessions/{session_id}").status_code == 200
        assert list(uploads.iterdir()) == []


class TestCors:
    def preflight(self, client, origin):
        return client.options("/chat", headers={
            "Origin": origin,
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type,x-access-key",
        })

    def test_extension_allowed(self, client):
        assert self.preflight(client, "chrome-extension://" + "a" * 32).status_code == 200

    def test_other_sites_blocked(self, client):
        assert self.preflight(client, "https://evil.example").status_code == 400


class TestAccessKey:
    @pytest.fixture(autouse=True)
    def with_key(self, monkeypatch):
        monkeypatch.setattr(settings, "access_key", "s3cret")

    @pytest.mark.parametrize("headers", [{}, {"X-Access-Key": "wrong"}])
    def test_rejected_without_the_key(self, client, headers):
        assert client.get("/sessions", headers=headers).status_code == 401
        assert client.get("/sessions/abc", headers=headers).status_code == 401
        assert client.post("/explain", json={"text": "hi"}, headers=headers).status_code == 401

    def test_accepted_with_the_key(self, client, uploads):
        assert client.get("/sessions", headers={"X-Access-Key": "s3cret"}).status_code == 200

    def test_health_stays_public(self, client):
        assert client.get("/health").status_code == 200


def test_network_bind_needs_a_key(monkeypatch):
    monkeypatch.setattr(settings, "access_key", "")
    check_bind_is_safe("127.0.0.1")
    with pytest.raises(SystemExit):
        check_bind_is_safe("0.0.0.0")
    monkeypatch.setattr(settings, "access_key", "s3cret")
    check_bind_is_safe("0.0.0.0")
