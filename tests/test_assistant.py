"""Exercise the tool layer against an in-memory fake calendar (no network)."""

import asyncio
from zoneinfo import ZoneInfo

from kioku.assistant import CalendarAssistant
from kioku.calendar_client import event_start

TZ = ZoneInfo("Europe/Amsterdam")


class FakeCalendar:
    def __init__(self):
        self.tz = TZ
        self.events = {}
        self._n = 0

    async def list_events(self, start, end, query=None, max_results=100):
        out = []
        for ev in self.events.values():
            s, _ = event_start(ev, TZ)
            if start <= s < end and (not query or query.lower() in ev["summary"].lower()):
                out.append(ev)
        return sorted(out, key=lambda e: event_start(e, TZ)[0])

    async def get_event(self, event_id):
        return self.events[event_id]

    async def create_event(self, body):
        self._n += 1
        ev = {"id": f"e{self._n}", **body}
        self.events[ev["id"]] = ev
        return ev

    async def update_event(self, event_id, patch):
        self.events[event_id].update(patch)
        return self.events[event_id]

    async def delete_event(self, event_id):
        del self.events[event_id]


def make():
    cal = FakeCalendar()
    a = CalendarAssistant.__new__(CalendarAssistant)
    a._cal, a.tz = cal, TZ
    return a, cal


def run(coro):
    return asyncio.run(coro)


def test_create_list_move_delete():
    a, cal = make()
    created = run(a._run_tool("create_event", {"title": "Sam: Dentist", "start": "2026-12-08T15:00"}, "Alex"))
    eid = created["created"]["id"]
    assert "Added by Alex" in cal.events[eid]["description"]

    listed = run(a._run_tool("list_events", {"start_date": "2026-12-08", "end_date": "2026-12-08"}, "Alex"))
    assert [e["id"] for e in listed] == [eid]

    moved = run(a._run_tool("update_event", {"event_id": eid, "start": "2026-12-08T16:30"}, "Alex"))
    assert moved["updated"]["start"] == "2026-12-08T16:30"
    assert moved["updated"]["end"] == "2026-12-08T17:30"  # duration kept

    run(a._run_tool("delete_event", {"event_id": eid}, "Alex"))
    assert cal.events == {}


def test_recurrence_passed_through():
    a, cal = make()
    r = run(
        a._run_tool(
            "create_event",
            {"title": "Swimming", "start": "2026-12-08T17:00", "recurrence": "RRULE:FREQ=WEEKLY;BYDAY=TU"},
            "Alex",
        )
    )
    assert cal.events[r["created"]["id"]]["recurrence"] == ["RRULE:FREQ=WEEKLY;BYDAY=TU"]


class _Block:
    def __init__(self, **kw):
        self.__dict__.update(kw)


class FakeMessages:
    """Scripted Claude: first asks to create an event, then confirms in text."""

    def __init__(self):
        self.calls = []

    async def create(self, **kwargs):
        self.calls.append(kwargs)
        if len(self.calls) == 1:
            block = _Block(
                type="tool_use",
                id="t1",
                name="create_event",
                input={"title": "Sam: Dentist", "start": "2026-12-08T15:00"},
            )
            return _Block(stop_reason="tool_use", content=[block])
        return _Block(
            stop_reason="end_turn", content=[_Block(type="text", text="Added: Sam: Dentist, Tue 8 Dec 15:00")]
        )


def test_tool_loop_end_to_end():
    a, cal = make()
    fake = FakeMessages()
    a._client = _Block(messages=fake)
    a._model = "test"
    a._members_line = ""
    reply = run(a.handle([{"type": "text", "text": "dentist for Sam tuesday 3pm"}], "Alex", []))
    assert reply.startswith("Added")
    assert len(cal.events) == 1
    tool_result = fake.calls[1]["messages"][2]["content"][0]  # [user, assistant tool_use, tool results, ...]
    assert tool_result["type"] == "tool_result" and tool_result["tool_use_id"] == "t1"
    assert "Alex" in fake.calls[0]["system"]
