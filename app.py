"""Local agent web UI — open on your phone via your PC's LAN IP."""
from __future__ import annotations

import os
import socket
from dataclasses import asdict
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from google import genai
from google.genai import errors as genai_errors
from googleapiclient.errors import HttpError
from pydantic import BaseModel

from tools.calendar_client import calendar_connected, fetch_today_events, fetch_upcoming_events
from tools.gmail_client import fetch_emails_last_24_hours, send_reply
from tools.google_auth import GMAIL_READONLY, GMAIL_SEND, TOKEN_PATH, has_scopes
from tools.news_client import fetch_headlines
from tools.gemini_helper import generate_text
from tools.reply_drafter import draft_replies_for_emails

load_dotenv(Path(__file__).resolve().parent / ".env")

app = FastAPI(title="Local Agent")
STATIC_DIR = Path(__file__).resolve().parent / "static"


def _local_ip() -> str:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"


def _gemini_client():
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise HTTPException(503, detail="Set GEMINI_API_KEY in .env")
    return genai.Client(api_key=api_key)


class ChatRequest(BaseModel):
    message: str


class SendReplyRequest(BaseModel):
    message_id: str
    thread_id: str | None = None
    body: str


class ReviseDraftRequest(BaseModel):
    message_id: str
    current_draft: str
    instruction: str
    subject: str = ""
    sender: str = ""
    original_body: str = ""


@app.get("/")
def index():
    return FileResponse(STATIC_DIR / "index.html")


app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


def _gmail_can_send() -> bool:
    return has_scopes([GMAIL_SEND])


@app.get("/api/status")
def status():
    return {
        "gmail_connected": TOKEN_PATH.exists() and has_scopes([GMAIL_READONLY]),
        "gmail_can_send": _gmail_can_send(),
        "calendar_connected": calendar_connected(),
        "gemini_configured": bool(os.environ.get("GEMINI_API_KEY", "").strip()),
        "phone_url": f"http://{_local_ip()}:8000",
    }


def _calendar_error_detail(exc: Exception) -> str:
    err = str(exc).lower()
    if "insufficient" in err or "insufficientpermissions" in err:
        return (
            "Calendar permission missing. On your PC: delete token.json, "
            "run python fetch_calendar.py, and sign in again."
        )
    if "accessnotconfigured" in err or "not been used" in err or "disabled" in err:
        return (
            "Google Calendar API is not enabled. In Cloud Console → APIs & Services → "
            "Library → enable Google Calendar API, then re-auth (delete token.json)."
        )
    return f"Could not load calendar: {exc}"


@app.get("/api/calendar")
def list_calendar():
    if not calendar_connected():
        raise HTTPException(
            503,
            detail=(
                "Calendar not authorized yet. Delete token.json in the project folder, "
                "then run: python fetch_calendar.py"
            ),
        )
    try:
        today = fetch_today_events()
        upcoming = fetch_upcoming_events(days=7)
        return {
            "today_count": len(today),
            "today": [asdict(e) for e in today],
            "upcoming_count": len(upcoming),
            "upcoming": [asdict(e) for e in upcoming],
        }
    except FileNotFoundError as exc:
        raise HTTPException(503, detail=str(exc)) from exc
    except HttpError as exc:
        raise HTTPException(503, detail=_calendar_error_detail(exc)) from exc
    except Exception as exc:
        raise HTTPException(502, detail=_calendar_error_detail(exc)) from exc


@app.get("/api/news")
def list_news():
    try:
        items = fetch_headlines(limit=12)
        return {
            "count": len(items),
            "headlines": [
                {
                    "title": n.title,
                    "link": n.link,
                    "source": n.source,
                    "published": n.published,
                    "summary": n.summary,
                }
                for n in items
            ],
        }
    except Exception as exc:
        raise HTTPException(502, detail=f"Could not load news: {exc}") from exc


@app.get("/api/emails")
def list_emails():
    try:
        emails = fetch_emails_last_24_hours()
        return {"count": len(emails), "emails": [asdict(e) for e in emails]}
    except FileNotFoundError as exc:
        raise HTTPException(503, detail=str(exc)) from exc


