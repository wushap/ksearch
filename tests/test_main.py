"""Tests for ksearch CLI entry points."""

import json
import re
import os
import tempfile

from typer.testing import CliRunner

from ksearch.__main__ import app


runner = CliRunner()



def _strip_ansi(text: str) -> str:
    """Strip ANSI escape codes from terminal output."""
    return re.sub(r"\x1b\[[0-9;]*m", "", text)

def _mock_health_dependencies(monkeypatch, home: str | None = None) -> None:
    class FakeEmbedder:
        def __init__(self, *args, **kwargs):
            pass

        def health_check(self):
            return {
                "ollama": False,
                "ollama_error": "unavailable",
                "sentence_transformers": True,
                "ollama_models": [],
            }

    class FakeResponse:
        status_code = 200

    if home is not None:
        monkeypatch.setenv("HOME", home)
    monkeypatch.setattr("ksearch.cli_system.EmbeddingGenerator", FakeEmbedder)
    monkeypatch.setattr("requests.get", lambda *args, **kwargs: FakeResponse())


def test_app_help_uses_ksearch_as_primary_name():
    result = runner.invoke(app, ["--help"])

    assert result.exit_code == 0
    assert "ksearch" in _strip_ansi(result.output)


def test_root_debug_flag_creates_session_for_health(monkeypatch, tmp_path):
    _mock_health_dependencies(monkeypatch, str(tmp_path))

    result = runner.invoke(app, ["--debug", "health"])

    sessions = sorted((tmp_path / ".ksearch" / "debug").glob("cli-*"))
    assert result.exit_code == 0
    assert len(sessions) == 1

    context = json.loads((sessions[0] / "context.json").read_text(encoding="utf-8"))
    assert context["argv"] == ["--debug", "health"]
    assert context["command"] == "health"


def test_root_without_debug_does_not_create_debug_directory(monkeypatch, tmp_path):
    _mock_health_dependencies(monkeypatch, str(tmp_path))

    result = runner.invoke(app, ["health"])

    assert result.exit_code == 0
    assert not (tmp_path / ".ksearch" / "debug").exists()


def test_root_debug_flag_closes_session_between_invocations(monkeypatch, tmp_path):
    _mock_health_dependencies(monkeypatch, str(tmp_path))

    first = runner.invoke(app, ["--debug", "health"])
    second = runner.invoke(app, ["--debug", "health"])

    sessions = sorted((tmp_path / ".ksearch" / "debug").glob("cli-*"))
    assert first.exit_code == 0
    assert second.exit_code == 0
    assert len(sessions) == 2


def test_root_debug_flag_captures_nested_command_path(monkeypatch, tmp_path):
    _mock_health_dependencies(monkeypatch, str(tmp_path))

    kbase_dir = tmp_path / "kbase"
    doc_path = tmp_path / "note.md"
    doc_path.write_text("# Asyncio Notes\n\nCancellation propagation reference.", encoding="utf-8")

    ingest_result = runner.invoke(
        app,
        [
            "kbase",
            "ingest",
            str(doc_path),
            "--kbase-dir",
            str(kbase_dir),
            "--source",
            "test",
            "--embedding-mode",
            "simple",
        ],
    )
    assert ingest_result.exit_code == 0

    result = runner.invoke(
        app,
        [
            "--debug",
            "kbase",
            "query",
            "Cancellation propagation",
            "--kbase-dir",
            str(kbase_dir),
            "--embedding-mode",
            "simple",
        ],
    )

    sessions = sorted((tmp_path / ".ksearch" / "debug").glob("cli-*"))
    assert result.exit_code == 0
    assert len(sessions) == 1

    context = json.loads((sessions[0] / "context.json").read_text(encoding="utf-8"))
    assert context["argv"] == [
        "--debug",
        "kbase",
        "query",
        "Cancellation propagation",
        "--kbase-dir",
        str(kbase_dir),
        "--embedding-mode",
        "simple",
    ]
    assert context["command"] == "kbase query"


