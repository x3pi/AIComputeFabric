# Kế Hoạch & Prompt Nâng Cấp `CadFabric v0.29.0` — Kho Asset Thực, Chuẩn Vật Liệu & Hướng Ốp, Khóa Màu Sơn & Tự Kiểm Định 1-1 Với Ảnh Mẫu

> **Mục tiêu tài liệu:** Chuyển giao trọn bộ **hiện trạng lỗi đã truy vết tận dòng code** trong `CadFabric v0.28.0`, kết hợp **2 định hướng nâng cấp cốt lõi từ Sếp (`Tuan Vo`)**:
> 1. **Đánh giá đúng vật liệu & hướng ốp ngoại/nội thất** (nhôm, gạch ốp tường, tấm Alu/ACP, lam gỗ nhựa WPC, kính low-iron, màu sơn thực tế dưới ánh sáng tự nhiên).
> 2. **Kết nối Kho Asset & Vật liệu mở + Kho nội bộ Studio ("Tải về dùng trực tiếp, AI không vẽ lại bằng khối giả")**, kèm **Cổng kiểm định 1-1 với ảnh mẫu & vòng tự sửa (`Closed-Loop Auto-Repair`)**.

---

## 0. Kết quả xác minh với code thật & phần đã triển khai (2026-12-08)

> Đọc mục này trước. Một số khẳng định trong §2–§6 đã được đối chiếu với code và dữ liệu v028. Chỗ nào sai thì đã ghi lại, chỗ nào đã làm thì ghi trạng thái. Mọi ngưỡng mới đều nằm trong JSON (`arch_libraries/norms_materials/*`), văn phòng hoặc dự án có thể ghi đè, không viết cứng trong code.

### 0.1 Đính chính bảng truy vết §2

| Mục | Bản kế hoạch ghi | Thực tế đo/đọc được |
| :--- | :--- | :--- |
| #1, #5, #2 | Số dòng `blender_arch.py:874-882`, `1189-1200`, `1226-1228` | **Đúng** (tại v0.28 HEAD). |
| #2 | "Lanh tô trắng dày 1.1m" | Trần gỗ T3 ở cao độ 3240 mm so với sàn T3, cửa cao 2500 mm, nên dải trắng thực tế khoảng **740 mm**. Nguồn gốc là hằng số `min(2500, h_st - 700)` trong `nl_planner.py`. |
| #3 | Map xám đè làm xỉn màu kem, do gộp alias `stucco_cream` | **Sai một phần.** `ShaderNodeMix` có Factor 0.24, nên màu thiết kế được giữ **76%**. Mỗi vật liệu vẫn giữ màu gốc riêng dù dùng chung alias. Tên `WhitePlinth` không tồn tại (vật liệu thật là `TrimStone`). Vì vậy độ nhợt phải **đo**, không đoán: cổng G11 mới đo ΔC trên ảnh. |
| #8 | Critic bị giới hạn bởi `web.py MAX_SEND_IMAGES = 3` | **Sai.** `MAX_SEND_IMAGES` chỉ áp cho ảnh người dùng đính kèm trong chat web. Critic tự chọn 3 ảnh trong `qa.py`. Đã mở rộng để gửi ảnh mẫu và ảnh mặt tiền 01. |
| Nghiệm thu | "`TestBlenderSceneBuildScales` đảm bảo không thêm `bpy.ops.mesh.primitive_*`" | Test này chỉ chặn `bpy.ops.*` vì lý do tốc độ, và **cố ý cho qua** `_fops.primitive_ico_sphere_add`. Nó **không** chặn được cây hay người giả. Việc đó giờ do cổng G11 (rò rỉ primitive) đảm nhận. |
| §3.2 ambientCG | Danh mục `MetalPanels`, `FacadeCladding`, `BrushedAluminum` | Ba danh mục này **không có** trong API v2 (đã gọi `categories_json`). Danh mục thật: `MetalPlates`, `Metal`, `SheetMetal`, `Facade`, `Tiles`, `Granite`, `WoodSiding`, `Plaster`. API không trả giấy phép cho từng asset; toàn bộ trang là CC0. |
| Phát hiện thêm | — | **Người trong cảnh luôn được nặn bằng hình nón và cầu**, kể cả khi kho đã có mẫu người: hàm `_hpart` bỏ qua asset. Lỗi này đã sửa. |

### 0.2 Đã triển khai (code + dữ liệu + test)

- **Quy tắc dựng cảnh là dữ liệu.** File mới `scene_build_rules.json`, lớp ghi đè: base ← `<office_dir>` ← `spec.scene_overrides`. Nội dung gồm:
  - Tắt `ReflStreetTree`.
  - Thêm nhà liền kề `CTX_AdjacentBuilding_L/R`; tự bỏ phía nào có khoảng lùi bên.
  - Kính theo tầng (tầng trên dùng kính trong).
  - Thông số đèn thả.
  - `F1_IndoorPlanter` chỉ còn bồn gỗ (`pot_only`).
  - Gắn nhãn `cf_placeholder` cho mesh cây dựng thủ tục, theo tên vật liệu.
- **Chiều cao cửa ban công / lô-gia.** Thêm luật `loggia_door_head_gap_mm` (360) và `loggia_door_max_height_mm` (3400) trong `design_rules_vn.json`. Với dự án cũ: tạo rev3 bằng `arch diff` (`update_element D-F3-BALC height_mm=3240`), có ghi sổ sửa đổi.
- **Vật liệu ArchViz là dữ liệu** (`archviz_rules.json`):
  - `material_aliases`: tường ngoài tách khỏi trần.
  - `albedo_preserve`: Color-Fidelity Lock, tường sơn giữ 0.88.
  - `glass_overrides`.
  - `cladding`: 7 họ vật liệu, `orientation`, `module_mm`, `joint_gap_mm`, map PBR theo danh mục.
- **UV theo hướng ốp và khe ron thủ tục.** Dùng `ShaderNodeTexBrick`, kích thước theo `module_mm` và `joint_gap_mm`. Áp cho `spec.cladding_spec`, gộp với `default_zones`.
- **Thay hoặc gỡ khối giả.**
  - Gom cụm theo không gian, rồi thay bằng mẫu kho cùng nhóm nếu vừa ô (không scale méo).
  - Nếu không có mẫu vừa thì `on_unreplaced = remove | keep`.
  - Người lấy **chỉ từ mẫu kho**.
- **Cổng `G11_reference_and_cladding_fidelity`** (tất định):
  - Đếm khối giả còn sót theo `leak_fail_categories`.
  - Đo ΔC (sắc độ a\*b\*) giữa màu sơn render và `albedo_hex`, trên **mask ray-cast trong Blender** (không đoán vùng ảnh). L\* chỉ báo cáo vì phụ thuộc ánh sáng.
  - Không có số đo thì UNKNOWN, không bao giờ tự PASS.
