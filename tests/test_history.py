"""Tests for search history module."""

import json
import os
import tempfile

from ksearch.history import HistoryEntry, SearchHistory


def test_history_add_and_list(tmp_path):
    """Test adding entries and listing them."""
    path = str(tmp_path / "history.json")
    hist = SearchHistory(path=path)

    hist.add("python asyncio", 5, "cards")
    hist.add("rust ownership", 3, "markdown")

    entries = hist.list(limit=10)
    assert len(entries) == 2
    # Most recent first
    assert entries[0].keyword == "rust ownership"
    assert entries[0].result_count == 3
    assert entries[1].keyword == "python asyncio"
    assert entries[1].result_count == 5


def test_history_persistence(tmp_path):
    """Test that history persists across instances."""
    path = str(tmp_path / "history.json")
    hist1 = SearchHistory(path=path)
    hist1.add("test query", 10, "cards")

    hist2 = SearchHistory(path=path)
    entries = hist2.list()
    assert len(entries) == 1
    assert entries[0].keyword == "test query"


def test_history_max_limit(tmp_path):
    """Test that history is capped at MAX_HISTORY."""
    path = str(tmp_path / "history.json")
    hist = SearchHistory(path=path)

    for i in range(105):
        hist.add(f"query {i}", i, "cards")

    assert hist.count == 100
    entries = hist.list(limit=200)
    assert len(entries) == 100
    # Most recent should be "query 104"
    assert entries[0].keyword == "query 104"


def test_history_clear(tmp_path):
    """Test clearing history."""
    path = str(tmp_path / "history.json")
    hist = SearchHistory(path=path)
    hist.add("query", 5, "cards")
    assert hist.count == 1

    hist.clear()
    assert hist.count == 0
    assert hist.list() == []


def test_history_corrupted_file(tmp_path):
    """Test handling of corrupted history file."""
    path = str(tmp_path / "history.json")
    with open(path, "w") as f:
        f.write("not valid json {{{")

    hist = SearchHistory(path=path)
    assert hist.count == 0
    assert hist.list() == []


def test_history_entry_fields():
    """Test HistoryEntry dataclass fields."""
    entry = HistoryEntry(
        keyword="test",
        timestamp=1000.0,
        result_count=5,
        output_format="cards",
    )
    assert entry.keyword == "test"
    assert entry.timestamp == 1000.0
    assert entry.result_count == 5
    assert entry.output_format == "cards"
