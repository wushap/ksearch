"""File ingestion for immutable wiki raw sources."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from markitdown import MarkItDown

from ksearch.converter import ContentConverter
from ksearch.storage.layout import StorageResolver
from ksearch.web.cleaner import clean_content
from ksearch.wiki.source_registry import SourceRecord, SourceRegistry, sha256_bytes, utc_now


SUPPORTED_FILE_EXTENSIONS = {".md", ".txt", ".pdf", ".docx", ".html"}


class WikiIngestError(RuntimeError):
    """Raised when a wiki source cannot be ingested."""


@dataclass(frozen=True)
class FileIngestPlan:
    source_path: str
    title: str
    source_type: str
    raw_path: str
    source_id: str
    content_hash: str
    metadata: dict[str, Any]
    dry_run: bool
    compile_requested: bool
    compile_skipped_reason: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "source_path": self.source_path,
            "title": self.title,
            "source_type": self.source_type,
            "raw_path": self.raw_path,
            "source_id": self.source_id,
            "content_hash": self.content_hash,
            "metadata": self.metadata,
            "dry_run": self.dry_run,
            "compile_requested": self.compile_requested,
            "compile_skipped_reason": self.compile_skipped_reason,
        }


@dataclass(frozen=True)
class FileIngestResult:
    record: SourceRecord | None
    plan: FileIngestPlan
    created: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "record": self.record.to_dict() if self.record else None,
            "plan": self.plan.to_dict(),
            "created": self.created,
        }


@dataclass(frozen=True)
class UrlIngestPlan:
    url: str
    title: str
    source_type: str
    raw_path: str
    source_id: str
    content_hash: str
    fetched_at: str
    metadata: dict[str, Any]
    dry_run: bool
    compile_requested: bool
    compile_skipped_reason: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "url": self.url,
            "title": self.title,
            "source_type": self.source_type,
            "raw_path": self.raw_path,
            "source_id": self.source_id,
            "content_hash": self.content_hash,
            "fetched_at": self.fetched_at,
            "metadata": self.metadata,
            "dry_run": self.dry_run,
            "compile_requested": self.compile_requested,
            "compile_skipped_reason": self.compile_skipped_reason,
        }


@dataclass(frozen=True)
class UrlIngestResult:
    record: SourceRecord | None
    plan: UrlIngestPlan
    created: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "record": self.record.to_dict() if self.record else None,
            "plan": self.plan.to_dict(),
            "created": self.created,
        }


class WikiFileIngester:
    """Convert local files to Markdown snapshots and register them."""

    def __init__(self, resolver: StorageResolver, registry: SourceRegistry | None = None):
        self.resolver = resolver
        self.registry = registry or SourceRegistry(resolver)

    def plan_file(
        self,
        source_path: str | Path,
        *,
        title: str | None = None,
        compile_requested: bool = True,
        dry_run: bool = False,
    ) -> FileIngestPlan:
        path = self._resolve_input_path(source_path)
        content = self._convert_file(path)
        content_bytes = content.encode("utf-8")
        content_hash = sha256_bytes(content_bytes)
        inferred_title = title or _title_from_path(path)
        raw_path = self._raw_path(path, inferred_title, content_hash)
        metadata = self._metadata(path)

        return FileIngestPlan(
            source_path=str(path),
            title=inferred_title,
            source_type=_source_type_for(path),
            raw_path=raw_path,
            source_id=content_hash,
            content_hash=content_hash,
            metadata=metadata,
            dry_run=dry_run,
            compile_requested=compile_requested,
            compile_skipped_reason=None,
        )

    def ingest_file(
        self,
        source_path: str | Path,
        *,
        title: str | None = None,
        compile_requested: bool = True,
        dry_run: bool = False,
    ) -> FileIngestResult:
        path = self._resolve_input_path(source_path)
        content = self._convert_file(path)
        content_hash = sha256_bytes(content.encode("utf-8"))
        inferred_title = title or _title_from_path(path)
        raw_path = self._raw_path(path, inferred_title, content_hash)
        metadata = self._metadata(path)
        plan = FileIngestPlan(
            source_path=str(path),
            title=inferred_title,
            source_type=_source_type_for(path),
            raw_path=raw_path,
            source_id=content_hash,
            content_hash=content_hash,
            metadata=metadata,
            dry_run=dry_run,
            compile_requested=compile_requested,
            compile_skipped_reason=None,
        )

        if dry_run:
            return FileIngestResult(record=None, plan=plan, created=False)

        existing = self.registry.detect_duplicate(content)
        record = self.registry.register_source(
            title=inferred_title,
            source_type=plan.source_type,
            content=content,
            raw_path=raw_path,
            metadata=metadata,
        )
        return FileIngestResult(record=record, plan=plan, created=existing is None)

    def _resolve_input_path(self, source_path: str | Path) -> Path:
        path = Path(source_path).expanduser().resolve()
        if not path.exists():
            raise WikiIngestError(f"File not found: {source_path}")
        if not path.is_file():
            raise WikiIngestError(f"Input path is not a file: {source_path}")
        if path.suffix.lower() not in SUPPORTED_FILE_EXTENSIONS:
            raise WikiIngestError(
                f"Unsupported file extension {path.suffix!r}; supported extensions: "
                f"{', '.join(sorted(SUPPORTED_FILE_EXTENSIONS))}"
            )
        return path

    def _convert_file(self, path: Path) -> str:
        suffix = path.suffix.lower()
        if suffix in {".md", ".txt"}:
            text = path.read_text(encoding="utf-8")
        else:
            try:
                result = MarkItDown().convert(str(path))
            except Exception as exc:
                raise WikiIngestError(f"Failed to convert file to Markdown: {path}") from exc
            text = result.text_content

        cleaned = clean_content(text)
        if not cleaned:
            raise WikiIngestError(f"Converted Markdown is empty: {path}")
        return cleaned.rstrip() + "\n"

    def _raw_path(self, source_path: Path, title: str, content_hash: str) -> str:
        digest = content_hash.removeprefix("sha256:")[:16]
        slug = _slugify(title) or _slugify(source_path.stem) or "source"
        return f"raw/sources/{slug}-{digest}.md"

    def _metadata(self, path: Path) -> dict[str, Any]:
        stat = path.stat()
        return {
            "input_path": str(path),
            "input_extension": path.suffix.lower(),
            "input_size_bytes": stat.st_size,
        }


class WikiUrlIngester:
    """Fetch a URL, save a clean Markdown snapshot, and register it."""

    def __init__(
        self,
        resolver: StorageResolver,
        registry: SourceRegistry | None = None,
        converter: ContentConverter | None = None,
    ):
        self.resolver = resolver
        self.registry = registry or SourceRegistry(resolver)
        self.converter = converter or ContentConverter()

    def ingest_url(
        self,
        url: str,
        *,
        title: str | None = None,
        compile_requested: bool = True,
        dry_run: bool = False,
    ) -> UrlIngestResult:
        normalized_url = _validate_url(url)
        fetched_at = utc_now()
        content = self._fetch_markdown(normalized_url)
        content_hash = sha256_bytes(content.encode("utf-8"))
        inferred_title = title or _title_from_markdown(content) or _title_from_url(normalized_url)
        metadata: dict[str, Any] = {
            "fetched_at": fetched_at,
            "url_host": urlparse(normalized_url).netloc,
        }
        if not dry_run:
            changed = self.registry.detect_changed_source(origin_url=normalized_url, content=content)
            if changed is not None:
                metadata["previous_source_id"] = changed.source_id
        raw_path = self._raw_path(normalized_url, inferred_title, content_hash)
        plan = UrlIngestPlan(
            url=normalized_url,
            title=inferred_title,
            source_type="web",
            raw_path=raw_path,
            source_id=content_hash,
            content_hash=content_hash,
            fetched_at=fetched_at,
            metadata=metadata,
            dry_run=dry_run,
            compile_requested=compile_requested,
            compile_skipped_reason=None,
        )

        if dry_run:
            return UrlIngestResult(record=None, plan=plan, created=False)

        existing = self.registry.detect_duplicate(content)
        record = self.registry.register_source(
            title=inferred_title,
            source_type="web",
            origin_url=normalized_url,
            content=content,
            raw_path=raw_path,
            metadata=metadata,
            now=fetched_at,
        )
        return UrlIngestResult(record=record, plan=plan, created=existing is None)

    def _fetch_markdown(self, url: str) -> str:
        content = self.converter.convert_url(url)
        cleaned = clean_content(content)
        if not cleaned:
            raise WikiIngestError(f"URL conversion produced no Markdown content: {url}")
        return cleaned.rstrip() + "\n"

    def _raw_path(self, url: str, title: str, content_hash: str) -> str:
        digest = content_hash.removeprefix("sha256:")[:16]
        parsed = urlparse(url)
        slug = _slugify(title) or _slugify(parsed.netloc) or "snapshot"
        return f"raw/snapshots/{slug}-{digest}.md"


def _source_type_for(path: Path) -> str:
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        return "pdf"
    if suffix == ".html":
        return "html"
    return "file"


def _title_from_path(path: Path) -> str:
    title = re.sub(r"[_-]+", " ", path.stem).strip()
    return title.title() if title else path.name


def _slugify(value: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", value.strip().lower()).strip("-")
    return re.sub(r"-{2,}", "-", slug)


def _validate_url(url: str) -> str:
    parsed = urlparse(url.strip())
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise WikiIngestError(f"Unsupported URL: {url}")
    return parsed.geturl()


def _title_from_markdown(content: str) -> str | None:
    for line in content.splitlines():
        match = re.match(r"^#\s+(.+?)\s*$", line.strip())
        if match:
            return match.group(1).strip()
    return None


def _title_from_url(url: str) -> str:
    parsed = urlparse(url)
    stem = Path(parsed.path.rstrip("/")).stem
    title = re.sub(r"[_-]+", " ", stem).strip()
    if title:
        return title.title()
    return parsed.netloc


__all__ = [
    "FileIngestPlan",
    "FileIngestResult",
    "SUPPORTED_FILE_EXTENSIONS",
    "WikiFileIngester",
    "WikiIngestError",
    "UrlIngestPlan",
    "UrlIngestResult",
    "WikiUrlIngester",
]
