"""Base provider contracts for pluggable LLM backends."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


class LLMProviderError(RuntimeError):
    """Raised when a provider call fails or returns malformed output."""


@dataclass(slots=True)
class LLMGenerationConfig:
    """Common generation controls shared across providers."""

    model: str
    temperature: float = 0.0
    max_tokens: int | None = None


class LLMProvider(Protocol):
    """Contract for model providers (OpenAI, vLLM, Ollama, etc.)."""

    name: str

    def generate_text(
        self,
        system_prompt: str,
        user_prompt: str,
        config: LLMGenerationConfig,
    ) -> str:
        """Generate a text completion from provider."""

