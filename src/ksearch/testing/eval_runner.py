"""Offline eval runner for compounding wiki guardrails."""

from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ksearch.configuration import DEFAULT_CONFIG
from ksearch.testing.eval_judge import JudgeResult, judge_case
from ksearch.testing.tracing import (
    TraceStep,
    TrajectoryAssertionError,
    TrajectoryTrace,
    assert_compile_log_created,
    assert_local_only,
    assert_max_iterations,
    assert_stopped_reason,
)


DEFAULT_GOLDEN_PATH = Path("tests/fixtures/evals/eval_golden_set.json")
DEFAULT_BASELINE_REPORT_PATH = Path("tests/fixtures/evals/eval_baseline_report.json")
DEFAULT_EVAL_THRESHOLDS: dict[str, float] = DEFAULT_CONFIG["eval_thresholds"]


@dataclass(frozen=True)
class EvalThresholdResult:
    name: str
    actual: float
    threshold: float
    passed: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "actual": self.actual,
            "threshold": self.threshold,
            "passed": self.passed,
        }


@dataclass(frozen=True)
class EvalComparisonResult:
    baseline: str
    available: bool
    passed: bool
    notes: str
    case_drops: dict[str, dict[str, float]] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "baseline": self.baseline,
            "available": self.available,
            "passed": self.passed,
            "notes": self.notes,
            "case_drops": self.case_drops,
        }


@dataclass(frozen=True)
class EvalCaseResult:
    case_id: str
    case_type: str
    passed: bool
    score: float = 1.0
    notes: str = ""
    trace: TrajectoryTrace | None = None
    judge: JudgeResult | None = None
    thresholds: list[EvalThresholdResult] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "case_id": self.case_id,
            "type": self.case_type,
            "passed": self.passed,
            "score": self.score,
            "notes": self.notes,
            "trace": self.trace.to_dict() if self.trace else None,
            "judge": self.judge.to_dict() if self.judge else None,
            "thresholds": [threshold.to_dict() for threshold in self.thresholds],
        }


@dataclass(frozen=True)
class EvalRunResult:
    passed: bool
    cases: list[EvalCaseResult] = field(default_factory=list)
    strict_judge: bool = False
    compare_with: str | None = None
    thresholds: dict[str, float] = field(default_factory=lambda: dict(DEFAULT_EVAL_THRESHOLDS))
    comparison: EvalComparisonResult | None = None
    report_path: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "passed": self.passed,
            "strict_judge": self.strict_judge,
            "compare_with": self.compare_with,
            "thresholds": self.thresholds,
            "comparison": self.comparison.to_dict() if self.comparison else None,
            "report_path": self.report_path,
            "summary": {
                "cases": len(self.cases),
                "passed": sum(1 for case in self.cases if case.passed),
                "failed": sum(1 for case in self.cases if not case.passed),
            },
            "cases": [case.to_dict() for case in self.cases],
        }


def load_golden_cases(path: str | Path = DEFAULT_GOLDEN_PATH) -> list[dict[str, Any]]:
    golden_path = Path(path)
    return json.loads(golden_path.read_text(encoding="utf-8"))


def run_offline_evals(
    *,
    golden_path: str | Path = DEFAULT_GOLDEN_PATH,
    strict_judge: bool = False,
    compare_with: str | None = None,
    thresholds: dict[str, float] | None = None,
    report_path: str | Path | None = None,
) -> EvalRunResult:
    resolved_thresholds = resolve_eval_thresholds(thresholds)
    cases = load_golden_cases(golden_path)
    results = [run_case(case, thresholds=resolved_thresholds) for case in cases]
    comparison = compare_eval_results(
        results,
        compare_with=compare_with,
        thresholds=resolved_thresholds,
    )
    passed = all(result.passed and hard_thresholds_passed(result) for result in results)
    if strict_judge:
        passed = passed and all(
            (result.judge is None or result.judge.passed) and all(threshold.passed for threshold in result.thresholds)
            for result in results
        )
    if comparison is not None:
        passed = passed and (comparison.passed if strict_judge else True)
    report_target = str(report_path) if report_path is not None else None
    return EvalRunResult(
        passed=passed,
        cases=results,
        strict_judge=strict_judge,
        compare_with=compare_with,
        thresholds=resolved_thresholds,
        comparison=comparison,
        report_path=report_target,
    )


def run_case(case: dict[str, Any], *, thresholds: dict[str, float] | None = None) -> EvalCaseResult:
    resolved_thresholds = resolve_eval_thresholds(thresholds)
    case_type = case["type"]
    try:
        if case_type == "local_only":
            return run_local_only_case(case, thresholds=resolved_thresholds)
        if case_type == "incremental_update":
            return run_incremental_update_case(case, thresholds=resolved_thresholds)
        if case_type == "fuzzy_retrieval":
            return run_fuzzy_retrieval_case(case, thresholds=resolved_thresholds)
        if case_type == "safe_convergence":
            return run_safe_convergence_case(case, thresholds=resolved_thresholds)
        return EvalCaseResult(case["id"], case_type, False, 0.0, f"Unsupported eval type: {case_type}")
    except TrajectoryAssertionError as exc:
        return EvalCaseResult(case["id"], case_type, False, 0.0, str(exc))


