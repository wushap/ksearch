"""Tests for config validation — URL format, port range, path existence, enum values."""

import json
import os
import tempfile
from pathlib import Path

import pytest

from ksearch.configuration import (
    DEFAULT_CONFIG,
    _validate_url,
    expand_path,
    load_config,
    merge_config,
    validate_config,
)


# ---------------------------------------------------------------------------
# Type validation
# ---------------------------------------------------------------------------


class TestTypeValidation:
    """Tests for basic type checking of config fields."""

    def test_valid_config_passes(self):
        """Default config should pass validation without errors."""
        validate_config(DEFAULT_CONFIG, "test")

    def test_wrong_type_searxng_url(self):
        with pytest.raises(ValueError, match="searxng_url.*expected str.*got int"):
            validate_config({"searxng_url": 123}, "test")

    def test_wrong_type_max_results(self):
        with pytest.raises(ValueError, match="max_results.*expected int.*got str"):
            validate_config({"max_results": "ten"}, "test")

    def test_wrong_type_timeout(self):
        with pytest.raises(ValueError, match="timeout.*expected int.*got float"):
            validate_config({"timeout": 3.5}, "test")

    def test_wrong_type_no_cache(self):
        with pytest.raises(ValueError, match="no_cache.*expected bool.*got str"):
            validate_config({"no_cache": "yes"}, "test")

    def test_wrong_type_scoring_weights(self):
        with pytest.raises(ValueError, match="scoring_weights.*expected dict.*got list"):
            validate_config({"scoring_weights": [1, 2, 3]}, "test")

    def test_wrong_type_fact_threshold(self):
        """fact_threshold accepts int or float."""
        with pytest.raises(ValueError, match="fact_threshold"):
            validate_config({"fact_threshold": "high"}, "test")

    def test_fact_threshold_int_accepted(self):
        """fact_threshold accepts integer values (0 or 1)."""
        validate_config({"fact_threshold": 1}, "test")

    def test_fact_threshold_float_accepted(self):
        validate_config({"fact_threshold": 0.5}, "test")

    def test_wrong_type_optimization_url(self):
        """optimization_url accepts str or None."""
        with pytest.raises(ValueError, match="optimization_url"):
            validate_config({"optimization_url": 123}, "test")

    def test_optimization_url_none_accepted(self):
        validate_config({"optimization_url": None}, "test")

    def test_missing_fields_not_error(self):
        """Partial configs should not raise — they get merged with defaults."""
        validate_config({"searxng_url": "http://localhost:8080"}, "test")

    def test_empty_config_passes(self):
        """Empty config is valid (all defaults)."""
        validate_config({}, "test")

    def test_multiple_errors_collected(self):
        """Should collect all errors, not fail on first."""
        with pytest.raises(ValueError) as exc_info:
            validate_config(
                {"searxng_url": 123, "max_results": "ten", "timeout": "slow"},
                "test",
            )
        msg = str(exc_info.value)
        assert "searxng_url" in msg
        assert "max_results" in msg
        assert "timeout" in msg

    def test_all_schema_keys_present_in_defaults(self):
        """Every key in _CONFIG_SCHEMA should appear in DEFAULT_CONFIG."""
        from ksearch.configuration import _CONFIG_SCHEMA

        for key in _CONFIG_SCHEMA:
            assert key in DEFAULT_CONFIG, f"Schema key '{key}' missing from DEFAULT_CONFIG"

    def test_source_path_in_error(self):
        """Error message should include the config source path."""
        with pytest.raises(ValueError, match="my-config.json"):
            validate_config({"searxng_url": 123}, "my-config.json")

    def test_fix_suggestion_in_error(self):
        """Error message should include a fix suggestion."""
        with pytest.raises(ValueError, match="Fix:"):
            validate_config({"searxng_url": 123}, "test")


# ---------------------------------------------------------------------------
# URL validation
# ---------------------------------------------------------------------------


