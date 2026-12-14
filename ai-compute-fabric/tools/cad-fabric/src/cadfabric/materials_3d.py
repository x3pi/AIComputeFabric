"""3D view of a standard part from the materials library.

Each standard part carries a `cadlib_helper` call such as
`cadlib.nema_motor(17, body_len=40.0, shaft_len=24.0, at=..., axis='z')`.
The host parses that text with `ast` (never `exec`): only a whitelisted `cadlib.<fn>(...)` with
literal numbers / strings / tuples is accepted, because users can type their own helper text.
The geometry is then rebuilt with CadQuery (present in every install, unlike build123d which
only lives in the mech Docker image) in a child process:

    python -I materials_3d.py OUT.step   < {"fn": ..., "args": [...], "kwargs": {...}, "color": "#rrggbb", "name": ...}

The shapes follow the same dimensions as `mech/cadlib.py`; most catalog entries are envelopes
(the helper text is a placeholder for the real part), and the UI says so.
"""
import ast
import json
import math
import sys

BUILDER_VERSION = "4"

# fn -> (positional parameter names in cadlib order, allowed keyword names)
SIGNATURES = {
    "box": (("lx", "ly", "lz"), ("center_xy", "center_z")),
    "cyl": (("d", "length"), ("axis", "centered")),
    "tube": (("od", "id", "length"), ("axis", "centered")),
    "cone": (("d1", "d2", "length"), ("axis", "centered")),
    "sphere": (("d",), ()),
    "flange": (("od", "id", "thickness", "bolt_circle_d", "bolt_count", "bolt_d"), ("axis", "centered")),
    "bearing": (("id", "od", "width"), ("axis", "centered")),
    "hex_nut": (("size",), ("axis", "centered")),
    "iso_bolt": (("size", "length", "standard"), ("axis", "centered")),
    "nema_motor": (("frame", "body_len", "shaft_len"), ("axis",)),
    "linear_rail_block": (("series", "rail_len", "block_pos"), ("axis",)),
    "rhs_beam": (("w", "h", "t", "length"), ("axis", "centered")),
    "shs_beam": (("b", "t", "length"), ("axis", "centered")),
    "h_beam": (("h", "b", "tw", "tf", "length"), ("axis", "centered")),
    "extrusion_profile": (("size", "length"), ("axis", "centered")),
}
NEEDS_BASE = {"countersink_hole", "counterbore_hole", "bearing_seat_cut", "bolted_joint_pair", "saddle_trim"}
MAX_DIM_MM = 20000.0


class HelperError(ValueError):
    pass


def _literal(node):
    if isinstance(node, ast.Constant) and node.value is Ellipsis:
        return Ellipsis
    try:
        v = ast.literal_eval(node)
    except (ValueError, TypeError, SyntaxError) as e:
        raise HelperError("tham số không phải hằng số: %s" % ast.unparse(node)[:40]) from e
    _check_value(v)
    return v


def _check_value(v):
    if isinstance(v, bool) or v is None:
        return
    if isinstance(v, (int, float)):
        if not math.isfinite(v) or abs(v) > MAX_DIM_MM:
            raise HelperError("kích thước ngoài phạm vi: %r" % (v,))
        return
    if isinstance(v, str):
        if len(v) > 20:
            raise HelperError("chuỗi quá dài")
        return
    if isinstance(v, tuple) and len(v) <= 3:
        for x in v:
            if isinstance(x, bool) or not isinstance(x, (int, float)):
                raise HelperError("toạ độ phải là số")
            _check_value(x)
        return
    raise HelperError("kiểu tham số không hỗ trợ: %s" % type(v).__name__)


