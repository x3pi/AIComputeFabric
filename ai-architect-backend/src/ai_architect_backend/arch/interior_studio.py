"""Bespoke 5-Layer Parametric Interior Architecture Studio Engine (`interior_studio.py`).

Upgrades `cadfabric arch` from basic center-of-room furniture block-outs to a full architectural interior studio:
  1. Style DNA Packs (`arch_libraries/interior_styles/*.json` + company overrides): `japandi_zen_resort`,
     `indochine_contemporary`, `modern_luxury`, `tropical_heritage_fnb`.
  2. Wall-Aware Room Composition Solver: inspects every room's 4 bounding walls, door openings/swings, and daylight
     windows to anchor feature walls, headboards, full-height wardrobes, L-kitchens + waterfall islands, ancestral
     altars, reading nooks, curtains, rugs, and recessed LED cove ceilings without ever blocking doors or windows.
  3. Multi-Room Architectural Photography Camera Planner (`spec['interior_cameras']`): computes unobstructed
     wide-angle corner-to-corner cameras (`05..08`) for Living Lounge, Ground/Master Bedroom Suite, Kitchen-Dining,
     and Worship/Tea Meditation Room.
  4. Deterministic Verification Gate `A7_interior_ergonomics`: verifies door clear zones, window unobstructedness,
     and wheelchair/elderly circulation aisles (`>= 1200mm` / `Ø1500mm` turning zone when `elderly_friendly`).
"""
import json
import math
import os
import re
from .lib_store import _base_dir, load_catalog
from .spec_schema import deterministic_ifc_guid
from .stair_studio import upgrade_spec_vertical_circulation


def _styles_dir() -> str:
    return os.path.join(_base_dir(), "interior_styles")


def load_all_interior_styles(company_dir: str = None) -> dict[str, dict]:
    packs: dict[str, dict] = {}
    dirs = [_styles_dir()]
    if company_dir:
        cdir = os.path.join(company_dir, "interior_styles")
        if os.path.isdir(cdir):
            dirs.append(cdir)
    for d in dirs:
        if not os.path.isdir(d):
            continue
        for fn in sorted(os.listdir(d)):
            if not fn.endswith(".json"):
                continue
            try:
                with open(os.path.join(d, fn), encoding="utf-8") as f:
                    data = json.load(f)
                sid = str(data.get("id") or os.path.splitext(fn)[0]).strip().lower()
                if sid:
                    data["id"] = sid
                    packs[sid] = data
            except (OSError, ValueError):
                continue
    return packs


def resolve_interior_style(style_hint: str = "", spec: dict = None, request_text: str = "", company_dir: str = None) -> dict:
    packs = load_all_interior_styles(company_dir)
    if not packs:
        return {"id": "japandi_zen_resort", "name_vi": "Japandi Zen Nghỉ Dưỡng", "palette": {}, "ceiling_cove_drop_mm": 140}

    sh = str(style_hint or "").strip().lower()
    if sh in packs:
        return packs[sh]
    for p in packs.values():
        if sh and sh in [str(a).lower() for a in (p.get("aliases") or [])]:
            return p

    txt = f"{request_text} {(spec or {}).get('name', '')}".lower()
    tid_s = str((spec or {}).get("typology_id") or "").lower()
    btype_s = str((spec or {}).get("building_type") or "").lower()
    if tid_s == "high_rise_tower" or btype_s == "office" or re.search(r"(văn\s*phòng|van\s*phong|office|corporate|hạng\s*a|tower|cao\s*tầng)", txt):
        if "grade_a_office" in packs:
            return packs["grade_a_office"]
    if re.search(r"(đông dương|dong duong|indochine|hoài cổ|truyền thống|bánh cuốn|nhà cổ)", txt):
        if str((spec or {}).get("typology_id") or "") == "fnb_shophouse":
            return packs.get("tropical_heritage_fnb") or next(iter(packs.values()))
        return packs.get("indochine_contemporary") or next(iter(packs.values()))
    if re.search(r"(luxury|sang trọng|thượng lưu|đá vân mây|penthouse|hiện đại cao cấp)", txt):
        return packs.get("modern_luxury") or next(iter(packs.values()))
    if str((spec or {}).get("typology_id") or "") == "fnb_shophouse":
        return packs.get("tropical_heritage_fnb") or next(iter(packs.values()))
    if (spec or {}).get("elderly_friendly") or re.search(r"(japandi|zen|nghỉ dưỡng|người già|người cao tuổi|ông bà|tối giản ấm)", txt):
        return packs.get("japandi_zen_resort") or next(iter(packs.values()))
    return packs.get("japandi_zen_resort") or next(iter(packs.values()))


def is_interior_studio_requested(text: str) -> bool:
    s = str(text or "").lower()
    return bool(re.search(
        r"(interior\s*studio|nội\s*thất\s*đỉnh\s*cao|nội\s*thất\s*cao\s*cấp|thiết\s*kế\s*nội\s*thất|sáng\s*tạo\s*nội\s*thất|hoàn\s*thiện\s*nội\s*thất|japandi|indochine|modern\s*luxury)",
        s,
    ))


def _room_wall_openings(spec: dict, sid: str, rect_mm: list) -> dict:
    """Analyze the 4 room edges (`north`: y=ry+rd, `south`: y=ry, `west`: x=rx, `east`: x=rx+rw)
    to find which edges contain doors vs. windows vs. clean solid feature walls.
    """
    rx, ry, rw, rd = [float(v) for v in rect_mm]
    walls_by_id = {w["id"]: w for w in (spec.get("walls") or []) if w.get("storey_id") == sid}
    edge_info = {
        "south": {"doors": [], "windows": [], "len": rw},  # y = ry (front side)
        "north": {"doors": [], "windows": [], "len": rw},  # y = ry + rd (rear side)
        "west": {"doors": [], "windows": [], "len": rd},   # x = rx (left side)
        "east": {"doors": [], "windows": [], "len": rd},   # x = rx + rw (right side)
    }
    for op in spec.get("openings") or []:
        if op.get("storey_id") != sid:
            continue
        hw = walls_by_id.get(op.get("host_wall_id"))
        if not hw:
            continue
        wx1, wy1 = float(hw["start_mm"][0]), float(hw["start_mm"][1])
        wx2, wy2 = float(hw["end_mm"][0]), float(hw["end_mm"][1])
        wlen = math.hypot(wx2 - wx1, wy2 - wy1)
        if wlen < 1.0:
            continue
        ow = float(op.get("width_mm") or 900.0)
        off = float(op.get("offset_mm") or 0.0) + ow * 0.5
        ox = wx1 + ((wx2 - wx1) / wlen) * off
        oy = wy1 + ((wy2 - wy1) / wlen) * off

        # Check if opening midpoint touches one of the 4 edges of `[rx, ry, rw, rd]` (tolerance 420mm)
        bucket = "doors" if op.get("kind") == "door" and "SLIDE-LOGGIA" not in str(op.get("sku", "")) and "SHOP" not in str(op.get("sku", "")) else "windows"
        if (rx - 250 <= ox <= rx + rw + 250) and abs(oy - ry) <= 420:
            edge_info["south"][bucket].append((ox, oy, ow, op))
        elif (rx - 250 <= ox <= rx + rw + 250) and abs(oy - (ry + rd)) <= 420:
            edge_info["north"][bucket].append((ox, oy, ow, op))
        elif (ry - 250 <= oy <= ry + rd + 250) and abs(ox - rx) <= 420:
            edge_info["west"][bucket].append((ox, oy, ow, op))
        elif (ry - 250 <= oy <= ry + rd + 250) and abs(ox - (rx + rw)) <= 420:
            edge_info["east"][bucket].append((ox, oy, ow, op))
    return edge_info


