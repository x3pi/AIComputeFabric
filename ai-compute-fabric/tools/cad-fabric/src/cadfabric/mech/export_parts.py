"""Run a model file (build() returns the Compound, META holds the metadata) -> <label>.brep per part plus meta.json."""
import json, os, runpy, sys
from OCP.BRepTools import BRepTools

ns = {}
try:
    ns = runpy.run_path(sys.argv[1], run_name="candidate")
    out = sys.argv[2]
    os.makedirs(out, exist_ok=True)
    seen = set()
    for c in ns["build"]().children:
        name = "".join(ch for ch in str(c.label) if ch.isalnum() or ch == "_")[:60] or "unnamed"
        assert name not in seen, "two parts are labelled " + name
        seen.add(name)
        BRepTools.Write_s(c.wrapped, os.path.join(out, name + ".brep"))
    with open(os.path.join(out, "meta.json"), "w") as f:
        json.dump(ns.get("META"), f, default=lambda v: list(v))
except Exception as exc:
    try:
        import cad_diag
        print(cad_diag.format_sandbox_failure(exc, ns, sys.argv[1]))
    except Exception:
        import traceback
        traceback.print_exc()
    sys.exit(1)
