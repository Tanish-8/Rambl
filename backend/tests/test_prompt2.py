"""Mocked tests for Prompt 2: profiles, migration, reminders, overdue, fetchers, briefing."""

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
from backend.briefing_service import (
    build_briefing_facts,
    verify_briefing_output,
)
from backend.config import Settings
from backend.data_fetchers import (
    BULLION_CACHE_KEY,
    DHARUN_BULLION_URL,
    DHARUN_HISTORY_URL,
    GOLDPRICE_EARTH_URL,
    HN_ALGOLIA_URL,
    BriefingDataFetcher,
    FetchResult,
    compute_day_change_pct,
    merge_hn_stories,
    parse_dharun_bullion,
    parse_goldprice_earth,
)
from backend.main import create_app
from backend.sarvam_service import (
    TTS_TIMEOUT_BETA_SECONDS,
    TTS_TIMEOUT_FLASH_SECONDS,
    SarvamPipeline,
    contains_devanagari,
)
from backend.schemas import ExtractedTask, ProfileOut, TaskOut
from backend.tests.fixtures import seed_sample_profiles
from backend.time_utils import IST, is_task_overdue, resolve_spoken_reminder_at

FAKE_WAV_B64 = base64.b64encode(b"RIFF\x24\x00\x00\x00WAVEfmt ").decode("ascii")

# Recorded-shape fixtures matching live api.dharun.dev/v1/bullion and history responses
DHARUN_SPOT_FIXTURE: dict[str, Any] = {
    "data": {
        "date": "2026-12-24",
        "rates": [
            {
                "metal": "gold",
                "purity": "999",
                "karat": "24K",
                "session": "PM",
                "rupees": 125452,
                "unit": "10 grams",
                "perGram": 12545.2,
                "change": -268,
                "previousDate": "2026-12-24",
            },
            {
                "metal": "gold",
                "purity": "916",
                "karat": "22K",
                "session": "PM",
                "rupees": 114914,
                "unit": "10 grams",
                "perGram": 11491.4,
                "change": -246,
                "previousDate": "2026-12-24",
            },
            {
                "metal": "silver",
                "purity": "999",
                "session": "PM",
                "rupees": 147800,
                "unit": "1 kg",
                "perGram": 147.8,
                "change": -26,
                "previousDate": "2026-12-24",
            },
        ],
    },
    "meta": {
        "source": {
            "name": "Gold, silver and platinum rates",
            "url": "https://ibjarates.com/",
            "retrieved": "2026-12-24T12:35:25Z",
        },
        "note": "IBJA benchmark rates, before GST (3%) and making charges.",
    },
}

DHARUN_GOLD916_HISTORY_FIXTURE: dict[str, Any] = {
    "data": {
        "metal": "gold",
        "purity": "916",
        "rates": [
            {"date": "2026-12-23", "session": "AM", "rupees": 113295, "perGram": 11329.5},
            {"date": "2026-12-23", "session": "PM", "rupees": 113654, "perGram": 11365.4},
            {"date": "2026-12-24", "session": "AM", "rupees": 115160, "perGram": 11516.0},
            {"date": "2026-12-24", "session": "PM", "rupees": 114914, "perGram": 11491.4},
        ],
    }
}

DHARUN_GOLD999_HISTORY_FIXTURE: dict[str, Any] = {
    "data": {
        "metal": "gold",
        "purity": "999",
        "rates": [
            {"date": "2026-12-23", "session": "PM", "rupees": 124100, "perGram": 12410.0},
            {"date": "2026-12-24", "session": "PM", "rupees": 125452, "perGram": 12545.2},
        ],
    }
}

DHARUN_SILVER999_HISTORY_FIXTURE: dict[str, Any] = {
    "data": {
        "metal": "silver",
        "purity": "999",
        "rates": [
            {"date": "2026-12-23", "session": "AM", "rupees": 143179, "perGram": 143.18},
            {"date": "2026-12-23", "session": "PM", "rupees": 144900, "perGram": 144.9},
            {"date": "2026-12-24", "session": "AM", "rupees": 147826, "perGram": 147.83},
            {"date": "2026-12-24", "session": "PM", "rupees": 147800, "perGram": 147.8},
        ],
    }
}

