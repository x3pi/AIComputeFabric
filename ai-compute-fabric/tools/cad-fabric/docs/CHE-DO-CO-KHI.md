# Chế độ cơ khí (`cadfabric mech`)

Dùng cho thiết kế cơ khí có kích thước đo được. Luồng đồ hoạ Blender không thay đổi.

```
cố vấn lập kế hoạch -> BẠN DUYỆT
  -> mỗi chi tiết: Qwen làm -> máy kiểm -> (kẹt) cố vấn gợi ý -> Qwen sửa -> (vẫn kẹt) cố vấn làm nốt
  -> lắp ráp -> máy kiểm -> (chưa đạt) cố vấn sửa
```

## Cần có

- Docker (mã do model viết chỉ chạy trong container không mạng, không gắn thư mục của máy).
- Một cố vấn trong cài đặt cadfabric, ví dụ `cadfabric configure --advisor-cli claude`.
- Model thực thi local đã cấu hình (`url`, `key_file`, mặc định Qwen qua gateway hoặc model thực thi đã phân bổ trong Cài đặt).

## Thư mục dự án

| Tệp | Ai viết | Nội dung |
|---|---|---|
| `spec.md` | bạn, hoặc cố vấn từ `--request` | yêu cầu đo được |
| `hw.py` (không bắt buộc) | bạn | linh kiện mua sẵn, kích thước thật |
| `check.py` (không bắt buộc) | bạn | máy kiểm; đọc `*.brep` và `meta.json`, in `GRADE {json}` |
| `plan.py`, `plan.md` | cố vấn | hằng số, hàm trợ giúp, danh sách việc, phép lắp (viết hai bước; bước thiết kế được giữ lại nếu bước lắp ráp lỗi) |
| `work/` | máy | trạng thái, mọi câu trả lời của model |
| `out/` | máy | `assembly.step`, `stl.tar`, `model.py`, `report.md` |

Không có `check.py` thì chỉ kiểm: mỗi chi tiết là một khối hợp lệ và không chi tiết nào chồng thể tích. Muốn kiểm lắp ghép, chuyển động, vít, trọng tâm thì phải có `check.py` riêng cho máy đó
(xem `examples/mech/spider/check.py`).

## Lệnh

```bash
cadfabric mech setup                                   # dựng ảnh sandbox (một lần, cần mạng)
cadfabric mech plan    --project DIR [--request "..."] [--advisor agy:gemini-4-carbon@high]
cadfabric mech approve --project DIR                   # sau khi đọc plan.md; sửa spec/hw/plan thì phải duyệt lại
cadfabric mech run     --project DIR --budget-usd 10   # chạy tiếp được: việc đã đạt không làm lại
cadfabric mech edit    --project DIR --task leg --change "tăng bề dày thành thêm 1 mm"
cadfabric mech status  --project DIR
cadfabric mech view    --project DIR                   # mở mô hình 3D (out/assembly.step) trong CadFabric
cadfabric mech animate --project DIR                   # dựng cảnh Blender khớp động (.blend/.glb) và xuất video MP4
```

`--advisor` nhận tên cố vấn đã cấu hình, tên có sẵn (`agy`, `codex`) hoặc dạng `tên[:model][@effort]` (ví dụ `agy:gemini-4-carbon@high`, `claude:opus@medium`).
`--followup-effort` mặc định là `auto`: giữ mức suy nghĩ cao ở bước thiết kế (`plan-design`), và tự hạ xuống `medium`/`low` ở các bước phụ (`plan-assembly`, `advice-*`, `fix`) để tiết kiệm 50–70% token model mạnh.
`--budget-usd` chặn **trước** mỗi lần gọi cố vấn; một lần gọi lớn có thể vượt trần. Chi phí lấy từ số CLI/API trả về; cố vấn không báo giá thì tính là 0.

## Giao diện Web/Desktop

Mở **Cài đặt → Phân bổ vai trò & Chế độ thiết kế**, chọn chế độ **Cơ khí chính xác (`mech`)**, phân bổ **Cố vấn** (model + reasoning effort), **Bước phụ / sửa lỗi** (`Tự động hạ effort` để tiết kiệm token), và **Thực thi** (Qwen local). Khi lập kế hoạch xong, bấm nút **Duyệt kế hoạch & Cho Qwen dựng**, sửa riêng từng chi tiết bằng cú pháp `@tên_chi_tiết <yêu cầu>`, và mở STEP 3D hoặc xuất video Blender ngay trong giao diện.

## Giới hạn

- "Đạt" chỉ có nghĩa là qua được các phép kiểm đã viết. Không thay cho in thử, tính bền, đi dây hay đo linh kiện thật.
- Docker sandbox hiện chạy trên Linux/macOS (chưa chạy trên Windows).
