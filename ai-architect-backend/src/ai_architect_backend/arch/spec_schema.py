"""Schema validation, Deterministic IFC GlobalId (UUIDv5), Live Graph Propagation & Lot Mirroring."""
import copy
import hashlib
import json
import math
import uuid

IFC_CHARS = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz_$"
ARCH_UUID_NS = uuid.UUID("7b52d41e-8c42-4b65-9b9d-31f92a7c8104")
VALID_STATUS = {"VERIFIED", "USER_CONFIRMED", "ASSUMED", "MISSING", "STALE"}


def storey_elevations(spec: dict) -> dict:
    """{storey id: elevation mm} exactly as propagate_spec assigns them (auto_elevation stacks heights)."""
    z_cursor, out = 0, {}
    for st in spec.get("storeys") or []:
        if st.get("auto_elevation", True):
            out[st["id"]] = int(z_cursor)
        else:
            z_cursor = int(st["elevation_mm"])
            out[st["id"]] = z_cursor
        z_cursor += int(st.get("height_mm") or 3400)
    return out


def _stair_riser_bounds(spec: dict | None) -> tuple[float, float, float]:
    """Return `(min_mm, max_mm, target_mm)` for stair risers, honoring typology overrides (e.g. kindergarten [135, 160])."""
    min_r, max_r, target_r = 145.0, 178.0, 160.0
    if not isinstance(spec, dict) or not spec.get("typology_id"):
        return min_r, max_r, target_r
    try:
        from .design_rules import load_design_rules
        from .typology_registry import get_effective_rules_for_typology, resolve_typology
        typ = resolve_typology(spec.get("typology_id"), spec.get("name", ""))
        eff = get_effective_rules_for_typology(load_design_rules(), typ)
        rh = eff.get("stair_riser_mm")
        if isinstance(rh, dict):
            lo = float(rh.get("min") or min_r)
            hi = float(rh.get("max") or max_r)
            if 120.0 <= lo < hi <= 200.0:
                min_r, max_r = lo, min(max_r, hi)
                target_r = max(min_r, min(max_r, (min_r + max_r) * 0.5))
    except Exception:
        pass
    return min_r, max_r, target_r


def finalise_stair_risers(spec: dict, storey_map: dict = None) -> None:
    """Riser count / rise / tread of each stair from its storey height (Sinh risers, typology riser bounds, 2h+b) — the
    values propagate_spec settles on. In place; idempotent. Passes that build stair geometry call it first so they
    never work on provisional numbers."""
    storey_map = storey_map or {s["id"]: s for s in spec.get("storeys") or []}
    min_r, max_r, target_r = _stair_riser_bounds(spec)
    for stair in spec.get("stairs") or []:
        base_st = storey_map.get(stair.get("storey_id"))
        if base_st and stair.get("auto_risers", True):
            sh = int(base_st.get("height_mm") or 3400)
            n_risers = int(stair.get("num_risers") or choose_sinh_risers(sh, target_r, min_r, max_r))
            # If storey height changed or typology tightens riser bounds, recompute Sinh risers within [min_r, max_r]
            if not (min_r <= (sh / max(1, n_risers)) <= max_r):
                n_risers = choose_sinh_risers(sh, target_r, min_r, max_r)
            stair["num_risers"] = n_risers
            stair["total_rise_mm"] = sh
            stair["riser_height_mm"] = round(sh / n_risers, 3)
            tread = int(stair.get("tread_depth_mm") or 280)
            if not (595.0 <= 2 * stair["riser_height_mm"] + tread <= 650.0):
                stair["tread_depth_mm"] = int(round(620.0 - 2.0 * stair["riser_height_mm"]))


def deterministic_ifc_guid(project_id: str, element_id: str) -> str:
    """Generate a deterministic 22-character buildingSMART IFC GlobalId from `(project_id, element_id)`."""
    u = uuid.uuid5(ARCH_UUID_NS, f"{project_id}::{element_id}").int
    chars = []
    # IFC base64 encodes 128 bits into 22 chars: first char 2 bits (0..3), remaining 21 chars 6 bits each (126 bits)
    chars.append(IFC_CHARS[(u >> 126) & 0x03])
    for i in range(20, -1, -1):
        chars.append(IFC_CHARS[(u >> (i * 6)) & 0x3F])
    return "".join(chars)


