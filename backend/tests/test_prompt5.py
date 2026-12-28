"""Mocked tests for Prompt 5: Mayura Translate, Document AI Extract, and Sarvam Prism."""

from __future__ import annotations

import base64
import json
import logging
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sarvamai.core.api_error import ApiError

from backend.config import Settings
from backend.main import create_app
from backend.sarvam_service import PRISM_MODEL, TRANSLATE_MODEL, SarvamPipeline
from backend.tests.fixtures import seed_sample_profiles

FAKE_WAV_B64 = base64.b64encode(b"RIFF\x24\x00\x00\x00WAVEfmt ").decode("ascii")
FAKE_PNG_BYTES = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64


def _chat_response(content: str | None) -> Any:
    return SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=content))],
        usage=SimpleNamespace(prompt_tokens=40, completion_tokens=25, total_tokens=65),
    )


def _prism_response(
    choice: str,
    probabilities: dict[str, float],
    confidence: float = 0.85,
) -> Any:
    return SimpleNamespace(
        model=PRISM_MODEL,
        answers={
            "intent": SimpleNamespace(
                type="choice",
                choice=choice,
                confidence=confidence,
                probabilities=probabilities,
            )
        },
        usage=SimpleNamespace(input_tokens=30, output_tokens=0),
    )


class Prompt5SarvamClient:
    """Async SarvamAI double covering STT, Chat, TTS, Translate, Document AI, and Prism."""

    def __init__(
        self,
        *,
        chat_outcomes: list[Any] | None = None,
        translate_outcomes: list[Any] | None = None,
        prism_outcomes: list[Any] | None = None,
        doc_start_outcomes: list[Any] | None = None,
        doc_status_outcomes: list[Any] | None = None,
        doc_results_outcomes: list[Any] | None = None,
    ) -> None:
        self.chat_calls: list[dict[str, Any]] = []
        self.translate_calls: list[dict[str, Any]] = []
        self.prism_calls: list[dict[str, Any]] = []
        self.doc_extract_calls: list[dict[str, Any]] = []
        self.doc_status_calls: list[dict[str, Any]] = []
        self.doc_results_calls: list[dict[str, Any]] = []

        self._chat_outcomes = list(chat_outcomes or [])
        self._translate_outcomes = list(translate_outcomes or [])
        self._prism_outcomes = list(prism_outcomes or [])
        self._doc_start_outcomes = list(doc_start_outcomes or [])
        self._doc_status_outcomes = list(doc_status_outcomes or [])
        self._doc_results_outcomes = list(doc_results_outcomes or [])

        self.speech_to_text = SimpleNamespace(transcribe=self._transcribe)
        self.chat = SimpleNamespace(completions=self._completions)
        self.text_to_speech = SimpleNamespace(convert=self._convert)
        self.text = SimpleNamespace(translate=self._translate)
        self.decisions = SimpleNamespace(create=self._decisions_create)
        self.doc_ai = SimpleNamespace(
            extract=self._doc_extract,
            get_status=self._doc_status,
            get_results=self._doc_results,
        )

    def _next(self, queue: list[Any], default: Any) -> Any:
        item = queue.pop(0) if queue else default
        if isinstance(item, Exception):
            raise item
        return item

    async def _transcribe(self, **kwargs: Any) -> Any:
        del kwargs
        return SimpleNamespace(
            transcript="ivvala 5000 sales ayyayi, repu stock order cheyyali",
            language_code="te-IN",
        )

    async def _completions(self, **kwargs: Any) -> Any:
        self.chat_calls.append(kwargs)
        default = _chat_response(
            json.dumps(
                [
                    {
                        "title": "Follow up on note",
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

    async def _translate(self, **kwargs: Any) -> Any:
        self.translate_calls.append(kwargs)
        default = SimpleNamespace(
            request_id="req-tr-1",
            translated_text="కొత్త AI model release అయ్యింది",
            source_language_code="en-IN",
        )
        return self._next(self._translate_outcomes, default)

    async def _decisions_create(self, **kwargs: Any) -> Any:
        self.prism_calls.append(kwargs)
        default = _prism_response(
            "task",
            {"task": 0.9, "reminder": 0.05, "setup_change": 0.03, "other": 0.02},
        )
        return self._next(self._prism_outcomes, default)

    async def _doc_extract(self, **kwargs: Any) -> Any:
        self.doc_extract_calls.append(kwargs)
        default = SimpleNamespace(job_id="doc-job-1", status="running", run_id="run-1")
        return self._next(self._doc_start_outcomes, default)

    async def _doc_status(self, **kwargs: Any) -> Any:
        self.doc_status_calls.append(kwargs)
        default = SimpleNamespace(job_id="doc-job-1", status="completed")
        return self._next(self._doc_status_outcomes, default)

    async def _doc_results(self, **kwargs: Any) -> Any:
        self.doc_results_calls.append(kwargs)
        default = SimpleNamespace(
            type="extract",
            job_id="doc-job-1",
            status="completed",
            result={
                "vendor": "Sri Lakshmi Traders",
                "document_kind": "bill",
                "amount_inr": 2450,
                "amount_is_clear": True,
                "document_date": "2026-12-28",
                "due_date": "2026-12-30",
                "summary": "Monthly packing material supply",
                "suggested_ledger_kind": "expense",
            },
            annotations={"amount_inr": {"confidence": 0.95}},
        )
        return self._next(self._doc_results_outcomes, default)


def _build_client(
    tmp_path: Path,
    fake: Prompt5SarvamClient,
    *,
    enable_translate: bool = True,
    enable_doc_ai: bool = True,
    enable_prism: bool = True,
    rate_limit: str = "40/minute",
    max_document_upload_bytes: int = 5 * 1024 * 1024,
) -> TestClient:
    settings = Settings(
        sarvam_api_key="test-key-never-logged",
        db_path=tmp_path / "rambl_p5.db",
        rate_limit=rate_limit,
        max_document_upload_bytes=max_document_upload_bytes,
        enable_translate=enable_translate,
        enable_doc_ai=enable_doc_ai,
        enable_prism=enable_prism,
    )
    pipeline = SarvamPipeline(settings=settings, client=fake)
    seed_sample_profiles(settings.db_path)
    app = create_app(
        settings=settings,
        pipeline=pipeline,
        doc_poll_interval_seconds=0.0,
    )
    return TestClient(app)


# ---- 1. Mayura / Sarvam Translate ----


def test_translate_sqlite_cache_hit_and_script_options(tmp_path: Path) -> None:
    fake = Prompt5SarvamClient(
        translate_outcomes=[
            SimpleNamespace(
                request_id="req-1",
                translated_text="కొత్త LLM release అయ్యింది",
                source_language_code="en-IN",
            ),
            SimpleNamespace(
                request_id="req-2",
                translated_text="Naya LLM release hua hai",
                source_language_code="en-IN",
            ),
        ]
    )

    with _build_client(tmp_path, fake) as client:
        # First call for te-en native space -> hits mayura:v1 and caches in SQLite
        first = client.post(
            "/api/translate",
            json={"text": "New LLM released today", "profile_id": "student"},
        )
        assert first.status_code == 200
        body1 = first.json()
        assert body1["translated_text"] == "కొత్త LLM release అయ్యింది"
        assert body1["target_language_code"] == "te-IN"
        assert body1["model_used"] == TRANSLATE_MODEL
        assert body1["cached"] is False
        assert body1["fallback_used"] is False
        assert body1["script_guard_passed"] is True

        assert len(fake.translate_calls) == 1
        call1 = fake.translate_calls[0]
        assert call1["model"] == "mayura:v1"
        assert call1["target_language_code"] == "te-IN"
        assert call1["mode"] == "code-mixed"
        assert call1["numerals_format"] == "international"
        assert "output_script" not in call1
        assert call1["request_options"]["max_retries"] == 0

        # Second identical call -> SQLite cache hit, ZERO additional API calls
        second = client.post(
            "/api/translate",
            json={"text": "New LLM released today", "profile_id": "student"},
        )
        assert second.status_code == 200
        body2 = second.json()
        assert body2["cached"] is True
        assert body2["translated_text"] == "కొత్త LLM release అయ్యింది"
        assert len(fake.translate_calls) == 1

        # Create a Roman Hinglish space -> passes output_script="roman"
        created = client.post(
            "/api/profiles",
            json={
                "id": "kirana-hi",
                "name": "Kirana Shop",
                "kind": "business",
                "business_type": "kirana",
                "language_mix": "hi-en",
                "script": "roman",
            },
        )
        assert created.status_code == 201

        roman_resp = client.post(
            "/api/translate",
            json={"text": "New LLM released today", "profile_id": "kirana-hi"},
        )
        assert roman_resp.status_code == 200
        assert roman_resp.json()["translated_text"] == "Naya LLM release hua hai"
        assert len(fake.translate_calls) == 2
        assert fake.translate_calls[1]["target_language_code"] == "hi-IN"
        assert fake.translate_calls[1]["output_script"] == "roman"


def test_translate_fallback_on_api_error_flag_off_and_script_guard(tmp_path: Path) -> None:
    # 400 error should NOT retry and should gracefully return original text
    fake_err = Prompt5SarvamClient(
        translate_outcomes=[
            ApiError(status_code=400, body={"error": {"code": "invalid_request", "message": "bad"}})
        ]
    )
    with _build_client(tmp_path, fake_err) as client:
        resp = client.post(
            "/api/translate",
            json={"text": "Check gold benchmark", "profile_id": "jewellery"},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["translated_text"] == "Check gold benchmark"
        assert data["fallback_used"] is True
        assert data["cached"] is False
        assert data["warning"]
        assert len(fake_err.translate_calls) == 1  # never retried 4xx

    # Feature flag disabled -> returns original text without calling API
    fake_disabled = Prompt5SarvamClient()
    with _build_client(tmp_path / "off", fake_disabled, enable_translate=False) as client:
        resp = client.post(
            "/api/translate",
            json={"text": "Check gold benchmark", "profile_id": "jewellery"},
        )
        assert resp.status_code == 200
        assert resp.json()["fallback_used"] is True
        assert resp.json()["translated_text"] == "Check gold benchmark"
        assert len(fake_disabled.translate_calls) == 0

    # Devanagari returned for te-en native space -> flagged by script_guard_passed=False
    fake_dev = Prompt5SarvamClient(
        translate_outcomes=[
            SimpleNamespace(
                request_id="req-dev",
                translated_text="यह हिंदी में है",
                source_language_code="en-IN",
            )
        ]
    )
    with _build_client(tmp_path / "dev", fake_dev) as client:
        resp = client.post(
            "/api/translate",
            json={"text": "Check rates", "profile_id": "jewellery"},
        )
        assert resp.status_code == 200
        assert resp.json()["script_guard_passed"] is False


def test_translate_unknown_profile_and_rate_limit(tmp_path: Path) -> None:
    fake = Prompt5SarvamClient()
    with _build_client(tmp_path, fake, rate_limit="2/minute") as client:
        bad = client.post("/api/translate", json={"text": "Hello", "profile_id": "does-not-exist"})
        assert bad.status_code == 422

        # 2 allowed (bad profile counted too, so reset cleanly on new path below)

    with _build_client(tmp_path / "rl", fake, rate_limit="2/minute") as client:
        assert (
            client.post("/api/translate", json={"text": "A", "profile_id": "student"}).status_code
            == 200
        )
        assert (
            client.post("/api/translate", json={"text": "B", "profile_id": "student"}).status_code
            == 200
        )
        limited = client.post("/api/translate", json={"text": "C", "profile_id": "student"})
        assert limited.status_code == 429


# ---- 2. Document AI / Sarvam Extract ----


def test_doc_extract_proposal_confirm_business_flow(tmp_path: Path) -> None:
    fake = Prompt5SarvamClient(
        doc_start_outcomes=[SimpleNamespace(job_id="job-bill-1", status="running")],
        doc_status_outcomes=[
            SimpleNamespace(job_id="job-bill-1", status="running"),
            SimpleNamespace(job_id="job-bill-1", status="completed"),
        ],
    )

    with _build_client(tmp_path, fake) as client:
        resp = client.post(
            "/api/document-extract",
            files={"file": ("supplier-bill.png", FAKE_PNG_BYTES, "image/png")},
            data={"profile_id": "jewellery"},
        )
        assert resp.status_code == 200
        proposal = resp.json()
        assert proposal["extracted"]["vendor"] == "Sri Lakshmi Traders"
        assert proposal["extracted"]["amount_inr"] == 2450
        assert proposal["extracted"]["amount_status"] == "clear"
        assert proposal["unclear_amount"] is False
        assert proposal["proposed_ledger"]["amount_inr"] == 2450
        assert proposal["proposed_ledger"]["kind"] == "expense"
        assert len(proposal["proposed_tasks"]) == 1

        # Verify SDK contract per sarvamai/skills/doc-ai/SKILL.md
        assert len(fake.doc_extract_calls) == 1
        call = fake.doc_extract_calls[0]
        assert isinstance(call["file"], list)
        assert len(call["file"]) == 1
        assert isinstance(call["schema"], str)
        assert call["language"] == "te-IN"
        assert "language_code" not in call
        assert call["output_format"] == "json"
        assert call["mode"] == "basic"
        assert len(fake.doc_status_calls) == 2
        assert len(fake.doc_results_calls) == 1

        # NOTHING saved to SQLite before explicit confirmation
        assert client.get("/api/tasks", params={"profile_id": "jewellery"}).json()["tasks"] == []
        assert client.get("/api/ledger", params={"profile_id": "jewellery"}).json()["entries"] == []

        # Confirm saves both ledger entry and follow-up task
        confirmed = client.post(
            "/api/document-extract/confirm",
            json={
                "proposal_id": proposal["proposal_id"],
                "save_ledger": True,
                "save_tasks": True,
                "ledger_kind": "expense",
            },
        )
        assert confirmed.status_code == 200
        cdata = confirmed.json()
        assert len(cdata["ledger_entries"]) == 1
        assert cdata["ledger_entries"][0]["amount_inr"] == 2450
        assert len(cdata["tasks"]) == 1

        # Re-confirming consumed proposal fails cleanly
        again = client.post(
            "/api/document-extract/confirm",
            json={"proposal_id": proposal["proposal_id"]},
        )
        assert again.status_code == 404


def test_doc_extract_unclear_amount_guard_never_guesses_ledger(tmp_path: Path) -> None:
    fake = Prompt5SarvamClient(
        doc_results_outcomes=[
            SimpleNamespace(
                type="extract",
                job_id="doc-job-1",
                status="completed",
                result={
                    "vendor": "BESCOM",
                    "document_kind": "bill",
                    "amount_inr": None,
                    "amount_is_clear": False,
                    "document_date": "2026-12-27",
                    "due_date": "2026-12-31",
                    "summary": "Electricity bill",
                },
                annotations=None,
            ),
            SimpleNamespace(
                type="extract",
                job_id="doc-job-1",
                status="completed",
                result={
                    "vendor": "Metro Wholesale",
                    "document_kind": "receipt",
                    "amount_inr": 1800,
                    "amount_is_clear": True,
                    "summary": "Smudged total",
                },
                annotations={"amount_inr": {"confidence": 0.35}},
            ),
        ]
    )

    with _build_client(tmp_path, fake) as client:
        # Case 1: missing amount -> clarify task only, zero ledger rows even on confirm
        r1 = client.post(
            "/api/document-extract",
            files={"file": ("elec.pdf", b"%PDF-1.4 fake", "application/pdf")},
            data={"profile_id": "jewellery"},
        )
        assert r1.status_code == 200
        p1 = r1.json()
        assert p1["unclear_amount"] is True
        assert p1["extracted"]["amount_status"] == "missing"
        assert p1["proposed_ledger"] is None
        assert p1["proposed_tasks"][0]["title"].startswith("Clarify bill amount:")

        c1 = client.post(
            "/api/document-extract/confirm",
            json={"proposal_id": p1["proposal_id"], "save_ledger": True, "save_tasks": True},
        )
        assert c1.status_code == 200
        assert c1.json()["ledger_entries"] == []
        assert len(c1.json()["tasks"]) == 1

        # Case 2: low confidence annotation -> marked unclear, proposed_ledger is None
        r2 = client.post(
            "/api/document-extract",
            files={"file": ("smudged.jpg", FAKE_PNG_BYTES, "image/jpeg")},
            data={"profile_id": "jewellery"},
        )
        assert r2.status_code == 200
        p2 = r2.json()
        assert p2["unclear_amount"] is True
        assert p2["extracted"]["amount_status"] == "unclear"
        assert p2["proposed_ledger"] is None
        assert "35%" in (p2["extracted"]["confidence_note"] or "")

        assert client.get("/api/ledger", params={"profile_id": "jewellery"}).json()["entries"] == []


def test_doc_extract_upload_validation_space_rules_and_feature_flag(tmp_path: Path) -> None:
    fake = Prompt5SarvamClient()

    with _build_client(tmp_path, fake, max_document_upload_bytes=128) as client:
        # Student space rejected
        r_student = client.post(
            "/api/document-extract",
            files={"file": ("notes.pdf", b"%PDF-1.4", "application/pdf")},
            data={"profile_id": "student"},
        )
        assert r_student.status_code == 422

        # Unsupported MIME rejected
        r_mime = client.post(
            "/api/document-extract",
            files={"file": ("bill.txt", b"amount 500", "text/plain")},
            data={"profile_id": "jewellery"},
        )
        assert r_mime.status_code == 415

        # Oversized file rejected (> max_document_upload_bytes)
        r_big = client.post(
            "/api/document-extract",
            files={"file": ("big.png", b"\x89PNG" + b"x" * 200, "image/png")},
            data={"profile_id": "jewellery"},
        )
        assert r_big.status_code == 413

        # Empty file rejected
        r_empty = client.post(
            "/api/document-extract",
            files={"file": ("empty.png", b"", "image/png")},
            data={"profile_id": "jewellery"},
        )
        assert r_empty.status_code == 400

        # Family space allowed -> proposes task only (never khata ledger)
        fam = client.post(
            "/api/profiles",
            json={"id": "home-fam", "name": "Home", "kind": "family", "language_mix": "te-en"},
        )
        assert fam.status_code == 201
        r_fam = client.post(
            "/api/document-extract",
            files={"file": ("notice.pdf", b"%PDF-1.4 ok", "application/pdf")},
            data={"profile_id": "home-fam"},
        )
        assert r_fam.status_code == 200
        assert r_fam.json()["proposed_ledger"] is None
        assert len(r_fam.json()["proposed_tasks"]) == 1

    # Feature flag disabled -> 503 with graceful guidance, text capture still works
    fake_off = Prompt5SarvamClient()
    with _build_client(tmp_path / "off", fake_off, enable_doc_ai=False) as client:
        r_off = client.post(
            "/api/document-extract",
            files={"file": ("bill.png", FAKE_PNG_BYTES, "image/png")},
            data={"profile_id": "jewellery"},
        )
        assert r_off.status_code == 503
        assert len(fake_off.doc_extract_calls) == 0

        # Existing capture path unaffected
        ok_capture = client.post(
            "/api/text-tasks",
            json={"text": "repu supplier call cheyyali", "profile_id": "jewellery"},
        )
        assert ok_capture.status_code == 200


# ---- 3. Sarvam Prism Intent Routing ----


def test_prism_mixed_intent_routes_prompt_and_redacts_transcript_from_logs(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    secret_note = "ivvala 5000 sales ayyayi, Ramesh ki 2000 udhaar, repu gold stock order"
    fake = Prompt5SarvamClient(
        prism_outcomes=[
            _prism_response(
                "mixed",
                {
                    "mixed": 0.91,
                    "khata": 0.04,
                    "task": 0.03,
                    "reminder": 0.01,
                    "setup_change": 0.005,
                    "other": 0.005,
                },
                confidence=0.89,
            )
        ],
        chat_outcomes=[
            _chat_response(
                json.dumps(
                    {
                        "tasks": [
                            {
                                "title": "Order gold stock",
                                "when": "tomorrow",
                                "due_hint": "",
                                "priority": "normal",
                                "reminder_at": None,
                            }
                        ],
                        "ledger_entries": [
                            {
                                "kind": "sale",
                                "amount_inr": 5000,
                                "party_name": None,
                                "note": "Today sales",
                            },
                            {
                                "kind": "udhaar_given",
                                "amount_inr": 2000,
                                "party_name": "Ramesh",
                                "note": "Udhaar",
                            },
                        ],
                    }
                )
            )
        ],
    )

    with caplog.at_level(logging.INFO):
        with _build_client(tmp_path, fake) as client:
            resp = client.post(
                "/api/text-tasks",
                json={"text": secret_note, "profile_id": "jewellery"},
            )

    assert resp.status_code == 200
    data = resp.json()
    assert data["detected_intent"] == "mixed"
    assert data["intent_label"] == "khata + task"
    assert data["intent_probability"] == pytest.approx(0.91, abs=0.001)
    assert len(data["tasks"]) == 1
    assert len(data["ledger_entries"]) == 2

    # Verify Prism call contract per sarvamai/skills/prism/SKILL.md
    assert len(fake.prism_calls) == 1
    pcall = fake.prism_calls[0]
    assert pcall["model"] == "sarvam-prism"
    assert pcall["state"] == secret_note
    q = pcall["questions"]["intent"]
    assert q["type"] == "choice"
    assert "other" in q["criteria"]
    assert secret_note not in q["instructions"]
    assert pcall["request_options"]["max_retries"] == 0

    # Verify 105B system prompt received mixed routing focus
    sys_prompt = fake.chat_calls[0]["messages"][0]["content"]
    assert "BOTH khata entries and tasks" in sys_prompt

    # Logs include intent + probability, NEVER the transcript
    all_logs = "\n".join(rec.getMessage() for rec in caplog.records)
    assert "prism_intent choice=mixed top_prob=0.910 routed=True" in all_logs
    assert secret_note not in all_logs
    assert "Ramesh ki 2000" not in all_logs


def test_prism_low_probability_other_api_error_and_flag_off_fallback(tmp_path: Path) -> None:
    # 1) Low top probability (0.45) even with high rescaled confidence -> falls back cleanly
    # 2) Explicit "other" with high probability (0.95) -> falls back cleanly
    # 3) 403 API error -> never retries 4xx, falls back cleanly
    fake = Prompt5SarvamClient(
        prism_outcomes=[
            _prism_response(
                "mixed",
                {"mixed": 0.45, "task": 0.30, "khata": 0.15, "other": 0.10},
                confidence=0.80,
            ),
            _prism_response(
                "other",
                {"other": 0.95, "task": 0.03, "reminder": 0.01, "setup_change": 0.01},
                confidence=0.93,
            ),
            ApiError(status_code=403, body={"error": {"code": "forbidden", "message": "denied"}}),
        ]
    )

    with _build_client(tmp_path, fake) as client:
        for note in ("some ambiguous business note", "hello good morning", "check supplier list"):
            r = client.post(
                "/api/text-tasks",
                json={"text": note, "profile_id": "jewellery"},
            )
            assert r.status_code == 200
            body = r.json()
            assert body["detected_intent"] is None
            assert body["intent_label"] is None
            assert len(body["tasks"]) == 1

        # Exactly 3 Prism calls (no retry on the 403)
        assert len(fake.prism_calls) == 3

    # 4) Feature flag disabled -> zero Prism calls, capture works unchanged
    fake_off = Prompt5SarvamClient()
    with _build_client(tmp_path / "off", fake_off, enable_prism=False) as client:
        r = client.post(
            "/api/text-tasks",
            json={"text": "repu morning 9 ki mail cheyyali", "profile_id": "student"},
        )
        assert r.status_code == 200
        assert r.json()["detected_intent"] is None
        assert len(fake_off.prism_calls) == 0
