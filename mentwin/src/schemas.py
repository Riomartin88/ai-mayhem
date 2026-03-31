"""Pydantic schemas for request/response and internal contracts."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from pydantic import BaseModel, Field, field_validator


class OnboardingSchema(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    age_range: str
    sleep_schedule_preference: str
    stressors: list[str] = Field(default_factory=list)
    goals: list[str] = Field(default_factory=list)
    consent_accepted: bool
    disclaimer_accepted: bool


class DailyCheckinSchema(BaseModel):
    checkin_date: date
    mood: int = Field(ge=1, le=10)
    stress: int = Field(ge=1, le=10)
    energy: int = Field(ge=1, le=10)
    sleep_quality: int = Field(ge=1, le=10)
    motivation: int = Field(ge=1, le=10)
    anxiety: int = Field(ge=1, le=10)
    social_connectedness: int = Field(ge=1, le=10)
    focus: int = Field(ge=1, le=10)
    journal_note: str | None = None
    major_factor: str | None = None
    conflict_flag: bool = False
    illness_flag: bool = False
    skipped_meals_flag: bool = False
    workload_flag: bool = False
    poor_sleep_flag: bool = False
    low_activity_flag: bool = False

    @field_validator("journal_note", "major_factor")
    @classmethod
    def _trim_optional_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        clean = value.strip()
        return clean if clean else None


class BaselineMetric(BaseModel):
    mean: float
    std: float


class RiskAssessment(BaseModel):
    level: str
    score: float
    triggers: list[str]
    rationale: list[str]
    explanation: str
    confidence: float
    escalation_triggered: bool = False


class TrendSummary(BaseModel):
    summary_lines: list[str]
    top_improving: list[dict[str, Any]]
    top_deteriorating: list[dict[str, Any]]
    streaks: dict[str, int]


class SafetyResult(BaseModel):
    detected: bool
    matched_terms: list[str] = Field(default_factory=list)
    severity: str = "none"
    confidence: float = 0.0
    triggers: list[str] = Field(default_factory=list)
    escalation_recommended: bool = False
    response: str = ""


class ChatResponse(BaseModel):
    assistant_message: str
    safety_flag: bool = False
    suggested_followup: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class WeeklyReportPayload(BaseModel):
    week_start: date
    week_end: date
    generated_at: datetime
    top_changes: list[dict[str, Any]]
    recurring_patterns: list[str]
    improved: list[str]
    worsened: list[str]
    reflection_prompts: list[str]
    support_guidance: str
    risk_snapshot: RiskAssessment
