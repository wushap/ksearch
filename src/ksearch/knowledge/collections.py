"""Collection names and vector payload validation for layer isolation."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any


RAW_SOURCES_COLLECTION = "ksearch_raw_sources"
WIKI_PAGES_COLLECTION = "ksearch_wiki_pages"
CACHE_PAGES_COLLECTION = "ksearch_cache_pages"

COLLECTIONS_BY_LAYER = {
    "raw": RAW_SOURCES_COLLECTION,
    "wiki": WIKI_PAGES_COLLECTION,
    "cache": CACHE_PAGES_COLLECTION,
}

REQUIRED_VECTOR_PAYLOAD_FIELDS = {"layer", "path", "content_hash", "last_indexed"}


class VectorPayloadError(ValueError):
    """Raised when vector payload metadata violates layer boundaries."""


@dataclass(frozen=True)
class CollectionBoundary:
    layer: str
    collection_name: str
    id_field: str


COLLECTION_BOUNDARIES = {
    "raw": CollectionBoundary("raw", RAW_SOURCES_COLLECTION, "source_id"),
    "wiki": CollectionBoundary("wiki", WIKI_PAGES_COLLECTION, "wiki_page_id"),
    "cache": CollectionBoundary("cache", CACHE_PAGES_COLLECTION, "source_id"),
}


def collection_for_layer(layer: str) -> str:
    try:
        return COLLECTION_BOUNDARIES[layer].collection_name
    except KeyError as exc:
        raise VectorPayloadError(f"Unknown vector layer: {layer}") from exc


def layer_for_collection(collection_name: str) -> str | None:
    for boundary in COLLECTION_BOUNDARIES.values():
        if boundary.collection_name == collection_name:
            return boundary.layer
    return None


def validate_vector_payload(payload: dict[str, Any], *, expected_layer: str | None = None) -> None:
    missing = sorted(field for field in REQUIRED_VECTOR_PAYLOAD_FIELDS if not payload.get(field))
    if missing:
        raise VectorPayloadError(f"Vector payload missing required fields: {', '.join(missing)}")
    layer = str(payload.get("layer"))
    if expected_layer is not None and layer != expected_layer:
        raise VectorPayloadError(f"Vector payload layer '{layer}' does not match collection layer '{expected_layer}'")
    boundary = COLLECTION_BOUNDARIES.get(layer)
    if boundary is None:
        raise VectorPayloadError(f"Unknown vector payload layer: {layer}")
    if not payload.get(boundary.id_field):
        raise VectorPayloadError(f"Vector payload for layer '{layer}' missing {boundary.id_field}")


def normalize_vector_payload(
    payload: dict[str, Any],
    *,
    layer: str,
    content: str,
    path: str | None = None,
    source_id: str | None = None,
    wiki_page_id: str | None = None,
    now: str | None = None,
) -> dict[str, Any]:
    normalized = dict(payload)
    normalized.setdefault("layer", layer)
    normalized.setdefault("path", path or payload.get("file_path") or payload.get("raw_path") or "")
    normalized.setdefault("content_hash", sha256_text(content))
    normalized.setdefault("last_indexed", now or utc_now())
    if layer == "wiki":
        normalized.setdefault("wiki_page_id", wiki_page_id or payload.get("id"))
    else:
        normalized.setdefault("source_id", source_id or payload.get("source_id") or payload.get("id"))
    validate_vector_payload(normalized, expected_layer=layer)
    return normalized


def payload_matches_layer(payload: dict[str, Any], layer: str | None) -> bool:
    return layer is None or payload.get("layer") == layer


def sha256_text(content: str) -> str:
    return "sha256:" + hashlib.sha256(content.encode("utf-8")).hexdigest()


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


__all__ = [
    "CACHE_PAGES_COLLECTION",
    "COLLECTION_BOUNDARIES",
    "CollectionBoundary",
    "RAW_SOURCES_COLLECTION",
    "REQUIRED_VECTOR_PAYLOAD_FIELDS",
    "VectorPayloadError",
    "WIKI_PAGES_COLLECTION",
    "collection_for_layer",
    "layer_for_collection",
    "normalize_vector_payload",
    "payload_matches_layer",
    "validate_vector_payload",
]
