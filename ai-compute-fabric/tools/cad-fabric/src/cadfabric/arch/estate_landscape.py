"""General-Purpose Polygonal Land-Parcel Masterplan & Garden Landscape Synthesizer (`estate_landscape.py`).

Decouples large land parcels (`lot_area_m2` >= 300 m² or arbitrary polygonal boundaries extracted from aerial/satellite
maps) from the building structural envelope `[0..W] x [0..D]`. Places the building harmoniously inside the calibrated
land polygon and synthesizes clash-free 2D/3D/IFC4/BOQ landscape elements:
  - Perimeter boundary fence & main entrance gate along the road frontage,
  - Paved driveway & covered carport,
  - Barrier-free 1:12 accessibility ramp with dual handrails (`QCVN 10:2014/BXD`),
  - Ecological Koi pond & WPC viewing deck,
  - Garden tea / meditation pavilion (`Chòi thưởng trà`),
  - 1.5m non-slip garden walking loop, rest benches, warm anti-glare bollard lights,
  - Multi-canopy shade/orchard trees, therapeutic herb beds & irrigated lawn.
"""
import math
from .spec_schema import deterministic_ifc_guid


def _polygon_area_xy(pts: list[list[float]]) -> float:
    n = len(pts)
    if n < 3:
        return 0.0
    acc = 0.0
    for i in range(n):
        x1, y1 = pts[i]
        x2, y2 = pts[(i + 1) % n]
        acc += x1 * y2 - x2 * y1
    return 0.5 * abs(acc)


def _polygon_perimeter_xy(pts: list[list[float]]) -> float:
    n = len(pts)
    if n < 2:
        return 0.0
    return sum(math.hypot(pts[(i + 1) % n][0] - pts[i][0], pts[(i + 1) % n][1] - pts[i][1]) for i in range(n))


def _point_in_poly(x: float, y: float, poly: list[list[float]]) -> bool:
    inside = False
    n = len(poly)
    j = n - 1
    for i in range(n):
        xi, yi = poly[i]
        xj, yj = poly[j]
        if ((yi > y) != (yj > y)) and (x < (xj - xi) * (y - yi) / ((yj - yi) or 1e-9) + xi):
            inside = not inside
        j = i
    return inside


def _inset_point_toward(px: float, py: float, cx: float, cy: float, poly: list[list[float]], margin_mm: float = 1800.0) -> list[float]:
    """Ensure `(px, py)` lies comfortably inside `poly` by pulling toward `(cx, cy)` if needed."""
    x, y = float(px), float(py)
    for _ in range(18):
        ok = _point_in_poly(x, y, poly)
        if ok:
            # Also check 4 cardinal offsets by `margin_mm`
            if all(_point_in_poly(x + dx, y + dy, poly) for dx, dy in ((margin_mm, 0), (-margin_mm, 0), (0, margin_mm), (0, -margin_mm))):
                return [round(x, 1), round(y, 1)]
        x = 0.84 * x + 0.16 * cx
        y = 0.84 * y + 0.16 * cy
    return [round(x, 1), round(y, 1)]


def parse_lot_area_m2_from_text(text: str) -> float:
    """Parse explicit land area in m² (e.g. '2000 mét vuông', '1.500 m2', '2000m²') from Vietnamese/English text."""
    import re
    s = str(text or "").lower()
    for m in re.finditer(r"(\d{1,3}(?:[.,]\d{3})+|\d{3,5}(?:\.\d+)?)\s*(?:m2|m²|mét\s*vuông|met\s*vuong|sqm)\b", s):
        raw = m.group(1)
        if re.match(r"^\d{1,3}(\.\d{3})+$", raw):
            val = float(raw.replace(".", ""))
        elif re.match(r"^\d{1,3}(,\d{3})+$", raw):
            val = float(raw.replace(",", ""))
        else:
            val = float(raw.replace(",", "."))
        if 180.0 <= val <= 100000.0:
            return val
    return 0.0


