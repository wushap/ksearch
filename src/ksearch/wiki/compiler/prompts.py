"""Prompt contracts and JSON parsing for the wiki compiler."""

from __future__ import annotations

import json
from typing import Any, Literal

from pydantic import BaseModel, Field, ValidationError, model_validator


SOURCE_SUMMARY_PROMPT = """\
You are compiling immutable raw evidence into an auditable Markdown wiki.
Return JSON only:
{
  "summary": "one concise paragraph",
  "key_claims": ["claim text"],
  "open_questions": ["question text"]
}
Every claim must be supportable by the provided source text.
"""

ENTITY_EXTRACTION_PROMPT = """\
Extract named entities from the source text for a Markdown wiki.
Return JSON only:
{
  "entities": [
    {
      "title": "Qdrant",
      "type": "entity",
      "aliases": ["Qdrant vector database"],
      "reason": "Mentioned as vector backend."
    }
  ],
  "concepts": [
    {
      "title": "Compounding LLM Wiki",
      "type": "concept",
      "aliases": ["LLM Wiki", "Wiki Compiler"],
      "reason": "Core architecture pattern."
    }
  ]
}
Use empty arrays when no item is found. Do not include prose outside JSON.
"""

CONCEPT_EXTRACTION_PROMPT = """\
Extract reusable concepts from the source text.
Return JSON only with a top-level "concepts" array.
Each concept must include title, type, aliases, and reason.
"""

CONTRADICTION_CHECK_PROMPT = """\
Compare new source claims against existing wiki page content.
Return JSON only:
{
  "contradictions": [
    {
      "source": "sha256:<hash>",
      "description": "what conflicts",
      "status": "unresolved"
    }
  ]
}
Use an empty contradictions array when no conflict is present.
"""

PAGE_UPSERT_PROMPT = """\
Propose section-level Markdown patches only.
Return JSON only:
{
  "sections": [
    {"heading": "Evidence", "operation": "append", "markdown": "- claim [source: sha256:<hash>]"}
  ]
}
Never rewrite an entire page. Preserve manual edits.
"""

WIKILINKING_PROMPT = """\
Add Obsidian [[wiki-links]] to the first relevant occurrence per H2 section.
Return JSON only:
{
  "markdown": "patched markdown"
}
Do not link headings, code blocks, inline code, or repeated mentions.
"""

CONFIDENCE_SCORING_PROMPT = """\
Score wiki page confidence from 0.0 to 1.0 based on source quality and contradiction state.
Return JSON only:
{
  "confidence_score": 0.75,
  "reason": "brief explanation"
}
"""


class CompilerJSONParseError(ValueError):
    """Raised when an LLM response is not valid compiler JSON."""


class ExtractedWikiItem(BaseModel):
    title: str
    type: Literal["entity", "concept"]
    aliases: list[str] = Field(default_factory=list)
    reason: str


class EntityExtractionResult(BaseModel):
    entities: list[ExtractedWikiItem] = Field(default_factory=list)
    concepts: list[ExtractedWikiItem] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_item_types(self) -> "EntityExtractionResult":
        wrong_entities = [item.title for item in self.entities if item.type != "entity"]
        wrong_concepts = [item.title for item in self.concepts if item.type != "concept"]
        if wrong_entities:
            raise ValueError(f"entities must have type 'entity': {', '.join(wrong_entities)}")
        if wrong_concepts:
            raise ValueError(f"concepts must have type 'concept': {', '.join(wrong_concepts)}")
        return self


def parse_json_object(raw: str) -> dict[str, Any]:
    """Parse a raw LLM response that must contain one JSON object."""
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise CompilerJSONParseError(f"Malformed compiler JSON: {exc.msg}") from exc
    if not isinstance(payload, dict):
        raise CompilerJSONParseError("Compiler response must be a JSON object")
    return payload


def parse_entity_extraction_response(raw: str) -> EntityExtractionResult:
    """Validate the entity extraction JSON contract."""
    payload = parse_json_object(raw)
    try:
        return EntityExtractionResult.model_validate(payload)
    except ValidationError as exc:
        details = "; ".join(
            f"{'.'.join(str(part) for part in error['loc'])}: {error['msg']}"
            for error in exc.errors()
        )
        raise CompilerJSONParseError(f"Invalid entity extraction JSON: {details}") from exc


__all__ = [
    "CompilerJSONParseError",
    "CONCEPT_EXTRACTION_PROMPT",
    "CONFIDENCE_SCORING_PROMPT",
    "CONTRADICTION_CHECK_PROMPT",
    "ENTITY_EXTRACTION_PROMPT",
    "EntityExtractionResult",
    "ExtractedWikiItem",
    "PAGE_UPSERT_PROMPT",
    "SOURCE_SUMMARY_PROMPT",
    "WIKILINKING_PROMPT",
    "parse_entity_extraction_response",
    "parse_json_object",
]
