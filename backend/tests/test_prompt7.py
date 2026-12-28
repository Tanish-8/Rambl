"""Mocked tests for Prompt 7: Family members, shared tasks, grocery, recurrence, invites, alerts."""

from __future__ import annotations

import base64
import json
import logging
import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from backend import db
from backend.config import Settings
from backend.data_fetchers import BriefingDataFetcher
from backend.main import create_app
from backend.sarvam_service import PRISM_MODEL, SarvamPipeline
from backend.tests.fixtures import seed_sample_profiles
from backend.time_utils import IST, compute_next_occurrence, resolve_monthly_day_reminder_at

FAKE_WAV_B64 = base64.b64encode(b"RIFF\x24\x00\x00\x00WAVEfmt ").decode("ascii")


def _chat_response(content: str | None) -> Any:
    return SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=content))],
        usage=SimpleNamespace(prompt_tokens=45, completion_tokens=30, total_tokens=75),
    )


def _prism_response(choice: str, probs: dict[str, float]) -> Any:
    return SimpleNamespace(
        model=PRISM_MODEL,
        answers={
            "intent": SimpleNamespace(
                type="choice",
                choice=choice,
                confidence=0.9,
                probabilities=probs,
            )
        },
        usage=SimpleNamespace(input_tokens=20, output_tokens=0),
    )


class FamilyTestSarvamClient:
    """Async SarvamAI double for Family space tests (no live calls)."""

    def __init__(
        self,
        *,
        chat_outcomes: list[Any] | None = None,
        prism_outcomes: list[Any] | None = None,
    ) -> None:
        self.chat_calls: list[dict[str, Any]] = []
        self.prism_calls: list[dict[str, Any]] = []
        self._chat_outcomes = list(chat_outcomes or [])
        self._prism_outcomes = list(prism_outcomes or [])

        self.speech_to_text = SimpleNamespace(transcribe=self._transcribe)
        self.chat = SimpleNamespace(completions=self._completions)
        self.text_to_speech = SimpleNamespace(convert=self._convert)
        self.decisions = SimpleNamespace(create=self._decisions_create)

    def _next(self, queue: list[Any], default: Any) -> Any:
        item = queue.pop(0) if queue else default
        if isinstance(item, Exception):
            raise item
        return item

    async def _transcribe(self, **kwargs: Any) -> Any:
        del kwargs
        return SimpleNamespace(transcript="naa family lo amma, nanna, nenu", language_code="te-IN")

    async def _completions(self, **kwargs: Any) -> Any:
        self.chat_calls.append(kwargs)
        default = _chat_response(
            json.dumps(
                {
                    "tasks": [
                        {
                            "title": "Check home tasks",
                            "when": "today",
                            "due_hint": "",
                            "priority": "normal",
                            "reminder_at": None,
                            "assignee_name": None,
                            "recurrence": "none",
                        }
                    ],
                    "grocery_items": [],
                }
            )
        )
        return self._next(self._chat_outcomes, default)

    async def _convert(self, **kwargs: Any) -> Any:
        del kwargs
        return SimpleNamespace(request_id="req-tts", audios=[FAKE_WAV_B64], warnings=None)

    async def _decisions_create(self, **kwargs: Any) -> Any:
        self.prism_calls.append(kwargs)
        default = _prism_response(
            "other",
            {"other": 0.9, "task": 0.05, "reminder": 0.05},
        )
        return self._next(self._prism_outcomes, default)


def _no_network_fetcher() -> BriefingDataFetcher:
    def _fail(_req: httpx.Request) -> httpx.Response:
        raise AssertionError(f"Unexpected external network call: {_req.url}")

    return BriefingDataFetcher(http_client=httpx.AsyncClient(transport=httpx.MockTransport(_fail)))


def _build_client(
    tmp_path: Path,
    fake: FamilyTestSarvamClient,
    *,
    enable_family: bool = True,
    rate_limit: str = "60/minute",
) -> TestClient:
    settings = Settings(
        sarvam_api_key="test-key-never-logged",
        db_path=tmp_path / "rambl_p7.db",
        rate_limit=rate_limit,
        enable_family=enable_family,
    )
    pipeline = SarvamPipeline(settings=settings, client=fake)
    seed_sample_profiles(settings.db_path)
    app = create_app(settings=settings, pipeline=pipeline, fetcher=_no_network_fetcher())
    return TestClient(app)


