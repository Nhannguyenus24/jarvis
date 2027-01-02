# Contributing to Jarvis

Thank you for helping. Every kind of help counts: ideas, bug reports, documentation, testing on your computer, and code. English is preferred, and Vietnamese is fine too.

## Where to go

| You want to | Go to |
| --- | --- |
| Ask a question, or show what you built | [Discussions](https://github.com/Nhannguyenus24/jarvis/discussions) |
| Suggest an improvement | [Discussions → Ideas](https://github.com/Nhannguyenus24/jarvis/discussions/categories/ideas), or a [feature request](https://github.com/Nhannguyenus24/jarvis/issues/new/choose) if you know exactly what you want |
| Report a bug | [Bug report](https://github.com/Nhannguyenus24/jarvis/issues/new/choose) |
| Report a security problem | [Privately, please](SECURITY.md) |
| Write code | A [good first issue](https://github.com/Nhannguyenus24/jarvis/issues?q=is%3Aopen+label%3A%22good+first+issue%22), or the steps below |

## What happens to your idea or report

1. A new issue gets the label `needs triage`.
2. A maintainer reads it, asks if something is unclear, and replaces that label: `bug` or `enhancement` when it is accepted, `help wanted` or `good first issue` when anyone may take it, or closes it with a reason.
3. To take an issue, say so in a comment. If nothing happens for two weeks, someone else may take it.

This is a spare-time project, so an answer can take some days. A friendly reminder after a week is welcome.

## Your first pull request

```bash
# after pressing "Fork" on GitHub
git clone https://github.com/<you>/jarvis && cd jarvis
python3 -m venv .venv
.venv/bin/pip install -e '.[dev]'
git switch -c my-change

.venv/bin/pytest                      # the tests need no model downloads
node --test tests/*.test.mjs          # only if you changed jarvis/web
```

Then push your branch and open a pull request.

- **Small fixes** need no issue first. For **large changes**, please discuss them before you write much code.
- One topic per pull request, with a test for new behaviour.
- Update the documentation when what people see changes.
- You may use AI tools. Please read, understand and test what you submit.

`main` is protected, for maintainers too. A pull request is merged when all checks are green and every comment is resolved. The checks of a first-time contributor start after a maintainer approves them.

## Where things are

| | |
| --- | --- |
| `jarvis/server.py` | WebSocket server, sessions, approvals |
| `jarvis/agent.py` | The prompt, and the loop: think, call tools, answer |
| `jarvis/llm.py`, `jarvis/providers.py` | Ollama; models behind an API key |
| `jarvis/tools.py`, `computer.py`, `agenda.py` | Tools |
| `jarvis/guard.py` | Which commands to warn about or refuse |
| `jarvis/stt.py`, `turns.py`, `wake.py`, `tts.py` | Listening and speaking |
| `jarvis/web/` | The page: plain JavaScript, no build step |
| `jarvis/menubar.swift` | The macOS app |

## Design rules

- **Tools must be harmless when triggered by accident.** Speech gets misheard, and small models make mistakes. Anything hard to undo declares `confirm=`, so the user approves the exact action on screen. See `move_file` in `jarvis/computer.py`. Tools that return outside content belong in `READS_CONTENT`. Payments and sending messages are out of scope.
- **Private by default.** Anything that leaves the computer is off until the user turns it on, and is listed in [docs/safety.md](docs/safety.md).
- **History is append-only.** Rewriting earlier messages defeats the prompt cache and adds seconds to every reply.
- **Few dependencies.** A new one needs a good reason, and is optional when only some people need it.

Two easy contributions:

- **Wake word:** when Jarvis writes its name differently for your accent, add that spelling to `jarvis/wake.py` with a test.
- **Another model service:** if it copies OpenAI's API, it is one line in `SERVICES` in `jarvis/providers.py` and one row in the README.

## Releases (maintainers)

Change the version in `pyproject.toml` and `jarvis/__init__.py` through a pull request, then push a matching tag such as `v0.2.0`. GitHub Actions tests, builds and publishes the release.

The required checks are listed by name in the "Protect main" ruleset. When you rename a job or change the Python versions in `ci.yml`, update the ruleset too, or pull requests will wait for a check that no longer exists.
