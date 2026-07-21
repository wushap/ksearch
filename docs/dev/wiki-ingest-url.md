# Wiki URL Ingest

`ksearch wiki ingest-url URL` fetches a web page through the existing `ContentConverter`, stores the clean Markdown snapshot under `raw/snapshots/`, and records the source in the Source Registry.

Rules:

- Only `http` and `https` URLs are accepted.
- `origin_url` is stored as the plain URL string.
- Snapshot content hash is the `source_id`.
- Duplicate snapshot content reuses the existing registry row.
- If the same URL later produces different content, the new row records `previous_source_id` in metadata.
- `--dry-run` fetches and plans metadata, but does not create the store root, raw snapshot, registry database, or wiki log.

Current compile behavior matches file ingest:

- The CLI default compiles synchronously after registration.
- Successful compile marks the registry row `compiled` and writes a source page under `wiki/sources/`.
- `--no-compile` registers the raw snapshot only and leaves registry status as `pending`.
- `--dry-run` does not compile or write anything.
