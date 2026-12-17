"""RPC handlers for multimodal text/image-to-BIM/3D, facade grammar, and DXF floorplan import."""
from __future__ import annotations

from typing import Any, Callable

ProgressFn = Callable[[str, int | float, str], None]


def _multimodal_text_to_bim(args: dict[str, Any], _emit_progress: ProgressFn) -> dict[str, Any]:
    from ... import mcp_tools

    return mcp_tools.call_tool("bim_text_to_project", {
        "projects_root": args.get("projects_root"),
        "prompt": str(args.get("prompt") or ""),
        "width_m": args.get("width_m"),
        "length_m": args.get("length_m"),
        "floors": args.get("floors"),
        "bedrooms": args.get("bedrooms"),
        "style_id": args.get("style_id"),
        "building_type": args.get("building_type"),
        "project_code": args.get("project_code"),
        "auto_cad_features": bool(args.get("auto_cad_features", True)),
        "build_ifc": bool(args.get("build_ifc", True)),
        "build_glb": bool(args.get("build_glb", True)),
    })


def _multimodal_facade_image_to_bim(args: dict[str, Any], _emit_progress: ProgressFn) -> dict[str, Any]:
    from ... import mcp_tools

    return mcp_tools.call_tool("bim_facade_image_to_project", {
        "projects_root": args.get("projects_root"),
        "image_path": str(args.get("image_path") or ""),
        "prompt": str(args.get("prompt") or ""),
        "width_m": args.get("width_m"),
        "length_m": args.get("length_m"),
        "floors": args.get("floors"),
        "bedrooms": args.get("bedrooms"),
        "project_code": args.get("project_code"),
        "use_vlm": bool(args.get("useVlm", args.get("use_vlm", False))),
        "build_ifc": bool(args.get("build_ifc", True)),
        "build_glb": bool(args.get("build_glb", True)),
    })


def _multimodal_floorplan_image_to_bim(args: dict[str, Any], _emit_progress: ProgressFn) -> dict[str, Any]:
    from ... import mcp_tools

    return mcp_tools.call_tool("bim_floorplan_image_to_bim", {
        "projects_root": args.get("projects_root"),
        "image_path": str(args.get("image_path") or ""),
        "site_width_m": float(args.get("site_width_m") or 5.0),
        "site_length_m": float(args.get("site_length_m") or 18.0),
        "floors": int(args.get("floors") or 1),
        "bedrooms": args.get("bedrooms"),
        "storey_id": str(args.get("storey_id") or "F1"),
        "room_hints": args.get("room_hints"),
        "project_code": args.get("project_code"),
        "use_vlm": bool(args.get("useVlm", args.get("use_vlm", False))),
        "build_ifc": bool(args.get("build_ifc", True)),
        "build_glb": bool(args.get("build_glb", True)),
    })


def _parse_dxf_planar(args: dict[str, Any], _emit_progress: ProgressFn) -> dict[str, Any]:
    from .. import dxf_floorplan_parser

    return dxf_floorplan_parser.parse_dxf_to_planar_graph(
        str(args.get("dxf_path") or args.get("cad_path") or ""),
        default_wall_height_mm=int(args.get("default_wall_height_mm") or 3400),
    )


def _import_dxf_floorplan(args: dict[str, Any], _emit_progress: ProgressFn) -> dict[str, Any]:
    from .. import dxf_floorplan_parser

    return dxf_floorplan_parser.dxf_floorplan_to_bim(
        args.get("projects_root"),
        str(args.get("cad_path") or args.get("dxf_path") or ""),
        floors=int(args.get("floors") or 1),
        storey_id=str(args.get("storey_id") or "F1"),
        project_code=args.get("project_code"),
        build_ifc=bool(args.get("build_ifc", True)),
        build_glb=bool(args.get("build_glb", True)),
    )