def _create_family_space(client: TestClient, profile_id: str = "our-home") -> dict[str, Any]:
    resp = client.post(
        "/api/profiles",
        json={
            "id": profile_id,
            "name": "Our Home",
            "kind": "family",
            "language_mix": "te-en",
            "script": "native",
        },
    )
    assert resp.status_code == 201
    return resp.json()


# ---- 1. Member CRUD, Cap 12, Delete Unassigns, Voice Setup Members ----


def test_family_member_crud_cap_12_delete_unassigns_and_voice_setup(tmp_path: Path) -> None:
    fake = FamilyTestSarvamClient(
        chat_outcomes=[
            # 1: voice setup create family with proposed members
            _chat_response(
                json.dumps(
                    {
                        "name": "Reddy Family",
                        "kind": "family",
                        "language_mix": "te-en",
                        "script": "native",
                        "family_members": [
                            {"name": "Amma", "role": "parent"},
                            {"name": "Nanna", "role": "parent"},
                            {"name": "Tanish", "role": "child"},
                        ],
                    }
                )
            ),
            # 2: assign task to Member 1 before deleting Member 1
            _chat_response(
                json.dumps(
                    {
                        "tasks": [
                            {
                                "title": "Buy medicines",
                                "when": "today",
                                "due_hint": "",
                                "priority": "normal",
                                "reminder_at": None,
                                "assignee_name": "Member 1",
                                "recurrence": "none",
                            }
                        ],
                        "grocery_items": [],
                    }
                )
            ),
        ]
    )

    with _build_client(tmp_path, fake) as client:
        # Voice setup proposes members without saving until confirm
        prop = client.post(
            "/api/profile-setup",
            json={"text": "naa family lo amma, nanna, nenu"},
        )
        assert prop.status_code == 200
        pdata = prop.json()
        assert len(pdata["proposed"]["proposed_members"]) == 3
        assert len(client.get("/api/profiles").json()["profiles"]) == 2  # still only seeded 2

        conf = client.post(
            "/api/profile-setup/confirm",
            json={"proposal_id": pdata["proposal_id"]},
        )
        assert conf.status_code == 200
        fam_id = conf.json()["profile"]["id"]
        confirmed_members = client.get("/api/family/members", params={"profile_id": fam_id}).json()[
            "members"
        ]
        assert [m["name"] for m in confirmed_members] == ["Amma", "Nanna", "Tanish"]

        # Non-family space rejected for member CRUD
        bad = client.post(
            "/api/family/members",
            json={"profile_id": "student", "name": "Test", "role": "other"},
        )
        assert bad.status_code == 422

        # Separate family space to test cap of 12 and delete-unassigns
        _create_family_space(client, "cap-home")
        created_ids: list[int] = []
        for idx in range(1, 13):
            r = client.post(
                "/api/family/members",
                json={"profile_id": "cap-home", "name": f"Member {idx}", "role": "other"},
            )
            assert r.status_code == 201
            created_ids.append(r.json()["id"])

        # 13th member rejected
        over = client.post(
            "/api/family/members",
            json={"profile_id": "cap-home", "name": "Member 13", "role": "other"},
        )
        assert over.status_code == 400

        # Assign a task to Member 1
        t_resp = client.post(
            "/api/text-tasks",
            json={"text": "Member 1 buy medicines", "profile_id": "cap-home"},
        )
        assert t_resp.status_code == 200
        task_id = t_resp.json()["tasks"][0]["id"]
        assert t_resp.json()["tasks"][0]["assignee_member_id"] == created_ids[0]

        # Deleting Member 1 unassigns the task without deleting it
        del_r = client.delete(
            f"/api/family/members/{created_ids[0]}",
            params={"profile_id": "cap-home"},
        )
        assert del_r.status_code == 200
        tasks_after = client.get("/api/tasks", params={"profile_id": "cap-home"}).json()["tasks"]
        assert len(tasks_after) == 1
        assert tasks_after[0]["id"] == task_id
        assert tasks_after[0]["assignee_member_id"] is None


# ---- 2. Shared Task Assignment (Known + Unknown Name Guard) ----


