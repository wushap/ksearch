"""Export Markdown wiki bundles and graph visualizations."""

from __future__ import annotations

import hashlib
import json
import shutil
import zipfile
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ksearch.storage.layout import StorageResolver
from ksearch.wiki.graph import WikiGraph
from ksearch.wiki.lint import WikiLinter
from ksearch.wiki.source_registry import SourceRegistry


class WikiExportError(RuntimeError):
    """Raised when a wiki export cannot be completed."""


@dataclass(frozen=True)
class WikiExportResult:
    format: str
    out: str
    files: list[str]
    manifest: dict[str, Any] | None = None
    zip_path: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "format": self.format,
            "out": self.out,
            "files": self.files,
            "manifest": self.manifest,
            "zip_path": self.zip_path,
        }


class WikiExporter:
    """Export wiki source-of-truth Markdown and derived graph formats."""

    def __init__(self, resolver: StorageResolver):
        self.resolver = resolver

    def export(
        self,
        *,
        export_format: str,
        out: str | Path,
        zip_bundle: bool = False,
        allow_broken: bool = False,
        lint_first: bool = True,
    ) -> WikiExportResult:
        if lint_first and not allow_broken:
            report = WikiLinter(self.resolver).lint()
            if report.error_count > 0:
                raise WikiExportError("Wiki lint has errors; use --allow-broken to export anyway")
        if export_format == "markdown":
            return self.export_markdown(out=out, zip_bundle=zip_bundle)
        if export_format == "graph-json":
            return self.export_graph_json(out=out)
        if export_format == "mermaid":
            return self.export_mermaid(out=out)
        raise WikiExportError(f"Unsupported export format: {export_format}")

    def export_markdown(self, *, out: str | Path, zip_bundle: bool = False) -> WikiExportResult:
        out_path = Path(out)
        if out_path.exists() and out_path.is_file():
            raise WikiExportError(f"Markdown export output must be a directory: {out_path}")
        out_path.mkdir(parents=True, exist_ok=True)

        files: list[str] = []
        for source_dir_name in ("wiki", "schema"):
            source_dir = self.resolver.store_root() / source_dir_name
            target_dir = out_path / source_dir_name
            if not source_dir.exists():
                continue
            for path in sorted(source_dir.rglob("*")):
                if path.is_dir():
                    continue
                relative = path.relative_to(source_dir)
                target = target_dir / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(path, target)
                files.append(f"{source_dir_name}/{relative.as_posix()}")

        manifest = self._manifest(files)
        manifest_path = out_path / "manifest.json"
        manifest_path.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        files.append("manifest.json")

        zip_path = None
        if zip_bundle:
            zip_path = str(self._write_zip(out_path))
        return WikiExportResult("markdown", str(out_path), sorted(files), manifest=manifest, zip_path=zip_path)

    def export_graph_json(self, *, out: str | Path) -> WikiExportResult:
        out_path = Path(out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        graph = self.graph_json()
        out_path.write_text(json.dumps(graph, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        return WikiExportResult("graph-json", str(out_path), [str(out_path)], manifest=graph)

    def export_mermaid(self, *, out: str | Path) -> WikiExportResult:
        out_path = Path(out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        mermaid = self.mermaid()
        out_path.write_text(mermaid, encoding="utf-8")
        return WikiExportResult("mermaid", str(out_path), [str(out_path)])

    def graph_json(self) -> dict[str, Any]:
        graph = WikiGraph(self.resolver)
        nodes = [
            {
                "id": page.page_id,
                "title": page.title,
                "type": page.page_type,
            }
            for page in sorted(graph.pages.values(), key=lambda item: item.page_id)
        ]
        edges = []
        for source_id, targets in sorted(graph.adjacency.items()):
            for target_id in sorted(targets):
                edges.append({"from": source_id, "to": target_id, "type": "wikilink"})
        return {"nodes": nodes, "edges": edges}

    def mermaid(self) -> str:
        graph = self.graph_json()
        lines = ["```mermaid", "graph TD"]
        for node in graph["nodes"]:
            lines.append(f"  {mermaid_id(node['id'])}[\"{escape_mermaid_label(node['title'])}\"]")
        for edge in graph["edges"]:
            lines.append(f"  {mermaid_id(edge['from'])} --> {mermaid_id(edge['to'])}")
        if not graph["nodes"]:
            lines.append('  empty["Empty wiki"]')
        lines.append("```")
        return "\n".join(lines) + "\n"

    def _manifest(self, files: list[str]) -> dict[str, Any]:
        pages = []
        for page in WikiGraph(self.resolver).pages.values():
            pages.append(page.to_dict())
        sources = []
        if self.resolver.source_registry_db().exists():
            sources = [record.to_dict() for record in SourceRegistry(self.resolver).list_sources()]
        payload = {
            "generated_at": utc_now(),
            "pages": sorted(pages, key=lambda item: item["id"]),
            "sources": sources,
            "files": sorted(files),
        }
        payload["content_hash"] = sha256_json(payload)
        return payload

    def _write_zip(self, directory: Path) -> Path:
        zip_path = directory.with_suffix(".zip")
        with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            for path in sorted(directory.rglob("*")):
                if path.is_file():
                    archive.write(path, path.relative_to(directory).as_posix())
        return zip_path


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def sha256_json(payload: dict[str, Any]) -> str:
    encoded = json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")
    return "sha256:" + hashlib.sha256(encoded).hexdigest()


def mermaid_id(value: str) -> str:
    safe = "".join(char if char.isalnum() else "_" for char in value)
    return f"n_{safe}"


def escape_mermaid_label(value: str) -> str:
    return value.replace('"', '\\"')


__all__ = ["WikiExportError", "WikiExportResult", "WikiExporter"]
