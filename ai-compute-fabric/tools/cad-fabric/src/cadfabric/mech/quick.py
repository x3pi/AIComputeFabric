"""Quick Single-Part CAD mode (`cadfabric mech quick`): build, parameterize, BOM-measure & export `part.py` in one fast pass.

Ideal for standalone parametric parts (brackets, enclosures, flanges, pipe tees, gears) without multi-stage assembly planning.
`part.py` contract:
  PARAMS = {"width": {"value": 60, "min": 20, "max": 200, "unit": "mm"}, "bore_d": 20}  # optional
  META = {"COLORS": {"*": "#4A525A"}, "MATERIALS": {"*": "aluminum"}}                      # optional
  def build(): return shape_or_compound
"""
import os
from . import cad_diag, cadlib, engine, exporters, params

STARTER_PART_PY = '''"""Parametric Quick Part (edit `PARAMS` or run `cadfabric mech quick --set width=80`)."""
PARAMS = {
    "width": {"value": 60.0, "min": 20.0, "max": 250.0, "unit": "mm"},
    "depth": {"value": 40.0, "min": 20.0, "max": 200.0, "unit": "mm"},
    "thickness": {"value": 8.0, "min": 3.0, "max": 40.0, "unit": "mm"},
    "bore_d": {"value": 16.0, "min": 4.0, "max": 80.0, "unit": "mm"},
}

META = {
    "COLORS": {"*": "#3D6B99"},
    "MATERIALS": {"*": "aluminum"},
}


def build():
    w = float(PARAMS["width"]["value"])
    d = float(PARAMS["depth"]["value"])
    t = float(PARAMS["thickness"]["value"])
    bd_d = float(PARAMS["bore_d"]["value"])
    plate = cadlib.box(w, d, t, at=(0, 0, 0), center_xy=True, center_z=False)
    boss_h = t * 1.5
    boss = cadlib.cyl(bd_d + 2.0 * t, boss_h, at=(0, 0, t - 0.1), axis="z")
    body = cadlib.union(plate, boss)
    body = cadlib.cut(body, cadlib.cyl(bd_d, t + boss_h + 2.0, at=(0, 0, -1.0), axis="z"))
    edge_off_x = 0.5 * w - t
    edge_off_y = 0.5 * d - t
    for sx in (-1.0, 1.0):
        for sy in (-1.0, 1.0):
            body = cadlib.counterbore_hole(
                body, at=(sx * edge_off_x, sy * edge_off_y, t), axis="-z",
                bore_d=5.5, cbore_d=10.0, cbore_depth=3.0, depth=t + 2.0,
            )
    body.label = "QUICK_BRACKET"
    return body
'''

QUICK_SYSTEM = """You write clean single-file build123d 0.13 parametric CAD code in `part.py` using `cadlib`.
Contract:
- `cadlib` and `build123d as bd` are already imported. Units: mm, Z-up.
- Declare top-level `PARAMS = {name: {"value": v, "min": ..., "max": ..., "unit": "mm"}, ...}` for key user dimensions.
- Declare `META = {"COLORS": {...}, "MATERIALS": {...}}` (standard material names: steel, aluminum, bronze, glass, pla, rubber).
- Define `def build()` returning either one valid `bd.Solid` or a `bd.Compound` of valid labelled solids (`s.label = "NAME"`).
- Reply with ONLY one ```python code block."""

_QUICK_RUNNER = r'''import json, os, runpy, build123d as bd, cad_diag, exporters
try:
    ns = runpy.run_path("model.py", run_name="candidate")
    res = ns["build"]()
    if isinstance(res, bd.Compound):
        kids = list(res.children)
    else:
        sols = list(res.solids()) if hasattr(res, "solids") else [res]
        kids = []
        for idx, s in enumerate(sols):
            if not getattr(s, "label", None):
                s.label = "PART_%02d" % (idx + 1) if len(sols) > 1 else "PART_01"
            kids.append(s)
        res = bd.Compound(label="assembly", children=kids) if len(kids) > 1 or not isinstance(res, bd.Compound) else res
    assert res.children, "build() returned 0 solids"
    for c in res.children:
        v = c.is_valid
        assert (v() if callable(v) else v), "invalid solid: %s" % getattr(c, "label", "?")
    meta = ns.get("META") or {}
    os.makedirs("deliver/stl", exist_ok=True)
    bd.export_step(res, "deliver/assembly.step")
    with open("deliver/meta.json", "w") as f:
        json.dump(meta, f, default=lambda v: list(v))
    bom = exporters.compute_bom(res, meta)
    exporters.export_bom_files(bom, "deliver/bom.json", "deliver/bom.csv")
    for c in res.children:
        name = "".join(ch for ch in str(c.label) if ch.isalnum() or ch == "_")[:60] or "PART"
        bd.export_stl(c, "deliver/stl/%s.stl" % name, tolerance=0.05, angular_tolerance=0.2)
    os.system("tar -C deliver -cf deliver/stl.tar stl && rm -rf deliver/stl")
    sm = bom["summary"]
    print("QUICK_OK parts=%d mass_kg=%.4f bbox=%s" % (sm["total_parts"], sm["total_mass_kg"], sm["assembly_bbox_mm"]))
except Exception as exc:
    print(cad_diag.format_sandbox_failure(exc, locals(), "model.py"))
    raise SystemExit(1)
'''


