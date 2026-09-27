"""Shared helpers for ksearch CLI modules."""

from __future__ import annotations

import copy
import json

import requests
import typer
from rich.console import Console
from rich.table import Table

from ksearch.embeddings import build_kbase_embedding_function
from ksearch.knowledge.base import KnowledgeBase
from ksearch.models import ResultEntry


console = Console()

VALID_FORMATS = {"table", "json", "yaml", "markdown"}


def friendly_error_message(exc: Exception) -> tuple[str, str]:
    """Map common exception types to (cause, suggestion) pairs."""
    if isinstance(exc, requests.ConnectionError):
        return (
            "Cannot connect to the service",
            "Check that the service is running: docker compose up -d",
        )
    if isinstance(exc, requests.Timeout):
        return (
            "Request timed out",
            "Increase --timeout or check network connectivity",
        )
    if isinstance(exc, requests.HTTPError) and exc.response is not None:
        code = exc.response.status_code
        if code == 401:
            return (f"HTTP {code}: Unauthorized", "Check API key or authentication settings")
        if code == 403:
            return (f"HTTP {code}: Forbidden", "Check permissions for this resource")
        if code == 404:
            return (f"HTTP {code}: Not Found", "Check the URL configuration")
        if code >= 500:
            return (f"HTTP {code}: Server error", "The server is having issues; try again later")
        return (f"HTTP {code}", "Check the request and server configuration")
    if isinstance(exc, ConnectionRefusedError):
        return (
            "Connection refused",
            "The service is not running or not accepting connections on this port",
        )
    if isinstance(exc, OSError):
        msg = str(exc).lower()
        if "permission denied" in msg:
            return (
                "Permission denied",
                "Check file permissions or run with appropriate privileges",
            )
        if "no such file" in msg or "not found" in msg:
            return (
                "File or directory not found",
                "Check the path and ensure the service has been initialized",
            )
        return (str(exc), "Check file paths and permissions")
    if isinstance(exc, json.JSONDecodeError):
        return (
            "Invalid JSON format",
            "Check the file syntax or reinitialize with: ksearch config --init",
        )
    if isinstance(exc, (ImportError, ModuleNotFoundError)):
        return (
            "Missing dependency",
            "Install with: uv pip install -e '.[all]'",
        )
    if isinstance(exc, ValueError):
        return (str(exc), "Check the input parameters")
    return (str(exc) or type(exc).__name__, "Run with --verbose for more details")


def format_error(
    title: str,
    message: str,
    cause: str | None = None,
    suggestion: str | None = None,
) -> str:
    """Build a Rich-formatted error block."""
    lines = [f"[red bold]Error: {title}[/red bold]", message]
    if cause:
        lines.append(f"[dim]Cause: {cause}[/dim]")
    if suggestion:
        lines.append(f"[yellow]Suggestion: {suggestion}[/yellow]")
    return "\n".join(lines)


def print_error(title: str, exc: Exception, show_traceback: bool = False) -> None:
    """Print a user-friendly error with cause and suggestion."""
    cause, suggestion = friendly_error_message(exc)
    console.print(format_error(title, str(exc), cause, suggestion))
    if show_traceback:
        import traceback
        console.print(f"[dim]{traceback.format_exc()}[/dim]")


def format_stats(
    rows: list[tuple[str, str]],
    title: str,
    output_format: str = "table",
) -> str:
    """Format stats rows for the given output format."""
    if output_format == "table":
        table = build_stats_table(title, rows)
        with console.capture() as capture:
            console.print(table)
        return capture.get()

    if output_format == "json":
        import json as _json
        return _json.dumps({metric: value for metric, value in rows}, indent=2)

    if output_format == "yaml":
        lines = [f"# {title}", ""]
        for metric, value in rows:
            lines.append(f"{metric}: {value}")
        return "\n".join(lines)

    if output_format == "markdown":
        lines = [f"## {title}", "", "| Metric | Value |", "| --- | --- |"]
        for metric, value in rows:
            lines.append(f"| {metric} | {value} |")
        return "\n".join(lines)

    return str(rows)


# ─── Command examples registry ────────────────────────────────────────

EXAMPLES: dict[str, list[str]] = {
    "search": [
        'ksearch search "python asyncio"              Basic search',
        'ksearch search "rust vs go" -f path          Output file paths only',
        'ksearch search "docker" -t week              Limit to past week',
        'ksearch search "ml papers" --kbase qdrant    Search knowledge base',
        'ksearch search "query" --iterative --kbase   Iterative kbase-first search',
        'ksearch search "term" --only-cache            Search local cache only',
        'ksearch search "term" --no-cache --verbose    Force network, verbose output',
    ],
    "stats": [
        "ksearch stats                                 Show all stats (table)",
        "ksearch stats -f json                         Stats as JSON",
        "ksearch stats --kbase-mode qdrant             Include Qdrant kbase stats",
    ],
    "config": [
        "ksearch config --init                         Initialize default config",
        "ksearch config --show                         Show current config",
        'ksearch config --searxng-url http://host:port Set SearXNG URL',
    ],
    "health": [
        "ksearch health                                Check all services",
        "ksearch health --ollama-url http://host:port  Custom Ollama URL",
    ],
    "doctor": [
        "ksearch doctor                                Run all diagnostic checks",
    ],
}


