# Kế hoạch & Đặc tả Kỹ thuật Hoàn thiện Hồ sơ Bản vẽ Thi công Phần Kết cấu (`Ho_So_Ban_Ve_Ket_Cau_A3.pdf`) — Bản Chuẩn v2.0 (Red-First, Zero-Hardcode & `Null != 0` Safe)

> **Trạng thái tài liệu**: **v2.0 — Đã kiểm toán thực nghiệm (Code + PDF + Soi trực quan 22 trang PNG hiện tại đối chiếu 41 trang mẫu `HO_SO_2_KET_CAU_1526.pdf`)**.
>
> **Mục đích**: Playbook kỹ thuật tự chứa dành cho **Reviewer Agent** và **Executor Agent** để nâng cấp dứt điểm **Phần Hồ sơ Kết cấu (`KC-00` → `KC-NN`)** của `AI Architect` đạt độ sâu cấu tạo BTCT/kết cấu mái, độ chính xác tọa độ hình học, mật độ bảng biểu kỹ thuật và chuẩn đồ họa tương đương hồ sơ mẫu `ho-so-mau/HO_SO_2_KET_CAU_1526.pdf` (41 trang A3 ngang), đồng thời **tuân thủ tuyệt đối Sovereign Agent-First Rule (`AGENTS.md`) và ranh giới an toàn hợp đồng `Null != 0`**.
>
> **Phạm vi ưu tiên**: Hoàn thành xuất sắc `Ho_So_Ban_Ve_Ket_Cau_A3.pdf` (`KC-00 .. KC-NN`); đồng bộ 100% với `Ho_So_Tron_Bo_A3.pdf`, Kiến trúc (`KT-01..KT-NN` v2.0), Điện – Nước (`MEP`), Dự toán (`DT`, lệch `0 VND`), bộ xuất bàn giao kỹ sư `structure_handoff` và toàn bộ test suite hiện hữu.

---

## Tóm tắt 7 Phát hiện & Cải tiến Trọng yếu từ Kiểm toán Thực nghiệm

1. **Vá Lỗi Nghiêm trọng Chập Tọa độ `(0, 0)` của Móng & Lưới Trục (Phát hiện qua soi PNG thực tế `cur-03/04/05/10/12.png`)**:
   - Trong `design_spec.json`, `spec["grids"]["x_axes" | "y_axes"]` lưu khóa **`"coord_mm"`** nhưng `struct_sheets.py:88,91` đọc `ax.get("pos_mm") or 0.0` → **100% đường lưới trục trên mọi mặt bằng kết cấu bị chập về cạnh trái/dưới `x=0, y=0` và mất toàn bộ bóng trục `(A)(B)`, `(1)..(5)`**.
   - Trong `design_spec.json`, `spec["footings"]` lưu **`"rect_mm": [x0, y0, bw, bl]`** và `"thickness_mm"` (xem `struct_detailing.py:159-161`), nhưng `struct_sheets.py:350,426,515` đọc `ft.get("center_mm") or [0.0, 0.0]` → **toàn bộ 8 đài móng trên `KC-03`, `KC-04`, `KC-05` bị chồng đè lên nhau tại đúng một điểm `(0, 0)`**!
2. **Đảo sang Red-First Geometry & Coordinate TDD (Phase 1 làm ĐẦU TIÊN)**:
   - Bộ test hiện tại (`tests/test_struct_dossier_sheets.py`) chỉ kiểm tra chuỗi text (`"S100"`, `"M1"`, `"C1"`) và `DrawBoxLedger` chữ, nên cả lỗi chập móng `(0, 0)`, lỗi `TỜ SỐ: 1/1` trên cả 22 trang, lỗi 4 khung rỗng trên `KC-30`, lỗi 3 nút thang giống hệt nhau trên `KC-28`, lẫn lỗi dầm ghi `3Ø20 + 3Ø16` nhưng mặt cắt chỉ vẽ `3` chấm thép đều lọt qua `OK`!
   - Phase 1 dựng ngay `audit_struct_dossier_semantics(spec, struct_res, ledger)` dùng `CanvasOpRecorder` + `region_geometry_signature` đã có trong `sheet_kit.py`, chứng minh **test báo ĐỎ trên baseline hiện tại** trước khi sửa code vẽ ở Phase 2–5.
3. **Chuẩn hóa Đánh số Tuần tự `KC-00 .. KC-NN`, Sửa `TỜ SỐ: 1/1` & Vá Cold-Render `< 2.0s`**:
   - Hiện tại `_draw_struct_tb` không truyền `sheet_index` / `total_sheets` làm **100% trang in `TỜ SỐ: 1/1`**; mã tờ bị nhảy cóc (`KC-00, 02..05, 07..10, 12, 14, 15..18, 20..21, 28, 30, 35..36, 40`) và **sẽ đụng mã trùng nhau** khi công trình có `>= 6` loại móng (`6+6 = KC-12` đè tờ cột) hoặc `>= 3` nhóm sàn (`15+6 = KC-21` đè tờ dầm).
   - `master_assembler.plan_full_dossier` (`L112-122`) đang trả danh sách giả 9 tờ không khớp PDF thật, còn `_render_single_direct_pdf` (`L538`) rơi vào trang giả 2 dòng `"CHẾ ĐỘ XEM NHANH"` cho 100% mã `KC-*`!
   - Giải pháp: Quy hoạch động `plan_struct_sheets(spec, mode)` đánh số liên tục **`KC-00, KC-01, ..., KC-NN`** (`trang k` ⇔ `KC-{k-1:02d}`, `TỜ SỐ: k / (NN+1)`), ô `BẢN VẼ SỐ` chỉ in duy nhất 1 mã chuẩn, đồng thời giữ bảng đối chiếu mã OpenBIM `S100–S110` trên `KC-02` và alias trong `sheet_scale_log` để xanh 100% `test_struct_shop_drawings_s100.py` & `test_ai_architect_openbim_sync_benchmark.py`.
4. **Sửa Sai lệch Tầng Kết cấu (`"SÀN TẦNG 1"` → `"SÀN TẦNG 2 .. SÀN TẦNG MÁI"`) & Xoay Khổ Ngang A3 Tự động**:
   - Sửa lỗi kiến thức kết cấu ở `struct_sheets.py:804-828`: Cốt `±0.000` (Tầng 1) là hệ **Móng – Đà kiềng – Nền** (`KC-04`); các mặt bằng kết cấu dầm – sàn treo phải phủ đúng **`SÀN TẦNG 2`, `SÀN TẦNG 3`, ..., `SÀN TẦNG MÁI`** (không được bỏ sót sàn mái và không gọi nhầm là dầm sàn tầng 1).
   - Khi khu đất sâu dọc (`depth_mm > 1.35 * width_mm`, ví dụ nhà phố `5000 × 15500 mm`), tự động xoay hình chiếu mặt bằng `90°` nằm ngang trên khung A3 (giống hệt `HO_SO_2_KET_CAU_1526.pdf` các tờ `KC-04, 12, 15, 16, 18, 19, 33`) để tận dụng trọn vẹn bề ngang A3 và dành dải dưới cho bảng thống kê + thẻ mặt cắt `1:10`.
5. **Xóa Sạch 100% Hình Giữ chỗ (Empty Boxes) & Đa giác Tự cắt trên Các Tờ Chi tiết**:
   - Thay 4 khung chữ nhật rỗng trên `KC-30` và đa giác bậc thang bị tự cắt (bow-tie) + 3 nút giống hệt nhau trên `KC-28` bằng bộ bản vẽ chi tiết kỹ thuật thực thụ: **Sàn công xôn `1:10`**, **Cầu thang 2 tờ (`MC A-A, MC B-B + 3 nút cấu tạo khác biệt thật + Bảng thép thang` & `MB Thép thang 1:20`)**, **Lanh tô – Bổ trụ – Giằng tường tự tính từ `spec["openings"]` & `spec["walls"]`**, **Bể tự hoại 3 ngăn BTCT (MB + MC dọc + MC ngang + Bảng thép bể)**, và **Hệ Kèo – Xà gồ mái tôn/ngói + Chi tiết liên kết bản mã `1:5 / 1:2`** (hoặc chi tiết mái bằng BTCT & bệ bồn nước theo đúng loại mái thực tế của dự án).
6. **Đưa 100% Quy tắc & Hệ số Kết cấu TCVN ra JSON Có Nguồn Trích dẫn (`structural_design_rules.json`)**:
   - Không ghi cứng lớp bảo vệ, hệ số neo/nối `30d/40d`, bảng tải trọng TCVN 2737:2023, quy tắc chọn lanh tô/bổ trụ/thép dưới tường/bể phốt/xà gồ hay ngưỡng tham khảo `kg/m³` trong Python.
7. **Bảo toàn Tuyệt đối Ranh giới Pháp lý – Hợp đồng `Null != 0`**:
   - Chưa có kỹ sư ký duyệt (`approved_rebar_schedule == null`): Mọi trang đóng banner `"BẢN VẼ KẾT CẤU SƠ BỘ THEO TCVN 5574:2018 — CHỜ KỸ SƯ KẾT CẤU THẨM TRA & KÝ DUYỆT (NULL != 0)"`, các trang BBS & Tổng hợp đóng watermark mờ, và `estimate.json` giữ `None` cho dòng cốt thép hợp đồng (`0 VND` drift). Khi gọi `apply_engineer_rebar_approval()`, toàn bộ hồ sơ tự động chuyển sang trạng thái `APPROVED` kèm tên & CCHN của kỹ sư.

---

## Mục lục

