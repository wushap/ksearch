"""Claim-level provenance tracing for wiki pages."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ksearch.storage.layout import StorageResolver
from ksearch.wiki.page import WikiFrontmatterError, WikiPage, WikiPageValidationError
from ksearch.wiki.source_registry import SourceRegistry


class WikiTraceError(RuntimeError):
    """Raised when a trace request cannot be resolved."""


@dataclass
class TraceResult:
    page: str
    page_path: str
    line: int
    claim: str
    source_id: str
    raw_path: str
    snippet: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "page": self.page,
            "page_path": self.page_path,
            "line": self.line,
            "claim": self.claim,
            "source_id": self.source_id,
            "raw_path": self.raw_path,
            "snippet": self.snippet,
        }


class WikiTracer:
    """Resolve page claim lines back to registered raw evidence."""

    def __init__(self, resolver: StorageResolver):
        self.resolver = resolver

    def trace(self, page_ref: str, line: int, context_lines: int = 2) -> TraceResult:
        if line < 1:
            raise WikiTraceError("--line must be 1 or greater")

        page_path, page = self._find_page(page_ref)
        page_lines = page_path.read_text(encoding="utf-8").splitlines()
        if line > len(page_lines):
            raise WikiTraceError(f"Line {line} is outside page length {len(page_lines)}")

        claim = page_lines[line - 1]
        sources = WikiPage.extract_claim_sources_for_text(claim)
        if not sources:
            raise WikiTraceError(f"No source marker found on line {line}")
        source_id = sources[0]

        record = SourceRegistry(self.resolver).get_source(source_id)
        if record is None:
            raise WikiTraceError(f"Source not found in registry: {source_id}")

        raw_path = self.resolver.store_root() / record.raw_path
        if not raw_path.exists():
            raise WikiTraceError(f"Raw source file not found: {record.raw_path}")

        return TraceResult(
            page=page.frontmatter.title,
            page_path=page_path.relative_to(self.resolver.store_root()).as_posix(),
            line=line,
            claim=claim,
            source_id=source_id,
            raw_path=record.raw_path,
            snippet=extract_snippet(raw_path.read_text(encoding="utf-8"), claim, context_lines=context_lines),
        )

    def _find_page(self, page_ref: str) -> tuple[Path, WikiPage]:
        wiki_dir = self.resolver.wiki_dir()
        direct_path = Path(page_ref)
        candidates: list[Path] = []
        if direct_path.suffix == ".md":
            candidates.append(direct_path if direct_path.is_absolute() else self.resolver.store_root() / direct_path)
            candidates.append(wiki_dir / direct_path)

        for path in candidates:
            if path.exists():
                return path, WikiPage.load(path)

        matches: list[tuple[Path, WikiPage]] = []
        for path in sorted(wiki_dir.rglob("*.md")) if wiki_dir.exists() else []:
            if path.name in {"index.md", "log.md"}:
                continue
            try:
                page = WikiPage.load(path)
            except (WikiFrontmatterError, WikiPageValidationError):
                continue
            names = {page.frontmatter.id, page.frontmatter.title, *page.frontmatter.aliases}
            if page_ref in names:
                matches.append((path, page))

        if not matches:
            raise WikiTraceError(f"Wiki page not found: {page_ref}")
        if len(matches) > 1:
            raise WikiTraceError(f"Ambiguous wiki page reference: {page_ref}")
        return matches[0]


def extract_snippet(raw_text: str, claim: str, context_lines: int = 2) -> str:
    raw_lines = raw_text.splitlines()
    claim_text = remove_source_markers(claim).strip().lstrip("-*").strip()
    best_index = None
    if claim_text:
        lowered_claim = claim_text.lower()
        for index, line in enumerate(raw_lines):
            if lowered_claim in line.lower() or line.lower() in lowered_claim:
                best_index = index
                break
    if best_index is None:
        best_index = 0

    start = max(0, best_index - context_lines)
    end = min(len(raw_lines), best_index + context_lines + 1)
    return "\n".join(raw_lines[start:end])


def remove_source_markers(text: str) -> str:
    return _SOURCE_MARKER_RE.sub("", text)


_SOURCE_MARKER_RE = re.compile(r"\[source:\s*sha256:[A-Fa-f0-9]+\]")


__all__ = ["TraceResult", "WikiTraceError", "WikiTracer", "extract_snippet"]