GOLDPRICE_EARTH_FIXTURE: dict[str, Any] = {
    "country": "India",
    "iso3": "IND",
    "currency": "INR",
    "per_gram_24k": {"spot": 10869.37, "market": 13067.89, "bank": 14033.5},
    "per_gram_22k_market": 11978.9,
    "updated": "2026-12-25T16:33:12Z",
    "source": "https://goldprice.earth/gold-price/india",
    "attribution": "Free to use. Please link to https://goldprice.earth as the source.",
}


class FakeSarvamClient:
    """Async SarvamAI double recording calls and returning scripted outcomes."""

    def __init__(
        self,
        *,
        chat_outcomes: list[Any] | None = None,
        tts_warnings: list[str] | None = None,
    ) -> None:
        self.chat_calls: list[dict[str, Any]] = []
        self.tts_calls: list[dict[str, Any]] = []
        self._chat_outcomes = list(chat_outcomes or [])
        self._tts_warnings = tts_warnings

        self.speech_to_text = SimpleNamespace(transcribe=self._transcribe)
        self.chat = SimpleNamespace(completions=self._completions)
        self.text_to_speech = SimpleNamespace(convert=self._convert)

    async def _transcribe(self, **kwargs: Any) -> Any:
        del kwargs
        return SimpleNamespace(
            transcript="repu morning 9 ki karigar ki call cheyyali",
            language_code="te-IN",
        )

    async def _completions(self, **kwargs: Any) -> Any:
        self.chat_calls.append(kwargs)
        if self._chat_outcomes:
            outcome = self._chat_outcomes.pop(0)
            if isinstance(outcome, Exception):
                raise outcome
            return outcome
        return _chat_response("[]")

    async def _convert(self, **kwargs: Any) -> Any:
        self.tts_calls.append(kwargs)
        return SimpleNamespace(
            request_id="req-tts-p2",
            audios=[FAKE_WAV_B64],
            warnings=self._tts_warnings,
        )


def _chat_response(content: str | None) -> Any:
    return SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=content))],
        usage=SimpleNamespace(prompt_tokens=60, completion_tokens=40, total_tokens=100),
    )


def _mock_fetcher(handler: Any) -> BriefingDataFetcher:
    transport = httpx.MockTransport(handler)
    client = httpx.AsyncClient(transport=transport)
    return BriefingDataFetcher(http_client=client)


def _build_client(
    tmp_path: Path,
    fake_sarvam: FakeSarvamClient,
    fetcher: BriefingDataFetcher,
    *,
    tts_model_raw: str | None = None,
    rate_limit: str = "20/minute",
) -> TestClient:
    settings = Settings(
        sarvam_api_key="test-key-never-logged",
        sarvam_tts_model_raw=tts_model_raw,
        db_path=tmp_path / "rambl_p2.db",
        rate_limit=rate_limit,
    )
    pipeline = SarvamPipeline(settings=settings, client=fake_sarvam)
    seed_sample_profiles(settings.db_path)
    app = create_app(settings=settings, pipeline=pipeline, fetcher=fetcher)
    return TestClient(app)


