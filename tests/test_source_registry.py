"""Tests for the wiki source registry."""

import json

import pytest
from typer.testing import CliRunner

from ksearch.__main__ import app
from ksearch.storage.layout import StorageResolver
from ksearch.wiki.source_registry import ImmutableRawSourceError, SourceRegistry, sha256_text


runner = CliRunner()


def make_registry(tmp_path):
    resolver = StorageResolver(store_root=tmp_path / "store", env={})
    return SourceRegistry(resolver), resolver


def test_register_source_writes_raw_and_registry_record(tmp_path):
    registry, resolver = make_registry(tmp_path)

    record = registry.register_source(
        title="Architecture Notes",
        source_type="note",
        origin_url="https://example.com/notes",
        raw_path="raw/sources/notes.md",
        content="# Notes\n\nImmutable evidence.",
        metadata={"author": "test"},
        now="2026-05-26T12:00:00Z",
    )

    assert record.source_id == sha256_text("# Notes\n\nImmutable evidence.")
    assert record.content_hash == record.source_id
    assert record.origin_url == "https://example.com/notes"
    assert record.raw_path == "raw/sources/notes.md"
    assert record.ingest_status == "pending"
    assert record.metadata == {"author": "test"}
    assert (resolver.store_root() / "raw" / "sources" / "notes.md").read_text(encoding="utf-8") == "# Notes\n\nImmutable evidence."
    assert registry.get_source(record.source_id) == record


def test_register_duplicate_content_returns_same_source_without_duplicate_row(tmp_path):
    registry, _resolver = make_registry(tmp_path)

    first = registry.register_source(
        title="First",
        source_type="file",
        raw_path="raw/sources/first.md",
        content="same content",
        now="2026-05-26T12:00:00Z",
    )
    second = registry.register_source(
        title="Second",
        source_type="file",
        raw_path="raw/sources/second.md",
        content="same content",
        metadata={"seen": "again"},
        now="2026-05-26T12:05:00Z",
    )

    assert second.source_id == first.source_id
    assert second.raw_path == first.raw_path
    assert second.title == first.title
    assert second.last_seen_at == "2026-05-26T12:05:00Z"
    assert second.metadata == {"seen": "again"}
    assert len(registry.list_sources()) == 1


def test_detect_duplicate_and_changed_source(tmp_path):
    registry, _resolver = make_registry(tmp_path)
    original = registry.register_source(
        title="Article",
        source_type="web",
        origin_url="https://example.com/article",
        raw_path="raw/snapshots/article-v1.md",
        content="version one",
    )

    assert registry.detect_duplicate("version one") == original
    changed = registry.detect_changed_source(
        origin_url="https://example.com/article",
        content="version two",
    )

    assert changed == original
    assert registry.detect_changed_source(origin_url="https://example.com/other", content="version two") is None


def test_mark_compiled_and_failed_update_status(tmp_path):
    registry, _resolver = make_registry(tmp_path)
    record = registry.register_source(
        title="Compile Me",
        source_type="note",
        raw_path="raw/sources/compile.md",
        content="compile content",
    )

    compiled = registry.mark_compiled(record.source_id, ["concept-compile-me"])
    failed = registry.mark_failed(record.source_id, "compiler unavailable")

    assert compiled.ingest_status == "compiled"
    assert compiled.compiled_pages == ["concept-compile-me"]
    assert failed.ingest_status == "failed"
    assert failed.compiled_pages == ["concept-compile-me"]
    assert failed.error == "compiler unavailable"


def test_origin_url_rejects_markdown_link(tmp_path):
    registry, _resolver = make_registry(tmp_path)

    with pytest.raises(ValueError, match="plain URL"):
        registry.register_source(
            title="Bad URL",
            source_type="web",
            origin_url="[example](https://example.com)",
            raw_path="raw/snapshots/bad.md",
            content="bad",
        )


def test_refuses_to_overwrite_existing_raw_path_with_different_content(tmp_path):
    registry, resolver = make_registry(tmp_path)
    raw_path = resolver.store_root() / "raw" / "sources" / "same-path.md"
    raw_path.parent.mkdir(parents=True)
    raw_path.write_text("existing content", encoding="utf-8")

    with pytest.raises(ImmutableRawSourceError, match="Refusing to overwrite"):
        registry.register_source(
            title="Different",
            source_type="file",
            raw_path="raw/sources/same-path.md",
            content="different content",
        )


def test_assert_raw_unchanged_detects_manual_raw_mutation(tmp_path):
    registry, resolver = make_registry(tmp_path)
    record = registry.register_source(
        title="Immutable",
        source_type="file",
        raw_path="raw/sources/immutable.md",
        content="original",
    )
    (resolver.store_root() / record.raw_path).write_text("mutated", encoding="utf-8")

    with pytest.raises(ImmutableRawSourceError, match="Raw source changed"):
        registry.assert_raw_unchanged(record.source_id)


def test_export_jsonl_writes_portable_records(tmp_path):
    registry, resolver = make_registry(tmp_path)
    record = registry.register_source(
        title="Portable",
        source_type="html",
        origin_url="https://example.com/html",
        raw_path="raw/snapshots/page.md",
        content="<h1>Portable</h1>",
    )

    output = registry.export_jsonl()

    assert output == resolver.source_registry_jsonl()
    lines = output.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 1
    payload = json.loads(lines[0])
    assert payload["source_id"] == record.source_id
    assert payload["origin_url"] == "https://example.com/html"


def test_register_source_accepts_absolute_raw_path_under_store_root(tmp_path):
    registry, resolver = make_registry(tmp_path)
    absolute_raw_path = resolver.store_root() / "raw" / "sources" / "absolute.md"

    record = registry.register_source(
        title="Absolute",
        source_type="file",
        raw_path=absolute_raw_path,
        content="absolute content",
    )

    assert record.raw_path == "raw/sources/absolute.md"


def test_wiki_sources_list_cli_json_output(tmp_path):
    root = tmp_path / "store"
    registry = SourceRegistry(StorageResolver(store_root=root, env={}))
    record = registry.register_source(
        title="CLI Source",
        source_type="note",
        raw_path="raw/sources/cli.md",
        content="cli source",
    )

    result = runner.invoke(app, ["wiki", "sources", "list", "--root", str(root), "--json"])

    assert result.exit_code == 0
    payload = json.loads(result.output)
    assert payload[0]["source_id"] == record.source_id
    assert payload[0]["title"] == "CLI Source"


def test_wiki_sources_export_jsonl_cli(tmp_path):
    root = tmp_path / "store"
    out = tmp_path / "registry.jsonl"
    registry = SourceRegistry(StorageResolver(store_root=root, env={}))
    registry.register_source(
        title="Export CLI",
        source_type="note",
        raw_path="raw/sources/export-cli.md",
        content="export cli",
    )

    result = runner.invoke(
        app,
        ["wiki", "sources", "export-jsonl", "--root", str(root), "--out", str(out), "--json"],
    )

    assert result.exit_code == 0
    payload = json.loads(result.output)
    assert payload["out"] == str(out)
    assert out.exists()
