"""Output formatting module."""

import re

from rich.console import Console
from rich.panel import Panel
from rich.text import Text


def _highlight_keywords(text: str, keyword: str) -> Text:
    """Highlight keyword occurrences in text using Rich markup."""
    result = Text()
    if not keyword:
        result.append(text)
        return result
    pattern = re.compile(re.escape(keyword), re.IGNORECASE)
    last_end = 0
    for match in pattern.finditer(text):
        result.append(text[last_end:match.start()])
        result.append(match.group(), style="bold yellow")
        last_end = match.end()
    result.append(text[last_end:])
    return result


def format_rich(results: list, keyword: str, console: Console) -> None:
    """Print search results as Rich card panels with keyword highlighting."""
    if not results:
        console.print(f'[yellow]No results for "{keyword}"[/yellow]')
        return

    console.print(f'\n[bold]Search Results: "{keyword}"[/bold]  ({len(results)} results)\n')

    for i, entry in enumerate(results, 1):
        # Build card content
        content = Text()

        # Source and cached badge
        source_text = Text()
        source_text.append(f"  {entry.source}", style="dim")
        if entry.cached:
            source_text.append(" [cached]", style="dim cyan")
        content.append_text(source_text)
        content.append("\n")

        # Content snippet (truncated)
        snippet = entry.content[:200]
        if len(entry.content) > 200:
            snippet += "..."
        highlighted = _highlight_keywords(snippet, keyword)
        content.append("  ")
        content.append_text(highlighted)
        content.append("\n")

        # URL
        content.append(f"  {entry.url}", style="dim blue")

        # Title line
        title_text = Text()
        title_text.append(f"[{i}] ", style="bold white")
        title_text.append(entry.title, style="bold cyan")

        panel = Panel(content, title=title_text, border_style="blue", padding=(0, 1))
        console.print(panel)

    console.print(f"[dim]Total: {len(results)} results[/dim]\n")


def format_cards(results: list, keyword: str, console: Console) -> None:
    """Alias for format_rich — card-style output."""
    format_rich(results, keyword, console)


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
