"""Standard Engineering Materials (L4) & Standard Parts (L1) Library for CadFabric.

Pure Python stdlib module (zero external dependencies, safe outside/inside CAD sandboxes):
- Curated built-in catalog of verified structural/mechanical materials & ISO/DIN/EN standard parts
- Persistent JSON overrides & additions at `<data_dir>/materials/library.json` (global) and `<project>/.cadfabric/materials.json`
- Request evaluator (`evaluate_for_request`): matches local catalog, detects missing engineering grades/standards,
  searches the Internet via `advisors.public_web_search`, parses specs, and auto-saves new items (`origin="web_auto"`)
- Generates compact verified context blocks for CAD planner & worker prompts (`prompt_block`)
"""
from __future__ import annotations

import datetime
import json
import os
import re
from typing import Callable

# ---------------------------------------------------------------------------
# Built-in Standard Engineering Catalog (24 Materials + 13 Standard Parts)
# ---------------------------------------------------------------------------

def _m(
    item_id, name, grade, equivalents, category, standard,
    density, e_gpa, yield_mpa, uts_mpa, poisson, cte, hardness, max_temp,
    bend_r_t, k_factor, color_hex, notes, source_title="EN / ISO / ASM Reference",
):
    return {
        "id": item_id,
        "kind": "material",
        "name": name,
        "grade": grade,
        "equivalents": list(equivalents),
        "category": category,
        "standard": standard,
        "density_g_cm3": density,
        "E_GPa": e_gpa,
        "yield_MPa": yield_mpa,
        "uts_MPa": uts_mpa,
        "poisson": poisson,
        "cte_um_mK": cte,
        "hardness": hardness,
        "max_temp_C": max_temp,
        "min_bend_radius_t": bend_r_t,
        "k_factor": k_factor,
        "color_hex": color_hex,
        "source": {"title": source_title, "url": "", "retrieved_on": "2026-12-02"},
        "origin": "builtin",
        "status": "verified",
        "scope": "global",
        "uses": 0,
        "notes": notes,
    }


def _p(
    item_id, name, standard, equivalents, category, sizes, key_dims,
    cadlib_helper, color_hex, notes, source_title="ISO / DIN / EN Hardware Catalog", preview_type="",
):
    return {
        "id": item_id,
        "kind": "standard_part",
        "name": name,
        "grade": standard,
        "standard": standard,
        "equivalents": list(equivalents),
        "category": category,
        "sizes": list(sizes),
        "key_dims": dict(key_dims),
        "cadlib_helper": cadlib_helper,
        "color_hex": color_hex,
        "preview_type": preview_type,
        "image_data": "",
        "source": {"title": source_title, "url": "", "retrieved_on": "2026-12-02"},
        "origin": "builtin",
        "status": "verified",
        "scope": "global",
        "uses": 0,
        "notes": notes,
    }