def test_family_assignment_known_and_unknown_name_never_invents_member(tmp_path: Path) -> None:
    fake = FamilyTestSarvamClient(
        chat_outcomes=[
            _chat_response(
                json.dumps(
                    {
                        "tasks": [
                            {
                                "title": "Take morning medicine",
                                "when": "tomorrow",
                                "due_hint": "repu morning 8 ki",
                                "priority": "high",
                                "reminder_at": None,
                                "assignee_name": "Amma",
                                "recurrence": "none",
                            },
                            {
                                "title": "Bring milk in evening",
                                "when": "today",
                                "due_hint": "ivvala evening 6 ki",
                                "priority": "normal",
                                "reminder_at": None,
                                "assignee_name": "Dad",
                                "recurrence": "none",
                            },
                        ],
                        "grocery_items": [],
                    }
                )
            ),
            _chat_response(
                json.dumps(
                    {
                        "tasks": [
                            {
                                "title": "Send documents to Ravi",
                                "when": "today",
                                "due_hint": "",
                                "priority": "normal",
                                "reminder_at": None,
                                "assignee_name": "Ravi",
                                "recurrence": "none",
                            }
                        ],
                        "grocery_items": [],
                    }
                )
            ),
        ]
    )

    with _build_client(tmp_path, fake) as client:
        _create_family_space(client)
        amma = client.post(
            "/api/family/members",
            json={"profile_id": "our-home", "name": "Amma", "role": "parent"},
        ).json()
        nanna = client.post(
            "/api/family/members",
            json={"profile_id": "our-home", "name": "Nanna", "role": "parent"},
        ).json()

        r1 = client.post(
            "/api/text-tasks",
            json={
                "text": "amma ki repu morning 8 ki medicine, nanna ki evening 6 ki milk tevali",
                "profile_id": "our-home",
            },
        )
        assert r1.status_code == 200
        tasks = r1.json()["tasks"]
        assert tasks[0]["assignee_member_id"] == amma["id"]
        assert tasks[0]["reminder_at"].endswith("08:00:00+05:30")
        assert tasks[1]["assignee_member_id"] == nanna["id"]  # "Dad" synonym -> Nanna
        assert tasks[1]["reminder_at"].endswith("18:00:00+05:30")
        assert r1.json()["unmatched_assignees"] == []

        # Filter board by Amma
        amma_tasks = client.get(
            "/api/tasks",
            params={"profile_id": "our-home", "assignee_member_id": amma["id"]},
        ).json()["tasks"]
        assert len(amma_tasks) == 1
        assert amma_tasks[0]["title"] == "Take morning medicine"

        # Unknown name "Ravi" -> left unassigned + mentioned in confirmation, never invented
        r2 = client.post(
            "/api/text-tasks",
            json={"text": "Ravi ki documents pampali", "profile_id": "our-home"},
        )
        assert r2.status_code == 200
        d2 = r2.json()
        assert d2["tasks"][0]["assignee_member_id"] is None
        assert d2["unmatched_assignees"] == ["Ravi"]
        assert "Ravi" in d2["confirmation_text"]
        assert (
            len(
                client.get("/api/family/members", params={"profile_id": "our-home"}).json()[
                    "members"
                ]
            )
            == 2
        )


# ---- 3. Shared Grocery List (Voice Add, Merge Duplicates, Check, Clear) ----


