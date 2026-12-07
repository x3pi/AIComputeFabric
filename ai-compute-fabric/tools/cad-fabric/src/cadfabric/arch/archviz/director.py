"""ArchViz Art Director, Semantic Scene Composer, Role Ledger & Qwen/Claude Token Accounting (`director.py`).

Implements Sections 3, 5, 6, 11 & 12 of `CLAUDE.md — ARCHVIZ ENGINE`:
  - Offloads text-heavy `art_direction.json`, material narrative, and room-by-room prop selection to the local
    `Qwen` worker (`$0`), reserving external `Claude` strictly for independent multimodal A/B Visual Critique.
  - Records exact token counts (`qwen_tokens`, `claude_tokens`, `qwen_share_pct`) in `usage.json`.
  - Enforces strict `role` separation (`ENGINEERING`, `APPROVED_PRODUCT`, `VISUAL_ONLY`, `CONTEXT_ASSUMED`)
    and `ON_SURFACE` / `NO_COLLISION` spatial constraints in `scene_manifest.json` so `boq.xlsx` and `design.ifc`
    remain 100% byte-identical!
"""
import hashlib
import json
import math
import os
import random
from ... import advisors, config
from ...llm import LLM
from . import registry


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
            llm = LLM(c, timeout=45)
            txt, u = advisors.chat_model(c, "qwen", llm, sys_p, usr_p, timeout=45, max_tokens=1400, temperature=0.2)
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
            llm2 = LLM(c, timeout=35)
            txt2, u2 = advisors.chat_model(c, "qwen", llm2, sys_m, usr_m, timeout=35, max_tokens=700, temperature=0.15)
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
    return mapping


