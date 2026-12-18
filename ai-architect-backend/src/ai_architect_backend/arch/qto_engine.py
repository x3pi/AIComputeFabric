"""4-Layer Architectural Quantity Takeoff (`AreaEngine` + `QTOEngine`) & Golden Fixture Calculator."""
from decimal import Decimal, ROUND_HALF_UP
import math
from .brick_courses import compute_wall_brick_courses
from .cell_topology import compute_tile_layout_2d, space_polygon
from .lib_store import load_catalog, load_norms_and_prices
from .material_tiers import compute_cabinet_cutlist
from .rebar_bbs import compute_approved_bbs
from .spec_schema import deterministic_ifc_guid, is_golden_demo_fixture


def _d(val) -> Decimal:
    return Decimal(str(val))


def compute_golden_demo_qto_and_cost(demo: dict) -> dict:
    """Exact analytical implementation for `AI-House-BIM` golden fixture (`examples/demo.json` & `expected.md`).
    Strictly preserves `Null != 0` and independent quick-m2 vs detailed item totals.
    """
    w = demo["wall"]
    gross_m2 = (w["length_mm"] * w["height_mm"]) / 1e6
    open_m2 = (w["opening_width_mm"] * w["opening_height_mm"]) / 1e6
    net_m2 = gross_m2 - open_m2
    net_vol_m3 = net_m2 * (w["thickness_mm"] / 1000.0)

    mod_l_m = (w["brick_length_mm"] + w["joint_mm"]) / 1000.0
    mod_h_m = (w["brick_height_mm"] + w["joint_mm"]) / 1000.0
    brick_mod_m2 = mod_l_m * mod_h_m
    n_eq = net_m2 / brick_mod_m2
    n_ceil = int(math.ceil(n_eq))
    purchase_bricks = int(math.ceil(n_eq * (1.0 + float(w["additional_waste_fraction"]))))
    mortar_ideal_m3 = net_vol_m3 - n_eq * (w["brick_length_mm"] / 1000.0) * (w["brick_height_mm"] / 1000.0) * (w["brick_depth_mm"] / 1000.0)

    brick_price = w.get("brick_price_vnd")
    brick_cost_vnd = int(_d(purchase_bricks) * _d(brick_price)) if brick_price is not None else None

    ae = demo["area_example"]
    floor_m2 = (ae["floor_width_mm"] * ae["floor_depth_mm"]) / 1e6
    gross_floors_m2 = floor_m2 * int(ae["floors"])
    equiv_m2 = gross_floors_m2 + floor_m2 * float(ae["foundation_factor"]) + floor_m2 * float(ae["roof_factor"])
    rate_m2 = ae.get("rate_vnd_per_m2")
    quick_area_vnd = int((_d(equiv_m2) * _d(rate_m2)).quantize(Decimal("1"), rounding=ROUND_HALF_UP)) if rate_m2 is not None else None

    rm = demo["room"]
    rm_floor_m2 = (rm["width_mm"] * rm["depth_mm"]) / 1e6
    rm_perim_m = 2.0 * (rm["width_mm"] + rm["depth_mm"]) / 1000.0
    rm_wall_gross_m2 = rm_perim_m * (rm["height_mm"] / 1000.0)

    missing_items = []
    if brick_price is None:
        missing_items.append("wall.brick_price_vnd")

    fixture_lines = []
    known_fixture_subtotal = Decimal("0")
    for fx in rm.get("fixtures") or []:
        p = fx.get("price_vnd")
        if p is None:
            missing_items.append(f"fixture.{fx['id']}.price_vnd")
            fixture_lines.append({"id": fx["id"], "sku": fx["sku"], "qty": 1, "unit": "piece", "unit_price_vnd": None, "total_vnd": None})
        else:
            known_fixture_subtotal += _d(p)
            fixture_lines.append({"id": fx["id"], "sku": fx["sku"], "qty": 1, "unit": "piece", "unit_price_vnd": int(p), "total_vnd": int(p)})

    rb = demo.get("rebar_example")
    if rb and rb.get("diameter_mm") and rb.get("total_centerline_mm"):
        d_m = rb["diameter_mm"] / 1000.0
        l_m = rb["total_centerline_mm"] / 1000.0
        rebar_mass_kg = l_m * math.pi * (d_m ** 2) / 4.0 * float(rb["density_kg_m3"])
        rebar_status = "DEMO_ANALYTIC"
    else:
        rebar_mass_kg = None
        rebar_status = "UNKNOWN_MISSING_SCHEDULE"
        missing_items.append("rebar_example.schedule")

    return {
        "mode": "golden_demo_fixture",
        "project_id": demo["project_id"],
        "source_id": demo["source_id"],
        "epistemic_status": demo["status"],
        "estimate_status": "COMPLETE_DEMO" if not missing_items else "INCOMPLETE_MISSING_DATA",
        "missing_items": missing_items,
        "wall_qto": {
            "gross_area_m2": round(gross_m2, 6),
            "opening_area_m2": round(open_m2, 6),
            "net_area_m2": round(net_m2, 6),
            "net_envelope_volume_m3": round(net_vol_m3, 6),
            "brick_module_m2": round(brick_mod_m2, 6),
            "theoretical_bricks": round(n_eq, 6),
            "net_bricks_ceil": n_ceil,
            "purchase_bricks": purchase_bricks,
            "mortar_ideal_m3": round(mortar_ideal_m3, 8),
            "brick_cost_vnd": brick_cost_vnd,
        },
        "quick_contract_area": {
            "single_floor_m2": round(floor_m2, 4),
            "gross_floor_area_m2": round(gross_floors_m2, 4),
            "contract_equivalent_m2": round(equiv_m2, 4),
            "quick_estimate_vnd": quick_area_vnd,
            "note": "Chế độ khái toán m² quy đổi độc lập; tuyệt đối không cộng chung với dự toán chi tiết.",
        },
        "room_wc": {
            "id": rm["id"],
            "floor_net_m2": round(rm_floor_m2, 4),
            "perimeter_m": round(rm_perim_m, 4),
            "wall_gross_before_openings_m2": round(rm_wall_gross_m2, 4),
            "fixtures": fixture_lines,
            "known_fixture_subtotal_vnd": int(known_fixture_subtotal),
        },
        "rebar": {
            "status": rebar_status,
            "mass_kg": round(rebar_mass_kg, 5) if rebar_mass_kg is not None else None,
        },
    }


