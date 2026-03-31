"""Driftly application entrypoint."""

from __future__ import annotations

import json
from typing import Any

import gradio as gr
from sqlalchemy import select

from src.config import CRISIS_RESOURCES, settings
from src.db import init_db, session_scope
from src.llm import LLMClient
from src.models import User
from src.report_generator import generate_weekly_report
from src.seed import seed_demo_data
from src.ui import chat as chat_ui
from src.ui import dashboard as dashboard_ui

llm_client = LLMClient()


def _ensure_default_user() -> int:
    with session_scope() as session:
        user = session.scalar(select(User).order_by(User.created_at.asc()))
        if user is None:
            user = User(
                name=settings.default_user_name,
                onboarding_json=json.dumps(
                    {
                        "name": settings.default_user_name,
                        "age_range": "25-34",
                        "sleep_schedule_preference": "Mixed",
                        "stressors": [],
                        "goals": ["Build a steady daily reflection routine"],
                    },
                    ensure_ascii=True,
                ),
                consent_accepted=True,
                disclaimer_accepted=True,
            )
            session.add(user)
            session.flush()
        return user.id


def _user_choices() -> list[tuple[str, int]]:
    choices = dashboard_ui.list_users()
    if not choices:
        _ensure_default_user()
        choices = dashboard_ui.list_users()
    return choices


def _refresh_users(active_user_id: int | None) -> tuple[dict[str, Any], int, str]:
    choices = _user_choices()
    ids = [choice[1] for choice in choices]
    selected = active_user_id if active_user_id in ids else ids[0]
    profile = dashboard_ui.get_user_profile_summary(selected)
    return gr.update(choices=choices, value=selected), selected, profile


def _on_user_selected(user_id: int) -> tuple[int, str, list[dict[str, str]]]:
    profile = dashboard_ui.get_user_profile_summary(user_id)
    history = chat_ui.load_chat_history(user_id)
    return user_id, profile, history


def _save_onboarding(
    current_user_id: int | None,
    name: str,
    age_range: str,
    sleep_schedule_preference: str,
    stressors: str,
    goals: str,
    consent_accepted: bool,
    disclaimer_accepted: bool,
) -> tuple[str, dict[str, Any], int, str]:
    message, user_id = dashboard_ui.upsert_onboarding(
        current_user_id=current_user_id,
        name=name,
        age_range=age_range,
        sleep_schedule_preference=sleep_schedule_preference,
        stressors_text=stressors,
        goals_text=goals,
        consent_accepted=consent_accepted,
        disclaimer_accepted=disclaimer_accepted,
    )
    choices = _user_choices()
    profile = dashboard_ui.get_user_profile_summary(user_id)
    return message, gr.update(choices=choices, value=user_id), user_id, profile


def _seed_demo() -> tuple[str, dict[str, Any], int, str]:
    with session_scope() as session:
        seeded = seed_demo_data(session, reset_existing=True)
    user_id = int(seeded["user_id"])
    profile = dashboard_ui.get_user_profile_summary(user_id)
    choices = _user_choices()
    status = f"Demo data loaded: **{seeded['rows_loaded']}** check-ins."
    return status, gr.update(choices=choices, value=user_id), user_id, profile


def _submit_checkin(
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
    sensitivity: float,
) -> str:
    return dashboard_ui.submit_daily_checkin(
        user_id=user_id,
        checkin_date=checkin_date,
        mood=mood,
        stress=stress,
        energy=energy,
        sleep_quality=sleep_quality,
        motivation=motivation,
        anxiety=anxiety,
        social_connectedness=social_connectedness,
        focus=focus,
        journal_note=journal_note,
        major_factor=major_factor,
        conflict_flag=conflict_flag,
        illness_flag=illness_flag,
        skipped_meals_flag=skipped_meals_flag,
        workload_flag=workload_flag,
        poor_sleep_flag=poor_sleep_flag,
        low_activity_flag=low_activity_flag,
        sensitivity=sensitivity,
    )


def _load_dashboard(user_id: int, window_label: str, sensitivity: float):
    return dashboard_ui.load_dashboard(user_id, window_label, sensitivity)


def _generate_report(user_id: int) -> tuple[str, str, str]:
    if not user_id:
        return "Select a user first.", "{}", "No export generated."
    with session_scope() as session:
        result = generate_weekly_report(session, user_id, llm_client=llm_client)
    status = "No files exported."
    if result.get("markdown_path"):
        status = f"Exported to:\n- `{result['markdown_path']}`\n- `{result['json_path']}`"
    return result["markdown"], result["json"], status


