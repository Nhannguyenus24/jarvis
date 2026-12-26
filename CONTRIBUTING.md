# Đóng góp / Contributing

Mọi đóng góp đều được hoan nghênh, bằng tiếng Việt hoặc tiếng Anh. *Contributions are welcome in Vietnamese or English.*

## Bắt đầu / Setup

```bash
git clone https://github.com/<you>/jarvis && cd jarvis    # your fork
python3 -m venv .venv
.venv/bin/pip install -e '.[dev]'
.venv/bin/pytest
node --test tests/*.test.mjs
```

Test không cần tải model. *The tests need no model downloads.*

## Gửi thay đổi / Pull requests

1. Với thay đổi lớn, hãy mở issue trao đổi trước. *Open an issue first for large changes.*
2. Tạo nhánh từ `main`, mỗi PR một việc. *Branch from `main`; one topic per PR.*
3. Thêm test cho hành vi mới. *Add tests for new behaviour.*

Nhánh `main` được bảo vệ, kể cả với người duy trì: chỉ gộp qua PR, khi mọi job CI đều đạt và mọi góp ý đã được giải quyết. *`main` is protected, for maintainers too: changes land only through a PR, once every CI job passes and all review conversations are resolved.*

## Lưu ý thiết kế / Design notes

- **Công cụ / Tools** (`jarvis/tools.py`): speech gets misheard and small models make mistakes, so a tool must be harmless when triggered by accident. Anything hard to undo must declare `confirm=`, so the user approves the exact action on screen. Tools that return outside content belong in `READS_CONTENT`. Payments and sending messages are out of scope.
- **Lịch sử hội thoại / History** is append-only. Rewriting earlier messages defeats Ollama's prompt cache and adds seconds to every reply.
- **Từ gọi / Wake word**: when Whisper misspells "Jarvis" for you, add the spelling to `jarvis/wake.py` with a test.
- **Quyền riêng tư / Privacy**: anything that leaves the computer must be listed in the README.

## Phát hành / Releases (maintainers)

Update `version` in `pyproject.toml` and `jarvis/__init__.py`, merge that through a PR, then push a matching tag such as `v0.2.0`. GitHub Actions tests, builds and publishes the release.

The required CI jobs are listed by name in the repository's "Protect main" ruleset. When you rename a job or change the Python versions in `ci.yml`, update the ruleset too, or pull requests will wait for a job that no longer exists.
