Hãy thực hiện trọn bộ kiểm thử, xác minh thực chiến và sửa lỗi (nếu phát hiện) cho **`CadFabric v0.27.0 — International Architect Workflow`** tại workspace `/mnt/2d4726e7-046b-47c7-b9a9-d2a9cc0cfc8d/Work/AIComputeFabric/ai-compute-fabric/tools/cad-fabric` (nhớ dùng `**NOWIN` / headless CLI trên Linux và KHÔNG `git push` trừ khi được yêu cầu).

---

### Bối cảnh & Các module mới của `v0.27.0` cần kiểm định
Phiên bản `0.27.0` vừa bổ sung 4 gói nâng cấp lớn từ quy trình KTS Quốc tế (`RIBA 2020 × AIA LOD 100–400 × ISO 19650`):
1. **Optioneering & Multi-Typology High-Rise (`S1–S4`):**
   - `src/cadfabric/arch/optioneering.py`: 3 cấu hình linh hoạt (`express`, `studio_pro`, `international_highrise`) + `run_computational_optioneering` (đối chiếu 3 chiến lược lõi `split_core`, `side_core`, `rear_core`, hoặc `central_highrise_core` kết hợp `OR-Tools CP-SAT`).
   - `src/cadfabric/arch_libraries/typologies/high_rise_tower.json`, `typology_registry.py`, `layout_strategies.py`: hỗ trợ tòa nhà cao tầng `8–30` tầng (`central_highrise_core` với 2 thang thoát hiểm buồng kín + thang máy khách `LIFT-PASSENGER-1000KG` + thang hàng/PCCC `LIFT-SERVICE-FIRE-1350KG` + buồng đệm WC + hộp gen MEP đồng trục).
   - `nl_planner.py`, `base_catalog.json`, `stair_studio.py`: nhà hàng đa tầng tự động thêm tời thức ăn `LIFT-DUMBWAITER-50KG`, vách che/buồng đệm WC, hộp gen hút khói `SHAFT-EXHAUST-01`, và tự động bật đủ các cổng chuyên ngành bắt buộc (`D1..D5`) theo `typology_id`.
2. **Bản vẽ Kỹ thuật 2D chuẩn KTS TCVN (`S7` — `LOD 350`):**
   - `src/cadfabric/arch/cad_symbols_2d.py` & `drawings_2d.py`: CAD Block 2D chi tiết (bàn tròn VIP 10 ghế, bàn 4/8 ghế, giường đôi, sofa, thiết bị WC, thang máy), cung tròn nét đứt mở cửa `D1..Dn`, ký hiệu cốt sàn `±0.000 / -0.050`, 3 tầng đường dim, chống tràn chữ khung tên/tên phòng, sửa lệch lan can mặt đứng `KT-03`, mặt cắt dọc `A-A` có bậc thang răng cưa + dầm bo dưới sàn + hatch vật liệu, và chọn tầng điển hình cho `KT-02` khi công trình `> 6` tầng.
3. **Báo cáo Chấm điểm 8 Bước Trên Từng Căn Nhà (`S1–S8`):**
   - `src/cadfabric/arch/stage_scorecard.py`, `engine.py`, `archviz/pipeline.py`, `cli.py` (cờ `--profile` cho `plan` và lệnh con mới `cadfabric arch scorecard`).

---

