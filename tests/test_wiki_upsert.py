"""Tests for section-level wiki Markdown upserts."""

from __future__ import annotations

from ksearch.wiki.page import WikiFrontmatter, WikiPage
from ksearch.wiki.compiler.upsert import (
    SectionPatch,
    append_contradiction,
    append_evidence,
    append_to_section,
    apply_section_patches,
    parse_heading_tree,
)


BODY = """# Page

## Summary

Manual summary.

## Key Claims

- Existing claim. [source: sha256:old]

## Evidence

- Existing evidence. [source: sha256:old]

## Related Concepts

Manual related content.

## Contradictions

## Open Questions

Manual question?

## Source Notes

Manual source notes.
"""


def _page():
    return WikiPage(
        frontmatter=WikiFrontmatter(
            id="concept-page",
            type="concept",
            title="Page",
            aliases=[],
            tags=[],
            status="active",
            last_compiled="2026-05-26T12:00:00Z",
            sources=["sha256:old"],
            confidence_score=0.8,
            contradictions=[],
        ),
        body=BODY,
    )


def _section(text: str, heading: str) -> str:
    marker = f"## {heading}"
    start = text.index(marker)
    next_start = text.find("\n## ", start + len(marker))
    if next_start == -1:
        return text[start:]
    return text[start:next_start]


def test_parse_heading_tree_returns_section_boundaries():
    nodes = parse_heading_tree(BODY)

    assert [node.title for node in nodes if node.level == 2] == [
        "Summary",
        "Key Claims",
        "Evidence",
        "Related Concepts",
        "Contradictions",
        "Open Questions",
        "Source Notes",
    ]
    evidence = next(node for node in nodes if node.title == "Evidence")
    assert BODY[evidence.start_offset : evidence.end_offset] == "## Evidence"
    assert "Existing evidence" in BODY[evidence.content_start : evidence.content_end]


def test_append_to_section_preserves_unaffected_sections_byte_for_byte():
    before_summary = _section(BODY, "Summary")
    before_related = _section(BODY, "Related Concepts")

    updated = append_to_section(BODY, "Evidence", "- New evidence. [source: sha256:new]")

    assert _section(updated, "Summary") == before_summary
    assert _section(updated, "Related Concepts") == before_related
    evidence = _section(updated, "Evidence")
    assert "- Existing evidence. [source: sha256:old]" in evidence
    assert "- New evidence. [source: sha256:new]" in evidence


def test_apply_section_patches_appends_without_deleting_existing_content():
    updated = apply_section_patches(
        BODY,
        [SectionPatch(heading="Evidence", markdown="- Patch evidence. [source: sha256:new]")],
    )

    evidence = _section(updated, "Evidence")
    assert "- Existing evidence. [source: sha256:old]" in evidence
    assert "- Patch evidence. [source: sha256:new]" in evidence


def test_append_evidence_merges_frontmatter_sources_not_replaces():
    page = _page()

    append_evidence(page, "- New evidence", "sha256:new")

    assert page.frontmatter.sources == ["sha256:old", "sha256:new"]
    assert "- New evidence [source: sha256:new]" in page.body


def test_append_contradiction_records_unresolved_conflict_without_removing_existing_content():
    page = _page()
    before_evidence = _section(page.body, "Evidence")

    append_contradiction(
        page,
        date="2026-05-26",
        source_id="sha256:new",
        previous="API v1 is current.",
        new="API v1 is deprecated.",
    )

    assert _section(page.body, "Evidence") == before_evidence
    contradictions = _section(page.body, "Contradictions")
    assert "Source `sha256:new` conflicts with previous claim" in contradictions
    assert "Status: unresolved." in contradictions
    assert page.frontmatter.sources == ["sha256:old", "sha256:new"]