def test_family_grocery_voice_add_duplicate_merge_check_and_clear(tmp_path: Path) -> None:
    fake = FamilyTestSarvamClient(
        prism_outcomes=[
            _prism_response(
                "grocery",
                {"grocery": 0.92, "task": 0.03, "mixed": 0.03, "other": 0.02},
            )
        ],
        chat_outcomes=[
            _chat_response(
                json.dumps(
                    {
                        "tasks": [],
                        "grocery_items": [
                            {"name": "Palak", "quantity_text": None},
                            {"name": "Tomatoes", "quantity_text": "1kg"},
                            {"name": "Milk", "quantity_text": "2 packets"},
                        ],
                    }
                )
            )
        ],
    )

    with _build_client(tmp_path, fake) as client:
        _create_family_space(client)
        r = client.post(
            "/api/text-tasks",
            json={"text": "palak, tomatoes 1kg, milk add cheyyi", "profile_id": "our-home"},
        )
        assert r.status_code == 200
        body = r.json()
        assert body["intent_label"] == "grocery"
        assert len(body["grocery_items"]) == 3
        assert body["tasks"] == []

        # Duplicate active item merges quantity instead of duplicating
        dup = client.post(
            "/api/family/grocery",
            json={"profile_id": "our-home", "name": "tomatoes", "quantity_text": "500g"},
        )
        assert dup.status_code == 201
        assert dup.json()["quantity_text"] == "1kg + 500g"

        all_items = client.get("/api/family/grocery", params={"profile_id": "our-home"}).json()[
            "items"
        ]
        assert len(all_items) == 3

        # Check off Palak and clear done
        palak = next(i for i in all_items if i["name"].lower() == "palak")
        patched = client.patch(
            f"/api/family/grocery/{palak['id']}",
            params={"profile_id": "our-home"},
            json={"done": True},
        )
        assert patched.status_code == 200
        assert patched.json()["done"] is True

        cleared = client.delete(
            "/api/family/grocery/done",
            params={"profile_id": "our-home"},
        )
        assert cleared.status_code == 200
        assert cleared.json()["cleared"] == 1
        remaining = client.get("/api/family/grocery", params={"profile_id": "our-home"}).json()[
            "items"
        ]
        assert len(remaining) == 2


# ---- 4. Recurring Reminders (Daily/Weekly/Monthly + Complete Spawns Next) ----


def test_recurrence_math_and_completing_recurring_task_creates_next(tmp_path: Path) -> None:
    ref = datetime(2026, 1, 31, 8, 30, tzinfo=IST)
    daily_rem, daily_when, _ = compute_next_occurrence(
        reminder_at="2026-01-31T08:00:00+05:30",
        recurrence="daily",
        reference_now=ref,
    )
    assert daily_rem == "2026-02-01T08:00:00+05:30"
    assert daily_when == "tomorrow"

    weekly_rem, weekly_when, _ = compute_next_occurrence(
        reminder_at="2026-01-31T08:00:00+05:30",
        recurrence="weekly",
        reference_now=ref,
    )
    assert weekly_rem == "2026-02-07T08:00:00+05:30"
    assert weekly_when == "later"

    # Jan 31 + 1 month clamps cleanly to Feb 28
    monthly_rem, monthly_when, _ = compute_next_occurrence(
        reminder_at="2026-01-31T09:00:00+05:30",
        recurrence="monthly",
        reference_now=ref,
    )
    assert monthly_rem == "2026-02-28T09:00:00+05:30"
    assert monthly_when == "later"

    # Monthly bill phrase "prathi nela 5th current bill"
    bill_rem = resolve_monthly_day_reminder_at(
        "prathi nela 5th current bill",
        reference_now=datetime(2026, 12, 28, 10, 0, tzinfo=IST),
    )
    assert bill_rem == "2027-01-05T09:00:00+05:30"

    # End-to-end: daily medicine reminder -> completing spawns tomorrow's occurrence
    fake = FamilyTestSarvamClient(
        chat_outcomes=[
            _chat_response(
                json.dumps(
                    {
                        "tasks": [
                            {
                                "title": "Morning medicine",
                                "when": "today",
                                "due_hint": "daily morning 8 ki",
                                "priority": "high",
                                "reminder_at": "2026-12-28T08:00:00+05:30",
                                "assignee_name": "Amma",
                                "recurrence": "daily",
                            }
                        ],
                        "grocery_items": [],
                    }
                )
            )
        ]
    )
    with _build_client(tmp_path, fake) as client:
        _create_family_space(client)
        amma = client.post(
            "/api/family/members",
            json={"profile_id": "our-home", "name": "Amma", "role": "parent"},
        ).json()

        created = client.post(
            "/api/text-tasks",
            json={
                "text": "amma ki daily morning 8 ki medicine reminder",
                "profile_id": "our-home",
            },
        )
        assert created.status_code == 200
        orig_task = created.json()["tasks"][0]
        assert orig_task["recurrence"] == "daily"
        assert orig_task["assignee_member_id"] == amma["id"]

        done_resp = client.patch(
            f"/api/tasks/{orig_task['id']}",
            json={"done": True, "completed_by_member_id": amma["id"]},
        )
        assert done_resp.status_code == 200
        done_task = done_resp.json()
        assert done_task["done"] is True
        assert done_task["completed_by_member_id"] == amma["id"]
        assert done_task["next_occurrence_id"] is not None

        all_tasks = client.get("/api/tasks", params={"profile_id": "our-home"}).json()["tasks"]
        next_task = next(t for t in all_tasks if t["id"] == done_task["next_occurrence_id"])
        assert next_task["done"] is False
        assert next_task["recurrence"] == "daily"
        assert next_task["assignee_member_id"] == amma["id"]
        assert next_task["reminder_at"].endswith("08:00:00+05:30")


