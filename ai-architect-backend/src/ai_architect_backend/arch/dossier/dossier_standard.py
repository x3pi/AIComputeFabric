"""Canonical 4-Part Vietnamese OpenBIM Construction Dossier Standard (`VN_DOSSIER_STANDARD_V1` / Multi-Typology).

Separates:
1. **Standard Required Package Structure** (derived from `ho-so-mau/HO_SO_1..4_1526` & TCVN/QCVN norms):
   4-discipline A3 Landscape structure (`KT`, `KC`, `MEP`, `DT`) + unified Master Dossier (`Ho_So_Tron_Bo_A3.pdf`),
   title blocks, TOCs, graphic legends, cross-references, and `Null != 0` / `Decimal VND` safety invariants.
2. **Dynamic Building Typology & Technical Parameter Profile (`derive_project_dossier_profile`)**:
   Resolves each building's actual storey count, grid axes, roof system, structural materials/grades,
   foundation type, stairs, balconies/cantilevers, WCs, wastewater mode, water supply mode, HVAC,
   and 1-phase vs 3-phase electrical parameters from `design_spec.json` — strictly preventing
   single-building hardcoding or phantom sheet fabrication.
"""
from __future__ import annotations

from collections import Counter
from typing import Any

# Clean-room validation list: third-party sample brand tokens must never leak into generated outputs.
FORBIDDEN_BRAND_TOKENS: tuple[str, ...] = ("dathouzz", "dathouzz.vn", "0937")

MASTER_PARITY_MAX_SCORE: float = 15.0

CONCRETE_EQUIV_MAC: dict[str, str] = {
    "B12.5": "M150",
    "B15": "M200",
    "B20": "M250",
    "B22.5": "M300",
    "B25": "M350",
    "B30": "M400",
    "B35": "M450",
    "B40": "M500",
}

FOUNDATION_LABELS_VI: dict[str, str] = {
    "pad": "Móng đơn BTCT",
    "pile": "Móng cọc / Đài cọc BTCT",
    "strip": "Móng băng BTCT",
    "raft": "Móng bè BTCT",
}

