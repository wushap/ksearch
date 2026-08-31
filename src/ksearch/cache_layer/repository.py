"""SQLite repository for cache metadata and query operations."""

import os
import sqlite3
import threading
import time
from urllib.parse import urlparse


def _retry_on_busy(fn, *args, retries: int = 3, delay: float = 0.1):
    """Execute a function that may raise sqlite3.OperationalError due to
    database lock contention, retrying with exponential backoff.

    Callers are responsible for rolling back any pending transaction
    before retry to avoid accumulating duplicate statements.
    """
    for attempt in range(retries):
        try:
            return fn(*args)
        except sqlite3.OperationalError as exc:
            if "locked" not in str(exc).lower() or attempt == retries - 1:
                raise
            time.sleep(delay * (2 ** attempt))
    return None  # unreachable


TIME_RANGE_SQL = {
    "day": "datetime('now', '-1 day')",
    "week": "datetime('now', '-7 days')",
    "month": "datetime('now', '-30 days')",
    "year": "datetime('now', '-365 days')",
}

VALID_TIME_RANGES = {"day", "week", "month", "year"}


def normalize_engine_names(engine_value: str) -> list[str]:
    """Normalize raw engine strings for statistics aggregation."""
    if not engine_value or not engine_value.strip():
        return ["unknown"]

    normalized = []
    for part in engine_value.split(","):
        name = part.strip().lower()
        if name:
            normalized.append(name)

    return normalized or ["unknown"]


