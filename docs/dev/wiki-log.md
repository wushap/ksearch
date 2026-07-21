# Wiki Log

Date: 2026-05-27

`wiki/log.md` is the append-only audit trail for mutating wiki commands and compiler operations.

## Format

```md
# Wiki Log

## 2026-05-26T12:00:00Z | compile | sha256:abc123

- source: raw/sources/2026-05-26-example.md
- pages_created:
  - [[Compounding LLM Wiki]]
- pages_updated:
  - [[Agent Memory]]
- contradictions:
  - [[Example API]]
```

## Commands

```bash
ksearch wiki log tail --n 20
ksearch wiki log grep "contradiction"
ksearch wiki log tail --json
```

## Append-Only Rule

`WikiLogger.append()` opens `wiki/log.md` in append mode and never rewrites existing entries. Current mutating wiki commands that append log entries include:

- `ksearch wiki bootstrap`
- `ksearch wiki index rebuild`
- `ksearch wiki sources export-jsonl`

Future ingest and compile commands should use the same logger rather than writing to `wiki/log.md` directly.
