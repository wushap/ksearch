"""Tests for the alpha compatibility shim window."""

import ast
import importlib
import sys
import warnings
from pathlib import Path


SHIM_MODULES = {
    "ksearch.cache": "ksearch.cache_layer",
    "ksearch.config": "ksearch.configuration",
    "ksearch.kbase": "ksearch.knowledge.base",
    "ksearch.search": "ksearch.searching",
}


def _fresh_import(module_name: str):
    sys.modules.pop(module_name, None)
    with warnings.catch_warnings(record=True) as captured:
        warnings.simplefilter("always", DeprecationWarning)
        module = importlib.import_module(module_name)
    return module, captured


def test_top_level_shims_warn_and_keep_exports_working():
    cache, cache_warnings = _fresh_import("ksearch.cache")
    config, config_warnings = _fresh_import("ksearch.config")
    kbase, kbase_warnings = _fresh_import("ksearch.kbase")
    search, search_warnings = _fresh_import("ksearch.search")

    assert cache.CacheManager is importlib.import_module("ksearch.cache_layer").CacheManager
    assert config.DEFAULT_CONFIG is importlib.import_module("ksearch.configuration").DEFAULT_CONFIG
    assert kbase.KnowledgeBase is importlib.import_module("ksearch.knowledge.base").KnowledgeBase
    assert search.SearchEngine is importlib.import_module("ksearch.searching").SearchEngine

    warning_text = "\n".join(str(w.message) for w in cache_warnings + config_warnings + kbase_warnings + search_warnings)
    assert "ksearch.cache is deprecated" in warning_text
    assert "ksearch.config is deprecated" in warning_text
    assert "ksearch.kbase is deprecated" in warning_text
    assert "ksearch.search is deprecated" in warning_text


def test_internal_code_does_not_import_top_level_shims():
    root = Path(__file__).resolve().parents[1] / "src" / "ksearch"
    shim_imports = {
        ("ksearch.cache", None),
        ("ksearch.config", None),
        ("ksearch.kbase", None),
        ("ksearch.search", None),
    }
    allowed_files = {
        root / "cache.py",
        root / "config.py",
        root / "kbase.py",
        root / "search.py",
    }
    offenders = []

    for path in root.rglob("*.py"):
        if path in allowed_files:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module in {"ksearch.cache", "ksearch.config", "ksearch.kbase", "ksearch.search"}:
                offenders.append(f"{path.relative_to(root)}:{node.lineno} from {node.module}")
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    if (alias.name, None) in shim_imports:
                        offenders.append(f"{path.relative_to(root)}:{node.lineno} import {alias.name}")

    assert offenders == []
