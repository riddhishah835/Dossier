"""
Tests for private mode, against a fake Ollama server on this computer.
"""

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from unittest.mock import patch

import pytest

from app.core.config import settings
from app.services.brief import create_brief
from app.services.generate import LLMError, explain_text, generate_answer


@pytest.fixture(autouse=True)
def no_gemini():
    """Fail any test in which private mode touches Gemini."""
    with patch("app.services.generate.genai.Client") as gemini:
        yield
        gemini.assert_not_called()


@pytest.fixture
def ollama(monkeypatch):
    """A fake Ollama. Set replies[path] to (status, body); see requests."""

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            server.requests.append((self.path, body))
            status, reply = server.replies[self.path]
            payload = json.dumps(reply).encode()
            self.send_response(status)
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    server.requests = []
    server.replies = {
        "/api/show": (200, {}),
        "/api/chat": (200, {"message": {"content": " Rent is due monthly.\n"}}),
    }
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setattr(settings, "private_mode", True)
    monkeypatch.setattr(settings, "local_llm_url", f"http://127.0.0.1:{server.server_port}")
    yield server
    server.shutdown()
    server.server_close()


def test_answer_comes_from_local_model(ollama):
    assert generate_answer("When is rent due?", ["Rent: monthly"]) == "Rent is due monthly."

    path, body = ollama.requests[-1]
    assert path == "/api/chat"
    assert body["model"] == settings.local_llm_model
    assert body["options"]["num_ctx"] == settings.local_llm_context
    assert "Rent: monthly" in body["messages"][0]["content"]


def test_explain_uses_local_model(ollama):
    assert explain_text("Lessee shall remit rent") == "Rent is due monthly."


def test_proxy_settings_are_ignored(ollama, monkeypatch):
    for name in ("NO_PROXY", "no_proxy"):
        monkeypatch.delenv(name, raising=False)
    for name in ("HTTP_PROXY", "http_proxy", "ALL_PROXY", "all_proxy"):
        monkeypatch.setenv(name, "http://127.0.0.1:1")
    assert explain_text("text") == "Rent is due monthly."


@pytest.mark.parametrize("url", [
    "http://192.168.1.20:11434",
    "https://ollama.com",
    "http://localhost@example.com",
    "http://localhost.example.com",
    "localhost:11434",
])
def test_other_machines_are_refused(ollama, monkeypatch, url):
    monkeypatch.setattr(settings, "local_llm_url", url)
    with pytest.raises(LLMError, match="only uses a model on this computer"):
        explain_text("secret")


@pytest.mark.parametrize("model", ["gemma4:cloud", "gpt-oss:120b-cloud", "gemma4:CLOUD "])
def test_online_models_are_refused_by_name(ollama, monkeypatch, model):
    monkeypatch.setattr(settings, "local_llm_model", model)
    with pytest.raises(LLMError, match="online service"):
        explain_text("secret")
    assert ollama.requests == []


def test_renamed_online_model_never_gets_the_prompt(ollama):
    ollama.replies["/api/show"] = (200, {"remote_host": "https://ollama.com:443"})
    with pytest.raises(LLMError, match="online service"):
        explain_text("secret")
    assert "secret" not in json.dumps(ollama.requests)


@pytest.mark.parametrize("path, reply, message", [
    ("/api/show", (404, {"error": "model not found"}), "ollama pull"),
    ("/api/chat", (400, {"error": "input too long"}), "input too long"),
    ("/api/chat", (200, {"message": {"content": ""}}), "empty answer"),
])
def test_failures_are_reported(ollama, path, reply, message):
    ollama.replies[path] = reply
    with pytest.raises(LLMError, match=message):
        explain_text("text")


def test_ollama_not_running(monkeypatch):
    monkeypatch.setattr(settings, "private_mode", True)
    monkeypatch.setattr(settings, "local_llm_url", "http://127.0.0.1:1")
    with pytest.raises(LLMError, match="Is it running"):
        explain_text("text")


def test_brief_asks_local_model_for_its_json_schema(ollama):
    reply = {"is_contract": False, "document_type": "letter", "summary": "A letter.",
             "costs": [], "obligations": [], "cancellation": [], "penalties": [], "red_flags": []}
    ollama.replies["/api/chat"] = (200, {"message": {"content": json.dumps(reply)}})

    brief = create_brief(["Dear tenant, hello."])

    assert brief["is_contract"] is False
    _, body = ollama.requests[-1]
    assert "is_contract" in body["format"]["properties"]
