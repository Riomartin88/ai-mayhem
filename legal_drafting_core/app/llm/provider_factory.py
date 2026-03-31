"""Factory for selecting LLM provider implementation from settings."""

from __future__ import annotations

from app.config import Settings
from app.llm.providers.base import LLMProvider
from app.llm.providers.ollama import OllamaProvider
from app.llm.providers.openai_compatible import OpenAICompatibleProvider


def build_provider(settings: Settings) -> LLMProvider:
    """Return an LLM provider based on configured backend type."""
    provider_name = settings.llm_provider.strip().lower()

    if provider_name in {"openai", "openai_compatible", "vllm", "vllm_openai", "legal_domain_openai"}:
        base_url = settings.llm_base_url or settings.openai_base_url
        api_key = settings.llm_api_key or settings.openai_api_key
        return OpenAICompatibleProvider(
            base_url=base_url,
            api_key=api_key,
            default_model=settings.llm_model,
            timeout_sec=settings.llm_request_timeout_sec,
        )

    if provider_name in {"ollama", "local_ollama"}:
        return OllamaProvider(
            base_url=settings.ollama_base_url,
            default_model=settings.ollama_model or settings.llm_model,
            timeout_sec=settings.llm_request_timeout_sec,
        )

    # Default to OpenAI-compatible to support future legal-domain providers
    # that expose the same API surface.
    return OpenAICompatibleProvider(
        base_url=settings.llm_base_url or settings.openai_base_url,
        api_key=settings.llm_api_key or settings.openai_api_key,
        default_model=settings.llm_model,
        timeout_sec=settings.llm_request_timeout_sec,
    )

