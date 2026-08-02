"""Query parsing with advanced search operators.

Parses user queries to extract structured search operators and produces
SearXNG-compatible query strings plus client-side filter metadata.

Supported operators:
    site:domain.com    Restrict results to a domain
    filetype:pdf       Restrict results by file extension
    intitle:word       Require word in page title
    "exact phrase"     Exact phrase matching
    -word              Exclude term (NOT)
    AND / OR           Boolean combinators (AND is default between terms)
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field


@dataclass
class ParsedQuery:
    """Structured representation of a parsed search query."""

    terms: list[str] = field(default_factory=list)
    exclude_terms: list[str] = field(default_factory=list)
    exact_phrases: list[str] = field(default_factory=list)
    site_filter: str = ""
    filetype_filter: str = ""
    intitle_filter: str = ""
    operator: str = "AND"  # top-level boolean: AND or OR

    @property
    def has_operators(self) -> bool:
        """True if any advanced operators are present."""
        return bool(
            self.site_filter
            or self.filetype_filter
            or self.intitle_filter
            or self.exact_phrases
            or self.exclude_terms
        )

    def to_searxng_query(self) -> str:
        """Build the SearXNG query string from parsed components."""
        parts: list[str] = []

        # Exact phrases
        for phrase in self.exact_phrases:
            parts.append(f'"{phrase}"')

        # Site filter
        if self.site_filter:
            parts.append(f"site:{self.site_filter}")

        # Filetype filter
        if self.filetype_filter:
            parts.append(f"filetype:{self.filetype_filter}")

        # Intitle filter
        if self.intitle_filter:
            parts.append(f"intitle:{self.intitle_filter}")

        # Regular terms
        if self.operator == "OR" and len(self.terms) > 1:
            parts.append(f" ({ ' OR '.join(self.terms) })")
        else:
            parts.extend(self.terms)

        # Exclude terms
        for term in self.exclude_terms:
            parts.append(f"-{term}")

        return " ".join(parts)


# Regex patterns for operators
_SITE_RE = re.compile(r'\bsite:(\S+)')
_FILETYPE_RE = re.compile(r'\bfiletype:(\S+)')
_INTITLE_RE = re.compile(r'\bintitle:(\S+)')
_QUOTED_RE = re.compile(r'"([^"]+)"')
_EXCLUDE_RE = re.compile(r'-(\S+)')
_BOOLEAN_RE = re.compile(r'\b(AND|OR)\b')


def parse_query(raw_query: str) -> ParsedQuery:
    """Parse a raw query string into a ParsedQuery.

    Args:
        raw_query: The user's raw search string.

    Returns:
        ParsedQuery with extracted operators and remaining terms.
    """
    if not raw_query or not raw_query.strip():
        return ParsedQuery()

    query = raw_query.strip()
    parsed = ParsedQuery()

    # Extract site: operator
    site_match = _SITE_RE.search(query)
    if site_match:
        parsed.site_filter = site_match.group(1)
        query = _SITE_RE.sub("", query)

    # Extract filetype: operator
    ft_match = _FILETYPE_RE.search(query)
    if ft_match:
        parsed.filetype_filter = ft_match.group(1)
        query = _FILETYPE_RE.sub("", query)

    # Extract intitle: operator
    it_match = _INTITLE_RE.search(query)
    if it_match:
        parsed.intitle_filter = it_match.group(1)
        query = _INTITLE_RE.sub("", query)

    # Extract quoted phrases
    parsed.exact_phrases = _QUOTED_RE.findall(query)
    query = _QUOTED_RE.sub("", query)

    # Extract boolean operator (detect top-level OR)
    booleans = _BOOLEAN_RE.findall(query)
    if "OR" in booleans:
        parsed.operator = "OR"
    query = _BOOLEAN_RE.sub("", query)

    # Extract exclude terms (-word)
    parsed.exclude_terms = _EXCLUDE_RE.findall(query)
    query = _EXCLUDE_RE.sub("", query)

    # Remaining tokens are regular terms
    terms = query.split()
    parsed.terms = [t for t in terms if t]

    return parsed


def matches_title_filter(title: str, intitle_filter: str) -> bool:
    """Check whether a result title matches the intitle: filter.

    Case-insensitive substring match.
    """
    if not intitle_filter:
        return True
    return intitle_filter.lower() in title.lower()


def matches_filetype_filter(url: str, filetype_filter: str) -> bool:
    """Check whether a result URL matches the filetype: filter.

    Checks the URL path extension.
    """
    if not filetype_filter:
        return True
    return url.lower().endswith(f".{filetype_filter.lower()}")


def filter_results(results: list, parsed: ParsedQuery) -> list:
    """Apply client-side filters (intitle, filetype) to search results.

    SearXNG handles site:, exact phrases, and excludes natively.
    intitle: and filetype: need client-side verification because
    SearXNG doesn't always enforce them strictly.
    """
    if not parsed.has_operators:
        return results

    filtered = []
    for result in results:
        title = getattr(result, "title", "") or ""
        url = getattr(result, "url", "") or ""

        if not matches_title_filter(title, parsed.intitle_filter):
            continue
        if not matches_filetype_filter(url, parsed.filetype_filter):
            continue
        filtered.append(result)

    return filtered
