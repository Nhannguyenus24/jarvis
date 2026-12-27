"""The menu bar application."""

import json
import plistlib
import shutil
import subprocess
import sys

import pytest

from jarvis import menubar
from jarvis.config import Config

mac = pytest.mark.skipif(sys.platform != "darwin" or not shutil.which("xcrun"), reason="needs macOS and swiftc")


@mac
def test_it_is_built_once_and_leaves_other_applications_alone(tmp_path):
    values = menubar.settings(Config(data_dir=str(tmp_path), search="tavily", search_key="k3y"), "jarvis.toml")
    app = menubar.build(tmp_path / "Apps", values)
    assert subprocess.run(["codesign", "--verify", "--strict", app]).returncode == 0
    saved = json.loads((app / "Contents" / "Resources" / "settings.json").read_text())
    assert saved == values and "k3y" not in str(saved)
    program = app / "Contents" / "MacOS" / "Jarvis"
    before = program.stat().st_mtime_ns
    assert menubar.build(tmp_path / "Apps", values) == app and program.stat().st_mtime_ns == before
    assert [p.name for p in app.parent.iterdir()] == ["Jarvis.app"]

    plist = app / "Contents" / "Info.plist"
    plist.write_bytes(plistlib.dumps({"CFBundleIdentifier": "com.example.jarvis"}))
    with pytest.raises(RuntimeError, match="another application"):
        menubar.build(tmp_path / "Apps", values | {"url": "http://localhost:1"})
    assert program.exists()


def test_the_page_and_the_application_agree():
    page = (menubar.SOURCE.parent / "web" / "app.js").read_text("utf-8")
    source = menubar.SOURCE.read_text("utf-8")
    assert "messageHandlers?.jarvis?.postMessage" in page and 'name: "jarvis"' in source
    html = (menubar.SOURCE.parent / "web" / "index.html").read_text("utf-8")
    for name in ("mic", "stop"):
        assert f"getElementById('{name}')" in source and f'id="{name}"' in html


def test_elsewhere_it_says_so(monkeypatch, capsys):
    monkeypatch.setattr(menubar.sys, "platform", "linux")
    assert menubar.install(Config(), "jarvis.toml") == 1 and "only for macOS" in capsys.readouterr().out