def examples_callback(command_name: str):
    """Return a Typer option callback that prints examples and exits."""

    def _callback(value: bool) -> None:
        if not value:
            return
        lines = EXAMPLES.get(command_name, [])
        if lines:
            console.print(f"\n[bold]Examples for ksearch {command_name}:[/bold]\n")
            for line in lines:
                console.print(f"  {line}")
            console.print()
        raise typer.Exit()

    return _callback


def format_size(num_bytes: int) -> str:
    """Format byte counts for human-readable output."""
    units = ["B", "KB", "MB", "GB", "TB"]
    size = float(num_bytes)
    for unit in units:
        if size < 1024 or unit == units[-1]:
            return f"{size:.1f} {unit}" if unit != "B" else f"{int(size)} B"
        size /= 1024


def _build_reranker(config: dict):
    """Build a ReRanker instance when rerank is enabled, or return None."""
    if not config.get("rerank_enabled", False):
        return None
    try:
        from ksearch.knowledge.reranker import ReRanker
        return ReRanker(
            model_name=config.get("rerank_model"),
            ollama_url=config.get("ollama_url", "http://localhost:11434"),
        )
    except Exception:
        return None


def _probe_kbase_backend(config: dict) -> tuple[bool, str | None]:
    """Return whether the configured kbase backend is available."""
    mode = config.get("kbase_mode")
    if not mode or mode == "none":
        return False, "kbase is disabled"

    if mode == "chroma":
        try:
            import chromadb  # noqa: F401
            return True, None
        except ImportError as exc:
            return False, str(exc)

    if mode == "qdrant":
        qdrant_url = (config.get("qdrant_url") or "http://localhost:6333").rstrip("/")
        try:
            response = requests.get(f"{qdrant_url}/collections", timeout=5)
        except Exception as exc:
            return False, str(exc)
        if response.status_code == 200:
            return True, None
        return False, f"Qdrant returned {response.status_code}: {response.text}"

    return False, f"Unknown kbase mode: {mode}"


def _probe_kbase_embedding(config: dict) -> tuple[bool, str | None]:
    """Return whether the configured embedding path is available."""
    try:
        embed = build_kbase_embedding_function(
            embedding_mode=config.get("embedding_mode", "ollama"),
            embedding_model=config.get("embedding_model", "nomic-embed-text"),
            embedding_dimension=config.get("embedding_dimension", 768),
            ollama_url=config.get("ollama_url", "http://localhost:11434"),
            allow_embedding_fallback=config.get("allow_embedding_fallback", False),
        )
        embed("ksearch capability probe")
        return True, None
    except Exception as exc:
        return False, str(exc)


def _probe_ollama_chat_model(
    model_name: str,
    ollama_url: str,
    api_format: str = "ollama",
) -> tuple[bool, str | None]:
    """Return whether the configured chat model is available."""
    from ksearch.content_optimization.ollama_client import OllamaChatClient

    health = OllamaChatClient(
        model=model_name,
        ollama_url=ollama_url,
        api_format=api_format,
    ).health_check()
    if not health.get("server_available"):
        return False, health.get("error") or f"chat API unavailable at {ollama_url}"
    if not health.get("model_available"):
        return False, f"model '{model_name}' not available on chat API"
    return True, None


