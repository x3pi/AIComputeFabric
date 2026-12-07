"""How strong is a project's requirement list? Mutation analysis on the delivered solids ("test the tests").

The parts that passed are changed on purpose, one change at a time, by operators that know nothing about the product: move a part,
stretch it along one axis, fill its round holes, remove it. Each changed model is measured again with the same `requirements.json`.
A change that no entry notices ("survivor") is a blind spot of the list: the build could be that wrong and still be reported as passing.
The kill rate is a measured number for the list, not for the design; a survivor is not always a defect (a part whose position the
specification leaves free survives a move), so the result is information for whoever reads the list, never a pass/fail gate.

Runs inside the sandbox next to `reqcheck.py`:  python mutate.py out requirements.json [max_parts] [seconds]  ->  MUTATION {json}
Without build123d (on the host) only `summary()` and `markdown()` are used."""
import glob, json, math, os, sys, time

OPS = ("move_x", "move_y", "move_z", "stretch_x", "stretch_y", "stretch_z", "fill_holes", "drop")
STEP_MM, STEP_REL = 1.0, 0.02          # a change is max(1 mm, 2% of the part's diagonal): well above the default 0.2 mm tolerance


def _selectors(r):
    return [r[k] for k in ("part", "a", "b", "to") if r.get(k)]


def affected(entry, part, reqcheck):
    """Does changing `part` need `entry` to be measured again? (counting and connectivity depend on every part)"""
    if entry["check"] in ("parts", "connected"):
        return True
    return any(s == reqcheck.WHOLE or reqcheck._select({part: None}, s) for s in _selectors(entry))


def _delta(shape, reqcheck):
    lo, hi = reqcheck._box(shape)
    return max(STEP_MM, STEP_REL * math.dist(lo, hi))


def mutant(shape, op, d, reqcheck):
    """-> the changed shape (build123d), or None when the operator does not apply (no hole to fill) or the kernel fails."""
    import build123d as bd
    from OCP.BRepBuilderAPI import BRepBuilderAPI_GTransform, BRepBuilderAPI_Transform
    from OCP.gp import gp_GTrsf, gp_Mat, gp_Trsf, gp_Vec, gp_XYZ
    if op.startswith("move_"):
        v = [0.0, 0.0, 0.0]; v[reqcheck.AXES[op[-1]]] = d
        tr = gp_Trsf(); tr.SetTranslation(gp_Vec(*v))
        return bd.Shape.cast(BRepBuilderAPI_Transform(shape.wrapped, tr, True).Shape())
    if op.startswith("stretch_"):
        k = reqcheck.AXES[op[-1]]
        lo, hi = reqcheck._box(shape)
        size = hi[k] - lo[k]
        if size < 1e-6:
            return None
        f = (size + d) / size
        diag = [1.0, 1.0, 1.0]; diag[k] = f
        shift = [0.0, 0.0, 0.0]; shift[k] = lo[k] * (1 - f)          # the low side stays where it is, the part grows by d
        g = gp_GTrsf(); g.SetVectorialPart(gp_Mat(diag[0], 0, 0, 0, diag[1], 0, 0, 0, diag[2])); g.SetTranslationPart(gp_XYZ(*shift))
        b = BRepBuilderAPI_GTransform(shape.wrapped, g, True)
        return bd.Shape.cast(b.Shape()) if b.IsDone() else None
    if op == "fill_holes":
        holes = [h for h in reqcheck.round_features(shape) if h["hole"]]
        if not holes:
            return None
        out = shape
        for h in holes:
            axis = bd.Vector(*h["dir"])
            base = bd.Vector(*h["centre"]) + axis * h["t0"]
            plug = bd.Solid.make_cylinder(h["d"] / 2 + 1e-3, h["t1"] - h["t0"], bd.Plane(origin=base, z_dir=axis))
            out = out.fuse(plug)
        return out.clean()
    return None


