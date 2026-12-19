"""RPC handlers for BIM-CAD B-Rep tools, BIM families, spatial solver, and 3D/visual QA."""
from __future__ import annotations

from typing import Any, Callable

ProgressFn = Callable[[str, int | float, str], None]


def _bim_cad_tools_list(_args: dict[str, Any], _emit_progress: ProgressFn) -> dict[str, Any]:
    from .. import bim_cad_tools

    return {"ok": True, "tools": bim_cad_tools.list_bim_cad_tools()}


def _bim_cad_preview(args: dict[str, Any], _emit_progress: ProgressFn) -> dict[str, Any]:
    from .. import bim_cad_tools

    return bim_cad_tools.preview_bim_cad_command(
        args["project_dir"],
        args.get("rev") or "rev1",
        prompt=args.get("prompt"),
        tool_calls=args.get("toolCalls"),
        target_guid=args.get("targetGuid"),
    )


def _bim_cad_apply(args: dict[str, Any], _emit_progress: ProgressFn) -> dict[str, Any]:
    from .. import bim_cad_tools

    return bim_cad_tools.apply_bim_cad_preview(
        args["project_dir"],
        args.get("rev") or "rev1",
        preview_id=args.get("previewId"),
        prompt=args.get("prompt"),
        tool_calls=args.get("toolCalls"),
        target_guid=args.get("targetGuid"),
        rebuild_ifc=bool(args.get("rebuildIfc", True)),
    )


def _list_bim_families(args: dict[str, Any], _emit_progress: ProgressFn) -> dict[str, Any]:
    from .. import bim_families

    return {
        "ok": True,
        "families": bim_families.list_families(
            category=args.get("category"),
            subtype=args.get("subtype"),
            max_w_mm=args.get("max_w_mm"),
            max_d_mm=args.get("max_d_mm"),
        ),
    }


def _spatial_validate(args: dict[str, Any], _emit_progress: ProgressFn) -> dict[str, Any]:
    from .. import engine as E, spatial_solver

    spec, _ = E.load_spec(args["project_dir"], args.get("rev") or "rev1")
    return {"ok": True, **spatial_solver.validate_spatial_layout(spec, auto_repair=False)}


def _spatial_repair(args: dict[str, Any], _emit_progress: ProgressFn) -> dict[str, Any]:
    from ... import mcp_tools

    return mcp_tools.call_tool("bim_auto_repair_spatial_layout", {
        "project_dir": args["project_dir"],
        "rev": args.get("rev") or "rev1",
        "rebuild_ifc": bool(args.get("rebuildIfc", True)),
    })


def _place_room_furniture(args: dict[str, Any], _emit_progress: ProgressFn) -> dict[str, Any]:
    from ... import mcp_tools

    return mcp_tools.call_tool("bim_place_room_furniture", {
        "project_dir": args["project_dir"],
        "rev": args.get("rev") or "rev1",
        "storey_id": str(args.get("storeyId") or "F2"),
        "space_id": str(args.get("spaceId") or ""),
        "skus": args.get("skus"),
        "apply": bool(args.get("apply", True)),
        "rebuild_ifc": bool(args.get("rebuildIfc", True)),
    })


def _audit_3d_scene(args: dict[str, Any], _emit_progress: ProgressFn) -> dict[str, Any]:
    from ... import mcp_tools

    return mcp_tools.call_tool("bim_audit_3d_scene", {
        "project_dir": args["project_dir"],
        "rev": args.get("rev") or "rev1",
        "auto_sanitize": bool(args.get("autoSanitize", False)),
    })


def _audit_3d_element_parity(args: dict[str, Any], _emit_progress: ProgressFn) -> dict[str, Any]:
    from ... import mcp_tools

    return mcp_tools.call_tool("bim_audit_3d_element_parity", {
        "project_dir": args["project_dir"],
        "rev": args.get("rev") or "rev1",
        "blend_path": args.get("blendPath") or args.get("blend_path"),
    })


def _visual_qa_critic(args: dict[str, Any], _emit_progress: ProgressFn) -> dict[str, Any]:
    from ... import mcp_tools

    return mcp_tools.call_tool("bim_visual_qa_critic", {
        "project_dir": args["project_dir"],
        "rev": args.get("rev") or "rev1",
        "use_vlm": bool(args.get("useVlm", False)),
    })


def _add_louver_system(args: dict[str, Any], _emit_progress: ProgressFn) -> dict[str, Any]:
    from ... import mcp_tools

    return mcp_tools.call_tool("bim_add_louver_system", {
        "project_dir": args["project_dir"],
        "rev": args.get("rev") or "rev1",
        "facade": str(args.get("facade") or "auto"),
        "storey_id": str(args.get("storeyId") or args.get("storey_id") or "F2"),
        "orientation": str(args.get("orientation") or "vertical"),
        "pattern": str(args.get("pattern") or "uniform"),
        "material": str(args.get("material") or "wood_plastic"),
        "slat_width_mm": float(args.get("slatWidthMm") or args.get("slat_width_mm") or 60.0),
        "slat_depth_mm": float(args.get("slatDepthMm") or args.get("slat_depth_mm") or 120.0),
        "spacing_mm": float(args.get("spacingMm") or args.get("spacing_mm") or 120.0),
        "blade_angle_deg": (args.get("bladeAngleDeg") if args.get("bladeAngleDeg") is not None else args.get("blade_angle_deg")),
        "coverage_ratio": float(args.get("coverageRatio") or args.get("coverage_ratio") or 0.45),
        "cutout_openings": bool(args.get("cutoutOpenings", args.get("cutout_openings", True))),
        "rebuild_ifc": bool(args.get("rebuildIfc", args.get("rebuild_ifc", False))),
    })


