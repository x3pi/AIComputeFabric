"""Flexible natural-language router for Agent-First Parametric Kit (`Auto Lam` & `VN Smart Roof`).

Converts varied, indirect, or unaccented Vietnamese/English chat messages into validated
`bim_add_louver_system` / `bim_remove_louver_system` and
`bim_build_vn_smart_roof` / `bim_clear_vn_smart_roof` tool calls synchronized with
`design_spec.json`, 3D `blueprint_3d`, QTO/BOQ, and SQLite transaction history.
"""
from __future__ import annotations

import copy
import re
import unicodedata
from typing import Any

from . import louver_system, vn_gate_fence, vn_kitchen_cabinet, vn_smart_roof

_FACADE_VALUES = {"auto", "front", "left", "right", "rear"}
_ORIENTATION_VALUES = {"vertical", "horizontal"}
_PATTERN_VALUES = {"uniform", "alternating", "random_natural"}
_MATERIAL_VALUES = {"wood_plastic", "aluminum", "teak_wood", "champagne_alu"}
_ROOF_STYLE_VALUES = {"mai_nhat", "mai_thai", "mansard"}
_GATE_STYLE_VALUES = {"cnc_steel", "alu_cast", "wood_slat"}
_FENCE_STYLE_VALUES = {"brick_iron", "brick_wood_slat", "solid_concrete"}
_KITCHEN_LAYOUT_VALUES = {"i_shape", "l_shape", "u_shape"}
_KITCHEN_MAT_VALUES = {"mdf_acrylic", "mdf_melamine", "oak_wood", "picomat_white"}
_KITCHEN_STONE_VALUES = {"white_quartz", "black_granite", "cream_marble"}
_ALL_KIT_TOOLS = {
    "bim_add_louver_system",
    "bim_remove_louver_system",
    "bim_build_vn_smart_roof",
    "bim_clear_vn_smart_roof",
    "bim_build_vn_gate_fence",
    "bim_clear_vn_gate_fence",
    "bim_build_vn_kitchen_cabinet",
    "bim_clear_vn_kitchen_cabinet",
}

_TOOL_ALIASES: dict[str, str] = {
    "bim_add_louver_system": "bim_add_louver_system",
    "add_louver_system": "bim_add_louver_system",
    "louver_system": "bim_add_louver_system",
    "auto_lam": "bim_add_louver_system",
    "bim_remove_louver_system": "bim_remove_louver_system",
    "remove_louver_system": "bim_remove_louver_system",
    "bim_build_vn_smart_roof": "bim_build_vn_smart_roof",
    "build_vn_smart_roof": "bim_build_vn_smart_roof",
    "vn_smart_roof": "bim_build_vn_smart_roof",
    "smart_roof": "bim_build_vn_smart_roof",
    "bim_clear_vn_smart_roof": "bim_clear_vn_smart_roof",
    "clear_vn_smart_roof": "bim_clear_vn_smart_roof",
    "bim_build_vn_gate_fence": "bim_build_vn_gate_fence",
    "build_vn_gate_fence": "bim_build_vn_gate_fence",
    "vn_gate_fence": "bim_build_vn_gate_fence",
    "bim_clear_vn_gate_fence": "bim_clear_vn_gate_fence",
    "clear_vn_gate_fence": "bim_clear_vn_gate_fence",
    "bim_build_vn_kitchen_cabinet": "bim_build_vn_kitchen_cabinet",
    "build_vn_kitchen_cabinet": "bim_build_vn_kitchen_cabinet",
    "vn_kitchen_cabinet": "bim_build_vn_kitchen_cabinet",
    "bim_clear_vn_kitchen_cabinet": "bim_clear_vn_kitchen_cabinet",
    "clear_vn_kitchen_cabinet": "bim_clear_vn_kitchen_cabinet",
}

_ROOF_TILE_ACCENTED_COLORS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"(?:^|\W)(?:đỏ\s+đô|đỏ\s+đậm|đỏ\s+rượu)(?=$|\W)", re.IGNORECASE), "#7A1E24"),
    (re.compile(r"(?:^|\W)(?:đỏ\s+gạch|đỏ\s+đất|đỏ\s+ngói|ngói\s+đỏ|đỏ)(?=$|\W)", re.IGNORECASE), "#A8382B"),
)

_ROOF_TILE_NORM_COLORS: tuple[tuple[tuple[str, ...], str], ...] = (
    (("xanh than", "xanh navy", "navy", "xanh bien", "xanh duong", "ngoi xanh", "mau xanh"), "#1E3A5F"),
    (("xanh reu", "xanh la", "xanh luc"), "#2F5233"),
    (("nau socola", "nau ca phe", "nau dat", "nau go", "socola", "mau nau"), "#5C3D2E"),
    (("den than", "mau den", "ngoi den"), "#22272E"),
    (("xam ghi", "ghi xam", "xam tro", "mau ghi", "mau xam", "ngoi xam", "ngoi ghi"), "#334155"),
)


def _norm(s: str) -> str:
    t = unicodedata.normalize("NFD", str(s or "")).replace("đ", "d").replace("Đ", "D")
    return "".join(c for c in t if unicodedata.category(c) != "Mn").lower().strip()


def _clamp_f(val: Any, lo: float, hi: float, default: float | None = None) -> float | None:
    try:
        v = float(val)
        return max(lo, min(hi, v))
    except (TypeError, ValueError):
        return default


def _is_valid_hex(val: Any) -> bool:
    return bool(isinstance(val, str) and re.fullmatch(r"#[0-9A-Fa-f]{6}", val.strip()))


def _available_storey_ids(spec: dict[str, Any]) -> list[str]:
    out: list[str] = []
    for st in spec.get("storeys") or []:
        if not isinstance(st, dict):
            continue
        sid = str(st.get("id") or "").strip().upper()
        if not sid or sid == "ROOF" or st.get("is_roof"):
            continue
        if sid not in out:
            out.append(sid)
    if not out:
        floors = max(1, min(6, int(spec.get("floors") or (spec.get("exterior") or {}).get("floors") or 2)))
        out = [f"F{i}" for i in range(1, floors + 1)]
    return out


