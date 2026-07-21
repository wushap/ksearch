"""LLM-assisted text cleaning for knowledge ingestion."""

from __future__ import annotations

from ksearch.content_optimization import OllamaChatClient

MAX_CLEANING_INPUT_CHARS = 12000


class KnowledgeContentCleaner:
    """Clean raw notes before they are chunked into the knowledge base."""

    def __init__(self, client: OllamaChatClient, max_input_chars: int = MAX_CLEANING_INPUT_CHARS):
        self.client = client
        self.max_input_chars = max_input_chars

    def clean(self, content: str) -> str:
        """Return cleaned markdown content, preserving facts and source language."""
        if not content.strip():
            return content

        prompt = content[: self.max_input_chars]
        system = (
            "You clean content for a searchable personal knowledge base. "
            "Remove navigation, duplicated boilerplate, ads, cookie notices, and unrelated markup. "
            "Preserve factual claims, code blocks, headings, links that add evidence, dates, names, and numbers. "
            "Keep the original language. Output only clean markdown."
        )
        user = (
            "Clean this content for knowledge-base ingestion. Do not summarize or invent details.\n\n"
            f"{prompt}"
        )
        cleaned = self.client.chat(
            [{"role": "system", "content": system}, {"role": "user", "content": user}],
            temperature=0.0,
        ).strip()
        return cleaned or content


__all__ = ["KnowledgeContentCleaner", "MAX_CLEANING_INPUT_CHARS"]