def _build_vn_smart_roof(args: dict[str, Any], _emit_progress: ProgressFn) -> dict[str, Any]:
    from ... import mcp_tools

    return mcp_tools.call_tool("bim_build_vn_smart_roof", {
        "project_dir": args["project_dir"],
        "rev": args.get("rev") or "rev1",
        "roof_style": str(args.get("roofStyle") or args.get("roof_style") or "mai_nhat"),
        "pitch_deg": (args.get("pitchDeg") if args.get("pitchDeg") is not None else args.get("pitch_deg")),
        "overhang_mm": (args.get("overhangMm") if args.get("overhangMm") is not None else args.get("overhang_mm")),
        "truss_spacing_mm": float(args.get("trussSpacingMm") or args.get("truss_spacing_mm") or 1200.0),
        "batten_spacing_mm": float(args.get("battenSpacingMm") or args.get("batten_spacing_mm") or 330.0),
        "tiles_per_m2": float(args.get("tilesPerM2") or args.get("tiles_per_m2") or 10.5),
        "waste_pct": float(args.get("wastePct") or args.get("waste_pct") or 5.0),
        "tile_color_hex": str(args.get("tileColorHex") or args.get("tile_color_hex") or "#334155"),
        "rebuild_ifc": bool(args.get("rebuildIfc", args.get("rebuild_ifc", False))),
    })


def _build_vn_gate_fence(args: dict[str, Any], _emit_progress: ProgressFn) -> dict[str, Any]:
    from ... import mcp_tools

    return mcp_tools.call_tool("bim_build_vn_gate_fence", {
        "project_dir": args["project_dir"],
        "rev": args.get("rev") or "rev1",
        "gate_style": str(args.get("gateStyle") or args.get("gate_style") or "cnc_steel"),
        "leaves": int(args.get("leaves") or 4),
        "gate_width_mm": (args.get("gateWidthMm") if args.get("gateWidthMm") is not None else args.get("gate_width_mm")),
        "gate_height_mm": float(args.get("gateHeightMm") or args.get("gate_height_mm") or 2400.0),
        "fence_style": str(args.get("fenceStyle") or args.get("fence_style") or "brick_wood_slat"),
        "fence_height_mm": float(args.get("fenceHeightMm") or args.get("fence_height_mm") or 2200.0),
        "has_canopy": bool(args.get("hasCanopy", args.get("has_canopy", False))),
        "has_side_gate": bool(args.get("hasSideGate", args.get("has_side_gate", True))),
        "color_hex": args.get("colorHex") or args.get("color_hex"),
        "rebuild_ifc": bool(args.get("rebuildIfc", args.get("rebuild_ifc", False))),
    })


def _build_vn_kitchen_cabinet(args: dict[str, Any], _emit_progress: ProgressFn) -> dict[str, Any]:
    from ... import mcp_tools

    return mcp_tools.call_tool("bim_build_vn_kitchen_cabinet", {
        "project_dir": args["project_dir"],
        "rev": args.get("rev") or "rev1",
        "layout": str(args.get("layout") or "l_shape"),
        "storey_id": str(args.get("storeyId") or args.get("storey_id") or "F1"),
        "has_island": bool(args.get("hasIsland", args.get("has_island", False))),
        "island_length_mm": float(args.get("islandLengthMm") or args.get("island_length_mm") or 1800.0),
        "material": str(args.get("material") or "mdf_acrylic"),
        "stone_type": str(args.get("stoneType") or args.get("stone_type") or "white_quartz"),
        "color_hex": args.get("colorHex") or args.get("color_hex"),
        "rebuild_ifc": bool(args.get("rebuildIfc", args.get("rebuild_ifc", False))),
    })


def _bim_audit_design_sanity(args: dict[str, Any], _emit_progress: ProgressFn) -> dict[str, Any]:
    import json
    from .. import design_sanity_auditor, engine as E

    pdir = os.path.abspath(str(args.get("project_dir") or ""))
    if not pdir or not os.path.isdir(pdir):
        raise ValueError("Invalid project_dir for bim_audit_design_sanity")
    rev = str(args.get("rev") or "rev1")
    spec, spath = E.load_spec(pdir, rev)
    auto_rep = bool(args.get("auto_repair", args.get("autoRepair", False)))
    rebuild_ifc = bool(args.get("rebuild_ifc", args.get("rebuildIfc", False)))
    res = design_sanity_auditor.audit_design_sanity(spec, auto_repair=auto_rep)
    if auto_rep and res.get("repairedRooms"):
        with open(spath, "w", encoding="utf-8") as sf:
            json.dump(spec, sf, ensure_ascii=False, indent=2)
        if rebuild_ifc:
            try:
                E.build_full_bim_package(pdir, rev)
            except Exception as exc:
                res["ifcRebuildWarning"] = str(exc)
    return res


HANDLERS = {
    "bim_cad_tools_list": _bim_cad_tools_list,
    "bim_cad_preview": _bim_cad_preview,
    "bim_cad_apply": _bim_cad_apply,
    "list_bim_families": _list_bim_families,
    "spatial_validate": _spatial_validate,
    "spatial_repair": _spatial_repair,
    "place_room_furniture": _place_room_furniture,
    "audit_3d_scene": _audit_3d_scene,
    "bim_audit_3d_element_parity": _audit_3d_element_parity,
    "bim_audit_design_sanity": _bim_audit_design_sanity,
    "visual_qa_critic": _visual_qa_critic,
    "add_louver_system": _add_louver_system,
    "build_vn_smart_roof": _build_vn_smart_roof,
    "build_vn_gate_fence": _build_vn_gate_fence,
    "build_vn_kitchen_cabinet": _build_vn_kitchen_cabinet,
}
