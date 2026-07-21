"""Tests for local file ingestion into wiki raw sources."""

from __future__ import annotations

import hashlib
import json
from types import SimpleNamespace

from typer.testing import CliRunner

from ksearch.__main__ import app
from ksearch.storage.layout import StorageResolver
from ksearch.wiki.ingest import WikiFileIngester
from ksearch.wiki.source_registry import SourceRegistry, sha256_text


runner = CliRunner()


def _hash_file(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _resolver(tmp_path):
    return StorageResolver(store_root=tmp_path / "store", env={})


def test_ingest_markdown_preserves_original_and_registers_raw_snapshot(tmp_path):
    resolver = _resolver(tmp_path)
    source = tmp_path / "architecture-notes.md"
    source.write_text("# Architecture Notes\n\nImmutable evidence.\n", encoding="utf-8")
    before_hash = _hash_file(source)

    result = WikiFileIngester(resolver).ingest_file(source, compile_requested=False)

    assert _hash_file(source) == before_hash
    assert result.record is not None
    assert result.created is True
    assert result.record.source_id == sha256_text("# Architecture Notes\n\nImmutable evidence.\n")
    assert result.record.content_hash == result.record.source_id
    assert result.record.title == "Architecture Notes"
    assert result.record.source_type == "file"
    assert result.record.ingest_status == "pending"
    assert result.record.raw_path.startswith("raw/sources/architecture-notes-")
    assert result.record.raw_path.endswith(".md")
    assert (resolver.store_root() / result.record.raw_path).read_text(encoding="utf-8") == (
        "# Architecture Notes\n\nImmutable evidence.\n"
    )


def test_ingest_file_dry_run_creates_no_store_files(tmp_path):
    resolver = _resolver(tmp_path)
    source = tmp_path / "notes.md"
    source.write_text("# Notes\n\nNo writes.\n", encoding="utf-8")

    result = WikiFileIngester(resolver).ingest_file(source, dry_run=True)

    assert result.record is None
    assert result.created is False
    assert result.plan.dry_run is True
    assert result.plan.raw_path.startswith("raw/sources/notes-")
    assert not resolver.store_root().exists()


def test_ingest_duplicate_content_reuses_existing_registry_record(tmp_path):
    resolver = _resolver(tmp_path)
    first = tmp_path / "first.md"
    second = tmp_path / "second.md"
    first.write_text("same content\n", encoding="utf-8")
    second.write_text("same content\n", encoding="utf-8")

    ingester = WikiFileIngester(resolver)
    first_result = ingester.ingest_file(first, compile_requested=False)
    second_result = ingester.ingest_file(second, compile_requested=False)

    assert first_result.record is not None
    assert second_result.record is not None
    assert second_result.created is False
    assert second_result.record.source_id == first_result.record.source_id
    assert second_result.record.raw_path == first_result.record.raw_path
    assert len(SourceRegistry(resolver).list_sources()) == 1


def test_ingest_text_file_writes_markdown_snapshot(tmp_path):
    resolver = _resolver(tmp_path)
    source = tmp_path / "plain.txt"
    source.write_text("Plain text source.\n", encoding="utf-8")

    result = WikiFileIngester(resolver).ingest_file(source, compile_requested=False)

    assert result.record is not None
    assert result.record.source_type == "file"
    assert (resolver.store_root() / result.record.raw_path).read_text(encoding="utf-8") == "Plain text source.\n"


def test_ingest_html_file_uses_markitdown_conversion(tmp_path, monkeypatch):
    resolver = _resolver(tmp_path)
    source = tmp_path / "article.html"
    source.write_text("<html><body><h1>Article</h1></body></html>", encoding="utf-8")

    class FakeMarkItDown:
        def convert(self, path):
            assert path == str(source.resolve())
            return SimpleNamespace(text_content="# Converted Article\n\nBody text.")

    monkeypatch.setattr("ksearch.wiki.ingest.MarkItDown", FakeMarkItDown)

    result = WikiFileIngester(resolver).ingest_file(source, compile_requested=False)

    assert result.record is not None
    assert result.record.source_type == "html"
    assert (resolver.store_root() / result.record.raw_path).read_text(encoding="utf-8") == (
        "# Converted Article\n\nBody text.\n"
    )


def test_wiki_ingest_file_cli_json_and_log(tmp_path):
    root = tmp_path / "store"
    source = tmp_path / "cli-notes.md"
    source.write_text("# CLI Notes\n\nLogged source.\n", encoding="utf-8")

    result = runner.invoke(app, ["wiki", "ingest-file", str(source), "--root", str(root), "--json"])

    assert result.exit_code == 0
    payload = json.loads(result.output)
    assert payload["ok"] is True
    record = payload["result"]["record"]
    plan = payload["result"]["plan"]
    assert record["title"] == "Cli Notes"
    assert record["raw_path"].startswith("raw/sources/cli-notes-")
    assert record["ingest_status"] == "compiled"
    assert record["compiled_pages"]
    assert plan["compile_requested"] is True
    assert plan["compile_skipped_reason"] is None
    assert (root / "wiki" / "sources" / f"{record['compiled_pages'][0]}.md").exists()

    log_text = (root / "wiki" / "log.md").read_text(encoding="utf-8")
    assert "compile | " in log_text
    assert "ingest_file | " in log_text
    assert record["source_id"] in log_text
    assert "- source: " + record["raw_path"] in log_text


def test_wiki_ingest_file_cli_dry_run_writes_nothing(tmp_path):
    root = tmp_path / "store"
    source = tmp_path / "dry-run.md"
    source.write_text("# Dry Run\n", encoding="utf-8")

    result = runner.invoke(app, ["wiki", "ingest-file", str(source), "--root", str(root), "--dry-run", "--json"])

    assert result.exit_code == 0
    payload = json.loads(result.output)
    assert payload["result"]["record"] is None
    assert payload["result"]["plan"]["dry_run"] is True
    assert not root.exists()
