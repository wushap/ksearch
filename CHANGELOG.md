# Changelog

## v0.3.0-alpha.1 - Unreleased

### Added

- Compounding LLM Wiki system with Raw / Wiki / Schema storage, source registry, Markdown page parser, compiler, lint, trace, export, and local wiki search/query.
- Wiki-first iterative runtime that can use local Markdown knowledge before kbase or web expansion.
- Offline eval runner with deterministic trajectory assertions, advisory judge scores, JSON reports, and baseline comparison scaffolding.
- Transport-neutral MCP-style facade for wiki and eval tools with structured `{ok, result, warnings, errors}` responses.
- Offline `examples/llm-wiki` sandbox with raw evidence, compiled pages, contradiction warning, lint report, and golden eval case.
- GitHub Actions CI workflow for unit tests, scoped static lint, wiki fixture lint, offline eval smoke, package build, and artifact upload.

### Changed

- kbase vector usage is separated by collection boundaries so raw sources, wiki pages, and cache pages do not share payload contracts.
- `ksearch optimize --save-report` can write structured reports into the wiki reports area.
- Compatibility shims remain available but delegate to domain packages.
- Chroma and sentence-transformers are optional extras instead of base install dependencies, keeping the default CLI/wiki wheel install lightweight.

### Breaking Changes

- No intentional CLI-breaking changes are introduced for alpha. Existing `search`, `kbase`, `optimize`, `stats`, `config`, and `health` commands remain available.
- `ksearch kbase lint` now delegates to wiki lint because Markdown wiki assets are the primary lint target in v0.3.
- Vector payloads are separated by collection layer. Integrations that assumed one mixed vector collection should migrate to `ksearch_raw_sources`, `ksearch_wiki_pages`, or `ksearch_cache_pages`.

### Shim Deprecation Plan

- v0.3 alpha: top-level compatibility shims remain and emit `DeprecationWarning`.
- v0.3.x: warnings stay documented while internal imports use domain packages.
- v0.4.0: deprecated shims may be removed.

### Eval Baseline Scores

Current offline baseline from `ksearch test-evals --format json`:

| Case | Type | Score | Judge faithfulness | Passed |
| --- | --- | --- | --- | --- |
| `local_hit_agent_memory` | `local_only` | `1.00` | `1.00` | yes |
| `api_deprecation_conflict` | `incremental_update` | `1.00` | `1.00` | yes |
| `typo_vector_recall` | `fuzzy_retrieval` | `1.00` | `1.00` | yes |
| `safe_convergence_unknown` | `safe_convergence` | `1.00` | `0.90` | yes |

Summary: `4 passed`, `0 failed`.

### Known Limitations

- LLM-as-a-judge is advisory unless `--strict-judge` is used.
- CI runs scoped Ruff and mypy over the new wiki/eval/MCP surface; full-repo static lint still has legacy findings.
- The example sandbox has one intentional unresolved contradiction warning, so strict wiki lint fails by design.
- Async compile/job queue behavior is not part of this alpha; ingest compiles synchronously unless `--no-compile`.
- Clean base wheel install verifies `ksearch --help` and `ksearch wiki --help`; vector backends still require extras such as `.[chroma]`, `.[qdrant]`, or `.[all]`.

### Migration

- See [docs/migration-v0.3.md](docs/migration-v0.3.md).
