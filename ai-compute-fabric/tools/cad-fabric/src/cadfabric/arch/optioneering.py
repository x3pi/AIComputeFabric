"""Flexible Workflow Profiles (`express`, `studio_pro`, `international_highrise`) & Computational Optioneering (`S1–S4`).

Inspired by RIBA Plan of Work 2020 × AIA LOD 100–400 × Foster+Partners SMG / SOM / KPF workflows:
  1. Scales pipeline rigor flexibly across 3 profiles (`express`, `studio_pro`, `international_highrise`).
  2. Evaluates up to 3 candidate Core Placement Strategies (`split_core`, `side_core`, `rear_core`,
     or `central_highrise_core` for towers >= 8 storeys) backed by `OR-Tools CP-SAT` 2D non-overlap verification.
  3. Scores candidates on a multi-objective Pareto rubric (`NLA/GFA %`, Daylight & Ventilation,
     FOH/BOH & Vertical Circulation Separation, Structural/MEP Stack Alignment, and Architectural Checks).
"""
from __future__ import annotations

import copy
from typing import Callable

# BIM/solver imports are deferred into the functions that need them: `resolve_workflow_profile` and
# `WORKFLOW_PROFILES` are used by the CLI host venv, which has no ifcopenshell/shapely/OR-Tools.

WORKFLOW_PROFILES: dict[str, dict] = {
    "express": {
        "id": "express",
        "name_vi": "Khảo sát Ý tưởng Nhanh (LOD 200)",
        "lod_target": "LOD 200",
        "optioneering_candidates": 1,
        "require_foh_boh_separation": False,
        "require_lod350_drawings": True,
        "description": "Khảo sát nhanh khối tích, mặt bằng, khái toán và 3D cơ bản (~1-2 phút).",
    },
    "studio_pro": {
        "id": "studio_pro",
        "name_vi": "Hồ sơ Kiến trúc & Nội thất Chuẩn KTS (LOD 300–350)",
        "lod_target": "LOD 300-350",
        "optioneering_candidates": 3,
        "require_foh_boh_separation": True,
        "require_lod350_drawings": True,
        "description": "Optioneering 3 phương án lõi Pareto, tách luồng sạch/bẩn FOH/BOH, Nội thất 5 lớp & Bản vẽ CAD chuẩn TCVN.",
    },
    "international_highrise": {
        "id": "international_highrise",
        "name_vi": "Quy trình Công trình Lớn & Cao tầng Quốc tế (RIBA 0–4 · LOD 350–400)",
        "lod_target": "LOD 350-400",
        "optioneering_candidates": 3,
        "require_foh_boh_separation": True,
        "require_lod350_drawings": True,
        "description": "Lõi cứng trung tâm (2 thang thoát hiểm + thang khách/PCCC + hộp gen đồng trục), Curtain Wall & kiểm toán NLA/GFA >= 72%.",
    },
}


def resolve_workflow_profile(params: dict, typology: dict, requested_profile: str = "") -> dict:
    """Resolve flexible workflow profile (`express`, `studio_pro`, `international_highrise`) from request/params/typology."""
    req = str(requested_profile or params.get("workflow_profile") or "").strip().lower()
    if req in WORKFLOW_PROFILES:
        return dict(WORKFLOW_PROFILES[req])
    floors = int(params.get("floors") or len(params.get("storey_plans") or []) or 3)
    tid = str((typology or {}).get("id") or "").lower()
    if tid == "high_rise_tower" or floors >= 8:
        return dict(WORKFLOW_PROFILES["international_highrise"])
    return dict(WORKFLOW_PROFILES["studio_pro"])


