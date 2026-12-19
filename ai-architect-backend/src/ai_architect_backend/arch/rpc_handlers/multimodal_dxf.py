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


def _import_2d_drawing_to_bim(args: dict[str, Any], emit_progress: ProgressFn) -> dict[str, Any]:
    """Independent Track-2 entry: upload DXF/DWG or 2D floorplan image -> build 3D OpenBIM + Technical Section + optional full docs."""
    import base64
    import json
    import os
    import tempfile

    from ... import mcp_tools
    from .. import concept_consultant_agent, dxf_floorplan_parser, engine as E
    from . import projects as projects_rpc

    projects_root = args.get("projects_root")
    if not projects_root:
        raise ValueError("Thiếu thư mục projects_root để khởi tạo dự án từ bản vẽ 2D.")

    file_name = os.path.basename(str(args.get("file_name") or args.get("fileName") or "drawing_2d.dxf").strip()) or "drawing_2d.dxf"
    ext = os.path.splitext(file_name)[1].lower()
    mime_type = str(args.get("mime_type") or args.get("mimeType") or "").lower()
    dxf_text = args.get("dxf_text") or args.get("textContent")
    file_b64 = args.get("file_base64") or args.get("fileBase64")
    data_url = str(args.get("data_url") or args.get("dataUrl") or "").strip()

    raw_bytes: bytes | None = None
    if isinstance(dxf_text, str) and dxf_text.strip():
        raw_bytes = dxf_text.encode("utf-8")
        if ext not in (".dxf", ".dwg"):
            ext = ".dxf"
    elif data_url and "," in data_url:
        hdr, b64 = data_url.split(",", 1)
        raw_bytes = base64.b64decode(b64)
        if not ext:
            if "png" in hdr.lower():
                ext = ".png"
            elif "jpeg" in hdr.lower() or "jpg" in hdr.lower():
                ext = ".jpg"
            elif "webp" in hdr.lower():
                ext = ".webp"
            elif "dxf" in hdr.lower():
                ext = ".dxf"
    elif isinstance(file_b64, str) and file_b64.strip():
        raw_bytes = base64.b64decode(file_b64.strip())

    if not raw_bytes:
        raise ValueError("Thiếu nội dung bản vẽ 2D (DXF/DWG hoặc ảnh mặt bằng 2D).")

    floors = max(1, min(6, int(args.get("floors") or 2)))
    site_w = max(3.5, float(args.get("landWidth") or args.get("site_width_m") or 5.0))
    site_l = max(4.5, float(args.get("landLength") or args.get("site_length_m") or 16.0))
    storey_id = str(args.get("storey_id") or args.get("storeyId") or "F1")
    project_code = args.get("project_code") or args.get("projectCode")
    build_full_docs = bool(args.get("build_full_docs", args.get("buildFullDocs", False)))

    is_cad = ext in (".dxf", ".dwg") or "dxf" in mime_type or "dwg" in mime_type
    is_pdf = ext == ".pdf" or "pdf" in mime_type
    source_kind = "cad_dxf" if is_cad else ("pdf_2d" if is_pdf else "raster_2d")

    emit_progress("import_2d_drawing", 15, f"Đang phân tích bản vẽ 2D ({file_name})...")
    with tempfile.TemporaryDirectory(prefix="aa_import_2d_") as tmpd:
        in_path = os.path.join(tmpd, f"upload{ext or '.dxf'}")
        with open(in_path, "wb") as f:
            f.write(raw_bytes)

        if is_cad:
            res = dxf_floorplan_parser.dxf_floorplan_to_bim(
                projects_root,
                in_path,
                floors=floors,
                storey_id=storey_id,
                project_code=project_code,
                build_ifc=True,
                build_glb=True,
            )
        else:
            img_for_vec = in_path
            if is_pdf:
                pdf_png = os.path.join(tmpd, "pdf_page_1.png")
                converted = False
                try:
                    import fitz  # type: ignore

                    pdf_doc = fitz.open(in_path)
                    if len(pdf_doc) > 0:
                        pix = pdf_doc[0].get_pixmap(dpi=180)
                        pix.save(pdf_png)
                        converted = os.path.isfile(pdf_png)
                    pdf_doc.close()
                except Exception:
                    converted = False
                if not converted:
                    import shutil as _shutil
                    import subprocess as _subprocess

                    if _shutil.which("pdftoppm"):
                        try:
                            stem = os.path.join(tmpd, "pdf_page")
                            _subprocess.run(
                                ["pdftoppm", "-png", "-f", "1", "-l", "1", "-r", "180", in_path, stem],
                                check=True,
                                timeout=30,
                                stdout=_subprocess.DEVNULL,
                                stderr=_subprocess.DEVNULL,
                            )
                            cand = f"{stem}-1.png"
                            if os.path.isfile(cand):
                                _shutil.move(cand, pdf_png)
                                converted = True
                        except Exception:
                            converted = False
                if not converted:
                    raise RuntimeError("Không thể trích xuất trang ảnh từ bản vẽ PDF. Vui lòng xuất sang DXF hoặc ảnh PNG/JPG.")
                img_for_vec = pdf_png
            res = mcp_tools.call_tool("bim_floorplan_image_to_bim", {
                "projects_root": projects_root,
                "image_path": img_for_vec,
                "site_width_m": site_w,
                "site_length_m": site_l,
                "floors": floors,
                "storey_id": storey_id,
                "project_code": project_code,
                "use_vlm": bool(args.get("useVlm", args.get("use_vlm", False))),
                "build_ifc": True,
                "build_glb": True,
            })

    if not res or not res.get("ok"):
        raise RuntimeError(str((res or {}).get("error") or "Không thể dựng OpenBIM 3D từ bản vẽ 2D đầu vào."))

    project_dir = str(res.get("project_dir") or res.get("projectDir") or "")
    project_id = str(res.get("project_id") or res.get("projectId") or (os.path.basename(project_dir) if project_dir else ""))
    rev = str(res.get("rev") or "rev1")

    section_2d_data_url = None
    parsed_summary: dict[str, Any] = {
        "sourceKind": source_kind,
        "fileName": file_name,
        "floors": floors,
        "siteWidthM": site_w,
        "siteLengthM": site_l,
        "roomCount": 0,
        "wallCount": 0,
    }

    if project_dir and os.path.isdir(project_dir):
        in_dir = os.path.join(project_dir, "inputs")
        os.makedirs(in_dir, exist_ok=True)
        # Preserve original uploaded 2D file in project inputs/
        try:
            saved_src = os.path.join(in_dir, f"uploaded_2d_{file_name}")
            with open(saved_src, "wb") as sf:
                sf.write(raw_bytes)
        except Exception:
            pass
        try:
            with open(os.path.join(in_dir, "workflow_entry_track.json"), "w", encoding="utf-8") as wf:
                json.dump(
                    {
                        "entryTrack": "drawing_2d",
                        "sourceKind": source_kind,
                        "sourceFile": file_name,
                        "requiresConceptImage": False,
                    },
                    wf,
                    ensure_ascii=False,
                    indent=2,
                )
        except Exception:
            pass

        try:
            spec, _ = E.load_spec(project_dir, rev)
            st_site = spec.get("site") or {}
            w_spec = round(float(st_site.get("width_mm") or site_w * 1000.0) / 1000.0, 2)
            l_spec = round(float(st_site.get("depth_mm") or site_l * 1000.0) / 1000.0, 2)
            non_roof_storeys = [s for s in (spec.get("storeys") or []) if not s.get("is_roof") and str(s.get("id") or "").upper() != "ROOF"]
            fl_spec = max(1, len(non_roof_storeys) or floors)
            spaces = [sp for sp in (spec.get("spaces") or []) if sp.get("kind") != "void"]
            walls = list(spec.get("walls") or [])
            parsed_summary.update({
                "siteWidthM": w_spec,
                "siteLengthM": l_spec,
                "floors": fl_spec,
                "roomCount": len(spaces),
                "wallCount": len(walls),
                "roomNames": [str(sp.get("name") or sp.get("id")) for sp in spaces[:8]],
            })
            # Render 2D Technical Section A-A directly from the imported 2D drawing spec
            sec_rooms = []
            for sp in spaces:
                rect = sp.get("rect_mm") or [0, 0, 2000, 2000]
                sec_rooms.append({
                    "storey_id": sp.get("storey_id") or "F1",
                    "name": sp.get("name") or sp.get("id") or "Phòng",
                    "y_norm": max(0.0, min(0.95, float(rect[1]) / max(1.0, l_spec * 1000.0))),
                    "h_norm": max(0.08, min(1.0, float(rect[3]) / max(1.0, l_spec * 1000.0))),
                })
            sec_out = os.path.join(in_dir, "concept_2d_section_v1.png")
            concept_consultant_agent.render_2d_technical_section_png(
                {"rooms": sec_rooms},
                w_spec,
                l_spec,
                fl_spec,
                sec_out,
                title=f"Mặt cắt kỹ thuật A-A · Nạp từ {file_name}",
            )
            with open(sec_out, "rb") as secf:
                section_2d_data_url = f"data:image/png;base64,{base64.b64encode(secf.read()).decode('ascii')}"
        except Exception:
            pass

        if build_full_docs:
            emit_progress("import_2d_drawing", 65, "Đang đồng bộ 3D, Kết cấu, MEP, Dự toán BOQ & Bộ bản vẽ thi công...")
            try:
                projects_rpc._sync_all_stages(
                    {"project_dir": project_dir, "rev": rev, "staleStages": [3, 4, 5, 6, 7, 8, 9, 10]},
                    emit_progress,
                )
            except Exception:
                pass

    emit_progress("import_2d_drawing", 100, "Đã dựng OpenBIM 3D & Mặt cắt kỹ thuật từ bản vẽ 2D.")
    return {
        "ok": True,
        "entryTrack": "drawing_2d",
        "sourceKind": source_kind,
        "projectId": project_id,
        "projectDir": project_dir,
        "rev": rev,
        "parsedSummary": parsed_summary,
        "section2dDataUrl": section_2d_data_url,
        "fullDocsBuilt": build_full_docs,
        "raw": {k: v for k, v in res.items() if k not in ("spec",)},
    }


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
    "import_2d_drawing_to_bim": _import_2d_drawing_to_bim,
    "multimodal_text_to_3d_brep": _multimodal_text_to_3d_brep,
    "multimodal_image_to_3d_asset": _multimodal_image_to_3d_asset,
    "multimodal_extract_facade_grammar": _multimodal_extract_facade_grammar,
    "multimodal_compile_facade_grammar": _multimodal_compile_facade_grammar,
    "multimodal_refine_3d_to_image": _multimodal_refine_3d_to_image,
}