- **Critic:** gửi ảnh mẫu `inputs/*` (tiền tố `REFERENCE_`), ảnh mặt tiền 01 và `cladding_zones`, yêu cầu trả `facade_material_audit` theo từng vùng.
- **Auto-Repair 1 vòng:** mã lỗi G11 được ánh xạ sang bản ghi đè quy tắc (`auto_repair.actions`, dữ liệu), rồi render lại hero slice.
- **Kho asset:**
  - Adapter `ambientcg` (API v2, zip 1K-JPG, chỉ trích các map có tên phẳng, chỉ chấp nhận host ambientcg.com) và 6 vật liệu ốp mới trong catalog.
  - `local_studio_vault`: `arch asset-import` / `arch asset-approve`.
  - `asset_normalizer.py` chạy Blender headless với `--disable-autoexec`:
    - đưa về mét thực, chỉ scale đều;
    - từ chối khi kích thước khai báo lệch quá 25%;
    - đặt gốc tọa độ theo kiểu lắp `floor` / `ceiling_hang` / `wall_mount` / `on_table`;
    - giảm lưới về ngân sách tam giác;
    - xuất thumbnail.
  - `license_policies` là dữ liệu. Giấy phép lạ thì QUARANTINED. Phải có tên người duyệt thì mới APPROVED.
  - Mẫu chỉ-render (`STUDIO_PROPRIETARY`, kiểu 3dsky) được dùng để render nhưng **tự gỡ khỏi GLB và .blend bàn giao**. G04 chỉ PASS khi Blender xác nhận đã gỡ.

### 0.2b Kết quả chạy thật (commit `b5f1821`, bản sao `nha-hang-banh-cuon-cao-bang-v029`, rev3)

- **Hard gates: 11/11 PASS** (hero slice 01, 04, 05, 10).
  - G01: SHA-256 của các tệp kỹ thuật không đổi.
  - G11: 0 khối giả còn sót.
- **Màu sơn mặt tiền**, đo trên 363 điểm mask:
  - Màu đo được `#C2BBB2`, màu thiết kế `#F7ECD6`.
  - ΔC = 6.8 (WARN, ngưỡng 6/12); L\* thấp hơn 17.
  - Nghĩa là tường xám hơn và tối hơn mẫu. Critic nhận xét giống vậy, nên chỗ này phải chỉnh ánh sáng/HDRI, không chỉ chỉnh vật liệu.
- **Thay cây giả:**
  - Dải lá trên biển hiệu được thay bằng 7 chậu `mod_potted_plant_02` thật.
  - Bồn tầng 4 được thay bằng 6 chậu.
  - Lần chạy đầu, khi chưa có chế độ xếp hàng, một bụi cây khô 5.3 m được thay vào, nên critic chấm thấp hơn.
- **Critic (Claude sonnet, có ảnh mẫu):**
  - 59 ở lần 1, 55 ở lần 2; độ khớp vật liệu 58% rồi 62%.
  - **Không so trực tiếp được với 68 của v028**, vì v028 chấm không có ảnh mẫu.
  - Các lỗi critic nêu còn lại phần lớn là **thiếu nội dung trong kho**: bồn monstera rậm, ghế gỗ thay ghế da, đèn mây đan, người, xe máy.
  - Ngoài ra có lỗi thiết kế: chữ biển hiệu nhỏ (57% so với 75–80% bề ngang), mép nền lộ trong ảnh blue hour, nhà liền kề dạng hộp trơn.
- **Test:**
  - 32 test mới; mutation 16/16 bị bắt.
  - Regression: 185 test arch/archviz/studio đều OK.
  - Normalizer chạy thật trên glTF: đặt sàn có đáy = 0; treo trần có đỉnh = 0; gắn tường có lưng y = 0; lệch tỷ lệ thì từ chối và không để lại file.

### 0.2c Hiệu chỉnh ánh sáng (commit `4b35d7f`)
- **Cách làm:** quét 13 phương án trên ảnh 01 (khoảng 45 giây mỗi phương án, đo bằng G11).
- **Nguyên nhân tường xám:** tone mapping **AgX làm mất khoảng 50% sắc độ màu kem** (b\* đo được 6 so với thiết kế 12). Vật liệu và mặt trời không phải nguyên nhân.
- **Ảnh ban ngày và nội thất:** đổi sang Khronos PBR Neutral, exposure 0.45. Màu đo được `#DBCCB5`, **ΔC 6.8 → 2.0 (PASS)**. Critic cũng chấm tường sơn PASS.
- **Ảnh chập tối:** dùng bầu trời Nishita nhuộm xanh thay cho HDRI trời mây ban ngày. Mặt đường kéo dài qua khung hình, nên hết lỗi "sa bàn".
- **Nhà liền kề:** tắt mặc định, vì critic chê là khối giữ chỗ 3/3 lần.
- **Kết quả:** critic 58–59, 11/11 PASS. Phần còn trừ điểm là nội dung kho (monstera, ghế gỗ, chao mây đan, đồ ăn Việt, người/xe) và thiết kế (chữ biển hiệu khoảng 57% bề ngang, cửa sổ tầng 2 thấp).

### 0.2d Pha 4 (commit `ae0f139`)
- **Bếp mở:**
  - Cấu hình bằng data trong typology `fnb_shophouse.open_kitchen`.
  - Kệ kín đổi thành kệ lửng + vách kính, dựng theo `render_profile` trong catalog.
  - Ô kính ngăn mùi chỉ được đặt ở đoạn vách không bị che (thang, WC, phòng kín). Nếu không còn đoạn nào thì cửa bếp đổi thành cửa kính.
  - Dự án cũ áp dụng qua phép `apply_open_kitchen`.
- **Riêng nhà hàng này:** thang và WC che toàn bộ vách bếp, nên **nhìn qua kệ kính chỉ thấy hành lang/thang, không thấy quầy tráng bánh**. Muốn thấy thật thì phải đổi mặt bằng (đưa quầy tráng ra sảnh trước), đó là quyết định thiết kế.
- **Revision:** rev6 là bản hiện hành. rev4 (ô kính sau thang) và rev5 (ô kính giữa WC và bếp) là hai phương án sai, vẫn giữ lại kèm lý do.
- **Bản vẽ:**
  - Lớp kích thước ô cửa trên tường mặt phố.
  - Bỏ lớp trục khi nó chỉ lặp lại kích thước tổng.
  - Bảng thống kê cửa Đn/Sn trên KT-04, kèm `opening_schedule.csv`.
  - Nhãn cửa trên mặt bằng dùng cùng ký hiệu với bảng.
