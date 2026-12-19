# Kế hoạch & Đặc tả Kỹ thuật Hoàn thiện Hồ sơ Bản vẽ Thi công Phần Kiến trúc (`Ho_So_Ban_Ve_Kien_Truc_A3.pdf`) — Bản Hiệu đính v2.0 (Red-First & Zero-Hardcode)

> **Trạng thái tài liệu**: **v2.0 — Đã tích hợp đầy đủ phản biện kỹ thuật của Reviewer Agent & kiểm chứng thực nghiệm trên commit `702c14a`**.
>
> **Mục đích**: Playbook kỹ thuật tự chứa dành cho **Reviewer Agent** và **Executor Agent** để nâng cấp dứt điểm **Phần Hồ sơ Kiến trúc (`KT-01` → `KT-NN`)** của `AI Architect` đạt độ sâu cấu tạo, tính nhất quán ký hiệu và chuẩn đồ họa tương đương hồ sơ mẫu `ho-so-mau/HO_SO_1_KIEN_TRUC_1526.pdf` (121 trang A3 ngang), đồng thời **tuân thủ tuyệt đối Sovereign Agent-First Rule (`AGENTS.md`)**.
>
> **Phạm vi ưu tiên**: Hoàn thành xuất sắc `Ho_So_Ban_Ve_Kien_Truc_A3.pdf` trước; bảo toàn 100% tương thích ngược với `Ho_So_Tron_Bo_A3.pdf`, Kết cấu (`KC`), Điện – Nước (`MEP`), Dự toán (`DT`, lệch `0 VND`) và các bộ test hiện có.

---

## Tóm tắt Các Cải tiến Trọng yếu trong Bản v2.0 (Theo Phản biện Kỹ thuật)

1. **Đảo thứ tự sang Red-First Geometry TDD (Cổng Kiểm định Hình học làm ĐẦU TIÊN — Phase 1)**:
   - Không kiểm tra kiểu hời hợt `"có chữ CT1, CT2, CT3"` (vốn vẫn cho hình giữ chỗ lọt qua). Bổ sung bộ ghi lệnh vẽ vector theo vùng (`CanvasRegionOpHasher`) để kiểm chứng bằng **mã băm hình học**: `hash(CT1) != hash(CT2) != hash(CT3)`, khác hệ cửa (`Nhôm` vs `Gỗ` vs `WPC`) phải khác hình mặt cắt, cửa sổ (`sill_mm > 0`) cấm có cung mở cửa đi chạm sàn, và tham chiếu chéo phải khớp **đúng `kind` của tờ đích**. Bắt buộc chứng minh bộ test mới **báo ĐỎ trên baseline `702c14a`** trước khi sửa code vẽ.
2. **Chuẩn hóa Đánh số Tờ Liên tục `KT-01 .. KT-NN` & Xóa Mã Kép (Phase 2)**:
   - Xử lý triệt để 4 lỗi đánh số trên PDF thật: (a) Tờ mặt đứng/mặt cắt bị in hai mã `"KT-33 (KT-05)"`, `"KT-39 (KT-06)"` do `sheet_kit.py:676` + `arch_sheets.py:995,1046`; (b) Tờ mái mang mã `"KT-02B"` nằm lạc ở trang 32 (`arch_sheets.py:163,901`); (c) Mã phi chuẩn `"KT-05-ISO"`, `"KT-06-COLOR"` (`arch_sheets.py:128-129`); (d) `KT-37` và `KT-38` trùng tiêu đề bên trong (`arch_sheets.py:1031-1033`).
   - Giữ cầu nối tương thích ngược chỉ ở tầng Python metadata `res["sheet_scale_log"]` để không gãy `tests/test_ai_architect_openbim_sync_benchmark.py:109-111`.
3. **Đưa 100% Ngưỡng Thiết kế & Gom nhóm Cửa ra JSON Có Nguồn Tham chiếu (Phase 2 — Tuân thủ TC-1)**:
   - Không ghi cứng các ngưỡng (`2450`, `1850`, `2200..2800`, `-20/-50`, `+1050`, `200/100`, dung sai gom mã cửa) trong Python. Toàn bộ đặt trong khối `"design_rules"` của `door_profiles.json` (cho phép ghi đè qua `spec["opening_design_rules"]`).
   - Bổ sung trường `"catalog_source"`, `"edition_note"`, `"is_reference_weight": true` cho `weight_kg_m` và `section_dims_mm`; in rõ nhãn **"Khối lượng thanh tham khảo theo catalog hệ profile (chưa tính hao hụt cắt)"** trên bản vẽ.
   - Gom nhóm mã cửa `Đn/Sn` **không tách mã theo bề dày tường** (tránh nổ số lượng mã cửa); có tham số dung sai `grouping_dim_tol_mm` cấu hình được trong JSON.
4. **Tái sử dụng Thư viện `arch_libraries/families/` thay vì Vẽ tay Nguồn Hình học Thứ hai cho 4 Vách WC (Phase 4)**:
   - Kiểm chứng thực tế cho thấy `families/manifest.json` đã khai báo `front_2d` / `side_2d` (`blocks/san_toilet_1pc_305_front.svg`, `san_lavabo_cab_front.svg`, `san_shower_glass_front.svg`, `dr_single_900_front.svg`), **nhưng nội dung các file `.svg` đó hiện đang là cùng 1 hình chữ nhật giữ chỗ 1 dòng** (`<rect x="10" y="12" .../><line x1="10" y1="34" .../>`).
   - Giải pháp chuẩn Single Source of Truth: **Nâng cấp trực tiếp các file `blocks/*_front.svg` & `*_side.svg` lên LOD-350** và viết 1 hàm render SVG-sang-ReportLab dùng chung `draw_family_svg_pdf(...)` trong `cad_symbols_2d.py` để cả Web 2D, BIM Family và `WC_WALLS` PDF đọc chung một nguồn duy nhất.
5. **Số đo Benchmark Thực tế `< 2.0s` cho Render 1 Tờ & Vá Lỗ hổng Cold-Start `master_assembler.py`**:
   - Đã đo thực nghiệm trên máy hiện tại và phát hiện lỗ hổng cold-render cho nhóm `G1`, `G3`, `ROOF`, `FURN_SCHED` trong `master_assembler.py:513-574` (chi tiết tại Mục 1.3).
6. **Sắp xếp lại Thứ tự 5 Phase theo Giá trị Cốt lõi & Rủi ro Kỹ thuật**:
   `Phase 1 (Cổng Kiểm định Hình học Red-First)` → `Phase 2 (Chuẩn hóa Mã tờ + JSON Rules + Hatch/Dim Kit)` → `Phase 3 (Chi tiết Cửa — Trọng tâm số 1)` → `Phase 4 (Mặt bằng, Mặt đứng, WC SVG & Chi tiết cấu tạo)` → `Phase 5 (Bìa KT-01, Trang Ký hiệu KT-02 & Cổng Hàng rào)`.

---

## Mục lục

