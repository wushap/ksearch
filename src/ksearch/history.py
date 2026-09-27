"""Search history tracking for ksearch."""

from __future__ import annotations

import json
import os
import time
from dataclasses import asdict, dataclass
from pathlib import Path

MAX_HISTORY = 100
DEFAULT_PATH = "~/.ksearch/history.json"


@dataclass
class HistoryEntry:
    """A single search history record."""

    keyword: str
    timestamp: float
    result_count: int
    output_format: str = "cards"


class SearchHistory:
    """Persistent search history stored as JSON."""

    def __init__(self, path: str = DEFAULT_PATH):
        self._path = Path(os.path.expanduser(path))
        self._entries: list[HistoryEntry] = []
        self._load()

    def _load(self) -> None:
        if not self._path.exists():
            self._entries = []
            return
        try:
            with open(self._path, "r", encoding="utf-8") as fh:
                data = json.load(fh)
            self._entries = [HistoryEntry(**item) for item in data]
        except (json.JSONDecodeError, TypeError, KeyError):
            self._entries = []

    def _save(self) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        with open(self._path, "w", encoding="utf-8") as fh:
            json.dump([asdict(e) for e in self._entries], fh, indent=2)

    def add(self, keyword: str, result_count: int, output_format: str = "cards") -> None:
        """Record a search."""
        entry = HistoryEntry(
            keyword=keyword,
            timestamp=time.time(),
            result_count=result_count,
            output_format=output_format,
        )
        self._entries.append(entry)
        # Trim to MAX_HISTORY (keep most recent)
        if len(self._entries) > MAX_HISTORY:
            self._entries = self._entries[-MAX_HISTORY:]
        self._save()

    def list(self, limit: int = 20) -> list[HistoryEntry]:
        """Return the most recent entries."""
        return list(reversed(self._entries[-limit:]))

    def clear(self) -> None:
        """Clear all history."""
        self._entries = []
        self._save()

    @property
    def count(self) -> int:
        return len(self._entries)
