"""The access key: only pages the user opened from this computer may talk to Jarvis.

Without it, any program able to reach the port could give orders and approve them.
A program running as the same user can read the key, as it can read everything else.
"""

import html
import json
import os
import secrets
import subprocess
import sys
import webbrowser
from pathlib import Path

from .config import Config


def _write_private(path: Path, text: str) -> None:
    """Create a file only this user can read. The mode applies before the content exists."""
    tmp = path.with_name(f"{path.name}.{secrets.token_hex(4)}.tmp")
    with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as f:
        f.write(text)
    tmp.replace(path)


def access_key(folder: Path) -> str:
    """The key, kept across restarts so that open pages reconnect by themselves."""
    path = folder / "key"
    if path.is_file() and (key := path.read_text("utf-8").strip()):
        return key
    folder.mkdir(parents=True, exist_ok=True)
    key = secrets.token_urlsafe(32)
    _write_private(path, key)
    return key


def address(config: Config) -> str:
    return f"http://{'localhost' if config.host == '127.0.0.1' else config.host}:{config.port}"


def private_link(config: Config) -> str:
    # What follows # stays in the browser; it is never sent or logged.
    return f"{address(config)}/#key={access_key(config.data_path)}"


def open_page(config: Config) -> bool:
    """Open the HUD without putting the link in a program's arguments, where other
    users could see it in the list of running programs."""
    link = private_link(config)
    if sys.platform == "darwin":  # browsers there ignore a local file opened by script
        script = f"open location {json.dumps(link)}"
        return subprocess.run(["osascript"], input=script, text=True, capture_output=True).returncode == 0
    page = config.data_path.resolve() / "open.html"
    script = json.dumps(link).replace("<", "\\u003c")
    _write_private(page, f'<!doctype html><meta charset="utf-8"><title>Jarvis</title>'
                         f'<script>location.replace({script})</script><a href="{html.escape(link)}">Open Jarvis</a>')
    return webbrowser.open(page.as_uri())
