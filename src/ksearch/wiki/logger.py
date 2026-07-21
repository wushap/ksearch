"""Append-only wiki operation log."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ksearch.storage.layout import StorageResolver


LOG_HEADER = "# Wiki Log\n"


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


@dataclass
class WikiLogEntry:
    operation: str
    subject: str
    timestamp: str = field(default_factory=utc_now)
    source: str | None = None
    pages_created: list[str] = field(default_factory=list)
    pages_updated: list[str] = field(default_factory=list)
    contradictions: list[str] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_markdown(self) -> str:
        lines = [f"## {self.timestamp} | {self.operation} | {self.subject}", ""]
        if self.source:
            lines.append(f"- source: {self.source}")
        for label, pages in [
            ("pages_created", self.pages_created),
            ("pages_updated", self.pages_updated),
            ("contradictions", self.contradictions),
        ]:
            if pages:
                lines.append(f"- {label}:")
                for page in pages:
                    lines.append(f"  - {format_page_link(page)}")
        for key in sorted(self.metadata):
            value = self.metadata[key]
            lines.append(f"- {key}: {value}")
        return "\n".join(lines).rstrip() + "\n"


class WikiLogger:
    """Append and query wiki/log.md without rewriting existing entries."""

    def __init__(self, resolver: StorageResolver):
        self.resolver = resolver

    def log_path(self) -> Path:
        return self.resolver.wiki_dir() / "log.md"

    def ensure_log(self) -> None:
        path = self.log_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        if not path.exists():
            path.write_text(LOG_HEADER, encoding="utf-8")

    def append(self, entry: WikiLogEntry) -> Path:
        self.ensure_log()
        path = self.log_path()
        prefix = "" if path.read_text(encoding="utf-8").endswith("\n\n") else "\n"
        with path.open("a", encoding="utf-8") as handle:
            handle.write(prefix)
            handle.write(entry.to_markdown())
        return path

    def tail(self, n: int = 20) -> list[str]:
        entries = self._entries()
        if n <= 0:
            return []
        return entries[-n:]

    def grep(self, pattern: str) -> list[str]:
        needle = pattern.lower()
        return [entry for entry in self._entries() if needle in entry.lower()]

    def _entries(self) -> list[str]:
        path = self.log_path()
        if not path.exists():
            return []
        text = path.read_text(encoding="utf-8")
        chunks = []
        current: list[str] = []
        for line in text.splitlines():
            if line.startswith("# Wiki Log"):
                continue
            if line.startswith("## "):
                if current:
                    chunks.append("\n".join(current).rstrip())
                current = [line]
            elif current:
                current.append(line)
        if current:
            chunks.append("\n".join(current).rstrip())
        return [chunk for chunk in chunks if chunk]


def format_page_link(page: str) -> str:
    if page.startswith("[[") and page.endswith("]]"):
        return page
    return f"[[{page}]]"


__all__ = ["LOG_HEADER", "WikiLogEntry", "WikiLogger", "format_page_link"]
