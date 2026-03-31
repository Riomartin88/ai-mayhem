"""Reusable UI render helpers for Driftly."""

from __future__ import annotations

from typing import Any

from src.schemas import RiskAssessment

LABELS = {
    "mood": "Mood",
    "stress": "Stress",
    "energy": "Energy",
    "sleep_quality": "Sleep",
    "motivation": "Motivation",
    "anxiety": "Anxiety",
    "social_connectedness": "Social",
    "focus": "Focus",
}


def render_risk_badge(risk: RiskAssessment) -> str:
    palette = {
        "low": ("#2e7d32", "#e8f5e9"),
        "medium": ("#ef6c00", "#fff3e0"),
        "high": ("#c62828", "#ffebee"),
    }
    text_color, bg = palette.get(risk.level, ("#455a64", "#eceff1"))
    return (
        "<div style='padding:12px;border-radius:12px;"
        f"background:{bg};color:{text_color};font-family:Arial,sans-serif;'>"
        f"<b>Risk level:</b> {risk.level.upper()} &nbsp; "
        f"<b>Score:</b> {risk.score:.2f} &nbsp; "
        f"<b>Confidence:</b> {risk.confidence:.2f}<br>"
        f"<span style='font-size:13px;'>{risk.explanation}</span>"
        "</div>"
    )


def render_today_cards(today_scores: dict[str, int], deviations: dict[str, float]) -> str:
    if not today_scores:
        return "No check-ins yet."
    cards: list[str] = []
    for key, value in today_scores.items():
        dev = deviations.get(key, 0.0)
        direction = "above" if dev >= 0 else "below"
        cards.append(
            "<div style='flex:1;min-width:120px;padding:10px;border:1px solid #dde4ea;border-radius:10px;"
            "background:#ffffff;'>"
            f"<div style='font-size:12px;color:#4f5b66'>{LABELS.get(key, key)}</div>"
            f"<div style='font-size:24px;color:#1f2d3d'>{value}/10</div>"
            f"<div style='font-size:12px;color:#607d8b'>{abs(dev):.2f} sd {direction} baseline</div>"
            "</div>"
        )
    return "<div style='display:flex;gap:10px;flex-wrap:wrap;'>" + "".join(cards) + "</div>"


def render_streaks(streaks: dict[str, int]) -> str:
    if not streaks:
        return "No streaks available yet."
    return "\n".join(
        [
            "### Current Streaks",
            f"- Elevated stress streak: **{streaks.get('stress_elevated_days', 0)}** days",
            f"- Mood-below-baseline streak: **{streaks.get('mood_below_baseline_days', 0)}** days",
            f"- Low sleep + low energy streak: **{streaks.get('sleep_energy_low_combo_days', 0)}** days",
            f"- High anxiety streak: **{streaks.get('high_anxiety_days', 0)}** days",
        ]
    )


def render_insights(summary_payload: dict[str, Any]) -> str:
    lines = summary_payload.get("summary_lines", [])
    top_improving = summary_payload.get("top_improving", [])
    top_deteriorating = summary_payload.get("top_deteriorating", [])
    blocks = ["### Recent Insights"]
    for line in lines:
        blocks.append(f"- {line}")
    if top_improving:
        blocks.append("")
        blocks.append("**Improving now:**")
        for item in top_improving:
            blocks.append(f"- {item['metric'].replace('_', ' ')} ({item['delta']:+.2f} vs prior week)")
    if top_deteriorating:
        blocks.append("")
        blocks.append("**Watchlist:**")
        for item in top_deteriorating:
            blocks.append(f"- {item['metric'].replace('_', ' ')} ({item['delta']:+.2f} vs prior week)")
    return "\n".join(blocks)
