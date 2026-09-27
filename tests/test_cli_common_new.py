"""Tests for new cli_common features: bar_chart, format_stats, VALID_FORMATS."""

from ksearch.cli_common import VALID_FORMATS, bar_chart, format_stats


def test_valid_formats_contains_expected():
    """Test VALID_FORMATS has the expected format names."""
    assert "table" in VALID_FORMATS
    assert "json" in VALID_FORMATS
    assert "yaml" in VALID_FORMATS
    assert "markdown" in VALID_FORMATS
    assert len(VALID_FORMATS) == 4


def test_bar_chart_full():
    """Test bar_chart with full value."""
    result = bar_chart(100, 100, width=10)
    assert result == "█" * 10


def test_bar_chart_empty():
    """Test bar_chart with zero value."""
    result = bar_chart(0, 100, width=10)
    assert result == "░" * 10


def test_bar_chart_half():
    """Test bar_chart with half value."""
    result = bar_chart(50, 100, width=10)
    assert result == "█" * 5 + "░" * 5


def test_bar_chart_zero_max():
    """Test bar_chart with zero max_value."""
    result = bar_chart(10, 0, width=10)
    assert result == "░" * 10


def test_bar_chart_custom_width():
    """Test bar_chart with custom width."""
    result = bar_chart(1, 1, width=5)
    assert result == "█" * 5


def test_format_stats_table():
    """Test format_stats returns a Rich Table for table format."""
    rows = [("Cache entries", "42"), ("kbase entries", "10")]
    table = format_stats(rows, "Overview", "table")
    assert hasattr(table, "add_row")  # Rich Table


def test_format_stats_json():
    """Test format_stats returns JSON string."""
    rows = [("Cache entries", "42"), ("kbase entries", "10")]
    result = format_stats(rows, "Overview", "json")
    import json
    data = json.loads(result)
    assert data["Cache entries"] == "42"
    assert data["kbase entries"] == "10"


def test_format_stats_yaml():
    """Test format_stats returns YAML string."""
    rows = [("Cache entries", "42")]
    result = format_stats(rows, "Overview", "yaml")
    import yaml
    data = yaml.safe_load(result)
    assert data["Cache entries"] == "42"


def test_format_stats_markdown():
    """Test format_stats returns markdown table."""
    rows = [("Cache entries", "42")]
    result = format_stats(rows, "Overview", "markdown")
    assert "## Overview" in result
    assert "| Metric | Value |" in result
    assert "| Cache entries | 42 |" in result


def test_format_stats_unknown_format():
    """Test format_stats falls back to table for unknown format."""
    rows = [("key", "value")]
    table = format_stats(rows, "Test", "unknown")
    assert hasattr(table, "add_row")
