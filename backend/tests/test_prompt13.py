"""Mocked tests for Prompt 13: Fresh deploy starts empty (zero pre-seeded spaces)."""

from __future__ import annotations

import base64
import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
from fastapi.testclient import TestClient

from backend import db
from backend.config import Settings
from backend.data_fetchers import BriefingDataFetcher
from backend.main import create_app
from backend.sarvam_service import SarvamPipeline
from backend.schemas import ExtractedTask, ProfileCreateRequest

FAKE_WAV_B64 = base64.b64encode(b"RIFF\x24\x00\x00\x00WAVEfmt ").decode("ascii")


def _chat_response(content: str) -> Any:
    return SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=content))],
        usage=SimpleNamespace(prompt_tokens=40, completion_tokens=25, total_tokens=65),
    )


class ScriptedSarvamClient:
    """Async Sarvam stub for empty-DB onboarding & non-hardcoded-ID routing tests."""

    def __init__(self, chat_outcomes: list[Any] | None = None) -> None:
        self._chat_outcomes = list(chat_outcomes or [])
        self.speech_to_text = SimpleNamespace(transcribe=self._transcribe)
        self.chat = SimpleNamespace(completions=self._completions)
        self.text_to_speech = SimpleNamespace(convert=self._convert)
        self.decisions = SimpleNamespace(create=self._decisions_create)

    async def _transcribe(self, **_kwargs: Any) -> Any:
        return SimpleNamespace(transcript="Create my student space", language_code="te-IN")

    async def _completions(self, **_kwargs: Any) -> Any:
        if self._chat_outcomes:
            return self._chat_outcomes.pop(0)
        return _chat_response(json.dumps({"tasks": [], "goals": []}))

    async def _convert(self, **_kwargs: Any) -> Any:
        return SimpleNamespace(audios=[FAKE_WAV_B64], request_id="req-p13", warnings=None)

    async def _decisions_create(self, **_kwargs: Any) -> Any:
        return SimpleNamespace(
            answers={"intent": SimpleNamespace(choice="other", probabilities={"other": 0.9})}
        )


def _mock_fetcher() -> BriefingDataFetcher:
    def _handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "hn.algolia.com" in url:
            return httpx.Response(
                200,
                json={
                    "hits": [
                        {
                            "objectID": "hn-900",
                            "title": "New open LLM release",
                            "points": 180,
                            "created_at_i": 1798440000,
                            "url": "https://example.org/llm",
                        }
                    ]
                },
            )
        if "api.dharun.dev/v1/bullion" in url and "history" not in url:
            return httpx.Response(
                200,
                json={
                    "data": {
                        "date": "2026-12-28",
                        "rates": [
                            {
                                "metal": "gold",
                                "purity": "916",
                                "session": "PM",
                                "rupees": 114914,
                                "perGram": 11491.4,
                            },
                            {
                                "metal": "gold",
                                "purity": "999",
                                "session": "PM",
                                "rupees": 125452,
                                "perGram": 12545.2,
                            },
                            {
                                "metal": "silver",
                                "purity": "999",
                                "session": "PM",
                                "rupees": 147800,
                                "perGram": 147.8,
                            },
                        ],
                    },
                    "meta": {"source": {"url": "https://ibjarates.com/"}},
                },
            )
        return httpx.Response(200, json={"hits": [], "data": {"rates": []}})

    return BriefingDataFetcher(
        http_client=httpx.AsyncClient(transport=httpx.MockTransport(_handler))
    )


def _build_fresh_client(
    tmp_path: Path,
    fake: ScriptedSarvamClient,
    *,
    demo_mode: bool = False,
) -> TestClient:
    """Build client on a brand-new temp DB with NO pre-seeded spaces."""
    settings = Settings(
        sarvam_api_key="test-key-not-real",
        db_path=tmp_path / "fresh.db",
        rate_limit="200/minute",
        demo_mode=demo_mode,
    )
    pipeline = SarvamPipeline(settings=settings, client=fake)
    app = create_app(settings=settings, pipeline=pipeline, fetcher=_mock_fetcher())
    return TestClient(app)


