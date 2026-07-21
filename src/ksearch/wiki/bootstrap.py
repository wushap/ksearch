"""Bootstrap the local Markdown wiki storage layout."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from ksearch.storage.layout import StorageResolver


SCHEMA_JSON = """{
  "required_frontmatter": [
    "id",
    "type",
    "title",
    "last_compiled",
    "sources",
    "confidence_score"
  ],
  "allowed_page_types": [
    "source",
    "concept",
    "entity",
    "synthesis",
    "comparison",
    "report"
  ],
  "required_sections": {
    "concept": [
      "Summary",
      "Key Claims",
      "Evidence",
      "Related Concepts",
      "Contradictions",
      "Open Questions",
      "Source Notes"
    ],
    "entity": [
      "Summary",
      "Timeline",
      "Relationships",
      "Evidence",
      "Contradictions",
      "Open Questions",
      "Source Notes"
    ],
    "report": [
      "Executive Summary",
      "Entity Graph Used",
      "Findings",
      "Contradictions",
      "Open Questions",
      "Sources"
    ]
  },
  "wikilink_style": "double_bracket",
  "claim_source_style": "[source: sha256:<hash>]",
  "contradiction_policy": "flag_do_not_overwrite"
}
"""


AGENT_RULES = """# ksearch Wiki Agent Rules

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
"""


CLAUDE_RULES = AGENT_RULES.replace("ksearch Wiki Agent Rules", "ksearch Wiki Claude Rules")


TEMPLATES = {
    "concept.md": """---
id: concept-example
type: concept
title: Example Concept
aliases: []
tags: []
status: draft
last_compiled: 1970-01-01T00:00:00Z
sources: []
confidence_score: 0.0
contradictions: []
---
# Example Concept

## Summary

## Key Claims

## Evidence

## Related Concepts

## Contradictions

## Open Questions

## Source Notes
""",
    "entity.md": """---
id: entity-example
type: entity
title: Example Entity
aliases: []
tags: []
status: draft
last_compiled: 1970-01-01T00:00:00Z
sources: []
confidence_score: 0.0
contradictions: []
---
# Example Entity

## Summary

## Timeline

## Relationships

## Evidence

## Contradictions

## Open Questions

## Source Notes
""",
    "source.md": """---
id: source-example
type: source
title: Example Source
aliases: []
tags: []
status: draft
last_compiled: 1970-01-01T00:00:00Z
sources: []
confidence_score: 0.0
contradictions: []
---
# Example Source

## Summary

## Key Claims

## Evidence

## Related Concepts

## Contradictions

## Open Questions

## Source Notes
""",
    "report.md": """---
id: report-example
type: report
title: Example Report
aliases: []
tags: []
status: draft
last_compiled: 1970-01-01T00:00:00Z
sources: []
confidence_score: 0.0
contradictions: []
---
# Example Report

## Executive Summary

## Entity Graph Used

## Findings

## Contradictions

## Open Questions

## Sources
""",
}


BOOTSTRAP_FILES = {
    "wiki/index.md": "# Wiki Index\n\n## Concepts\n\n\n## Entities\n\n\n## Sources\n\n\n## Syntheses\n\n\n## Reports\n",
    "wiki/log.md": "# Wiki Log\n",
    "schema/schema.json": SCHEMA_JSON,
    "schema/AGENTS.md": AGENT_RULES,
    "schema/CLAUDE.md": CLAUDE_RULES,
    **{f"schema/page_templates/{name}": content for name, content in TEMPLATES.items()},
}


@dataclass
class BootstrapResult:
    root: Path
    dry_run: bool
    force: bool
    created: list[str] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)
    overwritten: list[str] = field(default_factory=list)
    would_create: list[str] = field(default_factory=list)
    directories_created: list[str] = field(default_factory=list)
    directories_existing: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "root": str(self.root),
            "dry_run": self.dry_run,
            "force": self.force,
            "created": self.created,
            "skipped": self.skipped,
            "overwritten": self.overwritten,
            "would_create": self.would_create,
            "directories_created": self.directories_created,
            "directories_existing": self.directories_existing,
        }


class WikiBootstrapper:
    """Create the initial raw/wiki/schema storage scaffold."""

    def __init__(self, resolver: StorageResolver):
        self.resolver = resolver

    def bootstrap(self, dry_run: bool = False, force: bool = False) -> BootstrapResult:
        root = self.resolver.store_root()
        result = BootstrapResult(root=root, dry_run=dry_run, force=force)

        for directory in self.resolver.layout_dirs():
            relative = directory.relative_to(root).as_posix()
            if directory.exists():
                result.directories_existing.append(relative)
            elif dry_run:
                result.would_create.append(relative + "/")
            else:
                directory.mkdir(parents=True, exist_ok=True)
                result.directories_created.append(relative)

        for relative_path, content in BOOTSTRAP_FILES.items():
            path = root / relative_path
            if path.exists() and not force:
                result.skipped.append(relative_path)
                continue

            if dry_run:
                action_path = relative_path if force or not path.exists() else relative_path
                result.would_create.append(action_path)
                continue

            path.parent.mkdir(parents=True, exist_ok=True)
            if path.exists():
                result.overwritten.append(relative_path)
            else:
                result.created.append(relative_path)
            path.write_text(content, encoding="utf-8")

        return result
