"""Actionable remediation hints & controlled waivers for failed/warned pipeline checks.

Each check step (`codecheck`, `coordination`, `sun`, `structure`, `requirements`, `decisions`) produces
normalized findings classifying:
  - who fixes it: AI edit (`ai_fix`), human 3D edit (`manual_edit`), brief update (`re_brief`), or data intake (`fill_data`)
  - whether a human may conscientiously note & skip (`can_waive`) vs. hard blockers (`can_waive=False`) that are
    refused even at the API level (`ValueError`).

Waivers live at `revisions/<rev>/flow/waivers.json`, bound to `spec_sha256`. When `design_spec.json` changes,
prior waivers become stale (`stale_waivers`) and appear as blockers in `decisions` until re-verified or cleared.
"""
import datetime
import json
import os
import re

from . import data_needs as DN
from . import engine as E

CHECK_STEPS = ("codecheck", "coordination", "sun", "structure", "requirements", "decisions")

_HARD_GATES = {"A1", "A2", "A3", "A4", "A5", "A6"}
_HARD_CLASHES = {"xuyen_dam_cot", "thiet_bi_trung_dam_cot", "kien_truc_trung_ket_cau", "xuyen_mong", "day_xuyen_cua"}
_HARD_STRUCT = {"model_smaller", "over_capacity"}
_WAIVERS_REL = os.path.join("flow", "waivers.json")


def _rdir(pd: str, rev: str) -> str:
    return os.path.join(os.path.abspath(pd), "revisions", rev)


def _rd(path: str):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def _wr_atomic(path: str, doc: dict) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def _current_spec_sha(pd: str, rev: str) -> str:
    spec = _rd(os.path.join(_rdir(pd, rev), "design_spec.json"))
    if not isinstance(spec, dict):
        return ""
    return E.spec_sha256(spec)


def waive_block_reason(finding_id: str, step_id: str = "") -> str:
    """Return a non-empty Vietnamese reason if `finding_id` is a hard blocker that CANNOT be waived."""
    fid = str(finding_id or "").strip()
    if not fid:
        return "Thiếu mã hạng mục cần xử lý."
    bare = fid.split(":", 1)[-1]
    if bare in _HARD_GATES or fid in _HARD_GATES:
        return f"Cổng an toàn/quy chuẩn bắt buộc ({bare}) không được phép ghi chú bỏ qua — phải sửa thiết kế hoặc thông số."
    if bare.startswith("planning_") or fid.startswith("planning_"):
        return f"Chỉ tiêu quy hoạch ({bare}) là giới hạn pháp lý — phải sửa thiết kế hoặc cập nhật hồ sơ quy hoạch."
    if bare in _HARD_CLASHES or fid in _HARD_CLASHES:
        return f"Va chạm kết cấu/cửa nặng ({bare}) ảnh hưởng trực tiếp thi công và an toàn — bắt buộc xử lý."
    if bare in _HARD_STRUCT or fid in _HARD_STRUCT:
        return f"Sai lệch an toàn kết cấu ({bare}) so với bản tính kỹ sư — không được ghi chú bỏ qua."
    if fid.startswith("signer_") or bare.startswith("signer_"):
        return f"Chữ ký hành nghề ({bare}) là điều kiện bắt buộc trước khi phát hành hồ sơ."
    if fid.startswith("blocking_need_") or bare.startswith("blocking_need_"):
        return f"Dữ liệu bắt buộc ({bare}) chưa cung cấp — hãy nạp dữ liệu thay vì bỏ qua."
    if step_id == "decisions" and fid.startswith("decisions:gate:"):
        return "Cổng quy chuẩn còn trượt ở Bước Rà soát quy chuẩn — phải xử lý trước khi ký phát hành."
    return ""


def waivers_path(pd: str, rev: str) -> str:
    return os.path.join(_rdir(pd, rev), _WAIVERS_REL)


def load_waivers(pd: str, rev: str) -> dict:
    doc = _rd(waivers_path(pd, rev))
    if not isinstance(doc, dict):
        return {"schema": "cadfabric.waivers.v1", "waivers": {}, "history": []}
    doc.setdefault("schema", "cadfabric.waivers.v1")
    if not isinstance(doc.get("waivers"), dict):
        doc["waivers"] = {}
    if not isinstance(doc.get("history"), list):
        doc["history"] = []
    return doc


