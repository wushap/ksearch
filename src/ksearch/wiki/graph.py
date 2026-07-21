"""Explainable wiki graph expansion from Markdown wikilinks."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ksearch.storage.layout import StorageResolver
from ksearch.wiki.indexer import extract_wikilinks_from_text
from ksearch.wiki.page import WikiFrontmatterError, WikiPage, WikiPageValidationError


@dataclass(frozen=True)
class WikiGraphPage:
    page_id: str
    title: str
    page_type: str
    path: str
    aliases: list[str] = field(default_factory=list)
    confidence_score: float = 0.0
    last_compiled: str = ""
    body: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.page_id,
            "title": self.title,
            "type": self.page_type,
            "path": self.path,
            "aliases": self.aliases,
            "confidence_score": self.confidence_score,
            "last_compiled": self.last_compiled,
        }


@dataclass(frozen=True)
class WikiGraphNeighbor:
    page_id: str
    title: str
    hops: int
    via: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "page_id": self.page_id,
            "title": self.title,
            "hops": self.hops,
            "via": self.via,
        }


@dataclass(frozen=True)
class WikiGraphClusterPage:
    page: WikiGraphPage
    hops: int
    link_graph_score: float
    matched_alias: str | None = None
    explanation: str = ""

    def to_dict(self) -> dict[str, Any]:
        payload = self.page.to_dict()
        payload.update(
            {
                "hops": self.hops,
                "link_graph_score": self.link_graph_score,
                "matched_alias": self.matched_alias,
                "explanation": self.explanation,
            }
        )
        return payload


class WikiGraph:
    """Build adjacency and bounded clusters from wiki pages."""

    def __init__(self, resolver: StorageResolver):
        self.resolver = resolver
        self.pages = load_graph_pages(resolver)
        self.title_to_id = build_title_lookup(self.pages)
        self.adjacency = build_adjacency_map(self.pages, self.title_to_id)

    def build_adjacency_map(self) -> dict[str, list[str]]:
        return {page_id: list(neighbors) for page_id, neighbors in self.adjacency.items()}

    def get_neighbors(self, page_id: str, hops: int = 1) -> list[WikiGraphNeighbor]:
        cluster = self._walk({page_id}, max_hops=hops)
        return [
            WikiGraphNeighbor(
                page_id=neighbor_id,
                title=self.pages[neighbor_id].title,
                hops=distance,
                via=via,
            )
            for neighbor_id, (distance, via) in cluster.items()
            if neighbor_id != page_id
        ]

    def get_entity_cluster(self, seed_pages: list[str], max_hops: int = 2) -> list[WikiGraphClusterPage]:
        seed_ids = {self.resolve_page_id(seed) for seed in seed_pages}
        seed_ids.discard(None)
        walked = self._walk({page_id for page_id in seed_ids if page_id}, max_hops=max_hops)
        cluster: list[WikiGraphClusterPage] = []
        for page_id, (hops, via) in walked.items():
            page = self.pages[page_id]
            score = link_graph_score(hops=hops, confidence=page.confidence_score)
            explanation = "seed page" if hops == 0 else f"linked within {hops} hop(s)"
            if via:
                explanation += f" via {self.pages[via].title}"
            cluster.append(
                WikiGraphClusterPage(
                    page=page,
                    hops=hops,
                    link_graph_score=score,
                    explanation=explanation,
                )
            )
        return sorted(cluster, key=lambda item: (-item.link_graph_score, item.hops, item.page.title.lower()))

    def rank_cluster_by_relevance(self, query: str, pages: list[WikiGraphClusterPage]) -> list[WikiGraphClusterPage]:
        query_terms = tokenize(query)

        def sort_key(item: WikiGraphClusterPage) -> tuple[float, float, str]:
            searchable = " ".join([item.page.title, *item.page.aliases, item.page.body])
            relevance = lexical_score(query_terms, tokenize(searchable))
            return (-(relevance + item.link_graph_score), -item.page.confidence_score, item.page.title.lower())

        return sorted(pages, key=sort_key)

    def resolve_page_id(self, value: str) -> str | None:
        if value in self.pages:
            return value
        return self.title_to_id.get(normalize_title(value))

    def _walk(self, seed_ids: set[str], *, max_hops: int) -> dict[str, tuple[int, str | None]]:
        visited: dict[str, tuple[int, str | None]] = {}
        queue: deque[tuple[str, int, str | None]] = deque((page_id, 0, None) for page_id in sorted(seed_ids))
        while queue:
            page_id, hops, via = queue.popleft()
            if page_id in visited or page_id not in self.pages:
                continue
            visited[page_id] = (hops, via)
            if hops >= max_hops:
                continue
            for neighbor_id in self.adjacency.get(page_id, []):
                if neighbor_id not in visited:
                    queue.append((neighbor_id, hops + 1, page_id))
        return visited


def load_graph_pages(resolver: StorageResolver) -> dict[str, WikiGraphPage]:
    pages: dict[str, WikiGraphPage] = {}
    for path in wiki_page_paths(resolver):
        try:
            page = WikiPage.load(path)
        except (WikiFrontmatterError, WikiPageValidationError):
            continue
        relative = path.relative_to(resolver.store_root()).as_posix()
        pages[page.frontmatter.id] = WikiGraphPage(
            page_id=page.frontmatter.id,
            title=page.frontmatter.title,
            page_type=page.frontmatter.type,
            path=relative,
            aliases=list(page.frontmatter.aliases),
            confidence_score=page.frontmatter.confidence_score,
            last_compiled=page.frontmatter.last_compiled,
            body=page.body,
        )
    return pages


def build_title_lookup(pages: dict[str, WikiGraphPage]) -> dict[str, str]:
    lookup: dict[str, str] = {}
    for page in pages.values():
        lookup[normalize_title(page.title)] = page.page_id
    for page in pages.values():
        for alias in page.aliases:
            lookup.setdefault(normalize_title(alias), page.page_id)
    return lookup


def build_adjacency_map(
    pages: dict[str, WikiGraphPage],
    title_to_id: dict[str, str] | None = None,
) -> dict[str, list[str]]:
    title_to_id = title_to_id or build_title_lookup(pages)
    adjacency: dict[str, list[str]] = {page_id: [] for page_id in pages}
    for page_id, page in pages.items():
        seen: set[str] = set()
        for link in extract_wikilinks_from_text(page.body):
            target_id = title_to_id.get(normalize_title(link))
            if target_id and target_id != page_id and target_id not in seen:
                adjacency[page_id].append(target_id)
                seen.add(target_id)
    return adjacency


def wiki_page_paths(resolver: StorageResolver) -> list[Path]:
    wiki_dir = resolver.wiki_dir()
    if not wiki_dir.exists():
        return []
    return sorted(path for path in wiki_dir.rglob("*.md") if path.name not in {"index.md", "log.md"})


def normalize_title(value: str) -> str:
    return " ".join(value.split("|", 1)[0].split("#", 1)[0].strip().lower().split())


def tokenize(text: str) -> set[str]:
    import re

    return {
        token
        for token in re.findall(r"[a-zA-Z0-9][a-zA-Z0-9_-]{1,}", text.lower())
        if token not in {"the", "and", "with", "from", "that", "this", "into", "only"}
    }


def lexical_score(query_terms: set[str], document_terms: set[str]) -> float:
    if not query_terms:
        return 0.0
    exact = len(query_terms & document_terms) / len(query_terms)
    fuzzy_hits = sum(1 for term in query_terms if term in document_terms or fuzzy_term_match(term, document_terms))
    return max(exact, fuzzy_hits / len(query_terms))


def fuzzy_term_match(term: str, candidates: set[str]) -> bool:
    if len(term) < 4:
        return False
    for candidate in candidates:
        if abs(len(candidate) - len(term)) > 2:
            continue
        if levenshtein_distance(term, candidate) <= 2:
            return True
    return False


def levenshtein_distance(left: str, right: str) -> int:
    if left == right:
        return 0
    if not left:
        return len(right)
    if not right:
        return len(left)
    previous = list(range(len(right) + 1))
    for left_index, left_char in enumerate(left, start=1):
        current = [left_index]
        for right_index, right_char in enumerate(right, start=1):
            current.append(
                min(
                    current[-1] + 1,
                    previous[right_index] + 1,
                    previous[right_index - 1] + (left_char != right_char),
                )
            )
        previous = current
    return previous[-1]


def link_graph_score(*, hops: int, confidence: float) -> float:
    hop_weight = 1.0 / (hops + 1)
    return round(hop_weight * max(0.0, min(1.0, confidence)), 6)


__all__ = [
    "WikiGraph",
    "WikiGraphClusterPage",
    "WikiGraphNeighbor",
    "WikiGraphPage",
    "build_adjacency_map",
    "lexical_score",
    "load_graph_pages",
]
