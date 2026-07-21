"""Evaluation CLI commands."""

from __future__ import annotations

import json
from typing import Optional

import typer
from rich.table import Table

from ksearch.cli_common import console
from ksearch.configuration import DEFAULT_CONFIG, load_config, merge_config
from ksearch.storage.layout import StorageResolver
from ksearch.testing import EvalRunResult, run_offline_evals
from ksearch.testing.eval_runner import default_eval_report_path, write_eval_report


def _print_eval_result(result: EvalRunResult) -> None:
    table = Table(title="ksearch Eval Results")
    table.add_column("Case")
    table.add_column("Type")
    table.add_column("Passed")
    table.add_column("Score")
    table.add_column("Notes")
    for case in result.cases:
        table.add_row(
            case.case_id,
            case.case_type,
            str(case.passed),
            f"{case.score:.2f}",
            case.notes,
        )
    if result.comparison is not None:
        table.add_row(
            "comparison",
            result.comparison.baseline,
            str(result.comparison.passed),
            "-",
            result.comparison.notes,
        )
    if result.report_path:
        table.add_row("report", "json", str(result.passed), "-", result.report_path)
    console.print(table)


def register_eval_command(app: typer.Typer) -> None:
    @app.command("test-evals")
    def test_evals(
        compare_with: Optional[str] = typer.Option(None, "--compare-with", help="Baseline branch/ref for future comparison"),
        output_format: str = typer.Option("text", "--format", help="Output format: text or json"),
        offline: bool = typer.Option(True, "--offline", help="Run deterministic offline evals"),
        strict_judge: bool = typer.Option(False, "--strict-judge", help="Treat advisory judge failures as hard failures"),
        output_path: Optional[str] = typer.Option(None, "--output-path", help="Write JSON report to this path"),
        save_report: bool = typer.Option(False, "--save-report", help="Write JSON report under the eval runs directory"),
        golden_path: str = typer.Option(
            "tests/fixtures/evals/eval_golden_set.json",
            "--golden-path",
            help="Path to golden eval dataset",
        ),
    ):
        """Run offline eval regression guardrails."""
        config = merge_config({}, load_config(), DEFAULT_CONFIG)
        report_path = output_path
        if save_report and report_path is None:
            report_path = str(default_eval_report_path(StorageResolver(config=config).eval_runs_dir()))
        result = run_offline_evals(
            golden_path=golden_path,
            strict_judge=strict_judge,
            compare_with=compare_with,
            thresholds=config.get("eval_thresholds"),
            report_path=report_path,
        )
        if report_path is not None:
            write_eval_report(result, report_path)
        if output_format == "json":
            typer.echo(json.dumps(result.to_dict(), indent=2, sort_keys=True))
        elif output_format == "text":
            _print_eval_result(result)
        else:
            console.print(f"[red]Unsupported format: {output_format}[/red]")
            raise typer.Exit(2)

        if not result.passed:
            raise typer.Exit(1)


__all__ = ["register_eval_command"]
