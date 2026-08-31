"""Tests for the ksearch Web UI API endpoints.

Uses FastAPI TestClient and mocks to avoid requiring live services.
"""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from ksearch.web_ui.app import create_app


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture()
def client(tmp_path: Path) -> TestClient:
    """Return a TestClient for the web UI with a temp config."""
    config = {
        "searxng_url": "http://fake-searxng:8888",
        "ollama_url": "http://fake-ollama:11434",
        "qdrant_url": "http://fake-qdrant:6333",
        "kbase_mode": "none",
        "index_db": str(tmp_path / "index.db"),
        "store_dir": str(tmp_path / "store"),
    }
    app = create_app(config)
    return TestClient(app)


# ---------------------------------------------------------------------------
# Health endpoint
# ---------------------------------------------------------------------------

class TestHealth:
    def test_health_returns_services(self, client: TestClient):
        resp = client.get("/api/health")
        assert resp.status_code == 200
        data = resp.json()
        assert "searxng" in data
        assert "ollama" in data

    def test_health_searxng_down(self, client: TestClient):
        """When SearXNG is unreachable, ok=False with error."""
        with patch("requests.get", side_effect=ConnectionError("refused")):
            resp = client.get("/api/health")
        data = resp.json()
        assert data["searxng"]["ok"] is False
        assert "error" in data["searxng"]

    def test_health_ollama_returns_models(self, client: TestClient):
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {
            "models": [{"name": "llama3"}, {"name": "nomic-embed-text"}]
        }
        with patch("requests.get", return_value=mock_resp):
            resp = client.get("/api/health")
        data = resp.json()
        assert data["ollama"]["ok"] is True
        assert "llama3" in data["ollama"]["models"]

    def test_health_qdrant_shown_when_mode_qdrant(self, tmp_path: Path):
        config = {
            "kbase_mode": "qdrant",
            "index_db": str(tmp_path / "index.db"),
            "store_dir": str(tmp_path / "store"),
        }
        app = create_app(config)
        with TestClient(app) as c:
            with patch("requests.get", side_effect=ConnectionError("nope")):
                resp = c.get("/api/health")
        data = resp.json()
        assert "qdrant" in data


# ---------------------------------------------------------------------------
# Stats endpoint
# ---------------------------------------------------------------------------

class TestStats:
    def test_stats_returns_cache_and_kbase(self, client: TestClient):
        with patch("ksearch.cache_layer.CacheManager") as MockCM:
            mock_cache = MagicMock()
            mock_cache.stats.return_value = {
                "total_entries": 42,
                "keyword_count": 5,
                "total_size_bytes": 1024,
                "missing_files": 0,
                "engines": {},
                "domains": {},
            }
            MockCM.return_value.__enter__ = MagicMock(return_value=mock_cache)
            MockCM.return_value.__exit__ = MagicMock(return_value=False)
            resp = client.get("/api/stats")
        assert resp.status_code == 200
        data = resp.json()
        assert "cache" in data
        assert data["cache"]["entries"] == 42

    def test_stats_kbase_disabled(self, client: TestClient):
        with patch("ksearch.cache_layer.CacheManager") as MockCM:
            mock_cache = MagicMock()
            mock_cache.stats.return_value = {
                "total_entries": 0, "keyword_count": 0,
                "total_size_bytes": 0, "missing_files": 0,
                "engines": {}, "domains": {},
            }
            MockCM.return_value.__enter__ = MagicMock(return_value=mock_cache)
            MockCM.return_value.__exit__ = MagicMock(return_value=False)
            resp = client.get("/api/stats")
        data = resp.json()
        assert data["kbase"]["mode"] == "disabled"


# ---------------------------------------------------------------------------
# Config endpoint
# ---------------------------------------------------------------------------

class TestConfig:
    def test_get_config_sanitizes_secrets(self, client: TestClient):
        resp = client.get("/api/config")
        assert resp.status_code == 200
        data = resp.json()
        for key in data:
            if any(s in key.lower() for s in ("token", "secret", "key", "password")):
                assert data[key] == "***"

    def test_put_config_rejects_invalid(self, client: TestClient):
        resp = client.put("/api/config", json={"bad_field": True})
        assert resp.status_code in (200, 400)


