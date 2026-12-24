"""Speech to text with faster-whisper."""

import re
import threading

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


class Transcriber:
    def __init__(self, model: str, device: str, languages: list[str]):
        self.model_name, self.device, self.languages = model, device, languages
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
        audio = np.frombuffer(pcm[: len(pcm) // 2 * 2], dtype="<i2").astype(np.float32) / 32768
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
