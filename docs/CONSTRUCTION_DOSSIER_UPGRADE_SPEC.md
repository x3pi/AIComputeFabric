# Đặc tả Kỹ thuật & Lộ trình Nâng cấp Hệ thống Xuất Hồ sơ Thi công Chuẩn Đích (Construction Dossier Upgrade Spec)

> **Tài liệu bàn giao cho Agent triển khai** — Phân tích đối chiếu giữa bộ hồ sơ mẫu chuẩn đích (`ho-so-mau/`, DATHOUZZ PLAN 1.5.26 / 1.5.28) và hệ thống `AI Architect` hiện tại (kiểm chứng trực tiếp trên mã nguồn `ai-architect-backend` và sản phẩm xuất thực tế tại `ai-architect/.data/projects/aa-arc-746558/revisions/rev1/`).
>
> **Nguyên tắc bất biến khi triển khai**: Tuân thủ tuyệt đối `AGENTS.md` (Sovereign Agent-First Engineering Rule): `design_spec.json` + `design.ifc` là **Single Source of Truth**, tính toán giá trị VND bằng `Decimal` (`cost_vn.py`), giữ nguyên luật an toàn chống bịa số liệu `Null != 0` cho phần chưa có hồ sơ duyệt (`rebar_bbs.py`, `qto_engine.py`), và giữ nguyên cổng kiểm định Role 7 (`construction_signoff_auditor.py`).

---

## Mục lục

