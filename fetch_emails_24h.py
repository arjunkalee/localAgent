"""Fetch and print all Gmail messages from the past 24 hours."""
import json
import sys
from pathlib import Path

from tools.gmail_client import fetch_emails_last_24_hours


def main() -> None:
    try:
        emails = fetch_emails_last_24_hours()
    except FileNotFoundError as e:
        print(e, file=sys.stderr)
        sys.exit(1)

    print(f"Found {len(emails)} email(s) from the last 24 hours.\n")
    for i, email in enumerate(emails, 1):
        print(f"--- [{i}] ---")
        print(f"From:    {email.sender}")
        print(f"Date:    {email.date}")
        print(f"Subject: {email.subject}")
        print(f"Snippet: {email.snippet}")
        print()

    out_path = Path(__file__).resolve().parent / "emails_24h.json"
    out_path.write_text(
        json.dumps([email.__dict__ for email in emails], indent=2),
        encoding="utf-8",
    )
    print(f"Saved full details to {out_path.name}")


if __name__ == "__main__":
    main()
