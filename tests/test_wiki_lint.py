"""Tests for wiki lint engine and CLI."""

import json

from typer.testing import CliRunner

from ksearch.__main__ import app
from ksearch.storage.layout import StorageResolver
from ksearch.wiki.bootstrap import WikiBootstrapper
from ksearch.wiki.indexer import WikiIndexer
from ksearch.wiki.lint import WikiLinter


runner = CliRunner()


def bootstrap_store(root):
    resolver = StorageResolver(store_root=root, env={})
    WikiBootstrapper(resolver).bootstrap()
    return resolver


def write_page(root, relative_path, *, page_id, title, body, aliases=None, sources=None, contradictions=None):
    aliases = aliases or []
    sources = sources or ["sha256:abc123"]
    contradictions = contradictions or []
    alias_yaml = "\n" + "\n".join(f"  - {alias}" for alias in aliases) if aliases else " []"
    source_yaml = "\n" + "\n".join(f"  - {source}" for source in sources) if sources else " []"
    contradiction_yaml = " []"
    if contradictions:
        contradiction_yaml = "\n" + "\n".join(
            [
                f"  - date: {item['date']}\n"
                f"    source: {item['source']}\n"
                f"    description: {item['description']}\n"
                f"    status: {item['status']}"
                for item in contradictions
            ]
        )
    text = f"""---
id: {page_id}
type: concept
title: {title}
aliases:{alias_yaml}
tags: []
status: active
last_compiled: 2026-05-26T12:00:00Z
sources:{source_yaml}
confidence_score: 0.8
contradictions:{contradiction_yaml}
---
# {title}

{body}
"""
    path = root / relative_path
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


VALID_BODY = """## Summary

Summary.

## Key Claims

- Claim with source. [source: sha256:abc123]

## Evidence

Evidence.

## Related Concepts

## Contradictions

## Open Questions

## Source Notes
"""


def test_wiki_lint_valid_wiki_has_no_issues(tmp_path):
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

    report = WikiLinter(resolver).lint()

    assert report.error_count == 0
    assert report.warning_count == 0
    assert report.pages == 1


def test_wiki_lint_reports_broken_wikilink(tmp_path):
    root = tmp_path / "store"
    resolver = bootstrap_store(root)
    write_page(
        root,
        "wiki/concepts/agent-memory.md",
        page_id="concept-agent-memory",
        title="Agent Memory",
        body=VALID_BODY.replace("Evidence.", "See [[Unknown API]]."),
    )

    report = WikiLinter(resolver).lint()

    assert report.error_count == 1
    assert report.errors[0].code == "broken_wikilink"
    assert report.errors[0].target == "Unknown API"


def test_wiki_lint_reports_missing_frontmatter(tmp_path):
    root = tmp_path / "store"
    resolver = bootstrap_store(root)
    path = root / "wiki" / "concepts" / "bad.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("# Missing Frontmatter\n", encoding="utf-8")

    report = WikiLinter(resolver).lint()

    assert report.error_count == 1
    assert report.errors[0].code == "missing_or_invalid_frontmatter"


def test_wiki_lint_reports_missing_required_sections(tmp_path):
    root = tmp_path / "store"
    resolver = bootstrap_store(root)
    write_page(
        root,
        "wiki/concepts/incomplete.md",
        page_id="concept-incomplete",
        title="Incomplete",
        body="## Summary\n\nOnly summary.\n",
    )

    report = WikiLinter(resolver).lint()

    assert any(issue.code == "schema_validation" and "Key Claims" in issue.message for issue in report.errors)


def test_wiki_lint_reports_claim_without_source_as_warning(tmp_path):
    root = tmp_path / "store"
    resolver = bootstrap_store(root)
    write_page(
        root,
        "wiki/concepts/claim.md",
        page_id="concept-claim",
        title="Claim",
        body=VALID_BODY.replace("- Claim with source. [source: sha256:abc123]", "- Claim without source."),
    )
    (root / "wiki" / "index.md").write_text("# Wiki Index\n\n## Concepts\n\n- [[Claim]]\n", encoding="utf-8")

    report = WikiLinter(resolver).lint()

    assert report.error_count == 0
    assert any(issue.code == "claim_without_source" for issue in report.warnings)


def test_wiki_lint_reports_unresolved_contradiction(tmp_path):
    root = tmp_path / "store"
    resolver = bootstrap_store(root)
    write_page(
        root,
        "wiki/concepts/conflict.md",
        page_id="concept-conflict",
        title="Conflict",
        body=VALID_BODY,
        contradictions=[
            {
                "date": "2026-05-26",
                "source": "sha256:def456",
                "description": "Conflict",
                "status": "unresolved",
            }
        ],
    )
    (root / "wiki" / "index.md").write_text("# Wiki Index\n\n## Concepts\n\n- [[Conflict]]\n", encoding="utf-8")

    report = WikiLinter(resolver).lint()

    assert report.contradictions == 1
    assert any(issue.code == "unresolved_contradiction" for issue in report.warnings)


def test_wiki_lint_cli_json_exits_one_on_broken_link(tmp_path):
    root = tmp_path / "store"
    bootstrap_store(root)
    write_page(
        root,
        "wiki/concepts/broken.md",
        page_id="concept-broken",
        title="Broken",
        body=VALID_BODY.replace("Evidence.", "See [[Missing]]."),
    )

    result = runner.invoke(app, ["wiki", "lint", "--root", str(root), "--format", "json"])

    assert result.exit_code == 1
    payload = json.loads(result.output)
    assert payload["summary"]["errors"] == 1
    assert payload["errors"][0]["code"] == "broken_wikilink"


def test_wiki_lint_cli_strict_exits_one_on_warning(tmp_path):
    root = tmp_path / "store"
    bootstrap_store(root)
    write_page(
        root,
        "wiki/concepts/warning.md",
        page_id="concept-warning",
        title="Warning",
        body=VALID_BODY.replace("- Claim with source. [source: sha256:abc123]", "- Claim without source."),
    )
    (root / "wiki" / "index.md").write_text("# Wiki Index\n\n## Concepts\n\n- [[Warning]]\n", encoding="utf-8")

    default_result = runner.invoke(app, ["wiki", "lint", "--root", str(root), "--format", "json"])
    strict_result = runner.invoke(app, ["wiki", "lint", "--root", str(root), "--format", "json", "--strict"])

    assert default_result.exit_code == 0
    assert strict_result.exit_code == 1


def test_kbase_lint_alias_uses_wiki_lint(tmp_path):
    root = tmp_path / "store"
    bootstrap_store(root)

    result = runner.invoke(app, ["kbase", "lint", "--root", str(root), "--format", "json"])

    assert result.exit_code == 0
    payload = json.loads(result.output)
    assert payload["summary"]["pages"] == 0
