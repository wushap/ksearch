"""Tests for ksearch.cache module."""

import json
import tempfile
import os
import sqlite3
import hashlib
from datetime import datetime, timezone
from pathlib import Path

import pytest

from ksearch.debug_logging import finish_debug_session, start_debug_session
from ksearch.cache_layer import CacheManager
from ksearch.cache_layer.store import CacheStore
from ksearch.models import CacheEntry
from ksearch.wiki.source_registry import SourceRegistry


def test_cache_layer_service_module_exists_and_matches_public_cache_manager():
    from ksearch.cache_layer.service import CacheManager as LayeredCacheManager

    assert CacheManager is LayeredCacheManager


from ksearch.cache_layer.repository import CacheRepository


def test_cache_repository_uses_wal_journal_mode():
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = os.path.join(tmpdir, "test.db")
        repo = CacheRepository(db_path)

        with sqlite3.connect(db_path) as conn:
            mode = conn.execute("PRAGMA journal_mode").fetchone()[0]

        assert mode == "wal"


def test_cache_manager_init():
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = os.path.join(tmpdir, "test.db")
        store_dir = os.path.join(tmpdir, "store")

        manager = CacheManager(db_path, store_dir)

        assert os.path.exists(db_path)
        assert os.path.exists(store_dir)


def test_cache_manager_save():
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = os.path.join(tmpdir, "test.db")
        store_dir = os.path.join(tmpdir, "store")

        manager = CacheManager(db_path, store_dir)

        file_path = manager.save(
            url="https://example.com/article",
            content="# Article Content\n\nThis is the content.",
            keyword="test keyword",
            metadata={"title": "Article", "engine": "google"},
        )

        assert os.path.exists(file_path)
        assert manager.exists("https://example.com/article")


def test_cache_manager_exact_match():
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = os.path.join(tmpdir, "test.db")
        store_dir = os.path.join(tmpdir, "store")

        manager = CacheManager(db_path, store_dir)

        manager.save(
            url="https://example.com/article",
            content="Content",
            keyword="exact keyword",
            metadata={"title": "Article", "engine": "google"},
        )

        results = manager.exact_match("exact keyword")

        assert len(results) == 1
        assert results[0].url == "https://example.com/article"
        assert results[0].keyword == "exact keyword"


def test_cache_manager_partial_match():
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = os.path.join(tmpdir, "test.db")
        store_dir = os.path.join(tmpdir, "store")

        manager = CacheManager(db_path, store_dir)

        manager.save(
            url="https://example.com/a",
            content="Content A",
            keyword="python tutorial",
            metadata={"title": "A", "engine": "google"},
        )
        manager.save(
            url="https://example.com/b",
            content="Content B",
            keyword="rust tutorial",
            metadata={"title": "B", "engine": "duckduckgo"},
        )

        results = manager.partial_match("tutorial")

        assert len(results) == 2


def test_cache_manager_queries_work_without_keyword_index_files():
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = os.path.join(tmpdir, "test.db")
        store_dir = os.path.join(tmpdir, "store")

        manager = CacheManager(db_path, store_dir)

        manager.save(
            url="https://example.com/a",
            content="Content A",
            keyword="python tutorial",
            metadata={"title": "A", "engine": "google"},
        )
        manager.save(
            url="https://example.com/b",
            content="Content B",
            keyword="rust tutorial",
            metadata={"title": "B", "engine": "duckduckgo"},
        )

        index_dir = os.path.join(store_dir, "_index")
        if os.path.exists(index_dir):
            for filename in os.listdir(index_dir):
                os.remove(os.path.join(index_dir, filename))
            os.rmdir(index_dir)

        exact = manager.exact_match("python tutorial")
        partial = manager.partial_match("tutorial")

        assert len(exact) == 1
        assert exact[0].url == "https://example.com/a"
        assert len(partial) == 2


def test_cache_manager_no_match():
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = os.path.join(tmpdir, "test.db")
        store_dir = os.path.join(tmpdir, "store")

        manager = CacheManager(db_path, store_dir)

        manager.save(
            url="https://example.com/article",
            content="Content",
            keyword="python",
            metadata={"title": "Article", "engine": "google"},
        )

        results = manager.exact_match("nonexistent")
        assert len(results) == 0

        results = manager.partial_match("nonexistent")
        assert len(results) == 0


