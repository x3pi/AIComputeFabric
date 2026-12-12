"""ArchViz Art Director, Semantic Scene Composer, Role Ledger & Qwen/Claude Token Accounting (`director.py`).

Implements Sections 3, 5, 6, 11 & 12 of `CLAUDE.md — ARCHVIZ ENGINE`:
  - Offloads text-heavy `art_direction.json`, material narrative, and room-by-room prop selection to the local
    `Qwen` worker (`$0`), reserving external `Claude` strictly for independent multimodal A/B Visual Critique.
  - Records exact token counts (`qwen_tokens`, `claude_tokens`, `qwen_share_pct`) in `usage.json`.
  - Enforces strict `role` separation (`ENGINEERING`, `APPROVED_PRODUCT`, `VISUAL_ONLY`, `CONTEXT_ASSUMED`)
    and `ON_SURFACE` / `NO_COLLISION` spatial constraints in `scene_manifest.json` so `boq.xlsx` and `design.ifc`
    remain 100% byte-identical!
"""
from ... import tunables as _tn
import hashlib
import json
import math
import os
import random
import re
from ... import advisors, config
from ...llm import LLM
from . import registry



def load_archviz_rules(spec: dict = None, company_dir: str = None) -> dict:
    """ArchViz rules are data: base `archviz_rules.json` <- `<company_dir>/archviz_rules.json` <- spec['archviz_overrides']."""
    from ..lib_store import _base_dir, _deep_merge, load_scene_recipe, office_dir
    company_dir = office_dir(company_dir)
    with open(os.path.join(_base_dir(), "norms_materials", "archviz_rules.json"), encoding="utf-8") as f:
        rules = json.load(f)
    rules = _deep_merge(rules, load_scene_recipe(spec, company_dir).get("archviz_rules") or {})
    if company_dir and os.path.isfile(os.path.join(company_dir, "archviz_rules.json")):
        with open(os.path.join(company_dir, "archviz_rules.json"), encoding="utf-8") as f:
            rules = _deep_merge(rules, json.load(f))
    if spec and isinstance(spec.get("archviz_overrides"), dict):
        rules = _deep_merge(rules, spec["archviz_overrides"])
    return rules


def _deep_merge_rules(base: dict, over: dict) -> dict:
    from ..lib_store import _deep_merge
    return _deep_merge(base, over)


def registry_role(approved_reg: dict, aid: str, default: str) -> str:
    return ((approved_reg.get(aid) or {}).get("meta") or {}).get("role_default") or default


def asset_coverage(approved_reg: dict, rules: dict) -> dict:
    """Count approved assets per MVP category (§4.2). Missing groups are BLOCKED, never faked with primitives."""
    req = ((rules.get("mvp_coverage") or {}).get("required_categories")) or {}
    rows = []
    for cat, need in req.items():
        have = sorted(a for a, r in approved_reg.items() if (r.get("kind") == cat) or str(r.get("category") or "").startswith(cat))
        rows.append({"category": cat, "required": need, "approved": len(have), "asset_ids": have,
                     "status": "OK" if len(have) >= need else ("PARTIAL" if have else "BLOCKED")})
    return {"rows": rows, "blocked": [r["category"] for r in rows if r["status"] == "BLOCKED"]}

def asset_gap_register(approved_reg: dict, rules: dict, coverage: dict = None) -> dict:
    """Handover register of missing visual assets (never faked). Union of MVP coverage rows that are not OK and
    every category a data rule asks for (street_dressing items, gap notes) with no approved model. Per-category
    notes (impact, what the office must supply, what was tried) are data: archviz_rules.asset_gaps.by_category."""
    cov = coverage or asset_coverage(approved_reg, rules)
    notes = ((rules.get("asset_gaps") or {}).get("by_category")) or {}

    def _have(cat: str, excl: frozenset = frozenset()) -> list:
        return sorted(a for a, r in approved_reg.items() if ((r.get("kind") == cat) or str(r.get("category") or "").startswith(cat))
                      and not excl & {str(t).lower() for t in (r.get("tags") or [])})

    rows, seen = [], set()
    for r in cov.get("rows") or []:
        if r["status"] != "OK":
            rows.append({"category": r["category"], "required": r["required"], "approved": r["approved"], "status": r["status"], "source": "mvp_coverage"})
            seen.add(r["category"])
    sd = rules.get("street_dressing") or {}
    sd_ex = [str(t).lower() for t in (sd.get("exclude_tags") or [])]
    wanted = [(it.get("category"), "street_dressing", frozenset(sd_ex + [str(t).lower() for t in (it.get("exclude_tags") or [])]))
              for it in (sd.get("items") or []) if sd.get("enabled")]
    sl = rules.get("street_life") or {}
    sl_ex = [str(t).lower() for t in (sl.get("exclude_tags") or [])]
    wanted += [(it.get("category"), "street_life", frozenset(sl_ex + [str(t).lower() for t in (it.get("exclude_tags") or [])]))
               for it in (sl.get("items") or []) if sl.get("enabled")]
    wanted += [(c, "asset_gaps", frozenset()) for c in notes]
    for cat, src, excl in wanted:
        if cat and cat not in seen and not _have(cat, excl):
            rows.append({"category": cat, "required": 1, "approved": 0, "status": "BLOCKED", "source": src})
            seen.add(cat)
    for r in rows:
        n = notes.get(r["category"]) or {}
        r.update({k: n.get(k) for k in ("impact", "need", "tried") if n.get(k)})
    return {"rows": rows, "blocked": [r["category"] for r in rows if r["status"] == "BLOCKED"]}


