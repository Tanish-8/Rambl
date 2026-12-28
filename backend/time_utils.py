"""IST (Asia/Kolkata, UTC+05:30) time helpers, spoken reminder resolution, and overdue checks."""

from __future__ import annotations

import calendar
import re
from datetime import date, datetime, timedelta, timezone
from typing import Literal

IST = timezone(timedelta(hours=5, minutes=30))

RecurrenceType = Literal["none", "daily", "weekly", "monthly"]

_DAILY_RECURRENCE_RE = re.compile(
    r"\b(daily|every\s+day|everyday|prath?i\s+roju|roju|roz|har\s+roz)\b|ప్రతి\s*రోజు|रोज़|रोज",
    re.IGNORECASE,
)
_WEEKLY_RECURRENCE_RE = re.compile(
    r"\b(weekly|every\s+week|prath?i\s+vaa?ram|har\s+hafte|"
    r"every\s+(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday))\b|ప్రతి\s*వారం",
    re.IGNORECASE,
)
_MONTHLY_RECURRENCE_RE = re.compile(
    r"\b(monthly|every\s+month|prath?i\s+nela|har\s+mahine)\b|ప్రతి\s*నెల",
    re.IGNORECASE,
)
_ORDINAL_DAY_RE = re.compile(
    r"\b(?P<day>[1-9]|[12]\d|3[01])(?:st|nd|rd|th)?\b",
    re.IGNORECASE,
)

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


def detect_recurrence_hint(text: str) -> RecurrenceType:
    """Detect daily, weekly, or monthly recurrence phrases in English/Telugu/Hindi."""
    if not text or not text.strip():
        return "none"
    if _MONTHLY_RECURRENCE_RE.search(text):
        return "monthly"
    if _WEEKLY_RECURRENCE_RE.search(text):
        return "weekly"
    if _DAILY_RECURRENCE_RE.search(text):
        return "daily"
    return "none"


def _add_one_month_ist(dt: datetime) -> datetime:
    """Add one calendar month in IST, clamping day-of-month to target month length."""
    year = dt.year + (1 if dt.month == 12 else 0)
    month = 1 if dt.month == 12 else dt.month + 1
    last_day = calendar.monthrange(year, month)[1]
    day = min(dt.day, last_day)
    return dt.replace(year=year, month=month, day=day)


def resolve_monthly_day_reminder_at(
    text: str,
    reference_now: datetime | None = None,
) -> str | None:
    """Resolve phrases like 'prathi nela 5th current bill' into the next IST 5th at 09:00."""
    if not text or not _MONTHLY_RECURRENCE_RE.search(text):
        return None
    # Strip explicit clock expressions before extracting day-of-month
    match = _ORDINAL_DAY_RE.search(text)
    if match is None:
        return None
    day_num = int(match.group("day"))
    now = now_ist(reference_now)

    # Check if an explicit clock time was also spoken
    clock_iso = resolve_spoken_reminder_at(text, "today", reference_now=now)
    if clock_iso:
        clock_dt = parse_iso_ist(clock_iso)
        hour, minute = clock_dt.hour, clock_dt.minute
    else:
        hour, minute = 9, 0

    last_day_this_month = calendar.monthrange(now.year, now.month)[1]
    candidate_day = min(day_num, last_day_this_month)
    candidate = datetime(
        year=now.year,
        month=now.month,
        day=candidate_day,
        hour=hour,
        minute=minute,
        second=0,
        tzinfo=IST,
    )
    if candidate.date() < now.date() or (candidate.date() == now.date() and candidate < now):
        next_m = _add_one_month_ist(candidate.replace(day=1))
        target_last = calendar.monthrange(next_m.year, next_m.month)[1]
        candidate = next_m.replace(day=min(day_num, target_last), hour=hour, minute=minute)
    return candidate.isoformat(timespec="seconds")


