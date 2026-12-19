# Kế hoạch Kiến trúc & Tích hợp: Clone Luồng `ai_architect` trên CadFabric (Theo Phương án B)

> **Tài liệu bàn giao triển khai (Implementation Handoff Plan)**  
> **Đối tượng mục tiêu**: Tích hợp hai chiều giữa Backend **CadFabric** (`ai-compute-fabric/tools/cad-fabric`) và Frontend **AI Architect** (`ai-architect`) theo luồng B2C 10 bước (**Phương án B**), không phá vỡ luồng `arch` và `mech` hiện hữu của CadFabric.

---

## 1. Tổng quan & Mục tiêu kiến trúc (Phương án B)

### 1.1. Giữ nguyên trải nghiệm B2C 10 bước (Phương án B)
Người dùng cuối (chủ đầu tư / khách hàng) vẫn đi theo trình tự trực quan "xem concept 3D + biết khái toán sớm trước khi đi sâu kỹ thuật":

1. `01. Yêu cầu` *(Đề bài, khu đất, số tầng, công năng, ngân sách mục tiêu)*
2. `02. Concept Ngoại thất` *(đổi nhãn từ `02. Ngoại thất` — xem 3D khối dáng & mặt tiền sớm, chọn/chỉnh 9 nhóm vật liệu & chi tiết)*
3. `03. Khái toán m²` *(đổi nhãn từ `03. Ngân sách` — ước tính nhanh theo m² quy đổi, chọn gói saving/standard/premium, Auto-fit theo ngân sách)*
4. `04. Mặt bằng 2D` *(chỉnh công năng chi tiết từng tầng, cửa/thang/phòng & chốt kiến trúc)*
5. `05. 3D / BIM` *(tách tầng, mặt cắt A-A, đo khoảng cách 3D, 10 tham số hình học BIM)*
6. `06. Nội thất` *(phối cảnh & chỉnh vị trí/xoay/đổi mẫu/xóa đồ nội thất từng phòng)*
7. `07. Kết cấu` *(móng – cột – dầm – sàn – mái X-Ray, loại móng, mác bê tông/thép, kiểm tra TCVN)*
8. `08. MEP` *(6 hệ thống điện/chiếu sáng/cấp-thoát nước/HVAC/PCCC, kiểm tra & xử lý va chạm 3D thật)*
9. `09. Dự toán BOQ` *(đổi nhãn từ `09. Dự toán` — bóc tách chi tiết IFC4, so sánh gói vật tư, tối ưu chi phí, tô sáng 3D theo hạng mục)*
10. `10. Hồ sơ` *(danh mục bản vẽ A3/DXF/IFC4/XLSX, kiểm duyệt chữ ký, đóng gói ZIP bàn giao)*

### 1.2. Chiến lược Clone Profile `id="ai_architect"` trên CadFabric
CadFabric đã có sẵn kiến trúc đa luồng (`pipelines/base.py` `Profile` và `pipelines/registry.py`) cho phép mỗi loại dự án có file cấu hình bước, hợp đồng đầu vào/đầu ra và `STEP_FUNCS` độc lập mà **không đụng chạm** tới `arch` (`arch_profile.py`) hay `mech` (`mech_profile.py`).

Ta sẽ tạo một Profile mới hoàn chỉnh:
- **`Profile(id="ai_architect", ...)`** trong `src/cadfabric/pipelines/ai_architect_profile.py`.
- Binding mặc định qua `<project>/pipeline.json`: `{"schema": "cadfabric.pipeline.v1", "active": "ai_architect"}`.
- **Single Source of Truth**: Mọi thay đổi ở cả 10 bước trên UI đều đọc/ghi thống nhất vào `revisions/revN/design_spec.json` (và nâng phiên bản `revN -> revN+1` có kiểm soát khi có sửa đổi cấu trúc/kiến trúc lớn).

### 1.3. Cơ chế "Two-Phase Progressive Synthesis" giải quyết nghịch lý thứ tự B2C vs Kỹ thuật BIM
Vì Phương án B cho xem **`02. Concept Ngoại thất`** và **`03. Khái toán m²`** *trước* **`04. Mặt bằng 2D`**, Backend cần áp dụng mô hình tổng hợp 2 pha trên cùng `design_spec.json`:

1. **Pha 1 — `CONCEPT_SEED` (GĐ 01 → 03)**:
   - Ngay sau GĐ 01, backend sinh nhanh `design_spec.json` ban đầu (`schema_stage: "CONCEPT_SEED"`) kèm mặt bằng sơ bộ mặc định theo diện tích đất & số tầng + kích hoạt khối dáng 3D ngoại thất (`building_standalone.glb` nhẹ hoặc mesh tổng hợp theo vùng) để GĐ 02 hiển thị ngay và chỉnh 9 bộ phận mặt tiền (`< 500ms` cho patch JSON, ~3–8s cho GLB preview).
   - GĐ 03 chạy **Mode 1 (`quick_m2_estimate`)** trên `cost_vn.py` tính khái toán tức thời (`< 150ms`) mà không cần đợi chốt nội thất/MEP chi tiết.
2. **Pha 2 — `ARCHITECTURAL_FROZEN` → `FULL_BIM` (GĐ 04 → 10)**:
   - Khi người dùng xác nhận **`04. Mặt bằng 2D`** (hoặc chạy đồng bộ ngược từ bản vẽ 2D), backend chạy cổng kiểm kiến trúc `arch_checks.py` (`A1..A6`), khóa `schema_stage: "ARCHITECTURAL_FROZEN"`, và tự động tái tổng hợp/đồng bộ các tầng dưới: kết cấu sơ bộ (`struct_presize.py`), định tuyến MEP (`mep_router.py`, `elec_router.py`, `subsystems/*`), IFC4 (`design.ifc`), QTO/BOQ Mode 2 (`cost_vn.py`), va chạm 3D (`clash3d.py`) và bản vẽ (`drawings_2d.py`, `drawings_mep_struct.py`).
   - Nhờ vậy: trải nghiệm người dùng B2C mượt mà ở GĐ 01–03, nhưng từ GĐ 04–10 toàn bộ số liệu kết cấu, MEP, khối lượng và hồ sơ đều dựa trên **mặt bằng đã chốt thật 100%**.

### 1.4. Khắc phục UX Thanh Stepper cho Phương án B
- Đổi nhãn hiển thị trong `ai-architect/src/data/stagesData.js` và `workflowStages.js`:
  - Bước 2: `Concept Ngoại thất`
  - Bước 3: `Khái toán m²`
  - Bước 9: `Dự toán BOQ`
