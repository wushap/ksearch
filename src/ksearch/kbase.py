"""Compatibility shim for knowledge base APIs."""

import warnings

from ksearch.knowledge.base import KnowledgeBase, KnowledgeBaseEntry, KnowledgeBaseSearchResult

warnings.warn(
    "ksearch.kbase is deprecated. Use ksearch.knowledge.base instead.",
    DeprecationWarning,
    stacklevel=2,
)

__all__ = ["KnowledgeBase", "KnowledgeBaseEntry", "KnowledgeBaseSearchResult"]