def test_kbase_phase10_alias_commands_are_registered():
    result = runner.invoke(app, ["kbase", "--help"])

    assert result.exit_code == 0
    assert "add" in _strip_ansi(result.output)
    assert "search" in _strip_ansi(result.output)
    assert "reindex" in _strip_ansi(result.output)


def test_kbase_add_search_and_reindex_aliases_work(tmp_path):
    kbase_dir = tmp_path / "kbase"
    doc_path = tmp_path / "note.md"
    doc_path.write_text("# Alias Doc\n\nPhase ten command aliases.", encoding="utf-8")

    add_result = runner.invoke(
        app,
        [
            "kbase",
            "add",
            str(doc_path),
            "--kbase-dir",
            str(kbase_dir),
            "--source",
            "test",
            "--embedding-mode",
            "simple",
        ],
    )
    search_result = runner.invoke(
        app,
        [
            "kbase",
            "search",
            "phase ten",
            "--kbase-dir",
            str(kbase_dir),
            "--embedding-mode",
            "simple",
        ],
    )
    reindex_result = runner.invoke(
        app,
        [
            "kbase",
            "reindex",
            "--kbase-dir",
            str(kbase_dir),
            "--embedding-mode",
            "simple",
            "--json",
        ],
    )

    assert add_result.exit_code == 0
    assert search_result.exit_code == 0
    assert "Alias Doc" in _strip_ansi(search_result.output)
    assert reindex_result.exit_code == 0
    payload = json.loads(reindex_result.output)
    assert payload["entries"] > 0
    assert payload["bm25_size"] > 0


def test_root_debug_flag_marks_failed_invocation_in_result_json(monkeypatch, tmp_path):
    monkeypatch.setenv("HOME", str(tmp_path))

    missing_path = tmp_path / "missing.md"
    result = runner.invoke(
        app,
        ["--debug", "kbase", "ingest", str(missing_path), "--source", "test"],
    )

    sessions = sorted((tmp_path / ".ksearch" / "debug").glob("cli-*"))
    assert result.exit_code != 0
    assert len(sessions) == 1

    summary = json.loads((sessions[0] / "result.json").read_text(encoding="utf-8"))
    assert summary["success"] is False
    assert summary["command"] == "kbase ingest"


def test_health_command_runs_without_name_error(monkeypatch):
    """Health command should complete via legacy patch points."""

    class FakeEmbedder:
        created = False

        def __init__(self, *args, **kwargs):
            FakeEmbedder.created = True

        def health_check(self):
            return {
                "ollama": False,
                "ollama_error": "unavailable",
                "sentence_transformers": True,
                "ollama_models": [],
            }

    class FakeResponse:
        status_code = 200

    monkeypatch.setattr("ksearch.cli_system.EmbeddingGenerator", FakeEmbedder)
    monkeypatch.setattr("requests.get", lambda *args, **kwargs: FakeResponse())

    result = runner.invoke(app, ["health"])

    assert result.exit_code == 0
    assert FakeEmbedder.created is True
    assert "Service Health" in _strip_ansi(result.output)
    assert "SearXNG" in _strip_ansi(result.output)


def test_search_command_accepts_kbase_dir_for_only_cache_flow():
    """Search CLI should allow pointing kbase search at a non-default directory."""
    with tempfile.TemporaryDirectory() as tmpdir:
        kbase_dir = os.path.join(tmpdir, "kbase")
        doc_path = os.path.join(tmpdir, "note.md")
        with open(doc_path, "w", encoding="utf-8") as handle:
            handle.write("# kbase Doc\n\nPython asyncio cancellation notes.")

        ingest_result = runner.invoke(
            app,
            [
                "kbase",
                "ingest",
                doc_path,
                "--kbase-dir",
                kbase_dir,
                "--source",
                "test",
                "--embedding-mode",
                "simple",
            ],
        )
        assert ingest_result.exit_code == 0

        result = runner.invoke(
            app,
            [
                "search",
                "Python asyncio cancellation",
                "--kbase",
                "chroma",
                "--kbase-dir",
                kbase_dir,
                "--embedding-mode",
                "simple",
                "--only-cache",
            ],
        )

        assert result.exit_code == 0
        assert "kbase Doc" in _strip_ansi(result.output)


