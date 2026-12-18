"""Canonical 4-Part Vietnamese OpenBIM Construction Dossier Standard (`VN_DOSSIER_STANDARD_V1`).

Clean-room white-label architectural, structural, MEP, and BOQ dossier specification
derived from `HO_SO_1..4_1526` benchmarks and Vietnamese TCVN/QCVN norms.
"""
from __future__ import annotations

from typing import Any

# Clean-room validation list: third-party sample brand tokens must never leak into generated outputs.
FORBIDDEN_BRAND_TOKENS: tuple[str, ...] = ("dathouzz", "dathouzz.vn", "0937")

MASTER_PARITY_MAX_SCORE: float = 15.0

DISCIPLINE_SPECS: dict[str, dict[str, Any]] = {
    "KT": {
        "part_no": 1,
        "agent_id": "agent_kt",
        "name_vi": "Hồ sơ Kiến trúc (KT)",
        "pdf_rel_path": "drawings/Ho_So_Ban_Ve_Kien_Truc_A3.pdf",
        "max_score": 25.0,
        "required_groups": ["G0", "G1", "G2", "G3", "G4", "G5"],
        "required_sheet_kinds": [
            "COVER_TOC",
            "LEGEND_SYMBOLS",
            "AXON_VIEW",
            "PLAN_COLOR",
            "SITE_PLAN",
            "ARCH",
            "ISO",
            "FURN",
            "WALL",
            "TILE",
            "DOOR",
            "CEIL",
            "FURN_SCHED",
            "ROOF",
            "ELEV",
            "WALL_SEC",
            "SECTION",
            "WC_PLAN_3D",
            "WC_WALLS",
            "STAIR_PLAN",
            "STAIR_SEC",
            "STAIR_STEP",
            "STAIR_3D",
            "RAILING_STEPS",
            "WP_WC",
            "WP_ROOF",
            "WP_BALCONY",
            "WP_PLINTH",
            "CEIL_DETAIL",
            "OPENING_SCHED",
            "OPENING_DETAIL",
        ],
        "required_tcvn_tokens": ["TCVN 5671", "KT-01", "KT-02", "MẶT BẰNG KIẾN TRÚC", "MẶT ĐỨNG", "MẶT CẮT"],
    },
    "KC": {
        "part_no": 2,
        "agent_id": "agent_kc",
        "name_vi": "Hồ sơ Kết cấu (KC)",
        "pdf_rel_path": "drawings/Ho_So_Ban_Ve_Ket_Cau_A3.pdf",
        "max_score": 25.0,
        "required_groups": ["S0", "S1", "S2", "S3", "S4", "S5", "S6"],
        "required_sheet_kinds": [
            "COVER_TOC",
            "GENERAL_NOTES",
            "GUIDE_TABLES",
            "FRAME_3D",
            "FOUND_PLAN",
            "TIE_BEAM_SECS",
            "FOUND_3D",
            "FOOTING_DETAIL",
            "FOOTING_REBAR_3D",
            "COL_PLAN",
            "COL_SEC_MATRIX",
            "COL_ELEV",
            "FLOOR_FRAMING",
            "FLOOR_SLAB_REBAR",
            "BEAM_SLAB_SEC_CARDS",
            "BEAM_DETAIL",
            "CANTILEVER_DETAIL",
            "STAIR_SECTIONS",
            "STAIR_PLAN",
            "LINTEL_STIFFENER",
            "SEPTIC_RC",
            "BBS_PAGE",
            "SUMMARY_DASHBOARD",
        ],
        "roof_kinds_one_of": [("ROOF_FLAT_RC",), ("ROOF_STEEL_PLAN", "ROOF_STEEL_DETAILS")],
        "required_tcvn_tokens": ["TCVN 5572", "KC-00", "KC-01", "MẶT BẰNG ĐỊNH VỊ MÓNG", "BẢNG THỐNG KÊ CỐT THÉP"],
    },
    "MEP": {
        "part_no": 3,
        "agent_id": "agent_mep",
        "name_vi": "Hồ sơ Điện - Nước & ĐHKK (MEP)",
        "pdf_rel_path": "drawings/Ho_So_Ban_Ve_Dien_Nuoc_MEP_A3.pdf",
        "max_score": 20.0,
        "required_groups": [
            "E_COVER",
            "E_CALC",
            "E_LIGHT",
            "E_POWER",
            "E_ELV",
            "E_EARTH",
            "E_DETAIL",
            "M_HVAC",
            "P_COVER",
            "P_CALC",
            "P_SCHEMATIC",
            "P_PLANS",
            "P_WC",
            "P_DETAILS",
        ],
        "required_sheet_kinds": [
            "E_COVER",
            "E_SYMBOLS",
            "E_SLD",
            "E_PANEL_SCHED",
            "E_RISER",
            "E_CALC_LOAD",
            "E_3D_XRAY",
            "E_LIGHT_PLAN",
            "E_LIGHT_DIM",
            "E_POWER_PLAN",
            "E_POWER_DIM",
            "E_STANDBY_POWER",
            "E_ELV_PLAN",
            "E_ELV_SCHEMATIC",
            "E_EARTHING_PLAN",
            "E_LIGHTNING_PLAN",
            "E_LIGHTNING_DETAIL",
            "E_INSTALL_12",
            "E_SCHEDULE",
            "M_COVER",
            "M_PLAN",
            "M_SCHEDULE",
            "M_3D_ISO",
            "P_COVER",
            "P_SYMBOLS",
            "P_HYDRAULIC_CALC",
            "P_DRAIN_SCHEMATIC",
            "P_DRAIN_PLAN",
            "P_SUPPLY_SCHEMATIC",
            "P_SUPPLY_PLAN",
            "P_WC_DETAIL",
            "P_MANHOLE_DRAIN_DETAIL",
            "P_PIPE_SLEEVE_DETAIL",
            "P_SEPTIC_DETAIL",
            "P_SCHEDULE",
            "P_INSTALL_DETAIL",
            "P_ROOF_TANK_SOLAR",
        ],
        "required_tcvn_tokens": ["TCVN 9206", "TCVN 4513", "ME-00-01", "ME-01-03", "ME-04-03", "P-00-02", "P-00-03", "P-06-05"],
    },
    "DT": {
        "part_no": 4,
        "agent_id": "agent_dt",
        "name_vi": "Hồ sơ Dự toán & Vật tư (DT)",
        "pdf_rel_path": "cost/Ho_So_Du_Toan_A3.pdf",
        "max_score": 15.0,
        "required_groups": ["D0", "D1", "D2", "D3"],
        "required_sheet_kinds": [
            "DT_COVER_TOC",
            "DT_SUMMARY_DASHBOARD",
            "DT_DETAILED_BOQ",
            "DT_PRINCIPAL_MATERIALS",
        ],
        "required_tcvn_tokens": ["DT-00", "DT-01", "SOURCES.LOCK", "BẢNG TỔNG HỢP DỰ TOÁN", "BẢNG VẬT TƯ CHỦ YẾU"],
    },
}

