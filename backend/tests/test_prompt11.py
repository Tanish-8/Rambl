"""Mocked tests for Prompt 11: Khata confirm-before-save, edit/cancel/undo, and demo reset."""

from __future__ import annotations

import base64
import json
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
        usage=SimpleNamespace(prompt_tokens=45, completion_tokens=30, total_tokens=75),
    )


def _stt_response(transcript: str, language_code: str = "te-IN") -> Any:
    return SimpleNamespace(transcript=transcript, language_code=language_code)


def _tts_response(audio_b64: str = FAKE_WAV_B64) -> Any:
    return SimpleNamespace(audios=[audio_b64], request_id="req-p11", warnings=None)


def _prism_response(choice: str, prob: float = 0.94) -> Any:
    return SimpleNamespace(
        model=PRISM_MODEL,
        answers={"intent": SimpleNamespace(choice=choice, probabilities={choice: prob})},
    )


class ScriptedSarvamClient:
    """Async Sarvam mock for Prompt 11 khata confirm/undo & demo reset tests."""

    def __init__(
        self,
        *,
        stt_outcomes: list[Any] | None = None,
        chat_outcomes: list[Any] | None = None,
        prism_outcomes: list[Any] | None = None,
    ) -> None:
        self._stt_outcomes = list(stt_outcomes or [])
        self._chat_outcomes = list(chat_outcomes or [])
        self._prism_outcomes = list(prism_outcomes or [])
        self.speech_to_text = SimpleNamespace(transcribe=self._transcribe)
        self.chat = SimpleNamespace(completions=self._completions)
        self.text_to_speech = SimpleNamespace(convert=self._convert)
        self.decisions = SimpleNamespace(create=self._decisions_create)

    async def _transcribe(self, **_kwargs: Any) -> Any:
        if not self._stt_outcomes:
            return _stt_response("ivvala 5000 sales ayyayi")
        return self._stt_outcomes.pop(0)

    async def _completions(self, **_kwargs: Any) -> Any:
        if not self._chat_outcomes:
            return _chat_response(json.dumps({"tasks": [], "ledger_entries": []}))
        return self._chat_outcomes.pop(0)

    async def _convert(self, **_kwargs: Any) -> Any:
        return _tts_response()

    async def _decisions_create(self, **_kwargs: Any) -> Any:
        if self._prism_outcomes:
            return self._prism_outcomes.pop(0)
        return _prism_response("khata", 0.92)


def _mock_fetcher() -> BriefingDataFetcher:
    transport = httpx.MockTransport(lambda _req: httpx.Response(200, json={"hits": []}))
    return BriefingDataFetcher(http_client=httpx.AsyncClient(transport=transport))


def _build_client(
    tmp_path: Path,
    fake: ScriptedSarvamClient,
    *,
    demo_mode: bool = False,
) -> TestClient:
    settings = Settings(
        sarvam_api_key="test-key-not-real",
        sarvam_tts_model_raw=None,
        sarvam_tts_speaker=None,
        db_path=tmp_path / "rambl_p11.db",
        rate_limit="200/minute",
        demo_mode=demo_mode,
    )
    pipeline = SarvamPipeline(settings, client=fake)
    seed_sample_profiles(settings.db_path)
    app = create_app(settings=settings, pipeline=pipeline, fetcher=_mock_fetcher())
    return TestClient(app)


