"""Tests for wiki shadow index sync guard."""

from __future__ import annotations

import json

from typer.testing import CliRunner

from ksearch.__main__ import app
from ksearch.storage.layout import StorageResolver
from ksearch.wiki.bootstrap import WikiBootstrapper
from ksearch.wiki.lint import WikiLinter
from ksearch.wiki.shadow_index import WikiShadowIndex


runner = CliRunner()


def _bootstrap(root):
    resolver = StorageResolver(store_root=root, env={})
    WikiBootstrapper(resolver).bootstrap()
    return resolver


def _write_page(root, title="Agent Memory", page_id="concept-agent-memory"):
    path = root / "wiki" / "concepts" / "agent-memory.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        f"""---
id: {page_id}
type: concept
title: {title}
aliases: []
tags: []
status: active
last_compiled: 2026-05-26T12:00:00Z
sources: []
confidence_score: 0.8
contradictions: []
---
# {title}

## Summary

Summary.

## Key Claims

- Claim. [source: sha256:abc123]

## Evidence

Evidence.

## Related Concepts

## Contradictions

## Open Questions

## Source Notes
""",
        encoding="utf-8",
    )
    return path


def test_reindex_creates_healthy_shadow_manifest(tmp_path):
    root = tmp_path / "store"
    resolver = _bootstrap(root)
    _write_page(root)

    path = WikiShadowIndex(resolver).reindex()
    status = WikiShadowIndex(resolver).status()

    assert path == root / "indexes" / "wiki_shadow.json"
    assert status.ok is True
    assert status.wiki_pages == 1
    assert status.indexed_pages == 1
    manifest = json.loads(path.read_text(encoding="utf-8"))
    payload = manifest["payloads"][0]
    assert payload["layer"] == "wiki"
    assert payload["wiki_page_id"] == "concept-agent-memory"
    assert payload["path"] == "wiki/concepts/agent-memory.md"
    assert payload["content_hash"].startswith("sha256:")
    assert payload["last_indexed"].endswith("Z")


def test_manual_page_edit_triggers_content_hash_drift_warning(tmp_path):
    root = tmp_path / "store"
    resolver = _bootstrap(root)
    page = _write_page(root)
    WikiShadowIndex(resolver).reindex()
    page.write_text(page.read_text(encoding="utf-8") + "\nManual edit.\n", encoding="utf-8")

    status = WikiShadowIndex(resolver).status()
    report = WikiLinter(resolver).lint()

    assert status.ok is False
    assert any(issue.code == "content_hash_mismatch" for issue in status.issues)
    assert any(issue.code == "content_hash_mismatch" for issue in report.warnings)


def test_reindex_restores_healthy_state_after_edit(tmp_path):
    root = tmp_path / "store"
    resolver = _bootstrap(root)
    page = _write_page(root)
    shadow = WikiShadowIndex(resolver)
    shadow.reindex()
    page.write_text(page.read_text(encoding="utf-8") + "\nManual edit.\n", encoding="utf-8")

    assert shadow.status().ok is False
    shadow.reindex()

    assert shadow.status().ok is True


def test_shadow_status_detects_deleted_page_path_mismatch_and_wrong_layer(tmp_path):
    root = tmp_path / "store"
    resolver = _bootstrap(root)
    _write_page(root)
    path = WikiShadowIndex(resolver).reindex()
    manifest = json.loads(path.read_text(encoding="utf-8"))
    payload = manifest["payloads"][0]
    payload["layer"] = "kbase"
    payload["path"] = "wiki/concepts/wrong.md"
    manifest["payloads"].append(
        {
            "layer": "wiki",
            "wiki_page_id": "concept-deleted",
            "path": "wiki/concepts/deleted.md",
            "content_hash": "sha256:deleted",
            "last_indexed": "2026-05-26T12:00:00Z",
        }
    )
    path.write_text(json.dumps(manifest), encoding="utf-8")

    status = WikiShadowIndex(resolver).status()
    codes = {issue.code for issue in status.issues}

    assert "wrong_collection_layer" in codes
    assert "payload_path_mismatch" in codes
    assert "vector_exists_for_deleted_wiki_page" in codes


def test_wiki_reindex_and_index_status_cli_json(tmp_path):
    root = tmp_path / "store"
    _bootstrap(root)
    _write_page(root)

    reindex = runner.invoke(app, ["wiki", "reindex", "--root", str(root), "--json"])
    status = runner.invoke(app, ["wiki", "index-status", "--root", str(root), "--json"])

    assert reindex.exit_code == 0
    reindex_payload = json.loads(reindex.output)
    assert reindex_payload["status"]["ok"] is True
    assert status.exit_code == 0
    status_payload = json.loads(status.output)
    assert status_payload["ok"] is True


def test_wiki_index_status_cli_exits_one_on_drift(tmp_path):
    root = tmp_path / "store"
    resolver = _bootstrap(root)
    page = _write_page(root)
    WikiShadowIndex(resolver).reindex()
    page.write_text(page.read_text(encoding="utf-8") + "\nManual edit.\n", encoding="utf-8")

    result = runner.invoke(app, ["wiki", "index-status", "--root", str(root), "--json"])

    assert result.exit_code == 1
    payload = json.loads(result.output)
    assert payload["ok"] is False
    assert payload["issues"][0]["code"] == "content_hash_mismatch"
