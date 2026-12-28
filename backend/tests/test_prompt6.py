"""Mocked tests for Prompt 6: all 11 Sarvam languages, script guards, translate & fallback."""

from __future__ import annotations

import base64
import json
import logging
import sqlite3
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from sarvamai.core.api_error import ApiError

from backend.config import DEFAULT_TTS_MODEL, Settings
from backend.data_fetchers import BriefingDataFetcher
from backend.languages import (
    LANGUAGE_SPECS,
    VALID_LANGUAGE_MIXES,
    check_script_compliance,
    detect_language_switch_intent,
    get_language_spec,
    get_llm_language_instruction,
)
from backend.main import create_app
from backend.sarvam_service import TRANSLATE_MODEL, SarvamPipeline

FAKE_WAV_B64 = base64.b64encode(b"RIFF\x24\x00\x00\x00WAVEfmt ").decode("ascii")

EXPECTED_ALL_11_SARVAM_CODES: frozenset[str] = frozenset(
    {
        "bn-IN",
        "en-IN",
        "gu-IN",
        "hi-IN",
        "kn-IN",
        "ml-IN",
        "mr-IN",
        "od-IN",
        "pa-IN",
        "ta-IN",
        "te-IN",
    }
)


def _chat_response(content: str | None) -> Any:
    return SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=content))],
        usage=SimpleNamespace(prompt_tokens=30, completion_tokens=20, total_tokens=50),
    )


class LanguageTestSarvamClient:
    """Async SarvamAI double for testing all 11 languages, translate targets, and TTS fallback."""

    def __init__(
        self,
        *,
        chat_outcomes: list[Any] | None = None,
        tts_handler: Any | None = None,
    ) -> None:
        self.translate_calls: list[dict[str, Any]] = []
        self.tts_calls: list[dict[str, Any]] = []
        self.chat_calls: list[dict[str, Any]] = []
        self._chat_outcomes = list(chat_outcomes or [])
        self._tts_handler = tts_handler

        self.speech_to_text = SimpleNamespace(transcribe=self._transcribe)
        self.chat = SimpleNamespace(completions=self._completions)
        self.text_to_speech = SimpleNamespace(convert=self._convert)
        self.text = SimpleNamespace(translate=self._translate)

    async def _transcribe(self, **kwargs: Any) -> Any:
        del kwargs
        return SimpleNamespace(transcript="repu supplier call cheyyali", language_code="te-IN")

    async def _completions(self, **kwargs: Any) -> Any:
        self.chat_calls.append(kwargs)
        if self._chat_outcomes:
            item = self._chat_outcomes.pop(0)
            if isinstance(item, Exception):
                raise item
            return item
        return _chat_response(
            json.dumps(
                [
                    {
                        "title": "Check stock today",
                        "when": "today",
                        "due_hint": "",
                        "priority": "normal",
                        "reminder_at": None,
                    }
                ]
            )
        )

    async def _convert(self, **kwargs: Any) -> Any:
        self.tts_calls.append(kwargs)
        if self._tts_handler is not None:
            return self._tts_handler(kwargs, len(self.tts_calls))
        return SimpleNamespace(request_id="req-tts", audios=[FAKE_WAV_B64], warnings=None)

    async def _translate(self, **kwargs: Any) -> Any:
        self.translate_calls.append(kwargs)
        target = kwargs.get("target_language_code", "te-IN")
        return SimpleNamespace(
            request_id="req-tr",
            translated_text=f"[{target}] translated text",
            source_language_code="en-IN",
        )


def _mock_fetcher() -> BriefingDataFetcher:
    return BriefingDataFetcher(
        http_client=httpx.AsyncClient(
            transport=httpx.MockTransport(lambda _req: httpx.Response(200, json={"hits": []}))
        )
    )


def _build_client(
    tmp_path: Path,
    fake: LanguageTestSarvamClient,
    *,
    tts_model_raw: str | None = None,
    tts_speaker: str | None = None,
) -> TestClient:
    settings = Settings(
        sarvam_api_key="test-key-never-logged",
        sarvam_tts_model_raw=tts_model_raw,
        sarvam_tts_speaker=tts_speaker,
        db_path=tmp_path / "rambl_p6.db",
    )
    pipeline = SarvamPipeline(settings=settings, client=fake)
    app = create_app(settings=settings, pipeline=pipeline, fetcher=_mock_fetcher())
    return TestClient(app)


