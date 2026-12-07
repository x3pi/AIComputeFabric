"""Interactive Design Choice Protocol & Natural-Language Option Extractor (`v0.24.0`).

Enables click-to-select interactive choice cards across ALL `CadFabric` workflows:
  1. Explicit ````choices ... ```` JSON blocks emitted by Advisor / Worker / Planner LLMs or deterministic engines.
  2. Automatic fallback parser extracting `Phương án 1/2/3`, `Lựa chọn A/B/C`, `Option 1/2/3`, or `Gói ...`
     lists from plain Markdown answers whenever the agent proposes alternatives or asks the user to choose.
"""
import json
import re


CHOICE_PROMPT_INSTRUCTION = (
    "\n\n[GIAO THỨC LỰA CHỌN TƯƠNG TÁC CADFABRIC]: Khi bạn đề xuất từ 2 phương án thiết kế, "
    "cấu hình vật liệu, cơ cấu truyền động, bố cục mặt bằng hoặc cần người dùng chốt thông số còn thiếu, "
    "ngoài phần giải thích Markdown ngắn gọn, hãy đính kèm một khối JSON ở cuối câu trả lời theo đúng định dạng sau "
    "để giao diện CadFabric hiển thị thẻ bấm chọn trực tiếp cho người dùng:\n"
    "```choices\n"
    '{"title":"Chọn phương án thiết kế","questions":[{"id":"q1","question":"Câu hỏi ngắn gọn?","multi":false,'
    '"options":[{"label":"Phương án A (Khuyên dùng)","desc":"Tóm tắt ưu điểm / thông số chính","prompt":"Tôi chọn Phương án A: ..."},'
    '{"label":"Phương án B","desc":"Tóm tắt ưu điểm / thông số chính","prompt":"Tôi chọn Phương án B: ..."}]}]}\n'
    "```\n"
    "Chỉ thêm khối ```choices khi thực sự có các lựa chọn để người dùng quyết định; không thêm cho câu trả lời tra cứu thông thường."
)

_FENCE_RE = re.compile(r"```(?:choices|cadfabric-choices)\s*\n(.*?)\n```", re.DOTALL | re.IGNORECASE)

# Matches explicit option headings/bullets in Vietnamese & English:
# e.g. "- **Phương án 1 (Nhôm 6061):** Mô tả...", "1. **Option A — ...**: ...", "### Phương án B: ..."
_OPT_LINE_RE = re.compile(
    r"^(?:[-*•]\s+|\d+[.)]\s+|#{2,4}\s+)?"
    r"\*{0,2}((?:Phương\s*án|Lựa\s*chọn|Giải\s*pháp|Hướng|Gói|Option|Approach|Variant|Plan)\s*"
    r"(?:[A-D1-6]|Tiết\s*kiệm|Tiêu\s*chuẩn|Cao\s*cấp)"
    r"(?:\s*[—–\-:()]\s*[^*:\n]{1,65})?)\*{0,2}"
    r"(?:\s*[:—–\-]\s*(.+))?$",
    re.IGNORECASE,
)

_ASK_CUE_RE = re.compile(
    r"(bạn\s+(?:muốn\s+)?chọn|vui\s+lòng\s+chọn|hãy\s+chọn|phương\s+án\s+nào|lựa\s+chọn\s+nào|"
    r"đề\s+xuất\s+\d+\s+(?:phương\s+án|lựa\s+chọn|hướng)|which\s+option|choose\s+one|select\s+an\s+option)",
    re.IGNORECASE,
)