def parse_helper(text):
    """`cadlib.fn(...)` text -> {"fn", "args", "kwargs"}; raises HelperError with a Vietnamese reason."""
    text = str(text or "").strip()
    if not text:
        raise HelperError("linh kiện này chưa có lệnh dựng hình (cadlib helper)")
    if len(text) > 300:
        raise HelperError("lệnh dựng hình quá dài")
    try:
        tree = ast.parse(text, mode="eval")
    except SyntaxError as e:
        raise HelperError("lệnh dựng hình sai cú pháp") from e
    call = tree.body
    if not (isinstance(call, ast.Call) and isinstance(call.func, ast.Attribute)
            and isinstance(call.func.value, ast.Name) and call.func.value.id == "cadlib"):
        raise HelperError("chỉ hỗ trợ dạng cadlib.<hàm>(...)")
    fn = call.func.attr
    if fn in NEEDS_BASE:
        raise HelperError("cadlib.%s là thao tác khoét trên một chi tiết nền, không tự tạo ra hình riêng" % fn)
    if fn not in SIGNATURES:
        raise HelperError("chưa hỗ trợ xem 3D cho cadlib.%s" % fn)
    pos_names, kw_names = SIGNATURES[fn]
    if len(call.args) > len(pos_names) or any(isinstance(a, ast.Starred) for a in call.args):
        raise HelperError("cadlib.%s nhận quá nhiều tham số" % fn)
    kwargs = {}
    for name, node in zip(pos_names, call.args):
        kwargs[name] = _literal(node)
    for kw in call.keywords:
        if kw.arg is None:
            raise HelperError("không hỗ trợ **kwargs")
        if kw.arg == "at":                     # placement in the user's model; the preview sits at the origin
            _literal(kw.value)
            continue
        if kw.arg not in pos_names and kw.arg not in kw_names:
            raise HelperError("cadlib.%s không có tham số %s" % (fn, kw.arg))
        if kw.arg in kwargs:
            raise HelperError("tham số %s bị lặp" % kw.arg)
        kwargs[kw.arg] = _literal(kw.value)
    if any(v is Ellipsis for v in kwargs.values()):
        missing = [k for k, v in kwargs.items() if v is Ellipsis]
        raise HelperError("thiếu giá trị cho %s" % ", ".join(missing))
    return {"fn": fn, "kwargs": kwargs}


def detailed_entry(item):
    """(variants, default, note) when the item is a built-in part with a detailed model, else None."""
    if (item or {}).get("origin") != "builtin":
        return None
    from . import parts3d
    return parts3d.variants(item.get("id") or "")


def spec_for_item(item, variant=None):
    """Item dict from materials.get_item -> build spec (raises HelperError).
    Built-in parts get the detailed model from parts3d.py (with a size variant); anything else
    (user / web items) falls back to the envelope described by its cadlib helper text."""
    if (item or {}).get("kind") != "standard_part":
        raise HelperError("chỉ linh kiện / chi tiết tiêu chuẩn mới có hình 3D")
    det = detailed_entry(item)
    if det:
        vs, default, _note = det
        v = variant or default
        if v not in vs:
            raise HelperError("kích cỡ không có trong danh mục: %s" % str(v)[:40])
        spec = {"part": item["id"], "variant": v}
    else:
        spec = parse_helper(item.get("cadlib_helper"))
    col = str(item.get("color_hex") or "")
    spec["color"] = col if (len(col) == 7 and col.startswith("#") and all(c in "0123456789abcdefABCDEF" for c in col[1:])) else "#8a96a3"
    spec["name"] = "".join(c if (c.isalnum() or c in "-_") else "_" for c in str(item.get("id") or "part"))[:60] or "part"
    spec["v"] = BUILDER_VERSION
    return spec