def compute_next_occurrence(
    *,
    reminder_at: str | None,
    recurrence: RecurrenceType,
    reference_now: datetime | None = None,
) -> tuple[str | None, Literal["today", "tomorrow", "later"], str]:
    """Compute (next_reminder_at_ist, when_bucket, due_hint) for a completed recurring task."""
    if recurrence == "none":
        return None, "later", ""

    now = now_ist(reference_now)
    if reminder_at:
        try:
            base_dt = parse_iso_ist(reminder_at)
        except ValueError:
            base_dt = now.replace(hour=9, minute=0, second=0, microsecond=0)
    else:
        base_dt = now.replace(hour=9, minute=0, second=0, microsecond=0)

    if recurrence == "daily":
        next_dt = base_dt + timedelta(days=1)
        while next_dt.date() < now.date():
            next_dt += timedelta(days=1)
    elif recurrence == "weekly":
        next_dt = base_dt + timedelta(days=7)
        while next_dt.date() < now.date():
            next_dt += timedelta(days=7)
    else:
        next_dt = _add_one_month_ist(base_dt)
        while next_dt.date() < now.date():
            next_dt = _add_one_month_ist(next_dt)

    today_d = now.date()
    if next_dt.date() <= today_d:
        when_bucket: Literal["today", "tomorrow", "later"] = "today"
    elif next_dt.date() == today_d + timedelta(days=1):
        when_bucket = "tomorrow"
    else:
        when_bucket = "later"

    hour_12 = next_dt.hour % 12 or 12
    ampm = "AM" if next_dt.hour < 12 else "PM"
    clock = f"{hour_12}:{next_dt.minute:02d} {ampm}"

    if recurrence == "daily":
        due_hint = f"Daily · {clock}"
    elif recurrence == "weekly":
        due_hint = f"Weekly · {next_dt.strftime('%a')} {clock}"
    else:
        due_hint = f"Monthly · Day {next_dt.day}"

    return next_dt.isoformat(timespec="seconds"), when_bucket, due_hint


# ---- Long-Term Goal Target Date Helpers ----

_MONTH_NAME_MAP: dict[str, int] = {
    "jan": 1,
    "january": 1,
    "feb": 2,
    "february": 2,
    "mar": 3,
    "march": 3,
    "apr": 4,
    "april": 4,
    "may": 5,
    "jun": 6,
    "june": 6,
    "jul": 7,
    "july": 7,
    "aug": 8,
    "august": 8,
    "sep": 9,
    "sept": 9,
    "september": 9,
    "oct": 10,
    "october": 10,
    "nov": 11,
    "november": 11,
    "dec": 12,
    "december": 12,
}

_ISO_DATE_RE = re.compile(r"\b(\d{4}-\d{2}-\d{2})\b")
_NEXT_YEAR_RE = re.compile(
    r"\b(?:by\s+)?(?:the\s+)?(?:end\s+of\s+)?next\s+year\b",
    re.IGNORECASE,
)
_END_OF_YEAR_RE = re.compile(
    r"\b(?:(?:by\s+)?(?:the\s+)?end\s+of\s+(?:the\s+|this\s+)?year|"
    r"(?:by\s+)?year[\s-]?end|"
    r"by\s+this\s+year)\b",
    re.IGNORECASE,
)
_IN_N_MONTHS_RE = re.compile(
    r"\b(?:in|within|after)\s+(?P<num>\d{1,3}|a|an|one)\s+months?\b",
    re.IGNORECASE,
)
_IN_N_YEARS_RE = re.compile(
    r"\b(?:in|within|after)\s+(?P<num>\d{1,2}|a|an|one)\s+years?\b",
    re.IGNORECASE,
)
_MONTH_YEAR_RE = re.compile(
    r"\b(?:by\s+|before\s+|end\s+of\s+)?"
    r"(?P<month>jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|"
    r"jul(?:y)?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
    r"(?:\s+(?P<year>20\d{2}))\b",
    re.IGNORECASE,
)
_BY_MONTH_ONLY_RE = re.compile(
    r"\b(?:by\s+(?:the\s+end\s+of\s+)?|before\s+|end\s+of\s+)"
    r"(?P<month>jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|"
    r"jul(?:y)?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\b",
    re.IGNORECASE,
)


