"""Compatibility layer for search CLI registration."""

from ksearch.cli import search as _search


def __getattr__(name: str):
    if name == "SearchEngine":
        from ksearch.searching.service import SearchEngine
        return SearchEngine
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


class _CompatProxy:
    """Call through to the mutable legacy module symbol at runtime."""

    def __call__(self, *args, **kwargs):
        from ksearch.searching.service import SearchEngine
        return SearchEngine(*args, **kwargs)


def register_search_command(app):
    _search.SearchEngine = _CompatProxy()
    return _search.register_search_command(app)

__all__ = ["SearchEngine", "register_search_command"]
