"""SQLite persistence using stdlib sqlite3 and parameterized queries only."""

from __future__ import annotations

import hashlib
import json
import secrets
import sqlite3
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from backend.languages import get_language_spec, get_template_pack
from backend.schemas import (
    DEFAULT_PROFILE_ID,
    MAX_FAMILY_MEMBERS,
    MAX_GROCERY_QTY_LEN,
    ExtractedGoal,
    ExtractedGroceryItem,
    ExtractedLedgerEntry,
    ExtractedTask,
    FamilyInviteCreateResponse,
    FamilyInviteStatusResponse,
    FamilyMemberCreateRequest,
    FamilyMemberOut,
    FamilyMemberUpdateRequest,
    GoalCreateRequest,
    GoalOut,
    GoalPatchRequest,
    GroceryItemOut,
    LedgerEntryOut,
    LedgerSummary,
    MemberNotificationOut,
    PartyBalance,
    ProfileCreateRequest,
    ProfileOut,
    ProfileUpdateRequest,
    TaskOut,
    derive_profile_slug,
    infer_briefing_kind,
)
from backend.time_utils import (
    RecurrenceType,
    compute_goal_days_left,
    compute_next_occurrence,
    is_task_overdue,
    now_ist,
    parse_iso_ist,
    resolve_goal_target_date,
)

INVITE_TTL_DAYS = 7
INVITE_MAX_USES = 12


class MemberAlreadyClaimedError(RuntimeError):
    """Raised when an invite join attempts to claim a member already joined on another device."""


@contextmanager
def _connect(db_path: Path) -> Iterator[sqlite3.Connection]:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), timeout=5.0)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA busy_timeout=5000;")
        conn.execute("PRAGMA foreign_keys=ON;")
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _parse_json_str_list(raw: object) -> list[str]:
    if not isinstance(raw, str) or not raw.strip():
        return []
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        return []
    if not isinstance(parsed, list):
        return []
    return [str(x) for x in parsed if isinstance(x, str)]


def _row_to_profile(row: sqlite3.Row) -> ProfileOut:
    kind = row["kind"] if row["kind"] in ("business", "student", "family") else "business"
    business_type = str(row["business_type"] or "")
    lang_mix = str(row["language_mix"] or "te-en")
    spec = get_language_spec(lang_mix)
    tts_lang = str(row["tts_language_code"] or spec.tts_language_code)
    briefing_kind = row["briefing_kind"] or infer_briefing_kind(kind, business_type)
    return ProfileOut(
        id=str(row["id"]),
        name=str(row["name"]),
        kind=kind,
        owner_name=str(row["owner_name"] or ""),
        business_name=str(row["business_name"] or ""),
        business_type=business_type,
        language_mix=spec.language_mix,
        script=row["script"] if row["script"] in ("native", "roman") else "native",
        language_code=tts_lang,
        tts_language_code=tts_lang,
        tts_speaker=str(row["tts_speaker"]) if row["tts_speaker"] is not None else None,
        briefing_kind=briefing_kind,
        briefing_topics=_parse_json_str_list(row["briefing_topics"]),
        vocabulary=_parse_json_str_list(row["vocabulary"]),
        watch_items=_parse_json_str_list(row["watch_items"]),
        briefing_time=str(row["briefing_time"]) if row["briefing_time"] is not None else None,
    )


def _row_to_task(
    row: sqlite3.Row,
    reference_now: datetime | None = None,
    *,
    next_occurrence_id: int | None = None,
) -> TaskOut:
    when = row["when_bucket"]
    done = bool(row["done"])
    created_at = str(row["created_at"])
    reminder_at = str(row["reminder_at"]) if row["reminder_at"] is not None else None
    profile_id = str(row["profile_id"]) if row["profile_id"] is not None else DEFAULT_PROFILE_ID
    row_keys = set(row.keys())
    assignee_id = (
        int(row["assignee_member_id"])
        if "assignee_member_id" in row_keys and row["assignee_member_id"] is not None
        else None
    )
    assigned_by_id = (
        int(row["assigned_by_member_id"])
        if "assigned_by_member_id" in row_keys and row["assigned_by_member_id"] is not None
        else None
    )
    completed_by_id = (
        int(row["completed_by_member_id"])
        if "completed_by_member_id" in row_keys and row["completed_by_member_id"] is not None
        else None
    )
    raw_rec = str(row["recurrence"] or "none") if "recurrence" in row_keys else "none"
    recurrence: RecurrenceType = (
        raw_rec if raw_rec in ("none", "daily", "weekly", "monthly") else "none"  # type: ignore[assignment]
    )
    return TaskOut(
        id=int(row["id"]),
        title=str(row["title"]),
        when=when,
        due_hint=str(row["due_hint"]),
        priority=row["priority"],
        done=done,
        created_at=created_at,
        profile_id=profile_id,
        reminder_at=reminder_at,
        overdue=is_task_overdue(
            when=when,
            done=done,
            created_at=created_at,
            reminder_at=reminder_at,
            reference_now=reference_now,
        ),
        assignee_member_id=assignee_id,
        assigned_by_member_id=assigned_by_id,
        completed_by_member_id=completed_by_id,
        recurrence=recurrence,
        next_occurrence_id=next_occurrence_id,
    )


def _row_to_member(row: sqlite3.Row) -> FamilyMemberOut:
    raw_lang = str(row["language_mix"]) if row["language_mix"] is not None else None
    resolved_lang = get_language_spec(raw_lang).language_mix if raw_lang else None
    row_keys = set(row.keys())
    claimed_at = (
        str(row["claimed_at"])
        if "claimed_at" in row_keys and row["claimed_at"] is not None
        else None
    )
    return FamilyMemberOut(
        id=int(row["id"]),
        profile_id=str(row["profile_id"]),
        name=str(row["name"]),
        role=row["role"],
        language_mix=resolved_lang,
        created_at=str(row["created_at"]),
        claimed=claimed_at is not None,
        claimed_at=claimed_at,
    )


def _row_to_grocery(row: sqlite3.Row) -> GroceryItemOut:
    return GroceryItemOut(
        id=int(row["id"]),
        profile_id=str(row["profile_id"]),
        name=str(row["name"]),
        quantity_text=str(row["quantity_text"]) if row["quantity_text"] is not None else None,
        added_by_member_id=(
            int(row["added_by_member_id"]) if row["added_by_member_id"] is not None else None
        ),
        done=bool(row["done"]),
        created_at=str(row["created_at"]),
    )


def _row_to_notification(row: sqlite3.Row) -> MemberNotificationOut:
    return MemberNotificationOut(
        id=int(row["id"]),
        profile_id=str(row["profile_id"]),
        member_id=int(row["member_id"]),
        task_id=int(row["task_id"]) if row["task_id"] is not None else None,
        kind=row["kind"],
        message=str(row["message"]),
        created_at=str(row["created_at"]),
        read_at=str(row["read_at"]) if row["read_at"] is not None else None,
    )


def _row_to_ledger(row: sqlite3.Row) -> LedgerEntryOut:
    return LedgerEntryOut(
        id=int(row["id"]),
        profile_id=str(row["profile_id"]),
        kind=row["kind"],
        amount_inr=int(row["amount_inr"]),
        party_name=str(row["party_name"]) if row["party_name"] is not None else None,
        note=str(row["note"] or ""),
        created_at=str(row["created_at"]),
    )


def _row_to_goal(row: sqlite3.Row, reference_now: datetime | None = None) -> GoalOut:
    target_date = str(row["target_date"]) if row["target_date"] is not None else None
    raw_status = str(row["status"] or "active")
    status_val = raw_status if raw_status in ("active", "achieved", "dropped") else "active"
    return GoalOut(
        id=int(row["id"]),
        profile_id=str(row["profile_id"]),
        title=str(row["title"]),
        target_hint=str(row["target_hint"] or ""),
        target_date=target_date,
        days_left=compute_goal_days_left(target_date, reference_now=reference_now),
        status=status_val,  # type: ignore[arg-type]
        note=str(row["note"] or ""),
        created_at=str(row["created_at"]),
    )


def _create_profiles_table_sql(table_name: str = "profiles") -> str:
    return f"""
        CREATE TABLE IF NOT EXISTS {table_name} (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            language_code TEXT NOT NULL,
            briefing_kind TEXT NOT NULL CHECK (
                briefing_kind IN ('bullion', 'ai-news', 'topics', 'tasks-only')
            ),
            kind TEXT NOT NULL DEFAULT 'business' CHECK (
                kind IN ('business', 'student', 'family')
            ),
            owner_name TEXT NOT NULL DEFAULT '',
            business_name TEXT NOT NULL DEFAULT '',
            business_type TEXT NOT NULL DEFAULT '',
            language_mix TEXT NOT NULL DEFAULT 'te-en',
            script TEXT NOT NULL DEFAULT 'native' CHECK (script IN ('native', 'roman')),
            tts_language_code TEXT NOT NULL DEFAULT 'te-IN',
            tts_speaker TEXT,
            briefing_topics TEXT NOT NULL DEFAULT '[]',
            vocabulary TEXT NOT NULL DEFAULT '[]',
            watch_items TEXT NOT NULL DEFAULT '[]',
            briefing_time TEXT
        )
    """


