"""Application configuration and constants for Driftly."""

from __future__ import annotations

import os
import json
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
ENV_PATH = BASE_DIR / ".env"
if ENV_PATH.exists():
    load_dotenv(ENV_PATH)
else:
    load_dotenv()


def _default_crisis_message() -> str:
    return (
        "If you may be in immediate danger or thinking about harming yourself, please contact "
        "local emergency services right now. This app cannot provide emergency help. "
        "You can also contact a trusted person or your local crisis hotline for urgent support."
    )


def _default_crisis_resources() -> str:
    return json.dumps(
        {
            "US": [
                "Call or text 988 (Suicide & Crisis Lifeline).",
                "If immediate danger, call 911.",
            ],
            "IN": [
                "Call Tele-MANAS 14416 or 1-800-891-4416.",
                "If immediate danger, contact local emergency services.",
            ],
            "GLOBAL": [
                "Contact your local emergency number immediately if you may be in danger.",
                "Reach out to a trusted person nearby right now.",
            ],
        },
        ensure_ascii=True,
    )


def _parse_resources(raw: str) -> dict[str, list[str]]:
    try:
        parsed = json.loads(raw)
        if not isinstance(parsed, dict):
            raise ValueError("Invalid resources payload.")
        out: dict[str, list[str]] = {}
        for key, values in parsed.items():
            if isinstance(key, str) and isinstance(values, list):
                out[key.upper()] = [str(v) for v in values if str(v).strip()]
        return out
    except Exception:
        return json.loads(_default_crisis_resources())


@dataclass(frozen=True)
class Settings:
    """Runtime settings loaded from environment variables."""

    app_env: str = os.getenv("APP_ENV", "local")
    database_url: str = os.getenv("DATABASE_URL", "sqlite:///behavioral_twin.db")
    llm_provider: str = os.getenv("LLM_PROVIDER", "openai")
    openai_api_key: str = os.getenv("OPENAI_API_KEY", "")
    openai_model: str = os.getenv("OPENAI_MODEL", "gpt-4.1-mini")
    ollama_base_url: str = os.getenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434")
    ollama_model: str = os.getenv("OLLAMA_MODEL", "qwen2.5:3b-instruct")
    llm_timeout_sec: int = int(os.getenv("LLM_TIMEOUT_SEC", "45"))
    app_region: str = os.getenv("APP_REGION", "US").upper()
    chat_max_chars: int = int(os.getenv("CHAT_MAX_CHARS", "1200"))
    journal_max_chars: int = int(os.getenv("JOURNAL_MAX_CHARS", "1200"))
    chat_rate_limit_per_min: int = int(os.getenv("CHAT_RATE_LIMIT_PER_MIN", "20"))
    proactive_rate_limit_per_min: int = int(os.getenv("PROACTIVE_RATE_LIMIT_PER_MIN", "8"))
    assistant_max_chars: int = int(os.getenv("ASSISTANT_MAX_CHARS", "900"))
    default_user_name: str = os.getenv("DEFAULT_USER_NAME", "Demo User")
    crisis_message: str = os.getenv("CRISIS_MESSAGE", _default_crisis_message())
    crisis_resources_json: str = os.getenv("CRISIS_RESOURCES_JSON", _default_crisis_resources())
    exports_dir: Path = BASE_DIR / "exports"
    data_dir: Path = BASE_DIR / "data"


METRIC_FIELDS = [
    "mood",
    "stress",
    "energy",
    "sleep_quality",
    "motivation",
    "anxiety",
    "social_connectedness",
    "focus",
]

POSITIVE_DIRECTION_METRICS = {
    "mood": 1,
    "stress": -1,
    "energy": 1,
    "sleep_quality": 1,
    "motivation": 1,
    "anxiety": -1,
    "social_connectedness": 1,
    "focus": 1,
}

CRISIS_KEYWORDS = [
    "suicide",
    "kill myself",
    "end my life",
    "hurt myself",
    "self-harm",
    "self harm",
    "i want to die",
    "i do not want to live",
    "overdose",
    "can't go on",
    "cannot go on",
]

settings = Settings()
CRISIS_RESOURCES = _parse_resources(settings.crisis_resources_json)
