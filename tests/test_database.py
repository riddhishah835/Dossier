"""
Tests for database module.
"""

import pytest
import uuid
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))

from app.core.database import (
    init_db,
    save_session_sync as save_session,
    get_session_sync as get_session,
    list_sessions_sync as list_sessions,
    update_history_sync as update_history,
    delete_session_sync as delete_session,
)


def unique_session_id(prefix: str = "test") -> str:
    """Generate a unique session ID for test isolation."""
    return f"{prefix}-{uuid.uuid4().hex[:8]}"


class TestDatabase:
    def test_init_db_creates_table(self, test_db_path):
        """Test that init_db creates the sessions table."""
        init_db()

    def test_save_and_get_session(self, test_db_path):
        """Test saving and retrieving a session."""
        session_id = unique_session_id()
        filename = "test.pdf"
        chunk_count = 5
        uploaded_at = "2024-01-01T00:00:00"

        save_session(session_id, filename, chunk_count, uploaded_at)

        session = get_session(session_id)
        assert session is not None
        assert session["filename"] == filename
        assert session["chunk_count"] == chunk_count
        assert session["uploaded_at"] == uploaded_at
        assert session["history"] == []

    def test_get_nonexistent_session(self, test_db_path):
        """Test getting a session that doesn't exist."""
        session = get_session("nonexistent-" + uuid.uuid4().hex[:8])
        assert session is None

    def test_list_sessions(self, test_db_path):
        """Test listing sessions."""
        sess1 = unique_session_id("sess1")
        sess2 = unique_session_id("sess2")

        save_session(sess1, "doc1.pdf", 3, "2024-01-01T00:00:00")
        save_session(sess2, "doc2.pdf", 5, "2024-01-02T00:00:00")

        sessions = list_sessions()
        session_ids = [s["session_id"] for s in sessions]
        assert sess1 in session_ids
        assert sess2 in session_ids

        # Check ordering (newest first)
        idx1 = session_ids.index(sess1)
        idx2 = session_ids.index(sess2)
        assert idx2 < idx1  # sess2 is newer, should come first

    def test_update_history(self, test_db_path):
        """Test updating session history."""
        session_id = unique_session_id()
        save_session(session_id, "test.pdf", 2, "2024-01-01T00:00:00")

        history = [
            {"role": "user", "content": "Hello"},
            {"role": "assistant", "content": "Hi there!"},
        ]
        update_history(session_id, history)

        session = get_session(session_id)
        assert session["history"] == history

    def test_delete_session(self, test_db_path):
        """Test deleting a session."""
        session_id = unique_session_id()
        save_session(session_id, "test.pdf", 1, "2024-01-01T00:00:00")

        assert get_session(session_id) is not None

        deleted = delete_session(session_id)
        assert deleted is True

        assert get_session(session_id) is None

    def test_delete_nonexistent_session(self, test_db_path):
        """Test deleting a session that doesn't exist."""
        deleted = delete_session("nonexistent-" + uuid.uuid4().hex[:8])
        assert deleted is False

    def test_history_persistence(self, test_db_path):
        """Test that history persists across get/update cycles."""
        session_id = unique_session_id()
        save_session(session_id, "test.pdf", 1, "2024-01-01T00:00:00")

        update_history(session_id, [{"role": "user", "content": "Q1"}])
        session = get_session(session_id)
        assert len(session["history"]) == 1

        update_history(session_id, [
            {"role": "user", "content": "Q1"},
            {"role": "assistant", "content": "A1"},
            {"role": "user", "content": "Q2"},
        ])
        session = get_session(session_id)
        assert len(session["history"]) == 3