1. [Mốc Đo Thực nghiệm (Baseline Benchmarks) & Bất biến Kiến trúc](#1-mốc-đo-thực-nghiệm-baseline-benchmarks--bất-biến-kiến-trúc)
2. [Báo cáo Kiểm toán Chi tiết: Hiện trạng Commit `702c14a` vs. Hồ sơ Mẫu `1526`](#2-báo-cáo-kiểm-toán-chi-tiết-hiện-trạng-commit-702c14a-vs-hồ-sơ-mẫu-1526)
3. [Kiến trúc Đích: JSON-Driven Rules, Canonical Numbering & Single-Source Family SVGs](#3-kiến-trúc-đích-json-driven-rules-canonical-numbering--single-source-family-svgs)
4. [Lộ trình Triển khai 5 Phase (Đã Sắp xếp Lại Theo Thứ tự Red-First)](#4-lộ-trình-triển-khai-5-phase-đã-sắp-xếp-lại-theo-thứ-tự-red-first)
   - [Phase 1: Cổng Kiểm định Hình học & Ngữ nghĩa (`CanvasRegionOpHasher` + Red-First Tests)](#phase-1-cổng-kiểm-định-hình-học--ngữ-nghĩa-canvasregionophasher--red-first-tests)
   - [Phase 2: Chuẩn hóa Mã tờ `KT-01..KT-NN`, Đưa Quy tắc Cửa sang JSON Có Nguồn & Bộ Hatch/Dim TCVN](#phase-2-chuẩn-hóa-mã-tờ-kt-01kt-nn-đưa-quy-tắc-cửa-sang-json-có-nguồn--bộ-hatchdim-tcvn)
   - [Phase 3: Engine Thống kê & Chi tiết Cửa Đi – Cửa Sổ Tham số (`arch/dossier/opening_details.py`)](#phase-3-engine-thống-kê--chi-tiết-cửa-đi--cửa-sổ-tham-số-archdossieropening_detailspy)
   - [Phase 4: Mặt bằng Chuyên đề, Mặt đứng/Khai triển Tường, Tái sử dụng `front_2d` SVG cho WC & Chi tiết Cấu tạo](#phase-4-mặt-bằng-chuyên-đề-mặt-đứngkhai-triển-tường-tái-sử-dụng-front_2d-svg-cho-wc--chi-tiết-cấu-tạo)
   - [Phase 5: Tờ Bìa `KT-01` (TOC 2 Cột + 3D), Tờ Ký hiệu Đồ họa `KT-02` & Bộ Cổng – Hàng rào](#phase-5-tờ-bìa-kt-01-toc-2-cột--3d-tờ-ký-hiệu-đồ-họa-kt-02--bộ-cổng--hàng-rào)
5. [Quy trình Nghiệm thu Khép kín (Quantitative + Visual Proof)](#5-quy-trình-nghiệm-thu-khép-kín-quantitative--visual-proof)
6. [Checklist Thẩm định dành cho Reviewer Agent](#6-checklist-thẩm-định-dành-cho-reviewer-agent)

---

## 1. Mốc Đo Thực nghiệm (Baseline Benchmarks) & Bất biến Kiến trúc

### 1.1. Tệp Tham chiếu Bắt buộc
- Quy tắc hệ thống: `AGENTS.md`, `.agents/rules/ai-architect-codebase-conventions.md`, `docs/CONSTRUCTION_DOSSIER_UPGRADE_SPEC.md`.
- Hồ sơ mẫu chuẩn đích: `ho-so-mau/HO_SO_1_KIEN_TRUC_1526.pdf` (121 trang A3 ngang `420×297mm` = `1190.55 × 841.89 pt`).
- Mã nguồn Phần Kiến trúc (`ai-architect-backend/src/ai_architect_backend/`):
  - `arch/dossier/sheet_kit.py` (1,475 dòng)
  - `arch/dossier/arch_sheets.py` (1,149 dòng)
  - `arch/dossier/arch_details.py` (881 dòng)
  - `arch/dossier/master_assembler.py` (748 dòng)
  - `arch/dossier/render_bridge.py` & `arch/dossier/_blender_dossier_worker.py` (Giữ nguyên pipeline Cycles OPTIX 3D cutaways đã nghiệm thu ổn định)
  - `arch/cad_symbols_2d.py` (683 dòng), `arch/drawings_2d.py`, `arch/elevations_2d.py`, `arch/bim_families.py`
  - `arch_libraries/catalog/door_profiles.json` (86 dòng) & `arch_libraries/families/manifest.json` + `blocks/*.svg`

### 1.2. Số đo Hiệu năng Thực tế trên Commit `702c14a` (Baseline Đã Đo)

| Hạng mục đo (với `DOSSIER_FAST_VECTOR_3D=1`) | Kết quả Đo Thực tế | Nhận xét & Yêu cầu Kỹ thuật |
|---|---|---|
| `tests/test_arch_dossier_sheets.py` (2 tests) | `~29s` (`2/2 OK`) | Tạo dự án mới từ `aa_intake` + xuất full PDF 3 tầng. |
| `tests/test_dossier_quality_gates.py` (6 tests) | `~33s` (`6/6 OK`) | Bao gồm mutation tests khung tên/đè chữ + ghép tổng 4 bộ môn. |
| `render_single_sheet` (Warm `cache_extract`, chỉ PDF) | `0.047s – 0.181s` | Trích trang từ PDF đã build khi `pdf_mtime >= spec_mtime`. |
| `render_single_sheet` (Warm `cache_extract` + `pdftoppm` PNG 130 DPI) | `0.236s – 0.419s` | Đạt sâu dưới ngưỡng `< 2.0s`. |
| `_render_single_direct_pdf` (Cold start không cache: `KT-02`, `KT-11`, `KT-41`, `KT-59`) | `0.252s – 0.309s` (PDF) / `~0.50s` (+PNG) | **Phát hiện lỗ hổng ở `master_assembler.py:513-574`**: Nhánh cold-render hiện mới xử lý `KT-00`, `KT-01/02`, `G2` (trừ `FURN_SCHED`, `ROOF`), `G4`, `G5`. Nếu gọi cold-render cho `G1` (`KT-03..08`), `G3` (`ELEV`, `WALL_SEC`, `SECTION`) hoặc `ROOF`, hàm rơi xuống trang giả 2 dòng chữ `"CHẾ ĐỘ XEM NHANH"`! **Bắt buộc vá lỗ hổng này ở Phase 2** và đo lại toàn bộ nhóm `G0..G5` đều `< 2.0s`. |

### 1.3. Năm Bất biến Kiến trúc
1. **100% Data-Driven & Zero Magic Thresholds**: Mọi kích thước công trình đọc từ `design_spec.json`; mọi quy tắc suy diễn cấu tạo cửa/tường đọc từ JSON cấu hình (`door_profiles.json`), không hardcode ngưỡng số học trong Python.
2. **One Source of 2D/3D Family Geometry**: Mọi hình chiếu mặt bằng & mặt đứng thiết bị vệ sinh / cửa nội thất dùng chung `arch_libraries/families/` qua `bim_families.py` + `cad_symbols_2d.py`.
3. **One Canonical Sheet Code Per Page**: Mỗi trang PDF Kiến trúc chỉ mang **duy nhất một mã hiệu tuần tự `KT-01 .. KT-NN`** khớp số thứ tự tờ `1/NN .. NN/NN`.
4. **White-Label Clean-Room**: Tuyệt đối không sao chép tên thương hiệu, logo, hotline hay watermark từ `ho-so-mau/`.
5. **Zero Overlap / Zero Overflow / Zero Cross-Discipline Regression**: `DrawBoxLedger` đạt `0` lỗi trên 100% trang; giữ xanh toàn bộ test `KC`, `MEP`, `BOQ (0 VND)` và `2D↔3D Parity`.

---

## 2. Báo cáo Kiểm toán Chi tiết: Hiện trạng Commit `702c14a` vs. Hồ sơ Mẫu `1526`

| STT | Hạng mục / Tệp & Dòng Code Chính xác | Hiện trạng Lỗi trên Bản Xuất Thật (`702c14a`) | Chuẩn Đích (`HO_SO_1_KIEN_TRUC_1526.pdf`) |
|---:|---|---|---|
| **1** | **Cổng Kiểm định QA bị lọt lỗi**<br>`tests/test_arch_dossier_sheets.py:56-104`<br>`master_assembler.py:664-745` | Test chỉ kiểm tra sự tồn tại chuỗi văn bản (`"KT-01"`, `"CHI TIẾT CỬA Đ1"`...) và `DrawBoxLedger`. Do đó hình giữ chỗ, cửa sổ vẽ cung mở cửa đi, vết cắt trỏ nhầm tờ mặt đứng và mã tờ kép đều lọt qua `OK`. | Cổng QA phải kiểm định **mã băm lệnh vẽ hình học theo từng khung chi tiết**, kiểm tra **kiểu tờ đích của tham chiếu chéo**, và kiểm tra **tính tuần tự 1-mã/1-tờ**. |
| **2** | **Hệ thống Đánh số Tờ Lộn xộn & Mã Kép**<br>`sheet_kit.py:676`<br>`arch_sheets.py:128-129, 163, 901, 995, 1046, 1016-1039` | • Trang 33 in `"KT-33 (KT-05)"`, trang 39 in `"KT-39 (KT-06)"` trong ô `BẢN VẼ SỐ`.<br>• Tờ mái mang mã `"KT-02B"` nhưng nằm ở trang 32.<br>• Tờ 5, 6 mang mã phi chuẩn `"KT-05-ISO"`, `"KT-06-COLOR"`.<br>• `KT-37` và `KT-38` in trùng hệt tiêu đề trong khung vẽ (`"KHAI TRIỂN MẶT CẮT TƯỜNG MẶT TIỀN"` & `"CHI TIẾT CẤU TẠO LAM & GỜ MẶT TIỀN"`). | Đánh số liên tục, đơn nhất từ `KT-01` → `KT-NN` (tờ số `k/NN` có mã đúng `KT-{k:02d}`). Mỗi tờ `WALL_SEC` có tiêu đề và nội dung mặt cắt riêng biệt. |
| **3** | **Chi tiết Cửa Đi – Cửa Sổ Sơ sài & Placeholder**<br>`arch_details.py:257-329, 751-870`<br>`door_profiles.json:1-86` | • `KT-59..70`: 3 ô nút `1:2.5` dưới phải (`arch_details.py:856-868`) vẽ **cùng 1 hình chữ nhật lồng nhau giống hệt nhau 100%** cho cả Khung bao, Khung cánh lẫn Ngưỡng của mọi hệ cửa.<br>• Mặt đứng chỉ có 1–4 ô xanh gạch chéo chữ X, thiếu khung/cánh/ô fix/pano/tay nắm/bản lề, thiếu dim 2 lớp Thông thủy – Phủ bì & vết cắt `A-A`/`B-B`.<br>• `MC A-A` / `MC B-B` trống rỗng, không có tường gạch hatch hai bên, không lanh tô, không ngạch đá; **cửa sổ `S7` (`KT-70`) bị vẽ cung mở cửa đi sát sàn** (`arch_details.py:819-824`).<br>• Bảng thanh nhôm chưa tính chiều dài `m` & tổng `kg/bộ`, chưa ghi nguồn tham khảo catalog. | Như `KT-111..121` mẫu: Bảng cửa 11 cột có hình mặt đứng chuẩn; mỗi mã cửa 1 tờ gồm Mặt đứng 2 lớp dim + `MC A-A` (cắt bằng có tường hatch, khung, cánh mở/ray trượt) + `MC B-B` (cắt đứng có lanh tô, bậu cửa sổ vát dốc hoặc ngạch đá âm `-20/0`) + bảng khối lượng thanh tham khảo + **3 nút cấu tạo phóng đại khác biệt thật `CT1 Đầu cửa`, `CT2 Chân/Bậu cửa`, `CT3 Khung đứng`**. |
| **4** | **Lệch Mã Cửa & Sai Tham chiếu Chéo trên Mặt bằng**<br>`arch_sheets.py:267-354, 714-866` | • `KT-11` không có bong bóng mã cửa `(Đ1)/(S1)` tại các lỗ mở.<br>• Bảng tờ `KT-16` (`arch_sheets.py:849`) in ID nội bộ bị cắt cụt `str(o.get("id",""))[:14]` (`D-F1-FRONT-DOO`) thay vì mã `Đ1..Đn / S1..Sn`.<br>• Vết cắt trên `KT-11` (`arch_sheets.py:814`) ghi cứng `"1-1"` → `"KT-35"` (trỏ nhầm vào tờ Mặt đứng sau!).<br>• Mặt bằng bị dồn lệch trái (`plan_w=570..670pt`), tường cắt chưa hatch gạch `45°`, thiếu mũi tên hướng nhìn mặt đứng 4 phía, khung trích WC và điểm đặt gạch `⊕`. | Đồng nhất 1 mã `Đn/Sn` trên toàn bộ MB KT, MB Định vị cửa, Mặt đứng, Bảng cửa và Chi tiết cửa. Vết cắt, mũi tên mặt đứng và khung trích WC tra cứu động từ `plan`. Tường cắt hatch gạch `45°` TCVN, bố cục cân đối kèm hộp chú thích tại chỗ. |
| **5** | **Khai triển Tường, 4 Vách WC & Chi tiết Cấu tạo**<br>`arch_sheets.py:1016-1040`<br>`arch_details.py:357-720`<br>`families/blocks/*_front.svg` | • `WALL_SEC` lặp cứng `for fl_i in range(3)` (`arch_sheets.py:1022`), không đọc `spec["storeys"]`.<br>• `WC_WALLS` (`arch_details.py:432-480`) chỉ vẽ lưới gạch trống, chưa chiếu thiết bị lên 4 vách; trong khi các file `families/blocks/*_front.svg` đang là hình chữ nhật stub.<br>• `STAIR_STEP`, `RAILING_STEPS`, `WP_*`, `CEIL_DETAIL` vẽ khối màu đặc đơn giản thiếu hatch TCVN và thiếu dim dày lớp. | `WALL_SEC` dựng động theo `storeys` + cao độ thật. `families/blocks/*_front.svg` nâng lên LOD-350 và chiếu tự động lên 4 vách `WC_WALLS` kèm dim cao độ. Các chi tiết cấu tạo có hatch đa lớp + dim chuẩn. |
| **6** | **Tờ Bìa `KT-01`, Ký hiệu `KT-02` & Cổng `KT-08`**<br>`arch_sheets.py:398-519, 675-699` | • `KT-01` bảng 1 cột tràn sang `KT-01B`, thiếu thumbnail phối cảnh 3D.<br>• `KT-02` (`arch_sheets.py:472-518`) chỉ có 4 hộp text gạch đầu dòng, không có nét mẫu, không có ô hatch, không có icon ký hiệu.<br>• `KT-08` chỉ có 4 cột chữ nhật xám + 2 cánh vàng trơ không kích thước. | `KT-01` TOC 2 cột gọn 1 trang + thumbnail 3D. `KT-02` đủ 4 cột đồ họa (6 nét mẫu TCVN 5570 + 12 ô hatch vector + 14 biểu tượng ký hiệu). Cổng – hàng rào tách 2 tờ kỹ thuật có MB mở cổng, MĐ nan cổng & MC móng rào `A-A`. |

---

## 3. Kiến trúc Đích: JSON-Driven Rules, Canonical Numbering & Single-Source Family SVGs

### 3.1. Schema Quy tắc Thiết kế & Nguồn Tham chiếu trong `door_profiles.json` (Không Hardcode trong Python)

Mở rộng `ai-architect-backend/src/ai_architect_backend/arch_libraries/catalog/door_profiles.json` thành 2 phần rõ ràng:

1. **Khối `"design_rules"` ở cấp root** (mọi hàm Python đọc qua `load_opening_design_rules(spec)` — cho phép `spec.get("opening_design_rules")` ghi đè từng trường nếu chủ đầu tư / Agent cấu hình khác):
   ```json
   "design_rules": {
     "rule_source": "TCVN 5671:2012 & Quy chuẩn cấu tạo cửa dân dụng Việt Nam (tham khảo thiết kế)",
     "grouping_dim_tol_mm": 0,
     "split_mark_by_wall_thickness": false,
     "default_ext_wall_thickness_mm": 200,
     "default_int_wall_thickness_mm": 100,
     "door_transom_min_height_mm": 2450,
     "door_transom_default_height_mm": 450,
     "window_transom_min_height_mm": 1850,
     "window_transom_default_height_mm": 400,
     "sidelight_width_range_mm": [2200, 2800],
     "sidelight_default_width_mm": 400,
     "multi_leaf_2_min_width_mm": 1200,
     "multi_leaf_4_min_width_mm": 2400,
     "door_handle_height_mm": 1050,
     "door_horiz_cut_height_mm": 1050,
     "wet_room_floor_drop_mm": 20,
     "balcony_floor_drop_mm": 30,
     "door_bottom_undercut_mm": 8,
     "granite_threshold_thickness_mm": 30
   }
   ```
   > **Giải quyết bài toán gom mã cửa (Điểm Reviewer lưu ý)**:
   > - `split_mark_by_wall_thickness = false` (mặc định): Hai bộ cửa cùng chủng loại và kích thước lắp trên tường `100` và `200` giữ **chung một mã hiệu** (không sinh mã thừa), nhưng đối tượng dữ liệu lưu danh sách `"wall_thicknesses_mm": [100, 200]` để tờ chi tiết vẽ theo bề dày tường phổ biến nhất và ghi chú rõ `"Áp dụng cho tường 100 / 200 mm"`.
   > - `grouping_dim_tol_mm`: Mặc định `0` (khác kích thước thật như `2325×2850` vs `2257×2850` phải tách mã `Đ1`, `Đ2` riêng để đặt hàng gia công không bị sai hụt ô chờ!); khi người dùng muốn gộp sai số làm tròn CAD (VD `±15mm`), chỉ cần chỉnh `spec["opening_design_rules"]["grouping_dim_tol_mm"] = 15`.

2. **Khối `"systems"` (5 hệ cửa chuẩn có nguồn gốc dữ liệu minh bạch)**:
   - Gồm: `xingfa_55_door`, `xingfa_55_window`, `xingfa_93_sliding` *(mới — cho cửa đi/cửa sổ lùa)*, `wood_engineered_door`, `wpc_waterproof_wc_door`.
   - Mỗi hệ bắt buộc có:
     - `"catalog_reference"`: VD `"Thông số mặt cắt & tỷ trọng tham khảo Catalogue Nhôm Xingfa Quảng Đông hệ 55 (6063-T5, dày 1.4–2.0mm) — Dung sai khuôn đùn ±5%"` (hoặc định mức khuôn gỗ / phôi WPC tiêu chuẩn).
     - `"weight_disclaimer"`: `"Khối lượng thanh tham khảo (chưa tính hao hụt cắt & phụ kiện; cân nghiệm thu theo thực tế nhà cung cấp)"`.
     - `"section_dims_mm"`: Kích thước hình học thật (`frame_depth`, `frame_face`, `sash_depth`, `sash_face`, `bead_w`, `bead_h`, `glass_thk`, `casing_trim_w`, `casing_trim_thk`, `chamber_count`, `track_count`) dùng để dựng `MC A-A`, `MC B-B` và 3 nút `CT1`, `CT2`, `CT3` theo đúng tỷ lệ milimét!

### 3.2. Quy tắc Đánh số Tờ Liên tục & Cầu nối Tương thích Ngược

1. **Trên PDF & `plan_arch_sheets(spec)`**:
   - Đánh số **tuần tự nghiêm ngặt `KT-01`, `KT-02`, ..., `KT-NN`** theo đúng thứ tự xuất hiện của trang (`page k` ⇔ `KT-{k:02d}`):
     - `KT-01`: Bìa & Danh mục bản vẽ (2 cột, chứa tới 88 tờ trên 1 trang; nếu `> 88` tờ thì trang 2 là `KT-02` Danh mục tiếp theo, trang Ký hiệu lùi thành `KT-03` — không dùng hậu tố chữ cái `KT-01B`, `KT-02B`, `-ISO`, `-COLOR`!).
     - Phối cảnh tách tầng: `KT-05` (thay cho `KT-05-ISO`); Mặt bằng phối màu: `KT-06` (thay cho `KT-06-COLOR`).
     - Mặt bằng mái: Nhận mã tuần tự đúng vị trí cuối Nhóm 2 (VD `KT-32` hoặc `KT-33`), kèm trường nội bộ `"legacy_alias": "KT-02B"`.
     - Mặt đứng chính & Mặt cắt đầu tiên: Nhận mã tuần tự đúng vị trí Nhóm 3 (VD `KT-34`, `KT-40`), kèm `"legacy_alias": "KT-05"` / `"KT-06"` **chỉ trong dictionary Python**, tuyệt đối **không truyền `legacy_code` vào ô `BẢN VẼ SỐ`** của `sheet_kit.py`!
2. **Tại `sheet_kit.py:676`**:
   - Đổi `code_disp = meta.code` (ô `BẢN VẼ SỐ` chỉ in duy nhất `meta.code`, xóa bỏ hoàn toàn cách ghép chuỗi `f"{meta.code} ({meta.legacy_code})"`).
3. **Cầu nối cho Test Legacy**:
   - Giữ đoạn nạp alias `"KT-02B"`, `"KT-05"`, `"KT-06"` vào danh sách trả về `res["sheet_scale_log"]` ở cuối `generate_arch_dossier_pdf` (`arch_sheets.py:1128-1132`) để `tests/test_ai_architect_openbim_sync_benchmark.py:109-111` tiếp tục xanh 100%.

---

## 4. Lộ trình Triển khai 5 Phase (Đã Sắp xếp Lại Theo Thứ tự Red-First)

### Phase 1: Cổng Kiểm định Hình học & Ngữ nghĩa (`CanvasRegionOpHasher` + Red-First Tests)

> **Nguyên tắc bắt buộc**: Thực hiện Phase 1 **trước tiên**, chạy bộ test mới trên mã nguồn hiện tại (`702c14a`) để xác nhận **các test mới bắt đúng lỗi và báo ĐỎ (FAIL)**, sau đó mới tiến hành sửa code ở Phase 2–5 để chuyển sang XANH (PASS).

#### 1.1. Bộ Ghi Nhận Lệnh Vẽ Hình Học Theo Vùng (`arch/dossier/sheet_kit.py`)
- Mở rộng `attach_ledger(c)` (hoặc gắn kèm `CanvasOpRecorder` nhẹ vào ReportLab `Canvas` monkey-patch sẵn có tại `sheet_kit.py:301-325`):
  - Ghi lại danh sách các nguyên tố hình học không phải chữ (`op_type`: `"rect"`, `"roundRect"`, `"line"`, `"circle"`, `"path"`, tọa độ bounding/vertices của từng lệnh trên trang `current_page`).
  - Cung cấp phương thức `ledger.region_geometry_signature(page_idx: int, rect: tuple[float, float, float, float]) -> dict[str, Any]`:
    - Lọc tất cả nguyên tố hình học có tâm nằm trong `rect = (x0, y0, x1, y1)`.
    - Chuẩn hóa tọa độ về hệ tọa độ tương đối `[0.0 .. 100.0]` của `rect` (lượng tử hóa `0.5` đơn vị để bất biến với dịch chuyển vị trí ô trên trang nhưng nhạy tuyệt đối với cấu tạo hình học bên trong!).
    - Trả về `{"op_count": N, "op_types": Counter(...), "sha1": "..."}`.

#### 1.2. Mở rộng `inspect_dossier_sheets_qa` (`arch/dossier/master_assembler.py`)
Bổ sung hàm kiểm định `audit_arch_dossier_semantics(spec, arch_res) -> dict[str, Any]` trả về danh sách vi phạm chi tiết:
1. **`sequential_single_codes`**: Kiểm tra `sheet_codes == [f"KT-{i:02d}" for i in range(1, len(sheet_codes) + 1)]` và trên text PDF của từng trang không xuất hiện mẫu hai mã kiểu `r"KT-\d+\s*\(KT-\d+"`.
2. **`unique_sheet_titles_and_headers`**: Không có 2 tờ `WALL_SEC` nào trùng cả tiêu đề lẫn chữ ký hình học trang.
3. **`typed_cross_references` (`cross_ref_targets_valid`)**:
   - Ghi nhận mọi tham chiếu chéo đã vẽ vào `ledger.cross_refs` dưới dạng `(src_sheet, ref_kind, target_sheet)` (`ref_kind` ∈ `{"SECTION", "ELEV", "WC_PLAN_3D", "OPENING_DETAIL"}`).
   - Kiểm tra `target_sheet in plan_by_code` **VÀ** `plan_by_code[target_sheet]["kind"] == ref_kind`! (Bắt ngay lỗi vết cắt `"1-1"` trên `KT-11` trỏ sang `KT-35` vốn có `kind == "ELEV"`!).
4. **`opening_detail_geometry_gates`**:
   - Trên mỗi trang `OPENING_DETAIL`, đo `region_geometry_signature` của 3 khung `CT1`, `CT2`, `CT3`:
     - Bắt buộc `op_count >= 8` cho mỗi khung (chặn hình chữ nhật rỗng 2 lệnh).
     - Bắt buộc **3 mã băm trên cùng 1 trang phải đôi một khác nhau**: `len({sig(CT1)["sha1"], sig(CT2)["sha1"], sig(CT3)["sha1"]}) == 3`!
   - Giữa các trang `OPENING_DETAIL` thuộc các hệ profile khác nhau (`xingfa_55_door` vs `wood_engineered_door` vs `wpc_waterproof_wc_door` vs `xingfa_55_window`):
     - Bắt buộc `sig(CT3_sysA)["sha1"] != sig(CT3_sysB)["sha1"]`!
   - Với mọi trang `OPENING_DETAIL` là cửa sổ (`row["kind"] == "window"` hoặc `(row.get("sill_mm") or 0) > 0`):
     - Cấm xuất hiện nhãn `"CAO BẬU CỬA: 0mm"` và cấm vẽ cung mở cửa đi chạm sàn trong khung mặt cắt!
5. **`opening_marks_end_to_end_sync`**: Tập mã `Đn/Sn` trên Bảng định vị cửa (`DOOR`), Bảng thống kê cửa (`OPENING_SCHED`) và các tờ `OPENING_DETAIL` khớp nhau 100%; không có chuỗi `D-F1-` / `W-F1-` trong cột mã hiệu.
6. **`kt02_graphic_legend_gate`**: Trang `KT-02` phải có `>= 50` nguyên tố hình học vector (6 nét mẫu + 12 ô hatch đa nét + 14 biểu tượng đồ họa) — chặn hoàn toàn trang `KT-02` thuần chữ (`op_count == 8` hiện tại!).

#### 1.3. Viết Test Đỏ Trước (`tests/test_arch_dossier_sheets.py`)
- Thêm test `test_kt_geometry_numbering_crossref_and_single_sheet_sla` kiểm tra toàn bộ 6 cổng trên + đo thời gian cold-render `_render_single_direct_pdf` `< 2.0s` cho mọi nhóm `G0..G5`.
- **Bước kiểm chứng bắt buộc kết thúc Phase 1**: Chạy `.venv/bin/python -m unittest tests/test_arch_dossier_sheets.py -v` và ghi nhận đúng các lỗi FAIL dự kiến trên baseline trước khi sang Phase 2.

---

### Phase 2: Chuẩn hóa Mã tờ `KT-01..KT-NN`, Đưa Quy tắc Cửa sang JSON Có Nguồn & Bộ Hatch/Dim TCVN

1. **Chuẩn hóa mã tờ tuần tự & sửa tiêu đề kép**:
   - Sửa `sheet_kit.py:676` (`code_disp = meta.code`).
   - Sửa `plan_arch_sheets` trong `arch_sheets.py` để đánh số liên tục `KT-01 .. KT-NN` từ đầu đến cuối (sau khi xác định số trang mục lục thực tế), loại bỏ `KT-05-ISO`, `KT-06-COLOR`, `KT-02B` khỏi mã tờ hiển thị, giữ alias trong `sheet_scale_log`.
   - Sửa `master_assembler.py:512-575` (`_render_single_direct_pdf`) để hỗ trợ cold-render trực tiếp 100% các nhóm `G0`, `G1` (`KT-03..09`), `G2` (kể cả `FURN_SCHED`, `ROOF`), `G3` (`ELEV`, `WALL_SEC`, `SECTION`), `G4` và `G5` (không tờ `KT-*` nào rơi vào stub `"CHẾ ĐỘ XEM NHANH"`).
2. **Mở rộng `door_profiles.json` & `drawings_2d.py`**:
   - Đưa toàn bộ khối `"design_rules"`, nguồn `"catalog_reference"`, `"weight_disclaimer"`, `"section_dims_mm"` và hệ mới `"xingfa_93_sliding"` vào `door_profiles.json`.
   - Cập nhật `opening_schedule_rows` & thêm `opening_mark_map` trong `drawings_2d.py` đọc `"design_rules"` từ `door_profiles.json` (không tách mã theo bề dày tường, lưu `wall_thicknesses_mm`, `area_unit_m2`, `area_total_m2`, `is_wet_room`).
3. **Bổ sung Primitives Đồ họa TCVN vào `sheet_kit.py`**:
   - `draw_material_hatch_box` (12 mẫu hatch vật liệu vector TCVN 5570:2012: `brick`, `rc`, `concrete_mortar`, `earth`, `sand`, `stone_tile`, `steel`, `wood`, `glass`, `gypsum`, `insulation`, `water`).
   - `draw_opening_mark_bubble` (bong bóng `(Đ1)` / `(S1)` tích hợp `DrawBoxLedger`).
   - `draw_linear_dim_tcvn` (đường kích thước chi tiết gạch chéo `45°` ngang/đứng cho tỷ lệ `1:2.5` → `1:25`).
   - ` record_cross_ref(c, ref_kind: str, target_code: str)` gắn trực tiếp vào `draw_section_cut_line`, `draw_elevation_arrow`, `draw_detail_callout_box` để Cổng kiểm định Phase 1 tự động thu thập 100% liên kết chéo!

---

### Phase 3: Engine Thống kê & Chi tiết Cửa Đi – Cửa Sổ Tham số (`arch/dossier/opening_details.py`)

Tạo module mới `ai-architect-backend/src/ai_architect_backend/arch/dossier/opening_details.py` (ủy quyền từ `arch_details.render_group5_openings`) với 100% thông số đọc từ `row` + `door_profiles.json["design_rules"]` + `section_dims_mm`:

1. **Tờ Bảng Thống kê Cửa (`OPENING_SCHED` — 11 cột chuẩn `KT-111` mẫu)**:
   - Cột: `STT` | `Ký hiệu` | `Mặt đứng thu nhỏ (vẽ đúng số cánh, ô fix, đố, tay nắm, hướng mở)` | `Chủng loại` | `Mẫu mã / Kiểu mở` | `Hệ cửa` | `Màu / Kính` | `KT Ô chờ (mm)` | `SL` | `DT (m²)` | `Vị trí tầng`.
   - Cuối bảng có dòng **Tổng cộng số bộ & Tổng diện tích (`m²`)**.
2. **Tờ Chi tiết Từng Mã Cửa (`OPENING_DETAIL` — 1 mã = 1 tờ A3)**:
   - **Vùng Trái (`510pt`) — 3 hình chiếu gióng thẳng hàng tỷ lệ `1:15` / `1:20`**:
     - *Mặt đứng ngoài*: Vẽ khung bao, đường cắt góc `45°`, cánh cửa, ô fix trên/hông (khi vượt ngưỡng trong `design_rules`), pano/chỉ âm (gỗ/WPC) hoặc kính (`glass` hatch), bản lề, tay nắm tại `door_handle_height_mm`, nét đứt tam giác mở quay hoặc mũi tên lùa ngang, **2 lớp dim Thông thủy & Phủ bì**, cốt bậu/sàn, vết cắt `A-A` & `B-B`.
     - *MC B-B (cắt đứng bên phải mặt đứng)*: Lanh tô BTCT hatch phía trên, tiết diện đỉnh khung – đố ngang – cánh – kính/pano; bên dưới phân nhánh rõ: **Cửa sổ** vẽ tường bậu xây gạch hatch vát dốc thoát nước ngoài + cốt bậu `+sill_mm`; **Cửa WC/ban công** vẽ ngạch đá Granite `30mm` + hạ sàn âm `-20/-30mm`; **Cửa đi nội thất** vẽ sàn phẳng `±0` + khe chân `8mm`.
     - *MC A-A (cắt bằng bên dưới mặt đứng)*: Hai mố tường gạch cắt hatch `45°` đúng bề dày tường thực tế + dim dày tường + nhãn `TRONG / NGOÀI`; giữa vẽ tiết diện khung bao, cánh đóng + cung mở 90° nét đứt đỏ (cửa mở quay) hoặc 2 ray trượt lệch cánh (cửa lùa) hoặc khung cửa sổ trên gờ tường (cửa sổ — tuyệt đối không vẽ cung cửa đi chạm sàn!).
   - **Vùng Phải (`435pt`) — Bảng Thanh Tham khảo & 3 Nút Cấu tạo Phóng đại Thật (`CT1`, `CT2`, `CT3`)**:
     - Bảng thông số kỹ thuật, phụ kiện, lắp dựng và bảng chiều dài cắt thanh (`m`) × `weight_kg_m` = `kg/bộ`, kèm dòng ghi chú nguồn `"Khối lượng tham khảo theo catalog hệ profile (chưa tính hao hụt cắt)"`.
     - **3 khung mặt cắt phóng đại `1:2.5 / 1:5` có hình học hoàn toàn riêng biệt** (đặt tên khung chuẩn để `CanvasRegionOpHasher` kiểm định tự động):
       - `CT1 - ĐẦU CỬA (cắt đứng)`: Lanh tô/tường trên (`rc`/`brick` hatch) + khe keo PU/silicone + tiết diện đỉnh khung (buồng nhôm rỗng đa khoang `C3328/C3318` hoặc ray trên hệ `93` hoặc khuôn gỗ/WPC + nẹp chỉ `60×12` hai mặt) + gioăng EPDM + đầu cánh & nẹp kính + 5 đường dẫn chú thích.
       - `CT2 - CHÂN CỬA / BẬU CỬA (cắt đứng)`: Chân cánh + chổi/gioăng đáy + khe chân `8mm` + ngạch đá Granite `30mm` & sàn hạ cốt (với cửa đi/WC), hoặc khung dưới có rãnh thoát nước trên bậu tường gạch vát dốc `i=3%` (với cửa sổ), hoặc ray đôi inox dưới (với hệ lùa 93) + dim & chú thích.
       - `CT3 - KHUNG ĐỨNG LIÊN KẾT TƯỜNG (cắt bằng)`: Mố tường gạch hatch bên trái + vít nở inox neo khung + tiết diện cắt ngang khung đứng (buồng nhôm + ngàm nẹp `C3205` / khuôn gỗ đặc + phào nẹp 2 mặt / khuôn WPC rỗng cài nẹp L) + khe hở `3mm` + gioăng giảm chấn EPDM + đố đứng cánh + kính/pano + dim bề rộng khung (`55`/`60mm`) & chú thích.

---

### Phase 4: Mặt bằng Chuyên đề, Mặt đứng/Khai triển Tường, Tái sử dụng `front_2d` SVG cho WC & Chi tiết Cấu tạo

1. **Mặt bằng các tầng (`arch_sheets.py` — `ARCH`, `FURN`, `WALL`, `TILE`, `DOOR`, `CEIL`)**:
   - Mở rộng & căn giữa khung mặt bằng hợp lý (`plan_w = 730pt` cho `ARCH`/`FURN`), cột phải đặt **Hộp Chú thích Ký hiệu Tại chỗ**, ghi chú thi công và **Hoa gió Bắc – Nam**.
   - Tô tường cắt trên `ARCH` bằng **hatch gạch chéo `45°` TCVN**; gắn bong bóng mã cửa `(Đ1..Đn)/(S1..Sn)` từ `opening_mark_map` lên cả `ARCH` và `DOOR`; bảng tờ `DOOR` hiển thị đúng cột `Mã hiệu (Đ1/S1)` + `Tờ chi tiết (KT-..)` thay cho ID thô `D-F1-...`.
   - Nối toàn bộ tham chiếu chéo động từ `plan`: vết cắt trỏ đúng tờ `SECTION`, 4 mũi tên mặt đứng trỏ đúng 4 tờ `ELEV`, khung nét đứt đỏ quanh WC trỏ đúng tờ `WC_PLAN_3D`.
   - Trên `WALL`: thêm nhãn thoi `<2t>` / `<1t>`; trên `TILE`: thêm điểm đặt viên gạch nguyên `⊕` và hướng dốc `i%` về phễu thu `⊗`.
2. **Mặt đứng (`ELEV`) & Khai triển Mặt cắt Tường Mặt tiền (`WALL_SEC`)**:
   - Gắn bong bóng mã cửa `(Đn)/(Sn)` và cờ cao độ đầy đủ trên 4 tờ `ELEV`.
   - Viết lại `WALL_SEC` (`arch_sheets.py:1016-1040`) dựng **động 100% từ `spec["storeys"]`**: Tờ 1 cắt qua trục sảnh & cửa đi chính mặt tiền; Tờ 2 cắt qua ban công, gờ chắn nước, chỉ nhỏ giọt `15×10mm` & hệ lam chắn nắng (`parametric_louvers`), có hatch BTCT/tường gạch, cờ cao độ thật và dim chiều cao tầng.
3. **Nâng cấp Single-Source `arch_libraries/families/blocks/*_front.svg` & Khai triển 4 Vách WC (`WC_WALLS`)**:
   - Nâng cấp các file SVG mặt đứng/mặt bên hiện đang là stub 1 dòng trong `arch_libraries/families/blocks/`:
     - `san_toilet_1pc_305_front.svg`, `san_toilet_1pc_305_side.svg`, `san_toilet_wallhung_front.svg` (két nước, nút nhấn xả đôi, thân bệt bo cong, nắp bệt).
     - `san_lavabo_cab_front.svg`, `san_lavabo_cab_side.svg` (tủ chậu treo tường 2 ngăn kéo, mặt bàn đá, chậu sứ, vòi gật gù + gương soi phía trên).
     - `san_shower_glass_front.svg`, `san_shower_glass_side.svg` (vách kính cường lực + kẹp inox, củ sen trộn `+1050`, thanh trượt & bát sen mưa đỉnh `+2150`).
     - `dr_single_900_front.svg` (khuôn bao, nẹp chỉ, cánh cửa, tay nắm gạt).
   - Viết hàm `draw_family_svg_pdf(c, sku: str, view: str, cx: float, y_bottom: float, w_pt: float, h_pt: float)` trong `arch/cad_symbols_2d.py` đọc trực tiếp cây XML SVG (`<rect>`, `<line>`, `<circle>`, `<polyline>`, `<path>` cơ bản) từ `bim_families.get_family(sku)` và vẽ lên ReportLab `Canvas`.
   - Trên `WC_WALLS` (`arch_details.py:432-480`): Đặt các thiết bị thực tế của phòng WC lên 4 vách triển khai `1:25` bằng `draw_family_svg_pdf(...)` theo đúng tọa độ chiếu đứng trên nền lưới gạch `300×600` + chuỗi dim cao độ lắp đặt; bổ sung chuỗi dim định vị tâm thiết bị trên `WC_PLAN_3D` `1:20`.
4. **Chi tiết Cầu thang, Lan can, Chống thấm & Trần (`STAIR_STEP`, `RAILING_STEPS`, `WP_*`, `CEIL_DETAIL`)**:
   - Thay các khối màu đơn điệu bằng lớp hatch vật liệu `_sk.draw_material_hatch_box` + đường dim chi tiết `_sk.draw_linear_dim_tcvn`.

---

### Phase 5: Tờ Bìa `KT-01` (TOC 2 Cột + 3D), Tờ Ký hiệu Đồ họa `KT-02` & Bộ Cổng – Hàng rào

1. **`KT-01` (Bìa & Danh mục Bản vẽ)**:
   - Thiết kế tiêu đề lớn `PHẦN KIẾN TRÚC`, ghi chú chung, bảng chỉ tiêu quy hoạch gọn, khung nhúng ảnh phối cảnh 3D `persp_45_left` bên phải trên, và bảng Danh mục bản vẽ chia **2 cột `VectorTable` song song** có dòng tiêu đề phân nhóm (gói gọn tới 88 tờ trên 1 trang A3 duy nhất).
2. **`KT-02` (Diễn giải Ký hiệu Đồ họa 4 Cột Chuẩn TCVN)**:
   - Cột 1: 10 Ghi chú chung thi công kiến trúc.
   - Cột 2: Bảng 16 Từ viết tắt + Bảng **Quy ước 6 loại nét vẽ TCVN 5570:2012** vẽ bằng độ dày nét thật.
   - Cột 3: **12 ô Hatch Mặt cắt Vật liệu** vẽ bằng `_sk.draw_material_hatch_box`.
   - Cột 4: **14 Biểu tượng Ký hiệu Đồ họa** vẽ bằng chính các hàm ký hiệu thật của `sheet_kit.py` (`draw_opening_mark_bubble`, `draw_section_cut_line`, `draw_elevation_arrow`, `draw_detail_callout_box`, `draw_door_swing_pdf`...) để ký hiệu giải thích ở `KT-02` khớp 100% với ký hiệu xuất hiện trên các trang sau!
3. **`KT-08` & `KT-09` (Cổng – Hàng rào – Sân vườn)**:
   - Khi dự án có `vn_gate_fence` hoặc sân trước: Vẽ 2 tờ kỹ thuật gồm Mặt bằng định vị cổng mở 45° + sân + chuỗi dim tim trụ; Mặt đứng cổng `C1` có khung đố & nan chi tiết đọc từ `vn_gate_fence`; Mặt đứng hàng rào + Mặt cắt `A-A` qua móng trụ/tường rào có hatch đất/BTCT + bảng thông số.

---

## 5. Quy trình Nghiệm thu Khép kín (Quantitative + Visual Proof)

> **Lưu ý môi trường**: `.venv` của `ai-architect-backend` **không cài `pytest`** — luôn chạy bằng `.venv/bin/python -m unittest <path> -v` từng file độc lập.

### 5.1. Cổng Kiểm thử Tự động & Đo SLA Tờ Đơn Bắt buộc

```bash
cd /mnt/2d4726e7-046b-47c7-b9a9-d2a9cc0cfc8d/Work/AIComputeFabric/ai-architect-backend

# 1. Bộ test Kiến trúc (bao gồm toàn bộ cổng hình học Phase 1 & benchmark cold-render < 2.0s)
PYTHONUNBUFFERED=1 DOSSIER_FAST_VECTOR_3D=1 .venv/bin/python -m unittest tests/test_arch_dossier_sheets.py -v
PYTHONUNBUFFERED=1 DOSSIER_FAST_VECTOR_3D=1 .venv/bin/python -m unittest tests/test_dossier_quality_gates.py -v

# 2. Bộ test tương thích ngược & liên bộ môn (bắt buộc xanh 100%)
PYTHONUNBUFFERED=1 DOSSIER_FAST_VECTOR_3D=1 .venv/bin/python -m unittest tests/test_ai_architect_openbim_sync_benchmark.py -v
PYTHONUNBUFFERED=1 DOSSIER_FAST_VECTOR_3D=1 .venv/bin/python -m unittest tests/test_ai_architect_2d_3d_parity.py -v
PYTHONUNBUFFERED=1 DOSSIER_FAST_VECTOR_3D=1 .venv/bin/python -m unittest tests/test_struct_dossier_sheets.py -v
PYTHONUNBUFFERED=1 DOSSIER_FAST_VECTOR_3D=1 .venv/bin/python -m unittest tests/test_mep_shop_drawings_emp.py -v
PYTHONUNBUFFERED=1 DOSSIER_FAST_VECTOR_3D=1 .venv/bin/python -m unittest tests/test_boq_dossier_sheets.py -v
```

### 5.2. Đo Thực tế Thời gian Render Tờ Đơn (`< 2.0s` Cold & Warm)
Executor Agent bắt buộc chạy script đo và ghi nhận số thực tế vào báo cáo nghiệm thu cho tối thiểu 6 tờ đại diện thuộc đủ các nhóm (`KT-01`, `KT-02`, `KT-08`, `KT-11`, `KT-34` Mặt đứng, `KT-42` WC, `KT-60` Chi tiết cửa) ở cả 2 chế độ:
- `cold direct_render + PNG (130 DPI)` < `2.0s` / tờ.
- `warm cache_extract + PNG (130 DPI)` < `1.0s` / tờ.

### 5.3. Kiểm tra Trực quan Bắt buộc qua `pdftoppm` (`140 DPI`) + `read_file`
Sau khi tái tạo `Ho_So_Ban_Ve_Kien_Truc_A3.pdf` và `Ho_So_Tron_Bo_A3.pdf`, Executor Agent bắt buộc rasterize ra PNG và gọi `read_file` kiểm tra bằng mắt toàn bộ 10 nhóm trang:
1. `KT-01` (Bìa 2 cột TOC + 3D thumbnail, mã tờ trong TOC tuần tự `KT-01..KT-NN`).
2. `KT-02` (4 cột: ghi chú, viết tắt + 6 nét vẽ, 12 ô hatch, 14 icon ký hiệu).
3. `KT-08` & `KT-09` (Cổng – hàng rào: MB mở cổng, MĐ nan cổng, MC móng rào `A-A`, đủ dim).
4. Mặt bằng `ARCH` Tầng 1 (bố cục cân đối, tường hatch gạch 45°, bong bóng `(Đn)/(Sn)`, 4 mũi tên mặt đứng + vết cắt + khung trích WC trỏ đúng số tờ thật, hộp chú thích + hoa gió).
5. Mặt bằng `TILE` & `DOOR` Tầng 1 (điểm `⊕`, bảng cửa dùng đúng mã `Đn/Sn`, không còn `D-F1-...`).
6. Mặt đứng chính & 2 tờ `WALL_SEC` (ô `BẢN VẼ SỐ` chỉ có **1 mã duy nhất**, 2 tờ `WALL_SEC` có hình cắt và tiêu đề khác nhau, đọc đúng số tầng thật).
7. `WC_PLAN_3D` & `WC_WALLS` (thiết bị vệ sinh & cửa chiếu đứng từ thư viện `families/blocks/*_front.svg` lên 4 vách gạch `300×600`).
8. Tờ `OPENING_SCHED` (Bảng thống kê cửa 11 cột chuẩn mẫu).
9. Tối thiểu **3 tờ `OPENING_DETAIL` khác hệ** (1 cửa đi nhôm kính nhiều cánh, 1 cửa gỗ hoặc cửa WPC WC có ngạch đá âm `-20mm`, 1 cửa sổ có bậu tường gạch — xác nhận 3 nút `CT1 / CT2 / CT3` vẽ cấu tạo thật và hoàn toàn khác nhau).
10. Tờ `STAIR_STEP` hoặc `WP_WC` (hatch đa lớp + đường dim rõ nét).

---

## 6. Checklist Thẩm định dành cho Reviewer Agent

- [ ] **RC-1 (Red-First Proof)**: Executor có chứng minh bộ test hình học & ngữ nghĩa ở Phase 1 **báo ĐỎ trên baseline `702c14a`** trước khi sửa code vẽ, và báo XANH sau khi hoàn tất không?
- [ ] **RC-2 (Geometry Hash Distinctness)**: `CT1`, `CT2`, `CT3` trên cùng một tờ cửa có mã băm hình học đôi một khác nhau (`3/3` unique hashes, `>= 8` ops/khung), và khác nhau giữa hệ Nhôm Xingfa / Cửa Gỗ / Cửa WPC / Cửa Sổ không? Cửa sổ đã hết lỗi vẽ cung mở cửa đi sát sàn chưa?
- [ ] **RC-3 (Canonical Sequential Numbering)**: Mọi tờ trong `Ho_So_Ban_Ve_Kien_Truc_A3.pdf` đã đánh số liên tục `KT-01 .. KT-NN` (1 tờ = 1 mã duy nhất, không còn `"KT-33 (KT-05)"`, không còn `"KT-02B"` ở giữa quyển, không còn `KT-37/38` trùng tiêu đề), đồng thời `test_ai_architect_openbim_sync_benchmark.py` vẫn PASS không?
- [ ] **RC-4 (Zero Hardcoded Design Rules & Attributed Weights)**: Các ngưỡng cấu tạo cửa/tường đã nằm trọn trong `door_profiles.json["design_rules"]` chưa? Bảng thanh profile đã ghi rõ nguồn tham khảo catalog và dòng lưu ý `"chưa tính hao hụt cắt"` chưa?
- [ ] **RC-5 (Single-Source Family SVGs)**: 4 vách `WC_WALLS` đã đọc từ `arch_libraries/families/blocks/*_front.svg` qua `cad_symbols_2d.py` (sau khi nâng cấp các file `.svg` thoát khỏi hình chữ nhật giữ chỗ) thay vì vẽ tay nguồn hình học thứ hai chưa?
- [ ] **RC-6 (Typed Cross-References & Opening Mark Sync)**: Mọi vết cắt, mũi tên mặt đứng, khung trích WC và bảng cửa đều trỏ đúng `kind` của tờ đích và đồng bộ 100% mã `Đn/Sn`?
- [ ] **RC-7 (Measured `< 2.0s` Single-Sheet SLA & Zero Ledger Defects)**: Đã vá cold-render cho đủ `G0..G5` trong `master_assembler.py`, có bảng số đo thực tế `< 2.0s`/tờ (cả cold lẫn warm + PNG), và `DrawBoxLedger` đạt `0` overlap / `0` overflow?
- [ ] **RC-8 (Clean-Room & Visual Verification)**: Không dính bất kỳ thông tin thương hiệu nào của `ho-so-mau/`, và đủ bằng chứng kiểm tra trực quan `read_file` trên 10 nhóm trang PNG thực tế?
