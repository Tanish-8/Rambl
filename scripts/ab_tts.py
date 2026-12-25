"""Private local A/B TTS comparison script for Rambl.

Generates one sentence with the configured env TTS model (if set) and with bulbul:v4-flash,
writes both WAV files to a gitignored local folder, and reports latency for each.
Never prints SARVAM_TTS_MODEL or SARVAM_API_KEY.
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import sys
import time
from pathlib import Path
from typing import Any

from sarvamai import AsyncSarvamAI

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from backend.config import (  # noqa: E402
    DEFAULT_FLASH_TELUGU_SPEAKER,
    DEFAULT_TTS_LANGUAGE,
    DEFAULT_TTS_MODEL,
    Settings,
    load_backend_dotenv,
)

DEFAULT_OUT_DIR = REPO_ROOT / "scripts" / "ab_outputs"
TIMEOUT_SECONDS = 25


async def _synthesize_one(
    client: AsyncSarvamAI,
    *,
    label: str,
    model: str,
    speaker: str | None,
    text: str,
    language_code: str,
    output_path: Path,
) -> None:
    kwargs: dict[str, Any] = {
        "text": text,
        "language_code": language_code,
        "model": model,
        "enable_preprocessing": True,
        "output_audio_codec": "wav",
        "request_options": {"timeout_in_seconds": TIMEOUT_SECONDS, "max_retries": 0},
    }
    if speaker:
        kwargs["speaker"] = speaker

    started = time.perf_counter()
    response = await client.text_to_speech.convert(**kwargs)
    latency_ms = int((time.perf_counter() - started) * 1000)

    audios = getattr(response, "audios", None)
    if not audios or not isinstance(audios[0], str):
        raise RuntimeError(f"TTS returned no audio for {label}")

    audio_bytes = base64.b64decode(audios[0])
    await asyncio.to_thread(_write_audio_file, output_path, audio_bytes)
    print(
        f"tts_model: {label:<5} | latency_ms={latency_ms:>5} "
        f"| bytes={len(audio_bytes)} | file={output_path}"
    )


def _write_audio_file(output_path: Path, audio_bytes: bytes) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_bytes(audio_bytes)


async def _run(text: str, language_code: str, out_dir: Path) -> int:
    load_backend_dotenv()
    settings = Settings.from_env()
    if not settings.sarvam_api_key:
        print("Error: SARVAM_API_KEY is missing in backend/.env.", file=sys.stderr)
        return 1

    client = AsyncSarvamAI(
        api_subscription_key=settings.sarvam_api_key,
        timeout=float(TIMEOUT_SECONDS),
    )
    try:
        flash_speaker = (
            DEFAULT_FLASH_TELUGU_SPEAKER
            if language_code == "te-IN"
            else settings.sarvam_tts_speaker
        )
        await _synthesize_one(
            client,
            label="flash",
            model=DEFAULT_TTS_MODEL,
            speaker=flash_speaker,
            text=text,
            language_code=language_code,
            output_path=out_dir / "tts_flash.wav",
        )

        if settings.sarvam_tts_model_raw:
            await _synthesize_one(
                client,
                label="beta",
                model=settings.sarvam_tts_model_raw,
                speaker=settings.sarvam_tts_speaker,
                text=text,
                language_code=language_code,
                output_path=out_dir / "tts_beta.wav",
            )
        else:
            print("tts_model: beta  | skipped (SARVAM_TTS_MODEL is not set in backend/.env)")
    finally:
        wrapper = getattr(client, "_client_wrapper", None)
        httpx_wrapper = getattr(wrapper, "httpx_client", None)
        inner = getattr(httpx_wrapper, "httpx_client", None)
        if inner is not None and hasattr(inner, "aclose"):
            await inner.aclose()

    return 0


def main() -> int:
    parser = argparse.ArgumentParser(
        description="A/B compare the env TTS model against bulbul:v4-flash on one sentence."
    )
    parser.add_argument(
        "text",
        help="Sentence to synthesize with both models.",
    )
    parser.add_argument(
        "--language-code",
        default=DEFAULT_TTS_LANGUAGE,
        help="BCP-47 language code for TTS (default: te-IN).",
    )
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=DEFAULT_OUT_DIR,
        help="Local gitignored directory for generated WAV files.",
    )
    args = parser.parse_args()
    return asyncio.run(_run(args.text, args.language_code, args.out_dir))


if __name__ == "__main__":
    raise SystemExit(main())