def resolve_search_runtime_config(
    config: dict,
    explicit_flags: set[str] | None = None,
) -> tuple[dict, list[dict[str, str]]]:
    """Resolve effective search config by probing optional capabilities."""
    explicit_flags = explicit_flags or set()
    effective = copy.deepcopy(config)
    degradations: list[dict[str, str]] = []

    if effective.get("only_cache", False) and "kbase" not in explicit_flags:
        effective["kbase_mode"] = "none"
        effective["iterative_enabled"] = False
        effective["rerank_enabled"] = False
        effective["optimization_enabled"] = False
        return effective, degradations

    kbase_requested = bool(effective.get("kbase_mode")) and effective.get("kbase_mode") != "none"
    if kbase_requested:
        backend_ok, backend_reason = _probe_kbase_backend(effective)
        embedding_ok, embedding_reason = _probe_kbase_embedding(effective)
        if not backend_ok or not embedding_ok:
            reason = backend_reason if not backend_ok else embedding_reason
            if "iterative" in explicit_flags:
                raise RuntimeError(f"iterative requires available kbase: {reason}")
            if "kbase" in explicit_flags:
                raise RuntimeError(f"kbase requested via --kbase is unavailable: {reason}")
            if "rerank" in explicit_flags:
                raise RuntimeError(f"rerank requested via --rerank requires available kbase: {reason}")
            degradations.append({"feature": "kbase", "reason": reason or "unavailable"})
            effective["kbase_mode"] = "none"
            effective["iterative_enabled"] = False
            effective["rerank_enabled"] = False
            effective["optimization_enabled"] = False

    iterative_requested = bool(effective.get("iterative_enabled"))
    if iterative_requested and effective.get("kbase_mode") == "none":
        if "iterative" in explicit_flags:
            raise RuntimeError("iterative requires available kbase")
        degradations.append({"feature": "iterative", "reason": "kbase unavailable"})
        effective["iterative_enabled"] = False
        effective["optimization_enabled"] = False

    if effective.get("rerank_enabled") and effective.get("kbase_mode") == "none":
        if "rerank" in explicit_flags:
            raise RuntimeError("rerank requested via --rerank requires available kbase")
        degradations.append({"feature": "rerank", "reason": "kbase unavailable"})
        effective["rerank_enabled"] = False

    if effective.get("rerank_enabled") and effective.get("kbase_mode") != "none":
        rerank_ok, rerank_reason = _probe_ollama_chat_model(
            effective.get("rerank_model", "gemma4:e2b"),
            effective.get("ollama_url", "http://localhost:11434"),
        )
        if not rerank_ok:
            if "rerank" in explicit_flags:
                raise RuntimeError(f"rerank requested via --rerank is unavailable: {rerank_reason}")
            degradations.append({"feature": "rerank", "reason": rerank_reason or "unavailable"})
            effective["rerank_enabled"] = False

    optimization_relevant = bool(effective.get("optimization_enabled")) and bool(effective.get("iterative_enabled"))
    if optimization_relevant:
        optimization_ok, optimization_reason = _probe_ollama_chat_model(
            effective.get("optimization_model", "gemma4:e2b"),
            effective.get("optimization_url") or effective.get("ollama_url", "http://localhost:11434"),
            effective.get("optimization_api_format", "ollama"),
        )
        if not optimization_ok:
            degradations.append({"feature": "optimization", "reason": optimization_reason or "unavailable"})
            effective["optimization_enabled"] = False

    return effective, degradations


def build_kbase(config: dict) -> KnowledgeBase:
    """Build a kbase instance from merged config."""
    kbase_mode = config.get("kbase_mode")
    if not kbase_mode or kbase_mode == "none":
        raise ValueError("kbase_mode must be 'chroma' or 'qdrant' to build kbase")
    reranker = _build_reranker(config)
    return KnowledgeBase(
        mode=kbase_mode,
        persist_dir=config.get("kbase_dir", "~/.ksearch/kbase"),
        qdrant_url=config.get("qdrant_url"),
        embedding_mode=config.get("embedding_mode", "ollama"),
        embedding_model=config.get("embedding_model", "nomic-embed-text"),
        embedding_dimension=config.get("embedding_dimension", 768),
        ollama_url=config.get("ollama_url", "http://localhost:11434"),
        allow_embedding_fallback=config.get("allow_embedding_fallback", False),
        reranker=reranker,
        use_hybrid=config.get("hybrid_search", True),
        use_rerank=config.get("rerank_enabled", False),
    )


def kbase_results_to_entries(results: list) -> list[ResultEntry]:
    """Convert kbase search results into output entries."""
    entries = []
    for result in results:
        preview = result.content[:500] + "..." if len(result.content) > 500 else result.content
        entries.append(ResultEntry(
            url=f"kbase://{result.id}",
            title=result.title or result.file_path,
            content=preview,
            file_path=result.file_path,
            cached=True,
            source=f"kbase:{result.source or 'local'}",
            cached_date=result.metadata.get("created_at", "") if result.metadata else "",
        ))
    return entries


VALID_FORMATS = {"table", "json", "yaml", "markdown"}


def bar_chart(value: int, max_value: int, width: int = 20) -> str:
    """Render a Unicode bar chart string."""
    if max_value <= 0:
        return "░" * width
    filled = round(value / max_value * width)
    filled = max(0, min(width, filled))
    return "█" * filled + "░" * (width - filled)


def build_stats_table(title: str, rows: list[tuple[str, str]]) -> Table:
    """Build a two-column stats table."""
    table = Table(title=title)
    table.add_column("Metric", style="cyan")
    table.add_column("Value", style="green")
    for metric, value in rows:
        table.add_row(metric, value)
    return table


def format_stats(rows: list[tuple[str, str]], title: str, fmt: str = "table"):
    """Format stats rows in the requested format.

    Returns a Rich Table for 'table', or a string for json/yaml/markdown.
    """
    if fmt == "table":
        return build_stats_table(title, rows)
    if fmt == "json":
        import json
        return json.dumps({metric: value for metric, value in rows}, indent=2)
    if fmt == "yaml":
        import yaml
        return yaml.dump({metric: value for metric, value in rows}, default_flow_style=False)
    if fmt == "markdown":
        lines = [f"## {title}", "", "| Metric | Value |", "| --- | --- |"]
        for metric, value in rows:
            lines.append(f"| {metric} | {value} |")
        return "\n".join(lines)
    return build_stats_table(title, rows)
