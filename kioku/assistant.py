"""Claude-powered assistant that turns family messages into calendar actions."""

from __future__ import annotations

import json
import logging
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from anthropic import AsyncAnthropic

from .calendar_client import FamilyCalendar, event_end, event_for_model, event_start

log = logging.getLogger(__name__)

MAX_TOOL_ROUNDS = 8

TOOLS = [
    {
        "name": "list_events",
        "description": (
            "List events on the shared family calendar between two dates (inclusive). "
            "Always call this before updating or deleting, to find the event id."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "start_date": {"type": "string", "description": "YYYY-MM-DD"},
                "end_date": {"type": "string", "description": "YYYY-MM-DD, inclusive"},
                "query": {"type": "string", "description": "Optional text to search for"},
            },
            "required": ["start_date", "end_date"],
        },
    },
    {
        "name": "create_event",
        "description": "Create an event on the shared family calendar.",
        "input_schema": {
            "type": "object",
            "properties": {
                "title": {"type": "string"},
                "start": {
                    "type": "string",
                    "description": "YYYY-MM-DDTHH:MM local time for timed events, or YYYY-MM-DD for all-day events",
                },
                "end": {
                    "type": "string",
                    "description": (
                        "Optional. Same format as start. For timed events defaults to 1 hour after start. "
                        "For multi-day all-day events, the LAST day (inclusive)."
                    ),
                },
                "location": {"type": "string"},
                "notes": {"type": "string"},
                "recurrence": {
                    "type": "string",
                    "description": "Optional RFC5545 rule, e.g. RRULE:FREQ=WEEKLY;BYDAY=TU",
                },
            },
            "required": ["title", "start"],
        },
    },
    {
        "name": "update_event",
        "description": (
            "Change an existing event. Only pass the fields that change. If only start is "
            "given for a timed event, the original duration is kept."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "event_id": {"type": "string"},
                "title": {"type": "string"},
                "start": {"type": "string"},
                "end": {"type": "string"},
                "location": {"type": "string"},
                "notes": {"type": "string"},
            },
            "required": ["event_id"],
        },
    },
    {
        "name": "delete_event",
        "description": "Delete an event (for a recurring event, only the listed occurrence).",
        "input_schema": {
            "type": "object",
            "properties": {"event_id": {"type": "string"}},
            "required": ["event_id"],
        },
    },
]

SYSTEM_TEMPLATE = """You are the family calendar assistant in a Telegram chat. You manage one shared Google Calendar for the family.

Right now it is {now} ({weekday}), timezone {tz}.
The message is from: {sender}.

How to behave:
- Turn plans into calendar events. Messages may be forwarded chats, screenshots or loose notes; extract the date, time, place and who it is for.
- If an event is for a specific family member, start the title with their name, e.g. "Sam: Dentist".{members_line}
- Resolve relative dates ("next Tuesday", "morgen", "yarın") against the current date above.
- If no time is given, create an all-day event. If the date itself is unclear, ask one short question instead of guessing.
- Before changing or deleting anything, list events to find it. If several match, ask which one.
- Never delete more than one event per request unless the user clearly asked for that.
- After acting, confirm in one or two short lines what you did (title, day, time). Plain text, no markdown.
- Reply in the language the user wrote in (Turkish, Dutch or English).
"""


def _to_dt(value: str, tz: ZoneInfo) -> datetime:
    dt = datetime.fromisoformat(value)
    return dt.replace(tzinfo=tz) if dt.tzinfo is None else dt.astimezone(tz)


def _is_date_only(value: str) -> bool:
    return len(value.strip()) == 10


def build_times(start: str, end: str | None, tz: ZoneInfo) -> tuple[dict, dict]:
    """Return Google Calendar start/end objects from the model's strings."""
    if _is_date_only(start):
        first = date.fromisoformat(start)
        last = date.fromisoformat(end[:10]) if end else first
        if last < first:
            last = first
        # Google uses an exclusive end date for all-day events.
        return {"date": first.isoformat()}, {"date": (last + timedelta(days=1)).isoformat()}

    s = _to_dt(start, tz)
    e = _to_dt(end, tz) if end and not _is_date_only(end) else s + timedelta(hours=1)
    if e <= s:
        e = s + timedelta(hours=1)
    return (
        {"dateTime": s.isoformat(), "timeZone": tz.key},
        {"dateTime": e.isoformat(), "timeZone": tz.key},
    )


