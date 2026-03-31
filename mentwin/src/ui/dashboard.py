"""Dashboard and form logic for Driftly Gradio UI."""

from __future__ import annotations

import json
from datetime import date, datetime
from pathlib import Path
from typing import Any

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
from sqlalchemy import select

from src.analytics import add_rolling_means, checkins_to_dataframe, compute_baseline, slice_by_window, summarize_trends
from src.config import METRIC_FIELDS, settings
from src.db import session_scope
from src.guardrails import sanitize_text
from src.models import DailyCheckin, RiskFlag, User
from src.risk_engine import assess_risk
from src.safety import detect_crisis_in_checkin, log_safety_event
from src.schemas import DailyCheckinSchema, OnboardingSchema
from src.influence_map import build_influence_figure
from src.ui.components import render_insights, render_risk_badge, render_streaks, render_today_cards

_LABELS = {
    "mood": "Mood",
    "stress": "Stress",
    "energy": "Energy",
    "sleep_quality": "Sleep",
    "motivation": "Motivation",
    "anxiety": "Anxiety",
    "social_connectedness": "Social",
    "focus": "Focus",
}


def _normalize_date(value: Any) -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str) and value:
        return datetime.fromisoformat(value).date()
    return date.today()


def list_users() -> list[tuple[str, int]]:
    with session_scope() as session:
        users = session.scalars(select(User).order_by(User.created_at.asc())).all()
        return [(u.name, u.id) for u in users]


def get_user_profile_summary(user_id: int | None) -> str:
    if not user_id:
        return "No active user selected."
    with session_scope() as session:
        user = session.get(User, user_id)
        if user is None:
            return "Selected user no longer exists."
        onboarding_data = {}
        if user.onboarding_json:
            try:
                onboarding_data = json.loads(user.onboarding_json)
            except json.JSONDecodeError:
                onboarding_data = {}
        stressors = ", ".join(onboarding_data.get("stressors", [])) or "Not set"
        goals = ", ".join(onboarding_data.get("goals", [])) or "Not set"
        return (
            f"### Active Profile: {user.name}\n"
            f"- Consent accepted: **{user.consent_accepted}**\n"
            f"- Disclaimer accepted: **{user.disclaimer_accepted}**\n"
            f"- Age range: **{onboarding_data.get('age_range', 'Not set')}**\n"
            f"- Sleep preference: **{onboarding_data.get('sleep_schedule_preference', 'Not set')}**\n"
            f"- Stressors: {stressors}\n"
            f"- Goals: {goals}"
        )


def upsert_onboarding(
    *,
    current_user_id: int | None,
    name: str,
    age_range: str,
    sleep_schedule_preference: str,
    stressors_text: str,
    goals_text: str,
    consent_accepted: bool,
    disclaimer_accepted: bool,
) -> tuple[str, int]:
    """Create/update user onboarding and return status plus user_id."""
    stressors = [x.strip() for x in (stressors_text or "").split(",") if x.strip()]
    goals = [x.strip() for x in (goals_text or "").split(",") if x.strip()]
    schema = OnboardingSchema(
        name=name.strip() or settings.default_user_name,
        age_range=age_range,
        sleep_schedule_preference=sleep_schedule_preference,
        stressors=stressors,
        goals=goals,
        consent_accepted=consent_accepted,
        disclaimer_accepted=disclaimer_accepted,
    )

    with session_scope() as session:
        user = session.get(User, current_user_id) if current_user_id else None
        if user is None:
            existing = session.scalar(select(User).where(User.name == schema.name))
            user = existing if existing is not None else User(name=schema.name)
            if existing is None:
                session.add(user)
                session.flush()
        user.name = schema.name
        user.onboarding_json = schema.model_dump_json()
        user.consent_accepted = schema.consent_accepted
        user.disclaimer_accepted = schema.disclaimer_accepted
        session.flush()
        return f"Saved onboarding for **{user.name}**.", user.id


