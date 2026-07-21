"""Chat/generate API client for Ollama and OpenAI-compatible servers."""

import logging
import os
from typing import Optional

import requests

logger = logging.getLogger(__name__)


class OllamaChatClient:
    """Client for local chat APIs (generation, not embeddings).

    The default is the existing Ollama API.  ``api_format="openai"`` supports
    OpenAI-compatible local servers such as LM Studio.
    """

    def __init__(
        self,
        model: str = "gemma4:e2b",
        ollama_url: str = "http://localhost:11434",
        temperature: float = 0.3,
        timeout: int = 60,
        api_format: str = "ollama",
        api_key: Optional[str] = None,
    ):
        self.model = model
        self.ollama_url = ollama_url.rstrip("/")
        self.temperature = temperature
        self.timeout = timeout
        self.api_format = api_format
        self.api_key = api_key or os.environ.get("OPENAI_API_KEY")
        if self.api_format not in {"ollama", "openai", "auto"}:
            raise ValueError("api_format must be 'ollama', 'openai', or 'auto'")

    def chat(
        self,
        messages: list[dict[str, str]],
        format_json: bool = False,
        temperature: float | None = None,
    ) -> str:
        """Send chat messages and return response text."""
        if self.api_format == "openai":
            return self._chat_openai(messages, format_json=format_json, temperature=temperature)
        if self.api_format == "auto":
            try:
                return self._chat_ollama(messages, format_json=format_json, temperature=temperature)
            except Exception as ollama_exc:
                logger.debug("Ollama chat failed in auto mode, trying OpenAI-compatible API: %s", ollama_exc)
                return self._chat_openai(messages, format_json=format_json, temperature=temperature)
        return self._chat_ollama(messages, format_json=format_json, temperature=temperature)

    def _chat_ollama(
        self,
        messages: list[dict[str, str]],
        format_json: bool = False,
        temperature: float | None = None,
    ) -> str:
        body: dict = {
            "model": self.model,
            "messages": messages,
            "stream": False,
            "options": {"temperature": temperature if temperature is not None else self.temperature},
        }
        if format_json:
            body["format"] = "json"

        response = requests.post(
            f"{self.ollama_url}/api/chat",
            json=body,
            timeout=self.timeout,
        )
        if response.status_code != 200:
            raise RuntimeError(f"Ollama returned {response.status_code}: {response.text}")

        try:
            return response.json()["message"]["content"]
        except (KeyError, TypeError) as exc:
            raise RuntimeError(f"Unexpected Ollama response format: {exc}") from exc

    def _chat_openai(
        self,
        messages: list[dict[str, str]],
        format_json: bool = False,
        temperature: float | None = None,
    ) -> str:
        body = self._build_openai_chat_body(messages, format_json, temperature)

        response = requests.post(
            self._openai_url("chat/completions"),
            json=body,
            headers=self._openai_headers(),
            timeout=self.timeout,
        )
        if response.status_code == 400 and format_json and "response_format" in response.text:
            body = self._build_openai_chat_body(messages, format_json, temperature, json_schema=True)
            response = requests.post(
                self._openai_url("chat/completions"),
                json=body,
                headers=self._openai_headers(),
                timeout=self.timeout,
            )
        if response.status_code != 200:
            raise RuntimeError(f"OpenAI-compatible API returned {response.status_code}: {response.text}")

        try:
            return response.json()["choices"][0]["message"]["content"]
        except (KeyError, TypeError, IndexError) as exc:
            raise RuntimeError(f"Unexpected OpenAI-compatible response format: {exc}") from exc

    def _build_openai_chat_body(
        self,
        messages: list[dict[str, str]],
        format_json: bool,
        temperature: float | None,
        json_schema: bool = False,
    ) -> dict:
        body: dict = {
            "model": self.model,
            "messages": messages,
            "stream": False,
            "temperature": temperature if temperature is not None else self.temperature,
        }
        if format_json:
            if json_schema:
                body["response_format"] = {
                    "type": "json_schema",
                    "json_schema": {
                        "name": "ksearch_response",
                        "schema": {"type": "object"},
                        "strict": False,
                    },
                }
            else:
                body["response_format"] = {"type": "json_object"}
        return body

    def generate(self, prompt: str, system: str = "", format_json: bool = False, temperature: float | None = None) -> str:
        """Convenience: single prompt to response."""
        messages = []
        if system:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": prompt})
        return self.chat(messages, format_json=format_json, temperature=temperature)

    def health_check(self) -> dict:
        """Check server availability and model presence."""
        result: dict = {
            "ollama": False,
            "server_available": False,
            "model_available": False,
            "model": self.model,
            "api_format": self.api_format,
        }
        if self.api_format == "openai":
            return self._health_check_openai(result)
        if self.api_format == "auto":
            ollama_result = self._health_check_ollama(dict(result))
            if ollama_result.get("ollama"):
                return ollama_result
            openai_result = self._health_check_openai(dict(result))
            if not openai_result.get("server_available"):
                openai_result["error"] = openai_result.get("error") or ollama_result.get("error")
            return openai_result
        return self._health_check_ollama(result)

    def _health_check_ollama(self, result: dict) -> dict:
        try:
            response = requests.get(f"{self.ollama_url}/api/tags", timeout=5)
            if response.status_code == 200:
                models = response.json().get("models", [])
                model_names = [m.get("name", "") for m in models]
                result["ollama"] = True
                result["server_available"] = True
                result["resolved_api_format"] = "ollama"
                result["model_available"] = self.model in model_names or any(
                    m.startswith(self.model) for m in model_names
                )
                result["available_models"] = model_names
        except Exception as e:
            result["error"] = str(e)
        return result

    def _health_check_openai(self, result: dict) -> dict:
        try:
            response = requests.get(
                self._openai_url("models"),
                headers=self._openai_headers(),
                timeout=5,
            )
            if response.status_code == 200:
                models = response.json().get("data", [])
                model_names = [m.get("id", "") for m in models]
                result["server_available"] = True
                result["resolved_api_format"] = "openai"
                result["model_available"] = self.model in model_names
                result["available_models"] = model_names
            else:
                result["error"] = f"OpenAI-compatible API returned {response.status_code}: {response.text}"
        except Exception as e:
            result["error"] = str(e)
        return result

    def _openai_headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        return headers

    def _openai_url(self, path: str) -> str:
        base_url = self.ollama_url
        if not base_url.endswith("/v1"):
            base_url = f"{base_url}/v1"
        return f"{base_url}/{path.lstrip('/')}"
