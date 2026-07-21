"""Wiki CLI commands."""

from __future__ import annotations

import json
from typing import Optional

import typer
from rich.panel import Panel
from rich.table import Table

from ksearch.cli_common import console
from ksearch.configuration import DEFAULT_CONFIG, load_config, merge_config
from ksearch.storage.layout import StorageResolver
from ksearch.wiki.bootstrap import WikiBootstrapper
from ksearch.wiki.compiler import CompileResult, WikiCompileError, WikiCompiler
from ksearch.wiki.export import WikiExportError, WikiExporter
from ksearch.wiki.ingest import (
    FileIngestResult,
    UrlIngestResult,
    WikiFileIngester,
    WikiIngestError,
    WikiUrlIngester,
)
from ksearch.wiki.indexer import WikiIndexer
from ksearch.wiki.lint import WikiLintReport, WikiLinter
from ksearch.wiki.logger import WikiLogEntry, WikiLogger
from ksearch.wiki.search import WikiSearchEngine
from ksearch.wiki.shadow_index import ShadowIndexStatus, WikiShadowIndex
from ksearch.wiki.source_registry import SourceRegistry
from ksearch.wiki.trace import WikiTraceError, WikiTracer


def _resolve_wiki_config(root: Optional[str]) -> dict:
    file_config = load_config()
    return merge_config({"store_root": root}, file_config, DEFAULT_CONFIG)


def _print_bootstrap_table(result) -> None:
    table = Table(title="Wiki Bootstrap")
    table.add_column("Action")
    table.add_column("Path")

    rows = [
        ("created-dir", result.directories_created),
        ("existing-dir", result.directories_existing),
        ("created", result.created),
        ("overwritten", result.overwritten),
        ("skipped", result.skipped),
        ("would-create", result.would_create),
    ]
    for action, paths in rows:
        for path in paths:
            table.add_row(action, path)

    console.print(table)


def _print_sources_table(records) -> None:
    table = Table(title="Wiki Sources")
    table.add_column("Source ID")
    table.add_column("Status")
    table.add_column("Type")
    table.add_column("Title")
    table.add_column("Raw Path")

    for record in records:
        table.add_row(
            record.source_id,
            record.ingest_status,
            record.source_type,
            record.title,
            record.raw_path,
        )

    console.print(table)


def _print_lint_report(report: WikiLintReport) -> None:
    console.print(Panel("Wiki Lint Report", style="bold"))
    if report.errors:
        console.print("\n[red]Errors:[/red]")
        for issue in report.errors:
            location = f" ({issue.path})" if issue.path else ""
            console.print(f"  - {issue.message}{location}")
    if report.warnings:
        console.print("\n[yellow]Warnings:[/yellow]")
        for issue in report.warnings:
            location = f" ({issue.path})" if issue.path else ""
            console.print(f"  - {issue.message}{location}")
    if not report.errors and not report.warnings:
        console.print("[green]No lint issues found[/green]")

    console.print("\n[bold]Summary:[/bold]")
    console.print(f"  pages: {report.pages}")
    console.print(f"  errors: {report.error_count}")
    console.print(f"  warnings: {report.warning_count}")
    console.print(f"  contradictions: {report.contradictions}")


def _print_ingest_result(result: FileIngestResult) -> None:
    table = Table(title="Wiki File Ingest")
    table.add_column("Field")
    table.add_column("Value")

    rows = [
        ("source_path", result.plan.source_path),
        ("title", result.plan.title),
        ("source_type", result.plan.source_type),
        ("source_id", result.plan.source_id),
        ("raw_path", result.plan.raw_path),
        ("dry_run", str(result.plan.dry_run)),
        ("created", str(result.created)),
    ]
    if result.record is not None:
        rows.append(("ingest_status", result.record.ingest_status))
    if result.plan.compile_skipped_reason:
        rows.append(("compile", f"skipped: {result.plan.compile_skipped_reason}"))

    for field, value in rows:
        table.add_row(field, value)

    console.print(table)


