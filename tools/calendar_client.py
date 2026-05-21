"""Google Calendar — today's events and upcoming week."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from tools.google_auth import CALENDAR_READONLY, get_calendar_service, has_scopes


@dataclass
class CalendarEvent:
    id: str
    title: str
    start: str
    end: str
    location: str
    all_day: bool
    calendar: str


def calendar_connected() -> bool:
    return has_scopes([CALENDAR_READONLY])


def _parse_event(item: dict, calendar_name: str = "Primary") -> CalendarEvent:
    start = item.get("start", {})
    end = item.get("end", {})
    all_day = "date" in start
    start_val = start.get("dateTime") or start.get("date", "")
    end_val = end.get("dateTime") or end.get("date", "")

    return CalendarEvent(
        id=item.get("id", ""),
        title=item.get("summary") or "(No title)",
        start=start_val,
        end=end_val,
        location=item.get("location", ""),
        all_day=all_day,
        calendar=calendar_name,
    )


def _list_events(time_min: datetime, time_max: datetime, max_results: int = 50) -> list[CalendarEvent]:
    service = get_calendar_service()
    result = (
        service.events()
        .list(
            calendarId="primary",
            timeMin=time_min.isoformat(),
            timeMax=time_max.isoformat(),
            maxResults=max_results,
            singleEvents=True,
            orderBy="startTime",
        )
        .execute()
    )

    events = [_parse_event(item) for item in result.get("items", [])]
    return events


def _local_midnight() -> datetime:
    now = datetime.now().astimezone()
    return now.replace(hour=0, minute=0, second=0, microsecond=0)


def fetch_today_events() -> list[CalendarEvent]:
    """Events from local midnight today through end of today."""
    start = _local_midnight()
    end = start + timedelta(days=1)
    return _list_events(start, end)


def fetch_upcoming_events(days: int = 7) -> list[CalendarEvent]:
    """Events from now through the next N days (excludes past today)."""
    now = datetime.now().astimezone()
    end = now + timedelta(days=days)
    events = _list_events(now, end)
    return events