- Đồng bộ `completedStages` và `staleStages` trong `ai-architect/src/state/store.js`:
  - Khi nạp một dự án CadFabric đã hoàn chỉnh (vd: `rev2` có đủ IFC, BOQ, ArchViz), đánh dấu đúng trạng thái hoàn thành từ `flow/state.json` / `stage_scorecard.json` thay vì để các bước trung gian bị mất dấu `✓` khi nhảy URL `?stage=8` hoặc `?stage=10`.
  - Khi người dùng sửa dữ liệu ở bước thượng nguồn (vd: đổi số tầng/kích thước đất ở GĐ 01 hoặc sửa phòng ở GĐ 04), tự động đánh dấu `staleStages` theo DAG của `contract.json` để gợi ý đồng bộ lại thay vì âm thầm lệch số liệu.

---

## 2. Sơ đồ kiến trúc tổng thể

```mermaid
flowchart LR
  subgraph FE["Frontend: AI Architect (Browser / Three.js + Vanilla JS)"]
    UI10["10-Stage Studio UI<br/>(Stages 01-10 + Chat + Stepper)"]
    Store["ArchitectStore<br/>(store.js + cadfabric state)"]
    Eng3D["House3DEngine &<br/>CadGeometryEngine (GLB + X-Ray)"]
    FP2D["FloorplanStudioController<br/>(2D SVG Editor + A1-A6 Badges)"]
    Pres["CadFabricPresenter<br/>(Auto-Tour & Mouse Replay)"]
  end

  subgraph GW["Unified Node/TS Gateway (ai-architect/server.ts)"]
    Auth["Auth / Billing / Credits<br/>(/api/auth/*, /api/billing/*)"]
    Adp["cadfabricAdapter.ts<br/>(Bundle Normalizer & WebP Cache)"]
    Proxy["CadFabric V2 Proxy &<br/>SSE Event Relay (/api/cadfabric/v2/*)"]
  end

  subgraph PY["Backend Engine: CadFabric (Python)"]
    Reg["pipelines/registry.py<br/>Profile: id='ai_architect'"]
    Steps["aa_steps.py &<br/>aa_contract.json (DAG)"]
    Mut["spec_bridge.py +<br/>chat_edit.py + bim_params.py"]
    Kernel["arch_checks.py (A1-A6) +<br/>struct_presize.py + mep_router.py +<br/>clash3d.py + cost_vn.py"]
    Blender["Headless Blender Worker<br/>(blender_arch.py standalone_mode +<br/>CF_STOREY__CF_PART naming)"]
    Files[("revisions/revN/<br/>design_spec.json, design.ifc,<br/>building_standalone.glb, cost/, drawings/")]
  end

  UI10 <--> Store
  Store <--> Eng3D
  Store <--> FP2D
  Pres --> UI10
  Store <-->|"REST JSON + Binary GLB/WebP"| GW
  GW <-->|"SSE Progress Stream"| Store
  Auth --> GW
  Adp <--> Files
  Proxy <-->|"HTTP / Subprocess RPC"| Reg
  Reg --> Steps
  Steps --> Mut
  Mut --> Kernel
  Kernel <--> Files
  Kernel --> Blender
  Blender --> Files
```

---

## 3. Bảng ánh xạ chi tiết 10 giai đoạn (Phương án B ↔ Profile `ai_architect`)