def test_all_11_sarvam_language_codes_mapping_and_instructions() -> None:
    mapped_codes = {LANGUAGE_SPECS[mix].tts_language_code for mix in VALID_LANGUAGE_MIXES}
    assert mapped_codes == EXPECTED_ALL_11_SARVAM_CODES
    assert len(mapped_codes) == 11

    expected_new = {
        "gu-en": ("gu-IN", "ગુજરાતી"),
        "pa-en": ("pa-IN", "ਪੰਜਾਬੀ"),
        "ml-en": ("ml-IN", "മലയാളം"),
        "od-en": ("od-IN", "ଓଡ଼ିଆ"),
    }
    for mix, (code, native_name) in expected_new.items():
        assert mix in VALID_LANGUAGE_MIXES
        spec = get_language_spec(mix)
        assert spec.language_mix == mix
        assert spec.tts_language_code == code
        assert spec.flash_default_speaker is None
        assert native_name in spec.label
        assert native_name in get_llm_language_instruction(mix, "native")
        assert "ONLY Latin letters" in get_llm_language_instruction(mix, "roman")


def test_script_guards_for_gujarati_punjabi_malayalam_odia() -> None:
    samples = {
        "gu-en": "આજે 2 tasks બાકી છે",
        "pa-en": "ਅੱਜ 2 tasks ਬਾਕੀ ਹਨ",
        "ml-en": "ഇന്ന് 2 tasks ഉണ്ട്",
        "od-en": "ଆଜି 2 tasks ଅଛି",
    }
    wrong_samples = {
        "devanagari": "आज 2 tasks हैं",
        "telugu": "ఈరోజు 2 tasks ఉన్నాయి",
        **samples,
    }

    for mix, native_sample in samples.items():
        # Native script accepted
        ok_native, reason_native = check_script_compliance(native_sample, mix, "native")
        assert ok_native is True, f"{mix} native rejected: {reason_native}"

        # Pure English/Latin accepted in native code-mix and roman mode
        ok_latin, _ = check_script_compliance("Today 2 tasks open", mix, "native")
        ok_roman, _ = check_script_compliance("Aaje 2 tasks chhe", mix, "roman")
        assert ok_latin is True
        assert ok_roman is True

        # Native Indic script rejected in roman mode
        ok_roman_bad, reason_rom = check_script_compliance(native_sample, mix, "roman")
        assert ok_roman_bad is False
        assert "script" in reason_rom

        # Every OTHER Indic script rejected in native mode
        for other_key, other_text in wrong_samples.items():
            if other_key == mix:
                continue
            ok_wrong, reason_wrong = check_script_compliance(other_text, mix, "native")
            assert ok_wrong is False, f"{mix} accepted wrong script {other_key}"
            assert "script" in reason_wrong


def test_voice_language_switch_intent_for_four_new_languages() -> None:
    cases = [
        ("Gujarati ma bol", ("gu-en", "native")),
        ("Switch to Gujarati please", ("gu-en", "native")),
        ("ગુજરાતી", ("gu-en", "native")),
        ("Punjabi vich bolo", ("pa-en", "native")),
        ("in Punjabi roman", ("pa-en", "roman")),
        ("Malayalathil parayu", ("ml-en", "native")),
        ("Malayalam lo cheppu", ("ml-en", "native")),
        ("Odia re kuha", ("od-en", "native")),
        ("Switch to Oriya", ("od-en", "native")),
        ("ଓଡ଼ିଆ", ("od-en", "native")),
    ]
    for utterance, expected in cases:
        assert detect_language_switch_intent(utterance) == expected, utterance


def test_mayura_translate_targets_for_four_new_languages(tmp_path: Path) -> None:
    fake = LanguageTestSarvamClient()
    new_spaces = [
        ("guj-biz", "gu-en", "native", "gu-IN", None),
        ("guj-rom", "gu-en", "roman", "gu-IN", "roman"),
        ("pun-biz", "pa-en", "native", "pa-IN", None),
        ("mal-biz", "ml-en", "native", "ml-IN", None),
        ("odi-biz", "od-en", "native", "od-IN", None),
    ]

    with _build_client(tmp_path, fake) as client:
        for pid, mix, script, expected_code, expected_out_script in new_spaces:
            created = client.post(
                "/api/profiles",
                json={
                    "id": pid,
                    "name": f"Space {pid}",
                    "kind": "business",
                    "business_type": "kirana",
                    "language_mix": mix,
                    "script": script,
                },
            )
            assert created.status_code == 201
            assert created.json()["tts_language_code"] == expected_code

            resp = client.post(
                "/api/translate",
                json={"text": "Review distributor order today", "profile_id": pid},
            )
            assert resp.status_code == 200
            body = resp.json()
            assert body["target_language_code"] == expected_code
            assert body["model_used"] == TRANSLATE_MODEL
            assert body["fallback_used"] is False

            last_call = fake.translate_calls[-1]
            assert last_call["model"] == "mayura:v1"
            assert last_call["target_language_code"] == expected_code
            assert last_call["mode"] == "code-mixed"
            assert last_call["numerals_format"] == "international"
            assert last_call.get("output_script") == expected_out_script


