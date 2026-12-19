"""10-Typology House Classifier & 11-Group Template Compiler for AI Architect UI -> CadFabric Backend.

Bridges all 10 canonical house-type images from the original `ai-architect` interface
(`nha-pho`, `biet-thu`, `nha-cap-4`, `nha-vuon`, `shophouse`, `nha-pho-lien-ke`,
`nha-tien-che`, `nha-container`, `nha-tro`, `can-ho-dich-vu`) plus the 11 architectural
template groups into verified CadFabric `DesignSpec`, multi-part 3D GLB, and Stage 03-10
engineering deliverables.
"""
import base64
import concurrent.futures
import copy
import json
import os
import re
import shutil
import time
import unicodedata
from typing import Any

from . import aa_glb_standalone
from . import aa_steps
from . import aa_template_3d
from . import engine as E
from .cost_vn import estimate_project_cost, export_cost_deliverables
from .flow_io import _write_json
from .nl_planner import compile_building_program_to_spec
from .qto_engine import compute_project_qto
from .spec_schema import propagate_spec


HOUSE_TYPE_PROFILES: dict[str, dict[str, Any]] = {
    "nha-pho": {
        "label_vi": "Nhà phố",
        "building_type": "townhouse",
        "typology_id": "townhouse",
        "mixed_use": False,
        "default_floors": 3,
        "min_width_m": 4.0,
        "front_setback_mm": 1200,
        "rear_setback_mm": 1000,
        "ground_height_mm": 3600,
        "upper_height_mm": 3400,
        "roof_style": "flat_parapet",
        "roof_type_label": "Mái bằng hiện đại",
        "roof_slope_deg": 3,
        "palette": {
            "wall_hex": "#F3EFE8",
            "trim_hex": "#EAE3D5",
            "frame_hex": "#2A3038",
            "wood_hex": "#C59A6C",
            "roof_hex": "#56606A",
        },
        "railing_type": "glass",
        "gate_style": "modern-slat",
    },
    "nha-pho-lien-ke": {
        "label_vi": "Nhà phố liền kề",
        "building_type": "townhouse",
        "typology_id": "townhouse",
        "mixed_use": False,
        "default_floors": 3,
        "min_width_m": 4.2,
        "front_setback_mm": 1500,
        "rear_setback_mm": 1000,
        "ground_height_mm": 3600,
        "upper_height_mm": 3300,
        "roof_style": "flat_parapet",
        "roof_type_label": "Mái bằng hiện đại",
        "roof_slope_deg": 3,
        "palette": {
            "wall_hex": "#F5F2EB",
            "trim_hex": "#E3DCD0",
            "frame_hex": "#262B32",
            "wood_hex": "#BE9162",
            "roof_hex": "#4E5761",
        },
        "railing_type": "glass",
        "gate_style": "minimal-gate",
    },
    "shophouse": {
        "label_vi": "Shophouse",
        "building_type": "shophouse",
        "typology_id": "fnb_shophouse",
        "mixed_use": True,
        "default_floors": 4,
        "min_width_m": 4.5,
        "front_setback_mm": 0,
        "rear_setback_mm": 1000,
        "ground_height_mm": 4000,
        "upper_height_mm": 3400,
        "roof_style": "flat_parapet",
        "roof_type_label": "Mái bằng hiện đại",
        "roof_slope_deg": 3,
        "palette": {
            "wall_hex": "#F2EEE6",
            "trim_hex": "#E6DECF",
            "frame_hex": "#232830",
            "wood_hex": "#C89D6C",
            "roof_hex": "#4A525C",
        },
        "railing_type": "glass",
        "gate_style": "open-none",
    },
    "biet-thu": {
        "label_vi": "Biệt thự",
        "building_type": "villa",
        "typology_id": "villa",
        "mixed_use": False,
        "default_floors": 2,
        "min_width_m": 8.0,
        "front_setback_mm": 3000,
        "rear_setback_mm": 2000,
        "ground_height_mm": 3800,
        "upper_height_mm": 3500,
        "roof_style": "pitched_tile",
        "roof_type_label": "Mái Nhật dốc nhẹ",
        "roof_slope_deg": 22,
        "palette": {
            "wall_hex": "#F7F3EB",
            "trim_hex": "#E7DFD1",
            "frame_hex": "#30363E",
            "wood_hex": "#BA8856",
            "roof_hex": "#47525E",
        },
        "railing_type": "glass",
        "gate_style": "modern-slat",
    },
    "nha-cap-4": {
        "label_vi": "Nhà cấp 4",
        "building_type": "villa",
        "typology_id": "villa",
        "mixed_use": False,
        "default_floors": 1,
        "min_width_m": 5.5,
        "front_setback_mm": 2400,
        "rear_setback_mm": 1500,
        "ground_height_mm": 3800,
        "upper_height_mm": 3400,
        "roof_style": "pitched_tile",
        "roof_type_label": "Mái Thái",
        "roof_slope_deg": 24,
        "palette": {
            "wall_hex": "#F6F1E7",
            "trim_hex": "#E8DFCE",
            "frame_hex": "#3D322A",
            "wood_hex": "#B58250",
            "roof_hex": "#7D4432",
        },
        "railing_type": "minimal",
        "gate_style": "garden-wood",
    },
    "nha-vuon": {
        "label_vi": "Nhà vườn",
        "building_type": "villa",
        "typology_id": "villa",
        "mixed_use": False,
        "default_floors": 1,
        "min_width_m": 7.0,
        "front_setback_mm": 3200,
        "rear_setback_mm": 2000,
        "ground_height_mm": 3700,
        "upper_height_mm": 3400,
        "roof_style": "pitched_tile",
        "roof_type_label": "Mái Nhật dốc nhẹ",
        "roof_slope_deg": 20,
        "palette": {
            "wall_hex": "#EFE8DA",
            "trim_hex": "#DFD4C0",
            "frame_hex": "#33393F",
            "wood_hex": "#A97849",
            "roof_hex": "#58626B",
        },
        "railing_type": "glass",
        "gate_style": "garden-wood",
    },
    "nha-tien-che": {
        "label_vi": "Nhà tiền chế",
        "building_type": "townhouse",
        "typology_id": "townhouse",
        "mixed_use": False,
        "default_floors": 1,
        "min_width_m": 5.0,
        "front_setback_mm": 1800,
        "rear_setback_mm": 1200,
        "ground_height_mm": 3800,
        "upper_height_mm": 3300,
        "roof_style": "pitched_tile",
        "roof_type_label": "Mái Thái",
        "roof_slope_deg": 28,
        "palette": {
            "wall_hex": "#E7EAEF",
            "trim_hex": "#CDD3DB",
            "frame_hex": "#22272E",
            "wood_hex": "#B78757",
            "roof_hex": "#343C46",
        },
        "railing_type": "iron",
        "gate_style": "minimal-gate",
    },
    "nha-container": {
        "label_vi": "Nhà container",
        "building_type": "townhouse",
        "typology_id": "townhouse",
        "mixed_use": False,
        "default_floors": 1,
        "min_width_m": 4.8,
        "front_setback_mm": 1800,
        "rear_setback_mm": 1200,
        "ground_height_mm": 3100,
        "upper_height_mm": 3000,
        "roof_style": "flat_parapet",
        "roof_type_label": "Mái bằng hiện đại",
        "roof_slope_deg": 2,
        "palette": {
            "wall_hex": "#404954",
            "trim_hex": "#2C333B",
            "frame_hex": "#1B2026",
            "wood_hex": "#C28D58",
            "roof_hex": "#2E353E",
        },
        "railing_type": "iron",
        "gate_style": "open-none",
    },
    "nha-tro": {
        "label_vi": "Nhà trọ",
        "building_type": "mini_hotel",
        "typology_id": "mini_hotel",
        "mixed_use": False,
        "default_floors": 2,
        "min_width_m": 4.5,
        "front_setback_mm": 1400,
        "rear_setback_mm": 1000,
        "ground_height_mm": 3400,
        "upper_height_mm": 3200,
        "roof_style": "flat_parapet",
        "roof_type_label": "Mái bằng hiện đại",
        "roof_slope_deg": 4,
        "palette": {
            "wall_hex": "#F1EFEA",
            "trim_hex": "#DFDBD2",
            "frame_hex": "#333A42",
            "wood_hex": "#AE855C",
            "roof_hex": "#5D6670",
        },
        "railing_type": "iron",
        "gate_style": "modern-slat",
    },
    "can-ho-dich-vu": {
        "label_vi": "Căn hộ dịch vụ",
        "building_type": "mini_hotel",
        "typology_id": "mini_hotel",
        "mixed_use": True,
        "default_floors": 5,
        "min_width_m": 5.5,
        "front_setback_mm": 1200,
        "rear_setback_mm": 1000,
        "ground_height_mm": 3800,
        "upper_height_mm": 3300,
        "roof_style": "flat_parapet",
        "roof_type_label": "Mái bằng hiện đại",
        "roof_slope_deg": 3,
        "palette": {
            "wall_hex": "#F4F1EA",
            "trim_hex": "#E4DDD0",
            "frame_hex": "#272D35",
            "wood_hex": "#BE8F5E",
            "roof_hex": "#4B545E",
        },
        "railing_type": "glass",
        "gate_style": "minimal-gate",
    },
}