- **Đo được:**
  - Cổng: build 15/15, ArchViz 11/11 PASS.
  - Critic 54 (các lần trước 56–59; dao động khoảng ±3, không cải thiện).
  - Test: 16 test mới, mutation 10/10, regression 203 OK.
  - `test_v023_full_spec` hỏng sẵn trên HEAD, không do Pha 4.
- **Phát hành:** 0.29.0 (`37feeb9`) rồi 0.29.1 (`e57875c`, `1ff4b78`). Đã cài bằng `install.sh --online` và chạy E2E.
- Mục tiêu **critic ≥ 85 không đạt được** với kho mẫu hiện tại.

### 0.2e Bản 0.29.1 (2026-12-08, rev7)

- **Giá cửa theo kích thước thật:**
  - Cấu hình ở `base_norms_vn.json` › `opening_size_pricing`, văn phòng ghi đè được trong `pricebook.json`.
  - Công thức: giá bộ × A_thật / A_mẫu.
  - `fixed_share` = 0 vì chưa có dữ liệu.
  - BOM tách dòng theo (SKU, kích thước).
  - Trên rev7: cửa sổ F2 ×1,2381, cửa ban công F3 ×1,296. Dự toán rev6→rev7 thành +414.950 đ (trước báo sai −4.228.000 đ).
- **Kính F2/F3 đục:**
  - Nguyên nhân gốc là rèm voan khép kín cả ô ngay sau kính (dò tia trong .blend), không phải vật liệu kính.
  - Sửa: thêm `scene_build_rules.sheer_curtain.open_fraction` = 0,6, rèm dồn hai bên, voan thành vải mờ.
- **Gỗ ngoại thất:**
  - Dùng ambientCG Wood049 (CC0); biển hiệu và lam (`AccentWood`) giờ có vân gỗ.
  - Thêm vùng đo `EXT_WOOD` (dung sai 8/15, giả định). ΔC đo: 7,95 → 2,64.
- **Mây đan:** đã gắn ambientCG Wicker008A, nhưng ở khoảng cách camera hiện tại không thấy được. Critic chê dáng chao đèn, cần mẫu 3D chao mây thật.
- **Critic:** 60 (bản dev), 55 (bản cài), nằm trong dải nhiễu. Critic vẫn chê rèm ánh xanh.
- **Test:** 14 test mới, mutation 6/6 + 7/7, regression 251 OK.

### 0.2f Bản 0.30.0 — hệ thống cảnh tổng thể (2026-12-08, rev8)

- **Pha A (`c94dba1`):**
  - `scene_recipes.json` chứa công thức cảnh theo loại công trình.
  - Cổng **G12** đo bằng ray-cast: tỷ lệ trời, đường, nhà trong khung, và màu các vùng vỉa hè, rèm, ghế.
  - Ngưỡng là giả định (ASSUMED), nên G12 đang để `enforce: warn`.
- **Pha B (`e37f70b`):**
  - Critic chấm 3 lần, lấy trung vị.
  - Ảnh BEFORE lấy theo thứ tự: baseline, lần chạy trước, rồi revision cha.
  - Critic nhận kèm số đo.
- **Pha C (`89a14ee`):** lệnh `arch tune` thử các núm dữ liệu (camera, màu vật liệu) và chỉ giữ thay đổi làm tốt mục của nó mà không làm xấu mục khác. Duyệt qua `--approve-to-rev`.
  - rev7: tổng lệch 86,1 → 22,0. Đề xuất được duyệt thành rev8.
- **Pha D (`554e1da`):**
  - Chao mây đan dựng theo tham số (profile, mật độ đan).
  - Mái hắt nan gỗ dưới biển hiệu.
  - Đồ phố chỉ lấy từ mẫu đã duyệt: cột đèn Poly Haven `street_lamp_01`.
  - Cây CC0 bị loại: `jacaranda_tree` 208 MB và `tree_small_02` 95 MB đều vượt giới hạn tải 80 MB; `island_tree_*` là cây bụi.
  - **Sổ thiếu mẫu** `So_Thieu_Mau_3D.md` nằm trong zip bàn giao, gồm 4 nhóm: người, xe máy, thiết bị vệ sinh, cây đường phố.
- **Pha E:** 0.30.0 đã cài (`/home/pi/.local/bin/cadfabric`). E2E ArchViz rev8 cho RC 0, **12/12 cổng PASS**.
- **Điểm critic (trung vị 3 lần chấm):**

  | | Điểm từng lần | Trung vị |
  |---|---|---|
  | rev7 | 57, 58, 59 | 58 |
  | rev8 (0.30.0-dev) | 61, 61, 63 | 61 |
  | rev8 + bộ cảnh pha D (bản cài) | 64, 66, 69 | **66** |

  Lần cuối +5 nhưng chưa vượt ngưỡng ý nghĩa (+5 không lớn hơn dao động 5), dù hai khoảng điểm không chồng nhau.
- **Critic vẫn chê:**
  - Chậu cây rời thay vì bồn monstera liền dải.
  - Rèm ánh xanh, kính mờ.
  - Đèn đường kiểu cổ điển lệch phong cách. Tắt được bằng `street_dressing` ở văn phòng.
  - Không có người, cây, nhà bên cạnh.
  - Ảnh blue hour giả.
- **Test:** 15 test mới, mutation 17/17. 38 lỗi trong test_fabric, docqa, materials_3d, scene3d, mech… đã có sẵn trước thay đổi (đã so trên code stash).

### 0.3 Chưa làm / không làm được tự động (nói thẳng)

- **BlenderKit / Sketchfab / BIMobject: chưa có adapter tải tự động.**
  - Cả ba cần tài khoản hoặc token.
  - Phần lớn mẫu ở đó không cho phân phối lại file 3D (chỉ được render), cần đọc điều khoản từng nguồn.
  - Hiện chỉ đi qua `arch asset-import`, khai giấy phép và có người duyệt.
- **Vision AI tự gắn tag khi nhập kho: chưa làm.** Normalizer đã chụp thumbnail, nhưng chưa gọi model.
- **Nút "Nhập vào Kho Studio" trên App Web: chưa làm** (mới có CLI).
- **Pha 4 chưa làm:** bếp mở tầng 1 (`FX-F1-DISPLAY`), dim 3 lớp và bảng thống kê cửa trong `drawings_2d.py`.
- **"11/11 PASS" và "critic ≥ 85" không cam kết được:**
  - Nhóm `people.`, `vehicle.motorbike`, `sanitary.` vẫn BLOCKED cho tới khi văn phòng nhập mẫu thật có giấy phép.
  - Điểm critic là phán đoán của LLM, không phải số đo.

---

## 1. Copy-Paste Prompt trực tiếp cho Agent triển khai (`CadFabric v0.29.0`)

