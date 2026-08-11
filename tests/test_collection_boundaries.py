"""Tests for vector collection layer boundaries."""

import tempfile

import pytest

try:
    import chromadb  # noqa: F401
    _has_chromadb = True
except ImportError:
    _has_chromadb = False

from ksearch.knowledge.collections import (
    CACHE_PAGES_COLLECTION,
    RAW_SOURCES_COLLECTION,
    WIKI_PAGES_COLLECTION,
    VectorPayloadError,
    collection_for_layer,
    normalize_vector_payload,
    validate_vector_payload,
)
from ksearch.knowledge.vector_store import KnowledgeVectorStore


def _embedding(seed: int) -> list[float]:
    vec = [float((seed * (i + 1)) % 10) / 10.0 for i in range(8)]
    norm = sum(v * v for v in vec) ** 0.5
    return [v / norm if norm else 0.0 for v in vec]


def test_collection_names_are_layer_specific():
    assert collection_for_layer("raw") == RAW_SOURCES_COLLECTION
    assert collection_for_layer("wiki") == WIKI_PAGES_COLLECTION
    assert collection_for_layer("cache") == CACHE_PAGES_COLLECTION


def test_vector_payload_validation_requires_layer_identity_and_hash():
    payload = normalize_vector_payload(
        {"id": "cache-1", "file_path": "/tmp/cache.md"},
        layer="cache",
        content="Cached page content",
        path="/tmp/cache.md",
        source_id="cache-1",
        now="2026-05-26T12:00:00Z",
    )

    validate_vector_payload(payload, expected_layer="cache")
    assert payload["layer"] == "cache"
    assert payload["source_id"] == "cache-1"
    assert payload["content_hash"].startswith("sha256:")
    assert payload["last_indexed"] == "2026-05-26T12:00:00Z"

    with pytest.raises(VectorPayloadError, match="does not match"):
        validate_vector_payload(payload, expected_layer="wiki")


@pytest.mark.skipif(not _has_chromadb, reason="chromadb not installed")
def test_known_collection_rejects_missing_payload_fields():
    with tempfile.TemporaryDirectory() as tmpdir:
        store = KnowledgeVectorStore(
            mode="chroma",
            persist_dir=tmpdir,
            collection_name=WIKI_PAGES_COLLECTION,
            embedding_dimension=8,
        )

        with pytest.raises(VectorPayloadError, match="missing required fields"):
            store.add(
                ids=["wiki-1"],
                documents=["Agent memory"],
                embeddings=[_embedding(1)],
                metadatas=[{"id": "wiki-1", "content": "Agent memory"}],
            )


@pytest.mark.skipif(not _has_chromadb, reason="chromadb not installed")
def test_querying_wiki_collection_never_returns_cache_chunks():
    with tempfile.TemporaryDirectory() as tmpdir:
        store = KnowledgeVectorStore(
            mode="chroma",
            persist_dir=tmpdir,
            collection_name=WIKI_PAGES_COLLECTION,
            embedding_dimension=8,
        )
        wiki_payload = normalize_vector_payload(
            {"id": "wiki-1", "content": "Agent memory wiki page", "title": "Agent Memory"},
            layer="wiki",
            content="Agent memory wiki page",
            path="wiki/concepts/agent-memory.md",
            wiki_page_id="concept-agent-memory",
        )
        cache_payload = normalize_vector_payload(
            {"id": "cache-1", "content": "Agent memory cache chunk", "title": "Cache Chunk"},
            layer="cache",
            content="Agent memory cache chunk",
            path="cache/agent-memory.md",
            source_id="cache-1",
        )

        store.collection.add(
            ids=["wiki-1", "cache-1"],
            documents=["Agent memory wiki page", "Agent memory cache chunk"],
            embeddings=[_embedding(1), _embedding(2)],
            metadatas=[wiki_payload, cache_payload],
        )
        store._rebuild_bm25()

        raw_results = store.query(embedding=_embedding(1), top_k=10)
        vector_results = store._normalize_vector_results(raw_results)
        hybrid_results = store.hybrid_query(query="agent memory", embedding=_embedding(1), top_k=10)

        assert vector_results
        assert all(result["metadata"]["layer"] == "wiki" for result in vector_results)
        assert hybrid_results
        assert all(result["metadata"]["layer"] == "wiki" for result in hybrid_results)
