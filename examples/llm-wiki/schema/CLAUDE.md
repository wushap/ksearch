# ksearch Wiki Claude Rules

- Raw files under `raw/` are immutable evidence. Do not edit, rewrite, or delete them from compiler code.
- Wiki pages are compiled Markdown artifacts and are the source of truth for knowledge assets.
- Never silently overwrite contradicted knowledge. Record conflicts in frontmatter `contradictions` and in `## Contradictions`.
- Use `[[wiki-links]]` for relationships between pages.
- Every important claim requires a provenance marker in the exact form `[source: sha256:...]`.
- Every mutating command must append an entry to `wiki/log.md`.
- Every compile must update `wiki/index.md`.
- Prefer upserting existing pages over creating duplicates.
- Put uncertainty into `## Open Questions`.
- Do not fabricate sources, source hashes, raw paths, claims, or citations.