def _normalize_question_group(q: dict, idx: int) -> dict | None:
    if not isinstance(q, dict):
        return None
    raw_opts = q.get("options")
    if not isinstance(raw_opts, list) or len(raw_opts) < 2:
        return None
    opts = []
    for o_idx, item in enumerate(raw_opts[:8]):
        if isinstance(item, str):
            lbl = item.strip()
            if not lbl:
                continue
            opts.append({
                "id": f"opt_{idx}_{o_idx}",
                "label": lbl[:110],
                "desc": "",
                "prompt": f"Tôi chọn: {lbl}",
                "recommended": "(khuyên dùng)" in lbl.lower() or "(recommended)" in lbl.lower(),
            })
        elif isinstance(item, dict):
            lbl = str(item.get("label") or item.get("title") or "").strip()
            if not lbl:
                continue
            desc = str(item.get("desc") or item.get("description") or item.get("summary") or "").strip()
            prm = str(item.get("prompt") or item.get("value") or f"Tôi chọn {lbl}" + (f" ({desc})" if desc else "")).strip()
            cleaned_opt = {
                "id": str(item.get("id") or f"opt_{idx}_{o_idx}")[:40],
                "label": lbl[:110],
                "desc": desc[:220],
                "prompt": prm[:500],
                "recommended": bool(item.get("recommended")) or "(khuyên dùng)" in lbl.lower() or "(recommended)" in lbl.lower(),
            }
            if isinstance(item.get("action"), dict):
                cleaned_opt["action"] = item["action"]
            opts.append(cleaned_opt)
    if len(opts) < 2:
        return None
    return {
        "id": str(q.get("id") or f"q_{idx}")[:40],
        "question": str(q.get("question") or q.get("title") or "Chọn phương án phù hợp:")[:180],
        "multi": bool(q.get("multi") or q.get("is_multi_select")),
        "options": opts,
    }


def extract_choices_and_clean_text(markdown_text: str) -> tuple[str, dict | None]:
    """Extract structured ````choices` JSON block (stripping the raw JSON fence from visible text)
    OR auto-detect natural-language `Phương án 1/2/3` options when no fence is present.
    Returns `(cleaned_markdown, choices_payload_or_None)`.
    """
    txt = str(markdown_text or "")
    if not txt.strip():
        return txt, None

    # 1. Check explicit ```choices ... ``` fenced JSON block(s)
    matches = list(_FENCE_RE.finditer(txt))
    if matches:
        questions = []
        title = "Chọn phương án thiết kế"
        for m in matches:
            raw_json = m.group(1).strip()
            try:
                parsed = json.loads(raw_json)
            except ValueError:
                continue
            if isinstance(parsed, dict):
                if parsed.get("title"):
                    title = str(parsed["title"])[:120]
                q_list = parsed.get("questions")
                if isinstance(q_list, list):
                    for q in q_list:
                        nq = _normalize_question_group(q, len(questions) + 1)
                        if nq:
                            questions.append(nq)
                elif isinstance(parsed.get("options"), list):
                    nq = _normalize_question_group(parsed, len(questions) + 1)
                    if nq:
                        questions.append(nq)
        if questions:
            cleaned = _FENCE_RE.sub("", txt).rstrip()
            return cleaned, {"title": title, "questions": questions[:4]}

    # 2. Deterministic fallback: scan Markdown lines for `Phương án 1/2/3` / `Option A/B/C`
    found_opts = []
    seen_labels = set()
    for raw_ln in txt.splitlines():
        ln = raw_ln.strip()
        if not ln or len(ln) > 320:
            continue
        m = _OPT_LINE_RE.match(ln)
        if m:
            lbl = re.sub(r"\s+", " ", m.group(1).strip(" :—–-*"))
            desc = re.sub(r"\*+", "", (m.group(2) or "").strip())
            key = lbl.lower()
            if key not in seen_labels:
                seen_labels.add(key)
                found_opts.append({
                    "id": f"auto_{len(found_opts)+1}",
                    "label": lbl[:110],
                    "desc": desc[:200],
                    "prompt": f"Chốt theo {lbl}" + (f": {desc[:140]}" if desc else ""),
                    "recommended": "(khuyên dùng)" in ln.lower() or "tối ưu" in ln.lower() or "khuyến nghị" in ln.lower(),
                })

    if len(found_opts) >= 2 and (_ASK_CUE_RE.search(txt) or len(found_opts) <= 5):
        return txt, {
            "title": "Các phương án đề xuất — Bấm để chọn nhanh",
            "questions": [
                {
                    "id": "auto_q1",
                    "question": "Chọn phương án bạn muốn triển khai (hoặc kết hợp chỉnh sửa):",
                    "multi": False,
                    "options": found_opts[:6],
                }
            ],
        }

    return txt, None


