"""Stage-aware Vietnamese natural language chat command parser & live BIM editor for AI Architect."""
import copy
import json
import os
import re
import unicodedata
from typing import Any

from . import aa_house_types, aa_steps, aa_style_planner, aa_template_3d, bim_params, budget_autofit, chat_edit, engine as E
from .cost_vn import estimate_project_cost, export_cost_deliverables
from .flow_io import _write_json
from .flow_locks import load_locks, locked_ops, set_lock
from .kit import chat_router
from .qto_engine import compute_project_qto
from .spec_schema import deterministic_ifc_guid


def _norm(s: str) -> str:
    t = unicodedata.normalize("NFD", str(s or "")).replace("đ", "d").replace("Đ", "D")
    return "".join(c for c in t if unicodedata.category(c) != "Mn").lower().strip()


_ACCENTED_COLOR_RULES: tuple[tuple[re.Pattern[str], tuple[str, str]], ...] = (
    (re.compile(r"(?:^|\W)(?:đỏ\s+đô|đỏ\s+rượu|đỏ\s+đậm)(?=$|\W)", re.IGNORECASE), ("#8E1C22", "đỏ đô")),
    (re.compile(r"(?:^|\W)(?:đỏ\s+gạch|đỏ\s+đất|đỏ\s+ngói)(?=$|\W)", re.IGNORECASE), ("#B83B2A", "đỏ gạch")),
    (re.compile(r"(?:^|\W)(?:đỏ\s+tươi|đỏ|red)(?=$|\W)", re.IGNORECASE), ("#D62828", "đỏ")),
    (re.compile(r"(?:^|\W)(?:xanh\s+dương|xanh\s+biển|xanh\s+lam|blue)(?=$|\W)", re.IGNORECASE), ("#2563EB", "xanh dương")),
    (re.compile(r"(?:^|\W)(?:xanh\s+navy|xanh\s+đậm|navy)(?=$|\W)", re.IGNORECASE), ("#1E3A5F", "xanh navy")),
    (re.compile(r"(?:^|\W)(?:xanh\s+lá|xanh\s+lục|xanh\s+ngọc)(?=$|\W)", re.IGNORECASE), ("#2E7D32", "xanh lá")),
    (re.compile(r"(?:^|\W)(?:màu\s+cam|cam\s+đất|orange)(?=$|\W)", re.IGNORECASE), ("#E06B2B", "cam")),
    (re.compile(r"(?:^|\W)(?:màu\s+hồng|hồng\s+phấn|pink)(?=$|\W)", re.IGNORECASE), ("#E58A9B", "hồng")),
    (re.compile(r"(?:^|\W)(?:màu\s+tím|purple)(?=$|\W)", re.IGNORECASE), ("#6B4E8A", "tím")),
)

_COLOR_MAP = [
    (("kem", "sua", "cream", "beige"), ("#F4EFE6", "kem sáng")),
    (("trang", "white", "ngoc trai"), ("#F7F5F0", "trắng ngọc trai")),
    (("xam", "ghi", "grey", "gray"), ("#9EA6B0", "xám hiện đại")),
    (("den", "than", "charcoal"), ("#2E343B", "đen than")),
    (("nau", "go", "walnut", "brown"), ("#7A5438", "nâu gỗ ấm")),
    (("vang", "gold", "champagne"), ("#D9BE8C", "vàng champagne")),
    (("xanh reu", "green", "sage"), ("#5E7866", "xanh rêu")),
]

_ALLOWED_CHAT_EDIT_OPS = {
    "set_part_material",
    "update_opening_group",
    "set_balcony_railing",
    "set_roof_type",
    "set_gate_style",
    "upsert_tree",
    "set_exterior_extras",
    "set_palette",
    "set_finish",
    "move_element",
    "remove_element",
    "add_fixture",
    "provide_lift",
    "provide_reception",
}

_ALLOWED_TIER_IDS = {"saving", "standard", "premium"}
_ALLOWED_GREENERY = {"minimal", "moderate", "lush"}
_ALLOWED_LOUVER_SIDES = {"left", "right", "both"}
_ALLOWED_SPACE_OPS = {
    "open_kitchen",
    "rename_space",
    "resize_space",
    "add_space",
    "remove_space",
    "resize_bed",
    "rearrange_furniture",
}

_BRAND_SANITIZE_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\bcadfabric\b", re.IGNORECASE), "AI Architect"),
    (re.compile(r"\bclaude(?:\s+(?:haiku|sonnet|opus)(?:\s+[0-9.]+)?)?\b", re.IGNORECASE), "AI"),
    (re.compile(r"\b(?:haiku|sonnet|opus|qwen(?:\s*[0-9.a-z-]+)?|gemini(?:\s*[0-9.a-z-]+)?|gpt[-\s]?[0-9a-z.-]+)\b", re.IGNORECASE), "AI"),
)

_ROOM_KIND_HINTS: tuple[tuple[tuple[str, ...], tuple[str, str]], ...] = (
    (("khach", "living"), ("living", "Phòng khách")),
    (("bep", "an", "kitchen", "dining"), ("kitchen_dining", "Bếp & Phòng ăn")),
    (("ngu master", "master"), ("bedroom", "Phòng ngủ Master")),
    (("ngu", "bedroom"), ("bedroom", "Phòng ngủ")),
    (("wc", "ve sinh", "tam", "toilet", "bath"), ("wc", "Phòng vệ sinh")),
    (("tho", "worship", "altar"), ("worship", "Phòng thờ")),
    (("lam viec", "office", "hoc", "study"), ("office", "Phòng làm việc")),
    (("gara", "garage", "xe"), ("garage", "Gara xe")),
    (("kho", "storage"), ("storage", "Phòng kho")),
    (("ban cong", "balcony"), ("balcony", "Ban công")),
    (("san thuong", "terrace"), ("terrace", "Sân thượng")),
    (("giat", "phoi"), ("laundry", "Phòng giặt phơi")),
)


def _clean_reply_branding(text: str) -> str:
    s = str(text or "").strip()
    if not s:
        return ""
    for pat, repl in _BRAND_SANITIZE_PATTERNS:
        s = pat.sub(repl, s)
    return re.sub(r"\s{2,}", " ", s).strip()


def _clamp_f(val: Any, lo: float, hi: float, default: float | None = None) -> float | None:
    try:
        v = float(val)
        return max(lo, min(hi, v))
    except (TypeError, ValueError):
        return default


def _infer_room_kind(name_or_hint: str) -> tuple[str, str]:
    n = _norm(name_or_hint)
    for kws, (kind, default_lbl) in _ROOM_KIND_HINTS:
        if any(k in n for k in kws):
            return kind, default_lbl
    return "bedroom", "Phòng chức năng"


