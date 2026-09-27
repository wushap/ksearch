"""Tests for smart error handling, doctor command, did-you-mean, and --examples."""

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


# ─── friendly_error_message ──────────────────────────────────────────


class TestFriendlyErrorMessage:
    """Verify exception-to-suggestion mapping."""

    def test_connection_error(self):
        from ksearch.cli_common import friendly_error_message
        cause, suggestion = friendly_error_message(requests.ConnectionError("refused"))
        assert "Cannot connect" in cause
        assert "docker compose" in suggestion

    def test_timeout(self):
        from ksearch.cli_common import friendly_error_message
        cause, suggestion = friendly_error_message(requests.Timeout("timed out"))
        assert "timed out" in cause
        assert "timeout" in suggestion.lower()

    def test_http_401(self):
        from ksearch.cli_common import friendly_error_message
        resp = MagicMock()
        resp.status_code = 401
        exc = requests.HTTPError(response=resp)
        cause, suggestion = friendly_error_message(exc)
        assert "401" in cause
        assert "API key" in suggestion

    def test_http_500(self):
        from ksearch.cli_common import friendly_error_message
        resp = MagicMock()
        resp.status_code = 500
        exc = requests.HTTPError(response=resp)
        cause, suggestion = friendly_error_message(exc)
        assert "500" in cause
        assert "try again" in suggestion.lower()

    def test_os_error_permission(self):
        from ksearch.cli_common import friendly_error_message
        cause, suggestion = friendly_error_message(PermissionError("Permission denied"))
        assert "Permission denied" in cause
        assert "permissions" in suggestion.lower()

    def test_os_error_no_such_file(self):
        from ksearch.cli_common import friendly_error_message
        cause, suggestion = friendly_error_message(FileNotFoundError("No such file: /tmp/x"))
        assert "not found" in cause.lower()
        assert "initialized" in suggestion.lower()

    def test_json_decode_error(self):
        from ksearch.cli_common import friendly_error_message
        cause, suggestion = friendly_error_message(json.JSONDecodeError("bad", "", 0))
        assert "JSON" in cause
        assert "config --init" in suggestion

    def test_import_error(self):
        from ksearch.cli_common import friendly_error_message
        cause, suggestion = friendly_error_message(ImportError("No module named 'foo'"))
        assert "dependency" in cause.lower()
        assert "uv pip install" in suggestion

    def test_generic_error(self):
        from ksearch.cli_common import friendly_error_message
        cause, suggestion = friendly_error_message(RuntimeError("something broke"))
        assert "something broke" in cause
        assert "verbose" in suggestion.lower()


# ─── format_error / print_error ──────────────────────────────────────


class TestFormatError:
    def test_format_error_with_all_fields(self):
        from ksearch.cli_common import format_error
        result = format_error("Test Title", "detail", "the cause", "fix it")
        assert "Test Title" in result
        assert "detail" in result
        assert "the cause" in result
        assert "fix it" in result

    def test_format_error_without_optional(self):
        from ksearch.cli_common import format_error
        result = format_error("Title", "msg")
        assert "Title" in result
        assert "msg" in result
        assert "Cause" not in result
        assert "Suggestion" not in result


# ─── VALID_FORMATS / format_stats ────────────────────────────────────


class TestFormatStats:
    def test_valid_formats(self):
        from ksearch.cli_common import VALID_FORMATS
        assert "table" in VALID_FORMATS
        assert "json" in VALID_FORMATS
        assert "yaml" in VALID_FORMATS
        assert "markdown" in VALID_FORMATS

    def test_format_stats_json(self):
        from ksearch.cli_common import format_stats
        result = format_stats([("A", "1"), ("B", "2")], "Test", "json")
        parsed = json.loads(result)
        assert parsed["A"] == "1"
        assert parsed["B"] == "2"

    def test_format_stats_markdown(self):
        from ksearch.cli_common import format_stats
        result = format_stats([("A", "1")], "Test", "markdown")
        assert "| A | 1 |" in result
        assert "## Test" in result

    def test_format_stats_yaml(self):
        from ksearch.cli_common import format_stats
        result = format_stats([("A", "1")], "Test", "yaml")
        assert "A: 1" in result
        assert "# Test" in result


# ─── --examples ──────────────────────────────────────────────────────


class TestExamples:
    def test_search_examples(self):
        from ksearch.cli.search import register_search_command
        app = typer.Typer()
        register_search_command(app)
        result = runner.invoke(app, ["--examples"])
        output = _strip_ansi(result.output)
        assert "Examples" in output
        assert "search" in output.lower()

    def test_health_examples(self):
        from ksearch.cli.system import register_health_command
        app = typer.Typer()
        register_health_command(app)
        result = runner.invoke(app, ["--examples"])
        output = _strip_ansi(result.output)
        assert "Examples" in output


# ─── doctor command ──────────────────────────────────────────────────


class TestDoctorCommand:
    def _make_app(self):
        from ksearch.cli.system import register_doctor_command
        app = typer.Typer()
        register_doctor_command(app)
        return app

    @patch("ksearch.configuration.load_config", return_value={})
    @patch("ksearch.configuration.expand_path", return_value="/nonexistent/config.json")
    def test_doctor_no_config(self, mock_expand, mock_load):
        with patch("os.path.isfile", return_value=False):
            app = self._make_app()
            result = runner.invoke(app, [])
        output = _strip_ansi(result.output)
        assert "doctor" in output.lower()

    @patch("ksearch.configuration.load_config", return_value={"searxng_url": "http://localhost:99999"})
    @patch("ksearch.configuration.expand_path", return_value="/tmp/config.json")
    def test_doctor_with_config(self, mock_expand, mock_load):
        with patch("os.path.isfile", return_value=True):
            with patch("os.path.isdir", return_value=False):
                app = self._make_app()
                result = runner.invoke(app, [])
        output = _strip_ansi(result.output)
        assert "doctor" in output.lower()


# ─── did-you-mean ────────────────────────────────────────────────────


class TestDidYouMean:
    def test_unknown_command_suggests_similar(self):
        from ksearch.__main__ import app
        result = runner.invoke(app, ["serch"])
        output = _strip_ansi(result.output)
        assert "Did you mean" in output or "search" in output.lower()

    def test_unknown_command_no_match(self):
        from ksearch.__main__ import app
        result = runner.invoke(app, ["xyznonexistent"])
        assert result.exit_code != 0
