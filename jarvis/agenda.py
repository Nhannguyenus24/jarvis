"""Calendar, reminders and the daily briefing.

macOS grants calendar access to applications that explain why they need it, which a
terminal usually does not. So a tiny helper application is built on this computer with
the tools of macOS. It asks for the permission in its own name and holds it alone:
other programs in the terminal do not get your calendar along with Jarvis.
"""

import asyncio
import hashlib
import json
import shutil
import tempfile
from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta
from pathlib import Path

from .config import Config
from .guard import Ask
from .schedule import parse_day, parse_moment
from .tools import _run, forecast, system_stats, tool

SOURCE = Path(__file__).with_name("calendar.js")
APP = "Jarvis Calendar.app"
WHY = "So Jarvis can tell you what is on your calendar and reminders, and add entries you approve."
NOT_ALLOWED = ("macOS has not allowed Jarvis Calendar to use this. Answer the question on screen, or allow it in "
               "System Settings, Privacy & Security")
DAY = {"type": "string", "description": "today, tomorrow, a weekday, or YYYY-MM-DD"}
CLOCK = {"type": "string", "description": "24-hour time, HH:MM"}


async def _helper(folder: Path) -> Path:
    """Build the helper once. A rebuilt application loses its permission, so only when it changed."""
    stamp = hashlib.sha256(SOURCE.read_bytes() + WHY.encode()).hexdigest()
    app, mark = folder / APP, folder / "calendar-helper"
    if app.is_dir() and mark.is_file() and mark.read_text() == stamp:
        return app
    folder.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        new = Path(tmp) / APP
        info = str(new / "Contents" / "Info.plist")
        steps = [("osacompile", "-l", "JavaScript", "-o", str(new), str(SOURCE))]
        # Keep only the two permissions it needs from the long list every applet comes with.
        steps += [("plutil", "-remove", f"NS{x}UsageDescription", info) for x in (
            "AppleEvents", "AppleMusic", "Camera", "Contacts", "HomeKit", "Microphone", "PhotoLibrary", "Siri",
            "SystemAdministration")]
        steps += [("plutil", "-replace", f"NS{x}UsageDescription", "-string", WHY, info) for x in (
            "Calendars", "CalendarsFullAccess", "Reminders", "RemindersFullAccess")]
        steps += [("plutil", "-replace", "CFBundleIdentifier", "-string", "local.jarvis.calendar", info),
                  ("plutil", "-replace", "LSUIElement", "-bool", "true", info),
                  ("codesign", "--force", "--sign", "-", str(new))]
        for step in steps:
            out = await _run(*step)
            if out.startswith("Error") and "-remove" not in step:
                raise RuntimeError(f"the calendar helper could not be built: {out}")
        if app.exists():
            shutil.rmtree(app)
        new.rename(app)
    mark.write_text(stamp)
    return app


async def ask_calendar(config: Config, request: dict) -> dict:
    app = await _helper(config.data_path)
    with tempfile.TemporaryDirectory(prefix="jarvis-") as tmp:  # readable only by this user
        (Path(tmp) / "request.json").write_text(json.dumps(request), "utf-8")
        out = await _run("open", "-W", "-n", "-g", str(app), "--args", tmp, seconds=100)
        response = Path(tmp) / "response.json"
        if not response.is_file():
            raise RuntimeError(f"the calendar did not answer. {out if out.startswith('Error') else ''}".strip())
        answer = json.loads(response.read_text("utf-8"))
    if answer.get("denied"):
        raise RuntimeError(NOT_ALLOWED)
    if answer.get("error"):
        raise RuntimeError(answer["error"])
    return answer


async def read_agenda(config: Config, day: str, now: datetime) -> dict:
    start = datetime.combine(parse_day(day, now.date()), datetime.min.time())
    end = start + timedelta(1)
    found = await ask_calendar(config, {"op": "agenda", "from": start.timestamp(), "to": end.timestamp() - 1})
    out = {}
    if "events" in found:
        out["events"] = [
            {"title": e["title"], "time": "all day" if e["all_day"] else _span(e["start"], e["end"], start)}
            | ({"where": e["location"]} if e["location"] else {})
            for e in sorted(found["events"], key=lambda e: (not e["all_day"], e["start"]))]
    if "reminders" in found:
        out["reminders"] = [{"title": r["title"], "due": _due(r, start)}
                            for r in sorted(found["reminders"], key=lambda r: r["due"])]
    return out