def test_fresh_db_starts_empty_and_onboarding_creates_only_user_space(tmp_path: Path) -> None:
    """Fresh DB has 0 profiles; onboarding creates exactly 1 space; routing ignores ID."""
    fake = ScriptedSarvamClient(
        chat_outcomes=[
            # 1. Onboarding voice/text proposal for a Student space with custom name
            _chat_response(
                json.dumps(
                    {
                        "name": "My B.Tech Space",
                        "kind": "student",
                        "owner_name": "Tanish",
                        "business_name": "",
                        "business_type": "",
                        "language_mix": "te-en",
                        "script": "native",
                        "briefing_topics": ["AI models", "LLMs"],
                        "vocabulary": [],
                        "watch_items": [],
                        "briefing_time": "08:00",
                    }
                )
            ),
            # 2. Briefing LLM output (falls back cleanly if needed)
            _chat_response("Good morning! Your board is clear today."),
            # 3. Bullion briefing LLM output
            _chat_response("Good morning!"),
        ]
    )

    with _build_fresh_client(tmp_path, fake) as client:
        # 1. Fresh DB starts with zero profiles
        initial = client.get("/api/profiles")
        assert initial.status_code == 200
        assert initial.json()["profiles"] == []

        # Default profile IDs do not exist on a fresh DB -> clean 422 (no crash)
        assert client.post("/api/text-tasks", json={"text": "hello"}).status_code == 422
        assert client.post("/api/digest", json={}).status_code == 422

        # 2. Onboarding proposal + confirm -> creates ONLY the user's 1 space
        prop = client.post(
            "/api/profile-setup",
            json={"text": "Tanish B.Tech CSE student, Telugu-English mix"},
        )
        assert prop.status_code == 200
        # Nothing persisted before confirm
        assert client.get("/api/profiles").json()["profiles"] == []

        confirmed = client.post(
            "/api/profile-setup/confirm",
            json={"proposal_id": prop.json()["proposal_id"]},
        )
        assert confirmed.status_code == 200
        created = confirmed.json()["profile"]
        assert created["kind"] == "student"
        assert created["id"] == "my-b-tech-space"

        listed = client.get("/api/profiles").json()["profiles"]
        assert len(listed) == 1
        assert [p["id"] for p in listed] == ["my-b-tech-space"]

        # 3. Student AI-news briefing routes by kind='student', NOT hardcoded id='student'
        s_brief = client.post("/api/briefing", json={"profile_id": "my-b-tech-space"})
        assert s_brief.status_code == 200
        assert any(c["source"] == "Hacker News" for c in s_brief.json()["cards"])

        # 4. Bullion briefing routes by kind='business' + business_type='jewellery', NOT id
        gold = client.post(
            "/api/profiles",
            json={
                "name": "Sri Lakshmi Gold",
                "kind": "business",
                "business_name": "Sri Lakshmi Gold",
                "business_type": "jewellery",
                "language_mix": "te-en",
                "script": "native",
            },
        )
        assert gold.status_code == 201
        gold_id = gold.json()["id"]
        assert gold_id != "jewellery"

        b_brief = client.post("/api/briefing", json={"profile_id": gold_id})
        assert b_brief.status_code == 200
        assert any("IBJA" in c["source"] for c in b_brief.json()["cards"])


def test_existing_local_db_unaffected_by_reinit(tmp_path: Path) -> None:
    """Re-running init_db preserves custom spaces on existing DBs without adding defaults."""
    db_path = tmp_path / "existing.db"
    db.init_db(db_path)
    assert db.list_profiles(db_path) == []

    created = db.create_profile(
        db_path,
        ProfileCreateRequest(
            id="my-kirana",
            name="My Kirana",
            kind="business",
            business_type="kirana",
            language_mix="te-en",
            script="native",
        ),
    )
    db.insert_tasks(db_path, [ExtractedTask(title="Order rice", when="today")], created.id)

    # Re-run init_db (simulates server restart)
    db.init_db(db_path)
    profiles = db.list_profiles(db_path)
    assert [p.id for p in profiles] == ["my-kirana"]
    assert len(db.list_tasks(db_path, "my-kirana")) == 1


def test_demo_reset_is_the_only_seed_path(tmp_path: Path) -> None:
    """Fresh DB stays empty when flag is off (404), and demo reset seeds 4 spaces when on."""
    fake = ScriptedSarvamClient()

    with _build_fresh_client(tmp_path / "off", fake, demo_mode=False) as c_off:
        assert c_off.get("/api/profiles").json()["profiles"] == []
        assert c_off.post("/api/admin/demo-reset").status_code == 404
        assert c_off.get("/api/profiles").json()["profiles"] == []

    with _build_fresh_client(tmp_path / "on", fake, demo_mode=True) as c_on:
        assert c_on.get("/api/profiles").json()["profiles"] == []
        reset = c_on.post("/api/admin/demo-reset")
        assert reset.status_code == 200
        assert {p["id"] for p in reset.json()["profiles"]} == {
            "student",
            "jewellery",
            "kirana",
            "family",
        }
