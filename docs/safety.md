# Safety and privacy

Speech can be misheard, and models make mistakes. So Jarvis treats every action by how much harm it could do.

## What Jarvis asks about

| Level | For example | What happens |
| --- | --- | --- |
| Asks | Shell commands; MCP tools not in `allow`; adding events or reminders; moving files or putting them in the Trash; reading the clipboard; showing files that may hold passwords or keys. After reading a file, the calendar, the screen or web results: opening a web address, searching Google and remembering facts. After reading private content: searching the web | Jarvis shows exactly what it will do, and waits for you to click **Approve** |
| Warns | Commands that delete, overwrite, use the network, run scripts, install software or change settings; opening files that are not ordinary documents, pictures, music or films; deleting a whole folder | A red box names the risk, and **Approve** works only after 2 seconds |
| Refuses | `sudo`, deleting your home folder or a main folder, erasing disks, turning off security features, reading SSH keys or the Keychain, downloading code and running it directly, changing Jarvis's own settings | No way to approve it |

- Saying "yes" does not approve anything. After 60 seconds without a click, the answer is no.
- Jarvis may ask at most 3 times per request. One refusal stops all other sensitive actions of that request.
- Every decision is written to `~/.jarvis/actions.log` on your computer.
- The file tools never read hidden files, `~/Library` or anything outside your home folder.
- Processes that a command leaves behind are stopped when it ends, and commands do not get to see your API keys from the environment.
- `allow_commands = false` forbids shell commands altogether.

> [!WARNING]
> The list of refused commands is an extra layer. It **does not catch every dangerous command**. Read the action before you approve it.

## What leaves your computer

With the default settings, your voice, conversations, memory (`~/.jarvis/memory.json`), timers (`~/.jarvis/schedule.json`), calendar and screen are handled on your computer. The exceptions:

- **A model with an API key**, if you set `provider`, receives the conversation and the results of tools. See [what a service receives](models.md#what-a-service-receives).
- **Weather and the briefing** send the name of the city to Open-Meteo.
- **Answers from the web**, if you set `search`, send the search to the service you chose. The model writes that search, and may use something you just said or asked it to remember.
- **MCP servers** receive what Jarvis sends when it uses their tools.
- **Shell commands you approve** can send data, depending on the command.
- **Opening a website or a Google search** uses your browser.
- **Browser voices** may be produced on the browser maker's servers. This applies only when neither Kokoro nor the macOS voice is used.

`jarvis setup` downloads models from Ollama, Hugging Face and GitHub.

## The microphone

While the page is open, the microphone is on. The page sends only the parts with sound to the server on your computer. Sentences that do not call Jarvis are dropped, not stored. **Stop listening** turns the microphone off, and that choice is remembered.

## The server

It listens only on `127.0.0.1`, refuses connections from other websites, and accepts only pages that have the access key in `~/.jarvis/key`, which only your account can read. `jarvis` and `jarvis open` give the key to your browser. `jarvis open --no-browser` prints a private link, so do not share it. Programs that run under your account can still read the key. The connection is not encrypted, so do not open the server to a network.

Found a weakness? Please [report it privately](../SECURITY.md).
