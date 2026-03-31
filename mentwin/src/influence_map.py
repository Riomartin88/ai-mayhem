"""Likely influence map based on lagged correlations (non-causal)."""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd
import plotly.graph_objects as go

from src.config import METRIC_FIELDS

PRETTY_LABELS = {
    "mood": "Mood",
    "stress": "Stress",
    "energy": "Energy",
    "sleep_quality": "Sleep",
    "motivation": "Motivation",
    "anxiety": "Anxiety",
    "social_connectedness": "Social",
    "focus": "Focus",
}


def _filter_window(df: pd.DataFrame, window_label: str) -> pd.DataFrame:
    if df.empty:
        return df
    label = (window_label or "").lower()
    latest = df["checkin_date"].max()
    if "7" in label:
        return df[df["checkin_date"] >= latest - pd.Timedelta(days=6)].copy()
    if "30" in label:
        return df[df["checkin_date"] >= latest - pd.Timedelta(days=29)].copy()
    return df.copy()


def compute_lagged_relationships(
    df: pd.DataFrame,
    correlation_threshold: float = 0.25,
    min_points: int = 10,
) -> list[dict[str, Any]]:
    """Compute lag-1 relationships where yesterday's signal correlates with today's signal."""
    relationships: list[dict[str, Any]] = []
    if df.empty:
        return relationships

    for source in METRIC_FIELDS:
        for target in METRIC_FIELDS:
            if source == target:
                continue
            pair = pd.DataFrame(
                {
                    "source_t_minus_1": df[source].shift(1),
                    "target_t": df[target],
                }
            ).dropna()
            if len(pair) < min_points:
                continue
            corr = float(pair["source_t_minus_1"].corr(pair["target_t"]))
            if np.isnan(corr) or abs(corr) < correlation_threshold:
                continue
            relationships.append(
                {
                    "source": source,
                    "target": target,
                    "correlation": round(corr, 3),
                    "weight": round(abs(corr), 3),
                    "description": (
                        f"Higher {PRETTY_LABELS[source].lower()} may precede "
                        f"{'higher' if corr > 0 else 'lower'} {PRETTY_LABELS[target].lower()}."
                    ),
                }
            )

    relationships = sorted(relationships, key=lambda x: x["weight"], reverse=True)
    return relationships[:12]


def build_influence_figure(df: pd.DataFrame, window_label: str = "30 days") -> tuple[go.Figure, list[dict[str, Any]]]:
    """Create Sankey visualization for likely influences."""
    filtered = _filter_window(df, window_label)
    relationships = compute_lagged_relationships(filtered)

    if not relationships:
        fig = go.Figure()
        fig.update_layout(
            title="Likely influence map",
            template="plotly_white",
            xaxis={"visible": False},
            yaxis={"visible": False},
            annotations=[
                {
                    "text": "Not enough relationship strength yet. Keep logging for stronger pattern estimates.",
                    "showarrow": False,
                    "xref": "paper",
                    "yref": "paper",
                    "x": 0.5,
                    "y": 0.5,
                }
            ],
        )
        return fig, []

    node_names = sorted({edge["source"] for edge in relationships} | {edge["target"] for edge in relationships})
    node_map = {name: idx for idx, name in enumerate(node_names)}

    sources = [node_map[edge["source"]] for edge in relationships]
    targets = [node_map[edge["target"]] for edge in relationships]
    values = [max(edge["weight"], 0.05) for edge in relationships]
    colors = ["rgba(30, 136, 229, 0.55)" if edge["correlation"] > 0 else "rgba(244, 81, 30, 0.55)" for edge in relationships]

    fig = go.Figure(
        data=[
            go.Sankey(
                arrangement="snap",
                node={
                    "pad": 20,
                    "thickness": 18,
                    "line": {"color": "rgba(50,50,50,0.25)", "width": 1},
                    "label": [PRETTY_LABELS.get(name, name) for name in node_names],
                    "color": "rgba(69,90,100,0.25)",
                },
                link={
                    "source": sources,
                    "target": targets,
                    "value": values,
                    "color": colors,
                    "customdata": [edge["description"] for edge in relationships],
                    "hovertemplate": "%{customdata}<extra></extra>",
                },
            )
        ]
    )
    fig.update_layout(
        title=(
            "Likely influence map"
            "<br><sup>Likely influence map based on your recorded patterns, not medical causation.</sup>"
        ),
        template="plotly_white",
        margin={"l": 10, "r": 10, "t": 60, "b": 10},
        height=420,
    )
    return fig, relationships