```text
Bạn là Principal Architecture & OpenBIM Graphics Engineer. Hãy nâng cấp CadFabric từ v0.28.0 lên v0.29.0 tại:
- Repo / Package root: /mnt/2d4726e7-046b-47c7-b9a9-d2a9cc0cfc8d/Work/AIComputeFabric/ai-compute-fabric/tools/cad-fabric
- Nhánh làm việc hiện tại: `feat/cadfabric-mech-mode` (TUYỆT ĐỐI KHÔNG chạy `git push`, chỉ commit các file bạn trực tiếp chỉnh sửa).
- Project đối chứng thực tế (dự án Nhà hàng Bánh Cuốn Cao Bằng vừa chạy v0.28.0): `/mnt/2d4726e7-046b-47c7-b9a9-d2a9cc0cfc8d/Work/AIComputeFabric/nha-hang-banh-cuon-cao-bang-v028` (ảnh mẫu gốc ở `inputs/mat_tien_banh_cuon_cao_bang.jpg`, hồ sơ `revisions/rev2/`).

Đọc toàn bộ kế hoạch kỹ thuật chi tiết trong `/mnt/2d4726e7-046b-47c7-b9a9-d2a9cc0cfc8d/Work/AIComputeFabric/PROMPT_CAI_THIEN_CADFABRIC_V029.md` và triển khai đầy đủ 4 pha sau theo đúng quy tắc bất biến của hệ thống:
1. Pha 1 — Multi-Provider Studio Asset Hub cho cả Vật liệu PBR lẫn Kho Nội Thất 3D ("Tải về dùng — AI không vẽ lại đồ rời bằng khối giả"):
   - Tuân thủ Hybrid Studio Rule: 100% đồ rời & phụ kiện (`Loose FF&E + Entourage`: bàn ăn, bàn tròn VIP, sofa, giường, đèn thả mây/chùm, thiết bị vệ sinh TOTO/WC/lavabo, thiết bị bếp rời, cây xanh, bát đĩa/đũa/món ăn, người, xe máy) PHẢI tải từ kho về đặt, KHÔNG tự nặn khối hộp/trụ/cầu. Chỉ giữ dựng tham số (`Parametric`) + áp PBR cho hệ mộc đo ni đóng giày (`Built-in CNC Millwork`: tủ bếp âm tường, vách lam ốp, trần giật cấp, quầy thu ngân/kệ gắn tường để xuất `NT-01` CNC & BOQ).
   - Mở rộng `src/cadfabric/arch/archviz/registry.py` + `archviz_asset_catalog.json` thành Multi-Provider Hub: thêm `ambientcg` (CC0 PBR ngoại/nội thất: Alu/ACP, nhôm anodized, gạch ốp tường/granite, gỗ WPC, stucco), `blenderkit` / `sketchfab_cc0` / `bimobject` (model 3D nội thất, đèn, WC, cây, đồ ăn, xe máy, người theo giấy phép `G04`), và `local_studio_vault` (`<company_dir>/asset_vault/` + CLI `cadfabric arch asset-import` + App drag-drop cho các file `.glb/.gltf/.fbx/.obj/.blend` từ 3dsky/3D Warehouse của công ty).
   - Viết bộ chuẩn hóa Blender headless `asset_normalizer.py` (ép trục `Z-up`, mét thực, `origin` theo kiểu lắp `floor` / `ceiling_hang` / `wall_mount` / `on_table`, nén LOD/poly nhẹ cho Web Viewer, chụp thumbnail + Vision AI tự gắn tag phong cách & `LxWxH`) và bộ tìm-tải tự động `procurer.py`.
2. Pha 2 — Vật liệu & Hướng ốp Mặt tiền + Sửa 5 lỗi 3D mặt tiền thực tế:
   - Xóa `ReflStreetTree_*` dạng quả cầu trơn ở `blender_arch.py:874-882` (nguyên nhân gây mảng vòm xanh trong kính tầng 2), thay bằng khối nhà liền kề tối giản 2 bên + cây CC0 thật đặt xa vỉa hè.
   - Đồng bộ chiều cao cửa kính ban công tầng có trần gỗ & đèn thả (`D-F3-BALC` cao sát trần gỗ, loại bỏ lanh tô trắng dày 1.1m cắt ngang đèn tầng 3) và tinh chỉnh đèn thả ban công (`blender_arch.py:1226-1228`) không tạo đốm sáng nhân đôi trên mép kính.
   - Tách `WallPrimary` khỏi `WhitePlinth`/`IST_GypsumCeiling` trong `blender_archviz.py:103-145` với khóa sắc độ `Color-Fidelity Lock` (giữ 85–90% `albedo_hex`, tách riêng kênh Roughness/Normal thay vì map màu xám đè lệch màu kem `#F7ECD6`).
   - Hỗ trợ `cladding_spec` (nhóm vật liệu: `stucco_paint`, `alu_acp_panel`, `aluminum_louver`, `facade_tile`, `granite_stone`, `wpc_timber`, `low_iron_glass`; hướng ốp `orientation`: `vertical` | `horizontal` | `grid_panel` | `stacked_bond` | `running_bond`; kích thước module `module_mm` & mạch ron `joint_gap_mm`) xoay UV & chia khe ron đúng hướng trên mặt đứng.
   - Điều chỉnh kính tầng 2–3 trong `blender_arch.py` / `blender_archviz.py` giảm phản chiếu gương bầu trời, bật nhẹ đèn hắt nội thất nhìn xuyên rõ rèm/bàn ăn; xóa `F1_IndoorPlanter` 12 quả `ico_sphere` hardcode ở `blender_arch.py:1189-1200`.
3. Pha 3 — Nâng cấp Kiểm định AI (`G11_reference_and_cladding_fidelity` + Zero-Primitive Leak Gate + Closed-Loop Auto-Repair):
   - Gửi KÈM ảnh mẫu gốc `inputs/*` vào `qa.py:run_visual_critic_100pt` & `web.py` review, bắt AI đánh giá cụ thể: (a) Đúng loại vật liệu ốp (nhôm / gạch / alu / gỗ nhựa / sơn), (b) Đúng **hướng ốp** (đứng / ngang / so le / lưới panel), (c) Độ lệch màu sơn, (d) Độ trong cửa kính & vị trí đèn ban công, (e) Bối cảnh đô thị & đồ nội thất bản địa.
   - Thêm kiểm định định lượng LAB Delta-E màu sơn mặt tiền & `Zero-Primitive Leak Gate` chặn cứng mọi quả cầu cây giả chưa được thay bằng mesh kho trước khi tốn thời gian render Cycles.
   - Thêm 1 vòng `Auto-Repair` (chỉ re-render hero slice mặt tiền khi phát hiện lỗi máy tự sửa được như lệch màu/kính/độ sáng/vật thể thừa).
