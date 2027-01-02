# Models and API keys

Jarvis needs one language model. It can run on your computer, or at a service that you pay for.

## On your computer (default)

Any [Ollama](https://ollama.com) model that can call tools works:

```toml
model = "qwen3:8b"
```

Run `jarvis setup` after changing it. Nothing you say leaves your computer.

## With an API key

1. Copy `jarvis.example.toml` to `jarvis.toml`.
2. Set `provider`, `model` and `api_key`. There is no default model for a service, because the model decides what you pay.
3. Run `jarvis doctor`. It checks the key and the model name without asking the model anything.

```toml
provider = "groq"
model = "openai/gpt-oss-120b"
api_key = "..."
```

The model must be able to call tools. Jarvis answers aloud, so a fast model often feels better than the largest one.

### Where to put the key

Jarvis uses the first one it finds:

1. The environment variable `JARVIS_API_KEY`
2. `api_key` in `jarvis.toml`
3. The service's usual variable: `OPENAI_API_KEY`, `GEMINI_API_KEY`, `GROQ_API_KEY` or `OPENROUTER_API_KEY`

The menu bar app reads only `jarvis.toml`. Git ignores that file. Keep others on the same computer from reading it with `chmod 600 jarvis.toml`; `jarvis doctor` reminds you. Also set a spending limit at the service.

### Claude

```bash
pip install -e '.[claude]'
ant auth login   # or set ANTHROPIC_API_KEY, ant CLI: https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart
```

```toml
provider = "anthropic"
model = "claude-opus-5-6"
```

With either of those, leave out `api_key`. Claude Opus 5.6 requires that Anthropic may keep requests for 30 days. When a safety check declines a request to one of the newer models, another Claude model answers it (`fallbacks` in Anthropic's API).

### Your own server, or another service

Anything that copies OpenAI's Chat Completions API works through `api_url`, such as LM Studio, llama.cpp or vLLM:

```toml
provider = "openai"
api_url = "http://localhost:1234/v1"
model = "the-name-your-server-uses"
```

`OPENAI_API_KEY` is never sent to an `api_url`; set `api_key` if that server needs one. Plain `http://` is accepted only for your own computer and network.

## What a service receives

| Sent | Stays on your computer |
| --- | --- |
| What you said or typed to Jarvis, as text | Your voice, and speech that was not meant for Jarvis |
| Jarvis's answers | The spoken audio |
| Facts you asked Jarvis to remember | Your API keys |
| Time, battery, CPU, memory and disk use | |
| Results of tools: file contents, calendar entries, command output, web results | |
| Descriptions of your screen, when you ask about it | The screenshot itself |

Looking at the screen uses a local Ollama model even when you use a service. Without Ollama, `vision_model = "provider"` sends the screenshot to the service instead. `vision_model = "off"` turns the feature off.

What the service does with this data depends on its terms.
