"""Versioned session persistence; no model call runs inside a database transaction."""

from __future__ import annotations

import hashlib
import json
import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import ContextManager, Iterator, Protocol


class StorageConflict(RuntimeError):
    """The persisted revision has changed or the session already exists."""


class Storage(Protocol):
    def create(self, session: dict) -> None: ...
    def get(self, session_id: str) -> dict | None: ...
    def save(self, session: dict, expected_revision: int) -> None: ...
    def history(self, session_id: str) -> list[dict]: ...
    def session_lock(self, session_id: str) -> ContextManager[None]: ...


def _identity(session: dict) -> tuple[str, int]:
    session_id = session.get("session_id") or session.get("id")
    revision = session.get("revision")
    if not isinstance(session_id, str) or not session_id:
        raise ValueError("Session requires a nonempty session_id (or id)")
    if not isinstance(revision, int) or isinstance(revision, bool) or revision < 0:
        raise ValueError("Session revision must be a nonnegative integer")
    return session_id, revision


def sqlite_path(database_url: str) -> str:
    if not database_url.startswith("sqlite:///"):
        raise ValueError("Expected sqlite:///relative.db or sqlite:////absolute/path.db")
    path = database_url.removeprefix("sqlite:///")
    if not path:
        raise ValueError("SQLite database path is empty")
    if path != ":memory:":
        Path(path).expanduser().resolve().parent.mkdir(parents=True, exist_ok=True)
        path = str(Path(path).expanduser().resolve())
    return path


class SQLiteStore:
    """Local-demo storage with atomic CAS and process-wide per-session file locks."""

    def __init__(self, database_url: str):
        self.path = sqlite_path(database_url)
        self._connection = sqlite3.connect(self.path, check_same_thread=False, timeout=30)
        self._connection.execute("PRAGMA foreign_keys=ON")
        self._connection.execute("PRAGMA journal_mode=WAL")
        self._mutex = threading.RLock()
        self._memory_locks: dict[str, threading.RLock] = {}
        self._connection.executescript("""
            CREATE TABLE IF NOT EXISTS sessions (
              session_id TEXT PRIMARY KEY, revision INTEGER NOT NULL, payload TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS session_history (
              session_id TEXT NOT NULL, revision INTEGER NOT NULL, payload TEXT NOT NULL,
              PRIMARY KEY(session_id, revision),
              FOREIGN KEY(session_id) REFERENCES sessions(session_id));
        """)

    def create(self, session: dict) -> None:
        session_id, revision = _identity(session)
        payload = json.dumps(session, ensure_ascii=False, allow_nan=False)
        try:
            with self._mutex, self._connection:
                self._connection.execute(
                    "INSERT INTO sessions VALUES (?, ?, ?)", (session_id, revision, payload)
                )
                self._connection.execute(
                    "INSERT INTO session_history VALUES (?, ?, ?)", (session_id, revision, payload)
                )
        except sqlite3.IntegrityError as exc:
            raise StorageConflict(f"Session already exists: {session_id}") from exc

    def get(self, session_id: str) -> dict | None:
        with self._mutex:
            row = self._connection.execute(
                "SELECT payload FROM sessions WHERE session_id=?", (session_id,)
            ).fetchone()
        return json.loads(row[0]) if row else None

    def save(self, session: dict, expected_revision: int) -> None:
        session_id, revision = _identity(session)
        if revision != expected_revision + 1:
            raise ValueError("Saved revision must be expected_revision + 1")
        payload = json.dumps(session, ensure_ascii=False, allow_nan=False)
        with self._mutex, self._connection:
            updated = self._connection.execute(
                "UPDATE sessions SET revision=?, payload=? WHERE session_id=? AND revision=?",
                (revision, payload, session_id, expected_revision),
            )
            if updated.rowcount != 1:
                raise StorageConflict(f"Revision conflict for session {session_id}")
            self._connection.execute(
                "INSERT INTO session_history VALUES (?, ?, ?)", (session_id, revision, payload)
            )

    def history(self, session_id: str) -> list[dict]:
        with self._mutex:
            rows = self._connection.execute(
                "SELECT payload FROM session_history WHERE session_id=? ORDER BY revision",
                (session_id,),
            ).fetchall()
        return [json.loads(row[0]) for row in rows]

    @contextmanager
    def session_lock(self, session_id: str) -> Iterator[None]:
        # Unix flock is released on crash and uses a hash, never an untrusted path.
        # It holds no SQLite transaction while the controller awaits the model.
        with self._mutex:
            local_lock = self._memory_locks.setdefault(session_id, threading.RLock())
        with local_lock:
            if self.path == ":memory:":
                yield
                return
            import fcntl

            lock_dir = Path(self.path + ".locks")
            lock_dir.mkdir(parents=True, exist_ok=True)
            lock_path = lock_dir / hashlib.sha256(session_id.encode()).hexdigest()
            with lock_path.open("a") as handle:
                fcntl.flock(handle, fcntl.LOCK_EX)
                try:
                    yield
                finally:
                    fcntl.flock(handle, fcntl.LOCK_UN)


