"""Speech to text: Parakeet (English, fast, Apple Silicon) or Whisper (multilingual)."""

import hashlib
import importlib.util
import platform
import re
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

SAMPLE_RATE = 16_000

# Example lines steer Whisper towards writing the name down. Passing just
# hotwords="Jarvis" does the opposite: it tends to drop the word from the start.
# Whisper sometimes echoes these lines when audio is unclear, so they must be
# harmless and unlikely to be said for real; echoes are caught by is_echo().
EXAMPLES = (
    "Jarvis, kể tôi nghe về biển xanh.",
    "Jarvis ơi, bầu trời đêm nay thế nào?",
    "Hey Jarvis, tell me about the stars.",
)


def _words(text: str) -> str:
    return " ".join(re.findall(r"\w+", text.lower()))


def is_echo(text: str) -> bool:
    words = _words(text)
    return any(words == _words(x) for x in EXAMPLES)


class SpeechModelMissing(RuntimeError):
    pass


def to_float(pcm: bytes) -> np.ndarray:
    return np.frombuffer(pcm[: len(pcm) // 2 * 2], dtype="<i2").astype(np.float32) / 32768


class Whisper:
    def __init__(self, model: str, device: str, languages: list[str]):
        self.model_name, self.device, self.languages = model, device, languages
        self.label = f"whisper {model}"
        self._model = None
        self._lock = threading.Lock()

    def load(self, download: bool = False) -> None:
        """Load the weights. Only `jarvis setup` is allowed to download them."""
        with self._lock:
            if self._model is not None:
                return
            from faster_whisper import WhisperModel

            try:
                self._model = WhisperModel(
                    self.model_name,
                    device=self.device,
                    compute_type="int8" if self.device != "cuda" else "float16",
                    local_files_only=not download,
                )
            except Exception as e:
                if download:
                    raise
                raise SpeechModelMissing(
                    f"Whisper model '{self.model_name}' could not be loaded. Run: jarvis setup"
                ) from e

    def transcribe(self, pcm: bytes) -> tuple[str, str]:
        """16 kHz mono int16 PCM -> (text, language). Blocking; run in a thread."""
        self.load()
        audio = to_float(pcm)
        if len(audio) < SAMPLE_RATE // 4:
            return "", ""
        with self._lock:
            segments, language = self._best(audio)
            # Whisper invents text for noise; drop segments it doubts itself.
            text = " ".join(
                s.text.strip()
                for s in segments
                if not (s.no_speech_prob > 0.6 and s.avg_logprob < -0.8)
            )
        # The name was probably heard, the rest was not: Jarvis will ask again.
        return "Jarvis" if is_echo(text) else text.strip(), language

    def _best(self, audio):
        """Transcribe in the user's most likely language. Short clips, and an English
        name followed by Vietnamese, are easy to misjudge, so when in doubt try the
        top two and keep the one Whisper is more confident about."""
        if len(self.languages) == 1:
            return self._run(audio, self.languages[0])[0], self.languages[0]
        segments, info = self._run(audio, None)
        if not self.languages:
            return list(segments), info.language
        probs = dict(info.all_language_probs or [])
        ranked = sorted(self.languages, key=lambda x: probs.get(x, 0), reverse=True)
        if info.language == ranked[0] and info.language_probability > 0.8:
            return list(segments), ranked[0]

        def confidence(found):
            if not found or is_echo(" ".join(s.text for s in found)):
                return float("-inf")
            return sum(s.avg_logprob for s in found) / len(found)

        tries = [(list(self._run(audio, x)[0]), x) for x in ranked[:2]]
        return max(tries, key=lambda t: confidence(t[0]))

    def _run(self, audio, language):
        return self._model.transcribe(
            audio,
            language=language,
            beam_size=3,
            vad_filter=True,
            condition_on_previous_text=False,
            initial_prompt=" ".join(EXAMPLES),
        )


PARAKEET = "mlx-community/parakeet-tdt-0.6b-v2"
# This exact version, so that a later change to the repository cannot reach users.
PARAKEET_REVISION = "8ae155301e23d820d82aa60d24817c900e69e487"
PARAKEET_SHA256 = "b958c37a6baa6874a279108755c8f2818e27bf647d72d54800a234a421341dfe"


def check_file(path: Path, sha256: str) -> None:
    with path.open("rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != sha256:
            raise RuntimeError(f"{path.name} is damaged or was changed: checksum mismatch")


class Parakeet:
    """NVIDIA Parakeet v2 through MLX. English only."""

    label = "parakeet v2"

    def __init__(self):
        self._model = None
        # MLX ties its GPU stream to a thread, so everything runs on this one.
        self._thread = ThreadPoolExecutor(1, thread_name_prefix="parakeet")

    def load(self, download: bool = False) -> None:
        self._thread.submit(self._load, download).result()

    def transcribe(self, pcm: bytes) -> tuple[str, str]:
        return self._thread.submit(self._transcribe, pcm).result()

    def _load(self, download: bool) -> None:
        if self._model is not None:
            return
        from huggingface_hub import snapshot_download
        from parakeet_mlx import from_pretrained

        try:
            path = snapshot_download(
                PARAKEET, revision=PARAKEET_REVISION, allow_patterns=["config.json", "model.safetensors"],
                local_files_only=not download)
            if download:
                check_file(Path(path) / "model.safetensors", PARAKEET_SHA256)
            self._model = from_pretrained(path)
        except Exception as e:
            if download:
                raise
            raise SpeechModelMissing("Parakeet could not be loaded. Run: jarvis setup") from e
        self._transcribe(bytes(SAMPLE_RATE * 2), force=True)  # compile now, not on the first command

    def _transcribe(self, pcm: bytes, force: bool = False) -> tuple[str, str]:
        import mlx.core as mx
        from faster_whisper.vad import get_speech_timestamps
        from parakeet_mlx.audio import get_logmel

        self._load(download=False)
        audio = to_float(pcm)
        # Like any recogniser it may hear words in noise, so require speech first.
        if not force and (len(audio) < SAMPLE_RATE // 4 or not get_speech_timestamps(audio)):
            return "", "en"
        mel = get_logmel(mx.array(audio), self._model.preprocessor_config).astype(mx.bfloat16)
        return self._model.generate(mel)[0].text.strip(), "en"


def create(model: str, device: str, languages: list[str]):
    """"auto" is Parakeet where it is installed and runs, otherwise Whisper small."""
    if model == "auto":
        apple = sys.platform == "darwin" and platform.machine() == "arm64"
        model = "parakeet" if apple and importlib.util.find_spec("parakeet_mlx") else "small"
    return Parakeet() if model == "parakeet" else Whisper(model, device, languages)
