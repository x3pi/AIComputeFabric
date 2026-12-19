"""Unified BIM Family Registry — Single Source of Truth for 2D, 3D Iso, 3D Main View & OpenBIM IFC4."""
from __future__ import annotations

import json
import math
import os
import re
from typing import Any

from .lib_store import load_catalog

# Runtime registry for user/AI-synthesized custom 3D BIM families (Text/Image-to-3D assets).
_CUSTOM_FAMILIES: dict[str, dict[str, Any]] = {}
_MANIFEST_CACHE: dict[str, Any] | None = None


def _families_dir() -> str:
    return os.path.join(os.path.dirname(os.path.dirname(__file__)), "arch_libraries", "families")


def load_unified_families_manifest() -> dict[str, dict[str, Any]]:
    """Load `arch_libraries/families/manifest.json` (33+ TCVN/ISO Unified BIM Family packs)."""
    global _MANIFEST_CACHE
    if _MANIFEST_CACHE is None:
        mpath = os.path.join(_families_dir(), "manifest.json")
        if os.path.isfile(mpath):
            with open(mpath, encoding="utf-8") as fh:
                _MANIFEST_CACHE = json.load(fh)
        else:
            _MANIFEST_CACHE = {}
    return _MANIFEST_CACHE


def _read_family_svg(rel_path: str | None) -> str | None:
    if not rel_path:
        return None
    cand = rel_path if os.path.isabs(rel_path) else os.path.join(_families_dir(), rel_path)
    if os.path.isfile(cand):
        try:
            with open(cand, encoding="utf-8") as fh:
                return fh.read()
        except Exception:
            return None
    return None


def _match_manifest_family(sku: str) -> dict[str, Any] | None:
    man = load_unified_families_manifest()
    if sku in man:
        return man[sku]
    su = str(sku or "").strip().upper()
    for fid, entry in man.items():
        if su == fid.upper() or su in [str(a).upper() for a in (entry.get("sku_aliases") or [])]:
            return entry
    if ("BASIN" in su or "LAVABO" in su) and "SAN-LAVABO-CAB" in man:
        return man["SAN-LAVABO-CAB"]
    if "WALLHUNG" in su and "SAN-TOILET-WALLHUNG" in man:
        return man["SAN-TOILET-WALLHUNG"]
    if "TOILET" in su and "SAN-TOILET-1PC-305" in man:
        return man["SAN-TOILET-1PC-305"]
    if "SHOWER" in su and "SAN-SHOWER-GLASS" in man:
        return man["SAN-SHOWER-GLASS"]
    if ("DOOR" in su or "WPC" in su or su.startswith("DR-")) and "DR-SINGLE-900" in man:
        return man["DR-DOUBLE-1600"] if ("DOUBLE" in su or "1600" in su) and "DR-DOUBLE-1600" in man else man["DR-SINGLE-900"]
    # Substring fallback matching core family prefixes
    for fid, entry in man.items():
        tok = fid.split("-")[1] if "-" in fid else fid
        if len(tok) >= 4 and tok in su:
            return entry
    return None