def mesh_for_item(data_dir, item, timeout=None, variant=None):
    """Host side: item -> (http_code, body). body = stepmesh JSON bytes (same format as /api/stepmesh) or {"error"}.
    Built once per (spec, builder version) and cached in <data_dir>/exports/matmesh-<hash>.json."""
    from . import tunables as _tn
    timeout = _tn.get("materials_3d.mesh_for_item.timeout_s") if timeout is None else timeout
    import hashlib
    import os
    import subprocess
    import threading
    from . import cq_backend
    try:
        spec = spec_for_item(item, variant)
    except HelperError as e:
        return 422, {"error": str(e)}
    det = detailed_entry(item)
    here = os.path.dirname(os.path.abspath(__file__))
    h = hashlib.sha256(json.dumps(spec, sort_keys=True).encode())
    for fn in ("materials_3d.py", "parts3d.py", "stepmesh.py"):      # a changed model / mesher never serves an old cached mesh
        try:
            with open(os.path.join(here, fn), "rb") as f:
                h.update(f.read())
        except OSError:
            pass
    key = h.hexdigest()[:20]
    exp_dir = os.path.join(data_dir, "exports")
    os.makedirs(exp_dir, exist_ok=True)
    out_json = os.path.join(exp_dir, "matmesh-%s.json" % key)
    if os.path.isfile(out_json) and os.path.getsize(out_json) > 0:
        with open(out_json, "rb") as f:
            return 200, f.read()
    tid = "%d.%d" % (os.getpid(), threading.get_ident())
    step = os.path.join(exp_dir, "matmesh-%s.%s.step" % (key, tid))
    try:
        r = subprocess.run([sys.executable, "-I", os.path.join(here, "materials_3d.py"), step], input=json.dumps(spec).encode(),
                           capture_output=True, timeout=timeout, env=cq_backend.worker_env(), **cq_backend.NOWIN)
        if r.returncode != 0 or not os.path.isfile(step):
            err = r.stderr.decode("utf-8", "replace").strip().splitlines()
            last = err[-1] if err else ""
            why = last.split("HelperError: ", 1)[1] if "HelperError: " in last else "không dựng được hình 3D cho linh kiện này"
            return 422, {"error": why}
        r = subprocess.run([sys.executable, "-I", os.path.join(here, "stepmesh.py"), step], capture_output=True, timeout=timeout,
                           env=cq_backend.worker_env(), **cq_backend.NOWIN)
        if r.returncode != 0 or not r.stdout.startswith(b"{"):
            return 422, {"error": "không chuyển được hình 3D sang lưới tam giác"}
    except subprocess.TimeoutExpired:
        return 504, {"error": "dựng hình 3D quá lâu"}
    finally:
        try:
            os.remove(step)
        except OSError:
            pass
    mesh = json.loads(r.stdout)
    if det:
        mesh.update({"variants": det[0], "variant": spec["variant"], "note": det[2], "detailed": True})
    else:
        mesh.update({"variants": [], "variant": "", "note": "hình bao theo lệnh cadlib của linh kiện", "detailed": False})
    body = json.dumps(mesh, separators=(",", ":")).encode()
    tmp = "%s.%s.tmp" % (out_json, tid)
    with open(tmp, "wb") as f:
        f.write(body)
    os.replace(tmp, out_json)
    return 200, body


# ---------------------------------------------------------------- child process (CadQuery)

_ISO_NOMINAL_D = {"M3": 3.0, "M4": 4.0, "M5": 5.0, "M6": 6.0, "M8": 8.0, "M10": 10.0,
                  "M12": 12.0, "M14": 14.0, "M16": 16.0, "M20": 20.0, "M24": 24.0, "M30": 30.0}


def _num(v, name, positive=True):
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        raise HelperError("%s phải là số" % name)
    v = float(v)
    if positive and v <= 0:
        raise HelperError("%s phải lớn hơn 0" % name)
    return v


def _axis_vec(axis):
    if isinstance(axis, str):
        a = axis.strip().lower()
        sign = -1.0 if a.startswith("-") else 1.0
        a = a.lstrip("+-")
        base = {"x": (1.0, 0.0, 0.0), "y": (0.0, 1.0, 0.0), "z": (0.0, 0.0, 1.0)}.get(a)
        if base is None:
            raise HelperError("trục không hợp lệ: %s" % axis)
        return tuple(sign * c for c in base)
    if isinstance(axis, (tuple, list)) and len(axis) == 3:
        n = math.sqrt(sum(float(c) ** 2 for c in axis))
        if n < 1e-9:
            raise HelperError("trục bằng 0")
        return tuple(float(c) / n for c in axis)
    raise HelperError("trục không hợp lệ")


def _plane(cq, axis, origin=(0.0, 0.0, 0.0)):
    n = _axis_vec(axis)
    ref = (1.0, 0.0, 0.0) if abs(n[2]) > 0.9 else (0.0, 0.0, 1.0)   # same rule as cadlib.plane_at, so profiles face the same way
    xd = (ref[1] * n[2] - ref[2] * n[1], ref[2] * n[0] - ref[0] * n[2], ref[0] * n[1] - ref[1] * n[0])  # ref x n
    return cq.Plane(origin=origin, xDir=xd, normal=n)


def _shift(axis, dist):
    n = _axis_vec(axis)
    return tuple(c * dist for c in n)


def _start(axis, length, centered):
    return _shift(axis, -0.5 * length) if centered else (0.0, 0.0, 0.0)


def _prism(cq, sketch_fn, length, axis, centered):
    """Extrude the 2D profile drawn by `sketch_fn(workplane)` along `axis`."""
    wp = cq.Workplane(_plane(cq, axis, _start(axis, length, centered)))
    return sketch_fn(wp).extrude(length)


def _metric_d(size):
    if isinstance(size, (int, float)) and not isinstance(size, bool):
        return _num(size, "size")
    return _ISO_NOMINAL_D.get(str(size or "M8").strip().upper().split("-")[0], 8.0)


