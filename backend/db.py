"""SQLite persistence using stdlib sqlite3 and parameterized queries only."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from backend.languages import get_language_spec, get_template_pack
from backend.schemas import (
    DEFAULT_PROFILE_ID,
    ExtractedLedgerEntry,
    ExtractedTask,
    LedgerEntryOut,
    LedgerSummary,
    PartyBalance,
    ProfileCreateRequest,
    ProfileOut,
    ProfileUpdateRequest,
    TaskOut,
    derive_profile_slug,
    infer_briefing_kind,
)
from backend.time_utils import is_task_overdue, now_ist, parse_iso_ist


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


def _row_to_task(row: sqlite3.Row, reference_now: datetime | None = None) -> TaskOut:
    when = row["when_bucket"]
    done = bool(row["done"])
    created_at = str(row["created_at"])
    reminder_at = str(row["reminder_at"]) if row["reminder_at"] is not None else None
    profile_id = str(row["profile_id"]) if row["profile_id"] is not None else DEFAULT_PROFILE_ID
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


def _seed_default_profiles(conn: sqlite3.Connection) -> None:
    profile_count = int(conn.execute("SELECT COUNT(*) FROM profiles").fetchone()[0])
    if profile_count > 0:
        return

    jewellery_pack = get_template_pack("business", "jewellery")
    student_pack = get_template_pack("student", "")
    rows = [
        (
            "jewellery",
            "Jewellery Business",
            "te-IN",
            "bullion",
            "business",
            "",
            "Jewellery Business",
            "jewellery",
            "te-en",
            "native",
            "te-IN",
            None,
            json.dumps(list(jewellery_pack.briefing_topics) if jewellery_pack else []),
            json.dumps(list(jewellery_pack.vocabulary) if jewellery_pack else []),
            json.dumps(list(jewellery_pack.watch_items) if jewellery_pack else []),
            None,
        ),
        (
            "student",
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
    ]
    conn.executemany(
        """
        INSERT INTO profiles (
            id, name, language_code, briefing_kind, kind, owner_name,
            business_name, business_type, language_mix, script,
            tts_language_code, tts_speaker, briefing_topics, vocabulary,
            watch_items, briefing_time
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        rows,
    )


def init_db(db_path: Path) -> None:
    """Create tables and run idempotent migrations preserving existing tasks, profiles, & ledger."""
    with _connect(db_path) as conn:
        _migrate_profiles_table(conn)
        _seed_default_profiles(conn)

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
                reminder_at TEXT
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

        conn.execute(
            "UPDATE tasks SET profile_id = ? WHERE profile_id IS NULL",
            (DEFAULT_PROFILE_ID,),
        )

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


# ---- Profiles CRUD ----


def list_profiles(db_path: Path) -> list[ProfileOut]:
    """Return all spaces in deterministic order."""
    with _connect(db_path) as conn:
        rows = conn.execute(
            """
            SELECT *
            FROM profiles
            ORDER BY CASE id WHEN 'student' THEN 0 WHEN 'jewellery' THEN 1 ELSE 2 END ASC,
                     name ASC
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
        if (task_count > 0 or ledger_count > 0) and not force:
            return "has_data"

        if force:
            conn.execute("DELETE FROM tasks WHERE profile_id = ?", (profile_id,))
            conn.execute("DELETE FROM ledger_entries WHERE profile_id = ?", (profile_id,))

        conn.execute("DELETE FROM profiles WHERE id = ?", (profile_id,))
    return "deleted"


# ---- Tasks CRUD ----


def list_tasks(
    db_path: Path,
    profile_id: str | None = None,
    reference_now: datetime | None = None,
) -> list[TaskOut]:
    """Return tasks (optionally scoped to profile_id), overdue open items first."""
    with _connect(db_path) as conn:
        if profile_id is not None:
            rows = conn.execute(
                """
                SELECT id, title, when_bucket, due_hint, priority, done, created_at,
                       profile_id, reminder_at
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
                       profile_id, reminder_at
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
                    profile_id, reminder_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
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
    reference_now: datetime | None = None,
) -> TaskOut | None:
    """Update a task's done flag and/or reminder_at. Returns None if not found."""
    with _connect(db_path) as conn:
        if update_done and update_reminder:
            cursor = conn.execute(
                "UPDATE tasks SET done = ?, reminder_at = ? WHERE id = ?",
                (1 if done else 0, reminder_at, task_id),
            )
        elif update_done:
            cursor = conn.execute(
                "UPDATE tasks SET done = ? WHERE id = ?",
                (1 if done else 0, task_id),
            )
        elif update_reminder:
            cursor = conn.execute(
                "UPDATE tasks SET reminder_at = ? WHERE id = ?",
                (reminder_at, task_id),
            )
        else:
            return None

        if cursor.rowcount == 0:
            return None

        row = conn.execute(
            """
            SELECT id, title, when_bucket, due_hint, priority, done, created_at,
                   profile_id, reminder_at
            FROM tasks
            WHERE id = ?
            """,
            (task_id,),
        ).fetchone()
    return _row_to_task(row, reference_now=reference_now) if row is not None else None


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
