"""Configuration management for ksearch package."""

import copy
import json
import os


DEFAULT_CONFIG = {
    "searxng_url": "http://localhost:48888",
    "store_root": "~/.ksearch/store",
    "store_dir": "~/.ksearch/store",
    "index_db": "~/.ksearch/index.db",
    "max_results": 10,
    "timeout": 30,
    "format": "markdown",
    "time_range": "",
    "no_cache": False,
    "only_cache": False,
    "only_kbase": False,
    "verbose": False,
    # Knowledge base settings
    "kbase_mode": "chroma",  # "chroma", "qdrant", or "none"
    "kbase_dir": "~/.ksearch/kbase",
    "kbase_top_k": 5,
    "qdrant_url": "http://localhost:6333",
    # Embedding settings
    "embedding_mode": "ollama",
    "embedding_model": "nomic-embed-text",
    "embedding_dimension": 768,
    "ollama_url": "http://localhost:11434",
    "allow_embedding_fallback": False,
    # Iterative search settings
    "iterative_enabled": True,
    "max_iterations": 5,
    "max_time_seconds": 180,
    "fact_threshold": 0.7,
    "exploration_threshold": 0.4,
    "scoring_weights": {"vector": 0.4, "count": 0.3, "coverage": 0.3},
    # Hybrid search settings
    "hybrid_search": True,
    "rerank_enabled": True,
    "rerank_model": "gemma4:e2b",
    "bm25_top_k": 20,
    "vector_top_k": 20,
    "rrf_k": 60,
    "max_graph_hops": 2,
    "allow_web_expansion": True,
    "compile_web_results": True,
    "wiki_retrieval_weights": {
        "bm25": 0.35,
        "vector": 0.35,
        "link_graph": 0.2,
        "freshness": 0.1,
    },
    # Content optimization settings
    "optimization_enabled": True,
    "optimization_model": "gemma4:e2b",
    "optimization_api_format": "ollama",
    "optimization_url": None,
    "optimization_max_iterations": 3,
    "optimization_confidence_threshold": 0.8,
    "optimization_max_time_seconds": 120,
    "optimization_temperature": 0.3,
    # Offline eval regression settings
    "eval_thresholds": {
        "recall_at_5_min": 0.8,
        "faithfulness_min": 0.85,
        "faithfulness_max_drop": 0.03,
        "context_relevance_min": 0.8,
    },
    # Knowledge ingestion cleaning settings
    "kbase_clean_enabled": False,
    "kbase_clean_model": None,
    "kbase_clean_url": None,
    "kbase_clean_api_format": None,
}

LEGACY_KEY_ALIASES = {
    "kb_mode": "kbase_mode",
    "kb_dir": "kbase_dir",
    "kb_top_k": "kbase_top_k",
    "only_kb": "only_kbase",
}


def expand_path(path: str) -> str:
    """Expand ~ and environment variables in path."""
    return os.path.expanduser(os.path.expandvars(path))


def init_default_config(config_path: str) -> None:
    """Create default config file if it doesn't exist."""
    config_path = expand_path(config_path)
    os.makedirs(os.path.dirname(config_path), exist_ok=True)
    with open(config_path, "w") as f:
        json.dump(DEFAULT_CONFIG, f, indent=2)


def load_config(config_path: str = "~/.ksearch/config.json") -> dict:
    """Load config from file, return defaults if file doesn't exist."""
    config_path = expand_path(config_path)

    if not os.path.exists(config_path):
        return copy.deepcopy(DEFAULT_CONFIG)

    try:
        with open(config_path, encoding="utf-8") as f:
            file_config = json.load(f)
        for legacy_key, current_key in LEGACY_KEY_ALIASES.items():
            if legacy_key in file_config and current_key not in file_config:
                file_config[current_key] = file_config[legacy_key]
        validate_config(file_config, config_path)
        return file_config
    except json.JSONDecodeError as exc:
        raise ValueError(
            f"Invalid JSON in config file {config_path}: {exc.msg} "
            f"(line {exc.lineno}, column {exc.colno})"
        ) from exc


# Required fields and their expected types for config validation
_CONFIG_SCHEMA: dict[str, type | tuple[type, ...]] = {
    "searxng_url": str,
    "store_root": str,
    "store_dir": str,
    "index_db": str,
    "max_results": int,
    "timeout": int,
    "format": str,
    "time_range": str,
    "no_cache": bool,
    "only_cache": bool,
    "only_kbase": bool,
    "verbose": bool,
    "kbase_mode": str,
    "kbase_dir": str,
    "kbase_top_k": int,
    "qdrant_url": str,
    "embedding_mode": str,
    "embedding_model": str,
    "embedding_dimension": int,
    "ollama_url": str,
    "allow_embedding_fallback": bool,
    "iterative_enabled": bool,
    "max_iterations": int,
    "max_time_seconds": int,
    "fact_threshold": (int, float),
    "exploration_threshold": (int, float),
    "scoring_weights": dict,
    "hybrid_search": bool,
    "rerank_enabled": bool,
    "rerank_model": str,
    "bm25_top_k": int,
    "vector_top_k": int,
    "rrf_k": int,
    "max_graph_hops": int,
    "allow_web_expansion": bool,
    "compile_web_results": bool,
    "wiki_retrieval_weights": dict,
    "optimization_enabled": bool,
    "optimization_model": str,
    "optimization_api_format": str,
    "optimization_url": (str, type(None)),
    "optimization_max_iterations": int,
    "optimization_confidence_threshold": (int, float),
    "optimization_max_time_seconds": int,
    "optimization_temperature": (int, float),
    "eval_thresholds": dict,
    "kbase_clean_enabled": bool,
    "kbase_clean_model": (str, type(None)),
    "kbase_clean_url": (str, type(None)),
    "kbase_clean_api_format": (str, type(None)),
}

