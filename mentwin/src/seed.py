"""Seed helpers for demo onboarding and check-in history."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from src.config import settings
from src.db import init_db, session_scope
from src.models import DailyCheckin, User
from src.schemas import DailyCheckinSchema


def _load_seed_file(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _get_or_create_demo_user(session: Session, payload: dict[str, Any]) -> User:
    target_name = payload.get("user", {}).get("name", settings.default_user_name)
    user = session.scalar(select(User).where(User.name == target_name))
    if user is None:
        user = User(
            name=target_name,
            onboarding_json=json.dumps(payload.get("user", {}), ensure_ascii=True),
            consent_accepted=True,
            disclaimer_accepted=True,
        )
        session.add(user)
        session.flush()
    return user


def seed_demo_data(session: Session, reset_existing: bool = False) -> dict[str, Any]:
    """Insert demo user and daily check-ins from data/sample_seed.json."""
    seed_path = settings.data_dir / "sample_seed.json"
    if not seed_path.exists():
        raise FileNotFoundError(f"Missing seed file: {seed_path}")

    payload = _load_seed_file(seed_path)
    user = _get_or_create_demo_user(session, payload)
    if reset_existing:
        session.execute(delete(DailyCheckin).where(DailyCheckin.user_id == user.id))

    upserts = 0
    for row in payload.get("entries", []):
        schema = DailyCheckinSchema(
            checkin_date=date.fromisoformat(row["checkin_date"]),
            mood=row["mood"],
            stress=row["stress"],
            energy=row["energy"],
            sleep_quality=row["sleep_quality"],
            motivation=row["motivation"],
            anxiety=row["anxiety"],
            social_connectedness=row["social_connectedness"],
            focus=row["focus"],
            journal_note=row.get("journal_note"),
            major_factor=row.get("major_factor"),
            conflict_flag=bool(row.get("conflict_flag", False)),
            illness_flag=bool(row.get("illness_flag", False)),
            skipped_meals_flag=bool(row.get("skipped_meals_flag", False)),
            workload_flag=bool(row.get("workload_flag", False)),
            poor_sleep_flag=bool(row.get("poor_sleep_flag", False)),
            low_activity_flag=bool(row.get("low_activity_flag", False)),
        )
        existing = session.scalar(
            select(DailyCheckin).where(
                DailyCheckin.user_id == user.id,
                DailyCheckin.checkin_date == schema.checkin_date,
            )
        )
        if existing is None:
            existing = DailyCheckin(user_id=user.id, checkin_date=schema.checkin_date)
            session.add(existing)

        existing.mood = schema.mood
        existing.stress = schema.stress
        existing.energy = schema.energy
        existing.sleep_quality = schema.sleep_quality
        existing.motivation = schema.motivation
        existing.anxiety = schema.anxiety
        existing.social_connectedness = schema.social_connectedness
        existing.focus = schema.focus
        existing.journal_note = schema.journal_note
        existing.major_factor = schema.major_factor
        existing.conflict_flag = schema.conflict_flag
        existing.illness_flag = schema.illness_flag
        existing.skipped_meals_flag = schema.skipped_meals_flag
        existing.workload_flag = schema.workload_flag
        existing.poor_sleep_flag = schema.poor_sleep_flag
        existing.low_activity_flag = schema.low_activity_flag
        upserts += 1

    if user.onboarding_json is None:
        user.onboarding_json = json.dumps(payload.get("user", {}), ensure_ascii=True)
    user.consent_accepted = True
    user.disclaimer_accepted = True
    return {"user_id": user.id, "rows_loaded": upserts}


if __name__ == "__main__":
    init_db()
    with session_scope() as db:
        result = seed_demo_data(db, reset_existing=False)
        print(f"Seed complete: user_id={result['user_id']}, rows_loaded={result['rows_loaded']}")