@app.post("/api/summarize")
def summarize_emails():
    try:
        emails = fetch_emails_last_24_hours()
    except FileNotFoundError as exc:
        raise HTTPException(503, detail=str(exc)) from exc

    news_lines = []
    try:
        for i, h in enumerate(fetch_headlines(limit=8), 1):
            news_lines.append(f"{i}. [{h.source}] {h.title}")
    except Exception:
        pass

    calendar_lines = []
    if calendar_connected():
        try:
            for e in fetch_today_events()[:12]:
                when = e.start[:16] if not e.all_day else "All day"
                loc = f" @ {e.location}" if e.location else ""
                calendar_lines.append(f"• {when} — {e.title}{loc}")
        except Exception:
            pass

    if not emails and not news_lines and not calendar_lines:
        return {"summary": "Nothing to brief — no emails, headlines, or calendar events."}

    email_block = ""
    if emails:
        lines = []
        for i, e in enumerate(emails[:25], 1):
            lines.append(f"{i}. From: {e.sender}\n   Subject: {e.subject}\n   {e.snippet[:120]}")
        email_block = "EMAILS (last 24h):\n" + "\n".join(lines)

    news_block = ""
    if news_lines:
        news_block = "HEADLINES:\n" + "\n".join(news_lines)

    prompt = (
        "Write a short mobile morning briefing. Use PLAIN TEXT only — "
        "no markdown (no **, no ---, no # headers, no nested lists).\n\n"
        "Format exactly like this:\n\n"
        "INBOX\n\n"
        "Important\n"
        "• Sender — one short line per email (max 5 items)\n\n"
        "Action needed\n"
        "• Sender — one short line (max 5 items)\n\n"
        "Promotional\n"
        "• Sender — one short line (max 6 items)\n"
        "If there are many promos, end with: Plus N other promos (brief category).\n\n"
        "NEWS\n"
        "• Topic — one headline line (3–5 items)\n\n"
        "CALENDAR (today)\n"
        "• Time — event title (max 8 items)\n\n"
        "Rules: Keep each bullet under 15 words. No sub-bullets or grouped walls of text. "
        "Skip duplicate or trivial items.\n\n"
        + "\n\n".join(
            x
            for x in (
                email_block,
                "CALENDAR (today):\n" + "\n".join(calendar_lines) if calendar_lines else "",
                news_block,
            )
            if x
        )
    )

    try:
        client = _gemini_client()
        summary = generate_text(client, prompt)
        return {"summary": summary, "email_count": len(emails)}
    except genai_errors.APIError as exc:
        if "503" in str(exc) or "high demand" in str(exc).lower():
            raise HTTPException(
                503,
                detail="Gemini is busy. Wait a few seconds and tap Briefing again.",
            ) from exc
        raise HTTPException(502, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(502, detail=f"Briefing failed: {exc}") from exc


@app.post("/api/emails/draft-replies")
def draft_replies():
    try:
        emails = fetch_emails_last_24_hours()
    except FileNotFoundError as exc:
        raise HTTPException(503, detail=str(exc)) from exc

    if not emails:
        return {"count": 0, "drafts": []}

    try:
        client = _gemini_client()
        drafts = draft_replies_for_emails(client, emails)
        return {"count": len(drafts), "drafts": drafts}
    except genai_errors.APIError as exc:
        raise HTTPException(502, detail=str(exc)) from exc


@app.post("/api/emails/revise-draft")
def revise_draft(req: ReviseDraftRequest):
    if not req.instruction.strip():
        raise HTTPException(400, detail="Instruction is required")

    prompt = (
        "You help revise email replies. Return ONLY the updated reply body (plain text).\n\n"
        f"From: {req.sender}\n"
        f"Subject: {req.subject}\n\n"
        f"Original email:\n{req.original_body[:2000]}\n\n"
        f"Current draft:\n{req.current_draft}\n\n"
        f"User request: {req.instruction.strip()}\n\n"
        "Updated reply:"
    )

    try:
        client = _gemini_client()
        return {"draft": generate_text(client, prompt)}
    except genai_errors.APIError as exc:
        raise HTTPException(502, detail=str(exc)) from exc


@app.post("/api/emails/send-reply")
def send_email_reply(req: SendReplyRequest):
    if not req.body.strip():
        raise HTTPException(400, detail="Reply body is empty")

    try:
        sent = send_reply(req.message_id, req.body, req.thread_id)
        return {"ok": True, "message_id": sent.get("id"), "thread_id": sent.get("threadId")}
    except FileNotFoundError as exc:
        raise HTTPException(503, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(400, detail=str(exc)) from exc
    except Exception as exc:
        err = str(exc)
        if "insufficient" in err.lower() or "403" in err:
            raise HTTPException(
                403,
                detail="Gmail send permission missing. Delete token.json and sign in again on your PC.",
            ) from exc
        raise HTTPException(500, detail=err) from exc


@app.post("/api/chat")
def chat(req: ChatRequest):
    if not req.message.strip():
        raise HTTPException(400, detail="Message is required")

    try:
        client = _gemini_client()
        return {"reply": generate_text(client, req.message.strip())}
    except genai_errors.APIError as exc:
        raise HTTPException(502, detail=str(exc)) from exc