def _slugify(name: str) -> str:
    s = unicodedata.normalize("NFD", str(name or "ai-house")).replace("đ", "d").replace("Đ", "D")
    s = "".join(c for c in s if unicodedata.category(c) != "Mn").lower()
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")
    return (s[:48] or "ai-house")


def _flatten_payload(payload: dict) -> dict:
    """Merge nested `specs` / `requirements` with top-level keys into a clean view."""
    p = dict(payload or {})
    nested = {}
    for key in ("specs", "requirements"):
        val = p.get(key)
        if isinstance(val, dict):
            nested.update(val)
    merged = {**nested, **p}
    return merged


def resolve_house_type_id(payload: dict) -> str:
    """Resolve one of the 10 canonical house-type IDs from payload, template, or Vietnamese text."""
    flat = _flatten_payload(payload)
    tpl = flat.get("selectedDesignTemplate") if isinstance(flat.get("selectedDesignTemplate"), dict) else {}

    for cand in (
        flat.get("houseTypeId"),
        flat.get("houseType"),
        tpl.get("houseType"),
        tpl.get("houseTypeId"),
        flat.get("templateId"),
        (flat.get("exterior") or {}).get("previewTemplateId") if isinstance(flat.get("exterior"), dict) else None,
    ):
        raw = str(cand or "").strip().lower()
        raw_h = raw.replace("_", "-")
        if raw in HOUSE_TYPE_PROFILES:
            return raw
        if raw_h in HOUSE_TYPE_PROFILES:
            return raw_h
        for hid in HOUSE_TYPE_PROFILES:
            if hid in raw or hid in raw_h:
                return hid

    txt = " ".join(
        str(x or "")
        for x in (
            flat.get("houseTypeLabel"),
            flat.get("purpose"),
            flat.get("style"),
            flat.get("prompt"),
            flat.get("customPrompt"),
            flat.get("name"),
            flat.get("projectTitle"),
            tpl.get("name"),
        )
    ).lower()

    keyword_order = [
        ("can-ho-dich-vu", ("căn hộ dịch vụ", "can ho dich vu", "căn hộ mini", "chung cư mini", "mini hotel")),
        ("nha-tro", ("nhà trọ", "nha tro", "dãy trọ", "phòng trọ")),
        ("nha-container", ("container",)),
        ("nha-tien-che", ("tiền chế", "tien che", "khung thép", "mái chữ a")),
        ("nha-cap-4", ("cấp 4", "cap 4", "bungalow")),
        ("nha-vuon", ("nhà vườn", "nha vuon")),
        ("biet-thu", ("biệt thự", "biet thu", "villa", "hồ bơi")),
        ("shophouse", ("shophouse", "nhà kinh doanh", "thương mại", "nhà hàng", "quán", "cafe", "f&b")),
        ("nha-pho-lien-ke", ("liền kề", "lien ke", "liên kế")),
        ("nha-pho", ("nhà phố", "nha pho", "nhà ống")),
    ]
    for hid, kws in keyword_order:
        if any(kw in txt for kw in kws):
            return hid
    return "nha-pho"


def _build_storey_plans(
    house_type_id: str,
    profile: dict,
    floors: int,
    bedrooms: int,
    arch: dict,
    roof_style: str,
) -> list[dict]:
    h_gnd = int(profile.get("ground_height_mm") or 3600)
    h_up = int(profile.get("upper_height_mm") or 3400)
    balc_cfg = arch.get("balconyAndRailing") if isinstance(arch.get("balconyAndRailing"), dict) else {}
    railing_raw = str(balc_cfg.get("railingType") or profile.get("railing_type") or "glass").lower()
    railing_style = "iron_baluster" if "iron" in railing_raw else "tempered_glass"
    wood_cfg = arch.get("woodLouvers") if isinstance(arch.get("woodLouvers"), dict) else {}
    has_louver = bool(wood_cfg.get("enabled"))
    roof_cfg = arch.get("roofAndTerrace") if isinstance(arch.get("roofAndTerrace"), dict) else {}
    has_pergola = bool(roof_cfg.get("hasPergola") or roof_cfg.get("roofKind") == "pergola")
    green_cfg = arch.get("greeneryLandscape") if isinstance(arch.get("greeneryLandscape"), dict) else {}
    has_planter = bool(
        green_cfg.get("hasBalconyPlanters")
        or green_cfg.get("hasHangingVines")
        or green_cfg.get("density") in ("lush", "moderate", "rich")
    )

    plans: list[dict] = []
    remaining_beds = max(1, bedrooms)

    for fi in range(1, floors + 1):
        is_ground = fi == 1
        is_top = fi == floors
        is_commercial_ground = is_ground and house_type_id in ("shophouse", "can-ho-dich-vu")
        is_rental = house_type_id in ("nha-tro", "can-ho-dich-vu")
        is_villa_family = house_type_id in ("biet-thu", "nha-cap-4", "nha-vuon")

        if is_ground:
            opening_style = "shopfront" if is_commercial_ground else ("french_door" if is_villa_family else "sliding_window")
            bays = 4 if (is_commercial_ground or is_villa_family) else 3
            if is_commercial_ground:
                f_name, f_kind, f_furn = (
                    "Khu kinh doanh / Lễ tân T1" if house_type_id == "shophouse" else "Sảnh lễ tân & Gara T1",
                    "dining_shop",
                    "dining_hall",
                )
                r_name, r_kind, r_furn = "Bếp / Kho kỹ thuật T1", "kitchen_dining", "family_kitchen"
            elif floors == 1:
                # 1-storey home (`nha-cap-4`, `nha-vuon`, 1F `nha-container` / `nha-tien-che`)
                f_name, f_kind, f_furn = "Phòng khách & Bếp liên thông", "living", "living_lounge"
                r_name, r_kind, r_furn = (
                    f"Phòng ngủ ({min(2, remaining_beds)} phòng)" if house_type_id != "nha-tro" else "Cụm phòng trọ cho thuê",
                    "bedroom",
                    "bedroom_suite",
                )
            elif house_type_id == "nha-tro":
                f_name, f_kind, f_furn = "Phòng trọ T1 (trước)", "bedroom", "bedroom_suite"
                r_name, r_kind, r_furn = "Phòng trọ T1 (sau)", "bedroom", "bedroom_suite"
            else:
                f_name, f_kind, f_furn = "Phòng khách T1", "living", "living_lounge"
                r_name, r_kind, r_furn = "Bếp & Phòng ăn T1", "kitchen_dining", "family_kitchen"

            plans.append({
                "name": f"Tầng 1 ({profile['label_vi']})",
                "height_mm": h_gnd,
                "facade_zone": "flush",
                "opening_style": opening_style,
                "opening_bays": bays,
                "wood_soffit": bool(has_louver or is_villa_family),
                "planter_hedge": has_planter,
                "front_room_name": f_name,
                "front_room_kind": f_kind,
                "front_furniture": f_furn,
                "rear_room_name": r_name,
                "rear_room_kind": r_kind,
                "rear_furniture": r_furn,
                "wc_count": 2 if is_rental else 1,
            })
        elif is_top and floors >= 4 and has_pergola and roof_style != "pitched_tile":
            plans.append({
                "name": f"Tầng {fi} (Sân thượng & Phòng thờ)",
                "height_mm": h_up,
                "facade_zone": "split_terrace_room",
                "terrace_side": "left",
                "opening_style": "sliding_window",
                "opening_bays": 2,
                "railing_style": railing_style,
                "wood_soffit": has_louver,
                "louver_screen": "right" if has_louver else "",
                "pergola_canopy": "left",
                "front_room_name": f"Phòng thờ / Sinh hoạt chung T{fi}",
                "front_room_kind": "living",
                "front_furniture": "tea_lounge",
                "rear_room_name": f"Khu giặt phơi & Kho T{fi}",
                "rear_room_kind": "laundry",
                "rear_furniture": "service_pantry",
                "wc_count": 0 if floors >= 4 else 1,
            })
        else:
            balc_floors = balc_cfg.get("balconyFloors")
            default_has_balc = True if balc_floors is None else (fi in balc_floors or bool(balc_floors))
            has_balc = bool(balc_cfg.get("hasBalcony", default_has_balc)) and not (house_type_id == "nha-tro")
            facade_zone = "recessed_balcony" if has_balc else "flush"
            f_label = (
                f"Căn hộ Studio trước T{fi}"
                if house_type_id == "can-ho-dich-vu"
                else (f"Phòng trọ trước T{fi}" if house_type_id == "nha-tro" else f"Phòng ngủ trước T{fi}")
            )
            r_label = (
                f"Căn hộ Studio sau T{fi}"
                if house_type_id == "can-ho-dich-vu"
                else (f"Phòng trọ sau T{fi}" if house_type_id == "nha-tro" else f"Phòng ngủ sau T{fi}")
            )
            plans.append({
                "name": f"Tầng {fi}",
                "height_mm": h_up,
                "facade_zone": facade_zone,
                "recess_mm": int(round(float(balc_cfg.get("depthM") or 1.2) * 1000)) if has_balc else 0,
                "opening_style": "sliding_window",
                "opening_bays": 3 if not is_villa_family else 4,
                "railing_style": railing_style,
                "wood_soffit": has_louver,
                "side_louvers": 6 if has_louver else 0,
                "planter_hedge": has_planter,
                "front_room_name": f_label,
                "front_room_kind": "bedroom",
                "front_furniture": "bedroom_suite",
                "rear_room_name": r_label,
                "rear_room_kind": "bedroom",
                "rear_furniture": "bedroom_suite",
                "wc_count": 2 if is_rental else 1,
            })
            remaining_beds = max(0, remaining_beds - 2)

    return plans


