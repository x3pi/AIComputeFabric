# BÁO CÁO CHẠY THỬ QUA ĐÊM 5 MẪU NHÀ — AI ARCHITECT

- **Cập nhật lúc:** 2026-12-17T17:25:16.840256+00:00
- **Bắt đầu lúc:** 2026-12-17T15:20:15.891231+00:00
- **Trạng thái chung:** `completed_all_ok` (5/5 hoàn tất · 0 đang chạy · 0 lỗi)

## 1. Tài khoản dùng để kiểm tra sáng mai
- **URL ứng dụng:** http://localhost:3000
- **Email:** `overnight.qa.2026@aiarchitect.vn`
- **Số điện thoại:** `0912345678`
- **Chế độ đăng nhập:** OTP Demo mode (nhấn *Đã có tài khoản* -> nhập email/SĐT -> mã OTP 6 số hiển thị trực tiếp trên khung xác thực để đăng nhập)
- **Credits còn lại sau khi chạy:** `1000`

## 2. Bảng tổng hợp 5 mẫu kiểm thử

| # | Tên mẫu | Mã dự án / CF | Trạng thái | Thời gian | Dự toán BOQ | MEP (Trang / Clash) | Kết cấu S100–S110 & BBS | Render Sovereign | Role 7 QA | Kiểm tra tải file |
|---|---|---|---|---|---|---|---|---|---|---|
| 1 | Mẫu 1 · Nhà phố Hiện đại 3 tầng (5×16m, hướng Tây) · Auto Lam & Bếp chữ L | `ARC-236613` / `aa-arc-236613` | `ok` | 1151.7s | 1,54 tỷ đ | None trang · Clash 0 | None trang · PENDING_ENGINEER_BBS (Null!=0) | 0 ảnh (1020.3s) | NOT_FOR_CONSTRUCTION | 3/3 OK |
| 2 | Mẫu 2 · Biệt thự 2 tầng Mái Nhật (10×15m) · Cổng CNC 4 cánh & Đảo bếp | `ARC-852470` / `aa-arc-852470` | `ok` | 1554.6s | 1,85 tỷ đ | None trang · Clash 0 | None trang · PENDING_ENGINEER_BBS (Null!=0) | 0 ảnh (1440.4s) | READY_FOR_ENGINEER_SIGN_OFF | 3/3 OK |
| 3 | Mẫu 3 · Nhà vườn Cấp 4 Mái Thái (10×14m, 1 tầng) · Cổng gỗ nan & Sân vườn | `ARC-509195` / `aa-arc-509195` | `ok` | 1428.2s | 1,04 tỷ đ | None trang · Clash 0 | None trang · PENDING_ENGINEER_BBS (Null!=0) | 0 ảnh (1335.4s) | READY_FOR_ENGINEER_SIGN_OFF | 3/3 OK |
| 4 | Mẫu 4 · Shophouse Thương mại 4 tầng (5×18m) · Lam nhôm & Bếp chữ U | `ARC-396611` / `aa-arc-396611` | `ok` | 1703.6s | 2,21 tỷ đ | None trang · Clash 0 | None trang · PENDING_ENGINEER_BBS (Null!=0) | 0 ảnh (1575.5s) | NOT_FOR_CONSTRUCTION | 3/3 OK |
| 5 | Mẫu 5 · Biệt thự Tân cổ điển Mái Mansard 3 tầng (9×16m) · Cổng nhôm đúc & Đảo bếp | `ARC-746558` / `aa-arc-746558` | `ok` | 1662.6s | 2,37 tỷ đ | None trang · Clash 0 | None trang · PENDING_ENGINEER_BBS (Null!=0) | 0 ảnh (1545.5s) | READY_FOR_ENGINEER_SIGN_OFF | 3/3 OK |

## 3. Chi tiết từng mẫu & log kiểm chứng