BUILTIN_ITEMS = [
    # --- Structural & Carbon Steels ---
    _m("s235jr", "Thép kết cấu S235JR", "S235JR", ["S235", "SS400", "Q235B", "ASTM A36", "St37-2"], "Thép kết cấu", "EN 10025-2",
       7.85, 210.0, 235.0, 360.0, 0.30, 12.0, "110-150 HB", 400, 1.0, 0.42, "#5c6875",
       "Thép kết cấu phổ thông dễ hàn, dùng cho khung phụ, bệ đỡ, bản mã tải vừa (t<=16 mm: fy=235 MPa).", "EN 10025-2"),
    _m("s275jr", "Thép kết cấu S275JR", "S275JR", ["S275", "1.0044", "St44-2"], "Thép kết cấu", "EN 10025-2",
       7.85, 210.0, 275.0, 430.0, 0.30, 12.0, "130-170 HB", 400, 1.2, 0.42, "#52606e",
       "Thép kết cấu cường độ trung bình (beta_w=0.85 theo EN 1993-1-8 mục 4.5).", "EN 10025-2"),
    _m("s355j2", "Thép kết cấu cường độ cao S355J2 / Q355B", "S355J2", ["S355", "Q355", "Q355B", "S355J2H", "1.0577", "ASTM A572 Gr.50"], "Thép kết cấu", "EN 10025-2 / EN 10219",
       7.85, 210.0, 355.0, 490.0, 0.30, 12.0, "150-190 HB", 420, 1.5, 0.44, "#3b4c5e",
       "Chuẩn kết cấu chịu lực chính: dầm, cột hộp hàn, bản đế, tai clevis (fy=355 MPa t<=16mm, 345 MPa >16-40mm, beta_w=0.90).", "EN 10025-2 / Marcegaglia DoP"),
    _m("s460nh", "Thép hộp chịu lực cao S460NH / S460MLH", "S460NH", ["S460", "S460MLH", "1.8953", "Q460C"], "Thép kết cấu", "EN 10210-1 / EN 10219-1",
       7.85, 210.0, 460.0, 560.0, 0.30, 12.0, "170-210 HB", 420, 2.0, 0.45, "#2b3b4e",
       "Thép kết cấu hạt mịn thường hóa fy=460 MPa (dải dày <=16 mm), giảm trọng lượng cột/trụ chịu nén.", "Tata Steel ForconTT 460MLH / EN 10219"),
    _m("c45", "Thép chế tạo máy C45 / AISI 1045", "C45", ["AISI 1045", "S45C", "1.0503"], "Thép chế tạo máy", "EN ISO 683-1 / JIS G4051",
       7.85, 210.0, 430.0, 680.0, 0.29, 11.5, "190-240 HB", 450, None, None, "#464d56",
       "Thép các-bon trung bình làm trục, then, chốt tải vừa, bánh răng tôi cảm ứng.", "EN ISO 683-1"),
    _m("42crmo4", "Thép hợp kim tôi ram 42CrMo4 / AISI 4140", "42CrMo4", ["AISI 4140", "SCM440", "1.7225", "40CrMo"], "Thép chế tạo máy", "EN ISO 683-2 / ASTM A29",
       7.85, 210.0, 650.0, 900.0, 0.29, 11.2, "28-34 HRC (QT)", 500, None, None, "#2e3640",
       "Chốt bản lề, chốt khóa K cắt đôi, trục chịu mỏi/va đập cao (fy=650 MPa ở đường kính >40-100 mm).", "Sağlam Metal 1.7225 Datasheet"),
    _m("spcc", "Thép tấm cán nguội SPCC / DC01", "SPCC", ["DC01", "1.0330", "AISI 1008"], "Thép tấm chấn dập", "JIS G3141 / EN 10130",
       7.85, 205.0, 180.0, 310.0, 0.30, 12.0, "50-65 HRB", 350, 0.8, 0.40, "#7a8591",
       "Vỏ tủ điện, máng cáp/thanh phụ chia khoang, chi tiết dập chấn nguội.", "JIS G3141"),

    # --- Stainless Steels ---
    _m("sus304", "Thép không gỉ Austenit SUS304 / AISI 304", "SUS304", ["AISI 304", "X5CrNi18-10", "1.4301", "INOX 304"], "Inox (Thép không gỉ)", "EN 10088-2 / ASTM A240",
       7.93, 193.0, 215.0, 520.0, 0.29, 17.2, "160-200 HB", 800, 1.2, 0.43, "#c0c8d0",
       "Chống ăn mòn tốt ngoài trời & đường ống khí/nước thực phẩm; tránh lỗ cắt ren quá chặt do biến cứng nguội.", "EN 10088-2 / ASM"),
    _m("sus316l", "Thép không gỉ hàng hải SUS316L / AISI 316L", "SUS316L", ["AISI 316L", "1.4404", "A4-80"], "Inox (Thép không gỉ)", "EN 10088-2 / ASTM A240",
       7.98, 193.0, 220.0, 530.0, 0.29, 16.0, "160-200 HB", 800, 1.2, 0.43, "#b4bec8",
       "Chứa Mo chống rỗ clorua, dùng cho đầu nối nước, môi trường biển, bu-lông A4.", "EN 10088-2"),
    _m("17-4ph", "Inox hóa bền tiết pha 17-4PH (H900)", "17-4PH", ["AISI 630", "1.4542", "SUS630"], "Inox (Thép không gỉ)", "ASTM A564",
       7.80, 197.0, 1170.0, 1310.0, 0.27, 10.8, "40-44 HRC", 315, None, None, "#a4afb9",
       "Trục van, chốt khóa chính xác cường độ siêu cao kết hợp chống gỉ.", "ASTM A564"),

    # --- Aluminum Alloys ---
    _m("al6061-t6", "Hợp kim nhôm định hình & CNC 6061-T6", "6061-T6", ["AlMg1SiCu", "EN AW-6061", "3.3211"], "Hợp kim nhôm", "ASTM B209 / EN 573-3",
       2.70, 68.9, 276.0, 310.0, 0.33, 23.6, "95 HB", 200, 1.5, 0.44, "#bcc7d4",
       "Chuẩn số 1 cho gia công phay CNC, khung robot, tản nhiệt, mặt bích nhẹ, anode hóa đẹp.", "ASM Aerospace 6061-T6"),
    _m("al5052-h32", "Nhôm tấm chấn CNC 5052-H32", "5052-H32", ["AlMg2.5", "EN AW-5052"], "Hợp kim nhôm", "ASTM B209 / EN 573-3",
       2.68, 70.3, 193.0, 228.0, 0.33, 23.8, "60 HB", 200, 1.0, 0.42, "#c6d0da",
       "Nhôm tấm chuyên chấn gập vỏ hộp, nắp che không nứt mép uốn; chống ăn mòn nước biển rất tốt.", "ASM 5052-H32"),
    _m("al7075-t6", "Nhôm siêu cứng hàng không 7075-T6", "7075-T6", ["AlZn5.5MgCu", "EN AW-7075"], "Hợp kim nhôm", "ASTM B209 / EN 573-3",
       2.81, 71.7, 503.0, 572.0, 0.33, 23.4, "150 HB", 160, 4.0, 0.47, "#9ea9b5",
       "Độ bền chảy ngang thép kết cấu nhưng nhẹ 1/3; tránh uốn nguội, chủ yếu phay CNC chi tiết chịu tải.", "ASM 7075-T6"),
    _m("al6063-t5", "Nhôm thanh đùn T-Slot 6063-T5", "6063-T5", ["EN AW-6063", "AlMg0.7Si"], "Hợp kim nhôm", "EN 755-2",
       2.70, 68.9, 145.0, 185.0, 0.33, 23.4, "60 HB", 200, 1.5, 0.42, "#d0d8e0",
       "Nhôm đùn ép biên dạng phức tạp: thanh định hình 2020/3030/4040, máng dẫn, khung vách kính.", "EN 755-2"),

    # --- Copper & Bearing Alloys ---
    _m("cusn8-bronze", "Đồng thanh thiếc CuSn8 (bạc cuốn GGB MBZ-B09)", "CuSn8", ["GGB MBZ-B09", "CW453K", "DIN 1494"], "Đồng & Hợp kim bạc lót", "EN 1652 / DIN 1494",
       8.80, 115.0, 320.0, 480.0, 0.34, 18.0, "120-160 HB", 250, None, None, "#c58c38",
       "Bạc lót chốt quay tải nặng: p_dyn<=40 MPa, p_stat<=120 MPa, bôi mỡ PV<=2.8 MPa*m/s, lắp H7/f7-h8.", "GGB MBZ-B09 Rev.002 Datasheet"),
    _m("brass-c360", "Đồng thau gia công C36000 / CuZn39Pb3", "C36000", ["CuZn39Pb3", "CW614N", "C3604"], "Đồng & Hợp kim bạc lót", "ASTM B16 / EN 12164",
       8.50, 97.0, 310.0, 400.0, 0.34, 20.5, "78 HRB", 220, None, None, "#d4a84f",
       "Gia công tiện ren cực mịn cho đầu nối khí/nước, cút ren, ống lót dẫn hướng.", "ASTM B16"),
    _m("copper-c110", "Đồng đỏ dẫn điện C11000 / E-Cu", "C11000", ["Cu-ETP", "C1100"], "Đồng & Hợp kim bạc lót", "ASTM B152 / EN 13599",
       8.94, 117.0, 195.0, 250.0, 0.34, 17.0, "85 HB", 250, 1.0, 0.42, "#c86d44",
       "Thanh cái điện, tiếp điểm, tấm tản nhiệt hiệu suất cao.", "ASTM B152"),

    # --- Titanium ---
    _m("ti-6al-4v", "Titan hợp kim Ti-6Al-4V (Grade 5)", "Ti-6Al-4V", ["Grade 5", "3.7165"], "Hợp kim Titan", "ASTM B348 / F136",
       4.43, 113.8, 880.0, 950.0, 0.34, 8.6, "36 HRC", 400, None, None, "#8c929c",
       "Tỷ lệ bền/trọng lượng cực cao, trơ ăn mòn, dùng cho khớp nhẹ hàng không/y tế.", "ASM Ti-6Al-4V"),

    # --- Engineering Polymers & Composites ---
    _m("abs", "Nhựa kỹ thuật ABS (ép phun / vỏ máy)", "ABS", ["Acrylonitrile Butadiene Styrene"], "Nhựa kỹ thuật", "ISO 2580 / ASTM D4673",
       1.05, 2.3, 42.0, 45.0, 0.35, 90.0, "105 Shore R", 85, None, None, "#363e47",
       "Vỏ thiết bị điện tử, tay cầm; góc thoát khuôn >=1.5°, thành đều 1.8-3.0 mm tránh co rút.", "MatWeb Generic ABS"),
    _m("petg", "Nhựa PETG (in 3D chịu lực & kháng ẩm)", "PETG", ["PET-G", "Copolyester"], "Nhựa in 3D / Kỹ thuật", "ASTM D638",
       1.27, 2.1, 48.0, 50.0, 0.38, 65.0, "105 Shore R", 75, None, None, "#3d7ea6",
       "Dẻo dai hơn PLA, chịu nhiệt 70-75°C, chống hóa chất nhẹ, phù hợp in 3D kẹp/vỏ chức năng.", "MatWeb PETG"),
    _m("pla", "Nhựa PLA (in 3D tạo mẫu nhanh)", "PLA", ["Polylactic Acid"], "Nhựa in 3D / Kỹ thuật", "ASTM D638",
       1.24, 3.5, 50.0, 58.0, 0.36, 70.0, "85 Shore D", 55, None, None, "#5a9c76",
       "Cứng nhưng giòn, biến dạng trên 55°C; chỉ dùng cho đồ gá nhẹ & mẫu thử hình dáng.", "MatWeb PLA"),
    _m("pa6-nylon", "Nhựa Nylon PA6 / PA66 chịu mài mòn", "PA6", ["PA66", "Polyamide 6", "Nylon 6"], "Nhựa kỹ thuật", "ISO 1874",
       1.14, 2.8, 70.0, 80.0, 0.39, 85.0, "80 Shore D", 110, None, None, "#eae6dc",
       "Bánh răng nhựa, đệm trượt, puly tự bôi trơn, ống khí nén; hút ẩm làm thay đổi kích thước ~1%.", "ISO 1874"),
    _m("pom-delrin", "Nhựa POM-C (Acetal / Delrin) gia công chính xác", "POM-C", ["Delrin", "POM-H", "Acetal"], "Nhựa kỹ thuật", "ISO 29988",
       1.41, 2.9, 64.0, 68.0, 0.35, 110.0, "85 Shore D", 100, None, None, "#f0efe9",
       "Ma sát cực thấp, phay tiện CNC giữ dung sai tốt nhất trong nhóm nhựa.", "DuPont Delrin / MatWeb"),
    _m("pc-polycarbonate", "Nhựa trong suốt chịu va đập Polycarbonate (PC)", "PC", ["Lexan", "Makrolon"], "Nhựa kỹ thuật", "ISO 7391",
       1.20, 2.4, 62.0, 65.0, 0.37, 68.0, "118 Shore R", 120, None, None, "#a8d2e8",
       "Tấm chắn an toàn máy, cửa quan sát chống va đập gấp >200 lần kính thường.", "Covestro Makrolon"),
    _m("fr4-pcb", "Vật liệu mạch in FR-4 (Epoxy sợi thủy tinh)", "FR-4", ["NEMA FR4", "G10"], "Vật liệu điện / Composite", "IPC-4101",
       1.85, 22.0, 280.0, 310.0, 0.14, 14.0, "110 Shore M", 130, None, None, "#1d6b3e",
       "Bo mạch PCB tiêu chuẩn dày 1.6 mm, cách điện cao.", "IPC-4101"),

    # --- Elastomers & Construction ---
    _m("silicone-60a", "Cao su Silicone 60 Shore A (gioăng chịu nhiệt)", "VMQ-60A", ["Silicone 60A", "MVQ"], "Cao su & Gioăng kín", "ASTM D2000",
       1.20, 0.004, 5.0, 7.5, 0.49, 250.0, "60 Shore A", 200, None, None, "#d96432",
       "Gioăng mặt bích, vỏ kín IP65/IP67, dải nhiệt -55..+200°C.", "Parker O-Ring Handbook"),
    _m("nbr-70a", "Cao su NBR 70 Shore A (phớt dầu / O-Ring)", "NBR-70A", ["Buna-N 70A", "Nitrile"], "Cao su & Gioăng kín", "ISO 3601 / ASTM D2000",
       1.25, 0.006, 8.0, 14.0, 0.49, 180.0, "70 Shore A", 105, None, None, "#26292e",
       "Kháng dầu thủy lực, mỡ bôi trơn, khí nén tiêu chuẩn công nghiệp (-30..+105°C).", "ISO 3601"),
    _m("concrete-c20-25", "Bê tông kết cấu C20/25 (móng / bệ neo)", "C20/25", ["M250", "EN 206 C20/25"], "Xây dựng & Kiến trúc", "EN 206 / EN 1992-4",
       2.40, 30.0, 20.0, 2.2, 0.20, 10.0, "fck_cyl=20 MPa", 300, None, None, "#90969c",
       "Nền/bệ bê tông cốt thép chuẩn tính neo cấy Hilti HAS-U & phản lực mặt đế.", "EN 206 / Hilti ETA-20/0541"),
    _m("tempered-glass", "Kính cường lực kiến trúc (Tempered Glass)", "TG-10", ["Kính cường lực 10-12mm", "EN 12150"], "Xây dựng & Kiến trúc", "EN 12150",
       2.50, 70.0, 120.0, 120.0, 0.22, 9.0, "6 Mohs", 250, None, None, "#9ecce0",
       "Vách kính Showroom, lan can mezzanine; thiết kế kẹp đệm đàn hồi, không khoan sát mép.", "EN 12150"),
    _m("birch-plywood", "Ván ép gỗ bạch dương kỹ thuật (Birch Plywood)", "B-PLY", ["Gỗ ép CNC 18mm", "Baltic Birch"], "Gỗ & Vật liệu tấm", "EN 636",
       0.68, 12.0, 40.0, 50.0, 0.30, 5.0, "3.4 Janka", 100, None, None, "#c9a574",
       "Nội thất công nghiệp, mặt bàn thao tác, mộng CNC ngàm âm dương (dogbone).", "EN 636"),

    # --- Standard Parts & Components Catalog (L1 Hardware & Commercial Catalog) ---
    # 1. Bu-lông, Vít, Đai ốc, Chốt & Neo
    _p("iso-4762-shcs", "Bu-lông lục giác chìm đầu trụ ISO 4762 / DIN 912", "ISO 4762 (DIN 912)", ["DIN 912", "JIS B1176", "SHCS"],
       "Bu-lông & Vít", ["M3", "M4", "M5", "M6", "M8", "M10", "M12", "M16", "M20"],
       {"d_head_M6": 10.0, "k_head_M6": 6.0, "d_head_M8": 13.0, "k_head_M8": 8.0, "d_head_M10": 16.0, "k_head_M10": 10.0, "grade": "8.8 / 10.9 / 12.9 / A2-70"},
       "cadlib.iso_bolt('M6', 20, at=..., axis='-z')", "#7d8690",
       "Dùng lỗ bậc (cbore) theo cadlib.counterbore_hole / cadlib.bolted_joint_pair; cấp bền 8.8 (fy=640, fu=800) hoặc 12.9 (fy=1080).",
       preview_type="shcs_bolt"),
    _p("iso-4017-hex-bolt", "Bu-lông lục giác ngoài ren suốt ISO 4017 / DIN 933", "ISO 4017 (DIN 933)", ["DIN 933", "ISO 4014", "DIN 931"],
       "Bu-lông & Vít", ["M8", "M10", "M12", "M16", "M20", "M24"],
       {"wrench_M12": 18.0, "wrench_M16": 24.0, "wrench_M20": 30.0, "clear_hole_M16": 18.0},
       "cadlib.iso_bolt('M16', 45, at=..., axis='-z')", "#6f7782",
       "Liên kết bản bích kết cấu thép, bản đế chân trụ; giữ khoảng thao tác cờ-lê >= 2.2*s.",
       preview_type="hex_bolt"),
    _p("iso-10642-csunk", "Vít lục giác chìm đầu côn 90° ISO 10642 / DIN 7991", "ISO 10642 (DIN 7991)", ["DIN 7991", "CSUNK", "Flat Head"],
       "Bu-lông & Vít", ["M3", "M4", "M5", "M6", "M8", "M10"],
       {"M4_dk": 8.0, "M5_dk": 10.0, "M6_dk": 12.0, "M8_dk": 16.0, "cone_angle_deg": 90.0},
       "cadlib.countersink_hole(base, at=..., axis='-z', bore_d=5.5, csink_d=10.4, angle=90.0)", "#8a94a0",
       "Bề mặt lắp phẳng không vướng mũ ốc; dùng cùng cadlib.countersink_hole góc vát chuẩn 90°.",
       preview_type="csunk_screw"),
    _p("iso-4032-hex-nut", "Đai ốc lục giác tiêu chuẩn ISO 4032 / DIN 934", "ISO 4032 (DIN 934)", ["DIN 934", "Hex Nut", "Đai ốc M3..M20"],
       "Bu-lông & Vít", ["M3", "M4", "M5", "M6", "M8", "M10", "M12", "M16", "M20"],
       {"M6_s": 10.0, "M6_m": 5.2, "M8_s": 13.0, "M8_m": 6.8, "M12_s": 18.0, "M12_m": 10.8, "M16_s": 24.0, "M16_m": 14.8},
       "cadlib.hex_nut('M8', at=..., axis='z')", "#747d88",
       "Chừa tối thiểu 2 bước ren nhô ra ngoài đai ốc; cấp bền 8 / 10 / Inox A2-70.",
       preview_type="hex_nut"),
    _p("din-985-nyloc-nut", "Đai ốc tự hãm vòng Nylon DIN 985 / ISO 10511", "DIN 985 / ISO 10511", ["Nyloc Nut", "Lock Nut", "ISO 7040"],
       "Bu-lông & Vít", ["M4", "M5", "M6", "M8", "M10", "M12", "M16"],
       {"M6_s": 10.0, "M6_h": 6.0, "M8_s": 13.0, "M8_h": 8.0, "M12_s": 19.0, "M12_h": 12.0, "max_temp_C": 120},
       "cadlib.hex_nut('M8', at=..., axis='z')", "#5d7392",
       "Chống tự tháo khi rung động cao (khung máy, xe AGV, bản lề); dùng dưới 120°C.",
       preview_type="hex_nut"),
    _p("iso-7089-washer", "Long đen phẳng ISO 7089 / DIN 125A", "ISO 7089 (DIN 125A)", ["DIN 125", "Flat Washer"],
       "Bu-lông & Vít", ["M4", "M6", "M8", "M10", "M12", "M16", "M20"],
       {"M8_od": 16.0, "M8_t": 1.6, "M12_od": 24.0, "M12_t": 2.5, "M16_od": 30.0, "M16_t": 3.0},
       "cadlib.flange(16.0, 8.4, 1.6, at=..., axis='z')", "#9ba3ad",
       "Phân bổ lực ép dưới đai ốc/đầu bu-lông trên nhôm, nhựa và lỗ ô-van bản đế.",
       preview_type="washer"),
    _p("din-127-spring-washer", "Long đen vênh chống xoay DIN 127B", "DIN 127B", ["Spring Washer", "Long đen vênh"],
       "Bu-lông & Vít", ["M4", "M5", "M6", "M8", "M10", "M12", "M16"],
       {"M6_od": 11.8, "M6_t": 1.6, "M8_od": 14.8, "M8_t": 2.0, "M12_od": 21.1, "M12_t": 2.5},
       "cadlib.tube(14.8, 8.2, 2.0, at=..., axis='z')", "#6b7280",
       "Đặt giữa đầu bu-lông/đai ốc và long đen phẳng để chống tự nới lỏng dưới tải rung.",
       preview_type="washer"),
    _p("iso-2338-dowel-pin", "Chốt định vị trụ chính xác ISO 2338 / DIN 7 (m6)", "ISO 2338 (DIN 7 / 6325)", ["DIN 6325", "Dowel Pin", "Chốt định vị"],
       "Bu-lông & Vít", ["Ø4×16", "Ø6×24", "Ø8×32", "Ø10×40", "Ø12×50"],
       {"shaft_tol": "m6", "hole_tol": "H7", "hardness_HRC": 60, "chamfer_deg": 15},
       "cadlib.cyl(6.0, 24.0, at=..., axis='z')", "#94a3b8",
       "Định vị chính xác hai nửa vỏ hộp/gá CNC (sai lệch <=0.02 mm); luôn bố trí tối thiểu 2 chốt tách xa nhau.",
       preview_type="dowel_pin"),
    _p("din-471-circlip", "Phanh hãm trục ngoài DIN 471 / E-Clip", "DIN 471 / DIN 6799", ["Circlip", "Snap Ring", "Phe gài trục"],
       "Bu-lông & Vít", ["d8", "d10", "d12", "d15", "d17", "d20", "d25", "d30"],
       {"d12_groove_d": 11.5, "d12_m": 1.10, "d20_groove_d": 19.0, "d20_m": 1.30},
       "cadlib.tube(24.0, 19.0, 1.3, at=..., axis='z')", "#334155",
       "Chặn dọc trục vòng bi, bánh răng trên trục quay; khoét rãnh tiện sâu (d - groove_d)/2.",
       preview_type="dowel_pin"),
    _p("brass-heat-set-insert", "Ốc cấy đồng thau ren nhiệt cho nhựa in 3D", "Heat-Set Threaded Insert", ["CNC Kitchen M3/M4/M5", "Ruthex Insert", "Ốc cấy nhiệt"],
       "Bu-lông & Vít", ["M2×3", "M3×5.7 (hole Ø4.0)", "M4×8.1 (hole Ø5.6)", "M5×9.5 (hole Ø6.4)"],
       {"M3_od": 4.6, "M3_hole": 4.0, "M3_L": 5.7, "M4_od": 6.3, "M4_hole": 5.6, "M4_L": 8.1, "M5_od": 7.1, "M5_hole": 6.4},
       "cadlib.tube(4.6, 3.0, 5.7, at=..., axis='-z')", "#d4a84f",
       "Ép mỏ hàn 220°C vào chi tiết PETG/ABS/PA; thành vây nhựa bao quanh lỗ >= 1.6*OD.",
       preview_type="heat_insert"),
    _p("t-nut-m5-m8", "Đai ốc rãnh T búa trượt (Hammer T-Nut 2020/3030/4040)", "Bosch / T-Slot Hammer Nut", ["T-Nut M4/M5", "Sliding T-Nut M6/M8", "Con trượt rãnh T"],
       "Bu-lông & Vít", ["2020-M4", "2020-M5", "3030-M6", "4040-M6", "4040-M8"],
       {"2020_W": 10.0, "2020_H": 4.5, "4040_W": 16.0, "4040_H": 7.5},
       "cadlib.box(10.0, 6.0, 4.5, at=..., center_xy=True)", "#9aa4b2",
       "Xoay 90° khóa thẳng vào rãnh nhôm định hình mà không cần tháo đầu thanh khung.",
       preview_type="t_nut"),
    _p("hilti-has-u-m16", "Neo hóa chất Hilti HIT-RE 500 V4 / HAS-U 8.8 M16", "ETA-20/0541 (Hilti HIT-RE 500 V4)", ["HAS-U 8.8 M16", "Hilti HIT-RE 500"],
       "Bu-lông & Vít", ["M12", "M16 (h_ef=125mm)", "M20"],
       {"d_mm": 16.0, "d0_drill_mm": 18.0, "h_ef_mm": 125.0, "h_min_conc_mm": 165.0, "s_min_mm": 75.0, "c_min_mm": 50.0, "N_Rd_single_kN": 32.1, "V_Rd_single_kN": 50.2},
       "cadlib.iso_bolt('M16', 160, at=..., axis='-z')", "#b8362a",
       "Cấy 125 mm vào bê tông C20/25 nứt; nhớ nhân hệ số giảm nhóm/mép EN 1992-4 khi bố trí cụm nhiều neo.",
       preview_type="anchor_bolt"),

    # 2. Vòng bi, Gối đỡ & Dẫn hướng tuyến tính
    _p("iso-15-bearing-608", "Vòng bi cầu rãnh sâu ISO 15 (608 / 6204 / 6206)", "ISO 15 (608-2RS / 62xx)", ["SKF 608-2RS", "SKF 6202", "SKF 6204", "SKF 6206"],
       "Vòng bi & Dẫn hướng", ["608 (8×22×7)", "6202 (15×35×11)", "6204 (20×47×14)", "6206 (30×62×16)"],
       {"608": [8, 22, 7], "6202": [15, 35, 11], "6204": [20, 47, 14], "6206": [30, 62, 16]},
       "cadlib.bearing(20.0, 47.0, 14.0, at=..., axis='z')", "#a9b3bf",
       "Kết hợp cadlib.bearing_seat_cut() phay hốc H7/k6; trục quay tốc độ trung bình-cao.",
       preview_type="bearing"),
    _p("ucp-pillow-block", "Gối đỡ trục vòng bi tự lựa UCP 204 / UCP 205 / UCP 206", "JIS B1559 (UCP204..208)", ["UCP204", "UCP205", "UCP206", "FYH UCP"],
       "Vòng bi & Dẫn hướng", ["UCP204 (Ø20, H=33.3, J=95)", "UCP205 (Ø25, H=36.5, J=105)", "UCP206 (Ø30, H=42.9, J=121)"],
       {"204_d": 20.0, "204_H_center": 33.3, "204_J_pitch": 95.0, "205_d": 25.0, "205_H_center": 36.5, "205_J_pitch": 105.0},
       "cadlib.bearing(20.0, 47.0, 31.0, at=(0,0,33.3), axis='y')", "#2e5a44",
       "Thân gang đúc tự lựa bù lệch góc <=2° cho trục băng tải, trục rulo dài.",
       preview_type="bearing"),
    _p("din-1494-bushing-cusn8", "Bạc lót đồng cuốn có lỗ mỡ DIN 1494 / GGB MBZ-B09", "DIN 1494 / ISO 3547", ["GGB MBZ-B09", "SKF PCM"],
       "Vòng bi & Dẫn hướng", ["Ø40×40", "Ø60×40", "Ø70×20", "Ø80×25 (kép = 50mm)"],
       {"p_dyn_max_MPa": 40.0, "p_stat_max_MPa": 120.0, "pv_max_MPa_m_s": 2.8, "housing_fit": "H7", "shaft_fit": "f7-h8"},
       "cadlib.tube(85.0, 80.0, 50.0, at=..., axis='y')", "#c58c38",
       "Dùng cho chốt dao động tốc độ chậm tải nặng; kiểm bề rộng hữu hiệu để p <= 40 MPa.",
       preview_type="bushing"),
    _p("hiwin-mgn12-rail", "Ray trượt vuông mini HIWIN MGN12C / MGN12H", "HIWIN MGN Series", ["MGN12C", "MGN12H", "MGN9H", "MGN15H", "Ray trượt MGN12"],
       "Vòng bi & Dẫn hướng", ["MGN9 (W=20, H=10)", "MGN12C (W=27, H=13, L=34.7)", "MGN12H (W=27, H=13, L=45.4)", "MGN15H (W=32, H=16, L=58.8)"],
       {"rail_W": 12.0, "rail_H": 8.0, "pitch_mm": 25.0, "block_W": 27.0, "asm_H": 13.0, "MGN12H_L": 45.4, "C_dyn_kN": 4.61},
       "cadlib.linear_rail_block('MGN12', rail_len=300.0, block_pos=120.0, at=..., axis='x')", "#64748b",
       "Dẫn hướng máy in 3D, đầu pick-and-place, cơ cấu nhỏ chính xác; lỗ bắt block 4×M3 (20×20 mm).",
       preview_type="linear_rail"),
    _p("hiwin-hgr20-rail", "Ray trượt vuông tải nặng HIWIN HGR20R / HGH20CA", "HIWIN HG Series", ["HGR20", "HGH20CA", "HGW20CC", "HGR15", "HGR25"],
       "Vòng bi & Dẫn hướng", ["HGR15 (H=28, W_rail=15)", "HGR20 (H=30, W_rail=20, W_blk=44, L=77.5)", "HGR25 (H=40, W_rail=23, W_blk=48)"],
       {"rail_W": 20.0, "rail_H": 17.5, "pitch_mm": 60.0, "block_W": 44.0, "asm_H": 30.0, "block_L": 77.5, "C_dyn_kN": 17.75},
       "cadlib.linear_rail_block('HGR20', rail_len=500.0, block_pos=200.0, at=..., axis='x')", "#3b6e52",
       "Máy phay CNC, bàn trượt tải nặng 4 chiều đẳng tải; tạo vai tựa cao 4.5 mm dọc ray chuẩn.",
       preview_type="linear_rail"),
    _p("lm8uu-linear-bearing", "Bạc bi trượt tròn LM8UU / LM12UU / Trục tôi WC", "JIS B1511 / LM..UU", ["LM8UU", "LM10UU", "LM12UU", "LM20UU", "Shaft Ø8..Ø20"],
       "Vòng bi & Dẫn hướng", ["LM8UU (8×15×24)", "LM10UU (10×19×29)", "LM12UU (12×21×30)", "LM16UU (16×28×37)", "LM20UU (20×32×42)"],
       {"LM8UU": [8, 15, 24], "LM12UU": [12, 21, 30], "LM20UU": [20, 32, 42]},
       "cadlib.bearing(12.0, 21.0, 30.0, at=..., axis='x')", "#94a3b8",
       "Kết hợp gối giữ SK/SHF và trục tròn mạ crom cứng HRC 60-64 cho trượt nhẹ hành trình ngắn.",
       preview_type="linear_shaft"),
    _p("sfu1605-ballscrew", "Vít me bi chính xác TBI SFU1605 / SFU2005 + Gối BK/BF", "DIN 69051 (SFU1605 / SFU2005)", ["SFU1204", "SFU1605", "SFU2005", "BK12/BF12"],
       "Vòng bi & Dẫn hướng", ["SFU1204 (Ø12, p=4mm)", "SFU1605 (Ø16, p=5mm, nut OD=28, flange=48)", "SFU2005 (Ø20, p=5mm, nut OD=36, flange=58)"],
       {"screw_d": 16.0, "lead_mm": 5.0, "nut_od": 28.0, "flange_od": 48.0, "nut_len": 40.0, "end_machining": "BK12 / BF12"},
       "cadlib.cyl(16.0, 400.0, at=..., axis='x')", "#a1a9b5",
       "Truyền động trục CNC độ rơ cực thấp (<0.03 mm); chừa không gian gối BK12 (dày 25 mm) & BF12.",
       preview_type="linear_shaft"),
    _p("tr8-leadscrew", "Vít me ren thang Tr8×8 (4-start) + Đai ốc đồng chống rơ", "ISO 2901 (Tr8×8 / Tr10×2)", ["Tr8x8", "T8 Leadscrew", "Tr8x4", "Tr8x2"],
       "Vòng bi & Dẫn hướng", ["Tr8×2 (1-start)", "Tr8×4 (2-start)", "Tr8×8 (4-start, nut OD=22mm flange)"],
       {"d_mm": 8.0, "lead_mm": 8.0, "flange_od": 22.0, "flange_pcd": 16.0, "holes": "4x M3"},
       "cadlib.cyl(8.0, 300.0, at=..., axis='z')", "#c89640",
       "Nâng hạ bàn trục Z máy in 3D/laser nhẹ; dùng cặp đai ốc lò xo chống rơ (anti-backlash).",
       preview_type="linear_shaft"),

    # 3. Động cơ & Cơ cấu truyền động
    _p("nema17-stepper", "Động cơ bước NEMA 17 (mặt bích 42×42 mm)", "NEMA 17 (42SHD / 17HS)", ["42HS40", "17HS4401", "NEMA 17"],
       "Động cơ & Truyền động", ["L=34mm (0.28 Nm)", "L=40mm (0.42 Nm)", "L=48mm (0.55 Nm)", "L=60mm (0.70 Nm)"],
       {"frame_mm": 42.3, "pcd_square_mm": 31.0, "mount_holes": "4x M3", "pilot_d_mm": 22.0, "pilot_h_mm": 2.0, "shaft_d_mm": 5.0, "shaft_len_mm": 24.0},
       "cadlib.nema_motor(17, body_len=40.0, shaft_len=24.0, at=..., axis='z')", "#262b31",
       "Gá bắt chuẩn 4 lỗ M3 hình vuông 31×31 mm, gờ định tâm Ø22 mm; trục Ø5 mm vát D.",
       preview_type="stepper_motor"),
    _p("nema23-stepper", "Động cơ bước NEMA 23 (mặt bích 57×57 mm)", "NEMA 23 (57BYGH / 23HS)", ["57HS76", "NEMA 23", "57BYGH"],
       "Động cơ & Truyền động", ["L=56mm (1.26 Nm)", "L=76mm (1.9 Nm)", "L=100mm (2.8 Nm)", "L=112mm (3.0 Nm)"],
       {"frame_mm": 57.2, "pcd_square_mm": 47.14, "mount_holes": "4x Ø5.2", "pilot_d_mm": 38.1, "pilot_h_mm": 1.6, "shaft_d_mm": 8.0, "shaft_len_mm": 21.0},
       "cadlib.nema_motor(23, body_len=76.0, shaft_len=21.0, at=..., axis='z')", "#1f2429",
       "Truyền động trục CNC/vít me SFU1605; lỗ định tâm Ø38.1 mm, bước lỗ bắt 47.14×47.14 mm.",
       preview_type="stepper_motor"),
    _p("ac-servo-400w", "Động cơ AC Servo 400W / 750W (mặt bích 60 / 80 mm)", "IEC Frame 60 / 80 (400W..750W)", ["Delta ECMA 400W", "Yaskawa SGM7J 400W", "60ST-M01330"],
       "Động cơ & Truyền động", ["400W (60×60, pilot Ø50, shaft Ø14, PCD Ø70)", "750W (80×80, pilot Ø70, shaft Ø19, PCD Ø90)"],
       {"400W_flange": 60.0, "400W_pcd": 70.0, "400W_pilot": 50.0, "400W_shaft": 14.0, "750W_flange": 80.0, "750W_pcd": 90.0, "750W_shaft": 19.0},
       "cadlib.nema_motor(24, body_len=115.0, shaft_len=30.0, at=..., axis='z')", "#1e293b",
       "Động cơ công nghiệp vòng kín có encoder phía đuôi — nhớ chừa >=45 mm không gian giắc cắm đuôi.",
       preview_type="stepper_motor"),
    _p("gt2-pulley-20t", "Puly đai răng GT2 bước 2mm (16T / 20T / 40T)", "Gates PowerGrip 2GT", ["2GT 20T", "GT2 Pulley", "HTD 3M/5M"],
       "Động cơ & Truyền động", ["16T (PD=10.19)", "20T (PD=12.73, OD=12.22, bore Ø5/Ø8)", "40T (PD=25.46)", "60T (PD=38.20)"],
       {"pitch_mm": 2.0, "20T_pd": 12.73, "20T_flange_od": 16.0, "belt_w": "6 / 9 mm"},
       "cadlib.flange(16.0, 5.0, 14.0, at=..., axis='z')", "#c0c8d2",
       "Tính chính xác khoảng cách tâm & góc ôm >= 120°; dây đai GT2 rộng 6 mm hoặc 9 mm.",
       preview_type="gear_pulley"),
    _p("iso-spur-gear-m1-m2", "Bánh răng trụ răng thẳng ISO 53 (Module m=1 / 1.5 / 2)", "ISO 53 / DIN 3960", ["Module 1.0", "Module 1.5", "Module 2.0", "Spur Gear"],
       "Động cơ & Truyền động", ["m=1.0 Z=20..60", "m=1.5 Z=20..50", "m=2.0 Z=16..40"],
       {"pressure_angle_deg": 20.0, "center_dist_formula": "m*(Z1+Z2)/2", "outside_d_formula": "m*(Z+2)"},
       "cadlib.flange(42.0, 10.0, 15.0, at=..., axis='z')", "#6d7782",
       "Góc ăn khớp α=20°, khoảng cách tâm chuẩn a = m*(Z1+Z2)/2; thép C45 tôi răng hoặc nhựa POM.",
       preview_type="gear_pulley"),
    _p("jaw-coupling-plum", "Khớp nối mềm vấu hoa khế (Jaw / Plum Coupling)", "D20L25 / D25L30 / D30L40", ["Jaw Coupling", "Spider Coupling", "Khớp nối mềm"],
       "Động cơ & Truyền động", ["D20×L25 (5×8mm)", "D25×L30 (6.35×8 / 8×10mm)", "D30×L40 (8×12 / 10×14mm)"],
       {"D20_L": 25.0, "D25_L": 30.0, "D30_L": 40.0, "angular_misalign_deg": 1.0},
       "cadlib.cyl(25.0, 30.0, at=..., axis='z')", "#a8b3be",
       "Truyền mô-men giữa trục động cơ bước/servo và vít me, giảm chấn nhờ lõi PU đàn hồi.",
       preview_type="coupling"),
    _p("compression-spring-iso", "Lò xo nén trụ chuẩn khuôn DIN 2095 / ISO 10243", "DIN 2095 / ISO 10243", ["Die Spring", "Compression Spring", "Lò xo nén"],
       "Động cơ & Truyền động", ["OD10×L30", "OD16×L50", "OD20×L60", "OD25×L80"],
       {"rate_formula": "G*d^4 / (8*D^3*Na)", "steel": "EN 10270-1 / SUS302"},
       "cadlib.tube(16.0, 12.0, 50.0, at=..., axis='z')", "#3b82f6",
       "Kiểm độ nén cực đại <= 85% chiều cao kín khối; dẫn hướng bằng chốt trục bên trong khi L0/OD > 4.",
       preview_type="spring"),

    # 4. Thép hình kết cấu & Khung nhôm
    _p("en-10219-shs", "Thép hộp vuông kết cấu hàn EN 10219 SHS", "EN 10219-2", ["SHS 100x5", "SHS 150x6", "SHS 200x8", "SHS 250x8"],
       "Thép hình & Khung", ["100×100×5", "150×150×6", "200×200×8", "250×250×8"],
       {"250x250x8_A_mm2": 7634.2, "250x250x8_I_mm4": 72642437.0, "250x250x8_kg_m": 59.93},
       "cadlib.shs_beam(200, 8, 1000, at=..., axis='z')", "#27649e",
       "Hàn vách ngăn xuyên hộp CIDECT Guide 9 tại các nút gắn tai chốt để tránh bẹp vách mỏng.",
       preview_type="structural_hollow"),
    _p("en-10219-rhs", "Thép hộp chữ nhật kết cấu EN 10219 RHS", "EN 10219-2 RHS", ["RHS 100x50x4", "RHS 120x60x5", "RHS 160x80x6", "RHS 200x100x8"],
       "Thép hình & Khung", ["100×50×4", "120×60×5", "160×80×6", "200×100×8"],
       {"160x80x6_A_mm2": 2670.0, "160x80x6_Iy_cm4": 914.0, "160x80x6_kg_m": 20.9},
       "cadlib.rhs_beam(160, 80, 6, 1000, at=..., axis='x')", "#325d88",
       "Ưu tiên đặt phương cạnh cao song song chiều tải uốn để tối ưu mô-men quán tính Iy.",
       preview_type="structural_hollow"),
    _p("en-10034-h-beam", "Thép hình chữ H / I tiêu chuẩn EN 10034 (HEA / HEB / IPE)", "EN 10034 / DIN 1025", ["HEA 160", "HEA 200", "HEB 200", "IPE 200", "H200x200"],
       "Thép hình & Khung", ["IPE 160 (160×82×5×7.4)", "IPE 200 (200×100×5.6×8.5)", "HEA 200 (190×200×6.5×10)", "HEB 200 (200×200×9×15)"],
       {"HEA200_h": 190.0, "HEA200_b": 200.0, "HEA200_tw": 6.5, "HEA200_tf": 10.0, "HEA200_kg_m": 42.3},
       "cadlib.h_beam(190, 200, 6.5, 10.0, 2000, at=..., axis='x')", "#3f5368",
       "Dầm cầu trục, khung cổng chịu uốn/nén lớn; hàn bản sườn tăng cứng (stiffener) tại gối tựa.",
       preview_type="structural_beam"),
    _p("en-10056-angle-l", "Thép góc đều cạnh L EN 10056-1 / JIS G3192", "EN 10056-1", ["L50x50x5", "L60x60x6", "L75x75x6", "L100x100x10"],
       "Thép hình & Khung", ["L40×40×4", "L50×50×5", "L65×65×6", "L75×75×8", "L100×100×10"],
       {"L50x5_kg_m": 3.77, "L75x6_kg_m": 6.85, "L100x10_kg_m": 15.0},
       "cadlib.box(50, 50, 1000)", "#4b5e71",
       "Thanh giằng chéo, thanh đỡ khay cáp, ke liên kết bản đế.",
       preview_type="structural_beam"),
    _p("t-slot-alu-2020-4040", "Thanh nhôm định hình T-Slot 2020 / 3030 / 4040 / 4080", "ISO 209 / Bosch-Rexroth Profile", ["2020", "3030", "4040", "4080"],
       "Thép hình & Khung", ["20×20 (slot 6mm)", "30×30 (slot 8mm)", "40×40 (slot 8/10mm)", "40×80 (slot 8/10mm)"],
       {"2020_bore": 5.0, "3030_bore": 6.8, "4040_bore": 8.5, "4040_kg_m": 1.92},
       "cadlib.extrusion_profile(size=40, length=600, at=..., axis='x')", "#cdd5de",
       "Dựng khung che bảo vệ, băng tải, giá đỡ cảm biến với ke góc đúc & đai ốc rãnh chữ T.",
       preview_type="tslot_extrusion"),
    _p("corner-bracket-tslot", "Ke góc nhôm đúc 90° cho thanh định hình 2020/3030/4040", "T-Slot Corner Gusset", ["Ke góc 2020", "Ke góc 3030", "Ke góc 4040"],
       "Thép hình & Khung", ["20×20×17", "30×30×26", "40×40×35", "40×80×35"],
       {"2020": [20, 20, 17], "3030": [30, 30, 26], "4040": [40, 40, 35]},
       "cadlib.box(40.0, 40.0, 35.0, at=..., center_xy=False)", "#b6c0cb",
       "Lắp cùng T-Nut + bu-lông đầu trụ M5 (2020) / M6 (3030) / M8 (4040) để liên kết vuông góc không cần taro đầu thanh.",
       preview_type="corner_bracket"),

    # 5. Khí nén, Thủy lực, Làm kín & Dây cáp
    _p("iso-15552-pneumatic-cyl", "Xi-lanh khí nén vuông chuẩn ISO 15552 (SC / DNC)", "ISO 15552 (VDMA 24562)", ["Festo DSBC", "SMC C95", "Airtac SC", "DNC32/40/50/63"],
       "Khí nén & Thủy lực", ["Ø32 (G1/8, rod M10x1.25)", "Ø40 (G1/4, rod M12x1.25)", "Ø50 (G1/4, rod M16x1.5)", "Ø63 (G3/8, rod M16x1.5)"],
       {"D32_pitch_mm": 32.5, "D40_pitch_mm": 38.0, "D50_pitch_mm": 46.5, "D63_pitch_mm": 56.5, "max_bar": 10.0},
       "cadlib.box(45.0, 45.0, 144.0, at=..., center_xy=True)", "#9cb0c4",
       "Lực đẩy lý thuyết ở 6 bar: F = 0.06 * pi*D^2/4 (N); lắp thêm đầu lắc mắt trâu tránh tải ngang cho cần piston.",
       preview_type="pneumatic_cyl"),
    _p("sda-compact-cyl", "Xi-lanh khí nén thân ngắn mỏng SDA / CQ2", "ISO 21287 (SDA / CQ2B)", ["SMC CQ2B", "Airtac SDA", "Compact Cylinder"],
       "Khí nén & Thủy lực", ["SDA20×20", "SDA25×25", "SDA32×30", "SDA40×40", "SDA50×50"],
       {"SDA25_sq": 40.0, "SDA32_sq": 45.0, "SDA40_sq": 52.0, "max_bar": 10.0},
       "cadlib.box(45.0, 45.0, 55.0, at=..., center_xy=True)", "#b0bac5",
       "Chiều dài lắp đặt siêu gọn dùng để kẹp phôi, chốt chặn định vị trên bàn gá.",
       preview_type="pneumatic_cyl"),
    _p("pc-pneumatic-fitting", "Cút nối nhanh khí nén Push-In (PC / PL / SL ren BSPT)", "ISO 14743 (PC / PL Push-in)", ["PC8-02", "PL8-02", "SMC KQ2H", "Festo QS"],
       "Khí nén & Thủy lực", ["Ø6-1/8\"", "Ø8-1/4\"", "Ø10-3/8\"", "Ø12-3/8\""],
       {"tube_od_mm": [6, 8, 10, 12], "max_bar": 10.0, "min_bend_r_pu_8": 20.0},
       "cadlib.cyl(14.0, 26.0, at=..., axis='z')", "#2563eb",
       "Cắm ống PU/PA nhanh chỉ ấn và kéo nhẹ; dùng loại có van tiết lưu SL gắn ngay tại cổng xi-lanh.",
       preview_type="fitting_coupling"),
    _p("iso-4414-esafe-air", "Khớp nối nhanh khí nén an toàn xả áp ISO 4414 (CEJN eSafe)", "ISO 4414", ["CEJN eSafe 320/410", "Prevost PrevoS1"],
       "Khí nén & Thủy lực", ["Ø8 mm", "Ø10 mm (R_uon>=60mm)", "Ø12 mm"],
       {"max_bar": 16.0, "flow_410_l_min": 4000.0, "min_bend_radius_mm": 60.0},
       "cadlib.cyl(26.0, 62.0, at=..., axis='x')", "#f9ab00",
       "Kéo vòng khóa xả hết áp dư phía sau trước khi nhả khớp hoàn toàn, chống giật ống.",
       preview_type="fitting_coupling"),
    _p("dry-break-water-dn12", "Khớp nối nhanh nước tự kín hai phía (Dry-Break DN12)", "Dry-Break Dual-Shutoff", ["Stäubli SPH/BA-CG", "CEJN ultraFLOW", "Walther CG"],
       "Khí nén & Thủy lực", ["DN6", "DN9", "DN12 (R_uon>=75mm)", "DN16"],
       {"max_bar": 16.0, "min_bend_radius_mm": 75.0, "spill_ml": 0.1},
       "cadlib.cyl(32.0, 74.0, at=..., axis='x')", "#00acc1",
       "Đặt khoang đáy kèm van cô lập + van xả cặn + khay hứng thoát nước rò tránh khoang điện/mạng.",
       preview_type="fitting_coupling"),
    _p("iso-3601-oring", "Gioăng tròn O-Ring chuẩn hệ mét ISO 3601", "ISO 3601-1", ["DIN 3771", "AS568", "O-Ring"],
       "Khí nén & Thủy lực", ["CS 1.8 mm", "CS 2.65 mm", "CS 3.55 mm", "CS 5.3 mm"],
       {"squeeze_pct": "15-25%", "groove_depth_factor": 0.78},
       "cadlib.tube(30.0, 24.7, 2.65, at=..., axis='z')", "#26292e",
       "Rãnh làm kín mặt đầu hoặc piston phải chừa hệ số lấp đầy rãnh 75-85%, bo mép vào vát 15-20°.",
       preview_type="oring_seal"),
    _p("tc-oil-seal", "Phớt chắn dầu trục quay môi kép có lò xo TC (DIN 3760)", "DIN 3760 / ISO 6194 (TC)", ["TC 20x35x7", "TC 25x42x7", "TC 30x47x7", "Phớt dầu TC"],
       "Khí nén & Thủy lực", ["20×35×7", "25×42×7", "30×47×7", "35×52×8", "40×62×8"],
       {"housing_fit": "H8", "shaft_roughness_Ra": 0.4, "lip_material": "NBR / FKM (Viton)"},
       "cadlib.tube(35.0, 20.0, 7.0, at=..., axis='z')", "#1e293b",
       "Làm kín trục quay hộp giảm tốc/bạc đạn mỡ; trục tại vị trí môi phớt mài bóng Ra <= 0.4 µm.",
       preview_type="oring_seal"),
    _p("en-12385-wire-rope", "Cáp thép 6×36 IWRC cấp bền 1770 / 1960 MPa", "EN 12385-4", ["Bridon/Cookes 623533 Ø14", "PDQ 6x36 Ø12"],
       "Khí nén & Thủy lực", ["Ø10 mm", "Ø12 mm (90.7 kN)", "Ø14 mm (124 kN)", "Ø16 mm"],
       {"MBL_D12_1770_kN": 90.7, "MBL_D14_1770_kN": 124.0, "min_sheave_ratio": 18},
       "cadlib.cyl(12.0, 1000.0, at=..., axis='z')", "#87929e",
       "Dây văng & cáp tời nâng mái/sàn; chọn đường kính puly >= 18*d và kiểm hệ số an toàn theo tải nâng.",
       preview_type="wire_rope"),

    # 6. Linh kiện Điện, Tự động hóa, Cảm biến & Bo mạch
    _p("din-rail-35mm", "Thanh ray cài thiết bị điện DIN Rail TS35×7.5 (EN 60715)", "IEC/EN 60715 (TS35)", ["DIN Rail 35mm", "TS35x7.5", "TS35x15"],
       "Điện, Cảm biến & Bo mạch", ["35×7.5×1.0 mm", "35×15×1.5 mm (chịu nặng)"],
       {"width_mm": 35.0, "height_mm": 7.5, "slot_pitch_mm": 25.0, "slot_w_mm": 6.2},
       "cadlib.box(35.0, 200.0, 7.5, at=..., center_xy=True)", "#cbd5e1",
       "Gắn MCB, Relay, PLC, Terminal Block, nguồn tổ ong; bắt vít M5/M6 mỗi 150-200 mm lên tấm lắp.",
       preview_type="din_rail"),
    _p("inductive-sensor-m12", "Cảm biến tiệm cận kim loại chuẩn trụ ren M8 / M12 / M18", "IEC 60947-5-2 (NPN/PNP)", ["LJ12A3-4-Z", "Omron E2E-X", "Cảm biến tiệm cận M12"],
       "Điện, Cảm biến & Bo mạch", ["M8 (Sn=2mm, L=45)", "M12 (Sn=4mm, L=52)", "M18 (Sn=8mm, L=62)"],
       {"M12_hole_mm": 12.4, "M12_sn_mm": 4.0, "M12_body_len": 52.0, "unshielded_clear_mm": 36.0},
       "cadlib.cyl(12.0, 52.0, at=..., axis='x')", "#3b82f6",
       "Cảm biến hành trình/home máy CNC; loại không bọc đầu (non-flush) phải chừa vùng trống kim loại xung quanh.",
       preview_type="sensor_cyl"),
    _p("limit-switch-v15", "Công tắc hành trình cần con lăn V-156 / KW12 / ME-8108", "IEC 61058 (V15 Microswitch)", ["V-156-1C25", "Omron D2F", "ME-8108"],
       "Điện, Cảm biến & Bo mạch", ["Microswitch V15 (27.8×15.9×10.3, hole pitch 22.2, Ø3.1)", "Heavy ME-8108 (64×28×25, pitch 56×21)"],
       {"V15_L": 27.8, "V15_H": 15.9, "V15_T": 10.3, "V15_pitch": 22.2, "V15_hole": 3.1},
       "cadlib.box(27.8, 10.3, 15.9, at=..., center_xy=True)", "#27272a",
       "Giới hạn cứng hai đầu hành trình; kích chạm theo hướng tiếp tuyến với con lăn để tránh gãy cần.",
       preview_type="limit_switch"),
    _p("cooling-fan-dc", "Quạt tản nhiệt DC vuông công nghiệp (4010 / 6025 / 8025 / 12025)", "Standard Axial DC Fan", ["Fan 4010", "Fan 6025", "Fan 8025", "Fan 12025"],
       "Điện, Cảm biến & Bo mạch", ["40×40×10 (pitch 32)", "60×60×25 (pitch 50)", "80×80×25 (pitch 71.5)", "120×120×25 (pitch 105, Ø116 hole)"],
       {"40_pitch": 32.0, "60_pitch": 50.0, "80_pitch": 71.5, "120_pitch": 105.0},
       "cadlib.box(80.0, 80.0, 25.0, at=..., center_xy=True)", "#1f2937",
       "Khoét lỗ thông gió tròn bằng Ø cánh + chừa >= 15 mm khoảng trống hút/xả không bị cản khí.",
       preview_type="cooling_fan"),
    _p("iec-61535-gst18", "Đầu nối điện cắm rút khóa an toàn IEC 61535 (GST18 / WINSTA)", "IEC EN 61535", ["Wieland GST18i3/i5", "WAGO WINSTA MIDI"],
       "Điện, Cảm biến & Bo mạch", ["3-pin 250V 20A", "5-pin 400V 25A"],
       {"max_A": 25.0, "rated_V": "250/400V"},
       "cadlib.box(46.0, 28.0, 15.0, at=..., center_xy=True)", "#d93025",
       "Cắt điện & khóa nhánh trước khi rút; tiếp địa PE nối trước ngắt sau; tách vách thép với cáp mạng.",
       preview_type="electrical_conn"),
    _p("gx16-aviation-conn", "Giắc cắm hàng không kim loại có vòng ren khóa GX16 / GX20", "GX12 / GX16 / GX20", ["GX16 4-pin", "GX16 6-pin", "GX20", "Aviation Plug"],
       "Điện, Cảm biến & Bo mạch", ["GX12 (panel Ø12)", "GX16 (panel Ø16, L≈45, 2..9 pin)", "GX20 (panel Ø20, max 15A)"],
       {"GX16_panel_hole_mm": 16.2, "GX16_depth_mm": 38.0, "GX20_panel_hole_mm": 20.2},
       "cadlib.cyl(16.0, 42.0, at=..., axis='y')", "#94a3b8",
       "Bắt xuyên mặt bích vỏ tủ, nối dây động cơ bước, cảm biến hoặc tín hiệu công nghiệp chống tuột.",
       preview_type="electrical_conn"),
    _p("psu-meanwell-lrs", "Bộ nguồn công nghiệp tổ ong MeanWell LRS-150 / LRS-350", "MeanWell LRS / SE Series", ["LRS-150-24", "LRS-350-24", "PSU 24V", "Nguồn tổ ong"],
       "Điện, Cảm biến & Bo mạch", ["LRS-100 (129×97×30)", "LRS-150 (159×97×30)", "LRS-350 (215×115×30)"],
       {"LRS150": [159, 97, 30], "LRS350": [215, 115, 30], "mount_thread": "M4 max depth 3mm"},
       "cadlib.box(215.0, 115.0, 30.0, at=..., center_xy=True)", "#cbd5e1",
       "Chiều sâu vít M4 bắt vào vỏ nguồn KHÔNG quá 3 mm để tránh chạm bo mạch bên trong; chừa >= 20 mm tản nhiệt.",
       preview_type="electrical_conn"),
    _p("rpi-esp32-mount", "Bo mạch nhúng Raspberry Pi 4/5 & Arduino Uno (mặt bằng lỗ bắt)", "Raspberry Pi HAT / Arduino R3", ["Raspberry Pi 4B", "Raspberry Pi 5", "Arduino Uno", "ESP32 DevKit"],
       "Điện, Cảm biến & Bo mạch", ["RPi 4/5 (85×56, holes 58×49, 4×M2.5)", "Arduino Uno (68.6×53.3, holes 4×M3)"],
       {"RPi_L": 85.0, "RPi_W": 56.0, "RPi_pitch_X": 58.0, "RPi_pitch_Y": 49.0, "RPi_hole": 2.75},
       "cadlib.box(85.0, 56.0, 18.0, at=..., center_xy=True)", "#1d6b3e",
       "Dựng sẵn 4 trụ đồng (standoff) cao 5-8 mm M2.5 và khoét khe thẻ microSD + USB-C/Ethernet trên vách hộp.",
       preview_type="pcb_board"),

    # 7. Phụ kiện Tủ máy & Kết cấu công nghiệp
    _p("industrial-hinge-40", "Bản lề cửa tủ công nghiệp hợp kim kẽm/nhôm 40×40", "Hinge 3030 / 4040 / GN 237", ["Bản lề 4040", "Bản lề tủ điện", "GN 237"],
       "Phụ kiện Tủ & Kết cấu", ["30×30 (4×M5)", "40×40 (4×M6, pitch 23×23)", "60×60 nặng (4×M8)"],
       {"4040_L": 40.0, "4040_W": 40.0, "4040_pitch": 23.0, "open_angle_deg": 180.0},
       "cadlib.box(40.0, 40.0, 9.0, at=..., center_xy=True)", "#475569",
       "Bố trí tối thiểu 2-3 bản lề đồng trục; chừa khe hở cửa 2-3 mm phía bản lề để mở góc >= 135°.",
       preview_type="enclosure_hw"),
    _p("leveling-foot-m12", "Chân tăng chỉnh đế cao su chịu tải M10 / M12 / M16", "GN 343 / Leveling Pad D50..D80", ["Chân tăng chỉnh M12", "Leveling Foot", "Chân máy"],
       "Phụ kiện Tủ & Kết cấu", ["D50-M10×80 (350kg)", "D60-M12×100 (600kg)", "D80-M16×120 (1200kg)"],
       {"D60_pad_d": 60.0, "D60_pad_h": 24.0, "M12_stud_L": 100.0},
       "cadlib.cyl(60.0, 24.0, at=..., axis='z')", "#26292e",
       "Cân bằng mặt phẳng khung máy trên nền xưởng nghiêng + giảm rung nhờ đệm đế cao su NBR 70A.",
       preview_type="enclosure_hw"),
    _p("industrial-caster", "Bánh xe đẩy công nghiệp xoay có khóa hãm Ø75 / Ø100 / Ø125", "Heavy Duty Swivel Caster PU", ["Bánh xe PU Ø100", "Caster Wheel", "Chân đế di động"],
       "Phụ kiện Tủ & Kết cấu", ["Ø75 (H=105, plate 95×67, 100kg)", "Ø100 (H=130, plate 105×80, 150kg)", "Ø125 (H=155, plate 105×80, 220kg)"],
       {"D100_total_H": 130.0, "D100_plate": [105, 80], "D100_holes": [80, 60], "swivel_radius": 92.0},
       "cadlib.cyl(100.0, 32.0, at=..., axis='x')", "#dc2626",
       "Chừa bán kính xoay (swivel radius ~95 mm) tránh cấn chân tăng chỉnh hoặc vách tủ.",
       preview_type="enclosure_hw"),
    _p("u-pull-handle", "Tay nắm chữ U công nghiệp M6 / M8 (GN 425 / L=120..200)", "GN 425 / DIN U-Handle", ["Tay nắm tủ M8", "Pull Handle L160", "Tay kéo máy"],
       "Phụ kiện Tủ & Kết cấu", ["CC=96mm (M5)", "CC=128mm (M6, H=40)", "CC=160mm (M8, H=48)", "CC=200mm (M8, H=52)"],
       {"CC160_H": 48.0, "CC160_rod_d": 12.0, "hand_clear_mm": 35.0},
       "cadlib.box(176.0, 12.0, 48.0, at=..., center_xy=True)", "#334155",
       "Chừa khoảng lọt tay tối thiểu 35 mm bên trong cung tay nắm khi đeo găng bảo hộ.",
       preview_type="enclosure_hw"),
]


