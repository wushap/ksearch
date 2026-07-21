"""Transport-neutral MCP-style server facade for ksearch tools."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable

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

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "input_schema": self.input_schema,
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


COMMON_ROOT = {"root": {"type": "string", "description": "Wiki store root override"}}
TOOL_SPECS = [
    ToolSpec("wiki_bootstrap", "Create Raw/Wiki/Schema storage scaffold.", schema({**COMMON_ROOT, "dry_run": {"type": "boolean"}, "force": {"type": "boolean"}})),
    ToolSpec("wiki_ingest_url", "Fetch and register a URL snapshot.", schema({**COMMON_ROOT, "url": {"type": "string"}, "title": {"type": "string"}, "dry_run": {"type": "boolean"}, "no_compile": {"type": "boolean"}}, ["url"])),
    ToolSpec("wiki_ingest_file", "Register a local file as raw evidence.", schema({**COMMON_ROOT, "path": {"type": "string"}, "title": {"type": "string"}, "dry_run": {"type": "boolean"}, "no_compile": {"type": "boolean"}}, ["path"])),
    ToolSpec("wiki_compile", "Compile a registered source into wiki pages.", schema({**COMMON_ROOT, "source_id": {"type": "string"}, "dry_run": {"type": "boolean"}}, ["source_id"])),
    ToolSpec("wiki_query", "Run local wiki query without web expansion.", schema({**COMMON_ROOT, "query": {"type": "string"}, "top_k": {"type": "integer"}}, ["query"])),
    ToolSpec("wiki_search", "Search local wiki pages.", schema({**COMMON_ROOT, "query": {"type": "string"}, "mode": {"type": "string", "enum": ["lexical", "vector", "hybrid"]}, "top_k": {"type": "integer"}}, ["query"])),
    ToolSpec("wiki_lint", "Lint Markdown wiki pages.", schema({**COMMON_ROOT, "strict": {"type": "boolean"}})),
    ToolSpec("wiki_trace", "Trace a sourced wiki line to raw evidence.", schema({**COMMON_ROOT, "page": {"type": "string"}, "line": {"type": "integer"}, "context_lines": {"type": "integer"}}, ["page", "line"])),
    ToolSpec("wiki_export", "Export wiki markdown or graph formats.", schema({**COMMON_ROOT, "format": {"type": "string", "enum": ["markdown", "graph-json", "mermaid"]}, "out": {"type": "string"}, "zip": {"type": "boolean"}, "allow_broken": {"type": "boolean"}, "no_lint": {"type": "boolean"}}, ["out"])),
    ToolSpec("test_evals", "Run offline eval guardrails.", schema({"golden_path": {"type": "string"}, "strict_judge": {"type": "boolean"}, "compare_with": {"type": "string"}})),
]


__all__ = ["KsearchMCPServer", "ToolCallResponse", "ToolSpec"]