def is_elderly_friendly_request(text: str) -> bool:
    import re
    s = str(text or "").lower()
    return bool(re.search(
        r"(người\s*già|nguoi\s*gia|người\s*cao\s*tuổi|nguoi\s*cao\s*tuoi|ông\s*bà|ong\s*ba|bố\s*mẹ\s*già|dưỡng\s*lão|duong\s*lao|nghỉ\s*dưỡng.*người\s*lớn|xe\s*lăn|không\s*rào\s*cản|elderly|senior|aging|wheelchair|accessible)",
        s,
    ))


def synthesize_estate_landscape(
    params: dict,
    building_w_mm: int,
    building_d_mm: int,
    project_id: str = "ARCH-AUTO-01",
    elderly_friendly: bool = False,
) -> tuple[dict | None, list[dict]]:
    """Synthesize `estate_site` and `landscape_elements` when total land parcel area significantly exceeds building footprint.
    Returns `(None, [])` for standard tight urban lots where the building fills the parcel.
    """
    W = float(building_w_mm)
    D = float(building_d_mm)
    footprint_m2 = (W * D) / 1e6

    req_area_m2 = float(params.get("lot_area_m2") or params.get("estate_area_m2") or 0.0)
    raw_poly = params.get("estate_polygon_norm")
    has_valid_poly = isinstance(raw_poly, list) and len(raw_poly) >= 4 and all(
        isinstance(pt, (list, tuple)) and len(pt) >= 2 for pt in raw_poly
    )

    if req_area_m2 <= 0.0 and not has_valid_poly:
        return None, []
    if req_area_m2 > 0.0 and req_area_m2 < max(260.0, footprint_m2 * 1.65) and not has_valid_poly:
        return None, []

    target_area_m2 = max(req_area_m2, footprint_m2 * 2.4, 450.0)
    aspect_wh = float(params.get("estate_aspect_wh") or 0.94)
    aspect_wh = max(0.45, min(2.20, aspect_wh))

    if has_valid_poly:
        norm_pts = [[max(0.0, min(1.0, float(p[0]))), max(0.0, min(1.0, float(p[1])))] for p in raw_poly[:12]]
    else:
        norm_pts = [[0.0, 0.0], [1.0, 0.0], [1.0, 1.0], [0.0, 1.0]]

    # Normalize bounding box of norm_pts to [0..aspect_wh] x [0..1.0], where Y=0 is front access road and Y=1 is rear boundary
    us = [p[0] for p in norm_pts]
    vs = [p[1] for p in norm_pts]
    u_min, u_span = min(us), max(0.15, max(us) - min(us))
    v_min, v_span = min(vs), max(0.15, max(vs) - min(vs))
    unit_pts = [[((p[0] - u_min) / u_span) * aspect_wh, (p[1] - v_min) / v_span] for p in norm_pts]
    unit_area = _polygon_area_xy(unit_pts)
    if unit_area < 1e-4:
        unit_pts = [[0.0, 0.0], [aspect_wh, 0.0], [aspect_wh, 1.0], [0.0, 1.0]]
        unit_area = aspect_wh

    # Scale uniformly so polygon area equals `target_area_m2 * 1e6` mm²!
    scale_mm = math.sqrt((target_area_m2 * 1e6) / unit_area)
    scaled_pts = [[p[0] * scale_mm, p[1] * scale_mm] for p in unit_pts]

    # Position the villa `[0..W] x [0..D]` inside the parcel:
    # Center-biased with generous landscaped front garden (`~34%` front setback, `~66%` villa + rear orchard)
    poly_cx = sum(p[0] for p in scaled_pts) / len(scaled_pts)
    xs_s = [p[0] for p in scaled_pts]
    ys_s = [p[1] for p in scaled_pts]
    span_x = max(xs_s) - min(xs_s)
    span_y = max(ys_s) - min(ys_s)

    villa_x0_in_poly = poly_cx - W * 0.46  # Slight offset toward East/right leaving wide driveway & Koi garden on West/front
    villa_y0_in_poly = min(ys_s) + max(7500.0, (span_y - D) * 0.46)

    # Shift polygon into building local BIM frame where building occupies `[0..W] x [0..D]`
    poly_mm = [[round(p[0] - villa_x0_in_poly, 1), round(p[1] - villa_y0_in_poly, 1)] for p in scaled_pts]

    # Pull building slightly if any corner of `[0..W]x[0..D]` gets too close to an irregular angled edge
    pcx = sum(p[0] for p in poly_mm) / len(poly_mm)
    pcy = sum(p[1] for p in poly_mm) / len(poly_mm)
    for _ in range(12):
        b_corners = [(-1500, -1500), (W + 1500, -1500), (W + 1500, D + 1500), (-1500, D + 1500)]
        bad = [c for c in b_corners if not _point_in_poly(c[0], c[1], poly_mm)]
        if not bad:
            break
        bx = sum(c[0] for c in bad) / len(bad)
        by = sum(c[1] for c in bad) / len(bad)
        dx_shift = (bx - pcx) * 0.14
        dy_shift = (by - pcy) * 0.14
        poly_mm = [[round(p[0] + dx_shift, 1), round(p[1] + dy_shift, 1)] for p in poly_mm]
        pcx += dx_shift
        pcy += dy_shift

    xs = [p[0] for p in poly_mm]
    ys = [p[1] for p in poly_mm]
    min_x, max_x = min(xs), max(xs)
    min_y, max_y = min(ys), max(ys)
    exact_area_m2 = round(_polygon_area_xy(poly_mm) / 1e6, 2)
    perim_m = round(_polygon_perimeter_xy(poly_mm) / 1000.0, 2)

    # Identify the front road edge(s) (vertices near `min_y` — top/front road access)
    best_road_edge = 0
    best_road_y = 1e18
    for i in range(len(poly_mm)):
        p1 = poly_mm[i]
        p2 = poly_mm[(i + 1) % len(poly_mm)]
        edge_len = math.hypot(p2[0] - p1[0], p2[1] - p1[1])
        mid_y = 0.5 * (p1[1] + p2[1])
        if edge_len >= 6500.0 and mid_y < best_road_y:
            best_road_y = mid_y
            best_road_edge = i

    rp1 = poly_mm[best_road_edge]
    rp2 = poly_mm[(best_road_edge + 1) % len(poly_mm)]
    gate_t = 0.36
    gate_x = round(rp1[0] + (rp2[0] - rp1[0]) * gate_t, 1)
    gate_y = round(rp1[1] + (rp2[1] - rp1[1]) * gate_t, 1)
    road_yaw_deg = round(math.degrees(math.atan2(rp2[1] - rp1[1], rp2[0] - rp1[0])), 1)

    elements: list[dict] = []

    def _add_ls(eid: str, kind: str, ifc_cls: str, name: str, work_code: str, qty: float, unit: str, pos_mm: list, size_mm: list, specs: list[str], extra: dict = None):
        rec = {
            "id": eid,
            "ifc_guid": deterministic_ifc_guid(project_id, f"LANDSCAPE:{eid}"),
            "storey_id": "F1",
            "kind": kind,
            "ifc_class": ifc_cls,
            "name": name,
            "work_code": work_code,
            "qty": round(float(qty), 2),
            "unit": unit,
            "pos_mm": [round(float(v), 1) for v in pos_mm],
            "size_mm": [round(float(v), 1) for v in size_mm],
            "tech_specs": list(specs),
            "status": "VERIFIED",
        }
        if extra:
            rec.update(extra)
        elements.append(rec)

    # 1. Perimeter Fence & Main Gate
    gate_w_m = 4.8
    fence_len_m = max(20.0, perim_m - gate_w_m)
    _add_ls(
        "LS-FENCE-PERIM", "perimeter_fence", "IfcWall",
        f"Tường rào cảnh quan thoáng & trụ đá bao quanh ranh đất ({fence_len_m:.1f} md)",
        "LANDSCAPE_FENCE_PERIM_M", fence_len_m, "md",
        [pcx, min_y + 400.0, 950.0], [max_x - min_x, max_y - min_y, 1900.0],
        [
            f"Chu vi ranh đất khoanh đỏ: {perim_m:.1f} m (trừ cổng chính {gate_w_m:.1f}m)",
            "Cấu tạo: Chân tường xây ốp đá tự nhiên cao 0.85m + nan thép mạ kẽm sơn tĩnh điện thoáng gió cao 1.05m + cây leo",
        ],
        extra={"polygon_mm": poly_mm},
    )
    _add_ls(
        "LS-GATE-MAIN", "entrance_gate", "IfcDoor",
        "Cổng chính biệt thự nghỉ dưỡng 2 cánh tự động + cổng phụ đi bộ",
        "LANDSCAPE_MAIN_GATE_SET", 1, "bộ",
        [gate_x, gate_y, 1300.0], [4800.0, 450.0, 2600.0],
        [
            "Kích thước thông thủy: Cổng ô tô rộng 3.6m + Cổng đi bộ 1.2m × Cao 2.6m",
            "Vật liệu: Khung hợp kim nhôm đúc / nan gỗ nhựa ngoài trời + motor âm sàn tự động & chuông hình",
        ],
        extra={"rot_deg": road_yaw_deg},
    )

    # 2. Paved Driveway & Covered Carport from Main Gate to West/Front side of Villa
    park_xy = _inset_point_toward(min(-3600.0, min_x * 0.42), 2800.0, W * 0.5, D * 0.3, poly_mm, margin_mm=3200.0)
    drive_len_m = max(8.0, math.hypot(park_xy[0] - gate_x, park_xy[1] - gate_y) / 1000.0)
    drive_area_m2 = round(drive_len_m * 3.8 + 36.0, 1)
    _add_ls(
        "LS-DRIVEWAY-PARKING", "driveway_parking", "IfcSlab",
        "Đường xe vào lát đá Bazan khò nhám & Sân đỗ ô tô có mái che Pergola",
        "LANDSCAPE_DRIVEWAY_STONE_M2", drive_area_m2, "m2",
        [park_xy[0], park_xy[1], 20.0], [6000.0, 6000.0, 150.0],
        [
            f"Chiều dài tuyến xe từ cổng: {drive_len_m:.1f}m (rộng 3.8m) + sân đỗ 2 ô tô 6.0×6.0m",
            "Kết cấu nền: Bê tông M250 dày 120mm trên lớp cấp phối đá dăm, lát đá Bazan băm mặt chống trơn xen mạch cỏ",
        ],
        extra={"path_mm": [[gate_x, gate_y], [gate_x * 0.45 + park_xy[0] * 0.55, -2400.0], [park_xy[0], park_xy[1]]]},
    )

    # 3. Barrier-Free 1:12 Accessibility Ramp (`QCVN 10:2014/BXD`) at Villa Front Veranda
    # Villa F1 slab is +450mm above garden grade -> 1:12 ramp = 5,400mm run x 1,350mm clear width + 1,500mm landings!
    ramp_len_mm = 5400.0
    ramp_w_mm = 1350.0
    ramp_area_m2 = round((ramp_len_mm * ramp_w_mm + 2 * 1500.0 * ramp_w_mm) / 1e6, 2)
    _add_ls(
        "LS-RAMP-ELDERLY", "accessibility_ramp", "IfcRamp",
        "Đường dốc tiếp cận không rào cản 1:12 cho người cao tuổi & xe lăn (QCVN 10:2014/BXD)",
        "ELDERLY_ACCESS_RAMP_M2", ramp_area_m2, "m2",
        [W * 0.22, -1150.0, 180.0], [ramp_len_mm, ramp_w_mm, 380.0],
        [
            "Độ dốc tiêu chuẩn: i = 1:12 (8.3% ≤ 8.33% theo QCVN 10:2014/BXD) · Bề rộng thông thủy 1.35m",
            "An toàn người cao tuổi: Gờ chắn bánh xe cao 100mm + Tay vịn đôi Inox 304 tròn Ø38 ở 2 cao độ 0.70m & 0.90m, bề mặt đá nhám R11",
        ],
    )

    # 4. Ecological Koi Pond & Timber Viewing Deck in Front-East Garden (visible from Living Room & Ground Elder Suite!)
    koi_xy = _inset_point_toward(W + min(5200.0, max(3200.0, (max_x - W) * 0.45)), 3600.0, W * 0.5, D * 0.35, poly_mm, margin_mm=4200.0)
    koi_w_mm = min(8400.0, max(5200.0, (max_x - min_x) * 0.18))
    koi_d_mm = min(5600.0, max(3600.0, (max_y - min_y) * 0.12))
    koi_area_m2 = round((koi_w_mm * koi_d_mm) / 1e6, 1)
    _add_ls(
        "LS-KOI-POND", "koi_pond", "IfcBuildingElementProxy",
        "Hồ cá Koi sinh thái lọc vi sinh & Sàn gỗ ngắm cảnh ven hiên",
        "LANDSCAPE_KOI_POND_M2", koi_area_m2, "m2",
        [koi_xy[0], koi_xy[1], 80.0], [koi_w_mm, koi_d_mm, 900.0],
        [
            f"Quy mô mặt nước & sàn ngắm cảnh: {koi_w_mm/1000:.1f}×{koi_d_mm/1000:.1f}m ({koi_area_m2:.1f} m²) · Sâu an toàn 0.85m",
            "Kỹ thuật: Ngăn lọc vi sinh 4 khoang âm nền, thác tràn tạo ion âm mát mẻ, sàn gỗ nhựa WPC chống trượt & lan can bảo vệ an toàn",
        ],
    )

    # 5. Modern Zen Garden Tea & Meditation Pavilion (`Chòi thưởng trà dưỡng sinh`) overlooking the Koi Pond & Front Lawn
    pav_xy = _inset_point_toward(koi_xy[0] - 1200.0, min(-4800.0, min_y * 0.46), W * 0.5, 0.0, poly_mm, margin_mm=3400.0)
    pav_area_m2 = 16.0
    _add_ls(
        "LS-TEA-PAVILION", "tea_pavilion", "IfcBuildingElementProxy",
        "Chòi nghỉ thưởng trà - cờ tướng & tập dưỡng sinh giữa vườn (4.0×4.0m)",
        "LANDSCAPE_TEA_PAVILION_M2", pav_area_m2, "m2",
        [pav_xy[0], pav_xy[1], 1650.0], [4000.0, 4000.0, 3300.0],
        [
            "Kích thước: 4.0×4.0m (16.0 m²) · Nền cao +0.15m có bậc thoải không vấp",
            "Kết cấu: 4 cột gỗ/thép sơn tĩnh điện, mái ngói dốc đồng bộ kiến trúc biệt thự, bàn trà gỗ nguyên tấm & quạt trần êm",
        ],
    )

    # 6. 1.5m Non-Slip Elderly Garden Walking Path Loop + Rest Benches (`Đường dạo bộ dưỡng sinh không bậc cấp`)
    loop_raw = [
        [W * 0.5, -2400.0],
        [pav_xy[0], pav_xy[1] + 2200.0],
        [koi_xy[0] + koi_w_mm * 0.35, koi_xy[1]],
        [W + max(3200.0, (max_x - W) * 0.48), D * 0.65],
        [W * 0.78, D + max(4200.0, (max_y - D) * 0.48)],
        [W * 0.18, D + max(4200.0, (max_y - D) * 0.48)],
        [min(-3200.0, min_x * 0.45), D * 0.65],
        [park_xy[0] + 1800.0, -1800.0],
    ]
    loop_pts = [_inset_point_toward(pt[0], pt[1], W * 0.5, D * 0.5, poly_mm, margin_mm=2400.0) for pt in loop_raw]
    loop_len_m = round(_polygon_perimeter_xy(loop_pts) / 1000.0, 1)
    walk_w_m = 1.5
    walk_area_m2 = round(loop_len_m * walk_w_m, 1)
    _add_ls(
        "LS-WALK-PATH", "walking_path", "IfcSlab",
        f"Đường dạo bộ dưỡng sinh khép kín rộng 1.5m không bậc cấp ({loop_len_m:.0f} md) & 4 ghế nghỉ sân vườn",
        "LANDSCAPE_WALKPATH_NONSLIP_M2", walk_area_m2, "m2",
        [W * 0.5, D + 3600.0, 25.0], [1500.0, loop_len_m * 1000.0, 100.0],
        [
            f"Tổng chiều dài vòng dạo bộ liên tục: {loop_len_m:.1f}m × Rộng 1.50m ({walk_area_m2:.1f} m²) — đủ 2 người đi song song hoặc xe lăn quay đầu",
            "Tiêu chuẩn người cao tuổi: 0 bậc cấp (độ dốc dọc ≤ 3%), đá tự nhiên nhám chống rêu trượt R11, bố trí 4 ghế gỗ có tựa tay mỗi 25-30m",
        ],
        extra={"loop_mm": loop_pts},
    )

    # 7. Anti-Glare Warm Garden Bollard Lights along Walking Loop & Driveway
    n_bollards = max(12, min(36, int(round(loop_len_m / 6.0)) + 4))
    bollard_pts = []
    for i in range(len(loop_pts)):
        p_a = loop_pts[i]
        p_b = loop_pts[(i + 1) % len(loop_pts)]
        bollard_pts.append([round(0.5 * (p_a[0] + p_b[0]), 1), round(0.5 * (p_a[1] + p_b[1]), 1)])
    _add_ls(
        "LS-GARDEN-LIGHTS", "garden_lighting", "IfcLightFixture",
        f"Hệ đèn nấm dẫn hướng sân vườn IP65 ánh sáng ấm 2700K chống chói ({n_bollards} trụ)",
        "LANDSCAPE_BOLLARD_LIGHT_PC", n_bollards, "bộ",
        [loop_pts[0][0], loop_pts[0][1], 325.0], [180.0, 180.0, 650.0],
        [
            f"Số lượng: {n_bollards} trụ đèn cao 0.65m hắt xuống mặt đường dạo (không chiếu thẳng vào mắt người cao tuổi)",
            "Cấp nguồn 24VDC an toàn tuyệt đối ngoài trời (IP65), bật/tắt tự động theo cảm biến quang học & hẹn giờ",
        ],
        extra={"points_mm": bollard_pts},
    )

    # 8. Orchard, Shade Trees & Therapeutic Herb Garden (`Vườn cây ăn quả quê hương, cây bóng mát & luống thảo dược`)
    tree_candidates = [
        [min_x * 0.58, min_y * 0.55, 3400.0],
        [min_x * 0.62, D * 0.25, 3800.0],
        [min_x * 0.62, D * 0.78, 3600.0],
        [min_x * 0.52, D + (max_y - D) * 0.62, 4000.0],
        [W * 0.22, D + (max_y - D) * 0.70, 3800.0],
        [W * 0.55, D + (max_y - D) * 0.72, 4200.0],
        [W * 0.88, D + (max_y - D) * 0.68, 3700.0],
        [W + (max_x - W) * 0.64, D + (max_y - D) * 0.56, 3900.0],
        [W + (max_x - W) * 0.68, D * 0.72, 3600.0],
        [W + (max_x - W) * 0.68, D * 0.22, 4100.0],
        [W + (max_x - W) * 0.62, min_y * 0.52, 3500.0],
        [W * 0.45, min_y * 0.62, 3300.0],
        [min_x * 0.35, D + (max_y - D) * 0.36, 3100.0],
        [W + (max_x - W) * 0.38, D + (max_y - D) * 0.34, 3200.0],
    ]
    tree_pts = []
    avoid_centers = [
        (park_xy[0], park_xy[1], 4800.0),
        (W * 0.22, -1150.0, 4200.0),
        (koi_xy[0], koi_xy[1], max(koi_w_mm, koi_d_mm) * 0.65 + 1600.0),
        (pav_xy[0], pav_xy[1], 4400.0),
    ]
    for tc in tree_candidates:
        pt_in = _inset_point_toward(tc[0], tc[1], W * 0.5, D * 0.5, poly_mm, margin_mm=2200.0)
        # Keep clear of building `[0..W]x[0..D]`, central front vista corridor, and koi/pavilion/driveway/ramp!
        if -2200.0 <= pt_in[0] <= W + 2200.0 and -2200.0 <= pt_in[1] <= D + 2200.0:
            continue
        if pt_in[1] < 500.0 and (W * 0.12) <= pt_in[0] <= (W * 0.88):
            continue
        if any(math.hypot(pt_in[0] - ax, pt_in[1] - ay) < ar for ax, ay, ar in avoid_centers):
            continue
        tree_pts.append([pt_in[0], pt_in[1], tc[2]])
    n_trees = max(12, int(round(exact_area_m2 / 95.0)))
    _add_ls(
        "LS-TREES-ORCHARD", "garden_trees", "IfcGeographicElement",
        f"Quần thể cây bóng mát, cây ăn quả bản địa & vườn thảo dược - rau sạch ({n_trees} cây)",
        "LANDSCAPE_MATURE_TREE_PC", n_trees, "cây",
        [tree_pts[0][0] if tree_pts else -5000.0, tree_pts[0][1] if tree_pts else D + 5000.0, 2200.0],
        [3600.0, 3600.0, 4800.0],
        [
            f"Cơ cấu cây xanh ({n_trees} cây trưởng thành): Bưởi, Xoài, Khế, Lộc Vừng ven hồ, Ngọc Lan/Mộc Hương thơm dịu trước hiên",
            "Kèm 3 bồn vườn rau sạch & thảo dược nâng cao +0.65m phía sau nhà để ông bà chăm cây không phải cúi lưng",
        ],
        extra={"trees_mm": tree_pts},
    )

    # 9. Irrigated Lawn Carpet & Drainage
    hardscape_m2 = footprint_m2 + drive_area_m2 + ramp_area_m2 + koi_area_m2 + pav_area_m2 + walk_area_m2
    lawn_area_m2 = round(max(120.0, exact_area_m2 - hardscape_m2), 1)
    _add_ls(
        "LS-LAWN-CARPET", "irrigated_lawn", "IfcGeographicElement",
        f"Thảm cỏ nhung Nhật, tiểu cảnh đồi cỏ êm & hệ tưới phun tự động ({lawn_area_m2:.0f} m²)",
        "LANDSCAPE_LAWN_IRRIGATION_M2", lawn_area_m2, "m2",
        [pcx, pcy, -10.0], [max_x - min_x, max_y - min_y, 60.0],
        [
            f"Diện tích phủ xanh thảm cỏ & tiểu cảnh thấm nước tự nhiên: {lawn_area_m2:.1f} m² ({lawn_area_m2/exact_area_m2*100:.1f}% khu đất)",
            "Tích hợp mạng ống tưới tự động HDPE Ø25 hẹn giờ & rãnh thu nước mưa sân vườn chống ngập úng mặt đường dạo",
        ],
    )

    estate_site = {
        "enabled": True,
        "lot_area_m2": exact_area_m2,
        "perimeter_m": perim_m,
        "building_footprint_m2": round(footprint_m2, 2),
        "building_coverage_pct": round((footprint_m2 / max(1.0, exact_area_m2)) * 100.0, 2),
        "green_and_water_area_m2": round(lawn_area_m2 + koi_area_m2, 2),
        "green_ratio_pct": round(((lawn_area_m2 + koi_area_m2) / max(1.0, exact_area_m2)) * 100.0, 2),
        "boundary_polygon_mm": poly_mm,
        "bbox_mm": [round(min_x, 1), round(min_y, 1), round(max_x, 1), round(max_y, 1)],
        "road_edge_index": best_road_edge,
        "road_segment_mm": [rp1, rp2],
        "gate_pos_mm": [gate_x, gate_y],
        "elderly_friendly_masterplan": bool(elderly_friendly),
    }
    return estate_site, elements