# Canonical metadata per SKU. Dimensions come directly from base_catalog.json (`bbox_mm`).
_SKU_FAMILY_META: dict[str, dict[str, Any]] = {
    "SAN-TOILET-1PC-305": {
        "subtype": "toilet",
        "label_vi": "Bồn cầu 1 khối",
        "clearance_mm": [550, 0, 180, 180],
        "wall_mount": "back",
        "sanitary_role": "toilet",
    },
    "SAN-BASIN-CABINET-600": {
        "subtype": "basin",
        "label_vi": "Lavabo tủ gương",
        "clearance_mm": [550, 0, 100, 100],
        "wall_mount": "back",
        "sanitary_role": "basin",
    },
    "SAN-SHOWER-RAIN-900": {
        "subtype": "shower",
        "label_vi": "Sen tắm đứng",
        "clearance_mm": [450, 0, 0, 0],
        "wall_mount": "back",
        "sanitary_role": "shower",
    },
    "SAN-SHOWER-GLASS-PARTITION": {
        "subtype": "shower",
        "label_vi": "Vách kính tắm đứng",
        "clearance_mm": [450, 0, 0, 0],
        "wall_mount": "back",
        "sanitary_role": "shower",
    },
    "FURN-BED-DOUBLE-1800": {
        "subtype": "bed",
        "label_vi": "Giường đôi 1.8m",
        "clearance_mm": [600, 0, 450, 450],
        "wall_mount": "back",
        "sanitary_role": None,
    },
    "FURN-BED-QUEEN-1600": {
        "subtype": "bed",
        "label_vi": "Giường Queen 1.6m",
        "clearance_mm": [550, 0, 400, 400],
        "wall_mount": "back",
        "sanitary_role": None,
    },
    "FURN-BED-SINGLE-1200": {
        "subtype": "bed_single",
        "label_vi": "Giường đơn 1.2m",
        "clearance_mm": [500, 0, 350, 150],
        "wall_mount": "back",
        "sanitary_role": None,
    },
    "FURN-WARDROBE-GLASS-2400": {
        "subtype": "wardrobe",
        "label_vi": "Tủ áo 2.4m",
        "clearance_mm": [600, 0, 0, 0],
        "wall_mount": "back",
        "sanitary_role": None,
    },
    "FURN-WARDROBE-1600": {
        "subtype": "wardrobe",
        "label_vi": "Tủ áo 1.6m",
        "clearance_mm": [600, 0, 0, 0],
        "wall_mount": "back",
        "sanitary_role": None,
    },
    "FURN-SOFA-LIVING-SET": {
        "subtype": "sofa",
        "label_vi": "Sofa chữ L",
        "clearance_mm": [600, 0, 200, 200],
        "wall_mount": "back",
        "sanitary_role": None,
    },
    "FURN-TEA-LOWTABLE-6SEAT": {
        "subtype": "sofa",
        "label_vi": "Bộ bàn trà 6 chỗ",
        "clearance_mm": [450, 450, 300, 300],
        "wall_mount": "free",
        "sanitary_role": None,
    },
    "FURN-LOBBY-LOUNGE-SET": {
        "subtype": "sofa",
        "label_vi": "Cụm sofa tiếp khách",
        "clearance_mm": [600, 200, 200, 200],
        "wall_mount": "free",
        "sanitary_role": None,
    },
    "FURN-DINING-TABLE-4SEAT": {
        "subtype": "dining",
        "label_vi": "Bàn ăn 4 ghế",
        "clearance_mm": [550, 550, 450, 450],
        "wall_mount": "free",
        "sanitary_role": None,
    },
    "FURN-DINING-TABLE-8SEAT": {
        "subtype": "dining",
        "label_vi": "Bàn ăn 8 ghế",
        "clearance_mm": [600, 600, 500, 500],
        "wall_mount": "free",
        "sanitary_role": None,
    },
    "FURN-VIP-ROUND-10SEAT": {
        "subtype": "dining",
        "label_vi": "Bàn tròn 10 ghế",
        "clearance_mm": [650, 650, 650, 650],
        "wall_mount": "free",
        "sanitary_role": None,
    },
    "KIT-HOME-CABINET-2800": {
        "subtype": "kitchen",
        "label_vi": "Tủ bếp 2.8m",
        "clearance_mm": [850, 0, 0, 0],
        "wall_mount": "back",
        "sanitary_role": None,
    },
    "KIT-ISLAND-WATERFALL-2200": {
        "subtype": "kitchen",
        "label_vi": "Đảo bếp 2.2m",
        "clearance_mm": [750, 750, 600, 600],
        "wall_mount": "free",
        "sanitary_role": None,
    },
    "KIT-PANTRY-SERVICE-1800": {
        "subtype": "kitchen",
        "label_vi": "Quầy pha chế 1.8m",
        "clearance_mm": [800, 0, 0, 0],
        "wall_mount": "back",
        "sanitary_role": None,
    },
    "KIT-STEAMER-COUNTER-2200": {
        "subtype": "kitchen",
        "label_vi": "Quầy bếp Inox 2.2m",
        "clearance_mm": [850, 0, 0, 0],
        "wall_mount": "back",
        "sanitary_role": None,
    },
    "FURN-BEDROOM-DESK-1200": {
        "subtype": "desk",
        "label_vi": "Bàn làm việc 1.2m",
        "clearance_mm": [650, 0, 100, 100],
        "wall_mount": "back",
        "sanitary_role": None,
    },
    "FURN-OFFICE-DESK-WORKSTATION": {
        "subtype": "desk",
        "label_vi": "Cụm bàn làm việc",
        "clearance_mm": [650, 650, 400, 400],
        "wall_mount": "free",
        "sanitary_role": None,
    },
    "FURN-OFFICE-MEETING-8SEAT": {
        "subtype": "desk",
        "label_vi": "Bàn họp 8 ghế",
        "clearance_mm": [650, 650, 500, 500],
        "wall_mount": "free",
        "sanitary_role": None,
    },
    "FURN-TV-WALL-CONSOLE-2800": {
        "subtype": "tv_console",
        "label_vi": "Kệ TV 2.8m",
        "clearance_mm": [500, 0, 0, 0],
        "wall_mount": "back",
        "sanitary_role": None,
    },
    "FURN-ALTAR-HERITAGE-1750": {
        "subtype": "altar",
        "label_vi": "Án gian thờ 1.75m",
        "clearance_mm": [750, 0, 150, 150],
        "wall_mount": "back",
        "sanitary_role": None,
    },
    "FURN-ARMCHAIR-LOUNGE": {
        "subtype": "armchair",
        "label_vi": "Ghế đọc sách",
        "clearance_mm": [450, 100, 150, 150],
        "wall_mount": "free",
        "sanitary_role": None,
    },
    "FURN-DISPLAY-OPENVIEW-3200": {
        "subtype": "display",
        "label_vi": "Kệ trưng bày 3.2m",
        "clearance_mm": [600, 0, 0, 0],
        "wall_mount": "back",
        "sanitary_role": None,
    },
    "FURN-DISPLAY-HERITAGE-3200": {
        "subtype": "display",
        "label_vi": "Hệ tủ kệ 3.2m",
        "clearance_mm": [600, 0, 0, 0],
        "wall_mount": "back",
        "sanitary_role": None,
    },
    "FURN-LOBBY-RECEPTION-3200": {
        "subtype": "cabinet",
        "label_vi": "Quầy lễ tân 3.2m",
        "clearance_mm": [900, 600, 300, 300],
        "wall_mount": "free",
        "sanitary_role": None,
    },
}

