# Wiki Compiler

`WikiCompiler.compile_source(source_id, dry_run=False)` compiles a registered raw source into Markdown wiki pages.

Current alpha behavior is deterministic and model-free:

- Verifies the raw file still matches the Source Registry content hash.
- Creates or updates one source page under `wiki/sources/`.
- Adds provenance markers in the form `[source: sha256:<hash>]`.
- Rebuilds `wiki/index.md`.
- Appends a `compile` entry to `wiki/log.md`.
- Marks the registry row `compiled` with the compiled page id.

`dry_run=True` returns the planned created/updated page titles without writing pages, rebuilding the index, appending the log, or changing registry status.

Failures during non-dry-run compile mark the registry row `failed`. Raw evidence is never written by the compiler.

The prompt matrix in `src/ksearch/wiki/compiler/prompts.py` defines the JSON-only contracts for the later LLM-backed extraction and section-upsert passes. Malformed or contract-invalid LLM output raises `CompilerJSONParseError`.