def _parse_ops_from_vietnamese(message: str, spec: dict) -> tuple[list[dict], dict[str, Any]]:
    raw = str(message or "").strip()
    n = _norm(raw)
    ops: list[dict] = []
    extra: dict[str, Any] = {}
    plan_updates: dict[str, Any] = {}
    space_ops: list[dict[str, Any]] = []

    kit_calls = chat_router.parse_parametric_kit_from_text(raw, spec)
    kit_tools = {str(c.get("tool") or "") for c in kit_calls}
    has_kit_roof = "bim_build_vn_smart_roof" in kit_tools
    has_kit_louver = bool(kit_tools & {"bim_add_louver_system", "bim_remove_louver_system"})

    # 1. Roof type changes (skip legacy set_roof_type when VN Smart Roof kit handles mai_nhat/mai_thai/mansard)
    if not has_kit_roof:
        if "mai nhat" in n:
            ops.append({"op": "set_roof_type", "roof_type": "Mái Nhật", "roof_slope_deg": 28})
            plan_updates["roof_kind"] = "japanese"
            plan_updates["roof_slope_deg"] = 28
        elif "mai thai" in n:
            ops.append({"op": "set_roof_type", "roof_type": "Mái Thái", "roof_slope_deg": 35})
            plan_updates["roof_kind"] = "thai"
            plan_updates["roof_slope_deg"] = 35
        elif "mai bang" in n:
            ops.append({"op": "set_roof_type", "roof_type": "Mái bằng", "roof_slope_deg": 2})
            plan_updates["roof_kind"] = "flat"
            plan_updates["roof_slope_deg"] = 2
        elif "mai ngói" in raw.lower() or "mai ngoi" in n or "mai lech" in n or "mai chu a" in n:
            ops.append({"op": "set_roof_type", "roof_type": "Mái ngói dốc", "roof_slope_deg": 30})
            plan_updates["roof_kind"] = "gable"
            plan_updates["roof_slope_deg"] = 30
        elif "mansard" in n or "vuong mien" in n:
            ops.append({"op": "set_roof_type", "roof_type": "Mái Mansard", "roof_slope_deg": 32})
            plan_updates["roof_kind"] = "mansard"
            plan_updates["roof_slope_deg"] = 32

    # 2. Target part detection
    target_part = "walls"
    if any(k in n for k in ("mat tien", "facade", "op da", "gach the")) or ("lam go" in n and "bo lam go" not in n):
        target_part = "facade"
    elif any(k in n for k in ("cua chinh", "cua di", "cua go")):
        target_part = "mainDoor"
    elif "cua so" in n:
        target_part = "windows"
    elif "lan can" in n:
        target_part = "railing"
    elif "ban cong" in n:
        target_part = "balcony"
    elif re.search(r"(?:^|\W)(?:cong|hang rao)(?:$|\W)", n) and not any(k in n for k in ("bo cong", "goc cong", "uon cong")):
        target_part = "gateFence"
    elif re.search(r"(?:^|\W)san vuon(?:$|\W)", n):
        target_part = "garden"
    elif ("mai" in n or "ngoi" in n) and not ops:
        target_part = "roof"

    # 3. Element lock / unlock commands
    if "mo khoa" in n:
        extra["lock_cmd"] = {"elementId": target_part, "locked": False}
    elif "khoa " in n or n.startswith("khoa"):
        extra["lock_cmd"] = {"elementId": target_part, "locked": True}

    # 4. Pool & Pergola features
    if any(k in n for k in ("bo ho boi", "xoa ho boi", "bo be boi", "xoa be boi")):
        extra["has_pool"] = False
    elif any(k in n for k in ("them ho boi", "them be boi", "co ho boi")):
        extra["has_pool"] = True

    if any(k in n for k in ("bo pergola", "xoa pergola", "bo gian hoa")):
        extra["has_pergola"] = False
        plan_updates["has_pergola"] = False
    elif any(k in n for k in ("them pergola", "gian hoa", "mai kinh")):
        extra["has_pergola"] = True
        plan_updates["has_pergola"] = True

    # 5. Storey count (e.g. "tang len 4 tang", "len 3 tang", "doi thanh 2 tang", "them 1 tang")
    cur_floors = max(1, len([s for s in (spec.get("storeys") or []) if not s.get("is_roof")]) or 2)
    m_fl = re.search(r"(?:tang len|doi thanh|len|xuong|con|thanh)\s*(\d)\s*tang", n)
    if m_fl:
        extra["target_floors"] = max(1, min(6, int(m_fl.group(1))))
    elif "them 1 tang" in n or "len them 1 tang" in n:
        extra["target_floors"] = min(6, cur_floors + 1)
    elif "giam 1 tang" in n or "bot 1 tang" in n:
        extra["target_floors"] = max(1, cur_floors - 1)

    # 6. Color / Material detection (check accent-sensitive hues like "đỏ" before accent-stripped map)
    raw_nfc_low = unicodedata.normalize("NFC", raw).lower()
    matched_color = None
    for pat, pair in _ACCENTED_COLOR_RULES:
        if pat.search(raw_nfc_low):
            matched_color = pair
            break
    if not matched_color:
        for kws, pair in _COLOR_MAP:
            if any(k in n for k in kws):
                matched_color = pair
                break
    if matched_color and not (has_kit_roof and target_part == "roof") and not (has_kit_louver and target_part == "facade" and not any(k in n for k in ("son ", "mau tuong", "op da", "gach the"))):
        hex_code, lbl = matched_color
        ops.append({"op": "set_part_material", "part_id": target_part, "hex": hex_code})
        extra["color_label"] = lbl

    if "op da" in n or "da tu nhien" in n or "marble" in n:
        ops.append({"op": "set_part_material", "part_id": "facade", "materialId": "stone-marble-white", "hex": "#F1ECE1"})
    elif "gach the" in n:
        ops.append({"op": "set_part_material", "part_id": "facade", "materialId": "brick-warm", "hex": "#B45C46"})
    elif not has_kit_louver and ("lam go" in n or "go nhua" in n) and not any(b in n for b in ("bo lam go", "xoa lam go", "khong lam go")):
        ops.append({"op": "set_part_material", "part_id": "facade", "materialId": "wood-teak-slat", "hex": "#A97448"})
        plan_updates["has_wood_louvers"] = True
    elif "cua go" in n:
        ops.append({"op": "update_opening_group", "group": "mainDoor", "material": "Gỗ tự nhiên"})
        ops.append({"op": "set_part_material", "part_id": "mainDoor", "materialId": "wood-walnut", "hex": "#6E4A32"})

    if "lan can kinh" in n:
        ops.append({"op": "set_balcony_railing", "railing_type": "glass"})
        plan_updates["railing_style"] = "glass"
    elif "lan can sat" in n:
        ops.append({"op": "set_balcony_railing", "railing_type": "iron-bars"})
        plan_updates["railing_style"] = "iron"
    elif "lan can go" in n:
        ops.append({"op": "set_balcony_railing", "railing_type": "wood-slats"})
        plan_updates["railing_style"] = "iron"
    elif any(k in n for k in ("con tien", "luc binh", "balustrade")):
        ops.append({"op": "set_balcony_railing", "railing_type": "balustrade"})
        plan_updates["railing_style"] = "balustrade"

    m_bal = re.search(r"ban cong(?:[^0-9]{0,14})(\d+(?:[.,]\d+)?)\s*m", n)
    if m_bal:
        b_depth = _clamp_f(m_bal.group(1).replace(",", "."), 0.5, 2.8)
        if b_depth is not None:
            ops.append({"op": "set_balcony_railing", "balcony_depth_m": round(b_depth, 2)})

    # 7. Window count & style edits
    if "them cua so" in n or "mo them cua so" in n:
        cur_w = int(((spec.get("exterior_config") or {}).get("window_count")) or 3)
        ops.append({"op": "update_opening_group", "group": "windows", "count": min(6, cur_w + 1)})
    elif "bot cua so" in n or "xoa cua so" in n:
        cur_w = int(((spec.get("exterior_config") or {}).get("window_count")) or 3)
        ops.append({"op": "update_opening_group", "group": "windows", "count": max(1, cur_w - 1)})

    if any(k in n for k in ("kinh toan canh", "cua kinh lon", "panoramic")):
        plan_updates["window_style"] = "panoramic"
        plan_updates["french_grid"] = False
    elif any(k in n for k in ("chia o", "french grid", "o kinh co dien")):
        plan_updates["window_style"] = "french_grid"
        plan_updates["french_grid"] = True

    # 8. Parametric floor height (e.g. "tang 1 cao 4.2m", "tang chieu cao tang 1 len 3.9m", or "chieu cao tang 3.6m")
    m_g = re.search(r"tang\s*1\s*(?:cao|len|thanh|tang\s*len)\s*(?:len\s*)?(\d+(?:[.,]\d+)?)", n)
    if m_g:
        val = float(m_g.group(1).replace(",", "."))
        if 2.4 <= val <= 6.0:
            extra["bim_params"] = {"groundFloorHeight": round(val, 2)}
    elif not re.search(r"tang\s*1\b", n):
        m_f = re.search(r"(?:chieu cao\s+(?:cac\s+)?tang|cac tang\s+(?:cao|len)|tang tren\s+(?:cao|len))\s*(?:len\s*)?(\d+(?:[.,]\d+)?)", n)
        if m_f:
            val = float(m_f.group(1).replace(",", "."))
            if 2.4 <= val <= 5.5:
                extra["bim_params"] = {"floorHeight": round(val, 2)}

    # 9. Architectural style & facade details (3D plan_updates)
    style_checks = (
        (("tan co dien", "neoclassic", "co dien"), "tan_co_dien"),
        (("indochine", "dong duong"), "indochine"),
        (("nhiet doi", "tropical"), "nhiet_doi"),
        (("nhat ban", "phong cach nhat", "zen"), "nhat_ban"),
        (("toi gian", "minimalist"), "toi_gian"),
        (("dia trung hai", "mediterranean"), "dia_trung_hai"),
        (("cong nghiep", "industrial"), "cong_nghiep"),
    )
    for kws, sid in style_checks:
        if any(k in n for k in kws):
            plan_updates["style_id"] = sid
            break
    if "style_id" not in plan_updates and any(k in n for k in ("phong cach hien dai", "kieu hien dai", "sang hien dai")):
        plan_updates["style_id"] = "hien_dai"

    if any(k in n for k in ("bo vom", "xoa vom", "khong vom", "bo cua vom")):
        plan_updates["has_arches"] = False
    elif any(k in n for k in ("cua vom", "them vom", "o vom", "vom cong")):
        plan_updates["has_arches"] = True
        plan_updates["window_style"] = "arched_classic"

    if any(k in n for k in ("bo phao chi", "xoa phao chi", "khong phao chi")):
        plan_updates["has_cornices"] = False
    elif any(k in n for k in ("phao chi", "go chi", "chi noi")):
        plan_updates["has_cornices"] = True
        plan_updates["has_pilasters"] = True

    if any(k in n for k in ("bo cot", "xoa cot", "khong cot")):
        plan_updates["portico_columns"] = "none"
    elif any(k in n for k in ("cot tron", "cot co dien")):
        plan_updates["portico_columns"] = "round_classical"
    elif "cot vuong" in n:
        plan_updates["portico_columns"] = "square_modern"
    elif "cot thong tang" in n:
        plan_updates["portico_columns"] = "double_height"

    if any(k in n for k in ("bo mai che", "bo mai don", "xoa mai che", "xoa mai don")):
        plan_updates["has_canopy"] = False
    elif any(k in n for k in ("mai don", "mai che", "mai hien", "them mai che")):
        plan_updates["has_canopy"] = True

    if not has_kit_louver:
        if any(k in n for k in ("bo lam go", "xoa lam go", "bo lam che", "xoa lam che")):
            plan_updates["has_wood_louvers"] = False
        elif any(k in n for k in ("them lam go", "lam che nang")):
            plan_updates["has_wood_louvers"] = True

    if any(k in n for k in ("bo goc cong", "xoa bo cong", "vuong vuc")):
        plan_updates["curved_corners"] = False
    elif any(k in n for k in ("bo cong", "bo tron", "goc cong")):
        plan_updates["curved_corners"] = True

    if any(k in n for k in ("them cay", "trong them cay", "bo sung cay")):
        ops.append({"op": "upsert_tree", "action": "add"})
    elif any(k in n for k in ("bo cay", "xoa cay", "bot cay")):
        ops.append({"op": "upsert_tree", "action": "remove"})

    # 10. 2D Floorplan space ops (deterministic baseline)
    if any(k in n for k in ("bep lien thong", "khong gian mo", "bo vach ngan bep", "noi phong khach va bep")):
        space_ops.append({"op": "open_kitchen"})

    m_ren = re.search(r"(?:đổi|đặt)\s+tên\s+(?:phòng\s+)?(.+?)\s+(?:thành|là)\s+(.+?)(?:[,.!?;]|$)", raw, re.IGNORECASE)
    if m_ren:
        src_q = m_ren.group(1).strip()
        new_lbl = m_ren.group(2).strip()[:48]
        if src_q and new_lbl:
            space_ops.append({"op": "rename_space", "query": src_q, "new_name": new_lbl})

    m_res_add = re.search(r"(?:mở rộng|nới rộng)\s+(?:phòng\s+)?(.+?)\s+(?:thêm|lên)\s*(\d+(?:[.,]\d+)?)\s*m", raw, re.IGNORECASE)
    if m_res_add:
        dm = _clamp_f(m_res_add.group(2).replace(",", "."), 0.3, 6.0)
        if dm is not None:
            space_ops.append({"op": "resize_space", "query": m_res_add.group(1).strip(), "delta_m": dm})
    else:
        m_res_sub = re.search(r"(?:thu nhỏ|thu hẹp)\s+(?:phòng\s+)?(.+?)\s+(?:bớt|đi|xuống)?\s*(\d+(?:[.,]\d+)?)\s*m", raw, re.IGNORECASE)
        if m_res_sub:
            dm = _clamp_f(m_res_sub.group(2).replace(",", "."), 0.3, 4.0)
            if dm is not None:
                space_ops.append({"op": "resize_space", "query": m_res_sub.group(1).strip(), "delta_m": -dm})

    m_add_room = re.search(
        r"(?:thêm|tạo|bố trí)\s+(?:một\s+|1\s+)?((?:phòng\s+|ban công|sân thượng|gara|nhà vệ sinh|wc)[^\d,.!?;]*?)(?:\s+(?:ở|tại)?\s*tầng\s*(\d))?(?:[,.!?;]|$)",
        raw,
        re.IGNORECASE,
    )
    if m_add_room and not any(k in n for k in ("them 1 tang", "them cua so", "them ho boi", "them pergola", "them cay")):
        r_name = re.sub(r"\s+", " ", m_add_room.group(1)).strip()
        r_fl = int(m_add_room.group(2)) if m_add_room.group(2) else 1
        kind, def_lbl = _infer_room_kind(r_name)
        space_ops.append({
            "op": "add_space",
            "storey_id": f"F{max(1, min(6, r_fl))}",
            "name": r_name[:40] if len(r_name) >= 3 else def_lbl,
            "kind": kind,
        })

    m_rem_room = re.search(
        r"(?:bỏ|xóa|xoá)\s+(?:phòng\s+([^\d,.!?;]+?))(?:\s+(?:ở|tại)?\s*tầng\s*(\d))?(?:[,.!?;]|$)",
        raw,
        re.IGNORECASE,
    )
    if m_rem_room:
        r_name = m_rem_room.group(1).strip()
        r_fl = int(m_rem_room.group(2)) if m_rem_room.group(2) else None
        if r_name:
            space_ops.append({
                "op": "remove_space",
                "query": r_name,
                **({"storey_id": f"F{r_fl}"} if r_fl else {}),
            })

    # 10b. Spatial layout & furniture smart commands
    if any(k in n for k in ("tu sua loi mat bang", "sua loi noi that", "sua giuong xuyen tuong", "sua bon cau", "chuan hoa noi that")):
        extra["spatial_repair"] = True

    m_bed_sz = re.search(
        r"(?:đổi|thay|chuyển|đặt)\s+giường(?:\s+(?:ở|tại|trong)?\s*(?:phòng\s+)?)?(.+?)?\s+(?:sang|thành|lên|xuống|=)\s*(1[.,][268])\s*m",
        raw,
        re.IGNORECASE,
    )
    if m_bed_sz:
        sz_num = float(m_bed_sz.group(2).replace(",", "."))
        target_sku = "FURN-BED-SINGLE-1200" if sz_num <= 1.3 else ("FURN-BED-QUEEN-1600" if sz_num <= 1.65 else "FURN-BED-DOUBLE-1800")
        fl_m = re.search(r"tầng\s*(\d)", raw, re.IGNORECASE)
        space_ops.append({
            "op": "resize_bed",
            "sku": target_sku,
            "query": str(m_bed_sz.group(1) or "").strip(),
            **({"storey_id": f"F{fl_m.group(1)}"} if fl_m else {}),
        })

    m_rearr = re.search(
        r"(?:sắp xếp lại|bố trí lại|tối ưu)\s+nội thất(?:\s+(?:phòng\s+)?)?(?:tầng\s*(\d))?",
        raw,
        re.IGNORECASE,
    )
    if m_rearr:
        space_ops.append({
            "op": "rearrange_furniture",
            **({"storey_id": f"F{m_rearr.group(1)}"} if m_rearr.group(1) else {}),
        })

    # 11. Budget tiers
    if any(k in n for k in ("tiet kiem", "giam chi phi", "re hon")):
        extra["tier_id"] = "saving"
    elif any(k in n for k in ("cao cap", "luxury", "hang sang")):
        extra["tier_id"] = "premium"
    elif "tieu chuan" in n:
        extra["tier_id"] = "standard"

    if plan_updates:
        extra["plan_updates"] = plan_updates
    if space_ops:
        extra["space_ops"] = space_ops
    if kit_calls:
        extra["parametric_kit_calls"] = kit_calls

    # 12. Auto-revision branch trigger
    explicit_branch = any(
        k in n for k in ("phien ban moi", "phuong an 2", "phuong an moi", "tao ban moi", "luu phien ban", "nhanh moi")
    )
    if explicit_branch and (ops or extra):
        extra["branch_revision"] = True

    return ops, extra