DISCIPLINE_SPECS: dict[str, dict[str, Any]] = {
    "KT": {
        "part_no": 1,
        "agent_id": "agent_kt",
        "name_vi": "Hồ sơ Kiến trúc (KT)",
        "pdf_rel_path": "drawings/Ho_So_Ban_Ve_Kien_Truc_A3.pdf",
        "max_score": 25.0,
        "required_groups": ["G0", "G1", "G2", "G3", "G4", "G5"],
        # Core sheets universal to every building typology
        "core_sheet_kinds": [
            "COVER_TOC",
            "LEGEND_SYMBOLS",
            "AXON_VIEW",
            "PLAN_COLOR",
            "SITE_PLAN",
            "ARCH",
            "ISO",
            "FURN",
            "WALL",
            "TILE",
            "DOOR",
            "CEIL",
            "FURN_SCHED",
            "ROOF",
            "ELEV",
            "WALL_SEC",
            "SECTION",
            "WP_ROOF",
            "WP_PLINTH",
            "CEIL_DETAIL",
            "OPENING_SCHED",
        ],
        # Legacy full list kept for reference compatibility; dynamic grading uses `resolve_expected_sheet_kinds`
        "required_sheet_kinds": [
            "COVER_TOC",
            "LEGEND_SYMBOLS",
            "AXON_VIEW",
            "PLAN_COLOR",
            "SITE_PLAN",
            "ARCH",
            "ISO",
            "FURN",
            "WALL",
            "TILE",
            "DOOR",
            "CEIL",
            "FURN_SCHED",
            "ROOF",
            "ELEV",
            "WALL_SEC",
            "SECTION",
            "WC_PLAN_3D",
            "WC_WALLS",
            "STAIR_PLAN",
            "STAIR_SEC",
            "STAIR_STEP",
            "STAIR_3D",
            "RAILING_STEPS",
            "WP_WC",
            "WP_ROOF",
            "WP_BALCONY",
            "WP_PLINTH",
            "CEIL_DETAIL",
            "OPENING_SCHED",
            "OPENING_DETAIL",
        ],
        "required_tcvn_tokens": ["TCVN 5671", "KT-01", "KT-02", "MẶT BẰNG KIẾN TRÚC", "MẶT ĐỨNG", "MẶT CẮT"],
    },
    "KC": {
        "part_no": 2,
        "agent_id": "agent_kc",
        "name_vi": "Hồ sơ Kết cấu (KC)",
        "pdf_rel_path": "drawings/Ho_So_Ban_Ve_Ket_Cau_A3.pdf",
        "max_score": 25.0,
        "required_groups": ["S0", "S1", "S2", "S3", "S4", "S5", "S6"],
        "core_sheet_kinds": [
            "COVER_TOC",
            "GENERAL_NOTES",
            "GUIDE_TABLES",
            "FRAME_3D",
            "FOUND_PLAN",
            "TIE_BEAM_SECS",
            "FOUND_3D",
            "FOOTING_DETAIL",
            "FOOTING_REBAR_3D",
            "COL_PLAN",
            "COL_SEC_MATRIX",
            "COL_ELEV",
            "BEAM_SLAB_SEC_CARDS",
            "BEAM_DETAIL",
            "LINTEL_STIFFENER",
            "BBS_PAGE",
            "SUMMARY_DASHBOARD",
        ],
        "required_sheet_kinds": [
            "COVER_TOC",
            "GENERAL_NOTES",
            "GUIDE_TABLES",
            "FRAME_3D",
            "FOUND_PLAN",
            "TIE_BEAM_SECS",
            "FOUND_3D",
            "FOOTING_DETAIL",
            "FOOTING_REBAR_3D",
            "COL_PLAN",
            "COL_SEC_MATRIX",
            "COL_ELEV",
            "FLOOR_FRAMING",
            "FLOOR_SLAB_REBAR",
            "BEAM_SLAB_SEC_CARDS",
            "BEAM_DETAIL",
            "CANTILEVER_DETAIL",
            "STAIR_SECTIONS",
            "STAIR_PLAN",
            "LINTEL_STIFFENER",
            "SEPTIC_RC",
            "BBS_PAGE",
            "SUMMARY_DASHBOARD",
        ],
        "roof_kinds_one_of": [("ROOF_FLAT_RC",), ("ROOF_STEEL_PLAN", "ROOF_STEEL_DETAILS")],
        "required_tcvn_tokens": ["TCVN 5572", "KC-00", "KC-01", "MẶT BẰNG ĐỊNH VỊ MÓNG", "BẢNG THỐNG KÊ CỐT THÉP"],
    },
    "MEP": {
        "part_no": 3,
        "agent_id": "agent_mep",
        "name_vi": "Hồ sơ Điện - Nước & ĐHKK (MEP)",
        "pdf_rel_path": "drawings/Ho_So_Ban_Ve_Dien_Nuoc_MEP_A3.pdf",
        "max_score": 20.0,
        "required_groups": [
            "E_COVER",
            "E_CALC",
            "E_LIGHT",
            "E_POWER",
            "E_ELV",
            "E_EARTH",
            "E_DETAIL",
            "M_HVAC",
            "P_COVER",
            "P_CALC",
            "P_SCHEMATIC",
            "P_PLANS",
            "P_WC",
            "P_DETAILS",
        ],
        "core_sheet_kinds": [
            "E_COVER",
            "E_SYMBOLS",
            "E_SLD",
            "E_PANEL_SCHED",
            "E_RISER",
            "E_CALC_LOAD",
            "E_3D_XRAY",
            "E_LIGHT_PLAN",
            "E_LIGHT_DIM",
            "E_POWER_PLAN",
            "E_POWER_DIM",
            "E_STANDBY_POWER",
            "E_ELV_PLAN",
            "E_ELV_SCHEMATIC",
            "E_EARTHING_PLAN",
            "E_LIGHTNING_PLAN",
            "E_LIGHTNING_DETAIL",
            "E_INSTALL_12",
            "E_SCHEDULE",
            "P_COVER",
            "P_SYMBOLS",
            "P_HYDRAULIC_CALC",
            "P_DRAIN_SCHEMATIC",
            "P_DRAIN_PLAN",
            "P_SUPPLY_SCHEMATIC",
            "P_SUPPLY_PLAN",
            "P_MANHOLE_DRAIN_DETAIL",
            "P_PIPE_SLEEVE_DETAIL",
            "P_SCHEDULE",
            "P_INSTALL_DETAIL",
        ],
        "required_sheet_kinds": [
            "E_COVER",
            "E_SYMBOLS",
            "E_SLD",
            "E_PANEL_SCHED",
            "E_RISER",
            "E_CALC_LOAD",
            "E_3D_XRAY",
            "E_LIGHT_PLAN",
            "E_LIGHT_DIM",
            "E_POWER_PLAN",
            "E_POWER_DIM",
            "E_STANDBY_POWER",
            "E_ELV_PLAN",
            "E_ELV_SCHEMATIC",
            "E_EARTHING_PLAN",
            "E_LIGHTNING_PLAN",
            "E_LIGHTNING_DETAIL",
            "E_INSTALL_12",
            "E_SCHEDULE",
            "M_COVER",
            "M_PLAN",
            "M_SCHEDULE",
            "M_3D_ISO",
            "P_COVER",
            "P_SYMBOLS",
            "P_HYDRAULIC_CALC",
            "P_DRAIN_SCHEMATIC",
            "P_DRAIN_PLAN",
            "P_SUPPLY_SCHEMATIC",
            "P_SUPPLY_PLAN",
            "P_WC_DETAIL",
            "P_MANHOLE_DRAIN_DETAIL",
            "P_PIPE_SLEEVE_DETAIL",
            "P_SEPTIC_DETAIL",
            "P_SCHEDULE",
            "P_INSTALL_DETAIL",
            "P_ROOF_TANK_SOLAR",
        ],
        "required_tcvn_tokens": ["TCVN 9206", "TCVN 4513", "ME-00-01", "ME-01-03", "ME-04-03", "P-00-02", "P-00-03"],
    },
    "DT": {
        "part_no": 4,
        "agent_id": "agent_dt",
        "name_vi": "Hồ sơ Dự toán & Vật tư (DT)",
        "pdf_rel_path": "cost/Ho_So_Du_Toan_A3.pdf",
        "max_score": 15.0,
        "required_groups": ["D0", "D1", "D2", "D3"],
        "core_sheet_kinds": [
            "DT_COVER_TOC",
            "DT_SUMMARY_DASHBOARD",
            "DT_DETAILED_BOQ",
            "DT_PRINCIPAL_MATERIALS",
        ],
        "required_sheet_kinds": [
            "DT_COVER_TOC",
            "DT_SUMMARY_DASHBOARD",
            "DT_DETAILED_BOQ",
            "DT_PRINCIPAL_MATERIALS",
        ],
        "required_tcvn_tokens": ["DT-00", "DT-01", "SOURCES.LOCK", "BẢNG TỔNG HỢP DỰ TOÁN", "BẢNG VẬT TƯ CHỦ YẾU"],
    },
}

