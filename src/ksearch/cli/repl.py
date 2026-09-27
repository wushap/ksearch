"""Interactive REPL mode for ksearch."""

from __future__ import annotations

import os
import readline
import shlex
from typing import TYPE_CHECKING

import typer

from ksearch.cli_common import console

if TYPE_CHECKING:
    pass


def _print_help():
    """Print REPL help."""
    console.print("""
[bold]ksearch REPL commands:[/bold]
  [cyan]<query>[/cyan]          Search for the given keywords
  [cyan]/help[/cyan]            Show this help message
  [cyan]/history[/cyan]         Show recent search history
  [cyan]/quit[/cyan]            Exit the REPL
  [cyan]/exit[/cyan]            Exit the REPL (alias)
  [cyan]Ctrl-C / Ctrl-D[/cyan]  Exit the REPL
""")


def _run_search(query: str) -> None:
    """Execute a search using the main CLI app."""
    from ksearch.__main__ import app

    try:
        # Invoke the search command via typer's runner
        args = ["search", query]
        console.print(f"\n[dim]Searching: {query}[/dim]\n")
        app(args, standalone_mode=False)
    except SystemExit:
        pass
    except Exception as exc:
        console.print(f"[red]Search error: {exc}[/red]")


def _show_history():
    """Show recent search history."""
    from ksearch.history import SearchHistory

    hist = SearchHistory()
    entries = hist.list(limit=10)
    if not entries:
        console.print("[dim]No search history yet.[/dim]")
        return
    console.print("\n[bold]Recent searches:[/bold]")
    for i, entry in enumerate(entries, 1):
        console.print(f"  [dim]{i}.[/dim] [cyan]{entry.keyword}[/cyan] ({entry.result_count} results)")
    console.print()


def register_repl_command(app: typer.Typer) -> None:
    """Register the repl command."""

    @app.command("repl")
    def repl_cmd():
        """Enter interactive search REPL mode."""
        console.print("[bold green]ksearch REPL[/bold green] — type a query to search, /help for commands, /quit to exit\n")

        # Set up readline for history navigation
        readline.parse_and_bind("tab: complete")
        history_file = None
        try:
            history_file = os.path.expanduser("~/.ksearch/repl_history")
            if os.path.exists(history_file):
                readline.read_history_file(history_file)
        except Exception:
            pass

        try:
            while True:
                try:
                    line = input("ksearch> ").strip()
                except EOFError:
                    console.print("\n[dim]Goodbye![/dim]")
                    break
                except KeyboardInterrupt:
                    console.print("\n[dim]Goodbye![/dim]")
                    break

                if not line:
                    continue

                readline.add_history(line)

                if line in ("/quit", "/exit"):
                    console.print("[dim]Goodbye![/dim]")
                    break
                elif line == "/help":
                    _print_help()
                elif line == "/history":
                    _show_history()
                elif line.startswith("/"):
                    console.print(f"[yellow]Unknown command: {line}[/yellow]  (try /help)")
                else:
                    _run_search(line)
        finally:
            # Save readline history
            if history_file:
                try:
                    os.makedirs(os.path.dirname(history_file), exist_ok=True)
                    readline.write_history_file(history_file)
                except Exception:
                    pass
