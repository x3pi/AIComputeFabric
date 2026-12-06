"""Verified Parametric Idioms Store & BM25/Keyword Retrieval (`P5` — MIT CAD-Coder / Voyager style).

Unlike `lessons.py` (prose method rules <=220 chars), `idioms.py` stores parameterized,
execution-verified Python geometry recipes (`def idiom_<name>(...):`) with zero hardcoded
part dimensions, validated by AST guards so local Qwen reuses clean OCCT/BIM idioms.
"""
import ast
import json
import math
import os
import re
import unicodedata

_FORBIDDEN_IMPORTS = {"os", "sys", "subprocess", "socket", "shutil", "pathlib", "urllib", "http", "ctypes"}
_FORBIDDEN_CALLS = {"open", "eval", "exec", "compile", "__import__", "input"}
_ALLOWED_ANGLES_AND_FACTORS = {0, 1, 2, 3, 4, 5, 6, 8, 10, 12, 16, 30, 45, 60, 90, 120, 180, 270, 360}

BUILTIN_IDIOMS = [
    {
        "id": "ribbed_mounting_boss",
        "domain": "mech",
        "title": "Cylindrical mounting boss with radial gusset ribs and thru-bore",
        "tags": ["boss", "rib", "gusset", "mounting", "standoff", "vấu", "gân tăng cứng", "lỗ bắt vít"],
        "code": (
            "def idiom_ribbed_boss(outer_d, bore_d, height, base_z=0.0, rib_count=4, rib_thick=2.0, rib_span=None):\n"
            "    span = float(rib_span if rib_span is not None else outer_d * 0.85)\n"
            "    hub = cadlib.cyl(outer_d, height, at=(0, 0, base_z), axis='z')\n"
            "    ribs = []\n"
            "    for i in range(int(rib_count)):\n"
            "        ang = 360.0 * i / max(1, int(rib_count))\n"
            "        rib_raw = cadlib.box(span, rib_thick, height * 0.85, at=(outer_d * 0.25 + span * 0.5, 0, base_z), center_xy=True, center_z=False)\n"
            "        ribs.append(cadlib.rotate_axis(rib_raw, axis='z', angle_deg=ang, origin=(0, 0, base_z)))\n"
            "    solid = cadlib.union(hub, *ribs) if ribs else hub\n"
            "    return cadlib.cut(solid, cadlib.cyl(bore_d, height + 2.0, at=(0, 0, base_z - 1.0), axis='z'))\n"
        ),
    },
    {
        "id": "clevis_yoke_fork",
        "domain": "mech",
        "title": "Twin-ear pin clevis / hinge yoke with coaxial pin holes",
        "tags": ["clevis", "yoke", "fork", "hinge", "ear", "pin", "joint", "tai bản lề", "chạc", "khớp chốt"],
        "code": (
            "def idiom_clevis_yoke(width, ear_thick, slot_gap, ear_len, base_thick, pin_d):\n"
            "    total_span = slot_gap + 2.0 * ear_thick\n"
            "    base = cadlib.box(total_span, width, base_thick, at=(0, 0, 0), center_xy=True, center_z=False)\n"
            "    ear_h = ear_len + 0.5 * width\n"
            "    ears = []\n"
            "    for sx in (-1.0, 1.0):\n"
            "        cx = sx * 0.5 * (slot_gap + ear_thick)\n"
            "        blk = cadlib.box(ear_thick, width, ear_len, at=(cx, 0, base_thick), center_xy=True, center_z=False)\n"
            "        tip = cadlib.cyl(width, ear_thick, at=(cx - 0.5 * ear_thick, 0, base_thick + ear_len), axis='x')\n"
            "        ears.append(cadlib.union(blk, tip))\n"
            "    body = cadlib.union(base, *ears)\n"
            "    pin_cut = cadlib.cyl(pin_d, total_span + 4.0, at=(-0.5 * total_span - 2.0, 0, base_thick + ear_len), axis='x')\n"
            "    return cadlib.cut(body, pin_cut)\n"
        ),
    },
    {
        "id": "stepped_shaft_keyway",
        "domain": "mech",
        "title": "Multi-shoulder coaxial turned shaft with optional milled parallel keyway",
        "tags": ["shaft", "stepped", "shoulder", "spindle", "keyway", "key", "axle", "trục bậc", "rãnh then", "ngõng trục"],
        "code": (
            "def idiom_stepped_shaft(segments_dl, key_seg_idx=0, key_w=0.0, key_depth=0.0, key_len=0.0):\n"
            "    z_cur = 0.0\n"
            "    parts = []\n"
            "    key_cutter = None\n"
            "    for idx, (seg_d, seg_l) in enumerate(segments_dl):\n"
            "        parts.append(cadlib.cyl(seg_d, seg_l, at=(0, 0, z_cur), axis='z'))\n"
            "        if idx == key_seg_idx and key_w > 0 and key_depth > 0 and key_len > 0:\n"
            "            kz = z_cur + 0.5 * seg_l\n"
            "            key_cutter = cadlib.box(seg_d, key_w, key_len, at=(0.5 * seg_d - key_depth + 0.5 * seg_d, 0, kz), center_xy=True, center_z=True)\n"
            "        z_cur += float(seg_l)\n"
            "    shaft = cadlib.union(*parts)\n"
            "    return cadlib.cut(shaft, key_cutter) if key_cutter is not None else shaft\n"
        ),
    },
    {
        "id": "pillow_block_housing",
        "domain": "mech",
        "title": "Flanged bearing pillow-block support with base bolt holes and coaxial bore",
        "tags": ["pillow", "bearing", "block", "pedestal", "support", "housing", "gối đỡ", "ổ bi", "bạc đạn"],
        "code": (
            "def idiom_pillow_block(base_len, base_w, base_h, center_z, outer_d, bore_d, bolt_span, bolt_d):\n"
            "    foot = cadlib.box(base_len, base_w, base_h, at=(0, 0, 0), center_xy=True, center_z=False)\n"
            "    web = cadlib.box(outer_d, base_w * 0.85, center_z, at=(0, 0, 0), center_xy=True, center_z=False)\n"
            "    ring = cadlib.cyl(outer_d, base_w, at=(0, -0.5 * base_w, center_z), axis='y')\n"
            "    raw = cadlib.union(foot, web, ring)\n"
            "    bore = cadlib.cyl(bore_d, base_w + 4.0, at=(0, -0.5 * base_w - 2.0, center_z), axis='y')\n"
            "    b1 = cadlib.cyl(bolt_d, base_h + 4.0, at=(-0.5 * bolt_span, 0, -2.0), axis='z')\n"
            "    b2 = cadlib.cyl(bolt_d, base_h + 4.0, at=(0.5 * bolt_span, 0, -2.0), axis='z')\n"
            "    return cadlib.cut(raw, bore, b1, b2)\n"
        ),
    },
    {
        "id": "sheet_metal_u_bracket",
        "domain": "mech",
        "title": "Bent sheet-metal U-channel bracket with compliant inside bend radius",
        "tags": ["sheet", "channel", "u-bracket", "bend", "stamping", "flange", "kim loại tấm", "chấn tôn", "giá đỡ chữ u"],
        "code": (
            "def idiom_sheet_u_bracket(length, outer_w, leg_h, thick, hole_d=0.0):\n"
            "    outer = cadlib.box(outer_w, length, leg_h, at=(0, 0, 0), center_xy=True, center_z=False)\n"
            "    inner = cadlib.box(outer_w - 2.0 * thick, length + 4.0, leg_h, at=(0, 0, thick), center_xy=True, center_z=False)\n"
            "    chan = cadlib.cut(outer, inner)\n"
            "    if hole_d > 0:\n"
            "        thru = cadlib.cyl(hole_d, outer_w + 4.0, at=(-0.5 * outer_w - 2.0, 0, 0.5 * (leg_h + thick)), axis='x')\n"
            "        chan = cadlib.cut(chan, thru)\n"
            "    return chan\n"
        ),
    },
]


