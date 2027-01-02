"""Command line: jarvis [run | open | app | setup | doctor]"""

import argparse
import asyncio
import importlib.util
import logging
import shlex
import shutil
import subprocess
import sys
import threading

from . import stt
from .access import address, open_page, private_link
from .config import Config, create_llm, create_speaker, keys_exposed, load
from .llm import LLMError
from .mcp_servers import NOT_YET, Server, parse
from .tts import download_kokoro
from .turns import SmartTurn


def setup(config: Config) -> int:
    if config.provider == "ollama":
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


def doctor(config: Config, config_file: str = "jarvis.toml") -> int:
    ok = True

    def report(name: str, good: bool, detail: str):
        nonlocal ok
        ok = ok and good
        print(f"[{'ok' if good else '!!'}] {name}: {detail}")

    if config.provider == "ollama":
        try:
            names = asyncio.run(create_llm(config).models())
            report("Ollama", True, config.ollama_url)
            wanted = config.model if ":" in config.model else f"{config.model}:latest"
            report("LLM", wanted in names, config.model if wanted in names else f"{config.model} missing, run: jarvis setup")
        except Exception as e:
            report("Ollama", False, f"not reachable ({type(e).__name__}), run: ollama serve")
    else:
        try:
            asyncio.run(create_llm(config).check())
            report("LLM", True, config.model_label)
        except LLMError as e:
            report("LLM", False, str(e))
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
    for server, tools in asyncio.run(probe(config)):
        report(f"MCP server {server.name}", not server.error, server.error or ", ".join(tools))
    if keys_exposed(config_file):  # advice, not a failure
        print(f"[--] Settings file: it holds keys, and other accounts on this computer may be able to read it. "
              f"Run: chmod 600 {shlex.quote(config_file)}")
    return 0 if ok else 1


async def probe(config: Config) -> list[tuple[Server, list[str]]]:
    """Connect to each MCP server once and list its tools."""
    servers = [Server(s, config.data_path) for s in parse(config.mcp)]
    tasks = [asyncio.create_task(s.keep()) for s in servers]
    for _ in range(300):
        if all(s.error != NOT_YET for s in servers):
            break
        await asyncio.sleep(0.1)
    found = [(s, [f"{n} ({'runs without asking' if n in s.settings.allow else 'asks'})" for n, _ in s.real.values()])
             for s in servers]
    errors = [s.error for s in servers]
    for task in tasks:
        task.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)
    for s, error in zip(servers, errors):
        s.error = error
    return found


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
    parser.add_argument("command", nargs="?", default="run", choices=["run", "open", "app", "setup", "doctor"])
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
    if args.command == "app":
        from .menubar import install

        sys.exit(install(config, args.config))
    sys.exit(setup(config) if args.command == "setup" else doctor(config, args.config))


if __name__ == "__main__":
    main()
