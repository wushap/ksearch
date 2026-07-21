# Wiki Trace

Date: 2026-05-27

`ksearch wiki trace` resolves claim-level provenance from a compiled wiki page back to immutable raw evidence.

## Command

```bash
ksearch wiki trace "Compounding LLM Wiki" --line 42
ksearch wiki trace concept-compounding-wiki --line 42 --json
```

The page argument may be a page title, page id, alias, or Markdown path under the store root.

## Resolution Flow

```text
page + line
  -> read the exact page line
  -> extract [source: sha256:...] marker
  -> resolve source hash in Source Registry
  -> read raw source path
  -> print a small raw snippet
```

If the line has no source marker or the source hash is not registered, the command exits `1`. Missing registered sources are also reported by `ksearch wiki lint` when a source registry exists.

## Constraints

Trace never writes files and never mutates raw evidence. Snippet matching is deterministic and local: it first tries to find claim text in the raw source, then falls back to the beginning of the raw file.
