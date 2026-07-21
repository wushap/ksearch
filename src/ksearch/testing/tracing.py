"""Trajectory trace models and hard assertions for offline evals."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


class TrajectoryAssertionError(AssertionError):
    """Raised when a trajectory violates a hard eval assertion."""


@dataclass(frozen=True)
class TraceStep:
    type: str
    pages: list[str] = field(default_factory=list)
    score: float | None = None
    hops: int | None = None

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {"type": self.type, "pages": self.pages}
        if self.score is not None:
            payload["score"] = self.score
        if self.hops is not None:
            payload["hops"] = self.hops
        return payload


@dataclass(frozen=True)
class TrajectoryTrace:
    query: str
    steps: list[TraceStep] = field(default_factory=list)
    tool_calls: dict[str, int] = field(default_factory=dict)
    iterations: int = 1
    stopped_reason: str = ""
    raw_source_created: bool = False
    compile_log_created: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "query": self.query,
            "steps": [step.to_dict() for step in self.steps],
            "tool_calls": dict(self.tool_calls),
            "iterations": self.iterations,
            "stopped_reason": self.stopped_reason,
            "raw_source_created": self.raw_source_created,
            "compile_log_created": self.compile_log_created,
        }


def assert_local_only(trace: TrajectoryTrace) -> None:
    if trace.tool_calls.get("searxng", 0) != 0:
        raise TrajectoryAssertionError("local_only eval touched Web search")


def assert_max_iterations(trace: TrajectoryTrace, max_iterations: int) -> None:
    if trace.iterations > max_iterations:
        raise TrajectoryAssertionError(
            f"iterations exceeded limit: {trace.iterations} > {max_iterations}"
        )


def assert_stopped_reason(trace: TrajectoryTrace, expected: str) -> None:
    if trace.stopped_reason != expected:
        raise TrajectoryAssertionError(
            f"stopped_reason mismatch: expected {expected}, got {trace.stopped_reason}"
        )


def assert_web_expansion_created_raw_source(trace: TrajectoryTrace) -> None:
    if not trace.raw_source_created:
        raise TrajectoryAssertionError("web expansion did not create a raw source")


def assert_compile_log_created(trace: TrajectoryTrace) -> None:
    if not trace.compile_log_created:
        raise TrajectoryAssertionError("compile did not create a log entry")


__all__ = [
    "TraceStep",
    "TrajectoryAssertionError",
    "TrajectoryTrace",
    "assert_compile_log_created",
    "assert_local_only",
    "assert_max_iterations",
    "assert_stopped_reason",
    "assert_web_expansion_created_raw_source",
]
