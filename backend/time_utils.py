"""IST (Asia/Kolkata, UTC+05:30) time helpers, spoken reminder resolution, and overdue checks."""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone

IST = timezone(timedelta(hours=5, minutes=30))

_TIME_EXPR_RE = re.compile(
    r"(?:(?P<period_before>morning|afternoon|evening|night|subah|shaam|raat|udayam|sayantram)\s+)?"
    r"(?P<hour>\d{1,2})(?::(?P<minute>\d{2}))?\s*"
    r"(?P<ampm>am|pm|ki|gantalaki|baje)?"
    r"(?:\s+(?P<period_after>morning|afternoon|evening|night|subah|shaam|raat|udayam|sayantram))?",
    re.IGNORECASE,
)

_TODAY_HINT_RE = re.compile(r"\b(today|ivvala|ivala|aaj)\b", re.IGNORECASE)
_TOMORROW_HINT_RE = re.compile(r"\b(tomorrow|repu|kal)\b", re.IGNORECASE)

_EVENING_PERIODS = {"evening", "night", "shaam", "raat", "sayantram"}
_AFTERNOON_PERIODS = {"afternoon"}
_MORNING_PERIODS = {"morning", "subah", "udayam"}


def now_ist(reference_now: datetime | None = None) -> datetime:
    """Return current time (or reference_now) normalized to IST (+05:30)."""
    if reference_now is None:
        return datetime.now(IST)
    if reference_now.tzinfo is None:
        return reference_now.replace(tzinfo=IST)
    return reference_now.astimezone(IST)


def parse_iso_ist(value: str) -> datetime:
    """Parse an ISO-8601 timestamp string and normalize it to IST (+05:30)."""
    cleaned = value.strip()
    if cleaned.endswith("Z"):
        cleaned = cleaned[:-1] + "+00:00"
    dt = datetime.fromisoformat(cleaned)
    if dt.tzinfo is None:
        return dt.replace(tzinfo=IST)
    return dt.astimezone(IST)


def normalize_reminder_at(value: str | None) -> str | None:
    """Validate and normalize an ISO-8601 reminder timestamp into +05:30 offset."""
    if value is None:
        return None
    cleaned = value.strip()
    if not cleaned:
        return None
    dt = parse_iso_ist(cleaned)
    return dt.isoformat(timespec="seconds")


def resolve_spoken_reminder_at(
    text: str,
    when_bucket: str,
    reference_now: datetime | None = None,
) -> str | None:
    """Deterministically resolve explicit spoken clock times to IST ISO-8601.

    Examples:
      - 'repu morning 9 ki' -> tomorrow 09:00:00+05:30
      - 'ivvala evening 6 ki' -> today 18:00:00+05:30
      - 'repu morning' (no explicit clock hour) -> None
    """
    if not text or not text.strip():
        return None

    now = now_ist(reference_now)

    best_match: re.Match[str] | None = None
    for match in _TIME_EXPR_RE.finditer(text):
        period_before = (match.group("period_before") or "").lower()
        period_after = (match.group("period_after") or "").lower()
        ampm = (match.group("ampm") or "").lower()
        minute_str = match.group("minute")

        # Require an explicit time cue (am/pm/ki/baje, minutes, or period word)
        # so bare numbers like "2 tasks" or "500 rupees" are never treated as clock times.
        if not (ampm or minute_str or period_before or period_after):
            continue
        best_match = match
        break

    if best_match is None:
        return None

    hour = int(best_match.group("hour"))
    minute = int(best_match.group("minute") or 0)
    ampm = (best_match.group("ampm") or "").lower()
    period = (best_match.group("period_before") or best_match.group("period_after") or "").lower()

    if minute < 0 or minute > 59 or hour < 0 or hour > 23:
        return None

    if ampm == "pm":
        if hour > 12 or hour == 0:
            return None
        if hour < 12:
            hour += 12
    elif ampm == "am":
        if hour > 12 or hour == 0:
            return None
        if hour == 12:
            hour = 0
    elif period in _EVENING_PERIODS:
        if 1 <= hour <= 11:
            hour += 12
    elif period in _AFTERNOON_PERIODS:
        if 1 <= hour <= 6:
            hour += 12
    elif period in _MORNING_PERIODS and hour == 12:
        hour = 0

    if _TOMORROW_HINT_RE.search(text) or when_bucket == "tomorrow":
        target_date = now.date() + timedelta(days=1)
    elif _TODAY_HINT_RE.search(text) or when_bucket == "today":
        target_date = now.date()
    else:
        target_date = now.date()

    resolved = datetime(
        year=target_date.year,
        month=target_date.month,
        day=target_date.day,
        hour=hour,
        minute=minute,
        second=0,
        tzinfo=IST,
    )
    return resolved.isoformat(timespec="seconds")


def is_task_overdue(
    *,
    when: str,
    done: bool,
    created_at: str,
    reminder_at: str | None,
    reference_now: datetime | None = None,
) -> bool:
    """Return True if an open task is overdue in IST.

    Overdue rules:
      1. Open task with when == 'today' whose creation date is before today (IST).
      2. Open task whose reminder_at timestamp is strictly in the past (IST).
    """
    if done:
        return False

    now = now_ist(reference_now)

    if when == "today":
        try:
            created_date_ist = parse_iso_ist(created_at).date()
            if created_date_ist < now.date():
                return True
        except ValueError:
            pass

    if reminder_at:
        try:
            reminder_dt = parse_iso_ist(reminder_at)
            if reminder_dt < now:
                return True
        except ValueError:
            pass

    return False
