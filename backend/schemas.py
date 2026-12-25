"""Pydantic v2 request and response schemas for Rambl."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator

WhenBucket = Literal["today", "tomorrow", "later"]
PriorityLevel = Literal["high", "normal"]

MAX_TASK_TITLE_LEN = 200
MAX_DUE_HINT_LEN = 80
MAX_TEXT_INPUT_LEN = 2000


class ExtractedTask(BaseModel):
    """Task structure extracted from a voice or text transcript."""

    title: str = Field(..., min_length=1, max_length=MAX_TASK_TITLE_LEN)
    when: WhenBucket = "later"
    due_hint: str = Field(default="", max_length=MAX_DUE_HINT_LEN)
    priority: PriorityLevel = "normal"

    @field_validator("title", mode="before")
    @classmethod
    def _clean_title(cls, value: object) -> str:
        if not isinstance(value, str):
            raise ValueError("title must be a string")
        cleaned = " ".join(value.split()).strip()
        if not cleaned:
            raise ValueError("title must not be empty")
        return cleaned[:MAX_TASK_TITLE_LEN]

    @field_validator("when", mode="before")
    @classmethod
    def _clean_when(cls, value: object) -> str:
        if not isinstance(value, str):
            raise ValueError("when must be a string")
        return value.strip().lower()

    @field_validator("due_hint", mode="before")
    @classmethod
    def _clean_due_hint(cls, value: object) -> str:
        if value is None:
            return ""
        if not isinstance(value, str):
            raise ValueError("due_hint must be a string")
        return " ".join(value.split()).strip()[:MAX_DUE_HINT_LEN]

    @field_validator("priority", mode="before")
    @classmethod
    def _clean_priority(cls, value: object) -> str:
        if value is None:
            return "normal"
        if not isinstance(value, str):
            raise ValueError("priority must be a string")
        return value.strip().lower()


class TaskOut(BaseModel):
    """Persisted task returned by the API."""

    id: int
    title: str = Field(..., min_length=1, max_length=MAX_TASK_TITLE_LEN)
    when: WhenBucket
    due_hint: str = Field(default="", max_length=MAX_DUE_HINT_LEN)
    priority: PriorityLevel
    done: bool
    created_at: str


class TaskListResponse(BaseModel):
    """Response for GET /api/tasks."""

    tasks: list[TaskOut]


class TaskPatchRequest(BaseModel):
    """Request body for PATCH /api/tasks/{id}."""

    done: bool


class TextTasksRequest(BaseModel):
    """Request body for POST /api/text-tasks."""

    text: str = Field(..., min_length=1, max_length=MAX_TEXT_INPUT_LEN)

    @field_validator("text")
    @classmethod
    def _strip_text(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Please enter a note to extract tasks from.")
        return cleaned


class VoiceTasksResponse(BaseModel):
    """Response for POST /api/voice-tasks and POST /api/text-tasks."""

    transcript: str
    language_code: str | None = None
    tasks: list[TaskOut]
    confirmation_text: str
    confirmation_audio_base64: str | None = None
    audio_mime_type: str = "audio/wav"
    fallback_used: bool = False
    tts_warning: str | None = None


class DigestResponse(BaseModel):
    """Response for POST /api/digest."""

    digest_text: str
    audio_base64: str | None = None
    audio_mime_type: str = "audio/wav"
    cached: bool = False


class DeleteResponse(BaseModel):
    """Response for DELETE /api/tasks/{id}."""

    deleted: bool
    id: int


class HealthResponse(BaseModel):
    """Response for GET /api/health."""

    status: Literal["ok"]
    tts_model_kind: Literal["beta", "flash"]
