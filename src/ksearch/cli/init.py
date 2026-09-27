"""Init and quickstart commands for ksearch CLI."""

import json
import logging
import os
from typing import Optional

import typer
import requests
from rich.panel import Panel
from rich.table import Table

from ksearch.cli_common import console
from ksearch.configuration import DEFAULT_CONFIG, expand_path, init_default_config, load_config, merge_config
from ksearch.debug_logging import log_command_failure, log_command_start, log_command_success

logger = logging.getLogger(__name__)


def _probe_ollama(url: str) -> tuple[bool, str]:
    """Probe Ollama service availability."""
    try:
        response = requests.get(f"{url}/api/tags", timeout=5)
        if response.status_code == 200:
            data = response.json()
            models = data.get("models", [])
            model_names = [m.get("name", "") for m in models[:5]]
            return True, f"Models: {', '.join(model_names)}" if models else "No models pulled"
        return False, f"HTTP {response.status_code}"
    except requests.RequestException as exc:
        return False, str(exc)[:60]


def _probe_searxng(url: str) -> tuple[bool, str]:
    """Probe SearXNG service availability."""
    try:
        response = requests.get(f"{url}/search?q=test&format=json", timeout=5)
        if response.status_code == 200:
            return True, url
        return False, f"HTTP {response.status_code}"
    except requests.RequestException as exc:
        return False, str(exc)[:60]


def _probe_qdrant(url: str) -> tuple[bool, str]:
    """Probe Qdrant service availability."""
    try:
        response = requests.get(f"{url}/collections", timeout=5)
        if response.status_code == 200:
            data = response.json()
            collections = data.get("result", {}).get("collections", [])
            return True, f"{len(collections)} collection(s)"
        return False, f"HTTP {response.status_code}"
    except requests.RequestException as exc:
        return False, str(exc)[:60]


def _show_env_status(
    ollama_url: str,
    searxng_url: str,
    qdrant_url: str | None,
) -> None:
    """Display environment detection results as a rich table."""
    table = Table(title="Environment Detection")
    table.add_column("Service", style="cyan")
    table.add_column("Status", style="green")
    table.add_column("Details", style="dim")

    # Ollama
    ok, details = _probe_ollama(ollama_url)
    table.add_row("Ollama", "[green]✓[/green]" if ok else "[red]✗[/red]", details)

    # SearXNG
    ok, details = _probe_searxng(searxng_url)
    table.add_row("SearXNG", "[green]✓[/green]" if ok else "[red]✗[/red]", details)

    # Qdrant (only if configured)
    if qdrant_url:
        ok, details = _probe_qdrant(qdrant_url)
        table.add_row("Qdrant", "[green]✓[/green]" if ok else "[red]✗[/red]", details)

    console.print(table)