def active_and_stale_waivers(pd: str, rev: str) -> dict:
    """Split stored waivers into active (matching current spec_sha256) vs stale (spec modified afterwards)."""
    doc = load_waivers(pd, rev)
    cur_sha = _current_spec_sha(pd, rev)
    active, stale = {}, {}
    for wid, w in (doc.get("waivers") or {}).items():
        if not isinstance(w, dict):
            continue
        w_sha = str(w.get("spec_sha256") or "")
        is_stale = bool(cur_sha and w_sha and w_sha != cur_sha)
        entry = dict(w, stale=is_stale)
        if is_stale:
            stale[wid] = entry
        else:
            active[wid] = entry
    return {"spec_sha256": cur_sha, "active": active, "stale": stale, "all": {**active, **stale}}


def set_waiver(
    pd: str,
    rev: str,
    finding_id: str,
    by: str,
    note: str = "",
    *,
    step_id: str = "",
    title: str = "",
    remove: bool = False,
) -> dict:
    """Create/update or remove a controlled waiver for `finding_id`. Refuses hard blockers and short notes."""
    fid = str(finding_id or "").strip()
    if not fid:
        raise ValueError("Thiếu mã hạng mục (id).")
    who = str(by or "").strip()
    if not who:
        raise ValueError("Cần nhập tên người chịu trách nhiệm (by).")

    doc = load_waivers(pd, rev)
    now = datetime.datetime.now().isoformat(timespec="seconds")
    sha = _current_spec_sha(pd, rev)

    if remove:
        existed = doc["waivers"].pop(fid, None)
        if not existed:
            raise ValueError(f"Không tìm thấy ghi chú bỏ qua cho {fid}.")
        doc["history"].append({"action": "remove", "id": fid, "by": who, "at": now, "spec_sha256": sha})
        doc["history"] = doc["history"][-200:]
        _wr_atomic(waivers_path(pd, rev), doc)
        return {"removed": True, "id": fid, "spec_sha256": sha}

    blocked = waive_block_reason(fid, step_id=step_id)
    if blocked:
        raise ValueError(blocked)
    clean_note = str(note or "").strip()
    if len(clean_note) < 4:
        raise ValueError("Lý do ghi chú & bỏ qua phải có ít nhất 4 ký tự để truy vết trách nhiệm.")

    entry = {
        "id": fid,
        "step": str(step_id or fid.split(":", 1)[0] or ""),
        "title": str(title or fid)[:180],
        "by": who[:80],
        "note": clean_note[:500],
        "at": now,
        "spec_sha256": sha,
    }
    doc["waivers"][fid] = entry
    doc["history"].append({"action": "set", "id": fid, "by": entry["by"], "note": entry["note"], "at": now, "spec_sha256": sha})
    doc["history"] = doc["history"][-200:]
    _wr_atomic(waivers_path(pd, rev), doc)
    return {"waiver": entry, "spec_sha256": sha}


def _act_ai(prompt: str, label: str = "🤖 Nhờ AI đề xuất sửa") -> dict:
    return {"kind": "ai_fix", "label": label, "target": "edit", "prompt": prompt}


def _act_edit(label: str = "✎ Mở Bước 4 sửa tay") -> dict:
    return {"kind": "manual_edit", "label": label, "target": "edit"}


def _act_brief(label: str = "↺ Về Bước 1 sửa đề bài") -> dict:
    return {"kind": "re_brief", "label": label, "target": "interior"}


def _act_data(need_id: str, label: str = "📥 Nạp dữ liệu ngay") -> dict:
    return {"kind": "fill_data", "label": label, "need_id": need_id}


def _act_step(step_id: str, label: str) -> dict:
    return {"kind": "goto_step", "label": label, "target": step_id}


def _make_item(
    fid: str,
    step_id: str,
    title: str,
    detail: str,
    severity: str,
    owner: str,
    actions: list,
    waivers_map: dict,
    *,
    extra: dict = None,
) -> dict:
    reason = waive_block_reason(fid, step_id=step_id)
    w = waivers_map.get(fid)
    item = {
        "id": fid,
        "step": step_id,
        "title": title,
        "detail": detail,
        "severity": severity,
        "owner": owner,
        "can_waive": not bool(reason),
        "waive_blocked_reason": reason,
        "actions": list(actions),
        "waiver": w,
    }
    if extra:
        item.update(extra)
    return item


