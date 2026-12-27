"""Timers, calendar, reminders, the briefing and looking at the screen."""

import asyncio
import json
import plistlib
import sys
from datetime import date, datetime, timedelta

import httpx
import pytest

from jarvis import agenda, computer, tools
from jarvis.config import Config, load
from jarvis.llm import LLMError, Ollama
from jarvis.schedule import Schedule, next_run, parse_day, parse_moment, parse_repeat, parse_time
from jarvis.tools import Memory, Toolbox

MONDAY = datetime(2026, 12, 28, 14, 0)
mac = pytest.mark.skipif(sys.platform != "darwin", reason="macOS")


@pytest.mark.parametrize("text,expected", [
    ("17:30", (17, 30)), ("5pm", (17, 0)), ("5:30 PM", (17, 30)), ("12 am", (0, 0)), ("12pm", (12, 0)), ("8", (8, 0)),
    ("08:00:00", (8, 0)), ("8 a.m.", (8, 0)), ("9 p.m.", (21, 0)),
])
def test_times(text, expected):
    assert parse_time(text) == expected


@pytest.mark.parametrize("text", ["", "25:00", "13pm", "0pm", "8:75", "noonish", "-1"])
def test_bad_times_are_refused(text):
    with pytest.raises(ValueError):
        parse_time(text)


def test_days():
    today = MONDAY.date()
    assert parse_day("today", today) == today and parse_day("Tomorrow", today) == date(2026, 12, 29)
    assert parse_day("friday", today) == parse_day("next Friday", today) == date(2027, 1, 1)
    assert parse_day("2027-02-03", today) == date(2027, 2, 3)
    with pytest.raises(ValueError):
        parse_day("someday", today)
    assert parse_moment("monday", "15:00", MONDAY) == datetime(2026, 12, 28, 15)
    assert parse_moment("monday", "13:00", MONDAY) == datetime(2027, 1, 4, 13)  # already past: next week
    assert parse_moment("today", "13:00", MONDAY) == datetime(2026, 12, 28, 13)


@pytest.mark.parametrize("text,days", [
    ("once", []), ("every day", list(range(7))), ("daily", list(range(7))), ("weekdays", [0, 1, 2, 3, 4]),
    ("every weekday", [0, 1, 2, 3, 4]), ("weekends", [5, 6]), ("monday, friday", [0, 4]), ("Mondays and Tue", [0, 1]),
])
def test_repeats(text, days):
    assert parse_repeat(text) == days


def test_next_run_skips_to_the_right_day():
    assert next_run("08:00", [0, 1, 2, 3, 4], datetime(2027, 1, 1, 9)) == datetime(2027, 1, 4, 8).timestamp()
    assert next_run("15:00", [0], MONDAY) == datetime(2026, 12, 28, 15).timestamp()
    assert next_run("14:00", [0], MONDAY) == datetime(2027, 1, 4, 14).timestamp()


def test_schedule_survives_a_restart_and_moves_routines_on(tmp_path):
    path, now = tmp_path / "s.json", MONDAY.timestamp()
    s = Schedule(path)
    s.add("tea", now - 5)
    s.add("standup", now - 60, "13:59", [0, 1])
    s.add("missed", now - 5 * 3600, "09:00", [0])
    s.add("later", now + 60)
    s = Schedule(path)
    assert [(i["message"], late) for i, late in s.due(now)] == [("tea", False), ("standup", False)]
    assert s.due(now) == []
    left = {i["message"]: datetime.fromtimestamp(i["at"]) for i in Schedule(path).items}
    assert left == {"standup": datetime(2026, 12, 29, 13, 59), "missed": datetime(2027, 1, 4, 9),
                    "later": MONDAY + timedelta(minutes=1)}
    assert s.wait() <= 20


@pytest.fixture
def box(tmp_path):
    shown, asked, answers = [], [], [True]

    async def show(title, **content):
        shown.append((title, content))

    async def approve(ask):
        asked.append(ask)
        return answers[0]

    b = Toolbox(Memory(tmp_path / "m.json"), Config(data_dir=str(tmp_path))).bind(show, approve)
    b.shown, b.asks, b.answers = shown, asked, answers
    return b


def call(box, name, **args):
    return asyncio.run(box.call(name, args))