| GĐ | Tên Phương án B (Frontend) | Mục tiêu Trải nghiệm Người dùng | Step ID trong `ai_architect` Profile | Module CadFabric sử dụng / mở rộng | Input → Output chính (`contract.json`) | Độ trễ mục tiêu & Cơ chế chạy | Trình diễn CAD / 3D tương ứng |
|---|---|---|---|---|---|---|---|
| **01** | **Yêu cầu** *(Đề bài)* | Nhập kích thước đất, số tầng, phòng, phong cách, ngân sách hoặc chọn/tải ảnh mẫu nhà → AI chốt thông số ngay | `aa_01_intake` | `req_matrix.py`, `typology_registry.py`, **mới: `aa_intake.py`** | Prompt / Template / Ảnh → `design_spec.json` (`CONCEPT_SEED`), `reports/requirement_matrix.json` | `< 400ms` (Sync REST) | Cinema intro / Preset 3D preview ở màn hình chào |
| **02** | **Concept Ngoại thất** | Xem phối cảnh + mô hình 3D độc lập (không nhà 2 bên), rê chuột vẽ CAD từng tầng, click chọn & đổi màu/vật liệu 9 bộ phận | `aa_02_exterior_concept` | `blender_arch.py` (`standalone_mode=True` + node naming `CF_STOREY_*__CF_PART_*`), `chat_edit.py` (mở rộng ngoại thất), `archviz/pipeline.py` | `design_spec.json` → `ai_architect/building_standalone.glb`, `ai_architect/01_facade_standalone.png`, `02_axonometric_standalone.png` | Patch spec `< 250ms`; Build GLB async `3–8s` + SSE | `CadWorkspaceController` vẽ CAD từng tầng khớp chiều cao thật → nạp GLB PBR đầy đủ |
| **03** | **Khái toán m²** | Kéo ngân sách mục tiêu, chọn gói *Tiết kiệm / Chuẩn / Cao cấp*, bấm *AI tự co giãn cho vừa túi tiền* | `aa_03_quick_budget` | `cost_vn.py` (Mode 1 `quick_m2_estimate`), `material_tiers.py`, **mới: `budget_autofit.py`** | `design_spec.json`, `norms_materials/*` → `cost/quick_estimate.json` | `< 150ms` (Sync REST) | `Stage3BudgetHudController` quét tia 3D trên `building_standalone.glb` + callout 2 bên |
| **04** | **Mặt bằng 2D** | Kéo tường/cửa/phòng/thang/nội thất trên SVG, thêm tầng, AI cảnh báo lỗi quy chuẩn ngay khi vẽ, chốt mặt bằng | `aa_04_floorplan_freeze` | `arch_checks.py` (`A1..A6`), `stair_studio.py`, **mới: `floorplan_sync.py`** | JSON 2D từ `floorplanModel.js` ↔ `design_spec.json` (`ARCHITECTURAL_FROZEN`), `build/check_report.json`, `build/codecheck.json` | Sync SVG `< 200ms`; Validate `A1..A6` `< 400ms` | Vẽ tay AI bằng con trỏ trên SVG 2D từng tầng (`Tầng 1..4`) + badge kiểm cổng A1–A6 |
| **05** | **3D / BIM** | Tách tầng 3D (Exploded), Mặt cắt A-A, Ẩn mái/tường, Đo 2 điểm 3D, chỉnh 10 thanh trượt BIM (`floorHeight`, `windowRatio`…) | `aa_05_bim_parametric` | `engine.py` (`build_ifc_and_glb`), `blender_arch.py`, **mới: `bim_params.py`** | `design_spec.json` (10 tham số BIM) → `build/design.ifc`, `build/element_map.json`, `ai_architect/building_standalone.glb` (có tag tầng/bộ phận) | Param update `< 300ms`; Re-export IFC/GLB async `3–10s` + SSE | `House3DEngine` bật GLB thật phân tầng `CF_STOREY_*` hỗ trợ Explode & Cut |
| **06** | **Nội thất** | Xem render ArchViz từng phòng, click pin món đồ để xoay/dịch/đổi mẫu/xóa, đổi tone màu & kịch bản ánh sáng | `aa_06_interior_studio` | `chat_edit.py` (furniture ops), `web_arch.py` (`/api/arch/furnish/*`), `blender_interior.py`, `archviz/viewer_glb.py` | `design_spec.json`, `archviz/scene/scene_manifest.json` (kèm tọa độ 2D pin chiếu từ camera) → `archviz/renders/final/05..08*.png` + WebP thumbs | Mutation `< 300ms`; Targeted single-room Cycles fast re-render async + SSE | `CadGeometryEngine` dựng không gian & đồ nội thất + trình diễn gallery phòng |
| **07** | **Kết cấu** | Bật/tắt 5 lớp X-Ray (`móng`, `cột`, `dầm`, `sàn`, `mái`), chọn móng đơn/băng/cọc, mác BT/thép, cảnh báo an toàn kết cấu | `aa_07_structure_sync` | `struct_presize.py`, `struct_builder.py`, `struct_import.py`, `arch_checks.py` (`A8_structural_presize`) | `design_spec.json` + overrides (`foundation_type`, `concrete_grade`, `steel_grade`) → `build/structure_check.json`, cập nhật `footings/columns/beams/slabs` | `< 300ms` (Sync REST + Gate A8) | Vỏ `building_standalone.glb` chuyển X-Ray mờ (`opacity: 0.14`) + overlay kết cấu CadFabric thật |
| **08** | **MEP** | Bật/tắt 6 lớp MEP (459 tuyến điện, 172 thiết bị, 5 tủ điện, 71 cấp thoát nước, 52 HVAC/PCCC), chạy *Kiểm tra xung đột* & *AI xử lý* | `aa_08_mep_coord` | `mep_router.py`, `elec_router.py`, `mep_loads.py`, `subsystems/*`, `clash3d.py`, **mới: `mep_clash_fix.py`** | `design_spec.json`, `build/design.ifc` → `build/clash_report.json`, `build/clash.bcf`, `build/clash_report.csv` | Route `< 500ms`; Exact 3D Clash `clash3d.py` async `2–6s` + SSE; Auto-resolve `< 500ms` | Vỏ `building_standalone.glb` chuyển X-Ray (`opacity: 0.18`) + overlay 6 hệ MEP thật & highlight điểm va chạm |
| **09** | **Dự toán BOQ** | Xem bảng BOQ Mode 2 chuẩn `Null != 0` & `Scope Ledger`, tô sáng 3D theo dòng BOQ, so sánh 3 gói vật tư, tối ưu chi phí | `aa_09_boq_cost` | `qto_engine.py`, `cost_vn.py`, `material_tiers.py`, `rebar_bbs.py`, `estimate_pdf.py` | `design_spec.json`, `build/design.ifc`, `build/element_map.json` → `cost/estimate.json`, `cost/boq.xlsx`, `cost/qto.csv`, `cost/estimate.pdf`, `cost/bbs.csv` | `< 400ms` (Sync REST khi đổi tier/tối ưu) | `building_standalone.glb` tô sáng trực tiếp cấu kiện theo `boq_to_elements` |
| **10** | **Hồ sơ** | Lọc danh mục bản vẽ theo bộ môn, xem trước PDF/PNG/2D, kiểm duyệt ký phát hành & tải gói ZIP hồ sơ thi công | `aa_10_handover` | `drawings_2d.py`, `drawings_mep_struct.py`, `permit_pack.py`, `flow_handover.py`, `stage_scorecard.py`, `engine.package_handover_zip` | Toàn bộ artifacts `revN` → `drawings/*.pdf|dxf`, `documents/ho_so_xin_phep/*`, `decisions.json`, `build/stage_scorecard.json`, `@package_zip` | List/Status `< 200ms`; Sinh PDF/DXF/ZIP async `2–8s` | Trình diễn đóng gói IFC4 + A3 PDF + DXF + XLSX + preview từng hồ sơ thật |

---

## 4. Ma trận Phân tích Khoảng trống Tính năng (Frontend có — Backend chưa có / chưa nối)

Dưới đây là toàn bộ **12 khoảng trống** được đối chiếu trực tiếp từ mã nguồn frontend (`ai-architect/src/*`) và backend (`cadfabric/*`):

