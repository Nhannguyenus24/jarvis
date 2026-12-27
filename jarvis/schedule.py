"""Timers and routines that survive a restart, and the everyday words for dates and times."""

import asyncio
import json
import re
import time
from datetime import date, datetime, timedelta
from pathlib import Path

WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
MAX_ITEMS = 50
LATE = 120  # seconds after which an announcement says it is late
CATCH_UP = 3 * 3600  # a routine missed by more than this is skipped until its next day


def parse_time(text: str) -> tuple[int, int]:
    """17:30, 5pm, 5:30 PM, 8"""
    m = re.fullmatch(r"\s*(\d{1,2})(?:[:.h](\d{2}))?(?::\d{2})?\s*([ap])?\.?(?:m\.?)?\s*", str(text).lower())
    hour, minute = (int(m[1]), int(m[2] or 0)) if m else (99, 0)
    if m and m[3]:
        hour = hour % 12 + (12 if m[3] == "p" else 0) if 1 <= hour <= 12 else 99
    if hour > 23 or minute > 59:
        raise ValueError(f"{text!r} is not a time. Use HH:MM, such as 17:30")
    return hour, minute


def parse_day(text: str, today: date) -> date:
    """today, tomorrow, a weekday (the next one, or today) or YYYY-MM-DD"""
    word = str(text or "today").strip().lower().removeprefix("next ").removeprefix("this ")
    if word in ("today", "tonight"):
        return today
    if word == "tomorrow":
        return today + timedelta(1)
    if word in WEEKDAYS:
        return today + timedelta((WEEKDAYS.index(word) - today.weekday()) % 7)
    try:
        return date.fromisoformat(word)
    except ValueError:
        raise ValueError(f"{text!r} is not a day. Use today, tomorrow, a weekday or YYYY-MM-DD") from None


def parse_moment(day: str, clock: str, now: datetime) -> datetime:
    moment = datetime.combine(parse_day(day, now.date()), datetime.min.time()).replace(
        **dict(zip(("hour", "minute"), parse_time(clock))))
    # "Friday at 9", said on a Friday afternoon, means next week.
    if moment <= now and any(d in str(day).lower() for d in WEEKDAYS):
        moment += timedelta(7)
    return moment


def parse_repeat(text: str) -> list[int]:
    """Days of the week, Monday being 0. Empty means once."""
    words = str(text or "once").lower()
    if words.strip() in ("once", "none", "no", "never"):
        return []
    if re.search(r"every ?day|daily|all", words):
        return list(range(7))
    days = {i for i, name in enumerate(WEEKDAYS) if name[:3] in re.findall(r"\b[a-z]{3}", words)}
    days |= set(range(5)) if "weekday" in words else set()
    days |= {5, 6} if "weekend" in words else set()
    if not days:
        raise ValueError(f"{text!r} is not a repeat. Use once, every day, weekdays, weekends or names of days")
    return sorted(days)


def next_run(clock: str, days: list[int], after: datetime) -> float:
    hour, minute = parse_time(clock)
    for offset in range(9):
        moment = (after + timedelta(offset)).replace(hour=hour, minute=minute, second=0, microsecond=0)
        if moment > after and (not days or moment.weekday() in days):
            return moment.timestamp()
    raise ValueError("no such day")


def describe_repeat(days: list[int]) -> str:
    if not days:
        return "once"
    named = {tuple(range(7)): "every day", tuple(range(5)): "weekdays", (5, 6): "weekends"}
    return named.get(tuple(days)) or ", ".join(WEEKDAYS[d].capitalize() for d in days)


class Schedule:
    """Stored as {id, at, message, time, days}. `time` and `days` are only set for routines."""

    def __init__(self, path: Path):
        self.path = path
        self.changed = asyncio.Event()
        self.items: list[dict] = json.loads(path.read_text("utf-8")) if path.is_file() else []

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.items, ensure_ascii=False, indent=2), "utf-8")
        tmp.replace(self.path)
        self.changed.set()

    def add(self, message: str, at: float, clock: str = "", days: list[int] | None = None) -> dict:
        if len(self.items) >= MAX_ITEMS:
            raise ValueError("there are too many timers and routines already")
        item = {"id": max((i["id"] for i in self.items), default=0) + 1, "at": at, "message": message[:300],
                "time": clock, "days": days or []}
        self.items.append(item)
        self._save()
        return item

    def remove(self, item: dict) -> None:
        self.items.remove(item)
        self._save()

    def find(self, what: str) -> list[dict]:
        """By number, or by words from the message."""
        what = str(what).strip().lower().lstrip("#")
        return [i for i in self.items if str(i["id"]) == what] or [
            i for i in self.items if what and what in i["message"].lower()]

    def due(self, now: float | None = None) -> list[tuple[dict, bool]]:
        """Take what is due, with whether it is late. Routines move on to their next day."""
        now = time.time() if now is None else now
        ready, changed = [], False
        for item in [i for i in self.items if i["at"] <= now]:
            late, changed = now - item["at"], True
            if not item["days"] or late <= CATCH_UP:
                ready.append((dict(item), late > LATE))
            if item["days"]:
                item["at"] = next_run(item["time"], item["days"], datetime.fromtimestamp(now))
            else:
                self.items.remove(item)
        if changed:
            self._save()
        return ready

    def wait(self) -> float:
        """Seconds until the next item. Short, because the clock stands still while a laptop sleeps."""
        return max(0.05, min([20.0, *(i["at"] - time.time() for i in self.items)]))
