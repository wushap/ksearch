"""Tests for shared CLI helpers."""

from unittest.mock import patch, Mock

import pytest

from ksearch.cli_common import (
    build_kbase,
    build_stats_table,
    format_size,
    kbase_results_to_entries,
    resolve_search_runtime_config,
)


def test_build_kbase_passes_ollama_url_to_reranker():
    captured = {}

    class FakeKnowledgeBase:
        def __init__(self, **kwargs):
            captured["knowledge_base_kwargs"] = kwargs

    class FakeReRanker:
        def __init__(self, **kwargs):
            captured["reranker_kwargs"] = kwargs

    config = {
        "kbase_mode": "chroma",
        "kbase_dir": "/tmp/kbase",
        "embedding_model": "nomic-embed-text",
        "embedding_dimension": 768,
        "ollama_url": "http://ollama.internal:11434",
        "rerank_enabled": True,
        "rerank_model": "gemma4:e2b",
        "hybrid_search": True,
    }

    with patch("ksearch.cli_common.KnowledgeBase", FakeKnowledgeBase):
        with patch("ksearch.knowledge.reranker.ReRanker", FakeReRanker):
            build_kbase(config)

    assert captured["reranker_kwargs"]["model_name"] == "gemma4:e2b"
    assert captured["reranker_kwargs"]["ollama_url"] == "http://ollama.internal:11434"
    assert captured["knowledge_base_kwargs"]["reranker"] is not None


def test_build_kbase_rejects_none_mode():
    with pytest.raises(ValueError, match="kbase_mode"):
        build_kbase({"kbase_mode": "none"})


def test_resolve_search_runtime_config_auto_disables_unavailable_default_features(monkeypatch):
    monkeypatch.setattr("ksearch.cli_common._probe_kbase_backend", lambda config: (True, None))
    monkeypatch.setattr("ksearch.cli_common._probe_kbase_embedding", lambda config: (False, "ollama unavailable"))
    monkeypatch.setattr("ksearch.cli_common._probe_ollama_chat_model", lambda *args, **kwargs: (False, "model unavailable"))

    effective, degradations = resolve_search_runtime_config(
        {
            "kbase_mode": "chroma",
            "iterative_enabled": True,
            "rerank_enabled": True,
            "optimization_enabled": True,
            "rerank_model": "gemma4:e2b",
            "optimization_model": "gemma4:e2b",
            "ollama_url": "http://localhost:11434",
        },
        explicit_flags=set(),
    )

    assert effective["kbase_mode"] == "none"
    assert effective["iterative_enabled"] is False
    assert effective["rerank_enabled"] is False
    assert effective["optimization_enabled"] is False
    assert degradations


def test_resolve_search_runtime_config_only_cache_skips_optional_probes(monkeypatch):
    def fail_probe(_config):
        raise AssertionError("optional kbase probes should not run for only-cache search")

    monkeypatch.setattr("ksearch.cli_common._probe_kbase_backend", fail_probe)
    monkeypatch.setattr("ksearch.cli_common._probe_kbase_embedding", fail_probe)
    monkeypatch.setattr("ksearch.cli_common._probe_ollama_chat_model", lambda *args, **kwargs: fail_probe(args[0]))

    effective, degradations = resolve_search_runtime_config(
        {
            "only_cache": True,
            "kbase_mode": "chroma",
            "iterative_enabled": True,
            "rerank_enabled": True,
            "optimization_enabled": True,
        },
        explicit_flags=set(),
    )

    assert effective["kbase_mode"] == "none"
    assert effective["iterative_enabled"] is False
    assert effective["rerank_enabled"] is False
    assert effective["optimization_enabled"] is False
    assert degradations == []


def test_resolve_search_runtime_config_rejects_explicit_iterative_when_kbase_unavailable(monkeypatch):
    monkeypatch.setattr("ksearch.cli_common._probe_kbase_backend", lambda config: (True, None))
    monkeypatch.setattr("ksearch.cli_common._probe_kbase_embedding", lambda config: (False, "ollama unavailable"))

    with pytest.raises(RuntimeError, match="iterative"):
        resolve_search_runtime_config(
            {
                "kbase_mode": "chroma",
                "iterative_enabled": True,
                "rerank_enabled": False,
                "optimization_enabled": False,
                "ollama_url": "http://localhost:11434",
            },
            explicit_flags={"iterative"},
        )


def test_resolve_search_runtime_config_rejects_explicit_rerank_when_kbase_unavailable(monkeypatch):
    monkeypatch.setattr("ksearch.cli_common._probe_kbase_backend", lambda config: (False, "backend unavailable"))
    monkeypatch.setattr("ksearch.cli_common._probe_kbase_embedding", lambda config: (True, None))

    with pytest.raises(RuntimeError, match="rerank"):
        resolve_search_runtime_config(
            {
                "kbase_mode": "chroma",
                "iterative_enabled": False,
                "rerank_enabled": True,
                "optimization_enabled": False,
                "ollama_url": "http://localhost:11434",
            },
            explicit_flags={"rerank"},
        )


def test_kbase_results_to_entries_converts_search_results():
    """Verify kbase search results are converted to ResultEntry with correct fields."""
    result = Mock()
    result.id = "chunk-1"
    result.title = "Python Tutorial"
    result.content = "A comprehensive guide to Python programming."
    result.file_path = "/tmp/docs/python.md"
    result.source = "web"
    result.metadata = {"created_at": "2026-05-29"}

    entries = kbase_results_to_entries([result])

    assert len(entries) == 1
    entry = entries[0]
    assert entry.url == "kbase://chunk-1"
    assert entry.title == "Python Tutorial"
    assert entry.file_path == "/tmp/docs/python.md"
    assert entry.cached is True
    assert entry.source == "kbase:web"


def test_kbase_results_to_entries_falls_back_to_file_path_for_title():
    """When title is empty, file_path should be used as the display title."""
    result = Mock()
    result.id = "chunk-2"
    result.title = ""
    result.content = "Some content."
    result.file_path = "/tmp/docs/api.md"
    result.source = None
    result.metadata = None

    entries = kbase_results_to_entries([result])

    assert entries[0].title == "/tmp/docs/api.md"
    assert entries[0].source == "kbase:local"


def test_kbase_results_to_entries_truncates_long_content():
    """Content longer than 500 chars should be truncated with ellipsis."""
    result = Mock()
    result.id = "chunk-3"
    result.title = "Long Doc"
    result.content = "x" * 600
    result.file_path = "/tmp/long.md"
    result.source = "wiki"
    result.metadata = {}

    entries = kbase_results_to_entries([result])

    assert len(entries[0].content) < 600
    assert entries[0].content.endswith("...")


def test_build_stats_table_creates_rich_table():
    """Verify build_stats_table returns a Rich Table with correct columns."""
    from rich.table import Table

    table = build_stats_table("Cache Stats", [("Entries", "42"), ("Size", "1.2 MB")])

    assert isinstance(table, Table)
    assert table.title == "Cache Stats"


def test_format_size_zero_bytes():
    assert format_size(0) == "0 B"


def test_format_size_bytes():
    assert format_size(512) == "512 B"


def test_format_size_exact_kb_boundary():
    assert format_size(1024) == "1.0 KB"


def test_format_size_mb_range():
    result = format_size(5 * 1024 * 1024)
    assert result == "5.0 MB"


def test_format_size_gb_range():
    result = format_size(2 * 1024 * 1024 * 1024)
    assert result == "2.0 GB"


def test_format_size_tb_range():
    result = format_size(1 * 1024 * 1024 * 1024 * 1024)
    assert result == "1.0 TB"
