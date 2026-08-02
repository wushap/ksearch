# LLM Wiki Mode

English | [简体中文](./llm-wiki-mode.zh-CN.md)

`ksearch wiki` is the local-first knowledge layer for v0.3. It turns raw evidence into a Markdown wiki graph that can be searched, linted, exported, and used by agents without relying on a live model or network at query time.

## Mental Model

```text
raw/      immutable evidence and source registry
wiki/     compiled Markdown pages and audit log
schema/   page contract, templates, and agent rules
indexes/  derived acceleration layers
evals/    regression guardrails
```

Markdown files under `wiki/` are the source of truth. Chroma, Qdrant, BM25, graph JSON, Mermaid, and shadow index files are rebuildable derivatives.

## Bootstrap

```bash
ksearch wiki bootstrap
```

This creates the Raw / Wiki / Schema scaffold under `store_root`, which defaults to `~/.ksearch/store`. You can override it per command:

```bash
ksearch wiki bootstrap --root ./my-store
KSEARCH_STORE_ROOT=./my-store ksearch wiki lint
```

## Ingest And Compile

Use raw ingestion for immutable evidence:

```bash
ksearch wiki ingest-file ./notes/api-change.md
ksearch wiki ingest-url https://example.com/release-notes
```

By default, ingestion registers the raw source and compiles it synchronously. Use `--no-compile` when you want to inspect or batch sources first:

```bash
ksearch wiki ingest-file ./notes/api-change.md --no-compile
ksearch wiki compile sha256:<source-hash>
```

The compiler updates pages incrementally. It should upsert sections and preserve manual edits instead of rewriting entire pages.

## Page Contract

Concept pages use:

```text
Summary
Key Claims
Evidence
Related Concepts
Contradictions
Open Questions
Source Notes
```

Entity pages use:

```text
Summary
Timeline
Relationships
Evidence
Contradictions
Open Questions
Source Notes
```

Important claims should cite raw evidence with `[source: sha256:<hash>]`. Relationships should use `[[wiki-links]]`.

## Contradictions

Contradictions are first-class. Do not delete older claims just because newer evidence conflicts. Record the conflict in frontmatter `contradictions` and in the `## Contradictions` section.

`ksearch wiki lint` reports unresolved contradictions as warnings. `--strict` treats warnings as failures, which is useful when a release branch should not ship unresolved conflicts.

## Querying

```bash
ksearch wiki search "agent memory" --json
ksearch wiki query "what changed in Example API?"
```

Wiki search is local-only. It loads Markdown pages, expands titles and aliases, follows bounded `[[wiki-links]]`, and returns explainable scores. It does not call SearXNG, Qdrant, Chroma, or Ollama.

Iterative search can use the wiki first before kbase or web expansion. Relevant config:

```json
{
  "max_graph_hops": 2,
  "allow_web_expansion": true,
  "compile_web_results": true,
  "wiki_retrieval_weights": {
    "bm25": 0.35,
    "vector": 0.35,
    "link_graph": 0.2,
    "freshness": 0.1
  }
}
```

## Lint, Trace, And Indexes

```bash
ksearch wiki lint
ksearch wiki trace "Example API" --line 27
ksearch wiki reindex
ksearch wiki index-status
ksearch wiki index rebuild
ksearch wiki index check
```

Lint checks schema, frontmatter, required sections, broken links, missing source markers, unresolved contradictions, index drift, and shadow-index drift. Trace follows a `[source: sha256:...]` marker back to the raw source registry when available.

## Export

```bash
ksearch wiki export --format markdown --out ./dist/wiki --zip
ksearch wiki export --format graph-json --out ./dist/wiki-graph.json
ksearch wiki export --format mermaid --out ./dist/wiki-graph.md
```

Exports lint first by default and block on lint errors. Warnings do not block unless your CI separately runs strict lint.

## Obsidian Usage

The wiki is plain Markdown with YAML frontmatter and `[[wikilinks]]`, so it can be opened as an Obsidian vault:

1. Open the store root or its `wiki/` directory in Obsidian.
2. Keep `raw/` read-only by convention; edit compiled pages under `wiki/` when applying human corrections.
3. Run `ksearch wiki lint --root <store>` after manual edits.
4. Run `ksearch wiki reindex --root <store>` after adding, renaming, or deleting pages.

Avoid Obsidian plugins that rewrite frontmatter keys or link text automatically unless you re-run lint afterward.

## MCP And Agents

Agents can use the transport-neutral `KsearchMCPServer` facade from `ksearch.mcp.server`. Tool responses use:

```json
{
  "ok": true,
  "result": {},
  "warnings": [],
  "errors": []
}
```

Exposed tools include `wiki_bootstrap`, `wiki_ingest_url`, `wiki_ingest_file`, `wiki_compile`, `wiki_query`, `wiki_search`, `wiki_lint`, `wiki_trace`, `wiki_export`, and `test_evals`.

## Offline Sandbox

The repository includes a demo store at `examples/llm-wiki`:

```bash
uv run ksearch wiki lint --root examples/llm-wiki --format json
uv run ksearch wiki search "agent memory" --root examples/llm-wiki --json
uv run ksearch wiki export --root examples/llm-wiki --format graph-json --out /tmp/ksearch-example-graph.json --json
uv run ksearch test-evals --golden-path examples/llm-wiki/evals/eval_golden_set.json --format json
```

The sandbox has one intentional unresolved contradiction warning and zero lint errors.
