"""Stage 01 Intake for AI Architect (Phương án B): generates `design_spec.json` (`CONCEPT_SEED`),
`cost/quick_estimate.json`, `cost/areas.json`, and layered `ai_architect/building_standalone.glb`.
"""
import base64
import io
import json
import os
import re
import shutil
import time
import unicodedata

from . import aa_glb_standalone
from . import engine as E
from .cost_vn import estimate_project_cost
from .nl_planner import compile_building_program_to_spec
from .qto_engine import compute_project_qto
from .spec_schema import propagate_spec


def _slugify(name: str) -> str:
    s = unicodedata.normalize("NFD", str(name or "ai-house")).replace("đ", "d").replace("Đ", "D")
    s = "".join(c for c in s if unicodedata.category(c) != "Mn").lower()
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")
    return (s[:48] or "ai-house")


def _extract_palette_from_ref_image(b64_data: str) -> dict | None:
    """Strictly local Pillow dominant-color extraction (Zero external upload)."""
    if not b64_data or not isinstance(b64_data, str):
        return None
    try:
        from PIL import Image
        raw = b64_data.split(",", 1)[-1]
        img = Image.open(io.BytesIO(base64.b64decode(raw))).convert("RGB")
        img.thumbnail((64, 64))
        px = list(img.getdata())
        if not px:
            return None
        # Compute bright wall-like average and darker accent average
        bright = [p for p in px if (p[0] + p[1] + p[2]) / 3.0 >= 140] or px
        dark = [p for p in px if (p[0] + p[1] + p[2]) / 3.0 < 120] or px
        w_rgb = tuple(int(sum(p[i] for p in bright) / len(bright)) for i in range(3))
        d_rgb = tuple(int(sum(p[i] for p in dark) / len(dark)) for i in range(3))
        return {
            "wall_hex": "#%02X%02X%02X" % w_rgb,
            "frame_hex": "#%02X%02X%02X" % d_rgb,
        }
    except Exception:
        return None


def _map_intake_params(payload: dict) -> dict:
    land_w = max(3.6, min(40.0, float(payload.get("landWidth") or 5.0)))
    land_l = max(10.0, min(45.0, float(payload.get("landLength") or 18.0)))
    floors = max(1, min(12, int(payload.get("floors") or 3)))
    bedrooms = max(1, min(12, int(payload.get("bedrooms") or 3)))
    style = str(payload.get("style") or "Hiện đại").strip()
    purpose = str(payload.get("purpose") or "Nhà ở gia đình").strip()
    prompt_txt = str(payload.get("prompt") or "").strip()

    purpose_l = f"{purpose} {prompt_txt}".lower()
    style_l = style.lower()
    if any(k in purpose_l for k in ("nhà hàng", "f&b", "quán", "cafe", "kinh doanh", "shophouse")):
        btype = "fnb_shophouse" if ("nhà hàng" in purpose_l or "f&b" in purpose_l or "quán" in purpose_l) else "shophouse"
    elif "nghỉ dưỡng" in purpose_l or "villa" in purpose_l or "biệt thự" in purpose_l or land_w >= 10.0:
        btype = "villa"
    elif "văn phòng" in purpose_l or "office" in purpose_l:
        btype = "office"
    else:
        btype = "townhouse"

    roof_style = "flat_parapet"
    roof_type_label = "Mái bằng hiện đại"
    if "nhật" in style_l:
        roof_style = "hip_japanese"
        roof_type_label = "Mái Nhật dốc nhẹ"
    elif "thái" in style_l or "dốc" in style_l:
        roof_style = "gable_thai"
        roof_type_label = "Mái Thái"

    pal = {
        "wall_hex": "#F3EFE8",
        "trim_hex": "#EAE3D5",
        "frame_hex": "#2A3038",
        "wood_hex": "#C59A6C",
        "roof_style": roof_style,
        "roof_hex": "#56606A",
    }
    if "tối giản" in style_l:
        pal["wall_hex"] = "#F7F6F2"
        pal["wood_hex"] = "#B89B78"
    elif "nhiệt đới" in style_l or "nghỉ dưỡng" in style_l:
        pal["wall_hex"] = "#EFE7DA"
        pal["wood_hex"] = "#A67346"
        pal["roof_hex"] = "#6E4B32"

    ref_pal = _extract_palette_from_ref_image(payload.get("refImageBase64") or "")
    if ref_pal:
        pal.update(ref_pal)

    name = str(payload.get("name") or f"Nhà {floors} tầng {style}").strip()
    return {
        "name": name,
        "building_type": btype,
        "typology_id": btype,
        "width_mm": int(round(land_w * 1000)),
        "depth_mm": int(round(land_l * 1000)),
        "floors": floors,
        "bedrooms": bedrooms,
        "palette": pal,
        "roof_type_label": roof_type_label,
        "target_budget_m": float(payload.get("targetBudgetM") or 1800),
        "style_label": style,
        "purpose_label": purpose,
        "template_id": payload.get("templateId") or None,
    }


