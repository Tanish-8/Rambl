"""FastAPI application for Rambl — Just rambl. We'll sort it."""

from __future__ import annotations

import asyncio
import json
import logging
import time
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import Body, FastAPI, File, Form, HTTPException, Query, Request, UploadFile, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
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
from backend.family_service import FamilyCaptureProposalStore, StoredFamilyCaptureProposal
from backend.khata_service import KhataCaptureProposalStore, StoredKhataCaptureProposal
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
    DemoResetResponse,
    DigestRequest,
    DigestResponse,
    DocumentConfirmRequest,
    DocumentConfirmResponse,
    DocumentProposalResponse,
    DuesReminderDraftRequest,
    DuesReminderDraftResponse,
    ExtractedGoal,
    ExtractedGroceryItem,
    ExtractedLedgerEntry,
    FamilyCaptureCancelRequest,
    FamilyCaptureConfirmRequest,
    FamilyCaptureProposalOut,
    FamilyInviteCreateRequest,
    FamilyInviteCreateResponse,
    FamilyInviteJoinRequest,
    FamilyInviteJoinResponse,
    FamilyInviteLookupResponse,
    FamilyInviteRevokeResponse,
    FamilyInviteStatusResponse,
    FamilyMemberCreateRequest,
    FamilyMemberListResponse,
    FamilyMemberOut,
    FamilyMemberUpdateRequest,
    FamilyProposedTask,
    GoalCreateRequest,
    GoalListResponse,
    GoalOut,
    GoalPatchRequest,
    GroceryClearResponse,
    GroceryCreateRequest,
    GroceryItemOut,
    GroceryListResponse,
    GroceryPatchRequest,
    HealthResponse,
    KhataCaptureCancelRequest,
    KhataCaptureConfirmRequest,
    KhataCaptureProposalOut,
    KhataProposedEntry,
    KhataUndoRequest,
    KhataUndoResponse,
    LedgerCreateRequest,
    LedgerEntryOut,
    LedgerListResponse,
    MemberNotificationListResponse,
    NotificationReadRequest,
    ProfileCreateRequest,
    ProfileDeleteResponse,
    ProfileListResponse,
    ProfileOut,
    ProfileSetupConfirmRequest,
    ProfileSetupConfirmResponse,
    ProfileSetupProposalResponse,
    ProfileUpdateRequest,
    TaskListResponse,
    TaskMemberActionRequest,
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


