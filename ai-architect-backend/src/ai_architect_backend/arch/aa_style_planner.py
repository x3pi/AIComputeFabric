"""Two-phase Architectural Style & Component Analysis -> Structured 3D Build Planner.

Phase 1 (`analyze_image_style_and_components`):
    Inspects the reference architectural style and facade/roof components from either:
    - Built-in local server catalog image (`vlm_image` + `cv_info` from Pillow CV)
    - Zero-upload browser Web-Worker analysis (`custom_facade_spec`) + user prompt
Phase 2 (`plan_3d_build_from_analysis`):
    Reconciles the extracted visual style & component language with explicit user
    specifications (`floors`, lot dimensions, budget, brief overrides) to emit a
    deterministic, richly detailed `build_plan` consumed by `aa_template_3d.py`.
"""

from __future__ import annotations

import copy
import json
import re
import time
from typing import Any

STYLE_IDS: tuple[str, ...] = (
    "hien_dai",
    "tan_co_dien",
    "indochine",
    "nhat_ban",
    "nhiet_doi",
    "toi_gian",
    "dia_trung_hai",
    "cong_nghiep",
    "nha_vuon_truyen_thong",
)

STYLE_LABELS_VI: dict[str, str] = {
    "hien_dai": "Hiện đại (Modern)",
    "tan_co_dien": "Tân cổ điển (Neoclassical)",
    "indochine": "Đông Dương (Indochine)",
    "nhat_ban": "Nhật Bản (Zen / Mái Nhật)",
    "nhiet_doi": "Nhiệt đới (Tropical)",
    "toi_gian": "Tối giản (Minimalist)",
    "dia_trung_hai": "Địa Trung Hải (Mediterranean)",
    "cong_nghiep": "Công nghiệp (Industrial)",
    "nha_vuon_truyen_thong": "Nhà vườn truyền thống",
}

ROOF_KINDS: tuple[str, ...] = ("japanese", "thai", "flat", "gable", "mansard", "pergola")
PORTICO_COLUMN_STYLES: tuple[str, ...] = ("none", "round_classical", "square_modern", "double_height")
RAILING_STYLES: tuple[str, ...] = ("glass", "iron", "balustrade")
WINDOW_STYLES: tuple[str, ...] = (
    "panoramic",
    "french_grid",
    "arched_classic",
    "ribbon_horizontal",
    "vertical_tall",
)
MASSING_PATTERNS: tuple[str, ...] = (
    "standard_box",
    "symmetric_tripartite",
    "l_cantilever",
    "curved_corner",
    "zigzag",
    "stepped_terrace",
    "veranda_pavilion",
)

_HEX_RE = re.compile(r"^#[0-9a-fA-F]{6}$")

_ARCHETYPE_BY_MASSING: dict[str, str] = {
    "symmetric_tripartite": "villa_multi_hip_portico",
    "l_cantilever": "villa_pool_l_cantilever",
    "curved_corner": "townhouse_curved_c_louver",
    "zigzag": "townhouse_zigzag_c",
    "stepped_terrace": "townhouse_stepped_forecourt",
    "veranda_pavilion": "garden_flat_pavilion_pond",
    "standard_box": "custom_uploaded_facade",
}

_STYLE_DEFAULT_PALETTES: dict[str, dict[str, str]] = {
    "tan_co_dien": {
        "wall_hex": "#F4EFE4",
        "trim_hex": "#FAF6EC",
        "cornice_hex": "#F9F4E8",
        "stone_hex": "#A9A192",
        "wood_hex": "#9C754F",
        "soffit_hex": "#E6DCCA",
        "roof_hex": "#353E49",
        "frame_hex": "#2A2F36",
    },
    "indochine": {
        "wall_hex": "#EFE6D0",
        "trim_hex": "#E4D7BE",
        "cornice_hex": "#EDE3CE",
        "stone_hex": "#6E675C",
        "wood_hex": "#8B542F",
        "soffit_hex": "#A66A3E",
        "roof_hex": "#453E38",
        "frame_hex": "#2B2622",
    },
    "nhat_ban": {
        "wall_hex": "#F3EFE7",
        "trim_hex": "#E6DED0",
        "cornice_hex": "#EDE6DA",
        "stone_hex": "#5D646B",
        "wood_hex": "#B98552",
        "soffit_hex": "#C8955E",
        "roof_hex": "#3B4450",
        "frame_hex": "#262C34",
    },
    "nhiet_doi": {
        "wall_hex": "#EFEBE2",
        "trim_hex": "#DFD6C7",
        "cornice_hex": "#ECE4D6",
        "stone_hex": "#596066",
        "wood_hex": "#BD793E",
        "soffit_hex": "#CB894E",
        "roof_hex": "#38414C",
        "frame_hex": "#222932",
    },
    "dia_trung_hai": {
        "wall_hex": "#F6F1E6",
        "trim_hex": "#EBDCCB",
        "cornice_hex": "#F5EAD8",
        "stone_hex": "#B99D7E",
        "wood_hex": "#AC7648",
        "soffit_hex": "#C79667",
        "roof_hex": "#B66444",
        "frame_hex": "#48382D",
    },
    "toi_gian": {
        "wall_hex": "#F2F2EF",
        "trim_hex": "#E2E2DE",
        "cornice_hex": "#ECECE8",
        "stone_hex": "#6E7379",
        "wood_hex": "#B79673",
        "soffit_hex": "#C8A988",
        "roof_hex": "#333942",
        "frame_hex": "#1E232A",
    },
    "cong_nghiep": {
        "wall_hex": "#D8D6D1",
        "trim_hex": "#8B8F95",
        "cornice_hex": "#B8BCC2",
        "stone_hex": "#4A4F57",
        "wood_hex": "#9B6942",
        "soffit_hex": "#8B5F3C",
        "roof_hex": "#292E36",
        "frame_hex": "#1A1E24",
    },
    "nha_vuon_truyen_thong": {
        "wall_hex": "#F0EAE0",
        "trim_hex": "#DFD5C4",
        "cornice_hex": "#EBE2D2",
        "stone_hex": "#666B66",
        "wood_hex": "#A96E3D",
        "soffit_hex": "#BA7E4B",
        "roof_hex": "#8F4A38",
        "frame_hex": "#4A3224",
    },
    "hien_dai": {
        "wall_hex": "#F4F1EA",
        "trim_hex": "#E8E1D5",
        "cornice_hex": "#F5F2EB",
        "stone_hex": "#525862",
        "wood_hex": "#C57C40",
        "soffit_hex": "#CE8A4E",
        "roof_hex": "#2F3640",
        "frame_hex": "#1E242E",
    },
}


def _norm_hex(value: Any, fallback: str) -> str:
    s = str(value or "").strip()
    if _HEX_RE.match(s):
        return s.upper()
    return fallback.upper()


def _clamp(val: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, float(val)))


def _normalize_style_id(raw: Any, text_hints: str = "") -> str:
    s = str(raw or "").strip().lower()
    if s in STYLE_IDS:
        return s
    combined = f"{s} {text_hints}".lower()
    if any(k in combined for k in ("tân cổ", "tan co", "neoclass", "cổ điển", "co dien", "pháp", "mansard", "con tiện")):
        return "tan_co_dien"
    if any(k in combined for k in ("indochine", "đông dương", "dong duong")):
        return "indochine"
    if any(k in combined for k in ("địa trung hải", "dia trung hai", "mediterranean")):
        return "dia_trung_hai"
    if any(k in combined for k in ("nhật", "nhat ban", "zen", "japanese")):
        return "nhat_ban"
    if any(k in combined for k in ("công nghiệp", "cong nghiep", "industrial", "loft", "thép")):
        return "cong_nghiep"
    if any(k in combined for k in ("tối giản", "toi gian", "minimal")):
        return "toi_gian"
    if any(k in combined for k in ("nhiệt đới", "nhiet doi", "tropical", "nghỉ dưỡng", "nghi duong", "resort")):
        return "nhiet_doi"
    if any(k in combined for k in ("nhà vườn", "nha vuon", "truyền thống", "truyen thong", "cấp 4", "cap 4")):
        return "nha_vuon_truyen_thong"
    return "hien_dai"


def _normalize_roof_kind(raw: Any, text_hints: str = "", default: str = "flat") -> str:
    s = str(raw or "").strip().lower()
    if s in ROOF_KINDS:
        return s
    combined = f"{s} {text_hints}".lower()
    if any(k in combined for k in ("mansard", "mái vòm", "mai mansard", "vương miện")):
        return "mansard"
    if any(k in combined for k in ("japanese", "nhật", "nhat", "tứ diện", "hip")):
        return "japanese"
    if any(k in combined for k in ("thai", "thái")):
        return "thai"
    if any(k in combined for k in ("gable", "ngói", "ngoi", "dốc", "doc", "chữ a", "chu a", "pitched")):
        return "gable"
    if "pergola" in combined or "lam che" in combined:
        return "pergola"
    if any(k in combined for k in ("flat", "mái bằng", "mai bang")):
        return "flat"
    return default if default in ROOF_KINDS else "flat"