def _span(start: float, end: float, day: datetime) -> str:
    a, b = datetime.fromtimestamp(start), datetime.fromtimestamp(end)
    first = f"{a:%H:%M}" if a.date() == day.date() else f"since {a.day} {a:%B}"
    last = f"{b:%H:%M}" if b.date() == a.date() or b.date() == day.date() else f"until {b.day} {b:%B}"
    return f"{first} to {last}"


def _due(reminder: dict, day: datetime) -> str:
    due = datetime.fromtimestamp(reminder["due"])
    if due.date() < day.date():
        return f"overdue since {due.day} {due:%B}"
    return f"{due:%H:%M}" if reminder["timed"] else "any time"


def _table(agenda: dict) -> str:
    parts = []
    for key, name, column in (("events", "Events", "time"), ("reminders", "Reminders", "due")):
        if key not in agenda:
            parts.append(f"## {name}\nNot allowed yet in System Settings, Privacy & Security")
        elif not agenda[key]:
            parts.append(f"## {name}\nNothing")
        else:
            parts.append(f"## {name}\n" + "\n".join(
                f"- {x[column]}: {' '.join(x['title'].split())}" for x in agenda[key]))
    return "\n\n".join(parts)


@tool({"day": DAY}, platform="darwin")
async def get_agenda(box, day: str = "today"):
    """The user's calendar events and due reminders for one day. Also shown on screen."""
    now = datetime.now()
    agenda = await read_agenda(box.config, day, now)
    if not agenda:
        return f"Error: {NOT_ALLOWED}"
    date = parse_day(day, now.date())
    await box.show(f"{date:%A} {date.day} {date:%B}", text=_table(agenda))
    missing = [k for k in ("events", "reminders") if k not in agenda]
    return json.dumps({"day": f"{date:%A %Y-%m-%d}"} | agenda | ({"no permission for": missing} if missing else {}),
                      ensure_ascii=False)


def _title(text: str) -> str:
    title = " ".join(str(text).split())
    if not 0 < len(title) <= 200:
        raise ValueError("the title must have 1 to 200 characters")
    return title


def _event(title: str, day: str, time: str, minutes: float = 60) -> tuple[str, datetime, datetime]:
    if not 0 < float(minutes) <= 24 * 60:
        raise ValueError("minutes must be between 1 and 1440")
    start = parse_moment(day, time, datetime.now())
    return _title(title), start, start + timedelta(minutes=float(minutes))


def _confirm_event(**args) -> Ask:
    title, start, end = _event(**args)
    past = ("This is in the past",) if start < datetime.now() else ()
    return Ask(f"Add to your calendar:\n{title}\n{start:%A} {start.day} {start:%B %Y}, {start:%H:%M} to {end:%H:%M}", past)


@tool({"title": {"type": "string"}, "day": DAY, "time": CLOCK,
       "minutes": {"type": "number", "description": "Length, 60 if not said"}},
      platform="darwin", confirm=_confirm_event, optional=("minutes",))
async def add_event(box, title: str, day: str, time: str, minutes: float = 60):
    """Add an appointment to the user's calendar."""
    title, start, end = _event(title, day, time, minutes)
    await ask_calendar(box.config, {"op": "add_event", "title": title, "start": start.timestamp(), "end": end.timestamp()})
    return f"Added {title} on {start:%A %Y-%m-%d at %H:%M}."


def _reminder(text: str, day: str = "", time: str = "") -> tuple[str, datetime | None]:
    if not day and not time:
        return _title(text), None
    due = parse_moment(day or "today", time or "09:00", datetime.now())
    if due < datetime.now():
        raise ValueError(f"{due:%A %H:%M} has already passed. Ask the user which day they mean")
    return _title(text), due


