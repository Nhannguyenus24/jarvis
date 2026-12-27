# J.A.R.V.I.S.

[![CI](https://github.com/Nhannguyenus24/jarvis/actions/workflows/ci.yml/badge.svg)](https://github.com/Nhannguyenus24/jarvis/actions/workflows/ci.yml) [![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

Trợ lý giọng nói mã nguồn mở theo phong cách trợ lý của Tony Stark, chạy trên chính máy bạn: **Whisper** nghe, **Qwen 8B** suy nghĩ và gọi công cụ, rồi Jarvis trả lời bằng giọng nói. Hiểu tiếng Việt và tiếng Anh, trả lời bằng tiếng Anh với giọng nam Anh.

*An open-source, local voice assistant in the spirit of Iron Man's J.A.R.V.I.S.: Whisper listens, Qwen 8B thinks and calls tools, and it talks back. Understands Vietnamese and English, and replies in English with a British male voice.*

![Giao diện Jarvis đang nói](docs/hud.png)

```
micro ─► HUD trên trình duyệt (cắt câu) ─► faster-whisper ─► "Jarvis ..." ?
                                                                 │
loa  ◄── giọng đọc từng câu ◄── Qwen 8B qua Ollama ◄──► công cụ ◄─┘
```

## Cài đặt

Cần Python 3.11+ và [Ollama](https://ollama.com/download).

```bash
git clone https://github.com/Nhannguyenus24/jarvis && cd jarvis
python3 -m venv .venv
.venv/bin/pip install -e .
.venv/bin/jarvis setup     # tải Qwen 8B và Whisper, khoảng 5,7 GB, chỉ một lần
.venv/bin/jarvis           # tự mở trang trong trình duyệt
.venv/bin/jarvis open      # mở lại trang khi Jarvis đang chạy
```

**Tiếng Anh tốt hơn (nên dùng trên Mac Apple Silicon):** cài `pip install -e '.[english]'` rồi chạy lại `jarvis setup` (thêm khoảng 2,8 GB). Jarvis sẽ dùng Parakeet v2 để nghe, nhanh hơn nhiều nhưng **chỉ hiểu tiếng Anh**, và giọng nam Anh của Kokoro. Muốn nghe tiếng Việt lại, đặt `stt_model = "small"`. Kokoro kéo theo phonemizer và eSpeak NG theo giấy phép GPL.

`jarvis doctor` kiểm tra xem còn thiếu gì.

### Chạy nền trên thanh menu (macOS 14 trở lên)

```bash
.venv/bin/jarvis app
```

Lệnh này dựng ứng dụng **Jarvis** trong `~/Applications` ngay trên máy bạn rồi mở nó. Jarvis nằm trên thanh menu, tự chạy server, và vẫn nghe khi bạn đóng cửa sổ, không cần trình duyệt hay Terminal. Cửa sổ tự hiện lên khi Jarvis cần bạn duyệt hoặc có thứ để xem.

- Cần công cụ lập trình của Apple: `xcode-select --install`.
- macOS sẽ hỏi quyền micro và các quyền khác cho riêng **Jarvis**. Chạy lại `jarvis app` sau khi cập nhật; nếu ứng dụng thay đổi, macOS có thể hỏi lại.
- Muốn tự chạy khi mở máy: thêm Jarvis trong System Settings → General → Login Items.
- Ứng dụng chỉ đọc file cấu hình, không đọc biến môi trường `JARVIS_*`. Nhật ký ở `~/.jarvis/jarvis.log`.
- Gỡ bỏ: thoát Jarvis rồi xóa `~/Applications/Jarvis.app`.

## Sử dụng

| Cách | Thao tác |
| --- | --- |
| Rảnh tay | Jarvis tự nghe khi trang mở (lần đầu trình duyệt sẽ hỏi quyền micro). Chỉ cần nói "Jarvis, mấy giờ rồi?". Trong 20 giây sau câu trả lời, nói tiếp không cần gọi tên. |
| Nhấn giữ | Giữ **Space** khi nói, thả ra để gửi. |
| Gõ chữ | Nhập vào ô bên dưới. |
| Ngắt lời | Cứ nói chen vào, không cần gọi tên. "Stop" để Jarvis im, câu khác để hỏi tiếp. Hoặc bấm **Esc**, nút **Stop**. |

Khi bạn nói chen vào, Jarvis tạm dừng ngay. Nếu đó chỉ là tiếng ồn, "uh-huh" hay tiếng loa của chính nó, Jarvis đọc tiếp từ chỗ dừng. Người khác nói chuyện gần đó cũng có thể ngắt lời Jarvis; đặt `barge_in = false` nếu muốn phải gọi "Jarvis, ..." như trước. Đeo tai nghe thì ngắt lời chính xác nhất.

Jarvis nghe ngữ điệu để biết bạn đã nói xong hay còn đang nghĩ, nhờ model nhỏ [Smart Turn](https://github.com/pipecat-ai/smart-turn) (9 MB, BSD-2-Clause). `jarvis setup` tự tải model này; nếu chưa có, Jarvis chờ im lặng 0,8 giây như trước.

Nên dùng Chrome, Edge hoặc Safari. Firefox có thể không mở được micro ở 16 kHz.

## Công cụ

| Nhóm | Jarvis làm được |
| --- | --- |
| Hiển thị | Đưa danh sách, bảng, bản nháp, ảnh, nội dung file lên HUD |
| File | Tìm, liệt kê, đọc, mở, viết ghi chú mới; đổi tên hoặc di chuyển (hỏi trước) |
| Máy tính (macOS) | Mở và đóng ứng dụng, chụp màn hình, xếp cửa sổ, nhạc, âm lượng, bộ nhớ tạm, chế độ tối, tắt màn hình; bỏ file vào Thùng rác (hỏi trước) |
| Lệnh shell | Chạy lệnh bất kỳ, **luôn hỏi trước** |
| Mỗi ngày | Lịch và Reminders (macOS; thêm mới thì hỏi trước), hẹn giờ, việc lặp lại như "every weekday at 8", bản tin sáng |
| Nhìn màn hình (macOS) | Trả lời câu hỏi về thứ đang hiện trên màn hình, như "What's this error?" |
| Web | Mở trang, mở kết quả Google; tìm rồi tự trả lời kèm nguồn (cần bật, xem dưới) |
| Khác | Thời tiết, ghi nhớ |

Giờ, pin, CPU, bộ nhớ và ổ đĩa được đưa sẵn vào ngữ cảnh mỗi lượt nên không cần công cụ. Lần đầu dùng một số việc, macOS sẽ hỏi quyền (Screen Recording, Accessibility, Automation) cho ứng dụng đang chạy Jarvis.

### Lịch, bản tin và nhìn màn hình

- **Lịch và Reminders:** lần đầu dùng, macOS hỏi quyền cho **Jarvis Calendar**, một ứng dụng phụ nhỏ mà Jarvis tự dựng trong `~/.jarvis`. Quyền thuộc về riêng ứng dụng đó, không phải Terminal. Sau khi cập nhật Jarvis, macOS có thể hỏi lại.
- **Bản tin sáng:** nói "Give me the briefing every weekday at 8". Đặt `city = "Hanoi"` trong `jarvis.toml` để có thời tiết.
- **Hẹn giờ và việc lặp lại** được giữ khi tắt Jarvis. Nếu lúc đó không có trang nào mở, Jarvis báo ngay khi bạn mở lại; việc lặp lại bị lỡ quá 3 giờ thì bỏ qua đến lần sau.
- **Cảnh báo:** Jarvis tự nhắc khi pin yếu hoặc ổ đĩa gần đầy, chỉ hiện chữ trong giờ im lặng (`quiet_hours`). Tắt bằng `alerts = false`.
- **Nhìn màn hình** cần một model Ollama biết đọc ảnh, ví dụ `ollama pull qwen3.5` (khoảng 6,6 GB), và quyền Screen Recording cho ứng dụng đang chạy Jarvis. Jarvis chỉ nhìn khi bạn hỏi, chỉ màn hình chính, không lưu ảnh, và không dùng model chạy trên cloud của Ollama. Tắt bằng `vision_model = "off"`.

### Trả lời từ web

Mặc định Jarvis chỉ mở trang kết quả Google cho bạn. Muốn Jarvis tự tìm, đọc kết quả rồi trả lời, chọn một dịch vụ trong `jarvis.toml`:

| `search` | Cần gì | Câu tìm kiếm được gửi tới |
| --- | --- | --- |
| `"searxng"` | Tự chạy [SearXNG](https://docs.searxng.org), không cần tài khoản | Các máy tìm kiếm mà SearXNG dùng, từ địa chỉ mạng của bạn |
| `"tavily"` | Khóa API trong `search_key` | [Tavily](https://tavily.com) |
| `"brave"` | Khóa API trong `search_key` | [Brave Search](https://brave.com/search/api/) |

Khóa cũng có thể đặt trong biến môi trường `JARVIS_SEARCH_KEY`. Cách chạy SearXNG bằng Docker, chỉ mở trên máy bạn:

```bash
mkdir -p ~/searxng
printf 'use_default_settings: true\nsearch:\n  formats: [html, json]\nserver:\n  secret_key: "%s"\n' "$(openssl rand -hex 32)" > ~/searxng/settings.yml
docker run -d --name searxng --restart unless-stopped -p 127.0.0.1:8888:8080 -v ~/searxng/settings.yml:/etc/searxng/settings.yml:ro searxng/searxng
```

Jarvis chỉ đọc đoạn trích trong kết quả, không tự mở các trang tìm được, nên câu trả lời có thể thiếu chi tiết. Nguồn luôn hiện trên HUD để bạn kiểm tra. Nội dung web do người lạ viết: sau khi đọc nó, Jarvis phải hỏi bạn trước khi mở địa chỉ hay ghi nhớ điều gì.

### Kết nối thêm công cụ qua MCP

Jarvis dùng được công cụ của các server [MCP](https://modelcontextprotocol.io), như Home Assistant. Cài `pip install -e '.[mcp]'`, rồi khai báo trong `jarvis.toml`:

```toml
[mcp.home]
url = "http://homeassistant.local:8123/api/mcp"
headers = {Authorization = "Bearer ..."}
allow = ["GetLiveContext"]             # được chạy mà không hỏi

[mcp.notes]
command = ["npx", "-y", "ten-goi@1.2.3"]  # nên ghi rõ phiên bản
env = {TOKEN = "..."}
only = ["search", "read"]              # chỉ dùng những công cụ này
```

`jarvis doctor` thử kết nối và liệt kê công cụ của từng server.

- **Mặc định công cụ nào cũng hỏi trước.** Chỉ thêm vào `allow` thứ bạn chấp nhận để Jarvis tự chạy, kể cả khi nghe nhầm hoặc bị nội dung nó vừa đọc xúi giục. Công cụ trong `allow` có thể gửi đi điều Jarvis biết mà không hỏi bạn.
- Server MCP chạy bằng `command` là chương trình có đủ quyền của tài khoản bạn. Chỉ dùng server bạn tin.
- Nếu mô tả công cụ quá dài (khoảng 5.000 token), Jarvis chỉ nạp server liên quan tới từng yêu cầu. Cách này kém chính xác hơn, nên hãy dùng `only` để chọn những công cụ bạn cần.

### Hành động nhạy cảm

Giọng nói có thể bị nghe nhầm và model nhỏ có thể sai, nên có ba mức:

| Mức | Gồm | Jarvis làm gì |
| --- | --- | --- |
| Hỏi | Chạy lệnh, dùng công cụ MCP chưa có trong `allow`, thêm lịch hay nhắc việc, di chuyển, bỏ vào Thùng rác, đọc bộ nhớ tạm, xem file có tên giống mật khẩu hay khóa, mở địa chỉ web, tìm trên Google hay ghi nhớ lâu dài sau khi đã đọc file, lịch, màn hình hoặc kết quả web; tự tìm web sau khi đã đọc nội dung riêng tư | Hiện nguyên văn trên HUD, chờ bạn bấm **Approve** |
| Cảnh báo | Lệnh xóa, ghi đè, dùng mạng, chạy script, cài phần mềm, đổi cài đặt; mở file không phải tài liệu, ảnh, nhạc hay phim thông thường; xóa cả thư mục | Khung đỏ nêu rõ rủi ro, nút **Approve** chờ 2 giây mới bấm được |
| Chặn | `sudo`, xóa thư mục cá nhân hay thư mục chính, xóa ổ đĩa, tắt bảo mật, đọc khóa SSH hay Keychain, tải mã về chạy thẳng, sửa cài đặt của chính Jarvis | Từ chối, không hiện nút duyệt |

- Nói "yes" không được tính là duyệt; sau 60 giây coi như từ chối.
- Mỗi yêu cầu tối đa 3 lần hỏi. Bạn từ chối một lần thì Jarvis dừng mọi việc nhạy cảm còn lại của yêu cầu đó.
- Mọi quyết định được ghi vào `~/.jarvis/actions.log` trên máy bạn.
- Các công cụ file không đọc file ẩn, `~/Library` hay bất cứ thứ gì ngoài thư mục cá nhân.
- Tiến trình chạy nền do một lệnh để lại sẽ bị dừng khi lệnh kết thúc.
- Muốn cấm hẳn lệnh shell: `allow_commands = false`.

Danh sách chặn chỉ là lớp phòng thêm và **không bắt được mọi lệnh nguy hiểm**. Hãy đọc kỹ trước khi bấm Approve.

Thêm công cụ mới trong [`jarvis/tools.py`](jarvis/tools.py):

```python
@tool({"sides": {"type": "integer", "description": "Number of sides"}})
async def roll_dice(box, sides: int):
    """Roll a dice."""
    return random.randint(1, sides)
```

Công cụ nhạy cảm phải khai báo `confirm=`, xem `move_file` trong [`jarvis/computer.py`](jarvis/computer.py) và quy tắc trong [`jarvis/guard.py`](jarvis/guard.py).

## Cấu hình

Chép `jarvis.example.toml` thành `jarvis.toml`, hoặc dùng biến môi trường `JARVIS_*`.

- Nghe tiếng Việt chính xác hơn, đổi lại chậm hơn: `stt_model = "large-v3-turbo"`, rồi chạy lại `jarvis setup`.
- Đổi model: `model = "..."` với bất kỳ model Ollama nào hỗ trợ gọi công cụ.
- Trả lời bằng tiếng Việt: đặt `voice_vi = "Linh"` (macOS chỉ có giọng nữ này cho tiếng Việt).
- Giọng đọc: macOS dùng `say`; hệ điều hành khác dùng giọng của trình duyệt.

## Hạn chế đã biết

- Whisper `small` nghe tiếng Việt chưa thật chuẩn, nhất là câu ngắn và tên riêng, và đôi khi bỏ sót chữ "Jarvis". `large-v3-turbo` là lựa chọn nặng hơn nhưng chính xác hơn.
- Ngắt lời dựa vào khả năng khử tiếng vọng của trình duyệt; loa to hoặc phòng vang có thể làm Jarvis tự khựng lại rồi đọc tiếp.
- Sau khi bị ngắt lời, Jarvis không biết bạn đã nghe tới câu nào.
- Jarvis chỉ nghe và báo hẹn giờ khi trang HUD đang mở, hoặc khi ứng dụng trên thanh menu đang chạy. Đừng mở cả hai cùng lúc: cả hai sẽ cùng nghe và cùng trả lời.
- Jarvis chưa sửa hay xóa được mục trong lịch và Reminders.
- Mới được thử thực tế trên macOS (Apple Silicon). CI chạy test trên cả Linux; Windows chưa được thử.

## Quyền riêng tư

Âm thanh, hội thoại và ghi nhớ (`~/.jarvis/memory.json`), hẹn giờ (`~/.jarvis/schedule.json`), lịch và ảnh màn hình được xử lý trên máy bạn. Các ngoại lệ:

- `get_weather` và bản tin gửi tên thành phố tới Open-Meteo.
- Lệnh shell bạn duyệt có thể gửi dữ liệu đi, tùy lệnh.
- `look_up`, nếu bạn bật `search`, gửi câu tìm kiếm tới dịch vụ bạn chọn. Model tự viết câu này và có thể dùng điều bạn vừa nói hoặc đã nhờ ghi nhớ.
- Server MCP nhận những gì Jarvis gửi khi gọi công cụ của chúng.
- `search_web` và `open_website` mở trình duyệt của bạn.
- Khi dùng giọng của trình duyệt, một số giọng được xử lý trên máy chủ của hãng.

Khi trang mở, micro luôn bật. Trình duyệt chỉ gửi đoạn có tiếng động tới server trên máy bạn; câu không gọi "Jarvis" bị bỏ đi, không lưu lại. Bấm **Stop listening** để tắt micro; lựa chọn này được ghi nhớ.

Server chỉ nghe ở `127.0.0.1`, từ chối WebSocket từ trang web khác, và chỉ nhận trang có khóa truy cập (`~/.jarvis/key`, chỉ tài khoản của bạn đọc được). `jarvis` và `jarvis open` tự đưa khóa cho trình duyệt; `jarvis open --no-browser` in ra link riêng, đừng chia sẻ link đó. Chương trình chạy dưới chính tài khoản của bạn vẫn đọc được khóa. Kết nối không được mã hóa, nên đừng mở server ra mạng.

## Phát triển

```bash
.venv/bin/pip install -e '.[dev]'
.venv/bin/pytest
```

Bộ phát hiện âm thanh có test riêng: `node --test tests/*.test.mjs`.

Test dùng model giả nên không cần tải gì. Xem [CONTRIBUTING.md](CONTRIBUTING.md) để bắt đầu đóng góp.

## Giấy phép

Mã nguồn theo [MIT](LICENSE). Model có giấy phép riêng của tác giả. Đây là dự án của người hâm mộ, không liên kết với Marvel hay Disney, và không dùng hình ảnh hay âm thanh từ phim.