def _inspect_codecheck(rdir: str, waivers_map: dict) -> tuple:
    doc = _rd(os.path.join(rdir, "build", "codecheck.json"))
    if not isinstance(doc, dict):
        return [], False
    items = []
    for row in doc.get("rows") or []:
        if row.get("ok"):
            continue
        gate = str(row.get("gate") or "").strip()
        fid = f"codecheck:{gate}"
        issues = row.get("issues") or []
        head = "; ".join(str(x) for x in issues[:3])
        if len(issues) > 3:
            head += f" (+{len(issues) - 3} lỗi)"
        detail = head or str(row.get("title") or "Cổng kiểm chưa đạt.")
        prompt = f"Sửa lỗi cổng {gate} ({row.get('title') or ''}): {issues[0] if issues else detail}"
        actions = [_act_ai(prompt[:260]), _act_edit()]
        if gate.startswith("planning_"):
            actions.append(_act_brief())
        items.append(_make_item(fid, "codecheck", f"Cổng {gate}: {row.get('title') or gate}", detail, "error", "human+ai", actions, waivers_map))

    unver = ((doc.get("rules") or {}).get("unverified")) or []
    if unver:
        fid = "codecheck:unverified_rules"
        detail = f"Còn {len(unver)} ngưỡng đang ở trạng thái ASSUMED ({', '.join(map(str, unver[:5]))}{'…' if len(unver) > 5 else ''})."
        items.append(_make_item(fid, "codecheck", "Ngưỡng kiểm tra chưa xác nhận chuẩn mực", detail, "warn", "data",
                                [_act_step("decisions", "📥 Xác nhận ngưỡng ở Bước 15")], waivers_map))
    return items, True


def _inspect_coordination(rdir: str, waivers_map: dict) -> tuple:
    tri = _rd(os.path.join(rdir, "build", "clash_triage.json"))
    rep = _rd(os.path.join(rdir, "build", "clash_report.json"))
    if not isinstance(tri, dict) and not isinstance(rep, dict):
        return [], False
    items = []
    cats = (tri or {}).get("categories") or []
    if cats:
        for cat in cats:
            cnt = int(cat.get("count") or 0)
            if cnt <= 0:
                continue
            cid = str(cat.get("id") or "").strip() or "khac"
            verdict = str(cat.get("verdict") or "")
            if verdict == "bo_qua_co_chu_y":
                sev = "info"
            elif verdict in ("loi_bo_tri_kha_nang_cao", "can_ks_ket_cau"):
                sev = "error"
            else:
                sev = "warn"
            fid = f"clash:{cid}"
            ex = (cat.get("examples") or [{}])[0]
            ex_txt = f" Ví dụ: {ex.get('a', '')} ↔ {ex.get('b', '')}" if ex.get("a") and ex.get("b") else ""
            if ex.get("depth_mm") is not None:
                ex_txt += f" (lún {ex['depth_mm']} mm)"
            detail = f"{cnt} va chạm · {cat.get('action') or verdict}.{ex_txt}"
            prompt = f"Xử lý va chạm '{cat.get('label') or cid}' ({cnt} điểm): dời phần tử/đường ống để tránh giao cắt.{ex_txt}"
            owner = "human" if verdict == "can_ks_ket_cau" else "human+ai"
            actions = [_act_ai(prompt[:260]), _act_edit()]
            items.append(_make_item(fid, "coordination", f"{cat.get('label') or cid} ({cnt})", detail, sev, owner, actions, waivers_map,
                                    extra={"verdict": verdict, "count": cnt}))
        return items, True

    # Fallback if clash_triage.json has not been generated yet
    c = (rep or {}).get("counts") or {}
    if int(c.get("hard") or 0) > 0:
        items.append(_make_item("clash:xuyen_dam_cot", "coordination", f"Va chạm cứng 3D ({c.get('hard')})",
                                "Phát hiện va chạm cứng giữa các cấu kiện 3D (chưa có tệp phân loại clash_triage.json).",
                                "error", "human+ai", [_act_ai("Rà soát và dời vị trí các cấu kiện đang va chạm cứng trên mô hình"), _act_edit()], waivers_map))
    if int(c.get("soft") or 0) > 0:
        items.append(_make_item("clash:thiet_bi_gan_be_mat", "coordination", f"Va chạm mềm / gắn bề mặt ({c.get('soft')})",
                                "Thiết bị/phụ kiện tiếp xúc hoặc lồng nhẹ vào bề mặt tường/sàn.",
                                "warn", "human+ai", [_act_edit()], waivers_map))
    return items, True