def _verify_cpsat_zoning(spec: dict) -> dict:
    """Run OR-Tools CP-SAT non-overlap & adjacency check on ground-floor functional zones (`Front`, `Core`, `Rear`)."""
    from .cpsat_layout import solve_floorplan_options
    site = spec.get("site") or {}
    W = int(site.get("width_mm") or 5000)
    build_d = int(site.get("depth_mm") or 18000) - int(site.get("front_setback_mm") or 0) - int(site.get("rear_setback_mm") or 0)
    program = [
        {"id": "Z_FRONT", "name": "Front Zone", "kind": "dining_shop", "min_w_mm": max(2400, W - 400), "max_w_mm": W, "min_d_mm": 3000, "max_d_mm": max(4500, int(build_d * 0.68)), "touch_front": True, "full_width": True},
        {"id": "Z_CORE", "name": "Core Zone", "kind": "stair_hall", "min_w_mm": max(2400, W - 400), "max_w_mm": W, "min_d_mm": 2400, "max_d_mm": max(3400, int(build_d * 0.36)), "full_width": True},
        {"id": "Z_REAR", "name": "Rear Zone", "kind": "kitchen_dining", "min_w_mm": max(2400, W - 400), "max_w_mm": W, "min_d_mm": 2400, "max_d_mm": max(4000, int(build_d * 0.55)), "touch_rear": True, "full_width": True},
    ]
    sols = solve_floorplan_options(
        envelope_width_mm=W,
        envelope_depth_mm=max(8500, build_d),
        room_program=program,
        adjacencies=[("Z_FRONT", "Z_CORE"), ("Z_CORE", "Z_REAR")],
        max_options=3,
        timeout_sec=1.5,
    )
    return {"cpsat_feasible": len(sols) > 0, "cpsat_solutions_found": len(sols)}