def apply_template_architecture_to_spec(spec: dict, payload: dict, house_type_id: str) -> dict:
    """Apply the UI template's 11 architectural groups & studio part materials onto `spec`."""
    flat = _flatten_payload(payload)
    prof = HOUSE_TYPE_PROFILES.get(house_type_id, HOUSE_TYPE_PROFILES["nha-pho"])
    tpl = flat.get("selectedDesignTemplate") if isinstance(flat.get("selectedDesignTemplate"), dict) else {}
    arch = tpl.get("architecture") if isinstance(tpl.get("architecture"), dict) else {}
    ext = flat.get("exterior") if isinstance(flat.get("exterior"), dict) else {}
    studio_mats = flat.get("studioPartMaterials") if isinstance(flat.get("studioPartMaterials"), dict) else {}

    wall_cfg = arch.get("wallsAndPaint") if isinstance(arch.get("wallsAndPaint"), dict) else {}
    stone_cfg = arch.get("stoneAndBrick") if isinstance(arch.get("stoneAndBrick"), dict) else {}
    wood_cfg = arch.get("woodLouvers") if isinstance(arch.get("woodLouvers"), dict) else {}
    door_cfg = arch.get("doorsAndWindows") if isinstance(arch.get("doorsAndWindows"), dict) else {}
    balc_cfg = arch.get("balconyAndRailing") if isinstance(arch.get("balconyAndRailing"), dict) else {}
    roof_cfg = arch.get("roofAndTerrace") if isinstance(arch.get("roofAndTerrace"), dict) else {}
    gate_cfg = arch.get("gateAndFence") if isinstance(arch.get("gateAndFence"), dict) else {}
    green_cfg = arch.get("greeneryLandscape") if isinstance(arch.get("greeneryLandscape"), dict) else {}

    base_pal = dict(prof.get("palette") or {})
    wall_hex = (
        ext.get("paintColorHex")
        or (studio_mats.get("walls") or {}).get("colorHex")
        or wall_cfg.get("colorHex")
        or wall_cfg.get("primaryHex")
        or base_pal.get("wall_hex")
        or "#F3EFE8"
    )
    trim_hex = (
        (studio_mats.get("balcony") or {}).get("colorHex")
        or wall_cfg.get("secondaryHex")
        or base_pal.get("trim_hex")
        or "#EAE3D5"
    )
    wood_hex = (
        ext.get("facadeAccentHex")
        or (studio_mats.get("facade") or {}).get("colorHex")
        or (stone_cfg.get("colorHex") if stone_cfg.get("hasGroundStone") and not wood_cfg.get("enabled") else None)
        or wood_cfg.get("colorHex")
        or base_pal.get("wood_hex")
        or "#C59A6C"
    )
    frame_hex = (
        door_cfg.get("frameColorHex")
        or door_cfg.get("frameHex")
        or base_pal.get("frame_hex")
        or "#2A3038"
    )
    roof_type_label = str(
        ext.get("roofType")
        or roof_cfg.get("roofTypeLabel")
        or roof_cfg.get("roofType")
        or prof.get("roof_type_label")
        or "Mái bằng hiện đại"
    )
    roof_hex = (
        ext.get("roofColorHex")
        or (studio_mats.get("roof") or {}).get("colorHex")
        or roof_cfg.get("colorHex")
        or base_pal.get("roof_hex")
        or "#56606A"
    )

    is_pitched = any(k in roof_type_label.lower() for k in ("nhật", "thái", "dốc", "ngói"))
    roof_style = "pitched_tile" if is_pitched else prof.get("roof_style", "flat_parapet")
    roof_slope = float(
        roof_cfg.get("slopeDeg")
        or (prof.get("roof_slope_deg") if is_pitched else 3)
    )

    spec["house_type_id"] = house_type_id
    spec["ui_template_id"] = str(tpl.get("templateId") or flat.get("templateId") or house_type_id)
    spec["palette"] = {
        **(spec.get("palette") or {}),
        "wall_hex": wall_hex,
        "trim_hex": trim_hex,
        "frame_hex": frame_hex,
        "wood_hex": wood_hex,
        "roof_style": roof_style,
        "roof_hex": roof_hex,
    }

    # Greenery trees matching density / house type
    trees = ext.get("trees")
    if not isinstance(trees, list) or len(trees) == 0:
        density = str(green_cfg.get("density") or ("rich" if house_type_id in ("nha-vuon", "biet-thu") else "moderate"))
        trees = [
            {"id": "tree-1", "label": "Cây sân trước trái", "x": -0.42, "z": 0.65, "scale": 1.05},
            {"id": "tree-2", "label": "Cây sân trước phải", "x": 0.42, "z": 0.60, "scale": 0.88},
        ]
        if density in ("rich", "lush"):
            trees.append({"id": "tree-3", "label": "Cây sân vườn phụ", "x": 0.0, "z": 0.72, "scale": 1.15})

    part_materials = {
        "walls": {"materialId": wall_cfg.get("materialId") or "paint-pearl", "colorHex": wall_hex, "roughness": 0.78, "metalness": 0.02},
        "facade": {"materialId": wood_cfg.get("materialId") or stone_cfg.get("materialId") or "wood-oak", "colorHex": wood_hex, "roughness": 0.52, "metalness": 0.05},
        "roof": {"materialId": roof_cfg.get("materialId") or "metal-titanium", "colorHex": roof_hex, "roughness": 0.42, "metalness": 0.25},
        "mainDoor": {"materialId": "wood-walnut", "colorHex": frame_hex, "roughness": 0.44, "metalness": 0.08},
        "windows": {"materialId": "glass-lowe", "colorHex": door_cfg.get("glassTintHex") or "#A9C8D9", "roughness": 0.08, "metalness": 0.18},
        "balcony": {"materialId": "stone-travertine", "colorHex": trim_hex, "roughness": 0.66, "metalness": 0.04},
        "railing": {"materialId": "glass-lowe", "colorHex": balc_cfg.get("railingColorHex") or "#C2D8E4", "roughness": 0.10, "metalness": 0.15},
        "gateFence": {"materialId": "metal-titanium", "colorHex": gate_cfg.get("colorHex") or frame_hex, "roughness": 0.34, "metalness": 0.72},
        "garden": {"materialId": "tile-granite", "colorHex": "#6B9B5E", "roughness": 0.82, "metalness": 0.02},
    }
    for pid, custom_cfg in studio_mats.items():
        if isinstance(custom_cfg, dict) and pid in part_materials:
            part_materials[pid].update({
                k: v for k, v in custom_cfg.items() if k in ("materialId", "colorHex", "roughness", "metalness") and v is not None
            })

    gate_raw = str(ext.get("gateStyle") or gate_cfg.get("style") or gate_cfg.get("gateStyle") or prof.get("gate_style") or "modern-slat")
    gate_style_norm = {
        "none": "open-none",
        "slatted-iron": "modern-slat",
        "modern-wood-iron": "garden-wood",
    }.get(gate_raw, gate_raw)
    railing_raw = str(ext.get("railingType") or balc_cfg.get("railingType") or prof.get("railing_type") or "glass")
    railing_low = railing_raw.lower()
    if "balustrade" in railing_low or "con tiện" in railing_low or "con tien" in railing_low:
        railing_norm = "balustrade"
    elif "iron" in railing_low or "sắt" in railing_low or "sat" in railing_low:
        railing_norm = "iron"
    elif "minimal" in railing_low:
        railing_norm = "minimal"
    else:
        railing_norm = "glass"

    spec["exterior_config"] = {
        "roof_type": roof_type_label,
        "roof_slope_deg": roof_slope,
        "door_style": str(ext.get("doorStyle") or door_cfg.get("doorStyle") or door_cfg.get("mainDoorStyle") or "double-glass"),
        "door_size": str(ext.get("doorSize") or "medium"),
        "door_position": str(ext.get("doorPosition") or "center"),
        "window_count": int(ext.get("windowCount") or 3),
        "window_style": str(ext.get("windowStyle") or door_cfg.get("windowType") or "sliding"),
        "window_size": str(ext.get("windowSize") or "medium"),
        "window_position": str(ext.get("windowPosition") or "center"),
        "balcony_style": str(ext.get("balconyStyle") or balc_cfg.get("balconyStyle") or "cantilever"),
        "balcony_depth_m": float(ext.get("balconyDepth") or balc_cfg.get("depthM") or 1.2),
        "railing_type": railing_norm,
        "gate_style": gate_style_norm,
        "trees": trees,
        "part_materials": part_materials,
    }

    # Synthesize architectural accent elements onto `facade_elements` so 3D GLB renders
    # ground stone plinths, upper wood louvers, and rooftop pergolas deterministically
    storeys = [s for s in (spec.get("storeys") or []) if not s.get("is_roof")]
    site_w_mm = float((spec.get("site") or {}).get("width_mm") or 5000)
    facade_elems = [fe for fe in (spec.get("facade_elements") or []) if not str(fe.get("id", "")).startswith("AA_")]
    if storeys:
        st1 = storeys[0]
        y_front = float(st1.get("footprint_origin_mm", [0, 0])[1]) if isinstance(st1.get("footprint_origin_mm"), list) else 0.0
        # Use wall Y min when available
        f1_walls = [w for w in (spec.get("walls") or []) if w.get("storey_id") == st1.get("id") and w.get("is_exterior")]
        if f1_walls:
            y_front = min(min(w["start_mm"][1], w["end_mm"][1]) for w in f1_walls)
        if stone_cfg.get("hasGroundStone"):
            z1_h = float(st1.get("height_mm") or 3600)
            pil_area = round(0.36 * (z1_h / 1000.0), 2)
            facade_elems.append({
                "id": "AA_STONE_PILASTER_L",
                "storey_id": st1["id"],
                "kind": "facade_pilaster",
                "name": "Trụ ốp đá tự nhiên trái Tầng 1",
                "work_code": "FACADE_STONE_CLADDING_M2",
                "qty": pil_area,
                "unit": "m2",
                "bbox_min_mm": [0, max(0, y_front - 80), 0],
                "bbox_max_mm": [360, y_front + 40, z1_h],
                "status": "VERIFIED",
            })
            facade_elems.append({
                "id": "AA_STONE_PILASTER_R",
                "storey_id": st1["id"],
                "kind": "facade_pilaster",
                "name": "Trụ ốp đá tự nhiên phải Tầng 1",
                "work_code": "FACADE_STONE_CLADDING_M2",
                "qty": pil_area,
                "unit": "m2",
                "bbox_min_mm": [max(400, site_w_mm - 360), max(0, y_front - 80), 0],
                "bbox_max_mm": [site_w_mm, y_front + 40, z1_h],
                "status": "VERIFIED",
            })

        if wood_cfg.get("enabled"):
            target_storeys = storeys[1:] if len(storeys) > 1 else storeys
            for st in target_storeys:
                z0 = float(st.get("elevation_mm") or 0)
                z1 = z0 + float(st.get("height_mm") or 3300)
                fin_count = 4
                for idx in range(fin_count):
                    fx = site_w_mm - 260 - idx * 220
                    if fx < site_w_mm * 0.55:
                        break
                    facade_elems.append({
                        "id": f"AA_LOUVER_{st['id']}_{idx+1}",
                        "storey_id": st["id"],
                        "kind": "facade_louver",
                        "name": f"Thanh lam gỗ trang trí {st['id']} #{idx+1}",
                        "work_code": "F4_TIMBER_LOUVER_M2",
                        "qty": round(0.16 * max(1.0, (z1 - z0 - 270) / 1000.0), 2),
                        "unit": "m2",
                        "bbox_min_mm": [fx, max(0, y_front - 140), z0 + 150],
                        "bbox_max_mm": [fx + 70, y_front + 20, z1 - 120],
                        "status": "VERIFIED",
                    })

        if (roof_cfg.get("hasPergola") or roof_cfg.get("roofKind") == "pergola") and not is_pitched:
            top_st = storeys[-1]
            top_z = float(top_st.get("elevation_mm") or 0) + float(top_st.get("height_mm") or 3300)
            for b_idx in range(4):
                by = y_front + b_idx * 750
                facade_elems.append({
                    "id": f"AA_ROOF_PERGOLA_{b_idx+1}",
                    "storey_id": top_st["id"],
                    "kind": "roof_pergola",
                    "name": f"Thanh giàn Pergola mái #{b_idx+1}",
                    "work_code": "F4_PERGOLA_CANOPY_M2",
                    "qty": round(max(1.0, (site_w_mm - 400) / 1000.0) * 0.18, 2),
                    "unit": "m2",
                    "bbox_min_mm": [200, max(0, by), top_z + 100],
                    "bbox_max_mm": [max(1000, site_w_mm - 200), max(200, by + 120), top_z + 280],
                    "status": "VERIFIED",
                })

    ai_syn_flat = flat.get("_ai_synthesis") if isinstance(flat.get("_ai_synthesis"), dict) else {}
    build_plan_flat = (
        flat.get("_build_plan")
        if isinstance(flat.get("_build_plan"), dict)
        else (ai_syn_flat.get("build_plan") if isinstance(ai_syn_flat.get("build_plan"), dict) else {})
    )
    visual_analysis_flat = (
        flat.get("_visual_analysis")
        if isinstance(flat.get("_visual_analysis"), dict)
        else (ai_syn_flat.get("visual_analysis") if isinstance(ai_syn_flat.get("visual_analysis"), dict) else {})
    )
    roof_kind_spec = str(ext.get("roofKind") or roof_cfg.get("roofKind") or "")
    if not roof_kind_spec:
        rt_low = roof_type_label.lower()
        if "mansard" in rt_low:
            roof_kind_spec = "mansard"
        elif "nhật" in rt_low:
            roof_kind_spec = "japanese"
        elif "thái" in rt_low:
            roof_kind_spec = "thai"
        elif any(k in rt_low for k in ("ngói", "gable", "dốc")):
            roof_kind_spec = "gable"
        elif "pergola" in rt_low:
            roof_kind_spec = "pergola"
        else:
            roof_kind_spec = "flat"

    spec["exterior"] = {
        **(spec.get("exterior") or {}),
        **ext,
        "previewTemplateId": str(tpl.get("templateId") or ext.get("previewTemplateId") or flat.get("templateId") or ""),
        "previewImageUrl": str(ext.get("previewImageUrl") or tpl.get("imageUrl") or flat.get("previewImageUrl") or ""),
        "roofType": roof_type_label,
        "roofKind": roof_kind_spec,
        "wallHex": wall_hex,
        "stoneHex": str(stone_cfg.get("colorHex") or wall_hex),
        "woodHex": wood_hex,
        "soffitHex": str((studio_mats.get("soffit") or {}).get("colorHex") or wood_hex),
        "roofHex": roof_hex,
        "frameHex": frame_hex,
        "railingType": railing_norm,
    }
    spec["studio"] = {
        **(spec.get("studio") or {}),
        "partMaterials": {
            **(spec.get("studio", {}).get("partMaterials") or {}),
            "wall": wall_hex,
            "walls": part_materials["walls"]["colorHex"],
            "facade": part_materials["facade"]["colorHex"],
            "louvers": wood_hex,
            "roof": roof_hex,
            "frame": frame_hex,
            "plinth": str(stone_cfg.get("colorHex") or (build_plan_flat.get("palette") or {}).get("stone_hex") or "#525862"),
            "slab": trim_hex,
            "cornice": str((studio_mats.get("cornice") or {}).get("colorHex") or (build_plan_flat.get("palette") or {}).get("cornice_hex") or "#F8F6F0"),
        },
    }
    if ai_syn_flat or build_plan_flat or visual_analysis_flat:
        spec["architectural_plan"] = {
            "style_id": str(build_plan_flat.get("style_id") or ai_syn_flat.get("style_id") or "hien_dai"),
            "style_label_vi": str(build_plan_flat.get("style_label_vi") or ai_syn_flat.get("style_label_vi") or ""),
            "detected_elements_vi": list(ai_syn_flat.get("detected_elements_vi") or visual_analysis_flat.get("detected_elements_vi") or []),
            "build_steps_vi": list(build_plan_flat.get("build_steps_vi") or ai_syn_flat.get("build_steps_vi") or []),
            "visual_analysis": visual_analysis_flat,
            "build_plan": build_plan_flat,
        }
    spec["template_3d_context"] = {
        "template_id": spec["exterior"]["previewTemplateId"],
        "house_type_id": house_type_id,
        "image_url": spec["exterior"]["previewImageUrl"],
        "custom_facade_spec": tpl.get("customFacadeSpec") if isinstance(tpl.get("customFacadeSpec"), dict) else None,
        "last_cfg_roof_type": roof_type_label,
        "cv_info": flat.get("_cv_info") if isinstance(flat.get("_cv_info"), dict) else {},
        "ai_synthesis": ai_syn_flat,
        "build_plan": build_plan_flat,
    }
    spec["facade_elements"] = facade_elems
    aa_template_3d.sync_facade_plan_to_bim_spec(spec)
    spec["blueprint_3d"] = aa_template_3d.compile_template_3d_blueprint(spec, spec["template_3d_context"])
    aa_template_3d.sync_blueprint_qto_elements(spec, spec["blueprint_3d"])
    return spec


