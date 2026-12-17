"""Kit rules: base `arch_libraries/kit/kit_rules.json` <- `<office>/kit_rules.json` <- by_style[style] <- spec.kit_overrides.

JSON only, safe inside Blender (the office layer is skipped when the config package is unavailable)."""
from __future__ import annotations

import json
import os


def _deep_merge(base: dict, over: dict) -> dict:
    out = dict(base)
    for k, v in (over or {}).items():
        out[k] = _deep_merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out


def _base_path() -> str:
    here = os.path.dirname(os.path.abspath(__file__))
    return os.path.join(os.path.dirname(os.path.dirname(here)), "arch_libraries", "kit", "kit_rules.json")


def load_kit_rules(spec: dict | None = None, company_dir: str | None = None) -> dict:
    with open(_base_path(), encoding="utf-8") as f:
        rules = json.load(f)
    try:
        from ..lib_store import office_dir
        company_dir = office_dir(company_dir)
    except Exception:  # noqa: BLE001 - inside Blender without the package config
        pass
    if company_dir and os.path.isfile(os.path.join(company_dir, "kit_rules.json")):
        with open(os.path.join(company_dir, "kit_rules.json"), encoding="utf-8") as f:
            rules = _deep_merge(rules, json.load(f))
    style = ((spec or {}).get("architectural_plan") or {}).get("style_id")
    if style and isinstance((rules.get("by_style") or {}).get(style), dict):
        rules = _deep_merge(rules, rules["by_style"][style])
    if spec and isinstance(spec.get("kit_overrides"), dict):
        rules = _deep_merge(rules, spec["kit_overrides"])
    return rules
