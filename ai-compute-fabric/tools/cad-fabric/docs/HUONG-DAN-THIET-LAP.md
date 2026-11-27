# Thiết lập CadFabric sau khi cài

Tài liệu này hướng dẫn phần **thiết lập**: nối Qwen, thêm Claude CLI (hoặc model khác), phân vai, chọn dự án, cài công cụ phụ và kiểm tra. Phần cài đặt ứng dụng xem [Ubuntu](HUONG-DAN-CAI-DAT-UBUNTU.md) hoặc [Windows](HUONG-DAN-CAI-DAT-WINDOWS.md).

## 0. Chuẩn bị theo nhu cầu

| Bạn muốn | Cần thêm |
|---|---|
| Chế độ **Cảnh 3D** (`scene`, mặc định) | **Blender 4.x** (mục 5) |
| Chế độ **Cơ khí** (`mech`) | **Docker** đang chạy (mục 6) |
| Xuất video của chế độ Cơ khí | Blender và `ffmpeg` |
| Dùng Claude, Codex hoặc Antigravity | CLI tương ứng, đã đăng nhập, trên **cùng máy** chạy CadFabric |

Luôn cần: máy nối được tới máy chủ Qwen (URL, và khoá API nếu máy chủ yêu cầu).

## 1. Nối Qwen

Mở **CadFabric**, bấm **Cài đặt** (lần chạy đầu hộp này tự mở).

| Ô | Điền |
|---|---|
| URL API mặc định | ví dụ `http://192.168.1.40:18080/v1/chat/completions` |
| Tên model mặc định | để trống nếu máy chủ tự chọn |
| Khoá API | dán khoá; để trống = giữ khoá đã lưu |

Bấm **Kiểm tra kết nối**. Kết quả bắt đầu bằng `✓` là được. Sau đó bấm **Lưu**.

Khoá được lưu trong file riêng `key.txt` ở thư mục cấu hình, không nằm trong `config.json`.

## 2. Thêm Claude CLI

### 2.1. Cài và đăng nhập (trong terminal)

Cài Claude Code theo hướng dẫn chính thức của Anthropic, rồi:

```bash
claude            # chạy một lần và đăng nhập
claude -p "OK?"   # phải trả lời được, không báo lỗi
```

Đăng nhập bằng đúng tài khoản người dùng sẽ chạy CadFabric.

### 2.2. Thêm vào CadFabric

**Cài đặt → + Thêm model (URL API hoặc CLI)**:

| Ô | Điền |
|---|---|
| Tên hiển thị | ví dụ `Claude` |
| Loại | **CLI — chọn chương trình trên máy này** |
| Chương trình | **Claude Code (claude)**. Phải thấy dòng `✓ thấy tại …` |
| Model | để trống = mặc định của CLI; hoặc `haiku`, `sonnet`, `opus`, `fable` |
| Mức suy nghĩ | để Mặc định; hoặc `low` đến `max` |
| Model dự phòng | tuỳ chọn, dùng khi model chính quá tải hoặc hết hạn mức |
| Cho phép tra cứu internet | chỉ tích khi cần kiểm tra tiêu chuẩn, kích thước chuẩn |
| Gửi nội dung yêu cầu ra dịch vụ bên ngoài | giữ nguyên dấu tích |

Bấm **Kiểm tra** → **Thêm vào danh sách** → **Lưu** (cuối hộp). Chưa bấm **Lưu** thì thay đổi không có hiệu lực.

CadFabric gọi CLI trong một thư mục tạm rỗng và chỉ gửi, nhận văn bản (bật tra cứu thì CLI được thêm công cụ tìm và đọc web). Yêu cầu, tệp và ảnh đính kèm gửi cho Claude **rời khỏi máy bạn**.

### 2.3. Model khác

- **Codex** hoặc **Antigravity (`agy`)**: đã có sẵn trong danh sách nếu máy cài CLI; đăng nhập trong terminal trước. Muốn đặt sẵn model, mức suy nghĩ thì thêm như mục 2.2 và chọn chương trình tương ứng.
- **API**: chọn Loại **API — nhập URL**, kiểu `OpenAI-compatible` hoặc `Anthropic`, điền URL, model, khoá. Kiểu Anthropic bắt buộc có tên model.

## 3. Phân vai

Trong **Cài đặt**, mục **Chế độ thiết kế & Phân bổ vai trò Agent**:

| Ô | Ý nghĩa | Gợi ý khởi đầu |
|---|---|---|
| Chế độ thiết kế mặc định | `Cảnh & Chi tiết Blender` hoặc `Cơ khí chính xác` | Cảnh 3D |
| Vai trò Cố vấn | lập kế hoạch và kiểm duyệt | Claude, hoặc `Qwen lập kế hoạch (nhanh)` nếu dữ liệu không được rời máy chủ của bạn |
| Model cố vấn cụ thể, Mức suy nghĩ | ghi đè model, mức của cố vấn | để trống |
| Suy nghĩ các bước phụ / sửa lỗi | mức suy nghĩ khi sửa lỗi | Tự động hạ effort |
| Ngân sách Cơ khí (USD) | ngưỡng ngừng gọi cố vấn ở chế độ `mech` | `10` (mặc định) |
| Vai trò Thực thi | viết từng chi tiết và tự sửa | Qwen API |