def _inspect_sun(rdir: str, waivers_map: dict) -> tuple:
    doc = _rd(os.path.join(rdir, "build", "sun_study.json"))
    if not isinstance(doc, dict):
        return [], False
    items = []
    for w in doc.get("west_sun_warnings") or []:
        op = str(w.get("opening") or "").strip()
        if not op:
            continue
        fid = f"sun:west:{op}"
        msg = str(w.get("msg") or f"Cửa {op} nhận nắng chiều {w.get('afternoon_sun_hours_max', '?')} giờ/ngày.")
        prompt = f"Thêm lam chắn nắng đứng hoặc giảm kích thước kính cửa {op} để giảm nắng tây."
        items.append(_make_item(fid, "sun", f"Nắng chiều mạnh tại cửa {op}", msg, "warn", "human+ai",
                                [_act_ai(prompt), _act_edit()], waivers_map))
    return items, True


def _inspect_structure(rdir: str, waivers_map: dict) -> tuple:
    doc = _rd(os.path.join(rdir, "build", "structure_check.json"))
    if not isinstance(doc, dict):
        return [], False
    items = []
    cnt = doc.get("counts") or {}
    st = str(doc.get("status") or "")
    if st == "loi_du_lieu":
        items.append(_make_item("blocking_need_structure_calc", "structure", "Tệp tính kết cấu bị lỗi định dạng",
                                str(doc.get("message") or "Kiểm tra lại tệp structure_results.json/.csv."),
                                "error", "data", [_act_data("structure_calc")], waivers_map))
        return items, True

    if int(cnt.get("model_smaller") or 0) > 0:
        bad = [r.get("member_id") for r in (doc.get("rows") or []) if r.get("result") == "mo_hinh_nho_hon_ban_tinh"][:5]
        s_bad = ", ".join(str(x) for x in bad if x)
        items.append(_make_item("structure:model_smaller", "structure",
                                f"{cnt['model_smaller']} cấu kiện mô hình nhỏ hơn bản tính kỹ sư",
                                f"Cấu kiện tiết diện nhỏ hơn bản tính ({s_bad or 'xem chi tiết'}). Cần tăng tiết diện trong mô hình hoặc nhờ KS kết cấu tính lại.",
                                "error", "human+ai",
                                [_act_ai(f"Tăng tiết diện cấu kiện ({s_bad}) cho khớp bản tính kết cấu"), _act_edit()], waivers_map))
    if int(cnt.get("over_capacity") or 0) > 0:
        bad = [r.get("member_id") for r in (doc.get("rows") or []) if r.get("over_capacity")][:5]
        s_bad = ", ".join(str(x) for x in bad if x)
        items.append(_make_item("structure:over_capacity", "structure",
                                f"{cnt['over_capacity']} cấu kiện vượt hệ số tải cho phép",
                                f"Hệ số sử dụng > ngưỡng cho phép ({s_bad or 'xem báo cáo'}). Cần kỹ sư kết cấu rà soát và điều chỉnh.",
                                "error", "human", [_act_edit(), _act_data("structure_calc")], waivers_map))
    mism = int(cnt.get("type_mismatch") or 0) + int(cnt.get("only_in_engineer") or 0)
    if mism > 0:
        items.append(_make_item("structure:mismatch", "structure",
                                f"{mism} cấu kiện lệch mã/loại giữa mô hình và bản tính",
                                str(doc.get("message") or "Kiểm tra lại mã cấu kiện hoặc đối chiếu bảng structure_calc."),
                                "warn", "human", [_act_edit(), _act_data("structure_calc")], waivers_map))
    if int(doc.get("only_in_model_total") or cnt.get("only_in_model") or 0) > 0 and st in ("co_lech", "khop"):
        n_mod = int(doc.get("only_in_model_total") or cnt.get("only_in_model") or 0)
        items.append(_make_item("structure:only_in_model", "structure",
                                f"{n_mod} cấu kiện mô hình chưa có trong bản tính kỹ sư",
                                "Cập nhật thêm danh sách cấu kiện từ kỹ sư kết cấu hoặc ghi chú phạm vi loại trừ.",
                                "warn", "data", [_act_data("structure_calc")], waivers_map))
    return items, True