def asset_gap_markdown(reg: dict, project: str = "", rev: str = "") -> str:
    lines = [f"# Sổ thiếu mẫu 3D — {project} {rev}".rstrip(), "",
             "Các nhóm dưới đây KHÔNG được dựng giả bằng khối thủ tục. Ảnh phối cảnh thiếu chúng là có chủ ý;",
             "văn phòng bổ sung mẫu (đúng giấy phép) vào kho rồi chạy lại ArchViz.", ""]
    if not reg.get("rows"):
        return "\n".join(lines + ["Không thiếu nhóm nào.", ""])
    lines += ["| Nhóm | Cần | Đã duyệt | Trạng thái | Ảnh hưởng | Cần cung cấp | Đã thử |", "|---|---|---|---|---|---|---|"]
    for r in reg["rows"]:
        lines.append(f"| `{r['category']}` | {r['required']} | {r['approved']} | {r['status']} | {r.get('impact') or ''} | {r.get('need') or ''} | {r.get('tried') or ''} |")
    return "\n".join(lines + [""])


class TokenUsageLedger:
    """Tracks exact prompt/completion token split between local `Qwen` worker ($0) and external `Claude` advisor."""

    def __init__(self):
        self.calls: list[dict] = []

    def record(self, agent_role: str, model_family: str, model_label: str, usage: dict | None):
        u = usage or {}
        inp = int(u.get("input") or u.get("prompt_tokens") or 0)
        out = int(u.get("output") or u.get("completion_tokens") or 0)
        c_read = int(u.get("cache_read") or (u.get("prompt_tokens_details") or {}).get("cached_tokens") or 0)
        c_write = int(u.get("cache_write") or 0)
        usd = float(u.get("usd") or 0.0)
        fam = "qwen" if "qwen" in model_family.lower() or model_family.lower() in ("worker", "local", "nothink", "think") else "external"
        self.calls.append({
            "agent_role": agent_role,
            "family": fam,
            "model": model_label,
            "input_tokens": inp,
            "output_tokens": out,
            "cache_read_tokens": c_read,
            "cache_write_tokens": c_write,
            "active_tokens": inp + out,
            "usd": round(usd, 5),
        })

    def summary(self) -> dict:
        q_tok = sum(c["active_tokens"] for c in self.calls if c["family"] == "qwen")
        e_tok = sum(c["active_tokens"] for c in self.calls if c["family"] != "qwen")
        tot = q_tok + e_tok
        q_calls = sum(1 for c in self.calls if c["family"] == "qwen")
        e_calls = sum(1 for c in self.calls if c["family"] != "qwen")
        tot_usd = round(sum(c["usd"] for c in self.calls), 4)
        return {
            "total_active_tokens": tot,
            "qwen_local_tokens": q_tok,
            "external_advisor_tokens": e_tok,
            "qwen_token_share_pct": round(100.0 * q_tok / tot, 1) if tot > 0 else 0.0,
            "external_token_share_pct": round(100.0 * e_tok / tot, 1) if tot > 0 else 0.0,
            "qwen_calls": q_calls,
            "external_calls": e_calls,
            "total_usd": tot_usd,
            "calls": self.calls,
        }


def _extract_json_obj(txt: str) -> dict | None:
    s = str(txt or "").strip()
    i0, i1 = s.find("{"), s.rfind("}")
    if i0 >= 0 and i1 > i0:
        try:
            return json.loads(s[i0 : i1 + 1])
        except ValueError:
            return None
    return None


