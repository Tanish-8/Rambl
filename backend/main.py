"""FastAPI application for Rambl — Just rambl. We'll sort it."""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import Body, FastAPI, File, Form, HTTPException, Query, Request, UploadFile, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import ValidationError
from slowapi import Limiter
from slowapi.errors import RateLimitExceeded
from slowapi.util import get_remote_address
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import Response

from backend import db
from backend.briefing_service import generate_morning_briefing
from backend.config import Settings, load_backend_dotenv
from backend.data_fetchers import BriefingDataFetcher
from backend.doc_extract import (
    ALLOWED_DOCUMENT_MIME_EXTENSIONS,
    DOC_AI_POLL_INTERVAL_SECONDS,
    DocumentFeatureDisabledError,
    DocumentProposalStore,
    extract_document_proposal,
)
from backend.profile_setup import ProposalStore, build_profile_setup_proposal
from backend.sarvam_service import (
    SarvamConfigError,
    SarvamPipeline,
    SarvamUpstreamError,
    build_confirmation_text,
    build_dues_reminder_draft,
)
from backend.schemas import (
    DEFAULT_PROFILE_ID,
    MAX_LEDGER_AMOUNT_INR,
    BriefingRequest,
    BriefingResponse,
    DeleteResponse,
    DigestRequest,
    DigestResponse,
    DocumentConfirmRequest,
    DocumentConfirmResponse,
    DocumentProposalResponse,
    DuesReminderDraftRequest,
    DuesReminderDraftResponse,
    ExtractedLedgerEntry,
    HealthResponse,
    LedgerCreateRequest,
    LedgerEntryOut,
    LedgerListResponse,
    ProfileCreateRequest,
    ProfileDeleteResponse,
    ProfileListResponse,
    ProfileOut,
    ProfileSetupConfirmRequest,
    ProfileSetupConfirmResponse,
    ProfileSetupProposalResponse,
    ProfileUpdateRequest,
    TaskListResponse,
    TaskOut,
    TaskPatchRequest,
    TextTasksRequest,
    TranslateRequest,
    TranslateResponse,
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


async def _read_validated_document(file: UploadFile, max_bytes: int) -> tuple[bytes, str, str]:
    base_mime = _normalize_mime_type(file.content_type)
    ext = ALLOWED_DOCUMENT_MIME_EXTENSIONS.get(base_mime)
    if ext is None:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail="Unsupported file type. Upload a PDF, PNG, JPEG, or TIFF bill or notice.",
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
                detail="Document file is too large. Maximum size is 5 MB.",
            )
        chunks.append(chunk)

    if total == 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded document was empty. Please select a valid bill or notice.",
        )

    safe_filename = f"rambl_document{ext}"
    return b"".join(chunks), safe_filename, base_mime