def build_program_params_for_house_type(payload: dict, house_type_id: str | None = None) -> tuple[str, dict]:
    """Build complete `nl_planner.compile_building_program_to_spec` params for any of the 10 UI house types."""
    flat = _flatten_payload(payload)
    hid = house_type_id or resolve_house_type_id(flat)
    prof = HOUSE_TYPE_PROFILES.get(hid, HOUSE_TYPE_PROFILES["nha-pho"])

    tpl = flat.get("selectedDesignTemplate") if isinstance(flat.get("selectedDesignTemplate"), dict) else {}
    arch = tpl.get("architecture") if isinstance(tpl.get("architecture"), dict) else {}

    raw_w = float(flat.get("landWidth") or (prof["min_width_m"] if hid in ("biet-thu", "nha-vuon") else 5.0))
    raw_l = float(flat.get("landLength") or 18.0)
    land_w = max(3.6, min(40.0, raw_w))
    land_l = max(5.0, min(45.0, raw_l))

    floors_val = flat.get("floors")
    if floors_val is None:
        floors = int(prof.get("default_floors") or 3)
    else:
        floors = max(1, min(12, int(floors_val)))
    if hid in ("nha-cap-4", "nha-vuon", "nha-container", "nha-tien-che") and int(floors_val or 0) <= 0:
        floors = int(prof["default_floors"])

    bedrooms = max(1, min(12, int(flat.get("bedrooms") or (2 if floors == 1 else 3))))
    style = str(flat.get("style") or "Hiện đại").strip()
    purpose = str(flat.get("purpose") or "Nhà ở gia đình").strip()
    target_budget_m = float(flat.get("targetBudgetM") or 1800)

    ext = flat.get("exterior") if isinstance(flat.get("exterior"), dict) else {}
    roof_cfg = arch.get("roofAndTerrace") if isinstance(arch.get("roofAndTerrace"), dict) else {}
    roof_label = str(ext.get("roofType") or roof_cfg.get("roofType") or prof.get("roof_type_label") or "")
    is_pitched = any(k in (roof_label + " " + style).lower() for k in ("nhật", "thái", "dốc", "ngói"))
    roof_style = "pitched_tile" if is_pitched else prof.get("roof_style", "flat_parapet")

    depth_mm = int(round(land_l * 1000))
    width_mm = int(round(land_w * 1000))
    front_sb = int(prof.get("front_setback_mm") or 1000)
    rear_sb = int(prof.get("rear_setback_mm") or 1000)
    if depth_mm <= 9500:
        front_sb = 0
        rear_sb = 0
    elif depth_mm - front_sb - rear_sb < 8000:
        front_sb = max(0, min(front_sb, max(0, depth_mm - 9000)))
        rear_sb = max(1000, min(rear_sb, max(1000, depth_mm - front_sb - 7500)))

    storey_plans = _build_storey_plans(hid, prof, floors, bedrooms, arch, roof_style)
    name = str(flat.get("projectTitle") or flat.get("name") or f"{prof['label_vi']} {floors} tầng {style}").strip()

    pal = {
        **prof.get("palette", {}),
        "roof_style": roof_style,
    }
    program = {
        "name": name,
        "building_type": prof["building_type"],
        "typology_id": prof["typology_id"],
        "mixed_use": bool(prof.get("mixed_use")),
        "width_mm": width_mm,
        "depth_mm": depth_mm,
        "front_setback_mm": front_sb,
        "rear_setback_mm": rear_sb,
        "floors": floors,
        "ground_height_mm": int(prof.get("ground_height_mm") or 3600),
        "upper_height_mm": int(prof.get("upper_height_mm") or 3400),
        "palette": pal,
        "storey_plans": storey_plans,
        "house_type_id": hid,
        "house_type_label": prof["label_vi"],
        "target_budget_m": target_budget_m,
        "style_label": style,
        "purpose_label": purpose,
        "bedrooms": bedrooms,
        "subsystems": [
            "power_lighting_core",
            "plumbing_drain_core",
            "hvac_exhaust",
            "fire_alarm_exit",
            "elv_network_cctv",
            "lightning_earthing",
        ],
    }
    return hid, program


