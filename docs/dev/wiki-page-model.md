# Wiki Page Model

Date: 2026-05-27

`ksearch.wiki.page.WikiPage` is the shared parser for compiled Markdown wiki pages. It is intended for compiler, lint, index, and trace code so those features evaluate the same frontmatter and section contract.

## Frontmatter

Pages must start with YAML frontmatter delimited by `---`. The Pydantic model requires:

```text
id
type
title
last_compiled
sources
confidence_score
```

`last_compiled` and contradiction `date` values are stored as strings. YAML date/datetime scalars are accepted and normalized during parsing.

## Validation

`WikiPage.validate(schema)` reads:

- `required_frontmatter`
- `allowed_page_types`
- `required_sections`

from the schema emitted by `ksearch wiki bootstrap`.

## Extraction

`extract_wikilinks()` returns `[[wiki-links]]` outside fenced code blocks and inline code.

`extract_claim_sources()` returns provenance markers in the canonical form:

```text
[source: sha256:abc123]
```

Malformed frontmatter raises `WikiFrontmatterError`; schema failures raise `WikiPageValidationError`.