VN_DOSSIER_STANDARD_V1: dict[str, Any] = {
    "schema": "vn_dossier_standard.v2_multi_typology",
    "legacy_schema": "vn_dossier_standard.v1",
    "paper": "A3_LANDSCAPE",
    "page_size_pt": (1190.55, 841.89),
    "disciplines": DISCIPLINE_SPECS,
    "master_parity_max_score": MASTER_PARITY_MAX_SCORE,
    "total_max_score": sum(float(v["max_score"]) for v in DISCIPLINE_SPECS.values()) + MASTER_PARITY_MAX_SCORE,
    "forbidden_brand_tokens": FORBIDDEN_BRAND_TOKENS,
}


def evaluate_clean_room_white_label(text: str) -> list[str]:
    """Return any forbidden third-party brand tokens found in `text` (case-insensitive)."""
    low = str(text or "").lower()
    return [tok for tok in FORBIDDEN_BRAND_TOKENS if tok in low]


def _extract_concrete_code_and_label(spec: dict[str, Any]) -> tuple[str, str, str]:
    sdet = spec.get("structural_detailing") or {}
    pres = spec.get("structural_presize") or {}
    assump = pres.get("assumptions") or {}
    ov = (spec.get("engineering_overrides") or {}).get("structure") or {}
    raw = str(
        sdet.get("concrete_grade")
        or ov.get("concrete_grade")
        or assump.get("concrete")
        or spec.get("concrete_grade")
        or "B25"
    ).strip()
    up = raw.upper()
    code = "B25"
    for k in ("B40", "B35", "B30", "B25", "B22.5", "B20", "B15", "B12.5"):
        if k in up:
            code = k
            break
    mac = CONCRETE_EQUIV_MAC.get(code, "M350")
    disp = f"{code} ({mac})" if mac not in up else raw
    return code, mac, disp


def _extract_grid_axis_labels(spec: dict[str, Any]) -> tuple[list[str], list[str]]:
    grids = spec.get("grids") or {}

    def _labels(raw_axes: list[dict[str, Any]], fallback: list[str]) -> list[str]:
        if not raw_axes:
            return list(fallback)
        ordered = sorted(
            [a for a in raw_axes if isinstance(a, dict) and str(a.get("label") or "").strip()],
            key=lambda a: float(a.get("coord_mm") if a.get("coord_mm") is not None else (a.get("pos_mm") or 0.0)),
        )
        out = [str(a["label"]).strip() for a in ordered]
        return out if len(out) >= 2 else list(fallback)

    return _labels(grids.get("x_axes") or [], ["A", "B"]), _labels(grids.get("y_axes") or [], ["1", "2"])