| # | GĐ / Phạm vi | Tính năng đã có ở Frontend (`ai-architect`) | Tình trạng Backend CadFabric hiện tại | Giải pháp bổ sung & Mapping đề xuất |
|---|---|---|---|---|
| **1** | GĐ 01 (`renderStage01To05.js`, `store.js`) | Form & chat thu thập `landWidth`, `landLength`, `floors`, `bedrooms`, `style`, `targetBudgetM`, `purpose`, chọn template `HOUSE_TEMPLATES`, hoặc **tải ảnh mẫu nhà** (`data-s1-trigger-upload-tpl`) để trích xuất kiến trúc. | CadFabric chỉ nhận `design_spec.json` có sẵn (hoặc agent chat sinh offline); chưa có endpoint REST nhận payload GĐ 01 / ảnh mẫu để khởi tạo ngay dự án + `rev1/design_spec.json`. | Tạo `aa_intake.py` + `POST /api/cadfabric/v2/projects`: sinh `design_spec.json` (`CONCEPT_SEED`) theo kích thước đất, số tầng, mục đích (nhà ở / F&B) và map template/style (có hỗ trợ phân tích ảnh tham chiếu bằng Qwen/vision adapter hoặc preset fallback). |
| **2** | GĐ 02 (`renderStage01To05.js` `data-s2-*`) | Chỉnh trực tiếp 9 bộ phận mặt tiền (`partMaterials` với `walls`, `facade`, `roof`, `mainDoor`, `windows`, `balcony`, `railing`, `gateFence`, `garden`), kiểu mái (`roofType`), kiểu/cỡ/vị trí/số lượng cửa (`doorStyle`, `windowCount`…), ban công (`balconyStyle`, `balconyDepth`), lan can (`railingType`), cổng (`gateStyle`), thêm/xóa/di chuyển `trees`. | `chat_edit.py` mới chỉ hỗ trợ **7 op** (`add_fixture`, `remove_element`, `move_element`, `set_finish`, `set_palette`, `provide_lift`, `provide_reception`) — hoàn toàn chưa có op cho cửa đi/cửa sổ, lan can, ban công, cổng, cây xanh và vật liệu từng bộ phận `partMaterials`. | Mở rộng `spec_schema.py` (thêm khối `exterior_config` & `landscape_elements` chuẩn hóa) + bổ sung nhóm op ngoại thất vào `chat_edit.py` (`set_part_material`, `update_opening_group`, `set_balcony_railing`, `set_roof_type`, `set_gate_style`, `upsert_tree`). |
| **3** | GĐ 02 & GĐ 05 (`glbOptimizer.js`, `house3DEngine.js`, `blender_arch.py`) | GĐ 02 cho phép click trực tiếp lên **9 bộ phận** trên 3D để highlight/đổi vật liệu; GĐ 05 hỗ trợ **Tách tầng 3D (`exploded`)**, **Ẩn mái (`hideRoof`)**, **Ẩn tường (`hideWalls`)**, **Bật/tắt từng tầng (`visibleFloors`)**. | `glbOptimizer.js` gộp toàn bộ mesh theo `material.uuid` thành 1 nhóm phẳng để tối ưu draw call; đồng thời ở GĐ 05 nếu bật `exploded` thì `house3DEngine.js` phải ẩn GLB thật để rơi về nhà procedural! | Chuẩn hóa tên object khi export từ `blender_arch.py` dạng `CF_STOREY_<id>__CF_PART_<partId>__<name>` (vd: `CF_STOREY_F2__CF_PART_windows__WIN01`). Trong `glbOptimizer.js`, gộp mesh theo khóa kép **`(storeyId, partId, material.uuid)`** (~40–80 draw calls, vẫn cực nhẹ) → GLB thật hỗ trợ đầy đủ tách tầng 3D, ẩn mái/tường, ẩn từng tầng và click raycast 9 bộ phận! |
| **4** | GĐ 03 (`renderStage01To05.js` `data-s3-*`) | Thanh kéo `targetBudgetM`, nút **AI tự động cân đối kích thước & vật tư** (`data-s3-auto-fit`), chọn `tierId` (`saving`/`standard`/`premium`) và hiển thị 3D Budget Scan HUD. | `cost_vn.py` đã có Mode 1 (`quick_m2_estimate`) và `material_tiers.py` có so sánh 3 gói, nhưng chưa có API/hàm tối ưu ngược theo ngân sách mục tiêu (`auto-fit` diện tích / bậc hoàn thiện / tầng). | Tạo `budget_autofit.py` + `POST /api/cadfabric/v2/projects/:id/budget/simulate`: tính Mode 1 + `compare_material_tiers` trong `< 150ms`, khi gọi `auto_fit` thì đề xuất tổ hợp `(tierId, rearSetback/footprint, roofKind)` khớp `targetBudgetM` mà không vi phạm cổng A1–A6. |
| **5** | GĐ 04 (`floorplanModel.js`, `floorplanStudioController.js`, `store.js`) | Trình vẽ 2D hoàn chỉnh (vẽ tường, tạo phòng, kéo thả cửa/cầu thang/nội thất, thêm tầng `appendFloorToFloorplan`, đo kích thước, hiển thị vấn đề quy chuẩn). | Dữ liệu hiện tại chỉ đi **1 chiều** Backend → Frontend (`cadfabricAdapter.ts` convert `design_spec.json` sang Y-flipped `floorplan`). Khi user sửa trên GĐ 04, `design_spec.json` ở backend không đổi; `arch_checks.py` chưa được gọi live từ UI. | Tạo `floorplan_sync.py` + `PUT /api/cadfabric/v2/projects/:id/floorplan`: nhận JSON `floorplan.floors` (tự động đảo trục Y chuẩn mm), ánh xạ ngược vào `storeys`, `slabs`, `walls`, `openings`, `spaces`, `stairs`, chạy `arch_checks.run_all_arch_checks()` và trả về `validationIssues` thật (`A1..A6`) ngay lập tức. |
| **6** | GĐ 05 (`renderStage01To05.js` `data-s5-param`) | 10 thanh trượt tham số BIM (`floorHeight`, `ceilingHeight`, `mainDoorWidth`, `mainDoorHeight`, `windowRatio`, `extWallThickness`, `stairWidth`, `balconyDepth`, `roofSlope`, `skylightArea`). | `design_spec.json` lưu tách rời ở `storeys[].height_mm`, `openings[]`, `walls[].thickness_mm`, `stairs[]`, `railings[]`; chưa có API parametric re-compute theo 10 thanh trượt này. | Tạo `bim_params.py` + `PATCH /api/cadfabric/v2/projects/:id/bim-params`: cập nhật dây chuyền chiều cao tầng (`elevation_mm` tầng trên tự cộng dồn không gây khoảng hở), kích thước cửa chính/cửa sổ theo `windowRatio`, chiều rộng thang qua `stair_studio.py`, kiểm tra A1–A8 và trigger job rebuild GLB/IFC. |
| **7** | GĐ 06 (`renderStage06To10.js` `data-s6-*`) | Màn hình nội thất có các pin món đồ đặt lên ảnh render (`x%`, `y%`), hỗ trợ `rotate` (+15°), `nudge-left/right`, `swap` mẫu, `delete`, khôi phục phòng, đổi tone màu & ánh sáng. | CadFabric có `chat_edit.py` (`move_element`, `swap_sku`, `remove_element`, `set_finish`), `/api/arch/furnish/*`, `asset_slots()` rất mạnh nhưng **chưa xuất tọa độ chiếu 2D `(x%, y%)`** của đồ nội thất trên từng góc camera render, và chưa nối mutation từ GĐ 06 UI về `design_spec.json`. | Mở rộng `blender_arch.py` / `archviz/pipeline.py` lưu thêm `fixture_screen_pins` (tọa độ chuẩn hóa `0..100%` theo camera từng shot `05_interior_*`, `06_interior_*`) vào `scene_manifest.json`. Nối các nút `data-s6-*` gọi `POST /api/cadfabric/v2/projects/:id/spec/mutate` (qua `chat_edit.py`), cho phép re-render nhanh **đúng 1 shot** phòng đang xem (`shots: ["05_"]`, `samples: 64`) qua SSE! |
| **8** | GĐ 07 (`renderStage06To10.js` `data-s7-*`) | Chọn `foundationType` (`don` / `bang` / `coc`), `concreteGrade` (`M200`/`M250`/`M300`), `steelGrade` (`CB300-V`/`CB400-V`), xem `safetyAlert` theo tầng và TCVN 5574:2018. | `struct_presize.py` đọc `engineering_presize_vn.json` (mặc định tự quyết định cọc/đơn/băng theo số tầng & mác bê tông theo tầng); hiện tại chưa nhận override tường minh từ UI (`concreteGrade`, `steelGrade`, `foundationType`) qua API. | Mở rộng `struct_presize.py` đọc `spec.engineering_overrides.structure` (`foundation_type`, `concrete_grade`, `steel_grade`), tính lại tiết diện `footings/columns/beams/slabs`, kiểm tra cổng `A8_structural_presize` (vd: chọn móng đơn cho nhà >= 4 tầng phải trả về `safetyAlert` thật thay vì text giả lập ở `store.js`), nối qua `PATCH .../structure`. |
| **9** | GĐ 08 (`renderStage06To10.js` `data-s8-check-clash`, `stagesData.js` `MEP_CLASHES`) | Bấm *Kiểm tra xung đột* & *AI tự động xử lý*; nhưng hiện tại frontend dùng **2 item `MEP_CLASHES` fix cứng** trong `stagesData.js`! | `clash3d.py` chạy thật bằng `ifcopenshell` + `OCP` sinh `build/clash_report.json` + `clash.bcf`, có phân biệt `hard` / `soft`, kèm tọa độ 3D, `element_id` & `storey_id` thật — nhưng **chưa hề nối lên AI Architect**, và chưa có hàm tự động xử lý va chạm an toàn. | Nối `POST .../mep/clash-check` gọi `clash3d.detect()` (hoặc đọc `clash_report.json` đã build) trả danh sách xung đột thật kèm tọa độ 3D để highlight đỏ nhấp nháy trực tiếp trong `House3DEngine`. Thêm `mep_clash_fix.py` (`POST .../mep/clash-resolve`): tính toán độ lệch cao độ tránh dầm/tạo lỗ chờ xuyên dầm theo đúng rule, ghi patch an toàn vào `mep_runs`/`subsystem_runs` và re-check trả về `0 hard clashes`. |
| **10** | GĐ 09 (`renderStage06To10.js` `data-s9-*`) | Nút *Tối ưu 8–12% chi phí* (`data-s9-optimize`), *So sánh 2 phương án* (`data-s9-compare`), bảng BOQ, tô sáng 3D theo dòng BOQ (`data-s9-highlight`), tải Excel CSV/XLSX. | `cost_vn.py` đã tính sẵn `material_tiers_comparison`, `method_b_resources`, `boq_lines`, `procurement_bom`, xuất `boq.xlsx` & `estimate.pdf`, **chưa map `boq_lines` sang các ID bộ phận/nhóm mesh 3D** và nút *Tối ưu/So sánh* ở frontend đang dùng hệ số giả (`0.91`) thay vì gọi `cost_vn.py`. | Trong `cadfabricAdapter.ts` / `qto_engine.py`, xuất map `boqToParts` / `boqToElementIds` dựa trên `build/element_map.json` và WBS (`02_STRUCTURE`, `03_MASONRY_FINISH`, `05_DOORS_FACADE`, `06_SANITARY_MEP_KITCHEN`…) để click dòng BOQ tô sáng chính xác cấu kiện tương ứng trên `building_standalone.glb`. Nối `data-s9-optimize` / `data-s9-compare` với `material_tiers_comparison` thật. |
| **11** | GĐ 10 (`renderStage06To10.js` `data-s10-*`) | Lọc hồ sơ (`all`/`arch`/`structure`/`mep`), duyệt kiểm tra (`reviewStatus`), xem trước (`data-s10-preview`), tải từng tệp và tải gói ZIP tổng hợp. | `drawings_2d.py`, `permit_pack.py`, `flow_handover.py`, `engine.package_handover_zip()` đã tạo đủ PDF A3, DXF, IFC4, XLSX, `ho_so_xin_phep/INDEX.md`, `decisions.json`, nhưng `data-s10-toggle-review` chỉ đổi state local; ZIP tải từ UI cần gọi thẳng bundler thật thay vì client text. | Thêm `GET .../deliverables` (trả danh sách file thật phân loại `arch`/`structure`/`mep` từ `drawings/`, `cost/`, `build/`, `documents/`), `POST .../approvals` ghi `approvals.json`/`decisions.json` (chốt trạng thái `SHARED` → `PUBLISHED` chuẩn ISO 19650), và `GET .../package.zip` stream gói ZIP từ `engine.package_handover_zip`. |
| **12** | Xuyên suốt 10 GĐ (`chatController.js`, `Phiên bản`, `flow_locks.py`) | Chat chỉnh sửa tự do, Tab `Phiên bản` (so sánh/khôi phục snapshot), hệ thống `credits` & trạng thái `stageMode: 'designing'`. | CadFabric có sẵn lịch sử `revisions/rev1..revN`, `compare_mode.py`, `flow_locks.py` (khóa phần tử không cho AI sửa đè), `arch/studio/*` (họp bộ môn) và HTTP job runner (`web_arch.flow_run`, `job_state`). Hiện `server.ts` mới chỉ đọc tĩnh rev mới nhất. | Expose `GET .../revisions` + `GET .../revisions/compare?a=rev1&b=rev2`, `POST .../locks` (khóa phần tử từ menu chuột phải 3D), `POST .../chat-edit` (dịch câu lệnh tiếng Việt thành op cho `chat_edit.py`), và kênh **SSE Job Stream** (`/api/cadfabric/v2/jobs/:jobId/stream`) cập nhật tiến độ Blender/IFC realtime lên thanh progress bar của AI Architect. |

