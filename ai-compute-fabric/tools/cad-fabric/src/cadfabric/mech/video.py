"""How the video of a built model looks, for any kind of product: what moves (a sweep of one assembly parameter, e.g. a crank
angle), which parts are see-through, hidden, recoloured or cut by a section plane, where the camera looks, how long it runs.
A person describes it in their own words ("vỏ trong suốt, mặt cắt dọc, phóng to cụm cò mổ"); the local model turns the words
into the style below; `normalize` keeps only what is valid and names what is not. The style is kept per project
(work/video_style.json) so that a later "xuất video" looks the same."""
import fnmatch
import hashlib
import json
import os
import re

STYLE_FILE = os.path.join("work", "video_style.json")
MAX_FRAMES = 9999                     # the frames are numbered frame_0000 .. frame_9999 (6.9 min at 24 fps)

DEFAULT = {"motion": "auto", "cycles": 1, "seconds": 0, "xray": "auto", "xray_alpha": 0.25, "hide": [], "colors": {},
           "section": None, "focus": [], "camera": {"orbit": True}, "background": "", "labels": [], "resolution": [1280, 720],
           "render": "draft", "samples": 48, "device": "cpu", "xray_edges": True}
RENDERS = ("draft", "pretty")         # draft: Blender Workbench (fast, technical look); pretty: Cycles with studio lights (slow)

PROMPT = """You set up the video of a 3D CAD model. Turn the person's words into ONE JSON object with only these keys
(leave a key out to keep its current value):
- "motion": {"param": "<assembly parameter>", "from": <number>, "to": <number>, "steps": <8..240>} or "auto" (the parameter found in the model) or null (nothing moves)
- "cycles": <1..6> times the motion is played; "seconds": <2..41> length of the video (0 = automatic)
- "xray": [part patterns] shown see-through, "auto" (housings that hide moving parts) or []; "xray_alpha": <0.05..0.9>; "xray_edges": true|false (see-through parts keep a visible outline)
- "hide": [part patterns] not shown; "colors": {"<part pattern>": "#rrggbb"}
- "section": {"axis": "x"|"y"|"z", "at": <mm>, "keep": "+"|"-", "parts": [part patterns]} a cut through the model, or null
- "focus": [part patterns] the camera frames only these; "camera": {"orbit": true|false, "az": <deg>, "el": <deg>, "distance": <0.3..5 times>}
- "render": "draft" (fast technical look) or "pretty" (realistic light, shadows and metal, many times slower): "pretty" when the person asks
  for a beautiful / realistic / photo-like video or nice lighting; "samples": <8..256> light samples per pixel of "pretty" (more = cleaner, slower);
  "device": "cpu" or "gpu" (render "pretty" on the graphics card: much faster, only when the person asks for it)
- "background": "#rrggbb"; "labels": [part patterns] whose names are written on the video; "resolution": [width, height]
- "beyond": "" or, in a few words, what the person asks for that these keys cannot show (a new scene, a part taken out or put in,
  a motion the model does not have, a change of the design). Set it whenever such a thing is asked; the keys you can fill are still used.
Part patterns are part labels from the list below, "*" wildcards allowed (e.g. "CRANKCASE_*"). Map the person's words for a part or a group
("vỏ máy", "cụm cò mổ", "housing") to the labels that mean it. Reply with the JSON object only."""