def derive_project_dossier_profile(spec: dict[str, Any]) -> dict[str, Any]:
    """Derive a 100% spec-driven building typology & technical parameter profile for dossier standardization.

    Prevents single-building (`ho-so-mau`) hardcoding by inspecting actual architectural, structural,
    and MEP entities/parameters of the target project.
    """
    from ..drawings_2d import opening_schedule_rows
    from ..lib_store import load_catalog
    from ..struct_detailing import detect_roof_struct_mode

    site = spec.get("site") or {}
    ext = spec.get("exterior") or {}
    brief = spec.get("brief") or {}
    eng_ov = spec.get("engineering_overrides") or {}
    struct_ov = eng_ov.get("structure") or {}
    mep_ov = eng_ov.get("mep") or {}

    btype = str(
        spec.get("house_type")
        or brief.get("houseType")
        or spec.get("typology_id")
        or spec.get("building_type")
        or "townhouse"
    ).strip().lower()
    mixed_use = bool(spec.get("mixed_use")) or any(
        tok in btype for tok in ("shophouse", "fnb", "commercial", "office", "hotel", "can-ho", "nha-tro")
    )

    storeys = [s for s in (spec.get("storeys") or []) if isinstance(s, dict)]
    occ_storeys = sorted(
        [
            s for s in storeys
            if not s.get("is_roof") and not str(s.get("id", "")).upper().startswith("R")
        ],
        key=lambda s: float(s.get("elevation_mm") or 0.0),
    )
    occ_ids = [str(s.get("id") or f"F{i + 1}") for i, s in enumerate(occ_storeys)]
    n_occ = max(1, len(occ_storeys))
    is_single_storey = n_occ <= 1

    # Dynamic grid axis spans (never hardcode A-B / 1-5)
    x_labels, y_labels = _extract_grid_axis_labels(spec)
    front_axis_span = f"{x_labels[0]}-{x_labels[-1]}"
    rear_axis_span = f"{x_labels[-1]}-{x_labels[0]}"
    right_axis_span = f"{y_labels[0]}-{y_labels[-1]}"
    left_axis_span = f"{y_labels[-1]}-{y_labels[0]}"

    # Plinth & entry steps
    raw_plinth = (
        site.get("plinth_height_mm")
        if site.get("plinth_height_mm") is not None
        else ext.get("plinth_height_mm")
    )
    front_sb_mm = float(site.get("front_setback_mm") or 0.0)
    if raw_plinth is not None:
        plinth_mm = max(0, int(round(float(raw_plinth))))
    elif "container" in btype or "tien-che" in btype or "warehouse" in btype:
        plinth_mm = 300
    elif mixed_use and front_sb_mm < 300.0:
        plinth_mm = 150
    else:
        plinth_mm = 450
    step_cnt = max(1, int(round(plinth_mm / 150.0))) if plinth_mm > 0 else 1
    step_riser_mm = max(100, int(round(plinth_mm / step_cnt))) if plinth_mm > 0 else 150

    # True architectural spaces & openings
    spaces = [sp for sp in (spec.get("spaces") or []) if isinstance(sp, dict)]
    fixtures = [fx for fx in (spec.get("fixtures") or []) if isinstance(fx, dict)]

    wc_spaces = [
        sp for sp in spaces
        if sp.get("rect_mm")
        and any(
            tok in f"{sp.get('kind', '')} {sp.get('id', '')} {sp.get('name', '')}".lower()
            for tok in ("wc", "bath", "toilet", "restroom", "vệ sinh")
        )
    ]
    if spec.get("has_wc") is False:
        has_wc = False
    else:
        has_wc = bool(wc_spaces)

    raw_stairs = [
        st for st in (spec.get("stairs") or [])
        if isinstance(st, dict) and st.get("rect_mm")
    ]
    if spec.get("has_stairs") is False:
        has_stairs = False
    else:
        has_stairs = len(raw_stairs) > 0

    has_elevator = bool(spec.get("has_elevator") or spec.get("lifts")) or any(
        any(tok in f"{sp.get('kind', '')} {sp.get('name', '')}".lower() for tok in ("lift", "elevator", "thang máy"))
        for sp in spaces
    )

    balcony_spaces = [
        sp for sp in spaces
        if any(
            tok in f"{sp.get('kind', '')} {sp.get('name', '')}".lower()
            for tok in ("balcony", "loggia", "terrace", "ban công", "lô gia", "sân thượng")
        )
    ]
    balc_overhang_m = float(((site.get("planning_compliance") or {}).get("actual_balcony_overhang_m")) or 0.0)
    if spec.get("has_balcony") is not None:
        has_balcony = bool(spec.get("has_balcony"))
    elif ext.get("has_balcony") is not None:
        has_balcony = bool(ext.get("has_balcony"))
    else:
        has_balcony = bool(balcony_spaces) or balc_overhang_m > 0.05

    has_louvers = bool(spec.get("parametric_louvers"))

    gate_style = str(ext.get("gate_style") or "").lower()
    if spec.get("has_gate_fence") is not None:
        has_gate_fence = bool(spec.get("has_gate_fence"))
    elif gate_style == "open-none" and not spec.get("vn_gate_fence"):
        has_gate_fence = False
    else:
        has_gate_fence = bool(spec.get("vn_gate_fence") or spec.get("landscape_elements") or front_sb_mm >= 600.0)

    # Roof & Slabs
    sdet = spec.get("structural_detailing") or {}
    roof_detail = sdet.get("roof_struct_detail") or {}
    if "is_steel_framed_roof" in roof_detail:
        is_steel_roof = bool(roof_detail.get("is_steel_framed_roof"))
        roof_label = str(roof_detail.get("roof_label") or "")
    else:
        is_steel_roof, roof_label = detect_roof_struct_mode(spec)
    if not roof_label:
        _, roof_label = detect_roof_struct_mode(spec)

    slabs = [sl for sl in (spec.get("slabs") or []) if isinstance(sl, dict)]
    elev_non_roof_slabs = [
        sl for sl in slabs
        if sl.get("elevated") is not False and not str(sl.get("storey_id", "")).upper().startswith("R")
    ]
    roof_rc_slabs = [
        sl for sl in slabs
        if sl.get("elevated") is not False and str(sl.get("storey_id", "")).upper().startswith("R")
    ]
    if spec.get("has_rc_roof_slab") is not None:
        has_rc_roof_slab = bool(spec.get("has_rc_roof_slab"))
    elif any(tok in btype for tok in ("tien-che", "container", "warehouse", "industrial")) and is_steel_roof:
        has_rc_roof_slab = False
    elif is_single_storey and is_steel_roof and not spec.get("force_rc_ceiling_slab"):
        # 1-storey pitched/steel roof houses (Nhà cấp 4 / Nhà vườn mái Thái / Nhà tiền chế) use roof ring-beams + truss/purlins unless an RC ceiling slab is explicitly forced
        has_rc_roof_slab = False
    else:
        has_rc_roof_slab = bool(roof_rc_slabs) or (not is_steel_roof)

    has_elevated_rc_floor_slabs = (n_occ >= 2) or bool(elev_non_roof_slabs)
    has_any_suspended_rc_slab = has_elevated_rc_floor_slabs or has_rc_roof_slab

    if spec.get("has_cantilever") is not None:
        has_cantilever = bool(spec.get("has_cantilever"))
    else:
        has_cantilever = has_balcony or (not is_single_storey and has_any_suspended_rc_slab)

    # Structural materials, wall/slab thicknesses, and foundation type
    c_code, c_mac, c_disp = _extract_concrete_code_and_label(spec)
    steel_grade = str(sdet.get("steel_grade") or struct_ov.get("steel_grade") or "CB400-V").upper()
    stirrup_grade = str(sdet.get("stirrup_grade") or struct_ov.get("stirrup_grade") or "CB240-T").upper()

    elev_thks = [int(round(float(sl.get("thickness_mm") or 120))) for sl in (elev_non_roof_slabs + roof_rc_slabs)]
    gnd_thks = [int(round(float(sl.get("thickness_mm") or 100))) for sl in slabs if sl.get("elevated") is False]
    typical_slab_thk_mm = Counter(elev_thks).most_common(1)[0][0] if elev_thks else 120
    ground_slab_thk_mm = Counter(gnd_thks).most_common(1)[0][0] if gnd_thks else 100

    walls = [w for w in (spec.get("walls") or []) if isinstance(w, dict)]
    ext_w_thks = [int(round(float(w.get("thickness_mm") or 200))) for w in walls if w.get("is_exterior")]
    int_w_thks = [int(round(float(w.get("thickness_mm") or 100))) for w in walls if not w.get("is_exterior")]
    all_w_thks = [int(round(float(w.get("thickness_mm") or 200))) for w in walls]
    ext_wall_thk_mm = (
        Counter(ext_w_thks).most_common(1)[0][0]
        if ext_w_thks
        else (max(all_w_thks) if all_w_thks else 200)
    )
    int_wall_thk_mm = (
        Counter(int_w_thks).most_common(1)[0][0]
        if int_w_thks
        else (min(all_w_thks) if all_w_thks else 100)
    )

    footings = [f for f in (spec.get("footings") or []) if isinstance(f, dict)]
    raw_ftype = str(
        struct_ov.get("foundation_type")
        or spec.get("foundation_type")
        or (footings[0].get("foundation_type") if footings else "")
        or "pad"
    ).strip().lower()
    if "pile" in raw_ftype or "cọc" in raw_ftype or "coc" in raw_ftype:
        foundation_type = "pile"
    elif "strip" in raw_ftype or "băng" in raw_ftype or "bang" in raw_ftype:
        foundation_type = "strip"
    elif "raft" in raw_ftype or "bè" in raw_ftype or "mat" in raw_ftype:
        foundation_type = "raft"
    else:
        foundation_type = "pad"

    # Wastewater / Septic mode
    raw_ww = str(
        mep_ov.get("wastewater_mode")
        or spec.get("wastewater_mode")
        or ("septic_rc" if has_wc else "none")
    ).strip().lower()
    if not has_wc or raw_ww in ("none", "no_wc"):
        wastewater_mode = "none"
    elif raw_ww in ("municipal", "municipal_sewer", "central_wwtp"):
        wastewater_mode = "municipal_sewer"
    elif raw_ww in ("composite", "precast", "precast_composite"):
        wastewater_mode = "precast_composite"
    else:
        wastewater_mode = "septic_rc"
    has_rc_septic = has_wc and (wastewater_mode == "septic_rc")
    has_any_septic = has_wc and (wastewater_mode in ("septic_rc", "precast_composite"))

    # Water supply & roof tank / solar heater
    raw_ws = str(
        mep_ov.get("water_supply_mode")
        or spec.get("water_supply_mode")
        or "tank_gravity_booster"
    ).strip().lower()
    has_roof_tank = (
        has_wc
        and raw_ws not in ("direct_municipal", "underground_booster", "none")
        and (spec.get("has_roof_tank") is not False)
    )
    has_solar_heater = has_roof_tank and (spec.get("has_solar_heater") is not False)

    plumb_rep = spec.get("plumbing_hydraulic_report") or {}
    t3_plumb = plumb_rep.get("table3_tanks_pumps") or plumb_rep.get("tbl3") or {}
    wsys = spec.get("mep_water_system") or {}
    roof_tank_l = int(
        t3_plumb.get("roof_tank_l")
        or ((wsys.get("roof_tank") or {}).get("specs") or {}).get("capacity_l")
        or (1000 if is_single_storey else max(1500, n_occ * 500))
    )
    ug_tank_l = int(
        t3_plumb.get("underground_tank_l")
        or ((wsys.get("underground_tank") or {}).get("specs") or {}).get("capacity_l")
        or (1500 if is_single_storey else max(2500, n_occ * 800))
    )

    # Electrical supply phases (1-phase 220V vs 3-phase 380/220V)
    esch = spec.get("elec_schedule") or {}
    raw_phases = mep_ov.get("elec_phases") or spec.get("elec_phases") or esch.get("supply_phases")
    tot_inst_kw = float(esch.get("total_installed_kw") or 0.0)
    tot_calc_kw = float(esch.get("total_calc_kw") or (tot_inst_kw * 0.65))
    sup_str_low = str(esch.get("supply_system") or "").lower()
    if raw_phases in (1, "1", "1P", "1p"):
        elec_phases = 1
    elif raw_phases in (3, "3", "3P", "3p"):
        elec_phases = 3
    elif "1 pha" in sup_str_low or "220v - 1p" in sup_str_low:
        elec_phases = 1
    elif is_single_storey and not mixed_use and not has_elevator and (tot_calc_kw <= 11.5 or tot_inst_kw <= 16.5):
        elec_phases = 1
    else:
        elec_phases = 3

    # HVAC mode
    raw_hvac = str(mep_ov.get("hvac_mode") or spec.get("hvac_mode") or "split_inverter").strip().lower()
    if raw_hvac in ("none", "natural_only", "disabled") or spec.get("has_hvac") is False:
        has_hvac = False
    else:
        has_hvac = True

    # Openings & clustered counts
    from .arch_details import cluster_unique_stairs, cluster_unique_wcs

    cat_items = (load_catalog() or {}).get("items") or {}
    op_rows = opening_schedule_rows(spec, cat_items)
    wcs = cluster_unique_wcs(spec, allow_synthetic_fallback=False) if has_wc else []
    stairs = cluster_unique_stairs(spec, allow_synthetic_fallback=False) if has_stairs else []

    return {
        "building_type": btype,
        "mixed_use": mixed_use,
        "occupied_storey_ids": occ_ids,
        "occupied_storey_count": n_occ,
        "is_single_storey": is_single_storey,
        "x_axis_labels": x_labels,
        "y_axis_labels": y_labels,
        "front_axis_span": front_axis_span,
        "rear_axis_span": rear_axis_span,
        "right_axis_span": right_axis_span,
        "left_axis_span": left_axis_span,
        "plinth_height_mm": plinth_mm,
        "entry_step_count": step_cnt,
        "entry_step_riser_mm": step_riser_mm,
        "has_wc": has_wc,
        "wc_cluster_count": len(wcs),
        "has_stairs": has_stairs,
        "stair_cluster_count": len(stairs),
        "has_elevator": has_elevator,
        "has_balcony": has_balcony,
        "has_louvers": has_louvers,
        "has_cantilever": has_cantilever,
        "has_gate_fence": has_gate_fence,
        "is_steel_roof": is_steel_roof,
        "roof_label": roof_label,
        "has_elevated_rc_floor_slabs": has_elevated_rc_floor_slabs,
        "has_rc_roof_slab": has_rc_roof_slab,
        "has_any_suspended_rc_slab": has_any_suspended_rc_slab,
        "concrete_code": c_code,
        "concrete_equiv_mac": c_mac,
        "concrete_display": c_disp,
        "steel_grade": steel_grade,
        "stirrup_grade": stirrup_grade,
        "typical_slab_thk_mm": typical_slab_thk_mm,
        "ground_slab_thk_mm": ground_slab_thk_mm,
        "ext_wall_thk_mm": ext_wall_thk_mm,
        "int_wall_thk_mm": int_wall_thk_mm,
        "foundation_type": foundation_type,
        "foundation_label_vi": FOUNDATION_LABELS_VI.get(foundation_type, "Móng BTCT"),
        "wastewater_mode": wastewater_mode,
        "has_rc_septic": has_rc_septic,
        "has_any_septic": has_any_septic,
        "water_supply_mode": raw_ws,
        "has_roof_tank": has_roof_tank,
        "has_solar_heater": has_solar_heater,
        "roof_tank_capacity_l": roof_tank_l,
        "underground_tank_capacity_l": ug_tank_l,
        "elec_phases": elec_phases,
        "has_hvac": has_hvac,
        "opening_mark_count": len(op_rows),
        "opening_marks": [str(r["mark"]) for r in op_rows],
        "footing_count": len(sdet.get("footing_details") or footings),
        "column_count": len(sdet.get("column_details") or spec.get("columns") or []),
        "beam_count": len(sdet.get("beam_details") or spec.get("beams") or []),
        "bbs_approved": bool((spec.get("approved_rebar_schedule") or {}).get("approved")),
    }


