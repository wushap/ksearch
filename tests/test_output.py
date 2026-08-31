"""Tests for ksearch.output module."""

from ksearch.output import format_markdown, format_paths
from ksearch.models import ResultEntry


def test_format_markdown_with_cached_results():
    entries = [
        ResultEntry(
            url="https://example.com/a",
            title="Cached Article",
            content="# Content A\n\nThis is cached.",
            file_path="/path/to/a.md",
            cached=True,
            source="google",
            cached_date="2026-04-21 10:00:00",
        ),
        ResultEntry(
            url="https://example.com/b",
            title="New Article",
            content="# Content B\n\nThis is new.",
            file_path="/path/to/b.md",
            cached=False,
            source="duckduckgo",
            cached_date="",
        ),
    ]

    output = format_markdown(entries, "test keyword")

    assert '# Search Results: "test keyword"' in output
    assert "[cached] Cached Article" in output
    assert "New Article" in output
    assert "Total: 2 results" in output


def test_format_markdown_empty_results():
    output = format_markdown([], "nonexistent")

    assert '# Search Results: "nonexistent"' in output
    assert "No results" in output


def test_format_paths():
    entries = [
        ResultEntry(
            url="https://example.com/a",
            title="A",
            content="",
            file_path="/path/to/a.md",
            cached=True,
            source="google",
            cached_date="",
        ),
        ResultEntry(
            url="https://example.com/b",
            title="B",
            content="",
            file_path="/path/to/b.md",
            cached=False,
            source="duckduckgo",
            cached_date="",
        ),
    ]

    output = format_paths(entries)

    assert "/path/to/a.md" in output
    assert "/path/to/b.md" in output
    assert output.count("\n") == 2


def test_format_paths_empty():
    output = format_paths([])

    assert output == ""


def test_format_markdown_with_iterative_web_result_uses_network_section():
    entries = [
        ResultEntry(
            url="/kbase/path",
            title="kbase Article",
            content="kbase content",
            file_path="/kbase/path",
            cached=True,
            source="kbase",
            cached_date="2026-04-28",
        ),
        ResultEntry(
            url="https://example.com/new",
            title="Expanded Web Article",
            content="Fetched from web",
            file_path="/store/example.md",
            cached=False,
            source="web",
            cached_date="",
        ),
    ]

    output = format_markdown(entries, "iterative example")

    assert "## Cached Results (1)" in output
    assert "## Web Results (1)" in output
    assert "Expanded Web Article" in output
    assert "/store/example.md" in output
