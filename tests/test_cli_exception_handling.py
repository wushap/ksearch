"""Tests for CLI exception handling — specific exception types produce user-friendly output.

Verifies that bare except Exception clauses have proper specific handlers above them:
- requests.RequestException for network errors
- json.JSONDecodeError for JSON parse errors
- OSError for file/IO errors
- Fallback except Exception with logging.exception for unexpected errors
"""

import json
import re
from unittest.mock import MagicMock, patch

import pytest
import requests
import typer
from typer.testing import CliRunner

runner = CliRunner()


def _strip_ansi(text: str) -> str:
    """Strip ANSI escape codes."""
    return re.sub(r"\x1b\[[0-9;]*m", "", text)


def _make_search_app():
    from ksearch.cli.search import register_search_command
    app = typer.Typer()
    register_search_command(app)
    return app


def _make_optimize_app():
    from ksearch.cli.optimize import register_optimize_command
    app = typer.Typer()
    register_optimize_command(app)
    return app


def _make_kbase_app():
    from ksearch.cli.kbase import register_kbase_commands
    app = typer.Typer()
    register_kbase_commands(app)
    return app


def _make_stats_app():
    from ksearch.cli.system import register_stats_command
    app = typer.Typer()
    register_stats_command(app)
    return app


def _make_config_app():
    from ksearch.cli.system import register_config_command
    app = typer.Typer()
    register_config_command(app)
    return app


def _make_health_app():
    from ksearch.cli.system import register_health_command
    app = typer.Typer()
    register_health_command(app)
    return app


# ─── search command ────────────────────────────────────────────────────────


class TestSearchExceptionHandling:
    """Verify search command catches specific exceptions before fallback."""

    BASE_CONFIG = {
        "format": "markdown",
        "timeout": 5,
        "no_cache": False,
        "only_cache": False,
        "searxng_url": "http://localhost:48888",
        "store_dir": "/tmp/store",
        "index_db": "/tmp/index.db",
        "kbase_mode": None,
        "verbose": False,
        "iterative_enabled": False,
        "hybrid_search": False,
        "rerank_enabled": False,
        "kbase_dir": None,
        "qdrant_url": None,
        "embedding_mode": None,
        "embedding_model": None,
        "embedding_dimension": None,
        "ollama_url": None,
        "allow_embedding_fallback": None,
    }

    @patch("ksearch.cli.search.load_config", return_value={})
    @patch("ksearch.cli.search.merge_config")
    def test_search_network_error_shows_friendly_message(self, mock_merge, mock_load):
        mock_merge.return_value = dict(self.BASE_CONFIG)
        with patch("ksearch.cli.search.resolve_search_runtime_config") as mock_resolve:
            mock_resolve.return_value = (dict(self.BASE_CONFIG), [])
            with patch("ksearch.cli.search.CacheManager"):
                # SearXNGClient ctor raises — outside any inner try/except
                with patch(
                    "ksearch.cli.search.SearXNGClient",
                    side_effect=requests.ConnectionError("refused"),
                ):
                    app = _make_search_app()
                    result = runner.invoke(app, ["test query"])

        output = _strip_ansi(result.output)
        assert result.exit_code == 1
        assert "Network error" in output
        assert "Traceback" not in output

    @patch("ksearch.cli.search.load_config", return_value={})
    @patch("ksearch.cli.search.merge_config")
    def test_search_os_error_shows_friendly_message(self, mock_merge, mock_load):
        mock_merge.return_value = dict(self.BASE_CONFIG)
        with patch("ksearch.cli.search.resolve_search_runtime_config") as mock_resolve:
            mock_resolve.return_value = (dict(self.BASE_CONFIG), [])
            # CacheManager ctor raises OSError — outside any inner try/except
            with patch(
                "ksearch.cli.search.CacheManager",
                side_effect=OSError("Permission denied"),
            ):
                app = _make_search_app()
                result = runner.invoke(app, ["test query"])

        output = _strip_ansi(result.output)
        assert result.exit_code == 1
        assert "Storage error" in output
        assert "Traceback" not in output

    @patch("ksearch.cli.search.load_config", return_value={})
    @patch("ksearch.cli.search.merge_config")
    def test_search_unexpected_error_shows_friendly_message(self, mock_merge, mock_load):
        mock_merge.return_value = dict(self.BASE_CONFIG)
        with patch("ksearch.cli.search.resolve_search_runtime_config") as mock_resolve:
            mock_resolve.return_value = (dict(self.BASE_CONFIG), [])
            with patch("ksearch.cli.search.CacheManager"):
                with patch("ksearch.cli.search.SearXNGClient"):
                    # ContentConverter ctor raises TypeError — unexpected
                    # (RuntimeError/ValueError are caught specifically above the fallback)
                    with patch(
                        "ksearch.cli.search.ContentConverter",
                        side_effect=TypeError("Something broke"),
                    ):
                        app = _make_search_app()
                        result = runner.invoke(app, ["test query"])

        output = _strip_ansi(result.output)
        assert result.exit_code == 1
        assert "Unexpected error" in output
        assert "Traceback" not in output


