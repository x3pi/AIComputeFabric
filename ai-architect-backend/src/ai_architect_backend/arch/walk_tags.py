"""Walkthrough (role-play 3D tour) semantics stamped into every exported GLB.

The web viewer lets a user walk through any project, climb stairs and ride lifts. It must not guess per project, so the
production pipeline writes the meaning of each node into the GLB itself:

* ``nodes[i].extras.aicf_walk``      -> ``lift`` | ``door`` | ``passable`` | ``stair`` | ``floor`` (absent = plain solid)
* ``scenes[0].extras.aicf_walk_profile`` -> player / lift / level parameters and the tag rules used (one profile, data only)

Tags come, in priority order, from: the IFC class of the element, the catalog category of the fixture the node belongs to
(``spec.fixtures[].sku`` -> catalog ``category``), the studio part id, and finally the node-name patterns of the profile.
All rules live in ``arch_libraries/tunables/walkthrough_profile.json``; a project may override any key through
``spec["walkthrough"]``.

This module is pure Python (no bpy / no package-relative imports) so Blender scripts (``import walk_tags``), package code
(``from . import walk_tags``) and the backfill CLI all share it. It post-processes the GLB JSON chunk only, so it works
for every exporter (Blender glTF, pygltflib, the hand-written standalone writer) and never ships unrelated custom
properties to the web.

Backfill existing projects:  ``python -m ai_architect_backend.arch.walk_tags <file.glb> [...] [--spec design_spec.json]``
"""
from __future__ import annotations

import copy
import json
import os
import re
import struct
import sys
from typing import Any, Callable

PROFILE_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "arch_libraries", "tunables", "walkthrough_profile.json")
CATALOG_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "arch_libraries", "catalog", "base_catalog.json")
GLB_MAGIC = 0x46546C67
CHUNK_JSON = 0x4E4F534A
CHUNK_BIN = 0x004E4942