def build(spec):
    """-> list of (label, cq.Workplane)."""
    import cadquery as cq
    fn, k = spec["fn"], dict(spec["kwargs"])
    axis = k.get("axis", "x" if fn == "linear_rail_block" else "z")   # same defaults as mech/cadlib.py
    centered = bool(k.get("centered", False))
    if fn == "box":
        lx, ly, lz = (_num(k.get(n), n) for n in ("lx", "ly", "lz"))
        cxy, cz = k.get("center_xy", True), k.get("center_z", False)
        return [("body", cq.Workplane("XY").box(lx, ly, lz, centered=(bool(cxy), bool(cxy), bool(cz))))]
    if fn == "cyl":
        d, ln = _num(k.get("d"), "d"), _num(k.get("length"), "length")
        return [("body", _prism(cq, lambda w: w.circle(d / 2), ln, axis, centered))]
    if fn == "tube":
        od, ln = _num(k.get("od"), "od"), _num(k.get("length"), "length")
        idv = _num(k.get("id") or 0, "id", positive=False)
        if idv >= od:
            raise HelperError("đường kính trong phải nhỏ hơn đường kính ngoài")
        return [("body", _prism(cq, lambda w: w.circle(od / 2).circle(idv / 2) if idv > 0 else w.circle(od / 2), ln, axis, centered))]
    if fn == "cone":
        d1, d2, ln = _num(k.get("d1"), "d1", False), _num(k.get("d2"), "d2", False), _num(k.get("length"), "length")
        pl = _plane(cq, axis, _start(axis, ln, centered))
        s = cq.Solid.makeCone(d1 / 2, d2 / 2, ln, cq.Vector(*pl.origin.toTuple()), cq.Vector(*pl.zDir.toTuple()))
        return [("body", cq.Workplane("XY").add(s))]
    if fn == "sphere":
        return [("body", cq.Workplane("XY").sphere(_num(k.get("d"), "d") / 2))]
    if fn == "flange":
        od, th = _num(k.get("od"), "od"), _num(k.get("thickness"), "thickness")
        idv = _num(k.get("id") or 0, "id", positive=False)
        bc, cnt, bdia = (k.get("bolt_circle_d") or 0), int(k.get("bolt_count") or 0), (k.get("bolt_d") or 0)
        body = _prism(cq, lambda w: w.circle(od / 2), th, axis, centered)
        cut_len = th + 2.0
        if idv > 0:
            body = body.cut(_prism(cq, lambda w: w.circle(idv / 2), cut_len, axis, True).translate(_shift(axis, 0 if centered else th / 2)))
        if bc and cnt and bdia:
            holes = _prism(cq, lambda w: w.polarArray(float(bc) / 2, 0, 360, min(cnt, 64)).circle(float(bdia) / 2), cut_len, axis, True)
            body = body.cut(holes.translate(_shift(axis, 0 if centered else th / 2)))
        return [("body", body)]
    if fn == "bearing":
        idv, od, w = _num(k.get("id"), "id"), _num(k.get("od"), "od"), _num(k.get("width"), "width")
        if od <= idv:
            raise HelperError("đường kính ngoài vòng bi phải lớn hơn đường kính trong")
        body = _prism(cq, lambda p: p.circle(od / 2).circle(idv / 2), w, axis, centered)
        mo, mi = idv + 0.80 * (od - idv), idv + 0.22 * (od - idv)
        g = max(0.4, min(1.5, 0.12 * w))
        if mo > mi + 0.5 and w > 2.4 * g:
            z0 = -0.5 * w if centered else 0.0
            for off in (z0 - 0.2, z0 + w - g):
                ring = cq.Workplane(_plane(cq, axis, _shift(axis, off))).circle(mo / 2).circle(mi / 2).extrude(g + 0.2)
                body = body.cut(ring)
        return [("body", body)]
    if fn == "hex_nut":
        d = _metric_d(k.get("size", "M8"))
        th, flat = max(2.2, 0.85 * d), max(d + 2.0, 1.62 * d)
        # cadlib.hex_nut applies its plane twice (sketch on the plane, then extrude on it again), which turns the hexagon 30 deg
        return [("body", _prism(cq, lambda w: w.transformed(rotate=(0, 0, 30)).polygon(6, 2 * flat / math.sqrt(3.0)).circle(d / 2), th, axis, centered))]
    if fn == "iso_bolt":
        d = _metric_d(k.get("size", "M8"))
        ln = max(d, _num(k.get("length", 25.0), "length"))
        head_h, flat = max(2.0, 0.65 * d), max(d + 2.0, 1.62 * d)
        head = cq.Workplane(_plane(cq, axis, _shift(axis, -head_h))).polygon(6, 2 * flat / math.sqrt(3.0)).extrude(head_h)
        shank = cq.Workplane(_plane(cq, axis, _shift(axis, -0.1))).circle(d / 2).extrude(ln + 0.1)
        bolt = head.union(shank)
        if centered:
            bolt = bolt.translate(_shift(axis, -0.5 * ln))
        return [("body", bolt)]
    if fn == "nema_motor":
        specs = {17: (42.3, 22.0, 2.0, 5.0), 23: (57.2, 38.1, 1.6, 8.0), 24: (60.0, 50.0, 3.0, 14.0), 34: (86.0, 73.0, 2.0, 14.0)}
        frame = k.get("frame", 17)
        w, pd, ph, sd = specs.get(int(frame) if isinstance(frame, (int, float)) else 17, specs[17])
        bl, sl = _num(k.get("body_len", 40.0), "body_len"), _num(k.get("shaft_len", 24.0), "shaft_len")
        body = cq.Workplane(_plane(cq, axis, _shift(axis, -bl))).rect(w, w).extrude(bl).edges("|Z").fillet(0.08 * w) \
            if _axis_vec(axis) in ((0.0, 0.0, 1.0), (0.0, 0.0, -1.0)) else \
            cq.Workplane(_plane(cq, axis, _shift(axis, -bl))).rect(w, w).extrude(bl)
        pilot = cq.Workplane(_plane(cq, axis)).circle(pd / 2).extrude(ph)
        shaft = cq.Workplane(_plane(cq, axis, _shift(axis, ph))).circle(sd / 2).extrude(sl)
        return [("body", body), ("pilot", pilot), ("shaft", shaft)]
    if fn == "linear_rail_block":
        specs = {"MGN12": (12.0, 8.0, 27.0, 10.0, 45.4, 3.0), "MGN15": (15.0, 10.0, 32.0, 12.0, 58.8, 4.0),
                 "HGR20": (20.0, 17.5, 44.0, 22.0, 77.5, 8.0)}
        rw, rh, bw, bh, blen, z_off = specs.get(str(k.get("series", "MGN12")).strip().upper(), specs["MGN12"])
        rl, bp = _num(k.get("rail_len", 200.0), "rail_len"), _num(k.get("block_pos", 0.0), "block_pos", positive=False)
        rail = cq.Workplane(_plane(cq, axis)).rect(rw, rh).extrude(rl)
        bo = tuple(a + b for a, b in zip(_shift(axis, bp), (0.0, 0.0, z_off)))
        block = cq.Workplane(_plane(cq, axis, bo)).rect(bw, bh).extrude(blen)
        return [("rail", rail), ("block", block)]
    if fn in ("rhs_beam", "shs_beam"):
        if fn == "shs_beam":
            w = h = _num(k.get("b"), "b")
        else:
            w, h = _num(k.get("w"), "w"), _num(k.get("h"), "h")
        t, ln = _num(k.get("t"), "t"), _num(k.get("length"), "length")
        if 2 * t >= min(w, h):
            raise HelperError("thành ống 2·t phải nhỏ hơn cạnh")
        ro = min(2.0 * t, 0.25 * min(w, h))
        ri = max(0.5, ro - t)
        outer = _prism(cq, lambda p: p.sketch().rect(w, h).vertices().fillet(ro).finalize(), ln, axis, centered)
        inner = _prism(cq, lambda p: p.sketch().rect(w - 2 * t, h - 2 * t).vertices().fillet(ri).finalize(), ln + 2, axis, True)
        return [("body", outer.cut(inner.translate(_shift(axis, 0 if centered else ln / 2))))]
    if fn == "h_beam":
        h, b, tw, tf, ln = (_num(k.get(n), n) for n in ("h", "b", "tw", "tf", "length"))
        if 2 * tf >= h or tw >= b:
            raise HelperError("kích thước tiết diện H không hợp lệ")
        pts = [(-b / 2, -h / 2), (b / 2, -h / 2), (b / 2, -h / 2 + tf), (tw / 2, -h / 2 + tf), (tw / 2, h / 2 - tf), (b / 2, h / 2 - tf),
               (b / 2, h / 2), (-b / 2, h / 2), (-b / 2, h / 2 - tf), (-tw / 2, h / 2 - tf), (-tw / 2, -h / 2 + tf), (-b / 2, -h / 2 + tf)]
        return [("body", _prism(cq, lambda p: p.polyline(pts).close(), ln, axis, centered))]
    if fn == "extrusion_profile":
        s, ln = _num(k.get("size", 20.0), "size"), _num(k.get("length", 100.0), "length")
        slot_w, lip_w = 0.28 * s, 0.42 * s
        body = _prism(cq, lambda p: p.sketch().rect(s, s).vertices().fillet(0.06 * s).finalize(), ln, axis, centered)
        cuts = _prism(cq, lambda p: p.circle(0.125 * s), ln + 2, axis, True)
        for ang in (0.0, 90.0, 180.0, 270.0):
            c, sn = math.cos(math.radians(ang)), math.sin(math.radians(ang))
            for dist, rw_, rh_ in ((0.42 * s, 0.22 * s, slot_w), (0.33 * s, 0.12 * s, lip_w)):
                cx, cy = dist * c, dist * sn
                ww, hh = (rw_, rh_) if abs(c) > 0.5 else (rh_, rw_)
                cuts = cuts.union(_prism(cq, lambda p, cx=cx, cy=cy, ww=ww, hh=hh: p.center(cx, cy).rect(ww, hh), ln + 2, axis, True))
        return [("body", body.cut(cuts.translate(_shift(axis, 0 if centered else ln / 2))))]
    raise HelperError("chưa hỗ trợ cadlib.%s" % fn)


