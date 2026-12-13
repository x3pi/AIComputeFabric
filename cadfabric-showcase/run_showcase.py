"""Showcase: an EMPTY folder -> a 5-storey boutique hotel on a 10 x 26 m lot (lift + reception desk), built only from a few parameters.
Run:  PYTHONPATH=src .venv-arch/bin/python run_showcase.py <project_dir> [steps...]
No model/LLM call and no Blender in these steps. Inputs a person would normally supply are entered here as ILLUSTRATIVE and say so."""
import json, os, sys, time
from cadfabric.arch import nl_planner, dashboard as D, data_needs as DN
PD = os.path.abspath(sys.argv[1]); RD = os.path.join(PD, "revisions", "rev1"); os.makedirs(RD, exist_ok=True)
steps = sys.argv[2:] or ["site", "build", "codecheck", "coordination", "sun", "structure", "scorecard", "documents", "permit", "requirements", "decisions", "package"]
if not os.path.isfile(os.path.join(RD, "design_spec.json")):
    spec = nl_planner.compile_building_program_to_spec({"building_type": "mini_hotel", "name": "Khách sạn boutique 5 tầng — phố cổ", "width_mm": 10000, "depth_mm": 26000, "floors": 5, "has_lift": True, "has_reception": True}, project_id="SHOWCASE-HOTEL-01")
    json.dump(spec, open(os.path.join(RD, "design_spec.json"), "w"), ensure_ascii=False)
    # illustrative inputs (clearly labelled; NOT real documents)
    DN.save_location(PD, {"latitude_deg": 21.0285, "longitude_deg": 105.8542, "nguon": "MINH HỌA: toạ độ khu Hồ Gươm, Hà Nội (không phải lô đất thật)"}) if hasattr(DN, "save_location") else None
    site = spec.get("site") or {}
    DN.save_context(PD, {"nguon": "MINH HỌA: nhà liền kề giả định", "blocks": [{"side": "left", "gap_m": 0, "height_m": 12, "depth_m": 8}, {"side": "right", "gap_m": 0, "height_m": 15, "depth_m": 8}]}, site)
for s in steps:
    t = time.time()
    try:
        r = D.STEP_FUNCS[s](PD, "rev1", {}, lambda m: print("   ", m, flush=True))
        print("OK ", s, round(time.time() - t, 1), "s", flush=True)
    except Exception as e:
        print("ERR", s, round(time.time() - t, 1), "s", type(e).__name__, str(e)[-300:], flush=True)
