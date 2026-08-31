"""Tests for citation reference mapping in optimized search results."""

import pytest

from ksearch.content_optimization.optimizer import ContentOptimizer
from ksearch.content_optimization.optimizer import _append_references
from ksearch.content_optimization.prompts import format_synthesis_prompt
from ksearch.models import QualityAssessment, ResultEntry
from unittest.mock import MagicMock


# ---------------------------------------------------------------------------
# _append_references unit tests
# ---------------------------------------------------------------------------


class TestAppendReferences:
    """Verify [N] marker extraction and References block generation."""

    def test_single_citation(self):
        raw = "Python is popular [1] for web development."
        source_map = {1: "https://python.org"}
        result = _append_references(raw, source_map)
        assert "## References" in result
        assert "[1]: https://python.org" in result

    def test_multiple_citations_in_order(self):
        raw = "Both [2] and [1] are useful frameworks."
        source_map = {1: "https://flask.com", "2": "https://django.com"}
        # Note: source_map keys are int in practice
        source_map = {1: "https://flask.com", 2: "https://django.com"}
        result = _append_references(raw, source_map)
        # References should be sorted by index
        lines = result.split("\n")
        ref_lines = [l for l in lines if l.startswith("[")]
        assert ref_lines[0] == "[1]: https://flask.com"
        assert ref_lines[1] == "[2]: https://django.com"

    def test_no_citations_returns_unchanged(self):
        raw = "No citations here."
        source_map = {1: "https://example.com"}
        result = _append_references(raw, source_map)
        assert result == "No citations here."

    def test_empty_source_map_returns_unchanged(self):
        raw = "Some text [1] with a marker."
        result = _append_references(raw, {})
        assert result == raw

    def test_citation_not_in_source_map_ignored(self):
        raw = "Reference [5] is valid but [99] is not."
        source_map = {5: "https://valid.com"}
        result = _append_references(raw, source_map)
        assert "[5]: https://valid.com" in result
        assert "[99]" not in result.split("## References")[-1]

    def test_duplicate_markers_deduplicated(self):
        raw = "Python [1] is great. Python [1] is versatile."
        source_map = {1: "https://python.org"}
        result = _append_references(raw, source_map)
        # Should only appear once in references
        assert result.count("[1]: https://python.org") == 1

    def test_mixed_valid_and_invalid_markers(self):
        raw = "Good [1] and bad [abc] and good [2]."
        source_map = {1: "https://a.com", 2: "https://b.com"}
        result = _append_references(raw, source_map)
        assert "[1]: https://a.com" in result
        assert "[2]: https://b.com" in result
        # [abc] is not a digit, so it's filtered out naturally
        assert "[abc]" in raw  # stays in body text, just not in refs

    def test_preserves_original_text(self):
        raw = "Key finding from [1] supports this claim."
        source_map = {1: "https://source.com"}
        result = _append_references(raw, source_map)
        assert result.startswith(raw.strip())

    def test_references_section_format(self):
        raw = "Statement [1] and another [2]."
        source_map = {1: "https://first.com", 2: "https://second.com"}
        result = _append_references(raw, source_map)
        assert result.endswith("\n")
        assert "## References" in result
        # Each reference on its own line
        ref_block = result.split("## References")[1]
        assert "[1]: https://first.com" in ref_block
        assert "[2]: https://second.com" in ref_block

    def test_large_source_map(self):
        source_map = {i: f"https://source{i}.com" for i in range(1, 11)}
        raw = "All ten sources [1][2][3][4][5][6][7][8][9][10] cited."
        result = _append_references(raw, source_map)
        for i in range(1, 11):
            assert f"[{i}]: https://source{i}.com" in result


# ---------------------------------------------------------------------------
# format_synthesis_prompt citation block tests
# ---------------------------------------------------------------------------


class TestSynthesisPromptCitations:
    """Verify the prompt instructs the LLM to use [N] markers."""

    def test_prompt_includes_source_list(self):
        source_map = {1: "https://a.com", 2: "https://b.com"}
        system, user = format_synthesis_prompt("test query", "content", source_map)
        assert "[1]: https://a.com" in user
        assert "[2]: https://b.com" in user

    def test_prompt_instructs_inline_citations(self):
        source_map = {1: "https://a.com"}
        _, user = format_synthesis_prompt("q", "c", source_map)
        assert "inline citation marker [N]" in user

    def test_prompt_without_source_map_omits_citations(self):
        system, user = format_synthesis_prompt("q", "c", source_map=None)
        assert "Source List" not in user
        assert "citation marker" not in user

    def test_prompt_example_shows_bracket_notation(self):
        source_map = {1: "https://a.com"}
        _, user = format_synthesis_prompt("q", "c", source_map)
        assert "[1][2]" in user  # example uses bracket notation