_HEX_RE = re.compile(r"^#[0-9a-fA-F]{6}$")


def _synthesize_with_ai_planner(
    flat: dict,
    hid: str,
    program: dict,
    brief: str,
    progress_cb=None,
    vlm_image: dict | None = None,
    cv_info: dict | None = None,
) -> dict | None:
    """Run 2-phase architectural style & component analysis followed by 3D build planning."""
    from .. import model_registry
    from . import aa_style_planner

    mc = model_registry.load_model_config()
    roles = mc.get("roles") or {}
    planner_prov = str((roles.get("planner") or {}).get("provider") or "auto").strip()
    vision_role = roles.get("vision") or {}
    vision_active = bool(vlm_image and vision_role.get("enabled", True) and str(vision_role.get("provider") or "auto") not in ("cv_only", "off", "nlp_rules"))
    if planner_prov in ("off", "nlp_rules") and not vision_active:
        return None

    tpl_in = flat.get("selectedDesignTemplate") if isinstance(flat.get("selectedDesignTemplate"), dict) else {}
    custom_facade_spec = (
        tpl_in.get("customFacadeSpec")
        if isinstance(tpl_in.get("customFacadeSpec"), dict)
        else (flat.get("customFacadeSpec") if isinstance(flat.get("customFacadeSpec"), dict) else None)
    )
    return aa_style_planner.run_two_phase_style_and_build_plan(
        flat,
        hid,
        program,
        brief,
        vlm_image=vlm_image,
        cv_info=cv_info,
        custom_facade_spec=custom_facade_spec,
        progress_cb=progress_cb,
    )


def _apply_ai_synthesis_to_program_and_flat(
    ai_syn: dict,
    program: dict,
    flat: dict,
    hid: str,
) -> dict:
    """Merge 2-phase AI style analysis & 3D build plan into `program` and a shallow-cloned `flat`."""
    if not isinstance(ai_syn, dict):
        return flat
    out_flat = copy.deepcopy(flat)
    build_plan = ai_syn.get("build_plan") if isinstance(ai_syn.get("build_plan"), dict) else {}
    pal = (build_plan.get("palette") if isinstance(build_plan.get("palette"), dict) else None) or ai_syn.get("palette") or {}
    if isinstance(pal, dict) and pal:
        program["palette"] = {**(program.get("palette") or {}), **pal}
        p_mats = out_flat.setdefault("studioPartMaterials", {})
        if isinstance(p_mats, dict):
            if pal.get("wall_hex") and "walls" not in p_mats:
                p_mats["walls"] = {"colorHex": pal["wall_hex"], "materialId": "paint-pearl"}
            if pal.get("wood_hex") and "facade" not in p_mats:
                p_mats["facade"] = {"colorHex": pal["wood_hex"], "materialId": "wood-oak"}
            if pal.get("soffit_hex") and "soffit" not in p_mats:
                p_mats["soffit"] = {"colorHex": pal["soffit_hex"], "materialId": "wood-oak"}
            if pal.get("roof_hex") and "roof" not in p_mats:
                p_mats["roof"] = {"colorHex": pal["roof_hex"], "materialId": "stone-slate"}
            if pal.get("frame_hex") and "gateFence" not in p_mats:
                p_mats["gateFence"] = {"colorHex": pal["frame_hex"], "materialId": "metal-titanium"}
            if pal.get("cornice_hex") and "cornice" not in p_mats:
                p_mats["cornice"] = {"colorHex": pal["cornice_hex"], "materialId": "stone-travertine"}
            if pal.get("stone_hex") and "plinth" not in p_mats:
                p_mats["plinth"] = {"colorHex": pal["stone_hex"], "materialId": "stone-slate"}
            if pal.get("trim_hex") and "balcony" not in p_mats:
                p_mats["balcony"] = {"colorHex": pal["trim_hex"], "materialId": "stone-travertine"}

    ext_out = out_flat.setdefault("exterior", {})
    if isinstance(ext_out, dict):
        roof_cfg = build_plan.get("roof") if isinstance(build_plan.get("roof"), dict) else {}
        rk = str(roof_cfg.get("roof_kind") or ai_syn.get("roof_kind") or "").lower()
        if rk and not str(ext_out.get("roofKind") or "").strip():
            ext_out["roofKind"] = rk
        if rk and not str(ext_out.get("roofType") or "").strip():
            rk_labels = {
                "japanese": "Mái Nhật dốc nhẹ",
                "thai": "Mái Thái chữ A",
                "gable": "Mái ngói dốc",
                "mansard": "Mái Mansard Tân cổ điển",
                "pergola": "Mái bằng giàn Pergola",
                "flat": "Mái bằng hiện đại",
            }
            ext_out["roofType"] = rk_labels.get(rk, "Mái bằng hiện đại")
        fc = build_plan.get("facade_components") if isinstance(build_plan.get("facade_components"), dict) else {}
        if fc.get("railing_style") and not str(ext_out.get("railingType") or "").strip():
            ext_out["railingType"] = fc["railing_style"]
        if fc.get("window_style") and not str(ext_out.get("windowStyle") or "").strip():
            ext_out["windowStyle"] = fc["window_style"]
        if fc.get("gate_style") and not str(ext_out.get("gateStyle") or "").strip():
            ext_out["gateStyle"] = fc["gate_style"]
        ls = build_plan.get("landscape") if isinstance(build_plan.get("landscape"), dict) else {}
        if ls.get("has_pool") and "hasPool" not in ext_out:
            ext_out["hasPool"] = True

    if ai_syn.get("style_label_vi"):
        program["style_label"] = ai_syn["style_label_vi"]
    if ai_syn.get("design_title_vi"):
        out_flat.setdefault("projectTitle", ai_syn["design_title_vi"])
    if isinstance(ai_syn.get("build_plan"), dict):
        out_flat["_build_plan"] = ai_syn["build_plan"]
    if isinstance(ai_syn.get("visual_analysis"), dict):
        out_flat["_visual_analysis"] = ai_syn["visual_analysis"]
    return out_flat


