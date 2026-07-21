"""Tests for WikiPage parsing and validation."""

import json

import pytest
import yaml

from ksearch.wiki.bootstrap import BOOTSTRAP_FILES
from ksearch.wiki.page import WikiFrontmatterError, WikiPage, WikiPageValidationError


SCHEMA = json.loads(BOOTSTRAP_FILES["schema/schema.json"])


def concept_page_text(body: str | None = None) -> str:
    body = body or """# Compounding LLM Wiki

## Summary

Local Markdown graph.

## Key Claims

- Markdown is source of truth. [source: sha256:abc123]

## Evidence

See [[Qdrant]] and [[Agent Memory]].

## Related Concepts

[[Agent Memory]]

## Contradictions

## Open Questions

## Source Notes
"""
    return f"""---
id: concept-compounding-llm-wiki
type: concept
title: Compounding LLM Wiki
aliases:
  - LLM Wiki
  - Wiki Compiler
tags:
  - architecture
status: active
last_compiled: 2026-05-26T12:09:00Z
sources:
  - sha256:e3b0c44298fc1
confidence_score: 0.89
contradictions:
  - date: 2026-05-26
    source: sha256:def456
    description: API signature conflicts with core specification.
    status: unresolved
---
{body}"""


def test_parse_frontmatter_and_validate_concept_page():
    page = WikiPage.from_text(concept_page_text())

    assert page.frontmatter.id == "concept-compounding-llm-wiki"
    assert page.frontmatter.type == "concept"
    assert page.frontmatter.aliases == ["LLM Wiki", "Wiki Compiler"]
    assert page.frontmatter.confidence_score == 0.89
    assert page.frontmatter.contradictions[0].source == "sha256:def456"

    page.validate(SCHEMA)


def test_invalid_yaml_raises_typed_error():
    text = """---
id: [unterminated
---
# Broken
"""

    with pytest.raises(WikiFrontmatterError, match="Invalid YAML"):
        WikiPage.from_text(text)


def test_missing_frontmatter_raises_typed_error():
    with pytest.raises(WikiFrontmatterError, match="Missing YAML frontmatter"):
        WikiPage.from_text("# No Frontmatter\n")


def test_missing_required_section_fails_validation():
    body = """# Compounding LLM Wiki

## Summary

No required sections after this.
"""
    page = WikiPage.from_text(concept_page_text(body))

    with pytest.raises(WikiPageValidationError) as exc_info:
        page.validate(SCHEMA)

    assert "Missing required section: Key Claims" in exc_info.value.errors
    assert "Missing required section: Source Notes" in exc_info.value.errors


def test_invalid_page_type_fails_validation():
    page = WikiPage.from_text(concept_page_text().replace("type: concept", "type: unknown"))

    with pytest.raises(WikiPageValidationError, match="Invalid page type"):
        page.validate(SCHEMA)


def test_confidence_score_out_of_range_fails_validation():
    text = concept_page_text().replace("confidence_score: 0.89", "confidence_score: 1.5")

    with pytest.raises(WikiPageValidationError, match="confidence_score"):
        WikiPage.from_text(text)


def test_extract_wikilinks_ignores_fenced_and_inline_code():
    body = """# Links

## Summary

[[Visible Link]] appears here and `[[Inline Code Link]]` does not.

```python
text = "[[Fenced Code Link]]"
```

## Key Claims

- Link to [[Visible Link]] again.

## Evidence

Tilde fence is ignored:

~~~
[[Tilde Fence Link]]
~~~

## Related Concepts

## Contradictions

## Open Questions

## Source Notes
"""
    page = WikiPage.from_text(concept_page_text(body))

    assert page.extract_wikilinks() == ["Visible Link", "Visible Link"]


def test_extract_claim_sources():
    page = WikiPage.from_text(concept_page_text())

    assert page.extract_claim_sources() == ["sha256:abc123"]


def test_slugify_title():
    assert WikiPage.slugify_title("Compounding LLM Wiki!") == "compounding-llm-wiki"
    assert WikiPage.slugify_title("  Qdrant / Vector DB  ") == "qdrant-vector-db"


def test_save_and_load_round_trip(tmp_path):
    page = WikiPage.from_text(concept_page_text())
    path = tmp_path / "wiki" / "concepts" / "compounding.md"

    page.save(path)
    loaded = WikiPage.load(path)

    assert loaded.frontmatter == page.frontmatter
    assert loaded.body == page.body


def test_bootstrap_templates_pass_schema_validation():
    schema = json.loads(BOOTSTRAP_FILES["schema/schema.json"])

    for relative_path, content in BOOTSTRAP_FILES.items():
        if not relative_path.startswith("schema/page_templates/"):
            continue
        page = WikiPage.from_text(content)
        if page.frontmatter.type in schema["required_sections"]:
            page.validate(schema)


def test_to_markdown_outputs_yaml_mapping():
    page = WikiPage.from_text(concept_page_text())
    rendered = page.to_markdown()
    raw_frontmatter = rendered.split("---", 2)[1]

    assert yaml.safe_load(raw_frontmatter)["id"] == "concept-compounding-llm-wiki"
