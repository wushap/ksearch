# CLI Reference

English | [简体中文](./cli.zh-CN.md)

This is a task-oriented reference for the main command groups. Run `ksearch --help` or any subcommand `--help` for exact option defaults.

## Search

```bash
ksearch search "python asyncio"
ksearch search "rust async" --only-cache
ksearch search "task cancellation" --kbase chroma
ksearch search "how does cancellation propagate" --kbase chroma --iterative
```

`search` is the mixed workflow: cache first, optional kbase, optional web, optional iterative expansion, and optional optimization. Default runs probe optional services and auto-disable unavailable stages. Explicit flags such as `--kbase`, `--iterative`, or `--rerank` fail fast when required services are unavailable.

## kbase

```bash
ksearch kbase ingest ~/notes --source manual
ksearch kbase add ~/notes --source manual
ksearch kbase query "async programming best practices" --top-k 5
ksearch kbase search "async programming best practices" --top-k 5
ksearch kbase reindex
ksearch kbase list
ksearch kbase delete ~/old-notes/test.md
ksearch kbase clear --confirm
ksearch kbase reset --confirm --embedding-model nomic-embed-text --embedding-dimension 768
ksearch kbase lint
```

`kbase` is semantic retrieval over cache and local documents. It stores vectors in Chroma or Qdrant. It is not the source of truth for v0.3 wiki knowledge; it is a derived retrieval layer. `kbase lint` is an alias for wiki lint so older workflows can discover the new guardrail.

## Wiki

```bash
ksearch wiki bootstrap
ksearch wiki ingest-file ./notes/api-change.md
ksearch wiki ingest-url https://example.com/release-notes
ksearch wiki compile sha256:<source-hash>
ksearch wiki search "agent memory" --json
ksearch wiki query "what changed in Example API?"
ksearch wiki lint --format json
ksearch wiki trace "Example API" --line 27
ksearch wiki export --format markdown --out ./dist/wiki --zip
```

Wiki mode owns Raw / Wiki / Schema storage. It is the durable Markdown source of truth.

Useful admin commands:

```bash
ksearch wiki reindex
ksearch wiki index-status
ksearch wiki index rebuild
ksearch wiki index check
ksearch wiki log tail --lines 20
ksearch wiki log grep compile
ksearch wiki sources list
ksearch wiki sources export --out ./sources.jsonl
```

## Optimize

```bash
ksearch optimize "python asyncio best practices"
ksearch optimize "rust async runtime" --model gemma4:e2b --max-iterations 5 --confidence 0.9
ksearch optimize "summarize this" --file ./notes.md
ksearch optimize "distributed systems" --save-report --root ~/.ksearch/store
```

`optimize` uses a local LLM through Ollama or a configured compatible endpoint. Saved reports are written under `wiki/reports/` and logged.

## Evals

```bash
ksearch test-evals
ksearch test-evals --format json
ksearch test-evals --golden-path examples/llm-wiki/evals/eval_golden_set.json --format json
ksearch test-evals --strict-judge
ksearch test-evals --compare-with main --output-path /tmp/eval-report.json
```

Evals are offline by default and assert runtime trajectory, recall, contradiction handling, and convergence behavior.

## System

```bash
ksearch stats
ksearch config
ksearch health
ksearch --debug search "python asyncio"
```

`--debug` writes run artifacts under `~/.ksearch/debug/cli-<time>/`.

## Search vs kbase vs wiki

Use `search` when you want the full retrieval workflow and possible web expansion.

Use `kbase` when you want semantic retrieval over vectorized local/cache content.

Use `wiki` when you want durable, auditable Markdown knowledge with provenance, wikilinks, contradictions, lint, export, and agent-facing tools.
