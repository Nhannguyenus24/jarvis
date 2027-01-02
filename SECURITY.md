# Security

Please do not open a public issue for a vulnerability. Use [**Report a vulnerability**](https://github.com/Nhannguyenus24/jarvis/security/advisories/new), which only the maintainers can see. English and Vietnamese are both fine.

Include what an attacker can do, the steps to repeat it, and the version (`pip show jarvis-local`) or commit you used. Only the latest release gets fixes.

Of particular interest:

- Other websites or programs controlling Jarvis
- An action that runs without the approval it should need
- Text in a file, web page, calendar or tool result that makes Jarvis do something harmful
- Data or API keys leaving the computer beyond what [docs/safety.md](docs/safety.md) lists

Jarvis is meant for `127.0.0.1` only. It requires the access key in `~/.jarvis/key`, and the connection is not encrypted.