def detect_motion(model_src):
    """The assembly parameter a model moves with: a number read as P.get("NAME", <number>) -> {"param", "from", "to", "steps"} or None.
    A parameter taken modulo 720 (a four-stroke cycle) sweeps 0..720, otherwise 0..360."""
    src = model_src or ""
    names = list(dict.fromkeys(re.findall(r"""P\.get\(\s*["']([A-Za-z_][A-Za-z0-9_]*)["']\s*,\s*-?[\d.]+""", src)))
    if not names:
        return None
    name = names[0]
    span = 720.0 if re.search(r"""P\.get\(\s*["']%s["'][^)]*\)\s*\)?\s*%%\s*720""" % re.escape(name), src) else 360.0
    return {"param": name, "from": 0.0, "to": span, "steps": int(span // 10)}


def _num(v, lo, hi, default):
    try:
        return min(hi, max(lo, float(v)))
    except (TypeError, ValueError):
        return default


def _color(v):
    s = str(v or "").strip()
    return s if re.fullmatch(r"#[0-9a-fA-F]{6}", s) else ""


def _patterns(v, labels, what, problems):
    out = []
    for p in ([v] if isinstance(v, str) else list(v or [])):
        p = str(p).strip()
        if not p:
            continue
        if labels and not any(fnmatch.fnmatchcase(n, p) for n in labels):
            problems.append("%s: không có chi tiết nào tên `%s`" % (what, p))
            continue
        out.append(p)
    return out


def normalize(raw, labels=(), base=None):
    """Merge a (partial) style into `base` (DEFAULT when None) keeping only valid values -> (style, [problems in Vietnamese])."""
    style = json.loads(json.dumps(base or DEFAULT))
    problems = []
    raw = raw if isinstance(raw, dict) else {}
    labels = list(labels or [])
    if "motion" in raw:
        m = raw["motion"]
        if m in (None, False, "none", "off"):
            style["motion"] = None
        elif m == "auto":
            style["motion"] = "auto"
        elif isinstance(m, dict) and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", str(m.get("param") or "")):
            a, b = _num(m.get("from"), -1e6, 1e6, 0.0), _num(m.get("to"), -1e6, 1e6, 360.0)
            if a == b:
                problems.append("motion: khoảng chạy rỗng")
            else:
                style["motion"] = {"param": m["param"], "from": a, "to": b, "steps": int(_num(m.get("steps"), 8, 240, 72))}
        else:
            problems.append("motion: không hiểu `%s`" % json.dumps(m, ensure_ascii=False)[:80])
    if "cycles" in raw:
        style["cycles"] = int(_num(raw["cycles"], 1, 6, 1))
    if "seconds" in raw:
        style["seconds"] = 0 if not raw["seconds"] else _num(raw["seconds"], 2, MAX_FRAMES / 24.0, 0)
    if "xray" in raw:
        style["xray"] = "auto" if raw["xray"] == "auto" else _patterns(raw["xray"], labels, "xray", problems)
    if "xray_alpha" in raw:
        style["xray_alpha"] = _num(raw["xray_alpha"], 0.05, 0.9, 0.25)
    if "hide" in raw:
        style["hide"] = _patterns(raw["hide"], labels, "hide", problems)
    if "colors" in raw and isinstance(raw["colors"], dict):
        cols = {}
        for p, c in raw["colors"].items():
            if not _color(c):
                problems.append("colors: màu `%s` không phải dạng #rrggbb" % c)
            elif _patterns([p], labels, "colors", problems):
                cols[str(p)] = _color(c)
        style["colors"] = cols
    if "section" in raw:
        sec = raw["section"]
        if not sec:
            style["section"] = None
        elif isinstance(sec, dict) and str(sec.get("axis", "")).lower() in ("x", "y", "z"):
            style["section"] = {"axis": str(sec["axis"]).lower(), "at": _num(sec.get("at"), -1e5, 1e5, 0.0),
                                "keep": "-" if str(sec.get("keep", "+")).strip() == "-" else "+",
                                "parts": _patterns(sec.get("parts") or [], labels, "section", problems)}
        else:
            problems.append("section: cần trục x, y hoặc z")
    if "focus" in raw:
        style["focus"] = _patterns(raw["focus"], labels, "focus", problems)
    if "camera" in raw and isinstance(raw["camera"], dict):
        cam, c = dict(style.get("camera") or {}), raw["camera"]
        if "orbit" in c:
            cam["orbit"] = bool(c["orbit"])
        for k, lo, hi in (("az", -360, 360), ("el", -89, 89), ("distance", 0.3, 5)):
            if k in c:
                cam[k] = _num(c[k], lo, hi, None)
        style["camera"] = {k: v for k, v in cam.items() if v is not None}
    if "background" in raw:
        style["background"] = _color(raw["background"])
    if "labels" in raw:
        style["labels"] = _patterns(raw["labels"], labels, "labels", problems)
    if "resolution" in raw:
        r = raw["resolution"] if isinstance(raw["resolution"], (list, tuple)) and len(raw["resolution"]) == 2 else [1280, 720]
        style["resolution"] = [int(_num(r[0], 320, 3840, 1280)) // 2 * 2, int(_num(r[1], 240, 2160, 720)) // 2 * 2]
    if "render" in raw:
        if str(raw["render"]) in RENDERS:
            style["render"] = str(raw["render"])
        else:
            problems.append("render: chỉ có draft hoặc pretty")
    if "xray_edges" in raw:
        style["xray_edges"] = bool(raw["xray_edges"])
    if "device" in raw:
        style["device"] = "gpu" if str(raw["device"]).lower() == "gpu" else "cpu"
    if "samples" in raw:
        style["samples"] = int(_num(raw["samples"], 8, 256, 48))
    return style, problems


def morph_motion(morph):
    """TIMELINE "morph" (parts that change SHAPE while the scripted parts move: springs, chains, belts) -> the sweep that rebuilds them,
    {"param", "from", "to", "steps"}, or None. morph = {"param": "<assembly parameter>", "from": a, "to": b, "steps": 8..240,
    "parts": [globs], "keys": [[frame, value], ...]} with the same frames and values as the tracks that move the rest."""
    if not isinstance(morph, dict) or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", str(morph.get("param") or "")):
        return None
    if not morph.get("parts") or not morph.get("keys"):
        return None
    a, b = _num(morph.get("from"), -1e6, 1e6, 0.0), _num(morph.get("to"), -1e6, 1e6, 360.0)
    if a == b:
        return None
    return {"param": morph["param"], "from": a, "to": b, "steps": int(_num(morph.get("steps"), 8, 240, 144))}


def resolve_motion(style, model_src):
    """The motion to render: the style's own, the model's parameter for "auto", or None."""
    m = style.get("motion")
    if m == "auto":
        return detect_motion(model_src)
    return m if isinstance(m, dict) else None


def frames(style, motion):
    """Number of frames at 24 fps: the motion's steps times the cycles, or the asked length."""
    if style.get("seconds"):
        return int(max(48, min(MAX_FRAMES, round(style["seconds"] * 24))))
    if motion:
        return int(max(48, min(MAX_FRAMES, motion["steps"] * int(style.get("cycles") or 1))))
    return 144


def part_labels(project_dir):
    """Part labels of the delivered model: the STL names in out/stl.tar."""
    import tarfile
    try:
        with tarfile.open(os.path.join(project_dir, "out", "stl.tar")) as t:
            return sorted({os.path.splitext(os.path.basename(m.name))[0] for m in t.getmembers() if m.name.lower().endswith(".stl")})
    except (OSError, tarfile.TarError):
        return []


def describe(style):
    """A short Vietnamese line saying how the video will look."""
    out = []
    m = style.get("motion")
    out.append("chuyển động tự nhận" if m == "auto" else "không chuyển động" if not m else "quét %s %g→%g" % (m["param"], m["from"], m["to"]))
    if (style.get("cycles") or 1) > 1:
        out.append("%d vòng" % style["cycles"])
    if style.get("seconds"):
        out.append("%g s" % style["seconds"])
    x = style.get("xray")
    out.append("vỏ che chi tiết chuyển động trong suốt" if x == "auto" else ("trong suốt: " + ", ".join(x)) if x else "không trong suốt")
    for key, what in (("hide", "ẩn"), ("focus", "tập trung"), ("labels", "ghi tên")):
        if style.get(key):
            out.append("%s: %s" % (what, ", ".join(style[key])))
    if style.get("colors"):
        out.append("đổi màu %d nhóm" % len(style["colors"]))
    if style.get("section"):
        out.append("mặt cắt %s=%g mm" % (style["section"]["axis"], style["section"]["at"]))
    if style.get("render") == "pretty":
        out.append("ánh sáng thật (Cycles %s, %d mẫu)" % (str(style.get("device") or "cpu").upper(), int(style.get("samples") or 48)))
    cam = style.get("camera") or {}
    if cam.get("orbit") is False:
        out.append("camera đứng yên")
    return ", ".join(out)


def load(project_dir):
    try:
        with open(os.path.join(project_dir, STYLE_FILE), encoding="utf-8") as f:
            saved = json.load(f)
        return normalize(saved)[0]
    except (OSError, ValueError):
        return json.loads(json.dumps(DEFAULT))


def save(project_dir, style):
    os.makedirs(os.path.join(project_dir, "work"), exist_ok=True)
    with open(os.path.join(project_dir, STYLE_FILE), "w", encoding="utf-8") as f:
        json.dump(style, f, indent=1, ensure_ascii=False)


def from_words(words, labels, current, llm):
    """The person's description -> (style, problems, beyond). `llm(system, user) -> reply`; nothing is asked when there are no words.
    `beyond` names what the words ask for that a style cannot show (a new scene or motion): that is work for the design assistant."""
    words = (words or "").strip()
    if not words:
        return current, [], ""
    reply = llm(PROMPT, "PART LABELS: %s\n\nCURRENT STYLE: %s\n\nTHE PERSON SAYS: %s" % (
        ", ".join(sorted(labels)), json.dumps(current, ensure_ascii=False), words))
    text = reply or ""
    m = re.search(r"\{.*\}", text, re.S)
    try:
        raw = json.loads(m.group(0)) if m else None
    except ValueError:
        raw = None
    if not isinstance(raw, dict):
        return current, ["không đọc được mô tả video thành cấu hình (trả lời của model không phải JSON)"], ""
    style, problems = normalize(raw, labels, base=current)
    return style, problems, str(raw.get("beyond") or "").strip()


# Runs in the sandbox next to model.py, in steps so that no single call has to last long and a hang is caught in one step:
#   parts                     build every part once, kept as made/<name>.brep
#   poses PARAM A B N K0 K1   assemble at steps K0..K1-1; a part that differs from step 0 (moved or changed shape: springs, chains)
#                             gets sweep/<name>__<k>.stl; the signature of each part per step goes to sweep/sig_<k>.json
#   finish PARAM A B N        the parts that move get their step-0 mesh (<name>__ref.stl); sweep/index.json lists the mesh per step,
#                             and for a part that only moves (same shape, the vertices of step 0 carried by one rigid motion, <= 0.01 mm)
#                             the 4x4 world matrix per step instead ("mats"): one mesh moved, not a mesh per step
# Also the boxes of the parts at step 0, for "auto" x-ray.
SWEEP_SCRIPT = r'''
import glob, hashlib, json, os, sys
import numpy as np
import build123d as bd
import model as M
os.makedirs("sweep", exist_ok=True); os.makedirs("made", exist_ok=True)

def sig(shape):
    bb = shape.bounding_box()
    vs = sorted(tuple(round(c, 2) for c in (v.X, v.Y, v.Z)) for v in shape.vertices())[:400]
    return hashlib.sha1(json.dumps([round(bb.min.X, 2), round(bb.min.Y, 2), round(bb.min.Z, 2), round(bb.max.X, 2), round(bb.max.Y, 2),
                                    round(bb.max.Z, 2), vs]).encode()).hexdigest()

def verts(shape):
    return [[v.X, v.Y, v.Z] for v in shape.vertices()]

def rigid(a, b):
    """The 4x4 rows (mm) carrying points a onto b (same order) by a rotation and a shift, or None when no rigid motion does (<= 0.01 mm)."""
    if not a or len(a) != len(b) or len(a) < 3:
        return None
    A, B = np.array(a, float), np.array(b, float)
    ca, cb = A.mean(0), B.mean(0)
    U, _, Vt = np.linalg.svd((A - ca).T @ (B - cb))
    d = np.sign(np.linalg.det(Vt.T @ U.T))
    R = Vt.T @ np.diag([1.0, 1.0, d]) @ U.T
    t = cb - R @ ca
    if np.abs(A @ R.T + t - B).max() > 0.01:
        return None
    return [list(map(float, R[0])) + [float(t[0])], list(map(float, R[1])) + [float(t[1])], list(map(float, R[2])) + [float(t[2])], [0.0, 0.0, 0.0, 1.0]]

def made():
    return {os.path.basename(f)[:-5]: bd.import_brep(f).solids()[0] for f in sorted(glob.glob("made/*.brep"))}

def at(parts, param, a, b, n, k):
    out, _ = M.assemble(dict(parts, **{param: a + (b - a) * k / n}))
    return out

mode = sys.argv[1]
if mode == "parts":
    for name, _ in M.TASKS:
        bd.export_brep(getattr(M, "task_" + name)().solids()[0], "made/%s.brep" % name)
    print("SWEEP parts built: %d" % len(M.TASKS), flush=True)
elif mode == "poses":
    param, a, b, n, k0, k1 = sys.argv[2], float(sys.argv[3]), float(sys.argv[4]), int(sys.argv[5]), int(sys.argv[6]), int(sys.argv[7])
    parts = made()
    for k in range(k0, k1):
        posed = at(parts, param, a, b, n, k)
        sigs = {name: sig(s) for name, s in posed.items()}
        if k == 0:
            json.dump({name: verts(s) for name, s in posed.items()}, open("sweep/verts_000.json", "w"))
            with open("sweep/boxes.json", "w") as f:
                json.dump({name: [s.bounding_box().min.X, s.bounding_box().min.Y, s.bounding_box().min.Z,
                                  s.bounding_box().max.X, s.bounding_box().max.Y, s.bounding_box().max.Z] for name, s in posed.items()}, f)
        else:
            ref = json.load(open("sweep/sig_000.json"))
            base = json.load(open("sweep/verts_000.json"))
            mats = {}
            for name, s in posed.items():
                if sigs[name] != ref.get(name):
                    m = rigid(base.get(name), verts(s))
                    if m is None:
                        bd.export_stl(s, "sweep/%s__%03d.stl" % (name, k), tolerance=0.05, angular_tolerance=0.3)
                    else:
                        mats[name] = m
            json.dump(mats, open("sweep/mats_%03d.json" % k, "w"))
        with open("sweep/sig_%03d.json" % k, "w") as f:
            json.dump(sigs, f)
        print("SWEEP pose %d/%d" % (k + 1, n), flush=True)
elif mode == "finish":
    param, a, b, n = sys.argv[2], float(sys.argv[3]), float(sys.argv[4]), int(sys.argv[5])
    sigs = [json.load(open("sweep/sig_%03d.json" % k)) for k in range(n)]
    moving = sorted(name for name in sigs[0] if any(s.get(name) != sigs[0][name] for s in sigs[1:]))
    posed = at(made(), param, a, b, n, 0) if moving else {}
    mats_k = [{}] + [json.load(open("sweep/mats_%03d.json" % k)) if os.path.isfile("sweep/mats_%03d.json" % k) else {} for k in range(1, n)]
    eye = [[1.0, 0, 0, 0], [0, 1.0, 0, 0], [0, 0, 1.0, 0], [0, 0, 0, 1.0]]
    files, mats = {}, {}
    for name in moving:
        bd.export_stl(posed[name], "sweep/%s__ref.stl" % name, tolerance=0.05, angular_tolerance=0.3)
        changed = [k for k in range(1, n) if sigs[k].get(name) != sigs[0][name]]
        if all(name in mats_k[k] for k in changed):              # it only moves: one mesh, a matrix per step
            files[name] = ["%s__ref.stl" % name]
            mats[name] = [mats_k[k].get(name, eye) for k in range(n)]
        else:
            files[name] = ["%s__%03d.stl" % (name, k) if k in changed and name not in mats_k[k] else "%s__ref.stl" % name for k in range(n)]
            for k in changed:                                     # it changes shape at some step: a mesh for every step that differs
                if name in mats_k[k] and not os.path.isfile("sweep/%s__%03d.stl" % (name, k)):
                    files[name][k] = "%s__%03d.stl" % (name, k)
    redo = [(name, k) for name in files for k, f in enumerate(files[name]) if f != "%s__ref.stl" % name and not os.path.isfile("sweep/" + f)]
    if redo:                                                      # a moved-only step of a part that also changes shape: export its mesh now
        parts = made()
        for k in sorted({k for _, k in redo}):
            p = at(parts, param, a, b, n, k)
            for name, kk in redo:
                if kk == k:
                    bd.export_stl(p[name], "sweep/%s__%03d.stl" % (name, k), tolerance=0.05, angular_tolerance=0.3)
    with open("sweep/index.json", "w") as f:
        json.dump({"param": param, "from": a, "to": b, "steps": n, "moving": moving, "files": files, "mats": mats,
                   "boxes": json.load(open("sweep/boxes.json"))}, f)
    print("SWEEP %d moving of %d parts, %d steps" % (len(moving), len(sigs[0]), n), flush=True)
'''
SWEEP_CHUNK = 6                       # steps per sandbox call
SWEEP_BOXES = 4                       # sandboxes building steps at the same time (fewer on a machine with few cores)
PARTS_TIMEOUT = 7200                  # building every part once (as long as the build of the design may take)
CHUNK_TIMEOUT = 1800                  # one call of SWEEP_CHUNK steps: only a hang lasts this long
BLENDER_IDLE = 1800                   # Blender is stopped only when no new frame appears for this long, never for the total time


def sweep_key(model_src, motion, *helpers):
    """What a kept sweep was made from: the same model, helpers and motion give the same meshes."""
    h = hashlib.sha256()
    for text in (model_src,) + helpers + (json.dumps(motion, sort_keys=True),):
        h.update((text or "").encode("utf-8")); h.update(b"\0")
    return h.hexdigest()


def chunks(steps, size=None):
    """[(k0, k1)] covering 0..steps-1, `size` (SWEEP_CHUNK) steps each."""
    size = size or SWEEP_CHUNK
    return [(k, min(steps, k + size)) for k in range(0, steps, size)]


def auto_xray(boxes, moving):
    """Parts that do not move but enclose a moving part's centre: they hide the motion, so they are shown see-through."""
    hidden = []
    for n, b in (boxes or {}).items():
        if n in moving:
            continue
        for m in moving:
            mb = boxes.get(m)
            if not mb:
                continue
            c = [(mb[i] + mb[i + 3]) / 2 for i in range(3)]
            if all(b[i] - 1e-6 <= c[i] <= b[i + 3] + 1e-6 for i in range(3)):
                hidden.append(n)
                break
    return sorted(hidden)