def _normalize_storey_id(raw_sid: Any, avail: list[str]) -> str:
    s = str(raw_sid or "").strip().upper()
    if s in avail:
        return s
    m = re.search(r"(\d+)", s)
    if m:
        cand = f"F{m.group(1)}"
        if cand in avail:
            return cand
    return "F2" if "F2" in avail else avail[-1]


def _extract_louver_storeys(n: str, spec: dict[str, Any]) -> list[str]:
    avail = _available_storey_ids(spec)
    upper_avail = [s for s in avail if s != "F1"] or list(avail)

    if any(k in n for k in ("tat ca cac tang", "cac tang tren", "toan bo mat tien", "moi tang")):
        return upper_avail

    # Multi-storey ranges or pairs: "tầng 2-3", "tầng 2 và 3", "tầng 2, 3"
    m_range = re.search(r"tang\s*(\d)\s*(?:-|den|toi)\s*(\d)", n)
    if m_range:
        lo, hi = int(m_range.group(1)), int(m_range.group(2))
        if lo > hi:
            lo, hi = hi, lo
        matched = [f"F{k}" for k in range(lo, hi + 1) if f"F{k}" in avail]
        if matched:
            return matched

    m_pair = re.search(r"tang\s*(\d)\s*(?:va|,|&)\s*(\d)", n)
    if m_pair:
        matched: list[str] = []
        for g in (m_pair.group(1), m_pair.group(2)):
            sid = f"F{g}"
            if sid in avail and sid not in matched:
                matched.append(sid)
        if matched:
            return matched

    # Single storey mentions ("tầng 1..6" or "tầng trệt")
    explicit_singles: list[str] = []
    if any(k in n for k in ("tang tret", "tret")):
        if "F1" in avail:
            explicit_singles.append("F1")
    for m_t in re.finditer(r"tang\s*(\d)", n):
        sid = f"F{m_t.group(1)}"
        if sid in avail and sid not in explicit_singles:
            explicit_singles.append(sid)
    if explicit_singles:
        return explicit_singles

    # Southern VN convention: "lầu 1" = F2, "lầu 2" = F3, etc.
    for m_l in re.finditer(r"lau\s*(\d)", n):
        sid = f"F{int(m_l.group(1)) + 1}"
        if sid in avail:
            return [sid]

    return ["F2"] if "F2" in avail else [avail[0]]


def _is_pure_question_without_edit(n: str) -> bool:
    question_hints = (
        "?",
        "bao nhieu",
        "may vien",
        "may thanh",
        "gia bao nhieu",
        "co nen",
        "so sanh",
        "tu van",
        "la gi",
        "hien tai",
        "kiem tra",
        "xem thu",
    )
    if not any(q in n for q in question_hints):
        return False

    consultative_hints = ("bao nhieu", "may vien", "may thanh", "gia bao nhieu", "co nen", "so sanh", "tu van")
    imperative_req = ("giup ", "giup?", "nhe", "nha", "luon", "ngay", "thuc hien", "ap dung")
    if any(c in n for c in consultative_hints) and not any(r in n for r in imperative_req):
        return True

    action_verbs = (
        "them",
        "lap",
        "gan",
        "doi",
        "thay",
        "chuyen",
        "lop",
        "dung",
        "lam ",
        "bo ",
        "xoa",
        "go ",
        "thao ",
        "sua",
        "chinh",
        "xu ly",
        "chong nang",
        "che nang",
        "chan nang",
        "tang ",
        "giam ",
        "xoay ",
        "bo tri",
        "add ",
        "remove ",
        "change ",
        "switch ",
    )
    return not any(v in n for v in action_verbs)


