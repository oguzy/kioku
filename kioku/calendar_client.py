"""Thin async wrapper around the Google Calendar API (service-account auth)."""

from __future__ import annotations

import asyncio
import threading
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from google.oauth2 import service_account
from googleapiclient.discovery import build

SCOPES = ["https://www.googleapis.com/auth/calendar"]


class FamilyCalendar:
    def __init__(self, credentials_file: str, calendar_id: str, tz: ZoneInfo):
        creds = service_account.Credentials.from_service_account_file(credentials_file, scopes=SCOPES)
        self._svc = build("calendar", "v3", credentials=creds, cache_discovery=False)
        self._calendar_id = calendar_id
        self._lock = threading.Lock()  # the Google client is not thread-safe
        self.tz = tz

    def _execute(self, request):
        with self._lock:
            return request.execute()

    async def _call(self, fn):
        return await asyncio.to_thread(fn)

    async def list_events(
        self, start: datetime, end: datetime, query: str | None = None, max_results: int = 100
    ) -> list[dict]:
        def fn():
            kwargs = dict(
                calendarId=self._calendar_id,
                timeMin=start.isoformat(),
                timeMax=end.isoformat(),
                singleEvents=True,
                orderBy="startTime",
                maxResults=max_results,
            )
            if query:
                kwargs["q"] = query
            return self._execute(self._svc.events().list(**kwargs)).get("items", [])

        return await self._call(fn)

    async def get_event(self, event_id: str) -> dict:
        return await self._call(
            lambda: self._execute(self._svc.events().get(calendarId=self._calendar_id, eventId=event_id))
        )

    async def create_event(self, body: dict) -> dict:
        return await self._call(
            lambda: self._execute(self._svc.events().insert(calendarId=self._calendar_id, body=body))
        )

    async def update_event(self, event_id: str, patch: dict) -> dict:
        return await self._call(
            lambda: self._execute(
                self._svc.events().patch(calendarId=self._calendar_id, eventId=event_id, body=patch)
            )
        )

    async def delete_event(self, event_id: str) -> None:
        await self._call(
            lambda: self._execute(self._svc.events().delete(calendarId=self._calendar_id, eventId=event_id))
        )

    def day_bounds(self, day: date) -> tuple[datetime, datetime]:
        start = datetime.combine(day, time.min, self.tz)
        return start, start + timedelta(days=1)


# ---------- helpers for reading events ----------


def event_start(ev: dict, tz: ZoneInfo) -> tuple[datetime, bool]:
    """Return (start, is_all_day)."""
    s = ev.get("start", {})
    if "dateTime" in s:
        return datetime.fromisoformat(s["dateTime"]).astimezone(tz), False
    return datetime.combine(date.fromisoformat(s["date"]), time.min, tz), True


def event_end(ev: dict, tz: ZoneInfo) -> datetime | None:
    e = ev.get("end", {})
    if "dateTime" in e:
        return datetime.fromisoformat(e["dateTime"]).astimezone(tz)
    if "date" in e:
        return datetime.combine(date.fromisoformat(e["date"]), time.min, tz)
    return None


def format_event(ev: dict, tz: ZoneInfo, with_date: bool = False) -> str:
    start, all_day = event_start(ev, tz)
    title = ev.get("summary") or "(no title)"
    if all_day:
        when = "All day"
    else:
        end = event_end(ev, tz)
        when = start.strftime("%H:%M")
        if end and end > start:
            when += "–" + end.strftime("%H:%M")
    if with_date:
        when = f"{start.strftime('%a %d %b')} {when}"
    loc = ev.get("location")
    return f"{when}  {title}" + (f" @ {loc}" if loc else "")


def event_for_model(ev: dict, tz: ZoneInfo) -> dict:
    """Compact representation of an event to hand to Claude."""
    start, all_day = event_start(ev, tz)
    end = event_end(ev, tz)
    out = {
        "id": ev["id"],
        "title": ev.get("summary", ""),
        "all_day": all_day,
        "start": start.date().isoformat() if all_day else start.strftime("%Y-%m-%dT%H:%M"),
    }
    if end:
        if all_day:
            out["end"] = (end.date() - timedelta(days=1)).isoformat()  # inclusive last day
        else:
            out["end"] = end.strftime("%Y-%m-%dT%H:%M")
    if ev.get("location"):
        out["location"] = ev["location"]
    if ev.get("description"):
        out["notes"] = ev["description"][:300]
    if ev.get("recurringEventId"):
        out["recurring"] = True
    return out