### Nhiệm vụ 1 — Viết & Chạy Bộ Unit Test `tests/test_v027_international_workflow.py` + Regression Suite
1. Kiểm tra `.venv-arch/bin/python` (nơi có đủ `ifcopenshell`, `ifctester`, `shapely`, `ortools`, `ezdxf`, `reportlab`) và `/home/pi/.local/bin/cadfabric --version` (phải báo `0.27.0`). Nếu `.venv-arch` chưa cài bản wheel `0.27.0` mới nhất, hãy nâng cấp `cadfabric` trong `.venv-arch` trước khi test.
2. Tạo tệp `tests/test_v027_international_workflow.py` kiểm thử đầy đủ:
   - **Tòa nhà Cao tầng 12 tầng (`high_rise_tower`):** `compile_building_program_to_spec({"building_type": "high_rise_tower", "width_mm": 20000, "depth_mm": 28000, "floors": 12})` → xác minh có 12 tầng + mái, `core_strategy == "central_highrise_core"`, mỗi tầng có 2 thang bộ `STAIR-*-A/B`, `LIFT-PASSENGER-1000KG`, `LIFT-SERVICE-FIRE-1350KG`, buồng đệm WC (`SP-*-WC-VEST`), 2 hộp gen `SHAFT-WET-01` + `SHAFT-HVAC-01`, đạt `100%` cổng `A1..A6` + `D1..D4` qua `arch_checks.run_all_arch_checks` và `NLA/GFA >= 70%`.
   - **Optioneering 3 phương án cho Nhà hàng F&B:** `run_computational_optioneering` trên nhà hàng 4 tầng `5.0 × 18.0 m` → trả về đủ 3 ứng viên (`split_core`, `side_core`, `rear_core`), mỗi ứng viên có `cpsat_verification.cpsat_feasible == True`, tự động bật `fire_alarm_exit`, `hvac_exhaust`, `grease_trap_booster` (`D1, D3, D4` PASS), có `LIFT-DUMBWAITER-50KG` và `has_wc_vestibule == True`.
   - **Xuất Bản vẽ 2D `LOD 350` & Kiểm định Lề (`check_drawing_sheet_margins`):** Gọi `generate_smart_svg_floorplans` + `generate_pdf_and_png_sheets` (nếu có `pdftoppm`/`gs`) cho cả Nhà hàng F&B và Tòa nhà 12 tầng → kiểm tra SVG có `<circle` / `VIP-ROUND` và PDF tạo thành công, `check_drawing_sheet_margins(sheet_pngs) == []` (0 lỗi tràn lề).
   - **8-Stage Scorecard (`stage_scorecard.py`):** Gọi `write_stage_scorecard(...)` → kiểm tra tạo ra `build/stage_scorecard.json` và `build/Bao_Cao_Tham_Dinh_8_Buoc_Kien_Truc.md` với đủ 8 bước `S1..S8` và `overall_score_100 > 0`.
3. Chạy unittest/pytest (bằng `.venv-arch/bin/python -m unittest` hoặc `pytest`) cho toàn bộ:
   - `tests/test_v027_international_workflow.py`
   - `tests/test_arch_pipeline.py`
   - `tests/test_arch_adaptive_pipeline.py`
   - `tests/test_archviz_engine.py`
   - `tests/test_v024_choices.py`
   Đảm bảo **100% PASS**. Nếu test nào fail do lỗi code `v0.27.0`, hãy sửa dứt điểm rồi chạy lại toàn bộ từ đầu.

---

### Nhiệm vụ 2 — Kiểm chứng Thực chiến & Soi Ảnh Trên 3 Công Trình Thực Tế

1. **Công trình 1 — Nhà hàng Bánh Cuốn Cao Bằng (`rev3` trên `v0.27.0`):**
   - Thư mục: `/mnt/2d4726e7-046b-47c7-b9a9-d2a9cc0cfc8d/Work/AIComputeFabric/nha-hang-banh-cuon-cao-bang-v026`
   - Chạy `plan_from_nl` / `compile_building_program_to_spec` + `run_computational_optioneering` (giữ nguyên thông số mặt tiền & 100% F&B thương mại của dự án, lưu vào `revisions/rev3/design_spec.json` & `options_comparison.json`), kích hoạt `interior_studio` (`tropical_heritage_fnb`), rồi chạy:
     - `cadfabric arch build --project ... --rev rev3`
     - `cadfabric arch scorecard --project ... --rev rev3`
     - `pdftoppm -png -r 160 .../revisions/rev3/drawings/Ho_So_Ban_Ve_Kien_Truc_A3.pdf .../revisions/rev3/drawings/sheets/KT_Sheet` (nếu chưa có sẵn)
   - **Mở và soi ảnh trực tiếp** (`KT_Sheet-1.png`, `KT_Sheet-2.png`, `KT_Sheet-3.png`, `KT_Sheet-9.png` / `NT-01`) để kiểm chứng:
     - Bàn ăn 4 ghế & bàn tròn VIP 10 ghế hiện đúng CAD Block 2D (không còn ô chữ nhật vàng).
     - Cửa có cung tròn 90° nét đứt + mã `D1..Dn`; có 3 tầng đường dim; chữ không tràn tường/khung tên.
     - Mặt cắt dọc `KT-03` thấy rõ bậc thang răng cưa + dầm bo sàn; mặt đứng không bị lệch lan can.
     - Có `LIFT-DUMBWAITER-50KG`, vách che WC, và `100%` cổng `A1..A7 + D1..D4` PASS.

