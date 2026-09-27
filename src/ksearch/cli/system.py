"""System and admin command registration for ksearch CLI."""

import logging

import typer

from ksearch.cli_common import examples_callback

logger = logging.getLogger(__name__)


def register_stats_command(app: typer.Typer) -> None:
    @app.command("stats")
    def stats_cmd(
        store_dir: str = typer.Option("~/.ksearch/store", "--store-dir", "-d", help="Store directory"),
        index_db: str = typer.Option("~/.ksearch/index.db", "--index-db", help="Index database path"),
        kbase_mode: str = typer.Option("chroma", "--kbase-mode", help="kbase mode: chroma or qdrant"),
        kbase_dir: str = typer.Option("~/.ksearch/kbase", "--kbase-dir", help="kbase directory"),
        qdrant_url: str = typer.Option("http://localhost:6333", "--qdrant-url", help="Qdrant URL"),
        embedding_model: str = typer.Option("nomic-embed-text", "--embedding-model", help="Embedding model"),
        embedding_dimension: int = typer.Option(768, "--embedding-dimension", help="Embedding dimension"),
        ollama_url: str = typer.Option("http://localhost:11434", "--ollama-url", help="Ollama URL"),
        output_format: str = typer.Option("table", "--format", "-f", help="Output format: table, json, yaml, or markdown"),
    ):
        """Show unified cache and kbase statistics."""
        import requests

        from ksearch.cache_layer import CacheManager
        from ksearch.cli_common import VALID_FORMATS, build_stats_table, console, format_size, format_stats
        if output_format not in VALID_FORMATS:
            console.print(f"[red]Unknown format '{output_format}'. Valid: {', '.join(sorted(VALID_FORMATS))}[/red]")
            raise typer.Exit(1)
        from ksearch.configuration import expand_path
        from ksearch.debug_logging import log_command_failure, log_command_start, log_command_success
        from ksearch.knowledge.base import KnowledgeBase

        log_command_start(
            "ksearch.cli.stats",
            config_snapshot={
                "store_dir": store_dir,
                "index_db": index_db,
                "kbase_mode": kbase_mode,
                "kbase_dir": kbase_dir,
                "qdrant_url": qdrant_url,
                "embedding_model": embedding_model,
                "embedding_dimension": embedding_dimension,
                "ollama_url": ollama_url,
            },
            command_context={"subcommand": "stats"},
        )
        try:
            cache = CacheManager(expand_path(index_db), expand_path(store_dir))
            cache_stats = cache.stats()

            try:
                kbase = KnowledgeBase(
                    mode=kbase_mode,
                    persist_dir=kbase_dir,
                    qdrant_url=qdrant_url if kbase_mode == "qdrant" else None,
                    embedding_model=embedding_model,
                    embedding_dimension=embedding_dimension,
                    ollama_url=ollama_url,
                )
                kbase_stats = kbase.stats()
            except ImportError as exc:
                console.print(f"[yellow]kbase unavailable: {exc}[/yellow]")
                console.print("[dim]Showing cache-only stats. Install with: uv pip install -e '.[all]'[/dim]")
                kbase_stats = {"total_entries": 0, "source_file_count": 0, "total_size_bytes": 0, "mode": kbase_mode, "embedding_model": "N/A", "sources": {}}

            overview_rows = [
                ("Cache entries", str(cache_stats.get("total_entries", 0))),
                ("kbase entries", str(kbase_stats.get("total_entries", 0))),
                ("Total knowledge items", str(cache_stats.get("total_entries", 0) + kbase_stats.get("total_entries", 0))),
                ("Keyword variety", str(cache_stats.get("keyword_count", 0))),
                ("kbase source files", str(kbase_stats.get("source_file_count", 0))),
                ("Total size", format_size(cache_stats.get("total_size_bytes", 0) + kbase_stats.get("total_size_bytes", 0))),
            ]
            console.print(format_stats(overview_rows, "Overview", output_format))

            cache_rows = [
                ("Entries", str(cache_stats.get("total_entries", 0))),
                ("Keyword count", str(cache_stats.get("keyword_count", 0))),
                ("Total size", format_size(cache_stats.get("total_size_bytes", 0))),
                ("Missing files", str(cache_stats.get("missing_files", 0))),
                ("Top domains", ", ".join(f"{name}:{count}" for name, count in list(cache_stats.get("domains", {}).items())[:5]) or "N/A"),
                ("Engines", ", ".join(f"{name}:{count}" for name, count in list(cache_stats.get("engines", {}).items())[:5]) or "N/A"),
            ]
            console.print(format_stats(cache_rows, "Cache Stats", output_format))

            kbase_rows = [
                ("Entries", str(kbase_stats.get("total_entries", 0))),
                ("Source files", str(kbase_stats.get("source_file_count", 0))),
                ("Total size", format_size(kbase_stats.get("total_size_bytes", 0))),
                ("Mode", kbase_stats.get("mode", "unknown")),
                ("Embedding model", kbase_stats.get("embedding_model", "unknown")),
                ("Embedding dimension", str(kbase_stats.get("embedding_dimension", "unknown"))),
                ("Sources", ", ".join(f"{name}:{count}" for name, count in list(kbase_stats.get("sources", {}).items())[:5]) or "N/A"),
            ]
            console.print(format_stats(kbase_rows, "kbase stats", output_format))
            log_command_success(
                "ksearch.cli.stats",
                summary={
                    "subcommand": "stats",
                    "cache_entries": cache_stats.get("total_entries", 0),
                    "kbase_entries": kbase_stats.get("total_entries", 0),
                },
            )
        except requests.RequestException as exc:
            logger.exception("Network error in stats command")
            console.print(f"[red]Network error: {exc}[/red]")
            console.print("[dim]Check that Qdrant/Ollama services are reachable.[/dim]")
            log_command_failure(
                "ksearch.cli.stats",
                error=exc,
                summary={"subcommand": "stats"},
            )
            raise typer.Exit(1)
        except OSError as exc:
            logger.exception("Storage error in stats command")
            console.print(f"[red]Storage error: {exc}[/red]")
            console.print("[dim]Check that the cache database and kbase storage are accessible.[/dim]")
            log_command_failure(
                "ksearch.cli.stats",
                error=exc,
                summary={"subcommand": "stats"},
            )
            raise typer.Exit(1)
        except Exception as exc:
            logger.exception("Unexpected error in stats command")
            console.print(f"[red]Failed to retrieve stats: {type(exc).__name__}[/red]")
            console.print("[dim]Check that the cache database is accessible and not corrupted.[/dim]")
            log_command_failure(
                "ksearch.cli.stats",
                error=exc,
                summary={"subcommand": "stats"},
            )
            raise typer.Exit(1)


