"""Material Packages (`Economy / Standard / Premium`), Method-B Resource Norms & Cabinet Cut-List (`v0.23.0`).

Implements:
1. `AI-House-BIM` Section 05 (`Gói vật tư: Economy / Standard / Premium`) — 1-click compatible finish/fixture
   tier proposals without touching structural members, validating `rough_in_mm` compatibility.
2. `AI-House-BIM` Section 05 (`Kitchen / furniture`: panel cut-list & `1220x2440mm` board nesting).
3. `AI-House-BIM` Section 06 (`Method B: Resource-based` breakdown into Cement 50kg bags rounded at purchase,
   Sand m³, Stone m³, Skilled Labor man-days, and Equipment shifts, isolated from turnkey totals via Scope Ledger).
"""
import copy
from decimal import Decimal, ROUND_HALF_UP
import math
from .lib_store import load_catalog
from .spec_schema import propagate_spec


MATERIAL_TIER_PROFILES = {
    "economy": {
        "id": "economy",
        "label": "Gói Tiết Kiệm (Economy — Tối ưu ngân sách đầu tư ban đầu)",
        "sku_multiplier": 0.78,
        "finish_rate_multiplier": 0.86,
        "warranty_months": 12,
        "sku_swaps": {
            "SAN-TOILET-1PC-S300": "SAN-TOILET-1PC-S300",
        },
        "note": "Thiết bị sứ tiêu chuẩn nội địa, gạch Porcelain 600x600 phổ thông, sơn tiêu chuẩn, giữ nguyên 100% kết cấu chịu lực.",
    },
    "standard": {
        "id": "standard",
        "label": "Gói Tiêu Chuẩn (Standard — Cân bằng thẩm mỹ & độ bền nhà hàng)",
        "sku_multiplier": 1.00,
        "finish_rate_multiplier": 1.00,
        "warranty_months": 24,
        "sku_swaps": {},
        "note": "Cấu hình cơ sở theo DesignSpec hiện hành (nhôm hệ cách âm, sứ vệ sinh liền khối, gỗ sồi/mây đan tiêu chuẩn).",
    },
    "premium": {
        "id": "premium",
        "label": "Gói Cao Cấp (Premium — Flagship sang trọng & thiết bị thương hiệu cao cấp)",
        "sku_multiplier": 1.32,
        "finish_rate_multiplier": 1.18,
        "warranty_months": 36,
        "sku_swaps": {},
        "note": "Kính hộp Low-E cách nhiệt, gỗ sồi tự nhiên chọn vân phủ dầu lau Osmo, thiết bị vệ sinh & phụ kiện tủ bếp giảm chấn cao cấp; giữ nguyên 100% kết cấu chịu lực.",
    },
}


# Method-B physical resource consumption per unit of net QTO (DEMO reference norms, non-additive with Method-A turnkey!)
METHOD_B_RESOURCE_NORMS = {
    "CONCRETE_C25_READYMIX_M3": {
        "site_mix_alternative": {
            "CEMENT_PCB40_KG": 358.0,
            "SAND_YELLOW_M3": 0.455,
            "STONE_1X2_M3": 0.845,
            "WATER_CLEAN_M3": 0.185,
            "LABOR_CONCRETE_MANDAY": 1.45,
            "MIXER_VIBRATOR_SHIFT": 0.25,
        },
        "readymix_default": {
            "READYMIX_C25_M3": 1.015,  # 1.5% placement loss, NEVER combined with cement/sand/stone!
            "LABOR_CONCRETE_MANDAY": 0.82,
            "VIBRATOR_SHIFT": 0.12,
        },
    },
    "WALL_EXT_200": {
        "CEMENT_PCB40_KG": 19.5,
        "SAND_MORTAR_M3": 0.064,
        "LABOR_MASON_MANDAY": 0.36,
    },
    "WALL_INT_100": {
        "CEMENT_PCB40_KG": 10.2,
        "SAND_MORTAR_M3": 0.033,
        "LABOR_MASON_MANDAY": 0.22,
    },
    "WALL_WC_100": {
        "CEMENT_PCB40_KG": 11.0,
        "SAND_MORTAR_M3": 0.035,
        "LABOR_MASON_MANDAY": 0.26,
    },
    "WALL_PARAPET_150": {
        "CEMENT_PCB40_KG": 15.0,
        "SAND_MORTAR_M3": 0.048,
        "LABOR_MASON_MANDAY": 0.30,
    },
    "PLASTER_PAINT_INT_M2": {
        "CEMENT_PCB40_KG": 4.4,
        "SAND_MORTAR_M3": 0.016,
        "PAINT_ACRYLIC_LITER": 0.26,
        "LABOR_FINISHER_MANDAY": 0.16,
    },
    "PAINT_EXT_WEATHER_M2": {
        "CEMENT_PCB40_KG": 4.6,
        "SAND_MORTAR_M3": 0.017,
        "PAINT_WEATHER_LITER": 0.28,
        "LABOR_FINISHER_MANDAY": 0.19,
    },
    "TILE_LABOR_MORTAR_M2": {
        "TILE_ADHESIVE_KG": 5.2,
        "GROUT_ANTIFUNGAL_KG": 0.35,
        "LABOR_TILER_MANDAY": 0.24,
    },
    "FORMWORK_TIMBER_FILM_M2": {
        "FILM_PLYWOOD_REUSE_M2": 0.22,  # ~4.5x turnover reuse!
        "SHORING_PROP_SHIFT": 0.30,
        "LABOR_CARPENTER_MANDAY": 0.21,
    },
}

