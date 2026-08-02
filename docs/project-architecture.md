# Project Architecture

English | [简体中文](./project-architecture.zh-CN.md)

## Overview

`ksearch` is a research-oriented CLI that combines:

- local Markdown cache
- semantic knowledge-base retrieval
- hybrid BM25 + vector retrieval
- Ollama-based reranking and post-processing optimization
- live web search
- iterative kbase-first expansion
- local Markdown wiki graph retrieval

The current codebase is organized around domain boundaries while preserving compatibility with older module entrypoints.

## Source-Of-Truth Model

The v0.3 wiki architecture separates durable knowledge from acceleration layers:

```text
Raw Sources Layer
  -> LLM Wiki Compiler
  -> Markdown Wiki Graph
  -> Runtime Query / Optimize / Evals / Export
```

- `raw/` contains immutable evidence: source files, URL snapshots, assets, and the source registry.
- `wiki/` contains compiled Markdown pages. These pages are the source of truth for durable knowledge.
- `schema/` contains schema, page templates, and agent rules that define the compiler contract.
- `indexes/` contains derived acceleration data such as Chroma, Qdrant, BM25, and wiki shadow manifests.
- `evals/` contains golden cases and saved regression reports.

If a vector database, BM25 index, export, or shadow index disagrees with Markdown, Markdown wins and the derived artifact should be rebuilt.

## High-Level Flow

There are four main search-centric user-facing flows, plus system/admin commands such as `stats`, `config`, `health`, `wiki ...`, and `kbase ...`:

1. Standard search
2. Iterative kbase-first search
3. Local wiki search/query
4. AI content optimization

Standard search:

1. Read defaults, config file, and CLI options
2. Probe optional capabilities and auto-disable unavailable kbase/rerank/optimization stages unless explicitly requested
3. Query the kbase first when enabled, using hybrid retrieval and optional reranking
4. Search local cache
5. Query SearXNG when cache/web search is still needed
6. Extract main webpage content
7. Convert and clean content into Markdown
8. Save results into local cache
9. Merge and render results for CLI output

Iterative search:

1. Classify the query as fact-style or exploration-style
2. Search the local Markdown wiki first when `wiki_first_enabled` is true
3. Score local wiki sufficiency and return wiki-only results when confidence is high enough
4. Search kbase when wiki context is insufficient
5. Expand to web only when local knowledge is insufficient and `allow_web_expansion` is true
6. Save extracted content to cache
7. Ingest web content into kbase
8. Register web content under `raw/snapshots/` and compile it into wiki pages when `compile_web_results` is true
9. Re-check sufficiency and convergence
10. Optionally run Ollama-based post-processing on the combined results
11. Stop when thresholds or hard limits are met

Local wiki search/query:

1. Load Markdown wiki pages from the configured store root
2. Parse titles, aliases, page types, confidence scores, and `[[wiki-links]]`
3. Score pages with lexical/fuzzy matching and alias expansion
4. Expand seed pages through the wiki graph up to `max_graph_hops`
5. Combine BM25-like, vector-like, link graph, and freshness scores using `wiki_retrieval_weights`
6. Return explainable local results without touching SearXNG, Qdrant, Ollama, or Chroma

AI content optimization:

1. Receive initial results from `ksearch optimize` or from iterative post-processing
2. Aggregate content from results
3. Evaluate content quality with an Ollama chat model (returns action/confidence/gaps)
4. In standalone optimize mode, re-search with refinement queries when gaps remain
5. Repeat evaluation until confidence threshold or max iterations reached
6. Synthesize final optimized content via Ollama

## Module Layout

### `src/ksearch/web/`

Responsible for web retrieval and page content extraction.

- `src/ksearch/web/search_client.py`: SearXNG API client
- `src/ksearch/web/url_policy.py`: URL skip rules
- `src/ksearch/web/cleaner.py`: Markdown noise cleanup
- `src/ksearch/web/extractor.py`: main-body extraction and fallback conversion

### `src/ksearch/cache_layer/`

Responsible for cache persistence.

- `src/ksearch/cache_layer/repository.py`: SQLite metadata storage and queries
- `src/ksearch/cache_layer/store.py`: Markdown file storage
- `src/ksearch/cache_layer/service.py`: `CacheManager` compatibility facade

### `src/ksearch/searching/`

Responsible for standard search orchestration.

- `src/ksearch/searching/service.py`: cache-first + network fallback search flow used by `search` and `optimize`

### `src/ksearch/knowledge/`

Responsible for knowledge-base internals.

- `src/ksearch/knowledge/bm25_index.py`: lexical BM25 index for hybrid retrieval
- `src/ksearch/knowledge/chunking.py`: content chunking
- `src/ksearch/knowledge/reranker.py`: Ollama-backed candidate reranking
- `src/ksearch/knowledge/vector_store.py`: Chroma/Qdrant adapter
- `src/ksearch/knowledge/service.py`: ingest/search service assembly

### `src/ksearch/wiki/`

Responsible for the Compounding LLM Wiki layer.

