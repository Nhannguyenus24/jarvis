"""`jarvis app`: Jarvis in the macOS menu bar, listening without a browser or a terminal.

Built on this computer with Apple's Swift compiler, so there is no program to download and
trust. It has its own permissions: the microphone and whatever tools need are granted to
Jarvis, not to the terminal.
"""

import hashlib
import json
import os
import plistlib
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from .access import address
from .config import Config

SOURCE = Path(__file__).with_name("menubar.swift")
APP = "Jarvis.app"
IDENTIFIER = "local.jarvis.menubar"


def settings(config: Config, config_file: str) -> dict:
    return {
        "command": [sys.executable, "-m", "jarvis", "run", "--no-browser", "--config", str(Path(config_file).resolve())],
        "folder": str(Path.home()), "path": os.environ.get("PATH", os.defpath), "url": address(config),
        "key": str(config.data_path.resolve() / "key"), "log": str(config.data_path.resolve() / "jarvis.log"),
    }


def info() -> dict:
    return {
        "CFBundleIdentifier": IDENTIFIER, "CFBundleName": "Jarvis", "CFBundleExecutable": "Jarvis",
        "CFBundlePackageType": "APPL", "CFBundleShortVersionString": "1.0", "LSMinimumSystemVersion": "14.0",
        "LSUIElement": True,  # in the menu bar only, not in the Dock
        "NSAppTransportSecurity": {"NSAllowsLocalNetworking": True},
        "NSMicrophoneUsageDescription": "So Jarvis can hear you. Speech is recognised on this computer.",
        "NSAppleEventsUsageDescription": "So Jarvis can control music, windows and other applications when you ask.",
    }


def build(folder: Path, values: dict) -> Path:
    """Build the application. A rebuilt one loses its permissions, so only when something changed."""
    app = folder / APP
    stamp = hashlib.sha256(SOURCE.read_bytes() + json.dumps([values, info()], sort_keys=True).encode()).hexdigest()
    mark = app / "Contents" / "Resources" / "stamp"
    if mark.is_file() and mark.read_text() == stamp:
        return app
    if app.exists():
        plist = app / "Contents" / "Info.plist"
        if not plist.is_file() or plistlib.loads(plist.read_bytes()).get("CFBundleIdentifier") != IDENTIFIER:
            raise RuntimeError(f"{app} is another application, so it was left alone")
    if subprocess.run(["xcrun", "--find", "swiftc"], capture_output=True).returncode:
        raise RuntimeError("Apple's developer tools are needed to build the application. Run: xcode-select --install")
    folder.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=folder, prefix=".jarvis-") as tmp:
        new = Path(tmp) / APP
        contents = new / "Contents"
        (contents / "MacOS").mkdir(parents=True)
        (contents / "Resources").mkdir()
        (contents / "Info.plist").write_bytes(plistlib.dumps(info()))
        (contents / "Resources" / "settings.json").write_text(json.dumps(values), "utf-8")
        (contents / "Resources" / "stamp").write_text(stamp)
        for step in (["xcrun", "swiftc", "-O", "-swift-version", "5", "-o", str(contents / "MacOS" / "Jarvis"), str(SOURCE)],
                     ["codesign", "--force", "--sign", "-", str(new)]):
            done = subprocess.run(step, capture_output=True, text=True)
            if done.returncode:
                raise RuntimeError(f"the application could not be built: {done.stderr.strip()[-1500:]}")
        if app.exists():
            shutil.rmtree(app)
        new.rename(app)
    return app


def install(config: Config, config_file: str) -> int:
    if sys.platform != "darwin":
        print("The menu bar application is only for macOS.")
        return 1
    ignored = sorted(k for k in os.environ if k.startswith("JARVIS_"))
    if ignored:
        print(f"Note: the application reads {config_file}, not the environment ({', '.join(ignored)}).")
    folder = Path.home() / "Applications"
    print("Building Jarvis.app ...")
    try:
        app = build(folder, settings(config, config_file))
    except RuntimeError as e:
        print(e)
        return 1
    # A running one would keep the old program.
    running = ["-f", f"^{re.escape(str(app))}/Contents/MacOS/Jarvis"]
    subprocess.run(["pkill", "-TERM", *running], capture_output=True)
    for _ in range(80):  # it first ends its server
        if subprocess.run(["pgrep", *running], capture_output=True).returncode:
            break
        time.sleep(0.1)
    opened = subprocess.run(["open", str(app)], capture_output=True, text=True)
    if opened.returncode:
        print(opened.stderr.strip())
        return 1
    print(f"Jarvis is in the menu bar, from {app}\n"
          "To start it with your Mac, add it under System Settings, General, Login Items.")
    return 0
