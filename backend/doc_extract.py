"""Document AI (Sarvam Vision Extract) pipeline for bills, receipts, and notices."""

from __future__ import annotations

import asyncio
import json
import logging
import re
import time
import uuid
from collections import OrderedDict
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any

from backend.sarvam_service import SarvamPipeline, SarvamUpstreamError
from backend.schemas import (
    MAX_LEDGER_AMOUNT_INR,
    MAX_TASK_TITLE_LEN,
    DocumentExtractedFields,
    DocumentKind,
    DocumentProposalResponse,
    ExtractedLedgerEntry,
    ExtractedTask,
    FieldCertainty,
    LedgerKind,
    ProfileOut,
    WhenBucket,
)
from backend.time_utils import now_ist

logger = logging.getLogger("rambl.doc_extract")

DOC_AI_MODEL_LABEL = "sarvam-doc-ai"
DOC_AI_TIMEOUT_SECONDS = 30
DOC_AI_POLL_INTERVAL_SECONDS = 1.0
DOC_AI_MAX_POLL_SECONDS = 45.0
PROPOSAL_TTL_SECONDS = 15 * 60
MAX_DOCUMENT_PROPOSALS = 64
LOW_CONFIDENCE_THRESHOLD = 0.6

ALLOWED_DOCUMENT_MIME_EXTENSIONS: dict[str, str] = {
    "application/pdf": ".pdf",
    "image/png": ".png",
    "image/jpeg": ".jpg",
    "image/jpg": ".jpg",
    "image/tiff": ".tiff",
}

_TERMINAL_JOB_STATUSES: frozenset[str] = frozenset(
    {"completed", "partially_completed", "failed", "rejected"}
)
_ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_VALID_DOC_KINDS: frozenset[str] = frozenset({"bill", "receipt", "invoice", "notice", "other"})
_VALID_LEDGER_KINDS: frozenset[str] = frozenset(
    {"sale", "expense", "udhaar_given", "udhaar_received"}
)

BILL_EXTRACT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "vendor": {
            "type": ["string", "null"],
            "description": "Merchant, supplier, utility, or issuer name printed on the document.",
        },
        "document_kind": {
            "type": "string",
            "enum": ["bill", "receipt", "invoice", "notice", "other"],
            "description": "Document category.",
        },
        "amount_inr": {
            "type": ["number", "null"],
            "description": (
                "Exact total payable or paid amount in INR printed on the document. "
                "Null if missing, ambiguous, or illegible."
            ),
        },
        "amount_is_clear": {
            "type": "boolean",
            "description": "True only if the total amount is clearly printed and unambiguous.",
        },
        "document_date": {
            "type": ["string", "null"],
            "description": "Document or bill date in YYYY-MM-DD format if printed, else null.",
        },
        "due_date": {
            "type": ["string", "null"],
            "description": "Payment due date in YYYY-MM-DD format if printed, else null.",
        },
        "summary": {
            "type": "string",
            "description": "Short factual summary of what this bill, receipt, or notice is for.",
        },
        "suggested_ledger_kind": {
            "type": ["string", "null"],
            "enum": ["sale", "expense", "udhaar_given", "udhaar_received", None],
            "description": "Suggested khata category for a business document, or null.",
        },
    },
    "required": ["document_kind", "amount_is_clear", "summary"],
}


class DocumentFeatureDisabledError(RuntimeError):
    """Raised when Document AI extraction is disabled via feature flag."""


@dataclass
class StoredDocumentProposal:
    """Server-side pending bill/notice extraction proposal awaiting explicit confirmation."""

    proposal_id: str
    profile_id: str
    profile_kind: str
    filename: str
    extracted: DocumentExtractedFields
    proposed_ledger: ExtractedLedgerEntry | None
    proposed_tasks: list[ExtractedTask]
    unclear_amount: bool
    created_at_mono: float


