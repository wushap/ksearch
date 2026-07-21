"""Tests for URL ingestion into wiki raw snapshots."""

from __future__ import annotations

import json

from typer.testing import CliRunner

from ksearch.__main__ import app
from ksearch.storage.layout import StorageResolver
from ksearch.wiki.ingest import WikiUrlIngester
from ksearch.wiki.source_registry import SourceRegistry, sha256_text


runner = CliRunner()


class FakeConverter:
    def __init__(self, content: str):
        self.content = content
        self.urls: list[str] = []

    def convert_url(self, url: str) -> str:
        self.urls.append(url)
        return self.content


def _resolver(tmp_path):
    return StorageResolver(store_root=tmp_path / "store", env={})


def test_ingest_url_creates_snapshot_and_registry_record(tmp_path):
    resolver = _resolver(tmp_path)
    converter = FakeConverter("# Article Title\n\nA long enough article body for ingestion.")

    result = WikiUrlIngester(resolver, converter=converter).ingest_url(
        "https://example.com/articles/test",
        compile_requested=False,
    )

    assert converter.urls == ["https://example.com/articles/test"]
    assert result.record is not None
    assert result.created is True
    assert result.record.source_id == sha256_text("# Article Title\n\nA long enough article body for ingestion.\n")
    assert result.record.origin_url == "https://example.com/articles/test"
    assert result.record.source_type == "web"
    assert result.record.ingest_status == "pending"
    assert result.record.raw_path.startswith("raw/snapshots/article-title-")
    assert result.record.raw_path.endswith(".md")
    assert (resolver.store_root() / result.record.raw_path).read_text(encoding="utf-8") == (
        "# Article Title\n\nA long enough article body for ingestion.\n"
    )


def test_ingest_url_dry_run_fetches_and_plans_without_writing(tmp_path):
    resolver = _resolver(tmp_path)
    converter = FakeConverter("# Dry Run\n\nPreview content only.")

    result = WikiUrlIngester(resolver, converter=converter).ingest_url(
        "https://example.com/dry-run",
        dry_run=True,
    )

    assert result.record is None
    assert result.created is False
    assert result.plan.dry_run is True
    assert result.plan.raw_path.startswith("raw/snapshots/dry-run-")
    assert not resolver.store_root().exists()


def test_ingest_url_duplicate_content_reuses_existing_source(tmp_path):
    resolver = _resolver(tmp_path)
    converter = FakeConverter("# Same\n\nSame article body.")
    ingester = WikiUrlIngester(resolver, converter=converter)

    first = ingester.ingest_url("https://example.com/one", compile_requested=False)
    second = ingester.ingest_url("https://example.com/two", compile_requested=False)

    assert first.record is not None
    assert second.record is not None
    assert second.created is False
    assert second.record.source_id == first.record.source_id
    assert second.record.raw_path == first.record.raw_path
    assert len(SourceRegistry(resolver).list_sources()) == 1


def test_ingest_url_changed_origin_records_previous_source_id(tmp_path):
    resolver = _resolver(tmp_path)
    first_converter = FakeConverter("# Article\n\nFirst version with enough content.")
    second_converter = FakeConverter("# Article\n\nSecond version with enough content.")

    first = WikiUrlIngester(resolver, converter=first_converter).ingest_url(
        "https://example.com/article",
        compile_requested=False,
    )
    second = WikiUrlIngester(resolver, converter=second_converter).ingest_url(
        "https://example.com/article",
        compile_requested=False,
    )

    assert first.record is not None
    assert second.record is not None
    assert second.record.source_id != first.record.source_id
    assert second.record.metadata["previous_source_id"] == first.record.source_id


def test_wiki_ingest_url_cli_json_and_log(tmp_path, monkeypatch):
    root = tmp_path / "store"

    class FakeCliIngester:
        def __init__(self, resolver):
            self._inner = WikiUrlIngester(
                resolver,
                converter=FakeConverter("# CLI URL\n\nLogged URL body."),
            )

        def ingest_url(self, *args, **kwargs):
            return self._inner.ingest_url(*args, **kwargs)

    monkeypatch.setattr("ksearch.cli.wiki.WikiUrlIngester", FakeCliIngester)

    result = runner.invoke(
        app,
        ["wiki", "ingest-url", "https://example.com/cli", "--root", str(root), "--json"],
    )

    assert result.exit_code == 0
    payload = json.loads(result.output)
    assert payload["ok"] is True
    record = payload["result"]["record"]
    plan = payload["result"]["plan"]
    assert record["title"] == "CLI URL"
    assert record["origin_url"] == "https://example.com/cli"
    assert record["raw_path"].startswith("raw/snapshots/cli-url-")
    assert record["ingest_status"] == "compiled"
    assert record["compiled_pages"]
    assert plan["compile_requested"] is True
    assert plan["compile_skipped_reason"] is None
    assert (root / "wiki" / "sources" / f"{record['compiled_pages'][0]}.md").exists()

    log_text = (root / "wiki" / "log.md").read_text(encoding="utf-8")
    assert "compile | " in log_text
    assert "ingest_url | " in log_text
    assert record["source_id"] in log_text
    assert "- source: " + record["raw_path"] in log_text
    assert "- origin_url: https://example.com/cli" in log_text


def test_wiki_ingest_url_cli_dry_run_writes_nothing(tmp_path, monkeypatch):
    root = tmp_path / "store"

    class FakeCliIngester:
        def __init__(self, resolver):
            self._inner = WikiUrlIngester(
                resolver,
                converter=FakeConverter("# CLI Dry Run\n\nPreview URL body."),
            )

        def ingest_url(self, *args, **kwargs):
            return self._inner.ingest_url(*args, **kwargs)

    monkeypatch.setattr("ksearch.cli.wiki.WikiUrlIngester", FakeCliIngester)

    result = runner.invoke(
        app,
        ["wiki", "ingest-url", "https://example.com/dry", "--root", str(root), "--dry-run", "--json"],
    )

    assert result.exit_code == 0
    payload = json.loads(result.output)
    assert payload["result"]["record"] is None
    assert payload["result"]["plan"]["dry_run"] is True
    assert not root.exists()
