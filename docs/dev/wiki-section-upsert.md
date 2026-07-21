# Wiki Section Upsert

`src/ksearch/wiki/compiler/upsert.py` provides deterministic Markdown patch helpers for compiler updates.

Supported behavior:

- Parse ATX heading boundaries in Python.
- Apply section patches as append operations.
- Preserve unaffected sections byte-for-byte.
- Append evidence to `## Evidence` with `[source: sha256:...]`.
- Append contradiction records to `## Contradictions` without resolving or deleting existing conflicts.
- Merge frontmatter `sources` instead of replacing it.

The compiler uses this path when recompiling an existing source page, so manual edits in unrelated sections survive subsequent compile runs.

Unsupported for now:

- Arbitrary replace/delete operations.
- LLM-proposed full-page rewrites.
- Automatic semantic contradiction detection.