VN_DOSSIER_STANDARD_V1: dict[str, Any] = {
    "schema": "vn_dossier_standard.v1",
    "paper": "A3_LANDSCAPE",
    "page_size_pt": (1190.55, 841.89),
    "disciplines": DISCIPLINE_SPECS,
    "master_parity_max_score": MASTER_PARITY_MAX_SCORE,
    "total_max_score": sum(float(v["max_score"]) for v in DISCIPLINE_SPECS.values()) + MASTER_PARITY_MAX_SCORE,
    "forbidden_brand_tokens": FORBIDDEN_BRAND_TOKENS,
}


def evaluate_clean_room_white_label(text: str) -> list[str]:
    """Return any forbidden third-party brand tokens found in `text` (case-insensitive)."""
    low = str(text or "").lower()
    return [tok for tok in FORBIDDEN_BRAND_TOKENS if tok in low]


def get_required_dossier_checklist(spec: dict[str, Any]) -> dict[str, Any]:
    """Compute entity-driven expected counts and checklist requirements from `spec`."""
    from .arch_details import cluster_unique_stairs, cluster_unique_wcs
    from ..drawings_2d import opening_schedule_rows
    from ..lib_store import load_catalog

    storeys = spec.get("storeys") or []
    occ_storeys = [
        s for s in storeys
        if isinstance(s, dict)
        and not s.get("is_roof")
        and not str(s.get("id", "")).upper().startswith("R")
    ]
    cat_items = (load_catalog() or {}).get("items") or {}
    op_rows = opening_schedule_rows(spec, cat_items)
    wcs = cluster_unique_wcs(spec)
    stairs = cluster_unique_stairs(spec)
    sdet = spec.get("structural_detailing") or {}
    roof_detail = sdet.get("roof_struct_detail") or {}
    is_steel_roof = bool(roof_detail.get("is_steel_framed_roof"))
    if not roof_detail:
        ext = spec.get("exterior") or {}
        rt = f"{ext.get('roofType', '')} {ext.get('roofKind', '')}".lower()
        is_steel_roof = any(k in rt for k in ("tôn", "kèo", "pitched", "ngói", "mái thái", "mái nhật"))

    return {
        "occupied_storey_ids": [str(s.get("id")) for s in occ_storeys],
        "occupied_storey_count": max(1, len(occ_storeys)),
        "elevated_floor_count": max(1, len(occ_storeys)),  # F2..Fn + Roof
        "wc_cluster_count": len(wcs),
        "stair_cluster_count": len(stairs),
        "opening_mark_count": len(op_rows),
        "opening_marks": [str(r["mark"]) for r in op_rows],
        "footing_count": len(sdet.get("footing_details") or spec.get("footings") or []),
        "column_count": len(sdet.get("column_details") or []),
        "beam_count": len(sdet.get("beam_details") or []),
        "is_steel_roof": is_steel_roof,
        "bbs_approved": bool((spec.get("approved_rebar_schedule") or {}).get("approved")),
    }


__all__ = [
    "DISCIPLINE_SPECS",
    "FORBIDDEN_BRAND_TOKENS",
    "MASTER_PARITY_MAX_SCORE",
    "VN_DOSSIER_STANDARD_V1",
    "evaluate_clean_room_white_label",
    "get_required_dossier_checklist",
]