def resolve_expected_sheet_kinds(spec_or_profile: dict[str, Any], disc: str) -> list[str]:
    """Return the exact list of sheet `kind`s required for `disc` given the building's true profile."""
    prof = (
        spec_or_profile
        if "is_single_storey" in spec_or_profile and "has_any_suspended_rc_slab" in spec_or_profile
        else derive_project_dossier_profile(spec_or_profile)
    )
    d = str(disc).upper()
    if d == "KT":
        kinds = list(DISCIPLINE_SPECS["KT"]["core_sheet_kinds"])
        if prof["has_wc"]:
            kinds.extend(["WC_PLAN_3D", "WC_WALLS", "WP_WC"])
        if prof["has_stairs"]:
            kinds.extend(["STAIR_PLAN", "STAIR_SEC", "STAIR_STEP", "STAIR_3D"])
        if prof["has_balcony"]:
            kinds.extend(["RAILING_STEPS", "WP_BALCONY"])
        else:
            kinds.append("ENTRY_STEPS_PORCH")
        if prof["opening_mark_count"] > 0:
            kinds.append("OPENING_DETAIL")
        return kinds

    if d == "KC":
        kinds = list(DISCIPLINE_SPECS["KC"]["core_sheet_kinds"])
        kinds.append("FLOOR_FRAMING")
        if prof["has_any_suspended_rc_slab"]:
            kinds.append("FLOOR_SLAB_REBAR")
        if prof["has_cantilever"]:
            kinds.append("CANTILEVER_DETAIL")
        if prof["has_stairs"]:
            kinds.extend(["STAIR_SECTIONS", "STAIR_PLAN"])
        if prof["has_rc_septic"]:
            kinds.append("SEPTIC_RC")
        if prof["is_steel_roof"]:
            kinds.extend(["ROOF_STEEL_PLAN", "ROOF_STEEL_DETAILS"])
        else:
            kinds.append("ROOF_FLAT_RC")
        return kinds

    if d == "MEP":
        kinds = list(DISCIPLINE_SPECS["MEP"]["core_sheet_kinds"])
        if prof["has_hvac"]:
            kinds.extend(["M_COVER", "M_PLAN", "M_3D_ISO", "M_SCHEDULE"])
        if prof["has_wc"]:
            kinds.append("P_WC_DETAIL")
        if prof["has_any_septic"]:
            kinds.append("P_SEPTIC_DETAIL")
        if prof["has_roof_tank"]:
            kinds.append("P_ROOF_TANK_SOLAR")
        return kinds

    if d == "DT":
        return list(DISCIPLINE_SPECS["DT"]["core_sheet_kinds"])

    return []