def _confirm_reminder(**args) -> Ask:
    title, due = _reminder(**args)
    return Ask(f"Add to your reminders:\n{title}\n"
               + (f"{due:%A} {due.day} {due:%B %Y}, {due:%H:%M}" if due else "No date"))


@tool({"text": {"type": "string", "description": "What to remind the user of"}, "day": DAY,
       "time": {"type": "string", "description": "24-hour time, HH:MM. Leave out if the user named no time"}},
      platform="darwin", confirm=_confirm_reminder, optional=("day", "time"))
async def add_reminder(box, text: str, day: str = "", time: str = ""):
    """Add something to the user's Reminders app, for "remind me to ..." or a to-do. It also reaches their phone."""
    title, due = _reminder(text, day, time)
    await ask_calendar(box.config, {"op": "add_reminder", "title": title, "due": due.timestamp() if due else None})
    return f"Reminder saved: {title}" + (f", {due:%A %Y-%m-%d at %H:%M}." if due else ".")


def _count(n: int, thing: str) -> str:
    return f"{'one' if n == 1 else n} {thing}{'' if n == 1 else 's'}"


async def briefing_text(config: Config, now: datetime | None = None) -> tuple[str, str]:
    """What to say and what to show. Put together without the language model, so that it
    is always correct and text inside an event cannot steer Jarvis."""
    now = now or datetime.now()
    greeting = "Good morning" if now.hour < 12 else "Good afternoon" if now.hour < 18 else "Good evening"
    say = [f"{greeting}, {config.address}. It is {now:%A}, {now.day} {now:%B}."]
    page = []

    async def quietly(job: Awaitable):
        try:
            return await job
        except Exception as e:
            return e

    async def nothing():
        return None

    weather, agenda = await asyncio.gather(
        quietly(forecast(config.city) if config.city else nothing()),
        quietly(read_agenda(config, "today", now) if "get_agenda" in _tools() else nothing()))
    if isinstance(weather, dict):
        say.append(f"In {weather['name']}, {weather['low']:.0f} to {weather['high']:.0f} degrees with a "
                   f"{weather['rain']:.0f}% chance of rain.")
        page.append(f"## Weather\n{weather['name']}: {weather['low']:.0f} to {weather['high']:.0f} °C, "
                    f"rain {weather['rain']:.0f}%")
    elif config.city:
        page.append("## Weather\nNot available right now")
    else:
        page.append("## Weather\nSet `city` in jarvis.toml to hear the forecast")
    if isinstance(agenda, dict):
        if (events := agenda.get("events")) is not None:
            timed = next((e for e in events if e["time"] != "all day"), None)
            say.append(f"You have {_count(len(events), 'event')} today"
                       + (f"; {'it' if len(events) == 1 else 'the first'} is {timed['title']}, {timed['time']}."
                          if timed else f": {events[0]['title']}.") if events else "Your calendar is clear.")
        if reminders := agenda.get("reminders"):
            say.append(f"{_count(len(reminders), 'reminder').capitalize()} due, "
                       f"{'namely' if len(reminders) == 1 else 'starting with'} {reminders[0]['title']}.")
        page.append(_table(agenda))
    elif agenda is not None:
        page.append(f"## Calendar\nNot available: {agenda}")
    for warning in warnings(system_stats()).values():
        say.append(warning)
        page.append(f"## This computer\n{warning}")
    return " ".join(say), "\n\n".join(page)


def _tools() -> dict:
    from .tools import REGISTRY
    return REGISTRY


def warnings(stats: dict) -> dict[str, str]:
    """What is worth mentioning about this computer without being asked."""
    found = {}
    if stats["battery"] is not None and stats["battery"] <= 20 and not stats["charging"]:
        found["battery"] = f"The battery is at {stats['battery']}% and not charging."
    if stats["disk"] >= 95:
        found["disk"] = f"The disk is {stats['disk']:.0f}% full."
    return found


@tool()
async def briefing(box):
    """The daily briefing: weather, today's events, reminders and warnings. Also shown on screen."""
    say, page = await briefing_text(box.config)
    await box.show("Briefing", text=page)
    return f"It is on screen. Tell the user in your own words: {say}"
