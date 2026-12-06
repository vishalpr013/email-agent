import re
import uuid
from typing import Any, TypedDict

from langgraph.graph import END, StateGraph

from app.google_services import (
    account_email,
    create_calendar_event,
    google_services,
    send_email,
)
from app.llm import draft_invitation as generate_invitation
from app.models import MeetingRequest
from app.store import mark_meeting_sent, save_meeting

URL_PATTERN = re.compile(
    r"(?i)(?:https?://|www\.)\S+|(?:[a-z0-9-]+\.)+[a-z]{2,}/\S+"
)


class MeetingState(TypedDict, total=False):
    meeting_id: str
    request: MeetingRequest
    organizer_email: str
    calendar_event: dict[str, Any]
    meet_url: str
    subject: str
    body: str
    status: str


def draft_invitation(state: MeetingState) -> dict[str, str]:
    draft = generate_invitation(state["request"])
    subject = URL_PATTERN.sub("", draft.subject).strip()
    body = URL_PATTERN.sub("", draft.body).strip()
    if not subject or not body:
        raise RuntimeError("Gemini returned an empty meeting invitation.")
    return {
        "subject": subject,
        "body": body,
    }


def create_meet_event(state: MeetingState) -> dict[str, Any]:
    gmail, calendar = google_services()
    organizer = account_email(gmail)
    event, meet_url = create_calendar_event(calendar, state["request"])
    return {
        "calendar_event": event,
        "meet_url": meet_url,
        "organizer_email": organizer,
    }


def persist_meeting(state: MeetingState) -> dict[str, str]:
    request = state["request"]
    event = state["calendar_event"]
    subject = state["subject"]
    body = state["body"]
    save_meeting(
        state["meeting_id"],
        request,
        state["organizer_email"],
        event["id"],
        state["meet_url"],
        subject,
        body,
    )
    return {"subject": subject, "body": body}


def send_invitation(state: MeetingState) -> dict[str, str]:
    gmail, _ = google_services()
    sent = send_email(
        gmail,
        ", ".join(str(email) for email in state["request"].attendees),
        state["subject"],
        state["body"],
    )
    thread_id = sent.get("threadId")
    if not thread_id:
        raise RuntimeError("Gmail sent the invitation without returning its thread ID.")
    mark_meeting_sent(state["meeting_id"], thread_id)
    return {"status": "sent"}


def build_graph() -> Any:
    graph = StateGraph(MeetingState)
    graph.add_node("create_meet_event", create_meet_event)
    graph.add_node("draft_invitation", draft_invitation)
    graph.add_node("persist_meeting", persist_meeting)
    graph.add_node("send_invitation", send_invitation)
    graph.set_entry_point("draft_invitation")
    graph.add_edge("draft_invitation", "create_meet_event")
    graph.add_edge("create_meet_event", "persist_meeting")
    graph.add_edge("persist_meeting", "send_invitation")
    graph.add_edge("send_invitation", END)
    return graph.compile()


meeting_graph = build_graph()


def create_meeting(request: MeetingRequest) -> dict[str, Any]:
    result = meeting_graph.invoke(
        {"meeting_id": str(uuid.uuid4()), "request": request}
    )
    return {
        "meeting_id": result["meeting_id"],
        "title": request.title,
        "meet_url": result["meet_url"],
        "status": result["status"],
    }
