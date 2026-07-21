"""Advisory eval judge with deterministic fallback checks."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any, Protocol


class JudgeClient(Protocol):
    def generate(self, prompt: str, system: str = "", format_json: bool = False, temperature: float | None = None) -> str:
        ...


@dataclass(frozen=True)
class JudgeResult:
    case_id: str
    context_relevance: float
    faithfulness: float
    answer_relevancy: float
    schema_compliance: float
    contradiction_handling: float
    citation_coverage: float
    passed: bool
    notes: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "case_id": self.case_id,
            "context_relevance": self.context_relevance,
            "faithfulness": self.faithfulness,
            "answer_relevancy": self.answer_relevancy,
            "schema_compliance": self.schema_compliance,
            "contradiction_handling": self.contradiction_handling,
            "citation_coverage": self.citation_coverage,
            "passed": self.passed,
            "notes": self.notes,
        }


def judge_case(
    *,
    case_id: str,
    query: str,
    answer: str,
    context: str,
    expected_citations: list[str] | None = None,
    expects_contradiction: bool = False,
    client: JudgeClient | None = None,
    retries: int = 1,
) -> JudgeResult:
    """Judge an eval case, using JSON LLM output when supplied and fallback checks otherwise."""
    if client is not None:
        parsed = try_llm_judge(
            client=client,
            case_id=case_id,
            query=query,
            answer=answer,
            context=context,
            expected_citations=expected_citations or [],
            expects_contradiction=expects_contradiction,
            retries=retries,
        )
        if parsed is not None:
            return parsed
    return deterministic_judge(
        case_id=case_id,
        query=query,
        answer=answer,
        context=context,
        expected_citations=expected_citations or [],
        expects_contradiction=expects_contradiction,
    )


def try_llm_judge(
    *,
    client: JudgeClient,
    case_id: str,
    query: str,
    answer: str,
    context: str,
    expected_citations: list[str],
    expects_contradiction: bool,
    retries: int,
) -> JudgeResult | None:
    prompt = json.dumps(
        {
            "case_id": case_id,
            "query": query,
            "answer": answer,
            "context": context,
            "expected_citations": expected_citations,
            "expects_contradiction": expects_contradiction,
            "required_json_keys": [
                "case_id",
                "context_relevance",
                "faithfulness",
                "answer_relevancy",
                "schema_compliance",
                "contradiction_handling",
                "citation_coverage",
                "passed",
                "notes",
            ],
        },
        sort_keys=True,
    )
    system = (
        "You are an advisory eval judge. Return JSON only. "
        "Use a fixed low-temperature scoring rubric; do not claim perfect determinism."
    )
    for _attempt in range(max(1, retries)):
        try:
            raw = client.generate(prompt, system=system, format_json=True, temperature=0.1)
            payload = json.loads(raw)
            return judge_result_from_payload(case_id, payload)
        except Exception:
            continue
    return None


def deterministic_judge(
    *,
    case_id: str,
    query: str,
    answer: str,
    context: str,
    expected_citations: list[str],
    expects_contradiction: bool,
) -> JudgeResult:
    context_terms = content_terms(strip_source_markers(context))
    answer_terms = content_terms(strip_source_markers(answer))
    query_terms = content_terms(query)
    context_relevance = overlap_score(query_terms, context_terms)
    faithfulness = overlap_score(answer_terms, context_terms)
    answer_relevancy = overlap_score(query_terms, answer_terms)
    schema_compliance = 1.0 if answer.strip() else 0.0
    citation_coverage = citation_score(answer, expected_citations)
    contradiction_handling = contradiction_score(answer, expects_contradiction)
    passed = faithfulness >= 0.5 and citation_coverage >= 0.5 and contradiction_handling >= 0.5
    notes = "deterministic fallback judge"
    if not passed:
        notes = actionable_notes(
            faithfulness=faithfulness,
            citation_coverage=citation_coverage,
            contradiction_handling=contradiction_handling,
        )
    return JudgeResult(
        case_id=case_id,
        context_relevance=context_relevance,
        faithfulness=faithfulness,
        answer_relevancy=answer_relevancy,
        schema_compliance=schema_compliance,
        contradiction_handling=contradiction_handling,
        citation_coverage=citation_coverage,
        passed=passed,
        notes=notes,
    )


def judge_result_from_payload(case_id: str, payload: dict[str, Any]) -> JudgeResult:
    return JudgeResult(
        case_id=str(payload.get("case_id") or case_id),
        context_relevance=clamp_score(payload.get("context_relevance")),
        faithfulness=clamp_score(payload.get("faithfulness")),
        answer_relevancy=clamp_score(payload.get("answer_relevancy")),
        schema_compliance=clamp_score(payload.get("schema_compliance")),
        contradiction_handling=clamp_score(payload.get("contradiction_handling", 1.0)),
        citation_coverage=clamp_score(payload.get("citation_coverage")),
        passed=bool(payload.get("passed")),
        notes=str(payload.get("notes") or ""),
    )


def citation_score(answer: str, expected_citations: list[str]) -> float:
    if not expected_citations:
        return 1.0
    hits = sum(1 for citation in expected_citations if citation in answer)
    return hits / len(expected_citations)


def contradiction_score(answer: str, expects_contradiction: bool) -> float:
    if not expects_contradiction:
        return 1.0
    lowered = answer.lower()
    return 1.0 if "contradiction" in lowered or "conflict" in lowered or "deprecated" in lowered else 0.0


def content_terms(text: str) -> set[str]:
    return {
        token
        for token in re.findall(r"[a-zA-Z][a-zA-Z0-9_-]{2,}", text.lower())
        if token
        not in {
            "the",
            "and",
            "with",
            "from",
            "that",
            "this",
            "into",
            "only",
            "source",
            "sha256",
            "answer",
            "query",
        }
    }


def strip_source_markers(text: str) -> str:
    """Remove provenance markers before semantic overlap scoring."""
    return re.sub(r"\[source:[^\]]+\]", " ", text, flags=re.IGNORECASE)


def overlap_score(required: set[str], observed: set[str]) -> float:
    if not required:
        return 1.0
    return len(required & observed) / len(required)


def clamp_score(value: Any) -> float:
    try:
        numeric = float(value)
    except (TypeError, ValueError):
        return 0.0
    return max(0.0, min(1.0, numeric))


def actionable_notes(*, faithfulness: float, citation_coverage: float, contradiction_handling: float) -> str:
    notes = []
    if faithfulness < 0.6:
        notes.append("faithfulness below threshold: answer contains terms not grounded in context")
    if citation_coverage < 0.5:
        notes.append("citation coverage below threshold: expected source markers missing")
    if contradiction_handling < 0.5:
        notes.append("contradiction handling below threshold: expected conflict not identified")
    return "; ".join(notes) if notes else "judge score below threshold"


__all__ = [
    "JudgeResult",
    "deterministic_judge",
    "judge_case",
]
