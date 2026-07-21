# ksearch LLM Wiki Sandbox

This is a fully offline miniature wiki store for trying the compounding wiki flow without SearXNG, Ollama, Qdrant, or network access.

## What Is Included

- `raw/snapshots/example-api-v2-deprecation.md`: immutable raw evidence.
- `wiki/concepts/agent-memory.md`: compiled concept page with sourced claims.
- `wiki/entities/example-api.md`: compiled entity page with an unresolved contradiction.
- `wiki/index.md`: generated-style wiki index.
- `wiki/log.md`: audit log for the sample ingest and compile.
- `schema/`: compiler and agent contract files.
- `evals/eval_golden_set.json`: offline eval case for the sample.
- `lint-report.json`: expected lint output. It has zero errors and one intentional warning for the unresolved contradiction.

## Run The Demo

From the repository root:

```bash
uv run ksearch wiki lint --root examples/llm-wiki --format json
uv run ksearch wiki search "agent memory" --root examples/llm-wiki --json
uv run ksearch wiki export --root examples/llm-wiki --format graph-json --out /tmp/ksearch-example-graph.json --json
uv run ksearch test-evals --golden-path examples/llm-wiki/evals/eval_golden_set.json --format json
```

The default lint command exits successfully because warnings are advisory. `--strict` fails by design until the unresolved contradiction in `wiki/entities/example-api.md` is resolved.

## Sandbox Contract

Raw sources are evidence and should not be edited in place. Wiki pages are compiled Markdown and are the source of truth. Derived indexes and exports can be rebuilt from `wiki/` and `schema/`.