def test_migration_preserves_existing_tasks_and_defaults_profile(tmp_path: Path) -> None:
    db_path = tmp_path / "legacy.db"
    conn = sqlite3.connect(str(db_path))
    conn.execute(
        """
        CREATE TABLE tasks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            when_bucket TEXT NOT NULL,
            due_hint TEXT NOT NULL DEFAULT '',
            priority TEXT NOT NULL DEFAULT 'normal',
            done INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL
        )
        """
    )
    conn.execute(
        """
        INSERT INTO tasks (title, when_bucket, due_hint, priority, done, created_at)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        ("Commit Wardrobe changes", "today", "", "high", 0, "2026-12-25T10:00:00+05:30"),
    )
    conn.execute(
        """
        INSERT INTO tasks (title, when_bucket, due_hint, priority, done, created_at)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        ("Email referee", "tomorrow", "morning", "normal", 0, "2026-12-25T10:05:00+05:30"),
    )
    conn.commit()
    conn.close()

    # Run migration twice to confirm idempotency (creates only fallback profile for orphan tasks)
    db.init_db(db_path)
    db.init_db(db_path)

    profiles = db.list_profiles(db_path)
    assert {p.id for p in profiles} == {"student"}
    assert len(profiles) == 1

    tasks = db.list_tasks(db_path, profile_id="student")
    assert len(tasks) == 2
    assert all(t.profile_id == "student" for t in tasks)
    assert all(t.reminder_at is None for t in tasks)
    assert {t.title for t in tasks} == {"Commit Wardrobe changes", "Email referee"}


@pytest.mark.asyncio
async def test_reminder_extraction_explicit_time_ist_and_no_time_null(tmp_path: Path) -> None:
    ref_now = datetime(2026, 12, 25, 15, 0, 0, tzinfo=IST)

    # Pure helper checks
    assert (
        resolve_spoken_reminder_at("repu morning 9 ki", "tomorrow", reference_now=ref_now)
        == "2026-12-26T09:00:00+05:30"
    )
    assert (
        resolve_spoken_reminder_at("ivvala evening 6 ki", "today", reference_now=ref_now)
        == "2026-12-25T18:00:00+05:30"
    )
    assert resolve_spoken_reminder_at("repu morning", "tomorrow", reference_now=ref_now) is None
    assert resolve_spoken_reminder_at("buy 2 notebooks", "later", reference_now=ref_now) is None

    # Pipeline extraction with LLM omitting reminder_at for one task and returning null for untimed
    fake = FakeSarvamClient(
        chat_outcomes=[
            _chat_response(
                json.dumps(
                    [
                        {
                            "title": "Call supplier",
                            "when": "tomorrow",
                            "due_hint": "morning 9 ki",
                            "priority": "high",
                            "reminder_at": None,
                        },
                        {
                            "title": "Check stock",
                            "when": "today",
                            "due_hint": "evening 6 ki",
                            "priority": "normal",
                            "reminder_at": "2026-12-25T18:00:00+05:30",
                        },
                        {
                            "title": "Clean desk",
                            "when": "later",
                            "due_hint": "",
                            "priority": "normal",
                            "reminder_at": None,
                        },
                    ]
                )
            )
        ]
    )
    settings = Settings(sarvam_api_key="test-key", db_path=tmp_path / "r.db")
    pipeline = SarvamPipeline(settings=settings, client=fake)

    extracted, fallback = await pipeline.extract_tasks(
        "repu morning 9 ki supplier call, ivvala evening 6 ki stock check, later clean desk",
        reference_now=ref_now,
    )
    assert fallback is False
    assert extracted[0].reminder_at == "2026-12-26T09:00:00+05:30"
    assert extracted[1].reminder_at == "2026-12-25T18:00:00+05:30"
    assert extracted[2].reminder_at is None


