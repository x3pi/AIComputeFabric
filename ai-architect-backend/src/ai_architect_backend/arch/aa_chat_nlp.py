"""Stage-aware Vietnamese natural language chat command parser for AI Architect (`cadfabric.active`)."""
import copy
import json
import os
import re
import unicodedata
from typing import Any

from . import aa_house_types, aa_steps, aa_template_3d, bim_params, budget_autofit, chat_edit, engine as E
from .cost_vn import estimate_project_cost, export_cost_deliverables
from .flow_io import _write_json
from .flow_locks import locked_ops, set_lock
from .qto_engine import compute_project_qto
from .spec_schema import deterministic_ifc_guid


def _norm(s: str) -> str:
    t = unicodedata.normalize("NFD", str(s or "")).replace("đ", "d").replace("Đ", "D")
    return "".join(c for c in t if unicodedata.category(c) != "Mn").lower().strip()


_COLOR_MAP = [
    (("kem", "sua", "cream", "beige"), ("#F4EFE6", "kem sáng")),
    (("trang", "white", "ngoc trai"), ("#F7F5F0", "trắng ngọc trai")),
    (("xam", "ghi", "grey", "gray"), ("#9EA6B0", "xám hiện đại")),
    (("den", "than", "charcoal"), ("#2E343B", "đen than")),
    (("nau", "go", "walnut", "brown"), ("#7A5438", "nâu gỗ ấm")),
    (("vang", "gold", "champagne"), ("#D9BE8C", "vàng champagne")),
    (("xanh reu", "green", "sage"), ("#5E7866", "xanh rêu")),
]


