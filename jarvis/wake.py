"""Wake-word detection on transcripts.

Whisper often spells "Jarvis" phonetically, especially inside Vietnamese speech,
so common mishearings are accepted too. Also tells apart what may be heard while
Jarvis is talking: a request, an order to stop, a mere "uh-huh", or its own voice.
"""

import re
from collections.abc import Iterable
from difflib import SequenceMatcher

_NAME = r"(?:j+ar?v[iy]+[sxct]*|jarvish|(?:j|ch)[aeiou]+(?:r?v|rm)[aeiu]+s|(?:gia|da|ja|cha|gi[aá]c)[ -]?v[iíị][tsc]?)"
_WAKE = re.compile(
    rf"^\W*(?:(?:hey|hi|hello|ok|okay|này|ê|chào|alo|xin chào)\W+)?{_NAME}\b(?:\s+(?:ơi|à)\b)?[\s,.!?:;…-]*",
    re.IGNORECASE,
)
_TRAILING = re.compile(rf"[\s,]+{_NAME}(?:\s+(?:ơi|à))?[\s.!?…]*$", re.IGNORECASE)


def extract_command(text: str) -> str | None:
    """Return the command after (or before) the wake word, "" if only the wake
    word was said, or None if Jarvis was not addressed."""
    if m := _WAKE.match(text):
        return text[m.end():].strip()
    if m := _TRAILING.search(text):
        return text[: m.start()].strip()
    return None


_STOP = re.compile(
    r"(?:(?:ok|okay|please|no|just)\W+)*"
    r"(?:stop(?: it| that| there| talking| now)?|(?:be )?quiet|silence|enough|that's enough|that is enough|cancel(?: that)?"
    r"|never ?mind|shut up|hush"
    r"|thôi|dừng(?: lại)?|ngừng(?: lại)?|im lặng|im đi|đủ rồi|hủy|huỷ)"
    r"(?:\W+(?:please|now|thanks|thank you|đi|nhé|jarvis))*\W*", re.IGNORECASE)
_NOD = re.compile(
    r"(?:\W*\b(?:ok|okay|yes|yeah|yep|yup|right|sure|good|great|nice|cool|wow|i see|got it|alright|all right"
    r"|uh|um|huh|hm+|mm+|mhm|ah|oh|haha|ha|thanks|thank you|vâng|ừ|ừm|à|ờ|được|đúng rồi)\b)+\W*", re.IGNORECASE)


def is_stop(text: str) -> bool:
    """The whole sentence says no more than "stop"."""
    return bool(_STOP.fullmatch(text.strip()))


def is_nod(text: str) -> bool:
    """A sign of listening, not a reason to stop talking."""
    return bool(_NOD.fullmatch(text))


def _words(text: str) -> list[str]:
    return re.findall(r"\w+", text.lower())


def is_own_voice(heard: str, spoken: Iterable[str]) -> bool:
    """Whether the microphone picked up what Jarvis is saying. The two never match
    exactly, so most words in the same order are enough."""
    words, said = _words(heard), _words(" ".join(spoken))
    if not words:
        return False
    if len(words) < 3:
        return any(said[i:i + len(words)] == words for i in range(len(said)))
    known = set(said)
    if sum(w in known for w in words) < 0.6 * len(words):
        return False
    size = len(words) + 2
    return any(
        sum(b.size for b in SequenceMatcher(None, said[i:i + size], words, False).get_matching_blocks()) >= 0.6 * len(words)
        for i in range(max(1, len(said) - size + 1)))