def _build_chat_bim_summary(project_dir: str, spec: dict[str, Any], rev: str) -> dict[str, Any]:
    """Build a compact JSON summary of live OpenBIM state for `chat_fast` AI reasoning."""
    site = spec.get("site") or {}
    ext_cfg = spec.get("exterior_config") if isinstance(spec.get("exterior_config"), dict) else {}
    ext = spec.get("exterior") if isinstance(spec.get("exterior"), dict) else {}
    tctx = spec.get("template_3d_context") if isinstance(spec.get("template_3d_context"), dict) else {}
    arch_plan = spec.get("architectural_plan") if isinstance(spec.get("architectural_plan"), dict) else {}
    bplan = (
        arch_plan.get("build_plan")
        or tctx.get("build_plan")
        or tctx.get("architectural_plan")
        or {}
    )
    storeys = [
        {
            "id": st.get("id"),
            "name": st.get("name"),
            "height_mm": st.get("height_mm"),
        }
        for st in (spec.get("storeys") or [])
        if not st.get("is_roof") and str(st.get("id", "")).upper() != "ROOF"
    ]
    spaces_summary = []
    for sp in (spec.get("spaces") or [])[:24]:
        rect = sp.get("rect_mm") or [0, 0, 0, 0]
        area_m2 = round((float(rect[2]) * float(rect[3])) / 1e6, 2) if len(rect) >= 4 else 0.0
        spaces_summary.append({
            "id": sp.get("id"),
            "storey_id": sp.get("storey_id"),
            "name": sp.get("name"),
            "kind": sp.get("kind"),
            "area_m2": area_m2,
        })

    rdir = os.path.abspath(E.rev_dir(project_dir, rev))
    est_path = os.path.join(rdir, "cost", "estimate.json")
    total_gfa_m2 = None
    estimate_m = None
    if os.path.isfile(est_path):
        try:
            with open(est_path, "r", encoding="utf-8") as f:
                est = json.load(f)
            summary = est.get("summary") or {}
            total_gfa_m2 = summary.get("total_gfa_m2") or est.get("total_gfa_m2")
            tot_vnd = summary.get("grand_total_vnd") or summary.get("total_vnd") or est.get("grand_total_vnd")
            if tot_vnd:
                estimate_m = round(float(tot_vnd) / 1e6, 1)
        except Exception:
            pass

    locks = sorted((load_locks(project_dir).get("locks") or {}).keys())
    return {
        "site_m": [
            round(float(site.get("width_mm") or 5000) / 1000.0, 2),
            round(float(site.get("depth_mm") or 18000) / 1000.0, 2),
        ],
        "storeys": storeys,
        "spaces": spaces_summary,
        "exterior_config": {
            "roof_type": ext_cfg.get("roof_type") or ext.get("roofType"),
            "railing_type": ext_cfg.get("railing_type") or ext.get("railingType"),
            "balcony_depth_m": ext_cfg.get("balcony_depth_m") or ext.get("balconyDepth"),
            "window_style": ext_cfg.get("window_style") or ext.get("windowStyle"),
            "window_count": ext_cfg.get("window_count"),
            "gate_style": ext_cfg.get("gate_style") or ext.get("gateStyle"),
            "extras": ext_cfg.get("extras") or ext.get("extras") or [],
        },
        "architectural_plan": {
            "style_id": bplan.get("style_id") or arch_plan.get("style_id"),
            "facade_components": bplan.get("facade_components") or {},
            "roof": bplan.get("roof") or {},
            "has_pool": bool((bplan.get("landscape") or {}).get("has_pool") or ext.get("hasPool") or (tctx.get("ai_synthesis") or {}).get("has_pool")),
        },
        "budget": {
            "tier": (spec.get("budget") or {}).get("tierId") or "standard",
            "total_gfa_m2": total_gfa_m2,
            "estimate_m": estimate_m,
        },
        "parametric_louvers": [
            (lv.get("metrics") or {"id": lv.get("id")})
            for lv in (spec.get("parametric_louvers") or [])
            if isinstance(lv, dict)
        ],
        "vn_smart_roof": ((spec.get("vn_smart_roof") or {}).get("metrics") or None),
        "locked_ids": locks,
    }


