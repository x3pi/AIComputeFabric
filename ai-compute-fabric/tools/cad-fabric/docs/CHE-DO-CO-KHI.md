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
- Model local đã cấu hình (`url`, `key_file`). Chế độ này luôn dùng model local làm thợ, không theo mục `worker`.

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
cadfabric mech plan    --project DIR [--request "..."] [--advisor claude --advisor-model opus]
cadfabric mech approve --project DIR                   # sau khi đọc plan.md; sửa spec/hw/plan thì phải duyệt lại
cadfabric mech run     --project DIR --budget-usd 10   # chạy tiếp được: việc đã đạt không làm lại
cadfabric mech status  --project DIR
```

`--budget-usd` chặn **trước** mỗi lần gọi cố vấn; một lần gọi lớn có thể vượt trần. Chi phí lấy từ số CLI/API trả về; cố vấn không báo giá thì tính là 0.

## Giới hạn

- "Đạt" chỉ có nghĩa là qua được các phép kiểm đã viết. Không thay cho in thử, tính bền, đi dây hay đo linh kiện thật.
- Chỉ chạy bằng dòng lệnh; chưa có trong giao diện web/desktop và chưa chạy trên Windows.
