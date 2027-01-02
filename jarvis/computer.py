"""Tools that act on this computer: files, windows, media, screenshots, commands."""

import asyncio
import base64
import contextlib
import json
import os
import re
import shutil
import signal
import tempfile
from datetime import datetime
from pathlib import Path

from .guard import Ask, check_command, check_folder, looks_secret
from .providers import without_keys
from .tools import _run, capture, tool

HOME = Path.home()
MAX_TEXT = 3000  # characters handed to the model
IMAGES = {".png": "png", ".jpg": "jpeg", ".jpeg": "jpeg", ".gif": "gif", ".webp": "webp"}
# Opening these runs code or installs something, unlike opening a document.
# Opened without asking. Everything else might run code: web pages, macros, installers, plug-ins.
DOCUMENTS = {".pdf", ".txt", ".md", ".log", ".csv", ".tsv", ".rtf", ".docx", ".xlsx", ".pptx", ".pages", ".numbers",
             ".key", ".odt", ".ods", ".odp", ".epub", ".png", ".jpg", ".jpeg", ".gif", ".webp", ".heic", ".tif",
             ".tiff", ".bmp", ".mp3", ".m4a", ".wav", ".aac", ".flac", ".aiff", ".mp4", ".mov", ".m4v", ".mkv",
             ".avi", ".webm"}


def private(path: Path) -> bool:
    """Hidden files and ~/Library hold keys, cookies and mail: off limits.
    Mac disks ignore case, so ~/library is the same folder."""
    parts = path.relative_to(HOME).parts
    return any(p.startswith(".") for p in parts) or parts[0].casefold() == "library"


def locate(path: str, must_exist: bool = True) -> Path:
    """Resolve a path the model gave, following links, and keep it inside the home folder."""
    p = Path(path).expanduser()
    p = (p if p.is_absolute() else HOME / p).resolve()
    if p == HOME or not p.is_relative_to(HOME) or private(p):
        raise ValueError("only visible files inside the home folder are allowed")
    if must_exist and not p.exists():
        raise ValueError(f"{path} does not exist. Use find_files to get the full path")
    return p


def short(path: Path) -> str:
    return "~/" + str(path.relative_to(HOME))


def script(source: str, *args: str) -> tuple[str, ...]:
    """AppleScript with values passed as arguments, never pasted into the source. The
    "--" matters: without it a value such as "-e ..." would be run as a script."""
    return ("osascript", "-e", f"on run argv\n{source}\nend run", "--", *args)


PATH = {"type": "string", "description": "Path, e.g. ~/Documents/plan.txt"}


@tool({
    "title": {"type": "string"},
    "content": {"type": "string", "description": "Markdown: headings, - lists, | tables | or plain text"},
})
async def show(box, title: str, content: str):
    """Display something on the user's screen: a list, table, plan, comparison, draft or any longer text."""
    await box.show(title, text=content)
    return "It is on screen."


@tool({"name": {"type": "string", "description": "Words from the file name"}})
async def find_files(box, name: str):
    """Find the user's files and folders by name. The results are also shown on screen."""
    if shutil.which("mdfind"):
        out = await _run("mdfind", "-onlyin", str(HOME), "-name", name)
        found = [Path(x) for x in out.splitlines() if x.startswith("/")]
    else:
        found = await asyncio.to_thread(_walk, name.lower())
    found = [p for p in found if p.is_relative_to(HOME) and not private(p) and p.exists()]
    found.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    if not found:
        return f"No files matching {name}"
    lines = [short(p) for p in found[:20]]
    await box.show(f"Files matching “{name}”", text="\n".join(f"- {x}" for x in lines))
    return json.dumps({"total": len(found), "newest_first": lines[:10]}, ensure_ascii=False)


def _walk(name: str) -> list[Path]:
    found = []
    for folder, dirs, files in os.walk(HOME):
        dirs[:] = [d for d in dirs if not d.startswith(".") and d not in ("node_modules", "Library")]
        found += [Path(folder) / x for x in dirs + files if name in x.lower()]
        if len(found) > 200:
            break
    return found


@tool({"path": {"type": "string", "description": "Folder, e.g. ~/Downloads"}})
async def list_folder(box, path: str):
    """List a folder, newest first. The result is also shown on screen."""
    folder = locate(path)
    if not folder.is_dir():
        return "Error: that is a file, not a folder"
    items = [p for p in folder.iterdir() if not p.name.startswith(".")]
    items.sort(key=lambda p: p.lstat().st_mtime, reverse=True)
    rows = [f"{p.name}{'/' if p.is_dir() else ''}" for p in items]
    await box.show(short(folder), text="\n".join(f"- {r}" for r in rows[:100]) or "Empty")
    return json.dumps({"total": len(rows), "newest_first": rows[:25]}, ensure_ascii=False)


def _confirm_secret(path: str) -> Ask | None:
    p = locate(path)
    return Ask(f"Show a file that may hold passwords or keys:\n{short(p)}") if looks_secret(p) else None