4. Pha 4 — Cải thiện Bếp mở F&B & Bản vẽ 2D + Nghiệm thu cuối:
   - Mở tầm nhìn từ sảnh tầng 1 vào quầy tráng bánh cuốn (vách kệ lửng + kính ngăn mùi).
   - Bổ sung đường dim 3 lớp & bảng thống kê cửa tự động trong `drawings_2d.py`.
   - BẮT BUỘC giữ nguyên các cổng cứng: `G01` SHA-256 `design.ifc`/`boq.xlsx` bất biến khi chạy ArchViz, `Null != 0` trong BOQ, KHÔNG đưa `bpy.ops.mesh.primitive_*` mới vi phạm `TestBlenderSceneBuildScales`, chạy lại toàn bộ unit test, build wheel `0.29.0`, cài đặt bằng `packaging/linux/install.sh --online`, và chạy lại trên dự án `nha-hang-banh-cuon-cao-bang-v028` để kiểm chứng `11/11` Hard Gates PASS và điểm Visual Critic `>= 85/100`.
```

---

## 2. Bảng Truy Vết Sai Sót `CadFabric v0.28.0` → Nguyên Nhân Gốc Trong Code

| STT | Lỗi quan sát thực tế trên `rev2` (`nha-hang-banh-cuon-cao-bang-v028`) | File & Dòng code gây lỗi | Mức độ |
| :---: | :--- | :--- | :---: |
| **1** | **Khối cầu xanh khổng lồ phản chiếu sau kính tầng 2** | `src/cadfabric/arch/blender_arch.py:874-882` (`ReflStreetTree_*` tạo 3 quả `ico_sphere` bán kính `2.1–2.5m`, `visible_camera=False` nhưng `visible_glossy` vẫn bật) | **P0** |
| **2** | **Đèn thả tầng 3 treo trước mảng tường trắng dày 1.1m & hắt 4 đốm sáng cắt đôi mép trên cửa kính** | `D-F3-BALC` cao `2.5m` trên tầng cao `3.6m` + `src/cadfabric/arch/blender_arch.py:1226-1228` (`_add_rattan_pendant` gắn dây `0.32m`, công suất `80W` trước tường lanh tô trắng) | **P0** |
| **3** | **Màu sơn mặt tiền bị nhợt/ngả xám hơn ảnh mẫu (`#F7ECD6`)** | `src/cadfabric/arch/archviz/blender_archviz.py:103-145` (`stucco_cream` gộp chung alias cho `WallPrimary`, `WhitePlinth`, `IST_WallPanel`, `IST_GypsumCeiling` và pha texture xám `beige_wall_001` dưới HDRI mây lạnh) | **P0** |
| **4** | **Vật liệu ngoại thất & hướng ốp chưa phân biệt rõ (nhôm, gạch ốp tường, Alu/ACP, gỗ nhựa)** | `design_spec.json` & `material_mapping.json` chưa có cấu trúc `cladding_spec` (`material_family`, `orientation`, `module_mm`, `joint_gap_mm`); UV không xoay theo phương đứng/ngang | **P0** |
| **5** | **Cục xanh giả xen ngang giữa 2 hàng bàn tầng 1** | `src/cadfabric/arch/blender_arch.py:1189-1200` (`F1_IndoorPlanter` hardcode 12 `ico_sphere` màu `foliage_bright/mid`, tên không theo chuẩn replace của ArchViz) | **P0** |
| **6** | **Kính tầng 2–3 phản chiếu bầu trời xanh đục, không nhìn xuyên thấy rèm/nội thất** | Cấu hình shader kính + không bật chiếu sáng nội thất tầng 2–3 ở shot ngoại thất ban ngày & Blue Hour | **P1** |
| **7** | **Kho Asset mới chỉ có Poly Haven; 3 nhóm MVP vẫn `BLOCKED` (`people.`, `vehicle.motorbike`, `sanitary.`) và ghế ăn dùng da rút nút kiểu Âu** | `src/cadfabric/arch/archviz/registry.py:123-288` chỉ cài `_sync_one_polyhaven_item`, chưa có adapter `ambientcg`, chưa có kho nội bộ công ty (`local_studio_vault`) hay gói đồ F&B Việt Nam | **P0** |
| **8** | **AI Visual Critic chấm `68/100` nhưng KHÔNG phát hiện lệch màu sơn, sai hướng ốp & lỗi đèn/lanh tô tầng 3** | `src/cadfabric/arch/archviz/qa.py:235-250` (`G05` chỉ check đủ file map) & `qa.py:321-375` (`run_visual_critic_100pt` không đính kèm ảnh mẫu gốc `inputs/*` và chưa có prompt audit hướng ốp vật liệu); `web.py` giới hạn `MAX_SEND_IMAGES = 3` | **P0** |
| **9** | **Chấm dưới mục tiêu (`68 < 85`) vẫn kết thúc luôn, không tự sửa** | `src/cadfabric/arch/archviz/pipeline.py:250-328` chưa có bước `Auto-Repair` dựa trên lỗi `machine`-fixable | **P1** |
| **10** | **Bối cảnh cắt cụt nền đất 2 bên (thiếu nhà liền kề)** | `blender_arch.py:860-872` chỉ tạo tấm nền `CTX_Sidewalk` & `CTX_Asphalt`, chưa có khối nhà phố liền kề tối giản 2 bên | **P1** |
| **11** | **Bếp mở tầng 1 bị kệ `FX-F1-DISPLAY` che kín; bản vẽ 2D thiếu dim 3 lớp & bảng thống kê cửa** | `design_spec` đặt kệ kín trục giữa tầng 1; `drawings_2d.py` chưa có đủ 3 tầng kích thước chi tiết & bảng cửa | **P2** |

---

## 3. Kiến Trúc Kho Vật Liệu PBR & Kho Nội Thất 3D Chuẩn Studio ("Tải về dùng — AI không vẽ lại")

Hiện trạng thực tế trong `src/cadfabric/arch_libraries/norms_materials/archviz_asset_catalog.json` mới chỉ có **24 `model_3d`** (100% lấy từ Poly Haven) — hoàn toàn thiếu bàn ăn, sofa, giường, đèn mây tre, bồn cầu/lavabo, thiết bị bếp, người và xe máy. Vì thiếu kho nên `blender_arch.py` / `blender_interior.py` đang phải tự vẽ lại bằng khối hộp/trụ/quả cầu. Cần nâng cấp `src/cadfabric/arch/archviz/registry.py` thành **Multi-Provider Studio Asset Hub**:

### 3.1. Nguyên tắc phân tách (Hybrid Studio Rule)
- **100% TẢI TỪ KHO (không tự vẽ lại):** Toàn bộ **đồ rời & phụ kiện (`Loose FF&E + Entourage`)** gồm ghế ăn, bàn ăn/bàn tròn VIP, sofa, giường, đèn thả mây/đèn chùm, bồn cầu/lavabo/vòi sen, thiết bị bếp rời, cây xanh, bát đĩa/đũa/món ăn, người, xe máy.
- **Giữ dựng tham số (`Parametric`) + áp PBR từ kho:** Chỉ giữ các **hệ mộc đo ni đóng giày theo mặt bằng (`Built-in Millwork`)** như tủ bếp theo chiều dài tường, vách lam ốp, trần giật cấp, quầy thu ngân/kệ gắn tường — vì nhóm này phải vừa khít từng mm công trình và cần xuất **bản vẽ cắt ván CNC (`NT-01`)** + bóc khối lượng BOQ chính xác.

### 3.2. Nguồn tải tự động qua API cho Vật liệu PBR & Model 3D Nội thất
1. **`ambientcg` (`CC0-1.0`, API mở — Vật liệu ngoại & nội thất):**
   - Endpoint: `https://ambientcg.com/api/v2/full_json?q=...&type=Material&limit=20` (tải `1K-JPG`/`2K-JPG` gồm `Color`, `NormalGL`, `Roughness`, `Metalness`, `Displacement`, `AmbientOcclusion`).
   - Phục vụ kho ốp lát chuẩn: nhôm định hình/anodized (`Metal`/`BrushedAluminum`), tấm Alu/ACP (`MetalPanels`), gạch ốp tường/granite/porcelain (`Tiles`/`Bricks`/`Marble`/`Granite`), gỗ nhựa WPC (`WoodSiding`), sơn vữa (`Plaster`).
2. **`blenderkit` (Ưu tiên số 1 cho Model 3D Nội thất native Blender):**
   - Kho cực mạnh về sofa, bàn ghế ăn, đèn mây tre, cây xanh nội thất, thiết bị vệ sinh, decor — định dạng `.blend` khớp 100% Cycles của CadFabric (lọc thẻ miễn phí/CC0/royalty-free hợp lệ `G04`).
3. **`sketchfab_cc0` / `bimobject` (Model glTF nhẹ & thiết bị hãng thật):**
   - **Sketchfab API v3 (`license=cc0` / `cc-by` kiểm duyệt):** đồ ăn Việt Nam/châu Á, xe máy, người đứng/ngồi, cây nhiệt đới, bàn ghế gỗ/mây bản địa ở định dạng `.glb` nhẹ cho Web Viewer.
   - **BIMobject:** thiết bị vệ sinh (TOTO, Inax, Grohe), nội thất văn phòng hạng A, đèn & bếp có sẵn kích thước/SKU hãng thật để đồng bộ vào BOQ.
4. **`polyhaven` (đã có — giữ làm kho nền CC0 + HDRI):** HDRI nắng ấm, cây chậu cơ bản, đồ gốm sứ.

### 3.3. Kho Nội Bộ Công Ty (`Local Studio Vault`) & Bộ Chuẩn Hóa (`asset_normalizer.py`)
Các studio Việt Nam sở hữu kho riêng từ **3dsky, 3D66, 3D Warehouse** (rất nhiều mẫu bàn ghế quán ăn VN, đèn mây tre, quầy bánh cuốn/nồi hấp inox, người Việt, xe Lead/SH/Wave). Cung cấp cổng nhập kho 1 chạm **CLI `cadfabric arch asset-import <path>` + kéo thả trên App Web UI** vào `<company_dir>/asset_vault/`:
- Hỗ trợ mọi định dạng: `.glb`, `.gltf`, `.fbx`, `.obj`, `.blend`.
- **Blender headless (`src/cadfabric/arch/archviz/asset_normalizer.py`) tự động chuẩn hóa khi nhập kho:**
  1. Ép hệ trục `Z-up`, quy đổi đơn vị sang **mét thực** theo kích thước khai báo hoặc chuẩn đối tượng (`--phys-size LxWxH`).
  2. Đặt điểm gốc **`origin` đúng chuẩn theo kiểu lắp (`mount_type`)**:
     - `floor` (bàn, ghế, sofa, chậu cây, xe): tâm đáy ở `z = 0`.
     - `ceiling_hang` (đèn thả, đèn chùm): tâm đỉnh móc treo ở `z = top` (treo sát trần không lơ lửng).
     - `wall_mount` (bồn cầu, lavabo treo, tranh, kệ treo): mặt lưng áp tường ở `y = 0`.
     - `on_table` (bộ ấm chén, bát đĩa, đèn bàn): tâm đáy ở `z = 0`.
  3. Sinh thêm bản nhẹ (decimate/LOD nếu vượt ngưỡng tam giác) để giữ Web 3D Viewer mượt 60fps.
  4. Chụp 1 ảnh thumbnail tự động → **Vision AI tự gắn nhãn** loại đồ (`category`), phong cách (`style`: `tropical_fnb`, `indochine`, `japandi`, `grade_a_office`), kích thước `L×W×H` thực và lưu vào SQLite `asset_registry.sqlite3` dưới cờ `review_status` rõ ràng (`G04`).

### 3.4. Bộ AI Tìm & Tải Tự Động (`src/cadfabric/arch/archviz/procurer.py`)
Trước bước dựng cảnh `M2` trong `pipeline.py`:
1. Đọc nhu cầu từ `design_spec.json` (`cladding_spec`, `interior_studio`, `building_type`, danh mục `mvp_coverage`).
2. Tra cứu **Kho Nội Bộ (`local_studio_vault`) + SQLite cục bộ** trước để khớp kích thước ô phòng & style DNA; nếu thiếu, tự gọi `ambientcg` / `blenderkit` / `sketchfab_cc0` / `polyhaven` tải về cache + kiểm băm SHA-256 + xác minh `G04`.
3. Tuân thủ hệ số tỷ lệ chuẩn `[0.8, 1.25]` (không kéo méo model để nhét vào chỗ chật). Nếu nhóm bắt buộc (`people.`, `vehicle.motorbike`, `sanitary.`) không có nguồn hợp lệ → báo **`BLOCKED`** rõ trên UI/Studio kèm nút nhập vào `local_studio_vault`, **cấm tuyệt đối vẽ lại bằng khối cầu/hộp giả**.

---

## 4. Hệ Thống Vật Liệu Mặt Tiền & Đánh Giá Hướng Ốp (`Cladding & Orientation Intelligence`)

Đáp ứng trực tiếp yêu cầu của Sếp: *"ở ngoài nhìn ko đúng vật liệu — nói AI đánh giá về hướng ốp vật liệu, ví dụ: nhôm, gạch ốp tường, alu,..."*

