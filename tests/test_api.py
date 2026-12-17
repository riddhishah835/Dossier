"""
Tests for FastAPI endpoints.
"""

import pytest
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))
from fastapi.testclient import TestClient
from app.main import app


@pytest.fixture
def client():
    """Create a test client."""
    return TestClient(app)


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