class TestUrlValidation:
    """Tests for URL format validation."""

    def test_valid_http_url(self):
        validate_config({"searxng_url": "http://localhost:8080"}, "test")

    def test_valid_https_url(self):
        validate_config({"searxng_url": "https://search.example.com"}, "test")

    def test_valid_url_with_path(self):
        validate_config({"searxng_url": "http://localhost:8080/search"}, "test")

    def test_invalid_url_no_scheme(self):
        with pytest.raises(ValueError, match="not a valid URL"):
            validate_config({"searxng_url": "localhost:8080"}, "test")

    def test_invalid_url_just_hostname(self):
        with pytest.raises(ValueError, match="not a valid URL"):
            validate_config({"searxng_url": "example.com"}, "test")

    def test_invalid_url_ftp_scheme(self):
        with pytest.raises(ValueError, match="not a valid URL"):
            validate_config({"searxng_url": "ftp://files.example.com"}, "test")

    def test_invalid_url_empty(self):
        with pytest.raises(ValueError, match="not a valid URL"):
            validate_config({"searxng_url": ""}, "test")

    def test_ollama_url_validated(self):
        with pytest.raises(ValueError, match="ollama_url.*not a valid URL"):
            validate_config({"ollama_url": "not-a-url"}, "test")

    def test_qdrant_url_validated(self):
        with pytest.raises(ValueError, match="qdrant_url.*not a valid URL"):
            validate_config({"qdrant_url": "1234"}, "test")

    def test_optimization_url_validated_when_set(self):
        with pytest.raises(ValueError, match="optimization_url.*not a valid URL"):
            validate_config({"optimization_url": "bad-url"}, "test")

    def test_optimization_url_none_skips_validation(self):
        validate_config({"optimization_url": None}, "test")

    def test_kbase_clean_url_validated_when_set(self):
        with pytest.raises(ValueError, match="kbase_clean_url.*not a valid URL"):
            validate_config({"kbase_clean_url": "nonsense"}, "test")

    def test_kbase_clean_url_none_skips_validation(self):
        validate_config({"kbase_clean_url": None}, "test")

    def test_url_with_auth(self):
        validate_config(
            {"searxng_url": "http://user:pass@localhost:8080"}, "test"
        )


# ---------------------------------------------------------------------------
# Port range validation
# ---------------------------------------------------------------------------


class TestPortValidation:
    """Tests for port range checks in URLs."""

    def test_valid_port(self):
        validate_config({"searxng_url": "http://localhost:48888"}, "test")

    def test_port_1_accepted(self):
        validate_config({"searxng_url": "http://localhost:1"}, "test")

    def test_port_65535_accepted(self):
        validate_config({"searxng_url": "http://localhost:65535"}, "test")

    def test_port_0_rejected(self):
        with pytest.raises(ValueError, match="invalid port 0"):
            validate_config({"searxng_url": "http://localhost:0"}, "test")

    def test_port_99999_rejected(self):
        with pytest.raises(ValueError, match="invalid port 99999"):
            validate_config({"searxng_url": "http://localhost:99999"}, "test")

    def test_no_port_allowed(self):
        """URL without explicit port should pass."""
        validate_config({"searxng_url": "https://search.example.com"}, "test")


# ---------------------------------------------------------------------------
# Path existence validation
# ---------------------------------------------------------------------------


