"""Tests for wiki compiler prompt contracts."""

import json

import pytest

from ksearch.wiki.compiler.prompts import (
    CONCEPT_EXTRACTION_PROMPT,
    CONFIDENCE_SCORING_PROMPT,
    CONTRADICTION_CHECK_PROMPT,
    ENTITY_EXTRACTION_PROMPT,
    PAGE_UPSERT_PROMPT,
    SOURCE_SUMMARY_PROMPT,
    WIKILINKING_PROMPT,
    CompilerJSONParseError,
    parse_entity_extraction_response,
)


def test_all_compiler_prompts_prefer_json_output():
    prompts = [
        SOURCE_SUMMARY_PROMPT,
        ENTITY_EXTRACTION_PROMPT,
        CONCEPT_EXTRACTION_PROMPT,
        CONTRADICTION_CHECK_PROMPT,
        PAGE_UPSERT_PROMPT,
        WIKILINKING_PROMPT,
        CONFIDENCE_SCORING_PROMPT,
    ]

    for prompt in prompts:
        assert "JSON" in prompt
        assert "Return JSON only" in prompt


def test_entity_extraction_contract_parses_fixture_response():
    raw = json.dumps(
        {
            "entities": [
                {
                    "title": "Qdrant",
                    "type": "entity",
                    "aliases": ["Qdrant vector database"],
                    "reason": "Mentioned as vector backend.",
                }
            ],
            "concepts": [
                {
                    "title": "Compounding LLM Wiki",
                    "type": "concept",
                    "aliases": ["LLM Wiki", "Wiki Compiler"],
                    "reason": "Core architecture pattern.",
                }
            ],
        }
    )

    result = parse_entity_extraction_response(raw)

    assert result.entities[0].title == "Qdrant"
    assert result.entities[0].type == "entity"
    assert result.entities[0].aliases == ["Qdrant vector database"]
    assert result.concepts[0].title == "Compounding LLM Wiki"
    assert result.concepts[0].type == "concept"


def test_malformed_llm_response_raises_typed_error():
    with pytest.raises(CompilerJSONParseError, match="Malformed compiler JSON"):
        parse_entity_extraction_response("not json")


def test_invalid_entity_contract_raises_typed_error():
    raw = json.dumps(
        {
            "entities": [
                {
                    "title": "Wrong",
                    "type": "concept",
                    "aliases": [],
                    "reason": "Wrong array.",
                }
            ],
            "concepts": [],
        }
    )

    with pytest.raises(CompilerJSONParseError, match="entities must have type 'entity'"):
        parse_entity_extraction_response(raw)