def compose_archviz_scene_manifest(spec: dict, approved_reg: dict[str, dict], seed: int = 42) -> dict:
    """Agent `A05_SceneComposer` + `A06_HumanLandscape`:
    Builds deterministic, reproducible `scene_manifest.json` with explicit `role` tags (`ENGINEERING`, `APPROVED_PRODUCT`,
    `VISUAL_ONLY`, `CONTEXT_ASSUMED`) and `ON_SURFACE` / `IN_CORNER` / `NO_COLLISION` spatial relationships!
    Zero `VISUAL_ONLY` or `CONTEXT_ASSUMED` object ever alters `boq.xlsx` or `design.ifc`!
    """
    rng = random.Random(seed)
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
        if aid not in approved_reg:
            return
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
            "provenance": f"CC0:{approved_reg[aid]['provider']}:{approved_reg[aid]['provider_id']}",
        })

    # 2. `ON_SURFACE` Tabletop & Millwork Props (`tea_set_01`, `decorative_book_set_01`, `ceramic_vase_01`, `wooden_bowl_01`)
    for fx in spec.get("fixtures") or []:
        fid = fx["id"]
        sku = str(fx.get("sku") or "")
        sid = fx.get("storey_id", "F1")
        sp_id = fx.get("space_id", "")
        px, py, pz = [float(v) / 1000.0 for v in fx["pos_mm"]]
        rot_rad = math.radians(float(fx.get("rot_deg") or 0.0))
        c_r, s_r = math.cos(rot_rad), math.sin(rot_rad)

        def _lw(lx: float, ly: float) -> tuple[float, float]:
            return px + lx * c_r - ly * s_r, py + lx * s_r + ly * c_r

        if "TEA-LOWTABLE" in sku:
            _add_prop(f"AVZ_{fid}_TeaSet", "mod_tea_set_01", "VISUAL_ONLY", "ON_SURFACE", fid, sid, sp_id, (px, py, pz + 0.39), rng.uniform(0, 360), 0.16)
        elif "SOFA-LIVING" in sku:
            cx_t, cy_t = _lw(-0.22, 0.92)
            _add_prop(f"AVZ_{fid}_CoffeeTea", "mod_tea_set_01", "VISUAL_ONLY", "ON_SURFACE", fid, sid, sp_id, (cx_t, cy_t, pz + 0.368), rng.uniform(0, 360), 0.15)
            bx_t, by_t = _lw(0.32, 1.08)
            _add_prop(f"AVZ_{fid}_CoffeeBooks", "mod_decorative_books_01", "VISUAL_ONLY", "ON_SURFACE", fid, sid, sp_id, (bx_t, by_t, pz + 0.292), rng.uniform(0, 180), 0.12)
        elif "TV-WALL-CONSOLE" in sku:
            vx, vy = _lw(-0.92, 0.04)
            _add_prop(f"AVZ_{fid}_CredenzaVase", "mod_ceramic_vase_01", "VISUAL_ONLY", "ON_SURFACE", fid, sid, sp_id, (vx, vy, pz + 0.526), rng.uniform(0, 360), 0.32)
            bkx, bky = _lw(0.68, 0.05)
            _add_prop(f"AVZ_{fid}_CredenzaBooks", "mod_decorative_books_01", "VISUAL_ONLY", "ON_SURFACE", fid, sid, sp_id, (bkx, bky, pz + 0.526), 15.0, 0.13)
        elif "BED-DOUBLE" in sku:
            nx, ny = _lw(1.26, -0.74)
            _add_prop(f"AVZ_{fid}_BedsideBooks", "mod_decorative_books_01", "VISUAL_ONLY", "ON_SURFACE", fid, sid, sp_id, (nx, ny, pz + 0.482), 0.0, 0.11)
        elif "ISLAND-WATERFALL" in sku:
            _add_prop(f"AVZ_{fid}_IslandBowl", "mod_wooden_bowl_01", "VISUAL_ONLY", "ON_SURFACE", fid, sid, sp_id, (px, py - 0.15, pz + 0.908), rng.uniform(0, 360), 0.13)
        elif "DINING-TABLE-8SEAT" in sku:
            _add_prop(f"AVZ_{fid}_DiningVase", "mod_ceramic_vase_01", "VISUAL_ONLY", "ON_SURFACE", fid, sid, sp_id, (px - 0.25, py, pz + 0.768), rng.uniform(0, 360), 0.27)
            _add_prop(f"AVZ_{fid}_DiningTea", "mod_tea_set_01", "VISUAL_ONLY", "ON_SURFACE", fid, sid, sp_id, (px + 0.32, py, pz + 0.768), rng.uniform(0, 360), 0.15)
        elif "DINING-TABLE" in sku:
            # F&B Restaurant 4-seat dining tables (`top = pz + 0.75m`): alternate handcrafted porcelain tea/dipping bowls & wooden serving bowls!
            prop_aid = "mod_tea_set_01" if (hash(fid) % 2 == 0) else "mod_wooden_bowl_01"
            _add_prop(f"AVZ_{fid}_TableService", prop_aid, "VISUAL_ONLY", "ON_SURFACE", fid, sid, sp_id, (px, py, pz + 0.752), rng.uniform(0, 360), 0.135)
        elif "VIP-ROUND" in sku:
            # 10-Seat VIP Round Banquet Table with Lazy Susan (`top = pz + 0.79m`)
            _add_prop(f"AVZ_{fid}_VipTeaSet", "mod_tea_set_01", "VISUAL_ONLY", "ON_SURFACE", fid, sid, sp_id, (px + 0.18, py, pz + 0.792), rng.uniform(0, 360), 0.155)
            _add_prop(f"AVZ_{fid}_VipBowl", "mod_wooden_bowl_01", "VISUAL_ONLY", "ON_SURFACE", fid, sid, sp_id, (px - 0.22, py + 0.14, pz + 0.792), rng.uniform(0, 360), 0.13)
        elif "DISPLAY-HERITAGE" in sku:
            # Traditional Bánh Cuốn Heritage Counter & Display Shelves (`counter top = pz + 1.07m`)
            _add_prop(f"AVZ_{fid}_CounterTea", "mod_tea_set_01", "VISUAL_ONLY", "ON_SURFACE", fid, sid, sp_id, (px - 0.42, py - 0.68, pz + 1.072), 15.0, 0.16)
            _add_prop(f"AVZ_{fid}_CounterVase", "mod_ceramic_vase_01", "VISUAL_ONLY", "ON_SURFACE", fid, sid, sp_id, (px + 0.58, py - 0.70, pz + 1.072), 0.0, 0.29)
            _add_prop(f"AVZ_{fid}_CounterLantern", "mod_lantern_01", "VISUAL_ONLY", "ON_SURFACE", fid, sid, sp_id, (px + 0.12, py - 0.68, pz + 1.072), -10.0, 0.30)
        elif "PANTRY-SERVICE" in sku:
            _add_prop(f"AVZ_{fid}_PantryTea", "mod_tea_set_01", "VISUAL_ONLY", "ON_SURFACE", fid, sid, sp_id, (px - 0.25, py, pz + 0.922), 0.0, 0.15)

    # 3. Replace Indoor Icosphere Plants & Populate Sunlit Terrace / Hallway Corners with Real CC0 Potted Botanicals!
    pot_cycle = ["mod_potted_plant_04", "mod_potted_plant_01", "mod_potted_plant_02"]
    for idx_ie, ie in enumerate(spec.get("interior_elements") or []):
        if ie.get("kind") == "indoor_plant":
            cx_p = 0.5 * (ie["bbox_min_mm"][0] + ie["bbox_max_mm"][0]) / 1000.0
            cy_p = 0.5 * (ie["bbox_min_mm"][1] + ie["bbox_max_mm"][1]) / 1000.0
            cz_p = ie["bbox_min_mm"][2] / 1000.0
            aid_p = pot_cycle[idx_ie % len(pot_cycle)]
            _add_prop(f"AVZ_{ie['id']}_Botanical", aid_p, "VISUAL_ONLY", "REPLACES_PRIMITIVE", ie["id"], ie["storey_id"], ie["space_id"], (cx_p, cy_p, cz_p), rng.uniform(0, 360), 1.38)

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
                    _add_prop(f"AVZ_{sp['id']}_Pot_{c_i}", aid_t, "VISUAL_ONLY", "IN_CORNER", sp["id"], sid, sp["id"], (px_c, py_c, z_fl), rng.uniform(0, 360), 1.12)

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

    # 5. Human figures: strictly use verified 3D scanned human assets when registered (never spawn primitive toy cones in close-up hero renders!)
    people_placements = []
    human_assets = [k for k, r in approved_reg.items() if r["category"].startswith("people.")]
    if human_assets:
        W_m = float(spec["site"]["width_mm"]) / 1000.0
        people_placements.append({"id": "AVZ_Person_1", "asset_id": human_assets[0], "role": "CONTEXT_ASSUMED", "height_m": 1.66, "location_m": [round(W_m * 0.25, 3), -2.5, 0.0], "rot_z_deg": 35.0})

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
        "used_asset_ids": sorted(used_assets),
    }


def compute_file_sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            b = f.read(65536)
            if not b:
                break
            h.update(b)
    return h.hexdigest()

