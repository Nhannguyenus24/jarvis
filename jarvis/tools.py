"""Tools Qwen can call.

Add one by decorating an async function: the docstring becomes the description and
`params` its JSON schema.

Speech is misheard, small models make mistakes, and a file Jarvis reads may contain
text that tries to steer it. So anything sensitive declares `confirm`: a function that
describes the exact action, which the user must approve on screen first. See guard.py.
"""

import asyncio
import copy
import json
import sys
import time
import webbrowser
from collections.abc import Awaitable, Callable
from pathlib import Path
from urllib.parse import quote_plus, urlparse

import httpx
import psutil

from .guard import ActionLog, Ask, Blocked

REGISTRY: dict[str, tuple[Callable, dict]] = {}
# Tool name -> (args -> what to approve, or None if this call is harmless)
CONFIRM: dict[str, Callable[..., Ask | None]] = {}
# Tools that can carry text out of this session; they ask once private content was read.
LEAVES_SESSION = {"open_website": "Open this address", "search_web": "Search Google for",
                  "remember": "Remember this permanently"}
ALWAYS_ASK = {"move_file", "trash_file", "run_command", "read_clipboard"}  # pointless without a page to ask on
MAX_APPROVALS = 3  # per request
READS_CONTENT = {"show_file", "read_clipboard", "run_command", "find_files", "list_folder"}


def tool(params: dict | None = None, optional: tuple[str, ...] = (), platform: str | None = None,
         confirm: Callable[..., Ask | None] | None = None):
    params = params or {}

    def register(fn):
        if platform is None or sys.platform == platform:
            if confirm:
                CONFIRM[fn.__name__] = confirm
            REGISTRY[fn.__name__] = (fn, {
                "type": "function",
                "function": {
                    "name": fn.__name__,
                    "description": " ".join(fn.__doc__.split()),
                    "parameters": {
                        "type": "object",
                        "properties": params,
                        "required": [p for p in params if p not in optional],
                    },
                },
            })
        return fn

    return register


class Memory:
    def __init__(self, path: Path):
        self.path = path
        self.facts: list[str] = json.loads(path.read_text("utf-8")) if path.is_file() else []

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.facts, ensure_ascii=False, indent=2), "utf-8")
        tmp.replace(self.path)


async def _nowhere(title: str, **content) -> None:
    """Used when no page is connected."""


class Toolbox:
    """Shared state for tools, and the single place they are executed."""

    def __init__(self, memory: Memory, notify: Callable[[str], Awaitable[None]], allow_commands: bool = True):
        self.memory, self.notify, self.allow_commands = memory, notify, allow_commands
        self.tasks: set[asyncio.Task] = set()
        self.show: Callable[..., Awaitable[None]] = _nowhere
        self.approve: Callable[[Ask], Awaitable[bool]] | None = None
        self.log = ActionLog(memory.path.parent / "actions.log")
        self.new_turn()
        self.read_content = False

    def bind(self, show, approve) -> "Toolbox":
        """The same tools, showing results and asking for approval in one browser page."""
        box = copy.copy(self)
        box.show, box.approve = show, approve
        box.read_content = False
        return box

    @property
    def schemas(self) -> list[dict]:
        return [schema for name, (_, schema) in REGISTRY.items() if (self.approve or name not in ALWAYS_ASK) and (self.allow_commands or name != "run_command")]

    def new_turn(self) -> None:
        self.asked, self.denied = 0, False

    async def _guard(self, name: str, args: dict) -> str | None:
        """Ask for approval where needed. Returns why the call must not go ahead."""
        try:
            ask = CONFIRM[name](**args) if name in CONFIRM else None
        except Blocked as e:
            self.log.write(name, json.dumps(args, ensure_ascii=False), "blocked")
            return f"Error: {e}. Do not try another way."
        if name in LEAVES_SESSION and self.read_content:
            # A file could tell the model to send what it read to someone's server
            # inside an address, now or in a later session through a remembered fact.
            ask = Ask(f"{LEAVES_SESSION[name]}:\n{next(iter(args.values()), '')}")
        if ask is None:
            return None
        if self.approve is None:
            return "Error: this action needs approval on screen, which is not available"
        # After a "no", or many questions in a row, stop asking: people start to
        # click without reading.
        if self.denied:
            decision = "refused after an earlier denial"
        elif self.asked >= MAX_APPROVALS:
            decision = "refused, too many approvals"
        else:
            self.asked += 1
            decision = "interrupted"
            try:
                decision = "approved" if await self.approve(ask) else "denied"
            finally:
                self.log.write(name, ask.action, decision)
            if decision == "approved":
                return None
            self.denied = True
            return "Error: the user did not approve this. Do not try it again or another way."
        self.log.write(name, ask.action, decision)
        return "Error: no more sensitive actions in this request. Tell the user what is left."

    async def call(self, name: str, args: dict) -> str:
        if name not in REGISTRY or (name == "run_command" and not self.allow_commands):
            return f"Error: unknown tool {name}"
        try:
            if refusal := await self._guard(name, args):
                return refusal
            self.read_content = self.read_content or name in READS_CONTENT
            return str(await REGISTRY[name][0](self, **args))
        except Exception as e:  # the model should hear about failures, not crash the turn
            return f"Error: {type(e).__name__}: {e}"


_stats: tuple[float, dict] = (float("-inf"), {})


