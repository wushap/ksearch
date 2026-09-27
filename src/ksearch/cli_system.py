"""Compatibility layer for system/admin CLI registration."""

from ksearch.cli import system as _system

_LAZY_IMPORTS = {
    "CacheManager": "ksearch.cache_layer",
    "EmbeddingGenerator": "ksearch.embeddings",
    "KnowledgeBase": "ksearch.knowledge.base",
}


def __getattr__(name: str):
    if name in _LAZY_IMPORTS:
        import importlib
        mod = importlib.import_module(_LAZY_IMPORTS[name])
        return getattr(mod, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


class _CompatProxy:
    """Call through to the mutable legacy module symbol at runtime."""

    def __init__(self, symbol_name: str):
        self.symbol_name = symbol_name

    def __call__(self, *args, **kwargs):
        cls = globals().get(self.symbol_name)
        if cls is None and self.symbol_name in _LAZY_IMPORTS:
            import importlib
            mod = importlib.import_module(_LAZY_IMPORTS[self.symbol_name])
            cls = getattr(mod, self.symbol_name)
        return cls(*args, **kwargs)


def register_stats_command(app):
    _system.CacheManager = _CompatProxy("CacheManager")
    _system.KnowledgeBase = _CompatProxy("KnowledgeBase")
    return _system.register_stats_command(app)


def register_config_command(app):
    return _system.register_config_command(app)


def register_health_command(app):
    _system.EmbeddingGenerator = _CompatProxy("EmbeddingGenerator")
    return _system.register_health_command(app)


def register_doctor_command(app):
    return _system.register_doctor_command(app)


__all__ = [
    "CacheManager",
    "EmbeddingGenerator",
    "KnowledgeBase",
    "register_config_command",
    "register_doctor_command",
    "register_health_command",
    "register_stats_command",
]
