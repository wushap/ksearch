"""Output formatting module."""


def format_markdown(results: list, keyword: str) -> str:
    """Format results as structured Markdown."""
    lines = []

    lines.append(f'# Search Results: "{keyword}"')
    lines.append("")

    if not results:
        lines.append("No results")
        return "\n".join(lines)

    # Separate cached and new results
    cached = [r for r in results if r.cached]
    new = [r for r in results if not r.cached]

    if cached:
        lines.append(f"## Cached Results ({len(cached)})")
        lines.append("")
        for i, entry in enumerate(cached, 1):
            lines.append(f"### {i}. [cached] {entry.title}")
            lines.append(f"- **URL**: {entry.url}")
            lines.append(f"- **Source**: {entry.source}")
            lines.append(f"- **Cached**: {entry.cached_date}")
            lines.append(f"- **File**: {entry.file_path}")
            lines.append("")
            lines.append("---")
            lines.append("")
            lines.append(entry.content)
            lines.append("")
            lines.append("---")
            lines.append("")

    if new:
        lines.append(f"## Web Results ({len(new)})")
        lines.append("")
        for i, entry in enumerate(new, len(cached) + 1):
            lines.append(f"### {i}. {entry.title}")
            lines.append(f"- **URL**: {entry.url}")
            lines.append(f"- **Source**: {entry.source}")
            lines.append(f"- **File**: {entry.file_path}")
            lines.append("")
            lines.append("---")
            lines.append("")
            lines.append(entry.content)
            lines.append("")
            lines.append("---")
            lines.append("")

    lines.append(f"Total: {len(results)} results")

    return "\n".join(lines)


def format_paths(results: list) -> str:
    """Format results as file paths only."""
    if not results:
        return ""

    paths = [r.file_path for r in results]
    return "\n".join(paths) + "\n"