def _parse_ops_from_vietnamese(message: str, spec: dict) -> tuple[list[dict], dict[str, Any]]:
    raw = str(message or "").strip()
    n = _norm(raw)
    ops: list[dict] = []
    extra: dict[str, Any] = {}

    # 1. Roof type changes
    if "mai nhat" in n:
        ops.append({"op": "set_roof_type", "roof_type": "Mái Nhật", "roof_slope_deg": 28})
    elif "mai thai" in n:
        ops.append({"op": "set_roof_type", "roof_type": "Mái Thái", "roof_slope_deg": 35})
    elif "mai bang" in n:
        ops.append({"op": "set_roof_type", "roof_type": "Mái bằng", "roof_slope_deg": 2})

    # 2. Target part detection
    target_part = "walls"
    if any(k in n for k in ("mat tien", "facade", "op da", "gach the", "lam go")):
        target_part = "facade"
    elif any(k in n for k in ("cua chinh", "cua di", "cua go")):
        target_part = "mainDoor"
    elif "cua so" in n:
        target_part = "windows"
    elif any(k in n for k in ("lan can", "ban cong")):
        target_part = "railing"
    elif any(k in n for k in ("cong", "hang rao")):
        target_part = "gateFence"
    elif "mai" in n and not ops:
        target_part = "roof"

    # 3. Element lock / unlock commands
    if "mo khoa" in n:
        extra["lock_cmd"] = {"elementId": target_part, "locked": False}
    elif "khoa " in n or n.startswith("khoa"):
        extra["lock_cmd"] = {"elementId": target_part, "locked": True}

    # 4. Pool & Pergola features
    if any(k in n for k in ("bo ho boi", "xoa ho boi", "bo be boi")):
        extra["has_pool"] = False
    elif any(k in n for k in ("them ho boi", "them be boi", "co ho boi")):
        extra["has_pool"] = True

    if any(k in n for k in ("them pergola", "gian hoa", "mai kinh")):
        extra["has_pergola"] = True

    # 5. Storey count (e.g. "tang len 4 tang", "len 3 tang", "doi thanh 2 tang", "them 1 tang")
    cur_floors = max(1, len([s for s in (spec.get("storeys") or []) if not s.get("is_roof")]) or 2)
    m_fl = re.search(r"(?:tang len|doi thanh|len|xuong|con|thanh)\s*(\d)\s*tang", n)
    if m_fl:
        extra["target_floors"] = max(1, min(6, int(m_fl.group(1))))
    elif "them 1 tang" in n:
        extra["target_floors"] = min(6, cur_floors + 1)

    # 6. Color / Material detection
    for kws, (hex_code, lbl) in _COLOR_MAP:
        if any(k in n for k in kws):
            ops.append({"op": "set_part_material", "part_id": target_part, "hex": hex_code})
            extra["color_label"] = lbl
            break

    if "op da" in n or "da tu nhien" in n or "marble" in n:
        ops.append({"op": "set_part_material", "part_id": "facade", "materialId": "stone-marble-white", "hex": "#F1ECE1"})
    elif "gach the" in n:
        ops.append({"op": "set_part_material", "part_id": "facade", "materialId": "brick-warm", "hex": "#B45C46"})
    elif "lam go" in n or "go nhua" in n:
        ops.append({"op": "set_part_material", "part_id": "facade", "materialId": "wood-teak-slat", "hex": "#A97448"})
    elif "cua go" in n:
        ops.append({"op": "update_opening_group", "group": "mainDoor", "material": "Gỗ tự nhiên"})
        ops.append({"op": "set_part_material", "part_id": "mainDoor", "materialId": "wood-walnut", "hex": "#6E4A32"})

    if "lan can kinh" in n:
        ops.append({"op": "set_balcony_railing", "railing_type": "glass"})
    elif "lan can sat" in n:
        ops.append({"op": "set_balcony_railing", "railing_type": "iron-bars"})
    elif "lan can go" in n:
        ops.append({"op": "set_balcony_railing", "railing_type": "wood-slats"})

    # 7. Window count edits
    if "them cua so" in n or "mo them cua so" in n:
        cur_w = int(((spec.get("exterior_config") or {}).get("window_count")) or 3)
        ops.append({"op": "update_opening_group", "group": "windows", "count": min(6, cur_w + 1)})
    elif "bot cua so" in n or "xoa cua so" in n:
        cur_w = int(((spec.get("exterior_config") or {}).get("window_count")) or 3)
        ops.append({"op": "update_opening_group", "group": "windows", "count": max(1, cur_w - 1)})

    # 8. Parametric floor height (e.g. "tang 1 cao 4.2m" or "chieu cao tang 3.6m")
    m_g = re.search(r"tang\s*1\s*cao\s*(\d+(?:[.,]\d+)?)", n)
    if m_g:
        extra["bim_params"] = {"groundFloorHeight": float(m_g.group(1).replace(",", "."))}
    else:
        m_f = re.search(r"(?:chieu cao tang|cac tang cao|tang tren cao)\s*(\d+(?:[.,]\d+)?)", n)
        if m_f:
            extra["bim_params"] = {"floorHeight": float(m_f.group(1).replace(",", "."))}

    # 9. Budget tiers
    if any(k in n for k in ("tiet kiem", "giam chi phi", "re hon")):
        extra["tier_id"] = "saving"
    elif any(k in n for k in ("cao cap", "luxury", "hang sang")):
        extra["tier_id"] = "premium"
    elif "tieu chuan" in n:
        extra["tier_id"] = "standard"

    # 10. Auto-revision branch trigger
    explicit_branch = any(
        k in n for k in ("phien ban moi", "phuong an 2", "phuong an moi", "tao ban moi", "luu phien ban", "nhanh moi")
    )
    major_change = (
        "target_floors" in extra
        or "has_pool" in extra
        or any(o.get("op") == "set_roof_type" for o in ops)
        or "tier_id" in extra
    )
    if explicit_branch and (ops or extra or major_change):
        extra["branch_revision"] = True
    elif major_change and explicit_branch:
        extra["branch_revision"] = True

    return ops, extra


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


