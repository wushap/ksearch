"""Tests for iterative_flow/engine module."""

from ksearch.iterative_flow.engine import IterativeSearchEngine


def test_raw_snapshot_slug_from_url():
    """URL input should produce a domain-path slug."""
    slug = IterativeSearchEngine._raw_snapshot_slug("https://docs.python.org/3/tutorial/classes.html")
    assert "docs-python-org" in slug
    assert "tutorial-classes" in slug


def test_raw_snapshot_slug_from_plain_text():
    """Plain text input should produce a lowercase hyphenated slug."""
    slug = IterativeSearchEngine._raw_snapshot_slug("Python Tutorial")
    assert slug == "python-tutorial"


def test_raw_snapshot_slug_collapses_multiple_hyphens():
    """Multiple consecutive special characters should collapse to single hyphen."""
    slug = IterativeSearchEngine._raw_snapshot_slug("a___b   c")
    assert "--" not in slug


def test_raw_snapshot_slug_empty_input():
    """Empty or whitespace-only input should return 'snapshot'."""
    slug = IterativeSearchEngine._raw_snapshot_slug("")
    assert slug == "snapshot"

    slug = IterativeSearchEngine._raw_snapshot_slug("   ")
    assert slug == "snapshot"
