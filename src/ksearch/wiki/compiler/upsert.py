"""Section-level Markdown upsert helpers for wiki pages."""

from __future__ import annotations

import re
from dataclasses import dataclass

from ksearch.wiki.page import WikiPage


class SectionUpsertError(ValueError):
    """Raised when a section patch cannot be applied."""


@dataclass(frozen=True)
class HeadingNode:
    level: int
    title: str
    line_index: int
    start_offset: int
    end_offset: int
    content_start: int
    content_end: int


@dataclass(frozen=True)
class SectionPatch:
    heading: str
    markdown: str
    operation: str = "append"


def parse_heading_tree(markdown: str) -> list[HeadingNode]:
    """Parse ATX headings and their section boundaries."""
    matches = list(re.finditer(r"^(#{1,6})[ \t]+(.+?)[ \t]*$", markdown, flags=re.MULTILINE))
    line_starts = _line_starts(markdown)
    nodes: list[HeadingNode] = []
    for index, match in enumerate(matches):
        level = len(match.group(1))
        section_end = len(markdown)
        for next_match in matches[index + 1 :]:
            if len(next_match.group(1)) <= level:
                section_end = next_match.start()
                break
        nodes.append(
            HeadingNode(
                level=level,
                title=match.group(2).strip().rstrip("#").strip(),
                line_index=_line_index_for_offset(line_starts, match.start()),
                start_offset=match.start(),
                end_offset=match.end(),
                content_start=match.end(),
                content_end=section_end,
            )
        )
    return nodes


def append_to_section(markdown: str, heading: str, addition: str) -> str:
    """Append Markdown to an existing H2 section without touching other sections."""
    addition = addition.strip()
    if not addition:
        return markdown
    node = find_h2(markdown, heading)
    if node is None:
        raise SectionUpsertError(f"Missing H2 section: {heading}")

    before = markdown[: node.content_end].rstrip()
    after = markdown[node.content_end :]
    return before + "\n\n" + addition + "\n" + after


def apply_section_patches(markdown: str, patches: list[SectionPatch]) -> str:
    """Apply section patches proposed by the compiler."""
    result = markdown
    for patch in patches:
        if patch.operation != "append":
            raise SectionUpsertError(f"Unsupported section patch operation: {patch.operation}")
        result = append_to_section(result, patch.heading, patch.markdown)
    return result


def merge_frontmatter_sources(page: WikiPage, sources: list[str]) -> WikiPage:
    """Merge source ids into frontmatter while preserving existing order."""
    merged = list(page.frontmatter.sources)
    for source in sources:
        if source not in merged:
            merged.append(source)
    page.frontmatter.sources = merged
    return page


def append_evidence(page: WikiPage, markdown: str, source_id: str) -> WikiPage:
    body = append_to_section(page.body, "Evidence", ensure_source_marker(markdown, source_id))
    page.body = body
    return merge_frontmatter_sources(page, [source_id])


def append_contradiction(
    page: WikiPage,
    *,
    date: str,
    source_id: str,
    previous: str,
    new: str,
    status: str = "unresolved",
) -> WikiPage:
    markdown = "\n".join(
        [
            f"- [{date}] Source `{source_id}` conflicts with previous claim:",
            f"  - Previous: {previous}",
            f"  - New: {new}",
            f"  - Status: {status}.",
        ]
    )
    page.body = append_to_section(page.body, "Contradictions", markdown)
    return merge_frontmatter_sources(page, [source_id])


def ensure_source_marker(markdown: str, source_id: str) -> str:
    text = markdown.strip()
    if f"[source: {source_id}]" in text:
        return text
    return f"{text} [source: {source_id}]"


def find_h2(markdown: str, heading: str) -> HeadingNode | None:
    for node in parse_heading_tree(markdown):
        if node.level == 2 and node.title == heading:
            return node
    return None


def _line_starts(text: str) -> list[int]:
    starts = [0]
    for match in re.finditer(r"\n", text):
        starts.append(match.end())
    return starts


def _line_index_for_offset(line_starts: list[int], offset: int) -> int:
    line_index = 0
    for index, start in enumerate(line_starts):
        if start > offset:
            break
        line_index = index
    return line_index


__all__ = [
    "HeadingNode",
    "SectionPatch",
    "SectionUpsertError",
    "append_contradiction",
    "append_evidence",
    "append_to_section",
    "apply_section_patches",
    "merge_frontmatter_sources",
    "parse_heading_tree",
]