def _migrate_profiles_table(conn: sqlite3.Connection) -> None:
    """Idempotently migrate Prompt 2 profiles table to Prompt 3 schema without losing rows."""
    row = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'profiles'"
    ).fetchone()
    if row is None:
        conn.execute(_create_profiles_table_sql("profiles"))
        return

    existing_sql = str(row["sql"] or "")
    existing_cols = {
        str(col["name"]) for col in conn.execute("PRAGMA table_info(profiles)").fetchall()
    }
    needs_rebuild = "'topics'" not in existing_sql or "kind" not in existing_cols
    if not needs_rebuild:
        return

    existing_rows = conn.execute("SELECT * FROM profiles").fetchall()
    conn.execute("PRAGMA foreign_keys=OFF;")
    try:
        conn.execute("DROP TABLE IF EXISTS profiles_v3_tmp")
        conn.execute(_create_profiles_table_sql("profiles_v3_tmp"))
        for old in existing_rows:
            pid = str(old["id"])
            name = str(old["name"])
            old_lang = str(old["language_code"] or "te-IN")
            old_bk = str(old["briefing_kind"] or "topics")

            old_dict = dict(old)
            if pid == "jewellery":
                kind = old_dict.get("kind") or "business"
                btype = old_dict.get("business_type") or "jewellery"
                bname = old_dict.get("business_name") or name
            elif pid == "student":
                kind = old_dict.get("kind") or "student"
                btype = old_dict.get("business_type") or ""
                bname = old_dict.get("business_name") or ""
            else:
                kind = old_dict.get("kind") or ("student" if old_bk == "ai-news" else "business")
                btype = old_dict.get("business_type") or (
                    "jewellery" if old_bk == "bullion" else ""
                )
                bname = old_dict.get("business_name") or ""

            pack = get_template_pack(kind, btype)
            topics = old_dict.get("briefing_topics") or json.dumps(
                list(pack.briefing_topics) if pack else []
            )
            vocab = old_dict.get("vocabulary") or json.dumps(list(pack.vocabulary) if pack else [])
            watch = old_dict.get("watch_items") or json.dumps(
                list(pack.watch_items) if pack else []
            )
            lang_mix = old_dict.get("language_mix") or "te-en"
            script = old_dict.get("script") or "native"
            tts_lang = old_dict.get("tts_language_code") or old_lang
            valid_bk = (
                old_bk if old_bk in ("bullion", "ai-news", "topics", "tasks-only") else "topics"
            )
            conn.execute(
                """
                INSERT INTO profiles_v3_tmp (
                    id, name, language_code, briefing_kind, kind, owner_name,
                    business_name, business_type, language_mix, script,
                    tts_language_code, tts_speaker, briefing_topics, vocabulary,
                    watch_items, briefing_time
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    pid,
                    name,
                    tts_lang,
                    valid_bk,
                    kind,
                    old_dict.get("owner_name") or "",
                    bname,
                    btype,
                    lang_mix,
                    script,
                    tts_lang,
                    old_dict.get("tts_speaker"),
                    topics,
                    vocab,
                    watch,
                    old_dict.get("briefing_time"),
                ),
            )
        conn.execute("DROP TABLE profiles")
        conn.execute("ALTER TABLE profiles_v3_tmp RENAME TO profiles")
    finally:
        conn.execute("PRAGMA foreign_keys=ON;")


def _create_family_members_table_sql(table_name: str = "family_members") -> str:
    return f"""
        CREATE TABLE IF NOT EXISTS {table_name} (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            profile_id TEXT NOT NULL REFERENCES profiles(id),
            name TEXT NOT NULL,
            role TEXT NOT NULL DEFAULT 'other' CHECK (
                role IN (
                    'dad', 'mom', 'son', 'daughter',
                    'parent', 'child', 'spouse', 'sibling', 'other'
                )
            ),
            language_mix TEXT,
            created_at TEXT NOT NULL,
            claimed_at TEXT,
            claimed_device_hash TEXT
        )
    """


def _migrate_family_members_table(conn: sqlite3.Connection) -> None:
    """Idempotently expand family_members roles and claim-guard columns without losing rows."""
    row = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'family_members'"
    ).fetchone()
    if row is None:
        conn.execute(_create_family_members_table_sql("family_members"))
        return

    existing_sql = str(row["sql"] or "")
    existing_cols = {
        str(col["name"]) for col in conn.execute("PRAGMA table_info(family_members)").fetchall()
    }
    if "'dad'" not in existing_sql:
        existing_rows = conn.execute("SELECT * FROM family_members").fetchall()
        conn.execute("PRAGMA foreign_keys=OFF;")
        try:
            conn.execute("DROP TABLE IF EXISTS family_members_v8_tmp")
            conn.execute(_create_family_members_table_sql("family_members_v8_tmp"))
            for old in existing_rows:
                old_dict = dict(old)
                conn.execute(
                    """
                    INSERT INTO family_members_v8_tmp (
                        id, profile_id, name, role, language_mix, created_at,
                        claimed_at, claimed_device_hash
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        int(old_dict["id"]),
                        str(old_dict["profile_id"]),
                        str(old_dict["name"]),
                        str(old_dict["role"]),
                        old_dict.get("language_mix"),
                        str(old_dict["created_at"]),
                        old_dict.get("claimed_at"),
                        old_dict.get("claimed_device_hash"),
                    ),
                )
            conn.execute("DROP TABLE family_members")
            conn.execute("ALTER TABLE family_members_v8_tmp RENAME TO family_members")
        finally:
            conn.execute("PRAGMA foreign_keys=ON;")
        return

    if "claimed_at" not in existing_cols:
        conn.execute("ALTER TABLE family_members ADD COLUMN claimed_at TEXT")
    if "claimed_device_hash" not in existing_cols:
        conn.execute("ALTER TABLE family_members ADD COLUMN claimed_device_hash TEXT")


def _create_member_notifications_table_sql(table_name: str = "member_notifications") -> str:
    return f"""
        CREATE TABLE IF NOT EXISTS {table_name} (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            profile_id TEXT NOT NULL REFERENCES profiles(id),
            member_id INTEGER NOT NULL REFERENCES family_members(id),
            task_id INTEGER REFERENCES tasks(id) ON DELETE SET NULL,
            kind TEXT NOT NULL CHECK (
                kind IN ('assigned', 'reminder_due', 'completed', 'cant_do', 'claimed')
            ),
            message TEXT NOT NULL,
            created_at TEXT NOT NULL,
            read_at TEXT
        )
    """


def _migrate_member_notifications_table(conn: sqlite3.Connection) -> None:
    """Idempotently expand member_notifications kind CHECK constraint without losing rows."""
    row = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'member_notifications'"
    ).fetchone()
    if row is None:
        conn.execute(_create_member_notifications_table_sql("member_notifications"))
        return

    existing_sql = str(row["sql"] or "")
    if "'cant_do'" in existing_sql:
        return

    existing_rows = conn.execute(
        "SELECT id, profile_id, member_id, task_id, kind, message, created_at, read_at "
        "FROM member_notifications"
    ).fetchall()
    conn.execute("PRAGMA foreign_keys=OFF;")
    try:
        conn.execute("DROP TABLE IF EXISTS member_notifications_v9_tmp")
        conn.execute(_create_member_notifications_table_sql("member_notifications_v9_tmp"))
        for old in existing_rows:
            conn.execute(
                """
                INSERT INTO member_notifications_v9_tmp (
                    id, profile_id, member_id, task_id, kind, message, created_at, read_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    int(old["id"]),
                    str(old["profile_id"]),
                    int(old["member_id"]),
                    old["task_id"],
                    str(old["kind"]),
                    str(old["message"]),
                    str(old["created_at"]),
                    old["read_at"],
                ),
            )
        conn.execute("DROP TABLE member_notifications")
        conn.execute("ALTER TABLE member_notifications_v9_tmp RENAME TO member_notifications")
    finally:
        conn.execute("PRAGMA foreign_keys=ON;")


def init_db(db_path: Path) -> None:
    """Create tables and run idempotent migrations preserving existing tasks, profiles, & ledger.

    Fresh databases start with zero profiles so new users enter onboarding cleanly.
    """
    with _connect(db_path) as conn:
        _migrate_profiles_table(conn)
        _migrate_family_members_table(conn)

        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS tasks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                when_bucket TEXT NOT NULL CHECK (when_bucket IN ('today', 'tomorrow', 'later')),
                due_hint TEXT NOT NULL DEFAULT '',
                priority TEXT NOT NULL DEFAULT 'normal' CHECK (priority IN ('high', 'normal')),
                done INTEGER NOT NULL DEFAULT 0 CHECK (done IN (0, 1)),
                created_at TEXT NOT NULL,
                profile_id TEXT REFERENCES profiles(id),
                reminder_at TEXT,
                assignee_member_id INTEGER REFERENCES family_members(id),
                assigned_by_member_id INTEGER REFERENCES family_members(id),
                completed_by_member_id INTEGER REFERENCES family_members(id),
                recurrence TEXT NOT NULL DEFAULT 'none'
            )
            """
        )

        existing_cols = {
            str(row["name"]) for row in conn.execute("PRAGMA table_info(tasks)").fetchall()
        }
        if "profile_id" not in existing_cols:
            conn.execute("ALTER TABLE tasks ADD COLUMN profile_id TEXT REFERENCES profiles(id)")
        if "reminder_at" not in existing_cols:
            conn.execute("ALTER TABLE tasks ADD COLUMN reminder_at TEXT")
        if "assignee_member_id" not in existing_cols:
            conn.execute(
                "ALTER TABLE tasks ADD COLUMN assignee_member_id INTEGER "
                "REFERENCES family_members(id)"
            )
        if "assigned_by_member_id" not in existing_cols:
            conn.execute(
                "ALTER TABLE tasks ADD COLUMN assigned_by_member_id INTEGER "
                "REFERENCES family_members(id)"
            )
        if "completed_by_member_id" not in existing_cols:
            conn.execute(
                "ALTER TABLE tasks ADD COLUMN completed_by_member_id INTEGER "
                "REFERENCES family_members(id)"
            )
        if "recurrence" not in existing_cols:
            conn.execute("ALTER TABLE tasks ADD COLUMN recurrence TEXT NOT NULL DEFAULT 'none'")

        orphan_tasks = int(
            conn.execute("SELECT COUNT(*) FROM tasks WHERE profile_id IS NULL").fetchone()[0]
        )
        if orphan_tasks > 0:
            # Legacy Prompt 1 DB upgrade: attach pre-profile tasks to a valid profile row
            target_row = conn.execute(
                "SELECT id FROM profiles WHERE id = ? LIMIT 1",
                (DEFAULT_PROFILE_ID,),
            ).fetchone()
            if target_row is not None:
                backfill_id = str(target_row["id"])
            else:
                any_row = conn.execute("SELECT id FROM profiles ORDER BY id ASC LIMIT 1").fetchone()
                if any_row is not None:
                    backfill_id = str(any_row["id"])
                else:
                    student_pack = get_template_pack("student", "")
                    conn.execute(
                        """
                        INSERT INTO profiles (
                            id, name, language_code, briefing_kind, kind, owner_name,
                            business_name, business_type, language_mix, script,
                            tts_language_code, tts_speaker, briefing_topics, vocabulary,
                            watch_items, briefing_time
                        )
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            DEFAULT_PROFILE_ID,
                            "B.Tech Student",
                            "te-IN",
                            "ai-news",
                            "student",
                            "",
                            "",
                            "",
                            "te-en",
                            "native",
                            "te-IN",
                            None,
                            json.dumps(list(student_pack.briefing_topics) if student_pack else []),
                            json.dumps(list(student_pack.vocabulary) if student_pack else []),
                            json.dumps(list(student_pack.watch_items) if student_pack else []),
                            None,
                        ),
                    )
                    backfill_id = DEFAULT_PROFILE_ID
            conn.execute(
                "UPDATE tasks SET profile_id = ? WHERE profile_id IS NULL",
                (backfill_id,),
            )

        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS grocery_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                profile_id TEXT NOT NULL REFERENCES profiles(id),
                name TEXT NOT NULL,
                quantity_text TEXT,
                added_by_member_id INTEGER REFERENCES family_members(id),
                done INTEGER NOT NULL DEFAULT 0 CHECK (done IN (0, 1)),
                created_at TEXT NOT NULL
            )
            """
        )

        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS family_invites (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                profile_id TEXT NOT NULL REFERENCES profiles(id),
                token_hash TEXT NOT NULL UNIQUE,
                expires_at TEXT NOT NULL,
                revoked INTEGER NOT NULL DEFAULT 0 CHECK (revoked IN (0, 1)),
                max_uses INTEGER NOT NULL DEFAULT 12,
                uses_count INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL
            )
            """
        )

        _migrate_member_notifications_table(conn)

        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS briefing_cache (
                cache_key TEXT PRIMARY KEY,
                payload_json TEXT NOT NULL,
                fetched_at TEXT NOT NULL
            )
            """
        )

        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS translation_cache (
                cache_key TEXT PRIMARY KEY,
                translated_text TEXT NOT NULL,
                source_language_code TEXT NOT NULL,
                model_used TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
            """
        )

        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS ledger_entries (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                profile_id TEXT NOT NULL REFERENCES profiles(id),
                kind TEXT NOT NULL CHECK (
                    kind IN ('sale', 'expense', 'udhaar_given', 'udhaar_received')
                ),
                amount_inr INTEGER NOT NULL CHECK (amount_inr > 0 AND amount_inr <= 100000000),
                party_name TEXT,
                note TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL
            )
            """
        )

        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS goals (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                profile_id TEXT NOT NULL REFERENCES profiles(id),
                title TEXT NOT NULL,
                target_hint TEXT NOT NULL DEFAULT '',
                target_date TEXT,
                status TEXT NOT NULL DEFAULT 'active' CHECK (
                    status IN ('active', 'achieved', 'dropped')
                ),
                note TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL
            )
            """
        )


# ---- Profiles CRUD ----


def list_profiles(db_path: Path) -> list[ProfileOut]:
    """Return all spaces in deterministic order."""
    with _connect(db_path) as conn:
        rows = conn.execute(
            """
            SELECT *
            FROM profiles
            ORDER BY name ASC, id ASC
            """
        ).fetchall()
    return [_row_to_profile(row) for row in rows]


def get_profile(db_path: Path, profile_id: str) -> ProfileOut | None:
    """Look up a single profile by ID, or None if not found."""
    with _connect(db_path) as conn:
        row = conn.execute("SELECT * FROM profiles WHERE id = ?", (profile_id,)).fetchone()
    return _row_to_profile(row) if row is not None else None


def create_profile(db_path: Path, payload: ProfileCreateRequest) -> ProfileOut:
    """Create a new profile space, applying template pack defaults when lists are omitted."""
    slug = payload.id or derive_profile_slug(payload.business_name or payload.name)
    pack = get_template_pack(payload.kind, payload.business_type)

    topics = (
        payload.briefing_topics
        if payload.briefing_topics
        else (list(pack.briefing_topics) if pack else [])
    )
    vocab = payload.vocabulary if payload.vocabulary else (list(pack.vocabulary) if pack else [])
    watch = payload.watch_items if payload.watch_items else (list(pack.watch_items) if pack else [])
    spec = get_language_spec(payload.language_mix)
    briefing_kind = infer_briefing_kind(payload.kind, payload.business_type)

    with _connect(db_path) as conn:
        existing = conn.execute("SELECT 1 FROM profiles WHERE id = ?", (slug,)).fetchone()
        if existing is not None:
            if payload.id is not None:
                raise ValueError(f"Profile '{slug}' already exists.")
            # Auto-disambiguate generated slug
            for idx in range(2, 100):
                candidate = f"{slug[:36]}-{idx}"
                if (
                    conn.execute("SELECT 1 FROM profiles WHERE id = ?", (candidate,)).fetchone()
                    is None
                ):
                    slug = candidate
                    break

        conn.execute(
            """
            INSERT INTO profiles (
                id, name, language_code, briefing_kind, kind, owner_name,
                business_name, business_type, language_mix, script,
                tts_language_code, tts_speaker, briefing_topics, vocabulary,
                watch_items, briefing_time
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                slug,
                payload.name,
                spec.tts_language_code,
                briefing_kind,
                payload.kind,
                payload.owner_name,
                payload.business_name,
                payload.business_type,
                payload.language_mix,
                payload.script,
                spec.tts_language_code,
                payload.tts_speaker,
                json.dumps(topics, ensure_ascii=False),
                json.dumps(vocab, ensure_ascii=False),
                json.dumps(watch, ensure_ascii=False),
                payload.briefing_time,
            ),
        )
        row = conn.execute("SELECT * FROM profiles WHERE id = ?", (slug,)).fetchone()
    return _row_to_profile(row)