# ---- 5. Family Briefing Per-Member + Grocery Count + Speak My Day ----


def test_family_briefing_per_member_recurring_grocery_and_digest(tmp_path: Path) -> None:
    fake = FamilyTestSarvamClient(
        chat_outcomes=[
            # Family task extraction
            _chat_response(
                json.dumps(
                    {
                        "tasks": [
                            {
                                "title": "BP medicine",
                                "when": "today",
                                "due_hint": "daily 8 AM",
                                "priority": "high",
                                "reminder_at": None,
                                "assignee_name": "Amma",
                                "recurrence": "daily",
                            },
                            {
                                "title": "Call tailor",
                                "when": "today",
                                "due_hint": "",
                                "priority": "normal",
                                "reminder_at": None,
                                "assignee_name": "Amma",
                                "recurrence": "none",
                            },
                            {
                                "title": "Pay water bill",
                                "when": "today",
                                "due_hint": "",
                                "priority": "normal",
                                "reminder_at": None,
                                "assignee_name": "Nanna",
                                "recurrence": "none",
                            },
                        ],
                        "grocery_items": [
                            {"name": "Milk", "quantity_text": "2L"},
                            {"name": "Curd", "quantity_text": "1 pack"},
                        ],
                    }
                )
            ),
            # Briefing LLM fails script check -> deterministic per-member + grocery fallback
            _chat_response("सुप्रभात हिंदी गलत स्क्रिप्ट"),
            # Digest LLM -> fallback or clean
            _chat_response("మీ దగ్గర 3 open tasks ఉన్నాయి. Grocery list లో 2 items pending ఉన్నాయి."),
        ]
    )

    with _build_client(tmp_path, fake) as client:
        _create_family_space(client)
        client.post(
            "/api/family/members",
            json={"profile_id": "our-home", "name": "Amma", "role": "parent"},
        )
        client.post(
            "/api/family/members",
            json={"profile_id": "our-home", "name": "Nanna", "role": "parent"},
        )
        client.post(
            "/api/text-tasks",
            json={
                "text": "amma tasks, nanna water bill, milk curd groceries",
                "profile_id": "our-home",
            },
        )

        # Morning briefing makes ZERO external calls (no_network_fetcher would fail otherwise)
        brief = client.post("/api/briefing", json={"profile_id": "our-home"})
        assert brief.status_code == 200
        bdata = brief.json()
        card_titles = [c["title"] for c in bdata["cards"]]
        assert "Today's recurring reminders" in card_titles
        assert "Tasks by family member" in card_titles
        assert any("Shared grocery list (2 pending)" in t for t in card_titles)
        assert "Amma" in bdata["spoken_text"]
        assert "Nanna" in bdata["spoken_text"]
        assert "2" in bdata["spoken_text"]

        # Speak my day includes pending grocery count and stays <60 words
        digest = client.post("/api/digest", json={"profile_id": "our-home"})
        assert digest.status_code == 200
        assert "2" in digest.json()["digest_text"]
        assert len(digest.json()["digest_text"].split()) < 60


# ---- 6. Invite Token Security (Hashed, Expiry, Revoke, Max Uses, Join) ----


