"""Shared Google OAuth for Gmail + Calendar (same credentials.json / token.json)."""
from __future__ import annotations

import json
from pathlib import Path

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build

GMAIL_READONLY = "https://www.googleapis.com/auth/gmail.readonly"
GMAIL_SEND = "https://www.googleapis.com/auth/gmail.send"
CALENDAR_READONLY = "https://www.googleapis.com/auth/calendar.readonly"

SCOPES = [
    GMAIL_READONLY,
    GMAIL_SEND,
    CALENDAR_READONLY,
]

PROJECT_ROOT = Path(__file__).resolve().parent.parent
CREDENTIALS_PATH = PROJECT_ROOT / "credentials.json"
TOKEN_PATH = PROJECT_ROOT / "token.json"
OAUTH_PORT = 8080
OAUTH_REDIRECT_URIS = (
    f"http://localhost:{OAUTH_PORT}/",
    f"http://127.0.0.1:{OAUTH_PORT}/",
)


def credentials_help() -> str:
    uris = "\n".join(f"       - {u}" for u in OAUTH_REDIRECT_URIS)
    return (
        "Google setup required:\n"
        "  1. Go to https://console.cloud.google.com/\n"
        "  2. Enable Gmail API and Google Calendar API\n"
        "  3. OAuth client (Desktop) → add redirect URIs:\n"
        f"{uris}\n"
        "  4. Download credentials.json into the project folder\n"
        "  5. Delete token.json if you added new scopes, then sign in again"
    )


def _run_oauth_flow() -> Credentials:
    flow = InstalledAppFlow.from_client_secrets_file(str(CREDENTIALS_PATH), SCOPES)
    return flow.run_local_server(port=OAUTH_PORT, open_browser=True)


def token_scopes() -> list[str]:
    """Scopes actually granted in token.json (not what we wish we had)."""
    if not TOKEN_PATH.exists():
        return []
    try:
        data = json.loads(TOKEN_PATH.read_text(encoding="utf-8"))
        return list(data.get("scopes") or [])
    except (json.JSONDecodeError, OSError):
        return []


def has_scopes(required: list[str]) -> bool:
    granted = set(token_scopes())
    return all(s in granted for s in required)


def get_credentials() -> Credentials:
    if not CREDENTIALS_PATH.exists():
        raise FileNotFoundError(credentials_help())

    creds = None
    if TOKEN_PATH.exists():
        creds = Credentials.from_authorized_user_file(str(TOKEN_PATH), SCOPES)

    needs_login = not creds or not creds.valid
    if not needs_login and creds.expired and creds.refresh_token:
        creds.refresh(Request())
        TOKEN_PATH.write_text(creds.to_json(), encoding="utf-8")
    elif not needs_login and not has_scopes(SCOPES):
        needs_login = True

    if needs_login:
        creds = _run_oauth_flow()
        TOKEN_PATH.write_text(creds.to_json(), encoding="utf-8")

    return creds


def get_gmail_service():
    return build("gmail", "v1", credentials=get_credentials())


def get_calendar_service():
    return build("calendar", "v3", credentials=get_credentials())
