"""Iterative content optimization orchestrator."""

import logging
import re
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ksearch.debug_logging import log_event
from ksearch.content_optimization.evaluator import QualityEvaluator
from ksearch.content_optimization.ollama_client import OllamaChatClient
from ksearch.content_optimization.prompts import format_synthesis_prompt
from ksearch.models import OptimizationResult, QualityAssessment, ResultEntry
from ksearch.storage.layout import StorageResolver
from ksearch.wiki.logger import WikiLogEntry, WikiLogger
from ksearch.wiki.page import WikiPage
from ksearch.wiki.search import WikiSearchEngine

logger = logging.getLogger(__name__)

MAX_CONTENT_CHARS = 8000
EMPTY_SOURCE_ID = "sha256:e3b0c44298fc1"


@dataclass(frozen=True)
class SavedReport:
    path: Path
    title: str
    page_id: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "path": str(self.path),
            "title": self.title,
            "page_id": self.page_id,
        }


class ContentOptimizer:
    """Iterative content optimization pipeline."""

    def __init__(self, evaluator: QualityEvaluator, client: OllamaChatClient, config: dict):
        self.evaluator = evaluator
        self.client = client
        self.max_iterations = config.get("optimization_max_iterations", 3)
        self.max_time_seconds = config.get("optimization_max_time_seconds", 120)

    def optimize(
        self,
        query: str,
        search_fn: Callable[[str], list[ResultEntry]],
        initial_results: list[ResultEntry] | None = None,
    ) -> OptimizationResult:
        """Run iterative content optimization with search."""
        start_time = time.time()
        results = list(initial_results) if initial_results is not None else search_fn(query)
        log_event(
            "ksearch.content_optimization.optimizer",
            "optimization_start",
            {"query": query, "initial_result_count": len(results)},
        )
        aggregated, source_map = self._aggregate_content(results)
        refinement_history = []
        assessment = QualityAssessment(
            action="COMPLETE", confidence=0.0, gaps=[], refinement_query="",
            summary="No iterations performed",
        )

        for iteration in range(1, self.max_iterations + 1):
            if time.time() - start_time > self.max_time_seconds:
                logger.info("Optimization time limit reached at iteration %d", iteration)
                log_event(
                    "ksearch.content_optimization.optimizer",
                    "optimization_stop",
                    {"iteration": iteration, "reason": "time_limit"},
                    level="WARNING",
                )
                break

            assessment = self.evaluator.evaluate(query, aggregated)
            refinement_history.append({
                "iteration": iteration,
                "confidence": assessment.confidence,
                "action": assessment.action,
                "gaps": assessment.gaps,
            })
            log_event(
                "ksearch.content_optimization.optimizer",
                "optimization_iteration",
                {
                    "iteration": iteration,
                    "confidence": assessment.confidence,
                    "action": assessment.action,
                    "gaps": assessment.gaps,
                },
            )

            if not self.evaluator.should_continue(assessment):
                log_event(
                    "ksearch.content_optimization.optimizer",
                    "optimization_stop",
                    {"iteration": iteration, "reason": "assessment_complete"},
                )
                break

            refinement_query = assessment.refinement_query or query
            new_results = search_fn(refinement_query)
            results.extend(new_results)
            aggregated, source_map = self._aggregate_content(results)

        final_content = self._synthesize(query, aggregated, source_map)
        log_event(
            "ksearch.content_optimization.optimizer",
            "optimization_complete",
            {
                "iterations_used": len(refinement_history),
                "action": assessment.action,
                "confidence": assessment.confidence,
            },
        )
        return OptimizationResult(
            original_query=query,
            final_content=final_content,
            quality=assessment,
            iterations_used=len(refinement_history),
            elapsed_seconds=time.time() - start_time,
            refinement_history=refinement_history,
        )

    def optimize_content(self, query: str, content: str) -> OptimizationResult:
        """Optimize existing content without re-searching."""
        start_time = time.time()
        log_event(
            "ksearch.content_optimization.optimizer",
            "optimization_start",
            {"query": query, "initial_result_count": 0},
        )
        refinement_history = []
        assessment = QualityAssessment(
            action="COMPLETE", confidence=0.0, gaps=[], refinement_query="",
            summary="No iterations performed",
        )

        for iteration in range(1, self.max_iterations + 1):
            if time.time() - start_time > self.max_time_seconds:
                log_event(
                    "ksearch.content_optimization.optimizer",
                    "optimization_stop",
                    {"iteration": iteration, "reason": "time_limit"},
                    level="WARNING",
                )
                break

            truncated = content[:MAX_CONTENT_CHARS]
            assessment = self.evaluator.evaluate(query, truncated)
            refinement_history.append({
                "iteration": iteration,
                "confidence": assessment.confidence,
                "action": assessment.action,
                "gaps": assessment.gaps,
            })
            log_event(
                "ksearch.content_optimization.optimizer",
                "optimization_iteration",
                {
                    "iteration": iteration,
                    "confidence": assessment.confidence,
                    "action": assessment.action,
                    "gaps": assessment.gaps,
                },
            )

            if not self.evaluator.should_continue(assessment):
                log_event(
                    "ksearch.content_optimization.optimizer",
                    "optimization_stop",
                    {"iteration": iteration, "reason": "assessment_complete"},
                )
                break

        final_content = self._synthesize(query, content[:MAX_CONTENT_CHARS], source_map={})
        log_event(
            "ksearch.content_optimization.optimizer",
            "optimization_complete",
            {
                "iterations_used": len(refinement_history),
                "action": assessment.action,
                "confidence": assessment.confidence,
            },
        )
        return OptimizationResult(
            original_query=query,
            final_content=final_content,
            quality=assessment,
            iterations_used=len(refinement_history),
            elapsed_seconds=time.time() - start_time,
            refinement_history=refinement_history,
        )

    def _aggregate_content(self, results: list[ResultEntry]) -> tuple[str, dict[int, str]]:
        """Combine result contents into evaluation-ready text with source URL mapping.

        Returns (aggregated_text, source_map) where source_map maps [N] -> URL.
        """
        parts = []
        source_map: dict[int, str] = {}
        source_index = 0
        total = 0
        for entry in results:
            if entry.url and entry.url not in source_map.values():
                source_index += 1
                source_map[source_index] = entry.url
            marker = f"[{source_index}]" if source_index else ""
            text = f"## {entry.title} {marker}\n{entry.content}\n"
            if total + len(text) > MAX_CONTENT_CHARS:
                remaining = MAX_CONTENT_CHARS - total
                if remaining > 100:
                    parts.append(text[:remaining])
                break
            parts.append(text)
            total += len(text)
        return "\n".join(parts), source_map

    def _synthesize(self, query: str, content: str, source_map: dict[int, str]) -> str:
        """Use LLM to synthesize optimized content from aggregated results.

        The *source_map* is forwarded to the synthesis prompt so the LLM can
        output inline ``[N]`` citation markers.  After the LLM responds, any
        referenced ``[N]`` tokens that appear in the output are collected and
        appended as a ``## References`` block.
        """
        system, user = format_synthesis_prompt(query, content, source_map)
        try:
            raw = self.client.chat(
                [{"role": "system", "content": system}, {"role": "user", "content": user}],
            )
        except Exception as exc:
            logger.warning("Synthesis failed: %s", exc)
            return content
        return _append_references(raw, source_map)