def register_config_command(app: typer.Typer) -> None:
    @app.command("config")
    def config_cmd(
        init: bool = typer.Option(False, "--init", help="Initialize default config"),
        show: bool = typer.Option(False, "--show", help="Show current config"),
        searxng_url: str = typer.Option(None, "--searxng-url", "-s", help="Set SearXNG URL"),
        kbase_mode: str = typer.Option(None, "--kbase-mode", help="Set kbase mode"),
        kbase_dir: str = typer.Option(None, "--kbase-dir", help="Set kbase directory"),
        embedding_model: str = typer.Option(None, "--embedding-model", help="Set embedding model"),
        embedding_dimension: int = typer.Option(None, "--embedding-dimension", help="Set embedding dimension"),
        ollama_url: str = typer.Option(None, "--ollama-url", help="Set Ollama URL"),
    ):
        """Manage configuration."""
        import json
        import os

        from rich.table import Table

        from ksearch.cli_common import console
        from ksearch.configuration import expand_path, init_default_config, load_config
        from ksearch.debug_logging import log_command_failure, log_command_start, log_command_success

        config_path = expand_path("~/.ksearch/config.json")
        log_command_start(
            "ksearch.cli.config",
            config_snapshot={
                "config_path": config_path,
                "searxng_url": searxng_url,
                "kbase_mode": kbase_mode,
                "kbase_dir": kbase_dir,
                "embedding_model": embedding_model,
                "embedding_dimension": embedding_dimension,
                "ollama_url": ollama_url,
            },
            command_context={"subcommand": "config", "init": init, "show": show},
        )
        try:
            if init:
                if os.path.isfile(config_path):
                    console.print(f"[yellow]Config already exists at {config_path}. Overwriting with defaults.[/yellow]")
                init_default_config(config_path)
                console.print(f"[green]✓[/green] Config initialized at {config_path}")
                log_command_success(
                    "ksearch.cli.config",
                    summary={"subcommand": "config", "action": "init"},
                )
                return

            if show:
                config = load_config(config_path)
                table = Table(title="Current Configuration")
                table.add_column("Key", style="cyan")
                table.add_column("Value", style="green")
                for key, value in config.items():
                    table.add_row(key, str(value))
                console.print(table)
                log_command_success(
                    "ksearch.cli.config",
                    summary={
                        "subcommand": "config",
                        "action": "show",
                        "key_count": len(config),
                    },
                )
                return

            config = {}
            if os.path.exists(config_path):
                with open(config_path, "r") as handle:
                    config = json.load(handle)

            if searxng_url:
                config["searxng_url"] = searxng_url
            if kbase_mode:
                config["kbase_mode"] = kbase_mode
            if kbase_dir:
                config["kbase_dir"] = kbase_dir
            if embedding_model:
                config["embedding_model"] = embedding_model
            if embedding_dimension is not None:
                config["embedding_dimension"] = embedding_dimension
            if ollama_url:
                config["ollama_url"] = ollama_url

            if config:
                os.makedirs(os.path.dirname(config_path), exist_ok=True)
                with open(config_path, "w") as handle:
                    json.dump(config, handle, indent=2)
                console.print(f"[green]✓[/green] Config updated at {config_path}")
                log_command_success(
                    "ksearch.cli.config",
                    summary={
                        "subcommand": "config",
                        "action": "update",
                        "key_count": len(config),
                    },
                )
            else:
                console.print("[yellow]No changes[/yellow]")
                log_command_success(
                    "ksearch.cli.config",
                    summary={"subcommand": "config", "action": "noop"},
                )
        except json.JSONDecodeError as exc:
            logger.exception("JSON parse error in config command")
            console.print(f"[red]Config file is not valid JSON: {exc}[/red]")
            log_command_failure(
                "ksearch.cli.config",
                error=exc,
                summary={"subcommand": "config"},
            )
            raise typer.Exit(1)
        except OSError as exc:
            logger.exception("File error in config command")
            console.print(f"[red]File error: {exc}[/red]")
            log_command_failure(
                "ksearch.cli.config",
                error=exc,
                summary={"subcommand": "config"},
            )
            raise typer.Exit(1)
        except Exception as exc:
            logger.exception("Unexpected error in config command")
            console.print(f"[red]{exc}[/red]")
            log_command_failure(
                "ksearch.cli.config",
                error=exc,
                summary={"subcommand": "config"},
            )
            raise typer.Exit(1)