def test_search_command_uses_iterative_defaults_from_config(monkeypatch):
    """Search should auto-downgrade default iterative flow when probes fail."""

    class FakeCache:
        def __init__(self, *args, **kwargs):
            pass

    class FakeSearxng:
        def __init__(self, *args, **kwargs):
            pass

    class FakeConverter:
        def __init__(self, *args, **kwargs):
            pass

    class FakeSearchEngine:
        called = False
        config = None

        def __init__(self, *args, **kwargs):
            pass

        def search(self, _keyword, config):
            FakeSearchEngine.called = True
            FakeSearchEngine.config = config
            return []

    class FakeIterativeEngine:
        called = False
        config = None

        def __init__(self, _kbase, _searxng, _converter, _cache, config):
            FakeIterativeEngine.config = config

        def search(self, keyword):
            FakeIterativeEngine.called = True
            return []

    build_kbase_called = False

    def fake_build_kbase(_config):
        nonlocal build_kbase_called
        build_kbase_called = True
        return object()

    def fake_resolve_search_runtime_config(config, explicit_flags):
        degraded = dict(config)
        degraded["kbase_mode"] = "none"
        degraded["iterative_enabled"] = False
        degraded["rerank_enabled"] = False
        degraded["optimization_enabled"] = False
        return degraded, [{"feature": "iterative", "reason": "ollama unavailable"}]

    monkeypatch.setattr("ksearch.cli.search.load_config", lambda *_args, **_kwargs: {})
    monkeypatch.setattr("ksearch.cli.search.CacheManager", FakeCache)
    monkeypatch.setattr("ksearch.cli.search.SearXNGClient", FakeSearxng)
    monkeypatch.setattr("ksearch.cli.search.ContentConverter", FakeConverter)
    monkeypatch.setattr("ksearch.cli.search.SearchEngine", FakeSearchEngine)
    monkeypatch.setattr("ksearch.cli.search.IterativeSearchEngine", FakeIterativeEngine)
    monkeypatch.setattr("ksearch.cli.search.build_kbase", fake_build_kbase)
    monkeypatch.setattr("ksearch.cli.search.resolve_search_runtime_config", fake_resolve_search_runtime_config)

    result = runner.invoke(app, ["search", "default iterative query"])

    assert result.exit_code == 0
    assert build_kbase_called is False
    assert FakeIterativeEngine.called is False
    assert FakeSearchEngine.called is True
    assert FakeSearchEngine.config["iterative_enabled"] is False


def test_search_command_preserves_config_booleans_when_flags_unspecified(monkeypatch):
    class FakeCache:
        def __init__(self, *args, **kwargs):
            pass

    class FakeSearxng:
        def __init__(self, *args, **kwargs):
            pass

    class FakeConverter:
        def __init__(self, *args, **kwargs):
            pass

    class FakeSearchEngine:
        config = None

        def __init__(self, *args, **kwargs):
            pass

        def search(self, _keyword, config):
            FakeSearchEngine.config = config
            return []

    monkeypatch.setattr(
        "ksearch.cli.search.load_config",
        lambda *_args, **_kwargs: {
            "only_cache": True,
            "no_cache": True,
            "verbose": True,
            "kbase_mode": "none",
        },
    )
    monkeypatch.setattr("ksearch.cli.search.CacheManager", FakeCache)
    monkeypatch.setattr("ksearch.cli.search.SearXNGClient", FakeSearxng)
    monkeypatch.setattr("ksearch.cli.search.ContentConverter", FakeConverter)
    monkeypatch.setattr("ksearch.cli.search.SearchEngine", FakeSearchEngine)

    result = runner.invoke(app, ["search", "config booleans"])

    assert result.exit_code == 0
    assert FakeSearchEngine.config["only_cache"] is True
    assert FakeSearchEngine.config["no_cache"] is True
    assert FakeSearchEngine.config["verbose"] is True


