"""Tests for deterministic wiki compiler behavior."""

from __future__ import annotations

import json

import pytest
from typer.testing import CliRunner

from ksearch.__main__ import app
from ksearch.storage.layout import StorageResolver
from ksearch.wiki.bootstrap import WikiBootstrapper
from ksearch.wiki.compiler import WikiCompileError, WikiCompiler
from ksearch.wiki.page import WikiFrontmatter, WikiPage
from ksearch.wiki.source_registry import SourceRegistry


runner = CliRunner()


def _resolver(tmp_path):
    resolver = StorageResolver(store_root=tmp_path / "store", env={})
    WikiBootstrapper(resolver).bootstrap()
    return resolver


def _register_source(resolver, content="# Source\n\nThis source explains compiler behavior."):
    return SourceRegistry(resolver).register_source(
        title="Compiler Source",
        source_type="note",
        raw_path="raw/sources/compiler-source.md",
        content=content,
        now="2026-05-26T12:00:00Z",
    )


def test_compile_source_dry_run_modifies_no_files(tmp_path):
    resolver = _resolver(tmp_path)
    record = _register_source(resolver)
    before_index = (resolver.wiki_dir() / "index.md").read_text(encoding="utf-8")
    before_log = (resolver.wiki_dir() / "log.md").read_text(encoding="utf-8")

    result = WikiCompiler(resolver).compile_source(record.source_id, dry_run=True)

    assert result.dry_run is True
    assert result.pages_created == ["Compiler Source"]
    assert list((resolver.wiki_dir() / "sources").glob("*.md")) == []
    assert (resolver.wiki_dir() / "index.md").read_text(encoding="utf-8") == before_index
    assert (resolver.wiki_dir() / "log.md").read_text(encoding="utf-8") == before_log
    assert SourceRegistry(resolver).get_source(record.source_id).ingest_status == "pending"


def test_compile_source_creates_source_page_rebuilds_index_logs_and_marks_compiled(tmp_path):
    resolver = _resolver(tmp_path)
    record = _register_source(resolver)

    result = WikiCompiler(resolver).compile_source(record.source_id)

    assert result.dry_run is False
    assert result.pages_created == ["Compiler Source"]
    compiled = SourceRegistry(resolver).get_source(record.source_id)
    assert compiled.ingest_status == "compiled"
    assert compiled.compiled_pages == [f"source-{record.source_id.removeprefix('sha256:')[:16]}"]

    page_path = resolver.wiki_dir() / "sources" / f"{compiled.compiled_pages[0]}.md"
    text = page_path.read_text(encoding="utf-8")
    assert "title: Compiler Source" in text
    assert f"[source: {record.source_id}]" in text
    assert "raw/sources/compiler-source.md" in text

    index_text = (resolver.wiki_dir() / "index.md").read_text(encoding="utf-8")
    assert "[[Compiler Source]]" in index_text
    log_text = (resolver.wiki_dir() / "log.md").read_text(encoding="utf-8")
    assert f"compile | {record.source_id}" in log_text
    assert "[[Compiler Source]]" in log_text


def test_compile_source_updates_existing_page(tmp_path):
    resolver = _resolver(tmp_path)
    record = _register_source(resolver)
    compiler = WikiCompiler(resolver)

    first = compiler.compile_source(record.source_id)
    second = compiler.compile_source(record.source_id)

    assert first.pages_created == ["Compiler Source"]
    assert second.pages_created == []
    assert second.pages_updated == ["Compiler Source"]


def test_compile_source_preserves_manual_edits_on_existing_page(tmp_path):
    resolver = _resolver(tmp_path)
    record = _register_source(resolver, "# Source\n\nFirst evidence sentence.")
    compiler = WikiCompiler(resolver)
    compiler.compile_source(record.source_id)
    page_id = f"source-{record.source_id.removeprefix('sha256:')[:16]}"
    page_path = resolver.wiki_dir() / "sources" / f"{page_id}.md"
    original = page_path.read_text(encoding="utf-8")
    edited = original.replace(
        "## Related Concepts\n\n",
        "## Related Concepts\n\nManual relationship note.\n\n",
    )
    page_path.write_text(edited, encoding="utf-8")

    compiler.compile_source(record.source_id)

    updated = page_path.read_text(encoding="utf-8")
    assert "Manual relationship note." in updated
    assert updated.count("First evidence sentence. [source: " + record.source_id + "]") >= 1
    related_section = updated.split("## Related Concepts", 1)[1].split("## Contradictions", 1)[0]
    assert "Manual relationship note." in related_section


