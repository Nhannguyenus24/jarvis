"""Command line: jarvis [run | open | setup | doctor]"""

import argparse
import asyncio
import importlib.util
import logging
import shutil
import subprocess
import sys
import threading

from . import stt
from .access import address, open_page, private_link
from .config import Config, create_speaker, load
from .llm import Ollama
from .tts import download_kokoro
from .turns import SmartTurn


def setup(config: Config) -> int:
    if not shutil.which("ollama"):
        print("Ollama is not installed: https://ollama.com/download")
        return 1
    print(f"Pulling {config.model} with Ollama ...")
    if subprocess.run(["ollama", "pull", config.model]).returncode:
        return 1
    recogniser = stt.create(config.stt_model, config.stt_device, config.language_list)
    print(f"Fetching {recogniser.label} from Hugging Face ...")
    recogniser.load(download=True)
    if config.tts in ("auto", "kokoro") and importlib.util.find_spec("kokoro_onnx"):
        print("Fetching the Kokoro voices from GitHub ...")
        download_kokoro(config.data_path / "models")
    if config.smart_turn:
        print("Fetching Smart Turn from Hugging Face ...")
        SmartTurn(config.data_path / "models").download()
    print("All set. Start with: jarvis")
    return 0


def doctor(config: Config) -> int:
    ok = True

    def report(name: str, good: bool, detail: str):
        nonlocal ok
        ok = ok and good
        print(f"[{'ok' if good else '!!'}] {name}: {detail}")

    try:
        names = asyncio.run(Ollama(config.ollama_url, config.model, False, 0).models())
        report("Ollama", True, config.ollama_url)
        wanted = config.model if ":" in config.model else f"{config.model}:latest"
        report("LLM", wanted in names, config.model if wanted in names else f"{config.model} missing, run: jarvis setup")
    except Exception as e:
        report("Ollama", False, f"not reachable ({type(e).__name__}), run: ollama serve")
    try:
        recogniser = stt.create(config.stt_model, config.stt_device, config.language_list)
        recogniser.load()
        report("Speech recognition", True, recogniser.label)
    except Exception as e:
        report("Speech recognition", False, str(e))
    try:
        speaker = create_speaker(config)
        speaker.load()
        report("Voice", True, speaker.backend)
    except Exception as e:
        report("Voice", False, str(e))
    turns = SmartTurn(config.data_path / "models")
    if config.smart_turn:  # optional: without it, a fixed pause ends a sentence
        report("End of turn", True, "smart turn v3.2" if turns.installed else "fixed pause; for Smart Turn run: jarvis setup")
    return 0 if ok else 1


def run(config: Config, open_browser: bool) -> int:
    import uvicorn

    from .server import create_app

    print(f"Jarvis is online: {address(config)}\nTo open it in a browser: jarvis open")
    if open_browser:
        timer = threading.Timer(1.5, open_page, [config])
        timer.daemon = True
        timer.start()
    uvicorn.run(create_app(config), host=config.host, port=config.port, log_level="warning")
    return 0


def main() -> None:
    parser = argparse.ArgumentParser(prog="jarvis", description="Local voice assistant")
    parser.add_argument("command", nargs="?", default="run", choices=["run", "open", "setup", "doctor"])
    parser.add_argument("--config", default="jarvis.toml")
    parser.add_argument("--no-browser", action="store_true", help="with open: print the private link instead")
    args = parser.parse_args()
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")
    logging.getLogger("jarvis").setLevel(logging.INFO)
    try:
        config = load(args.config)
    except ValueError as e:
        sys.exit(str(e))
    if args.command == "run":
        sys.exit(run(config, not args.no_browser))
    if args.command == "open":
        if args.no_browser or not open_page(config):
            print(private_link(config))
        sys.exit(0)
    sys.exit(setup(config) if args.command == "setup" else doctor(config))


if __name__ == "__main__":
    main()