### 4.1. Cấu trúc dữ liệu `cladding_spec` trong `design_spec.json`
Mỗi mảng mặt tiền / vùng tường ngoài / trần mái / biển hiệu mang khai báo chuẩn:
```json
{
  "zone_id": "FACADE_UPPER_CLADDING",
  "material_family": "alu_acp_panel | aluminum_louver | facade_tile | granite_stone | wpc_timber | stucco_paint | low_iron_glass",
  "orientation": "vertical | horizontal | grid_panel | running_bond | stacked_bond | isotropic",
  "module_mm": [1200, 2400],
  "joint_gap_mm": 12,
  "joint_color_hex": "#2A2C30",
  "finish_sheen": "matte | satin | anodized_metallic | polished",
  "albedo_hex": "#F7ECD6",
  "albedo_preserve_ratio": 0.88
}
```

### 4.2. Ánh xạ hình học & UV trong Blender (`blender_arch.py` + `blender_archviz.py`)
1. **Xoay UV đúng hướng ốp (`Box / Triplanar Mapping` theo `orientation`):**
   - `vertical` (lam nhôm đứng, gỗ nhựa WPC dọc, gạch thẻ đứng): trục dài texture khóa dọc trục `Z` (`rotation = 90°` khi UV map mặc định chạy ngang).
   - `horizontal` (lam chắn nắng ngang, gỗ ốp ngang, gạch thẻ chạy ngang `running_bond`): khóa trục dài song song trục `X/Y` tầng.
   - `grid_panel` / `stacked_bond` (tấm ốp Alu/ACP `1200×2400`, đá granite ốp mặt tiền): scale UV khớp chính xác `module_mm` theo kích thước mét thực (`ShaderNodeTexCoord -> Generated/Object -> Mapping` theo world units) + vẽ khe ron âm (`joint_gap_mm`) bằng bump/ambient-occlusion hoặc khe vát thật trên mảng lớn.
2. **Tách riêng vật liệu & Khóa sắc độ (`Color-Fidelity Lock`):**
   - Tuyệt đối không dùng chung alias `stucco_cream` cho `WallPrimary`, `WhitePlinth` và `IST_GypsumCeiling`.
   - Đối với tường sơn ngoại thất (`stucco_paint`): dùng map `Roughness` & `Normal` của vữa thật để có độ nhám tự nhiên, nhưng giữ `85–90%` sắc độ từ `albedo_hex` (chỉ pha tối đa `10–15%` biến thiên hạt sơn, không trộn thẳng map xám nâu làm xỉn màu).
   - Thiết lập ánh sáng tham chiếu ban ngày dùng HDRI trời trong nắng ấm (`daylight_clear_warm`) cho mặt đứng chính để không làm sai lệch cân bằng trắng màu sơn.

### 4.3. Nâng cấp Cổng Kiểm Định AI: `G11_reference_and_cladding_fidelity`
Sửa `src/cadfabric/arch/archviz/qa.py` & `src/cadfabric/arch/archviz/pipeline.py`:
1. **Bắt buộc gửi kèm Ảnh Mẫu Gốc (`inputs/*`) vào AI Visual Critic (`run_visual_critic_100pt`):**
   - Ghép song song `inputs/<reference_facade>` + `01_facade_shift_lens.png` + `04_shopfront_eyelevel.png` + `05_interior_*` + `10_blue_hour_*` (hợp lý hóa quota ảnh ở `qa.py` và mở `MAX_SEND_IMAGES = 6` trong `workspace.py` / `web.py` nếu cần).
2. **Rubric bắt buộc AI chấm chi tiết từng tiêu chí vật liệu & hướng ốp (trả về JSON có cấu trúc):**
   ```json
   "facade_material_audit": {
     "overall_material_match_pct": 85,
     "cladding_checks": [
       {
         "zone": "Tường sơn kem mặt tiền",
         "expected_material": "stucco_paint #F7ECD6",
         "observed_material": "...",
         "color_deviation_note": "Màu sơn khớp/nhợt hơn mẫu...",
         "status": "PASS | WARN | FAIL"
       },
       {
         "zone": "Lam gỗ / Nhôm mặt tiền & tầng 4",
         "expected_material_and_orientation": "lam dọc đứng (vertical)",
         "observed_orientation": "vertical | horizontal | mismatch",
         "status": "PASS | WARN | FAIL"
       },
       {
         "zone": "Cửa kính & Đèn ban công tầng 1–4",
         "observed_defects": "Không có vật thể lạ sau kính; đèn ban công gắn sát trần gỗ...",
         "status": "PASS | WARN | FAIL"
       }
     ],
     "auto_fix_actions": ["fix_f3_balcony_door_height", "lock_wall_albedo", "reduce_upper_glass_reflectivity"]
   }
   ```
3. **2 kiểm định định lượng tự động trong Python (chạy trước & sau render, không phụ thuộc cảm tính):**
   - **LAB $\Delta E$ Paint Check:** lấy mẫu pixel vùng tường sơn ngoại thất trên `01_facade_shift_lens.png` (loại trừ vùng trời & cửa kính), quy đổi sang không gian màu CIE LAB so với `spec["palette"]["wall_hex"]`; nếu lệch tông quá ngưỡng (hoặc quá xám/tối), đánh dấu `WARN/FAIL` và kích hoạt tinh chỉnh `albedo_preserve_ratio` + sáng ngoại thất.
   - **Zero-Primitive Leak Gate (trong `G05/G08`):** quét toàn bộ object trong Blender scene ngay sau bước `M2`; nếu vẫn tồn tại `ico_sphere` / `uv_sphere` thuộc nhóm cây/cảnh quan/người (`ReflStreetTree*`, `F1_IndoorPlanter*`, `PalmFrond*`, `*Crown*`) không được thay bằng model CC0 từ kho → **FAIL ngay**, chặn xuất giao khách.

---

## 5. Sửa Dứt Điểm Các Lỗi 3D, Công Năng F&B & Bản Vẽ 2D Đi Kèm

1. **Xóa `ReflStreetTree_*` (`blender_arch.py:874-882`):** Thay bằng 2 khối nhà phố liền kề giả lập (`CTX_AdjacentBuilding_L/R`, tông trung tính mờ để không cướp spotlight công trình chính) + cây xanh CC0 đặt ngoài lề đường (`visible_shadow=False` nếu cần tránh bóng râm che mặt tiền). Giải quyết cả lỗi **khối cầu xanh sau kính tầng 2** lẫn lỗi **nền đất trơ trọi không bối cảnh**.
2. **Chuẩn hóa Cửa Kính Ban Công Full-Height & Đèn Tầng 3 (`spec_schema.py` / `nl_planner.py` / `blender_arch.py`):**
   - Với cửa mở ra ban công có trần ốp gỗ & đèn thả mặt tiền (`D-F3-BALC`): đặt `height_mm = storey_height_mm - slab_mm - soffit_drop_mm` (~`3100–3250mm`), ép `lintel_mm` bằng 0 hoặc ẩn phần lanh tô trắng giữa trần gỗ và khuôn nhôm.
   - Đặt `LIGHT-RATTAN-PENDANT` đúng cao độ trần gỗ hoàn thiện (`cord_len = 0.28–0.35m`), chọn `Spot/Area` hướng xuống êm dịu (`2700K`) + tắt specular chói lên thanh nhôm ngang để **không bị 4 đốm sáng nhân đôi trên mép kính**.
