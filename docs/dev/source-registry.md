# Source Registry Contract

Date: 2026-05-27

The Source Registry tracks immutable raw evidence for the compounding wiki system. It is SQLite-backed for local queryability and can be exported as JSONL for portability.

## Storage

Default paths under `store_root`:

```text
raw/source_registry.sqlite3
raw/source_registry.jsonl
raw/sources/
raw/snapshots/
```

The registry stores raw paths relative to `store_root`, for example:

```text
raw/sources/example.md
raw/snapshots/example-url.md
```

## Identity

`source_id` is the content hash:

```text
sha256:<hex digest>
```

Re-ingesting identical content returns the same `source_id` and does not create another registry row. If the same `origin_url` appears with different content, `detect_changed_source()` reports the previous source so a caller can mark stale or compile a contradiction-aware update.

## Raw Immutability

Raw immutability is enforced in code:

- `register_source()` writes raw content only when the target raw path does not exist.
- Existing raw content with a different hash raises `ImmutableRawSourceError`.
- `assert_raw_unchanged()` detects manual mutation or missing raw files.

File permission hardening can be added later as an advisory layer, but it is not the primary enforcement mechanism.

## CLI

Current inspection commands:

```bash
ksearch wiki sources list --json
ksearch wiki sources export-jsonl --out ./source_registry.jsonl
```

Ingest commands will use the same registry API and must preserve `origin_url` as a plain URL string, not a Markdown link.
