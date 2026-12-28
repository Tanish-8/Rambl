"""Backend API and Sarvam pipeline tests (mocked Sarvam client, no live network calls)."""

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

from backend.config import DEFAULT_FLASH_TELUGU_SPEAKER, DEFAULT_TTS_MODEL, Settings
from backend.main import create_app
from backend.sarvam_service import CHAT_MODEL, STT_MODE, STT_MODEL, SarvamPipeline
from backend.tests.fixtures import seed_sample_profiles

FAKE_WAV_B64 = base64.b64encode(b"RIFF\x24\x00\x00\x00WAVEfmt ").decode("ascii")


class FakeSarvamClient:
    """Async SarvamAI double recording all calls and returning scripted outcomes."""

    def __init__(
        self,
        *,
        stt_outcomes: list[Any] | None = None,
        chat_outcomes: list[Any] | None = None,
        tts_outcomes: list[Any] | None = None,
    ) -> None:
        self.stt_calls: list[dict[str, Any]] = []
        self.chat_calls: list[dict[str, Any]] = []
        self.tts_calls: list[dict[str, Any]] = []

        self._stt_outcomes = list(stt_outcomes or [])
        self._chat_outcomes = list(chat_outcomes or [])
        self._tts_outcomes = list(tts_outcomes or [])

        self.speech_to_text = SimpleNamespace(transcribe=self._transcribe)
        self.chat = SimpleNamespace(completions=self._completions)
        self.text_to_speech = SimpleNamespace(convert=self._convert)

    def _next(self, queue: list[Any], default: Any) -> Any:
        item = queue.pop(0) if queue else default
        if isinstance(item, Exception):
            raise item
        return item

    async def _transcribe(self, **kwargs: Any) -> Any:
        self.stt_calls.append(kwargs)
        default = SimpleNamespace(
            transcript="repu morning referee ki mail cheyyali, ivvala Wardrobe commit cheyyali",
            language_code="te-IN",
        )
        return self._next(self._stt_outcomes, default)

    async def _completions(self, **kwargs: Any) -> Any:
        self.chat_calls.append(kwargs)
        default = _chat_response(
            json.dumps(
                [
                    {
                        "title": "Email referee",
                        "when": "tomorrow",
                        "due_hint": "morning",
                        "priority": "high",
                    },
                    {
                        "title": "Commit Wardrobe changes",
                        "when": "today",
                        "due_hint": "",
                        "priority": "normal",
                    },
                ]
            )
        )
        return self._next(self._chat_outcomes, default)

    async def _convert(self, **kwargs: Any) -> Any:
        self.tts_calls.append(kwargs)
        default = SimpleNamespace(request_id="req-tts-1", audios=[FAKE_WAV_B64])
        return self._next(self._tts_outcomes, default)


def _chat_response(content: str | None) -> Any:
    return SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=content))],
        usage=SimpleNamespace(prompt_tokens=42, completion_tokens=28, total_tokens=70),
    )


def _build_test_client(
    tmp_path: Path,
    fake_client: FakeSarvamClient,
    *,
    tts_model_raw: str | None = None,
    tts_speaker: str | None = None,
    rate_limit: str = "20/minute",
    max_upload_bytes: int = 10 * 1024 * 1024,
) -> TestClient:
    settings = Settings(
        sarvam_api_key="test-key-never-logged",
        sarvam_tts_model_raw=tts_model_raw,
        sarvam_tts_speaker=tts_speaker,
        db_path=tmp_path / "rambl_test.db",
        rate_limit=rate_limit,
        max_upload_bytes=max_upload_bytes,
    )
    pipeline = SarvamPipeline(settings=settings, client=fake_client)
    seed_sample_profiles(settings.db_path)
    app = create_app(settings=settings, pipeline=pipeline)
    return TestClient(app)


def test_codemix_repu_ivvala_resolves_to_tomorrow_and_today_and_crud(tmp_path: Path) -> None:
    fake = FakeSarvamClient()
    with _build_test_client(tmp_path, fake) as client:
        resp = client.post(
            "/api/voice-tasks",
            files={"file": ("clip.webm", b"OggS-fake-audio-bytes", "audio/webm;codecs=opus")},
        )
        assert resp.status_code == 200
        body = resp.json()

        assert body["transcript"] == (
            "repu morning referee ki mail cheyyali, ivvala Wardrobe commit cheyyali"
        )
        assert body["language_code"] == "te-IN"
        assert body["fallback_used"] is False
        assert body["confirmation_audio_base64"] == FAKE_WAV_B64
        assert len(body["confirmation_text"].split()) < 25

        assert len(body["tasks"]) == 2
        by_when = {t["when"]: t for t in body["tasks"]}
        assert by_when["tomorrow"]["title"] == "Email referee"
        assert by_when["tomorrow"]["due_hint"] == "morning"
        assert by_when["tomorrow"]["priority"] == "high"
        assert by_when["today"]["title"] == "Commit Wardrobe changes"

        # Verify exact SDK arguments per official Sarvam skill files
        assert fake.stt_calls[0]["model"] == STT_MODEL
        assert fake.stt_calls[0]["mode"] == STT_MODE
        assert fake.chat_calls[0]["model"] == CHAT_MODEL

        # Verify SQLite persistence and PATCH / DELETE CRUD
        listed = client.get("/api/tasks").json()["tasks"]
        assert len(listed) == 2

        task_id = by_when["today"]["id"]
        patched = client.patch(f"/api/tasks/{task_id}", json={"done": True})
        assert patched.status_code == 200
        assert patched.json()["done"] is True

        deleted = client.delete(f"/api/tasks/{task_id}")
        assert deleted.status_code == 200
        assert deleted.json() == {"deleted": True, "id": task_id}

        remaining = client.get("/api/tasks").json()["tasks"]
        assert len(remaining) == 1