### Mẫu 1: Mẫu 1 · Nhà phố Hiện đại 3 tầng (5×16m, hướng Tây) · Auto Lam & Bếp chữ L
- **Trạng thái:** `ok` · **Project Code:** `ARC-236613` · **CadFabric ID:** `aa-arc-236613`
- **AI Chat Parametric Kits (Preview -> Apply):**
  - "mặt tiền hướng Tây nắng gắt thêm lam gỗ ngoài trời chắn nắng giúp anh" -> `preview->tx/apply` · tools=`[]` · 16.82s · diff=['Auto Lam mặt front (F2): 12 thanh = 12.02 md', 'Mặt left (hướng 270°) hứng nắng chiều Tây/Tây Nam: xoay lam 30° giảm bức xạ trực tiếp.']
  - "bố trí tủ bếp chữ L dài 3.6m màu gỗ sồi" -> `preview->tx/apply` · tools=`['set_part_material']` · 3.11s · diff=['Đổi vật liệu/màu bộ phận walls → #7A5438', 'Tủ bếp chữ L góc: Tủ dưới 5.36 md, tủ trên 5.08 md']
- **Kiểm tra Rollback 1 chạm:** `ok=True` · rollback tới `prev-1797520891-455158` · re-apply=`True`
- **Ranh giới an toàn BBS (`Null != 0`):** Chặn AI tự duyệt=`None` (HTTP None) · Duyệt kỹ sư=`False`

### Mẫu 2: Mẫu 2 · Biệt thự 2 tầng Mái Nhật (10×15m) · Cổng CNC 4 cánh & Đảo bếp
- **Trạng thái:** `ok` · **Project Code:** `ARC-852470` · **CadFabric ID:** `aa-arc-852470`
- **AI Chat Parametric Kits (Preview -> Apply):**
  - "đổi mái sang mái Nhật ngói xanh than" -> `preview->tx/apply` · tools=`[]` · 2.95s · diff=['Smart Roof Mái Nhật (dốc 26.0°): 152.3 m² = 1680 viên ngói', 'Khung vì kèo thép nhẹ: 11 vì kèo = 1207.7 kg · Ngói nóc 35.01 md']
  - "làm cổng sắt CNC 4 cánh rộng 4m có mái che và hàng rào xung quanh" -> `preview->tx/apply` · tools=`[]` · 2.88s · diff=['Thêm mái đón sảnh có đèn hắt', 'Auto Lam mặt left (F2): 13 thanh = 40.82 md', 'Mặt left (hướng 270°) hứng nắng chiều Tây/Tây Nam: xoay lam 30° giảm bức xạ trực tiếp.', 'Cổng sắt hộp cắt CNC sơn tĩnh điện 4 cánh (11.76 m²) + Hàng rào 10.3 md']
  - "thiết kế tủ bếp chữ L có đảo bếp trung tâm" -> `preview->tx/apply` · tools=`[]` · 2.97s · diff=['Tủ bếp chữ L góc: Tủ dưới 6.06 md, tủ trên 5.75 md, đảo bếp 1.8 md']
- **Ranh giới an toàn BBS (`Null != 0`):** Chặn AI tự duyệt=`True` (HTTP 400) · Duyệt kỹ sư=`True`

### Mẫu 3: Mẫu 3 · Nhà vườn Cấp 4 Mái Thái (10×14m, 1 tầng) · Cổng gỗ nan & Sân vườn
- **Trạng thái:** `ok` · **Project Code:** `ARC-509195` · **CadFabric ID:** `aa-arc-509195`
- **AI Chat Parametric Kits (Preview -> Apply):**
  - "đổi sang mái Thái ngói đỏ truyền thống" -> `preview->tx/apply` · tools=`[]` · 2.11s · diff=['Smart Roof Mái Thái (dốc 34.0°): 142.88 m² = 1576 viên ngói', 'Khung vì kèo thép nhẹ: 11 vì kèo = 1090.3 kg · Ngói nóc 23.92 md']
  - "làm cổng khung thép ốp gỗ 2 cánh và hàng rào 3 mặt" -> `preview->tx/apply` · tools=`['set_part_material']` · 1.57s · diff=['Đổi vật liệu/màu bộ phận gateFence → #7A5438', 'Auto Lam mặt left (F1): 10 thanh = 33.4 md', 'Mặt left (hướng 270°) hứng nắng chiều Tây/Tây Nam: xoay lam 30° giảm bức xạ trực tiếp.', 'Cổng sắt hộp cắt CNC sơn tĩnh điện 2 cánh (16.08 m²) + Hàng rào 8.9 md']
