"""Tests for advisory eval judge behavior."""

from __future__ import annotations

import json

from ksearch.testing.eval_judge import deterministic_judge, judge_case


class BadJSONClient:
    def generate(self, *args, **kwargs):
        return "not json"


class JSONClient:
    def generate(self, *args, **kwargs):
        return json.dumps(
            {
                "case_id": "llm_case",
                "context_relevance": 0.91,
                "faithfulness": 0.88,
                "answer_relevancy": 0.84,
                "schema_compliance": 1.0,
                "contradiction_handling": 1.0,
                "citation_coverage": 0.93,
                "passed": True,
                "notes": "Contradiction was correctly flagged.",
            }
        )


def test_hallucinated_answer_gets_lower_faithfulness_score():
    grounded = deterministic_judge(
        case_id="grounded",
        query="agent memory",
        answer="Agent memory stores durable context. [source: sha256:abc]",
        context="Agent memory stores durable context.",
        expected_citations=["sha256:abc"],
        expects_contradiction=False,
    )
    hallucinated = deterministic_judge(
        case_id="hallucinated",
        query="agent memory",
        answer="Agent memory controls satellites and invents unsupported facts. [source: sha256:abc]",
        context="Agent memory stores durable context.",
        expected_citations=["sha256:abc"],
        expects_contradiction=False,
    )

    assert hallucinated.faithfulness < grounded.faithfulness
    assert hallucinated.passed is False
    assert "faithfulness below threshold" in hallucinated.notes


def test_judge_outputs_json_serializable_result():
    result = deterministic_judge(
        case_id="json_case",
        query="api deprecation",
        answer="Contradiction: API v1 is deprecated. [source: sha256:abc]",
        context="API v1 is deprecated.",
        expected_citations=["sha256:abc"],
        expects_contradiction=True,
    )

    payload = result.to_dict()
    assert payload["case_id"] == "json_case"
    assert payload["passed"] is True
    json.dumps(payload)


def test_judge_uses_llm_json_when_available():
    result = judge_case(
        case_id="fallback",
        query="api",
        answer="answer",
        context="context",
        client=JSONClient(),
    )

    assert result.case_id == "llm_case"
    assert result.faithfulness == 0.88
    assert result.passed is True


def test_judge_falls_back_when_llm_json_is_invalid():
    result = judge_case(
        case_id="fallback",
        query="agent memory",
        answer="Agent memory stores durable context. [source: sha256:abc]",
        context="Agent memory stores durable context.",
        expected_citations=["sha256:abc"],
        client=BadJSONClient(),
    )

    assert result.case_id == "fallback"
    assert result.notes == "deterministic fallback judge"