# Vietnamese & domain synonym hints mapping phrases -> preferred item IDs
_VN_SYNONYMS = {
    "thép không gỉ": ["sus304", "sus316l"],
    "inox": ["sus304", "sus316l"],
    "thép kết cấu": ["s355j2", "s235jr"],
    "thép hộp": ["en-10219-shs", "en-10219-rhs", "s355j2"],
    "hộp hàn": ["en-10219-shs", "s355j2"],
    "thép chữ h": ["en-10034-h-beam"],
    "thép chữ i": ["en-10034-h-beam"],
    "thép góc": ["en-10056-angle-l"],
    "thép v": ["en-10056-angle-l"],
    "nhôm": ["al6061-t6", "al5052-h32", "al6063-t5"],
    "nhôm định hình": ["t-slot-alu-2020-4040", "al6063-t5", "corner-bracket-tslot", "t-nut-m5-m8"],
    "t-slot": ["t-slot-alu-2020-4040", "t-nut-m5-m8", "corner-bracket-tslot"],
    "ke góc": ["corner-bracket-tslot"],
    "đồng thau": ["brass-c360"],
    "bạc đồng": ["cusn8-bronze", "din-1494-bushing-cusn8"],
    "bạc lót": ["din-1494-bushing-cusn8", "cusn8-bronze"],
    "bạc trượt": ["din-1494-bushing-cusn8", "lm8uu-linear-bearing"],
    "vòng bi": ["iso-15-bearing-608", "ucp-pillow-block"],
    "bạc đạn": ["iso-15-bearing-608", "ucp-pillow-block"],
    "gối đỡ": ["ucp-pillow-block"],
    "ray trượt": ["hiwin-mgn12-rail", "hiwin-hgr20-rail"],
    "con trượt": ["hiwin-mgn12-rail", "hiwin-hgr20-rail"],
    "vít me": ["sfu1605-ballscrew", "tr8-leadscrew"],
    "vít me bi": ["sfu1605-ballscrew"],
    "vít me thang": ["tr8-leadscrew"],
    "động cơ bước": ["nema17-stepper", "nema23-stepper"],
    "servo": ["ac-servo-400w"],
    "puly": ["gt2-pulley-20t"],
    "bánh răng": ["iso-spur-gear-m1-m2", "pom-delrin"],
    "khớp nối mềm": ["jaw-coupling-plum"],
    "lò xo": ["compression-spring-iso"],
    "bu-lông": ["iso-4762-shcs", "iso-4017-hex-bolt", "iso-4032-hex-nut"],
    "bulong": ["iso-4762-shcs", "iso-4017-hex-bolt", "iso-4032-hex-nut"],
    "ốc vít": ["iso-4762-shcs", "iso-10642-csunk"],
    "vít côn": ["iso-10642-csunk"],
    "đầu bằng": ["iso-10642-csunk"],
    "đai ốc": ["iso-4032-hex-nut", "din-985-nyloc-nut", "t-nut-m5-m8"],
    "tự hãm": ["din-985-nyloc-nut"],
    "long đen": ["iso-7089-washer", "din-127-spring-washer"],
    "vênh": ["din-127-spring-washer"],
    "chốt định vị": ["iso-2338-dowel-pin"],
    "phanh hãm": ["din-471-circlip"],
    "phe gài": ["din-471-circlip"],
    "cấy nhiệt": ["brass-heat-set-insert"],
    "neo bê tông": ["hilti-has-u-m16", "concrete-c20-25"],
    "bê tông": ["concrete-c20-25"],
    "cáp thép": ["en-12385-wire-rope"],
    "dây văng": ["en-12385-wire-rope"],
    "xi-lanh": ["iso-15552-pneumatic-cyl", "sda-compact-cyl"],
    "xilanh": ["iso-15552-pneumatic-cyl", "sda-compact-cyl"],
    "cút nối": ["pc-pneumatic-fitting"],
    "in 3d": ["petg", "pla", "brass-heat-set-insert"],
    "vỏ nhựa": ["abs", "petg", "brass-heat-set-insert"],
    "gioăng": ["silicone-60a", "iso-3601-oring", "nbr-70a"],
    "phớt": ["tc-oil-seal", "nbr-70a", "iso-3601-oring"],
    "mạch in": ["fr4-pcb", "rpi-esp32-mount"],
    "pcb": ["fr4-pcb", "rpi-esp32-mount"],
    "raspberry": ["rpi-esp32-mount"],
    "cảm biến tiệm cận": ["inductive-sensor-m12"],
    "cảm biến": ["inductive-sensor-m12", "limit-switch-v15"],
    "công tắc hành trình": ["limit-switch-v15"],
    "quạt": ["cooling-fan-dc"],
    "din rail": ["din-rail-35mm"],
    "ray din": ["din-rail-35mm"],
    "nguồn tổ ong": ["psu-meanwell-lrs"],
    "giắc": ["gx16-aviation-conn", "iec-61535-gst18"],
    "bản lề": ["industrial-hinge-40"],
    "chân tăng": ["leveling-foot-m12"],
    "bánh xe": ["industrial-caster"],
    "tay nắm": ["u-pull-handle"],
    "kính": ["tempered-glass", "pc-polycarbonate"],
    "gỗ": ["birch-plywood"],
    "khí nén": ["iso-4414-esafe-air", "iso-15552-pneumatic-cyl", "pc-pneumatic-fitting"],
    "nước làm mát": ["dry-break-water-dn12"],
    "thanh phụ": ["iec-61535-gst18", "iso-4414-esafe-air", "dry-break-water-dn12"],
}


