"""CLI entry point for ksearch."""

import difflib
import os
import sys

import click
import typer
from typer.core import TyperGroup

from ksearch.cli_kbase import register_kbase_commands
from ksearch.cli_optimize import register_optimize_command
from ksearch.cli_search import register_search_command
from ksearch.cli.evals import register_eval_command
from ksearch.cli.history import register_history_command
from ksearch.cli.init import register_init_commands
from ksearch.cli.repl import register_repl_command
from ksearch.cli_system import (
    register_config_command,
    register_doctor_command,
    register_health_command,
    register_stats_command,
)
from ksearch.cli.wiki import register_wiki_commands
from ksearch.configuration import expand_path
from ksearch.debug_logging import (
    finish_debug_session,
    log_event,
    start_debug_session,
    write_context,
)

KNOWN_COMMANDS = [
    "search", "stats", "config", "health", "doctor",
    "kbase", "wiki", "optimize", "eval",
]


class DebugTyperGroup(TyperGroup):
    def make_context(self, info_name, args, parent=None, **extra):
        raw_argv = list(args) if args is not None else list(sys.argv[1:])
        try:
            ctx = super().make_context(info_name, args, parent=parent, **extra)
        except click.exceptions.UsageError as exc:
            # "did you mean" for unknown commands
            tokens = [t for t in raw_argv if not t.startswith("-")]
            if tokens:
                guess = tokens[0]
                matches = difflib.get_close_matches(guess, KNOWN_COMMANDS, n=1, cutoff=0.6)
                if matches:
                    typer.echo(f"Unknown command: {guess}")
                    typer.echo(f"Did you mean: {matches[0]}?")
                    raise SystemExit(2) from exc
            raise
        ctx.meta["raw_argv"] = raw_argv
        return ctx


app = typer.Typer(
    name="ksearch",
    cls=DebugTyperGroup,
    help="Personal knowledge base with web search - CLI tool",
)
kbase_app = typer.Typer(name="kbase", help="kbase operations")
wiki_app = typer.Typer(name="wiki", help="Markdown wiki operations")
app.add_typer(kbase_app, name="kbase")
app.add_typer(wiki_app, name="wiki")


def _root_argv(ctx: typer.Context) -> list[str]:
    return list(ctx.meta.get("raw_argv", sys.argv[1:]))


def _root_command(argv: list[str]) -> str:
    tokens = [token for token in argv if token != "--debug"]
    if not tokens:
        return ""

    command = tokens[0]
    if command in {"kbase", "wiki"}:
        for token in tokens[1:]:
            if token.startswith("-"):
                continue
            return f"{command} {token}"
    return command


def _did_command_succeed() -> bool:
    exc = sys.exc_info()[1]
    if exc is None:
        return True
    if isinstance(exc, click.exceptions.Exit):
        return exc.exit_code == 0
    if isinstance(exc, SystemExit):
        code = exc.code
        return code in (None, 0)
    return False


def _version_callback(value: bool) -> None:
    if value:
        try:
            from importlib.metadata import version
            ver = version("ksearch")
        except Exception:
            ver = "unknown (dev install)"
        typer.echo(f"ksearch {ver}")
        raise typer.Exit()


@app.callback()
def root_callback(
    ctx: typer.Context,
    version: bool = typer.Option(
        False,
        "--version",
        callback=_version_callback,
        is_eager=True,
        help="Show version and exit.",
    ),
    debug: bool = typer.Option(
        False,
        "--debug",
        help="Write debug logs under ~/.ksearch/debug/cli-<time>/",
    ),
):
    ctx.ensure_object(dict)
    ctx.obj["debug"] = debug

    # First-run auto-trigger
    config_path = expand_path("~/.ksearch/config.json")
    if not os.path.exists(config_path):
        argv = _root_argv(ctx)
        skip_commands = {"init", "quickstart", "config", "--version", "--help", "-h"}
        if argv and argv[0] not in skip_commands:
            from ksearch.cli_common import console
            from rich.panel import Panel
            console.print(Panel(
                "[bold]Welcome to ksearch![/bold]\n\n"
                "No configuration found. Let's set things up.\n"
                "Run [cyan]ksearch init[/cyan] for interactive setup, or "
                "[cyan]ksearch quickstart[/cyan] for instant defaults.",
                title="First Run",
            ))

    if not debug:
        return

    argv = _root_argv(ctx)
    command = _root_command(argv)
    session = start_debug_session(
        argv=argv,
        cwd=os.getcwd(),
        command=command,
    )
    ctx.obj["debug_session"] = session
    ctx.call_on_close(
        lambda: finish_debug_session(
            success=_did_command_succeed(),
            command=session.command,
        )
    )
    write_context({"python_version": sys.version, "debug_dir": str(session.debug_dir)})
    log_event("ksearch.__main__", "cli_bootstrap", {"argv": argv})


register_search_command(app)
register_stats_command(app)
register_config_command(app)
register_health_command(app)
register_doctor_command(app)
register_kbase_commands(kbase_app)
register_wiki_commands(wiki_app)
register_optimize_command(app)
register_eval_command(app)
register_history_command(app)
register_repl_command(app)
register_init_commands(app)


def main():
    """Main entry point."""
    app()


if __name__ == "__main__":
    main()
