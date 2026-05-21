"""Print today's Google Calendar events (run once on PC to grant Calendar scope)."""
from tools.calendar_client import calendar_connected, fetch_today_events
if __name__ == "__main__":
    if not calendar_connected():
        print("Signing in (includes Calendar if token.json was reset)…\n")

    try:
        events = fetch_today_events()
    except FileNotFoundError as e:
        print(e)
        raise SystemExit(1) from e

    if not events:
        print("No events today.")
    else:
        print(f"Today ({len(events)} events):\n")
        for e in events:
            when = e.start if e.all_day else e.start[:16]
            loc = f" — {e.location}" if e.location else ""
            print(f"  {when}  {e.title}{loc}")
