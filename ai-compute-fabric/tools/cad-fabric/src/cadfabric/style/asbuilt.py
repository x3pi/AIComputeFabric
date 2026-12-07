"""As-built checking for `cadfabric style`: measure the SOLIDS the build produced, not the design grids they came from.

The style build writes every part it exports to `work/parts/<NAME>.brep`. `check()` runs the project's own
`requirements.json` (the same domain-neutral list format and checker as `cadfabric mech`: valid, wall, symmetric, distance
near, no_overlap, connected, bound, ...) on those solids plus the donor chassis solids (`assets/chassis_brep/*.brep`), in the
mech sandbox. Optionally it also runs the mutation analysis of that list. Nothing here knows about motorcycles: the list does.
"""
from __future__ import annotations

import io
import json
import os
import tarfile
import time

PARTS_DIR = os.path.join("work", "parts")


def solid_count(shape) -> int:
    from OCP.TopAbs import TopAbs_SOLID
    from OCP.TopExp import TopExp_Explorer
    exp, n = TopExp_Explorer(shape, TopAbs_SOLID), 0
    while exp.More():
        n += 1
        exp.Next()
    return n


def part_problems(parts: dict) -> dict:
    """{name: problem} for every part (mirrored copies included) that is not one valid closed solid."""
    from .flange_bside import is_valid_shape
    bad = {}
    for name, shp in parts.items():
        n = solid_count(shp)
        if not is_valid_shape(shp):
            bad[name] = "invalid B-rep"
        elif n != 1:
            bad[name] = "%d solids" % n
    return bad


def write_parts(parts: dict, project_dir: str) -> str:
    from OCP.BRepTools import BRepTools
    folder = os.path.join(project_dir, PARTS_DIR)
    os.makedirs(folder, exist_ok=True)
    for f in os.listdir(folder):
        if f.endswith(".brep"):
            os.remove(os.path.join(folder, f))
    for name, shp in parts.items():
        BRepTools.Write_s(shp, os.path.join(folder, name + ".brep"))
    return folder


def _select(text: str, only) -> str:
    if not only:
        return text
    data = json.loads(text)
    keep = set(only)
    data["requirements"] = [r for r in data["requirements"] if r.get("id") in keep]
    if not data["requirements"]:
        raise ValueError("no requirement has one of the ids %s" % sorted(keep))
    return json.dumps(data, ensure_ascii=False)


def check(project_dir: str, chassis_brep_dir: str | None = None, only=None, mutation: bool = False,
          mutation_parts: int = 40, mutation_seconds: float = 300.0, backend: str = "auto", timeout: int = 7200, log=print) -> dict:
    """-> {"grade": {...} | None, "mutation": {...} | None, "error": str | None}; also written to out/asbuilt_check.json."""
    from ..mech import mutate, reqcheck, sandbox
    req_path = os.path.join(project_dir, "requirements.json")
    parts_dir = os.path.join(project_dir, PARTS_DIR)
    result = {"grade": None, "mutation": None, "error": None, "only": sorted(only) if only else None}
    if not os.path.isfile(req_path):
        result["error"] = "no requirements.json in the project: nothing of the built solids is checked"
    elif not os.path.isdir(parts_dir) or not any(f.endswith(".brep") for f in os.listdir(parts_dir)):
        result["error"] = "no %s/*.brep: run `cadfabric style build` first" % PARTS_DIR
    if result["error"]:
        return _save(project_dir, result)
    with open(req_path, encoding="utf-8") as f:
        text = _select(f.read(), only)
    entries, problems = reqcheck.load(text)
    if problems:
        result["error"] = "requirements.json: " + "; ".join(problems)
        return _save(project_dir, result)

    chassis = chassis_brep_dir or os.path.join(project_dir, "assets", "chassis_brep")
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as tf:
        names = set()
        for folder in (parts_dir, chassis if os.path.isdir(chassis) else None):
            for fn in sorted(os.listdir(folder)) if folder else ():
                if fn.endswith(".brep"):
                    if fn in names:
                        raise ValueError("part name %s is both a built part and a chassis part" % fn[:-5])
                    names.add(fn)
                    tf.add(os.path.join(folder, fn), arcname="out/" + fn)
    box = sandbox.get_box_cls(backend)("style", memory="10g")
    started = time.time()
    try:
        box.push_tar(buf.getvalue())
        for mod in (reqcheck, mutate):
            with open(mod.__file__, encoding="utf-8") as f:
                box.put(os.path.basename(mod.__file__), f.read())
        box.put("requirements.json", text)
        log("[style check] %d entries on %d solids ..." % (len(entries), len(names)))
        rc, out = box.run(["python", "reqcheck.py", "out"], timeout)
        line = next((x for x in reversed(out.splitlines()) if x.startswith("GRADE ")), None)
        if not line:
            raise RuntimeError("reqcheck failed (exit %d): %s" % (rc, out[-600:]))
        result["grade"] = json.loads(line[6:])
        result["seconds"] = round(time.time() - started, 1)
        if mutation and result["grade"]["passed"] == result["grade"]["total"]:
            rc, out = box.run(["python", "mutate.py", "out", "requirements.json", str(mutation_parts), str(mutation_seconds)],
                              int(mutation_seconds) + 1800)
            line = next((x for x in reversed(out.splitlines()) if x.startswith("MUTATION ")), None)
            result["mutation"] = json.loads(line[9:]) if line else {"error": "mutate.py failed (exit %d): %s" % (rc, out[-400:])}
        elif mutation:
            result["mutation"] = {"error": "not run: the list does not pass on the build yet"}
    except (RuntimeError, ValueError, OSError) as err:
        result["error"] = str(err)[:800]
    finally:
        box.close()
    return _save(project_dir, result)


def _save(project_dir, result):
    os.makedirs(os.path.join(project_dir, "out"), exist_ok=True)
    with open(os.path.join(project_dir, "out", "asbuilt_check.json"), "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=1)
    return result


def summary_lines(result: dict) -> list[str]:
    if result.get("error"):
        return ["AS-BUILT: NOT CHECKED — " + result["error"]]
    g = result["grade"]
    lines = ["AS-BUILT: %d/%d requirement entries pass on the built solids" % (g["passed"], g["total"])]
    lines += ["  FAIL %s: %s" % (x.get("id", "?"), x["detail"][:300]) for x in g["results"] if not x["ok"]]
    m = result.get("mutation")
    if m and m.get("score") is not None:
        lines.append("  list strength: %d/%d mutants caught, %d blind spots" % (m["killed"], m["mutants"], len(m["survivors"])))
    elif m:
        lines.append("  list strength: " + m.get("error", "?"))
    return lines
