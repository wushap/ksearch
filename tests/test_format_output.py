"""Tests for --format output: table, json, yaml, markdown."""

import json
from unittest.mock import Mock

import pytest

try:
    import yaml as _yaml
except ImportError:
    _yaml = None

from ksearch.cli_common import (
    format_entries,
    format_kbase_results,
    format_stats,
)
from ksearch.models import ResultEntry


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_entry(url="https://example.com", title="Example", content="Some content",
                file_path="/tmp/example.md", cached=False, source="web", cached_date=""):
    return ResultEntry(
        url=url, title=title, content=content,
        file_path=file_path, cached=cached, source=source, cached_date=cached_date,
    )


def _make_kbase_result(id="chunk-1", title="Doc", source="local",
                       file_path="/tmp/doc.md", score=0.95, content="Content text"):
    r = Mock()
    r.id = id
    r.title = title
    r.source = source
    r.file_path = file_path
    r.score = score
    r.content = content
    return r


SAMPLE_ENTRIES = [
    _make_entry(title="Python Guide", url="https://python.org", source="web"),
    _make_entry(title="Docker Docs", url="https://docker.com", source="cache",
                cached=True, cached_date="2026-05-01"),
]

SAMPLE_KBASE_RESULTS = [
    _make_kbase_result(id="c1", title="ML Basics", score=0.92, file_path="/kb/ml.md"),
    _make_kbase_result(id="c2", title="Docker Tips", score=0.85, file_path="/kb/docker.md"),
]

SAMPLE_STATS = [
    ("Total entries", "42"),
    ("Mode", "chroma"),
    ("Directory", "~/.ksearch/kbase"),
]


# ---------------------------------------------------------------------------
# format_entries — JSON
# ---------------------------------------------------------------------------

class TestFormatEntriesJSON:
    def test_returns_valid_json(self):
        output = format_entries(SAMPLE_ENTRIES, "json")
        data = json.loads(output)
        assert isinstance(data, list)
        assert len(data) == 2

    def test_json_contains_expected_keys(self):
        output = format_entries(SAMPLE_ENTRIES, "json")
        data = json.loads(output)
        for key in ("url", "title", "content", "file_path", "cached", "source", "cached_date"):
            assert key in data[0]

    def test_json_preserves_values(self):
        output = format_entries(SAMPLE_ENTRIES, "json")
        data = json.loads(output)
        assert data[0]["title"] == "Python Guide"
        assert data[0]["url"] == "https://python.org"
        assert data[1]["cached"] is True

    def test_json_uses_indent_2(self):
        output = format_entries(SAMPLE_ENTRIES, "json")
        assert "\n  " in output  # indent=2 produces two-space indented lines

    def test_json_empty_list(self):
        output = format_entries([], "json")
        assert json.loads(output) == []


# ---------------------------------------------------------------------------
# format_entries — YAML
# ---------------------------------------------------------------------------

@pytest.mark.skipif(_yaml is None, reason="PyYAML not installed")
class TestFormatEntriesYAML:
    def test_returns_valid_yaml(self):
        output = format_entries(SAMPLE_ENTRIES, "yaml")
        data = _yaml.safe_load(output)
        assert isinstance(data, list)
        assert len(data) == 2

    def test_yaml_preserves_values(self):
        output = format_entries(SAMPLE_ENTRIES, "yaml")
        data = _yaml.safe_load(output)
        assert data[0]["title"] == "Python Guide"
        assert data[1]["cached"] is True

    def test_yaml_empty_list(self):
        output = format_entries([], "yaml")
        data = _yaml.safe_load(output)
        assert data == []


# ---------------------------------------------------------------------------
# format_entries — Markdown
# ---------------------------------------------------------------------------

class TestFormatEntriesMarkdown:
    def test_returns_string(self):
        output = format_entries(SAMPLE_ENTRIES, "markdown", keyword="test")
        assert isinstance(output, str)

    def test_contains_entries(self):
        output = format_entries(SAMPLE_ENTRIES, "markdown", keyword="test")
        # The output should mention the titles or URLs
        assert "Python Guide" in output or "python.org" in output


# ---------------------------------------------------------------------------
# format_entries — table (default)
# ---------------------------------------------------------------------------

class TestFormatEntriesTable:
    def test_returns_string(self):
        output = format_entries(SAMPLE_ENTRIES, "table")
        assert isinstance(output, str)

    def test_contains_result_count(self):
        output = format_entries(SAMPLE_ENTRIES, "table")
        assert "2" in output  # result count in title

    def test_contains_titles(self):
        output = format_entries(SAMPLE_ENTRIES, "table")
        assert "Python Guide" in output
        assert "Docker Docs" in output

    def test_empty_list(self):
        output = format_entries([], "table")
        assert "0" in output


# ---------------------------------------------------------------------------
# format_kbase_results — JSON
# ---------------------------------------------------------------------------

class TestFormatKbaseResultsJSON:
    def test_returns_valid_json(self):
        output = format_kbase_results(SAMPLE_KBASE_RESULTS, "json")
        data = json.loads(output)
        assert isinstance(data, list)
        assert len(data) == 2

    def test_json_contains_expected_keys(self):
        output = format_kbase_results(SAMPLE_KBASE_RESULTS, "json")
        data = json.loads(output)
        for key in ("id", "title", "source", "file_path", "score", "content"):
            assert key in data[0]

    def test_json_score_is_rounded(self):
        output = format_kbase_results(SAMPLE_KBASE_RESULTS, "json")
        data = json.loads(output)
        assert data[0]["score"] == 0.92
        assert data[1]["score"] == 0.85

    def test_json_uses_indent_2(self):
        output = format_kbase_results(SAMPLE_KBASE_RESULTS, "json")
        assert "\n  " in output

    def test_json_empty_list(self):
        output = format_kbase_results([], "json")
        assert json.loads(output) == []


