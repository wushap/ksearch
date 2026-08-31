#!/usr/bin/env bash
# Start the ksearch Web UI monitoring dashboard.
# Usage:
#   ./scripts/run_webui.sh                  # default: 127.0.0.1:8480
#   ./scripts/run_webui.sh --host 0.0.0.0   # listen on all interfaces
#   ./scripts/run_webui.sh --port 9000      # custom port
#   ./scripts/run_webui.sh --reload         # auto-reload on code changes

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"

cd "$PROJECT_DIR"

# Ensure webui dependencies are installed
if ! python -c "import fastapi, uvicorn, jinja2" 2>/dev/null; then
    echo "Installing webui dependencies..."
    uv pip install -e ".[webui]" --quiet
fi

exec uv run ksearch webui "$@"
