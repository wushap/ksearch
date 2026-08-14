"""Comprehensive tests for searching/query_parser.py."""

from unittest.mock import Mock

from ksearch.searching.query_parser import (
    ParsedQuery,
    filter_results,
    matches_filetype_filter,
    matches_title_filter,
    parse_query,
)


def test_parse_query_empty():
    result = parse_query("")
    assert result.terms == []
    assert not result.has_operators


def test_parse_query_whitespace_only():
    result = parse_query("   ")
    assert result.terms == []


def test_parse_query_plain_terms():
    result = parse_query("python tutorial")
    assert result.terms == ["python", "tutorial"]
    assert not result.has_operators


def test_parse_query_site_operator():
    result = parse_query("site:github.com python async")
    assert result.site_filter == "github.com"
    assert "python" in result.terms
    assert "async" in result.terms
    assert result.has_operators


def test_parse_query_filetype_operator():
    result = parse_query("filetype:pdf machine learning")
    assert result.filetype_filter == "pdf"
    assert "machine" in result.terms
    assert "learning" in result.terms


def test_parse_query_intitle_operator():
    result = parse_query("intitle:react hooks")
    assert result.intitle_filter == "react"
    assert "hooks" in result.terms


def test_parse_query_quoted_phrase():
    result = parse_query('"exact phrase" search')
    assert result.exact_phrases == ["exact phrase"]
    assert "search" in result.terms


def test_parse_query_exclude_term():
    result = parse_query("python -java -cplusplus")
    assert result.exclude_terms == ["java", "cplusplus"]
    assert "python" in result.terms


def test_parse_query_boolean_or():
    result = parse_query("python OR java")
    assert result.operator == "OR"
    assert "python" in result.terms
    assert "java" in result.terms


def test_parse_query_boolean_and_default():
    result = parse_query("python AND java")
    assert result.operator == "AND"


def test_parse_query_combined_operators():
    result = parse_query('site:docs.python.org intitle:tutorial "getting started" -beginner')
    assert result.site_filter == "docs.python.org"
    assert result.intitle_filter == "tutorial"
    assert result.exact_phrases == ["getting started"]
    assert result.exclude_terms == ["beginner"]
    assert result.has_operators


def test_to_searxng_query_plain():
    result = parse_query("python tutorial")
    assert result.to_searxng_query() == "python tutorial"


def test_to_searxng_query_with_site():
    result = parse_query("site:github.com python")
    query = result.to_searxng_query()
    assert "site:github.com" in query
    assert "python" in query


def test_to_searxng_query_with_or():
    result = parse_query("python OR java")
    query = result.to_searxng_query()
    assert "OR" in query
    assert "python" in query
    assert "java" in query


def test_to_searxng_query_with_exclude():
    result = parse_query("python -java")
    query = result.to_searxng_query()
    assert "-java" in query
    assert "python" in query


def test_to_searxng_query_with_exact_phrase():
    result = parse_query('"machine learning" basics')
    query = result.to_searxng_query()
    assert '"machine learning"' in query
    assert "basics" in query


def test_matches_title_filter_empty():
    assert matches_title_filter("Any Title", "") is True


def test_matches_title_filter_match():
    assert matches_title_filter("Python Tutorial", "tutorial") is True
    assert matches_title_filter("Python Tutorial", "Tutorial") is True


def test_matches_title_filter_no_match():
    assert matches_title_filter("Java Guide", "python") is False


def test_matches_filetype_filter_empty():
    assert matches_filetype_filter("https://example.com/doc", "") is True


def test_matches_filetype_filter_match():
    assert matches_filetype_filter("https://example.com/doc.pdf", "pdf") is True
    assert matches_filetype_filter("https://example.com/DOC.PDF", "pdf") is True


def test_matches_filetype_filter_no_match():
    assert matches_filetype_filter("https://example.com/doc.html", "pdf") is False


def test_filter_results_no_operators():
    results = [Mock(title="A", url="a.com"), Mock(title="B", url="b.com")]
    parsed = ParsedQuery()
    assert filter_results(results, parsed) == results


def test_filter_results_intitle():
    r1 = Mock(title="Python Tutorial", url="a.com")
    r2 = Mock(title="Java Guide", url="b.com")
    parsed = ParsedQuery(intitle_filter="python")
    filtered = filter_results([r1, r2], parsed)
    assert len(filtered) == 1
    assert filtered[0].title == "Python Tutorial"


def test_filter_results_filetype():
    r1 = Mock(title="A", url="https://example.com/doc.pdf")
    r2 = Mock(title="B", url="https://example.com/page.html")
    parsed = ParsedQuery(filetype_filter="pdf")
    filtered = filter_results([r1, r2], parsed)
    assert len(filtered) == 1
    assert filtered[0].url.endswith(".pdf")
