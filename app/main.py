import logging
import os
from contextlib import asynccontextmanager
from datetime import datetime, timedelta
from pathlib import Path

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from google.genai.errors import APIError

from app.automation import poll_for_confirmations, send_due_reminders
from app.graph import create_meeting
from app.models import MeetingRequest
from app.store import initialize_store, list_meetings

load_dotenv()
logging.basicConfig(level=logging.INFO)
scheduler = AsyncIOScheduler()


@asynccontextmanager
async def lifespan(_: FastAPI):
    initialize_store()
    poll_minutes = max(1, int(os.getenv("POLL_INTERVAL_MINUTES", "2")))
    scheduler.add_job(
        poll_for_confirmations,
        "interval",
        minutes=poll_minutes,
        next_run_time=datetime.now().astimezone() + timedelta(seconds=30),
        id="poll-confirmations",
        replace_existing=True,
    )
    scheduler.add_job(
        send_due_reminders,
        "interval",
        minutes=1,
        next_run_time=datetime.now().astimezone() + timedelta(seconds=30),
        id="meeting-reminders",
        replace_existing=True,
    )
    scheduler.start()
    try:
        yield
    finally:
        scheduler.shutdown(wait=False)


app = FastAPI(title="Meeting Assistant", lifespan=lifespan)


@app.get("/")
def home() -> FileResponse:
    return FileResponse(Path(__file__).with_name("index.html"))


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/meetings")
def meetings() -> list[dict]:
    return list_meetings()


@app.post("/meetings")
def create_new_meeting(request: MeetingRequest) -> dict:
    try:
        return create_meeting(request)
    except (FileNotFoundError, RuntimeError, APIError) as error:
        raise HTTPException(status_code=503, detail=str(error)) from error


@app.get("/api")
def api_info() -> dict[str, str]:
    return {
        "message": "Use POST /meetings to create a meeting; GET /meetings lists meetings."
    }