def _extract_louver_calls(raw: str, n: str, spec: dict[str, Any]) -> list[dict[str, Any]]:
    remove_phrases = (
        "bo lam",
        "xoa lam",
        "go lam",
        "thao lam",
        "khong lam lam",
        "khong can lam",
        "tat lam",
        "bo he lam",
        "xoa he lam",
        "bo thanh lam",
        "xoa thanh lam",
        "bo nan che nang",
        "remove louver",
        "delete louver",
    )
    has_remove = any(k in n for k in remove_phrases)

    facade = "auto"
    if any(k in n for k in ("mat sau", "phia sau", "mat hau")):
        facade = "rear"
    elif any(k in n for k in ("ben trai", "hong trai", "mat trai")):
        facade = "left"
    elif any(k in n for k in ("ben phai", "hong phai", "mat phai")):
        facade = "right"
    elif any(k in n for k in ("mat tien", "phia truoc", "mat truoc", "mat chinh")):
        facade = "front"

    if has_remove:
        explicit_storey: str | None = None
        if "tang" in n or "lau" in n or "tret" in n:
            explicit_storey = _extract_louver_storeys(n, spec)[0]
        params: dict[str, Any] = {"facade": "all" if facade == "auto" else facade}
        if explicit_storey:
            params["storey_id"] = explicit_storey
        return [{"tool": "bim_remove_louver_system", "params": params}]

    direct_louver_phrases = (
        "lam go",
        "lam nhom",
        "lam chan nang",
        "lam che nang",
        "lam mat tien",
        "lam trang tri",
        "lam 3d",
        "lam dung",
        "lam ngang",
        "lam xoay",
        "lam so le",
        "lam ngau nhien",
        "he lam",
        "thanh lam",
        "nan go",
        "nan nhom",
        "nan che nang",
        "nan chan nang",
        "louver",
        "sun shading",
        "sunshade",
        "brise soleil",
        "go nhua mat tien",
    )
    word_lam_context = bool(re.search(r"\blam\b", n)) and any(
        ctx in n
        for ctx in (
            "mat tien",
            "tang",
            "lau",
            "nang",
            "xoay",
            "ngang",
            "dung",
            "nhom",
            "go",
            "che",
            "chan",
            "them",
            "lap",
            "gan",
            "bo tri",
            "doi",
            "sua",
            "thua",
            "day",
            "buoc",
        )
    )
    heat_signal = any(
        k in n
        for k in (
            "nang tay",
            "huong tay",
            "nang chieu",
            "nang gat",
            "chieu xien",
            "bi nong",
            "nong qua",
            "choi nang",
            "chong nang",
            "chan nang",
            "che nang",
            "giam nang",
        )
    )
    heat_action = any(
        k in n
        for k in (
            "them",
            "lap",
            "gan",
            "lam",
            "xu ly",
            "giup",
            "giam",
            "che",
            "chan",
            "chong",
            "bo tri",
            "thiet ke",
            "cho ",
            "vao ",
        )
    )
    pure_roof_heat = ("mai" in n or "san thuong" in n) and "mat tien" not in n and "lam" not in n
    indirect_sun_louver = heat_signal and heat_action and not pure_roof_heat

    if not (any(p in n for p in direct_louver_phrases) or word_lam_context or indirect_sun_louver):
        return []

    orientation = "horizontal" if any(k in n for k in ("lam ngang", "thanh ngang", "nam ngang", "horizontal")) else "vertical"

    pattern = "uniform"
    if any(k in n for k in ("so le", "xen ke", "alternating")):
        pattern = "alternating"
    elif any(k in n for k in ("ngau nhien", "tu nhien", "pha cach", "random")):
        pattern = "random_natural"

    material = "wood_plastic"
    if any(k in n for k in ("champagne", "vang dong", "mau dong", "nhom vang")):
        material = "champagne_alu"
    elif any(k in n for k in ("nhom", "kim loai", "sat ", "thep", "alu", "aluminum", "lam den", "son tinh dien")):
        material = "aluminum"
    elif any(k in n for k in ("teak", "go tu nhien", "oc cho", "walnut", "go that", "go dam")):
        material = "teak_wood"

    n_for_louver_angle = re.sub(
        r"(?:do\s*doc|goc\s*doc|doc|pitch)\s*(?:mai\s*)?(?:len|xuong|thanh|=)?\s*\d{1,2}\s*(?:do|°)?",
        " ",
        n,
    )
    blade_angle: float | None = None
    m_ang = (
        re.search(r"(?:xoay|nghieng|goc)\s*(\d{1,2})\s*(?:do|°)?", n_for_louver_angle)
        or re.search(r"\b(\d{1,2})\s*(?:do|°)", n_for_louver_angle)
    )
    if m_ang:
        blade_angle = _clamp_f(m_ang.group(1), 0.0, 60.0)
    elif heat_signal:
        blade_angle = 30.0

    spacing_mm = 120.0
    m_sp = re.search(r"(?:buoc|cach nhau|khoang cach)\s*(\d+(?:[.,]\d+)?)\s*(mm|cm)", n)
    if m_sp:
        val = float(m_sp.group(1).replace(",", "."))
        if m_sp.group(2) == "cm":
            val *= 10.0
        spacing_mm = _clamp_f(val, 40.0, 400.0, 120.0) or 120.0
    elif any(k in n for k in ("day hon", "kin hon", "mau hon")):
        spacing_mm = 85.0
    elif any(k in n for k in ("thua hon", "thoang hon", "rong hon")):
        spacing_mm = 170.0

    coverage_ratio = 0.45
    if any(k in n for k in ("phu kin", "kin mat tien", "toan bo mat tien")):
        coverage_ratio = 0.78
    elif any(k in n for k in ("mot ben", "diem nhan")):
        coverage_ratio = 0.35

    storeys = _extract_louver_storeys(n, spec)
    calls: list[dict[str, Any]] = []
    for sid in storeys:
        params_item: dict[str, Any] = {
            "facade": facade,
            "storey_id": sid,
            "orientation": orientation,
            "pattern": pattern,
            "material": material,
            "spacing_mm": round(spacing_mm, 1),
            "coverage_ratio": round(coverage_ratio, 2),
        }
        if blade_angle is not None:
            params_item["blade_angle_deg"] = round(blade_angle, 1)
        calls.append({"tool": "bim_add_louver_system", "params": params_item})
    return calls


def _extract_roof_tile_hex(raw: str, n: str, spec: dict[str, Any]) -> str | None:
    raw_nfc_low = unicodedata.normalize("NFC", raw).lower()
    for pat, hx in _ROOF_TILE_ACCENTED_COLORS:
        if pat.search(raw_nfc_low):
            return hx
    for kws, hx in _ROOF_TILE_NORM_COLORS:
        if any(k in n for k in kws):
            return hx
    existing_hex = (spec.get("exterior") or {}).get("roofHex")
    if _is_valid_hex(existing_hex) and (spec.get("vn_smart_roof") or (spec.get("exterior") or {}).get("roofKind") in ("japanese", "thai", "mansard")):
        return str(existing_hex).upper()
    return None


def _current_smart_roof_style(spec: dict[str, Any]) -> str | None:
    sr = spec.get("vn_smart_roof") or {}
    sr_style = (sr.get("metrics") or {}).get("roof_style")
    if sr_style in _ROOF_STYLE_VALUES:
        return str(sr_style)
    kind = str((spec.get("exterior") or {}).get("roofKind") or "").lower()
    if kind in ("japanese", "hip"):
        return "mai_nhat"
    if kind in ("thai", "gable"):
        return "mai_thai"
    if kind == "mansard":
        return "mansard"
    return None


