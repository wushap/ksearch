import re
"""Tests for optimize CLI command."""

from unittest.mock import MagicMock, patch

import pytest
from typer.testing import CliRunner

from ksearch.models import OptimizationResult, QualityAssessment

runner = CliRunner()



def _strip_ansi(text: str) -> str:
    """Strip ANSI escape codes from terminal output."""
    return re.sub(r"\x1b\[[0-9;]*m", "", text)

def test_optimize_command_registered():
    """Test that optimize command is registered on the app."""
    import typer
    from ksearch.cli.optimize import register_optimize_command

    app = typer.Typer()
    register_optimize_command(app)

    result = runner.invoke(app, ["--help"])
    assert result.exit_code == 0


def test_optimize_health_check_failure():
    """Test that optimize reports when Ollama is unavailable."""
    import typer
    from ksearch.cli.optimize import register_optimize_command

    app = typer.Typer()
    register_optimize_command(app)

    with patch("ksearch.cli.optimize.OllamaChatClient") as MockClient:
        instance = MockClient.return_value
        instance.health_check.return_value = {"ollama": False, "model_available": False, "error": "connection refused"}
        result = runner.invoke(app, ["test query"])

    assert result.exit_code == 1


def test_optimize_save_report_cli_writes_structured_report(tmp_path):
    import typer
    from ksearch.cli.optimize import register_optimize_command

    app = typer.Typer()
    register_optimize_command(app)
    opt_result = OptimizationResult(
        original_query="agent memory",
        final_content="Agent memory stores context. [source: sha256:abc123]",
        quality=QualityAssessment(
            action="COMPLETE",
            confidence=0.84,
            gaps=[],
            refinement_query="",
            summary="Agent memory report summary.",
        ),
        iterations_used=1,
        elapsed_seconds=0.1,
        refinement_history=[],
    )

    with (
        patch("ksearch.cli.optimize.OllamaChatClient") as MockClient,
        patch("ksearch.cli.optimize.ContentOptimizer") as MockOptimizer,
    ):
        MockClient.return_value.health_check.return_value = {
            "server_available": True,
            "model_available": True,
            "available_models": ["gemma4:e2b"],
        }
        MockOptimizer.return_value.optimize_content.return_value = opt_result
        source = tmp_path / "source.md"
        source.write_text("Agent memory stores context.", encoding="utf-8")
        result = runner.invoke(
            app,
            [
                "agent memory",
                "--file",
                str(source),
                "--save-report",
                "--format",
                "markdown",
                "--obsidian-compatible",
                "--root",
                str(tmp_path / "store"),
            ],
        )

    assert result.exit_code == 0
    reports = list((tmp_path / "store" / "wiki" / "reports").glob("*.md"))
    assert len(reports) == 1
    text = reports[0].read_text(encoding="utf-8")
    assert "type: report" in text
    assert "Research Report: Agent Memory" in result.output
    assert "[[Agent Memory]]" in _strip_ansi(result.output)