def test_code_fenced_json_is_parsed_without_fallback(tmp_path: Path) -> None:
    payload = [
        {
            "title": "Pay electricity bill",
            "when": "today",
            "due_hint": "5pm",
            "priority": "high",
        }
    ]
    fenced = f"```json\n{json.dumps(payload)}\n```"
    fake = FakeSarvamClient(chat_outcomes=[_chat_response(fenced)])
    with _build_test_client(tmp_path, fake) as client:
        resp = client.post(
            "/api/text-tasks",
            json={"text": "ivvala 5pm electricity bill pay cheyyali"},
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["fallback_used"] is False
        assert len(fake.chat_calls) == 1
        assert body["tasks"][0]["title"] == "Pay electricity bill"
        assert body["tasks"][0]["when"] == "today"


def test_malformed_llm_json_retries_once_then_falls_back_to_raw_transcript(tmp_path: Path) -> None:
    fake = FakeSarvamClient(
        chat_outcomes=[
            _chat_response("Sure! Here are your tasks: not valid json"),
            _chat_response("{still broken json"),
        ]
    )
    raw_note = "repu dentist appointment book cheyyali"
    with _build_test_client(tmp_path, fake) as client:
        resp = client.post("/api/text-tasks", json={"text": raw_note})
        assert resp.status_code == 200
        body = resp.json()

        assert len(fake.chat_calls) == 2
        assert body["fallback_used"] is True
        assert len(body["tasks"]) == 1
        assert body["tasks"][0]["title"] == raw_note
        assert body["tasks"][0]["when"] == "later"
        assert body["tasks"][0]["priority"] == "normal"


def test_content_none_handled_gracefully(tmp_path: Path) -> None:
    fake = FakeSarvamClient(
        chat_outcomes=[
            _chat_response(None),
            _chat_response(None),
        ]
    )
    raw_note = "kal evening gym jana hai"
    with _build_test_client(tmp_path, fake) as client:
        resp = client.post("/api/text-tasks", json={"text": raw_note})
        assert resp.status_code == 200
        body = resp.json()

        assert len(fake.chat_calls) == 2
        assert body["fallback_used"] is True
        assert body["tasks"][0]["title"] == raw_note
        assert body["tasks"][0]["when"] == "later"


def test_digest_under_60_words_and_audio_cached_on_repeat_clicks(tmp_path: Path) -> None:
    verbose_75_words = " ".join(f"word{i}" for i in range(75))
    fake = FakeSarvamClient(
        chat_outcomes=[
            # First call: extract task
            _chat_response(
                json.dumps(
                    [
                        {
                            "title": "Ship Rambl MVP",
                            "when": "today",
                            "due_hint": "tonight",
                            "priority": "high",
                        }
                    ]
                )
            ),
            # Second call: digest summary (intentionally verbose to verify <60-word enforcement)
            _chat_response(verbose_75_words),
        ]
    )
    with _build_test_client(tmp_path, fake) as client:
        add_resp = client.post("/api/text-tasks", json={"text": "Ship Rambl MVP tonight"})
        assert add_resp.status_code == 200
        assert len(fake.tts_calls) == 1  # confirmation TTS

        digest_1 = client.post("/api/digest")
        assert digest_1.status_code == 200
        d1 = digest_1.json()
        assert len(d1["digest_text"].split()) < 60
        assert d1["audio_base64"] == FAKE_WAV_B64
        assert d1["cached"] is False
        assert len(fake.tts_calls) == 2

        # Second click must reuse cached digest text + cached audio without spending credits
        digest_2 = client.post("/api/digest")
        assert digest_2.status_code == 200
        d2 = digest_2.json()
        assert d2["digest_text"] == d1["digest_text"]
        assert d2["audio_base64"] == FAKE_WAV_B64
        assert d2["cached"] is True
        assert len(fake.tts_calls) == 2  # No additional TTS call


def test_tts_model_unset_uses_flash_default_and_telugu_persona(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    fake = FakeSarvamClient()
    with caplog.at_level(logging.INFO):
        with _build_test_client(tmp_path, fake, tts_model_raw=None, tts_speaker=None) as client:
            health = client.get("/api/health").json()
            assert health["tts_model_kind"] == "flash"

            resp = client.post("/api/text-tasks", json={"text": "ivvala standup"})
            assert resp.status_code == 200

            assert len(fake.tts_calls) == 1
            tts_call = fake.tts_calls[0]
            assert tts_call["model"] == DEFAULT_TTS_MODEL
            assert tts_call["language_code"] == "te-IN"
            assert tts_call["speaker"] == DEFAULT_FLASH_TELUGU_SPEAKER
            assert "tts_model: flash" in caplog.text


def test_tts_model_env_passed_through_and_never_in_logs_or_responses(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    secret_env_model = "bulbul:private-beta-canary-42"
    fake = FakeSarvamClient()
    with caplog.at_level(logging.DEBUG):
        with _build_test_client(
            tmp_path, fake, tts_model_raw=secret_env_model, tts_speaker=None
        ) as client:
            health_resp = client.get("/api/health")
            text_resp = client.post("/api/text-tasks", json={"text": "ivvala demo prep"})
            digest_resp = client.post("/api/digest")

            assert health_resp.status_code == 200
            assert text_resp.status_code == 200
            assert digest_resp.status_code == 200

            # Env model passed through; speaker omitted when unset for non-flash model
            assert fake.tts_calls[0]["model"] == secret_env_model
            assert "speaker" not in fake.tts_calls[0]

            # Raw model value must NEVER appear in logs or any HTTP response
            assert secret_env_model not in caplog.text
            assert "tts_model: beta" in caplog.text
            for r in (health_resp, text_resp, digest_resp):
                assert secret_env_model not in r.text
                assert secret_env_model not in str(r.headers)


def test_oversized_and_non_audio_uploads_rejected(tmp_path: Path) -> None:
    fake = FakeSarvamClient()
    with _build_test_client(tmp_path, fake, max_upload_bytes=1024) as client:
        # Non-audio content type rejected
        bad_type = client.post(
            "/api/voice-tasks",
            files={"file": ("notes.txt", b"hello world", "text/plain")},
        )
        assert bad_type.status_code == 415

        # Oversized audio upload rejected
        oversized = client.post(
            "/api/voice-tasks",
            files={"file": ("big.wav", b"\x00" * 2048, "audio/wav")},
        )
        assert oversized.status_code == 413

        # Empty audio upload rejected
        empty = client.post(
            "/api/voice-tasks",
            files={"file": ("empty.wav", b"", "audio/wav")},
        )
        assert empty.status_code == 400

        # No Sarvam credits were spent on rejected uploads
        assert len(fake.stt_calls) == 0


def test_rate_limit_returns_429(tmp_path: Path) -> None:
    fake = FakeSarvamClient()
    with _build_test_client(tmp_path, fake, rate_limit="2/minute") as client:
        r1 = client.post("/api/digest")
        r2 = client.post("/api/digest")
        r3 = client.post("/api/digest")

        assert r1.status_code == 200
        assert r2.status_code == 200
        assert r3.status_code == 429
        assert "Too many requests" in r3.json()["detail"]


def test_retry_policy_retries_5xx_once_and_never_retries_4xx(tmp_path: Path) -> None:
    # 503 followed by success -> retries once and succeeds
    fake_5xx = FakeSarvamClient(
        chat_outcomes=[
            ApiError(status_code=503, body="temporary outage"),
            _chat_response(
                json.dumps(
                    [
                        {
                            "title": "Recovered task",
                            "when": "today",
                            "due_hint": "",
                            "priority": "normal",
                        }
                    ]
                )
            ),
        ]
    )
    with _build_test_client(tmp_path / "sub1", fake_5xx) as client:
        ok = client.post("/api/text-tasks", json={"text": "test retry"})
        assert ok.status_code == 200
        assert len(fake_5xx.chat_calls) == 2

    # 400 bad request -> never retried
    fake_4xx = FakeSarvamClient(chat_outcomes=[ApiError(status_code=400, body="invalid request")])
    with _build_test_client(tmp_path / "sub2", fake_4xx) as client:
        fail = client.post("/api/text-tasks", json={"text": "test no retry"})
        assert fail.status_code == 502
        assert len(fake_4xx.chat_calls) == 1


def test_security_headers_and_cors_allowlist(tmp_path: Path) -> None:
    fake = FakeSarvamClient()
    with _build_test_client(tmp_path, fake) as client:
        allowed = client.get("/api/health", headers={"Origin": "http://localhost:5173"})
        assert allowed.status_code == 200
        assert allowed.headers.get("access-control-allow-origin") == "http://localhost:5173"
        assert allowed.headers.get("x-content-type-options") == "nosniff"
        assert allowed.headers.get("x-frame-options") == "DENY"
        assert allowed.headers.get("referrer-policy") == "no-referrer"
        assert "default-src 'none'" in allowed.headers.get("content-security-policy", "")

        blocked = client.get("/api/health", headers={"Origin": "https://evil.example"})
        assert blocked.status_code == 200
        assert "access-control-allow-origin" not in blocked.headers