API_CONTENT_SECURITY_POLICY = "default-src 'none'; frame-ancestors 'none'; base-uri 'none'"
SPA_CONTENT_SECURITY_POLICY = (
    "default-src 'self'; "
    "script-src 'self'; "
    "style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data: blob:; "
    "media-src 'self' blob:; "
    "connect-src 'self'; "
    "font-src 'self' data:; "
    "object-src 'none'; "
    "frame-ancestors 'none'; "
    "base-uri 'self'; "
    "form-action 'self'"
)


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """Attach baseline security headers to API and single-origin SPA responses."""

    async def dispatch(self, request: Request, call_next) -> Response:  # type: ignore[override]
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        path = request.url.path
        if path == "/api" or path.startswith("/api/"):
            response.headers["Content-Security-Policy"] = API_CONTENT_SECURITY_POLICY
        else:
            response.headers["Content-Security-Policy"] = SPA_CONTENT_SECURITY_POLICY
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
    family_capture_store = FamilyCaptureProposalStore()
    khata_capture_store = KhataCaptureProposalStore()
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
    application.state.family_capture_store = family_capture_store
    application.state.khata_capture_store = khata_capture_store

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

    def _require_family_enabled() -> None:
        if not app_settings.enable_family:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Family features are currently disabled on the server.",
            )

    async def _require_family_profile(profile_id: str) -> ProfileOut:
        _require_family_enabled()
        profile = await _require_profile(profile_id)
        if profile.kind != "family":
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="This action is available only in Family spaces.",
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
        return HealthResponse(
            status="ok",
            tts_model_kind=app_settings.tts_model_kind,
            demo_mode=app_settings.demo_mode,
        )

    @application.post("/api/admin/demo-reset", response_model=DemoResetResponse)
    @limiter.limit(app_settings.rate_limit)
    async def admin_demo_reset(request: Request) -> DemoResetResponse:
        del request
        if not app_settings.demo_mode:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Not found.",
            )
        seeded_profiles = await asyncio.to_thread(db.reset_and_seed_demo_data, app_settings.db_path)
        proposal_store.clear()
        doc_proposal_store.clear()
        family_capture_store.clear()
        khata_capture_store.clear()
        logger.info("demo_data_reset profiles=%d", len(seeded_profiles))
        return DemoResetResponse(
            reset=True,
            profiles=seeded_profiles,
            summary=(
                "Demo data reset: seeded Student, Jewellery Business, "
                "Sri Sai Kirana, and Home Family."
            ),
        )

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

        # Persist voice-extracted proposed family members ONLY after explicit confirmation
        if (
            created.kind == "family"
            and app_settings.enable_family
            and stored.proposed.proposed_members
        ):
            for member_draft in stored.proposed.proposed_members:
                try:
                    await asyncio.to_thread(
                        db.create_family_member,
                        app_settings.db_path,
                        FamilyMemberCreateRequest(
                            profile_id=created.id,
                            name=member_draft.name,
                            role=member_draft.role,
                            language_mix=member_draft.language_mix,
                        ),
                    )
                except ValueError:
                    break

        return ProfileSetupConfirmResponse(mode="create", profile=created)

    # ---- Tasks CRUD ----

    @application.get("/api/tasks", response_model=TaskListResponse)
    async def get_tasks(
        profile_id: str | None = Query(default=None),
        assignee_member_id: int | None = Query(default=None),
    ) -> TaskListResponse:
        if profile_id is not None:
            await _require_profile(profile_id)
        tasks = await asyncio.to_thread(
            db.list_tasks,
            app_settings.db_path,
            profile_id,
            None,
            assignee_member_id,
        )
        return TaskListResponse(tasks=tasks)

    @application.patch("/api/tasks/{task_id}", response_model=TaskOut)
    async def patch_task(task_id: int, payload: TaskPatchRequest) -> TaskOut:
        update_done = "done" in payload.model_fields_set and payload.done is not None
        update_reminder = "reminder_at" in payload.model_fields_set
        update_assignee = "assignee_member_id" in payload.model_fields_set
        update_recurrence = (
            "recurrence" in payload.model_fields_set and payload.recurrence is not None
        )
        try:
            updated = await asyncio.to_thread(
                db.update_task,
                app_settings.db_path,
                task_id,
                update_done=update_done,
                done=bool(payload.done) if update_done else False,
                update_reminder=update_reminder,
                reminder_at=payload.reminder_at,
                update_assignee=update_assignee,
                assignee_member_id=payload.assignee_member_id,
                completed_by_member_id=payload.completed_by_member_id,
                update_recurrence=update_recurrence,
                recurrence=payload.recurrence or "none",
            )
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=str(exc),
            ) from exc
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

    @application.post("/api/tasks/{task_id}/cant-do", response_model=TaskOut)
    @limiter.limit(app_settings.rate_limit)
    async def task_cant_do_route(
        request: Request,
        task_id: int,
        payload: TaskMemberActionRequest,
    ) -> TaskOut:
        del request
        profile = await _require_family_profile(payload.profile_id)
        try:
            updated = await asyncio.to_thread(
                db.mark_task_cant_do,
                app_settings.db_path,
                profile_id=profile.id,
                task_id=task_id,
                actor_member_id=payload.actor_member_id,
            )
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=str(exc),
            ) from exc
        if updated is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Task not found.",
            )
        return updated

    @application.post("/api/tasks/{task_id}/claim", response_model=TaskOut)
    @limiter.limit(app_settings.rate_limit)
    async def task_claim_route(
        request: Request,
        task_id: int,
        payload: TaskMemberActionRequest,
    ) -> TaskOut:
        del request
        profile = await _require_family_profile(payload.profile_id)
        try:
            updated = await asyncio.to_thread(
                db.claim_unassigned_task,
                app_settings.db_path,
                profile_id=profile.id,
                task_id=task_id,
                actor_member_id=payload.actor_member_id,
            )
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=str(exc),
            ) from exc
        if updated is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Task not found.",
            )
        return updated

    # ---- Voice & Text Capture (Tasks + Business Khata + Family Shared Capture) ----

    async def _run_capture_for_profile(
        *,
        profile: ProfileOut,
        transcript: str,
        language_code: str | None,
        actor_member_id: int | None,
        confirm_assignments: bool = False,
        confirm_khata: bool = False,
    ) -> VoiceTasksResponse:
        is_family = profile.kind == "family" and app_settings.enable_family
        is_business = profile.kind == "business"

        valid_actor_id: int | None = None
        family_members: list[FamilyMemberOut] = []
        if is_family:
            family_members = await asyncio.to_thread(
                db.list_family_members, app_settings.db_path, profile.id
            )
            if actor_member_id is not None and any(m.id == actor_member_id for m in family_members):
                valid_actor_id = actor_member_id

        decision = await app_pipeline.classify_intent(
            transcript,
            include_ledger=is_business,
            include_family=is_family,
        )

        extracted_ledger: list[ExtractedLedgerEntry] = []
        extracted_groceries: list[ExtractedGroceryItem] = []
        extracted_goals: list[ExtractedGoal] = []
        unmatched_assignees: list[str] = []

        if is_family:
            (
                extracted_tasks,
                extracted_groceries,
                extracted_goals,
                unmatched_assignees,
                fallback_used,
            ) = await app_pipeline.extract_family_capture(
                transcript,
                family_members=family_members,
                actor_member_id=valid_actor_id,
                vocabulary=profile.vocabulary,
                intent_hint=decision.intent if decision else None,
            )
        else:
            (
                extracted_tasks,
                extracted_ledger,
                extracted_goals,
                fallback_used,
            ) = await app_pipeline.extract_capture(
                transcript,
                include_ledger=is_business,
                vocabulary=profile.vocabulary,
                intent_hint=decision.intent if decision else None,
            )

        # Family confirm-before-save: when an assignee name (known or unknown) was detected and
        # confirm_assignments=True, hold the proposal in memory until user confirms or edits.
        needs_confirm = (
            is_family
            and confirm_assignments
            and any(
                (t.assignee_member_id is not None or bool(t.assignee_name)) for t in extracted_tasks
            )
        )
        if needs_confirm:
            proposal_id = uuid.uuid4().hex
            member_names = {m.id: m.name for m in family_members}
            proposed_tasks = [
                FamilyProposedTask(
                    title=t.title,
                    when=t.when,
                    due_hint=t.due_hint,
                    priority=t.priority,
                    reminder_at=t.reminder_at,
                    recurrence=t.recurrence,
                    assignee_member_id=t.assignee_member_id,
                    assignee_name=(
                        member_names.get(t.assignee_member_id, t.assignee_name)
                        if t.assignee_member_id is not None
                        else t.assignee_name
                    ),
                    needs_assignee_choice=(t.assignee_member_id is None and bool(t.assignee_name)),
                )
                for t in extracted_tasks
            ]
            family_capture_store.put(
                StoredFamilyCaptureProposal(
                    proposal_id=proposal_id,
                    profile_id=profile.id,
                    actor_member_id=valid_actor_id,
                    transcript=transcript,
                    language_code=language_code,
                    tasks=extracted_tasks,
                    grocery_items=extracted_groceries,
                    unmatched_assignees=unmatched_assignees,
                    detected_intent=decision.intent if decision else None,
                    intent_label=decision.label if decision else None,
                    intent_probability=decision.probability if decision else None,
                    fallback_used=fallback_used,
                    created_at_mono=time.monotonic(),
                )
            )
            prompt_msg = (
                "Pick who should take this task, then confirm."
                if unmatched_assignees
                else "Review and confirm before saving."
            )
            return VoiceTasksResponse(
                transcript=transcript,
                language_code=language_code,
                tasks=[],
                ledger_entries=[],
                grocery_items=[],
                unmatched_assignees=unmatched_assignees,
                pending_proposal=FamilyCaptureProposalOut(
                    proposal_id=proposal_id,
                    profile_id=profile.id,
                    transcript=transcript,
                    tasks=proposed_tasks,
                    grocery_items=extracted_groceries,
                    unmatched_assignees=unmatched_assignees,
                ),
                confirmation_text=prompt_msg,
                confirmation_audio_base64=None,
                audio_mime_type="audio/wav",
                fallback_used=fallback_used,
                tts_warning=None,
                detected_intent=decision.intent if decision else None,
                intent_label=decision.label if decision else None,
                intent_probability=decision.probability if decision else None,
            )

        saved_tasks = (
            await asyncio.to_thread(
                db.insert_tasks, app_settings.db_path, extracted_tasks, profile.id
            )
            if extracted_tasks
            else []
        )
        saved_goals: list[GoalOut] = (
            await asyncio.to_thread(
                db.insert_goals, app_settings.db_path, extracted_goals, profile.id
            )
            if extracted_goals
            else []
        )
        if is_family and saved_tasks:
            await asyncio.to_thread(
                db.create_assigned_notifications,
                app_settings.db_path,
                profile.id,
                saved_tasks,
                actor_member_id=valid_actor_id,
            )

        # Business khata confirm-before-save: tasks & goals save immediately, ledger waits.
        valid_proposed_ledger = [
            entry
            for entry in extracted_ledger
            if entry.amount_inr is not None and entry.amount_inr > 0
        ]
        if is_business and confirm_khata and valid_proposed_ledger:
            proposal_id = uuid.uuid4().hex
            proposed_entries = [
                KhataProposedEntry(
                    kind=entry.kind,
                    amount_inr=int(entry.amount_inr or 0),
                    party_name=entry.party_name,
                    note=entry.note,
                )
                for entry in valid_proposed_ledger
            ]
            khata_capture_store.put(
                StoredKhataCaptureProposal(
                    proposal_id=proposal_id,
                    profile_id=profile.id,
                    transcript=transcript,
                    language_code=language_code,
                    entries=valid_proposed_ledger,
                    saved_tasks_count=len(saved_tasks),
                    detected_intent=decision.intent if decision else None,
                    intent_label=decision.label if decision else None,
                    intent_probability=decision.probability if decision else None,
                    fallback_used=fallback_used,
                    created_at_mono=time.monotonic(),
                )
            )
            if saved_tasks:
                t_noun = "task" if len(saved_tasks) == 1 else "tasks"
                prompt_msg = (
                    f"{len(saved_tasks)} {t_noun} saved to your board. "
                    "Review khata entries before saving."
                )
            else:
                prompt_msg = "Review khata amounts and confirm before saving."
            return VoiceTasksResponse(
                transcript=transcript,
                language_code=language_code,
                tasks=saved_tasks,
                goals=saved_goals,
                ledger_entries=[],
                grocery_items=[],
                unmatched_assignees=[],
                pending_proposal=None,
                pending_khata_proposal=KhataCaptureProposalOut(
                    proposal_id=proposal_id,
                    profile_id=profile.id,
                    transcript=transcript,
                    entries=proposed_entries,
                    saved_tasks_count=len(saved_tasks),
                ),
                confirmation_text=prompt_msg,
                confirmation_audio_base64=None,
                audio_mime_type="audio/wav",
                fallback_used=fallback_used,
                tts_warning=None,
                detected_intent=decision.intent if decision else None,
                intent_label=decision.label if decision else None,
                intent_probability=decision.probability if decision else None,
            )

        saved_ledger = (
            await asyncio.to_thread(
                db.insert_ledger_entries, app_settings.db_path, extracted_ledger, profile.id
            )
            if extracted_ledger
            else []
        )
        saved_groceries: list[GroceryItemOut] = (
            await asyncio.to_thread(
                db.add_or_merge_grocery_items,
                app_settings.db_path,
                profile.id,
                extracted_groceries,
                added_by_member_id=valid_actor_id,
            )
            if (is_family and extracted_groceries)
            else []
        )

        confirmation_text = build_confirmation_text(
            extracted_tasks,
            transcript,
            language_code or profile.tts_language_code,
            language_mix=profile.language_mix,
            script=profile.script,
            ledger_entries=extracted_ledger,
            grocery_items=extracted_groceries,
            goals=extracted_goals,
            unmatched_assignees=unmatched_assignees,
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
            goals=saved_goals,
            ledger_entries=saved_ledger,
            grocery_items=saved_groceries,
            unmatched_assignees=unmatched_assignees,
            confirmation_text=confirmation_text,
            confirmation_audio_base64=audio_b64,
            audio_mime_type="audio/wav",
            fallback_used=fallback_used,
            tts_warning=tts_warning,
            detected_intent=decision.intent if decision else None,
            intent_label=decision.label if decision else None,
            intent_probability=decision.probability if decision else None,
        )

    @application.post("/api/voice-tasks", response_model=VoiceTasksResponse)
    @limiter.limit(app_settings.rate_limit)
    async def create_voice_tasks(
        request: Request,
        file: UploadFile = File(...),
        profile_id: str = Form(default=DEFAULT_PROFILE_ID),
        actor_member_id: int | None = Form(default=None),
        confirm_assignments: bool = Form(default=False),
        confirm_khata: bool = Form(default=False),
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

        return await _run_capture_for_profile(
            profile=profile,
            transcript=transcript,
            language_code=language_code,
            actor_member_id=actor_member_id,
            confirm_assignments=confirm_assignments,
            confirm_khata=confirm_khata,
        )

    @application.post("/api/text-tasks", response_model=VoiceTasksResponse)
    @limiter.limit(app_settings.rate_limit)
    async def create_text_tasks(
        request: Request,
        payload: TextTasksRequest,
    ) -> VoiceTasksResponse:
        del request  # required by slowapi decorator
        profile = await _require_profile(payload.profile_id)
        return await _run_capture_for_profile(
            profile=profile,
            transcript=payload.text,
            language_code=None,
            actor_member_id=payload.actor_member_id,
            confirm_assignments=payload.confirm_assignments,
            confirm_khata=payload.confirm_khata,
        )

    @application.post("/api/family/capture/confirm", response_model=VoiceTasksResponse)
    @limiter.limit(app_settings.rate_limit)
    async def confirm_family_capture_route(
        request: Request,
        payload: FamilyCaptureConfirmRequest,
    ) -> VoiceTasksResponse:
        del request
        _require_family_enabled()
        stored = family_capture_store.pop(payload.proposal_id)
        if stored is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="This family task confirmation expired or was already saved.",
            )

        profile = await _require_family_profile(stored.profile_id)
        members = await asyncio.to_thread(db.list_family_members, app_settings.db_path, profile.id)
        valid_member_ids = {m.id for m in members}

        override_map = {ov.index: ov.assignee_member_id for ov in payload.overrides}
        final_tasks = []
        for idx, task in enumerate(stored.tasks):
            chosen_id = override_map[idx] if idx in override_map else task.assignee_member_id
            if chosen_id is not None and chosen_id not in valid_member_ids:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail="Selected family member does not exist in this space.",
                )
            final_tasks.append(
                task.model_copy(
                    update={
                        "assignee_member_id": chosen_id,
                        "assigned_by_member_id": (
                            stored.actor_member_id if chosen_id is not None else None
                        ),
                    }
                )
            )

        saved_tasks = (
            await asyncio.to_thread(db.insert_tasks, app_settings.db_path, final_tasks, profile.id)
            if final_tasks
            else []
        )
        if saved_tasks:
            await asyncio.to_thread(
                db.create_assigned_notifications,
                app_settings.db_path,
                profile.id,
                saved_tasks,
                actor_member_id=stored.actor_member_id,
            )

        saved_groceries: list[GroceryItemOut] = (
            await asyncio.to_thread(
                db.add_or_merge_grocery_items,
                app_settings.db_path,
                profile.id,
                stored.grocery_items,
                added_by_member_id=stored.actor_member_id,
            )
            if stored.grocery_items
            else []
        )

        confirmation_text = build_confirmation_text(
            final_tasks,
            stored.transcript,
            stored.language_code or profile.tts_language_code,
            language_mix=profile.language_mix,
            script=profile.script,
            grocery_items=stored.grocery_items,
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
            transcript=stored.transcript,
            language_code=stored.language_code,
            tasks=saved_tasks,
            ledger_entries=[],
            grocery_items=saved_groceries,
            unmatched_assignees=[],
            pending_proposal=None,
            confirmation_text=confirmation_text,
            confirmation_audio_base64=audio_b64,
            audio_mime_type="audio/wav",
            fallback_used=stored.fallback_used,
            tts_warning=tts_warning,
            detected_intent=stored.detected_intent,
            intent_label=stored.intent_label,
            intent_probability=stored.intent_probability,
        )

    @application.post("/api/family/capture/cancel", response_model=DeleteResponse)
    @limiter.limit(app_settings.rate_limit)
    async def cancel_family_capture_route(
        request: Request,
        payload: FamilyCaptureCancelRequest,
    ) -> DeleteResponse:
        del request
        _require_family_enabled()
        removed = family_capture_store.pop(payload.proposal_id) is not None
        return DeleteResponse(deleted=removed, id=0)

    @application.post("/api/khata/capture/confirm", response_model=VoiceTasksResponse)
    @limiter.limit(app_settings.rate_limit)
    async def confirm_khata_capture_route(
        request: Request,
        payload: KhataCaptureConfirmRequest,
    ) -> VoiceTasksResponse:
        del request
        stored = khata_capture_store.pop(payload.proposal_id)
        if stored is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="This khata confirmation expired or was already saved.",
            )

        profile = await _require_profile(stored.profile_id)
        if profile.kind != "business":
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Khata confirmation is available only in Business spaces.",
            )

        override_map: dict[int, int] = {}
        for ov in payload.overrides:
            if ov.index >= len(stored.entries):
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail="Invalid khata entry index in amount override.",
                )
            override_map[ov.index] = ov.amount_inr

        final_entries = [
            entry.model_copy(
                update={
                    "amount_inr": override_map[idx] if idx in override_map else entry.amount_inr
                }
            )
            for idx, entry in enumerate(stored.entries)
        ]

        saved_ledger = await asyncio.to_thread(
            db.insert_ledger_entries,
            app_settings.db_path,
            final_entries,
            profile.id,
        )

        confirmation_text = build_confirmation_text(
            [],
            stored.transcript,
            stored.language_code or profile.tts_language_code,
            language_mix=profile.language_mix,
            script=profile.script,
            ledger_entries=final_entries,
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
            transcript=stored.transcript,
            language_code=stored.language_code,
            tasks=[],
            ledger_entries=saved_ledger,
            grocery_items=[],
            unmatched_assignees=[],
            pending_proposal=None,
            pending_khata_proposal=None,
            confirmation_text=confirmation_text,
            confirmation_audio_base64=audio_b64,
            audio_mime_type="audio/wav",
            fallback_used=stored.fallback_used,
            tts_warning=tts_warning,
            detected_intent=stored.detected_intent,
            intent_label=stored.intent_label,
            intent_probability=stored.intent_probability,
        )

    @application.post("/api/khata/capture/cancel", response_model=DeleteResponse)
    @limiter.limit(app_settings.rate_limit)
    async def cancel_khata_capture_route(
        request: Request,
        payload: KhataCaptureCancelRequest,
    ) -> DeleteResponse:
        del request
        removed = khata_capture_store.pop(payload.proposal_id) is not None
        return DeleteResponse(deleted=removed, id=0)

    @application.post("/api/khata/undo", response_model=KhataUndoResponse)
    @limiter.limit(app_settings.rate_limit)
    async def undo_khata_entries_route(
        request: Request,
        payload: KhataUndoRequest,
    ) -> KhataUndoResponse:
        del request
        profile = await _require_profile(payload.profile_id)
        if profile.kind != "business":
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Khata undo is available only in Business spaces.",
            )
        deleted_ids = await asyncio.to_thread(
            db.delete_ledger_entries_for_profile,
            app_settings.db_path,
            profile.id,
            payload.entry_ids,
        )
        return KhataUndoResponse(
            profile_id=profile.id,
            deleted_ids=deleted_ids,
            deleted_count=len(deleted_ids),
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

    # ---- Family Members, Grocery, Invites, & Targeted Notifications ----

    @application.get("/api/family/members", response_model=FamilyMemberListResponse)
    async def get_family_members(profile_id: str = Query(...)) -> FamilyMemberListResponse:
        profile = await _require_family_profile(profile_id)
        members = await asyncio.to_thread(db.list_family_members, app_settings.db_path, profile.id)
        return FamilyMemberListResponse(profile_id=profile.id, members=members)

    @application.post(
        "/api/family/members",
        response_model=FamilyMemberOut,
        status_code=status.HTTP_201_CREATED,
    )
    @limiter.limit(app_settings.rate_limit)
    async def create_family_member_route(
        request: Request,
        payload: FamilyMemberCreateRequest,
    ) -> FamilyMemberOut:
        del request
        await _require_family_profile(payload.profile_id)
        try:
            return await asyncio.to_thread(db.create_family_member, app_settings.db_path, payload)
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=str(exc),
            ) from exc

    @application.patch("/api/family/members/{member_id}", response_model=FamilyMemberOut)
    @limiter.limit(app_settings.rate_limit)
    async def update_family_member_route(
        request: Request,
        member_id: int,
        payload: FamilyMemberUpdateRequest,
        profile_id: str = Query(...),
    ) -> FamilyMemberOut:
        del request
        profile = await _require_family_profile(profile_id)
        updated = await asyncio.to_thread(
            db.update_family_member,
            app_settings.db_path,
            profile.id,
            member_id,
            payload,
        )
        if updated is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Family member not found.",
            )
        return updated

    @application.delete("/api/family/members/{member_id}", response_model=DeleteResponse)
    @limiter.limit(app_settings.rate_limit)
    async def delete_family_member_route(
        request: Request,
        member_id: int,
        profile_id: str = Query(...),
    ) -> DeleteResponse:
        del request
        profile = await _require_family_profile(profile_id)
        deleted = await asyncio.to_thread(
            db.delete_family_member, app_settings.db_path, profile.id, member_id
        )
        if not deleted:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Family member not found.",
            )
        return DeleteResponse(deleted=True, id=member_id)

    @application.post(
        "/api/family/members/{member_id}/reset-claim",
        response_model=FamilyMemberOut,
    )
    @limiter.limit(app_settings.rate_limit)
    async def reset_family_member_claim_route(
        request: Request,
        member_id: int,
        profile_id: str = Query(...),
    ) -> FamilyMemberOut:
        del request
        profile = await _require_family_profile(profile_id)
        reset_member = await asyncio.to_thread(
            db.reset_family_member_claim, app_settings.db_path, profile.id, member_id
        )
        if reset_member is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Family member not found.",
            )
        return reset_member

    @application.get("/api/family/grocery", response_model=GroceryListResponse)
    async def get_grocery_list(profile_id: str = Query(...)) -> GroceryListResponse:
        profile = await _require_family_profile(profile_id)
        items = await asyncio.to_thread(db.list_grocery_items, app_settings.db_path, profile.id)
        return GroceryListResponse(profile_id=profile.id, items=items)

    @application.post(
        "/api/family/grocery",
        response_model=GroceryItemOut,
        status_code=status.HTTP_201_CREATED,
    )
    @limiter.limit(app_settings.rate_limit)
    async def create_grocery_item_route(
        request: Request,
        payload: GroceryCreateRequest,
    ) -> GroceryItemOut:
        del request
        profile = await _require_family_profile(payload.profile_id)
        saved = await asyncio.to_thread(
            db.add_or_merge_grocery_items,
            app_settings.db_path,
            profile.id,
            [ExtractedGroceryItem(name=payload.name, quantity_text=payload.quantity_text)],
            added_by_member_id=payload.added_by_member_id,
        )
        return saved[0]

    @application.delete("/api/family/grocery/done", response_model=GroceryClearResponse)
    @limiter.limit(app_settings.rate_limit)
    async def clear_done_groceries_route(
        request: Request,
        profile_id: str = Query(...),
    ) -> GroceryClearResponse:
        del request
        profile = await _require_family_profile(profile_id)
        cleared = await asyncio.to_thread(
            db.clear_done_grocery_items, app_settings.db_path, profile.id
        )
        return GroceryClearResponse(cleared=cleared)

    @application.patch("/api/family/grocery/{item_id}", response_model=GroceryItemOut)
    @limiter.limit(app_settings.rate_limit)
    async def patch_grocery_item_route(
        request: Request,
        item_id: int,
        payload: GroceryPatchRequest,
        profile_id: str = Query(...),
    ) -> GroceryItemOut:
        del request
        profile = await _require_family_profile(profile_id)
        update_done = "done" in payload.model_fields_set and payload.done is not None
        update_qty = "quantity_text" in payload.model_fields_set
        updated = await asyncio.to_thread(
            db.update_grocery_item,
            app_settings.db_path,
            profile.id,
            item_id,
            update_done=update_done,
            done=bool(payload.done) if update_done else False,
            update_qty=update_qty,
            quantity_text=payload.quantity_text,
        )
        if updated is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Grocery item not found.",
            )
        return updated

    @application.delete("/api/family/grocery/{item_id}", response_model=DeleteResponse)
    @limiter.limit(app_settings.rate_limit)
    async def delete_grocery_item_route(
        request: Request,
        item_id: int,
        profile_id: str = Query(...),
    ) -> DeleteResponse:
        del request
        profile = await _require_family_profile(profile_id)
        deleted = await asyncio.to_thread(
            db.delete_grocery_item, app_settings.db_path, profile.id, item_id
        )
        if not deleted:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Grocery item not found.",
            )
        return DeleteResponse(deleted=True, id=item_id)

    @application.get("/api/family/invites/status", response_model=FamilyInviteStatusResponse)
    async def get_invite_status_route(profile_id: str = Query(...)) -> FamilyInviteStatusResponse:
        profile = await _require_family_profile(profile_id)
        return await asyncio.to_thread(
            db.get_family_invite_status, app_settings.db_path, profile.id
        )

    @application.post(
        "/api/family/invites",
        response_model=FamilyInviteCreateResponse,
        status_code=status.HTTP_201_CREATED,
    )
    @limiter.limit(app_settings.rate_limit)
    async def create_family_invite_route(
        request: Request,
        payload: FamilyInviteCreateRequest,
    ) -> FamilyInviteCreateResponse:
        del request
        profile = await _require_family_profile(payload.profile_id)
        invite = await asyncio.to_thread(
            db.create_or_regenerate_family_invite, app_settings.db_path, profile.id
        )
        logger.info("family_invite_issued profile_id=%s", profile.id)
        return invite

    @application.post("/api/family/invites/revoke", response_model=FamilyInviteRevokeResponse)
    @limiter.limit(app_settings.rate_limit)
    async def revoke_family_invite_route(
        request: Request,
        payload: FamilyInviteCreateRequest,
    ) -> FamilyInviteRevokeResponse:
        del request
        profile = await _require_family_profile(payload.profile_id)
        revoked_count = await asyncio.to_thread(
            db.revoke_family_invites, app_settings.db_path, profile.id
        )
        return FamilyInviteRevokeResponse(profile_id=profile.id, revoked_count=revoked_count)

    @application.get("/api/family/invites/{token}", response_model=FamilyInviteLookupResponse)
    @limiter.limit(app_settings.rate_limit)
    async def lookup_family_invite_route(
        request: Request,
        token: str,
    ) -> FamilyInviteLookupResponse:
        del request
        _require_family_enabled()
        result = await asyncio.to_thread(db.lookup_valid_family_invite, app_settings.db_path, token)
        if result is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="This family invite link is invalid, expired, or has been revoked.",
            )
        profile, members = result
        return FamilyInviteLookupResponse(
            profile_id=profile.id,
            family_name=profile.name,
            members=members,
            can_add_member=len(members) < 12,
        )

    @application.post("/api/family/invites/{token}/join", response_model=FamilyInviteJoinResponse)
    @limiter.limit(app_settings.rate_limit)
    async def join_family_invite_route(
        request: Request,
        token: str,
        payload: FamilyInviteJoinRequest,
    ) -> FamilyInviteJoinResponse:
        del request
        _require_family_enabled()
        try:
            result = await asyncio.to_thread(
                db.consume_family_invite_and_join,
                app_settings.db_path,
                token,
                member_id=payload.member_id,
                name=payload.name,
                role=payload.role,
            )
        except db.MemberAlreadyClaimedError as exc:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=str(exc),
            ) from exc
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=str(exc),
            ) from exc
        if result is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="This family invite link is invalid, expired, or has been revoked.",
            )
        profile, joined_member, members = result
        return FamilyInviteJoinResponse(profile=profile, member=joined_member, members=members)

    @application.get("/api/family/notifications", response_model=MemberNotificationListResponse)
    @limiter.limit("30/minute")
    async def poll_family_notifications_route(
        request: Request,
        profile_id: str = Query(...),
        member_id: int = Query(...),
    ) -> MemberNotificationListResponse:
        del request
        profile = await _require_family_profile(profile_id)
        member = await asyncio.to_thread(
            db.get_family_member, app_settings.db_path, profile.id, member_id
        )
        if member is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Family member not found in this space.",
            )
        notifications = await asyncio.to_thread(
            db.poll_member_notifications,
            app_settings.db_path,
            profile.id,
            member.id,
        )
        return MemberNotificationListResponse(
            profile_id=profile.id,
            member_id=member.id,
            notifications=notifications,
        )

    @application.post(
        "/api/family/notifications/{notification_id}/read",
        response_model=DeleteResponse,
    )
    @limiter.limit(app_settings.rate_limit)
    async def read_family_notification_route(
        request: Request,
        notification_id: int,
        payload: NotificationReadRequest,
    ) -> DeleteResponse:
        del request
        profile = await _require_family_profile(payload.profile_id)
        updated = await asyncio.to_thread(
            db.mark_member_notification_read,
            app_settings.db_path,
            profile.id,
            payload.member_id,
            notification_id,
        )
        if not updated:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Notification not found.",
            )
        return DeleteResponse(deleted=True, id=notification_id)

    # ---- Long-Term Goals API ----

    @application.get("/api/goals", response_model=GoalListResponse)
    async def list_goals_route(profile_id: str = Query(...)) -> GoalListResponse:
        profile = await _require_profile(profile_id)
        goals = await asyncio.to_thread(db.list_goals, app_settings.db_path, profile.id)
        return GoalListResponse(profile_id=profile.id, goals=goals)

    @application.post(
        "/api/goals",
        response_model=GoalOut,
        status_code=status.HTTP_201_CREATED,
    )
    @limiter.limit(app_settings.rate_limit)
    async def create_goal_route(
        request: Request,
        payload: GoalCreateRequest,
    ) -> GoalOut:
        del request
        await _require_profile(payload.profile_id)
        return await asyncio.to_thread(db.create_goal, app_settings.db_path, payload)

    @application.patch("/api/goals/{goal_id}", response_model=GoalOut)
    @limiter.limit(app_settings.rate_limit)
    async def patch_goal_route(
        request: Request,
        goal_id: int,
        payload: GoalPatchRequest,
    ) -> GoalOut:
        del request
        updated = await asyncio.to_thread(db.update_goal, app_settings.db_path, goal_id, payload)
        if updated is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Goal not found.",
            )
        return updated

    @application.delete("/api/goals/{goal_id}", response_model=DeleteResponse)
    @limiter.limit(app_settings.rate_limit)
    async def delete_goal_route(
        request: Request,
        goal_id: int,
    ) -> DeleteResponse:
        del request
        deleted = await asyncio.to_thread(db.delete_goal, app_settings.db_path, goal_id)
        if not deleted:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Goal not found.",
            )
        return DeleteResponse(deleted=True, id=goal_id)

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
        all_goals = await asyncio.to_thread(db.list_goals, app_settings.db_path, profile.id)
        active_goals = [g for g in all_goals if g.status == "active"]
        pending_grocery_count = 0
        if profile.kind == "family" and app_settings.enable_family:
            groceries = await asyncio.to_thread(
                db.list_grocery_items, app_settings.db_path, profile.id
            )
            pending_grocery_count = sum(1 for g in groceries if not g.done)
        digest_text, audio_b64, cached = await app_pipeline.generate_digest(
            tasks,
            language_code=profile.tts_language_code,
            language_mix=profile.language_mix,
            script=profile.script,
            speaker_override=profile.tts_speaker,
            pending_grocery_count=pending_grocery_count,
            active_goals=active_goals,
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

    # ---- Single-Origin Frontend Static Files & SPA Fallback (when frontend/dist exists) ----

    dist_cfg = app_settings.frontend_dist_dir
    if dist_cfg is not None:
        dist_root = dist_cfg.resolve()
        index_file = dist_root / "index.html"
        if index_file.is_file():
            assets_dir = dist_root / "assets"
            if assets_dir.is_dir():
                application.mount(
                    "/assets",
                    StaticFiles(directory=str(assets_dir)),
                    name="frontend_assets",
                )

            @application.get("/{full_path:path}", include_in_schema=False)
            async def serve_spa(full_path: str) -> FileResponse:
                normalized = full_path.lstrip("/")
                if normalized == "api" or normalized.startswith("api/"):
                    raise HTTPException(
                        status_code=status.HTTP_404_NOT_FOUND,
                        detail="Not found.",
                    )
                if normalized and ".." not in normalized.split("/"):
                    candidate = (dist_root / normalized).resolve()
                    if candidate.is_relative_to(dist_root) and candidate.is_file():
                        return FileResponse(candidate)
                return FileResponse(index_file, media_type="text/html")

    return application


app = create_app()