3. **Chỉnh độ trong Kính Kiến Trúc Tầng 2–3 (`blender_arch.py` & `blender_interior.py`):**
   - Giảm `Specular IOR Level` / `Coat` trên `Mat_Glass` tầng trên để cân bằng ~`20–25%` phản xạ nhẹ + `75–80%` nhìn xuyên vào lớp rèm voan lụa và đèn hắt nội thất bên trong.
   - Khi render ngoại thất ban ngày (`01`, `04`, `04b`) & chạng vạng (`10`, `11`), giữ đèn nội thất tầng 1–3 bật ở mức ấm vừa phải để toàn bộ mặt tiền sống động đồng đều các tầng, không bị "tầng 1 sáng, tầng 2–3 đen/xanh đục".
4. **Dọn `F1_IndoorPlanter` (`blender_arch.py:1189-1200`) & Bếp Mở Tầng 1:**
   - Gỡ bỏ `F1_IndoorPlanter` cứng 12 quả `ico_sphere`. Đưa chậu cây chuẩn vào hệ placement của `interior_studio` để thay 100% bằng cây CC0 từ kho.
   - Giảm chiều cao kệ `FX-F1-DISPLAY` thành quầy lửng (`1.15m`) + vách kính cường lực trên cao, mở thông tầm nhìn từ sảnh ăn tầng 1 vào quầy tráng bánh cuốn nóng phía sau.
5. **Bản vẽ Kỹ thuật 2D (`drawings_2d.py`):**
   - Bổ sung đường kích thước 3 lớp (lớp 1: chi tiết ô cửa/mảng tường; lớp 2: tim trục; lớp 3: tổng chiều dài/rộng).
   - Bổ sung Bảng thống kê cửa đi / cửa sổ tự động trên tờ mặt bằng hoặc tờ chi tiết, và đẩy vùng đặt text tên phòng tránh hoàn toàn ký hiệu cửa `W1/D1`.

---

## 6. Lộ Trình Thực Thi & Tiêu Chí Nghiệm Thu (`Definition of Done`)

### Lộ trình thực thi khuyến nghị
1. **Pha 1 (Kho Vật Liệu PBR & Kho Nội Thất 3D):** Hoàn thiện `registry.py` (`ambientcg` + `blenderkit` + `sketchfab_cc0` + `bimobject` + `local_studio_vault`), `asset_normalizer.py` (chuẩn hóa `.glb/.fbx/.obj/.blend` theo `mount_type` `floor`/`ceiling_hang`/`wall_mount`/`on_table`), CLI `cadfabric arch asset-import`, và `procurer.py`. Cập nhật `archviz_asset_catalog.json` có đủ nhóm vật liệu ốp (Alu, nhôm, gạch ốp, granite, WPC) + nhóm MVP nội thất (`furniture.dining_table`, `furniture.dining_chair`, `lighting.pendant`, `sanitary.`, `people.`, `vehicle.motorbike`) + gói đồ F&B Việt Nam.
2. **Pha 2 (Sửa 3D Mặt Tiền, Hướng Ốp, Màu Sơn & Thay Đồ Nội Thất từ Kho):** Áp dụng `cladding_spec`, xoay UV đúng hướng ốp, `Color-Fidelity Lock`, xóa `ReflStreetTree_*` + `F1_IndoorPlanter`, sửa full-height `D-F3-BALC` & đèn ban công tầng 3, bổ sung nhà phố liền kề 2 bên, chỉnh kính tầng 2–3, và thay bàn ăn/ghế/đèn thả/WC bằng model kho thật.
3. **Pha 3 (Cổng Kiểm Định `G11` + Tự Sửa `Auto-Repair`):** Gửi ảnh mẫu gốc + checklist vật liệu/hướng ốp vào `qa.py`, thêm `Zero-Primitive Leak Gate` & LAB $\Delta E$ Paint Check, nối 1 vòng `Auto-Repair` trên hero slice khi phát hiện lỗi.
4. **Pha 4 (Bếp Mở, Bản Vẽ 2D & Test Chạy Thật E2E):** Mở tầm nhìn bếp tầng 1, thêm dim 3 lớp & bảng cửa, chạy toàn bộ test suite + build/cài đặt `cadfabric` bản mới.

### Tiêu chí nghiệm thu bắt buộc (Verify sau cùng)
1. **Unit Tests:** `tests/test_v028_studio_grade.py`, `tests/test_v027_international_workflow.py` (`TestBlenderSceneBuildScales` đảm bảo không thêm `bpy.ops.mesh.primitive_*`), `tests/test_v024_choices.py` + unit test mới cho `ambientcg`/`blenderkit`/`local_studio_vault`, `asset_normalizer.py` (kiểm tra chuẩn hóa `origin` theo `floor`/`ceiling_hang`/`wall_mount`), `cladding_spec` UV rotation, và `G11`/`Zero-Primitive Leak Gate` **đạt 100% PASS**.
2. **Chạy nghiệm thu E2E qua CadFabric App** trên dự án đối chứng `nha-hang-banh-cuon-cao-bang` (kèm ảnh mẫu `mat_tien_banh_cuon_cao_bang.jpg`):
   - **Hard Gates:** **`11/11` PASS** (`G01..G11`, 0 FAIL, 0 UNKNOWN), `G01` SHA-256 `design.ifc` & `boq.xlsx` giữ nguyên 100%, `Zero-Primitive Leak` = 0 khối cầu/hộp giả còn sót cho các nhóm đồ rời (`Loose FF&E`) & cây cảnh.
   - **Ảnh mặt tiền & nội thất (`01_facade_shift_lens.png`, `05_interior_*`):**
     - Hết hoàn toàn khối cầu xanh trong kính tầng 2.
     - Cửa kính tầng 3 chạm trần gỗ, đèn thả treo chuẩn không cắt tường & không có đốm sáng nhân đôi trên mép kính.
     - Màu sơn kem ấm khớp sát `#F7ECD6` & vật liệu/hướng ốp được AI kiểm chứng ghi rõ từng vùng trong `qa_report.json`.
     - Kính tầng 2–3 nhìn xuyên rõ rèm/nội thất; có nhà phố liền kề, cây thật, người/xe đúng tỷ lệ; đồ nội thất rời (bàn ghế gỗ, đèn mây tre, bát đĩa Việt Nam, thiết bị WC) sử dụng model thật từ kho (`0` cục xanh nổi giữa bàn tầng 1).
   - **Visual Critic Score (`Claude`):** tăng từ **`68/100` (`v0.28.0`) lên `>= 85/100` (`v0.29.0`)**.