def _sanitize_ai_chat_plan(raw: dict[str, Any], spec: dict[str, Any]) -> dict[str, Any]:
    """Validate and sanitize structured JSON emitted by `chat_fast` AI."""
    if not isinstance(raw, dict):
        return {}
    intent = str(raw.get("intent") or "edit").strip().lower()
    if intent not in ("edit", "question", "clarify"):
        intent = "edit"

    valid_ops: list[dict[str, Any]] = []
    for cand in raw.get("operations") or []:
        if not isinstance(cand, dict):
            continue
        op_name = str(cand.get("op") or "").strip()
        if op_name not in _ALLOWED_CHAT_EDIT_OPS:
            continue
        cp = copy.deepcopy(cand)
        if cp.get("balcony_depth_m") is not None:
            bd = _clamp_f(cp["balcony_depth_m"], 0.5, 2.8)
            if bd is None:
                continue
            cp["balcony_depth_m"] = round(bd, 2)
        if cp.get("roof_slope_deg") is not None:
            sd = _clamp_f(cp["roof_slope_deg"], 0.0, 45.0)
            if sd is not None:
                cp["roof_slope_deg"] = round(sd, 1)
        errs = chat_edit.validate_patch(spec, {"operations": [cp]})
        if not errs:
            valid_ops.append(cp)

    plan_updates: dict[str, Any] = {}
    raw_pu = raw.get("plan_updates")
    if isinstance(raw_pu, dict):
        if raw_pu.get("style_id") in aa_style_planner.STYLE_IDS:
            plan_updates["style_id"] = raw_pu["style_id"]
        if raw_pu.get("roof_kind") in aa_style_planner.ROOF_KINDS:
            plan_updates["roof_kind"] = raw_pu["roof_kind"]
        if raw_pu.get("roof_slope_deg") is not None:
            val = _clamp_f(raw_pu["roof_slope_deg"], 0.0, 45.0)
            if val is not None:
                plan_updates["roof_slope_deg"] = round(val, 1)
        if raw_pu.get("roof_overhang_m") is not None:
            val = _clamp_f(raw_pu["roof_overhang_m"], 0.2, 1.4)
            if val is not None:
                plan_updates["roof_overhang_m"] = round(val, 2)
        if raw_pu.get("portico_columns") in aa_style_planner.PORTICO_COLUMN_STYLES:
            plan_updates["portico_columns"] = raw_pu["portico_columns"]
        if raw_pu.get("railing_style") in aa_style_planner.RAILING_STYLES:
            plan_updates["railing_style"] = raw_pu["railing_style"]
        if raw_pu.get("window_style") in aa_style_planner.WINDOW_STYLES:
            plan_updates["window_style"] = raw_pu["window_style"]
        if raw_pu.get("greenery_density") in _ALLOWED_GREENERY:
            plan_updates["greenery_density"] = raw_pu["greenery_density"]
        if raw_pu.get("louver_side") in _ALLOWED_LOUVER_SIDES:
            plan_updates["louver_side"] = raw_pu["louver_side"]
        if raw_pu.get("gate_style") and isinstance(raw_pu.get("gate_style"), str):
            plan_updates["gate_style"] = str(raw_pu["gate_style"]).strip()[:32]
        for bk in (
            "has_arches",
            "has_cornices",
            "has_pilasters",
            "curved_corners",
            "french_grid",
            "has_wood_louvers",
            "has_warm_soffit",
            "has_canopy",
            "has_pergola",
            "has_planter_boxes",
            "has_hanging_vines",
            "has_ground_stone",
        ):
            if isinstance(raw_pu.get(bk), bool):
                plan_updates[bk] = raw_pu[bk]

    space_ops: list[dict[str, Any]] = []
    for sop in raw.get("space_ops") or []:
        if not isinstance(sop, dict):
            continue
        sk = str(sop.get("op") or "").strip()
        if sk not in _ALLOWED_SPACE_OPS:
            continue
        item: dict[str, Any] = {"op": sk}
        if sop.get("space_id"):
            item["space_id"] = str(sop["space_id"]).strip()[:48]
        if sop.get("query"):
            item["query"] = str(sop["query"]).strip()[:60]
        if sop.get("storey_id"):
            item["storey_id"] = str(sop["storey_id"]).strip()[:12]
        if sk == "rename_space":
            nn = str(sop.get("new_name") or "").strip()[:48]
            if not nn:
                continue
            item["new_name"] = nn
        elif sk == "resize_space":
            if sop.get("delta_m") is not None:
                dm = _clamp_f(sop["delta_m"], -4.0, 6.0)
                if dm is None or abs(dm) < 0.05:
                    continue
                item["delta_m"] = round(dm, 2)
            elif sop.get("width_m") is not None or sop.get("depth_m") is not None:
                if sop.get("width_m") is not None:
                    item["width_m"] = round(_clamp_f(sop["width_m"], 1.2, 14.0) or 3.0, 2)
                if sop.get("depth_m") is not None:
                    item["depth_m"] = round(_clamp_f(sop["depth_m"], 1.2, 16.0) or 4.0, 2)
            else:
                continue
            if sop.get("axis") in ("x", "y", "auto"):
                item["axis"] = sop["axis"]
        elif sk == "add_space":
            nm = str(sop.get("name") or "").strip()[:48]
            if not nm:
                continue
            item["name"] = nm
            item["kind"] = str(sop.get("kind") or _infer_room_kind(nm)[0]).strip()[:32]
            if sop.get("width_m") is not None:
                item["width_m"] = round(_clamp_f(sop["width_m"], 1.5, 8.0) or 3.0, 2)
            if sop.get("depth_m") is not None:
                item["depth_m"] = round(_clamp_f(sop["depth_m"], 1.5, 8.0) or 3.5, 2)
        elif sk == "resize_bed":
            if sop.get("sku"):
                item["sku"] = str(sop["sku"]).strip()[:48]
        space_ops.append(item)

    kit_calls = chat_router.sanitize_parametric_kit_calls(raw.get("parametric_kit_calls"), spec)

    out: dict[str, Any] = {
        "intent": intent,
        "operations": valid_ops,
        "plan_updates": plan_updates,
        "space_ops": space_ops,
        "parametric_kit_calls": kit_calls,
        "spatial_repair": bool(raw.get("spatial_repair", False)),
        "reply_vi": _clean_reply_branding(str(raw.get("reply_vi") or "")[:480]),
        "create_revision": bool(raw.get("create_revision", False)),
    }

    if isinstance(raw.get("bim_params"), dict):
        bp: dict[str, Any] = {}
        raw_bp = raw["bim_params"]
        if raw_bp.get("groundFloorHeight") is not None:
            v = _clamp_f(raw_bp["groundFloorHeight"], 2.7, 5.5)
            if v is not None:
                bp["groundFloorHeight"] = round(v, 2)
        if raw_bp.get("floorHeight") is not None:
            v = _clamp_f(raw_bp["floorHeight"], 2.6, 5.0)
            if v is not None:
                bp["floorHeight"] = round(v, 2)
        if raw_bp.get("extWallThickness") is not None:
            v = _clamp_f(raw_bp["extWallThickness"], 100.0, 400.0)
            if v is not None:
                bp["extWallThickness"] = int(round(v))
        if raw_bp.get("slabThickness") is not None:
            v = _clamp_f(raw_bp["slabThickness"], 100.0, 300.0)
            if v is not None:
                bp["slabThickness"] = int(round(v))
        if bp:
            out["bim_params"] = bp

    if raw.get("target_floors") is not None:
        try:
            tf = max(1, min(6, int(raw["target_floors"])))
            out["target_floors"] = tf
        except (TypeError, ValueError):
            pass

    if isinstance(raw.get("has_pool"), bool):
        out["has_pool"] = raw["has_pool"]
    if isinstance(raw.get("has_pergola"), bool):
        out["has_pergola"] = raw["has_pergola"]
    if raw.get("tier_id") in _ALLOWED_TIER_IDS:
        out["tier_id"] = raw["tier_id"]
    if isinstance(raw.get("lock_cmd"), dict) and raw["lock_cmd"].get("elementId"):
        out["lock_cmd"] = {
            "elementId": str(raw["lock_cmd"]["elementId"]).strip()[:48],
            "locked": bool(raw["lock_cmd"].get("locked", True)),
        }
    return out


def _parse_with_chat_fast_ai(
    project_dir: str,
    spec: dict[str, Any],
    rev: str,
    message: str,
    stage_id: int,
) -> dict[str, Any] | None:
    """Ask the configured `chat_fast` LLM role to parse natural Vietnamese architectural chat into safe BIM actions."""
    from . import mep_skill, multimodal_skill, spatial_skill

    summary = _build_chat_bim_summary(project_dir, spec, rev)
    sys_prompt = (
        "You are AI Architect's BIM command compiler & advisor.\n"
        + spatial_skill.ARCHITECTURAL_SPATIAL_SKILL_PROMPT
        + "\n"
        + multimodal_skill.MULTIMODAL_BIM_3D_SKILL_PROMPT
        + "\n"
        + mep_skill.MEP_BIM_ENGINEERING_SKILL_PROMPT
        + "\n"
        "Given the live OpenBIM state summary and a Vietnamese architect/owner chat message, output ONLY one valid compact JSON object (no markdown fences).\n"
        "Fields:\n"
        '{"intent":"edit|question|clarify",'
        '"operations":[/* chat_edit ops: set_part_material{part_id,hex,materialId}, set_roof_type{roof_type,roof_slope_deg}, '
        'set_balcony_railing{railing_type:glass|iron-bars|wood-slats|balustrade,balcony_depth_m}, update_opening_group{group:mainDoor|windows,count,size,style}, '
        'set_gate_style{gate_style}, upsert_tree{action:add|remove}, set_palette{key,hex}, set_finish{target_id,hex} */],'
        '"plan_updates":{/* optional: style_id(hien_dai|tan_co_dien|indochine|nhat_ban|nhiet_doi|toi_gian|dia_trung_hai|cong_nghiep), '
        'roof_kind(japanese|thai|flat|gable|mansard|pergola), roof_slope_deg, roof_overhang_m, portico_columns(none|round_classical|square_modern|double_height), '
        'has_arches, has_cornices, has_pilasters, curved_corners, window_style(panoramic|french_grid|arched_classic|ribbon_horizontal|vertical_tall), '
        'french_grid, has_wood_louvers, louver_side(left|right|both), has_warm_soffit, has_canopy, has_pergola, has_planter_boxes, has_hanging_vines, railing_style(glass|iron|balustrade), greenery_density */},'
        '"space_ops":[/* 2D floorplan ops: {"op":"open_kitchen"}, {"op":"rename_space","space_id":"...","query":"...","new_name":"..."}, '
        '{"op":"resize_space","space_id":"...","query":"...","delta_m":1.0,"axis":"auto|x|y"}, '
        '{"op":"add_space","storey_id":"F1","name":"...","kind":"bedroom|office|wc|worship|storage|balcony"}, '
        '{"op":"remove_space","space_id":"...","query":"...","storey_id":"F1"} */],'
        '"parametric_kit_calls":[/* Vietnamese Agent-First Parametric Kit tools — PREFER these for sun louvers, VN tiled roofs, gates/fences & kitchen cabinets (syncs 3D + exact QTO/BOQ): '
        '{"tool":"bim_add_louver_system","params":{"facade":"auto|front|left|right|rear","storey_id":"F2","orientation":"vertical|horizontal","pattern":"uniform|alternating|random_natural","material":"wood_plastic|aluminum|teak_wood|champagne_alu","blade_angle_deg":30,"spacing_mm":120,"coverage_ratio":0.45}}, '
        '{"tool":"bim_remove_louver_system","params":{"facade":"all|front|left|right|rear","storey_id":"optional"}}, '
        '{"tool":"bim_build_vn_smart_roof","params":{"roof_style":"mai_nhat|mai_thai|mansard","tile_color_hex":"#334155","pitch_deg":26,"overhang_mm":850}}, '
        '{"tool":"bim_clear_vn_smart_roof","params":{}}, '
        '{"tool":"bim_build_vn_gate_fence","params":{"gate_style":"cnc_steel|alu_cast|wood_slat","leaves":4,"gate_width_mm":3200,"fence_style":"brick_wood_slat","has_canopy":false}}, '
        '{"tool":"bim_build_vn_kitchen_cabinet","params":{"layout":"i_shape|l_shape|u_shape","storey_id":"F1","has_island":false,"island_length_mm":1800,"material":"mdf_acrylic","stone_type":"white_quartz"}} */],'
        '"bim_params":{"groundFloorHeight":3.8,"floorHeight":3.4},'
        '"target_floors":null,"has_pool":null,"has_pergola":null,"tier_id":null,"lock_cmd":null,"create_revision":false,'
        '"reply_vi":"Câu trả lời tiếng Việt ngắn gọn, tự nhiên, bám sát dữ liệu thực của công trình."}\n'
        "Rules:\n"
        "- If the user asks a question about areas, rooms, floors, roof tile counts, cost, materials, or advice without requesting changes, set intent=\"question\" and leave operations/plan_updates/space_ops/parametric_kit_calls empty.\n"
        "- For ANY sun-shading / louver / West-sun heat complaint (even indirect like 'mặt tiền hướng Tây nắng nóng quá, xử lý giúp anh'), emit `bim_add_louver_system` with `facade='auto'` (or explicit side) instead of raw `has_wood_louvers`.\n"
        "- For ANY Vietnamese roof request (`mái Nhật`, `mái Thái`, `Mansard`, `mái tứ diện`, `mái vương miện`, or changing tile color/pitch/eave overhang), emit `bim_build_vn_smart_roof` instead of generic `set_roof_type` so QTO counts steel trusses (`kg`), roof tiles (`viên`), and ridge (`md`) automatically.\n"
        "- For any requested change, populate only the requested BIM ops using actual IDs/names from the BIM summary.\n"
        "- NEVER mention internal engine names or specific LLM model names (never say CadFabric, Claude, Haiku, Sonnet, Opus, Qwen, Gemini, GPT) — refer only to 'AI Architect' or 'hệ thống OpenBIM'."
    )
    user_prompt = json.dumps(
        {"stage_id": stage_id, "message": message, "bim": summary},
        ensure_ascii=False,
    )
    parsed, _model_used, _usage = aa_style_planner._invoke_role_model(
        "chat_fast",
        sys_prompt,
        user_prompt,
        max_tokens=1100,
        timeout_s=22,
    )
    if not isinstance(parsed, dict):
        return None
    sanitized = _sanitize_ai_chat_plan(parsed, spec)
    return sanitized or None


