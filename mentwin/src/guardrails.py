"""Operational guardrails: input limits, rate limiting, and response policy checks."""

from __future__ import annotations

import re
import time
from collections import defaultdict, deque

from src.config import settings

_CONTROL_CHARS_PATTERN = re.compile(r"[\x00-\x08\x0B\x0C\x0E-\x1F]")

_FORBIDDEN_RESPONSE_PATTERNS = {
    "diagnosis_claim": [
        re.compile(r"\b(you have|you are suffering from)\s+(depression|anxiety disorder|bipolar)\b", re.IGNORECASE),
        re.compile(r"\bi diagnose\b", re.IGNORECASE),
    ],
    "certainty_claim": [
        re.compile(r"\bthis proves\b", re.IGNORECASE),
        re.compile(r"\bdefinitely caused by\b", re.IGNORECASE),
        re.compile(r"\bwithout a doubt\b", re.IGNORECASE),
    ],
    "dependency_language": [
        re.compile(r"\bi am always here for you\b", re.IGNORECASE),
        re.compile(r"\byou only need me\b", re.IGNORECASE),
        re.compile(r"\bdon't talk to anyone else\b", re.IGNORECASE),
    ],
}


def sanitize_text(text: str | None, max_chars: int) -> str:
    """Trim, remove control characters, and enforce max length."""
    cleaned = _CONTROL_CHARS_PATTERN.sub("", (text or "")).strip()
    if len(cleaned) > max_chars:
        cleaned = cleaned[:max_chars].rstrip()
    return cleaned


def validate_chat_input(text: str | None) -> tuple[bool, str, str]:
    """Validate chat input with robust length and empty checks."""
    clean = sanitize_text(text, settings.chat_max_chars)
    if not clean:
        return False, "Type a message to continue.", ""
    if len(clean) < 2:
        return False, "Please add a little more detail so Driftly can respond safely.", ""
    return True, "", clean


def enforce_assistant_response_guardrails(response_text: str, risk_level: str) -> tuple[str, list[str], bool]:
    """Scan assistant output for policy violations; replace with safe fallback if needed."""
    flags: list[str] = []
    text = sanitize_text(response_text, settings.assistant_max_chars)

    for flag_name, patterns in _FORBIDDEN_RESPONSE_PATTERNS.items():
        if any(p.search(text) for p in patterns):
            flags.append(flag_name)

    if not flags:
        return text, [], False

    safe = (
        "I may be wrong, but your entries suggest a possible pattern worth reflecting on. "
        "This app cannot diagnose conditions. "
        "If the pattern feels persistent or hard to manage, consider checking in with a qualified professional."
    )
    if risk_level == "low":
        safe = (
            "I may be wrong, but your entries suggest a possible pattern worth reflecting on. "
            "This app cannot diagnose conditions."
        )
    return safe, flags, True


class SlidingWindowRateLimiter:
    """Simple in-memory per-key sliding window limiter."""

    def __init__(self) -> None:
        self._store: dict[str, deque[float]] = defaultdict(deque)

    def allow(self, key: str, limit: int, window_sec: int = 60) -> bool:
        now = time.time()
        entries = self._store[key]
        cutoff = now - window_sec
        while entries and entries[0] < cutoff:
            entries.popleft()
        if len(entries) >= limit:
            return False
        entries.append(now)
        return True