def evaluate_design_option(spec: dict, option_id: str, strategy_name: str, company_dir: str = None) -> dict:
    """Compute quantitative Pareto scores (`/100`) on a compiled `DesignSpec`."""
    from .arch_checks import run_all_arch_checks
    from .lib_store import load_catalog
    from .tropical_climate import evaluate_tropical_climate
    chk = run_all_arch_checks(spec, ifc_path=None, company_dir=company_dir)
    cat = load_catalog(company_dir)
    clim = evaluate_tropical_climate(spec, cat)

    site = spec["site"]
    W_m = float(site["width_mm"]) / 1000.0
    build_d_m = max(1.0, (float(site["depth_mm"]) - float(site.get("front_setback_mm", 0)) - float(site.get("rear_setback_mm", 0))) / 1000.0)
    occ_storeys = [s for s in (spec.get("storeys") or []) if not s.get("is_roof")]
    gfa_m2 = round(W_m * build_d_m * max(1, len(occ_storeys)), 2)

    usable_kinds = {"bedroom", "living", "dining_shop", "kitchen_dining", "altar", "office", "meeting"}
    net_usable_m2 = 0.0
    front_zone_f1_m2 = 0.0
    wc_vestibule_ok = bool(spec.get("has_wc_vestibule")) or any(
        "VEST" in str(sp.get("id", "")) or "WC-SCREEN" in str(w.get("id", ""))
        for sp in (spec.get("spaces") or [])
        for w in ([None] + (spec.get("walls") or []))
        if (w is None and "VEST" in str(sp.get("id", ""))) or (w is not None and "WC-SCREEN" in str(w.get("id", "")))
    )
    for sp in spec.get("spaces") or []:
        if sp.get("kind") in usable_kinds:
            rw, rd = sp["rect_mm"][2] / 1000.0, sp["rect_mm"][3] / 1000.0
            a = rw * rd
            net_usable_m2 += a
            if sp.get("storey_id") == "F1" and sp.get("id", "").endswith("-FRONT"):
                front_zone_f1_m2 += a

    nla_ratio_pct = round((net_usable_m2 / gfa_m2) * 100.0, 1) if gfa_m2 > 0 else 0.0
    # Ideal NLA/GFA is ~72-86%; score maps [55..84%] -> [62..96]
    nla_score = max(40.0, min(98.0, 62.0 + (nla_ratio_pct - 55.0) * 1.15))

    # Daylight & ventilation score
    metrics = clim.get("room_daylight_metrics") or []
    avg_wfr = (sum(float(m.get("wfr_ratio") or 0.0) for m in metrics) / max(1, len(metrics))) if metrics else 0.0
    daylight_score = 92.0 if clim.get("ok") else 45.0
    daylight_score += min(6.0, avg_wfr * 20.0)
    daylight_score = min(98.0, round(daylight_score, 1))

    # FOH/BOH Circulation & Core Score
    btype = str(spec.get("building_type") or "").lower()
    tid = str(spec.get("typology_id") or "").lower()
    is_fnb = btype in ("restaurant", "cafe") or tid == "fnb_shophouse"
    is_tower = tid == "high_rise_tower" or len(occ_storeys) >= 8
    fxs = spec.get("fixtures") or []
    stairs_f1 = [st for st in (spec.get("stairs") or []) if st.get("storey_id") == "F1"]
    shafts = spec.get("mep_shafts") or []

    circ_score = 72.0 if chk["all_ok"] else 48.0
    if wc_vestibule_ok:
        circ_score += 8.0
    if is_fnb:
        if any("DUMBWAITER" in str(fx.get("sku", "")) for fx in fxs):
            circ_score += 9.0
        if any("EXHAUST" in str(sh.get("id", "")) or "HVAC" in str(sh.get("id", "")) for sh in shafts):
            circ_score += 5.0
        if strategy_name in ("side_core", "rear_core"):
            circ_score += 4.0  # Deeper continuous ground dining hall
    elif is_tower:
        if len(stairs_f1) >= 2:
            circ_score += 10.0
        has_pass = any("PASSENGER" in str(fx.get("sku", "")) for fx in fxs)
        has_fire = any("SERVICE-FIRE" in str(fx.get("sku", "")) for fx in fxs)
        if has_pass and has_fire:
            circ_score += 8.0
    else:
        if spec.get("elderly_friendly") and any("LIFT-HOME" in str(fx.get("sku", "")) for fx in fxs):
            circ_score += 10.0
        if strategy_name == "split_core":
            circ_score += 6.0  # Balanced front living + rear kitchen/master suite

    # Dining / commercial table capacity check
    dining_seats = sum(
        10 if "10SEAT" in str(fx.get("sku", "")) else (8 if "8SEAT" in str(fx.get("sku", "")) else 4)
        for fx in fxs
        if "DINING-TABLE" in str(fx.get("sku", "")) or "VIP-ROUND" in str(fx.get("sku", ""))
    )

    # Structural grid & vertical MEP stack alignment score
    n_shafts = len(shafts)
    stack_score = 84.0 + min(10.0, n_shafts * 4.0) + (4.0 if chk["all_ok"] else -15.0)
    stack_score = max(40.0, min(98.0, round(stack_score, 1)))

    # Weighted Pareto Score
    a_pass_ratio = chk["passed"] / max(1, chk["total"])
    total_score = round(
        0.26 * nla_score
        + 0.24 * daylight_score
        + 0.30 * min(98.0, circ_score)
        + 0.20 * stack_score
        - (0.0 if chk["all_ok"] else 25.0 * (1.0 - a_pass_ratio)),
        1,
    )

    from .coordination import storey_clear_heights
    cols = spec.get("columns") or []
    beams = spec.get("beams") or []
    conc_m3 = 0.0
    hts = {s["id"]: float(s.get("height_mm") or 3300) for s in spec.get("storeys") or []}
    for c in cols:
        bx, by = (c.get("size_mm") or [200, 300])[:2]
        conc_m3 += bx * by * hts.get(c["storey_id"], 3300.0) / 1e9
    for b in beams:
        bw, bh = (b.get("size_mm") or [200, 300])[:2]
        L = ((b["end_mm"][0] - b["start_mm"][0]) ** 2 + (b["end_mm"][1] - b["start_mm"][1]) ** 2) ** 0.5
        conc_m3 += bw * bh * L / 1e9
    clear = [h["clear_under_beam_mm"] for h in storey_clear_heights(spec) if h["deepest_beam_mm"]]
    typ_sid = occ_storeys[len(occ_storeys) // 2]["id"] if occ_storeys else None
    structure = {
        "grid": spec.get("structural_grid") or "long_span",
        "columns_per_typical_floor": sum(1 for c in cols if c["storey_id"] == typ_sid),
        "max_beam_depth_mm": max((int((b.get("size_mm") or [0, 0])[1]) for b in beams), default=0),
        "min_clear_under_beam_mm": min(clear) if clear else None,
        "frame_concrete_m3": round(conc_m3, 1),
    }

    return {
        "option_id": option_id,
        "core_strategy": strategy_name,
        "structure": structure,
        "all_gates_ok": bool(chk["all_ok"]),
        "gates_passed": f"{chk['passed']}/{chk['total']}",
        "gfa_m2": gfa_m2,
        "nla_m2": round(net_usable_m2, 2),
        "nla_gfa_ratio_pct": nla_ratio_pct,
        "front_hall_f1_m2": round(front_zone_f1_m2, 2),
        "dining_seat_capacity": dining_seats,
        "wc_vestibule_screened": wc_vestibule_ok,
        "scores": {
            "efficiency_nla_100": round(nla_score, 1),
            "daylight_climate_100": daylight_score,
            "circulation_foh_boh_100": round(min(98.0, circ_score), 1),
            "structural_mep_stack_100": stack_score,
            "pareto_total_100": total_score,
        },
        "failed_gates": [g["gate"] for g in chk["results"] if not g["ok"]],
    }


def run_computational_optioneering(
    params: dict,
    compile_fn: Callable[..., dict],
    adaptive_brief: dict = None,
    profile: dict = None,
    project_id: str = "ARCH-AUTO-01",
    company_dir: str = None,
) -> dict:
    """Explore up to 3 Core Placement Strategies (`split_core`, `side_core`, `rear_core`, or `central_highrise_core`),
    verify 2D non-overlap via `OR-Tools CP-SAT`, evaluate deterministic Pareto KPIs, and return the best valid spec.
    """
    prof = profile or WORKFLOW_PROFILES["studio_pro"]
    floors = int(params.get("floors") or len(params.get("storey_plans") or []) or 3)
    raw_w = int(params.get("width_mm") or 5000)
    tid = str((adaptive_brief or {}).get("typology_id") or params.get("typology_id") or params.get("building_type") or "").lower()

    variants = {}  # option label -> extra compile params (a real alternative, not a relabel)
    if prof["id"] == "international_highrise" or tid == "high_rise_tower" or floors >= 8:
        if raw_w >= 14000 and prof["optioneering_candidates"] >= 2:
            # wide towers always compile to a central core (planner rule), so core-position "options" were identical;
            # the real decision for the team is the structural grid: column-free long span vs short span.
            strategies = ["central_highrise_core", "central_highrise_core"]
            variants = {0: {"structural_grid": "long_span"}, 1: {"structural_grid": "short_span"}}
        else:
            strategies = ["central_highrise_core", "rear_core", "side_core"] if prof["optioneering_candidates"] >= 3 else ["central_highrise_core"]
    elif prof["optioneering_candidates"] <= 1 or raw_w >= 11000:
        strategies = ["split_core"] if prof["optioneering_candidates"] <= 1 else ["split_core", "side_core", "rear_core"]
    else:
        strategies = ["split_core", "side_core", "rear_core"]

    if params.get("core_strategy"):
        req_strat = str(params["core_strategy"]).strip().lower()
        strategies = [req_strat]

    candidates = []
    specs_by_opt = {}
    labels = ["Option_A", "Option_B", "Option_C"]

    for idx, strat in enumerate(strategies[:3]):
        opt_id = labels[idx]
        p_cand = copy.deepcopy(params)
        p_cand["core_strategy"] = strat
        p_cand.update(variants.get(idx, {}))
        try:
            spec_cand = compile_fn(p_cand, project_id=project_id, adaptive_brief=adaptive_brief)
            ev = evaluate_design_option(spec_cand, opt_id, strat, company_dir=company_dir)
            if variants.get(idx):
                ev.update(variants[idx])
            ev["cpsat_verification"] = _verify_cpsat_zoning(spec_cand)
            candidates.append(ev)
            specs_by_opt[opt_id] = spec_cand
        except Exception as exc:
            candidates.append({
                "option_id": opt_id,
                "core_strategy": strat,
                "all_gates_ok": False,
                "error": str(exc),
                "scores": {"pareto_total_100": -1.0},
            })

    # Prefer candidates that pass all deterministic gates, then highest Pareto total score
    ranked = sorted(
        candidates,
        key=lambda c: (1 if c.get("all_gates_ok") else 0, float((c.get("scores") or {}).get("pareto_total_100", 0.0))),
        reverse=True,
    )
    winner = ranked[0]
    winner_spec = specs_by_opt[winner["option_id"]]
    winner_spec["workflow_profile"] = prof["id"]
    winner_spec["core_strategy"] = winner["core_strategy"]
    winner_spec["optioneering_summary"] = {
        "profile": prof["id"],
        "winner_option_id": winner["option_id"],
        "winner_strategy": winner["core_strategy"],
        "winner_score_100": (winner.get("scores") or {}).get("pareto_total_100"),
        "candidates_tested": len(candidates),
    }

    return {
        "profile": prof,
        "winner_option_id": winner["option_id"],
        "winner_strategy": winner["core_strategy"],
        "winner_spec": winner_spec,
        "candidates": candidates,
    }