def generate_art_direction(
    spec: dict,
    approved_reg: dict[str, dict],
    ledger: TokenUsageLedger = None,
    cfg: dict = None,
    use_qwen_worker: bool = True,
) -> dict:
    """Agent `A02_ArtDirector` + `A05_SlotCurator` powered by local `Qwen` worker (`$0` tokens!).
    Selects lighting mood, material storytelling, and approved CC0 decor props per room without inventing IDs.
    """
    c = cfg or config.load()
    ist = spec.get("interior_studio") or {}
    style_id = ist.get("style_id") or ("tropical_heritage_fnb" if spec.get("typology_id") == "fnb_shophouse" else "japandi_zen_resort")
    rooms_summary = [
        {"id": sp["id"], "storey": sp["storey_id"], "kind": sp.get("kind"), "name": sp.get("name"), "area_m2": round(sp["rect_mm"][2] * sp["rect_mm"][3] / 1e6, 1)}
        for sp in (spec.get("spaces") or [])
        if sp.get("kind") not in ("void", "courtyard")
    ]
    prop_ids = sorted(k for k, v in approved_reg.items() if v["kind"] == "model_3d")
    pbr_ids = sorted(k for k, v in approved_reg.items() if v["kind"] == "pbr_texture")
    hdri_ids = sorted(k for k, v in approved_reg.items() if v["kind"] == "hdri_sky")

    qwen_notes = {}
    if use_qwen_worker and c.get("url"):
        sys_p = (
            "Bạn là Giám đốc Mỹ thuật Diễn họa Kiến trúc (A02 Art Director) & Chuyên gia Bố cục Nội thất (A05 Scene Composer). "
            "CHỈ chọn từ danh sách `approved_3d_assets` và `approved_pbr_textures` được cung cấp (TUYỆT ĐỐI KHÔNG bịa ID mới, KHÔNG sửa kết cấu/tường/cửa/BOQ). "
            "Trả về DUY NHẤT 1 JSON hợp lệ theo schema: "
            '{"concept_title_vi": "...", "moodboard": {"exterior_vi": "...", "interior_vi": "...", "materials_lighting_vi": "..."}, '
            '"hero_lighting_presets": ["daylight", "blue_hour"], '
            '"room_styling_notes": [{"space_id": "...", "focal_story_vi": "...", "preferred_props": ["..."]}]}'
        )
        usr_p = json.dumps({
            "project_name": spec.get("name"),
            "typology_id": spec.get("typology_id"),
            "elderly_friendly": bool(spec.get("elderly_friendly")),
            "signboard_text": spec.get("signboard_text") or "",
            "style_id": style_id,
            "rooms": rooms_summary[:12],
            "approved_3d_assets": prop_ids,
            "approved_pbr_textures": pbr_ids,
            "approved_hdris": hdri_ids,
        }, ensure_ascii=False)
        try:
            llm = LLM(c, timeout=_tn.get("arch.archviz.director.generate_art_direction_2.timeout_s"))
            txt, u = advisors.chat_model(c, "qwen", llm, sys_p, usr_p, timeout=_tn.get("arch.archviz.director.generate_art_direction_2.timeout_s"), max_tokens=1400, temperature=0.2)
            if ledger is not None:
                ledger.record("A02_ArtDirector_Qwen", "qwen", c.get("model") or "Qwen-Local", u)
            parsed = _extract_json_obj(txt)
            if isinstance(parsed, dict):
                qwen_notes = parsed
        except Exception:  # noqa: BLE001
            qwen_notes = {}

        # Second Qwen Worker pass (`A04_MaterialMapper_Qwen`): physical UV scale & surface finish verification notes!
        sys_m = (
            "Bạn là Chuyên gia Vật liệu PBR Kiến trúc (A04 Material Designer). "
            "Kiểm tra bảng ánh xạ vật liệu PBR và trả về JSON ngắn gọn gồm `material_qc_notes_vi` (danh sách 4 lưu ý kiểm soát tỷ lệ vân gỗ, ron gạch, độ nhám chống trượt R11 và phản xạ kính/nước hồ Koi) và `blue_hour_kelvin_balance_vi`."
        )
        usr_m = json.dumps({"style_id": style_id, "pbr_assets": pbr_ids, "elderly_friendly": bool(spec.get("elderly_friendly"))}, ensure_ascii=False)
        try:
            llm2 = LLM(c, timeout=_tn.get("arch.archviz.director.generate_art_direction.timeout_s"))
            txt2, u2 = advisors.chat_model(c, "qwen", llm2, sys_m, usr_m, timeout=_tn.get("arch.archviz.director.generate_art_direction.timeout_s"), max_tokens=700, temperature=0.15)
            if ledger is not None:
                ledger.record("A04_MaterialDesigner_Qwen", "qwen", c.get("model") or "Qwen-Local", u2)
            pm2 = _extract_json_obj(txt2)
            if isinstance(pm2, dict):
                qwen_notes["material_qc"] = pm2
        except Exception:  # noqa: BLE001
            pass

    # Sanitize any Qwen-suggested prop IDs strictly against `approved_reg` (hard filter!)
    valid_room_notes = []
    for rn in (qwen_notes.get("room_styling_notes") or []):
        if not isinstance(rn, dict):
            continue
        kept_props = [p for p in (rn.get("preferred_props") or []) if p in approved_reg]
        valid_room_notes.append({
            "space_id": rn.get("space_id", ""),
            "focal_story_vi": rn.get("focal_story_vi", ""),
            "preferred_props": kept_props,
        })

    return {
        "schema_version": "archviz.art_direction.v1",
        "project_id": spec.get("project_id", "ARCH-AUTO-01"),
        "project_name": spec.get("name", ""),
        "style_id": style_id,
        "preserve_signboard_exact": spec.get("signboard_text") or "",
        "authored_by": "Qwen-Local-Worker + Deterministic-Guard" if qwen_notes else "Deterministic-Guard",
        "concept_title_vi": qwen_notes.get("concept_title_vi") or (
            "Biệt thự Nghỉ dưỡng Japandi Zen Đương đại — Gỗ Sồi Ấm, Đá Tự Nhiên & Vườn Hồ Koi Lên Đèn Chập Tối"
            if spec.get("typology_id") == "villa" else
            "Không gian Kiến trúc Nhiệt đới Đương đại Việt Nam — Gỗ Sồi, Mây Đan, Đá Mài Terrazzo & Ánh Sáng Ấm 2700K"
        ),
        "moodboard": qwen_notes.get("moodboard") or {
            "exterior_vi": "Mặt tiền vữa kem sần nhẹ kết hợp lam gỗ sồi đúng chiều thớ dọc, cây xanh nhiệt đới đa tầng lá thật, đá lát sân vườn R11 và mặt nước Hồ Koi phản chiếu bầu trời.",
            "interior_vi": "Không gian ấm cúng với sàn gạch có mạch ron tinh tế, thảm vải lanh thô, bộ ấm trà gốm trên bàn trà/bàn khách, sách & bình gốm thủ công tạo hơi thở đời sống thực.",
            "materials_lighting_vi": " Tương phản nhiệt độ màu chuẩn nhiếp ảnh kiến trúc: Ban ngày nắng xiên tự nhiên 5500K + HDRI mây trời; Chập tối (Blue Hour) bầu trời xanh thẫm 7500K tôn nổi toàn bộ khe LED 2700K, đèn bậc cầu thang và đèn nấm sân vườn.",
        },
        "material_qc": qwen_notes.get("material_qc") or {},
        "lighting_presets": [
            {"id": "daylight", "hdri_asset_id": "hdri_daylight_clear", "sun_elevation_deg": 40.0, "sun_energy": 4.2, "interior_light_mult": 1.0},
            {"id": "golden_hour", "hdri_asset_id": "hdri_golden_sunset", "sun_elevation_deg": 11.5, "sun_energy": 2.6, "interior_light_mult": 1.35},
            {"id": "blue_hour", "hdri_asset_id": "hdri_blue_hour_dusk", "sun_elevation_deg": -4.0, "sun_energy": 0.0, "interior_light_mult": 2.35},
            {"id": "interior_soft", "hdri_asset_id": "hdri_daylight_clear", "sun_elevation_deg": 34.0, "sun_energy": 2.8, "interior_light_mult": 1.25},
        ],
        "room_styling_notes": valid_room_notes,
    }


def style_tag_prefs(spec: dict, rules: dict) -> tuple:
    """(prefer_tags, avoid_tags, avoid_weight) for this project: default + typology + interior style layers (data)."""
    sp = (rules or {}).get("style_asset_preferences") or {}
    layers = [sp.get("default") or {}, (sp.get("by_typology") or {}).get(str(spec.get("typology_id") or "")) or {},
              (sp.get("by_style") or {}).get(str(((spec.get("interior_studio") or {}).get("style_id")) or "")) or {}]
    pref, avoid = set(), set()
    for L in layers:
        pref |= {str(t).lower() for t in L.get("prefer_tags") or []}
        avoid |= {str(t).lower() for t in L.get("avoid_tags") or []}
    return pref, avoid, float(sp.get("avoid_weight", 2))


