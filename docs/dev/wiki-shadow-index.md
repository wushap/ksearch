# Wiki Shadow Index

`ksearch wiki reindex` writes a derived shadow-index manifest at `indexes/wiki_shadow.json`.

The manifest mirrors the payload contract required for future vector backends:

```json
{
  "layer": "wiki",
  "wiki_page_id": "concept-agent-memory",
  "path": "wiki/concepts/agent-memory.md",
  "content_hash": "sha256:...",
  "last_indexed": "2026-05-26T12:00:00Z"
}
```

`ksearch wiki index-status` compares the manifest against current wiki pages and reports:

- wiki page missing from the derived index
- vector/shadow payload for a deleted wiki page
- content hash mismatch after manual edits
- payload path mismatch
- wrong collection layer

`ksearch wiki lint` reports the same shadow-index drift as warnings when the manifest exists. Running `ksearch wiki reindex` refreshes the derived state from Markdown source-of-truth pages.
