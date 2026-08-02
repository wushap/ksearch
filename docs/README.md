# ksearch Documentation

English | [简体中文](./README.zh-CN.md)

This directory contains user guides, migration notes, design notes, and developer references for `ksearch`.

## Start Here

- [LLM Wiki Mode](./llm-wiki-mode.md): Raw / Wiki / Schema storage, ingest, lint, trace, export, and Obsidian usage.
- [CLI Reference](./cli.md): task-oriented command examples for `search`, `kbase`, `wiki`, `optimize`, evals, and system commands.
- [Offline Evals](./evals.md): deterministic regression guardrails for wiki-first retrieval and runtime trajectories.
- [v0.3 Migration Guide](./migration-v0.3.md): how to adopt the Compounding LLM Wiki alpha without breaking existing cache or kbase workflows.
- [Project Architecture](./project-architecture.md): module boundaries, runtime flows, source-of-truth model, and compatibility shims.
- [Content Optimization](./content-optimization.md): Ollama-backed evaluation, refinement, and synthesis pipeline.

## Recommended Reading Paths

For first-time users:

1. Read the root [README](../README.md).
2. Run the offline sandbox from [LLM Wiki Mode](./llm-wiki-mode.md#offline-sandbox).
3. Keep [CLI Reference](./cli.md) nearby while trying commands.

For existing `ksearch` users upgrading to v0.3:

1. Read [v0.3 Migration Guide](./migration-v0.3.md).
2. Bootstrap a wiki store with `ksearch wiki bootstrap`.
3. Run `ksearch wiki lint` and `ksearch test-evals --format json` before relying on wiki-first workflows.

For contributors:

1. Read [Project Architecture](./project-architecture.md).
2. Check the focused design notes under [`docs/dev/`](./dev/).
3. Run the verification commands listed in the release readiness note when touching wiki, eval, or MCP behavior.

## Language Coverage

The main user-facing guides have English and Simplified Chinese versions. Developer notes under `docs/dev/` are currently English-first because they are implementation records and release audit artifacts.
