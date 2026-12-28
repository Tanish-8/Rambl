"""Explicit test fixture helpers for creating sample spaces (DB init starts empty)."""

from __future__ import annotations

from pathlib import Path

from backend import db
from backend.schemas import ProfileCreateRequest


def seed_sample_profiles(db_path: Path) -> None:
    """Explicitly create 'student' and 'jewellery' spaces for tests that assume them."""
    db.init_db(db_path)
    if db.get_profile(db_path, "student") is None:
        db.create_profile(
            db_path,
            ProfileCreateRequest(
                id="student",
                name="B.Tech Student",
                kind="student",
                language_mix="te-en",
                script="native",
            ),
        )
    if db.get_profile(db_path, "jewellery") is None:
        db.create_profile(
            db_path,
            ProfileCreateRequest(
                id="jewellery",
                name="Jewellery Business",
                kind="business",
                business_name="Jewellery Business",
                business_type="jewellery",
                language_mix="te-en",
                script="native",
            ),
        )