def test_overdue_computation_across_ist_midnight_boundary() -> None:
    # Created at 2026-12-25 18:20 UTC == 2026-12-25 23:50 IST
    created_utc = "2026-12-25T18:20:00+00:00"

    # 2026-12-25 23:59 IST -> still same IST day, NOT overdue
    before_midnight_ist = datetime(2026, 12, 25, 23, 59, 0, tzinfo=IST)
    assert (
        is_task_overdue(
            when="today",
            done=False,
            created_at=created_utc,
            reminder_at=None,
            reference_now=before_midnight_ist,
        )
        is False
    )

    # 2026-12-26 00:01 IST (still 2026-12-25 18:31 UTC!) -> crossed IST midnight, OVERDUE
    after_midnight_ist = datetime(2026, 12, 26, 0, 1, 0, tzinfo=IST)
    assert (
        is_task_overdue(
            when="today",
            done=False,
            created_at=created_utc,
            reminder_at=None,
            reference_now=after_midnight_ist,
        )
        is True
    )

    # Completed task is never overdue
    assert (
        is_task_overdue(
            when="today",
            done=True,
            created_at=created_utc,
            reminder_at=None,
            reference_now=after_midnight_ist,
        )
        is False
    )

    # Past reminder_at makes an open task overdue even on the same day
    assert (
        is_task_overdue(
            when="later",
            done=False,
            created_at="2026-12-25T10:00:00+05:30",
            reminder_at="2026-12-25T18:00:00+05:30",
            reference_now=datetime(2026, 12, 25, 18, 5, 0, tzinfo=IST),
        )
        is True
    )
    assert (
        is_task_overdue(
            when="later",
            done=False,
            created_at="2026-12-25T10:00:00+05:30",
            reminder_at="2026-12-25T18:00:00+05:30",
            reference_now=datetime(2026, 12, 25, 17, 55, 0, tzinfo=IST),
        )
        is False
    )


def test_bullion_parser_and_day_change_percent_math() -> None:
    # (114914 - 113654) / 113654 * 100 = 1.1086... -> 1.11
    assert compute_day_change_pct(DHARUN_GOLD916_HISTORY_FIXTURE["data"]["rates"]) == 1.11
    # (147800 - 144900) / 144900 * 100 = 2.0013... -> 2.0
    assert compute_day_change_pct(DHARUN_SILVER999_HISTORY_FIXTURE["data"]["rates"]) == 2.0

    parsed = parse_dharun_bullion(
        DHARUN_SPOT_FIXTURE,
        gold916_history=DHARUN_GOLD916_HISTORY_FIXTURE["data"]["rates"],
        gold999_history=DHARUN_GOLD999_HISTORY_FIXTURE["data"]["rates"],
        silver999_history=DHARUN_SILVER999_HISTORY_FIXTURE["data"]["rates"],
        fetched_at="2026-12-25T10:00:00+00:00",
    )
    assert parsed["source"] == "IBJA via India API"
    assert parsed["note"] == "Excl. GST & making charges"
    assert parsed["is_estimate"] is False
    assert parsed["gold_22k"]["per_10g"] == 114914.0
    assert parsed["gold_22k"]["per_gram"] == 11491.4
    assert parsed["gold_22k"]["change_pct"] == 1.11
    assert parsed["gold_24k"]["per_10g"] == 125452.0
    assert parsed["gold_24k"]["per_gram"] == 12545.2
    assert parsed["silver_999"]["per_kg"] == 147800.0
    assert parsed["silver_999"]["change_pct"] == 2.0

    fallback = parse_goldprice_earth(
        GOLDPRICE_EARTH_FIXTURE, fetched_at="2026-12-25T10:00:00+00:00"
    )
    assert fallback["is_estimate"] is True
    assert fallback["source_url"] == "https://goldprice.earth"
    assert fallback["gold_22k"]["per_gram"] == 11978.9
    assert fallback["gold_22k"]["per_10g"] == 119789.0
    assert fallback["gold_24k"]["per_gram"] == 13067.89
    assert fallback["silver_999"] is None