def _persist_uploaded_reference_images(project_dir: str, payload: dict) -> list[dict[str, Any]]:
    """Decode uploaded dataUrl reference images (or copy valid local paths) into `<project_dir>/inputs/`."""
    inputs_dir = os.path.join(project_dir, "inputs")
    os.makedirs(inputs_dir, exist_ok=True)
    manifest_path = os.path.join(inputs_dir, "reference_manifest.json")

    raw_items = payload.get("referenceImages")
    if not isinstance(raw_items, list) or not raw_items:
        atts = payload.get("attachments")
        if isinstance(atts, list):
            raw_items = [a for a in atts if isinstance(a, dict) and (a.get("dataUrl") or a.get("path"))]
    if not isinstance(raw_items, list) or not raw_items:
        if os.path.isfile(manifest_path):
            try:
                with open(manifest_path, "r", encoding="utf-8") as mf:
                    existing = json.load(mf) or {}
                imgs = existing.get("images") or []
                return [im for im in imgs if isinstance(im, dict) and os.path.isfile(str(im.get("path") or ""))]
            except Exception:
                return []
        return []

    saved: list[dict[str, Any]] = []
    for old_fn in os.listdir(inputs_dir):
        if old_fn.startswith("user_ref_") and old_fn.lower().endswith((".jpg", ".jpeg", ".png", ".webp")):
            try:
                os.remove(os.path.join(inputs_dir, old_fn))
            except OSError:
                pass

    for idx, item in enumerate(raw_items[:8], start=1):
        if not isinstance(item, dict):
            continue
        role = str(item.get("role") or ("exterior" if idx == 1 else "interior" if idx == 2 else "floorplan_cutaway" if idx == 3 else "reference")).strip()
        role_slug = re.sub(r"[^a-z0-9_-]+", "_", role.lower()).strip("_") or "ref"
        orig_name = str(item.get("name") or f"{role_slug}_{idx}.jpg").strip()
        data_url = str(item.get("dataUrl") or "").strip()
        src_path = str(item.get("path") or "").strip()

        ext = ".jpg"
        out_bytes: bytes | None = None
        if data_url.startswith("data:image/"):
            m = re.match(r"^data:image/([a-zA-Z0-9.+-]+);base64,(.+)$", data_url, flags=re.DOTALL)
            if m:
                mime_sub = m.group(1).lower()
                ext = ".png" if "png" in mime_sub else (".webp" if "webp" in mime_sub else ".jpg")
                try:
                    out_bytes = base64.b64decode(m.group(2), validate=False)
                except Exception:
                    out_bytes = None
        elif src_path and os.path.isfile(src_path):
            ext = os.path.splitext(src_path)[1].lower() or ".jpg"
            if ext not in (".jpg", ".jpeg", ".png", ".webp"):
                ext = ".jpg"
            try:
                with open(src_path, "rb") as sf:
                    out_bytes = sf.read()
            except OSError:
                out_bytes = None

        if not out_bytes:
            continue
        filename = f"user_ref_{idx:02d}_{role_slug}{ext}"
        out_path = os.path.abspath(os.path.join(inputs_dir, filename))
        with open(out_path, "wb") as df:
            df.write(out_bytes)
        saved.append({
            "index": idx,
            "role": role,
            "name": orig_name,
            "filename": filename,
            "path": out_path,
            "bytes": len(out_bytes),
        })

    if saved:
        with open(manifest_path, "w", encoding="utf-8") as mf:
            json.dump({"count": len(saved), "images": saved}, mf, ensure_ascii=False, indent=2)
    return saved


