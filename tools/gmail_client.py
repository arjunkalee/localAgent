"""Gmail API helpers: OAuth and reading messages from the last 24 hours."""
from __future__ import annotations

import base64
import re
from dataclasses import dataclass
from email.mime.text import MIMEText
from email.utils import parseaddr, parsedate_to_datetime
from tools.google_auth import SCOPES, TOKEN_PATH, get_gmail_service

__all__ = ["SCOPES", "TOKEN_PATH", "EmailMessage", "fetch_emails_last_24_hours", "send_reply"]


@dataclass
class EmailMessage:
    id: str
    thread_id: str
    subject: str
    sender: str
    date: str
    snippet: str
    body: str


def _header(headers: list[dict], name: str) -> str:
    for h in headers:
        if h.get("name", "").lower() == name.lower():
            return h.get("value", "")
    return ""


def _decode_body(data: str) -> str:
    if not data:
        return ""
    raw = base64.urlsafe_b64decode(data + "==")
    text = raw.decode("utf-8", errors="replace")
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def _extract_body(payload: dict) -> str:
    mime = payload.get("mimeType", "")
    body_data = payload.get("body", {}).get("data")
    if body_data:
        decoded = _decode_body(body_data)
        if decoded:
            return decoded

    parts = payload.get("parts") or []
    plain_parts: list[str] = []
    html_parts: list[str] = []

    for part in parts:
        part_mime = part.get("mimeType", "")
        if part_mime.startswith("multipart/"):
            nested = _extract_body(part)
            if nested:
                plain_parts.append(nested)
            continue
        part_body = part.get("body", {}).get("data")
        if not part_body:
            continue
        decoded = _decode_body(part_body)
        if not decoded:
            continue
        if part_mime == "text/plain":
            plain_parts.append(decoded)
        elif part_mime == "text/html":
            html_parts.append(decoded)

    if plain_parts:
        return "\n\n".join(plain_parts)
    if html_parts:
        return "\n\n".join(html_parts)
    return ""


def _parse_message(msg: dict) -> EmailMessage:
    payload = msg.get("payload", {})
    headers = payload.get("headers", [])
    subject = _header(headers, "Subject") or "(no subject)"
    sender = _header(headers, "From") or "(unknown sender)"
    date_raw = _header(headers, "Date")
    try:
        date = parsedate_to_datetime(date_raw).isoformat() if date_raw else ""
    except (TypeError, ValueError, OverflowError):
        date = date_raw

    body = _extract_body(payload)
    snippet = msg.get("snippet", "")
    if not body:
        body = snippet

    return EmailMessage(
        id=msg["id"],
        thread_id=msg.get("threadId", ""),
        subject=subject,
        sender=sender,
        date=date,
        snippet=snippet,
        body=body[:5000],
    )


def _list_message_ids(service, query: str) -> list[str]:
    ids: list[str] = []
    page_token = None
    while True:
        request = (
            service.users()
            .messages()
            .list(userId="me", q=query, maxResults=500, pageToken=page_token)
        )
        result = request.execute()
        for item in result.get("messages", []):
            ids.append(item["id"])
        page_token = result.get("nextPageToken")
        if not page_token:
            break
    return ids


def fetch_emails_last_24_hours() -> list[EmailMessage]:
    """Return all inbox messages from the last 24 hours (Gmail query: newer_than:1d)."""
    service = get_gmail_service()
    message_ids = _list_message_ids(service, "newer_than:1d")
    emails: list[EmailMessage] = []

    for msg_id in message_ids:
        raw = (
            service.users()
            .messages()
            .get(userId="me", id=msg_id, format="full")
            .execute()
        )
        emails.append(_parse_message(raw))

    emails.sort(key=lambda e: e.date, reverse=True)
    return emails


def get_message_headers(message_id: str) -> dict[str, str]:
    service = get_gmail_service()
    msg = (
        service.users()
        .messages()
        .get(
            userId="me",
            id=message_id,
            format="metadata",
            metadataHeaders=["From", "To", "Subject", "Message-ID", "References"],
        )
        .execute()
    )
    headers = msg.get("payload", {}).get("headers", [])
    return {h["name"].lower(): h["value"] for h in headers if h.get("name")}


def send_reply(message_id: str, reply_body: str, thread_id: str | None = None) -> dict:
    """Send a plain-text reply in the same thread."""
    service = get_gmail_service()
    original = (
        service.users()
        .messages()
        .get(userId="me", id=message_id, format="minimal")
        .execute()
    )
    thread_id = thread_id or original.get("threadId")
    headers = get_message_headers(message_id)

    to_addr = parseaddr(headers.get("from", ""))[1]
    if not to_addr:
        raise ValueError("Could not determine recipient address")

    subject = headers.get("subject", "")
    if not subject.lower().startswith("re:"):
        subject = f"Re: {subject}"

    msg_id_header = headers.get("message-id", "")
    references = headers.get("references", "")
    if msg_id_header:
        references = f"{references} {msg_id_header}".strip() if references else msg_id_header

    mime = MIMEText(reply_body.strip())
    mime["to"] = to_addr
    mime["subject"] = subject
    if msg_id_header:
        mime["In-Reply-To"] = msg_id_header
    if references:
        mime["References"] = references

    raw = base64.urlsafe_b64encode(mime.as_bytes()).decode()
    sent = (
        service.users()
        .messages()
        .send(userId="me", body={"raw": raw, "threadId": thread_id})
        .execute()
    )
    return sent