def test_compile_source_weaves_known_wikilinks(tmp_path):
    resolver = _resolver(tmp_path)
    WikiPage(
        frontmatter=WikiFrontmatter(
            id="entity-qdrant",
            type="entity",
            title="Qdrant",
            aliases=["Qdrant vector database"],
            tags=[],
            status="active",
            last_compiled="2026-05-26T12:00:00Z",
            sources=[],
            confidence_score=0.9,
            contradictions=[],
        ),
        body="# Qdrant\n\n## Summary\n\nVector database.\n",
    ).save(resolver.wiki_dir() / "entities" / "qdrant.md")
    record = _register_source(
        resolver,
        "# Source\n\nThe Qdrant vector database accelerates retrieval.",
    )

    WikiCompiler(resolver).compile_source(record.source_id)

    page_id = f"source-{record.source_id.removeprefix('sha256:')[:16]}"
    text = (resolver.wiki_dir() / "sources" / f"{page_id}.md").read_text(encoding="utf-8")
    assert "[[Qdrant|Qdrant vector database]] accelerates retrieval." in text
    assert "## Summary\n\nThe [[Qdrant|Qdrant vector database]]" in text


def test_failed_compile_marks_registry_failed(tmp_path):
    resolver = _resolver(tmp_path)
    record = _register_source(resolver)
    raw_path = resolver.store_root() / record.raw_path
    raw_path.write_text("mutated raw", encoding="utf-8")

    with pytest.raises(WikiCompileError):
        WikiCompiler(resolver).compile_source(record.source_id)

    failed = SourceRegistry(resolver).get_source(record.source_id)
    assert failed.ingest_status == "failed"
    assert "Raw source changed" in failed.error


def test_wiki_compile_cli_json_dry_run(tmp_path):
    resolver = _resolver(tmp_path)
    record = _register_source(resolver)

    result = runner.invoke(
        app,
        [
            "wiki",
            "compile",
            record.source_id,
            "--root",
            str(resolver.store_root()),
            "--dry-run",
            "--json",
        ],
    )

    assert result.exit_code == 0
    payload = json.loads(result.output)
    assert payload["ok"] is True
    assert payload["result"]["dry_run"] is True
    assert payload["result"]["pages_created"] == ["Compiler Source"]
    assert SourceRegistry(resolver).get_source(record.source_id).ingest_status == "pending"


def test_wiki_ingest_file_default_compiles(tmp_path):
    root = tmp_path / "store"
    source = tmp_path / "default-compile.md"
    source.write_text("# Default Compile\n\nThis should compile synchronously.\n", encoding="utf-8")

    result = runner.invoke(app, ["wiki", "ingest-file", str(source), "--root", str(root), "--json"])

    assert result.exit_code == 0
    payload = json.loads(result.output)
    record = payload["result"]["record"]
    assert record["ingest_status"] == "compiled"
    assert record["compiled_pages"]
    assert (root / "wiki" / "sources" / f"{record['compiled_pages'][0]}.md").exists()


def test_wiki_ingest_file_no_compile_leaves_pending(tmp_path):
    root = tmp_path / "store"
    source = tmp_path / "no-compile.md"
    source.write_text("# No Compile\n\nThis should only register.\n", encoding="utf-8")

    result = runner.invoke(
        app,
        ["wiki", "ingest-file", str(source), "--root", str(root), "--no-compile", "--json"],
    )

    assert result.exit_code == 0
    payload = json.loads(result.output)
    record = payload["result"]["record"]
    assert record["ingest_status"] == "pending"
    assert record["compiled_pages"] == []
