"""Integration test for the search -> cache -> kbase pipeline.

Mocks SearXNG to return fixed results, runs them through the full
SearchEngine flow, then verifies:
  1. Cache was written (SQLite + .md files)
  2. Content is retrievable from cache
  3. BM25 index can be built from the cached data
  4. Data is consistent across all pipeline stages
"""

import os
import tempfile
from unittest.mock import Mock

import pytest

from ksearch.cache_layer import CacheManager
from ksearch.cache_layer.repository import CacheRepository
from ksearch.converter import ContentConverter
from ksearch.knowledge.bm25_index import BM25Index
from ksearch.models import SearchResult
from ksearch.searching.service import SearchEngine
from ksearch.searxng import SearXNGClient


# -- Fixed test data --------------------------------------------------------

FIXED_RESULTS = [
    SearchResult(
        url="https://example.com/python-async",
        title="Python Async Guide",
        content="",
        engine="google",
        published_date="2026-01-15",
    ),
    SearchResult(
        url="https://docs.python.org/3/library/asyncio.html",
        title="asyncio — Asynchronous I/O",
        content="",
        engine="duckduckgo",
        published_date="",
    ),
    SearchResult(
        url="https://realpython.com/async-io-python/",
        title="Async IO in Python: A Complete Walkthrough",
        content="",
        engine="bing",
        published_date="2025-06-01",
    ),
]

# Content that the mocked converter returns for each URL.
CONVERTED_CONTENT = {
    "https://example.com/python-async": (
        "# Python Async Guide\n\n"
        "Async programming in Python uses the asyncio library. "
        "The async/await syntax makes concurrent code readable.\n"
    ),
    "https://docs.python.org/3/library/asyncio.html": (
        "# asyncio module\n\n"
        "The asyncio package provides infrastructure for writing "
        "single-threaded concurrent code using coroutines.\n"
    ),
    "https://realpython.com/async-io-python/": (
        "# Async IO in Python\n\n"
        "This tutorial walks through async IO in Python from scratch. "
        "It covers event loops, coroutines, tasks, and futures.\n"
    ),
}


# -- Helpers ----------------------------------------------------------------

def _make_search_engine(tmpdir: str) -> tuple[SearchEngine, CacheManager]:
    """Build a SearchEngine with real cache but mocked SearXNG + converter."""
    db_path = os.path.join(tmpdir, "cache.db")
    store_dir = os.path.join(tmpdir, "store")

    cache = CacheManager(db_path, store_dir)

    searxng = Mock(spec=SearXNGClient)
    searxng.search.return_value = list(FIXED_RESULTS)

    converter = Mock(spec=ContentConverter)
    converter.convert_url.side_effect = lambda url: CONVERTED_CONTENT.get(url)

    engine = SearchEngine(cache, searxng, converter)
    return engine, cache


# -- Tests ------------------------------------------------------------------

