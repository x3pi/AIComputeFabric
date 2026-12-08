"""How strong are the architectural gates A1..A6? Mutation analysis on a design spec ("test the tests").

Every operator breaks ONE rule on purpose in a copy of any `DesignSpec` (it reads the spec and the thresholds of
`design_rules_vn.json`, nothing is tuned to one house) and says which gate must catch it. A mutant that no gate fails is a blind spot.
The kill rate measures the gates, not the design. Needs the arch kernel (shapely) like the gates themselves."""
import copy, math

from .arch_checks import load_design_rules, run_all_arch_checks
from .lib_store import load_catalog


def _first(items, pred=lambda x: True):
    return next((x for x in items if pred(x)), None)


MARGIN = 1.0      # mm past (or short of) a threshold: a mutant sits right at the limit, where a wrong comparison shows


def mutants(spec, rules=None, company_dir=None):
    """-> [(name, expected gate or None, mutated spec)]. Expected gate None = a change that stays just INSIDE the rule: no gate
    may fail it (a false alarm). Every rule an operator can reach in this spec is broken by MARGIN, and kept by MARGIN."""
    R = rules or load_design_rules(company_dir)
    cat = load_catalog(company_dir)["items"]
    out = []

    def add(name, gate, change):
        s = copy.deepcopy(spec)
        if change(s) is not False:
            out.append((name, gate, s))

    for i, st in enumerate(spec.get("stairs") or []):
        mid = (R["stair_stride_2h_plus_b_mm"]["min"] + R["stair_stride_2h_plus_b_mm"]["max"]) / 2
        def riser(s, i=i, d=MARGIN):
            x = s["stairs"][i]; x["riser_height_mm"] = float(R["stair_riser_mm"]["max"]) + d
            x["tread_depth_mm"] = max(1.0, mid - 2 * x["riser_height_mm"])
        def stride(s, i=i, d=MARGIN):
            x = s["stairs"][i]; x["tread_depth_mm"] = float(R["stair_stride_2h_plus_b_mm"]["min"]) - 2 * float(x["riser_height_mm"]) - d
        def headroom(s, i=i, d=MARGIN):
            s["stairs"][i]["clear_headroom_mm"] = float(R["stair_headroom_min_mm"]) - d
        for f, what in ((riser, "riser %s max"), (stride, "2h+b %s min"), (headroom, "headroom %s min")):
            add("stair %s: %s" % (st["id"], what % "just past"), "A3", f)
            add("stair %s: %s" % (st["id"], what % "just inside"), None, lambda s, f=f: f(s, d=-MARGIN))

    W = float(spec["site"]["width_mm"]); D = float(spec["site"]["depth_mm"])
    walls = [w for w in spec.get("walls") or [] if not w.get("allow_courtyard_boundary")]
    tol = float(R["site_envelope_tolerance_mm"])
    for w in walls[:: max(1, len(walls) // 6)]:                           # a spread of walls, not all of them
        idx = spec["walls"].index(w)
        def outside(s, idx=idx, d=MARGIN):
            s["walls"][idx]["end_mm"] = [W + tol + d, s["walls"][idx]["end_mm"][1]]
        def rear(s, idx=idx, d=MARGIN):
            s["walls"][idx]["end_mm"] = [s["walls"][idx]["end_mm"][0], D - float(spec["site"].get("rear_setback_mm", 0)) + tol + d]
        # a wall is stretched along its OWN axis (moving one end of a y-running wall sideways would make a
        # diagonal wall through the house, which other gates rightly reject)
        if abs(float(w["start_mm"][1]) - float(w["end_mm"][1])) < 1.0:
            add("wall %s: just past the side boundary" % w["id"], "A4", outside)
            add("wall %s: just inside the side boundary" % w["id"], None, lambda s, f=outside: f(s, d=-MARGIN))
        add("wall %s: just into the rear setback" % w["id"], "A4", rear)

    by_storey = {}
    for k, sp in enumerate(spec.get("spaces") or []):
        by_storey.setdefault(sp.get("storey_id"), []).append(k)
    for sid, ks in by_storey.items():
        if len(ks) >= 2:
            a, b = ks[0], ks[1]
            def overlap(s, a=a, b=b):
                ra, rb = s["spaces"][a]["rect_mm"], s["spaces"][b]["rect_mm"]
                s["spaces"][b]["rect_mm"] = [ra[0] + ra[2] * 0.25, ra[1] + ra[3] * 0.25, rb[2], rb[3]]
            add("storey %s: room %s moved onto %s" % (sid, spec["spaces"][b]["id"], spec["spaces"][a]["id"]), "A1", overlap)

    habitable = {sp["storey_id"] for sp in spec.get("spaces") or [] if sp.get("kind") in ("bedroom", "living", "dining_shop", "kitchen_dining")}
    for sid in sorted(habitable):
        def dark(s, sid=sid):
            before = len(s.get("openings") or [])
            s["openings"] = [o for o in s.get("openings") or [] if o.get("storey_id") != sid]
            return len(s["openings"]) != before or False
        add("storey %s: every window and door removed" % sid, "A5", dark)

    west = R["west_facade_azimuth_deg"]
    def west_facing(s):
        s["site"]["north_angle_deg"] = ((float(west["min"]) + float(west["max"])) / 2 - 180.0) % 360.0
        s["facade_elements"] = [f for f in s.get("facade_elements") or [] if f.get("kind") not in ("louver_screen", "pergola", "signage_planter")]
    add("front turned west, shading removed", "A5", west_facing)

    shafts = spec.get("mep_shafts") or []
    for j, fx in enumerate(spec.get("fixtures") or []):
        if cat.get(fx.get("sku"), {}).get("category") != "sanitary":
            continue
        if shafts:
            def far(s, j=j, m=MARGIN):
                sh = s["mep_shafts"][0]["rect_mm"]
                cx, cy = sh[0] + sh[2] / 2.0, sh[1] + sh[3] / 2.0
                d = float(R["wet_fixture_to_shaft_max_mm"]) + m
                ny = cy + d if cy + d <= D else cy - d
                s["fixtures"][j]["pos_mm"] = [cx, ny, 0]
                if len(s["mep_shafts"]) > 1:                        # the rule is "nearest shaft": the others must not be nearer
                    s["mep_shafts"] = s["mep_shafts"][:1]
            add("fixture %s: just too far from the shaft" % fx["id"], "A6", far)
        rough = cat.get(fx["sku"], {}).get("rough_in_mm")
        if isinstance(rough, (int, float)):
            add("fixture %s: wrong rough-in" % fx["id"], "A6", lambda s, j=j, rough=rough: s["fixtures"][j].__setitem__("rough_in_mm", rough + 50))

    doors = [o for o in spec.get("openings") or [] if o.get("kind") == "door"]
    from .arch_checks import _door_swing_polygon
    walls_by_id = {w["id"]: w for w in spec.get("walls") or []}
    fx_ids = [j for j, fx in enumerate(spec.get("fixtures") or []) if cat.get(fx.get("sku"), {}).get("category") in ("sanitary", "kitchen")]
    for op in doors:
        leaf = float(op.get("swing_leaf_width_mm") or cat.get(op.get("sku"), {}).get("swing_leaf_width_mm") or 0)
        hw = walls_by_id.get(op.get("host_wall_id"))
        j = _first([j for j in fx_ids if spec["fixtures"][j]["storey_id"] == op["storey_id"]])
        if leaf <= float(R["door_swing_leaf_min_mm"]) or not hw or j is None:
            continue
        c = _door_swing_polygon(hw, op, leaf).centroid
        def block(s, j=j, c=c):
            s["fixtures"][j]["pos_mm"] = [c.x, c.y, 0]
        add("door %s: fixture %s in its swing" % (op["id"], spec["fixtures"][j]["id"]), "A2", block)
    return out


def measure(spec, rules=None, company_dir=None, ifc_path=None, gates=None):
    """-> {"baseline_ok", "mutants", "killed", "killed_by_expected", "score", "by_gate", "survivors", "false_alarms", "results"}.
    `gates(spec)` replaces the gates under test (default: run_all_arch_checks with the same rules the mutants were made from)."""
    R = rules or load_design_rules(company_dir)
    gates = gates or (lambda s: run_all_arch_checks(s, ifc_path=ifc_path, company_dir=company_dir, rules=R))
    base = gates(spec)
    results = []
    for name, gate, s in mutants(spec, R, company_dir):
        try:
            r = gates(s)
            failed = sorted(x["gate"].split("_")[0] for x in r["results"] if not x["ok"])
        except Exception as e:                                                  # noqa: BLE001 - a gate that crashes did not judge it
            failed = ["CRASH:%s" % type(e).__name__]
        results.append({"mutant": name, "expected": gate, "failed": failed, "killed": bool(failed), "by_expected": bool(gate) and gate in failed})
    by_gate = {}
    broken = [x for x in results if x["expected"]]
    kept = [x for x in results if not x["expected"]]
    for x in broken:
        b = by_gate.setdefault(x["expected"], [0, 0]); b[1] += 1; b[0] += x["by_expected"]
    n = len(broken)
    return {"baseline_ok": base["all_ok"], "mutants": n, "killed": sum(x["killed"] for x in broken),
            "killed_by_expected": sum(x["by_expected"] for x in broken),
            "score": round(sum(x["by_expected"] for x in broken) / n, 4) if n else None,
            "inside": len(kept), "false_alarms": [x for x in kept if x["failed"]],
            "by_gate": by_gate, "survivors": [x for x in broken if not x["by_expected"]], "results": results}


def markdown(m):
    lines = ["## Độ mạnh của 6 gate kiến trúc (đột biến spec, chỉ để tham khảo)", "",
             "- Bản gốc qua hết gate: %s" % ("có" if m["baseline_ok"] else "KHÔNG (điểm dưới đây không có nghĩa)"),
             "- Gate đúng bắt được: **%d/%d** (%s)" % (m["killed_by_expected"], m["mutants"], "%.0f%%" % (100 * m["score"]) if m["score"] is not None else "—"),
             "- Theo gate: " + ", ".join("%s %d/%d" % (g, v[0], v[1]) for g, v in sorted(m["by_gate"].items())),
             "- Thay đổi vừa trong ngưỡng mà vẫn bị đánh trượt (báo động giả): %d/%d" % (len(m["false_alarms"]), m["inside"])]
    if m["survivors"]:
        lines += ["", "Lọt (gate cần bắt nhưng không bắt):", ""] + ["- %s (cần %s; gate trượt: %s)" % (x["mutant"], x["expected"], ", ".join(x["failed"]) or "không") for x in m["survivors"]]
    if m["false_alarms"]:
        lines += ["", "Báo động giả:", ""] + ["- %s (gate trượt: %s)" % (x["mutant"], ", ".join(x["failed"])) for x in m["false_alarms"]]
    return lines + [""]