def style_score(rec: dict, prefs: tuple) -> float:
    pref, avoid, w = prefs
    tags = {str(t).lower() for t in (rec or {}).get("tags") or []}
    return len(tags & pref) - w * len(tags & avoid)


def build_material_mapping(approved_reg: dict[str, dict]) -> dict:
    """Build explicit `material_mapping.json` linking logical BIM/Studio shaders to approved CC0 PBR map files & physical UV scale."""
    mapping: dict[str, dict] = {}
    for item in registry.CURATED_CC0_CATALOG:
        if item["kind"] != "pbr_texture":
            continue
        aid = item["asset_id"]
        rec = approved_reg.get(aid)
        files = (rec or {}).get("files") or {}
        local_dir = (rec or {}).get("local_dir") or ""
        maps_abs = {}
        for slot in ("base_color", "normal_gl", "roughness"):
            if slot in files and local_dir:
                p = os.path.join(local_dir, files[slot]["file"])
                if os.path.isfile(p):
                    maps_abs[slot] = p
        for mat_name in (item.get("target_materials") or []):
            mapping[mat_name] = {
                "asset_id": aid,
                "provider_id": item["provider_id"],
                "physical_scale_m": item["physical_scale_m"],
                "maps": maps_abs,
                "has_verified_pbr": bool(maps_abs.get("base_color")),
                "license_id": (rec or {}).get("license_id", "PROCEDURAL_FALLBACK"),
            }
    # Category entries ("cat:<category>") for cladding zones: first approved PBR asset of that category (any provider).
    for aid, rec in sorted(approved_reg.items()):
        if rec.get("kind") != "pbr_texture" or f"cat:{rec.get('category')}" in mapping:
            continue
        files, ldir = rec.get("files") or {}, rec.get("local_dir") or ""
        maps_abs = {slot: os.path.join(ldir, files[slot]["file"]) for slot in ("base_color", "normal_gl", "roughness", "metalness")
                    if slot in files and os.path.isfile(os.path.join(ldir, files[slot]["file"]))}
        if maps_abs.get("base_color"):
            mapping[f"cat:{rec['category']}"] = {"asset_id": aid, "provider_id": rec.get("provider_id"),
                                                 "physical_scale_m": (rec.get("meta") or {}).get("physical_scale_m") or [1.8, 1.8],
                                                 "maps": maps_abs, "has_verified_pbr": True, "license_id": rec.get("license_id")}
    return mapping


def design_product_for(sku: str):
    """Chair product the design uses for a set SKU (catalog seating resolved by seating.resolve), else None."""
    from ..lib_store import load_catalog
    from ..seating import resolve
    item = (load_catalog().get("items") or {}).get(sku)
    r = resolve(dict(item, id=sku)) if isinstance(item, dict) else None
    return r["chair_ref"] if r else None


def clamp_to_scale_range(target_h_m, dims_mm, rng_lo_hi=None):
    """Keep a requested height inside the asset's undistorted scale range (gates.scale_factor_range, same rule G05
    checks): a 4.6 m model is not stretched to a 7.5 m street tree; it stops at the range edge."""
    if not target_h_m or not dims_mm or not float(dims_mm[2] or 0):
        return target_h_m
    lo, hi = rng_lo_hi or [0.8, 1.25]
    real = float(dims_mm[2]) / 1000.0
    return round(min(max(float(target_h_m), real * float(lo)), real * float(hi)), 3)


def street_dressing_slots(W: float, item: dict) -> list:
    """(x, y) slots on the sidewalk for one street-dressing item (data: archviz_rules.street_dressing). Slots sit
    OUTSIDE the lot frontage by default (margin_m beyond each party wall) so they frame, never hide, the facade.
    y = -from_facade_m (street is -Y)."""
    y = -float(item.get("from_facade_m", 5.0))
    pitch, margin, n = float(item.get("pitch_m", 8.0)), float(item.get("margin_m", 2.0)), int(item.get("per_side", 1))
    out = []
    for side in item.get("sides") or ["left", "right"]:
        for k in range(max(0, n)):
            x = -margin - k * pitch if side == "left" else W + margin + k * pitch
            out.append((round(x, 3), round(y, 3)))
    return out


def _asset_dim_m(rec: dict, dim: str):
    """Real size of an approved model in metres: 'height' = Z extent, 'length' = longer footprint side (None = unknown)."""
    d = (rec.get("meta") or {}).get("dimensions_mm")
    if not (isinstance(d, (list, tuple)) and len(d) == 3):
        return None
    return float(d[2]) / 1000.0 if dim == "height" else max(float(d[0]), float(d[1])) / 1000.0


def street_life_candidates(approved_reg: dict, sl: dict, item: dict) -> list:
    """Approved model ids for one street_life item (data: archviz_rules.street_life): right category, no excluded tag,
    real size inside item.dims_m (so a 12 m 'person' or a 0.3 m scooter part never gets placed). Sorted for determinism."""
    excl = {str(t).lower() for t in (list(sl.get("exclude_tags") or []) + list(item.get("exclude_tags") or []))}
    lo_hi = item.get("dims_m")
    out = []
    for a, r in sorted(approved_reg.items()):
        if r.get("kind") != "model_3d" or not str(r.get("category") or "").startswith(str(item.get("category") or "\0")):
            continue
        if excl & {str(t).lower() for t in (r.get("tags") or [])}:
            continue
        if any(str(x) in a for x in (item.get("exclude_asset_ids") or [])):
            continue
        if item.get("exclude_name_terms"):
            nm = re.sub(r"[^a-z0-9]+", " ", str((r.get("meta") or {}).get("source_name") or a).lower())
            if any(re.search(r"\b" + re.escape(str(t).lower()) + r"\b", nm) for t in item["exclude_name_terms"]):
                continue
        if lo_hi:
            v = _asset_dim_m(r, item.get("dim") or "height")
            if v is None or not (float(lo_hi[0]) <= v <= float(lo_hi[1])):
                continue
        out.append(a)
    return out