def register_health_command(app: typer.Typer) -> None:
    @app.command("health")
    def health_check(
        ollama_url: str = typer.Option(None, "--ollama-url", help="Ollama URL"),
        examples: bool = typer.Option(
            False, "--examples",
            callback=examples_callback("health"),
            is_eager=True,
            help="Show usage examples and exit",
        ),
    ):
        """Check health of all services."""
        import requests

        from rich.table import Table

        from ksearch.cli_common import console, friendly_error_message
        from ksearch.configuration import load_config as _load
        from ksearch.debug_logging import log_command_failure, log_command_start, log_command_success
        from ksearch.embeddings import EmbeddingGenerator

        _cfg = _load("~/.ksearch/config.json")
        ollama_url = ollama_url or _cfg.get("ollama_url", "http://localhost:11434")
        searxng_url = _cfg.get("searxng_url", "http://localhost:48888")
        log_command_start(
            "ksearch.cli.health",
            config_snapshot={"ollama_url": ollama_url},
            command_context={"subcommand": "health"},
        )
        try:
            embedder = EmbeddingGenerator(ollama_url=ollama_url)
            health = embedder.health_check()

            table = Table(title="Service Health")
            table.add_column("Service", style="cyan")
            table.add_column("Status", style="green")
            table.add_column("Details", style="dim")

            status = "[green]✓[/green]" if health.get("ollama") else "[red]✗[/red]"
            details = ""
            if health.get("ollama_models"):
                details = f"Models: {', '.join(health['ollama_models'][:3])}"
            if health.get("ollama_error"):
                details = health["ollama_error"]
            table.add_row("Ollama", status, details)

            status = "[green]✓[/green]" if health.get("sentence_transformers") else "[red]✗[/red]"
            table.add_row("Sentence Transformers", status, "Local fallback")
            table.add_row("Simple Embedder", "[green]✓[/green]", "Always available")

            searxng_ok = False
            try:
                response = requests.get(f"{searxng_url}/search?q=test&format=json", timeout=5)
                searxng_ok = response.status_code == 200
                status = "[green]✓[/green]" if searxng_ok else "[red]✗[/red]"
                table.add_row("SearXNG", status, searxng_url)
            except requests.RequestException as exc:
                table.add_row("SearXNG", "[red]✗[/red]", str(exc)[:50])

            console.print(table)
            log_command_success(
                "ksearch.cli.health",
                summary={
                    "subcommand": "health",
                    "ollama": bool(health.get("ollama")),
                    "sentence_transformers": bool(health.get("sentence_transformers")),
                    "searxng": searxng_ok,
                },
            )
        except requests.RequestException as exc:
            logger.exception("Network error in health check")
            console.print(f"[red]Network error: {exc}[/red]")
            console.print("[dim]Check that Docker services are running (docker compose up -d).[/dim]")
            log_command_failure(
                "ksearch.cli.health",
                error=exc,
                summary={"subcommand": "health"},
            )
            raise typer.Exit(1)
        except OSError as exc:
            logger.exception("Storage/IO error in health check")
            console.print(f"[red]IO error: {exc}[/red]")
            log_command_failure(
                "ksearch.cli.health",
                error=exc,
                summary={"subcommand": "health"},
            )
            raise typer.Exit(1)
        except Exception as exc:
            logger.exception("Unexpected error in health check")
            console.print(f"[red]Health check failed: {type(exc).__name__}[/red]")
            console.print("[dim]Check that Docker services are running (docker compose up -d).[/dim]")
            log_command_failure(
                "ksearch.cli.health",
                error=exc,
                summary={"subcommand": "health"},
            )
            raise typer.Exit(1)


