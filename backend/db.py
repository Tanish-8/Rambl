"""SQLite persistence using stdlib sqlite3 and parameterized queries only."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

from backend.schemas import ExtractedTask, TaskOut


@contextmanager
def _connect(db_path: Path) -> Iterator[sqlite3.Connection]:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), timeout=5.0)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA busy_timeout=5000;")
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _row_to_task(row: sqlite3.Row) -> TaskOut:
    return TaskOut(
        id=int(row["id"]),
        title=str(row["title"]),
        when=row["when_bucket"],
        due_hint=str(row["due_hint"]),
        priority=row["priority"],
        done=bool(row["done"]),
        created_at=str(row["created_at"]),
    )


def init_db(db_path: Path) -> None:
    """Create the tasks table if it does not already exist."""
    with _connect(db_path) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS tasks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                when_bucket TEXT NOT NULL CHECK (when_bucket IN ('today', 'tomorrow', 'later')),
                due_hint TEXT NOT NULL DEFAULT '',
                priority TEXT NOT NULL DEFAULT 'normal' CHECK (priority IN ('high', 'normal')),
                done INTEGER NOT NULL DEFAULT 0 CHECK (done IN (0, 1)),
                created_at TEXT NOT NULL
            )
            """
        )


def list_tasks(db_path: Path) -> list[TaskOut]:
    """Return all tasks ordered by completion state, priority, and recency."""
    with _connect(db_path) as conn:
        rows = conn.execute(
            """
            SELECT id, title, when_bucket, due_hint, priority, done, created_at
            FROM tasks
            ORDER BY
                done ASC,
                CASE priority WHEN 'high' THEN 0 ELSE 1 END ASC,
                id DESC
            """
        ).fetchall()
    return [_row_to_task(row) for row in rows]


def insert_tasks(db_path: Path, tasks: Sequence[ExtractedTask]) -> list[TaskOut]:
    """Insert extracted tasks in a single transaction and return persisted records."""
    now = datetime.now(UTC).isoformat()
    created: list[TaskOut] = []
    with _connect(db_path) as conn:
        for task in tasks:
            cursor = conn.execute(
                """
                INSERT INTO tasks (title, when_bucket, due_hint, priority, done, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (task.title, task.when, task.due_hint, task.priority, 0, now),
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
                    created_at=now,
                )
            )
    return created


def update_task_done(db_path: Path, task_id: int, done: bool) -> TaskOut | None:
    """Toggle a task's completion status. Returns None if task does not exist."""
    with _connect(db_path) as conn:
        cursor = conn.execute(
            "UPDATE tasks SET done = ? WHERE id = ?",
            (1 if done else 0, task_id),
        )
        if cursor.rowcount == 0:
            return None
        row = conn.execute(
            """
            SELECT id, title, when_bucket, due_hint, priority, done, created_at
            FROM tasks
            WHERE id = ?
            """,
            (task_id,),
        ).fetchone()
    return _row_to_task(row) if row is not None else None


def delete_task(db_path: Path, task_id: int) -> bool:
    """Delete a task by ID. Returns True if a row was deleted."""
    with _connect(db_path) as conn:
        cursor = conn.execute("DELETE FROM tasks WHERE id = ?", (task_id,))
        return cursor.rowcount > 0
