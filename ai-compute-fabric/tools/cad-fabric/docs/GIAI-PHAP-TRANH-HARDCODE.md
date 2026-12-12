# Giải pháp tổng thể tránh hardcode trong cadfabric

Ngày: 2026-12-12. **[ĐO]** = đếm/chạy trong phiên này.

## 1. Hiện trạng đã đo [ĐO]

Quét `src/cadfabric` (190 tệp Python) theo 5 mẫu hardcode. Mốc nợ hiện tại (`tests/data/hardcode_baseline.json`): 37 tệp có vi phạm.

| Loại | Số chỗ | Ví dụ | Hướng xử lý |
|---|---|---|---|
| `timeout=<số>` | 106 | `web.py` (21 chỗ), `stepmesh.py`, `mech/sandbox.py`, `advisors.py` | thông số vận hành → `tunables` |
| Danh sách từ khóa trong mã (`any(t in txt for t in (...))`) | 37 | `mech/blender_anim.py`, `cli.py`, `mech/sandbox.py` | bảng JSON (taxonomy) có ghi đè |
| `time.sleep(<số>)` | 4 | | `tunables` |
| Đường dẫn/địa chỉ riêng của máy | 4 | toàn bộ là `/home/cad/work` **bên trong** container Docker, không phải đường dẫn máy chủ | giữ, đặt tên hằng |
| Vòng thử lại `range(<số>)` | 0 sau khi sửa | `llm.py`, `mech/models.py` đã chuyển | — |

Điểm tốt: không có địa chỉ IP, đường dẫn `/mnt`, `/home/<user>` hay tên máy nào của người dùng nằm trong mã; URL/mô hình/khóa đã đi qua `config.py` (tệp cấu hình + biến môi trường). Luật nghiệp vụ kiến trúc đã nằm trong 37 tệp JSON với lớp ghi đè (mặc định < văn phòng < thiết kế).

Khoảng trống trước đây: **thông số vận hành** (thời gian chờ, số lần thử lại, giới hạn) không có chỗ đặt, nên mỗi nơi tự viết số. Hậu quả đo được trong phiên này:
- `archviz` bị cắt ở 1200 s cố định giữa lúc đang dựng ảnh.
- Hai vòng thử lại trùng lặp (`llm.py`: 10 lần; `mech/models.py`: 30 lần, chờ tới 60 s mỗi lần) coi lỗi 503 "no worker serves this model" (vĩnh viễn) như tạm thời, và dùng chung một giá trị 900 s cho cả kết nối lẫn đọc: máy chủ tắt làm `mech_build` treo ≥ 5 phút không báo lỗi.
- Phân loại công trình bằng từ khóa trong mã khiến nhà kho bị tính như nhà ở.

## 2. Giải pháp: ba lớp, mỗi loại giá trị có đúng một nơi

| Loại giá trị | Nơi đặt | Ghi đè theo lớp (sau thắng) |
|---|---|---|
| **Luật nghiệp vụ** (ngưỡng, tải, kích thước, từ khóa phân loại, công thức bậc thang) | `arch_libraries/**/*.json` | mặc định < `<văn phòng>/…json` < `spec["…_overrides"]` (đã có sẵn trong `lib_store`) |
| **Thông số vận hành** (timeout, thử lại, giới hạn) | `arch_libraries/tunables/tunables.json` qua `tunables.get(khóa)` | mặc định < `config.json` mục `tunables` < `<dự án>/tunables.json` < biến môi trường `CADFABRIC_TUNE_<KHÓA>` |
| **Cài đặt máy/người dùng** (URL, mô hình, khóa, đường dẫn Blender) | `config.py` | mặc định < `config.json` < biến môi trường |

