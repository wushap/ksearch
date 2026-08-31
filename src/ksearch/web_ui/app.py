"""FastAPI application factory for ksearch Web UI."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.templating import Jinja2Templates

from ksearch.configuration import DEFAULT_CONFIG, load_config, merge_config

_TEMPLATE_DIR = Path(__file__).parent / "templates"


def create_app(config: dict[str, Any] | None = None) -> FastAPI:
    """Build and return the FastAPI application."""
    merged = merge_config({}, config or load_config(), DEFAULT_CONFIG)

    app = FastAPI(title="ksearch Web UI", version="0.1.0")
    app.state.config = merged

    templates = Jinja2Templates(directory=str(_TEMPLATE_DIR))

    # ── Dashboard page ──────────────────────────────────────────────
    @app.get("/", response_class=HTMLResponse)
    async def dashboard(request: Request) -> HTMLResponse:
        return templates.TemplateResponse(
            request,
            "dashboard.html",
        )

    # ── API routes ──────────────────────────────────────────────────
    app.include_router(_api_router(merged), prefix="/api")

    return app


def _api_router(config: dict[str, Any]):
    """Build the /api sub-router."""
    from fastapi import APIRouter, HTTPException

    router = APIRouter()

    @router.get("/health")
    def health() -> dict[str, Any]:
        """Check SearXNG, Ollama, and Qdrant connectivity."""
        import requests as _req

        services: dict[str, Any] = {}

        # SearXNG
        searxng_url = config.get("searxng_url", "http://localhost:48888")
        try:
            r = _req.get(f"{searxng_url.rstrip('/')}/search?q=test&format=json", timeout=5)
            services["searxng"] = {"ok": r.status_code == 200, "url": searxng_url}
        except Exception as exc:
            services["searxng"] = {"ok": False, "url": searxng_url, "error": str(exc)[:120]}

        # Ollama
        ollama_url = config.get("ollama_url", "http://localhost:11434")
        try:
            r = _req.get(f"{ollama_url.rstrip('/')}/api/tags", timeout=5)
            data = r.json() if r.status_code == 200 else {}
            models = [m.get("name", "") for m in data.get("models", [])][:5]
            services["ollama"] = {"ok": r.status_code == 200, "url": ollama_url, "models": models}
        except Exception as exc:
            services["ollama"] = {"ok": False, "url": ollama_url, "error": str(exc)[:120]}

        # Qdrant (optional)
        if config.get("kbase_mode") == "qdrant":
            qdrant_url = config.get("qdrant_url", "http://localhost:6333")
            try:
                r = _req.get(f"{qdrant_url.rstrip('/')}/collections", timeout=5)
                services["qdrant"] = {"ok": r.status_code == 200, "url": qdrant_url}
            except Exception as exc:
                services["qdrant"] = {"ok": False, "url": qdrant_url, "error": str(exc)[:120]}

        return services

    @router.get("/stats")
    def stats() -> dict[str, Any]:
        """Cache and kbase statistics."""
        from ksearch.cli_common import format_size
        from ksearch.configuration import expand_path

        result: dict[str, Any] = {}

        # Cache stats
        try:
            from ksearch.cache_layer import CacheManager

            db_path = expand_path(config.get("index_db", "~/.ksearch/index.db"))
            store_dir = expand_path(config.get("store_dir", "~/.ksearch/store"))
            with CacheManager(db_path, store_dir) as cache:
                cs = cache.stats()
            result["cache"] = {
                "entries": cs.get("total_entries", 0),
                "keywords": cs.get("keyword_count", 0),
                "size": format_size(cs.get("total_size_bytes", 0)),
                "size_bytes": cs.get("total_size_bytes", 0),
                "missing_files": cs.get("missing_files", 0),
                "engines": cs.get("engines", {}),
                "top_domains": dict(list(cs.get("domains", {}).items())[:10]),
            }
        except Exception as exc:
            result["cache"] = {"error": str(exc)[:200]}

        # Kbase stats
        kbase_mode = config.get("kbase_mode", "none")
        if kbase_mode and kbase_mode != "none":
            try:
                from ksearch.cli_common import build_kbase

                kb = build_kbase(config)
                ks = kb.stats()
                result["kbase"] = {
                    "entries": ks.get("total_entries", 0),
                    "source_files": ks.get("source_file_count", 0),
                    "size": format_size(ks.get("total_size_bytes", 0)),
                    "size_bytes": ks.get("total_size_bytes", 0),
                    "mode": ks.get("mode", kbase_mode),
                    "embedding_model": ks.get("embedding_model", ""),
                    "sources": dict(list(ks.get("sources", {}).items())[:10]),
                }
            except Exception as exc:
                result["kbase"] = {"error": str(exc)[:200]}
        else:
            result["kbase"] = {"entries": 0, "mode": "disabled"}

        return result

    @router.get("/config")
    def get_config() -> dict[str, Any]:
        """Return current configuration (sanitized)."""
        safe = dict(config)
        # Remove any potential secrets
        for key in list(safe.keys()):
            if "token" in key.lower() or "secret" in key.lower() or "key" in key.lower() or "password" in key.lower():
                safe[key] = "***"
        return safe

    @router.put("/config", response_model=None)
    def update_config(body: dict[str, Any]):
        """Update configuration values."""
        from ksearch.configuration import expand_path, validate_config

        try:
            validate_config(body, "web_ui_update")
        except ValueError as exc:
            return JSONResponse(status_code=400, content={"error": str(exc)})

        config_path = expand_path("~/.ksearch/config.json")
        existing: dict[str, Any] = {}
        if os.path.exists(config_path):
            with open(config_path) as f:
                existing = json.load(f)
        existing.update(body)
        with open(config_path, "w") as f:
            json.dump(existing, f, indent=2)

        # Reload in-memory config
        config.clear()
        config.update(merge_config({}, existing, DEFAULT_CONFIG))
        return {"ok": True, "updated_keys": list(body.keys())}

    @router.post("/cache/clear")
    def clear_cache() -> dict[str, Any]:
        """Clear all cached search results."""
        from ksearch.cache_layer import CacheManager
        from ksearch.configuration import expand_path

        db_path = expand_path(config.get("index_db", "~/.ksearch/index.db"))
        store_dir = expand_path(config.get("store_dir", "~/.ksearch/store"))
        with CacheManager(db_path, store_dir) as cache:
            removed = cache.cleanup_missing_files()
            # Delete all store files
            store_path = Path(store_dir).expanduser()
            file_count = 0
            if store_path.exists():
                for f in store_path.glob("*.md"):
                    f.unlink()
                    file_count += 1
        return {"ok": True, "removed_db_entries": removed, "removed_files": file_count}

    @router.post("/cache/cleanup")
    def cleanup_cache() -> dict[str, Any]:
        """Remove cache entries with missing files."""
        from ksearch.cache_layer import CacheManager
        from ksearch.configuration import expand_path

        db_path = expand_path(config.get("index_db", "~/.ksearch/index.db"))
        store_dir = expand_path(config.get("store_dir", "~/.ksearch/store"))
        cache = CacheManager(db_path, store_dir)
        removed = cache.cleanup_missing_files()
        cache.close()
        return {"ok": True, "removed_entries": removed}

    @router.get("/search/history")
    def search_history(limit: int = 20) -> list[dict[str, Any]]:
        """Recent search keywords from cache."""
        from ksearch.cache_layer import CacheManager
        from ksearch.configuration import expand_path

        db_path = expand_path(config.get("index_db", "~/.ksearch/index.db"))
        store_dir = expand_path(config.get("store_dir", "~/.ksearch/store"))
        cache = CacheManager(db_path, store_dir)

        history: list[dict[str, Any]] = []
        try:
            for row in cache.repository.recent_keywords(limit=limit):
                history.append({
                    "keyword": row["keyword"],
                    "count": row["cnt"],
                    "latest": row["latest"],
                })
        except Exception:
            pass
        cache.close()
        return history

    @router.get("/search/results")
    def search_results(
        keyword: str = "",
        limit: int = 50,
        partial: bool = False,
    ) -> list[dict[str, Any]]:
        """Cached search results for a keyword.

        Use ``partial=true`` for substring matching; default is exact match.
        """
        if not keyword:
            return []

        from ksearch.cache_layer import CacheManager
        from ksearch.configuration import expand_path

        db_path = expand_path(config.get("index_db", "~/.ksearch/index.db"))
        store_dir = expand_path(config.get("store_dir", "~/.ksearch/store"))

        try:
            with CacheManager(db_path, store_dir) as cache:
                if partial:
                    rows = cache.repository.partial_match_rows(keyword)
                else:
                    rows = cache.repository.exact_match_rows(keyword)
                results: list[dict[str, Any]] = []
                for row in rows[:limit]:
                    results.append({
                        "url": row["url"],
                        "title": row["title"] or "",
                        "keyword": row["keyword"],
                        "cached_date": row["cached_date"] or "",
                        "engine": row["engine"] or "",
                    })
                return results
        except Exception as exc:
            return [{"error": str(exc)[:200]}]

    return router