def _inspect_requirements(rdir: str, waivers_map: dict) -> tuple:
    doc = _rd(os.path.join(rdir, "reports", "requirement_matrix.json"))
    if not isinstance(doc, dict):
        return [], False
    if doc.get("error"):
        return [_make_item("req:missing_brief", "requirements", "Thiếu đề bài để đối chiếu",
                           str(doc["error"]), "error", "human", [_act_brief()], waivers_map)], True
    items = []
    for i, cf in enumerate(doc.get("conflicts") or [], 1):
        fid = f"req:conflict:{i}"
        rows_txt = ", ".join(str(r) for r in (cf.get("rows") or []))
        items.append(_make_item(fid, "requirements", f"Xung đột yêu cầu ({rows_txt})",
                                str(cf.get("why") or "Hai yêu cầu trong đề bài mâu thuẫn nhau."),
                                "error", "human", [_act_brief(), _act_edit()], waivers_map))

    for row in doc.get("rows") or []:
        st = str(row.get("status") or "")
        if st == "met":
            continue
        rid = str(row.get("id") or "").strip()
        if not rid:
            continue
        fid = f"req:{rid}"
        req_txt = str(row.get("requirement") or rid)
        ev = str(row.get("evidence") or "")
        if st == "not_met":
            sev = "error"
            owner = "human+ai"
            actions = [_act_ai(f"Chỉnh thiết kế để đáp ứng yêu cầu {rid}: {req_txt}"[:260]), _act_edit(), _act_brief()]
        else:
            sev = "warn"
            owner = "human"
            actions = [_act_edit(), _act_brief()]
        items.append(_make_item(fid, "requirements", f"[{st}] {rid}: {req_txt}", ev or str(row.get("quote") or ""), sev, owner, actions, waivers_map))

    assumed = doc.get("site_assumed") or []
    if assumed:
        labels = ", ".join(str(a.get("label") or "") for a in assumed[:4])
        items.append(_make_item("req:site_assumed", "requirements",
                                f"{len(assumed)} dữ kiện khu đất đang giả định tạm",
                                f"Đề bài chưa nêu rõ: {labels}. Xác nhận tại Bước 1 hoặc Bước 2.",
                                "warn", "data", [_act_brief(), _act_step("site", "📐 Mở Bước 2 (Khu đất)")], waivers_map))
    return items, True


def _inspect_decisions(pd: str, rev: str, waivers_map: dict, stale_map: dict) -> tuple:
    from . import flow_pro as FP
    try:
        dec = FP.build_decisions(pd, rev)
    except Exception:
        return [], False
    items = []
    for role, r in (dec.get("roles") or {}).items():
        if not r.get("signed") or not r.get("license_id"):
            fid = f"signer_{role}"
            label = DN.SIGNER_LABELS.get(role, role)
            items.append(_make_item(fid, "decisions", f"Chưa đủ chữ ký & chứng chỉ vai {label}",
                                    "Phải điền họ tên và số chứng chỉ hành nghề ở mục 'Dữ liệu cần cung cấp' trước khi phát hành.",
                                    "error", "human", [_act_data("signers", "✍ Ký & điền chứng chỉ")], waivers_map))
    chk = _rd(os.path.join(_rdir(pd, rev), "build", "codecheck.json"))
    if not chk:
        items.append(_make_item("decisions:missing_codecheck", "decisions", "Chưa có kết quả Rà soát quy chuẩn",
                                "Chạy Bước 5 (Rà soát quy chuẩn) trước khi tổng hợp quyết định phát hành.",
                                "error", "human", [_act_step("codecheck", "⚖ Mở Bước 5 (Quy chuẩn)")], waivers_map))
    elif chk.get("gates_passed") != chk.get("gates_total"):
        failed = [str(x.get("gate")) for x in (chk.get("rows") or []) if not x.get("ok")]
        for g in failed:
            if g in _HARD_GATES or g.startswith("planning_"):
                fid = f"codecheck:{g}"
            else:
                fid = f"decisions:gate:{g}"
            items.append(_make_item(fid, "decisions", f"Cổng quy chuẩn chưa đạt: {g}",
                                    "Quay lại Bước 5 (Quy chuẩn) hoặc Bước 4 (Chỉnh sửa) để xử lý cổng này.",
                                    "error", "human+ai", [_act_step("codecheck", "⚖ Xem ở Bước 5"), _act_edit()], waivers_map))
    for wid, sw in stale_map.items():
        items.append(_make_item(f"decisions:stale:{wid}", "decisions",
                                f"Ghi chú bỏ qua '{sw.get('title') or wid}' đã CŨ (spec vừa thay đổi)",
                                f"Ghi chú bởi {sw.get('by')} lúc {sw.get('at')} cho bản {sw.get('spec_sha256')}. Hãy kiểm tra lại bước {sw.get('step')} rồi xác nhận mới hoặc gỡ ghi chú.",
                                "error", "human", [_act_step(str(sw.get("step") or "codecheck"), "🔎 Xem bước liên quan")], waivers_map))
    return items, True