1. [Phần 1: Phân tích Hồ sơ Mẫu Chuẩn Đích (`ho-so-mau/`)](#phần-1-phân-tích-hồ-sơ-mẫu-chuẩn-đích-ho-so-mau)
2. [Phần 2: Đánh giá Hiện trạng Hệ thống AI Architect (Code Audit + Visual Audit)](#phần-2-đánh-giá-hiện-trạng-hệ-thống-ai-architect-code-audit--visual-audit)
3. [Phần 3: Kiến trúc Đích — Unified Dossier Engine (`arch/dossier/`), Đồng nhất 2D↔3D & Chuẩn Agent-First](#phần-3-kiến-trúc-đích--unified-dossier-engine-archdossier-đồng-nhất-2d3d--chuẩn-agent-first)
   - [3.4. Kiến trúc Đồng nhất 2D ↔ 3D Nội–Ngoại thất ↔ Kết cấu ↔ MEP & Minh họa Chi tiết](#34-kiến-trúc-đồng-nhất-2d--3d-nội-ngoại-thất--kết-cấu--mep--hệ-thống-minh-họa-chi-tiết-chống-khối-hộp)
   - [3.5. Nguyên tắc Thiết kế Sovereign Agent-First](#35-nguyên-tắc-thiết-kế-sovereign-agent-first-không-hardcode-composable-tự-chủ-khép-kín)
4. [Phần 4: Lộ trình Triển khai Chi tiết (Agent-Executable Playbook — Đã Tách Nhánh Giảm Rủi ro)](#phần-4-lộ-trình-triển-khai-chi-tiết-agent-executable-playbook--đã-tách-nhánh-giảm-rủi-ro)
5. [Phần 5: Bộ Tiêu chí Nghiệm thu & QA Tự động (Definition of Done & Guardrails)](#phần-5-bộ-tiêu-chí-nghiệm-thu--qa-tự-động-definition-of-done--guardrails)

---

## Phần 1: Phân tích Hồ sơ Mẫu Chuẩn Đích (`ho-so-mau/`)

### 1.1. Danh mục 5 tệp hồ sơ mẫu trong `ho-so-mau/`

| STT | Tên tệp | Số trang | Dung lượng | Khổ giấy | Phạm vi bộ môn & Mã hiệu |
|---|---|---:|---:|---|---|
| 1 | `ho-so-mau/HO_SO_1_KIEN_TRUC_1526.pdf` | 121 | 14.62 MB | A3 ngang (`420×297mm`) | Phần Kiến trúc: `KT-01` → `KT-121` |
| 2 | `ho-so-mau/HO_SO_2_KET_CAU_1526.pdf` | 41 | 1.47 MB | A3 ngang (`420×297mm`) | Phần Kết cấu: `KC-00` → `KC-40` |
| 3 | `ho-so-mau/HO_SO_3_DIEN_NUOC_1526.pdf` | 51 | 3.20 MB | A3 ngang (`420×297mm`) | Điện (`ME-00-01` → `ME-07-02`, 30 tờ) + Cấp thoát nước (`P-00-01` → `P-06-07`, 21 tờ) |
| 4 | `ho-so-mau/HO_SO_4_DU_TOAN_1526.pdf` | 12 | 0.46 MB | A3 ngang (`420×297mm`) | Dự toán sơ bộ & Vật tư chủ yếu: `DT-00` → `DT-11` |
| 5 | `ho-so-mau/HO_SO_TRON_BO_PLAN_1.5.28.pdf` | 224 | 18.98 MB | A3 ngang (`420×297mm`) | Hồ sơ trọn bộ hợp nhất (Bìa tổng `KT-00` + Kiến trúc + Kết cấu + Điện + Nước + Dự toán) |

> **Nhận xét quan trọng**: Công trình mẫu là nhà phố 2 tầng (`5000 × 15500 mm` theo trục), nhưng đạt **224 trang A3 ngang đồng nhất** (hoặc 121+41+51+12 = 225 trang nếu tách rời kèm `KT-00`). Điểm tạo nên đẳng cấp của hồ sơ mẫu không phải là số lượng trang đơn thuần, mà là **hệ thống trình bày đồng bộ tuyệt đối, mật độ thông tin thi công thực chiến, liên kết chéo giữa các tờ bản vẽ, và khả năng đọc – bóc – thi công ngay tại công trường**.

---

### 1.2. Hệ gen Đồ họa & Quy chuẩn Trình bày (Graphic & Drafting DNA)

1. **100% Khổ giấy A3 ngang thống nhất (`420×297mm` = `1190.55 × 841.89 pt`)** cho cả 4 bộ môn (kể cả Dự toán `DT-*` và Bảng thống kê thép `KC-35..40`), giúp in ấn đóng quyển một khổ duy nhất (`HO_SO_TRON_BO`).
2. **Khung tên dọc bên phải chuẩn công nghiệp (~`60mm` chiều rộng, ~`170pt`)**:
   - **Vùng 1 (Brand Header)**: Logo thương hiệu + tên đơn vị + hotline/website/tag-line.
   - **Vùng 2 (Thông tin Công trình & Hạng mục)**: Tên công trình, Chủ đầu tư, Địa chỉ, Mã công trình; Hạng mục (`Kiến trúc` / `Kết cấu` / `Điện` / `Cấp thoát nước` / `Dự toán sơ bộ`), Mã mẫu, Kích thước tổng theo trục (`5000 × 15500 mm`).
   - **Vùng 3 (Tên bản vẽ nổi bật)**: Tiêu đề bản vẽ in hoa **chữ đỏ đậm**, căn trái rõ ràng, không tràn khung.
   - **Vùng 4 (Thông số kỹ thuật ngắn)**: Đơn vị (`mm`), lưu ý kiểm tra hiện trường, tóm tắt thông số riêng của tờ (ví dụ `Ptt = 13,25 kW`, `D2 · 700x2200 · SL 1`).
   - **Vùng 5 (Ma trận Ký duyệt 4 cấp)**: `Thiết kế | Ký`, `Vẽ | Ký`, `Kiểm tra | Ký`, `Duyệt | Ký`.
   - **Vùng 6 (Metadata lưới 2×4)**: `TỈ LỆ`, `NGÀY`, `KHỔ GIẤY` (`A3 ngang`), `TỜ SỐ` (`X/N` chữ đỏ đậm), `BẢN VẼ SỐ` (`KT-11`, `KC-04`, `ME-01-01`, `P-00-03`, `DT-01` — chữ đỏ cỡ lớn), `GIAI ĐOẠN` (`TK THI CÔNG`).
   - **Vùng 7 (Bảng Lần sửa đổi)**: Cột `Lần | Ngày | Nội dung`.
3. **Hệ thống Kích thước 3 lớp chuẩn TCVN 5570 (`3-Tier Dimension Chains`)**:
   - Lớp 1 (ngoài cùng): Kích thước phủ bì tổng thể công trình (`16830`, `5000`).
   - Lớp 2 (giữa): Kích thước tim trục định vị (`1330`, `5300`, `4400`, `4000`, `1800`).
   - Lớp 3 (trong cùng): Kích thước chi tiết tường, ô cửa, đoạn tường xây (`200`, `5000`, `200`, `4300`, `100`...).
   - **Kiểu gạch kích thước (Architectural Tick)**: Gạch chéo `45°` sắc nét kết hợp đường gióng kéo dài vừa phải, chữ số nằm trên đường kích thước (trục ngang) và quay `90°` đọc từ phải sang (trục dọc), không bao giờ đè lên đường nét hoặc đầu chữ khác.
4. **Liên kết chéo giữa các tờ bản vẽ (`Cross-Sheet Callout Hyper-Referencing`)**:
   - Trên mặt bằng `KT-11` có **biểu tượng mũi tên mặt đứng** (`KT-29`, `KT-30`, `KT-31`, `KT-32`), **vết cắt mặt cắt** (`1/KT-33`, `2/KT-34`, `3/KT-35`), và **vùng trích chi tiết nét đứt bo góc đỏ** (`WC 1 -> KT-42`).
   - Trên mặt đứng `KT-29` có **callout chi tiết kiến trúc** (`CT-01 -> KT-39`, `CT-02 -> KT-40`, `LC1 -> KT-57`).
   - Trên mặt bằng sàn `KT-16` có tham chiếu chi tiết lát (`xem tờ KT-58`).
   - Trên mặt bằng trần `KT-62` có vết cắt `A-A`, `B-B` dẫn sang tờ `KT-64`, dẫn tiếp sang `KT-65..69`.
5. **Phân cấp Nét vẽ & Màu sắc (`Visual Hierarchy & Lineweight`)**:
   - Nét cắt kết cấu/tường gạch: Nét đậm (`0.45–0.6mm`), tô hatch vật liệu chuẩn (tường gạch chéo 45°, bê tông cốt thép ký hiệu đặc/đỏ trên mặt bằng kết cấu, gỗ/kính/đá phân biệt rõ).
   - Nét chiếu/nội thất/nền kiến trúc: Nét mảnh xám nhạt (`#64748B` / `#94A3B8`, `0.15–0.25mm`) làm nền cho lớp MEP/Kết cấu nổi bật lên.
   - Lớp nhấn kỹ thuật: Cột BTCT tô đỏ đặc trên `KT-11` & `KC-04`; thép chủ màu đỏ, thép đai màu đen trên `KC-*`; dây/ống phân màu theo hệ thống (`CW` xanh lá, `HW` hồng/đỏ, `SP` vàng nâu, `WP` xanh dương đậm, `RP` xanh cyan).
   - Tiêu đề view dưới mỗi hình vẽ: Chữ in hoa đậm kèm **gạch chân kép đỏ** (`=====`) và dòng `TỈ LỆ 1:XX` màu đỏ phía dưới.
6. **Tích hợp Hình ảnh 3D / Phối cảnh Tách tầng / Trục đo**:
   - Kiến trúc có phối cảnh 45° trái/phải (`KT-03`, `KT-04`), phối cảnh tách tầng (`KT-05`), mặt bằng phối màu (`KT-06`), 3D kiến trúc từng tầng (`KT-12`, `KT-20`), 3D mặt bằng WC (`KT-42`, `KT-45`), 3D cầu thang 2 góc (`KT-50`).
   - Kết cấu có phối cảnh khung BTCT toàn nhà (`KC-03`), phối cảnh mặt bằng móng (`KC-06`), 3D thép móng (`KC-09`, `KC-10`).
   - MEP có phối cảnh hệ thống ĐHKK (`ME-05-03`), phối cảnh cấp nước & thoát nước trên mô hình kiến trúc làm mờ (`P-01-02`, `P-01-03`).
7. **Chuẩn Tiêu chuẩn Việt Nam áp dụng tường minh trên bản vẽ**:
   - Kiến trúc: `TCVN 5570` (Ký hiệu nét/kích thước), `TCVN 5671:2012` (Hồ sơ kiến trúc), `QCVN 01:2021/BXD`.
   - Kết cấu: `TCVN 5574:2018` (Thiết kế kết cấu bê tông & BTCT), `TCVN 5572:2012` (Thống kê cốt thép), `TCVN 9386` (Kháng chấn).
   - Điện & Điện nhẹ: `TCVN 9206:2012`, `TCVN 9207:2012`, `QCVN 12:2014/BXD`.
   - Cấp thoát nước: `TCVN 4513:1988`, `TCVN 4474:1987`, `TCVN 7957:2023`, `TCVN 10334:2014`, `TCVN 5673:2012`, `TCVN 4036:1985`, `TCVN 6077:2012`.
   - Dự toán: `TT 12/2021/TT-BXD` (và cập nhật `TT 38/2026/TT-BXD`), `QĐ 409/QĐ-BXD`.

---

### 1.3. Cấu trúc Chi tiết Từng Bộ Hồ sơ Mẫu

#### A. Hồ sơ 1 — Kiến trúc (`HO_SO_1_KIEN_TRUC_1526.pdf`, 121 trang `KT-01`..`KT-121`)

| Nhóm tờ | Mã hiệu | Nội dung & Quy chuẩn thể hiện |
|---|---|---|
| **0. Bìa & Ký hiệu** | `KT-01`, `KT-02` | Bìa danh mục 3 cột bảng vẽ (121 tờ) + phối cảnh thumbnail; Trang ký hiệu chung, viết tắt, quy ước mặt cắt, hatch vật liệu |
| **1. Phối cảnh & Tổng thể** | `KT-03`..`KT-10` | Phối cảnh tổng thể 45° trái/phải, phối cảnh tách tầng (`KT-05`), mặt bằng phối màu (`KT-06`), Mặt bằng tổng thể 1:100 + Bảng chỉ tiêu KT (`KT-07`), Kích thước Cổng – Hàng rào – Sân (`KT-08..10` gồm mặt bằng, mặt đứng, mặt cắt móng trụ) |
| **2. Mặt bằng các tầng (7 chuyên đề/tầng)** | `KT-11`..`KT-28` | Mỗi tầng có đủ 7 góc nhìn chuyên biệt: **(1)** MB Kiến trúc + cột đỏ + callout; **(2)** 3D Kiến trúc tầng; **(3)** MB Bố trí nội thất; **(4)** MB Bố trí thiết bị; **(5)** MB Kích thước – Định vị tường xây + bảng thống kê chiều dài/m² tường 100/200/300; **(6)** MB Lát sàn + điểm bắt đầu lát + len đá cửa + quy cách viên gạch; **(7)** MB Định vị cửa; **(8)** MB Trần – Bố trí đèn. Cuối nhóm: `KT-27` Thống kê nội thất – thiết bị, `KT-28` Mặt bằng mái |
| **3. Mặt đứng – Mặt cắt – Khai triển tường** | `KT-29`..`KT-41` | 4 Mặt đứng (`KT-29..32`), 3 tờ Khai triển mặt cắt tường mặt tiền (`KT-33..35`, tỉ lệ 1:20–1:30 có trích vách tường chi tiết), 3 Mặt cắt qua nhà `MC 1-1`, `MC 2-2`, `MC 3-3` kèm bảng cấu tạo lớp sàn (`KT-36..38`), Trích chi tiết mặt tiền & lam trang trí (`KT-39..41`) |
| **4. Chi tiết Kiến trúc** | `KT-42`..`KT-110` | **WC (`KT-42..49`)**: mỗi WC có 3 tờ (MB 1:20 + 3D trục đo, Mặt đứng vách 1-2, Mặt đứng vách 3-4) + MB bố trí TB & lát gạch WC. **Cầu thang & Lan can (`KT-50..57`)**: 3D 2 góc + MB 1:25 + Mặt đứng + Mặt cắt + chi tiết song/tay vịn 1:5 + Tam cấp + Lan can ngoài nhà. **Chi tiết cấu tạo (`KT-58..61`)**: Lát gạch nền/len/nẹp/sàn ướt, Cấu tạo sàn, Cấu tạo tường–mái–chống thấm. **Trần thạch cao theo từng phòng (`KT-62..110`)**: mỗi khu trần có bộ 5–7 tờ (Phân loại thi công, Bố trí đèn LED, MC trần A-A/B-B, Khe hắt LED 1:5, MB Khung xương trần chìm, Cấu tạo khung xương 1:2–1:10, Bảng thống kê vật tư trần Vĩnh Tường/Gyproc) |
| **5. Cửa đi – Cửa sổ** | `KT-111`..`KT-121` | 2 tờ Bảng thống kê cửa kèm ảnh mặt đứng thu nhỏ, hệ cửa, màu/kính, SL, DT (`KT-111..112`) + **Mỗi mã cửa `D1..D6, S1..S3` một tờ riêng** (`KT-113..121`) gồm: Mặt đứng ngoài 1:15, MC đứng B-B, MC ngang A-A, Bảng mã thanh nhôm Xingfa (`C3332`, `C3328`, `C3304`, `C3205`, `C3329`), phụ kiện Kinlong, và **3 chi tiết mặt cắt profile 1:2.5 / 1:5** (Đầu cửa, Chân cửa, Khung đứng) |

#### B. Hồ sơ 2 — Kết cấu (`HO_SO_2_KET_CAU_1526.pdf`, 41 trang `KC-00`..`KC-40`)

| Nhóm tờ | Mã hiệu | Nội dung & Quy chuẩn thể hiện |
|---|---|---|
| **0. Bìa & Thuyết minh** | `KC-00`..`KC-03` | Danh mục bản vẽ, Ghi chú chung KC, Bảng hướng dẫn neo/nối/móc/chiều dài nối chồng theo mác BT & đường kính thép, Phối cảnh khung BTCT toàn nhà (`KC-03`) |
| **1. Móng & Đà kiềng** | `KC-04`..`KC-11` | MB Định vị móng – đà kiềng 1:75 kèm bảng thống kê móng đơn `ML1..ML4`, móng đá hộc `MĐ1..MĐ8`, bảng đà kiềng `DK1..DK11` & cảnh báo kiểm tra tiết diện; Bảng thống kê đầy đủ (`KC-05`); Phối cảnh móng (`KC-06`); Chi tiết mặt bằng + mặt cắt từng móng lệch tâm `ML1..ML4` (`KC-07..08`); **3D thép móng** (`KC-09..10`); Chi tiết móng đá hộc (`KC-11`) |
| **2. Cột & Dầm – Sàn** | `KC-12`..`KC-28` | MB Định vị cột + Bảng thống kê cột (`KC-12..13`); Chi tiết mặt đứng + mặt cắt nối thép cột `C1, C2a, C2` (`KC-14`); MB Kết cấu dầm sàn + MB Bố trí thép sàn lớp dưới/trên/gia cường dưới tường xây (`KC-15..19`); **Chi tiết dọc + mặt cắt ngang từng dầm `DP2, D1-01..D2-07, DK1..DK11`** (`KC-20..27`); Chi tiết thép sàn công xôn, ô văng, mái sảnh (`KC-28`) |
| **3. Cầu thang, Lanh tô, Mái** | `KC-29`..`KC-34` | Kết cấu cầu thang thép bản thang + nút gãy 3 chi tiết 1:10/1:15 + bảng thép riêng (`KC-29..30`); Lanh tô – Bổ trụ – Giằng tường (`KC-31`); Kết cấu Bể phốt (`KC-32`); MB Kèo – Xà gồ mái tôn + MC liên kết (`KC-33..34`) |
| **4. Bảng thống kê Thép & Bê tông** | `KC-35`..`KC-40` | **5 tờ Bảng Thống Kê Cốt Thép chuẩn TCVN 5572:2012** (`KC-35..39`) có **hình dạng uốn + kích thước từng đoạn bằng vector** cho từng cấu kiện (Móng, Cột theo tầng, Đà kiềng, Dầm, Sàn, Cầu thang, Lanh tô) + 1 tờ Tổng hợp khối lượng Bê tông – Cốt thép (`KC-40`) |

#### C. Hồ sơ 3 — Điện & Nước (`HO_SO_3_DIEN_NUOC_1526.pdf`, 51 trang: `ME-00-01`..`ME-07-02` & `P-00-01`..`P-06-07`)

| Phân hệ | Mã hiệu | Nội dung & Quy chuẩn thể hiện |
|---|---|---|
| **Phần Điện (30 tờ)** | `ME-00-01..02` | Danh mục bản vẽ Điện (30 tờ) + Quy ước ký hiệu & Thuyết minh TCVN 9206/9207/QCVN 12 |
| | `ME-01-01..04` | Sơ đồ nguyên lý TĐT (3 pha) + TĐ-T2 (hiển thị đủ `P_đặt`, `P_tt`, `Ks`, `Itt`, `Ib`, `MCCB/RCCB/RCBO/SPD`, tiết diện cáp + chiều dài tuyến), Sơ đồ trục đứng cấp điện, **Bảng tính phụ tải – kiểm tra sụt áp `ΔU% ≤ 5%` – chọn CB & dây dẫn** (`ME-01-04`) |
| | `ME-02-01..06` | Tách rõ **MB Chiếu sáng** (có bảng tính độ rọi `QCVN 12:2014 PL C` `Eyc` vs `Ett`) và **MB Định vị đèn – công tắc** (có kích thước định vị tới tâm đèn/công tắc) cho từng tầng |
| | `ME-03-01..07` | Tách rõ **MB Cấp điện ổ cắm**, **MB Định vị ổ cắm – thiết bị** (dimension cụ thể), và **MB Nguồn chờ** |
| | `ME-04-01..03` | MB Điện nhẹ (LAN/WiFi/TV/Camera) các tầng + Sơ đồ nguyên lý điện nhẹ |
| | `ME-05-01..03` | MB Điều hòa – Bình nóng lạnh các tầng + **Phối cảnh 3D hệ thống ĐHKK** kèm bảng BTU & cỡ ống đồng/ngưng |
| | `ME-06-01..03` | MB Chống sét mái + MB Tiếp địa nối đất + Chi tiết kim thu/cọc tiếp địa 1:20 |
| | `ME-07-01..02` | Chi tiết lắp đặt 12 loại thiết bị điện (1:10/1:20, quy định màu ống) + Bảng thống kê vật tư thiết bị điện |
| **Phần Nước (21 tờ)** | `P-00-01..03` | Danh mục (21 tờ) + Sơ đồ nguyên lý tổng quát, Ký hiệu TCVN 5673:2012, **Bảng tính Thủy lực Cấp – Thoát nước** (Đương lượng `N`, lưu lượng `q`, vận tốc `v`, áp lực tự do `H_td` Hazen-Williams, độ dốc `i`, thoát nước mưa, tính toán bể tự hoại 3 ngăn, bảng đầu chờ 9+ thiết bị) |
| | `P-01-01..03` | Sơ đồ nguyên lý trục đứng cấp – thoát nước + **Phối cảnh 3D Cấp nước & Thoát nước trên mô hình kiến trúc bán trong suốt** (`P-01-02`, `P-01-03`) |
| | `P-02-01..03` & `P-03-01..03` | MB Cấp nước & MB Thoát nước Tầng 1, Tầng 2, Tầng Mái |
| | `P-04-01..02` | MB Chi tiết Cấp – Thoát nước từng khu WC & Bếp tỉ lệ lớn 1:20 / 1:50 |
| | `P-06-01..07` | Chi tiết lắp đặt TBVS + đầu chờ 1:20, Hố ga/Phễu thu/Cầu chắn rác, Ống xuyên tường/sàn/BNL, Ống vào/ra bể phốt, Bể tự hoại 3 ngăn 1:20, Bảng thống kê vật tư CTN (+10% hao hụt), Mặt đứng nối ống Bồn nước + Máy NLMT (`ΔH > 300mm`) |

#### D. Hồ sơ 4 — Dự toán Sơ bộ (`HO_SO_4_DU_TOAN_1526.pdf`, 12 trang `DT-00`..`DT-11`)

| Mã hiệu | Nội dung & Giá trị kỹ thuật |
|---|---|
| `DT-00` | Danh mục bản vẽ phần Dự toán sơ bộ (12 tờ A3 ngang) |
| `DT-01` | **Bảng Tổng hợp Dự toán Sơ bộ** gồm 6 khối thông tin trên 1 tờ A3: (1) Bảng tổng hợp chi phí theo 10 hạng mục A..K + Chi phí chung 6% + Thu nhập chịu thuế 5% + Dự phòng 5% + VAT + Đơn giá `đ/m² sàn`; (2) **Bảng Chỉ tiêu Kiểm tra Khối lượng** (`m³ BT/m² sàn` vs chuẩn `0.25–0.45`, `kg thép/m³ BT` vs chuẩn `80–130`, `kg thép/m² sàn` vs chuẩn `25–50`, `triệu đ/m²` vs `5.5–9.5`); (3) **Bảng Đối chiếu Suất đầu tư / m² quy đổi** (Thô, Hoàn thiện cơ bản/khá/cao cấp vs Dự toán chi tiết); (4) **Biểu đồ thanh ngang Cơ cấu chi phí trực tiếp** (%); (5) **Bảng Diện tích sàn theo tầng** (đọc từ mô hình); (6) **13 dòng Lưu ý & Cảnh báo bóc khối lượng** |
| `DT-02`..`DT-07` | **Bảng Dự toán Chi tiết** (6 tờ A3): Cột `TT | Mã hiệu định mức (AB/AF/AE/AK/BA/BB...) | Nội dung công việc | ĐV | Khối lượng | Đơn giá (đ) | Thành tiền (đ) | Diễn giải khối lượng` (ghi rõ công thức xuất phát từ mô hình 3D & kết cấu) |
| `DT-08`..`DT-11` | **Bảng Vật tư Chủ yếu** (4 tờ A3): Chia theo `Vật liệu thô | Thép xây dựng | Vật liệu hoàn thiện | Cửa đi – Cửa sổ | Thiết bị điện | Thiết bị & phụ kiện cấp thoát nước`, có cột `Chủng loại | Mẫu mã | Quy cách | Đơn vị SX tham khảo (Hòa Phát, Viglacera, Xingfa, Schneider, Tiền Phong...) | ĐV | Số lượng (đã + hao hụt) | Ghi chú quy đổi (cây 11.7m, bao 50kg, thùng 18L)` |

---

## Phần 2: Đánh giá Hiện trạng Hệ thống AI Architect (Code Audit + Visual Audit)

### 2.1. Kiểm kê các Module Hiện có trong Codebase

Kiểm chứng trực tiếp tại `ai-architect-backend/src/ai_architect_backend/arch/`:

| Module | LOC | Vai trò hiện tại |
|---|---:|---|
| `drawings_2d.py` | 2,244 | Tạo Smart SVG (3 themes), DXF (`A01..A04`), và `Ho_So_Ban_Ve_Kien_Truc_A3.pdf`; dòng 2076 vẫn gọi `append_mep_and_struct_pdf_sheets` nhúng trang KC/MEP cũ vào file Kiến trúc |
| `drawings_mep_struct.py` | 2,217 | Module legacy vẽ kèm KC/E/M vào file KT (`append_mep_and_struct_pdf_sheets`) và tạo DXF `E01`, `M01` |
| `elevations_2d.py` | 804 | Sinh 4 mặt đứng & mặt cắt SVG/PDF độc lập (`KT05_Mat_Dung_4_Huong.pdf`, `KT06_Mat_Cat_Ngang.pdf`) |
| `cad_symbols_2d.py` | 594 | Ký hiệu cửa, thiết bị vệ sinh, bậc thang, dim 3 lớp, tìm vị trí nhãn không đè (`find_clear_label_pos_pdf`) |
| `aa_blueprint_drawings.py` | 532 | Xuất `Ho_So_Mat_Tien_Blueprint_A3.pdf` từ 3D `blueprint_3d` |
| `sheet_scale.py` | 61 | Snap tỉ lệ chuẩn (`1:50`, `1:75`, `1:100`, `1:200`) và thanh thước tỉ lệ |
| `mep_drawings/canvas_kit.py` | 604 | Khung tên dọc bên phải (`draw_mep_title_block`), tờ bìa (`draw_section_cover_sheet`), `TagPlacer`, `draw_plan_underlay`, `draw_dim_chain`, `group_typical_storeys` |
| `mep_drawings/electrical_sheets.py` | 776 | Xuất `E100–E114` (bìa, đơn tuyến, bảng tải, chiếu sáng, ổ cắm, tiếp địa, chống sét, ĐN, chi tiết, thống kê) |
| `mep_drawings/hvac_sheets.py` | 198 | Xuất `M100–M104` (bìa, mặt bằng ĐHKK + hút mùi từng tầng, thống kê) |
| `mep_drawings/plumbing_sheets.py` | 793 | Xuất `P100–P117` (bìa, sơ đồ nguyên lý + 3D iso thoát/cấp, mặt bằng thoát/cấp, chi tiết WC + 3D, thống kê, chi tiết lắp đặt) |
| `mep_drawings/iso3d_vector.py` | 360 | Chiếu trục đo 3D vector thuần ReportLab cho mạng ống toàn nhà & WC |
| `mep_drawings/mep_dxf.py` | 363 | Xuất `Ban_Ve_MEP_AutoCAD.dxf` thống nhất theo lớp 1:1mm |
| `struct_drawings/sheets.py` | 803 | Xuất `Ho_So_Ban_Ve_Ket_Cau_A3.pdf` (`S100–S110`: bìa+ghi chú, móng, chi tiết móng, dầm sàn, cột, dầm, sàn, thang, thống kê+cổng BBS) |
| `struct_presize.py` + `struct_detailing.py` + `rebar_bbs.py` | 1,294 | Sơ bộ tiết diện TCVN 5574, detailing móng/cột/dầm/sàn/thang, thuật toán tối ưu cắt thép 1D `FFD` (`11.7m`) & cơ chế phê duyệt BBS |
| `qto_engine.py` + `cost_vn.py` + `estimate_pdf.py` | 1,455 | Bóc tách QTO hình học chính xác (trừ giao cắt), tính chi phí `Decimal` VND, so sánh 3 gói vật tư, phương pháp B hao phí vật tư, và `estimate.pdf` (1 trang A4 dọc) |
| `construction_signoff_auditor.py` + `openbim_handover.py` + `flow_handover.py` | 1,682 | Kiểm tra chéo 2D↔3D↔IFC↔BOQ (Role 7), xuất `COBie_Handover.xlsx`, `QA_Issues.bcfzip`, `Thuyet_Minh_Ky_Thuat_va_Submittal.pdf`, đóng gói `Ho_So_Ban_Giao_rev1_Full.zip` |

---

### 2.2. Những Thế mạnh Cốt lõi của Hệ thống Hiện tại (Cần Giữ và Phát huy)

1. **Nền tảng OpenBIM IFC4 & Single Source of Truth vượt trội**: `design_spec.json` đồng bộ trực tiếp ra `design.ifc` (UUIDv5 deterministic), `boq.xlsx`, `COBie_Handover.xlsx`, `QA_Issues.bcfzip`, DXF và PDF. Hồ sơ mẫu (xuất từ SketchUp plugin) không có IFC4/COBie/BCF.
2. **An toàn Kỹ thuật & Chống bịa số liệu (`Null != 0`)**: Hệ thống hiện tại có ranh giới pháp lý rất chuẩn xác — không tự bịa giá trị hợp đồng cho cốt thép chịu lực hoặc cọc móng sâu khi chưa có kỹ sư ký duyệt (`approved_rebar_schedule`), đồng thời có `construction_signoff_auditor.py` (Role 7) kiểm tra chéo.
3. **Tính toán Giá trị bằng `Decimal` & Định mức Hao phí Phương pháp B**: `qto_engine.py` và `cost_vn.py` đã tách rạch ròi Khái toán `m²` (Mode 1), Dự toán chi tiết (Mode 2), So sánh 3 gói hoàn thiện (`Economy / Standard / Premium`), và Quy đổi vật tư mua sắm (`viên gạch`, `bao xi măng 50kg`, `tấm ván khuôn`).
4. **Hạ tầng `mep_drawings/` & `struct_drawings/` đã đi đúng hướng A3 ngang**: Có khung tên dọc bên phải, `TagPlacer`, `iso3d_vector.py`, nhóm tầng điển hình (`group_typical_storeys`), và tách PDF riêng theo bộ môn (`Ho_So_Ban_Ve_Dien_Nuoc_MEP_A3.pdf`, `Ho_So_Ban_Ve_Ket_Cau_A3.pdf`).
5. **Hệ sinh thái 3D Blender Cycles OPTIX & Kit Tham số (`arch/kit/`)**: Đã có `sovereign_agent_studio.py`, `vn_smart_roof.py`, `vn_gate_fence.py`, `vn_kitchen_cabinet.py`, `louver_system.py` — là nguồn đầu vào lý tưởng để kết xuất ảnh phối cảnh/tách tầng/3D WC/3D cầu thang nhúng vào hồ sơ 2D.

---

### 2.3. Bảng Đối chiếu Định lượng: Hiện trạng (`aa-arc-746558`) vs Chuẩn Đích (`ho-so-mau/`)

| Tiêu chí | Hiện trạng (`aa-arc-746558/rev1`) | Chuẩn đích (`ho-so-mau/`) | Khoảng cách (Gap) |
|---|---|---|---|
| **Tổng số trang trọn bộ** | Rời rạc (~61 trang ở 4 PDF + file lẻ `KT05`, `KT06`, `Blueprint`), chưa có PDF trọn bộ | **224–225 trang A3 ngang thống nhất**, có `HO_SO_TRON_BO` | Thiếu hợp nhất & thiếu ~160 tờ chi tiết thi công |
| **Khung tên & Khổ giấy** | **3 kiểu khung tên khác nhau**: `KT` (khung vàng trên cùng), `KC/MEP` (khung xanh dương), `estimate.pdf` (A4 dọc) | **100% A3 ngang**, 1 khung tên dọc 60mm thống nhất, mã tờ `X/N` | Chưa thống nhất layout/typography toàn hệ thống |
| **Hồ sơ Kiến trúc** | `Ho_So_Ban_Ve_Kien_Truc_A3.pdf` 18 trang (`160.6 KB`): trộn cả trang KC/E/M legacy, thiếu mặt đứng/cắt chi tiết trong file chính (bị đẩy ra `KT05`/`KT06`), thiếu 3D, thiếu khai triển tường, thiếu trần từng phòng, thiếu chi tiết cửa | **121 trang** (`KT-01`..`KT-121`): có 3D tách tầng, MB phối màu, cổng hàng rào, 7 view/tầng, 4 mặt đứng + 3 mặt cắt + 3 khai triển tường, chi tiết WC 3 vách + 3D, chi tiết thang 4 tờ, bộ trần từng phòng, chi tiết mặt cắt profile nhôm từng mã cửa | **Lớn nhất**: đang ở mức sơ đồ/cơ sở, chưa đủ chi tiết cho thợ xây/thợ trần/thợ cửa thi công |
| **Hồ sơ Kết cấu** | `Ho_So_Ban_Ve_Ket_Cau_A3.pdf` 10 trang (`76.4 KB`, `S100–S110`): `S102` sơ sài thiếu dim/hatch, `S106` chỉ vẽ 2 hình hộp cột trơ, `S108` chỉ có 3 nét đường sàn, `S110` là hộp đỏ trống không có BBS | **41 trang** (`KC-00`..`KC-40`): đủ thuyết minh bảng neo/nối, 3D khung KC, MB móng + bảng thống kê, 3D thép móng, MB thép sàn 2 lớp + gia cường tường, chi tiết từng dầm dọc/cắt, cầu thang 3 nút gãy, **5 tờ BBS có hình uốn TCVN 5572** | Trung bình–Lớn: thiếu mặt bằng thép sàn, thiếu hình dạng uốn thép vector trong BBS, thiếu 3D thép móng & khung KC |
| **Hồ sơ Điện & Nước (MEP)** | `Ho_So_Ban_Ve_Dien_Nuoc_MEP_A3.pdf` 32 trang (`207.6 KB`, `E100–E114`, `M100–M104`, `P100–P117`): đã có khung tốt nhưng **`E101` bị lỗi `0 kW / 0 A`**, thiếu bảng tính sụt áp & độ rọi, thiếu bảng tính thủy lực & bể tự hoại, `P107`/`M101` bị đè chữ, 3D cấp nước chưa có khung nhà mờ | **51 trang** (30 Điện + 21 Nước): đủ bảng tính phụ tải sụt áp (`ME-01-04`), độ rọi trên MB (`ME-02-*`), tách MB định vị ổ cắm/công tắc có dim, bảng tính thủy lực 9 mục (`P-00-03`), 3D cấp/thoát/ĐHKK trên mô hình kiến trúc mờ, chi tiết bể phốt/hố ga/NLMT | Trung bình: nền tảng `mep_drawings/` tốt, cần sửa bug dữ liệu, thêm bảng tính kỹ thuật & nâng cấp chi tiết |
| **Hồ sơ Dự toán (`BOQ`)** | `estimate.pdf` **1 trang A4 dọc (`39.0 KB`)**: bị **đè chữ ở mục III**, không có bảng công việc chi tiết từng dòng, không có mã hiệu định mức TT 12/2021, không có bảng chỉ tiêu kiểm tra `kg/m²` & `m³/m²`, không có bảng vật tư chủ yếu có thương hiệu | **12 trang A3 ngang (`DT-00`..`DT-11`)**: `DT-01` tổng hợp + kiểm tra định mức + biểu đồ + đối chiếu thị trường; `DT-02..07` bảng chi tiết từng công việc kèm diễn giải khối lượng & mã TT 12/2021; `DT-08..11` bảng vật tư chủ yếu chi tiết | Lớn: dữ liệu `qto.csv` & `estimate.json` thực ra đã có gần đủ, nhưng `estimate_pdf.py` quá sơ sài |

---

### 2.4. Danh mục Lỗi & Khiếm khuyết Đã Kiểm chứng trên Sản phẩm Thực (`aa-arc-746558`)

> Agent triển khai **bắt buộc phải xử lý triệt để** các lỗi cụ thể dưới đây đã quan sát trực tiếp khi đọc PDF và mã nguồn:

1. **Bug lệch tên khóa dữ liệu trên tờ `E101` (`mep_drawings/electrical_sheets.py` vs `elec_router.py`)**:
   - `elec_router.py` (dòng 674–676) đã tính đúng và lưu dưới khóa `p_installed_kw` và `p_calc_kw`, nhưng `electrical_sheets.py` (dòng 133) lại đọc `db.get('installed_kw', 0)` và `db.get('calc_kw', 0)` nên in ra `P_đặt=0 kW | P_tt=0 kW` trên tất cả tủ nhánh `DB-F1..Fn`.
   - Tương tự, `elec_router.py` (dòng 837) lưu `design_current_3p_a`, nhưng `electrical_sheets.py` (dòng 169) lại đọc `esch.get('i_calc_3p_a', 0)` nên in `Dòng tính toán tổng 3P: 0 A` dù biểu đồ pha ngay phía trên hiển thị `45.3 A / 48.4 A / 44.7 A`. **(Chỉ là lỗi lệch tên key ~3 dòng ở Phase 0a, không cần tính lại dòng tổng)**.
   - Chữ bên trong khung đỏ `TỦ ĐIỆN TỔNG MSB-MAIN` bị tràn ra ngoài cạnh trái/phải của hình chữ nhật.
2. **Bug đè chữ nghiêm trọng trên `estimate.pdf` (`estimate_pdf.py` dòng 88–91)**:
   - Tại Mục III (So sánh 3 gói vật tư), dòng chữ `Gói Cao Cấp (Premium — ... (BH 36 tháng)` đè trực tiếp lên chuỗi giá `2,941,980,156 VND` và dính liền `Chênh lệch: +568,304,662 VND` (không có khoảng hở cột).
   - Toàn bộ bảng dự toán chi tiết và vật tư chủ yếu chưa được render ra PDF (dù `qto.csv`, `estimate.json`, `boq.xlsx` đã có dữ liệu).
3. **Lỗi kiến trúc file `Ho_So_Ban_Ve_Kien_Truc_A3.pdf`, sai khổ giấy `KT05/KT06/Blueprint` & ràng buộc `cadfabricAdapter.ts`**:
   - `drawings_2d.py` (dòng 2076) vẫn gọi `append_mep_and_struct_pdf_sheets(c, spec, ...)` khiến file Kiến trúc bị trộn lẫn các trang Kết cấu/Điện/Nước cũ (trùng lặp với `Ho_So_Ban_Ve_Ket_Cau_A3.pdf` và `Ho_So_Ban_Ve_Dien_Nuoc_MEP_A3.pdf`).
   - 3 file phụ trợ `KT05_Mat_Dung_4_Huong.pdf`, `KT06_Mat_Cat_Ngang.pdf`, và `Ho_So_Mat_Tien_Blueprint_A3.pdf` hiện đang bị xuất sai khổ giấy **`793.92 × 561.60 pt` (`280.1 × 198.1 mm` — chỉ bằng ~2/3 khổ A3)**, sẽ trượt ngay cổng kiểm tra A3 nếu không chuẩn hóa về `1190.55 × 841.89 pt`.
   - `ai-architect/server/cadfabricAdapter.ts` (dòng 1647–1687) đang tham chiếu trực tiếp các đường dẫn `drawings/Ho_So_Ban_Ve_Kien_Truc_A3.pdf`, `drawings/Ho_So_Ban_Ve_Ket_Cau_A3.pdf`, `drawings/Ho_So_Ban_Ve_Dien_Nuoc_MEP_A3.pdf`, và `cost/estimate.pdf` — do đó **bắt buộc phải giữ nguyên các đường dẫn tệp hiện có** khi nâng cấp nội dung để không làm gãy API BFF/Frontend.
4. **Lỗi đè nhãn (`Label Collisions`) trên mặt bằng**:
   - **`KT-01`**: Nhãn `Ô THÔNG TẦNG - LAN CAN KÍNH - XUỐNG` đè trực tiếp lên nhãn `Sảnh thang T2` hoặc đường bậc thang; phần `25 BẬC - LÊN` đè lên nét tường/cửa.
   - **`P107` (Cấp nước T1)**: 3 vòng tròn trục đứng (`CW-PPR-D40`, `HW-PPR-D32`, `IW-D25`) chồng lên nhau và chồng lên nét tường/chữ.
   - **`M101` (Điều hòa T1)**: Nhãn 3 dàn nóng (`OD-PHÒNG KHÁCH T1`, `OD-BẾP PHÒNG ĂN T1`) đè lên nhau ở mặt tiền trục 1.
   - **`S101` (Móng)**: Tag `M1 (1150x1150)`, `M2 (1500x1500)` chồng lên nét tường mờ, lưới trục, hoặc đà giằng.
5. **Bản vẽ còn ở dạng sơ đồ hộp (`Schematic / Bare Geometry`) thay vì bản vẽ thi công (`Shop Drawing`)**:
   - **`KT-02B` (Mặt bằng mái)**: Chỉ là một hình chữ nhật trơn có 2 nét đứt chéo và 4 chấm xanh, không có cấu tạo mái Mansard/mái ngói, sê nô, độ dày tường thu nước, vị trí bồn nước/NLMT/kích thước định vị.
   - **`KT-06` (Chi tiết WC)**: Mặt bằng chỉ có đường chéo phễu thu và hình oval tượng trưng, **không có đường kích thước**, không có lưới gạch `300×600`, không có hướng lát, không có mặt đứng 4 vách ốp gạch + cao độ thiết bị, không có hình 3D trục đo. Mặt cắt cấu tạo sàn âm chỉ là 3 hình chữ nhật màu xám đậm đặc không hatch BTCT/vữa.
   - **`S102` (Chi tiết móng)**: Thiếu hatch bê tông/đá lót, thiếu ghi chú danh mục 1..8, thiếu ký hiệu ranh đất lệch tâm (`RANH ĐẤT`), thiếu kích thước đứng (`lót 100`, `đế móng`, `vát`, `cổ móng`).
   - **`S106` (Chi tiết cột)**: Chỉ vẽ mặt cắt vuông và đoạn lồng thép trơ giữa trang trắng, không có cao độ tầng, dầm giao, đoạn nối chồng `40d`, kích thước bước đai dày ở gối.
   - **`S108` (Thép sàn)**: Chỉ là 3 đường thẳng xanh/đỏ trơn không có mặt bằng bố trí thép sàn lớp trên/dưới từng ô sàn (`S1..Sn`), không có thép gia cường dưới tường xây `2Ø12` / `1Ø12`.
   - **`S110` (Thống kê thép BBS)**: Hiển thị nguyên một khung cảnh báo đỏ trống không có dữ liệu định lượng; cần tách rạch ròi: **cho phép xuất bảng thống kê cốt thép SƠ BỘ (`Sơ bộ TCVN 5574 — Chờ KS ký duyệt`) với hình uốn vector đầy đủ để tham khảo kỹ thuật, đồng thời vẫn khóa giá trị thương mại `Null != 0` trong `estimate.json`/`boq.xlsx` cho tới khi KS ký duyệt**.
6. **Thiếu 3 hệ thống hình ảnh trực quan quan trọng**:
   - Chưa nhúng ảnh render 3D Blender/Sovereign Studio (phối cảnh góc, tách tầng, 3D tầng, 3D cầu thang, 3D WC) vào trong PDF Kiến trúc (`KT-*`).
   - `iso3d_vector.py` của Nước mới vẽ khung dây hộp chữ nhật đơn điệu, chưa có ngữ cảnh kiến trúc làm mờ (tường, tủ bếp, cầu thang, thiết bị vệ sinh) như `P-01-02`/`P-01-03` của hồ sơ mẫu; và chưa có 3D ĐHKK (`ME-05-03`) hay 3D kết cấu (`KC-03`).

---

## Phần 3: Kiến trúc Đích — Unified Dossier Engine (`arch/dossier/`), Đồng nhất 2D↔3D & Chuẩn Agent-First

### 3.1. Sơ đồ Kiến trúc Đích

```mermaid
flowchart TB
  subgraph Truth["Single Source of Truth (Immutable per Revision)"]
    SPEC["design_spec.json"]
    IFC["design.ifc (IFC4)"]
    QTO["qto.json / estimate.json (Decimal VND, Null != 0)"]
    SOV["sovereign_studio/renders/*.png"]
  end

  subgraph Calc["Engineering Calculation & Enrichment Layer"]
    EC["elec_router.py + elec_calc_report<br/>(P_tt, Ib, ΔU% <= 5%, Độ rọi QCVN 12)"]
    HC["mep_router.py + plumbing_hydraulic_report<br/>(TCVN 4513/4474, Hazen-Williams, Bể tự hoại)"]
    SC["struct_detailing.py + rebar_bbs.py<br/>(Sơ bộ TCVN 5574 vs Approved BBS)"]
    BC["qto_engine.py + cost_vn.py + norm_display_map.json<br/>(SOURCES.lock.json Safe Codes + KPI Sanity Checks)"]
  end

  subgraph Dossier["Unified Dossier Engine (arch/dossier/)"]
    KIT["sheet_kit.py<br/>Unified A3 Frame, 60mm White-Label Title Block,<br/>DrawBoxLedger QA, 3-Tier Dim, SmartTagPlacer"]
    RBR["render_bridge.py<br/>Blender 4.2 Ortho/Iso/Cutaway PNGs + Vector Fallback"]
    KT["arch_sheets.py (KT-01..KT-N)"]
    KC["struct_sheets.py (KC-00..KC-N)"]
    MEP["mep_sheets.py (ME-00..07 + P-00..06)"]
    DT["boq_sheets.py (DT-00..DT-N)"]
    ASM["master_assembler.py<br/>Merge + Global Page X/N + PDF Bookmarks"]
  end

  subgraph Outputs["Standardized Deliverables"]
    PDF1["Ho_So_Ban_Ve_Kien_Truc_A3.pdf"]
    PDF2["Ho_So_Ban_Ve_Ket_Cau_A3.pdf"]
    PDF3["Ho_So_Ban_Ve_Dien_Nuoc_MEP_A3.pdf"]
    PDF4["Ho_So_Du_Toan_A3.pdf (+ estimate.pdf alias)"]
    PDFALL["Ho_So_Tron_Bo_A3.pdf"]
    DXF["DXF 1:1mm (A01..A04, KC, Ban_Ve_MEP_AutoCAD.dxf)"]
    QA["Role 7 Audit (construction_signoff_auditor.py)"]
  end

  Truth --> Calc --> Dossier
  KIT --> KT & KC & MEP & DT
  RBR --> KT & KC & MEP
  KT --> PDF1
  KC --> PDF2
  MEP --> PDF3
  DT --> PDF4
  PDF1 & PDF2 & PDF3 & PDF4 --> ASM --> PDFALL
  Dossier --> DXF
  Outputs --> QA
```

---

### 3.2. Thiết kế Chi tiết các Module trong `ai-architect-backend/src/ai_architect_backend/arch/dossier/`

#### Module 1: `arch/dossier/sheet_kit.py` (Nền tảng Đồ họa Chung cho Cả 4 Bộ môn)
Thay thế hoàn toàn 3 khung tên rời rạc hiện tại bằng **1 bộ thư viện duy nhất**:
- **Kích thước chuẩn**: `A3_LANDSCAPE = (1190.55, 841.89)` (`420×297mm`), lề ngoài `10mm` (`28.35pt`) trái và `5mm` (`14.17pt`) trên/dưới/phải, vùng khung bản vẽ `FRAME_X0..FRAME_X1`, `FRAME_Y0..FRAME_Y1`.
- **Khung tên dọc bên phải (`60mm` = `170.08pt`, `TB_X0 = FRAME_X1 - 170.08`)**:
  - `draw_unified_title_block(c, spec, meta: SheetMeta, f_reg, f_bld)`:
    - `SheetMeta`: `code` (`KT-11`, `KC-04`, `ME-01-01`, `P-00-03`, `DT-01`), `title`, `discipline` (`Kiến trúc` | `Kết cấu` | `Điện` | `Cấp thoát nước` | `Dự toán sơ bộ`), `scale_str`, `sheet_index`, `total_sheets`, `stage` (`TK THI CÔNG` hoặc `TK CƠ SỞ` tùy trạng thái), `spec_notes: list[str]`, `rev_rows: list[tuple]`, `approval_status` (`PRELIM` | `APPROVED`), `brand_config` (mặc định AI Architect OpenBIM, cho phép white-label qua `company_dir`).
    - Tự động co chữ (`shrink_to_fit`) hoặc ngắt dòng chuẩn cho `TÊN BẢN VẼ` (màu đỏ `#B91C1C`) và `THÔNG SỐ KỸ THUẬT` — **cấm tràn biên hộp**.
- **Bảng Bút nét & Màu sắc chuẩn (`PenWeights` & `Palette`)**:
  - `PEN_SECTION_CUT = 1.4pt`, `PEN_WALL_OUTLINE = 0.9pt`, `PEN_DIM_LINE = 0.35pt`, `PEN_GRID_AXIS = 0.3pt` (dash-dot), `PEN_UNDERLAY = 0.25pt` (`#94A3B8`).
- **Bộ máy Kích thước 3 Lớp (`draw_3tier_dims_tcvn`)**:
  - Lớp 1: Tổng phủ bì; Lớp 2: Khoảng trục (`x_axes` / `y_axes`); Lớp 3: Chi tiết tường – cột – ô cửa.
  - Tự động phát hiện khoảng chật (`< 12pt`) và đẩy chữ số so le (`stagger`) hoặc dùng đường dẫn (`leader`) để **0% đè chữ**.
- **Ký hiệu Tham chiếu chéo (`CalloutPrimitives`)**:
  - `draw_elevation_arrow(...)`, `draw_section_cut_line(...)`, `draw_detail_callout_box(...)` (khung nét đứt đỏ bo góc + bubble `WC 1 / KT-42`), `draw_view_header(c, cx, y, title, scale_str, f_bld)` (tiêu đề + **gạch chân kép đỏ** + `TỈ LỆ ...`).
- **`SmartTagPlacer` (Chống đè nhãn toàn cục bằng 2D AABB + Quadtree/Grid)**:
  - Đăng ký sẵn **chướng ngại vật (`obstacles`)**: tường, cột, cầu thang, lưới trục, đường dim, và toàn bộ nhãn đã đặt trước.
  - Khi đặt nhãn mới, thử 8 hướng xung quanh điểm neo (khoảng cách tăng dần); nếu không có chỗ trống, tìm vùng trống gần nhất và vẽ đường dẫn mảnh (`leader line`) kết thúc bằng chấm tròn `1.2pt`. **Tuyệt đối không đặt nhãn đè lên chướng ngại vật đã đăng ký**.
- **Thành phần Bảng & Biểu đồ Vector (`VectorTable`, `HorizontalBarChart`, `LegendCard`)**:
  - Tự động tính chiều cao từng hàng theo số dòng chữ đã wrap, tự động phân trang khi bảng dài (`paginate_table`), tự động căn phải số tiền/khối lượng, và kiểm tra `row_width` trước khi vẽ để không bao giờ tái diễn lỗi đè cột như `estimate.pdf`.
- **Sổ ghi Khung bao Kiểm định Trực tiếp lúc Vẽ (`DrawBoxLedger` — Cốt lõi cho Cổng QA PDF)**:
  - Vì `pypdf` chỉ đọc được tọa độ điểm đặt chữ chứ không tính được bề rộng thực của chuỗi glyph (và `.venv` mặc định không cài `pymupdf`/`pdfplumber`), `sheet_kit.py` tích hợp sẵn `DrawBoxLedger`: mọi hàm vẽ chữ (`draw_text`, `draw_dim`, `place_tag`, `draw_table_cell`, `draw_title_block`) tự tính chính xác hộp bao `(x0, y0, x1, y1)` bằng `pdfmetrics.stringWidth(text, font_name, font_size)` và chiều cao font, ghi vào `ledger.json` (hoặc trả về trực tiếp trong bộ nhớ khi chạy test) để kiểm tra đè chữ và tràn khung với độ chính xác `0.01 pt` mà không phụ thuộc thư viện ngoài.

#### Module 2: `arch/dossier/render_bridge.py` (Cầu nối Ảnh 3D Blender & Chiếu Trục đo Kỹ thuật)
- Tận dụng `blender_warm_daemon.py` / `sovereign_agent_studio.py` / `scene.blend` để render **ảnh nền trắng sạch (`clay/architectural line + material`, transparent/white studio background)** lưu cache trong `<rev_dir>/dossier_renders/` theo hash của `design_spec.json`:
  - `persp_45_left.png`, `persp_45_right.png` (`KT-03`, `KT-04`)
  - `exploded_storeys.png` (`KT-05` — tách các tầng theo trục Z + giữ lại nét gióng đứt vector trên ReportLab)
  - `plan_color_<sid>.png` (`KT-06` — top orthographic render có đổ bóng nội thất)
  - `iso_3d_<sid>.png` (`KT-12`, `KT-20` — cutaway 3D từng tầng)
  - `wc_3d_<wc_id>.png` (`KT-42..` — cutaway 3D phòng WC)
  - `stair_3d_<st_id>_cam1/2.png` (`KT-50` — 2 góc 3D cầu thang)
  - `struct_frame_3d.png` (`KC-03` — mô hình khung BTCT toàn nhà)
  - `mep_arch_ghost_<view>.png` (`P-01-02`, `P-01-03`, `ME-05-03` — ảnh nền kiến trúc wireframe/opacity 20% để vẽ đè ống MEP vector sắc nét lên trên!)
- **Cơ chế Fallback bắt buộc (Headless / Fast CI mode)**: Nếu môi trường không bật Blender hoặc đang chạy unit test nhanh (`DOSSIER_FAST_VECTOR_3D=1`), tự động sinh hình chiếu trục đo 3D vector bằng Python (nâng cấp từ `iso3d_vector.py` có vẽ tường/sàn/cột bán trong suốt) để pipeline không bao giờ bị lỗi hay trang bị trống.

#### Module 3: `arch/dossier/arch_sheets.py` (Hồ sơ Kiến trúc `KT-01`..`KT-N`)
Tách sạch khỏi code legacy KC/MEP ở `drawings_2d.py` (ngừng gọi `append_mep_and_struct_pdf_sheets`), gộp `elevations_2d.py` (`KT05`/`KT06`) vào đúng bộ Kiến trúc:
- **Nhóm 0 (`KT-01..02`)**: Trang Bìa & Danh mục bản vẽ Kiến trúc (bảng 3 cột + ảnh phối cảnh nhỏ) + Trang Ký hiệu chung, từ viết tắt, quy ước mặt cắt & hatch vật liệu.
- **Nhóm 1 (`KT-03..10`)**:
  - `KT-03`, `KT-04`: Phối cảnh tổng thể 45° Trái & Phải.
  - `KT-05`: Phối cảnh tách tầng (ảnh tách tầng + đường gióng trục Z đứt nét).
  - `KT-06`: Mặt bằng phối màu các tầng.
  - `KT-07`: Mặt bằng tổng thể khu đất (`1:100`, ranh đất, chỉ giới xây dựng, khoảng lùi, bảng chỉ tiêu KT).
  - `KT-08..10`: Chi tiết Cổng – Hàng rào – Sân (đọc trực tiếp từ `spec["vn_gate_fence"]` và `spec["landscape_elements"]`).
- **Nhóm 2 (`KT-11..KT-28+` — Mở rộng động theo số tầng `len(occ_storeys)`)**:
  - Mỗi tầng chính (`Tầng 1`, `Tầng 2`, ...; nếu có nhiều tầng giống hệt nhau có thể ghép điển hình nếu cấu hình compact, mặc định full mode tách đủ từng tầng) sinh **bộ bản vẽ chuyên đề tách bạch** (không nhồi nhét mọi thứ vào 1 mặt bằng):
    1. **MB Kiến trúc** (`1:75`): Tường hatch gạch, cột BTCT tô đỏ, tên phòng + diện tích, ký hiệu cửa `Đ1/S1`, mũi tên mặt đứng + vết cắt + vùng chi tiết WC/thang.
    2. **3D Kiến trúc tầng**: Ảnh cutaway 3D tầng đó.
    3. **MB Bố trí nội thất & Thiết bị**: Bố trí đồ rời có mã `G1, TĐ1, TA1, SF1...` khớp bảng thống kê `KT-27`.
    4. **MB Kích thước – Định vị tường xây**: Ẩn nội thất mờ, dim chi tiết từng đoạn tường xây & lỗ mở cửa, kèm bảng thống kê chiều dài & m² tường theo loại (`Tường 200`, `Tường 100`, `Tường 300`).
    5. **MB Lát sàn**: Hatch gạch thực tế theo `floor_finishes` (`600×600`, `800×800`, `300×600`), mũi tên điểm bắt đầu lát, độ dốc `i=1-2%` về phễu thu, len đá cửa đi, bảng mã sàn & quy cách viên gạch.
    6. **MB Định vị cửa**: Làm mờ nội thất, highlight lỗ mở + dim vị trí mép cửa tới trục + cao độ bậu cửa.
    7. **MB Trần – Bố trí đèn (tổng tầng)**: Cao độ trần từng phòng, vị trí đèn downlight/LED hắt.
  - **Bảng Thống kê Nội thất – Thiết bị** (tổng hợp toàn nhà theo mã phòng/mã đồ).
  - **Mặt bằng Mái chi tiết** (đọc `spec["vn_smart_roof"]`, độ dốc mái, máng xối, phễu thu mái, bồn nước inox, giàn NLMT, ô lấy sáng, tường thu hồi/lan can mái).
- **Nhóm 3 (`KT-29..KT-41` — Mặt đứng, Mặt cắt & Khai triển tường)**:
  - **4 Mặt đứng riêng từng tờ** (Trục A-B, Trục 1-5, Trục B-A, Trục 5-1): Có cao độ từng tầng, dim 2 bên, ghi chú vật liệu hoàn thiện, callout trích chi tiết mặt tiền + trích nhỏ mặt cắt tường bên cạnh.
  - **2–3 tờ Khai triển Mặt cắt tường Mặt tiền (`1:20 / 1:25`)**: Trích chi tiết sảnh, ban công, ô văng, gờ chỉ, lan can theo mặt đứng.
  - **2–3 Mặt cắt qua nhà (`MC 1-1`, `MC 2-2`, `MC 3-3`)**: Có cấu tạo sàn các tầng (`ST1, ST4, NỀN`), cao độ đáy móng/cốt sân/cốt sàn/đỉnh mái/đỉnh bồn nước, thấy nội thất & cầu thang bên trong.
  - **Chi tiết kiến trúc mặt tiền & Lam trang trí (`louver_system.py`)**.
- **Nhóm 4 (`KT-42..` — Chi tiết Kiến trúc Thi công)**:
  - **Chi tiết từng WC (`3 tờ/WC` hoặc tối thiểu `2 tờ/WC` đối với WC giống nhau)**:
    - Tờ 1: Mặt bằng WC `1:20` (dim đầy đủ, lưới gạch 300×600, phễu thu, độ dốc, thiết bị) + Hình 3D trục đo WC.
    - Tờ 2 & 3: Mặt đứng triển khai 4 vách tường WC (`1:25`) thể hiện gạch ốp `300×600`, cao độ đầu chờ cấp/thoát nước, gương, vách kính tắm, thanh treo.
  - **Chi tiết Cầu thang (`4 tờ`)**: 3D 2 góc + MB 1:25 đánh số từng bậc; Mặt đứng + Chi tiết lan can; Mặt cắt thang 1:40; Chi tiết song/con tiện/tay vịn `1:5 / 1:10`.
  - **Chi tiết Lan can ban công/mái & Tam cấp** (`2–3 tờ`).
  - **Chi tiết Lát gạch & Cấu tạo sàn – tường – mái – chống thấm** (`4 tờ` chuẩn mẫu: lát nền/len/nẹp cửa, lát sàn ướt WC, cấu tạo các loại sàn, cấu tạo tường/mái/chống thấm cổ ống/sê nô).
  - **Chi tiết Trần thạch cao theo phòng chính**: Phân loại thi công + Đèn LED + Mặt cắt trần `A-A, B-B` (`1:10`) + Chi tiết khe hắt LED/khe âm (`1:5`) + Mặt bằng khung xương trần chìm (xương chính/phụ/ty treo) + Cấu tạo khung xương + Thống kê vật tư trần.
- **Nhóm 5 (Cửa đi – Cửa sổ)**:
  - **Bảng thống kê Cửa đi – Cửa sổ**: Có hình vẽ mặt đứng thu nhỏ từng mã `Đ1..Đn, S1..Sn`, chủng loại, hệ cửa, màu/kính, quy cách, số lượng, diện tích `m²`, vị trí tầng.
  - **Mỗi loại cửa 1 tờ chi tiết riêng**: Mặt đứng ngoài `1:15` (dim phủ bì & thông thủy), MC đứng `B-B`, MC ngang `A-A`, Bảng mã thanh nhôm (ví dụ Xingfa 55: `C3332`, `C3328`, `C3304`, `C3205`, `C3329` hoặc khung gỗ/composite từ `arch_libraries/catalog/door_profiles.json`), phụ kiện, quy trình lắp đặt, và **3 chi tiết mặt cắt profile tỉ lệ `1:2.5 / 1:5`** (Đầu cửa, Chân cửa, Khung đứng).

#### Module 4: `arch/dossier/struct_sheets.py` (Nâng cấp `struct_drawings/sheets.py` lên `KC-00`..`KC-N`)
Giữ nguyên nguyên tắc `Null != 0` nhưng **lấp đầy toàn bộ khoảng trống hình học kỹ thuật**:
- **Stamp trạng thái rõ ràng ở đầu trang**:
  - Chưa ký: `"BẢN VẼ KẾT CẤU SƠ BỘ THEO TCVN 5574:2018 — CHỈ DÙNG THAM KHẢO KỸ THUẬT, CHỜ KỸ SƯ KẾT CẤU THẨM TRA & KÝ DUYỆT TRƯỚC THI CÔNG (HỢP ĐỒNG GIỮ NULL != 0)"`.
  - Đã ký (`bbs_approved=True`): `"ĐÃ THẨM TRA & PHÊ DUYỆT BBS BỞI KỸ SƯ: <Tên> — CHỨNG CHỈ <Số>"`.
- **Nâng cấp các tờ Kết cấu**:
  1. `KC-00..03`: Danh mục bản vẽ, Ghi chú chung KC, **Bảng hướng dẫn chung TCVN 5574:2018** (chiều dài neo, nối chồng vùng kéo/nén theo mác bê tông `B20/B25` & mác thép `CB300/CB400`, chiều dài móc đai `135°`, bước kê con kê), và **Phối cảnh khung BTCT toàn nhà (`KC-03`)**.
  2. `KC-04..11`: MB Định vị móng & đà kiềng (`1:75`) + Bảng thống kê đầy đủ (`KC-05`) + Phối cảnh móng (`KC-06`) + Chi tiết từng loại móng (Mặt bằng + Mặt cắt đứng có lớp lót B10, nét hatch bê tông/đất, dim đứng đầy đủ, ghi chú 1..8, đánh dấu `RANH ĐẤT` nếu móng lệch tâm) + **3D thép móng vector isometric** (vẽ đủ lưới thép đáy 2 phương, móc bẻ 2 đầu, thép chờ cổ cột, đai cổ cột).
  3. `KC-12..14`: MB Định vị cột + Bảng thống kê cột (`KC-13`) + Chi tiết cột (`KC-14`: mặt đứng xuyên các tầng từ cổ cột tới mái, thể hiện dầm giao từng tầng, vùng nối chồng `40d`, vùng tăng cường đai `a100` ở 2 đầu cột, và mặt cắt `1-1`, `2-2`, `3-3` có kích thước).
  4. `KC-15..19`: Cho mỗi tầng sàn (`Tầng 2..Tầng Mái`), tách thành **2 tờ riêng**: (a) MB Kết cấu dầm sàn (kích thước tiết diện dầm `D1-01 200×350`, chiều dày & cao độ ô sàn `S1 h=120`, lỗ thông tầng) và (b) **MB Bố trí thép sàn** (thép lớp dưới X/Y `(1)(2)`, thép mũ lớp trên `(3)(4)` vươn `L/4`, thép gia cường dưới tường xây `2Ø12` / `1Ø12` + chi tiết mặt cắt thép gia cường dưới tường xây).
  5. `KC-20..27`: **Chi tiết từng nhóm dầm** (3–4 dầm/tờ): vẽ mặt cắt dọc dầm đầy đủ 3 vùng gối/nhịp/gối, cắt thép tăng cường bụng/lưng, chỉ rõ vị trí nối chồng thép, và 2–3 mặt cắt ngang (`MC 1-1 GỐI`, `MC 2-2 NHỊP`) có số hiệu thanh thép khoanh tròn.
  6. `KC-28..34`: Chi tiết sàn công xôn/ô văng/mái sảnh; Kết cấu cầu thang (`MC A-A`, `MC B-B`, 3 nút phóng to `1:10/1:15` ở dầm trên/góc gãy/chân thang + bảng thép thang); Lanh tô – Bổ trụ – Giằng tường; Kết cấu bể phốt; MB Kèo – Xà gồ mái tôn/mái ngói (nếu hệ mái là mái tôn/khung thép).
  7. `KC-35..40`: **Bảng Thống kê Cốt thép chuẩn TCVN 5572:2012** (vẽ **hình dạng uốn thép bằng vector** kèm chiều dài từng đoạn móc/bụng/cánh, phân cột khối lượng `Ø≤10`, `10<Ø≤18`, `Ø>18`) + Tờ Tổng hợp Bê tông – Cốt thép. Khi `bbs_approved=False`, gắn watermark mờ chéo trang `"SƠ BỘ THAM KHẢO — CHƯA KÝ DUYỆT"` nhưng vẫn hiển thị đầy đủ hình học & bảng tính kỹ thuật để kỹ sư rà soát nhanh.

#### Module 5: `arch/dossier/mep_sheets.py` (Nâng cấp `mep_drawings/` lên chuẩn `ME-00..07` & `P-00..06`)
- **Tách rõ sửa bug nhanh (Phase 0a) và mở rộng bảng tính kỹ thuật (Phase 2)**:
  - **Ở Phase 0a**: Chỉ sửa ~3 dòng đọc đúng khóa `p_installed_kw`, `p_calc_kw`, `design_current_3p_a` trong `electrical_sheets.py` (`E101`) và mở rộng hộp `MSB-MAIN` — không tính lại tải tổng.
  - **Ở Phase 2**: Mở rộng `elec_router.py` & `mep_sheets.py` để tính thêm độ sụt áp `ΔU%` từng lộ nhánh và độ rọi `Lux` từng phòng. **Mọi tờ bảng tính kỹ thuật tự động (`ME-01-04`, `P-00-03`) bắt buộc đóng dấu `"BẢNG TÍNH SƠ BỘ TỰ ĐỘNG — CHỜ KỸ SƯ CHUYÊN NGÀNH KIỂM TRA & KÝ DUYỆT"` cho tới khi có phê duyệt chính thức**.
  - Bổ sung `ME-00-02` (Ký hiệu & Thuyết minh chung phần Điện) và **`ME-01-04` (Bảng tính Phụ tải – Kiểm tra sụt áp `ΔU% ≤ 5%` – Chọn CB & Tiết diện dây)**; tách MB Chiếu sáng (có **Bảng tính độ rọi `QCVN 12:2014 PL C`** cho từng phòng) & MB Định vị Đèn – Công tắc (có dim định vị); tách MB Ổ cắm & MB Định vị ổ cắm/nguồn chờ; bổ sung **`ME-05-03` (Phối cảnh 3D Hệ thống ĐHKK + Bảng BTU/Ống đồng/Ngưng)**; bổ sung **`ME-07-01` (12 Chi tiết lắp đặt thiết bị điện chuẩn `1:10` & bảng màu ống luồn dây)**.
  - Bổ sung **`P-00-03` (Bảng tính Thủy lực Cấp – Thoát nước chuẩn TCVN 4513:1988 & TCVN 4474:1987)** gồm 9 bảng con: Đương lượng thiết bị, Tính toán đoạn ống cấp nước (`q`, `v`), Tính chọn Bồn mái & Bơm (`H`, `Q`, `N`), Ống đứng thoát (`q_th` vs `[q]`), Độ dốc ống thoát, Thoát nước mưa (`Q = K·F·q5/10000`), Tính toán thể tích Bể tự hoại 3 ngăn (`Vn + Vb + Vt + Vv`), Kiểm tra áp lực tại thiết bị bất lợi nhất (`H_td ≥ 1m` theo Hazen-Williams), và Bảng đầu chờ từng thiết bị.
  - Nâng cấp `P-01-02`, `P-01-03` (3D Cấp nước & Thoát nước): chèn ảnh kiến trúc làm mờ hoặc wireframe 3D kiến trúc từ `render_bridge.py` làm nền dưới các tuyến ống 3D vector màu.
  - Nâng cấp `P-04-01..02` (Chi tiết Cấp – Thoát nước từng WC & Bếp `1:20`) và `P-06-01..07` (Bể tự hoại 3 ngăn, Hố ga, Phễu thu, Ống xuyên sàn/tường, Đấu nối Bồn nước + NLMT `ΔH > 300mm`).
  - Dùng `SmartTagPlacer` sửa triệt để lỗi đè nhãn ở `P107` và `M101`.

#### Module 6: `arch/dossier/boq_sheets.py` (Nâng cấp `cost/estimate.pdf` → Bộ `DT-00`..`DT-N` A3 Ngang)
Thay thế nội dung `cost/estimate.pdf` (1 trang A4 dọc) bằng bộ hồ sơ Dự toán A3 ngang đa trang (**bắt buộc ghi trực tiếp ra đúng đường dẫn `cost/estimate.pdf` mà `cadfabricAdapter.ts:1677` đang đọc**, đồng thời có thể xuất bản sao tại `drawings/Ho_So_Du_Toan_A3.pdf`):
- **`DT-00` (Danh mục Bản vẽ Dự toán)** + Ghi chú chung về nguồn đơn giá từ `SOURCES.lock.json`.
- **`DT-01` (Bảng Tổng hợp Dự toán Sơ bộ — Dashboard A3 6 vùng)**:
  1. Bảng tổng hợp chi phí trực tiếp theo các nhóm công việc phát sinh thực tế (`A. Đất–Móng–Nền` .. `K. Sân`) + `Chi phí chung` + `Thu nhập chịu thuế tính trước` + `Dự phòng` + `VAT` + `Tổng cộng hạng mục đã đủ dữ liệu` + `Bằng chữ` + `đ/m² sàn`.
  2. **Bảng Chỉ tiêu Kiểm tra Khối lượng (`Engineering Sanity Checks`) — Quy tắc xử lý nghiêm ngặt với `Null != 0` & Nguồn tham chiếu**:
     - Các ngưỡng so sánh (`0.25–0.45 m³ BT/m² sàn`, `80–130 kg thép/m³ BT`, `25–50 kg thép/m² sàn`, `5.5–9.5 triệu đ/m²`) **bắt buộc ghi rõ tiêu đề phụ: `"Ngưỡng tham khảo thông lệ thị trường nhà ở dân dụng (không phải quy chuẩn pháp lý bắt buộc)"`**.
     - **Quy tắc chống mâu thuẫn với luật `Null != 0`**: Chừng nào chưa có kỹ sư ký duyệt BBS (`approved_rebar_schedule == null`), hai dòng `Hàm lượng thép / m³ BT` và `Thép / m² sàn` ghi trạng thái chính thức là **`"Chờ duyệt KS (Null != 0)"`**; nếu đã chạy `prelim_rebar_bbs` (từ Phase 3) thì chỉ được hiển thị thêm ghi chú phụ tách biệt **`"(Ước tính sơ bộ TCVN 5574: ~XX kg/m³ — chỉ tham khảo kỹ thuật, TUYỆT ĐỐI KHÔNG cộng vào tổng tiền dự toán)"`**.
  3. **Bảng Đối chiếu Suất đầu tư / m² quy đổi (Tham khảo thị trường)**: hệ số quy đổi theo thông lệ thị trường (`Sàn 100%`, `Móng 30–50%`, `Sân thượng 50%`, `Mái 30–70%`) kèm nhãn tham khảo thị trường + Bảng so sánh 3 gói `Economy / Standard / Premium` của AI Architect (sửa sạch lỗi đè chữ!).
  4. **Biểu đồ thanh ngang Cơ cấu Chi phí Trực tiếp (%)** bằng vector ReportLab.
  5. **Bảng Diện tích Sàn theo tầng** (đọc từ `areas.json`).
  6. **Mục Lưu ý & Cảnh báo Minh bạch (`Null != 0`)**: liệt kê rõ cổng nào chưa duyệt giá trị (thép chưa ký BBS, cọc địa chất...) và cảnh báo bóc tách từ mô hình.
- **`DT-02..` (Bảng Dự toán Chi tiết từng Công việc — Tuân thủ `SOURCES.lock.json`)**:
  - **Nghiêm cấm Agent tự suy diễn hoặc bịa mã hiệu định mức Bộ Xây dựng (`AF.11110`, `AB.25102`...) từ trí nhớ LLM**: Kiểm tra thực tế `arch_libraries/norms_materials/SOURCES.lock.json` cho thấy `TT 38/2026/TT-BXD`, `TT 37/2026`, `TT 36/2026` đang ở trạng thái `"ENTRY_VERIFIED_ANNEX_NOT_INGESTED"` và `base_norms_vn.json` đang ở trạng thái `"DEMO_FIXTURE"` (`DEMO-VN-2026Q4-NOT-OFFICIAL-QUOTE`). Do đó:
    - Chỉ in mã hiệu định mức nhà nước khi dòng đó đã được ánh xạ từ bảng dữ liệu được khóa nguồn hợp lệ trong `SOURCES.lock.json`.
    - Mọi dòng thuộc `base_norms_vn.json` chưa nạp phụ lục BXD chính thức phải in `work_code` nội bộ kèm nhãn minh bạch `[DEMO / TT]` đúng chính sách của `SOURCES.lock.json`.
  - Cột `Diễn giải khối lượng` in rõ công thức toán học truy xuất ngược về `design_spec.json` / `qto.json` (ví dụ: `tường 200: Σ L 38.3m × cao - ô cửa = ... m²`).
  - Các dòng có giá trị `None` (`Null != 0`) hiển thị chữ `"Chờ duyệt KS"` màu đỏ, **không bao giờ in `0 đ`**.
- **`DT-08..DT-11+` (Bảng Vật tư Chủ yếu — Procurement BOM)**:
  - Phân nhóm: `Vật liệu thô | Thép xây dựng | Vật liệu hoàn thiện | Cửa đi – Cửa sổ | Thiết bị điện | Thiết bị & phụ kiện cấp thoát nước`.
  - Hiển thị đủ quy cách đóng gói mua sắm (`bao 50kg`, `cây 11.7m`, `thùng 18L`, `thùng gạch 1.44m²`, `đã + % hao hụt`) từ `method_b_resources` & `bom_procurement.csv`, kèm cột `Đơn vị sản xuất tham khảo` theo `material_tiers.py`.

#### Module 7: `arch/dossier/master_assembler.py`
- Hợp nhất 4 bộ PDF (`KT`, `KC`, `ME+P`, `DT`) thành 1 tệp duy nhất `drawings/Ho_So_Tron_Bo_A3.pdf`:
  - Chèn trang bìa tổng `KT-00` ở đầu (`BÌA - DANH MỤC TỔNG HỢP TOÀN BỘ HỒ SƠ` liệt kê tổng số tờ của cả 4 phần).
  - Đóng dấu số trang toàn cục `TỜ SỐ: X / N_TOTAL` đồng bộ ở khung tên (hoặc pass danh sách toàn cục trước khi render / stamp vector sạch sẽ sau merge).
  - Gắn **PDF Outline Bookmarks** phân cấp 2 tầng (`I. KIẾN TRÚC` → `KT-01..`, `II. KẾT CẤU` → `KC-00..`, `III. ĐIỆN` → `ME-00..`, `IV. CẤP THOÁT NƯỚC` → `P-00..`, `V. DỰ TOÁN` → `DT-00..`).

---

### 3.3. Mở rộng Dữ liệu trong `design_spec.json`, `spec_schema.py` & `arch_libraries/`

Để các sheet mới chạy hoàn toàn **100% theo dữ liệu thực của từng dự án** (không hardcode theo nhà mẫu 5×15.5m):

1. **`arch_libraries/norms_materials/norm_display_map.json`** (Mới — tuân thủ `SOURCES.lock.json`): Ánh xạ `work_code` của `base_norms_vn.json` → `{display_code, source_id, review_state, waste_pct, unit_pack, ref_manufacturers, sanity_kpi_group}`. Chừng nào `SOURCES.lock.json` còn ghi `ENTRY_VERIFIED_ANNEX_NOT_INGESTED`, `display_code` phải giữ nhãn `[DEMO / TT]` thay vì tự điền mã BXD chưa kiểm chứng.
2. **`arch_libraries/catalog/door_profiles.json`** (Mới): Định nghĩa chi tiết mặt cắt nhôm Xingfa hệ 55 (`C3328`, `C3332`, `C3304`, `C3205`, `C3329`, trọng lượng `kg/m`), cửa gỗ công nghiệp/tự nhiên (khuôn bao, nẹp chỉ, cánh dày 40–45mm), và cửa WC chống nước, dùng cho các tờ chi tiết cửa `KT-113+`.
3. **Các trường bổ sung (tính toán tự động nếu thiếu) trong `design_spec.json`**:
   - `floor_finishes`: Danh sách vùng lát gạch theo phòng (`code: ST1/ST3/ST4/SW1`, `tile_mm`, `grout_mm`, `start_corner`, `slope_pct`, `substrate_layers`).
   - `ceiling_zones`: Danh sách vùng trần thạch cao (`room_id`, `ceiling_type`, `drop_mm`, `cove_led_m`, `frame_spacing_mm`, `gyproc_board_mm`).
   - `elec_calc_report`: Kết quả tính phụ tải, hệ số `K_đt`, `cosφ`, `I_b`, `I_cp`, `ΔU%`, độ rọi từng phòng `E_tt` vs `E_yc` (`QCVN 12:2014`).
   - `plumbing_hydraulic_report`: Đương lượng `ΣN`, lưu lượng từng nhánh, cột áp bơm `H`, bể tự hoại 3 ngăn (`Vn, Vb, Vt, Vv`), áp lực tự do điểm bất lợi nhất (`H_td`).
   - `prelim_rebar_bbs`: Bảng hình dạng uốn & khối lượng thép sơ bộ theo `TCVN 5574/5572` (tách biệt hoàn toàn với `approved_rebar_schedule` để giữ luật `Null != 0` trong BOQ).

---

### 3.4. Kiến trúc Đồng nhất 2D ↔ 3D Nội–Ngoại thất ↔ Kết cấu ↔ MEP & Hệ thống Minh họa Chi tiết (Chống "Khối hộp")

Để khắc phục triệt để tình trạng thiết bị chỉ là hình hộp chữ nhật/oval sơ sài (`cad_symbols_2d.py` L199 không xoay theo `rot_deg`, `bim_families.py` chỉ lưu `bbox_mm` tách rời khỏi `mep_port_graph.py`) và đảm bảo **100% khớp kích thước – vị trí – hình dáng** giữa Kiến trúc 2D ↔ Kết cấu ↔ MEP ↔ 3D Web (`Three.js`) ↔ 3D Photoreal (`Blender Sovereign`), hệ thống triển khai theo **4 trụ cột đồng bộ**:

#### Trụ cột 1: Unified BIM Family Asset Pack (`arch_libraries/families/<family_id>/` + nâng cấp `bim_families.py`)
Mỗi thiết bị/nội thất/cấu kiện là **1 gói duy nhất** chứa đủ 5 biểu diễn đồng bộ cùng `bbox_mm` và điểm neo `pivot = "back_center_bottom"` (giữa chiều rộng, sát mép lưng tường, chạm sàn):

```json
{
  "family_id": "SAN-TOILET-1PC-305",
  "ifc_class": "IfcSanitaryTerminal",
  "bbox_mm": [380, 700, 760],
  "pivot": "back_center_bottom",
  "clearance_mm": { "front": 550, "left": 180, "right": 180, "back": 0 },
  "ports_local_mm": {
    "CW": { "pos": [-150, 0, 200], "dn": 20, "dir": [0, 1, 0] },
    "SP": { "pos": [0, 305, 0],    "dn": 110, "dir": [0, 0, -1] }
  },
  "representations": {
    "plan_2d":   "blocks/toilet_1pc_plan.svg",
    "front_2d":  "blocks/toilet_1pc_front.svg",
    "side_2d":   "blocks/toilet_1pc_side.svg",
    "dxf_block": "blocks/toilet_1pc.dxf",
    "web_3d":    "meshes/toilet_1pc_lod2.glb",
    "studio_3d": "meshes/toilet_1pc_pbr.blend"
  }
}
```

- **Bộ 30+ CAD Vector Block chi tiết chuẩn TCVN/ISO (thay thế hoàn toàn khối hộp)**:
  1. **Thiết bị vệ sinh (WC & Giặt)**: Bồn cầu 1 khối (két nước + vành sứ + nắp bo cong), bồn cầu két âm tường, lavabo âm bàn/tủ gương + vòi gật gù, sen cây/sen âm trần + vách kính cường lực 10mm + bản lề, bồn tắm nằm, phễu thu sàn inox vuông có lưới, máy giặt cửa ngang (`lồng + bảng điều khiển`).
  2. **Bếp & Nội thất**: Hệ tủ bếp chữ I/L (`chậu rửa đôi có bàn chờ + bếp từ 2/3 vùng + máy hút mùi`), đảo bếp, sofa chữ L / sofa văng (tựa lưng + tay vịn + gối trang trí + bàn trà), bàn ăn 4/6/8/10 ghế (ghế kéo lùi chuẩn), giường đôi/đơn (đầu giường + 2 gối + nếp chăn + 2 tab), tủ áo cánh mở/lùa (thanh treo + đường chia cánh), kệ TV, án gian thờ, thang máy kính/tải hàng.
  3. **Điện & Chiếu sáng (`ME-*`)**: Downlight/COB âm trần, đèn tuýp LED, đèn rọi ray/spot, đèn soi gương IP44, đèn thả bàn ăn/đèn chùm, quạt trần 5 cánh, quạt hút âm trần, công tắc 1/2/3 hạt & đảo chiều, ổ cắm đôi 3 chấu, ổ bếp/tủ lạnh/máy giặt IP44 có nắp che, tủ điện âm tường `TĐT/DB`, dàn lạnh/dàn nóng ĐHKK, camera IP PoE, WiFi Mesh, ổ TV/LAN.
  4. **Cấp thoát nước (`P-*`)**: Bồn nước inox nằm/đứng + chân thép góc V50, máy nước nóng NLMT ống chân không + bình bảo ôn, bơm tăng áp + rọ hút, đồng hồ nước + van cổng + van 1 chiều + Y lọc, hố ga thăm có nắp, bể tự hoại 3 ngăn.
  5. **Cửa đi – Cửa sổ**: Ký hiệu mở cánh 90°/lùa + mặt đứng chi tiết đố/tay nắm + mặt cắt profile nhôm Xingfa 55 / cửa gỗ / cửa composite từ `door_profiles.json`.
- **Sửa lỗi xoay trong `cad_symbols_2d.py`**: Thay thế vẽ axis-aligned (dòng 199) bằng **phép biến đổi affine chuẩn (`c.rotate(rot_deg)` quanh `pivot`)** và bộ `svg_block_renderer` vẽ được cả `plan_2d`, `front_2d` (cho mặt đứng vách WC & mặt đứng trong nhà), `side_2d` (cho mặt cắt qua nhà), đồng thời chèn thẳng `dxf_block` (`INSERT`) trong `ezdxf`.

#### Trụ cột 2: Giữ Nguyên Hệ Tọa độ `mm, Z-up` Hiện hữu của `design_spec.json` & Bổ sung Ràng buộc Vật chủ (`Host-Relative Anchoring`)
- **Không migrate hệ tọa độ gốc (`Zero Coordinate Migration Risk`)**: Hiện tại `design_spec.json` **đã lưu sẵn theo đơn vị milimét (`width_mm`, `depth_mm`, `elevation_mm`, `rect_mm`, `start_mm`, `end_mm`, `center_mm`) và trục `Z-up`**. **Tuyệt đối không thay đổi cấu trúc tọa độ hiện có của `design_spec.json`, `ifc_builder.py`, hay `bim_tx_gate.py`**. Chỉ chuẩn hóa tại biên giao tiếp với Web 3D (`Three.js` `Y-up`, đơn vị `m`): dùng hàm hiển thị `mmToThree(x, y, z) = (x / 1000.0, z / 1000.0, -y / 1000.0)` và làm tròn `round()` về `int mm` khi Web gửi mutation lên `/spec/mutate` để không tích lũy sai số số thực.
- **Ràng buộc theo Vật chủ (`Host-Relative`)**:
  - **Kết cấu → Lưới trục (`grid_x_id`, `grid_y_id`, `eccentricity_mm`)**: Cột, móng, dầm chính bám trực tiếp vào trục; đổi bước trục là cả KT và KC dịch chuyển đồng bộ.
  - **Cửa → Tường (`host_wall_id`, `offset_mm`, `sill_mm`)**: Không lưu `(x, y)` tự do; dịch tường tự kéo theo cửa, lanh tô (`KC-31`) và khối lượng xây trát.
  - **Cổng MEP → Biến đổi từ Cổng Cục bộ của Family (`ports_local_mm`)**:
    $$P_{\text{world}} = P_{\text{fixture}} + R(\theta_{\text{fixture}}) \cdot P_{\text{port\_local}}$$
    `mep_port_graph.py` đọc trực tiếp `ports_local_mm` từ `bim_families.py` (xóa bảng trùng lặp rời rạc `FIXTURE_HYDRAULIC_PROFILES` hoặc đồng bộ hóa 1 chiều từ `bim_families`), đảm bảo **0mm gap** khi dịch/xoay bất kỳ bồn cầu, lavabo, sen, chậu bếp nào.
  - **Thiết bị Điện → Vật chủ Kiến trúc**: Công tắc neo theo `host_door_id` (phía tay nắm cửa, cách mép khuôn `150–200mm`, `h = +1250mm` theo TCVN 9206); ổ cắm đầu giường/TV/bếp neo theo `host_fixture_id`; đèn trần chia lưới theo `host_ceiling_zone_id` và **tự động né đáy dầm BTCT (`beams`)**.

#### Trụ cột 3: Kết xuất 2D Lai (`Hybrid True-Cut + CAD Vector Block`) & Blender Sovereign Đồng bộ 1:1
- **Phần vỏ kiến trúc, mặt đứng, mặt cắt, mái, lam, cổng, cầu thang, khung kết cấu**: Dùng **True Section/Projection** trực tiếp từ hình học 3D thực (`OCP / build123d` hoặc Blender LineArt orthographic) nên mọi đường gờ, độ dốc mái (`vn_smart_roof.py`), nan lam (`louver_system.py`), và mặt tiền trên `KT-29..38` khớp **1:1** với ảnh 3D ngoại thất.
- **Phần thiết bị, nội thất, MEP, cốt thép**: Chèn **2D CAD Vector Block** sắc nét tại đúng `(pos_mm, rot_deg)` trên lớp nền True-Cut.
- **Khóa đồng bộ Blender Sovereign (`sovereign_agent_studio.py` + `arch/sovereign_templates/mod_*.py`)**:
  - `mod_01_structure.py` & `mod_02_facade.py`: Đọc 100% khung kết cấu, tường, cửa, mái, lam từ `design_spec.json` / `design.ifc`. Mọi chi tiết ngoại thất do Agent tạo thêm trong Creative Workspace bắt buộc sync tham số về `design_spec.json` (`facade_elements`, `parametric_louvers`, `vn_smart_roof`, `vn_gate_fence`).
  - `mod_04a_interior.py`: Link trực tiếp `studio_3d` (`.blend`) từ `Unified BIM Family` tại đúng `(pos_mm, rot_deg)` trong `design_spec.json["fixtures"]` & `interior_elements` (cấm tự đặt thêm đồ nội thất/đèn "chui" trong Blender mà không có trong `design_spec.json`).

#### Trụ cột 4: Đồng bộ Frontend Web (`ai-architect/`) ↔ Backend
- **2D Studio (`ai-architect/src/floorplan/floorplanStudioController.js`)**: Render trực tiếp `plan_2d.svg` lấy từ endpoint `/api/cadfabric/v2/projects/:projectId/bim-families` (thay cho hình hộp 2D đơn giản trên Canvas/SVG), xoay đúng `rot_deg`.
- **3D Web (`ai-architect/src/studio/decoupledAssetInstancer.js`, `house3DEngine.js`)**: Instance đúng `web_3d.glb` từ `/decoupled-manifest` với cùng `bbox_mm` & `pivot`.
- **Giao dịch an toàn (`bim_tx_gate.py`)**: Mọi thao tác kéo/thả trên Web gửi tọa độ `int mm` về `/spec/mutate` (`tx_preview → tx_apply`), giữ nguyên khả năng Undo/Redo/Rollback 1-click và kích hoạt đồng bộ lại IFC4, MEP, Kết cấu, BOQ, và Hồ sơ PDF.

---

### 3.5. Nguyên tắc Thiết kế Sovereign Agent-First (Không Hardcode, Composable, Tự chủ Khép kín)

Theo `AGENTS.md` (Sovereign Agent-First Engineering Rule), toàn bộ kiến trúc nâng cấp **không được biến thành một script cứng chỉ chạy cho 1 mẫu nhà**, mà phải cung cấp **các nguyên thủy có thể lắp ghép (`composable primitives`)** để Agent tự chủ lập kế hoạch, kiểm tra, và tinh chỉnh theo từng công trình cụ thể:

1. **Tách Pipeline cứng thành Tool Nguyên thủy cho Agent (`mcp_tools.py` & `arch/rpc_handlers/`)**:
   - `dossier_plan_sheets(project_id, rev, mode="full"|"compact"|"permit")`: Đọc thực tế `design_spec.json` (số tầng, số phòng WC, số cầu thang, số loại cửa, có mái tôn/bể phốt/điện 3 pha hay không) để sinh động `sheet_plan.json` — **tuyệt đối không hardcode số trang cố định** (nhà 1 tầng không sinh tờ tầng 2; biệt thự có 5 WC thì tự mở rộng đủ bộ 5 WC; chế độ `compact` gộp tầng điển hình).
   - `dossier_render_sheet(project_id, rev, sheet_code)`: Cho phép Agent render lại **duy nhất 1 tờ vector 2D vừa sửa** trong `< 2 giây` (đọc ảnh 3D từ cache `dossier_renders/` nếu tờ đó có nhúng ảnh; **SLA `< 2s` chỉ áp dụng cho phần render PDF vector 2D, không bao gồm thời gian chạy Blender Cycles mới trong `render_bridge.py`**).
   - `dossier_build_all(project_id, rev, mode="full")`: Build trọn bộ 4 hồ sơ + `Ho_So_Tron_Bo_A3.pdf`.
   - `family_register_custom(sku, bbox_mm, mesh_path, ports_local_mm, auto_project_2d=True)`: Cho phép Agent khi gặp đồ đặc thù do người dùng yêu cầu (ví dụ quầy hấp bánh cuốn, thang máy kính, đèn chùm thông tầng, bồn sục) tự tạo mesh bằng `build123d` / Blender / TRELLIS.2, chạy qua `archviz/asset_normalizer.py` để ép đúng `bbox_mm` & `pivot`, **tự động chiếu ra 3 SVG block `plan/front/side`**, và đăng ký vào `bim_families` — giúp **đồ AI tự sinh cũng đạt 100% độ khớp 2D↔3D↔MEP↔BOQ**.
   - `dossier_inspect_sheet_qa(project_id, rev, sheet_codes)`: Trả về JSON kiểm định hình học tất định (AABB text overlap, tràn lề, port gap `0mm`, clash 3D) kèm ảnh PNG độ phân giải cao để VLM (`visual_qa_critic.py` qua `model_registry.py` — tuyệt đối không hardcode ID model) tự soi bằng mắt.

2. **Kiến trúc 2 Tầng rõ rệt (Truth Substrate vs Unrestricted Creative Execution)**:
   - **Tầng Chân lý (bất biến & có Transaction Gate `bim_tx_gate.py`)**: `design_spec.json` (giữ nguyên hệ tọa độ `mm, Z-up` hiện hữu), `design.ifc`, `ports_local_mm`, `Decimal` VND, `Null != 0` cho BBS/cọc chưa ký duyệt, `SOURCES.lock.json`.
   - **Không gian Thực thi Sáng tạo tự do**: Bên trong `sovereign_studio/` và các chi tiết kiến trúc nâng cao (`KT-CUSTOM-*`), Agent toàn quyền dùng native `bpy`, `OCP`, `ReportLab` để nâng độ tinh xảo — miễn là mọi thay đổi ảnh hưởng hình học/vật tư phải được đồng bộ ngược về `design_spec.json` qua `tx_preview → tx_apply`.

3. **Vòng lặp Tự chủ Khép kín của Agent ở Stage 10 (`Closed-Loop Execution`)**:

```mermaid
flowchart LR
  P["1. Plan<br/>dossier_plan_sheets<br/>(tính sheet_plan.json động)"] --> H["2. Hydrate & Sync<br/>Kiểm tra Family thiếu → family_register_custom<br/>Sync Ports MEP & Sovereign 3D"]
  H --> B["3. Build<br/>render_bridge + dossier_build_all<br/>(KT, KC, MEP, DT, Trọn bộ)"]
  B --> I["4. Inspect (Code + VLM)<br/>dossier_inspect_sheet_qa +<br/>VLM soi mẫu KT/KC/MEP/DT"]
  I -->|Có lỗi đè chữ / clash / lệch 3D| F["5. Patch<br/>Sửa tag/layout/spec cục bộ<br/>→ dossier_render_sheet(sheet_code)"]
  F --> I
  I -->|0 lỗi & Đạt chuẩn Role 7| D["6. Deliver<br/>construction_signoff_auditor +<br/>Ho_So_Ban_Giao_Full.zip"]
```

---

## Phần 4: Lộ trình Triển khai Chi tiết (Agent-Executable Playbook — Đã Tách Nhánh Giảm Rủi ro)

### Bước Tiền đề Bắt buộc Trước Khi Sửa Code (Pre-Flight Snapshot)
> **Cảnh báo trạng thái Git hiện tại**: Working tree của repo đang có **~50 tệp modified chưa commit** (bao gồm `drawings_2d.py`, `mep_drawings/canvas_kit.py`, `qto_engine.py`, `struct_detailing.py`, `cadfabricAdapter.ts`, `mcp_tools.py`...) và một số test suite cũ ngoài phạm vi có thể đang fail sẵn. Trước khi bắt đầu `Phase 0a`, Agent **bắt buộc**:
> 1. Chạy `git status -s` & tạo bản chụp an toàn (`git stash push -u` hoặc tạo nhánh/commit WIP theo quy ước của user, tuyệt đối không `git checkout --` hay `git reset --hard` làm mất code đang làm dở!).
> 2. Chạy bộ test mục tiêu để ghi nhận **baseline pass/fail hiện có** trước khi chạm vào code.

### Ma trận Ưu tiên & ROI (Thứ tự Triển khai Đề xuất)

| Phase | Phạm vi | Giá trị mang lại (ROI) | Rủi ro hồi quy |
|---|---|---|---|
| **Phase 0a** | Sửa bug 3 dòng `E101`, sửa đè chữ `estimate.pdf`, bỏ trang trộn KC/MEP khỏi file KT, dựng `sheet_kit.py` (khung tên A3 white-label + `DrawBoxLedger` + `SmartTagPlacer`), đưa `KT05`/`KT06`/`Blueprint` về đúng khổ A3, **dựng ngay cổng QA PDF `test_dossier_quality_gates.py` (có mutation test)** | **Cực cao** (sạch lỗi ngay lập tức + có lưới bảo vệ QA cho toàn bộ các phase sau) | **Rất thấp** |
| **Phase 1** | Nâng cấp Dự toán `boq_sheets.py` (`cost/estimate.pdf` chuẩn A3 ngang `DT-00..`) tuân thủ `SOURCES.lock.json` & quy tắc `Null != 0` trên `DT-01` + test riêng `test_boq_dossier_sheets.py` | **Rất cao** (từ 1 trang A4 lỗi thành bộ dự toán A3 đầy đủ diễn giải & vật tư) | **Thấp** |
| **Phase 2** | Nâng cấp MEP `mep_sheets.py` (`ME-00..07` + `P-00..06`, bảng tính sụt áp/độ rọi/thủy lực đóng dấu `SƠ BỘ`, chi tiết 1:10/1:20) | **Cao** (tận dụng nền 32 trang sẵn có, hoàn thiện phần tính toán kỹ thuật) | **Thấp–TB** |
| **Phase 3** | Nâng cấp Kết cấu `struct_sheets.py` (`KC-00..`, thép sàn 2 lớp, dầm dọc/cắt, hình uốn thép TCVN 5572, đóng dấu `SƠ BỘ — NULL != 0`) | **Cao** (đủ hàm lượng kỹ thuật kết cấu mà không vi phạm ranh giới pháp lý) | **TB** |
| **Phase 4** | Nâng cấp Kiến trúc Cốt lõi (`KT`: tách mặt bằng chuyên đề từng tầng, hợp nhất 4 mặt đứng & mặt cắt vào bộ chính, giữ tương thích `cadfabricAdapter.ts`) | **Cao** (chấm dứt tình trạng file KT thiếu mặt đứng/cắt và tách file rời) | **TB** |
| **Nhánh 4b** | **Nhánh riêng (làm sau Phase 4, trước Phase 5)**: Thư viện `Unified BIM Family` (30+ SVG CAD Vector Block, sửa xoay `rot_deg`, gắn `ports_local_mm`) & đồng bộ Web 2D/3D (không đổi hệ tọa độ `design_spec.json`) | **Cao** (xóa bỏ hình hộp, đồng bộ 2D↔3D↔MEP) | **TB–Cao (đã cô lập)** |
| **Phase 5** | Chi tiết Kiến trúc Chuyên sâu (WC 4 vách, Cầu thang, Trần thạch cao, Profile từng mã cửa) + `render_bridge.py` (3D Blender Spec-Driven / Vector Fallback) | **Rất cao** (đạt độ sâu chi tiết thi công thực chiến) | **TB–Cao** |
| **Phase 6** | `master_assembler.py` (`Ho_So_Tron_Bo_A3.pdf`), cập nhật bổ sung `cadfabricAdapter.ts` + Stage 10 UI, expose MCP/RPC tools Agent-First | **Hoàn thiện đầu–cuối** | **Thấp** |

---

### Chi tiết Thực thi Từng Phase (Nghiệm thu theo Độ phủ Cấu kiện — Không Độn Trang)

> **Nguyên tắc nghiệm thu xuyên suốt**: **Tuyệt đối không lấy "số lượng trang" làm chỉ tiêu nghiệm thu** để tránh độn trang vô nghĩa. Mọi Phase nghiệm thu bằng **Độ phủ Cấu kiện 100% (`Entity Coverage Invariants`)** + vượt qua `test_dossier_quality_gates.py`.

#### Phase 0a: Sửa Lỗi Nhanh, Chuẩn hóa Khung tên & Khổ giấy A3, Dựng Cổng QA PDF Sớm
- **Tệp tạo mới**:
  - `ai-architect-backend/src/ai_architect_backend/arch/dossier/__init__.py`
  - `ai-architect-backend/src/ai_architect_backend/arch/dossier/sheet_kit.py` (Khung tên A3 ngang `1190.55 × 841.89 pt` white-label mặc định thương hiệu AI Architect OpenBIM, `SmartTagPlacer`, và **`DrawBoxLedger`** ghi tọa độ chính xác mọi chuỗi chữ/bảng lúc vẽ).
  - `ai-architect-backend/tests/test_dossier_quality_gates.py`: **Viết ngay tại Phase 0a** để bảo vệ toàn bộ các phase sau, bắt buộc có **mutation tests** (cố ý cấy 2 nhãn đè nhau, chữ tràn quá `TB_X0`, trang sai khổ `793.92 × 561.60 pt`, và chuỗi `P_đặt=0 kW` để chứng minh cổng QA bắt lỗi chính xác).
- **Tệp chỉnh sửa**:
  - `ai-architect-backend/src/ai_architect_backend/arch/mep_drawings/electrical_sheets.py`: Sửa ~3 dòng tại L133 & L169 đọc đúng `p_installed_kw`, `p_calc_kw`, `design_current_3p_a` từ `elec_router.py`; nới rộng khung `MSB-MAIN` không tràn chữ.
  - `ai-architect-backend/src/ai_architect_backend/arch/estimate_pdf.py`: Tách cột cố định ở Mục III (dòng 88–91) để xóa ngay lỗi đè chữ trong lúc chờ Phase 1 nâng cấp toàn diện.
  - `ai-architect-backend/src/ai_architect_backend/arch/drawings_2d.py`: Xóa lệnh gọi `append_mep_and_struct_pdf_sheets` ở dòng 2076; ủy quyền `_draw_title_block` sang `sheet_kit.draw_unified_title_block`.
  - `ai-architect-backend/src/ai_architect_backend/arch/mep_drawings/canvas_kit.py`, `plumbing_sheets.py`, `hvac_sheets.py`: Ủy quyền khung tên sang `sheet_kit.py`; dùng `SmartTagPlacer` gỡ đè nhãn ở `P107` và `M101`.
  - `ai-architect-backend/src/ai_architect_backend/arch/elevations_2d.py` & `aa_blueprint_drawings.py`: Sửa khổ giấy của `KT05_Mat_Dung_4_Huong.pdf`, `KT06_Mat_Cat_Ngang.pdf`, và `Ho_So_Mat_Tien_Blueprint_A3.pdf` từ `793.92 × 561.60 pt` về đúng khổ A3 ngang `1190.55 × 841.89 pt` (giữ nguyên tên file để không ảnh hưởng code cũ).
- **Tiêu chí nghiệm thu (Acceptance Criteria)**:
  - `100%` tệp PDF sinh ra trong `drawings/` (`Ho_So_Ban_Ve_Kien_Truc_A3.pdf`, `Ho_So_Ban_Ve_Ket_Cau_A3.pdf`, `Ho_So_Ban_Ve_Dien_Nuoc_MEP_A3.pdf`, `KT05`, `KT06`, `Blueprint`) đạt đúng kích thước `1190.55 × 841.89 pt` (`±2 pt`).
  - `E101` hiển thị đúng `P_đặt > 0 kW`, `P_tt > 0 kW`, `Dòng tính toán tổng 3P > 0 A`; `DrawBoxLedger` báo `0` lỗi đè chữ/tràn khung; mutation tests của `test_dossier_quality_gates.py` đều xanh.
  - `Ho_So_Ban_Ve_Kien_Truc_A3.pdf` chỉ còn thuần trang Kiến trúc (không trộn trang KC/E/M).
- **Lệnh kiểm chứng**:
  ```bash
  cd ai-architect-backend
  PYTHONUNBUFFERED=1 .venv/bin/python -m unittest \
    tests/test_dossier_quality_gates.py \
    tests/test_mep_shop_drawings_emp.py \
    tests/test_ai_architect_max_mep_bvtc.py -v
  ```

#### Phase 1: Nâng cấp Hồ sơ Dự toán (`cost/estimate.pdf` → Bộ `DT-00..` A3 Ngang)
- **Tệp tạo mới**:
  - `ai-architect-backend/src/ai_architect_backend/arch_libraries/norms_materials/norm_display_map.json` (tuân thủ nghiêm `SOURCES.lock.json`)
  - `ai-architect-backend/src/ai_architect_backend/arch/dossier/boq_sheets.py`
  - `ai-architect-backend/tests/test_boq_dossier_sheets.py`
- **Tệp chỉnh sửa**:
  - `ai-architect-backend/src/ai_architect_backend/arch/qto_engine.py` & `cost_vn.py`: Gắn thêm `display_norm_code` (kèm nhãn `[DEMO / TT]` nếu nguồn là `DEMO_FIXTURE`), `formula_explain_vi`, `sanity_kpi_metrics`, và `market_benchmark_m2` (ghi rõ nhãn tham khảo thị trường) vào `estimate.json` (`Decimal` VND, bảo toàn `Null != 0`).
  - `ai-architect-backend/src/ai_architect_backend/arch/estimate_pdf.py`: Xuất bộ A3 ngang `DT-00..` trực tiếp vào `cost/estimate.pdf` (giữ nguyên đường dẫn cho `cadfabricAdapter.ts:1677`) và tạo bản sao tại `drawings/Ho_So_Du_Toan_A3.pdf`.
- **Tiêu chí nghiệm thu (Theo Độ phủ Dữ liệu)**:
  - **100% độ phủ dòng công việc**: Mọi dòng trong `estimate.json` và mọi nhóm vật tư mua sắm trong `method_b_resources` / `bom_procurement.csv` xuất hiện đầy đủ trên `DT-02..` và `DT-08..` kèm công thức diễn giải khối lượng, `0` lỗi đè chữ trên `DrawBoxLedger`.
  - Tổng chi phí trên `DT-01` khớp chính xác `0 VND` sai lệch với `estimate.json["mode_2_detailed_boq_summary"]["known_combined_subtotal_vnd"]`.
  - Khi chưa ký BBS: cả bảng chi phí lẫn chỉ tiêu `kg thép/m³` trên `DT-01` hiển thị `"Chờ duyệt KS (Null != 0)"` (hoặc ghi chú sơ bộ tách biệt không cộng vào giá), không có bất kỳ mã định mức BXD nào do Agent tự bịa ngoài `SOURCES.lock.json`.
- **Lệnh kiểm chứng**:
  ```bash
  cd ai-architect-backend
  PYTHONUNBUFFERED=1 .venv/bin/python -m unittest \
    tests/test_boq_dossier_sheets.py \
    tests/test_dossier_quality_gates.py \
    tests/test_ai_architect_structure_invariants.py -v
  ```

#### Phase 2: Hoàn thiện Hồ sơ Điện – Nước MEP (`ME-00..07` & `P-00..06`)
- **Tệp tạo mới / chỉnh sửa**:
  - `ai-architect-backend/src/ai_architect_backend/arch/elec_router.py`: Sinh `elec_calc_report` (bảng sụt áp `ΔU%` từng lộ, kiểm tra `I_cp ≥ I_n ≥ I_b`, tính độ rọi từng phòng `QCVN 12:2014`).
  - `ai-architect-backend/src/ai_architect_backend/arch/mep_router.py`: Sinh `plumbing_hydraulic_report` (bảng đương lượng `TCVN 4513/4474`, Hazen-Williams `H_td`, thoát nước mưa, tính bể tự hoại 3 ngăn, đầu chờ thiết bị).
  - `ai-architect-backend/src/ai_architect_backend/arch/dossier/mep_sheets.py`: Thêm `ME-00-02`, `ME-01-04`, tách MB Định vị đèn/công tắc & MB Định vị ổ cắm có dim, `ME-05-03` (3D ĐHKK), `ME-07-01` (12 chi tiết lắp đặt), `P-00-03` (Bảng tính thủy lực 9 bảng), khung nhà mờ ở `P-01-02/03`, chi tiết bể tự hoại (`P-06-05`) & bồn nước + NLMT (`P-06-07`). Đóng dấu rõ `"SƠ BỘ — CHỜ KS CHUYÊN NGÀNH KÝ DUYỆT"` trên các bảng tính tự động.
- **Tiêu chí nghiệm thu (Theo Độ phủ Cấu kiện)**:
  - `100%` tủ điện (`elec_panels`) có sơ đồ đơn tuyến; `100%` mạch nhánh có dòng kiểm tra `ΔU% ≤ 5%`; `100%` phòng chính có kiểm tra độ rọi; `100%` khu WC & Bếp có mặt bằng chi tiết cấp thoát `1:20`/`1:50`; `0` lỗi đè chữ trên `DrawBoxLedger`.
- **Lệnh kiểm chứng**:
  ```bash
  cd ai-architect-backend
  PYTHONUNBUFFERED=1 .venv/bin/python -m unittest \
    tests/test_mep_shop_drawings_emp.py \
    tests/test_ai_architect_max_mep_bvtc.py \
    tests/test_ai_architect_mep_continuity_and_skill.py \
    tests/test_dossier_quality_gates.py -v
  ```

#### Phase 3: Hoàn thiện Hồ sơ Kết cấu BTCT (`KC-00..`)
- **Tệp tạo mới / chỉnh sửa**:
  - `ai-architect-backend/src/ai_architect_backend/arch/struct_detailing.py` & `rebar_bbs.py`: Bổ sung `compute_prelim_rebar_bbs(spec)` xuất hình dạng uốn `shape_code` + kích thước đoạn `[a, b, c]`, `Ø`, chiều dài cắt, khối lượng theo nhóm đường kính `≤10`, `10..18`, `>18` (tách biệt hoàn toàn với `approved_rebar_schedule`).
  - `ai-architect-backend/src/ai_architect_backend/arch/dossier/struct_sheets.py` + `tests/test_struct_dossier_sheets.py`: Thêm bảng hướng dẫn neo/nối `KC-02`, phối cảnh 3D khung KC `KC-03`, chi tiết móng có hatch/dim/ranh đất + 3D thép móng vector, cột dọc xuyên tầng, tách MB dầm sàn & MB thép sàn 2 lớp + gia cường dưới tường xây, chi tiết từng nhóm dầm dọc/cắt, cầu thang 3 nút gãy, và bảng BBS vector chuẩn **TCVN 5572:2012** kèm watermark `"SƠ BỘ THAM KHẢO — CHƯA KÝ DUYỆT (NULL != 0)"`.
- **Tiêu chí nghiệm thu (Theo Độ phủ Cấu kiện)**:
  - `100%` loại móng (`footing_details`), `100%` nhóm cột, `100%` tầng sàn, `100%` nhóm dầm và cầu thang trong `structural_detailing` có hình chi tiết và có mặt trong bảng BBS sơ bộ.
  - Khi `bbs_approved=False`, `estimate.json` vẫn giữ `Null != 0` cho giá thép hợp đồng; khi gọi `apply_engineer_rebar_approval()`, dấu trạng thái chuyển sang đã duyệt.
- **Lệnh kiểm chứng**:
  ```bash
  cd ai-architect-backend
  PYTHONUNBUFFERED=1 .venv/bin/python -m unittest \
    tests/test_struct_dossier_sheets.py \
    tests/test_ai_architect_bvtc_detailing_upgrade.py \
    tests/test_dossier_quality_gates.py -v
  ```

#### Phase 4: Hoàn thiện Hồ sơ Kiến trúc Cốt lõi (`KT`)
- **Tệp tạo mới / chỉnh sửa**:
  - `ai-architect-backend/src/ai_architect_backend/arch/dossier/arch_sheets.py` + `tests/test_arch_dossier_sheets.py`
  - `ai-architect-backend/src/ai_architect_backend/arch/elevations_2d.py` & `drawings_2d.py`: Hợp nhất 4 mặt đứng (mỗi hướng 1 tờ A3 riêng kèm cao độ & trích mặt cắt tường) và các mặt cắt qua nhà vào thẳng `Ho_So_Ban_Ve_Kien_Truc_A3.pdf` (vẫn xuất các file `KT05`/`KT06` chuẩn A3 nếu pipeline xin phép xây dựng `permit_pack.py` cần); tách bộ mặt bằng chuyên đề từng tầng (Kiến trúc, Nội thất, Xây tường + thống kê tường, Lát sàn, Định vị cửa, Trần – Đèn); hoàn thiện MB Tổng thể, Cổng – Hàng rào (`vn_gate_fence.py`) và MB Mái chi tiết (`vn_smart_roof.py`).
- **Tiêu chí nghiệm thu (Theo Độ phủ Cấu kiện)**:
  - `100%` tầng sử dụng có đủ bộ mặt bằng chuyên đề theo `mode`; đủ 4 hướng mặt đứng và tối thiểu 2 mặt cắt vuông góc qua cầu thang/khu ướt; `0` lỗi đè chữ/nhãn trên `DrawBoxLedger`.
- **Lệnh kiểm chứng**:
  ```bash
  cd ai-architect-backend
  PYTHONUNBUFFERED=1 .venv/bin/python -m unittest \
    tests/test_arch_dossier_sheets.py \
    tests/test_ai_architect_2d_3d_parity.py \
    tests/test_dossier_quality_gates.py -v
  ```

#### Nhánh 4b (Track Riêng Cô lập Rủi ro): Thư viện `Unified BIM Family`, Xoay 2D Vector Block & Đồng bộ Web
- **Mục tiêu**: Thực hiện trên nhánh riêng sau khi Phase 0a–4 đã ổn định, **không thay đổi hệ tọa độ `mm, Z-up` sẵn có của `design_spec.json`**.
- **Tệp tạo mới / chỉnh sửa**:
  - `ai-architect-backend/src/ai_architect_backend/arch_libraries/families/` (30+ CAD Vector Block `plan/front/side` SVG + metadata `ports_local_mm`, `web_3d.glb`, `studio_3d.blend`).
  - `ai-architect-backend/src/ai_architect_backend/arch/bim_families.py`, `cad_symbols_2d.py` (sửa L199 xoay affine `rot_deg` quanh `pivot`), `mep_port_graph.py` (đọc `ports_local_mm` từ `bim_families` đảm bảo `0mm gap`), `elec_router.py` (neo công tắc/ổ cắm/đèn né dầm), và `archviz/asset_normalizer.py` (`family_register_custom`).
  - `ai-architect/src/floorplan/floorplanStudioController.js` & `src/studio/decoupledAssetInstancer.js`: Hiển thị đồng bộ `plan_2d.svg` trên 2D Studio và `web_3d.glb` trên Three.js.
- **Lệnh kiểm chứng**:
  ```bash
  cd ai-architect-backend
  PYTHONUNBUFFERED=1 .venv/bin/python -m unittest tests/test_ai_architect_unified_spatial_bim.py tests/test_dossier_quality_gates.py -v
  cd ../ai-architect && npm run check
  ```

#### Phase 5: Chi tiết Kiến trúc Chuyên sâu & `render_bridge.py` (3D Spec-Driven)
- **Tệp tạo mới / chỉnh sửa**:
  - `ai-architect-backend/src/ai_architect_backend/arch_libraries/catalog/door_profiles.json`
  - `ai-architect-backend/src/ai_architect_backend/arch/dossier/render_bridge.py` & `sovereign_agent_studio.py` (`mod_01..04b` instancing 1:1 từ `Unified BIM Family`, render cache `dossier_renders/` kèm fallback vector nhanh khi `DOSSIER_FAST_VECTOR_3D=1`).
  - `ai-architect-backend/src/ai_architect_backend/arch/dossier/arch_sheets.py` (nhóm chi tiết WC, Cầu thang, Cấu tạo sàn/tường/chống thấm, Trần thạch cao từng vùng trần, và Chi tiết từng mã Cửa đi/Cửa sổ).
- **Tiêu chí nghiệm thu (Theo Độ phủ Cấu kiện)**:
  - `100%` mã cửa duy nhất trong `opening_schedule_rows` có đúng `1` dòng thống kê kèm hình mặt đứng và `1` tờ chi tiết profile + phụ kiện.
  - `100%` cụm phòng WC duy nhất có ít nhất `2` tờ chi tiết (1 tờ MB 1:20 + 3D trục đo, 1–2 tờ khai triển đủ 4 mặt đứng vách).
  - `100%` cầu thang bộ có bộ chi tiết mặt bằng, mặt cắt, lan can/tay vịn; `100%` vùng trần giật cấp chính có bản vẽ khung xương & khe LED.
- **Lệnh kiểm chứng**:
  ```bash
  cd ai-architect-backend
  PYTHONUNBUFFERED=1 .venv/bin/python -m unittest tests/test_arch_dossier_sheets.py tests/test_ai_architect_kit.py tests/test_dossier_quality_gates.py -v
  PYTHONUNBUFFERED=1 .venv/bin/python -m unittest tests/test_ai_architect_sovereign_studio.py -v
  ```

#### Phase 6: Hợp nhất `Ho_So_Tron_Bo_A3.pdf`, Expose Tool Agent-First & Bổ sung `cadfabricAdapter.ts`
- **Tệp tạo mới / chỉnh sửa**:
  - `ai-architect-backend/src/ai_architect_backend/arch/dossier/master_assembler.py`: Sinh `KT-00` Bìa tổng, hợp nhất `KT + KC + ME+P + DT` thành `drawings/Ho_So_Tron_Bo_A3.pdf`, đồng bộ số tờ tổng `X/N`, gắn PDF Outline Bookmarks.
  - `ai-architect-backend/src/ai_architect_backend/mcp_tools.py` & `arch/rpc_handlers/`: Expose bộ tool composable Agent-First (`dossier_plan_sheets`, `dossier_render_sheet`, `dossier_build_all`, `dossier_inspect_sheet_qa`, `family_register_custom`).
  - `ai-architect-backend/src/ai_architect_backend/arch/aa_steps.py`, `flow_handover.py` & `construction_signoff_auditor.py`: Đóng gói thêm `Ho_So_Tron_Bo_A3.pdf` vào `Ho_So_Ban_Giao_<rev>_Full.zip` (vẫn giữ đầy đủ các đường dẫn cũ).
  - `ai-architect/server/cadfabricAdapter.ts` & `src/ui/stages/renderStage06To10.js`: **Giữ nguyên toàn bộ key/path cũ**, chỉ bổ sung thêm trường `masterDossierPdf` trỏ tới `${revPrefix}/drawings/Ho_So_Tron_Bo_A3.pdf` để người dùng tải trọn bộ trên UI.
- **Lệnh kiểm chứng cuối cùng**:
  ```bash
  cd ai-architect-backend
  PYTHONUNBUFFERED=1 .venv/bin/python -m unittest tests/test_dossier_quality_gates.py -v
  cd ../ai-architect && npm run check
  ```

---

## Phần 5: Bộ Tiêu chí Nghiệm thu & QA Tự động (Definition of Done & Guardrails)

### 5.1. Cổng Kiểm định Tự động cho PDF (`test_dossier_quality_gates.py` — Khởi tạo ngay từ Phase 0a)

Agent triển khai **bắt buộc khởi tạo `tests/test_dossier_quality_gates.py` ngay từ Phase 0a** (kèm **mutation tests** cố ý tạo lỗi để chứng minh test bắt được lỗi) và mở rộng dần qua từng Phase:

1. **Tính đồng nhất Khổ giấy & Khung tên (`100% A3 Landscape`)**:
   - Dùng `pypdf` kiểm tra mọi trang của toàn bộ các tệp PDF xuất ra (`Ho_So_Ban_Ve_Kien_Truc_A3.pdf`, `Ho_So_Ban_Ve_Ket_Cau_A3.pdf`, `Ho_So_Ban_Ve_Dien_Nuoc_MEP_A3.pdf`, `cost/estimate.pdf` [từ Phase 1], `KT05_Mat_Dung_4_Huong.pdf`, `KT06_Mat_Cat_Ngang.pdf`, `Ho_So_Mat_Tien_Blueprint_A3.pdf`, và `Ho_So_Tron_Bo_A3.pdf` [từ Phase 6]) đều có kích thước `1190.55 × 841.89 pt` (`±2 pt`, tức `420×297mm`), loại bỏ hoàn toàn khổ lệch `793.92 × 561.60 pt`.
   - Mọi trang đều có mã bản vẽ (`KT-*`, `KC-*`, `ME-*`, `P-*`, `DT-*`) và số trang `X/N` khớp `len(reader.pages)`.
2. **Không còn Lỗi Đọc Dữ liệu Placeholder (`Zero 0-Value Bug`)**:
   - Trang đơn tuyến Điện (`E101` / `ME-01-01`) không được chứa chuỗi `"P_đặt=0 kW"` hoặc `"Dòng tính toán tổng 3P: 0 A"` khi công trình có tải điện.
   - Trang `DT-01` có tổng tiền khớp chính xác `0 VND` sai lệch với `estimate.json`.
3. **Không Tràn Khung & Không Đè Chữ bằng `DrawBoxLedger` (`Zero Text Overflow / Overlap`)**:
   - **Không dùng `pypdf` `visitor_text` để đoán bề rộng chữ** (do `pypdf` chỉ trả tọa độ điểm đặt chuỗi). Thay vào đó, kiểm tra trực tiếp trên **`DrawBoxLedger` do `sheet_kit.py` ghi lại lúc vẽ** (tính bằng `pdfmetrics.stringWidth` chính xác tới `0.01 pt`):
     - Không có 2 hộp chữ khác nhau nào trên cùng một trang giao cắt diện tích (`AABB intersection > 0 pt²`, trừ trường hợp cùng 1 cell multi-line).
     - Không có hộp chữ nào trong vùng bản vẽ vượt ra ngoài biên `FRAME_X0..TB_X0` / `FRAME_Y0..FRAME_Y1`, và không có chữ nào trong khung tên tràn khỏi ô chứa của nó.
   - Kết hợp kiểm tra lề ảnh `pdftoppm` (`PIL`) đảm bảo khung viền ngoài nằm cân đối trong khổ A3.
4. **Độ phủ Cấu kiện 100% & Nhất quán Xuyên bộ môn (`100% Entity Coverage & Cross-Discipline Parity`)**:
   - Nghiệm thu bằng **độ phủ cấu kiện thực tế** thay cho đếm số trang: `100%` tầng, `100%` mã cửa duy nhất, `100%` cụm WC duy nhất, `100%` nhóm móng/cột/dầm/sàn/cầu thang, `100%` tủ điện & mạch nhánh, `100%` dòng QTO/BOQ đều được thể hiện.
   - Tổng số cửa trên `KT` == `design_spec.json["openings"]` == `DT`; tổng cấu kiện `KC` == `design.ifc` == `DT`; tổng thiết bị `MEP` == `KT` == `DT`.
   - **Từ Nhánh 4b/Phase 5**: Sai lệch hình học 2D ↔ 3D `≤ 5mm`, đồ thị port `mep_port_graph.py` đạt `0mm gap`, và `0` va chạm đèn/ống với dầm BTCT & cánh cửa mở 90°.
5. **Tuân thủ Luật An toàn `Null != 0`, `SOURCES.lock.json` & `Decimal` VND**:
   - Khi `approved_rebar_schedule` chưa tồn tại, `estimate.json` giữ `STRUCTURAL_REBAR_UNSPECIFIED = None`, `DT-01` không cộng thép chưa duyệt vào tổng tiền và hiển thị rõ `"Chờ duyệt KS"`, các bảng tính KC/MEP tự động đều đóng dấu `"SƠ BỘ — CHỜ KỸ SƯ KÝ DUYỆT"`, và không có mã định mức BXD nào bị tự suy diễn ngoài `SOURCES.lock.json`.

---

### 5.2. Quy tắc An toàn & Lưu ý Vận hành cho Agent Triển khai (Guardrails)

1. **Bảo vệ Working Tree đang có thay đổi chưa commit (`Dirty Git Tree Protection`)**:
   - Trước khi sửa bất kỳ file nào, chạy `git status` / `git diff` để nắm rõ các thay đổi chưa commit đang có sẵn trong repo; tạo commit/branch snapshot an toàn và ghi nhận baseline test trước khi làm. Tuyệt đối không dùng lệnh git hủy thay đổi hiện có.
2. **Bản quyền & Thương hiệu Sạch (`Clean-Room & White-Label Policy`)**:
   - Bộ `ho-so-mau/` chỉ dùng để tham chiếu **cấu trúc danh mục kỹ thuật và quy chuẩn thể hiện bản vẽ xây dựng theo TCVN**. **Tuyệt đối không sao chép logo, tên thương hiệu (`DATHOUZZ`), thông tin liên hệ, văn bản thuyết minh nguyên văn hay hình vẽ riêng của đơn vị mẫu**. Khung tên mặc định dùng thương hiệu chuẩn của hệ thống (`AI ARCHITECT · OPENBIM`) và hỗ trợ cấu hình white-label qua `company_dir`.
3. **Không phá vỡ hợp đồng API / BFF / File Paths hiện hữu**:
   - Giữ nguyên các đường dẫn tệp mà `ai-architect/server/cadfabricAdapter.ts` (`L1647–1687`) đang đọc (`drawings/Ho_So_Ban_Ve_Kien_Truc_A3.pdf`, `drawings/Ho_So_Ban_Ve_Ket_Cau_A3.pdf`, `drawings/Ho_So_Ban_Ve_Dien_Nuoc_MEP_A3.pdf`, `cost/estimate.pdf`); chỉ bổ sung thêm trường mới cho `Ho_So_Tron_Bo_A3.pdf`.
   - Không đổi tên hoặc xóa các lệnh RPC trong `arch/rpc_handlers/__init__.py` (kiểm tra không trùng tên lệnh).
   - Không hardcode ID mô hình LLM tạm thời trong code (`model_registry.py` là nguồn duy nhất).
   - Không xóa `design.ifc`, `COBie_Handover.xlsx`, `QA_Issues.bcfzip`, `Ban_Ve_MEP_AutoCAD.dxf`, hay hệ DXF `A01..A04`.
4. **Quản lý tiến trình Test với `OCP` / `ifcopenshell`**:
   - Luôn chạy `PYTHONUNBUFFERED=1`.
   - Theo `ai-architect-backend/AGENTS.md`: **Chạy các test suite nặng có `OCP` / `ifcopenshell` / `subprocess` ở các lệnh `unittest` tách riêng theo từng file** để tránh lỗi segfault C++ teardown (`exit 139`).
5. **Vòng lặp Tự kiểm chứng Bắt buộc (`Think → Build → Execute → Inspect → Refine`)**:
   - Sau mỗi Phase, chạy sinh PDF thực trên dự án thực trong `ai-architect/.data/projects/` (hoặc fixture tương đương `aa-arc-746558`), kiểm tra `DrawBoxLedger == 0 overlaps`, dùng `pdftoppm -png -r 130` xuất các trang đại diện ra PNG và **mở xem trực tiếp bằng mắt (`read_file`)** để xác nhận không có lỗi bố cục, không đè chữ, không vỡ font tiếng Việt trước khi chuyển sang Phase tiếp theo.
