"""Text to speech. macOS uses the built-in `say` voices; elsewhere the browser speaks."""

import asyncio
import re
import shutil
import sys
import tempfile
from pathlib import Path

_VI = re.compile(r"[ăâđêôơưàảãạằắẳẵặầấẩẫậèẻẽẹềếểễệìỉĩịòỏõọồốổỗộờớởỡợùủũụừứửữựỳýỷỹỵ]", re.IGNORECASE)
_SENTENCE_END = re.compile(r"(?<=[.!?…])\s+|\n+")


def detect_language(text: str) -> str:
    return "vi" if _VI.search(text) else "en"


def speakable(text: str) -> str:
    """Strip markdown, links and emoji that sound terrible when read aloud."""
    text = re.sub(r"```.*?(```|$)", " ", text, flags=re.S)
    text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"https?://\S+", "", text)
    text = re.sub(r"^\s*(?:[-*•]|#+|>)\s+", "", text, flags=re.M)
    # Brackets too: `say` treats [[...]] as embedded speech commands.
    text = re.sub(r"[*_`#\[\]|~]", "", text)
    text = re.sub(r"[\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0F]", "", text)
    return re.sub(r"\s+", " ", text).strip()


class SentenceSplitter:
    """Turns a token stream into sentences, so speech starts before the reply ends."""

    def __init__(self, min_chars: int = 12):
        self.buffer, self.min_chars = "", min_chars

    def feed(self, token: str) -> list[str]:
        self.buffer += token
        out, start = [], 0
        for m in _SENTENCE_END.finditer(self.buffer):
            piece = self.buffer[start : m.start()]
            if len(piece.strip()) >= self.min_chars:
                out.append(piece.strip())
                start = m.end()
        self.buffer = self.buffer[start:]
        return out

    def flush(self) -> str:
        rest, self.buffer = self.buffer.strip(), ""
        return rest


class Speaker:
    def __init__(self, backend: str, voice_vi: str, voice_en: str, rate: int):
        if backend == "auto":
            backend = "say" if sys.platform == "darwin" and shutil.which("say") else "browser"
        if backend not in ("say", "browser", "off"):
            raise ValueError(f"Unknown tts backend: {backend}")
        self.backend, self.rate = backend, rate
        self.voices = {"vi": voice_vi, "en": voice_en}

    async def synthesize(self, text: str, language: str) -> bytes | None:
        """WAV bytes, or None when the browser should speak (or on failure)."""
        if self.backend != "say":
            return None
        with tempfile.TemporaryDirectory(prefix="jarvis-") as tmp:
            out = Path(tmp) / "speech.wav"
            proc = await asyncio.create_subprocess_exec(
                "say", "-v", self.voices[language], "-r", str(self.rate),
                "-o", str(out), "--data-format=LEI16@22050", "-f", "-",
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.DEVNULL,
            )
            try:
                await proc.communicate(text.encode())
            except asyncio.CancelledError:
                if proc.returncode is None:
                    proc.kill()
                    await proc.wait()
                raise
            return out.read_bytes() if proc.returncode == 0 and out.is_file() else None