class DocumentProposalStore:
    """Bounded TTL in-memory store for unconfirmed document extraction proposals."""

    def __init__(self) -> None:
        self._items: OrderedDict[str, StoredDocumentProposal] = OrderedDict()

    def _evict_expired(self) -> None:
        now_m = time.monotonic()
        expired = [
            key
            for key, item in self._items.items()
            if (now_m - item.created_at_mono) > PROPOSAL_TTL_SECONDS
        ]
        for key in expired:
            self._items.pop(key, None)

    def put(self, proposal: StoredDocumentProposal) -> None:
        self._evict_expired()
        self._items[proposal.proposal_id] = proposal
        self._items.move_to_end(proposal.proposal_id)
        while len(self._items) > MAX_DOCUMENT_PROPOSALS:
            self._items.popitem(last=False)

    def pop(self, proposal_id: str) -> StoredDocumentProposal | None:
        self._evict_expired()
        return self._items.pop(proposal_id, None)

    def clear(self) -> None:
        self._items.clear()


def _clean_short_str(value: object, max_len: int) -> str | None:
    if not isinstance(value, str):
        return None
    compact = " ".join(value.split()).strip()
    return compact[:max_len] if compact else None


def _parse_iso_date(value: object) -> str | None:
    cleaned = _clean_short_str(value, 20)
    if not cleaned or not _ISO_DATE_RE.match(cleaned):
        return None
    try:
        date.fromisoformat(cleaned)
    except ValueError:
        return None
    return cleaned


def _parse_amount_inr(value: object) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value if 0 < value <= MAX_LEDGER_AMOUNT_INR else None
    if isinstance(value, float):
        rounded = int(round(value))
        return rounded if 0 < rounded <= MAX_LEDGER_AMOUNT_INR else None
    if isinstance(value, str):
        cleaned = (
            value.replace(",", "")
            .replace("₹", "")
            .replace("Rs.", "")
            .replace("Rs", "")
            .replace("INR", "")
            .strip()
        )
        try:
            rounded = int(round(float(cleaned)))
        except ValueError:
            return None
        return rounded if 0 < rounded <= MAX_LEDGER_AMOUNT_INR else None
    return None


def _extract_amount_confidence(annotations: Any) -> float | None:
    """Inspect optional Doc AI annotations dict for an amount_inr confidence score."""
    if not isinstance(annotations, dict):
        return None
    field_meta = annotations.get("amount_inr")
    if isinstance(field_meta, dict):
        conf = field_meta.get("confidence")
        if isinstance(conf, (int, float)) and not isinstance(conf, bool):
            return float(conf)
    return None


def _when_from_due_date(
    due_date_str: str | None, reference_now: datetime | None = None
) -> tuple[WhenBucket, bool]:
    """Map an ISO due date to (when_bucket, is_high_priority)."""
    if not due_date_str:
        return "today", False
    try:
        due_d = date.fromisoformat(due_date_str)
    except ValueError:
        return "today", False
    today_d = now_ist(reference_now).date()
    if due_d <= today_d:
        return "today", True
    if due_d == today_d + timedelta(days=1):
        return "tomorrow", True
    return "later", False


