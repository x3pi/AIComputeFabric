"""Multimodal Text/Image-to-BIM & Text/Image-to-3D Synthesis Pipeline.

Provides deterministic local-first compilation across 5 workflows:
1. `text_to_bim_project`: Natural-language Vietnamese/English brief -> full OpenBIM + 2D + 3D + IFC4 + 3-Gate QA.
2. `facade_image_to_bim_project`: Local exterior photo/sketch -> Pillow CV (+ optional VLM) -> matching 3D BIM + IFC4.
3. `floorplan_image_to_bim`: 2D raster floorplan image -> wall/room vectorization + CP-SAT & Shapely snapping -> BIM + IFC4.
4. `text_to_3d_parametric_brep`: Text prompt -> OpenCASCADE `TopoDS_Shape` B-Rep -> standalone `.glb` & `.step`.
5. `image_to_3d_asset_bridge`: Local photo/silhouette -> offline GLB mesh or localhost TRELLIS.2/Hunyuan3D -> BIM Family.
"""
from __future__ import annotations

import copy
import hashlib
import json
import math
import os
import re
import shutil
import unicodedata
import urllib.parse
import urllib.request
import uuid
from typing import Any

import numpy as np
from OCP.STEPControl import STEPControl_AsIs, STEPControl_Writer
from OCP.TopoDS import TopoDS_Builder, TopoDS_Compound
from PIL import Image
from scipy import ndimage

from . import (
    aa_glb_standalone,
    aa_house_types,
    aa_style_planner,
    aa_template_3d,
    bim_cad_tools,
    bim_families,
    bim_history,
    engine as E,
    ifc_builder,
    scene_3d_auditor,
    spatial_solver,
    visual_qa_critic,
)
from .spec_schema import deterministic_ifc_guid


def _norm_text(s: str) -> str:
    t = unicodedata.normalize("NFD", str(s or "")).replace("đ", "d").replace("Đ", "D")
    return "".join(c for c in t if unicodedata.category(c) != "Mn").lower().strip()


def resolve_default_projects_root() -> str:
    """Resolve safe runtime projects root when an explicit `projects_root` is omitted."""
    env_root = os.environ.get("AI_ARCHITECT_PROJECTS_ROOT", "").strip()
    if env_root:
        os.makedirs(env_root, exist_ok=True)
        return os.path.abspath(env_root)
    cur = os.path.dirname(os.path.abspath(__file__))
    for _ in range(7):
        cand = os.path.join(cur, "ai-architect", ".data", "projects")
        if os.path.isdir(os.path.dirname(cand)):
            os.makedirs(cand, exist_ok=True)
            return cand
        parent = os.path.dirname(cur)
        if parent == cur:
            break
        cur = parent
    fallback = os.path.abspath(os.path.expanduser("~/.ai_architect_projects"))
    os.makedirs(fallback, exist_ok=True)
    return fallback


def _validate_local_image_path(image_path: str) -> str:
    """Enforce strictly local image files (Zero Image Upload Privacy Guarantee)."""
    raw = str(image_path or "").strip()
    if not raw:
        raise ValueError("image_path is required")
    low = raw.lower()
    if low.startswith(("http://", "https://", "data:", "ftp://")):
        raise ValueError("Remote URLs are forbidden by the local-first Zero Image Upload policy; pass a local file path.")
    apath = os.path.abspath(os.path.expanduser(raw))
    if not os.path.isfile(apath):
        raise FileNotFoundError(f"Local image file not found: {apath}")
    return apath