def test_hn_merge_dedupe_and_top_3_ranking() -> None:
    ref = datetime(2026, 12, 25, 18, 0, 0, tzinfo=UTC)
    now_ts = int(ref.timestamp())

    q1 = [
        {
            "objectID": "101",
            "title": "Ask HN: New open LLM benchmarks",
            "points": 90,
            "created_at_i": now_ts - 7200,
        },
        {
            "objectID": "102",
            "title": "Fast AI agent sandbox",
            "points": 45,
            "created_at_i": now_ts - 3600,
            "url": "https://example.com/agent",
        },
    ]
    q2 = [
        # Duplicate of 101 with higher points -> should keep higher points once
        {
            "objectID": "101",
            "title": "Ask HN: New open LLM benchmarks",
            "points": 120,
            "created_at_i": now_ts - 7200,
        },
        {
            "objectID": "103",
            "title": "Local inference at 300 tok/s",
            "points": 210,
            "created_at_i": now_ts - 10800,
            "url": "https://example.com/fast",
        },
    ]
    q3 = [
        {
            "objectID": "104",
            "title": "Unsafe scheme test story",
            "points": 75,
            "created_at_i": now_ts - 1800,
            "url": "javascript:alert(1)",
        },
        {
            "objectID": "105",
            "title": "Lower ranked story",
            "points": 30,
            "created_at_i": now_ts - 1200,
            "url": "https://example.com/low",
        },
    ]

    top = merge_hn_stories([q1, q2, q3], reference_now=ref, limit=3)
    assert [s["object_id"] for s in top] == ["103", "101", "104"]
    assert top[0]["points"] == 210
    assert top[1]["points"] == 120
    # Ask HN without url falls back to HN item link
    assert top[1]["url"] == "https://news.ycombinator.com/item?id=101"
    # Non-http URL is sanitized back to HN item link
    assert top[2]["url"] == "https://news.ycombinator.com/item?id=104"


def test_briefing_number_guard_rejects_altered_price_and_falls_back(tmp_path: Path) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.startswith(DHARUN_HISTORY_URL):
            metal = request.url.params.get("metal")
            purity = request.url.params.get("purity")
            if metal == "gold" and purity == "916":
                return httpx.Response(200, json=DHARUN_GOLD916_HISTORY_FIXTURE)
            if metal == "gold" and purity == "999":
                return httpx.Response(200, json=DHARUN_GOLD999_HISTORY_FIXTURE)
            return httpx.Response(200, json=DHARUN_SILVER999_HISTORY_FIXTURE)
        if url.startswith(DHARUN_BULLION_URL):
            return httpx.Response(200, json=DHARUN_SPOT_FIXTURE)
        return httpx.Response(404)

    # LLM hallucinates 115999 instead of 114914
    hallucinated_llm = (
        "గుడ్ మార్నింగ్! IBJA via India API ప్రకారం 22K gold 10g Rs 115999, "
        "24K gold 10g Rs 125452, silver 1kg Rs 147800."
    )
    fake_sarvam = FakeSarvamClient(
        chat_outcomes=[_chat_response(hallucinated_llm)],
        tts_warnings=["sample_warning_logged"],
    )
    fetcher = _mock_fetcher(handler)

    with _build_client(tmp_path, fake_sarvam, fetcher) as client:
        resp = client.post("/api/briefing", json={"profile_id": "jewellery"})
        assert resp.status_code == 200
        body = resp.json()

        assert body["profile_id"] == "jewellery"
        assert "115999" not in body["spoken_text"]
        assert "114914" in body["spoken_text"]
        assert "125452" in body["spoken_text"]
        assert "147800" in body["spoken_text"]
        assert body["audio_base64"] == FAKE_WAV_B64
        assert body["cached"] is False
        assert len(body["cards"]) == 2
        assert body["cards"][0]["source"] == "IBJA via India API"
        assert body["cards"][0]["stale"] is False

        # Second call with identical state hits briefing audio cache
        resp2 = client.post("/api/briefing", json={"profile_id": "jewellery"})
        assert resp2.status_code == 200
        assert resp2.json()["cached"] is True
        assert len(fake_sarvam.tts_calls) == 1


