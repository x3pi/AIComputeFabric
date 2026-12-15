# Báo cáo Đối chiếu Bộ Hồ sơ Chuẩn Quốc tế & TCVN 5671:2012

Tài liệu này tổng hợp các chỉ số đo được trực tiếp từ các bộ hồ sơ/mô hình BIM chuẩn quốc tế đã tải về trong `reference_dossiers/raw/` và đối chiếu với hồ sơ xuất ra thực tế của **AI Architect**.

## 1. Nguồn chuẩn mực đã tải về máy (`reference_dossiers/raw/`)
| Bộ hồ sơ chuẩn | Nguồn chính thức | Thành phần thực tế đã tải | Giá trị tham chiếu |
|---|---|---|---|
| **KIT AC20-FZK-Haus** | KIT / IAI / IBPSA | `AC20-FZK-Haus.ifc` (IFC4, 2.53 MB) | Chuẩn hình học IFC4 nhà 2 tầng mái dốc + `IfcSpace` / `IfcRoof` / `IfcPropertySet` |
| **buildingSMART Duplex Apartment** | buildingSMART Official Community | 3 file IFC (`Duplex_A`, `Duplex_Electrical`, `Duplex_M`), 2 file COBie (`Design.xlsx`, `Handover.xlsx`), 3 PDF thiết bị, 4 ảnh phối cảnh | Chuẩn phối hợp liên bộ môn KT-MEP + bảng bàn giao thiết bị COBie + tài liệu thiết bị |
| **IfcOpenShell OpenHouse** | IfcOpenShell Reference | `IfcOpenHouse.ifc` (IFC2x3, 1.02 MB) | Chuẩn dựng mô hình nhà ở bằng script Python/C++ sạch hình học |
| **buildingSMART Schependomlaan** | buildingSMART Official Community | `ROOT-Compleet_interne_modelkwaliteit.bcfzip`, ảnh + tài liệu kiểm định | Chuẩn kiểm tra chất lượng mô hình & quản lý issue theo chuẩn BCF |
| **Architectural Design Pipeline** | GitHub Open Standards | `standards.md`, `architecture.md`, `drawing-set.png`, `floors.png`, `plan-to-model.png` | Chuẩn bộ bản vẽ CAD 2D RIBA Stage 2 / AIA (A-100..A-301), trục định vị, dim, nét cắt |
| **TCVN 5671:2012 & TCVN 5571:2012** | Bộ tiêu chí nội địa | `TCVN_5671_2012_CHECKLIST.json` | Danh mục bản vẽ Kiến trúc (`KT`), Kết cấu (`KC`), MEP (`ME`) & khung tên chuẩn VN |

## 2. So sánh cấu trúc mô hình OpenBIM IFC thực tế
| Mô hình | Schema | Tổng thực thể IFC | Tầng (`IfcBuildingStorey`) | Tường (`Wall/Std`) | Cửa đi (`IfcDoor`) | Cửa sổ (`IfcWindow`) | Phòng (`IfcSpace`) | Cột/Dầm | Cầu thang (`IfcStair`) | MEP (`Distribution/Flow`) | PropertySet / Qty |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **KIT AC20-FZK-Haus** | `IFC4` | 44249 | 2 | 26 | 5 | 11 | 7 | 4 | 1 | 0 | 306 / 176 |
| **Duplex Architectural** | `IFC2X3` | 38898 | 4 | 113 | 14 | 24 | 21 | 8 | 2 | 0 | 1459 / 21 |
| **Duplex Electrical MEP** | `IFC2X3` | 30554 | 3 | 0 | 0 | 0 | 1 | 0 | 0 | 181 | 783 / 1 |
| **IfcOpenShell OpenHouse** | `IFC4` | 23180 | 1 | 4 | 1 | 3 | 0 | 0 | 0 | 0 | 1 / 0 |
| **AI Architect Sample (Nha Pho 3F)** | `IFC4` | 17255 | 4 | 24 | 13 | 3 | 16 | 54 | 0 | 1062 | 713 / 0 |

