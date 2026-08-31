"""Web UI CLI command registration for ksearch."""

from __future__ import annotations

import logging

import typer

logger = logging.getLogger(__name__)


def register_webui_command(app: typer.Typer) -> None:
    """Register the webui command."""

    @app.command("webui")
    def webui_cmd(
        host: str = typer.Option("127.0.0.1", "--host", help="Bind host"),
        port: int = typer.Option(8480, "--port", "-p", help="Bind port"),
        reload: bool = typer.Option(False, "--reload", help="Auto-reload on code changes"),
    ):
        """Launch the web monitoring dashboard."""
        from ksearch.configuration import DEFAULT_CONFIG, load_config, merge_config

        try:
            import uvicorn
        except ImportError:
            typer.echo(
                "uvicorn is required for the web UI.\n"
                "Install it with: pip install ksearch[webui]"
            )
            raise typer.Exit(1)

        file_config = load_config("~/.ksearch/config.json")
        config = merge_config({}, file_config, DEFAULT_CONFIG)

        from ksearch.web_ui.app import create_app

        app_instance = create_app(config)
        typer.echo(f"ksearch Web UI starting at http://{host}:{port}")
        uvicorn.run(app_instance, host=host, port=port, reload=reload)


__all__ = ["register_webui_command"]