def _multimodal_text_to_3d_brep(args: dict[str, Any], _emit_progress: ProgressFn) -> dict[str, Any]:
    from ... import mcp_tools

    return mcp_tools.call_tool("bim_text_to_3d_brep", {
        "prompt": str(args.get("prompt") or ""),
        "out_glb_path": args.get("out_glb_path"),
        "out_step_path": args.get("out_step_path"),
        "tool_calls": args.get("tool_calls"),
        "storey_id": str(args.get("storey_id") or "F1"),
        "project_dir": args.get("project_dir"),
        "rev": str(args.get("rev") or "rev1"),
        "apply_to_project": bool(args.get("apply_to_project", False)),
    })


def _multimodal_image_to_3d_asset(args: dict[str, Any], _emit_progress: ProgressFn) -> dict[str, Any]:
    from ... import mcp_tools

    return mcp_tools.call_tool("bim_image_to_3d_asset", {
        "image_path": str(args.get("image_path") or ""),
        "out_glb_path": args.get("out_glb_path"),
        "prompt": str(args.get("prompt") or ""),
        "name": args.get("name"),
        "sku": args.get("sku"),
        "category": str(args.get("category") or "furniture_loose"),
        "subtype": str(args.get("subtype") or "cabinet"),
        "target_bbox_mm": args.get("target_bbox_mm"),
        "provider": str(args.get("provider") or "local_procedural"),
        "endpoint_url": args.get("endpoint_url"),
        "register_family": bool(args.get("register_family", False)),
        "project_dir": args.get("project_dir"),
    })


def _multimodal_extract_facade_grammar(args: dict[str, Any], _emit_progress: ProgressFn) -> dict[str, Any]:
    from ... import mcp_tools

    return mcp_tools.call_tool("bim_extract_facade_grammar", {
        "image_path": str(args.get("image_path") or ""),
        "floors": args.get("floors"),
        "width_m": args.get("width_m"),
        "length_m": args.get("length_m"),
        "prompt": str(args.get("prompt") or ""),
        "use_vlm": bool(args.get("useVlm", args.get("use_vlm", False))),
    })


def _multimodal_compile_facade_grammar(args: dict[str, Any], _emit_progress: ProgressFn) -> dict[str, Any]:
    from ... import mcp_tools

    return mcp_tools.call_tool("bim_compile_facade_grammar", {
        "project_dir": args["project_dir"],
        "rev": str(args.get("rev") or "rev1"),
        "facade_grammar": args.get("facade_grammar") or {},
        "image_path": args.get("image_path"),
        "max_iters": int(args.get("max_iters") or 1),
        "rebuild_ifc": bool(args.get("rebuild_ifc", True)),
    })


def _multimodal_refine_3d_to_image(args: dict[str, Any], _emit_progress: ProgressFn) -> dict[str, Any]:
    from ... import mcp_tools

    return mcp_tools.call_tool("bim_refine_3d_to_match_image", {
        "project_dir": args["project_dir"],
        "rev": str(args.get("rev") or "rev1"),
        "image_path": str(args.get("image_path") or ""),
        "max_iters": int(args.get("max_iters") or 3),
        "target_score": int(args.get("target_score") or 85),
        "use_vlm": bool(args.get("useVlm", args.get("use_vlm", False))),
        "rebuild_ifc": bool(args.get("rebuild_ifc", True)),
    })


HANDLERS = {
    "multimodal_text_to_bim": _multimodal_text_to_bim,
    "multimodal_facade_image_to_bim": _multimodal_facade_image_to_bim,
    "multimodal_floorplan_image_to_bim": _multimodal_floorplan_image_to_bim,
    "parse_dxf_planar": _parse_dxf_planar,
    "import_dxf_floorplan": _import_dxf_floorplan,
    "multimodal_text_to_3d_brep": _multimodal_text_to_3d_brep,
    "multimodal_image_to_3d_asset": _multimodal_image_to_3d_asset,
    "multimodal_extract_facade_grammar": _multimodal_extract_facade_grammar,
    "multimodal_compile_facade_grammar": _multimodal_compile_facade_grammar,
    "multimodal_refine_3d_to_image": _multimodal_refine_3d_to_image,
}
