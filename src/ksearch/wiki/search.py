"""Offline wiki lexical and hybrid retrieval."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from ksearch.storage.layout import StorageResolver
from ksearch.wiki.graph import WikiGraph, WikiGraphClusterPage, lexical_score, tokenize


DEFAULT_WIKI_RETRIEVAL_WEIGHTS = {
    "bm25": 0.35,
    "vector": 0.35,
    "link_graph": 0.2,
    "freshness": 0.1,
}


@dataclass(frozen=True)
class WikiSearchResult:
    page_id: str
    title: str
    page_type: str
    path: str
    score: float
    bm25_score: float
    vector_score: float
    link_graph_score: float
    freshness_score: float
    hops: int
    matched_alias: str | None
    explanation: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "page_id": self.page_id,
            "title": self.title,
            "type": self.page_type,
            "path": self.path,
            "score": self.score,
            "bm25_score": self.bm25_score,
            "vector_score": self.vector_score,
            "link_graph_score": self.link_graph_score,
            "freshness_score": self.freshness_score,
            "hops": self.hops,
            "matched_alias": self.matched_alias,
            "explanation": self.explanation,
        }


class WikiSearchEngine:
    """Search Markdown wiki pages without requiring live vector services."""

    def __init__(self, resolver: StorageResolver, *, config: dict[str, Any] | None = None):
        self.resolver = resolver
        self.config = config or {}
        self.graph = WikiGraph(resolver)

    def search(self, query: str, *, mode: str = "hybrid", top_k: int = 5, max_hops: int | None = None) -> list[WikiSearchResult]:
        if mode not in {"lexical", "vector", "hybrid"}:
            raise ValueError(f"Unsupported wiki search mode: {mode}")
        query_terms = tokenize(query)
        seeds = self._seed_pages(query_terms)
        hop_limit = self.config.get("max_graph_hops", 2) if max_hops is None else max_hops
        if seeds:
            cluster = self.graph.get_entity_cluster(seeds, max_hops=int(hop_limit))
        else:
            cluster = [
                WikiGraphClusterPage(
                    page=page,
                    hops=0,
                    link_graph_score=0.0,
                    explanation="full wiki scan",
                )
                for page in self.graph.pages.values()
            ]
        results = [self._score_page(query_terms, item, mode=mode) for item in cluster]
        results = [
            result
            for result in results
            if result.score > 0 or (mode == "hybrid" and result.link_graph_score > 0) or not query_terms
        ]
        return sorted(results, key=lambda item: (-item.score, item.hops, item.title.lower()))[:top_k]

    def _seed_pages(self, query_terms: set[str]) -> list[str]:
        scored: list[tuple[float, str]] = []
        for page in self.graph.pages.values():
            searchable_terms = tokenize(" ".join([page.title, *page.aliases, page.body]))
            score = lexical_score(query_terms, searchable_terms)
            if score > 0:
                scored.append((score + page.confidence_score * 0.01, page.page_id))
        return [page_id for _score, page_id in sorted(scored, reverse=True)[:5]]

    def _score_page(self, query_terms: set[str], item: WikiGraphClusterPage, *, mode: str) -> WikiSearchResult:
        page = item.page
        title_terms = tokenize(" ".join([page.title, *page.aliases]))
        body_terms = tokenize(page.body)
        document_terms = title_terms | body_terms
        bm25_score = lexical_score(query_terms, document_terms)
        vector_score = lexical_score(query_terms, title_terms) if title_terms else bm25_score
        if vector_score == 0:
            vector_score = bm25_score
        freshness_score = freshness_score_from_iso(page.last_compiled)
        matched_alias = best_alias_match(query_terms, page.aliases)

        if mode == "lexical":
            final_score = bm25_score
        elif mode == "vector":
            final_score = vector_score
        else:
            weights = resolve_weights(self.config.get("wiki_retrieval_weights"))
            final_score = (
                weights["bm25"] * bm25_score
                + weights["vector"] * vector_score
                + weights["link_graph"] * item.link_graph_score
                + weights["freshness"] * freshness_score
            )
        return WikiSearchResult(
            page_id=page.page_id,
            title=page.title,
            page_type=page.page_type,
            path=page.path,
            score=round(final_score, 6),
            bm25_score=round(bm25_score, 6),
            vector_score=round(vector_score, 6),
            link_graph_score=item.link_graph_score,
            freshness_score=round(freshness_score, 6),
            hops=item.hops,
            matched_alias=matched_alias,
            explanation=item.explanation,
        )


def resolve_weights(configured: dict[str, Any] | None) -> dict[str, float]:
    weights = dict(DEFAULT_WIKI_RETRIEVAL_WEIGHTS)
    for key, value in (configured or {}).items():
        if key in weights:
            weights[key] = float(value)
    total = sum(weights.values())
    if total <= 0:
        return dict(DEFAULT_WIKI_RETRIEVAL_WEIGHTS)
    return {key: value / total for key, value in weights.items()}


def best_alias_match(query_terms: set[str], aliases: list[str]) -> str | None:
    best: tuple[float, str] | None = None
    for alias in aliases:
        score = lexical_score(query_terms, tokenize(alias))
        if score > 0 and (best is None or score > best[0]):
            best = (score, alias)
    return best[1] if best else None


def freshness_score_from_iso(value: str) -> float:
    try:
        compiled = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return 0.0
    now = datetime.now(timezone.utc)
    if compiled.tzinfo is None:
        compiled = compiled.replace(tzinfo=timezone.utc)
    age_days = max(0.0, (now - compiled).total_seconds() / 86400)
    return max(0.0, 1.0 - min(age_days / 365, 1.0))


__all__ = [
    "DEFAULT_WIKI_RETRIEVAL_WEIGHTS",
    "WikiSearchEngine",
    "WikiSearchResult",
    "resolve_weights",
]