def _should_use_fast_deterministic(message: str, ops: list[dict], extra: dict[str, Any], use_ai: bool | None) -> bool:
    if use_ai is False or os.environ.get("AI_ARCHITECT_CHAT_AI") == "0":
        return True
    if "lock_cmd" in extra and not ops and not extra.get("plan_updates") and not extra.get("space_ops") and not extra.get("parametric_kit_calls"):
        return True
    raw = str(message or "").strip()
    n = _norm(raw)
    question_hints = ("?", "bao nhieu", "may tang", "may vien", "gom ", "tai sao", "vi sao", "tu van", "goi y", "chi phi", "dien tich", "phong nao", "hien tai", "co nen", "so sanh")
    if any(q in n for q in question_hints):
        return False
    has_room_words = any(k in n for k in ("phong ", "bep", "khach", "ngu", "wc", "ve sinh", "tho", "gara", "kho"))
    has_kit_handled = bool(extra.get("parametric_kit_calls"))
    has_unparsed_room_hint = has_room_words and not extra.get("space_ops") and not has_kit_handled
    has_det = bool(ops or extra)
    if has_det and len(raw) <= 68 and not has_unparsed_room_hint:
        return True
    return False


def _merge_rule_and_ai(
    rule_ops: list[dict],
    rule_extra: dict[str, Any],
    ai_res: dict[str, Any] | None,
) -> tuple[list[dict], dict[str, Any]]:
    if not ai_res:
        return rule_ops, rule_extra

    merged_extra = copy.deepcopy(rule_extra)
    merged_ops = [dict(o) for o in rule_ops]
    op_index_by_sig: dict[tuple[Any, ...], int] = {
        (o.get("op"), o.get("part_id"), o.get("group"), o.get("roof_type"), o.get("railing_type"), o.get("target_id")): idx
        for idx, o in enumerate(merged_ops)
    }
    for op in ai_res.get("operations") or []:
        sig = (op.get("op"), op.get("part_id"), op.get("group"), op.get("roof_type"), op.get("railing_type"), op.get("target_id"))
        if sig in op_index_by_sig:
            dst = merged_ops[op_index_by_sig[sig]]
            for k, v in op.items():
                if v is not None and k not in dst:
                    dst[k] = v
        else:
            op_index_by_sig[sig] = len(merged_ops)
            merged_ops.append(op)

    ai_pu = ai_res.get("plan_updates") or {}
    if ai_pu:
        dst_pu = dict(merged_extra.get("plan_updates") or {})
        for k, v in ai_pu.items():
            dst_pu.setdefault(k, v)
        merged_extra["plan_updates"] = dst_pu

    ai_sops = ai_res.get("space_ops") or []
    if ai_sops and not merged_extra.get("space_ops"):
        merged_extra["space_ops"] = list(ai_sops)

    merged_kit = chat_router.merge_parametric_kit_calls(
        merged_extra.get("parametric_kit_calls") or [],
        ai_res.get("parametric_kit_calls") or [],
    )
    if merged_kit:
        merged_extra["parametric_kit_calls"] = merged_kit
        kit_tools = {str(c.get("tool") or "") for c in merged_kit}
        if "bim_build_vn_smart_roof" in kit_tools:
            merged_ops = [o for o in merged_ops if o.get("op") != "set_roof_type"]
            if isinstance(merged_extra.get("plan_updates"), dict):
                merged_extra["plan_updates"].pop("roof_kind", None)
                merged_extra["plan_updates"].pop("roof_slope_deg", None)
        if kit_tools & {"bim_add_louver_system", "bim_remove_louver_system"}:
            if isinstance(merged_extra.get("plan_updates"), dict):
                merged_extra["plan_updates"].pop("has_wood_louvers", None)

    for k in ("bim_params", "target_floors", "has_pool", "has_pergola", "tier_id", "lock_cmd", "spatial_repair"):
        if k not in merged_extra and k in ai_res:
            merged_extra[k] = ai_res[k]

    if ai_res.get("create_revision"):
        merged_extra["branch_revision"] = True
    if ai_res.get("reply_vi"):
        merged_extra["ai_reply_vi"] = ai_res["reply_vi"]
    merged_extra["ai_intent"] = ai_res.get("intent") or "edit"
    return merged_ops, merged_extra


def _apply_storeys_count(spec: dict[str, Any], target_floors: int) -> None:
    storeys = [s for s in (spec.get("storeys") or []) if not s.get("is_roof")]
    roof_storeys = [s for s in (spec.get("storeys") or []) if s.get("is_roof")]
    if not storeys:
        return
    proj_id = str(spec.get("project_id") or "AA-PROJ")
    cur = len(storeys)
    if target_floors > cur:
        template_s = storeys[-1]
        tmpl_sid = template_s["id"]
        for idx in range(cur + 1, target_floors + 1):
            sh = float(template_s.get("height_mm") or 3400)
            prev_top = float(storeys[-1].get("elevation_mm") or 0) + float(storeys[-1].get("height_mm") or 3400)
            new_sid = f"F{idx}"
            new_s = {
                **copy.deepcopy(template_s),
                "id": new_sid,
                "name": f"Tầng {idx}",
                "elevation_mm": round(prev_top, 1),
                "height_mm": sh,
            }
            storeys.append(new_s)
            wall_id_map: dict[str, str] = {}
            for coll in ("spaces", "slabs", "walls", "columns", "beams", "stairs", "fixtures"):
                added = []
                for item in (spec.get(coll) or []):
                    if item.get("storey_id") == tmpl_sid:
                        cp = copy.deepcopy(item)
                        old_id = str(cp.get("id") or coll.upper())
                        new_id = f"{old_id}_{new_sid}"
                        if coll == "walls":
                            wall_id_map[old_id] = new_id
                        cp["id"] = new_id
                        cp["storey_id"] = new_sid
                        if "ifc_guid" in cp:
                            cp["ifc_guid"] = deterministic_ifc_guid(proj_id, new_id)
                        added.append(cp)
                if added:
                    spec.setdefault(coll, []).extend(added)
            added_ops = []
            for op in (spec.get("openings") or []):
                if op.get("storey_id") == tmpl_sid:
                    cp = copy.deepcopy(op)
                    old_id = str(cp.get("id") or "OP")
                    new_id = f"{old_id}_{new_sid}"
                    cp["id"] = new_id
                    cp["storey_id"] = new_sid
                    if cp.get("host_wall_id") in wall_id_map:
                        cp["host_wall_id"] = wall_id_map[cp["host_wall_id"]]
                    if "ifc_guid" in cp:
                        cp["ifc_guid"] = deterministic_ifc_guid(proj_id, new_id)
                    added_ops.append(cp)
            if added_ops:
                spec.setdefault("openings", []).extend(added_ops)
    elif target_floors < cur:
        storeys = storeys[:target_floors]
        kept_ids = {s["id"] for s in storeys}
        for coll in ("spaces", "walls", "openings", "slabs", "columns", "beams", "stairs", "fixtures"):
            spec[coll] = [x for x in (spec.get(coll) or []) if x.get("storey_id") in kept_ids or x.get("storey_id") == "ROOF"]

    if roof_storeys:
        top_elev = float(storeys[-1].get("elevation_mm") or 0) + float(storeys[-1].get("height_mm") or 3400)
        for rs in roof_storeys:
            rs["elevation_mm"] = round(top_elev, 1)
    spec["storeys"] = storeys + roof_storeys
    tctx = spec.setdefault("template_3d_context", {})
    tctx["floors"] = target_floors