def street_life_placements(W: float, sl: dict, approved_reg: dict, rng) -> list:
    """People / vehicles on the sidewalk from data: one placement per slot, models cycled across the slots. People are
    scaled to item.height_m (a [min, max] range); vehicles keep their real size."""
    out, taken = [], []   # taken = (x, y, radius) of what is already placed: nothing may overlap
    for item in sl.get("items") or []:
        cands = street_life_candidates(approved_reg, sl, item)
        if not cands:
            continue
        for si, slot in enumerate(item.get("slots") or []):
            aid = cands[si % len(cands)]
            rec = approved_reg[aid]
            if not rec.get("entry_file"):
                continue
            real = _asset_dim_m(rec, "height")
            hr = item.get("height_m")
            h = rng.uniform(float(hr[0]), float(hr[1])) if isinstance(hr, (list, tuple)) and len(hr) == 2 else (float(hr) if hr else real)
            loc = [round(W * float(slot.get("x_frac", 0.5)), 3), float(slot.get("y_m", -3.0))]
            fp = _asset_dim_m(rec, "length") or 0.6
            rad = max(0.3, fp / 2.0) if item.get("dim") == "length" else 0.35
            gap = float(sl.get("min_gap_m", 0.25))
            if any(math.hypot(loc[0] - tx, loc[1] - ty) < rad + tr + gap for tx, ty, tr in taken):
                continue   # would overlap something already on the sidewalk
            taken.append((loc[0], loc[1], rad))
            out.append({"id": f"AVZ_{item.get('id', 'Life')}_{si + 1}", "asset_id": aid, "entry_file": rec["entry_file"],
                        "role": "CONTEXT_ASSUMED", "category": item.get("category"), "height_m": round(h or 1.66, 3),
                        "location_m": [loc[0], loc[1], 0.0],
                        "rot_z_deg": float(slot.get("rot_deg", rng.uniform(0, 360)))})
    return out