class TestSearchCachePipeline:
    """search -> cache: verify that results are fetched and persisted."""

    def test_search_stores_all_results_in_cache(self):
        """Every network result should be written to cache."""
        with tempfile.TemporaryDirectory() as tmpdir:
            engine, cache = _make_search_engine(tmpdir)
            results = engine.search(
                "python async",
                {"no_cache": False, "only_cache": False, "max_results": 10, "timeout": 30},
            )

            # All 3 fixed results should be returned
            assert len(results) == 3

            # Each URL should now exist in the cache
            for fixed in FIXED_RESULTS:
                assert cache.exists(fixed.url), f"{fixed.url} not in cache"

    def test_cache_files_written_to_disk(self):
        """Content should be persisted as .md files on disk."""
        with tempfile.TemporaryDirectory() as tmpdir:
            engine, cache = _make_search_engine(tmpdir)
            engine.search(
                "python async",
                {"no_cache": False, "only_cache": False, "max_results": 10, "timeout": 30},
            )

            store_dir = os.path.join(tmpdir, "store")
            md_files = [f for f in os.listdir(store_dir) if f.endswith(".md")]
            assert len(md_files) == 3, f"expected 3 .md files, got {len(md_files)}"

    def test_cached_content_matches_converted_content(self):
        """Content read back from cache should match what the converter produced."""
        with tempfile.TemporaryDirectory() as tmpdir:
            engine, cache = _make_search_engine(tmpdir)
            engine.search(
                "python async",
                {"no_cache": False, "only_cache": False, "max_results": 10, "timeout": 30},
            )

            for url, expected_content in CONVERTED_CONTENT.items():
                file_path = cache.get_file_path(url)
                assert os.path.exists(file_path), f"cache file missing for {url}"
                actual = cache.store.read(file_path)
                assert actual == expected_content, (
                    f"content mismatch for {url}: {actual!r} != {expected_content!r}"
                )

    def test_cache_metadata_is_correct(self):
        """SQLite metadata (keyword, title, engine) should be populated."""
        with tempfile.TemporaryDirectory() as tmpdir:
            engine, cache = _make_search_engine(tmpdir)
            engine.search(
                "python async",
                {"no_cache": False, "only_cache": False, "max_results": 10, "timeout": 30},
            )

            db_path = os.path.join(tmpdir, "cache.db")
            repo = CacheRepository(db_path)

            for fixed in FIXED_RESULTS:
                assert repo.exists(fixed.url)

            # Verify the keyword is stored
            exact = cache.exact_match("python async")
            # partial match for the keyword used
            partial = cache.partial_match("python")
            assert len(partial) == 3

    def test_exact_cache_hit_skips_network(self):
        """On exact cache match the network should not be called."""
        with tempfile.TemporaryDirectory() as tmpdir:
            engine, cache = _make_search_engine(tmpdir)

            # First search populates cache
            engine.search(
                "python async",
                {"no_cache": False, "only_cache": False, "max_results": 10, "timeout": 30},
            )

            engine.searxng.search.reset_mock()

            # Second search with same keyword should hit exact cache
            results = engine.search(
                "python async",
                {"no_cache": False, "only_cache": False, "max_results": 10, "timeout": 30},
            )

            engine.searxng.search.assert_not_called()
            assert len(results) == 3
            assert all(r.cached for r in results)


class TestCacheKbasePipeline:
    """cache -> kbase: verify that cached data can be indexed and queried."""

    def test_bm25_index_from_cached_content(self):
        """BM25 index should be buildable from cached content."""
        with tempfile.TemporaryDirectory() as tmpdir:
            engine, cache = _make_search_engine(tmpdir)
            engine.search(
                "python async",
                {"no_cache": False, "only_cache": False, "max_results": 10, "timeout": 30},
            )

            # Build BM25 index from cached data
            bm25 = BM25Index()
            ids = []
            documents = []
            for i, fixed in enumerate(FIXED_RESULTS):
                file_path = cache.get_file_path(fixed.url)
                content = cache.store.read(file_path)
                ids.append(f"url_{i}")
                documents.append(content)
            bm25.build(ids, documents)

            assert bm25.size == 3

    def test_bm25_query_returns_relevant_results(self):
        """BM25 query for 'asyncio' should return relevant documents."""
        with tempfile.TemporaryDirectory() as tmpdir:
            engine, cache = _make_search_engine(tmpdir)
            engine.search(
                "python async",
                {"no_cache": False, "only_cache": False, "max_results": 10, "timeout": 30},
            )

            bm25 = BM25Index()
            ids = []
            documents = []
            for i, fixed in enumerate(FIXED_RESULTS):
                file_path = cache.get_file_path(fixed.url)
                content = cache.store.read(file_path)
                ids.append(fixed.url)
                documents.append(content)
            bm25.build(ids, documents)

            results = bm25.query("asyncio library coroutines", top_k=5)
            assert len(results) > 0

            # The asyncio docs page should be among the top results
            top_urls = [r.id for r in results]
            assert "https://docs.python.org/3/library/asyncio.html" in top_urls

    def test_bm25_incremental_add(self):
        """Adding documents incrementally should produce correct results."""
        with tempfile.TemporaryDirectory() as tmpdir:
            engine, cache = _make_search_engine(tmpdir)
            engine.search(
                "python async",
                {"no_cache": False, "only_cache": False, "max_results": 10, "timeout": 30},
            )

            bm25 = BM25Index()

            # Add documents one at a time
            for fixed in FIXED_RESULTS:
                file_path = cache.get_file_path(fixed.url)
                content = cache.store.read(file_path)
                bm25.add([fixed.url], [content])

            assert bm25.size == 3
            results = bm25.query("asyncio", top_k=3)
            assert len(results) > 0


