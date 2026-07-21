# v0.3.0-alpha.1 Release Readiness

Date: 2026-05-27

Branch:

```text
feature/compounding-llm-wiki
```

## Verified Gates

```bash
uv sync --extra all
uv run pytest -q
uv run python -m compileall -q src tests
uvx ruff check src/ksearch/wiki src/ksearch/testing src/ksearch/mcp src/ksearch/cli/evals.py src/ksearch/cli/wiki.py tests/test_example_sandbox.py tests/test_mcp_server.py tests/test_eval_runner.py tests/test_eval_judge.py
uvx mypy --ignore-missing-imports --follow-imports=skip src/ksearch/wiki src/ksearch/testing src/ksearch/mcp src/ksearch/cli/evals.py src/ksearch/cli/wiki.py
uv run ksearch wiki lint --root examples/llm-wiki --format json
uv run ksearch test-evals --format json --output-path /tmp/ksearch-ci-artifacts/eval-report.json
uv build
```

Results:

- Full tests: `451 passed, 2 skipped, 1 warning`.
- Warning: expected `DeprecationWarning` from compatibility import test for `ksearch.search`.
- Scoped Ruff: passed.
- Scoped mypy: passed.
- Example sandbox lint: `0` errors, `1` warning for the intentional unresolved contradiction.
- Offline evals: `4` passed, `0` failed.
- Build artifacts:
  - `dist/ksearch-0.3.0a1.tar.gz`
  - `dist/ksearch-0.3.0a1-py3-none-any.whl`

## Clean Install Smoke

Verified in a temporary Python virtual environment from the built wheel:

```bash
pip install dist/ksearch-0.3.0a1-py3-none-any.whl
ksearch --help
ksearch wiki --help
python -c "import importlib.metadata, ksearch; print(ksearch.__version__); print(importlib.metadata.version('ksearch'))"
```

Result:

```text
0.3.0a1
0.3.0a1
```

## Release Tag Precondition

`tasks/20260526` asks for:

```bash
git tag v0.3.0-alpha.1
```

Do not create that tag until the release changes are committed. The current tree is intentionally dirty during implementation, so tagging now would point at the old `HEAD` instead of the verified release state.

Recommended final sequence:

```bash
git status --short
git add <release files>
git commit -m "feat: add compounding llm wiki alpha"
git tag v0.3.0-alpha.1
```