def run(parts, list_text, max_parts=40, seconds=300.0, log=None):
    import reqcheck
    started = time.time()
    entries, _ = reqcheck.load(list_text)
    base, cache = {}, {}
    for r in entries:
        try:
            base[r["id"] + "\0" + r["check"]] = bool(reqcheck.measure(r, parts, cache)[0])
        except Exception:                                                       # noqa: BLE001 - cannot run = not passing
            base[r["id"] + "\0" + r["check"]] = False
    key = lambda r: r["id"] + "\0" + r["check"]
    live = [r for r in entries if base[key(r)]]
    failing = sorted({r["id"] for r in entries if not base[key(r)]})
    referenced = {n for n in parts if any(affected(r, n, reqcheck) and r["check"] not in ("parts", "connected") for r in live)}
    names = sorted(parts)
    if len(names) > max_parts:                                                  # evenly spread, deterministic
        step = len(names) / float(max_parts)
        names = [names[int(i * step)] for i in range(max_parts)]
    results, stopped = [], False
    for n in names:
        d = _delta(parts[n], reqcheck)
        for op in OPS:
            if time.time() - started > seconds:
                stopped = True; break
            if op == "drop":
                changed = {k: v for k, v in parts.items() if k != n}
            else:
                try:
                    m = mutant(parts[n], op, d, reqcheck)
                except Exception:                                               # noqa: BLE001 - an operator the kernel cannot do is skipped
                    m = None
                if m is None:
                    continue
                changed = dict(parts); changed[n] = m
            killers, mcache = [], {k: v for k, v in cache.items() if k != n}
            for r in live:
                if not affected(r, n, reqcheck):
                    continue
                try:
                    ok = reqcheck.measure(r, changed, mcache)[0]
                except Exception:                                               # noqa: BLE001
                    ok = False
                if not ok:
                    killers.append(r["id"])
            results.append({"part": n, "op": op, "delta": round(d, 3), "killed_by": sorted(set(killers))})
            if log:
                log("%s %s: %s" % (n, op, ", ".join(killers) or "SURVIVED"))
        if stopped:
            break
    return summary(results, parts=len(parts), tried_parts=len({x["part"] for x in results}), failing=failing,
                   unreferenced=sorted(set(parts) - referenced), seconds=round(time.time() - started, 1), stopped=stopped)


def summary(results, **extra):
    killed = sum(1 for x in results if x["killed_by"])
    by_op = {}
    for x in results:
        b = by_op.setdefault(x["op"], [0, 0]); b[1] += 1; b[0] += bool(x["killed_by"])
    return dict(extra, mutants=len(results), killed=killed, score=(round(killed / len(results), 4) if results else None),
                by_op=by_op, survivors=[x for x in results if not x["killed_by"]], results=results)


OP_WORDS = {"move_x": "dời theo X", "move_y": "dời theo Y", "move_z": "dời theo Z", "stretch_x": "kéo dài theo X", "stretch_y": "kéo dài theo Y",
            "stretch_z": "kéo dài theo Z", "fill_holes": "lấp hết lỗ tròn", "drop": "bỏ hẳn chi tiết"}


def markdown(m, limit=40):
    """The report section (Vietnamese, like the rest of the report)."""
    if not m or m.get("error"):
        return ["## Độ mạnh của danh sách kiểm (đột biến hình học)", "", "Không chạy được: %s" % ((m or {}).get("error") or "chưa chạy"), ""]
    lines = ["## Độ mạnh của danh sách kiểm (đột biến hình học, chỉ để tham khảo)", "",
             "Mô hình đã đạt được sửa sai có chủ đích, mỗi lần một chỗ (dời, kéo dài, lấp lỗ, bỏ chi tiết), rồi đo lại bằng `requirements.json`. "
             "Một thay đổi không phép kiểm nào phát hiện là **điểm mù**: bản dựng sai như vậy vẫn được báo đạt.", "",
             "- Bắt được: **%d/%d** đột biến (%s) trên %d/%d chi tiết, %.0f s%s" % (
                 m["killed"], m["mutants"], "%.0f%%" % (100 * m["score"]) if m["score"] is not None else "—", m.get("tried_parts", 0), m.get("parts", 0),
                 m.get("seconds", 0), ", dừng sớm vì hết thời gian" if m.get("stopped") else "")]
    if m.get("by_op"):
        lines.append("- Theo loại: " + ", ".join("%s %d/%d" % (OP_WORDS.get(k, k), v[0], v[1]) for k, v in sorted(m["by_op"].items())))
    if m.get("failing"):
        lines.append("- Không dùng (đang trượt trên bản gốc): " + ", ".join(m["failing"]))
    if m.get("unreferenced"):
        u = m["unreferenced"]
        lines.append("- %d chi tiết không có phép kiểm riêng nào (chỉ đếm/nối): %s%s" % (len(u), ", ".join(u[:20]), " …" if len(u) > 20 else ""))
    if m.get("survivors"):
        lines += ["", "Điểm mù (đột biến sống sót, %d):" % len(m["survivors"]), ""]
        lines += ["- %s: %s %.2f mm" % (x["part"], OP_WORDS.get(x["op"], x["op"]), x["delta"]) if x["op"] != "drop" and x["op"] != "fill_holes"
                  else "- %s: %s" % (x["part"], OP_WORDS.get(x["op"], x["op"])) for x in m["survivors"][:limit]]
        if len(m["survivors"]) > limit:
            lines.append("- … và %d đột biến khác (work/mutation.json)" % (len(m["survivors"]) - limit))
    return lines + [""]


def main(folder, list_path, max_parts=40, seconds=300.0):
    import build123d as bd
    parts = {os.path.basename(p)[:-5]: bd.import_brep(p) for p in glob.glob(os.path.join(folder, "*.brep"))}
    with open(list_path, encoding="utf-8") as f:
        text = f.read()
    out = run(parts, text, int(max_parts), float(seconds), log=lambda s: print(s, flush=True))
    print("MUTATION " + json.dumps(out))


if __name__ == "__main__":
    main(*sys.argv[1:5])