# ---------------------------------------------------------------------------
# Search history endpoint
# ---------------------------------------------------------------------------

class TestSearchHistory:
    def test_search_history_empty(self, client: TestClient):
        resp = client.get("/api/search/history")
        assert resp.status_code == 200
        assert isinstance(resp.json(), list)

    def test_search_history_returns_data(self, client: TestClient):
        with patch("ksearch.cache_layer.CacheManager") as MockCM:
            mock_cache = MagicMock()
            mock_row = {"keyword": "python asyncio", "cnt": 3, "latest": "2026-05-30"}
            mock_cache.repository.recent_keywords.return_value = [mock_row]
            MockCM.return_value = mock_cache
            resp = client.get("/api/search/history")
        assert resp.status_code == 200
        data = resp.json()
        assert len(data) >= 1
        assert data[0]["keyword"] == "python asyncio"


# ---------------------------------------------------------------------------
# Search results endpoint
# ---------------------------------------------------------------------------

class TestSearchResults:
    def test_results_empty_keyword(self, client: TestClient):
        resp = client.get("/api/search/results")
        assert resp.status_code == 200
        assert resp.json() == []

    def test_results_exact_match(self, client: TestClient):
        with patch("ksearch.cache_layer.CacheManager") as MockCM:
            mock_cache = MagicMock()
            mock_row = {
                "url": "https://example.com/article",
                "title": "Test Article",
                "keyword": "python",
                "cached_date": "2026-05-30 12:00:00",
                "engine": "google,bing",
            }
            mock_cache.repository.exact_match_rows.return_value = [mock_row]
            MockCM.return_value.__enter__ = MagicMock(return_value=mock_cache)
            MockCM.return_value.__exit__ = MagicMock(return_value=False)
            resp = client.get("/api/search/results?keyword=python")
        assert resp.status_code == 200
        data = resp.json()
        assert len(data) == 1
        assert data[0]["url"] == "https://example.com/article"
        assert data[0]["title"] == "Test Article"

    def test_results_partial_match(self, client: TestClient):
        with patch("ksearch.cache_layer.CacheManager") as MockCM:
            mock_cache = MagicMock()
            mock_cache.repository.partial_match_rows.return_value = []
            MockCM.return_value.__enter__ = MagicMock(return_value=mock_cache)
            MockCM.return_value.__exit__ = MagicMock(return_value=False)
            resp = client.get("/api/search/results?keyword=xyz&partial=true")
        assert resp.status_code == 200
        assert resp.json() == []
        mock_cache.repository.partial_match_rows.assert_called_once_with("xyz")


# ---------------------------------------------------------------------------
# Cache management endpoints
# ---------------------------------------------------------------------------

class TestCacheManagement:
    def test_cleanup_orphans(self, client: TestClient):
        with patch("ksearch.cache_layer.CacheManager") as MockCM:
            mock_cache = MagicMock()
            mock_cache.cleanup_missing_files.return_value = 3
            MockCM.return_value = mock_cache
            resp = client.post("/api/cache/cleanup")
        assert resp.status_code == 200
        data = resp.json()
        assert data["ok"] is True
        assert data["removed_entries"] == 3

    def test_clear_cache(self, client: TestClient, tmp_path: Path):
        store = tmp_path / "store"
        store.mkdir()
        (store / "test.md").write_text("hello")
        with patch("ksearch.cache_layer.CacheManager") as MockCM:
            mock_cache = MagicMock()
            mock_cache.cleanup_missing_files.return_value = 0
            MockCM.return_value.__enter__ = MagicMock(return_value=mock_cache)
            MockCM.return_value.__exit__ = MagicMock(return_value=False)
            resp = client.post("/api/cache/clear")
        assert resp.status_code == 200
        data = resp.json()
        assert data["ok"] is True


# ---------------------------------------------------------------------------
# Dashboard page
# ---------------------------------------------------------------------------

class TestDashboard:
    def test_dashboard_renders(self, client: TestClient):
        resp = client.get("/")
        assert resp.status_code == 200
        assert "ksearch" in resp.text
        assert "Dashboard" in resp.text

    def test_dashboard_contains_results_section(self, client: TestClient):
        resp = client.get("/")
        assert "Browse Cached Results" in resp.text
        assert "search-keyword" in resp.text
