"""Text to speech: Kokoro if installed, else macOS `say`, else the browser speaks."""

import asyncio
import hashlib
import importlib.util
import io
import logging
import re
import shutil
import sys
import tempfile
import threading
import wave
from pathlib import Path

import httpx
import numpy as np

log = logging.getLogger("jarvis")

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


KOKORO_URL = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.1/"
KOKORO_FILES = {
    "kokoro-v1.0.onnx": "beb0d1848dee9a49da392cc3df26958d46cfa35d321edf434f52949153f0df3a",
    "voices-v1.0.bin": "bca610b8308e8d99f32e6fe4197e7ec01679264efed0cac9140fe9c29f1fbf7d",
}


def kokoro_installed(models: Path) -> bool:
    return bool(importlib.util.find_spec("kokoro_onnx")) and all((models / f).is_file() for f in KOKORO_FILES)


def download_kokoro(models: Path) -> None:
    models.mkdir(parents=True, exist_ok=True)
    for name, sha in KOKORO_FILES.items():
        target, part = models / name, models / f"{name}.part"
        if target.is_file():
            continue
        digest = hashlib.sha256()
        with httpx.stream("GET", KOKORO_URL + name, follow_redirects=True, timeout=60) as r, part.open("wb") as f:
            r.raise_for_status()
            for chunk in r.iter_bytes():
                digest.update(chunk)
                f.write(chunk)
        if digest.hexdigest() != sha:
            part.unlink()
            raise RuntimeError(f"{name} is damaged or was changed: checksum mismatch")
        part.replace(target)


class Kokoro:
    def __init__(self, models: Path, voice: str, speed: float):
        self.models, self.voice, self.speed = models, voice, speed
        self._model = None
        self._lock = threading.Lock()

    def load(self) -> None:
        with self._lock:
            if self._model is None:
                from kokoro_onnx import Kokoro as Model

                model = Model(*(str(self.models / f) for f in KOKORO_FILES))
                if self.voice not in model.get_voices():
                    raise ValueError(f"Unknown Kokoro voice: {self.voice}")
                self._model = model

    def synthesize(self, text: str) -> bytes:
        """English text to WAV. Blocking; run in a thread."""
        self.load()
        with self._lock:
            samples, rate = self._model.create(text, voice=self.voice, speed=self.speed, lang="en-gb")
        out = io.BytesIO()
        with wave.open(out, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(rate)
            w.writeframes((np.clip(samples, -1, 1) * 32767).astype("<i2").tobytes())
        return out.getvalue()


class Speaker:
    def __init__(self, backend: str, voice_vi: str, voice_en: str, rate: int, kokoro: Kokoro | None = None):
        has_say = sys.platform == "darwin" and shutil.which("say")
        if backend == "auto":
            backend = "kokoro" if kokoro and kokoro_installed(kokoro.models) else "say" if has_say else "browser"
        if backend not in ("kokoro", "say", "browser", "off"):
            raise ValueError(f"Unknown tts backend: {backend}")
        self.backend, self.rate, self.kokoro, self.has_say = backend, rate, kokoro, has_say
        self.voices = {"vi": voice_vi, "en": voice_en}

    def load(self) -> None:
        if self.backend == "kokoro":
            self.kokoro.load()

    async def synthesize(self, text: str, language: str) -> bytes | None:
        """WAV bytes, or None when the browser should speak (or on failure)."""
        if self.backend == "kokoro" and language == "en":
            try:
                return await asyncio.to_thread(self.kokoro.synthesize, text)
            except Exception as e:
                log.warning("Kokoro failed, using another voice: %s", e)
        if self.backend == "say" or (self.backend == "kokoro" and self.has_say):
            return await self._say(text, language)
        return None

    async def _say(self, text: str, language: str) -> bytes | None:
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
