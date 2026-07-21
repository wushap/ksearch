"""Tests for ksearch storage layout resolution."""

from pathlib import Path

from ksearch.storage.layout import StorageResolver


def test_storage_resolver_default_paths_do_not_create_files(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))

    resolver = StorageResolver(env={})
    root = resolver.store_root()

    assert root == (tmp_path / ".ksearch" / "store").resolve()
    assert resolver.raw_dir() == root / "raw"
    assert resolver.wiki_dir() == root / "wiki"
    assert resolver.schema_dir() == root / "schema"
    assert resolver.indexes_dir() == root / "indexes"
    assert resolver.evals_dir() == root / "evals"
    assert resolver.eval_runs_dir() == root / "evals" / "runs"
    assert not root.exists()


def test_storage_resolver_env_override_wins_over_config(tmp_path):
    env_root = tmp_path / "env-store"
    config_root = tmp_path / "config-store"

    resolver = StorageResolver(
        config={"store_root": str(config_root)},
        env={"KSEARCH_STORE_ROOT": str(env_root)},
    )

    assert resolver.store_root() == env_root.resolve()


def test_storage_resolver_explicit_root_wins_over_env(tmp_path):
    explicit_root = tmp_path / "explicit-store"
    env_root = tmp_path / "env-store"

    resolver = StorageResolver(
        store_root=explicit_root,
        env={"KSEARCH_STORE_ROOT": str(env_root)},
    )

    assert resolver.store_root() == explicit_root.resolve()


def test_storage_resolver_supports_store_dir_config(tmp_path):
    root = tmp_path / "store-dir"

    resolver = StorageResolver(config={"store_dir": str(root)}, env={})

    assert resolver.store_root() == root.resolve()


def test_ensure_layout_creates_expected_directories(tmp_path):
    resolver = StorageResolver(store_root=tmp_path / "store", env={})

    resolver.ensure_layout()

    expected = [
        "raw/sources",
        "raw/snapshots",
        "raw/assets",
        "wiki/concepts",
        "wiki/entities",
        "wiki/sources",
        "wiki/syntheses",
        "wiki/reports",
        "schema/page_templates",
        "indexes/chroma",
        "indexes/qdrant",
        "indexes/bm25",
        "evals/golden",
        "evals/runs",
    ]
    for relative in expected:
        assert (tmp_path / "store" / Path(relative)).is_dir()
