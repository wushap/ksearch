"""Tests for wiki index rebuild and check."""

import json

from typer.testing import CliRunner

from ksearch.__main__ import app
from ksearch.storage.layout import StorageResolver
from ksearch.wiki.bootstrap import WikiBootstrapper
from ksearch.wiki.indexer import WikiIndexer
from tests.test_wiki_lint import VALID_BODY, bootstrap_store, write_page


runner = CliRunner()


def test_wiki_indexer_builds_grouped_index(tmp_path):
    root = tmp_path / "store"
    resolver = bootstrap_store(root)
    write_page(
        root,
        "wiki/concepts/agent-memory.md",
        page_id="concept-agent-memory",
        title="Agent Memory",
        body=VALID_BODY.replace("Summary.", "Long-term memory design for AI agents."),
    )
    write_page(
        root,
        "wiki/entities/qdrant.md",
        page_id="entity-qdrant",
        title="Qdrant",
        body=VALID_BODY.replace("Summary.", "Vector database used as derived index."),
    )
    qdrant_path = root / "wiki" / "entities" / "qdrant.md"
    qdrant_path.write_text(qdrant_path.read_text(encoding="utf-8").replace("type: concept", "type: entity"))

    index = WikiIndexer(resolver).build_index()

    assert "## Concepts" in index
    assert "- [[Agent Memory]] — Long-term memory design for AI agents. `confidence: 0.80`" in index
    assert "## Entities" in index
    assert "- [[Qdrant]] — Vector database used as derived index. `confidence: 0.80`" in index


def test_wiki_indexer_rebuild_and_check(tmp_path):
    root = tmp_path / "store"
    resolver = bootstrap_store(root)
    write_page(
        root,
        "wiki/concepts/agent-memory.md",
        page_id="concept-agent-memory",
        title="Agent Memory",
        body=VALID_BODY,
    )

    index_path = WikiIndexer(resolver).rebuild()
    result = WikiIndexer(resolver).check()

    assert index_path == root / "wiki" / "index.md"
    assert result.ok is True
    assert result.drift is False


def test_wiki_indexer_check_reports_missing_and_extra_links(tmp_path):
    root = tmp_path / "store"
    resolver = bootstrap_store(root)
    write_page(
        root,
        "wiki/concepts/agent-memory.md",
        page_id="concept-agent-memory",
        title="Agent Memory",
        body=VALID_BODY,
    )
    (root / "wiki" / "index.md").write_text(
        "# Wiki Index\n\n## Concepts\n\n- [[Deleted Page]]\n",
        encoding="utf-8",
    )

    result = WikiIndexer(resolver).check()

    assert result.ok is False
    assert result.missing_pages == ["Agent Memory"]
    assert result.extra_links == ["Deleted Page"]


def test_wiki_index_rebuild_cli_json(tmp_path):
    root = tmp_path / "store"
    bootstrap_store(root)
    write_page(
        root,
        "wiki/concepts/agent-memory.md",
        page_id="concept-agent-memory",
        title="Agent Memory",
        body=VALID_BODY,
    )

    result = runner.invoke(app, ["wiki", "index", "rebuild", "--root", str(root), "--json"])

    assert result.exit_code == 0
    payload = json.loads(result.output)
    assert payload["rebuilt"] is True
    assert (root / "wiki" / "index.md").read_text(encoding="utf-8").startswith("# Wiki Index")


def test_wiki_index_check_cli_exits_one_on_drift(tmp_path):
    root = tmp_path / "store"
    bootstrap_store(root)
    write_page(
        root,
        "wiki/concepts/agent-memory.md",
        page_id="concept-agent-memory",
        title="Agent Memory",
        body=VALID_BODY,
    )

    result = runner.invoke(app, ["wiki", "index", "check", "--root", str(root), "--json"])

    assert result.exit_code == 1
    payload = json.loads(result.output)
    assert payload["ok"] is False
    assert "Agent Memory" in payload["missing_pages"]


def test_wiki_index_rebuild_removes_deleted_pages(tmp_path):
    root = tmp_path / "store"
    resolver = bootstrap_store(root)
    write_page(
        root,
        "wiki/concepts/agent-memory.md",
        page_id="concept-agent-memory",
        title="Agent Memory",
        body=VALID_BODY,
    )
    write_page(
        root,
        "wiki/concepts/deleted.md",
        page_id="concept-deleted",
        title="Deleted Page",
        body=VALID_BODY,
    )
    indexer = WikiIndexer(resolver)
    indexer.rebuild()
    (root / "wiki" / "concepts" / "deleted.md").unlink()

    indexer.rebuild()

    index_text = (root / "wiki" / "index.md").read_text(encoding="utf-8")
    assert "[[Agent Memory]]" in index_text
    assert "[[Deleted Page]]" not in index_text


def test_wiki_index_check_empty_bootstrap_store_is_ok(tmp_path):
    root = tmp_path / "store"
    resolver = StorageResolver(store_root=root, env={})
    WikiBootstrapper(resolver).bootstrap()

    result = WikiIndexer(resolver).check()

    assert result.ok is True