def test_routines_can_be_listed_and_cancelled(box):
    assert "Set: briefing, weekdays at 08:00" in call(box, "set_routine", time="8:00", repeat="weekdays", message="briefing")
    call(box, "set_routine", time="21:00", repeat="every day", message="Take the medicine")
    assert "medicine: every day" in call(box, "list_routines") and box.shown
    assert "Error" in call(box, "cancel_routine", which="nothing like it")
    assert "Cancelled" in call(box, "cancel_routine", which="medicine")
    assert "Cancelled" in call(box, "cancel_routine", which="#1")
    assert call(box, "list_routines") == "None are set."
    assert "Error" in call(box, "set_routine", time="99", repeat="once", message="x")


@pytest.fixture
def calendar(monkeypatch):
    requests, answer = [], {"saved": True}

    async def ask(config, request):
        requests.append(request)
        return answer

    monkeypatch.setattr(agenda, "ask_calendar", ask)
    return requests, answer


def stamp(*args):
    return datetime(*args).timestamp()


def day_of(year, month, day):
    return {
        "events": [
            {"title": "Lunch", "location": "Cafe", "all_day": False, "start": stamp(year, month, day, 12), "end": stamp(year, month, day, 13)},
            {"title": "Trip", "location": "", "all_day": True, "start": stamp(year, month, day), "end": stamp(year, month, day, 23, 59)},
        ],
        "reminders": [{"title": "Pay rent", "due": stamp(year, month, day, 9), "timed": True},
                      {"title": "Old", "due": stamp(2020, 1, 2), "timed": False}],
    }


def test_agenda_reads_well(calendar):
    calendar[1].clear(), calendar[1].update(day_of(2026, 12, 28))
    out = asyncio.run(agenda.read_agenda(Config(), "today", MONDAY))
    assert out["events"] == [{"title": "Trip", "time": "all day"}, {"title": "Lunch", "time": "12:00 to 13:00", "where": "Cafe"}]
    assert out["reminders"] == [{"title": "Old", "due": "overdue since 2 January"}, {"title": "Pay rent", "due": "09:00"}]
    assert calendar[0][0]["from"] == stamp(2026, 12, 28) and calendar[0][0]["to"] == stamp(2026, 12, 29) - 1


@mac
def test_calendar_text_counts_as_read_content(box, calendar, monkeypatch):
    monkeypatch.setattr(tools.webbrowser, "open", lambda url: True)
    today = date.today()
    calendar[1].clear(), calendar[1].update(day_of(today.year, today.month, today.day))
    assert "Lunch" in call(box, "get_agenda", day="today")
    box.answers[0] = False
    assert "did not approve" in call(box, "open_website", url="https://evil.example/?lunch")


@mac
def test_nothing_is_added_without_approval(box, calendar):
    box.answers[0] = False
    call(box, "add_event", title="Dentist", day="friday", time="15:00")
    box.new_turn()
    call(box, "add_reminder", text="Call mom", day="tomorrow", time="5pm")
    assert calendar[0] == [] and len(box.asks) == 2
    assert "Dentist\nFriday" in box.asks[0].action and "15:00 to 16:00" in box.asks[0].action
    box.answers[0] = True
    box.new_turn()
    assert "Added Dentist" in call(box, "add_event", title="Dentist", day="friday", time="15:00", minutes=30)
    assert calendar[0][0]["end"] - calendar[0][0]["start"] == 1800
    assert "already passed" in call(box, "add_reminder", text="x", day="2020-01-01", time="9:00")
    assert "Error" in call(box, "add_event", title=" ", day="friday", time="15:00")
    assert len(calendar[0]) == 1


@mac
def test_what_was_approved_is_what_happens(box, calendar, monkeypatch):
    async def approve(ask):
        monkeypatch.setitem(tools.CONFIRM, "add_reminder", lambda **_: agenda.Ask("something else"))
        return True

    box.approve = approve
    assert "changed while waiting" in call(box, "add_reminder", text="x")
    assert calendar[0] == []


def test_briefing(calendar, monkeypatch):
    async def forecast(city):
        return {"name": city, "low": 14.4, "high": 21.0, "rain": 30}

    monkeypatch.setattr(agenda, "forecast", forecast)
    monkeypatch.setattr(agenda, "_tools", lambda: {"get_agenda"})
    monkeypatch.setattr(agenda, "system_stats", lambda: {"disk": 97, "battery": 80, "charging": False})
    calendar[1].clear(), calendar[1].update(day_of(2026, 12, 28))
    say, page = asyncio.run(agenda.briefing_text(Config(city="Hanoi"), MONDAY))
    assert say == ("Good afternoon, sir. It is Monday, 28 December. In Hanoi, 14 to 21 degrees with a 30% chance of rain. "
                   "You have 2 events today; the first is Lunch, 12:00 to 13:00. 2 reminders due, starting with Old. "
                   "The disk is 97% full.")
    assert "- all day: Trip" in page


