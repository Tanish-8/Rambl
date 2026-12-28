"""Pydantic v2 request and response schemas for Rambl."""

from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from backend.languages import LanguageMix, ProfileKind, ScriptMode, get_language_spec
from backend.time_utils import (
    RecurrenceType,
    normalize_goal_target_date,
    normalize_reminder_at,
)

WhenBucket = Literal["today", "tomorrow", "later"]
PriorityLevel = Literal["high", "normal"]
BriefingKind = Literal["bullion", "ai-news", "topics", "tasks-only"]
LedgerKind = Literal["sale", "expense", "udhaar_given", "udhaar_received"]
GoalStatus = Literal["active", "achieved", "dropped"]
DocumentKind = Literal["bill", "receipt", "invoice", "notice", "other"]
FieldCertainty = Literal["clear", "unclear", "missing"]
FamilyRole = Literal[
    "dad",
    "mom",
    "son",
    "daughter",
    "parent",
    "child",
    "spouse",
    "sibling",
    "other",
]
VALID_FAMILY_ROLES: frozenset[str] = frozenset(
    {"dad", "mom", "son", "daughter", "parent", "child", "spouse", "sibling", "other"}
)
NotificationKind = Literal["assigned", "reminder_due", "completed", "cant_do", "claimed"]

MAX_TASK_TITLE_LEN = 200
MAX_DUE_HINT_LEN = 80
MAX_TEXT_INPUT_LEN = 2000
MAX_TRANSLATE_INPUT_LEN = 2000
MAX_LEDGER_AMOUNT_INR = 100_000_000  # 10 crore cap
MAX_FAMILY_MEMBERS = 12
MAX_MEMBER_NAME_LEN = 60
MAX_GROCERY_NAME_LEN = 120
MAX_GROCERY_QTY_LEN = 80
MAX_GOAL_TITLE_LEN = 200
MAX_GOAL_HINT_LEN = 120
MAX_GOAL_NOTE_LEN = 300
DEFAULT_PROFILE_ID = "student"