# Fields that must be valid HTTP(S) URLs when present and non-null
_URL_FIELDS = {
    "searxng_url",
    "ollama_url",
    "qdrant_url",
    "optimization_url",
    "kbase_clean_url",
}

# Fields that reference directory paths (parent must exist or be creatable)
_DIR_FIELDS = {
    "store_root",
    "store_dir",
    "kbase_dir",
}

# Fields that reference file paths (parent directory must exist)
_FILE_FIELDS = {
    "index_db",
}

# Allowed values for enum-like fields
_ALLOWED_VALUES = {
    "format": {"table", "json", "yaml", "markdown", "path"},
    "kbase_mode": {"chroma", "qdrant", "none"},
    "embedding_mode": {"ollama", "sentence-transformers"},
    "optimization_api_format": {"ollama", "openai"},
}


def validate_config(config: dict, source: str = "config") -> None:
    """Validate config dict against schema. Raises ValueError with clear message.

    Checks types, URL formats, port ranges, path validity, and enum values.
    Only validates fields present in the config. Missing fields are not
    an error because partial configs get merged with defaults later.
    """
    errors = []

    for key, expected_type in _CONFIG_SCHEMA.items():
        if key not in config:
            continue
        value = config[key]
        if value is not None and not isinstance(value, expected_type):
            errors.append(
                f"  - config['{key}'] has wrong type: expected {_type_name(expected_type)}, "
                f"got {type(value).__name__} (value: {value!r})\n"
                f"    Fix: set '{key}' to a {_type_name(expected_type)} value"
            )

    # URL format validation
    for key in _URL_FIELDS:
        if key not in config or config[key] is None:
            continue
        value = config[key]
        if not isinstance(value, str):
            continue  # already caught by type check
        parsed = _validate_url(value)
        if parsed is None:
            errors.append(
                f"  - config['{key}'] is not a valid URL: {value!r}\n"
                f"    Fix: use a full URL with scheme, e.g. 'http://localhost:8080'"
            )
        else:
            # Port range validation — extract port from netloc directly
            # because parsed.port raises ValueError for out-of-range ports.
            port = _extract_port(parsed.netloc)
            if port is not None and not (1 <= port <= 65535):
                errors.append(
                    f"  - config['{key}'] has invalid port {port}: {value!r}\n"
                    f"    Fix: port must be between 1 and 65535"
                )

    # Path existence validation (directory fields)
    for key in _DIR_FIELDS:
        if key not in config or config[key] is None:
            continue
        value = config[key]
        if not isinstance(value, str):
            continue
        expanded = expand_path(value)
        parent = os.path.dirname(expanded)
        if parent and not os.path.isdir(parent):
            errors.append(
                f"  - config['{key}'] parent directory does not exist: {expanded!r}\n"
                f"    Fix: create the directory with 'mkdir -p {expanded}'"
            )

    # Path existence validation (file fields)
    for key in _FILE_FIELDS:
        if key not in config or config[key] is None:
            continue
        value = config[key]
        if not isinstance(value, str):
            continue
        expanded = expand_path(value)
        parent = os.path.dirname(expanded)
        if parent and not os.path.isdir(parent):
            errors.append(
                f"  - config['{key}'] parent directory does not exist: {expanded!r}\n"
                f"    Fix: create the directory with 'mkdir -p {parent}'"
            )

    # Enum-like value validation
    for key, allowed in _ALLOWED_VALUES.items():
        if key not in config or config[key] is None:
            continue
        value = config[key]
        if value not in allowed:
            errors.append(
                f"  - config['{key}'] has invalid value: {value!r}\n"
                f"    Fix: must be one of {sorted(allowed)}"
            )

    if errors:
        raise ValueError(
            f"Invalid configuration in {source}:\n" + "\n".join(errors)
        )


def _type_name(tp: type | tuple[type, ...]) -> str:
    """Human-readable type name for error messages."""
    if isinstance(tp, tuple):
        names = [t.__name__ for t in tp if t is not type(None)]
        none_flag = type(None) in tp
        parts = "/".join(names)
        if none_flag:
            parts += "/None"
        return parts
    return tp.__name__


def _validate_url(url: str):
    """Parse and validate URL. Returns parsed result or None if invalid."""
    from urllib.parse import urlparse

    try:
        parsed = urlparse(url)
        _ = parsed.hostname
    except (ValueError, Exception):
        return None
    if not parsed.scheme or not parsed.netloc:
        return None
    if parsed.scheme not in ("http", "https"):
        return None
    return parsed


def _extract_port(netloc: str):
    """Extract port number from netloc string, or None if no port present.

    Uses direct string parsing instead of parsed.port to avoid
    urllib's ValueError on out-of-range ports.
    """
    # netloc is like "host", "host:port", "user:***@host:port"
    host_part = netloc.rsplit("@", 1)[-1]  # strip userinfo
    if ":" not in host_part:
        return None
    port_str = host_part.rsplit(":", 1)[-1]
    try:
        return int(port_str)
    except ValueError:
        return None


def merge_config(cli_args: dict, file_config: dict, defaults: dict) -> dict:
    """Merge configs with priority: CLI > file > defaults."""
    result = copy.deepcopy(defaults)

    for key, value in file_config.items():
        if key in result and value is not None:
            result[key] = value

    for key, value in cli_args.items():
        if key in result and value is not None:
            result[key] = value

    # Expand paths after merging
    for path_key in ["store_root", "store_dir", "index_db", "kbase_dir"]:
        if path_key in result:
            result[path_key] = expand_path(result[path_key])

    return result