def _extract_smart_roof_calls(raw: str, n: str, spec: dict[str, Any]) -> list[dict[str, Any]]:
    style: str | None = None
    if any(k in n for k in ("mai nhat", "kieu nhat", "mai tu dien", "mai doc 4 phia", "mai 4 phia", "japanese roof", "hip roof", "ngoi nhat")):
        style = "mai_nhat"
    elif any(k in n for k in ("mai thai", "kieu thai", "mai chu a", "mai doc cao", "thai roof", "ngoi thai")):
        style = "mai_thai"
    elif any(k in n for k in ("mansard", "mai vuong mien", "vuong mien", "mai lau dai", "mai phap", "mai hinh thang", "mai tan co dien", "mai da phien")):
        style = "mansard"

    if style is None and any(k in n for k in ("mai bang", "flat roof", "do bang mai")):
        if spec.get("vn_smart_roof"):
            return [{"tool": "bim_clear_vn_smart_roof", "params": {}}]
        return []

    tile_hex = _extract_roof_tile_hex(raw, n, spec)
    pitch_deg: float | None = None
    m_pitch = re.search(r"(?:do\s*doc|goc\s*doc|doc|pitch)\s*(?:mai\s*)?(?:len|xuong|thanh|=)?\s*(\d{1,2})\s*(?:do|°)?", n)
    if m_pitch:
        pitch_deg = _clamp_f(m_pitch.group(1), 12.0, 75.0)
    elif "doc hon" in n and ("mai" in n or "ngoi" in n):
        cur_pitch = float(((spec.get("vn_smart_roof") or {}).get("metrics") or {}).get("pitch_deg") or 26.0)
        pitch_deg = min(75.0, cur_pitch + 5.0)
    elif any(k in n for k in ("thoai hon", "doc thap hon")) and ("mai" in n or "ngoi" in n):
        cur_pitch = float(((spec.get("vn_smart_roof") or {}).get("metrics") or {}).get("pitch_deg") or 26.0)
        pitch_deg = max(12.0, cur_pitch - 5.0)

    overhang_mm: float | None = None
    m_ov = re.search(r"(?:vuon|dua|nho)\s*(?:mai\s*)?(?:ra\s*)?(\d+(?:[.,]\d+)?)\s*(mm|cm|m)\b", n)
    if m_ov:
        ov_val = float(m_ov.group(1).replace(",", "."))
        unit = m_ov.group(2)
        if unit == "m":
            ov_val *= 1000.0
        elif unit == "cm":
            ov_val *= 10.0
        overhang_mm = _clamp_f(ov_val, 200.0, 1500.0)

    truss_sp_mm: float | None = None
    m_tr = re.search(r"(?:vi keo|keo thep|xa go)\s*(?:cach(?:\s*nhau)?\s*)?(\d+(?:[.,]\d+)?)\s*(mm|cm|m)\b", n)
    if m_tr:
        tr_val = float(m_tr.group(1).replace(",", "."))
        unit = m_tr.group(2)
        if unit == "m":
            tr_val *= 1000.0
        elif unit == "cm":
            tr_val *= 10.0
        truss_sp_mm = _clamp_f(tr_val, 600.0, 2000.0)

    if style is None:
        roof_edit_hint = any(k in n for k in ("ngoi", "lop ngoi", "mai ngoi", "vi keo", "khung mai", "do doc mai", "dua mai", "vuon mai", "mau ngoi", "mau mai"))
        if roof_edit_hint and (tile_hex is not None or pitch_deg is not None or overhang_mm is not None or truss_sp_mm is not None or any(v in n for v in ("doi", "thay", "lop", "sua", "chinh", "dung", "tang", "giam", "mau"))):
            style = _current_smart_roof_style(spec) or "mai_nhat"

    if style is None:
        return []

    params: dict[str, Any] = {
        "roof_style": style,
        "tile_color_hex": tile_hex or "#334155",
    }
    if pitch_deg is not None:
        params["pitch_deg"] = round(pitch_deg, 1)
    if overhang_mm is not None:
        params["overhang_mm"] = round(overhang_mm, 1)
    if truss_sp_mm is not None:
        params["truss_spacing_mm"] = round(truss_sp_mm, 1)
    return [{"tool": "bim_build_vn_smart_roof", "params": params}]


def _extract_gate_fence_calls(raw: str, n: str, spec: dict[str, Any]) -> list[dict[str, Any]]:
    del raw
    if not any(k in n for k in ("cong ", "cua cong", "hang rao", "tuong rao", "cong rao", "nhom duc", "cong cnc")):
        return []
    if any(k in n for k in ("xoa cong", "bo cong", "xoa rao", "bo hang rao", "bo tuong rao")):
        return [{"tool": "bim_clear_vn_gate_fence", "params": {}}]

    gate_style = "alu_cast" if any(k in n for k in ("nhom duc", "tan co dien", "duc dong")) else (
        "wood_slat" if any(k in n for k in ("nan go", "cong go", "gia go")) else "cnc_steel"
    )
    leaves = 2 if any(k in n for k in ("2 canh", "hai canh")) else 4
    fence_style = "brick_iron" if any(k in n for k in ("song sat", "sat my thuat")) else (
        "solid_concrete" if any(k in n for k in ("rao kin", "xay kin")) else "brick_wood_slat"
    )
    has_canopy = any(k in n for k in ("mai cong", "mai sanh cong", "mai che cong"))
    has_side_gate = not any(k in n for k in ("khong cong phu", "bo cong phu", "khong cua phu"))

    params: dict[str, Any] = {
        "gate_style": gate_style,
        "leaves": leaves,
        "fence_style": fence_style,
        "has_canopy": has_canopy,
        "has_side_gate": has_side_gate,
    }
    m_w = re.search(r"(?:cong[^0-9]{0,20}|rong\s*)(\d+(?:[.,]\d+)?)\s*(?:m|met)\b", n)
    if m_w:
        gw = _clamp_f(float(m_w.group(1).replace(",", ".")) * 1000.0, 2000.0, 8000.0)
        if gw:
            params["gate_width_mm"] = round(gw, 1)
    elif isinstance(spec.get("vn_gate_fence"), dict):
        cur_w = (spec["vn_gate_fence"].get("metrics") or {}).get("gate_width_m")
        if cur_w:
            params["gate_width_mm"] = round(float(cur_w) * 1000.0, 1)
    return [{"tool": "bim_build_vn_gate_fence", "params": params}]


