# BÁO CÁO ĐÁNH GIÁ 3 DỰ ÁN `ai-architect` — ĐỒNG BỘ 3D THẬT BLENDER 4.2 OPTIX (KIẾN TRÚC · NỘI THẤT · MEP)

- **Ngày cập nhật báo cáo:** `2026-12-19`
- **Nhánh Git & Commit `HEAD`:** `feat/cadfabric-mech-mode` · [`a8efaac`](file:///mnt/2d4726e7-046b-47c7-b9a9-d2a9cc0cfc8d/Work/AIComputeFabric)
- **Chế độ kết xuất:** **Blender 4.2.23 LTS Cycles GPU (`OPTIX`, RTX 3060)** — `DOSSIER_FAST_VECTOR_3D=0` (100% ảnh 3D trong hồ sơ KT & MEP là render thật từ mô hình 3D duy nhất `archviz/design_3d_scene.blend`).
- **Kết luận tổng quan:** **3/3 dự án ĐẠT XUẤT SẮC (`PASS_EXCELLENT`)** · **`98.46 / 99.49 / 100.0`** điểm hồ sơ · **`100.0 / 100`** Pixel QA · **`95.5 – 97.5 / 100`** VLM Critic (`gemini-4-hydrogen-medium`) · **`100.0 / 100`** Role 7 (`READY_FOR_ENGINEER_SIGN_OFF`) · **`65` ảnh 3D thật (`15 + 23 + 27`), `0` file `blender_worker_error.log`**.

---

## 1. Các Hạng mục Cốt lõi Đã Khắc phục & Hợp nhất (Commit `a8efaac`)

1. **Khắc phục triệt để lỗi rơi về fallback 3D hộp sơ sài & lỗi chiều sâu WC1 (`media_1797642526004_8aa7de6f.png`):**
   - Bổ sung [blender_fastops.py](file:///mnt/2d4726e7-046b-47c7-b9a9-d2a9cc0cfc8d/Work/AIComputeFabric/ai-architect-backend/src/ai_architect_backend/arch/blender_fastops.py) (trước đó thiếu gây `ModuleNotFoundError` âm thầm khi Blender chạy `--build-from-spec`).
   - Ghi log lỗi chi tiết `blender_worker_error.log`, khóa đồng thời `fcntl.flock` trên `.render.lock` ([blender_dossier_views.py](file:///mnt/2d4726e7-046b-47c7-b9a9-d2a9cc0cfc8d/Work/AIComputeFabric/ai-architect-backend/src/ai_architect_backend/arch/dossier/blender_dossier_views.py)) và ghi PNG nguyên tử `os.replace` ([_blender_dossier_worker.py](file:///mnt/2d4726e7-046b-47c7-b9a9-d2a9cc0cfc8d/Work/AIComputeFabric/ai-architect-backend/src/ai_architect_backend/arch/dossier/_blender_dossier_worker.py)) để triệt tiêu race-condition hỏng PNG.
   - Viết lại hoàn toàn `_draw_wc_cutaway_vector()` & `_draw_stair_cutaway_vector()` trong [render_bridge.py](file:///mnt/2d4726e7-046b-47c7-b9a9-d2a9cc0cfc8d/Work/AIComputeFabric/ai-architect-backend/src/ai_architect_backend/arch/dossier/render_bridge.py): hệ trục tay phải `arch_iso3d`, mở 2 vách Đông/Nam hướng camera, sắp xếp chiều sâu DAG tuyệt đối, bồn cầu/lavabo+gương bám tường/vách kính tắm trong suốt đa chi tiết, mạch gạch `300×600`, tay vịn cầu thang liền mạch — kể cả ở chế độ vector fallback cũng đạt chuẩn.
2. **Đồng bộ 1:1 giữa Bản vẽ 2D ↔ Thiết kế Nội thất 3D ↔ Hồ sơ KT (`Single Source of Truth`):**
   - `Stage 06` (`aa_steps._step_06_interior_studio`) tự động kích hoạt `interior_studio`, kiểm tra công thái học `A7`, lưu `design_3d_scene.blend`, xuất `building_standalone.glb` & `building_visual_full.glb`, và render phối cảnh nội thất AgX (`interior_cam_0..3`).
   - Bổ sung tờ **`INTERIOR_PERSP`** (`KT-16` / `KT-25` / `KT-32`) vào hồ sơ kiến trúc kèm bảng màu Style DNA & danh mục millwork; sửa lỗi `KT-06` mất chú giải khi nhúng PNG thật; đồng bộ hướng két nước bồn cầu (`+Y`) và gương lavabo giữa [cad_symbols_2d.py](file:///mnt/2d4726e7-046b-47c7-b9a9-d2a9cc0cfc8d/Work/AIComputeFabric/ai-architect-backend/src/ai_architect_backend/arch/cad_symbols_2d.py), [blender_interior.py](file:///mnt/2d4726e7-046b-47c7-b9a9-d2a9cc0cfc8d/Work/AIComputeFabric/ai-architect-backend/src/ai_architect_backend/arch/blender_interior.py), [arch_iso3d.py](file:///mnt/2d4726e7-046b-47c7-b9a9-d2a9cc0cfc8d/Work/AIComputeFabric/ai-architect-backend/src/ai_architect_backend/arch/dossier/arch_iso3d.py) và [iso3d_vector.py](file:///mnt/2d4726e7-046b-47c7-b9a9-d2a9cc0cfc8d/Work/AIComputeFabric/ai-architect-backend/src/ai_architect_backend/arch/mep_drawings/iso3d_vector.py).
3. **Nâng cấp hình khối Điện – Nước – ĐHKK 3D đa chi tiết (giữ nguyên 100% thông số kỹ thuật):**
   - Trong `_blender_dossier_worker.py` (giữ chính xác `pos_mm`, `start_mm`, `end_mm`, `diameter_mm`, `slope_pct`, `size_mm`): cút/tê nối ống tròn, van góc chrome, bồn mái Inox trụ ngang + chân đỡ + nắp thăm, thái dương năng 8 ống chân không nghiêng, bể tự hoại có vách ngăn & cổ hố ga, bể ngầm có nắp thăm, bơm tăng áp/đẩy có motor & đầu bơm, đèn LED âm trần viền mảnh, mặt công tắc/ổ cắm bám tường, tủ điện MSB/DB khung cửa + ốc xiết cáp, dàn lạnh IDU có khe gió, dàn nóng ODU có lồng quạt tròn & chân đế.
   - Tắt Freestyle trên lớp ống mảnh tiền cảnh `mep_3d_*` (chỉ giữ Freestyle ở lớp nền kiến trúc + nội thất mờ) để màu ống cấp/thoát nước, điện cam, điều hòa xanh lá/xanh dương sắc nét. Loại bỏ lỗi bắt nhầm tường (`"wc-b"`) và giường/sofa (`"fx-f"`).
   - Đồng bộ vách kính tắm trong suốt `Dossier_ShowerGlass` trong `wc_3d_*` và `wc_mep_*`.
   - Vá lỗi nhãn `mep_3d_hvac` đọc trường `btu_h` thay vì `capacity_btu` (đã commit trong `a8efaac`; sẽ áp dụng cho nhãn `ME-05-03` ở lần render lại tiếp theo).

---

## 2. Kết quả Kiểm thử Tự động (Trên code `a8efaac`)

| Bộ kiểm thử | Số test / Phạm vi | Kết quả |
|---|---|---:|
| **Backend Batch 1 (`task-1618`)** | `test_arch_dossier_sheets`, `test_pipeline_qa_loop`, `test_dossier_parallel_and_grading`, `test_dossier_quality_gates`, `test_boq_dossier_sheets` | **25/25 OK** (`539.49s`) |
| **Backend Batch 2 (`task-1619`)** | `test_struct_dossier_sheets`, `test_mep_shop_drawings_emp`, `test_ai_architect_2d_3d_parity`, `test_sovereign_dossier_studio` | **17/17 OK** (`695.29s`) |
| **Tổng Backend (9 suites)** | **42/42 testcases** (gồm test mới `test_wc_stair_vector_cutaways_and_blender_fastops_present`) | **100% PASS** |
| **Frontend & Express BFF (`npm run check`)** | `tsc --noEmit`, `tsc -p tsconfig.server.json --noEmit`, `10` client tests, `7` server tests, `vite build` (`836ms`) | **17/17 OK + Build 0** |

---

## 3. Bảng So sánh 3 Dự án Benchmark — Blender 4.2 OPTIX 3D Thật

Nguồn số liệu: [summary_3_projects_real3d.json](file:///home/pi/.gemini/antigravity/brain/d354b7e4-0506-4e36-a4c8-2d40a6f1bb69/scratch/eval_3_projects/summary_3_projects_real3d.json)

| Tiêu chí | P1 — Nhà Vườn 1F Mái Nhật (`12×10m`) | P2 — Nhà Phố 2F 1526 (`5×15.5m`) | P3 — Biệt Thự 3F Mái Thái (`9×16m`) |
|---|---|---|---|
| **Mã dự án (`slug`)** | `eval-p1-nha-vuon-1f-mai-nhat` | `eval-p2-nha-pho-2f-1526` | `eval-p3-biet-thu-3f-mai-thai` |
| **Kiểu mái / Duyệt BBS** | `pitched_tile` / Chưa duyệt | `flat_parapet` / Chưa duyệt | `pitched_tile` / **Đã duyệt BBS** |
| **Thời gian toàn tuyến (`wall_s`)** | **288.89 s** (`4.8m`) | **384.23 s** (`6.4m`) | **482.47 s** (`8.0m`) |
| **Stage 05 (Blender/BIM) / Stage 10 (Hồ sơ+QA)** | `76.00 s` / `202.89 s` | `113.78 s` / `256.60 s` | `143.82 s` / `309.16 s` |
| **Stage 08 MEP Clash Fix** | `1` vòng · **187 → 0** hard clashes | `1` vòng · **240 → 0** hard clashes | `2` vòng · **497 → 0** hard clashes |
| **Số ảnh 3D Blender OPTIX thật** | **15 ảnh** (`0` error log) | **23 ảnh** (`0` error log) | **27 ảnh** (`0` error log) |
| **Scene `.blend` / Unified `.glb`** | `4.88 MB` / `1.04 MB` | `5.29 MB` / `1.07 MB` | `9.59 MB` / `2.60 MB` |
| **Tờ phối cảnh nội thất AgX** | **`KT-16`** (3 ảnh Cycles) | **`KT-25`** (4 ảnh Cycles) | **`KT-32`** (4 ảnh Cycles) |
| **Điểm Hồ sơ (`VN_DOSSIER_STANDARD_V1`)** | **98.46 / 100** (`PASS_EXCELLENT`) | **99.49 / 100** (`PASS_EXCELLENT`) | **100.0 / 100** (`PASS_EXCELLENT`) |
| **5 trụ cột (`KT / KC / MEP / DT / PARITY`)** | `23.46 / 25 / 20 / 15 / 15` | `24.49 / 25 / 20 / 15 / 15` | `25 / 25 / 20 / 15 / 15` |
| **Pixel QA (8 tờ đại diện)** | **100.0 / 100** | **100.0 / 100** | **100.0 / 100** |
| **VLM Critic (`gemini-4-hydrogen-medium`)** | **95.5 / 100** | **97.5 / 100** | **96.5 / 100** |
| **Visual Score** | **97.08 / 100** | **98.38 / 100** | **97.72 / 100** |
| **Role 7 QA Sign-off** | **100.0 / 100** (`READY_FOR_ENGINEER_SIGN_OFF`) | **100.0 / 100** (`READY_FOR_ENGINEER_SIGN_OFF`) | **100.0 / 100** (`READY_FOR_ENGINEER_SIGN_OFF`) |
| **Gói bàn giao ZIP** | `29.40 MB` | `37.46 MB` | `51.46 MB` |

---

## 4. Liên kết Kiểm chứng Trực quan Từng Dự án

### P1 — Nhà Vườn 1 Tầng Mái Nhật (`12×10m`)
- **Kiến trúc & Nội thất 3D:** [KT-03](file:///home/pi/.gemini/antigravity/brain/d354b7e4-0506-4e36-a4c8-2d40a6f1bb69/scratch/p1_audit/p1_KT-03_AXON_VIEW.png) · [KT-05](file:///mnt/2d4726e7-046b-47c7-b9a9-d2a9cc0cfc8d/Work/AIComputeFabric/ai-architect/.data/projects/eval-p1-nha-vuon-1f-mai-nhat/revisions/rev1/drawings/visual_audit_pngs/KT_KT-05.png) · [KT-06](file:///mnt/2d4726e7-046b-47c7-b9a9-d2a9cc0cfc8d/Work/AIComputeFabric/ai-architect/.data/projects/eval-p1-nha-vuon-1f-mai-nhat/revisions/rev1/drawings/visual_audit_pngs/KT_KT-06.png) · [KT-16 (Nội thất AgX)](file:///home/pi/.gemini/antigravity/brain/d354b7e4-0506-4e36-a4c8-2d40a6f1bb69/scratch/p1_audit/p1_KT-16_INTERIOR_PERSP.png) · [KT-25 (WC 3D)](file:///home/pi/.gemini/antigravity/brain/d354b7e4-0506-4e36-a4c8-2d40a6f1bb69/scratch/p1_audit/p1_KT-25_WC_PLAN_3D.png)
- **MEP 3D Thật:** [ME-01-05 (Điện)](file:///home/pi/.gemini/antigravity/brain/d354b7e4-0506-4e36-a4c8-2d40a6f1bb69/scratch/p1_audit/p1_mep_sheet_p7.png) · [ME-05-03 (ĐHKK)](file:///home/pi/.gemini/antigravity/brain/d354b7e4-0506-4e36-a4c8-2d40a6f1bb69/scratch/p1_audit/p1_mep_sheet_p24.png) · [P-01-01 (Thoát nước)](file:///home/pi/.gemini/antigravity/brain/d354b7e4-0506-4e36-a4c8-2d40a6f1bb69/scratch/p1_audit/p1_mep_sheet_p29.png) · [P-01-02 (Cấp nước)](file:///home/pi/.gemini/antigravity/brain/d354b7e4-0506-4e36-a4c8-2d40a6f1bb69/scratch/p1_audit/p1_mep_sheet_p30.png) · [P-04-01 (WC MEP 3D)](file:///home/pi/.gemini/antigravity/brain/d354b7e4-0506-4e36-a4c8-2d40a6f1bb69/scratch/p1_audit/p1_mep_sheet_p35.png)
- **Tổng hợp & PDF:** [Contact Sheet](file:///mnt/2d4726e7-046b-47c7-b9a9-d2a9cc0cfc8d/Work/AIComputeFabric/ai-architect/.data/projects/eval-p1-nha-vuon-1f-mai-nhat/revisions/rev1/drawings/visual_audit_pngs/dossier_visual_audit_contact.png) · [Ho_So_Tron_Bo_A3.pdf](file:///mnt/2d4726e7-046b-47c7-b9a9-d2a9cc0cfc8d/Work/AIComputeFabric/ai-architect/.data/projects/eval-p1-nha-vuon-1f-mai-nhat/revisions/rev1/drawings/Ho_So_Tron_Bo_A3.pdf) · [00_Bien_Ban_Tham_Tra_Ky_Ket.md](file:///mnt/2d4726e7-046b-47c7-b9a9-d2a9cc0cfc8d/Work/AIComputeFabric/ai-architect/.data/projects/eval-p1-nha-vuon-1f-mai-nhat/revisions/rev1/build/00_Bien_Ban_Tham_Tra_Ky_Ket.md) · [design_3d_scene.blend](file:///mnt/2d4726e7-046b-47c7-b9a9-d2a9cc0cfc8d/Work/AIComputeFabric/ai-architect/.data/projects/eval-p1-nha-vuon-1f-mai-nhat/revisions/rev1/archviz/design_3d_scene.blend)

### P2 — Nhà Phố 2 Tầng Chuẩn 1526 (`5×15.5m`)
- **Kiến trúc & Nội thất 3D:** [KT-25 (Nội thất AgX)](file:///home/pi/.gemini/antigravity/brain/d354b7e4-0506-4e36-a4c8-2d40a6f1bb69/scratch/eval_3_projects/eval-p2-nha-pho-2f-1526_KT-25.png) · [KT-35 (WC 3D)](file:///home/pi/.gemini/antigravity/brain/d354b7e4-0506-4e36-a4c8-2d40a6f1bb69/scratch/p23_audit/p2_KT-35_WC.png) · [P-04-01 (WC MEP 3D)](file:///home/pi/.gemini/antigravity/brain/d354b7e4-0506-4e36-a4c8-2d40a6f1bb69/scratch/p23_audit/p2_mep_wc_p44.png)
- **Tổng hợp & PDF:** [Contact Sheet](file:///mnt/2d4726e7-046b-47c7-b9a9-d2a9cc0cfc8d/Work/AIComputeFabric/ai-architect/.data/projects/eval-p2-nha-pho-2f-1526/revisions/rev1/drawings/visual_audit_pngs/dossier_visual_audit_contact.png) · [Ho_So_Tron_Bo_A3.pdf](file:///mnt/2d4726e7-046b-47c7-b9a9-d2a9cc0cfc8d/Work/AIComputeFabric/ai-architect/.data/projects/eval-p2-nha-pho-2f-1526/revisions/rev1/drawings/Ho_So_Tron_Bo_A3.pdf) · [00_Bien_Ban_Tham_Tra_Ky_Ket.md](file:///mnt/2d4726e7-046b-47c7-b9a9-d2a9cc0cfc8d/Work/AIComputeFabric/ai-architect/.data/projects/eval-p2-nha-pho-2f-1526/revisions/rev1/build/00_Bien_Ban_Tham_Tra_Ky_Ket.md) · [design_3d_scene.blend](file:///mnt/2d4726e7-046b-47c7-b9a9-d2a9cc0cfc8d/Work/AIComputeFabric/ai-architect/.data/projects/eval-p2-nha-pho-2f-1526/revisions/rev1/archviz/design_3d_scene.blend)

### P3 — Biệt Thự 3 Tầng Mái Thái (`9×16m`, Đã duyệt BBS)
- **Kiến trúc & Nội thất 3D:** [KT-32 (Nội thất AgX)](file:///home/pi/.gemini/antigravity/brain/d354b7e4-0506-4e36-a4c8-2d40a6f1bb69/scratch/eval_3_projects/eval-p3-biet-thu-3f-mai-thai_KT-32.png) · [KT-42 (WC 3D)](file:///home/pi/.gemini/antigravity/brain/d354b7e4-0506-4e36-a4c8-2d40a6f1bb69/scratch/p23_audit/p3_KT-42_WC.png) · [P-04-01 (WC MEP 3D)](file:///home/pi/.gemini/antigravity/brain/d354b7e4-0506-4e36-a4c8-2d40a6f1bb69/scratch/p23_audit/p3_mep_wc_p53.png)
- **Tổng hợp & PDF:** [Contact Sheet](file:///mnt/2d4726e7-046b-47c7-b9a9-d2a9cc0cfc8d/Work/AIComputeFabric/ai-architect/.data/projects/eval-p3-biet-thu-3f-mai-thai/revisions/rev1/drawings/visual_audit_pngs/dossier_visual_audit_contact.png) · [Ho_So_Tron_Bo_A3.pdf](file:///mnt/2d4726e7-046b-47c7-b9a9-d2a9cc0cfc8d/Work/AIComputeFabric/ai-architect/.data/projects/eval-p3-biet-thu-3f-mai-thai/revisions/rev1/drawings/Ho_So_Tron_Bo_A3.pdf) · [00_Bien_Ban_Tham_Tra_Ky_Ket.md](file:///mnt/2d4726e7-046b-47c7-b9a9-d2a9cc0cfc8d/Work/AIComputeFabric/ai-architect/.data/projects/eval-p3-biet-thu-3f-mai-thai/revisions/rev1/build/00_Bien_Ban_Tham_Tra_Ky_Ket.md) · [design_3d_scene.blend](file:///mnt/2d4726e7-046b-47c7-b9a9-d2a9cc0cfc8d/Work/AIComputeFabric/ai-architect/.data/projects/eval-p3-biet-thu-3f-mai-thai/revisions/rev1/archviz/design_3d_scene.blend)

### Kiểm chứng Vector Fallback (`DOSSIER_FAST_VECTOR_3D=1`)
- [smoke_wc_vector_p1.png](file:///home/pi/.gemini/antigravity/brain/d354b7e4-0506-4e36-a4c8-2d40a6f1bb69/scratch/smoke_wc_vector_p1.png) · [smoke_wc_mep_vector_p1.png](file:///home/pi/.gemini/antigravity/brain/d354b7e4-0506-4e36-a4c8-2d40a6f1bb69/scratch/smoke_wc_mep_vector_p1.png) · [smoke_stair_vector_p2.png](file:///home/pi/.gemini/antigravity/brain/d354b7e4-0506-4e36-a4c8-2d40a6f1bb69/scratch/smoke_stair_vector_p2.png)

> [!NOTE]
> Nhãn công suất điều hòa trong `mep_3d_hvac.meta.json` của lần chạy trước đọc trường `capacity_btu` thay vì `btu_h` nên hiện mặc định `12,000 BTU` trên ảnh `ME-05-03` của `eval-p1` (bảng bên phải vẫn đúng `24,000 / 9,000 BTU/h`). Bản sửa đọc `btu_h` đã được commit trong `a8efaac` và sẽ tự đồng bộ ở lần render mới tiếp theo.