def update_profile(
    db_path: Path, profile_id: str, payload: ProfileUpdateRequest
) -> ProfileOut | None:
    """Update an existing profile space. Returns None if not found."""
    with _connect(db_path) as conn:
        row = conn.execute("SELECT * FROM profiles WHERE id = ?", (profile_id,)).fetchone()
        if row is None:
            return None
        current = _row_to_profile(row)

        fields = payload.model_fields_set
        name = payload.name if ("name" in fields and payload.name) else current.name
        kind = payload.kind if ("kind" in fields and payload.kind) else current.kind
        owner_name = (
            payload.owner_name
            if ("owner_name" in fields and payload.owner_name is not None)
            else current.owner_name
        )
        business_name = (
            payload.business_name
            if ("business_name" in fields and payload.business_name is not None)
            else current.business_name
        )
        business_type = (
            payload.business_type
            if ("business_type" in fields and payload.business_type is not None)
            else current.business_type
        )
        language_mix = (
            payload.language_mix
            if ("language_mix" in fields and payload.language_mix)
            else current.language_mix
        )
        script = payload.script if ("script" in fields and payload.script) else current.script
        tts_speaker = payload.tts_speaker if "tts_speaker" in fields else current.tts_speaker
        topics = (
            payload.briefing_topics
            if ("briefing_topics" in fields and payload.briefing_topics is not None)
            else current.briefing_topics
        )
        vocab = (
            payload.vocabulary
            if ("vocabulary" in fields and payload.vocabulary is not None)
            else current.vocabulary
        )
        watch = (
            payload.watch_items
            if ("watch_items" in fields and payload.watch_items is not None)
            else current.watch_items
        )
        briefing_time = (
            payload.briefing_time if "briefing_time" in fields else current.briefing_time
        )

        spec = get_language_spec(language_mix)
        briefing_kind = infer_briefing_kind(kind, business_type)

        conn.execute(
            """
            UPDATE profiles
            SET name = ?,
                language_code = ?,
                briefing_kind = ?,
                kind = ?,
                owner_name = ?,
                business_name = ?,
                business_type = ?,
                language_mix = ?,
                script = ?,
                tts_language_code = ?,
                tts_speaker = ?,
                briefing_topics = ?,
                vocabulary = ?,
                watch_items = ?,
                briefing_time = ?
            WHERE id = ?
            """,
            (
                name,
                spec.tts_language_code,
                briefing_kind,
                kind,
                owner_name,
                business_name,
                business_type,
                language_mix,
                script,
                spec.tts_language_code,
                tts_speaker,
                json.dumps(topics, ensure_ascii=False),
                json.dumps(vocab, ensure_ascii=False),
                json.dumps(watch, ensure_ascii=False),
                briefing_time,
                profile_id,
            ),
        )
        updated_row = conn.execute("SELECT * FROM profiles WHERE id = ?", (profile_id,)).fetchone()
    return _row_to_profile(updated_row) if updated_row is not None else None


def delete_profile(db_path: Path, profile_id: str, *, force: bool = False) -> str:
    """Delete a profile space.

    Returns one of: 'deleted', 'not_found', 'last_profile', 'has_data'.
    """
    with _connect(db_path) as conn:
        exists = conn.execute("SELECT 1 FROM profiles WHERE id = ?", (profile_id,)).fetchone()
        if exists is None:
            return "not_found"

        total_profiles = int(conn.execute("SELECT COUNT(*) FROM profiles").fetchone()[0])
        if total_profiles <= 1:
            return "last_profile"

        task_count = int(
            conn.execute(
                "SELECT COUNT(*) FROM tasks WHERE profile_id = ?", (profile_id,)
            ).fetchone()[0]
        )
        ledger_count = int(
            conn.execute(
                "SELECT COUNT(*) FROM ledger_entries WHERE profile_id = ?", (profile_id,)
            ).fetchone()[0]
        )
        member_count = int(
            conn.execute(
                "SELECT COUNT(*) FROM family_members WHERE profile_id = ?", (profile_id,)
            ).fetchone()[0]
        )
        grocery_count = int(
            conn.execute(
                "SELECT COUNT(*) FROM grocery_items WHERE profile_id = ?", (profile_id,)
            ).fetchone()[0]
        )
        goal_count = int(
            conn.execute(
                "SELECT COUNT(*) FROM goals WHERE profile_id = ?", (profile_id,)
            ).fetchone()[0]
        )
        if (
            task_count > 0
            or ledger_count > 0
            or member_count > 0
            or grocery_count > 0
            or goal_count > 0
        ) and (not force):
            return "has_data"

        if force:
            conn.execute("DELETE FROM member_notifications WHERE profile_id = ?", (profile_id,))
            conn.execute("DELETE FROM family_invites WHERE profile_id = ?", (profile_id,))
            conn.execute("DELETE FROM grocery_items WHERE profile_id = ?", (profile_id,))
            conn.execute("DELETE FROM tasks WHERE profile_id = ?", (profile_id,))
            conn.execute("DELETE FROM family_members WHERE profile_id = ?", (profile_id,))
            conn.execute("DELETE FROM ledger_entries WHERE profile_id = ?", (profile_id,))
            conn.execute("DELETE FROM goals WHERE profile_id = ?", (profile_id,))
        else:
            conn.execute("DELETE FROM family_invites WHERE profile_id = ?", (profile_id,))

        conn.execute("DELETE FROM profiles WHERE id = ?", (profile_id,))
    return "deleted"


# ---- Tasks CRUD ----


def list_tasks(
    db_path: Path,
    profile_id: str | None = None,
    reference_now: datetime | None = None,
    assignee_member_id: int | None = None,
) -> list[TaskOut]:
    """Return tasks (optionally scoped to profile_id and/or assignee), overdue open items first."""
    with _connect(db_path) as conn:
        if profile_id is not None and assignee_member_id is not None:
            rows = conn.execute(
                """
                SELECT id, title, when_bucket, due_hint, priority, done, created_at,
                       profile_id, reminder_at, assignee_member_id, assigned_by_member_id,
                       completed_by_member_id, recurrence
                FROM tasks
                WHERE profile_id = ? AND assignee_member_id = ?
                ORDER BY
                    done ASC,
                    CASE priority WHEN 'high' THEN 0 ELSE 1 END ASC,
                    id DESC
                """,
                (profile_id, assignee_member_id),
            ).fetchall()
        elif profile_id is not None:
            rows = conn.execute(
                """
                SELECT id, title, when_bucket, due_hint, priority, done, created_at,
                       profile_id, reminder_at, assignee_member_id, assigned_by_member_id,
                       completed_by_member_id, recurrence
                FROM tasks
                WHERE profile_id = ?
                ORDER BY
                    done ASC,
                    CASE priority WHEN 'high' THEN 0 ELSE 1 END ASC,
                    id DESC
                """,
                (profile_id,),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT id, title, when_bucket, due_hint, priority, done, created_at,
                       profile_id, reminder_at, assignee_member_id, assigned_by_member_id,
                       completed_by_member_id, recurrence
                FROM tasks
                ORDER BY
                    done ASC,
                    CASE priority WHEN 'high' THEN 0 ELSE 1 END ASC,
                    id DESC
                """
            ).fetchall()

    tasks = [_row_to_task(row, reference_now=reference_now) for row in rows]
    tasks.sort(
        key=lambda t: (
            1 if t.done else 0,
            0 if t.overdue else 1,
            0 if t.priority == "high" else 1,
            -t.id,
        )
    )
    return tasks


def insert_tasks(
    db_path: Path,
    tasks: Sequence[ExtractedTask],
    profile_id: str = DEFAULT_PROFILE_ID,
    reference_now: datetime | None = None,
) -> list[TaskOut]:
    """Insert extracted tasks in a single transaction and return persisted records."""
    now_iso = (reference_now or datetime.now(UTC)).astimezone(UTC).isoformat()
    created: list[TaskOut] = []
    with _connect(db_path) as conn:
        for task in tasks:
            cursor = conn.execute(
                """
                INSERT INTO tasks (
                    title, when_bucket, due_hint, priority, done, created_at,
                    profile_id, reminder_at, assignee_member_id, assigned_by_member_id,
                    recurrence
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    task.title,
                    task.when,
                    task.due_hint,
                    task.priority,
                    0,
                    now_iso,
                    profile_id,
                    task.reminder_at,
                    task.assignee_member_id,
                    task.assigned_by_member_id,
                    task.recurrence,
                ),
            )
            task_id = int(cursor.lastrowid or 0)
            created.append(
                TaskOut(
                    id=task_id,
                    title=task.title,
                    when=task.when,
                    due_hint=task.due_hint,
                    priority=task.priority,
                    done=False,
                    created_at=now_iso,
                    profile_id=profile_id,
                    reminder_at=task.reminder_at,
                    overdue=is_task_overdue(
                        when=task.when,
                        done=False,
                        created_at=now_iso,
                        reminder_at=task.reminder_at,
                        reference_now=reference_now,
                    ),
                    assignee_member_id=task.assignee_member_id,
                    assigned_by_member_id=task.assigned_by_member_id,
                    completed_by_member_id=None,
                    recurrence=task.recurrence,
                )
            )
    return created


