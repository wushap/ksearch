"""SQLite-backed source registry for immutable raw wiki evidence."""

from __future__ import annotations

import hashlib
import json
import sqlite3
import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

from ksearch.storage.layout import StorageResolver


VALID_SOURCE_TYPES = {"web", "file", "note", "pdf", "html"}
VALID_INGEST_STATUSES = {"pending", "compiled", "failed", "stale"}


class SourceRegistryError(RuntimeError):
    """Base error for source registry failures."""


class ImmutableRawSourceError(SourceRegistryError):
    """Raised when code attempts to modify existing raw evidence."""


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def sha256_text(content: str) -> str:
    return "sha256:" + hashlib.sha256(content.encode("utf-8")).hexdigest()


def sha256_bytes(content: bytes) -> str:
    return "sha256:" + hashlib.sha256(content).hexdigest()


def _json_dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def _json_loads(value: str | None, default: Any) -> Any:
    if not value:
        return default
    return json.loads(value)


@dataclass(frozen=True)
class SourceRecord:
    source_id: str
    title: str
    source_type: str
    origin_url: str | None
    raw_path: str
    content_hash: str
    created_at: str
    last_seen_at: str
    ingest_status: str = "pending"
    compiled_pages: list[str] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "source_id": self.source_id,
            "title": self.title,
            "source_type": self.source_type,
            "origin_url": self.origin_url,
            "raw_path": self.raw_path,
            "content_hash": self.content_hash,
            "created_at": self.created_at,
            "last_seen_at": self.last_seen_at,
            "ingest_status": self.ingest_status,
            "compiled_pages": self.compiled_pages,
            "metadata": self.metadata,
            "error": self.error,
        }


def _retry_on_busy(fn, *args, retries: int = 3, delay: float = 0.1, conn=None):
    """Execute a function that may raise sqlite3.OperationalError due to
    database lock contention, retrying with exponential backoff.

    When *conn* is provided and a commit fails, the pending transaction is
    rolled back before retrying to avoid accumulating duplicate statements.
    """
    for attempt in range(retries):
        try:
            return fn(*args)
        except sqlite3.OperationalError as exc:
            if "locked" not in str(exc).lower() or attempt == retries - 1:
                raise
            if conn is not None:
                conn.rollback()
            time.sleep(delay * (2 ** attempt))
    return None  # unreachable


