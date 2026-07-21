"""Deterministic lint checks for Markdown wiki pages."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ksearch.storage.layout import StorageResolver
from ksearch.wiki.indexer import WikiIndexer
from ksearch.wiki.page import WikiFrontmatterError, WikiPage, WikiPageValidationError
from ksearch.wiki.shadow_index import WikiShadowIndex
from ksearch.wiki.source_registry import SourceRegistry


KEY_CLAIMS_SECTION = "Key Claims"
INDEX_PAGE = "index.md"
LOG_PAGE = "log.md"


@dataclass
class LintIssue:
    code: str
    message: str
    path: str | None = None
    line: int | None = None
    target: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "message": self.message,
            "path": self.path,
            "line": self.line,
            "target": self.target,
        }


@dataclass
class WikiLintReport:
    pages: int = 0
    errors: list[LintIssue] = field(default_factory=list)
    warnings: list[LintIssue] = field(default_factory=list)
    contradictions: int = 0

    @property
    def error_count(self) -> int:
        return len(self.errors)

    @property
    def warning_count(self) -> int:
        return len(self.warnings)

    def to_dict(self) -> dict[str, Any]:
        return {
            "errors": [issue.to_dict() for issue in self.errors],
            "warnings": [issue.to_dict() for issue in self.warnings],
            "summary": {
                "pages": self.pages,
                "errors": self.error_count,
                "warnings": self.warning_count,
                "contradictions": self.contradictions,
            },
        }


class WikiLinter:
    """Run static checks over the wiki directory."""

    def __init__(self, resolver: StorageResolver):
        self.resolver = resolver

    def lint(self) -> WikiLintReport:
        report = WikiLintReport()
        schema = self._load_schema(report)
        pages: list[tuple[Path, WikiPage]] = []

        for path in self._page_paths():
            relative_path = self._relative(path)
            try:
                page = WikiPage.load(path)
            except WikiFrontmatterError as exc:
                report.errors.append(
                    LintIssue("missing_or_invalid_frontmatter", str(exc), relative_path)
                )
                continue
            except WikiPageValidationError as exc:
                for error in exc.errors:
                    report.errors.append(
                        LintIssue("invalid_frontmatter", error, relative_path)
                    )
                continue

            report.pages += 1
            if schema is not None:
                try:
                    page.validate(schema)
                except WikiPageValidationError as exc:
                    for error in exc.errors:
                        report.errors.append(
                            LintIssue("schema_validation", error, relative_path)
                        )

            pages.append((path, page))

        known_names = self._known_names(pages)
        incoming = {page.frontmatter.id: 0 for _path, page in pages}

        for path, page in pages:
            relative_path = self._relative(path)
            for link in page.extract_wikilinks():
                target = normalize_wikilink_target(link)
                target_id = known_names.get(target)
                if target_id is None:
                    report.errors.append(
                        LintIssue(
                            "broken_wikilink",
                            f"Broken link: [[{target}]] in {relative_path}",
                            relative_path,
                            target=target,
                        )
                    )
                elif target_id != page.frontmatter.id:
                    incoming[target_id] = incoming.get(target_id, 0) + 1

            self._check_key_claim_sources(report, path, page)
            self._check_contradictions(report, path, page)

        registered_sources = self._registered_sources()
        if registered_sources is not None:
            self._check_registered_sources(report, pages, registered_sources)

        self._check_orphans(report, pages, incoming)
        self._check_index_drift(report, pages, known_names)
        self._check_shadow_index(report)
        self._check_log_presence(report, pages)
        return report

    def _load_schema(self, report: WikiLintReport) -> dict[str, Any] | None:
        schema_path = self.resolver.schema_dir() / "schema.json"
        if not schema_path.exists():
            report.errors.append(
                LintIssue(
                    "schema_missing",
                    f"Missing schema: {self._relative(schema_path)}",
                    self._relative(schema_path),
                )
            )
            return None
        try:
            return json.loads(schema_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            report.errors.append(
                LintIssue(
                    "schema_invalid",
                    f"Invalid schema JSON: {exc.msg}",
                    self._relative(schema_path),
                    exc.lineno,
                )
            )
            return None

    def _page_paths(self) -> list[Path]:
        wiki_dir = self.resolver.wiki_dir()
        if not wiki_dir.exists():
            return []
        return sorted(
            path
            for path in wiki_dir.rglob("*.md")
            if path.name not in {INDEX_PAGE, LOG_PAGE}
        )

    def _known_names(self, pages: list[tuple[Path, WikiPage]]) -> dict[str, str]:
        known: dict[str, str] = {}
        for _path, page in pages:
            known[page.frontmatter.title] = page.frontmatter.id
            known[page.frontmatter.id] = page.frontmatter.id
            for alias in page.frontmatter.aliases:
                known[alias] = page.frontmatter.id
        return known

    def _check_key_claim_sources(self, report: WikiLintReport, path: Path, page: WikiPage) -> None:
        section = extract_h2_section(page.body, KEY_CLAIMS_SECTION)
        if section is None:
            return
        start_line, text = section
        for offset, line in enumerate(text.splitlines(), start=0):
            stripped = line.strip()
            if not stripped or not stripped.startswith(("-", "*")):
                continue
            if not page.extract_claim_sources_for_text(stripped):
                report.warnings.append(
                    LintIssue(
                        "claim_without_source",
                        f"Claim without source: {self._relative(path)}:{start_line + offset}",
                        self._relative(path),
                        start_line + offset,
                    )
                )

    def _check_contradictions(self, report: WikiLintReport, path: Path, page: WikiPage) -> None:
        for contradiction in page.frontmatter.contradictions:
            if contradiction.status == "unresolved":
                report.contradictions += 1
                report.warnings.append(
                    LintIssue(
                        "unresolved_contradiction",
                        f"Unresolved contradiction: {self._relative(path)}",
                        self._relative(path),
                        target=contradiction.source,
                    )
                )

    def _registered_sources(self) -> set[str] | None:
        if not self.resolver.source_registry_db().exists():
            return None
        return {record.source_id for record in SourceRegistry(self.resolver).list_sources()}

    def _check_registered_sources(
        self,
        report: WikiLintReport,
        pages: list[tuple[Path, WikiPage]],
        registered_sources: set[str],
    ) -> None:
        for path, page in pages:
            for source in sorted(set(page.frontmatter.sources + page.extract_claim_sources())):
                if source not in registered_sources:
                    report.warnings.append(
                        LintIssue(
                            "source_not_registered",
                            f"Missing source in registry: {source}",
                            self._relative(path),
                            target=source,
                        )
                    )

    def _check_orphans(
        self,
        report: WikiLintReport,
        pages: list[tuple[Path, WikiPage]],
        incoming: dict[str, int],
    ) -> None:
        if len(pages) <= 1:
            return
        for path, page in pages:
            if incoming.get(page.frontmatter.id, 0) == 0:
                report.warnings.append(
                    LintIssue(
                        "orphan_page",
                        f"Orphan page: {self._relative(path)}",
                        self._relative(path),
                    )
                )

    def _check_index_drift(
        self,
        report: WikiLintReport,
        pages: list[tuple[Path, WikiPage]],
        known_names: dict[str, str],
    ) -> None:
        index_path = self.resolver.wiki_dir() / INDEX_PAGE
        if pages and not index_path.exists():
            report.warnings.append(
                LintIssue("index_missing", "Missing wiki/index.md", self._relative(index_path))
            )
            return

        result = WikiIndexer(self.resolver).check()
        for title in result.missing_pages:
            report.warnings.append(
                LintIssue(
                    "index_drift",
                    f"Page missing from index: [[{title}]]",
                    self._relative(index_path),
                    target=title,
                )
            )

        for link in result.extra_links:
            if link not in known_names:
                report.warnings.append(
                    LintIssue(
                        "index_broken_link",
                        f"Index links missing page: [[{link}]]",
                        self._relative(index_path),
                        target=link,
                    )
                )

        if result.drift and not result.missing_pages and not result.extra_links:
            report.warnings.append(
                LintIssue(
                    "index_drift",
                    "wiki/index.md differs from generated index",
                    self._relative(index_path),
                )
            )

    def _check_log_presence(self, report: WikiLintReport, pages: list[tuple[Path, WikiPage]]) -> None:
        log_path = self.resolver.wiki_dir() / LOG_PAGE
        if pages and not log_path.exists():
            report.warnings.append(
                LintIssue("log_missing", "Missing wiki/log.md", self._relative(log_path))
            )

    def _check_shadow_index(self, report: WikiLintReport) -> None:
        shadow = WikiShadowIndex(self.resolver)
        if not shadow.path().exists():
            return
        for issue in shadow.status().issues:
            report.warnings.append(
                LintIssue(
                    issue.code,
                    issue.message,
                    issue.path,
                    target=issue.wiki_page_id,
                )
            )

    def _relative(self, path: Path) -> str:
        try:
            return path.relative_to(self.resolver.store_root()).as_posix()
        except ValueError:
            return path.as_posix()


def normalize_wikilink_target(link: str) -> str:
    target = link.split("|", 1)[0].split("#", 1)[0].strip()
    return target


def WikiPageLinks(markdown: str) -> list[str]:
    page = WikiPage.__new__(WikiPage)
    page.body = markdown
    return page.extract_wikilinks()


def extract_h2_section(markdown: str, section_title: str) -> tuple[int, str] | None:
    lines = markdown.splitlines()
    start_index = None
    for index, line in enumerate(lines):
        if line.strip() == f"## {section_title}":
            start_index = index + 1
            break
    if start_index is None:
        return None

    end_index = len(lines)
    for index in range(start_index, len(lines)):
        if lines[index].startswith("## "):
            end_index = index
            break

    return start_index + 1, "\n".join(lines[start_index:end_index])


__all__ = [
    "LintIssue",
    "WikiLintReport",
    "WikiLinter",
    "extract_h2_section",
    "normalize_wikilink_target",
]