def test_search_command_explicit_iterative_reports_probe_failure(monkeypatch):
    class FakeCache:
        def __init__(self, *args, **kwargs):
            pass

    class FakeSearxng:
        def __init__(self, *args, **kwargs):
            pass

    class FakeConverter:
        def __init__(self, *args, **kwargs):
            pass

    monkeypatch.setattr("ksearch.cli.search.load_config", lambda *_args, **_kwargs: {})
    monkeypatch.setattr("ksearch.cli.search.CacheManager", FakeCache)
    monkeypatch.setattr("ksearch.cli.search.SearXNGClient", FakeSearxng)
    monkeypatch.setattr("ksearch.cli.search.ContentConverter", FakeConverter)
    monkeypatch.setattr(
        "ksearch.cli.search.resolve_search_runtime_config",
        lambda _config, _explicit_flags: (_ for _ in ()).throw(RuntimeError("iterative requires available kbase")),
    )

    result = runner.invoke(app, ["search", "default iterative query", "--iterative", "--kbase", "chroma"])

    assert result.exit_code == 1
    assert "iterative requires available kbase" in _strip_ansi(result.output)


def test_search_command_invalid_config_reports_error(monkeypatch):
    monkeypatch.setattr(
        "ksearch.cli.search.load_config",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            ValueError("Invalid JSON in config file /tmp/bad.json: expected property name")
        ),
    )

    result = runner.invoke(app, ["search", "broken config"])

    assert result.exit_code == 1
    assert "Invalid JSON in config file /tmp/bad.json" in _strip_ansi(result.output)


def test_kbase_query_command_uses_config_file_defaults(monkeypatch):
    captured = {}
    sentinel_reranker = object()

    class FakeKB:
        def __init__(self, **kwargs):
            captured.update(kwargs)

        def search(self, *_args, **_kwargs):
            return []

    monkeypatch.setattr(
        "ksearch.cli.kbase.load_config",
        lambda *_args, **_kwargs: {
            "kbase_mode": "chroma",
            "kbase_dir": "/tmp/configured-kbase",
            "embedding_mode": "simple",
            "embedding_model": "configured-embedder",
            "embedding_dimension": 384,
            "ollama_url": "http://ollama.internal:11434",
            "allow_embedding_fallback": True,
            "hybrid_search": False,
            "rerank_enabled": True,
            "rerank_model": "configured-reranker",
        },
        raising=False,
    )
    monkeypatch.setattr(
        "ksearch.cli.kbase._build_reranker",
        lambda config: sentinel_reranker,
        raising=False,
    )
    monkeypatch.setattr("ksearch.cli_kbase.KnowledgeBase", FakeKB)

    result = runner.invoke(app, ["kbase", "query", "configured defaults"])

    assert result.exit_code == 0
    assert captured["persist_dir"] == "/tmp/configured-kbase"
    assert captured["embedding_mode"] == "simple"
    assert captured["embedding_model"] == "configured-embedder"
    assert captured["embedding_dimension"] == 384
    assert captured["ollama_url"] == "http://ollama.internal:11434"
    assert captured["allow_embedding_fallback"] is True
    assert captured["use_hybrid"] is False
    assert captured["use_rerank"] is True
    assert captured["reranker"] is sentinel_reranker