class CacheRepository:
    """Owns SQLite schema and metadata queries.

    Uses a single persistent connection protected by a threading lock
    for thread safety.  WAL mode and busy_timeout are set on every
    connection so that concurrent *process* access is also safe.
    """

    def __init__(self, db_path: str):
        self.db_path = db_path
        os.makedirs(os.path.dirname(db_path), exist_ok=True)
        self._conn: sqlite3.Connection | None = None
        self._lock = threading.Lock()
        self.init_db()

    @staticmethod
    def _configure_conn(conn: sqlite3.Connection) -> None:
        """Apply WAL mode, synchronous=NORMAL and busy timeout to a connection."""
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA synchronous=NORMAL")
        conn.execute("PRAGMA busy_timeout=5000")

    def _get_conn(self) -> sqlite3.Connection:
        """Return a reused connection, creating one lazily (thread-safe)."""
        if self._conn is None:
            with self._lock:
                if self._conn is None:
                    self._conn = sqlite3.connect(self.db_path, check_same_thread=False)
                    self._configure_conn(self._conn)
        return self._conn

    def close(self) -> None:
        """Close the persistent connection if open."""
        with self._lock:
            if self._conn is not None:
                try:
                    self._conn.execute("PRAGMA optimize")
                except Exception:
                    pass
                try:
                    self._conn.close()
                except Exception:
                    pass
                self._conn = None

    def __enter__(self) -> "CacheRepository":
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()

    def __del__(self) -> None:
        try:
            self.close()
        except Exception:
            pass  # suppress errors during interpreter shutdown

    def init_db(self) -> None:
        """Initialize SQLite database with cache table."""
        conn = self._get_conn()
        conn.execute("""
            CREATE TABLE IF NOT EXISTS cache (
                id INTEGER PRIMARY KEY,
                url TEXT UNIQUE NOT NULL,
                file_hash TEXT NOT NULL,
                file_path TEXT NOT NULL,
                title TEXT,
                keyword TEXT NOT NULL,
                cached_date TEXT,
                published_date TEXT,
                engine TEXT
            )
        """)
        conn.execute("CREATE INDEX IF NOT EXISTS idx_keyword ON cache(keyword)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_url ON cache(url)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_cached_date ON cache(cached_date)")
        conn.commit()

    def upsert(
        self,
        *,
        url: str,
        file_hash: str,
        file_path: str,
        keyword: str,
        cached_date: str,
        metadata: dict,
    ) -> None:
        """Insert or replace a cache metadata row."""
        with self._lock:
            conn = self._get_conn()

            def _do():
                conn.rollback()  # clear stale transaction from prior failed commit
                conn.execute("""
                    INSERT OR REPLACE INTO cache
                    (url, file_hash, file_path, title, keyword, cached_date, published_date, engine)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    url,
                    file_hash,
                    file_path,
                    metadata.get("title", ""),
                    keyword,
                    cached_date,
                    metadata.get("published_date", ""),
                    metadata.get("engine", ""),
                ))
                conn.commit()

            _retry_on_busy(_do)

    def exists(self, url: str) -> bool:
        """Check if URL is already cached."""
        with self._lock:
            conn = self._get_conn()
            cursor = conn.execute(
                "SELECT 1 FROM cache WHERE url = ? LIMIT 1",
                (url,),
            )
            return cursor.fetchone() is not None

    def exact_match_rows(self, keyword: str) -> list[sqlite3.Row]:
        """Find rows with exact keyword match."""
        with self._lock:
            conn = self._get_conn()
            prev_factory = conn.row_factory
            conn.row_factory = sqlite3.Row
            try:
                cursor = conn.execute("""
                SELECT url, file_path, title, keyword, cached_date, engine
                FROM cache
                WHERE keyword = ?
                ORDER BY cached_date DESC, id DESC
                """,
                    (keyword,),
                )
                return cursor.fetchall()
            finally:
                conn.row_factory = prev_factory

    def partial_match_rows(
        self,
        keyword: str,
        time_range: str | None = None,
    ) -> list[sqlite3.Row]:
        """Find rows with partial keyword match."""
        sql = [
            """
            SELECT url, file_path, title, keyword, cached_date, engine
            FROM cache
            WHERE lower(keyword) LIKE ?
            """
        ]
        params: list[str] = [f"%{keyword.lower()}%"]

        if time_range and time_range in VALID_TIME_RANGES:
            sql.append(f"AND datetime(cached_date) >= {TIME_RANGE_SQL[time_range]}")

        sql.append("ORDER BY cached_date DESC, id DESC")

        with self._lock:
            conn = self._get_conn()
            prev_factory = conn.row_factory
            conn.row_factory = sqlite3.Row
            try:
                cursor = conn.execute("\n".join(sql), params)
                return cursor.fetchall()
            finally:
                conn.row_factory = prev_factory

    def rows_for_cleanup(self) -> list[sqlite3.Row]:
        """Get rows used to remove missing file entries."""
        with self._lock:
            conn = self._get_conn()
            prev_factory = conn.row_factory
            conn.row_factory = sqlite3.Row
            try:
                return conn.execute("SELECT url, file_path FROM cache").fetchall()
            finally:
                conn.row_factory = prev_factory

    def delete_urls(self, urls: list[str]) -> None:
        """Delete cache rows for URL list."""
        if not urls:
            return
        with self._lock:
            conn = self._get_conn()

            def _do():
                conn.rollback()  # clear stale transaction from prior failed commit
                for url in urls:
                    conn.execute("DELETE FROM cache WHERE url = ?", (url,))
                conn.commit()

            _retry_on_busy(_do)

    def count_distinct_keywords(self) -> int:
        """Count distinct keywords in SQLite cache table."""
        with self._lock:
            conn = self._get_conn()
            cursor = conn.execute("SELECT COUNT(DISTINCT keyword) FROM cache")
            return int(cursor.fetchone()[0] or 0)

    def stats_rows(self) -> list[sqlite3.Row]:
        """Read rows used by cache stats."""
        with self._lock:
            conn = self._get_conn()
            prev_factory = conn.row_factory
            conn.row_factory = sqlite3.Row
            try:
                return conn.execute("SELECT url, file_path, keyword, engine FROM cache").fetchall()
            finally:
                conn.row_factory = prev_factory

    def recent_keywords(self, limit: int = 20) -> list[sqlite3.Row]:
        """Return recent search keywords with counts."""
        with self._lock:
            conn = self._get_conn()
            prev_factory = conn.row_factory
            conn.row_factory = sqlite3.Row
            try:
                return conn.execute(
                    """
                    SELECT keyword, COUNT(*) as cnt, MAX(cached_date) as latest
                    FROM cache
                    GROUP BY keyword
                    ORDER BY latest DESC
                    LIMIT ?
                    """,
                    (limit,),
                ).fetchall()
            finally:
                conn.row_factory = prev_factory

    @staticmethod
    def build_domain(url: str) -> str:
        """Extract domain for stats aggregation."""
        return urlparse(url).netloc or "unknown"
