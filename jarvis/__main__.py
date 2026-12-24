"""Command line: jarvis [run | setup | doctor]"""

import argparse
import asyncio
import logging
import shutil
import subprocess
import sys
import threading
import webbrowser

from .config import Config, load
from .llm import Ollama
from .stt import Transcriber


def setup(config: Config) -> int:
    if not shutil.which("ollama"):
        print("Ollama is not installed: https://ollama.com/download")
        return 1
    print(f"Pulling {config.model} with Ollama ...")
    if subprocess.run(["ollama", "pull", config.model]).returncode:
        return 1
    print(f"Fetching Whisper '{config.stt_model}' from Hugging Face ...")
    Transcriber(config.stt_model, config.stt_device, config.language_list).load(download=True)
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
        Transcriber(config.stt_model, config.stt_device, config.language_list).load()
        report("Whisper", True, config.stt_model)
    except Exception as e:
        report("Whisper", False, str(e))
    return 0 if ok else 1


def run(config: Config, open_browser: bool) -> int:
    import uvicorn

    from .server import create_app

    url = f"http://{'localhost' if config.host == '127.0.0.1' else config.host}:{config.port}"
    print(f"Jarvis is online: {url}")
    if open_browser:
        timer = threading.Timer(1.5, webbrowser.open, [url])
        timer.daemon = True
        timer.start()
    uvicorn.run(create_app(config), host=config.host, port=config.port, log_level="warning")
    return 0


def main() -> None:
    parser = argparse.ArgumentParser(prog="jarvis", description="Local voice assistant")
    parser.add_argument("command", nargs="?", default="run", choices=["run", "setup", "doctor"])
    parser.add_argument("--config", default="jarvis.toml")
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")
    logging.getLogger("jarvis").setLevel(logging.INFO)
    try:
        config = load(args.config)
    except ValueError as e:
        sys.exit(str(e))
    if args.command == "run":
        sys.exit(run(config, not args.no_browser))
    sys.exit(setup(config) if args.command == "setup" else doctor(config))


if __name__ == "__main__":
    main()
