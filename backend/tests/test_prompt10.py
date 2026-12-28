"""Mocked tests for Prompt 10: Long-term Goals extraction, target_date, CRUD, and briefing."""

from __future__ import annotations

import base64
import json
import sqlite3
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
from fastapi.testclient import TestClient

from backend import db
from backend.config import Settings
from backend.data_fetchers import BriefingDataFetcher
from backend.main import create_app
from backend.sarvam_service import PRISM_MODEL, SarvamPipeline
from backend.tests.fixtures import seed_sample_profiles
from backend.time_utils import IST, compute_goal_days_left, resolve_goal_target_date

FAKE_WAV_B64 = base64.b64encode(b"RIFF\x24\x00\x00\x00WAVEfmt ").decode("ascii")


def _chat_response(content: str | None) -> Any:
    return SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=content))],
        usage=SimpleNamespace(prompt_tokens=45, completion_tokens=30, total_tokens=75),
    )


def _tts_response(audio_b64: str = FAKE_WAV_B64) -> Any:
    return SimpleNamespace(audios=[audio_b64], request_id="req-p10", warnings=None)


def _prism_response(choice: str, prob: float = 0.93) -> Any:
    return SimpleNamespace(
        model=PRISM_MODEL,
        answers={"intent": SimpleNamespace(choice=choice, probabilities={choice: prob})},
    )


class ScriptedSarvamClient:
    """Async Sarvam mock for Prompt 10 goal tests."""

    def __init__(
        self,
        *,
        chat_outcomes: list[Any] | None = None,
        prism_outcomes: list[Any] | None = None,
    ) -> None:
        self._chat_outcomes = list(chat_outcomes or [])
        self._prism_outcomes = list(prism_outcomes or [])
        self.chat_calls: list[dict[str, Any]] = []
        self.prism_calls: list[dict[str, Any]] = []
        self.speech_to_text = SimpleNamespace(transcribe=self._transcribe)
        self.chat = SimpleNamespace(completions=self._completions)
        self.text_to_speech = SimpleNamespace(convert=self._convert)
        self.decisions = SimpleNamespace(create=self._decisions_create)

    async def _transcribe(self, **_kwargs: Any) -> Any:
        return SimpleNamespace(
            transcript="Buy a BMW M4 Competition by the end of the year",
            language_code="en-IN",
        )

    async def _completions(self, **kwargs: Any) -> Any:
        self.chat_calls.append(kwargs)
        if not self._chat_outcomes:
            return _chat_response(json.dumps({"tasks": [], "goals": []}))
        return self._chat_outcomes.pop(0)

    async def _convert(self, **_kwargs: Any) -> Any:
        return _tts_response()

    async def _decisions_create(self, **kwargs: Any) -> Any:
        self.prism_calls.append(kwargs)
        if self._prism_outcomes:
            return self._prism_outcomes.pop(0)
        return _prism_response("other", 0.50)


def _mock_fetcher() -> BriefingDataFetcher:
    def _handler(request: httpx.Request) -> httpx.Response:
        if "hn.algolia.com" in str(request.url):
            return httpx.Response(
                200,
                json={
                    "hits": [
                        {
                            "objectID": "hn-101",
                            "title": "Open-weights reasoning model release",
                            "points": 210,
                            "created_at_i": 1798440000,
                            "url": "https://example.org/model",
                        }
                    ]
                },
            )
        return httpx.Response(200, json={"hits": []})

    transport = httpx.MockTransport(_handler)
    return BriefingDataFetcher(http_client=httpx.AsyncClient(transport=transport))


def _build_client(tmp_path: Path, fake: ScriptedSarvamClient) -> TestClient:
    settings = Settings(
        sarvam_api_key="test-key-not-real",
        sarvam_tts_model_raw=None,
        sarvam_tts_speaker=None,
        db_path=tmp_path / "rambl_p10.db",
        rate_limit="200/minute",
    )
    pipeline = SarvamPipeline(settings, client=fake)
    seed_sample_profiles(settings.db_path)
    app = create_app(settings=settings, pipeline=pipeline, fetcher=_mock_fetcher())
    return TestClient(app)


