"""Compatibility shim for configuration helpers."""

import warnings

from ksearch.configuration import (
    DEFAULT_CONFIG,
    LEGACY_KEY_ALIASES,
    expand_path,
    init_default_config,
    load_config,
    merge_config,
)

warnings.warn(
    "ksearch.config is deprecated. Use ksearch.configuration instead.",
    DeprecationWarning,
    stacklevel=2,
)

__all__ = [
    "DEFAULT_CONFIG",
    "LEGACY_KEY_ALIASES",
    "expand_path",
    "init_default_config",
    "load_config",
    "merge_config",
]
