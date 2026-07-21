"""Tests for static wikilink weaving."""

from __future__ import annotations

from ksearch.storage.layout import StorageResolver
from ksearch.wiki.compiler.linker import LinkTarget, load_link_targets, weave_wikilinks
from ksearch.wiki.page import WikiFrontmatter, WikiPage


def test_weave_wikilinks_links_first_occurrence_per_h2_section():
    markdown = """# Page

## Summary

Qdrant supports vector search. Qdrant appears again.

## Evidence

Qdrant appears in a new section.
"""
    targets = [LinkTarget(term="Qdrant", title="Qdrant", page_id="entity-qdrant")]

    linked = weave_wikilinks(markdown, targets)

    assert linked.count("[[Qdrant]]") == 2
    assert "[[Qdrant]] supports vector search. Qdrant appears again." in linked
    assert "[[Qdrant]] appears in a new section." in linked


def test_weave_wikilinks_skips_headings_code_inline_code_and_existing_links():
    markdown = """# Qdrant Heading

## Summary

`Qdrant` should not link inline code.

```python
Qdrant should not link fenced code.
```

Existing [[Qdrant]] should remain.
Qdrant should not be linked again in the same section.

## Evidence

Qdrant should link here.
"""
    targets = [LinkTarget(term="Qdrant", title="Qdrant", page_id="entity-qdrant")]

    linked = weave_wikilinks(markdown, targets)

    assert "# Qdrant Heading" in linked
    assert "`Qdrant` should not link inline code." in linked
    assert "Qdrant should not link fenced code." in linked
    assert "Existing [[Qdrant]] should remain." in linked
    assert "Qdrant should not be linked again in the same section." in linked
    assert "[[Qdrant]] should link here." in linked


def test_weave_wikilinks_prefers_canonical_title_over_alias():
    markdown = """# Page

## Summary

The Qdrant vector database backs retrieval.
"""
    targets = [LinkTarget(term="Qdrant vector database", title="Qdrant", page_id="entity-qdrant")]

    linked = weave_wikilinks(markdown, targets)

    assert "[[Qdrant|Qdrant vector database]] backs retrieval." in linked


def test_load_link_targets_includes_titles_and_aliases_excluding_current_page(tmp_path):
    resolver = StorageResolver(store_root=tmp_path / "store", env={})
    page = WikiPage(
        frontmatter=WikiFrontmatter(
            id="entity-qdrant",
            type="entity",
            title="Qdrant",
            aliases=["Qdrant vector database"],
            tags=[],
            status="active",
            last_compiled="2026-05-26T12:00:00Z",
            sources=[],
            confidence_score=0.9,
            contradictions=[],
        ),
        body="# Qdrant\n\n## Summary\n\nVector database.\n",
    )
    page.save(resolver.wiki_dir() / "entities" / "qdrant.md")

    targets = load_link_targets(resolver)
    excluded = load_link_targets(resolver, exclude_page_id="entity-qdrant")

    assert {target.term for target in targets} == {"Qdrant", "Qdrant vector database"}
    assert excluded == []