def _slug(val):
    s = re.sub(r"[^a-z0-9]+", "-", str(val or "").lower()).strip("-")
    return s[:48] or "custom-item"


def _global_path(data_dir):
    return os.path.join(os.path.abspath(data_dir), "materials", "library.json")


def _project_path(project):
    if not project:
        return ""
    return os.path.join(os.path.abspath(project), ".cadfabric", "materials.json")


def _read_store(path):
    if not path or not os.path.isfile(path):
        return {}
    try:
        with open(path, encoding="utf-8") as f:
            raw = json.load(f)
        if isinstance(raw, dict) and isinstance(raw.get("items"), dict):
            return raw["items"]
        if isinstance(raw, dict):
            return raw
    except (OSError, ValueError):
        pass
    return {}


def _write_store(path, items_dict):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({"version": 1, "items": items_dict}, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def _normalize_item(raw, default_scope="global"):
    it = dict(raw or {})
    iid = _slug(it.get("id") or it.get("grade") or it.get("name"))
    it["id"] = iid
    it["kind"] = "standard_part" if it.get("kind") == "standard_part" else "material"
    it["name"] = str(it.get("name") or iid).strip()[:140]
    it["grade"] = str(it.get("grade") or it.get("standard") or it["name"]).strip()[:80]
    eqs = it.get("equivalents") or []
    if isinstance(eqs, str):
        eqs = [x.strip() for x in eqs.split(",") if x.strip()]
    it["equivalents"] = [str(x).strip() for x in eqs if str(x).strip()][:12]
    it["category"] = str(it.get("category") or ("Chi tiết tiêu chuẩn" if it["kind"] == "standard_part" else "Vật liệu")).strip()[:60]
    it["standard"] = str(it.get("standard") or "").strip()[:80]
    it["origin"] = str(it.get("origin") or "user")
    it["status"] = "draft" if it.get("status") == "draft" else "verified"
    it["scope"] = "project" if (it.get("scope") or default_scope) == "project" else "global"
    it["uses"] = int(it.get("uses") or 0)
    it["notes"] = str(it.get("notes") or "").strip()[:600]
    col = str(it.get("color_hex") or "#6e7c8a").strip()
    it["color_hex"] = col if re.match(r"^#[0-9a-fA-F]{6}$", col) else "#6e7c8a"
    it["preview_type"] = str(it.get("preview_type") or "").strip().lower()[:40]
    raw_img = str(it.get("image_data") or "").strip()
    if raw_img and re.match(r"^data:image/(?:png|jpeg|jpg|webp|svg\+xml);base64,[A-Za-z0-9+/=]+$", raw_img) and len(raw_img) <= 260000:
        it["image_data"] = raw_img
    else:
        it["image_data"] = ""
    src = it.get("source") if isinstance(it.get("source"), dict) else {}
    it["source"] = {
        "title": str(src.get("title") or "").strip()[:160],
        "url": str(src.get("url") or "").strip()[:300],
        "retrieved_on": str(src.get("retrieved_on") or "").strip()[:20],
    }

    if it["kind"] == "material":
        def _flt(k, default=None):
            v = it.get(k)
            if v in (None, "", "null"):
                return default
            try:
                return round(float(v), 4)
            except (TypeError, ValueError):
                return default
        it["density_g_cm3"] = _flt("density_g_cm3", 7.85)
        it["E_GPa"] = _flt("E_GPa")
        it["yield_MPa"] = _flt("yield_MPa")
        it["uts_MPa"] = _flt("uts_MPa")
        it["poisson"] = _flt("poisson")
        it["cte_um_mK"] = _flt("cte_um_mK")
        it["min_bend_radius_t"] = _flt("min_bend_radius_t")
        it["k_factor"] = _flt("k_factor")
        it["hardness"] = str(it.get("hardness") or "").strip()[:40]
        mt = it.get("max_temp_C")
        try:
            it["max_temp_C"] = int(float(mt)) if mt not in (None, "") else None
        except (TypeError, ValueError):
            it["max_temp_C"] = None
    else:
        sz = it.get("sizes") or []
        if isinstance(sz, str):
            sz = [x.strip() for x in sz.split(",") if x.strip()]
        it["sizes"] = [str(x).strip() for x in sz if str(x).strip()][:20]
        kd = it.get("key_dims")
        it["key_dims"] = dict(kd) if isinstance(kd, dict) else {}
        it["cadlib_helper"] = str(it.get("cadlib_helper") or "").strip()[:140]
    return it


def _merged_map(data_dir=None, project=""):
    merged = {x["id"]: dict(x) for x in BUILTIN_ITEMS}
    if data_dir:
        for k, v in _read_store(_global_path(data_dir)).items():
            norm = _normalize_item(v, "global")
            merged[norm["id"]] = norm
    ppath = _project_path(project)
    if ppath:
        for k, v in _read_store(ppath).items():
            norm = _normalize_item(v, "project")
            norm["scope"] = "project"
            merged[norm["id"]] = norm
    return merged


def list_items(data_dir=None, project="", kind="", query="", origin="", status="", category=""):
    """Return filtered items sorted with project/verified/most-used items clean and predictable."""
    items = list(_merged_map(data_dir, project).values())
    if kind in ("material", "standard_part"):
        items = [x for x in items if x.get("kind") == kind]
    if origin:
        items = [x for x in items if x.get("origin") == origin]
    if status in ("verified", "draft"):
        items = [x for x in items if x.get("status") == status]
    if category:
        cat_l = str(category).strip().lower()
        items = [x for x in items if cat_l in str(x.get("category") or "").lower()]
    q = str(query or "").strip().lower()
    if q:
        q_toks = [t for t in re.split(r"[\s,;]+", q) if t]
        kept = []
        for it in items:
            hay = " ".join([
                it.get("id", ""), it.get("name", ""), it.get("grade", ""),
                it.get("standard", ""), it.get("category", ""), it.get("notes", ""),
                " ".join(it.get("equivalents") or ()), " ".join(it.get("sizes") or ()),
            ]).lower()
            if all(tok in hay for tok in q_toks):
                kept.append(it)
        items = kept
    origin_rank = {"user": 0, "web_auto": 1, "builtin": 2}
    items.sort(key=lambda x: (0 if x.get("scope") == "project" else 1, origin_rank.get(x.get("origin"), 2), -int(x.get("uses") or 0), x.get("name", "").lower()))
    return items


def get_item(data_dir, project, item_id):
    iid = _slug(item_id)
    return _merged_map(data_dir, project).get(iid) or _merged_map(data_dir, project).get(str(item_id or "").strip().lower())


def upsert_item(data_dir, project, item, scope="global"):
    target_scope = "project" if (scope == "project" and project) else "global"
    norm = _normalize_item(item, target_scope)
    norm["scope"] = target_scope
    path = _project_path(project) if target_scope == "project" else _global_path(data_dir)
    if not path:
        raise ValueError("missing data_dir or project path")
    store = _read_store(path)
    if norm["id"] in store and "uses" not in item:
        norm["uses"] = int(store[norm["id"]].get("uses") or norm.get("uses") or 0)
    store[norm["id"]] = norm
    _write_store(path, store)
    return norm


def delete_item(data_dir, project, item_id):
    iid = str(item_id or "").strip()
    removed = False
    for path in (_project_path(project), _global_path(data_dir) if data_dir else ""):
        if not path or not os.path.isfile(path):
            continue
        store = _read_store(path)
        if iid in store:
            del store[iid]
            _write_store(path, store)
            removed = True
    return removed


def set_status(data_dir, project, item_id, status):
    it = get_item(data_dir, project, item_id)
    if not it:
        return None
    it["status"] = "draft" if status == "draft" else "verified"
    if it["origin"] == "builtin":
        it["origin"] = "user"
    return upsert_item(data_dir, project, it, scope=it.get("scope", "global"))


def mark_used(data_dir, project, ids):
    if not ids or not data_dir:
        return
    m = _merged_map(data_dir, project)
    for iid in ids:
        cur = m.get(iid)
        if not cur:
            continue
        cur = dict(cur)
        cur["uses"] = int(cur.get("uses") or 0) + 1
        upsert_item(data_dir, project, cur, scope=cur.get("scope") or "global")


def density_map(data_dir=None, project=""):
    """Flat lowercase lookup `{name/grade/equivalent: density_g_cm3}` for BOM & exporters."""
    out = {}
    for it in _merged_map(data_dir, project).values():
        if it.get("kind") != "material" or not it.get("density_g_cm3"):
            continue
        d = float(it["density_g_cm3"])
        for alias in [it.get("id"), it.get("grade"), it.get("name"), *(it.get("equivalents") or ())]:
            k = str(alias or "").strip().lower()
            if k:
                out[k] = d
    return out


# ---------------------------------------------------------------------------
# Request Matching, Missing-Grade Detection & Internet Lookup + Auto-Save
# ---------------------------------------------------------------------------

def search_local(data_dir, project, text, limit=8):
    """Score and return top local materials & standard parts matching a design prompt."""
    q = str(text or "").strip()
    if not q:
        return []
    q_low = q.lower()
    merged = _merged_map(data_dir, project)

    # Explicit `@mat:<id>`, `@part:<id>` or `@lk:<id>` mentions get highest priority
    explicit_ids = {_slug(m) for m in re.findall(r"@(?:mat|part|lk):([a-zA-Z0-9._-]+)", q)}

    syn_boost = {}
    for phrase, target_ids in _VN_SYNONYMS.items():
        if phrase in q_low:
            for tid in target_ids:
                syn_boost[tid] = syn_boost.get(tid, 0) + 6

    scored = []
    for iid, it in merged.items():
        score = 0
        if iid in explicit_ids:
            score += 100
        score += syn_boost.get(iid, 0)
        tokens = [it.get("id", ""), it.get("grade", ""), it.get("standard", "")] + list(it.get("equivalents") or ())
        for tk in tokens:
            tkl = str(tk or "").strip().lower()
            if not tkl or len(tkl) < 2:
                continue
            if re.search(r"(?<![a-z0-9])" + re.escape(tkl) + r"(?![a-z0-9])", q_low):
                score += 10 if len(tkl) >= 4 else 6
            elif len(tkl) >= 5 and tkl in q_low:
                score += 4
        # Word overlap against name (for non-Vietnamese ASCII terms >= 4 chars)
        for w in re.findall(r"[a-zA-Z0-9]{4,}", it.get("name", "").lower()):
            if w in q_low:
                score += 2
        if score > 0 and it.get("status") == "verified":
            scored.append((score, int(it.get("uses") or 0), it))

    scored.sort(key=lambda r: (-r[0], -r[1], r[2].get("name", "")))
    return [r[2] for r in scored[:limit]]


_KNOWN_DESIGNATION_RE = re.compile(
    r"\b("
    r"(?:AISI|SAE|SUS|JIS|ASTM|DIN|ISO|EN|ASME|NEMA|SKF|NSK|HIWIN|FESTO|SMC|MISUMI)\s*[- ]?[A-Z0-9]{2,}(?:[-/.][A-Z0-9]+)*"
    r"|Inconel\s*\d+|Monel\s*\d+|Hastelloy\s*[A-Z0-9-]+|PEEK|PTFE|Teflon|EPDM|Viton|FKM|PA12|ASA|TPU|Ultem|UHMWPE"
    r"|Al\s*(?:2024|5083|6005|6060|6082|7050)(?:-T\d+)?"
    r"|MGN\d+[HC]?|HGR\d+|NEMA\s*(?:14|17|23|34)"
    r"|S\d{3}[A-Z]{1,3}|Q\d{3}[A-Z]?"
    r")\b",
    re.I,
)


def detect_missing_terms(request, existing_items):
    """Detect specific material grades or standard component designations mentioned in text but missing locally."""
    text = str(request or "")
    if not text.strip():
        return []
    known_blobs = " ".join(
        " ".join([
            it.get("id", ""), it.get("name", ""), it.get("grade", ""),
            it.get("standard", ""), " ".join(it.get("equivalents") or ()),
        ])
        for it in (existing_items or ())
    ).lower()

    missing, seen = [], set()
    for m in _KNOWN_DESIGNATION_RE.finditer(text):
        term = re.sub(r"\s+", " ", m.group(1)).strip()
        low = term.lower()
        norm_tok = re.sub(r"[^a-z0-9]", "", low)
        if not norm_tok or norm_tok in seen:
            continue
        seen.add(norm_tok)
        # Skip if already present in local library aliases/standards/grades
        if re.search(r"(?<![a-z0-9])" + re.escape(low) + r"(?![a-z0-9])", known_blobs):
            continue
        if norm_tok in re.sub(r"[^a-z0-9]", "", known_blobs):
            continue
        # Ignore overly generic tokens like ISO 9001 or single-letter hits
        if low in ("iso 9001", "iso 14001", "en 1090", "en 1993"):
            continue
        missing.append(term)
    return missing[:5]


def _parse_web_specs(query, hits, force_kind="auto"):
    """Extract plausible engineering properties from web search snippets cleanly & conservatively."""
    blob = "\n".join("%s. %s" % (h.get("title") or "", h.get("snippet") or "") for h in (hits or ()))
    q_low = str(query or "").lower()
    is_part_hint = (
        force_kind == "standard_part"
        or (force_kind == "auto" and bool(re.search(
            r"\b(din|iso|skf|nsk|hiwin|nema|mgn|bolt|screw|bearing|nut|washer|coupling|rail|oring|valve|flange|bu-long|vong bi|oc vit)\b",
            q_low,
        )))
    )

    today = datetime.date.today().isoformat()
    first = hits[0] if hits else {}
    src = {
        "title": str(first.get("title") or f"Web: {query}")[:160],
        "url": str(first.get("url") or "")[:300],
        "retrieved_on": today,
    }

    if is_part_hint:
        dims = {}
        for mm in re.finditer(r"\b(OD|ID|bore|width|pitch|thread|length|height|diameter|stroke)\s*[:=]?\s*(\d+(?:\.\d+)?)\s*mm\b", blob, re.I):
            dims[mm.group(1).lower() + "_mm"] = float(mm.group(2))
        sizes = list(dict.fromkeys(re.findall(r"\b(?:M\d{1,2}(?:x[\d.]+)?|\d{2,3}x\d{2,3}(?:x\d{1,2})?)\b", blob)))[:10]
        std_m = re.search(r"\b((?:ISO|DIN|EN|ASTM|JIS|NEMA|ANSI)\s*[- ]?[A-Z0-9]+(?:[-/.][A-Z0-9]+)*)\b", query + " " + blob, re.I)
        std_str = std_m.group(1).upper() if std_m else query[:40]
        snip = str(first.get("snippet") or "").strip()[:240]
        return {
            "id": _slug(query),
            "kind": "standard_part",
            "name": f"{query.strip()} ({std_str})" if std_str.lower() not in q_low else query.strip(),
            "grade": std_str,
            "standard": std_str,
            "equivalents": [],
            "category": "Chi tiết tiêu chuẩn (Internet)",
            "sizes": sizes or [query.strip()],
            "key_dims": dims,
            "cadlib_helper": "",
            "color_hex": "#7d8896",
            "source": src,
            "origin": "web_auto",
            "status": "verified" if (dims or sizes or first.get("url")) else "draft",
            "notes": snip or f"Tra cứu tự động từ Internet cho '{query}'.",
        }

    # Material property extraction with physical sanity checks
    density = None
    for dm in re.finditer(r"(\d+(?:\.\d+)?)\s*(g/cm[³3]|g/cc|g·cm|kg/m[³3])", blob, re.I):
        val = float(dm.group(1))
        unit = dm.group(2).lower()
        if "kg" in unit:
            val /= 1000.0
        if 0.2 <= val <= 22.5:
            density = round(val, 3)
            break

    yield_mpa = None
    for ym in re.finditer(r"yield[^0-9]{0,24}(\d{2,4}(?:\.\d+)?)\s*MPa", blob, re.I):
        v = float(ym.group(1))
        if 5.0 <= v <= 3000.0:
            yield_mpa = round(v, 1)
            break

    uts_mpa = None
    for um in re.finditer(r"(?:tensile|ultimate)[^0-9]{0,24}(\d{2,4}(?:\.\d+)?)\s*MPa", blob, re.I):
        v = float(um.group(1))
        if 5.0 <= v <= 3500.0:
            uts_mpa = round(v, 1)
            break

    e_gpa = None
    for em in re.finditer(r"(?:modulus|young)[^0-9]{0,24}(\d+(?:\.\d+)?)\s*GPa", blob, re.I):
        v = float(em.group(1))
        if 0.01 <= v <= 1200.0:
            e_gpa = round(v, 2)
            break

    std_m = re.search(r"\b((?:ASTM|EN|ISO|DIN|JIS|AISI|SAE|AMS)\s*[- ]?[A-Z0-9]+(?:[-/.][A-Z0-9]+)*)\b", query + " " + blob, re.I)
    snip = str(first.get("snippet") or "").strip()[:240]
    has_numeric = any(x is not None for x in (density, yield_mpa, uts_mpa, e_gpa))

    return {
        "id": _slug(query),
        "kind": "material",
        "name": f"Vật liệu {query.strip()}",
        "grade": query.strip()[:60],
        "equivalents": [],
        "category": "Vật liệu tra cứu Internet",
        "standard": std_m.group(1).upper() if std_m else "",
        "density_g_cm3": density if density is not None else 7.85,
        "E_GPa": e_gpa,
        "yield_MPa": yield_mpa,
        "uts_MPa": uts_mpa,
        "color_hex": "#6a7b8c",
        "source": src,
        "origin": "web_auto",
        "status": "verified" if (has_numeric and first.get("url")) else "draft",
        "notes": snip or f"Tra cứu tự động từ Internet cho '{query}'.",
    }


def lookup_and_save_from_web(
    data_dir,
    project,
    query,
    kind="auto",
    scope="global",
    search_fn: Callable | None = None,
    timeout=None,
):
    """Search the Internet for a material or standard part, parse properties, and auto-save locally."""
    from . import tunables as _tn
    timeout = _tn.get("materials.web_search.timeout_s") if timeout is None else timeout
    q = str(query or "").strip()
    if not q:
        return {"ok": False, "error": "empty query"}
    if search_fn is None:
        from . import advisors
        search_fn = advisors.public_web_search

    q_hint = "dimensions datasheet specification mm standard" if kind == "standard_part" else "density MPa GPa datasheet material properties"
    try:
        hits = search_fn([f"{q} {q_hint}", q], max_results=4, timeout=timeout) or []
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": str(exc)[:200], "hits": []}

    if not hits:
        return {"ok": False, "error": f"Không tìm thấy dữ liệu Internet cho '{q}'.", "hits": []}

    parsed = _parse_web_specs(q, hits, force_kind=kind)
    if not parsed.get("preview_type"):
        try:
            from . import materials_preview as _mp
            parsed["preview_type"] = _mp.infer_preview_type(parsed)
        except Exception:  # noqa: BLE001
            pass
    existed = get_item(data_dir, project, parsed["id"]) is not None
    saved = upsert_item(data_dir, project, parsed, scope=scope)
    return {"ok": True, "item": saved, "created": not existed, "hits": hits[:4]}


def evaluate_for_request(
    data_dir,
    project,
    request,
    allow_web=False,
    scope="global",
    search_fn: Callable | None = None,
):
    """Evaluate a CAD design request against local materials/parts; optionally fetch missing items from web & auto-save."""
    req = str(request or "").strip()
    if not req:
        return {"matched": [], "missing": [], "auto_saved": [], "prompt_block": ""}

    all_items = list(_merged_map(data_dir, project).values())
    matched = search_local(data_dir, project, req, limit=8)
    missing = detect_missing_terms(req, all_items)
    auto_saved = []

    if allow_web and missing:
        for term in missing[:3]:
            res = lookup_and_save_from_web(data_dir, project, term, kind="auto", scope=scope, search_fn=search_fn)
            if res.get("ok") and res.get("item"):
                auto_saved.append(res["item"])
                if all(x["id"] != res["item"]["id"] for x in matched):
                    matched.append(res["item"])

    # Always provide a concise baseline default reference if prompt asks for general mechanical design without naming alloys
    used_ids = [it["id"] for it in matched]
    if data_dir and used_ids:
        mark_used(data_dir, project, used_ids)

    if not matched:
        return {"matched": [], "missing": missing, "auto_saved": [], "prompt_block": ""}

    mats = [x for x in matched if x.get("kind") == "material"]
    parts = [x for x in matched if x.get("kind") != "material"]
    lines = ["STANDARD MATERIALS & STANDARD PARTS LIBRARY (apply exact properties in META['MATERIALS'], BOM, and cadlib parts):"]
    for m in mats[:6]:
        spec_bits = [f"rho={m.get('density_g_cm3')} g/cm3"]
        if m.get("E_GPa"):
            spec_bits.append(f"E={m['E_GPa']} GPa")
        if m.get("yield_MPa"):
            spec_bits.append(f"fy={m['yield_MPa']} MPa")
        if m.get("uts_MPa"):
            spec_bits.append(f"fu={m['uts_MPa']} MPa")
        src_tag = " [web]" if m.get("origin") == "web_auto" else ""
        lines.append(f"- Material `{m['id']}` ({m['grade']}{src_tag}, {m.get('standard') or 'custom'}): " + ", ".join(spec_bits) + f", color={m.get('color_hex')}")
    for pt in parts[:6]:
        kd = pt.get("key_dims") or {}
        kd_s = ", ".join(f"{k}={v}" for k, v in list(kd.items())[:5])
        hlp = f" -> `{pt['cadlib_helper']}`" if pt.get("cadlib_helper") else ""
        src_tag = " [web]" if pt.get("origin") == "web_auto" else ""
        lines.append(f"- Standard part `{pt['id']}` ({pt['standard']}{src_tag}): sizes={pt.get('sizes', [])[:4]}" + (f" [{kd_s}]" if kd_s else "") + hlp)

    return {
        "matched": matched,
        "missing": missing,
        "auto_saved": auto_saved,
        "prompt_block": "\n".join(lines)[:2600],
    }