Bấm **Lưu**. Có thể đổi nhanh cố vấn và model thực thi ngay dưới ô chat cho từng lần gửi.

## 4. Chọn dự án và chương trình xem

- Bấm **📁 Chọn dự án** ở thanh trên và chọn thư mục làm việc. Mỗi dự án có cửa sổ và lịch sử riêng. Muốn model đọc tài liệu trong thư mục này, dùng **📚 Hỏi tài liệu**; khi thiết kế, chỉ tệp bạn đính kèm được gửi đi. Tệp bí mật như `.env` và khoá bị chặn.
- **Cài đặt → Mở chi tiết xem trong**: Tự động, SolidWorks, chương trình mặc định cho `.step`, Blender, hoặc lệnh tự đặt (`{file}` = đường dẫn STEP).

## 5. Blender (chế độ Cảnh 3D)

Cài Blender 4.x. CadFabric tìm theo thứ tự: khoá `"blender"` trong `config.json`, biến môi trường `BLENDER`, `PATH`, rồi các chỗ cài thông dụng.

Nếu báo **Không tìm thấy Blender**, thêm vào `config.json` rồi mở lại ứng dụng:

```json
"blender": "/duong/dan/toi/blender"
```

Trên Windows dùng đường dẫn tới `blender.exe` và viết `\\` thay cho `\`.

## 6. Docker (chế độ Cơ khí)

- Ubuntu:
  ```bash
  sudo apt install docker.io ffmpeg
  sudo usermod -aG docker $USER     # rồi đăng xuất, đăng nhập lại
  ```
- Windows: cài Docker Desktop, bật **Linux containers**.

Tạo sẵn ảnh sandbox `cadfabric-mech` (cần internet ở lần đầu):

```bash
cadfabric mech setup
```

Bỏ qua lệnh này thì ứng dụng tự tạo ảnh ở lần dùng `mech` đầu tiên. Chế độ `mech` bắt buộc đã chọn dự án (mục 4).

## 7. Kiểm tra

1. Chạy `cadfabric doctor`. Mỗi dòng hiện `OK` hoặc `FAIL` kèm lý do. Lệnh này kiểm tra cấu hình, CadQuery, sandbox và kết nối Qwen; **không** kiểm tra Claude CLI, Blender hay Docker.
2. Claude: **Cài đặt**, nút **Kiểm tra** ở dòng Claude.
3. Thử một yêu cầu: `Đĩa tròn Ø100 dày 10 mm, khoan 6 lỗ xuyên Ø8 đều trên vòng tròn Ø70.` Khi dùng cố vấn bên ngoài, ứng dụng hỏi xác nhận trước khi gửi.

`cadfabric` nằm ở `~/.local/bin/cadfabric` (Ubuntu) hoặc `%LOCALAPPDATA%\CadFabric\cadfabric.cmd` (Windows).

## 8. Thiết lập bằng dòng lệnh (tuỳ chọn)

```bash
cadfabric configure --url http://192.168.1.40:18080/v1/chat/completions \
  --advisor-cli claude --advisor-model sonnet --planner claude-cli \
  --key-stdin < key.txt
```

- `--advisor-cli claude` tạo model có id `claude-cli`.
- `--key-stdin` đọc khoá từ dòng đầu của đầu vào, nên khoá không nằm trên dòng lệnh.
- **Chú ý:** `configure` đặt lại chế độ thiết kế, model và mức suy nghĩ của hai vai, cùng ngân sách Cơ khí về mặc định. Dùng nó cho lần thiết lập đầu; về sau sửa trong **Cài đặt**.

| | Ubuntu | Windows |
|---|---|---|
| Cấu hình và khoá | `~/.config/cadfabric/` | `%APPDATA%\cadfabric\` |
| Lịch sử, dữ liệu | `~/.local/share/cadfabric/` | `%LOCALAPPDATA%\cadfabric\` |

## 9. Lỗi thường gặp

| Hiện tượng | Cách xử lý |
|---|---|
| Kiểm tra kết nối không tới được máy chủ | kiểm tra URL, mạng LAN, tường lửa |
| Lỗi 401 | khoá API thiếu hoặc sai |
| Kiểm tra kết nối hết giờ | máy chủ Qwen có thể đang bận; thử lại sau |
| `✗ chưa thấy trên máy này` | CLI chưa cài, hoặc ứng dụng không tìm thấy nó trong `PATH`; cài xong thì mở lại CadFabric |
| `kiểm tra đăng nhập` hoặc `exit 1` | chạy `claude` trong terminal để đăng nhập; kiểm tra tên model |
| Không tìm thấy Blender | mục 5 |
| Không kết nối được Docker daemon | bật Docker; trên Ubuntu kiểm tra quyền nhóm `docker` |
