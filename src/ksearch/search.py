"""Compatibility exports for search orchestration."""

import warnings

from ksearch.searching.service import SearchEngine
from ksearch.web.url_policy import SKIP_URL_PATTERNS, should_skip_url

warnings.warn(
    "ksearch.search is deprecated. Use ksearch.searching instead.",
    DeprecationWarning,
    stacklevel=2,
)

__all__ = ["SearchEngine", "SKIP_URL_PATTERNS", "should_skip_url"]