class TestPathValidation:
    """Tests for directory and file path checks."""

    def test_existing_dir_passes(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            validate_config({"store_root": tmpdir}, "test")

    def test_nonexistent_parent_dir_for_store_root(self):
        with pytest.raises(ValueError, match="store_root.*parent directory does not exist"):
            validate_config(
                {"store_root": "/nonexistent/parent/ksearch/store"}, "test"
            )

    def test_nonexistent_parent_dir_for_kbase_dir(self):
        with pytest.raises(ValueError, match="kbase_dir.*parent directory does not exist"):
            validate_config(
                {"kbase_dir": "/nonexistent/path/kbase"}, "test"
            )

    def test_nonexistent_parent_dir_for_index_db(self):
        with pytest.raises(ValueError, match="index_db.*parent directory does not exist"):
            validate_config(
                {"index_db": "/nonexistent/path/index.db"}, "test"
            )

    def test_tilde_path_expands_before_check(self):
        """Paths with ~ should be expanded before checking existence."""
        # ~/.ksearch parent (~) should exist on any system
        validate_config({"store_root": "~/.ksearch/store"}, "test")

    def test_fix_suggests_mkdir(self):
        with pytest.raises(ValueError, match="mkdir -p"):
            validate_config(
                {"store_root": "/nonexistent/ksearch/store"}, "test"
            )


# ---------------------------------------------------------------------------
# Enum / allowed values validation
# ---------------------------------------------------------------------------


class TestEnumValidation:
    """Tests for allowed value checks."""

    def test_valid_format_markdown(self):
        validate_config({"format": "markdown"}, "test")

    def test_valid_format_json(self):
        validate_config({"format": "json"}, "test")

    def test_invalid_format(self):
        with pytest.raises(ValueError, match="format.*invalid value"):
            validate_config({"format": "csv"}, "test")

    def test_valid_kbase_mode_chroma(self):
        validate_config({"kbase_mode": "chroma"}, "test")

    def test_valid_kbase_mode_qdrant(self):
        validate_config({"kbase_mode": "qdrant"}, "test")

    def test_valid_kbase_mode_none(self):
        validate_config({"kbase_mode": "none"}, "test")

    def test_invalid_kbase_mode(self):
        with pytest.raises(ValueError, match="kbase_mode.*invalid value"):
            validate_config({"kbase_mode": "elastic"}, "test")

    def test_valid_embedding_mode(self):
        validate_config({"embedding_mode": "ollama"}, "test")

    def test_invalid_embedding_mode(self):
        with pytest.raises(ValueError, match="embedding_mode.*invalid value"):
            validate_config({"embedding_mode": "openai"}, "test")

    def test_valid_optimization_api_format(self):
        validate_config({"optimization_api_format": "openai"}, "test")

    def test_invalid_optimization_api_format(self):
        with pytest.raises(ValueError, match="optimization_api_format.*invalid value"):
            validate_config({"optimization_api_format": "anthropic"}, "test")


# ---------------------------------------------------------------------------
# _validate_url helper
# ---------------------------------------------------------------------------


class TestValidateUrlHelper:
    """Tests for the _validate_url helper function."""

    def test_valid_http(self):
        from urllib.parse import urlparse
        result = _validate_url("http://localhost:8080")
        assert result is not None
        assert result.scheme == "http"
        assert result.port == 8080

    def test_valid_https(self):
        result = _validate_url("https://example.com")
        assert result is not None
        assert result.scheme == "https"

    def test_invalid_no_scheme(self):
        assert _validate_url("localhost:8080") is None

    def test_invalid_no_netloc(self):
        assert _validate_url("http://") is None

    def test_ftp_rejected(self):
        assert _validate_url("ftp://files.example.com") is None

    def test_empty_string(self):
        assert _validate_url("") is None


# ---------------------------------------------------------------------------
# Integration with load_config
# ---------------------------------------------------------------------------


class TestLoadConfigValidation:
    """Tests that load_config triggers validation on file configs."""

    def test_invalid_config_file_raises(self, tmp_path):
        config_file = tmp_path / "config.json"
        config_file.write_text(json.dumps({"searxng_url": 123}))
        with pytest.raises(ValueError, match="searxng_url"):
            load_config(str(config_file))

    def test_valid_config_file_passes(self, tmp_path):
        config_file = tmp_path / "config.json"
        config_file.write_text(json.dumps({"searxng_url": "http://localhost:8080"}))
        result = load_config(str(config_file))
        assert result["searxng_url"] == "http://localhost:8080"

    def test_bad_url_in_config_file(self, tmp_path):
        config_file = tmp_path / "config.json"
        config_file.write_text(json.dumps({"searxng_url": "not-a-url"}))
        with pytest.raises(ValueError, match="not a valid URL"):
            load_config(str(config_file))

    def test_bad_enum_in_config_file(self, tmp_path):
        config_file = tmp_path / "config.json"
        config_file.write_text(json.dumps({"format": "csv"}))
        with pytest.raises(ValueError, match="format.*invalid value"):
            load_config(str(config_file))

    def test_legacy_alias_still_validated(self, tmp_path):
        """Legacy keys get remapped but still validated."""
        config_file = tmp_path / "config.json"
        config_file.write_text(json.dumps({"kb_mode": "invalid_mode"}))
        with pytest.raises(ValueError, match="kbase_mode.*invalid value"):
            load_config(str(config_file))

    def test_source_path_in_validation_error(self, tmp_path):
        """Error message should include the config file path."""
        config_file = tmp_path / "bad_config.json"
        config_file.write_text(json.dumps({"searxng_url": 123}))
        with pytest.raises(ValueError, match=str(config_file)):
            load_config(str(config_file))
