import json, os, sys, time, traceback
from cadfabric.arch import nl_planner, dashboard as D
from cadfabric.arch.typology_registry import load_all_typologies
OUT = sys.argv[1]
STEPS = ["build", "codecheck", "coordination", "sun", "structure", "documents", "permit", "decisions"]
only = sys.argv[2:] 
res = {}
for tid, t in sorted(load_all_typologies().items()):
    if only and tid not in only: continue
    w = sum(t["typical_lot_width_mm"]) // 2; d = sum(t["typical_lot_depth_mm"]) // 2
    fl = max(2, (t["typical_floors"][0] + t["typical_floors"][1]) // 2) if tid != "high_rise_tower" else 9
    pd = os.path.join(OUT, tid); rd = os.path.join(pd, "revisions", "rev1"); os.makedirs(rd, exist_ok=True)
    row = {"params": {"w": w, "d": d, "floors": fl}, "steps": {}}
    res[tid] = row
    t0 = time.time()
    try:
        spec = nl_planner.compile_building_program_to_spec({"building_type": tid, "name": tid, "width_mm": w, "depth_mm": d, "floors": fl}, project_id="TYP-" + tid)
        json.dump(spec, open(os.path.join(rd, "design_spec.json"), "w"), ensure_ascii=False)
        row["spec_s"] = round(time.time() - t0, 1)
    except Exception as e:
        row["spec_error"] = "%s: %s" % (type(e).__name__, str(e)[:200]); continue
    for s in STEPS:
        t1 = time.time()
        try:
            r = D.STEP_FUNCS[s](pd, "rev1", {}, lambda m: None)
            row["steps"][s] = {"ok": True, "s": round(time.time() - t1, 1), "res": json.loads(json.dumps(r, default=str))}
        except Exception as e:
            row["steps"][s] = {"ok": False, "s": round(time.time() - t1, 1), "error": "%s: %s" % (type(e).__name__, str(e)[-300:])}
    json.dump(res, open(os.path.join(OUT, "result.json"), "w"), ensure_ascii=False, indent=1, default=str)
    print(tid, {k: v["ok"] for k, v in row["steps"].items()}, flush=True)
json.dump(res, open(os.path.join(OUT, "result.json"), "w"), ensure_ascii=False, indent=1, default=str)
print("DONE", flush=True)
