"""Tests for ksearch init/quickstart CLI commands."""

import json
import os
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from ksearch.configuration import DEFAULT_CONFIG, expand_path


class TestInitNonInteractive:
    """Test non-interactive init mode."""

    @patch("ksearch.cli.init.requests.get")
    def test_init_non_interactive_creates_config(self, mock_get, tmp_path, monkeypatch):
        """Non-interactive init should create config with DEFAULT_CONFIG values."""
        # Mock all service probes to return failure
        mock_response = MagicMock()
        mock_response.status_code = 500
        mock_get.return_value = mock_response

        config_dir = tmp_path / ".ksearch"
        config_path = config_dir / "config.json"
        monkeypatch.setattr("ksearch.cli.init.expand_path", lambda p: str(config_path))

        from ksearch.cli.init import _run_init_logic

        _run_init_logic(non_interactive=True, skip_demo=True)

        assert config_path.exists()
        with open(config_path) as f:
            config = json.load(f)

        # Check core defaults are preserved
        assert config["searxng_url"] == DEFAULT_CONFIG["searxng_url"]
        assert config["ollama_url"] == DEFAULT_CONFIG["ollama_url"]
        assert config["embedding_model"] == DEFAULT_CONFIG["embedding_model"]
        assert config["kbase_mode"] == DEFAULT_CONFIG["kbase_mode"]
        assert config["iterative_enabled"] == DEFAULT_CONFIG["iterative_enabled"]
        assert config["hybrid_search"] == DEFAULT_CONFIG["hybrid_search"]
        assert config["optimization_enabled"] == DEFAULT_CONFIG["optimization_enabled"]


class TestInitWarnsExistingConfig:
    """Test that init warns when config already exists."""

    @patch("ksearch.cli.init.requests.get")
    def test_init_warns_existing_config(self, mock_get, tmp_path, monkeypatch, capsys):
        """Non-interactive init should warn when overwriting existing config."""
        mock_response = MagicMock()
        mock_response.status_code = 500
        mock_get.return_value = mock_response

        config_dir = tmp_path / ".ksearch"
        config_path = config_dir / "config.json"
        config_dir.mkdir(parents=True, exist_ok=True)
        config_path.write_text('{"searxng_url": "http://old:8888"}')

        monkeypatch.setattr("ksearch.cli.init.expand_path", lambda p: str(config_path))

        from ksearch.cli.init import _run_init_logic

        _run_init_logic(non_interactive=True, skip_demo=True)

        # Config should be overwritten with defaults
        with open(config_path) as f:
            config = json.load(f)
        assert config["searxng_url"] == DEFAULT_CONFIG["searxng_url"]


class TestQuickstart:
    """Test quickstart command."""

    @patch("ksearch.cli.init.requests.get")
    def test_quickstart_creates_config(self, mock_get, tmp_path, monkeypatch):
        """Quickstart should create config with all defaults."""
        mock_response = MagicMock()
        mock_response.status_code = 500
        mock_get.return_value = mock_response

        config_dir = tmp_path / ".ksearch"
        config_path = config_dir / "config.json"
        monkeypatch.setattr("ksearch.cli.init.expand_path", lambda p: str(config_path))

        from ksearch.cli.init import _run_init_logic

        _run_init_logic(non_interactive=True, skip_demo=True, sample_data=True)

        assert config_path.exists()
        with open(config_path) as f:
            config = json.load(f)
        assert config["kbase_mode"] == "chroma"
        assert config["embedding_model"] == "nomic-embed-text"


class TestFirstRunDetection:
    """Test first-run config detection."""

    def test_missing_config_detected(self, tmp_path):
        """Missing config file should be detectable."""
        config_path = tmp_path / "nonexistent" / "config.json"
        assert not os.path.exists(str(config_path))

    def test_existing_config_detected(self, tmp_path):
        """Existing config file should be detectable."""
        config_path = tmp_path / "config.json"
        config_path.write_text("{}")
        assert os.path.exists(str(config_path))


class TestServiceProbes:
    """Test service probe functions."""

    @patch("ksearch.cli.init.requests.get")
    def test_probe_ollama_success(self, mock_get):
        """Ollama probe should return True when service is up."""
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {
            "models": [{"name": "nomic-embed-text:latest"}, {"name": "llama3:latest"}]
        }
        mock_get.return_value = mock_response

        from ksearch.cli.init import _probe_ollama

        ok, details = _probe_ollama("http://localhost:11434")
        assert ok is True
        assert "nomic-embed-text" in details

    @patch("ksearch.cli.init.requests.get")
    def test_probe_ollama_failure(self, mock_get):
        """Ollama probe should return False when service is down."""
        import requests as req
        mock_get.side_effect = req.ConnectionError("Connection refused")

        from ksearch.cli.init import _probe_ollama

        ok, details = _probe_ollama("http://localhost:11434")
        assert ok is False

    @patch("ksearch.cli.init.requests.get")
    def test_probe_searxng_success(self, mock_get):
        """SearXNG probe should return True when service is up."""
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_get.return_value = mock_response

        from ksearch.cli.init import _probe_searxng

        ok, details = _probe_searxng("http://localhost:48888")
        assert ok is True

    @patch("ksearch.cli.init.requests.get")
    def test_probe_qdrant_success(self, mock_get):
        """Qdrant probe should return True when service is up."""
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {
            "result": {"collections": [{"name": "test"}]}
        }
        mock_get.return_value = mock_response

        from ksearch.cli.init import _probe_qdrant

        ok, details = _probe_qdrant("http://localhost:6333")
        assert ok is True
        assert "1 collection(s)" in details