def create_app(
    settings: Settings | None = None,
    pipeline: SarvamPipeline | None = None,
    fetcher: BriefingDataFetcher | None = None,
    doc_poll_interval_seconds: float = DOC_AI_POLL_INTERVAL_SECONDS,
) -> FastAPI:
    """Create and configure the Rambl FastAPI application."""
    app_settings = settings or Settings.from_env()
    app_pipeline = pipeline or SarvamPipeline(app_settings)
    app_fetcher = fetcher or BriefingDataFetcher()
    proposal_store = ProposalStore()
    doc_proposal_store = DocumentProposalStore()
    limiter = Limiter(key_func=get_remote_address)

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        await asyncio.to_thread(db.init_db, app_settings.db_path)
        logger.info("rambl_started tts_model: %s", app_settings.tts_model_kind)
        try:
            yield
        finally:
            await app_pipeline.close()
            await app_fetcher.close()

    application = FastAPI(
        title="Rambl API",
        description="Just rambl. We'll sort it.",
        version="0.3.0",
        lifespan=lifespan,
    )
    application.state.limiter = limiter
    application.state.settings = app_settings
    application.state.pipeline = app_pipeline
    application.state.fetcher = app_fetcher
    application.state.proposal_store = proposal_store
    application.state.doc_proposal_store = doc_proposal_store

    application.add_middleware(SecurityHeadersMiddleware)
    application.add_middleware(
        CORSMiddleware,
        allow_origins=list(app_settings.cors_origins),
        allow_credentials=False,
        allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type"],
    )

    async def _require_profile(profile_id: str) -> ProfileOut:
        profile = await asyncio.to_thread(db.get_profile, app_settings.db_path, profile_id)
        if profile is None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Unknown profile.",
            )
        return profile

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

    # ---- Profiles CRUD ----

    @application.get("/api/profiles", response_model=ProfileListResponse)
    async def get_profiles() -> ProfileListResponse:
        profiles = await asyncio.to_thread(db.list_profiles, app_settings.db_path)
        return ProfileListResponse(profiles=profiles)

    @application.post(
        "/api/profiles",
        response_model=ProfileOut,
        status_code=status.HTTP_201_CREATED,
    )
    @limiter.limit(app_settings.rate_limit)
    async def create_profile_route(
        request: Request,
        payload: ProfileCreateRequest,
    ) -> ProfileOut:
        del request
        try:
            return await asyncio.to_thread(db.create_profile, app_settings.db_path, payload)
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=str(exc),
            ) from exc

    @application.patch("/api/profiles/{profile_id}", response_model=ProfileOut)
    @limiter.limit(app_settings.rate_limit)
    async def update_profile_route(
        request: Request,
        profile_id: str,
        payload: ProfileUpdateRequest,
    ) -> ProfileOut:
        del request
        updated = await asyncio.to_thread(
            db.update_profile, app_settings.db_path, profile_id, payload
        )
        if updated is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Space not found.",
            )
        return updated

    @application.delete("/api/profiles/{profile_id}", response_model=ProfileDeleteResponse)
    @limiter.limit(app_settings.rate_limit)
    async def delete_profile_route(
        request: Request,
        profile_id: str,
        force: bool = Query(default=False),
    ) -> ProfileDeleteResponse:
        del request
        outcome = await asyncio.to_thread(
            db.delete_profile, app_settings.db_path, profile_id, force=force
        )
        if outcome == "not_found":
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Space not found.",
            )
        if outcome == "last_profile":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Cannot delete the last remaining space.",
            )
        if outcome == "has_data":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="This space has existing tasks or khata entries. Confirm force delete.",
            )
        return ProfileDeleteResponse(deleted=True, id=profile_id)

    # ---- Voice / Text Profile Setup Proposal & Confirmation ----

    @application.post("/api/profile-setup", response_model=ProfileSetupProposalResponse)
    @limiter.limit(app_settings.rate_limit)
    async def profile_setup_propose(request: Request) -> ProfileSetupProposalResponse:
        content_type = _normalize_mime_type(request.headers.get("content-type"))
        transcript = ""
        target_profile_id: str | None = None

        if content_type.startswith("multipart/form-data"):
            form = await request.form()
            raw_pid = form.get("profile_id")
            if isinstance(raw_pid, str) and raw_pid.strip():
                target_profile_id = raw_pid.strip()

            upload = form.get("file")
            raw_text = form.get("text")
            if isinstance(upload, UploadFile):
                audio_bytes, safe_filename, base_mime = await _read_validated_audio(
                    upload, app_settings.max_upload_bytes
                )
                transcript, _lang = await app_pipeline.transcribe_audio(
                    audio_bytes=audio_bytes,
                    filename=safe_filename,
                    content_type=base_mime,
                )
            elif isinstance(raw_text, str) and raw_text.strip():
                transcript = raw_text.strip()[:2000]
            else:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail="Provide either a voice recording or text to set up a space.",
                )
        else:
            try:
                body = await request.json()
            except (json.JSONDecodeError, ValueError) as exc:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail="Invalid JSON payload.",
                ) from exc
            if not isinstance(body, dict):
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail="Payload must be a JSON object.",
                )
            raw_text = body.get("text")
            if not isinstance(raw_text, str) or not raw_text.strip():
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail="Please describe the space or change you want.",
                )
            transcript = raw_text.strip()[:2000]
            raw_pid = body.get("profile_id")
            if isinstance(raw_pid, str) and raw_pid.strip():
                target_profile_id = raw_pid.strip()

        if not transcript:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="We couldn't hear any speech in that recording. Please try again.",
            )

        existing: ProfileOut | None = None
        if target_profile_id is not None:
            existing = await _require_profile(target_profile_id)

        (
            proposal,
            diff,
            confirmation_text,
            audio_b64,
            tts_warning,
        ) = await build_profile_setup_proposal(
            transcript=transcript,
            existing=existing,
            pipeline=app_pipeline,
            store=proposal_store,
        )
        return ProfileSetupProposalResponse(
            proposal_id=proposal.proposal_id,
            mode=proposal.mode,
            target_profile_id=proposal.target_profile_id,
            transcript=transcript,
            proposed=proposal.proposed,
            diff=diff,
            confirmation_text=confirmation_text,
            confirmation_audio_base64=audio_b64,
            audio_mime_type="audio/wav",
            tts_warning=tts_warning,
        )

    @application.post("/api/profile-setup/confirm", response_model=ProfileSetupConfirmResponse)
    @limiter.limit(app_settings.rate_limit)
    async def profile_setup_confirm(
        request: Request,
        payload: ProfileSetupConfirmRequest,
    ) -> ProfileSetupConfirmResponse:
        del request
        stored = proposal_store.pop(payload.proposal_id)
        if stored is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Setup proposal expired or was already confirmed. Please try again.",
            )

        # Re-validate server-side whether using stored draft or user-edited override
        if payload.override is not None:
            validated_create = payload.override
        else:
            draft = stored.proposed
            try:
                validated_create = ProfileCreateRequest(
                    id=draft.id if stored.mode == "create" else None,
                    name=draft.name,
                    kind=draft.kind,
                    owner_name=draft.owner_name,
                    business_name=draft.business_name,
                    business_type=draft.business_type,
                    language_mix=draft.language_mix,
                    script=draft.script,
                    tts_speaker=draft.tts_speaker,
                    briefing_topics=draft.briefing_topics,
                    vocabulary=draft.vocabulary,
                    watch_items=draft.watch_items,
                    briefing_time=draft.briefing_time,
                )
            except ValidationError as exc:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail="Proposed space fields failed validation.",
                ) from exc

        if stored.mode == "update" and stored.target_profile_id is not None:
            patch = ProfileUpdateRequest(
                name=validated_create.name,
                kind=validated_create.kind,
                owner_name=validated_create.owner_name,
                business_name=validated_create.business_name,
                business_type=validated_create.business_type,
                language_mix=validated_create.language_mix,
                script=validated_create.script,
                tts_speaker=validated_create.tts_speaker,
                briefing_topics=validated_create.briefing_topics,
                vocabulary=validated_create.vocabulary,
                watch_items=validated_create.watch_items,
                briefing_time=validated_create.briefing_time,
            )
            updated = await asyncio.to_thread(
                db.update_profile,
                app_settings.db_path,
                stored.target_profile_id,
                patch,
            )
            if updated is None:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Target space no longer exists.",
                )
            return ProfileSetupConfirmResponse(mode="update", profile=updated)

        try:
            created = await asyncio.to_thread(
                db.create_profile, app_settings.db_path, validated_create
            )
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=str(exc),
            ) from exc
        return ProfileSetupConfirmResponse(mode="create", profile=created)

    # ---- Tasks CRUD ----

    @application.get("/api/tasks", response_model=TaskListResponse)
    async def get_tasks(
        profile_id: str | None = Query(default=None),
    ) -> TaskListResponse:
        if profile_id is not None:
            await _require_profile(profile_id)
        tasks = await asyncio.to_thread(db.list_tasks, app_settings.db_path, profile_id)
        return TaskListResponse(tasks=tasks)

    @application.patch("/api/tasks/{task_id}", response_model=TaskOut)
    async def patch_task(task_id: int, payload: TaskPatchRequest) -> TaskOut:
        update_done = "done" in payload.model_fields_set and payload.done is not None
        update_reminder = "reminder_at" in payload.model_fields_set
        updated = await asyncio.to_thread(
            db.update_task,
            app_settings.db_path,
            task_id,
            update_done=update_done,
            done=bool(payload.done) if update_done else False,
            update_reminder=update_reminder,
            reminder_at=payload.reminder_at,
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

    # ---- Voice & Text Capture (Tasks + Business Khata) ----

    @application.post("/api/voice-tasks", response_model=VoiceTasksResponse)
    @limiter.limit(app_settings.rate_limit)
    async def create_voice_tasks(
        request: Request,
        file: UploadFile = File(...),
        profile_id: str = Form(default=DEFAULT_PROFILE_ID),
    ) -> VoiceTasksResponse:
        del request  # required by slowapi decorator
        profile = await _require_profile(profile_id)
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

        decision = await app_pipeline.classify_intent(
            transcript,
            include_ledger=(profile.kind == "business"),
        )
        extracted_tasks, extracted_ledger, fallback_used = await app_pipeline.extract_capture(
            transcript,
            include_ledger=(profile.kind == "business"),
            vocabulary=profile.vocabulary,
            intent_hint=decision.intent if decision else None,
        )
        saved_tasks = (
            await asyncio.to_thread(
                db.insert_tasks, app_settings.db_path, extracted_tasks, profile.id
            )
            if extracted_tasks
            else []
        )
        saved_ledger = (
            await asyncio.to_thread(
                db.insert_ledger_entries, app_settings.db_path, extracted_ledger, profile.id
            )
            if extracted_ledger
            else []
        )

        confirmation_text = build_confirmation_text(
            extracted_tasks,
            transcript,
            language_code or profile.tts_language_code,
            language_mix=profile.language_mix,
            script=profile.script,
            ledger_entries=extracted_ledger,
        )

        audio_b64: str | None = None
        tts_warning: str | None = None
        try:
            audio_b64 = await app_pipeline.synthesize_speech_with_fallback(
                confirmation_text,
                language_code=profile.tts_language_code,
                speaker_override=profile.tts_speaker,
            )
        except (SarvamUpstreamError, SarvamConfigError):
            logger.warning(
                "confirmation_tts_skipped tts_model: %s language_code=%s",
                app_settings.tts_model_kind,
                profile.tts_language_code,
            )
            tts_warning = "Saved, but spoken confirmation is temporarily unavailable."

        return VoiceTasksResponse(
            transcript=transcript,
            language_code=language_code,
            tasks=saved_tasks,
            ledger_entries=saved_ledger,
            confirmation_text=confirmation_text,
            confirmation_audio_base64=audio_b64,
            audio_mime_type="audio/wav",
            fallback_used=fallback_used,
            tts_warning=tts_warning,
            detected_intent=decision.intent if decision else None,
            intent_label=decision.label if decision else None,
            intent_probability=decision.probability if decision else None,
        )

    @application.post("/api/text-tasks", response_model=VoiceTasksResponse)
    @limiter.limit(app_settings.rate_limit)
    async def create_text_tasks(
        request: Request,
        payload: TextTasksRequest,
    ) -> VoiceTasksResponse:
        del request  # required by slowapi decorator
        profile = await _require_profile(payload.profile_id)
        decision = await app_pipeline.classify_intent(
            payload.text,
            include_ledger=(profile.kind == "business"),
        )
        extracted_tasks, extracted_ledger, fallback_used = await app_pipeline.extract_capture(
            payload.text,
            include_ledger=(profile.kind == "business"),
            vocabulary=profile.vocabulary,
            intent_hint=decision.intent if decision else None,
        )
        saved_tasks = (
            await asyncio.to_thread(
                db.insert_tasks, app_settings.db_path, extracted_tasks, profile.id
            )
            if extracted_tasks
            else []
        )
        saved_ledger = (
            await asyncio.to_thread(
                db.insert_ledger_entries, app_settings.db_path, extracted_ledger, profile.id
            )
            if extracted_ledger
            else []
        )

        confirmation_text = build_confirmation_text(
            extracted_tasks,
            payload.text,
            profile.tts_language_code,
            language_mix=profile.language_mix,
            script=profile.script,
            ledger_entries=extracted_ledger,
        )

        audio_b64: str | None = None
        tts_warning: str | None = None
        try:
            audio_b64 = await app_pipeline.synthesize_speech_with_fallback(
                confirmation_text,
                language_code=profile.tts_language_code,
                speaker_override=profile.tts_speaker,
            )
        except (SarvamUpstreamError, SarvamConfigError):
            logger.warning(
                "confirmation_tts_skipped tts_model: %s language_code=%s",
                app_settings.tts_model_kind,
                profile.tts_language_code,
            )
            tts_warning = "Saved, but spoken confirmation is temporarily unavailable."

        return VoiceTasksResponse(
            transcript=payload.text,
            language_code=None,
            tasks=saved_tasks,
            ledger_entries=saved_ledger,
            confirmation_text=confirmation_text,
            confirmation_audio_base64=audio_b64,
            audio_mime_type="audio/wav",
            fallback_used=fallback_used,
            tts_warning=tts_warning,
            detected_intent=decision.intent if decision else None,
            intent_label=decision.label if decision else None,
            intent_probability=decision.probability if decision else None,
        )

    # ---- Mayura / Sarvam Translate (Display-First Language Bridge) ----

    @application.post("/api/translate", response_model=TranslateResponse)
    @limiter.limit(app_settings.rate_limit)
    async def translate_text_route(
        request: Request,
        payload: TranslateRequest,
    ) -> TranslateResponse:
        del request  # required by slowapi decorator
        profile = await _require_profile(payload.profile_id)
        return await app_pipeline.translate_text(
            text=payload.text,
            profile=profile,
            db_path=app_settings.db_path,
            source_language_code=payload.source_language_code,
        )

    # ---- Document AI / Sarvam Extract (Paper Bill/Notice Proposal & Confirm) ----

    @application.post("/api/document-extract", response_model=DocumentProposalResponse)
    @limiter.limit(app_settings.rate_limit)
    async def document_extract_propose(
        request: Request,
        file: UploadFile = File(...),
        profile_id: str = Form(...),
    ) -> DocumentProposalResponse:
        del request  # required by slowapi decorator
        profile = await _require_profile(profile_id.strip())
        if profile.kind not in ("business", "family"):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Bill and notice scanning is available in Business and Family spaces.",
            )

        file_bytes, safe_filename, base_mime = await _read_validated_document(
            file, app_settings.max_document_upload_bytes
        )
        try:
            return await extract_document_proposal(
                file_bytes=file_bytes,
                safe_filename=safe_filename,
                mime_type=base_mime,
                profile=profile,
                pipeline=app_pipeline,
                store=doc_proposal_store,
                poll_interval_seconds=doc_poll_interval_seconds,
            )
        except DocumentFeatureDisabledError as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=(
                    "Bill and notice scanning is currently disabled. "
                    "You can still speak or type it into Rambl."
                ),
            ) from exc
        except SarvamConfigError as exc:
            logger.error("doc_ai_config_missing")
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=(
                    "Document scanning is not configured on the server. "
                    "You can still speak or type it into Rambl."
                ),
            ) from exc
        except SarvamUpstreamError as exc:
            logger.warning("doc_ai_upstream_failure http_status=%s", exc.status_code)
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=(
                    "Could not read that bill or notice right now. "
                    "You can still speak or type it into Rambl."
                ),
            ) from exc

    @application.post("/api/document-extract/confirm", response_model=DocumentConfirmResponse)
    @limiter.limit(app_settings.rate_limit)
    async def document_extract_confirm(
        request: Request,
        payload: DocumentConfirmRequest,
    ) -> DocumentConfirmResponse:
        del request  # required by slowapi decorator
        stored = doc_proposal_store.pop(payload.proposal_id)
        if stored is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Document proposal expired or was already saved. Please upload again.",
            )

        profile = await _require_profile(stored.profile_id)
        if profile.kind not in ("business", "family"):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Target space does not support bill or notice capture.",
            )

        saved_ledger: list[LedgerEntryOut] = []
        if (
            payload.save_ledger
            and profile.kind == "business"
            and not stored.unclear_amount
            and stored.proposed_ledger is not None
            and stored.proposed_ledger.amount_inr is not None
            and 0 < stored.proposed_ledger.amount_inr <= MAX_LEDGER_AMOUNT_INR
        ):
            ledger_entry = stored.proposed_ledger
            if payload.ledger_kind is not None:
                ledger_entry = ledger_entry.model_copy(update={"kind": payload.ledger_kind})
            saved_ledger = await asyncio.to_thread(
                db.insert_ledger_entries,
                app_settings.db_path,
                [ledger_entry],
                profile.id,
            )

        saved_tasks: list[TaskOut] = []
        if payload.save_tasks and stored.proposed_tasks:
            saved_tasks = await asyncio.to_thread(
                db.insert_tasks,
                app_settings.db_path,
                stored.proposed_tasks,
                profile.id,
            )

        return DocumentConfirmResponse(
            profile_id=profile.id,
            tasks=saved_tasks,
            ledger_entries=saved_ledger,
        )

    # ---- Khata Ledger API ----

    @application.get("/api/ledger", response_model=LedgerListResponse)
    async def get_ledger(profile_id: str = Query(...)) -> LedgerListResponse:
        profile = await _require_profile(profile_id)
        entries = await asyncio.to_thread(db.list_ledger_entries, app_settings.db_path, profile.id)
        summary = db.compute_ledger_summary(entries)
        return LedgerListResponse(profile_id=profile.id, entries=entries, summary=summary)

    @application.post(
        "/api/ledger",
        response_model=LedgerEntryOut,
        status_code=status.HTTP_201_CREATED,
    )
    @limiter.limit(app_settings.rate_limit)
    async def create_ledger_entry(
        request: Request,
        payload: LedgerCreateRequest,
    ) -> LedgerEntryOut:
        del request
        profile = await _require_profile(payload.profile_id)
        created = await asyncio.to_thread(
            db.insert_ledger_entries,
            app_settings.db_path,
            [
                ExtractedLedgerEntry(
                    kind=payload.kind,
                    amount_inr=payload.amount_inr,
                    party_name=payload.party_name,
                    note=payload.note,
                )
            ],
            profile.id,
        )
        return created[0]

    @application.delete("/api/ledger/{entry_id}", response_model=DeleteResponse)
    async def remove_ledger_entry(entry_id: int) -> DeleteResponse:
        deleted = await asyncio.to_thread(db.delete_ledger_entry, app_settings.db_path, entry_id)
        if not deleted:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Khata entry not found.",
            )
        return DeleteResponse(deleted=True, id=entry_id)

    @application.post("/api/ledger/reminder-draft", response_model=DuesReminderDraftResponse)
    @limiter.limit(app_settings.rate_limit)
    async def draft_dues_reminder(
        request: Request,
        payload: DuesReminderDraftRequest,
    ) -> DuesReminderDraftResponse:
        del request
        profile = await _require_profile(payload.profile_id)
        entries = await asyncio.to_thread(db.list_ledger_entries, app_settings.db_path, profile.id)
        summary = db.compute_ledger_summary(entries)
        target_key = payload.party_name.strip().lower()
        match = next(
            (p for p in summary.udhaar_by_party if p.party_name.strip().lower() == target_key),
            None,
        )
        if match is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="No outstanding udhaar balance found for this party.",
            )
        draft = build_dues_reminder_draft(
            party_name=match.party_name,
            outstanding_inr=match.outstanding_inr,
            profile=profile,
        )
        return DuesReminderDraftResponse(
            party_name=match.party_name,
            outstanding_inr=match.outstanding_inr,
            draft_text=draft,
        )

    # ---- Digest & Morning Briefing ----

    @application.post("/api/digest", response_model=DigestResponse)
    @limiter.limit(app_settings.rate_limit)
    async def speak_digest(
        request: Request,
        payload: DigestRequest | None = Body(default=None),
    ) -> DigestResponse:
        del request  # required by slowapi decorator
        req_profile_id = payload.profile_id if payload is not None else DEFAULT_PROFILE_ID
        profile = await _require_profile(req_profile_id)
        tasks = await asyncio.to_thread(db.list_tasks, app_settings.db_path, profile.id)
        digest_text, audio_b64, cached = await app_pipeline.generate_digest(
            tasks,
            language_code=profile.tts_language_code,
            language_mix=profile.language_mix,
            script=profile.script,
            speaker_override=profile.tts_speaker,
        )
        return DigestResponse(
            digest_text=digest_text,
            audio_base64=audio_b64,
            audio_mime_type="audio/wav",
            cached=cached,
            profile_id=profile.id,
        )

    @application.post("/api/briefing", response_model=BriefingResponse)
    @limiter.limit(app_settings.rate_limit)
    async def morning_briefing(
        request: Request,
        payload: BriefingRequest,
    ) -> BriefingResponse:
        del request  # required by slowapi decorator
        profile = await _require_profile(payload.profile_id)
        tasks = await asyncio.to_thread(db.list_tasks, app_settings.db_path, profile.id)
        (
            cards,
            spoken_text,
            audio_segments,
            cached,
            voice_unavailable,
            tts_warning,
        ) = await generate_morning_briefing(
            db_path=app_settings.db_path,
            profile=profile,
            tasks=tasks,
            fetcher=app_fetcher,
            pipeline=app_pipeline,
        )
        return BriefingResponse(
            profile_id=profile.id,
            cards=cards,
            spoken_text=spoken_text,
            audio_base64=audio_segments[0] if audio_segments else None,
            audio_segments=audio_segments,
            audio_mime_type="audio/wav",
            cached=cached,
            voice_unavailable=voice_unavailable,
            tts_warning=tts_warning,
        )

    return application


app = create_app()
