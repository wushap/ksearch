# Wiki Lint

Date: 2026-05-27

`ksearch wiki lint` is the primary deterministic gate for Markdown wiki assets. `ksearch kbase lint` is an alias during the transition because the checks apply to wiki files, not only vector kbase data.

## Commands

```bash
ksearch wiki lint
ksearch wiki lint --format json
ksearch wiki lint --strict
ksearch kbase lint
```

Exit policy:

```text
errors > 0      -> exit 1
warnings only   -> exit 0
--strict        -> warnings exit 1
```

## Current Checks

- Missing or invalid frontmatter
- Schema validation from `schema/schema.json`
- Missing required sections
- Broken `[[wiki-links]]`
- Orphan pages
- Missing provenance markers in `## Key Claims`
- Unresolved frontmatter contradictions
- Missing source registry entries when a registry exists
- Basic `wiki/index.md` drift
- Missing `wiki/log.md` when pages exist

Vector shadow-index checks are intentionally left for the reindex/index-status slice.
