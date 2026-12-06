import os
import re
from datetime import datetime, timezone
from email.utils import parseaddr

from dotenv import load_dotenv

from app.google_services import (
    google_services,
    message_headers,
    message_text,
    read_message,
    send_email,
    send_reminder,
)
from app.llm import draft_reply
from app.store import (
    future_meetings,
    mark_message_processed,
    mark_reminder_sent,
    meetings_due_for_reminder,
    message_was_processed,
)

load_dotenv()

URL_PATTERN = re.compile(
    r"(?i)(?:https?://|www\.)\S+|(?:[a-z0-9-]+\.)+[a-z]{2,}/\S+"
)


def normalize_email(value: str) -> str:
    return parseaddr(value)[1].strip().lower()


def poll_for_confirmations() -> None:
    gmail, _ = google_services()
    response = gmail.users().messages().list(
        userId="me",
        q="newer_than:30d -from:me",
        maxResults=100,
    ).execute()
    meetings = future_meetings(datetime.now().astimezone())

    for summary in response.get("messages", []):
        message_id = summary["id"]
        if message_was_processed(message_id):
            continue

        message = read_message(gmail, message_id)
        headers = message_headers(message)
        if headers.get("auto-submitted", "no").lower() != "no":
            mark_message_processed(message_id)
            continue
        sender = normalize_email(headers.get("from", ""))
        received_at = datetime.fromtimestamp(
            int(message.get("internalDate", "0")) / 1000,
            tz=timezone.utc,
        )
        meeting = next(
            (
                item for item in meetings
                if sender in item["attendee_emails"]
                and message.get("threadId") == item["gmail_thread_id"]
                and received_at >= datetime.fromisoformat(item["created_at"])
            ),
            None,
        )
        if meeting:
            draft = draft_reply(
                title=meeting["title"],
                description=meeting["description"],
                start_at=meeting["start_at"],
                end_at=meeting["end_at"],
                sender=sender,
                subject=headers.get("subject", ""),
                message_body=message_text(message),
            )
            reply_body = URL_PATTERN.sub("", draft.body).strip()
            if not reply_body:
                raise RuntimeError("Gemini returned an empty reply.")
            if draft.intent == "accepted":
                reply_body = (
                    f"{reply_body}\n\nHere is the Google Meet link: "
                    f"{meeting['meet_url']}"
                )
            send_email(
                gmail,
                sender,
                headers.get("subject", "Meeting"),
                reply_body,
                thread_id=message.get("threadId"),
                in_reply_to=headers.get("message-id", ""),
                references=headers.get("references", ""),
            )
        mark_message_processed(message_id)


def send_due_reminders() -> None:
    gmail, _ = google_services()
    now = datetime.now().astimezone()
    reminder_minutes = int(os.getenv("REMINDER_MINUTES_BEFORE", "10"))
    for meeting in meetings_due_for_reminder(now, reminder_minutes):
        send_reminder(
            gmail,
            meeting["attendee_emails"],
            meeting["title"],
            datetime.fromisoformat(meeting["start_at"]),
            meeting["meet_url"],
        )
        mark_reminder_sent(meeting["meeting_id"])