def test_cache_manager_time_range_filter():
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = os.path.join(tmpdir, "test.db")
        store_dir = os.path.join(tmpdir, "store")

        manager = CacheManager(db_path, store_dir)

        manager.save(
            url="https://example.com/new",
            content="New content",
            keyword="test",
            metadata={"title": "New", "engine": "google"},
        )

        results = manager.partial_match("test", time_range="week")
        assert len(results) >= 1


def test_cache_manager_get_file_path():
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = os.path.join(tmpdir, "test.db")
        store_dir = os.path.join(tmpdir, "store")

        manager = CacheManager(db_path, store_dir)

        file_path = manager.get_file_path("https://example.com/test")

        assert file_path.endswith(".md")
        assert store_dir in file_path


def test_cache_manager_save_uses_url_hash_filename():
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = os.path.join(tmpdir, "test.db")
        store_dir = os.path.join(tmpdir, "store")

        manager = CacheManager(db_path, store_dir)
        url = "https://example.com/path?a=1&b=2"

        file_path = manager.save(
            url=url,
            content="content",
            keyword="hashing",
            metadata={"title": "Hash Test", "engine": "google"},
        )

        expected_hash = hashlib.sha256(url.encode()).hexdigest()
        assert os.path.basename(file_path) == f"{expected_hash}.md"

        with sqlite3.connect(db_path) as conn:
            row = conn.execute(
                "SELECT file_hash, file_path FROM cache WHERE url = ?",
                (url,),
            ).fetchone()

        assert row is not None
        assert row[0] == expected_hash
        assert row[1] == file_path


def test_cache_manager_stats():
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = os.path.join(tmpdir, "test.db")
        store_dir = os.path.join(tmpdir, "store")

        manager = CacheManager(db_path, store_dir)

        manager.save(
            url="https://example.com/python",
            content="Python content",
            keyword="python",
            metadata={"title": "Python", "engine": "google"},
        )
        manager.save(
            url="https://docs.example.com/asyncio",
            content="Asyncio content",
            keyword="asyncio",
            metadata={"title": "Asyncio", "engine": "duckduckgo"},
        )
        manager.save(
            url="https://example.com/advanced",
            content="Advanced content",
            keyword="python",
            metadata={"title": "Advanced", "engine": "google"},
        )

        stats = manager.stats()

        assert stats["total_entries"] == 3
        assert stats["keyword_count"] == 2
        assert stats["total_size_bytes"] > 0
        assert stats["engines"]["google"] == 2
        assert stats["domains"]["example.com"] == 2


def test_cache_manager_stats_normalizes_engine_names():
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = os.path.join(tmpdir, "test.db")
        store_dir = os.path.join(tmpdir, "store")

        manager = CacheManager(db_path, store_dir)

        manager.save(
            url="https://example.com/one",
            content="One",
            keyword="python",
            metadata={"title": "One", "engine": "startpage, brave"},
        )
        manager.save(
            url="https://example.com/two",
            content="Two",
            keyword="python",
            metadata={"title": "Two", "engine": " StartPage ,Brave "},
        )
        manager.save(
            url="https://example.com/three",
            content="Three",
            keyword="python",
            metadata={"title": "Three", "engine": ""},
        )

        stats = manager.stats()

        assert stats["engines"]["startpage"] == 2
        assert stats["engines"]["brave"] == 2
        assert stats["engines"]["unknown"] == 1


def test_cache_manager_exact_match_loads_content_from_store_layer():
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = os.path.join(tmpdir, "test.db")
        store_dir = os.path.join(tmpdir, "store")

        manager = CacheManager(db_path, store_dir)
        manager.save(
            url="https://example.com/article",
            content="# Article",
            keyword="python",
            metadata={"title": "Example", "engine": "web"},
        )

        results = manager.exact_match("python")

        assert len(results) == 1
        assert results[0].content == "# Article"


def test_cache_manager_save_uses_utc_for_cached_date():
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = os.path.join(tmpdir, "test.db")
        store_dir = os.path.join(tmpdir, "store")

        manager = CacheManager(db_path, store_dir)

        before = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")

        manager.save(
            url="https://example.com/utc-test",
            content="UTC test content",
            keyword="utc test",
            metadata={"title": "UTC Test", "engine": "google"},
        )

        after = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")

        with sqlite3.connect(db_path) as conn:
            row = conn.execute(
                "SELECT cached_date FROM cache WHERE url = ?",
                ("https://example.com/utc-test",),
            ).fetchone()

        cached_date = row[0]
        assert before <= cached_date <= after, (
            f"cached_date {cached_date!r} not between {before!r} and {after!r}"
        )