def _extract_kitchen_cabinet_calls(raw: str, n: str, spec: dict[str, Any]) -> list[dict[str, Any]]:
    del raw, spec
    if not any(k in n for k in ("tu bep", "dao bep", "bep chu l", "bep chu u", "bep chu i", "ban dao bep", "ke bep")):
        return []
    if any(k in n for k in ("xoa tu bep", "bo tu bep")):
        return [{"tool": "bim_clear_vn_kitchen_cabinet", "params": {}}]

    layout = "u_shape" if ("chu u" in n or "u-shape" in n) else ("i_shape" if ("chu i" in n or "i-shape" in n or "bep thang" in n) else "l_shape")
    has_island = any(k in n for k in ("dao bep", "ban dao", "island")) and not any(k in n for k in ("bo dao", "khong dao"))
    material = "oak_wood" if ("go soi" in n or "go tu nhien" in n or "oc cho" in n) else (
        "mdf_melamine" if "melamine" in n else ("picomat_white" if "picomat" in n else "mdf_acrylic")
    )
    stone_type = "black_granite" if ("da den" in n or "kim sa" in n or "granite" in n) else (
        "cream_marble" if ("da kem" in n or "marble" in n) else "white_quartz"
    )
    params: dict[str, Any] = {
        "layout": layout,
        "storey_id": "F1",
        "has_island": has_island,
        "material": material,
        "stone_type": stone_type,
    }
    m_isl = re.search(r"(?:dao\s*bep|island)[^0-9]{0,18}(\d+(?:[.,]\d+)?)\s*(?:m|met)\b", n)
    if m_isl:
        il = _clamp_f(float(m_isl.group(1).replace(",", ".")) * 1000.0, 1200.0, 3200.0)
        if il:
            params["island_length_mm"] = round(il, 1)
    return [{"tool": "bim_build_vn_kitchen_cabinet", "params": params}]


def parse_parametric_kit_from_text(message: str, spec: dict[str, Any]) -> list[dict[str, Any]]:
    """Parse varied natural Vietnamese/English text into Agent-First Parametric Kit calls."""
    raw = str(message or "").strip()
    if not raw:
        return []
    n = _norm(raw)
    if _is_pure_question_without_edit(n):
        return []

    calls: list[dict[str, Any]] = []
    calls.extend(_extract_louver_calls(raw, n, spec))
    calls.extend(_extract_smart_roof_calls(raw, n, spec))
    calls.extend(_extract_gate_fence_calls(raw, n, spec))
    calls.extend(_extract_kitchen_cabinet_calls(raw, n, spec))
    return calls


def sanitize_parametric_kit_calls(raw_calls: Any, spec: dict[str, Any]) -> list[dict[str, Any]]:
    """Validate and normalize LLM-emitted `parametric_kit_calls` entries."""
    if not isinstance(raw_calls, list):
        return []
    avail = _available_storey_ids(spec)
    out: list[dict[str, Any]] = []

    for item in raw_calls[:6]:
        if not isinstance(item, dict):
            continue
        raw_tool = str(item.get("tool") or item.get("name") or "").strip().lower()
        tool = _TOOL_ALIASES.get(raw_tool)
        if tool not in _ALL_KIT_TOOLS:
            continue

        raw_p = item.get("params") if isinstance(item.get("params"), dict) else item.get("args") if isinstance(item.get("args"), dict) else {}
        if tool == "bim_add_louver_system":
            facade = str(raw_p.get("facade") or "auto").strip().lower()
            if facade not in _FACADE_VALUES:
                facade = "auto"
            orient = str(raw_p.get("orientation") or "vertical").strip().lower()
            if orient not in _ORIENTATION_VALUES:
                orient = "vertical"
            pat = str(raw_p.get("pattern") or "uniform").strip().lower()
            if pat not in _PATTERN_VALUES:
                pat = "uniform"
            mat = str(raw_p.get("material") or "wood_plastic").strip().lower()
            if mat not in _MATERIAL_VALUES:
                mat = "wood_plastic"
            clean_p: dict[str, Any] = {
                "facade": facade,
                "storey_id": _normalize_storey_id(raw_p.get("storey_id"), avail),
                "orientation": orient,
                "pattern": pat,
                "material": mat,
                "slat_width_mm": round(_clamp_f(raw_p.get("slat_width_mm"), 25.0, 200.0, 60.0) or 60.0, 1),
                "slat_depth_mm": round(_clamp_f(raw_p.get("slat_depth_mm"), 40.0, 350.0, 120.0) or 120.0, 1),
                "spacing_mm": round(_clamp_f(raw_p.get("spacing_mm"), 40.0, 400.0, 120.0) or 120.0, 1),
                "coverage_ratio": round(_clamp_f(raw_p.get("coverage_ratio"), 0.2, 1.0, 0.45) or 0.45, 2),
                "cutout_openings": bool(raw_p.get("cutout_openings", True)),
            }
            if raw_p.get("blade_angle_deg") is not None:
                ang = _clamp_f(raw_p.get("blade_angle_deg"), 0.0, 60.0)
                if ang is not None:
                    clean_p["blade_angle_deg"] = round(ang, 1)
            out.append({"tool": tool, "params": clean_p})

        elif tool == "bim_remove_louver_system":
            facade = str(raw_p.get("facade") or "all").strip().lower()
            if facade not in (_FACADE_VALUES | {"all"}):
                facade = "all"
            clean_p = {"facade": facade}
            if raw_p.get("storey_id"):
                clean_p["storey_id"] = _normalize_storey_id(raw_p.get("storey_id"), avail)
            out.append({"tool": tool, "params": clean_p})

        elif tool == "bim_build_vn_smart_roof":
            rs_raw = str(raw_p.get("roof_style") or "mai_nhat").strip().lower()
            rs = vn_smart_roof._normalize_roof_style(rs_raw)
            if rs not in _ROOF_STYLE_VALUES:
                rs = "mai_nhat"
            hx = raw_p.get("tile_color_hex")
            clean_p = {
                "roof_style": rs,
                "tile_color_hex": str(hx).upper() if _is_valid_hex(hx) else "#334155",
            }
            if raw_p.get("pitch_deg") is not None:
                pv = _clamp_f(raw_p.get("pitch_deg"), 12.0, 75.0)
                if pv is not None:
                    clean_p["pitch_deg"] = round(pv, 1)
            if raw_p.get("overhang_mm") is not None:
                ov = _clamp_f(raw_p.get("overhang_mm"), 200.0, 1500.0)
                if ov is not None:
                    clean_p["overhang_mm"] = round(ov, 1)
            if raw_p.get("truss_spacing_mm") is not None:
                tv = _clamp_f(raw_p.get("truss_spacing_mm"), 600.0, 2000.0)
                if tv is not None:
                    clean_p["truss_spacing_mm"] = round(tv, 1)
            out.append({"tool": tool, "params": clean_p})

        elif tool == "bim_clear_vn_smart_roof":
            out.append({"tool": tool, "params": {}})

        elif tool == "bim_build_vn_gate_fence":
            gs = str(raw_p.get("gate_style") or "cnc_steel").strip().lower()
            if gs not in _GATE_STYLE_VALUES:
                gs = "cnc_steel"
            fs = str(raw_p.get("fence_style") or "brick_wood_slat").strip().lower()
            if fs not in _FENCE_STYLE_VALUES:
                fs = "brick_wood_slat"
            clean_p = {
                "gate_style": gs,
                "leaves": 2 if int(raw_p.get("leaves") or 4) <= 2 else 4,
                "fence_style": fs,
                "has_canopy": bool(raw_p.get("has_canopy", False)),
                "has_side_gate": bool(raw_p.get("has_side_gate", True)),
            }
            if raw_p.get("gate_width_mm") is not None:
                gw = _clamp_f(raw_p.get("gate_width_mm"), 2000.0, 8000.0)
                if gw is not None:
                    clean_p["gate_width_mm"] = round(gw, 1)
            out.append({"tool": tool, "params": clean_p})

        elif tool == "bim_clear_vn_gate_fence":
            out.append({"tool": tool, "params": {}})

        elif tool == "bim_build_vn_kitchen_cabinet":
            lyt = str(raw_p.get("layout") or "l_shape").strip().lower()
            if lyt not in _KITCHEN_LAYOUT_VALUES:
                lyt = "l_shape"
            kmat = str(raw_p.get("material") or "mdf_acrylic").strip().lower()
            if kmat not in _KITCHEN_MAT_VALUES:
                kmat = "mdf_acrylic"
            kst = str(raw_p.get("stone_type") or "white_quartz").strip().lower()
            if kst not in _KITCHEN_STONE_VALUES:
                kst = "white_quartz"
            clean_p = {
                "layout": lyt,
                "storey_id": _normalize_storey_id(raw_p.get("storey_id") or "F1", avail),
                "has_island": bool(raw_p.get("has_island", False)),
                "island_length_mm": round(_clamp_f(raw_p.get("island_length_mm"), 1200.0, 3200.0, 1800.0) or 1800.0, 1),
                "material": kmat,
                "stone_type": kst,
            }
            out.append({"tool": tool, "params": clean_p})

        elif tool == "bim_clear_vn_kitchen_cabinet":
            out.append({"tool": tool, "params": {}})

    return out


