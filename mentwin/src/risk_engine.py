"""Transparent heuristic risk engine (non-diagnostic)."""

from __future__ import annotations

import pandas as pd

from src.analytics import calculate_slopes
from src.schemas import RiskAssessment


def assess_risk(
    df: pd.DataFrame,
    baseline: dict[str, dict[str, float]],
    sensitivity: float = 1.0,
) -> RiskAssessment:
    """
    Compute concern level from persistence and combinations of signals.

    This is a non-clinical heuristic and should be interpreted as a wellness trend indicator.
    """
    if df.empty or len(df) < 5:
        return RiskAssessment(
            level="low",
            score=0.0,
            triggers=["insufficient_data"],
            rationale=["Need more daily check-ins for reliable pattern detection."],
            explanation="Not enough data yet to evaluate sustained patterns.",
            confidence=0.25,
            escalation_triggered=False,
        )

    sensitivity = max(0.75, min(1.4, sensitivity))
    last7 = df.tail(7)
    slopes = calculate_slopes(df, window=21)

    mood_threshold = min(5.0, baseline["mood"]["mean"] - 0.8)
    stress_threshold = max(7.0, baseline["stress"]["mean"] + 0.8)
    sleep_threshold = baseline["sleep_quality"]["mean"] - max(0.8, baseline["sleep_quality"]["std"] * 0.8)
    energy_threshold = baseline["energy"]["mean"] - max(0.8, baseline["energy"]["std"] * 0.8)
    social_threshold = min(5.0, baseline["social_connectedness"]["mean"] - 0.8)

    low_mood_days = int((last7["mood"] <= mood_threshold).sum())
    high_stress_days = int((last7["stress"] >= stress_threshold).sum())
    poor_sleep_days = int((last7["sleep_quality"] <= sleep_threshold).sum())
    low_energy_days = int((last7["energy"] <= energy_threshold).sum())
    withdrawal_days = int((last7["social_connectedness"] <= social_threshold).sum())
    high_anxiety_days = int((last7["anxiety"] >= max(7.0, baseline["anxiety"]["mean"] + 0.8)).sum())

    score = 0.0
    triggers: list[str] = []
    rationale: list[str] = []

    if low_mood_days >= 5:
        score += 3.0
        triggers.append("sustained_low_mood_pattern")
        rationale.append(f"Mood was below your baseline range on {low_mood_days} of the last 7 days.")

    if high_stress_days >= 5:
        score += 3.0
        triggers.append("elevated_stress_trend")
        rationale.append(f"Stress was elevated on {high_stress_days} of the last 7 days.")

    if poor_sleep_days >= 4 and low_energy_days >= 4:
        score += 2.5
        triggers.append("sleep_energy_drift")
        rationale.append(
            "Sleep quality and energy both ran below your usual range across most of the past week."
        )

    if withdrawal_days >= 4:
        score += 2.0
        triggers.append("possible_withdrawal_signal")
        rationale.append("Social connectedness appears lower than usual on several recent days.")

    if high_anxiety_days >= 5:
        score += 1.5
        triggers.append("elevated_anxiety_pattern")
        rationale.append("Anxiety has remained high most days this week.")

    if slopes["mood"] < -0.08 or slopes["energy"] < -0.08:
        score += 1.5
        triggers.append("worsening_trajectory")
        rationale.append("Mood or energy trend is gradually declining over the recent 2-3 weeks.")

    if slopes["stress"] > 0.08:
        score += 1.0
        triggers.append("stress_rise_trajectory")
        rationale.append("Stress trend is gradually increasing over the recent 2-3 weeks.")

    medium_threshold = 4.0 / sensitivity
    high_threshold = 8.0 / sensitivity
    if score >= high_threshold:
        level = "high"
    elif score >= medium_threshold:
        level = "medium"
    else:
        level = "low"

    if not rationale:
        rationale = ["Recent patterns look mixed but without sustained high-concern clusters."]

    explanation = (
        "Your recent entries suggest "
        + ", ".join(trigger.replace("_", " ") for trigger in triggers[:3])
        + "."
        if triggers
        else "No sustained high-concern pattern was detected in recent entries."
    )
    confidence = min(0.95, 0.38 + min(len(df), 60) / 120 + 0.05 * len(triggers))

    return RiskAssessment(
        level=level,
        score=round(score, 2),
        triggers=triggers,
        rationale=rationale,
        explanation=explanation,
        confidence=round(confidence, 2),
        escalation_triggered=level == "high",
    )
