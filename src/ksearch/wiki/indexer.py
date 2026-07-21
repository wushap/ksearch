"""Regenerate and check wiki/index.md from parsed pages."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ksearch.storage.layout import StorageResolver
from ksearch.wiki.page import WikiFrontmatterError, WikiPage, WikiPageValidationError


INDEX_FILENAME = "index.md"


@dataclass
class IndexedPage:
    page_id: str
    title: str
    page_type: str
    path: str
    confidence_score: float
    summary: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.page_id,
            "title": self.title,
            "type": self.page_type,
            "path": self.path,
            "confidence_score": self.confidence_score,
            "summary": self.summary,
        }


@dataclass
class IndexCheckResult:
    ok: bool
    missing_pages: list[str] = field(default_factory=list)
    extra_links: list[str] = field(default_factory=list)
    drift: bool = False
    expected_hash: str | None = None
    actual_hash: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "missing_pages": self.missing_pages,
            "extra_links": self.extra_links,
            "drift": self.drift,
            "expected_hash": self.expected_hash,
            "actual_hash": self.actual_hash,
        }


class WikiIndexer:
    """Build and check the wiki index from current pages."""

    def __init__(self, resolver: StorageResolver):
        self.resolver = resolver

    def collect_pages(self) -> list[IndexedPage]:
        pages: list[IndexedPage] = []
        wiki_dir = self.resolver.wiki_dir()
        if not wiki_dir.exists():
            return []

        for path in sorted(wiki_dir.rglob("*.md")):
            if path.name in {INDEX_FILENAME, "log.md"}:
                continue
            try:
                page = WikiPage.load(path)
            except (WikiFrontmatterError, WikiPageValidationError):
                continue
            pages.append(
                IndexedPage(
                    page_id=page.frontmatter.id,
                    title=page.frontmatter.title,
                    page_type=page.frontmatter.type,
                    path=path.relative_to(self.resolver.store_root()).as_posix(),
                    confidence_score=page.frontmatter.confidence_score,
                    summary=extract_summary(page.body),
                )
            )

        return sorted(pages, key=lambda item: (page_type_order(item.page_type), item.title.lower()))

    def build_index(self) -> str:
        pages = self.collect_pages()
        grouped: dict[str, list[IndexedPage]] = {}
        for page in pages:
            grouped.setdefault(page.page_type, []).append(page)

        lines = ["# Wiki Index", ""]
        for heading, page_types in [
            ("Concepts", ["concept"]),
            ("Entities", ["entity"]),
            ("Sources", ["source"]),
            ("Syntheses", ["synthesis", "comparison"]),
            ("Reports", ["report"]),
        ]:
            lines.append(f"## {heading}")
            lines.append("")
            entries = []
            for page_type in page_types:
                entries.extend(grouped.get(page_type, []))
            if entries:
                for page in entries:
                    lines.append(format_index_entry(page))
            lines.append("")

        return "\n".join(lines).rstrip() + "\n"

    def rebuild(self) -> Path:
        index_path = self.resolver.wiki_dir() / INDEX_FILENAME
        index_path.parent.mkdir(parents=True, exist_ok=True)
        index_path.write_text(self.build_index(), encoding="utf-8")
        return index_path

    def check(self) -> IndexCheckResult:
        expected = self.build_index()
        index_path = self.resolver.wiki_dir() / INDEX_FILENAME
        actual = index_path.read_text(encoding="utf-8") if index_path.exists() else ""
        expected_titles = {page.title for page in self.collect_pages()}
        actual_links = set(extract_wikilinks_from_text(actual))
        missing_pages = sorted(expected_titles - actual_links)
        extra_links = sorted(actual_links - expected_titles)
        expected_hash = content_hash(expected)
        actual_hash = content_hash(actual)
        drift = expected != actual
        return IndexCheckResult(
            ok=not drift and not missing_pages and not extra_links,
            missing_pages=missing_pages,
            extra_links=extra_links,
            drift=drift,
            expected_hash=expected_hash,
            actual_hash=actual_hash,
        )


def format_index_entry(page: IndexedPage) -> str:
    suffix = f" — {page.summary}" if page.summary else ""
    return f"- [[{page.title}]]{suffix} `confidence: {page.confidence_score:.2f}`"


def extract_summary(body: str) -> str:
    section = extract_h2_section(body, "Summary")
    if not section:
        return ""
    for line in section.splitlines():
        stripped = line.strip()
        if stripped and not stripped.startswith("#") and not stripped.startswith("-"):
            return stripped
    return ""


def extract_h2_section(markdown: str, title: str) -> str | None:
    lines = markdown.splitlines()
    start = None
    for index, line in enumerate(lines):
        if line.strip() == f"## {title}":
            start = index + 1
            break
    if start is None:
        return None
    end = len(lines)
    for index in range(start, len(lines)):
        if lines[index].startswith("## "):
            end = index
            break
    return "\n".join(lines[start:end])


def extract_wikilinks_from_text(text: str) -> list[str]:
    page = WikiPage.__new__(WikiPage)
    page.body = text
    return [link.split("|", 1)[0].split("#", 1)[0].strip() for link in page.extract_wikilinks()]


def page_type_order(page_type: str) -> int:
    order = {
        "concept": 0,
        "entity": 1,
        "source": 2,
        "synthesis": 3,
        "comparison": 4,
        "report": 5,
    }
    return order.get(page_type, 99)


def content_hash(text: str) -> str:
    import hashlib

    return "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest()


__all__ = [
    "IndexCheckResult",
    "IndexedPage",
    "WikiIndexer",
    "extract_summary",
    "format_index_entry",
]
