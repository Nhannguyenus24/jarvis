# Guide

[Talking to Jarvis](#talking-to-jarvis) · [Tools](#tools) · [Every day](#every-day) · [Looking at the screen](#looking-at-the-screen) · [Answers from the web](#answers-from-the-web) · [MCP servers](#mcp-servers) · [Menu bar app](#menu-bar-app-macos-14-or-later) · [Settings](#settings) · [Known limits](#known-limits)

Commands here are written as `jarvis`. If you followed the quick start, that is `.venv/bin/jarvis`.

## Talking to Jarvis

| | |
| --- | --- |
| Hands-free | Jarvis listens while its page is open. Say "Jarvis, what time is it?". For 20 seconds after an answer you can go on without the name. |
| Push to talk | Hold **Space** while you speak, and let go to send. |
| Type | Use the box at the bottom. |
| Interrupt | Just talk, no name needed. "Stop" silences Jarvis; anything else is your next request. **Esc** and the **Stop** button work too. |

When you talk over it, Jarvis pauses at once. If it was only noise, an "uh-huh" or its own voice from the speakers, it goes on where it stopped. Other people talking nearby can interrupt it too. Set `barge_in = false` to require "Jarvis, ..." instead. Headphones give the best results.

Jarvis hears from your intonation whether you have finished or are still thinking, using the small [Smart Turn](https://github.com/pipecat-ai/smart-turn) model (9 MB, BSD-2-Clause). `jarvis setup` downloads it. Without it, Jarvis waits for 0.8 seconds of silence.

Use Chrome, Edge or Safari. Firefox may fail to open the microphone at 16 kHz.

`jarvis open` opens the page again while Jarvis is running.

### Languages

By default Jarvis understands English and Vietnamese, and answers in English. With the `english` extra it uses Parakeet v2 on Apple silicon, which is much faster but understands **only English**. To get Vietnamese back, set `stt_model = "small"`. For answers in Vietnamese on macOS, set `voice_vi = "Linh"`.

## Tools

| | |
| --- | --- |
| Show | Lists, tables, drafts, pictures and files on screen |
| Files | Find, list, read, open, write a new note; rename or move (asks first) |
| Computer (macOS) | Open and close apps, screenshots, windows, music, volume, clipboard, dark mode, turn off the display; move files to the Trash (asks first) |
| Shell | Any command, and it **always asks first** |
| Every day | Calendar and Reminders (macOS, asks before adding), timers, routines, daily briefing |
| Screen (macOS) | Answers questions about what is on screen |
| Web | Opens pages and Google results; can also answer from the web |
| Other | Weather, remembering facts |

The time, battery, CPU, memory and disk are always known, so they need no tool. The first time some tools run, macOS asks for a permission (Screen Recording, Accessibility or Automation) for the app that runs Jarvis.

## Every day

- **Calendar and Reminders:** macOS asks for access for **Jarvis Calendar**, a small helper app that Jarvis builds in `~/.jarvis`, so the permission is not given to your terminal. macOS may ask again after an update. Jarvis can add entries, not change or delete them.
- **Briefing:** say "Give me the briefing every weekday at 8". Set `city = "Hanoi"` for the weather.
- **Timers and routines** survive a restart. If no page was open at the time, Jarvis tells you when you open one. A routine missed by more than 3 hours is skipped until the next time.
- **Alerts:** Jarvis mentions a low battery or a nearly full disk. During `quiet_hours` it only shows them. `alerts = false` turns them off.

## Looking at the screen

This needs an Ollama model that can see, such as `ollama pull qwen3.5` (about 6.6 GB), and the Screen Recording permission for the app that runs Jarvis. Jarvis looks only when you ask, only at the main display, and keeps no picture. It never uses the models that Ollama runs in the cloud. `vision_model = "off"` turns this off.

If you use a model with an API key, see [what the service receives](models.md#what-a-service-receives).

## Answers from the web

By default Jarvis only opens a Google results page for you. To let it search, read the results and answer, choose a service in `jarvis.toml`:

| `search` | You need | Your search goes to |
| --- | --- | --- |
| `"searxng"` | Your own [SearXNG](https://docs.searxng.org), no account | The search engines SearXNG uses, from your network address |
| `"tavily"` | A key in `search_key` | [Tavily](https://tavily.com) |
| `"brave"` | A key in `search_key` | [Brave Search](https://brave.com/search/api/) |

The key can also be in the environment variable `JARVIS_SEARCH_KEY`. To run SearXNG with Docker, reachable only from your computer:

```bash
mkdir -p ~/searxng
printf 'use_default_settings: true\nsearch:\n  formats: [html, json]\nserver:\n  secret_key: "%s"\n' "$(openssl rand -hex 32)" > ~/searxng/settings.yml
docker run -d --name searxng --restart unless-stopped -p 127.0.0.1:8888:8080 -v ~/searxng/settings.yml:/etc/searxng/settings.yml:ro searxng/searxng
```

Jarvis reads only the excerpts in the results, not the pages themselves, so an answer can lack detail. The sources are always on screen for you to check.

## MCP servers

Jarvis can use tools from [MCP](https://modelcontextprotocol.io) servers, such as Home Assistant. Run `pip install -e '.[mcp]'`, then describe the servers in `jarvis.toml`:

```toml
[mcp.home]
url = "http://homeassistant.local:8123/api/mcp"
headers = {Authorization = "Bearer ..."}
allow = ["GetLiveContext"]                # may run without asking

[mcp.notes]
command = ["npx", "-y", "some-server@1.2.3"]  # name the exact version
env = {TOKEN = "..."}
only = ["search", "read"]                 # offer just these tools
```

`jarvis doctor` connects to each server and lists its tools.

- **Every tool asks first**, unless you list it under `allow`. List only what may also run when Jarvis misheard you, or was misled by something it read. Such a tool can send out what Jarvis knows without asking.
- A server started with `command` is a program with all the rights of your account. Use only servers you trust.
- When the descriptions of all tools are too long (about 5,000 tokens), Jarvis loads only the servers that seem to fit each request. That is less accurate, so use `only` to keep the tools you need.

## Menu bar app (macOS 14 or later)

```bash
jarvis app
```

This builds **Jarvis** in `~/Applications` on your own computer and opens it. It starts the server and keeps listening when you close its window. The window comes back when Jarvis needs your approval or has something to show.

- It needs Apple's developer tools: `xcode-select --install`.
- macOS asks for the microphone and other permissions for **Jarvis** itself. Run `jarvis app` again after an update; macOS may then ask once more.
- To start it with your computer, add Jarvis in System Settings → General → Login Items.
- It reads only the settings file, not `JARVIS_*` environment variables. Its log is `~/.jarvis/jarvis.log`.
- To remove it, quit Jarvis and delete `~/Applications/Jarvis.app`.
- Use either the app or the browser page. With both open, both listen and answer.

## Settings

Copy [`jarvis.example.toml`](../jarvis.example.toml) to `jarvis.toml`. It explains every setting. Each one can also be an environment variable, such as `JARVIS_CITY`, except the MCP servers.

Common changes:

- **Another model:** see [Models and API keys](models.md).
- **More accurate Vietnamese recognition, but slower:** `stt_model = "large-v3-turbo"`, then run `jarvis setup`.
- **Another voice:** `kokoro_voice` with the `english` extra, or `voice_en` for the macOS voices. Other systems use the browser's voice.
- **No shell commands at all:** `allow_commands = false`.

## Known limits

- Whisper `small` makes mistakes in Vietnamese, mostly in short sentences and names, and sometimes misses "Jarvis".
- Interrupting relies on the browser's echo cancellation. Loud speakers or an echoing room can make Jarvis stop for a moment and go on.
- After an interruption, Jarvis does not know which sentence you heard last.
- Jarvis listens and announces timers only while its page or the menu bar app is open.
- Jarvis has been used on macOS with Apple silicon. The tests also run on Linux. Windows is untested.