@tool({"path": PATH}, confirm=_confirm_secret)
async def show_file(box, path: str):
    """Read a text file, or look up an image, and show it on screen."""
    p = locate(path)
    if p.is_dir():
        return await list_folder(box, path)
    if kind := IMAGES.get(p.suffix.lower()):
        if p.stat().st_size > 15_000_000:
            return "Error: the image is too large to show here"
        data = base64.b64encode(p.read_bytes()).decode()
        await box.show(p.name, image=f"data:image/{kind};base64,{data}")
        return "The image is on screen. You cannot see it yourself."
    with p.open("rb") as f:
        raw = f.read(40_000)
    if b"\0" in raw:
        return "Error: not a text file. Use open_file to open it in its application"
    text = raw.decode("utf-8", errors="replace")
    await box.show(p.name, text=text, plain=True)
    return text[:MAX_TEXT] + ("\n[cut off here]" if len(text) > MAX_TEXT else "")


def _open_needs_approval(path: str) -> Ask | None:
    p = locate(path)
    # A folder with a suffix may be an application or another bundle.
    suffix = p.suffix.lower()
    harmless = suffix in DOCUMENTS | {""} if p.is_dir() else suffix in DOCUMENTS and not os.access(p, os.X_OK)
    if not harmless:
        return Ask(f"Open a file that may run code:\n{short(p)}", ("Only approve if you know where this file came from",))
    return None


@tool({"path": PATH}, platform="darwin", confirm=_open_needs_approval)
async def open_file(box, path: str):
    """Open a file or folder in its usual application."""
    return await _run("open", str(locate(path)))


@tool({"title": {"type": "string"}, "text": {"type": "string"}})
async def write_note(box, title: str, text: str):
    """Save a new text note or draft to the user's Documents/Jarvis folder and show it."""
    folder = HOME / "Documents" / "Jarvis"
    folder.mkdir(parents=True, exist_ok=True)
    name = re.sub(r"[^\w\- ]+", "", title).strip()[:80] or "Note"
    n = 1
    while True:
        target = folder / (f"{name}.md" if n == 1 else f"{name} {n}.md")
        try:
            with target.open("x", encoding="utf-8") as f:  # never overwrites
                f.write(text)
            break
        except FileExistsError:
            n += 1
    await box.show(title, text=text)
    return f"Saved as {short(target)}"


def _destination(source: Path, destination: str) -> Path:
    target = locate(destination, must_exist=False)
    target = target / source.name if target.is_dir() else target
    if target.exists():
        raise ValueError(f"{short(target)} already exists")
    if not target.parent.is_dir():
        raise ValueError(f"the folder {short(target.parent)} does not exist")
    return target


def _describe_move(source: str, destination: str) -> Ask:
    p = locate(source)
    check_folder(p, HOME)
    return Ask(f"Move or rename:\n{short(p)}\n→ {short(_destination(p, destination))}")


@tool({"source": PATH, "destination": {"type": "string", "description": "New path or target folder"}},
      confirm=_describe_move)
async def move_file(box, source: str, destination: str):
    """Move or rename a file or folder."""
    p = locate(source)
    target = _destination(p, destination)
    await asyncio.to_thread(shutil.move, p, target)
    return f"Moved to {short(target)}"


def _describe_trash(path: str) -> Ask:
    p = locate(path)
    check_folder(p, HOME)
    if p.is_dir():
        return Ask(f"Move to the Trash:\n{short(p)}/", (f"A folder with {len(list(p.iterdir()))} items in it",))
    return Ask(f"Move to the Trash:\n{short(p)}")


@tool({"path": PATH}, platform="darwin", confirm=_describe_trash)
async def trash_file(box, path: str):
    """Move a file or folder to the Trash."""
    out = await _run(*script('tell application "Finder" to delete (POSIX file (item 1 of argv) as alias)',
                             str(locate(path))))
    return out if out.startswith("Error") else "Moved to the Trash."


@tool({"command": {"type": "string", "description": "A shell command, run in the home folder"}},
      confirm=check_command)
async def run_command(box, command: str):
    """Run a shell command when no other tool fits. The output is also shown on screen.
    Anything it leaves in the background is stopped."""
    proc = await asyncio.create_subprocess_shell(
        command, cwd=HOME, stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT, start_new_session=True, env=without_keys(os.environ))
    try:
        out = await capture(proc, 60)
    except TimeoutError:
        return "Error: stopped after 60 seconds"
    finally:
        # Leave nothing running that the user can no longer see. macOS reports
        # PermissionError for a group that has already ended.
        with contextlib.suppress(ProcessLookupError, PermissionError):
            os.killpg(proc.pid, signal.SIGKILL)
        await proc.wait()
    await box.show(f"$ {command}", text=out[:40_000] or "(no output)", plain=True)
    status = f"Error: exit code {proc.returncode}\n" if proc.returncode else ""
    return status + (out[:MAX_TEXT] or "Done, no output.")