def test_khata_proposal_no_write_until_confirm_edit_amount_and_cancel(tmp_path: Path) -> None:
    """Business khata capture holds proposal (0 DB writes), supports amount edit & cancel."""
    fake = ScriptedSarvamClient(
        stt_outcomes=[
            _stt_response("ivvala 1500 expense tea packaging"),
        ],
        chat_outcomes=[
            # 1. Text capture where STT misheard 2,000 as 20,000
            _chat_response(
                json.dumps(
                    {
                        "tasks": [],
                        "ledger_entries": [
                            {
                                "kind": "sale",
                                "amount_inr": 5000,
                                "party_name": None,
                                "note": "counter sales",
                            },
                            {
                                "kind": "udhaar_given",
                                "amount_inr": 20000,
                                "party_name": "Ramesh",
                                "note": "ring balance",
                            },
                        ],
                    }
                )
            ),
            # 2. Voice capture to be cancelled
            _chat_response(
                json.dumps(
                    {
                        "tasks": [],
                        "ledger_entries": [
                            {
                                "kind": "expense",
                                "amount_inr": 1500,
                                "party_name": None,
                                "note": "tea packaging",
                            }
                        ],
                    }
                )
            ),
        ],
    )

    with _build_client(tmp_path, fake) as client:
        # 1. Text capture with confirm_khata=True -> pending proposal, ZERO DB writes
        resp = client.post(
            "/api/text-tasks",
            json={
                "text": "ivvala 5000 sales ayyayi, Ramesh ki 20000 udhaar",
                "profile_id": "jewellery",
                "confirm_khata": True,
            },
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["ledger_entries"] == []
        proposal = body["pending_khata_proposal"]
        assert proposal is not None
        assert proposal["saved_tasks_count"] == 0
        assert len(proposal["entries"]) == 2
        assert proposal["entries"][0]["kind"] == "sale"
        assert proposal["entries"][0]["amount_inr"] == 5000
        assert proposal["entries"][1]["kind"] == "udhaar_given"
        assert proposal["entries"][1]["party_name"] == "Ramesh"
        assert proposal["entries"][1]["amount_inr"] == 20000

        # DB must still be completely empty before confirmation
        before = client.get("/api/ledger?profile_id=jewellery").json()
        assert before["entries"] == []
        assert before["summary"]["today_sales_inr"] == 0
        assert before["summary"]["total_udhaar_outstanding_inr"] == 0

        # Invalid amount override (0) is rejected with 422
        bad = client.post(
            "/api/khata/capture/confirm",
            json={
                "proposal_id": proposal["proposal_id"],
                "overrides": [{"index": 1, "amount_inr": 0}],
            },
        )
        assert bad.status_code == 422

        # Confirm with edited amount (20,000 -> 2,000)
        confirmed = client.post(
            "/api/khata/capture/confirm",
            json={
                "proposal_id": proposal["proposal_id"],
                "overrides": [{"index": 1, "amount_inr": 2000}],
            },
        )
        assert confirmed.status_code == 200
        conf_body = confirmed.json()
        assert conf_body["pending_khata_proposal"] is None
        assert len(conf_body["ledger_entries"]) == 2
        assert conf_body["confirmation_audio_base64"] == FAKE_WAV_B64

        after = client.get("/api/ledger?profile_id=jewellery").json()
        assert len(after["entries"]) == 2
        assert after["summary"]["today_sales_inr"] == 5000
        assert after["summary"]["total_udhaar_outstanding_inr"] == 2000
        assert after["summary"]["udhaar_by_party"][0]["party_name"] == "Ramesh"
        assert after["summary"]["udhaar_by_party"][0]["outstanding_inr"] == 2000

        # Re-confirming consumed proposal fails cleanly with 404
        dup = client.post(
            "/api/khata/capture/confirm",
            json={"proposal_id": proposal["proposal_id"]},
        )
        assert dup.status_code == 404

        # 2. Voice capture with confirm_khata=true -> Cancel leaves ledger untouched
        voice_resp = client.post(
            "/api/voice-tasks",
            files={"file": ("note.webm", b"fake-audio-bytes", "audio/webm")},
            data={"profile_id": "jewellery", "confirm_khata": "true"},
        )
        assert voice_resp.status_code == 200
        v_prop = voice_resp.json()["pending_khata_proposal"]
        assert v_prop is not None
        assert len(v_prop["entries"]) == 1
        assert v_prop["entries"][0]["kind"] == "expense"

        cancel_resp = client.post(
            "/api/khata/capture/cancel",
            json={"proposal_id": v_prop["proposal_id"]},
        )
        assert cancel_resp.status_code == 200
        assert cancel_resp.json()["deleted"] is True

        # Still only the 2 previously confirmed entries; no expense saved
        final_ledger = client.get("/api/ledger?profile_id=jewellery").json()
        assert len(final_ledger["entries"]) == 2
        assert final_ledger["summary"]["today_expenses_inr"] == 0


def test_khata_mixed_rambl_saves_task_immediately_and_unclear_amount_skips_proposal(
    tmp_path: Path,
) -> None:
    """Mixed task+khata saves task immediately while khata waits; unclear amount skips proposal."""
    fake = ScriptedSarvamClient(
        prism_outcomes=[_prism_response("mixed", 0.91), _prism_response("khata", 0.90)],
        chat_outcomes=[
            # 1. Mixed rambl: 1 task + 1 sale
            _chat_response(
                json.dumps(
                    {
                        "tasks": [
                            {
                                "title": "Order new stock",
                                "when": "tomorrow",
                                "due_hint": "morning",
                                "priority": "normal",
                                "reminder_at": None,
                            }
                        ],
                        "ledger_entries": [
                            {
                                "kind": "sale",
                                "amount_inr": 5000,
                                "party_name": None,
                                "note": "morning counter",
                            }
                        ],
                    }
                )
            ),
            # 2. Unclear amount (no number in transcript; LLM guesses 1500 -> rejected)
            _chat_response(
                json.dumps(
                    {
                        "tasks": [],
                        "ledger_entries": [
                            {
                                "kind": "udhaar_given",
                                "amount_inr": 1500,
                                "party_name": "Suresh",
                                "note": "bangle balance",
                            }
                        ],
                    }
                )
            ),
        ],
    )

    with _build_client(tmp_path, fake) as client:
        # 1. Mixed rambl
        mix = client.post(
            "/api/text-tasks",
            json={
                "text": "ivvala 5000 sales ayyayi, repu morning stock order cheyyali",
                "profile_id": "jewellery",
                "confirm_khata": True,
            },
        )
        assert mix.status_code == 200
        mix_body = mix.json()
        # Task saved IMMEDIATELY
        assert len(mix_body["tasks"]) == 1
        assert mix_body["tasks"][0]["title"] == "Order new stock"
        assert len(client.get("/api/tasks?profile_id=jewellery").json()["tasks"]) == 1
        # Khata WAITS on proposal (0 ledger rows in DB)
        assert mix_body["ledger_entries"] == []
        prop = mix_body["pending_khata_proposal"]
        assert prop is not None
        assert prop["saved_tasks_count"] == 1
        assert client.get("/api/ledger?profile_id=jewellery").json()["entries"] == []

        # Cancelling khata keeps the already-saved task intact
        client.post("/api/khata/capture/cancel", json={"proposal_id": prop["proposal_id"]})
        assert len(client.get("/api/tasks?profile_id=jewellery").json()["tasks"]) == 1
        assert client.get("/api/ledger?profile_id=jewellery").json()["entries"] == []

        # 2. Unclear amount -> clarify task saved immediately, NO khata proposal
        unclear = client.post(
            "/api/text-tasks",
            json={
                "text": "Suresh ki konchem udhaar ichanu",
                "profile_id": "jewellery",
                "confirm_khata": True,
            },
        )
        assert unclear.status_code == 200
        u_body = unclear.json()
        assert u_body["pending_khata_proposal"] is None
        assert u_body["ledger_entries"] == []
        assert len(u_body["tasks"]) == 1
        assert "clarify khata amount" in u_body["tasks"][0]["title"].lower()
        assert client.get("/api/ledger?profile_id=jewellery").json()["entries"] == []


def test_khata_repayment_reduces_dues_and_undo_with_isolation(tmp_path: Path) -> None:
    """Repayment ('Ramesh 500 ichadu') reduces dues on confirm; Undo deletes scoped entries only."""
    fake = ScriptedSarvamClient(
        chat_outcomes=[
            # 1. Initial udhaar given
            _chat_response(
                json.dumps(
                    {
                        "tasks": [],
                        "ledger_entries": [
                            {
                                "kind": "udhaar_given",
                                "amount_inr": 2000,
                                "party_name": "Ramesh",
                                "note": "chain credit",
                            }
                        ],
                    }
                )
            ),
            # 2. Repayment ("Ramesh 500 ichadu")
            _chat_response(
                json.dumps(
                    {
                        "tasks": [],
                        "ledger_entries": [
                            {
                                "kind": "udhaar_received",
                                "amount_inr": 500,
                                "party_name": "Ramesh",
                                "note": "cash repayment",
                            }
                        ],
                    }
                )
            ),
            # 3. Second entry to test Undo
            _chat_response(
                json.dumps(
                    {
                        "tasks": [],
                        "ledger_entries": [
                            {
                                "kind": "sale",
                                "amount_inr": 3500,
                                "party_name": None,
                                "note": "silver coins",
                            }
                        ],
                    }
                )
            ),
            # 4. Student capture with confirm_khata=True never proposes khata
            _chat_response(
                json.dumps(
                    [
                        {
                            "title": "Finish OS lab report",
                            "when": "today",
                            "due_hint": "",
                            "priority": "normal",
                            "reminder_at": None,
                        }
                    ]
                )
            ),
        ],
    )

    with _build_client(tmp_path, fake) as client:
        # Step 1: Give 2,000 udhaar to Ramesh and confirm
        g = client.post(
            "/api/text-tasks",
            json={
                "text": "Ramesh ki 2000 udhaar ichanu",
                "profile_id": "jewellery",
                "confirm_khata": True,
            },
        ).json()
        g_conf = client.post(
            "/api/khata/capture/confirm",
            json={"proposal_id": g["pending_khata_proposal"]["proposal_id"]},
        ).json()
        ramesh_given_id = g_conf["ledger_entries"][0]["id"]
        assert (
            client.get("/api/ledger?profile_id=jewellery").json()["summary"][
                "total_udhaar_outstanding_inr"
            ]
            == 2000
        )

        # Step 2: Repayment "Ramesh 500 ichadu" -> udhaar_received proposal
        rep = client.post(
            "/api/text-tasks",
            json={
                "text": "Ramesh 500 ichadu",
                "profile_id": "jewellery",
                "confirm_khata": True,
            },
        ).json()
        rep_prop = rep["pending_khata_proposal"]
        assert rep_prop is not None
        assert rep_prop["entries"][0]["kind"] == "udhaar_received"
        assert rep_prop["entries"][0]["party_name"] == "Ramesh"
        assert rep_prop["entries"][0]["amount_inr"] == 500
        # Before confirm, dues is still 2,000
        assert (
            client.get("/api/ledger?profile_id=jewellery").json()["summary"][
                "total_udhaar_outstanding_inr"
            ]
            == 2000
        )

        # After confirm, dues reduces to 1,500
        client.post(
            "/api/khata/capture/confirm",
            json={"proposal_id": rep_prop["proposal_id"]},
        )
        summary = client.get("/api/ledger?profile_id=jewellery").json()["summary"]
        assert summary["total_udhaar_outstanding_inr"] == 1500
        assert summary["udhaar_by_party"][0]["party_name"] == "Ramesh"
        assert summary["udhaar_by_party"][0]["outstanding_inr"] == 1500

        # Step 3: Confirm a sale entry, then Undo it
        s = client.post(
            "/api/text-tasks",
            json={
                "text": "ivvala 3500 sales silver coins",
                "profile_id": "jewellery",
                "confirm_khata": True,
            },
        ).json()
        s_conf = client.post(
            "/api/khata/capture/confirm",
            json={"proposal_id": s["pending_khata_proposal"]["proposal_id"]},
        ).json()
        sale_id = s_conf["ledger_entries"][0]["id"]
        assert (
            client.get("/api/ledger?profile_id=jewellery").json()["summary"]["today_sales_inr"]
            == 3500
        )

        undo_resp = client.post(
            "/api/khata/undo",
            json={"profile_id": "jewellery", "entry_ids": [sale_id]},
        )
        assert undo_resp.status_code == 200
        assert undo_resp.json()["deleted_ids"] == [sale_id]
        assert undo_resp.json()["deleted_count"] == 1
        assert (
            client.get("/api/ledger?profile_id=jewellery").json()["summary"]["today_sales_inr"] == 0
        )

        # Step 4: Cross-space isolation — another business space cannot undo jewellery entries
        kirana = client.post(
            "/api/profiles",
            json={
                "id": "kirana-iso",
                "name": "Kirana Iso",
                "kind": "business",
                "business_type": "kirana",
                "language_mix": "te-en",
                "script": "native",
            },
        )
        assert kirana.status_code == 201
        cross_undo = client.post(
            "/api/khata/undo",
            json={"profile_id": "kirana-iso", "entry_ids": [ramesh_given_id]},
        )
        assert cross_undo.status_code == 200
        assert cross_undo.json()["deleted_count"] == 0
        assert (
            client.get("/api/ledger?profile_id=jewellery").json()["summary"][
                "total_udhaar_outstanding_inr"
            ]
            == 1500
        )

        # Student space rejects khata undo (422) and never returns khata proposals
        assert (
            client.post(
                "/api/khata/undo",
                json={"profile_id": "student", "entry_ids": [ramesh_given_id]},
            ).status_code
            == 422
        )
        student_cap = client.post(
            "/api/text-tasks",
            json={
                "text": "Finish OS lab report",
                "profile_id": "student",
                "confirm_khata": True,
            },
        ).json()
        assert student_cap["pending_khata_proposal"] is None
        assert len(student_cap["tasks"]) == 1


def test_demo_reset_flag_off_returns_404_and_flag_on_reseeds_clean_spaces(tmp_path: Path) -> None:
    """Demo reset returns 404 when RAMBL_DEMO_MODE is off; reseeds 4 clean spaces when enabled."""
    fake = ScriptedSarvamClient(
        chat_outcomes=[
            _chat_response(
                json.dumps(
                    {
                        "tasks": [],
                        "ledger_entries": [
                            {
                                "kind": "sale",
                                "amount_inr": 9999,
                                "party_name": None,
                                "note": "stale before reset",
                            }
                        ],
                    }
                )
            )
        ]
    )

    # 1. Flag OFF (default): /api/health reports demo_mode=False and reset returns 404
    with _build_client(tmp_path / "off", fake, demo_mode=False) as client_off:
        health_off = client_off.get("/api/health").json()
        assert health_off["demo_mode"] is False

        # Create a custom space to ensure 404 doesn't wipe anything
        created = client_off.post(
            "/api/profiles",
            json={
                "id": "custom-keep",
                "name": "Keep Me",
                "kind": "business",
                "business_type": "pharmacy",
                "language_mix": "te-en",
                "script": "native",
            },
        )
        assert created.status_code == 201

        reset_off = client_off.post("/api/admin/demo-reset")
        assert reset_off.status_code == 404
        profile_ids_off = [p["id"] for p in client_off.get("/api/profiles").json()["profiles"]]
        assert "custom-keep" in profile_ids_off

    # 2. Flag ON (RAMBL_DEMO_MODE=true): wipes stale spaces/proposals and seeds 4 clean spaces
    with _build_client(tmp_path / "on", fake, demo_mode=True) as client_on:
        health_on = client_on.get("/api/health").json()
        assert health_on["demo_mode"] is True

        # Pollute DB with extra space, ledger entry, and pending proposal
        client_on.post(
            "/api/profiles",
            json={
                "id": "dirty-space",
                "name": "Dirty Space",
                "kind": "business",
                "business_type": "custom",
                "language_mix": "en",
                "script": "native",
            },
        )
        pending = client_on.post(
            "/api/text-tasks",
            json={
                "text": "ivvala 9999 sales",
                "profile_id": "jewellery",
                "confirm_khata": True,
            },
        ).json()
        stale_prop_id = pending["pending_khata_proposal"]["proposal_id"]

        reset_on = client_on.post("/api/admin/demo-reset")
        assert reset_on.status_code == 200
        reset_body = reset_on.json()
        assert reset_body["reset"] is True
        seeded_ids = {p["id"] for p in reset_body["profiles"]}
        assert seeded_ids == {"student", "jewellery", "kirana", "family"}
        assert "dirty-space" not in seeded_ids

        # Pending proposal created before reset must be cleared
        assert (
            client_on.post(
                "/api/khata/capture/confirm",
                json={"proposal_id": stale_prop_id},
            ).status_code
            == 404
        )

        # Verify Student (Tanish, te-en, 2 tasks)
        profiles_by_id = {p["id"]: p for p in reset_body["profiles"]}
        assert profiles_by_id["student"]["owner_name"] == "Tanish"
        assert profiles_by_id["student"]["language_mix"] == "te-en"
        student_tasks = client_on.get("/api/tasks?profile_id=student").json()["tasks"]
        assert len(student_tasks) == 2

        # Verify Business Jewellery (sales + 2 udhaar parties)
        j_ledger = client_on.get("/api/ledger?profile_id=jewellery").json()
        assert j_ledger["summary"]["today_sales_inr"] == 18500
        assert j_ledger["summary"]["yesterday_sales_inr"] == 24000
        assert len(j_ledger["summary"]["udhaar_by_party"]) == 2
        udhaar_parties = {p["party_name"] for p in j_ledger["summary"]["udhaar_by_party"]}
        assert udhaar_parties == {"Ramesh", "Suresh"}

        # Verify Business Kirana (topics seeded, isolated ledger)
        assert profiles_by_id["kirana"]["business_type"] == "kirana"
        assert profiles_by_id["kirana"]["briefing_kind"] == "topics"
        assert len(profiles_by_id["kirana"]["briefing_topics"]) >= 2
        assert client_on.get("/api/ledger?profile_id=kirana").json()["entries"] == []

        # Verify Family (Dad/Mom/Son, grocery items, medicine recurring)
        members = client_on.get("/api/family/members?profile_id=family").json()["members"]
        assert {(m["name"], m["role"]) for m in members} == {
            ("Dad", "dad"),
            ("Mom", "mom"),
            ("Tanish", "son"),
        }
        groceries = client_on.get("/api/family/grocery?profile_id=family").json()["items"]
        assert len(groceries) >= 3
        family_tasks = client_on.get("/api/tasks?profile_id=family").json()["tasks"]
        assert any(
            "medicine" in t["title"].lower() and t["recurrence"] == "daily" for t in family_tasks
        )