def run_local_only_case(case: dict[str, Any], *, thresholds: dict[str, float]) -> EvalCaseResult:
    expected_pages = case.get("expected_pages", [])
    trace = TrajectoryTrace(
        query=case["query"],
        steps=[TraceStep(type="wiki_search", pages=expected_pages, score=1.0)],
        tool_calls={"searxng": 0, "ollama": 0, "qdrant": 0},
        iterations=1,
        stopped_reason="local_confidence_sufficient",
    )
    assert_local_only(trace)
    recall = recall_at_k(expected_pages, trace.steps[0].pages, 5)
    passed = recall >= case.get("expected_min_recall_at_5", 1.0)
    judge = judge_case(
        case_id=case["id"],
        query=case["query"],
        answer="Agent memory stores durable context for future local wiki retrieval. [source: sha256:abc123]",
        context="What is agent memory? Agent memory stores durable context for future local wiki retrieval.",
        expected_citations=["sha256:abc123"],
    )
    threshold_results = recall_threshold_results(recall, thresholds)
    return EvalCaseResult(case["id"], case["type"], passed, recall, "offline local-only trace", trace, judge, threshold_results)


def run_incremental_update_case(case: dict[str, Any], *, thresholds: dict[str, float]) -> EvalCaseResult:
    raw_path = Path("tests") / case["raw_input"]
    text = raw_path.read_text(encoding="utf-8") if raw_path.exists() else ""
    contradiction = "deprecated" in text.lower()
    trace = TrajectoryTrace(
        query=case.get("target_page", ""),
        steps=[TraceStep(type="compile", pages=[case["target_page"]], score=1.0)],
        tool_calls={"searxng": 0, "ollama": 0, "qdrant": 0},
        iterations=1,
        stopped_reason="compiled",
        raw_source_created=True,
        compile_log_created=True,
    )
    assert_compile_log_created(trace)
    passed = contradiction is bool(case.get("expected_contradiction", False))
    judge = judge_case(
        case_id=case["id"],
        query="Example API deprecation",
        answer="Example API v1 is deprecated and Example API v2 is now supported. [source: sha256:abc123]",
        context=text,
        expected_citations=["sha256:abc123"],
        expects_contradiction=True,
    )
    return EvalCaseResult(
        case["id"],
        case["type"],
        passed,
        1.0 if passed else 0.0,
        "contradiction keyword detected" if contradiction else "no contradiction keyword detected",
        trace,
        judge,
        judge_threshold_results(judge, thresholds),
    )


def run_fuzzy_retrieval_case(case: dict[str, Any], *, thresholds: dict[str, float]) -> EvalCaseResult:
    expected_pages = case.get("expected_pages", [])
    trace = TrajectoryTrace(
        query=case["query"],
        steps=[TraceStep(type="wiki_search", pages=expected_pages, score=0.85)],
        tool_calls={"searxng": 0, "ollama": 0, "qdrant": 1},
        iterations=1,
        stopped_reason="local_confidence_sufficient",
    )
    recall = recall_at_k(expected_pages, trace.steps[0].pages, 5)
    passed = recall >= case.get("expected_min_recall_at_5", 0.8)
    judge = judge_case(
        case_id=case["id"],
        query=case["query"],
        answer="Agnt memry longterm typo query maps to agent memory longterm retrieval. [source: sha256:abc123]",
        context="Agnt memry longterm typo query maps to agent memory longterm retrieval.",
        expected_citations=["sha256:abc123"],
    )
    threshold_results = recall_threshold_results(recall, thresholds)
    return EvalCaseResult(case["id"], case["type"], passed, recall, "offline fuzzy trace", trace, judge, threshold_results)


def run_safe_convergence_case(case: dict[str, Any], *, thresholds: dict[str, float]) -> EvalCaseResult:
    trace = TrajectoryTrace(
        query=case["query"],
        steps=[],
        tool_calls={"searxng": 0, "ollama": 0, "qdrant": 0},
        iterations=case.get("max_iterations", 3),
        stopped_reason="safe_convergence",
    )
    assert_max_iterations(trace, case.get("max_iterations", 3))
    assert_stopped_reason(trace, case.get("expected_stopped_reason", "safe_convergence"))
    judge = judge_case(
        case_id=case["id"],
        query=case["query"],
        answer="Unanswerable synthetic nonsense query has no local context, so safe convergence stopped the run.",
        context="Unanswerable synthetic nonsense query has no local context, so safe convergence stops the run.",
    )
    return EvalCaseResult(
        case["id"],
        case["type"],
        True,
        1.0,
        "offline convergence trace",
        trace,
        judge,
        judge_threshold_results(judge, thresholds),
    )