def register_doctor_command(app: typer.Typer) -> None:
    @app.command("doctor")
    def doctor_cmd():
        """Run environment diagnostics and suggest fixes."""
        import json
        import os
        import shutil

        import requests

        from ksearch.cli_common import console, friendly_error_message
        from ksearch.configuration import expand_path, load_config

        checks_passed = 0
        checks_failed = 0

        def check(name: str, ok: bool, detail: str = "", suggestion: str = "") -> None:
            nonlocal checks_passed, checks_failed
            if ok:
                checks_passed += 1
                console.print(f"  [green]✓[/green] {name}")
                if detail:
                    console.print(f"    [dim]{detail}[/dim]")
            else:
                checks_failed += 1
                console.print(f"  [red]✗[/red] {name}")
                if detail:
                    console.print(f"    [dim]{detail}[/dim]")
                if suggestion:
                    console.print(f"    [yellow]Suggestion: {suggestion}[/yellow]")

        console.print("[bold]ksearch doctor[/bold]\n")

        # --- Config ---
        console.print("[cyan]Configuration[/cyan]")
        config_path = expand_path("~/.ksearch/config.json")
        if os.path.isfile(config_path):
            try:
                config = load_config(config_path)
                check("Config file", True, f"{config_path} ({len(config)} keys)")
            except Exception as exc:
                cause, suggestion = friendly_error_message(exc)
                check("Config file", False, cause, suggestion)
                config = {}
        else:
            check("Config file", False, "Not found", "Run: ksearch config --init")
            config = {}

        # --- SearXNG ---
        console.print("\n[cyan]SearXNG[/cyan]")
        searxng_url = config.get("searxng_url", "http://localhost:48888")
        try:
            resp = requests.get(f"{searxng_url}/search?q=test&format=json", timeout=5)
            check("SearXNG", resp.status_code == 200, searxng_url)
        except Exception as exc:
            cause, suggestion = friendly_error_message(exc)
            check("SearXNG", False, f"{searxng_url}: {cause}", suggestion)

        # --- Ollama ---
        console.print("\n[cyan]Ollama[/cyan]")
        ollama_url = config.get("ollama_url", "http://localhost:11434")
        try:
            resp = requests.get(f"{ollama_url}/api/tags", timeout=5)
            if resp.status_code == 200:
                models = [m["name"] for m in resp.json().get("models", [])]
                check("Ollama", True, f"{ollama_url} ({len(models)} models)")
            else:
                check("Ollama", False, f"HTTP {resp.status_code}", "Check Ollama service status")
        except Exception as exc:
            cause, suggestion = friendly_error_message(exc)
            check("Ollama", False, f"{ollama_url}: {cause}", suggestion)

        # --- kbase backend ---
        kbase_mode = config.get("kbase_mode")
        if kbase_mode and kbase_mode != "none":
            console.print(f"\n[cyan]kbase ({kbase_mode})[/cyan]")
            if kbase_mode == "qdrant":
                qdrant_url = (config.get("qdrant_url") or "http://localhost:6333").rstrip("/")
                try:
                    resp = requests.get(f"{qdrant_url}/collections", timeout=5)
                    check("Qdrant", resp.status_code == 200, qdrant_url)
                except Exception as exc:
                    cause, suggestion = friendly_error_message(exc)
                    check("Qdrant", False, f"{qdrant_url}: {cause}", suggestion)
            elif kbase_mode == "chroma":
                try:
                    import chromadb  # noqa: F401
                    check("ChromaDB", True)
                except ImportError as exc:
                    cause, suggestion = friendly_error_message(exc)
                    check("ChromaDB", False, cause, suggestion)

        # --- Disk space ---
        console.print("\n[cyan]Disk space[/cyan]")
        store_dir = expand_path(config.get("store_dir", "~/.ksearch/store"))
        store_parent = os.path.dirname(store_dir)
        if os.path.isdir(store_parent):
            usage = shutil.disk_usage(store_parent)
            free_gb = usage.free / (1024 ** 3)
            ok = free_gb >= 1.0
            check(
                "Store directory",
                ok,
                f"{store_parent}: {free_gb:.1f} GB free",
                "Free up disk space" if not ok else "",
            )
        else:
            check("Store directory", True, f"{store_parent} (will be created on first use)")

        # --- Summary ---
        console.print()
        if checks_failed == 0:
            console.print(f"[green bold]All {checks_passed} checks passed.[/green bold]")
        else:
            console.print(
                f"[yellow]{checks_passed} passed, {checks_failed} failed.[/yellow]"
            )
            raise typer.Exit(1)


__all__ = [
    "CacheManager",
    "EmbeddingGenerator",
    "KnowledgeBase",
    "register_config_command",
    "register_doctor_command",
    "register_health_command",
    "register_stats_command",
]
