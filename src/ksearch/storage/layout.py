"""Path resolver for the ksearch three-layer storage layout."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any


DEFAULT_STORE_ROOT = "~/.ksearch/store"
STORE_ROOT_ENV = "KSEARCH_STORE_ROOT"


class StorageResolver:
    """Resolve paths for raw, wiki, schema, index, and eval storage.

    The resolver only computes paths. It does not create directories until
    ``ensure_layout`` is called by an explicit command.
    """

    def __init__(
        self,
        store_root: str | os.PathLike[str] | None = None,
        config: dict[str, Any] | None = None,
        env: dict[str, str] | None = None,
    ):
        self._explicit_root = store_root
        self._config = config or {}
        self._env = env if env is not None else os.environ

    def store_root(self) -> Path:
        root = (
            self._explicit_root
            or self._env.get(STORE_ROOT_ENV)
            or self._config.get("store_root")
            or self._config.get("store_dir")
            or DEFAULT_STORE_ROOT
        )
        return Path(os.path.expandvars(os.path.expanduser(str(root)))).resolve()

    def raw_dir(self) -> Path:
        return self.store_root() / "raw"

    def raw_sources_dir(self) -> Path:
        return self.raw_dir() / "sources"

    def raw_snapshots_dir(self) -> Path:
        return self.raw_dir() / "snapshots"

    def raw_assets_dir(self) -> Path:
        return self.raw_dir() / "assets"

    def source_registry_db(self) -> Path:
        return self.raw_dir() / "source_registry.sqlite3"

    def source_registry_jsonl(self) -> Path:
        return self.raw_dir() / "source_registry.jsonl"

    def wiki_dir(self) -> Path:
        return self.store_root() / "wiki"

    def schema_dir(self) -> Path:
        return self.store_root() / "schema"

    def indexes_dir(self) -> Path:
        return self.store_root() / "indexes"

    def wiki_shadow_index_path(self) -> Path:
        return self.indexes_dir() / "wiki_shadow.json"

    def evals_dir(self) -> Path:
        return self.store_root() / "evals"

    def eval_runs_dir(self) -> Path:
        return self.evals_dir() / "runs"

    def page_templates_dir(self) -> Path:
        return self.schema_dir() / "page_templates"

    def layout_dirs(self) -> list[Path]:
        return [
            self.raw_sources_dir(),
            self.raw_snapshots_dir(),
            self.raw_assets_dir(),
            self.wiki_dir() / "concepts",
            self.wiki_dir() / "entities",
            self.wiki_dir() / "sources",
            self.wiki_dir() / "syntheses",
            self.wiki_dir() / "reports",
            self.page_templates_dir(),
            self.indexes_dir() / "chroma",
            self.indexes_dir() / "qdrant",
            self.indexes_dir() / "bm25",
            self.evals_dir() / "golden",
            self.evals_dir() / "runs",
        ]

    def ensure_layout(self) -> None:
        for directory in self.layout_dirs():
            directory.mkdir(parents=True, exist_ok=True)
