"""Settings: defaults < jarvis.toml < JARVIS_* environment variables."""

import os
import tomllib
from dataclasses import dataclass, fields
from pathlib import Path


@dataclass
class Config:
    model: str = "qwen3:8b"
    ollama_url: str = "http://127.0.0.1:11434"
    think: bool = False
    num_ctx: int = 16384
    stt_model: str = "auto"
    stt_device: str = "auto"
    languages: str = "vi,en"
    tts: str = "auto"
    voice_vi: str = ""  # empty: always reply in English
    voice_en: str = "Daniel"
    speech_rate: int = 190
    kokoro_voice: str = "bm_george"
    kokoro_speed: float = 1.0
    address: str = "sir"
    address_vi: str = "ngài"
    awake_seconds: int = 20
    allow_commands: bool = True
    host: str = "127.0.0.1"
    port: int = 8765
    data_dir: str = "~/.jarvis"

    @property
    def language_list(self) -> list[str]:
        return [x.strip() for x in self.languages.split(",") if x.strip()]

    @property
    def data_path(self) -> Path:
        return Path(self.data_dir).expanduser()


def _coerce(name: str, kind: type, value):
    if kind is bool and isinstance(value, str):
        return value.strip().lower() in ("1", "true", "yes", "on")
    try:
        return kind(value)
    except ValueError as e:
        raise ValueError(f"Invalid value for {name}: {value!r}") from e


def load(path: str | Path = "jarvis.toml", env=os.environ) -> Config:
    path = Path(path)
    data = tomllib.loads(path.read_text("utf-8")) if path.is_file() else {}
    known = {f.name: f.type for f in fields(Config)}
    unknown = set(data) - set(known)
    if unknown:
        raise ValueError(f"Unknown setting(s) in {path}: {', '.join(sorted(unknown))}")
    for name in known:
        if (value := env.get(f"JARVIS_{name.upper()}")) is not None:
            data[name] = value
    return Config(**{k: _coerce(k, known[k], v) for k, v in data.items()})


def create_speaker(config: Config):
    from .tts import Kokoro, Speaker

    kokoro = Kokoro(config.data_path / "models", config.kokoro_voice, config.kokoro_speed)
    return Speaker(config.tts, config.voice_vi, config.voice_en, config.speech_rate, kokoro)