def test_goal_target_date_resolution_and_days_left() -> None:
    """Deterministic target_date resolution: end of year -> Dec 31 of next occurrence year."""
    mid_year = datetime(2026, 6, 15, 10, 0, tzinfo=IST)
    dec_28 = datetime(2026, 12, 28, 16, 0, tzinfo=IST)
    dec_31 = datetime(2026, 12, 31, 9, 0, tzinfo=IST)

    # End of year before Dec 31 -> Dec 31 of that year
    assert resolve_goal_target_date("by the end of the year", reference_now=mid_year) == (
        "2026-12-31"
    )
    assert resolve_goal_target_date("end of year", reference_now=dec_28) == "2026-12-31"
    assert compute_goal_days_left("2026-12-31", reference_now=dec_28) == 3

    # End of year ON Dec 31 -> rolls to Dec 31 of next occurrence year (2027)
    assert resolve_goal_target_date("by end of the year", reference_now=dec_31) == "2027-12-31"
    assert compute_goal_days_left("2027-12-31", reference_now=dec_31) == 365

    # Next year / relative months / explicit month+year
    assert resolve_goal_target_date("next year", reference_now=dec_28) == "2027-12-31"
    assert resolve_goal_target_date("in 6 months", reference_now=dec_28) == "2027-06-28"
    assert resolve_goal_target_date("by June 2027", reference_now=dec_28) == "2027-06-30"

    # Vague horizons never invent a date
    assert resolve_goal_target_date("someday", reference_now=dec_28) is None
    assert resolve_goal_target_date("before placements", reference_now=dec_28) is None
    assert compute_goal_days_left(None, reference_now=dec_28) is None


def test_goal_extraction_end_of_year_tomorrow_task_mixed_and_safety_guard(tmp_path: Path) -> None:
    """Long-horizon goes to Goals; near-term/ambiguous stays Tasks; mixed yields both."""
    fake = ScriptedSarvamClient(
        prism_outcomes=[
            _prism_response("goal", 0.94),
            _prism_response("goal", 0.91),
            _prism_response("task", 0.92),
            _prism_response("task", 0.88),
            _prism_response("other", 0.50),
            _prism_response("mixed", 0.90),
        ],
        chat_outcomes=[
            # 1. Explicit goal extracted by LLM
            _chat_response(
                json.dumps(
                    {
                        "tasks": [],
                        "goals": [
                            {
                                "title": "Buy a BMW M4 Competition",
                                "target_hint": "end of the year",
                                "target_date": None,
                                "note": "",
                            }
                        ],
                    }
                )
            ),
            # 2. Regression guard: LLM mistakenly puts an end-of-year goal in tasks[when=today]
            _chat_response(
                json.dumps(
                    [
                        {
                            "title": "Save 5 lakh emergency fund",
                            "when": "today",
                            "due_hint": "by the end of the year",
                            "priority": "normal",
                            "reminder_at": None,
                        }
                    ]
                )
            ),
            # 3. Near-term dated item ("repu morning referee ki mail") -> task only
            _chat_response(
                json.dumps(
                    {
                        "tasks": [
                            {
                                "title": "Mail referee",
                                "when": "tomorrow",
                                "due_hint": "morning",
                                "priority": "normal",
                                "reminder_at": None,
                            }
                        ],
                        "goals": [],
                    }
                )
            ),
            # 4. Today task ("ivvala gym ki vellali") -> task only
            _chat_response(
                json.dumps(
                    {
                        "tasks": [
                            {
                                "title": "Go to gym",
                                "when": "today",
                                "due_hint": "",
                                "priority": "normal",
                                "reminder_at": None,
                            }
                        ],
                        "goals": [],
                    }
                )
            ),
            # 5. Ambiguous item ("clean my desk") -> task (safer), NOT goal
            _chat_response(
                json.dumps(
                    {
                        "tasks": [
                            {
                                "title": "Clean my desk",
                                "when": "later",
                                "due_hint": "",
                                "priority": "normal",
                                "reminder_at": None,
                            }
                        ],
                        "goals": [],
                    }
                )
            ),
            # 6. Mixed rambl -> 1 task + 1 goal
            _chat_response(
                json.dumps(
                    {
                        "tasks": [
                            {
                                "title": "Finish OS lab assignment",
                                "when": "today",
                                "due_hint": "evening",
                                "priority": "high",
                                "reminder_at": None,
                            }
                        ],
                        "goals": [
                            {
                                "title": "Crack FAANG internship",
                                "target_hint": "before placements",
                                "target_date": None,
                                "note": "",
                            }
                        ],
                    }
                )
            ),
        ],
    )

    with _build_client(tmp_path, fake) as client:
        # 1. BMW M4 goal -> Goals, NOT Today
        r1 = client.post(
            "/api/text-tasks",
            json={
                "text": "Buy a BMW M4 Competition by the end of the year",
                "profile_id": "student",
            },
        )
        assert r1.status_code == 200
        b1 = r1.json()
        assert b1["tasks"] == []
        assert len(b1["goals"]) == 1
        assert b1["goals"][0]["title"] == "Buy a BMW M4 Competition"
        assert b1["goals"][0]["target_hint"] == "end of the year"
        assert b1["goals"][0]["target_date"] is not None
        assert b1["goals"][0]["target_date"].endswith("-12-31")
        assert b1["detected_intent"] == "goal"
        assert b1["intent_label"] == "goal"
        assert "goal" in b1["confirmation_text"].lower()

        # 2. Safety guard catches misplaced end-of-year task -> promoted to goal
        r2 = client.post(
            "/api/text-tasks",
            json={
                "text": "Save 5 lakh emergency fund by the end of the year",
                "profile_id": "student",
            },
        )
        assert r2.status_code == 200
        assert r2.json()["tasks"] == []
        assert len(r2.json()["goals"]) == 1
        assert r2.json()["goals"][0]["target_date"].endswith("-12-31")

        # 3. Tomorrow mail -> task only
        r3 = client.post(
            "/api/text-tasks",
            json={"text": "repu morning referee ki mail cheyyali", "profile_id": "student"},
        )
        assert r3.status_code == 200
        assert len(r3.json()["tasks"]) == 1
        assert r3.json()["tasks"][0]["when"] == "tomorrow"
        assert r3.json()["goals"] == []

        # 4. Today gym -> Today task only
        r4 = client.post(
            "/api/text-tasks",
            json={"text": "ivvala gym ki vellali", "profile_id": "student"},
        )
        assert r4.status_code == 200
        assert len(r4.json()["tasks"]) == 1
        assert r4.json()["tasks"][0]["when"] == "today"
        assert r4.json()["goals"] == []

        # 5. Ambiguous -> stays task
        r5 = client.post(
            "/api/text-tasks",
            json={"text": "clean my desk", "profile_id": "student"},
        )
        assert r5.status_code == 200
        assert len(r5.json()["tasks"]) == 1
        assert r5.json()["goals"] == []

        # 6. Mixed rambl -> both task + goal
        r6 = client.post(
            "/api/text-tasks",
            json={
                "text": "ivvala OS lab assignment finish cheyyali, before placements crack FAANG",
                "profile_id": "student",
            },
        )
        assert r6.status_code == 200
        b6 = r6.json()
        assert len(b6["tasks"]) == 1
        assert len(b6["goals"]) == 1
        assert b6["goals"][0]["target_hint"] == "before placements"
        assert b6["goals"][0]["target_date"] is None
        assert b6["intent_label"] == "goal + task"

        # Verify Prism criteria included 'goal'
        assert "goal" in fake.prism_calls[0]["questions"]["intent"]["criteria"]


