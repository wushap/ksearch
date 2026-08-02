"""Iterative kbase-first search orchestration."""

import logging
import time
import requests

from ksearch.cache_layer import CacheManager
from ksearch.converter import ContentConverter
from ksearch.debug_logging import log_event
from ksearch.iterative_flow.convergence import ConvergenceEvaluator, IterationBoundary
from ksearch.iterative_flow.query import QueryClassifier
from ksearch.iterative_flow.sufficiency import SufficiencyEvaluator
from ksearch.knowledge.base import KnowledgeBase, KnowledgeBaseSearchResult
from ksearch.models import ResultEntry
from ksearch.searxng import SearXNGClient
from ksearch.storage.layout import StorageResolver
from ksearch.wiki.compiler import WikiCompiler
from ksearch.wiki.source_registry import SourceRegistry, sha256_text
from ksearch.wiki.search import WikiSearchEngine, WikiSearchResult

logger = logging.getLogger(__name__)


class IterativeSearchEngine:
    """Orchestrates iterative kbase-first search with web fallback."""

    def __init__(
        self,
        kbase: KnowledgeBase,
        searxng_client: SearXNGClient,
        converter: ContentConverter,
        cache: CacheManager,
        config: dict,
    ):
        self.kbase = kbase
        self.searxng = searxng_client
        self.converter = converter
        self.cache = cache
        self.query_classifier = QueryClassifier()
        self.config = config
        self.sufficiency = SufficiencyEvaluator(
            fact_threshold=config.get("fact_threshold", SufficiencyEvaluator.FACT_THRESHOLD),
            exploration_threshold=config.get(
                "exploration_threshold",
                SufficiencyEvaluator.EXPLORATION_THRESHOLD,
            ),
            weights=config.get("scoring_weights"),
        )
        self.convergence = ConvergenceEvaluator()
        self.boundary = IterationBoundary(
            max_iterations=config.get("max_iterations", 5),
            max_time_seconds=config.get("max_time_seconds", 180),
        )
        self.optimization_enabled = config.get("optimization_enabled", False)
        self.wiki_enabled = config.get("wiki_first_enabled", True)
        self.allow_web_expansion = config.get("allow_web_expansion", True)
        self.compile_web_results = config.get("compile_web_results", True)
        self.resolver = StorageResolver(config=config)
        self.wiki_search = WikiSearchEngine(self.resolver, config=config)

    def search(self, query: str) -> list[ResultEntry]:
        start_time = time.time()
        kbase_top_k = self.config.get("kbase_top_k", 10)
        max_results = self.config.get("max_results", 5)
        log_event(
            "ksearch.iterative_flow.engine",
            "iterative_search_start",
            {
                "query": query,
                "kbase_top_k": kbase_top_k,
                "max_results": max_results,
                "optimization_enabled": self.optimization_enabled,
            },
        )

        query_type = self.query_classifier.classify(query)
        threshold = self.sufficiency.get_threshold(query_type)

        wiki_results = self._search_wiki(query)
        wiki_score = self._score_wiki_results(wiki_results)
        if wiki_results:
            log_event(
                "ksearch.iterative_flow.engine",
                "wiki_sufficiency_evaluated",
                {"score": wiki_score, "threshold": threshold, "iteration": 0, "result_count": len(wiki_results)},
            )
        if wiki_results and self.sufficiency.is_sufficient(wiki_score, threshold):
            initial_results = self._convert_wiki_results(wiki_results)
            log_event(
                "ksearch.iterative_flow.engine",
                "sufficient_wiki_results",
                {"count": len(initial_results)},
            )
            if self.optimization_enabled:
                return self._optimize_results(query, initial_results)
            return initial_results

        kbase_results = self.kbase.search(query, top_k=kbase_top_k)
        score = self.sufficiency.score(kbase_results)
        log_event(
            "ksearch.iterative_flow.engine",
            "sufficiency_evaluated",
            {"score": score, "threshold": threshold, "iteration": 0},
        )
        if self.sufficiency.is_sufficient(score, threshold):
            initial_results = self._convert_kbase_results(kbase_results)
            log_event(
                "ksearch.iterative_flow.engine",
                "sufficient_kbase_results",
                {"count": len(initial_results)},
            )
            if self.optimization_enabled:
                return self._optimize_results(query, initial_results)
            return initial_results

        iteration = 0
        prev_results = kbase_results
        all_web_entries = []
        seen_web_urls = set()

        while not self.boundary.check_limits(iteration, time.time() - start_time):
            if not self.allow_web_expansion:
                log_event(
                    "ksearch.iterative_flow.engine",
                    "iteration_stop",
                    {"iteration": iteration, "reason": "web_expansion_disabled"},
                )
                break
            log_event(
                "ksearch.iterative_flow.engine",
                "iteration_begin",
                {"iteration": iteration + 1},
            )
            web_urls = self.searxng.search(query, max_results=max_results)
            log_event(
                "ksearch.iterative_flow.engine",
                "web_fallback_triggered",
                {"iteration": iteration + 1, "web_result_count": len(web_urls)},
            )
            ingested_any = False

            for url_result in web_urls:
                if url_result.url in seen_web_urls or self.cache.exists(url_result.url):
                    continue
                seen_web_urls.add(url_result.url)

                content = self.converter.convert_url(url_result.url)
                if not content:
                    continue

                file_path = self.cache.save(
                    url=url_result.url,
                    content=content,
                    keyword=query,
                    metadata={
                        "title": getattr(url_result, "title", ""),
                        "engine": getattr(url_result, "engine", "web"),
                        "published_date": getattr(url_result, "published_date", ""),
                    },
                )

                self.kbase.ingest_file_from_content(
                    content,
                    metadata={
                        "source": "web",
                        "url": url_result.url,
                        "title": getattr(url_result, "title", ""),
                        "file_path": file_path,
                        "published_date": getattr(url_result, "published_date", ""),
                    },
                )
                self._ingest_web_result_to_wiki(
                    url=url_result.url,
                    title=getattr(url_result, "title", ""),
                    content=content,
                )
                ingested_any = True

                all_web_entries.append(ResultEntry(
                    url=url_result.url,
                    title=getattr(url_result, "title", ""),
                    content=content,
                    file_path=file_path,
                    cached=False,
                    source=getattr(url_result, "engine", "web"),
                    cached_date="",
                ))

            if not ingested_any:
                log_event(
                    "ksearch.iterative_flow.engine",
                    "iteration_stop",
                    {"iteration": iteration, "reason": "no_new_content"},
                )
                break

            iteration += 1
            current_results = self.kbase.search(query, top_k=kbase_top_k)
            score = self.sufficiency.score(current_results)
            log_event(
                "ksearch.iterative_flow.engine",
                "sufficiency_evaluated",
                {"score": score, "threshold": threshold, "iteration": iteration},
            )
            if self.sufficiency.is_sufficient(score, threshold):
                kbase_results = current_results
                log_event(
                    "ksearch.iterative_flow.engine",
                    "iteration_stop",
                    {"iteration": iteration, "reason": "sufficient"},
                )
                break

            refreshed_wiki = self._search_wiki(query)
            refreshed_wiki_score = self._score_wiki_results(refreshed_wiki)
            if refreshed_wiki:
                log_event(
                    "ksearch.iterative_flow.engine",
                    "wiki_sufficiency_evaluated",
                    {
                        "score": refreshed_wiki_score,
                        "threshold": threshold,
                        "iteration": iteration,
                        "result_count": len(refreshed_wiki),
                    },
                )
            if refreshed_wiki and self.sufficiency.is_sufficient(refreshed_wiki_score, threshold):
                wiki_entries = self._convert_wiki_results(refreshed_wiki)
                combined = self._dedupe_entries(wiki_entries + self._combine_results(kbase_results, all_web_entries))
                log_event(
                    "ksearch.iterative_flow.engine",
                    "iteration_stop",
                    {"iteration": iteration, "reason": "sufficient_wiki_after_compile"},
                )
                if self.optimization_enabled:
                    return self._optimize_results(query, combined)
                return combined

            convergence = self.convergence.check_convergence(prev_results, current_results)
            if convergence.is_converged:
                kbase_results = current_results
                log_event(
                    "ksearch.iterative_flow.engine",
                    "iteration_stop",
                    {"iteration": iteration, "reason": "converged"},
                )
                break

            prev_results = current_results
            kbase_results = current_results

        combined = self._combine_results(kbase_results, all_web_entries)
        log_event(
            "ksearch.iterative_flow.engine",
            "iterative_search_complete",
            {"result_count": len(combined), "web_entry_count": len(all_web_entries)},
        )
        if self.optimization_enabled:
            return self._optimize_results(query, combined)
        return combined

    def _search_wiki(self, query: str) -> list[WikiSearchResult]:
        if not self.wiki_enabled:
            return []
        try:
            return self.wiki_search.search(
                query,
                mode="hybrid",
                top_k=self.config.get("wiki_top_k", self.config.get("kbase_top_k", 5)),
                max_hops=self.config.get("max_graph_hops", 2),
            )
        except (OSError, ValueError, KeyError, RuntimeError) as exc:
            logger.debug("Wiki-first search skipped: %s", exc)
            log_event(
                "ksearch.iterative_flow.engine",
                "wiki_search_failed",
                {"message": str(exc)},
                level="WARNING",
            )
            return []

    def _score_wiki_results(self, wiki_results: list[WikiSearchResult]) -> float:
        if not wiki_results:
            return 0.0
        top_scores = [max(0.0, min(1.0, result.score)) for result in wiki_results[:5]]
        avg_score = sum(top_scores) / len(top_scores)
        count_score = min(len(wiki_results) / 3, 1.0)
        return min(1.0, avg_score * 0.7 + count_score * 0.3)

    def _convert_wiki_results(self, wiki_results: list[WikiSearchResult]) -> list[ResultEntry]:
        entries = []
        for result in wiki_results:
            path = self.resolver.store_root() / result.path
            content = path.read_text(encoding="utf-8") if path.exists() else result.explanation
            entries.append(
                ResultEntry(
                    url=f"wiki://{result.page_id}",
                    title=result.title,
                    content=content,
                    file_path=str(path),
                    cached=True,
                    source="wiki",
                    cached_date="",
                )
            )
        return entries

    def _ingest_web_result_to_wiki(self, *, url: str, title: str, content: str) -> None:
        if not self.compile_web_results or not content:
            return
        try:
            content_hash = sha256_text(content)
            raw_path = f"raw/snapshots/{self._raw_snapshot_slug(title or url)}-{content_hash.removeprefix('sha256:')[:16]}.md"
            registry = SourceRegistry(self.resolver)
            record = registry.register_source(
                title=title or url or "Web Result",
                content=content,
                source_type="web",
                origin_url=url or None,
                raw_path=raw_path,
                metadata={"runtime_query_expansion": True},
            )
            compile_result = WikiCompiler(self.resolver, registry=registry).compile_source(record.source_id)
            log_event(
                "ksearch.iterative_flow.engine",
                "web_result_registered_as_raw_source",
                {
                    "source_id": record.source_id,
                    "compiled": True,
                    "pages_created": compile_result.pages_created,
                    "pages_updated": compile_result.pages_updated,
                },
            )
        except (OSError, ValueError, KeyError, RuntimeError) as exc:
            logger.debug("Wiki raw ingest skipped: %s", exc)
            log_event(
                "ksearch.iterative_flow.engine",
                "wiki_raw_ingest_failed",
                {"url": url, "message": str(exc)},
                level="WARNING",
            )

    @staticmethod
    def _raw_snapshot_slug(value: str) -> str:
        import re
        from urllib.parse import urlparse

        parsed = urlparse(value)
        text = parsed.netloc + " " + parsed.path if parsed.netloc else value
        slug = re.sub(r"[^a-zA-Z0-9]+", "-", text.strip().lower()).strip("-")
        return re.sub(r"-{2,}", "-", slug) or "snapshot"

    def _convert_kbase_results(self, kbase_results: list[KnowledgeBaseSearchResult]) -> list[ResultEntry]:
        entries = []
        seen_paths = set()
        for result in kbase_results:
            if result.file_path in seen_paths:
                continue
            seen_paths.add(result.file_path)
            entries.append(ResultEntry(
                url=result.metadata.get("url", result.file_path) if result.metadata else result.file_path,
                title=result.title or "",
                content=result.content,
                file_path=result.file_path,
                cached=True,
                source=result.source or "kbase",
                cached_date=result.metadata.get("created_at", "") if result.metadata else "",
            ))
        return entries

    def _combine_results(
        self,
        kbase_results: list[KnowledgeBaseSearchResult],
        web_entries: list[ResultEntry],
    ) -> list[ResultEntry]:
        kbase_entries = self._convert_kbase_results(kbase_results)
        seen_paths = {entry.file_path for entry in kbase_entries}
        return kbase_entries + [entry for entry in web_entries if entry.file_path not in seen_paths]

    def _dedupe_entries(self, entries: list[ResultEntry]) -> list[ResultEntry]:
        deduped = []
        seen_paths = set()
        for entry in entries:
            if entry.file_path in seen_paths:
                continue
            seen_paths.add(entry.file_path)
            deduped.append(entry)
        return deduped

    def _optimize_results(self, query: str, results: list[ResultEntry]) -> list[ResultEntry]:
        """Run content optimization on search results if enabled."""
        from ksearch.content_optimization import ContentOptimizer, OllamaChatClient, QualityEvaluator

        log_event(
            "ksearch.iterative_flow.engine",
            "optimization_started",
            {"query": query, "result_count": len(results)},
        )

        try:
            client = OllamaChatClient(
                model=self.config.get("optimization_model", "gemma4:e2b"),
                ollama_url=self.config.get("optimization_url") or self.config.get("ollama_url", "http://localhost:11434"),
                temperature=self.config.get("optimization_temperature", 0.3),
                api_format=self.config.get("optimization_api_format", "ollama"),
            )
            evaluator = QualityEvaluator(
                client=client,
                confidence_threshold=self.config.get("optimization_confidence_threshold", 0.8),
            )
            optimizer = ContentOptimizer(evaluator=evaluator, client=client, config=self.config)

            opt_result = optimizer.optimize(query, lambda q: [], initial_results=results)
            if results and opt_result.final_content:
                results[0] = ResultEntry(
                    url=results[0].url,
                    title=results[0].title,
                    content=opt_result.final_content,
                    file_path=results[0].file_path,
                    cached=results[0].cached,
                    source=results[0].source,
                    cached_date=results[0].cached_date,
                )
            log_event(
                "ksearch.iterative_flow.engine",
                "optimization_applied",
                {
                    "query": query,
                    "iterations_used": opt_result.iterations_used,
                    "action": opt_result.quality.action,
                },
            )
        except (OSError, RuntimeError, ValueError, KeyError, requests.RequestException) as exc:
            logger.warning("Iterative optimization failed: %s", exc)
            log_event(
                "ksearch.iterative_flow.engine",
                "optimization_failed",
                {"query": query, "message": str(exc)},
                level="WARNING",
            )
        return results


__all__ = ["IterativeSearchEngine"]
