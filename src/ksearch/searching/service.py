"""Search orchestration service."""

from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Optional

from ksearch.cache_layer import CacheManager
from ksearch.converter import ContentConverter
from ksearch.debug_logging import log_event
from ksearch.models import ResultEntry, SearchResult
from ksearch.searching.query_parser import ParsedQuery, filter_results, parse_query
from ksearch.searxng import SearXNGClient
from ksearch.web.url_policy import SKIP_URL_PATTERNS, should_skip_url


# Default concurrency for URL fetching/conversion
_DEFAULT_MAX_WORKERS = 4

# Content fingerprint length for near-duplicate detection
_CONTENT_FINGERPRINT_LEN = 200


def _dedupe_by_content(results: list[SearchResult]) -> list[SearchResult]:
    """Remove near-duplicate results based on content fingerprint.

    Results with identical first N characters of content are considered
    duplicates. Keeps the first occurrence (typically highest ranked).
    """
    seen_fingerprints: set[str] = set()
    deduped = []
    for result in results:
        fingerprint = result.content[:_CONTENT_FINGERPRINT_LEN].lower().strip()
        if not fingerprint:
            deduped.append(result)
            continue
        if fingerprint in seen_fingerprints:
            continue
        seen_fingerprints.add(fingerprint)
        deduped.append(result)
    return deduped


