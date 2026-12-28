"""Mocked tests for Prompt 9: Family confirm card, board sync, actions, rules, and claim guard."""

from __future__ import annotations

import base64
import json
import sqlite3
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
from fastapi.testclient import TestClient

from backend.config import Settings
from backend.data_fetchers import BriefingDataFetcher
from backend.main import create_app
from backend.sarvam_service import PRISM_MODEL, SarvamPipeline
from backend.tests.fixtures import seed_sample_profiles

FAKE_WAV_B64 = base64.b64encode(b"RIFF\x24\x00\x00\x00WAVEfmt ").decode("ascii")


def _chat_response(content: str | None) -> Any:
    return SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=content))],
        usage=SimpleNamespace(prompt_tokens=40, completion_tokens=25, total_tokens=65),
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


class Prompt9SarvamClient:
    """Async SarvamAI double for Prompt 9 mocked tests."""

    def __init__(
        self,
        *,
        chat_outcomes: list[Any] | None = None,
        prism_outcomes: list[Any] | None = None,
    ) -> None:
        self.chat_calls: list[dict[str, Any]] = []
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
        return SimpleNamespace(transcript="Tanish, go bring groceries", language_code="en-IN")

    async def _completions(self, **kwargs: Any) -> Any:
        self.chat_calls.append(kwargs)
        default = _chat_response(
            json.dumps(
                [
                    {
                        "title": "General task",
                        "when": "today",
                        "due_hint": "",
                        "priority": "normal",
                        "reminder_at": None,
                    }
                ]
            )
        )
        return self._next(self._chat_outcomes, default)

    async def _convert(self, **kwargs: Any) -> Any:
        del kwargs
        return SimpleNamespace(request_id="req-tts", audios=[FAKE_WAV_B64], warnings=None)

    async def _decisions_create(self, **kwargs: Any) -> Any:
        del kwargs
        default = _prism_response("other", {"other": 0.9, "task": 0.1})
        return self._next(self._prism_outcomes, default)


def _no_network_fetcher() -> BriefingDataFetcher:
    def _fail(_req: httpx.Request) -> httpx.Response:
        raise AssertionError(f"Unexpected network call: {_req.url}")

    return BriefingDataFetcher(http_client=httpx.AsyncClient(transport=httpx.MockTransport(_fail)))


def _build_client(
    tmp_path: Path,
    fake: Prompt9SarvamClient,
    *,
    enable_family: bool = True,
) -> TestClient:
    settings = Settings(
        sarvam_api_key="test-key-never-logged",
        db_path=tmp_path / "rambl_p9.db",
        rate_limit="80/minute",
        enable_family=enable_family,
    )
    pipeline = SarvamPipeline(settings=settings, client=fake)
    seed_sample_profiles(settings.db_path)
    app = create_app(settings=settings, pipeline=pipeline, fetcher=_no_network_fetcher())
    return TestClient(app)


def _setup_family(client: TestClient, profile_id: str = "home-p9") -> dict[str, dict[str, Any]]:
    assert (
        client.post(
            "/api/profiles",
            json={
                "id": profile_id,
                "name": "Home",
                "kind": "family",
                "language_mix": "te-en",
                "script": "native",
            },
        ).status_code
        == 201
    )
    mom = client.post(
        "/api/family/members",
        json={"profile_id": profile_id, "name": "Mom", "role": "mom"},
    ).json()
    dad = client.post(
        "/api/family/members",
        json={"profile_id": profile_id, "name": "Dad", "role": "dad"},
    ).json()
    tanish = client.post(
        "/api/family/members",
        json={"profile_id": profile_id, "name": "Tanish", "role": "son"},
    ).json()
    return {"mom": mom, "dad": dad, "tanish": tanish}


# ---- 1. Bug Regression: One Real Task on Board + Notification Points to It ----