def merge_parametric_kit_calls(
    rule_calls: list[dict[str, Any]],
    ai_calls: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Merge deterministic rule calls and LLM semantic calls with contradiction guards."""
    if not ai_calls:
        return [copy.deepcopy(c) for c in (rule_calls or [])]
    if not rule_calls:
        return [copy.deepcopy(c) for c in ai_calls]

    ai_tools = {str(c.get("tool") or "") for c in ai_calls}
    base_rules: list[dict[str, Any]] = []
    for rc in rule_calls:
        rt = str(rc.get("tool") or "")
        if rt == "bim_add_louver_system" and "bim_remove_louver_system" in ai_tools:
            continue
        if rt == "bim_remove_louver_system" and "bim_add_louver_system" in ai_tools:
            continue
        if rt == "bim_build_vn_smart_roof" and "bim_clear_vn_smart_roof" in ai_tools:
            continue
        if rt == "bim_clear_vn_smart_roof" and "bim_build_vn_smart_roof" in ai_tools:
            continue
        if rt == "bim_build_vn_gate_fence" and "bim_clear_vn_gate_fence" in ai_tools:
            continue
        if rt == "bim_clear_vn_gate_fence" and "bim_build_vn_gate_fence" in ai_tools:
            continue
        if rt == "bim_build_vn_kitchen_cabinet" and "bim_clear_vn_kitchen_cabinet" in ai_tools:
            continue
        if rt == "bim_clear_vn_kitchen_cabinet" and "bim_build_vn_kitchen_cabinet" in ai_tools:
            continue
        base_rules.append(copy.deepcopy(rc))

    merged: list[dict[str, Any]] = list(base_rules)

    def _sig(c: dict[str, Any]) -> tuple[str, str]:
        t = str(c.get("tool") or "")
        p = c.get("params") or {}
        if t == "bim_add_louver_system":
            return (t, str(p.get("storey_id") or "F2"))
        return (t, "*")

    idx_by_sig = {_sig(c): i for i, c in enumerate(merged)}
    for ac in ai_calls:
        sig = _sig(ac)
        if sig in idx_by_sig:
            dst = merged[idx_by_sig[sig]]
            dst_p = dict(dst.get("params") or {})
            for k, v in (ac.get("params") or {}).items():
                if v is not None:
                    dst_p[k] = v
            dst["params"] = dst_p
        else:
            idx_by_sig[sig] = len(merged)
            merged.append(copy.deepcopy(ac))
    return merged


def filter_conflicting_bim_cad_parsed(
    bim_cad_parsed: dict[str, Any],
    kit_calls: list[dict[str, Any]],
) -> dict[str, Any]:
    """Prevent duplicate louver/mansard B-Rep meshes when the Agent-First kit handles them."""
    if not bim_cad_parsed.get("matched") or not kit_calls:
        return bim_cad_parsed

    kit_tools = {str(c.get("tool") or "") for c in kit_calls}
    handles_louvers = bool(kit_tools & {"bim_add_louver_system", "bim_remove_louver_system"})
    handles_roof = bool(kit_tools & {"bim_build_vn_smart_roof", "bim_clear_vn_smart_roof"})
    if not (handles_louvers or handles_roof):
        return bim_cad_parsed

    kept_calls: list[dict[str, Any]] = []
    drop_louver = False
    drop_roof = False
    for tc in bim_cad_parsed.get("tool_calls") or []:
        tname = str(tc.get("tool") or "")
        p = tc.get("params") or {}
        if handles_louvers and tname == "create_facade_louver_array":
            drop_louver = True
            continue
        if handles_roof and tname == "create_custom_roof_brep" and str(p.get("roof_form") or "") == "mansard":
            drop_roof = True
            continue
        kept_calls.append(tc)

    kept_summaries = []
    for s in bim_cad_parsed.get("summary_vi") or []:
        sn = _norm(s)
        if drop_louver and ("lam chan nang" in sn or "he lam" in sn):
            continue
        if drop_roof and "mansard" in sn:
            continue
        kept_summaries.append(s)

    return {
        **bim_cad_parsed,
        "matched": bool(kept_calls),
        "tool_calls": kept_calls,
        "summary_vi": kept_summaries,
    }


def apply_parametric_kit_calls_in_memory(
    spec: dict[str, Any],
    calls: list[dict[str, Any]],
) -> tuple[dict[str, Any], list[str], dict[str, Any]]:
    """Apply `Auto Lam` & `VN Smart Roof` calls directly onto `spec` in memory without disk I/O."""
    if not calls:
        return spec, [], {}

    sim = spec
    notes: list[str] = []
    metrics_out: dict[str, Any] = {}

    for call in calls:
        tool = str(call.get("tool") or "")
        p = dict(call.get("params") or {})

        if tool == "bim_add_louver_system":
            compiled = louver_system.compile_louver_system(
                sim,
                facade=str(p.get("facade") or "auto"),
                storey_id=str(p.get("storey_id") or "F2"),
                orientation=str(p.get("orientation") or "vertical"),
                pattern=str(p.get("pattern") or "uniform"),
                material=str(p.get("material") or "wood_plastic"),
                slat_width_mm=float(p.get("slat_width_mm") or 60.0),
                slat_depth_mm=float(p.get("slat_depth_mm") or 120.0),
                spacing_mm=float(p.get("spacing_mm") or 120.0),
                blade_angle_deg=p.get("blade_angle_deg"),
                coverage_ratio=float(p.get("coverage_ratio") or 0.45),
                cutout_openings=bool(p.get("cutout_openings", True)),
            )
            existing = [
                it for it in (sim.get("parametric_louvers") or [])
                if isinstance(it, dict) and it.get("id") != compiled["id"]
            ]
            existing.append({
                "id": compiled["id"],
                "metrics": compiled["metrics"],
                "blueprint_elements": compiled["blueprint_elements"],
            })
            sim["parametric_louvers"] = existing

            qto_rec = compiled["qto_record"]
            existing_qto = [
                it for it in (sim.get("parametric_qto_elements") or [])
                if isinstance(it, dict) and it.get("element_id") != qto_rec["element_id"]
            ]
            existing_qto.append(qto_rec)
            sim["parametric_qto_elements"] = existing_qto

            arch_plan = sim.setdefault("architectural_plan", {})
            if isinstance(arch_plan.get("build_plan"), dict):
                arch_plan["build_plan"].setdefault("facade_components", {})["has_wood_louvers"] = True

            m = compiled["metrics"]
            notes.append(f"Auto Lam mặt {m['facade']} ({m['storey_id']}): {m['slat_count']} thanh = {m['total_linear_m']} md")
            notes.append(compiled["solar_recommendation"]["reason_vi"])
            metrics_out["louver_linear_m"] = round(float(metrics_out.get("louver_linear_m") or 0.0) + float(m["total_linear_m"]), 2)
            metrics_out["slat_count"] = int(metrics_out.get("slat_count") or 0) + int(m["slat_count"])

        elif tool == "bim_remove_louver_system":
            target_facade = str(p.get("facade") or "all").lower()
            target_sid = str(p.get("storey_id") or "").upper()
            before_louvers = [it for it in (sim.get("parametric_louvers") or []) if isinstance(it, dict)]
            kept_louvers = []
            removed_qto_ids: set[str] = set()
            for it in before_louvers:
                lm = it.get("metrics") or {}
                f_match = target_facade in ("all", "auto") or str(lm.get("facade") or "").lower() == target_facade
                s_match = (not target_sid) or str(lm.get("storey_id") or "").upper() == target_sid
                if f_match and s_match:
                    removed_qto_ids.add(f"PARAM-{it.get('id')}")
                else:
                    kept_louvers.append(it)
            sim["parametric_louvers"] = kept_louvers
            if removed_qto_ids:
                sim["parametric_qto_elements"] = [
                    it for it in (sim.get("parametric_qto_elements") or [])
                    if isinstance(it, dict) and it.get("element_id") not in removed_qto_ids
                ]
                notes.append(f"Đã gỡ {len(removed_qto_ids)} hệ lam chắn nắng tham số")
            else:
                notes.append("Tắt hệ lam mặt tiền")
            arch_plan = sim.get("architectural_plan") or {}
            if not kept_louvers and isinstance(arch_plan.get("build_plan"), dict):
                arch_plan["build_plan"].setdefault("facade_components", {})["has_wood_louvers"] = False

        elif tool == "bim_build_vn_smart_roof":
            compiled = vn_smart_roof.compile_vn_smart_roof(
                sim,
                roof_style=str(p.get("roof_style") or "mai_nhat"),
                pitch_deg=p.get("pitch_deg"),
                overhang_mm=p.get("overhang_mm"),
                truss_spacing_mm=float(p.get("truss_spacing_mm") or 1200.0),
                tile_color_hex=str(p.get("tile_color_hex") or "#334155"),
            )
            m = compiled["metrics"]
            sim["vn_smart_roof"] = {
                "metrics": m,
                "blueprint_elements": compiled["blueprint_elements"],
            }
            ext = sim.setdefault("exterior", {})
            ext["roofKind"] = m["ext_roof_kind"]
            ext["roofType"] = m["label_vi"]
            ext["roofHex"] = str(p.get("tile_color_hex") or "#334155")
            ext_cfg = sim.setdefault("exterior_config", {})
            ext_cfg["roof_type"] = m["label_vi"]
            ext_cfg["roof_slope_deg"] = m["pitch_deg"]

            arch_plan = sim.setdefault("architectural_plan", {})
            if isinstance(arch_plan.get("build_plan"), dict):
                broof = arch_plan["build_plan"].setdefault("roof", {})
                broof["roof_kind"] = m["ext_roof_kind"]
                broof["slope_deg"] = m["pitch_deg"]
                broof["overhang_m"] = round(m["overhang_mm"] / 1000.0, 2)

            roof_qto_ids = {r["element_id"] for r in compiled["qto_records"]}
            existing_qto = [
                it for it in (sim.get("parametric_qto_elements") or [])
                if isinstance(it, dict) and it.get("element_id") not in roof_qto_ids
            ]
            existing_qto.extend(compiled["qto_records"])
            sim["parametric_qto_elements"] = existing_qto

            notes.append(f"Smart Roof {m['label_vi']} (dốc {m['pitch_deg']}°): {m['sloped_area_m2']} m² = {m['tile_count']} viên ngói")
            notes.append(f"Khung vì kèo thép nhẹ: {m['truss_count']} vì kèo = {m['steel_framing_kg']} kg · Ngói nóc {m['ridge_hip_linear_m']} md")
            metrics_out.update({
                "sloped_area_m2": m["sloped_area_m2"],
                "tile_count": m["tile_count"],
                "steel_framing_kg": m["steel_framing_kg"],
                "ridge_hip_linear_m": m["ridge_hip_linear_m"],
            })

        elif tool == "bim_clear_vn_smart_roof":
            had_roof = bool(sim.pop("vn_smart_roof", None))
            sim["parametric_qto_elements"] = [
                it for it in (sim.get("parametric_qto_elements") or [])
                if isinstance(it, dict) and not str(it.get("element_id") or "").startswith("PARAM-ROOF-")
            ]
            if had_roof:
                notes.append("Chuyển từ Mái Việt tham số sang cấu hình mái mới")

        elif tool == "bim_build_vn_gate_fence":
            compiled = vn_gate_fence.compile_vn_gate_fence(
                sim,
                gate_style=str(p.get("gate_style") or "cnc_steel"),
                leaves=int(p.get("leaves") or 4),
                gate_width_mm=p.get("gate_width_mm"),
                fence_style=str(p.get("fence_style") or "brick_wood_slat"),
                has_canopy=bool(p.get("has_canopy", False)),
                has_side_gate=bool(p.get("has_side_gate", True)),
            )
            m = compiled["metrics"]
            sim["vn_gate_fence"] = {"metrics": m, "blueprint_elements": compiled["blueprint_elements"]}
            sim["parametric_qto_elements"] = [
                it for it in (sim.get("parametric_qto_elements") or [])
                if isinstance(it, dict) and not str(it.get("element_id") or "").startswith(("PARAM-GATE-", "PARAM-FENCE-"))
            ] + compiled["qto_records"]
            if sim.get("landscape_elements"):
                sim["landscape_elements"] = [
                    ls for ls in sim["landscape_elements"]
                    if str(ls.get("work_code") or "") not in ("LANDSCAPE_MAIN_GATE_SET", "LANDSCAPE_FENCE_PERIM_M")
                ]
            notes.append(f"{m['label_vi']} {m['leaves']} cánh ({m['gate_area_m2']} m²) + Hàng rào {m['fence_linear_m']} md")
            metrics_out.update({"gate_area_m2": m["gate_area_m2"], "fence_linear_m": m["fence_linear_m"]})

        elif tool == "bim_clear_vn_gate_fence":
            had_gf = bool(sim.pop("vn_gate_fence", None))
            sim["parametric_qto_elements"] = [
                it for it in (sim.get("parametric_qto_elements") or [])
                if isinstance(it, dict) and not str(it.get("element_id") or "").startswith(("PARAM-GATE-", "PARAM-FENCE-"))
            ]
            if had_gf:
                notes.append("Đã gỡ hệ cổng & hàng rào tham số")

        elif tool == "bim_build_vn_kitchen_cabinet":
            compiled = vn_kitchen_cabinet.compile_vn_kitchen_cabinet(
                sim,
                layout=str(p.get("layout") or "l_shape"),
                storey_id=str(p.get("storey_id") or "F1"),
                has_island=bool(p.get("has_island", False)),
                island_length_mm=float(p.get("island_length_mm") or 1800.0),
                material=str(p.get("material") or "mdf_acrylic"),
                stone_type=str(p.get("stone_type") or "white_quartz"),
            )
            m = compiled["metrics"]
            sim["vn_kitchen_cabinet"] = {"metrics": m, "blueprint_elements": compiled["blueprint_elements"]}
            sim["parametric_qto_elements"] = [
                it for it in (sim.get("parametric_qto_elements") or [])
                if isinstance(it, dict) and not str(it.get("element_id") or "").startswith("PARAM-KITCHEN-")
            ] + compiled["qto_records"]
            notes.append(
                f"{m['label_vi']}: Tủ dưới {m['lower_linear_m']} md, tủ trên {m['upper_linear_m']} md"
                + (f", đảo bếp {m['island_linear_m']} md" if m["has_island"] else "")
            )
            metrics_out.update({"lower_linear_m": m["lower_linear_m"], "island_linear_m": m["island_linear_m"]})

        elif tool == "bim_clear_vn_kitchen_cabinet":
            had_kc = bool(sim.pop("vn_kitchen_cabinet", None))
            sim["parametric_qto_elements"] = [
                it for it in (sim.get("parametric_qto_elements") or [])
                if isinstance(it, dict) and not str(it.get("element_id") or "").startswith("PARAM-KITCHEN-")
            ]
            if had_kc:
                notes.append("Đã gỡ hệ tủ bếp & đảo bếp tham số")

    return sim, notes, metrics_out