def _rgb(col):
    return tuple(int(col[i:i + 2], 16) / 255.0 for i in (1, 3, 5))


def main(argv):
    if len(argv) != 2:
        print("usage: materials_3d.py OUT.step < spec.json", file=sys.stderr)
        return 2
    spec = json.loads(sys.stdin.read())
    import cadquery as cq
    color = spec.get("color") or "#8a96a3"
    if spec.get("part"):
        import importlib.util
        import os
        sp = importlib.util.spec_from_file_location("cf_parts3d", os.path.join(os.path.dirname(os.path.abspath(__file__)), "parts3d.py"))
        p3 = importlib.util.module_from_spec(sp)
        sp.loader.exec_module(p3)
        if spec["part"] not in p3.PARTS:
            print("bad spec", file=sys.stderr)
            return 2
        try:
            parts = p3.build(spec["part"], spec.get("variant"), color)
        except (ValueError, KeyError) as e:
            print("HelperError: %s" % e, file=sys.stderr)
            return 3
    else:
        if spec.get("fn") not in SIGNATURES or not isinstance(spec.get("kwargs"), dict):
            print("bad spec", file=sys.stderr)
            return 2
        try:
            env = build(spec)
        except HelperError as e:
            print("HelperError: %s" % e, file=sys.stderr)
            return 3
        r, g, b = _rgb(color)
        parts = []
        for i, (label, w) in enumerate(env):
            shade = 1.0 if i == 0 else 0.72          # sub-parts (shaft, block, pilot) a little lighter for contrast
            c = (min(1.0, r * shade + (0.25 if i else 0.0)), min(1.0, g * shade + (0.25 if i else 0.0)), min(1.0, b * shade + (0.25 if i else 0.0)))
            parts.append((label, w, "#%02x%02x%02x" % tuple(int(round(x * 255)) for x in c)))
    asm = cq.Assembly(name=spec.get("name") or "part")
    used = set()
    for label, w, col in parts:
        shape = w.val() if isinstance(w, cq.Workplane) and len(w.vals()) == 1 else cq.Compound.makeCompound([v for v in (w.vals() if isinstance(w, cq.Workplane) else [w])])
        solids = shape.Solids() or [shape]
        rgb = _rgb(col)
        base = "".join(c if c.isalnum() else "_" for c in label)[:40] or "part"
        for k, so in enumerate(solids):            # one node per solid: the STEP reader drops colours on multi-solid nodes
            name = base if len(solids) == 1 else "%s_%d" % (base, k + 1)
            while name in used:
                name += "_"
            used.add(name)
            asm.add(so, name=name, color=cq.Color(rgb[0], rgb[1], rgb[2], 1.0))
    asm.save(argv[1], exportType="STEP")
    print(json.dumps({"ok": True, "parts": [p[0] for p in parts]}))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