def compose_archviz_scene_manifest(spec: dict, approved_reg: dict[str, dict], seed: int = 42, choices: dict = None) -> dict:
    """Agent `A05_SceneComposer` + `A06_HumanLandscape`:
    Builds deterministic, reproducible `scene_manifest.json` with explicit `role` tags (`ENGINEERING`, `APPROVED_PRODUCT`,
    `VISUAL_ONLY`, `CONTEXT_ASSUMED`) and `ON_SURFACE` / `IN_CORNER` / `NO_COLLISION` spatial relationships!
    Zero `VISUAL_ONLY` or `CONTEXT_ASSUMED` object ever alters `boq.xlsx` or `design.ifc`!
    `choices` (asset_search.load_choices: `<project>/inputs/asset_choices.json`): a person's pick per element / SKU /
    dressing object -> swap the asset, remove a dressing object, keep the design's procedural mesh, or stand a real
    asset in for the whole planned element (picture only; BOQ and IFC keep the SKU).
    """
    from . import asset_search
    rng = random.Random(seed)
    applied_choices: list[dict] = []
    storeys_by_id = {s["id"]: s for s in (spec.get("storeys") or [])}
    spaces_by_id = {sp["id"]: sp for sp in (spec.get("spaces") or [])}
    walls_by_id = {w["id"]: w for w in (spec.get("walls") or [])}

    # Collect door clearance zones (`Ø1150mm` around every door opening midpoint) so props NEVER block doors!
    door_zones: dict[str, list[tuple[float, float]]] = {}
    for op in spec.get("openings") or []:
        if op.get("kind") != "door":
            continue
        hw = walls_by_id.get(op.get("host_wall_id"))
        if not hw:
            continue
        x1, y1 = float(hw["start_mm"][0]), float(hw["start_mm"][1])
        x2, y2 = float(hw["end_mm"][0]), float(hw["end_mm"][1])
        L = math.hypot(x2 - x1, y2 - y1)
        if L < 1.0:
            continue
        off = float(op.get("offset_mm") or 0.0) + float(op.get("width_mm") or 900.0) * 0.5
        dx = (x1 + (x2 - x1) / L * off) / 1000.0
        dy = (y1 + (y2 - y1) / L * off) / 1000.0
        door_zones.setdefault(op["storey_id"], []).append((dx, dy))

    def _is_door_clear(sid: str, xm: float, ym: float, min_dist_m: float = 0.95) -> bool:
        return all(math.hypot(xm - dx, ym - dy) >= min_dist_m for dx, dy in door_zones.get(sid, []))

    # 1. Record immutable `ENGINEERING` and `APPROVED_PRODUCT` anchors for full traceability
    protected_summary = {
        "walls": len(spec.get("walls") or []),
        "slabs": len(spec.get("slabs") or []),
        "columns": len(spec.get("columns") or []),
        "beams": len(spec.get("beams") or []),
        "openings": len(spec.get("openings") or []),
        "stairs": len(spec.get("stairs") or []),
        "approved_fixtures": len(spec.get("fixtures") or []),
        "landscape_elements": len(spec.get("landscape_elements") or []),
    }

    placements: list[dict] = []
    used_assets: set[str] = set()

    def _add_prop(obj_id: str, aid: str, role: str, rel: str, parent_id: str, sid: str, room_id: str, pos_m: tuple[float, float, float], rot_deg: float, target_h_m: float):
        ck, ch = asset_search.choice_for(choices, object_id=obj_id)
        if ch:
            if ch.get("remove"):
                applied_choices.append({"key": ck, "object_id": obj_id, "action": "removed", "by": ch.get("by")})
                return
            if ch.get("asset_id") and ch["asset_id"] != aid:
                if ch["asset_id"] in approved_reg:
                    aid = ch["asset_id"]
                    target_h_m = clamp_to_scale_range(target_h_m, (approved_reg[aid].get("meta") or {}).get("dimensions_mm"),
                                                      ((load_archviz_rules(spec).get("gates") or {}).get("scale_factor_range")))
                    applied_choices.append({"key": ck, "object_id": obj_id, "action": "asset", "asset_id": aid, "by": ch.get("by")})
                else:
                    applied_choices.append({"key": ck, "object_id": obj_id, "action": "ignored", "reason": "asset not approved", "by": ch.get("by")})
            if ch.get("yaw_deg") is not None:
                rot_deg = float(ch["yaw_deg"])
        if aid not in approved_reg:
            return
        dims = (approved_reg[aid].get("meta") or {}).get("dimensions_mm")
        real_h = round(float(dims[2]) / 1000.0, 3) if dims else None
        if target_h_m is None:
            if not real_h:
                return
            target_h_m = real_h
        used_assets.add(aid)
        placements.append({
            "object_id": obj_id,
            "asset_id": aid,
            "asset_revision": approved_reg[aid]["revision"],
            "entry_file": approved_reg[aid]["entry_file"],
            "role": role,
            "boq_impact_vnd": 0,
            "relation": rel,
            "parent_element_id": parent_id,
            "storey_id": sid,
            "space_id": room_id,
            "location_m": [round(float(v), 4) for v in pos_m],
            "rot_z_deg": round(float(rot_deg), 1),
            "target_height_m": round(float(target_h_m), 3),
            "real_height_m": real_h,
            "scale_factor": round(float(target_h_m) / real_h, 3) if real_h else None,
            "provenance": f"{approved_reg[aid].get('license_id') or 'UNLICENSED'}:{approved_reg[aid]['provider']}:{approved_reg[aid]['provider_id']}",
        })

    # 2. `ON_SURFACE` props + primitive-group replacements: rules are data (`archviz_rules.json`), matched by SKU.
    av_rules = load_archviz_rules(spec)
    dress_rules = (av_rules.get("surface_dressing") or {}).get("rules") or []
    group_rules = (av_rules.get("primitive_group_replacements") or {}).get("rules") or []
    prefs = style_tag_prefs(spec, av_rules)
    group_replacements: list[dict] = []
    hide_parts: list[dict] = []
    cycle_idx: dict[str, int] = {}
    for fx in spec.get("fixtures") or []:
        fid = fx["id"]
        sku = str(fx.get("sku") or "")
        sid = fx.get("storey_id", "F1")
        sp_id = fx.get("space_id", "")
        px, py, pz = [float(v) / 1000.0 for v in fx["pos_mm"]]
        rot_rad = math.radians(float(fx.get("rot_deg") or 0.0))
        c_r, s_r = math.cos(rot_rad), math.sin(rot_rad)
        ck_fx, ch_fx = asset_search.choice_for(choices, element_id=fid, sku=sku)
        rule = next((r for r in dress_rules if r["sku_contains"] in sku), None)
        if rule:
            for pr in rule.get("props") or []:
                cands = [a for a in pr["assets"] if a in approved_reg]
                if not cands:
                    continue
                if pr.get("pick") == "cycle":
                    key = f"{rule['sku_contains']}:{pr['name']}"
                    aid = cands[cycle_idx.get(key, 0) % len(cands)]
                    cycle_idx[key] = cycle_idx.get(key, 0) + 1
                else:
                    aid = cands[0]
                lx, ly = pr["local_m"]
                wx, wy = px + lx * c_r - ly * s_r, py + lx * s_r + ly * c_r
                rot = rng.uniform(0, 360) if pr.get("rot_deg") == "random" else float(pr.get("rot_deg") or 0.0)
                _add_prop(f"AVZ_{fid}_{pr['name']}", aid, registry_role(approved_reg, aid, "VISUAL_ONLY"), "ON_SURFACE", fid, sid, sp_id,
                          (wx, wy, pz + float(pr["z_top_m"])), rot, None if pr.get("height_m") is None else float(pr["height_m"]))
            if rule.get("hide_parts_regex"):
                hide_parts.append({"parent_element_id": fid, "regex": rule["hide_parts_regex"].replace("{fid}", re.escape(fid)), "reason": "replaced by surface dressing"})
        for gr in ([] if (ch_fx or {}).get("keep_procedural") else group_rules):
            if gr["sku_contains"] not in sku:
                continue
            cands = sorted((a for a, r in approved_reg.items() if r.get("kind") == "model_3d" and r.get("category") == gr["category"]
                            and (r.get("meta") or {}).get("dimensions_mm")),
                           key=lambda a: (-style_score(approved_reg[a], prefs), cycle_idx.get("grp:" + a, 0), a))
            if gr.get("use_design_product"):
                # the design names the product (catalog seating): render exactly that one, or keep the design primitive
                ref = design_product_for(sku)
                cands = [a for a in cands if a == ref]
            group_replacements.append({
                "rule_id": gr["id"], "parent_element_id": fid, "storey_id": sid, "space_id": sp_id,
                "part_regex": gr["part_regex"].replace("{fid}", re.escape(fid)),
                "candidate_assets": [{"asset_id": a, "asset_revision": approved_reg[a]["revision"], "entry_file": approved_reg[a]["entry_file"],
                                      "dimensions_mm": approved_reg[a]["meta"]["dimensions_mm"],
                                      "provenance": f"{approved_reg[a]['license_id']}:{approved_reg[a]['provider']}:{approved_reg[a]['provider_id']}"} for a in cands],
                "face": gr.get("face", "keep"), "fit": gr.get("fit", "real_size"),
                "max_footprint_ratio": float(gr.get("max_footprint_ratio") or 1.5),
                "role": gr.get("role", "VISUAL_ONLY"), "boq_impact_vnd": 0, "parent_center_m": [px, py, pz],
            })
            for a in cands:
                used_assets.add(a)
            break
        if ch_fx and ch_fx.get("keep_procedural"):
            applied_choices.append({"key": ck_fx, "element_id": fid, "action": "keep_procedural", "by": ch_fx.get("by")})
        elif ch_fx and ch_fx.get("asset_id"):
            a = ch_fx["asset_id"]
            rec_a = approved_reg.get(a) or {}
            dims_a = (rec_a.get("meta") or {}).get("dimensions_mm")
            if rec_a.get("kind") == "model_3d" and dims_a and rec_a.get("entry_file"):
                as_rules = asset_search.load_rules()
                fc = as_rules.get("fixture_choice") or {}
                lim = asset_search.fixture_limits(asset_search.category_for_sku(sku, as_rules) or str(rec_a.get("category") or ""), as_rules)
                excl = str(fc.get("exclude_parts_regex") or "")
                yaw = float(ch_fx.get("yaw_deg") if ch_fx.get("yaw_deg") is not None else fc.get("default_yaw_deg") or 0.0)
                group_replacements.append({
                    "rule_id": "user_choice", "parent_element_id": fid, "storey_id": sid, "space_id": sp_id,
                    "part_regex": "^" + re.escape(fid) + "()(?:$|_" + (f"(?!{excl})" if excl else "") + ")",
                    "candidate_assets": [{"asset_id": a, "asset_revision": rec_a["revision"], "entry_file": rec_a["entry_file"], "dimensions_mm": dims_a,
                                          "provenance": f"{rec_a.get('license_id')}:{rec_a['provider']}:{rec_a['provider_id']}"}],
                    "face": "fixture", "fixture_rot_deg": float(fx.get("rot_deg") or 0.0) + yaw, "fit": lim.get("fit", "real_size"),
                    "scale_range": lim.get("scale_range"),
                    "max_footprint_ratio": lim.get("max_footprint_ratio", 1.10), "min_footprint_ratio": lim.get("min_footprint_ratio", 0.0),
                    "max_height_ratio": lim.get("max_height_ratio", 0.0), "min_height_ratio": lim.get("min_height_ratio", 0.0),
                    "role": "APPROVED_PRODUCT", "boq_impact_vnd": 0, "parent_center_m": [px, py, pz],
                    "choice_key": ck_fx, "chosen_by": ch_fx.get("by"), "stands_in_for_sku": sku,
                })
                used_assets.add(a)
                applied_choices.append({"key": ck_fx, "element_id": fid, "action": "stand_in", "asset_id": a, "by": ch_fx.get("by")})
            else:
                applied_choices.append({"key": ck_fx, "element_id": fid, "action": "ignored", "reason": "asset not an approved 3D model with real size", "by": ch_fx.get("by")})

    # 3. Replace Indoor Icosphere Plants & Populate Sunlit Terrace / Hallway Corners with Real CC0 Potted Botanicals!
    pot_rule = av_rules.get("floor_plants") or {}
    pot_cycle = sorted((a for a, r in approved_reg.items() if r.get("category") == pot_rule.get("category", "vegetation.indoor_pot")
                        and float(((r.get("meta") or {}).get("dimensions_mm") or [0, 0, 0])[2]) >= 1000.0 * float(pot_rule.get("min_real_height_m", 0.6))),
                       key=lambda a: (-style_score(approved_reg[a], prefs), a))
    if not pot_cycle:
        pot_cycle = ["__none__"]
    for idx_ie, ie in enumerate(spec.get("interior_elements") or []):
        if ie.get("kind") == "indoor_plant":
            cx_p = 0.5 * (ie["bbox_min_mm"][0] + ie["bbox_max_mm"][0]) / 1000.0
            cy_p = 0.5 * (ie["bbox_min_mm"][1] + ie["bbox_max_mm"][1]) / 1000.0
            cz_p = ie["bbox_min_mm"][2] / 1000.0
            aid_p = pot_cycle[idx_ie % len(pot_cycle)]
            _add_prop(f"AVZ_{ie['id']}_Botanical", aid_p, "VISUAL_ONLY", "REPLACES_PRIMITIVE", ie["id"], ie["storey_id"], ie["space_id"], (cx_p, cy_p, cz_p), rng.uniform(0, 360), None)

    for idx_sp, sp in enumerate(spec.get("spaces") or []):
        sid = sp["storey_id"]
        st = storeys_by_id.get(sid)
        if not st or st.get("is_roof"):
            continue
        z_fl = float(st.get("elevation_mm") or 0.0) / 1000.0
        rx, ry, rw, rd = [float(v) / 1000.0 for v in sp["rect_mm"]]
        if sp.get("kind") in ("terrace", "balcony") and rw >= 2.2 and rd >= 1.4:
            for c_i, (px_c, py_c) in enumerate(((rx + 0.55, ry + 0.55), (rx + rw - 0.55, ry + 0.55))):
                if _is_door_clear(sid, px_c, py_c):
                    aid_t = pot_cycle[(idx_sp + c_i) % len(pot_cycle)]
                    _add_prop(f"AVZ_{sp['id']}_Pot_{c_i}", aid_t, "VISUAL_ONLY", "IN_CORNER", sp["id"], sid, sp["id"], (px_c, py_c, z_fl), rng.uniform(0, 360), None)

    # 4. Upgrade Garden Orchard Trees, Koi Pond Shrubs & Tea Pavilion Props with Real CC0 3D Botanicals!
    for ls in spec.get("landscape_elements") or []:
        lid = ls["id"]
        if lid == "LS-TREES-ORCHARD" and ls.get("trees_mm"):
            for it, (tx_mm, ty_mm, th_mm) in enumerate(ls["trees_mm"]):
                h_m = max(3.2, min(5.4, (float(th_mm) / 1000.0) * 1.10))
                canopy_aid = "mod_shrub_garden_01" if "mod_shrub_garden_01" in approved_reg else "mod_garden_tree_02"
                _add_prop(
                    f"AVZ_LS_Tree_{it}", canopy_aid, "APPROVED_PRODUCT", "REPLACES_PRIMITIVE",
                    lid, "F1", "SITE_GARDEN", (tx_mm / 1000.0, ty_mm / 1000.0, 0.0),
                    (it * 67.0 + rng.uniform(-18.0, 18.0)) % 360.0, h_m,
                )
        elif lid == "LS-TEA-PAVILION":
            vx, vy = ls["pos_mm"][0] / 1000.0, ls["pos_mm"][1] / 1000.0
            _add_prop("AVZ_Pavilion_TeaSet", "mod_tea_set_01", "VISUAL_ONLY", "ON_SURFACE", lid, "F1", "SITE_GARDEN", (vx, vy, 0.625), 25.0, 0.17)
            _add_prop("AVZ_Pavilion_Lantern", "mod_lantern_01", "VISUAL_ONLY", "ON_SURFACE", lid, "F1", "SITE_GARDEN", (vx + 0.48, vy + 0.18, 0.625), 10.0, 0.34)
        elif lid == "LS-KOI-POND":
            kx, ky = ls["pos_mm"][0] / 1000.0, ls["pos_mm"][1] / 1000.0
            kw, kd = ls["size_mm"][0] / 1000.0, ls["size_mm"][1] / 1000.0
            for si_k in range(6):
                ang = si_k * (math.pi / 3.0) + 0.35
                sx_k = kx + math.cos(ang) * (kw * 0.56)
                sy_k = ky + math.sin(ang) * (kd * 0.56)
                sh_id = "mod_shrub_garden_01" if si_k % 2 == 0 else "mod_shrub_garden_02"
                _add_prop(f"AVZ_KoiShrub_{si_k}", sh_id, "VISUAL_ONLY", "AROUND_WATER", lid, "F1", "SITE_GARDEN", (sx_k, sy_k, 0.0), rng.uniform(0, 360), rng.uniform(0.52, 0.74))

    # 4b. Street dressing (data: archviz_rules.street_dressing): street trees / lamps on the sidewalk, outside the
    #     frontage; first approved asset of each category, real height (jitter from data), CONTEXT_ASSUMED.
    sd = av_rules.get("street_dressing") or {}
    if sd.get("enabled") and not (isinstance(spec.get("estate_site"), dict) and spec["estate_site"].get("enabled")) \
            and spec.get("typology_id") not in (sd.get("typology_not_in") or []):
        W_sd = float(spec["site"]["width_mm"]) / 1000.0
        for item in sd.get("items") or []:
            excl = {str(t).lower() for t in (list(sd.get("exclude_tags") or []) + list(item.get("exclude_tags") or []))}
            cands = sorted(a for a, r in approved_reg.items() if r.get("kind") == "model_3d" and r.get("category") == item.get("category")
                           and not excl & {str(t).lower() for t in (r.get("tags") or [])}
                           and not any(str(x) in a for x in (item.get("exclude_asset_ids") or [])))
            if not cands:
                continue
            jit = item.get("height_jitter") or [1.0, 1.0]
            for si, (sx, sy) in enumerate(street_dressing_slots(W_sd, item)):
                aid = cands[si % len(cands)]
                dims = (approved_reg[aid].get("meta") or {}).get("dimensions_mm")
                base_h = float(item["height_m"]) if item.get("height_m") else (float(dims[2]) / 1000.0 if dims else None)
                th = base_h * rng.uniform(float(jit[0]), float(jit[1])) if base_h else None
                th = clamp_to_scale_range(th, dims, (av_rules.get("gates") or {}).get("scale_factor_range"))
                _add_prop(f"AVZ_CTX_{item.get('id', 'Street')}_{si}", aid, "CONTEXT_ASSUMED", "ON_SIDEWALK", "SITE", "F1", "STREET",
                          (sx, sy, 0.0), float(item.get("rot_deg", rng.uniform(0, 360))), th)

    # 5. Street life (data: archviz_rules.street_life): people and motorbikes from verified 3D models only (never
    #    cones / toy primitives); models filtered by tag + real size, slots from data, CONTEXT_ASSUMED.
    people_placements = []
    sl = av_rules.get("street_life") or {}
    if sl.get("enabled") and spec.get("typology_id") not in (sl.get("typology_not_in") or []):
        people_placements = street_life_placements(float(spec["site"]["width_mm"]) / 1000.0, sl, approved_reg, rng)
        used_assets.update(p["asset_id"] for p in people_placements)

    for k, rec in approved_reg.items():
        if rec["kind"] in ("pbr_texture", "hdri_sky"):
            used_assets.add(k)

    return {
        "schema_version": "archviz.scene_manifest.v1",
        "project_id": spec.get("project_id", "ARCH-AUTO-01"),
        "seed": seed,
        "protected_engineering_counts": protected_summary,
        "role_policy": {
            "ENGINEERING": "Immutable BIM structural, envelope & MEP elements from DesignSpec/IFC4",
            "APPROVED_PRODUCT": "Catalog/BOQ items already priced in boq.xlsx (visual mesh upgraded 1:1 without changing quantity or price)",
            "VISUAL_ONLY": "Photorealistic styling props (tea sets, books, ceramic vases, planters) — 0 VND BOQ impact",
            "CONTEXT_ASSUMED": "Human scale figures & surrounding neighborhood massing — 0 VND BOQ impact, toggleable in viewer",
        },
        "placements": placements,
        "people_figures": people_placements,
        "group_replacements": group_replacements,
        "hide_primitive_parts": hide_parts,
        "applied_choices": applied_choices,
        "used_asset_ids": sorted(used_assets),
    }