RESOURCE_PACK_META = {
    "READYMIX_C25_M3": ("Bê tông thương phẩm C25 (trạm trộn)", "m3", "m3", 1.0, 1380000),
    "CEMENT_PCB40_KG": ("Xi măng PCB40 (quy đổi bao 50kg khi mua)", "kg", "bao_50kg", 50.0, 96000),
    "SAND_YELLOW_M3": ("Cát vàng đổ bê tông", "m3", "m3", 1.0, 420000),
    "SAND_MORTAR_M3": ("Cát mịn xây trát sàng sạch", "m3", "m3", 1.0, 310000),
    "STONE_1X2_M3": ("Đá dăm 1x2 đổ bê tông", "m3", "m3", 1.0, 390000),
    "WATER_CLEAN_M3": ("Nước sạch thi công", "m3", "m3", 1.0, 15000),
    "PAINT_ACRYLIC_LITER": ("Sơn nội thất (quy đổi thùng 18L khi mua)", "lít", "thùng_18L", 18.0, 1850000),
    "PAINT_WEATHER_LITER": ("Sơn chống thấm ngoại thất (thùng 18L)", "lít", "thùng_18L", 18.0, 2650000),
    "TILE_ADHESIVE_KG": ("Keo dán gạch (bao 25kg)", "kg", "bao_25kg", 25.0, 235000),
    "GROUT_ANTIFUNGAL_KG": ("Keo chà mạch kháng khuẩn (túi 1kg)", "kg", "túi_1kg", 1.0, 45000),
    "FILM_PLYWOOD_REUSE_M2": ("Ván khuôn phủ phim 1220x2440 (đã tính luân chuyển 4.5 lần)", "m2_hao_phi", "tấm_2.97m2", 2.9768, 460000),
    "LABOR_CONCRETE_MANDAY": ("Nhân công đổ & bảo dưỡng bê tông (bậc 3.5/7)", "công", "công", 1.0, 520000),
    "LABOR_MASON_MANDAY": ("Nhân công thợ xây gạch", "công", "công", 1.0, 540000),
    "LABOR_FINISHER_MANDAY": ("Nhân công trát, bả & lăn sơn hoàn thiện", "công", "công", 1.0, 540000),
    "LABOR_TILER_MANDAY": ("Nhân công ốp lát gạch", "công", "công", 1.0, 580000),
    "LABOR_CARPENTER_MANDAY": ("Nhân công lắp dựng & tháo dỡ cốp pha", "công", "công", 1.0, 560000),
    "VIBRATOR_SHIFT": ("Ca máy đầm dùi bê tông", "ca", "ca", 1.0, 350000),
    "MIXER_VIBRATOR_SHIFT": ("Ca máy trộn 250L & đầm dùi tại chỗ", "ca", "ca", 1.0, 680000),
    "SHORING_PROP_SHIFT": ("Hệ giáo chống & kích tăng luân chuyển", "ca_hệ", "ca_hệ", 1.0, 120000),
}


