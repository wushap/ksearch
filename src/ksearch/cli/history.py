"""History command registration for ksearch CLI."""

import typer
from rich.table import Table

from ksearch.cli_common import console
from ksearch.history import SearchHistory


def register_history_command(app: typer.Typer) -> None:
    """Register the history command."""

    @app.command("history")
    def history_cmd(
        limit: int = typer.Option(20, "--limit", "-n", help="Number of entries to show"),
        clear: bool = typer.Option(False, "--clear", help="Clear search history"),
    ):
        """Show recent search history."""
        hist = SearchHistory()

        if clear:
            hist.clear()
            console.print("[green]✓[/green] Search history cleared.")
            return

        entries = hist.list(limit=limit)
        if not entries:
            console.print("[dim]No search history yet.[/dim]")
            return

        table = Table(title="Search History")
        table.add_column("#", style="dim", width=4)
        table.add_column("Keyword", style="cyan")
        table.add_column("Results", style="green", justify="right")
        table.add_column("Format", style="dim")
        table.add_column("Time", style="dim")

        for i, entry in enumerate(entries, 1):
            from datetime import datetime

            ts = datetime.fromtimestamp(entry.timestamp).strftime("%Y-%m-%d %H:%M")
            table.add_row(
                str(i),
                entry.keyword,
                str(entry.result_count),
                entry.output_format,
                ts,
            )

        console.print(table)
        console.print(f"[dim]Showing {len(entries)} of {hist.count} entries[/dim]")