def placeholder_candidates(approved_reg: dict, rules: dict) -> dict:
    """Per placeholder category (archviz_rules.placeholders.by_category): approved real-size 3D models of the mapped
    asset category, largest footprint first (Blender picks the first that fits the procedural cluster)."""
    out = {}
    for cat, r in (((rules.get("placeholders") or {}).get("by_category")) or {}).items():
        pref = r.get("asset_category_prefix")
        if not pref:
            continue
        rows = []
        for a, rec in approved_reg.items():
            dims = (rec.get("meta") or {}).get("dimensions_mm")
            if rec.get("kind") == "model_3d" and str(rec.get("category") or "").startswith(pref) and dims and rec.get("entry_file"):
                rows.append({"asset_id": a, "category": rec.get("category"), "asset_revision": rec.get("revision"), "entry_file": rec["entry_file"],
                             "dimensions_mm": dims, "provenance": rec.get("provider"), "variants": (rec.get("meta") or {}).get("variants")})
        pref = list(r.get("prefer_asset_categories") or [])
        rank = (lambda c: next((i for i, p in enumerate(pref) if str(c or "").startswith(p)), len(pref)))
        out[cat] = sorted(rows, key=lambda x: (rank(x["category"]), -max(float(x["dimensions_mm"][0]), float(x["dimensions_mm"][1])), x["asset_id"]))
    return out


def compute_file_sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            b = f.read(65536)
            if not b:
                break
            h.update(b)
    return h.hexdigest()

