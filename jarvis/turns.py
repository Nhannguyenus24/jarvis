"""Did the user finish, or only pause to think? Smart Turn v3 judges by the sound of the voice.

https://github.com/pipecat-ai/smart-turn (BSD-2-Clause). It needs nothing beyond what
Whisper already brings along: ONNX Runtime and the same log-mel features.
"""

import threading
from pathlib import Path

import numpy as np

from .models import fetch
from .stt import SAMPLE_RATE, to_float

FILE = "smart-turn-v3.2-cpu.onnx"
# This exact version, so that a later change to the repository cannot reach users.
URL = f"https://huggingface.co/pipecat-ai/smart-turn-v3/resolve/f766f81d3cfdf7737ac64aad813d91bbfd56bf93/{FILE}"
SHA256 = "2bb026316b14a660486a75b1733cd3fbab8c2fd0314dc9af7be49f8cca967e4f"
SECONDS = 8  # the model looks at the last eight seconds


class SmartTurn:
    def __init__(self, models: Path):
        self.path = models / FILE
        self._session = None
        self._lock = threading.Lock()

    @property
    def installed(self) -> bool:
        return self.path.is_file()

    def download(self) -> None:
        fetch(URL, self.path, SHA256)

    def load(self) -> None:
        with self._lock:
            if self._session is not None:
                return
            import onnxruntime
            from faster_whisper.feature_extractor import FeatureExtractor

            options = onnxruntime.SessionOptions()
            options.inter_op_num_threads = 1
            options.intra_op_num_threads = 2
            self._features = FeatureExtractor(chunk_length=SECONDS)
            self._session = onnxruntime.InferenceSession(
                str(self.path), sess_options=options, providers=["CPUExecutionProvider"])

    def probability(self, pcm: bytes) -> float:
        """How likely the speaker is done. Blocking; run in a thread."""
        self.load()
        audio = to_float(pcm)[-SECONDS * SAMPLE_RATE:]
        audio = np.pad(audio, (SECONDS * SAMPLE_RATE - len(audio), 0))  # silence goes in front
        audio = (audio - audio.mean()) / np.sqrt(audio.var() + 1e-7)
        features = self._features(audio, padding=0).astype(np.float32)
        return float(self._session.run(None, {"input_features": features[None]})[0].item())

    def finished(self, pcm: bytes) -> bool:
        return self.probability(pcm) > 0.5
