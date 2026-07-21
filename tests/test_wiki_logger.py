"""Tests for append-only wiki log behavior."""

import json

from typer.testing import CliRunner

from ksearch.__main__ import app
from ksearch.storage.layout import StorageResolver
from ksearch.wiki.bootstrap import WikiBootstrapper
from ksearch.wiki.logger import WikiLogEntry, WikiLogger


runner = CliRunner()


def make_logger(tmp_path):
    resolver = StorageResolver(store_root=tmp_path / "store", env={})
    WikiBootstrapper(resolver).bootstrap()
    return WikiLogger(resolver), resolver


def test_wiki_logger_appends_structured_entry(tmp_path):
    logger, resolver = make_logger(tmp_path)

    logger.append(
        WikiLogEntry(
            timestamp="2026-05-26T12:00:00Z",
            operation="compile",
            subject="sha256:abc123",
            source="raw/sources/example.md",
            pages_created=["Compounding LLM Wiki"],
            pages_updated=["Agent Memory"],
            contradictions=["Example API"],
        )
    )

    text = (resolver.wiki_dir() / "log.md").read_text(encoding="utf-8")
    assert text.startswith("# Wiki Log\n")
    assert "## 2026-05-26T12:00:00Z | compile | sha256:abc123" in text
    assert "- source: raw/sources/example.md" in text
    assert "  - [[Compounding LLM Wiki]]" in text
    assert "  - [[Agent Memory]]" in text
    assert "  - [[Example API]]" in text


def test_wiki_logger_tail_and_grep(tmp_path):
    logger, _resolver = make_logger(tmp_path)
    logger.append(WikiLogEntry(timestamp="2026-05-26T12:00:00Z", operation="compile", subject="sha256:first"))
    logger.append(WikiLogEntry(timestamp="2026-05-26T12:05:00Z", operation="lint", subject="wiki"))

    assert "sha256:first" not in logger.tail(1)[0]
    assert "lint" in logger.tail(1)[0]
    assert len(logger.grep("COMPILE")) == 1


def test_wiki_logger_is_append_only_for_existing_entries(tmp_path):
    logger, resolver = make_logger(tmp_path)
    logger.append(WikiLogEntry(timestamp="2026-05-26T12:00:00Z", operation="first", subject="one"))
    before = (resolver.wiki_dir() / "log.md").read_text(encoding="utf-8")

    logger.append(WikiLogEntry(timestamp="2026-05-26T12:01:00Z", operation="second", subject="two"))
    after = (resolver.wiki_dir() / "log.md").read_text(encoding="utf-8")

    assert after.startswith(before)
    assert "second | two" in after


def test_wiki_log_tail_cli_json(tmp_path):
    logger, resolver = make_logger(tmp_path)
    logger.append(WikiLogEntry(timestamp="2026-05-26T12:00:00Z", operation="compile", subject="sha256:abc"))

    result = runner.invoke(app, ["wiki", "log", "tail", "--root", str(resolver.store_root()), "--json"])

    assert result.exit_code == 0
    payload = json.loads(result.output)
    assert any("compile | sha256:abc" in entry for entry in payload["entries"])


def test_wiki_log_grep_cli_json(tmp_path):
    logger, resolver = make_logger(tmp_path)
    logger.append(WikiLogEntry(timestamp="2026-05-26T12:00:00Z", operation="compile", subject="sha256:abc"))
    logger.append(WikiLogEntry(timestamp="2026-05-26T12:01:00Z", operation="lint", subject="wiki"))

    result = runner.invoke(app, ["wiki", "log", "grep", "compile", "--root", str(resolver.store_root()), "--json"])

    assert result.exit_code == 0
    payload = json.loads(result.output)
    assert len(payload["entries"]) == 1
    assert "compile | sha256:abc" in payload["entries"][0]


def test_wiki_index_rebuild_appends_log_entry(tmp_path):
    resolver = StorageResolver(store_root=tmp_path / "store", env={})
    WikiBootstrapper(resolver).bootstrap()
    before = (resolver.wiki_dir() / "log.md").read_text(encoding="utf-8")

    result = runner.invoke(app, ["wiki", "index", "rebuild", "--root", str(resolver.store_root())])

    assert result.exit_code == 0
    after = (resolver.wiki_dir() / "log.md").read_text(encoding="utf-8")
    assert after.startswith(before)
    assert "index_rebuild | wiki/index.md" in after