def compute_method_b_resources(qto_data: dict, concrete_supply_mode: str = "readymix") -> dict:
    """Compute Method-B physical resource consumption & rounded commercial purchase packs.
    Strictly enforces `Ready-mix` vs `Site-mix` mutual exclusion (`AI-House-BIM` Section 04 & Negative Tests!).
    """
    if concrete_supply_mode not in ("readymix", "site_mix"):
        raise ValueError(f"Unknown concrete_supply_mode: {concrete_supply_mode}")

    totals_net = {}
    for rec in qto_data.get("qto_records", []):
        qty = rec.get("qty")
        if qty is None:
            continue
        wc = rec["work_code"]
        if wc == "CONCRETE_C25_READYMIX_M3":
            sub_key = "site_mix_alternative" if concrete_supply_mode == "site_mix" else "readymix_default"
            factors = METHOD_B_RESOURCE_NORMS[wc][sub_key]
        else:
            factors = METHOD_B_RESOURCE_NORMS.get(wc) or {}
        for res_code, rate in factors.items():
            totals_net[res_code] = totals_net.get(res_code, 0.0) + float(qty) * float(rate)

    # Also add bricks from detailed course-by-course brick engine (or masonry consumption summary)
    bricks_pcs = (qto_data.get("brick_courses_summary") or {}).get("total_purchase_bricks") or (
        (qto_data.get("masonry_consumption_summary") or {}).get("estimated_bricks_pieces", 0)
    )

    lines = []
    total_resource_demo_vnd = Decimal("0")
    if bricks_pcs > 0:
        b_cost = int(bricks_pcs) * 1450
        total_resource_demo_vnd += Decimal(b_cost)
        lines.append({
            "resource_code": "BRICK_CLAY_80X80X180_PC",
            "name": "Gạch xây đất nung / tuynel (đếm từ lưới hàng gạch trừ cửa)",
            "consumption_net": int(bricks_pcs),
            "consumption_unit": "viên",
            "purchase_qty_rounded": int(math.ceil(bricks_pcs / 100.0) * 100),  # pallet/ thiên 100 viên
            "purchase_pack_unit": "viên (chẵn trăm)",
            "unit_price_demo_vnd": 1450,
            "line_total_demo_vnd": int(math.ceil(bricks_pcs / 100.0) * 100) * 1450,
        })

    for rcode, net_val in sorted(totals_net.items()):
        name, c_unit, p_unit, pack_sz, u_price = RESOURCE_PACK_META[rcode]
        if pack_sz > 1.0:
            # Round commercial bags/buckets/sheets ONLY at purchase stage, NEVER on net consumption!
            p_qty = int(math.ceil(net_val / pack_sz))
        else:
            p_qty = round(net_val, 2)
        ln_vnd = int((Decimal(str(p_qty)) * Decimal(str(u_price))).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
        total_resource_demo_vnd += Decimal(ln_vnd)
        lines.append({
            "resource_code": rcode,
            "name": name,
            "consumption_net": round(net_val, 3),
            "consumption_unit": c_unit,
            "purchase_qty_rounded": p_qty,
            "purchase_pack_unit": p_unit,
            "unit_price_demo_vnd": u_price,
            "line_total_demo_vnd": ln_vnd,
        })

    return {
        "method": "B_RESOURCE_BASED_REFERENCE",
        "concrete_supply_mode": concrete_supply_mode,
        "scope_ledger_note": "Phương pháp B (Hao phí Vật tư rời + Nhân công + Máy) độc lập để đội mua hàng/chủ nhà kiểm soát định mức; KHÔNG cộng dồn vào đơn giá trọn gói Phương pháp A.",
        "resource_lines": lines,
        "method_b_shell_and_finish_subtotal_demo_vnd": int(total_resource_demo_vnd),
    }


def compute_cabinet_cutlist(spec: dict, company_dir: str = None) -> dict:
    """Parametric board cut-list & `1220x2440mm` sheet nesting for wooden cabinets/counters (`AI-House-BIM` Section 05)."""
    cat = load_catalog(company_dir)["items"]
    board_area_mm2 = 1220.0 * 2440.0
    panels = []
    total_edge_band_m = 0.0
    total_hinges = 0

    for fx in spec.get("fixtures") or []:
        sku = fx["sku"]
        if not any(k in sku for k in ("CABINET", "PANTRY", "DISPLAY", "WARDROBE", "CONSOLE", "ISLAND", "ALTAR")):
            continue
        citem = cat.get(sku, {})
        W, D, H = [float(x) for x in citem.get("bbox_mm", [1800, 600, 850])]
        t = 18.0  # 18mm moisture-resistant HMR MDF / Oak veneer plywood
        # Decompose cabinet into side panels (2), top/bottom/shelves (4), back panel (1), doors (int(W/450))
        n_doors = max(2, int(round(W / 450.0)))
        door_w = round((W - 4.0 * n_doors) / n_doors, 1)
        part_defs = [
            ("Hông tủ đứng", 2, D, H, t),
            ("Đáy, nóc & đợt ngang", 4, W - 2 * t, D - 20.0, t),
            ("Hậu tủ chống ẩm", 1, W - 10.0, H - 10.0, 9.0),
            ("Cánh tủ mở bản lề giảm chấn", n_doors, door_w, min(800.0, H * 0.42), t),
        ]
        for pname, qty, pw, ph, pt in part_defs:
            panels.append({
                "fixture_id": fx["id"],
                "sku": sku,
                "part_name": pname,
                "qty": qty,
                "width_mm": round(pw, 1),
                "length_mm": round(ph, 1),
                "thickness_mm": pt,
                "area_m2": round((pw * ph * qty) * 1e-6, 3),
            })
            total_edge_band_m += (2.0 * (pw + ph) * qty) / 1000.0
        total_hinges += n_doors * 2

    area_18_mm2 = sum(p["width_mm"] * p["length_mm"] * p["qty"] for p in panels if p["thickness_mm"] >= 15.0)
    area_9_mm2 = sum(p["width_mm"] * p["length_mm"] * p["qty"] for p in panels if p["thickness_mm"] < 15.0)
    # Nesting yield ~ 82% on 1220x2440mm commercial sheets
    sheets_18 = int(math.ceil((area_18_mm2 / 0.82) / board_area_mm2)) if area_18_mm2 > 0 else 0
    sheets_9 = int(math.ceil((area_9_mm2 / 0.85) / board_area_mm2)) if area_9_mm2 > 0 else 0

    return {
        "sheet_standard_mm": [1220, 2440],
        "panels_count": sum(p["qty"] for p in panels),
        "sheets_18mm_to_purchase": sheets_18,
        "sheets_9mm_back_to_purchase": sheets_9,
        "edge_banding_pvc_m": round(total_edge_band_m * 1.08, 1),
        "soft_close_hinges_pc": total_hinges,
        "panels": panels,
    }


def apply_material_tier(spec: dict, tier: str, company_dir: str = None) -> dict:
    """Create a validated proposal `DesignSpec` for `economy`, `standard`, or `premium` finish tier."""
    if tier not in MATERIAL_TIER_PROFILES:
        raise ValueError(f"Unknown material tier {tier!r}; choose economy, standard, or premium")
    prof = MATERIAL_TIER_PROFILES[tier]
    cat = load_catalog(company_dir)["items"]
    out = copy.deepcopy(spec)
    out["material_tier"] = tier
    for fx in out.get("fixtures") or []:
        new_sku = prof["sku_swaps"].get(fx["sku"])
        if new_sku and new_sku in cat:
            old_ri = cat.get(fx["sku"], {}).get("rough_in_mm")
            new_ri = cat[new_sku].get("rough_in_mm")
            if old_ri and new_ri and old_ri != new_ri:
                raise ValueError(f"Incompatible rough_in_mm swap {fx['sku']} ({old_ri}) -> {new_sku} ({new_ri})")
            fx["sku"] = new_sku
    return propagate_spec(out)


def compare_material_tiers(est_base: dict) -> list:
    """Compare total priced cost across `Economy / Standard / Premium` without altering structural concrete/masonry shell."""
    base_boq = est_base.get("boq_lines") or []
    structural_wbs = {"01_FOUNDATION_AND_REBAR_GATE", "02_STRUCTURE"}
    results = []
    std_total = sum(
        int(ln["base_line_total_vnd"] if ln.get("base_line_total_vnd") is not None else ln["line_total_vnd"])
        for ln in base_boq
        if (ln.get("base_line_total_vnd") if ln.get("base_line_total_vnd") is not None else ln["line_total_vnd"]) is not None
    )

    for t_key in ("economy", "standard", "premium"):
        prof = MATERIAL_TIER_PROFILES[t_key]
        tot = Decimal("0")
        for ln in base_boq:
            raw_v = ln["base_line_total_vnd"] if ln.get("base_line_total_vnd") is not None else ln["line_total_vnd"]
            if raw_v is None:
                continue
            v = Decimal(str(raw_v))
            if ln["wbs"] in structural_wbs:
                tot += v  # NEVER scale or weaken structural concrete/formwork/rebar!
            elif ln["wbs"] in ("05_DOORS_FACADE", "06_SANITARY_MEP_KITCHEN", "07_LOOSE_INTERIOR"):
                tot += (v * Decimal(str(prof["sku_multiplier"]))).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
            else:
                tot += (v * Decimal(str(prof["finish_rate_multiplier"]))).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
        t_int = int(tot)
        results.append({
            "tier": t_key,
            "label": prof["label"],
            "warranty_months": prof["warranty_months"],
            "known_subtotal_vnd": t_int,
            "delta_vs_standard_vnd": t_int - std_total,
            "missing_gates_preserved": len(est_base["mode_2_detailed_boq_summary"]["missing_or_unapproved_items"]),
            "note": prof["note"],
        })
    return results