def submit_daily_checkin(
    *,
    user_id: int,
    checkin_date: Any,
    mood: int,
    stress: int,
    energy: int,
    sleep_quality: int,
    motivation: int,
    anxiety: int,
    social_connectedness: int,
    focus: int,
    journal_note: str,
    major_factor: str,
    conflict_flag: bool,
    illness_flag: bool,
    skipped_meals_flag: bool,
    workload_flag: bool,
    poor_sleep_flag: bool,
    low_activity_flag: bool,
    sensitivity: float = 1.0,
) -> str:
    """Store one daily check-in with safety/risk logging."""
    if not user_id:
        return "Please complete onboarding or choose a user first."

    schema = DailyCheckinSchema(
        checkin_date=_normalize_date(checkin_date),
        mood=mood,
        stress=stress,
        energy=energy,
        sleep_quality=sleep_quality,
        motivation=motivation,
        anxiety=anxiety,
        social_connectedness=social_connectedness,
        focus=focus,
        journal_note=sanitize_text(journal_note, settings.journal_max_chars),
        major_factor=sanitize_text(major_factor, settings.journal_max_chars),
        conflict_flag=conflict_flag,
        illness_flag=illness_flag,
        skipped_meals_flag=skipped_meals_flag,
        workload_flag=workload_flag,
        poor_sleep_flag=poor_sleep_flag,
        low_activity_flag=low_activity_flag,
    )

    with session_scope() as session:
        existing = session.scalar(
            select(DailyCheckin).where(
                DailyCheckin.user_id == user_id,
                DailyCheckin.checkin_date == schema.checkin_date,
            )
        )
        if existing is None:
            existing = DailyCheckin(user_id=user_id, checkin_date=schema.checkin_date)
            session.add(existing)

        for key, value in schema.model_dump().items():
            setattr(existing, key, value)
        session.flush()

        checkins = session.scalars(
            select(DailyCheckin).where(DailyCheckin.user_id == user_id).order_by(DailyCheckin.checkin_date.asc())
        ).all()
        df = checkins_to_dataframe(checkins)
        baseline = compute_baseline(df)
        risk = assess_risk(df, baseline, sensitivity=sensitivity)

        if risk.level in {"medium", "high"}:
            session.add(
                RiskFlag(
                    user_id=user_id,
                    risk_level=risk.level,
                    risk_score=risk.score,
                    explanation=risk.explanation,
                    confidence=risk.confidence,
                    escalation_triggered=risk.level == "high",
                )
            )

        safety = detect_crisis_in_checkin(schema.journal_note, schema.major_factor)
        if safety.detected:
            log_safety_event(
                session,
                user_id=user_id,
                source="checkin",
                event_type="crisis_text_detected",
                severity=safety.severity,
                details={
                    "matched_terms": safety.matched_terms,
                    "confidence": safety.confidence,
                    "triggers": safety.triggers,
                },
            )
            session.add(
                RiskFlag(
                    user_id=user_id,
                    risk_level="high",
                    risk_score=10.0,
                    explanation="Crisis language detected in daily check-in text.",
                    confidence=0.85,
                    escalation_triggered=True,
                )
            )
            return (
                "Check-in saved. **Safety alert:** potential crisis language detected in your text.\n\n"
                f"{settings.crisis_message}"
            )

        return f"Check-in saved for **{schema.checkin_date.isoformat()}**. Current concern level: **{risk.level.upper()}**."


def _empty_trend_figure() -> go.Figure:
    fig = go.Figure()
    fig.update_layout(
        title="Trends",
        template="plotly_white",
        xaxis={"visible": False},
        yaxis={"visible": False},
        annotations=[
            {
                "text": "No data yet. Submit your first check-in to view trends.",
                "showarrow": False,
                "xref": "paper",
                "yref": "paper",
                "x": 0.5,
                "y": 0.5,
            }
        ],
    )
    return fig


def _trend_figure(df: pd.DataFrame) -> go.Figure:
    if df.empty:
        return _empty_trend_figure()

    roll_df = add_rolling_means(df)
    core = roll_df[["checkin_date", *METRIC_FIELDS]].melt("checkin_date", var_name="metric", value_name="score")
    core["metric"] = core["metric"].map(_LABELS)

    fig = px.line(core, x="checkin_date", y="score", color="metric", markers=True, template="plotly_white")
    for metric, label in [("mood", "Mood 7d avg"), ("stress", "Stress 7d avg"), ("energy", "Energy 7d avg")]:
        fig.add_trace(
            go.Scatter(
                x=roll_df["checkin_date"],
                y=roll_df[f"{metric}_roll7"],
                mode="lines",
                name=label,
                line={"dash": "dash", "width": 2},
            )
        )
    fig.update_layout(
        title="Signal Trends",
        yaxis_title="Score (1-10)",
        xaxis_title="Date",
        height=430,
        legend_title="Signal",
        margin={"l": 20, "r": 20, "t": 55, "b": 20},
    )
    return fig


def load_dashboard(user_id: int, window_label: str, sensitivity: float) -> tuple[str, str, str, go.Figure, go.Figure, str]:
    """Load all dashboard widgets in one callback."""
    if not user_id:
        return (
            "No active user.",
            "<div>Select a user in Home / Onboarding.</div>",
            "No streak data.",
            _empty_trend_figure(),
            _empty_trend_figure(),
            "No insights yet.",
        )

    with session_scope() as session:
        checkins = session.scalars(
            select(DailyCheckin).where(DailyCheckin.user_id == user_id).order_by(DailyCheckin.checkin_date.asc())
        ).all()

    df = checkins_to_dataframe(checkins)
    baseline = compute_baseline(df)
    summary = summarize_trends(df, baseline)
    risk = assess_risk(df, baseline, sensitivity=sensitivity)
    window_df = slice_by_window(df, window_label)
    trend_fig = _trend_figure(window_df)
    influence_fig, _edges = build_influence_figure(df, window_label=window_label)

    today_html = render_today_cards(summary.get("today_scores", {}), summary.get("deviations", {}))
    streaks_md = render_streaks(summary.get("streaks", {}))
    risk_html = render_risk_badge(risk)
    insights_md = render_insights(summary)
    quick_summary = "\n".join(
        [
            f"Window: **{window_label}**",
            f"Entries loaded: **{len(df)}**",
            "Driftly trends are reflective estimates, not medical conclusions.",
        ]
    )
    return quick_summary, risk_html, streaks_md, trend_fig, influence_fig, insights_md


def export_checkins_csv(user_id: int) -> str:
    """Export all check-ins for active user to CSV."""
    if not user_id:
        return "Select or create a user before exporting."

    with session_scope() as session:
        checkins = session.scalars(
            select(DailyCheckin).where(DailyCheckin.user_id == user_id).order_by(DailyCheckin.checkin_date.asc())
        ).all()
    df = checkins_to_dataframe(checkins)
    if df.empty:
        return "No check-ins available to export."

    settings.exports_dir.mkdir(parents=True, exist_ok=True)
    out_path = Path(settings.exports_dir) / f"checkins_user{user_id}_{datetime.utcnow().strftime('%Y%m%d_%H%M%S')}.csv"
    df.to_csv(out_path, index=False)
    return f"Exported check-ins to `{out_path}`"