2. **Công trình 2 — Biệt thự Nghỉ dưỡng Người cao tuổi An Viên `2000 m²` (`rev4` trên `v0.27.0`):**
   - Thư mục: `/mnt/2d4726e7-046b-47c7-b9a9-d2a9cc0cfc8d/Work/AIComputeFabric/biet-thu-nghi-duong-an-vien-2000m2`
   - Sao chép `revisions/rev3/design_spec.json` sang `revisions/rev4/design_spec.json` (có thể giữ nguyên `rev3` làm tham chiếu), chạy lại `cadfabric arch build --project ... --rev rev4` và `cadfabric arch scorecard --project ... --rev rev4`.
   - **Soi trực tiếp** `KT_Sheet-1.png` (hoặc `KT_Sheet-2.png` sau `KT-00`) & `KT_Sheet-4.png` (`KT-03` Mặt đứng & Mặt cắt) + đọc `Bao_Cao_Tham_Dinh_8_Buoc_Kien_Truc.md` để xác nhận bản vẽ 2D mới sạch lỗi tràn lề, không lệch lan can mặt đứng, thể hiện rõ giường/sofa/thang máy kính 360° & thang chữ U cắt răng cưa.

3. **Công trình 3 — Tòa nhà Cao tầng Quốc tế Mới Hoàn Toàn (`12` tầng):**
   - Tạo thư mục mới `/mnt/2d4726e7-046b-47c7-b9a9-d2a9cc0cfc8d/Work/AIComputeFabric/toa-nha-van-phong-quoc-te-12-tang-v027`
   - Chạy `cadfabric arch plan --project ... --profile international_highrise "Thiết kế tòa nhà văn phòng thương mại quốc tế 12 tầng hiện đại mặt kính Curtain Wall kích thước 20x28m tại khu trung tâm"` (dùng `--advisor qwen` hoặc default planner).
   - Chạy `cadfabric arch build --project ... --rev rev1`, `cadfabric arch scorecard --project ... --rev rev1`, và `cadfabric arch render --project ... --rev rev1 --samples 32`.
   - **Xác minh & Soi ảnh trực tiếp:**
     - Toàn bộ cổng `A1..A6` + `D1..D4` PASS (`0` phòng mù, 2 thang thoát hiểm, 2 thang máy khách + 1 thang máy PCCC, buồng đệm WC).
     - Đọc `stage_scorecard.json` / `Bao_Cao_Tham_Dinh_8_Buoc_Kien_Truc.md` + `options_comparison.json`.
     - Soi ảnh `KT_Sheet-1.png` (`T1–T2`), `KT_Sheet-2.png` (các tầng điển hình & mái không bị đè trang), `KT_Sheet-3.png` (Mặt đứng 12 tầng & Mặt cắt A-A), và ảnh render `01_facade_shift_lens.png` + `02_axonometric_3d.png`.

---

### Nhiệm vụ 3 — Báo cáo Nghiệm thu Tổng hợp
Cuối cùng, trình bày báo cáo ngắn gọn bằng tiếng Việt (kèm link `file://` tới toàn bộ file test, bảng vẽ `KT_Sheet`, ảnh render 3D và 3 file `Bao_Cao_Tham_Dinh_8_Buoc_Kien_Truc.md`), ghi rõ:
- Kết quả chạy toàn bộ unit tests (số ca PASS/FAIL),
- Điểm số 8 bước `S1..S8` thực tế của từng căn nhà (Bánh Cuốn `rev3`, Biệt thự `rev4`, Tòa nhà 12 tầng `rev1`),
- Bất kỳ lỗi đồ họa 2D / va chạm / cảnh báo nào đã phát hiện và sửa thêm (nếu có).

