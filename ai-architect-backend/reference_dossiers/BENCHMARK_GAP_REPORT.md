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
| **AI Architect Sample (Nha Pho 3F)** | `IFC4` | 18042 | 4 | 24 | 13 | 3 | 16 | 54 | 2 | 1066 | 719 / 116 |

## 3. Chỉ số COBie, QA/QC BCF và Bộ bản vẽ AI Architect
- **COBie Duplex Design (`2012-03-23-Duplex-Design.xlsx`)**: 20 sheet — nổi bật `Component` (232 dòng), `Type` (43 dòng), `Space` (22 dòng), `System` (36 dòng).
- **COBie Duplex Handover (`2012-03-23-Duplex-Handover.xlsx`)**: 20 sheet — bổ sung `Spare`, `Resource`, `Job`, `Document` cho vận hành.
- **Schependomlaan BCF QA (`ROOT-Compleet_interne_modelkwaliteit.bcfzip`)**: 6 issue kiểm tra chất lượng mô hình, 6 góc camera 3D gắn kèm.
- **Mẫu AI Architect 3 tầng kiểm thử**:
  - `arch_checks`: **18/18** cổng đạt chuẩn.
  - PDF Sheet Codes đã xuất (16 tờ): `KT-01, KT-02, KT-03, KT-04, KT-02B, KT-05, KT-06, KC-01, KC-02, KC-03, KC-04, KC-05, ME-01, ME-02, ME-03, ME-04` (gồm Kiến trúc `KT-01..KT-06` với Mặt bằng mái `KT-02B`, Chi tiết thang 1:20 `KT-05`, Chi tiết WC 1:20 `KT-06`, Kết cấu `KC-01..05`, MEP `ME-01..04`).
  - Kết cấu TCVN 5574:2018 & Round-trip: chế độ `PRELIMINARY_TCVN_5574`, xuất mẫu `65` cấu kiện / `24` thanh thép chờ KS Kết cấu duyệt (`Null != 0`).
  - Shop-drawing MEP & Lô đất đa giác: `8` đoạn kiểm cao độ IL/độ dốc, `8` lỗ mở sleeve xuyên sàn/mái, hỗ trợ ranh đất đa giác/VN-2000 (`True`).
  - Xuất kèm: **9 file SVG**, **5 file DXF** (`ezdxf.audit()` lỗi = **0**), **372 dòng QTO**, **COBie `.xlsx`** (`133` component), **OpenBIM `.bcfzip`** (`1` topic), **Thuyết minh kỹ thuật & Submittal PDF** (`14` hạng mục vật tư, `2` trang), bảng cốt thép BBS (`True`), chia gạch (`True`), lát gạch (`True`), cắt CNC tủ (`True`).

## 4. Trạng thái Đối chiếu sau Nâng cấp (BVTC ~95% + Benchmark Parity + Đồng bộ 2D ↔ 3D)
### Các chuẩn mực đã hoàn thiện & vượt chuẩn tham chiếu:
- **OpenBIM IFC4 + Định lượng chuẩn (`AC20-FZK-Haus` parity)**: Đã xuất `IfcStair` (lồng `IfcStairFlight`), cột/dầm kết cấu, hệ thống MEP và đầy đủ `IfcElementQuantity` (`Qto_*BaseQuantities`) trực tiếp vào `design.ifc`.
- **Bộ bản vẽ `TCVN 5671:2012` hoàn chỉnh + kiểm định `ezdxf.audit()`**: Có đầy đủ `KT-02B` Mặt bằng mái, `KT-05` Chi tiết thang 1:20 (kiểm Blondel), `KT-06` Chi tiết WC 1:20 (chống thấm -50mm, độ dốc), Kết cấu `KC-01..05` (mặt bằng móng/giằng/dầm sàn, khai triển cốt thép móng/cột `KC-04`, dầm/sàn/BBS `KC-05` + round-trip `structure_handoff_template.csv` & `approved_rebar_template.json`), MEP `ME-01..04` (sơ đồ 1 sợi mạch nhánh/sụt áp, thoát mưa, bảng cao độ IL & sleeve `ME-04`, tiếp địa chống sét TCVN 9385), kiểm toán DXF 0 lỗi.
- **Lô đất đa giác VN-2000 & Quy hoạch QCVN 01:2021**: Hỗ trợ tọa độ góc thửa VN-2000, nở hậu/vát góc, kiểm định `A4_site_envelope` theo đa giác khoảng lùi & chỉ giới vươn ban công.
- **Bàn giao COBie & OpenBIM QA (`Duplex` & `Schependomlaan` parity)**: Xuất tự động `COBie_Handover.xlsx` (10 sheet) và `QA_Issues.bcfzip` (BCF 2.1).
- **Tài liệu kỹ thuật & Submittal thiết bị (`Duplex` Document parity)**: Tự động xuất `Thuyet_Minh_Ky_Thuat_va_Submittal.pdf` (A4 đa trang) tổng hợp thông số thiết kế, quy chuẩn TCVN, kết quả kiểm định và bảng mã SKU/Submittal trích từ mô hình.
- **Đồng bộ thông số 2 chiều 2D ↔ 3D ↔ OpenBIM**: Sửa cửa/mặt đứng/mặt bằng 2D cập nhật ngược `floors_spec` & mô hình 3D; cổng **`X3_2d_3d_parameter_sync`** khóa chặt cao độ tầng, bậu cửa, lan can, mái và IFC4 không lệch nhau.

*Báo cáo kiểm toán tự động — đối chiếu 28 hạng mục trong `TCVN_5671_2012_CHECKLIST.json`.*
