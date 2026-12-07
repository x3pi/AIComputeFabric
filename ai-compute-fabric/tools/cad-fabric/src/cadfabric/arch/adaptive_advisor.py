"""Adaptive Research & Case-Evaluation Agent (`Phase 0.5: arch-research` & `Phase 4.5: arch-evaluate`).

Runs alongside the deterministic OpenBIM spine so every architectural project — regardless of typology
(townhouse, F&B restaurant, detached villa, mini-hotel, office, clinic, kindergarten, light industrial, mixed-use) —
receives:
  1. Pre-Design Adaptive Research (`adaptive_brief.json`): classifies typology, checks applicable VN codes
     (QCVN 06:2022 SĐ 1:2023, TCVN 3890:2023, TCVN 5687:2024, TCVN 9206:2012, TCVN 9385:2012, TCVN 4513),
     selects mandatory vs recommended subsystems, and emits tailored planning guidance.
  2. Post-Build Case Critique (`adaptation_review.json`): scans the compiled DesignSpec, check_report, and BOQ
     to identify concrete gaps, compute exact incremental VND deltas, and synthesize bespoke case-specific
     adaptation proposals that surface as 1-click choices in `choices.py`.
"""
import json
import os
import re
from .subsystems import (
    SUBSYSTEM_CATALOG,
    enabled_subsystem_ids,
    estimate_subsystem_delta_vnd,
    get_subsystem_meta,
)
from .typology_registry import list_typology_summaries, load_all_typologies, resolve_typology


ARCH_RESEARCH_SYSTEM = """You are the Lead Architectural Research & Code-Adaptation Advisor for `cadfabric arch`.
Before generating a building's 3D BIM model, analyze the user's brief and output ONLY a single valid JSON object (no prose outside JSON):
{
  "typology_id": "one of the provided typology IDs",
  "mixed_use": false,
  "storey_typologies": {},
  "applicable_codes_vn": ["QCVN 06:2022/BXD SĐ 1:2023 ...", "TCVN ..."],
  "mandatory_subsystems": ["subsystem_id_1", "..."],
  "recommended_subsystems": ["subsystem_id_2", "..."],
  "case_specific_adaptations": [
    "3 to 5 concise Vietnamese engineering/architectural adaptations tailored specifically to THIS building's real operation, climate, safety, and site."
  ],
  "planning_guidance": "2 to 3 concise sentences in Vietnamese guiding layout zoning, circulation, facade, and MEP priorities for the planner."
}

Rules:
- ONLY use `typology_id` from the provided `available_typologies` list.
- ONLY use subsystem IDs from the provided `available_subsystems` list.
- Always include `"power_lighting_core"` and `"plumbing_drain_core"` in `mandatory_subsystems`.
- Put life-safety / code-critical subsystems for this typology (e.g. `fire_alarm_exit` for F&B/hotel/office/clinic/kindergarten, `hvac_exhaust` + `grease_trap_booster` for F&B kitchens, `lightning_earthing` for detached villas/industrial, `backup_ats_ups` for clinics) into `mandatory_subsystems`.
- Put valuable optional upgrades into `recommended_subsystems` so the owner can choose them after seeing the baseline cost.
- Be concrete and specific to THIS user's building — never generic boilerplate.
"""


ARCH_EVALUATE_SYSTEM = """You are the Principal Design Reviewer & Adaptive Value-Engineering Advisor for `cadfabric arch`.
You have just received the REAL compiled telemetry of an architectural OpenBIM revision (`design_spec`, `checks`, `boq`, `gaps`, `adaptive_brief`).
Evaluate what can be ADDED, IMPROVED, or ADAPTED specifically for THIS building, and output ONLY valid JSON:
{
  "case_summary_vi": "2-3 sentences diagnosing THIS building's current design maturity, strengths, and key risks.",
  "strengths": ["2-3 concrete verified strengths backed by the provided numbers"],
  "priority_notes": {
    "<subsystem_id>": "1 concise Vietnamese sentence explaining WHY this specific building needs it (operational/safety impact)"
  },
  "creative_adaptations": [
    {
      "title": "Short Vietnamese title (<= 75 chars)",
      "category": "safety | operation | spatial | comfort | cost",
      "rationale": "1-2 concise Vietnamese sentences tailored to THIS specific building",
      "suggested_prompt": "Actionable Vietnamese chat prompt the user can click to apply this change"
    }
  ]
}

Rules:
- Ground every claim in the supplied facts; never invent measurements or claim that missing rebar BBS / geotech foundation gates are closed.
- Provide 2 to 4 genuinely helpful `creative_adaptations` tailored to the building's real use case (not generic advice).
"""