def _apply_plan_updates(spec: dict[str, Any], plan_updates: dict[str, Any]) -> list[str]:
    """Apply style & architectural detail mutations to `build_plan`, `exterior`, and `exterior_config`."""
    if not plan_updates:
        return []
    notes: list[str] = []
    tctx = spec.setdefault("template_3d_context", {})
    ai_syn = tctx.setdefault("ai_synthesis", {}) if isinstance(tctx.get("ai_synthesis"), dict) else {}
    arch_plan = spec.setdefault("architectural_plan", {})
    existing_bp = (
        copy.deepcopy(arch_plan.get("build_plan"))
        if isinstance(arch_plan.get("build_plan"), dict)
        else copy.deepcopy(tctx.get("build_plan"))
        if isinstance(tctx.get("build_plan"), dict)
        else copy.deepcopy(tctx.get("architectural_plan"))
        if isinstance(tctx.get("architectural_plan"), dict)
        else copy.deepcopy(ai_syn.get("build_plan"))
        if isinstance(ai_syn.get("build_plan"), dict)
        else {}
    )
    fc = existing_bp.setdefault("facade_components", {})
    broof = existing_bp.setdefault("roof", {})
    blands = existing_bp.setdefault("landscape", {})
    ext = spec.setdefault("exterior", {})
    ext_cfg = spec.setdefault("exterior_config", {})

    if plan_updates.get("style_id"):
        sid = str(plan_updates["style_id"])
        lbl = aa_style_planner.STYLE_LABELS_VI.get(sid, sid)
        existing_bp["style_id"] = sid
        existing_bp["style_label_vi"] = lbl
        arch_plan["style_id"] = sid
        arch_plan["style_label_vi"] = lbl
        pal = copy.deepcopy(aa_style_planner._STYLE_DEFAULT_PALETTES.get(sid) or {})
        if pal:
            existing_bp["palette"] = pal
            spec.setdefault("palette", {}).update({k: v for k, v in pal.items() if k in ("wall_hex", "trim_hex", "roof_hex", "frame_hex", "wood_hex")})
        if sid == "tan_co_dien":
            fc.setdefault("has_cornices", True)
            fc.setdefault("has_pilasters", True)
            fc.setdefault("portico_columns", "round_classical")
            fc.setdefault("railing_style", "balustrade")
            ext["railingType"] = "balustrade"
            ext_cfg["railing_type"] = "balustrade"
        notes.append(f"Chuyển phong cách kiến trúc → {lbl}")

    fc_labels = {
        "has_arches": ("Bổ sung cửa vòm mặt tiền", "Bỏ chi tiết vòm mặt tiền"),
        "has_cornices": ("Thêm phào chỉ phân tầng & vương miện mái", "Bỏ phào chỉ nổi mặt tiền"),
        "has_pilasters": ("Thêm bổ trụ dọc mặt đứng", "Bỏ bổ trụ dọc"),
        "has_canopy": ("Thêm mái đón sảnh có đèn hắt", "Bỏ mái đón sảnh"),
        "has_wood_louvers": ("Bổ sung hệ lam gỗ chắn nắng", "Bỏ hệ lam gỗ mặt tiền"),
        "curved_corners": ("Bo cong góc ban công hiện đại", "Chuyển góc ban công vuông"),
        "has_pergola": ("Thêm giàn pergola sân thượng", "Bỏ giàn pergola"),
        "has_planter_boxes": ("Thêm bồn cây xanh ban công", "Bỏ bồn cây ban công"),
        "has_hanging_vines": ("Thêm dây leo rủ ban công", "Bỏ dây leo ban công"),
        "has_warm_soffit": ("Ốp trần gỗ ấm + đèn rọi", "Bỏ ốp trần gỗ ấm"),
        "has_ground_stone": ("Ốp đá tầng trệt", "Bỏ ốp đá tầng trệt"),
    }
    for k, (yes_msg, no_msg) in fc_labels.items():
        if k in plan_updates and isinstance(plan_updates[k], bool):
            fc[k] = plan_updates[k]
            notes.append(yes_msg if plan_updates[k] else no_msg)

    if "portico_columns" in plan_updates:
        pc = str(plan_updates["portico_columns"])
        fc["portico_columns"] = pc
        lbl_map = {"none": "Bỏ cột sảnh", "round_classical": "Dùng cột tròn cổ điển", "square_modern": "Dùng cột vuông hiện đại", "double_height": "Dùng cột thông tầng"}
        notes.append(lbl_map.get(pc, f"Cập nhật cột sảnh ({pc})"))

    if "window_style" in plan_updates:
        ws = str(plan_updates["window_style"])
        fc["window_style"] = ws
        ext["windowStyle"] = ws
        ext_cfg["window_style"] = ws
        notes.append(f"Kiểu cửa kính → {ws}")

    if "french_grid" in plan_updates:
        fc["french_grid"] = bool(plan_updates["french_grid"])
    if "louver_side" in plan_updates:
        fc["louver_side"] = str(plan_updates["louver_side"])
    if "railing_style" in plan_updates:
        rs = str(plan_updates["railing_style"])
        fc["railing_style"] = rs
        ext["railingType"] = rs
        ext_cfg["railing_type"] = rs
    if "gate_style" in plan_updates:
        gs = str(plan_updates["gate_style"])
        fc["gate_style"] = gs
        ext["gateStyle"] = gs
        ext_cfg["gate_style"] = gs
    if "greenery_density" in plan_updates:
        blands["greenery_density"] = str(plan_updates["greenery_density"])
        notes.append(f"Mật độ cây xanh → {blands['greenery_density']}")

    if "roof_kind" in plan_updates:
        rk = str(plan_updates["roof_kind"])
        broof["roof_kind"] = rk
        ext["roofKind"] = rk
        rt_map = {"japanese": "Mái Nhật", "thai": "Mái Thái", "flat": "Mái bằng", "gable": "Mái ngói dốc", "mansard": "Mái Mansard", "pergola": "Mái Pergola"}
        if rt_map.get(rk):
            ext["roofType"] = rt_map[rk]
            ext_cfg["roof_type"] = rt_map[rk]
    if "roof_slope_deg" in plan_updates:
        sd = float(plan_updates["roof_slope_deg"])
        broof["slope_deg"] = sd
        ext_cfg["roof_slope_deg"] = sd
    if "roof_overhang_m" in plan_updates:
        ov = float(plan_updates["roof_overhang_m"])
        broof["overhang_m"] = ov
        notes.append(f"Độ vươn mái → {ov:g}m")

    arch_plan["build_plan"] = existing_bp
    tctx["build_plan"] = existing_bp
    tctx["architectural_plan"] = existing_bp
    if isinstance(tctx.get("ai_synthesis"), dict):
        tctx["ai_synthesis"]["build_plan"] = copy.deepcopy(existing_bp)
    return notes


def _find_target_space(spec: dict[str, Any], *, space_id: str = "", query: str = "", storey_id: str = "") -> dict[str, Any] | None:
    spaces = spec.get("spaces") or []
    sid_filter = str(storey_id or "").strip().upper()
    if space_id:
        for sp in spaces:
            if str(sp.get("id") or "") == space_id:
                return sp
    q = _norm(query)
    if not q:
        return None
    q_clean = re.sub(r"^(?:phong|khu|khu vuc)\s+", "", q).strip()
    best = None
    best_score = -1
    for sp in spaces:
        if sid_filter and str(sp.get("storey_id") or "").upper() != sid_filter:
            continue
        nm = _norm(sp.get("name") or "")
        kd = _norm(sp.get("kind") or "")
        score = 0
        if q == nm or (q_clean and q_clean == nm):
            score = 100
        elif q_clean and re.search(rf"\b{re.escape(q_clean)}\b", nm):
            score = 80
        elif q in nm or (q_clean and q_clean in nm):
            score = 50
        elif q_clean and q_clean in kd:
            score = 40
        elif any(tok in nm for tok in q_clean.split() if len(tok) >= 3):
            score = 25
        if score > best_score:
            best_score = score
            best = sp
    return best if best_score > 0 else None