def _default_exterior_config(spec: dict, mapped: dict) -> dict:
    pal = spec.get("palette") or {}
    return {
        "roof_type": mapped.get("roof_type_label") or "Mái bằng hiện đại",
        "roof_slope_deg": 24 if pal.get("roof_style") in ("hip_japanese", "gable_thai") else 3,
        "door_style": "double-glass",
        "door_size": "medium",
        "door_position": "center",
        "window_count": 3,
        "window_style": "sliding",
        "window_size": "medium",
        "window_position": "center",
        "balcony_style": "cantilever",
        "balcony_depth_m": 1.2,
        "railing_type": "glass",
        "gate_style": "modern-slat",
        "trees": [
            {"id": "tree-1", "label": "Cây sân trước trái", "x": -0.4, "z": 0.68, "scale": 1.05},
            {"id": "tree-2", "label": "Cây sân trước phải", "x": 0.41, "z": 0.62, "scale": 0.86},
        ],
        "part_materials": {
            "walls": {"materialId": "paint-pearl", "colorHex": pal.get("wall_hex", "#F3EFE8"), "roughness": 0.78, "metalness": 0.02},
            "facade": {"materialId": "wood-oak", "colorHex": pal.get("wood_hex", "#C59A6C"), "roughness": 0.54, "metalness": 0.04},
            "roof": {"materialId": "metal-titanium", "colorHex": pal.get("roof_hex", "#56606A"), "roughness": 0.42, "metalness": 0.35},
            "mainDoor": {"materialId": "wood-walnut", "colorHex": pal.get("frame_hex", "#7A583E"), "roughness": 0.44, "metalness": 0.08},
            "windows": {"materialId": "glass-lowe", "colorHex": "#B9CBD6", "roughness": 0.08, "metalness": 0.18},
            "balcony": {"materialId": "stone-travertine", "colorHex": pal.get("trim_hex", "#D8CAB6"), "roughness": 0.66, "metalness": 0.04},
            "railing": {"materialId": "glass-lowe", "colorHex": "#C2D8E4", "roughness": 0.10, "metalness": 0.15},
            "gateFence": {"materialId": "metal-titanium", "colorHex": "#4A535D", "roughness": 0.32, "metalness": 0.78},
            "garden": {"materialId": "tile-granite", "colorHex": "#7FA06D", "roughness": 0.82, "metalness": 0.02},
        },
    }