def test_deterministic_briefing_templates_pass_number_and_language_guards() -> None:
    jewellery = ProfileOut(
        id="jewellery",
        name="Jewellery Business",
        language_code="te-IN",
        briefing_kind="bullion",
    )
    bullion_data = parse_dharun_bullion(
        DHARUN_SPOT_FIXTURE,
        gold916_history=DHARUN_GOLD916_HISTORY_FIXTURE["data"]["rates"],
        gold999_history=DHARUN_GOLD999_HISTORY_FIXTURE["data"]["rates"],
        silver999_history=DHARUN_SILVER999_HISTORY_FIXTURE["data"]["rates"],
        fetched_at="2026-12-25T10:00:00+00:00",
    )
    sample_tasks = [
        TaskOut(
            id=1,
            title="Call karigar",
            when="today",
            due_hint="",
            priority="high",
            done=False,
            created_at="2026-12-24T10:00:00+05:30",
            profile_id="jewellery",
            reminder_at=None,
            overdue=True,
        )
    ]
    facts = build_briefing_facts(
        profile=jewellery,
        tasks=sample_tasks,
        external_result=FetchResult(
            payload=bullion_data,
            fetched_at="2026-12-25T10:00:00+00:00",
            stale=False,
            unavailable=False,
        ),
    )
    ok, reason = verify_briefing_output(facts.deterministic_script, facts)
    assert ok is True, f"Deterministic bullion template failed guard: {reason}"

    # Sign flip check: +1.11% altered to -1.11% must fail
    flipped = facts.deterministic_script.replace("+1.11%", "-1.11%")
    ok_flip, reason_flip = verify_briefing_output(flipped, facts)
    assert ok_flip is False
    assert "sign_mismatch" in reason_flip


