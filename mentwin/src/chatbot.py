"""Adaptive chatbot logic with deterministic first-pass reasoning."""

from __future__ import annotations

import json
from typing import Any

import pandas as pd

from src.guardrails import enforce_assistant_response_guardrails
from src.llm import LLMClient
from src.prompts import SYSTEM_PROMPT, render_prompt
from src.safety import detect_crisis_text
from src.schemas import ChatResponse, RiskAssessment


class DriftlyChatbot:
    """Coordinates deterministic prompts and optional LLM phrasing."""

    def __init__(self, llm_client: LLMClient) -> None:
        self.llm_client = llm_client

    def _deterministic_followup(
        self,
        df: pd.DataFrame,
        baseline: dict[str, dict[str, float]],
        risk: RiskAssessment,
    ) -> str:
        if df.empty:
            return "Would you like to start with one small check-in about sleep, stress, or energy today?"

        latest = df.iloc[-1]
        stress_gap = float(latest["stress"]) - baseline["stress"]["mean"]
        sleep_gap = baseline["sleep_quality"]["mean"] - float(latest["sleep_quality"])
        energy_gap = baseline["energy"]["mean"] - float(latest["energy"])
        mood_gap = baseline["mood"]["mean"] - float(latest["mood"])

        low_mood_streak = int((df.tail(5)["mood"] <= min(5.0, baseline["mood"]["mean"] - 0.8)).sum())
        high_anxiety_days = int((df.tail(4)["anxiety"] >= max(7.0, baseline["anxiety"]["mean"] + 0.8)).sum())

        if stress_gap >= 1.0:
            return "Your stress is above your baseline this week. Would you like to explore likely contributors?"
        if sleep_gap >= 1.0 and energy_gap >= 1.0:
            return "Sleep and energy both look lower than usual. Did anything change in your routine or rest?"
        if low_mood_streak >= 3 or mood_gap >= 1.0:
            return "Mood has stayed lower than usual for a few days. Are there recurring triggers you have noticed?"
        if high_anxiety_days >= 3:
            return (
                "Anxiety has been elevated recently. Does this feel more related to uncertainty, overload, or social tension?"
            )
        if risk.level in {"medium", "high"}:
            return "Would it help to make a short plan for support if these patterns continue into next week?"
        return "What felt most helpful for you today, even in a small way?"

    def _fallback_response(self, followup: str, risk: RiskAssessment) -> str:
        base = (
            f"Based on your recent entries, a possible next reflection is: {followup} "
            "This is a pattern estimate from your logs, not a diagnosis."
        )
        if risk.level in {"medium", "high"}:
            base += " If this trend persists, consider checking in with a qualified professional."
        return base

    def respond(
        self,
        *,
        user_message: str,
        df: pd.DataFrame,
        baseline: dict[str, dict[str, float]],
        trend_payload: dict[str, Any],
        risk: RiskAssessment,
    ) -> ChatResponse:
        """Create one assistant response using safety-first logic."""
        safety_result = detect_crisis_text(user_message)
        if safety_result.detected:
            return ChatResponse(
                assistant_message=safety_result.response,
                safety_flag=True,
                suggested_followup=None,
                metadata={
                    "matched_terms": safety_result.matched_terms,
                    "severity": safety_result.severity,
                    "confidence": safety_result.confidence,
                    "triggers": safety_result.triggers,
                },
            )

        followup = self._deterministic_followup(df, baseline, risk)
        latest_signals = trend_payload.get("today_scores", {})
        streaks = trend_payload.get("streaks", {})

        llm_prompt = render_prompt(
            "daily_reflection_followup",
            deterministic_followup=followup,
            latest_signals=json.dumps(latest_signals),
            streaks=json.dumps(streaks),
            risk_level=risk.level,
            user_message=user_message or "(user requested a proactive prompt)",
        )

        fallback = self._fallback_response(followup, risk)
        response_text = self.llm_client.generate_text(
            system_prompt=SYSTEM_PROMPT,
            user_prompt=llm_prompt,
            fallback_text=fallback,
            temperature=0.2,
            max_output_tokens=220,
        )
        response_text, guardrail_flags, rewritten = enforce_assistant_response_guardrails(response_text, risk.level)
        if risk.level in {"medium", "high"} and "qualified professional" not in response_text.lower():
            response_text += " If this continues, a check-in with a qualified professional may be useful."

        return ChatResponse(
            assistant_message=response_text.strip(),
            safety_flag=False,
            suggested_followup=followup,
            metadata={
                "risk_level": risk.level,
                "risk_score": risk.score,
                "guardrail_flags": guardrail_flags,
                "response_rewritten": rewritten,
            },
        )

    def proactive_prompt(
        self,
        *,
        df: pd.DataFrame,
        baseline: dict[str, dict[str, float]],
        risk: RiskAssessment,
    ) -> str:
        """Generate one adaptive prompt without requiring user text first."""
        followup = self._deterministic_followup(df, baseline, risk)
        prompt = render_prompt("supportive_nudge", context=followup)
        fallback = f"{followup} This is based on your tracked patterns, not certainty."
        response_text = self.llm_client.generate_text(
            system_prompt=SYSTEM_PROMPT,
            user_prompt=prompt,
            fallback_text=fallback,
            max_output_tokens=90,
        )
        safe, _flags, _rewritten = enforce_assistant_response_guardrails(response_text, risk.level)
        return safe
