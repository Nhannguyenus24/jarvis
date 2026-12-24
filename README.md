# J.A.R.V.I.S.

[![CI](https://github.com/Nhannguyenus24/jarvis/actions/workflows/ci.yml/badge.svg)](https://github.com/Nhannguyenus24/jarvis/actions/workflows/ci.yml) [![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

Trợ lý giọng nói mã nguồn mở theo phong cách trợ lý của Tony Stark, chạy trên chính máy bạn: **Whisper** nghe, **Qwen 8B** suy nghĩ và gọi công cụ, rồi Jarvis trả lời bằng giọng nói. Hiểu tiếng Việt và tiếng Anh.

*An open-source, local voice assistant in the spirit of Iron Man's J.A.R.V.I.S.: Whisper listens, Qwen 8B thinks and calls tools, and it talks back. Speaks Vietnamese and English.*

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
.venv/bin/jarvis           # mở http://localhost:8765
```

`jarvis doctor` kiểm tra xem còn thiếu gì.

## Sử dụng

| Cách | Thao tác |
| --- | --- |
| Rảnh tay | Jarvis tự nghe khi trang mở (lần đầu trình duyệt sẽ hỏi quyền micro). Chỉ cần nói "Jarvis, mấy giờ rồi?". Trong 20 giây sau câu trả lời, nói tiếp không cần gọi tên. |
| Nhấn giữ | Giữ **Space** khi nói, thả ra để gửi. |
| Gõ chữ | Nhập vào ô bên dưới. |
| Ngắt lời | **Esc**, nút **Stop**, hoặc nói "Jarvis, ..." |

Nên dùng Chrome, Edge hoặc Safari. Firefox có thể không mở được micro ở 16 kHz.

## Công cụ

`get_weather`, `set_timer`, `remember`, `forget`, `open_website`, `search_web`; riêng macOS có thêm `open_app`, `set_volume`. Giờ, pin, CPU, bộ nhớ và ổ đĩa được đưa sẵn vào ngữ cảnh mỗi lượt nên không cần công cụ.

Thêm công cụ mới trong [`jarvis/tools.py`](jarvis/tools.py):

```python
@tool({"sides": {"type": "integer", "description": "Number of sides"}})
async def roll_dice(box, sides: int):
    """Roll a dice."""
    return random.randint(1, sides)
```

Jarvis cố ý không có công cụ chạy lệnh shell hay xóa file: giọng nói có thể bị nghe nhầm. Hãy cân nhắc kỹ trước khi thêm.

## Cấu hình

Chép `jarvis.example.toml` thành `jarvis.toml`, hoặc dùng biến môi trường `JARVIS_*`.

- Nghe tiếng Việt chính xác hơn, đổi lại chậm hơn: `stt_model = "large-v3-turbo"`, rồi chạy lại `jarvis setup`.
- Đổi model: `model = "..."` với bất kỳ model Ollama nào hỗ trợ gọi công cụ.
- Giọng đọc: macOS dùng `say`; hệ điều hành khác dùng giọng của trình duyệt.

## Hạn chế đã biết

- Whisper `small` nghe tiếng Việt chưa thật chuẩn, nhất là câu ngắn và tên riêng, và đôi khi bỏ sót chữ "Jarvis". `large-v3-turbo` là lựa chọn nặng hơn nhưng chính xác hơn.
- Jarvis chỉ nghe khi trang HUD đang mở.
- Hẹn giờ mất khi tắt Jarvis.
- Mới được thử thực tế trên macOS (Apple Silicon). CI chạy test trên cả Linux; Windows chưa được thử.

## Quyền riêng tư

Âm thanh, hội thoại và ghi nhớ (`~/.jarvis/memory.json`) được xử lý trên máy bạn. Các ngoại lệ:

- `get_weather` gửi tên thành phố tới Open-Meteo.
- `search_web` và `open_website` mở trình duyệt của bạn.
- Khi dùng giọng của trình duyệt, một số giọng được xử lý trên máy chủ của hãng.

Khi trang mở, micro luôn bật. Trình duyệt chỉ gửi đoạn có tiếng động tới server trên máy bạn; câu không gọi "Jarvis" bị bỏ đi, không lưu lại. Bấm **Stop listening** để tắt micro; lựa chọn này được ghi nhớ.

Server chỉ nghe ở `127.0.0.1`, từ chối WebSocket từ trang web khác, và không có đăng nhập. Đừng mở nó ra mạng.

## Phát triển

```bash
.venv/bin/pip install -e '.[dev]'
.venv/bin/pytest
```

Bộ phát hiện âm thanh có test riêng: `node --test tests/sound.test.mjs`.

Test dùng model giả nên không cần tải gì. Xem [CONTRIBUTING.md](CONTRIBUTING.md) để bắt đầu đóng góp.

## Giấy phép

Mã nguồn theo [MIT](LICENSE). Model có giấy phép riêng của tác giả. Đây là dự án của người hâm mộ, không liên kết với Marvel hay Disney, và không dùng hình ảnh hay âm thanh từ phim.
