"""Static Obsidian wikilink weaving for compiled pages."""

from __future__ import annotations

import re
from dataclasses import dataclass

from ksearch.storage.layout import StorageResolver
from ksearch.wiki.page import WikiFrontmatterError, WikiPage, WikiPageValidationError


@dataclass(frozen=True)
class LinkTarget:
    term: str
    title: str
    page_id: str


def load_link_targets(resolver: StorageResolver, *, exclude_page_id: str | None = None) -> list[LinkTarget]:
    """Load canonical titles and aliases from current wiki pages."""
    targets: list[LinkTarget] = []
    wiki_dir = resolver.wiki_dir()
    if not wiki_dir.exists():
        return targets
    for path in sorted(wiki_dir.rglob("*.md")):
        if path.name in {"index.md", "log.md"}:
            continue
        try:
            page = WikiPage.load(path)
        except (WikiFrontmatterError, WikiPageValidationError):
            continue
        if page.frontmatter.id == exclude_page_id:
            continue
        terms = [page.frontmatter.title, *page.frontmatter.aliases]
        for term in terms:
            normalized = term.strip()
            if normalized:
                targets.append(
                    LinkTarget(
                        term=normalized,
                        title=page.frontmatter.title,
                        page_id=page.frontmatter.id,
                    )
                )
    return sorted(dedupe_targets(targets), key=lambda item: (-len(item.term), item.term.lower()))


def dedupe_targets(targets: list[LinkTarget]) -> list[LinkTarget]:
    seen: set[str] = set()
    unique: list[LinkTarget] = []
    for target in targets:
        key = target.term.lower()
        if key in seen:
            continue
        seen.add(key)
        unique.append(target)
    return unique


def weave_wikilinks(markdown: str, targets: list[LinkTarget]) -> str:
    """Link the first occurrence of each target per H2 section."""
    if not targets:
        return markdown

    lines = markdown.splitlines(keepends=True)
    linked_in_section: set[str] = set()
    in_fenced_code = False
    output: list[str] = []

    for line in lines:
        stripped = line.lstrip()
        if stripped.startswith("```") or stripped.startswith("~~~"):
            in_fenced_code = not in_fenced_code
            output.append(line)
            continue
        if re.match(r"^##\s+", line):
            linked_in_section = set()
            output.append(line)
            continue
        if in_fenced_code or re.match(r"^#{1,6}\s+", line):
            output.append(line)
            continue
        output.append(link_line(line, targets, linked_in_section))

    return "".join(output)


def link_line(line: str, targets: list[LinkTarget], linked_in_section: set[str]) -> str:
    """Link target terms in a single non-heading, non-fenced line."""
    segments = split_protected_segments(line)
    output: list[str] = []
    for text, protected in segments:
        if protected:
            mark_existing_links(text, targets, linked_in_section)
            output.append(text)
            continue
        for target in targets:
            key = target.title.lower()
            if key in linked_in_section:
                continue
            text, changed = link_first_term(text, target)
            if changed:
                linked_in_section.add(key)
        output.append(text)
    return "".join(output)


def link_first_term(text: str, target: LinkTarget) -> tuple[str, bool]:
    pattern = re.compile(rf"(?<![\w\]]){re.escape(target.term)}(?![\w\[])")

    def replace(match: re.Match[str]) -> str:
        matched = match.group(0)
        if matched == target.title:
            return f"[[{target.title}]]"
        return f"[[{target.title}|{matched}]]"

    updated, count = pattern.subn(replace, text, count=1)
    return updated, count > 0


def mark_existing_links(text: str, targets: list[LinkTarget], linked_in_section: set[str]) -> None:
    for match in re.finditer(r"\[\[([^\]|#]+)(?:[|#][^\]]*)?\]\]", text):
        linked_title = match.group(1).strip().lower()
        for target in targets:
            if linked_title == target.title.lower():
                linked_in_section.add(target.title.lower())


def split_protected_segments(line: str) -> list[tuple[str, bool]]:
    """Split line into text and protected inline code/wiki-link segments."""
    segments: list[tuple[str, bool]] = []
    index = 0
    pattern = re.compile(r"(`+[^`]*`+|\[\[[^\]]+\]\])")
    for match in pattern.finditer(line):
        if match.start() > index:
            segments.append((line[index : match.start()], False))
        segments.append((match.group(0), True))
        index = match.end()
    if index < len(line):
        segments.append((line[index:], False))
    return segments


__all__ = [
    "LinkTarget",
    "load_link_targets",
    "weave_wikilinks",
]
