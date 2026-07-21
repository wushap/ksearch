"""Wiki page parsing and schema validation."""

from __future__ import annotations

import re
from datetime import date, datetime
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, Field, ValidationError, field_validator


FRONTMATTER_RE = re.compile(r"\A---\s*\n(.*?)\n---\s*\n?", re.DOTALL)
HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*$", re.MULTILINE)
WIKILINK_RE = re.compile(r"\[\[([^\]\n]+)\]\]")
CLAIM_SOURCE_RE = re.compile(r"\[source:\s*(sha256:[A-Fa-f0-9]+)\]")


class WikiPageError(ValueError):
    """Base error for wiki page parsing and validation."""


class WikiFrontmatterError(WikiPageError):
    """Raised when frontmatter is missing or malformed."""


class WikiPageValidationError(WikiPageError):
    """Raised when a wiki page fails schema validation."""

    def __init__(self, errors: list[str]):
        self.errors = errors
        super().__init__("; ".join(errors))


class Contradiction(BaseModel):
    date: str
    source: str
    description: str
    status: str = "unresolved"

    @field_validator("date", mode="before")
    @classmethod
    def date_to_string(cls, value: Any) -> str:
        if isinstance(value, datetime):
            return value.replace(microsecond=0).isoformat().replace("+00:00", "Z")
        if isinstance(value, date):
            return value.isoformat()
        return value


class WikiFrontmatter(BaseModel):
    id: str
    type: str
    title: str
    aliases: list[str] = Field(default_factory=list)
    tags: list[str] = Field(default_factory=list)
    status: str = "draft"
    last_compiled: str
    sources: list[str] = Field(default_factory=list)
    confidence_score: float
    contradictions: list[Contradiction] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)

    @field_validator("confidence_score")
    @classmethod
    def confidence_score_range(cls, value: float) -> float:
        if not 0.0 <= value <= 1.0:
            raise ValueError("confidence_score must be between 0.0 and 1.0")
        return value

    @field_validator("last_compiled", mode="before")
    @classmethod
    def last_compiled_to_string(cls, value: Any) -> str:
        if isinstance(value, datetime):
            return value.replace(microsecond=0).isoformat().replace("+00:00", "Z")
        if isinstance(value, date):
            return value.isoformat()
        return value


class WikiPage:
    """Parsed Markdown wiki page."""

    def __init__(self, frontmatter: WikiFrontmatter, body: str):
        self.frontmatter = frontmatter
        self.body = body

    @classmethod
    def load(cls, path: str | Path) -> "WikiPage":
        return cls.from_text(Path(path).read_text(encoding="utf-8"))

    @classmethod
    def from_text(cls, text: str) -> "WikiPage":
        frontmatter, body = cls.parse_frontmatter(text)
        return cls(frontmatter=frontmatter, body=body)

    def save(self, path: str | Path) -> None:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(self.to_markdown(), encoding="utf-8")

    @staticmethod
    def parse_frontmatter(text: str) -> tuple[WikiFrontmatter, str]:
        match = FRONTMATTER_RE.match(text)
        if not match:
            raise WikiFrontmatterError("Missing YAML frontmatter delimited by ---")

        raw_frontmatter = match.group(1)
        try:
            payload = yaml.safe_load(raw_frontmatter)
        except yaml.YAMLError as exc:
            raise WikiFrontmatterError(f"Invalid YAML frontmatter: {exc}") from exc
        if not isinstance(payload, dict):
            raise WikiFrontmatterError("Frontmatter must be a YAML mapping")

        try:
            frontmatter = WikiFrontmatter.model_validate(payload)
        except ValidationError as exc:
            errors = [
                f"{'.'.join(str(part) for part in error['loc'])}: {error['msg']}"
                for error in exc.errors()
            ]
            raise WikiPageValidationError(errors) from exc

        return frontmatter, text[match.end():]

    def validate(self, schema: dict[str, Any]) -> None:
        errors: list[str] = []
        frontmatter_dict = self.frontmatter.model_dump()

        for key in schema.get("required_frontmatter", []):
            value = frontmatter_dict.get(key)
            if value is None or value == "":
                errors.append(f"Missing required frontmatter: {key}")

        allowed_types = schema.get("allowed_page_types", [])
        if allowed_types and self.frontmatter.type not in allowed_types:
            errors.append(f"Invalid page type: {self.frontmatter.type}")

        required_sections = schema.get("required_sections", {}).get(self.frontmatter.type, [])
        present_sections = set(self.sections())
        for section in required_sections:
            if section not in present_sections:
                errors.append(f"Missing required section: {section}")

        if errors:
            raise WikiPageValidationError(errors)

    def sections(self) -> list[str]:
        return [match.group(2).strip().rstrip("#").strip() for match in HEADING_RE.finditer(self.body) if len(match.group(1)) == 2]

    def extract_wikilinks(self) -> list[str]:
        links: list[str] = []
        for text_segment in _iter_non_code_text(self.body):
            for match in WIKILINK_RE.finditer(text_segment):
                target = match.group(1).strip()
                if target:
                    links.append(target)
        return links

    def extract_claim_sources(self) -> list[str]:
        return CLAIM_SOURCE_RE.findall(self.body)

    @staticmethod
    def extract_claim_sources_for_text(text: str) -> list[str]:
        return CLAIM_SOURCE_RE.findall(text)

    @staticmethod
    def slugify_title(title: str) -> str:
        slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")
        return re.sub(r"-+", "-", slug)

    def to_markdown(self) -> str:
        frontmatter = yaml.safe_dump(
            self.frontmatter.model_dump(mode="json"),
            sort_keys=False,
            allow_unicode=True,
        ).strip()
        body = self.body if self.body.endswith("\n") else self.body + "\n"
        return f"---\n{frontmatter}\n---\n{body}"


def _iter_non_code_text(markdown: str):
    in_fenced_code = False
    for line in markdown.splitlines(keepends=True):
        stripped = line.lstrip()
        if stripped.startswith("```") or stripped.startswith("~~~"):
            in_fenced_code = not in_fenced_code
            continue
        if in_fenced_code:
            continue
        yield _strip_inline_code(line)


def _strip_inline_code(line: str) -> str:
    output = []
    in_inline_code = False
    index = 0
    while index < len(line):
        char = line[index]
        if char == "`":
            tick_count = 1
            while index + tick_count < len(line) and line[index + tick_count] == "`":
                tick_count += 1
            in_inline_code = not in_inline_code
            output.append(" " * tick_count)
            index += tick_count
            continue
        output.append(" " if in_inline_code else char)
        index += 1
    return "".join(output)


__all__ = [
    "Contradiction",
    "WikiFrontmatter",
    "WikiFrontmatterError",
    "WikiPage",
    "WikiPageError",
    "WikiPageValidationError",
]