def seed_revision_from_params(project_dir: str, rev: str, payload: dict) -> dict:
    """Populate `revisions/<rev>/` with `design_spec.json` (`CONCEPT_SEED`), areas, quick estimate, and standalone GLB."""
    from . import aa_house_types
    from .flow_io import _write_json
    p = payload or {}
    resolved_hid = aa_house_types.resolve_house_type_id(p)
    has_ui_house_type = bool(
        p.get("houseTypeId")
        or p.get("houseType")
        or p.get("templateId")
        or p.get("selectedDesignTemplate")
        or resolved_hid != "nha-pho"
    )
    if has_ui_house_type:
        hid, program = aa_house_types.build_program_params_for_house_type(p, resolved_hid)
        proj_code = re.sub(r"[^A-Z0-9-]", "", os.path.basename(os.path.abspath(project_dir)).upper())[:18] or "AA-PROJ"
        spec = compile_building_program_to_spec(program, project_id=proj_code)
        spec["schema_stage"] = "CONCEPT_SEED"
        spec["standalone_showcase"] = True
        spec["context"] = {"mode": "standalone"}
        spec["target_budget_m"] = program["target_budget_m"]
        spec = aa_house_types.apply_template_architecture_to_spec(spec, p, hid)
        mapped = {
            "width_mm": program["width_mm"],
            "depth_mm": program["depth_mm"],
            "floors": program["floors"],
            "target_budget_m": program["target_budget_m"],
        }
    else:
        mapped = _map_intake_params(p)
        proj_code = re.sub(r"[^A-Z0-9-]", "", os.path.basename(os.path.abspath(project_dir)).upper())[:18] or "AA-PROJ"
        spec = compile_building_program_to_spec(mapped, project_id=proj_code)
        spec["schema_stage"] = "CONCEPT_SEED"
        spec["standalone_showcase"] = True
        spec["context"] = {"mode": "standalone"}
        spec["target_budget_m"] = mapped["target_budget_m"]
        spec["exterior_config"] = _default_exterior_config(spec, mapped)
        spec["house_type_id"] = "nha-pho"

    # Apply optional polygonal lot / cadastral / structural overrides before propagate_spec & load_spec
    site_obj = spec.setdefault("site", {})
    if p.get("vn2000CoordsM"):
        site_obj["vn2000_coords_m"] = p["vn2000CoordsM"]
    if p.get("sitePolygonMm"):
        site_obj["polygon_mm"] = p["sitePolygonMm"]
        site_obj["polygon_source"] = "explicit"
    if p.get("lotShape"):
        site_obj["lot_shape"] = str(p["lotShape"])
    if p.get("rearWidth") is not None:
        site_obj["rear_width_mm"] = int(round(float(p["rearWidth"]) * 1000))
    if p.get("chamferM") is not None:
        site_obj["chamfer_mm"] = int(round(float(p["chamferM"]) * 1000))
    if p.get("roadWidthM") is not None:
        site_obj["road_width_m"] = float(p["roadWidthM"])

    struct_ov = {}
    if p.get("soilAllowableKPa") is not None:
        struct_ov["soil_allowable_kPa"] = float(p["soilAllowableKPa"])
    if p.get("foundationType"):
        struct_ov["foundation_type"] = str(p["foundationType"])
    if p.get("concreteGrade"):
        struct_ov["concrete_grade"] = str(p["concreteGrade"])
    if p.get("steelGrade"):
        struct_ov["steel_grade"] = str(p["steelGrade"])
    if struct_ov:
        spec.setdefault("engineering_overrides", {}).setdefault("structure", {}).update(struct_ov)

    spec = propagate_spec(spec)

    rdir = os.path.join(project_dir, "revisions", rev)
    os.makedirs(rdir, exist_ok=True)
    spath = os.path.join(rdir, "design_spec.json")
    _write_json(spath, spec)

    # Reload via E.load_spec so structural framing / MEP / subsystems are populated deterministically
    full_spec, _ = E.load_spec(project_dir, rev)
    if has_ui_house_type:
        full_spec = aa_house_types.apply_template_architecture_to_spec(full_spec, p, hid)
        full_spec = propagate_spec(full_spec)
    _write_json(spath, full_spec)

    qto = compute_project_qto(full_spec)
    est = estimate_project_cost(full_spec, qto)
    cost_dir = os.path.join(rdir, "cost")
    os.makedirs(cost_dir, exist_ok=True)
    _write_json(os.path.join(cost_dir, "qto.json"), qto)
    _write_json(os.path.join(cost_dir, "areas.json"), qto.get("areas") or {})
    _write_json(os.path.join(cost_dir, "estimate.json"), est)
    _write_json(os.path.join(cost_dir, "quick_estimate.json"), est.get("mode_1_quick_contract_m2_reference") or {})

    # Seed synced multi-storey 2D spatial layout contract (including stairs) for Role 7 parity
    try:
        from . import multimodal_bim_pipeline as mbp
        mbp.ensure_spatial_layout_contract(project_dir, rev)
    except Exception:
        pass

    # Standalone GLB + exterior manifest
    aa_dir = os.path.join(rdir, "ai_architect")
    os.makedirs(aa_dir, exist_ok=True)
    glb_info = aa_glb_standalone.export_fast_standalone_glb(full_spec, os.path.join(aa_dir, "building_standalone.glb"))
    _write_json(os.path.join(aa_dir, "exterior_manifest.json"), {
        "schema": "ai_architect.exterior.v1",
        "standalone_mode": True,
        "glb": "ai_architect/building_standalone.glb",
        "nodes": glb_info.get("nodes", 0),
        "parts": glb_info.get("parts", []),
        "palette": full_spec.get("palette") or {},
        "exterior_config": full_spec.get("exterior_config") or {},
    })

    # Requirement matrix
    try:
        from . import req_matrix
        req_matrix.build(project_dir, rev)
    except Exception:
        rep_dir = os.path.join(rdir, "reports")
        os.makedirs(rep_dir, exist_ok=True)
        _write_json(os.path.join(rep_dir, "requirement_matrix.json"), {
            "schema": "cadfabric.req_matrix.v1",
            "project_id": proj_code,
            "rows": [
                {"id": "R1", "requirement": f"Khu đất {mapped['width_mm']/1000:g}×{mapped['depth_mm']/1000:g}m, {mapped['floors']} tầng", "status": "met"},
                {"id": "R2", "requirement": f"Ngân sách mục tiêu ~{mapped['target_budget_m']:g} triệu đ", "status": "assumed"},
            ],
            "counts": {"met": 1, "assumed": 1, "not_met": 0, "conflict": 0},
        })

    return {
        "rev": rev,
        "spec_path": spath,
        "schema_stage": "CONCEPT_SEED",
        "glb": glb_info,
    }


