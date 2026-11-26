"""Fallback checker when a project brings no check.py: every part is one valid solid, no two parts share volume. -> "GRADE {json}"."""
import glob, json, os, sys
import build123d as bd
from OCP.BRepAlgoAPI import BRepAlgoAPI_Common
from OCP.BRepGProp import BRepGProp
from OCP.GProp import GProp_GProps

parts = {os.path.basename(p)[:-5]: bd.import_brep(p) for p in glob.glob(os.path.join(sys.argv[1], "*.brep"))}
bad = [n for n, s in parts.items() if len(s.solids()) != 1 or not s.is_valid]
results = [{"check": "parts_present", "ok": bool(parts), "detail": "%d parts" % len(parts)},
           {"check": "each_part_one_valid_solid", "ok": not bad, "detail": ", ".join(bad[:10]) or "ok"}]
boxes = {n: s.bounding_box() for n, s in parts.items()}
hit = []
names = sorted(parts)
for i, a in enumerate(names):
    for b in names[i + 1:]:
        p, q = boxes[a], boxes[b]
        if p.min.X > q.max.X or q.min.X > p.max.X or p.min.Y > q.max.Y or q.min.Y > p.max.Y or p.min.Z > q.max.Z or q.min.Z > p.max.Z:
            continue
        g = GProp_GProps(); BRepGProp.VolumeProperties_s(BRepAlgoAPI_Common(parts[a].wrapped, parts[b].wrapped).Shape(), g)
        if abs(g.Mass()) > 0.5:
            hit.append("%s/%s %.1f" % (a, b, abs(g.Mass())))
results.append({"check": "no_shared_volume", "ok": not hit, "detail": "; ".join(hit[:10]) or "ok"})
print("GRADE " + json.dumps({"passed": sum(r["ok"] for r in results), "total": len(results), "results": results}))