def apply_vietnamese_chat_command(
    project_dir: str,
    rev: str,
    message: str,
    *,
    stage_id: int = 2,
    create_revision: bool = False,
) -> dict[str, Any]:
    """Parse a Vietnamese command into CadFabric mutations, auto-branch revisions if requested, and rebuild 3D/BOQ."""
    spec, _ = E.load_spec(project_dir, rev)
    ops, extra = _parse_ops_from_vietnamese(message, spec)

    if "lock_cmd" in extra:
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
            "replyVi": f"{act_lbl} `{lc['elementId']}` trong sổ khóa BIM (`flow_locks`).",
        }

    # Check element locks before applying anything
    lock_candidates = list(ops)
    if "bim_params" in extra:
        lock_candidates.append({"op": "bim_params", "target_id": "walls", "storey_id": "F1"})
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
    if should_branch and (ops or any(k in extra for k in ("has_pool", "has_pergola", "target_floors", "bim_params", "tier_id"))):
        snap = aa_house_types.create_project_revision_snapshot(
            project_dir,
            source_rev=rev,
            label=str(message or "").strip()[:56] or "Phương án mới",
            by="Chat AI Architect",
        )
        target_rev = str(snap["rev"])

    notes: list[str] = []
    if ops:
        mut = chat_edit.mutate_spec_for_ai_architect(project_dir, target_rev, ops, rebuild_fast_glb=False)
        notes.extend(mut.get("diffSummary") or [])

    if "bim_params" in extra:
        bp = extra["bim_params"]
        bim_params.apply_bim_parametric_sliders(project_dir, target_rev, bp, rebuild_ifc=False)
        for k, v in bp.items():
            lbl = "Chiều cao tầng 1" if k == "groundFloorHeight" else "Chiều cao các tầng trên"
            notes.append(f"{lbl} → {v}m")

    need_spec_rebuild = any(k in extra for k in ("has_pool", "has_pergola", "target_floors"))
    if need_spec_rebuild:
        updated_spec, spath = E.load_spec(project_dir, target_rev)
        tctx = updated_spec.setdefault("template_3d_context", {})
        ai_syn = tctx.setdefault("ai_synthesis", {})
        if "has_pool" in extra:
            ai_syn["has_pool"] = bool(extra["has_pool"])
            tctx["has_pool"] = bool(extra["has_pool"])
            notes.append("Thêm hồ bơi sân vườn 3D" if extra["has_pool"] else "Bỏ hồ bơi sân vườn")
        if "has_pergola" in extra:
            ext_cfg = updated_spec.setdefault("exterior_config", {})
            extras = list(ext_cfg.get("extras") or [])
            if "Giàn pergola gỗ" not in extras:
                extras.append("Giàn pergola gỗ")
            ext_cfg["extras"] = extras
            ext_top = updated_spec.setdefault("exterior", {})
            top_extras = list(ext_top.get("extras") or [])
            if "pergola" not in top_extras:
                top_extras.append("pergola")
            ext_top["extras"] = top_extras
            notes.append("Bổ sung giàn pergola ngoại thất")
        if "target_floors" in extra:
            tf = int(extra["target_floors"])
            _apply_storeys_count(updated_spec, tf)
            notes.append(f"Cập nhật quy mô → {tf} tầng")

        updated_spec = E.propagate_spec(updated_spec)
        updated_spec = aa_template_3d.refresh_spec_blueprint_3d(updated_spec)
        with chat_edit.project_lock(project_dir, "cập nhật mô hình qua chat"):
            _write_json(spath, updated_spec)

    if "tier_id" in extra:
        b = budget_autofit.simulate_and_autofit_budget(
            project_dir, target_rev, tier_id=extra["tier_id"], auto_fit=False, apply=True
        )
        notes.append(f"Chuyển gói vật tư {extra['tier_id']} (khái toán ~{b.get('quick_reference_m')} triệu đ)")

    if notes:
        final_spec, _ = E.load_spec(project_dir, target_rev)
        rdir = os.path.abspath(E.rev_dir(project_dir, target_rev))
        pb_path = E.project_pricebook(project_dir)
        qto = compute_project_qto(final_spec, pricebook_path=pb_path)
        est = estimate_project_cost(final_spec, qto, pricebook_path=pb_path)
        export_cost_deliverables(qto, est, os.path.join(rdir, "cost"))
        aa_steps._step_02_exterior_concept(project_dir, target_rev, {}, lambda _m: None)
        try:
            from . import aa_blueprint_drawings
            aa_blueprint_drawings.export_blueprint_technical_drawings(project_dir, target_rev)
        except Exception:
            pass

    if not notes:
        return {
            "ok": True,
            "rev": target_rev,
            "prevRev": rev,
            "createdRevision": False,
            "appliedOps": [],
            "replyVi": "Đã ghi nhận yêu cầu. Bạn có thể yêu cầu cụ thể như: 'thêm hồ bơi và đổi mái bằng tạo phương án 2', 'tầng 1 cao 4.2m', 'tăng lên 3 tầng', hoặc 'khóa mặt tiền'.",
        }

    rev_note = f" (đã tạo nhánh **{target_rev.upper()}** để so sánh với {rev.upper()})" if target_rev != rev else ""
    return {
        "ok": True,
        "rev": target_rev,
        "prevRev": rev,
        "createdRevision": target_rev != rev,
        "appliedOps": ops,
        "diffSummary": notes,
        "replyVi": f"Đã cập nhật trực tiếp vào OpenBIM & 3D AI Architect{rev_note}: " + "; ".join(notes) + ".",
    }

