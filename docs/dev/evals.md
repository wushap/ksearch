# Offline Evals

`ksearch test-evals` runs deterministic offline guardrails from `tests/fixtures/evals/eval_golden_set.json`.

Current cases cover:

- `local_only`: proves a local-only trajectory does not call SearXNG.
- `incremental_update`: verifies the fixture expresses an API deprecation contradiction and compile logging is represented in the trace.
- `fuzzy_retrieval`: checks expected recall for typo-tolerant retrieval.
- `safe_convergence`: verifies iteration limits and `safe_convergence` stopping behavior.

The runner does not call real Web, Ollama, Qdrant, or Chroma services. It is an alpha hard-gate scaffold for trajectory assertions.

Thresholds live in config under `eval_thresholds`:

```json
{
  "recall_at_5_min": 0.8,
  "faithfulness_min": 0.85,
  "faithfulness_max_drop": 0.03,
  "context_relevance_min": 0.8
}
```

`recall_at_5_min` is a hard deterministic gate. Judge score thresholds and baseline drift are advisory unless `--strict-judge` is used.

Judge behavior:

- Each case includes an advisory judge result with context relevance, faithfulness, answer relevancy, schema compliance, contradiction handling, and citation coverage.
- The default judge path is deterministic fallback scoring.
- A future live judge can use a fixed model, low temperature, JSON schema, and retries, but `temperature=0` should not be described as perfectly deterministic.
- Judge failures are advisory unless `--strict-judge` is used.

Commands:

```bash
ksearch test-evals
ksearch test-evals --format json
ksearch test-evals --compare-with main
ksearch test-evals --strict-judge
ksearch test-evals --format json --output-path /tmp/ksearch-eval-report.json
ksearch test-evals --save-report
```

`--compare-with` accepts either a JSON report path or a git ref that contains `tests/fixtures/evals/eval_baseline_report.json`. When no baseline report is available, the runner records that state in JSON and still passes so the current report can become the first CI artifact.