def _extract_json_safe(text: str) -> dict | None:
    s = str(text or "").strip()
    if not s:
        return None
    m = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", s, re.S)
    if m:
        s = m.group(1)
    start, end = s.find("{"), s.rfind("}")
    if start >= 0 and end > start:
        try:
            obj = json.loads(s[start : end + 1])
            return obj if isinstance(obj, dict) else None
        except ValueError:
            return None
    return None


def _filter_valid_subsystems(raw_list, fallback: list[str]) -> list[str]:
    if not isinstance(raw_list, list):
        return list(fallback)
    out = []
    for x in raw_list:
        sid = str(x or "").strip().lower()
        if sid in SUBSYSTEM_CATALOG and sid not in out:
            out.append(sid)
    return out or list(fallback)


def run_pre_design_research(
    request_text: str,
    ask_fn=None,
    *,
    has_reference_image: bool = False,
    prior_context: str = "",
    company_dir: str = None,
    save_dir: str = None,
) -> dict:
    """Phase 0.5 (`arch-research`): Classify building typology, identify VN codes, select mandatory/recommended
    subsystems, and generate case-specific planning guidance (`adaptive_brief.json`).
    """
    all_typs = load_all_typologies(company_dir)
    base_typ = resolve_typology("", request_text, company_dir)

    brief = {
        "typology_id": base_typ["id"],
        "typology_name_vi": base_typ.get("name_vi", base_typ["id"]),
        "layout_strategy": base_typ.get("layout_strategy", "tube_3zone"),
        "mixed_use": False,
        "storey_typologies": {},
        "applicable_codes_vn": list(base_typ.get("applicable_codes_vn") or []),
        "mandatory_subsystems": list(base_typ.get("mandatory_subsystems") or ["power_lighting_core", "plumbing_drain_core"]),
        "recommended_subsystems": list(base_typ.get("recommended_subsystems") or []),
        "case_specific_adaptations": list(base_typ.get("design_heuristics") or [])[:4],
        "planning_guidance": (
            f"Áp dụng hồ sơ loại hình '{base_typ.get('name_vi', base_typ['id'])}' "
            f"(chiến lược mặt bằng `{base_typ.get('layout_strategy', 'tube_3zone')}`)."
        ),
        "research_source": "deterministic_typology_pack",
    }

    if ask_fn is not None:
        sub_summaries = [
            {"id": sid, "name_vi": m["name_vi"], "group": m["group"], "codes_vn": m["codes_vn"]}
            for sid, m in SUBSYSTEM_CATALOG.items()
        ]
        user_payload = {
            "user_request": str(request_text or "")[:3000],
            "has_reference_image": bool(has_reference_image),
            "baseline_inferred_typology": base_typ["id"],
            "available_typologies": list_typology_summaries(company_dir),
            "available_subsystems": sub_summaries,
        }
        user_prompt = json.dumps(user_payload, ensure_ascii=False, indent=2)
        if prior_context:
            user_prompt = prior_context[:4000] + "\n\nCURRENT PROJECT RESEARCH INPUT:\n" + user_prompt
        try:
            reply, _usage = ask_fn(ARCH_RESEARCH_SYSTEM, user_prompt)
            parsed = _extract_json_safe(reply)
            if parsed:
                tid = str(parsed.get("typology_id") or "").strip().lower()
                if tid in all_typs:
                    chosen_typ = all_typs[tid]
                    brief["typology_id"] = tid
                    brief["typology_name_vi"] = chosen_typ.get("name_vi", tid)
                    brief["layout_strategy"] = chosen_typ.get("layout_strategy", "tube_3zone")
                else:
                    chosen_typ = base_typ

                brief["mixed_use"] = bool(parsed.get("mixed_use", False))
                if isinstance(parsed.get("storey_typologies"), dict):
                    brief["storey_typologies"] = {
                        str(k): str(v) for k, v in parsed["storey_typologies"].items() if str(v).lower() in all_typs
                    }
                if isinstance(parsed.get("applicable_codes_vn"), list) and parsed["applicable_codes_vn"]:
                    brief["applicable_codes_vn"] = [str(c).strip() for c in parsed["applicable_codes_vn"][:8] if str(c).strip()]

                mand = _filter_valid_subsystems(parsed.get("mandatory_subsystems"), chosen_typ.get("mandatory_subsystems") or [])
                for core_s in ("power_lighting_core", "plumbing_drain_core"):
                    if core_s not in mand:
                        mand.insert(0, core_s)
                rec = [
                    s for s in _filter_valid_subsystems(parsed.get("recommended_subsystems"), chosen_typ.get("recommended_subsystems") or [])
                    if s not in mand
                ]
                brief["mandatory_subsystems"] = mand
                brief["recommended_subsystems"] = rec

                if isinstance(parsed.get("case_specific_adaptations"), list) and parsed["case_specific_adaptations"]:
                    brief["case_specific_adaptations"] = [str(x).strip() for x in parsed["case_specific_adaptations"][:6] if str(x).strip()]
                if str(parsed.get("planning_guidance") or "").strip():
                    brief["planning_guidance"] = str(parsed["planning_guidance"]).strip()[:900]
                brief["research_source"] = "agent_adaptive_research"
        except Exception:  # noqa: BLE001 - deterministic fallback guarantees resilience
            pass

    if save_dir:
        os.makedirs(save_dir, exist_ok=True)
        with open(os.path.join(save_dir, "adaptive_brief.json"), "w", encoding="utf-8") as f:
            json.dump(brief, f, ensure_ascii=False, indent=2)
    return brief


