<div align="center">

# J.A.R.V.I.S.

**Your own Tony Stark-style voice assistant. Open source, and local by default.**

Say "Jarvis, ..." and it listens, thinks, uses your computer, and answers in a calm British voice.

[![CI](https://github.com/Nhannguyenus24/jarvis/actions/workflows/ci.yml/badge.svg)](https://github.com/Nhannguyenus24/jarvis/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/Nhannguyenus24/jarvis)](https://github.com/Nhannguyenus24/jarvis/releases)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![PRs welcome](https://img.shields.io/badge/PRs-welcome-brightgreen.svg)](CONTRIBUTING.md)

[Quick start](#quick-start) · [Choose a model](#choose-a-model) · [Guide](docs/guide.md) · [Safety and privacy](docs/safety.md) · [Contribute](#contribute)

![The Jarvis interface while it is speaking](docs/hud.png)

</div>

## What you can say

| | |
| --- | --- |
| "Jarvis, what's on my calendar tomorrow?" | Calendar and reminders (macOS) |
| "What's this error?" | Looks at your screen and explains it (macOS) |
| "Give me the briefing every weekday at 8." | Weather, agenda and reminders, on a schedule |
| "Find my tax file from March and open it." | Finds, reads, opens and moves files |
| "Put Safari on the left and turn the music down." | Controls apps, windows, music and volume (macOS) |
| "Who won the match last night?" | Searches the web and shows its sources (optional) |
| "Turn off the living room lights." | Uses tools from Home Assistant and other [MCP](https://modelcontextprotocol.io) servers (optional) |

Talk over Jarvis to interrupt it. Say "stop" and it goes quiet.

## Why Jarvis

- **Local by default.** Speech recognition, the language model and the voice run on your computer. No account, no subscription.
- **Bring your own model.** Prefer a larger model? Add an API key for Claude, OpenAI, Gemini, Groq or OpenRouter, or use your own server.
- **It asks first.** Shell commands, moving files and other risky actions wait for your click. A misheard "yes" never counts.
- **Small and readable.** Python and plain JavaScript, no web framework to learn. [A new tool takes five lines](#add-your-own-tool).

## Quick start

You need [Python 3.11+](https://www.python.org/downloads/) and [Ollama](https://ollama.com/download).

```bash
git clone https://github.com/Nhannguyenus24/jarvis && cd jarvis
python3 -m venv .venv
.venv/bin/pip install -e .
.venv/bin/jarvis setup     # downloads the models once, about 5.7 GB
.venv/bin/jarvis           # opens Jarvis in your browser
```

Allow the microphone, then say **"Jarvis, what time is it?"**

Something missing? `.venv/bin/jarvis doctor` tells you what, and how to fix it.

**On a Mac with Apple silicon**, add faster English recognition and a better voice (about 2.8 GB more, understands English only), and run Jarvis from the menu bar without a browser:

```bash
.venv/bin/pip install -e '.[english]'
.venv/bin/jarvis setup
.venv/bin/jarvis app
```

Jarvis is used on macOS. The tests also run on Linux, where the macOS-only features are missing. Windows is untested.

## Choose a model

The default, Qwen3 8B, runs on your computer and is free. To use a larger model with your own API key, create `jarvis.toml`:

```toml
provider = "anthropic"        # or openai, gemini, groq, openrouter
model = "claude-opus-5-6"     # a model name from that service
api_key = "..."
```

| `provider` | Service | Key |
| --- | --- | --- |
| `ollama` | Your computer (default) | None |
| `anthropic` | Claude; first run `pip install -e '.[claude]'` | [Get one](https://platform.claude.com) |
| `openai` | OpenAI | [Get one](https://platform.openai.com/api-keys) |
| `gemini` | Google Gemini | [Get one](https://aistudio.google.com/apikey) |
| `groq` | Groq | [Get one](https://console.groq.com/keys) |
| `openrouter` | Hundreds of models, one key | [Get one](https://openrouter.ai/keys) |
| `openai` and `api_url` | LM Studio, llama.cpp, vLLM and other OpenAI-style servers | Depends on the server |

> [!IMPORTANT]
> With a service, your conversation, remembered facts and tool results, such as files and calendar entries, are sent to it, and it may charge you. Your voice and screenshots stay on your computer. [Details](docs/models.md)

## How it works

```mermaid
flowchart LR
    mic([You speak]) --> stt[Whisper or Parakeet<br/>speech to text]
    stt --> llm[Language model<br/>Qwen3 8B or your choice]
    llm <--> tools[Tools<br/>files, apps, calendar, web, MCP]
    tools -. risky .-> ask{{You approve}}
    llm --> tts[Kokoro or system voice<br/>text to speech]
    tts --> out([Jarvis answers])
```

A small Python server on `127.0.0.1` runs everything. The browser page or menu bar app provides the microphone, the speakers and the screen.

## Add your own tool

```python
# jarvis/tools.py
@tool({"sides": {"type": "integer", "description": "Number of sides"}})
async def roll_dice(box, sides: int):
    """Roll a dice."""
    return random.randint(1, sides)
```

Restart, and say "Jarvis, roll a dice". A tool that could do harm must ask first: see [CONTRIBUTING.md](CONTRIBUTING.md).

## Contribute

Ideas, bug reports and pull requests are all welcome, and you do not need to write code to help.

- **Have an idea or a question?** [Start a discussion](https://github.com/Nhannguyenus24/jarvis/discussions).
- **Found a bug?** [Open an issue](https://github.com/Nhannguyenus24/jarvis/issues/new/choose).
- **Want to code?** Pick a [good first issue](https://github.com/Nhannguyenus24/jarvis/issues?q=is%3Aopen+label%3A%22good+first+issue%22) or read [CONTRIBUTING.md](CONTRIBUTING.md). The tests need no model downloads.
- **Found a security problem?** Please [report it privately](SECURITY.md).

## Support the project

Jarvis is free and made in spare time. If it is useful to you, **star the repository**, tell a friend, or help someone in the discussions. That is what helps others find it.

## License

[MIT](LICENSE). The models have their own licenses, and the optional Kokoro voice uses GPL-licensed components. This is a fan project: it is not affiliated with Marvel or Disney and uses no images or sounds from the films.
