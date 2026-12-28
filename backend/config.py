"""Backend configuration loaded exclusively from backend environment variables."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parent
REPO_ROOT = BACKEND_DIR.parent

DEFAULT_TTS_MODEL = "bulbul:v4-flash"
DEFAULT_FLASH_TELUGU_SPEAKER = "kavitha_te_conversation"
DEFAULT_TTS_LANGUAGE = "te-IN"
DEFAULT_DB_PATH = BACKEND_DIR / "rambl.db"
DEFAULT_FRONTEND_DIST_DIR = REPO_ROOT / "frontend" / "dist"
DEFAULT_PORT = 8010
MAX_UPLOAD_BYTES = 10 * 1024 * 1024  # 10 MB
MAX_DOCUMENT_UPLOAD_BYTES = 5 * 1024 * 1024  # 5 MB

ALLOWED_CORS_ORIGINS: tuple[str, ...] = (
    "http://localhost:5173",
    "http://127.0.0.1:5173",
)

TtsModelKind = Literal["beta", "flash"]


def parse_port_env(raw: str | None, default: int = DEFAULT_PORT) -> int:
    """Parse PORT environment variable into a valid TCP port (1..65535)."""
    if raw is None or not raw.strip():
        return default
    try:
        parsed = int(raw.strip())
    except ValueError:
        return default
    return parsed if 1 <= parsed <= 65535 else default


def parse_cors_origins_env(
    raw: str | None,
    default: tuple[str, ...] = ALLOWED_CORS_ORIGINS,
) -> tuple[str, ...]:
    """Parse comma-separated RAMBL_CORS_ORIGINS, rejecting wildcards."""
    if raw is None or not raw.strip():
        return default
    origins: list[str] = []
    for part in raw.split(","):
        cleaned = part.strip().rstrip("/")
        if not cleaned or cleaned == "*":
            continue
        if not (cleaned.startswith("http://") or cleaned.startswith("https://")):
            continue
        if cleaned not in origins:
            origins.append(cleaned)
    return tuple(origins) if origins else default


def _parse_bool_env(name: str, default: bool = True) -> bool:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    lowered = raw.strip().lower()
    if default:
        return lowered not in {"0", "false", "no", "off"}
    return lowered in {"1", "true", "yes", "on"}


def load_backend_dotenv() -> None:
    """Load backend/.env if present, falling back to repo-root .env without overriding env vars."""
    backend_env = BACKEND_DIR / ".env"
    root_env = REPO_ROOT / ".env"
    if backend_env.is_file():
        load_dotenv(backend_env, override=False)
    elif root_env.is_file():
        load_dotenv(root_env, override=False)


@dataclass(frozen=True)
class Settings:
    """Application settings. Sensitive fields are excluded from repr."""

    sarvam_api_key: str = field(default="", repr=False)
    sarvam_tts_model_raw: str | None = field(default=None, repr=False)
    sarvam_tts_speaker: str | None = None
    db_path: Path = DEFAULT_DB_PATH
    frontend_dist_dir: Path | None = DEFAULT_FRONTEND_DIST_DIR
    port: int = DEFAULT_PORT
    cors_origins: tuple[str, ...] = ALLOWED_CORS_ORIGINS
    rate_limit: str = "20/minute"
    max_upload_bytes: int = MAX_UPLOAD_BYTES
    max_document_upload_bytes: int = MAX_DOCUMENT_UPLOAD_BYTES
    enable_translate: bool = True
    enable_doc_ai: bool = True
    enable_prism: bool = True
    enable_family: bool = True
    demo_mode: bool = False

    @classmethod
    def from_env(cls) -> Settings:
        api_key = os.getenv("SARVAM_API_KEY", "").strip()
        raw_tts_model = os.getenv("SARVAM_TTS_MODEL", "").strip() or None
        raw_tts_speaker = os.getenv("SARVAM_TTS_SPEAKER", "").strip() or None
        db_override = os.getenv("RAMBL_DB_PATH", "").strip()
        db_path = Path(db_override) if db_override else DEFAULT_DB_PATH
        dist_override = os.getenv("RAMBL_FRONTEND_DIST", "").strip()
        frontend_dist_dir = Path(dist_override) if dist_override else DEFAULT_FRONTEND_DIST_DIR
        port = parse_port_env(os.getenv("PORT"), DEFAULT_PORT)
        cors_origins = parse_cors_origins_env(
            os.getenv("RAMBL_CORS_ORIGINS"),
            ALLOWED_CORS_ORIGINS,
        )
        rate_limit = os.getenv("RAMBL_RATE_LIMIT", "20/minute").strip() or "20/minute"
        return cls(
            sarvam_api_key=api_key,
            sarvam_tts_model_raw=raw_tts_model,
            sarvam_tts_speaker=raw_tts_speaker,
            db_path=db_path,
            frontend_dist_dir=frontend_dist_dir,
            port=port,
            cors_origins=cors_origins,
            rate_limit=rate_limit,
            enable_translate=_parse_bool_env("RAMBL_ENABLE_TRANSLATE", True),
            enable_doc_ai=_parse_bool_env("RAMBL_ENABLE_DOC_AI", True),
            enable_prism=_parse_bool_env("RAMBL_ENABLE_PRISM", True),
            enable_family=_parse_bool_env("RAMBL_ENABLE_FAMILY", True),
            demo_mode=_parse_bool_env("RAMBL_DEMO_MODE", False),
        )

    @property
    def tts_model(self) -> str:
        """Actual model string sent to Sarvam TTS; never log or expose this."""
        return self.sarvam_tts_model_raw or DEFAULT_TTS_MODEL

    @property
    def tts_model_kind(self) -> TtsModelKind:
        """Safe label for logs and cache keys: 'beta' when env model is set, else 'flash'."""
        return "beta" if self.sarvam_tts_model_raw else "flash"

    @property
    def resolved_tts_speaker(self) -> str | None:
        """Speaker from env if set; Telugu flash persona for flash fallback; omitted otherwise."""
        if self.sarvam_tts_speaker:
            return self.sarvam_tts_speaker
        if self.tts_model_kind == "flash":
            return DEFAULT_FLASH_TELUGU_SPEAKER
        return None
