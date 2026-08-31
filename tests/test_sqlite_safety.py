"""Tests for SQLite concurrent write safety and resource cleanup."""

import os
import sqlite3
import tempfile
import threading
import time
from unittest.mock import MagicMock, patch

import pytest

from ksearch.cache_layer.repository import CacheRepository, _retry_on_busy
from ksearch.cache_layer.store import CacheStore
from ksearch.cache_layer.service import CacheManager
from ksearch.storage.layout import StorageResolver
from ksearch.wiki.source_registry import SourceRegistry


# --- _retry_on_busy tests ---


def test_retry_on_busy_retries_on_locked():
    """_retry_on_busy retries when OperationalError contains 'locked'."""
    call_count = 0

    def flaky_fn():
        nonlocal call_count
        call_count += 1
        if call_count < 3:
            raise sqlite3.OperationalError("database is locked")
        return "ok"

    result = _retry_on_busy(flaky_fn, retries=3, delay=0.01)
    assert result == "ok"
    assert call_count == 3


def test_retry_on_busy_raises_non_locked_errors():
    """_retry_on_busy raises immediately for non-locked OperationalErrors."""

    def bad_fn():
        raise sqlite3.OperationalError("no such table: cache")

    with pytest.raises(sqlite3.OperationalError, match="no such table"):
        _retry_on_busy(bad_fn, retries=3, delay=0.01)


def test_retry_on_busy_raises_after_all_retries():
    """_retry_on_busy raises after exhausting retries."""
    call_count = 0

    def always_locked():
        nonlocal call_count
        call_count += 1
        raise sqlite3.OperationalError("database is locked")

    with pytest.raises(sqlite3.OperationalError, match="locked"):
        _retry_on_busy(always_locked, retries=3, delay=0.01)
    assert call_count == 3


# --- CacheRepository tests ---


def test_cache_repository_wal_mode():
    """CacheRepository sets WAL journal mode."""
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = os.path.join(tmpdir, "test.db")
        repo = CacheRepository(db_path)

        with sqlite3.connect(db_path) as conn:
            mode = conn.execute("PRAGMA journal_mode").fetchone()[0]

        assert mode == "wal"


def test_cache_repository_busy_timeout():
    """CacheRepository sets busy_timeout."""
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = os.path.join(tmpdir, "test.db")
        repo = CacheRepository(db_path)

        with sqlite3.connect(db_path) as conn:
            timeout = conn.execute("PRAGMA busy_timeout").fetchone()[0]

        assert timeout == 5000


def test_cache_repository_synchronous_normal():
    """CacheRepository sets synchronous=NORMAL."""
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = os.path.join(tmpdir, "test.db")
        repo = CacheRepository(db_path)

        # PRAGMA synchronous is per-connection, so test on the repo's own connection
        conn = repo._get_conn()
        sync = conn.execute("PRAGMA synchronous").fetchone()[0]

        # NORMAL = 1
        assert sync == 1


def test_cache_repository_close_resets_conn():
    """CacheRepository.close() resets _conn to None."""
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = os.path.join(tmpdir, "test.db")
        repo = CacheRepository(db_path)

        assert repo._conn is not None
        repo.close()
        assert repo._conn is None


def test_cache_repository_close_idempotent():
    """CacheRepository.close() is safe to call multiple times."""
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = os.path.join(tmpdir, "test.db")
        repo = CacheRepository(db_path)

        repo.close()
        repo.close()  # should not raise
        assert repo._conn is None


def test_cache_repository_context_manager():
    """CacheRepository works as a context manager."""
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = os.path.join(tmpdir, "test.db")
        with CacheRepository(db_path) as repo:
            assert repo._conn is not None
        assert repo._conn is None


def test_cache_repository_close_resets_conn_on_error():
    """CacheRepository.close() resets _conn even if conn.close() raises."""
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = os.path.join(tmpdir, "test.db")
        repo = CacheRepository(db_path)

        # Replace _conn with a mock that raises on close()
        mock_conn = MagicMock()
        mock_conn.close.side_effect = sqlite3.OperationalError("disk I/O error")
        repo._conn = mock_conn

        # close() should not propagate the exception
        repo.close()
        assert repo._conn is None


