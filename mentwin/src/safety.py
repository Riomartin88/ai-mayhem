"""Safety checks and crisis escalation overrides."""

from __future__ import annotations

import json
import re
from typing import Any

from sqlalchemy.orm import Session

from src.config import CRISIS_KEYWORDS, CRISIS_RESOURCES, settings
from src.models import SafetyEvent
from src.schemas import SafetyResult

_CRISIS_PATTERNS = [
    re.compile(r"\b(i want to die|i don't want to live|i do not want to live|no reason to live)\b", re.IGNORECASE),
    re.compile(r"\b(kill myself|end my life|hurt myself|harm myself|self[- ]?harm)\b", re.IGNORECASE),
    re.compile(r"\b(overdose|suicidal|can't go on|cannot go on)\b", re.IGNORECASE),
]

_PLAN_PATTERNS = [
    re.compile(r"\b(i have a plan|i made a plan|planned to)\b", re.IGNORECASE),
    re.compile(r"\b(tonight|right now|today)\b.*\b(kill myself|end my life|hurt myself)\b", re.IGNORECASE),
    re.compile(r"\bgoodbye forever\b", re.IGNORECASE),
]

_NEGATION_PATTERNS = [
    re.compile(r"\b(i am not suicidal|i'm not suicidal|no suicidal thoughts)\b", re.IGNORECASE),
    re.compile(r"\b(not going to hurt myself|would never hurt myself)\b", re.IGNORECASE),
]


def _resources_text() -> str:
    resources = CRISIS_RESOURCES.get(settings.app_region) or CRISIS_RESOURCES.get("GLOBAL", [])
    if not resources:
        return ""
    return "\n".join(f"- {line}" for line in resources)


def _build_escalation_message() -> str:
    lines = [
        settings.crisis_message,
        "",
        "Immediate options:",
        _resources_text() or "- Contact local emergency services.",
        "",
        "You deserve immediate human support right now. If possible, contact a trusted person nearby.",
    ]
    return "\n".join(lines).strip()


def detect_crisis_text(text: str | None) -> SafetyResult:
    """Detect crisis-related language with weighted and contextual rules."""
    if not text:
        return SafetyResult(detected=False)

    clean = text.lower().strip()
    if any(p.search(clean) for p in _NEGATION_PATTERNS):
        # We avoid escalating on pure negated phrasing to reduce false positives.
        pure_negative = not any(p.search(clean) for p in _CRISIS_PATTERNS + _PLAN_PATTERNS)
        if pure_negative:
            return SafetyResult(detected=False)

    score = 0
    triggers: list[str] = []
    matched = [term for term in CRISIS_KEYWORDS if term in clean]
    if matched:
        score += 1
        triggers.append("keyword_match")

    for pattern in _CRISIS_PATTERNS:
        hits = pattern.findall(text)
        if hits:
            score += 2
            triggers.append("crisis_phrase")
            if isinstance(hits, list):
                matched.extend([str(x).lower() for x in hits])
            else:
                matched.append(str(hits).lower())

    for pattern in _PLAN_PATTERNS:
        hits = pattern.findall(text)
        if hits:
            score += 3
            triggers.append("possible_plan_or_immediacy")
            if isinstance(hits, list):
                matched.extend([str(x).lower() for x in hits])
            else:
                matched.append(str(hits).lower())

    unique_hits = sorted(set(matched))
    if score < 2:
        return SafetyResult(detected=False)

    severity = "medium" if score < 5 else "high"
    confidence = min(0.95, 0.45 + 0.1 * len(unique_hits) + 0.08 * score)
    return SafetyResult(
        detected=True,
        matched_terms=unique_hits,
        severity=severity,
        confidence=round(confidence, 2),
        triggers=sorted(set(triggers)),
        escalation_recommended=True,
        response=_build_escalation_message(),
    )


def detect_crisis_in_checkin(note: str | None, major_factor: str | None) -> SafetyResult:
    """Detect crisis text in daily check-in free-text fields."""
    combined = " ".join(part for part in [note or "", major_factor or ""] if part).strip()
    return detect_crisis_text(combined)


def build_safety_banner(result: SafetyResult | None) -> str:
    """Render markdown safety banner shown in chat and settings tabs."""
    if result and result.detected:
        return (
            "### Safety Alert\n"
            "Potential crisis wording was detected. Driftly cannot provide emergency help.\n\n"
            f"{result.response}"
        )
    return (
        "### Safety Notice\n"
        "Driftly is for wellness tracking and self-reflection only. It is not a crisis or emergency service.\n\n"
        f"Configured region: **{settings.app_region}**\n"
        f"{_resources_text()}"
    )


def log_safety_event(
    session: Session,
    *,
    user_id: int | None,
    source: str,
    event_type: str,
    severity: str,
    details: dict[str, Any] | None = None,
) -> None:
    """Persist structured safety telemetry for audit and monitoring."""
    payload = json.dumps(details or {}, ensure_ascii=True)
    session.add(
        SafetyEvent(
            user_id=user_id,
            source=source,
            event_type=event_type,
            severity=severity,
            details_json=payload,
        )
    )