class SourceRegistry:
    """Register immutable raw sources and their compile status."""

    def __init__(self, resolver: StorageResolver, db_path: str | Path | None = None):
        self.resolver = resolver
        self.db_path = Path(db_path) if db_path is not None else resolver.source_registry_db()
        self._initialized = False
        self._lock = threading.Lock()

    def __enter__(self) -> SourceRegistry:
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()

    def close(self) -> None:
        """Release any cached resources (no persistent connection, but interface parity)."""
        self._initialized = False

    def initialize(self) -> None:
        if self._initialized:
            return
        with self._lock:
            if self._initialized:
                return
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
            with self._connect() as conn:
                self._ensure_schema(conn)
            self._initialized = True

    def register_source(
        self,
        *,
        title: str,
        source_type: str,
        content: str | bytes,
        raw_path: str | Path,
        origin_url: str | None = None,
        metadata: dict[str, Any] | None = None,
        now: str | None = None,
    ) -> SourceRecord:
        if source_type not in VALID_SOURCE_TYPES:
            raise ValueError(f"source_type must be one of {sorted(VALID_SOURCE_TYPES)}")
        if origin_url and "[" in origin_url and "](" in origin_url:
            raise ValueError("origin_url must be a plain URL string, not a Markdown link")

        content_bytes = content.encode("utf-8") if isinstance(content, str) else content
        content_hash = sha256_bytes(content_bytes)
        source_id = content_hash
        timestamp = now or utc_now()
        relative_raw_path = self._normalize_raw_path(raw_path)
        absolute_raw_path = self.resolver.store_root() / relative_raw_path

        self.initialize()
        with self._connect() as conn:
            existing = self._get_source(conn, source_id)
            if existing:
                self._assert_raw_file_unchanged(existing)
                conn.execute(
                    """
                    UPDATE sources
                    SET last_seen_at = ?, metadata = ?
                    WHERE source_id = ?
                    """,
                    (
                        timestamp,
                        _json_dumps({**existing.metadata, **(metadata or {})}),
                        source_id,
                    ),
                )
                updated = self._get_source(conn, source_id)
                if updated is None:
                    raise RuntimeError(f"Registered source disappeared: {source_id}")
                return updated

            self._write_raw_once(absolute_raw_path, content_bytes)
            conn.execute(
                """
                INSERT INTO sources (
                    source_id, title, source_type, origin_url, raw_path, content_hash,
                    created_at, last_seen_at, ingest_status, compiled_pages, metadata, error
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    source_id,
                    title,
                    source_type,
                    origin_url,
                    relative_raw_path.as_posix(),
                    content_hash,
                    timestamp,
                    timestamp,
                    "pending",
                    _json_dumps([]),
                    _json_dumps(metadata or {}),
                    None,
                ),
            )
            created = self._get_source(conn, source_id)
            if created is None:
                raise RuntimeError(f"Registered source was not persisted: {source_id}")
            return created

    def get_source(self, source_id: str) -> SourceRecord | None:
        self.initialize()
        with self._connect() as conn:
            return self._get_source(conn, source_id)

    def list_sources(
        self,
        *,
        status: str | None = None,
        source_type: str | None = None,
    ) -> list[SourceRecord]:
        self.initialize()
        clauses = []
        params = []
        if status is not None:
            clauses.append("ingest_status = ?")
            params.append(status)
        if source_type is not None:
            clauses.append("source_type = ?")
            params.append(source_type)

        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        with self._connect() as conn:
            rows = conn.execute(
                f"SELECT * FROM sources {where} ORDER BY created_at, source_id",
                params,
            ).fetchall()
            return [self._record_from_row(row) for row in rows]

    def mark_compiled(self, source_id: str, compiled_pages: Iterable[str]) -> SourceRecord:
        return self._update_status(source_id, "compiled", compiled_pages=list(compiled_pages), error=None)

    def mark_failed(self, source_id: str, error: str) -> SourceRecord:
        return self._update_status(source_id, "failed", error=error)

    def detect_duplicate(self, content: str | bytes) -> SourceRecord | None:
        content_bytes = content.encode("utf-8") if isinstance(content, str) else content
        return self.get_source(sha256_bytes(content_bytes))

    def detect_changed_source(self, *, origin_url: str | None, content: str | bytes) -> SourceRecord | None:
        if not origin_url:
            return None
        content_bytes = content.encode("utf-8") if isinstance(content, str) else content
        content_hash = sha256_bytes(content_bytes)
        self.initialize()
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT * FROM sources
                WHERE origin_url = ? AND content_hash != ?
                ORDER BY last_seen_at DESC
                LIMIT 1
                """,
                (origin_url, content_hash),
            ).fetchone()
            return self._record_from_row(row) if row else None

    def export_jsonl(self, path: str | Path | None = None) -> Path:
        output_path = Path(path) if path is not None else self.resolver.source_registry_jsonl()
        output_path.parent.mkdir(parents=True, exist_ok=True)
        records = self.list_sources()
        with output_path.open("w", encoding="utf-8") as handle:
            for record in records:
                handle.write(_json_dumps(record.to_dict()) + "\n")
        return output_path

    def assert_raw_unchanged(self, source_id: str) -> None:
        record = self.get_source(source_id)
        if record is None:
            raise KeyError(source_id)
        self._assert_raw_file_unchanged(record)

    @staticmethod
    def _configure_conn(conn: sqlite3.Connection) -> None:
        """Apply WAL mode, synchronous=NORMAL and busy timeout to a connection."""
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA synchronous=NORMAL")
        conn.execute("PRAGMA busy_timeout=5000")

    @contextmanager
    def _connect(self):
        """Context manager that opens a connection and closes it on exit.

        Unlike bare ``sqlite3.Connection`` which only handles
        commit/rollback, this ensures the connection is properly closed
        to avoid resource leaks.  Retries commit on transient
        "database is locked" errors with exponential backoff.
        """
        conn = sqlite3.connect(self.db_path)
        self._configure_conn(conn)
        try:
            yield conn
            _retry_on_busy(conn.commit)
        except BaseException:
            conn.rollback()
            raise
        finally:
            conn.close()

    def __del__(self) -> None:
        try:
            self.close()
        except Exception:
            pass

    def _ensure_schema(self, conn: sqlite3.Connection) -> None:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS sources (
                source_id TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                source_type TEXT NOT NULL,
                origin_url TEXT,
                raw_path TEXT NOT NULL,
                content_hash TEXT NOT NULL,
                created_at TEXT NOT NULL,
                last_seen_at TEXT NOT NULL,
                ingest_status TEXT NOT NULL,
                compiled_pages TEXT NOT NULL,
                metadata TEXT NOT NULL,
                error TEXT
            )
            """
        )
        conn.execute("CREATE INDEX IF NOT EXISTS idx_sources_content_hash ON sources(content_hash)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_sources_origin_url ON sources(origin_url)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_sources_ingest_status ON sources(ingest_status)")

    def _get_source(self, conn: sqlite3.Connection, source_id: str) -> SourceRecord | None:
        row = conn.execute("SELECT * FROM sources WHERE source_id = ?", (source_id,)).fetchone()
        return self._record_from_row(row) if row else None

    def _record_from_row(self, row: sqlite3.Row) -> SourceRecord:
        return SourceRecord(
            source_id=row["source_id"],
            title=row["title"],
            source_type=row["source_type"],
            origin_url=row["origin_url"],
            raw_path=row["raw_path"],
            content_hash=row["content_hash"],
            created_at=row["created_at"],
            last_seen_at=row["last_seen_at"],
            ingest_status=row["ingest_status"],
            compiled_pages=_json_loads(row["compiled_pages"], []),
            metadata=_json_loads(row["metadata"], {}),
            error=row["error"],
        )

    def _update_status(
        self,
        source_id: str,
        status: str,
        *,
        compiled_pages: list[str] | None = None,
        error: str | None = None,
    ) -> SourceRecord:
        if status not in VALID_INGEST_STATUSES:
            raise ValueError(f"status must be one of {sorted(VALID_INGEST_STATUSES)}")
        self.initialize()
        with self._connect() as conn:
            existing = self._get_source(conn, source_id)
            if existing is None:
                raise KeyError(source_id)
            conn.execute(
                """
                UPDATE sources
                SET ingest_status = ?, compiled_pages = ?, error = ?, last_seen_at = ?
                WHERE source_id = ?
                """,
                (
                    status,
                    _json_dumps(compiled_pages if compiled_pages is not None else existing.compiled_pages),
                    error,
                    utc_now(),
                    source_id,
                ),
            )
            updated = self._get_source(conn, source_id)
            if updated is None:
                raise RuntimeError(f"Updated source disappeared: {source_id}")
            return updated

    def _normalize_raw_path(self, raw_path: str | Path) -> Path:
        path = Path(raw_path)
        root = self.resolver.store_root()
        if path.is_absolute():
            path = path.resolve()
            try:
                path = path.relative_to(root)
            except ValueError as exc:
                raise ValueError(f"raw_path must be under store root: {raw_path}") from exc
        if not path.parts or path.parts[0] != "raw":
            raise ValueError("raw_path must be relative to store root and start with 'raw/'")
        if ".." in path.parts:
            raise ValueError("raw_path must not contain '..'")
        return path

    def _write_raw_once(self, path: Path, content: bytes) -> None:
        if path.exists():
            existing_hash = sha256_bytes(path.read_bytes())
            new_hash = sha256_bytes(content)
            if existing_hash != new_hash:
                raise ImmutableRawSourceError(f"Refusing to overwrite immutable raw source: {path}")
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)

    def _assert_raw_file_unchanged(self, record: SourceRecord) -> None:
        path = self.resolver.store_root() / record.raw_path
        if not path.exists():
            raise ImmutableRawSourceError(f"Raw source missing: {path}")
        current_hash = sha256_bytes(path.read_bytes())
        if current_hash != record.content_hash:
            raise ImmutableRawSourceError(f"Raw source changed: {path}")


__all__ = [
    "ImmutableRawSourceError",
    "SourceRecord",
    "SourceRegistry",
    "SourceRegistryError",
    "sha256_bytes",
    "sha256_text",
]
