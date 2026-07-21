# Wiki Linker

`src/ksearch/wiki/compiler/linker.py` provides deterministic Obsidian wikilink weaving for compiled Markdown.

Behavior:

- Loads canonical titles and aliases from existing wiki pages.
- Excludes the page currently being compiled to avoid self-links.
- Links the first occurrence of each canonical target per H2 section.
- Skips headings, fenced code blocks, inline code, and existing `[[wiki-links]]`.
- Uses aliases as display text while linking to the canonical page title, for example `[[Qdrant|Qdrant vector database]]`.
- Sorts longer terms first so aliases such as `Qdrant vector database` win over shorter title matches.

This keeps link density controlled and lets `ksearch wiki lint` catch broken generated links.
