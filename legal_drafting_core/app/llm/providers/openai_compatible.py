"""OpenAI-compatible provider for OpenAI API, vLLM, and similar backends."""

from __future__ import annotations

from typing import Any

import httpx

from app.llm.providers.base import LLMGenerationConfig, LLMProviderError


class OpenAICompatibleProvider:
    """Provider for `/chat/completions` compatible APIs."""

    name = "openai_compatible"

    def __init__(
        self,
        *,
        base_url: str,
        api_key: str,
        default_model: str,
        timeout_sec: int = 60,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key.strip()
        self.default_model = default_model
        self.timeout_sec = timeout_sec

    def generate_text(
        self,
        system_prompt: str,
        user_prompt: str,
        config: LLMGenerationConfig,
    ) -> str:
        """Generate chat completion text via OpenAI-compatible endpoint."""
        endpoint = f"{self.base_url}/chat/completions"
        headers: dict[str, str] = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"

        payload: dict[str, Any] = {
            "model": config.model or self.default_model,
            "temperature": config.temperature,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        if config.max_tokens is not None:
            payload["max_tokens"] = config.max_tokens

        try:
            response = httpx.post(
                endpoint,
                headers=headers,
                json=payload,
                timeout=self.timeout_sec,
            )
            response.raise_for_status()
            body = response.json()
            choices = body.get("choices") or []
            if not choices:
                raise LLMProviderError("No choices returned by OpenAI-compatible provider.")
            message = choices[0].get("message") or {}
            content = message.get("content")
            if not isinstance(content, str):
                raise LLMProviderError("Provider response missing text content.")
            return content
        except httpx.HTTPError as exc:
            raise LLMProviderError(f"OpenAI-compatible request failed: {exc}") from exc

