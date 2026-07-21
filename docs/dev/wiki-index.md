# Wiki Index

Date: 2026-05-27

`wiki/index.md` is a derived table of contents for compiled wiki pages. It can be regenerated at any time from page frontmatter and summaries.

## Commands

```bash
ksearch wiki index rebuild
ksearch wiki index check
ksearch wiki index check --json
```

`check` exits `1` when the current index differs from the generated index, when pages are missing from the index, or when the index links to deleted pages.

## Generation Rules

Pages are grouped by type:

```text
Concepts
Entities
Sources
Syntheses
Reports
```

Each entry uses Obsidian-compatible links:

```md
- [[Agent Memory]] — Long-term memory design for AI agents. `confidence: 0.80`
```

The summary is the first non-empty text line in `## Summary`.

## Relationship To Lint

`ksearch wiki lint` uses the same `WikiIndexer.check()` result for index drift. The index is derived acceleration/navigation, not a source of truth.