class SearchEngine:
    """Orchestrates search flow: parse -> cache -> network -> convert -> store."""

    def __init__(
        self,
        cache: CacheManager,
        searxng: SearXNGClient,
        converter: ContentConverter,
        max_workers: int = _DEFAULT_MAX_WORKERS,
    ):
        self.cache = cache
        self.searxng = searxng
        self.converter = converter
        self.max_workers = max_workers

    def search(self, keyword: str, options: dict) -> list[ResultEntry]:
        """Execute search with given keyword and options.

        The keyword is parsed for advanced operators (site:, filetype:,
        intitle:, quoted phrases, boolean) before querying SearXNG.
        """
        parsed = parse_query(keyword)
        searxng_query = parsed.to_searxng_query()

        results = []
        cached_urls = set()
        exact_count = 0
        partial_count = 0

        if not options.get("no_cache", False):
            exact = self.cache.exact_match(keyword)
            exact_count = len(exact)
            if exact:
                log_event(
                    "ksearch.search",
                    "cache_lookup",
                    {"keyword": keyword, "exact_count": exact_count, "partial_count": 0},
                )
                for entry in exact:
                    results.append(ResultEntry(
                        url=entry.url,
                        title=entry.title,
                        content=entry.content,
                        file_path=entry.file_path,
                        cached=True,
                        source=entry.engine,
                        cached_date=entry.cached_date,
                    ))
                log_event(
                    "ksearch.search",
                    "search_complete",
                    {
                        "keyword": keyword,
                        "result_count": len(results),
                        "cached_count": len(results),
                        "network_count": 0,
                        "source": "exact_cache",
                    },
                )
                return results

            partial = self.cache.partial_match(
                keyword,
                time_range=options.get("time_range"),
            )
            partial_count = len(partial)
            log_event(
                "ksearch.search",
                "cache_lookup",
                {
                    "keyword": keyword,
                    "exact_count": exact_count,
                    "partial_count": partial_count,
                },
            )
            for entry in partial:
                cached_urls.add(entry.url)
                results.append(ResultEntry(
                    url=entry.url,
                    title=entry.title,
                    content=entry.content,
                    file_path=entry.file_path,
                    cached=True,
                    source=entry.engine,
                    cached_date=entry.cached_date,
                ))
        else:
            log_event(
                "ksearch.search",
                "cache_lookup",
                {"keyword": keyword, "skipped": True},
            )

        if not options.get("only_cache", False):
            log_event(
                "ksearch.search",
                "network_search_start",
                {
                    "keyword": searxng_query,
                    "time_range": options.get("time_range"),
                    "max_results": options.get("max_results", 10),
                    "has_operators": parsed.has_operators,
                },
            )
            network_results = self.searxng.search(
                query=searxng_query,
                time_range=options.get("time_range"),
                max_results=options.get("max_results", 10),
            )

            # Apply client-side filters (intitle, filetype)
            if parsed.has_operators:
                network_results = filter_results(network_results, parsed)

            new_results = [r for r in network_results if r.url not in cached_urls]
            if new_results:
                filtered_results = [r for r in new_results if not should_skip_url(r.url)]
                content_deduped = _dedupe_by_content(filtered_results)
                log_event(
                    "ksearch.search",
                    "network_search_results",
                    {
                        "keyword": searxng_query,
                        "raw_count": len(network_results),
                        "url_deduped_count": len(new_results),
                        "skipped_count": len(new_results) - len(filtered_results),
                        "content_deduped_count": len(content_deduped),
                        "candidate_count": len(content_deduped),
                    },
                )
                if content_deduped:
                    converted_entries = self._convert_and_store(
                        content_deduped,
                        keyword,
                        timeout=options.get("timeout", 30),
                    )
                    results.extend(converted_entries)
            else:
                log_event(
                    "ksearch.search",
                    "network_search_results",
                    {
                        "keyword": searxng_query,
                        "raw_count": len(network_results),
                        "deduped_count": 0,
                        "skipped_count": 0,
                        "candidate_count": 0,
                    },
                )

        log_event(
            "ksearch.search",
            "search_complete",
            {
                "keyword": keyword,
                "result_count": len(results),
                "cached_count": partial_count + exact_count,
                "network_count": len([entry for entry in results if not entry.cached]),
            },
        )
        return results

    def _convert_and_store(
        self,
        results: list[SearchResult],
        keyword: str,
        timeout: int = 30,
    ) -> list[ResultEntry]:
        """Convert URLs to Markdown and store in cache.

        Uses a thread pool for concurrent URL fetching to reduce latency.
        Results are returned in the same order as the input, preserving
        SearXNG ranking for deterministic output.
        """
        entries = []
        errors = []

        if len(results) <= 1:
            # Single result: no thread pool overhead
            for result in results:
                entry, error = self._process_result_safe(result, keyword)
                if entry:
                    entries.append(entry)
                if error:
                    errors.append(error)
        else:
            with ThreadPoolExecutor(max_workers=min(self.max_workers, len(results))) as pool:
                futures = {
                    pool.submit(self._process_result_safe, result, keyword): result
                    for result in results
                }
                for future in as_completed(futures):
                    entry, error = future.result()
                    if entry:
                        entries.append(entry)
                    if error:
                        errors.append(error)

            # Restore original SearXNG result ordering
            result_order = {r.url: i for i, r in enumerate(results)}
            entries.sort(key=lambda e: result_order.get(e.url, 0))

        if errors:
            log_event(
                "ksearch.search",
                "conversion_errors",
                {
                    "keyword": keyword,
                    "error_count": len(errors),
                    "errors": errors[:5],  # cap logged errors
                },
                level="WARNING",
            )

        log_event(
            "ksearch.search",
            "conversion_complete",
            {
                "keyword": keyword,
                "requested_count": len(results),
                "stored_count": len(entries),
                "error_count": len(errors),
            },
        )
        return entries

    def _process_result_safe(
        self,
        result: SearchResult,
        keyword: str,
    ) -> tuple[Optional[ResultEntry], Optional[str]]:
        """Process single result with structured error handling.

        Returns (entry, error_message). One of the two is always None.
        """
        try:
            content = self.converter.convert_url(result.url)
            if not content:
                return None, f"empty content from {result.url}"

            file_path = self.cache.save(
                url=result.url,
                content=content,
                keyword=keyword,
                metadata={
                    "title": result.title,
                    "engine": result.engine,
                    "published_date": result.published_date,
                },
            )

            return ResultEntry(
                url=result.url,
                title=result.title,
                content=content,
                file_path=file_path,
                cached=False,
                source=result.engine,
                cached_date="",
            ), None
        except Exception as exc:
            return None, f"{result.url}: {type(exc).__name__}: {exc}"


__all__ = ["SearchEngine"]
