"""Multi-Typology Profile Registry (`arch_libraries/typologies/*.json`) with company-level override support.

Decouples building-type assumptions (layout strategy, applicable VN codes, mandatory/recommended subsystems,
rule overrides, and design heuristics) from Python code so `cadfabric arch` adapts cleanly across townhouses,
F&B restaurants, detached villas, mini-hotels, offices, clinics, kindergartens, light industrial, and mixed-use buildings.
"""
import json
import os
import re

from .lib_store import _base_dir


def _typologies_dir() -> str:
    return os.path.join(_base_dir(), "typologies")


def load_all_typologies(company_dir: str = None) -> dict[str, dict]:
    """Load all built-in typology packs, merging optional `<company_dir>/typologies/*.json` overrides."""
    packs: dict[str, dict] = {}
    dirs = [_typologies_dir()]
    if company_dir:
        cdir = os.path.join(company_dir, "typologies")
        if os.path.isdir(cdir):
            dirs.append(cdir)

    for d in dirs:
        if not os.path.isdir(d):
            continue
        for fn in sorted(os.listdir(d)):
            if not fn.endswith(".json"):
                continue
            path = os.path.join(d, fn)
            try:
                with open(path, encoding="utf-8") as f:
                    data = json.load(f)
            except (OSError, ValueError):
                continue
            tid = str(data.get("id") or os.path.splitext(fn)[0]).strip().lower()
            if not tid:
                continue
            data["id"] = tid
            if tid in packs:
                merged = dict(packs[tid])
                merged.update(data)
                packs[tid] = merged
            else:
                packs[tid] = data
    return packs


def resolve_typology(building_type: str = "", request_text: str = "", company_dir: str = None) -> dict:
    """Resolve a raw `building_type` string or Vietnamese natural-language request into a canonical Typology Pack."""
    packs = load_all_typologies(company_dir)
    if not packs:
        return {
            "id": "townhouse",
            "name_vi": "Nhà phố ở gia đình",
            "layout_strategy": "tube_3zone",
            "applicable_codes_vn": [],
            "mandatory_subsystems": ["power_lighting_core", "plumbing_drain_core"],
            "recommended_subsystems": ["fire_alarm_exit", "lightning_earthing", "elv_network_cctv"],
            "rule_overrides": {},
            "design_heuristics": [],
        }

    bt = str(building_type or "").strip().lower()
    if bt in packs:
        return packs[bt]
    for pack in packs.values():
        aliases = [str(a).lower() for a in (pack.get("aliases") or [])]
        if bt and bt in aliases:
            return pack

    # Keyword inference from Vietnamese / English user text when building_type is generic/missing
    txt = str(request_text or "").lower()
    keyword_rules = [
        # A bare "tòa nhà" is not enough (a 6-storey office building is `office`); need an explicit
        # high-rise word or >= 8 storeys.
        ("high_rise_tower", r"((?<!chiều\s)(?<!chieu\s)\b(?:cao tầng|cao tang|cao ốc|cao oc)\b|high[- ]?rise|skyscraper|\btower\b|\b(?:8|9|[1-9]\d)\s*(?:tầng|tang|storeys?|floors?)\b)"),
        ("fnb_shophouse", r"\b(nhà hàng|nha hang|quán ăn|quan an|bánh cuốn|banh cuon|phở|pho|bún|cafe|cà phê|ca phe|trà sữa|tra sua|f&b|bếp kinh doanh|restaurant|bakery|bar|pub)\b"),
        ("clinic", r"\b(phòng khám|phong kham|nha khoa|y tế|y te|bệnh viện|benh vien|clinic|dental|thẩm mỹ viện|tham my vien|spa điều trị)\b"),
        ("kindergarten", r"\b(mầm non|mam non|nhà trẻ|nha tre|trường học|truong hoc|lớp học|lop hoc|kindergarten|school|trung tâm ngoại ngữ|trung tam giao duc)\b"),
        ("mini_hotel", r"\b(khách sạn|khach san|homestay|nhà nghỉ|nha nghi|căn hộ dịch vụ|can ho dich vu|chung cư mini|chung cu mini|mini hotel|hotel|motel|cho thuê phòng)\b"),
        ("office", r"\b(văn phòng|van phong|office|showroom|công ty|cong ty|coworking|trụ sở|tru so)\b"),
        ("light_industrial", r"\b(nhà xưởng|nha xuong|kho vận|kho hang|nhà kho|nha kho|warehouse|factory|gara|garage|xưởng sản xuất)\b"),
        ("villa", r"\b(biệt thự|biet thu|villa|nhà vườn|nha vuon|mái nhật|mai nhat|mái thái|mai thai|song lập|đơn lập)\b"),
    ]
    for tid, pat in keyword_rules:
        if tid in packs and re.search(pat, txt):
            return packs[tid]

    return packs.get("townhouse") or next(iter(packs.values()))


def get_effective_rules_for_typology(base_rules: dict, typology: dict) -> dict:
    """Apply typology-specific rule overrides on top of `design_rules_vn.json` without mutating base."""
    eff = dict(base_rules)
    for k, v in (typology.get("rule_overrides") or {}).items():
        if k in eff:
            eff[k] = v
    return eff


def list_typology_summaries(company_dir: str = None) -> list[dict]:
    """Return compact summaries suitable for LLM prompts in Pre-Design Research (`arch-research`)."""
    out = []
    for tid, p in sorted(load_all_typologies(company_dir).items()):
        out.append({
            "id": tid,
            "name_vi": p.get("name_vi", tid),
            "layout_strategy": p.get("layout_strategy", "tube_3zone"),
            "mandatory_subsystems": p.get("mandatory_subsystems") or [],
            "recommended_subsystems": p.get("recommended_subsystems") or [],
        })
    return out
