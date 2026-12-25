"""FastAPI application for Rambl — Just rambl. We'll sort it."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, File, HTTPException, Request, UploadFile, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from slowapi import Limiter
from slowapi.errors import RateLimitExceeded
from slowapi.util import get_remote_address
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import Response

from backend import db
from backend.config import Settings, load_backend_dotenv
from backend.sarvam_service import (
    SarvamConfigError,
    SarvamPipeline,
    SarvamUpstreamError,
    build_confirmation_text,
)
from backend.schemas import (
    DeleteResponse,
    DigestResponse,
    HealthResponse,
    TaskListResponse,
    TaskOut,
    TaskPatchRequest,
    TextTasksRequest,
    VoiceTasksResponse,
)

load_backend_dotenv()

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)
logger = logging.getLogger("rambl.api")

ALLOWED_AUDIO_MIME_EXTENSIONS: dict[str, str] = {
    "audio/webm": ".webm",
    "audio/ogg": ".ogg",
    "audio/wav": ".wav",
    "audio/x-wav": ".wav",
    "audio/wave": ".wav",
    "audio/mpeg": ".mp3",
    "audio/mp3": ".mp3",
    "audio/mp4": ".m4a",
    "audio/m4a": ".m4a",
    "audio/x-m4a": ".m4a",
    "audio/aac": ".aac",
    "audio/flac": ".flac",
    "audio/opus": ".opus",
    "audio/amr": ".amr",
}

UPLOAD_CHUNK_SIZE = 64 * 1024  # 64 KB


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """Attach baseline security headers to every API response."""

    async def dispatch(self, request: Request, call_next) -> Response:  # type: ignore[override]
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Content-Security-Policy"] = (
            "default-src 'none'; frame-ancestors 'none'; base-uri 'none'"
        )
        return response


def _normalize_mime_type(raw_content_type: str | None) -> str:
    if not raw_content_type:
        return ""
    return raw_content_type.split(";", 1)[0].strip().lower()


async def _read_validated_audio(file: UploadFile, max_bytes: int) -> tuple[bytes, str, str]:
    base_mime = _normalize_mime_type(file.content_type)
    ext = ALLOWED_AUDIO_MIME_EXTENSIONS.get(base_mime)
    if ext is None:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail="Unsupported file type. Please upload an audio recording.",
        )

    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = await file.read(UPLOAD_CHUNK_SIZE)
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            raise HTTPException(
                status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                detail="Audio file is too large. Maximum size is 10 MB.",
            )
        chunks.append(chunk)

    if total == 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Audio recording was empty. Please try speaking again.",
        )

    safe_filename = f"rambl_recording{ext}"
    return b"".join(chunks), safe_filename, base_mime


def create_app(
    settings: Settings | None = None,
    pipeline: SarvamPipeline | None = None,
) -> FastAPI:
    """Create and configure the Rambl FastAPI application."""
    app_settings = settings or Settings.from_env()
    app_pipeline = pipeline or SarvamPipeline(app_settings)
    limiter = Limiter(key_func=get_remote_address)

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        await asyncio.to_thread(db.init_db, app_settings.db_path)
        logger.info("rambl_started tts_model: %s", app_settings.tts_model_kind)
        try:
            yield
        finally:
            await app_pipeline.close()

    application = FastAPI(
        title="Rambl API",
        description="Just rambl. We'll sort it.",
        version="0.1.0",
        lifespan=lifespan,
    )
    application.state.limiter = limiter
    application.state.settings = app_settings
    application.state.pipeline = app_pipeline

    application.add_middleware(SecurityHeadersMiddleware)
    application.add_middleware(
        CORSMiddleware,
        allow_origins=list(app_settings.cors_origins),
        allow_credentials=False,
        allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type"],
    )

    @application.exception_handler(RateLimitExceeded)
    async def _rate_limit_handler(_request: Request, _exc: RateLimitExceeded) -> JSONResponse:
        return JSONResponse(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            content={"detail": "Too many requests. Please wait a minute and try again."},
            headers={"Retry-After": "60"},
        )

    @application.exception_handler(SarvamConfigError)
    async def _config_error_handler(_request: Request, _exc: SarvamConfigError) -> JSONResponse:
        logger.error("sarvam_config_missing")
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content={"detail": "Voice service is not configured on the server."},
        )

    @application.exception_handler(SarvamUpstreamError)
    async def _upstream_error_handler(_request: Request, exc: SarvamUpstreamError) -> JSONResponse:
        logger.error("sarvam_upstream_failure http_status=%s", exc.status_code)
        return JSONResponse(
            status_code=status.HTTP_502_BAD_GATEWAY,
            content={"detail": "Voice service is temporarily unavailable. Please try again."},
        )

    @application.exception_handler(Exception)
    async def _unhandled_exception_handler(_request: Request, exc: Exception) -> JSONResponse:
        logger.error("unhandled_server_error error_type=%s", type(exc).__name__)
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={"detail": "Something went wrong on our side. Please try again."},
        )

    @application.get("/api/health", response_model=HealthResponse)
    async def health() -> HealthResponse:
        return HealthResponse(status="ok", tts_model_kind=app_settings.tts_model_kind)

    @application.get("/api/tasks", response_model=TaskListResponse)
    async def get_tasks() -> TaskListResponse:
        tasks = await asyncio.to_thread(db.list_tasks, app_settings.db_path)
        return TaskListResponse(tasks=tasks)

    @application.patch("/api/tasks/{task_id}", response_model=TaskOut)
    async def patch_task(task_id: int, payload: TaskPatchRequest) -> TaskOut:
        updated = await asyncio.to_thread(
            db.update_task_done, app_settings.db_path, task_id, payload.done
        )
        if updated is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Task not found.",
            )
        return updated

    @application.delete("/api/tasks/{task_id}", response_model=DeleteResponse)
    async def remove_task(task_id: int) -> DeleteResponse:
        deleted = await asyncio.to_thread(db.delete_task, app_settings.db_path, task_id)
        if not deleted:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Task not found.",
            )
        return DeleteResponse(deleted=True, id=task_id)

    @application.post("/api/voice-tasks", response_model=VoiceTasksResponse)
    @limiter.limit(app_settings.rate_limit)
    async def create_voice_tasks(
        request: Request,
        file: UploadFile = File(...),
    ) -> VoiceTasksResponse:
        del request  # required by slowapi decorator
        audio_bytes, safe_filename, base_mime = await _read_validated_audio(
            file, app_settings.max_upload_bytes
        )
        transcript, language_code = await app_pipeline.transcribe_audio(
            audio_bytes=audio_bytes,
            filename=safe_filename,
            content_type=base_mime,
        )
        if not transcript:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="We couldn't hear any speech in that recording. Please try again.",
            )

        extracted, fallback_used = await app_pipeline.extract_tasks(transcript)
        saved_tasks = await asyncio.to_thread(db.insert_tasks, app_settings.db_path, extracted)
        confirmation_text = build_confirmation_text(extracted, transcript, language_code)

        audio_b64: str | None = None
        tts_warning: str | None = None
        try:
            audio_b64 = await app_pipeline.synthesize_speech(confirmation_text)
        except (SarvamUpstreamError, SarvamConfigError):
            logger.warning("confirmation_tts_skipped tts_model: %s", app_settings.tts_model_kind)
            tts_warning = "Tasks saved, but spoken confirmation is temporarily unavailable."

        return VoiceTasksResponse(
            transcript=transcript,
            language_code=language_code,
            tasks=saved_tasks,
            confirmation_text=confirmation_text,
            confirmation_audio_base64=audio_b64,
            audio_mime_type="audio/wav",
            fallback_used=fallback_used,
            tts_warning=tts_warning,
        )

    @application.post("/api/text-tasks", response_model=VoiceTasksResponse)
    @limiter.limit(app_settings.rate_limit)
    async def create_text_tasks(
        request: Request,
        payload: TextTasksRequest,
    ) -> VoiceTasksResponse:
        del request  # required by slowapi decorator
        extracted, fallback_used = await app_pipeline.extract_tasks(payload.text)
        saved_tasks = await asyncio.to_thread(db.insert_tasks, app_settings.db_path, extracted)
        confirmation_text = build_confirmation_text(extracted, payload.text, None)

        audio_b64: str | None = None
        tts_warning: str | None = None
        try:
            audio_b64 = await app_pipeline.synthesize_speech(confirmation_text)
        except (SarvamUpstreamError, SarvamConfigError):
            logger.warning("confirmation_tts_skipped tts_model: %s", app_settings.tts_model_kind)
            tts_warning = "Tasks saved, but spoken confirmation is temporarily unavailable."

        return VoiceTasksResponse(
            transcript=payload.text,
            language_code=None,
            tasks=saved_tasks,
            confirmation_text=confirmation_text,
            confirmation_audio_base64=audio_b64,
            audio_mime_type="audio/wav",
            fallback_used=fallback_used,
            tts_warning=tts_warning,
        )

    @application.post("/api/digest", response_model=DigestResponse)
    @limiter.limit(app_settings.rate_limit)
    async def speak_digest(request: Request) -> DigestResponse:
        del request  # required by slowapi decorator
        tasks = await asyncio.to_thread(db.list_tasks, app_settings.db_path)
        digest_text, audio_b64, cached = await app_pipeline.generate_digest(tasks)
        return DigestResponse(
            digest_text=digest_text,
            audio_base64=audio_b64,
            audio_mime_type="audio/wav",
            cached=cached,
        )

    return application


app = create_app()
