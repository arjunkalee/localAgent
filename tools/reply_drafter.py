"""Use Gemini to find emails needing a reply and draft responses."""
from __future__ import annotations

import json
import re

from google import genai
from google.genai import types

from tools.gmail_client import EmailMessage

MODEL = "gemini-2.5-flash"


def _email_block(e: EmailMessage, index: int) -> str:
    body = (e.body or e.snippet or "")[:800]
    return (
        f"--- Email {index} ---\n"
        f"id: {e.id}\n"
        f"From: {e.sender}\n"
        f"Subject: {e.subject}\n"
        f"Date: {e.date}\n"
        f"Body:\n{body}\n"
    )


def draft_replies_for_emails(client: genai.Client, emails: list[EmailMessage]) -> list[dict]:
    """Return drafts only for emails that need a human reply (excludes promos/newsletters)."""
    if not emails:
        return []

    blocks = [_email_block(e, i + 1) for i, e in enumerate(emails[:35])]
    prompt = (
        "You are an email assistant for Arjun. Review these emails from the last 24 hours.\n"
        "Identify messages that need a personal reply (questions, scheduling, lease/work/school, "
        "direct people writing to the user). SKIP: marketing, newsletters, receipts, "
        "automated alerts, 'no-reply' senders, promotions.\n\n"
        "For each email that needs a reply, output JSON array elements with:\n"
        '- "email_id": exact id from the email block\n'
        '- "needs_response": true\n'
        '- "reason": short label (e.g. "Apartment follow-up")\n'
        '- "draft_reply": complete polite reply the user could send (plain text, no markdown)\n\n'
        "If none need a reply, return []\n\n"
        + "\n".join(blocks)
    )

    response = client.models.generate_content(
        model=MODEL,
        contents=prompt,
        config=types.GenerateContentConfig(response_mime_type="application/json"),
    )

    raw = response.text.strip()
    try:
        items = json.loads(raw)
    except json.JSONDecodeError:
        match = re.search(r"\[[\s\S]*\]", raw)
        items = json.loads(match.group()) if match else []

    if not isinstance(items, list):
        return []

    by_id = {e.id: e for e in emails}
    results = []
    for item in items:
        if not item.get("needs_response"):
            continue
        eid = item.get("email_id")
        if eid not in by_id:
            continue
        email = by_id[eid]
        results.append(
            {
                "email_id": eid,
                "thread_id": email.thread_id,
                "subject": email.subject,
                "sender": email.sender,
                "date": email.date,
                "reason": item.get("reason", "Action needed"),
                "draft_reply": (item.get("draft_reply") or "").strip(),
            }
        )
    return results
