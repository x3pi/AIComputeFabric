"""Showcase 2: an EMPTY folder -> 6-storey boutique hotel on a 9 x 26 m lot, from one sentence of brief plus illustrative inputs.
Run:  PYTHONPATH=src .venv-arch/bin/python run_showcase2.py <project_dir> [steps...]
Shows the fixes of 13/12: 9 m lot (atrium dropped to keep the hall walkable), lift and reception inferred from the words of the brief,
openings against the entered neighbours removed. No model call in the planner; the `requirements` step calls a model (as before)."""
import json, os, sys, time
from cadfabric.arch import nl_planner, dashboard as D, data_needs as DN
from cadfabric.arch.lift_reception import wants_from_text
from cadfabric.arch.party_walls import drop_party_wall_openings
PD = os.path.abspath(sys.argv[1]); RD = os.path.join(PD, "revisions", "rev1"); os.makedirs(os.path.join(PD, "inputs"), exist_ok=True); os.makedirs(RD, exist_ok=True)
BRIEF = "Khách sạn boutique 6 tầng trên lô phố 9 x 26 m: sảnh tầng 1 có quầy lễ tân, phòng nghỉ các tầng trên, thang bộ và một thang máy khách."
steps = sys.argv[2:] or ["site", "build", "codecheck", "coordination", "sun", "structure", "scorecard", "render", "documents", "permit", "requirements", "decisions", "package"]
if not os.path.isfile(os.path.join(RD, "design_spec.json")):
    open(os.path.join(PD, "inputs", "brief.txt"), "w", encoding="utf-8").write(BRIEF + "\n")
    brief = wants_from_text(BRIEF)
    print("đề bài ->", brief, flush=True)
    spec = nl_planner.compile_building_program_to_spec({"building_type": "mini_hotel", "name": "Khách sạn boutique 6 tầng — lô phố 9 m", "width_mm": 9000, "depth_mm": 26000, "floors": 6, **({"interior_style": os.environ["SHOWCASE_STYLE"]} if os.environ.get("SHOWCASE_STYLE") else {})},
                                                       project_id="SHOWCASE-HOTEL-02", adaptive_brief=brief)
    DN.save_location(PD, {"latitude_deg": 21.0285, "longitude_deg": 105.8542, "nguon": "MINH HỌA: toạ độ khu Hồ Gươm, Hà Nội (không phải lô đất thật)"})
    DN.save_context(PD, {"nguon": "MINH HỌA: nhà liền kề giả định", "blocks": [{"side": "left", "gap_m": 0, "height_m": 12, "depth_m": 8}, {"side": "right", "gap_m": 0, "height_m": 15, "depth_m": 8}]}, spec.get("site") or {})
    ctx = DN.load_context(PD)
    gone = drop_party_wall_openings(spec, (ctx or {}).get("blocks") or [])
    print("cửa sổ áp sát nhà liền kề đã bỏ:", [g["id"] for g in gone], flush=True)
    json.dump(spec, open(os.path.join(RD, "design_spec.json"), "w"), ensure_ascii=False)
for s in steps:
    t = time.time()
    try:
        D.STEP_FUNCS[s](PD, "rev1", {}, lambda m: print("   ", m, flush=True))
        print("OK ", s, round(time.time() - t, 1), "s", flush=True)
    except Exception as e:
        print("ERR", s, round(time.time() - t, 1), "s", type(e).__name__, str(e)[-300:], flush=True)