# ─── optimize command ──────────────────────────────────────────────────────


class TestOptimizeExceptionHandling:
    """Verify optimize command catches specific exceptions before fallback."""

    OPT_CONFIG = {
        "optimization_enabled": True,
        "optimization_model": "test-model",
        "optimization_url": "http://localhost:11434",
        "optimization_temperature": 0.3,
        "optimization_api_format": "ollama",
        "optimization_confidence_threshold": 0.8,
        "optimization_max_iterations": 3,
        "searxng_url": "http://localhost:48888",
        "timeout": 5,
        "store_dir": "/tmp/store",
        "index_db": "/tmp/index.db",
        "verbose": False,
    }

    @patch("ksearch.cli.optimize.load_config", return_value={})
    @patch("ksearch.cli.optimize.merge_config")
    def test_optimize_network_error(self, mock_merge, mock_load, tmp_path):
        config = dict(self.OPT_CONFIG)
        mock_merge.return_value = config
        test_file = tmp_path / "test.md"
        test_file.write_text("content")

        with patch("ksearch.cli.optimize.OllamaChatClient") as mock_client_cls:
            mock_client = MagicMock()
            mock_client.health_check.return_value = {
                "server_available": True,
                "model_available": True,
            }
            mock_client_cls.return_value = mock_client
            with patch("ksearch.cli.optimize.QualityEvaluator"):
                with patch("ksearch.cli.optimize.ContentOptimizer") as mock_opt_cls:
                    mock_opt = MagicMock()
                    mock_opt.optimize_content.side_effect = requests.Timeout("timed out")
                    mock_opt_cls.return_value = mock_opt
                    app = _make_optimize_app()
                    result = runner.invoke(
                        app, ["test query", "--file", str(test_file)]
                    )

        output = _strip_ansi(result.output)
        assert result.exit_code == 1
        assert "Network error" in output
        assert "Traceback" not in output

    @patch("ksearch.cli.optimize.load_config", return_value={})
    @patch("ksearch.cli.optimize.merge_config")
    def test_optimize_os_error_on_file_open(self, mock_merge, mock_load, tmp_path):
        """OSError from optimize_content should be caught by the new OSError handler."""
        config = dict(self.OPT_CONFIG)
        mock_merge.return_value = config
        test_file = tmp_path / "test.md"
        test_file.write_text("content")

        with patch("ksearch.cli.optimize.OllamaChatClient") as mock_client_cls:
            mock_client = MagicMock()
            mock_client.health_check.return_value = {
                "server_available": True,
                "model_available": True,
            }
            mock_client_cls.return_value = mock_client
            with patch("ksearch.cli.optimize.QualityEvaluator"):
                with patch("ksearch.cli.optimize.ContentOptimizer") as mock_opt_cls:
                    mock_opt = MagicMock()
                    mock_opt.optimize_content.side_effect = PermissionError("denied")
                    mock_opt_cls.return_value = mock_opt
                    app = _make_optimize_app()
                    result = runner.invoke(
                        app, ["test query", "--file", str(test_file)]
                    )

        output = _strip_ansi(result.output)
        assert result.exit_code == 1
        assert "File error" in output
        assert "Traceback" not in output

    @patch("ksearch.cli.optimize.load_config", return_value={})
    @patch("ksearch.cli.optimize.merge_config")
    def test_optimize_unexpected_error(self, mock_merge, mock_load, tmp_path):
        """Fallback except Exception catches unexpected errors."""
        config = dict(self.OPT_CONFIG)
        mock_merge.return_value = config
        test_file = tmp_path / "test.md"
        test_file.write_text("content")

        with patch("ksearch.cli.optimize.OllamaChatClient") as mock_client_cls:
            mock_client = MagicMock()
            mock_client.health_check.return_value = {
                "server_available": True,
                "model_available": True,
            }
            mock_client_cls.return_value = mock_client
            with patch("ksearch.cli.optimize.QualityEvaluator"):
                with patch("ksearch.cli.optimize.ContentOptimizer") as mock_opt_cls:
                    mock_opt = MagicMock()
                    mock_opt.optimize_content.side_effect = RuntimeError("kaboom")
                    mock_opt_cls.return_value = mock_opt
                    app = _make_optimize_app()
                    result = runner.invoke(
                        app, ["test query", "--file", str(test_file)]
                    )

        output = _strip_ansi(result.output)
        assert result.exit_code == 1
        assert "Unexpected error" in output
        assert "Traceback" not in output


# ─── kbase commands ────────────────────────────────────────────────────────