Nguyên tắc cưỡng chế:
1. Mỗi thông số vận hành **phải đăng ký** (kiểu, min/max, đơn vị, mô tả). Khóa lạ là lỗi (`KeyError`), không có giá trị ngầm.
2. Giá trị ghi đè sai kiểu hoặc hỏng không làm sập lần chạy: giữ giá trị của lớp thấp hơn; vượt min/max thì bị kẹp.
3. `cadfabric tunables [khóa] --project <thư mục>` liệt kê giá trị hiệu lực, giá trị mặc định, tên biến môi trường.
4. **Chốt chặn**: `tests/test_hardcode_budget.py` đếm hardcode theo từng tệp; tệp nào tăng so với mốc là test lỗi, nêu cách sửa. Khi giảm được nợ, test yêu cầu hạ mốc (`python tests/test_hardcode_budget.py --write`) để nợ chỉ đi một chiều.

## 3. Đã chuyển trong đợt này (đều có test; hành vi mặc định giữ nguyên trừ chỗ sửa lỗi)

| Chỗ | Trước | Sau |
|---|---|---|
| `archviz` giới hạn Blender | 1200 s cố định | `archviz.blender_timeout_s` (3600) |
| `llm.py` thử lại | 10 lần, chờ 5+2n s, 503 nào cũng thử lại | `llm.retry_max`, `llm.retry_base_pause_s`, `llm.retry_step_pause_s`; 503 "no worker…" dừng ngay (`llm.permanent_503_markers`) |
| `llm.py` timeout | 900 s cho tất cả | `llm.request_timeout_s` (đọc) + `llm.connect_timeout_s` (10 s, kết nối) |
| `mech/models.py` worker | 30 lần, chờ tới 60 s, 900 s | `mech.worker_retry_max`, `mech.worker_retry_step_pause_s`, `mech.worker_retry_max_pause_s`, `mech.worker_connect_retry_max` (6) |
| `struct_presize` phân loại công trình | 7 danh sách từ khóa trong mã | `structure.use_keywords` + `use_keywords_order` + `use_fallback` (JSON) |
| `struct_presize` dải mép cột, dung sai trục | 700 / 300 trong mã | `structure.edge_band_mm`, `structure.axis_merge_tol_mm` |
| `stair_studio` bậc thang 290/280, 3800, 595–650, 620 | 2 bản sao trong mã | `stairs.*` (JSON), một hàm `_tread_mm` |
| `mech_steps` điểm đạt | `None == None` → báo đạt khi không kiểm được gì | `grade_ok()`: phải có phép kiểm và qua hết |

## 4. Còn lại (nợ có kế hoạch, không giấu)

- 106 `timeout=` còn trong mã (nhiều nhất `web.py`, `stepmesh.py`, `mech/sandbox.py`, `advisors.py`): chuyển dần theo thứ tự rủi ro (gọi mạng/mô hình trước, tiến trình con sau). Mỗi lần chuyển: đăng ký khóa + hạ mốc.
- 37 danh sách từ khóa còn trong mã (phần lớn `mech/blender_anim.py`: gán loại hoạt cảnh theo tên chi tiết): chuyển sang bảng JSON `name_keywords → category`.
- Ngưỡng hình học trong `arch/nl_planner.py`, `arch/interior_studio.py`, `arch/stair_studio.py` (≈145 phép so sánh với số): chưa quét từng cái; cần phân loại "định nghĩa hình học" (giữ) và "luật/chuẩn" (chuyển JSON). Không làm hàng loạt để tránh đổi hành vi thiết kế đã được kiểm.
- Cần xác nhận của người: những số nào là **quy chuẩn** (cần nguồn + người xác nhận) và số nào là **quy tắc công ty**. JSON hiện ghi `ASSUMED` cho phần chưa xác nhận.

## 5. Cách thêm một thông số mới

1. Thêm vào `arch_libraries/tunables/tunables.json` (`value`, `type`, `min`/`max`, `unit`, `doc`).
2. Trong mã: `from cadfabric import tunables; tunables.get("nhom.ten", project_dir)`.
3. Chạy `python -m unittest tests.test_tunables tests.test_hardcode_budget`.
