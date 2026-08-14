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
    "max_results": int,
    "timeout": int,
    "format": str,
    "kbase_mode": str,
    "embedding_mode": str,
    "embedding_model": str,
    "embedding_dimension": int,
    "ollama_url": str,
}


def validate_config(config: dict, source: str = "config") -> None:
    """Validate config dict against schema. Raises ValueError with clear message.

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
                f"  - field '{key}' has wrong type: expected {expected_type.__name__}, "
                f"got {type(value).__name__} (value: {value!r})"
            )

    if errors:
        raise ValueError(
            f"Invalid configuration in {source}:\n" + "\n".join(errors)
        )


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