class TestKbaseExceptionHandling:
    """Verify kbase subcommands catch specific exceptions before fallback."""

    KBASE_CONFIG = {
        "kbase_mode": "chroma",
        "kbase_dir": "/tmp/kbase",
        "qdrant_url": None,
        "embedding_mode": None,
        "embedding_model": None,
        "embedding_dimension": None,
        "ollama_url": None,
        "allow_embedding_fallback": None,
        "verbose": False,
        "kbase_clean_enabled": False,
    }

    @patch("ksearch.cli.kbase.load_config", return_value={})
    @patch("ksearch.cli.kbase.merge_config")
    def test_kbase_ingest_network_error(self, mock_merge, mock_load, tmp_path):
        mock_merge.return_value = dict(self.KBASE_CONFIG)
        with patch("ksearch.cli.kbase.KnowledgeBase") as mock_kb_cls:
            mock_kb = MagicMock()
            mock_kb.ingest_file.side_effect = requests.ConnectionError("refused")
            mock_kb_cls.return_value = mock_kb
            test_file = tmp_path / "test.md"
            test_file.write_text("hello")
            app = _make_kbase_app()
            result = runner.invoke(app, ["ingest", str(test_file)])

        output = _strip_ansi(result.output)
        assert result.exit_code == 1
        assert "Network error" in output
        assert "Traceback" not in output

    @patch("ksearch.cli.kbase.load_config", return_value={})
    @patch("ksearch.cli.kbase.merge_config")
    def test_kbase_query_os_error(self, mock_merge, mock_load):
        mock_merge.return_value = dict(self.KBASE_CONFIG)
        with patch("ksearch.cli.kbase.KnowledgeBase") as mock_kb_cls:
            mock_kb = MagicMock()
            mock_kb.search.side_effect = OSError("disk full")
            mock_kb_cls.return_value = mock_kb
            app = _make_kbase_app()
            result = runner.invoke(app, ["query", "test"])

        output = _strip_ansi(result.output)
        assert result.exit_code == 1
        assert "Storage error" in output or "File error" in output
        assert "Traceback" not in output

    @patch("ksearch.cli.kbase.load_config", return_value={})
    @patch("ksearch.cli.kbase.merge_config")
    def test_kbase_list_unexpected_error(self, mock_merge, mock_load):
        mock_merge.return_value = dict(self.KBASE_CONFIG)
        with patch("ksearch.cli.kbase.KnowledgeBase") as mock_kb_cls:
            mock_kb = MagicMock()
            mock_kb.count.side_effect = ValueError("corrupted index")
            mock_kb_cls.return_value = mock_kb
            app = _make_kbase_app()
            result = runner.invoke(app, ["list"])

        output = _strip_ansi(result.output)
        assert result.exit_code == 1
        assert "Unexpected error" in output
        assert "Traceback" not in output


# ─── system commands ───────────────────────────────────────────────────────


class TestSystemExceptionHandling:
    """Verify system commands catch specific exceptions before fallback."""

    def test_health_network_error(self):
        with patch(
            "ksearch.cli.system.EmbeddingGenerator"
        ) as mock_embed_cls:
            mock_embed = MagicMock()
            mock_embed.health_check.side_effect = requests.ConnectionError("refused")
            mock_embed_cls.return_value = mock_embed
            app = _make_health_app()
            result = runner.invoke(app, [])

        output = _strip_ansi(result.output)
        assert result.exit_code == 1
        assert "Network error" in output
        assert "Traceback" not in output

    def test_health_os_error(self):
        with patch(
            "ksearch.cli.system.EmbeddingGenerator"
        ) as mock_embed_cls:
            mock_embed = MagicMock()
            mock_embed.health_check.side_effect = OSError("permission denied")
            mock_embed_cls.return_value = mock_embed
            app = _make_health_app()
            result = runner.invoke(app, [])

        output = _strip_ansi(result.output)
        assert result.exit_code == 1
        assert "IO error" in output
        assert "Traceback" not in output

    def test_config_json_decode_error(self, tmp_path):
        config_dir = tmp_path / ".ksearch"
        config_dir.mkdir()
        (config_dir / "config.json").write_text("{bad json!!}")

        with patch(
            "ksearch.cli.system.expand_path",
            return_value=str(config_dir / "config.json"),
        ):
            app = _make_config_app()
            result = runner.invoke(app, ["--show"])

        output = _strip_ansi(result.output)
        assert result.exit_code == 1
        assert "not valid JSON" in output or "JSON" in output
        assert "Traceback" not in output

    def test_config_os_error(self):
        with patch(
            "ksearch.cli.system.expand_path",
            return_value="/nonexistent/dir/config.json",
        ):
            with patch(
                "ksearch.cli.system.load_config",
                side_effect=OSError("no such file"),
            ):
                app = _make_config_app()
                result = runner.invoke(app, ["--show"])

        output = _strip_ansi(result.output)
        assert result.exit_code == 1
        assert "File error" in output
        assert "Traceback" not in output

    def test_stats_unexpected_error(self):
        with patch(
            "ksearch.cli.system.CacheManager"
        ) as mock_cache_cls:
            mock_cache = MagicMock()
            mock_cache.stats.side_effect = RuntimeError("corrupted")
            mock_cache_cls.return_value = mock_cache
            app = _make_stats_app()
            result = runner.invoke(app, [])

        output = _strip_ansi(result.output)
        assert result.exit_code == 1
        assert "Failed to retrieve stats" in output or "Unexpected error" in output
        assert "Traceback" not in output