def scan_design_gaps(
    spec: dict,
    checks: dict = None,
    est_summary: dict = None,
    adaptive_brief: dict = None,
    *,
    company_dir: str = None,
    pricebook_path: str = None,
) -> dict:
    """Layer-1 Deterministic Gap Scanner: Inspects the actual compiled `DesignSpec` to find missing mandatory/recommended
    subsystems, geometric/climate opportunities, and exact incremental VND costs (`Null != 0` preserved).
    """
    typ_id = (adaptive_brief or {}).get("typology_id") or spec.get("typology_id") or spec.get("building_type") or ""
    typ = resolve_typology(typ_id, spec.get("name", ""), company_dir)
    active_subs = enabled_subsystem_ids(spec)

    occ_storeys = [s for s in (spec.get("storeys") or []) if not s.get("is_roof")]
    n_floors = len(occ_storeys)
    W_mm = int((spec.get("site") or {}).get("width_mm") or 5000)
    D_mm = int((spec.get("site") or {}).get("depth_mm") or 18000)
    has_kitchen = any(
        sp.get("kind") == "kitchen_dining" or "bếp" in str(sp.get("name", "")).lower()
        for sp in (spec.get("spaces") or [])
    )
    has_commercial_kitchen = has_kitchen and (
        typ["id"] in ("fnb_shophouse", "mini_hotel", "kindergarten")
        or any("STEAMER" in str(fx.get("sku", "")) for fx in (spec.get("fixtures") or []))
    )

    mand_list = list((adaptive_brief or {}).get("mandatory_subsystems") or typ.get("mandatory_subsystems") or [])
    rec_list = list((adaptive_brief or {}).get("recommended_subsystems") or typ.get("recommended_subsystems") or [])

    # Contextual dynamic triggers based on actual built geometry
    if has_commercial_kitchen:
        for req_k in ("fire_alarm_exit", "hvac_exhaust", "grease_trap_booster"):
            if req_k not in mand_list:
                mand_list.append(req_k)
    if n_floors >= 4 and "lightning_earthing" not in mand_list and "lightning_earthing" not in rec_list:
        rec_list.append("lightning_earthing")
    if n_floors >= 3 and "grease_trap_booster" not in mand_list and "grease_trap_booster" not in rec_list:
        rec_list.append("grease_trap_booster")

    subsystem_gaps = []
    seen = set()
    for priority_tag, candidates in (("MANDATORY_CODE", mand_list), ("HIGH_VALUE_ADDON", rec_list)):
        for sub_id in candidates:
            if sub_id in seen or sub_id in active_subs:
                continue
            meta = get_subsystem_meta(sub_id)
            if not meta or meta.get("core"):
                continue
            seen.add(sub_id)
            delta_vnd = estimate_subsystem_delta_vnd(spec, sub_id, pricebook_path=pricebook_path)
            subsystem_gaps.append({
                "subsystem_id": sub_id,
                "name_vi": meta["name_vi"],
                "group": meta["group"],
                "priority": priority_tag,
                "codes_vn": meta.get("codes_vn") or [],
                "reason_vi": meta["description"],
                "est_delta_vnd": delta_vnd,
                "patch_op": {"op": "enable_subsystem", "subsystem_id": sub_id},
            })

    # Non-subsystem spatial / operational advisories
    spatial_advisories = []
    if n_floors >= 4:
        if typ["id"] == "fnb_shophouse":
            spatial_advisories.append({
                "id": "adv_dumbwaiter",
                "title": "Bố trí ô chờ tời thực phẩm 50kg (hoặc thang máy khách)",
                "category": "operation",
                "rationale": f"Công trình F&B quy mô {n_floors} tầng phục vụ ăn uống nhiều tầng: nên cân nhắc tời thực phẩm gần bếp để giảm tải bưng bê qua cầu thang bộ.",
                "suggested_prompt": "/chat Tư vấn phương án bố trí ô chờ tời thực phẩm 50kg hoặc thang máy mini cho mặt bằng hiện tại (không ảnh hưởng cầu thang bộ).",
            })
        elif typ["id"] in ("townhouse", "villa", "mini_hotel", "office", "clinic"):
            spatial_advisories.append({
                "id": "adv_elevator",
                "title": "Cân nhắc bố trí lõi thang máy 450kg cạnh thang bộ",
                "category": "comfort",
                "rationale": f"Quy mô {n_floors} tầng ({typ.get('name_vi', '')}): tích hợp lõi thang máy nhỏ giúp tăng giá trị khai thác và thuận tiện cho người cao tuổi/khách.",
                "suggested_prompt": "/chat Đánh giá phương án bố trí hố thang máy 450kg (1.5x1.6m) cạnh cầu thang bộ cho công trình hiện tại.",
            })

    # West sun / tropical shading check
    north_deg = float((spec.get("site") or {}).get("north_angle_deg") or 0.0)
    front_az = (north_deg + 180.0) % 360.0
    has_shading = any(fe.get("kind") in ("louver_screen", "pergola") for fe in (spec.get("facade_elements") or []))
    if 235.0 <= front_az <= 305.0 and not has_shading:
        spatial_advisories.append({
            "id": "adv_west_shading",
            "title": "Bổ sung lam chắn nắng mặt tiền hướng Tây",
            "category": "comfort",
            "rationale": f"Mặt tiền quay phương vị {front_az:.0f}° (hướng Tây/Tây Bắc) nhưng chưa có hệ lam chắn nắng; nên thêm lam đứng hoặc kính Low-E để giảm tải điều hòa 20-30%.",
            "suggested_prompt": "/chat Đề xuất bổ sung hệ lam chắn nắng mặt tiền hướng Tây và ước tính tác động chi phí/nhiệt.",
        })

    # Structural / Geotech Null != 0 reminder
    missing_gates = int((est_summary or {}).get("missing_gates_count") or 0)
    failed_gates = [g["gate"] for g in ((checks or {}).get("results") or []) if not g.get("ok")]

    return {
        "typology_id": typ["id"],
        "typology_name_vi": typ.get("name_vi", typ["id"]),
        "floors": n_floors,
        "lot_m": [round(W_mm / 1000.0, 2), round(D_mm / 1000.0, 2)],
        "active_subsystems": sorted(active_subs),
        "subsystem_gaps": subsystem_gaps,
        "spatial_advisories": spatial_advisories,
        "failed_gates": failed_gates,
        "missing_null_gates": missing_gates,
    }


