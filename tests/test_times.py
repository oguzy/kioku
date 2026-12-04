from datetime import datetime
from zoneinfo import ZoneInfo

from kioku.assistant import build_times
from kioku.calendar_client import event_for_model, event_start, format_event

TZ = ZoneInfo("Europe/Amsterdam")


def test_timed_event_defaults_to_one_hour():
    start, end = build_times("2026-12-08T15:00", None, TZ)
    assert start["dateTime"] == "2026-12-08T15:00:00+01:00"
    assert end["dateTime"] == "2026-12-08T16:00:00+01:00"
    assert start["timeZone"] == "Europe/Amsterdam"


def test_end_before_start_is_fixed():
    _, end = build_times("2026-12-08T15:00", "2026-12-08T14:00", TZ)
    assert end["dateTime"].startswith("2026-12-08T16:00")


def test_all_day_end_is_exclusive():
    start, end = build_times("2026-12-24", "2026-12-26", TZ)
    assert start == {"date": "2026-12-24"}
    assert end == {"date": "2026-12-27"}


def test_single_all_day():
    start, end = build_times("2026-12-24", None, TZ)
    assert end == {"date": "2026-12-25"}


def test_summer_time_offset():
    start, _ = build_times("2027-07-01T09:30", None, TZ)
    assert start["dateTime"] == "2027-07-01T09:30:00+02:00"


def test_event_helpers_roundtrip():
    ev = {
        "id": "abc",
        "summary": "Sam: Dentist",
        "start": {"dateTime": "2026-12-08T14:00:00Z"},
        "end": {"dateTime": "2026-12-08T15:00:00Z"},
        "location": "Centrum",
    }
    start, all_day = event_start(ev, TZ)
    assert not all_day
    assert start == datetime(2026, 12, 8, 15, 0, tzinfo=TZ)
    assert format_event(ev, TZ) == "15:00–16:00  Sam: Dentist @ Centrum"
    m = event_for_model(ev, TZ)
    assert m["start"] == "2026-12-08T15:00" and m["end"] == "2026-12-08T16:00"


def test_all_day_model_end_is_inclusive():
    ev = {"id": "x", "summary": "Holiday", "start": {"date": "2026-12-24"}, "end": {"date": "2026-12-27"}}
    m = event_for_model(ev, TZ)
    assert m["all_day"] and m["end"] == "2026-12-26"
    assert format_event(ev, TZ) == "All day  Holiday"
