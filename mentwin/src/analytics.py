"""Analytics engine for longitudinal behavioral trends."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

import numpy as np
import pandas as pd

from src.config import METRIC_FIELDS, POSITIVE_DIRECTION_METRICS


def checkins_to_dataframe(checkins: Iterable[Any]) -> pd.DataFrame:
    """Convert ORM check-ins into a clean, sorted DataFrame."""
    rows: list[dict[str, Any]] = []
    for item in checkins:
        rows.append(
            {
                "checkin_date": item.checkin_date,
                "mood": item.mood,
                "stress": item.stress,
                "energy": item.energy,
                "sleep_quality": item.sleep_quality,
                "motivation": item.motivation,
                "anxiety": item.anxiety,
                "social_connectedness": item.social_connectedness,
                "focus": item.focus,
                "journal_note": item.journal_note,
                "major_factor": item.major_factor,
                "conflict_flag": bool(item.conflict_flag),
                "illness_flag": bool(item.illness_flag),
                "skipped_meals_flag": bool(item.skipped_meals_flag),
                "workload_flag": bool(item.workload_flag),
                "poor_sleep_flag": bool(item.poor_sleep_flag),
                "low_activity_flag": bool(item.low_activity_flag),
            }
        )

    if not rows:
        return pd.DataFrame(columns=["checkin_date", *METRIC_FIELDS])

    df = pd.DataFrame(rows)
    df["checkin_date"] = pd.to_datetime(df["checkin_date"])
    for metric in METRIC_FIELDS:
        df[metric] = pd.to_numeric(df[metric], errors="coerce")
    df = df.sort_values("checkin_date").reset_index(drop=True)
    return df


def slice_by_window(df: pd.DataFrame, window_label: str) -> pd.DataFrame:
    """Filter DataFrame by dashboard window selection."""
    if df.empty:
        return df
    window_label = (window_label or "").lower()
    latest = df["checkin_date"].max()
    if "7" in window_label:
        cutoff = latest - pd.Timedelta(days=6)
        return df[df["checkin_date"] >= cutoff].copy()
    if "30" in window_label:
        cutoff = latest - pd.Timedelta(days=29)
        return df[df["checkin_date"] >= cutoff].copy()
    return df.copy()


def compute_baseline(df: pd.DataFrame, min_days: int = 14) -> dict[str, dict[str, float]]:
    """Compute personal baseline using first min_days entries when possible."""
    baseline: dict[str, dict[str, float]] = {}
    if df.empty:
        return {m: {"mean": 5.0, "std": 1.0} for m in METRIC_FIELDS}

    baseline_df = df.head(min_days) if len(df) >= min_days else df
    for metric in METRIC_FIELDS:
        series = baseline_df[metric].dropna()
        if series.empty:
            baseline[metric] = {"mean": 5.0, "std": 1.0}
            continue
        mean = float(series.mean())
        std = float(series.std(ddof=0))
        baseline[metric] = {"mean": mean, "std": std if std >= 0.25 else 1.0}
    return baseline


def add_rolling_means(df: pd.DataFrame) -> pd.DataFrame:
    """Add rolling 7-day and 30-day means per metric."""
    if df.empty:
        return df.copy()
    out = df.copy()
    for metric in METRIC_FIELDS:
        out[f"{metric}_roll7"] = out[metric].rolling(window=7, min_periods=2).mean()
        out[f"{metric}_roll30"] = out[metric].rolling(window=30, min_periods=4).mean()
    return out


def baseline_deviations(df: pd.DataFrame, baseline: dict[str, dict[str, float]]) -> dict[str, float]:
    """Return standardized deviations (z-like score) from personal baseline."""
    if df.empty:
        return {m: 0.0 for m in METRIC_FIELDS}
    latest = df.iloc[-1]
    deviations: dict[str, float] = {}
    for metric in METRIC_FIELDS:
        std = baseline[metric]["std"] or 1.0
        deviations[metric] = round((float(latest[metric]) - baseline[metric]["mean"]) / std, 2)
    return deviations


def _slope(values: pd.Series) -> float:
    clean = values.dropna()
    if len(clean) < 3:
        return 0.0
    x = np.arange(len(clean))
    coeff = np.polyfit(x, clean.values, 1)[0]
    return float(coeff)


def calculate_slopes(df: pd.DataFrame, window: int = 14) -> dict[str, float]:
    """Calculate trend slopes for each metric over recent window."""
    if df.empty:
        return {m: 0.0 for m in METRIC_FIELDS}
    tail = df.tail(window)
    return {metric: round(_slope(tail[metric]), 4) for metric in METRIC_FIELDS}


def _current_streak(condition_series: pd.Series) -> int:
    streak = 0
    for value in reversed(condition_series.fillna(False).tolist()):
        if bool(value):
            streak += 1
        else:
            break
    return streak


def detect_streaks(df: pd.DataFrame, baseline: dict[str, dict[str, float]]) -> dict[str, int]:
    """Detect key persistence streaks used for explanations and risk inputs."""
    if df.empty:
        return {
            "stress_elevated_days": 0,
            "mood_below_baseline_days": 0,
            "sleep_energy_low_combo_days": 0,
            "high_anxiety_days": 0,
        }

    stress_threshold = max(7.0, baseline["stress"]["mean"] + 1.0)
    mood_threshold = min(5.0, baseline["mood"]["mean"] - 0.8)
    sleep_threshold = baseline["sleep_quality"]["mean"] - 1.0
    energy_threshold = baseline["energy"]["mean"] - 1.0

    stress_condition = df["stress"] >= stress_threshold
    mood_condition = df["mood"] <= mood_threshold
    sleep_energy_condition = (df["sleep_quality"] <= sleep_threshold) & (df["energy"] <= energy_threshold)
    anxiety_condition = df["anxiety"] >= max(7.0, baseline["anxiety"]["mean"] + 1.0)

    return {
        "stress_elevated_days": _current_streak(stress_condition),
        "mood_below_baseline_days": _current_streak(mood_condition),
        "sleep_energy_low_combo_days": _current_streak(sleep_energy_condition),
        "high_anxiety_days": _current_streak(anxiety_condition),
    }


def week_over_week_comparison(df: pd.DataFrame) -> dict[str, dict[str, float]]:
    """Compare latest 7 days to the previous 7 days."""
    result: dict[str, dict[str, float]] = {}
    if len(df) < 7:
        return {m: {"last7": 0.0, "prev7": 0.0, "delta": 0.0} for m in METRIC_FIELDS}

    last7 = df.tail(7)
    prev7 = df.iloc[-14:-7] if len(df) >= 14 else pd.DataFrame(columns=df.columns)
    for metric in METRIC_FIELDS:
        last_mean = float(last7[metric].mean()) if not last7.empty else 0.0
        prev_mean = float(prev7[metric].mean()) if not prev7.empty else 0.0
        delta = last_mean - prev_mean if not prev7.empty else 0.0
        result[metric] = {"last7": round(last_mean, 2), "prev7": round(prev_mean, 2), "delta": round(delta, 2)}
    return result


def rank_metric_changes(comparison: dict[str, dict[str, float]], top_n: int = 3) -> tuple[list[dict[str, float]], list[dict[str, float]]]:
    """Rank improving and deteriorating metrics using direction-aware scoring."""
    scored: list[dict[str, float]] = []
    for metric, values in comparison.items():
        delta = values.get("delta", 0.0)
        direction = POSITIVE_DIRECTION_METRICS[metric]
        wellbeing_delta = delta * direction
        scored.append(
            {
                "metric": metric,
                "delta": round(delta, 2),
                "wellbeing_delta": round(wellbeing_delta, 2),
            }
        )

    improving = sorted(scored, key=lambda x: x["wellbeing_delta"], reverse=True)[:top_n]
    deteriorating = sorted(scored, key=lambda x: x["wellbeing_delta"])[:top_n]
    return improving, deteriorating


def summarize_trends(df: pd.DataFrame, baseline: dict[str, dict[str, float]]) -> dict[str, Any]:
    """Build user-facing trend summary payload."""
    if df.empty:
        return {
            "summary_lines": ["No check-ins yet. Add a daily check-in to start your trend view."],
            "top_improving": [],
            "top_deteriorating": [],
            "streaks": detect_streaks(df, baseline),
            "today_scores": {},
            "deviations": {m: 0.0 for m in METRIC_FIELDS},
            "slopes": {m: 0.0 for m in METRIC_FIELDS},
            "comparison": {},
            "week_label": "insufficient_data",
        }

    comparison = week_over_week_comparison(df)
    top_improving, top_deteriorating = rank_metric_changes(comparison)
    streaks = detect_streaks(df, baseline)
    deviations = baseline_deviations(df, baseline)
    slopes = calculate_slopes(df)
    latest = df.iloc[-1]

    wellbeing_now = np.mean([latest[m] * POSITIVE_DIRECTION_METRICS[m] for m in METRIC_FIELDS])
    week_label = "steady"
    if wellbeing_now >= 5.8:
        week_label = "good_week"
    elif wellbeing_now <= 4.3:
        week_label = "hard_week"

    summary_lines = [
        f"Recent pattern: {streaks['stress_elevated_days']} day stress-elevation streak and "
        f"{streaks['mood_below_baseline_days']} day low-mood streak.",
        f"Top improvement: {top_improving[0]['metric'].replace('_', ' ')} "
        f"({top_improving[0]['delta']:+.2f} vs prior week)." if top_improving else "No clear weekly improvements yet.",
        f"Top deterioration: {top_deteriorating[0]['metric'].replace('_', ' ')} "
        f"({top_deteriorating[0]['delta']:+.2f} vs prior week)." if top_deteriorating else "No clear weekly declines yet.",
    ]

    today_scores = {metric: int(latest[metric]) for metric in METRIC_FIELDS}
    return {
        "summary_lines": summary_lines,
        "top_improving": top_improving,
        "top_deteriorating": top_deteriorating,
        "streaks": streaks,
        "today_scores": today_scores,
        "deviations": deviations,
        "slopes": slopes,
        "comparison": comparison,
        "week_label": week_label,
    }