def test_goals_crud_migration_and_cross_space_isolation(tmp_path: Path) -> None:
    """Goals CRUD (create/list/patch/delete), migration safety, and strict space isolation."""
    # Verify migration on a DB created without a goals table preserves existing tasks
    legacy_db = tmp_path / "legacy.db"
    seed_sample_profiles(legacy_db)
    with sqlite3.connect(str(legacy_db)) as conn:
        conn.execute(
            """
            INSERT INTO tasks (title, when_bucket, due_hint, priority, done, created_at, profile_id)
            VALUES ('Keep existing task', 'today', '', 'normal', 0, '2026-12-28T09:00:00+00:00',
                    'student')
            """
        )
        conn.execute("DROP TABLE goals")
        conn.commit()
    db.init_db(legacy_db)
    assert len(db.list_tasks(legacy_db, "student")) == 1
    assert db.list_goals(legacy_db, "student") == []

    fake = ScriptedSarvamClient()
    with _build_client(tmp_path / "api", fake) as client:
        # Create goals in two different spaces
        g_student = client.post(
            "/api/goals",
            json={
                "profile_id": "student",
                "title": "Buy a BMW M4 Competition",
                "target_hint": "end of the year",
                "note": "Start saving from internships",
            },
        )
        assert g_student.status_code == 201
        gid = g_student.json()["id"]
        assert g_student.json()["status"] == "active"
        assert g_student.json()["target_date"].endswith("-12-31")
        assert g_student.json()["days_left"] is not None

        g_biz = client.post(
            "/api/goals",
            json={
                "profile_id": "jewellery",
                "title": "Open second showroom",
                "target_hint": "next year",
            },
        )
        assert g_biz.status_code == 201

        # Cross-space isolation
        student_goals = client.get("/api/goals?profile_id=student").json()["goals"]
        biz_goals = client.get("/api/goals?profile_id=jewellery").json()["goals"]
        assert [g["title"] for g in student_goals] == ["Buy a BMW M4 Competition"]
        assert [g["title"] for g in biz_goals] == ["Open second showroom"]

        # Status transitions: active -> achieved -> dropped -> active
        p1 = client.patch(f"/api/goals/{gid}", json={"status": "achieved"})
        assert p1.status_code == 200
        assert p1.json()["status"] == "achieved"

        p2 = client.patch(f"/api/goals/{gid}", json={"status": "dropped"})
        assert p2.status_code == 200
        assert p2.json()["status"] == "dropped"

        p3 = client.patch(f"/api/goals/{gid}", json={"status": "active"})
        assert p3.status_code == 200
        assert p3.json()["status"] == "active"

        # Deleting a profile with goals without force=true is blocked (409)
        custom = client.post(
            "/api/profiles",
            json={"id": "goal-space", "name": "Goal Space", "kind": "student"},
        )
        assert custom.status_code == 201
        client.post(
            "/api/goals",
            json={"profile_id": "goal-space", "title": "Run a marathon", "target_hint": "someday"},
        )
        assert client.delete("/api/profiles/goal-space").status_code == 409
        assert client.delete("/api/profiles/goal-space?force=true").status_code == 200

        # Delete goal + 404 on unknown
        assert client.delete(f"/api/goals/{gid}").status_code == 200
        assert client.delete(f"/api/goals/{gid}").status_code == 404
        assert client.get("/api/goals?profile_id=student").json()["goals"] == []


