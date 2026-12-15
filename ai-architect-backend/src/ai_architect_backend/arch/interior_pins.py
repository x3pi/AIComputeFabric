"""Stage 06 Interior Screen-Projected Pins & Single-Shot Re-render for AI Architect."""
import json
import os
import shutil
import subprocess
import time
from typing import Any

from . import aa_glb_standalone, engine as E
from .cost_vn import estimate_project_cost, export_cost_deliverables
from .flow_io import _read_json, _write_json
from .flow_locks import locked_ops
from .qto_engine import compute_project_qto


_INTERIOR_SHOT_RULES = [
    {"id": "cf-int-f1", "shotPrefix": "05_", "storeyId": "F1", "kinds": ("dining_shop", "living", "kitchen_dining"), "fallbackSpace": "SP-F1-FRONT"},
    {"id": "cf-int-f2", "shotPrefix": "06_", "storeyId": "F2", "kinds": ("dining_shop", "bedroom", "living"), "fallbackSpace": "SP-F2-FRONT"},
    {"id": "cf-int-vip", "shotPrefix": "08_", "storeyId": "F3", "kinds": ("dining_shop", "bedroom", "vip"), "fallbackSpace": "SP-F3-FRONT"},
    {"id": "cf-int-atrium", "shotPrefix": "09_", "storeyId": "F1", "kinds": ("stair_hall", "corridor"), "fallbackSpace": "SP-F1-HALL"},
]

_SKU_LABELS = {
    "FURN-DINING-TABLE-4SEAT": "Bàn ăn 4 ghế",
    "FURN-DINING-TABLE-6SEAT": "Bàn tiệc 6 ghế",
    "FURN-SOFA-3SEAT": "Sofa băng dài",
    "FURN-VIP-TABLE-ROUND": "Bàn VIP tròn",
    "FURN-KITCHEN-COUNTER": "Quầy bếp & bar",
    "FURN-BED-QUEEN": "Giường ngủ Queen",
    "SAN-WC-TOILET": "Thiết bị WC",
}


def _fixture_cost_map(rdir: str) -> dict[str, int]:
    est = _read_json(os.path.join(rdir, "cost", "estimate.json"), {}) or {}
    out: dict[str, int] = {}
    for ln in est.get("boq_lines") or []:
        eid = str(ln.get("element_id") or "")
        if eid:
            out[eid] = out.get(eid, 0) + int(ln.get("line_total_vnd") or 0)
    return out


def compute_fixture_screen_pins(project_dir: str, rev: str = "rev1") -> dict[str, Any]:
    """Project `design_spec.json` fixtures into 2D normalized viewport pins (`x`: 8..92, `y`: 14..86) per view."""
    spec, spath = E.load_spec(project_dir, rev)
    rdir = os.path.dirname(os.path.abspath(spath))
    spaces_by_id = {sp["id"]: sp for sp in (spec.get("spaces") or [])}
    cost_map = _fixture_cost_map(rdir)
    site_w_mm = float((spec.get("site") or {}).get("width_mm") or 5000)
    site_d_mm = float((spec.get("site") or {}).get("depth_mm") or 18000)

    prev_doc = _read_json(os.path.join(rdir, "ai_architect", "interior_pins.json"), {}) or {}
    prev_rerender = prev_doc.get("needs_rerender") or {}

    views_pins: dict[str, list[dict]] = {}
    total_pins = 0

    for rule in _INTERIOR_SHOT_RULES:
        sid = rule["storeyId"]
        target_kinds = set(rule["kinds"])
        matched = []
        seen_xy: set[tuple[int, int]] = set()
        for fx in spec.get("fixtures") or []:
            if fx.get("storey_id") != sid:
                continue
            sp = spaces_by_id.get(fx.get("space_id") or "")
            sp_kind = str((sp or {}).get("kind") or "").lower()
            if sp and sp_kind not in target_kinds and fx.get("space_id") != rule["fallbackSpace"]:
                # Include stair fixtures only for 09_
                if rule["shotPrefix"] != "09_":
                    continue
            pos = fx.get("pos_mm") or [site_w_mm * 0.5, site_d_mm * 0.5, 0]
            if sp and isinstance(sp.get("rect_mm"), list) and len(sp["rect_mm"]) >= 4:
                rx, ry, rw, rd = [float(v) for v in sp["rect_mm"]]
                nx = (float(pos[0]) - rx) / max(400.0, rw)
                ny = (float(pos[1]) - ry) / max(400.0, rd)
            else:
                nx = float(pos[0]) / max(1000.0, site_w_mm)
                ny = float(pos[1]) / max(1000.0, site_d_mm)
            # Perspective squash toward lower half of interior camera frame
            px = int(round(max(8.0, min(92.0, 12.0 + nx * 76.0))))
            py = int(round(max(18.0, min(84.0, 32.0 + ny * 46.0))))
            while (px, py) in seen_xy:
                px = min(92, px + 5)
                if px >= 92:
                    px = 14
                    py = min(84, py + 6)
            seen_xy.add((px, py))

            sku = str(fx.get("sku") or "FURNITURE")
            label = fx.get("name") or _SKU_LABELS.get(sku) or sku.replace("FURN-", "").replace("-", " ").title()
            raw_cost = cost_map.get(fx["id"])
            cost_vnd = int(raw_cost) if raw_cost is not None else None
            matched.append({
                "id": fx["id"],
                "elementId": fx["id"],
                "name": label,
                "sku": sku,
                "storeyId": sid,
                "spaceId": fx.get("space_id") or "",
                "material": fx.get("finish_hex") or "#5C4033",
                "price": round(cost_vnd / 1e6, 1) if cost_vnd is not None else None,
                "costVnd": cost_vnd,
                "x": px,
                "y": py,
                "rot": int(fx.get("rot_deg") or 0),
                "posMm": pos,
            })
            if len(matched) >= 12:
                break
        views_pins[rule["id"]] = matched
        total_pins += len(matched)

    out_doc = {
        "schema": "ai_architect.interior_pins.v1",
        "rev": rev,
        "pin_count": total_pins,
        "views": views_pins,
        "needs_rerender": prev_rerender,
        "updated_at": round(time.time(), 2),
    }
    _write_json(os.path.join(rdir, "ai_architect", "interior_pins.json"), out_doc)
    return out_doc