def _run_init_logic(
    *,
    non_interactive: bool = False,
    skip_demo: bool = False,
    demo_query: str = "Python asyncio tutorial",
    sample_data: Optional[bool] = None,
    overrides: Optional[dict] = None,
) -> None:
    """Core init logic shared by init and quickstart commands.

    Args:
        non_interactive: Use all defaults, skip prompts.
        skip_demo: Skip the demo search at the end.
        demo_query: Query to use for the demo search.
        sample_data: Whether to import sample data. None = ask user.
        overrides: Pre-set config overrides (used by quickstart).
    """
    from ksearch.debug_logging import log_command_start, log_command_success, log_command_failure

    config_path = expand_path("~/.ksearch/config.json")

    log_command_start(
        "ksearch.cli.init",
        config_snapshot={"config_path": config_path, "non_interactive": non_interactive},
        command_context={"subcommand": "init"},
    )

    try:
        # Warn if config exists
        if os.path.exists(config_path):
            if non_interactive:
                console.print(f"[yellow]Config already exists at {config_path}. Overwriting.[/yellow]")
            else:
                overwrite = typer.confirm(
                    f"Config already exists at {config_path}. Overwrite?",
                    default=False,
                )
                if not overwrite:
                    console.print("[yellow]Init cancelled.[/yellow]")
                    log_command_success(
                        "ksearch.cli.init",
                        summary={"subcommand": "init", "action": "cancelled"},
                    )
                    return

        # Default values
        searxng_url = "http://localhost:48888"
        ollama_url = "http://localhost:11434"
        embedding_model = "nomic-embed-text"
        kbase_mode = "chroma"
        qdrant_url = "http://localhost:6333"
        iterative_enabled = True
        hybrid_search = True
        optimization_enabled = True
        do_sample_data = True

        # Apply overrides (from quickstart)
        if overrides:
            searxng_url = overrides.get("searxng_url", searxng_url)
            ollama_url = overrides.get("ollama_url", ollama_url)
            embedding_model = overrides.get("embedding_model", embedding_model)
            kbase_mode = overrides.get("kbase_mode", kbase_mode)
            if "qdrant_url" in overrides:
                qdrant_url = overrides["qdrant_url"]
            if "iterative_enabled" in overrides:
                iterative_enabled = overrides["iterative_enabled"]
            if "hybrid_search" in overrides:
                hybrid_search = overrides["hybrid_search"]
            if "optimization_enabled" in overrides:
                optimization_enabled = overrides["optimization_enabled"]

        if not non_interactive:
            console.print(Panel("[bold]ksearch Setup Wizard[/bold]", title="Init"))
            searxng_url = typer.prompt("SearXNG URL", default=searxng_url)
            ollama_url = typer.prompt("Ollama URL", default=ollama_url)
            embedding_model = typer.prompt("Embedding model", default=embedding_model)
            kbase_mode = typer.prompt("kbase mode (chroma/qdrant/none)", default=kbase_mode)
            if kbase_mode == "qdrant":
                qdrant_url = typer.prompt("Qdrant URL", default=qdrant_url)
            iterative_enabled = typer.confirm("Enable iterative search?", default=iterative_enabled)
            hybrid_search = typer.confirm("Enable hybrid search?", default=hybrid_search)
            optimization_enabled = typer.confirm("Enable content optimization?", default=optimization_enabled)
            if sample_data is None:
                do_sample_data = typer.confirm("Import sample data for quick testing?", default=True)
            else:
                do_sample_data = sample_data
        else:
            if sample_data is not None:
                do_sample_data = sample_data

        # Environment detection
        console.print()
        _show_env_status(
            ollama_url=ollama_url,
            searxng_url=searxng_url,
            qdrant_url=qdrant_url if kbase_mode == "qdrant" else None,
        )

        # Build config by merging defaults with user choices
        config = dict(DEFAULT_CONFIG)
        config["searxng_url"] = searxng_url
        config["ollama_url"] = ollama_url
        config["embedding_model"] = embedding_model
        config["kbase_mode"] = kbase_mode
        if kbase_mode == "qdrant":
            config["qdrant_url"] = qdrant_url
        config["iterative_enabled"] = iterative_enabled
        config["hybrid_search"] = hybrid_search
        config["optimization_enabled"] = optimization_enabled

        # Write config
        os.makedirs(os.path.dirname(config_path), exist_ok=True)
        with open(config_path, "w") as f:
            json.dump(config, f, indent=2)

        console.print(f"[green]✓[/green] Config written to {config_path}")

        # Show config summary
        summary_table = Table(title="Configuration Summary")
        summary_table.add_column("Setting", style="cyan")
        summary_table.add_column("Value", style="green")
        for key in [
            "searxng_url", "ollama_url", "embedding_model",
            "kbase_mode", "iterative_enabled", "hybrid_search",
            "optimization_enabled",
        ]:
            summary_table.add_row(key, str(config[key]))
        if kbase_mode == "qdrant":
            summary_table.add_row("qdrant_url", config.get("qdrant_url", ""))
        console.print(summary_table)

        # Sample data import
        if do_sample_data:
            console.print("[dim]Sample data import: placeholder (not yet implemented).[/dim]")

        # Demo search
        if not skip_demo:
            if non_interactive:
                _run_demo_search(demo_query)
            else:
                run_demo = typer.confirm("Run a demo search?", default=True)
                if run_demo:
                    _run_demo_search(demo_query)

        log_command_success(
            "ksearch.cli.init",
            summary={
                "subcommand": "init",
                "config_path": config_path,
                "kbase_mode": kbase_mode,
                "non_interactive": non_interactive,
            },
        )

    except requests.RequestException as exc:
        logger.exception("Network error in init command")
        console.print(f"[red]Network error: {exc}[/red]")
        log_command_failure("ksearch.cli.init", error=exc, summary={"subcommand": "init"})
        raise typer.Exit(1)
    except OSError as exc:
        logger.exception("File error in init command")
        console.print(f"[red]File error: {exc}[/red]")
        log_command_failure("ksearch.cli.init", error=exc, summary={"subcommand": "init"})
        raise typer.Exit(1)
    except Exception as exc:
        logger.exception("Unexpected error in init command")
        console.print(f"[red]Init failed: {type(exc).__name__}: {exc}[/red]")
        log_command_failure("ksearch.cli.init", error=exc, summary={"subcommand": "init"})
        raise typer.Exit(1)


def _run_demo_search(query: str) -> None:
    """Run a demo search to showcase ksearch capabilities."""
    console.print(Panel(
        f"[bold]Demo Search[/bold]\n\nQuery: [cyan]{query}[/cyan]\n\n"
        "[dim]This would run: ksearch search \"{query}\"[/dim]\n"
        "[dim]Run this manually after setup to verify everything works.[/dim]",
        title="Demo",
    ))


def register_init_commands(app: typer.Typer) -> None:
    """Register init and quickstart commands on the app."""

    @app.command("init")
    def init_cmd(
        non_interactive: bool = typer.Option(
            False, "--non-interactive", "-y", help="Use all defaults, skip prompts."
        ),
        skip_demo: bool = typer.Option(
            False, "--skip-demo", help="Skip the demo search at the end."
        ),
    ) -> None:
        """Interactive setup wizard for ksearch configuration."""
        _run_init_logic(
            non_interactive=non_interactive,
            skip_demo=skip_demo,
        )

    @app.command("quickstart")
    def quickstart_cmd(
        query: str = typer.Option(
            "Python asyncio tutorial", "--query", "-q", help="Demo search query."
        ),
    ) -> None:
        """One-command setup with defaults, sample data, and demo search."""
        _run_init_logic(
            non_interactive=True,
            skip_demo=False,
            demo_query=query,
            sample_data=True,
        )