def upsert_ui_design_project(
    projects_root: str,
    payload: dict,
    *,
    build_3d: bool = True,
    use_ai: bool = False,
    progress_cb=None,
) -> dict[str, Any]:
    """Create or update an `ai_architect` backend project from the clean original UI payload."""
    from ..pipelines import registry as PR

    if callable(progress_cb):
        progress_cb("init", 8, "Đang khởi tạo hồ sơ kỹ thuật khu đất...")

    flat = _flatten_payload(payload)
    hid, program = build_program_params_for_house_type(flat)

    explicit_pid = str(flat.get("cadfabricProjectId") or "").strip()
    if explicit_pid:
        slug = _slugify(explicit_pid)
    else:
        code_hint = str(flat.get("projectCode") or "").strip()
        if code_hint:
            slug = _slugify(f"aa-{code_hint}")
        else:
            slug = _slugify(f"{hid}-{program['name']}")

    os.makedirs(os.path.abspath(projects_root), exist_ok=True)
    project_dir = os.path.join(os.path.abspath(projects_root), slug)
    rev = str(flat.get("rev") or "rev1").strip() or "rev1"
    is_new = not os.path.isfile(os.path.join(project_dir, "pipeline.json"))

    os.makedirs(os.path.join(project_dir, "inputs"), exist_ok=True)
    saved_refs = _persist_uploaded_reference_images(project_dir, payload if isinstance(payload, dict) else flat)
    has_approved_contract = False
    if isinstance(payload, dict):
        if isinstance(payload.get("feasibilityDecision"), dict) and payload["feasibilityDecision"].get("approved"):
            with open(os.path.join(project_dir, "inputs", "feasibility_decision.json"), "w", encoding="utf-8") as fdf:
                json.dump(payload["feasibilityDecision"], fdf, ensure_ascii=False, indent=2)
        if isinstance(payload.get("feasibilityReport"), dict):
            with open(os.path.join(project_dir, "inputs", "reference_feasibility_report.json"), "w", encoding="utf-8") as frf:
                json.dump(payload["feasibilityReport"], frf, ensure_ascii=False, indent=2)
        if isinstance(payload.get("approvedSpatialContract"), dict) and payload["approvedSpatialContract"].get("rooms"):
            sc_out = dict(payload["approvedSpatialContract"])
            sc_out["reconciled"] = True
            with open(os.path.join(project_dir, "inputs", "spatial_layout_contract.json"), "w", encoding="utf-8") as scf:
                json.dump(sc_out, scf, ensure_ascii=False, indent=2)
            has_approved_contract = True
        p2d = str(payload.get("plan2dDataUrl") or "").strip()
        if p2d.startswith("data:image/") and "," in p2d:
            try:
                import base64 as _b64
                _, b64_s = p2d.split(",", 1)
                with open(os.path.join(project_dir, "inputs", "concept_2d_plan_approved.png"), "wb") as pf:
                    pf.write(_b64.b64decode(b64_s))
            except Exception:
                pass
        s2d = str(payload.get("section2dDataUrl") or "").strip()
        if s2d.startswith("data:image/") and "," in s2d:
            try:
                import base64 as _b64
                _, b64_sec = s2d.split(",", 1)
                with open(os.path.join(project_dir, "inputs", "concept_2d_section_approved.png"), "wb") as sf:
                    sf.write(_b64.b64decode(b64_sec))
            except Exception:
                pass
        c3d = str(payload.get("concept3dDataUrl") or "").strip()
        if c3d.startswith("data:image/") and "," in c3d:
            try:
                import base64 as _b64
                _, b64_c3d = c3d.split(",", 1)
                with open(os.path.join(project_dir, "inputs", "concept_3d_approved.png"), "wb") as c3f:
                    c3f.write(_b64.b64decode(b64_c3d))
            except Exception:
                pass
        if isinstance(payload.get("conceptConsultation"), dict):
            try:
                with open(os.path.join(project_dir, "inputs", "concept_consultation.json"), "w", encoding="utf-8") as ccf:
                    json.dump(payload["conceptConsultation"], ccf, ensure_ascii=False, indent=2)
            except Exception:
                pass
    if is_new:
        PR.select(project_dir, "ai_architect")
        prof_reg = PR.get("ai_architect")
        shutil.copyfile(prof_reg.base_steps, os.path.join(project_dir, prof_reg.flow_file))

    brief_parts = [
        str(
            flat.get("customPrompt")
            or flat.get("prompt")
            or f"{program['name']} — {HOUSE_TYPE_PROFILES[hid]['label_vi']}, Đất {program['width_mm']/1000:g}×{program['depth_mm']/1000:g}m, "
            f"{program['floors']} tầng, {program['bedrooms']} phòng ngủ, phong cách {program['style_label']}, ngân sách ~{program['target_budget_m']:g} triệu."
        )
    ]
    if isinstance(payload, dict):
        cc_in = payload.get("conceptConsultation") if isinstance(payload.get("conceptConsultation"), dict) else {}
        applied_vi = [str(x).strip() for x in (cc_in.get("lastAppliedChanges") or []) if str(x).strip()]
        if applied_vi:
            brief_parts.append("Tùy biến chất liệu/kiểu dáng đã chốt cùng LLM: " + "; ".join(applied_vi))
        intr_brief = payload.get("interior") if isinstance(payload.get("interior"), dict) else {}
        if intr_brief.get("toneLabel") or intr_brief.get("primaryMaterial"):
            brief_parts.append(
                f"Định hướng Nội thất: {intr_brief.get('toneLabel') or intr_brief.get('style') or ''} · "
                f"{intr_brief.get('primaryMaterial') or intr_brief.get('materialSummary') or ''} · "
                f"{intr_brief.get('lightingLabel') or ''}"
            )
    brief = "\n".join(p for p in brief_parts if p.strip())
    with open(os.path.join(project_dir, "inputs", "brief.txt"), "w", encoding="utf-8") as f:
        f.write(brief + "\n")

    rdir = os.path.join(project_dir, "revisions", rev)
    os.makedirs(rdir, exist_ok=True)

    tpl_in = flat.get("selectedDesignTemplate") if isinstance(flat.get("selectedDesignTemplate"), dict) else {}
    ext_in = flat.get("exterior") if isinstance(flat.get("exterior"), dict) else {}
    ref_url = str(ext_in.get("previewImageUrl") or tpl_in.get("imageUrl") or flat.get("previewImageUrl") or "")
    asset_path = saved_refs[0]["path"] if saved_refs else aa_template_3d.resolve_builtin_web_asset_path(ref_url)
    cv_info = aa_template_3d.analyze_reference_image_cv(asset_path)
    flat["_cv_info"] = cv_info

    ai_syn: dict | None = None
    custom_fspec = tpl_in.get("customFacadeSpec") if isinstance(tpl_in.get("customFacadeSpec"), dict) else (
        flat.get("customFacadeSpec") if isinstance(flat.get("customFacadeSpec"), dict) else None
    )

    layout_exec: concurrent.futures.ThreadPoolExecutor | None = None
    layout_future: concurrent.futures.Future | None = None
    if use_ai and saved_refs and not payload.get("floorplan") and not has_approved_contract:
        fp_ref = next(
            (im for im in saved_refs if str(im.get("role") or "").lower() in ("floorplan", "floorplan_cutaway") and os.path.isfile(str(im.get("path") or ""))),
            None,
        )
        if fp_ref:
            from . import multimodal_bim_pipeline as mbp
            w_m_sync = float(program["width_mm"]) / 1000.0
            d_m_sync = float(program["depth_mm"]) / 1000.0
            layout_exec = concurrent.futures.ThreadPoolExecutor(max_workers=1)
            layout_future = layout_exec.submit(
                mbp.extract_spatial_layout_contract,
                saved_refs,
                w_m_sync,
                d_m_sync,
                floors=int(program["floors"]),
                out_path=os.path.join(project_dir, "inputs", "spatial_layout_contract.json"),
                timeout_s=95,
            )

    if use_ai:
        try:
            vlm_img = aa_template_3d.load_reference_image_for_vlm(asset_path)
            ai_syn = _synthesize_with_ai_planner(
                flat,
                hid,
                program,
                brief,
                progress_cb=progress_cb,
                vlm_image=vlm_img,
                cv_info=cv_info,
            )
        except Exception:
            if layout_exec is not None:
                layout_exec.shutdown(wait=False)
            raise
    elif custom_fspec:
        from . import aa_style_planner
        vis = aa_style_planner.build_deterministic_visual_analysis(cv_info, custom_fspec, flat, hid)
        bplan = aa_style_planner.build_deterministic_build_plan(vis, flat, hid, program, brief)
        ai_syn = {
            "pipeline_version": 2,
            "design_title_vi": bplan["design_title_vi"],
            "style_id": bplan["style_id"],
            "style_label_vi": bplan["style_label_vi"],
            "rationale_vi": bplan["rationale_vi"],
            "roof_kind": bplan["roof"]["roof_kind"],
            "roof_slope_deg": bplan["roof"]["slope_deg"],
            "has_pool": bplan["landscape"]["has_pool"],
            "palette": bplan["palette"],
            "detected_elements_vi": vis["detected_elements_vi"],
            "build_steps_vi": bplan["build_steps_vi"],
            "visual_analysis": vis,
            "build_plan": bplan,
            "model_used": vis["source"],
        }

    if ai_syn:
        flat = _apply_ai_synthesis_to_program_and_flat(ai_syn, program, flat, hid)
        flat["_ai_synthesis"] = ai_syn
        flat["_cv_info"] = cv_info
        with open(os.path.join(rdir, "ai_synthesis.json"), "w", encoding="utf-8") as f:
            json.dump(ai_syn, f, ensure_ascii=False, indent=2)

    tpl = flat.get("selectedDesignTemplate") if isinstance(flat.get("selectedDesignTemplate"), dict) else {}
    ext = flat.get("exterior") if isinstance(flat.get("exterior"), dict) else {}
    new_tpl_id = str(tpl.get("templateId") or flat.get("templateId") or ext.get("previewTemplateId") or "")
    ui_ctx_path = os.path.join(project_dir, "inputs", "ui_design_context.json")
    prev_tpl_id = ""
    if os.path.isfile(ui_ctx_path):
        try:
            with open(ui_ctx_path, "r", encoding="utf-8") as prev_f:
                prev_tpl_id = str((json.load(prev_f) or {}).get("templateId") or "")
        except Exception:
            prev_tpl_id = ""
    if not build_3d and prev_tpl_id and new_tpl_id and prev_tpl_id != new_tpl_id:
        stale_glb = os.path.join(rdir, "ai_architect", "building_standalone.glb")
        if os.path.isfile(stale_glb):
            try:
                os.remove(stale_glb)
            except OSError:
                pass
        if not ai_syn:
            stale_syn = os.path.join(rdir, "ai_synthesis.json")
            if os.path.isfile(stale_syn):
                try:
                    os.remove(stale_syn)
                except OSError:
                    pass
    ui_ctx = {
        "houseTypeId": hid,
        "houseTypeLabel": HOUSE_TYPE_PROFILES[hid]["label_vi"],
        "uiProjectCode": str(flat.get("projectCode") or slug.upper()),
        "projectTitle": program["name"],
        "templateId": new_tpl_id,
        "previewImageUrl": str(
            ext.get("previewImageUrl")
            or tpl.get("imageUrl")
            or flat.get("previewImageUrl")
            or ""
        ),
        "referenceImages": [{"index": im["index"], "role": im["role"], "filename": im["filename"]} for im in saved_refs],
        "updatedAt": int(time.time()),
    }
    with open(ui_ctx_path, "w", encoding="utf-8") as f:
        json.dump(ui_ctx, f, ensure_ascii=False, indent=2)

    if callable(progress_cb):
        progress_cb("bim_compile", 52, "Đang biên dịch mô hình OpenBIM, mặt bằng & dự toán QTO...")

    proj_code = re.sub(r"[^A-Z0-9-]", "", slug.upper())[:18] or "AA-PROJ"
    spec = compile_building_program_to_spec(program, project_id=proj_code)
    spec["schema_stage"] = "EXTERIOR_3D" if build_3d else "CONCEPT_SEED"
    spec["standalone_showcase"] = True
    spec["context"] = {"mode": "standalone"}
    spec["target_budget_m"] = program["target_budget_m"]
    if isinstance(payload, dict):
        if isinstance(payload.get("interior"), dict) and payload["interior"]:
            spec["ui_interior"] = payload["interior"]
        if isinstance(payload.get("conceptConsultation"), dict) and payload["conceptConsultation"]:
            spec["concept_consultation"] = payload["conceptConsultation"]
    spec = apply_template_architecture_to_spec(spec, flat, hid)
    spec = propagate_spec(spec)

    spath = os.path.join(rdir, "design_spec.json")
    with open(spath, "w", encoding="utf-8") as f:
        json.dump(spec, f, ensure_ascii=False, indent=2)

    full_spec, _ = E.load_spec(project_dir, rev)
    # Re-apply palette/facade/exterior_config after load_spec normalization so custom styles never drop
    full_spec = apply_template_architecture_to_spec(full_spec, flat, hid)
    full_spec = propagate_spec(full_spec)
    if saved_refs:
        full_spec["reference_images"] = [
            {"index": im["index"], "role": im["role"], "name": im["name"], "filename": im["filename"]}
            for im in saved_refs
        ]
    with open(spath, "w", encoding="utf-8") as f:
        json.dump(full_spec, f, ensure_ascii=False, indent=2)

    if layout_future is not None:
        try:
            from . import multimodal_bim_pipeline as mbp
            w_m_sync = float(program["width_mm"]) / 1000.0
            d_m_sync = float(program["depth_mm"]) / 1000.0
            contract = layout_future.result(timeout=105)
            extracted_rooms = (contract.get("rooms") or []) if isinstance(contract, dict) else []
            if extracted_rooms:
                mbp.apply_extracted_floorplan_to_project(
                    project_dir,
                    rev,
                    extracted_rooms,
                    site_width_m=w_m_sync,
                    site_length_m=d_m_sync,
                    floors=int(program["floors"]),
                    wall_openings=contract.get("wall_openings") if isinstance(contract, dict) else None,
                    interior_doors=contract.get("interior_doors") if isinstance(contract, dict) else None,
                    freeze_architecture=False,
                )
                full_spec, _ = E.load_spec(project_dir, rev)
                full_spec = propagate_spec(full_spec)
                if saved_refs:
                    full_spec["reference_images"] = [
                        {"index": im["index"], "role": im["role"], "name": im["name"], "filename": im["filename"]}
                        for im in saved_refs
                    ]
                with open(spath, "w", encoding="utf-8") as f:
                    json.dump(full_spec, f, ensure_ascii=False, indent=2)
        except Exception:
            pass
        finally:
            if layout_exec is not None:
                layout_exec.shutdown(wait=False)
    else:
        if layout_exec is not None:
            layout_exec.shutdown(wait=False)
        contract_p = os.path.join(project_dir, "inputs", "spatial_layout_contract.json")
        if os.path.isfile(contract_p):
            try:
                from . import multimodal_bim_pipeline as mbp
                mbp.sync_contract_to_openbim_spec(project_dir, rev, contract_path=contract_p, rebuild_bim=False)
            except Exception:
                pass

    try:
        from . import design_sanity_auditor, multimodal_bim_pipeline as mbp
        mbp.ensure_spatial_layout_contract(project_dir, rev)
        full_spec, _ = E.load_spec(project_dir, rev)
        full_spec = propagate_spec(full_spec)
        ds_fix = design_sanity_auditor.audit_design_sanity(full_spec, auto_repair=True)
        if ds_fix.get("repairedRooms"):
            full_spec = propagate_spec(full_spec)
        if saved_refs:
            full_spec["reference_images"] = [
                {"index": im["index"], "role": im["role"], "name": im["name"], "filename": im["filename"]}
                for im in saved_refs
            ]
        with open(spath, "w", encoding="utf-8") as f:
            json.dump(full_spec, f, ensure_ascii=False, indent=2)
    except Exception:
        pass

    qto = compute_project_qto(full_spec)
    est = estimate_project_cost(full_spec, qto)
    cost_dir = os.path.join(rdir, "cost")
    os.makedirs(cost_dir, exist_ok=True)
    with open(os.path.join(cost_dir, "areas.json"), "w", encoding="utf-8") as f:
        json.dump(qto.get("areas") or {}, f, ensure_ascii=False, indent=2)
    with open(os.path.join(cost_dir, "estimate.json"), "w", encoding="utf-8") as f:
        json.dump(est, f, ensure_ascii=False, indent=2)
    with open(os.path.join(cost_dir, "quick_estimate.json"), "w", encoding="utf-8") as f:
        json.dump(est.get("mode_1_quick_contract_m2_reference") or {}, f, ensure_ascii=False, indent=2)

    glb_info = None
    blender_built = False
    if build_3d:
        try:
            from .ifc_builder import compile_ifc4
            from . import openbim_handover
            build_dir = os.path.join(rdir, "build")
            os.makedirs(build_dir, exist_ok=True)
            compile_ifc4(full_spec, os.path.join(build_dir, "design.ifc"))
            openbim_handover.export_cobie_xlsx(full_spec, qto, os.path.join(cost_dir, "COBie_Handover.xlsx"))
            openbim_handover.export_technical_submittal_pdf(full_spec, qto, None, os.path.join(cost_dir, "Thuyet_Minh_Ky_Thuat_va_Submittal.pdf"))
            openbim_handover.export_bcfzip([], full_spec, os.path.join(build_dir, "QA_Issues.bcfzip"))
        except Exception:
            pass
        aa_dir = os.path.join(rdir, "ai_architect")
        os.makedirs(aa_dir, exist_ok=True)
        for stale_fn in os.listdir(aa_dir):
            if stale_fn.endswith(("_standalone.png", "_rerender.png")) or stale_fn == "00_hero_photoreal.png":
                try:
                    os.remove(os.path.join(aa_dir, stale_fn))
                except OSError:
                    pass
        glb_info = aa_glb_standalone.export_fast_standalone_glb(
            full_spec,
            os.path.join(aa_dir, "building_standalone.glb"),
        )
        try:
            from . import aa_blueprint_drawings
            aa_blueprint_drawings.export_blueprint_technical_drawings(project_dir, rev)
        except Exception:
            pass
        aa_steps._step_02_exterior_concept(project_dir, rev, {}, lambda _m: None)
        # Legacy aa_blender_viz & aa_style_planner 3D render loop retired;
        # Sovereign Agent-First Studio (`sovereign_agent_studio.py`) owns all photoreal 3D synthesis.
        blender_built = os.path.isfile(os.path.join(aa_dir, "building_standalone.glb"))

    if callable(progress_cb):
        progress_cb("finalize", 96, "Đã dựng xong mô hình 3D — chuẩn bị trình diễn trên Web!")

    return {
        "ok": True,
        "projectId": slug,
        "projectDir": project_dir,
        "rev": rev,
        "houseTypeId": hid,
        "schema_stage": full_spec.get("schema_stage") or "CONCEPT_SEED",
        "glb": glb_info,
        "blenderBuilt": blender_built,
        "aiSynthesis": ai_syn,
        "referenceImagesCount": len(saved_refs),
    }