def update_scene_manifest_pins(project_dir: str, rev: str = "rev1") -> dict[str, Any]:
    """Refresh `ai_architect/interior_pins.json` and sync placements in `archviz/scene/scene_manifest.json`."""
    pins = compute_fixture_screen_pins(project_dir, rev)
    rdir = os.path.abspath(E.rev_dir(project_dir, rev))
    spec, _ = E.load_spec(project_dir, rev)
    fx_by_id = {f["id"]: f for f in (spec.get("fixtures") or [])}
    man_path = os.path.join(rdir, "archviz", "scene", "scene_manifest.json")
    os.makedirs(os.path.dirname(man_path), exist_ok=True)
    if os.path.isfile(man_path):
        man = _read_json(man_path, {}) or {}
        for pl in man.get("placements") or []:
            peid = pl.get("parent_element_id")
            if peid and peid in fx_by_id:
                pos = fx_by_id[peid].get("pos_mm") or [0, 0, 0]
                loc = list(pl.get("location_m") or [0, 0, 0])
                pl["location_m"] = [round(pos[0] / 1000.0, 3), round(pos[1] / 1000.0, 3), float(loc[2] if len(loc) > 2 else 0.0)]
                pl["rot_z_deg"] = float(fx_by_id[peid].get("rot_deg") or 0)
    else:
        man = {
            "schema": "cadfabric.scene_manifest.v1",
            "rev": rev,
            "placements": [
                {
                    "parent_element_id": fx.get("id"),
                    "sku": fx.get("sku"),
                    "storey_id": fx.get("storey_id"),
                    "location_m": [round((fx.get("pos_mm") or [0, 0, 0])[i] / 1000.0, 3) for i in range(3)],
                    "rot_z_deg": float(fx.get("rot_deg") or 0),
                }
                for fx in (spec.get("fixtures") or [])
            ],
        }
    _write_json(man_path, man)
    synced_manifest = True
    return {
        "ok": True,
        "rev": rev,
        "pin_count": pins["pin_count"],
        "views": pins["views"],
        "syncedManifest": synced_manifest,
    }


