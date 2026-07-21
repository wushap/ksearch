"""Tests for the agent-facing MCP-style tool interface."""

from pathlib import Path

from ksearch.mcp.server import KsearchMCPServer
from ksearch.wiki.indexer import WikiIndexer
from tests.test_wiki_lint import VALID_BODY, bootstrap_store, write_page


REQUIRED_TOOLS = {
    "wiki_bootstrap",
    "wiki_ingest_url",
    "wiki_ingest_file",
    "wiki_compile",
    "wiki_query",
    "wiki_search",
    "wiki_lint",
    "wiki_trace",
    "wiki_export",
    "test_evals",
}


def test_mcp_lists_required_tools_with_schemas():
    server = KsearchMCPServer(config={})
    tools = server.list_tools()
    names = {tool["name"] for tool in tools}

    assert REQUIRED_TOOLS <= names
    for tool in tools:
        assert tool["input_schema"]["type"] == "object"
        assert "properties" in tool["input_schema"]


def test_mcp_unknown_tool_returns_structured_error():
    payload = KsearchMCPServer(config={}).call_tool("missing_tool", {})

    assert payload == {
        "ok": False,
        "result": {},
        "warnings": [],
        "errors": ["Unknown tool: missing_tool"],
    }


def test_mcp_bootstrap_dry_run_does_not_create_files(tmp_path):
    root = tmp_path / "store"
    payload = KsearchMCPServer(config={}).call_tool(
        "wiki_bootstrap",
        {"root": str(root), "dry_run": True},
    )

    assert payload["ok"] is True
    assert payload["result"]["dry_run"] is True
    assert not root.exists()


def test_mcp_wiki_search_and_query_delegate_to_wiki_services(tmp_path):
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
    server = KsearchMCPServer(config={})

    search = server.call_tool("wiki_search", {"root": str(root), "query": "agnt memry longterm"})
    query = server.call_tool("wiki_query", {"root": str(root), "query": "agent memory"})

    assert search["ok"] is True
    assert search["result"]["results"][0]["page_id"] == "concept-agent-memory"
    assert query["ok"] is True
    assert query["result"]["tool_calls"]["searxng"] == 0


def test_mcp_lint_returns_structured_errors(tmp_path):
    root = tmp_path / "store"
    bootstrap_store(root)
    write_page(
        root,
        "wiki/concepts/broken.md",
        page_id="concept-broken",
        title="Broken",
        body=VALID_BODY.replace("Evidence.", "See [[Missing Page]]."),
    )

    payload = KsearchMCPServer(config={}).call_tool("wiki_lint", {"root": str(root)})

    assert payload["ok"] is False
    assert payload["errors"]
    assert "Broken link" in payload["errors"][0]


def test_mcp_export_and_evals_return_structured_results(tmp_path):
    root = tmp_path / "store"
    resolver = bootstrap_store(root)
    write_page(
        root,
        "wiki/concepts/agent-memory.md",
        page_id="concept-agent-memory",
        title="Agent Memory",
        body=VALID_BODY,
    )
    WikiIndexer(resolver).rebuild()
    out = tmp_path / "graph.json"
    server = KsearchMCPServer(config={})

    export_payload = server.call_tool(
        "wiki_export",
        {"root": str(root), "format": "graph-json", "out": str(out)},
    )
    eval_payload = server.call_tool("test_evals", {})

    assert export_payload["ok"] is True
    assert Path(export_payload["result"]["out"]).is_file()
    assert eval_payload["ok"] is True
    assert eval_payload["result"]["summary"]["cases"] == 4


def test_mcp_missing_required_argument_is_structured():
    payload = KsearchMCPServer(config={}).call_tool("wiki_search", {})

    assert payload["ok"] is False
    assert payload["errors"] == ["Missing required argument: query"]
