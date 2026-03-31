"""Provider-agnostic LLM service that delegates to pluggable providers."""

from __future__ import annotations

import json
import logging
import re
from typing import Any

from pydantic import BaseModel

from app.config import Settings
from app.llm.provider_factory import build_provider
from app.llm.providers.base import LLMGenerationConfig, LLMProvider, LLMProviderError
from app.services.interfaces import LLMServiceProtocol

LOGGER = logging.getLogger(__name__)


class LLMService(LLMServiceProtocol):
    """High-level LLM service wrapper used by business services."""

    def __init__(self, settings: Settings, provider: LLMProvider | None = None) -> None:
        self.settings = settings
        self.provider = provider or build_provider(settings)

    def generate_text(self, system_prompt: str, user_prompt: str, **kwargs: Any) -> str:
        """Generate plain text using the selected provider implementation."""
        model = kwargs.get("model", self.settings.llm_model)
        temperature = float(kwargs.get("temperature", 0.0))
        max_tokens = kwargs.get("max_tokens")
        if max_tokens is not None:
            max_tokens = int(max_tokens)

        try:
            return self.provider.generate_text(
                system_prompt=system_prompt,
                user_prompt=user_prompt,
                config=LLMGenerationConfig(
                    model=model,
                    temperature=temperature,
                    max_tokens=max_tokens,
                ),
            )
        except LLMProviderError as exc:
            LOGGER.warning("LLM provider call failed (%s): %s", self.provider.name, exc)
            return "LLM_UNAVAILABLE: provider call failed; fallback mode active."

    def generate_structured(
        self,
        system_prompt: str,
        user_prompt: str,
        response_model: type[BaseModel],
        **kwargs: Any,
    ) -> BaseModel:
        """Generate model-validated structured output using JSON schema guidance."""
        schema_json = json.dumps(response_model.model_json_schema(), ensure_ascii=False)
        structured_user_prompt = (
            f"{user_prompt}\n\n"
            "Return ONLY a valid JSON object that matches this schema:\n"
            f"{schema_json}\n"
            "Do not include markdown, code fences, or commentary."
        )
        text_output = self.generate_text(
            system_prompt=system_prompt,
            user_prompt=structured_user_prompt,
            **kwargs,
        )

        try:
            parsed = self._extract_json_object(text_output)
            return response_model.model_validate(parsed)
        except Exception as exc:
            LOGGER.warning(
                "Structured parse failed for model %s; returning empty fallback. Reason: %s",
                response_model.__name__,
                exc,
            )
            return response_model.model_validate({})

    def summarize(self, text: str, **kwargs: Any) -> str:
        """Summarize text conservatively and evidence-safely."""
        if not text.strip():
            return ""
        return self.generate_text(
            system_prompt="Summarize legal text conservatively and do not invent facts.",
            user_prompt=text,
            **kwargs,
        )

    def compare_contradictions(self, fact_set_a: str, fact_set_b: str, **kwargs: Any) -> str:
        """Compare two fact sets and surface explicit contradictions."""
        prompt = (
            "Compare the two fact sets and list only explicit contradictions.\n"
            "Do not infer new facts.\n\n"
            f"FACT SET A:\n{fact_set_a}\n\nFACT SET B:\n{fact_set_b}"
        )
        return self.generate_text(
            system_prompt="You are a contradiction detection assistant for legal drafting.",
            user_prompt=prompt,
            **kwargs,
        )

    @staticmethod
    def _extract_json_object(text: str) -> dict[str, Any]:
        """Extract first JSON object from a model response string."""
        text = text.strip()
        if text.startswith("{") and text.endswith("}"):
            return json.loads(text)

        fenced = re.search(r"```(?:json)?\s*(\{.*\})\s*```", text, flags=re.DOTALL)
        if fenced:
            return json.loads(fenced.group(1))

        first = text.find("{")
        last = text.rfind("}")
        if first >= 0 and last > first:
            return json.loads(text[first:last + 1])
        raise ValueError("No JSON object found in model output.")


class OpenAICompatibleLLMService(LLMService):
    """Backward-compatible alias for earlier dependency wiring."""