_DEFAULT_SKU_BY_SUBTYPE: dict[str, str] = {
    "toilet": "SAN-TOILET-1PC-305",
    "basin": "SAN-BASIN-CABINET-600",
    "shower": "SAN-SHOWER-RAIN-900",
    "bed": "FURN-BED-DOUBLE-1800",
    "bed_single": "FURN-BED-SINGLE-1200",
    "wardrobe": "FURN-WARDROBE-GLASS-2400",
    "sofa": "FURN-SOFA-LIVING-SET",
    "dining": "FURN-DINING-TABLE-4SEAT",
    "kitchen": "KIT-HOME-CABINET-2800",
    "desk": "FURN-BEDROOM-DESK-1200",
    "tv_console": "FURN-TV-WALL-CONSOLE-2800",
    "altar": "FURN-ALTAR-HERITAGE-1750",
    "armchair": "FURN-ARMCHAIR-LOUNGE",
    "display": "FURN-DISPLAY-HERITAGE-3200",
    "cabinet": "FURN-WARDROBE-1600",
    "sanitary": "SAN-TOILET-1PC-305",
}


def _infer_meta_from_sku(sku: str, item: dict[str, Any] | None = None) -> dict[str, Any]:
    s = str(sku or "").upper()
    if s in _SKU_FAMILY_META:
        return dict(_SKU_FAMILY_META[s])
    cat = str((item or {}).get("category") or "").lower()
    if "TOILET" in s:
        return {"subtype": "toilet", "label_vi": "Bồn cầu", "clearance_mm": [550, 0, 180, 180], "wall_mount": "back", "sanitary_role": "toilet"}
    if "BASIN" in s or "LAVABO" in s:
        return {"subtype": "basin", "label_vi": "Lavabo rửa tay", "clearance_mm": [550, 0, 100, 100], "wall_mount": "back", "sanitary_role": "basin"}
    if "SHOWER" in s:
        return {"subtype": "shower", "label_vi": "Sen tắm đứng", "clearance_mm": [450, 0, 0, 0], "wall_mount": "back", "sanitary_role": "shower"}
    if "BED-SINGLE" in s:
        return {"subtype": "bed_single", "label_vi": "Giường đơn", "clearance_mm": [500, 0, 350, 150], "wall_mount": "back", "sanitary_role": None}
    if "BED" in s:
        return {"subtype": "bed", "label_vi": "Giường ngủ", "clearance_mm": [550, 0, 400, 400], "wall_mount": "back", "sanitary_role": None}
    if "WARDROBE" in s:
        return {"subtype": "wardrobe", "label_vi": "Tủ quần áo", "clearance_mm": [600, 0, 0, 0], "wall_mount": "back", "sanitary_role": None}
    if "SOFA" in s or "LOUNGE" in s or "TEA-LOWTABLE" in s:
        return {"subtype": "sofa", "label_vi": "Sofa phòng khách", "clearance_mm": [600, 0, 200, 200], "wall_mount": "back", "sanitary_role": None}
    if "DINING" in s or "VIP-ROUND" in s:
        return {"subtype": "dining", "label_vi": "Bộ bàn ăn", "clearance_mm": [550, 550, 450, 450], "wall_mount": "free", "sanitary_role": None}
    if "KIT-" in s or "PANTRY" in s or "STEAMER" in s or "ISLAND" in s or cat == "kitchen":
        return {"subtype": "kitchen", "label_vi": "Hệ tủ bếp", "clearance_mm": [850, 0, 0, 0], "wall_mount": "back", "sanitary_role": None}
    if "DESK" in s or "MEETING" in s:
        return {"subtype": "desk", "label_vi": "Bàn làm việc", "clearance_mm": [650, 0, 150, 150], "wall_mount": "back", "sanitary_role": None}
    if "TV-" in s:
        return {"subtype": "tv_console", "label_vi": "Kệ TV", "clearance_mm": [500, 0, 0, 0], "wall_mount": "back", "sanitary_role": None}
    if "ALTAR" in s:
        return {"subtype": "altar", "label_vi": "Án gian thờ", "clearance_mm": [750, 0, 150, 150], "wall_mount": "back", "sanitary_role": None}
    if "ARMCHAIR" in s:
        return {"subtype": "armchair", "label_vi": "Ghế thư giãn", "clearance_mm": [450, 100, 150, 150], "wall_mount": "free", "sanitary_role": None}
    if "DISPLAY" in s:
        return {"subtype": "display", "label_vi": "Tủ kệ trưng bày", "clearance_mm": [600, 0, 0, 0], "wall_mount": "back", "sanitary_role": None}
    if cat == "sanitary" or "SAN-" in s:
        return {"subtype": "toilet", "label_vi": "Thiết bị vệ sinh", "clearance_mm": [550, 0, 150, 150], "wall_mount": "back", "sanitary_role": "toilet"}
    return {"subtype": "cabinet", "label_vi": "Tủ / Kệ nội thất", "clearance_mm": [500, 0, 0, 0], "wall_mount": "back", "sanitary_role": None}


