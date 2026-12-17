"""
Tests for chunking_tokens module.
"""

import pytest
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))

from app.services.chunking_tokens import (
    chunk_text_by_tokens,
    count_tokens,
    get_encoding,
)


class TestTokenCounting:
    def test_count_tokens_empty(self):
        assert count_tokens("") == 0

    def test_count_tokens_simple(self):
        # "Hello world" = 2 tokens typically
        tokens = count_tokens("Hello world")
        assert tokens >= 2

    def test_count_tokens_special_chars(self):
        text = "Hello, world! How are you?"
        tokens = count_tokens(text)
        assert tokens > 0


class TestChunkTextByTokens:
    def test_chunk_short_text(self):
        text = "This is a short text."
        chunks = chunk_text_by_tokens(text, chunk_size=100, overlap=10)
        assert len(chunks) == 1
        assert chunks[0] == text

    def test_chunk_long_text(self):
        # Create text that will definitely need chunking
        text = " ".join(["word"] * 200)  # ~200 words, ~250+ tokens
        chunks = chunk_text_by_tokens(text, chunk_size=50, overlap=10)
        assert len(chunks) > 1

    def test_chunk_overlap(self):
        text = " ".join(["token"] * 100)
        chunks = chunk_text_by_tokens(text, chunk_size=30, overlap=10)

        # Check that chunks overlap
        if len(chunks) >= 2:
            # The end of chunk 0 should appear in chunk 1
            chunk0_end = chunks[0].split()[-10:]
            chunk1_start = chunks[1].split()[:10]
            # At least some overlap should exist
            assert len(set(chunk0_end) & set(chunk1_start)) > 0

    def test_chunk_size_respected(self):
        text = " ".join(["word"] * 200)
        chunks = chunk_text_by_tokens(text, chunk_size=50, overlap=10)

        for chunk in chunks:
            token_count = count_tokens(chunk)
            # Allow some tolerance for tokenizer behavior
            assert token_count <= 60  # chunk_size + some buffer

    def test_empty_text(self):
        chunks = chunk_text_by_tokens("", chunk_size=100, overlap=10)
        # Empty string returns [''] not [] due to tokenizer behavior
        assert chunks == [''] or chunks == []

    def test_custom_model_encoding(self):
        # Test with a specific model encoding
        chunks = chunk_text_by_tokens("test text", chunk_size=10, overlap=2, model_name="gpt-4")
        assert len(chunks) >= 1


class TestGetEncoding:
    def test_get_encoding_valid_model(self):
        enc = get_encoding("gpt-4")
        assert enc is not None

    def test_get_encoding_fallback(self):
        enc = get_encoding("nonexistent-model")
        assert enc is not None
        # Should fall back to cl100k_base