---

## 5. Thiết kế kỹ thuật chi tiết cho Luồng Clone (`ai_architect`)

### 5.1. Cấu trúc file đề xuất bên Backend CadFabric (`ai-compute-fabric/tools/cad-fabric`)
Không sửa đổi behavior mặc định của `arch_profile.py` và `mech_profile.py`. Thêm mới theo cấu trúc module hóa:

```text
src/cadfabric/
├── pipelines/
│   ├── ai_architect_profile.py        # Profile(id="ai_architect", ...) đăng ký vào registry.py
│   └── data/
│       └── ai_architect/
│           ├── steps.json             # 10 bước aa_01_intake .. aa_10_handover khớp Phương án B
│           └── contract.json          # Hợp đồng requires/uses/produces & stale DAG
└── arch/
    ├── aa_steps.py                    # STEP_FUNCS cho profile ai_architect (10 hàm nhẹ + tái sử dụng engine)
    ├── aa_intake.py                   # Sinh design_spec.json (CONCEPT_SEED) từ form/template/ảnh
    ├── budget_autofit.py              # Auto-fit quy mô & gói vật tư theo targetBudgetM (GĐ 03)
    ├── floorplan_sync.py              # Đồng bộ 2 chiều floorplanModel.js <-> design_spec.json + A1..A6 (GĐ 04)
    ├── bim_params.py                  # Tham số hóa 10 thanh trượt GĐ 05 lên design_spec.json
    ├── mep_clash_fix.py               # Phân tích & tự động đề xuất/sửa va chạm MEP-Kết cấu an toàn (GĐ 08)
    └── blender_arch.py                # (Mở rộng nhẹ) Đặt tên node CF_STOREY_<id>__CF_PART_<partId> khi export GLB
```

