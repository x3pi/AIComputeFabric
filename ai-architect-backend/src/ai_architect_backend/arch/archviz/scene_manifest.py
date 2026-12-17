"""Decoupled Asset Pipeline: Lightweight WebGL Proxy Manifest <-> High-Poly Server Specimens."""
from __future__ import annotations

import copy
import json
import math
import os
from typing import Any

from .. import bim_families


def _resolve_asset_dims_mm(fx: dict[str, Any]) -> list[int]:
    if isinstance(fx.get("size_mm"), (list, tuple)) and len(fx["size_mm"]) >= 3:
        return [int(fx["size_mm"][0]), int(fx["size_mm"][1]), int(fx["size_mm"][2])]
    sku = str(fx.get("sku") or "").strip()
    fam = bim_families.get_family(sku) if sku else None
    if fam:
        return [
            int(fam.get("width_mm") or 800),
            int(fam.get("depth_mm") or 600),
            int(fam.get("height_mm") or 750),
        ]
    return [
        int(fx.get("width_mm") or 800),
        int(fx.get("depth_mm") or 600),
        int(fx.get("height_mm") or 750),
    ]


def build_decoupled_scene_manifest(
    spec: dict[str, Any],
    rev_dir: str,
    *,
    proxy_url_prefix: str = "/api/cadfabric/assets/proxy",
) -> dict[str, Any]:
    """Split architectural shell from reusable furniture/landscape instances (`Asset_ID` + transform matrix).

    - Browser receives compact JSON manifest + low-poly proxy GLB URLs (for 60 FPS InstancedMesh).
    - Server retains high-poly assets / 4K PBR / STUDIO_PROPRIETARY assets strictly for Cycles rendering.
    """
    site = spec.get("site") or {}
    storeys = [
        {
            "id": s.get("id"),
            "name": s.get("name"),
            "elevation_mm": float(s.get("elevation_mm") or 0),
            "height_mm": float(s.get("height_mm") or 3400),
            "is_roof": bool(s.get("is_roof", False)),
        }
        for s in (spec.get("storeys") or [])
    ]

    shell_glb_rel = None
    for cand in (
        os.path.join("ai_architect", "building_standalone.glb"),
        os.path.join("viewer", "building_visual_web.glb"),
        os.path.join("build", "building.glb"),
    ):
        if os.path.isfile(os.path.join(rev_dir, cand)):
            shell_glb_rel = cand.replace("\\", "/")
            break

    asset_catalog: dict[str, dict[str, Any]] = {}
    instances: list[dict[str, Any]] = []
    instance_groups: dict[str, list[str]] = {}

    for idx, fx in enumerate(spec.get("fixtures") or []):
        fid = str(fx.get("id") or f"FX-{idx + 1}")
        sku = str(fx.get("sku") or fx.get("subtype") or "GENERIC-FURN")
        asset_id = str(fx.get("asset_id") or sku)
        dims = _resolve_asset_dims_mm(fx)

        if asset_id not in asset_catalog:
            fam = bim_families.get_family(sku) or {}
            lic = str(fx.get("license_id") or fam.get("license_id") or "CC0-1.0")
            asset_catalog[asset_id] = {
                "asset_id": asset_id,
                "sku": sku,
                "subtype": str(fx.get("subtype") or fam.get("subtype") or "furniture"),
                "proxy_url": f"{proxy_url_prefix.rstrip('/')}/{asset_id}.glb",
                "dimensions_mm": dims,
                "mount_type": str(fx.get("mount_type") or fam.get("mount_type") or "floor"),
                "poly_tier": "proxy_lod",
                "hero_server_only": lic == "STUDIO_PROPRIETARY",
            }

        pos_mm = fx.get("pos_mm") or fx.get("center_mm") or [0, 0, 0]
        px_m = round(float(pos_mm[0]) / 1000.0, 4) if len(pos_mm) > 0 else 0.0
        py_m = round(float(pos_mm[1]) / 1000.0, 4) if len(pos_mm) > 1 else 0.0
        pz_m = round(float(pos_mm[2]) / 1000.0, 4) if len(pos_mm) > 2 else 0.0
        rot_deg = float(fx.get("rot_deg") or 0.0)
        rot_rad = [0.0, round(math.radians(rot_deg), 5), 0.0]
        sc = fx.get("scale") or [1.0, 1.0, 1.0]
        if isinstance(sc, (int, float)):
            sc = [float(sc), float(sc), float(sc)]

        instances.append({
            "id": fid,
            "asset_id": asset_id,
            "sku": sku,
            "storey_id": str(fx.get("storey_id") or "F1"),
            "room_id": str(fx.get("space_id") or fx.get("room_id") or ""),
            "position_m": [px_m, pz_m, py_m],  # Three.js Y-up: X, Y(up), Z(depth)
            "rotation_rad": rot_rad,
            "scale": [float(sc[0]), float(sc[1]), float(sc[2])],
        })
        instance_groups.setdefault(asset_id, []).append(fid)

    manifest = {
        "schema": "decoupled_scene_manifest_v1",
        "project_id": spec.get("project_id"),
        "shell": {
            "site_width_mm": int(site.get("width_mm") or 5000),
            "site_depth_mm": int(site.get("depth_mm") or 18000),
            "storeys": storeys,
            "walls_count": len(spec.get("walls") or []),
            "openings_count": len(spec.get("openings") or []),
            "slabs_count": len(spec.get("slabs") or []),
            "shell_glb_rel": shell_glb_rel,
        },
        "asset_catalog": asset_catalog,
        "instances": instances,
        "instance_groups": instance_groups,
    }
    raw_bytes = len(json.dumps(manifest, ensure_ascii=False).encode("utf-8"))
    manifest["stats"] = {
        "unique_assets": len(asset_catalog),
        "total_instances": len(instances),
        "instanced_groups": sum(1 for v in instance_groups.values() if len(v) > 1),
        "manifest_bytes": raw_bytes,
    }
    return manifest


def apply_manifest_transform_patch(spec: dict[str, Any], patch_instances: list[dict[str, Any]]) -> dict[str, Any]:
    """Apply lightweight browser transform patch (`[{id, position_m, rotation_rad, scale}]`) to `spec['fixtures']`."""
    updated = copy.deepcopy(spec)
    by_id = {str(p.get("id")): p for p in (patch_instances or []) if isinstance(p, dict) and p.get("id")}
    if not by_id:
        return updated

    for fx in updated.get("fixtures") or []:
        fid = str(fx.get("id") or "")
        patch = by_id.get(fid)
        if not patch:
            continue
        pos_m = patch.get("position_m")
        if isinstance(pos_m, (list, tuple)) and len(pos_m) >= 3:
            # Convert Three.js Y-up [x, y_up, z_depth] back to BIM Z-up mm [x, z_depth, y_up]
            fx["pos_mm"] = [
                int(round(float(pos_m[0]) * 1000.0)),
                int(round(float(pos_m[2]) * 1000.0)),
                int(round(float(pos_m[1]) * 1000.0)),
            ]
        rot_rad = patch.get("rotation_rad")
        if isinstance(rot_rad, (list, tuple)) and len(rot_rad) >= 2:
            fx["rot_deg"] = int(round(math.degrees(float(rot_rad[1])))) % 360
        sc = patch.get("scale")
        if isinstance(sc, (list, tuple)) and len(sc) >= 3:
            fx["scale"] = [round(float(sc[0]), 4), round(float(sc[1]), 4), round(float(sc[2]), 4)]
    return updated