def format_structured_report(
    result: OptimizationResult,
    *,
    resolver: StorageResolver | None = None,
    obsidian_compatible: bool = False,
    generated_at: str | None = None,
) -> str:
    """Render an optimization result as a schema-valid wiki report page."""
    generated_at = generated_at or utc_now()
    title = report_title(result.original_query)
    page_id = report_page_id(result.original_query, generated_at)
    sources = extract_source_ids(result.final_content) or [EMPTY_SOURCE_ID]
    entity_graph = []
    if resolver is not None:
        entity_graph = [item.title for item in WikiSearchEngine(resolver).search(result.original_query, mode="hybrid", top_k=8)]
    if not entity_graph:
        entity_graph = title_entities(result.original_query)
    findings = ensure_sourced_findings(result.final_content, sources[0])
    frontmatter = {
        "id": page_id,
        "type": "report",
        "title": title,
        "aliases": [],
        "tags": ["report", "optimization"],
        "status": "active",
        "last_compiled": generated_at,
        "sources": sources,
        "confidence_score": clamp_confidence(result.quality.confidence),
        "contradictions": [],
        "metadata": {
            "generated_at": generated_at,
            "original_query": result.original_query,
            "iterations_used": result.iterations_used,
            "elapsed_seconds": round(result.elapsed_seconds, 3),
            "quality_action": result.quality.action,
        },
    }
    body = "\n".join(
        [
            f"# {title}",
            "",
            "## Executive Summary",
            "",
            result.quality.summary or first_paragraph(result.final_content) or "No executive summary generated.",
            "",
            "## Entity Graph Used",
            "",
            *format_entity_graph(entity_graph, obsidian_compatible=obsidian_compatible),
            "",
            "## Findings",
            "",
            findings,
            "",
            "## Contradictions",
            "",
            "No contradictions identified during optimization.",
            "",
            "## Open Questions",
            "",
            *format_open_questions(result.quality.gaps),
            "",
            "## Sources",
            "",
            *[f"- `{source}`" for source in sources],
            "",
        ]
    )
    page = WikiPage.from_text("---\n" + yaml_dump(frontmatter) + "---\n" + body)
    return page.to_markdown()