def test_unknown_language_mix_falls_back_to_te_en_without_crashing(tmp_path: Path) -> None:
    # Direct spec + script guard fallback
    fallback_spec = get_language_spec("xx-unknown")
    assert fallback_spec.language_mix == "te-en"
    assert fallback_spec.tts_language_code == "te-IN"

    ok_te, _ = check_script_compliance("ఈరోజు 1 task ఉంది", "xx-unknown", "native")
    ok_dev, _ = check_script_compliance("आज 1 task है", "xx-unknown", "native")
    assert ok_te is True
    assert ok_dev is False

    # Simulated legacy/corrupted DB row with unknown language_mix never crashes capture/briefing
    fake = LanguageTestSarvamClient()
    with _build_client(tmp_path, fake) as client:
        db_file = tmp_path / "rambl_p6.db"
        conn = sqlite3.connect(str(db_file))
        try:
            conn.execute(
                """
                INSERT INTO profiles (
                    id, name, language_code, briefing_kind, kind,
                    language_mix, script, tts_language_code
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    "legacy-lang",
                    "Legacy Space",
                    "",
                    "tasks-only",
                    "family",
                    "xx-unknown",
                    "native",
                    "",
                ),
            )
            conn.commit()
        finally:
            conn.close()

        profiles = client.get("/api/profiles").json()["profiles"]
        legacy = next(p for p in profiles if p["id"] == "legacy-lang")
        assert legacy["language_mix"] == "te-en"
        assert legacy["tts_language_code"] == "te-IN"

        assert (
            client.post(
                "/api/text-tasks",
                json={"text": "ivvala electricity bill pay cheyyali", "profile_id": "legacy-lang"},
            ).status_code
            == 200
        )
        assert client.post("/api/digest", json={"profile_id": "legacy-lang"}).status_code == 200
        assert client.post("/api/briefing", json={"profile_id": "legacy-lang"}).status_code == 200


def test_tts_speaker_omitted_for_new_languages_and_400_falls_back_to_flash(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    secret_env_model = "bulbul:private-beta-canary-p6"

    def _tts_handler(kwargs: dict[str, Any], _count: int) -> Any:
        # Reject omitted speaker on beta; accept flash for gu-IN; reject both for od-IN
        if kwargs["model"] == secret_env_model:
            raise ApiError(
                status_code=400,
                body={
                    "error": {
                        "code": "invalid_request_error",
                        "message": f"speaker required for {secret_env_model}",
                    }
                },
            )
        if kwargs["language_code"] == "od-IN":
            raise ApiError(
                status_code=400,
                body={"error": {"code": "invalid_request_error", "message": "speaker required"}},
            )
        return SimpleNamespace(request_id="req-flash-ok", audios=[FAKE_WAV_B64], warnings=None)

    fake = LanguageTestSarvamClient(tts_handler=_tts_handler)
    with caplog.at_level(logging.WARNING):
        with _build_client(
            tmp_path,
            fake,
            tts_model_raw=secret_env_model,
            tts_speaker="te_env_only_speaker",
        ) as client:
            # Create gu-en and od-en family spaces (no profile speaker set)
            assert (
                client.post(
                    "/api/profiles",
                    json={
                        "id": "gu-home",
                        "name": "Gujarati Home",
                        "kind": "family",
                        "language_mix": "gu-en",
                    },
                ).status_code
                == 201
            )
            assert (
                client.post(
                    "/api/profiles",
                    json={
                        "id": "od-home",
                        "name": "Odia Home",
                        "kind": "family",
                        "language_mix": "od-en",
                    },
                ).status_code
                == 201
            )

            # gu-IN digest: env Telugu speaker is omitted, beta 400 falls back to flash and succeeds
            gu_digest = client.post("/api/digest", json={"profile_id": "gu-home"})
            assert gu_digest.status_code == 200
            assert gu_digest.json()["audio_base64"] == FAKE_WAV_B64

            # Verify no Telugu env speaker leaked into gu-IN TTS calls
            gu_calls = [c for c in fake.tts_calls if c["language_code"] == "gu-IN"]
            assert len(gu_calls) == 2
            assert gu_calls[0]["model"] == secret_env_model
            assert "speaker" not in gu_calls[0]
            assert gu_calls[1]["model"] == DEFAULT_TTS_MODEL
            assert "speaker" not in gu_calls[1]

            # od-IN digest: both reject -> returns 200 gracefully with text & audio=None
            od_digest = client.post("/api/digest", json={"profile_id": "od-home"})
            assert od_digest.status_code == 200
            assert od_digest.json()["digest_text"]
            assert od_digest.json()["audio_base64"] is None

    # Sanitized logs record fallback + language_code, NEVER raw env model value
    assert secret_env_model not in caplog.text
    assert "tts_fallback: flash" in caplog.text
    assert "language_code=gu-IN" in caplog.text
    assert "language_code=od-IN" in caplog.text
