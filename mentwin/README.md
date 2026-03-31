# Driftly - Behavioral Health Twin (MVP)

Driftly is a local-first behavioral wellness monitoring app for self-reflection.  
It helps users log daily signals, observe trends, and view transparent pattern warnings.

Driftly is **not** a diagnostic tool, **not** therapy, and **not** emergency support.

## Product overview

- Fast daily check-ins (target under 2 minutes)
- Longitudinal signal tracking for mood, stress, energy, sleep, motivation, anxiety, social connectedness, and focus
- Personalized baseline and deviation tracking
- Explainable trend summaries and streak indicators
- Transparent heuristic risk flagging (low/medium/high concern)
- Likely influence graph based on lagged correlations (explicitly non-causal)
- Adaptive chatbot with deterministic logic + optional OpenAI or local Ollama phrasing
- Safety layer with crisis-language detection and escalation messaging
- Weekly report generation and export (Markdown + JSON)
- Operational guardrails: response policy checks, input limits, rate limiting, and safety telemetry logging

## Architecture

Top-level flow:

1. Gradio UI (`app.py`) handles onboarding, check-ins, dashboard, chat, reports, and settings.
2. SQLite + SQLAlchemy persist behavioral records and logs.
3. Analytics engine computes baseline, rolling means, streaks, slopes, and week-over-week changes.
4. Risk engine converts sustained patterns into transparent concern scores.
5. Chatbot uses deterministic adaptive logic first, then optional LLM refinement (OpenAI or local Ollama).
6. Safety layer overrides normal flow if crisis language appears.

Core modules live in `src/`:

- `config.py`: env loading + constants
- `db.py`: SQLAlchemy engine/session
- `models.py`: ORM tables
- `schemas.py`: Pydantic models
- `prompts.py`: prompt templates
- `llm.py`: provider-routed LLM wrapper (OpenAI/Ollama)
- `analytics.py`: trend + baseline calculations
- `risk_engine.py`: explainable scoring
- `influence_map.py`: likely influence map
- `chatbot.py`: adaptive conversation logic
- `safety.py`: crisis detection + safety text
- `report_generator.py`: weekly reports + export
- `seed.py`: demo user + sample check-ins
- `ui/`: dashboard/chat rendering helpers

## Installation

1. Ensure Python 3.11+ is installed.
2. Create and activate a virtual environment.
3. Install dependencies:

```bash
pip install -r requirements.txt
```

## Environment setup

1. Copy `.env.example` to `.env`.
2. Fill values as needed:

```env
LLM_PROVIDER=openai
OPENAI_API_KEY=
OPENAI_MODEL=gpt-4.1-mini
OLLAMA_BASE_URL=http://127.0.0.1:11434
OLLAMA_MODEL=qwen2.5:3b-instruct
LLM_TIMEOUT_SEC=45
APP_ENV=local
DATABASE_URL=sqlite:///behavioral_twin.db
APP_REGION=US
CHAT_MAX_CHARS=1200
JOURNAL_MAX_CHARS=1200
CHAT_RATE_LIMIT_PER_MIN=20
PROACTIVE_RATE_LIMIT_PER_MIN=8
ASSISTANT_MAX_CHARS=900
CRISIS_MESSAGE=...
CRISIS_RESOURCES_JSON=...
DEFAULT_USER_NAME=Demo User
```

Choose one mode:

- OpenAI mode: set `LLM_PROVIDER=openai` and provide `OPENAI_API_KEY`.
- Local mode (recommended for fully local LLM): set `LLM_PROVIDER=ollama` and run Ollama locally.
- No LLM mode: keep provider as `openai` without key (deterministic fallback still works).

### Local open-source model with Ollama

1. Install [Ollama](https://ollama.com/).
2. Pull a small model (good starting point for lower VRAM):
   - `ollama pull qwen2.5:3b-instruct`
3. In `.env`, set:

```env
LLM_PROVIDER=ollama
OLLAMA_MODEL=qwen2.5:3b-instruct
OLLAMA_BASE_URL=http://127.0.0.1:11434
```

4. Start Driftly with `python app.py`.

Note: Driftly’s core trend/risk decisions are deterministic Python logic; the LLM is used for response phrasing and reflective summarization.

## Seed demo data

Load sample data from the UI:

- Open the **Home / Onboarding** tab
- Click **Load Demo Data**

Or seed by script:

```bash
python -m src.seed
```

## Run the app

```bash
python app.py
```

Then open the local Gradio URL in your browser.

## Screenshots (placeholder)

- Onboarding tab screenshot
- Daily check-in tab screenshot
- Dashboard (trends + influence map) screenshot
- Chat assistant screenshot
- Weekly report screenshot

## Data model

SQLite tables:

- `users`
- `daily_checkins`
- `chat_logs`
- `risk_flags`
- `weekly_reports`
- `safety_events`

## Hardening upgrades included

1. Multi-layer crisis detector with severity/confidence scoring and plan/immediacy cues.
2. Assistant post-generation guardrails that block diagnosis/certainty/dependency language.
3. Chat input sanitization and character limits for user and journal text.
4. Sliding-window rate limits for chat and proactive prompt actions.
5. Structured `safety_events` telemetry logging for crisis detections, rewrites, and rate-limit hits.

## Safety disclaimer

- Driftly does not provide diagnosis or treatment.
- Driftly cannot provide emergency help.
- Crisis-like language triggers a safety-first response and logs an escalation event.
- Users should contact local emergency services, crisis hotlines, or qualified professionals when urgent support is needed.

## Limitations

- Heuristic scoring is approximate and not clinical.
- Influence map uses lagged correlations and does not infer medical causation.
- Single-instance local app; no authentication hardening for production deployment.
- NLP safety detector is keyword/rule-based and may have false positives/negatives.

## Next roadmap

1. Add full unit and integration test suite.
2. Add configurable local multi-profile experience with role-based access.
3. Add better journaling NLP summaries and trend uncertainty quantification.
4. Add configurable regional crisis resource bundles.
5. Add stronger offline-first packaging and optional encrypted local storage.