def build_arch_post_build_choices(
    rev: str,
    est_summary: dict,
    tiers: list = None,
    *,
    spec: dict = None,
    has_renders: bool = False,
    adaptation_review: dict = None,
) -> dict:
    """State-aware, non-repeating interactive next-step choices emitted after every `cadfabric arch` build.
    Dynamically surfaces case-tailored modular subsystem additions & adaptations from `adaptation_review.json`.
    """
    questions = []
    chosen_tier = str((spec or {}).get("material_tier") or "").strip().lower()

    # 0. Dynamic Adaptive Recommendations (from Phase 4.5 `arch-evaluate`)
    sub_gaps = list((adaptation_review or {}).get("subsystem_gaps") or [])
    if sub_gaps:
        sub_opts = []
        mand_ids = [g["subsystem_id"] for g in sub_gaps if g.get("priority") == "MANDATORY_CODE"]
        if len(mand_ids) >= 2:
            tot_m = sum(int(g.get("est_delta_vnd") or 0) for g in sub_gaps if g.get("priority") == "MANDATORY_CODE")
            sub_opts.append({
                "id": "sub_all_mandatory",
                "label": f"🔴 Bổ sung trọn bộ {len(mand_ids)} hạng mục Bắt buộc/Quy chuẩn (~+{tot_m/1e6:.1f} triệu VND)",
                "desc": "Kích hoạt đồng thời toàn bộ hệ an toàn/vận hành trọng yếu cho loại hình công trình này, cập nhật 3D, IFC4 & BOQ",
                "prompt": "Bổ sung hệ thống kỹ thuật: " + ", ".join(mand_ids),
                "recommended": True,
            })
        for g in sub_gaps[:6]:
            dv = int(g.get("est_delta_vnd") or 0)
            dv_lbl = f"+{dv/1e6:.1f}tr" if dv >= 1_000_000 else f"+{dv:,}đ"
            badge = "🔴 " if g.get("priority") == "MANDATORY_CODE" else "🟡 "
            sub_opts.append({
                "id": f"sub_{g['subsystem_id']}",
                "label": f"{badge}{g['name_vi'][:74]} (~{dv_lbl})",
                "desc": str(g.get("reason_vi") or "")[:190],
                "prompt": f"Bổ sung hệ thống kỹ thuật: {g['subsystem_id']}",
                "recommended": (len(mand_ids) < 2 and g.get("priority") == "MANDATORY_CODE"),
            })
        if sub_opts:
            questions.append({
                "id": "arch_subsystems",
                "question": f"Đề xuất bổ sung hệ thống kỹ thuật riêng cho công trình này (chọn 1 hoặc nhiều):",
                "multi": True,
                "options": sub_opts,
            })

    # Only offer material-tier selection BEFORE the user has explicitly locked a tier
    ist_cur = (spec or {}).get("interior_studio") if isinstance((spec or {}).get("interior_studio"), dict) else {}
    cur_style = str(ist_cur.get("style_id") or "") if ist_cur.get("enabled") else ""
    style_cards = [
        (
            "japandi_zen_resort",
            "✨ Interior Studio: Japandi Zen Nghỉ dưỡng & An toàn Người cao tuổi",
            "Gỗ sồi ấm bo góc R35mm, trần giật cấp hắt LED 2700K dịu mắt, vách đá/lam gỗ, tủ cánh kính, đảo bếp & án gian thờ + Render 4 phòng",
        ),
        (
            "indochine_contemporary",
            "✨ Interior Studio: Đông Dương Đương đại (Indochine Heritage)",
            "Gỗ óc chó trầm, mây đan thủ công, điểm nhấn xanh ngọc & đồng xước sang trọng, đồng bộ BIM/CNC/BOQ + Render đa phòng",
        ),
        (
            "modern_luxury",
            "✨ Interior Studio: Modern Luxury (Đá Vân Mây & Kính Trà Anodized)",
            "Vách đá vân mây đối xứng hắt sáng, tủ áo kịch trần cánh kính LED, đảo bếp đá thác đổ & da Cognac cao cấp",
        ),
    ]
    ist_opts = [
        {
            "id": f"ist_{sid_c}",
            "label": lbl_c,
            "desc": dsc_c,
            "prompt": f"Kích hoạt Interior Studio phong cách {sid_c} cho toàn bộ các phòng và render bộ ảnh nội thất đa phòng",
            "recommended": (not cur_style and sid_c == "japandi_zen_resort"),
        }
        for sid_c, lbl_c, dsc_c in style_cards
        if sid_c != cur_style
    ]
    if ist_opts and spec is not None and (adaptation_review is not None or isinstance(spec.get("interior_studio"), dict)):
        questions.append({
            "id": "arch_interior_studio",
            "question": (
                f"Đổi ngôn ngữ thiết kế Interior Studio (hiện tại: {ist_cur.get('style_name_vi', cur_style)}):"
                if cur_style else
                "✨ Kích hoạt Thiết kế Sáng tạo Nội thất Đỉnh cao (Interior Studio 5 tầng — Trần hắt LED, Vách ốp, Tủ CNC & Camera đa phòng):"
            ),
            "multi": False,
            "options": ist_opts,
        })

    if not chosen_tier and tiers and len(tiers) >= 2:
        t_opts = []
        for t in tiers:
            # When spec is provided (rev1 baseline is already 'standard'), only offer actual upgrades/savings so clicking is never a no-op
            if spec is not None and t["tier"] == "standard":
                continue
            vnd_b = t["known_subtotal_vnd"] / 1e9
            delta = t["delta_vs_standard_vnd"]
            d_str = "Cơ sở hiện tại" if delta == 0 else f"{delta:+,} VND so với Tiêu chuẩn"
            t_opts.append({
                "id": f"tier_{t['tier']}",
                "label": t["label"].split("(")[0].strip() + f" (~{vnd_b:.2f} tỷ VND)",
                "desc": f"{d_str} · Bảo hành {t['warranty_months']} tháng · {t['note'][:95]}",
                "prompt": f"Áp dụng gói vật tư hoàn thiện {t['tier']} ({t['label'].split('(')[0].strip()}) cho công trình và tính lại dự toán.",
                "recommended": t["tier"] == ("standard" if spec is None else "premium"),
            })
        if t_opts:
            questions.append({
                "id": "arch_tier",
                "question": "1. Đổi gói cấp độ vật tư & thiết bị hoàn thiện (giữ nguyên kết cấu chịu lực):",
                "multi": False,
                "options": t_opts,
            })

    next_opts = []
    if not has_renders:
        next_opts.append({
            "id": "act_render",
            "label": "🎨 Render Phối cảnh 3D Studio (Cycles GPU + AgX)",
            "desc": "Kết xuất bộ ảnh mặt tiền, mặt cắt 3D Dollhouse & nội thất kèm file .glb đầy đủ",
            "prompt": "Kết xuất bộ ảnh phối cảnh 3D Cycles AgX cho phương án hiện tại",
            "action": {"kind": "arch_render", "rev": rev},
            "recommended": True,
        })
    elif adaptation_review is not None:
        next_opts.append({
            "id": "act_archviz_pbr",
            "label": "🎬 Diễn họa ArchViz Chuyên nghiệp (PBR thật + Blue Hour + Panorama 360° + Video MP4)",
            "desc": "Nhúng vật liệu PBR CC0 vào GLB, thay cây 3D lá thật, mặt nước Hồ Koi, cảnh chập tối lên đèn Blue Hour, bảng so sánh Trước/Sau & kiểm định G01-G10 (0 đổi BOQ)",
            "prompt": "Kích hoạt diễn họa ArchViz Studio PBR chuyên nghiệp (Blue Hour, Panorama 360 và Video dạo cảnh)",
            "recommended": True,
        })

    if not (spec or {}).get("mirrored_lot"):
        next_opts.append({
            "id": "act_mirror",
            "label": "↔ Lật đối xứng mặt bằng khu đất (Mirror Lot)",
            "desc": "Đảo vế cầu thang, giếng trời & trục kỹ thuật Điện-Nước sang phía đối diện để hợp hướng nắng/phong thủy",
            "prompt": "Lật đối xứng mặt bằng khu đất sang bên đối diện và kiểm tra lại 6 cổng",
        })

    f1_h = next((int(s.get("height_mm", 3900)) for s in ((spec or {}).get("storeys") or []) if s.get("id") == "F1"), 3900)
    if f1_h < 4200:
        next_opts.append({
            "id": "act_raise_f1",
            "label": "↕ Nâng chiều cao thông thủy Tầng 1 lên 4.2m",
            "desc": "Tự động tính lại bậc cầu thang Cung Sinh (4n+1), cao độ các tầng trên, ống đứng MEP & chênh lệch BOQ",
            "prompt": "Nâng chiều cao tầng 1 lên 4200mm để không gian sảnh thoáng rộng hơn",
        })

    for c_idx, ca in enumerate((adaptation_review or {}).get("creative_adaptations") or []):
        if c_idx >= 2:
            break
        if isinstance(ca, dict) and ca.get("title"):
            next_opts.append({
                "id": f"act_adapt_{c_idx+1}",
                "label": f"💡 {str(ca['title'])[:90]}",
                "desc": str(ca.get("rationale") or "")[:190],
                "prompt": str(ca.get("suggested_prompt") or f"/chat Tư vấn phương án: {ca['title']}"),
            })

    missing_gates = int((est_summary or {}).get("missing_gates_count") or 0)
    if missing_gates > 0 and spec is not None:
        next_opts.append({
            "id": "act_null_checklist",
            "label": f"📋 Xem danh mục kỹ thuật cần ký duyệt để đóng {missing_gates} cổng NULL",
            "desc": "Giải thích chi tiết hồ sơ khảo sát địa chất & bảng thống kê cốt thép (BBS) cần kỹ sư kết cấu ký trước khi chốt giá trọn gói",
            "prompt": "/chat Liệt kê chi tiết các hạng mục đang giữ trạng thái NULL trong dự toán hiện tại và hồ sơ kỹ thuật cần kỹ sư kết cấu/địa chất ký duyệt.",
        })

    if next_opts:
        step_num = len(questions) + 1
        q_title = (
            f"{step_num}. Hoặc chọn bước triển khai kỹ thuật tiếp theo:"
            if questions
            else "Chọn bước triển khai kỹ thuật tiếp theo (hoặc gõ yêu cầu chỉnh sửa bất kỳ vào ô chat):"
        )
        questions.append({
            "id": "arch_next",
            "question": q_title,
            "multi": False,
            "options": next_opts,
        })

    if not questions:
        return None

    tier_badge = {"economy": "Gói Tiết Kiệm", "standard": "Gói Tiêu Chuẩn", "premium": "Gói Cao Cấp"}.get(chosen_tier, "")
    hdr = f"Đã chốt {tier_badge} ({rev}) — Bước tiếp theo" if tier_badge else f"Tùy chọn thiết kế & triển khai tiếp theo ({rev})"
    return {"title": hdr, "exclusive_groups": True, "questions": questions}