# ---------------------------------------------------------------------------
# format_kbase_results — YAML
# ---------------------------------------------------------------------------

@pytest.mark.skipif(_yaml is None, reason="PyYAML not installed")
class TestFormatKbaseResultsYAML:
    def test_returns_valid_yaml(self):
        output = format_kbase_results(SAMPLE_KBASE_RESULTS, "yaml")
        data = _yaml.safe_load(output)
        assert isinstance(data, list)
        assert len(data) == 2

    def test_yaml_preserves_values(self):
        output = format_kbase_results(SAMPLE_KBASE_RESULTS, "yaml")
        data = _yaml.safe_load(output)
        assert data[0]["title"] == "ML Basics"
        assert data[0]["score"] == 0.92


# ---------------------------------------------------------------------------
# format_kbase_results — Markdown
# ---------------------------------------------------------------------------

class TestFormatKbaseResultsMarkdown:
    def test_returns_markdown_table(self):
        output = format_kbase_results(SAMPLE_KBASE_RESULTS, "markdown")
        assert isinstance(output, str)
        # Markdown table should have pipe characters
        assert "|" in output
        # Should have header row
        assert "Title" in output
        assert "Score" in output

    def test_markdown_contains_data(self):
        output = format_kbase_results(SAMPLE_KBASE_RESULTS, "markdown")
        assert "ML Basics" in output
        assert "Docker Tips" in output

    def test_markdown_empty_list(self):
        output = format_kbase_results([], "markdown")
        # Should still have header
        assert "Title" in output


# ---------------------------------------------------------------------------
# format_kbase_results — table (default)
# ---------------------------------------------------------------------------

class TestFormatKbaseResultsTable:
    def test_returns_string(self):
        output = format_kbase_results(SAMPLE_KBASE_RESULTS, "table")
        assert isinstance(output, str)

    def test_contains_result_count(self):
        output = format_kbase_results(SAMPLE_KBASE_RESULTS, "table")
        assert "2" in output

    def test_contains_titles(self):
        output = format_kbase_results(SAMPLE_KBASE_RESULTS, "table")
        assert "ML Basics" in output
        assert "Docker Tips" in output


# ---------------------------------------------------------------------------
# format_stats — JSON
# ---------------------------------------------------------------------------

class TestFormatStatsJSON:
    def test_returns_valid_json(self):
        output = format_stats(SAMPLE_STATS, "kbase stats", "json")
        data = json.loads(output)
        assert isinstance(data, dict)

    def test_json_contains_all_keys(self):
        output = format_stats(SAMPLE_STATS, "kbase stats", "json")
        data = json.loads(output)
        assert data["Total entries"] == "42"
        assert data["Mode"] == "chroma"
        assert data["Directory"] == "~/.ksearch/kbase"

    def test_json_uses_indent_2(self):
        output = format_stats(SAMPLE_STATS, "kbase stats", "json")
        assert "\n  " in output

    def test_json_empty_rows(self):
        output = format_stats([], "empty", "json")
        assert json.loads(output) == {}


# ---------------------------------------------------------------------------
# format_stats — YAML
# ---------------------------------------------------------------------------

@pytest.mark.skipif(_yaml is None, reason="PyYAML not installed")
class TestFormatStatsYAML:
    def test_returns_valid_yaml(self):
        output = format_stats(SAMPLE_STATS, "kbase stats", "yaml")
        data = _yaml.safe_load(output)
        assert isinstance(data, dict)

    def test_yaml_contains_all_keys(self):
        output = format_stats(SAMPLE_STATS, "kbase stats", "yaml")
        data = _yaml.safe_load(output)
        assert data["Total entries"] == "42"
        assert data["Mode"] == "chroma"


# ---------------------------------------------------------------------------
# format_stats — Markdown
# ---------------------------------------------------------------------------

class TestFormatStatsMarkdown:
    def test_returns_markdown_table(self):
        output = format_stats(SAMPLE_STATS, "kbase stats", "markdown")
        assert isinstance(output, str)
        assert "|" in output
        assert "Metric" in output
        assert "Value" in output

    def test_markdown_contains_data(self):
        output = format_stats(SAMPLE_STATS, "kbase stats", "markdown")
        assert "42" in output
        assert "chroma" in output

    def test_markdown_empty_rows(self):
        output = format_stats([], "empty", "markdown")
        # Should still have header
        assert "Metric" in output


# ---------------------------------------------------------------------------
# format_stats — table (default)
# ---------------------------------------------------------------------------

class TestFormatStatsTable:
    def test_returns_rich_table(self):
        from rich.table import Table
        output = format_stats(SAMPLE_STATS, "kbase stats", "table")
        assert isinstance(output, Table)

    def test_contains_title(self):
        from rich.table import Table
        output = format_stats(SAMPLE_STATS, "kbase stats", "table")
        assert output.title == "kbase stats"

    def test_contains_data(self):
        """Table rows should contain the values."""
        from rich.table import Table
        output = format_stats(SAMPLE_STATS, "kbase stats", "table")
        # Render to string to check content
        from io import StringIO
        from rich.console import Console
        buf = StringIO()
        Console(file=buf, force_terminal=False).print(output)
        rendered = buf.getvalue()
        assert "42" in rendered
        assert "chroma" in rendered
