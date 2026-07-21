"""Tests for wiki trace command and service."""

import json

import pytest
from typer.testing import CliRunner

from ksearch.__main__ import app
from ksearch.storage.layout import StorageResolver
from ksearch.wiki.source_registry import SourceRegistry
from ksearch.wiki.trace import WikiTraceError, WikiTracer
from tests.test_wiki_lint import VALID_BODY, bootstrap_store, write_page


runner = CliRunner()


def make_traced_wiki(tmp_path):
    root = tmp_path / "store"
    resolver = bootstrap_store(root)
    content = "Intro\n\nClaim with source.\n\nMore detail."
    record = SourceRegistry(resolver).register_source(
        title="Trace Source",
        source_type="note",
        raw_path="raw/sources/trace-source.md",
        content=content,
    )
    body = VALID_BODY.replace("Claim with source. [source: sha256:abc123]", f"Claim with source. [source: {record.source_id}]")
    write_page(
        root,
        "wiki/concepts/agent-memory.md",
        page_id="concept-agent-memory",
        title="Agent Memory",
        aliases=["Memory"],
        body=body,
        sources=[record.source_id],
    )
    return root, resolver, record


def claim_line(path):
    for index, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if "[source:" in line:
            return index
    raise AssertionError("source line not found")


def test_wiki_tracer_resolves_source_to_raw_snippet(tmp_path):
    root, resolver, record = make_traced_wiki(tmp_path)
    page_path = root / "wiki" / "concepts" / "agent-memory.md"

    result = WikiTracer(resolver).trace("Agent Memory", line=claim_line(page_path))

    assert result.page == "Agent Memory"
    assert result.source_id == record.source_id
    assert result.raw_path == "raw/sources/trace-source.md"
    assert "Claim with source." in result.snippet


def test_wiki_tracer_accepts_id_alias_and_path(tmp_path):
    root, resolver, record = make_traced_wiki(tmp_path)
    page_path = root / "wiki" / "concepts" / "agent-memory.md"
    line = claim_line(page_path)

    by_id = WikiTracer(resolver).trace("concept-agent-memory", line=line)
    by_alias = WikiTracer(resolver).trace("Memory", line=line)
    by_path = WikiTracer(resolver).trace("wiki/concepts/agent-memory.md", line=line)

    assert by_id.source_id == record.source_id
    assert by_alias.source_id == record.source_id
    assert by_path.source_id == record.source_id


def test_wiki_tracer_errors_when_line_has_no_source(tmp_path):
    _root, resolver, _record = make_traced_wiki(tmp_path)

    with pytest.raises(WikiTraceError, match="No source marker"):
        WikiTracer(resolver).trace("Agent Memory", line=1)


def test_wiki_tracer_errors_when_source_missing_from_registry(tmp_path):
    root = tmp_path / "store"
    resolver = bootstrap_store(root)
    write_page(
        root,
        "wiki/concepts/missing-source.md",
        page_id="concept-missing-source",
        title="Missing Source",
        body=VALID_BODY,
    )
    page_path = root / "wiki" / "concepts" / "missing-source.md"

    with pytest.raises(WikiTraceError, match="Source not found"):
        WikiTracer(resolver).trace("Missing Source", line=claim_line(page_path))


def test_wiki_trace_cli_json_success(tmp_path):
    root, _resolver, record = make_traced_wiki(tmp_path)
    page_path = root / "wiki" / "concepts" / "agent-memory.md"

    result = runner.invoke(
        app,
        ["wiki", "trace", "Agent Memory", "--line", str(claim_line(page_path)), "--root", str(root), "--json"],
    )

    assert result.exit_code == 0
    payload = json.loads(result.output)
    assert payload["ok"] is True
    assert payload["result"]["source_id"] == record.source_id
    assert payload["result"]["raw_path"] == "raw/sources/trace-source.md"


def test_wiki_trace_cli_json_error(tmp_path):
    root, _resolver, _record = make_traced_wiki(tmp_path)

    result = runner.invoke(
        app,
        ["wiki", "trace", "Agent Memory", "--line", "1", "--root", str(root), "--json"],
    )

    assert result.exit_code == 1
    payload = json.loads(result.output)
    assert payload["ok"] is False
    assert "No source marker" in payload["error"]