def build_mech_plan_choices(submitted_plan: dict) -> dict:
    """Build interactive click-to-select cards for a proposed mechanical edit/design plan (`mech_agent` `submit_plan`)."""
    questions = []
    decisions = [str(d).strip() for d in (submitted_plan or {}).get("decisions") or [] if str(d).strip()]
    for idx, dec in enumerate(decisions[:3], start=1):
        # Try splitting explicit "A hay B" / "A hoặc B" alternatives inside the decision question
        body = dec.split(":", 1)[1].strip() if ":" in dec else dec
        body_clean = body.rstrip("?.! ")
        parts = [p.strip(" -•*") for p in re.split(r"\s+(?:hay\s+là|hay|hoặc|vs\.?)\s+", body_clean, flags=re.IGNORECASE) if p.strip()]
        opts = []
        if 2 <= len(parts) <= 5 and all(len(p) <= 90 for p in parts):
            for pi, ptxt in enumerate(parts):
                opts.append({
                    "id": f"mdec_{idx}_{pi}",
                    "label": ptxt,
                    "desc": f"Áp dụng cho mục quyết định #{idx}",
                    "prompt": f"Quyết định #{idx} ({dec[:60]}): Chọn '{ptxt}'",
                    "recommended": pi == 0,
                })
        else:
            opts = [
                {
                    "id": f"mdec_{idx}_rec",
                    "label": "Theo phương án kỹ thuật tối ưu của cố vấn (Khuyên dùng)",
                    "desc": dec[:160],
                    "prompt": f"Về mục '{dec[:80]}': đồng ý chọn phương án kỹ thuật tối ưu do cố vấn đề xuất.",
                    "recommended": True,
                },
                {
                    "id": f"mdec_{idx}_safe",
                    "label": "Ưu tiên hệ số an toàn bền & dễ gia công CNC nhất",
                    "desc": "Tăng chiều dày / chọn vật liệu tiêu chuẩn sẵn có, dễ lắp ghép",
                    "prompt": f"Về mục '{dec[:80]}': ưu tiên phương án có hệ số an toàn bền và dễ gia công CNC nhất.",
                },
            ]
        questions.append({
            "id": f"mech_dec_{idx}",
            "question": f"{idx}. {dec[:170]}",
            "multi": False,
            "options": opts,
        })

    questions.append({
        "id": "mech_plan_act",
        "question": "Xác nhận thực thi kế hoạch cơ khí:",
        "multi": False,
        "options": [
            {
                "id": "mp_approve",
                "label": "✅ Duyệt kế hoạch & Thực hiện dựng mô hình 3D ngay",
                "desc": "Chạy Qwen + cố vấn sửa code build123d và tự động đo kiểm lại toàn bộ tiêu chí",
                "prompt": "duyệt",
                "recommended": True,
            },
            {
                "id": "mp_cancel",
                "label": "🗑 Huỷ kế hoạch đang chờ (giữ nguyên tệp hiện tại)",
                "desc": "Bỏ bản kế hoạch nháp này mà không thay đổi bất kỳ tệp thiết kế nào",
                "prompt": "huỷ kế hoạch",
            },
        ],
    })
    return {"title": "Phê duyệt & Chọn thông số Kế hoạch Cơ khí", "questions": questions}