def _parse_brief_to_payload(
    prompt: str,
    *,
    width_m: float | None = None,
    length_m: float | None = None,
    floors: int | None = None,
    bedrooms: int | None = None,
    style_id: str | None = None,
    building_type: str | None = None,
    project_code: str | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Parse Vietnamese/English architectural text prompt into `upsert_ui_design_project` payload."""
    n = _norm_text(prompt)

    # 1. Dimensions: `5x18`, `8×16m`, `6m x 15m`, `ngang 7 dai 14`
    parsed_w: float | None = None
    parsed_l: float | None = None
    m_dim = re.search(r"(\d+(?:[.,]\d+)?)\s*m?\s*[x×*]\s*(\d+(?:[.,]\d+)?)\s*m?", n)
    if m_dim:
        a = float(m_dim.group(1).replace(",", "."))
        b = float(m_dim.group(2).replace(",", "."))
        parsed_w, parsed_l = (min(a, b), max(a, b))
    else:
        m_wl = re.search(r"(?:ngang|rong|width)\s*(\d+(?:[.,]\d+)?)\s*m?.*?(?:dai|sau|length)\s*(\d+(?:[.,]\d+)?)\s*m?", n)
        if m_wl:
            parsed_w = float(m_wl.group(1).replace(",", "."))
            parsed_l = float(m_wl.group(2).replace(",", "."))

    w_m = round(max(3.5, min(40.0, float(width_m if width_m is not None else (parsed_w or 5.0)))), 2)
    l_m = round(max(6.0, min(60.0, float(length_m if length_m is not None else (parsed_l or 18.0)))), 2)

    # 2. Floors
    parsed_floors: int | None = None
    m_fl = re.search(r"(\d+)\s*(?:tang|lau|storey|storeys|stories|floor|floors|story)", n)
    if m_fl:
        parsed_floors = int(m_fl.group(1))
    elif "cap 4" in n or "1 tret" in n and "lau" not in n:
        parsed_floors = 1
    elif "1 tret 1 lau" in n or "2-story" in n:
        parsed_floors = 2
    elif "1 tret 2 lau" in n:
        parsed_floors = 3
    fl = max(1, min(6, int(floors if floors is not None else (parsed_floors or (2 if w_m >= 7.5 else 3)))))

    # 3. Bedrooms
    parsed_br: int | None = None
    m_br = re.search(r"(\d+)\s*(?:phong\s*ngu|pn|bedroom|bedrooms|br)\b", n)
    if m_br:
        parsed_br = int(m_br.group(1))
    br = max(1, min(8, int(bedrooms if bedrooms is not None else (parsed_br or max(2, fl)))))

    # 4. House type
    if building_type:
        ht = str(building_type)
    elif any(k in n for k in ("biet thu", "villa", "mansion")):
        ht = "biet_thu"
    elif any(k in n for k in ("cap 4", "nha vuon", "garden house", "bungalow")):
        ht = "nha_cap_4" if fl == 1 else "nha_vuon"
    elif any(k in n for k in ("shophouse", "kinh doanh", "mat pho")):
        ht = "shophouse"
    elif w_m >= 8.0:
        ht = "biet_thu"
    else:
        ht = "nha_pho"

    # 5. Architectural style
    style_lbl = "Hiện đại"
    sid = str(style_id or "")
    if not sid:
        if any(k in n for k in ("tan co dien", "neoclassical", "co dien", "chau au")):
            sid, style_lbl = "tan_co_dien", "Tân cổ điển"
        elif any(k in n for k in ("nhiet doi", "tropical", "resort")):
            sid, style_lbl = "nhiet_doi", "Nhiệt đới"
        elif any(k in n for k in ("nhat ban", "japandi", "zen", "japanese")):
            sid, style_lbl = "nhat_ban", "Nhật Bản"
        elif any(k in n for k in ("dia trung hai", "mediterranean")):
            sid, style_lbl = "dia_trung_hai", "Địa Trung Hải"
        elif "indochine" in n or "dong duong" in n:
            sid, style_lbl = "indochine", "Indochine"
        else:
            sid, style_lbl = "hien_dai", "Hiện đại"

    # 6. Roof type
    roof_type = "Mái bằng"
    if "mai nhat" in n or "japanese roof" in n:
        roof_type = "Mái Nhật"
    elif "mai thai" in n or "thai roof" in n:
        roof_type = "Mái Thái"
    elif "mansard" in n:
        roof_type = "Mái Mansard"
    elif "mai ngói" in prompt.lower() or "mai ngoi" in n or "gable" in n:
        roof_type = "Mái ngói"

    code = project_code or f"MM-{uuid.uuid4().hex[:6].upper()}"
    name = (prompt.strip()[:60] or f"Công trình {w_m:g}×{l_m:g}m {fl} tầng").strip()

    payload = {
        "name": name,
        "projectCode": code,
        "cadfabricProjectId": code.lower(),
        "houseType": ht,
        "landWidth": w_m,
        "landLength": l_m,
        "floors": fl,
        "bedrooms": br,
        "style": style_lbl,
        "roofType": roof_type,
        "customPrompt": prompt.strip(),
        "exterior": {
            "roofType": roof_type,
            "hasPool": any(k in n for k in ("ho boi", "be boi", "pool")),
            "hasPergola": "pergola" in n or "gian hoa" in n,
            "renderEngine": "standalone_glb",
            "autoCyclesOnBuild": False,
        },
    }
    parsed_meta = {
        "width_m": w_m,
        "length_m": l_m,
        "floors": fl,
        "bedrooms": br,
        "house_type": ht,
        "style_id": sid,
        "style_label": style_lbl,
        "roof_type": roof_type,
        "project_code": code,
    }
    return payload, parsed_meta


def _run_three_gate_qa(
    project_dir: str,
    rev: str = "rev1",
    *,
    auto_repair: bool = True,
    build_ifc: bool = True,
    build_glb: bool = True,
) -> dict[str, Any]:
    """Run mandatory 3-Gate Neuro-Symbolic & Visual QA and sync IFC4 / GLB artifacts."""
    spec, spath = E.load_spec(project_dir, rev)
    rdir = os.path.dirname(os.path.abspath(spath))

    spatial_rep = spatial_solver.validate_spatial_layout(spec, auto_repair=auto_repair)
    dirty = bool(spatial_rep.get("repairedCount", 0) > 0)

    if dirty:
        spec = E.propagate_spec(spec)
        spec = aa_template_3d.refresh_spec_blueprint_3d(spec)

    audit_rep = scene_3d_auditor.audit_3d_scene(spec, auto_sanitize=auto_repair)
    if audit_rep.get("sanitizedCount", 0) > 0:
        dirty = True

    if dirty:
        with open(spath, "w", encoding="utf-8") as fh:
            json.dump(spec, fh, ensure_ascii=False, indent=2)

    ifc_path = os.path.join(rdir, "build", "design.ifc")
    if build_ifc:
        os.makedirs(os.path.dirname(ifc_path), exist_ok=True)
        ifc_builder.compile_ifc4(spec, ifc_path)

    glb_path = os.path.join(rdir, "ai_architect", "building_standalone.glb")
    if build_glb:
        os.makedirs(os.path.dirname(glb_path), exist_ok=True)
        aa_glb_standalone.export_fast_standalone_glb(spec, glb_path)

    vis_qa = visual_qa_critic.run_visual_qa_critic(project_dir, rev, use_vlm=False)

    return {
        "spatial_ok": bool(spatial_rep.get("ok")),
        "spatial_repaired_count": int(spatial_rep.get("repairedCount", 0)),
        "audit_3d_ok": bool(audit_rep.get("ok")),
        "audit_3d_sanitized_count": int(audit_rep.get("sanitizedCount", 0)),
        "visual_qa_passed": bool(vis_qa.get("passed")),
        "overall_score": vis_qa.get("score_100"),
        "sheet_path": vis_qa.get("sheetPath"),
        "ifc_path": ifc_path if os.path.isfile(ifc_path) else None,
        "glb_path": glb_path if os.path.isfile(glb_path) else None,
    }


def text_to_bim_project(
    projects_root: str | None,
    prompt: str,
    *,
    width_m: float | None = None,
    length_m: float | None = None,
    floors: int | None = None,
    bedrooms: int | None = None,
    style_id: str | None = None,
    building_type: str | None = None,
    project_code: str | None = None,
    auto_cad_features: bool = True,
    build_ifc: bool = True,
    build_glb: bool = True,
) -> dict[str, Any]:
    """Workflow 1: Text-to-BIM -> Full OpenBIM `design_spec.json`, 2D/3D, B-Rep features, IFC4 & 3-Gate QA."""
    root = os.path.abspath(projects_root) if projects_root else resolve_default_projects_root()
    payload, parsed = _parse_brief_to_payload(
        prompt,
        width_m=width_m,
        length_m=length_m,
        floors=floors,
        bedrooms=bedrooms,
        style_id=style_id,
        building_type=building_type,
        project_code=project_code,
    )
    up = aa_house_types.upsert_ui_design_project(root, payload, build_3d=True, use_ai=False)
    pdir = up["projectDir"]
    rev = up["rev"]

    cad_applied: list[dict[str, Any]] = []
    if auto_cad_features and str(prompt or "").strip():
        spec_cur, _ = E.load_spec(pdir, rev)
        parsed_cad = bim_cad_tools.parse_text_to_bim_cad_tools(prompt, spec_cur)
        if parsed_cad.get("matched") and parsed_cad.get("tool_calls"):
            bim_cad_tools.apply_bim_cad_preview(
                pdir,
                rev=rev,
                prompt=prompt,
                tool_calls=parsed_cad["tool_calls"],
                rebuild_ifc=False,
            )
            cad_applied = list(parsed_cad["tool_calls"])

    qa = _run_three_gate_qa(pdir, rev, auto_repair=True, build_ifc=build_ifc, build_glb=build_glb)
    _, spath = E.load_spec(pdir, rev)

    return {
        "ok": True,
        "mode": "text_to_bim",
        "project_dir": pdir,
        "project_id": up["projectId"],
        "rev": rev,
        "parsed_params": parsed,
        "cad_features_applied": cad_applied,
        "qa": qa,
        "outputs": {
            "spec_path": spath,
            "ifc_path": qa["ifc_path"],
            "glb_path": qa["glb_path"],
            "visual_qa_sheet": qa["sheet_path"],
        },
    }


def _hex_luminance(hx: str) -> float:
    s = str(hx or "").strip().lstrip("#")
    if len(s) != 6:
        return 220.0
    try:
        r, g, b = int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16)
        return 0.2126 * r + 0.7152 * g + 0.0722 * b
    except ValueError:
        return 220.0


def _cv_info_to_custom_facade_spec(
    cv_info: dict[str, Any],
    prompt: str,
    width_m: float | None = None,
) -> dict[str, Any]:
    n = _norm_text(prompt)
    drop = float(cv_info.get("roof_drop_ratio") or 0.0)
    if "mai bang" in n or "flat" in n:
        roof_kind = "flat"
    elif "mai nhat" in n or "japanese" in n:
        roof_kind = "japanese"
    elif "mai thai" in n or "thai" in n:
        roof_kind = "thai"
    elif "mansard" in n:
        roof_kind = "mansard"
    elif "hien dai" in n or "modern" in n:
        roof_kind = "flat"
    else:
        roof_kind = "gable" if drop > 0.085 else ("japanese" if drop > 0.04 else "flat")

    wood_ratio = float(cv_info.get("wood_ratio") or 0.0)
    sym = float(cv_info.get("symmetry_score") or 0.0)
    style_id = "hien_dai"
    if "tan co dien" in n or (sym >= 0.72 and wood_ratio < 0.02 and roof_kind in ("mansard", "gable")):
        style_id = "tan_co_dien"
    elif wood_ratio > 0.08 and float(cv_info.get("warmth") or 0.0) > 0.08 and "hien dai" not in n:
        style_id = "nhiet_doi"

    raw_wall_hex = str(cv_info.get("wall_hint_hex") or "#F2EEE7")
    dark_wall_requested = any(k in n for k in ("tuong den", "tuong xam dam", "charcoal", "be tong tran"))
    if not dark_wall_requested and _hex_luminance(raw_wall_hex) < 165.0:
        wall_hex = "#F2EFE9"
    else:
        wall_hex = raw_wall_hex

    louver_side = "right" if ("ben phai" in n or "right" in n) else "left"
    has_left_fin = bool(cv_info.get("has_left_fin_hint")) or any(
        k in n for k in ("vach op da", "op da ben trai", "left fin")
    )
    has_warm_soffit = any(k in n for k in ("op tran go", "tran go", "warm soffit", "den am tran")) or wood_ratio > 0.08
    has_hanging_vines = any(k in n for k in ("cay ru", "ban cong xanh", "hanging vines")) or float(cv_info.get("greenery_ratio") or 0.0) > 0.06
    has_planter = has_hanging_vines or any(k in n for k in ("bon hoa", "bon cay", "planter"))

    is_narrow_lot = width_m is not None and float(width_m) < 7.5
    return {
        "styleId": style_id,
        "observedFloors": max(1, min(6, int(cv_info.get("horizontal_band_count") or 3))),
        "hasSymmetry": False if is_narrow_lot else (sym >= 0.58),
        **({"bayCount": 1, "wingLayout": "standard_box"} if is_narrow_lot else {}),
        "roofKind": roof_kind,
        "hasWoodLouvers": wood_ratio > 0.02 or "lam go" in n,
        "louverSide": louver_side,
        "hasLeftFin": has_left_fin,
        "hasWarmSoffit": has_warm_soffit,
        "hasHangingVines": has_hanging_vines,
        "hasPlanterBoxes": has_planter,
        "hasPool": bool(cv_info.get("has_pool_hint")) or "ho boi" in n,
        "wallHex": wall_hex,
        "roofHex": cv_info.get("roof_hint_hex") or "#56606A",
        "woodHex": cv_info.get("wood_hint_hex") or "#A97448",
        "stoneHex": cv_info.get("stone_hint_hex") or "#B8B0A4",
        "frameHex": cv_info.get("frame_hint_hex") or "#2F353D",
        "railingStyle": "balustrade" if style_id == "tan_co_dien" else "glass",
    }


def facade_image_to_bim_project(
    projects_root: str | None,
    image_path: str,
    *,
    prompt: str = "",
    width_m: float | None = None,
    length_m: float | None = None,
    floors: int | None = None,
    bedrooms: int | None = None,
    project_code: str | None = None,
    use_vlm: bool = False,
    build_ifc: bool = True,
    build_glb: bool = True,
) -> dict[str, Any]:
    """Workflow 2: Universal Image-to-BIM -> Extract FacadeGrammarIR -> Compile Generic Primitives -> Closed-Loop Refine."""
    from . import facade_grammar

    local_img = _validate_local_image_path(image_path)
    root = os.path.abspath(projects_root) if projects_root else resolve_default_projects_root()

    cv_info = aa_template_3d.analyze_reference_image_cv(local_img)
    grammar_init = facade_grammar.extract_facade_grammar_from_image(
        local_img,
        floors=floors,
        width_m=width_m,
        length_m=length_m,
        prompt=prompt,
        use_vlm=use_vlm,
    )
    inferred_floors = int(grammar_init["envelope"]["floors"])
    eff_width_m = width_m if width_m is not None else float(grammar_init["envelope"].get("width_m") or 5.0)
    custom_fspec = _cv_info_to_custom_facade_spec(cv_info, prompt, width_m=eff_width_m)
    # Enrich seed metadata generically from extracted FacadeGrammarIR (zero hardcoded archetype mapping)
    g_pal = grammar_init["palette"]
    g_roof = grammar_init["roof"]
    g_prims = grammar_init.get("primitives") or []
    custom_fspec.update({
        "observedFloors": inferred_floors,
        "roofKind": {"sloped_cantilever": "flat", "hip": "japanese", "gable": "gable"}.get(g_roof["kind"], g_roof["kind"]),
        "hasWoodLouvers": any(p.get("type") == "louver_screen" for p in g_prims),
        "hasLeftFin": any(p.get("type") == "blade_wall" and p.get("side") == "left" for p in g_prims),
        "hasWarmSoffit": bool(g_roof.get("has_wood_soffit")),
        "hasHangingVines": any(p.get("type") == "planter_greenery" and p.get("has_hanging_vines") for p in g_prims),
        "hasPlanterBoxes": any(p.get("type") == "planter_greenery" for p in g_prims),
        "wallHex": g_pal["wall_hex"],
        "roofHex": g_roof["fascia_hex"],
        "woodHex": g_pal["wood_hex"],
        "stoneHex": g_pal["stone_hex"],
        "frameHex": g_pal["frame_hex"],
    })

    payload, parsed = _parse_brief_to_payload(
        prompt or f"Công trình từ ảnh phối cảnh {inferred_floors} tầng",
        width_m=width_m,
        length_m=length_m,
        floors=inferred_floors,
        bedrooms=bedrooms,
        project_code=project_code,
    )
    payload["customFacadeSpec"] = custom_fspec
    payload["selectedDesignTemplate"] = {
        "templateId": f"img-facade-{uuid.uuid4().hex[:6]}",
        "name": payload["name"],
        "style": parsed["style_label"],
        "customFacadeSpec": custom_fspec,
    }
    payload["exterior"]["hasPool"] = custom_fspec["hasPool"]

    hid = aa_house_types.resolve_house_type_id(payload)
    vis_analysis = aa_style_planner.build_deterministic_visual_analysis(cv_info, custom_fspec, payload, hid)

    up = aa_house_types.upsert_ui_design_project(root, payload, build_3d=True, use_ai=False)
    pdir = up["projectDir"]
    rev = up["rev"]

    # Archive copy of input image inside inputs/ for full project provenance
    ext = os.path.splitext(local_img)[1] or ".png"
    dst_ref = os.path.join(pdir, "inputs", f"reference_facade{ext}")
    if os.path.abspath(local_img) != os.path.abspath(dst_ref):
        shutil.copyfile(local_img, dst_ref)

    # Closed-loop Render-Compare-Refine using generic FacadeGrammarIR compiler + 3-Gate QA
    ref_res = facade_grammar.refine_3d_to_match_image(
        pdir,
        rev,
        local_img,
        grammar=grammar_init,
        max_iters=2,
        use_vlm=False,
        rebuild_ifc=build_ifc,
    )
    qa = _run_three_gate_qa(pdir, rev, auto_repair=True, build_ifc=False, build_glb=build_glb)
    _, spath = E.load_spec(pdir, rev)

    return {
        "ok": True,
        "mode": "facade_image_to_bim",
        "project_dir": pdir,
        "project_id": up["projectId"],
        "rev": rev,
        "cv_analysis": cv_info,
        "visual_analysis": vis_analysis,
        "facade_grammar": ref_res.get("facade_grammar"),
        "fidelity": {
            "score": ref_res.get("fidelity_score"),
            "metrics": ref_res.get("metrics"),
            "iterations": ref_res.get("iterations"),
        },
        "qa": qa,
        "outputs": {
            "reference_image": dst_ref,
            "spec_path": spath,
            "ifc_path": qa["ifc_path"],
            "glb_path": qa["glb_path"],
            "visual_qa_sheet": qa["sheet_path"],
            "fidelity_diff_png": ref_res.get("fidelity_diff_png"),
        },
    }


def _extract_floorplan_topology_cv(
    image_path: str,
    site_w_mm: int,
    site_d_mm: int,
    room_hints: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Extract vectorized wall grid lines & room bounding rects from a 2D floorplan image."""
    with Image.open(image_path) as im:
        gray = im.convert("L")
        w0, h0 = gray.size
        scale = min(1.0, 640.0 / max(1, max(w0, h0)))
        if scale < 1.0:
            gray = gray.resize((max(32, int(w0 * scale)), max(32, int(h0 * scale))), Image.Resampling.BILINEAR)
        arr = np.asarray(gray, dtype=np.uint8)

    # Dark wall pixels threshold
    thresh = max(85.0, min(175.0, float(arr.mean()) - 0.55 * float(arr.std())))
    dark = arr < thresh

    ys, xs = np.where(dark)
    if len(xs) < 25:
        return {
            "wall_grid_x_mm": [200, site_w_mm - 200],
            "wall_grid_y_mm": [200, site_d_mm - 200],
            "rooms_program": [
                {"id": "SP-IMG-1", "name": "Phòng khách", "kind": "living", "zone_pref": "front"},
                {"id": "SP-IMG-2", "name": "Bếp & Phòng ăn", "kind": "kitchen_dining", "zone_pref": "rear"},
                {"id": "SP-IMG-3", "name": "Phòng ngủ", "kind": "bedroom", "zone_pref": "rear"},
                {"id": "SP-IMG-4", "name": "Phòng vệ sinh", "kind": "wc", "zone_pref": "mid"},
            ],
            "detected_rooms_count": 0,
            "extraction_confidence": "fallback",
        }

    r0, r1 = int(ys.min()), int(ys.max()) + 1
    c0, c1 = int(xs.min()), int(xs.max()) + 1
    crop_dark = dark[r0:r1, c0:c1]
    fh, fw = crop_dark.shape
    if fh < 20 or fw < 20:
        return {
            "wall_grid_x_mm": [200, site_w_mm - 200],
            "wall_grid_y_mm": [200, site_d_mm - 200],
            "rooms_program": [
                {"id": "SP-IMG-1", "name": "Phòng khách", "kind": "living", "zone_pref": "front"},
                {"id": "SP-IMG-2", "name": "Phòng ngủ", "kind": "bedroom", "zone_pref": "rear"},
            ],
            "detected_rooms_count": 0,
            "extraction_confidence": "fallback",
        }

    # Close tiny gaps in rasterized walls (door swings / compression speckles)
    wall_mask = ndimage.binary_closing(crop_dark, structure=np.ones((3, 3), dtype=bool))
    interior = ~wall_mask
    # Zero out outer border so exterior background doesn't merge with interior rooms
    interior[0, :] = False
    interior[-1, :] = False
    interior[:, 0] = False
    interior[:, -1] = False

    labeled, n_comp = ndimage.label(interior)
    slices = ndimage.find_objects(labeled) if n_comp > 0 else []
    total_px = float(fh * fw)
    raw_regions: list[dict[str, Any]] = []
    for cid in range(1, n_comp + 1):
        sl = slices[cid - 1] if cid - 1 < len(slices) else None
        if sl is None:
            continue
        ry0, ry1 = sl[0].start, sl[0].stop
        cx0, cx1 = sl[1].start, sl[1].stop
        area_px = int(np.sum(labeled[ry0:ry1, cx0:cx1] == cid))
        frac = area_px / max(1.0, total_px)
        # Skip noise flecks (< 1.5%) or outer white margins (> 85%)
        if frac < 0.015 or frac > 0.85:
            continue
        rx_mm = int(round((cx0 / fw) * site_w_mm))
        ry_mm = int(round((ry0 / fh) * site_d_mm))
        rw_mm = int(round(((cx1 - cx0) / fw) * site_w_mm))
        rd_mm = int(round(((ry1 - ry0) / fh) * site_d_mm))
        if rw_mm < 900 or rd_mm < 900:
            continue
        raw_regions.append({
            "rect_mm": [rx_mm, ry_mm, rw_mm, rd_mm],
            "area_m2": round((rw_mm * rd_mm) / 1e6, 2),
            "yc_frac": (ry0 + ry1) * 0.5 / fh,
        })

    # Sort front-to-rear then left-to-right, cap at 5 rooms for reliable townhouse/villa CP-SAT packing
    raw_regions.sort(key=lambda r: (r["rect_mm"][1], r["rect_mm"][0]))
    if len(raw_regions) > 5:
        raw_regions = sorted(raw_regions, key=lambda r: r["area_m2"], reverse=True)[:5]
        raw_regions.sort(key=lambda r: (r["rect_mm"][1], r["rect_mm"][0]))

    # Detect structural wall grid lines along X and Y from high dark-density peaks
    col_dens = np.mean(wall_mask, axis=0)
    row_dens = np.mean(wall_mask, axis=1)
    gx = [int(round((idx / fw) * site_w_mm)) for idx, d in enumerate(col_dens) if d > 0.45]
    gy = [int(round((idx / fh) * site_d_mm)) for idx, d in enumerate(row_dens) if d > 0.45]

    def _cluster_grid(vals: list[int], min_gap: int = 350) -> list[int]:
        if not vals:
            return []
        clustered = [vals[0]]
        for v in vals[1:]:
            if v - clustered[-1] >= min_gap:
                clustered.append(v)
        return clustered

    hints = list(room_hints or [])
    rooms_program: list[dict[str, Any]] = []
    if len(raw_regions) >= 2:
        min_area_idx = min(range(len(raw_regions)), key=lambda i: raw_regions[i]["area_m2"])
        for idx, reg in enumerate(raw_regions):
            rw, rd = reg["rect_mm"][2], reg["rect_mm"][3]
            if idx < len(hints) and isinstance(hints[idx], dict):
                kind = str(hints[idx].get("kind") or "bedroom")
                name = str(hints[idx].get("name") or f"Phòng {idx+1}")
            elif idx == min_area_idx and reg["area_m2"] <= 7.5:
                kind, name = "wc", "Phòng vệ sinh"
            elif idx == 0 and reg["yc_frac"] < 0.48:
                kind, name = "living", "Phòng khách"
            elif reg["yc_frac"] >= 0.55 and idx == len(raw_regions) - 1:
                kind, name = "kitchen_dining", "Bếp & Phòng ăn"
            else:
                kind, name = "bedroom", f"Phòng ngủ {idx}"

            zone_pref = "front" if reg["yc_frac"] < 0.4 else ("rear" if reg["yc_frac"] > 0.6 else "mid")
            rules = spatial_solver.ROOM_RULES_MM.get(kind, spatial_solver.ROOM_RULES_MM["bedroom"])
            # Softly clamp min bounds so CP-SAT stays feasible on narrow plots while preserving proportions
            avail_inner_w = max(1400, site_w_mm - 500)
            req_min_w = min(avail_inner_w, max(rules["min_w"], min(rw, avail_inner_w)))
            req_min_d = max(rules["min_d"], min(rd, max(rules["min_d"], site_d_mm // max(2, len(raw_regions) + 1))))
            rooms_program.append({
                "id": f"SP-FPIMG-{idx+1}",
                "name": name,
                "kind": kind,
                "min_w_mm": int(req_min_w),
                "min_d_mm": int(req_min_d),
                "zone_pref": zone_pref,
                "detected_rect_mm": reg["rect_mm"],
            })
        confidence = "high"
    else:
        rooms_program = [
            {"id": "SP-FPIMG-1", "name": "Phòng khách", "kind": "living", "zone_pref": "front"},
            {"id": "SP-FPIMG-2", "name": "Bếp & Phòng ăn", "kind": "kitchen_dining", "zone_pref": "rear"},
            {"id": "SP-FPIMG-3", "name": "Phòng ngủ", "kind": "bedroom", "zone_pref": "mid"},
            {"id": "SP-FPIMG-4", "name": "Phòng vệ sinh", "kind": "wc", "zone_pref": "mid"},
        ]
        confidence = "fallback"

    return {
        "wall_grid_x_mm": _cluster_grid(gx) or [200, site_w_mm - 200],
        "wall_grid_y_mm": _cluster_grid(gy) or [200, site_d_mm - 200],
        "rooms_program": rooms_program,
        "detected_rooms_count": len(raw_regions),
        "extraction_confidence": confidence,
    }


def _ensure_digitized_storey_walls_and_daylight(
    sim: dict[str, Any],
    storey_id: str,
    solved_rooms: list[dict[str, Any]],
    proj_id: str,
    site_w_mm: int,
    site_d_mm: int,
) -> None:
    """Sync walls, openings, and daylight shafts for digitized CP-SAT rooms (`A2` + `A5` safe)."""
    # 1. Remove stale interior walls & their hosted openings on `storey_id` (keep exterior shell + exterior openings)
    kept_walls: list[dict[str, Any]] = []
    removed_wall_ids: set[str] = set()
    for w in sim.get("walls") or []:
        if w.get("storey_id") == storey_id and not w.get("is_exterior"):
            removed_wall_ids.add(str(w.get("id") or ""))
            continue
        kept_walls.append(w)
    sim["walls"] = kept_walls
    sim["openings"] = [
        op
        for op in (sim.get("openings") or [])
        if str(op.get("host_wall_id") or "") not in removed_wall_ids
    ]

    # 2. Check existing daylight zones + openings on `storey_id` and guarantee daylight for every habitable room
    spaces = sim.get("spaces") or []
    walls_by_id = {str(w.get("id")): w for w in kept_walls if w.get("storey_id") == storey_id}
    ext_walls = [w for w in kept_walls if w.get("storey_id") == storey_id and w.get("is_exterior")]

    def _daylight_boxes() -> list[tuple[float, float, float, float]]:
        boxes: list[tuple[float, float, float, float]] = [
            (-500.0, -1000.0, float(site_w_mm) + 500.0, 250.0),
            (-500.0, float(site_d_mm) - 1800.0, float(site_w_mm) + 500.0, float(site_d_mm) + 500.0),
        ]
        for sp in spaces:
            if sp.get("storey_id") == storey_id and sp.get("kind") in ("void", "courtyard", "terrace", "balcony"):
                rc = sp.get("rect_mm") or [0, 0, 0, 0]
                boxes.append((rc[0] - 260.0, rc[1] - 260.0, rc[0] + rc[2] + 260.0, rc[1] + rc[3] + 260.0))
        return boxes

    def _rect_intersects(a: tuple[float, float, float, float], b: tuple[float, float, float, float]) -> bool:
        return not (a[2] <= b[0] or a[0] >= b[2] or a[3] <= b[1] or a[1] >= b[3])

    def _room_glazed_m2(rx: float, ry: float, rw: float, rd: float) -> float:
        total = 0.0
        for op in sim.get("openings") or []:
            if op.get("storey_id") != storey_id or op.get("interior_glazing"):
                continue
            hw = walls_by_id.get(str(op.get("host_wall_id") or ""))
            if not hw:
                continue
            sku_u = str(op.get("sku") or "").upper()
            if not (op.get("kind") == "window" or "SHOP" in sku_u or "SLIDE" in sku_u):
                continue
            ow = float(op.get("width_mm") or 1200)
            oh = float(op.get("height_mm") or 1400)
            wx1, wy1 = float(hw["start_mm"][0]), float(hw["start_mm"][1])
            wx2, wy2 = float(hw["end_mm"][0]), float(hw["end_mm"][1])
            wlen = math.hypot(wx2 - wx1, wy2 - wy1)
            if wlen > 1.0:
                off = float(op.get("offset_mm") or 0.0) + ow * 0.5
                mx = wx1 + ((wx2 - wx1) / wlen) * off
                my = wy1 + ((wy2 - wy1) / wlen) * off
            else:
                mx, my = 0.5 * (wx1 + wx2), 0.5 * (wy1 + wy2)
            if (rx - 350.0) <= mx <= (rx + rw + 350.0) and (ry - 350.0) <= my <= (ry + rd + 350.0):
                total += (ow * oh) * 1e-6
        return total

    shaft_seq = 0
    stair_boxes = [
        (
            float(st["rect_mm"][0]) - 150.0,
            float(st["rect_mm"][1]) - 150.0,
            float(st["rect_mm"][0] + st["rect_mm"][2]) + 150.0,
            float(st["rect_mm"][1] + st["rect_mm"][3]) + 150.0,
        )
        for st in (sim.get("stairs") or [])
        if st.get("storey_id") == storey_id and isinstance(st.get("rect_mm"), list) and len(st["rect_mm"]) >= 4
    ]

    for rm in solved_rooms:
        if rm.get("kind") not in ("bedroom", "living", "dining_shop", "kitchen_dining"):
            continue
        rx, ry, rw, rd = [float(v) for v in rm["rect_mm"]]
        rm_buf = (rx - 260.0, ry - 260.0, rx + rw + 260.0, ry + rd + 260.0)
        d_boxes = _daylight_boxes()
        has_contact = any(_rect_intersects(rm_buf, zb) for zb in d_boxes)

        target_wall = None
        target_offset = 0.0
        win_w = min(1500, max(900, int(rw * 0.45)))

        if not has_contact:
            # Choose lightwell placement preserving >= 2.65m width & >= 2.85m depth and avoiding stairwells
            shaft_seq += 1
            sh_w, sh_d = 1000, min(1400, max(900, int(rd * 0.4)))
            shaft_wall = None

            if rw >= 3800:
                east_wall_box = (rx + rw - 160.0, ry, rx + rw + 160.0, ry + rd)
                west_wall_box = (rx - 160.0, ry, rx + 160.0, ry + rd)
                use_west = any(_rect_intersects(east_wall_box, sb) for sb in stair_boxes) or (
                    rx <= 350.0 and not any(_rect_intersects(west_wall_box, sb) for sb in stair_boxes)
                )
                sh_y = int(ry + (rd - sh_d) * 0.5)
                if use_west:
                    sh_x = int(rx)
                    rm["rect_mm"][0] = int(rx + sh_w + 150)
                    rm["rect_mm"][2] = int(rw - sh_w - 150)
                    rx = float(rm["rect_mm"][0])
                    rw = float(rm["rect_mm"][2])
                    wx = int(round(rx))
                else:
                    rm["rect_mm"][2] = int(rw - sh_w - 150)
                    sh_x = int(rm["rect_mm"][0] + rm["rect_mm"][2] + 150)
                    rw = float(rm["rect_mm"][2])
                    wx = int(round(rx + rw))
                w_pts = ([wx, int(ry)], [wx, int(ry + rd)])
                win_span = rd
            elif rd >= 4000:
                # Carve lightwell along south/rear edge of room so bedroom width stays >= 2.6m
                sh_h = 1000
                sh_w = min(int(rw), max(1200, int(rw * 0.7)))
                sh_x = int(rx)
                rm["rect_mm"][3] = int(rd - sh_h - 150)
                sh_y = int(rm["rect_mm"][1] + rm["rect_mm"][3] + 150)
                rd = float(rm["rect_mm"][3])
                wy = int(round(ry + rd))
                sh_d = sh_h
                w_pts = ([int(rx), wy], [int(rx + rw), wy])
                win_span = rw
            else:
                # Tight room: place narrow airwell adjacent to outer setback and reuse exterior wall for window
                sh_x = max(0, int(rx) - 900)
                sh_y = int(ry + max(0.0, (rd - 1200) * 0.5))
                sh_w, sh_d = 950, min(1200, int(rd))
                w_pts = None
                win_span = rd

            for sp in spaces:
                if sp.get("id") == rm["id"]:
                    sp["rect_mm"] = list(rm["rect_mm"])
                    break

            shaft_id = f"SP-{storey_id}-LIGHTWELL-{shaft_seq}"
            spaces.append({
                "id": shaft_id,
                "ifc_guid": deterministic_ifc_guid(proj_id, f"SPACE:{shaft_id}"),
                "storey_id": storey_id,
                "name": "Giếng trời thông gió",
                "kind": "courtyard",
                "rect_mm": [sh_x, sh_y, sh_w, sh_d],
                "status": "USER_CONFIRMED",
            })
            if w_pts is not None:
                p0, p1 = w_pts
                w_box = (
                    float(min(p0[0], p1[0]) - 60),
                    float(min(p0[1], p1[1]) - 60),
                    float(max(p0[0], p1[0]) + 60),
                    float(max(p0[1], p1[1]) + 60),
                )
                if not any(_rect_intersects(w_box, sb) for sb in stair_boxes):
                    w_id = f"W-{storey_id}-LW-{shaft_seq}"
                    shaft_wall = {
                        "id": w_id,
                        "ifc_guid": deterministic_ifc_guid(proj_id, f"WALL:{w_id}"),
                        "storey_id": storey_id,
                        "start_mm": p0,
                        "end_mm": p1,
                        "thickness_mm": 110,
                        "is_exterior": False,
                        "status": "USER_CONFIRMED",
                    }
                    sim["walls"].append(shaft_wall)
                    walls_by_id[w_id] = shaft_wall
                    target_wall = shaft_wall
                    win_w = min(1400, max(900, int(win_span * 0.55)))
                    target_offset = max(200.0, (win_span - win_w) * 0.5)

        if _room_glazed_m2(rx, ry, rw, rd) < 0.8:
            if target_wall is None:
                # Pick nearest front/rear/side exterior wall whose segment spans the room
                best_dist = 1e9
                for ew in ext_walls:
                    x1, y1 = float(ew["start_mm"][0]), float(ew["start_mm"][1])
                    x2, y2 = float(ew["end_mm"][0]), float(ew["end_mm"][1])
                    wlen = math.hypot(x2 - x1, y2 - y1)
                    if wlen < 1200:
                        continue
                    mx, my = (x1 + x2) * 0.5, (y1 + y2) * 0.5
                    # Distance from room bbox center
                    dist = math.hypot((rx + rw * 0.5) - mx, (ry + rd * 0.5) - my)
                    if abs(y2 - y1) < 50:  # horizontal front/rear wall
                        if min(x1, x2) <= rx + rw and max(x1, x2) >= rx and abs(y1 - (ry if y1 < ry + rd * 0.5 else ry + rd)) <= 450:
                            if dist < best_dist:
                                best_dist = dist
                                target_wall = ew
                                target_offset = max(200.0, min(wlen - win_w - 200.0, (rx + rw * 0.5) - min(x1, x2) - win_w * 0.5))
                    elif abs(x2 - x1) < 50:  # vertical west/east wall
                        if min(y1, y2) <= ry + rd and max(y1, y2) >= ry and abs(x1 - (rx if x1 < rx + rw * 0.5 else rx + rw)) <= 450:
                            if dist < best_dist:
                                best_dist = dist
                                target_wall = ew
                                target_offset = max(200.0, min(wlen - win_w - 200.0, (ry + rd * 0.5) - min(y1, y2) - win_w * 0.5))
            if target_wall is not None:
                op_id = f"W-{storey_id}-IMG-{len(sim.get('openings') or []) + 1}"
                sim.setdefault("openings", []).append({
                    "id": op_id,
                    "ifc_guid": deterministic_ifc_guid(proj_id, f"OPEN:{op_id}"),
                    "storey_id": storey_id,
                    "kind": "window",
                    "host_wall_id": target_wall["id"],
                    "offset_mm": int(round(target_offset)),
                    "width_mm": int(win_w),
                    "height_mm": 1400,
                    "sill_mm": 900,
                    "sku": "WIN-ALUM-SLIDE-1500",
                    "status": "USER_CONFIRMED",
                })


def floorplan_image_to_bim(
    projects_root: str | None,
    image_path: str,
    *,
    site_width_m: float = 5.0,
    site_length_m: float = 18.0,
    floors: int = 1,
    bedrooms: int | None = None,
    storey_id: str = "F1",
    room_hints: list[dict[str, Any]] | None = None,
    project_code: str | None = None,
    use_vlm: bool = False,
    build_ifc: bool = True,
    build_glb: bool = True,
) -> dict[str, Any]:
    """Workflow 3: 2D Floorplan Image/Sketch-to-BIM -> Raster Vectorization + CP-SAT + Shapely + IFC4."""
    local_img = _validate_local_image_path(image_path)
    root = os.path.abspath(projects_root) if projects_root else resolve_default_projects_root()

    w_m = max(3.5, min(35.0, float(site_width_m)))
    l_m = max(6.0, min(50.0, float(site_length_m)))
    site_w_mm = int(round(w_m * 1000))
    site_d_mm = int(round(l_m * 1000))

    topo = _extract_floorplan_topology_cv(local_img, site_w_mm, site_d_mm, room_hints=room_hints)
    rooms_prog = topo["rooms_program"]
    inferred_br = bedrooms if bedrooms is not None else max(1, sum(1 for r in rooms_prog if r["kind"] == "bedroom"))

    code = project_code or f"FP-{uuid.uuid4().hex[:6].upper()}"
    base_payload = {
        "name": f"Mặt bằng số hóa {w_m:g}×{l_m:g}m",
        "projectCode": code,
        "cadfabricProjectId": code.lower(),
        "houseType": "biet_thu" if w_m >= 7.5 else "nha_pho",
        "landWidth": w_m,
        "landLength": l_m,
        "floors": max(1, min(6, int(floors))),
        "bedrooms": inferred_br,
        "style": "Hiện đại",
        "roofType": "Mái bằng",
        "exterior": {"renderEngine": "standalone_glb", "autoCyclesOnBuild": False},
    }
    up = aa_house_types.upsert_ui_design_project(root, base_payload, build_3d=True, use_ai=bool(use_vlm))
    pdir = up["projectDir"]
    rev = up["rev"]

    # Copy input sketch/floorplan into inputs/ for provenance
    ext = os.path.splitext(local_img)[1] or ".png"
    dst_fp = os.path.join(pdir, "inputs", f"reference_floorplan{ext}")
    if os.path.abspath(local_img) != os.path.abspath(dst_fp):
        shutil.copyfile(local_img, dst_fp)

    spec, spath = E.load_spec(pdir, rev)
    sim = copy.deepcopy(spec)
    proj_id = str(sim.get("project_id") or code)
    site = sim.get("site") or {}
    front_sb = int(site["front_setback_mm"]) if site.get("front_setback_mm") is not None else 0
    rear_sb = int(site["rear_setback_mm"]) if site.get("rear_setback_mm") is not None else 0

    # Preserve existing compact stair bbox if present so CP-SAT won't collide with stairwell
    stair_rect = None
    for st in sim.get("stairs") or []:
        rc = st.get("rect_mm") or st.get("bbox_mm")
        if st.get("storey_id") == storey_id and isinstance(rc, list) and len(rc) >= 4:
            bx, by, bw, bd = [int(v) for v in rc[:4]]
            if 600 <= bw <= site_w_mm - 2600 and 600 <= bd <= site_d_mm // 2:
                stair_rect = [bx, by, bw, bd]
                break

    # Solve non-overlapping rooms via OR-Tools CP-SAT; fallback gracefully if tight site bounds prevent packing all
    prog_try = copy.deepcopy(rooms_prog)
    solved = spatial_solver.solve_floorplan_program_cpsat(
        site_w_mm, site_d_mm, front_sb, rear_sb, prog_try, stair_rect_mm=stair_rect
    )
    while not solved.get("ok") and len(prog_try) > 2:
        prog_try.pop()
        solved = spatial_solver.solve_floorplan_program_cpsat(
            site_w_mm, site_d_mm, front_sb, rear_sb, prog_try, stair_rect_mm=stair_rect
        )

    if solved.get("ok") and solved.get("rooms"):
        preserved_spaces = [
            sp
            for sp in (sim.get("spaces") or [])
            if sp.get("storey_id") != storey_id
            or sp.get("kind") in ("courtyard", "void", "terrace", "balcony")
        ]
        for rm in solved["rooms"]:
            preserved_spaces.append({
                "id": rm["id"],
                "ifc_guid": deterministic_ifc_guid(proj_id, f"SPACE:{rm['id']}"),
                "storey_id": storey_id,
                "name": rm["name"],
                "kind": rm["kind"],
                "rect_mm": rm["rect_mm"],
                "status": "USER_CONFIRMED",
            })
        sim["spaces"] = preserved_spaces

        # Sync interior walls, remove ghost openings & guarantee daylight openings before placing fixtures
        _ensure_digitized_storey_walls_and_daylight(sim, storey_id, solved["rooms"], proj_id, site_w_mm, site_d_mm)

        # Regenerate unified fixtures for solved rooms (respecting updated walls & openings)
        kept_fx = [fx for fx in (sim.get("fixtures") or []) if fx.get("storey_id") != storey_id]
        for rm in solved["rooms"]:
            placed = spatial_solver.solve_room_furniture_layout(sim, storey_id, rm["id"])
            kept_fx.extend(placed.get("fixtures") or [])
        sim["fixtures"] = kept_fx
        sim = E.propagate_spec(sim)
        sim = aa_template_3d.refresh_spec_blueprint_3d(sim)

        with open(spath, "w", encoding="utf-8") as fh:
            json.dump(sim, fh, ensure_ascii=False, indent=2)

        bim_history.commit_transaction(
            pdir,
            rev,
            actor="ai_chat",
            source="floorplan_image_to_bim",
            severity="major",
            prompt=f"Digitize floorplan image into {len(solved['rooms'])} rooms on {storey_id}",
            summary_vi=[f"Số hóa mặt bằng ảnh thành {len(solved['rooms'])} phòng chuẩn CP-SAT/Shapely"],
            tool_calls=[{"tool": "bim_floorplan_image_to_bim", "params": {"storey_id": storey_id, "rooms": len(solved["rooms"])}}],
            before_spec=spec,
            after_spec=sim,
        )

    qa = _run_three_gate_qa(pdir, rev, auto_repair=True, build_ifc=build_ifc, build_glb=build_glb)
    _, spath_final = E.load_spec(pdir, rev)

    return {
        "ok": True,
        "mode": "floorplan_image_to_bim",
        "project_dir": pdir,
        "project_id": up["projectId"],
        "rev": rev,
        "extracted_topology": {
            "wall_grid_x_mm": topo["wall_grid_x_mm"],
            "wall_grid_y_mm": topo["wall_grid_y_mm"],
            "detected_rooms_count": topo["detected_rooms_count"],
            "solved_rooms_count": len(solved.get("rooms") or []),
            "rooms_program": solved.get("rooms") or rooms_prog,
            "extraction_confidence": topo["extraction_confidence"],
        },
        "qa": qa,
        "outputs": {
            "reference_image": dst_fp,
            "spec_path": spath_final,
            "ifc_path": qa["ifc_path"],
            "glb_path": qa["glb_path"],
            "visual_qa_sheet": qa["sheet_path"],
        },
    }


def text_to_3d_parametric_brep(
    prompt: str,
    out_glb_path: str,
    *,
    out_step_path: str | None = None,
    tool_calls: list[dict[str, Any]] | None = None,
    storey_id: str = "F1",
    project_dir: str | None = None,
    rev: str = "rev1",
    apply_to_project: bool = False,
) -> dict[str, Any]:
    """Workflow 4: Text-to-3D Parametric B-Rep -> True OpenCASCADE TopoDS_Shape -> standalone GLB (+ optional STEP)."""
    if project_dir and os.path.isdir(project_dir):
        base_spec, _ = E.load_spec(project_dir, rev)
    else:
        base_spec = {
            "project_id": "BREP-3D",
            "site": {"width_mm": 5000, "length_mm": 15000},
            "storeys": [
                {"id": "F1", "name": "Tầng 1", "elevation_mm": 0, "height_mm": 3600},
                {"id": "F2", "name": "Tầng 2", "elevation_mm": 3600, "height_mm": 3400},
                {"id": "ROOF", "name": "Mái", "elevation_mm": 7000, "height_mm": 1200, "is_roof": True},
            ],
        }

    calls: list[dict[str, Any]] = list(tool_calls or [])
    if not calls:
        parsed = bim_cad_tools.parse_text_to_bim_cad_tools(str(prompt or ""), base_spec)
        if parsed.get("matched") and parsed.get("tool_calls"):
            calls = list(parsed["tool_calls"])
        else:
            # Default sculptural parametric canopy/facade form when prompt has no specific architectural keyword
            calls = [{"tool": "create_cantilever_canopy", "params": {"storey_id": storey_id}}]

    meshes_spec: list[dict[str, Any]] = []
    compound = TopoDS_Compound()
    builder = TopoDS_Builder()
    builder.MakeCompound(compound)
    feat_reports: list[dict[str, Any]] = []
    seq = 0

    for tc in calls:
        tname = str(tc.get("tool") or "")
        meta = bim_cad_tools._TOOL_META.get(tname)
        if not meta:
            raise ValueError(f"Unknown parametric B-Rep tool: {tname!r}")
        params = dict(meta["parameters"])
        params.update(tc.get("params") or {})
        params.setdefault("storey_id", storey_id)
        seq += 1
        fid = f"BREP3D-{seq:03d}"
        feat = {
            "id": fid,
            "tool_name": tname,
            "label_vi": meta["label_vi"],
            "ifc_class": meta["ifc_class"],
            "part_id": meta["part_id"],
            "storey_id": str(params.get("storey_id") or storey_id),
            "material_hex": str(params.get("material_hex") or "#E6DED0"),
            "params": params,
        }
        metrics = bim_cad_tools.build_ocp_shape_and_metrics(feat, base_spec, include_shape=True)
        verts_m = metrics["vertices_m"]
        tris = metrics["triangles"]
        tri_pts = [
            (tuple(verts_m[a]), tuple(verts_m[b]), tuple(verts_m[c]))
            for a, b, c in tris
        ]
        rgba = aa_glb_standalone._hex_to_rgba(feat["material_hex"], 0.65 if tname == "create_atrium_skylight_dome" else 1.0)
        meshes_spec.append({
            "name": f"BREP_{tname}_{seq}",
            "mat_name": f"mat_{tname}_{seq}",
            "rgba": rgba,
            "metallic": 0.15 if meta["part_id"] in ("facade", "roof") else 0.05,
            "roughness": 0.45,
            "alpha_mode": "BLEND" if tname == "create_atrium_skylight_dome" else None,
            "triangles": tri_pts,
        })
        builder.Add(compound, metrics["shape"])
        feat_reports.append({
            "id": fid,
            "tool_name": tname,
            "label_vi": meta["label_vi"],
            "ifc_class": meta["ifc_class"],
            "net_volume_m3": metrics["net_volume_m3"],
            "gross_surface_area_m2": metrics["gross_surface_area_m2"],
            "bbox_mm": metrics["bbox_mm"],
            "triangle_count": len(tri_pts),
        })

    glb_bytes = aa_glb_standalone._build_glb_bytes(meshes_spec)
    abs_glb = os.path.abspath(out_glb_path)
    os.makedirs(os.path.dirname(abs_glb), exist_ok=True)
    with open(abs_glb, "wb") as fh:
        fh.write(glb_bytes)

    abs_step: str | None = None
    if out_step_path:
        abs_step = os.path.abspath(out_step_path)
        os.makedirs(os.path.dirname(abs_step), exist_ok=True)
        writer = STEPControl_Writer()
        writer.Transfer(compound, STEPControl_AsIs)
        status = writer.Write(abs_step)
        if int(status) == 0:
            raise RuntimeError(f"Failed writing OpenCASCADE STEP file to {abs_step}")

    applied_res = None
    if apply_to_project and project_dir:
        applied_res = bim_cad_tools.apply_bim_cad_preview(
            project_dir,
            rev=rev,
            prompt=prompt,
            tool_calls=calls,
            rebuild_ifc=True,
        )

    return {
        "ok": True,
        "mode": "text_to_3d_brep",
        "glb_path": abs_glb,
        "glb_bytes": len(glb_bytes),
        "step_path": abs_step,
        "features": feat_reports,
        "applied_to_project": applied_res,
    }


def _verify_loopback_endpoint(endpoint_url: str | None) -> str:
    """Enforce strictly local/loopback URL for neural 3D adapters (no external uploads)."""
    url = str(endpoint_url or os.environ.get("AI_ARCHITECT_LOCAL_3D_ENDPOINT") or "").strip()
    if not url:
        raise ValueError(
            "No local neural 3D endpoint configured. Set `endpoint_url` or `AI_ARCHITECT_LOCAL_3D_ENDPOINT` to a localhost URL."
        )
    parsed = urllib.parse.urlparse(url)
    host = (parsed.hostname or "").lower()
    if parsed.scheme not in ("http", "https") or host not in ("127.0.0.1", "localhost", "::1"):
        raise ValueError(
            f"External neural 3D endpoint blocked ({url!r}): Zero Image Upload Privacy Policy permits loopback hosts only."
        )
    return url


def image_to_3d_asset_bridge(
    image_path: str,
    out_glb_path: str,
    *,
    prompt: str = "",
    name: str | None = None,
    sku: str | None = None,
    category: str = "furniture_loose",
    subtype: str = "cabinet",
    target_bbox_mm: list[int] | None = None,
    provider: str = "local_procedural",
    endpoint_url: str | None = None,
    register_family: bool = False,
    project_dir: str | None = None,
) -> dict[str, Any]:
    """Workflow 5: Image-to-3D Asset Bridge (Local Silhouette Extrusion OR Localhost TRELLIS.2/Hunyuan3D -> BIM Family)."""
    local_img = _validate_local_image_path(image_path)
    abs_glb = os.path.abspath(out_glb_path)
    os.makedirs(os.path.dirname(abs_glb), exist_ok=True)

    sub = str(subtype or "cabinet").strip().lower() or "cabinet"
    if isinstance(target_bbox_mm, list) and len(target_bbox_mm) >= 3:
        bbox_mm = [max(80, min(12000, int(round(float(target_bbox_mm[i]))))) for i in range(3)]
    else:
        default_sku = bim_families.resolve_sku_for_subtype(sub)
        bbox_mm = list(bim_families.get_family(default_sku)["bbox_mm"])

    w_m, d_m, h_m = bbox_mm[0] / 1000.0, bbox_mm[1] / 1000.0, bbox_mm[2] / 1000.0

    # Compute local CV silhouette + dominant color even when calling neural bridge (needed for 2D CAD footprint)
    with Image.open(local_img) as im:
        rgba = im.convert("RGBA").resize((24, 24), Image.Resampling.BILINEAR)
        arr = np.asarray(rgba, dtype=np.uint8)

    corners = np.array([arr[0, 0, :3], arr[0, -1, :3], arr[-1, 0, :3], arr[-1, -1, :3]], dtype=np.float32)
    bg_rgb = np.median(corners, axis=0)
    rgb = arr[:, :, :3].astype(np.float32)
    alpha = arr[:, :, 3]
    dist = np.linalg.norm(rgb - bg_rgb, axis=2)
    fg_mask = (alpha > 40) & ((dist > 34.0) | (np.mean(rgb, axis=2) < 215.0))
    if int(np.sum(fg_mask)) < 8:
        fg_mask = np.ones((24, 24), dtype=bool)

    fg_pixels = rgb[fg_mask]
    dom_rgb = np.clip(np.median(fg_pixels, axis=0), 20, 240).astype(int)
    dom_hex = f"#{int(dom_rgb[0]):02X}{int(dom_rgb[1]):02X}{int(dom_rgb[2]):02X}"
    fill_ratio = round(float(np.mean(fg_mask)), 3)

    # Footprint 2D polygon derived from silhouette width span along X-Z (or rectangular fallback)
    footprint_2d_mm = [
        [0.0, 0.0],
        [float(bbox_mm[0]), 0.0],
        [float(bbox_mm[0]), float(bbox_mm[1])],
        [0.0, float(bbox_mm[1])],
    ]

    prov = str(provider or "local_procedural").strip().lower()
    if prov == "local_neural_endpoint":
        url = _verify_loopback_endpoint(endpoint_url)
        with open(local_img, "rb") as img_f:
            img_b = img_f.read()
        req = urllib.request.Request(
            url,
            data=img_b,
            headers={
                "Content-Type": "application/octet-stream",
                "X-Prompt": str(prompt or ""),
                "X-Target-BBox-MM": json.dumps(bbox_mm),
            },
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=30) as resp:
            glb_bytes = resp.read()
        if not glb_bytes.startswith(b"glTF"):
            raise ValueError("Local neural 3D endpoint did not return a valid binary glTF (.glb) stream.")
        with open(abs_glb, "wb") as out_f:
            out_f.write(glb_bytes)
    else:
        prov = "local_procedural"
        # Convert 24x24 foreground silhouette (image top row=0 -> Z=h_m, bottom row=23 -> Z=0) into 3D multi-layered voxel relief
        # Downsample cleanly to 12x12 columns with contoured depth profile so any shape produces a crisp watertight GLB
        boxes: list[tuple[float, float, float, float, float, float]] = []
        grid_n = 12
        for gy in range(grid_n):
            for gx in range(grid_n):
                patch = fg_mask[gy * 2: (gy + 1) * 2, gx * 2: (gx + 1) * 2]
                if not np.any(patch):
                    continue
                x0 = (gx / grid_n) * w_m - (w_m * 0.5)
                x1 = ((gx + 1) / grid_n) * w_m - (w_m * 0.5)
                z1 = (1.0 - (gy / grid_n)) * h_m
                z0 = (1.0 - ((gy + 1) / grid_n)) * h_m
                # Center columns have slightly fuller depth than rim columns for volumetric appearance
                dx_norm = abs((gx + 0.5) / grid_n - 0.5) * 2.0
                depth_factor = max(0.45, 1.0 - 0.4 * dx_norm)
                hd = (d_m * 0.5) * depth_factor
                boxes.append((x0, -hd, z0, x1, hd, z1))
        if not boxes:
            boxes.append((-w_m * 0.5, -d_m * 0.5, 0.0, w_m * 0.5, d_m * 0.5, h_m))
        glb_bytes = aa_glb_standalone._build_glb_bytes([{
            "name": f"IMG3D_{sub}",
            "mat_name": "mat_img3d_asset",
            "rgba": aa_glb_standalone._hex_to_rgba(dom_hex, 1.0),
            "metallic": 0.08,
            "roughness": 0.58,
            "boxes": boxes,
        }])
        with open(abs_glb, "wb") as out_f:
            out_f.write(glb_bytes)

    registered_entry = None
    norm_sku = sku or f"CUSTOM-{sub.upper()}-{uuid.uuid4().hex[:4].upper()}"
    if register_family:
        registered_entry = bim_families.register_custom_family(
            norm_sku,
            name=name or (prompt.strip()[:48] if prompt.strip() else f"3D Asset {sub}"),
            subtype=sub,
            bbox_mm=bbox_mm,
            category=category,
            ifc_class="IfcFurniture",
            glb_path=abs_glb,
            footprint_2d_mm=footprint_2d_mm,
            source_image=local_img,
            project_dir=project_dir,
        )

    return {
        "ok": True,
        "mode": "image_to_3d_asset",
        "provider": prov,
        "glb_path": abs_glb,
        "glb_bytes": len(glb_bytes),
        "bbox_mm": bbox_mm,
        "dominant_color_hex": dom_hex,
        "silhouette_fill_ratio": fill_ratio,
        "footprint_2d_mm": footprint_2d_mm,
        "registered_family": registered_entry,
    }


def extract_floorplan_rooms_from_image(
    image_path: str,
    site_width_m: float,
    site_length_m: float,
    *,
    floors: int = 1,
) -> list[dict[str, Any]]:
    """Use VLM to extract room layout rectangles (`x, y, w, h` in Web-2D top-left meters) from any floorplan or 3D cutaway image."""
    local_img = _validate_local_image_path(image_path)
    from .. import model_registry
    from . import gauntlet_visual_pilot

    crit_prov, crit_mid = model_registry.resolve_sovereign_model(None, role="critic")
    w_m = max(3.5, float(site_width_m))
    l_m = max(4.0, float(site_length_m))
    prompt = (
        f"Inspect `{local_img}` using `read_file` (2D floorplan or 3D isometric cutaway floorplan).\n"
        f"Map the ground floor rooms into a {w_m:.2f}m (width X: 0=left .. {w_m:.2f}=right) by {l_m:.2f}m "
        f"(depth Y: 0=REAR/top .. {l_m:.2f}=FRONT/street/bottom) coordinate frame.\n"
        + ("Do NOT invent a staircase hall because this is a 1-story building.\n" if int(floors) <= 1 else "")
        + "Return ONLY ONE JSON array (no markdown) of non-overlapping rectangular rooms covering the interior + porch:\n"
        '[{"id": "SP-F1-...", "name": "<Vietnamese name>", "kind": "porch|living|kitchen|bedroom|wc|closet|courtyard", '
        '"x": <left_m>, "y": <rear_top_m>, "w": <width_m>, "h": <depth_m>}]'
    )
    ok, raw, _dt = gauntlet_visual_pilot._run_vlm_cli(
        prompt,
        provider=crit_prov,
        model=crit_mid,
        add_dirs=[os.path.dirname(local_img)],
        timeout_s=120,
    )
    if not ok or not raw:
        return []
    m = re.search(r"\[[\s\S]*\]", raw)
    if not m:
        return []
    try:
        parsed = json.loads(m.group(0))
    except Exception:
        return []
    if not isinstance(parsed, list):
        return []
    out: list[dict[str, Any]] = []
    for idx, item in enumerate(parsed):
        if not isinstance(item, dict):
            continue
        kind = str(item.get("kind") or "living").strip().lower()
        if int(floors) <= 1 and kind in ("stair", "stair_hall", "stairs"):
            continue
        rx = max(0.15, min(w_m - 0.8, float(item.get("x") or 0.2)))
        ry = max(0.15, min(l_m - 0.8, float(item.get("y") or 0.2)))
        rw = max(0.8, min(w_m - rx - 0.15, float(item.get("w") or 2.0)))
        rh = max(0.8, min(l_m - ry - 0.15, float(item.get("h") or 2.0)))
        out.append({
            "id": str(item.get("id") or f"SP-F1-FP{idx + 1}"),
            "name": str(item.get("name") or f"Phòng {idx + 1}"),
            "kind": kind,
            "x": round(rx, 2),
            "y": round(ry, 2),
            "w": round(rw, 2),
            "h": round(rh, 2),
        })
    return out


def extract_spatial_layout_contract(
    reference_images: list[dict[str, Any]],
    site_width_m: float,
    site_length_m: float,
    *,
    floors: int = 1,
    out_path: str | None = None,
    timeout_s: int = 120,
) -> dict[str, Any]:
    """Jointly extract rooms, normalized proportions, 4-wall openings, room fixtures, and camera matches across all reference photos."""
    valid_refs: list[dict[str, str]] = []
    add_dirs: list[str] = []
    for item in reference_images or []:
        if not isinstance(item, dict) or not item.get("path"):
            continue
        lp = os.path.abspath(str(item["path"]))
        if os.path.isfile(lp):
            add_dirs.append(os.path.dirname(lp))
            valid_refs.append({"role": str(item.get("role") or "reference"), "path": lp})

    if not valid_refs:
        return {}

    from .. import model_registry
    from . import gauntlet_visual_pilot

    crit_prov, crit_mid = model_registry.resolve_sovereign_model(None, role="critic")
    w_m = max(3.5, float(site_width_m))
    l_m = max(4.0, float(site_length_m))
    ref_lines = "\n".join(f"- [{r['role'].upper()}]: `{r['path']}`" for r in valid_refs)
    prompt = (
        "Inspect ALL reference photos carefully using `read_file`:\n"
        f"{ref_lines}\n\n"
        f"Coordinate convention on Ground Floor F1 ({w_m:.2f}m X: 0=LEFT .. {w_m:.2f}=RIGHT; "
        f"{l_m:.2f}m Y: 0=REAR/back .. {l_m:.2f}=FRONT/street; normalized x_norm/y_norm/w_norm/h_norm in 0.0..1.0):\n"
        + ("Do NOT invent stairs/stair_hall (1-story building).\n" if int(floors) <= 1 else "")
        + "Extract a SINGLE unified JSON object (`spatial_layout_contract`) grounding BOTH 2D CAD/OpenBIM and 3D Blender:\n"
        "1. `rooms`: EVERY distinct functional zone visible across exterior + interior + cutaway refs (porch, living+kitchen, wc/bathroom, walk-in closet, bedroom, etc.) with BOTH exact normalized proportions (`x_norm`, `y_norm`, `w_norm`, `h_norm`, `area_ratio`) AND metric `x, y, w, h` in meters.\n"
        "2. `wall_openings`: COMPLETE 4-WALL INVENTORY covering `front`, `left`, `rear`, `right`, AND `interior_partition`. Explicitly distinguish FLOOR-LEVEL WALKTHROUGH EXTERIOR DOORS (`is_walkthrough_door: true, sill_m: 0.0`, e.g., left exterior 2-leaf oak French glass door, rear solid oak door, right sliding glass door to side deck) from raised WINDOWS (`is_walkthrough_door: false, sill_m >= 0.45`). Never miss any exterior side/rear walkthrough door!\n"
        "3. `room_fixtures`: COMPLETE ROOM-BY-ROOM FIXTURE & FURNITURE INVENTORY (`sanitary`, `kitchen`, `seating`, `storage`, `sleeping`, `dining`) with `room_id`, `name`, `category`, `x_norm`, `y_norm`, `w_norm`, `d_norm`, `orientation` (`along_x` or `along_z`), `facing`, `must_be_visible_in_cutaway: true`, and detailed placement notes. MUST include all bathroom fixtures (clear glass shower enclosure, vanity+basin+mirror, toilet/WC), walk-in closet racks+garments+bench, bedroom bed+curtains, kitchen island+stools+sink+rear cabinets+cooktop+hood+study desk, living sofa+TV+coffee table+dining.\n"
        "4. `camera_matches`: best camera parameters matching interior & isometric cutaway photos.\n\n"
        "Schema (return ONLY raw JSON, no markdown fences):\n"
        "{\n"
        '  "rooms": [{"id": "SP-F1-...", "name": "...", "kind": "porch|living|kitchen|bedroom|wc|closet|dining", "x_norm": 0.03, "y_norm": 0.03, "w_norm": 0.58, "h_norm": 0.76, "area_ratio": 0.44, "x": 0.2, "y": 0.2, "w": 4.7, "h": 6.1}],\n'
        '  "wall_openings": [{"wall": "front|left|rear|right|interior_partition", "kind": "exterior_french_door|exterior_sliding_door|exterior_solid_door|arch_door|arch_window|window|interior_door|cased_opening", "is_walkthrough_door": true, "sill_m": 0.0, "width_m": 1.6, "height_m": 2.35, "u0_norm": 0.12, "u1_norm": 0.34, "leaf_count": 2, "room": "...", "notes": "..."}],\n'
        '  "room_fixtures": [{"room_id": "SP-F1-...", "name": "...", "category": "sanitary|kitchen|seating|storage|sleeping|dining|decor", "x_norm": 0.45, "y_norm": 0.40, "w_norm": 0.28, "d_norm": 0.12, "orientation": "along_x|along_z", "facing": "N|S|E|W", "must_be_visible_in_cutaway": true, "details": "..."}],\n'
        '  "camera_matches": {"interior": {"view_dir": "...", "visible_foreground": "..."}, "plan_cutaway": {"azimuth": "front_left_3_4|front_right_3_4", "elevation_deg": 35, "cut_height_m": 2.25}}\n'
        "}"
    )
    ok, raw, _dt = gauntlet_visual_pilot._run_vlm_cli(
        prompt,
        provider=crit_prov,
        model=crit_mid,
        add_dirs=list(dict.fromkeys(add_dirs)),
        timeout_s=int(timeout_s),
    )
    parsed: dict[str, Any] = {}
    if ok and raw:
        m = re.search(r"\{[\s\S]*\}", raw)
        if m:
            try:
                cand = json.loads(m.group(0))
                if isinstance(cand, dict):
                    parsed = cand
            except Exception:
                parsed = {}

    if not parsed:
        return {}

    norm_rooms: list[dict[str, Any]] = []
    for idx, item in enumerate(parsed.get("rooms") or []):
        if not isinstance(item, dict):
            continue
        kind = str(item.get("kind") or "living").strip().lower()
        if int(floors) <= 1 and kind in ("stair", "stair_hall", "stairs"):
            continue
        raw_x = item.get("x")
        raw_y = item.get("y")
        raw_w = item.get("w")
        raw_h = item.get("h")
        xn = item.get("x_norm")
        yn = item.get("y_norm")
        wn = item.get("w_norm")
        hn = item.get("h_norm")
        rx = float(raw_x if raw_x is not None else (float(xn) * w_m if xn is not None else 0.2))
        ry = float(raw_y if raw_y is not None else (float(yn) * l_m if yn is not None else 0.2))
        rw = float(raw_w if raw_w is not None else (float(wn) * w_m if wn is not None else 2.0))
        rh = float(raw_h if raw_h is not None else (float(hn) * l_m if hn is not None else 2.0))
        rx = max(0.15, min(w_m - 0.8, rx))
        ry = max(0.15, min(l_m - 0.8, ry))
        rw = max(0.8, min(w_m - rx - 0.15, rw))
        rh = max(0.8, min(l_m - ry - 0.15, rh))
        x_norm = max(0.0, min(1.0, float(xn) if xn is not None else (rx / w_m)))
        y_norm = max(0.0, min(1.0, float(yn) if yn is not None else (ry / l_m)))
        w_norm = max(0.05, min(1.0, float(wn) if wn is not None else (rw / w_m)))
        h_norm = max(0.05, min(1.0, float(hn) if hn is not None else (rh / l_m)))
        norm_rooms.append({
            "id": str(item.get("id") or f"SP-F1-FP{idx + 1}"),
            "name": str(item.get("name") or f"Phòng {idx + 1}"),
            "kind": kind,
            "x": round(rx, 2),
            "y": round(ry, 2),
            "w": round(rw, 2),
            "h": round(rh, 2),
            "x_norm": round(x_norm, 3),
            "y_norm": round(y_norm, 3),
            "w_norm": round(w_norm, 3),
            "h_norm": round(h_norm, 3),
            "area_ratio": round(float(item.get("area_ratio") or (w_norm * h_norm)), 3),
        })

    norm_openings: list[dict[str, Any]] = []
    for item in parsed.get("wall_openings") or []:
        if not isinstance(item, dict):
            continue
        wall_k = str(item.get("wall") or "").strip().lower()
        okind = str(item.get("kind") or "window").strip().lower()
        is_door = bool(
            item.get("is_walkthrough_door")
            if item.get("is_walkthrough_door") is not None
            else ("door" in okind or float(item.get("sill_m") or 0.9) <= 0.12)
        )
        sill_m = 0.0 if is_door else max(0.35, float(item.get("sill_m") or 0.9))
        u0 = max(0.02, min(0.95, float(item.get("u0_norm") or 0.3)))
        u1 = max(u0 + 0.05, min(0.98, float(item.get("u1_norm") or min(0.98, u0 + 0.2))))
        norm_openings.append({
            "wall": wall_k or "front",
            "kind": okind,
            "is_walkthrough_door": is_door,
            "sill_m": round(sill_m, 2),
            "width_m": round(max(0.5, float(item.get("width_m") or (1.4 if is_door else 1.2))), 2),
            "height_m": round(max(0.5, float(item.get("height_m") or (2.35 if is_door else 1.4))), 2),
            "u0_norm": round(u0, 3),
            "u1_norm": round(u1, 3),
            "leaf_count": int(item.get("leaf_count") or (2 if "french" in okind or "sliding" in okind or "arch_door" in okind else 1)),
            "room": str(item.get("room") or ""),
            "notes": str(item.get("notes") or item.get("pos_hint") or ""),
        })

    raw_fx = parsed.get("room_fixtures") or parsed.get("furniture_anchors") or []
    norm_fx: list[dict[str, Any]] = [dict(x) for x in raw_fx if isinstance(x, dict)]
    norm_int_doors: list[dict[str, Any]] = [
        dict(d) for d in (parsed.get("interior_doors") or []) if isinstance(d, dict)
    ]
    contract = {
        "rooms": norm_rooms,
        "wall_openings": norm_openings,
        "interior_doors": norm_int_doors,
        "room_fixtures": norm_fx,
        "furniture_anchors": norm_fx,
        "camera_matches": dict(parsed.get("camera_matches") or {}),
    }
    try:
        contract["circulation_validation"] = validate_spatial_circulation_graph(
            contract, floors=int(floors), site_width_m=w_m, site_length_m=l_m
        )
    except Exception:
        pass
    try:
        rep_out = (
            os.path.join(os.path.dirname(os.path.abspath(out_path)), "reference_feasibility_report.json")
            if out_path
            else None
        )
        feas = None
        if rep_out and os.path.isfile(rep_out):
            try:
                with open(rep_out, encoding="utf-8") as rf:
                    cached_rep = json.load(rf)
                if isinstance(cached_rep, dict) and cached_rep.get("contradictions") is not None:
                    feas = cached_rep
            except Exception:
                feas = None
        if feas is None:
            feas = audit_reference_feasibility_and_contradictions(
                valid_refs,
                w_m,
                l_m,
                floors=int(floors),
                contract=contract,
                out_path=rep_out,
            )
        if feas:
            contract["feasibility_report"] = feas
    except Exception:
        pass
    if out_path and contract.get("rooms"):
        os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
        with open(out_path, "w", encoding="utf-8") as cf:
            json.dump(contract, cf, ensure_ascii=False, indent=2)
    return contract


_VALID_ROOM_KINDS = {
    "living", "kitchen", "dining", "living_kitchen", "kitchen_dining", "dining_shop",
    "bedroom", "bathroom", "wc", "closet", "hallway", "porch", "study", "utility",
    "balcony", "terrace", "courtyard", "garage",
}
_EXTERIOR_ZONE_KINDS = {"porch", "balcony", "terrace", "courtyard"}
_OPEN_PLAN_KINDS = {"living", "kitchen", "dining", "living_kitchen", "kitchen_dining", "dining_shop", "hallway", "stair_hall"}
_DEAD_BOX_WORDS = ("shaft", "void", "hollow", "unassigned", "empty", "chase", "duct", "dummy")


def _build_contract_hash(payload: dict[str, Any]) -> str:
    core = {
        "rooms": payload.get("rooms") or [],
        "wall_openings": payload.get("wall_openings") or [],
        "interior_doors": payload.get("interior_doors") or [],
        "stairs": payload.get("stairs") or [],
        "storeys": payload.get("storeys") or {},
    }
    return hashlib.sha256(
        json.dumps(core, sort_keys=True, ensure_ascii=False).encode("utf-8")
    ).hexdigest()[:16]


def build_spatial_layout_contract_from_spec(
    spec: dict[str, Any],
    *,
    out_path: str | None = None,
) -> dict[str, Any]:
    """Build a deterministic multi-storey `spatial_layout_contract` directly from OpenBIM `design_spec.json`."""
    site = spec.get("site") or {}
    w_mm = max(3500.0, float(site.get("width_mm") or 8000.0))
    d_mm = max(4000.0, float(site.get("depth_mm") or 8000.0))
    w_m = round(w_mm / 1000.0, 3)
    d_m = round(d_mm / 1000.0, 3)

    all_storeys = [s for s in (spec.get("storeys") or []) if isinstance(s, dict)]
    hab_storeys = [
        s for s in all_storeys
        if not s.get("is_roof") and str(s.get("id") or "").upper() != "ROOF"
    ]
    if not hab_storeys:
        hab_storeys = [{"id": "F1", "elevation_mm": 0, "height_mm": 3500}]
    floors = max(1, len(hab_storeys))

    slabs_by_sid: dict[str, dict[str, Any]] = {}
    for sl in (spec.get("slabs") or []):
        if isinstance(sl, dict) and sl.get("storey_id"):
            slabs_by_sid.setdefault(str(sl["storey_id"]), sl)

    f1_sid = str(hab_storeys[0].get("id") or "F1")
    f1_slab = slabs_by_sid.get(f1_sid)
    if f1_slab and isinstance(f1_slab.get("rect_mm"), (list, tuple)) and len(f1_slab["rect_mm"]) >= 4:
        fx0, fy0, fw, fd = [float(v) for v in f1_slab["rect_mm"][:4]]
        buildable_footprint_m = [round(fx0 / 1000.0, 3), round(fy0 / 1000.0, 3), round(fw / 1000.0, 3), round(fd / 1000.0, 3)]
    elif isinstance(site.get("buildable_polygon_mm"), list) and len(site["buildable_polygon_mm"]) >= 3:
        pts = site["buildable_polygon_mm"]
        xs = [float(p[0]) for p in pts]
        ys = [float(p[1]) for p in pts]
        buildable_footprint_m = [
            round(min(xs) / 1000.0, 3),
            round(min(ys) / 1000.0, 3),
            round((max(xs) - min(xs)) / 1000.0, 3),
            round((max(ys) - min(ys)) / 1000.0, 3),
        ]
    else:
        buildable_footprint_m = [0.0, 0.0, w_m, d_m]

    z_datums_m: dict[str, dict[str, Any]] = {}
    for st in all_storeys:
        sid = str(st.get("id") or "")
        if not sid:
            continue
        elev_m = round(float(st.get("elevation_mm") or 0.0) / 1000.0, 3)
        h_m = round(float(st.get("height_mm") or 3500.0) / 1000.0, 3)
        is_roof = bool(st.get("is_roof") or sid.upper() == "ROOF")
        z_datums_m[sid] = {
            "elevation_m": elev_m,
            "height_m": h_m,
            "top_m": round(elev_m + h_m, 3),
            "ortho_cut_y_m": round(elev_m + min(1.20, max(0.80, h_m * 0.45)), 3),
            "is_roof": is_roof,
        }

    def _rect_spec_to_contract(rect_mm: list[Any] | tuple[Any, ...]) -> dict[str, Any]:
        rx_mm, ry_spec_mm, rw_mm, rh_mm = [float(v) for v in rect_mm[:4]]
        rx = rx_mm / 1000.0
        rw = max(0.2, rw_mm / 1000.0)
        rh = max(0.2, rh_mm / 1000.0)
        ry = max(0.0, (d_mm - (ry_spec_mm + rh_mm)) / 1000.0)
        xn = max(0.0, min(1.0, rx / w_m))
        yn = max(0.0, min(1.0, ry / d_m))
        wn = max(0.02, min(1.0, rw / w_m))
        hn = max(0.02, min(1.0, rh / d_m))
        return {
            "x": round(rx, 3),
            "y": round(ry, 3),
            "w": round(rw, 3),
            "h": round(rh, 3),
            "x_norm": round(xn, 4),
            "y_norm": round(yn, 4),
            "w_norm": round(wn, 4),
            "h_norm": round(hn, 4),
            "area_ratio": round(wn * hn, 4),
            "area_m2": round(rw * rh, 2),
            "spec_rect_mm": [int(round(rx_mm)), int(round(ry_spec_mm)), int(round(rw_mm)), int(round(rh_mm))],
        }

    def _infer_wall_role(wall_doc: dict[str, Any]) -> str:
        wid_up = str(wall_doc.get("id") or "").upper()
        sx, sy = [float(v) for v in (wall_doc.get("start_mm") or [0, 0])[:2]]
        ex, ey = [float(v) for v in (wall_doc.get("end_mm") or [0, 0])[:2]]
        mx, my = 0.5 * (sx + ex), 0.5 * (sy + ey)
        if "FRONT" in wid_up or "LOGGIA" in wid_up:
            return "front"
        if "REAR" in wid_up or "BACK" in wid_up:
            return "rear"
        if "WEST" in wid_up or "LEFT" in wid_up:
            return "left"
        if "EAST" in wid_up or "RIGHT" in wid_up:
            return "right"
        if abs(ex - sx) <= 250.0:
            return "left" if mx <= w_mm * 0.5 else "right"
        return "front" if my <= d_mm * 0.5 else "rear"

    def _rooms_touching_wall(wall_doc: dict[str, Any], s_spaces: list[dict[str, Any]]) -> tuple[str, str]:
        sx, sy = [float(v) for v in (wall_doc.get("start_mm") or [0, 0])[:2]]
        ex, ey = [float(v) for v in (wall_doc.get("end_mm") or [0, 0])[:2]]
        is_vert = abs(ex - sx) <= 250.0
        w_coord = 0.5 * (sx + ex) if is_vert else 0.5 * (sy + ey)
        s_lo, s_hi = (min(sy, ey), max(sy, ey)) if is_vert else (min(sx, ex), max(sx, ex))
        left_cands: list[tuple[float, str]] = []
        right_cands: list[tuple[float, str]] = []
        for sp in s_spaces:
            rect = sp.get("rect_mm")
            if not rect or len(rect) < 4:
                continue
            rx, ry, rw, rh = [float(v) for v in rect[:4]]
            rx1, ry1 = rx + rw, ry + rh
            if is_vert:
                ov = min(s_hi, ry1) - max(s_lo, ry)
                if ov < 300.0:
                    continue
                if abs(rx1 - w_coord) <= 350.0:
                    left_cands.append((abs(rx1 - w_coord), str(sp.get("id") or "")))
                elif abs(rx - w_coord) <= 350.0:
                    right_cands.append((abs(rx - w_coord), str(sp.get("id") or "")))
            else:
                ov = min(s_hi, rx1) - max(s_lo, rx)
                if ov < 300.0:
                    continue
                if abs(ry1 - w_coord) <= 350.0:
                    left_cands.append((abs(ry1 - w_coord), str(sp.get("id") or "")))
                elif abs(ry - w_coord) <= 350.0:
                    right_cands.append((abs(ry - w_coord), str(sp.get("id") or "")))
        if left_cands and right_cands:
            left_cands.sort(key=lambda t: t[0])
            right_cands.sort(key=lambda t: t[0])
            if left_cands[0][1] != right_cands[0][1]:
                return left_cands[0][1], right_cands[0][1]
        return "", ""

    stairs_out: list[dict[str, Any]] = []
    for st in (spec.get("stairs") or []):
        if isinstance(st, dict) and isinstance(st.get("rect_mm"), (list, tuple)) and len(st["rect_mm"]) >= 4:
            geom = _rect_spec_to_contract(st["rect_mm"])
            stairs_out.append({
                "id": str(st.get("id") or f"STAIR-{len(stairs_out) + 1}"),
                "storey_id": str(st.get("storey_id") or "F1"),
                "rect_mm": geom["spec_rect_mm"],
                "x": geom["x"],
                "y": geom["y"],
                "w": geom["w"],
                "h": geom["h"],
                "x_norm": geom["x_norm"],
                "y_norm": geom["y_norm"],
                "w_norm": geom["w_norm"],
                "h_norm": geom["h_norm"],
            })

    mep_shafts_out: list[dict[str, Any]] = []
    for sh in (spec.get("mep_shafts") or []):
        if isinstance(sh, dict) and isinstance(sh.get("rect_mm"), (list, tuple)) and len(sh["rect_mm"]) >= 4:
            geom = _rect_spec_to_contract(sh["rect_mm"])
            mep_shafts_out.append({
                "id": str(sh.get("id") or f"SHAFT-{len(mep_shafts_out) + 1}"),
                "rect_mm": geom["spec_rect_mm"],
                "x": geom["x"],
                "y": geom["y"],
                "w": geom["w"],
                "h": geom["h"],
            })

    all_spaces = [sp for sp in (spec.get("spaces") or []) if isinstance(sp, dict)]
    all_walls = [w for w in (spec.get("walls") or []) if isinstance(w, dict)]
    all_openings = [o for o in (spec.get("openings") or []) if isinstance(o, dict)]
    all_fixtures = [f for f in (spec.get("fixtures") or []) if isinstance(f, dict)]

    storeys_map: dict[str, dict[str, Any]] = {}
    all_rooms_flat: list[dict[str, Any]] = []
    for st in hab_storeys:
        sid = str(st.get("id") or "F1")
        s_spaces = [sp for sp in all_spaces if str(sp.get("storey_id") or "F1") == sid and isinstance(sp.get("rect_mm"), (list, tuple)) and len(sp["rect_mm"]) >= 4]
        s_walls = [w for w in all_walls if str(w.get("storey_id") or "F1") == sid and w.get("start_mm") and w.get("end_mm")]
        wall_by_id = {str(w.get("id") or ""): w for w in s_walls if w.get("id")}
        s_ops = [o for o in all_openings if str(o.get("storey_id") or "F1") == sid]
        s_fxs = [f for f in all_fixtures if str(f.get("storey_id") or "F1") == sid]

        s_rooms: list[dict[str, Any]] = []
        for sp in s_spaces:
            geom = _rect_spec_to_contract(sp["rect_mm"])
            r_kind = str(sp.get("room_role") or sp.get("kind") or "living").strip().lower()
            rm_entry = {
                "id": str(sp.get("id") or f"SP-{sid}-{len(s_rooms) + 1}"),
                "storey_id": sid,
                "name": str(sp.get("name") or f"Phòng {len(s_rooms) + 1}"),
                "kind": r_kind,
                **geom,
            }
            s_rooms.append(rm_entry)
            all_rooms_flat.append(rm_entry)

        s_wall_openings: list[dict[str, Any]] = []
        s_int_doors: list[dict[str, Any]] = []
        for op in s_ops:
            hw_id = str(op.get("host_wall_id") or op.get("wall_id") or "")
            hw = wall_by_id.get(hw_id)
            okind = str(op.get("kind") or "window").strip().lower()
            is_ext = bool(hw.get("is_exterior")) if hw is not None else ("EXT" in hw_id.upper() or "FRONT" in hw_id.upper() or "REAR" in hw_id.upper() or "WEST" in hw_id.upper() or "EAST" in hw_id.upper() or "LOGGIA" in hw_id.upper())
            width_m = round(max(0.45, float(op.get("width_mm") or 900.0) / 1000.0), 3)
            height_m = round(max(0.35, float(op.get("height_mm") or (2200.0 if okind == "door" else 1400.0)) / 1000.0), 3)
            sill_raw = op.get("sill_mm") if op.get("sill_mm") is not None else op.get("sill_height_mm")
            sill_m = 0.0 if okind == "door" else round(max(0.0, float(sill_raw if sill_raw is not None else 900.0) / 1000.0), 3)
            off_mm = float(op.get("offset_mm") or 0.0)

            if is_ext and hw is not None:
                role = _infer_wall_role(hw)
                sx, sy = [float(v) for v in hw["start_mm"][:2]]
                ex, ey = [float(v) for v in hw["end_mm"][:2]]
                wlen_mm = max(1000.0, math.hypot(ex - sx, ey - sy))
                u_a = max(0.0, min(1.0, off_mm / wlen_mm))
                u_b = max(u_a + 0.02, min(1.0, (off_mm + float(op.get("width_mm") or 900.0)) / wlen_mm))
                # Flip vertical walls so u_norm=0 is REAR -> 1 is FRONT
                if role in ("left", "right") and ey > sy:
                    u_a, u_b = 1.0 - u_b, 1.0 - u_a
                elif role in ("front", "rear") and ex < sx:
                    u_a, u_b = 1.0 - u_b, 1.0 - u_a
                s_wall_openings.append({
                    "id": str(op.get("id") or f"OP-{sid}-{len(s_wall_openings) + 1}"),
                    "storey_id": sid,
                    "wall": role,
                    "host_wall_id": hw_id,
                    "kind": "exterior_door" if okind == "door" else "window",
                    "is_walkthrough_door": okind == "door",
                    "sill_m": sill_m,
                    "width_m": width_m,
                    "height_m": height_m,
                    "offset_mm": int(round(off_mm)),
                    "u0_norm": round(max(0.0, min(0.98, u_a)), 3),
                    "u1_norm": round(max(0.02, min(1.0, u_b)), 3),
                    "leaf_count": 2 if width_m >= 1.3 else 1,
                })
            elif okind == "door" and hw is not None:
                fr_id, tr_id = _rooms_touching_wall(hw, s_spaces)
                s_int_doors.append({
                    "id": str(op.get("id") or f"ID-{sid}-{len(s_int_doors) + 1}"),
                    "storey_id": sid,
                    "host_wall_id": hw_id,
                    "from_room": fr_id,
                    "to_room": tr_id,
                    "width_m": width_m,
                    "height_m": height_m,
                    "offset_mm": int(round(off_mm)),
                    "kind": "hinged_door",
                })

        s_fx_out: list[dict[str, Any]] = []
        for fx in s_fxs:
            pm = fx.get("pos_mm") or [0, 0, 0]
            sm = fx.get("size_mm") or [600, 600, 750]
            px_m = float(pm[0]) / 1000.0
            py_spec_m = float(pm[1]) / 1000.0
            yn = max(0.0, min(1.0, (d_m - py_spec_m) / d_m))
            xn = max(0.0, min(1.0, px_m / w_m))
            s_fx_out.append({
                "id": str(fx.get("id") or f"FX-{sid}-{len(s_fx_out) + 1}"),
                "storey_id": sid,
                "room_id": str(fx.get("space_id") or ""),
                "name": str(fx.get("subtype") or fx.get("name") or "fixture"),
                "category": str(fx.get("category") or fx.get("subtype") or "furniture"),
                "subtype": str(fx.get("subtype") or ""),
                "x_norm": round(xn, 4),
                "y_norm": round(yn, 4),
                "w_norm": round(max(0.02, (float(sm[0]) / 1000.0) / w_m), 4),
                "d_norm": round(max(0.02, (float(sm[1]) / 1000.0) / d_m), 4),
                "pos_mm": list(pm[:3]),
                "size_mm": list(sm[:3]),
                "rot_deg": float(fx.get("rot_deg") or 0.0),
            })

        sl = slabs_by_sid.get(sid)
        slab_rect_m = None
        void_rects_m: list[list[float]] = []
        if sl and isinstance(sl.get("rect_mm"), (list, tuple)) and len(sl["rect_mm"]) >= 4:
            slab_rect_m = [round(float(v) / 1000.0, 3) for v in sl["rect_mm"][:4]]
            for vr in (sl.get("void_rects_mm") or []):
                if isinstance(vr, (list, tuple)) and len(vr) >= 4:
                    void_rects_m.append([round(float(v) / 1000.0, 3) for v in vr[:4]])

        storeys_map[sid] = {
            "storey_id": sid,
            "elevation_m": (z_datums_m.get(sid) or {}).get("elevation_m", 0.0),
            "height_m": (z_datums_m.get(sid) or {}).get("height_m", 3.5),
            "slab_rect_m": slab_rect_m,
            "void_rects_m": void_rects_m,
            "rooms": s_rooms,
            "walls": [
                {
                    "id": str(w.get("id") or ""),
                    "storey_id": sid,
                    "is_exterior": bool(w.get("is_exterior")),
                    "start_mm": [int(round(float(w["start_mm"][0]))), int(round(float(w["start_mm"][1])))],
                    "end_mm": [int(round(float(w["end_mm"][0]))), int(round(float(w["end_mm"][1])))],
                    "thickness_mm": int(round(float(w.get("thickness_mm") or 110))),
                }
                for w in s_walls
            ],
            "wall_openings": s_wall_openings,
            "interior_doors": s_int_doors,
            "room_fixtures": s_fx_out,
        }

    f1_block = storeys_map.get(f1_sid) or next(iter(storeys_map.values()))
    contract: dict[str, Any] = {
        "schema_version": 2,
        "source": "openbim_spec_deterministic",
        "reconciled": True,
        "site_width_m": w_m,
        "site_depth_m": d_m,
        "floors": floors,
        "buildable_footprint_m": buildable_footprint_m,
        "z_datums_m": z_datums_m,
        "stairs": stairs_out,
        "mep_shafts": mep_shafts_out,
        "storeys": storeys_map,
        "rooms": list(f1_block["rooms"]),
        "all_rooms": all_rooms_flat,
        "wall_openings": list(f1_block["wall_openings"]),
        "interior_doors": list(f1_block["interior_doors"]),
        "room_fixtures": list(f1_block["room_fixtures"]),
        "furniture_anchors": list(f1_block["room_fixtures"]),
    }
    contract["contract_hash"] = _build_contract_hash(contract)
    contract["circulation_validation"] = validate_spatial_circulation_graph(
        contract, floors=floors, site_width_m=w_m, site_length_m=d_m
    )
    if out_path:
        os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
        with open(out_path, "w", encoding="utf-8") as cf:
            json.dump(contract, cf, ensure_ascii=False, indent=2)
    return contract


def ensure_spatial_layout_contract(
    project_dir: str,
    rev: str = "rev1",
    *,
    force_rebuild: bool = False,
) -> dict[str, Any]:
    """Ensure `inputs/spatial_layout_contract.json` exists and covers all habitable storeys (`F1..Fn`)."""
    pdir = os.path.abspath(project_dir)
    spec, spath = E.load_spec(pdir, rev)
    cpath = os.path.join(pdir, "inputs", "spatial_layout_contract.json")
    spec_contract = build_spatial_layout_contract_from_spec(spec)

    existing: dict[str, Any] | None = None
    if not force_rebuild and os.path.isfile(cpath):
        try:
            with open(cpath, encoding="utf-8") as cf:
                cand = json.load(cf)
            if isinstance(cand, dict) and cand.get("rooms"):
                existing = cand
        except Exception:
            existing = None

    if existing is None:
        os.makedirs(os.path.dirname(cpath), exist_ok=True)
        with open(cpath, "w", encoding="utf-8") as cf:
            json.dump(spec_contract, cf, ensure_ascii=False, indent=2)
        if not spec.get("spatial_layout_contract_synced") or spec.get("spatial_layout_contract_hash") != spec_contract["contract_hash"]:
            spec["spatial_layout_contract_synced"] = True
            spec["spatial_layout_contract_hash"] = spec_contract["contract_hash"]
            with open(spath, "w", encoding="utf-8") as sf:
                json.dump(spec, sf, ensure_ascii=False, indent=2)
        return spec_contract

    changed = False
    if existing.get("source") == "openbim_spec_deterministic":
        spec_room_ids = {
            sid: {str(r.get("id")) for r in (sb.get("rooms") or [])}
            for sid, sb in (spec_contract.get("storeys") or {}).items()
        }
        cur_storeys = existing.get("storeys") if isinstance(existing.get("storeys"), dict) else {}
        cur_room_ids = {
            sid: {str(r.get("id")) for r in (sb.get("rooms") or [])}
            for sid, sb in cur_storeys.items()
            if isinstance(sb, dict)
        }
        if cur_room_ids != spec_room_ids or not existing.get("z_datums_m"):
            existing = spec_contract
            changed = True
    else:
        # Preserve VLM / user-approved F1 contract while backfilling multi-storey metadata
        cur_storeys = dict(existing.get("storeys") or {}) if isinstance(existing.get("storeys"), dict) else {}
        spec_storeys = spec_contract.get("storeys") or {}
        if "F1" not in cur_storeys:
            f1_spec = spec_storeys.get("F1") or {}
            cur_storeys["F1"] = {
                "storey_id": "F1",
                "elevation_m": f1_spec.get("elevation_m", 0.0),
                "height_m": f1_spec.get("height_m", 3.5),
                "slab_rect_m": f1_spec.get("slab_rect_m"),
                "void_rects_m": f1_spec.get("void_rects_m") or [],
                "rooms": list(existing.get("rooms") or []),
                "walls": list(f1_spec.get("walls") or []),
                "wall_openings": list(existing.get("wall_openings") or []),
                "interior_doors": list(existing.get("interior_doors") or []),
                "room_fixtures": list(existing.get("room_fixtures") or existing.get("furniture_anchors") or []),
            }
            changed = True
        for sid, sblk in spec_storeys.items():
            if sid not in cur_storeys:
                cur_storeys[sid] = sblk
                changed = True
        existing["storeys"] = cur_storeys
        for k in ("schema_version", "site_width_m", "site_depth_m", "floors", "buildable_footprint_m", "z_datums_m", "stairs", "mep_shafts"):
            if k not in existing or not existing.get(k):
                existing[k] = spec_contract[k]
                changed = True
        all_flat = []
        for sid, sblk in cur_storeys.items():
            if isinstance(sblk, dict):
                for rm in (sblk.get("rooms") or []):
                    if isinstance(rm, dict):
                        all_flat.append({**rm, "storey_id": rm.get("storey_id") or sid})
        if all_flat and existing.get("all_rooms") != all_flat:
            existing["all_rooms"] = all_flat
            changed = True
        new_h = _build_contract_hash(existing)
        if existing.get("contract_hash") != new_h:
            existing["contract_hash"] = new_h
            changed = True

    if changed:
        os.makedirs(os.path.dirname(cpath), exist_ok=True)
        with open(cpath, "w", encoding="utf-8") as cf:
            json.dump(existing, cf, ensure_ascii=False, indent=2)

    # Stamp synced flag if all storey room IDs already match spec
    cur_storeys = existing.get("storeys") if isinstance(existing.get("storeys"), dict) else {}
    all_match = True
    for sid, sblk in cur_storeys.items():
        if not isinstance(sblk, dict):
            continue
        c_ids = {str(r.get("id") or "") for r in (sblk.get("rooms") or []) if r.get("id")}
        s_ids = {str(s.get("id") or "") for s in (spec.get("spaces") or []) if str(s.get("storey_id") or "F1") == sid and s.get("id")}
        if c_ids != s_ids:
            all_match = False
            break
    if all_match and not spec.get("spatial_layout_contract_synced"):
        spec["spatial_layout_contract_synced"] = True
        spec["spatial_layout_contract_hash"] = existing.get("contract_hash") or _build_contract_hash(existing)
        with open(spath, "w", encoding="utf-8") as sf:
            json.dump(spec, sf, ensure_ascii=False, indent=2)

    return existing


def _validate_single_storey_graph(
    rooms: list[dict[str, Any]],
    openings: list[dict[str, Any]],
    int_doors: list[dict[str, Any]],
    fixtures: list[dict[str, Any]],
    *,
    floors: int = 1,
    w_m: float = 8.0,
    l_m: float = 8.0,
    is_deterministic_spec: bool = False,
    storey_label: str = "F1",
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], int, int]:
    errors: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []

    room_by_id: dict[str, dict[str, Any]] = {}
    room_kind_by_id: dict[str, str] = {}
    bath_ids: list[str] = []
    interior_ids: list[str] = []

    def _is_bath(rid: str, rkind: str, rname: str) -> bool:
        txt = f"{rid} {rkind} {rname}".lower()
        return rkind in ("bathroom", "wc") or any(k in txt for k in ("bath", "wc", "toilet", "tắm", "vệ sinh"))

    def _resolve_room_id(ref: str) -> str:
        s = str(ref or "").strip()
        if s in room_by_id:
            return s
        low = s.lower()
        for rid, rm in room_by_id.items():
            if low == rid.lower() or (low and low in str(rm.get("name") or "").lower()):
                return rid
        return s

    for rm in rooms:
        rid = str(rm.get("id") or "").strip()
        rname = str(rm.get("name") or "")
        rkind = str(rm.get("kind") or "").strip().lower()
        if not rid:
            continue
        room_by_id[rid] = rm
        room_kind_by_id[rid] = rkind
        if int(floors) <= 1 and rkind in ("stair", "stair_hall", "stairs"):
            errors.append({"code": "invalid_stairs_error", "storey": storey_label, "room": rid, "message": f"1-story building must not contain stair room `{rid}`."})
        low_txt = f"{rid} {rkind} {rname}".lower()
        if any(bad in low_txt for bad in _DEAD_BOX_WORDS) or (rkind and rkind not in _VALID_ROOM_KINDS and rkind not in ("stair", "stair_hall", "stairs")):
            errors.append({"code": "dead_box_error", "storey": storey_label, "room": rid, "message": f"Invalid/hollow dead box room `{rid}` (`{rkind}` / `{rname}`)." })
        rw = float(rm.get("w") or (float(rm.get("w_norm") or 0.0) * w_m))
        rh = float(rm.get("h") or (float(rm.get("h_norm") or 0.0) * l_m))
        area = rw * rh
        min_area = 1.0 if rkind in _EXTERIOR_ZONE_KINDS else 1.2
        if area < min_area:
            errors.append({"code": "dead_box_error", "storey": storey_label, "room": rid, "message": f"Room `{rid}` area {area:.2f}m² < {min_area:.1f}m²."})
        if rkind not in _EXTERIOR_ZONE_KINDS:
            interior_ids.append(rid)
        if _is_bath(rid, rkind, rname):
            bath_ids.append(rid)

    if int(floors) <= 1:
        for fx in fixtures:
            fcat = str(fx.get("category") or "").lower()
            ftxt = f"{fx.get('name','')} {fx.get('details','')}".lower()
            if "stair" in fcat or "stair" in ftxt or "cầu thang" in ftxt:
                errors.append({"code": "invalid_stairs_error", "storey": storey_label, "fixture": fx.get("name"), "message": f"1-story fixture `{fx.get('name')}` contains stairs."})

    # Rule 2: Bathroom single-door privacy + hard ban on exterior bathroom walkthrough doors / low windows
    for bid in bath_ids:
        touching: list[dict[str, Any]] = []
        for d in int_doors:
            fr = _resolve_room_id(str(d.get("from_room") or ""))
            tr = _resolve_room_id(str(d.get("to_room") or ""))
            if bid in (fr, tr):
                touching.append(d)
        if not is_deterministic_spec or touching:
            if len(touching) != 1:
                errors.append({
                    "code": "bathroom_access_error",
                    "storey": storey_label,
                    "room": bid,
                    "door_count": len(touching),
                    "message": f"Bathroom `{bid}` must have EXACTLY 1 interior door, found {len(touching)}.",
                })
            else:
                d0 = touching[0]
                fr = _resolve_room_id(str(d0.get("from_room") or ""))
                tr = _resolve_room_id(str(d0.get("to_room") or ""))
                other = tr if fr == bid else fr
                okind = room_kind_by_id.get(other, "")
                dw = float(d0.get("width_m") or 0.8)
                if not (0.65 <= dw <= 0.95):
                    errors.append({"code": "bathroom_access_error", "storey": storey_label, "room": bid, "message": f"Bathroom door width {dw:.2f}m outside [0.65, 0.95]m."})
                if okind in ("closet", "porch", "balcony", "terrace", "") or other not in room_by_id:
                    errors.append({
                        "code": "bathroom_access_error",
                        "storey": storey_label,
                        "room": bid,
                        "connected_to": other,
                        "message": f"Bathroom `{bid}` door must open directly from dining/living/kitchen/hallway (or bedroom), not `{other}` (`{okind}`).",
                    })

    for op in openings:
        wk = str(op.get("wall") or "").strip().lower()
        if wk in ("interior", "interior_partition"):
            continue
        op_rid = _resolve_room_id(str(op.get("room") or ""))
        u0 = float(op.get("u0_norm") or 0.0)
        u1 = float(op.get("u1_norm") or 0.0)
        um = 0.5 * (u0 + u1)
        hits_bath = op_rid in bath_ids
        if not hits_bath:
            for bid in bath_ids:
                bm = room_by_id[bid]
                bx0, by0 = float(bm.get("x_norm") or 0.0), float(bm.get("y_norm") or 0.0)
                bx1, by1 = bx0 + float(bm.get("w_norm") or 0.0), by0 + float(bm.get("h_norm") or 0.0)
                if wk == "front" and by1 >= 0.85 and bx0 - 0.02 <= um <= bx1 + 0.02:
                    hits_bath = True
                elif wk == "rear" and by0 <= 0.12 and bx0 - 0.02 <= um <= bx1 + 0.02:
                    hits_bath = True
                elif wk == "left" and bx0 <= 0.12 and by0 - 0.02 <= um <= by1 + 0.02:
                    hits_bath = True
                elif wk == "right" and bx1 >= 0.88 and by0 - 0.02 <= um <= by1 + 0.02:
                    hits_bath = True
        if hits_bath:
            is_door = bool(op.get("is_walkthrough_door"))
            sill = float(op.get("sill_m") if op.get("sill_m") is not None else 0.0)
            oh = float(op.get("height_m") or 0.0)
            if is_door or sill < 1.50 or oh > 0.70:
                errors.append({
                    "code": "bathroom_exterior_door_error",
                    "storey": storey_label,
                    "wall": wk,
                    "room": op_rid or "bathroom",
                    "message": f"Bathroom on `{wk}` wall must ONLY have a high frosted clerestory window (sill>=1.55m, h<=0.65m, is_walkthrough_door=false); got is_door={is_door}, sill={sill}m, h={oh}m.",
                })

    # Rule 3: Connected circulation graph (BFS from exterior entry)
    if not is_deterministic_spec:
        adj: dict[str, set[str]] = {rid: set() for rid in interior_ids}
        for d in int_doors:
            fr = _resolve_room_id(str(d.get("from_room") or ""))
            tr = _resolve_room_id(str(d.get("to_room") or ""))
            if fr in adj and tr in adj and fr != tr:
                adj[fr].add(tr)
                adj[tr].add(fr)
        open_ids = [rid for rid in interior_ids if room_kind_by_id.get(rid) in _OPEN_PLAN_KINDS]
        for i in range(len(open_ids)):
            for j in range(i + 1, len(open_ids)):
                a, b = room_by_id[open_ids[i]], room_by_id[open_ids[j]]
                ax0, ay0 = float(a.get("x_norm") or 0), float(a.get("y_norm") or 0)
                ax1, ay1 = ax0 + float(a.get("w_norm") or 0), ay0 + float(a.get("h_norm") or 0)
                bx0, by0 = float(b.get("x_norm") or 0), float(b.get("y_norm") or 0)
                bx1, by1 = bx0 + float(b.get("w_norm") or 0), by0 + float(b.get("h_norm") or 0)
                if min(ax1, bx1) >= max(ax0, bx0) - 0.06 and min(ay1, by1) >= max(ay0, by0) - 0.06:
                    adj[open_ids[i]].add(open_ids[j])
                    adj[open_ids[j]].add(open_ids[i])

        seeds: list[str] = []
        for op in openings:
            if op.get("is_walkthrough_door") and str(op.get("wall") or "").lower() in ("front", "left", "rear", "right"):
                rr = _resolve_room_id(str(op.get("room") or ""))
                if rr in adj and rr not in seeds:
                    seeds.append(rr)
        if not seeds and open_ids:
            seeds = [open_ids[0]]
        elif not seeds and interior_ids:
            seeds = [interior_ids[0]]

        seen: set[str] = set()
        queue = list(seeds)
        while queue:
            cur = queue.pop(0)
            if cur in seen:
                continue
            seen.add(cur)
            for nxt in adj.get(cur, ()):
                if nxt not in seen:
                    queue.append(nxt)
        unreachable = [rid for rid in interior_ids if rid not in seen]
        if unreachable:
            errors.append({
                "code": "disconnected_room_error",
                "storey": storey_label,
                "unreachable": unreachable,
                "message": f"Rooms unreachable via `interior_doors` circulation graph: {unreachable}.",
            })

        # Rule 4: No partition wall bisecting an exterior opening
        for op in openings:
            wk = str(op.get("wall") or "").strip().lower()
            if wk not in ("front", "rear", "left", "right"):
                continue
            u0 = float(op.get("u0_norm") or 0.0)
            u1 = float(op.get("u1_norm") or 0.0)
            if u1 - u0 < 0.08:
                continue
            for rid in interior_ids:
                rm = room_by_id[rid]
                x0, y0 = float(rm.get("x_norm") or 0.0), float(rm.get("y_norm") or 0.0)
                x1, y1 = x0 + float(rm.get("w_norm") or 0.0), y0 + float(rm.get("h_norm") or 0.0)
                candidates: list[float] = []
                if wk == "front" and y1 >= 0.85:
                    candidates = [x0, x1]
                elif wk == "rear" and y0 <= 0.12:
                    candidates = [x0, x1]
                elif wk == "left" and x0 <= 0.12:
                    candidates = [y0, y1]
                elif wk == "right" and x1 >= 0.88:
                    candidates = [y0, y1]
                for cpos in candidates:
                    if (u0 + 0.035) < cpos < (u1 - 0.035):
                        errors.append({
                            "code": "wall_bisects_opening_error",
                            "storey": storey_label,
                            "wall": wk,
                            "room": rid,
                            "cut_norm": round(cpos, 3),
                            "opening_span": [round(u0, 3), round(u1, 3)],
                            "message": f"Partition edge of `{rid}` at {cpos:.3f} bisects exterior `{wk}` opening [{u0:.3f}, {u1:.3f}].",
                        })

    return errors, warnings, len(interior_ids), len(int_doors)


def validate_spatial_circulation_graph(
    contract: dict[str, Any] | None,
    *,
    floors: int = 1,
    site_width_m: float = 8.0,
    site_length_m: float = 8.0,
) -> dict[str, Any]:
    """Deterministically validate room functions, single-door bathroom access, zero exterior bathroom doors, BFS connectivity, and multi-storey stair alignment."""
    if not isinstance(contract, dict):
        return {"ok": False, "errors": [{"code": "dead_box_error", "message": "Empty spatial_layout_contract"}], "warnings": [], "summary": "Empty contract"}

    w_m = max(3.0, float(site_width_m or 8.0))
    l_m = max(3.0, float(site_length_m or 8.0))
    is_det = str(contract.get("source") or "") == "openbim_spec_deterministic"
    storeys_map = contract.get("storeys") if isinstance(contract.get("storeys"), dict) else {}

    errors: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []
    total_int_rooms = 0
    total_int_doors = 0

    if storeys_map:
        for sid, sblk in storeys_map.items():
            if not isinstance(sblk, dict):
                continue
            s_rooms = [r for r in (sblk.get("rooms") or []) if isinstance(r, dict)]
            if not s_rooms:
                continue
            s_ops = [o for o in (sblk.get("wall_openings") or []) if isinstance(o, dict)]
            s_doors = [d for d in (sblk.get("interior_doors") or []) if isinstance(d, dict)]
            s_fx = [f for f in (sblk.get("room_fixtures") or []) if isinstance(f, dict)]
            e_s, w_s, n_ir, n_id = _validate_single_storey_graph(
                s_rooms,
                s_ops,
                s_doors,
                s_fx,
                floors=int(floors),
                w_m=w_m,
                l_m=l_m,
                is_deterministic_spec=is_det,
                storey_label=str(sid),
            )
            errors.extend(e_s)
            warnings.extend(w_s)
            total_int_rooms += n_ir
            total_int_doors += n_id
    else:
        rooms = [r for r in (contract.get("rooms") or []) if isinstance(r, dict)]
        openings = [o for o in (contract.get("wall_openings") or []) if isinstance(o, dict)]
        int_doors = [d for d in (contract.get("interior_doors") or []) if isinstance(d, dict)]
        fixtures = [f for f in (contract.get("room_fixtures") or contract.get("furniture_anchors") or []) if isinstance(f, dict)]
        e_s, w_s, total_int_rooms, total_int_doors = _validate_single_storey_graph(
            rooms,
            openings,
            int_doors,
            fixtures,
            floors=int(floors),
            w_m=w_m,
            l_m=l_m,
            is_deterministic_spec=is_det,
            storey_label="F1",
        )
        errors.extend(e_s)
        warnings.extend(w_s)

    # Multi-storey stair & F2 slab void vertical alignment
    stairs = [st for st in (contract.get("stairs") or []) if isinstance(st, dict)]
    if int(floors) > 1 and stairs:
        for st in stairs:
            rmm = st.get("rect_mm")
            if rmm and len(rmm) >= 4:
                sx0, sy0 = float(rmm[0]) / 1000.0, float(rmm[1]) / 1000.0
                sx1, sy1 = sx0 + float(rmm[2]) / 1000.0, sy0 + float(rmm[3]) / 1000.0
                if sx0 < -0.05 or sy0 < -0.05 or sx1 > w_m + 0.05 or sy1 > l_m + 0.05:
                    errors.append({
                        "code": "stair_out_of_bounds_error",
                        "stair": st.get("id"),
                        "message": f"Stair `{st.get('id')}` [{sx0:.2f},{sy0:.2f},{sx1:.2f},{sy1:.2f}] extends outside site {w_m:.2f}x{l_m:.2f}m.",
                    })
                f2_voids = ((storeys_map.get("F2") or {}).get("void_rects_m") or []) if storeys_map else []
                if f2_voids:
                    best_iou = 0.0
                    s_area = max(0.01, (sx1 - sx0) * (sy1 - sy0))
                    for vr in f2_voids:
                        if len(vr) < 4:
                            continue
                        vx0, vy0 = float(vr[0]), float(vr[1])
                        vx1, vy1 = vx0 + float(vr[2]), vy0 + float(vr[3])
                        ix = max(0.0, min(sx1, vx1) - max(sx0, vx0))
                        iy = max(0.0, min(sy1, vy1) - max(sy0, vy0))
                        inter = ix * iy
                        union = s_area + max(0.01, (vx1 - vx0) * (vy1 - vy0)) - inter
                        best_iou = max(best_iou, inter / max(0.01, union))
                    if best_iou < 0.70:
                        errors.append({
                            "code": "stair_void_mismatch_error",
                            "stair": st.get("id"),
                            "iou": round(best_iou, 3),
                            "message": f"F2 slab stair void IoU={best_iou:.2f} < 0.70 with F1 stair `{st.get('id')}`.",
                        })

    summary = f"OK ({total_int_rooms} interior rooms, {total_int_doors} interior doors)" if not errors else "; ".join(e["message"] for e in errors[:4])
    return {"ok": len(errors) == 0, "errors": errors, "warnings": warnings, "summary": summary}


def reconcile_spatial_layout_contract(
    project_dir: str,
    rev: str,
    contract: dict[str, Any] | None,
    feasibility_report: dict[str, Any] | None,
    feasibility_decision: dict[str, Any] | None,
    user_photos: list[dict[str, Any]] | None,
    *,
    site_width_m: float = 8.0,
    site_length_m: float = 8.0,
    floors: int = 1,
    timeout_s: int = 180,
) -> dict[str, Any]:
    """Rewrite `spatial_layout_contract.json` deterministically via Sovereign Planner until circulation & privacy graph passes with 0 errors."""
    w_m = max(3.5, float(site_width_m or 8.0))
    l_m = max(4.0, float(site_length_m or 8.0))
    cur = dict(contract or {})
    cur_val = validate_spatial_circulation_graph(cur, floors=int(floors), site_width_m=w_m, site_length_m=l_m)
    has_conflicts = bool(isinstance(feasibility_report, dict) and feasibility_report.get("has_conflicts"))
    approved_harm = bool(isinstance(feasibility_decision, dict) and feasibility_decision.get("approved"))

    # Skip rewriting only when BOTH graph is valid AND no unresolved conflicts require reconciliation
    if cur_val.get("ok") and not (has_conflicts and approved_harm and not cur.get("reconciled")):
        cur["circulation_validation"] = cur_val
        return cur

    from .. import model_registry
    from . import gauntlet_visual_pilot

    orch_prov, orch_mid = model_registry.resolve_sovereign_model("auto", role="orchestrator")
    valid_refs = []
    add_dirs = [os.path.abspath(project_dir)]
    for item in user_photos or []:
        if isinstance(item, dict) and item.get("path"):
            lp = os.path.abspath(str(item["path"]))
            if os.path.isfile(lp):
                add_dirs.append(os.path.dirname(lp))
                valid_refs.append({"role": str(item.get("role") or "reference"), "path": lp})

    ref_lines = "\n".join(f"- [{r['role'].upper()}]: `{r['path']}`" for r in valid_refs)
    feas_json = json.dumps(feasibility_report or {}, ensure_ascii=False, indent=2)
    dec_json = json.dumps(feasibility_decision or {}, ensure_ascii=False)
    cur_contract_path = os.path.join(os.path.abspath(project_dir), "inputs", "spatial_layout_contract.json")

    last_errors = cur_val.get("errors") or []
    best_contract = cur
    for attempt in range(1, 3):
        err_feedback = json.dumps(last_errors, ensure_ascii=False, indent=2) if last_errors else "[]"
        cur_snippet = json.dumps({
            "rooms": cur.get("rooms") or [],
            "wall_openings": cur.get("wall_openings") or [],
            "interior_doors": cur.get("interior_doors") or [],
            "room_fixtures": cur.get("room_fixtures") or [],
        }, ensure_ascii=False)
        prompt = (
            f"You are the Lead Architectural BIM Spatial Planner (Reconciliation Attempt {attempt}/2).\n"
            f"Envelope: Ground Floor F1 `{w_m:.2f}m` (X: 0=LEFT..{w_m:.2f}=RIGHT) x `{l_m:.2f}m` (Y: 0=REAR..{l_m:.2f}=FRONT), floors={int(floors)}.\n"
            "Inspect reference photos (`EXTERIOR` + `INTERIOR` for facade/material/furniture vibe ONLY — note raw `FLOORPLAN_CUTAWAY` has serious topological & privacy contradictions!):\n"
            f"{ref_lines}\n\n"
            f"USER PRE-DESIGN DECISION: `{dec_json}`\n"
            f"DETECTED CONTRADICTIONS TO FIX CLEANLY:\n{feas_json}\n\n"
            f"CURRENT GRAPH VALIDATION ERRORS TO ELIMINATE (MUST BECOME ZERO ERRORS):\n{err_feedback}\n\n"
            f"CURRENT CONTRACT:\n{cur_snippet}\n\n"
            "HARD ARCHITECTURAL TOPOLOGY & GRAPH INVARIANTS (MANDATORY):\n"
            "1. **Zero dead / hollow wall boxes**: Delete all meaningless empty wall pockets/shafts along the rear or side walls so the rear wall is clean and flush with usable kitchen/bathroom space.\n"
            "2. **Match Exterior Front Facade WITHOUT Partition Conflicts**: Keep every front opening cleanly aligned inside its room! In particular, if the front-right exterior has a large arched glass opening, the room immediately behind it MUST be the bedroom/living space shown through the front glass (NEVER place a bathroom behind clear front glass, and NEVER let an interior wall bisect `[u0_norm, u1_norm]` of any exterior opening!).\n"
            "3. **Clean Private Full Bathroom with EXACTLY ONE Interior Door**: Place the private bathroom enclosed (`kind: 'wc'` or `'bathroom'`) sharing a wet wall with the kitchen. Include ALL 3 fixtures: WC/toilet, oak vanity + basin + mirror, and glass walk-in shower. It MUST have **EXACTLY ONE** interior hinged door (`0.75-0.85m`) connecting directly from the dining / open living-kitchen zone (`from_room` in living/kitchen/dining/hallway, `to_room` = bathroom) — **ZERO** extra doors from closet/utility! Its exterior wall may **ONLY** have a high frosted clerestory window (`is_walkthrough_door: false, sill_m >= 1.65, height_m <= 0.50`) — **NEVER** a floor-level exterior glass door or side wooden deck opening out of the bathroom!\n"
            "4. **Full BFS Circulation Connectivity & Explicit `interior_doors`**: Populate `interior_doors` (`[{id, from_room, to_room, wall, width_m, kind, hinge_note}]`) so every non-open-plan room (bedroom, bathroom, closet if any) is cleanly reachable from living/dining/kitchen without walking through another private room or hollow box. Also keep exterior walkthrough doors (`left` French door, `rear` solid oak door, `front` doors) accurate with `sill_m: 0.0`.\n"
            + ("5. **Zero stairs** in `rooms` or `room_fixtures` (`floors == 1`).\n" if int(floors) <= 1 else "")
            + "\nReturn ONLY ONE valid raw JSON object (`rooms`, `wall_openings`, `interior_doors`, `room_fixtures`, `camera_matches`, `reconciliation_notes`) with NO markdown fences."
        )
        ok, raw, _dt = gauntlet_visual_pilot._run_vlm_cli(
            prompt,
            provider=orch_prov,
            model=orch_mid,
            add_dirs=list(dict.fromkeys(add_dirs)),
            timeout_s=int(timeout_s),
        )
        parsed = None
        if ok and raw:
            m = re.search(r"\{[\s\S]*\}", raw)
            if m:
                try:
                    cand_p = json.loads(m.group(0))
                    if isinstance(cand_p, dict) and cand_p.get("rooms"):
                        parsed = cand_p
                except Exception:
                    parsed = None
        if not parsed:
            continue

        # Normalize metric & norm fields consistently
        norm_rooms: list[dict[str, Any]] = []
        for idx, rm in enumerate(parsed.get("rooms") or []):
            if not isinstance(rm, dict):
                continue
            rkind = str(rm.get("kind") or "living").strip().lower()
            if int(floors) <= 1 and rkind in ("stair", "stair_hall", "stairs"):
                continue
            rx = float(rm.get("x") if rm.get("x") is not None else float(rm.get("x_norm") or 0.0) * w_m)
            ry = float(rm.get("y") if rm.get("y") is not None else float(rm.get("y_norm") or 0.0) * l_m)
            rw = float(rm.get("w") if rm.get("w") is not None else float(rm.get("w_norm") or 0.25) * w_m)
            rh = float(rm.get("h") if rm.get("h") is not None else float(rm.get("h_norm") or 0.25) * l_m)
            xn = float(rm.get("x_norm") if rm.get("x_norm") is not None else rx / w_m)
            yn = float(rm.get("y_norm") if rm.get("y_norm") is not None else ry / l_m)
            wn = float(rm.get("w_norm") if rm.get("w_norm") is not None else rw / w_m)
            hn = float(rm.get("h_norm") if rm.get("h_norm") is not None else rh / l_m)
            norm_rooms.append({
                "id": str(rm.get("id") or f"SP-F1-{idx + 1}"),
                "name": str(rm.get("name") or f"Room {idx + 1}"),
                "kind": rkind,
                "x": round(rx, 2),
                "y": round(ry, 2),
                "w": round(rw, 2),
                "h": round(rh, 2),
                "x_norm": round(max(0.0, min(1.0, xn)), 3),
                "y_norm": round(max(0.0, min(1.0, yn)), 3),
                "w_norm": round(max(0.05, min(1.0, wn)), 3),
                "h_norm": round(max(0.05, min(1.0, hn)), 3),
                "area_ratio": round(float(rm.get("area_ratio") or (wn * hn)), 3),
            })

        norm_openings = []
        for op in parsed.get("wall_openings") or []:
            if not isinstance(op, dict):
                continue
            is_door = bool(op.get("is_walkthrough_door"))
            sill = 0.0 if is_door else max(0.35, float(op.get("sill_m") if op.get("sill_m") is not None else 0.9))
            u0 = max(0.02, min(0.95, float(op.get("u0_norm") or 0.3)))
            u1 = max(u0 + 0.04, min(0.98, float(op.get("u1_norm") or min(0.98, u0 + 0.18))))
            norm_openings.append({
                "wall": str(op.get("wall") or "front").strip().lower(),
                "kind": str(op.get("kind") or ("exterior_solid_door" if is_door else "window")).strip().lower(),
                "is_walkthrough_door": is_door,
                "sill_m": round(sill, 2),
                "width_m": round(max(0.45, float(op.get("width_m") or 1.2)), 2),
                "height_m": round(max(0.35, float(op.get("height_m") or (2.35 if is_door else 1.2))), 2),
                "u0_norm": round(u0, 3),
                "u1_norm": round(u1, 3),
                "leaf_count": int(op.get("leaf_count") or 1),
                "room": str(op.get("room") or ""),
                "notes": str(op.get("notes") or ""),
            })

        norm_fx = [dict(x) for x in (parsed.get("room_fixtures") or []) if isinstance(x, dict)]
        norm_id = [dict(x) for x in (parsed.get("interior_doors") or []) if isinstance(x, dict)]
        candidate = {
            "rooms": norm_rooms,
            "wall_openings": norm_openings,
            "interior_doors": norm_id,
            "room_fixtures": norm_fx,
            "furniture_anchors": norm_fx,
            "camera_matches": dict(parsed.get("camera_matches") or cur.get("camera_matches") or {}),
            "reconciled": True,
            "reconciliation_notes": str(parsed.get("reconciliation_notes") or ""),
        }
        if feasibility_report:
            candidate["feasibility_report"] = feasibility_report
        val = validate_spatial_circulation_graph(candidate, floors=int(floors), site_width_m=w_m, site_length_m=l_m)
        candidate["circulation_validation"] = val
        best_contract = candidate
        cur = candidate
        if val.get("ok"):
            break
        last_errors = val.get("errors") or []

    if cur_contract_path and best_contract.get("rooms"):
        os.makedirs(os.path.dirname(os.path.abspath(cur_contract_path)), exist_ok=True)
        with open(cur_contract_path, "w", encoding="utf-8") as cf:
            json.dump(best_contract, cf, ensure_ascii=False, indent=2)
    return best_contract


def audit_reference_feasibility_and_contradictions(
    reference_images: list[dict[str, Any]],
    site_width_m: float,
    site_length_m: float,
    *,
    floors: int = 1,
    contract: dict[str, Any] | None = None,
    out_path: str | None = None,
    timeout_s: int = 120,
) -> dict[str, Any]:
    """Audit user reference images for physical/privacy/cross-photo contradictions while preserving maximum user design intent."""
    valid_refs: list[dict[str, str]] = []
    add_dirs: list[str] = []
    for item in reference_images or []:
        if not isinstance(item, dict) or not item.get("path"):
            continue
        lp = os.path.abspath(str(item["path"]))
        if os.path.isfile(lp):
            add_dirs.append(os.path.dirname(lp))
            valid_refs.append({"role": str(item.get("role") or "reference"), "path": lp})

    if not valid_refs:
        return {}

    from .. import model_registry
    from . import gauntlet_visual_pilot

    crit_prov, crit_mid = model_registry.resolve_sovereign_model(None, role="critic")
    w_m = max(3.5, float(site_width_m))
    l_m = max(4.0, float(site_length_m))
    ref_lines = "\n".join(f"- [{r['role'].upper()}]: `{r['path']}`" for r in valid_refs)
    contract_hint = ""
    if isinstance(contract, dict) and contract.get("rooms"):
        contract_hint = "\nEXTRACTED CONTRACT SUMMARY:\n" + json.dumps(
            {
                "rooms": contract.get("rooms") or [],
                "wall_openings": contract.get("wall_openings") or [],
            },
            ensure_ascii=False,
        )[:2400]

    prompt = (
        "Inspect ALL user reference photos using `read_file`:\n"
        f"{ref_lines}\n"
        f"Requested envelope: {w_m:.2f}m x {l_m:.2f}m, {int(floors)} floor(s).\n"
        f"{contract_hint}\n\n"
        "Carefully detect any physical, buildability, privacy, missing-essential, or cross-photo contradictions in the user's input images:\n"
        "- `cross_photo_conflict`: e.g., front exterior shows bedroom through front-right arch, whereas cutaway puts bathroom/vanity behind that exact arch; OR interior photo puts kitchen on left wall while cutaway puts kitchen along rear wall; OR window/door counts differ.\n"
        "- `privacy_conflict`: e.g., full-height clear glass door/arch directly on street facade opening into bathroom/shower.\n"
        "- `missing_essential`: e.g., bathroom missing a toilet/WC; missing wardrobe doors/circulation; 2-story house missing staircase.\n"
        "- `ergonomic_scale` / `opening_collision`: e.g., cramped clearances, colliding swings, or rear window intersecting range hood.\n\n"
        "CRITICAL PRINCIPLE (Max User-Intent Preservation): Report ONLY genuine, clear issues and propose the MINIMAL buildable adjustment that preserves >= 85-95% of the user's original style, room count, massing, materials, and furniture wishes.\n"
        "Return ONLY ONE raw JSON object (no markdown fences) in Vietnamese (except `alternative_render_prompt` in English):\n"
        "{\n"
        '  "has_conflicts": true,\n'
        '  "user_intent_preserved_pct": 92,\n'
        '  "summary_vi": "<1-2 concise Vietnamese sentences explaining what contradicts and that >=90% of original design is preserved>",\n'
        '  "contradictions": [\n'
        '    {\n'
        '      "id": "C1",\n'
        '      "severity": "high|medium|low",\n'
        '      "category": "cross_photo_conflict|privacy_conflict|missing_essential|ergonomic_scale|opening_collision",\n'
        '      "title_vi": "<Short clear issue title in Vietnamese>",\n'
        '      "evidence_vi": "<Exact detail observed across photos>",\n'
        '      "preserved_intent_vi": "<What is strictly kept from user photos>",\n'
        '      "recommended_fix_vi": "<Minimal buildable fix keeping max user intent>"\n'
        '    }\n'
        '  ],\n'
        '  "alternative_render_prompt": "<Detailed English architectural visualization prompt for ONE harmonized buildable 3/4 cutaway perspective preserving >=90% of the user reference style/colors/layout while fixing all high-severity issues>"\n'
        "}"
    )

    ok, raw, _dt = gauntlet_visual_pilot._run_vlm_cli(
        prompt,
        provider=crit_prov,
        model=crit_mid,
        add_dirs=list(dict.fromkeys(add_dirs)),
        timeout_s=int(timeout_s),
    )
    parsed: dict[str, Any] = {}
    if ok and raw:
        m = re.search(r"\{[\s\S]*\}", raw)
        if m:
            try:
                cand = json.loads(m.group(0))
                if isinstance(cand, dict):
                    parsed = cand
            except Exception:
                parsed = {}

    if not parsed:
        return {}

    contradictions = [c for c in (parsed.get("contradictions") or []) if isinstance(c, dict)]
    pct_raw = parsed.get("user_intent_preserved_pct")
    pct = max(70, min(100, int(pct_raw))) if pct_raw is not None else 90
    report = {
        "has_conflicts": bool(parsed.get("has_conflicts", bool(contradictions))) and len(contradictions) > 0,
        "user_intent_preserved_pct": pct,
        "summary_vi": str(parsed.get("summary_vi") or "").strip(),
        "contradictions": contradictions[:6],
        "alternative_render_prompt": str(parsed.get("alternative_render_prompt") or "").strip(),
        "critic_model": f"{crit_prov}:{crit_mid}",
    }
    if out_path:
        os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
        with open(out_path, "w", encoding="utf-8") as rf:
            json.dump(report, rf, ensure_ascii=False, indent=2)
    return report


def generate_suggested_alternative_reference(
    project_dir: str,
    rev: str,
    feasibility_report: dict[str, Any],
    reference_images: list[dict[str, Any]] | None = None,
) -> str | None:
    """Generate a harmonized buildable suggestion image (`suggested_harmonized_alternative.png`) when input contradictions exist."""
    if not isinstance(feasibility_report, dict) or not feasibility_report.get("has_conflicts"):
        return None
    rdir = os.path.dirname(os.path.abspath(E.load_spec(project_dir, rev)[1]))
    sov_rdir = os.path.join(rdir, "sovereign_studio", "renders")
    os.makedirs(sov_rdir, exist_ok=True)
    out_png = os.path.join(sov_rdir, "suggested_harmonized_alternative.png")

    alt_prompt = str(feasibility_report.get("alternative_render_prompt") or "").strip()
    if alt_prompt:
        try:
            from . import gauntlet_backend
            from .. import model_registry

            _prov, agy_mid = model_registry.resolve_sovereign_model("auto", role="orchestrator")
            ref_paths = [
                os.path.abspath(str(it["path"]))
                for it in (reference_images or [])
                if isinstance(it, dict) and it.get("path") and os.path.isfile(str(it["path"]))
            ]
            add_dirs = list({os.path.dirname(p) for p in ref_paths} | {sov_rdir})
            ref_note = (
                "Keep visual consistency with these user references:\n" + "\n".join(f"- `{p}`" for p in ref_paths) + "\n"
                if ref_paths
                else ""
            )
            prompt = (
                "Use your `image-generator` subagent (Nano Banana) to generate 1 photorealistic 16:9 architectural cutaway / "
                "perspective image proposing a harmonized buildable alternative that keeps maximum user intent.\n"
                f"{ref_note}"
                f"Scene brief: {alt_prompt}\n"
                'Reply ONLY with one JSON object: {"suggested_alt":"/abs/path/to/image.png"}.'
            )
            ok_agy, out_agy = gauntlet_backend._run_agy_prompt(
                prompt, model=agy_mid, add_dirs=add_dirs, timeout_s=240
            )
            if ok_agy and out_agy:
                m_path = re.search(r'"suggested_alt"\s*:\s*"([^"]+\.(?:png|jpg|jpeg|webp))"', out_agy, flags=re.IGNORECASE)
                if not m_path:
                    m_path = re.search(r"(/[^\s\"'<>]+\.(?:png|jpg|jpeg|webp))", out_agy, flags=re.IGNORECASE)
                if m_path and os.path.isfile(m_path.group(1)):
                    gauntlet_backend._convert_to_png(m_path.group(1), out_png)
                    if os.path.isfile(out_png):
                        return out_png
        except Exception:
            pass

    # Fallback: compose an annotated harmonized comparison visual from reconciled Blender renders
    try:
        from PIL import Image, ImageDraw
        from . import sovereign_agent_studio as sas

        cut_p = os.path.join(sov_rdir, "08_floorplan_cutaway.png")
        ext_p = os.path.join(sov_rdir, "final_01_hero_front_192spp.png")
        if not os.path.isfile(ext_p):
            ext_p = os.path.join(sov_rdir, "01_hero_front.png")
        if os.path.isfile(cut_p) and os.path.isfile(ext_p):
            pct = feasibility_report.get("user_intent_preserved_pct", 90)
            frames = [
                ("Reconciled 3D Cutaway", f"Fixes Applied · Kept {pct}% User Intent", cut_p),
                ("Preserved Exterior", "Matching Style & Portico/Roof", ext_p),
            ]
            sas._compose_progression(
                frames,
                out_png,
                f"HARMONIZED BUILDABLE SUGGESTION (Preserved {pct}% User Request)",
            )
            if os.path.isfile(out_png):
                return out_png
    except Exception:
        pass
    return out_png if os.path.isfile(out_png) else None


def apply_extracted_floorplan_to_project(
    project_dir: str,
    rev: str,
    rooms: list[dict[str, Any]],
    *,
    site_width_m: float,
    site_length_m: float,
    floors: int = 1,
    wall_openings: list[dict[str, Any]] | None = None,
    interior_doors: list[dict[str, Any]] | None = None,
    freeze_architecture: bool = True,
) -> dict[str, Any]:
    """Synchronize 2D OpenBIM rooms, partition walls, doors, furniture, IFC4, and A3/DXF sheets from extracted floorplan rooms."""
    if not rooms:
        return {"ok": False, "error": "empty_rooms"}

    spec, spath = E.load_spec(project_dir, rev)
    sim = copy.deepcopy(spec)
    proj_id = str(sim.get("project_id") or "AA-PROJ")
    w_mm = int(round(max(3.5, float(site_width_m)) * 1000.0))
    d_mm = int(round(max(4.0, float(site_length_m)) * 1000.0))

    kind_map = {
        "porch": "terrace",
        "terrace": "terrace",
        "living": "living",
        "kitchen": "kitchen_dining",
        "kitchen_dining": "kitchen_dining",
        "dining": "dining_shop",
        "bedroom": "bedroom",
        "wc": "wc",
        "bathroom": "wc",
        "closet": "bedroom",
        "courtyard": "courtyard",
    }

    # Build normalized spaces on F1 (spec coordinates: y=0 FRONT -> y=d_mm REAR)
    other_spaces = [sp for sp in (sim.get("spaces") or []) if sp.get("storey_id") != "F1"]
    f1_spaces: list[dict[str, Any]] = []
    for idx, rm in enumerate(rooms):
        rid = str(rm.get("id") or f"SP-F1-RM{idx + 1}")
        rx_mm = max(100, min(w_mm - 800, int(round(float(rm.get("x") or 0.2) * 1000.0))))
        ry_top_mm = int(round(float(rm.get("y") or 0.2) * 1000.0))
        rw_mm = max(700, min(w_mm - rx_mm - 100, int(round(float(rm.get("w") or 2.0) * 1000.0))))
        rh_mm = max(700, int(round(float(rm.get("h") or 2.0) * 1000.0)))
        y_spec_mm = max(100, min(d_mm - rh_mm - 100, d_mm - ry_top_mm - rh_mm))
        k_in = str(rm.get("kind") or "living").lower()
        sp_kind = kind_map.get(k_in, "living")
        sp_entry = {
            "id": rid,
            "ifc_guid": deterministic_ifc_guid(proj_id, f"SPACE:{rid}"),
            "storey_id": "F1",
            "name": str(rm.get("name") or rid),
            "kind": sp_kind,
            "rect_mm": [rx_mm, y_spec_mm, rw_mm, rh_mm],
            "status": "USER_CONFIRMED",
        }
        if k_in == "closet":
            sp_entry["room_role"] = "closet"
        f1_spaces.append(sp_entry)

    sim["spaces"] = f1_spaces + other_spaces
    if int(floors) <= 1:
        sim["stairs"] = []

    # Relocate F1 wet shaft near/inside first synced WC space so MEP rough-in distance stays valid
    wc_spaces = [sp for sp in f1_spaces if sp.get("kind") == "wc"]
    if wc_spaces:
        wx, wy, ww, wh = wc_spaces[0]["rect_mm"]
        shaft_rect = [
            max(120, wx + 60),
            max(120, wy + max(60, wh - 340)),
            min(450, max(250, ww - 120)),
            min(300, max(200, wh - 120)),
        ]
        updated_shafts = []
        replaced_f1_shaft = False
        for sh in sim.get("mep_shafts") or []:
            sh_copy = copy.deepcopy(sh)
            if not replaced_f1_shaft:
                sh_copy["rect_mm"] = shaft_rect
                replaced_f1_shaft = True
            updated_shafts.append(sh_copy)
        if not updated_shafts:
            updated_shafts.append({
                "id": "SHAFT-WET-01",
                "rect_mm": shaft_rect,
                "status": "VERIFIED",
                "ifc_guid": deterministic_ifc_guid(proj_id, "SHAFT:SHAFT-WET-01"),
            })
        sim["mep_shafts"] = updated_shafts

    # Rebuild F1 interior partition walls from adjacent room boundaries (no overlapping segments)
    kept_walls = [w for w in (sim.get("walls") or []) if w.get("storey_id") != "F1" or w.get("is_exterior")]
    removed_wall_ids = {
        str(w.get("id") or "")
        for w in (sim.get("walls") or [])
        if w.get("storey_id") == "F1" and not w.get("is_exterior")
    }
    sim["openings"] = [
        op for op in (sim.get("openings") or []) if str(op.get("host_wall_id") or "") not in removed_wall_ids
    ]

    v_lines: list[tuple[int, int, int, str, str]] = []
    h_lines: list[tuple[int, int, int, str, str]] = []
    for i, a in enumerate(f1_spaces):
        ax, ay, aw, ad = a["rect_mm"]
        ax1, ay1 = ax + aw, ay + ad
        for j in range(i + 1, len(f1_spaces)):
            b = f1_spaces[j]
            bx, by, bw, bd = b["rect_mm"]
            bx1, by1 = bx + bw, by + bd
            if abs(ax1 - bx) <= 220 or abs(bx1 - ax) <= 220:
                vx = round(0.5 * (ax1 + bx)) if abs(ax1 - bx) <= 220 else round(0.5 * (bx1 + ax))
                oy0, oy1 = max(ay, by), min(ay1, by1)
                if oy1 - oy0 >= 600:
                    v_lines.append((vx, oy0, oy1, a["id"], b["id"]))
            if abs(ay1 - by) <= 220 or abs(by1 - ay) <= 220:
                hy = round(0.5 * (ay1 + by)) if abs(ay1 - by) <= 220 else round(0.5 * (by1 + ay))
                ox0, ox1 = max(ax, bx), min(ax1, bx1)
                if ox1 - ox0 >= 600:
                    h_lines.append((hy, ox0, ox1, a["id"], b["id"]))

    explicit_door_map: dict[frozenset[str], dict[str, Any]] = {}
    if isinstance(interior_doors, list) and interior_doors:
        for d_item in interior_doors:
            if not isinstance(d_item, dict):
                continue
            fr = str(d_item.get("from_room") or "").strip()
            tr = str(d_item.get("to_room") or "").strip()
            if fr and tr and fr != tr:
                explicit_door_map[frozenset({fr, tr})] = d_item

    wall_seq = 0
    door_seq = 0
    seen_seg: list[tuple[str, int, int, int]] = []
    for orient, segs in (("V", v_lines), ("H", h_lines)):
        for coord, s0, s1, ra, rb in segs:
            if any(o == orient and abs(c - coord) <= 180 and p0 <= s0 + 80 and p1 >= s1 - 80 for o, c, p0, p1 in seen_seg):
                continue
            wall_seq += 1
            seen_seg.append((orient, coord, s0, s1))
            wid = f"W-F1-INT-{wall_seq}"
            p_start = [coord, s0] if orient == "V" else [s0, coord]
            p_end = [coord, s1] if orient == "V" else [s1, coord]
            wlen = s1 - s0
            kept_walls.append({
                "id": wid,
                "ifc_guid": deterministic_ifc_guid(proj_id, f"WALL:{wid}"),
                "storey_id": "F1",
                "start_mm": p_start,
                "end_mm": p_end,
                "thickness_mm": 110,
                "is_exterior": False,
                "status": "USER_CONFIRMED",
            })
            kinds = {
                next((sp["kind"] for sp in f1_spaces if sp["id"] == ra), ""),
                next((sp["kind"] for sp in f1_spaces if sp["id"] == rb), ""),
            }
            if explicit_door_map:
                matched_door = explicit_door_map.get(frozenset({ra, rb}))
                if matched_door and wlen >= 950:
                    door_seq += 1
                    dw = max(750, min(wlen - 200, int(round(float(matched_door.get("width_m") or (0.8 if "wc" in kinds else 0.9)) * 1000.0))))
                    did = str(matched_door.get("id") or f"D-F1-INT-{door_seq}")
                    sim["openings"].append({
                        "id": did,
                        "ifc_guid": deterministic_ifc_guid(proj_id, f"OPEN:{did}"),
                        "storey_id": "F1",
                        "kind": "door",
                        "host_wall_id": wid,
                        "offset_mm": max(120, int((wlen - dw) * 0.5)),
                        "width_mm": dw,
                        "height_mm": 2200,
                        "sill_mm": 0,
                        "sku": "DOOR-WC-ALU-750x2100" if dw <= 820 or "wc" in kinds else "DOOR-WOOD-1PANEL-900x2200",
                        "status": "USER_CONFIRMED",
                    })
            elif "terrace" not in kinds and wlen >= 1200:
                door_seq += 1
                dw = 800 if "wc" in kinds else 900
                did = f"D-F1-INT-{door_seq}"
                sim["openings"].append({
                    "id": did,
                    "ifc_guid": deterministic_ifc_guid(proj_id, f"OPEN:{did}"),
                    "storey_id": "F1",
                    "kind": "door",
                    "host_wall_id": wid,
                    "offset_mm": max(150, int((wlen - dw) * 0.5)),
                    "width_mm": dw,
                    "height_mm": 2200,
                    "sill_mm": 0,
                    "sku": "DOOR-WC-ALU-750x2100" if "wc" in kinds else "DOOR-WOOD-1PANEL-900x2200",
                    "status": "USER_CONFIRMED",
                })

    sim["walls"] = kept_walls

    # Sync exterior 4-wall doors vs windows from contract `wall_openings` onto F1 exterior walls
    if wall_openings:
        ext_walls = [w for w in kept_walls if w.get("storey_id") == "F1" and w.get("is_exterior")]
        role_wall: dict[str, dict[str, Any]] = {}
        for w in ext_walls:
            sx, sy = w.get("start_mm") or [0, 0]
            ex, ey = w.get("end_mm") or [0, 0]
            wid_up = str(w.get("id") or "").upper()
            if "WEST" in wid_up or (abs(ex - sx) <= 250 and 0.5 * (sx + ex) <= w_mm * 0.4):
                role_wall["left"] = w
            elif "EAST" in wid_up or (abs(ex - sx) <= 250 and 0.5 * (sx + ex) >= w_mm * 0.6):
                role_wall["right"] = w
            elif "FRONT" in wid_up or (abs(ey - sy) <= 250 and 0.5 * (sy + ey) <= d_mm * 0.4):
                role_wall["front"] = w
            elif "REAR" in wid_up or "BACK" in wid_up or (abs(ey - sy) <= 250 and 0.5 * (sy + ey) >= d_mm * 0.6):
                role_wall["rear"] = w

        target_roles = {"left", "right", "rear", "front"}
        mapped_openings: list[dict[str, Any]] = []
        touched_wall_ids: set[str] = set()
        for idx_op, op in enumerate(wall_openings):
            if not isinstance(op, dict):
                continue
            wrole = str(op.get("wall") or "").strip().lower()
            if wrole in ("west",):
                wrole = "left"
            elif wrole in ("east",):
                wrole = "right"
            elif wrole in ("back",):
                wrole = "rear"
            if wrole not in target_roles or wrole not in role_wall:
                continue
            hw = role_wall[wrole]
            touched_wall_ids.add(str(hw["id"]))
            hsx, hsy = hw.get("start_mm") or [0, 0]
            hex_, hey = hw.get("end_mm") or [0, 0]
            wlen_mm = max(1200, int(round(math.hypot(hex_ - hsx, hey - hsy))))
            is_door = bool(
                op.get("is_walkthrough_door")
                if op.get("is_walkthrough_door") is not None
                else ("door" in str(op.get("kind") or "").lower() or float(op.get("sill_m") or 0.9) <= 0.12)
            )
            op_w_mm = max(600, min(wlen_mm - 400, int(round(float(op.get("width_m") or (1.5 if is_door else 1.2)) * 1000.0))))
            u_mid = 0.5 * (float(op.get("u0_norm") or 0.4) + float(op.get("u1_norm") or 0.6))
            # Contract vertical walls (left/right) parameterize u=0 at REAR -> u=1 at FRONT,
            # while OpenBIM spec vertical walls typically run y=0 (FRONT) -> y=D (REAR).
            if wrole in ("left", "right") and hey > hsy:
                u_eff = 1.0 - u_mid
            elif wrole in ("front", "rear") and hex_ < hsx:
                u_eff = 1.0 - u_mid
            else:
                u_eff = u_mid
            off_mm = max(250, min(wlen_mm - op_w_mm - 250, int(round(u_eff * wlen_mm - op_w_mm * 0.5))))
            # Avoid overlapping with another opening already mapped to the same wall
            overlap = any(
                m["host_wall_id"] == hw["id"]
                and not (off_mm + op_w_mm + 180 <= m["offset_mm"] or m["offset_mm"] + m["width_mm"] + 180 <= off_mm)
                for m in mapped_openings
            )
            if overlap:
                continue
            oid = f"{'D' if is_door else 'W'}-F1-SYNC-{idx_op + 1}"
            sill_mm = 0 if is_door else max(450, int(round(float(op.get("sill_m") or 0.9) * 1000.0)))
            min_h_mm = 450 if "clerestory" in str(op.get("kind") or "").lower() else 900
            h_mm = max(min_h_mm, min(2800, int(round(float(op.get("height_m") or (2.4 if is_door else 1.4)) * 1000.0))))
            mapped_openings.append({
                "id": oid,
                "ifc_guid": deterministic_ifc_guid(proj_id, f"OPEN:{oid}"),
                "storey_id": "F1",
                "host_wall_id": hw["id"],
                "kind": "door" if is_door else "window",
                "sku": (
                    "DOOR-SLIDE-TERRACE-2000x2400"
                    if is_door and op_w_mm >= 1300
                    else ("DOOR-REAR-ALU-900x2200" if is_door else "WIN-REAR-2PANEL-1800x1400")
                ),
                "offset_mm": off_mm,
                "width_mm": op_w_mm,
                "height_mm": h_mm,
                "sill_mm": 0 if is_door else sill_mm,
                "sill_height_mm": 0 if is_door else sill_mm,
                "status": "USER_CONFIRMED",
            })
        if mapped_openings:
            # Keep untouched exterior walls' openings + interior doors; replace openings only on synced exterior walls
            kept_ops = [
                op for op in (sim.get("openings") or [])
                if str(op.get("host_wall_id") or "") not in touched_wall_ids
            ]
            sim["openings"] = kept_ops + mapped_openings

    kept_fx = [fx for fx in (sim.get("fixtures") or []) if fx.get("storey_id") != "F1"]
    for sp in f1_spaces:
        if sp.get("kind") in ("terrace", "courtyard", "void") or sp.get("room_role") == "closet":
            continue
        placed = spatial_solver.solve_room_furniture_layout(sim, "F1", sp["id"])
        kept_fx.extend(placed.get("fixtures") or [])
    sim["fixtures"] = kept_fx

    contract_digest = hashlib.sha256(
        json.dumps(
            {
                "rooms": rooms,
                "wall_openings": wall_openings or [],
                "interior_doors": interior_doors or [],
            },
            sort_keys=True,
            ensure_ascii=False,
        ).encode("utf-8")
    ).hexdigest()[:16]
    sim["spatial_layout_contract_synced"] = True
    sim["spatial_layout_contract_hash"] = contract_digest

    sim = E.propagate_spec(sim)
    sim = aa_template_3d.refresh_spec_blueprint_3d(sim)
    with open(spath, "w", encoding="utf-8") as fh:
        json.dump(sim, fh, ensure_ascii=False, indent=2)

    if freeze_architecture:
        rdir = os.path.dirname(os.path.abspath(spath))
        try:
            from .ifc_builder import compile_ifc4
            build_dir = os.path.join(rdir, "build")
            os.makedirs(build_dir, exist_ok=True)
            compile_ifc4(sim, os.path.join(build_dir, "design.ifc"))
        except Exception:
            pass
        try:
            from . import aa_blueprint_drawings
            aa_blueprint_drawings.export_blueprint_technical_drawings(project_dir, rev)
        except Exception:
            pass
        try:
            from . import aa_glb_standalone
            aa_dir = os.path.join(rdir, "ai_architect")
            os.makedirs(aa_dir, exist_ok=True)
            aa_glb_standalone.export_spec_to_standalone_glb(sim, os.path.join(aa_dir, "building_standalone.glb"))
        except Exception:
            pass

    return {
        "ok": True,
        "spaces_count": len(f1_spaces),
        "walls_count": len([w for w in kept_walls if w.get("storey_id") == "F1" and not w.get("is_exterior")]),
        "openings_count": len(sim.get("openings") or []),
        "contract_hash": contract_digest,
    }


def sync_contract_to_openbim_spec(
    project_dir: str,
    rev: str = "rev1",
    *,
    contract_path: str | None = None,
    rebuild_bim: bool = True,
) -> dict[str, Any]:
    """Single Source of Truth: sync approved `spatial_layout_contract.json` into `design_spec.json`, IFC4, DXF, PDF A3 & BOQ."""
    pdir = os.path.abspath(project_dir)
    cpath = contract_path or os.path.join(pdir, "inputs", "spatial_layout_contract.json")
    if not os.path.isfile(cpath):
        return {"ok": False, "error": "missing_spatial_layout_contract"}
    with open(cpath, encoding="utf-8") as fh:
        contract = json.load(fh)
    if not isinstance(contract, dict) or not contract.get("rooms"):
        return {"ok": False, "error": "empty_spatial_layout_contract"}

    spec, spath = E.load_spec(pdir, rev)
    site = spec.get("site") or {}
    w_m = float(site.get("width_mm") or 8000.0) / 1000.0
    d_m = float(site.get("depth_mm") or 8000.0) / 1000.0
    non_roof_storeys = [
        s for s in (spec.get("storeys") or [])
        if not s.get("is_roof") and str(s.get("id") or "").upper() != "ROOF"
    ]
    floors = max(1, len(non_roof_storeys))

    if contract.get("source") == "openbim_spec_deterministic":
        spec_contract = build_spatial_layout_contract_from_spec(spec)
        spec_rids = {
            sid: {str(r.get("id")) for r in (sb.get("rooms") or [])}
            for sid, sb in (spec_contract.get("storeys") or {}).items()
        }
        cur_rids = {
            sid: {str(r.get("id")) for r in (sb.get("rooms") or [])}
            for sid, sb in (contract.get("storeys") or {}).items()
            if isinstance(sb, dict)
        }
        if cur_rids != spec_rids or not contract.get("z_datums_m"):
            contract = spec_contract
            with open(cpath, "w", encoding="utf-8") as fh:
                json.dump(contract, fh, ensure_ascii=False, indent=2)
        chash = contract.get("contract_hash") or _build_contract_hash(contract)
        spec["spatial_layout_contract_synced"] = True
        spec["spatial_layout_contract_hash"] = chash
        sim = E.propagate_spec(spec)
        sim = aa_template_3d.refresh_spec_blueprint_3d(sim)
        with open(spath, "w", encoding="utf-8") as fh:
            json.dump(sim, fh, ensure_ascii=False, indent=2)
        sync_res: dict[str, Any] = {
            "ok": True,
            "spaces_count": len(contract.get("all_rooms") or contract.get("rooms") or []),
            "walls_count": len([w for w in (sim.get("walls") or []) if not w.get("is_exterior")]),
            "openings_count": len(sim.get("openings") or []),
            "contract_hash": chash,
            "source": "openbim_spec_deterministic",
        }
    else:
        val = validate_spatial_circulation_graph(contract, floors=floors, site_width_m=w_m, site_length_m=d_m)
        if not val.get("ok"):
            contract = reconcile_spatial_layout_contract(
                pdir,
                rev,
                contract,
                None,
                None,
                None,
                site_width_m=w_m,
                site_length_m=d_m,
                floors=floors,
            )
            with open(cpath, "w", encoding="utf-8") as fh:
                json.dump(contract, fh, ensure_ascii=False, indent=2)

        sync_res = apply_extracted_floorplan_to_project(
            pdir,
            rev,
            list(contract.get("rooms") or []),
            site_width_m=w_m,
            site_length_m=d_m,
            floors=floors,
            wall_openings=contract.get("wall_openings"),
            interior_doors=contract.get("interior_doors"),
            freeze_architecture=not rebuild_bim,
        )
        if not sync_res.get("ok"):
            return sync_res
        ensure_spatial_layout_contract(pdir, rev)

    rebuilt_bim = False
    if rebuild_bim:
        E.build_full_bim_package(pdir, rev=rev)
        try:
            from . import aa_blueprint_drawings
            aa_blueprint_drawings.export_blueprint_technical_drawings(pdir, rev)
        except Exception:
            pass
        try:
            from . import aa_glb_standalone
            rdir = E.rev_dir(pdir, rev)
            aa_dir = os.path.join(rdir, "ai_architect")
            os.makedirs(aa_dir, exist_ok=True)
            spec_latest, _ = E.load_spec(pdir, rev)
            aa_glb_standalone.export_spec_to_standalone_glb(spec_latest, os.path.join(aa_dir, "building_standalone.glb"))
        except Exception:
            pass
        rebuilt_bim = True

    return {**sync_res, "rebuilt_bim": rebuilt_bim, "contract_path": cpath}

