"""Chat tab logic for Driftly."""

from __future__ import annotations

import json
from typing import Any

from sqlalchemy import select

from src.analytics import checkins_to_dataframe, compute_baseline, summarize_trends
from src.chatbot import DriftlyChatbot
from src.config import settings
from src.db import session_scope
from src.guardrails import SlidingWindowRateLimiter, validate_chat_input
from src.llm import LLMClient
from src.models import ChatLog, DailyCheckin, RiskFlag
from src.risk_engine import assess_risk
from src.safety import build_safety_banner, log_safety_event

_chatbot = DriftlyChatbot(LLMClient())
_chat_rate_limiter = SlidingWindowRateLimiter()
_proactive_rate_limiter = SlidingWindowRateLimiter()


def load_chat_history(user_id: int) -> list[dict[str, str]]:
    """Load recent chat messages from DB into Gradio message format."""
    if not user_id:
        return []
    with session_scope() as session:
        rows = session.scalars(
            select(ChatLog).where(ChatLog.user_id == user_id).order_by(ChatLog.timestamp.desc()).limit(40)
        ).all()
    rows = list(reversed(rows))
    return [{"role": row.role, "content": row.message} for row in rows if row.role in {"user", "assistant"}]


def _fetch_context(user_id: int, sensitivity: float) -> tuple[Any, Any, Any, Any]:
    with session_scope() as session:
        checkins = session.scalars(
            select(DailyCheckin).where(DailyCheckin.user_id == user_id).order_by(DailyCheckin.checkin_date.asc())
        ).all()
    df = checkins_to_dataframe(checkins)
    baseline = compute_baseline(df)
    trends = summarize_trends(df, baseline)
    risk = assess_risk(df, baseline, sensitivity=sensitivity)
    return df, baseline, trends, risk


def send_chat_message(
    user_id: int,
    message: str,
    history: list[dict[str, str]] | None,
    sensitivity: float,
) -> tuple[str, list[dict[str, str]], str]:
    """Handle one user chat turn."""
    if not user_id:
        return "", history or [], "Choose or create a user first in the onboarding tab."
    valid, validation_error, text = validate_chat_input(message)
    if not valid:
        return "", history or [], validation_error

    rate_key = f"user:{user_id}:chat"
    if not _chat_rate_limiter.allow(rate_key, settings.chat_rate_limit_per_min, window_sec=60):
        with session_scope() as session:
            log_safety_event(
                session,
                user_id=user_id,
                source="chat",
                event_type="rate_limit_exceeded",
                severity="low",
                details={"limit_per_min": settings.chat_rate_limit_per_min},
            )
        return "", history or [], "Message limit reached for this minute. Please pause briefly and try again."

    df, baseline, trends, risk = _fetch_context(user_id, sensitivity)
    chat_response = _chatbot.respond(
        user_message=text,
        df=df,
        baseline=baseline,
        trend_payload=trends,
        risk=risk,
    )

    history = history or []
    history.append({"role": "user", "content": text})
    history.append({"role": "assistant", "content": chat_response.assistant_message})

    with session_scope() as session:
        session.add(
            ChatLog(
                user_id=user_id,
                role="user",
                message=text,
                safety_flag=False,
                metadata_json=None,
            )
        )
        session.add(
            ChatLog(
                user_id=user_id,
                role="assistant",
                message=chat_response.assistant_message,
                safety_flag=chat_response.safety_flag,
                metadata_json=json.dumps(chat_response.metadata, ensure_ascii=True),
            )
        )
        if chat_response.safety_flag:
            session.add(
                RiskFlag(
                    user_id=user_id,
                    risk_level="high",
                    risk_score=10.0,
                    explanation="Crisis language detected in chat interaction.",
                    confidence=0.9,
                    escalation_triggered=True,
                )
            )
            log_safety_event(
                session,
                user_id=user_id,
                source="chat",
                event_type="crisis_text_detected",
                severity=chat_response.metadata.get("severity", "high"),
                details={
                    "matched_terms": chat_response.metadata.get("matched_terms", []),
                    "confidence": chat_response.metadata.get("confidence", 0.0),
                    "triggers": chat_response.metadata.get("triggers", []),
                },
            )
        if chat_response.metadata.get("response_rewritten"):
            log_safety_event(
                session,
                user_id=user_id,
                source="chat",
                event_type="assistant_response_rewritten",
                severity="medium",
                details={"flags": chat_response.metadata.get("guardrail_flags", [])},
            )

    banner = build_safety_banner(None)
    if chat_response.safety_flag:
        banner = (
            "### Safety Alert\n"
            "Potential crisis language was detected. Driftly is pausing reflective prompts and showing emergency guidance.\n\n"
            f"{chat_response.assistant_message}"
        )
    return "", history, banner


def generate_adaptive_prompt(
    user_id: int,
    history: list[dict[str, str]] | None,
    sensitivity: float,
) -> tuple[list[dict[str, str]], str]:
    """Insert one proactive adaptive question from recent trends."""
    history = history or []
    if not user_id:
        history.append({"role": "assistant", "content": "Please choose a user first in Home / Onboarding."})
        return history, build_safety_banner(None)

    rate_key = f"user:{user_id}:proactive"
    if not _proactive_rate_limiter.allow(rate_key, settings.proactive_rate_limit_per_min, window_sec=60):
        with session_scope() as session:
            log_safety_event(
                session,
                user_id=user_id,
                source="chat",
                event_type="proactive_rate_limit_exceeded",
                severity="low",
                details={"limit_per_min": settings.proactive_rate_limit_per_min},
            )
        history.append(
            {
                "role": "assistant",
                "content": "Adaptive prompt limit reached for this minute. Please wait a moment before requesting another.",
            }
        )
        return history, build_safety_banner(None)

    df, baseline, _trends, risk = _fetch_context(user_id, sensitivity)
    proactive = _chatbot.proactive_prompt(df=df, baseline=baseline, risk=risk)
    history.append({"role": "assistant", "content": proactive})

    with session_scope() as session:
        session.add(
            ChatLog(
                user_id=user_id,
                role="assistant",
                message=proactive,
                safety_flag=False,
                metadata_json=json.dumps({"proactive": True, "risk_level": risk.level}, ensure_ascii=True),
            )
        )
    return history, build_safety_banner(None)