1. [Mốc Đo Thực nghiệm (Baseline) & 6 Bất biến Kỹ thuật](#1-mốc-đo-thực-nghiệm-baseline--6-bất-biến-kỹ-thuật)
2. [Báo cáo Kiểm toán Chi tiết: Hiện trạng `struct_sheets.py` vs. Hồ sơ Mẫu `HO_SO_2_KET_CAU_1526.pdf`](#2-báo-cáo-kiểm-toán-chi-tiết-hiện-trạng-struct_sheetspy-vs-hồ-sơ-mẫu-ho_so_2_ket_cau_1526pdf)
3. [Kiến trúc Đích: JSON Design Rules, Phân tách 3 Module & Quy hoạch Tờ Tuần tự `KC-00..KC-NN`](#3-kiến-trúc-đích-json-design-rules-phân-tách-3-module--quy-hoạch-tờ-tuần-tự-kc-00kc-nn)
4. [Lộ trình Triển khai 5 Phase (Theo Thứ tự Red-First)](#4-lộ-trình-triển-khai-5-phase-theo-thứ-tự-red-first)
   - [Phase 1: Cổng Kiểm định Hình học – Tọa độ – Ngữ nghĩa (`audit_struct_dossier_semantics` + Red-First Tests)](#phase-1-cổng-kiểm-định-hình-học--tọa-độ--ngữ-nghĩa-audit_struct_dossier_semantics--red-first-tests)
   - [Phase 2: `structural_design_rules.json`, Chuẩn hóa `KC-00..KC-NN`, Sửa Tọa độ Trục/Móng & Tờ `KC-00..KC-03`](#phase-2-structural_design_rulesjson-chuẩn-hóa-kc-00kc-nn-sửa-tọa-độ-trụcmóng--tờ-kc-00kc-03)
   - [Phase 3: Hệ Nền Móng (`KC-04..11`: Móng Lệch tâm/Đúng tâm, 3D Lồng thép, Móng xây) & Hệ Cột (`KC-12..14`)](#phase-3-hệ-nền-móng-kc-0411-móng-lệch-tâmđúng-tâm-3d-lồng-thép-móng-xây--hệ-cột-kc-1214)
   - [Phase 4: Hệ Dầm – Sàn Treo Các Tầng (`Sàn Tầng 2 .. Mái`), Khai triển Dầm Dọc/Cắt & Thép Sàn 2 Lớp](#phase-4-hệ-dầm--sàn-treo-các-tầng-sàn-tầng-2--mái-khai-triển-dầm-dọccắt--thép-sàn-2-lớp)
   - [Phase 5: Công xôn, Cầu thang 2 Tờ, Lanh tô – Bổ trụ, Bể phốt, Kết cấu Mái & BBS 2 Cột + Dashboard Tổng hợp](#phase-5-công-xôn-cầu-thang-2-tờ-lanh-tô--bổ-trụ-bể-phốt-kết-cấu-mái--bbs-2-cột--dashboard-tổng-hợp)
5. [Quy trình Nghiệm thu Khép kín (Quantitative + Visual Proof)](#5-quy-trình-nghiệm-thu-khép-kín-quantitative--visual-proof)
6. [Checklist Thẩm định dành cho Reviewer Agent](#6-checklist-thẩm-định-dành-cho-reviewer-agent)

---

## 1. Mốc Đo Thực nghiệm (Baseline) & 6 Bất biến Kỹ thuật

### 1.1. Tệp Tham chiếu Bắt buộc
- Quy tắc hệ thống: `AGENTS.md`, `.agents/rules/ai-architect-codebase-conventions.md`, `docs/CONSTRUCTION_DOSSIER_UPGRADE_SPEC.md`, `docs/ARCH_DOSSIER_COMPLETION_PLAN.md`.
- Hồ sơ mẫu chuẩn đích: `ho-so-mau/HO_SO_2_KET_CAU_1526.pdf` (41 trang A3 ngang `420×297mm` = `1190.55 × 841.89 pt`, đánh số liên tục `KC-00` [`1/41`] → `KC-40` [`41/41`]).
- Mã nguồn Phần Kết cấu hiện tại (`ai-architect-backend/src/ai_architect_backend/`):
  - `arch/dossier/struct_sheets.py` (1,349 dòng)
  - `arch/struct_detailing.py` (619 dòng)
  - `arch/rebar_bbs.py` (438 dòng)
  - `arch/struct_presize.py` & `arch/struct_import.py`
  - `arch/struct_drawings/__init__.py` & `arch/struct_drawings/sheets.py` (legacy `S100–S110` delegate)
  - `arch/dossier/sheet_kit.py` (2,262 dòng — đã có sẵn `CanvasOpRecorder`, `region_geometry_signature`, 12 mẫu `TCVN_MATERIAL_HATCHES`, `draw_linear_dim_tcvn`, `draw_level_flag_tcvn`, `VectorTable`, `SmartTagPlacer`)
  - `arch/dossier/master_assembler.py` (1,033 dòng) & `arch/dossier/render_bridge.py` (502 dòng)

### 1.2. Số đo Thực nghiệm trên Baseline Hiện tại (Dự án Nhà phố 3 Tầng `5.0 × 15.5m`)

| Hạng mục đo (`DOSSIER_FAST_VECTOR_3D=1`) | Kết quả Đo Thực tế | Nhận xét Kỹ thuật |
|---|---|---|
| `tests/test_struct_dossier_sheets.py` (2 tests) | `21.1s` (`2/2 OK`) | Xanh nhưng bỏ lọt 10 lỗi hình học/tọa độ/đánh số nghiêm trọng bên dưới. |
| Số trang PDF Kết cấu sinh ra (`Ho_So_Ban_Ve_Ket_Cau_A3.pdf`) | `22 trang` (`2,104` text entries, `2,809` geom ops) | Mật độ vector trung bình mới chỉ `~127 ops/trang` (quá thưa so với `~950 ops/trang` của bộ Kiến trúc v2.0). |
| `master_assembler.plan_full_dossier` (nhánh `KC`) | Trả về `9 tờ` cứng (`KC-00..05` + `S100..102`) | **Lệch hoàn toàn** với 22 tờ thực tế trong `Ho_So_Ban_Ve_Ket_Cau_A3.pdf`. |
| `render_single_sheet` Cold-Start (`KC-00, KC-04, KC-07, KC-15, KC-20, KC-28, KC-30, KC-35`) | `0.307s – 0.452s` (+PNG 130 DPI) | Nhanh nhưng **100% rơi vào trang stub 2 dòng chữ** `"BẢN VẼ ĐƠN LẺ (KC-..) — CHẾ ĐỘ XEM NHANH"` tại `master_assembler.py:538-563`! |

### 1.3. Sáu Bất biến Kỹ thuật Bắt buộc
1. **Strict `Null != 0` Legal & BOQ Firewall**: `compute_prelim_rebar_bbs` và hồ sơ bản vẽ sơ bộ tuyệt đối không bao giờ tự ghi vào `spec["approved_rebar_schedule"]` và không làm thay đổi `0 VND` nào trong `estimate.json` (`known_combined_subtotal_vnd`).
2. **100% Spec-Driven & JSON-Governed Rules**: Đọc đúng khóa thật của `design_spec.json` (`grids.*.coord_mm`, `footings.*.rect_mm`, `columns.*.center_mm/pos_mm/size_mm`, `beams.*.start_mm/end_mm/size_mm`, `slabs.*.rect_mm`, `walls`, `openings`, `stairs`, `vn_smart_roof`); toàn bộ tham số quy chuẩn TCVN nằm trong `arch_libraries/catalog/structural_design_rules.json`.
3. **Canonical Sequential `KC-00 .. KC-NN` & Exact `X/N` Page Numbering**: Tờ thứ `k` (`1 .. N`) có mã duy nhất `KC-{k-1:02d}` và ô `TỜ SỐ` in đúng `k/N` (không bao giờ in `1/1` hay nhảy cóc/trùng mã).
4. **Rebar Dot & Mass Parity (`Drawing == Detailing == BBS == Summary`)**: Số thanh thép vẽ trên mặt cắt dầm/cột/móng/thang phải bằng chính xác số thanh trong công thức chữ (`3Ø20 + 3Ø16` = `6` chấm thép xếp 2 lớp), và tổng khối lượng thép trên bảng ma trận `KC-NN` khớp `0.0 kg` sai lệch so với tổng các dòng BBS `KC-35..`.
5. **Clean-Room White-Label**: Tuyệt đối không sao chép thương hiệu (`DATHOUZZ`), logo, số điện thoại, website hay câu chữ thuyết minh nguyên văn từ `ho-so-mau/`.
6. **Zero Overlap / Zero Overflow / Zero Cross-Discipline Regression**: `DrawBoxLedger` đạt `0` overlap & `0` overflow trên 100% trang `KC` ở cả hai chế độ `PRELIM` và `APPROVED`; giữ xanh toàn bộ test `KT`, `MEP`, `DT`, `OpenBIM Sync` và `2D↔3D Parity`.

---

## 2. Báo cáo Kiểm toán Chi tiết: Hiện trạng `struct_sheets.py` vs. Hồ sơ Mẫu `HO_SO_2_KET_CAU_1526.pdf`

| STT | Hạng mục / Tệp & Dòng Code Chính xác | Hiện trạng Lỗi trên Bản Xuất Thật (`cur-01..22.png`) | Chuẩn Đích (`HO_SO_2_KET_CAU_1526.pdf`, 41 trang) |
|---:|---|---|---|
| **1** | **Chập toàn bộ Móng & Lưới Trục về `(0, 0)`**<br>`struct_sheets.py:58-96, 350, 426, 515` | • `_draw_axes_grid` đọc `ax.get("pos_mm")` thay vì `coord_mm` → toàn bộ đường trục dồn về `0`, không có bóng trục `(A)(B)` / `(1)..(5)`.<br>• Vòng lặp móng đọc `ft.get("center_mm")` thay vì `rect_mm` → cả 8 móng chồng khít tại góc `(0, 0)` trên `KC-03`, `KC-04`, và biến `KC-05` thành khung trắng có 1 khối vuông tí hon. | Đọc chuẩn `coord_mm` (fallback `pos_mm`) và `rect_mm = [x0, y0, bw, bl]`. Vẽ đầy đủ bóng trục 4 phía + dim 3 lớp. Nhà ống dài (`D > 1.35*W`) tự xoay ngang khung A3 để hình to, rõ, cân đối. |
| **2** | **Đánh số nhảy cóc, nguy cơ đụng mã, lỗi `1/1` & Cold-Render Stub**<br>`struct_sheets.py:37-50, 527, 814, 931, 1193`<br>`master_assembler.py:112-122, 538-563` | • 22/22 trang đều in `TỜ SỐ: 1/1`.<br>• Thiếu `KC-01, 06, 11, 13, 19, 22..27, 29, 31..34, 37..39`; nếu có `>=6` loại móng thì móng thứ 6 mang mã `KC-12` đụng tờ cột!<br>• TOC ở `KC-00` ghi gộp `"KC-15+ (S103..S108)"`, thiếu thumbnail 3D.<br>• `render_single_sheet` cold-start rơi vào trang giả `"CHẾ ĐỘ XEM NHANH"`. | Quy hoạch động `plan_struct_sheets(spec)` sinh mã liên tục `KC-00 .. KC-NN`, `TỜ SỐ: 1/N .. N/N`. TOC 2 cột liệt kê từng tờ chính xác + ảnh 3D khung kết cấu. Cold-render trực tiếp 100% tờ `< 2.0s`. |
| **3** | **Thiếu `KC-01` Ghi chú chung; `KC-02` & `KC-03` quá thưa**<br>`struct_sheets.py:165-388` | • Không có tờ `KC-01` (Ghi chú chung kết cấu 10 mục).<br>• `KC-02` chỉ có 1 bảng neo/nối và 3 hộp trắng trống 85%.<br>• `KC-03` chỉ vẽ nét mảnh 1px cho dầm, sàn rỗng wireframe, không tận dụng mô hình khối 3D có tô mặt phẳng khuất (shaded 3D). | • `KC-01`: Thuyết minh kỹ thuật 2 cột đủ 10 mục TCVN.<br>• `KC-02`: 5 bảng tra bên trái (Lớp bảo vệ Bảng 19, Tải trọng TCVN 2737:2023, Lanh tô điển hình, Cường độ vật liệu MPa, Ký hiệu & đối chiếu mã `S100–S110`) + Bảng neo/nối `Ø8..Ø25` & 4 sơ đồ nút chuẩn bên phải.<br>• `KC-03`: Phối cảnh 3D khung BTCT khối đặc có chiều sâu (móng vát, cổ cột, đà kiềng, cột, dầm, sàn có lỗ thang & bản thang nghiêng). |
| **4** | **Chi tiết Móng thiếu dim/hatch/lệch tâm & thiếu Móng xây dưới tường**<br>`struct_sheets.py:390-652` | • Không có tờ thẻ mặt cắt đà kiềng `1:10` (`KC-05` mẫu).<br>• Chi tiết móng (`cur-06.png`) **0 đường kích thước**, không phân biệt móng biên lệch tâm sát `RANH ĐẤT` (`ML`) với móng giữa đúng tâm (`MĐ`), mặt cắt thiếu hatch đất/cát/nền/lót B10 và số chú thích `①..⑧`.<br>• 3D lồng thép móng thiếu nét mờ bao hình bê tông móng + đoạn đà kiềng giao cổ cột.<br>• Thiếu bản vẽ móng xây/móng đá hộc dưới tường tầng 1 không có đà kiềng (`KC-11` mẫu). | • Đầy đủ MB Móng + Bảng móng + Bảng đà kiềng; Tờ thẻ `MC ĐÀ KIỀNG 1:10`; Tờ `3D MẶT BẰNG MÓNG - ĐÀ KIỀNG`.<br>• Chi tiết móng `1:25` tự phát hiện biên `RANH ĐẤT` để vẽ móng lệch tâm (lót B10 phẳng mép ranh, vươn `100mm` phía tự do), đủ chuỗi dim + hatch đa lớp + bóng số `①..⑧`; 3D lồng thép có bao hình BT mờ.<br>• Tự động sinh tờ Móng xây/đá hộc dưới tường (`1:20` MC + `1:25` góc chữ L / giao chữ T + sơ đồ tuyến) khi tầng 1 có tuyến tường không nằm trên đà kiềng. |
| **5** | **Hệ Cột gán cứng `C1` & mặt cắt sai tỷ lệ, thiếu dim**<br>`struct_sheets.py:655-790` | • `KC-12` gán nhãn `C1` cho mọi cột (`cols_det[0]`), không có nền tường tầng 1 nét mảnh xám, không có dim lệch tâm cột so với trục.<br>• Thiếu tờ ma trận mặt cắt cột theo từng tầng `1:5 / 1:10` (`KC-13` mẫu).<br>• `KC-14` chỉ vẽ 1 cây cột không có kích thước cao độ tầng, và cột `200×300` lại vẽ hình vuông `120×120pt` không có dim! | • `KC-12`: Gán đúng mã nhóm cột `C1..Cn` cho từng vị trí cột trên nền tường mờ + dim định vị mép cột tới trục + bảng tiết diện.<br>• `KC-13`: Bảng mặt cắt `1:10` từng loại cột qua các tầng (`Tầng 1`, `Tầng 2..`, `Tầng Mái`).<br>• `KC-14`: Dựng mặt đứng dọc `1:50` song song cho từng nhóm cột (tối đa 3 cột/tờ) kèm cờ cao độ, vùng nối `40d`, vết cắt `1-1..3-3` và mặt cắt đúng tỷ lệ `b×h` có dim. |
| **6** | **Gọi nhầm `"DẦM - SÀN TẦNG 1"`, bỏ sót Sàn Mái & Thép sàn chỉ vẽ 1 dấu `+`**<br>`struct_sheets.py:793-913` | • Lặp qua `non_roof` nên đặt tên sai thành `"DẦM - SÀN TẦNG 1"` và bỏ mất `"SÀN TẦNG MÁI"`.<br>• MB Dầm sàn vẽ dầm bằng 1 nét đơn, thiếu cột tô đỏ, thiếu ô trống cầu thang `THÔNG TẦNG` gạch chéo, thiếu `BẢNG DẦM`.<br>• MB Thép sàn 2 lớp (`cur-13.png`) chỉ vẽ **1 chữ thập xanh `+`** ngang dọc cả nhà! | • Lập bộ đôi mặt bằng cho từng cốt sàn treo thực tế: **`SÀN TẦNG 2 .. SÀN TẦNG MÁI`**.<br>• MB Dầm sàn `1:75`: Dầm vẽ 2 nét đúng bề rộng `b_mm`, cột BTCT tô đỏ, lỗ mở cầu thang/giếng trời gạch chéo, nhãn ô sàn `S1-1..` + `BẢNG DẦM` + thẻ `MC DẦM 1:10`.<br>• MB Thép sàn `1:75`: Chia theo từng ô bản sàn thực tế, vẽ thanh lớp dưới `(1)(2)` có móc, thép mũ gối `(3)(4)` vươn `L/4` có ghi kích thước, thép viền lỗ mở, thép gia cường dưới tường `2Ø12 / 1Ø12` + `BẢNG Ô SÀN` + mặt cắt `1:20` có hatch gạch/BTCT, kèm tờ Thẻ thống kê mặt cắt dầm – sàn (`KC-17` mẫu). |
| **7** | **Khai triển Dầm thiếu 100% kích thước & vẽ sai số thanh thép**<br>`struct_sheets.py:916-1001` | • Mặt cắt dọc dầm (`cur-16.png`) **không có bất kỳ đường dim nào** (không nhịp `L`, không đoạn cắt thép `L/4`, không bước đai, không ký hiệu vết cắt `1-1 / 2-2`).<br>• Tiêu đề ghi `"Trên: 3Ø20 + 3Ø16"` (6 thanh 2 lớp) nhưng `MC 1-1 (GỐI)` cố định vẽ đúng `3` chấm tròn, không cánh sàn, không dim `b×h`, không số hiệu thanh `①..⑤`. | • Xếp gọn `3` dầm/tờ (hoặc dầm liên tục nhiều nhịp ở đầu tờ): đủ chuỗi dim nhịp – gối – đoạn cắt thép tăng cường – vùng đai dày `a100` / thưa `a150..200` – móc neo `200`.<br>• `MC 1-1 (GỐI)` & `MC 2-2 (NHỊP)` tỷ lệ `1:10`: có cánh sàn 1 bên/2 bên, dim `b × h`, vẽ **chính xác số lượng & lớp chấm thép** từ kết quả tính và đánh số tròn `①..⑤` khớp BBS. |
| **8** | **4 Khung Rỗng trên `KC-30` & Cầu thang Tự cắt + 3 Nút Trùng nhau trên `KC-28`**<br>`struct_sheets.py:1004-1108` | • `KC-28` (`cur-18.png`): Đa giác mặt cắt thang bị nối chéo tự cắt; 3 ô `NÚT 1, NÚT 2, NÚT 3` vẽ **cùng 1 hình chữ nhật xám + 2 vạch đỏ ngang giống nhau 100%**.<br>• `KC-30` (`cur-19.png`): Cả 4 ô (Lanh tô, Bổ trụ, Sàn công xôn, Bể tự hoại) chỉ vẽ **2 hình chữ nhật lồng nhau trắng tinh (`op_count == 2`)**! | Tách thành các tờ chi tiết kỹ thuật chuẩn mẫu:<br>• **Tờ Sàn công xôn / Ô văng (`1:10`)**: Mặt cắt sàn hatch BTCT, mũ chịu kéo trên bẻ móc, chân chó `Ø8a1000`.<br>• **2 Tờ Cầu thang BTCT**: Tờ 1 gồm `MC A-A` + `MC B-B` (`1:30`) + **3 nút phóng đại khác biệt thật** (Nút 1 Dầm chiếu tới, Nút 2 Góc gãy giao chéo thép `>=30d`, Nút 3 Chân thang tựa đà kiềng) + Bảng thép thang; Tờ 2 gồm `MB Kết cấu thang 1:20` + thuyết minh kiểm toán sơ bộ.<br>• **Tờ Lanh tô – Bổ trụ – Giằng tường**: Bảng lanh tô tự bóc từ `spec["openings"]` + MĐ/MC lanh tô + thẻ `MC LT 1:10` + MB bổ trụ `BT1/BT2` trong tường xây hatch.<br>• **Tờ Bể tự hoại 3 ngăn**: MC dọc `1:20` + MC ngang `1:25` + MB 3 ngăn + chi tiết cổ ống vào/ra + Bảng thép bể.<br>• **2 Tờ Kết cấu Mái**: Nếu mái tôn/ngói → MB Kèo – Xà gồ `1:70` + bảng kiểm tra sơ bộ TCVN 5575 & Tờ MC dọc kèo + Chi tiết bản mã chân kèo `1:5` / xà gồ `1:2`; nếu mái bằng BTCT → Chi tiết sê nô, tường thu hồi & bệ đỡ bồn nước mái. |
| **9** | **Bảng BBS 1 Cột Thưa & Tờ Tổng hợp `KC-40` Trống 80%**<br>`struct_sheets.py:1111-1265` | • `KC-35` trải 1 bảng rộng ngang toàn trang (~23 dòng/trang), chưa gom nhóm tiêu đề theo từng cấu kiện.<br>• `KC-40` (`cur-22.png`) chỉ có 1 bảng 6 dòng ở mép trên, bỏ trống 80% diện tích tờ A3. | • **BBS `KC-35..` chia 2 bảng song song trên mỗi trang A3** (~48–56 dòng/trang), có dòng tiêu đề nhóm theo từng cấu kiện (`MÓNG M1 - SL: 2`, `CỘT C1...`), vẽ hình uốn vector ghi kích thước từng cạnh.<br>• **Tờ cuối `KC-NN` (Dashboard Tổng hợp BT – Cốt thép 4 vùng)**: (1) Bảng Thống kê Bê tông theo cấu kiện, (2) Ma trận Cốt thép `Cấu kiện × Đường kính Ø6..Ø25`, (3) Bảng Chỉ tiêu Kinh tế – Kỹ thuật & Trạng thái `Null != 0`, (4) Biểu đồ thanh ngang Tỷ trọng Thép theo cấu kiện (`kg` & `%`). |

---

## 3. Kiến trúc Đích: JSON Design Rules, Phân tách 3 Module & Quy hoạch Tờ Tuần tự `KC-00..KC-NN`

### 3.1. Tạo Mới `arch_libraries/catalog/structural_design_rules.json` (Zero Hardcoded Engineering Constants)

Toàn bộ hằng số quy chuẩn và ngưỡng cấu tạo được chuyển sang tệp cấu hình có trích dẫn điều khoản TCVN rõ ràng (đọc qua `load_structural_design_rules(spec)` — cho phép `spec.get("structural_design_rules")` ghi đè từng khóa):

```json
{
  "meta": {
    "rule_source": "TCVN 5574:2018, TCVN 2737:2023, TCVN 5572:2012, TCVN 9362:2012, TCVN 5575:2024",
    "contract_policy": "PRELIMINARY_REFERENCE_ONLY_UNTIL_ENGINEER_BBS_APPROVAL (Null != 0)"
  },
  "layout_rules": {
    "landscape_auto_rotate_aspect_ratio": 1.35,
    "boundary_eccentricity_tol_mm": 180,
    "lean_concrete_free_overhang_mm": 100,
    "lean_concrete_boundary_overhang_mm": 0,
    "beams_per_detail_sheet": 3,
    "bbs_rows_per_column": 26
  },
  "cover_mm_tcvn5574_table19": {
    "slab_indoor": 20,
    "stair_waist": 20,
    "beam_column_lintel": 25,
    "cantilever_canopy_balcony": 30,
    "tie_beam_in_ground": 40,
    "footing_with_lean_concrete": 40,
    "footing_without_lean_concrete": 70,
    "septic_bottom": 30,
    "septic_wall_top": 25
  },
  "anchorage_lap_multipliers_tcvn5574_10_3_5": {
    "bar_diameters_mm": [8, 10, 12, 14, 16, 18, 20, 22, 25],
    "B20_CB300V": { "L0_an_d": 29, "tension_an_d": 30, "tension_lap_d": 40, "comp_lap_d": 30 },
    "B25_CB400V": { "L0_an_d": 34, "tension_an_d": 36, "tension_lap_d": 45, "comp_lap_d": 34 },
    "stirrup_hook_135_d": 10,
    "stirrup_hook_135_min_mm": 75,
    "min_anchorage_mm": 250
  },
  "design_loads_tcvn2737_2023": [
    { "zone": "Sàn phòng ở, phòng ngủ (BTCT)", "g_tc": 5.00, "gamma_g": 1.15, "p_tc": 1.50, "gamma_p": 1.30 },
    { "zone": "Ban công, lô gia, sân phơi", "g_tc": 4.50, "gamma_g": 1.15, "p_tc": 2.00, "gamma_p": 1.30 },
    { "zone": "Cầu thang, sảnh, hành lang", "g_tc": 8.00, "gamma_g": 1.15, "p_tc": 3.00, "gamma_p": 1.30 },
    { "zone": "Mái bằng BTCT không sử dụng", "g_tc": 5.20, "gamma_g": 1.15, "p_tc": 0.75, "gamma_p": 1.30 },
    { "zone": "Mái tôn + xà gồ, kèo thép hộp", "g_tc": 0.35, "gamma_g": 1.10, "p_tc": 0.30, "gamma_p": 1.30 }
  ],
  "lintel_catalog": [
    { "code": "LT1", "wall_max_mm": 130, "span_max_mm": 1200, "b_mm": 100, "h_mm": 150, "top": "1Ø12", "bot": "1Ø12", "stirrup": "Ø6a150", "bearing_mm": 250 },
    { "code": "LT2", "wall_max_mm": 130, "span_max_mm": 2500, "b_mm": 100, "h_mm": 200, "top": "1Ø12", "bot": "1Ø14", "stirrup": "Ø6a150", "bearing_mm": 250 },
    { "code": "LT3", "wall_max_mm": 230, "span_max_mm": 1500, "b_mm": 200, "h_mm": 150, "top": "2Ø10", "bot": "2Ø12", "stirrup": "Ø6a150", "bearing_mm": 250 },
    { "code": "LT4", "wall_max_mm": 230, "span_max_mm": 2800, "b_mm": 200, "h_mm": 200, "top": "2Ø10", "bot": "2Ø14", "stirrup": "Ø6a150", "bearing_mm": 250 },
    { "code": "LT5", "wall_max_mm": 350, "span_max_mm": 4500, "b_mm": 200, "h_mm": 300, "top": "2Ø12", "bot": "2Ø16", "stirrup": "Ø6a150", "bearing_mm": 300 }
  ],
  "masonry_stiffeners": {
    "tie_column_max_wall_span_mm": 4000,
    "wall_tie_beam_max_height_200_mm": 3600,
    "wall_tie_beam_max_height_100_mm": 2700,
    "under_wall_slab_rebar_200": { "min_wall_thk_mm": 180, "bars": "2Ø12", "dia_mm": 12, "count": 2 },
    "under_wall_slab_rebar_100": { "max_wall_thk_mm": 179, "bars": "1Ø12", "dia_mm": 12, "count": 1 },
    "rubble_strip_footing": { "base_w_mm": 600, "top_w_mm": 200, "h_mm": 650, "lean_thk_mm": 100, "lean_overhang_mm": 50 }
  },
  "septic_rc_rules": {
    "occupants_per_bedroom": 2,
    "min_occupants": 4,
    "volume_m3_per_occupant": 0.80,
    "min_internal_depth_mm": 1400,
    "wall_thk_mm": 220,
    "baffle_thk_mm": 110,
    "bottom_slab_thk_mm": 120,
    "top_slab_thk_mm": 100,
    "chamber_length_ratios": [0.50, 0.25, 0.25]
  },
  "steel_roof_framing_rules": {
    "default_slope_pct": 4.0,
    "rafter_profile": "50x100x1.8",
    "rafter_unit_kg_m": 4.14,
    "rafter_max_spacing_mm": 1200,
    "purlin_profile": "40x40x1.2",
    "purlin_unit_kg_m": 1.46,
    "purlin_max_spacing_mm": 850,
    "sheet_metal_spec": "Tôn lạnh mạ màu sóng vuông dày 0.45mm",
    "baseplate_spec": "PL100x100x6, hàn góc hf=3mm, 2 bu lông nở M12x110"
  },
  "market_sanity_reference": {
    "disclaimer_vi": "Ngưỡng tham khảo thông lệ nhà ở thấp tầng BTCT (không phải quy chuẩn pháp lý bắt buộc; hợp đồng giữ Null != 0 khi chưa duyệt BBS)",
    "steel_kg_per_m3_rc_range": [80, 130],
    "concrete_m3_per_m2_gfa_range": [0.22, 0.42]
  }
}
```

### 3.2. Phân tách Sạch thành 3 Module Kết cấu trong `arch/dossier/` (Tránh Monolith)

Để mã nguồn rõ ràng, dễ bảo trì và render lẻ từng tờ `< 2.0s` (tương tự `arch_sheets.py` + `arch_details.py` + `opening_details.py`):

1. **`arch/dossier/struct_sheets.py` (~1,100 dòng — Điều phối, Quy hoạch & Các Mặt bằng/Sơ đồ Khung)**:
   - `plan_struct_sheets(spec: dict, mode: str = "full") -> list[dict[str, Any]]`: Sinh danh sách kế hoạch tờ động theo thực thể thực tế của công trình, đánh mã tuần tự **`KC-00 .. KC-NN`**.
   - `render_single_struct_sheet_item(c, spec, item, plan, sdet, prelim_bbs, bbs_info, f_reg, f_bld, ...)`: Render trực tiếp **bất kỳ 1 tờ `KC-*` nào** (hoặc alias `S100..S110`) trong `< 0.5s` mà không cần sinh cả quyển PDF.
   - Render Nhóm `S0` (`KC-00` Bìa + TOC 2 cột + 3D thumbnail, `KC-01` Ghi chú chung 10 mục, `KC-02` 5 Bảng hướng dẫn + Neo/nối + 4 Nút chuẩn, `KC-03` Phối cảnh 3D Khung BTCT khối đặc), Nhóm `S1-Plan` (`KC-04` MB Móng – Đà kiềng, `KC-05` Thẻ MC Đà kiềng `1:10`, `KC-06` Phối cảnh 3D Hệ móng – Đà kiềng), Nhóm `S2-Columns` (`KC-12` MB Cột, `KC-13` Ma trận MC Cột theo tầng, `KC-14` Mặt đứng dọc các nhóm cột), và Nhóm `S3-Floors` (Bộ đôi MB Dầm sàn + MB Thép sàn 2 lớp cho từng cốt sàn treo `Sàn Tầng 2 .. Sàn Tầng Mái` + Tờ Thẻ MC Dầm/Sàn `1:10`).
2. **`arch/dossier/struct_details.py` *(Mới — ~1,100 dòng — Toàn bộ Bản vẽ Khai triển Cấu kiện Chi tiết)*:**
   - Chi tiết từng cặp/loại móng đơn hoặc móng cọc (`1:25` MB + `1:25` MC có `RANH ĐẤT`, hatch đa lớp & bóng số `①..⑧`) + Tờ `3D Lồng thép móng` có bao hình bê tông mờ.
   - Tờ `Chi tiết Móng xây / Móng đá hộc dưới tường` (`MĐ1..MĐn`, sinh tự động khi có tường tầng 1 không nằm trên đà kiềng).
   - Các tờ `Khai triển Dầm dọc & Mặt cắt Gối/Nhịp` (`3` dầm/tờ + hỗ trợ dầm liên tục nhiều nhịp, đủ chuỗi dim, cánh sàn và số chấm thép khớp 100% tính toán).
   - Tờ `Chi tiết Thép Sàn Công xôn / Ô văng / Mái sảnh` (`1:10`).
   - Bộ `2 Tờ Kết cấu Cầu thang BTCT` (`MC A-A + MC B-B + 3 Nút phóng đại khác biệt thật + Bảng thép thang` và `MB Kết cấu thang 1:20`).
   - Tờ `Lanh tô – Bổ trụ – Giằng tường` (bóc tách động từ `spec["openings"]` & `spec["walls"]`).
   - Tờ `Kết cấu Bể tự hoại 3 ngăn BTCT` (tính dung tích từ quy mô phòng ngủ/người, đủ MB + 2 MC + cổ ống + bảng thép bể).
   - Bộ `Kết cấu Mái` thích ứng tự động theo loại mái của `spec`: **2 tờ Kèo – Xà gồ thép hộp + Chi tiết bản mã `1:5 / 1:2`** (khi mái tôn / mái ngói khung kèo) **hoặc** **1 tờ Kết cấu Mái bằng BTCT, Sê nô, Tường thu hồi & Bệ bồn nước** (khi mái bằng BTCT).
3. **`arch/dossier/struct_bbs_sheets.py` *(Mới — ~550 dòng — Bảng BBS 2 Cột TCVN 5572 & Dashboard Tổng hợp BT – Thép)*:**
   - Các tờ `Bảng Thống kê Cốt thép TCVN 5572:2012` bố cục **2 bảng song song/trang**, nhóm theo cấu kiện, vẽ vector hình uốn có ghi số đo từng đoạn (`00`, `11`, `12`, `21`, `26`, `51`, `hairpin`).
   - Tờ cuối `Thống kê Tổng hợp Bê tông – Cốt thép` bố cục **4 vùng Dashboard** (Bảng BT theo cấu kiện, Ma trận Thép `Cấu kiện × Ø`, Bảng Chỉ tiêu KT-KT kèm trạng thái hợp đồng `Null != 0`, Biểu đồ thanh ngang khối lượng thép theo cấu kiện).

### 3.3. Quy tắc Đánh số Tuần tự `KC-00 .. KC-NN` & Cầu nối Tương thích Ngược 100%

- **Đánh số hiển thị trên PDF**:
  - Trang 1 là `KC-00` (`TỜ SỐ: 1/N`), Trang 2 là `KC-01` (`TỜ SỐ: 2/N`), ..., Trang `N` là `KC-{N-1:02d}` (`TỜ SỐ: N/N`).
  - Ô `BẢN VẼ SỐ` chỉ in duy nhất mã `KC-xx` (không ghép `"(S101)"` vào mã tờ hoặc tên bản vẽ đỏ).
- **Cầu nối tương thích ngược với toàn bộ test hiện có**:
  1. Trên tờ `KC-02`, Bảng `5. KÝ HIỆU CẤU KIỆN & MÃ THAM CHIẾU OPENBIM` in rõ ánh xạ chuẩn (`S100: Bìa & Ghi chú`, `S101: MB Móng – Đà kiềng`, `S102: Chi tiết Móng`, `S103: MB Dầm – Sàn`, `S106: Kết cấu Cột`, `S107: Chi tiết Dầm`, `S108: Thép Sàn 2 lớp`, `S109: Kết cấu Cầu thang`, `S110: Thống kê Cốt thép BBS`) → đảm bảo `test_struct_shop_drawings_s100.py:46` và `test_struct_dossier_sheets.py:61` tìm thấy đủ 100% token `S100..S110` trong PDF text một cách minh bạch, đúng kỹ thuật!
  2. Mỗi mục trong `plan_struct_sheets(spec)` lưu trường nội bộ `"legacy_alias"` (`"S100"`, `"S101"`, ...) để `render_single_sheet(..., "S101")` vẫn tìm và render đúng tờ `KC-04`, đồng thời `res["sheet_scale_log"]` giữ đủ `KC-00..KC-NN` để `test_ai_architect_openbim_sync_benchmark.py:112-114` và `test_ai_architect_bvtc_detailing_upgrade.py:88-89` xanh tuyệt đối.

---

## 4. Lộ trình Triển khai 5 Phase (Theo Thứ tự Red-First)

### Phase 1: Cổng Kiểm định Hình học – Tọa độ – Ngữ nghĩa (`audit_struct_dossier_semantics` + Red-First Tests)

> **Nguyên tắc bắt buộc**: Viết và chạy Phase 1 **trước tiên** trên mã nguồn hiện tại để chứng minh bộ test mới bắt chính xác toàn bộ lỗi hiện hữu (**FAIL / RED**), sau đó mới sửa code vẽ ở Phase 2–5 để chuyển sang **PASS / GREEN**.

#### 1.1. Bổ sung `audit_struct_dossier_semantics(spec, struct_res, ledger=None)` trong `arch/dossier/master_assembler.py`
Kiểm định tự động **8 cổng kỹ thuật** trả về danh sách vi phạm chi tiết:
1. **`sequential_single_kc_codes_and_page_nums`**:
   - `sheet_codes == [f"KC-{i:02d}" for i in range(len(sheet_codes))]` (cấm nhảy cóc, cấm đụng mã).
   - Trích text từng trang PDF: trang thứ `k` (`1..N`) phải có đúng `f"{k}/{N}"` ở ô `TỜ SỐ` (bắt ngay lỗi `1/1` trên 22 trang!) và đúng `KC-{k-1:02d}`, không có mẫu mã kép `r"KC-\d+\s*\(S\d+"`.
   - Mọi mã tờ xuất hiện trong bảng Danh mục bản vẽ trên `KC-00` phải khớp `1:1` với `sheet_codes` (cấm ghi kiểu rút gọn `"KC-15+"`, `"KC-35+"`).
2. **`non_degenerate_grid_and_footing_coordinates`**:
   - Dùng `ledger` / dữ liệu mặt bằng trên `KC-04` và `KC-12`: khi công trình có `>= 2` trục X, `>= 2` trục Y và `>= 4` móng ở các tọa độ khác nhau trong `spec["footings"]`, kiểm tra số tâm đài móng phân biệt được vẽ trên `KC-04` bằng đúng `len(spec["footings"])` (chặn tuyệt đối lỗi chập 8 móng về `(0, 0)`) và có đủ nhãn bóng trục `(A)..`, `(1)..`.
3. **`elevated_structural_floor_mapping`**:
   - Kiểm tra không có tờ mặt bằng kết cấu dầm sàn treo nào mang tiêu đề `"DẦM - SÀN TẦNG 1"`, và có đủ mặt bằng kết cấu cho các cốt sàn treo từ `SÀN TẦNG 2` tới `SÀN TẦNG MÁI`.
4. **`region_geometry_distinctness_and_rebar_dot_parity`**:
   - Sử dụng `ledger.register_region(...)` & `ledger.region_geometry_signature(page_idx, rect)` (đã có trong `sheet_kit.py`):
     - **4 sơ đồ nút chuẩn trên `KC-02`**: mỗi khung `op_count >= 10` và `4/4` mã băm `sha1` đôi một khác nhau.
     - **3 nút phóng đại cầu thang (`STAIR_NODE_1`, `STAIR_NODE_2`, `STAIR_NODE_3`)**: mỗi khung `op_count >= 12` và **`3/3` mã băm `sha1` đôi một khác nhau** (bắt ngay lỗi `1/3` hình trùng nhau hiện tại!).
     - **Các khung chi tiết Công xôn / Lanh tô / Bổ trụ / Bể tự hoại**: mỗi khung `op_count >= 18` và mã băm khác nhau 100% (bắt ngay lỗi 4 khung chữ nhật rỗng `op_count == 2` trên `KC-30` hiện tại!).
     - **Đối chiếu số chấm thép trên mặt cắt dầm (`BEAM_SEC_SUP_*`, `BEAM_SEC_MID_*`)**: Đếm số lệnh `circle` cốt thép dọc trong khung mặt cắt gối & mặt cắt nhịp — bắt buộc **bằng chính xác** tổng số thanh thép dọc đọc từ `top_support_total + bot_continuous` (tại gối) và `top_continuous + bot_midspan_total` (tại nhịp)!
5. **`entity_coverage_100pct`**:
   - `100%` mã móng (`footing_details`), `100%` mã cột (`column_details`), `100%` mã dầm (`beam_details`), `100%` mã ô sàn (`slab_details`), cầu thang, các mã lanh tô `LT*` (khi có `openings`), bể tự hoại và kết cấu mái đều có mặt cả trên bản vẽ chi tiết lẫn trong danh sách dòng BBS.
6. **`bbs_reconciliation_and_null_not_zero_gate`**:
   - Tổng khối lượng thép (`kg`) trên bảng ma trận `KC-NN` khớp với tổng khối lượng các dòng BBS trên `KC-35..` với sai số `<= 0.5 kg`.
   - Mỗi ô hình dạng uốn thép trên `KC-35..` có `op_count >= 1`.
   - Kiểm chứng cả hai trạng thái: `PRELIM` (`Null != 0` banner + watermark + `estimate.json` rebar lines `is None`) và `APPROVED` (mất watermark, hiện tên KS + CCHN).
7. **`single_sheet_cold_sla_no_stub`**:
   - `master_assembler.plan_full_dossier` nhánh `KC` khớp `1:1` với `plan_struct_sheets(spec)`.
   - Gọi cold-render `_render_single_direct_pdf` (không có PDF cache) cho đại diện tất cả các nhóm tờ `KC` đều hoàn tất `< 2.0s` (+PNG 130 DPI) và **0 tờ** chứa chuỗi `"CHẾ ĐỘ XEM NHANH"` hay `"TRÍCH XUẤT NHANH TỪ DESIGN SPEC"`.
8. **`clean_room_white_label`**:
   - Quét toàn bộ text PDF không chứa bất kỳ chuỗi thương hiệu mẫu nào (`DATHOUZZ`, `0937`, `dathouzz.vn`).

#### 1.2. Mở rộng `tests/test_struct_dossier_sheets.py`
- Bổ sung `test_kc_geometry_coordinates_numbering_rebar_parity_and_cold_sla` và `test_kc_adaptive_roof_eccentric_footings_and_json_rules`.
- **Chạy kiểm chứng kết thúc Phase 1**: Xác nhận test mới báo **FAIL (RED)** trên baseline hiện tại với đầy đủ danh sách vi phạm thực tế trước khi sang Phase 2.

---

### Phase 2: `structural_design_rules.json`, Chuẩn hóa `KC-00..KC-NN`, Sửa Tọa độ Trục/Móng & Tờ `KC-00..KC-03`

1. **Tạo `arch_libraries/catalog/structural_design_rules.json` & hàm `load_structural_design_rules(spec)`** trong `struct_detailing.py`:
   - Mở rộng `compute_structural_detailing(spec)` và `compute_prelim_rebar_bbs(spec)` tính bổ sung đầy đủ dữ liệu có cấu trúc (đọc quy tắc từ JSON, không ảnh hưởng `approved_rebar_schedule`):
     - `tie_beam_details` (`DK1..DKn` nhóm theo tiết diện & nhịp thực tế của dầm tầng đế `z <= 400mm`).
     - `strip_wall_footings` (`MĐ1..MĐn` tự bóc tách các đoạn tường xây tầng 1 không trùng tim đà kiềng BTCT).
     - `lintel_schedule` (`LT1..LTn` gom nhóm tự động từ `spec["openings"]` theo bề dày tường chủ & bề rộng thông thủy cửa, đếm số lượng từng tầng `T.1, T.2...`).
     - `stiffener_schedule` (`BT1, BT2, GT1, GT2` tự ước lượng từ các đoạn tường dài `> 4m` hoặc cao `> 3.6m/2.7m`).
     - `septic_rc_detail` (kích thước lòng 3 ngăn `L1, L2, L3 × W × H`, thể tích `V m³` theo số phòng ngủ/người, và 6 dòng thép đáy/nắp/giằng `(1)..(6)`).
     - `roof_struct_detail` (nếu mái tôn/ngói: danh sách kèo, xà gồ, độ dốc `i%`, khối lượng `kg`, kiểm tra ứng suất/độ võng sơ bộ TCVN 5575; nếu mái bằng: thông số bản mái, sê nô, dầm đỡ bồn nước).
     - `concrete_volume_breakdown` (thể tích `m³` chi tiết từng loại cấu kiện: `Cột, Dầm, Đà kiềng, Cổ cột, Móng, BT lót móng, Sàn, Móng xây/đá hộc, Cầu thang, Lanh tô - Bổ trụ, Bể phốt`) và `rebar_matrix_by_member_and_dia` (`Cấu kiện × Ø6..Ø25`).
2. **Sửa triệt để Hệ biến đổi Tọa độ Mặt bằng Kết cấu & Tự động Xoay Ngang A3 (`struct_sheets.py`)**:
   - Viết helper chuẩn `_extract_axes_mm(spec)` đọc `float(ax.get("coord_mm") if ax.get("coord_mm") is not None else (ax.get("pos_mm") or 0.0))` và `_extract_footing_box_mm(ft)` đọc đúng `rect_mm = [x0, y0, bw, bl]` (fallback `center_mm` + `size_mm` nếu fixture tự tạo).
   - Viết helper `_make_oriented_struct_plan_transform(W, D, vx, vy, vw, vh, rotate_90_if_tall=True)`: khi `D > rules["landscape_auto_rotate_aspect_ratio"] * W`, ánh xạ trục dài `Y (0..D)` nằm ngang sang trục `X` của giấy A3 và trục ngắn `X (0..W)` nằm dọc, vẽ **đủ bóng trục tròn 4 phía** `(1)..(n)` trên/dưới và `(A)..(m)` trái/phải + **chuỗi kích thước 3 lớp TCVN** cả 4 cạnh giống hệt `KC-04, KC-12, KC-15` của hồ sơ mẫu `1526`!
3. **Chuẩn hóa `plan_struct_sheets(spec)`, `_draw_struct_tb` (`sheet_index / total_sheets`) & Cold-Render `master_assembler.py`**:
   - Truyền chính xác `sheet_index = idx + 1`, `total_sheets = len(plan)` vào `draw_mep_title_block` → mọi trang in đúng `1/N .. N/N` và duy nhất 1 mã `KC-00 .. KC-NN`.
   - Nối `plan_struct_sheets` và `render_single_struct_sheet_item` vào `master_assembler.plan_full_dossier` & `_render_single_direct_pdf` để xóa sổ hoàn toàn trang stub `"CHẾ ĐỘ XEM NHANH"` cho `KC-*` và `S100..S110`.
4. **Hoàn thiện Nhóm `S0` (`KC-00`, `KC-01`, `KC-02`, `KC-03`)**:
   - `KC-00`: Tiêu đề lớn `PHẦN KẾT CẤU`, thông tin quy mô, khung phối cảnh nhỏ bên trái dưới, ghi chú kiểm soát hồ sơ, và **Bảng Danh mục Bản vẽ 2 cột** liệt kê chính xác từng tờ `KC-00 .. KC-NN`.
   - `KC-01`: Tờ **Ghi chú chung – Phần Kết cấu** chia 2 cột cân đối đủ 10 mục kỹ thuật (Tiêu chuẩn, Vật liệu đọc từ `sdet`, Tải trọng TCVN 2737:2023, Nền móng, Lớp bảo vệ, Neo – nối, Cốt đai, Sàn – Cầu thang – Lanh tô, Thi công – Nghiệm thu TCVN 4453, và Lưu ý `Null != 0`).
   - `KC-02`: Tờ **Bảng Hướng dẫn Chung** gồm 5 bảng tra cột trái (kèm đối chiếu mã `S100–S110`) + Bảng chiều dài neo/nối `Ø8..Ø25` & **4 sơ đồ cấu tạo vector có dim** cột phải (`Đai móc 135°`, `Thép mũ sàn qua gối L/4`, `Nút dầm - cột neo >= 30d`, `Nối chồng thép cột trên sàn 40d`).
   - `KC-03`: **Phối cảnh 3D Khung BTCT Toàn nhà** — ưu tiên ảnh cache từ `render_bridge.py` (`struct_frame_3d`) nếu có, và nâng cấp bộ dựng 3D vector isometric theo thuật toán sắp xếp chiều sâu (`Painter's Z-sort`) vẽ khối đặc có tô mặt sáng/tối cho đài móng + vát móng + cổ cột + đà kiềng 3D + cột + dầm có chiều cao `h_mm` + bản sàn bán trong suốt có khoét lỗ thang + bản thang nghiêng (đẹp, sắc nét như `ref_p04.png` ngay cả khi `DOSSIER_FAST_VECTOR_3D=1`!).

---

### Phase 3: Hệ Nền Móng (`KC-04..11`: Móng Lệch tâm/Đúng tâm, 3D Lồng thép, Móng xây) & Hệ Cột (`KC-12..14`)

1. **Mặt bằng Định vị Móng – Đà kiềng (`KC-04`), Thẻ Mặt cắt Đà kiềng (`KC-05`) & 3D Mặt bằng Móng (`KC-06`)**:
   - `KC-04`: Vẽ ở vùng trên `1:75` (xoay ngang A3 nếu nhà ống) gồm nền tường tầng 1 nét mảnh mờ, lưới trục 4 phía, từng đài móng đúng tọa độ `rect_mm` (tự nhận diện móng sát biên đất để đặt cổ cột tô đỏ sát biên hoặc đúng tâm) + chuỗi dim từng đài móng (`750+750=1500` hoặc `200+1000=1200`), đà kiềng 2 nét `DK1..DKn`, tuyến móng xây `MĐ1..MĐn` hatch sọc. Dải dưới đặt **Bảng Móng**, **Bảng Đà kiềng** và **Ghi chú thi công móng**.
   - `KC-05`: Lưới thẻ **Mặt cắt Đà kiềng `1:10`** (`MC ĐÀ KIỀNG DK1..DKn`) có dim `b × h`, đai kín móc `135°`, chấm thép chủ trên/dưới đúng số lượng và đường dẫn chú thích.
   - `KC-06`: **Phối cảnh 3D Hệ Móng – Cổ cột – Đà kiềng** khối đặc có tô mặt bên & vát đài móng (giống `ref_p07.png`).
2. **Chi tiết Từng Nhóm Móng (`1:25`, 2 nhóm móng/tờ) & 3D Thép Móng (2 lồng thép/tờ) (`struct_details.py`)**:
   - Tự động phát hiện móng biên (`eccentric_x` / `eccentric_y` khi mép đài cách biên khu đất `<= boundary_eccentricity_tol_mm`):
     - *Mặt bằng thép móng `1:25`*: Vẽ đường `RANH ĐẤT` hatch gạch chéo ở phía giáp ranh (lớp lót B10 trùng mép ranh, các phía tự do mở rộng `100mm`), đường vát đài móng, cổ cột + thép chờ, lưới thép đáy `Ø..a..` 2 phương, vết cắt `1-1` và đủ chuỗi dim 2 phương.
     - *Mặt cắt `1-1` `1:25`*: Vẽ lớp lót BT B10 hatch, bản móng vát dốc, cổ cột + đai cổ cột, đà kiềng giao cổ cột, các lớp hatch `Đất đắp K90` + `Cát tôn nền K95` + `BT nền tầng 1`, chuỗi dim đứng & ngang đầy đủ, bóng số tròn `①..⑧` khớp hộp ghi chú bên cạnh và dòng kiểm tra áp lực đáy móng `p_tc` vs `R_tc`.
   - *Tờ 3D Thép Móng*: Dựng hình chiếu trục đo lồng thép đáy 2 phương bẻ móc 2 đầu + thép chờ cột bẻ chân `250..300mm` tì lên lưới đáy + đai cổ cột + thép dọc đà kiềng neo qua cổ cột `>= 30d`, bao quanh bởi **khối bê tông móng vẽ nét mảnh mờ** (bản + mặt vát + cổ cột).
3. **Tờ Chi tiết Móng xây / Móng đá hộc dưới tường (`MĐ1..MĐn`)**:
   - Khi công trình có tuyến tường tầng 1 xây trên móng băng gạch/đá hộc: vẽ Mặt cắt ngang hình thang `1:20` (lót `100`, đáy `600`, đỉnh `200`, cao `650`, hatch đá/gạch + đất), Chi tiết góc chữ L & giao chữ T `1:25`, Sơ đồ mặt bằng tuyến móng `1:200` và Bảng khối lượng tuyến `m³`.
4. **Hệ Cột BTCT (`KC-12` Mặt bằng cột, `KC-13` Thẻ mặt cắt cột theo tầng, `KC-14` Khai triển cột dọc)**:
   - Ánh xạ chính xác từng cây cột trong `spec["columns"]` về đúng mã nhóm cột `C1, C2...` theo tiết diện & lực dọc thiết kế (xóa lỗi gán tất cả thành `C1`).
   - `KC-12`: MB Định vị cột `1:75` trên nền tường mờ + dim định vị mép cột so với trục + Bảng tiết diện cột + 2 thẻ mặt cắt điển hình `1:10`.
   - `KC-13`: Lưới thẻ mặt cắt ngang `1:5 / 1:10` của các nhóm cột qua từng tầng (`Tầng 1`, `Tầng 2..`, `Tầng Mái`).
   - `KC-14`: Dựng song song tối đa 3 cột/tờ gồm Mặt đứng dọc `1:50` từ mặt sàn tầng 1 lên đỉnh mái (có chuỗi dim chiều cao từng tầng & tổng cao, vùng nối chồng `40d`, vùng đai dày/thưa, vết cắt `1-1, 2-2, 3-3`) đi kèm các mặt cắt ngang `1:20` vẽ **đúng tỷ lệ chữ nhật `b × h`** có đường dim và chấm thép chuẩn.

---

### Phase 4: Hệ Dầm – Sàn Treo Các Tầng (`Sàn Tầng 2 .. Mái`), Khai triển Dầm Dọc/Cắt & Thép Sàn 2 Lớp

1. **Chuẩn hóa Danh sách Cốt Sàn Kết cấu Treo (`elevated_structural_levels`)**:
   - Trích xuất đúng các cốt sàn chịu lực trên cao từ `spec["storeys"]` & `spec["slabs"]`: với nhà `N` tầng (`Tầng 1 .. Tầng N` + `Mái`), sinh mặt bằng kết cấu cho **`SÀN TẦNG 2`, ..., `SÀN TẦNG N` và `SÀN TẦNG MÁI`** (gộp tầng điển hình nếu `mode="compact"`, tách đủ nếu `mode="full"`).
2. **Mặt bằng Kết cấu Dầm – Sàn (`1:75`)**:
   - Vẽ lưới trục 4 phía + dim 3 lớp; cột BTCT tô đặc đỏ; dầm chính/phụ vẽ **2 nét song song đúng bề rộng `b_mm`** kèm nhãn `D1-01 (200×350)` đặt qua `SmartTagPlacer`; lỗ thông tầng/cầu thang vẽ hai đường chéo mảnh + nhãn `THÔNG TẦNG`; từng ô bản sàn gắn ký hiệu `S1-1 (h=120)`, khu sàn ướt WC/ban công tô hatch phân biệt hạ cốt `-50 / -30mm`.
   - Dải dưới trang đặt **Bảng Thống kê Dầm của tầng**, Ghi chú thi công dầm sàn, và 2 thẻ mặt cắt dầm chủ đạo `1:10`.
3. **Mặt bằng Bố trí Thép Sàn 2 Lớp & Thép Gia cường Dưới Tường Xây (`1:75`)**:
   - Chia mặt bằng thành các ô bản sàn thực tế theo lưới dầm; trên từng ô vẽ **thanh đại diện lớp dưới phương X `(1)` & phương Y `(2)`** có móc 2 đầu + **thanh mũ gối lớp trên `(3)(4)`** vắt qua dầm vươn `L/4` kèm chữ số chiều dài vươn (`850`, `1000`...) và vòng tròn số hiệu thanh thép!
   - Quanh lỗ mở cầu thang/giếng trời vẽ thanh gia cường viền lỗ `2Ø12`; dọc theo các tường xây ngăn phòng trên sàn không có dầm đỡ vẽ nét cam đậm `2Ø12` (tường `200`) / `1Ø12` (tường `100`).
   - Dải dưới trang đặt **Bảng Ô Sàn (`Ô | lx×ly | h | Loại | Lớp dưới X | Lớp dưới Y | Thép mũ trên`)**, khung **Chi tiết Mặt cắt `1:20` Thép Gia cường Dưới Tường `200` & Tường `100`** (có hatch tường gạch, hatch bản sàn BTCT, dầm chính, chấm thép đỏ) và Ghi chú thi công thép sàn.
4. **Tờ Bảng Thống kê Mặt cắt Ngang Dầm & Sàn Điển hình (`1:10` / `1:15`, chuẩn `KC-17` mẫu)** + **Các Tờ Khai triển Dầm Dọc & Mặt cắt Gối/Nhịp (`3` dầm/tờ, chuẩn `KC-20..27` mẫu)**:
   - Mỗi khung khai triển dầm gồm:
     - *Mặt cắt dọc dầm*: Cột gối 2 đầu (hoặc 3 gối với dầm liên tục đồng trục), cao độ nâng/hạ mặt dầm, thanh chủ chạy suốt trên/dưới (neo/móc `200mm` ở gối biên), thanh tăng cường gối trên cắt tại `L/4..L/3`, thanh tăng cường bụng dưới, vạch cốt đai dày `a100` hai đầu `L/4` & thưa `a150/200` giữa nhịp, ký hiệu vết cắt `|1` (gối) & `|2` (nhịp), và **chuỗi đường kích thước đầy đủ** (`L/4 + L/2 + L/4 = L`).
     - *Mặt cắt `MC 1-1 (GỐI)` & `MC 2-2 (NHỊP)` tỷ lệ `1:10`*: Vẽ cánh sàn 1 bên hoặc 2 bên, đai kín có móc `135°`, đường dim `b` và `h`, **vẽ chính xác từng chấm thép theo đúng lớp (tối đa 3–4 thanh/lớp, tự tách lớp thứ 2 cách `25–30mm` khi `>= 4` thanh trên dầm `b=200`)**, kèm đường dẫn số hiệu tròn `①..⑤` và quy cách thép.

---

### Phase 5: Công xôn, Cầu thang 2 Tờ, Lanh tô – Bổ trụ, Bể phốt, Kết cấu Mái & BBS 2 Cột + Dashboard Tổng hợp

1. **Tờ Chi tiết Thép Sàn Công xôn, Ô văng, Ban công & Mái sảnh (`struct_details.py`)**:
   - Mặt cắt đứng `1:10` (ngang thu nhỏ) có hatch BTCT đầy đủ, thể hiện dầm biên + bản công xôn vươn `L_c`, thép chịu kéo chính nằm **lớp trên** neo sâu vào ô sàn trong `>= 1.5 * L_c` và bẻ móc xuống ở đầu tự do, con kê chân chó `Ø8a1000`, kèm chuỗi dim `L/4`, `h`, `L_c` và ghi chú tháo ván khuôn công xôn khi BT đạt `100% R28` (`TCVN 4453:1995`).
2. **Bộ 2 Tờ Kết cấu Cầu thang BTCT (`struct_details.py`)**:
   - *Tờ 1 — Mặt cắt Thép Bản thang & 3 Nút Cấu tạo Phóng đại*:
     - Vẽ `MC A-A` (vế chính `1:30`) và `MC B-B` (vế trên/chiếu nghỉ `1:30`) với **đa giác bậc thang + bản thang nghiêng đúng thứ tự đỉnh khép kín (0% tự cắt!)**, hatch BTCT, thanh chịu lực bụng `(1)(2)`, thanh lưng/mũ gối `(3)(4)(5)`, chấm thép phân bố ngang `Ø6/8a200`, chuỗi dim bề rộng bậc `250×...` và chiều cao vế.
     - Bên phải vẽ **3 khung nút phóng đại `1:10 / 1:15` có cấu tạo hình học khác biệt hoàn toàn** (đăng ký vùng `STAIR_NODE_1..3` cho `CanvasOpRecorder`):
       - `NÚT 1 - DẦM CHIẾU TỚI TRÊN (1:15)`: Tiết diện dầm trên `200×300` có đai + bản thang xiên đi lên từ góc dưới phải, thép bụng và thép mũ neo vào dầm `>= 30d`.
       - `NÚT 2 - GÓC GÃY BẢN THANG / CHIẾU NGHỈ (1:10)`: Giao diện góc lõm giữa bản nằm ngang và bản xiên lên (hatch BTCT), **2 thanh thép bụng/lưng cắt chéo qua nhau neo thẳng sang vùng nén `>= 30d`** (tuyệt đối không uốn liền góc lõm gây bung lớp bảo vệ!).
       - `NÚT 3 - DẦM / ĐÀ KIỀNG CHÂN THANG (1:15)`: Bản thang xiên từ góc trên trái đáp xuống dầm chân thang/đà kiềng bên dưới + thép neo `>= 30d`.
     - Góc dưới trái đặt **Bảng Thống kê Cốt thép Cầu thang** (`(1)..(9), PB` + tổng `kg`).
   - *Tờ 2 — Mặt bằng Kết cấu Cầu thang `1:20`*:
     - Chiếu bằng 2 vế + chiếu nghỉ, bố trí thanh thép dọc lớp dưới (đỏ) & lớp trên/mũ gối (xanh) + thép ngang phân bố `Ø6/8a200`, vết cắt `A-A`, `B-B`, chuỗi dim 2 phương và thuyết minh kiểm tra sơ bộ bản thang.
3. **Tờ Lanh tô – Bổ trụ – Giằng tường (`struct_details.py`)**:
   - Trên trái: **Bảng Thống kê Lanh tô `LT1..LTn`** tự tính từ `spec["openings"]` + thuyết minh nguyên tắc gối lanh tô `>= 250mm`.
   - Dưới trái: Mặt đứng lanh tô điển hình `1:50` trên mảng tường gạch hatch + Mặt cắt đứng `1:20` qua lanh tô & khuôn cửa.
   - Cột phải: Các thẻ mặt cắt `MC LT1..LT3` (`1:10`) + **Bảng Bổ trụ – Giằng tường (`BT1, BT2, GT1, GT2`)** + Mặt bằng `1:10` bổ trụ `BT1 (200×200)` và `BT2 (200×100)` kẹp giữa 2 đoạn tường gạch hatch có râu thép `Ø6a500` neo vào tường `250mm`.
4. **Tờ Kết cấu Bể tự hoại 3 Ngăn BTCT (`struct_details.py`)**:
   - Mặt cắt dọc `1:20` (đáy BTCT + lót B10, thành xây gạch đặc `220` trát chống thấm + giằng đỉnh BTCT + nắp đan BTCT + vách ngăn `110` có lỗ thông `200×200`, ống vào `D110`, ống ra `D90`, ống thông hơi `D60`, nắp thăm `600×600`, mực nước xanh), Mặt cắt ngang `1:25`, Mặt bằng 3 ngăn `1:20`, 2 hình trích chi tiết cổ ống vào/ra `1:20`, và **Bảng Thống kê Cốt thép Bể phốt `(1)..(6)`**.
5. **Bộ Tờ Kết cấu Mái Thích ứng (`struct_details.py`)**:
   - *Nhánh A (Khi `roofType` là mái tôn / mái ngói / có hệ kèo xà gồ)*: Sinh **2 tờ** chuẩn `KC-33, KC-34` mẫu:
     - Tờ 1: Mặt bằng Kèo – Xà gồ `1:70` (xoay ngang A3, đủ bóng trục + bước kèo + bước xà gồ + mũi tên hướng dốc `i%`) + Bảng cấu tạo lớp mái + Bảng thống kê thép hộp (`kg`) + Bảng kiểm tra sơ bộ ứng suất/độ võng TCVN 2737:2023 & TCVN 5575:2024 (đóng nhãn tham khảo sơ bộ).
     - Tờ 2: Mặt cắt dọc kèo `1:50` trên hệ tường thu hồi/dầm mái + **Chi tiết 1: Liên kết Chân kèo bản mã `PL100×100×6` & bu lông nở `M12×110` (`1:5`)** + **Chi tiết 2: Liên kết Xà gồ trên Kèo & sóng tôn vít tự khoan (`1:2`)**.
   - *Nhánh B (Khi `roofType` là mái bằng BTCT)*: Sinh **1 tờ** Chi tiết Kết cấu Sê nô thu nước mái, Tường thu hồi/Lan can mái BTCT & Dầm/Bệ đỡ Bồn nước – NLMT (`1:15 / 1:20`, đủ hatch BTCT/chống thấm + cốt thép + dim).
6. **Bảng Thống kê Cốt thép 2 Cột (`struct_bbs_sheets.py` — `KC-35..`) & Tờ Tổng hợp Bê tông – Cốt thép 4 Vùng (`KC-NN`)**:
   - `KC-35..`: Chia trang A3 thành **2 khung bảng BBS song song** (trái `482pt`, phải `482pt`, cách nhau `14pt`), chèn dòng băng tiêu đề nhóm cấu kiện màu xanh nhạt (`MÓNG M1 - SL cấu kiện: 2`, `CỘT C1...`), vẽ hình dạng thanh thép uốn vector sắc nét kèm số đo từng cạnh ngay trên thanh. Bảo toàn nguyên vẹn watermark & banner `NULL != 0` khi `bbs_approved=False`.
   - `KC-NN` (Tờ cuối): Dựng đủ **4 vùng Dashboard** (Bảng Thống kê Bê tông `m³`, Ma trận Cốt thép `Cấu kiện × Đường kính Ø (kg)`, Bảng Chỉ tiêu Kinh tế – Kỹ thuật & Trạng thái Hợp đồng `Null != 0`, và Biểu đồ thanh ngang Khối lượng Thép theo Cấu kiện `kg / %`).

---

## 5. Quy trình Nghiệm thu Khép kín (Quantitative + Visual Proof)

> **Lưu ý môi trường**: `.venv` của `ai-architect-backend` **không cài `pytest`** — luôn chạy bằng `.venv/bin/python -m unittest <path> -v` từng file độc lập trong tiến trình riêng để tránh lỗi teardown C++ của `OCP`/`ifcopenshell`.

### 5.1. Cổng Kiểm thử Tự động Bắt buộc (9 Suites)

```bash
cd /mnt/2d4726e7-046b-47c7-b9a9-d2a9cc0cfc8d/Work/AIComputeFabric/ai-architect-backend

# 1. Bộ test Kết cấu (bao gồm toàn bộ 8 cổng hình học/tọa độ Phase 1, chế độ PRELIM + APPROVED & cold SLA < 2.0s)
PYTHONUNBUFFERED=1 DOSSIER_FAST_VECTOR_3D=1 .venv/bin/python -m unittest tests/test_struct_dossier_sheets.py -v
PYTHONUNBUFFERED=1 DOSSIER_FAST_VECTOR_3D=1 .venv/bin/python -m unittest tests/test_struct_shop_drawings_s100.py -v
PYTHONUNBUFFERED=1 DOSSIER_FAST_VECTOR_3D=1 .venv/bin/python -m unittest tests/test_ai_architect_structure_invariants.py -v
PYTHONUNBUFFERED=1 DOSSIER_FAST_VECTOR_3D=1 .venv/bin/python -m unittest tests/test_ai_architect_bvtc_detailing_upgrade.py -v

# 2. Bộ test Chất lượng Hồ sơ Tổng hợp & Liên bộ môn (bắt buộc xanh 100%, BOQ 0 VND drift)
PYTHONUNBUFFERED=1 DOSSIER_FAST_VECTOR_3D=1 .venv/bin/python -m unittest tests/test_dossier_quality_gates.py -v
PYTHONUNBUFFERED=1 DOSSIER_FAST_VECTOR_3D=1 .venv/bin/python -m unittest tests/test_arch_dossier_sheets.py -v
PYTHONUNBUFFERED=1 DOSSIER_FAST_VECTOR_3D=1 .venv/bin/python -m unittest tests/test_ai_architect_openbim_sync_benchmark.py -v
PYTHONUNBUFFERED=1 DOSSIER_FAST_VECTOR_3D=1 .venv/bin/python -m unittest tests/test_mep_shop_drawings_emp.py -v
PYTHONUNBUFFERED=1 DOSSIER_FAST_VECTOR_3D=1 .venv/bin/python -m unittest tests/test_boq_dossier_sheets.py -v
```

### 5.2. Đo Thực tế SLA Render Tờ Đơn (`< 2.0s` Cold & `< 1.0s` Warm)
Executor Agent bắt buộc chạy benchmark và báo cáo số đo thực tế cho tối thiểu 8 tờ đại diện đủ mọi nhóm (`KC-00`, `KC-02`, `KC-04`, Tờ Chi tiết Móng, Tờ Cột dọc, Tờ MB Thép sàn 2 lớp, Tờ Khai triển Dầm, Tờ Cầu thang, Tờ BBS, Tờ Tổng hợp `KC-NN`) ở cả 2 chế độ:
- `cold direct_render + PNG (130 DPI)` < `2.0s` / tờ (`0` trang stub `"CHẾ ĐỘ XEM NHANH"`).
- `warm cache_extract + PNG (130 DPI)` < `1.0s` / tờ.

### 5.3. Kiểm tra Trực quan Bắt buộc qua `pdftoppm` (`140 DPI`) + `read_file`
Sau khi xuất `Ho_So_Ban_Ve_Ket_Cau_A3.pdf` và `Ho_So_Tron_Bo_A3.pdf`, Executor Agent bắt buộc rasterize ra PNG 140 DPI và gọi `read_file` soi trực tiếp bằng mắt **12 nhóm trang**:
1. `KC-00` & `KC-01` (Bìa TOC 2 cột tuần tự `KC-00..KC-NN` + thumbnail 3D, `TỜ SỐ: 1/N`; Tờ Ghi chú chung 2 cột 10 mục cân đối).
2. `KC-02` & `KC-03` (5 bảng hướng dẫn + bảng neo/nối + 4 sơ đồ nút có dim; Phối cảnh 3D khung BTCT khối đặc có sàn/lỗ thang/bản thang).
3. `KC-04`, `KC-05` & `KC-06` (MB Móng – Đà kiềng xoay ngang chuẩn A3, đủ 8 đài móng đúng tọa độ, đủ bóng trục 4 phía, đủ bảng móng/đà kiềng; Lưới thẻ `MC ĐÀ KIỀNG 1:10`; 3D Hệ móng – đà kiềng).
4. Chi tiết Móng `1:25` & `3D Thép Móng` (phân biệt rõ móng lệch tâm sát `RANH ĐẤT` vs móng đúng tâm, đủ chuỗi dim + hatch đất/cát/lót B10 + bóng số `①..⑧`; 3D lồng thép có bao hình BT mờ).
5. Tờ Móng xây/đá hộc dưới tường (MC hình thang `1:20` + góc L / giao T `1:25` + sơ đồ tuyến).
6. Bộ Cột (`MB Định vị cột` gán đúng mã `C1..Cn` trên nền tường mờ + `Thẻ MC cột theo tầng` + `Mặt đứng dọc các nhóm cột 1:50` có dim cao độ và MC chữ nhật đúng tỷ lệ `b×h`).
7. Bộ Mặt bằng Kết cấu Dầm – Sàn & Thép Sàn 2 Lớp (`SÀN TẦNG 2` và `SÀN TẦNG MÁI` — dầm 2 nét, lỗ `THÔNG TẦNG`, từng ô sàn có thanh dưới `(1)(2)` + mũ gối `L/4` `(3)(4)` + thép dưới tường + MC dưới tường `1:20`).
8. Tờ Khai triển Dầm Dọc & Mặt cắt Gối/Nhịp (`3` dầm/tờ, đủ chuỗi dim nhịp/cắt thép, `MC 1-1` & `MC 2-2` có cánh sàn và số chấm thép khớp 100% chữ tính toán).
9. Tờ Sàn Công xôn `1:10` & Bộ 2 Tờ Cầu thang BTCT (đa giác bậc thang chuẩn không tự cắt, 3 nút `NÚT 1 / NÚT 2 / NÚT 3` khác nhau thật, bảng thép thang + `MB Kết cấu thang 1:20`).
10. Tờ Lanh tô – Bổ trụ – Giằng tường & Tờ Bể tự hoại 3 ngăn BTCT (đủ hình chiếu, hatch, cổ ống và bảng thép bể).
11. Bộ Tờ Kết cấu Mái (2 tờ Kèo – Xà gồ + bản mã `1:5 / 1:2` với nhà mái tôn/ngói, hoặc tờ Kết cấu mái bằng BTCT với nhà mái bằng).
12. Tờ BBS 2 Cột (`KC-35..`) & Tờ Tổng hợp Bê tông – Cốt thép 4 Vùng (`KC-NN`, kiểm tra cả bản `PRELIM` có watermark `NULL != 0` và bản `APPROVED` sau khi kỹ sư ký duyệt).

---

## 6. Checklist Thẩm định dành cho Reviewer Agent

- [ ] **RC-1 (Red-First Proof)**: Executor đã chạy `audit_struct_dossier_semantics` ở Phase 1 trên baseline cũ và ghi nhận bằng chứng **test báo ĐỎ** (bắt đúng lỗi chập móng `(0,0)`, lỗi `1/1`, lỗi 4 khung rỗng `KC-30`, lỗi 3 nút thang trùng hình, lỗi cold-render stub) trước khi sửa code Phase 2–5 chưa?
- [ ] **RC-2 (Zero Coordinate Collapse & Proper Landscape Framing)**: Đã sửa dứt điểm lỗi `coord_mm` vs `pos_mm` và `rect_mm` vs `center_mm` trên mọi mặt bằng & phối cảnh 3D chưa? Mặt bằng nhà phố dài đã xoay ngang A3 kèm đủ bóng trục 4 phía + dim 3 lớp chưa?
- [ ] **RC-3 (Canonical `KC-00..KC-NN` & Exact `X/N` Page Numbers)**: Mọi trang đã mang duy nhất 1 mã tuần tự `KC-00 .. KC-NN`, ô `TỜ SỐ` in đúng `1/N .. N/N` (hết sạch lỗi `1/1` và nguy cơ đụng mã), TOC `KC-00` khớp `1:1` từng tờ, đồng thời `test_struct_shop_drawings_s100.py` và `test_ai_architect_openbim_sync_benchmark.py` vẫn PASS 100%?
- [ ] **RC-4 (True Structural Floor Semantics & Rebar Dot Parity)**: Mặt bằng dầm sàn đã phủ đúng các cốt sàn treo `SÀN TẦNG 2 .. SÀN TẦNG MÁI` (không còn gọi nhầm `"SÀN TẦNG 1"`) chưa? Số chấm thép vẽ trong mặt cắt dầm gối/nhịp đã khớp chính xác 100% với số lượng thanh thép tính toán chưa?
- [ ] **RC-5 (100% Elimination of Placeholder Boxes)**: Đã xóa bỏ hoàn toàn 4 khung chữ nhật rỗng trên `KC-30` và 3 nút trùng nhau / đa giác tự cắt trên `KC-28`, thay bằng đầy đủ Công xôn `1:10`, Cầu thang 2 tờ (3 nút khác mã băm), Lanh tô – Bổ trụ tự động, Bể tự hoại 3 ngăn, và Kết cấu Mái thích ứng chưa?
- [ ] **RC-6 (Zero Hardcoded Rules & Strict `Null != 0` Contract Safety)**: Mọi hằng số TCVN đã đọc từ `structural_design_rules.json` chưa? Tổng khối lượng ma trận thép `KC-NN` khớp `0.0 kg` với tổng BBS chưa? Và `estimate.json` giữ nguyên `0 VND` sai lệch (`rebar == None` khi chưa duyệt BBS) chứ?
- [ ] **RC-7 (`< 2.0s` Single-Sheet Cold SLA & Zero Ledger Defects)**: `_render_single_direct_pdf` đã render trực tiếp 100% tờ `KC-00..KC-NN` `< 2.0s` không rơi vào stub `"CHẾ ĐỘ XEM NHANH"`, và `DrawBoxLedger` báo `0` overlap / `0` overflow trên toàn bộ trang?
- [ ] **RC-8 (Clean-Room White-Label & 12-Group Visual Proof)**: Không dính bất kỳ dấu vết thương hiệu nào của `ho-so-mau/`, và có đủ bằng chứng `read_file` kiểm tra trực quan 12 nhóm trang PNG ở 140 DPI?