def apply_interior_fixture_action(
    project_dir: str,
    rev: str,
    *,
    fixture_id: str,
    action: str,
    view_id: str = "cf-int-f1",
    dx_mm: float = 0.0,
    dy_mm: float = 0.0,
    rot_delta: int = 15,
    new_sku: str | None = None,
    finish_hex: str | None = None,
    pos_norm: tuple[float, float] | None = None,
) -> dict[str, Any]:
    """Mutate a fixture in `design_spec.json` (move/rotate/swap/delete), respect locks, update QTO/GLB/pins."""
    patch = {"operations": [{"op": action, "target_id": fixture_id}]}
    conflicts = locked_ops(project_dir, patch)
    if conflicts:
        raise ValueError(f"Phần tử nội thất {fixture_id} đang bị khóa.")

    spec, spath = E.load_spec(project_dir, rev)
    rdir = os.path.dirname(os.path.abspath(spath))
    spaces_by_id = {sp["id"]: sp for sp in (spec.get("spaces") or [])}
    fixtures = list(spec.get("fixtures") or [])
    target = next((f for f in fixtures if f.get("id") == fixture_id), None)
    if not target:
        raise ValueError(f"Không tìm thấy phần tử nội thất {fixture_id}.")

    if action == "delete":
        fixtures = [f for f in fixtures if f.get("id") != fixture_id]
        spec["fixtures"] = fixtures
    elif action == "rotate":
        target["rot_deg"] = (int(target.get("rot_deg") or 0) + int(rot_delta)) % 360
    elif action == "swap":
        target["sku"] = new_sku or ("FURN-VIP-TABLE-ROUND" if "4SEAT" in str(target.get("sku")) else "FURN-DINING-TABLE-4SEAT")
        if finish_hex:
            target["finish_hex"] = str(finish_hex).upper()
        else:
            cur_hex = str(target.get("finish_hex") or "#5C4033").upper()
            target["finish_hex"] = "#C8A97E" if cur_hex == "#5C4033" else "#5C4033"
    elif action == "move":
        sp = spaces_by_id.get(target.get("space_id") or "")
        pos = list(target.get("pos_mm") or [1500, 1500, 0])
        if (
            isinstance(pos_norm, (list, tuple))
            and len(pos_norm) >= 2
            and pos_norm[0] is not None
            and pos_norm[1] is not None
            and sp
            and isinstance(sp.get("rect_mm"), list)
            and len(sp["rect_mm"]) >= 4
        ):
            rx, ry, rw, rd = [float(v) for v in sp["rect_mm"]]
            nx = max(0.05, min(0.95, (float(pos_norm[0]) - 12.0) / 76.0))
            ny = max(0.05, min(0.95, (float(pos_norm[1]) - 32.0) / 46.0))
            pos[0] = int(round(rx + nx * rw))
            pos[1] = int(round(ry + ny * rd))
        else:
            pos[0] = int(round(pos[0] + float(dx_mm)))
            pos[1] = int(round(pos[1] + float(dy_mm)))
            if sp and isinstance(sp.get("rect_mm"), list) and len(sp["rect_mm"]) >= 4:
                rx, ry, rw, rd = [float(v) for v in sp["rect_mm"]]
                pos[0] = int(max(rx + 250, min(rx + rw - 250, pos[0])))
                pos[1] = int(max(ry + 250, min(ry + rd - 250, pos[1])))
        target["pos_mm"] = pos
    else:
        raise ValueError(f"Thao tác nội thất không hợp lệ: {action!r}")

    from . import chat_edit
    with chat_edit.project_lock(project_dir, "cập nhật nội thất"):
        _write_json(spath, spec)
    pb_path = E.project_pricebook(project_dir)
    qto = compute_project_qto(spec, pricebook_path=pb_path)
    est = estimate_project_cost(spec, qto, pricebook_path=pb_path)
    export_cost_deliverables(qto, est, os.path.join(rdir, "cost"))
    aa_glb_standalone.export_fast_standalone_glb(spec, os.path.join(rdir, "ai_architect", "building_standalone.glb"))

    pins = update_scene_manifest_pins(project_dir, rev)
    pins_path = os.path.join(rdir, "ai_architect", "interior_pins.json")
    pins_doc = _read_json(pins_path, None) or {
        "schema": "ai_architect.interior_pins.v1",
        "rev": rev,
        "pin_count": pins.get("pin_count", 0),
        "views": pins.get("views") or {},
        "needs_rerender": {},
        "updated_at": round(time.time(), 2),
    }
    pins_doc.setdefault("needs_rerender", {})[view_id] = True
    _write_json(pins_path, pins_doc)

    return {
        "ok": True,
        "rev": rev,
        "action": action,
        "fixtureId": fixture_id,
        "pins": pins_doc,
    }


def _find_shot_png(rdir: str, shot_prefix: str) -> str | None:
    for folder in (
        os.path.join(rdir, "archviz", "renders", "final"),
        os.path.join(rdir, "renders"),
    ):
        if not os.path.isdir(folder):
            continue
        for fname in sorted(os.listdir(folder)):
            if fname.startswith(shot_prefix) and fname.lower().endswith(".png"):
                return os.path.join(folder, fname)
    return None