def test_query_command_searches_kbase_entries():
    with tempfile.TemporaryDirectory() as tmpdir:
        kbase_dir = os.path.join(tmpdir, "kbase")
        doc_path = os.path.join(tmpdir, "note.md")
        with open(doc_path, "w", encoding="utf-8") as handle:
            handle.write("# Asyncio Notes\n\nCancellation propagation reference.")

        ingest_result = runner.invoke(
            app,
            [
                "kbase",
                "ingest",
                doc_path,
                "--kbase-dir",
                kbase_dir,
                "--source",
                "test",
                "--embedding-mode",
                "simple",
            ],
        )
        assert ingest_result.exit_code == 0

        query_result = runner.invoke(
            app,
            [
                "kbase",
                "query",
                "Cancellation propagation",
                "--kbase-dir",
                kbase_dir,
                "--embedding-mode",
                "simple",
            ],
        )

        assert query_result.exit_code == 0
        assert "Asyncio Notes" in _strip_ansi(query_result.output)


def test_kbase_reset_command_reinitializes_kbase(monkeypatch):
    """Reset command should honor legacy kbase patch points at runtime."""

    class FakeKB:
        last_init = None
        reset_called = False

        def __init__(self, **kwargs):
            FakeKB.last_init = kwargs

        def reset(self):
            FakeKB.reset_called = True

    monkeypatch.setattr("ksearch.cli_kbase.KnowledgeBase", FakeKB)

    result = runner.invoke(
        app,
        [
            "kbase",
            "reset",
            "--confirm",
            "--mode",
            "chroma",
            "--kbase-dir",
            "/tmp/test-kbase",
            "--embedding-model",
            "mxbai-embed-large",
            "--embedding-dimension",
            "1024",
            "--ollama-url",
            "http://localhost:11434",
        ],
    )

    assert result.exit_code == 0
    assert FakeKB.reset_called is True
    assert FakeKB.last_init["embedding_model"] == "mxbai-embed-large"
    assert FakeKB.last_init["embedding_dimension"] == 1024


def test_stats_command_prints_unified_sections(monkeypatch):
    """Stats command should honor legacy stats patch points at runtime."""

    class FakeCache:
        created = False

        def __init__(self, *args, **kwargs):
            FakeCache.created = True

        def stats(self):
            return {
                "total_entries": 3,
                "keyword_count": 2,
                "total_size_bytes": 1200,
                "engines": {"google": 2},
                "domains": {"example.com": 2},
            }

    class FakeKB:
        created = False

        def __init__(self, **kwargs):
            FakeKB.created = True

        def stats(self):
            return {
                "total_entries": 4,
                "source_file_count": 2,
                "total_size_bytes": 2400,
                "sources": {"web": 3, "manual": 1},
                "mode": "chroma",
                "embedding_model": "nomic-embed-text",
                "embedding_dimension": 768,
            }

    monkeypatch.setattr("ksearch.cli_system.CacheManager", FakeCache)
    monkeypatch.setattr("ksearch.cli_system.KnowledgeBase", FakeKB)

    result = runner.invoke(app, ["stats"])

    assert result.exit_code == 0
    assert FakeCache.created is True
    assert FakeKB.created is True
    assert "Overview" in _strip_ansi(result.output)
    assert "Cache Stats" in _strip_ansi(result.output)
    assert "kbase stats" in _strip_ansi(result.output)


def test_cli_search_uses_compatibility_searchengine_export():
    from ksearch.search import SearchEngine as SearchEngineCompat
    from ksearch.cli_search import SearchEngine as SearchEngineFromCLI

    assert SearchEngineFromCLI is SearchEngineCompat


def test_cli_package_is_importable():
    from ksearch.cli.search import register_search_command

    assert register_search_command is not None


def test_cli_compat_modules_remain_importable_and_callable():
    from ksearch.cli_kbase import register_kbase_commands
    from ksearch.cli_search import register_search_command
    from ksearch.cli_system import (
        register_config_command,
        register_health_command,
        register_stats_command,
    )

    assert callable(register_search_command)
    assert callable(register_kbase_commands)
    assert callable(register_stats_command)
    assert callable(register_config_command)
    assert callable(register_health_command)
