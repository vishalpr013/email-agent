import base64
import html
import os
import time
import uuid
from datetime import datetime
from email.message import EmailMessage
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build

load_dotenv()

SCOPES = [
    "https://www.googleapis.com/auth/calendar.events",
    "https://www.googleapis.com/auth/gmail.readonly",
    "https://www.googleapis.com/auth/gmail.send",
]


def _token_path() -> Path:
    return Path(os.getenv("GOOGLE_TOKEN_FILE", "token.json"))


def authorize_google() -> None:
    credentials_file = Path(os.getenv("GOOGLE_CREDENTIALS_FILE", "credentials.json"))
    if not credentials_file.is_file():
        raise FileNotFoundError(
            f"Google OAuth credentials not found: {credentials_file}. "
            "Download a Desktop OAuth client JSON and set GOOGLE_CREDENTIALS_FILE."
        )

    flow = InstalledAppFlow.from_client_secrets_file(str(credentials_file), SCOPES)
    credentials = flow.run_local_server(port=0)
    _token_path().write_text(credentials.to_json(), encoding="utf-8")
    print(f"Google authorization saved to {_token_path()}")


def google_services() -> tuple[Any, Any]:
    token_file = _token_path()
    if not token_file.is_file():
        raise RuntimeError("Google is not authorized. Run `python -m app.auth` first.")

    credentials = Credentials.from_authorized_user_file(str(token_file), SCOPES)
    if credentials.expired and credentials.refresh_token:
        credentials.refresh(Request())
        token_file.write_text(credentials.to_json(), encoding="utf-8")
    if not credentials.valid:
        raise RuntimeError("Google authorization is invalid. Run `python -m app.auth` again.")

    gmail = build("gmail", "v1", credentials=credentials, cache_discovery=False)
    calendar = build("calendar", "v3", credentials=credentials, cache_discovery=False)
    return gmail, calendar


def create_calendar_event(
    calendar: Any,
    request: Any,
) -> tuple[dict[str, Any], str]:
    event = {
        "summary": request.title,
        "description": request.description,
        "start": {"dateTime": request.start_at.isoformat()},
        "end": {"dateTime": request.end_at.isoformat()},
        "attendees": [{"email": str(address)} for address in request.attendees],
        "conferenceData": {
            "createRequest": {
                "requestId": str(uuid.uuid4()),
                "conferenceSolutionKey": {"type": "hangoutsMeet"},
            }
        },
    }
    created = calendar.events().insert(
        calendarId="primary",
        body=event,
        conferenceDataVersion=1,
        sendUpdates="none",
    ).execute()

    meet_url = created.get("hangoutLink")
    if not meet_url:
        for _ in range(5):
            time.sleep(1)
            created = calendar.events().get(
                calendarId="primary",
                eventId=created["id"],
            ).execute()
            meet_url = created.get("hangoutLink")
            if meet_url:
                break
    if not meet_url:
        raise RuntimeError(
            f"Google Calendar created event {created.get('id')} but did not return "
            "a Google Meet link. Check that Meet is enabled for this account."
        )
    return created, meet_url


def send_email(
    gmail: Any,
    recipient: str,
    subject: str,
    body: str,
    *,
    thread_id: str | None = None,
    in_reply_to: str | None = None,
    references: str | None = None,
) -> dict[str, Any]:
    message = EmailMessage()
    message["To"] = recipient
    message["Subject"] = subject
    if in_reply_to:
        message["In-Reply-To"] = in_reply_to
    if references:
        message["References"] = f"{references} {in_reply_to or ''}".strip()
    message.set_content(body)

    raw = base64.urlsafe_b64encode(message.as_bytes()).decode("ascii")
    payload: dict[str, str] = {"raw": raw}
    if thread_id:
        payload["threadId"] = thread_id
    return gmail.users().messages().send(userId="me", body=payload).execute()


def account_email(gmail: Any) -> str:
    profile = gmail.users().getProfile(userId="me").execute()
    address = profile.get("emailAddress")
    if not address:
        raise RuntimeError("Google did not return the authorized Gmail address.")
    return address


def _decode_mime_parts(part: dict[str, Any], mime_type: str) -> str:
    if part.get("mimeType") == mime_type:
        data = part.get("body", {}).get("data")
        if data:
            padding = "=" * (-len(data) % 4)
            return base64.urlsafe_b64decode(data + padding).decode(
                "utf-8",
                errors="replace",
            )
        return ""
    return "".join(
        _decode_mime_parts(child, mime_type)
        for child in part.get("parts", [])
    )


class _HTMLTextParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []
        self.hidden_depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in {"script", "style"}:
            self.hidden_depth += 1
        elif tag in {"br", "p", "div"} and not self.hidden_depth:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in {"script", "style"} and self.hidden_depth:
            self.hidden_depth -= 1
        elif tag in {"p", "div"} and not self.hidden_depth:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if not self.hidden_depth:
            self.parts.append(data)


def read_message(gmail: Any, message_id: str) -> dict[str, Any]:
    return gmail.users().messages().get(
        userId="me",
        id=message_id,
        format="full",
    ).execute()


def message_headers(message: dict[str, Any]) -> dict[str, str]:
    return {
        header["name"].lower(): header["value"]
        for header in message.get("payload", {}).get("headers", [])
    }


def message_text(message: dict[str, Any]) -> str:
    payload = message.get("payload", {})
    plain_text = _decode_mime_parts(payload, "text/plain").strip()
    if plain_text:
        return plain_text

    parser = _HTMLTextParser()
    parser.feed(_decode_mime_parts(payload, "text/html"))
    return html.unescape("".join(parser.parts)).strip()


def send_reminder(
    gmail: Any,
    recipients: list[str],
    title: str,
    start_at: datetime,
    meet_url: str,
) -> None:
    message = EmailMessage()
    message["To"] = ", ".join(recipients)
    message["Subject"] = f"Reminder: {title}"
    message.set_content(
        f"Friendly reminder: {title} starts at {start_at.isoformat()}.\n"
        f"Join here: {meet_url}"
    )
    raw = base64.urlsafe_b64encode(message.as_bytes()).decode("ascii")
    gmail.users().messages().send(
        userId="me",
        body={"raw": raw},
    ).execute()