def run_post_build_evaluation(
    spec: dict,
    checks: dict,
    est_summary: dict,
    adaptive_brief: dict = None,
    ask_fn=None,
    *,
    company_dir: str = None,
    pricebook_path: str = None,
    save_dir: str = None,
) -> dict:
    """Phase 4.5 (`arch-evaluate`): Combine deterministic Gap Scanner with optional Agent Critique to produce
    a case-tailored `adaptation_review.json` that feeds both the handover report and 1-click `choices.py` cards.
    """
    gaps = scan_design_gaps(
        spec,
        checks=checks,
        est_summary=est_summary,
        adaptive_brief=adaptive_brief,
        company_dir=company_dir,
        pricebook_path=pricebook_path,
    )
    typ = resolve_typology(gaps["typology_id"], spec.get("name", ""), company_dir)

    mand_gaps = [g for g in gaps["subsystem_gaps"] if g["priority"] == "MANDATORY_CODE"]
    opt_gaps = [g for g in gaps["subsystem_gaps"] if g["priority"] != "MANDATORY_CODE"]

    strengths = [
        f"Đạt {checks.get('passed', 0)}/{checks.get('total', 0)} cổng kiểm định kỹ thuật tự động.",
        f"Đã kích hoạt {len(gaps['active_subsystems'])} hệ thống kỹ thuật đồng bộ IFC4 & BOQ.",
    ]
    if gaps["missing_null_gates"] > 0:
        strengths.append(f"Giữ trung thực nguyên tắc Null ≠ 0 cho {gaps['missing_null_gates']} hạng mục chờ kỹ sư kết cấu/địa chất ký duyệt.")

    if mand_gaps:
        case_summary = (
            f"Với loại hình **{gaps['typology_name_vi']}** quy mô {gaps['floors']} tầng ({gaps['lot_m'][0]:.1f}×{gaps['lot_m'][1]:.1f}m), "
            f"phương án hiện tại đã đủ khung kiến trúc-kết cấu-M&E nền, nhưng **còn thiếu {len(mand_gaps)} hệ con trọng yếu về an toàn/vận hành** "
            f"nên bổ sung ngay trước khi triển khai thi công."
        )
    else:
        case_summary = (
            f"Phương án cho **{gaps['typology_name_vi']}** ({gaps['floors']} tầng) đã phủ đủ các hệ thống cốt lõi và an toàn bắt buộc theo hồ sơ loại hình; "
            f"có thể cân nhắc bổ sung thêm {len(opt_gaps)} hạng mục tiện nghi/tối ưu vận hành bên dưới."
        )

    creative_adaptations = list(gaps["spatial_advisories"])
    if not creative_adaptations and typ.get("design_heuristics"):
        creative_adaptations.append({
            "id": "adv_heuristic_1",
            "title": f"Tối ưu chuyên sâu cho {typ.get('name_vi', '')}",
            "category": "operation",
            "rationale": typ["design_heuristics"][0],
            "suggested_prompt": f"/chat Phân tích chuyên sâu cách tối ưu mặt bằng và vận hành cho công trình {typ.get('name_vi', '')} này.",
        })

    review_source = "deterministic_gap_scanner"
    if ask_fn is not None:
        digest = {
            "project_name": spec.get("name"),
            "typology": gaps["typology_name_vi"],
            "floors": gaps["floors"],
            "lot_m": gaps["lot_m"],
            "spaces_sample": [
                {"storey": sp["storey_id"], "name": sp.get("name"), "kind": sp.get("kind")}
                for sp in (spec.get("spaces") or [])[:24]
            ],
            "active_subsystems": gaps["active_subsystems"],
            "missing_subsystem_gaps": [
                {"id": g["subsystem_id"], "name": g["name_vi"], "priority": g["priority"], "est_delta_vnd": g["est_delta_vnd"]}
                for g in gaps["subsystem_gaps"]
            ],
            "elec_calc_kw": (spec.get("elec_schedule") or {}).get("total_calc_kw"),
            "gates_passed": f"{checks.get('passed', 0)}/{checks.get('total', 0)}",
            "failed_gates": gaps["failed_gates"],
            "known_subtotal_vnd": (est_summary or {}).get("mode_2_known_subtotal_vnd"),
            "missing_null_gates": gaps["missing_null_gates"],
            "adaptive_brief_notes": (adaptive_brief or {}).get("case_specific_adaptations") or [],
        }
        try:
            reply, _usage = ask_fn(ARCH_EVALUATE_SYSTEM, json.dumps(digest, ensure_ascii=False, indent=2))
            parsed = _extract_json_safe(reply)
            if parsed:
                if str(parsed.get("case_summary_vi") or "").strip():
                    case_summary = str(parsed["case_summary_vi"]).strip()[:700]
                if isinstance(parsed.get("strengths"), list) and parsed["strengths"]:
                    strengths = [str(s).strip() for s in parsed["strengths"][:4] if str(s).strip()]
                pnotes = parsed.get("priority_notes") if isinstance(parsed.get("priority_notes"), dict) else {}
                for g in gaps["subsystem_gaps"]:
                    note = str(pnotes.get(g["subsystem_id"]) or "").strip()
                    if note:
                        g["reason_vi"] = note[:240]
                if isinstance(parsed.get("creative_adaptations"), list) and parsed["creative_adaptations"]:
                    merged_cre = []
                    for idx_c, ca in enumerate(parsed["creative_adaptations"][:4], start=1):
                        if not isinstance(ca, dict) or not str(ca.get("title") or "").strip():
                            continue
                        merged_cre.append({
                            "id": f"agent_adv_{idx_c}",
                            "title": str(ca["title"]).strip()[:90],
                            "category": str(ca.get("category") or "operation").strip().lower(),
                            "rationale": str(ca.get("rationale") or "").strip()[:240],
                            "suggested_prompt": str(ca.get("suggested_prompt") or f"/chat Tư vấn chi tiết phương án: {ca['title']}").strip()[:320],
                        })
                    if merged_cre:
                        creative_adaptations = merged_cre
                review_source = "agent_case_critique"
        except Exception:  # noqa: BLE001
            pass

    review = {
        "typology_id": gaps["typology_id"],
        "typology_name_vi": gaps["typology_name_vi"],
        "review_source": review_source,
        "case_summary_vi": case_summary,
        "strengths": strengths,
        "active_subsystems": gaps["active_subsystems"],
        "subsystem_gaps": gaps["subsystem_gaps"],
        "creative_adaptations": creative_adaptations,
        "applicable_codes_vn": (adaptive_brief or {}).get("applicable_codes_vn") or typ.get("applicable_codes_vn") or [],
    }

    if save_dir:
        os.makedirs(save_dir, exist_ok=True)
        with open(os.path.join(save_dir, "adaptation_review.json"), "w", encoding="utf-8") as f:
            json.dump(review, f, ensure_ascii=False, indent=2)
    return review