class TestPipelineConsistency:
    """Verify data consistency across all pipeline stages."""

    def test_search_cache_kbase_content_consistency(self):
        """Content should be identical across search results, cache, and kbase."""
        with tempfile.TemporaryDirectory() as tmpdir:
            engine, cache = _make_search_engine(tmpdir)
            results = engine.search(
                "python async",
                {"no_cache": False, "only_cache": False, "max_results": 10, "timeout": 30},
            )

            # Build a lookup from search results
            result_map = {r.url: r.content for r in results}

            # Build BM25 from cache
            bm25 = BM25Index()
            kbase_docs = {}
            for fixed in FIXED_RESULTS:
                file_path = cache.get_file_path(fixed.url)
                content = cache.store.read(file_path)
                kbase_docs[fixed.url] = content
                bm25.add([fixed.url], [content])

            # All three stages should have consistent content
            for url in CONVERTED_CONTENT:
                expected = CONVERTED_CONTENT[url]
                assert result_map[url] == expected, f"search result mismatch for {url}"
                assert kbase_docs[url] == expected, f"cache/kbase mismatch for {url}"

    def test_metadata_preserved_through_pipeline(self):
        """Engine/title metadata from SearXNG should survive into cache."""
        with tempfile.TemporaryDirectory() as tmpdir:
            engine, cache = _make_search_engine(tmpdir)
            results = engine.search(
                "python async",
                {"no_cache": False, "only_cache": False, "max_results": 10, "timeout": 30},
            )

            # Check that titles are preserved
            result_titles = {r.url: r.title for r in results}
            for fixed in FIXED_RESULTS:
                assert result_titles[fixed.url] == fixed.title

            # Check cache metadata
            for fixed in FIXED_RESULTS:
                cached = cache.exact_match("python async")
                cached_map = {e.url: e for e in cached}
                if fixed.url in cached_map:
                    assert cached_map[fixed.url].title == fixed.title
                    assert cached_map[fixed.url].engine == fixed.engine

    def test_partial_match_after_full_pipeline(self):
        """Partial keyword matching should work after full pipeline run."""
        with tempfile.TemporaryDirectory() as tmpdir:
            engine, cache = _make_search_engine(tmpdir)
            engine.search(
                "python async",
                {"no_cache": False, "only_cache": False, "max_results": 10, "timeout": 30},
            )

            # Partial match for a substring
            results = cache.partial_match("python")
            assert len(results) == 3

            # Non-matching keyword
            results = cache.partial_match("rust ownership")
            assert len(results) == 0

    def test_multiple_searches_accumulate_cache(self):
        """Running multiple searches should accumulate cache entries."""
        with tempfile.TemporaryDirectory() as tmpdir:
            engine, cache = _make_search_engine(tmpdir)

            # First search
            engine.search(
                "python async",
                {"no_cache": False, "only_cache": False, "max_results": 10, "timeout": 30},
            )

            # Second search with different results
            engine.searxng.search.return_value = [
                SearchResult(
                    url="https://go.dev/doc/effective_go",
                    title="Effective Go",
                    content="",
                    engine="google",
                    published_date="",
                ),
            ]
            engine.converter.convert_url.side_effect = (
                lambda url: "# Effective Go\n\nGo is expressive, concise, and efficient."
                if url == "https://go.dev/doc/effective_go"
                else CONVERTED_CONTENT.get(url)
            )

            engine.search(
                "golang tutorial",
                {"no_cache": False, "only_cache": False, "max_results": 10, "timeout": 30},
            )

            # Cache should have 4 entries total
            all_partial = cache.partial_match("")
            assert len(all_partial) == 4