def run_ui_workflow_stage(
    project_dir: str,
    rev: str,
    stage_id: int,
    payload: dict | None = None,
) -> dict[str, Any]:
    """Execute the real CadFabric backend step corresponding to UI stage 02–10."""
    p = payload or {}
    flat = _flatten_payload(p)
    sid = int(stage_id)
    log = lambda _m: None  # noqa: E731

    if sid <= 2:
        res = aa_steps.STEP_FUNCS["aa_02_exterior_concept"](project_dir, rev, p, log)
        return {"ok": True, "stageId": sid, "rev": rev, **res}

    if sid == 3:
        from . import budget_autofit
        tier_id = str(flat.get("tierId") or ((flat.get("budget") or {}).get("tierId")) or "standard")
        target_m = float(flat.get("targetBudgetM") or 0)
        res = budget_autofit.simulate_and_autofit_budget(
            project_dir,
            rev,
            tier_id=tier_id,
            target_budget_m=target_m,
            auto_fit=False,
            apply=True,
        )
        return {"ok": True, "stageId": 3, "rev": rev, "simulation": res}

    if sid == 4:
        fp = flat.get("floorplan")
        if isinstance(fp, dict) and fp.get("floors"):
            from . import floorplan_sync
            res = floorplan_sync.sync_floorplan_2d_to_spec(project_dir, rev, fp, freeze_architecture=True)
        else:
            res = aa_steps.STEP_FUNCS["aa_04_floorplan_freeze"](project_dir, rev, p, log)
        return {"ok": True, "stageId": 4, "rev": rev, **res}

    if sid == 5:
        bim_params_in = flat.get("bimParams") or (flat.get("bim") or {}).get("params")
        if isinstance(bim_params_in, dict) and bim_params_in:
            from . import bim_params
            bim_params.apply_bim_parametric_sliders(project_dir, rev, bim_params_in, rebuild_ifc=False)
        res = aa_steps.STEP_FUNCS["aa_05_bim_parametric"](project_dir, rev, p, log)
        return {"ok": True, "stageId": 5, "rev": rev, **res}

    if sid == 6:
        res = aa_steps.STEP_FUNCS["aa_06_interior_studio"](project_dir, rev, p, log)
        return {"ok": True, "stageId": 6, "rev": rev, **res}

    if sid == 7:
        st_in = flat.get("structure") if isinstance(flat.get("structure"), dict) else {}
        if st_in:
            spec, spath = E.load_spec(project_dir, rev)
            ov = spec.setdefault("engineering_overrides", {}).setdefault("structure", {})
            if st_in.get("foundationType"):
                ov["foundation_type"] = str(st_in["foundationType"])
            if st_in.get("concreteGrade"):
                ov["concrete_grade"] = str(st_in["concreteGrade"])
            if st_in.get("steelGrade"):
                ov["steel_grade"] = str(st_in["steelGrade"])
            with open(spath, "w", encoding="utf-8") as f:
                json.dump(spec, f, ensure_ascii=False, indent=2)
        res = aa_steps.STEP_FUNCS["aa_07_structure_sync"](project_dir, rev, p, log)
        return {"ok": True, "stageId": 7, "rev": rev, **res}

    if sid == 8:
        res = aa_steps.STEP_FUNCS["aa_08_mep_coord"](project_dir, rev, p, log)
        return {"ok": True, "stageId": 8, "rev": rev, **res}

    if sid == 9:
        res = aa_steps.STEP_FUNCS["aa_09_boq_cost"](project_dir, rev, p, log)
        return {"ok": True, "stageId": 9, "rev": rev, **res}

    if sid >= 10:
        res = aa_steps.STEP_FUNCS["aa_10_handover"](project_dir, rev, p, log)
        return {"ok": True, "stageId": 10, "rev": rev, **res}

    return {"ok": True, "stageId": sid, "rev": rev}


def create_project_revision_snapshot(
    project_dir: str,
    source_rev: str = "rev1",
    label: str = "",
    by: str = "",
) -> dict[str, Any]:
    """Clone an existing revision directory (`rev1` -> `rev2`...) with custom revision metadata."""
    pdir = os.path.abspath(str(project_dir or "").strip())
    if not os.path.isdir(pdir):
        raise FileNotFoundError(f"Project directory not found: {pdir}")

    src_rev = str(source_rev or "rev1").strip() or "rev1"
    revs_root = os.path.join(pdir, "revisions")
    src_dir = os.path.join(revs_root, src_rev)
    if not os.path.isdir(src_dir):
        raise FileNotFoundError(f"Source revision directory not found: {src_dir}")

    max_num = 1
    if os.path.isdir(revs_root):
        for entry in os.listdir(revs_root):
            m = re.match(r"^rev(\d+)$", entry, flags=re.IGNORECASE)
            if m and os.path.isdir(os.path.join(revs_root, entry)):
                max_num = max(max_num, int(m.group(1)))

    next_rev = f"rev{max_num + 1}"
    dst_dir = os.path.join(revs_root, next_rev)
    shutil.copytree(
        src_dir,
        dst_dir,
        dirs_exist_ok=True,
        ignore=shutil.ignore_patterns("approvals.json", "flow", "decisions.json", "*.tmp"),
    )

    clean_label = str(label or "").strip() or f"Revision {next_rev.upper()}"
    spec_path = os.path.join(dst_dir, "design_spec.json")
    if os.path.isfile(spec_path):
        with open(spec_path, encoding="utf-8") as f:
            spec = json.load(f)
        spec["revision"] = next_rev
        if clean_label:
            spec["revision_label"] = clean_label
        _write_json(spec_path, spec)

    meta = {
        "rev": next_rev,
        "sourceRev": src_rev,
        "label": clean_label,
        "by": str(by or "").strip() or "AI Architect Web",
        "createdAt": int(time.time()),
    }
    _write_json(os.path.join(dst_dir, "revision_meta.json"), meta)

    return {
        "ok": True,
        "sourceRev": src_rev,
        "rev": next_rev,
        "label": clean_label,
    }