def create_project_intake(projects_root: str, payload: dict) -> dict:
    """Create a brand-new `ai_architect` project directory with `pipeline.json`, `ai_architect_steps.json`, `inputs/brief.txt`, and `rev1`."""
    from ..pipelines import registry as PR
    base_name = str(payload.get("projectId") or payload.get("name") or f"du-an-{int(time.time())}")
    slug = _slugify(base_name)
    project_dir = os.path.join(os.path.abspath(projects_root), slug)
    if os.path.exists(project_dir) and not payload.get("overwrite"):
        slug = f"{slug}-{int(time.time()) % 10000}"
        project_dir = os.path.join(os.path.abspath(projects_root), slug)

    os.makedirs(os.path.join(project_dir, "inputs"), exist_ok=True)
    PR.select(project_dir, "ai_architect")
    prof = PR.get("ai_architect")
    shutil.copyfile(prof.base_steps, os.path.join(project_dir, prof.flow_file))

    brief = str(
        payload.get("prompt")
        or f"{payload.get('name') or 'Công trình nhà ở'} — Đất {payload.get('landWidth', 5)}×{payload.get('landLength', 18)}m, "
        f"{payload.get('floors', 3)} tầng, {payload.get('bedrooms', 3)} phòng ngủ, phong cách {payload.get('style', 'Hiện đại')}, "
        f"mục đích {payload.get('purpose', 'Nhà ở gia đình')}, ngân sách ~{payload.get('targetBudgetM', 1800)} triệu."
    )
    with open(os.path.join(project_dir, "inputs", "brief.txt"), "w", encoding="utf-8") as f:
        f.write(brief + "\n")

    res = seed_revision_from_params(project_dir, "rev1", payload)
    return {
        "ok": True,
        "projectId": slug,
        "projectDir": project_dir,
        "rev": "rev1",
        **res,
    }
