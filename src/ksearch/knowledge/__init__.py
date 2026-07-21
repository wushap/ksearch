"""Knowledge collaborators used by ksearch.kbase compatibility API."""

from ksearch.knowledge.base import KnowledgeBase, KnowledgeBaseEntry, KnowledgeBaseSearchResult
from ksearch.knowledge.chunking import chunk_text
from ksearch.knowledge.collections import CACHE_PAGES_COLLECTION, RAW_SOURCES_COLLECTION, WIKI_PAGES_COLLECTION
from ksearch.knowledge.service import KnowledgeService, build_knowledge_service
from ksearch.knowledge.vector_store import KnowledgeVectorStore

__all__ = [
    "KnowledgeBase",
    "KnowledgeBaseEntry",
    "KnowledgeBaseSearchResult",
    "CACHE_PAGES_COLLECTION",
    "chunk_text",
    "KnowledgeService",
    "KnowledgeVectorStore",
    "RAW_SOURCES_COLLECTION",
    "WIKI_PAGES_COLLECTION",
    "build_knowledge_service",
]
