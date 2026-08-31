# ksearch Web UI

A lightweight monitoring dashboard for ksearch, built with FastAPI and a single-page HTML frontend.

## Quick Start

```bash
# Install webui dependencies
uv pip install -e ".[webui]"

# Launch (default: http://127.0.0.1:8480)
uv run ksearch webui

# Or use the startup script
bash scripts/run_webui.sh
```

### Options

```
uv run ksearch webui --host 0.0.0.0   # listen on all interfaces
uv run ksearch webui --port 9000      # custom port
uv run ksearch webui --reload         # auto-reload for development
```

## Features

### Engine Health
Shows connectivity status for SearXNG, Ollama, and optionally Qdrant. Displays available Ollama models.

### Statistics
- **Cache**: entry count, keyword count, total size, missing files, top domains and engines
- **Knowledge Base**: entry count, source files, size, embedding model (when `kbase_mode` is not `none`)

### Search History
Lists recent search keywords from the cache with hit counts and timestamps.

### Browse Cached Results
Search cached results by keyword with optional partial matching. Results show URL, title, keyword, engine, and cache date.

### Cache Management
- **Cleanup**: removes DB entries whose files are missing from disk
- **Clear**: deletes all cached files and their DB entries (with confirmation)

### Configuration
View and edit `~/.ksearch/config.json` directly from the dashboard. Secrets (fields containing `token`, `secret`, `key`, `password`) are masked.

## API Endpoints

| Method | Path | Description |
|--------|------|-------------|
| GET | `/` | Dashboard HTML page |
| GET | `/api/health` | Engine connectivity status |
| GET | `/api/stats` | Cache and kbase statistics |
| GET | `/api/config` | Current configuration (sanitized) |
| PUT | `/api/config` | Update configuration values |
| GET | `/api/search/history` | Recent search keywords |
| GET | `/api/search/results?keyword=...&partial=false&limit=50` | Cached search results |
| POST | `/api/cache/cleanup` | Remove orphaned cache entries |
| POST | `/api/cache/clear` | Delete all cached data |

## Architecture

```
src/ksearch/web_ui/
├── __init__.py          # exports create_app
├── app.py               # FastAPI application factory + API routes
└── templates/
    └── dashboard.html   # Single-page dashboard (vanilla JS, no framework)
```

The backend reuses existing `ksearch` service layers (`CacheManager`, `configuration`) — no duplicated logic. The frontend is a single HTML file with vanilla JavaScript; no build step required.

## Testing

```bash
uv run pytest tests/test_webui.py -q
```