- `src/ksearch/wiki/page.py`: Markdown/frontmatter parsing, validation, wikilink and provenance extraction
- `src/ksearch/wiki/bootstrap.py`: Raw/Wiki/Schema storage scaffold
- `src/ksearch/wiki/ingest.py`: raw file and URL ingestion
- `src/ksearch/wiki/compiler/`: source-to-wiki compile prompts, deterministic engine, upsert, and linker
- `src/ksearch/wiki/indexer.py`: regenerates and checks `wiki/index.md`
- `src/ksearch/wiki/lint.py`: schema, link, provenance, contradiction, index, and shadow-index lint
- `src/ksearch/wiki/shadow_index.py`: derived wiki index payload manifest and drift guard
- `src/ksearch/wiki/graph.py`: bounded wikilink graph expansion with explanations
- `src/ksearch/wiki/search.py`: offline lexical/vector-like/hybrid wiki retrieval used by `ksearch wiki search` and `ksearch wiki query`

### `src/ksearch/mcp/`

Responsible for the agent-facing tool surface.

- `src/ksearch/mcp/server.py`: transport-neutral MCP-style facade with discoverable tool schemas and structured `{ok, result, warnings, errors}` responses. It delegates to existing wiki and eval services instead of duplicating business logic.

### `src/ksearch/iterative_flow/`

Responsible for iterative search policy and orchestration.

- `src/ksearch/iterative_flow/query.py`: query classification
- `src/ksearch/iterative_flow/sufficiency.py`: sufficiency scoring
- `src/ksearch/iterative_flow/convergence.py`: convergence and iteration boundaries
- `src/ksearch/iterative_flow/engine.py`: iterative orchestration

### `src/ksearch/cli/`

Responsible for CLI command registration.

- `src/ksearch/cli/search.py`: top-level `search`
- `src/ksearch/cli/kbase.py`: `kbase` subcommands
- `src/ksearch/cli/system.py`: `stats`, `config`, `health`
- `src/ksearch/cli/optimize.py`: `optimize` command for AI content optimization
- `src/ksearch/cli/wiki.py`: `wiki` subcommands for bootstrap, ingest, compile, search, query, lint, index, log, trace, and registry inspection

### `src/ksearch/content_optimization/`

Responsible for AI-driven content optimization using LLMs via Ollama.

- `src/ksearch/content_optimization/ollama_client.py`: Ollama `/api/chat` client for LLM generation (distinct from embedding `/api/embeddings`)
- `src/ksearch/content_optimization/prompts.py`: prompt templates for evaluation, refinement query generation, and content synthesis
- `src/ksearch/content_optimization/evaluator.py`: LLM-based quality assessment returning structured `QualityAssessment`
- `src/ksearch/content_optimization/optimizer.py`: iterative refinement orchestrator reused by `ksearch optimize` and iterative post-processing

### Shared Runtime Helpers

Cross-cutting helpers still live at the package root when they are shared across domains.

- `src/ksearch/config.py`: defaults, legacy key aliases, path expansion, and merged runtime config
- `src/ksearch/cli_common.py`: capability probes, kbase construction, console formatting, and runtime degradation rules
- `src/ksearch/models.py`: shared dataclasses for cache, search, kbase, and optimization flows

## Compatibility Layer

Older top-level modules are still present as compatibility shims so existing imports continue to work:

- `src/ksearch/converter.py`
- `src/ksearch/cache.py`
- `src/ksearch/search.py`
- `src/ksearch/kbase.py`
- `src/ksearch/content_opt.py` (content optimization)
- `src/ksearch/iterative_query.py`
- `src/ksearch/iterative_sufficiency.py`
- `src/ksearch/iterative_convergence.py`
- `src/ksearch/iterative_engine.py`
- `src/ksearch/cli_search.py`
- `src/ksearch/cli_kbase.py`
- `src/ksearch/cli_optimize.py` (optimize command registration)
- `src/ksearch/cli_system.py`

`src/ksearch/__main__.py` still imports these legacy CLI wrappers, while the real command implementations live under `src/ksearch/cli/`. These files should stay thin and delegate to the new domain modules.

## Core Data Boundaries

Important types:

- `CacheEntry`
- `SearchResult`
- `ResultEntry`
- `KnowledgeBaseEntry`
- `KnowledgeBaseSearchResult`
- `QualityAssessment` (content optimization quality evaluation result)
- `OptimizationResult` (content optimization pipeline result)

## Storage Boundaries

Cache storage:

- SQLite index for cache metadata
- Markdown files for cached page content

Knowledge-base storage:

- Chroma embedded persistence or Qdrant server backend
- persisted embedding metadata JSON for compatibility checks

Vector collection boundaries:

- Raw source vectors use `ksearch_raw_sources`
- Wiki page vectors use `ksearch_wiki_pages`
- Cache/kbase page vectors use `ksearch_cache_pages`

Every vector payload must include `layer`, `path`, `content_hash`, `last_indexed`, and either `source_id` or `wiki_page_id`. Known layer collections validate payload shape on write and filter mismatched layers on retrieval so, for example, `ksearch_wiki_pages` does not return cache chunks.

## Design Intent

This architecture aims to keep:

- orchestration logic separate from persistence details
- extraction logic separate from search orchestration
- vector-store details separate from kbase public behavior
- runtime capability probing separate from command handlers
- CLI registration separate from business logic

The result is a codebase that is easier to test, refactor, and extend without breaking old import surfaces.