def _inspect_open_data_needs(pd: str, rev: str, step_id: str, existing_ids: set, waivers_map: dict) -> list:
    items = []
    for n in DN.for_step(DN.needs(pd, rev), step_id):
        if n.get("status") == "du":
            continue
        nid = str(n.get("id") or "")
        fid = f"blocking_need_{nid}" if n.get("blocking") else f"need_{nid}"
        # Signers on decisions are already emitted clearly with signer_<role> or kept synced cleanly
        if step_id == "decisions" and nid == "signers" and any(x.startswith("signer_") for x in existing_ids):
            continue
        if fid in existing_ids:
            continue
        sev = "error" if n.get("blocking") else "warn"
        detail = f"{n.get('why_vi') or ''} Cách nạp: {n.get('how_vi') or ''}".strip()
        items.append(_make_item(fid, step_id, f"Thiếu dữ liệu: {n.get('title_vi') or nid}", detail, sev, "data",
                                [_act_data(nid)], waivers_map))
    return items


def inspect_step_findings(pd: str, rev: str, step_id: str) -> dict:
    """Return structured, actionable findings + waiver state for a given step in revision `rev`."""
    sid = str(step_id or "").strip()
    if sid not in CHECK_STEPS:
        return {"step": sid, "supported": False, "spec_sha256": _current_spec_sha(pd, rev), "findings": [],
                "counts": {"total": 0, "blockers": 0, "waived": 0, "open": 0, "stale": 0}}

    rdir = _rdir(pd, rev)
    w_state = active_and_stale_waivers(pd, rev)
    waivers_map = w_state["all"]

    has_report = False
    items = []
    if sid == "codecheck":
        items, has_report = _inspect_codecheck(rdir, waivers_map)
    elif sid == "coordination":
        items, has_report = _inspect_coordination(rdir, waivers_map)
    elif sid == "sun":
        items, has_report = _inspect_sun(rdir, waivers_map)
    elif sid == "structure":
        items, has_report = _inspect_structure(rdir, waivers_map)
    elif sid == "requirements":
        items, has_report = _inspect_requirements(rdir, waivers_map)
    elif sid == "decisions":
        items, has_report = _inspect_decisions(pd, rev, waivers_map, w_state["stale"])

    existing_ids = {x["id"] for x in items}
    items.extend(_inspect_open_data_needs(pd, rev, sid, existing_ids, waivers_map))

    # Deduplicate while preserving order
    seen, deduped = set(), []
    for it in items:
        if it["id"] not in seen:
            seen.add(it["id"])
            deduped.append(it)

    blockers = sum(1 for x in deduped if not x["can_waive"] and not x.get("waiver"))
    waived = sum(1 for x in deduped if x.get("waiver") and not x["waiver"].get("stale"))
    stale_cnt = sum(1 for x in deduped if x.get("waiver") and x["waiver"].get("stale"))
    open_cnt = sum(1 for x in deduped if not x.get("waiver") or x["waiver"].get("stale"))
    return {
        "step": sid,
        "rev": rev,
        "supported": True,
        "has_report": has_report,
        "spec_sha256": w_state["spec_sha256"],
        "findings": deduped,
        "counts": {
            "total": len(deduped),
            "blockers": blockers,
            "waived": waived,
            "stale": stale_cnt,
            "open": open_cnt,
        },
    }
