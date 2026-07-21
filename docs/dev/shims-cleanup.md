# Top-Level Shim Cleanup Plan

Date: 2026-05-27

The v0.3 alpha keeps old import paths working while moving internal code to domain packages. This gives existing users a compatibility window without letting new code depend on compatibility modules.

## Canonical Imports

Use these imports in new internal code:

```python
from ksearch.cache_layer import CacheManager
from ksearch.configuration import DEFAULT_CONFIG, load_config, merge_config
from ksearch.knowledge.base import KnowledgeBase, KnowledgeBaseEntry, KnowledgeBaseSearchResult
from ksearch.searching import SearchEngine
```

Avoid these imports in internal code:

```python
from ksearch.cache import CacheManager
from ksearch.config import DEFAULT_CONFIG
from ksearch.kbase import KnowledgeBase
from ksearch.search import SearchEngine
```

## Compatibility Window

`v0.3.0-alpha`:

- `ksearch.search`, `ksearch.cache`, `ksearch.kbase`, and `ksearch.config` remain importable.
- Each top-level shim emits `DeprecationWarning`.
- Internal imports must use domain packages.
- Static tests guard against reintroducing internal shim imports.

`v0.3.x`:

- Deprecation warnings remain.
- User-facing docs and migration notes should continue listing replacement imports.
- No new symbols should be added to top-level shims unless needed for compatibility.

`v0.4.0`:

- Remove deprecated top-level shims after release notes call out the breaking change.
- Remove compatibility tests that assert old imports still work.
- Keep domain-package tests as the source of truth.

## Current Shim Mapping

```text
ksearch.cache  -> ksearch.cache_layer
ksearch.config -> ksearch.configuration
ksearch.kbase  -> ksearch.knowledge.base
ksearch.search -> ksearch.searching
```

## Migration Risks

- Some tests and downstream users intentionally import old modules. They should be updated gradually, but alpha must not break them.
- CLI compatibility modules such as `ksearch.cli_search` and `ksearch.cli_kbase` still exist for monkeypatch and import stability.
- `ksearch.config` is widely used in external snippets, so its warning should stay as `DeprecationWarning`, not a runtime error, through the v0.3 line.