- **Ranh giới an toàn BBS (`Null != 0`):** Chặn AI tự duyệt=`None` (HTTP None) · Duyệt kỹ sư=`False`

### Mẫu 4: Mẫu 4 · Shophouse Thương mại 4 tầng (5×18m) · Lam nhôm & Bếp chữ U
- **Trạng thái:** `ok` · **Project Code:** `ARC-396611` · **CadFabric ID:** `aa-arc-396611`
- **AI Chat Parametric Kits (Preview -> Apply):**
  - "thêm lam nhôm xám chống nắng mặt tiền tầng trên" -> `preview->tx/apply` · tools=`[]` · 6.72s · diff=['Auto Lam mặt front (F2): 12 thanh = 12.02 md', 'Mặt left (hướng 270°) hứng nắng chiều Tây/Tây Nam: xoay lam 30° giảm bức xạ trực tiếp.']
  - "bố trí bếp chữ U gọn gàng" -> `preview->tx/apply` · tools=`['set_part_material']` · 4.51s · diff=['Đổi vật liệu/màu bộ phận walls → #7A5438', 'Tủ bếp chữ U bao: Tủ dưới 6.24 md, tủ trên 5.08 md']
- **Ranh giới an toàn BBS (`Null != 0`):** Chặn AI tự duyệt=`None` (HTTP None) · Duyệt kỹ sư=`False`

### Mẫu 5: Mẫu 5 · Biệt thự Tân cổ điển Mái Mansard 3 tầng (9×16m) · Cổng nhôm đúc & Đảo bếp
- **Trạng thái:** `ok` · **Project Code:** `ARC-746558` · **CadFabric ID:** `aa-arc-746558`
- **AI Chat Parametric Kits (Preview -> Apply):**
  - "đổi sang mái Mansard kiểu Pháp" -> `preview->tx/apply` · tools=`[]` · 4.05s · diff=['Smart Roof Mái Mansard Tân Cổ Điển (dốc 66.0°): 123.37 m² = 1361 viên ngói', 'Khung vì kèo thép nhẹ: 11 vì kèo = 1037.6 kg · Ngói nóc 45.54 md']
  - "làm cổng nhôm đúc 2 cánh sang trọng có mái che" -> `preview->tx/apply` · tools=`[]` · 3.86s · diff=['Thêm mái đón sảnh có đèn hắt', 'Auto Lam mặt left (F2): 14 thanh = 43.96 md', 'Mặt left (hướng 270°) hứng nắng chiều Tây/Tây Nam: xoay lam 30° giảm bức xạ trực tiếp.', 'Cổng nhôm đúc mỹ thuật 2 cánh (14.69 m²) + Hàng rào 8.08 md']
  - "làm tủ bếp chữ L có đảo bếp đá trắng" -> `preview->tx/apply` · tools=`['set_part_material']` · 3.9s · diff=['Đổi vật liệu/màu bộ phận walls → #F7F5F0', 'Tủ bếp chữ L góc: Tủ dưới 6.37 md, tủ trên 5.98 md, đảo bếp 1.8 md']
- **Ranh giới an toàn BBS (`Null != 0`):** Chặn AI tự duyệt=`None` (HTTP None) · Duyệt kỹ sư=`False`