def run_single_interior_shot(
    project_dir: str,
    rev: str = "rev1",
    *,
    shot_prefix: str = "05_",
    samples: int = 48,
    progress_cb=None,
) -> dict[str, Any]:
    """Re-render only one camera view (`shot_prefix`) and refresh `interior_pins.json`."""
    rdir = os.path.abspath(E.rev_dir(project_dir, rev))
    aa_dir = os.path.join(rdir, "ai_architect")
    os.makedirs(aa_dir, exist_ok=True)
    if callable(progress_cb):
        progress_cb("pins", 15, f"Đang đồng bộ vị trí nội thất cho góc máy {shot_prefix}...")
    pins = update_scene_manifest_pins(project_dir, rev)

    blend_path = os.path.join(rdir, "archviz", "scene", "architecture_studio_archviz.blend")
    out_png = _find_shot_png(rdir, shot_prefix) or os.path.join(aa_dir, f"{shot_prefix}interior_rerender.png")
    blender_bin = shutil.which("blender")
    rendered_blender = False

    if callable(progress_cb):
        progress_cb("render", 45, f"Đang kết xuất lại ảnh góc {shot_prefix} ({samples} samples)...")

    if blender_bin and os.path.isfile(blend_path):
        from .dashboard import _ram_guard
        from .. import tunables as _tn
        from ..process_env import NOWIN
        try:
            _ram_guard({"min_free_ram_gb": 6}, lambda _m: None, f"Blender Cycles ({shot_prefix})")
        except RuntimeError as exc:
            return {"ok": False, "rev": rev, "shotPrefix": shot_prefix, "error": str(exc), "renderedByBlender": False}
        cam_script = (
            "import bpy\n"
            "sc = bpy.context.scene\n"
            f"pref = {shot_prefix!r}\n"
            "for obj in bpy.data.objects:\n"
            "    if obj.type == 'CAMERA' and obj.name.startswith(pref):\n"
            "        sc.camera = obj\n"
            "        break\n"
            f"sc.cycles.samples = {max(16, int(samples))}\n"
            f"sc.render.filepath = {out_png!r}\n"
            "bpy.ops.render.render(write_still=True)\n"
        )
        try:
            proc = subprocess.run(
                [blender_bin, "-b", blend_path, "--python-expr", cam_script],
                capture_output=True,
                text=True,
                timeout=_tn.get("arch.cli.import_ifc.timeout_s"),
                **NOWIN,
            )
            if proc.returncode == 0 and os.path.isfile(out_png):
                rendered_blender = True
        except Exception:
            rendered_blender = False

    if not rendered_blender:
        spec_viz, _ = E.load_spec(project_dir, rev)
        if (spec_viz.get("blueprint_3d") or {}).get("elements"):
            try:
                from . import aa_blender_viz
                res_viz = aa_blender_viz.render_blueprint_archviz(
                    project_dir,
                    rev,
                    samples=max(16, int(samples)),
                    shots=(shot_prefix,),
                )
                ren_paths = res_viz.get("renders") or res_viz.get("rendered") or []
                if ren_paths and os.path.isfile(ren_paths[0]):
                    out_png = ren_paths[0]
                    rendered_blender = True
            except Exception:
                rendered_blender = False

    if not rendered_blender and not os.path.isfile(out_png):
        # Generate deterministic local preview PNG so standalone/new projects also have an updated image asset
        from PIL import Image, ImageDraw
        img = Image.new("RGB", (960, 540), (30, 34, 42))
        drw = ImageDraw.Draw(img)
        drw.text((36, 36), f"CadFabric Interior Shot {shot_prefix} ({rev})", fill=(242, 224, 184))
        img.save(out_png, format="PNG")

    if callable(progress_cb):
        progress_cb("finalize", 95, "Hoàn tất kết xuất ảnh phòng & gỡ cờ cập nhật...")

    rule = next((r for r in _INTERIOR_SHOT_RULES if r["shotPrefix"] == shot_prefix), None)
    pins_path = os.path.join(aa_dir, "interior_pins.json")
    pins_doc = _read_json(pins_path, None)
    if rule and isinstance(pins_doc, dict) and isinstance(pins_doc.get("needs_rerender"), dict):
        pins_doc["needs_rerender"][rule["id"]] = False
        _write_json(pins_path, pins_doc)

    return {
        "ok": True,
        "rev": rev,
        "shotPrefix": shot_prefix,
        "pngPath": out_png,
        "renderedByBlender": rendered_blender,
    }