def _add_months_date(base: date, months: int) -> date:
    total = (base.month - 1) + months
    year = base.year + total // 12
    month = (total % 12) + 1
    last_day = calendar.monthrange(year, month)[1]
    return date(year, month, min(base.day, last_day))


def normalize_goal_target_date(value: str | None) -> str | None:
    """Validate and normalize a YYYY-MM-DD goal target date, or return None."""
    if value is None:
        return None
    cleaned = value.strip()
    if not cleaned:
        return None
    if len(cleaned) >= 10:
        candidate = cleaned[:10]
        try:
            parsed = date.fromisoformat(candidate)
            return parsed.isoformat()
        except ValueError:
            return None
    return None


def resolve_goal_target_date(
    text: str | None,
    reference_now: datetime | None = None,
) -> str | None:
    """Deterministically resolve clear long-horizon target hints into ISO YYYY-MM-DD.

    Examples:
      - 'end of the year' / 'by end of year' -> Dec 31 of next occurrence year
        (current year if today < Dec 31, else next year).
      - 'next year' / 'end of next year' -> Dec 31 of next year.
      - 'in 6 months' -> today + 6 calendar months (IST).
      - 'by June 2027' -> 2027-06-30.
      - 'someday' / 'before placements' -> None (never invents a date).
    """
    if not text or not text.strip():
        return None

    today = now_ist(reference_now).date()

    iso_match = _ISO_DATE_RE.search(text)
    if iso_match is not None:
        normalized = normalize_goal_target_date(iso_match.group(1))
        if normalized is not None:
            return normalized

    if _NEXT_YEAR_RE.search(text):
        return date(today.year + 1, 12, 31).isoformat()

    if _END_OF_YEAR_RE.search(text):
        this_year_end = date(today.year, 12, 31)
        if this_year_end > today:
            return this_year_end.isoformat()
        return date(today.year + 1, 12, 31).isoformat()

    m_months = _IN_N_MONTHS_RE.search(text)
    if m_months is not None:
        raw_n = m_months.group("num").lower()
        n = 1 if raw_n in ("a", "an", "one") else int(raw_n)
        if 1 <= n <= 120:
            return _add_months_date(today, n).isoformat()

    m_years = _IN_N_YEARS_RE.search(text)
    if m_years is not None:
        raw_n = m_years.group("num").lower()
        n = 1 if raw_n in ("a", "an", "one") else int(raw_n)
        if 1 <= n <= 25:
            target_year = today.year + n
            last_day = calendar.monthrange(target_year, today.month)[1]
            return date(target_year, today.month, min(today.day, last_day)).isoformat()

    m_my = _MONTH_YEAR_RE.search(text)
    if m_my is not None:
        month_num = _MONTH_NAME_MAP.get(m_my.group("month").lower())
        year_num = int(m_my.group("year"))
        if month_num and today.year <= year_num <= today.year + 25:
            last_day = calendar.monthrange(year_num, month_num)[1]
            return date(year_num, month_num, last_day).isoformat()

    m_mon = _BY_MONTH_ONLY_RE.search(text)
    if m_mon is not None:
        month_num = _MONTH_NAME_MAP.get(m_mon.group("month").lower())
        if month_num:
            last_this = calendar.monthrange(today.year, month_num)[1]
            candidate = date(today.year, month_num, last_this)
            if candidate <= today:
                last_next = calendar.monthrange(today.year + 1, month_num)[1]
                candidate = date(today.year + 1, month_num, last_next)
            return candidate.isoformat()

    return None


def compute_goal_days_left(
    target_date: str | None,
    reference_now: datetime | None = None,
) -> int | None:
    """Return integer days from today (IST) until target_date, or None when unknown."""
    if not target_date:
        return None
    try:
        target = date.fromisoformat(target_date[:10])
    except ValueError:
        return None
    today = now_ist(reference_now).date()
    return (target - today).days