def _norm_tokens(text: str) -> list[str]:
    s = unicodedata.normalize("NFKD", str(text or "").lower().replace("đ", "d")).encode("ascii", "ignore").decode("ascii")
    return [w for w in re.sub(r"[^a-z0-9_]+", " ", s).split() if len(w) >= 3]


def validate_idiom(item: dict) -> tuple[dict | None, str]:
    """Verify an idiom is a pure, parameterized `def idiom_<name>(...)` without unsafe imports or hardcoded magic dimensions."""
    if not isinstance(item, dict):
        return None, "idiom must be a dict"
    iid = re.sub(r"[^a-z0-9_]+", "_", str(item.get("id") or "").strip().lower()).strip("_")
    title = str(item.get("title") or "").strip()
    code = str(item.get("code") or "").strip()
    domain = str(item.get("domain") or "mech").strip().lower()
    tags = [str(t).strip() for t in (item.get("tags") or []) if str(t).strip()]
    if not iid or not title or not code:
        return None, "missing id, title, or code"
    try:
        tree = ast.parse(code)
    except SyntaxError as e:
        return None, f"syntax error: {e}"
    funcs = [n for n in tree.body if isinstance(n, ast.FunctionDef)]
    if len(funcs) != 1 or len(tree.body) != 1:
        return None, "code must contain exactly one top-level `def idiom_...(...)` function"
    fn = funcs[0]
    if not fn.name.startswith("idiom_"):
        return None, "function name must start with `idiom_`"
    if len(fn.args.args) < 2:
        return None, "idiom function must be parameterized (>= 2 parameters)"

    default_ids = {id(d) for d in fn.args.defaults}
    for node in ast.walk(fn):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            names = [a.name.split(".")[0] for a in node.names]
            if isinstance(node, ast.ImportFrom) and node.module:
                names.append(node.module.split(".")[0])
            bad = [m for m in names if m in _FORBIDDEN_IMPORTS]
            if bad:
                return None, f"forbidden import: {bad[0]}"
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in _FORBIDDEN_CALLS:
            return None, f"forbidden call: {node.func.id}"
        elif isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
            if id(node) in default_ids:
                continue
            val = abs(float(node.value))
            if val >= 50.0 and val not in _ALLOWED_ANGLES_AND_FACTORS:
                return None, f"hardcoded concrete dimension {node.value} in idiom body (pass via parameter instead)"

    return {
        "id": iid,
        "domain": domain,
        "title": title[:140],
        "tags": tags[:16],
        "code": code + "\n",
    }, ""


