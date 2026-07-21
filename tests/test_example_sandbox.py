"""Regression tests for the checked-in LLM wiki sandbox."""

import json
from pathlib import Path

from typer.testing import CliRunner

from ksearch.__main__ import app
from ksearch.storage.layout import StorageResolver
from ksearch.wiki.export import WikiExporter
from ksearch.wiki.indexer import WikiIndexer
from ksearch.wiki.lint import WikiLinter


runner = CliRunner()
SANDBOX_ROOT = Path("examples/llm-wiki")


def test_llm_wiki_sandbox_contains_required_offline_assets():
    required_paths = [
        "README.md",
        "raw/snapshots/example-api-v2-deprecation.md",
        "wiki/concepts/agent-memory.md",
        "wiki/entities/example-api.md",
        "wiki/index.md",
        "wiki/log.md",
        "schema/schema.json",
        "schema/AGENTS.md",
        "schema/CLAUDE.md",
        "evals/eval_golden_set.json",
        "lint-report.json",
    ]

    for relative_path in required_paths:
        assert (SANDBOX_ROOT / relative_path).is_file(), relative_path


def test_llm_wiki_sandbox_lints_with_only_intentional_contradiction_warning():
    resolver = StorageResolver(store_root=SANDBOX_ROOT, env={})

    report = WikiLinter(resolver).lint()

    assert report.error_count == 0
    assert report.pages == 2
    assert report.contradictions == 1
    assert [issue.code for issue in report.warnings] == ["unresolved_contradiction"]
    expected_report = json.loads((SANDBOX_ROOT / "lint-report.json").read_text(encoding="utf-8"))
    assert report.to_dict() == expected_report
    assert WikiIndexer(resolver).check().ok is True


def test_llm_wiki_sandbox_exports_graph_json(tmp_path):
    resolver = StorageResolver(store_root=SANDBOX_ROOT, env={})
    out = tmp_path / "sandbox-graph.json"

    result = WikiExporter(resolver).export(export_format="graph-json", out=out)

    graph = json.loads(out.read_text(encoding="utf-8"))
    assert result.format == "graph-json"
    assert {node["id"] for node in graph["nodes"]} == {"concept-agent-memory", "entity-example-api"}
    assert {"from": "concept-agent-memory", "to": "entity-example-api", "type": "wikilink"} in graph["edges"]
    assert {"from": "entity-example-api", "to": "concept-agent-memory", "type": "wikilink"} in graph["edges"]


def test_llm_wiki_sandbox_cli_lint_and_eval_are_offline_runnable():
    lint_result = runner.invoke(
        app,
        ["wiki", "lint", "--root", str(SANDBOX_ROOT), "--format", "json"],
    )
    eval_result = runner.invoke(
        app,
        [
            "test-evals",
            "--golden-path",
            str(SANDBOX_ROOT / "evals" / "eval_golden_set.json"),
            "--format",
            "json",
        ],
    )

    assert lint_result.exit_code == 0
    lint_payload = json.loads(lint_result.output)
    assert lint_payload["summary"]["errors"] == 0
    assert lint_payload["summary"]["warnings"] == 1
    assert eval_result.exit_code == 0
    eval_payload = json.loads(eval_result.output)
    assert eval_payload["passed"] is True
    assert eval_payload["summary"] == {"cases": 1, "failed": 0, "passed": 1}
