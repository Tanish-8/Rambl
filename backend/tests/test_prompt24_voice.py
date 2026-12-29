"""Prompt 24 regression tests: multipart voice upload on /api/profile-setup."""

from __future__ import annotations

import json
from pathlib import Path

import httpx
from fastapi.testclient import TestClient

from backend.config import Settings
from backend.main import create_app
from backend.sarvam_service import SarvamPipeline
from backend.tests.test_prompt3 import (
    ScriptedSarvamClient,
    _chat_response,
    _mock_fetcher,
)


def _build_client(
    tmp_path: Path,
    fake: ScriptedSarvamClient,
) -> TestClient:
    settings = Settings(
        sarvam_api_key="super-secret-api-key-test",
        db_path=tmp_path / "rambl_p24.db",
    )
    app = create_app(
        settings=settings,
        pipeline=SarvamPipeline(settings, client=fake),
        fetcher=_mock_fetcher(lambda _r: httpx.Response(200, json={"hits": []})),
    )
    return TestClient(app)


def test_profile_setup_voice_multipart_succeeds_for_webm_and_mp4(tmp_path: Path) -> None:
    """Regression: request.form() returns Starlette UploadFile, not fastapi.UploadFile."""
    fake = ScriptedSarvamClient(
        chat_outcomes=[
            _chat_response(
                json.dumps(
                    {
                        "name": "Sri Lakshmi Kirana",
                        "kind": "business",
                        "owner_name": "Ramesh",
                        "business_name": "Sri Lakshmi Kirana",
                        "business_type": "kirana",
                        "language_mix": "hi-en",
                        "script": "roman",
                        "briefing_topics": ["FMCG prices"],
                        "vocabulary": ["udhaar"],
                        "watch_items": ["Rice stock"],
                        "briefing_time": "08:30",
                    }
                )
            ),
            _chat_response(
                json.dumps(
                    {
                        "name": "Sri Lakshmi Kirana",
                        "kind": "business",
                        "owner_name": "Ramesh",
                        "business_name": "Sri Lakshmi Kirana",
                        "business_type": "kirana",
                        "language_mix": "en",
                        "script": "native",
                        "briefing_topics": ["FMCG prices"],
                        "vocabulary": ["udhaar"],
                        "watch_items": ["Rice stock"],
                        "briefing_time": "09:00",
                    }
                )
            ),
        ]
    )

    with _build_client(tmp_path, fake) as client:
        # 1. Onboarding voice create with audio/webm;codecs=opus
        resp = client.post(
            "/api/profile-setup",
            files={
                "file": (
                    "rambl_recording.webm",
                    b"fake-webm-audio-bytes",
                    "audio/webm;codecs=opus",
                )
            },
        )
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["mode"] == "create"
        assert body["proposed"]["name"] == "Sri Lakshmi Kirana"
        assert body["transcript"]
        assert body["confirmation_audio_base64"]

        # Confirm to persist space
        confirm = client.post(
            "/api/profile-setup/confirm",
            json={"proposal_id": body["proposal_id"]},
        )
        assert confirm.status_code == 200
        created_id = confirm.json()["profile"]["id"]

        # 2. Admin voice customize existing space with audio/mp4 (.m4a)
        fake.stt_transcript = "English lo matladu, briefing at 09:00"
        update_resp = client.post(
            "/api/profile-setup",
            files={
                "file": (
                    "rambl_recording.m4a",
                    b"fake-mp4-audio-bytes",
                    "audio/mp4",
                )
            },
            data={"profile_id": created_id},
        )
        assert update_resp.status_code == 200, update_resp.text
        upd = update_resp.json()
        assert upd["mode"] == "update"
        assert upd["target_profile_id"] == created_id
        assert upd["proposed"]["language_mix"] == "en"
        assert len(upd["diff"]) >= 1


def test_profile_setup_voice_multipart_validation_errors(tmp_path: Path) -> None:
    """Reject non-audio MIME (415), empty audio (400), and missing file+text (422)."""
    fake = ScriptedSarvamClient()

    with _build_client(tmp_path, fake) as client:
        # Unsupported MIME type -> 415
        bad_mime = client.post(
            "/api/profile-setup",
            files={"file": ("notes.txt", b"not audio", "text/plain")},
        )
        assert bad_mime.status_code == 415

        # Empty audio upload -> 400 (not swallowed as missing file)
        empty_audio = client.post(
            "/api/profile-setup",
            files={"file": ("rambl_recording.webm", b"", "audio/webm")},
        )
        assert empty_audio.status_code == 400
        assert "empty" in empty_audio.json()["detail"].lower()

        # Multipart with neither file nor text -> 422
        missing_both = client.post(
            "/api/profile-setup",
            files={"profile_id": (None, "")},
        )
        assert missing_both.status_code == 422
        assert "voice recording or text" in missing_both.json()["detail"].lower()