def build_scene_post_build_choices(has_print_report: bool = False) -> dict:
    """Interactive follow-up options after a Blender 3D scene build completes."""
    return {
        "title": "Tùy chọn tiếp theo cho Cảnh 3D",
        "questions": [
            {
                "id": "scene_next",
                "question": "Chọn thao tác tiếp theo với mô hình 3D vừa dựng:",
                "multi": False,
                "options": [
                    {
                        "id": "sc_vid",
                        "label": "🎬 Xuất Video 3D chuyển động (.mp4)",
                        "desc": "Kết xuất video quay quanh mô hình / hoạt cảnh khớp trực tiếp từ Blender",
                        "prompt": "Xuất video MP4 cho cảnh 3D này",
                        "action": {"kind": "scene_video"},
                        "recommended": True,
                    },
                    {
                        "id": "sc_fork",
                        "label": "📌 Chốt giữ bản này & Tạo nhánh mới để tinh chỉnh tiếp",
                        "desc": "Khóa an toàn phiên bản hiện tại (v1) và mở nhánh v2 để thử nghiệm biến thể khác",
                        "prompt": "Chốt phiên bản hiện tại và tạo nhánh mới",
                        "action": {"kind": "fork_version"},
                    },
                    {
                        "id": "sc_detail",
                        "label": "✨ Tăng mức độ chi tiết hình học & vật liệu PBR",
                        "desc": "Bổ sung vát mép (chamfer/fillet), gân tăng cứng và chi tiết bề mặt tinh xảo hơn",
                        "prompt": "Tăng mức độ chi tiết hình học (bo cạnh, gân, ốc vít/khớp nối) và hoàn thiện vật liệu PBR sắc nét hơn.",
                    },
                ],
            }
        ],
    }


