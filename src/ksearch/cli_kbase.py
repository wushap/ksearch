"""Compatibility layer for kbase CLI registration."""

from ksearch.cli import kbase as _kbase


def __getattr__(name: str):
    """Lazily resolve KnowledgeBase from ksearch.knowledge.base."""
    if name == "KnowledgeBase":
        from ksearch.knowledge.base import KnowledgeBase
        return KnowledgeBase
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


class _CompatProxy:
    """Call through to the mutable legacy module symbol at runtime."""

    def __call__(self, *args, **kwargs):
        return KnowledgeBase(*args, **kwargs)


def register_kbase_commands(kbase_app):
    _kbase.KnowledgeBase = _CompatProxy()
    return _kbase.register_kbase_commands(kbase_app)

__all__ = ["KnowledgeBase", "register_kbase_commands"]