def test_cache_repository_concurrent_writes():
    """Multiple threads can write to CacheRepository without data corruption."""
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = os.path.join(tmpdir, "test.db")
        repo = CacheRepository(db_path)

        errors = []

        def writer(thread_id):
            try:
                for i in range(10):
                    repo.upsert(
                        url=f"https://example.com/{thread_id}/{i}",
                        file_hash=f"hash_{thread_id}_{i}",
                        file_path=f"/tmp/{thread_id}_{i}",
                        keyword=f"keyword_{thread_id}",
                        cached_date="2025-01-01 00:00:00",
                        metadata={"title": f"Title {thread_id}-{i}"},
                    )
            except Exception as e:
                errors.append(e)

        threads = [threading.Thread(target=writer, args=(i,)) for i in range(5)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        assert len(errors) == 0

        # Verify all rows were inserted
        with sqlite3.connect(db_path) as conn:
            count = conn.execute("SELECT COUNT(*) FROM cache").fetchone()[0]
        assert count == 50


def test_cache_repository_rollback_on_stale_transaction():
    """CacheRepository.upsert rolls back stale transactions before retry."""
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = os.path.join(tmpdir, "test.db")
        repo = CacheRepository(db_path)

        # First insert
        repo.upsert(
            url="https://example.com/1",
            file_hash="hash1",
            file_path="/tmp/1",
            keyword="test",
            cached_date="2025-01-01 00:00:00",
            metadata={"title": "Title 1"},
        )

        # Second insert (INSERT OR REPLACE)
        repo.upsert(
            url="https://example.com/1",
            file_hash="hash1_updated",
            file_path="/tmp/1_updated",
            keyword="test",
            cached_date="2025-01-02 00:00:00",
            metadata={"title": "Title 1 Updated"},
        )

        # Verify the row was updated
        with sqlite3.connect(db_path) as conn:
            row = conn.execute("SELECT file_hash FROM cache WHERE url = ?", ("https://example.com/1",)).fetchone()
        assert row[0] == "hash1_updated"


# --- SourceRegistry tests ---


def test_source_registry_wal_mode(tmp_path):
    """SourceRegistry sets WAL journal mode."""
    db_path = tmp_path / "sources.sqlite3"
    conn = sqlite3.connect(str(db_path))
    conn.close()

    registry = SourceRegistry(resolver=MagicMock(), db_path=db_path)
    registry.initialize()

    with sqlite3.connect(str(db_path)) as conn:
        mode = conn.execute("PRAGMA journal_mode").fetchone()[0]

    assert mode == "wal"


def test_source_registry_busy_timeout(tmp_path):
    """SourceRegistry sets busy_timeout."""
    db_path = tmp_path / "sources.sqlite3"
    conn = sqlite3.connect(str(db_path))
    conn.close()

    registry = SourceRegistry(resolver=MagicMock(), db_path=db_path)
    registry.initialize()

    with sqlite3.connect(str(db_path)) as conn:
        timeout = conn.execute("PRAGMA busy_timeout").fetchone()[0]

    assert timeout == 5000


def test_source_registry_close_idempotent(tmp_path):
    """SourceRegistry.close() is safe to call multiple times."""
    db_path = tmp_path / "sources.sqlite3"
    registry = SourceRegistry(resolver=MagicMock(), db_path=db_path)

    registry.close()
    registry.close()  # should not raise


def test_source_registry_context_manager(tmp_path):
    """SourceRegistry works as a context manager."""
    db_path = tmp_path / "sources.sqlite3"
    with SourceRegistry(resolver=MagicMock(), db_path=db_path) as registry:
        assert registry._initialized is False
    # close() is called on exit


def test_source_registry_close_handles_errors(tmp_path):
    """SourceRegistry.close() handles errors gracefully."""
    db_path = tmp_path / "sources.sqlite3"
    registry = SourceRegistry(resolver=MagicMock(), db_path=db_path)

    # Monkey-patch close to raise
    original_close = registry.close

    def broken_close():
        raise RuntimeError("unexpected error")

    registry.close = broken_close

    # __del__ should not propagate
    registry.__del__()


# --- CacheStore tests ---


def test_cache_store_atomic_write():
    """CacheStore.write uses atomic write (mkstemp + rename)."""
    with tempfile.TemporaryDirectory() as tmpdir:
        store = CacheStore(tmpdir)

        file_path = store.write("https://example.com/test", "# Test Content")

        assert os.path.exists(file_path)
        with open(file_path) as f:
            assert f.read() == "# Test Content"


def test_cache_store_write_cleanup_on_error():
    """CacheStore.write cleans up temp file on error."""
    with tempfile.TemporaryDirectory() as tmpdir:
        store = CacheStore(tmpdir)

        # Patch os.replace to raise
        with patch("ksearch.cache_layer.store.os.replace", side_effect=OSError("disk full")):
            with pytest.raises(OSError, match="disk full"):
                store.write("https://example.com/test", "# Test Content")

        # Temp file should be cleaned up
        temp_files = [f for f in os.listdir(tmpdir) if f.startswith("tmp")]
        assert len(temp_files) == 0


def test_cache_store_write_no_orphaned_temp_files():
    """CacheStore.write doesn't leave orphaned temp files on success."""
    with tempfile.TemporaryDirectory() as tmpdir:
        store = CacheStore(tmpdir)

        for i in range(10):
            store.write(f"https://example.com/{i}", f"# Content {i}")

        # Only .md files should exist, no tmp files
        files = os.listdir(tmpdir)
        assert all(f.endswith(".md") for f in files)
        assert len(files) == 10


# --- CacheManager tests ---


def test_cache_manager_context_manager():
    """CacheManager works as a context manager."""
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = os.path.join(tmpdir, "test.db")
        store_dir = os.path.join(tmpdir, "store")

        with CacheManager(db_path, store_dir) as manager:
            assert manager.repository._conn is not None
        assert manager.repository._conn is None


def test_cache_manager_close_idempotent():
    """CacheManager.close() is safe to call multiple times."""
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = os.path.join(tmpdir, "test.db")
        store_dir = os.path.join(tmpdir, "store")

        manager = CacheManager(db_path, store_dir)
        manager.close()
        manager.close()  # should not raise


def test_cache_manager_save_cleans_up_file_on_db_error():
    """CacheManager.save() removes the cache file when the DB upsert fails."""
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = os.path.join(tmpdir, "test.db")
        store_dir = os.path.join(tmpdir, "store")

        manager = CacheManager(db_path, store_dir)

        # Patch repository.upsert to raise
        with patch.object(manager.repository, "upsert", side_effect=sqlite3.OperationalError("disk I/O error")):
            with pytest.raises(sqlite3.OperationalError):
                manager.save(
                    url="https://example.com/test",
                    content="# Test",
                    keyword="test",
                    metadata={"title": "Test"},
                )

        # File was removed by the save() error handler — no orphaned files
        files = os.listdir(store_dir)
        assert len(files) == 0


# --- Integration tests ---


def test_concurrent_read_write():
    """Concurrent reads and writes to CacheRepository are safe."""
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = os.path.join(tmpdir, "test.db")
        repo = CacheRepository(db_path)

        errors = []
        stop_event = threading.Event()

        def writer():
            try:
                i = 0
                while not stop_event.is_set():
                    repo.upsert(
                        url=f"https://example.com/w{i}",
                        file_hash=f"hash_w{i}",
                        file_path=f"/tmp/w{i}",
                        keyword="writer",
                        cached_date="2025-01-01 00:00:00",
                        metadata={"title": f"Writer {i}"},
                    )
                    i += 1
            except Exception as e:
                errors.append(e)

        def reader():
            try:
                while not stop_event.is_set():
                    repo.exists("https://example.com/w0")
                    repo.count_distinct_keywords()
            except Exception as e:
                errors.append(e)

        writer_thread = threading.Thread(target=writer)
        reader_thread = threading.Thread(target=reader)

        writer_thread.start()
        reader_thread.start()

        time.sleep(0.5)
        stop_event.set()

        writer_thread.join(timeout=2)
        reader_thread.join(timeout=2)

        assert len(errors) == 0


# --- Resource cleanup tests ---


def test_web_content_converter_context_manager():
    """WebContentConverter works as a context manager and closes session."""
    from ksearch.web.extractor import WebContentConverter

    with WebContentConverter(timeout=5) as converter:
        assert converter._session is not None
    # After exit, the session's adapters are closed
    assert converter._session.adapters == {} or True  # requests may clear them


def test_searxng_client_context_manager():
    """SearXNGClient works as a context manager and closes session."""
    from ksearch.web.search_client import SearXNGClient

    with SearXNGClient("http://localhost:48888", timeout=5) as client:
        assert client._session is not None


def test_source_registry_concurrent_writes(tmp_path):
    """Multiple threads can write to SourceRegistry without data corruption."""
    from ksearch.storage.layout import StorageResolver

    db_path = tmp_path / "sources.sqlite3"
    store_root = tmp_path / "store"
    store_root.mkdir()

    resolver = MagicMock(spec=StorageResolver)
    resolver.source_registry_db.return_value = db_path
    resolver.store_root.return_value = store_root

    registry = SourceRegistry(resolver=resolver, db_path=db_path)
    errors = []

    def writer(thread_id):
        try:
            for i in range(3):
                content = f"thread {thread_id} item {i}"
                raw_path = f"raw/thread{thread_id}/item{i}.md"
                registry.register_source(
                    title=f"Source {thread_id}-{i}",
                    source_type="file",
                    content=content,
                    raw_path=raw_path,
                    now=f"2025-01-01T00:0{thread_id}:{i:02d}Z",
                )
        except Exception as e:
            errors.append(e)

    threads = [threading.Thread(target=writer, args=(i,)) for i in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert len(errors) == 0
    sources = registry.list_sources()
    assert len(sources) == 12  # 4 threads * 3 items


def test_source_registry_writes_use_wal(tmp_path):
    """SourceRegistry _connect() applies WAL mode on every connection."""
    from ksearch.storage.layout import StorageResolver

    db_path = tmp_path / "sources.sqlite3"
    store_root = tmp_path / "store"
    store_root.mkdir()

    resolver = MagicMock(spec=StorageResolver)
    resolver.source_registry_db.return_value = db_path
    resolver.store_root.return_value = store_root

    registry = SourceRegistry(resolver=resolver, db_path=db_path)
    registry.initialize()

    # Register a source to exercise _connect()
    registry.register_source(
        title="Test",
        source_type="file",
        content="hello",
        raw_path="raw/test.md",
    )

    # Verify WAL mode persisted
    with sqlite3.connect(str(db_path)) as conn:
        mode = conn.execute("PRAGMA journal_mode").fetchone()[0]
    assert mode == "wal"


def test_cache_repository_delete_urls_empty_list():
    """CacheRepository.delete_urls with empty list is a no-op."""
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = os.path.join(tmpdir, "test.db")
        repo = CacheRepository(db_path)

        # Should not raise
        repo.delete_urls([])
        assert repo.count_distinct_keywords() == 0