ALLOWED_TRANSLATE_SOURCE_CODES: frozenset[str] = frozenset(
    {
        "auto",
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

_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,39}$")
_BUSINESS_TYPE_RE = re.compile(r"^[a-z0-9-]{0,40}$")
_SPEAKER_RE = re.compile(r"^[a-z0-9_]{1,64}$")
_HHMM_RE = re.compile(r"^(?:[01]\d|2[0-3]):[0-5]\d$")
_URL_SCHEME_RE = re.compile(r"https?://|://", re.IGNORECASE)


def _clean_string_list(
    value: object, *, max_items: int, max_len: int, strip_urls: bool = True
) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        items = [part.strip() for part in value.split(",")]
    elif isinstance(value, list):
        items = [str(part).strip() for part in value if isinstance(part, str)]
    else:
        raise ValueError("Expected a list of strings")

    cleaned: list[str] = []
    seen: set[str] = set()
    for item in items:
        compact = " ".join(item.split()).strip()
        if not compact:
            continue
        if strip_urls and _URL_SCHEME_RE.search(compact):
            continue
        compact = compact[:max_len]
        key = compact.lower()
        if key not in seen:
            seen.add(key)
            cleaned.append(compact)
        if len(cleaned) >= max_items:
            break
    return cleaned


def derive_profile_slug(raw: str) -> str:
    """Convert a space or business name into a safe lowercase slug."""
    lowered = re.sub(r"[^a-z0-9]+", "-", raw.strip().lower()).strip("-")
    if not lowered:
        return "space"
    return lowered[:40].rstrip("-") or "space"


def infer_briefing_kind(kind: ProfileKind, business_type: str) -> BriefingKind:
    """Compute briefing routing kind from generalized space kind & business_type."""
    if kind == "business" and business_type == "jewellery":
        return "bullion"
    if kind == "student":
        return "ai-news"
    if kind == "family":
        return "tasks-only"
    return "topics"


class ProfileOut(BaseModel):
    """Generalized profile / space returned by /api/profiles."""

    id: str
    name: str
    kind: ProfileKind = "business"
    owner_name: str = ""
    business_name: str = ""
    business_type: str = ""
    language_mix: LanguageMix = "te-en"
    script: ScriptMode = "native"
    language_code: str = "te-IN"
    tts_language_code: str = "te-IN"
    tts_speaker: str | None = None
    briefing_kind: BriefingKind = "topics"
    briefing_topics: list[str] = Field(default_factory=list)
    vocabulary: list[str] = Field(default_factory=list)
    watch_items: list[str] = Field(default_factory=list)
    briefing_time: str | None = None


class ProfileListResponse(BaseModel):
    """Response for GET /api/profiles."""

    profiles: list[ProfileOut]


class ProfileCreateRequest(BaseModel):
    """Validated payload for POST /api/profiles."""

    id: str | None = None
    name: str = Field(..., min_length=1, max_length=80)
    kind: ProfileKind = "business"
    owner_name: str = Field(default="", max_length=80)
    business_name: str = Field(default="", max_length=80)
    business_type: str = Field(default="", max_length=40)
    language_mix: LanguageMix = "te-en"
    script: ScriptMode = "native"
    tts_speaker: str | None = None
    briefing_topics: list[str] = Field(default_factory=list)
    vocabulary: list[str] = Field(default_factory=list)
    watch_items: list[str] = Field(default_factory=list)
    briefing_time: str | None = None

    @field_validator("id", mode="before")
    @classmethod
    def _clean_id(cls, value: object) -> str | None:
        if value is None:
            return None
        if not isinstance(value, str):
            raise ValueError("id must be a string")
        cleaned = value.strip().lower()
        if not cleaned:
            return None
        if not _SLUG_RE.match(cleaned):
            raise ValueError("id must be lowercase letters, numbers, or hyphens (1-40 chars).")
        return cleaned

    @field_validator("name", "owner_name", "business_name", mode="before")
    @classmethod
    def _clean_text_field(cls, value: object) -> str:
        if value is None:
            return ""
        if not isinstance(value, str):
            raise ValueError("Expected a string")
        return " ".join(value.split()).strip()[:80]

    @field_validator("business_type", mode="before")
    @classmethod
    def _clean_business_type(cls, value: object) -> str:
        if value is None:
            return ""
        if not isinstance(value, str):
            raise ValueError("business_type must be a string")
        cleaned = re.sub(r"\s+", "-", value.strip().lower())
        if not _BUSINESS_TYPE_RE.match(cleaned):
            raise ValueError("business_type must be a lowercase slug (letters, numbers, hyphens).")
        return cleaned

    @field_validator("tts_speaker", mode="before")
    @classmethod
    def _clean_speaker(cls, value: object) -> str | None:
        if value is None:
            return None
        if not isinstance(value, str):
            raise ValueError("tts_speaker must be a string")
        cleaned = value.strip().lower()
        if not cleaned:
            return None
        if not _SPEAKER_RE.match(cleaned):
            raise ValueError("tts_speaker must be lowercase letters, digits, or underscores.")
        return cleaned

    @field_validator("briefing_topics", mode="before")
    @classmethod
    def _clean_topics(cls, value: object) -> list[str]:
        return _clean_string_list(value, max_items=10, max_len=40)

    @field_validator("vocabulary", mode="before")
    @classmethod
    def _clean_vocab(cls, value: object) -> list[str]:
        return _clean_string_list(value, max_items=30, max_len=40)

    @field_validator("watch_items", mode="before")
    @classmethod
    def _clean_watch(cls, value: object) -> list[str]:
        return _clean_string_list(value, max_items=10, max_len=80)

    @field_validator("briefing_time", mode="before")
    @classmethod
    def _clean_briefing_time(cls, value: object) -> str | None:
        if value is None:
            return None
        if not isinstance(value, str):
            raise ValueError("briefing_time must be HH:MM")
        cleaned = value.strip()
        if not cleaned:
            return None
        if not _HHMM_RE.match(cleaned):
            raise ValueError("briefing_time must be in HH:MM 24-hour IST format.")
        return cleaned

    @model_validator(mode="after")
    def _check_name(self) -> ProfileCreateRequest:
        if not self.name:
            raise ValueError("name must not be empty.")
        return self


class ProfileUpdateRequest(BaseModel):
    """Partial update payload for PATCH /api/profiles/{id}."""

    name: str | None = None
    kind: ProfileKind | None = None
    owner_name: str | None = None
    business_name: str | None = None
    business_type: str | None = None
    language_mix: LanguageMix | None = None
    script: ScriptMode | None = None
    tts_speaker: str | None = None
    briefing_topics: list[str] | None = None
    vocabulary: list[str] | None = None
    watch_items: list[str] | None = None
    briefing_time: str | None = None

    @field_validator("name", "owner_name", "business_name", mode="before")
    @classmethod
    def _clean_text_field(cls, value: object) -> str | None:
        if value is None:
            return None
        if not isinstance(value, str):
            raise ValueError("Expected a string")
        return " ".join(value.split()).strip()[:80]

    @field_validator("business_type", mode="before")
    @classmethod
    def _clean_business_type(cls, value: object) -> str | None:
        if value is None:
            return None
        if not isinstance(value, str):
            raise ValueError("business_type must be a string")
        cleaned = re.sub(r"\s+", "-", value.strip().lower())
        if not _BUSINESS_TYPE_RE.match(cleaned):
            raise ValueError("business_type must be a lowercase slug.")
        return cleaned

    @field_validator("tts_speaker", mode="before")
    @classmethod
    def _clean_speaker(cls, value: object) -> str | None:
        if value is None:
            return None
        if not isinstance(value, str):
            raise ValueError("tts_speaker must be a string")
        cleaned = value.strip().lower()
        if not cleaned:
            return None
        if not _SPEAKER_RE.match(cleaned):
            raise ValueError("tts_speaker must be lowercase letters, digits, or underscores.")
        return cleaned

    @field_validator("briefing_topics", mode="before")
    @classmethod
    def _clean_topics(cls, value: object) -> list[str] | None:
        if value is None:
            return None
        return _clean_string_list(value, max_items=10, max_len=40)

    @field_validator("vocabulary", mode="before")
    @classmethod
    def _clean_vocab(cls, value: object) -> list[str] | None:
        if value is None:
            return None
        return _clean_string_list(value, max_items=30, max_len=40)

    @field_validator("watch_items", mode="before")
    @classmethod
    def _clean_watch(cls, value: object) -> list[str] | None:
        if value is None:
            return None
        return _clean_string_list(value, max_items=10, max_len=80)

    @field_validator("briefing_time", mode="before")
    @classmethod
    def _clean_briefing_time(cls, value: object) -> str | None:
        if value is None:
            return None
        if not isinstance(value, str):
            raise ValueError("briefing_time must be HH:MM")
        cleaned = value.strip()
        if not cleaned:
            return None
        if not _HHMM_RE.match(cleaned):
            raise ValueError("briefing_time must be in HH:MM 24-hour IST format.")
        return cleaned

    @model_validator(mode="after")
    def _check_non_empty(self) -> ProfileUpdateRequest:
        if not self.model_fields_set:
            raise ValueError("Provide at least one profile field to update.")
        if "name" in self.model_fields_set and not self.name:
            raise ValueError("name must not be empty.")
        return self


class ProfileDeleteResponse(BaseModel):
    """Response for DELETE /api/profiles/{id}."""

    deleted: bool
    id: str


class FamilyMemberDraft(BaseModel):
    """Proposed family member extracted during voice/text space setup."""

    name: str = Field(..., min_length=1, max_length=MAX_MEMBER_NAME_LEN)
    role: FamilyRole = "other"
    language_mix: LanguageMix | None = None

    @field_validator("name", mode="before")
    @classmethod
    def _clean_name(cls, value: object) -> str:
        if not isinstance(value, str):
            raise ValueError("Member name must be a string.")
        cleaned = " ".join(value.split()).strip()[:MAX_MEMBER_NAME_LEN]
        if not cleaned or _URL_SCHEME_RE.search(cleaned):
            raise ValueError("Member name must be a valid non-empty name.")
        return cleaned

    @field_validator("role", mode="before")
    @classmethod
    def _clean_role(cls, value: object) -> str:
        if not isinstance(value, str):
            return "other"
        lowered = value.strip().lower()
        return lowered if lowered in VALID_FAMILY_ROLES else "other"


class ProfileDraft(BaseModel):
    """Proposed space configuration returned by POST /api/profile-setup before confirmation."""

    id: str | None = None
    name: str
    kind: ProfileKind = "business"
    owner_name: str = ""
    business_name: str = ""
    business_type: str = ""
    language_mix: LanguageMix = "te-en"
    script: ScriptMode = "native"
    tts_language_code: str = "te-IN"
    tts_speaker: str | None = None
    briefing_topics: list[str] = Field(default_factory=list)
    vocabulary: list[str] = Field(default_factory=list)
    watch_items: list[str] = Field(default_factory=list)
    briefing_time: str | None = None
    proposed_members: list[FamilyMemberDraft] = Field(default_factory=list)

    @model_validator(mode="after")
    def _sync_tts_lang(self) -> ProfileDraft:
        self.tts_language_code = get_language_spec(self.language_mix).tts_language_code
        return self


class ProfileFieldDiff(BaseModel):
    """Single field change when editing an existing space by voice/text."""

    field: str
    old_value: str
    new_value: str


class ProfileSetupProposalResponse(BaseModel):
    """Response for POST /api/profile-setup (nothing saved until confirm)."""

    proposal_id: str
    mode: Literal["create", "update"]
    target_profile_id: str | None = None
    transcript: str
    proposed: ProfileDraft
    diff: list[ProfileFieldDiff] = Field(default_factory=list)
    confirmation_text: str
    confirmation_audio_base64: str | None = None
    audio_mime_type: str = "audio/wav"
    tts_warning: str | None = None


class ProfileSetupConfirmRequest(BaseModel):
    """Request for POST /api/profile-setup/confirm."""

    proposal_id: str = Field(..., min_length=1, max_length=120)
    override: ProfileCreateRequest | None = None


class ProfileSetupConfirmResponse(BaseModel):
    """Response for POST /api/profile-setup/confirm."""

    mode: Literal["create", "update"]
    profile: ProfileOut


class ExtractedTask(BaseModel):
    """Task structure extracted from a voice or text transcript."""

    title: str = Field(..., min_length=1, max_length=MAX_TASK_TITLE_LEN)
    when: WhenBucket = "later"
    due_hint: str = Field(default="", max_length=MAX_DUE_HINT_LEN)
    priority: PriorityLevel = "normal"
    reminder_at: str | None = None
    assignee_name: str | None = None
    assignee_member_id: int | None = None
    assigned_by_member_id: int | None = None
    recurrence: RecurrenceType = "none"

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

    @field_validator("reminder_at", mode="before")
    @classmethod
    def _clean_reminder_at(cls, value: object) -> str | None:
        if value is None:
            return None
        if not isinstance(value, str):
            return None
        try:
            return normalize_reminder_at(value)
        except ValueError:
            return None

    @field_validator("assignee_name", mode="before")
    @classmethod
    def _clean_assignee_name(cls, value: object) -> str | None:
        if value is None or not isinstance(value, str):
            return None
        cleaned = " ".join(value.split()).strip()[:MAX_MEMBER_NAME_LEN]
        return cleaned or None

    @field_validator("recurrence", mode="before")
    @classmethod
    def _clean_recurrence(cls, value: object) -> str:
        if not isinstance(value, str):
            return "none"
        lowered = value.strip().lower()
        return lowered if lowered in ("none", "daily", "weekly", "monthly") else "none"


class ExtractedGroceryItem(BaseModel):
    """Grocery item extracted from a family voice or text rambl."""

    name: str = Field(..., min_length=1, max_length=MAX_GROCERY_NAME_LEN)
    quantity_text: str | None = Field(default=None, max_length=MAX_GROCERY_QTY_LEN)

    @field_validator("name", mode="before")
    @classmethod
    def _clean_name(cls, value: object) -> str:
        if not isinstance(value, str):
            raise ValueError("name must be a string")
        cleaned = " ".join(value.split()).strip()
        if not cleaned:
            raise ValueError("Grocery item name must not be empty")
        return cleaned[:MAX_GROCERY_NAME_LEN]

    @field_validator("quantity_text", mode="before")
    @classmethod
    def _clean_qty(cls, value: object) -> str | None:
        if value is None or not isinstance(value, str):
            return None
        cleaned = " ".join(value.split()).strip()[:MAX_GROCERY_QTY_LEN]
        return cleaned or None


class ExtractedLedgerEntry(BaseModel):
    """Khata ledger entry extracted from a business rambl."""

    kind: LedgerKind
    amount_inr: int | None = None
    party_name: str | None = None
    note: str = ""

    @field_validator("kind", mode="before")
    @classmethod
    def _clean_kind(cls, value: object) -> str:
        if not isinstance(value, str):
            raise ValueError("kind must be a string")
        return value.strip().lower()

    @field_validator("amount_inr", mode="before")
    @classmethod
    def _clean_amount(cls, value: object) -> int | None:
        if value is None or isinstance(value, bool):
            return None
        if isinstance(value, int):
            return value if 0 < value <= MAX_LEDGER_AMOUNT_INR else None
        if isinstance(value, float):
            rounded = int(round(value))
            return rounded if 0 < rounded <= MAX_LEDGER_AMOUNT_INR else None
        if isinstance(value, str):
            digits = value.replace(",", "").replace("₹", "").strip()
            try:
                parsed = int(round(float(digits)))
            except ValueError:
                return None
            return parsed if 0 < parsed <= MAX_LEDGER_AMOUNT_INR else None
        return None

    @field_validator("party_name", mode="before")
    @classmethod
    def _clean_party(cls, value: object) -> str | None:
        if value is None:
            return None
        if not isinstance(value, str):
            return None
        cleaned = " ".join(value.split()).strip()[:80]
        return cleaned or None

    @field_validator("note", mode="before")
    @classmethod
    def _clean_note(cls, value: object) -> str:
        if value is None:
            return ""
        if not isinstance(value, str):
            return ""
        return " ".join(value.split()).strip()[:200]


class LedgerCreateRequest(BaseModel):
    """Request body for POST /api/ledger."""

    profile_id: str = Field(..., min_length=1, max_length=40)
    kind: LedgerKind
    amount_inr: int = Field(..., gt=0, le=MAX_LEDGER_AMOUNT_INR)
    party_name: str | None = Field(default=None, max_length=80)
    note: str = Field(default="", max_length=200)

    @field_validator("party_name", mode="before")
    @classmethod
    def _clean_party(cls, value: object) -> str | None:
        if value is None:
            return None
        if not isinstance(value, str):
            raise ValueError("party_name must be a string")
        cleaned = " ".join(value.split()).strip()[:80]
        return cleaned or None

    @field_validator("note", mode="before")
    @classmethod
    def _clean_note(cls, value: object) -> str:
        if value is None:
            return ""
        if not isinstance(value, str):
            raise ValueError("note must be a string")
        return " ".join(value.split()).strip()[:200]


class LedgerEntryOut(BaseModel):
    """Persisted khata ledger entry."""

    id: int
    profile_id: str
    kind: LedgerKind
    amount_inr: int
    party_name: str | None = None
    note: str = ""
    created_at: str


class PartyBalance(BaseModel):
    """Outstanding udhaar balance for one party."""

    party_name: str
    outstanding_inr: int


class LedgerSummary(BaseModel):
    """Deterministic khata totals for a business space."""

    today_sales_inr: int = 0
    yesterday_sales_inr: int = 0
    today_expenses_inr: int = 0
    total_udhaar_outstanding_inr: int = 0
    udhaar_by_party: list[PartyBalance] = Field(default_factory=list)


class LedgerListResponse(BaseModel):
    """Response for GET /api/ledger?profile_id=..."""

    profile_id: str
    entries: list[LedgerEntryOut]
    summary: LedgerSummary


class DuesReminderDraftRequest(BaseModel):
    """Request for POST /api/ledger/reminder-draft."""

    profile_id: str = Field(..., min_length=1, max_length=40)
    party_name: str = Field(..., min_length=1, max_length=80)


class DuesReminderDraftResponse(BaseModel):
    """Polite text-only dues reminder draft for copy/paste."""

    party_name: str
    outstanding_inr: int
    draft_text: str


class TaskOut(BaseModel):
    """Persisted task returned by the API."""

    id: int
    title: str = Field(..., min_length=1, max_length=MAX_TASK_TITLE_LEN)
    when: WhenBucket
    due_hint: str = Field(default="", max_length=MAX_DUE_HINT_LEN)
    priority: PriorityLevel
    done: bool
    created_at: str
    profile_id: str = DEFAULT_PROFILE_ID
    reminder_at: str | None = None
    overdue: bool = False
    assignee_member_id: int | None = None
    assigned_by_member_id: int | None = None
    completed_by_member_id: int | None = None
    recurrence: RecurrenceType = "none"
    next_occurrence_id: int | None = None


class TaskListResponse(BaseModel):
    """Response for GET /api/tasks."""

    tasks: list[TaskOut]


class TaskPatchRequest(BaseModel):
    """Request body for PATCH /api/tasks/{id} to update done, reminder, assignee, or recurrence."""

    done: bool | None = None
    reminder_at: str | None = None
    assignee_member_id: int | None = None
    completed_by_member_id: int | None = None
    recurrence: RecurrenceType | None = None

    @field_validator("reminder_at", mode="before")
    @classmethod
    def _validate_reminder_at(cls, value: object) -> str | None:
        if value is None:
            return None
        if not isinstance(value, str):
            raise ValueError("reminder_at must be an ISO-8601 string or null")
        return normalize_reminder_at(value)

    @model_validator(mode="after")
    def _require_at_least_one_field(self) -> TaskPatchRequest:
        allowed_updates = {"done", "reminder_at", "assignee_member_id", "recurrence"}
        if not (self.model_fields_set & allowed_updates):
            raise ValueError(
                "Provide at least one field to update: done, reminder_at, assignee_member_id, "
                "or recurrence."
            )
        if "done" in self.model_fields_set and self.done is None:
            raise ValueError("done must be a boolean.")
        return self


class TextTasksRequest(BaseModel):
    """Request body for POST /api/text-tasks."""

    text: str = Field(..., min_length=1, max_length=MAX_TEXT_INPUT_LEN)
    profile_id: str = DEFAULT_PROFILE_ID
    actor_member_id: int | None = None
    confirm_assignments: bool = False
    confirm_khata: bool = False

    @field_validator("text")
    @classmethod
    def _strip_text(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Please enter a note to extract tasks from.")
        return cleaned

    @field_validator("profile_id")
    @classmethod
    def _strip_profile_id(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("profile_id must not be empty.")
        return cleaned


class GroceryItemOut(BaseModel):
    """Persisted shared family grocery checklist item."""

    id: int
    profile_id: str
    name: str
    quantity_text: str | None = None
    added_by_member_id: int | None = None
    done: bool = False
    created_at: str


class FamilyProposedTask(BaseModel):
    """Unconfirmed family task waiting for owner/member confirmation before saving."""

    title: str
    when: WhenBucket = "today"
    due_hint: str = ""
    priority: PriorityLevel = "normal"
    reminder_at: str | None = None
    recurrence: RecurrenceType = "none"
    assignee_member_id: int | None = None
    assignee_name: str | None = None
    needs_assignee_choice: bool = False


class FamilyCaptureProposalOut(BaseModel):
    """Pending family capture proposal returned when assignee confirmation is needed."""

    proposal_id: str
    profile_id: str
    transcript: str
    tasks: list[FamilyProposedTask] = Field(default_factory=list)
    grocery_items: list[ExtractedGroceryItem] = Field(default_factory=list)
    unmatched_assignees: list[str] = Field(default_factory=list)


class FamilyCaptureTaskOverride(BaseModel):
    """Optional per-task assignee edit when confirming a family capture proposal."""

    index: int = Field(..., ge=0)
    assignee_member_id: int | None = None


class FamilyCaptureConfirmRequest(BaseModel):
    """Request body for POST /api/family/capture/confirm."""

    proposal_id: str = Field(..., min_length=1, max_length=120)
    overrides: list[FamilyCaptureTaskOverride] = Field(default_factory=list)


class FamilyCaptureCancelRequest(BaseModel):
    """Request body for POST /api/family/capture/cancel."""

    proposal_id: str = Field(..., min_length=1, max_length=120)


class KhataProposedEntry(BaseModel):
    """Unconfirmed business khata entry waiting for user review before saving."""

    kind: LedgerKind
    amount_inr: int = Field(..., gt=0, le=MAX_LEDGER_AMOUNT_INR)
    party_name: str | None = None
    note: str = ""


class KhataCaptureProposalOut(BaseModel):
    """Pending business khata proposal returned before writing to SQLite."""

    proposal_id: str
    profile_id: str
    transcript: str
    entries: list[KhataProposedEntry] = Field(default_factory=list)
    saved_tasks_count: int = 0


class KhataAmountOverride(BaseModel):
    """Optional per-entry rupee amount edit when confirming a khata capture proposal."""

    index: int = Field(..., ge=0)
    amount_inr: int = Field(..., gt=0, le=MAX_LEDGER_AMOUNT_INR)


class KhataCaptureConfirmRequest(BaseModel):
    """Request body for POST /api/khata/capture/confirm."""

    proposal_id: str = Field(..., min_length=1, max_length=120)
    overrides: list[KhataAmountOverride] = Field(default_factory=list)


class KhataCaptureCancelRequest(BaseModel):
    """Request body for POST /api/khata/capture/cancel."""

    proposal_id: str = Field(..., min_length=1, max_length=120)


class KhataUndoRequest(BaseModel):
    """Request body for POST /api/khata/undo to delete just-saved khata entries."""

    profile_id: str = Field(..., min_length=1, max_length=40)
    entry_ids: list[int] = Field(..., min_length=1, max_length=50)


class KhataUndoResponse(BaseModel):
    """Response for POST /api/khata/undo."""

    profile_id: str
    deleted_ids: list[int] = Field(default_factory=list)
    deleted_count: int = 0


class TaskMemberActionRequest(BaseModel):
    """Request body for POST /api/tasks/{id}/cant-do and POST /api/tasks/{id}/claim."""

    profile_id: str = Field(..., min_length=1, max_length=40)
    actor_member_id: int


class ExtractedGoal(BaseModel):
    """Long-term goal extracted from a voice or text rambl."""

    title: str = Field(..., min_length=1, max_length=MAX_GOAL_TITLE_LEN)
    target_hint: str = Field(default="", max_length=MAX_GOAL_HINT_LEN)
    target_date: str | None = None
    note: str = Field(default="", max_length=MAX_GOAL_NOTE_LEN)

    @field_validator("title", mode="before")
    @classmethod
    def _clean_title(cls, value: object) -> str:
        if not isinstance(value, str):
            raise ValueError("title must be a string")
        cleaned = " ".join(value.split()).strip()
        if not cleaned:
            raise ValueError("goal title must not be empty")
        return cleaned[:MAX_GOAL_TITLE_LEN]

    @field_validator("target_hint", mode="before")
    @classmethod
    def _clean_target_hint(cls, value: object) -> str:
        if value is None or not isinstance(value, str):
            return ""
        return " ".join(value.split()).strip()[:MAX_GOAL_HINT_LEN]

    @field_validator("target_date", mode="before")
    @classmethod
    def _clean_target_date(cls, value: object) -> str | None:
        if value is None or not isinstance(value, str):
            return None
        return normalize_goal_target_date(value)

    @field_validator("note", mode="before")
    @classmethod
    def _clean_note(cls, value: object) -> str:
        if value is None or not isinstance(value, str):
            return ""
        return " ".join(value.split()).strip()[:MAX_GOAL_NOTE_LEN]


class GoalCreateRequest(BaseModel):
    """Request body for POST /api/goals."""

    profile_id: str = Field(..., min_length=1, max_length=40)
    title: str = Field(..., min_length=1, max_length=MAX_GOAL_TITLE_LEN)
    target_hint: str = Field(default="", max_length=MAX_GOAL_HINT_LEN)
    target_date: str | None = None
    note: str = Field(default="", max_length=MAX_GOAL_NOTE_LEN)

    @field_validator("title", mode="before")
    @classmethod
    def _clean_title(cls, value: object) -> str:
        if not isinstance(value, str):
            raise ValueError("title must be a string")
        cleaned = " ".join(value.split()).strip()[:MAX_GOAL_TITLE_LEN]
        if not cleaned:
            raise ValueError("Goal title must not be empty.")
        return cleaned

    @field_validator("target_hint", mode="before")
    @classmethod
    def _clean_hint(cls, value: object) -> str:
        if value is None or not isinstance(value, str):
            return ""
        return " ".join(value.split()).strip()[:MAX_GOAL_HINT_LEN]

    @field_validator("target_date", mode="before")
    @classmethod
    def _clean_date(cls, value: object) -> str | None:
        if value is None or not isinstance(value, str):
            return None
        cleaned = value.strip()
        if not cleaned:
            return None
        normalized = normalize_goal_target_date(cleaned)
        if normalized is None:
            raise ValueError("target_date must be YYYY-MM-DD.")
        return normalized

    @field_validator("note", mode="before")
    @classmethod
    def _clean_note(cls, value: object) -> str:
        if value is None or not isinstance(value, str):
            return ""
        return " ".join(value.split()).strip()[:MAX_GOAL_NOTE_LEN]


class GoalPatchRequest(BaseModel):
    """Request body for PATCH /api/goals/{id}."""

    status: GoalStatus | None = None
    title: str | None = Field(default=None, max_length=MAX_GOAL_TITLE_LEN)
    target_hint: str | None = Field(default=None, max_length=MAX_GOAL_HINT_LEN)
    target_date: str | None = None
    note: str | None = Field(default=None, max_length=MAX_GOAL_NOTE_LEN)

    @field_validator("title", mode="before")
    @classmethod
    def _clean_title(cls, value: object) -> str | None:
        if value is None:
            return None
        if not isinstance(value, str):
            raise ValueError("title must be a string")
        cleaned = " ".join(value.split()).strip()[:MAX_GOAL_TITLE_LEN]
        if not cleaned:
            raise ValueError("Goal title must not be empty.")
        return cleaned

    @field_validator("target_hint", mode="before")
    @classmethod
    def _clean_hint(cls, value: object) -> str | None:
        if value is None:
            return None
        if not isinstance(value, str):
            raise ValueError("target_hint must be a string")
        return " ".join(value.split()).strip()[:MAX_GOAL_HINT_LEN]

    @field_validator("target_date", mode="before")
    @classmethod
    def _clean_date(cls, value: object) -> str | None:
        if value is None:
            return None
        if not isinstance(value, str):
            raise ValueError("target_date must be YYYY-MM-DD or null")
        cleaned = value.strip()
        if not cleaned:
            return None
        normalized = normalize_goal_target_date(cleaned)
        if normalized is None:
            raise ValueError("target_date must be YYYY-MM-DD.")
        return normalized

    @field_validator("note", mode="before")
    @classmethod
    def _clean_note(cls, value: object) -> str | None:
        if value is None:
            return None
        if not isinstance(value, str):
            raise ValueError("note must be a string")
        return " ".join(value.split()).strip()[:MAX_GOAL_NOTE_LEN]

    @model_validator(mode="after")
    def _require_any_field(self) -> GoalPatchRequest:
        allowed = {"status", "title", "target_hint", "target_date", "note"}
        if not (self.model_fields_set & allowed):
            raise ValueError("Provide at least one goal field to update.")
        if "status" in self.model_fields_set and self.status is None:
            raise ValueError("status must be active, achieved, or dropped.")
        return self


class GoalOut(BaseModel):
    """Persisted long-term goal."""

    id: int
    profile_id: str
    title: str
    target_hint: str = ""
    target_date: str | None = None
    days_left: int | None = None
    status: GoalStatus = "active"
    note: str = ""
    created_at: str


class GoalListResponse(BaseModel):
    """Response for GET /api/goals?profile_id=..."""

    profile_id: str
    goals: list[GoalOut] = Field(default_factory=list)


class VoiceTasksResponse(BaseModel):
    """Response for POST /api/voice-tasks and POST /api/text-tasks."""

    transcript: str
    language_code: str | None = None
    tasks: list[TaskOut]
    goals: list[GoalOut] = Field(default_factory=list)
    ledger_entries: list[LedgerEntryOut] = Field(default_factory=list)
    grocery_items: list[GroceryItemOut] = Field(default_factory=list)
    unmatched_assignees: list[str] = Field(default_factory=list)
    pending_proposal: FamilyCaptureProposalOut | None = None
    pending_khata_proposal: KhataCaptureProposalOut | None = None
    confirmation_text: str
    confirmation_audio_base64: str | None = None
    audio_mime_type: str = "audio/wav"
    fallback_used: bool = False
    tts_warning: str | None = None
    detected_intent: str | None = None
    intent_label: str | None = None
    intent_probability: float | None = None


# ---- Family Members, Grocery, Invites, and Member Notifications ----


class FamilyMemberCreateRequest(BaseModel):
    """Request body for POST /api/family/members."""

    profile_id: str = Field(..., min_length=1, max_length=40)
    name: str = Field(..., min_length=1, max_length=MAX_MEMBER_NAME_LEN)
    role: FamilyRole = "other"
    language_mix: LanguageMix | None = None

    @field_validator("name", mode="before")
    @classmethod
    def _clean_name(cls, value: object) -> str:
        if not isinstance(value, str):
            raise ValueError("name must be a string")
        cleaned = " ".join(value.split()).strip()[:MAX_MEMBER_NAME_LEN]
        if not cleaned:
            raise ValueError("Member name must not be empty.")
        return cleaned


class FamilyMemberUpdateRequest(BaseModel):
    """Request body for PATCH /api/family/members/{id}."""

    name: str | None = None
    role: FamilyRole | None = None
    language_mix: LanguageMix | None = None

    @field_validator("name", mode="before")
    @classmethod
    def _clean_name(cls, value: object) -> str | None:
        if value is None:
            return None
        if not isinstance(value, str):
            raise ValueError("name must be a string")
        cleaned = " ".join(value.split()).strip()[:MAX_MEMBER_NAME_LEN]
        if not cleaned:
            raise ValueError("Member name must not be empty.")
        return cleaned

    @model_validator(mode="after")
    def _check_any_field(self) -> FamilyMemberUpdateRequest:
        if not self.model_fields_set:
            raise ValueError("Provide at least one member field to update.")
        return self


class FamilyMemberOut(BaseModel):
    """Persisted family member."""

    id: int
    profile_id: str
    name: str
    role: FamilyRole
    language_mix: LanguageMix | None = None
    created_at: str
    claimed: bool = False
    claimed_at: str | None = None


class FamilyMemberListResponse(BaseModel):
    """Response for GET /api/family/members."""

    profile_id: str
    members: list[FamilyMemberOut]


class GroceryCreateRequest(BaseModel):
    """Request body for POST /api/family/grocery."""

    profile_id: str = Field(..., min_length=1, max_length=40)
    name: str = Field(..., min_length=1, max_length=MAX_GROCERY_NAME_LEN)
    quantity_text: str | None = Field(default=None, max_length=MAX_GROCERY_QTY_LEN)
    added_by_member_id: int | None = None

    @field_validator("name", mode="before")
    @classmethod
    def _clean_name(cls, value: object) -> str:
        if not isinstance(value, str):
            raise ValueError("name must be a string")
        cleaned = " ".join(value.split()).strip()[:MAX_GROCERY_NAME_LEN]
        if not cleaned:
            raise ValueError("Grocery item name must not be empty.")
        return cleaned

    @field_validator("quantity_text", mode="before")
    @classmethod
    def _clean_qty(cls, value: object) -> str | None:
        if value is None or not isinstance(value, str):
            return None
        cleaned = " ".join(value.split()).strip()[:MAX_GROCERY_QTY_LEN]
        return cleaned or None


class GroceryPatchRequest(BaseModel):
    """Request body for PATCH /api/family/grocery/{id}."""

    done: bool | None = None
    quantity_text: str | None = Field(default=None, max_length=MAX_GROCERY_QTY_LEN)

    @model_validator(mode="after")
    def _check_fields(self) -> GroceryPatchRequest:
        if not self.model_fields_set:
            raise ValueError("Provide done or quantity_text to update.")
        return self


class GroceryListResponse(BaseModel):
    """Response for GET /api/family/grocery."""

    profile_id: str
    items: list[GroceryItemOut]


class GroceryClearResponse(BaseModel):
    """Response for DELETE /api/family/grocery/done."""

    cleared: int


class FamilyInviteCreateRequest(BaseModel):
    """Request body for POST /api/family/invites."""

    profile_id: str = Field(..., min_length=1, max_length=40)


class FamilyInviteCreateResponse(BaseModel):
    """Response returned once when creating/regenerating a family invite link."""

    profile_id: str
    token: str
    join_path: str
    expires_at: str
    max_uses: int
    uses_count: int


class FamilyInviteStatusResponse(BaseModel):
    """Safe metadata for Admin invite status (never returns raw token or hash)."""

    profile_id: str
    has_active_invite: bool
    expires_at: str | None = None
    max_uses: int = 12
    uses_count: int = 0


class FamilyInviteRevokeResponse(BaseModel):
    """Response for POST /api/family/invites/revoke."""

    profile_id: str
    revoked_count: int


class FamilyInviteLookupResponse(BaseModel):
    """Public join-page metadata for a valid invite token."""

    profile_id: str
    family_name: str
    members: list[FamilyMemberOut]
    can_add_member: bool


class FamilyInviteJoinRequest(BaseModel):
    """Request body for POST /api/family/invites/{token}/join."""

    member_id: int | None = None
    name: str | None = Field(default=None, max_length=MAX_MEMBER_NAME_LEN)
    role: FamilyRole = "other"

    @field_validator("name", mode="before")
    @classmethod
    def _clean_name(cls, value: object) -> str | None:
        if value is None or not isinstance(value, str):
            return None
        cleaned = " ".join(value.split()).strip()[:MAX_MEMBER_NAME_LEN]
        return cleaned or None

    @model_validator(mode="after")
    def _require_existing_or_new(self) -> FamilyInviteJoinRequest:
        if self.member_id is None and not self.name:
            raise ValueError("Choose an existing family member or enter your name to join.")
        return self


class FamilyInviteJoinResponse(BaseModel):
    """Response after joining a family space as a specific member."""

    profile: ProfileOut
    member: FamilyMemberOut
    members: list[FamilyMemberOut]


class MemberNotificationOut(BaseModel):
    """Targeted in-app / browser notification for one family member."""

    id: int
    profile_id: str
    member_id: int
    task_id: int | None = None
    kind: NotificationKind
    message: str
    created_at: str
    read_at: str | None = None


class MemberNotificationListResponse(BaseModel):
    """Response for GET /api/family/notifications."""

    profile_id: str
    member_id: int
    notifications: list[MemberNotificationOut]


class NotificationReadRequest(BaseModel):
    """Request body for POST /api/family/notifications/{id}/read."""

    profile_id: str = Field(..., min_length=1, max_length=40)
    member_id: int


class TranslateRequest(BaseModel):
    """Request body for POST /api/translate."""

    text: str = Field(..., min_length=1, max_length=MAX_TRANSLATE_INPUT_LEN)
    profile_id: str = Field(..., min_length=1, max_length=40)
    source_language_code: str = "auto"

    @field_validator("text")
    @classmethod
    def _clean_text(cls, value: str) -> str:
        cleaned = " ".join(value.split()).strip()
        if not cleaned:
            raise ValueError("Text to translate must not be empty.")
        return cleaned

    @field_validator("profile_id")
    @classmethod
    def _clean_profile_id(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("profile_id is required.")
        return cleaned

    @field_validator("source_language_code")
    @classmethod
    def _clean_source_code(cls, value: str) -> str:
        cleaned = value.strip() or "auto"
        if cleaned not in ALLOWED_TRANSLATE_SOURCE_CODES:
            raise ValueError("Unsupported source_language_code.")
        return cleaned


class TranslateResponse(BaseModel):
    """Response body for POST /api/translate (display-first with graceful fallback)."""

    original_text: str
    translated_text: str
    source_language_code: str
    target_language_code: str
    model_used: str = "mayura:v1"
    cached: bool = False
    fallback_used: bool = False
    script_guard_passed: bool = True
    warning: str | None = None


class DocumentExtractedFields(BaseModel):
    """Structured fields extracted from a bill, receipt, or notice via Document AI."""

    vendor: str | None = None
    document_kind: DocumentKind = "bill"
    amount_inr: int | None = None
    amount_status: FieldCertainty = "missing"
    document_date: str | None = None
    due_date: str | None = None
    summary: str = ""
    confidence_note: str | None = None


class DocumentProposalResponse(BaseModel):
    """Unconfirmed proposal returned by POST /api/document-extract (nothing saved yet)."""

    proposal_id: str
    profile_id: str
    filename: str
    extracted: DocumentExtractedFields
    proposed_ledger: ExtractedLedgerEntry | None = None
    proposed_tasks: list[ExtractedTask] = Field(default_factory=list)
    unclear_amount: bool = False
    warning: str | None = None


class DocumentConfirmRequest(BaseModel):
    """Request body for POST /api/document-extract/confirm."""

    proposal_id: str = Field(..., min_length=1, max_length=120)
    save_ledger: bool = True
    save_tasks: bool = True
    ledger_kind: LedgerKind | None = None


class DocumentConfirmResponse(BaseModel):
    """Response body for POST /api/document-extract/confirm after persisting."""

    profile_id: str
    tasks: list[TaskOut] = Field(default_factory=list)
    ledger_entries: list[LedgerEntryOut] = Field(default_factory=list)


class DigestRequest(BaseModel):
    """Optional request body for POST /api/digest."""

    profile_id: str = DEFAULT_PROFILE_ID

    @field_validator("profile_id")
    @classmethod
    def _strip_profile_id(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("profile_id must not be empty.")
        return cleaned


class DigestResponse(BaseModel):
    """Response for POST /api/digest."""

    digest_text: str
    audio_base64: str | None = None
    audio_mime_type: str = "audio/wav"
    cached: bool = False
    profile_id: str = DEFAULT_PROFILE_ID


class BriefingRequest(BaseModel):
    """Request body for POST /api/briefing."""

    profile_id: str

    @field_validator("profile_id")
    @classmethod
    def _strip_profile_id(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("profile_id is required.")
        return cleaned


class BriefingCard(BaseModel):
    """Individual card displayed inside the Morning Briefing panel."""

    title: str
    body: str
    source: str
    source_url: str | None = None
    fetched_at: str | None = None
    stale: bool = False
    meta_note: str | None = None


class BriefingResponse(BaseModel):
    """Response for POST /api/briefing."""

    profile_id: str
    cards: list[BriefingCard]
    spoken_text: str
    audio_base64: str | None = None
    audio_segments: list[str] = Field(default_factory=list)
    audio_mime_type: str = "audio/wav"
    cached: bool = False
    voice_unavailable: bool = False
    tts_warning: str | None = None


class DeleteResponse(BaseModel):
    """Response for DELETE /api/tasks/{id} and DELETE /api/ledger/{id}."""

    deleted: bool
    id: int


class HealthResponse(BaseModel):
    """Response for GET /api/health."""

    status: Literal["ok"]
    tts_model_kind: Literal["beta", "flash"]
    demo_mode: bool = False


class DemoResetResponse(BaseModel):
    """Response for POST /api/admin/demo-reset (dev flag RAMBL_DEMO_MODE=true only)."""

    reset: bool = True
    profiles: list[ProfileOut] = Field(default_factory=list)
    summary: str
