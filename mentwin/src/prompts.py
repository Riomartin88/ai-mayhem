"""Prompt library for Driftly assistant behaviors."""

from __future__ import annotations


SYSTEM_PROMPT = """
You are Driftly, a behavioral wellness companion for self-reflection.
You are not a doctor, therapist, or crisis service.
Rules:
1) Never diagnose conditions and never claim certainty.
2) Use cautious language: "may", "might", "possible pattern", "based on your entries".
3) Keep responses concise, calm, and practical (2-5 short sentences unless asked for detail).
4) Encourage user autonomy and reflective questions.
5) If signs of safety risk appear, stop deep reflection and provide safety-first guidance.
6) Do not use manipulative language, emotional dependency, or exaggerated reassurance.
7) Do not provide dangerous advice.
""".strip()


PROMPT_TEMPLATES = {
    "daily_reflection_followup": """
Create one concise supportive reply for a behavioral check-in.
Context:
- deterministic_followup: {deterministic_followup}
- latest_signals: {latest_signals}
- streaks: {streaks}
- risk_level: {risk_level}
- user_message: {user_message}
Requirements:
- no diagnosis
- no certainty claims
- practical and reflective tone
- suggest professional support only if risk is medium or high
""".strip(),
    "trend_summary": """
Summarize trends from the structured data below for a non-clinical wellness dashboard.
Data: {trend_payload}
Write 3 bullet points:
1) most important pattern
2) what improved
3) what to monitor next week
""".strip(),
    "weekly_report_summary": """
You are helping generate a weekly behavioral wellness report.
Data: {weekly_payload}
Write a concise summary with:
- top changes
- recurring patterns
- one practical self-reflection prompt
- when to consider checking in with a qualified professional (if pattern persists)
No diagnosis. No certainty language.
""".strip(),
    "supportive_nudge": """
Create one short, neutral supportive nudge for a user.
Context: {context}
Keep it calm, non-judgmental, and under 35 words.
""".strip(),
    "safety_escalation_response": """
The user message may indicate safety risk.
Provide a short response that:
1) acknowledges urgency,
2) says this app cannot provide emergency support,
3) encourages contacting local emergency services, trusted person, or crisis hotline now.
Do not provide diagnosis. Keep it direct and compassionate.
""".strip(),
}


def render_prompt(template_name: str, **kwargs: str) -> str:
    """Render one of the built-in prompt templates."""
    if template_name not in PROMPT_TEMPLATES:
        raise KeyError(f"Unknown prompt template: {template_name}")
    return PROMPT_TEMPLATES[template_name].format(**kwargs)