# ---------------------------------------------------------------------------
# Integration: ContentOptimizer._synthesize end-to-end
# ---------------------------------------------------------------------------


class TestSynthesizeWithCitations:
    """Integration test: _synthesize chains LLM output through _append_references."""

    def test_synthesize_appends_references_from_llm_output(self):
        mock_evaluator = MagicMock()
        mock_client = MagicMock()
        # LLM returns text with [1] markers
        mock_client.chat.return_value = "Python [1] is widely used for AI [2]."
        config = {"optimization_max_iterations": 1, "optimization_max_time_seconds": 120}
        optimizer = ContentOptimizer(mock_evaluator, mock_client, config)

        source_map = {1: "https://python.org", 2: "https://ai.org"}
        result = optimizer._synthesize("test query", "raw content", source_map)

        assert "Python [1]" in result
        assert "AI [2]" in result
        assert "## References" in result
        assert "[1]: https://python.org" in result
        assert "[2]: https://ai.org" in result

    def test_synthesize_without_source_map(self):
        mock_evaluator = MagicMock()
        mock_client = MagicMock()
        mock_client.chat.return_value = "Plain text without citations."
        config = {"optimization_max_iterations": 1, "optimization_max_time_seconds": 120}
        optimizer = ContentOptimizer(mock_evaluator, mock_client, config)

        result = optimizer._synthesize("query", "content", source_map={})
        assert result == "Plain text without citations."
        assert "## References" not in result


# ---------------------------------------------------------------------------
# Aggregate content builds correct source_map
# ---------------------------------------------------------------------------


class TestAggregateContentSourceMap:
    """Verify _aggregate_content builds the correct [N] -> URL mapping."""

    def _make_entry(self, url: str, title: str = "T", content: str = "C"):
        return ResultEntry(
            url=url, title=title, content=content,
            file_path="/tmp/t.md", cached=False, source="web", cached_date="",
        )

    def test_single_url_single_index(self):
        mock_evaluator = MagicMock()
        mock_client = MagicMock()
        config = {"optimization_max_iterations": 1, "optimization_max_time_seconds": 120}
        optimizer = ContentOptimizer(mock_evaluator, mock_client, config)

        results = [self._make_entry("https://a.com")]
        _, source_map = optimizer._aggregate_content(results)
        assert source_map == {1: "https://a.com"}

    def test_multiple_distinct_urls(self):
        mock_evaluator = MagicMock()
        mock_client = MagicMock()
        config = {"optimization_max_iterations": 1, "optimization_max_time_seconds": 120}
        optimizer = ContentOptimizer(mock_evaluator, mock_client, config)

        results = [
            self._make_entry("https://a.com"),
            self._make_entry("https://b.com"),
            self._make_entry("https://c.com"),
        ]
        _, source_map = optimizer._aggregate_content(results)
        assert source_map == {1: "https://a.com", 2: "https://b.com", 3: "https://c.com"}

    def test_duplicate_urls_get_single_index(self):
        mock_evaluator = MagicMock()
        mock_client = MagicMock()
        config = {"optimization_max_iterations": 1, "optimization_max_time_seconds": 120}
        optimizer = ContentOptimizer(mock_evaluator, mock_client, config)

        results = [
            self._make_entry("https://a.com", title="First"),
            self._make_entry("https://a.com", title="Second"),
        ]
        _, source_map = optimizer._aggregate_content(results)
        assert source_map == {1: "https://a.com"}

    def test_aggregated_content_contains_markers(self):
        mock_evaluator = MagicMock()
        mock_client = MagicMock()
        config = {"optimization_max_iterations": 1, "optimization_max_time_seconds": 120}
        optimizer = ContentOptimizer(mock_evaluator, mock_client, config)

        results = [
            self._make_entry("https://a.com", title="Alpha"),
            self._make_entry("https://b.com", title="Beta"),
        ]
        aggregated, _ = optimizer._aggregate_content(results)
        assert "[1]" in aggregated
        assert "[2]" in aggregated