def test_bug_regression_assigned_task_on_board_and_notification_linked(tmp_path: Path) -> None:
    fake = Prompt9SarvamClient(
        chat_outcomes=[
            _chat_response(
                json.dumps(
                    {
                        "tasks": [
                            {
                                "title": "Bring groceries",
                                "when": "today",
                                "due_hint": "",
                                "priority": "normal",
                                "reminder_at": None,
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
        members = _setup_family(client)
        mom_id = members["mom"]["id"]
        tanish_id = members["tanish"]["id"]

        # Step 1: Mom rambls -> returns pending confirm card, ZERO tasks saved yet
        prop = client.post(
            "/api/text-tasks",
            json={
                "text": "Tanish, go bring groceries",
                "profile_id": "home-p9",
                "actor_member_id": mom_id,
                "confirm_assignments": True,
            },
        )
        assert prop.status_code == 200
        pdata = prop.json()
        assert pdata["tasks"] == []
        assert pdata["pending_proposal"] is not None
        assert pdata["pending_proposal"]["tasks"][0]["title"] == "Bring groceries"
        assert pdata["pending_proposal"]["tasks"][0]["assignee_member_id"] == tanish_id
        assert client.get("/api/tasks", params={"profile_id": "home-p9"}).json()["tasks"] == []

        # Step 2: Mom clicks Confirm -> saves ONE real task row + notifies Tanish
        conf = client.post(
            "/api/family/capture/confirm",
            json={"proposal_id": pdata["pending_proposal"]["proposal_id"], "overrides": []},
        )
        assert conf.status_code == 200
        saved_task = conf.json()["tasks"][0]
        assert saved_task["assignee_member_id"] == tanish_id
        assert saved_task["assigned_by_member_id"] == mom_id
        assert saved_task["when"] == "today"

        # Step 3: Tanish's device polls notifications + refetches board -> sees BOTH!
        notifs = client.get(
            "/api/family/notifications",
            params={"profile_id": "home-p9", "member_id": tanish_id},
        ).json()["notifications"]
        assert len(notifs) == 1
        assert notifs[0]["kind"] == "assigned"
        assert notifs[0]["task_id"] == saved_task["id"]

        board_tasks = client.get("/api/tasks", params={"profile_id": "home-p9"}).json()["tasks"]
        assert len(board_tasks) == 1
        assert board_tasks[0]["id"] == saved_task["id"]
        assert board_tasks[0]["assignee_member_id"] == tanish_id


# ---- 2. Confirm Card: Edit Assignee, Cancel, Direct Unassigned, Business Untouched ----


def test_confirm_card_edit_cancel_unassigned_and_business_untouched(tmp_path: Path) -> None:
    fake = Prompt9SarvamClient(
        chat_outcomes=[
            # 1: Edit assignee (Tanish -> Dad)
            _chat_response(
                json.dumps(
                    {
                        "tasks": [
                            {
                                "title": "Pick up parcel",
                                "when": "today",
                                "due_hint": "",
                                "priority": "normal",
                                "reminder_at": None,
                                "assignee_name": "Tanish",
                                "recurrence": "none",
                            }
                        ],
                        "grocery_items": [],
                    }
                )
            ),
            # 2: Cancel proposal
            _chat_response(
                json.dumps(
                    {
                        "tasks": [
                            {
                                "title": "Cancelled errand",
                                "when": "today",
                                "due_hint": "",
                                "priority": "normal",
                                "reminder_at": None,
                                "assignee_name": "Tanish",
                                "recurrence": "none",
                            }
                        ],
                        "grocery_items": [],
                    }
                )
            ),
            # 3: No assignee -> saves directly without confirm card
            _chat_response(
                json.dumps(
                    {
                        "tasks": [
                            {
                                "title": "Pay electricity bill",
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
            ),
            # 4: Business space -> never shows family confirm card
            _chat_response(
                json.dumps(
                    {
                        "tasks": [
                            {
                                "title": "Call karigar",
                                "when": "today",
                                "due_hint": "",
                                "priority": "normal",
                                "reminder_at": None,
                            }
                        ],
                        "ledger_entries": [],
                    }
                )
            ),
        ]
    )

    with _build_client(tmp_path, fake) as client:
        members = _setup_family(client)
        mom_id = members["mom"]["id"]
        dad_id = members["dad"]["id"]
        tanish_id = members["tanish"]["id"]

        # Edit assignee from Tanish -> Dad
        r1 = client.post(
            "/api/text-tasks",
            json={
                "text": "Tanish pick up parcel",
                "profile_id": "home-p9",
                "actor_member_id": mom_id,
                "confirm_assignments": True,
            },
        ).json()
        pid1 = r1["pending_proposal"]["proposal_id"]
        conf1 = client.post(
            "/api/family/capture/confirm",
            json={"proposal_id": pid1, "overrides": [{"index": 0, "assignee_member_id": dad_id}]},
        )
        assert conf1.status_code == 200
        assert conf1.json()["tasks"][0]["assignee_member_id"] == dad_id
        # Dad notified, Tanish NOT notified
        assert (
            len(
                client.get(
                    "/api/family/notifications",
                    params={"profile_id": "home-p9", "member_id": dad_id},
                ).json()["notifications"]
            )
            == 1
        )
        assert (
            client.get(
                "/api/family/notifications",
                params={"profile_id": "home-p9", "member_id": tanish_id},
            ).json()["notifications"]
            == []
        )

        # Cancel discards without saving
        r2 = client.post(
            "/api/text-tasks",
            json={
                "text": "Tanish cancelled errand",
                "profile_id": "home-p9",
                "actor_member_id": mom_id,
                "confirm_assignments": True,
            },
        ).json()
        pid2 = r2["pending_proposal"]["proposal_id"]
        assert (
            client.post("/api/family/capture/cancel", json={"proposal_id": pid2}).status_code == 200
        )
        assert (
            client.post("/api/family/capture/confirm", json={"proposal_id": pid2}).status_code
            == 404
        )

        # Unassigned saves immediately without confirm card
        r3 = client.post(
            "/api/text-tasks",
            json={
                "text": "Pay electricity bill",
                "profile_id": "home-p9",
                "actor_member_id": mom_id,
                "confirm_assignments": True,
            },
        ).json()
        assert r3["pending_proposal"] is None
        assert len(r3["tasks"]) == 1
        assert r3["tasks"][0]["assignee_member_id"] is None

        # Business space unaffected even if confirm_assignments=True passed
        biz = client.post(
            "/api/text-tasks",
            json={
                "text": "Call karigar today",
                "profile_id": "jewellery",
                "confirm_assignments": True,
            },
        ).json()
        assert biz["pending_proposal"] is None
        assert len(biz["tasks"]) == 1


# ---- 3. Done, Can't Do, and I'll Do It (Claim) Notifications ----


def test_cant_do_claim_and_done_notifications(tmp_path: Path) -> None:
    fake = Prompt9SarvamClient(
        chat_outcomes=[
            _chat_response(
                json.dumps(
                    {
                        "tasks": [
                            {
                                "title": "Bring groceries",
                                "when": "today",
                                "due_hint": "",
                                "priority": "normal",
                                "reminder_at": None,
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
        members = _setup_family(client)
        mom_id = members["mom"]["id"]
        dad_id = members["dad"]["id"]
        tanish_id = members["tanish"]["id"]

        task = client.post(
            "/api/text-tasks",
            json={
                "text": "Tanish, go bring groceries",
                "profile_id": "home-p9",
                "actor_member_id": mom_id,
            },
        ).json()["tasks"][0]

        # Non-assignee cannot click Can't do
        assert (
            client.post(
                f"/api/tasks/{task['id']}/cant-do",
                json={"profile_id": "home-p9", "actor_member_id": dad_id},
            ).status_code
            == 409
        )

        # Tanish clicks Can't do -> unassigned + Mom notified
        cant_do = client.post(
            f"/api/tasks/{task['id']}/cant-do",
            json={"profile_id": "home-p9", "actor_member_id": tanish_id},
        )
        assert cant_do.status_code == 200
        assert cant_do.json()["assignee_member_id"] is None

        mom_notifs = client.get(
            "/api/family/notifications",
            params={"profile_id": "home-p9", "member_id": mom_id},
        ).json()["notifications"]
        assert any(
            n["kind"] == "cant_do"
            and "Tanish can't do: Bring groceries — now unassigned" in n["message"]
            for n in mom_notifs
        )

        # Dad clicks "I'll do it" (claim) -> assigned to Dad + Mom notified
        claimed = client.post(
            f"/api/tasks/{task['id']}/claim",
            json={"profile_id": "home-p9", "actor_member_id": dad_id},
        )
        assert claimed.status_code == 200
        assert claimed.json()["assignee_member_id"] == dad_id

        # Second claim on already-assigned task refused (409)
        assert (
            client.post(
                f"/api/tasks/{task['id']}/claim",
                json={"profile_id": "home-p9", "actor_member_id": tanish_id},
            ).status_code
            == 409
        )

        # Dad marks Done -> Mom receives completed notification
        done = client.patch(
            f"/api/tasks/{task['id']}",
            json={"done": True, "completed_by_member_id": dad_id},
        )
        assert done.status_code == 200
        mom_notifs_after = client.get(
            "/api/family/notifications",
            params={"profile_id": "home-p9", "member_id": mom_id},
        ).json()["notifications"]
        kinds = {n["kind"] for n in mom_notifs_after}
        assert {"cant_do", "claimed", "completed"}.issubset(kinds)


# ---- 4. Grocery vs Errand 3 Cases + Unclear Name Picker ----


def test_grocery_errand_three_rules_and_unclear_name_picker(tmp_path: Path) -> None:
    fake = Prompt9SarvamClient(
        chat_outcomes=[
            # Case 1: Errand only ("go bring groceries") -> task only, no grocery items
            _chat_response(
                json.dumps(
                    {
                        "tasks": [
                            {
                                "title": "Bring groceries",
                                "when": "today",
                                "due_hint": "",
                                "priority": "normal",
                                "reminder_at": None,
                                "assignee_name": "Tanish",
                                "recurrence": "none",
                            }
                        ],
                        "grocery_items": [],
                    }
                )
            ),
            # Case 2: Items only ("we need milk and eggs") -> grocery list only, no task
            _chat_response(
                json.dumps(
                    {
                        "tasks": [],
                        "grocery_items": [
                            {"name": "Milk", "quantity_text": None},
                            {"name": "Eggs", "quantity_text": "1 dozen"},
                        ],
                    }
                )
            ),
            # Case 3: Both ("Tanish, bring curd and bread") — even if LLM only returns
            # grocery_items, deterministic guard pairs one "Get groceries" task for Tanish.
            _chat_response(
                json.dumps(
                    {
                        "tasks": [],
                        "grocery_items": [
                            {"name": "Curd", "quantity_text": "500ml"},
                            {"name": "Bread", "quantity_text": None},
                        ],
                    }
                )
            ),
            # Case 4: Unknown name ("Ravi, bring apples") -> confirm card asks via member picker
            _chat_response(
                json.dumps(
                    {
                        "tasks": [
                            {
                                "title": "Bring apples",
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
        members = _setup_family(client)
        mom_id = members["mom"]["id"]
        dad_id = members["dad"]["id"]
        tanish_id = members["tanish"]["id"]

        # Case 1: Errand only
        c1 = client.post(
            "/api/text-tasks",
            json={
                "text": "Tanish, go bring groceries",
                "profile_id": "home-p9",
                "actor_member_id": mom_id,
                "confirm_assignments": True,
            },
        ).json()
        assert len(c1["pending_proposal"]["tasks"]) == 1
        assert c1["pending_proposal"]["grocery_items"] == []
        client.post(
            "/api/family/capture/cancel",
            json={"proposal_id": c1["pending_proposal"]["proposal_id"]},
        )

        # Case 2: Items only -> saved immediately to grocery list, ZERO tasks
        c2 = client.post(
            "/api/text-tasks",
            json={
                "text": "we need milk and eggs",
                "profile_id": "home-p9",
                "actor_member_id": mom_id,
                "confirm_assignments": True,
            },
        ).json()
        assert c2["pending_proposal"] is None
        assert c2["tasks"] == []
        assert len(c2["grocery_items"]) == 2

        # Case 3: Both person + items -> confirm card holds grocery items + 1 "Get groceries" task
        c3 = client.post(
            "/api/text-tasks",
            json={
                "text": "Tanish, bring curd and bread",
                "profile_id": "home-p9",
                "actor_member_id": mom_id,
                "confirm_assignments": True,
            },
        ).json()
        prop3 = c3["pending_proposal"]
        assert prop3 is not None
        assert len(prop3["tasks"]) == 1
        assert prop3["tasks"][0]["title"] == "Get groceries"
        assert prop3["tasks"][0]["assignee_member_id"] == tanish_id
        assert len(prop3["grocery_items"]) == 2
        conf3 = client.post(
            "/api/family/capture/confirm",
            json={"proposal_id": prop3["proposal_id"]},
        ).json()
        assert len(conf3["tasks"]) == 1
        assert len(conf3["grocery_items"]) == 2

        # Case 4: Unknown name "Ravi" -> confirm card flags needs_assignee_choice, never invents it
        c4 = client.post(
            "/api/text-tasks",
            json={
                "text": "Ravi, bring apples",
                "profile_id": "home-p9",
                "actor_member_id": mom_id,
                "confirm_assignments": True,
            },
        ).json()
        prop4 = c4["pending_proposal"]
        assert prop4 is not None
        assert prop4["tasks"][0]["needs_assignee_choice"] is True
        assert prop4["tasks"][0]["assignee_member_id"] is None
        assert prop4["unmatched_assignees"] == ["Ravi"]
        # Pick Dad in member picker on confirm
        conf4 = client.post(
            "/api/family/capture/confirm",
            json={
                "proposal_id": prop4["proposal_id"],
                "overrides": [{"index": 0, "assignee_member_id": dad_id}],
            },
        )
        assert conf4.status_code == 200
        assert conf4.json()["tasks"][0]["assignee_member_id"] == dad_id
        # Member list still has only Mom, Dad, Tanish (Ravi never invented)
        assert (
            len(
                client.get("/api/family/members", params={"profile_id": "home-p9"}).json()[
                    "members"
                ]
            )
            == 3
        )


# ---- 5. Invite Claimed-Member Guard, Owner Reset, & Cross-Space Isolation ----


def test_invite_claimed_member_guard_owner_reset_and_isolation(tmp_path: Path) -> None:
    fake = Prompt9SarvamClient()
    with _build_client(tmp_path, fake) as client:
        members = _setup_family(client)
        mom_id = members["mom"]["id"]

        inv = client.post("/api/family/invites", json={"profile_id": "home-p9"}).json()
        token = inv["token"]

        # First device claims Mom -> succeeds
        join1 = client.post(
            f"/api/family/invites/{token}/join",
            json={"member_id": mom_id},
        )
        assert join1.status_code == 200
        assert join1.json()["member"]["claimed"] is True
        assert "claimed_device_hash" not in join1.text  # hash never leaked

        # Verify device hash stored in SQLite
        conn = sqlite3.connect(str(tmp_path / "rambl_p9.db"))
        try:
            claimed_at, dev_hash = conn.execute(
                "SELECT claimed_at, claimed_device_hash FROM family_members WHERE id = ?",
                (mom_id,),
            ).fetchone()
        finally:
            conn.close()
        assert claimed_at is not None
        assert dev_hash and len(dev_hash) == 64

        # Lookup shows Mom as claimed
        lookup = client.get(f"/api/family/invites/{token}").json()
        mom_entry = next(m for m in lookup["members"] if m["id"] == mom_id)
        assert mom_entry["claimed"] is True

        # Second device trying to claim Mom via invite -> 409 Conflict!
        join2 = client.post(
            f"/api/family/invites/{token}/join",
            json={"member_id": mom_id},
        )
        assert join2.status_code == 409
        assert "already joined" in join2.json()["detail"].lower()

        # Owner resets Mom's claim in Admin -> second device can join now
        reset = client.post(
            f"/api/family/members/{mom_id}/reset-claim",
            params={"profile_id": "home-p9"},
        )
        assert reset.status_code == 200
        assert reset.json()["claimed"] is False

        join3 = client.post(
            f"/api/family/invites/{token}/join",
            json={"member_id": mom_id},
        )
        assert join3.status_code == 200
        assert join3.json()["member"]["claimed"] is True

        # Cross-space isolation: non-family spaces cannot call reset-claim or cant-do/claim
        assert (
            client.post(
                f"/api/family/members/{mom_id}/reset-claim",
                params={"profile_id": "student"},
            ).status_code
            == 422
        )
        assert (
            client.post(
                "/api/tasks/999/claim",
                json={"profile_id": "jewellery", "actor_member_id": mom_id},
            ).status_code
            == 422
        )
