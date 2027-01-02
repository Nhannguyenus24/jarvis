"""Settings: defaults < jarvis.toml < JARVIS_* environment variables."""

import os
import tomllib
from dataclasses import dataclass, field, fields
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit

from .mcp_servers import parse
from .providers import check_settings, on_this_computer


@dataclass
class Config:
    provider: str = "ollama"  # or a service with an API key, see providers.py
    model: str = "qwen3:8b"
    api_key: str = field(default="", repr=False)
    api_url: str = ""  # with provider = "openai": another server that speaks the same language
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
    vision_model: str = "auto"  # an installed local model that can see; "provider" to send screenshots there; "off"
    city: str = ""  # for the briefing
    search: str = "browser"  # browser | searxng | tavily | brave
    searxng_url: str = "http://127.0.0.1:8888"
    search_key: str = field(default="", repr=False)
    mcp: dict = field(default_factory=dict, repr=False)  # see mcp_servers.py
    alerts: bool = True
    quiet_hours: str = "22:00-07:00"
    address: str = "sir"
    address_vi: str = "ngài"
    awake_seconds: int = 20
    barge_in: bool = True  # talking over Jarvis interrupts it, without saying its name
    smart_turn: bool = True  # judge from the voice whether a sentence is finished
    allow_commands: bool = True
    host: str = "127.0.0.1"
    port: int = 8765
    data_dir: str = "~/.jarvis"

    @property
    def language_list(self) -> list[str]:
        return [x.strip() for x in self.languages.split(",") if x.strip()]

    def is_quiet(self, now: datetime) -> bool:
        """Whether Jarvis should not speak unasked. Timers and routines still sound."""
        if not self.quiet_hours.strip():
            return False
        try:
            start, end = (datetime.strptime(x.strip(), "%H:%M").time() for x in self.quiet_hours.split("-"))
        except ValueError:
            raise ValueError(f'Invalid value for quiet_hours: {self.quiet_hours!r}. Use "22:00-07:00" or ""') from None
        time = now.time()
        return start <= time < end if start <= end else time >= start or time < end

    @property
    def model_label(self) -> str:
        return f"{self.model} (cloud: {self.cloud})" if self.cloud else self.model

    @property
    def cloud(self) -> str:
        """Where the conversation is sent, or nothing when it stays on this computer."""
        if self.provider == "ollama" or self.api_url and on_this_computer(self.api_url):
            return ""
        return urlsplit(self.api_url).hostname if self.api_url else self.provider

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
    if "JARVIS_MCP" in env:
        raise ValueError("MCP servers can only be set in the configuration file")
    config = Config(**{k: _coerce(k, known[k], v) for k, v in data.items()})
    if config.search not in ("browser", "searxng", "tavily", "brave"):
        raise ValueError(f"Invalid value for search: {config.search!r}. Use browser, searxng, tavily or brave")
    if config.search in ("tavily", "brave") and not config.search_key:
        raise ValueError(f"search = \"{config.search}\" needs search_key, or JARVIS_SEARCH_KEY")
    check_settings(config, model_chosen="model" in data)
    parse(config.mcp)
    config.is_quiet(datetime.now())  # reports a mistake at the start
    return config


def keys_exposed(path: str | Path) -> bool:
    """Whether the settings file holds a secret and other accounts may read it."""
    path = Path(path)
    if os.name == "nt" or not path.is_file() or not path.stat().st_mode & 0o077:
        return False
    data = tomllib.loads(path.read_text("utf-8"))
    return bool(data.get("api_key") or data.get("search_key")
                or any(server.get("env") or server.get("headers") for server in data.get("mcp", {}).values()))


def create_llm(config: Config):
    from .llm import Ollama
    from .providers import create

    if config.provider == "ollama":
        return Ollama(config.ollama_url, config.model, config.think, config.num_ctx)
    return create(config)


def create_speaker(config: Config):
    from .tts import Kokoro, Speaker

    kokoro = Kokoro(config.data_path / "models", config.kokoro_voice, config.kokoro_speed)
    return Speaker(config.tts, config.voice_vi, config.voice_en, config.speech_rate, kokoro)