def resolve_forbidden_phantom_sheet_kinds(spec_or_profile: dict[str, Any], disc: str) -> list[str]:
    """Return sheet `kind`s that MUST NOT appear for `disc` because the building lacks those features."""
    prof = (
        spec_or_profile
        if "is_single_storey" in spec_or_profile and "has_any_suspended_rc_slab" in spec_or_profile
        else derive_project_dossier_profile(spec_or_profile)
    )
    d = str(disc).upper()
    forbidden: list[str] = []
    if d == "KT":
        if not prof["has_stairs"]:
            forbidden.extend(["STAIR_PLAN", "STAIR_SEC", "STAIR_STEP", "STAIR_3D"])
        if not prof["has_wc"]:
            forbidden.extend(["WC_PLAN_3D", "WC_WALLS", "WP_WC"])
        if not prof["has_balcony"]:
            forbidden.append("WP_BALCONY")
    elif d == "KC":
        if not prof["has_stairs"]:
            forbidden.extend(["STAIR_SECTIONS", "STAIR_PLAN"])
        if not prof["has_cantilever"]:
            forbidden.append("CANTILEVER_DETAIL")
        if not prof["has_rc_septic"]:
            forbidden.append("SEPTIC_RC")
        if not prof["has_any_suspended_rc_slab"]:
            forbidden.append("FLOOR_SLAB_REBAR")
    elif d == "MEP":
        if not prof["has_wc"]:
            forbidden.append("P_WC_DETAIL")
        if not prof["has_any_septic"]:
            forbidden.append("P_SEPTIC_DETAIL")
        if not prof["has_roof_tank"]:
            forbidden.append("P_ROOF_TANK_SOLAR")
        if not prof["has_hvac"]:
            forbidden.append("M_PLAN")
    return forbidden