class CalendarAssistant:
    def __init__(self, api_key: str, model: str, calendar: FamilyCalendar, family_members: str = ""):
        self._client = AsyncAnthropic(api_key=api_key)
        self._members_line = f"\n- Family members: {family_members}." if family_members.strip() else ""
        self._model = model
        self._cal = calendar
        self.tz = calendar.tz

    # ----- tools -----

    async def _run_tool(self, name: str, args: dict, sender: str):
        tz = self.tz
        if name == "list_events":
            start = datetime.combine(date.fromisoformat(args["start_date"]), datetime.min.time(), tz)
            end = datetime.combine(
                date.fromisoformat(args["end_date"]) + timedelta(days=1), datetime.min.time(), tz
            )
            events = await self._cal.list_events(start, end, query=args.get("query"))
            return [event_for_model(ev, tz) for ev in events]

        if name == "create_event":
            start_obj, end_obj = build_times(args["start"], args.get("end"), tz)
            notes = args.get("notes", "").strip()
            body = {
                "summary": args["title"],
                "start": start_obj,
                "end": end_obj,
                "description": (notes + "\n\n" if notes else "") + f"Added by {sender} via Telegram",
            }
            if args.get("location"):
                body["location"] = args["location"]
            if args.get("recurrence"):
                body["recurrence"] = [args["recurrence"]]
            created = await self._cal.create_event(body)
            return {"created": event_for_model(created, tz)}

        if name == "update_event":
            event_id = args["event_id"]
            patch: dict = {}
            if "title" in args:
                patch["summary"] = args["title"]
            if "location" in args:
                patch["location"] = args["location"]
            if "notes" in args:
                patch["description"] = args["notes"]
            if "start" in args or "end" in args:
                existing = await self._cal.get_event(event_id)
                old_start, old_all_day = event_start(existing, tz)
                old_end = event_end(existing, tz)
                new_start = args.get("start") or (
                    old_start.date().isoformat() if old_all_day else old_start.strftime("%Y-%m-%dT%H:%M")
                )
                new_end = args.get("end")
                if new_end is None and not _is_date_only(new_start):
                    if not old_all_day and old_end:
                        duration = old_end - old_start
                        new_end = (_to_dt(new_start, tz) + duration).strftime("%Y-%m-%dT%H:%M")
                elif new_end is None and old_all_day and old_end and "start" not in args:
                    new_end = (old_end.date() - timedelta(days=1)).isoformat()
                patch["start"], patch["end"] = build_times(new_start, new_end, tz)
            updated = await self._cal.update_event(event_id, patch)
            return {"updated": event_for_model(updated, tz)}

        if name == "delete_event":
            await self._cal.delete_event(args["event_id"])
            return {"deleted": args["event_id"]}

        raise ValueError(f"Unknown tool {name}")

    # ----- conversation -----

    async def handle(self, user_content: list[dict], sender: str, history: list[dict]) -> str:
        now = datetime.now(self.tz)
        system = SYSTEM_TEMPLATE.format(
            now=now.strftime("%Y-%m-%d %H:%M"),
            weekday=now.strftime("%A"),
            tz=self.tz.key,
            sender=sender,
            members_line=self._members_line,
        )
        messages = list(history) + [{"role": "user", "content": user_content}]

        for _ in range(MAX_TOOL_ROUNDS):
            resp = await self._client.messages.create(
                model=self._model,
                max_tokens=1024,
                system=system,
                tools=TOOLS,
                messages=messages,
            )
            messages.append({"role": "assistant", "content": resp.content})

            if resp.stop_reason != "tool_use":
                text = "".join(b.text for b in resp.content if b.type == "text").strip()
                return text or "Done."

            results = []
            for block in resp.content:
                if block.type != "tool_use":
                    continue
                try:
                    output = await self._run_tool(block.name, block.input, sender)
                    results.append(
                        {"type": "tool_result", "tool_use_id": block.id, "content": json.dumps(output)}
                    )
                except Exception as exc:  # report the error back so Claude can recover
                    log.exception("Tool %s failed", block.name)
                    results.append(
                        {
                            "type": "tool_result",
                            "tool_use_id": block.id,
                            "content": f"Error: {exc}",
                            "is_error": True,
                        }
                    )
            messages.append({"role": "user", "content": results})

        return "Sorry, that took too many steps. Could you rephrase it more simply?"