### 5.2. Định nghĩa `Profile` & `steps.json` mẫu cho `ai_architect`

```python
# src/cadfabric/pipelines/ai_architect_profile.py
import os, re
from .base import Profile, data_path

def _funcs():
    from ..arch import aa_steps
    return aa_steps.STEP_FUNCS

def _versions(pd):
    root = os.path.join(pd, "revisions")
    if not os.path.isdir(root):
        return []
    names = [d for d in os.listdir(root) if os.path.isdir(os.path.join(root, d)) and re.match(r"^rev\d+$", d)]
    return sorted(names, key=lambda x: int(re.sub(r"\D", "", x) or 0))

def make() -> Profile:
    return Profile(
        id="ai_architect",
        name_vi="AI Architect Interactive Studio (Phương án B)",
        domain="arch",
        desc_vi="Luồng 10 bước tương tác B2C: Yêu cầu -> Concept Ngoại thất -> Khái toán m² -> Mặt bằng 2D -> 3D/BIM -> Nội thất -> Kết cấu -> MEP -> Dự toán BOQ -> Hồ sơ.",
        flow_file="ai_architect_steps.json",
        base_steps=data_path("ai_architect", "steps.json"),
        contract=data_path("ai_architect", "contract.json"),
        funcs=_funcs,
        detect=lambda pd: os.path.isfile(os.path.join(pd, "ai_architect_steps.json")),
        versions=_versions,
        valid_version=lambda v: bool(re.match(r"^rev\d{1,4}$", str(v or ""))),
        anchor="design_spec.json",
        unchained=("aa_09_boq_cost", "aa_10_handover"),
        caps=("locks", "assets", "requirements", "rounds", "options", "brief", "graph"),
        inputs=("inputs",),
    )
```

*(Trong `pipelines/registry.py`, thêm `ai_architect_profile.make` vào `all_profiles()`. Vì `detect()` chỉ trả `True` khi có `ai_architect_steps.json` hoặc `pipeline.json` chọn `"active": "ai_architect"`, các dự án `arch` cũ vẫn giữ nguyên default `arch`.)*

### 5.3. Quy tắc đặt tên Node trong GLB (`CF_STOREY_<id>__CF_PART_<partId>`)
Để giải quyết triệt để **Khoảng trống #3** (vừa dùng GLB Cycles/Blender thật vừa tách tầng, ẩn tường/mái, tô sáng 9 bộ phận & BOQ), `blender_arch.py` gắn tiền tố chuẩn vào tên object trước khi export GLB:
- Tường ngoại thất tầng `F2` → `CF_STOREY_F2__CF_PART_walls__W_F2_FRONT`
- Hệ lam gỗ/ban công/bồn cây mặt tiền → `CF_STOREY_F2__CF_PART_facade__FE_LOUVER_01`
- Cửa sổ / kính → `CF_STOREY_F2__CF_PART_windows__WIN_F2_01`
- Cửa đi chính tầng `F1` → `CF_STOREY_F1__CF_PART_mainDoor__DOOR_MAIN_01`
- Sàn ban công → `CF_STOREY_F3__CF_PART_balcony__BALC_F3`
- Lan can kính/sắt → `CF_STOREY_F3__CF_PART_railing__RAIL_F3`
- Mái, pergola, giếng trời → `CF_STOREY_ROOF__CF_PART_roof__PERGOLA_01`
- Cổng & tường rào → `CF_STOREY_F1__CF_PART_gateFence__GATE_01`
- Sân sau, bồn cây, thảm thực vật → `CF_STOREY_F1__CF_PART_garden__YARD_01`