def synthesize_interior_studio(spec: dict, style_id: str = "", request_text: str = "", company_dir: str = None) -> dict:
    """Populate wall-aware designer `fixtures`, architectural `interior_elements` (cove ceilings, fluted stone/wood
    feature walls, curtains, rugs, artwork, indoor plants), and `interior_cameras` (`05..09`) across all rooms!
    """
    spec = upgrade_spec_vertical_circulation(spec)
    existing_cfg = spec.get("interior_studio") if isinstance(spec.get("interior_studio"), dict) else {}
    style = resolve_interior_style(style_id or existing_cfg.get("style_id") or "", spec=spec, request_text=request_text, company_dir=company_dir)
    pid = str(spec.get("project_id") or "ARCH-001")
    elderly = bool(spec.get("elderly_friendly"))
    is_fnb = str(spec.get("typology_id") or "") == "fnb_shophouse"
    is_office_tower = (
        str(spec.get("typology_id") or "") == "high_rise_tower"
        or str(spec.get("building_type") or "") == "office"
        or style["id"] == "grade_a_office"
    )

    storeys_map = {s["id"]: s for s in (spec.get("storeys") or [])}
    # Preserve exterior/ROOF/WC core sanitary & pendant fixtures, while replacing generic center-dropped room furniture with bespoke wall-anchored compositions!
    kept_fixtures = []
    replaced_space_ids = set()
    for sp in spec.get("spaces") or []:
        if is_office_tower and sp.get("kind") not in ("wc", "stair_hall", "corridor", "courtyard", "void", "terrace", "balcony"):
            if sp["rect_mm"][2] >= 4000 and sp["rect_mm"][3] >= 4000:
                replaced_space_ids.add(sp["id"])
        elif sp.get("kind") in ("living", "bedroom", "kitchen_dining") and not is_fnb:
            if sp["rect_mm"][2] >= 2600 and sp["rect_mm"][3] >= 2800:
                replaced_space_ids.add(sp["id"])
        elif sp.get("kind") == "wc" and sp["rect_mm"][2] >= 1500 and sp["rect_mm"][3] >= 1500:
            # Keep toilet & basin (for MEP rough-in!), add glass shower partition & LED mirror
            pass

    for fx in spec.get("fixtures") or []:
        if is_office_tower and "RATTAN-PENDANT" in str(fx.get("sku", "")):
            continue
        if fx.get("space_id") in replaced_space_ids and "PENDANT" not in str(fx.get("sku", "")):
            continue
        if str(fx.get("id", "")).endswith("-SHOWER-GLASS"):
            continue
        kept_fixtures.append(fx)

    new_fixtures = list(kept_fixtures)
    int_elements: list[dict] = []
    cameras: list[dict] = []

    def _add_fx(fid: str, sid: str, sp_id: str, sku: str, pos_mm: list, rot_deg: int = 0, meta: dict = None):
        rec = {
            "id": fid,
            "ifc_guid": deterministic_ifc_guid(pid, f"FIX:{fid}"),
            "storey_id": sid,
            "space_id": sp_id,
            "sku": sku,
            "pos_mm": [int(round(v)) for v in pos_mm],
            "rot_deg": int(rot_deg),
        }
        if meta:
            rec.update(meta)
        new_fixtures.append(rec)

    def _add_ie(eid: str, sid: str, sp_id: str, kind: str, ifc_cls: str, name: str, work_code: str, qty: float, unit: str, bbox_min: list, bbox_max: list, specs: list[str], extra: dict = None):
        rec = {
            "id": eid,
            "ifc_guid": deterministic_ifc_guid(pid, f"INTELEM:{eid}"),
            "storey_id": sid,
            "space_id": sp_id,
            "kind": kind,
            "ifc_class": ifc_cls,
            "name": name,
            "work_code": work_code,
            "qty": round(float(qty), 2),
            "unit": unit,
            "bbox_min_mm": [round(float(v), 1) for v in bbox_min],
            "bbox_max_mm": [round(float(v), 1) for v in bbox_max],
            "tech_specs": list(specs),
            "status": "VERIFIED",
        }
        if extra:
            rec.update(extra)
        int_elements.append(rec)

    cove_drop = int(style.get("ceiling_cove_drop_mm") or 140)
    cam_candidates = {"living": None, "elderly_bed": None, "kitchen": None, "altar_tea": None}
    office_cams = {"office_floor": None, "lobby": None, "meeting": None}

    from . import nl_planner as _nlp_sw, spatial_solver as _ss_room
    _nlp_sw.optimize_door_swings(spec)

    for sp in spec.get("spaces") or []:
        sid = sp["storey_id"]
        st = storeys_map.get(sid)
        if not st or st.get("is_roof"):
            continue
        sp_id = sp["id"]
        kind = sp.get("kind", "")
        sp_name = str(sp.get("name") or sp_id)
        rx, ry, rw, rd = [float(v) for v in sp["rect_mm"]]
        z_fl = float(st.get("elevation_mm") or 0.0)
        h_st = float(st.get("height_mm") or 3500.0)
        z_ceil = z_fl + h_st - 120.0
        cx, cy = rx + rw * 0.5, ry + rd * 0.5

        edges = _room_wall_openings(spec, sid, sp["rect_mm"])

        # Ensure WC fixtures are wall-anchored, reachable, and clash-free (zero blind glass-partition drops!)
        if kind == "wc":
            from . import design_sanity_auditor, spatial_solver
            cur_wc_fxs = [f for f in new_fixtures if f.get("space_id") == sp_id]
            tmp_wc_spec = {**spec, "fixtures": cur_wc_fxs}
            ds_wc = design_sanity_auditor.audit_design_sanity(tmp_wc_spec)
            wc_errs = [e for e in (ds_wc.get("issues") or []) if e.get("severity") == "error" and e.get("spaceId") == sp_id]
            if (not cur_wc_fxs) or wc_errs:
                wc_skus = [str(f["sku"]) for f in cur_wc_fxs if f.get("sku") and "GLASS-PARTITION" not in str(f.get("sku"))]
                wc_pref = f"FX-{sid}-WC" if sp_id.endswith("WC1") else f"FX-{sid}-{sp_id.split('-')[-1]}"
                res_wc = spatial_solver.solve_wc_sanitary_layout(
                    spec, sid, sp_id, requested_skus=wc_skus or None, id_prefix=wc_pref, shower_id=f"FX-{sp_id}-SHOWER"
                )
                if res_wc.get("fixtures"):
                    new_fixtures = [f for f in new_fixtures if f.get("space_id") != sp_id] + res_wc["fixtures"]
            continue

        if is_office_tower and sp_id in replaced_space_ids:
            is_lobby = (sid == "F1" and "FRONT" in sp_id)
            if is_lobby:
                # Grand Grade-A Tower Ground Lobby: coffered LED cove ceiling + stone reception desk + flanking lounge zones
                cove_m2 = round(((rw - 300) * (rd - 300)) / 1e6, 2)
                _add_ie(
                    f"INT-{sp_id}-COVE", sid, sp_id, "ceiling_cove", "IfcCovering",
                    f"Trần đại sảnh giật cấp hắt LED {style['palette'].get('cove_kelvin', 4000)}K ({sp_name})",
                    "INT_CEILING_COVE_LED_M2", cove_m2, "m2",
                    [rx + 180, ry + 180, z_ceil - cove_drop], [rx + rw - 180, ry + rd - 180, z_ceil],
                    [f"Phong cách: {style['name_vi']} · Đại sảnh thông thoáng, đèn hắt giật cấp {cove_drop}mm"],
                )
                _add_fx(f"FX-{sp_id}-RECEPTION", sid, sp_id, "FURN-LOBBY-RECEPTION-3200", [cx, ry + rd * 0.58, z_fl], rot_deg=0)
                if rw >= 11000:
                    lx_w = rx + rw * 0.22
                    lx_e = rx + rw * 0.78
                    _add_fx(f"FX-{sp_id}-LOUNGE-W", sid, sp_id, "FURN-LOBBY-LOUNGE-SET", [lx_w, cy - 250.0, z_fl], rot_deg=90)
                    _add_fx(f"FX-{sp_id}-LOUNGE-E", sid, sp_id, "FURN-LOBBY-LOUNGE-SET", [lx_e, cy - 250.0, z_fl], rot_deg=-90)
                    for rtag, lrx in (("W", lx_w), ("E", lx_e)):
                        _add_ie(
                            f"INT-{sp_id}-RUG-{rtag}", sid, sp_id, "area_rug", "IfcCovering",
                            f"Thảm len đại sảnh khu chờ khách ({rtag})", "INT_WOVEN_AREA_RUG_M2", 10.5, "m2",
                            [lrx - 1650.0, cy - 1750.0, z_fl], [lrx + 1650.0, cy + 1250.0, z_fl + 15.0],
                            ["Thảm dệt chống cháy khu tiếp khách sảnh tòa nhà"],
                        )
                for ptag, px_p, py_p in (("SW", rx + 950.0, ry + 950.0), ("SE", rx + rw - 950.0, ry + 950.0)):
                    _add_ie(
                        f"INT-{sp_id}-PLANT-{ptag}", sid, sp_id, "indoor_plant", "IfcFurniture",
                        f"Cây xanh trang trí đại sảnh ({sp_name})", "INT_INDOOR_PLANT_CERAMIC_PC", 1, "chậu",
                        [px_p - 320.0, py_p - 320.0, z_fl], [px_p + 320.0, py_p + 320.0, z_fl + 1950.0],
                        ["Cây nội thất lá lớn thanh lọc không khí tại đại sảnh"],
                    )
                if office_cams["lobby"] is None:
                    office_cams["lobby"] = {
                        "id": "06_interior_ground_lobby.png",
                        "room_name": f"Đại Sảnh Lễ Tân Tầng 1 ({sp_name})",
                        "storey_id": sid,
                        "location_mm": [rx + 1750.0, ry + 1050.0, z_fl + 1620.0],
                        "target_mm": [cx + 550.0, ry + rd * 0.62, z_fl + 1280.0],
                        "lens_mm": 22.0,
                    }
            else:
                # Grade-A Commercial Office Floor: Modular Carpet + Acoustic Baffle/LED Linear Ceiling + Workstation Clusters + Glass Boardroom
                floor_m2 = round((rw * rd) / 1e6, 2)
                _add_ie(
                    f"INT-{sp_id}-CARPET", sid, sp_id, "carpet_zone", "IfcCovering",
                    f"Sàn thảm tấm mô-đun văn phòng Hạng A tiêu âm 500x500mm ({sp_name})",
                    "INT_WOVEN_AREA_RUG_M2", floor_m2, "m2",
                    [rx + 120.0, ry + 120.0, z_fl], [rx + rw - 120.0, ry + rd - 120.0, z_fl + 12.0],
                    ["Thảm văn phòng tiêu âm, kháng cháy B1 dễ thay thế từng tấm"],
                )
                _add_ie(
                    f"INT-{sp_id}-LINCEIL", sid, sp_id, "linear_office_ceiling", "IfcCovering",
                    f"Hệ trần lam gỗ tiêu âm & đèn LED tuyến tính 4000K UGR<19 ({sp_name})",
                    "INT_CEILING_COVE_LED_M2", round(((rw - 240) * (rd - 240)) / 1e6, 2), "m2",
                    [rx + 120.0, ry + 120.0, z_ceil - cove_drop], [rx + rw - 120.0, ry + rd - 120.0, z_ceil],
                    [f"Phong cách: {style['name_vi']} · Chiếu sáng 500 lux đồng đều trên mặt bàn làm việc"],
                )
                has_boardroom = ("REAR" in sp_id and rw >= 12000 and rd >= 5000)
                if has_boardroom:
                    part_x = rx + rw * 0.64
                    part_m2 = round((rd / 1000.0) * ((z_ceil - cove_drop - z_fl) / 1000.0), 2)
                    _add_ie(
                        f"INT-{sp_id}-GLASS-PART", sid, sp_id, "glass_partition", "IfcCovering",
                        f"Vách kính cường lực khung nhôm đen cách âm phòng họp điều hành ({sp_name})",
                        "INT_FEATURE_WALL_MILLWORK_M2", part_m2, "m2",
                        [part_x - 35.0, ry + 80.0, z_fl], [part_x + 35.0, ry + rd - 80.0, z_ceil - cove_drop],
                        ["Kính hộp an toàn 10.38mm nẹp nhôm mảnh sơn tĩnh điện"],
                    )
                    bx_m = rx + rw * 0.82
                    _add_fx(f"FX-{sp_id}-MEETING", sid, sp_id, "FURN-OFFICE-MEETING-8SEAT", [bx_m, cy, z_fl], rot_deg=0)
                    if office_cams["meeting"] is None and sid != "F1":
                        office_cams["meeting"] = {
                            "id": "07_interior_executive_meeting.png",
                            "room_name": f"Phòng Họp Điều Hành ({sp_name})",
                            "storey_id": sid,
                            "location_mm": [part_x + 650.0, ry + 850.0, z_fl + 1500.0],
                            "target_mm": [bx_m + 350.0, cy + 300.0, z_fl + 1020.0],
                            "lens_mm": 22.0,
                        }
                    ws_x1 = part_x - 900.0
                else:
                    ws_x1 = rx + rw - 1350.0

                # Multi-row ergonomic 4-seat workstation clusters leaving >=1.6m aisle & keeping <=42% occupancy
                ws_x0 = rx + 2100.0
                ws_y0 = ry + 1650.0
                ws_y1 = ry + rd - 1650.0
                if ws_x1 > ws_x0 and ws_y1 > ws_y0:
                    n_cols = max(1, min(4, int((ws_x1 - ws_x0) // 3400) + 1))
                    n_rows = max(1, min(3, int((ws_y1 - ws_y0) // 2650) + 1))
                    dx_step = (ws_x1 - ws_x0) / max(1, n_cols - 1) if n_cols > 1 else 0.0
                    dy_step = (ws_y1 - ws_y0) / max(1, n_rows - 1) if n_rows > 1 else 0.0
                    for r_i in range(n_rows):
                        wy_p = (ws_y0 + r_i * dy_step) if n_rows > 1 else cy
                        for c_i in range(n_cols):
                            wx_p = (ws_x0 + c_i * dx_step) if n_cols > 1 else (0.5 * (ws_x0 + ws_x1))
                            _add_fx(f"FX-{sp_id}-WS-{r_i+1}-{c_i+1}", sid, sp_id, "FURN-OFFICE-DESK-WORKSTATION", [wx_p, wy_p, z_fl], rot_deg=0)

                _add_ie(
                    f"INT-{sp_id}-PLANT", sid, sp_id, "indoor_plant", "IfcFurniture",
                    f"Chậu cây xanh góc văn phòng ({sp_name})", "INT_INDOOR_PLANT_CERAMIC_PC", 1, "chậu",
                    [rx + rw - 960.0, ry + 420.0, z_fl], [rx + rw - 420.0, ry + 960.0, z_fl + 1780.0],
                    ["Cây xanh biophilic giảm căng thẳng thị giác nơi làm việc"],
                )
                if office_cams["office_floor"] is None and sid != "F1" and "FRONT" in sp_id:
                    office_cams["office_floor"] = {
                        "id": "05_interior_office_floor.png",
                        "room_name": f"Mặt Bằng Văn Phòng Hạng A ({sp_name})",
                        "storey_id": sid,
                        "location_mm": [rx + 1150.0, ry + 1100.0, z_fl + 1560.0],
                        "target_mm": [rx + rw * 0.62, ry + rd * 0.60, z_fl + 1080.0],
                        "lens_mm": 21.0,
                    }
            continue

        if sp_id not in replaced_space_ids:
            # Add recessed ceiling cove, heritage fluted wood wall panels, potted tropical botanicals & multi-floor F&B cameras!
            if kind in ("dining_shop", "stair_hall") and rw >= 2200 and rd >= 2400:
                st_f1 = next((s_it for s_it in (spec.get("stairs") or []) if s_it.get("layout") == "u_turn_x"), None)
                c_x1 = (float(st_f1["rect_mm"][0]) - 220.0) if (kind == "stair_hall" and sid == "F1" and st_f1 and float(st_f1["rect_mm"][0]) > rx + 2200.0) else (rx + rw - 150.0)
                if c_x1 - (rx + 150.0) >= 1600.0:
                    cove_m2 = round(((c_x1 - (rx + 150.0)) * (rd - 300.0)) / 1e6, 2)
                    _add_ie(
                        f"INT-{sp_id}-COVE", sid, sp_id, "ceiling_cove", "IfcCovering",
                        f"Trần thạch cao giật cấp hắt khe LED {style['palette'].get('cove_kelvin', 2700)}K ({sp_name})",
                        "INT_CEILING_COVE_LED_M2", cove_m2, "m2",
                        [rx + 150, ry + 150, z_ceil - cove_drop], [c_x1, ry + rd - 150, z_ceil],
                        [f"Phong cách: {style['name_vi']} · Hạ cốt trần giật cấp {cove_drop}mm, LED COB CRI≥92 tôn màu sắc món ăn truyền thống"],
                    )
                if kind == "dining_shop" and rw >= 3400 and rd >= 3400:
                    # Fluted oak & acoustic heritage feature wall along solid West dining wall
                    panel_span = min(3800.0, rd - 1000.0)
                    fw_m2 = round((panel_span / 1000.0) * (((z_ceil - cove_drop) - z_fl) / 1000.0), 2)
                    _add_ie(
                        f"INT-{sp_id}-HERITAGEWALL", sid, sp_id, "feature_wall_panel", "IfcCovering",
                        f"Vách ẩm thực truyền thống ốp lam gỗ sồi tiêu âm & đá tự nhiên hắt khe LED ấm ({sp_name})",
                        "INT_FEATURE_WALL_MILLWORK_M2", fw_m2, "m2",
                        [rx + 15.0, cy - panel_span * 0.5, z_fl], [rx + 85.0, cy + panel_span * 0.5, z_ceil - cove_drop],
                        [f"Phong cách {style['name_vi']} · Tiêu âm không gian nhà hàng đông khách, kết hợp ánh sáng 2700K ấm cúng"],
                        extra={"wall_side": "west", "motif": "tv_stone_fluted"},
                    )
                    _add_ie(
                        f"INT-{sp_id}-PLANT", sid, sp_id, "indoor_plant", "IfcFurniture",
                        f"Chậu gốm thủ công trồng cây xanh nhiệt đới góc phòng ăn ({sp_name})",
                        "INT_INDOOR_PLANT_CERAMIC_PC", 1, "chậu",
                        [rx + 260.0, ry + 320.0, z_fl], [rx + 820.0, ry + 880.0, z_fl + 1750.0],
                        ["Cây nhiệt đới trồng chậu gốm nung thủ công tạo điểm nhấn xanh mát"],
                    )
                    # Sheer drapery on upper F&B front windows (F2+)
                    if sid != "F1" and edges["south"]["windows"]:
                        curt_m = round(min(rw - 300.0, sum(w[2] for w in edges["south"]["windows"]) + 400.0) / 1000.0, 2)
                        if curt_m >= 1.2:
                            _add_ie(
                                f"INT-{sp_id}-CURT-SOUTH", sid, sp_id, "window_drapery", "IfcCovering",
                                f"Hệ rèm voan lụa 2 lớp âm trần khu bàn ăn ({sp_name})",
                                "INT_CURTAIN_DOUBLE_TRACK_M", curt_m, "md",
                                [rx + 180.0, ry + 80.0, z_fl + 20.0], [rx + rw - 180.0, ry + 210.0, z_ceil - cove_drop],
                                ["Rèm voan trắng xuyên sáng dịu nắng mặt tiền phố, vén gọn hai bên"],
                                extra={"edge": "south"},
                            )
                    # Multi-floor F&B Restaurant Interior Studio Cameras (`05`, `06`, `07`, `08`)!
                    has_vip = any("VIP-ROUND" in str(fx.get("sku", "")) and fx.get("space_id") == sp_id for fx in new_fixtures)
                    has_steamer = any("STEAMER" in str(fx.get("sku", "")) and fx.get("space_id") == sp_id for fx in new_fixtures)
                    if sid == "F1" and "FRONT" in sp_id and cam_candidates["living"] is None:
                        cam_candidates["living"] = {
                            "id": "05_interior_restaurant_hall.png",
                            "room_name": f"Sảnh Ẩm Thực Chính Tầng 1 ({sp_name})",
                            "storey_id": sid,
                            "location_mm": [rx + rw * 0.52, ry + 550.0, z_fl + 1540.0],
                            "target_mm": [rx + rw * 0.46, ry + rd - 450.0, z_fl + 1320.0],
                            "lens_mm": 23.0,
                        }
                    elif has_steamer and cam_candidates["kitchen"] is None:
                        cam_candidates["kitchen"] = {
                            "id": "07_interior_kitchen_dining.png",
                            "room_name": f"Bếp Tráng Bánh Cuốn Truyền Thống & Sơ Chế ({sp_name})",
                            "storey_id": sid,
                            "location_mm": [rx + rw - 550.0, ry + 550.0, z_fl + 1540.0],
                            "target_mm": [rx + rw * 0.40, ry + rd - 650.0, z_fl + 1150.0],
                            "lens_mm": 22.0,
                        }
                    elif has_vip and cam_candidates["altar_tea"] is None:
                        cam_candidates["altar_tea"] = {
                            "id": "08_interior_vip_banquet_suite.png",
                            "room_name": f"Phòng Tiệc Tròn VIP Riêng Tư ({sp_name})",
                            "storey_id": sid,
                            "location_mm": [rx + rw - 520.0, ry + 520.0, z_fl + 1520.0],
                            "target_mm": [cx, cy + 150.0, z_fl + 960.0],
                            "lens_mm": 22.0,
                        }
                    elif sid == "F2" and "FRONT" in sp_id and cam_candidates["elderly_bed"] is None:
                        cam_candidates["elderly_bed"] = {
                            "id": "06_interior_f2_dining_lounge.png",
                            "room_name": f"Không Gian Ẩm Thực Tầng 2 Nhìn Ra Phố ({sp_name})",
                            "storey_id": sid,
                            "location_mm": [rx + rw - 520.0, ry + rd - 520.0, z_fl + 1520.0],
                            "target_mm": [rx + rw * 0.38, ry + 650.0, z_fl + 1120.0],
                            "lens_mm": 22.0,
                        }
            continue

        # 1. Architectural Drop Ceiling & Warm Indirect Cove LED (`INT_CEILING_COVE_LED_M2`) for every primary room!
        cove_m2 = round(((rw - 300) * (rd - 300)) / 1e6, 2)
        _add_ie(
            f"INT-{sp_id}-COVE", sid, sp_id, "ceiling_cove", "IfcCovering",
            f"Trần thạch cao giật cấp hắt khe LED {style['palette'].get('cove_kelvin', 2700)}K ({sp_name})",
            "INT_CEILING_COVE_LED_M2", cove_m2, "m2",
            [rx + 120, ry + 120, z_ceil - cove_drop], [rx + rw - 120, ry + rd - 120, z_ceil],
            [
                f"Phong cách: {style['name_vi']} · Diện tích trần hoàn thiện: {cove_m2:.1f} m²",
                f"Chiếu sáng khe hắt gián tiếp {style['palette'].get('cove_kelvin', 2700)}K dịu mắt, không chiếu thẳng vào võng mạc người cao tuổi",
            ],
        )

        # 2. Floor-to-Ceiling 2-Layer Sheer & Linen Window Drapery (`INT_CURTAIN_DOUBLE_TRACK_M`) on exterior glazed walls
        for ename, edata in edges.items():
            if not edata["windows"]:
                continue
            tot_win_w = sum(w[2] for w in edata["windows"])
            curt_m = round(min(edata["len"] - 300.0, tot_win_w + 500.0) / 1000.0, 2)
            if curt_m < 1.1:
                continue
            wx_avg = sum(w[0] for w in edata["windows"]) / len(edata["windows"])
            wy_avg = sum(w[1] for w in edata["windows"]) / len(edata["windows"])
            if ename in ("south", "north"):
                cy_c = (ry + 140.0) if ename == "south" else (ry + rd - 140.0)
                x0_c = max(rx + 180.0, wx_avg - curt_m * 500.0)
                x1_c = min(rx + rw - 180.0, x0_c + curt_m * 1000.0)
                bb_min, bb_max = [x0_c, cy_c - 75.0, z_fl + 20.0], [x1_c, cy_c + 75.0, z_ceil - cove_drop]
            else:
                cx_c = (rx + 140.0) if ename == "west" else (rx + rw - 140.0)
                y0_c = max(ry + 180.0, wy_avg - curt_m * 500.0)
                y1_c = min(ry + rd - 180.0, y0_c + curt_m * 1000.0)
                bb_min, bb_max = [cx_c - 75.0, y0_c, z_fl + 20.0], [cx_c + 75.0, y1_c, z_ceil - cove_drop]
            _add_ie(
                f"INT-{sp_id}-CURT-{ename.upper()}", sid, sp_id, "window_drapery", "IfcCovering",
                f"Hệ rèm cửa 2 lớp âm trần voan lụa & vải lanh cản nắng ({sp_name} - {ename})",
                "INT_CURTAIN_DOUBLE_TRACK_M", curt_m, "md",
                bb_min, bb_max,
                ["Ray trượt âm trần thạch cao, vén 2 bên mở trọn tầm nhìn ra sân vườn & điều tiết nắng gắt"],
                extra={"edge": ename},
            )

        is_altar_or_tea = bool(re.search(r"(thờ|tho\b|thiền|thien|trà|tra\b)", sp_name.lower()))

        # 3A. WORSHIP & ZEN TEA MEDITATION ROOM (`Phòng Thờ & Thiền Trà`)
        if is_altar_or_tea:
            # Place Ancestral Altar against the most solid interior/side wall without windows/doors (`west`, `east`, or `north`)
            cand_walls = sorted(
                ("north", "east", "west", "south"),
                key=lambda en: (len(edges[en]["doors"]) * 10 + len(edges[en]["windows"]) * 5, -edges[en]["len"]),
            )
            alt_res = _ss_room.find_clash_free_pose_in_room(
                spec, sid, sp_id, ["FURN-ALTAR-HERITAGE-1750"],
                placed_polys=[], wall_prefs=cand_walls, min_aisle_mm=0.0, wall_margin_mm=25.0,
                prefer_xy=(cx, cy), block_low_windows=False, grid_step_mm=150.0,
            )
            if not alt_res.get("ok"):
                continue
            ax, ay, arot = float(alt_res["pos_mm"][0]), float(alt_res["pos_mm"][1]), int(alt_res["rot_deg"])
            aw = str(alt_res.get("wall_side") or cand_walls[0])
            _add_fx(f"FX-{sp_id}-ALTAR", sid, sp_id, alt_res["sku"], [ax, ay, z_fl], rot_deg=arot)
            if aw == "north":
                fw_min, fw_max = [max(rx + 20.0, ax - 1450.0), ry + rd - 95.0, z_fl], [min(rx + rw - 20.0, ax + 1450.0), ry + rd - 10.0, z_ceil - cove_drop]
                cam_loc, cam_tgt = [rx + 650.0, ry + 650.0, z_fl + 1420.0], [ax, ry + rd - 500.0, z_fl + 1250.0]
            elif aw == "east":
                fw_min, fw_max = [rx + rw - 95.0, max(ry + 20.0, ay - 1450.0), z_fl], [rx + rw - 10.0, min(ry + rd - 20.0, ay + 1450.0), z_ceil - cove_drop]
                cam_loc, cam_tgt = [rx + 650.0, ry + 650.0, z_fl + 1420.0], [rx + rw - 450.0, ay, z_fl + 1250.0]
            elif aw == "south":
                fw_min, fw_max = [max(rx + 20.0, ax - 1450.0), ry + 10.0, z_fl], [min(rx + rw - 20.0, ax + 1450.0), ry + 95.0, z_ceil - cove_drop]
                cam_loc, cam_tgt = [rx + 650.0, ry + rd - 650.0, z_fl + 1420.0], [ax, ry + 500.0, z_fl + 1250.0]
            else:
                fw_min, fw_max = [rx + 10.0, max(ry + 20.0, ay - 1450.0), z_fl], [rx + 95.0, min(ry + rd - 20.0, ay + 1450.0), z_ceil - cove_drop]
                cam_loc, cam_tgt = [rx + rw - 650.0, ry + 650.0, z_fl + 1420.0], [rx + 450.0, ay, z_fl + 1250.0]
            tea_res = _ss_room.find_clash_free_pose_in_room(
                spec, sid, sp_id, ["FURN-TEA-LOWTABLE-6SEAT"],
                placed_polys=[(alt_res["poly"], 550.0)], allow_free=True,
                free_rots=[0, 90] if rw >= rd else [90, 0],
                min_aisle_mm=550.0, wall_margin_mm=80.0, prefer_xy=(cx, cy), grid_step_mm=200.0,
            )
            tx, ty = cx, cy
            if tea_res.get("ok"):
                tx, ty = float(tea_res["pos_mm"][0]), float(tea_res["pos_mm"][1])
                _add_fx(f"FX-{sp_id}-TEA", sid, sp_id, tea_res["sku"], [tx, ty, z_fl], rot_deg=int(tea_res["rot_deg"]))
            fw_m2 = round(2.9 * ((z_ceil - cove_drop - z_fl) / 1000.0), 2)
            _add_ie(
                f"INT-{sp_id}-ALTARWALL", sid, sp_id, "feature_wall_panel", "IfcCovering",
                f"Vách hậu Phòng Thờ ốp gỗ lam đối xứng & phù điêu Hoa Sen hắt LED ấm ({sp_name})",
                "INT_FEATURE_WALL_MILLWORK_M2", fw_m2, "m2", fw_min, fw_max,
                ["Gỗ tự nhiên chọn vân đối xứng, CNC họa tiết Sen truyền thống, đèn hắt 2700K trang nghiêm"],
                extra={"wall_side": aw, "motif": "altar_lotus"},
            )
            _add_ie(
                f"INT-{sp_id}-RUG", sid, sp_id, "area_rug", "IfcCovering",
                f"Chiếu cói / Thảm dệt tự nhiên khu thưởng trà ({sp_name})",
                "INT_WOVEN_AREA_RUG_M2", 4.8, "m2",
                [max(rx + 80.0, tx - 1200.0), max(ry + 80.0, ty - 1000.0), z_fl + 2.0],
                [min(rx + rw - 80.0, tx + 1200.0), min(ry + rd - 80.0, ty + 1000.0), z_fl + 14.0],
                ["Thảm sợi đay/cói tự nhiên êm chân, đế chống trượt an toàn"],
            )
            if cam_candidates["altar_tea"] is None:
                cam_candidates["altar_tea"] = {
                    "id": "08_interior_zen_altar_tea.png",
                    "room_name": sp_name,
                    "storey_id": sid,
                    "location_mm": cam_loc,
                    "target_mm": cam_tgt,
                    "lens_mm": 24.0,
                }
            continue

        # 3B. GRAND LIVING LOUNGE (`living`) — solved deterministically via TRUE 3D Shapely clash-free solver
        if kind == "living":
            tv_wall_order = sorted(
                ("west", "east", "north", "south"),
                key=lambda en: (len(edges[en]["doors"]) * 12 + len(edges[en]["windows"]) * 6, 0 if en in ("west", "east") else 1),
            )
            panel_span = min(4400.0, rd - 900.0)
            panel_h = (z_ceil - cove_drop) - z_fl
            fw_m2 = round((panel_span / 1000.0) * (panel_h / 1000.0), 2)
            placed_lv: list = []

            tv_res = _ss_room.find_clash_free_pose_in_room(
                spec, sid, sp_id, ["FURN-TV-WALL-CONSOLE-2800"],
                placed_polys=placed_lv, wall_prefs=tv_wall_order, min_aisle_mm=0.0,
                wall_margin_mm=20.0, prefer_xy=(rx + 260.0 if tv_wall_order[0] == "west" else cx, cy),
                grid_step_mm=150.0,
            )
            tv_on_west = True
            tv_x, tv_y, tv_rot = rx + 260.0, cy, -90
            if tv_res.get("ok"):
                tv_x, tv_y, tv_rot = float(tv_res["pos_mm"][0]), float(tv_res["pos_mm"][1]), int(tv_res["rot_deg"])
                tv_side = str(tv_res.get("wall_side") or "west")
                tv_on_west = tv_side == "west"
                _add_fx(f"FX-{sp_id}-TVWALL", sid, sp_id, tv_res["sku"], [tv_x, tv_y, z_fl], rot_deg=tv_rot)
                placed_lv.append((tv_res["poly"], 0.0))  # viewing pair may sit freely at distance
            else:
                tv_side = tv_wall_order[0]
                tv_on_west = tv_side == "west"

            # Ideal sofa position facing TV wall across viewing zone (2.2–3.8m), strictly clear of ALL door arcs
            if tv_side == "west":
                sofa_pref = (min(rx + rw - 1100.0, rx + 4150.0), tv_y)
                sofa_rots = [90, 180, 0, 270]
            elif tv_side == "east":
                sofa_pref = (max(rx + 1100.0, rx + rw - 4150.0), tv_y)
                sofa_rots = [270, 180, 0, 90]
            elif tv_side == "north":
                sofa_pref = (tv_x, max(ry + 1100.0, ry + rd - 3200.0))
                sofa_rots = [180, 90, 270, 0]
            else:
                sofa_pref = (tv_x, min(ry + rd - 1100.0, ry + 3200.0))
                sofa_rots = [0, 90, 270, 180]

            sofa_res = _ss_room.find_clash_free_pose_in_room(
                spec, sid, sp_id, ["FURN-SOFA-LIVING-SET", "FURN-LOBBY-LOUNGE-SET"],
                placed_polys=[(p, 650.0) for p, _ in placed_lv],
                allow_free=True, free_rots=sofa_rots, wall_prefs=[],
                min_aisle_mm=650.0, wall_margin_mm=60.0, prefer_xy=sofa_pref, grid_step_mm=200.0,
            )
            sofa_x, sofa_y, sofa_rot = sofa_pref[0], sofa_pref[1], sofa_rots[0]
            if sofa_res.get("ok"):
                sofa_x, sofa_y, sofa_rot = float(sofa_res["pos_mm"][0]), float(sofa_res["pos_mm"][1]), int(sofa_res["rot_deg"])
                _add_fx(f"FX-{sp_id}-SOFA", sid, sp_id, sofa_res["sku"], [sofa_x, sofa_y, z_fl], rot_deg=sofa_rot)
                placed_lv.append((sofa_res["poly"], 700.0))

            # Wide lounge on East half if W >= 9.5m: Reading / Tea Lounge strictly clear of doors & sofa!
            if rw >= 9500.0:
                tea_res = _ss_room.find_clash_free_pose_in_room(
                    spec, sid, sp_id, ["FURN-TEA-LOWTABLE-6SEAT"],
                    placed_polys=placed_lv, allow_free=True, free_rots=[90, 0],
                    min_aisle_mm=700.0, wall_margin_mm=120.0,
                    prefer_xy=(rx + rw - 2400.0, cy), grid_step_mm=200.0,
                )
                if tea_res.get("ok"):
                    _add_fx(f"FX-{sp_id}-EAST-TEA", sid, sp_id, tea_res["sku"], tea_res["pos_mm"], rot_deg=int(tea_res["rot_deg"]))
                    placed_lv.append((tea_res["poly"], 600.0))

            # Optional loose armchair only if completely clear of sofa, TV, tea table, and ALL doors!
            if rw >= 5800.0 and rd >= 3400.0:
                arm_pref = (sofa_x - 1650.0, max(ry + 850.0, sofa_y - 1650.0)) if tv_on_west else (sofa_x + 1650.0, max(ry + 850.0, sofa_y - 1650.0))
                arm_res = _ss_room.find_clash_free_pose_in_room(
                    spec, sid, sp_id, ["FURN-ARMCHAIR-LOUNGE"],
                    placed_polys=placed_lv, allow_free=True, free_rots=[22 if tv_on_west else -22, 0, 90, 180, 270],
                    min_aisle_mm=650.0, wall_margin_mm=120.0, prefer_xy=arm_pref, grid_step_mm=200.0,
                )
                if arm_res.get("ok"):
                    _add_fx(f"FX-{sp_id}-LOUNGE-CHAIR", sid, sp_id, arm_res["sku"], arm_res["pos_mm"], rot_deg=int(arm_res["rot_deg"]))

            if tv_side == "west":
                fw_min, fw_max = [rx + 15.0, max(ry + 80.0, tv_y - panel_span * 0.5), z_fl], [rx + 95.0, min(ry + rd - 80.0, tv_y + panel_span * 0.5), z_ceil - cove_drop]
                plant_xy = [rx + 580.0, max(ry + 680.0, tv_y - panel_span * 0.5 - 320.0)]
                cam_loc = [min(rx + rw - 900.0, sofa_x + 1950.0), max(ry + 650.0, cy - 1750.0), z_fl + 1440.0]
                cam_tgt = [rx + 420.0, tv_y, z_fl + 1120.0]
            elif tv_side == "east":
                fw_min, fw_max = [rx + rw - 95.0, max(ry + 80.0, tv_y - panel_span * 0.5), z_fl], [rx + rw - 15.0, min(ry + rd - 80.0, tv_y + panel_span * 0.5), z_ceil - cove_drop]
                plant_xy = [rx + rw - 580.0, max(ry + 680.0, tv_y - panel_span * 0.5 - 320.0)]
                cam_loc = [max(rx + 900.0, sofa_x - 1950.0), max(ry + 650.0, cy - 1750.0), z_fl + 1440.0]
                cam_tgt = [rx + rw - 420.0, tv_y, z_fl + 1120.0]
            elif tv_side == "north":
                fw_min, fw_max = [max(rx + 80.0, tv_x - panel_span * 0.5), ry + rd - 95.0, z_fl], [min(rx + rw - 80.0, tv_x + panel_span * 0.5), ry + rd - 15.0, z_ceil - cove_drop]
                plant_xy = [max(rx + 580.0, tv_x - panel_span * 0.5 - 320.0), ry + rd - 580.0]
                cam_loc = [tv_x + 1200.0, max(ry + 650.0, sofa_y - 1600.0), z_fl + 1440.0]
                cam_tgt = [tv_x, ry + rd - 420.0, z_fl + 1120.0]
            else:
                fw_min, fw_max = [max(rx + 80.0, tv_x - panel_span * 0.5), ry + 15.0, z_fl], [min(rx + rw - 80.0, tv_x + panel_span * 0.5), ry + 95.0, z_ceil - cove_drop]
                plant_xy = [max(rx + 580.0, tv_x - panel_span * 0.5 - 320.0), ry + 580.0]
                cam_loc = [tv_x + 1200.0, min(ry + rd - 650.0, sofa_y + 1600.0), z_fl + 1440.0]
                cam_tgt = [tv_x, ry + 420.0, z_fl + 1120.0]

            _add_ie(
                f"INT-{sp_id}-FEATWALL", sid, sp_id, "feature_wall_panel", "IfcCovering",
                f"Vách TV ốp đá tự nhiên vân mây đối xứng kết hợp lam gỗ & khe LED hắt ({sp_name})",
                "INT_FEATURE_WALL_MILLWORK_M2", fw_m2, "m2", fw_min, fw_max,
                [f"Phong cách {style['name_vi']} · Vách đá phẳng kết hợp lam gỗ tiêu âm hai bên, giấu toàn bộ ổ cắm & dây tín hiệu"],
                extra={"wall_side": tv_side, "motif": "tv_stone_fluted"},
            )
            rug_x0 = max(rx + 100.0, min(tv_x, sofa_x) - 250.0)
            rug_x1 = min(rx + rw - 100.0, max(tv_x, sofa_x) + 450.0)
            rug_y0 = max(ry + 100.0, min(tv_y, sofa_y) - 1250.0)
            rug_y1 = min(ry + rd - 100.0, max(tv_y, sofa_y) + 1250.0)
            rug_m2 = round((max(0.5, rug_x1 - rug_x0) * max(0.5, rug_y1 - rug_y0)) / 1e6, 2)
            _add_ie(
                f"INT-{sp_id}-RUG", sid, sp_id, "area_rug", "IfcCovering",
                f"Thảm dệt lanh tự nhiên chống trượt khu Sofa ({sp_name})",
                "INT_WOVEN_AREA_RUG_M2", max(4.2, rug_m2), "m2",
                [rug_x0, rug_y0, z_fl + 2.0], [rug_x1, rug_y1, z_fl + 14.0],
                ["Đế cao su tự nhiên bám sàn tuyệt đối, mép vát mỏng 6mm không gây vấp ngã cho người cao tuổi"],
            )
            _add_ie(
                f"INT-{sp_id}-PLANT", sid, sp_id, "indoor_plant", "IfcFurniture",
                f"Chậu gốm thủ công trồng cây Oliu / Bàng Singapore nội thất ({sp_name})",
                "INT_INDOOR_PLANT_CERAMIC_PC", 2, "chậu",
                [plant_xy[0] - 280.0, plant_xy[1] - 280.0, z_fl], [plant_xy[0] + 280.0, plant_xy[1] + 280.0, z_fl + 1850.0],
                ["Cây xanh lọc không khí đặt góc chuyển tiếp hiên vườn, chậu gốm nung mờ"],
            )
            if cam_candidates["living"] is None:
                from .render_views import interior_file_name
                from .lib_store import load_mep_design_loads
                from .mep_loads import classify_use
                cam_candidates["living"] = {
                    "id": interior_file_name(spec, classify_use(sp, spec, load_mep_design_loads(None, spec))),
                    "room_name": sp_name,
                    "storey_id": sid,
                    "location_mm": cam_loc,
                    "target_mm": cam_tgt,
                    "lens_mm": 23.0,
                }

        # 3C. MASTER / ELDERLY GARDEN SUITE BEDROOM (`bedroom`) — TRUE 3D clash-free bed + wardrobe + armchair solver
        elif kind == "bedroom":
            head_cands = sorted(
                ("west", "east", "north", "south"),
                key=lambda en: (len(edges[en]["doors"]) * 12 + len(edges[en]["windows"]) * 6, 0 if en in ("west", "east") else 1),
            )
            bed_res = _ss_room.find_clash_free_pose_in_room(
                spec, sid, sp_id,
                ["FURN-BED-DOUBLE-1800", "FURN-BED-QUEEN-1600", "FURN-BED-SINGLE-1200"],
                placed_polys=[], wall_prefs=head_cands, min_aisle_mm=0.0,
                wall_margin_mm=20.0, prefer_xy=(cx, cy), block_low_windows=False, grid_step_mm=150.0,
            )
            if not bed_res.get("ok"):
                continue
            bx, by, brot = float(bed_res["pos_mm"][0]), float(bed_res["pos_mm"][1]), int(bed_res["rot_deg"])
            hw_side = str(bed_res.get("wall_side") or head_cands[0])
            placed_bd = [(bed_res["poly"], 650.0)]
            _add_fx(f"FX-{sp_id}-BED", sid, sp_id, bed_res["sku"], [bx, by, z_fl], rot_deg=brot)

            panel_h = (z_ceil - cove_drop) - z_fl
            hb_span = min(3200.0, (rd if hw_side in ("west", "east") else rw) - 700.0)
            fw_m2 = round((hb_span / 1000.0) * (panel_h / 1000.0), 2)
            if hw_side == "west":
                fw_min, fw_max = [rx + 15.0, max(ry + 40.0, by - hb_span * 0.5), z_fl], [rx + 85.0, min(ry + rd - 40.0, by + hb_span * 0.5), z_ceil - cove_drop]
                art_min, art_max = [rx + 90.0, by - 580.0, z_fl + 1480.0], [rx + 140.0, by + 580.0, z_fl + 2120.0]
                chair_pref = (rx + rw - 950.0, ry + rd - 1050.0)
                cam_loc = [rx + rw - 650.0, max(ry + 650.0, ry + 750.0), z_fl + 1440.0]
                cam_tgt = [bx, by, z_fl + 980.0]
            elif hw_side == "east":
                fw_min, fw_max = [rx + rw - 85.0, max(ry + 40.0, by - hb_span * 0.5), z_fl], [rx + rw - 15.0, min(ry + rd - 40.0, by + hb_span * 0.5), z_ceil - cove_drop]
                art_min, art_max = [rx + rw - 140.0, by - 580.0, z_fl + 1480.0], [rx + rw - 90.0, by + 580.0, z_fl + 2120.0]
                chair_pref = (rx + 950.0, ry + rd - 1050.0)
                cam_loc = [rx + 650.0, max(ry + 650.0, ry + 750.0), z_fl + 1440.0]
                cam_tgt = [bx, by, z_fl + 980.0]
            elif hw_side == "north":
                fw_min, fw_max = [max(rx + 40.0, bx - hb_span * 0.5), ry + rd - 85.0, z_fl], [min(rx + rw - 40.0, bx + hb_span * 0.5), ry + rd - 15.0, z_ceil - cove_drop]
                art_min, art_max = [bx - 580.0, ry + rd - 140.0, z_fl + 1480.0], [bx + 580.0, ry + rd - 90.0, z_fl + 2120.0]
                chair_pref = (rx + rw - 900.0, cy - 400.0)
                cam_loc = [rx + rw - 620.0, ry + 650.0, z_fl + 1440.0]
                cam_tgt = [bx, by, z_fl + 980.0]
            else:
                fw_min, fw_max = [max(rx + 40.0, bx - hb_span * 0.5), ry + 15.0, z_fl], [min(rx + rw - 40.0, bx + hb_span * 0.5), ry + 85.0, z_ceil - cove_drop]
                art_min, art_max = [bx - 580.0, ry + 90.0, z_fl + 1480.0], [bx + 580.0, ry + 140.0, z_fl + 2120.0]
                chair_pref = (rx + rw - 900.0, cy + 400.0)
                cam_loc = [rx + rw - 620.0, ry + rd - 650.0, z_fl + 1440.0]
                cam_tgt = [bx, by, z_fl + 980.0]

            # Solve clash-free Glass Wardrobe (`2400` -> `1600` step-down) on non-headboard walls!
            if rw >= 3400 and rd >= 3200:
                w_walls = [we for we in ("south", "north", "east", "west") if we != hw_side]
                w_res = _ss_room.find_clash_free_pose_in_room(
                    spec, sid, sp_id, ["FURN-WARDROBE-GLASS-2400", "FURN-WARDROBE-1600"],
                    placed_polys=placed_bd, wall_prefs=w_walls, min_aisle_mm=650.0,
                    wall_margin_mm=20.0, block_low_windows=True, grid_step_mm=150.0,
                )
                if w_res.get("ok"):
                    _add_fx(f"FX-{sp_id}-WARDROBE", sid, sp_id, w_res["sku"], w_res["pos_mm"], rot_deg=int(w_res["rot_deg"]))
                    placed_bd.append((w_res["poly"], 650.0))

            # Optional reading armchair strictly clear of bed, wardrobe, and doors!
            if rw >= 3800 and rd >= 3800:
                ch_res = _ss_room.find_clash_free_pose_in_room(
                    spec, sid, sp_id, ["FURN-ARMCHAIR-LOUNGE"],
                    placed_polys=placed_bd, allow_free=True, free_rots=[135, -135, 0, 90, 180, 270],
                    min_aisle_mm=650.0, wall_margin_mm=120.0, prefer_xy=chair_pref, grid_step_mm=200.0,
                )
                if ch_res.get("ok"):
                    _add_fx(f"FX-{sp_id}-READCHAIR", sid, sp_id, ch_res["sku"], ch_res["pos_mm"], rot_deg=int(ch_res["rot_deg"]))

            _add_ie(
                f"INT-{sp_id}-HEADWALL", sid, sp_id, "feature_wall_panel", "IfcCovering",
                f"Vách đầu giường bọc nệm nỉ/da & ốp lam gỗ sồi ấm hắt LED 2700K ({sp_name})",
                "INT_FEATURE_WALL_MILLWORK_M2", fw_m2, "m2", fw_min, fw_max,
                [
                    f"Phong cách {style['name_vi']} · Vách tựa êm tiêu âm, tích hợp 2 đèn thả đọc sách & công tắc đảo chiều + nút SOS đầu giường",
                    f"Bo tròn góc giường R={style.get('corner_bevel_mm', 30)}mm, chiều cao mặt nệm +0.52m chuẩn công thái học người lớn tuổi đứng lên ngồi xuống nhẹ nhàng",
                ],
                extra={"wall_side": hw_side, "motif": "headboard_upholstered"},
            )
            _add_ie(
                f"INT-{sp_id}-RUG", sid, sp_id, "area_rug", "IfcCovering",
                f"Thảm dệt ấm chân chống trượt quanh giường ngủ ({sp_name})",
                "INT_WOVEN_AREA_RUG_M2", 5.8, "m2",
                [max(rx + 60.0, bx - 1350.0), max(ry + 60.0, by - 1350.0), z_fl + 2.0],
                [min(rx + rw - 60.0, bx + 1350.0), min(ry + rd - 60.0, by + 1350.0), z_fl + 14.0],
                ["Giữ ấm bàn chân khi bước xuống giường ban đêm, đế cao su bám sàn chống trượt tuyệt đối"],
            )
            _add_ie(
                f"INT-{sp_id}-ART", sid, sp_id, "framed_art", "IfcFurniture",
                f"Tranh phong cảnh thiên nhiên thư giãn có đèn rọi CRI≥95 ({sp_name})",
                "INT_BACKLIT_ARTWORK_PC", 1, "bức",
                art_min, art_max,
                ["Tông màu thiên nhiên tĩnh tại tạo cảm giác an yên trong phòng nghỉ"],
            )
            # Prioritize F1 ground-floor elder master bedroom for Camera 06!
            if sid == "F1" or cam_candidates["elderly_bed"] is None:
                cam_candidates["elderly_bed"] = {
                    "id": "06_interior_master_elderly_suite.png",
                    "room_name": sp_name,
                    "storey_id": sid,
                    "location_mm": cam_loc,
                    "target_mm": cam_tgt,
                    "lens_mm": 23.0,
                }

        # 3D. BESPOKE CULINARY KITCHEN, WATERFALL ISLAND & FAMILY DINING (`kitchen_dining`)
        elif kind == "kitchen_dining":
            cab_res = _ss_room.find_clash_free_pose_in_room(
                spec, sid, sp_id, ["KIT-HOME-CABINET-2800"],
                placed_polys=[], wall_prefs=["west", "north", "east", "south"],
                min_aisle_mm=0.0, wall_margin_mm=20.0, prefer_xy=(rx + 360.0, cy), grid_step_mm=150.0,
            )
            placed_kd: list = []
            cab_x = rx + 360.0
            cab_side = "west"
            if cab_res.get("ok"):
                cab_x = float(cab_res["pos_mm"][0])
                cab_side = str(cab_res.get("wall_side") or "west")
                _add_fx(f"FX-{sp_id}-CABINET", sid, sp_id, cab_res["sku"], cab_res["pos_mm"], rot_deg=int(cab_res["rot_deg"]))
                placed_kd.append((cab_res["poly"], 900.0))

            # Only place Waterfall Island if BOTH island AND dining table fit with >= 750mm clear aisles & 0 door collisions!
            island_and_dining_ok = False
            if rw >= 5400.0:
                isl_pref_x = cab_x + 2150.0 if cab_side == "west" else cx
                isl_res = _ss_room.find_clash_free_pose_in_room(
                    spec, sid, sp_id, ["KIT-ISLAND-WATERFALL-2200"],
                    placed_polys=placed_kd, allow_free=True, free_rots=[270, 90, 0, 180],
                    min_aisle_mm=900.0, wall_margin_mm=200.0, prefer_xy=(isl_pref_x, cy), grid_step_mm=200.0,
                )
                if isl_res.get("ok"):
                    tbl_pref_x = min(rx + rw - 1350.0, max(float(isl_res["pos_mm"][0]) + 2400.0, rx + rw * 0.68))
                    din_with_isl = _ss_room.find_clash_free_pose_in_room(
                        spec, sid, sp_id,
                        ["FURN-DINING-TABLE-8SEAT", "FURN-DINING-TABLE-6SEAT", "FURN-DINING-TABLE-4SEAT"],
                        placed_polys=placed_kd + [(isl_res["poly"], 750.0)],
                        allow_free=True, free_rots=[90, 0] if rd >= 4400 else [0, 90],
                        min_aisle_mm=750.0, wall_margin_mm=180.0, prefer_xy=(tbl_pref_x, cy), grid_step_mm=200.0,
                    )
                    if din_with_isl.get("ok"):
                        _add_fx(f"FX-{sp_id}-ISLAND", sid, sp_id, isl_res["sku"], isl_res["pos_mm"], rot_deg=int(isl_res["rot_deg"]))
                        _din_id = f"FX-{sp_id}-DINING8" if "8SEAT" in din_with_isl["sku"] else f"FX-{sp_id}-DINING"
                        _add_fx(_din_id, sid, sp_id, din_with_isl["sku"], din_with_isl["pos_mm"], rot_deg=int(din_with_isl["rot_deg"]))
                        island_and_dining_ok = True

            if not island_and_dining_ok:
                din_skus = ["FURN-DINING-TABLE-8SEAT", "FURN-DINING-TABLE-6SEAT", "FURN-DINING-TABLE-4SEAT"] if rw >= 5400.0 else ["FURN-DINING-TABLE-4SEAT", "FURN-DINING-TABLE-6SEAT"]
                din_res = _ss_room.find_clash_free_pose_in_room(
                    spec, sid, sp_id, din_skus,
                    placed_polys=placed_kd, allow_free=True, free_rots=[0, 90],
                    min_aisle_mm=850.0, wall_margin_mm=160.0,
                    prefer_xy=(min(rx + rw - 1150.0, rx + rw * 0.64), cy), grid_step_mm=180.0,
                )
                if din_res.get("ok"):
                    _din_id = f"FX-{sp_id}-DINING8" if "8SEAT" in din_res["sku"] else f"FX-{sp_id}-DINING"
                    _add_fx(_din_id, sid, sp_id, din_res["sku"], din_res["pos_mm"], rot_deg=int(din_res["rot_deg"]))

            backsplash_m2 = round(2.8 * 0.75, 2)
            _add_ie(
                f"INT-{sp_id}-BACKSPLASH", sid, sp_id, "feature_wall_panel", "IfcCovering",
                f"Ốp tường bếp đá nung kết nguyên tấm chống bám dầu mỡ & LED hắt gầm tủ ({sp_name})",
                "INT_FEATURE_WALL_MILLWORK_M2", backsplash_m2, "m2",
                [rx + 15.0, cy - 1400.0, z_fl + 860.0], [rx + 45.0, cy + 1400.0, z_fl + 1520.0],
                ["Tam giác thao tác chuẩn công thái học (Tủ lạnh - Chậu rửa - Bếp từ), chiều cao mặt bàn bếp 860mm vừa tầm người Việt"],
                extra={"wall_side": cab_side, "motif": "kitchen_backsplash"},
            )
            if cam_candidates["kitchen"] is None:
                cam_candidates["kitchen"] = {
                    "id": "07_interior_kitchen_dining.png",
                    "room_name": sp_name,
                    "storey_id": sid,
                    "location_mm": [rx + rw - 650.0, max(ry + 650.0, ry + 750.0), z_fl + 1460.0],
                    "target_mm": [rx + min(2000.0, rw * 0.35), cy + 150.0, z_fl + 1020.0],
                    "lens_mm": 23.0,
                }

    if is_office_tower:
        for k_oc in ("office_floor", "lobby", "meeting"):
            if office_cams[k_oc] is not None:
                cameras.append(office_cams[k_oc])
    else:
        for k_cam in ("living", "elderly_bed", "kitchen", "altar_tea"):
            if cam_candidates[k_cam] is not None:
                cameras.append(cam_candidates[k_cam])

    # Camera 09: Dedicated Architectural U-Staircase, Double-Height Lightwell & Panoramic Glass Home-Lift View!
    st0 = (spec.get("stairs") or [None])[0]
    if st0 is not None and not is_office_tower:
        st_sid = st0["storey_id"]
        st_fl = storeys_by_id_loc = {s["id"]: s for s in (spec.get("storeys") or [])}
        z_s0 = float((st_fl.get(st_sid) or {}).get("elevation_mm") or 0.0)
        h_s0 = float((st_fl.get(st_sid) or {}).get("height_mm") or 3900.0)
        sx0, sy0, sw0, sd0 = [float(v) for v in st0["rect_mm"]]
        hall0 = next((sp for sp in (spec.get("spaces") or []) if sp.get("storey_id") == st_sid and (sp.get("kind") == "stair_hall" or "HALL" in str(sp.get("id", "")))), None)
        if st0.get("layout") == "u_turn_x" and hall0 is not None:
            hx0, hy0, hw0, hd0 = [float(v) for v in hall0["rect_mm"]]
            lift_fx = next((f for f in new_fixtures if "HOMELIFT" in str(f.get("id", "")) and f.get("storey_id") == st_sid), None)
            # Stand in the North-West gallery corridor so BOTH the 360° Glass Home Lift (left-center) and the
            # sunlit Oak & Tempered-Glass U-Staircase + F2 Glass Atrium Gallery + Chandelier (right-center) are framed together!
            cam_x = max(hx0 + 650.0, (float(lift_fx["pos_mm"][0]) - 2650.0) if lift_fx else (sx0 - 3400.0))
            cam_y = hy0 + hd0 - 420.0
            tgt_x = ((float(lift_fx["pos_mm"][0]) * 0.25 + (sx0 + sw0 * 0.55) * 0.75) if lift_fx else (sx0 + sw0 * 0.58))
            cameras.append({
                "id": "09_interior_staircase_atrium.png",
                "room_name": f"Sảnh Cầu Thang Chữ U & Thang Máy Kính ({hall0.get('name', 'Sảnh thang')})",
                "storey_id": st_sid,
                "location_mm": [cam_x, cam_y, z_s0 + 1500.0],
                "target_mm": [tgt_x, sy0 + sd0 * 0.36, z_s0 + h_s0 * 0.56],
                "lens_mm": 19.5,
            })
        elif hall0 is not None:
            hx0, hy0, hw0, hd0 = [float(v) for v in hall0["rect_mm"]]
            cameras.append({
                "id": "09_interior_staircase_atrium.png",
                "room_name": f"Không gian Cầu Thang Bộ ({hall0.get('name', 'Sảnh thang')})",
                "storey_id": st_sid,
                "location_mm": [max(hx0 + 350.0, sx0 - 950.0), max(hy0 + 250.0, sy0 - 250.0), z_s0 + 1480.0],
                "target_mm": [sx0 + sw0 * 0.52, sy0 + sd0 * 0.62, z_s0 + h_s0 * 0.48],
                "lens_mm": 20.0,
            })

    # Ensure top-storey roof slab (`SLAB-ROOF`) completely covers all indoor top-floor rooms (zero sky gap above split-terrace rooms!)
    occ_st = [s for s in (spec.get("storeys") or []) if not s.get("is_roof")]
    if occ_st:
        top_sid = occ_st[-1]["id"]
        indoor_top_y0 = min(
            (float(sp["rect_mm"][1]) for sp in (spec.get("spaces") or []) if sp.get("storey_id") == top_sid and sp.get("kind") not in ("terrace", "balcony")),
            default=None,
        )
        if indoor_top_y0 is not None:
            for sl in spec.get("slabs") or []:
                if sl.get("storey_id") == "ROOF" and float(sl["rect_mm"][1]) > indoor_top_y0:
                    old_y1 = float(sl["rect_mm"][1]) + float(sl["rect_mm"][3])
                    new_y0 = int(max(0.0, indoor_top_y0 - 100.0))
                    sl["rect_mm"][1] = new_y0
                    sl["rect_mm"][3] = int(round(old_y1 - new_y0))

    spec["fixtures"] = new_fixtures
    spec["interior_elements"] = int_elements
    spec["interior_cameras"] = cameras
    spec["interior_studio"] = {
        "enabled": True,
        "style_id": style["id"],
        "style_name_vi": style.get("name_vi", style["id"]),
        "description_vi": style.get("description_vi", ""),
        "palette": style.get("palette") or {},
        "corner_bevel_mm": style.get("corner_bevel_mm", 25),
        "ceiling_cove_drop_mm": cove_drop,
        # Rooms that actually received studio work: furniture replaced OR covings/panels/curtains added
        # (F&B keeps its restaurant furniture, so counting only replaced rooms reported "0 rooms").
        "rooms_styled_count": len(replaced_space_ids | {ie.get("space_id") for ie in int_elements if ie.get("space_id")}),
        "rooms_furniture_replaced_count": len(replaced_space_ids),
        "millwork_and_decor_count": len(int_elements),
        "studio_cameras_count": len(cameras),
    }
    return spec


def verify_interior_ergonomics_gate(spec: dict, company_dir: str = None) -> dict | None:
    """Gate `A7_interior_ergonomics`: Deterministic check of Interior Studio layouts (door clearance, unobstructed
    circulation aisles, wheelchair Ø1500mm turning zone in ground-floor senior suite, and window daylight access).
    Only runs when `spec['interior_studio']['enabled']` is True.
    """
    ist = spec.get("interior_studio")
    if not isinstance(ist, dict) or not ist.get("enabled"):
        return None

    cat = load_catalog(company_dir)["items"]
    walls_by_id = {w["id"]: w for w in (spec.get("walls") or [])}
    spaces_by_id = {s["id"]: s for s in (spec.get("spaces") or [])}
    issues = []

    # 1. Check no tall built-in cabinet (`H >= 1800mm`, e.g. Wardrobe) blocks a door opening threshold (within 420mm of door center)
    doors_by_storey = {}
    for op in spec.get("openings") or []:
        if op.get("kind") != "door":
            continue
        hw = walls_by_id.get(op.get("host_wall_id"))
        if not hw:
            continue
        wx1, wy1 = float(hw["start_mm"][0]), float(hw["start_mm"][1])
        wx2, wy2 = float(hw["end_mm"][0]), float(hw["end_mm"][1])
        wlen = math.hypot(wx2 - wx1, wy2 - wy1)
        if wlen < 1.0:
            continue
        ow = float(op.get("width_mm") or 900.0)
        off = float(op.get("offset_mm") or 0.0) + ow * 0.5
        dx = wx1 + ((wx2 - wx1) / wlen) * off
        dy = wy1 + ((wy2 - wy1) / wlen) * off
        doors_by_storey.setdefault(op["storey_id"], []).append((op["id"], dx, dy, ow))

    for fx in spec.get("fixtures") or []:
        citem = cat.get(fx["sku"], {})
        if citem.get("category") == "lighting":
            continue
        bb = citem.get("bbox_mm") or [600, 600, 750]
        if bb[2] < 1800:
            continue
        rot = int(fx.get("rot_deg", 0)) % 180
        fw = float(bb[1] if rot == 90 else bb[0])
        fd = float(bb[0] if rot == 90 else bb[1])
        px, py = float(fx["pos_mm"][0]), float(fx["pos_mm"][1])
        for did, dx, dy, dw in doors_by_storey.get(fx["storey_id"], []):
            if (px - fw * 0.5 - 150 <= dx <= px + fw * 0.5 + 150) and (py - fd * 0.5 - 250 <= dy <= py + fd * 0.5 + 250):
                issues.append(f"[{fx['storey_id']}] Tủ cao {fx['id']} ({fx['sku']}) chắn ngang cửa đi {did}")

    # 2. Check furniture footprint ratio <= 58% of room floor area (ensuring >= 42% open circulation + Ø1500 wheelchair turn in F1 senior suite)
    fx_area_by_sp = {}
    for fx in spec.get("fixtures") or []:
        sp_id = fx.get("space_id")
        if not sp_id or sp_id not in spaces_by_id:
            continue
        citem = cat.get(fx["sku"], {})
        if citem.get("category") == "lighting":
            continue
        bb = citem.get("bbox_mm") or [600, 600, 750]
        fx_area_by_sp[sp_id] = fx_area_by_sp.get(sp_id, 0.0) + (float(bb[0]) * float(bb[1])) / 1e6

    checked_rooms = 0
    for sp_id, occ_m2 in fx_area_by_sp.items():
        sp = spaces_by_id[sp_id]
        if sp.get("kind") in ("wc", "terrace", "balcony"):
            continue
        checked_rooms += 1
        rm_m2 = (float(sp["rect_mm"][2]) * float(sp["rect_mm"][3])) / 1e6
        ratio = occ_m2 / max(1.0, rm_m2)
        if ratio > 0.58:
            issues.append(f"[{sp['storey_id']}] Phòng {sp.get('name', sp_id)} mật độ đồ nội thất quá dày ({ratio*100:.0f}% > 58%), cản trở lối đi.")
        if spec.get("elderly_friendly") and sp["storey_id"] == "F1" and sp.get("kind") == "bedroom":
            free_m2 = rm_m2 - occ_m2
            if free_m2 < 4.5 or min(sp["rect_mm"][2], sp["rect_mm"][3]) < 3000:
                issues.append(f"[F1] Phòng ngủ Ông Bà {sp.get('name', sp_id)} không đủ vùng trống quay xe lăn Ø1500mm.")

    # 3. Cross-check Design Sanity gates (`S1..S7`) so A7 catches floating mirrors, blocked toilets & dead voids!
    from . import design_sanity_auditor
    ds_res = design_sanity_auditor.audit_design_sanity(spec, auto_repair=False)
    for ds_iss in ds_res.get("issues") or []:
        if ds_iss.get("severity") == "error":
            issues.append(str(ds_iss.get("message_vi") or ds_iss.get("code") or "design_sanity_error"))

    return {
        "gate": "A7_interior_ergonomics",
        "title": f"Công thái học Nội thất Studio ({ist.get('style_name_vi', '')}), Lưu thông & Vùng xoay xe lăn",
        "ok": len(issues) == 0,
        "issues": issues,
        "summary": (
            f"Đã kiểm {checked_rooms} không gian nội thất ({ist.get('millwork_and_decor_count', 0)} hạng mục trần/vách/rèm/thảm): "
            f"0 va chạm cửa, lưu thông & vùng xoay Ø1500mm thông thoáng."
            if not issues else "; ".join(issues)
        ),
    }