def build_mech_blocked_choices(done_count: int, blocked_prompt: str) -> dict:
    """Interactive click-to-select choices when a mechanical project already has built parts and needs user disambiguation."""
    bp = str(blocked_prompt or "").strip()
    short_bp = (bp[:90] + "…") if len(bp) > 90 else bp
    return {
        "title": f"Dự án đã có {done_count} chi tiết dựng xong — Chọn hướng xử lý",
        "questions": [
            {
                "id": "mech_disambig",
                "question": "Bạn muốn xử lý yêu cầu vừa gửi theo cách nào?",
                "multi": False,
                "options": [
                    {
                        "id": "mb_new_unit",
                        "label": "➕ Tạo nhánh thiết kế mới riêng biệt (Khuyên dùng nếu là sản phẩm khác)",
                        "desc": f"Giữ nguyên {done_count} chi tiết cũ và dựng yêu cầu mới trong thư mục riêng",
                        "prompt": f"/new {bp}",
                        "action": {"kind": "new_design_unit", "prompt": bp},
                        "recommended": True,
                    },
                    {
                        "id": "mb_revise",
                        "label": "🔧 Cập nhật / Cải tiến cụm thiết kế hiện tại theo yêu cầu này",
                        "desc": f"Smart-Diff giữ chi tiết không đổi, chỉ tính toán & dựng lại phần liên quan: {short_bp}",
                        "prompt": f"/revise {bp}",
                    },
                    {
                        "id": "mb_cont",
                        "label": "▶ Tiếp tục dựng nốt các chi tiết còn dở của kế hoạch hiện tại",
                        "desc": "Tiếp tục từ checkpoint trên ổ đĩa mà không xóa chi tiết đã dựng",
                        "prompt": "tiếp tục",
                    },
                    {
                        "id": "mb_replan",
                        "label": "🔄 Lập lại kế hoạch từ đầu theo spec.md",
                        "desc": "Xóa các chi tiết đã dựng và lập kế hoạch mới hoàn toàn",
                        "prompt": "lập lại kế hoạch",
                    },
                ],
            }
        ],
    }


