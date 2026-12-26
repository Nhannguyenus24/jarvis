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

## Sử dụng

| Cách | Thao tác |
| --- | --- |
| Rảnh tay | Jarvis tự nghe khi trang mở (lần đầu trình duyệt sẽ hỏi quyền micro). Chỉ cần nói "Jarvis, mấy giờ rồi?". Trong 20 giây sau câu trả lời, nói tiếp không cần gọi tên. |
| Nhấn giữ | Giữ **Space** khi nói, thả ra để gửi. |
| Gõ chữ | Nhập vào ô bên dưới. |
| Ngắt lời | **Esc**, nút **Stop**, hoặc nói "Jarvis, ..." |

Nên dùng Chrome, Edge hoặc Safari. Firefox có thể không mở được micro ở 16 kHz.

## Công cụ

| Nhóm | Jarvis làm được |
| --- | --- |
| Hiển thị | Đưa danh sách, bảng, bản nháp, ảnh, nội dung file lên HUD |
| File | Tìm, liệt kê, đọc, mở, viết ghi chú mới; đổi tên hoặc di chuyển (hỏi trước) |
| Máy tính (macOS) | Mở và đóng ứng dụng, chụp màn hình, xếp cửa sổ, nhạc, âm lượng, bộ nhớ tạm, chế độ tối, tắt màn hình; bỏ file vào Thùng rác (hỏi trước) |
| Lệnh shell | Chạy lệnh bất kỳ, **luôn hỏi trước** |
| Khác | Thời tiết, hẹn giờ, ghi nhớ, mở web, tìm kiếm |

Giờ, pin, CPU, bộ nhớ và ổ đĩa được đưa sẵn vào ngữ cảnh mỗi lượt nên không cần công cụ. Lần đầu dùng một số việc, macOS sẽ hỏi quyền (Screen Recording, Accessibility, Automation) cho ứng dụng đang chạy Jarvis.

### Hành động nhạy cảm

Giọng nói có thể bị nghe nhầm và model nhỏ có thể sai, nên có ba mức:

| Mức | Gồm | Jarvis làm gì |
| --- | --- | --- |
| Hỏi | Chạy lệnh, di chuyển, bỏ vào Thùng rác, đọc bộ nhớ tạm, xem file có tên giống mật khẩu hay khóa, mở địa chỉ web, tìm trên Google hay ghi nhớ lâu dài sau khi đã đọc nội dung file | Hiện nguyên văn trên HUD, chờ bạn bấm **Approve** |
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
- Jarvis chỉ nghe khi trang HUD đang mở.
- Hẹn giờ mất khi tắt Jarvis.
- Mới được thử thực tế trên macOS (Apple Silicon). CI chạy test trên cả Linux; Windows chưa được thử.

## Quyền riêng tư

Âm thanh, hội thoại và ghi nhớ (`~/.jarvis/memory.json`) được xử lý trên máy bạn. Các ngoại lệ:

- `get_weather` gửi tên thành phố tới Open-Meteo.
- Lệnh shell bạn duyệt có thể gửi dữ liệu đi, tùy lệnh.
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
