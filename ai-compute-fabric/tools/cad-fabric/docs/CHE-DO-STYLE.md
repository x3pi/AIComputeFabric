# Chế độ kiểu dáng (`cadfabric style`)

Dựng vỏ kiểu dáng công nghiệp (mặt Class-A từ lưới SubD/Gordon → tấm vỏ B-rep có gờ gấp mép) trên một khung có sẵn,
rồi **đo trên khối đã dựng** bằng chính bộ kiểm của chế độ cơ khí.

```
cadfabric style build --project <thư mục>            # dựng + xuất STEP/STL + work/parts/*.brep, rồi tự chạy check nếu có requirements.json
cadfabric style check --project <thư mục> [--only W1,O1] [--mutation]
cadfabric style audit --project <thư mục>            # các gate riêng của gói (xe máy: nghiêng, giảm xóc, R53, rút khuôn)
```

## Hai file của project (người dùng sửa được, không cần sửa code)

| File | Vai trò |
|---|---|
| `requirements.json` | Danh sách kiểm, cùng định dạng chế độ cơ khí (`valid`, `wall`, `symmetric` + `swap`, `distance` + `near`, `no_overlap`, `connected`, `bound`, `probe`, …). Chạy trên mọi chi tiết đã dựng + khung (`assets/chassis_brep/*.brep`). Kết quả: `out/asbuilt_check.json`. |
| `style_fit.json` | Bước lắp ráp, theo tên chi tiết (mẫu glob): `split` (tách khối rời thành chi tiết riêng), `join` (nối khối rời vào khối chính bằng thanh tròn), `standoffs` (thêm trụ đỡ tới giá/khung gần nhất), `clear` (trừ khung khỏi vỏ; kiểm thể tích từng lần cắt, bỏ phần nằm trong lòng ống, bỏ mảnh vụn < `drop_loose_pct`%). Không có file = không đổi gì. |

## Báo cáo trung thực

- `style_report.json`: `invalid_solids` liệt kê **mọi** chi tiết (kể cả bản đối xứng `_R`) không phải đúng một khối hợp lệ;
  `kernel_notes` ghi mọi phép cắt/ghép kernel không làm được hoặc phải bỏ mảnh (trước đây bị bỏ qua im lặng);
  `fit_actions` ghi từng việc bước lắp ráp đã làm.
- Gate 2 (khe mối ghép) và gate 3 (độ trơn) đo trên **lưới thiết kế** trước khi khoét/cắt: báo cáo ghi rõ `measured_on`,
  và `metrology_report.json` chỉ báo `all_pass` khi danh sách `requirements.json` đạt hết trên khối thật (không tính lượt `--only`).
- Gờ gấp mép và tỉ lệ gân không đo được thì ghi `not_measured`, không ghi số.

## Giới hạn còn lại

- Gói `moto` (NT1100 trên khung P2) vẫn là dữ liệu hình học viết trong code; muốn kiểu dáng/khung khác phải thêm gói.
- Chạy được trên OCP của venv app (cadquery); sandbox `cadfabric-mech` dùng OCP mới hơn chưa chạy được phần dựng (phần kiểm thì chạy trong sandbox).
- Đo `wall` lấy mẫu ~600 điểm/chi tiết: cạnh nhọn ở mép gờ cho số mỏng thật (không thể ép phun), cần sửa biên dạng gờ.