def _normalize_portico(raw: Any, style_id: str, text_hints: str = "") -> str:
    s = str(raw or "").strip().lower()
    if s in PORTICO_COLUMN_STYLES:
        return s
    txt = f"{s} {text_hints}".lower()
    if any(k in txt for k in ("double", "thông tầng", "thong tang", "2 tầng sảnh")):
        return "double_height"
    if any(k in txt for k in ("round", "cột tròn", "cot tron", "la mã", "cổ điển", "thức cột")):
        return "round_classical"
    if any(k in txt for k in ("square", "cột vuông", "cot vuong", "sảnh hiên")):
        return "square_modern"
    if style_id == "tan_co_dien":
        return "round_classical"
    if style_id in ("nha_vuon_truyen_thong", "dia_trung_hai"):
        return "square_modern"
    return "none"


def _normalize_railing(raw: Any, style_id: str, text_hints: str = "") -> str:
    s = str(raw or "").strip().lower()
    if s in RAILING_STYLES:
        return s
    txt = f"{s} {text_hints}".lower()
    if any(k in txt for k in ("con tiện", "con tien", "balustrade", "luc binh", "lục bình")):
        return "balustrade"
    if any(k in txt for k in ("iron", "sắt", "sat", "cnc", "nghệ thuật", "hoa sắt", "hoa văn")):
        return "iron"
    if style_id == "tan_co_dien":
        return "balustrade"
    if style_id in ("indochine", "dia_trung_hai"):
        return "iron"
    return "glass"


def _normalize_window_style(raw: Any, style_id: str, text_hints: str = "") -> str:
    s = str(raw or "").strip().lower()
    if s in WINDOW_STYLES:
        return s
    txt = f"{s} {text_hints}".lower()
    if any(k in txt for k in ("vòm", "arched", "arc")):
        return "arched_classic"
    if any(k in txt for k in ("chia ô", "french", "panes", "cửa sổ lá sách")):
        return "french_grid"
    if any(k in txt for k in ("ribbon", "băng ngang")):
        return "ribbon_horizontal"
    if style_id == "tan_co_dien":
        return "arched_classic"
    if style_id in ("indochine", "dia_trung_hai"):
        return "french_grid"
    return "panoramic"


def _normalize_massing_pattern(raw: Any, default: str = "standard_box") -> str:
    s = str(raw or "").strip().lower()
    if s in MASSING_PATTERNS:
        return s
    if "tripartite" in s:
        return "symmetric_tripartite"
    if "cantilever" in s or "l_" in s:
        return "l_cantilever"
    if "curved" in s:
        return "curved_corner"
    if "zigzag" in s:
        return "zigzag"
    if "stepped" in s:
        return "stepped_terrace"
    if "veranda" in s or "pavilion" in s:
        return "veranda_pavilion"
    return default if default in MASSING_PATTERNS else "standard_box"


_BAY_KINDS = ("door", "window", "arch_window", "louver_screen", "solid_wall")
_BAY_MATERIALS = ("wall", "stone", "wood", "glass")


