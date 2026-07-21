# Baseline Audit

Date: 2026-05-27
Branch: `feature/compounding-llm-wiki`

This audit anchors the current behavior before the compounding wiki refactor proceeds further. The worktree already contained uncommitted changes when this audit was written, so this is a current-state baseline rather than a pristine pre-change snapshot.

## Command Tree

Observed with `uv run ksearch --help`:

```text
ksearch
  search
  stats
  config
  health
  optimize
  kbase
    ingest
    query
    list
    clear
    delete
    reset
  wiki
    bootstrap
```

`wiki bootstrap` is the first alpha wiki command and currently creates the Raw / Wiki / Schema scaffold.

## Config Fields

Current `DEFAULT_CONFIG` fields:

```text
searxng_url
store_root
store_dir
index_db
max_results
timeout
format
time_range
no_cache
only_cache
only_kbase
verbose
kbase_mode
kbase_dir
kbase_top_k
qdrant_url
embedding_mode
embedding_model
embedding_dimension
ollama_url
allow_embedding_fallback
iterative_enabled
max_iterations
max_time_seconds
fact_threshold
exploration_threshold
scoring_weights
hybrid_search
rerank_enabled
rerank_model
bm25_top_k
vector_top_k
rrf_k
optimization_enabled
optimization_model
optimization_api_format
optimization_url
optimization_max_iterations
optimization_confidence_threshold
optimization_max_time_seconds
optimization_temperature
kbase_clean_enabled
kbase_clean_model
kbase_clean_url
kbase_clean_api_format
```

`config.example.json` is covered by `tests/test_config.py::test_root_config_example_matches_default_config`.

## Test Status

Commands run:

```text
uv sync
uv run pytest tests/test_storage_layout.py tests/test_wiki_bootstrap.py tests/test_config.py -q
uv run pytest tests/test_cli_common.py tests/test_main.py::test_search_command_accepts_kbase_dir_for_only_cache_flow -q
uv run pytest -q
```

Results:

```text
uv sync: passed
focused tests: 28 passed in 1.70s
cache-only probe regression tests: 7 passed in 16.67s
full suite: 307 passed, 2 skipped in 112.07s
```

Skipped tests are declared in `tests/test_embeddings.py` for live Ollama and sentence-transformers-dependent paths.

## CLI Smoke Status

Commands run:

```text
uv run ksearch --help
uv run ksearch search "test query" --only-cache
uv run ksearch kbase --help
uv run ksearch optimize --help
uv run ksearch wiki --help
```

Results:

```text
ksearch --help: passed
ksearch kbase --help: passed
ksearch optimize --help: passed
ksearch wiki --help: passed
ksearch search "test query" --only-cache --timeout 1: passed, returned no results
```

## Current Cache Behavior

`search` builds `CacheManager`, `SearXNGClient`, `ContentConverter`, and `SearchEngine`. With plain `--only-cache`, search now avoids optional kbase, rerank, and optimization probes and reads cached entries through the cache layer. Explicit `--only-cache --kbase ...` still permits kbase retrieval from the requested local backend.

Cache storage remains under `store_dir` and `index_db`; existing cache behavior has not been moved into the wiki layout.

## Current Kbase Behavior

`kbase` supports Chroma and Qdrant backends. Chroma is embedded and persists under `kbase_dir`; Qdrant expects a service at `qdrant_url`. Embeddings default to Ollama with strict fallback disabled unless `allow_embedding_fallback` is enabled. Current kbase ingestion also has an optional content-cleaning hook controlled by `kbase_clean_*` config fields.

## Current Optimize Behavior

`optimize` uses `OllamaChatClient` for iterative assessment and synthesis. The current client supports Ollama and OpenAI-compatible local chat APIs via `optimization_api_format` and `optimization_url`. It checks server and model availability before running.

## Ollama JSON Parsing Behavior

Ollama chat requests use `/api/chat` with `stream: false` and `format: json` when JSON is requested. The client expects `message.content` in the response and raises `RuntimeError` for unexpected response shapes. OpenAI-compatible mode uses `/v1/chat/completions`, starts with `response_format: {"type": "json_object"}`, and retries with a loose JSON schema if the server rejects that response format.

## Top-Level Shims

Existing compatibility modules remain:

```text
src/ksearch/search.py
src/ksearch/cache.py
src/ksearch/kbase.py
src/ksearch/config.py
src/ksearch/cli_search.py
src/ksearch/cli_kbase.py
src/ksearch/cli_optimize.py
src/ksearch/cli_system.py
```

The first alpha migration should add documented `DeprecationWarning` behavior to top-level shims only after internal imports have been moved to domain packages.

## Docker And Service Assumptions

Local integration flows assume:

```text
SearXNG at http://localhost:48888
Ollama at http://localhost:11434
Qdrant at http://localhost:6333
```

`docker compose up -d` is the documented way to start these services. Live Ollama integration additionally needs `nomic-embed-text` and `gemma4:e2b` pulled.

## Migration Risks

- `store_dir` and new `store_root` both point at `~/.ksearch/store`; future wiki work must avoid breaking existing cache paths.
- Chroma/Qdrant collections currently predate the Raw / Wiki / Schema layer split.
- Top-level compatibility shims are still imported by CLI code and need a staged migration.
- Local LLM outputs are not deterministic enough for a hard CI gate; deterministic lint/schema/provenance checks should gate first.
- Raw immutability should be enforced in code rather than relying on platform-specific file permissions.
