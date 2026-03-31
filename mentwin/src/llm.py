"""LLM wrapper with provider routing (OpenAI or local Ollama) and safe fallback."""

from __future__ import annotations

import json
import logging
import time
import urllib.error
import urllib.request
from typing import Any

try:
    from openai import OpenAI
except Exception:  # noqa: BLE001
    OpenAI = None  # type: ignore[assignment]

from src.config import settings

logger = logging.getLogger(__name__)


class LLMClient:
    """Small wrapper around configured LLM backend for reliability and fallback handling."""

    def __init__(self) -> None:
        self._provider = settings.llm_provider.strip().lower()
        self._openai_client = None

        if self._provider == "openai":
            has_key = bool(settings.openai_api_key.strip())
            if has_key and OpenAI is not None:
                self._openai_client = OpenAI(api_key=settings.openai_api_key)
            else:
                logger.warning("LLM provider=openai but no API key or OpenAI SDK unavailable. Falling back to deterministic text.")

    @property
    def enabled(self) -> bool:
        if self._provider == "openai":
            return self._openai_client is not None
        if self._provider == "ollama":
            return True
        return False

    def _extract_text(self, response: Any) -> str:
        output_text = getattr(response, "output_text", None)
        if output_text:
            return output_text.strip()
        parts: list[str] = []
        for item in getattr(response, "output", []) or []:
            for content in getattr(item, "content", []) or []:
                text_value = getattr(content, "text", None)
                if text_value:
                    parts.append(text_value)
        return "\n".join(parts).strip()

    def _generate_openai(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        fallback_text: str,
        temperature: float = 0.2,
        max_output_tokens: int = 280,
        retries: int = 2,
    ) -> str:
        if self._openai_client is None:
            return fallback_text

        for attempt in range(retries + 1):
            try:
                response = self._openai_client.responses.create(
                    model=settings.openai_model,
                    temperature=temperature,
                    max_output_tokens=max_output_tokens,
                    input=[
                        {
                            "role": "system",
                            "content": [{"type": "input_text", "text": system_prompt}],
                        },
                        {
                            "role": "user",
                            "content": [{"type": "input_text", "text": user_prompt}],
                        },
                    ],
                )
                text = self._extract_text(response)
                return text if text else fallback_text
            except Exception as exc:  # noqa: BLE001
                logger.warning("LLM call failed (attempt %s/%s): %s", attempt + 1, retries + 1, exc)
                if attempt < retries:
                    time.sleep(0.8 * (attempt + 1))
                    continue
                return fallback_text
        return fallback_text

    def _generate_ollama(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        fallback_text: str,
        temperature: float = 0.2,
        max_output_tokens: int = 280,
        retries: int = 2,
    ) -> str:
        """Generate text from local Ollama server."""
        payload = {
            "model": settings.ollama_model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "stream": False,
            "options": {
                "temperature": temperature,
                "num_predict": max_output_tokens,
            },
        }
        endpoint = settings.ollama_base_url.rstrip("/") + "/api/chat"
        body = json.dumps(payload).encode("utf-8")

        for attempt in range(retries + 1):
            try:
                request = urllib.request.Request(
                    url=endpoint,
                    data=body,
                    method="POST",
                    headers={"Content-Type": "application/json"},
                )
                with urllib.request.urlopen(request, timeout=settings.llm_timeout_sec) as resp:
                    raw = resp.read().decode("utf-8")
                parsed = json.loads(raw)
                text = (
                    parsed.get("message", {}).get("content", "")
                    or parsed.get("response", "")
                    or ""
                )
                text = text.strip()
                return text if text else fallback_text
            except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, json.JSONDecodeError) as exc:
                logger.warning(
                    "Ollama call failed (attempt %s/%s): %s",
                    attempt + 1,
                    retries + 1,
                    exc,
                )
                if attempt < retries:
                    time.sleep(0.8 * (attempt + 1))
                    continue
                return fallback_text
        return fallback_text

    def generate_text(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        fallback_text: str,
        temperature: float = 0.2,
        max_output_tokens: int = 280,
        retries: int = 2,
    ) -> str:
        """Generate text with configured provider and deterministic fallback."""
        if self._provider == "ollama":
            return self._generate_ollama(
                system_prompt=system_prompt,
                user_prompt=user_prompt,
                fallback_text=fallback_text,
                temperature=temperature,
                max_output_tokens=max_output_tokens,
                retries=retries,
            )
        if self._provider == "openai":
            return self._generate_openai(
                system_prompt=system_prompt,
                user_prompt=user_prompt,
                fallback_text=fallback_text,
                temperature=temperature,
                max_output_tokens=max_output_tokens,
                retries=retries,
            )
        return fallback_text
