"""Weekly report generation and export helpers."""

from __future__ import annotations

import json
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from src.analytics import checkins_to_dataframe, compute_baseline, rank_metric_changes, summarize_trends, week_over_week_comparison
from src.config import settings
from src.llm import LLMClient
from src.models import DailyCheckin, WeeklyReport
from src.prompts import SYSTEM_PROMPT, render_prompt
from src.risk_engine import assess_risk
from src.schemas import WeeklyReportPayload


def _human_metric(metric: str) -> str:
    return metric.replace("_", " ")


def _build_reflection_prompts(top_deteriorating: list[dict[str, float]]) -> list[str]:
    if not top_deteriorating:
        return ["What routine felt most stabilizing for you this week?"]
    focus_metric = _human_metric(top_deteriorating[0]["metric"])
    return [
        f"What may have influenced your {focus_metric} trend this week?",
        "What one small adjustment feels realistic for next week?",
        "Who or what could support you if this pattern continues?",
    ]


def _support_guidance(risk_level: str) -> str:
    if risk_level == "high":
        return (
            "Your recent pattern shows multiple sustained strain signals. "
            "If this continues, consider contacting a trusted professional soon."
        )
    if risk_level == "medium":
        return (
            "Some strain patterns are persisting. If they do not ease, a check-in with a qualified professional "
            "could be helpful."
        )
    return "Current patterns look mixed-to-stable. Keep tracking and revisit if strain signals persist."


def generate_weekly_report(session: Session, user_id: int, llm_client: LLMClient) -> dict[str, Any]:
    """Generate, persist, and export weekly markdown and JSON reports."""
    checkins = session.scalars(
        select(DailyCheckin).where(DailyCheckin.user_id == user_id).order_by(DailyCheckin.checkin_date.asc())
    ).all()
    df = checkins_to_dataframe(checkins)
    if len(df) < 7:
        return {
            "markdown": "Not enough data yet for a weekly report. Add at least 7 daily check-ins.",
            "json": "{}",
            "markdown_path": None,
            "json_path": None,
        }

    baseline = compute_baseline(df)
    trend_summary = summarize_trends(df, baseline)
    risk = assess_risk(df, baseline)
    comparison = week_over_week_comparison(df)
    top_improving, top_deteriorating = rank_metric_changes(comparison, top_n=3)

    week_end = df.iloc[-1]["checkin_date"].date()
    week_start = week_end - timedelta(days=6)

    recurring_patterns = list(trend_summary.get("summary_lines", []))
    improved = [f"{_human_metric(item['metric'])}: {item['delta']:+.2f}" for item in top_improving]
    worsened = [f"{_human_metric(item['metric'])}: {item['delta']:+.2f}" for item in top_deteriorating]
    reflection_prompts = _build_reflection_prompts(top_deteriorating)
    guidance = _support_guidance(risk.level)

    payload = WeeklyReportPayload(
        week_start=week_start,
        week_end=week_end,
        generated_at=datetime.utcnow(),
        top_changes=[*top_improving, *top_deteriorating],
        recurring_patterns=recurring_patterns,
        improved=improved,
        worsened=worsened,
        reflection_prompts=reflection_prompts,
        support_guidance=guidance,
        risk_snapshot=risk,
    )

    fallback_summary = (
        f"This week ({week_start} to {week_end}) showed mixed changes. "
        f"Most notable recurring pattern: {recurring_patterns[0] if recurring_patterns else 'No clear recurring pattern.'} "
        f"Support guidance: {guidance}"
    )
    llm_summary = llm_client.generate_text(
        system_prompt=SYSTEM_PROMPT,
        user_prompt=render_prompt("weekly_report_summary", weekly_payload=payload.model_dump_json()),
        fallback_text=fallback_summary,
        temperature=0.2,
        max_output_tokens=240,
    )

    markdown_report = "\n".join(
        [
            f"# Driftly Weekly Report ({week_start} to {week_end})",
            "",
            "## Summary",
            llm_summary.strip(),
            "",
            "## Top Changes",
            *(f"- {item['metric'].replace('_', ' ')}: {item['delta']:+.2f}" for item in payload.top_changes[:6]),
            "",
            "## Recurring Patterns",
            *(f"- {line}" for line in payload.recurring_patterns),
            "",
            "## What Improved",
            *(f"- {line}" for line in payload.improved),
            "",
            "## What Worsened",
            *(f"- {line}" for line in payload.worsened),
            "",
            "## Self-Reflection Prompts",
            *(f"- {line}" for line in payload.reflection_prompts),
            "",
            "## Support Guidance",
            payload.support_guidance,
            "",
            "## Safety Note",
            "Driftly is not a medical or diagnostic system. Interpret trends as reflective signals only.",
        ]
    ).strip()

    json_report = json.dumps(payload.model_dump(mode="json"), indent=2, ensure_ascii=True)

    db_row = WeeklyReport(
        user_id=user_id,
        week_start=week_start,
        week_end=week_end,
        markdown_report=markdown_report,
        json_report=json_report,
    )
    session.add(db_row)
    session.flush()

    settings.exports_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
    md_path = settings.exports_dir / f"weekly_report_user{user_id}_{stamp}.md"
    json_path = settings.exports_dir / f"weekly_report_user{user_id}_{stamp}.json"
    Path(md_path).write_text(markdown_report, encoding="utf-8")
    Path(json_path).write_text(json_report, encoding="utf-8")

    return {
        "markdown": markdown_report,
        "json": json_report,
        "markdown_path": str(md_path),
        "json_path": str(json_path),
    }
