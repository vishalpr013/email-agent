import json
import os
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

load_dotenv()


def _database_path() -> Path:
    return Path(os.getenv("DATABASE_FILE", "meeting_assistant.sqlite3"))


def _connect() -> sqlite3.Connection:
    path = _database_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path)
    connection.row_factory = sqlite3.Row
    return connection


def initialize_store() -> None:
    with _connect() as connection:
        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS meetings (
                meeting_id TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                description TEXT NOT NULL,
                organizer_email TEXT NOT NULL,
                attendee_emails TEXT NOT NULL,
                start_at TEXT NOT NULL,
                end_at TEXT NOT NULL,
                meet_url TEXT NOT NULL,
                event_id TEXT NOT NULL,
                invite_subject TEXT NOT NULL,
                invite_body TEXT NOT NULL,
                gmail_thread_id TEXT,
                status TEXT NOT NULL,
                reminder_sent INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS processed_messages (
                message_id TEXT PRIMARY KEY,
                processed_at TEXT NOT NULL
            );
            """
        )
        columns = {
            row["name"]
            for row in connection.execute("PRAGMA table_info(meetings)").fetchall()
        }
        if "gmail_thread_id" not in columns:
            connection.execute("ALTER TABLE meetings ADD COLUMN gmail_thread_id TEXT")


def save_meeting(
    meeting_id: str,
    request: Any,
    organizer_email: str,
    event_id: str,
    meet_url: str,
    invite_subject: str,
    invite_body: str,
) -> None:
    with _connect() as connection:
        connection.execute(
            """
            INSERT INTO meetings (
                meeting_id, title, description, organizer_email, attendee_emails,
                start_at, end_at, meet_url, event_id, invite_subject, invite_body,
                status, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?)
            """,
            (
                meeting_id,
                request.title,
                request.description,
                organizer_email,
                json.dumps([str(address).lower() for address in request.attendees]),
                request.start_at.isoformat(),
                request.end_at.isoformat(),
                meet_url,
                event_id,
                invite_subject,
                invite_body,
                datetime.now().astimezone().isoformat(),
            ),
        )


def mark_meeting_sent(meeting_id: str, gmail_thread_id: str) -> None:
    with _connect() as connection:
        connection.execute(
            """
            UPDATE meetings
            SET status = 'sent', gmail_thread_id = ?
            WHERE meeting_id = ?
            """,
            (gmail_thread_id, meeting_id),
        )


def list_meetings() -> list[dict[str, Any]]:
    with _connect() as connection:
        rows = connection.execute(
            """
            SELECT meeting_id, title, attendee_emails, start_at, end_at, meet_url,
                   status, reminder_sent
            FROM meetings ORDER BY start_at
            """
        ).fetchall()
    return [
        {
            **dict(row),
            "attendee_emails": json.loads(row["attendee_emails"]),
            "reminder_sent": bool(row["reminder_sent"]),
        }
        for row in rows
    ]


def future_meetings(now: datetime) -> list[dict[str, Any]]:
    with _connect() as connection:
        rows = connection.execute(
            """
            SELECT * FROM meetings
            WHERE status = 'sent'
            ORDER BY start_at
            """,
        ).fetchall()
    return [
        {
            **dict(row),
            "attendee_emails": json.loads(row["attendee_emails"]),
            "reminder_sent": bool(row["reminder_sent"]),
        }
        for row in rows
        if datetime.fromisoformat(row["end_at"]) > now
    ]


def meetings_due_for_reminder(now: datetime, reminder_minutes: int) -> list[dict[str, Any]]:
    with _connect() as connection:
        rows = connection.execute(
            """
            SELECT * FROM meetings
            WHERE status = 'sent' AND reminder_sent = 0
            ORDER BY start_at
            """,
        ).fetchall()
    due = []
    for row in rows:
        start_at = datetime.fromisoformat(row["start_at"])
        seconds_until_start = (start_at - now).total_seconds()
        if 0 < seconds_until_start <= reminder_minutes * 60:
            due.append(
                {
                    **dict(row),
                    "attendee_emails": json.loads(row["attendee_emails"]),
                    "reminder_sent": bool(row["reminder_sent"]),
                }
            )
    return due


def mark_reminder_sent(meeting_id: str) -> None:
    with _connect() as connection:
        connection.execute(
            "UPDATE meetings SET reminder_sent = 1 WHERE meeting_id = ?",
            (meeting_id,),
        )


def message_was_processed(message_id: str) -> bool:
    with _connect() as connection:
        row = connection.execute(
            "SELECT 1 FROM processed_messages WHERE message_id = ?",
            (message_id,),
        ).fetchone()
    return row is not None


def mark_message_processed(message_id: str) -> None:
    with _connect() as connection:
        connection.execute(
            "INSERT OR IGNORE INTO processed_messages (message_id, processed_at) VALUES (?, ?)",
            (message_id, datetime.now().astimezone().isoformat()),
        )
