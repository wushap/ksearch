# Offline Evals

English | [简体中文](./evals.zh-CN.md)

`ksearch test-evals` runs deterministic regression guardrails for the wiki-first runtime. The default golden set lives at `tests/fixtures/evals/eval_golden_set.json`.

## What Evals Check

- `local_only`: verifies a local wiki trajectory does not call SearXNG, Ollama, Qdrant, or Chroma.
- `incremental_update`: verifies a raw update records an API deprecation contradiction.
- `fuzzy_retrieval`: checks recall for typo-tolerant local retrieval.
- `safe_convergence`: verifies iteration limits and stopping behavior.

These cases are trajectory assertions, not only final-answer checks.

## Run

```bash
ksearch test-evals
ksearch test-evals --format json
ksearch test-evals --golden-path examples/llm-wiki/evals/eval_golden_set.json --format json
ksearch test-evals --format json --output-path /tmp/ksearch-eval-report.json
ksearch test-evals --save-report
```

`--save-report` writes under the configured eval runs directory. `--output-path` writes exactly where requested.

## Thresholds

Thresholds are configured under `eval_thresholds`:

```json
{
  "recall_at_5_min": 0.8,
  "faithfulness_min": 0.85,
  "faithfulness_max_drop": 0.03,
  "context_relevance_min": 0.8
}
```

`recall_at_5_min` is a hard deterministic gate. Judge thresholds are advisory unless `--strict-judge` is used.

## Advisory Judge

Each case may include deterministic fallback judge scores for:

- faithfulness
- context relevance
- answer relevancy
- schema compliance
- contradiction handling
- citation coverage

The default judge is offline and deterministic. A future live judge can use a fixed model, low temperature, JSON schema, and retries, but model output should still be treated as probabilistic.

## Baseline Comparison

```bash
ksearch test-evals --compare-with main --format json
ksearch test-evals --compare-with ./baseline-report.json --format json
```

`--compare-with` accepts either a JSON report path or a git ref containing `tests/fixtures/evals/eval_baseline_report.json`. If no baseline exists, the run passes and records that the baseline is unavailable so the current report can become the first CI artifact.

## CI Usage

A release CI job should run:

```bash
uv run ksearch test-evals --format json --output-path artifacts/eval-report.json
```

For stricter branches:

```bash
uv run ksearch test-evals --strict-judge --compare-with main --format json --output-path artifacts/eval-report.json
```