def test_stale_cache_served_on_failure_and_unavailable_card_when_no_cache(tmp_path: Path) -> None:
    def always_503(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(503, text="upstream down")

    # Case 1: Stale cache exists (>30 min old) -> served with stale=True and original fetched_at
    db_path_stale = tmp_path / "stale" / "rambl.db"
    seed_sample_profiles(db_path_stale)
    old_fetched = (datetime.now(UTC) - timedelta(hours=2)).isoformat(timespec="seconds")
    cached_bullion = parse_dharun_bullion(
        DHARUN_SPOT_FIXTURE,
        gold916_history=DHARUN_GOLD916_HISTORY_FIXTURE["data"]["rates"],
        gold999_history=DHARUN_GOLD999_HISTORY_FIXTURE["data"]["rates"],
        silver999_history=DHARUN_SILVER999_HISTORY_FIXTURE["data"]["rates"],
        fetched_at=old_fetched,
    )
    db.set_briefing_cache(db_path_stale, BULLION_CACHE_KEY, cached_bullion, old_fetched)

    settings_stale = Settings(sarvam_api_key="test-key", db_path=db_path_stale)
    fake_sarvam_1 = FakeSarvamClient(chat_outcomes=[_chat_response(None)])
    app_stale = create_app(
        settings=settings_stale,
        pipeline=SarvamPipeline(settings_stale, client=fake_sarvam_1),
        fetcher=_mock_fetcher(always_503),
    )
    with TestClient(app_stale) as client:
        resp = client.post("/api/briefing", json={"profile_id": "jewellery"})
        assert resp.status_code == 200
        body = resp.json()
        assert body["cards"][0]["stale"] is True
        assert body["cards"][0]["fetched_at"] == old_fetched
        assert "114914" in body["spoken_text"]

    # Case 2: No cache and primary+fallback fail -> unavailable card, tasks still spoken
    db_path_empty = tmp_path / "empty" / "rambl.db"
    seed_sample_profiles(db_path_empty)
    db.insert_tasks(
        db_path_empty,
        [ExtractedTask(title="Check hallmark invoices", when="today", priority="high")],
        profile_id="jewellery",
    )
    settings_empty = Settings(sarvam_api_key="test-key", db_path=db_path_empty)
    fake_sarvam_2 = FakeSarvamClient(chat_outcomes=[_chat_response(None)])
    app_empty = create_app(
        settings=settings_empty,
        pipeline=SarvamPipeline(settings_empty, client=fake_sarvam_2),
        fetcher=_mock_fetcher(always_503),
    )
    with TestClient(app_empty) as client:
        resp = client.post("/api/briefing", json={"profile_id": "jewellery"})
        assert resp.status_code == 200
        body = resp.json()
        assert len(body["cards"]) == 1
        assert "unavailable" in body["cards"][0]["title"].lower()
        assert "Check hallmark invoices" in body["spoken_text"]


def test_bullion_fallback_to_goldprice_earth_when_primary_fails_and_no_cache(
    tmp_path: Path,
) -> None:
    def fallback_handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.startswith(GOLDPRICE_EARTH_URL):
            assert "Rambl/" in request.headers.get("User-Agent", "")
            return httpx.Response(200, json=GOLDPRICE_EARTH_FIXTURE)
        return httpx.Response(503)

    fake_sarvam = FakeSarvamClient(chat_outcomes=[_chat_response(None)])
    with _build_client(tmp_path, fake_sarvam, _mock_fetcher(fallback_handler)) as client:
        resp = client.post("/api/briefing", json={"profile_id": "jewellery"})
        assert resp.status_code == 200
        body = resp.json()
        assert len(body["cards"]) == 1
        assert body["cards"][0]["source_url"] == "https://goldprice.earth"
        assert "estimate" in body["cards"][0]["source"].lower()
        assert "119789" in body["spoken_text"]


def test_digest_and_briefing_language_instruction_and_devanagari_guard(tmp_path: Path) -> None:
    def hn_handler(request: httpx.Request) -> httpx.Response:
        if str(request.url).startswith(HN_ALGOLIA_URL):
            return httpx.Response(
                200,
                json={
                    "hits": [
                        {
                            "objectID": "901",
                            "title": "New reasoning LLM benchmark",
                            "points": 88,
                            "created_at_i": int(datetime.now(UTC).timestamp()) - 3600,
                            "url": "https://example.com/llm",
                        }
                    ]
                },
            )
        return httpx.Response(404)

    devanagari_drift = "नमस्ते! आज आपके पास 1 task है और Hacker News पर 88 points वाली story है।"
    fake_sarvam = FakeSarvamClient(
        chat_outcomes=[
            # 1: text-tasks extraction
            _chat_response(
                json.dumps(
                    [
                        {
                            "title": "Submit ML assignment",
                            "when": "today",
                            "due_hint": "",
                            "priority": "high",
                            "reminder_at": None,
                        }
                    ]
                )
            ),
            # 2: digest drifts into Hindi Devanagari -> must fall back to Telugu-English
            _chat_response(devanagari_drift),
            # 3: briefing drifts into Hindi Devanagari -> must fall back to Telugu-English
            _chat_response(devanagari_drift),
        ]
    )

    with _build_client(tmp_path, fake_sarvam, _mock_fetcher(hn_handler)) as client:
        add_resp = client.post(
            "/api/text-tasks",
            json={"text": "ivvala ML assignment submit cheyyali", "profile_id": "student"},
        )
        assert add_resp.status_code == 200

        digest_resp = client.post("/api/digest", json={"profile_id": "student"})
        assert digest_resp.status_code == 200
        digest_text = digest_resp.json()["digest_text"]
        assert not contains_devanagari(digest_text)

        briefing_resp = client.post("/api/briefing", json={"profile_id": "student"})
        assert briefing_resp.status_code == 200
        spoken_text = briefing_resp.json()["spoken_text"]
        assert not contains_devanagari(spoken_text)
        assert "Submit ML assignment" in spoken_text
        assert "88" in spoken_text

        # Both digest & briefing prompts explicitly instruct Telugu-English & forbid Devanagari
        digest_sys = fake_sarvam.chat_calls[1]["messages"][0]["content"]
        briefing_sys = fake_sarvam.chat_calls[2]["messages"][0]["content"]
        assert "Telugu" in digest_sys and "NEVER output Hindi or Devanagari" in digest_sys
        assert "Telugu" in briefing_sys and "NEVER output Hindi or Devanagari" in briefing_sys


def test_unknown_profile_rejected_and_profile_scoping_and_reminder_patch(tmp_path: Path) -> None:
    def empty_hn(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"hits": []})

    fake_sarvam = FakeSarvamClient(
        chat_outcomes=[
            _chat_response(
                json.dumps(
                    [
                        {
                            "title": "Verify 22K hallmark tag",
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
    with _build_client(tmp_path, fake_sarvam, _mock_fetcher(empty_hn)) as client:
        profiles = client.get("/api/profiles").json()["profiles"]
        assert {p["id"] for p in profiles} == {"student", "jewellery"}

        # Unknown profile rejected across all profile-scoped endpoints
        assert client.get("/api/tasks?profile_id=unknown").status_code == 422
        assert (
            client.post(
                "/api/text-tasks", json={"text": "hello", "profile_id": "unknown"}
            ).status_code
            == 422
        )
        assert (
            client.post(
                "/api/voice-tasks",
                data={"profile_id": "unknown"},
                files={"file": ("clip.wav", b"RIFFdata", "audio/wav")},
            ).status_code
            == 422
        )
        assert client.post("/api/digest", json={"profile_id": "unknown"}).status_code == 422
        assert client.post("/api/briefing", json={"profile_id": "unknown"}).status_code == 422

        # Profile scoping isolates jewellery vs student tasks
        created = client.post(
            "/api/text-tasks",
            json={"text": "Verify 22K hallmark tag", "profile_id": "jewellery"},
        )
        assert created.status_code == 200
        task_id = created.json()["tasks"][0]["id"]

        assert len(client.get("/api/tasks?profile_id=jewellery").json()["tasks"]) == 1
        assert len(client.get("/api/tasks?profile_id=student").json()["tasks"]) == 0

        # PATCH reminder_at set and clear
        patched = client.patch(
            f"/api/tasks/{task_id}",
            json={"reminder_at": "2026-12-26T09:00:00+05:30"},
        )
        assert patched.status_code == 200
        assert patched.json()["reminder_at"] == "2026-12-26T09:00:00+05:30"
        assert patched.json()["done"] is False

        cleared = client.patch(f"/api/tasks/{task_id}", json={"reminder_at": None})
        assert cleared.status_code == 200
        assert cleared.json()["reminder_at"] is None


def test_briefing_rate_limit_returns_429(tmp_path: Path) -> None:
    def empty_hn(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"hits": []})

    fake_sarvam = FakeSarvamClient()
    with _build_client(
        tmp_path, fake_sarvam, _mock_fetcher(empty_hn), rate_limit="2/minute"
    ) as client:
        r1 = client.post("/api/briefing", json={"profile_id": "student"})
        r2 = client.post("/api/briefing", json={"profile_id": "student"})
        r3 = client.post("/api/briefing", json={"profile_id": "student"})
        assert r1.status_code == 200
        assert r2.status_code == 200
        assert r3.status_code == 429
        assert "Too many requests" in r3.json()["detail"]


def test_tts_timeouts_beta_90s_vs_flash_30s_and_warnings_logged_without_text(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    def empty_hn(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"hits": []})

    # Flash -> 30s timeout
    fake_flash = FakeSarvamClient(tts_warnings=["flash_test_warning"])
    with caplog.at_level(logging.INFO):
        with _build_client(
            tmp_path / "f", fake_flash, _mock_fetcher(empty_hn), tts_model_raw=None
        ) as client:
            resp = client.post("/api/briefing", json={"profile_id": "student"})
            assert resp.status_code == 200
            assert fake_flash.tts_calls[0]["request_options"]["timeout_in_seconds"] == (
                TTS_TIMEOUT_FLASH_SECONDS
            )
            assert "req-tts-p2" in caplog.text
            assert "flash_test_warning" in caplog.text

    # Beta env model -> 90s timeout, env value absent from logs
    caplog.clear()
    canary = "bulbul:env-private-timeout-check"
    fake_beta = FakeSarvamClient()
    with caplog.at_level(logging.INFO):
        with _build_client(
            tmp_path / "b", fake_beta, _mock_fetcher(empty_hn), tts_model_raw=canary
        ) as client:
            resp = client.post("/api/briefing", json={"profile_id": "student"})
            assert resp.status_code == 200
            assert fake_beta.tts_calls[0]["request_options"]["timeout_in_seconds"] == (
                TTS_TIMEOUT_BETA_SECONDS
            )
            assert canary not in caplog.text
            assert "tts_model: beta" in caplog.text