def init_quick_part(project_dir, code=None):
    """Create `part.py` from `code` or `STARTER_PART_PY` if not already present -> path."""
    os.makedirs(project_dir, exist_ok=True)
    path = os.path.join(project_dir, "part.py")
    if not os.path.isfile(path) or code is not None:
        with open(path, "w", encoding="utf-8") as f:
            f.write(code if code is not None else STARTER_PART_PY)
    return path


def generate_quick_part(project_dir, request, strong_fn, log=print):
    """Ask the configured advisor to write `part.py` for a standalone request."""
    user = "API:\n%s\n\nREQUEST (units mm):\n%s" % (cadlib.CADLIB_DOC, request)
    reply, usage = strong_fn(QUICK_SYSTEM, user, st="plan")
    code = engine.code_block(reply)
    if not code:
        raise RuntimeError("advisor did not return a python code block for part.py")
    init_quick_part(project_dir, code=code)
    log("generated %s (%.3f USD)" % (os.path.join(project_dir, "part.py"), float((usage or {}).get("usd") or 0.0)))
    return os.path.join(project_dir, "part.py")


def run_quick_part(project_dir, box_cls, overrides=None, log=print):
    """Build `part.py` with optional parameter overrides -> `{parts, mass_kg, out_dir, bom}`."""
    project_dir = os.path.abspath(project_dir)
    part_path = os.path.join(project_dir, "part.py")
    if not os.path.isfile(part_path):
        init_quick_part(project_dir)
    with open(part_path, encoding="utf-8") as f:
        part_src = f.read()
    if overrides:
        cur = params.load_overrides(project_dir)
        cur.update(overrides)
        params.save_overrides(project_dir, cur)
    ov = params.load_overrides(project_dir)
    prelude = "import build123d as bd\nimport cadlib\n"
    hw_path = os.path.join(project_dir, "hw.py")
    if os.path.isfile(hw_path):
        with open(hw_path, encoding="utf-8") as f:
            prelude += f.read() + "\n"
    module_src = prelude + part_src + params.override_prelude(ov)

    out_dir = os.path.join(project_dir, "out")
    os.makedirs(out_dir, exist_ok=True)
    with open(cadlib.__file__, encoding="utf-8") as f:
        with open(os.path.join(out_dir, "cadlib.py"), "w", encoding="utf-8") as out_f:
            out_f.write(f.read())
    with open(os.path.join(out_dir, "model.py"), "w", encoding="utf-8") as f:
        f.write(module_src)

    box = box_cls("quick")
    try:
        for mod in (cadlib, cad_diag, exporters):
            with open(mod.__file__, encoding="utf-8") as f:
                box.put(os.path.basename(mod.__file__), f.read())
        box.put("model.py", module_src)
        box.put("quick_run.py", _QUICK_RUNNER)
        rc, out = box.run(["python", "quick_run.py"], 600)
        if rc != 0 or "QUICK_OK" not in out:
            raise RuntimeError("quick part build failed:\n" + out[-1500:])
        box.save_folder("deliver", out_dir)
    finally:
        box.close()

    import json
    bom_path = os.path.join(out_dir, "bom.json")
    bom = {}
    if os.path.isfile(bom_path):
        with open(bom_path, encoding="utf-8") as f:
            bom = json.load(f)
    sm = bom.get("summary") or {}
    report_txt = (
        "# Quick Part Build Report\n\n"
        "- Status: PASS\n"
        "- Parts: %s\n"
        "- Total mass: %.4f kg\n"
        "- BBox (mm): %s\n"
        "- Overrides: %s\n"
        % (sm.get("total_parts", 1), float(sm.get("total_mass_kg") or 0.0), sm.get("assembly_bbox_mm", []), ov or "{}")
    )
    with open(os.path.join(out_dir, "report.md"), "w", encoding="utf-8") as f:
        f.write(report_txt)
    log(report_txt.strip())
    return {"ok": True, "out_dir": out_dir, "bom": bom, "overrides": ov}