def _print_url_ingest_result(result: UrlIngestResult) -> None:
    table = Table(title="Wiki URL Ingest")
    table.add_column("Field")
    table.add_column("Value")

    rows = [
        ("url", result.plan.url),
        ("title", result.plan.title),
        ("source_id", result.plan.source_id),
        ("raw_path", result.plan.raw_path),
        ("fetched_at", result.plan.fetched_at),
        ("dry_run", str(result.plan.dry_run)),
        ("created", str(result.created)),
    ]
    if result.record is not None:
        rows.append(("ingest_status", result.record.ingest_status))
    if result.plan.compile_skipped_reason:
        rows.append(("compile", f"skipped: {result.plan.compile_skipped_reason}"))

    for field, value in rows:
        table.add_row(field, value)

    console.print(table)


def _print_compile_result(result: CompileResult) -> None:
    table = Table(title="Wiki Compile")
    table.add_column("Field")
    table.add_column("Value")

    rows = [
        ("source_id", result.source_id),
        ("dry_run", str(result.dry_run)),
        ("pages_created", ", ".join(result.pages_created)),
        ("pages_updated", ", ".join(result.pages_updated)),
        ("contradictions", ", ".join(result.contradictions)),
        ("warnings", ", ".join(result.warnings)),
    ]
    for field, value in rows:
        table.add_row(field, value)

    console.print(table)


def _print_shadow_status(status: ShadowIndexStatus) -> None:
    table = Table(title="Wiki Shadow Index")
    table.add_column("Field")
    table.add_column("Value")
    table.add_row("ok", str(status.ok))
    table.add_row("wiki_pages", str(status.wiki_pages))
    table.add_row("indexed_pages", str(status.indexed_pages))
    for issue in status.issues:
        location = f" ({issue.path})" if issue.path else ""
        table.add_row(issue.code, issue.message + location)
    console.print(table)


def _print_search_results(results) -> None:
    table = Table(title="Wiki Search")
    table.add_column("Score")
    table.add_column("Page")
    table.add_column("Type")
    table.add_column("Path")
    table.add_column("Explanation")
    for result in results:
        table.add_row(
            f"{result.score:.3f}",
            result.title,
            result.page_type,
            result.path,
            result.explanation,
        )
    console.print(table)


def run_wiki_lint_command(root: Optional[str], output_format: str, strict: bool) -> None:
    config = _resolve_wiki_config(root)
    resolver = StorageResolver(config=config)
    report = WikiLinter(resolver).lint()

    if output_format == "json":
        typer.echo(json.dumps(report.to_dict(), indent=2, sort_keys=True))
    elif output_format == "text":
        _print_lint_report(report)
    else:
        console.print(f"[red]Unsupported format: {output_format}[/red]")
        raise typer.Exit(2)

    if report.error_count > 0 or (strict and report.warning_count > 0):
        raise typer.Exit(1)


