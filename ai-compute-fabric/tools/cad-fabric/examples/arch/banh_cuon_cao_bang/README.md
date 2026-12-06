# HỒ SƠ PHƯƠNG ÁN KỸ THUẬT BIM — SHOPHOUSE 4 TẦNG BÁNH CUỐN CAO BẰNG

**Mã dự án:** `BCCB-SHOPHOUSE-01`  
**Đường ống biên dịch:** `cadfabric arch` (`ai-compute-fabric/tools/cad-fabric/src/cadfabric/arch/`)  
**Kết quả kiểm định độc lập:** **6/6 Cổng ĐẠT (`A1..A6` + `buildingSMART IDS 3/3 PASS`)**

## Danh mục hồ sơ xuất ra (`revisions/rev1/`)

1. **Nguồn sự thật tham số:** `revisions/rev1/design_spec.json` (đơn vị chuẩn `mm` nguyên, `IFC GUID` cố định bằng `UUIDv5`).
2. **Mô hình OpenBIM chuẩn quốc tế:** `revisions/rev1/build/design.ifc` (`IFC4`, 4.081 thực thể, 5 tầng, 19 không gian `IfcSpace`, 32 tường, 25 lỗ mở `Void/Fill`, 32 cổng MEP).
3. **Chi tiết gia công B-Rep cơ khí - kiến trúc (`build123d`):**
   - `revisions/rev1/build/details/F1_signage_planter_box.step` (Hộp biển hiệu kiêm bồn cây chống thấm Tầng 1)
   - `revisions/rev1/build/details/F4_vertical_louver_screen.step` (Hệ 16 thanh lam đứng chắn nắng Tầng 4)
   - `revisions/rev1/build/details/F4_pergola_canopy.step` (Hệ giàn Pergola sân thượng Tầng 4)
   - `revisions/rev1/build/details/glass_balustrade_module.step` (Mô-đun lan can kính cường lực 12mm)
4. **Mô hình Web 3D đồng bộ GUID:** `revisions/rev1/build/building.glb` + `element_map.json` (144 nút 3D gắn `ifc_guid` & dòng dự toán).
5. **Bộ bản vẽ kỹ thuật 2D:**
   - **PDF A3 (4 tờ KT-01..KT-04):** `revisions/rev1/drawings/Ho_So_Ban_Ve_Kien_Truc_A3.pdf`
   - **AutoCAD DXF R2010 phân lớp chuẩn `AL2`:** `A01_Mat_Bang_Cac_Tang.dxf`, `A02_Mat_Dung_Va_Mat_Cat_AA.dxf`
   - **Smart SVG nhúng `data-guid` (3 giao diện CSS):** `revisions/rev1/drawings/plan_*.svg`
6. **Bóc tách khối lượng 4 lớp & Dự toán `Decimal` VND (`Null ≠ 0`):**
   - `revisions/rev1/cost/boq.xlsx` (4 sheet: Tổng hợp 2 chế độ độc lập, BOQ chi tiết 281 dòng, Chia gạch thực tế `TileLayout2D`, BOM mua sắm SKU)
   - `revisions/rev1/cost/qto.csv` & `bom_procurement.csv`
7. **Diễn họa 3D Blender 4.2 Cycles + AgX:** `revisions/rev1/renders/01..04_*.png` & `revisions/rev1/build/architecture_studio.blend`.

## Lệnh tái lập toàn bộ hồ sơ

```bash
cd /mnt/2d4726e7-046b-47c7-b9a9-d2a9cc0cfc8d/Work/AIComputeFabric/ai-compute-fabric/tools/cad-fabric
PYTHONPATH=src .venv-arch/bin/python -m cadfabric arch validate --project ../../banh-cuon-cao-bang-bim
PYTHONPATH=src .venv-arch/bin/python -m cadfabric arch build    --project ../../banh-cuon-cao-bang-bim
PYTHONPATH=src .venv-arch/bin/python -m cadfabric arch render   --project ../../banh-cuon-cao-bang-bim --samples 96
```