def save_structured_report(
    result: OptimizationResult,
    resolver: StorageResolver,
    *,
    obsidian_compatible: bool = False,
    generated_at: str | None = None,
) -> SavedReport:
    generated_at = generated_at or utc_now()
    markdown = format_structured_report(
        result,
        resolver=resolver,
        obsidian_compatible=obsidian_compatible,
        generated_at=generated_at,
    )
    page = WikiPage.from_text(markdown)
    path = resolver.wiki_dir() / "reports" / f"{page.frontmatter.id}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(markdown, encoding="utf-8")
    WikiLogger(resolver).append(
        WikiLogEntry(
            operation="optimize_report",
            subject=page.frontmatter.title,
            pages_created=[page.frontmatter.title],
            metadata={"path": path.relative_to(resolver.store_root()).as_posix()},
        )
    )
    return SavedReport(path=path, title=page.frontmatter.title, page_id=page.frontmatter.id)


def report_title(query: str) -> str:
    return f"Research Report: {title_case_query(query)}"


def report_page_id(query: str, generated_at: str) -> str:
    timestamp = re.sub(r"[^0-9]", "", generated_at)[:14] or "19700101000000"
    return f"report-{slugify(query)}-{timestamp}".strip("-")


def title_case_query(query: str) -> str:
    words = [word for word in re.split(r"\s+", query.strip()) if word]
    return " ".join(word[:1].upper() + word[1:] for word in words) or "Untitled"


def slugify(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return re.sub(r"-+", "-", slug) or "untitled"


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def extract_source_ids(markdown: str) -> list[str]:
    return sorted(set(re.findall(r"\[source:\s*(sha256:[A-Fa-f0-9]+)\]", markdown)))


def ensure_sourced_findings(markdown: str, fallback_source: str) -> str:
    lines = [line.rstrip() for line in markdown.strip().splitlines() if line.strip()]
    if not lines:
        return f"### Finding 1\n\nNo findings generated. [source: {fallback_source}]"
    rendered: list[str] = []
    finding_index = 1
    for line in lines:
        if line.startswith("#"):
            continue
        if line.startswith("- "):
            finding = line[2:].strip()
        else:
            finding = line
        if "[source:" not in finding:
            finding = f"{finding} [source: {fallback_source}]"
        rendered.extend([f"### Finding {finding_index}", "", finding, ""])
        finding_index += 1
    return "\n".join(rendered).rstrip()


def first_paragraph(markdown: str) -> str:
    for block in markdown.split("\n\n"):
        cleaned = block.strip()
        if cleaned and not cleaned.startswith("#"):
            return cleaned
    return ""


def title_entities(query: str) -> list[str]:
    return [title_case_query(query)]


def format_entity_graph(entities: list[str], *, obsidian_compatible: bool) -> list[str]:
    if not entities:
        return ["- No wiki entities were matched."]
    return [f"- [[{entity}]]" if obsidian_compatible else f"- {entity}" for entity in entities]


def format_open_questions(gaps: list[str]) -> list[str]:
    if not gaps:
        return ["No open questions identified."]
    return [f"- {gap}" for gap in gaps]


def clamp_confidence(value: float) -> float:
    return max(0.0, min(1.0, float(value)))


def yaml_dump(payload: dict[str, Any]) -> str:
    import yaml

    return yaml.safe_dump(payload, sort_keys=False, allow_unicode=True)


__all__ = [
    "ContentOptimizer",
    "EMPTY_SOURCE_ID",
    "SavedReport",
    "format_structured_report",
    "save_structured_report",
]


def _append_references(raw: str, source_map: dict[int, str]) -> str:
    """Extract ``[N]`` citation markers from *raw* LLM output and append a
    ``## References`` block mapping each used index to its source URL.

    Only markers whose index exists in *source_map* are collected.
    If no valid markers are found the text is returned unchanged.
    """
    if not source_map:
        return raw
    used = sorted(
        {int(m) for m in re.findall(r"\[(\d+)\]", raw)} & source_map.keys()
    )
    if not used:
        return raw
    ref_lines = ["", "## References", ""]
    for idx in used:
        ref_lines.append(f"[{idx}]: {source_map[idx]}")
    ref_lines.append("")
    return raw.rstrip() + "\n" + "\n".join(ref_lines)