def build_proposal_from_doc_result(
    *,
    raw_result: dict[str, Any],
    annotations: dict[str, Any] | None,
    profile: ProfileOut,
    filename: str,
    reference_now: datetime | None = None,
) -> tuple[
    DocumentExtractedFields,
    ExtractedLedgerEntry | None,
    list[ExtractedTask],
    bool,
    str | None,
]:
    """Convert raw Sarvam Doc AI extract JSON into validated fields & guarded proposal."""
    vendor = _clean_short_str(raw_result.get("vendor"), 80)
    raw_kind = str(raw_result.get("document_kind") or "bill").strip().lower()
    doc_kind: DocumentKind = raw_kind if raw_kind in _VALID_DOC_KINDS else "bill"  # type: ignore[assignment]
    doc_date = _parse_iso_date(raw_result.get("document_date"))
    due_date = _parse_iso_date(raw_result.get("due_date"))
    summary = _clean_short_str(raw_result.get("summary"), 160) or ""

    parsed_amount = _parse_amount_inr(raw_result.get("amount_inr"))
    raw_clear = raw_result.get("amount_is_clear")
    explicit_unclear = raw_clear is False
    amount_conf = _extract_amount_confidence(annotations)
    low_conf = amount_conf is not None and amount_conf < LOW_CONFIDENCE_THRESHOLD

    confidence_note: str | None = None
    if amount_conf is not None:
        confidence_note = f"Amount confidence {int(round(amount_conf * 100))}%"

    amount_status: FieldCertainty
    if parsed_amount is None:
        amount_status = "missing"
    elif explicit_unclear or low_conf:
        amount_status = "unclear"
    else:
        amount_status = "clear"

    unclear_amount = amount_status != "clear"
    warning: str | None = None
    if unclear_amount:
        warning = (
            "Total amount was missing or unclear on this document. "
            "No khata amount was guessed — confirm to add a clarify task instead."
        )

    extracted = DocumentExtractedFields(
        vendor=vendor,
        document_kind=doc_kind,
        amount_inr=parsed_amount,
        amount_status=amount_status,
        document_date=doc_date,
        due_date=due_date,
        summary=summary,
        confidence_note=confidence_note,
    )

    due_hint = f"Due {due_date}" if due_date else (f"Dated {doc_date}" if doc_date else "")
    when_bucket, is_high = _when_from_due_date(due_date, reference_now=reference_now)
    label = vendor or summary or filename

    proposed_ledger: ExtractedLedgerEntry | None = None
    proposed_tasks: list[ExtractedTask] = []

    if unclear_amount:
        # Strict no-hallucination guard: never propose a ledger row when amount is unclear
        proposed_tasks.append(
            ExtractedTask(
                title=f"Clarify bill amount: {label}"[:MAX_TASK_TITLE_LEN],
                when=when_bucket,
                due_hint=due_hint,
                priority="high" if is_high else "normal",
                reminder_at=None,
            )
        )
        return extracted, None, proposed_tasks, True, warning

    # Amount is clear and positive (> 0)
    if parsed_amount is None:
        return extracted, None, proposed_tasks, True, warning
    if profile.kind == "business":
        raw_lk = str(raw_result.get("suggested_ledger_kind") or "").strip().lower()
        ledger_kind: LedgerKind = (
            raw_lk if raw_lk in _VALID_LEDGER_KINDS else "expense"  # type: ignore[assignment]
        )
        note_parts = [p for p in (summary, f"Bill {doc_date}" if doc_date else "") if p]
        proposed_ledger = ExtractedLedgerEntry(
            kind=ledger_kind,
            amount_inr=parsed_amount,
            party_name=vendor,
            note=" · ".join(note_parts)[:200] or f"{doc_kind} upload",
        )
        if due_date or doc_kind in ("bill", "invoice", "notice"):
            action_verb = "Review notice" if doc_kind == "notice" else "Pay"
            proposed_tasks.append(
                ExtractedTask(
                    title=f"{action_verb} {label} (Rs {parsed_amount:,})"[:MAX_TASK_TITLE_LEN],
                    when=when_bucket,
                    due_hint=due_hint,
                    priority="high" if is_high else "normal",
                    reminder_at=None,
                )
            )
    else:
        # Family space: tasks only (no khata ledger)
        action_verb = "Review notice" if doc_kind == "notice" else "Pay"
        proposed_tasks.append(
            ExtractedTask(
                title=f"{action_verb} {label} (Rs {parsed_amount:,})"[:MAX_TASK_TITLE_LEN],
                when=when_bucket,
                due_hint=due_hint,
                priority="high" if is_high else "normal",
                reminder_at=None,
            )
        )

    return extracted, proposed_ledger, proposed_tasks, False, warning


