# Wiki File Ingest

`ksearch wiki ingest-file PATH` converts a supported local file into an immutable Markdown snapshot under `raw/sources/` and records it in the Source Registry.

Supported inputs:

- `.md`
- `.txt`
- `.pdf`
- `.docx`
- `.html`

Markdown and text inputs are read directly. Other supported formats are converted through `markitdown`, then cleaned with the existing web content cleaner. The original input file is never modified.

Raw snapshot paths are deterministic:

```text
raw/sources/<title-slug>-<content-hash-prefix>.md
```

The Source Registry uses the full snapshot content hash as both `source_id` and `content_hash`, so duplicate content reuses the existing registry row and raw snapshot.

Current compile behavior:

- The CLI default compiles synchronously after registration.
- Successful compile marks the registry row `compiled` and writes a source page under `wiki/sources/`.
- `--no-compile` registers the raw source only and leaves registry status as `pending`.
- `--dry-run` does not compile or write anything.

Dry runs convert/read the file and report the planned source metadata, but do not create the store root, raw snapshot, registry database, or wiki log.