async def _photograph(target: Path) -> None:
    # Without the permission macOS takes the picture anyway, but leaves the windows out.
    allowed = await _run("osascript", "-l", "JavaScript", "-e",
                         'ObjC.import("CoreGraphics"); for (const f of ["Preflight", "Request"]) '
                         'ObjC.bindFunction(`CG${f}ScreenCaptureAccess`, ["bool", []]); '
                         '$.CGPreflightScreenCaptureAccess() || $.CGRequestScreenCaptureAccess() ? "yes" : "no"')
    if allowed == "no":
        raise PermissionError("allow Screen Recording in System Settings, Privacy & Security, for the application "
                              "that runs Jarvis, then restart it")
    out = await _run("screencapture", "-x", "-m", str(target))
    if not target.is_file():
        raise RuntimeError(f"no screenshot was taken. {out}")


async def _jpeg(picture: Path) -> bytes:
    """A smaller copy, for the page and the model."""
    with tempfile.TemporaryDirectory(prefix="jarvis-") as tmp:
        small = Path(tmp) / "s.jpg"
        await _run("sips", "-Z", "1600", "-s", "format", "jpeg", str(picture), "--out", str(small))
        return small.read_bytes()


async def _show_jpeg(box, title: str, data: bytes) -> None:
    await box.show(title, image=f"data:image/jpeg;base64,{base64.b64encode(data).decode()}")


@tool(platform="darwin")
async def take_screenshot(box):
    """Take a screenshot, save it in Pictures/Jarvis and show it. Use look_at_screen to find out what is on it."""
    folder = HOME / "Pictures" / "Jarvis"
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"Screenshot {datetime.now():%Y-%m-%d %H.%M.%S}.png"
    await _photograph(target)
    await _show_jpeg(box, target.name, await _jpeg(target))
    return f"Saved as {short(target)} and shown on screen."


@tool({"question": {"type": "string", "description": "What to find out, in full, e.g. What does the error message say?"}},
      platform="darwin")
async def look_at_screen(box, question: str):
    """See the user's screen and answer a question about it: an error, a window, a text. Nothing is saved."""
    if box.look is None:
        return "Error: looking at the screen is turned off"
    with tempfile.TemporaryDirectory(prefix="jarvis-") as tmp:
        picture = Path(tmp) / "screen.png"
        await _photograph(picture)
        data = await _jpeg(picture)
    await _show_jpeg(box, "What I am looking at", data)
    return await box.look(question, data)


@tool({"name": {"type": "string", "description": "Application name"}}, platform="darwin")
async def quit_app(box, name: str):
    """Close an application. It will ask about unsaved work itself."""
    # AppleScript opens a "Where is ...?" dialog for unknown names, so check first.
    if "/" in name or (await _run("open", "-Ra", name)).startswith("Error"):
        return f"Error: no application named {name}"
    return await _run(*script(
        "if application (item 1 of argv) is running then\n"
        "tell application (item 1 of argv) to quit\nelse\nerror \"it is not running\"\nend if", name))


@tool({"action": {"type": "string", "enum": ["play", "pause", "next", "previous"]}}, platform="darwin")
async def control_music(box, action: str):
    """Control music playback in Spotify or Apple Music."""
    verbs = {"play": "play", "pause": "pause", "next": "next track", "previous": "previous track"}
    if action not in verbs:
        return "Error: action must be play, pause, next or previous"
    return await _run("osascript", "-e", f"""
        if application "Spotify" is running then
            tell application "Spotify" to {verbs[action]}
        else
            tell application "Music" to {verbs[action]}
        end if""")


@tool({"position": {"type": "string", "enum": ["left", "right", "full"]}}, platform="darwin")
async def arrange_window(box, position: str):
    """Move the front window to the left half, right half or the whole screen."""
    if position not in ("left", "right", "full"):
        return "Error: position must be left, right or full"
    return await _run(*script("""
        tell application "Finder" to set {x0, y0, x1, y1} to bounds of window of desktop
        set w to x1 - x0
        set h to y1 - y0 - 30
        set x to x0
        if item 1 of argv is not "full" then set w to w div 2
        if item 1 of argv is "right" then set x to x0 + w
        tell application "System Events" to tell (first process whose frontmost is true)
            set position of front window to {x, y0 + 30}
            set size of front window to {w, h}
        end tell""", position))


@tool({"text": {"type": "string"}}, platform="darwin")
async def copy_to_clipboard(box, text: str):
    """Put text on the clipboard, ready to paste."""
    proc = await asyncio.create_subprocess_exec("pbcopy", stdin=asyncio.subprocess.PIPE)
    await proc.communicate(text.encode())
    return "Copied."


@tool(platform="darwin", confirm=lambda: Ask("Read the text on your clipboard"))
async def read_clipboard(box):
    """Read the text on the clipboard. Only when the user refers to it."""
    text = await _run("pbpaste")
    return text[:MAX_TEXT]


@tool({"dark": {"type": "boolean"}}, platform="darwin")
async def set_dark_mode(box, dark: bool):
    """Switch the computer between dark mode and light mode."""
    value = "true" if dark is True or str(dark).lower() == "true" else "false"
    return await _run("osascript", "-e",
                      f'tell application "System Events" to tell appearance preferences to set dark mode to {value}')


@tool(platform="darwin")
async def turn_off_display(box):
    """Turn the display off, which also locks the computer if it is set to require a password."""
    return await _run("pmset", "displaysleepnow")
