"""
Tests for config module.
"""

import pytest
import os
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))

from app.core.config import Settings, get_cors_origins


class TestSettings:
    def test_default_values(self):
        """Test that settings have sensible defaults."""
        s = Settings()
        assert s.api_host == "127.0.0.1"
        assert s.api_port == 8000
        assert s.chunk_size == 512
        assert s.chunk_overlap == 50
        assert s.default_n_results == 5
        # collection_name may be overridden by test env
        assert s.collection_name in ("pdf_documents", "test_documents")

    def test_env_override(self, monkeypatch):
        """Test that environment variables override defaults."""
        monkeypatch.setenv("CHUNK_SIZE", "1024")
        monkeypatch.setenv("DEFAULT_N_RESULTS", "10")

        s = Settings()
        assert s.chunk_size == 1024
        assert s.default_n_results == 10

    def test_cors_origins_default(self):
        """Test default CORS origins."""
        origins = get_cors_origins()
        assert "http://localhost:5173" in origins
        assert "http://localhost:3000" in origins

    def test_cors_origins_from_env(self, monkeypatch):
        """Test CORS origins from environment variable."""
        monkeypatch.setenv("CORS_ORIGINS", "https://example.com,https://app.example.com")

        origins = get_cors_origins()
        assert "https://example.com" in origins
        assert "https://app.example.com" in origins

    def test_cors_origins_strips_whitespace(self, monkeypatch):
        """Test that CORS origins are stripped of whitespace."""
        monkeypatch.setenv("CORS_ORIGINS", " https://a.com , https://b.com ")

        origins = get_cors_origins()
        assert "https://a.com" in origins
        assert "https://b.com" in origins