class PostgresStore:
    """Production persistence; session advisory locks live outside transactions."""

    def __init__(self, database_url: str):
        try:
            import psycopg
        except ImportError as exc:
            raise RuntimeError("PostgreSQL storage requires psycopg[binary]") from exc
        self._driver = psycopg
        self.database_url = database_url.replace("postgresql+psycopg://", "postgresql://", 1)
        with self._connect() as conn:
            conn.execute("""CREATE TABLE IF NOT EXISTS sessions (
              session_id TEXT PRIMARY KEY, revision INTEGER NOT NULL, payload JSONB NOT NULL)""")
            conn.execute("""CREATE TABLE IF NOT EXISTS session_history (
              session_id TEXT NOT NULL REFERENCES sessions(session_id), revision INTEGER NOT NULL,
              payload JSONB NOT NULL, PRIMARY KEY(session_id, revision))""")

    def _connect(self, **kwargs):
        return self._driver.connect(self.database_url, **kwargs)

    def create(self, session: dict) -> None:
        session_id, revision = _identity(session)
        payload = json.dumps(session, ensure_ascii=False, allow_nan=False)
        try:
            with self._connect() as conn:
                conn.execute(
                    "INSERT INTO sessions VALUES (%s, %s, %s::jsonb)",
                    (session_id, revision, payload),
                )
                conn.execute(
                    "INSERT INTO session_history VALUES (%s, %s, %s::jsonb)",
                    (session_id, revision, payload),
                )
        except self._driver.errors.UniqueViolation as exc:
            raise StorageConflict(f"Session already exists: {session_id}") from exc

    def get(self, session_id: str) -> dict | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT payload FROM sessions WHERE session_id=%s", (session_id,)
            ).fetchone()
        return row[0] if row else None

    def save(self, session: dict, expected_revision: int) -> None:
        session_id, revision = _identity(session)
        if revision != expected_revision + 1:
            raise ValueError("Saved revision must be expected_revision + 1")
        payload = json.dumps(session, ensure_ascii=False, allow_nan=False)
        with self._connect() as conn:
            result = conn.execute(
                "UPDATE sessions SET revision=%s, payload=%s::jsonb WHERE session_id=%s AND revision=%s",
                (revision, payload, session_id, expected_revision),
            )
            if result.rowcount != 1:
                raise StorageConflict(f"Revision conflict for session {session_id}")
            conn.execute(
                "INSERT INTO session_history VALUES (%s, %s, %s::jsonb)",
                (session_id, revision, payload),
            )

    def history(self, session_id: str) -> list[dict]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT payload FROM session_history WHERE session_id=%s ORDER BY revision",
                (session_id,),
            ).fetchall()
        return [row[0] for row in rows]

    @contextmanager
    def session_lock(self, session_id: str) -> Iterator[None]:
        key = int.from_bytes(hashlib.sha256(session_id.encode()).digest()[:8], "big", signed=True)
        with self._connect(autocommit=True) as conn:
            conn.execute("SELECT pg_advisory_lock(%s)", (key,))
            try:
                yield
            finally:
                conn.execute("SELECT pg_advisory_unlock(%s)", (key,))


def create_store(database_url: str) -> Storage:
    if database_url.startswith("sqlite:///"):
        return SQLiteStore(database_url)
    if database_url.startswith(("postgresql://", "postgres://", "postgresql+psycopg://")):
        return PostgresStore(database_url)
    raise ValueError("Unsupported database URL; select SQLite or PostgreSQL explicitly")