def _build_app() -> gr.Blocks:
    init_db()
    initial_user_id = _ensure_default_user()
    choices = _user_choices()
    initial_profile = dashboard_ui.get_user_profile_summary(initial_user_id)

    with gr.Blocks(title="Driftly - Behavioral Health Twin") as app:
        user_state = gr.State(initial_user_id)

        gr.Markdown(
            "# Driftly\n"
            "Behavioral wellness tracking for self-reflection. "
            "Driftly is **not** a doctor, therapist, or diagnostic system."
        )
        gr.Markdown(
            f"**Safety:** {settings.crisis_message}\n\n"
            "If you may be in immediate danger, contact local emergency services now."
        )

        with gr.Tab("Home / Onboarding"):
            with gr.Row():
                user_dropdown = gr.Dropdown(
                    label="Active profile",
                    choices=choices,
                    value=initial_user_id,
                )
                refresh_users_btn = gr.Button("Refresh Profiles")
                load_demo_btn = gr.Button("Load Demo Data")
            profile_md = gr.Markdown(initial_profile)
            onboarding_status = gr.Markdown("")

            with gr.Row():
                name = gr.Textbox(label="Name", value=settings.default_user_name)
                age_range = gr.Dropdown(
                    label="Age range",
                    choices=["18-24", "25-34", "35-44", "45-54", "55+"],
                    value="25-34",
                )
                sleep_schedule = gr.Dropdown(
                    label="Sleep schedule preference",
                    choices=["Early", "Late", "Mixed", "Shift-based"],
                    value="Mixed",
                )

            stressors = gr.Textbox(
                label="Current stressors (comma-separated)",
                placeholder="Workload, caregiving, finances",
            )
            goals = gr.Textbox(
                label="Wellness goals (comma-separated)",
                placeholder="Better sleep consistency, more social reconnection",
            )
            with gr.Row():
                consent_accepted = gr.Checkbox(label="I consent to local data storage for this wellness app.", value=True)
                disclaimer_accepted = gr.Checkbox(
                    label="I understand this app is not a medical or therapy service.",
                    value=True,
                )
            save_onboarding_btn = gr.Button("Save Onboarding")

        with gr.Tab("Daily Check-in"):
            gr.Markdown("Daily check-in target time: under 2 minutes.")
            checkin_status = gr.Markdown("")
            with gr.Row():
                checkin_date = gr.DateTime(label="Check-in date", value=None)
                sensitivity = gr.Slider(
                    label="Alert sensitivity",
                    minimum=0.8,
                    maximum=1.2,
                    step=0.05,
                    value=1.0,
                )
            with gr.Row():
                mood = gr.Slider(label="Mood", minimum=1, maximum=10, step=1, value=6)
                stress = gr.Slider(label="Stress", minimum=1, maximum=10, step=1, value=5)
                energy = gr.Slider(label="Energy", minimum=1, maximum=10, step=1, value=6)
                sleep_quality = gr.Slider(label="Sleep quality", minimum=1, maximum=10, step=1, value=6)
            with gr.Row():
                motivation = gr.Slider(label="Motivation", minimum=1, maximum=10, step=1, value=6)
                anxiety = gr.Slider(label="Anxiety", minimum=1, maximum=10, step=1, value=4)
                social_connectedness = gr.Slider(label="Social connectedness", minimum=1, maximum=10, step=1, value=6)
                focus = gr.Slider(label="Focus", minimum=1, maximum=10, step=1, value=6)
            journal_note = gr.Textbox(label="Optional journal note", lines=3)
            major_factor = gr.Textbox(label="Optional: what affected you most today?", lines=2)
            with gr.Row():
                conflict_flag = gr.Checkbox(label="Conflict")
                illness_flag = gr.Checkbox(label="Illness")
                skipped_meals_flag = gr.Checkbox(label="Skipped meals")
                workload_flag = gr.Checkbox(label="Heavy workload")
                poor_sleep_flag = gr.Checkbox(label="Poor sleep")
                low_activity_flag = gr.Checkbox(label="Low activity")
            submit_checkin_btn = gr.Button("Save Daily Check-in")

        with gr.Tab("Dashboard"):
            with gr.Row():
                window_label = gr.Dropdown(
                    label="Time window",
                    choices=["7 days", "30 days", "All time"],
                    value="30 days",
                )
                refresh_dashboard_btn = gr.Button("Refresh Dashboard")
            dashboard_summary = gr.Markdown("")
            risk_html = gr.HTML("")
            streaks_md = gr.Markdown("")
            trends_plot = gr.Plot(label="Trend chart")
            influence_plot = gr.Plot(label="Likely influence map")
            insights_md = gr.Markdown("")

        with gr.Tab("Chat Assistant"):
            gr.Markdown(
                "Driftly chat is reflective and non-diagnostic. "
                "If safety-risk language appears, Driftly will switch to crisis guidance."
            )
            safety_banner = gr.Markdown("")
            chatbox = gr.Chatbot(label="Driftly Assistant", height=380)
            with gr.Row():
                chat_input = gr.Textbox(label="Message", placeholder="Share a reflection or ask about recent trends.")
                send_btn = gr.Button("Send")
            with gr.Row():
                proactive_btn = gr.Button("Suggest Follow-up Question")
                load_history_btn = gr.Button("Load Saved Chat")

        with gr.Tab("Weekly Report"):
            generate_report_btn = gr.Button("Generate Weekly Report")
            report_status = gr.Markdown("")
            weekly_md = gr.Markdown("")
            weekly_json = gr.Code(label="Weekly report JSON", language="json")

        with gr.Tab("Settings / Safety / Export"):
            regional_resources = CRISIS_RESOURCES.get(settings.app_region) or CRISIS_RESOURCES.get("GLOBAL", [])
            resources_md = "\n".join(f"- {item}" for item in regional_resources) if regional_resources else "- Not configured"
            gr.Markdown(
                "### Safety Guardrails\n"
                "- Driftly is not a doctor, therapist, or emergency service.\n"
                "- It uses non-clinical pattern estimates and uncertainty-aware language.\n"
                "- Crisis language triggers immediate safety-first messaging.\n"
                "- Assistant output passes post-generation policy checks before display.\n"
                "- Chat interactions are rate-limited to reduce misuse and overload."
            )
            gr.Markdown(
                f"### Crisis Message (Configurable)\n{settings.crisis_message}\n\n"
                f"### Region\n`{settings.app_region}`\n\n"
                f"### Regional Crisis Resources\n{resources_md}"
            )
            export_btn = gr.Button("Export Check-ins CSV")
            export_status = gr.Markdown("")

        refresh_users_btn.click(
            _refresh_users,
            inputs=[user_state],
            outputs=[user_dropdown, user_state, profile_md],
        )
        user_dropdown.change(
            _on_user_selected,
            inputs=[user_dropdown],
            outputs=[user_state, profile_md, chatbox],
        )
        save_onboarding_btn.click(
            _save_onboarding,
            inputs=[
                user_state,
                name,
                age_range,
                sleep_schedule,
                stressors,
                goals,
                consent_accepted,
                disclaimer_accepted,
            ],
            outputs=[onboarding_status, user_dropdown, user_state, profile_md],
        )
        load_demo_btn.click(
            _seed_demo,
            inputs=[],
            outputs=[onboarding_status, user_dropdown, user_state, profile_md],
        )

        submit_checkin_btn.click(
            _submit_checkin,
            inputs=[
                user_state,
                checkin_date,
                mood,
                stress,
                energy,
                sleep_quality,
                motivation,
                anxiety,
                social_connectedness,
                focus,
                journal_note,
                major_factor,
                conflict_flag,
                illness_flag,
                skipped_meals_flag,
                workload_flag,
                poor_sleep_flag,
                low_activity_flag,
                sensitivity,
            ],
            outputs=[checkin_status],
        )

        refresh_dashboard_btn.click(
            _load_dashboard,
            inputs=[user_state, window_label, sensitivity],
            outputs=[dashboard_summary, risk_html, streaks_md, trends_plot, influence_plot, insights_md],
        )

        send_btn.click(
            chat_ui.send_chat_message,
            inputs=[user_state, chat_input, chatbox, sensitivity],
            outputs=[chat_input, chatbox, safety_banner],
        )
        chat_input.submit(
            chat_ui.send_chat_message,
            inputs=[user_state, chat_input, chatbox, sensitivity],
            outputs=[chat_input, chatbox, safety_banner],
        )
        proactive_btn.click(
            chat_ui.generate_adaptive_prompt,
            inputs=[user_state, chatbox, sensitivity],
            outputs=[chatbox, safety_banner],
        )
        load_history_btn.click(
            chat_ui.load_chat_history,
            inputs=[user_state],
            outputs=[chatbox],
        )

        generate_report_btn.click(
            _generate_report,
            inputs=[user_state],
            outputs=[weekly_md, weekly_json, report_status],
        )
        export_btn.click(
            dashboard_ui.export_checkins_csv,
            inputs=[user_state],
            outputs=[export_status],
        )

        app.load(
            _load_dashboard,
            inputs=[user_state, window_label, sensitivity],
            outputs=[dashboard_summary, risk_html, streaks_md, trends_plot, influence_plot, insights_md],
        )

    return app


if __name__ == "__main__":
    demo = _build_app()
    demo.launch(theme=gr.themes.Soft())
