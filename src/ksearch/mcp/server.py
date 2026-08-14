"""Transport-neutral MCP-style server facade for ksearch tools."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable
from urllib.parse import unquote, urlparse

from ksearch.configuration import DEFAULT_CONFIG, load_config, merge_config
from ksearch.storage.layout import StorageResolver
from ksearch.testing.eval_runner import run_offline_evals
from ksearch.wiki.bootstrap import WikiBootstrapper
from ksearch.wiki.compiler import WikiCompiler
from ksearch.wiki.export import WikiExporter
from ksearch.wiki.ingest import WikiFileIngester, WikiUrlIngester
from ksearch.wiki.lint import WikiLinter
from ksearch.wiki.search import WikiSearchEngine
from ksearch.wiki.trace import WikiTracer


@dataclass(frozen=True)
class ToolCallResponse:
    ok: bool
    result: dict[str, Any] | list[Any] | None = None
    warnings: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "result": self.result if self.result is not None else {},
            "warnings": self.warnings,
            "errors": self.errors,
        }


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    input_schema: dict[str, Any]
    annotations: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "name": self.name,
            "description": self.description,
            "inputSchema": self.input_schema,
        }
        if self.annotations:
            payload["annotations"] = self.annotations
        return payload


@dataclass(frozen=True)
class ResourceSpec:
    uri: str
    name: str
    description: str
    mime_type: str = "text/plain"

    def to_dict(self) -> dict[str, Any]:
        return {
            "uri": self.uri,
            "name": self.name,
            "description": self.description,
            "mimeType": self.mime_type,
        }


class KsearchMCPServer:
    """Expose ksearch wiki/eval services through structured tool calls."""

    def __init__(self, *, config: dict[str, Any] | None = None):
        self.config = merge_config({}, config or load_config(), DEFAULT_CONFIG)
        self._handlers: dict[str, Callable[[dict[str, Any]], ToolCallResponse]] = {
            "wiki_bootstrap": self._wiki_bootstrap,
            "wiki_ingest_url": self._wiki_ingest_url,
            "wiki_ingest_file": self._wiki_ingest_file,
            "wiki_compile": self._wiki_compile,
            "wiki_query": self._wiki_query,
            "wiki_search": self._wiki_search,
            "wiki_lint": self._wiki_lint,
            "wiki_trace": self._wiki_trace,
            "wiki_export": self._wiki_export,
            "test_evals": self._test_evals,
        }

    def list_tools(self) -> list[dict[str, Any]]:
        return [spec.to_dict() for spec in TOOL_SPECS]

    def call_tool(self, name: str, arguments: dict[str, Any] | None = None) -> dict[str, Any]:
        handler = self._handlers.get(name)
        if handler is None:
            return ToolCallResponse(ok=False, errors=[f"Unknown tool: {name}"]).to_dict()
        try:
            return handler(arguments or {}).to_dict()
        except Exception as exc:
            return ToolCallResponse(ok=False, errors=[str(exc)]).to_dict()

    # -- Resource methods --------------------------------------------------

    def list_resources(self) -> list[dict[str, Any]]:
        """Return all available MCP resources."""
        return [spec.to_dict() for spec in RESOURCE_SPECS]

    def read_resource(self, uri: str) -> dict[str, Any]:
        """Read a single resource by URI. Returns content dict or raises."""
        parsed = urlparse(uri)
        if parsed.scheme == "wiki":
            return self._read_wiki_resource(parsed)
        if parsed.scheme == "config":
            return self._read_config_resource(parsed)
        raise ValueError(f"Unknown resource URI: {uri}")

    def _read_wiki_resource(self, parsed: Any) -> dict[str, Any]:
        from ksearch.wiki.graph import WikiGraph, wiki_page_paths
        from ksearch.wiki.page import WikiPage

        resolver = self._resolver({})
        # urlparse("wiki://pages/id") → netloc="pages", path="/id"
        path_str = (parsed.netloc + parsed.path).strip("/")
        path_parts = path_str.split("/", 1) if path_str else []

        if path_parts[0] == "pages":
            if len(path_parts) == 1:
                # wiki://pages — list all pages
                pages = WikiGraph(resolver).pages
                return {
                    "uri": "wiki://pages",
                    "mimeType": "application/json",
                    "text": [
                        {
                            "page_id": p.page_id,
                            "title": p.title,
                            "type": p.page_type,
                            "path": p.path,
                        }
                        for p in pages.values()
                    ],
                }
            # wiki://pages/<page_id>
            page_id = unquote(path_parts[1])
            pages = WikiGraph(resolver).pages
            page_info = pages.get(page_id)
            if page_info is None:
                raise ValueError(f"Page not found: {page_id}")
            page_path = resolver.store_root() / page_info.path
            return {
                "uri": parsed.geturl(),
                "mimeType": "text/markdown",
                "text": page_path.read_text(encoding="utf-8") if page_path.exists() else "",
            }

        if path_parts[0] == "sources":
            from ksearch.wiki.source_registry import SourceRegistry

            registry = SourceRegistry(resolver)
            if len(path_parts) == 1:
                # wiki://sources — list all
                sources = registry.list_sources()
                return {
                    "uri": "wiki://sources",
                    "mimeType": "application/json",
                    "text": [s.to_dict() for s in sources],
                }
            # wiki://sources/<source_id>
            source_id = unquote(path_parts[1])
            record = registry.get_source(source_id)
            if record is None:
                raise ValueError(f"Source not found: {source_id}")
            return {
                "uri": parsed.geturl(),
                "mimeType": "application/json",
                "text": record.to_dict(),
            }

        raise ValueError(f"Unknown wiki resource path: {parsed.path}")

    @staticmethod
    def _sanitize_config(obj: Any) -> Any:
        if isinstance(obj, dict):
            sanitized: dict[str, Any] = {}
            for key, value in obj.items():
                lower = str(key).lower()
                is_sensitive = (
                    any(
                        tok in lower
                        for tok in (
                            "token",
                            "secret",
                            "password",
                            "passwd",
                            "apikey",
                            "api_key",
                            "credential",
                        )
                    )
                    or lower == "key"
                    or lower.endswith("_key")
                )
                if is_sensitive and value not in (None, ""):
                    sanitized[key] = "***"
                else:
                    sanitized[key] = KsearchMCPServer._sanitize_config(value)
            return sanitized
        if isinstance(obj, list):
            return [KsearchMCPServer._sanitize_config(item) for item in obj]
        return obj

    def _read_config_resource(self, parsed: Any) -> dict[str, Any]:
        """Return the current merged configuration with sensitive fields redacted."""
        return {
            "uri": parsed.geturl(),
            "mimeType": "application/json",
            "text": self._sanitize_config(dict(self.config)),
        }

    # -- Existing tool handlers -------------------------------------------

    def _resolver(self, args: dict[str, Any]) -> StorageResolver:
        root = args.get("root")
        config = merge_config({"store_root": root}, self.config, DEFAULT_CONFIG)
        return StorageResolver(config=config)

    def _wiki_bootstrap(self, args: dict[str, Any]) -> ToolCallResponse:
        result = WikiBootstrapper(self._resolver(args)).bootstrap(
            dry_run=bool(args.get("dry_run", False)),
            force=bool(args.get("force", False)),
        )
        return ToolCallResponse(ok=True, result=result.to_dict())

    def _wiki_ingest_url(self, args: dict[str, Any]) -> ToolCallResponse:
        resolver = self._resolver(args)
        result = WikiUrlIngester(resolver).ingest_url(
            require_arg(args, "url"),
            title=args.get("title"),
            compile_requested=not bool(args.get("no_compile", False)),
            dry_run=bool(args.get("dry_run", False)),
        )
        compile_result = None
        if result.record is not None and result.plan.compile_requested and not result.plan.dry_run:
            compile_result = WikiCompiler(resolver).compile_source(result.record.source_id)
        payload = result.to_dict()
        payload["compile_result"] = compile_result.to_dict() if compile_result else None
        return ToolCallResponse(ok=True, result=payload)

    def _wiki_ingest_file(self, args: dict[str, Any]) -> ToolCallResponse:
        resolver = self._resolver(args)
        result = WikiFileIngester(resolver).ingest_file(
            require_arg(args, "path"),
            title=args.get("title"),
            compile_requested=not bool(args.get("no_compile", False)),
            dry_run=bool(args.get("dry_run", False)),
        )
        compile_result = None
        if result.record is not None and result.plan.compile_requested and not result.plan.dry_run:
            compile_result = WikiCompiler(resolver).compile_source(result.record.source_id)
        payload = result.to_dict()
        payload["compile_result"] = compile_result.to_dict() if compile_result else None
        return ToolCallResponse(ok=True, result=payload)

    def _wiki_compile(self, args: dict[str, Any]) -> ToolCallResponse:
        result = WikiCompiler(self._resolver(args)).compile_source(
            require_arg(args, "source_id"),
            dry_run=bool(args.get("dry_run", False)),
        )
        return ToolCallResponse(ok=True, result=result.to_dict())

    def _wiki_query(self, args: dict[str, Any]) -> ToolCallResponse:
        query = require_arg(args, "query")
        results = WikiSearchEngine(self._resolver(args)).search(query, mode="hybrid", top_k=int(args.get("top_k", 5)))
        return ToolCallResponse(
            ok=True,
            result={
                "query": query,
                "answer": "\n".join(f"- [[{result.title}]] ({result.score:.2f})" for result in results)
                or "No local wiki pages matched.",
                "tool_calls": {"searxng": 0, "qdrant": 0, "ollama": 0},
                "results": [result.to_dict() for result in results],
                "stopped_reason": "local_wiki_query",
            },
        )

    def _wiki_search(self, args: dict[str, Any]) -> ToolCallResponse:
        results = WikiSearchEngine(self._resolver(args)).search(
            require_arg(args, "query"),
            mode=str(args.get("mode", "hybrid")),
            top_k=int(args.get("top_k", 5)),
        )
        return ToolCallResponse(ok=True, result={"results": [result.to_dict() for result in results]})

    def _wiki_lint(self, args: dict[str, Any]) -> ToolCallResponse:
        report = WikiLinter(self._resolver(args)).lint()
        ok = report.error_count == 0 and (not args.get("strict") or report.warning_count == 0)
        warnings = [issue.message for issue in report.warnings]
        errors = [issue.message for issue in report.errors]
        return ToolCallResponse(ok=ok, result=report.to_dict(), warnings=warnings, errors=errors)

    def _wiki_trace(self, args: dict[str, Any]) -> ToolCallResponse:
        result = WikiTracer(self._resolver(args)).trace(
            require_arg(args, "page"),
            line=int(require_arg(args, "line")),
            context_lines=int(args.get("context_lines", 2)),
        )
        return ToolCallResponse(ok=True, result=result.to_dict())

    def _wiki_export(self, args: dict[str, Any]) -> ToolCallResponse:
        result = WikiExporter(self._resolver(args)).export(
            export_format=str(args.get("format", "markdown")),
            out=require_arg(args, "out"),
            zip_bundle=bool(args.get("zip", False)),
            allow_broken=bool(args.get("allow_broken", False)),
            lint_first=not bool(args.get("no_lint", False)),
        )
        return ToolCallResponse(ok=True, result=result.to_dict())

    def _test_evals(self, args: dict[str, Any]) -> ToolCallResponse:
        result = run_offline_evals(
            golden_path=args.get("golden_path", "tests/fixtures/evals/eval_golden_set.json"),
            strict_judge=bool(args.get("strict_judge", False)),
            compare_with=args.get("compare_with"),
        )
        return ToolCallResponse(ok=result.passed, result=result.to_dict())


def require_arg(args: dict[str, Any], name: str) -> Any:
    value = args.get(name)
    if value in (None, ""):
        raise ValueError(f"Missing required argument: {name}")
    return value


def schema(properties: dict[str, dict[str, Any]], required: list[str] | None = None) -> dict[str, Any]:
    return {"type": "object", "properties": properties, "required": required or []}


# -- Tool property helpers ------------------------------------------------

COMMON_ROOT = {"root": {"type": "string", "description": "Wiki store root path. Defaults to ~/.ksearch/store."}}

TOOL_SPECS = [
    ToolSpec(
        "wiki_bootstrap",
        "Create Raw/Wiki/Schema storage scaffold directories.",
        schema({**COMMON_ROOT, "dry_run": {"type": "boolean", "description": "Preview layout without creating files."}, "force": {"type": "boolean", "description": "Overwrite existing scaffold."}}),
        annotations={"readOnlyHint": False, "destructiveHint": False, "idempotentHint": True},
    ),
    ToolSpec(
        "wiki_ingest_url",
        "Fetch a URL, snapshot the raw content, and register it as a wiki source.",
        schema({**COMMON_ROOT, "url": {"type": "string", "description": "HTTP/HTTPS URL to fetch."}, "title": {"type": "string", "description": "Override display title."}, "dry_run": {"type": "boolean", "description": "Preview plan without writing."}, "no_compile": {"type": "boolean", "description": "Skip auto-compilation after ingest."}}, ["url"]),
        annotations={"readOnlyHint": False, "destructiveHint": False, "idempotentHint": False},
    ),
    ToolSpec(
        "wiki_ingest_file",
        "Register a local file as raw evidence and optionally compile to wiki pages.",
        schema({**COMMON_ROOT, "path": {"type": "string", "description": "Absolute path to the local file."}, "title": {"type": "string", "description": "Override display title."}, "dry_run": {"type": "boolean", "description": "Preview plan without writing."}, "no_compile": {"type": "boolean", "description": "Skip auto-compilation after ingest."}}, ["path"]),
        annotations={"readOnlyHint": False, "destructiveHint": False, "idempotentHint": False},
    ),
    ToolSpec(
        "wiki_compile",
        "Compile a registered raw source into wiki Markdown pages.",
        schema({**COMMON_ROOT, "source_id": {"type": "string", "description": "SHA-256 content hash of the source."}, "dry_run": {"type": "boolean", "description": "Preview compilation without writing."}}, ["source_id"]),
        annotations={"readOnlyHint": False, "destructiveHint": False, "idempotentHint": True},
    ),
    ToolSpec(
        "wiki_query",
        "Run a natural-language query against local wiki pages (no web expansion).",
        schema({**COMMON_ROOT, "query": {"type": "string", "description": "Natural language search query."}, "top_k": {"type": "integer", "description": "Max results to return (default 5)."}}, ["query"]),
        annotations={"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True},
    ),
    ToolSpec(
        "wiki_search",
        "Search local wiki pages with lexical, vector, or hybrid retrieval.",
        schema({**COMMON_ROOT, "query": {"type": "string", "description": "Search query text."}, "mode": {"type": "string", "enum": ["lexical", "vector", "hybrid"], "description": "Retrieval strategy."}, "top_k": {"type": "integer", "description": "Max results to return (default 5)."}}, ["query"]),
        annotations={"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True},
    ),
    ToolSpec(
        "wiki_lint",
        "Lint wiki Markdown pages for broken links, schema violations, and formatting issues.",
        schema({**COMMON_ROOT, "strict": {"type": "boolean", "description": "Treat warnings as errors."}}),
        annotations={"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True},
    ),
    ToolSpec(
        "wiki_trace",
        "Trace a sourced wiki page line back to its raw evidence with context.",
        schema({**COMMON_ROOT, "page": {"type": "string", "description": "Wiki page ID or relative path."}, "line": {"type": "integer", "description": "Line number to trace."}, "context_lines": {"type": "integer", "description": "Lines of context around the source (default 2)."}}, ["page", "line"]),
        annotations={"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True},
    ),
    ToolSpec(
        "wiki_export",
        "Export the wiki to Markdown, graph-JSON, or Mermaid diagram format.",
        schema({**COMMON_ROOT, "format": {"type": "string", "enum": ["markdown", "graph-json", "mermaid"], "description": "Export output format."}, "out": {"type": "string", "description": "Output file or directory path."}, "zip": {"type": "boolean", "description": "Bundle export as a zip archive."}, "allow_broken": {"type": "boolean", "description": "Export even if broken links are detected."}, "no_lint": {"type": "boolean", "description": "Skip lint check before export."}}, ["out"]),
        annotations={"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True},
    ),
    ToolSpec(
        "test_evals",
        "Run offline eval guardrails against the golden test set.",
        schema({
            "golden_path": {"type": "string", "description": "Path to golden eval JSON file."},
            "strict_judge": {"type": "boolean", "description": "Use stricter LLM judge thresholds."},
            "compare_with": {"type": "string", "description": "Path to a previous eval run for regression comparison."},
        }),
        annotations={"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True},
    ),
]


# -- Resource specs -------------------------------------------------------

RESOURCE_SPECS = [
    ResourceSpec(
        uri="wiki://pages",
        name="Wiki Pages",
        description="Index of all compiled wiki pages (id, title, type, path).",
        mime_type="application/json",
    ),
    ResourceSpec(
        uri="wiki://pages/{page_id}",
        name="Wiki Page",
        description="Full Markdown content of a single wiki page by its ID.",
        mime_type="text/markdown",
    ),
    ResourceSpec(
        uri="wiki://sources",
        name="Source Registry",
        description="All registered raw sources with ingest status and metadata.",
        mime_type="application/json",
    ),
    ResourceSpec(
        uri="wiki://sources/{source_id}",
        name="Source Record",
        description="Details of a single registered source by its SHA-256 content hash.",
        mime_type="application/json",
    ),
    ResourceSpec(
        uri="config://settings",
        name="Active Configuration",
        description="Current merged ksearch configuration (defaults + file + CLI overrides).",
        mime_type="application/json",
    ),
]


__all__ = ["KsearchMCPServer", "ToolCallResponse", "ToolSpec", "ResourceSpec"]