def resolve_expected_tcvn_tokens(spec_or_profile: dict[str, Any], disc: str) -> list[str]:
    """Return required TCVN & canonical sheet tokens tailored to the building's actual features."""
    prof = (
        spec_or_profile
        if "is_single_storey" in spec_or_profile and "has_any_suspended_rc_slab" in spec_or_profile
        else derive_project_dossier_profile(spec_or_profile)
    )
    d = str(disc).upper()
    base = list(DISCIPLINE_SPECS[d].get("required_tcvn_tokens") or [])
    if d == "MEP" and prof["has_any_septic"]:
        base.append("P-06-05")
    return base


def get_required_dossier_checklist(spec: dict[str, Any]) -> dict[str, Any]:
    """Compute entity-driven expected counts and checklist requirements from `spec` (multi-typology safe)."""
    prof = derive_project_dossier_profile(spec)
    elev_count = max(0, prof["occupied_storey_count"] - 1) + (1 if prof["has_rc_roof_slab"] else 0)
    return {
        **prof,
        "elevated_floor_count": elev_count,
        "expected_kinds_by_discipline": {
            d: resolve_expected_sheet_kinds(prof, d) for d in ("KT", "KC", "MEP", "DT")
        },
        "forbidden_phantom_kinds_by_discipline": {
            d: resolve_forbidden_phantom_sheet_kinds(prof, d) for d in ("KT", "KC", "MEP", "DT")
        },
    }


__all__ = [
    "CONCRETE_EQUIV_MAC",
    "DISCIPLINE_SPECS",
    "FORBIDDEN_BRAND_TOKENS",
    "FOUNDATION_LABELS_VI",
    "MASTER_PARITY_MAX_SCORE",
    "VN_DOSSIER_STANDARD_V1",
    "derive_project_dossier_profile",
    "evaluate_clean_room_white_label",
    "get_required_dossier_checklist",
    "resolve_expected_sheet_kinds",
    "resolve_expected_tcvn_tokens",
    "resolve_forbidden_phantom_sheet_kinds",
]