async def extract_document_proposal(
    *,
    file_bytes: bytes,
    safe_filename: str,
    mime_type: str,
    profile: ProfileOut,
    pipeline: SarvamPipeline,
    store: DocumentProposalStore,
    poll_interval_seconds: float = DOC_AI_POLL_INTERVAL_SECONDS,
    max_poll_seconds: float = DOC_AI_MAX_POLL_SECONDS,
    reference_now: datetime | None = None,
) -> DocumentProposalResponse:
    """Submit a bill/receipt/notice to Sarvam Document AI Extract and store pending proposal."""
    if not pipeline.settings.enable_doc_ai:
        raise DocumentFeatureDisabledError("Document extraction is currently disabled.")

    client = pipeline._get_client()
    doc_ai = getattr(client, "doc_ai", None)
    if doc_ai is None:
        raise SarvamUpstreamError("Document AI client is unavailable.")

    schema_json = json.dumps(BILL_EXTRACT_SCHEMA, separators=(",", ":"))

    async def _start_job() -> Any:
        # Per sarvamai/skills/doc-ai/SKILL.md:
        # - file MUST be a list of (filename, bytes, mime_type) tuples
        # - schema MUST be a JSON string
        # - parameter name is `language` (NOT `language_code`)
        return await doc_ai.extract(
            file=[(safe_filename, file_bytes, mime_type)],
            schema=schema_json,
            language=profile.tts_language_code,
            output_format="json",
            mode="basic",
            request_options={
                "timeout_in_seconds": DOC_AI_TIMEOUT_SECONDS,
                "max_retries": 0,
            },
        )

    start_resp = await pipeline._call_with_retry("doc_ai.extract", DOC_AI_MODEL_LABEL, _start_job)
    job_id = str(getattr(start_resp, "job_id", "") or "").strip()
    if not job_id:
        raise SarvamUpstreamError("Document AI did not return a job ID.")

    deadline = time.monotonic() + max_poll_seconds
    job_status = str(getattr(start_resp, "status", "") or "").strip().lower()

    while job_status not in _TERMINAL_JOB_STATUSES:
        if time.monotonic() >= deadline:
            logger.warning("doc_ai_poll_timeout job_id=%s", job_id)
            raise SarvamUpstreamError("Document processing timed out. Please try again.")

        async def _poll(jid: str = job_id) -> Any:
            return await doc_ai.get_status(
                job_id=jid,
                request_options={
                    "timeout_in_seconds": DOC_AI_TIMEOUT_SECONDS,
                    "max_retries": 0,
                },
            )

        status_resp = await pipeline._call_with_retry(
            "doc_ai.get_status", DOC_AI_MODEL_LABEL, _poll
        )
        job_status = str(getattr(status_resp, "status", "") or "").strip().lower()
        if job_status in _TERMINAL_JOB_STATUSES:
            break
        if poll_interval_seconds > 0:
            await asyncio.sleep(poll_interval_seconds)

    if job_status not in ("completed", "partially_completed"):
        logger.warning("doc_ai_job_failed job_id=%s status=%s", job_id, job_status)
        raise SarvamUpstreamError("Could not read that document. Please upload a clearer image.")

    async def _get_results() -> Any:
        return await doc_ai.get_results(
            job_id=job_id,
            format="json",
            request_options={
                "timeout_in_seconds": DOC_AI_TIMEOUT_SECONDS,
                "max_retries": 0,
            },
        )

    results_resp = await pipeline._call_with_retry(
        "doc_ai.get_results", DOC_AI_MODEL_LABEL, _get_results
    )
    raw_result = getattr(results_resp, "result", None)
    if not isinstance(raw_result, dict):
        raw_result = {}
    annotations = getattr(results_resp, "annotations", None)
    if not isinstance(annotations, dict):
        annotations = None

    extracted, proposed_ledger, proposed_tasks, unclear_amount, warning = (
        build_proposal_from_doc_result(
            raw_result=raw_result,
            annotations=annotations,
            profile=profile,
            filename=safe_filename,
            reference_now=reference_now,
        )
    )

    proposal_id = uuid.uuid4().hex
    stored = StoredDocumentProposal(
        proposal_id=proposal_id,
        profile_id=profile.id,
        profile_kind=profile.kind,
        filename=safe_filename,
        extracted=extracted,
        proposed_ledger=proposed_ledger,
        proposed_tasks=proposed_tasks,
        unclear_amount=unclear_amount,
        created_at_mono=time.monotonic(),
    )
    store.put(stored)

    return DocumentProposalResponse(
        proposal_id=proposal_id,
        profile_id=profile.id,
        filename=safe_filename,
        extracted=extracted,
        proposed_ledger=proposed_ledger,
        proposed_tasks=proposed_tasks,
        unclear_amount=unclear_amount,
        warning=warning,
    )


__all__ = [
    "ALLOWED_DOCUMENT_MIME_EXTENSIONS",
    "BILL_EXTRACT_SCHEMA",
    "DOC_AI_MODEL_LABEL",
    "DocumentFeatureDisabledError",
    "DocumentProposalStore",
    "StoredDocumentProposal",
    "build_proposal_from_doc_result",
    "extract_document_proposal",
]
