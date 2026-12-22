"""
database.py

Async SQLite database layer with connection pooling using aiosqlite.
Provides session persistence for the RAG application.
"""

import json
import aiosqlite
from contextlib import asynccontextmanager
from app.core.config import settings

_DB_POOL: aiosqlite.Connection | None = None


async def get_db() -> aiosqlite.Connection:
    """Get or create the database connection (singleton pool)."""
    global _DB_POOL
    if _DB_POOL is None:
        _DB_POOL = await aiosqlite.connect(settings.db_path)
        _DB_POOL.row_factory = aiosqlite.Row
        await _init_db(_DB_POOL)
    return _DB_POOL


async def _init_db(conn: aiosqlite.Connection) -> None:
    """Initialize database schema."""
    await conn.execute("""
        CREATE TABLE IF NOT EXISTS sessions(
            session_id TEXT PRIMARY KEY,
            filename TEXT NOT NULL,
            chunk_count INTEGER NOT NULL,
            uploaded_at TEXT NOT NULL,
            history TEXT NOT NULL
        )
    """)
    await conn.execute("""
        CREATE TABLE IF NOT EXISTS deadlines(
            session_id TEXT PRIMARY KEY,
            items TEXT NOT NULL
        )
    """)
    await conn.commit()


async def close_db() -> None:
    """Close the database connection pool."""
    global _DB_POOL
    if _DB_POOL is not None:
        await _DB_POOL.close()
        _DB_POOL = None


@asynccontextmanager
async def db_transaction():
    """Context manager for database transactions."""
    conn = await get_db()
    try:
        yield conn
        await conn.commit()
    except Exception:
        await conn.rollback()
        raise


async def save_session(session_id: str, filename: str, chunk_count: int, uploaded_at: str) -> None:
    """Save a new session to the database."""
    async with db_transaction() as conn:
        await conn.execute(
            """INSERT INTO sessions (session_id, filename, chunk_count, uploaded_at, history)
               VALUES (?, ?, ?, ?, ?)""",
            (session_id, filename, chunk_count, uploaded_at, json.dumps([])),
        )


async def get_session(session_id: str) -> dict | None:
    """Retrieve a session by ID."""
    conn = await get_db()
    cursor = await conn.execute(
        "SELECT filename, chunk_count, uploaded_at, history FROM sessions WHERE session_id = ?",
        (session_id,),
    )
    row = await cursor.fetchone()
    if row is None:
        return None
    return {
        "filename": row["filename"],
        "chunk_count": row["chunk_count"],
        "uploaded_at": row["uploaded_at"],
        "history": json.loads(row["history"]),
    }


async def list_sessions() -> list[dict]:
    """List all sessions ordered by upload date (newest first)."""
    conn = await get_db()
    cursor = await conn.execute(
        "SELECT session_id, filename, uploaded_at FROM sessions ORDER BY uploaded_at DESC"
    )
    rows = await cursor.fetchall()
    return [
        {"session_id": row["session_id"], "filename": row["filename"], "uploaded_at": row["uploaded_at"]}
        for row in rows
    ]


async def update_history(session_id: str, history: list) -> None:
    """Update the conversation history for a session."""
    async with db_transaction() as conn:
        await conn.execute(
            "UPDATE sessions SET history = ? WHERE session_id = ?",
            (json.dumps(history), session_id),
        )


async def delete_session(session_id: str) -> bool:
    """Delete a session and return True if it existed."""
    async with db_transaction() as conn:
        await conn.execute("DELETE FROM deadlines WHERE session_id = ?", (session_id,))
        cursor = await conn.execute("DELETE FROM sessions WHERE session_id = ?", (session_id,))
        return cursor.rowcount > 0


# Backward-compatible sync wrappers for existing code
import sqlite3


