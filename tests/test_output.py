"""Tests for ksearch.output module."""

from rich.console import Console

from ksearch.output import format_cards, format_markdown, format_paths, format_rich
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


def test_format_rich_with_results():
    """Test format_rich renders cards without errors."""
    entries = [
        ResultEntry(
            url="https://example.com/a",
            title="Test Article",
            content="This is a test about python asyncio programming.",
            file_path="/path/to/a.md",
            cached=False,
            source="google",
            cached_date="",
        ),
    ]

    console = Console(file=__import__("io").StringIO(), force_terminal=True)
    format_rich(entries, "python", console)
    output = console.file.getvalue()

    assert "Test Article" in output
    assert "1" in output  # result number


def test_format_rich_empty_results():
    """Test format_rich with no results."""
    console = Console(file=__import__("io").StringIO(), force_terminal=True)
    format_rich([], "nonexistent", console)
    output = console.file.getvalue()

    assert "No results" in output


def test_format_cards_is_alias():
    """Test that format_cards works as alias for format_rich."""
    entries = [
        ResultEntry(
            url="https://example.com/a",
            title="Article A",
            content="Content A",
            file_path="/a.md",
            cached=True,
            source="google",
            cached_date="2026-01-01",
        ),
    ]

    console = Console(file=__import__("io").StringIO(), force_terminal=True)
    format_cards(entries, "test", console)
    output = console.file.getvalue()

    assert "Article A" in output


def test_format_rich_with_cached_badge():
    """Test format_rich shows cached badge for cached entries."""
    entries = [
        ResultEntry(
            url="https://example.com/a",
            title="Cached Article",
            content="Cached content",
            file_path="/a.md",
            cached=True,
            source="google",
            cached_date="2026-01-01",
        ),
    ]

    console = Console(file=__import__("io").StringIO(), force_terminal=True)
    format_rich(entries, "test", console)
    output = console.file.getvalue()

    assert "cached" in output.lower()
