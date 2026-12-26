"""Wake-word detection on transcripts.

Whisper often spells "Jarvis" phonetically, especially inside Vietnamese speech,
so common mishearings are accepted too.
"""

import re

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