def register_wiki_commands(wiki_app: typer.Typer) -> None:
    """Register wiki subcommands."""

    @wiki_app.command("bootstrap")
    def bootstrap(
        root: Optional[str] = typer.Option(None, "--root", help="Wiki store root"),
        dry_run: bool = typer.Option(False, "--dry-run", help="Show planned changes without writing files"),
        force: bool = typer.Option(False, "--force", help="Overwrite bootstrap-managed files"),
        yes: bool = typer.Option(False, "--yes", "-y", help="Confirm non-interactive execution"),
        json_output: bool = typer.Option(False, "--json", help="Print stable machine-readable JSON"),
    ):
        """Create Raw, Wiki, and Schema directories plus starter files."""
        config = _resolve_wiki_config(root)
        resolver = StorageResolver(config=config)
        result = WikiBootstrapper(resolver).bootstrap(dry_run=dry_run, force=force)
        if not dry_run and (result.created or result.overwritten or result.directories_created):
            WikiLogger(resolver).append(
                WikiLogEntry(
                    operation="bootstrap",
                    subject="wiki",
                    metadata={
                        "created": len(result.created),
                        "overwritten": len(result.overwritten),
                        "directories_created": len(result.directories_created),
                    },
                )
            )

        if json_output:
            typer.echo(json.dumps(result.to_dict(), indent=2, sort_keys=True))
        else:
            _print_bootstrap_table(result)

    @wiki_app.command("lint")
    def lint(
        root: Optional[str] = typer.Option(None, "--root", help="Wiki store root"),
        output_format: str = typer.Option("text", "--format", help="Output format: text or json"),
        strict: bool = typer.Option(False, "--strict", help="Treat warnings as failures"),
    ):
        """Lint Markdown wiki pages."""
        run_wiki_lint_command(root=root, output_format=output_format, strict=strict)

    @wiki_app.command("trace")
    def trace(
        page: str = typer.Argument(..., help="Wiki page title, id, alias, or path"),
        line: int = typer.Option(..., "--line", help="1-based line number containing a source marker"),
        root: Optional[str] = typer.Option(None, "--root", help="Wiki store root"),
        context_lines: int = typer.Option(2, "--context", help="Raw source context lines"),
        json_output: bool = typer.Option(False, "--json", help="Print stable machine-readable JSON"),
    ):
        """Trace a sourced wiki line back to raw evidence."""
        config = _resolve_wiki_config(root)
        resolver = StorageResolver(config=config)
        try:
            result = WikiTracer(resolver).trace(page, line=line, context_lines=context_lines)
        except WikiTraceError as exc:
            if json_output:
                typer.echo(json.dumps({"ok": False, "error": str(exc)}, indent=2, sort_keys=True))
            else:
                console.print(f"[red]{exc}[/red]")
            raise typer.Exit(1)

        if json_output:
            payload = {"ok": True, "result": result.to_dict()}
            typer.echo(json.dumps(payload, indent=2, sort_keys=True))
        else:
            console.print(f"[bold]Page:[/bold] {result.page} ({result.page_path}:{result.line})")
            console.print(f"[bold]Source:[/bold] {result.source_id}")
            console.print(f"[bold]Raw:[/bold] {result.raw_path}")
            console.print("\n[bold]Snippet:[/bold]")
            console.print(result.snippet)

    @wiki_app.command("ingest-file")
    def ingest_file(
        path: str = typer.Argument(..., help="Local .md, .txt, .pdf, .docx, or .html file"),
        root: Optional[str] = typer.Option(None, "--root", help="Wiki store root"),
        title: Optional[str] = typer.Option(None, "--title", help="Override source title"),
        no_compile: bool = typer.Option(False, "--no-compile", help="Do not compile after registering"),
        dry_run: bool = typer.Option(False, "--dry-run", help="Show planned raw path and metadata without writing"),
        yes: bool = typer.Option(False, "--yes", "-y", help="Confirm non-interactive execution"),
        json_output: bool = typer.Option(False, "--json", help="Print stable machine-readable JSON"),
    ):
        """Convert a local file into an immutable raw Markdown source."""
        config = _resolve_wiki_config(root)
        resolver = StorageResolver(config=config)
        try:
            result = WikiFileIngester(resolver).ingest_file(
                path,
                title=title,
                compile_requested=not no_compile,
                dry_run=dry_run,
            )
        except WikiIngestError as exc:
            if json_output:
                typer.echo(json.dumps({"ok": False, "error": str(exc)}, indent=2, sort_keys=True))
            else:
                console.print(f"[red]{exc}[/red]")
            raise typer.Exit(1)

        if not dry_run and result.record is not None:
            compile_result = None
            source_record = result.record
            if result.plan.compile_requested:
                try:
                    compile_result = WikiCompiler(resolver).compile_source(source_record.source_id)
                    refreshed_record = SourceRegistry(resolver).get_source(source_record.source_id)
                    if refreshed_record is None:
                        raise WikiCompileError(f"Compiled source missing from registry: {source_record.source_id}")
                    source_record = refreshed_record
                    result = FileIngestResult(
                        record=source_record,
                        plan=result.plan,
                        created=result.created,
                    )
                except WikiCompileError as exc:
                    if json_output:
                        typer.echo(json.dumps({"ok": False, "error": str(exc)}, indent=2, sort_keys=True))
                    else:
                        console.print(f"[red]{exc}[/red]")
                    raise typer.Exit(1)
            WikiLogger(resolver).append(
                WikiLogEntry(
                    operation="ingest_file",
                    subject=source_record.source_id,
                    source=source_record.raw_path,
                    metadata={
                        "source_path": result.plan.source_path,
                        "source_type": source_record.source_type,
                        "created": result.created,
                        "compile_requested": result.plan.compile_requested,
                        "compiled_pages": compile_result.pages_created + compile_result.pages_updated
                        if compile_result
                        else [],
                    },
                )
            )

        if json_output:
            typer.echo(json.dumps({"ok": True, "result": result.to_dict()}, indent=2, sort_keys=True))
        else:
            _print_ingest_result(result)

    @wiki_app.command("ingest-url")
    def ingest_url(
        url: str = typer.Argument(..., help="HTTP(S) URL to fetch and snapshot"),
        root: Optional[str] = typer.Option(None, "--root", help="Wiki store root"),
        title: Optional[str] = typer.Option(None, "--title", help="Override source title"),
        no_compile: bool = typer.Option(False, "--no-compile", help="Do not compile after registering"),
        dry_run: bool = typer.Option(False, "--dry-run", help="Show planned raw path and metadata without writing"),
        yes: bool = typer.Option(False, "--yes", "-y", help="Confirm non-interactive execution"),
        json_output: bool = typer.Option(False, "--json", help="Print stable machine-readable JSON"),
    ):
        """Fetch a URL into an immutable raw Markdown snapshot."""
        config = _resolve_wiki_config(root)
        resolver = StorageResolver(config=config)
        try:
            result = WikiUrlIngester(resolver).ingest_url(
                url,
                title=title,
                compile_requested=not no_compile,
                dry_run=dry_run,
            )
        except WikiIngestError as exc:
            if json_output:
                typer.echo(json.dumps({"ok": False, "error": str(exc)}, indent=2, sort_keys=True))
            else:
                console.print(f"[red]{exc}[/red]")
            raise typer.Exit(1)

        if not dry_run and result.record is not None:
            compile_result = None
            source_record = result.record
            if result.plan.compile_requested:
                try:
                    compile_result = WikiCompiler(resolver).compile_source(source_record.source_id)
                    refreshed_record = SourceRegistry(resolver).get_source(source_record.source_id)
                    if refreshed_record is None:
                        raise WikiCompileError(f"Compiled source missing from registry: {source_record.source_id}")
                    source_record = refreshed_record
                    result = UrlIngestResult(
                        record=source_record,
                        plan=result.plan,
                        created=result.created,
                    )
                except WikiCompileError as exc:
                    if json_output:
                        typer.echo(json.dumps({"ok": False, "error": str(exc)}, indent=2, sort_keys=True))
                    else:
                        console.print(f"[red]{exc}[/red]")
                    raise typer.Exit(1)
            WikiLogger(resolver).append(
                WikiLogEntry(
                    operation="ingest_url",
                    subject=source_record.source_id,
                    source=source_record.raw_path,
                    metadata={
                        "origin_url": source_record.origin_url,
                        "created": result.created,
                        "compile_requested": result.plan.compile_requested,
                        "compiled_pages": compile_result.pages_created + compile_result.pages_updated
                        if compile_result
                        else [],
                    },
                )
            )

        if json_output:
            typer.echo(json.dumps({"ok": True, "result": result.to_dict()}, indent=2, sort_keys=True))
        else:
            _print_url_ingest_result(result)

    @wiki_app.command("compile")
    def compile_source(
        source_id: str = typer.Argument(..., help="Source registry id, e.g. sha256:<hash>"),
        root: Optional[str] = typer.Option(None, "--root", help="Wiki store root"),
        dry_run: bool = typer.Option(False, "--dry-run", help="Plan compile changes without writing files"),
        yes: bool = typer.Option(False, "--yes", "-y", help="Confirm non-interactive execution"),
        json_output: bool = typer.Option(False, "--json", help="Print stable machine-readable JSON"),
    ):
        """Compile a registered raw source into wiki pages."""
        config = _resolve_wiki_config(root)
        resolver = StorageResolver(config=config)
        try:
            result = WikiCompiler(resolver).compile_source(source_id, dry_run=dry_run)
        except WikiCompileError as exc:
            if json_output:
                typer.echo(json.dumps({"ok": False, "error": str(exc)}, indent=2, sort_keys=True))
            else:
                console.print(f"[red]{exc}[/red]")
            raise typer.Exit(1)

        if json_output:
            typer.echo(json.dumps({"ok": True, "result": result.to_dict()}, indent=2, sort_keys=True))
        else:
            _print_compile_result(result)

    @wiki_app.command("reindex")
    def reindex(
        root: Optional[str] = typer.Option(None, "--root", help="Wiki store root"),
        yes: bool = typer.Option(False, "--yes", "-y", help="Confirm non-interactive execution"),
        json_output: bool = typer.Option(False, "--json", help="Print stable machine-readable JSON"),
    ):
        """Rebuild the derived wiki shadow index manifest."""
        config = _resolve_wiki_config(root)
        resolver = StorageResolver(config=config)
        path = WikiShadowIndex(resolver).reindex()
        status = WikiShadowIndex(resolver).status()
        WikiLogger(resolver).append(
            WikiLogEntry(
                operation="wiki_reindex",
                subject="wiki_shadow",
                metadata={"path": path.relative_to(resolver.store_root()).as_posix(), "indexed_pages": status.indexed_pages},
            )
        )
        payload = {"path": str(path), "status": status.to_dict()}
        if json_output:
            typer.echo(json.dumps(payload, indent=2, sort_keys=True))
        else:
            console.print(f"Rebuilt wiki shadow index: {path}")
            _print_shadow_status(status)

    @wiki_app.command("index-status")
    def index_status(
        root: Optional[str] = typer.Option(None, "--root", help="Wiki store root"),
        json_output: bool = typer.Option(False, "--json", help="Print stable machine-readable JSON"),
    ):
        """Check whether the derived wiki shadow index matches wiki pages."""
        config = _resolve_wiki_config(root)
        resolver = StorageResolver(config=config)
        status = WikiShadowIndex(resolver).status()
        if json_output:
            typer.echo(json.dumps(status.to_dict(), indent=2, sort_keys=True))
        else:
            _print_shadow_status(status)
        if not status.ok:
            raise typer.Exit(1)

    @wiki_app.command("search")
    def search(
        query: str = typer.Argument(..., help="Wiki search query"),
        root: Optional[str] = typer.Option(None, "--root", help="Wiki store root"),
        mode: str = typer.Option("hybrid", "--mode", help="Retrieval mode: lexical, vector, or hybrid"),
        top_k: int = typer.Option(5, "--top-k", help="Maximum results to return"),
        json_output: bool = typer.Option(False, "--json", help="Print stable machine-readable JSON"),
    ):
        """Search local Markdown wiki pages."""
        config = _resolve_wiki_config(root)
        resolver = StorageResolver(config=config)
        try:
            results = WikiSearchEngine(resolver, config=config).search(query, mode=mode, top_k=top_k)
        except ValueError as exc:
            if json_output:
                typer.echo(json.dumps({"ok": False, "error": str(exc)}, indent=2, sort_keys=True))
            else:
                console.print(f"[red]{exc}[/red]")
            raise typer.Exit(2)
        payload = {
            "query": query,
            "mode": mode,
            "results": [result.to_dict() for result in results],
        }
        if json_output:
            typer.echo(json.dumps(payload, indent=2, sort_keys=True))
        else:
            _print_search_results(results)

    @wiki_app.command("query")
    def query(
        query_text: str = typer.Argument(..., help="Wiki query"),
        root: Optional[str] = typer.Option(None, "--root", help="Wiki store root"),
        top_k: int = typer.Option(5, "--top-k", help="Maximum pages to include"),
        json_output: bool = typer.Option(False, "--json", help="Print stable machine-readable JSON"),
    ):
        """Run a local wiki-first query without web expansion."""
        config = _resolve_wiki_config(root)
        resolver = StorageResolver(config=config)
        results = WikiSearchEngine(resolver, config=config).search(query_text, mode="hybrid", top_k=top_k)
        answer_lines = [f"- [[{result.title}]] ({result.score:.2f})" for result in results]
        answer = "\n".join(answer_lines) if answer_lines else "No local wiki pages matched."
        payload = {
            "query": query_text,
            "answer": answer,
            "tool_calls": {"searxng": 0, "qdrant": 0, "ollama": 0},
            "results": [result.to_dict() for result in results],
            "stopped_reason": "local_wiki_query",
        }
        if json_output:
            typer.echo(json.dumps(payload, indent=2, sort_keys=True))
        else:
            console.print(answer)

    @wiki_app.command("export")
    def export(
        output_format: str = typer.Option("markdown", "--format", help="Export format: markdown, graph-json, or mermaid"),
        out: str = typer.Option(..., "--out", help="Output directory or file path"),
        root: Optional[str] = typer.Option(None, "--root", help="Wiki store root"),
        zip_bundle: bool = typer.Option(False, "--zip", help="Also create a .zip bundle for markdown export"),
        allow_broken: bool = typer.Option(False, "--allow-broken", help="Export even when wiki lint has errors"),
        no_lint: bool = typer.Option(False, "--no-lint", help="Skip pre-export lint"),
        yes: bool = typer.Option(False, "--yes", "-y", help="Confirm non-interactive execution"),
        json_output: bool = typer.Option(False, "--json", help="Print stable machine-readable JSON"),
    ):
        """Export wiki Markdown bundle or graph visualizations."""
        config = _resolve_wiki_config(root)
        resolver = StorageResolver(config=config)
        try:
            result = WikiExporter(resolver).export(
                export_format=output_format,
                out=out,
                zip_bundle=zip_bundle,
                allow_broken=allow_broken,
                lint_first=not no_lint,
            )
        except WikiExportError as exc:
            if json_output:
                typer.echo(json.dumps({"ok": False, "error": str(exc)}, indent=2, sort_keys=True))
            else:
                console.print(f"[red]{exc}[/red]")
            raise typer.Exit(1)

        if json_output:
            typer.echo(json.dumps({"ok": True, "result": result.to_dict()}, indent=2, sort_keys=True))
        else:
            table = Table(title="Wiki Export")
            table.add_column("Field")
            table.add_column("Value")
            table.add_row("format", result.format)
            table.add_row("out", result.out)
            table.add_row("files", str(len(result.files)))
            if result.zip_path:
                table.add_row("zip", result.zip_path)
            console.print(table)

    index_app = typer.Typer(name="index", help="Rebuild and check wiki/index.md")
    wiki_app.add_typer(index_app, name="index")

    @index_app.command("rebuild")
    def index_rebuild(
        root: Optional[str] = typer.Option(None, "--root", help="Wiki store root"),
        yes: bool = typer.Option(False, "--yes", "-y", help="Confirm non-interactive execution"),
        json_output: bool = typer.Option(False, "--json", help="Print stable machine-readable JSON"),
    ):
        """Regenerate wiki/index.md from pages."""
        config = _resolve_wiki_config(root)
        resolver = StorageResolver(config=config)
        path = WikiIndexer(resolver).rebuild()
        WikiLogger(resolver).append(
            WikiLogEntry(
                operation="index_rebuild",
                subject="wiki/index.md",
                metadata={"path": path.relative_to(resolver.store_root()).as_posix()},
            )
        )
        payload = {"path": str(path), "rebuilt": True}

        if json_output:
            typer.echo(json.dumps(payload, indent=2, sort_keys=True))
        else:
            console.print(f"Rebuilt wiki index: {path}")

    @index_app.command("check")
    def index_check(
        root: Optional[str] = typer.Option(None, "--root", help="Wiki store root"),
        json_output: bool = typer.Option(False, "--json", help="Print stable machine-readable JSON"),
    ):
        """Check whether wiki/index.md matches current pages."""
        config = _resolve_wiki_config(root)
        resolver = StorageResolver(config=config)
        result = WikiIndexer(resolver).check()

        if json_output:
            typer.echo(json.dumps(result.to_dict(), indent=2, sort_keys=True))
        elif result.ok:
            console.print("[green]Wiki index is up to date[/green]")
        else:
            console.print("[red]Wiki index drift detected[/red]")
            for title in result.missing_pages:
                console.print(f"  missing: [[{title}]]")
            for title in result.extra_links:
                console.print(f"  extra: [[{title}]]")

        if not result.ok:
            raise typer.Exit(1)

    log_app = typer.Typer(name="log", help="Inspect wiki/log.md")
    wiki_app.add_typer(log_app, name="log")

    @log_app.command("tail")
    def log_tail(
        root: Optional[str] = typer.Option(None, "--root", help="Wiki store root"),
        n: int = typer.Option(20, "--n", help="Number of entries to show"),
        json_output: bool = typer.Option(False, "--json", help="Print stable machine-readable JSON"),
    ):
        """Show recent wiki log entries."""
        config = _resolve_wiki_config(root)
        resolver = StorageResolver(config=config)
        entries = WikiLogger(resolver).tail(n)
        if json_output:
            typer.echo(json.dumps({"entries": entries}, indent=2, sort_keys=True))
        else:
            console.print("\n\n".join(entries) if entries else "[yellow]No wiki log entries[/yellow]")

    @log_app.command("grep")
    def log_grep(
        pattern: str = typer.Argument(..., help="Case-insensitive text to search for"),
        root: Optional[str] = typer.Option(None, "--root", help="Wiki store root"),
        json_output: bool = typer.Option(False, "--json", help="Print stable machine-readable JSON"),
    ):
        """Search wiki log entries."""
        config = _resolve_wiki_config(root)
        resolver = StorageResolver(config=config)
        entries = WikiLogger(resolver).grep(pattern)
        if json_output:
            typer.echo(json.dumps({"entries": entries}, indent=2, sort_keys=True))
        else:
            console.print("\n\n".join(entries) if entries else "[yellow]No matching wiki log entries[/yellow]")

    sources_app = typer.Typer(name="sources", help="Inspect and export the wiki source registry")
    wiki_app.add_typer(sources_app, name="sources")

    @sources_app.command("list")
    def list_sources(
        root: Optional[str] = typer.Option(None, "--root", help="Wiki store root"),
        status: Optional[str] = typer.Option(None, "--status", help="Filter by ingest status"),
        source_type: Optional[str] = typer.Option(None, "--type", help="Filter by source type"),
        json_output: bool = typer.Option(False, "--json", help="Print stable machine-readable JSON"),
    ):
        """List registered raw sources."""
        config = _resolve_wiki_config(root)
        resolver = StorageResolver(config=config)
        records = SourceRegistry(resolver).list_sources(status=status, source_type=source_type)

        if json_output:
            typer.echo(json.dumps([record.to_dict() for record in records], indent=2, sort_keys=True))
        else:
            _print_sources_table(records)

    @sources_app.command("export-jsonl")
    def export_sources_jsonl(
        root: Optional[str] = typer.Option(None, "--root", help="Wiki store root"),
        out: Optional[str] = typer.Option(None, "--out", help="Output JSONL path"),
        yes: bool = typer.Option(False, "--yes", "-y", help="Confirm non-interactive execution"),
        json_output: bool = typer.Option(False, "--json", help="Print stable machine-readable JSON"),
    ):
        """Export the source registry as portable JSONL."""
        config = _resolve_wiki_config(root)
        resolver = StorageResolver(config=config)
        output_path = SourceRegistry(resolver).export_jsonl(out)
        WikiLogger(resolver).append(
            WikiLogEntry(
                operation="sources_export_jsonl",
                subject=output_path.name,
                metadata={"out": str(output_path)},
            )
        )
        payload = {"out": str(output_path), "format": "jsonl"}

        if json_output:
            typer.echo(json.dumps(payload, indent=2, sort_keys=True))
        else:
            console.print(f"Exported source registry: {output_path}")


__all__ = ["register_wiki_commands", "run_wiki_lint_command"]
