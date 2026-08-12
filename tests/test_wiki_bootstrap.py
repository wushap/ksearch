"""Tests for wiki bootstrap behavior."""

import hashlib
import json

from typer.testing import CliRunner

from ksearch.__main__ import app
from ksearch.storage.layout import StorageResolver
from ksearch.wiki.bootstrap import WikiBootstrapper

import re


runner = CliRunner()



def _strip_ansi(text: str) -> str:
    """Strip ANSI escape codes from terminal output."""
    return re.sub(r"\x1b\[[0-9;]*m", "", text)

def _hash_file(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_wiki_bootstrap_dry_run_creates_no_files(tmp_path):
    root = tmp_path / "store"
    resolver = StorageResolver(store_root=root, env={})

    result = WikiBootstrapper(resolver).bootstrap(dry_run=True)

    assert result.dry_run is True
    assert result.would_create
    assert not root.exists()


def test_wiki_bootstrap_creates_expected_files(tmp_path):
    root = tmp_path / "store"
    resolver = StorageResolver(store_root=root, env={})

    result = WikiBootstrapper(resolver).bootstrap()

    assert "wiki/index.md" in result.created
    assert "wiki/log.md" in result.created
    assert "schema/schema.json" in result.created
    assert "schema/AGENTS.md" in result.created
    assert "schema/CLAUDE.md" in result.created
    assert (root / "raw" / "sources").is_dir()
    assert (root / "schema" / "page_templates" / "concept.md").is_file()

    schema = json.loads((root / "schema" / "schema.json").read_text(encoding="utf-8"))
    assert schema["claim_source_style"] == "[source: sha256:<hash>]"
    assert "concept" in schema["required_sections"]


def test_wiki_bootstrap_is_idempotent_by_default(tmp_path):
    root = tmp_path / "store"
    resolver = StorageResolver(store_root=root, env={})
    bootstrapper = WikiBootstrapper(resolver)

    bootstrapper.bootstrap()
    index_path = root / "wiki" / "index.md"
    index_hash = _hash_file(index_path)
    index_path.write_text("# User Edited Index\n", encoding="utf-8")
    edited_hash = _hash_file(index_path)

    result = bootstrapper.bootstrap()

    assert "wiki/index.md" in result.skipped
    assert _hash_file(index_path) == edited_hash
    assert _hash_file(index_path) != index_hash


def test_wiki_bootstrap_force_overwrites_managed_files(tmp_path):
    root = tmp_path / "store"
    resolver = StorageResolver(store_root=root, env={})
    bootstrapper = WikiBootstrapper(resolver)

    bootstrapper.bootstrap()
    index_path = root / "wiki" / "index.md"
    index_path.write_text("# User Edited Index\n", encoding="utf-8")

    result = bootstrapper.bootstrap(force=True)

    assert "wiki/index.md" in result.overwritten
    assert index_path.read_text(encoding="utf-8").startswith("# Wiki Index")


def test_wiki_bootstrap_cli_json_output(tmp_path):
    root = tmp_path / "store"

    result = runner.invoke(
        app,
        ["wiki", "bootstrap", "--root", str(root), "--dry-run", "--json"],
    )

    assert result.exit_code == 0
    payload = json.loads(result.output)
    assert payload["root"] == str(root.resolve())
    assert payload["dry_run"] is True
    assert "wiki/index.md" in payload["would_create"]
    assert not root.exists()


def test_wiki_help_is_registered():
    result = runner.invoke(app, ["wiki", "--help"])

    assert result.exit_code == 0
    assert "bootstrap" in result.output


def test_wiki_mutating_commands_expose_non_interactive_confirmation_flag():
    commands = [
        ["wiki", "bootstrap", "--help"],
        ["wiki", "ingest-file", "--help"],
        ["wiki", "ingest-url", "--help"],
        ["wiki", "compile", "--help"],
        ["wiki", "reindex", "--help"],
        ["wiki", "index", "rebuild", "--help"],
        ["wiki", "sources", "export-jsonl", "--help"],
    ]

    for command in commands:
        result = runner.invoke(app, command)
        assert result.exit_code == 0
        assert "--yes" in _strip_ansi(result.output)
        assert "-y" in result.output