def init_db() -> None:
    """Sync initialization for backward compatibility."""
    conn = sqlite3.connect(settings.db_path)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS sessions(
            session_id TEXT PRIMARY KEY,
            filename TEXT NOT NULL,
            chunk_count INTEGER NOT NULL,
            uploaded_at TEXT NOT NULL,
            history TEXT NOT NULL
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS briefs(
            session_id TEXT PRIMARY KEY,
            status TEXT NOT NULL,  -- pending, ready or failed
            brief TEXT,
            error TEXT
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS deadlines(
            session_id TEXT PRIMARY KEY,
            items TEXT NOT NULL
        )
    """)
    conn.commit()
    conn.close()


def save_session_sync(session_id: str, filename: str, chunk_count: int, uploaded_at: str) -> None:
    conn = sqlite3.connect(settings.db_path)
    conn.execute(
        """INSERT INTO sessions (session_id, filename, chunk_count, uploaded_at, history)
           VALUES (?, ?, ?, ?, ?)""",
        (session_id, filename, chunk_count, uploaded_at, json.dumps([])),
    )
    conn.commit()
    conn.close()


def get_session_sync(session_id: str) -> dict | None:
    conn = sqlite3.connect(settings.db_path)
    conn.row_factory = sqlite3.Row
    cursor = conn.execute(
        "SELECT filename, chunk_count, uploaded_at, history FROM sessions WHERE session_id = ?",
        (session_id,),
    )
    row = cursor.fetchone()
    conn.close()
    if row is None:
        return None
    return {
        "filename": row["filename"],
        "chunk_count": row["chunk_count"],
        "uploaded_at": row["uploaded_at"],
        "history": json.loads(row["history"]),
    }


def list_sessions_sync() -> list[dict]:
    conn = sqlite3.connect(settings.db_path)
    conn.row_factory = sqlite3.Row
    cursor = conn.execute(
        "SELECT session_id, filename, uploaded_at FROM sessions ORDER BY uploaded_at DESC"
    )
    rows = cursor.fetchall()
    conn.close()
    return [
        {"session_id": row["session_id"], "filename": row["filename"], "uploaded_at": row["uploaded_at"]}
        for row in rows
    ]


def update_history_sync(session_id: str, history: list) -> None:
    conn = sqlite3.connect(settings.db_path)
    conn.execute(
        "UPDATE sessions SET history = ? WHERE session_id = ?",
        (json.dumps(history), session_id),
    )
    conn.commit()
    conn.close()


def delete_session_sync(session_id: str) -> bool:
    conn = sqlite3.connect(settings.db_path)
    conn.execute("DELETE FROM deadlines WHERE session_id = ?", (session_id,))
    cursor = conn.execute("DELETE FROM sessions WHERE session_id = ?", (session_id,))
    conn.execute("DELETE FROM briefs WHERE session_id = ?", (session_id,))
    conn.commit()
    deleted = cursor.rowcount > 0
    conn.close()
    return deleted


def start_brief(session_id: str) -> bool:
    """Mark a brief as being written. False if one is already on its way."""
    conn = sqlite3.connect(settings.db_path)
    cursor = conn.execute(
        """INSERT INTO briefs (session_id, status) VALUES (?, 'pending')
           ON CONFLICT(session_id) DO UPDATE
           SET status = 'pending', brief = NULL, error = NULL
           WHERE status != 'pending'""",
        (session_id,),
    )
    conn.commit()
    started = cursor.rowcount > 0
    conn.close()
    return started


def finish_brief(session_id: str, brief: dict | None = None, error: str | None = None) -> None:
    """Store the result. Does nothing if the document was deleted meanwhile."""
    conn = sqlite3.connect(settings.db_path)
    conn.execute(
        "UPDATE briefs SET status = ?, brief = ?, error = ? WHERE session_id = ?",
        (
            "failed" if brief is None else "ready",
            None if brief is None else json.dumps(brief),
            error,
            session_id,
        ),
    )
    conn.commit()
    conn.close()


def save_deadlines_sync(session_id: str, items: list[dict]) -> None:
    """Remember a document's deadlines, replacing any found earlier."""
    conn = sqlite3.connect(settings.db_path)
    conn.execute(
        "INSERT OR REPLACE INTO deadlines (session_id, items) VALUES (?, ?)",
        (session_id, json.dumps(items)),
    )
    conn.commit()
    conn.close()


def get_brief(session_id: str) -> dict:
    """The brief and its status, which is "none" if it was never requested."""
    conn = sqlite3.connect(settings.db_path)
    row = conn.execute(
        "SELECT status, brief, error FROM briefs WHERE session_id = ?", (session_id,)
    ).fetchone()
    conn.close()
    if row is None:
        return {"status": "none", "brief": None, "error": None}
    status, brief, error = row
    return {"status": status, "brief": json.loads(brief) if brief else None, "error": error}


def fail_interrupted_briefs() -> None:
    """At startup nothing is running, so a pending brief will never finish."""
    conn = sqlite3.connect(settings.db_path)
    conn.execute(
        "UPDATE briefs SET status = 'failed', error = ? WHERE status = 'pending'",
        ("Dossier was restarted before the brief was finished. Try again.",),
    )
    conn.commit()
    conn.close()


def get_deadlines_sync(session_id: str) -> list[dict] | None:
    """The saved deadlines, or None if this document hasn't been searched yet."""
    conn = sqlite3.connect(settings.db_path)
    row = conn.execute("SELECT items FROM deadlines WHERE session_id = ?", (session_id,)).fetchone()
    conn.close()
    return json.loads(row[0]) if row else None