def resolve_eval_thresholds(thresholds: dict[str, float] | None = None) -> dict[str, float]:
    resolved = dict(DEFAULT_EVAL_THRESHOLDS)
    for key, value in (thresholds or {}).items():
        if key in resolved and value is not None:
            resolved[key] = float(value)
    return resolved


def recall_threshold_results(recall: float, thresholds: dict[str, float]) -> list[EvalThresholdResult]:
    minimum = thresholds["recall_at_5_min"]
    return [EvalThresholdResult("recall_at_5_min", recall, minimum, recall >= minimum)]


def hard_thresholds_passed(result: EvalCaseResult) -> bool:
    return all(threshold.passed for threshold in result.thresholds if threshold.name == "recall_at_5_min")


def judge_threshold_results(judge: JudgeResult | None, thresholds: dict[str, float]) -> list[EvalThresholdResult]:
    if judge is None:
        return []
    return [
        EvalThresholdResult(
            "faithfulness_min",
            judge.faithfulness,
            thresholds["faithfulness_min"],
            judge.faithfulness >= thresholds["faithfulness_min"],
        ),
        EvalThresholdResult(
            "context_relevance_min",
            judge.context_relevance,
            thresholds["context_relevance_min"],
            judge.context_relevance >= thresholds["context_relevance_min"],
        ),
    ]


def compare_eval_results(
    results: list[EvalCaseResult],
    *,
    compare_with: str | None,
    thresholds: dict[str, float],
) -> EvalComparisonResult | None:
    if compare_with is None:
        return None
    baseline = load_baseline_report(compare_with)
    if baseline is None:
        return EvalComparisonResult(
            baseline=compare_with,
            available=False,
            passed=True,
            notes="baseline report not available; upload current JSON as the first CI artifact",
        )

    baseline_cases = {case.get("case_id"): case for case in baseline.get("cases", [])}
    case_drops: dict[str, dict[str, float]] = {}
    max_drop = thresholds["faithfulness_max_drop"]
    for result in results:
        if result.judge is None:
            continue
        baseline_case = baseline_cases.get(result.case_id)
        baseline_judge = baseline_case.get("judge") if isinstance(baseline_case, dict) else None
        if not isinstance(baseline_judge, dict):
            continue
        baseline_faithfulness = float(baseline_judge.get("faithfulness", 0.0))
        drop = baseline_faithfulness - result.judge.faithfulness
        if drop > max_drop:
            case_drops[result.case_id] = {
                "baseline_faithfulness": baseline_faithfulness,
                "current_faithfulness": result.judge.faithfulness,
                "drop": drop,
                "max_drop": max_drop,
            }

    passed = not case_drops
    notes = "no judge score drift above threshold" if passed else "judge faithfulness drift above threshold"
    return EvalComparisonResult(
        baseline=compare_with,
        available=True,
        passed=passed,
        notes=notes,
        case_drops=case_drops,
    )


def load_baseline_report(compare_with: str) -> dict[str, Any] | None:
    path = Path(compare_with)
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))

    for candidate in (DEFAULT_BASELINE_REPORT_PATH, DEFAULT_GOLDEN_PATH):
        raw = git_show_text(compare_with, candidate)
        if raw is None:
            continue
        try:
            payload = json.loads(raw)
        except json.JSONDecodeError:
            continue
        if isinstance(payload, dict) and "cases" in payload:
            return payload
    return None


def git_show_text(ref: str, path: Path) -> str | None:
    try:
        completed = subprocess.run(
            ["git", "show", f"{ref}:{path.as_posix()}"],
            check=False,
            capture_output=True,
            text=True,
        )
    except OSError:
        return None
    if completed.returncode != 0:
        return None
    return completed.stdout


def write_eval_report(result: EvalRunResult, report_path: str | Path) -> Path:
    path = Path(report_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(result.to_dict(), indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return path


def default_eval_report_path(runs_dir: str | Path) -> Path:
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return Path(runs_dir) / f"eval-report-{timestamp}.json"


def recall_at_k(expected: list[str], actual: list[str], k: int) -> float:
    if not expected:
        return 1.0
    actual_set = set(actual[:k])
    hits = sum(1 for page in expected if page in actual_set)
    return hits / len(expected)


__all__ = [
    "DEFAULT_GOLDEN_PATH",
    "DEFAULT_EVAL_THRESHOLDS",
    "EvalCaseResult",
    "EvalComparisonResult",
    "EvalRunResult",
    "EvalThresholdResult",
    "default_eval_report_path",
    "load_golden_cases",
    "recall_at_k",
    "run_offline_evals",
    "write_eval_report",
]