def _deep_merge(base: dict, over: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in (over or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _deep_merge(out[k], v)
        else:
            out[k] = copy.deepcopy(v)
    return out


def load_profile(overrides: dict | None = None) -> dict:
    with open(PROFILE_PATH, encoding="utf-8") as f:
        prof = json.load(f)
    return _deep_merge(prof, overrides or {})


def runtime_profile(profile: dict) -> dict:
    """What the viewer needs (everything but comments)."""
    return {k: v for k, v in profile.items() if not k.startswith("_")}


def _compiled(profile: dict) -> list[tuple[str, dict, re.Pattern | None]]:
    out = []
    for tag in profile.get("tag_order") or list((profile.get("tags") or {}).keys()):
        rule = (profile.get("tags") or {}).get(tag) or {}
        pats = [p for p in rule.get("name_patterns") or [] if p]
        rx = re.compile("|".join(f"(?:{p})" for p in pats), re.IGNORECASE) if pats else None
        ex = [p for p in rule.get("exclude_name_patterns") or [] if p]
        rule = dict(rule, _exclude=re.compile("|".join(f"(?:{p})" for p in ex), re.IGNORECASE) if ex else None)
        out.append((tag, rule, rx))
    return out


def _excluded(rule: dict, name: str) -> bool:
    rx = rule.get("_exclude")
    return bool(rx is not None and name and rx.search(name))


def classify(name: str = "", ifc_class: str | None = None, category: str | None = None, part_id: str | None = None,
             profile: dict | None = None, _rules: list | None = None) -> str:
    """Walkthrough tag for one element ('' = plain solid). Explicit data beats name patterns."""
    rules = _rules if _rules is not None else _compiled(profile or load_profile())
    for tag, rule, _ in rules:
        if ifc_class and ifc_class in (rule.get("ifc_classes") or []) and not _excluded(rule, name):
            return tag
    for tag, rule, _ in rules:
        if category and category in (rule.get("catalog_categories") or []) and not _excluded(rule, name):
            return tag
    for tag, rule, _ in rules:
        if part_id and part_id in (rule.get("part_ids") or []) and not _excluded(rule, name):
            return tag
    for tag, rule, rx in rules:
        if rx is not None and name and rx.search(name) and not _excluded(rule, name):
            return tag
    return ""


def _catalog_items() -> dict:
    try:
        with open(CATALOG_PATH, encoding="utf-8") as f:
            data = json.load(f)
        return dict(data.get("items") or {})
    except Exception:  # noqa: BLE001
        return {}


SPEC_ELEMENT_LISTS = ("fixtures", "openings", "furniture", "elements")


def fixture_categories(spec: dict | None, catalog_items: dict | None = None) -> dict[str, str]:
    """{element_id: category} for spec elements whose exported nodes are named '<element_id>' or '<element_id>_<part>'.

    Category = catalog category of the element's SKU, else the element's own ``kind`` (openings: door / window).
    """
    if not spec:
        return {}
    items = catalog_items if catalog_items is not None else _catalog_items()
    out = {}
    for key in SPEC_ELEMENT_LISTS:
        for el in spec.get(key) or []:
            if not isinstance(el, dict):
                continue
            eid = str(el.get("id") or "")
            cat = (items.get(str(el.get("sku") or "")) or {}).get("category") or el.get("kind") or el.get("category")
            if eid and cat:
                out[eid] = str(cat)
    return out


def _element_category(node_names: list[str], cats: dict[str, str]) -> str | None:
    """Strict id match: a node (or ancestor) named exactly '<id>' or '<id>_<anything>'."""
    for nm in node_names:
        head = nm.split("_", 1)[0]
        if nm in cats:
            return cats[nm]
        if head in cats:
            return cats[head]
        # ids that themselves contain '_' : longest prefix followed by '_'
        for eid in cats:
            if "_" in eid and nm.startswith(eid + "_"):
                return cats[eid]
    return None


def _read_glb(data: bytes) -> tuple[dict, bytes | None, int]:
    magic, version, _length = struct.unpack_from("<III", data, 0)
    if magic != GLB_MAGIC:
        raise ValueError("not a GLB file")
    off = 12
    jlen, jtype = struct.unpack_from("<II", data, off)
    if jtype != CHUNK_JSON:
        raise ValueError("first GLB chunk is not JSON")
    doc = json.loads(data[off + 8: off + 8 + jlen].decode("utf-8"))
    off += 8 + jlen
    binchunk = None
    if off + 8 <= len(data):
        blen, btype = struct.unpack_from("<II", data, off)
        if btype == CHUNK_BIN:
            binchunk = data[off + 8: off + 8 + blen]
    return doc, binchunk, version


def _write_glb(doc: dict, binchunk: bytes | None, version: int = 2) -> bytes:
    js = json.dumps(doc, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    js += b" " * ((4 - len(js) % 4) % 4)
    parts = [struct.pack("<II", len(js), CHUNK_JSON), js]
    if binchunk is not None:
        b = binchunk + b"\x00" * ((4 - len(binchunk) % 4) % 4)
        parts += [struct.pack("<II", len(b), CHUNK_BIN), b]
    body = b"".join(parts)
    return struct.pack("<III", GLB_MAGIC, version, 12 + len(body)) + body


def annotate_glb_bytes(data: bytes, profile: dict | None = None, fixture_cats: dict[str, str] | None = None,
                       node_hint: Callable[[str], dict] | None = None) -> tuple[bytes, dict]:
    """Stamp extras.aicf_walk on nodes and extras.aicf_walk_profile on scenes. Idempotent; geometry bytes untouched.

    node_hint(name) may return {"ifc_class": ..., "category": ..., "part_id": ...} from exporter-side knowledge.
    """
    profile = profile or load_profile()
    rules = _compiled(profile)
    doc, binchunk, version = _read_glb(data)
    nodes = doc.get("nodes") or []
    parent = {c: i for i, n in enumerate(nodes) for c in n.get("children") or []}
    cats = fixture_cats or {}
    counts: dict[str, int] = {}

    def chain(i: int) -> list[str]:
        parts, cur, depth = [], i, 0
        while cur is not None and depth < 6:
            nm = nodes[cur].get("name")
            if nm:
                parts.append(str(nm))
            cur = parent.get(cur)
            depth += 1
        return parts

    for i, node in enumerate(nodes):
        names = chain(i)
        name = " ".join(names)
        ex0 = node.get("extras") if isinstance(node.get("extras"), dict) else {}
        hint = {k: ex0.get(k) for k in ("ifc_class", "category", "part_id") if ex0.get(k)}
        if node_hint:
            hint.update({k: v for k, v in (node_hint(str(node.get("name") or "")) or {}).items() if v})
        if not hint.get("category") and cats:
            cat = _element_category(names, cats)
            if cat:
                hint["category"] = cat
        tag = classify(name, hint.get("ifc_class"), hint.get("category"), hint.get("part_id"), _rules=rules)
        extras = node.get("extras") if isinstance(node.get("extras"), dict) else {}
        if tag:
            extras["aicf_walk"] = tag
            counts[tag] = counts.get(tag, 0) + 1
        else:
            extras.pop("aicf_walk", None)
        if extras:
            node["extras"] = extras
        else:
            node.pop("extras", None)

    rt = runtime_profile(profile)
    for sc in doc.get("scenes") or []:
        ex = sc.get("extras") if isinstance(sc.get("extras"), dict) else {}
        ex["aicf_walk_profile"] = rt
        sc["extras"] = ex
    return _write_glb(doc, binchunk, version), {"nodes": len(nodes), "tagged": counts, "profile_version": rt.get("version")}


def annotate_glb_file(path: str, spec: dict | None = None, overrides: dict | None = None,
                      node_hint: Callable[[str], dict] | None = None) -> dict:
    """Annotate a GLB in place (atomic replace). Never raises: a failed stamp must not fail an export."""
    try:
        if not path or not os.path.isfile(path):
            return {"ok": False, "error": "missing file", "path": path}
        prof = load_profile(_deep_merge(overrides or {}, (spec or {}).get("walkthrough") or {}))
        with open(path, "rb") as f:
            data = f.read()
        out, stats = annotate_glb_bytes(data, prof, fixture_categories(spec), node_hint)
        tmp = f"{path}.walktmp"
        with open(tmp, "wb") as f:
            f.write(out)
        os.replace(tmp, path)
        return {"ok": True, "path": path, **stats}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": str(exc), "path": path}


def main(argv: list[str]) -> int:
    spec = None
    files = []
    it = iter(argv)
    for a in it:
        if a == "--spec":
            with open(next(it), encoding="utf-8") as f:
                spec = json.load(f)
        else:
            files.append(a)
    if not files:
        print(__doc__)
        return 2
    rc = 0
    for p in files:
        res = annotate_glb_file(p, spec=spec)
        print(json.dumps(res, ensure_ascii=False))
        rc |= 0 if res.get("ok") else 1
    return rc


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
