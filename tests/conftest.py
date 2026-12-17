"""
pytest configuration and fixtures.
"""

import pytest
import tempfile
import os
import shutil
from pathlib import Path


@pytest.fixture(scope="session")
def temp_dir():
    """Create a temporary directory for tests."""
    tmp = tempfile.mkdtemp()
    yield Path(tmp)
    shutil.rmtree(tmp, ignore_errors=True)


@pytest.fixture(scope="session")
def test_db_path(temp_dir):
    """Provide a test database path."""
    return str(temp_dir / "test_app.db")


@pytest.fixture(scope="session")
def test_chroma_path(temp_dir):
    """Provide a test ChromaDB path."""
    return str(temp_dir / "test_chroma_db")


@pytest.fixture(autouse=True)
def setup_env(test_db_path, test_chroma_path, monkeypatch):
    """Set up environment variables for tests."""
    monkeypatch.setenv("DB_PATH", test_db_path)
    monkeypatch.setenv("CHROMA_PATH", test_chroma_path)
    monkeypatch.setenv("COLLECTION_NAME", "test_documents")
    monkeypatch.setenv("LOG_LEVEL", "DEBUG")
    monkeypatch.setenv("LOG_FORMAT", "console")
    monkeypatch.setenv("GEMINI_API_KEY", "test-key-for-testing")
    yield