def test_family_invite_hashed_expiry_revoke_max_uses_and_zero_leak(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    fake = FamilyTestSarvamClient()
    with caplog.at_level(logging.DEBUG):
        with _build_client(tmp_path, fake) as client:
            _create_family_space(client)
            dad = client.post(
                "/api/family/members",
                json={"profile_id": "our-home", "name": "Dad", "role": "parent"},
            ).json()

            inv_resp = client.post("/api/family/invites", json={"profile_id": "our-home"})
            assert inv_resp.status_code == 201
            inv = inv_resp.json()
            raw_token = inv["token"]
            assert len(raw_token) >= 32
            assert inv["join_path"] == f"/join/{raw_token}"

            # Raw token NEVER stored in SQLite and NEVER appears in logs
            db_file = tmp_path / "rambl_p7.db"
            conn = sqlite3.connect(str(db_file))
            try:
                stored_hash = conn.execute(
                    "SELECT token_hash FROM family_invites WHERE profile_id = 'our-home'"
                ).fetchone()[0]
            finally:
                conn.close()
            assert stored_hash == db.hash_invite_token(raw_token)
            assert stored_hash != raw_token
            assert raw_token not in caplog.text

            # Invalid token leaks ZERO family info
            bad_lookup = client.get("/api/family/invites/invalid-token-000000000000000000")
            assert bad_lookup.status_code == 404
            assert "Our Home" not in bad_lookup.text
            assert "Dad" not in bad_lookup.text

            # Valid lookup shows family name + members
            ok_lookup = client.get(f"/api/family/invites/{raw_token}")
            assert ok_lookup.status_code == 200
            assert ok_lookup.json()["family_name"] == "Our Home"
            assert ok_lookup.json()["members"][0]["name"] == "Dad"

            # Join as existing member (Dad) and as new member (Tanish)
            join_dad = client.post(
                f"/api/family/invites/{raw_token}/join",
                json={"member_id": dad["id"]},
            )
            assert join_dad.status_code == 200
            assert join_dad.json()["member"]["name"] == "Dad"

            join_son = client.post(
                f"/api/family/invites/{raw_token}/join",
                json={"name": "Tanish", "role": "child"},
            )
            assert join_son.status_code == 200
            assert join_son.json()["member"]["name"] == "Tanish"

            # Revoke invalidates token cleanly with zero leak
            rev = client.post("/api/family/invites/revoke", json={"profile_id": "our-home"})
            assert rev.status_code == 200
            assert rev.json()["revoked_count"] == 1
            after_rev = client.get(f"/api/family/invites/{raw_token}")
            assert after_rev.status_code == 404
            assert "Our Home" not in after_rev.text

            # Expiry & max_uses enforcement
            inv2 = client.post("/api/family/invites", json={"profile_id": "our-home"}).json()
            tok2 = inv2["token"]
            conn = sqlite3.connect(str(db_file))
            try:
                past = (datetime.now(UTC) - timedelta(hours=1)).isoformat()
                conn.execute(
                    "UPDATE family_invites SET expires_at = ? WHERE token_hash = ?",
                    (past, db.hash_invite_token(tok2)),
                )
                conn.commit()
            finally:
                conn.close()
            assert client.get(f"/api/family/invites/{tok2}").status_code == 404

            inv3 = client.post("/api/family/invites", json={"profile_id": "our-home"}).json()
            tok3 = inv3["token"]
            conn = sqlite3.connect(str(db_file))
            try:
                conn.execute(
                    "UPDATE family_invites SET uses_count = max_uses WHERE token_hash = ?",
                    (db.hash_invite_token(tok3),),
                )
                conn.commit()
            finally:
                conn.close()
            assert (
                client.post(
                    f"/api/family/invites/{tok3}/join", json={"member_id": dad["id"]}
                ).status_code
                == 404
            )


# ---- 7. Targeted Member Notifications (Assigned, Reminder Due, Completed) ----


def test_targeted_notifications_assignee_only_and_completion_notifies_assigner(
    tmp_path: Path,
) -> None:
    past_rem = (datetime.now(IST) - timedelta(minutes=15)).isoformat(timespec="seconds")
    fake = FamilyTestSarvamClient(
        chat_outcomes=[
            _chat_response(
                json.dumps(
                    {
                        "tasks": [
                            {
                                "title": "Go bring groceries",
                                "when": "today",
                                "due_hint": "now",
                                "priority": "high",
                                "reminder_at": past_rem,
                                "assignee_name": "Tanish",
                                "recurrence": "none",
                            }
                        ],
                        "grocery_items": [],
                    }
                )
            )
        ]
    )

    with _build_client(tmp_path, fake) as client:
        _create_family_space(client)
        mom = client.post(
            "/api/family/members",
            json={"profile_id": "our-home", "name": "Mom", "role": "parent"},
        ).json()
        tanish = client.post(
            "/api/family/members",
            json={"profile_id": "our-home", "name": "Tanish", "role": "child"},
        ).json()

        # Mom assigns task to Tanish
        cap = client.post(
            "/api/text-tasks",
            json={
                "text": "Tanish, go bring groceries",
                "profile_id": "our-home",
                "actor_member_id": mom["id"],
            },
        )
        assert cap.status_code == 200
        task = cap.json()["tasks"][0]
        assert task["assignee_member_id"] == tanish["id"]
        assert task["assigned_by_member_id"] == mom["id"]

        # Tanish's device gets assigned + reminder_due notifications; Mom gets ZERO
        tanish_notifs = client.get(
            "/api/family/notifications",
            params={"profile_id": "our-home", "member_id": tanish["id"]},
        ).json()["notifications"]
        kinds = {n["kind"] for n in tanish_notifs}
        assert "assigned" in kinds
        assert "reminder_due" in kinds
        assert all(n["member_id"] == tanish["id"] for n in tanish_notifs)

        mom_notifs_before = client.get(
            "/api/family/notifications",
            params={"profile_id": "our-home", "member_id": mom["id"]},
        ).json()["notifications"]
        assert mom_notifs_before == []

        # Mom cannot mark Tanish's notification read
        first_tanish_id = tanish_notifs[0]["id"]
        assert (
            client.post(
                f"/api/family/notifications/{first_tanish_id}/read",
                json={"profile_id": "our-home", "member_id": mom["id"]},
            ).status_code
            == 404
        )
        assert (
            client.post(
                f"/api/family/notifications/{first_tanish_id}/read",
                json={"profile_id": "our-home", "member_id": tanish["id"]},
            ).status_code
            == 200
        )

        # Tanish completes the task -> Mom (the assigner) receives completion notification
        done = client.patch(
            f"/api/tasks/{task['id']}",
            json={"done": True, "completed_by_member_id": tanish["id"]},
        )
        assert done.status_code == 200

        mom_notifs_after = client.get(
            "/api/family/notifications",
            params={"profile_id": "our-home", "member_id": mom["id"]},
        ).json()["notifications"]
        assert len(mom_notifs_after) == 1
        assert mom_notifs_after[0]["kind"] == "completed"
        assert "Tanish completed: Go bring groceries" in mom_notifs_after[0]["message"]


# ---- 8. Cross-Space Isolation & Feature Flag Fallback ----


def test_family_cross_space_isolation_and_feature_flag_off(tmp_path: Path) -> None:
    fake = FamilyTestSarvamClient()
    with _build_client(tmp_path, fake) as client:
        _create_family_space(client, "fam-a")
        client.post(
            "/api/family/members",
            json={"profile_id": "fam-a", "name": "Mom", "role": "parent"},
        )
        client.post(
            "/api/family/grocery",
            json={"profile_id": "fam-a", "name": "Milk", "quantity_text": "1L"},
        )
        client.post(
            "/api/text-tasks",
            json={"text": "Mom task", "profile_id": "fam-a"},
        )

        # Business/student spaces cannot read family endpoints or see family tasks
        assert (
            client.get("/api/family/members", params={"profile_id": "student"}).status_code == 422
        )
        assert (
            client.get("/api/family/grocery", params={"profile_id": "jewellery"}).status_code == 422
        )
        assert client.get("/api/tasks", params={"profile_id": "student"}).json()["tasks"] == []
        assert client.get("/api/tasks", params={"profile_id": "jewellery"}).json()["tasks"] == []

    # Feature flag disabled -> /api/family/* returns 503 while capture still works gracefully
    fake_off = FamilyTestSarvamClient(
        chat_outcomes=[
            _chat_response(
                json.dumps(
                    [
                        {
                            "title": "Regular task",
                            "when": "today",
                            "due_hint": "",
                            "priority": "normal",
                            "reminder_at": None,
                        }
                    ]
                )
            )
        ]
    )
    with _build_client(tmp_path / "off", fake_off, enable_family=False) as client:
        _create_family_space(client, "fam-off")
        assert (
            client.get("/api/family/members", params={"profile_id": "fam-off"}).status_code == 503
        )
        assert (
            client.post(
                "/api/text-tasks",
                json={"text": "Regular task", "profile_id": "fam-off"},
            ).status_code
            == 200
        )


# ---- 9. Prompt 8: Invite Link Contract, Error Detail Surfacing, & Role Migration ----


def test_invite_create_returns_join_path_and_error_paths_surface_detail(tmp_path: Path) -> None:
    fake = FamilyTestSarvamClient()
    with _build_client(tmp_path, fake) as client:
        _create_family_space(client, "home-p8")

        # Create members using plain-English Dad/Mom/Son/Daughter roles
        for name, role in (
            ("Ramesh", "dad"),
            ("Padma", "mom"),
            ("Tanish", "son"),
            ("Ananya", "daughter"),
        ):
            r = client.post(
                "/api/family/members",
                json={"profile_id": "home-p8", "name": name, "role": role},
            )
            assert r.status_code == 201
            assert r.json()["role"] == role

        # Create invite returns join_path + token + expires_at consumed by AdminFamilySection
        inv_resp = client.post("/api/family/invites", json={"profile_id": "home-p8"})
        assert inv_resp.status_code == 201
        inv = inv_resp.json()
        assert inv["join_path"].startswith("/join/")
        assert inv["join_path"] == f"/join/{inv['token']}"
        assert inv["expires_at"]
        assert inv["max_uses"] == 12
        assert inv["uses_count"] == 0

        # Status endpoint returns matching expires_at so Admin persists visible link on revisit
        st_resp = client.get("/api/family/invites/status", params={"profile_id": "home-p8"})
        assert st_resp.status_code == 200
        st = st_resp.json()
        assert st["has_active_invite"] is True
        assert st["expires_at"] == inv["expires_at"]

        # Error path on non-family space returns clear JSON detail (never silent)
        bad_resp = client.post("/api/family/invites", json={"profile_id": "student"})
        assert bad_resp.status_code == 422
        assert "Family spaces" in bad_resp.json()["detail"]

    # Error path when feature flag is off returns clear 503 detail
    with _build_client(tmp_path / "off_inv", fake, enable_family=False) as client:
        _create_family_space(client, "home-off")
        off_resp = client.post("/api/family/invites", json={"profile_id": "home-off"})
        assert off_resp.status_code == 503
        assert off_resp.json()["detail"]


def test_family_members_role_migration_preserves_legacy_rows(tmp_path: Path) -> None:
    db_file = tmp_path / "legacy_p7.db"
    db.init_db(db_file)
    conn = sqlite3.connect(str(db_file))
    try:
        conn.execute("PRAGMA foreign_keys=OFF;")
        conn.execute("DROP TABLE family_members")
        conn.execute(
            """
            CREATE TABLE family_members (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                profile_id TEXT NOT NULL REFERENCES profiles(id),
                name TEXT NOT NULL,
                role TEXT NOT NULL DEFAULT 'other' CHECK (
                    role IN ('parent', 'child', 'spouse', 'sibling', 'other')
                ),
                language_mix TEXT,
                created_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            INSERT INTO profiles (
                id, name, language_code, briefing_kind, kind,
                language_mix, script, tts_language_code
            )
            VALUES ('fam-mig', 'Home', 'te-IN', 'tasks-only', 'family', 'te-en', 'native', 'te-IN')
            """
        )
        conn.execute(
            """
            INSERT INTO family_members (profile_id, name, role, language_mix, created_at)
            VALUES ('fam-mig', 'Amma', 'parent', NULL, '2026-12-28T00:00:00+00:00')
            """
        )
        conn.commit()
    finally:
        conn.close()

    # Re-running init_db migrates CHECK constraint and preserves legacy 'parent' row
    db.init_db(db_file)
    members_before = db.list_family_members(db_file, "fam-mig")
    assert len(members_before) == 1
    assert members_before[0].name == "Amma"
    assert members_before[0].role == "parent"

    from backend.schemas import FamilyMemberCreateRequest

    dad = db.create_family_member(
        db_file,
        FamilyMemberCreateRequest(profile_id="fam-mig", name="Nanna", role="dad"),
    )
    assert dad.role == "dad"
