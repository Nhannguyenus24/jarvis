"""Rules for sensitive actions: what is refused, what gets a warning, and a log.

The approval click is the real protection. These patterns are a second line that
catches mistakes; a determined command can be written to slip past any list, so
never use them as a reason to skip approval.
"""

import json
import logging
import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

log = logging.getLogger("jarvis")


class Blocked(ValueError):
    """Refused outright; approval is not offered."""


@dataclass
class Ask:
    """An action to approve. Warnings make the approval slower and more prominent."""
    action: str
    warnings: tuple[str, ...] = ()


# A command starts at the beginning, after a separator, or behind a wrapper such as xargs.
_WRAPPER = (r"\b(?:xargs|exec|env|nohup|nice|time|then|else|do|command|builtin)\s+"
            r"(?:-\S+\s+(?:\d+\s+)?)*")
_CMD = rf"(?:^|[;&|(`\n{{]|{_WRAPPER})\s*(?:\w+=\S*\s+)*(?:\S*/)?"
_ARGS = r"[^;&|\n]*"
# The folders everything else lives in.
STANDARD_FOLDERS = {"Applications", "Desktop", "Documents", "Downloads", "Library", "Movies", "Music", "Pictures",
                    "Public"}
# Commands start in the home folder, so the current folder counts as home.
_HOME = r"(?:~|\$(?:HOME|PWD)\b|\$\{(?:HOME|PWD)[^}]*\}|\$\(pwd\)|/Users/[\w.-]+)"
_EVERYTHING = (rf"(?:/|{_HOME}|/Users|/System|/Library|/Applications|/usr|/etc|\.{{1,2}}|\*"
               rf"|(?:{_HOME}/|\./)?(?:{'|'.join(sorted(STANDARD_FOLDERS))})"
               rf"|{_HOME}/[^/\s]*[*?\[{{][^/\s]*)(?:/\.{{0,2}})*\*?")
_SHELL = r"(?:\S*/)?(?:(?:ba|z|da|k|fi)?sh|python\d*(?:\.\d+)?|perl|ruby|node|osascript)\b"

MAX_COMMAND = 1500  # also keeps the patterns below fast

BLOCKED = [(re.compile(p, re.I), why) for p, why in [
    (_CMD + r"(?:sudo|su|doas)\b|with administrator privileges", "it asks for administrator rights"),
    (_CMD + rf"rm\b(?={_ARGS}\s-(?:\w*r|-recursive)){_ARGS}\s{_EVERYTHING}(?=\s|$|[;&|)])",
     "it would delete a main folder, your home folder or the system"),
    (_CMD + rf"find\s+(?:-\S+\s+)*{_EVERYTHING}(?:\s+-(?:type|mindepth|maxdepth)\s+\w+)*"
     r"\s+-(?:delete\b|exec(?:dir)?\s+(?:\S*/)?rm\b)",
     "it would delete a main folder, your home folder or the system"),
    (_CMD + r"(?:diskutil\s+(?:\w+\s+)?(?:erase|partition|reformat|delete|zero|secureErase)\w*|newfs\w*|mkfs\S*|fdisk)\b"
     r"|\bof=/dev/|>\s*/dev/(?:r?disk|sd|nvme)", "it could erase a disk"),
    (r":\s*\(\s*\)\s*\{", "it is a fork bomb"),
    (_CMD + r"(?:csrutil|spctl|fdesetup|tccutil|nvram)\b", "it changes the security settings of this computer"),
    (_CMD + rf"security\s+{_ARGS}(?:password|dump|export|certificate|identity|key)", "it reads the keychain"),
    (r"\.ssh\b|\.gnupg\b|\.aws\b|/Keychains\b|\blogin data\b|\bcookies(?:\.sqlite|\.binarycookies)?\b",
     "it touches stored keys, passwords or cookies"),
    (rf"\b(?:curl|wget)\b[^\n]*\|\s*{_SHELL}|{_SHELL}\s[^\n]*(?:\$\(|`|<\()\s*(?:curl|wget)\b",
     "it runs code straight from the internet"),
    (rf"\bbase64\b[^\n]*\|\s*{_SHELL}|\bxxd\b[^\n]*\|\s*{_SHELL}", "it runs hidden code"),
    (r"\.jarvis\b|\bjarvis\.toml\b", "it could change Jarvis's own settings or log"),
]]