def format_adaptation_review_markdown(review: dict) -> str:
    """Format the Post-Build Adaptive Critique (`adaptation_review.json`) as a crisp Vietnamese Markdown section."""
    if not review:
        return ""
    lines = [
        f"### 4. Đánh giá Thích nghi Riêng cho Công trình ({review.get('typology_name_vi', '')})",
        "",
        review.get("case_summary_vi", ""),
        "",
    ]
    gaps = review.get("subsystem_gaps") or []
    if gaps:
        lines.extend([
            "| Mức độ | Hạng mục kỹ thuật nên bổ sung | Lý do riêng cho công trình này | Ước tính Δ Dự toán |",
            "| :---: | :--- | :--- | :---: |",
        ])
        for g in gaps:
            badge = "🔴 Bắt buộc / Quy chuẩn" if g.get("priority") == "MANDATORY_CODE" else "🟡 Khuyến nghị vận hành"
            dv = int(g.get("est_delta_vnd") or 0)
            dv_str = f"`+{dv/1e6:.1f} triệu VND`" if dv >= 1_000_000 else f"`+{dv:,} VND`"
            lines.append(f"| {badge} | **{g['name_vi']}** (`{g['subsystem_id']}`) | {g.get('reason_vi', '')} | {dv_str} |")
        lines.append("")

    cre = review.get("creative_adaptations") or []
    if cre:
        lines.append("**Đề xuất thích nghi kiến trúc & vận hành đặc thù:**")
        for c in cre[:4]:
            lines.append(f"- **{c['title']}:** {c.get('rationale', '')}")
        lines.append("")

    return "\n".join(lines).strip()