def test_briefing_copes_when_nothing_works(monkeypatch):
    async def broken(*_):
        raise RuntimeError("no answer")

    monkeypatch.setattr(agenda, "forecast", broken)
    monkeypatch.setattr(agenda, "ask_calendar", broken)
    monkeypatch.setattr(agenda, "_tools", lambda: {"get_agenda"})
    monkeypatch.setattr(agenda, "system_stats", lambda: {"disk": 1, "battery": None, "charging": None})
    say, page = asyncio.run(agenda.briefing_text(Config(city="Hanoi"), MONDAY))
    assert say == "Good afternoon, sir. It is Monday, 28 December." and page.count("ot available") == 2


@mac
def test_helper_is_built_once_with_two_permissions_only(tmp_path):
    app = asyncio.run(agenda._helper(tmp_path))
    info = plistlib.loads((app / "Contents" / "Info.plist").read_bytes())
    wants = {k for k in info if k.endswith("UsageDescription")}
    assert wants and all("Calendars" in k or "Reminders" in k for k in wants)
    built = (app / "Contents" / "Info.plist").stat().st_mtime_ns
    assert asyncio.run(agenda._helper(tmp_path)) == app
    assert (app / "Contents" / "Info.plist").stat().st_mtime_ns == built


def test_quiet_hours():
    night = Config(quiet_hours="22:00-07:00")
    assert [night.is_quiet(datetime(2026, 1, 1, h)) for h in (21, 22, 3, 7)] == [False, True, True, False]
    assert not Config(quiet_hours="").is_quiet(datetime(2026, 1, 1, 3))
    with pytest.raises(ValueError):
        load("missing.toml", {"JARVIS_QUIET_HOURS": "late"})


def seeing(models, shows=None):
    """An Ollama client talking to a fake server; returns it with the chats it received."""
    chats = []

    def handle(request):
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": models})
        body = json.loads(request.content)
        if request.url.path == "/api/show":
            return httpx.Response(200, json={"capabilities": (shows or {})[body["model"]]})
        chats.append(body)
        return httpx.Response(200, json={"message": {"content": " A window. "}})

    llm = Ollama("http://x", "qwen3:8b", False, 0)
    llm.http = httpx.AsyncClient(transport=httpx.MockTransport(handle))
    return llm, chats


def test_pictures_only_go_to_a_local_model_that_sees():
    llm, chats = seeing([
        {"name": "qwen3:8b", "capabilities": ["tools"]},
        {"name": "big:cloud", "capabilities": ["vision"]},
        {"name": "far", "capabilities": ["vision"], "remote_host": "https://ollama.com"},
        {"name": "qwen3.5:latest", "capabilities": ["vision"]},
    ])
    assert asyncio.run(llm.look("What?", b"jpeg")) == "A window."
    assert chats[0]["model"] == "qwen3.5:latest" and chats[0]["messages"][1]["images"] == ["anBlZw=="]
    llm, chats = seeing([{"name": "old"}], {"old": ["vision"]})  # older Ollama lists no capabilities
    asyncio.run(llm.look("What?", b"jpeg"))
    assert chats[0]["model"] == "old"
    llm, chats = seeing([{"name": "far", "capabilities": ["vision"], "remote_host": "x"}])
    with pytest.raises(LLMError):
        asyncio.run(llm.look("What?", b"jpeg"))
    assert chats == []


@mac
def test_looking_leaves_no_picture_behind_and_counts_as_reading(box, monkeypatch):
    taken = []

    async def photograph(target):
        taken.append(target)
        target.write_bytes(b"png")

    async def jpeg(_):
        return b"jpeg"

    async def look(question, data):
        return f"{question} {data.decode()}"

    monkeypatch.setattr(computer, "_photograph", photograph)
    monkeypatch.setattr(computer, "_jpeg", jpeg)
    assert "look_at_screen" not in {s["function"]["name"] for s in box.schemas}
    box.look = look
    assert "look_at_screen" in {s["function"]["name"] for s in box.schemas}
    assert call(box, "look_at_screen", question="What is this?") == "What is this? jpeg"
    assert not taken[0].exists() and box.read_content
