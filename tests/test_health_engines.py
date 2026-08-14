"""Tests for ksearch health --engines command and check_engine_health helper."""

import json
from io import StringIO
from unittest.mock import Mock, patch

import pytest

from ksearch.web.search_client import check_engine_health


# ── check_engine_health unit tests ──────────────────────────────────────────


def test_check_engine_health_parses_up_engines():
    mock_resp = Mock()
    mock_resp.raise_for_status = Mock()
    mock_resp.json.return_value = {
        "results": [
            {"engines": ["google", "bing"], "url": "https://example.com"},
            {"engines": ["duckduckgo"], "url": "https://other.com"},
        ],
        "unresponsive_engines": [],
    }
    with patch("ksearch.web.search_client.requests.get", return_value=mock_resp):
        result = check_engine_health("http://localhost:48888")

    assert result["google"]["status"] == "up"
    assert result["bing"]["status"] == "up"
    assert result["duckduckgo"]["status"] == "up"
    assert all(v["response_ms"] >= 0 for v in result.values())


def test_check_engine_health_parses_down_engines():
    mock_resp = Mock()
    mock_resp.raise_for_status = Mock()
    mock_resp.json.return_value = {
        "results": [{"engines": ["google"], "url": "https://example.com"}],
        "unresponsive_engines": [["wikipedia", "timeout"]],
    }
    with patch("ksearch.web.search_client.requests.get", return_value=mock_resp):
        result = check_engine_health("http://localhost:48888")

    assert result["google"]["status"] == "up"
    assert result["wikipedia"]["status"] == "down"
    assert result["wikipedia"]["response_ms"] == 0


def test_check_engine_health_handles_string_unresponsive_entries():
    mock_resp = Mock()
    mock_resp.raise_for_status = Mock()
    mock_resp.json.return_value = {
        "results": [],
        "unresponsive_engines": ["some_engine"],
    }
    with patch("ksearch.web.search_client.requests.get", return_value=mock_resp):
        result = check_engine_health("http://localhost:48888")

    assert result["some_engine"]["status"] == "down"


def test_check_engine_health_returns_error_on_exception():
    with patch(
        "ksearch.web.search_client.requests.get",
        side_effect=ConnectionError("refused"),
    ):
        result = check_engine_health("http://localhost:48888")

    assert "_error" in result
    assert "refused" in result["_error"]["message"]


def test_check_engine_health_sends_api_key():
    mock_resp = Mock()
    mock_resp.raise_for_status = Mock()
    mock_resp.json.return_value = {"results": [], "unresponsive_engines": []}

    with patch("ksearch.web.search_client.requests.get", return_value=mock_resp) as mock_get:
        check_engine_health("http://localhost:48888", api_key="secret123")

    call_kwargs = mock_get.call_args
    assert call_kwargs[1]["headers"]["X-API-Key"] == "secret123"


def test_check_engine_health_deduplicates_engines():
    """An engine appearing in multiple results should only appear once."""
    mock_resp = Mock()
    mock_resp.raise_for_status = Mock()
    mock_resp.json.return_value = {
        "results": [
            {"engines": ["google"], "url": "https://a.com"},
            {"engines": ["google"], "url": "https://b.com"},
        ],
        "unresponsive_engines": [],
    }
    with patch("ksearch.web.search_client.requests.get", return_value=mock_resp):
        result = check_engine_health("http://localhost:48888")

    assert len(result) == 1
    assert result["google"]["status"] == "up"


def test_check_engine_health_string_engines_field():
    """SearXNG may return engines as a string instead of list."""
    mock_resp = Mock()
    mock_resp.raise_for_status = Mock()
    mock_resp.json.return_value = {
        "results": [{"engines": "google", "url": "https://a.com"}],
        "unresponsive_engines": [],
    }
    with patch("ksearch.web.search_client.requests.get", return_value=mock_resp):
        result = check_engine_health("http://localhost:48888")

    assert result["google"]["status"] == "up"


# ── CLI integration tests ───────────────────────────────────────────────────


def _invoke_health_cli(args: list[str]):
    """Run ksearch health via Typer test runner."""
    from typer.testing import CliRunner
    from ksearch.__main__ import app

    runner = CliRunner()
    return runner.invoke(app, ["health"] + args)


def _mock_engine_response():
    mock_resp = Mock()
    mock_resp.raise_for_status = Mock()
    mock_resp.json.return_value = {
        "results": [
            {"engines": ["google", "bing"], "url": "https://example.com"},
        ],
        "unresponsive_engines": [["wikipedia", "timeout"]],
    }
    return mock_resp


def test_health_engines_table_format():
    with patch("ksearch.web.search_client.requests.get", return_value=_mock_engine_response()):
        result = _invoke_health_cli(["--engines", "--searxng-url", "http://localhost:48888"])

    assert result.exit_code == 0
    assert "google" in result.output
    assert "bing" in result.output
    assert "wikipedia" in result.output
    assert "up" in result.output
    assert "down" in result.output


def test_health_engines_json_format():
    with patch("ksearch.web.search_client.requests.get", return_value=_mock_engine_response()):
        result = _invoke_health_cli(["--engines", "--format", "json", "--searxng-url", "http://localhost:48888"])

    assert result.exit_code == 0
    assert '"google"' in result.output or "google" in result.output
    assert "up" in result.output


def test_health_engines_markdown_format():
    with patch("ksearch.web.search_client.requests.get", return_value=_mock_engine_response()):
        result = _invoke_health_cli(["--engines", "--format", "markdown", "--searxng-url", "http://localhost:48888"])

    assert result.exit_code == 0
    assert "| Engine |" in result.output
    assert "| google |" in result.output
    assert "| wikipedia |" in result.output


def test_health_engines_error():
    with patch(
        "ksearch.web.search_client.requests.get",
        side_effect=ConnectionError("connection refused"),
    ):
        result = _invoke_health_cli(["--engines", "--searxng-url", "http://localhost:48888"])

    assert result.exit_code == 1
    assert "Error" in result.output


def test_health_engines_empty_response():
    mock_resp = Mock()
    mock_resp.raise_for_status = Mock()
    mock_resp.json.return_value = {"results": [], "unresponsive_engines": []}

    with patch("ksearch.web.search_client.requests.get", return_value=mock_resp):
        result = _invoke_health_cli(["--engines", "--searxng-url", "http://localhost:48888"])

    assert result.exit_code == 0
    assert "No engines found" in result.output


# ── _format_engine_results tests ────────────────────────────────────────────


def test_format_engine_results_json():
    from ksearch.cli.system import _format_engine_results

    engines = {"google": {"status": "up", "response_ms": 150}}
    result = _format_engine_results(engines, "json")
    parsed = json.loads(result)
    assert parsed["google"]["status"] == "up"


def test_format_engine_results_markdown():
    from ksearch.cli.system import _format_engine_results

    engines = {"google": {"status": "up", "response_ms": 150}, "wiki": {"status": "down", "response_ms": 0}}
    result = _format_engine_results(engines, "markdown")
    assert "| google |" in result
    assert "| wiki |" in result
    assert "150" in result
    assert "N/A" in result


def test_format_engine_results_table():
    from ksearch.cli.system import _format_engine_results

    engines = {"google": {"status": "up", "response_ms": 150}}
    result = _format_engine_results(engines, "table")
    assert "google" in result
    assert "150" in result
