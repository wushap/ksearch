"""Tests for local wiki retrieval and CLI search."""

import json

from typer.testing import CliRunner

from ksearch.__main__ import app
from ksearch.wiki.search import WikiSearchEngine
from tests.test_wiki_lint import VALID_BODY, bootstrap_store, write_page


runner = CliRunner()


def test_wiki_search_alias_and_typo_query_returns_expected_page_top_5(tmp_path):
    root = tmp_path / "store"
    resolver = bootstrap_store(root)
    write_page(
        root,
        "wiki/concepts/agent-memory.md",
        page_id="concept-agent-memory",
        title="Agent Memory",
        aliases=["Longterm Memory"],
        body=VALID_BODY.replace("Summary.", "Agent memory supports longterm retrieval."),
    )

    results = WikiSearchEngine(resolver).search("agnt memry longterm", mode="hybrid", top_k=5)

    assert results[0].page_id == "concept-agent-memory"
    assert results[0].matched_alias == "Longterm Memory"
    assert results[0].score > 0


def test_wiki_search_hybrid_includes_link_graph_score(tmp_path):
    root = tmp_path / "store"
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
        body=VALID_BODY.replace("Summary.", "Vector index accelerates retrieval."),
    )

    results = WikiSearchEngine(resolver).search("agent memory", mode="hybrid", top_k=5, max_hops=1)

    vector = next(result for result in results if result.page_id == "concept-vector-index")
    assert vector.hops == 1
    assert vector.link_graph_score > 0
    assert "linked within 1 hop" in vector.explanation


def test_wiki_search_cli_json(tmp_path):
    root = tmp_path / "store"
    bootstrap_store(root)
    write_page(
        root,
        "wiki/concepts/agent-memory.md",
        page_id="concept-agent-memory",
        title="Agent Memory",
        aliases=["Longterm Memory"],
        body=VALID_BODY.replace("Summary.", "Agent memory supports longterm retrieval."),
    )

    result = runner.invoke(app, ["wiki", "search", "agnt memry longterm", "--root", str(root), "--mode", "hybrid", "--json"])

    assert result.exit_code == 0
    payload = json.loads(result.output)
    assert payload["mode"] == "hybrid"
    assert payload["results"][0]["page_id"] == "concept-agent-memory"
    assert "bm25_score" in payload["results"][0]


def test_wiki_query_cli_is_local_only(tmp_path):
    root = tmp_path / "store"
    bootstrap_store(root)
    write_page(
        root,
        "wiki/concepts/agent-memory.md",
        page_id="concept-agent-memory",
        title="Agent Memory",
        body=VALID_BODY,
    )

    result = runner.invoke(app, ["wiki", "query", "agent memory", "--root", str(root), "--json"])

    assert result.exit_code == 0
    payload = json.loads(result.output)
    assert payload["tool_calls"]["searxng"] == 0
    assert payload["stopped_reason"] == "local_wiki_query"
    assert payload["results"][0]["page_id"] == "concept-agent-memory"
