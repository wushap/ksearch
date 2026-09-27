"""Search command registration for ksearch CLI."""

import logging
from typing import Optional

import requests
import typer
from rich.panel import Panel

from ksearch.cache_layer import CacheManager
from ksearch.cli_common import (
    build_kbase,
    console,
    examples_callback,
    kbase_results_to_entries,
    resolve_search_runtime_config,
)
from ksearch.configuration import DEFAULT_CONFIG, load_config, merge_config
from ksearch.converter import ContentConverter
from ksearch.debug_logging import (
    log_command_failure,
    log_command_start,
    log_command_success,
)
from ksearch.iterative_flow.engine import IterativeSearchEngine
from ksearch.output import format_cards, format_markdown, format_paths, format_rich
from ksearch.searching import SearchEngine
from ksearch.searxng import SearXNGClient

logger = logging.getLogger(__name__)


def register_search_command(app: typer.Typer) -> None:
    """Register the top-level search command."""

    @app.command()
    def search(
        keyword: str,
        output_format: str = typer.Option(None, "--format", "-f", help="Output format: markdown or path"),
        output_style: str = typer.Option(None, "--output", "-o", help="Output style: cards, markdown, or path"),
        sort_by: str = typer.Option(None, "--sort", help="Sort results: relevance, date, or source"),
        time_range: str = typer.Option(None, "--time-range", "-t", help="Time range: day/week/month/year"),
        max_results: int = typer.Option(None, "--max-results", "-m", help="Max results"),
        searxng_url: str = typer.Option(None, "--searxng-url", "-s", help="SearXNG URL"),
        store_dir: str = typer.Option(None, "--store-dir", "-d", help="Store directory"),
        index_db: str = typer.Option(None, "--index-db", help="Index database path"),
        timeout: int = typer.Option(None, "--timeout", help="Request timeout"),
        no_cache: Optional[bool] = typer.Option(None, "--no-cache/--cache", help="Skip cache and force network"),
        only_cache: Optional[bool] = typer.Option(None, "--only-cache/--no-only-cache", help="Only search cache"),
        kbase_mode: str = typer.Option(None, "--kbase", help="Include kbase search: chroma, qdrant, or none"),
        kbase_dir: str = typer.Option(None, "--kbase-dir", help="Knowledge base directory"),
        qdrant_url: str = typer.Option(None, "--qdrant-url", help="Qdrant URL"),
        embedding_mode: str = typer.Option(None, "--embedding-mode", help="Embedding backend: ollama, sentence-transformers, or simple"),
        embedding_model: str = typer.Option(None, "--embedding-model", help="Embedding model"),
        embedding_dimension: int = typer.Option(None, "--embedding-dimension", help="Embedding dimension"),
        ollama_url: str = typer.Option(None, "--ollama-url", help="Ollama URL"),
        allow_embedding_fallback: Optional[bool] = typer.Option(
            None,
            "--allow-embedding-fallback/--strict-embedding",
            help="Allow fallback to sentence-transformers or simple hash embeddings",
        ),
        iterative: Optional[bool] = typer.Option(None, "--iterative/--no-iterative", help="Enable iterative kbase-first search"),
        hybrid: Optional[bool] = typer.Option(None, "--hybrid/--no-hybrid", help="Enable hybrid BM25+vector search"),
        rerank: Optional[bool] = typer.Option(None, "--rerank/--no-rerank", help="Enable Ollama-based re-ranking"),
        verbose: Optional[bool] = typer.Option(None, "--verbose/--no-verbose", "-v", help="Verbose output"),
        examples: bool = typer.Option(
            False, "--examples", callback=examples_callback("search"),
            is_eager=True, help="Show usage examples and exit",
        ),
    ):
        """Search for keyword in cache, kbase, and/or network."""
        try:
            file_config = load_config("~/.ksearch/config.json")

            cli_args = {}
            if no_cache is not None:
                cli_args["no_cache"] = no_cache
            if only_cache is not None:
                cli_args["only_cache"] = only_cache
            if verbose is not None:
                cli_args["verbose"] = verbose
            if iterative is not None:
                cli_args["iterative_enabled"] = iterative
            if hybrid is not None:
                cli_args["hybrid_search"] = hybrid
            if rerank is not None:
                cli_args["rerank_enabled"] = rerank
            if allow_embedding_fallback is not None:
                cli_args["allow_embedding_fallback"] = allow_embedding_fallback
            if sort_by is not None:
                cli_args["sort_by"] = sort_by
            if output_style is not None:
                cli_args["output_style"] = output_style
            optional_values = {
                "format": output_format,
                "time_range": time_range,
                "max_results": max_results,
                "searxng_url": searxng_url,
                "store_dir": store_dir,
                "index_db": index_db,
                "timeout": timeout,
                "kbase_mode": kbase_mode,
                "kbase_dir": kbase_dir,
                "qdrant_url": qdrant_url,
                "embedding_mode": embedding_mode,
                "embedding_model": embedding_model,
                "embedding_dimension": embedding_dimension,
                "ollama_url": ollama_url,
            }
            for key, value in optional_values.items():
                if value is not None:
                    cli_args[key] = value

            config = merge_config(cli_args, file_config, DEFAULT_CONFIG)
            explicit_flags = set()
            if kbase_mode is not None and kbase_mode != "none":
                explicit_flags.add("kbase")
            if iterative is True:
                explicit_flags.add("iterative")
            if rerank is True:
                explicit_flags.add("rerank")
            log_command_start(
                "ksearch.cli.search",
                config_snapshot=config,
                command_context={
                    "keyword": keyword,
                    "format": config["format"],
                    "verbose": config.get("verbose", False),
                    "no_cache": config.get("no_cache", False),
                    "only_cache": config.get("only_cache", False),
                    "only_kbase": config.get("only_kbase", False),
                    "kbase_mode": config.get("kbase_mode"),
                },
            )

            config, capability_degradations = resolve_search_runtime_config(config, explicit_flags)
            cache = CacheManager(config["index_db"], config["store_dir"])
            searxng = SearXNGClient(config["searxng_url"], config["timeout"])
            converter = ContentConverter(config["timeout"])
            engine = SearchEngine(cache, searxng, converter)

            if config.get("verbose", False):
                console.print(Panel(f"Searching: {keyword}", title="ksearch"))
                for degradation in capability_degradations:
                    console.print(
                        f"[yellow]{degradation['feature']} auto-disabled:[/yellow] {degradation['reason']}"
                    )

            iterative_enabled = config.get("iterative_enabled") and not config.get("only_cache", False) and not config.get("only_kbase", False)
            backend_failures = []

            if iterative_enabled:
                kbase_mode_value = config.get("kbase_mode")
                if not kbase_mode_value or kbase_mode_value == "none":
                    message = "Iterative search requires --kbase mode (chroma or qdrant)"
                    console.print(f"[red]{message}[/red]")
                    log_command_failure(
                        "ksearch.cli.search",
                        error=message,
                        summary={"keyword": keyword, "iterative_enabled": iterative_enabled},
                    )
                    raise typer.Exit(1)
                try:
                    kbase = build_kbase(config)
                    iterative_engine = IterativeSearchEngine(kbase, searxng, converter, cache, config)
                    all_results = iterative_engine.search(keyword)
                    if config.get("verbose", False):
                        console.print(f"[green]✓[/green] Iterative search: {len(all_results)} results")
                except requests.RequestException as exc:
                    logger.exception("Network error in iterative search")
                    console.print(f"[red]Network error (embedding service unreachable): {exc}[/red]")
                    log_command_failure(
                        "ksearch.cli.search",
                        error=exc,
                        summary={"keyword": keyword, "iterative_enabled": iterative_enabled},
                    )
                    raise typer.Exit(1)
                except OSError as exc:
                    logger.exception("Storage error in iterative search")
                    console.print(f"[red]Storage error: {exc}[/red]")
                    log_command_failure(
                        "ksearch.cli.search",
                        error=exc,
                        summary={"keyword": keyword, "iterative_enabled": iterative_enabled},
                    )
                    raise typer.Exit(1)
                except Exception as exc:
                    logger.exception("Unexpected error in iterative search")
                    console.print(f"[red]Iterative search error: {exc}[/red]")
                    log_command_failure(
                        "ksearch.cli.search",
                        error=exc,
                        summary={"keyword": keyword, "iterative_enabled": iterative_enabled},
                    )
                    raise typer.Exit(1)
            else:
                all_results = []
                kbase_mode_value = config.get("kbase_mode")
                if kbase_mode_value and kbase_mode_value != "none":
                    try:
                        kbase = build_kbase(config)
                        kbase_results = kbase.search(keyword, top_k=config.get("kbase_top_k", 5))
                        if kbase_results and config.get("verbose", False):
                            console.print(f"[cyan]kbase: {len(kbase_results)} results[/cyan]")
                        all_results.extend(kbase_results_to_entries(kbase_results))
                    except (requests.RequestException, OSError) as exc:
                        logger.warning("kbase search failed: %s", exc)
                        backend_failures.append({"component": "kbase", "message": str(exc)})
                        if config.get("verbose", False):
                            console.print(f"[yellow]kbase search failed: {exc}[/yellow]")

                if not config.get("only_kbase", False):
                    try:
                        web_results = engine.search(keyword, config)
                        if web_results and config.get("verbose", False):
                            console.print(f"[cyan]Web: {len(web_results)} results[/cyan]")
                        all_results.extend(web_results)
                    except (requests.RequestException, OSError) as exc:
                        logger.warning("web search failed: %s", exc)
                        backend_failures.append({"component": "web", "message": str(exc)})
                        if config.get("verbose", False):
                            console.print(f"[red]Web search error: {exc}[/red]")

            # Apply sorting
            effective_sort = config.get("sort_by", "relevance")
            if effective_sort == "date":
                all_results.sort(key=lambda r: r.cached_date or "", reverse=True)
            elif effective_sort == "source":
                all_results.sort(key=lambda r: r.source or "")

            # Determine output style (--output takes precedence over --format)
            effective_output = config.get("output_style") or config.get("format", "cards")

            if effective_output == "cards":
                format_rich(all_results, keyword, console)
            elif effective_output == "path":
                console.print(format_paths(all_results))
            else:
                console.print(format_markdown(all_results, keyword))

            if config.get("verbose", False):
                console.print(f"[green]✓[/green] Total: {len(all_results)} results")

            # Save to history
            try:
                from ksearch.history import SearchHistory
                hist = SearchHistory()
                hist.add(keyword, len(all_results), effective_output)
            except Exception:
                pass  # history is non-critical

            summary = {
                "keyword": keyword,
                "result_count": len(all_results),
                "iterative_enabled": iterative_enabled,
                "kbase_mode": config.get("kbase_mode"),
                "format": config["format"],
            }
            context_updates = None
            if backend_failures:
                summary["backend_failures"] = backend_failures
                context_updates = {"backend_failures": backend_failures}
            if capability_degradations:
                summary["capability_degradations"] = capability_degradations
                context_updates = {
                    **(context_updates or {}),
                    "capability_degradations": capability_degradations,
                }

            log_command_success(
                "ksearch.cli.search",
                summary=summary,
                context_updates=context_updates,
            )
        except typer.Exit:
            raise
        except RuntimeError as exc:
            console.print(f"[red]{exc}[/red]")
            log_command_failure(
                "ksearch.cli.search",
                error=exc,
                summary={"keyword": keyword},
            )
            raise typer.Exit(1)
        except ValueError as exc:
            console.print(f"[red]{exc}[/red]")
            log_command_failure(
                "ksearch.cli.search",
                error=exc,
                summary={"keyword": keyword},
            )
            raise typer.Exit(1)
        except requests.RequestException as exc:
            logger.exception("Network error in search command")
            console.print(f"[red]Network error: {exc}[/red]")
            console.print("[dim]Check that SearXNG is running (docker compose up -d) and reachable.[/dim]")
            log_command_failure(
                "ksearch.cli.search",
                error=exc,
                summary={"keyword": keyword},
            )
            raise typer.Exit(1)
        except OSError as exc:
            logger.exception("Storage error in search command")
            console.print(f"[red]Storage error: {exc}[/red]")
            console.print("[dim]Check that the store directory and index database are accessible.[/dim]")
            log_command_failure(
                "ksearch.cli.search",
                error=exc,
                summary={"keyword": keyword},
            )
            raise typer.Exit(1)
        except Exception as exc:
            logger.exception("Unexpected error in search command")
            console.print(f"[red]Unexpected error: {type(exc).__name__}[/red]")
            console.print("[dim]Try running with --verbose for details, or check that SearXNG is running (docker compose up -d)[/dim]")
            log_command_failure(
                "ksearch.cli.search",
                error=exc,
                summary={"keyword": keyword},
            )
            raise typer.Exit(1)


__all__ = ["SearchEngine", "register_search_command"]
