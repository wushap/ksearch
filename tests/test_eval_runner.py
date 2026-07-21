"""Tests for offline eval runner and trajectory assertions."""

from __future__ import annotations

import json

import pytest
from typer.testing import CliRunner

from ksearch.__main__ import app
from ksearch.testing.eval_runner import load_golden_cases, recall_at_k, run_offline_evals, write_eval_report
from ksearch.testing.tracing import (
    TrajectoryAssertionError,
    TrajectoryTrace,
    assert_local_only,
    assert_max_iterations,
)


runner = CliRunner()


def test_golden_dataset_covers_required_eval_types():
    cases = load_golden_cases()
    case_types = {case["type"] for case in cases}

    assert {"local_only", "incremental_update", "fuzzy_retrieval", "safe_convergence"} <= case_types


def test_trajectory_assertions_fail_on_web_touch_and_runaway_iterations():
    with pytest.raises(TrajectoryAssertionError, match="touched Web"):
        assert_local_only(TrajectoryTrace(query="agent memory", tool_calls={"searxng": 1}))

    with pytest.raises(TrajectoryAssertionError, match="iterations exceeded"):
        assert_max_iterations(TrajectoryTrace(query="loop", iterations=4), 3)


def test_recall_at_k_scores_expected_pages():
    assert recall_at_k(["a"], ["a", "b"], 5) == 1.0
    assert recall_at_k(["a", "c"], ["a", "b"], 5) == 0.5


def test_run_offline_evals_passes_without_web_dependency():
    result = run_offline_evals()

    assert result.passed is True
    assert len(result.cases) == 4
    local = next(case for case in result.cases if case.case_type == "local_only")
    assert local.trace.tool_calls["searxng"] == 0
    assert local.judge is not None
    assert local.judge.passed is True
    assert all(case.passed for case in result.cases)
    assert result.thresholds["recall_at_5_min"] == 0.8
    assert all(all(threshold.passed for threshold in case.thresholds) for case in result.cases)


def test_test_evals_cli_json():
    result = runner.invoke(app, ["test-evals", "--offline", "--format", "json"])

    assert result.exit_code == 0
    payload = json.loads(result.output)
    assert payload["passed"] is True
    assert payload["summary"]["cases"] == 4
    assert payload["summary"]["failed"] == 0
    assert payload["thresholds"]["faithfulness_min"] == 0.85
    assert payload["comparison"] is None
    assert payload["cases"][0]["judge"] is not None
    assert payload["cases"][0]["thresholds"][0]["name"] == "recall_at_5_min"
    assert {case["type"] for case in payload["cases"]} == {
        "local_only",
        "incremental_update",
        "fuzzy_retrieval",
        "safe_convergence",
    }


def test_test_evals_strict_judge_keeps_passing_fallback_scores():
    result = runner.invoke(app, ["test-evals", "--strict-judge", "--format", "json"])

    assert result.exit_code == 0
    payload = json.loads(result.output)
    assert payload["strict_judge"] is True
    assert payload["passed"] is True


def test_run_offline_evals_hard_fails_on_recall_threshold_regression():
    result = run_offline_evals(thresholds={"recall_at_5_min": 1.1})

    assert result.passed is False
    local = next(case for case in result.cases if case.case_type == "local_only")
    assert local.thresholds[0].passed is False


def test_compare_with_json_report_flags_advisory_judge_drift(tmp_path):
    baseline = run_offline_evals()
    baseline_path = tmp_path / "baseline.json"
    write_eval_report(baseline, baseline_path)

    advisory = run_offline_evals(
        compare_with=str(baseline_path),
        thresholds={"faithfulness_max_drop": -0.01},
    )
    result = run_offline_evals(
        compare_with=str(baseline_path),
        strict_judge=True,
        thresholds={"faithfulness_max_drop": -0.01},
    )

    assert advisory.passed is True
    assert advisory.comparison is not None
    assert advisory.comparison.passed is False
    assert result.passed is False
    assert result.comparison is not None
    assert result.comparison.available is True
    assert result.comparison.passed is False
    assert result.comparison.case_drops


def test_test_evals_cli_writes_json_report(tmp_path):
    report_path = tmp_path / "eval-report.json"
    result = runner.invoke(app, ["test-evals", "--format", "json", "--output-path", str(report_path)])

    assert result.exit_code == 0
    payload = json.loads(result.output)
    report_payload = json.loads(report_path.read_text(encoding="utf-8"))
    assert payload["report_path"] == str(report_path)
    assert report_payload["summary"]["cases"] == 4