def test_briefing_and_digest_mention_active_goals_without_invented_percent(tmp_path: Path) -> None:
    """Morning briefing and Speak my day mention active goals count + nearest target, no %."""
    fake = ScriptedSarvamClient(
        chat_outcomes=[
            # 1. Briefing LLM tries to invent a fake "50% progress" -> number guard falls back!
            _chat_response(
                "Good morning! You have 1 goal: BMW M4 Competition at 50% progress by end of year."
            ),
            # 2. Digest LLM tries to invent a fake "40% done" -> guard falls back to template!
            _chat_response("మీ దగ్గర 1 goal ఉంది: BMW M4 Competition 40% done."),
        ]
    )

    with _build_client(tmp_path, fake) as client:
        # Add 1 active goal and 1 dropped goal (dropped must NOT be counted)
        client.post(
            "/api/goals",
            json={
                "profile_id": "student",
                "title": "BMW M4 Competition",
                "target_hint": "end of the year",
            },
        )
        dropped = client.post(
            "/api/goals",
            json={
                "profile_id": "student",
                "title": "Dropped goal should stay silent",
                "target_hint": "next year",
            },
        ).json()
        client.patch(f"/api/goals/{dropped['id']}", json={"status": "dropped"})

        # 1. Morning briefing includes Active goals card + goal line, blocks invented 50%
        brief = client.post("/api/briefing", json={"profile_id": "student"})
        assert brief.status_code == 200
        b_body = brief.json()
        goal_cards = [c for c in b_body["cards"] if c["source"] == "Your Goals"]
        assert len(goal_cards) == 1
        assert "BMW M4 Competition" in goal_cards[0]["body"]
        assert "Dropped goal" not in goal_cards[0]["body"]
        assert "1 goal" in b_body["spoken_text"]
        assert "BMW M4 Competition" in b_body["spoken_text"]
        assert "end of the year" in b_body["spoken_text"]
        assert "50%" not in b_body["spoken_text"]
        assert "%" not in b_body["spoken_text"]

        # 2. Speak my day digest mentions active goal + blocks invented 40%
        digest = client.post("/api/digest", json={"profile_id": "student"})
        assert digest.status_code == 200
        d_body = digest.json()
        assert "1 goal" in d_body["digest_text"]
        assert "BMW M4 Competition" in d_body["digest_text"]
        assert "40%" not in d_body["digest_text"]
        assert "%" not in d_body["digest_text"]
        assert len(d_body["digest_text"].split()) < 60
