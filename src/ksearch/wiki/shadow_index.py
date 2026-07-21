"""Shadow index manifest for derived wiki vector payloads."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ksearch.storage.layout import StorageResolver
from ksearch.wiki.page import WikiFrontmatterError, WikiPage, WikiPageValidationError
from ksearch.wiki.source_registry import utc_now


WIKI_SHADOW_INDEX_VERSION = 1


@dataclass(frozen=True)
class ShadowIndexPayload:
    layer: str
    wiki_page_id: str
    path: str
    content_hash: str
    last_indexed: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "layer": self.layer,
            "wiki_page_id": self.wiki_page_id,
            "path": self.path,
            "content_hash": self.content_hash,
            "last_indexed": self.last_indexed,
        }


@dataclass(frozen=True)
class ShadowIndexIssue:
    code: str
    message: str
    path: str | None = None
    wiki_page_id: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "message": self.message,
            "path": self.path,
            "wiki_page_id": self.wiki_page_id,
        }


@dataclass(frozen=True)
class ShadowIndexStatus:
    ok: bool
    indexed_pages: int
    wiki_pages: int
    issues: list[ShadowIndexIssue] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "indexed_pages": self.indexed_pages,
            "wiki_pages": self.wiki_pages,
            "issues": [issue.to_dict() for issue in self.issues],
        }


class WikiShadowIndex:
    """Maintain and validate derived wiki index payload metadata."""

    def __init__(self, resolver: StorageResolver):
        self.resolver = resolver

    def reindex(self) -> Path:
        payloads = [payload.to_dict() for _path, _page, payload in self._current_payloads()]
        manifest = {
            "version": WIKI_SHADOW_INDEX_VERSION,
            "collection": "wiki",
            "payloads": payloads,
        }
        path = self.path()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        return path

    def status(self) -> ShadowIndexStatus:
        current = {
            page.frontmatter.id: (path, page, payload)
            for path, page, payload in self._current_payloads()
        }
        payloads = self._load_payloads()
        issues: list[ShadowIndexIssue] = []

        indexed_by_id: dict[str, dict[str, Any]] = {}
        for payload in payloads:
            if not isinstance(payload, dict):
                continue
            page_id = str(payload.get("wiki_page_id", ""))
            indexed_by_id[page_id] = payload
            if payload.get("layer") != "wiki":
                issues.append(
                    ShadowIndexIssue(
                        "wrong_collection_layer",
                        f"Wrong collection layer for {page_id}: {payload.get('layer')}",
                        payload.get("path"),
                        page_id,
                    )
                )

        for page_id, (_path, _page, expected) in current.items():
            indexed_payload = indexed_by_id.get(page_id)
            if indexed_payload is None:
                issues.append(
                    ShadowIndexIssue(
                        "wiki_file_missing_from_vector_index",
                        f"Wiki page missing from shadow index: {expected.path}",
                        expected.path,
                        page_id,
                    )
                )
                continue
            if indexed_payload.get("path") != expected.path:
                issues.append(
                    ShadowIndexIssue(
                        "payload_path_mismatch",
                        f"Payload path mismatch for {page_id}",
                        expected.path,
                        page_id,
                    )
                )
            if indexed_payload.get("content_hash") != expected.content_hash:
                issues.append(
                    ShadowIndexIssue(
                        "content_hash_mismatch",
                        f"Content hash mismatch for {expected.path}",
                        expected.path,
                        page_id,
                    )
                )

        current_ids = set(current)
        for page_id, payload in indexed_by_id.items():
            if page_id and page_id not in current_ids:
                issues.append(
                    ShadowIndexIssue(
                        "vector_exists_for_deleted_wiki_page",
                        f"Shadow index has deleted wiki page: {page_id}",
                        payload.get("path"),
                        page_id,
                    )
                )

        return ShadowIndexStatus(
            ok=not issues,
            indexed_pages=len(indexed_by_id),
            wiki_pages=len(current),
            issues=issues,
        )

    def path(self) -> Path:
        return self.resolver.wiki_shadow_index_path()

    def _load_payloads(self) -> list[dict[str, Any]]:
        path = self.path()
        if not path.exists():
            return []
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return [
                {
                    "wiki_page_id": "",
                    "path": path.relative_to(self.resolver.store_root()).as_posix(),
                    "layer": "invalid",
                    "content_hash": "",
                }
            ]
        payloads = data.get("payloads", [])
        return payloads if isinstance(payloads, list) else []

    def _current_payloads(self) -> list[tuple[Path, WikiPage, ShadowIndexPayload]]:
        pages: list[tuple[Path, WikiPage, ShadowIndexPayload]] = []
        for path in self._page_paths():
            try:
                page = WikiPage.load(path)
            except (WikiFrontmatterError, WikiPageValidationError):
                continue
            relative = path.relative_to(self.resolver.store_root()).as_posix()
            pages.append(
                (
                    path,
                    page,
                    ShadowIndexPayload(
                        layer="wiki",
                        wiki_page_id=page.frontmatter.id,
                        path=relative,
                        content_hash=sha256_text(path.read_text(encoding="utf-8")),
                        last_indexed=utc_now(),
                    ),
                )
            )
        return pages

    def _page_paths(self) -> list[Path]:
        wiki_dir = self.resolver.wiki_dir()
        if not wiki_dir.exists():
            return []
        return sorted(
            path
            for path in wiki_dir.rglob("*.md")
            if path.name not in {"index.md", "log.md"}
        )


def sha256_text(text: str) -> str:
    return "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest()


__all__ = [
    "ShadowIndexIssue",
    "ShadowIndexPayload",
    "ShadowIndexStatus",
    "WikiShadowIndex",
]