def build_mech_post_build_choices(tasks: list = None, has_mp4: bool = False, failed_checks: int = 0) -> dict:
    """Interactive follow-up choices after a mechanical build123d STEP assembly finishes."""
    opts = []
    if failed_checks > 0:
        opts.append({
            "id": "mpb_fix",
            "label": f"🔧 Rà soát & Sửa {failed_checks} tiêu chí kiểm tra chưa đạt (Khuyên dùng)",
            "desc": "Tự động đo kiểm lại hình học STEP và sửa các chi tiết chưa khớp dung sai/kích thước",
            "prompt": "rà soát và hoàn thiện",
            "recommended": True,
        })
    opts.append({
        "id": "mpb_vid",
        "label": "🎬 Xuất Video hoạt hình lắp ráp 3D Blender (.mp4)",
        "desc": "Render chuyển động lắp ghép / mặt cắt cụm cơ khí trực tiếp từ STEP/STL",
        "prompt": "xuất video",
        "recommended": failed_checks == 0 and not has_mp4,
    })
    opts.append({
        "id": "mpb_fork",
        "label": "📌 Chốt giữ phiên bản này & Tạo nhánh mới để thử biến thể khác",
        "desc": "Khóa an toàn tệp STEP hiện tại và nhân bản sang nhánh mới",
        "prompt": "Chốt phiên bản hiện tại và tạo nhánh mới",
        "action": {"kind": "fork_version"},
    })
    opts.append({
        "id": "mpb_opt",
        "label": "📐 Cải tiến kết cấu / Tối ưu khối lượng & kiểm bền lại",
        "desc": "Cập nhật thông số vật liệu, tăng cứng vững hoặc giảm khối lượng bằng Smart-Diff",
        "prompt": "/revise Tối ưu hóa kết cấu, kiểm bền lại các chi tiết chịu lực chính và chỉ dựng lại phần thay đổi.",
    })
    return {
        "title": "Tùy chọn tiếp theo cho Cụm Cơ khí 3D",
        "questions": [
            {
                "id": "mech_post",
                "question": "Chọn thao tác tiếp theo với mô hình STEP vừa dựng:",
                "multi": False,
                "options": opts,
            }
        ],
    }