Phía frontend, [glbOptimizer.js](file:///mnt/2d4726e7-046b-47c7-b9a9-d2a9cc0cfc8d/Work/AIComputeFabric/ai-architect/src/cadfabric/glbOptimizer.js) chỉ cần đổi key gộp mesh từ `mat.uuid` sang `` `${storeyId}::${partId}::${mat.uuid}` `` và gắn `mesh.userData = { storeyId, partId, cfNodeNames }`. Kết quả: chỉ ~45–80 draw calls nhưng hỗ trợ 100% tách tầng, ẩn mái/tường, click đổi vật liệu 9 bộ phận và highlight BOQ trực tiếp trên mô hình thật!

### 5.4. Hợp đồng API `/api/cadfabric/v2/*` (qua `ai-architect/server.ts`)

| Endpoint | Method | Chức năng & Payload | Kết quả trả về / Ràng buộc |
|---|---|---|---|
| `/api/cadfabric/v2/projects` | `POST` | Tạo dự án mới + `rev1` (`aa_01_intake`) từ `{ landWidth, landLength, floors, bedrooms, style, purpose, targetBudgetM, templateId?, refImageBase64? }` | Trả `projectId`, `rev: "rev1"`, `bundle` đầy đủ để vào thẳng GĐ 02 |
| `/api/cadfabric/v2/projects/:id/spec/mutate` | `PATCH` | Áp dụng các op của `chat_edit.py` (ngoại thất 9 bộ phận, nội thất, chat NLP) kèm `{ rev, operations, createRevision?, ackWarnings? }` | Validate `validate_patch` + `flow_locks` trước khi ghi; trả `bundle` mới + `diffSummary` + `jobId?` nếu cần rebuild GLB |
| `/api/cadfabric/v2/projects/:id/budget/simulate` | `POST` | `{ rev, tierId, targetBudgetM, autoFit?: boolean }` | Gọi `cost_vn.py` Mode 1 + `material_tiers.py` + `budget_autofit.py`; trả bảng khái toán & gợi ý co giãn |
| `/api/cadfabric/v2/projects/:id/floorplan` | `PUT` | Đồng bộ mặt bằng 2D từ GĐ 04 (`floorplan.floors`) về `design_spec.json` | Gọi `floorplan_sync.py` + `arch_checks.py` (`A1..A6`); trả `validationIssues`, `design_spec` mới, đánh dấu `staleStages` |
| `/api/cadfabric/v2/projects/:id/bim-params` | `PATCH` | Cập nhật 10 tham số BIM GĐ 05 (`floorHeight`, `windowRatio`, `stairWidth`, `balconyDepth`…) | Gọi `bim_params.py`, tự động tính lại `elevation_mm` liên tầng, đẩy job rebuild IFC + GLB |
| `/api/cadfabric/v2/projects/:id/structure` | `PATCH` | `{ rev, foundationType, concreteGrade, steelGrade }` | Gọi `struct_presize.py` + `A8`; trả `columns/beams/footings/slabs` mới + `safetyAlert` thực từ TCVN |
| `/api/cadfabric/v2/projects/:id/mep/clash-check` | `POST` | Quét va chạm 3D thực trên `build/design.ifc` | Gọi `clash3d.py`; trả danh sách `{ id, severity, elementA, elementB, pointMm, storeyId, title, fix }` |
| `/api/cadfabric/v2/projects/:id/mep/clash-resolve` | `POST` | `{ rev, clashIds }` | Gọi `mep_clash_fix.py`, tự dịch cao độ ống / tạo ống chờ, re-verify `0 hard clashes`, trả `mepRuns` & `bundle` cập nhật |
| `/api/cadfabric/v2/projects/:id/boq/optimize` | `POST` | `{ rev, tierId, targetSavePct? }` | Gọi `cost_vn.py` + `material_tiers.py`; trả bảng so sánh 2 phương án thật, `boqRows`, `boqToParts` |
| `/api/cadfabric/v2/projects/:id/approvals` | `POST` | Cập nhật duyệt phát hành hồ sơ GĐ 10 (`decisions.json` / `approvals.json`) | Trả `infoState` (`WIP`/`SHARED`/`PUBLISHED`) |
| `/api/cadfabric/v2/projects/:id/package.zip` | `GET` | Xuất gói bàn giao hoàn chỉnh cho `?rev=revN` | Stream ZIP thật từ `engine.package_handover_zip` (kiểm tra path traversal) |
| `/api/cadfabric/v2/projects/:id/revisions` & `/compare` | `GET` | Liệt kê `rev1..revN` & diff 2 revision (diện tích, BOQ, thay đổi phần tử) | Nối trực tiếp tab `Phiên bản` của `ai-architect` |
| `/api/cadfabric/v2/jobs/:jobId/stream` | `GET (SSE)` | Stream tiến độ chạy Blender / IFC / ArchViz (`step`, `percent`, `message`, `done`, `bundleUrl`) | Cập nhật thanh progress bar của GĐ 02/05/06/08 theo thời gian thực |

---

## 6. Lộ trình triển khai theo từng Phase cho Agent thực thi

### Phase 0 — Khởi tạo Profile Clone & Chỉnh UX Phương án B
- **Backend**:
  - Tạo `pipelines/ai_architect_profile.py`, `pipelines/data/ai_architect/steps.json`, `pipelines/data/ai_architect/contract.json`, `arch/aa_steps.py`.
  - Đăng ký `ai_architect_profile.make` vào `pipelines/registry.py`.
- **Frontend**:
  - Cập nhật nhãn stepper Phương án B (`02. Concept Ngoại thất`, `03. Khái toán m²`, `09. Dự toán BOQ`) trong `ai-architect/src/data/stagesData.js` và `workflowStages.js`.
  - Sửa logic `completedStages` / `staleStages` trong `store.js` khi `applyCadFabricBundle()` nạp dự án đã hoàn thiện hoặc nhảy URL `?stage=`.
- **Kiểm chứng**: Unit test `pytest` kiểm tra `registry.describe()` nhận diện đúng `arch`, `mech` và `ai_architect` không xung đột; `npx tsc --noEmit` & `npm run build` pass.

### Phase 1 — Luồng GĐ 01–03 (Intake Seed + Layered Standalone GLB + Ngoại thất 9 bộ phận + Khái toán)
- **Backend**:
  - Viết `aa_intake.py` + `budget_autofit.py`.
  - Mở rộng `chat_edit.py` + `spec_schema.py` cho 9 bộ phận ngoại thất & cây xanh/cổng/mái/lan can.
  - Cập nhật `blender_arch.py` xuất node GLB theo quy tắc `CF_STOREY_<id>__CF_PART_<partId>__<name>` trong `standalone_mode`.
- **Gateway & Frontend**:
  - Thêm routes `/api/cadfabric/v2/projects`, `.../spec/mutate`, `.../budget/simulate`.
  - Nâng cấp `glbOptimizer.js` tách bucket theo `(storeyId, partId, material.uuid)` và `house3DEngine.js` hỗ trợ raycast 9 bộ phận trên GLB thật.
  - Nối các action GĐ 01, GĐ 02 (`data-s2-*`), GĐ 03 (`data-s3-*`) gọi API thật khi `state.cadfabric.active === true`.
- **Kiểm chứng**: Tạo dự án mới từ UI GĐ 01 → xem ngay GLB standalone tại GĐ 02 → đổi màu/vật liệu/mái → bấm Auto-fit ở GĐ 03 và kiểm tra Mode 1 khớp `cost_vn.py`.

### Phase 2 — Luồng GĐ 04–05 (Đồng bộ 2 chiều Mặt bằng 2D + Live A1–A6 + 10 Tham số BIM)
- **Backend**: Tạo `floorplan_sync.py` (kèm test đối xứng Y-flip khứ hồi 2D ↔ 3D) và `bim_params.py`. Đảm bảo mọi tầng tự kế thừa `storey.height_mm` (`elevation_mm` liên hoàn, không hở giữa các tầng).
- **Gateway & Frontend**:
  - Thêm `PUT .../floorplan` & `PATCH .../bim-params`.
  - Nối `FloorplanStudioController` (khi user chốt/sửa GĐ 04) đồng bộ ngược xuống `design_spec.json` và hiển thị kết quả `A1..A6` thật.
  - Nối `House3DEngine` chế độ **Tách tầng 3D (`exploded`)**, **Ẩn mái**, **Ẩn tường**, **Ẩn từng tầng** chạy trực tiếp trên các nhóm `CF_STOREY_*__CF_PART_*` của `cadfabricGlbGroup` thay vì ẩn GLB!
- **Kiểm chứng**: Sửa kích thước 1 phòng ở GĐ 04 → verify `check_report.json` cập nhật & sang GĐ 05 bật `Tách tầng 3D` thấy các tầng của `building_standalone.glb` tách mượt không rơi về nhà mặc định.

### Phase 3 — Luồng GĐ 06 (Nội thất tương tác & Fast Single-Shot Re-render)
- **Backend**: Cập nhật `blender_arch.py` / `archviz/pipeline.py` ghi `fixture_screen_pins` (`x_pct`, `y_pct`) vào `scene_manifest.json` cho từng camera nội thất; thêm chế độ fast single-room preview render (`shots: [targetShot]`).
- **Frontend**: `cadfabricAdapter.ts` xuất `roomsItems` thật với `(x, y)` từ `fixture_screen_pins`; nối `data-s6-action` (`rotate`, `nudge`, `swap`, `delete`) gọi `PATCH .../spec/mutate` và cập nhật ảnh render mới qua SSE.
- **Kiểm chứng**: Di chuyển/xoay/đổi mẫu bàn ăn trong phòng GĐ 06, verify `design_spec.json` thay đổi đúng `pos_mm`/`rot_deg`/`sku` và ảnh phòng được làm mới.

### Phase 4 — Luồng GĐ 07–08 (Kết cấu TCVN + Va chạm MEP 3D thật)
- **Backend**:
  - Mở rộng `struct_presize.py` hỗ trợ `engineering_overrides.structure` (`foundationType`, `concreteGrade`, `steelGrade`) và cảnh báo `A8_structural_presize`.
  - Tạo `mep_clash_fix.py` và kết nối `clash3d.py` trả clash thật + tự động chỉnh cao độ ống / tạo lỗ chờ an toàn.
- **Frontend**:
  - Nối `data-s7-foundation`, `data-s7-concrete`, `data-s7-steel` sang `PATCH .../structure` để nhận `safetyAlert` & tiết diện kết cấu thật.
  - Xóa sự phụ thuộc vào `MEP_CLASHES` tĩnh ở GĐ 08; nối `data-s8-check-clash` & `data-s8-resolve-clash` với `clash3d.py` và highlight vị trí va chạm 3D nhấp nháy trong `House3DEngine`.
- **Kiểm chứng**: Test chọn móng đơn cho nhà 4 tầng → hiện cảnh báo `A8` thật; chạy Clash Check GĐ 08 → trả kết quả `clash_report.json` → bấm Resolve → đạt `0 hard clashes`.

### Phase 5 — Luồng GĐ 09–10 (BOQ Thực + Tô sáng 3D + Hồ sơ & ZIP thật)
- **Backend & Adapter**: Tạo `boqToParts` map từ `element_map.json`; nối `POST .../boq/optimize` dùng `material_tiers_comparison`; nối `GET .../deliverables`, `POST .../approvals`, `GET .../package.zip` dùng `engine.package_handover_zip`.
- **Frontend**: Nối `data-s9-optimize`, `data-s9-compare`, `data-s9-highlight` (tô sáng trực tiếp nhóm part tương ứng trên `building_standalone.glb`) và `data-s10-download` tải file thật.
- **Kiểm chứng**: Click từng dòng BOQ ở GĐ 09 tô sáng đúng bộ phận trên GLB thật; tải ZIP ở GĐ 10 mở ra đủ `design.ifc`, `boq.xlsx`, PDF A3, DXF.

### Phase 6 — Xuyên suốt & Hồi quy E2E
- Bổ sung SSE Job Stream (`GET /api/cadfabric/v2/jobs/:jobId/stream`) + Chat NLP hai chiều (`POST .../chat-edit`) + Revision Compare (`compare_mode.py` ↔ tab `Phiên bản`) + Element Locks (`flow_locks.py`).
- Chạy full regression: `pytest` (cả `arch`, `mech`, và `ai_architect` mới), `npx tsc --noEmit` (client + server), `npm run build`, và E2E Chrome walkthrough 10 bước trên dự án **Nhà hàng Bánh Cuốn Cao Bằng** & 1 dự án tạo mới từ đầu với **0 console error** và **0 failed request**.

---

## 7. Ràng buộc kỹ thuật & Nguyên tắc không hồi quy (Guardrails cho Agent thực thi)

1. **Bảo toàn tuyệt đối các profile cũ**: Không làm hỏng hoặc thay đổi schema output của `arch_profile.py`, `mech_profile.py` và `flow_steps.json` gốc.
2. **Chế độ Standalone bắt buộc cho AI Architect**: Mọi GLB và ảnh ngoại thất dùng trong `ai_architect` phải kích hoạt `standalone_mode=True` (không xuất `CTX_AdjacentBuilding_*` hay khối đường phố `CTX_Asphalt`/`CTX_Sidewalk`).
3. **Kế thừa chiều cao tầng chuẩn xác**: Không bao giờ hardcode `3400 mm`; tường không có `height_mm` riêng bắt buộc phải kế thừa `storey.height_mm` (`elevation_mm` cộng dồn khít 100%, không tạo khe hở giữa tầng 1 và tầng 2).
4. **Kỷ luật Dự toán (`Null != 0` & `Scope Ledger`)**: Tuyệt đối không cộng `Mode 1 (khái toán m²)` vào `Mode 2 (BOQ chi tiết)`, không điền `0đ` cho hạng mục chưa có đơn giá, và không tính trùng `(element_id, work_code)`.
5. **Ngân sách hiệu năng WebGL / UI**:
   - GLB khi gộp theo `(storeyId, partId, material.uuid)` vẫn phải giữ dưới ~100 draw calls; `elecRuns` gộp bằng `THREE.LineSegments`; `mepRuns` / `columns` / `beams` gộp bằng `BufferGeometryUtils.mergeGeometries`.
   - Mọi ảnh preview trên UI phải đi qua endpoint thumbnail WebP (`/thumb?w=480|960`) kèm chặn path traversal (`404`).
   - Dừng vòng lặp 3D (`setPaused(true)`) khi viewport 3D ẩn; không đọc `getBoundingClientRect()` trong loop 60fps.
   - Bảo vệ RAM trước khi gọi Blender headless (`min_free_ram_gb >= 6`).
