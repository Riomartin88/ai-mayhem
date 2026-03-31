"""Ollama provider for local model runtimes."""

from __future__ import annotations

from typing import Any

import httpx

from app.llm.providers.base import LLMGenerationConfig, LLMProviderError


class OllamaProvider:
    """Provider for Ollama `/api/generate` endpoint."""

    name = "ollama"

    def __init__(
        self,
        *,
        base_url: str,
        default_model: str,
        timeout_sec: int = 60,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.default_model = default_model
        self.timeout_sec = timeout_sec

    def generate_text(
        self,
        system_prompt: str,
        user_prompt: str,
        config: LLMGenerationConfig,
    ) -> str:
        """Generate text from local Ollama model."""
        endpoint = f"{self.base_url}/api/generate"
        payload: dict[str, Any] = {
            "model": config.model or self.default_model,
            "system": system_prompt,
            "prompt": user_prompt,
            "stream": False,
            "options": {"temperature": config.temperature},
        }
        if config.max_tokens is not None:
            payload["options"]["num_predict"] = config.max_tokens

        try:
            response = httpx.post(
                endpoint,
                json=payload,
                timeout=self.timeout_sec,
            )
            response.raise_for_status()
            body = response.json()
            content = body.get("response")
            if not isinstance(content, str):
                raise LLMProviderError("Ollama response missing 'response' text.")
            return content
        except httpx.HTTPError as exc:
            raise LLMProviderError(f"Ollama request failed: {exc}") from exc

