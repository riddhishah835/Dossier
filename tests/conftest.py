"""
pytest configuration and fixtures.
"""

import os
import shutil
import tempfile
from pathlib import Path

import pytest

# Settings are read once, when the app is first imported, so the test values
# must be in place before any test module imports it. Otherwise the tests
# would read and write the real database.
_TMP = Path(tempfile.mkdtemp(prefix="dossier-tests-"))
os.environ.update({
    "DB_PATH": str(_TMP / "test_app.db"),
    "CHROMA_PATH": str(_TMP / "test_chroma_db"),
    "UPLOAD_DIR": str(_TMP / "uploads"),
    "COLLECTION_NAME": "test_documents",
    "LOG_LEVEL": "DEBUG",
    "LOG_FORMAT": "console",
    "GEMINI_API_KEY": "test-key-for-testing",
    "DOSSIER_ACCESS_KEY": "",
    "PRIVATE_MODE": "false",
})


@pytest.fixture(scope="session", autouse=True)
def _remove_temp_dir():
    yield
    shutil.rmtree(_TMP, ignore_errors=True)


@pytest.fixture(autouse=True)
def _no_real_briefs(monkeypatch):
    """Uploading starts a brief, which must not call the real model."""
    from app.services import brief, generate

    def offline(pages):
        raise generate.LLMError("offline in tests")

    monkeypatch.setattr(brief, "create_brief", offline)


@pytest.fixture(scope="session")
def test_db_path():
    """Provide a test database path."""
    return os.environ["DB_PATH"]
