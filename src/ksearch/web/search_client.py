"""SearXNG API client."""

import time
from typing import Optional

import requests

from ksearch.debug_logging import log_event
from ksearch.models import SearchResult


def check_engine_health(
    base_url: str,
    test_query: str = "test",
    timeout: int = 10,
    api_key: Optional[str] = None,
) -> dict:
    """Check health of all SearXNG engines.

    Sends a test query and parses which engines responded and which didn't.
    Returns a dict mapping engine name to {"status": "up"|"down", "response_ms": int}.
    """
    url = f"{base_url.rstrip('/')}/search"
    params = {"q": test_query, "format": "json"}
    headers = {}
    if api_key:
        headers["X-API-Key"] = api_key

    engine_stats: dict[str, dict] = {}

    try:
        start = time.monotonic()
        response = requests.get(url, params=params, headers=headers, timeout=timeout)
        elapsed_ms = int((time.monotonic() - start) * 1000)
        response.raise_for_status()
        data = response.json()
    except Exception as exc:
        log_event(
            "ksearch.web.search_client",
            "engine_health_error",
            {"message": str(exc)},
            level="ERROR",
        )
        return {"_error": {"status": "error", "message": str(exc), "response_ms": 0}}

    # Parse engines that returned results
    for item in data.get("results", []):
        engines = item.get("engines") or []
        if isinstance(engines, str):
            engines = [engines]
        for eng in engines:
            if eng not in engine_stats:
                engine_stats[eng] = {"status": "up", "response_ms": elapsed_ms}

    # Mark unresponsive engines
    for entry in data.get("unresponsive_engines", []):
        if isinstance(entry, (list, tuple)) and len(entry) >= 1:
            eng_name = entry[0]
            engine_stats[eng_name] = {"status": "down", "response_ms": 0}
        elif isinstance(entry, str):
            engine_stats[entry] = {"status": "down", "response_ms": 0}

    return engine_stats


class SearXNGClient:
    """Client for SearXNG search API."""

    def __init__(self, base_url: str, timeout: int = 30, api_key: str | None = None):
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self._session = requests.Session()
        if api_key:
            self._session.headers["X-API-Key"] = api_key

    def close(self) -> None:
        """Close the underlying HTTP session."""
        self._session.close()

    def __del__(self) -> None:
        try:
            self.close()
        except Exception:
            pass

    def __enter__(self) -> "SearXNGClient":
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()

    def search(
        self,
        query: str,
        time_range: Optional[str] = None,
        max_results: int = 10,
    ) -> list[SearchResult]:
        """Search SearXNG and return results."""
        url = f"{self.base_url}/search"
        params = {
            "q": query,
            "format": "json",
        }

        if time_range:
            params["time_range"] = time_range

        log_event(
            "ksearch.web.search_client",
            "request_start",
            {
                "url": url,
                "query": query,
                "time_range": time_range,
                "max_results": max_results,
            },
        )
        try:
            response = self._session.get(url, params=params, timeout=self.timeout)
            response.raise_for_status()
            data = response.json()
        except Exception as exc:
            log_event(
                "ksearch.web.search_client",
                "request_error",
                {"query": query, "message": str(exc)},
                level="ERROR",
            )
            raise
        results = []
        seen_urls: set[str] = set()
        raw_count = 0

        for item in data.get("results", []):
            raw_count += 1
            item_url = item.get("url", "")
            if item_url in seen_urls:
                continue
            seen_urls.add(item_url)

            engines = item.get("engines")
            if engines and isinstance(engines, list):
                engine = ", ".join(engines)
            else:
                engine = item.get("engine", "")

            published_date = item.get("publishedDate")
            if published_date:
                published_date = str(published_date)
            else:
                published_date = ""

            results.append(
                SearchResult(
                    url=item_url,
                    title=item.get("title", ""),
                    content=item.get("content", ""),
                    engine=engine,
                    published_date=published_date,
                )
            )

            if len(results) >= max_results:
                break

        log_event(
            "ksearch.web.search_client",
            "response_received",
            {
                "query": query,
                "status_code": response.status_code,
                "raw_count": raw_count,
                "result_count": len(results),
                "deduped_count": raw_count - len(results),
            },
        )
        return results