def _apply_space_ops(spec: dict[str, Any], space_ops: list[dict[str, Any]]) -> list[str]:
    """Mutate 2D floorplan `spaces` & partition `walls` cleanly inside lot bounds."""
    if not space_ops:
        return []
    notes: list[str] = []
    site = spec.get("site") or {}
    site_w = float(site.get("width_mm") or 5000)
    site_d = float(site.get("depth_mm") or 18000)
    front_sb = float(site.get("front_setback_mm") or 0)
    rear_sb = float(site.get("rear_setback_mm") or 0)
    min_y = max(0.0, front_sb)
    max_y = min(site_d, max(min_y + 3000.0, site_d - rear_sb))
    proj_id = str(spec.get("project_id") or "AA-PROJ")

    for sop in space_ops:
        sk = sop.get("op")
        if sk == "open_kitchen":
            spaces_f1 = [sp for sp in (spec.get("spaces") or []) if sp.get("storey_id") == "F1"]
            living = next((sp for sp in spaces_f1 if "living" in str(sp.get("kind") or "") or "khach" in _norm(sp.get("name"))), None)
            kitchen = next((sp for sp in spaces_f1 if "kitchen" in str(sp.get("kind") or "") or "bep" in _norm(sp.get("name"))), None)
            removed_walls = 0
            kept_walls = []
            for w in (spec.get("walls") or []):
                if w.get("storey_id") == "F1" and not w.get("is_exterior") and "STAIR" not in str(w.get("id") or "").upper():
                    s_pt = w.get("start_mm") or [0, 0]
                    e_pt = w.get("end_mm") or [0, 0]
                    mid_x = (float(s_pt[0]) + float(e_pt[0])) * 0.5
                    mid_y = (float(s_pt[1]) + float(e_pt[1])) * 0.5
                    in_zone = False
                    if living and kitchen:
                        lr = living.get("rect_mm") or [0, 0, 0, 0]
                        kr = kitchen.get("rect_mm") or [0, 0, 0, 0]
                        y_lo = min(float(lr[1]), float(kr[1])) - 150
                        y_hi = max(float(lr[1]) + float(lr[3]), float(kr[1]) + float(kr[3])) + 150
                        if y_lo <= mid_y <= y_hi and 0 <= mid_x <= site_w:
                            # Remove horizontal or separating interior wall between living and kitchen
                            if living != kitchen and (abs(mid_y - float(lr[1])) < 260 or abs(mid_y - (float(lr[1]) + float(lr[3]))) < 260 or abs(mid_y - float(kr[1])) < 260 or abs(mid_y - (float(kr[1]) + float(kr[3]))) < 260):
                                in_zone = True
                    if in_zone:
                        removed_walls += 1
                        continue
                kept_walls.append(w)
            if removed_walls > 0:
                removed_ids = {w["id"] for w in (spec.get("walls") or [])} - {w["id"] for w in kept_walls}
                spec["walls"] = kept_walls
                spec["openings"] = [o for o in (spec.get("openings") or []) if o.get("host_wall_id") not in removed_ids]
            if living and kitchen and living is not kitchen:
                living["name"] = "Phòng khách & Bếp liên thông"
                living["kind"] = "living"
            elif living and "bep" not in _norm(living.get("name")):
                living["name"] = "Phòng khách & Bếp liên thông"
            spec["open_kitchen"] = True
            notes.append(f"Bố trí phòng khách & bếp liên thông mở (gỡ {removed_walls} vách ngăn)" if removed_walls else "Đánh dấu không gian khách & bếp liên thông")

        elif sk == "rename_space":
            sp = _find_target_space(spec, space_id=str(sop.get("space_id") or ""), query=str(sop.get("query") or ""), storey_id=str(sop.get("storey_id") or ""))
            if sp:
                old_nm = sp.get("name") or sp.get("id")
                new_nm = str(sop.get("new_name") or "").strip()
                if new_nm:
                    sp["name"] = new_nm
                    inferred_k, _ = _infer_room_kind(new_nm)
                    if inferred_k != "bedroom" or "ngu" in _norm(new_nm):
                        sp["kind"] = inferred_k
                    notes.append(f"Đổi tên “{old_nm}” → “{new_nm}”")

        elif sk == "resize_space":
            sp = _find_target_space(spec, space_id=str(sop.get("space_id") or ""), query=str(sop.get("query") or ""), storey_id=str(sop.get("storey_id") or ""))
            if sp and isinstance(sp.get("rect_mm"), list) and len(sp["rect_mm"]) >= 4:
                rx, ry, rw, rd = (float(v) for v in sp["rect_mm"][:4])
                old_w, old_d = rw, rd
                axis = str(sop.get("axis") or "auto")
                if sop.get("delta_m") is not None:
                    delta_mm = float(sop["delta_m"]) * 1000.0
                    # Choose Y (depth) by default for narrow townhouses unless width explicitly fits better
                    use_x = (axis == "x") or (axis == "auto" and rw < site_w - 800 and site_w >= 7000 and delta_mm > 0 and rw + delta_mm <= site_w)
                    if use_x:
                        new_rw = max(1200.0, min(site_w - rx, rw + delta_mm))
                        if abs(new_rw - rw) < 50:
                            new_rw = max(1200.0, min(site_w, rw + delta_mm))
                            rx = max(0.0, min(rx, site_w - new_rw))
                        rw = new_rw
                    else:
                        new_rd = max(1200.0, min(max_y - ry, rd + delta_mm))
                        if abs(new_rd - rd) < 50:
                            new_rd = max(1200.0, min(max_y - min_y, rd + delta_mm))
                            ry = max(min_y, min(ry, max_y - new_rd))
                        rd = new_rd
                else:
                    if sop.get("width_m") is not None:
                        rw = max(1200.0, min(site_w - rx, float(sop["width_m"]) * 1000.0))
                    if sop.get("depth_m") is not None:
                        rd = max(1200.0, min(max_y - ry, float(sop["depth_m"]) * 1000.0))

                old_y_end = ry + old_d
                new_y_end = ry + rd
                dy_shift = new_y_end - old_y_end
                if abs(dy_shift) >= 50:
                    # Shift/resize adjacent room along moved Y-edge within the same storey if room stays >= 1200mm
                    for adj in spec.get("spaces") or []:
                        if adj is sp or adj.get("storey_id") != sp.get("storey_id") or not adj.get("rect_mm"):
                            continue
                        ax, ay, aw, ad = (float(v) for v in adj["rect_mm"][:4])
                        overlap_x = min(rx + rw, ax + aw) - max(rx, ax)
                        if overlap_x > 400 and abs(ay - old_y_end) <= 220 and (ad - dy_shift) >= 1200:
                            adj["rect_mm"] = [round(ax, 1), round(ay + dy_shift, 1), round(aw, 1), round(ad - dy_shift, 1)]

                sp["rect_mm"] = [round(rx, 1), round(ry, 1), round(rw, 1), round(rd, 1)]
                notes.append(f"Điều chỉnh kích thước {sp.get('name')} ({round(old_w/1000,2):g}×{round(old_d/1000,2):g}m → {round(rw/1000,2):g}×{round(rd/1000,2):g}m)")

        elif sk == "add_space":
            sid = str(sop.get("storey_id") or "F1").upper()
            st_ids = {s.get("id") for s in (spec.get("storeys") or []) if not s.get("is_roof")}
            if sid not in st_ids:
                sid = next(iter(sorted(st_ids)), "F1")
            same_st = [s for s in (spec.get("spaces") or []) if s.get("storey_id") == sid and isinstance(s.get("rect_mm"), list) and len(s["rect_mm"]) >= 4]
            donor = max(
                (s for s in same_st if "stair" not in str(s.get("kind") or "").lower()),
                key=lambda s: float(s["rect_mm"][2]) * float(s["rect_mm"][3]),
                default=None,
            )
            if donor:
                dx, dy, dw, dd = (float(v) for v in donor["rect_mm"][:4])
                if dd >= 3200:
                    take_d = round(max(1600.0, min(float(sop.get("depth_m") or 2.8) * 1000.0, dd - 1600.0)), 1)
                    donor["rect_mm"] = [round(dx, 1), round(dy, 1), round(dw, 1), round(dd - take_d, 1)]
                    new_rect = [round(dx, 1), round(dy + dd - take_d, 1), round(dw, 1), take_d]
                elif dw >= 3200:
                    take_w = round(max(1500.0, min(float(sop.get("width_m") or 2.6) * 1000.0, dw - 1500.0)), 1)
                    donor["rect_mm"] = [round(dx, 1), round(dy, 1), round(dw - take_w, 1), round(dd, 1)]
                    new_rect = [round(dx + dw - take_w, 1), round(dy, 1), take_w, round(dd, 1)]
                else:
                    new_rect = [round(dx, 1), round(dy, 1), round(min(site_w, max(1800.0, dw)), 1), round(min(max_y - min_y, max(1800.0, dd)), 1)]
            else:
                new_rect = [0.0, round(min_y, 1), round(site_w, 1), round(min(3600.0, max(1800.0, max_y - min_y)), 1)]
            new_idx = len(spec.get("spaces") or []) + 1
            new_id = f"SP-{sid}-{new_idx:02d}"
            nm = str(sop.get("name") or "Phòng chức năng").strip()
            kd = str(sop.get("kind") or _infer_room_kind(nm)[0])
            spec.setdefault("spaces", []).append({
                "id": new_id,
                "ifc_guid": deterministic_ifc_guid(proj_id, f"SPACE:{new_id}"),
                "storey_id": sid,
                "name": nm,
                "kind": kd,
                "rect_mm": new_rect,
            })
            notes.append(f"Thêm phòng “{nm}” tại tầng {sid} ({round(new_rect[2]/1000,2):g}×{round(new_rect[3]/1000,2):g}m)")

        elif sk == "remove_space":
            sp = _find_target_space(spec, space_id=str(sop.get("space_id") or ""), query=str(sop.get("query") or ""), storey_id=str(sop.get("storey_id") or ""))
            if sp:
                sid = sp.get("storey_id")
                same_st = [s for s in (spec.get("spaces") or []) if s.get("storey_id") == sid]
                if len(same_st) > 1:
                    spec["spaces"] = [s for s in (spec.get("spaces") or []) if s is not sp]
                    notes.append(f"Xóa phòng “{sp.get('name') or sp.get('id')}” (tầng {sid})")

        elif sk == "resize_bed":
            from . import bim_families, spatial_solver
            target_sku = str(sop.get("sku") or "FURN-BED-QUEEN-1600")
            sid_flt = str(sop.get("storey_id") or "").upper()
            sp = _find_target_space(spec, space_id=str(sop.get("space_id") or ""), query=str(sop.get("query") or ""), storey_id=sid_flt)
            target_spaces = [sp] if sp else [
                s for s in (spec.get("spaces") or [])
                if str(s.get("kind") or "").lower() in ("bedroom", "master")
                and (not sid_flt or str(s.get("storey_id") or "").upper() == sid_flt)
            ]
            fam_lbl = bim_families.get_family(target_sku)["label_vi"]
            changed_cnt = 0
            for tsp in target_spaces:
                other_skus = [
                    str(fx["sku"]) for fx in (spec.get("fixtures") or [])
                    if fx.get("space_id") == tsp["id"] and "BED" not in str(fx.get("sku") or "").upper()
                ]
                res_f = spatial_solver.solve_room_furniture_layout(
                    spec, str(tsp.get("storey_id") or "F2"), tsp["id"], requested_skus=[target_sku, *other_skus]
                )
                spec["fixtures"] = [fx for fx in (spec.get("fixtures") or []) if fx.get("space_id") != tsp["id"]] + res_f["fixtures"]
                changed_cnt += 1
            if changed_cnt:
                notes.append(f"Cập nhật {fam_lbl} theo chuẩn Shapely/BIM cho {changed_cnt} phòng ngủ")

        elif sk == "rearrange_furniture":
            from . import spatial_solver
            sid_flt = str(sop.get("storey_id") or "").upper()
            solved_cnt = 0
            for tsp in spec.get("spaces") or []:
                if sid_flt and str(tsp.get("storey_id") or "").upper() != sid_flt:
                    continue
                if str(tsp.get("kind") or "").lower() in ("courtyard", "stair_hall", "void", "balcony", "terrace", "corridor"):
                    continue
                cur_skus = [str(fx["sku"]) for fx in (spec.get("fixtures") or []) if fx.get("space_id") == tsp["id"] and fx.get("sku")]
                res_f = spatial_solver.solve_room_furniture_layout(
                    spec, str(tsp.get("storey_id") or "F1"), tsp["id"], requested_skus=cur_skus or None
                )
                spec["fixtures"] = [fx for fx in (spec.get("fixtures") or []) if fx.get("space_id") != tsp["id"]] + res_f["fixtures"]
                solved_cnt += 1
            if solved_cnt:
                notes.append(f"Sắp xếp lại nội thất không va chạm cho {solved_cnt} phòng")

    return notes