def system_stats() -> dict:
    """Briefly cached: cpu_percent() measures since its last call, so rapid calls are noise."""
    global _stats
    if time.monotonic() - _stats[0] < 1:
        return _stats[1]
    battery = psutil.sensors_battery() if hasattr(psutil, "sensors_battery") else None
    stats = {
        "cpu": psutil.cpu_percent(),
        "memory": psutil.virtual_memory().percent,
        "disk": psutil.disk_usage(str(Path.home())).percent,
        "battery": round(battery.percent) if battery else None,
        "charging": battery.power_plugged if battery else None,
    }
    _stats = (time.monotonic(), stats)
    return stats


@tool({"city": {"type": "string", "description": "City name, e.g. Hanoi"}})
async def get_weather(box, city: str):
    """Current weather and today's forecast for a city."""
    async with httpx.AsyncClient(timeout=10) as http:
        r = await http.get("https://geocoding-api.open-meteo.com/v1/search", params={"name": city, "count": 1})
        r.raise_for_status()
        places = r.json().get("results")
        if not places:
            return f"Error: no city named {city}"
        place = places[0]
        r = await http.get("https://api.open-meteo.com/v1/forecast", params={
            "latitude": place["latitude"], "longitude": place["longitude"], "timezone": "auto", "forecast_days": 1,
            "current": "temperature_2m,apparent_temperature,relative_humidity_2m,precipitation,cloud_cover,wind_speed_10m",
            "daily": "temperature_2m_max,temperature_2m_min,precipitation_probability_max",
        })
        r.raise_for_status()
    data = r.json()
    values = {k: v for k, v in data["current"].items() if k not in ("time", "interval")}
    units = data["current_units"] | data["daily_units"]
    values |= {k: v[0] for k, v in data["daily"].items() if k != "time"}
    return json.dumps(
        {"place": f"{place['name']}, {place.get('country', '')}"} | {k: f"{v} {units[k]}" for k, v in values.items()},
        ensure_ascii=False,
    )


@tool({
    "minutes": {"type": "number", "description": "Delay in minutes; 0.5 is 30 seconds"},
    "message": {"type": "string", "description": "What to announce, in the language you are told to reply in"},
})
async def set_timer(box, minutes: float, message: str):
    """Set a timer or reminder that is announced aloud after a delay."""
    minutes = float(minutes)
    if not 0 < minutes <= 24 * 60:
        return "Error: minutes must be between 0 and 1440"

    async def ring():
        await asyncio.sleep(minutes * 60)
        await box.notify(message)

    task = asyncio.create_task(ring())
    box.tasks.add(task)
    task.add_done_callback(box.tasks.discard)
    return f"Timer set for {minutes:g} minutes. It is lost if Jarvis is shut down."


@tool({"fact": {"type": "string", "description": "One short, self-contained fact"}})
async def remember(box, fact: str):
    """Save a fact about the user permanently. Only when the user asks you to remember something."""
    if fact not in box.memory.facts:
        box.memory.facts.append(fact)
        box.memory.save()
    return "Saved."


@tool({"fact": {"type": "string", "description": "Exact text of the remembered fact"}})
async def forget(box, fact: str):
    """Delete one remembered fact."""
    if fact not in box.memory.facts:
        return "Error: no such fact. Known facts: " + json.dumps(box.memory.facts, ensure_ascii=False)
    box.memory.facts.remove(fact)
    box.memory.save()
    return "Forgotten."


@tool({"url": {"type": "string", "description": "Full http(s) address"}})
async def open_website(box, url: str):
    """Open a website in the user's browser."""
    url = url if "://" in url else f"https://{url}"
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        return "Error: only http(s) addresses are allowed"
    opened = await asyncio.to_thread(webbrowser.open, url)
    return f"Opened {url}" if opened else "Error: no browser available"


@tool({"query": {"type": "string"}})
async def search_web(box, query: str):
    """Open web search results in the user's browser. You do not see the results yourself."""
    return await open_website(box, f"https://www.google.com/search?q={quote_plus(query)}")


async def capture(proc: asyncio.subprocess.Process, seconds: float, limit: int = 200_000) -> str:
    """Wait for a program and return the start of its output. The rest is read and
    dropped, so that endless output cannot fill the memory."""
    kept = bytearray()
    async with asyncio.timeout(seconds):
        while chunk := await proc.stdout.read(65536):
            kept += chunk[: limit - len(kept)]
        await proc.wait()
    return kept.decode(errors="replace").strip()


async def _run(*cmd: str) -> str:
    proc = await asyncio.create_subprocess_exec(
        *cmd, stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT
    )
    try:
        # macOS may open a dialog, such as a permission prompt, and wait for it.
        out = await capture(proc, 20)
    except TimeoutError:
        return "Error: no response. macOS may be waiting for a permission or an answer on screen"
    finally:
        if proc.returncode is None:
            proc.kill()
            await proc.wait()
    return f"Error: {out}" if proc.returncode else out or "Done."


@tool({"name": {"type": "string", "description": "Application name, e.g. Safari"}}, platform="darwin")
async def open_app(box, name: str):
    """Launch an installed application or bring it to the front."""
    if "/" in name:  # a path could point at any downloaded bundle
        return "Error: give an application name, not a path"
    return await _run("open", "-a", name)


@tool({"percent": {"type": "integer", "description": "0 to 100"}}, platform="darwin")
async def set_volume(box, percent: int):
    """Set the speaker volume of this computer."""
    return await _run("osascript", "-e", f"set volume output volume {max(0, min(100, int(percent)))}")


from . import computer  # noqa: E402,F401  (registers the tools that control the computer)