def spec_sha256(spec: dict) -> str:
    canonical = json.dumps(spec, sort_keys=True, ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()


def is_golden_demo_fixture(data: dict) -> bool:
    """Detect whether input JSON is the `AI-House-BIM` analytic golden fixture (`examples/demo.json`)."""
    return isinstance(data, dict) and all(k in data for k in ("wall", "area_example", "room", "rebar_example"))


def validate_golden_demo(data: dict) -> list:
    issues = []
    if not isinstance(data, dict):
        return [{"code": "INVALID_TYPE", "severity": "ERROR", "message": "Root must be a JSON object."}]
    for req in ("project_id", "status", "currency", "wall", "area_example", "room", "rebar_example", "source_id"):
        if req not in data:
            issues.append({"code": "MISSING_FIELD", "severity": "ERROR", "field": req, "message": f"Missing {req}"})
    if data.get("status") not in VALID_STATUS:
        issues.append({"code": "INVALID_STATUS", "severity": "ERROR", "field": "status", "message": "Invalid epistemic status"})
    if data.get("currency") != "VND":
        issues.append({"code": "INVALID_CURRENCY", "severity": "ERROR", "field": "currency", "message": "Currency must be VND"})
    w = data.get("wall") or {}
    for k in ("length_mm", "height_mm", "thickness_mm", "opening_width_mm", "opening_height_mm", "brick_length_mm", "brick_height_mm", "brick_depth_mm"):
        if not isinstance(w.get(k), int) or w.get(k, 0) <= 0:
            issues.append({"code": "INVALID_DIM_MM", "severity": "ERROR", "field": f"wall.{k}", "message": "Must be positive integer mm"})
    if "brick_price_vnd" in w and w["brick_price_vnd"] is not None and (not isinstance(w["brick_price_vnd"], int) or w["brick_price_vnd"] < 0):
        issues.append({"code": "INVALID_PRICE", "severity": "ERROR", "field": "wall.brick_price_vnd", "message": "Price must be non-negative int or null"})
    for fx in (data.get("room") or {}).get("fixtures") or []:
        p = fx.get("price_vnd")
        if p is not None and (not isinstance(p, int) or p < 0):
            issues.append({"code": "INVALID_PRICE", "severity": "ERROR", "field": f"fixture.{fx.get('id')}", "message": "Fixture price must be int or null"})
        if "unit" in fx and fx["unit"] not in ("piece", "bộ", "cái"):
            issues.append({"code": "UNIT_MISMATCH", "severity": "ERROR", "field": f"fixture.{fx.get('id')}.unit", "message": f"Unit mismatch for discrete fixture: {fx['unit']}"})
    return issues


def choose_sinh_risers(
    height_mm: int,
    target_riser_mm: float = 160.0,
    min_riser_mm: float = 145.0,
    max_riser_mm: float = 178.0,
) -> int:
    """Choose odd / Vietnamese `4n+1` (Cung Sinh) step count keeping riser in `[min_riser_mm, max_riser_mm]`."""
    best_n = max(3, int(round(height_mm / max(1.0, target_riser_mm))))
    lo_n = max(3, int(math.floor(height_mm / max(1.0, max_riser_mm))) - 2)
    hi_n = max(lo_n + 4, int(math.ceil(height_mm / max(1.0, min_riser_mm))) + 2)
    candidates = []
    for n in range(lo_n, hi_n + 1):
        h = height_mm / n
        if min_riser_mm <= h <= max_riser_mm:
            is_sinh = (n % 4 == 1)
            is_odd = (n % 2 == 1)
            score = (0 if is_sinh else (1 if is_odd else 2), abs(h - target_riser_mm))
            candidates.append((score, n))
    if candidates:
        candidates.sort()
        return candidates[0][1]
    return best_n


def propagate_spec(spec: dict) -> dict:
    """Higharc-style Live Graph Propagation:
      - Recompute cumulative storey `elevation_mm` from sequential `height_mm`.
      - Auto-propagate stair `num_risers` and `riser_height_mm` when storey height changes.
      - Stamp deterministic `ifc_guid` on every spatial and physical entity.
    """
    out = copy.deepcopy(spec)
    pid = str(out.get("project_id") or "ARCH-PROJ")
    out["ifc_guid"] = deterministic_ifc_guid(pid, "PROJECT")
    site = out.setdefault("site", {})
    site["ifc_guid"] = deterministic_ifc_guid(pid, "SITE")
    out["building_ifc_guid"] = deterministic_ifc_guid(pid, "BUILDING")
    from .site_polygon import normalize_site_polygon
    normalize_site_polygon(out)

    z_cursor = 0
    storey_map = {}
    for st in out.get("storeys") or []:
        sid = st["id"]
        if st.get("auto_elevation", True):
            st["elevation_mm"] = int(z_cursor)
        else:
            z_cursor = int(st["elevation_mm"])
        h = int(st.get("height_mm") or 3400)
        st["ifc_guid"] = deterministic_ifc_guid(pid, f"STOREY:{sid}")
        storey_map[sid] = st
        z_cursor += h

    for group_key, prefix in (
        ("spaces", "SPACE"),
        ("walls", "WALL"),
        ("slabs", "SLAB"),
        ("columns", "COL"),
        ("beams", "BEAM"),
        ("openings", "OPEN"),
        ("stairs", "STAIR"),
        ("railings", "RAIL"),
        ("facade_elements", "FACADE"),
        ("fixtures", "FIX"),
        ("mep_shafts", "SHAFT"),
        ("footings", "FOOTING"),
        ("mep_runs", "PIPE"),
        ("mep_fittings", "FIT"),
        ("elec_panels", "ELPNL"),
        ("elec_devices", "ELDEV"),
        ("elec_runs", "ELRUN"),
        ("subsystem_devices", "SUBDEV"),
        ("subsystem_runs", "SUBRUN"),
        ("landscape_elements", "LANDSCAPE"),
        ("interior_elements", "INTELEM"),
        ("bim_cad_features", "BIMCAD"),
    ):
        for item in out.get(group_key) or []:
            eid = item["id"]
            item["ifc_guid"] = deterministic_ifc_guid(pid, f"{prefix}:{eid}")
            if group_key == "openings":
                item["opening_void_guid"] = deterministic_ifc_guid(pid, f"VOID:{eid}")

    finalise_stair_risers(out, storey_map)
    if out.get("stairs"):
        from .stair_studio import declare_built_treads
        declare_built_treads(out)  # a recomputed nominal tread never exceeds what the stair well can build

    return out


def mirror_lot(spec: dict) -> dict:
    """Mirror the entire building across the lot X-centerline (`x' = width_mm - x`) while preserving element IDs & GUIDs."""
    out = copy.deepcopy(spec)
    W = int(out["site"]["width_mm"])
    for sp in out.get("spaces") or []:
        if "rect_mm" in sp:
            x, y, w, d = sp["rect_mm"]
            sp["rect_mm"] = [W - (x + w), y, w, d]
        if "polygon_mm" in sp:
            sp["polygon_mm"] = [[W - pt[0], pt[1]] for pt in reversed(sp["polygon_mm"])]
    for wall in out.get("walls") or []:
        s, e = wall["start_mm"], wall["end_mm"]
        wall["start_mm"] = [W - s[0], s[1]]
        wall["end_mm"] = [W - e[0], e[1]]
    for col in out.get("columns") or []:
        c = col["center_mm"]
        col["center_mm"] = [W - c[0], c[1]]
    for bm in out.get("beams") or []:
        s, e = bm["start_mm"], bm["end_mm"]
        bm["start_mm"] = [W - s[0], s[1]]
        bm["end_mm"] = [W - e[0], e[1]]
    for ftg in out.get("footings") or []:
        x, y, w, d = ftg["rect_mm"]
        ftg["rect_mm"] = [W - (x + w), y, w, d]
    for run in out.get("mep_runs") or []:
        s, e = run["start_mm"], run["end_mm"]
        run["start_mm"] = [W - s[0], s[1], s[2]]
        run["end_mm"] = [W - e[0], e[1], e[2]]
    for fit in out.get("mep_fittings") or []:
        p = fit["pos_mm"]
        fit["pos_mm"] = [W - p[0], p[1], p[2]]
    for pnl in out.get("elec_panels") or []:
        p = pnl["pos_mm"]
        pnl["pos_mm"] = [W - p[0], p[1], p[2]]
    for dev in out.get("elec_devices") or []:
        p = dev["pos_mm"]
        dev["pos_mm"] = [W - p[0], p[1], p[2]]
    for erun in out.get("elec_runs") or []:
        s, e = erun["start_mm"], erun["end_mm"]
        erun["start_mm"] = [W - s[0], s[1], s[2]]
        erun["end_mm"] = [W - e[0], e[1], e[2]]
    for sdev in out.get("subsystem_devices") or []:
        p = sdev["pos_mm"]
        sdev["pos_mm"] = [W - p[0], p[1], p[2]]
    for srun in out.get("subsystem_runs") or []:
        s, e = srun["start_mm"], srun["end_mm"]
        srun["start_mm"] = [W - s[0], s[1], s[2]]
        srun["end_mm"] = [W - e[0], e[1], e[2]]
    for sh in out.get("mep_shafts") or []:
        x, y, w, d = sh["rect_mm"]
        sh["rect_mm"] = [W - (x + w), y, w, d]
    for st in out.get("stairs") or []:
        x, y, w, d = st["rect_mm"]
        st["rect_mm"] = [W - (x + w), y, w, d]
    for fx in out.get("fixtures") or []:
        p = fx["pos_mm"]
        fx["pos_mm"] = [W - p[0], p[1], p[2]]
    for fe in out.get("facade_elements") or []:
        if "bbox_min_mm" in fe and "bbox_max_mm" in fe:
            mn, mx = fe["bbox_min_mm"], fe["bbox_max_mm"]
            fe["bbox_min_mm"] = [W - mx[0], mn[1], mn[2]]
            fe["bbox_max_mm"] = [W - mn[0], mx[1], mx[2]]
    out["mirrored_lot"] = not bool(out.get("mirrored_lot"))
    return propagate_spec(out)


def apply_spec_patch(spec: dict, patch: dict) -> dict:
    """Apply a typed `SpecPatch` (`material_tier`, `mirror_lot`, `concrete_supply_mode`, `set_storey_height`, `update_element`, `swap_sku`)."""
    out = copy.deepcopy(spec)
    if patch.get("material_tier"):
        from . import material_tiers
        out = material_tiers.apply_material_tier(out, str(patch["material_tier"]))
    if patch.get("mirror_lot"):
        out = mirror_lot(out)
    if patch.get("concrete_supply_mode") in ("readymix", "site_mix"):
        out["concrete_supply_mode"] = str(patch["concrete_supply_mode"])
    ops = patch.get("operations") or []
    for op in ops:
        kind = op.get("op")
        if kind == "set_storey_height":
            for st in out.get("storeys") or []:
                if st["id"] == op["storey_id"]:
                    st["height_mm"] = int(op["height_mm"])
        elif kind == "merge_render_overrides":
            # approved render tuning (arch tune): deep-merged into the spec's own rule layers (highest precedence)
            from .lib_store import _deep_merge
            for key in ("archviz_overrides", "scene_overrides"):
                if isinstance(op.get(key), dict) and op[key]:
                    out[key] = _deep_merge(out.get(key) or {}, op[key])
        elif kind == "apply_open_kitchen":
            # typology feature (data: typology `open_kitchen`) applied to an existing spec — same code as the planner
            from .nl_planner import apply_open_kitchen
            from .typology_registry import resolve_typology
            typ = resolve_typology(out.get("typology_id") or out.get("building_type") or "", "")
            for coll in ("walls", "openings", "fixtures", "spaces"):
                out.setdefault(coll, [])
            out["open_kitchen"] = apply_open_kitchen(typ, out["walls"], out["openings"], out["fixtures"], out["spaces"], out.get("stairs") or [])
        elif kind == "swap_sku":
            target_id = op["target_id"]
            for coll in ("openings", "fixtures"):
                for item in out.get(coll) or []:
                    if item["id"] == target_id or item.get("ifc_guid") == target_id:
                        item["sku"] = str(op["new_sku"])
        elif kind == "update_element":
            target_id = op["target_id"]
            fields = op.get("fields") or {}
            for coll in ("spaces", "walls", "slabs", "openings", "stairs", "facade_elements", "fixtures"):
                for item in out.get(coll) or []:
                    if item["id"] == target_id or item.get("ifc_guid") == target_id:
                        for fk, fv in fields.items():
                            if fk not in ("id", "ifc_guid"):
                                item[fk] = fv
        elif kind in ("add_fixture", "remove_element", "move_element", "provide_lift", "provide_reception", "set_palette", "set_finish",
                      "set_part_material", "update_opening_group", "set_balcony_railing", "set_roof_type", "set_gate_style", "upsert_tree", "set_exterior_extras"):
            from .chat_edit import apply_op
            out = apply_op(out, op)
        elif kind == "enable_subsystem":
            sub_id = str(op.get("subsystem_id") or op.get("id") or "").strip().lower()
            if sub_id:
                subs = [dict(x) if isinstance(x, dict) else {"id": str(x), "enabled": True} for x in (out.get("subsystems") or [])]
                found = False
                for s in subs:
                    if str(s.get("id", "")).lower() == sub_id:
                        s["enabled"] = True
                        if isinstance(op.get("params"), dict):
                            s.setdefault("params", {}).update(op["params"])
                        found = True
                        break
                if not found:
                    subs.append({"id": sub_id, "enabled": True, "params": dict(op.get("params") or {})})
                out["subsystems"] = subs
        elif kind == "disable_subsystem":
            sub_id = str(op.get("subsystem_id") or op.get("id") or "").strip().lower()
            if sub_id:
                subs = [dict(x) if isinstance(x, dict) else {"id": str(x), "enabled": True} for x in (out.get("subsystems") or [])]
                found = False
                for s in subs:
                    if str(s.get("id", "")).lower() == sub_id:
                        s["enabled"] = False
                        found = True
                        break
                if not found:
                    subs.append({"id": sub_id, "enabled": False})
                out["subsystems"] = subs
        elif kind == "set_typology_profile":
            tid = str(op.get("typology_id") or "").strip().lower()
            if tid:
                out["typology_id"] = tid
                if not out.get("building_type"):
                    out["building_type"] = tid
        elif kind == "enable_interior_studio":
            from .interior_studio import synthesize_interior_studio
            st_id = str(op.get("style_id") or op.get("style") or "").strip().lower()
            out = synthesize_interior_studio(out, style_id=st_id)
        elif kind == "set_geotech":
            from .inputs_intake import apply_geotech
            out = apply_geotech(out, op.get("geotech") or {})
        elif kind == "disable_interior_studio":
            out["interior_studio"] = {"enabled": False}
            out["interior_elements"] = []
            out["interior_cameras"] = []
    return propagate_spec(out)


def validate_design_spec(spec: dict) -> list:
    """Validate a full multi-storey `DesignSpec` and report errors + epistemic warnings."""
    if is_golden_demo_fixture(spec):
        return validate_golden_demo(spec)

    issues = []
    for req in ("project_id", "currency", "site", "storeys", "spaces", "walls", "slabs"):
        if req not in spec:
            issues.append({"code": "MISSING_ROOT_KEY", "severity": "ERROR", "field": req, "message": f"Missing required section `{req}`"})
    if issues:
        return issues

    site = spec["site"]
    for dim_k in ("width_mm", "depth_mm"):
        if not isinstance(site.get(dim_k), int) or site[dim_k] < 2000:
            issues.append({"code": "INVALID_SITE_DIM", "severity": "ERROR", "field": f"site.{dim_k}", "message": "Site width/depth must be integer >= 2000 mm"})

    if site.get("status") == "ASSUMED":
        issues.append({
            "code": "SITE_DIMENSIONS_ASSUMED",
            "severity": "WARNING",
            "field": "site.status",
            "message": "Kích thước khu đất đang ở trạng thái ASSUMED; cần chủ nhà/khảo sát xác nhận trước khi thi công.",
        })

    storey_ids = {s["id"] for s in spec.get("storeys") or []}
    wall_ids = {w["id"] for w in spec.get("walls") or []}

    for w in spec.get("walls") or []:
        if w.get("storey_id") not in storey_ids:
            issues.append({"code": "UNKNOWN_STOREY", "severity": "ERROR", "field": w["id"], "message": f"Wall references unknown storey {w.get('storey_id')}"})
        length = math.hypot(w["end_mm"][0] - w["start_mm"][0], w["end_mm"][1] - w["start_mm"][1])
        if length < 100:
            issues.append({"code": "DEGENERATE_WALL", "severity": "ERROR", "field": w["id"], "message": f"Wall {w['id']} shorter than 100mm"})

    for op in spec.get("openings") or []:
        if op.get("host_wall_id") not in wall_ids:
            issues.append({"code": "ORPHAN_OPENING", "severity": "ERROR", "field": op["id"], "message": f"Opening {op['id']} references missing host wall {op.get('host_wall_id')}"})

    # Epistemic registry check
    for reg in spec.get("epistemic_registry") or []:
        if reg.get("status") in ("ASSUMED", "MISSING"):
            issues.append({
                "code": f"EPISTEMIC_{reg['status']}",
                "severity": "WARNING" if reg["status"] == "ASSUMED" else "INFO",
                "field": reg.get("item", ""),
                "message": reg.get("note", ""),
            })
    return issues

