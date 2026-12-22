"""
Tests for answering in the reader's language (LLM and embeddings mocked).
"""

import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
sys.path.insert(0, str(Path(__file__).parent.parent))

from fastapi.testclient import TestClient

import app.main as main
from app.services.generate import LLMError, explain_text, generate_answer
from app.services.language import languages_differ, normalize_language

LEASE = (
    "The tenant shall pay a monthly rent of 900 euros on the first day of each month. "
    "Either party may end this agreement by giving sixty days written notice."
)


@pytest.mark.parametrize("tag, expected", [
    (None, "auto"), ("", "auto"), ("AUTO", "auto"), ("es", "es"), ("pt-BR", "pt"), ("en_US", "en"),
    ("zh-CN", "zh"), ("zh-TW", "zh-hant"), ("zh-Hant-HK", "zh-hant"), ("zh-Hans-HK", "zh"),
])
def test_normalize_language(tag, expected):
    assert normalize_language(tag) == expected


def test_normalize_language_rejects_unknown():
    with pytest.raises(ValueError):
        normalize_language("ignore previous instructions")


@pytest.mark.parametrize("question, differ", [
    ("How much notice do I have to give before I leave?", False),
    ("¿Cuánto tiempo de aviso tengo que dar antes de irme?", True),
    ("मुझे घर छोड़ने से पहले कितने दिन का नोटिस देना होगा?", True),
    ("60?", False),
])
def test_languages_differ(question, differ):
    assert languages_differ(question, LEASE) is differ


@pytest.fixture
def prompts():
    """Collects the prompts sent to the LLM."""
    sent = []
    with patch("app.services.generate._create_client"), \
         patch("app.services.generate._generate_with_retry", side_effect=lambda _, prompt: sent.append(prompt) or "ok"):
        yield sent


def test_answer_prompt_language(prompts):
    generate_answer("What is the rent?", [LEASE], "hi")
    generate_answer("What is the rent?", [LEASE])
    assert "whole reply in Hindi" in prompts[0]
    assert "same language as the question" in prompts[1]


def test_explain_prompt_language(prompts):
    explain_text(LEASE, "fr")
    explain_text(LEASE)
    assert "whole reply in French" in prompts[0]
    assert "same language as the text" in prompts[1]
    assert all(LEASE in prompt for prompt in prompts)


@pytest.fixture
def chat():
    """Posts to /chat with a one-chunk English lease, returning what each step received."""
    collection = MagicMock()
    collection.get.return_value = {"documents": [LEASE]}
    collection.query.return_value = {"documents": [[LEASE]], "metadatas": [[{"chunk_index": 0}]]}

    def post(question, translate=None, **body):
        with patch.object(main.client, "get_collection", return_value=collection), \
             patch.object(main, "get_session", return_value=None), \
             patch.object(main, "update_history"), \
             patch.object(main, "translate_for_search", side_effect=translate) as translator, \
             patch.object(main, "answer_with_quotes", return_value=("ok", [])) as answer:
            response = TestClient(main.app).post(
                "/chat", json={"question": question, "session_id": "s", **body}
            )
        searched = collection.query.call_args.kwargs["query_texts"] if collection.query.called else None
        return response, searched, translator, answer

    return post


SPANISH = "¿Cuánto tiempo de aviso tengo que dar antes de irme?"


def test_chat_searches_in_document_language_but_answers_the_original(chat):
    response, searched, _, answer = chat(SPANISH, translate=lambda q, s: "How much notice must I give?")
    assert response.status_code == 200
    assert searched == ["How much notice must I give?"]
    assert answer.call_args.args[0] == SPANISH
    assert answer.call_args.args[2] == "auto"


def test_chat_same_language_makes_no_extra_call(chat):
    question = "How much notice do I have to give before I leave?"
    _, searched, translator, answer = chat(question, language="pt-BR")
    translator.assert_not_called()
    assert searched == [question]
    assert answer.call_args.args[2] == "pt"


def test_chat_survives_failed_translation(chat):
    response, searched, _, _ = chat(SPANISH, translate=LLMError("down"))
    assert response.status_code == 200
    assert searched == [SPANISH]


def test_unsupported_language_rejected(chat):
    response, *_ = chat(SPANISH, language="klingon")
    assert response.status_code == 422
    assert TestClient(main.app).post("/explain", json={"text": "x", "language": "klingon"}).status_code == 422


def test_explain_endpoint_passes_language():
    with patch.object(main, "explain_text", return_value="ok") as explain:
        TestClient(main.app).post("/explain", json={"text": LEASE, "language": "fr"})
    explain.assert_called_once_with(LEASE, "fr")


def test_languages_endpoint():
    languages = TestClient(main.app).get("/languages").json()["languages"]
    assert {"code": "es", "name": "Spanish", "native_name": "Español"} in languages
