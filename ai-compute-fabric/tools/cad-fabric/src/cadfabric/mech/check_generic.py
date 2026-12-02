"""Fallback assembly checker: validates single solids + 6-gate B-Rep audit (when META MATES/GROUND declared, full 6 gates; else no_shared_volume)."""
import glob, json, os, sys
import build123d as bd
import assembly_audit

out_dir = sys.argv[1]
parts = {os.path.basename(p)[:-5]: bd.import_brep(p) for p in glob.glob(os.path.join(out_dir, "*.brep"))}
bad = [n for n, s in parts.items() if len(s.solids()) != 1 or not s.is_valid]
results = [{"check": "parts_present", "ok": bool(parts), "detail": "%d parts" % len(parts)},
           {"check": "each_part_one_valid_solid", "ok": not bad, "detail": ", ".join(bad[:10]) or "ok"}]
audit = assembly_audit.audit_brep_dir(out_dir, strict_unannotated=False)
results.extend(audit["results"])
print("GRADE " + json.dumps({"passed": sum(r["ok"] for r in results), "total": len(results), "results": results}))