## 3. Chỉ số COBie, QA/QC BCF và Bộ bản vẽ AI Architect
- **COBie Duplex Design (`2012-03-23-Duplex-Design.xlsx`)**: 20 sheet — nổi bật `Component` (232 dòng), `Type` (43 dòng), `Space` (22 dòng), `System` (36 dòng).
- **COBie Duplex Handover (`2012-03-23-Duplex-Handover.xlsx`)**: 20 sheet — bổ sung `Spare`, `Resource`, `Job`, `Document` cho vận hành.
- **Schependomlaan BCF QA (`ROOT-Compleet_interne_modelkwaliteit.bcfzip`)**: 6 issue kiểm tra chất lượng mô hình, 6 góc camera 3D gắn kèm.
- **Mẫu AI Architect 3 tầng kiểm thử**:
  - `arch_checks`: **15/15** cổng đạt chuẩn.
  - PDF Sheet Codes đã xuất: `KT-01, KT-02, KT-03, KT-04, KC-01, ME-01, ME-02, ME-03` (gồm Kiến trúc `KT-00..04`, Kết cấu `KC-01`, MEP `ME-01..03`).
  - Xuất kèm: **9 file SVG**, **5 file DXF**, **370 dòng QTO**, bảng cốt thép BBS (`True`), chia gạch (`True`), lát gạch (`True`), cắt CNC tủ (`True`).

## 4. Đánh giá Gap — Điểm đã đạt & Điểm cần nâng cấp để xuất hồ sơ thi công chuẩn
### Điểm AI Architect đang làm rất tốt (vượt mức Concept Stage 2 quốc tế):
- Đã dùng **IFC4** hiện đại hơn Duplex (IFC2x3), có đầy đủ `IfcPropertySet` và bóc tách sâu sang BOQ Việt Nam (định mức gạch, ốp lát, cốt thép BBS, CNC nội thất).
- Đã có cả Kiến trúc + Kết cấu + MEP trên cùng `design_spec.json` thay vì tách rời thủ công.

### Các khoảng trống (Gap) cần nâng cấp tiếp theo đối chiếu từ bộ chuẩn:
1. **Tách riêng Mặt bằng mái & Chi tiết 1:20 cầu thang / WC (`TCVN 5671:2012`)**: Hiện tại AI Architect gộp chung chi tiết vào `KT-02`/`KT-04` và `KC-01`; hồ sơ thi công thật cần trang riêng cho **Mặt bằng mái**, **Chi tiết thang 1:20** (mặt bằng + mặt cắt bậc/lan can), **Chi tiết WC 1:20** (mặt đứng ốp lát + phễu thu), và **Chi tiết mặt tiền/phào chỉ**.
2. **Xuất mô hình MEP & Kết cấu thật vào IFC (`IfcColumn`/`IfcBeam`/`IfcDistributionElement`/`IfcElementQuantity`)**: Trong IFC mẫu của AI Architect hiện thiên về vỏ kiến trúc (`Wall`/`Slab`/`Door`/`Window`), cần ghi thêm cột dầm (`KC`) và tuyến ống/thiết bị điện nước (`ME`) kèm chuẩn `IfcElementQuantity` (`Qto_WallBaseQuantities`, `Qto_SlabBaseQuantities`) giống `AC20-FZK-Haus`.
3. **Bản vẽ CAD 2D chuẩn lớp AIA/TCVN & Dim 3 lớp + Mái dốc trên mặt bằng mái**: Chuẩn `CAD Standards` dùng rõ layer (`A-WALL`, `A-DOOR`, `A-GLAZ`, `A-AREA-IDEN`...), ký hiệu độ mở cửa dạng cung tròn, mốc cao độ `±0.00` rõ trên mặt cắt/mặt đứng, và **kiểm tra `ezdxf.audit()` tự động** sau khi xuất DXF.
4. **Gói bàn giao COBie `.xlsx` & Nhật ký QA `.bcfzip`**: Bổ sung exporter tạo bảng thiết bị COBie (ít nhất các sheet `Facility`, `Floor`, `Space`, `Zone`, `Type`, `Component`, `System`) và xuất `issues.json` sang định dạng `.bcfzip` chuẩn OpenBIM.

*Báo cáo kiểm toán tự động — đối chiếu 28 hạng mục trong `TCVN_5671_2012_CHECKLIST.json`.*