def _normalized_sku(sku: str) -> str:
    cleaned = re.sub(r"[^A-Z0-9-]+", "-", str(sku or "").upper().strip()).strip("-")
    return cleaned or "CUSTOM-ASSET-001"


def load_project_custom_families(project_dir: str | None) -> dict[str, dict[str, Any]]:
    """Load persisted custom BIM families from `<project_dir>/custom_bim_families.json`."""
    if not project_dir:
        return {}
    cpath = os.path.join(os.path.abspath(project_dir), "custom_bim_families.json")
    if not os.path.isfile(cpath):
        return {}
    try:
        with open(cpath, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        if isinstance(data, dict):
            out: dict[str, dict[str, Any]] = {}
            for k, v in data.items():
                if isinstance(v, dict):
                    norm_k = _normalized_sku(k)
                    out[norm_k] = dict(v)
                    _CUSTOM_FAMILIES[norm_k] = dict(v)
            return out
    except Exception:
        return {}
    return {}


def register_custom_family(
    sku: str,
    *,
    name: str,
    subtype: str = "cabinet",
    bbox_mm: list[int] | tuple[int, int, int] = (800, 800, 850),
    category: str = "furniture_loose",
    ifc_class: str = "IfcFurniture",
    clearance_mm: list[int] | None = None,
    wall_mount: str = "free",
    sanitary_role: str | None = None,
    glb_path: str | None = None,
    footprint_2d_mm: list[list[float]] | None = None,
    source_image: str | None = None,
    project_dir: str | None = None,
    ports_local_mm: dict[str, Any] | None = None,
    pivot: str = "back_center_bottom",
    representations: dict[str, Any] | None = None,
    auto_project_2d: bool = False,
) -> dict[str, Any]:
    """Register a custom 3D asset (e.g. from Image-to-3D / Text-to-3D) into the Unified BIM Family registry."""
    norm_sku = _normalized_sku(sku)
    if not isinstance(bbox_mm, (list, tuple)) or len(bbox_mm) < 3:
        bb = [800, 800, 850]
    else:
        bb = [max(50, min(12000, int(round(float(bbox_mm[i]))))) for i in range(3)]
    clr = [int(round(float(x))) for x in clearance_mm[:4]] if (clearance_mm and len(clearance_mm) >= 4) else [500, 150, 150, 150]
    sub = str(subtype or "cabinet").strip().lower() or "cabinet"
    fp = footprint_2d_mm if footprint_2d_mm else [
        [0.0, 0.0],
        [float(bb[0]), 0.0],
        [float(bb[0]), float(bb[1])],
        [0.0, float(bb[1])],
    ]
    reps = dict(representations or {})
    if auto_project_2d:
        try:
            from .archviz.asset_normalizer import project_mesh_to_2d_svgs
            out_svg_dir = os.path.join(os.path.abspath(project_dir), "custom_families", norm_sku.lower()) if project_dir else os.path.join(_families_dir(), "blocks", norm_sku.lower())
            proj = project_mesh_to_2d_svgs(glb_path, bb, out_svg_dir, family_id=norm_sku)
            reps.update(proj)
        except Exception:
            pass
    plan_svg = _read_family_svg(reps.get("plan_2d"))
    entry: dict[str, Any] = {
        "sku": norm_sku,
        "category": str(category or "furniture_loose"),
        "ifc_class": str(ifc_class or "IfcFurniture"),
        "name": str(name or norm_sku),
        "subtype": sub,
        "label_vi": str(name or norm_sku),
        "bbox_mm": bb,
        "pivot": str(pivot or "back_center_bottom"),
        "clearance_mm": clr,
        "wall_mount": str(wall_mount or "free"),
        "sanitary_role": sanitary_role,
        "ports_local_mm": dict(ports_local_mm or {}),
        "representations": reps,
        "plan_2d_svg": plan_svg,
        "custom_3d": True,
        "glb_path": str(glb_path) if glb_path else None,
        "footprint_2d_mm": fp,
        "source_image": os.path.basename(source_image) if source_image else None,
    }
    _CUSTOM_FAMILIES[norm_sku] = entry

    if project_dir:
        cpath = os.path.join(os.path.abspath(project_dir), "custom_bim_families.json")
        existing = load_project_custom_families(project_dir)
        existing[norm_sku] = entry
        os.makedirs(os.path.dirname(cpath), exist_ok=True)
        tmp_path = cpath + ".tmp"
        with open(tmp_path, "w", encoding="utf-8") as fh:
            json.dump(existing, fh, indent=2, ensure_ascii=False)
        os.replace(tmp_path, cpath)

    return dict(entry)


def get_family(sku: str, cat_items: dict[str, Any] | None = None) -> dict[str, Any]:
    """Return full Unified BIM Family descriptor for a catalog SKU or registered custom 3D family."""
    s_raw = str(sku or "").strip()
    s_norm = _normalized_sku(s_raw) if s_raw else ""
    if s_norm in _CUSTOM_FAMILIES:
        return dict(_CUSTOM_FAMILIES[s_norm])
    items = cat_items if cat_items is not None else (load_catalog().get("items") or {})
    raw = items.get(sku) or {}
    meta = _infer_meta_from_sku(sku, raw)
    bb = raw.get("bbox_mm")
    man_fam = _match_manifest_family(s_raw)
    if isinstance(bb, list) and len(bb) >= 3:
        bbox_mm = [int(round(float(bb[0]))), int(round(float(bb[1]))), int(round(float(bb[2])))]
    elif man_fam and isinstance(man_fam.get("bbox_mm"), list):
        bbox_mm = [int(x) for x in man_fam["bbox_mm"][:3]]
    else:
        bbox_mm = [1200, 600, 750]
    reps = dict((man_fam or {}).get("representations") or {})
    return {
        "sku": sku,
        "category": str(raw.get("category") or (man_fam or {}).get("category") or "furniture_loose"),
        "ifc_class": str(raw.get("ifc_class") or (man_fam or {}).get("ifc_class") or "IfcFurniture"),
        "name": str(raw.get("name") or (man_fam or {}).get("name_vi") or meta["label_vi"]),
        "subtype": meta["subtype"],
        "label_vi": meta["label_vi"],
        "bbox_mm": bbox_mm,
        "pivot": str((man_fam or {}).get("pivot") or "back_center_bottom"),
        "clearance_mm": list(meta["clearance_mm"]),
        "wall_mount": meta["wall_mount"],
        "sanitary_role": meta["sanitary_role"],
        "ports_local_mm": dict((man_fam or {}).get("ports_local_mm") or {}),
        "representations": reps,
        "plan_2d_svg": _read_family_svg(reps.get("plan_2d")),
    }


def list_families(
    *,
    category: str | None = None,
    subtype: str | None = None,
    max_w_mm: float | None = None,
    max_d_mm: float | None = None,
) -> list[dict[str, Any]]:
    """List Unified BIM Families eligible for architectural furniture/sanitary placement."""
    cat_items = load_catalog().get("items") or {}
    out: list[dict[str, Any]] = []
    seen_skus: set[str] = set()
    for sku, raw in cat_items.items():
        if not isinstance(raw, dict):
            continue
        if not str(sku).startswith(("FURN-", "SAN-", "KIT-")):
            continue
        fam = get_family(sku, cat_items)
        seen_skus.add(str(fam["sku"]))
        if category and str(category).lower() not in (fam["category"].lower(), fam["subtype"].lower()):
            continue
        if subtype and fam["subtype"].lower() != str(subtype).lower():
            continue
        w, d, _ = fam["bbox_mm"]
        if max_w_mm is not None and w > float(max_w_mm) and d > float(max_w_mm):
            continue
        if max_d_mm is not None and d > float(max_d_mm) and w > float(max_d_mm):
            continue
        out.append(fam)
    for c_sku, c_fam in _CUSTOM_FAMILIES.items():
        if c_sku in seen_skus:
            continue
        if category and str(category).lower() not in (str(c_fam.get("category", "")).lower(), str(c_fam.get("subtype", "")).lower()):
            continue
        if subtype and str(c_fam.get("subtype", "")).lower() != str(subtype).lower():
            continue
        w, d, _ = c_fam.get("bbox_mm") or [800, 800, 850]
        if max_w_mm is not None and w > float(max_w_mm) and d > float(max_w_mm):
            continue
        if max_d_mm is not None and d > float(max_d_mm) and w > float(max_d_mm):
            continue
        out.append(dict(c_fam))
    out.sort(key=lambda it: (it["subtype"], it["bbox_mm"][0], it["sku"]))
    return out


def resolve_sku_for_subtype(
    subtype: str,
    max_w_mm: float | None = None,
    max_d_mm: float | None = None,
) -> str:
    """Resolve best-fitting SKU for a semantic subtype (e.g. `bed`, `toilet`, `basin`)."""
    sub = str(subtype or "").strip().lower()
    if max_w_mm is not None or max_d_mm is not None:
        cands = list_families(subtype=sub, max_w_mm=max_w_mm, max_d_mm=max_d_mm)
        if cands:
            # Prefer largest valid family that still fits cleanly
            cands.sort(key=lambda it: it["bbox_mm"][0] * it["bbox_mm"][1], reverse=True)
            return str(cands[0]["sku"])
    return _DEFAULT_SKU_BY_SUBTYPE.get(sub, "FURN-WARDROBE-1600")


def fixture_bbox_mm(fx: dict[str, Any], cat_items: dict[str, Any] | None = None) -> list[int]:
    """Return canonical `[w_mm, d_mm, h_mm]` for a fixture instance (honoring `size_mm` override)."""
    sz = fx.get("size_mm")
    if isinstance(sz, list) and len(sz) >= 3 and all(float(v) > 0 for v in sz[:3]):
        return [int(round(float(sz[0]))), int(round(float(sz[1]))), int(round(float(sz[2])))]
    fam = get_family(str(fx.get("sku") or ""), cat_items)
    return list(fam["bbox_mm"])


# Canonical TRUE 3D local mesh footprints `(lx0, ly0, lx1, ly1)` in mm matching
# `blender_interior.build_bespoke_fixture_3d` (includes nightstands, chairs, stools,
# coffee tables, armrests, and countertop overhangs — Single Source of Truth for collisions).
_SKU_LOCAL_MESH_BOUNDS_MM: dict[str, tuple[float, float, float, float]] = {
    "FURN-BED-DOUBLE-1800": (-1520.0, -1020.0, 1520.0, 1110.0),
    "FURN-BED-KING-2000": (-1620.0, -1060.0, 1620.0, 1140.0),
    "FURN-BED-QUEEN-1600": (-1240.0, -1000.0, 1240.0, 1080.0),
    "FURN-BED-SINGLE-1200": (-860.0, -1000.0, 860.0, 1060.0),
    "FURN-SOFA-LIVING-SET": (-1390.0, -590.0, 1430.0, 1380.0),
    "FURN-LOBBY-LOUNGE-SET": (-1150.0, -560.0, 1150.0, 1180.0),
    "KIT-ISLAND-WATERFALL-2200": (-1120.0, -460.0, 1120.0, 840.0),
    "KIT-HOME-CABINET-2800": (-1420.0, -330.0, 1420.0, 340.0),
    "FURN-DINING-TABLE-4SEAT": (-620.0, -760.0, 620.0, 760.0),
    "FURN-DINING-TABLE-6SEAT": (-825.0, -800.0, 825.0, 800.0),
    "FURN-DINING-TABLE-8SEAT": (-1100.0, -830.0, 1100.0, 830.0),
    "FURN-WARDROBE-GLASS-2400": (-1200.0, -290.0, 1200.0, 330.0),
    "FURN-WARDROBE-1600": (-800.0, -290.0, 800.0, 330.0),
    "FURN-TV-WALL-CONSOLE-2800": (-1320.0, -220.0, 1320.0, 230.0),
    "FURN-ARMCHAIR-LOUNGE": (-420.0, -390.0, 420.0, 380.0),
    "FURN-TEA-LOWTABLE-6SEAT": (-780.0, -860.0, 780.0, 860.0),
    "FURN-ALTAR-HERITAGE-1760": (-950.0, -420.0, 950.0, 420.0),
}

_LOCAL_MESH_SUBSTRING_KEYS: tuple[tuple[str, str], ...] = (
    ("BED-KING", "FURN-BED-KING-2000"),
    ("BED-DOUBLE", "FURN-BED-DOUBLE-1800"),
    ("BED-QUEEN", "FURN-BED-QUEEN-1600"),
    ("BED-SINGLE", "FURN-BED-SINGLE-1200"),
    ("SOFA-LIVING", "FURN-SOFA-LIVING-SET"),
    ("LOBBY-LOUNGE", "FURN-LOBBY-LOUNGE-SET"),
    ("ISLAND-WATERFALL", "KIT-ISLAND-WATERFALL-2200"),
    ("KIT-HOME-CABINET", "KIT-HOME-CABINET-2800"),
    ("DINING-TABLE-8SEAT", "FURN-DINING-TABLE-8SEAT"),
    ("DINING-TABLE-6SEAT", "FURN-DINING-TABLE-6SEAT"),
    ("DINING-TABLE-4SEAT", "FURN-DINING-TABLE-4SEAT"),
    ("WARDROBE-GLASS", "FURN-WARDROBE-GLASS-2400"),
    ("WARDROBE-1600", "FURN-WARDROBE-1600"),
    ("TV-WALL-CONSOLE", "FURN-TV-WALL-CONSOLE-2800"),
    ("ARMCHAIR-LOUNGE", "FURN-ARMCHAIR-LOUNGE"),
    ("TEA-LOWTABLE", "FURN-TEA-LOWTABLE-6SEAT"),
    ("ALTAR-HERITAGE", "FURN-ALTAR-HERITAGE-1760"),
)


def fixture_local_mesh_bounds_mm(
    fx: dict[str, Any],
    cat_items: dict[str, Any] | None = None,
) -> tuple[float, float, float, float]:
    """Return exact local `(lx0, ly0, lx1, ly1)` mm bounds matching the real 3D mesh."""
    su = str(fx.get("sku") or "").strip().upper()
    if su in _SKU_LOCAL_MESH_BOUNDS_MM:
        return _SKU_LOCAL_MESH_BOUNDS_MM[su]
    for tok, ref_sku in _LOCAL_MESH_SUBSTRING_KEYS:
        if tok in su:
            return _SKU_LOCAL_MESH_BOUNDS_MM[ref_sku]
    bb = fixture_bbox_mm(fx, cat_items)
    hw, hd = float(bb[0]) * 0.5, float(bb[1]) * 0.5
    return (-hw, -hd, hw, hd)


def fixture_world_footprint_pts_mm(
    fx: dict[str, Any],
    cat_items: dict[str, Any] | None = None,
    *,
    pad_mm: float = 0.0,
) -> list[tuple[float, float]]:
    """Return the 4 world-XY corners of the TRUE 3D mesh footprint rotated CCW by `rot_deg`."""
    lx0, ly0, lx1, ly1 = fixture_local_mesh_bounds_mm(fx, cat_items)
    lx0 -= float(pad_mm)
    ly0 -= float(pad_mm)
    lx1 += float(pad_mm)
    ly1 += float(pad_mm)
    px, py = float(fx["pos_mm"][0]), float(fx["pos_mm"][1])
    rad = math.radians(float(fx.get("rot_deg") or 0.0))
    ca, sa = math.cos(rad), math.sin(rad)
    return [
        (px + ca * u - sa * v, py + sa * u + ca * v)
        for u, v in ((lx0, ly0), (lx1, ly0), (lx1, ly1), (lx0, ly1))
    ]


def fixture_world_back_center_mm(
    fx: dict[str, Any],
    cat_items: dict[str, Any] | None = None,
) -> tuple[float, float]:
    """Return exact world-XY center of the real back wall-mount edge of the 3D mesh."""
    su = str(fx.get("sku") or "")
    lx0, ly0, lx1, ly1 = fixture_local_mesh_bounds_mm(fx, cat_items)
    _bx0, by0 = fixture_back_local_vec(su)
    l_cx = 0.5 * (lx0 + lx1)
    l_by = ly1 if by0 > 0 else ly0
    px, py = float(fx["pos_mm"][0]), float(fx["pos_mm"][1])
    rad = math.radians(float(fx.get("rot_deg") or 0.0))
    ca, sa = math.cos(rad), math.sin(rad)
    return (px + ca * l_cx - sa * l_by, py + sa * l_cx + ca * l_by)


def fixture_back_local_vec(sku: str) -> tuple[float, float]:
    """Canonical local `(lx, ly)` unit vector pointing toward the fixture's wall-mount back face.

    Matches `blender_interior._local_to_world` & `arch_iso3d._local_box` (CCW rotation):
      - `SAN-TOILET*`, `SAN-BASIN*`, `LAVABO*`: back/tank/mirror is at local `+Y` `(0.0, 1.0)`.
      - All other back-mounted furniture/millwork (`BED*`, `SOFA*`, `WARDROBE*`, `KIT-HOME*`,
        `KIT-PANTRY*`, `KIT-STEAMER*`, `TV-WALL*`, `ALTAR*`, `DISPLAY*`, `DESK*`): back is at local `-Y` `(0.0, -1.0)`.
    """
    su = str(sku or "").strip().upper()
    if "TOILET" in su or "BASIN" in su or "LAVABO" in su:
        return (0.0, 1.0)
    return (0.0, -1.0)


def fixture_world_back_front_vecs(sku: str, rot_deg: float) -> tuple[tuple[float, float], tuple[float, float]]:
    """Return `(back_unit_xy, front_unit_xy)` in world XY coordinates after CCW rotation by `rot_deg`."""
    bx0, by0 = fixture_back_local_vec(sku)
    rad = math.radians(float(rot_deg or 0.0))
    c, s = math.cos(rad), math.sin(rad)
    bx = bx0 * c - by0 * s
    by = bx0 * s + by0 * c
    return (round(bx, 6), round(by, 6)), (round(-bx, 6), round(-by, 6))


_WALL_SIDE_UNIT_VECS: dict[str, tuple[float, float]] = {
    "east": (1.0, 0.0),
    "west": (-1.0, 0.0),
    "north": (0.0, 1.0),
    "south": (0.0, -1.0),
}


def rot_deg_for_back_wall(sku: str, wall_side: str) -> int:
    """Solve exact `rot_deg` in `{0, 90, 180, 270}` so `sku`'s back face points flush into `wall_side`."""
    ws = str(wall_side or "").strip().lower()
    if ws not in _WALL_SIDE_UNIT_VECS:
        raise ValueError(f"Unsupported wall_side: {wall_side!r}")
    tx, ty = _WALL_SIDE_UNIT_VECS[ws]
    bx0, by0 = fixture_back_local_vec(sku)
    ang = math.degrees(math.atan2(ty, tx) - math.atan2(by0, bx0))
    return int(round(ang / 90.0) * 90) % 360


def enrich_fixture_metadata(fx: dict[str, Any], cat_items: dict[str, Any] | None = None) -> dict[str, Any]:
    """Populate `subtype`, `label`, `size_mm`, and `ifc_class` deterministically onto a fixture dict."""
    if not isinstance(fx, dict):
        return fx
    fam = get_family(str(fx.get("sku") or ""), cat_items)
    bb = fixture_bbox_mm(fx, cat_items)
    fx["subtype"] = fam["subtype"]
    fx["label"] = str(fx.get("label") or fam["label_vi"])
    fx["size_mm"] = bb
    fx["ifc_class"] = fam["ifc_class"]
    if fam["sanitary_role"]:
        fx["sanitary_role"] = fam["sanitary_role"]
    return fx