def update_task(
    db_path: Path,
    task_id: int,
    *,
    update_done: bool = False,
    done: bool = False,
    update_reminder: bool = False,
    reminder_at: str | None = None,
    update_assignee: bool = False,
    assignee_member_id: int | None = None,
    completed_by_member_id: int | None = None,
    update_recurrence: bool = False,
    recurrence: RecurrenceType = "none",
    reference_now: datetime | None = None,
) -> TaskOut | None:
    """Update task fields, spawn next recurring occurrence on completion, and notify assigner."""
    if not (update_done or update_reminder or update_assignee or update_recurrence):
        return None

    now_iso = (reference_now or datetime.now(UTC)).astimezone(UTC).isoformat()
    next_occurrence_id: int | None = None

    with _connect(db_path) as conn:
        existing = conn.execute(
            """
            SELECT id, title, when_bucket, due_hint, priority, done, created_at,
                   profile_id, reminder_at, assignee_member_id, assigned_by_member_id,
                   completed_by_member_id, recurrence
            FROM tasks
            WHERE id = ?
            """,
            (task_id,),
        ).fetchone()
        if existing is None:
            return None

        old_done = bool(existing["done"])
        old_assignee = (
            int(existing["assignee_member_id"])
            if existing["assignee_member_id"] is not None
            else None
        )
        assigned_by_id = (
            int(existing["assigned_by_member_id"])
            if existing["assigned_by_member_id"] is not None
            else None
        )
        profile_id = str(existing["profile_id"] or DEFAULT_PROFILE_ID)

        new_done = done if update_done else old_done
        new_reminder = reminder_at if update_reminder else existing["reminder_at"]
        new_assignee = assignee_member_id if update_assignee else old_assignee
        new_recurrence: RecurrenceType = (
            recurrence
            if update_recurrence
            else (
                str(existing["recurrence"])
                if existing["recurrence"] in ("none", "daily", "weekly", "monthly")
                else "none"
            )  # type: ignore[assignment]
        )

        # Validate new assignee belongs to the same profile if specified
        if update_assignee and new_assignee is not None:
            member_check = conn.execute(
                "SELECT 1 FROM family_members WHERE id = ? AND profile_id = ?",
                (new_assignee, profile_id),
            ).fetchone()
            if member_check is None:
                raise ValueError("Assignee member not found in this space.")

        new_completed_by: int | None = existing["completed_by_member_id"]
        if update_done:
            if new_done:
                if completed_by_member_id is not None:
                    comp_check = conn.execute(
                        "SELECT 1 FROM family_members WHERE id = ? AND profile_id = ?",
                        (completed_by_member_id, profile_id),
                    ).fetchone()
                    new_completed_by = completed_by_member_id if comp_check is not None else None
                else:
                    new_completed_by = old_assignee
            else:
                new_completed_by = None

        conn.execute(
            """
            UPDATE tasks
            SET done = ?,
                reminder_at = ?,
                assignee_member_id = ?,
                completed_by_member_id = ?,
                recurrence = ?
            WHERE id = ?
            """,
            (
                1 if new_done else 0,
                new_reminder,
                new_assignee,
                new_completed_by,
                new_recurrence,
                task_id,
            ),
        )

        # Reassignment notification for new assignee
        if update_assignee and new_assignee is not None and new_assignee != old_assignee:
            conn.execute(
                """
                INSERT INTO member_notifications (
                    profile_id, member_id, task_id, kind, message, created_at, read_at
                )
                VALUES (?, ?, ?, 'assigned', ?, ?, NULL)
                """,
                (
                    profile_id,
                    new_assignee,
                    task_id,
                    f"Assigned to you: {existing['title']}"[:200],
                    now_iso,
                ),
            )

        # Transition from open -> done: notify assigner + create next occurrence if recurring
        if update_done and (not old_done) and new_done:
            if assigned_by_id is not None and assigned_by_id != new_completed_by:
                completer_name = "A family member"
                if new_completed_by is not None:
                    comp_row = conn.execute(
                        "SELECT name FROM family_members WHERE id = ? AND profile_id = ?",
                        (new_completed_by, profile_id),
                    ).fetchone()
                    if comp_row is not None:
                        completer_name = str(comp_row["name"])
                conn.execute(
                    """
                    INSERT INTO member_notifications (
                        profile_id, member_id, task_id, kind, message, created_at, read_at
                    )
                    VALUES (?, ?, ?, 'completed', ?, ?, NULL)
                    """,
                    (
                        profile_id,
                        assigned_by_id,
                        task_id,
                        f"{completer_name} completed: {existing['title']}"[:200],
                        now_iso,
                    ),
                )

            if new_recurrence != "none":
                next_rem, next_when, next_hint = compute_next_occurrence(
                    reminder_at=str(new_reminder) if new_reminder is not None else None,
                    recurrence=new_recurrence,
                    reference_now=reference_now,
                )
                next_cursor = conn.execute(
                    """
                    INSERT INTO tasks (
                        title, when_bucket, due_hint, priority, done, created_at,
                        profile_id, reminder_at, assignee_member_id, assigned_by_member_id,
                        recurrence
                    )
                    VALUES (?, ?, ?, ?, 0, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        str(existing["title"]),
                        next_when,
                        next_hint,
                        str(existing["priority"]),
                        now_iso,
                        profile_id,
                        next_rem,
                        new_assignee,
                        assigned_by_id,
                        new_recurrence,
                    ),
                )
                next_occurrence_id = int(next_cursor.lastrowid or 0)

        row = conn.execute(
            """
            SELECT id, title, when_bucket, due_hint, priority, done, created_at,
                   profile_id, reminder_at, assignee_member_id, assigned_by_member_id,
                   completed_by_member_id, recurrence
            FROM tasks
            WHERE id = ?
            """,
            (task_id,),
        ).fetchone()
    return (
        _row_to_task(row, reference_now=reference_now, next_occurrence_id=next_occurrence_id)
        if row is not None
        else None
    )


def update_task_done(
    db_path: Path,
    task_id: int,
    done: bool,
    reference_now: datetime | None = None,
) -> TaskOut | None:
    """Backwards-compatible helper to toggle a task's completion status."""
    return update_task(
        db_path,
        task_id,
        update_done=True,
        done=done,
        reference_now=reference_now,
    )


def delete_task(db_path: Path, task_id: int) -> bool:
    """Delete a task by ID. Returns True if a row was deleted."""
    with _connect(db_path) as conn:
        cursor = conn.execute("DELETE FROM tasks WHERE id = ?", (task_id,))
        return cursor.rowcount > 0


def mark_task_cant_do(
    db_path: Path,
    *,
    profile_id: str,
    task_id: int,
    actor_member_id: int,
    reference_now: datetime | None = None,
) -> TaskOut | None:
    """Unassign a task when the assignee clicks 'Can't do' and notify the assigner."""
    now_iso = (reference_now or datetime.now(UTC)).astimezone(UTC).isoformat()
    with _connect(db_path) as conn:
        existing = conn.execute(
            """
            SELECT id, title, when_bucket, due_hint, priority, done, created_at,
                   profile_id, reminder_at, assignee_member_id, assigned_by_member_id,
                   completed_by_member_id, recurrence
            FROM tasks
            WHERE id = ? AND profile_id = ?
            """,
            (task_id, profile_id),
        ).fetchone()
        if existing is None:
            return None
        if bool(existing["done"]):
            raise ValueError("Task is already completed.")
        if existing["assignee_member_id"] != actor_member_id:
            raise ValueError("Only the assigned member can mark this task as can't do.")

        actor_row = conn.execute(
            "SELECT name FROM family_members WHERE id = ? AND profile_id = ?",
            (actor_member_id, profile_id),
        ).fetchone()
        if actor_row is None:
            raise ValueError("Family member not found in this space.")
        actor_name = str(actor_row["name"])

        conn.execute(
            "UPDATE tasks SET assignee_member_id = NULL WHERE id = ? AND profile_id = ?",
            (task_id, profile_id),
        )

        assigned_by_id = (
            int(existing["assigned_by_member_id"])
            if existing["assigned_by_member_id"] is not None
            else None
        )
        if assigned_by_id is not None and assigned_by_id != actor_member_id:
            msg = f"{actor_name} can't do: {existing['title']} — now unassigned"[:200]
            conn.execute(
                """
                INSERT INTO member_notifications (
                    profile_id, member_id, task_id, kind, message, created_at, read_at
                )
                VALUES (?, ?, ?, 'cant_do', ?, ?, NULL)
                """,
                (profile_id, assigned_by_id, task_id, msg, now_iso),
            )

        updated = conn.execute(
            """
            SELECT id, title, when_bucket, due_hint, priority, done, created_at,
                   profile_id, reminder_at, assignee_member_id, assigned_by_member_id,
                   completed_by_member_id, recurrence
            FROM tasks
            WHERE id = ?
            """,
            (task_id,),
        ).fetchone()
    return _row_to_task(updated, reference_now=reference_now) if updated is not None else None


def claim_unassigned_task(
    db_path: Path,
    *,
    profile_id: str,
    task_id: int,
    actor_member_id: int,
    reference_now: datetime | None = None,
) -> TaskOut | None:
    """Claim an open unassigned family task for actor_member_id ('I'll do it')."""
    now_iso = (reference_now or datetime.now(UTC)).astimezone(UTC).isoformat()
    with _connect(db_path) as conn:
        existing = conn.execute(
            """
            SELECT id, title, when_bucket, due_hint, priority, done, created_at,
                   profile_id, reminder_at, assignee_member_id, assigned_by_member_id,
                   completed_by_member_id, recurrence
            FROM tasks
            WHERE id = ? AND profile_id = ?
            """,
            (task_id, profile_id),
        ).fetchone()
        if existing is None:
            return None
        if bool(existing["done"]):
            raise ValueError("Task is already completed.")
        if existing["assignee_member_id"] is not None:
            raise ValueError("This task is already assigned to a family member.")

        actor_row = conn.execute(
            "SELECT name FROM family_members WHERE id = ? AND profile_id = ?",
            (actor_member_id, profile_id),
        ).fetchone()
        if actor_row is None:
            raise ValueError("Family member not found in this space.")
        actor_name = str(actor_row["name"])

        conn.execute(
            "UPDATE tasks SET assignee_member_id = ? WHERE id = ? AND profile_id = ?",
            (actor_member_id, task_id, profile_id),
        )

        assigned_by_id = (
            int(existing["assigned_by_member_id"])
            if existing["assigned_by_member_id"] is not None
            else None
        )
        if assigned_by_id is not None and assigned_by_id != actor_member_id:
            msg = f"{actor_name} took: {existing['title']}"[:200]
            conn.execute(
                """
                INSERT INTO member_notifications (
                    profile_id, member_id, task_id, kind, message, created_at, read_at
                )
                VALUES (?, ?, ?, 'claimed', ?, ?, NULL)
                """,
                (profile_id, assigned_by_id, task_id, msg, now_iso),
            )

        updated = conn.execute(
            """
            SELECT id, title, when_bucket, due_hint, priority, done, created_at,
                   profile_id, reminder_at, assignee_member_id, assigned_by_member_id,
                   completed_by_member_id, recurrence
            FROM tasks
            WHERE id = ?
            """,
            (task_id,),
        ).fetchone()
    return _row_to_task(updated, reference_now=reference_now) if updated is not None else None


# ---- Ledger (Khata) CRUD & Summary ----


def list_ledger_entries(db_path: Path, profile_id: str) -> list[LedgerEntryOut]:
    """List khata ledger entries strictly scoped to profile_id, newest first."""
    with _connect(db_path) as conn:
        rows = conn.execute(
            """
            SELECT id, profile_id, kind, amount_inr, party_name, note, created_at
            FROM ledger_entries
            WHERE profile_id = ?
            ORDER BY id DESC
            """,
            (profile_id,),
        ).fetchall()
    return [_row_to_ledger(row) for row in rows]


def insert_ledger_entries(
    db_path: Path,
    entries: Sequence[ExtractedLedgerEntry],
    profile_id: str,
    reference_now: datetime | None = None,
) -> list[LedgerEntryOut]:
    """Insert validated khata ledger entries with IST timestamp."""
    now_ist_iso = now_ist(reference_now).isoformat(timespec="seconds")
    created: list[LedgerEntryOut] = []
    with _connect(db_path) as conn:
        for entry in entries:
            if entry.amount_inr is None or entry.amount_inr <= 0:
                continue
            cursor = conn.execute(
                """
                INSERT INTO ledger_entries (
                    profile_id, kind, amount_inr, party_name, note, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    profile_id,
                    entry.kind,
                    int(entry.amount_inr),
                    entry.party_name,
                    entry.note,
                    now_ist_iso,
                ),
            )
            entry_id = int(cursor.lastrowid or 0)
            created.append(
                LedgerEntryOut(
                    id=entry_id,
                    profile_id=profile_id,
                    kind=entry.kind,
                    amount_inr=int(entry.amount_inr),
                    party_name=entry.party_name,
                    note=entry.note,
                    created_at=now_ist_iso,
                )
            )
    return created


def delete_ledger_entry(db_path: Path, entry_id: int) -> bool:
    """Delete a khata ledger entry by ID."""
    with _connect(db_path) as conn:
        cursor = conn.execute("DELETE FROM ledger_entries WHERE id = ?", (entry_id,))
        return cursor.rowcount > 0


def delete_ledger_entries_for_profile(
    db_path: Path,
    profile_id: str,
    entry_ids: Sequence[int],
) -> list[int]:
    """Delete specific khata ledger entries strictly scoped to profile_id (for undo)."""
    deleted_ids: list[int] = []
    seen: set[int] = set()
    with _connect(db_path) as conn:
        for raw_id in entry_ids:
            entry_id = int(raw_id)
            if entry_id <= 0 or entry_id in seen:
                continue
            seen.add(entry_id)
            cursor = conn.execute(
                "DELETE FROM ledger_entries WHERE id = ? AND profile_id = ?",
                (entry_id, profile_id),
            )
            if cursor.rowcount > 0:
                deleted_ids.append(entry_id)
    return deleted_ids


def compute_ledger_summary(
    entries: Sequence[LedgerEntryOut],
    reference_now: datetime | None = None,
) -> LedgerSummary:
    """Compute deterministic today/yesterday sales, today expenses, and per-party udhaar."""
    today_date = now_ist(reference_now).date()
    yesterday_date = today_date - timedelta(days=1)

    today_sales = 0
    yesterday_sales = 0
    today_expenses = 0
    party_totals: dict[str, int] = {}
    party_labels: dict[str, str] = {}

    for entry in entries:
        try:
            entry_date = parse_iso_ist(entry.created_at).date()
        except ValueError:
            entry_date = today_date

        if entry.kind == "sale":
            if entry_date == today_date:
                today_sales += entry.amount_inr
            elif entry_date == yesterday_date:
                yesterday_sales += entry.amount_inr
        elif entry.kind == "expense":
            if entry_date == today_date:
                today_expenses += entry.amount_inr
        elif entry.kind in ("udhaar_given", "udhaar_received"):
            display_name = (entry.party_name or "Unnamed customer").strip()
            key = display_name.lower()
            party_labels.setdefault(key, display_name)
            delta = entry.amount_inr if entry.kind == "udhaar_given" else -entry.amount_inr
            party_totals[key] = party_totals.get(key, 0) + delta

    outstanding_parties = [
        PartyBalance(party_name=party_labels[k], outstanding_inr=amt)
        for k, amt in party_totals.items()
        if amt > 0
    ]
    outstanding_parties.sort(key=lambda p: (-p.outstanding_inr, p.party_name.lower()))
    total_udhaar = sum(p.outstanding_inr for p in outstanding_parties)

    return LedgerSummary(
        today_sales_inr=today_sales,
        yesterday_sales_inr=yesterday_sales,
        today_expenses_inr=today_expenses,
        total_udhaar_outstanding_inr=total_udhaar,
        udhaar_by_party=outstanding_parties,
    )


# ---- Briefing Cache ----


def get_briefing_cache(db_path: Path, cache_key: str) -> tuple[dict[str, Any], str] | None:
    """Fetch cached briefing payload JSON and fetched_at ISO string, or None."""
    with _connect(db_path) as conn:
        row = conn.execute(
            "SELECT payload_json, fetched_at FROM briefing_cache WHERE cache_key = ?",
            (cache_key,),
        ).fetchone()
    if row is None:
        return None
    try:
        payload = json.loads(str(row["payload_json"]))
    except json.JSONDecodeError:
        return None
    if not isinstance(payload, dict):
        return None
    return payload, str(row["fetched_at"])


def set_briefing_cache(
    db_path: Path,
    cache_key: str,
    payload: dict[str, Any],
    fetched_at: str,
) -> None:
    """Upsert a cached briefing payload in SQLite."""
    payload_json = json.dumps(payload, ensure_ascii=False)
    with _connect(db_path) as conn:
        conn.execute(
            """
            INSERT INTO briefing_cache (cache_key, payload_json, fetched_at)
            VALUES (?, ?, ?)
            ON CONFLICT(cache_key) DO UPDATE SET
                payload_json = excluded.payload_json,
                fetched_at = excluded.fetched_at
            """,
            (cache_key, payload_json, fetched_at),
        )


# ---- Translation Cache ----


def get_translation_cache(db_path: Path, cache_key: str) -> tuple[str, str, str] | None:
    """Fetch cached (translated_text, source_language_code, model_used), or None."""
    with _connect(db_path) as conn:
        row = conn.execute(
            """
            SELECT translated_text, source_language_code, model_used
            FROM translation_cache
            WHERE cache_key = ?
            """,
            (cache_key,),
        ).fetchone()
    if row is None:
        return None
    return (
        str(row["translated_text"]),
        str(row["source_language_code"]),
        str(row["model_used"]),
    )


def set_translation_cache(
    db_path: Path,
    cache_key: str,
    *,
    translated_text: str,
    source_language_code: str,
    model_used: str,
) -> None:
    """Upsert a cached translation entry in SQLite."""
    created_at = datetime.now(UTC).isoformat()
    with _connect(db_path) as conn:
        conn.execute(
            """
            INSERT INTO translation_cache (
                cache_key, translated_text, source_language_code, model_used, created_at
            )
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(cache_key) DO UPDATE SET
                translated_text = excluded.translated_text,
                source_language_code = excluded.source_language_code,
                model_used = excluded.model_used,
                created_at = excluded.created_at
            """,
            (cache_key, translated_text, source_language_code, model_used, created_at),
        )


# ---- Family Members CRUD ----


def list_family_members(db_path: Path, profile_id: str) -> list[FamilyMemberOut]:
    """List family members strictly scoped to profile_id."""
    with _connect(db_path) as conn:
        rows = conn.execute(
            """
            SELECT id, profile_id, name, role, language_mix, created_at, claimed_at
            FROM family_members
            WHERE profile_id = ?
            ORDER BY id ASC
            """,
            (profile_id,),
        ).fetchall()
    return [_row_to_member(row) for row in rows]


def get_family_member(db_path: Path, profile_id: str, member_id: int) -> FamilyMemberOut | None:
    """Look up a family member strictly within profile_id."""
    with _connect(db_path) as conn:
        row = conn.execute(
            """
            SELECT id, profile_id, name, role, language_mix, created_at, claimed_at
            FROM family_members
            WHERE id = ? AND profile_id = ?
            """,
            (member_id, profile_id),
        ).fetchone()
    return _row_to_member(row) if row is not None else None


def create_family_member(db_path: Path, payload: FamilyMemberCreateRequest) -> FamilyMemberOut:
    """Create a family member (max 12 per family space)."""
    now_iso = datetime.now(UTC).isoformat()
    with _connect(db_path) as conn:
        count = int(
            conn.execute(
                "SELECT COUNT(*) FROM family_members WHERE profile_id = ?",
                (payload.profile_id,),
            ).fetchone()[0]
        )
        if count >= MAX_FAMILY_MEMBERS:
            raise ValueError(f"Maximum of {MAX_FAMILY_MEMBERS} family members reached.")

        cursor = conn.execute(
            """
            INSERT INTO family_members (profile_id, name, role, language_mix, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                payload.profile_id,
                payload.name,
                payload.role,
                payload.language_mix,
                now_iso,
            ),
        )
        member_id = int(cursor.lastrowid or 0)
        row = conn.execute(
            """
            SELECT id, profile_id, name, role, language_mix, created_at, claimed_at
            FROM family_members
            WHERE id = ?
            """,
            (member_id,),
        ).fetchone()
    return _row_to_member(row)


def update_family_member(
    db_path: Path,
    profile_id: str,
    member_id: int,
    payload: FamilyMemberUpdateRequest,
) -> FamilyMemberOut | None:
    """Update a family member strictly scoped to profile_id."""
    with _connect(db_path) as conn:
        row = conn.execute(
            """
            SELECT id, profile_id, name, role, language_mix, created_at, claimed_at
            FROM family_members
            WHERE id = ? AND profile_id = ?
            """,
            (member_id, profile_id),
        ).fetchone()
        if row is None:
            return None

        fields = payload.model_fields_set
        name = payload.name if ("name" in fields and payload.name) else str(row["name"])
        role = payload.role if ("role" in fields and payload.role) else str(row["role"])
        lang_mix = payload.language_mix if "language_mix" in fields else row["language_mix"]

        conn.execute(
            """
            UPDATE family_members
            SET name = ?, role = ?, language_mix = ?
            WHERE id = ? AND profile_id = ?
            """,
            (name, role, lang_mix, member_id, profile_id),
        )
        updated = conn.execute(
            """
            SELECT id, profile_id, name, role, language_mix, created_at, claimed_at
            FROM family_members
            WHERE id = ? AND profile_id = ?
            """,
            (member_id, profile_id),
        ).fetchone()
    return _row_to_member(updated) if updated is not None else None


def reset_family_member_claim(
    db_path: Path, profile_id: str, member_id: int
) -> FamilyMemberOut | None:
    """Clear claimed_at and claimed_device_hash so another device can join as this member."""
    with _connect(db_path) as conn:
        cursor = conn.execute(
            """
            UPDATE family_members
            SET claimed_at = NULL, claimed_device_hash = NULL
            WHERE id = ? AND profile_id = ?
            """,
            (member_id, profile_id),
        )
        if cursor.rowcount == 0:
            return None
        row = conn.execute(
            """
            SELECT id, profile_id, name, role, language_mix, created_at, claimed_at
            FROM family_members
            WHERE id = ? AND profile_id = ?
            """,
            (member_id, profile_id),
        ).fetchone()
    return _row_to_member(row) if row is not None else None


def delete_family_member(db_path: Path, profile_id: str, member_id: int) -> bool:
    """Delete a family member, unassigning their tasks cleanly (never deleting tasks)."""
    with _connect(db_path) as conn:
        exists = conn.execute(
            "SELECT 1 FROM family_members WHERE id = ? AND profile_id = ?",
            (member_id, profile_id),
        ).fetchone()
        if exists is None:
            return False

        conn.execute(
            "UPDATE tasks SET assignee_member_id = NULL WHERE assignee_member_id = ? "
            "AND profile_id = ?",
            (member_id, profile_id),
        )
        conn.execute(
            "UPDATE tasks SET assigned_by_member_id = NULL WHERE assigned_by_member_id = ? "
            "AND profile_id = ?",
            (member_id, profile_id),
        )
        conn.execute(
            "UPDATE tasks SET completed_by_member_id = NULL WHERE completed_by_member_id = ? "
            "AND profile_id = ?",
            (member_id, profile_id),
        )
        conn.execute(
            "UPDATE grocery_items SET added_by_member_id = NULL WHERE added_by_member_id = ? "
            "AND profile_id = ?",
            (member_id, profile_id),
        )
        conn.execute(
            "DELETE FROM member_notifications WHERE member_id = ? AND profile_id = ?",
            (member_id, profile_id),
        )
        cursor = conn.execute(
            "DELETE FROM family_members WHERE id = ? AND profile_id = ?",
            (member_id, profile_id),
        )
        return cursor.rowcount > 0


# ---- Shared Family Grocery List ----


def _merge_quantity_text(existing: str | None, incoming: str | None) -> str | None:
    old = (existing or "").strip()
    new = (incoming or "").strip()
    if not old:
        return new[:MAX_GROCERY_QTY_LEN] or None
    if not new:
        return old[:MAX_GROCERY_QTY_LEN] or None
    if new.lower() in old.lower():
        return old[:MAX_GROCERY_QTY_LEN]
    return f"{old} + {new}"[:MAX_GROCERY_QTY_LEN]


def list_grocery_items(db_path: Path, profile_id: str) -> list[GroceryItemOut]:
    """List grocery items strictly scoped to profile_id, open items first."""
    with _connect(db_path) as conn:
        rows = conn.execute(
            """
            SELECT id, profile_id, name, quantity_text, added_by_member_id, done, created_at
            FROM grocery_items
            WHERE profile_id = ?
            ORDER BY done ASC, id DESC
            """,
            (profile_id,),
        ).fetchall()
    return [_row_to_grocery(row) for row in rows]


def add_or_merge_grocery_items(
    db_path: Path,
    profile_id: str,
    items: Sequence[ExtractedGroceryItem],
    *,
    added_by_member_id: int | None = None,
) -> list[GroceryItemOut]:
    """Insert grocery items or merge quantity_text onto matching active (done=0) item."""
    now_iso = datetime.now(UTC).isoformat()
    results: list[GroceryItemOut] = []
    with _connect(db_path) as conn:
        valid_adder: int | None = None
        if added_by_member_id is not None:
            chk = conn.execute(
                "SELECT 1 FROM family_members WHERE id = ? AND profile_id = ?",
                (added_by_member_id, profile_id),
            ).fetchone()
            if chk is not None:
                valid_adder = added_by_member_id

        for item in items:
            normalized_name = " ".join(item.name.split()).strip()
            if not normalized_name:
                continue
            existing = conn.execute(
                """
                SELECT id, profile_id, name, quantity_text, added_by_member_id, done, created_at
                FROM grocery_items
                WHERE profile_id = ? AND done = 0 AND LOWER(TRIM(name)) = LOWER(TRIM(?))
                ORDER BY id DESC
                LIMIT 1
                """,
                (profile_id, normalized_name),
            ).fetchone()

            if existing is not None:
                merged_qty = _merge_quantity_text(existing["quantity_text"], item.quantity_text)
                conn.execute(
                    "UPDATE grocery_items SET quantity_text = ? WHERE id = ?",
                    (merged_qty, int(existing["id"])),
                )
                updated = conn.execute(
                    """
                    SELECT id, profile_id, name, quantity_text, added_by_member_id,
                           done, created_at
                    FROM grocery_items
                    WHERE id = ?
                    """,
                    (int(existing["id"]),),
                ).fetchone()
                results.append(_row_to_grocery(updated))
            else:
                cursor = conn.execute(
                    """
                    INSERT INTO grocery_items (
                        profile_id, name, quantity_text, added_by_member_id, done, created_at
                    )
                    VALUES (?, ?, ?, ?, 0, ?)
                    """,
                    (profile_id, normalized_name, item.quantity_text, valid_adder, now_iso),
                )
                item_id = int(cursor.lastrowid or 0)
                created_row = conn.execute(
                    """
                    SELECT id, profile_id, name, quantity_text, added_by_member_id,
                           done, created_at
                    FROM grocery_items
                    WHERE id = ?
                    """,
                    (item_id,),
                ).fetchone()
                results.append(_row_to_grocery(created_row))
    return results


def update_grocery_item(
    db_path: Path,
    profile_id: str,
    item_id: int,
    *,
    update_done: bool = False,
    done: bool = False,
    update_qty: bool = False,
    quantity_text: str | None = None,
) -> GroceryItemOut | None:
    """Update a grocery item's done state or quantity_text scoped to profile_id."""
    with _connect(db_path) as conn:
        existing = conn.execute(
            """
            SELECT id, profile_id, name, quantity_text, added_by_member_id, done, created_at
            FROM grocery_items
            WHERE id = ? AND profile_id = ?
            """,
            (item_id, profile_id),
        ).fetchone()
        if existing is None:
            return None

        new_done = done if update_done else bool(existing["done"])
        new_qty = quantity_text if update_qty else existing["quantity_text"]
        conn.execute(
            "UPDATE grocery_items SET done = ?, quantity_text = ? WHERE id = ? AND profile_id = ?",
            (1 if new_done else 0, new_qty, item_id, profile_id),
        )
        updated = conn.execute(
            """
            SELECT id, profile_id, name, quantity_text, added_by_member_id, done, created_at
            FROM grocery_items
            WHERE id = ? AND profile_id = ?
            """,
            (item_id, profile_id),
        ).fetchone()
    return _row_to_grocery(updated) if updated is not None else None


def delete_grocery_item(db_path: Path, profile_id: str, item_id: int) -> bool:
    """Delete a grocery item scoped to profile_id."""
    with _connect(db_path) as conn:
        cursor = conn.execute(
            "DELETE FROM grocery_items WHERE id = ? AND profile_id = ?",
            (item_id, profile_id),
        )
        return cursor.rowcount > 0


def clear_done_grocery_items(db_path: Path, profile_id: str) -> int:
    """Delete all completed grocery items for profile_id and return deleted count."""
    with _connect(db_path) as conn:
        cursor = conn.execute(
            "DELETE FROM grocery_items WHERE profile_id = ? AND done = 1",
            (profile_id,),
        )
        return int(cursor.rowcount)


# ---- Family Invite Links (SHA-256 hashed tokens, never logged) ----


def hash_invite_token(token: str) -> str:
    """Compute SHA-256 hex digest of an invite token."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def create_or_regenerate_family_invite(
    db_path: Path,
    profile_id: str,
    *,
    reference_now: datetime | None = None,
    max_uses: int = INVITE_MAX_USES,
) -> FamilyInviteCreateResponse:
    """Revoke prior active invites for profile_id and issue a fresh 32+ char token."""
    now_dt = (reference_now or datetime.now(UTC)).astimezone(UTC)
    expires_dt = now_dt + timedelta(days=INVITE_TTL_DAYS)
    raw_token = secrets.token_urlsafe(32)  # 43 URL-safe chars (>= 32)
    token_digest = hash_invite_token(raw_token)

    with _connect(db_path) as conn:
        conn.execute(
            "UPDATE family_invites SET revoked = 1 WHERE profile_id = ? AND revoked = 0",
            (profile_id,),
        )
        conn.execute(
            """
            INSERT INTO family_invites (
                profile_id, token_hash, expires_at, revoked, max_uses, uses_count, created_at
            )
            VALUES (?, ?, ?, 0, ?, 0, ?)
            """,
            (
                profile_id,
                token_digest,
                expires_dt.isoformat(),
                max_uses,
                now_dt.isoformat(),
            ),
        )

    return FamilyInviteCreateResponse(
        profile_id=profile_id,
        token=raw_token,
        join_path=f"/join/{raw_token}",
        expires_at=expires_dt.isoformat(),
        max_uses=max_uses,
        uses_count=0,
    )


def get_family_invite_status(
    db_path: Path,
    profile_id: str,
    *,
    reference_now: datetime | None = None,
) -> FamilyInviteStatusResponse:
    """Return non-secret invite status for Admin display."""
    now_dt = (reference_now or datetime.now(UTC)).astimezone(UTC)
    with _connect(db_path) as conn:
        row = conn.execute(
            """
            SELECT expires_at, max_uses, uses_count
            FROM family_invites
            WHERE profile_id = ? AND revoked = 0
            ORDER BY id DESC
            LIMIT 1
            """,
            (profile_id,),
        ).fetchone()
    if row is None:
        return FamilyInviteStatusResponse(profile_id=profile_id, has_active_invite=False)
    try:
        exp_dt = parse_iso_ist(str(row["expires_at"])).astimezone(UTC)
    except ValueError:
        return FamilyInviteStatusResponse(profile_id=profile_id, has_active_invite=False)

    max_u = int(row["max_uses"])
    uses = int(row["uses_count"])
    active = exp_dt > now_dt and uses < max_u
    return FamilyInviteStatusResponse(
        profile_id=profile_id,
        has_active_invite=active,
        expires_at=str(row["expires_at"]) if active else None,
        max_uses=max_u,
        uses_count=uses if active else 0,
    )


def revoke_family_invites(db_path: Path, profile_id: str) -> int:
    """Revoke all active invites for a family space."""
    with _connect(db_path) as conn:
        cursor = conn.execute(
            "UPDATE family_invites SET revoked = 1 WHERE profile_id = ? AND revoked = 0",
            (profile_id,),
        )
        return int(cursor.rowcount)


def lookup_valid_family_invite(
    db_path: Path,
    token: str,
    *,
    reference_now: datetime | None = None,
) -> tuple[ProfileOut, list[FamilyMemberOut]] | None:
    """Validate invite token hash, revocation, expiry, and max_uses. Returns None if invalid."""
    if not token or len(token) < 16 or len(token) > 128:
        return None
    token_digest = hash_invite_token(token)
    now_dt = (reference_now or datetime.now(UTC)).astimezone(UTC)

    with _connect(db_path) as conn:
        row = conn.execute(
            """
            SELECT id, profile_id, expires_at, revoked, max_uses, uses_count
            FROM family_invites
            WHERE token_hash = ?
            """,
            (token_digest,),
        ).fetchone()
        if row is None:
            return None
        if int(row["revoked"]) != 0 or int(row["uses_count"]) >= int(row["max_uses"]):
            return None
        try:
            exp_dt = parse_iso_ist(str(row["expires_at"])).astimezone(UTC)
        except ValueError:
            return None
        if exp_dt <= now_dt:
            return None

        profile_row = conn.execute(
            "SELECT * FROM profiles WHERE id = ? AND kind = 'family'",
            (str(row["profile_id"]),),
        ).fetchone()
        if profile_row is None:
            return None

        member_rows = conn.execute(
            """
            SELECT id, profile_id, name, role, language_mix, created_at, claimed_at
            FROM family_members
            WHERE profile_id = ?
            ORDER BY id ASC
            """,
            (str(row["profile_id"]),),
        ).fetchall()

    return _row_to_profile(profile_row), [_row_to_member(m) for m in member_rows]


def consume_family_invite_and_join(
    db_path: Path,
    token: str,
    *,
    member_id: int | None = None,
    name: str | None = None,
    role: str = "other",
    reference_now: datetime | None = None,
) -> tuple[ProfileOut, FamilyMemberOut, list[FamilyMemberOut]] | None:
    """Validate and consume one invite use, guarding against double-claiming a member.

    Returns None if token is invalid/expired/revoked/exhausted.
    Raises MemberAlreadyClaimedError if member_id is already joined on another device.
    Raises ValueError for invalid member choice or member cap exceeded.
    """
    if not token or len(token) < 16 or len(token) > 128:
        return None
    token_digest = hash_invite_token(token)
    now_dt = (reference_now or datetime.now(UTC)).astimezone(UTC)
    now_iso = now_dt.isoformat()
    device_hash = hash_invite_token(secrets.token_urlsafe(24))

    with _connect(db_path) as conn:
        inv = conn.execute(
            """
            SELECT id, profile_id, expires_at, revoked, max_uses, uses_count
            FROM family_invites
            WHERE token_hash = ?
            """,
            (token_digest,),
        ).fetchone()
        if inv is None or int(inv["revoked"]) != 0:
            return None
        if int(inv["uses_count"]) >= int(inv["max_uses"]):
            return None
        try:
            exp_dt = parse_iso_ist(str(inv["expires_at"])).astimezone(UTC)
        except ValueError:
            return None
        if exp_dt <= now_dt:
            return None

        profile_id = str(inv["profile_id"])
        profile_row = conn.execute(
            "SELECT * FROM profiles WHERE id = ? AND kind = 'family'",
            (profile_id,),
        ).fetchone()
        if profile_row is None:
            return None

        if member_id is not None:
            m_row = conn.execute(
                """
                SELECT id, profile_id, name, role, language_mix, created_at, claimed_at
                FROM family_members
                WHERE id = ? AND profile_id = ?
                """,
                (member_id, profile_id),
            ).fetchone()
            if m_row is None:
                raise ValueError("Selected family member does not exist.")
            if m_row["claimed_at"] is not None:
                raise MemberAlreadyClaimedError(
                    f"{m_row['name']} is already joined on another device. "
                    "Ask the family owner to reset their claim in Admin."
                )
            claim_res = conn.execute(
                """
                UPDATE family_members
                SET claimed_at = ?, claimed_device_hash = ?
                WHERE id = ? AND profile_id = ? AND claimed_at IS NULL
                """,
                (now_iso, device_hash, member_id, profile_id),
            )
            if claim_res.rowcount == 0:
                raise MemberAlreadyClaimedError(
                    f"{m_row['name']} is already joined on another device."
                )
            claimed_row = conn.execute(
                """
                SELECT id, profile_id, name, role, language_mix, created_at, claimed_at
                FROM family_members
                WHERE id = ?
                """,
                (member_id,),
            ).fetchone()
            joined_member = _row_to_member(claimed_row)
        else:
            if not name or not name.strip():
                raise ValueError("Please enter your name to join.")
            count = int(
                conn.execute(
                    "SELECT COUNT(*) FROM family_members WHERE profile_id = ?",
                    (profile_id,),
                ).fetchone()[0]
            )
            if count >= MAX_FAMILY_MEMBERS:
                raise ValueError(f"Maximum of {MAX_FAMILY_MEMBERS} family members reached.")
            cursor = conn.execute(
                """
                INSERT INTO family_members (
                    profile_id, name, role, language_mix, created_at,
                    claimed_at, claimed_device_hash
                )
                VALUES (?, ?, ?, NULL, ?, ?, ?)
                """,
                (profile_id, name.strip(), role, now_iso, now_iso, device_hash),
            )
            new_id = int(cursor.lastrowid or 0)
            m_row = conn.execute(
                """
                SELECT id, profile_id, name, role, language_mix, created_at, claimed_at
                FROM family_members
                WHERE id = ?
                """,
                (new_id,),
            ).fetchone()
            joined_member = _row_to_member(m_row)

        # Atomically increment uses_count respecting max_uses
        inc = conn.execute(
            """
            UPDATE family_invites
            SET uses_count = uses_count + 1
            WHERE id = ? AND revoked = 0 AND uses_count < max_uses
            """,
            (int(inv["id"]),),
        )
        if inc.rowcount == 0:
            return None

        all_rows = conn.execute(
            """
            SELECT id, profile_id, name, role, language_mix, created_at, claimed_at
            FROM family_members
            WHERE profile_id = ?
            ORDER BY id ASC
            """,
            (profile_id,),
        ).fetchall()

    return _row_to_profile(profile_row), joined_member, [_row_to_member(r) for r in all_rows]


# ---- Targeted Family Member Notifications ----


def create_assigned_notifications(
    db_path: Path,
    profile_id: str,
    tasks: Sequence[TaskOut],
    *,
    actor_member_id: int | None = None,
    reference_now: datetime | None = None,
) -> list[MemberNotificationOut]:
    """Create 'assigned' notifications strictly for each task's assignee (skipping self-assign)."""
    now_iso = (reference_now or datetime.now(UTC)).astimezone(UTC).isoformat()
    created: list[MemberNotificationOut] = []
    with _connect(db_path) as conn:
        actor_name: str | None = None
        if actor_member_id is not None:
            actor_row = conn.execute(
                "SELECT name FROM family_members WHERE id = ? AND profile_id = ?",
                (actor_member_id, profile_id),
            ).fetchone()
            if actor_row is not None:
                actor_name = str(actor_row["name"])

        for task in tasks:
            if task.assignee_member_id is None:
                continue
            if actor_member_id is not None and task.assignee_member_id == actor_member_id:
                continue
            msg = (
                f"{actor_name} assigned you: {task.title}"
                if actor_name
                else f"Task for you: {task.title}"
            )[:200]
            cursor = conn.execute(
                """
                INSERT INTO member_notifications (
                    profile_id, member_id, task_id, kind, message, created_at, read_at
                )
                VALUES (?, ?, ?, 'assigned', ?, ?, NULL)
                """,
                (profile_id, task.assignee_member_id, task.id, msg, now_iso),
            )
            notif_id = int(cursor.lastrowid or 0)
            row = conn.execute(
                """
                SELECT id, profile_id, member_id, task_id, kind, message, created_at, read_at
                FROM member_notifications
                WHERE id = ?
                """,
                (notif_id,),
            ).fetchone()
            created.append(_row_to_notification(row))
    return created


def poll_member_notifications(
    db_path: Path,
    profile_id: str,
    member_id: int,
    *,
    reference_now: datetime | None = None,
) -> list[MemberNotificationOut]:
    """Check due reminders for member_id and return only that member's notifications."""
    now_ist_dt = now_ist(reference_now)
    now_utc_iso = now_ist_dt.astimezone(UTC).isoformat()

    with _connect(db_path) as conn:
        due_rows = conn.execute(
            """
            SELECT id, title, reminder_at
            FROM tasks
            WHERE profile_id = ?
              AND assignee_member_id = ?
              AND done = 0
              AND reminder_at IS NOT NULL
            """,
            (profile_id, member_id),
        ).fetchall()

        for trow in due_rows:
            rem_str = str(trow["reminder_at"])
            try:
                rem_dt = parse_iso_ist(rem_str)
            except ValueError:
                continue
            if rem_dt > now_ist_dt:
                continue

            hour_12 = rem_dt.hour % 12 or 12
            ampm = "AM" if rem_dt.hour < 12 else "PM"
            msg = f"Reminder due ({hour_12}:{rem_dt.minute:02d} {ampm}): {trow['title']}"[:200]
            already = conn.execute(
                """
                SELECT 1
                FROM member_notifications
                WHERE profile_id = ?
                  AND member_id = ?
                  AND task_id = ?
                  AND kind = 'reminder_due'
                  AND message = ?
                """,
                (profile_id, member_id, int(trow["id"]), msg),
            ).fetchone()
            if already is None:
                conn.execute(
                    """
                    INSERT INTO member_notifications (
                        profile_id, member_id, task_id, kind, message, created_at, read_at
                    )
                    VALUES (?, ?, ?, 'reminder_due', ?, ?, NULL)
                    """,
                    (profile_id, member_id, int(trow["id"]), msg, now_utc_iso),
                )

        rows = conn.execute(
            """
            SELECT id, profile_id, member_id, task_id, kind, message, created_at, read_at
            FROM member_notifications
            WHERE profile_id = ? AND member_id = ?
            ORDER BY CASE WHEN read_at IS NULL THEN 0 ELSE 1 END ASC, id DESC
            LIMIT 30
            """,
            (profile_id, member_id),
        ).fetchall()

    return [_row_to_notification(r) for r in rows]


def mark_member_notification_read(
    db_path: Path,
    profile_id: str,
    member_id: int,
    notification_id: int,
) -> bool:
    """Mark one notification read strictly for its owning (profile_id, member_id)."""
    now_iso = datetime.now(UTC).isoformat()
    with _connect(db_path) as conn:
        cursor = conn.execute(
            """
            UPDATE member_notifications
            SET read_at = COALESCE(read_at, ?)
            WHERE id = ? AND profile_id = ? AND member_id = ?
            """,
            (now_iso, notification_id, profile_id, member_id),
        )
        return cursor.rowcount > 0


# ---- Dev-only Demo Reset & Clean Seed ----


def reset_and_seed_demo_data(
    db_path: Path,
    reference_now: datetime | None = None,
) -> list[ProfileOut]:
    """Wipe spaces/tasks/khata/family/caches and seed clean demo spaces.

    Must ONLY be called behind RAMBL_DEMO_MODE=true.
    """
    now = now_ist(reference_now)
    now_utc_iso = now.astimezone(UTC).isoformat()
    today_iso = now.isoformat(timespec="seconds")
    yesterday_iso = (now - timedelta(days=1)).isoformat(timespec="seconds")
    today_18_iso = now.replace(hour=18, minute=0, second=0, microsecond=0).isoformat(
        timespec="seconds"
    )
    tomorrow_09_iso = (
        (now + timedelta(days=1))
        .replace(hour=9, minute=0, second=0, microsecond=0)
        .isoformat(timespec="seconds")
    )
    today_08_iso = now.replace(hour=8, minute=0, second=0, microsecond=0).isoformat(
        timespec="seconds"
    )

    student_pack = get_template_pack("student", "")
    jewellery_pack = get_template_pack("business", "jewellery")
    kirana_pack = get_template_pack("business", "kirana")
    family_pack = get_template_pack("family", "")

    def _pack_lists(pack: Any) -> tuple[str, str, str]:
        if pack is None:
            return "[]", "[]", "[]"
        return (
            json.dumps(list(pack.briefing_topics), ensure_ascii=False),
            json.dumps(list(pack.vocabulary), ensure_ascii=False),
            json.dumps(list(pack.watch_items), ensure_ascii=False),
        )

    s_topics, s_vocab, s_watch = _pack_lists(student_pack)
    j_topics, j_vocab, j_watch = _pack_lists(jewellery_pack)
    k_topics, k_vocab, k_watch = _pack_lists(kirana_pack)
    f_topics, f_vocab, f_watch = _pack_lists(family_pack)

    with _connect(db_path) as conn:
        # Wipe all tables in foreign-key-safe order
        conn.execute("DELETE FROM member_notifications")
        conn.execute("DELETE FROM family_invites")
        conn.execute("DELETE FROM grocery_items")
        conn.execute("DELETE FROM tasks")
        conn.execute("DELETE FROM ledger_entries")
        conn.execute("DELETE FROM goals")
        conn.execute("DELETE FROM family_members")
        conn.execute("DELETE FROM briefing_cache")
        conn.execute("DELETE FROM translation_cache")
        conn.execute("DELETE FROM profiles")

        # 1. Student space (Tanish, te-en, 2 tasks)
        conn.execute(
            """
            INSERT INTO profiles (
                id, name, language_code, briefing_kind, kind, owner_name,
                business_name, business_type, language_mix, script,
                tts_language_code, tts_speaker, briefing_topics, vocabulary,
                watch_items, briefing_time
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                "student",
                "B.Tech Student",
                "te-IN",
                "ai-news",
                "student",
                "Tanish",
                "",
                "",
                "te-en",
                "native",
                "te-IN",
                None,
                s_topics,
                s_vocab,
                s_watch,
                "08:00",
            ),
        )
        conn.execute(
            """
            INSERT INTO tasks (
                title, when_bucket, due_hint, priority, done, created_at,
                profile_id, reminder_at, recurrence
            )
            VALUES (?, ?, ?, ?, 0, ?, ?, ?, 'none')
            """,
            (
                "Commit Wardrobe sprint updates",
                "today",
                "evening 6",
                "high",
                now_utc_iso,
                "student",
                today_18_iso,
            ),
        )
        conn.execute(
            """
            INSERT INTO tasks (
                title, when_bucket, due_hint, priority, done, created_at,
                profile_id, reminder_at, recurrence
            )
            VALUES (?, ?, ?, ?, 0, ?, ?, ?, 'none')
            """,
            (
                "Mail referee for hackathon recommendation",
                "tomorrow",
                "morning 9",
                "normal",
                now_utc_iso,
                "student",
                tomorrow_09_iso,
            ),
        )

        # 2. Business Jewellery space (sales + 2 udhaar parties)
        conn.execute(
            """
            INSERT INTO profiles (
                id, name, language_code, briefing_kind, kind, owner_name,
                business_name, business_type, language_mix, script,
                tts_language_code, tts_speaker, briefing_topics, vocabulary,
                watch_items, briefing_time
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                "jewellery",
                "Jewellery Business",
                "te-IN",
                "bullion",
                "business",
                "Nanna",
                "Sri Lakshmi Jewellers",
                "jewellery",
                "te-en",
                "native",
                "te-IN",
                None,
                j_topics,
                j_vocab,
                j_watch,
                "09:00",
            ),
        )
        jewellery_ledger = [
            ("sale", 18500, None, "Counter 22K bangle sales", today_iso),
            ("sale", 24000, None, "Yesterday chain and earrings sales", yesterday_iso),
            ("udhaar_given", 4500, "Ramesh", "22K ring balance", today_iso),
            ("udhaar_given", 3200, "Suresh", "Silver anklets credit", today_iso),
        ]
        for kind, amt, party, note, ts in jewellery_ledger:
            conn.execute(
                """
                INSERT INTO ledger_entries (
                    profile_id, kind, amount_inr, party_name, note, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                ("jewellery", kind, amt, party, note, ts),
            )
        conn.execute(
            """
            INSERT INTO tasks (
                title, when_bucket, due_hint, priority, done, created_at,
                profile_id, reminder_at, recurrence
            )
            VALUES (?, ?, ?, ?, 0, ?, ?, NULL, 'none')
            """,
            (
                "Check 916 hallmark delivery with karigar",
                "today",
                "afternoon",
                "normal",
                now_utc_iso,
                "jewellery",
            ),
        )

        # 3. Business Kirana space (topics + watch items)
        conn.execute(
            """
            INSERT INTO profiles (
                id, name, language_code, briefing_kind, kind, owner_name,
                business_name, business_type, language_mix, script,
                tts_language_code, tts_speaker, briefing_topics, vocabulary,
                watch_items, briefing_time
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                "kirana",
                "Sri Sai Kirana",
                "te-IN",
                "topics",
                "business",
                "Prakash",
                "Sri Sai Kirana",
                "kirana",
                "te-en",
                "native",
                "te-IN",
                None,
                k_topics,
                k_vocab,
                k_watch,
                "08:30",
            ),
        )
        conn.execute(
            """
            INSERT INTO tasks (
                title, when_bucket, due_hint, priority, done, created_at,
                profile_id, reminder_at, recurrence
            )
            VALUES (?, ?, ?, ?, 0, ?, ?, NULL, 'none')
            """,
            (
                "Reorder rice bags and cooking oil from distributor",
                "tomorrow",
                "morning",
                "normal",
                now_utc_iso,
                "kirana",
            ),
        )

        # 4. Family space (Dad/Mom/Son, grocery items, medicine recurring)
        conn.execute(
            """
            INSERT INTO profiles (
                id, name, language_code, briefing_kind, kind, owner_name,
                business_name, business_type, language_mix, script,
                tts_language_code, tts_speaker, briefing_topics, vocabulary,
                watch_items, briefing_time
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                "family",
                "Home Family",
                "te-IN",
                "tasks-only",
                "family",
                "Tanish",
                "",
                "",
                "te-en",
                "native",
                "te-IN",
                None,
                f_topics,
                f_vocab,
                f_watch,
                "08:00",
            ),
        )
        dad_id = int(
            conn.execute(
                """
                INSERT INTO family_members (profile_id, name, role, language_mix, created_at)
                VALUES (?, ?, ?, NULL, ?)
                """,
                ("family", "Dad", "dad", now_utc_iso),
            ).lastrowid
            or 0
        )
        mom_id = int(
            conn.execute(
                """
                INSERT INTO family_members (profile_id, name, role, language_mix, created_at)
                VALUES (?, ?, ?, NULL, ?)
                """,
                ("family", "Mom", "mom", now_utc_iso),
            ).lastrowid
            or 0
        )
        son_id = int(
            conn.execute(
                """
                INSERT INTO family_members (profile_id, name, role, language_mix, created_at)
                VALUES (?, ?, ?, NULL, ?)
                """,
                ("family", "Tanish", "son", now_utc_iso),
            ).lastrowid
            or 0
        )

        demo_groceries = [
            ("Milk", "2L", mom_id),
            ("Tomatoes", "1 kg", mom_id),
            ("Eggs", "1 dozen", dad_id),
        ]
        for g_name, g_qty, added_by in demo_groceries:
            conn.execute(
                """
                INSERT INTO grocery_items (
                    profile_id, name, quantity_text, added_by_member_id, done, created_at
                )
                VALUES (?, ?, ?, ?, 0, ?)
                """,
                ("family", g_name, g_qty, added_by, now_utc_iso),
            )

        conn.execute(
            """
            INSERT INTO tasks (
                title, when_bucket, due_hint, priority, done, created_at,
                profile_id, reminder_at, assignee_member_id, assigned_by_member_id, recurrence
            )
            VALUES (?, ?, ?, ?, 0, ?, ?, ?, ?, ?, 'daily')
            """,
            (
                "Morning blood pressure medicine",
                "today",
                "daily morning 8",
                "high",
                now_utc_iso,
                "family",
                today_08_iso,
                mom_id,
                son_id,
            ),
        )
        conn.execute(
            """
            INSERT INTO tasks (
                title, when_bucket, due_hint, priority, done, created_at,
                profile_id, reminder_at, assignee_member_id, assigned_by_member_id, recurrence
            )
            VALUES (?, ?, ?, ?, 0, ?, ?, NULL, ?, ?, 'monthly')
            """,
            (
                "Pay monthly electricity bill",
                "tomorrow",
                "monthly 5th",
                "normal",
                now_utc_iso,
                "family",
                dad_id,
                mom_id,
            ),
        )

    return list_profiles(db_path)


# ---- Long-Term Goals CRUD ----


def list_goals(
    db_path: Path,
    profile_id: str,
    reference_now: datetime | None = None,
) -> list[GoalOut]:
    """List goals strictly scoped to profile_id (active first, nearest target date first)."""
    with _connect(db_path) as conn:
        rows = conn.execute(
            """
            SELECT id, profile_id, title, target_hint, target_date, status, note, created_at
            FROM goals
            WHERE profile_id = ?
            ORDER BY
                CASE status WHEN 'active' THEN 0 WHEN 'achieved' THEN 1 ELSE 2 END ASC,
                CASE WHEN target_date IS NULL THEN 1 ELSE 0 END ASC,
                target_date ASC,
                id DESC
            """,
            (profile_id,),
        ).fetchall()
    return [_row_to_goal(row, reference_now=reference_now) for row in rows]


def insert_goals(
    db_path: Path,
    goals: Sequence[ExtractedGoal],
    profile_id: str,
    reference_now: datetime | None = None,
) -> list[GoalOut]:
    """Insert extracted long-term goals for profile_id."""
    now_iso = (
        reference_now.astimezone(UTC).isoformat()
        if reference_now is not None
        else datetime.now(UTC).isoformat()
    )
    created: list[GoalOut] = []
    with _connect(db_path) as conn:
        for goal in goals:
            resolved_date = goal.target_date or resolve_goal_target_date(
                goal.target_hint or goal.title,
                reference_now=reference_now,
            )
            cursor = conn.execute(
                """
                INSERT INTO goals (
                    profile_id, title, target_hint, target_date, status, note, created_at
                )
                VALUES (?, ?, ?, ?, 'active', ?, ?)
                """,
                (
                    profile_id,
                    goal.title,
                    goal.target_hint,
                    resolved_date,
                    goal.note,
                    now_iso,
                ),
            )
            goal_id = int(cursor.lastrowid or 0)
            created.append(
                GoalOut(
                    id=goal_id,
                    profile_id=profile_id,
                    title=goal.title,
                    target_hint=goal.target_hint,
                    target_date=resolved_date,
                    days_left=compute_goal_days_left(resolved_date, reference_now=reference_now),
                    status="active",
                    note=goal.note,
                    created_at=now_iso,
                )
            )
    return created


def create_goal(
    db_path: Path,
    payload: GoalCreateRequest,
    reference_now: datetime | None = None,
) -> GoalOut:
    """Create a single long-term goal manually."""
    resolved_date = payload.target_date or resolve_goal_target_date(
        payload.target_hint or payload.title,
        reference_now=reference_now,
    )
    created = insert_goals(
        db_path,
        [
            ExtractedGoal(
                title=payload.title,
                target_hint=payload.target_hint,
                target_date=resolved_date,
                note=payload.note,
            )
        ],
        payload.profile_id,
        reference_now=reference_now,
    )
    return created[0]


def update_goal(
    db_path: Path,
    goal_id: int,
    payload: GoalPatchRequest,
    reference_now: datetime | None = None,
) -> GoalOut | None:
    """Update a goal's status, title, target_hint, target_date, or note."""
    with _connect(db_path) as conn:
        existing = conn.execute(
            """
            SELECT id, profile_id, title, target_hint, target_date, status, note, created_at
            FROM goals
            WHERE id = ?
            """,
            (goal_id,),
        ).fetchone()
        if existing is None:
            return None

        title = (
            payload.title
            if "title" in payload.model_fields_set and payload.title is not None
            else str(existing["title"])
        )
        target_hint = (
            payload.target_hint
            if "target_hint" in payload.model_fields_set and payload.target_hint is not None
            else str(existing["target_hint"] or "")
        )
        if "target_date" in payload.model_fields_set:
            target_date = payload.target_date
        elif "target_hint" in payload.model_fields_set and existing["target_date"] is None:
            target_date = resolve_goal_target_date(target_hint, reference_now=reference_now)
        else:
            target_date = (
                str(existing["target_date"]) if existing["target_date"] is not None else None
            )
        status_val = (
            payload.status
            if "status" in payload.model_fields_set and payload.status is not None
            else str(existing["status"])
        )
        note = (
            payload.note
            if "note" in payload.model_fields_set and payload.note is not None
            else str(existing["note"] or "")
        )

        conn.execute(
            """
            UPDATE goals
            SET title = ?, target_hint = ?, target_date = ?, status = ?, note = ?
            WHERE id = ?
            """,
            (title, target_hint, target_date, status_val, note, goal_id),
        )
        updated = conn.execute(
            """
            SELECT id, profile_id, title, target_hint, target_date, status, note, created_at
            FROM goals
            WHERE id = ?
            """,
            (goal_id,),
        ).fetchone()
    return _row_to_goal(updated, reference_now=reference_now) if updated is not None else None


def delete_goal(db_path: Path, goal_id: int) -> bool:
    """Delete a goal by ID."""
    with _connect(db_path) as conn:
        cursor = conn.execute("DELETE FROM goals WHERE id = ?", (goal_id,))
        return cursor.rowcount > 0
