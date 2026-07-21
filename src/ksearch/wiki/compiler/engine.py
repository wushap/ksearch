"""Deterministic wiki compiler engine."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any

from ksearch.storage.layout import StorageResolver
from ksearch.wiki.indexer import WikiIndexer
from ksearch.wiki.logger import WikiLogEntry, WikiLogger
from ksearch.wiki.page import WikiFrontmatter, WikiPage
from ksearch.wiki.compiler.linker import load_link_targets, weave_wikilinks
from ksearch.wiki.compiler.upsert import append_evidence, append_to_section, merge_frontmatter_sources
from ksearch.wiki.source_registry import SourceRecord, SourceRegistry, utc_now


class WikiCompileError(RuntimeError):
    """Raised when a source cannot be compiled."""


@dataclass(frozen=True)
class CompileResult:
    source_id: str
    pages_created: list[str] = field(default_factory=list)
    pages_updated: list[str] = field(default_factory=list)
    contradictions: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    dry_run: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "source_id": self.source_id,
            "pages_created": self.pages_created,
            "pages_updated": self.pages_updated,
            "contradictions": self.contradictions,
            "warnings": self.warnings,
            "dry_run": self.dry_run,
        }


class WikiCompiler:
    """Compile registered raw sources into Markdown wiki pages.

    This first compiler pass is intentionally deterministic: it creates or
    updates a source page that preserves provenance and gives later LLM-backed
    extraction a stable artifact to build on.
    """

    def __init__(
        self,
        resolver: StorageResolver,
        registry: SourceRegistry | None = None,
        indexer: WikiIndexer | None = None,
        logger: WikiLogger | None = None,
    ):
        self.resolver = resolver
        self.registry = registry or SourceRegistry(resolver)
        self.indexer = indexer or WikiIndexer(resolver)
        self.logger = logger or WikiLogger(resolver)

    def compile_source(self, source_id: str, dry_run: bool = False) -> CompileResult:
        record = self.registry.get_source(source_id)
        if record is None:
            raise WikiCompileError(f"Source not found: {source_id}")

        try:
            return self._compile_record(record, dry_run=dry_run)
        except Exception as exc:
            if not dry_run:
                self.registry.mark_failed(source_id, str(exc))
            if isinstance(exc, WikiCompileError):
                raise
            raise WikiCompileError(f"Failed to compile source {source_id}: {exc}") from exc

    def _compile_record(self, record: SourceRecord, *, dry_run: bool) -> CompileResult:
        self.registry.assert_raw_unchanged(record.source_id)
        raw_path = self.resolver.store_root() / record.raw_path
        raw_text = raw_path.read_text(encoding="utf-8")
        page_id = f"source-{record.source_id.removeprefix('sha256:')[:16]}"
        page_path = self.resolver.wiki_dir() / "sources" / f"{page_id}.md"
        page_title = record.title
        existed = page_path.exists()
        page = build_source_page(record, raw_text, page_id=page_id, title=page_title)
        if existed:
            page = upsert_source_page(WikiPage.load(page_path), record, raw_text)
        page.body = weave_wikilinks(
            page.body,
            load_link_targets(self.resolver, exclude_page_id=page.frontmatter.id),
        )

        result = CompileResult(
            source_id=record.source_id,
            pages_created=[] if existed else [page_title],
            pages_updated=[page_title] if existed else [],
            dry_run=dry_run,
        )

        if dry_run:
            return result

        page.save(page_path)
        self.indexer.rebuild()
        self.logger.append(
            WikiLogEntry(
                operation="compile",
                subject=record.source_id,
                source=record.raw_path,
                pages_created=result.pages_created,
                pages_updated=result.pages_updated,
            )
        )
        self.registry.mark_compiled(record.source_id, [page_id])
        return result


def build_source_page(record: SourceRecord, raw_text: str, *, page_id: str, title: str) -> WikiPage:
    """Build a deterministic source page from raw Markdown evidence."""
    timestamp = utc_now()
    frontmatter = WikiFrontmatter(
        id=page_id,
        type="source",
        title=title,
        aliases=[],
        tags=["source"],
        status="active",
        last_compiled=timestamp,
        sources=[record.source_id],
        confidence_score=0.75,
        contradictions=[],
        metadata={
            "raw_path": record.raw_path,
            "origin_url": record.origin_url,
            "source_type": record.source_type,
        },
    )
    summary = summarize_source(raw_text)
    claim = first_claim(raw_text) or summary
    body = "\n".join(
        [
            f"# {title}",
            "",
            "## Summary",
            "",
            summary,
            "",
            "## Key Claims",
            "",
            f"- {claim} [source: {record.source_id}]",
            "",
            "## Evidence",
            "",
            f"- Raw evidence stored at `{record.raw_path}`. [source: {record.source_id}]",
            "",
            "## Related Concepts",
            "",
            "## Contradictions",
            "",
            "## Open Questions",
            "",
            "## Source Notes",
            "",
            source_note(record),
            "",
        ]
    )
    return WikiPage(frontmatter=frontmatter, body=body)


def upsert_source_page(page: WikiPage, record: SourceRecord, raw_text: str) -> WikiPage:
    """Append new evidence to an existing source page without rewriting manual edits."""
    timestamp = utc_now()
    page.frontmatter.last_compiled = timestamp
    page.frontmatter.status = "active"
    page.frontmatter.metadata = {
        **page.frontmatter.metadata,
        "raw_path": record.raw_path,
        "origin_url": record.origin_url,
        "source_type": record.source_type,
    }
    merge_frontmatter_sources(page, [record.source_id])
    evidence = f"- {first_claim(raw_text) or summarize_source(raw_text)}"
    append_evidence(page, evidence, record.source_id)
    note = source_note(record)
    if note not in page.body:
        page.body = append_to_section(page.body, "Source Notes", note)
    return page


def summarize_source(raw_text: str, *, max_chars: int = 280) -> str:
    for block in content_blocks(raw_text):
        cleaned = clean_markdown_text(block)
        if cleaned:
            return truncate(cleaned, max_chars)
    cleaned = clean_markdown_text(raw_text)
    if cleaned:
        return truncate(cleaned, max_chars)
    return "No summary could be extracted from the source."


def first_claim(raw_text: str, *, max_chars: int = 240) -> str:
    text = clean_markdown_text("\n\n".join(content_blocks(raw_text))) or clean_markdown_text(raw_text)
    for sentence in re.split(r"(?<=[.!?])\s+", text):
        stripped = sentence.strip()
        if stripped:
            return truncate(stripped, max_chars)
    return ""


def content_blocks(raw_text: str) -> list[str]:
    return [
        block
        for block in raw_text.split("\n\n")
        if block.strip() and not all(line.strip().startswith("#") for line in block.splitlines() if line.strip())
    ]


def clean_markdown_text(markdown: str) -> str:
    text = re.sub(r"```.*?```", " ", markdown, flags=re.DOTALL)
    text = re.sub(r"`([^`]*)`", r"\1", text)
    text = re.sub(r"!\[[^\]]*\]\([^)]+\)", " ", text)
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    text = re.sub(r"^#{1,6}\s+", "", text, flags=re.MULTILINE)
    text = re.sub(r"^\s*[-*+]\s+", "", text, flags=re.MULTILINE)
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def truncate(text: str, max_chars: int) -> str:
    if len(text) <= max_chars:
        return text
    return text[: max_chars - 1].rstrip() + "..."


def source_note(record: SourceRecord) -> str:
    details = {
        "source_id": record.source_id,
        "source_type": record.source_type,
        "raw_path": record.raw_path,
        "origin_url": record.origin_url,
    }
    return "```json\n" + json.dumps(details, indent=2, sort_keys=True) + "\n```"


__all__ = [
    "CompileResult",
    "WikiCompileError",
    "WikiCompiler",
    "build_source_page",
    "upsert_source_page",
]