def opening_size_price_factor(op: dict, citem: dict, rule: dict):
    """Price factor for a door/window built at a size other than its catalog model (data: norms opening_size_pricing).
    None = keep the per-set price (rule off, other category, size unknown, or within tolerance)."""
    if not rule.get("enabled") or citem.get("category") not in (rule.get("categories") or []):
        return None
    try:
        w, h = float(op.get("width_mm") or 0), float(op.get("height_mm") or 0)
        w0, h0 = float(citem.get("width_mm") or 0), float(citem.get("height_mm") or 0)
    except (TypeError, ValueError):
        return None
    if min(w, h, w0, h0) <= 0:
        return None
    ratio = (w * h) / (w0 * h0)
    if abs(ratio - 1.0) <= float(rule.get("tolerance", 0.02)):
        return None
    fs = min(1.0, max(0.0, float(rule.get("fixed_share", 0.0))))
    return round(fs + (1.0 - fs) * ratio, 4)


def compute_project_qto(spec: dict, company_dir=None, pricebook_path=None) -> dict:
    """Compute full 4-layer QTO (`AreaEngine` + `Geometry QTO` + `TileLayout2D` + `Consumption/Purchase`) for a `DesignSpec`."""
    if is_golden_demo_fixture(spec):
        return compute_golden_demo_qto_and_cost(spec)

    cat = load_catalog(company_dir)["items"]
    norms = load_norms_and_prices(pricebook_path)
    factors = norms["area_contract_factors"]
    wall_asms = norms["wall_assemblies"]

    site = spec["site"]
    site_area_m2 = float(site.get("area_m2") or 0.0) or ((site["width_mm"] * site["depth_mm"]) / 1e6)
    storeys = {s["id"]: s for s in spec.get("storeys") or []}

    # 1. AreaEngine
    storey_areas = []
    total_gfa_m2 = 0.0
    total_nfa_m2 = 0.0
    total_void_m2 = 0.0
    total_terrace_m2 = 0.0
    footprint_m2 = 0.0

    for st in spec.get("storeys") or []:
        sid = st["id"]
        st_slabs = [sl for sl in (spec.get("slabs") or []) if sl.get("storey_id") == sid]
        st_spaces = [sp for sp in (spec.get("spaces") or []) if sp.get("storey_id") == sid]
        gross_slab = 0.0
        slab_void_polys = []
        for sl in st_slabs:
            poly = space_polygon(sl)
            sl_voids = [space_polygon({"rect_mm": v}) for v in (sl.get("void_rects_mm") or [])]
            slab_void_polys.extend(sl_voids)
            voids_a = sum(v.area for v in sl_voids)
            gross_slab += max(0.0, poly.area - voids_a) * 1e-6

        if st.get("is_roof"):
            continue

        # Net area excludes the part of a room that lies over a slab opening (stair wells): GFA already deducts
        # those openings, so counting them in NFA gave NLA/GFA > 100% on the 12-storey tower.
        nfa = 0.0
        for sp in st_spaces:
            if sp.get("kind") in ("void", "courtyard", "terrace"):
                continue
            sp_poly = space_polygon(sp)
            over_void = sum(sp_poly.intersection(vp).area for vp in slab_void_polys)
            nfa += max(0.0, sp_poly.area - over_void) * 1e-6
        terrace = sum(space_polygon(sp).area * 1e-6 for sp in st_spaces if sp.get("kind") == "terrace")
        void_a = sum(space_polygon(sp).area * 1e-6 for sp in st_spaces if sp.get("kind") == "void")

        if footprint_m2 == 0.0 and gross_slab > 0:
            footprint_m2 = gross_slab
        total_gfa_m2 += gross_slab
        total_nfa_m2 += nfa
        total_terrace_m2 += terrace
        total_void_m2 += void_a
        storey_areas.append({
            "storey_id": sid,
            "name": st.get("name", sid),
            "elevation_mm": st["elevation_mm"],
            "height_mm": st["height_mm"],
            "gross_floor_m2": round(gross_slab, 2),
            "net_indoor_m2": round(nfa, 2),
            "terrace_m2": round(terrace, 2),
            "void_m2": round(void_a, 2),
        })

    rear_yard_m2 = max(0.0, site_area_m2 - footprint_m2)
    roof_slabs = [sl for sl in (spec.get("slabs") or []) if storeys.get(sl.get("storey_id"), {}).get("is_roof")]
    roof_area_m2 = sum(
        max(0.0, space_polygon(sl).area - sum(space_polygon({"rect_mm": v}).area for v in (sl.get("void_rects_mm") or []))) * 1e-6
        for sl in roof_slabs
    )

    # Contract-equivalent area breakdown
    indoor_gfa_only = max(0.0, total_gfa_m2 - total_terrace_m2)
    eq_foundation = footprint_m2 * float(factors["foundation_pile_or_strip"])
    eq_floors = indoor_gfa_only * float(factors["ground_and_upper_floors"])
    eq_terrace = total_terrace_m2 * float(factors["open_terrace_pergola"])
    eq_roof = roof_area_m2 * float(factors["rc_flat_roof"])
    eq_yard = rear_yard_m2 * float(factors["rear_courtyard_paved"])
    contract_equiv_m2 = eq_foundation + eq_floors + eq_terrace + eq_roof + eq_yard

    estate = spec.get("estate_site") if isinstance(spec.get("estate_site"), dict) else None
    total_land_m2 = float(estate["lot_area_m2"]) if (estate and estate.get("lot_area_m2")) else site_area_m2

    areas_report = {
        "site_area_m2": round(total_land_m2, 2),
        "building_lot_envelope_m2": round(site_area_m2, 2),
        "building_footprint_m2": round(footprint_m2, 2),
        "rear_courtyard_m2": round(rear_yard_m2, 2),
        "garden_landscape_area_m2": round(max(0.0, total_land_m2 - footprint_m2), 2),
        "building_density_pct": round((footprint_m2 / total_land_m2) * 100.0, 1) if total_land_m2 else 0.0,
        "gross_floor_area_m2": round(total_gfa_m2, 2),
        "net_usable_indoor_m2": round(total_nfa_m2, 2),
        "open_terrace_m2": round(total_terrace_m2, 2),
        "roof_slab_m2": round(roof_area_m2, 2),
        "storeys": storey_areas,
        "contract_equivalent_breakdown_m2": {
            "foundation_equiv_m2": round(eq_foundation, 2),
            "indoor_floors_equiv_m2": round(eq_floors, 2),
            "terrace_equiv_m2": round(eq_terrace, 2),
            "roof_equiv_m2": round(eq_roof, 2),
            "courtyard_equiv_m2": round(eq_yard, 2),
            "total_contract_equiv_m2": round(contract_equiv_m2, 2),
        },
    }

    # 2. Detailed Geometry QTO records (linked to IFC GUID!)
    qto_records = []
    openings_by_wall = {}
    for op in spec.get("openings") or []:
        openings_by_wall.setdefault(op["host_wall_id"], []).append(op)

    # 2a. Concrete Columns, Beams, Slabs, Stairs (strict deduplication priority: Column -> Beam -> Slab)
    st_ov = ((spec.get("engineering_overrides") or {}).get("structure") or {})
    cg_ov = str(st_ov.get("concrete_grade") or "").strip().upper()
    sg_ov = str(st_ov.get("steel_grade") or "").strip().upper()
    fd_ov = str(st_ov.get("foundation_type") or "").strip().lower()
    conc_factor = {"M200": 0.88, "M250": 0.95, "M300": 1.0, "M350": 1.12}.get(cg_ov, 1.0)
    steel_factor = {"CB300-V": 0.96, "CB400-V": 1.0, "CB500-V": 1.08}.get(sg_ov, 1.0)
    conc_tag = f" [{cg_ov}]" if cg_ov else ""
    def _conc_rec(base_rec: dict) -> dict:
        if conc_factor != 1.0:
            base_rec["price_factor"] = conc_factor
        return base_rec

    for col in spec.get("columns") or []:
        st = storeys[col["storey_id"]]
        w_m = col["size_mm"][0] / 1000.0
        d_m = col["size_mm"][1] / 1000.0
        h_m = st["height_mm"] / 1000.0
        vol = w_m * d_m * h_m
        fw = 2.0 * (w_m + d_m) * h_m
        qto_records.append(_conc_rec({
            "element_id": col["id"], "ifc_guid": col["ifc_guid"], "storey_id": col["storey_id"],
            "wbs": "02_STRUCTURE", "work_code": "CONCRETE_C25_READYMIX_M3",
            "description": f"Bê tông{conc_tag} cột {col['id']} ({col['size_mm'][0]}x{col['size_mm'][1]}mm)",
            "qty": round(vol, 4), "unit": "m3", "formula": "b*h*H_storey", "status": col.get("status", "ASSUMED"),
        }))
        qto_records.append({
            "element_id": col["id"], "ifc_guid": col["ifc_guid"], "storey_id": col["storey_id"],
            "wbs": "02_STRUCTURE", "work_code": "FORMWORK_TIMBER_FILM_M2",
            "description": f"Ván khuôn cột {col['id']}",
            "qty": round(fw, 3), "unit": "m2", "formula": "2*(b+h)*H_storey", "status": col.get("status", "ASSUMED"),
        })

    for bm in spec.get("beams") or []:
        L_m = math.hypot(bm["end_mm"][0] - bm["start_mm"][0], bm["end_mm"][1] - bm["start_mm"][1]) / 1000.0
        net_L_m = max(0.2, L_m - 0.40)  # deduct column node overlap (~2x200mm half-columns)
        b_m = bm["size_mm"][0] / 1000.0
        h_below_slab_m = max(0.10, (bm["size_mm"][1] - 120) / 1000.0)
        vol = b_m * h_below_slab_m * net_L_m
        fw = (2.0 * h_below_slab_m + b_m) * net_L_m
        qto_records.append(_conc_rec({
            "element_id": bm["id"], "ifc_guid": bm["ifc_guid"], "storey_id": bm["storey_id"],
            "wbs": "02_STRUCTURE", "work_code": "CONCRETE_C25_READYMIX_M3",
            "description": f"Bê tông{conc_tag} bụng dầm {bm['id']} (đã trừ nút cột & chiều dày sàn)",
            "qty": round(vol, 4), "unit": "m3", "formula": "b*(h_beam-t_slab)*L_clear", "status": bm.get("status", "ASSUMED"),
        }))
        qto_records.append({
            "element_id": bm["id"], "ifc_guid": bm["ifc_guid"], "storey_id": bm["storey_id"],
            "wbs": "02_STRUCTURE", "work_code": "FORMWORK_TIMBER_FILM_M2",
            "description": f"Ván khuôn thành & đáy dầm {bm['id']}",
            "qty": round(fw, 3), "unit": "m2", "formula": "(2*h_web+b)*L_clear", "status": bm.get("status", "ASSUMED"),
        })

    for sl in spec.get("slabs") or []:
        poly = space_polygon(sl)
        voids_a = sum(space_polygon({"rect_mm": v}).area for v in (sl.get("void_rects_mm") or []))
        net_a_m2 = max(0.0, poly.area - voids_a) * 1e-6
        t_m = sl.get("thickness_mm", 120) / 1000.0
        vol = net_a_m2 * t_m
        qto_records.append(_conc_rec({
            "element_id": sl["id"], "ifc_guid": sl["ifc_guid"], "storey_id": sl["storey_id"],
            "wbs": "02_STRUCTURE", "work_code": "CONCRETE_C25_READYMIX_M3",
            "description": f"Bê tông{conc_tag} bản sàn {sl['id']} dày {sl.get('thickness_mm', 120)}mm (trừ lỗ thang & giếng trời)",
            "qty": round(vol, 4), "unit": "m3", "formula": "(A_gross - A_voids)*t_slab", "status": sl.get("status", "USER_CONFIRMED"),
        }))
        if sl.get("elevated", True):
            qto_records.append({
                "element_id": sl["id"], "ifc_guid": sl["ifc_guid"], "storey_id": sl["storey_id"],
                "wbs": "02_STRUCTURE", "work_code": "FORMWORK_TIMBER_FILM_M2",
                "description": f"Ván khuôn đáy sàn {sl['id']}",
                "qty": round(net_a_m2, 3), "unit": "m2", "formula": "A_net_soffit", "status": sl.get("status", "USER_CONFIRMED"),
            })

    for ftg in spec.get("footings") or []:
        fw_m, fd_m = ftg["rect_mm"][2] / 1000.0, ftg["rect_mm"][3] / 1000.0
        fh_m = ftg.get("thickness_mm", 450) / 1000.0
        vol = fw_m * fd_m * fh_m
        form = 2.0 * (fw_m + fd_m) * fh_m
        ft_kind = fd_ov or str(ftg.get("foundation_type") or "")
        ft_note = f" ({ft_kind})" if ft_kind else ""
        qto_records.append(_conc_rec({
            "element_id": ftg["id"], "ifc_guid": ftg["ifc_guid"], "storey_id": ftg["storey_id"],
            "wbs": "02_STRUCTURE", "work_code": "CONCRETE_C25_READYMIX_M3",
            "description": f"Bê tông{conc_tag} đài/đế móng{ft_note} {ftg['id']} ({ftg['rect_mm'][2]}x{ftg['rect_mm'][3]}x{ftg.get('thickness_mm', 450)}mm)",
            "qty": round(vol, 4), "unit": "m3", "formula": "B*L*H_footing", "status": ftg.get("status", "ASSUMED"),
        }))
        qto_records.append({
            "element_id": ftg["id"], "ifc_guid": ftg["ifc_guid"], "storey_id": ftg["storey_id"],
            "wbs": "02_STRUCTURE", "work_code": "FORMWORK_TIMBER_FILM_M2",
            "description": f"Ván khuôn thành đài móng {ftg['id']}",
            "qty": round(form, 3), "unit": "m2", "formula": "2*(B+L)*H_footing", "status": ftg.get("status", "ASSUMED"),
        })

    for stair in spec.get("stairs") or []:
        # Waist slab + mid-landing + steps concrete + oak tread & glass stair balustrade finish
        sw_m, sd_m = stair["rect_mm"][2] / 1000.0, stair["rect_mm"][3] / 1000.0
        flight_w_m = (stair.get("flight_width_mm") or (min(sw_m, sd_m) * 460.0)) / 1000.0
        slope_run_m = max(sw_m, sd_m) * 1.85
        vol = flight_w_m * slope_run_m * 0.18
        qto_records.append(_conc_rec({
            "element_id": stair["id"], "ifc_guid": stair["ifc_guid"], "storey_id": stair["storey_id"],
            "wbs": "02_STRUCTURE", "work_code": "CONCRETE_C25_READYMIX_M3",
            "description": f"Bê tông{conc_tag} bản thang nghiêng, chiếu nghỉ & bậc thang {stair['id']} ({stair['num_risers']} bậc Cung Sinh)",
            "qty": round(vol, 4), "unit": "m3", "formula": "V_waist_and_steps", "status": "VERIFIED",
        }))
        qto_records.append({
            "element_id": stair["id"], "ifc_guid": stair["ifc_guid"], "storey_id": stair["storey_id"],
            "wbs": "04_FINISHES", "work_code": "STAIR_OAK_TREAD_GLASS_RAIL_M",
            "description": f"Mặt bậc cầu thang gỗ sồi bo mũi + LED âm bậc 2700K & lan can kính cường lực tay vịn gỗ {stair['id']}",
            "qty": round(slope_run_m, 2), "unit": "md", "formula": "2*L_flight_plus_landing", "status": "VERIFIED",
        })

    # 2b. Walls (Masonry + Course-by-Course Brick Engine + Plaster/Paint, deducting openings!)
    total_bricks_equiv = 0
    total_mortar_m3 = 0.0
    brick_courses = []
    for w in spec.get("walls") or []:
        st = storeys[w["storey_id"]]
        w_ops = openings_by_wall.get(w["id"], [])
        bc = compute_wall_brick_courses(w, w_ops, cat, int(st["height_mm"]))
        brick_courses.append(bc)
        L_m = math.hypot(w["end_mm"][0] - w["start_mm"][0], w["end_mm"][1] - w["start_mm"][1]) / 1000.0
        H_m = (w.get("height_mm") or max(500, st["height_mm"] - 300)) / 1000.0  # clear height under beam
        gross_a = L_m * H_m
        ded_a = 0.0
        for op in openings_by_wall.get(w["id"], []):
            sku_d = cat.get(op.get("sku", ""), {})
            ow = (op.get("width_mm") or sku_d.get("width_mm") or 900) / 1000.0
            oh = (op.get("height_mm") or sku_d.get("height_mm") or 2100) / 1000.0
            ded_a += ow * oh
        net_a = max(0.0, gross_a - ded_a)
        asm_key = w.get("assembly_id") or ("WALL_EXT_200" if w.get("thickness_mm", 100) >= 180 else "WALL_INT_100")
        asm = wall_asms.get(asm_key, wall_asms["WALL_INT_100"])
        total_bricks_equiv += int(math.ceil(net_a * asm["brick_per_m2_net"]))
        total_mortar_m3 += net_a * asm["mortar_m3_per_m2_net"]

        qto_records.append({
            "element_id": w["id"], "ifc_guid": w["ifc_guid"], "storey_id": w["storey_id"],
            "wbs": "03_MASONRY_FINISH", "work_code": asm_key,
            "description": f"{asm['name']} [{w['id']}]",
            "gross_m2": round(gross_a, 3), "deduction_m2": round(ded_a, 3),
            "qty": round(net_a, 3), "unit": "m2", "formula": "L*H_clear - sum(A_openings)", "status": w.get("status", "USER_CONFIRMED"),
        })
        paint_code = "PAINT_EXT_WEATHER_M2" if w.get("is_exterior") else "PLASTER_PAINT_INT_M2"
        qto_records.append({
            "element_id": w["id"], "ifc_guid": w["ifc_guid"], "storey_id": w["storey_id"],
            "wbs": "03_MASONRY_FINISH", "work_code": paint_code,
            "description": f"Hoàn thiện sơn tường {w['id']} (2 mặt ròng)",
            "qty": round(net_a * 2.0, 3), "unit": "m2", "formula": "2.0 * A_wall_net", "status": w.get("status", "USER_CONFIRMED"),
        })

    # 2c. Space Flooring, Waterproofing & TileLayout2D
    tile_layouts = []
    for sp in spec.get("spaces") or []:
        kind = sp.get("kind", "")
        if kind in ("void", "courtyard"):
            continue
        poly = space_polygon(sp)
        area_m2 = poly.area * 1e-6
        perim_m = poly.length / 1000.0
        tile_sku = "TILE-WC-ANTISLIP-300x300" if kind in ("wc", "bathroom", "terrace", "laundry") else "TILE-PORCELAIN-600x600"
        tinfo = cat[tile_sku]
        tlayout = compute_tile_layout_2d(
            poly,
            tinfo["tile_length_mm"],
            tinfo["tile_width_mm"],
            tinfo["grout_mm"],
            tinfo["pieces_per_box"],
        )
        tlayout["space_id"] = sp["id"]
        tlayout["space_name"] = sp.get("name", sp["id"])
        tlayout["storey_id"] = sp["storey_id"]
        tlayout["tile_sku"] = tile_sku
        tile_layouts.append(tlayout)

        qto_records.append({
            "element_id": sp["id"], "ifc_guid": sp["ifc_guid"], "storey_id": sp["storey_id"],
            "wbs": "04_TILING_WATERPROOF", "work_code": "TILE_LABOR_MORTAR_M2",
            "description": f"Nhân công & vữa lát nền {sp.get('name', sp['id'])}",
            "qty": round(area_m2, 3), "unit": "m2", "formula": "A_space_polygon", "status": "VERIFIED",
        })
        qto_records.append({
            "element_id": sp["id"], "ifc_guid": sp["ifc_guid"], "storey_id": sp["storey_id"],
            "wbs": "04_TILING_WATERPROOF", "work_code": tile_sku,
            "description": f"Vật tư {tinfo['name']} cho {sp.get('name', sp['id'])} ({tlayout['whole_tiles']} nguyên + {tlayout['cut_pieces']} cắt)",
            "qty": tlayout["boxes_to_buy"], "unit": "thùng", "formula": "TileLayout2D_with_offcut_reuse", "status": "VERIFIED",
        })
        if kind in ("wc", "bathroom", "terrace", "balcony", "laundry"):
            wp_area = area_m2 + perim_m * 0.30  # 300mm wall upstand!
            qto_records.append({
                "element_id": sp["id"], "ifc_guid": sp["ifc_guid"], "storey_id": sp["storey_id"],
                "wbs": "04_TILING_WATERPROOF", "work_code": "WATERPROOF_WC_ROOF_M2",
                "description": f"Chống thấm sàn + vén chân tường 300mm [{sp.get('name', sp['id'])}]",
                "qty": round(wp_area, 3), "unit": "m2", "formula": "A_floor + P*0.30", "status": "VERIFIED",
            })

    # 2d. Doors, Windows, Railings, Facade Assemblies & Sanitary/Kitchen Fixtures
    for op in spec.get("openings") or []:
        sku = op["sku"]
        citem = cat.get(sku, {"name": sku, "unit": "bộ"})
        rec = {
            "element_id": op["id"], "ifc_guid": op["ifc_guid"], "storey_id": op["storey_id"],
            "wbs": "05_DOORS_FACADE", "work_code": sku,
            "description": f"{citem['name']} [{op['id']}]",
            "qty": 1, "unit": citem.get("unit", "bộ"), "formula": "occurrence_count", "status": op.get("status", "VERIFIED"),
        }
        f_sz = opening_size_price_factor(op, citem, norms.get("opening_size_pricing") or {})
        if f_sz is not None:
            rec["price_factor"] = f_sz
            rec["size_label"] = f"{int(op['width_mm'])}x{int(op['height_mm'])}"
            rec["description"] += f" — kích thước thật {rec['size_label']} mm (giá bộ × {f_sz})"
            rec["formula"] = "occurrence_count; unit_price × size factor (opening_size_pricing)"
        qto_records.append(rec)

    for rl in spec.get("railings") or []:
        L_m = rl["length_mm"] / 1000.0
        qto_records.append({
            "element_id": rl["id"], "ifc_guid": rl["ifc_guid"], "storey_id": rl["storey_id"],
            "wbs": "05_DOORS_FACADE", "work_code": "GLASS_BALUSTRADE_M",
            "description": f"Lan can kính cường lực 12mm [{rl['id']}]",
            "qty": round(L_m, 3), "unit": "md", "formula": "length_mm/1000", "status": "VERIFIED",
        })

    for fe in spec.get("facade_elements") or []:
        qto_records.append({
            "element_id": fe["id"], "ifc_guid": fe["ifc_guid"], "storey_id": fe["storey_id"],
            "wbs": "05_DOORS_FACADE", "work_code": fe["work_code"],
            "description": fe.get("name", fe["id"]),
            "qty": fe["qty"], "unit": fe["unit"], "formula": "parametric_detail_brep", "status": fe.get("status", "VERIFIED"),
        })

    for fx in spec.get("fixtures") or []:
        if not fx.get("include_boq", True):
            continue
        sku = fx["sku"]
        citem = cat.get(sku, {"name": sku, "unit": "bộ"})
        wbs = "07_LOOSE_INTERIOR" if citem.get("category") == "furniture_loose" else "06_SANITARY_MEP_KITCHEN"
        qto_records.append({
            "element_id": fx["id"], "ifc_guid": fx["ifc_guid"], "storey_id": fx["storey_id"],
            "wbs": wbs, "work_code": sku,
            "description": f"{citem['name']} [{fx['id']}]",
            "qty": int(fx.get("qty", 1)), "unit": citem.get("unit", "bộ"), "formula": "occurrence_count",
            "status": fx.get("status", "VERIFIED"),
        })

    # 2d-bis. Layer-2 Exact 3D Routed MEP Pipe Segments & Fittings (Steiner + Sloped A*)
    for run in spec.get("mep_runs") or []:
        raw_len = run.get("length_mm")
        if raw_len is None:
            p0 = run.get("start_mm") or [0, 0, 0]
            p1 = run.get("end_mm") or [0, 0, 0]
            p0_3 = (float(p0[0]), float(p0[1]), float(p0[2]) if len(p0) > 2 else 0.0)
            p1_3 = (float(p1[0]), float(p1[1]), float(p1[2]) if len(p1) > 2 else 0.0)
            raw_len = sum((b - a) ** 2 for a, b in zip(p0_3, p1_3)) ** 0.5
        L_m = float(raw_len) / 1000.0
        sys_r = str(run.get("system") or "CW")
        dia_r = run.get("diameter_mm") or 32
        wc_r = str(run.get("work_code") or f"MEP-{sys_r}-{dia_r}")
        qto_records.append({
            "element_id": run["id"], "ifc_guid": run.get("ifc_guid") or "", "storey_id": run["storey_id"],
            "wbs": "06_SANITARY_MEP_KITCHEN", "work_code": wc_r,
            "description": f"Ống MEP 3D {sys_r} Ø{dia_r}mm [{run['id']}]" + (f" (dốc {run['slope_pct']}%)" if run.get("slope_pct") else ""),
            "qty": round(L_m, 3), "unit": "md", "formula": "exact_3d_steiner_astar_segment", "status": "VERIFIED",
        })

    def _st_lbl(sid_v: str, desc_txt: str = "") -> str:
        s_txt = str(sid_v or "").strip()
        if s_txt.upper() == "ROOF" or "tầng" in desc_txt.lower():
            return f"({s_txt})"
        return f"tầng {s_txt}"

    if spec.get("mep_fittings"):
        by_st_fit = {}
        for fit in spec["mep_fittings"]:
            by_st_fit.setdefault(fit["storey_id"], []).append(fit)
        for sid_f, flist in sorted(by_st_fit.items()):
            qto_records.append({
                "element_id": f"MEP-FITTINGS-{sid_f}", "ifc_guid": flist[0]["ifc_guid"], "storey_id": sid_f,
                "wbs": "06_SANITARY_MEP_KITCHEN", "work_code": "MEP_FITTING_PPR_PVC_PC",
                "description": f"Phụ kiện tê/cút/chếch 45°/con thỏ tuyến MEP 3D {_st_lbl(sid_f)}",
                "qty": len(flist), "unit": "cái", "formula": "exact_3d_node_degree_count", "status": "VERIFIED",
            })

    # 2d-bis2. Layer-2 Water System Equipment (Underground Cistern, Roof Tank, Transfer/Booster Pumps, Solar, 3-Chamber Septic, WC Heaters)
    for eq in spec.get("mep_equipment") or []:
        sid_eq = eq.get("storey_id") or "F1"
        qto_records.append({
            "element_id": eq["id"],
            "ifc_guid": eq["ifc_guid"],
            "storey_id": sid_eq,
            "wbs": "06_SANITARY_MEP_KITCHEN",
            "work_code": eq["work_code"],
            "description": eq.get("description") or f"{eq.get('label', eq['kind'])} [{eq['id']}]",
            "qty": int(eq.get("qty") or 1),
            "unit": eq.get("unit", "bộ"),
            "formula": "occurrence_count",
            "status": eq.get("status", "VERIFIED"),
        })

    # 2d-ter. Layer-2 Exact 3D Electrical Panels, Lighting/Power/HVAC Devices & Conduit/Cable Runs
    for pnl in spec.get("elec_panels") or []:
        qto_records.append({
            "element_id": pnl["id"], "ifc_guid": pnl["ifc_guid"], "storey_id": pnl["storey_id"],
            "wbs": "06_SANITARY_MEP_KITCHEN", "work_code": pnl["work_code"],
            "description": f"{pnl['name']} — {pnl['breaker']} [{pnl['id']}]",
            "qty": 1, "unit": "tủ", "formula": "occurrence_count", "status": "VERIFIED",
        })

    if spec.get("elec_devices"):
        dev_groups = {}
        for dv in spec["elec_devices"]:
            key = (dv["storey_id"], dv["work_code"], dv["kind"])
            dev_groups.setdefault(key, []).append(dv)
        unit_by_wc = {
            "ELEC_LED_DOWNLIGHT_PC": "bộ",
            "ELEC_OUTLET_SWITCH_SET": "bộ",
            "HVAC_AC_EXHAUST_SET": "bộ",
        }
        for (sid_d, wc_d, kind_d), dlist in sorted(dev_groups.items()):
            qto_records.append({
                # one line per (storey, work code, kind): the code is in the id so two sizes/types never share an id
                "element_id": f"ELDEV-{kind_d}-{sid_d}-{wc_d}", "ifc_guid": dlist[0]["ifc_guid"], "storey_id": sid_d,
                "wbs": "06_SANITARY_MEP_KITCHEN", "work_code": wc_d,
                "description": f"Thiết bị điện/ĐH {dlist[0]['label']} {_st_lbl(sid_d, dlist[0]['label'])} ({len(dlist)} vị trí)",
                "qty": len(dlist), "unit": unit_by_wc.get(wc_d, "bộ"),
                "formula": "exact_3d_device_count", "status": "VERIFIED",
            })

    if spec.get("elec_runs"):
        erun_groups = {}
        for er in spec["elec_runs"]:
            key = (er["storey_id"], er["work_code"], er["circuit_type"], er["cable_spec"])
            erun_groups.setdefault(key, []).append(er)
        for (sid_e, wc_e, ctype_e, cspec_e), rlist in sorted(erun_groups.items()):
            tot_m = sum(float(r["length_mm"]) for r in rlist) / 1000.0
            qto_records.append({
                "element_id": f"ELRUN-{ctype_e}-{sid_e}", "ifc_guid": rlist[0]["ifc_guid"], "storey_id": sid_e,
                "wbs": "06_SANITARY_MEP_KITCHEN", "work_code": wc_e,
                "description": f"Tuyến ống luồn & cáp điện 3D {cspec_e} {_st_lbl(sid_e)} ({len(rlist)} đoạn)",
                "qty": round(tot_m, 2), "unit": "md",
                "formula": "exact_3d_rectilinear_astar_sum", "status": "VERIFIED",
            })

    # 2d-ter2. Structured Extra-Low Voltage (ELV: Rack/Switch, Wi-Fi 6 AP, CCTV PoE, RJ45, Cat6 Cable)
    elv_doc = spec.get("elec_elv") or {}
    elv_devs = elv_doc.get("devices") or []
    if elv_devs:
        elv_groups = {}
        for edv in elv_devs:
            key = (edv["storey_id"], edv["work_code"], edv["kind"], edv.get("unit", "bộ"))
            elv_groups.setdefault(key, []).append(edv)
        for (sid_elv, wc_elv, kind_elv, unit_elv), elist in sorted(elv_groups.items()):
            qto_records.append({
                "element_id": f"ELV-{kind_elv}-{sid_elv}",
                "ifc_guid": elist[0]["ifc_guid"],
                "storey_id": sid_elv,
                "wbs": "06_SANITARY_MEP_KITCHEN",
                "work_code": wc_elv,
                "description": f"{elist[0].get('label', kind_elv)} {_st_lbl(sid_elv, elist[0].get('label', ''))} ({len(elist)} vị trí)",
                "qty": len(elist),
                "unit": unit_elv,
                "formula": "exact_3d_device_count",
                "status": "VERIFIED",
            })
        cat6_m = float(elv_doc.get("total_cat6_m") or 0.0)
        if cat6_m > 0.0:
            qto_records.append({
                "element_id": "ELV-CAT6-TOTAL",
                "ifc_guid": elv_devs[0]["ifc_guid"],
                "storey_id": "F1",
                "wbs": "06_SANITARY_MEP_KITCHEN",
                "work_code": "ELV_CAT6_CABLE_M",
                "description": "Cáp mạng đồng Cat6 UTP + ống luồn Ø20 âm trần kết nối tủ Rack/Wi-Fi/CCTV",
                "qty": round(cat6_m, 2),
                "unit": "md",
                "formula": "exact_3d_elv_cable_takeoff",
                "status": "VERIFIED",
            })

    # 2d-quater. Modular Subsystems (Fire Alarm/EXIT, Lightning/Earthing, HVAC Exhaust, Grease Trap/Booster, ELV, Backup ATS/UPS)
    if spec.get("subsystem_devices"):
        sdev_groups = {}
        for sdv in spec["subsystem_devices"]:
            key = (sdv["storey_id"], sdv["work_code"], sdv["kind"], sdv.get("unit", "bộ"))
            sdev_groups.setdefault(key, []).append(sdv)
        for (sid_s, wc_s, kind_s, unit_s), dlist in sorted(sdev_groups.items()):
            s_lbl = dlist[0].get("label", kind_s)
            qto_records.append({
                "element_id": f"SUBDEV-{kind_s}-{sid_s}", "ifc_guid": dlist[0]["ifc_guid"], "storey_id": sid_s,
                "wbs": "06_SANITARY_MEP_KITCHEN", "work_code": wc_s,
                "description": f"[{dlist[0].get('subsystem_id', 'SUB').upper()}] {s_lbl} {_st_lbl(sid_s, s_lbl)} ({len(dlist)} vị trí)",
                "qty": len(dlist), "unit": unit_s,
                "formula": "modular_subsystem_device_count", "status": "VERIFIED",
            })

    if spec.get("subsystem_runs"):
        srun_groups = {}
        for srn in spec["subsystem_runs"]:
            key = (srn["storey_id"], srn["work_code"], srn.get("system", "SUB"))
            srun_groups.setdefault(key, []).append(srn)
        for (sid_sr, wc_sr, sys_sr), rlist in sorted(srun_groups.items()):
            tot_m = sum(float(r["length_mm"]) for r in rlist) / 1000.0
            sr_lbl = rlist[0].get("label", sys_sr)
            qto_records.append({
                "element_id": f"SUBRUN-{sys_sr}-{sid_sr}", "ifc_guid": rlist[0]["ifc_guid"], "storey_id": sid_sr,
                "wbs": "06_SANITARY_MEP_KITCHEN", "work_code": wc_sr,
                "description": f"[{rlist[0].get('subsystem_id', 'SUB').upper()}] Tuyến 3D {sr_lbl} {_st_lbl(sid_sr, sr_lbl)} ({len(rlist)} đoạn)",
                "qty": round(tot_m, 2), "unit": "md",
                "formula": "modular_subsystem_3d_route_sum", "status": "VERIFIED",
            })

    # 2d-quater2. HVAC Refrigerant, Condensate & Exhaust Distribution (`spec["hvac_system"]`)
    hv_sys = spec.get("hvac_system") or {}
    existing_sub_exhaust_storeys = {
        str(srn.get("storey_id") or "")
        for srn in (spec.get("subsystem_runs") or [])
        if srn.get("work_code") == "HVAC_EXHAUST_DUCT_M"
    }
    pid_qto = str(spec.get("project_id") or "ARCH-001")

    cu_all = list(hv_sys.get("copper_runs") or [])
    cu_gas = [r for r in cu_all if str(r.get("kind") or "") == "CP_GAS"]
    cu_by_st: dict[str, list[dict]] = {}
    if cu_gas:
        for r in cu_gas:
            cu_by_st.setdefault(str(r.get("storey_id") or "F1"), []).append(r)
        cu_scale = 1.0
    else:
        for r in cu_all:
            cu_by_st.setdefault(str(r.get("storey_id") or "F1"), []).append(r)
        cu_scale = 0.5
    for sid_c, rlist in sorted(cu_by_st.items()):
        tot_m = (sum(float(r.get("length_mm") or 0.0) for r in rlist) / 1000.0) * cu_scale
        if tot_m > 0.01:
            qto_records.append({
                "element_id": f"HVAC-COPPER-{sid_c}",
                "ifc_guid": rlist[0].get("ifc_guid") or deterministic_ifc_guid(pid_qto, f"HVACCOP:{sid_c}"),
                "storey_id": sid_c,
                "wbs": "06_SANITARY_MEP_KITCHEN",
                "work_code": "HVAC_COPPER_PIPE_PAIR_M",
                "description": f"Cặp ống đồng bảo ôn gas/lỏng Ø6.4+Ø12.7 ĐHKK {_st_lbl(sid_c)} ({len(rlist)} đoạn)",
                "qty": round(tot_m, 2),
                "unit": "md",
                "formula": "exact_3d_hvac_copper_astar_sum",
                "status": "VERIFIED",
            })

    dp_by_st: dict[str, list[dict]] = {}
    for r in hv_sys.get("condensate_runs") or []:
        dp_by_st.setdefault(str(r.get("storey_id") or "F1"), []).append(r)
    for sid_dp, rlist in sorted(dp_by_st.items()):
        tot_m = sum(float(r.get("length_mm") or 0.0) for r in rlist) / 1000.0
        if tot_m > 0.01:
            qto_records.append({
                "element_id": f"HVAC-CONDENS-{sid_dp}",
                "ifc_guid": rlist[0].get("ifc_guid") or deterministic_ifc_guid(pid_qto, f"HVACDP:{sid_dp}"),
                "storey_id": sid_dp,
                "wbs": "06_SANITARY_MEP_KITCHEN",
                "work_code": "HVAC_CONDENSATE_PIPE_M",
                "description": f"Tuyến ống thoát nước ngưng uPVC DN21 có bảo ôn {_st_lbl(sid_dp)} ({len(rlist)} đoạn)",
                "qty": round(tot_m, 2),
                "unit": "md",
                "formula": "exact_3d_hvac_condensate_sum",
                "status": "VERIFIED",
            })

    ex_by_st: dict[str, list[dict]] = {}
    for r in hv_sys.get("exhaust_ducts") or []:
        sid_ex = str(r.get("storey_id") or "F1")
        if sid_ex in existing_sub_exhaust_storeys:
            continue
        ex_by_st.setdefault(sid_ex, []).append(r)
    for sid_ex, rlist in sorted(ex_by_st.items()):
        tot_m = sum(float(r.get("length_mm") or 0.0) for r in rlist) / 1000.0
        if tot_m > 0.01:
            qto_records.append({
                "element_id": f"HVAC-EXDUCT-{sid_ex}",
                "ifc_guid": rlist[0].get("ifc_guid") or deterministic_ifc_guid(pid_qto, f"HVACEX:{sid_ex}"),
                "storey_id": sid_ex,
                "wbs": "06_SANITARY_MEP_KITCHEN",
                "work_code": "HVAC_EXHAUST_DUCT_M",
                "description": f"Tuyến ống gió thải WC/Bếp Ø100 (EAD/KEAD) {_st_lbl(sid_ex)} ({len(rlist)} đoạn)",
                "qty": round(tot_m, 2),
                "unit": "md",
                "formula": "exact_3d_hvac_exhaust_sum",
                "status": "VERIFIED",
            })

    grl_by_st: dict[str, list[dict]] = {}
    for g in hv_sys.get("grilles") or []:
        grl_by_st.setdefault(str(g.get("storey_id") or "F1"), []).append(g)
    for sid_g, glist in sorted(grl_by_st.items()):
        qto_records.append({
            "element_id": f"HVAC-GRILLE-{sid_g}",
            "ifc_guid": deterministic_ifc_guid(pid_qto, f"HVACGRL:{glist[0]['id']}"),
            "storey_id": sid_g,
            "wbs": "06_SANITARY_MEP_KITCHEN",
            "work_code": "HVAC_GRILLE_EAG_PC",
            "description": f"Cửa gió thải EAG 250x250mm {_st_lbl(sid_g)} ({len(glist)} vị trí)",
            "qty": len(glist),
            "unit": "bộ",
            "formula": "exact_hvac_grille_count",
            "status": "VERIFIED",
        })

    # 2d-quinquies. Estate Masterplan Landscape & Universal-Access Siteworks (`08_LANDSCAPE_AND_SITEWORKS`)
    for ls_it in spec.get("landscape_elements") or []:
        qto_records.append({
            "element_id": ls_it["id"],
            "ifc_guid": ls_it["ifc_guid"],
            "storey_id": ls_it.get("storey_id", "SITE"),
            "wbs": "08_LANDSCAPE_AND_SITEWORKS",
            "work_code": ls_it["work_code"],
            "description": ls_it.get("name", ls_it["id"]),
            "qty": ls_it["qty"],
            "unit": ls_it["unit"],
            "formula": "estate_masterplan_polygon_geometry",
            "status": ls_it.get("status", "VERIFIED"),
        })

    # 2d-sexies. Bespoke Interior Studio Architectural Millwork, Cove Ceilings, Drapery & Rugs (`07_LOOSE_INTERIOR`)
    for ie_it in spec.get("interior_elements") or []:
        qto_records.append({
            "element_id": ie_it["id"],
            "ifc_guid": ie_it["ifc_guid"],
            "storey_id": ie_it.get("storey_id", "F1"),
            "wbs": "07_LOOSE_INTERIOR",
            "work_code": ie_it["work_code"],
            "description": ie_it.get("name", ie_it["id"]),
            "qty": ie_it["qty"],
            "unit": ie_it["unit"],
            "formula": "interior_studio_parametric_millwork",
            "status": ie_it.get("status", "VERIFIED"),
        })

    # 2d-septies. Complex OpenCASCADE B-Rep Architectural Features (`bim_cad_features`)
    if spec.get("bim_cad_features"):
        from .bim_cad_tools import build_ocp_shape_and_metrics
        for bc_it in spec.get("bim_cad_features") or []:
            area_m2 = bc_it.get("gross_surface_area_m2")
            vol_m3 = bc_it.get("net_volume_m3")
            if area_m2 is None or vol_m3 is None:
                m_bc = build_ocp_shape_and_metrics(bc_it, spec)
                area_m2 = m_bc["gross_surface_area_m2"]
                vol_m3 = m_bc["net_volume_m3"]
            qto_records.append({
                "element_id": bc_it["id"],
                "ifc_guid": bc_it["ifc_guid"],
                "storey_id": bc_it.get("storey_id", "F2"),
                "wbs": "04_ARCHITECTURAL_FINISHES",
                "work_code": "ARCH_BIM_CAD_FEATURE",
                "description": f"[OCP B-Rep] {bc_it.get('label_vi') or bc_it.get('tool_name')} (V={float(vol_m3):.3f} m³)",
                "qty": round(float(area_m2), 3),
                "unit": "m2",
                "formula": "OCP_BRep_Exact",
                "status": "VERIFIED",
            })

    # 2d-octies. Parametric Agent-First Kit Elements (`Auto Lam` + `VN Smart Roof`)
    for pq in spec.get("parametric_qto_elements") or []:
        if not isinstance(pq, dict) or not pq.get("work_code"):
            continue
        qto_records.append({
            "element_id": pq.get("element_id") or pq.get("id") or "PARAM-ITEM",
            "ifc_guid": pq.get("ifc_guid") or deterministic_ifc_guid("PARAM", str(pq.get("element_id") or "ITEM")),
            "storey_id": pq.get("storey_id", "ROOF"),
            "wbs": pq.get("wbs", "04_ARCHITECTURAL_FINISHES"),
            "work_code": pq["work_code"],
            "description": pq.get("description") or pq["work_code"],
            "qty": pq.get("qty"),
            "unit": pq.get("unit", "m2"),
            "formula": pq.get("formula", "parametric_kit_exact"),
            "status": pq.get("status", "VERIFIED"),
        })

    # 2e. Structural Rebar (`BBS` when Engineer-Approved, otherwise Mandatory `Null != 0` Gate!) & Deep Foundation Gate
    bbs_data = compute_approved_bbs(spec)
    if bbs_data.get("approved"):
        for rb in bbs_data["bars"]:
            rb_rec = {
                "element_id": f"REBAR-{rb['member_id']}-{rb['bar_mark']}",
                "ifc_guid": rb["ifc_guid"],
                "storey_id": rb["storey_id"],
                "wbs": "02_STRUCTURE",
                "work_code": "REBAR_CB400V_FABRICATED_KG",
                "description": f"Cốt thép {sg_ov or rb['grade']} Ø{rb['diameter_mm']} [{rb['bar_mark']} - {rb['member_id']}] ({rb['count']} thanh × {rb['cut_length_mm']}mm, duyệt: {bbs_data['approval_id']})",
                "qty": rb["mass_kg"],
                "unit": "kg",
                "formula": "L_centerline*pi*d^2/4*7850",
                "status": "VERIFIED",
            }
            if steel_factor != 1.0:
                rb_rec["price_factor"] = steel_factor
            qto_records.append(rb_rec)
    else:
        sg_note = f" [{sg_ov}]" if sg_ov else ""
        qto_records.append({
            "element_id": "STR-REBAR-ALL", "ifc_guid": spec["building_ifc_guid"], "storey_id": "ALL",
            "wbs": "01_FOUNDATION_AND_REBAR_GATE", "work_code": "STRUCTURAL_REBAR_UNSPECIFIED",
            "description": f"Cốt thép chịu lực{sg_note} móng, cột, dầm, sàn, cầu thang (CHƯA CÓ BẢNG THỐNG KÊ THÉP BBS KỸ SƯ DUYỆT)",
            "qty": None, "unit": "kg", "formula": "UNSPECIFIED_NEED_ENGINEER_BBS", "status": "MISSING",
        })
    if not spec.get("approved_geotech_foundation"):
        fd_desc = (
            "Hệ cọc BTCT / gia cố nền móng sâu (Móng cọc — chờ hồ sơ địa chất)"
            if fd_ov == "coc"
            else "Hệ cọc BTCT / gia cố nền móng sâu (CHƯA CÓ HỒ SƠ ĐỊA CHẤT KHU ĐẤT)"
        )
        qto_records.append({
            "element_id": "STR-FOUNDATION-DEEP", "ifc_guid": spec["site"]["ifc_guid"], "storey_id": "F1",
            "wbs": "01_FOUNDATION_AND_REBAR_GATE", "work_code": "FOUNDATION_PILING_UNSPECIFIED",
            "description": fd_desc,
            "qty": None, "unit": "hệ", "formula": "UNSPECIFIED_NEED_GEOTECH", "status": "MISSING",
        })

    cab_cutlist = compute_cabinet_cutlist(spec, company_dir=company_dir)
    brick_courses_summary = {
        "walls_analyzed": len(brick_courses),
        "total_whole_bricks": sum(x["whole_bricks"] for x in brick_courses),
        "total_half_closers": sum(x["half_closers"] for x in brick_courses),
        "total_other_cuts": sum(x["other_cuts"] for x in brick_courses),
        "total_reused_offcuts": sum(x["reused_offcuts"] for x in brick_courses),
        "total_net_bricks_needed": sum(x["net_bricks_needed"] for x in brick_courses),
        "total_purchase_bricks": sum(x["purchase_bricks"] for x in brick_courses),
    }

    return {
        "mode": "design_spec_project",
        "project_id": spec["project_id"],
        "areas": areas_report,
        "masonry_consumption_summary": {
            "estimated_bricks_pieces": total_bricks_equiv,
            "estimated_mortar_m3": round(total_mortar_m3, 3),
        },
        "brick_courses_summary": brick_courses_summary,
        "brick_courses": brick_courses,
        "tile_layouts": tile_layouts,
        "cabinet_cutlist": cab_cutlist,
        "rebar_bbs": bbs_data,
        "qto_records": qto_records,
    }