def load_idioms(data_dir: str = None, domain: str = "mech") -> list[dict]:
    items = [dict(x) for x in BUILTIN_IDIOMS if x.get("domain", "mech") == domain]
    if data_dir:
        p = os.path.join(data_dir, "verified_idioms.json")
        if os.path.isfile(p):
            try:
                with open(p, encoding="utf-8") as f:
                    extra = json.load(f)
                seen = {x["id"] for x in items}
                for raw in extra if isinstance(extra, list) else []:
                    clean, err = validate_idiom(raw)
                    if clean and clean["domain"] == domain and clean["id"] not in seen:
                        items.append(clean)
                        seen.add(clean["id"])
            except (OSError, ValueError):
                pass
    return items


def save_user_idiom(data_dir: str, item: dict) -> dict:
    clean, err = validate_idiom(item)
    if err:
        raise ValueError(err)
    os.makedirs(data_dir, exist_ok=True)
    p = os.path.join(data_dir, "verified_idioms.json")
    cur = []
    if os.path.isfile(p):
        try:
            with open(p, encoding="utf-8") as f:
                cur = json.load(f) or []
        except (OSError, ValueError):
            cur = []
    cur = [x for x in cur if isinstance(x, dict) and x.get("id") != clean["id"]]
    cur.append(clean)
    with open(p + ".tmp", "w", encoding="utf-8") as f:
        json.dump(cur, f, ensure_ascii=False, indent=2)
    os.replace(p + ".tmp", p)
    return clean


def retrieve_idioms(query: str, domain: str = "mech", data_dir: str = None, limit: int = 2) -> list[dict]:
    """BM25-style keyword + phrase overlap retrieval of top `limit` parametric idioms."""
    pool = load_idioms(data_dir=data_dir, domain=domain)
    if not pool or not query:
        return []
    q_low = unicodedata.normalize("NFKD", str(query).lower().replace("đ", "d")).encode("ascii", "ignore").decode("ascii")
    q_toks = set(_norm_tokens(query))
    if not q_toks:
        return []

    df = {}
    doc_toks_list = []
    for it in pool:
        dtoks = set(_norm_tokens(it["title"] + " " + " ".join(it.get("tags") or [])))
        doc_toks_list.append(dtoks)
        for w in dtoks:
            df[w] = df.get(w, 0) + 1

    n_docs = len(pool)
    scored = []
    for it, dtoks in zip(pool, doc_toks_list):
        score = 0.0
        for w in q_toks & dtoks:
            idf = math.log(1.0 + (n_docs - df.get(w, 0) + 0.5) / (df.get(w, 0) + 0.5))
            score += max(0.4, idf)
        for tag in it.get("tags") or []:
            t_norm = unicodedata.normalize("NFKD", tag.lower().replace("đ", "d")).encode("ascii", "ignore").decode("ascii")
            if len(t_norm) >= 4 and t_norm in q_low:
                score += 1.5
        if score >= 1.2:
            scored.append((score, it))
    scored.sort(key=lambda pair: (-pair[0], pair[1]["id"]))
    return [it for _, it in scored[: max(1, int(limit))]]


def format_idioms_prompt(query: str, domain: str = "mech", data_dir: str = None, limit: int = 2) -> str:
    matched = retrieve_idioms(query, domain=domain, data_dir=data_dir, limit=limit)
    if not matched:
        return ""
    blocks = ["VERIFIED PARAMETRIC IDIOMS (reference patterns — adapt parameters to specification, never hardcode):"]
    for it in matched:
        blocks.append(f"# Pattern `{it['id']}` — {it['title']}\n```python\n{it['code'].strip()}\n```")
    return "\n\n".join(blocks)
