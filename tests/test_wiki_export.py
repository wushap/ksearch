"""Tests for wiki export formats."""

import json
import zipfile

from typer.testing import CliRunner

from ksearch.__main__ import app
from ksearch.wiki.export import WikiExportError, WikiExporter
from ksearch.wiki.indexer import WikiIndexer
from tests.test_wiki_lint import VALID_BODY, bootstrap_store, write_page


runner = CliRunner()


def _write_linked_wiki(root):
    resolver = bootstrap_store(root)
    write_page(
        root,
        "wiki/concepts/agent-memory.md",
        page_id="concept-agent-memory",
        title="Agent Memory",
        body=VALID_BODY.replace("Evidence.", "See [[Vector Index]]."),
    )
    write_page(
        root,
        "wiki/concepts/vector-index.md",
        page_id="concept-vector-index",
        title="Vector Index",
        body=VALID_BODY.replace("Evidence.", "See [[Agent Memory]]."),
    )
    WikiIndexer(resolver).rebuild()
    return resolver


def test_export_markdown_bundle_copies_wiki_schema_and_manifest(tmp_path):
    root = tmp_path / "store"
    resolver = _write_linked_wiki(root)
    out = tmp_path / "dist" / "wiki"

    result = WikiExporter(resolver).export(export_format="markdown", out=out)

    assert (out / "wiki" / "concepts" / "agent-memory.md").is_file()
    assert (out / "schema" / "schema.json").is_file()
    manifest = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["content_hash"].startswith("sha256:")
    assert {page["id"] for page in manifest["pages"]} == {"concept-agent-memory", "concept-vector-index"}
    assert "manifest.json" in result.files


def test_export_markdown_can_create_zip_bundle(tmp_path):
    root = tmp_path / "store"
    resolver = _write_linked_wiki(root)
    out = tmp_path / "dist" / "wiki"

    result = WikiExporter(resolver).export(export_format="markdown", out=out, zip_bundle=True)

    assert result.zip_path == str(tmp_path / "dist" / "wiki.zip")
    with zipfile.ZipFile(result.zip_path) as archive:
        assert "manifest.json" in archive.namelist()
        assert "wiki/concepts/agent-memory.md" in archive.namelist()


def test_export_blocks_broken_links_unless_allowed(tmp_path):
    root = tmp_path / "store"
    resolver = bootstrap_store(root)
    write_page(
        root,
        "wiki/concepts/broken.md",
        page_id="concept-broken",
        title="Broken",
        body=VALID_BODY.replace("Evidence.", "See [[Missing Page]]."),
    )

    exporter = WikiExporter(resolver)
    out = tmp_path / "dist" / "broken"
    try:
        exporter.export(export_format="markdown", out=out)
    except WikiExportError as exc:
        assert "lint has errors" in str(exc)
    else:
        raise AssertionError("expected lint-blocked export")

    allowed = exporter.export(export_format="markdown", out=out, allow_broken=True)
    assert allowed.format == "markdown"
    assert (out / "wiki" / "concepts" / "broken.md").is_file()


def test_export_graph_json_and_mermaid(tmp_path):
    root = tmp_path / "store"
    resolver = _write_linked_wiki(root)
    graph_path = tmp_path / "graph.json"
    mermaid_path = tmp_path / "graph.md"

    graph_result = WikiExporter(resolver).export(export_format="graph-json", out=graph_path)
    mermaid_result = WikiExporter(resolver).export(export_format="mermaid", out=mermaid_path)

    graph = json.loads(graph_path.read_text(encoding="utf-8"))
    assert {"id": "concept-agent-memory", "title": "Agent Memory", "type": "concept"} in graph["nodes"]
    assert {"from": "concept-agent-memory", "to": "concept-vector-index", "type": "wikilink"} in graph["edges"]
    assert graph_result.manifest == graph
    mermaid = mermaid_path.read_text(encoding="utf-8")
    assert mermaid.startswith("```mermaid\ngraph TD")
    assert "n_concept_agent_memory --> n_concept_vector_index" in mermaid
    assert mermaid_result.format == "mermaid"


def test_wiki_export_cli_json(tmp_path):
    root = tmp_path / "store"
    _write_linked_wiki(root)
    out = tmp_path / "dist" / "graph.json"

    result = runner.invoke(
        app,
        ["wiki", "export", "--root", str(root), "--format", "graph-json", "--out", str(out), "--json"],
    )

    assert result.exit_code == 0
    payload = json.loads(result.output)
    assert payload["ok"] is True
    assert payload["result"]["format"] == "graph-json"
    assert out.is_file()
