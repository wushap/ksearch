# Migration Guide: v0.3 Compounding Wiki

English | [简体中文](./migration-v0.3.zh-CN.md)

v0.3 adds a Markdown wiki layer without removing the older cache and kbase workflows.

## What Changed

- `search` remains the full cache/kbase/web workflow.
- `kbase` remains semantic retrieval over vectorized local/cache content.
- `wiki` is the new durable knowledge layer with Raw / Wiki / Schema storage.
- Markdown under `wiki/` is the source of truth.
- Vector DB collections and shadow indexes are derived and rebuildable.
- Iterative search can check the wiki first before kbase or web expansion.
- Offline evals provide regression guardrails for trajectory behavior.

## Breaking Changes And Compatibility

No intentional command removal is included in v0.3.0-alpha.1. Existing top-level imports and CLI commands remain available.

Compatibility shims such as `ksearch.search`, `ksearch.cache`, `ksearch.kbase`, and `ksearch.config` emit `DeprecationWarning` during the v0.3 alpha line. Internal code should import from domain packages. The planned removal window is v0.4.0.

`ksearch kbase lint` now acts as an alias for wiki lint. This is a behavior change in scope, but it preserves discoverability for older kbase-centric workflows.

## Storage Layout

New store root:

```text
~/.ksearch/store/
  raw/
  wiki/
  schema/
  indexes/
  evals/
```

`store_root` controls this layout. `store_dir` remains accepted for legacy cache content. `KSEARCH_STORE_ROOT` can override the wiki store root for tests or isolated demos.

## Recommended Migration

1. Update dependencies:

   ```bash
   uv sync
   uv pip install -e ".[all]"
   ```

   The base install keeps the CLI and wiki tools lightweight. Chroma and sentence-transformers are optional extras; install `.[all]` or the specific extras when you need local vector kbase backends.

2. Bootstrap the wiki store:

   ```bash
   ksearch wiki bootstrap
   ```

3. Ingest selected high-value local notes or cache exports:

   ```bash
   ksearch wiki ingest-file ./notes/api-change.md
   ```

4. Run lint:

   ```bash
   ksearch wiki lint
   ```

5. Rebuild derived indexes when needed:

   ```bash
   ksearch wiki reindex
   ```

6. Run offline evals:

   ```bash
   ksearch test-evals --format json
   ```

## Existing kbase Data

Existing Chroma or Qdrant kbase data can continue to be used. You do not need to reset it just because v0.3 introduces wiki mode.

Reset is only required when embedding metadata no longer matches your configured model or dimension:

```bash
ksearch kbase reset --confirm --embedding-model nomic-embed-text --embedding-dimension 768
```

When changing embedding behavior, document whether collaborators need to reset their kbase to avoid metadata mismatches.

## Collection Boundaries

v0.3 separates vector payloads by layer:

- `ksearch_raw_sources`
- `ksearch_wiki_pages`
- `ksearch_cache_pages`

Payloads are validated with layer metadata so wiki retrieval does not accidentally return cache chunks and cache/kbase retrieval does not pretend to be source-of-truth wiki content.

## Obsidian Migration

You can open the store root or `wiki/` directory as an Obsidian vault. Keep these rules:

- Treat `raw/` as immutable evidence.
- Edit `wiki/` pages when making human corrections.
- Preserve YAML frontmatter keys required by `schema/schema.json`.
- Run `ksearch wiki lint --root <store>` after manual edits.
- Run `ksearch wiki reindex --root <store>` after page renames or link changes.

## Agent And MCP Migration

Agent integrations should prefer the MCP-style facade in `ksearch.mcp.server` for wiki and eval operations. It exposes structured tools and consistent responses:

```json
{
  "ok": true,
  "result": {},
  "warnings": [],
  "errors": []
}
```

Use `wiki_lint` before `wiki_export` or release operations. Use `test_evals` for offline regression checks.

## Rollback

Rollback is straightforward because v0.3 wiki data is additive:

- Stop using `ksearch wiki ...` commands.
- Leave `raw/`, `wiki/`, `schema/`, `indexes/`, and `evals/` on disk for future reuse, or move the store root aside.
- Continue using `ksearch search` and `ksearch kbase` as before.

Do not delete raw snapshots unless you have confirmed they are backed up; compiled wiki pages can be regenerated more easily than raw evidence.

## Release Reproducibility

Recommended release verification:

```bash
uv sync
uv pip install -e ".[all]"
uv run pytest -q
uv run python -m compileall -q src tests
uvx ruff check src/ksearch/wiki src/ksearch/testing src/ksearch/mcp src/ksearch/cli/evals.py src/ksearch/cli/wiki.py tests/test_example_sandbox.py tests/test_mcp_server.py tests/test_eval_runner.py tests/test_eval_judge.py
uvx mypy --ignore-missing-imports --follow-imports=skip src/ksearch/wiki src/ksearch/testing src/ksearch/mcp src/ksearch/cli/evals.py src/ksearch/cli/wiki.py
uv run ksearch wiki lint --root examples/llm-wiki --format json
uv run ksearch test-evals --format json --output-path /tmp/ksearch-eval-report.json
uv build
```

Tagging should happen only after the above checks pass on a clean branch:

```bash
git tag v0.3.0-alpha.1
```
