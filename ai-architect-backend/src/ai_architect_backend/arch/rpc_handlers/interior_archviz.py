"""RPC handlers for interior pins, fast ArchViz renders, Warm Blender, and decoupled manifests."""
from __future__ import annotations

import json
import os
from typing import Any, Callable

ProgressFn = Callable[[str, int | float, str], None]


def _interior_pins(args: dict[str, Any], _emit_progress: ProgressFn) -> dict[str, Any]:
    from .. import interior_pins

    return interior_pins.update_scene_manifest_pins(
        args["project_dir"],
        args.get("rev") or "rev1",
    )


def _interior_action(args: dict[str, Any], _emit_progress: ProgressFn) -> dict[str, Any]:
    from .. import interior_pins

    return interior_pins.apply_interior_fixture_action(
        args["project_dir"],
        args.get("rev") or "rev1",
        fixture_id=str(args["fixtureId"]),
        action=str(args.get("action") or "move"),
        view_id=str(args.get("viewId") or "cf-int-f1"),
        dx_mm=float(args.get("dxMm") or 0),
        dy_mm=float(args.get("dyMm") or 0),
        rot_delta=int(args.get("rotDelta") or 15),
        new_sku=args.get("newSku"),
        finish_hex=args.get("finishHex"),
        pos_norm=tuple(args["posNorm"]) if args.get("posNorm") else None,
    )


def _interior_rerender_shot(args: dict[str, Any], emit_progress: ProgressFn) -> dict[str, Any]:
    from .. import interior_pins

    return interior_pins.run_single_interior_shot(
        args["project_dir"],
        args.get("rev") or "rev1",
        shot_prefix=str(args.get("shotPrefix") or "05_"),
        samples=int(args.get("samples") or 48),
        progress_cb=emit_progress,
    )


def _render_blueprint_archviz(args: dict[str, Any], emit_progress: ProgressFn) -> dict[str, Any]:
    from .. import aa_blender_viz

    shots_arg = args.get("shots")
    shots_tuple = (
        tuple(shots_arg)
        if isinstance(shots_arg, (list, tuple)) and shots_arg
        else ("00_", "01_", "02_", "10_", "05_", "06_")
    )
    return aa_blender_viz.render_blueprint_archviz(
        args["project_dir"],
        args.get("rev") or "rev1",
        samples=int(args.get("samples") or 18),
        shots=shots_tuple,
        mode=str(args.get("mode") or "fast_preview"),
        upscale_2x=bool(args.get("upscale_2x", False)),
        use_warm=bool(args.get("use_warm", True)),
        delta_ops=args.get("delta_ops"),
        progress_cb=emit_progress,
    )


def _warm_blender_status(_args: dict[str, Any], _emit_progress: ProgressFn) -> dict[str, Any]:
    from .. import warm_blender_client

    return {"ok": True, **warm_blender_client.get_warm_blender_status()}


def _get_decoupled_scene_manifest(args: dict[str, Any], _emit_progress: ProgressFn) -> dict[str, Any]:
    from .. import engine as E
    from ..archviz import scene_manifest

    pd = args["project_dir"]
    rev = str(args.get("rev") or "rev1")
    spec, spath = E.load_spec(pd, rev)
    return {
        "ok": True,
        **scene_manifest.build_decoupled_scene_manifest(
            spec,
            os.path.dirname(os.path.abspath(spath)),
            proxy_url_prefix=str(args.get("proxy_url_prefix") or "/api/cadfabric/assets/proxy"),
        ),
    }


def _apply_manifest_transform_patch(args: dict[str, Any], _emit_progress: ProgressFn) -> dict[str, Any]:
    from .. import aa_template_3d, engine as E
    from ..archviz import scene_manifest

    pd = args["project_dir"]
    rev = str(args.get("rev") or "rev1")
    spec, spath = E.load_spec(pd, rev)
    patch_instances = args.get("instances") or []
    updated = scene_manifest.apply_manifest_transform_patch(spec, patch_instances)
    updated = aa_template_3d.refresh_spec_blueprint_3d(updated)
    with open(spath, "w", encoding="utf-8") as fh:
        json.dump(updated, fh, ensure_ascii=False, indent=2)
    return {"ok": True, "updated_instances": len(patch_instances), "spec_path": spath}


HANDLERS = {
    "interior_pins": _interior_pins,
    "interior_action": _interior_action,
    "interior_rerender_shot": _interior_rerender_shot,
    "render_blueprint_archviz": _render_blueprint_archviz,
    "warm_blender_status": _warm_blender_status,
    "get_decoupled_scene_manifest": _get_decoupled_scene_manifest,
    "apply_manifest_transform_patch": _apply_manifest_transform_patch,
}