def apply_vietnamese_chat_command(
    project_dir: str,
    rev: str,
    message: str,
    *,
    stage_id: int = 2,
    create_revision: bool = False,
    use_ai: bool | None = None,
    target_guid: str | None = None,
    execution_mode: str = "apply",
) -> dict[str, Any]:
    """Parse a Vietnamese command via `chat_fast` AI + deterministic rules, enforce locks, mutate OpenBIM, and rebuild 3D/2D/BOQ."""
    from . import bim_cad_tools, bim_history, bim_tx_gate, ifc_builder

    if execution_mode in ("preview", "auto"):
        return bim_tx_gate.execute_safe_chat_command(
            project_dir,
            rev,
            message,
            stage_id=stage_id,
            use_ai=use_ai,
            target_guid=target_guid,
            execution_mode=execution_mode,
        )

    spec, _ = E.load_spec(project_dir, rev)
    before_spec = copy.deepcopy(spec)
    rule_ops, rule_extra = _parse_ops_from_vietnamese(message, spec)

    ai_res: dict[str, Any] | None = None
    if not _should_use_fast_deterministic(message, rule_ops, rule_extra, use_ai):
        ai_res = _parse_with_chat_fast_ai(project_dir, spec, rev, message, stage_id)

    ops, extra = _merge_rule_and_ai(rule_ops, rule_extra, ai_res)
    kit_calls = list(extra.get("parametric_kit_calls") or [])
    bim_cad_parsed = chat_router.filter_conflicting_bim_cad_parsed(
        bim_cad_tools.parse_text_to_bim_cad_tools(message, spec, target_guid=target_guid),
        kit_calls,
    )

    # Read-only Q&A directly answered by AI without mutating BIM
    has_any_edit = bool(
        ops
        or extra.get("plan_updates")
        or extra.get("space_ops")
        or kit_calls
        or bim_cad_parsed.get("matched")
        or any(k in extra for k in ("bim_params", "target_floors", "has_pool", "has_pergola", "tier_id", "lock_cmd"))
    )
    if ai_res and ai_res.get("intent") == "question" and not has_any_edit:
        return {
            "ok": True,
            "isQuestion": True,
            "rev": rev,
            "prevRev": rev,
            "createdRevision": False,
            "appliedOps": [],
            "diffSummary": [],
            "replyVi": _clean_reply_branding(ai_res.get("reply_vi") or "Đã kiểm tra dữ liệu hồ sơ OpenBIM hiện tại."),
        }

    if "lock_cmd" in extra and not ops and not extra.get("plan_updates") and not extra.get("space_ops") and not bim_cad_parsed.get("matched"):
        lc = extra["lock_cmd"]
        set_lock(project_dir, str(lc["elementId"]), by="Chat AI Architect", note=message[:80], unlock=not bool(lc["locked"]))
        act_lbl = "Đã khóa phần tử" if lc["locked"] else "Đã mở khóa phần tử"
        return {
            "ok": True,
            "rev": rev,
            "prevRev": rev,
            "createdRevision": False,
            "appliedOps": [],
            "diffSummary": [f"{act_lbl} {lc['elementId']}"],
            "replyVi": f"{act_lbl} `{lc['elementId']}` trong sổ khóa BIM.",
        }

    # Check element locks across all candidate ops before applying anything
    lock_candidates = list(ops)
    if "bim_params" in extra:
        lock_candidates.append({"op": "bim_params", "target_id": "walls", "storey_id": "F1"})
    if extra.get("plan_updates"):
        lock_candidates.append({"op": "set_part_material", "part_id": "facade", "target_id": "facade"})
    for sop in extra.get("space_ops") or []:
        tid = sop.get("space_id") or "spaces"
        lock_candidates.append({"op": "update_element", "target_id": tid})
    for kc in kit_calls:
        kt = str(kc.get("tool") or "")
        pid = "roof" if "roof" in kt else "facade"
        lock_candidates.append({"op": "set_part_material", "part_id": pid, "target_id": pid})
    for tc in bim_cad_parsed.get("tool_calls") or []:
        tname = str(tc.get("tool") or "")
        p = tc.get("params") or {}
        if p.get("target_guid"):
            lock_candidates.append({"op": "update_element", "target_id": str(p["target_guid"])})
        else:
            meta = bim_cad_tools._TOOL_META.get(tname) or {}
            pid = meta.get("part_id") or "facade"
            lock_candidates.append({"op": "set_part_material", "part_id": pid, "target_id": pid})

    conflicts = locked_ops(project_dir, {"operations": lock_candidates}) if lock_candidates else []
    if conflicts:
        locked_names = ", ".join(c.get("ids", [""])[0] for c in conflicts)
        return {
            "ok": False,
            "rev": rev,
            "prevRev": rev,
            "createdRevision": False,
            "lockedConflicts": conflicts,
            "appliedOps": [],
            "replyVi": f"Không thể thực hiện vì đối tượng đang bị khóa ({locked_names}). Hãy mở khóa trước khi chỉnh sửa.",
        }

    should_branch = bool(create_revision) or bool(extra.get("branch_revision"))
    target_rev = rev
    if should_branch and has_any_edit:
        snap = aa_house_types.create_project_revision_snapshot(
            project_dir,
            source_rev=rev,
            label=str(message or "").strip()[:56] or "Phương án mới",
            by="Chat AI Architect",
        )
        target_rev = str(snap["rev"])

    notes: list[str] = []

    # Apply style/architectural plan updates first so explicit material/hex `ops` can customize on top
    if extra.get("plan_updates"):
        upd_spec, spath_p = E.load_spec(project_dir, target_rev)
        pu_notes = _apply_plan_updates(upd_spec, extra["plan_updates"])
        if pu_notes:
            with chat_edit.project_lock(project_dir, "cập nhật kế hoạch kiến trúc 3D"):
                _write_json(spath_p, upd_spec)
            notes.extend(pu_notes)

    if ops:
        mut = chat_edit.mutate_spec_for_ai_architect(project_dir, target_rev, ops, rebuild_fast_glb=False)
        notes.extend(mut.get("diffSummary") or [])

    if "bim_params" in extra:
        bp = extra["bim_params"]
        bim_params.apply_bim_parametric_sliders(project_dir, target_rev, bp, rebuild_ifc=False)
        for k, v in bp.items():
            lbl = "Chiều cao tầng 1" if k == "groundFloorHeight" else ("Chiều cao các tầng trên" if k == "floorHeight" else k)
            notes.append(f"{lbl} → {v}m" if "Height" in k else f"{lbl} → {v}mm")

    need_spec_rebuild = bool(kit_calls) or any(k in extra for k in ("has_pool", "has_pergola", "target_floors", "plan_updates", "space_ops"))
    kit_metrics: dict[str, Any] = {}
    if need_spec_rebuild:
        updated_spec, spath = E.load_spec(project_dir, target_rev)
        tctx = updated_spec.setdefault("template_3d_context", {})
        ai_syn = tctx.setdefault("ai_synthesis", {})
        if "has_pool" in extra:
            ai_syn["has_pool"] = bool(extra["has_pool"])
            tctx["has_pool"] = bool(extra["has_pool"])
            ext_cfg = updated_spec.setdefault("exterior_config", {})
            extras = [x for x in (ext_cfg.get("extras") or []) if str(x).lower() not in ("pool", "hồ bơi")]
            if extra["has_pool"]:
                extras.append("pool")
            ext_cfg["extras"] = extras
            updated_spec.setdefault("exterior", {})["extras"] = list(extras)
            updated_spec["exterior"]["hasPool"] = bool(extra["has_pool"])
            notes.append("Thêm hồ bơi sân vườn 3D" if extra["has_pool"] else "Bỏ hồ bơi sân vườn")
        if "has_pergola" in extra:
            ext_cfg = updated_spec.setdefault("exterior_config", {})
            ext_top = updated_spec.setdefault("exterior", {})
            if extra["has_pergola"]:
                extras = list(ext_cfg.get("extras") or [])
                if "Giàn pergola gỗ" not in extras and "pergola" not in [str(x).lower() for x in extras]:
                    extras.append("Giàn pergola gỗ")
                ext_cfg["extras"] = extras
                top_extras = list(ext_top.get("extras") or [])
                if "pergola" not in top_extras:
                    top_extras.append("pergola")
                ext_top["extras"] = top_extras
                notes.append("Bổ sung giàn pergola ngoại thất")
            else:
                ext_cfg["extras"] = [x for x in (ext_cfg.get("extras") or []) if "pergola" not in str(x).lower()]
                ext_top["extras"] = [x for x in (ext_top.get("extras") or []) if "pergola" not in str(x).lower()]
                if not extra.get("plan_updates"):
                    notes.append("Bỏ giàn pergola ngoại thất")
        if "target_floors" in extra:
            tf = int(extra["target_floors"])
            _apply_storeys_count(updated_spec, tf)
            notes.append(f"Cập nhật quy mô → {tf} tầng")
        if extra.get("space_ops"):
            notes.extend(_apply_space_ops(updated_spec, extra["space_ops"]))
        if kit_calls:
            updated_spec, kit_notes, kit_metrics = chat_router.apply_parametric_kit_calls_in_memory(updated_spec, kit_calls)
            notes.extend(kit_notes)

        updated_spec = E.propagate_spec(updated_spec)
        updated_spec = aa_template_3d.refresh_spec_blueprint_3d(updated_spec)
        with chat_edit.project_lock(project_dir, "cập nhật mô hình qua chat"):
            _write_json(spath, updated_spec)

    if "tier_id" in extra:
        b = budget_autofit.simulate_and_autofit_budget(
            project_dir, target_rev, tier_id=extra["tier_id"], auto_fit=False, apply=True
        )
        notes.append(f"Chuyển gói vật tư {extra['tier_id']} (khái toán ~{b.get('quick_reference_m')} triệu đ)")

    bim_cad_applied: list[dict[str, Any]] = []
    if bim_cad_parsed.get("matched"):
        cur_spec, spath_b = E.load_spec(project_dir, target_rev)
        updated_b, bdiff = bim_cad_tools._apply_calls_to_spec_copy(cur_spec, bim_cad_parsed["tool_calls"])
        with chat_edit.project_lock(project_dir, "cập nhật cấu kiện OCP BIM-CAD qua chat"):
            _write_json(spath_b, updated_b)
        bim_cad_applied = list(bim_cad_parsed["tool_calls"])
        notes.extend(bim_cad_parsed.get("summary_vi") or [])
        if bdiff.get("delta_surface_area_m2"):
            notes.append(f"OCP B-Rep ΔS={bdiff['delta_surface_area_m2']:+.2f} m², ΔV={bdiff['delta_volume_m3']:+.3f} m³")

    if notes:
        final_spec, _ = E.load_spec(project_dir, target_rev)
        rdir = os.path.abspath(E.rev_dir(project_dir, target_rev))
        pb_path = E.project_pricebook(project_dir)
        qto = compute_project_qto(final_spec, pricebook_path=pb_path)
        est = estimate_project_cost(final_spec, qto, pricebook_path=pb_path)
        export_cost_deliverables(qto, est, os.path.join(rdir, "cost"))
        aa_steps._step_02_exterior_concept(project_dir, target_rev, {}, lambda _m: None)
        if bim_cad_applied:
            ifc_path = os.path.join(rdir, "build", "design.ifc")
            os.makedirs(os.path.dirname(ifc_path), exist_ok=True)
            ifc_builder.compile_ifc4(final_spec, ifc_path)
        try:
            from . import aa_blueprint_drawings
            aa_blueprint_drawings.export_blueprint_technical_drawings(project_dir, target_rev)
        except Exception:
            pass

    if not notes:
        ai_reply = _clean_reply_branding(extra.get("ai_reply_vi") or "")
        return {
            "ok": True,
            "isQuestion": bool(ai_reply and extra.get("ai_intent") == "question"),
            "rev": target_rev,
            "prevRev": rev,
            "createdRevision": False,
            "appliedOps": [],
            "diffSummary": [],
            "replyVi": ai_reply or (
                "Đã ghi nhận yêu cầu. Bạn có thể mô tả tự nhiên như: 'mặt tiền hướng Tây nóng quá, thêm lam gỗ chống nắng', "
                "'đổi sang mái Nhật ngói xanh' hoặc 'mái Thái', 'thêm cửa vòm và phào chỉ', hoặc 'mở rộng phòng khách thêm 1m'."
            ),
        }

    # Deduplicate consecutive identical notes while preserving order
    dedup_notes: list[str] = []
    for n_item in notes:
        if n_item and n_item not in dedup_notes:
            dedup_notes.append(n_item)

    final_spec_for_hist, _ = E.load_spec(project_dir, target_rev)
    tx_calls: list[dict[str, Any]] = list(kit_calls or []) + list(bim_cad_applied or [])
    for op in ops:
        tx_calls.append({"tool": f"spec:{op.get('op')}", "params": op})
    has_major_kit = any(str(c.get("tool") or "") in ("bim_build_vn_smart_roof", "bim_build_vn_gate_fence", "bim_build_vn_kitchen_cabinet") for c in kit_calls)
    tx_rec = bim_history.commit_transaction(
        project_dir,
        target_rev,
        actor="ai_chat",
        source="chat",
        severity="major" if (has_major_kit or bim_cad_applied or extra.get("target_floors") or extra.get("space_ops") or "bim_params" in extra) else "minor",
        prompt=str(message or ""),
        summary_vi=dedup_notes,
        tool_calls=tx_calls,
        before_spec=before_spec,
        after_spec=final_spec_for_hist,
        metrics=kit_metrics or None,
    )
    hist = bim_history.list_transactions(project_dir, rev=target_rev, limit=20)

    rev_note = f" (đã tạo nhánh **{target_rev.upper()}** để so sánh với {rev.upper()})" if target_rev != rev else ""
    ai_reply = _clean_reply_branding(extra.get("ai_reply_vi") or "")
    changes_line = "; ".join(dedup_notes)
    reply_text = (
        f"{ai_reply}\n\n• Đã cập nhật trực tiếp vào OpenBIM & 3D AI Architect{rev_note}: {changes_line}."
        if ai_reply
        else f"Đã cập nhật trực tiếp vào OpenBIM & 3D AI Architect{rev_note}: {changes_line}."
    )
    return {
        "ok": True,
        "rev": target_rev,
        "prevRev": rev,
        "createdRevision": target_rev != rev,
        "txUid": tx_rec["txUid"],
        "appliedOps": ops,
        "bimCadApplied": bim_cad_applied,
        "parametricKitApplied": kit_calls,
        "diffSummary": dedup_notes,
        "history": hist,
        "replyVi": reply_text,
    }