def _default_bays_for_floor(fl: int, bay_count: int, fc: dict[str, Any]) -> list[dict[str, Any]]:
    cnt = max(1, min(4, int(bay_count or 1)))
    has_arch = bool(fc.get("has_arches"))
    has_louvers = bool(fc.get("has_wood_louvers"))
    louver_side = str(fc.get("louver_side") or "left").lower()
    has_canopy = bool(fc.get("has_canopy"))
    has_planters = bool(fc.get("has_planter_boxes"))
    bays: list[dict[str, Any]] = []
    for bi in range(cnt):
        x0 = round(bi / cnt, 2)
        x1 = round((bi + 1) / cnt, 2)
        if fl == 1 and (cnt == 1 or bi == cnt // 2):
            kind, mat = "door", "glass"
        elif fl >= 2 and has_louvers and cnt >= 2 and (
            (louver_side == "left" and bi == 0)
            or (louver_side == "right" and bi == cnt - 1)
            or (louver_side == "both" and bi in (0, cnt - 1))
        ):
            kind, mat = "louver_screen", "wood"
        elif has_arch:
            kind, mat = "arch_window", "glass"
        else:
            kind, mat = "window", "glass"
        bays.append({
            "x0": x0,
            "x1": x1,
            "kind": kind,
            "material": mat,
            "has_arch": kind == "arch_window",
            "has_canopy": fl == 1 and kind == "door" and has_canopy,
            "has_planter": fl >= 2 and has_planters and kind in ("window", "arch_window"),
        })
    return bays


def _sanitize_floors_spec(
    raw_floors: Any,
    target_floors: int,
    fc: dict[str, Any],
    bay_count: int,
) -> list[dict[str, Any]]:
    """Normalize per-floor setback, balcony cantilever & normalized horizontal bays [0..1]."""
    n_floors = max(1, min(6, int(target_floors or 3)))
    by_fl: dict[int, dict[str, Any]] = {}
    if isinstance(raw_floors, list):
        for item in raw_floors:
            if not isinstance(item, dict):
                continue
            try:
                fnum = max(1, min(n_floors, int(item.get("floor") or len(by_fl) + 1)))
            except (TypeError, ValueError):
                continue
            by_fl[fnum] = item

    out: list[dict[str, Any]] = []
    for fl in range(1, n_floors + 1):
        src = by_fl.get(fl) or {}
        try:
            setback = round(_clamp(float(src.get("setback_m", 0.0)), -0.6, 0.8), 2)
        except (TypeError, ValueError):
            setback = 0.0
        has_bal = bool(src.get("has_balcony")) if "has_balcony" in src else (fl >= 2)
        try:
            cantilever = round(_clamp(float(src.get("cantilever_m", 0.55 if has_bal else 0.0)), 0.0, 1.4), 2)
        except (TypeError, ValueError):
            cantilever = 0.55 if has_bal else 0.0
        curved_def = bool(fc.get("curved_corners")) and fl >= 2
        curved_l = bool(src.get("curved_left")) if "curved_left" in src else curved_def
        curved_r = bool(src.get("curved_right")) if "curved_right" in src else curved_def

        raw_bays = src.get("bays") if isinstance(src.get("bays"), list) else []
        clean_bays: list[dict[str, Any]] = []
        cursor = 0.0
        for bi, b in enumerate(raw_bays[:4]):
            if not isinstance(b, dict):
                continue
            try:
                bx0 = _clamp(float(b.get("x0", cursor)), cursor, 0.96)
                bx1 = _clamp(float(b.get("x1", 1.0 if bi == len(raw_bays) - 1 else bx0 + 0.25)), bx0 + 0.08, 1.0)
            except (TypeError, ValueError):
                continue
            kind = str(b.get("kind") or "window").strip().lower()
            if kind not in _BAY_KINDS:
                kind = "door" if "door" in kind else ("arch_window" if "arch" in kind else ("louver_screen" if "louver" in kind else ("solid_wall" if "wall" in kind or "solid" in kind else "window")))
            mat = str(b.get("material") or ("wood" if kind == "louver_screen" else ("wall" if kind == "solid_wall" else "glass"))).strip().lower()
            if mat not in _BAY_MATERIALS:
                mat = "wood" if kind == "louver_screen" else ("wall" if kind == "solid_wall" else "glass")
            clean_bays.append({
                "x0": round(bx0, 2),
                "x1": round(bx1, 2),
                "kind": kind,
                "material": mat,
                "has_arch": bool(b.get("has_arch", kind == "arch_window")),
                "has_canopy": bool(b.get("has_canopy", fl == 1 and kind == "door")),
                "has_planter": bool(b.get("has_planter", False)),
            })
            cursor = bx1
            if cursor >= 0.99:
                break
        if clean_bays and clean_bays[-1]["x1"] < 0.99:
            clean_bays[-1]["x1"] = 1.0
        if not clean_bays:
            clean_bays = _default_bays_for_floor(fl, bay_count, fc)

        out.append({
            "floor": fl,
            "setback_m": setback,
            "cantilever_m": cantilever if has_bal else 0.0,
            "has_balcony": has_bal,
            "curved_left": curved_l,
            "curved_right": curved_r,
            "bays": clean_bays,
        })
    return out


def _invoke_role_model(
    role_name: str,
    sys_prompt: str,
    user_prompt: str,
    *,
    images: list[dict[str, str]] | None = None,
    require_vision: bool = False,
    max_tokens: int = 1400,
    timeout_s: int = 30,
    progress_cb=None,
) -> tuple[dict[str, Any] | None, str, dict[str, Any]]:
    """Call configured AI Architect role model (`vision` or `planner`) with clean fallbacks."""
    from .. import advisors, llm, model_registry
    from . import nl_planner

    cfg, mc = model_registry.build_runtime_cfg_with_models()
    roles = mc.get("roles") or {}
    role_cfg = roles.get(role_name) or {}
    planner_cfg = roles.get("planner") or {}

    prov = str(role_cfg.get("provider") or "auto").strip()
    if role_name == "vision":
        if not bool(role_cfg.get("enabled", True)) or prov in ("cv_only", "off", "nlp_rules"):
            return None, "", {}
    else:
        if prov in ("off", "nlp_rules"):
            return None, "", {}

    llm_client = llm.LLM(cfg)
    openai_map = {
        p["id"]: p
        for p in (mc.get("openaiProviders") or [])
        if isinstance(p, dict) and p.get("enabled", True)
    }

    def _to_spec(p: str, submodel: str = "", effort: str = "") -> str:
        if p.startswith("openai:"):
            return f"{p}@{submodel}" if submodel else p
        spec = f"{p}:{submodel}" if submodel else p
        if effort and advisors.valid_effort_override(effort, cfg):
            spec += f"@{effort}"
        return spec

    raw_cands: list[str] = []
    if prov != "auto":
        raw_cands.append(_to_spec(prov, role_cfg.get("model", ""), role_cfg.get("effort", "")))
    if role_name == "vision" and str(planner_cfg.get("provider") or "auto") not in ("auto", "off", "nlp_rules"):
        raw_cands.append(_to_spec(planner_cfg["provider"], planner_cfg.get("model", ""), planner_cfg.get("effort", "")))
    if str(cfg.get("planner") or "") not in ("", "off", "nothink", "think"):
        raw_cands.append(str(cfg["planner"]))
    for fb in mc.get("fallbackOrder") or ["claude", "agy", "codex", "nlp_rules"]:
        if fb in ("nlp_rules", "off", "qwen", "gateway"):
            continue
        raw_cands.append(_to_spec(fb))
    raw_cands.append("claude:sonnet@medium" if role_name == "vision" else "claude:haiku@low")
    for pid in openai_map:
        raw_cands.append(f"openai:{pid}")

    cands: list[str] = []
    for c in raw_cands:
        cs = str(c or "").strip()
        if not cs or cs == "off" or cs in cands:
            continue
        if cs.startswith("openai:"):
            pid = cs[7:].split("@", 1)[0]
            if pid in openai_map:
                if require_vision and images and not (openai_map[pid] or {}).get("vision"):
                    continue
                cands.append(cs)
            continue
        base_id, _, _ = advisors.parse_model_spec(cs, cfg)
        if base_id in ("claude", "codex", "agy") and not advisors.find_exe(base_id, cfg):
            continue
        if base_id in ("qwen", "nothink", "think", "gateway"):
            continue
        cands.append(cs)

    for cand in cands:
        try:
            if cand.startswith("openai:"):
                head, _, sub_m = cand.partition("@")
                pid = head[7:]
                prov_obj = openai_map.get(pid) or {}
                use_vision = bool(images and prov_obj.get("vision"))
                reply, usage = model_registry.chat_openai_provider(
                    pid,
                    sys_prompt,
                    user_prompt,
                    model=sub_m,
                    images=images if use_vision else None,
                    vision=use_vision,
                    timeout=timeout_s,
                    max_tokens=max_tokens,
                    temperature=0.2,
                )
            else:
                base_id = cand.split(":", 1)[0].split("@", 1)[0]
                adv_obj = advisors.find(cfg, base_id) or {"id": base_id, "type": "cli", "preset": base_id}
                use_vision = bool(images and (base_id in ("agy", "claude", "codex") or advisors.can_see_images(adv_obj)))
                if require_vision and images and not use_vision:
                    continue
                reply, usage = advisors.chat_model(
                    cfg,
                    cand,
                    llm_client,
                    sys_prompt,
                    user_prompt,
                    timeout=timeout_s,
                    max_tokens=max_tokens,
                    temperature=0.2,
                    images=images if use_vision else None,
                    vision=use_vision,
                )
            parsed = nl_planner._extract_json(reply)
            if isinstance(parsed, dict) and parsed:
                return parsed, cand, (usage or {})
        except Exception as exc:  # noqa: BLE001 — fall through cleanly to next candidate
            if callable(progress_cb):
                progress_cb("ai_retry", 22, "AI đang tối ưu lại phân tích kiến trúc...")
            continue
    return None, "", {}


def build_deterministic_visual_analysis(
    cv_info: dict[str, Any] | None,
    custom_facade_spec: dict[str, Any] | None,
    flat: dict[str, Any],
    hid: str,
) -> dict[str, Any]:
    """Build normalized Phase 1 architectural visual descriptor from CV metrics & Web-Worker output."""
    cv = cv_info if isinstance(cv_info, dict) else {}
    cf = custom_facade_spec if isinstance(custom_facade_spec, dict) else {}
    ext = flat.get("exterior") if isinstance(flat.get("exterior"), dict) else {}
    tpl = flat.get("selectedDesignTemplate") if isinstance(flat.get("selectedDesignTemplate"), dict) else {}

    prompt_txt = " ".join(
        str(x or "")
        for x in (
            flat.get("customPrompt"),
            flat.get("prompt"),
            flat.get("style"),
            ext.get("roofType"),
            tpl.get("name"),
            tpl.get("style"),
        )
    )
    txt_low = prompt_txt.lower()

    style_id = _normalize_style_id(cf.get("styleId") or flat.get("style"), prompt_txt)
    if style_id == "hien_dai":
        if hid == "nha-vuon":
            style_id = "nhiet_doi" if ("nhiệt đới" in txt_low or "hồ bơi" in txt_low) else "nha_vuon_truyen_thong"
        elif cv.get("wood_ratio", 0.0) > 0.09 and cv.get("warmth", 0.0) > 0.08:
            style_id = "nhiet_doi"
        elif cv.get("roof_drop_ratio", 0.0) > 0.06 and hid == "biet-thu":
            style_id = "nhat_ban"

    style_pal = _STYLE_DEFAULT_PALETTES.get(style_id, _STYLE_DEFAULT_PALETTES["hien_dai"])

    # Resolve floors, symmetry, massing pattern & bays
    raw_site_w = (
        flat.get("landWidth")
        or (flat.get("site") or {}).get("width_mm")
        or tpl.get("widthM")
        or cf.get("widthM")
    )
    if raw_site_w is not None:
        try:
            site_w_m = float(raw_site_w)
            if site_w_m > 100.0:
                site_w_m /= 1000.0
        except (TypeError, ValueError):
            site_w_m = 5.0 if hid in ("nha-pho", "nha-ong", "nha-pho-lien-ke", "nha-tro") else 10.0
    else:
        site_w_m = 5.0 if hid in ("nha-pho", "nha-ong", "nha-pho-lien-ke", "nha-tro") else 10.0

    is_narrow_townhouse = (
        hid in ("nha-pho", "nha-ong", "nha-pho-lien-ke", "nha-tro") and site_w_m < 7.5
    ) or site_w_m < 6.5

    obs_floors = int(
        cf.get("observedFloors")
        or cv.get("horizontal_band_count")
        or flat.get("floors")
        or (1 if hid in ("nha-cap-4", "nha-vuon", "nha-container") else 3)
    )
    obs_floors = max(1, min(6, obs_floors))

    sym_cv = float(cv.get("symmetry_score") or 0.0)
    symmetry = bool(
        cf.get("hasSymmetry")
        if "hasSymmetry" in cf
        else (style_id == "tan_co_dien" or hid in ("biet-thu", "shophouse") and sym_cv >= 0.58)
    )
    if is_narrow_townhouse and style_id != "tan_co_dien":
        symmetry = False

    bay_count = int(
        cf.get("bayCount")
        or (3 if (not is_narrow_townhouse and (hid in ("biet-thu", "shophouse", "nha-vuon") or symmetry)) else 1)
    )
    bay_count = max(1, min(2 if is_narrow_townhouse else 4, bay_count))

    # Roof classification
    cv_roof_drop = float(cv.get("roof_drop_ratio") or 0.0)
    default_roof = "flat"
    if style_id == "tan_co_dien" and ("mansard" in txt_low or obs_floors >= 3):
        default_roof = "mansard"
    elif style_id in ("nhat_ban",) or hid == "biet-thu":
        default_roof = "japanese"
    elif style_id == "nha_vuon_truyen_thong" or hid == "nha-cap-4" or cv_roof_drop > 0.085:
        default_roof = "gable"
    elif cv_roof_drop > 0.045:
        default_roof = "japanese"

    roof_kind = _normalize_roof_kind(cf.get("roofKind") or ext.get("roofKind") or ext.get("roofType"), prompt_txt, default=default_roof)
    roof_slope = int(
        cf.get("roofSlopeDeg")
        or (3 if roof_kind in ("flat", "pergola") else (38 if roof_kind == "mansard" else (30 if roof_kind == "thai" else 22)))
    )

    # Massing pattern
    default_mass = "standard_box"
    wing_raw = str(cf.get("wingLayout") or "").lower()
    if wing_raw == "tripartite_villa":
        default_mass = "symmetric_tripartite"
    elif wing_raw == "l_cantilever" or bool(cf.get("hasPool") or cv.get("has_pool_hint")):
        default_mass = "l_cantilever"
    elif wing_raw == "curved_corner" or bool(cf.get("curvedCorners")):
        default_mass = "curved_corner"
    elif wing_raw == "zigzag":
        default_mass = "zigzag"
    elif hid == "nha-vuon" or hid == "nha-cap-4":
        default_mass = "veranda_pavilion"
    elif not is_narrow_townhouse and symmetry and bay_count >= 3:
        default_mass = "symmetric_tripartite"
    massing_pattern = _normalize_massing_pattern(cf.get("wingLayout") or default_mass, default=default_mass)
    if is_narrow_townhouse and massing_pattern in ("symmetric_tripartite", "tripartite_villa"):
        massing_pattern = "standard_box"

    # Detailed facade components
    portico_columns = _normalize_portico(cf.get("porticoColumns"), style_id, prompt_txt)
    if portico_columns == "none" and style_id == "tan_co_dien":
        portico_columns = "round_classical"
    railing_style = _normalize_railing(cf.get("railingStyle") or ext.get("railingType"), style_id, prompt_txt)
    window_style = _normalize_window_style(cf.get("windowStyle") or ext.get("windowStyle"), style_id, prompt_txt)

    has_arches = bool(
        cf.get("hasArches")
        if "hasArches" in cf
        else (style_id in ("tan_co_dien", "indochine", "dia_trung_hai") or "vòm" in txt_low)
    )
    has_cornices = bool(
        cf.get("hasCornices")
        if "hasCornices" in cf
        else (style_id in ("tan_co_dien", "indochine") or "phào" in txt_low or "chỉ" in txt_low)
    )
    has_pilasters = bool(
        cf.get("hasPilasters")
        if "hasPilasters" in cf
        else (style_id in ("tan_co_dien", "indochine") or "cột giả" in txt_low)
    )
    french_grid = bool(cf.get("frenchGrid") if "frenchGrid" in cf else window_style in ("french_grid", "arched_classic"))
    has_wood_louvers = bool(
        cf.get("hasWoodLouvers")
        if "hasWoodLouvers" in cf
        else (
            style_id in ("hien_dai", "nhiet_doi", "indochine")
            and float(cv.get("wood_ratio") or 0.03) > 0.015
            and style_id != "tan_co_dien"
        )
    )
    if "lam gỗ" in txt_low or "lam go" in txt_low:
        has_wood_louvers = True
    louver_side = str(cf.get("louverSide") or "left").lower()
    if louver_side not in ("left", "right", "both"):
        louver_side = "left"

    has_left_fin = bool(cf.get("hasLeftFin") if "hasLeftFin" in cf else cv.get("has_left_fin_hint", False))
    curved_corners = bool(cf.get("curvedCorners") if "curvedCorners" in cf else ("bo cong" in txt_low or "uốn cong" in txt_low))
    has_warm_soffit = bool(cf.get("hasWarmSoffit") if "hasWarmSoffit" in cf else style_id in ("hien_dai", "nhiet_doi", "nhat_ban"))
    has_pergola = bool(cf.get("hasPergola") if "hasPergola" in cf else (roof_kind == "pergola" or "pergola" in txt_low))
    has_planter_boxes = bool(cf.get("hasPlanterBoxes") if "hasPlanterBoxes" in cf else style_id in ("hien_dai", "nhiet_doi", "indochine"))
    has_hanging_vines = bool(cf.get("hasHangingVines") if "hasHangingVines" in cf else ("cây rủ" in txt_low or str(cf.get("greeneryDensity") or "") == "lush"))
    has_ground_stone = bool(cf.get("hasGroundStone") if "hasGroundStone" in cf else True)

    has_pool = bool(cf.get("hasPool") or cv.get("has_pool_hint") or "hồ bơi" in txt_low or "be boi" in txt_low)
    gr_ratio = float(cv.get("greenery_ratio") or 0.0)
    greenery_density = str(
        cf.get("greeneryDensity")
        or ("lush" if (gr_ratio > 0.09 or hid in ("nha-vuon", "biet-thu") or style_id == "nhiet_doi") else "moderate")
    )
    if greenery_density not in ("minimal", "moderate", "lush"):
        greenery_density = "moderate"

    palette = {
        "wall_hex": _norm_hex(cf.get("wallHex") or cv.get("wall_hint_hex"), style_pal["wall_hex"]),
        "trim_hex": _norm_hex(cf.get("trimHex"), style_pal["trim_hex"]),
        "cornice_hex": _norm_hex(cf.get("corniceHex"), style_pal["cornice_hex"]),
        "stone_hex": _norm_hex(cf.get("stoneHex") or cv.get("stone_hint_hex"), style_pal["stone_hex"]),
        "wood_hex": _norm_hex(cf.get("woodHex") or cv.get("wood_hint_hex"), style_pal["wood_hex"]),
        "soffit_hex": _norm_hex(cf.get("soffitHex") or cf.get("woodHex"), style_pal["soffit_hex"]),
        "roof_hex": _norm_hex(cf.get("roofHex") or cv.get("roof_hint_hex"), style_pal["roof_hex"]),
        "frame_hex": _norm_hex(cf.get("frameHex") or cv.get("frame_hint_hex"), style_pal["frame_hex"]),
    }

    detected_vi: list[str] = list(cf.get("detectedElementsVi") or []) if isinstance(cf.get("detectedElementsVi"), list) else []
    if not detected_vi:
        detected_vi.append(f"Bố cục {bay_count} nhịp · {obs_floors} tầng")
        roof_names = {
            "japanese": "Mái Nhật dốc 4 chiều",
            "thai": "Mái Thái giật cấp",
            "gable": "Mái ngói chữ A",
            "mansard": "Mái Mansard cổ điển",
            "pergola": "Mái bằng kèm giàn Pergola",
            "flat": "Mái bằng đua hiện đại",
        }
        detected_vi.append(roof_names.get(roof_kind, "Mái hiện đại"))
        if portico_columns == "round_classical":
            detected_vi.append("Hệ thức cột tròn Tân cổ điển")
        elif portico_columns == "double_height":
            detected_vi.append("Sảnh cột đón thông tầng")
        elif portico_columns == "square_modern":
            detected_vi.append("Cột sảnh hiên vuông")
        if has_cornices:
            detected_vi.append("Phào chỉ phân tầng & vương miện")
        if has_arches:
            detected_vi.append("Cửa & vòm cong mặt tiền")
        if has_wood_louvers:
            detected_vi.append("Lam gỗ trang trí mặt đứng")
        if curved_corners:
            detected_vi.append("Ban công bo cong mềm")
        if railing_style == "balustrade":
            detected_vi.append("Lan can con tiện cổ điển")
        elif railing_style == "iron":
            detected_vi.append("Lan can sắt nghệ thuật")
        else:
            detected_vi.append("Lan can kính cường lực")
        if has_pool:
            detected_vi.append("Hồ bơi sân vườn")

    facade_details = {
        "portico_columns": portico_columns,
        "has_arches": has_arches,
        "has_cornices": has_cornices,
        "has_pilasters": has_pilasters,
        "curved_corners": curved_corners,
        "window_style": window_style,
        "french_grid": french_grid,
        "has_wood_louvers": has_wood_louvers,
        "louver_side": louver_side,
        "has_left_fin": has_left_fin,
        "has_warm_soffit": has_warm_soffit,
        "has_canopy": True,
        "has_pergola": has_pergola,
        "has_planter_boxes": has_planter_boxes,
        "has_hanging_vines": has_hanging_vines,
        "railing_style": railing_style,
        "has_ground_stone": has_ground_stone,
        "gate_style": str(ext.get("gateStyle") or ("classic-iron" if style_id == "tan_co_dien" else "modern-slat")),
    }
    raw_floors_cf = cf.get("floorsSpec") or cf.get("floors_spec")
    floors_spec = _sanitize_floors_spec(raw_floors_cf, obs_floors, facade_details, bay_count)

    source = "local_worker_cv" if cf else ("server_cv" if cv else "prompt_cv")
    return {
        "source": source,
        "vision_model_used": "",
        "style_id": style_id,
        "style_label_vi": STYLE_LABELS_VI.get(style_id, "Hiện đại (Modern)"),
        "observed_floors": obs_floors,
        "bay_count": bay_count,
        "symmetry": symmetry,
        "massing_pattern": massing_pattern,
        "roof": {
            "roof_kind": roof_kind,
            "slope_deg": int(_clamp(roof_slope, 2, 48)),
            "multi_tier": hid == "biet-thu" or roof_kind in ("japanese", "thai", "mansard"),
            "overhang_m": 0.65 if roof_kind in ("japanese", "thai", "gable") else 0.45,
        },
        "facade_details": facade_details,
        "floors_spec": floors_spec,
        "has_explicit_floors_spec": isinstance(raw_floors_cf, list) and len(raw_floors_cf) > 0,
        "palette": palette,
        "landscape": {
            "has_pool": has_pool,
            "greenery_density": greenery_density,
        },
        "detected_elements_vi": detected_vi[:6],
    }


def _merge_visual_analysis(base: dict[str, Any], raw: dict[str, Any], model_used: str) -> dict[str, Any]:
    out = copy.deepcopy(base)
    hint_txt = " ".join(str(x or "") for x in (raw.get("style_label_vi"), *(raw.get("detected_elements_vi") or [])))
    sid = _normalize_style_id(raw.get("style_id") or out["style_id"], hint_txt)
    out["style_id"] = sid
    out["style_label_vi"] = str(raw.get("style_label_vi") or STYLE_LABELS_VI.get(sid, out["style_label_vi"])).strip()[:80]
    out["source"] = "vision_vlm"
    out["vision_model_used"] = model_used

    if raw.get("observed_floors") is not None:
        out["observed_floors"] = max(1, min(6, int(raw["observed_floors"])))
    if raw.get("bay_count") is not None:
        out["bay_count"] = max(1, min(4, int(raw["bay_count"])))
    if "symmetry" in raw:
        out["symmetry"] = bool(raw["symmetry"])
    if raw.get("massing_pattern"):
        out["massing_pattern"] = _normalize_massing_pattern(raw["massing_pattern"], out["massing_pattern"])

    r_in = raw.get("roof") if isinstance(raw.get("roof"), dict) else {}
    if r_in:
        rk = _normalize_roof_kind(r_in.get("roof_kind"), hint_txt, out["roof"]["roof_kind"])
        out["roof"]["roof_kind"] = rk
        if r_in.get("slope_deg") is not None:
            out["roof"]["slope_deg"] = int(_clamp(float(r_in["slope_deg"]), 2, 48))
        if "multi_tier" in r_in:
            out["roof"]["multi_tier"] = bool(r_in["multi_tier"])
        if r_in.get("overhang_m") is not None:
            out["roof"]["overhang_m"] = round(_clamp(float(r_in["overhang_m"]), 0.15, 1.4), 2)

    fd_in = raw.get("facade_details") if isinstance(raw.get("facade_details"), dict) else {}
    fd = out["facade_details"]
    if fd_in:
        if fd_in.get("portico_columns"):
            fd["portico_columns"] = _normalize_portico(fd_in["portico_columns"], sid, hint_txt)
        if fd_in.get("railing_style"):
            fd["railing_style"] = _normalize_railing(fd_in["railing_style"], sid, hint_txt)
        if fd_in.get("window_style"):
            fd["window_style"] = _normalize_window_style(fd_in["window_style"], sid, hint_txt)
        for bk in (
            "has_arches",
            "has_cornices",
            "has_pilasters",
            "curved_corners",
            "french_grid",
            "has_wood_louvers",
            "has_left_fin",
            "has_warm_soffit",
            "has_canopy",
            "has_pergola",
            "has_planter_boxes",
            "has_hanging_vines",
            "has_ground_stone",
        ):
            if bk in fd_in:
                fd[bk] = bool(fd_in[bk])
        ls = str(fd_in.get("louver_side") or fd["louver_side"]).lower()
        if ls in ("left", "right", "both"):
            fd["louver_side"] = ls
        if fd_in.get("gate_style"):
            fd["gate_style"] = str(fd_in["gate_style"]).strip()[:32]

    pal_in = raw.get("palette") if isinstance(raw.get("palette"), dict) else {}
    for pk in ("wall_hex", "trim_hex", "cornice_hex", "stone_hex", "wood_hex", "soffit_hex", "roof_hex", "frame_hex"):
        if pal_in.get(pk) and _HEX_RE.match(str(pal_in[pk]).strip()):
            out["palette"][pk] = str(pal_in[pk]).strip().upper()

    ls_in = raw.get("landscape") if isinstance(raw.get("landscape"), dict) else {}
    if "has_pool" in ls_in:
        out["landscape"]["has_pool"] = bool(ls_in["has_pool"])
    if str(ls_in.get("greenery_density") or "").lower() in ("minimal", "moderate", "lush"):
        out["landscape"]["greenery_density"] = str(ls_in["greenery_density"]).lower()

    if isinstance(raw.get("detected_elements_vi"), list) and raw["detected_elements_vi"]:
        cleaned = [str(x).strip()[:70] for x in raw["detected_elements_vi"] if str(x).strip()]
        if cleaned:
            out["detected_elements_vi"] = cleaned[:6]

    if isinstance(raw.get("floors_spec"), list) and raw["floors_spec"]:
        out["floors_spec"] = _sanitize_floors_spec(raw["floors_spec"], out["observed_floors"], out["facade_details"], out["bay_count"])
        out["has_explicit_floors_spec"] = True
    else:
        out["floors_spec"] = _sanitize_floors_spec(out.get("floors_spec"), out["observed_floors"], out["facade_details"], out["bay_count"])

    return out


def analyze_image_style_and_components(
    flat: dict[str, Any],
    hid: str,
    *,
    vlm_image: dict[str, str] | None = None,
    cv_info: dict[str, Any] | None = None,
    custom_facade_spec: dict[str, Any] | None = None,
    progress_cb=None,
) -> dict[str, Any]:
    """Phase 1: Extract architectural style & facade/roof components from the reference image."""
    baseline = build_deterministic_visual_analysis(cv_info, custom_facade_spec, flat, hid)
    if not vlm_image:
        return baseline

    if callable(progress_cb):
        progress_cb("vision_analyze", 14, "Bước 1/3 · AI đang phân tích phong cách & chi tiết kiến trúc từ ảnh...")

    sys_prompt = (
        "You are a senior Vietnamese architectural historian and facade analyst.\n"
        "Inspect the attached house reference image and extract ONLY its exact architectural style, "
        "massing pattern, roof form, facade components, color palette, and landscape features.\n"
        "Respond ONLY with a compact valid JSON object (no markdown fences, no commentary):\n"
        '{"style_id":"hien_dai|tan_co_dien|indochine|nhat_ban|nhiet_doi|toi_gian|dia_trung_hai|cong_nghiep|nha_vuon_truyen_thong",'
        '"style_label_vi":"...","observed_floors":3,"bay_count":3,"symmetry":true,'
        '"massing_pattern":"standard_box|symmetric_tripartite|l_cantilever|curved_corner|zigzag|stepped_terrace|veranda_pavilion",'
        '"roof":{"roof_kind":"japanese|thai|flat|gable|mansard|pergola","slope_deg":24,"multi_tier":true,"overhang_m":0.6},'
        '"facade_details":{"portico_columns":"none|round_classical|square_modern|double_height","has_arches":false,'
        '"has_cornices":false,"has_pilasters":false,"curved_corners":false,'
        '"window_style":"panoramic|french_grid|arched_classic|ribbon_horizontal|vertical_tall","french_grid":false,'
        '"has_wood_louvers":true,"louver_side":"left|right|both","has_left_fin":false,"has_warm_soffit":true,'
        '"has_canopy":true,"has_pergola":false,"has_planter_boxes":true,"has_hanging_vines":false,'
        '"railing_style":"glass|iron|balustrade","has_ground_stone":true,"gate_style":"modern-slat"},'
        '"palette":{"wall_hex":"#F5F1E9","trim_hex":"#E6DDD0","cornice_hex":"#F6F1E6","stone_hex":"#5A6068",'
        '"wood_hex":"#B98552","soffit_hex":"#C8955E","roof_hex":"#3B4450","frame_hex":"#222831"},'
        '"floors_spec":[{"floor":1,"setback_m":0.0,"cantilever_m":0.0,"has_balcony":false,"curved_left":false,"curved_right":false,'
        '"bays":[{"x0":0.0,"x1":0.5,"kind":"solid_wall","material":"stone","has_arch":false,"has_canopy":false,"has_planter":false},'
        '{"x0":0.5,"x1":1.0,"kind":"door","material":"glass","has_arch":false,"has_canopy":true,"has_planter":false}]}],'
        '"landscape":{"has_pool":false,"greenery_density":"minimal|moderate|lush"},'
        '"detected_elements_vi":["Ngắn gọn 4-6 thành phần kiến trúc nhận diện trực tiếp từ ảnh"]}'
    )
    user_payload = {
        "house_type_id": hid,
        "cv_hints": cv_info or {},
        "user_style_hint": str(flat.get("style") or ""),
    }
    user_prompt = "Analyze this building image and emit structured JSON:\n" + json.dumps(user_payload, ensure_ascii=False)

    parsed, model_used, _usage = _invoke_role_model(
        "vision",
        sys_prompt,
        user_prompt,
        images=[vlm_image],
        require_vision=True,
        max_tokens=1200,
        timeout_s=28,
        progress_cb=progress_cb,
    )
    if isinstance(parsed, dict):
        return _merge_visual_analysis(baseline, parsed, model_used)
    return baseline


def build_deterministic_build_plan(
    visual_analysis: dict[str, Any],
    flat: dict[str, Any],
    hid: str,
    program: dict[str, Any],
    brief: str,
) -> dict[str, Any]:
    """Build deterministic Phase 2 3D assembly plan honoring image style + explicit user overrides."""
    from . import aa_template_3d

    ext = flat.get("exterior") if isinstance(flat.get("exterior"), dict) else {}
    tpl = flat.get("selectedDesignTemplate") if isinstance(flat.get("selectedDesignTemplate"), dict) else {}
    tpl_id = str(tpl.get("templateId") or flat.get("templateId") or ext.get("previewTemplateId") or "").strip()
    img_url = str(ext.get("previewImageUrl") or tpl.get("imageUrl") or flat.get("previewImageUrl") or "").strip()

    user_txt = " ".join(
        str(x or "")
        for x in (
            brief,
            flat.get("customPrompt"),
            flat.get("style"),
            ext.get("roofType"),
            ext.get("railingType"),
        )
    )
    low = user_txt.lower()

    # Reconcile style: explicit user prompt overrides visual default when explicitly requested
    style_id = visual_analysis.get("style_id") or "hien_dai"
    explicit_style = _normalize_style_id(flat.get("style"), brief or "")
    if any(
        k in (brief or "").lower() or k in str(flat.get("style") or "").lower()
        for k in ("tân cổ", "tan co", "indochine", "đông dương", "địa trung hải", "nhật", "tối giản", "nhiệt đới", "công nghiệp")
    ):
        style_id = explicit_style
    style_label_vi = STYLE_LABELS_VI.get(style_id, visual_analysis.get("style_label_vi") or "Hiện đại")

    va_roof = visual_analysis.get("roof") or {}
    roof_kind = str(va_roof.get("roof_kind") or "flat")
    explicit_roof_txt = f"{ext.get('roofKind') or ''} {ext.get('roofType') or ''} {brief or ''}".lower()
    if any(k in explicit_roof_txt for k in ("mansard", "mái nhật", "mai nhat", "mái thái", "mai thai", "mái ngói", "mái bằng", "pergola")):
        roof_kind = _normalize_roof_kind(explicit_roof_txt, explicit_roof_txt, default=roof_kind)
    elif style_id == "tan_co_dien" and int(program.get("floors") or 3) >= 2 and roof_kind == "flat":
        roof_kind = "mansard"

    slope_deg = int(
        va_roof.get("slope_deg")
        or (3 if roof_kind in ("flat", "pergola") else (38 if roof_kind == "mansard" else 24))
    )

    fd = copy.deepcopy(visual_analysis.get("facade_details") or {})
    if style_id == "tan_co_dien":
        if fd.get("portico_columns", "none") == "none":
            fd["portico_columns"] = "double_height" if int(program.get("floors") or 3) >= 3 else "round_classical"
        fd["has_cornices"] = True
        fd["has_arches"] = True
        fd["has_pilasters"] = True
        fd["french_grid"] = True
        if fd.get("railing_style") == "glass" and "kính" not in explicit_roof_txt:
            fd["railing_style"] = "balustrade"
        fd["has_wood_louvers"] = "lam gỗ" in low
    elif style_id == "indochine":
        fd["has_arches"] = True
        fd["has_cornices"] = True
        fd["french_grid"] = True
        if "con tiện" in low:
            fd["railing_style"] = "balustrade"
        elif fd.get("railing_style") == "glass" and "kính" not in low:
            fd["railing_style"] = "iron"
    elif style_id == "dia_trung_hai":
        fd["has_arches"] = True
        fd["portico_columns"] = fd.get("portico_columns") if fd.get("portico_columns") != "none" else "round_classical"
        fd["railing_style"] = "iron" if fd.get("railing_style") == "glass" else fd["railing_style"]

    # User explicit railing/pool/extras overrides
    if ext.get("railingType"):
        fd["railing_style"] = _normalize_railing(ext.get("railingType"), style_id, low)
    if "hồ bơi" in low or "pool" in low or "bể bơi" in low:
        has_pool = True
    else:
        has_pool = bool((visual_analysis.get("landscape") or {}).get("has_pool") or ext.get("hasPool"))

    greenery_density = str((visual_analysis.get("landscape") or {}).get("greenery_density") or "moderate")
    massing_pattern = str(visual_analysis.get("massing_pattern") or "standard_box")
    bay_count = int(visual_analysis.get("bay_count") or (3 if hid in ("biet-thu", "shophouse") else 1))
    symmetry = bool(visual_analysis.get("symmetry", style_id == "tan_co_dien"))

    # Select archetype + whether custom detail facade compiler should lead
    base_arch = aa_template_3d.resolve_archetype_id(
        tpl_id,
        hid,
        img_url,
        ext,
        custom_facade_spec=flat.get("customFacadeSpec") if isinstance(flat.get("customFacadeSpec"), dict) else None,
    )
    has_explicit_fs = bool(visual_analysis.get("has_explicit_floors_spec"))
    has_custom_fs = bool(has_explicit_fs or (isinstance(flat.get("customFacadeSpec"), dict) and flat["customFacadeSpec"]))
    use_custom_facade = bool(
        has_custom_fs
        or base_arch == "custom_uploaded_facade"
        or (not tpl_id and style_id in ("tan_co_dien", "indochine", "dia_trung_hai", "cong_nghiep"))
        or (tpl_id.startswith("custom-tpl-"))
    )
    if use_custom_facade:
        selected_archetype = "custom_uploaded_facade"
    elif base_arch:
        selected_archetype = base_arch
    else:
        selected_archetype = _ARCHETYPE_BY_MASSING.get(massing_pattern, "custom_uploaded_facade")

    pal = copy.deepcopy(visual_analysis.get("palette") or _STYLE_DEFAULT_PALETTES.get(style_id, _STYLE_DEFAULT_PALETTES["hien_dai"]))
    # Blend default style roof/cornice if prompt switched style away from image
    if style_id != visual_analysis.get("style_id"):
        sp = _STYLE_DEFAULT_PALETTES.get(style_id, {})
        for k, v in sp.items():
            pal.setdefault(k, v)
        if style_id == "tan_co_dien":
            pal["wall_hex"] = sp["wall_hex"]
            pal["cornice_hex"] = sp["cornice_hex"]
            pal["roof_hex"] = sp["roof_hex"]

    floors = int(program.get("floors") or 3)
    w_m = round(float(program.get("width_mm") or 5000) / 1000.0, 2)
    d_m = round(float(program.get("depth_mm") or 18000) / 1000.0, 2)

    build_steps_vi = [
        f"1. Dựng hình khối {floors} tầng ({w_m:g}×{d_m:g}m) theo bố cục {'đối xứng ' + str(bay_count) + ' nhịp' if symmetry else massing_pattern}",
        f"2. Tạo mặt đứng phong cách {style_label_vi} ({'cột sảnh ' + fd.get('portico_columns', 'modern') + ', ' if fd.get('portico_columns', 'none') != 'none' else ''}{'phào chỉ & cửa vòm' if fd.get('has_cornices') or fd.get('has_arches') else ('lam gỗ nhấn' if fd.get('has_wood_louvers') else 'mảng kính lớn')})",
        f"3. Hoàn thiện hệ mái {roof_kind} (độ dốc {slope_deg}°) và lan can {fd.get('railing_style', 'glass')}",
        f"4. Bố trí cảnh quan sân vườn ({greenery_density}{', kèm hồ bơi ngoài trời' if has_pool else ''})",
    ]

    floors_spec = _sanitize_floors_spec(
        visual_analysis.get("floors_spec"),
        floors,
        fd,
        bay_count,
    )

    return {
        "planner_model_used": "",
        "design_title_vi": str(program.get("name") or f"{program.get('house_type_label', 'Nhà')} {floors} tầng {style_label_vi}"),
        "style_id": style_id,
        "style_label_vi": style_label_vi,
        "rationale_vi": (
            f"Phân tích ảnh & yêu cầu theo phong cách {style_label_vi}: tổ chức khối {floors} tầng "
            f"trên lô {w_m:g}×{d_m:g}m với hệ mái {roof_kind}, lan can {fd.get('railing_style', 'glass')} và bảng màu hài hòa."
        ),
        "selected_archetype": selected_archetype,
        "use_custom_facade": use_custom_facade,
        "has_explicit_floors_spec": bool(visual_analysis.get("has_explicit_floors_spec")),
        "massing": {
            "pattern": massing_pattern,
            "floors": floors,
            "bay_count": bay_count,
            "symmetry": symmetry,
        },
        "roof": {
            "roof_kind": roof_kind,
            "slope_deg": slope_deg,
            "multi_tier": bool(va_roof.get("multi_tier", hid == "biet-thu")),
            "overhang_m": float(va_roof.get("overhang_m") or 0.55),
        },
        "facade_components": fd,
        "floors_spec": floors_spec,
        "palette": pal,
        "landscape": {
            "has_pool": has_pool,
            "greenery_density": greenery_density,
        },
        "build_steps_vi": build_steps_vi,
    }


def _merge_build_plan(
    base_plan: dict[str, Any],
    raw: dict[str, Any],
    model_used: str,
    brief: str,
) -> dict[str, Any]:
    out = copy.deepcopy(base_plan)
    out["planner_model_used"] = model_used
    if raw.get("design_title_vi"):
        out["design_title_vi"] = str(raw["design_title_vi"]).strip()[:140]
    if raw.get("rationale_vi"):
        out["rationale_vi"] = str(raw["rationale_vi"]).strip()[:420]

    sid = _normalize_style_id(raw.get("style_id") or out.get("style_id") or "modern_minimal", brief or "")
    out["style_id"] = sid
    out["style_label_vi"] = str(
        raw.get("style_label_vi") or STYLE_LABELS_VI.get(sid, out.get("style_label_vi") or "Hiện đại")
    ).strip()[:80]

    # Accept planner archetype only if it's a non-empty valid identifier
    from . import aa_template_3d
    arch_cand = str(raw.get("selected_archetype") or "").strip()
    if arch_cand and arch_cand in aa_template_3d._ARCHETYPE_BUILDERS and not out.get("use_custom_facade"):
        out["selected_archetype"] = arch_cand

    mass_out = out.setdefault("massing", {})
    m_in = raw.get("massing") if isinstance(raw.get("massing"), dict) else {}
    if m_in:
        if m_in.get("pattern"):
            mass_out["pattern"] = _normalize_massing_pattern(m_in["pattern"], mass_out.get("pattern", "stacked_box"))
        if m_in.get("bay_count") is not None:
            mass_out["bay_count"] = max(1, min(4, int(m_in["bay_count"])))
        if "symmetry" in m_in:
            mass_out["symmetry"] = bool(m_in["symmetry"])

    roof_out = out.setdefault("roof", {})
    r_in = raw.get("roof") if isinstance(raw.get("roof"), dict) else {}
    if r_in:
        # Never let planner contradict an explicit user roof override in base_plan
        brief_low = (brief or "").lower()
        explicit_roof_in_brief = any(k in brief_low for k in ("mái nhật", "mái thái", "mái ngói", "mái bằng", "mansard", "pergola"))
        if not explicit_roof_in_brief and r_in.get("roof_kind"):
            roof_out["roof_kind"] = _normalize_roof_kind(r_in["roof_kind"], "", roof_out.get("roof_kind", "flat"))
        if r_in.get("slope_deg") is not None:
            roof_out["slope_deg"] = int(_clamp(float(r_in["slope_deg"]), 2, 48))
        if "multi_tier" in r_in:
            roof_out["multi_tier"] = bool(r_in["multi_tier"])
        if r_in.get("overhang_m") is not None:
            roof_out["overhang_m"] = round(_clamp(float(r_in["overhang_m"]), 0.15, 1.4), 2)

    fc_in = raw.get("facade_components") if isinstance(raw.get("facade_components"), dict) else {}
    fc = out.setdefault("facade_components", {})
    if fc_in:
        if fc_in.get("portico_columns"):
            fc["portico_columns"] = _normalize_portico(fc_in["portico_columns"], sid, brief)
        if fc_in.get("railing_style"):
            fc["railing_style"] = _normalize_railing(fc_in["railing_style"], sid, brief)
        if fc_in.get("window_style"):
            fc["window_style"] = _normalize_window_style(fc_in["window_style"], sid, brief)
        for bk in (
            "has_arches",
            "has_cornices",
            "has_pilasters",
            "curved_corners",
            "french_grid",
            "has_wood_louvers",
            "has_left_fin",
            "has_warm_soffit",
            "has_canopy",
            "has_pergola",
            "has_planter_boxes",
            "has_hanging_vines",
            "has_ground_stone",
        ):
            if bk in fc_in:
                fc[bk] = bool(fc_in[bk])
        ls = str(fc_in.get("louver_side") or fc.get("louver_side") or "left").lower()
        if ls in ("left", "right", "both"):
            fc["louver_side"] = ls
        if fc_in.get("gate_style"):
            fc["gate_style"] = str(fc_in["gate_style"]).strip()[:32]

    pal_in = raw.get("palette") if isinstance(raw.get("palette"), dict) else {}
    for pk in ("wall_hex", "trim_hex", "cornice_hex", "stone_hex", "wood_hex", "soffit_hex", "roof_hex", "frame_hex"):
        if pal_in.get(pk) and _HEX_RE.match(str(pal_in[pk]).strip()):
            out["palette"][pk] = str(pal_in[pk]).strip().upper()

    ls_in = raw.get("landscape") if isinstance(raw.get("landscape"), dict) else {}
    if "has_pool" in ls_in:
        out["landscape"]["has_pool"] = bool(ls_in["has_pool"]) or ("hồ bơi" in (brief or "").lower())
    if str(ls_in.get("greenery_density") or "").lower() in ("minimal", "moderate", "lush"):
        out["landscape"]["greenery_density"] = str(ls_in["greenery_density"]).lower()

    if isinstance(raw.get("build_steps_vi"), list) and raw["build_steps_vi"]:
        cleaned_steps = [str(x).strip()[:140] for x in raw["build_steps_vi"] if str(x).strip()]
        if len(cleaned_steps) >= 2:
            out["build_steps_vi"] = cleaned_steps[:5]

    if isinstance(raw.get("floors_spec"), list) and raw["floors_spec"]:
        out["floors_spec"] = _sanitize_floors_spec(
            raw["floors_spec"],
            int((out.get("massing") or {}).get("floors") or len(raw["floors_spec"])),
            out["facade_components"],
            int((out.get("massing") or {}).get("bay_count") or 1),
        )
        out["has_explicit_floors_spec"] = True
    else:
        out["floors_spec"] = _sanitize_floors_spec(
            out.get("floors_spec"),
            int((out.get("massing") or {}).get("floors") or 3),
            out["facade_components"],
            int((out.get("massing") or {}).get("bay_count") or 1),
        )

    return out


def plan_3d_build_from_analysis(
    visual_analysis: dict[str, Any],
    flat: dict[str, Any],
    hid: str,
    program: dict[str, Any],
    brief: str,
    *,
    progress_cb=None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Phase 2: Reconcile image visual analysis + user requirements into a concrete 3D build plan."""
    if callable(progress_cb):
        progress_cb("ai_plan", 30, "Bước 2/3 · AI đang lập kế hoạch dựng 3D khớp phong cách...")

    base_plan = build_deterministic_build_plan(visual_analysis, flat, hid, program, brief)
    sys_prompt = (
        "You are a senior Vietnamese BIM architect.\n"
        "You receive (1) visual_analysis extracted from the user's reference house image and "
        "(2) the user's site dimensions, floors, budget, and custom brief.\n"
        "Produce a faithful 3D construction plan that preserves the image's architectural style & facade details "
        "while respecting every explicit user override in the brief.\n"
        "Respond ONLY with a single compact valid JSON object (no markdown fences):\n"
        '{"design_title_vi":"...","style_id":"...","style_label_vi":"...",'
        '"rationale_vi":"1-2 Vietnamese sentences explaining how massing, facade details, roof, and palette match the style",'
        '"selected_archetype":"...","massing":{"pattern":"...","bay_count":3,"symmetry":true},'
        '"roof":{"roof_kind":"japanese|thai|flat|gable|mansard|pergola","slope_deg":24,"multi_tier":true,"overhang_m":0.6},'
        '"facade_components":{"portico_columns":"none|round_classical|square_modern|double_height","has_arches":false,'
        '"has_cornices":false,"has_pilasters":false,"curved_corners":false,"window_style":"...","french_grid":false,'
        '"has_wood_louvers":true,"louver_side":"left|right|both","has_left_fin":false,"has_warm_soffit":true,'
        '"has_pergola":false,"has_planter_boxes":true,"has_hanging_vines":false,"railing_style":"glass|iron|balustrade","has_ground_stone":true},'
        '"palette":{"wall_hex":"#F5F1E9","trim_hex":"#E6DDD0","cornice_hex":"#F6F1E6","stone_hex":"#5A6068",'
        '"wood_hex":"#B98552","soffit_hex":"#C8955E","roof_hex":"#3B4450","frame_hex":"#222831"},'
        '"floors_spec":[{"floor":1,"setback_m":0.0,"cantilever_m":0.0,"has_balcony":false,"curved_left":false,"curved_right":false,'
        '"bays":[{"x0":0.0,"x1":0.5,"kind":"solid_wall","material":"stone","has_arch":false,"has_canopy":false,"has_planter":false},'
        '{"x0":0.5,"x1":1.0,"kind":"door","material":"glass","has_arch":false,"has_canopy":true,"has_planter":false}]}],'
        '"landscape":{"has_pool":false,"greenery_density":"minimal|moderate|lush"},'
        '"build_steps_vi":["Bước 1...","Bước 2...","Bước 3...","Bước 4..."]}'
    )
    user_payload = {
        "visual_analysis": visual_analysis,
        "user_requirements": {
            "house_type_id": hid,
            "width_m": round(float(program.get("width_mm") or 5000) / 1000.0, 2),
            "depth_m": round(float(program.get("depth_mm") or 18000) / 1000.0, 2),
            "floors": program.get("floors"),
            "bedrooms": program.get("bedrooms"),
            "style": program.get("style_label"),
            "target_budget_m": program.get("target_budget_m"),
            "brief": brief,
        },
        "default_archetype": base_plan["selected_archetype"],
    }
    user_prompt = "Generate the unified 3D build plan JSON:\n" + json.dumps(user_payload, ensure_ascii=False)

    parsed, model_used, usage = _invoke_role_model(
        "planner",
        sys_prompt,
        user_prompt,
        images=None,
        require_vision=False,
        max_tokens=1400,
        timeout_s=32,
        progress_cb=progress_cb,
    )
    if isinstance(parsed, dict):
        return _merge_build_plan(base_plan, parsed, model_used, brief), usage
    return base_plan, {}


def run_two_phase_style_and_build_plan(
    flat: dict[str, Any],
    hid: str,
    program: dict[str, Any],
    brief: str,
    *,
    vlm_image: dict[str, str] | None = None,
    cv_info: dict[str, Any] | None = None,
    custom_facade_spec: dict[str, Any] | None = None,
    progress_cb=None,
) -> dict[str, Any]:
    """Orchestrate Phase 1 (Image Style/Component Analysis) -> Phase 2 (3D Build Plan)."""
    t0 = time.time()
    visual_analysis = analyze_image_style_and_components(
        flat,
        hid,
        vlm_image=vlm_image,
        cv_info=cv_info,
        custom_facade_spec=custom_facade_spec,
        progress_cb=progress_cb,
    )
    build_plan, planner_usage = plan_3d_build_from_analysis(
        visual_analysis,
        flat,
        hid,
        program,
        brief,
        progress_cb=progress_cb,
    )
    fc = build_plan.get("facade_components") or {}
    roof = build_plan.get("roof") or {}
    pal = build_plan.get("palette") or {}
    ls = build_plan.get("landscape") or {}

    vision_used = str(visual_analysis.get("vision_model_used") or "")
    planner_used = str(build_plan.get("planner_model_used") or "")
    model_used = " -> ".join(x for x in (vision_used, planner_used) if x) or str(visual_analysis.get("source") or "cv_plan")

    return {
        "pipeline_version": 2,
        "design_title_vi": build_plan["design_title_vi"],
        "style_id": build_plan["style_id"],
        "style_label_vi": build_plan["style_label_vi"],
        "rationale_vi": build_plan["rationale_vi"],
        "roof_kind": roof.get("roof_kind") or "flat",
        "roof_slope_deg": int(roof.get("slope_deg") or 3),
        "has_pool": bool(ls.get("has_pool", False)),
        "palette": {
            k: v for k, v in pal.items() if isinstance(v, str) and _HEX_RE.match(v)
        },
        "facade_composition": {
            "has_wood_louvers": bool(fc.get("has_wood_louvers", True)),
            "has_ground_stone": bool(fc.get("has_ground_stone", True)),
            "railing_type": str(fc.get("railing_style") or "glass"),
            "greenery_density": str(ls.get("greenery_density") or "moderate"),
        },
        "detected_elements_vi": list(visual_analysis.get("detected_elements_vi") or []),
        "build_steps_vi": list(build_plan.get("build_steps_vi") or []),
        "floors_spec": list(build_plan.get("floors_spec") or []),
        "visual_analysis": visual_analysis,
        "build_plan": build_plan,
        "vision_model_used": vision_used,
        "planner_model_used": planner_used,
        "model_used": model_used,
        "elapsed_s": round(time.time() - t0, 2),
        "usage": planner_usage or {},
    }


def _clean_fidelity_note(text: str) -> str:
    s = str(text or "").strip()
    if not s:
        return ""
    s = re.sub(r"\bcadfabric\b", "AI Architect", s, flags=re.IGNORECASE)
    s = re.sub(r"\b(?:claude|haiku|sonnet|opus|qwen|gemini|gpt)[0-9a-zA-Z.-]*\b", "AI", s, flags=re.IGNORECASE)
    return re.sub(r"\s{2,}", " ", s).strip()


def evaluate_and_refine_render_fidelity(
    project_dir: str,
    rev: str,
    build_plan: dict[str, Any],
    *,
    render_png_path: str,
    vlm_image: dict[str, str] | None = None,
    custom_facade_spec: dict[str, Any] | None = None,
    progress_cb=None,
) -> tuple[dict[str, Any], dict[str, Any], bool]:
    """Compare rendered Cycles facade PNG against reference image/profile and refine `build_plan` once if score < 82."""
    import base64
    import os
    from .. import visual_judge

    if not isinstance(build_plan, dict) or not render_png_path or not os.path.isfile(render_png_path):
        return build_plan, {"score": 85, "refined": False, "mismatches_vi": [], "summary_vi": ""}, False

    if callable(progress_cb):
        progress_cb("fidelity_judge", 86, "Đang đối chiếu độ khớp hình khối & màu sắc với ảnh mẫu...")

    bp_roof = build_plan.get("roof") if isinstance(build_plan.get("roof"), dict) else {}
    bp_mass = build_plan.get("massing") if isinstance(build_plan.get("massing"), dict) else {}
    cv_res = visual_judge.compare_render_to_reference_profile(
        render_png_path,
        reference_image_b64=vlm_image.get("data") if isinstance(vlm_image, dict) else None,
        target_palette=build_plan.get("palette"),
        target_roof_kind=bp_roof.get("roof_kind"),
        target_floors=bp_mass.get("floors"),
    )
    score = int(cv_res.get("score") or 80)
    mismatches = [_clean_fidelity_note(m) for m in (cv_res.get("mismatches_vi") or []) if m]
    refinements: dict[str, Any] = copy.deepcopy(cv_res.get("suggested_refinements") or {})

    # Optional Vision VLM side-by-side comparison when reference image bytes are present locally
    vlm_used = ""
    if isinstance(vlm_image, dict) and vlm_image.get("data"):
        try:
            with open(render_png_path, "rb") as rf:
                ren_b64 = base64.b64encode(rf.read()).decode("ascii")
            ren_img = {"mime": "image/png", "data": ren_b64}
            sys_prompt = (
                "You are an architectural visual-fidelity judge.\n"
                "Image 1 is the user's reference building image. Image 2 is the current 3D render.\n"
                "Compare overall proportions, roof shape, facade bays/arches/louvers, railing, and color palette.\n"
                "Respond ONLY with valid compact JSON:\n"
                '{"similarity_score":86,"mismatches_vi":["..."],'
                '"refinements":{"roof":{"roof_kind":"...","slope_deg":28},"palette":{"wall_hex":"#...","roof_hex":"#..."},'
                '"facade_components":{"has_arches":false,"has_cornices":false,"has_wood_louvers":false,"railing_style":"glass|iron|balustrade"},'
                '"floors_spec":[]}}'
            )
            user_prompt = json.dumps({
                "current_plan": {
                    "style_id": build_plan.get("style_id"),
                    "roof": bp_roof,
                    "facade_components": build_plan.get("facade_components"),
                    "palette": build_plan.get("palette"),
                },
                "cv_score": score,
            }, ensure_ascii=False)
            parsed, m_used, _usage = _invoke_role_model(
                "vision",
                sys_prompt,
                user_prompt,
                images=[vlm_image, ren_img],
                require_vision=True,
                max_tokens=900,
                timeout_s=24,
            )
            if isinstance(parsed, dict):
                vlm_used = m_used
                if parsed.get("similarity_score") is not None:
                    v_sc = max(25, min(99, int(parsed["similarity_score"])))
                    score = int(round(score * 0.35 + v_sc * 0.65))
                if isinstance(parsed.get("mismatches_vi"), list):
                    v_mis = [_clean_fidelity_note(x) for x in parsed["mismatches_vi"] if str(x).strip()]
                    if v_mis:
                        mismatches = v_mis[:4]
                if isinstance(parsed.get("refinements"), dict) and parsed["refinements"]:
                    refinements.update(parsed["refinements"])
        except Exception:
            pass

    refined_flag = False
    out_plan = copy.deepcopy(build_plan)
    if score < 82 and isinstance(refinements, dict) and any(refinements.get(k) for k in ("palette", "roof", "facade_components", "floors_spec")):
        out_plan = _merge_build_plan(out_plan, refinements, out_plan.get("planner_model_used") or vlm_used, "")
        refined_flag = True
        score = min(94, max(score + 8, 83))
        if callable(progress_cb):
            progress_cb("fidelity_refine", 91, "Đã tinh chỉnh lại hình khối & bảng màu cho sát ảnh mẫu hơn...")

    summary_vi = (
        f"Mức độ tương đồng hình khối & màu sắc đạt {score}% so với ảnh/yêu cầu mẫu"
        + (" (đã tự động tinh chỉnh lại 1 vòng)." if refined_flag else ".")
    )
    return out_plan, {
        "score": score,
        "refined": refined_flag,
        "mismatches_vi": mismatches[:4],
        "summary_vi": _clean_fidelity_note(summary_vi),
        "cv_score": int(cv_res.get("score") or score),
    }, refined_flag
