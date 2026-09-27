"""Tests for REPL command registration."""

import typer

from ksearch.cli.repl import register_repl_command


def test_register_repl_command():
    """Test that REPL command registers without errors."""
    app = typer.Typer()
    register_repl_command(app)
    # Verify the command was registered
    commands = [cmd.name for cmd in app.registered_commands]
    assert "repl" in commands