WARNINGS = [(re.compile(p, re.I), why) for p, why in [
    (_CMD + r"(?:rm|rmdir|unlink|shred|srm)\b|\s-delete\b", "Deletes files permanently, not to the Trash"),
    (_CMD + r"(?:mv|cp|install|rsync|truncate|tee|dd|ln|tar|unzip|ditto)\b|(?<![0-9&])>{1,2}(?!&)", "May overwrite files"),
    (_CMD + r"(?:curl|wget|ssh|scp|sftp|ftp|nc|ncat|telnet|rsync)\b", "Uses the network and may send data out"),
    (_CMD + rf"{_SHELL}|{_CMD}(?:eval|source)\b", "Runs a script, which can do more than is visible here"),
    (_CMD + r"[$`]", "Hides which program it runs"),
    (r"\s-(?:exec|execdir|ok)\s", "Runs a program on every file it finds"),
    (_CMD + r"open\b", "Opens something, which can run code or send data out"),
    (r"(?:^|[/\s=])\.[\w.-]*[*?\[{]", "Uses a pattern that can match hidden files"),
    (r"/\.\w|(?:^|[\s=/])Library/", "Touches hidden files or the private data of applications"),
    (_CMD + r"(?:kill|killall|pkill|shutdown|reboot|halt)\b", "Stops programs or the computer"),
    (_CMD + r"(?:launchctl|crontab|at|defaults|systemsetup|networksetup|pmset|scutil)\b", "Changes system settings"),
    (_CMD + r"(?:chmod|chown|chflags|xattr)\b", "Changes file permissions"),
    (_CMD + r"git\s+(?:\S+\s+)*?(?:push|reset|clean|checkout|restore|rebase)\b", "Can discard or publish work in git"),
    (_CMD + r"(?:brew|pip\d?|npm|pnpm|yarn|gem|cargo|apt|apt-get|dnf)\b", "Installs or removes software"),
    (r"\.env\b", "Touches a file that often holds passwords"),
]]

_SECRET_FILE = re.compile(
    r"passwo?r?d|passphrase|secret|credential|recovery|seed.?phrase|wallet|private.?key|mật.?khẩu"
    r"|^jarvis\.toml$|^id_(?:rsa|dsa|ecdsa|ed25519)|\.(?:pem|key|p12|pfx|kdbx?|keychain(?:-db)?|jks|ovpn)$", re.I)


def check_command(command: str) -> Ask:
    if len(command) > MAX_COMMAND:
        raise Blocked("blocked because the command is too long to review on screen")
    # Quotes and backslashes can split a word without changing it: r\m, "rm". So can // in a path.
    plain = re.sub(r"[\\'\"]", "", command)
    forms = (command, plain, re.sub(r"/{2,}", "/", plain))
    for pattern, why in BLOCKED:
        if any(pattern.search(f) for f in forms):
            raise Blocked(f"blocked because {why}. The user can run it in Terminal instead")
    return Ask(f"Run this command:\n{command}",
               tuple(why for pattern, why in WARNINGS if any(pattern.search(f) for f in forms)))


def check_folder(path: Path, home: Path) -> None:
    """Refuse to move or delete the standard folders themselves."""
    # Mac disks ignore case: ~/documents is ~/Documents.
    if path.parent == home and path.name.casefold() in {f.casefold() for f in STANDARD_FOLDERS}:
        raise Blocked(f"blocked because {path.name} is one of your main folders")


def looks_secret(path: Path) -> bool:
    return bool(_SECRET_FILE.search(path.name))


class ActionLog:
    """One JSON line for every sensitive action and what was decided."""

    def __init__(self, path: Path):
        self.path = path

    def write(self, tool: str, action: str, decision: str) -> None:
        entry = {"time": datetime.now().astimezone().isoformat(timespec="seconds"),
                 "tool": tool, "action": action, "decision": decision}
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.touch(mode=0o600)
            with self.path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(entry, ensure_ascii=False) + "\n")
        except OSError as e:
            log.warning("Could not write the action log: %s", e)