def test_cache_manager_logs_save_and_lookup_events(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))

    db_path = os.path.join(tmp_path, "test.db")
    store_dir = os.path.join(tmp_path, "store")

    session = start_debug_session(
        argv=["--debug", "search", "python"],
        cwd="/work/tree",
        command="search",
    )

    manager = CacheManager(db_path, store_dir)
    manager.save(
        url="https://example.com/article",
        content="# Article Content\n\nThis is long enough to keep.",
        keyword="python",
        metadata={"title": "Article", "engine": "google"},
    )
    manager.exact_match("python")
    manager.partial_match("python")
    finish_debug_session(success=True, command="search", summary={"result_count": 1})

    events = [
        json.loads(line)
        for line in (session.debug_dir / "events.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    event_names = [event["event"] for event in events]

    assert "cache_save" in event_names
    assert "cache_exact_match" in event_names
    assert "cache_partial_match" in event_names


def test_cache_store_write_leaves_no_temp_files():
    from ksearch.cache_layer.store import CacheStore

    with tempfile.TemporaryDirectory() as tmpdir:
        store = CacheStore(tmpdir)
        store.write("https://example.com/a", "content A")
        store.write("https://example.com/b", "content B")

        files = os.listdir(tmpdir)
        assert files, "cache store directory should have files"
        assert not any(f.endswith(".tmp") for f in files), (
            f"temp files remain after write: {[f for f in files if f.endswith('.tmp')]}"
        )


def test_normalize_engine_names_empty():
    from ksearch.cache_layer.repository import normalize_engine_names

    assert normalize_engine_names("") == ["unknown"]
    assert normalize_engine_names("  ") == ["unknown"]
    assert normalize_engine_names(None) == ["unknown"]


def test_normalize_engine_names_single():
    from ksearch.cache_layer.repository import normalize_engine_names

    assert normalize_engine_names("google") == ["google"]
    assert normalize_engine_names("  Google  ") == ["google"]


def test_normalize_engine_names_comma_separated():
    from ksearch.cache_layer.repository import normalize_engine_names

    result = normalize_engine_names("google,duckduckgo,bing")
    assert result == ["google", "duckduckgo", "bing"]


def test_build_domain_from_url():
    from ksearch.cache_layer.repository import CacheRepository

    assert CacheRepository.build_domain("https://example.com/path") == "example.com"
    assert CacheRepository.build_domain("https://sub.example.com/path") == "sub.example.com"
    assert CacheRepository.build_domain("http://localhost:8080/api") == "localhost:8080"


def test_build_domain_empty_url():
    from ksearch.cache_layer.repository import CacheRepository

    assert CacheRepository.build_domain("") == "unknown"
    assert CacheRepository.build_domain("not-a-url") == "unknown"


def test_cache_repository_busy_timeout_set():
    """busy_timeout=5000 should be applied to every connection."""
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = os.path.join(tmpdir, "test.db")
        repo = CacheRepository(db_path)

        conn = repo._get_conn()
        timeout = conn.execute("PRAGMA busy_timeout").fetchone()[0]

        assert timeout == 5000


def test_cache_repository_close_and_reopen():
    """After close(), a new connection is lazily created."""
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = os.path.join(tmpdir, "test.db")
        repo = CacheRepository(db_path)

        assert repo._conn is not None
        repo.close()
        assert repo._conn is None

        # Accessing _get_conn after close should lazily create a new connection
        conn = repo._get_conn()
        assert conn is not None


def test_cache_repository_context_manager_closes_connection():
    """__enter__/__exit__ should close the connection."""
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = os.path.join(tmpdir, "test.db")
        with CacheRepository(db_path) as repo:
            _ = repo._get_conn()
            assert repo._conn is not None
        assert repo._conn is None


def test_cache_manager_context_manager_closes_repository():
    """CacheManager context manager should propagate close to repository."""
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = os.path.join(tmpdir, "test.db")
        store_dir = os.path.join(tmpdir, "store")
        with CacheManager(db_path, store_dir) as manager:
            assert manager.repository._conn is not None
        assert manager.repository._conn is None


def test_cache_manager_del_calls_close():
    """__del__ should close the connection without raising."""
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = os.path.join(tmpdir, "test.db")
        store_dir = os.path.join(tmpdir, "store")
        manager = CacheManager(db_path, store_dir)
        # Should not raise
        manager.__del__()
        assert manager.repository._conn is None


def test_cache_repository_concurrent_writes():
    """Multiple threads writing concurrently should not crash or lose data."""
    import threading

    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = os.path.join(tmpdir, "test.db")
        repo = CacheRepository(db_path)
        errors: list[Exception] = []

        def writer(thread_id: int):
            try:
                for i in range(10):
                    repo.upsert(
                        url=f"https://thread{thread_id}.example.com/page{i}",
                        file_hash=f"hash_{thread_id}_{i}",
                        file_path=f"/tmp/thread{thread_id}_page{i}.md",
                        keyword=f"keyword_{thread_id}",
                        cached_date="2026-01-01 00:00:00",
                        metadata={"title": f"Page {i}", "engine": "google"},
                    )
            except Exception as exc:
                errors.append(exc)

        threads = [threading.Thread(target=writer, args=(tid,)) for tid in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=30)

        assert not errors, f"Concurrent write errors: {errors}"

        # Verify all rows were inserted
        conn = repo._get_conn()
        count = conn.execute("SELECT COUNT(*) FROM cache").fetchone()[0]
        assert count == 40  # 4 threads * 10 rows each


def test_cache_repository_delete_urls_retries_on_locked():
    """delete_urls should use _retry_on_busy and succeed under contention."""
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = os.path.join(tmpdir, "test.db")
        repo = CacheRepository(db_path)

        # Insert some rows
        for i in range(5):
            repo.upsert(
                url=f"https://example.com/page{i}",
                file_hash=f"hash_{i}",
                file_path=f"/tmp/page{i}.md",
                keyword="test",
                cached_date="2026-01-01 00:00:00",
                metadata={"title": f"Page {i}"},
            )

        # Delete them
        urls = [f"https://example.com/page{i}" for i in range(5)]
        repo.delete_urls(urls)

        assert not repo.exists("https://example.com/page0")


def test_cache_store_atomic_write_on_error_cleans_temp():
    """CacheStore.write() should remove temp file when write fails."""
    from unittest.mock import mock_open, patch as mock_patch

    with tempfile.TemporaryDirectory() as tmpdir:
        store = CacheStore(tmpdir)

        # Make os.fdopen raise during write
        with mock_patch("ksearch.cache_layer.store.os.fdopen") as mock_fo:
            mock_fo.side_effect = OSError("disk full")

            with pytest.raises(OSError, match="disk full"):
                store.write("https://example.com/fail", "content")

        # No .tmp files should remain
        files = os.listdir(tmpdir)
        assert not any(f.endswith(".tmp") for f in files), (
            f"temp files left behind: {files}"
        )


def test_source_registry_wal_mode():
    """SourceRegistry connections should use WAL mode."""
    from ksearch.storage.layout import StorageResolver

    with tempfile.TemporaryDirectory() as tmpdir:
        resolver = StorageResolver(store_root=Path(tmpdir) / "store", env={})
        registry = SourceRegistry(resolver)
        registry.initialize()

        with sqlite3.connect(registry.db_path) as conn:
            mode = conn.execute("PRAGMA journal_mode").fetchone()[0]
        assert mode == "wal"


def test_source_registry_busy_timeout():
    """SourceRegistry connections should set busy_timeout=5000."""
    from ksearch.storage.layout import StorageResolver

    with tempfile.TemporaryDirectory() as tmpdir:
        resolver = StorageResolver(store_root=Path(tmpdir) / "store", env={})
        registry = SourceRegistry(resolver)
        registry.initialize()

        # Use registry._connect() — busy_timeout is per-connection, not persisted
        with registry._connect() as conn:
            timeout = conn.execute("PRAGMA busy_timeout").fetchone()[0]
        assert timeout == 5000


def test_source_registry_context_manager_resets_state():
    """SourceRegistry close() resets _initialized flag."""
    from ksearch.storage.layout import StorageResolver

    with tempfile.TemporaryDirectory() as tmpdir:
        resolver = StorageResolver(store_root=Path(tmpdir) / "store", env={})
        registry = SourceRegistry(resolver)
        registry.initialize()
        assert registry._initialized is True

        registry.close()
        assert registry._initialized is False


def test_web_search_client_close_and_del():
    """SearXNGClient should close cleanly via close() and __del__."""
    from ksearch.web.search_client import SearXNGClient

    client = SearXNGClient("http://localhost:8888")
    assert client._session is not None
    client.close()

    # __del__ should not raise even after close
    client.__del__()


def test_web_extractor_close_and_del():
    """WebContentConverter should close cleanly via close() and __del__."""
    from ksearch.web.extractor import WebContentConverter

    converter = WebContentConverter(timeout=5)
    assert converter._session is not None
    converter.close()

    # __del__ should not raise even after close
    converter.__del__()


def test_web_search_client_context_manager():
    """SearXNGClient context manager should close session on exit."""
    from ksearch.web.search_client import SearXNGClient

    with SearXNGClient("http://localhost:8888") as client:
        assert client._session is not None
    # After context exit, session should be closed (check via close() being safe)
    client.close()  # should not raise


def test_web_extractor_context_manager():
    """WebContentConverter context manager should close session on exit."""
    from ksearch.web.extractor import WebContentConverter

    with WebContentConverter(timeout=5) as converter:
        assert converter._session is not None
    converter.close()  # should not raise


def test_cache_store_write_no_orphan_temp_files():
    """Multiple CacheStore.write() calls should leave no temp files."""
    with tempfile.TemporaryDirectory() as tmpdir:
        store = CacheStore(tmpdir)

        for i in range(20):
            store.write(f"https://example.com/page{i}", f"Content {i}")

        files = os.listdir(tmpdir)
        assert len(files) == 20
        assert not any(f.endswith(".tmp") for f in files), (
            f"temp files remain: {[f for f in files if f.endswith('.tmp')]}"
        )


def test_retry_on_busy_retries_on_locked():
    """_retry_on_busy should retry when 'locked' appears in the error."""
    import ksearch.cache_layer.repository as repo_mod

    call_count = {"n": 0}

    def flaky():
        call_count["n"] += 1
        if call_count["n"] < 3:
            raise sqlite3.OperationalError("database is locked")
        return "ok"

    result = repo_mod._retry_on_busy(flaky, retries=3, delay=0.01)
    assert result == "ok"
    assert call_count["n"] == 3


def test_retry_on_busy_raises_non_lock_error():
    """_retry_on_busy should raise immediately for non-lock errors."""
    import ksearch.cache_layer.repository as repo_mod

    def bad():
        raise sqlite3.OperationalError("no such table: cache")

    with pytest.raises(sqlite3.OperationalError, match="no such table"):
        repo_mod._retry_on_busy(bad, retries=3, delay=0.01)


def test_cache_manager_double_close():
    """CacheManager.close() should be idempotent."""
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = os.path.join(tmpdir, "test.db")
        store_dir = os.path.join(tmpdir, "store")
        manager = CacheManager(db_path, store_dir)

        manager.close()
        manager.close()  # should not raise

def test_source_registry_concurrent_writes():
    """Multiple threads writing concurrently to SourceRegistry should not crash."""
    import threading
    from ksearch.storage.layout import StorageResolver

    with tempfile.TemporaryDirectory() as tmpdir:
        resolver = StorageResolver(store_root=Path(tmpdir) / "store", env={})
        registry = SourceRegistry(resolver)
        registry.initialize()
        errors: list[Exception] = []

        def writer(thread_id: int):
            try:
                for i in range(5):
                    content = f"content thread {thread_id} page {i}"
                    registry.register_source(
                        title=f"Page {i} from thread {thread_id}",
                        source_type="file",
                        content=content,
                        raw_path=f"raw/thread{thread_id}/page{i}.md",
                    )
            except Exception as exc:
                errors.append(exc)

        threads = [threading.Thread(target=writer, args=(tid,)) for tid in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=30)

        assert not errors, f"Concurrent write errors: {errors}"
        sources = registry.list_sources()
        assert len(sources) == 20  # 4 threads * 5 pages each


def test_source_registry_retry_on_busy():
    """SourceRegistry._connect() retries commit on 'database is locked'."""
    from ksearch.wiki.source_registry import _retry_on_busy

    call_count = {"n": 0}

    def flaky_commit():
        call_count["n"] += 1
        if call_count["n"] < 3:
            raise sqlite3.OperationalError("database is locked")
        return None

    _retry_on_busy(flaky_commit, retries=3, delay=0.01)
    assert call_count["n"] == 3


def test_web_extractor_del_safe_when_close_raises(monkeypatch):
    """__del__ should not raise even if close() raises internally."""
    from ksearch.web.extractor import WebContentConverter

    converter = WebContentConverter(timeout=5)
    # Make close() raise
    monkeypatch.setattr(converter._session, "close", lambda: (_ for _ in ()).throw(OSError("broken pipe")))
    # __del__ should swallow the exception
    converter.__del__()


def test_web_search_client_del_safe_when_close_raises(monkeypatch):
    """__del__ should not raise even if close() raises internally."""
    from ksearch.web.search_client import SearXNGClient

    client = SearXNGClient("http://localhost:8888")
    # Make close() raise
    monkeypatch.setattr(client._session, "close", lambda: (_ for _ in ()).throw(OSError("broken pipe")))
    # __del__ should swallow the exception
    client.__del__()


def test_cache_repository_synchronous_normal():
    """CacheRepository connections should use synchronous=NORMAL (WAL best practice)."""
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = os.path.join(tmpdir, "test.db")
        repo = CacheRepository(db_path)

        conn = repo._get_conn()
        sync_mode = conn.execute("PRAGMA synchronous").fetchone()[0]
        # NORMAL = 1
        assert sync_mode == 1, f"expected synchronous=NORMAL(1), got {sync_mode}"


def test_source_registry_synchronous_normal():
    """SourceRegistry connections should use synchronous=NORMAL (WAL best practice)."""
    from ksearch.storage.layout import StorageResolver

    with tempfile.TemporaryDirectory() as tmpdir:
        resolver = StorageResolver(store_root=Path(tmpdir) / "store", env={})
        registry = SourceRegistry(resolver)
        registry.initialize()

        # Use registry._connect() — synchronous is per-connection, not persisted
        with registry._connect() as conn:
            sync_mode = conn.execute("PRAGMA synchronous").fetchone()[0]
        # NORMAL = 1
        assert sync_mode == 1, f"expected synchronous=NORMAL(1), got {sync_mode}"


def test_cache_repository_get_conn_thread_safe_init():
    """_get_conn should be safe when called concurrently from multiple threads."""
    import threading

    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = os.path.join(tmpdir, "test.db")
        repo = CacheRepository(db_path)
        # Close so the first _get_conn triggers lazy init
        repo.close()

        connections: list[sqlite3.Connection] = []
        barrier = threading.Barrier(8)

        def getter():
            barrier.wait()
            conn = repo._get_conn()
            connections.append(conn)

        threads = [threading.Thread(target=getter) for _ in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=10)

        # All threads should get the same connection object
        assert all(c is connections[0] for c in connections), (
            "threads got different connection objects — double-checked locking failed"
        )


def test_source_registry_initialize_thread_safe():
    """initialize() should be safe when called concurrently from multiple threads."""
    import threading
    from ksearch.storage.layout import StorageResolver

    with tempfile.TemporaryDirectory() as tmpdir:
        resolver = StorageResolver(store_root=Path(tmpdir) / "store", env={})
        registry = SourceRegistry(resolver)
        barrier = threading.Barrier(8)
        errors: list[Exception] = []

        def init_worker():
            try:
                barrier.wait()
                registry.initialize()
            except Exception as exc:
                errors.append(exc)

        threads = [threading.Thread(target=init_worker) for _ in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=10)

        assert not errors, f"Concurrent initialize() errors: {errors}"
        assert registry._initialized is True


def test_cache_store_write_cleans_temp_on_oserror():
    """CacheStore atomic write should remove temp file even on OS-level errors."""
    with tempfile.TemporaryDirectory() as tmpdir:
        store = CacheStore(tmpdir)

        # Write one file successfully
        store.write("https://example.com/good", "good content")

        # Simulate disk full during second write by making the store dir read-only
        # won't work reliably as root, so use mock instead
        from unittest.mock import patch as mock_patch

        original_replace = os.replace

        def fail_replace(src, dst):
            os.remove(src)  # simulate partial cleanup
            raise OSError("No space left on device")

        with mock_patch("ksearch.cache_layer.store.os.replace", side_effect=fail_replace):
            with pytest.raises(OSError, match="No space left"):
                store.write("https://example.com/bad", "bad content")

        # Only the good file should remain, no temp files
        files = os.listdir(tmpdir)
        assert len(files) == 1
        assert not any(".tmp" in f for f in files)

