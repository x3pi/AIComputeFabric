"""Unified A3 Landscape Sheet Kit (`sheet_kit.py`) — Single Graphic DNA for KT, KC, ME, P & DT.

Provides:
- Standardized A3 Landscape geometry (`1190.55 x 841.89 pt`, 10mm left / 5mm outer margins, 60mm right title block)
- Clean-room white-label Vietnamese Title Block (`draw_unified_title_block`) & Cover Sheet (`draw_section_cover_sheet_unified`)
- `DrawBoxLedger` recording exact `pdfmetrics.stringWidth` glyph bounding boxes at draw time for zero-overlap/zero-overflow QA
- `SmartTagPlacer` with 2D AABB obstacle avoidance & leader-line fallback
- `draw_3tier_dims_tcvn`, `CalloutPrimitives`, `VectorTable`, `HorizontalBarChart`, `LegendCard`
"""
from __future__ import annotations

import datetime
import hashlib
import json
import math
import os
import re
import threading
from collections import Counter
from dataclasses import asdict, dataclass, field
from typing import Any

from reportlab.lib import colors
from reportlab.pdfbase import pdfmetrics

from ..sheet_scale import PT_PER_MM

# ---------------------------------------------------------------------------
# 1. Canonical A3 Landscape Geometry (TCVN 7285 / ISO 5457)
# ---------------------------------------------------------------------------
A3_LANDSCAPE: tuple[float, float] = (1190.55, 841.89)
PW, PH = A3_LANDSCAPE

MARGIN_LEFT: float = round(10.0 * PT_PER_MM, 2)   # 28.35 pt
MARGIN_OUTER: float = round(5.0 * PT_PER_MM, 2)   # 14.17 pt

FRAME_X0: float = MARGIN_LEFT
FRAME_Y0: float = MARGIN_OUTER
FRAME_X1: float = round(PW - MARGIN_OUTER, 2)     # 1176.38 pt
FRAME_Y1: float = round(PH - MARGIN_OUTER, 2)     # 827.72 pt
FRAME_W: float = round(FRAME_X1 - FRAME_X0, 2)    # 1148.03 pt
FRAME_H: float = round(FRAME_Y1 - FRAME_Y0, 2)    # 813.55 pt

TB_WIDTH: float = round(60.0 * PT_PER_MM, 2)      # 170.08 pt (~60mm)
TB_X0: float = round(FRAME_X1 - TB_WIDTH, 2)      # 1006.30 pt
TB_X1: float = FRAME_X1

WORK_X0: float = round(FRAME_X0 + 10.0, 2)        # 38.35 pt
WORK_X1: float = round(TB_X0 - 10.0, 2)           # 996.30 pt
WORK_Y0: float = round(FRAME_Y0 + 14.0, 2)        # 28.17 pt
WORK_Y1: float = round(FRAME_Y1 - 12.0, 2)        # 815.72 pt
WORK_W: float = round(WORK_X1 - WORK_X0, 2)       # 957.95 pt
WORK_H: float = round(WORK_Y1 - WORK_Y0, 2)       # 787.55 pt


class PenWeights:
    """Standardized TCVN lineweights (pt)."""

    FRAME_OUTER = 1.4
    FRAME_INNER = 0.75
    SECTION_CUT = 1.4
    WALL_OUTLINE = 0.9
    DIM_LINE = 0.35
    GRID_AXIS = 0.3
    UNDERLAY = 0.25
    TABLE_BORDER = 0.45
    LEADER = 0.4


class Palette:
    """Unified semantic colors across KT / KC / ME / P / DT."""

    INK = "#0F172A"
    INK_MUTED = "#475569"
    UNDERLAY = "#94A3B8"
    GRID = "#64748B"
    ACCENT_RED = "#B91C1C"
    ACCENT_RED_BRIGHT = "#DC2626"
    ACCENT_BLUE = "#1D4ED8"
    ACCENT_TEAL = "#0F766E"
    ACCENT_AMBER = "#B45309"
    SURFACE_LIGHT = "#F8FAFC"
    SURFACE_HEADER = "#1E293B"
    SURFACE_BLUE = "#EFF6FF"
    SURFACE_WARN = "#FEF2F2"
    SURFACE_OK = "#ECFDF5"
    # Plumbing & MEP discipline colors
    PIPE_CW = "#16A34A"
    PIPE_HW = "#DC2626"
    PIPE_PUMP = "#EA580C"
    PIPE_SOIL = "#7C3AED"
    PIPE_GREY = "#2563EB"
    PIPE_VENT = "#0D9488"
    PIPE_RAIN = "#0284C7"
    ELEC_LIGHT = "#D97706"
    ELEC_POWER = "#DC2626"
    ELEC_ELV = "#0284C7"


# ---------------------------------------------------------------------------
# 2. Sheet Metadata & White-Label Brand Loader
# ---------------------------------------------------------------------------
DEFAULT_BRAND: dict[str, str] = {
    "brand_name": "AI ARCHITECT · OPENBIM",
    "brand_tagline": "Hệ thống Hồ sơ Thi công Chuẩn TCVN",
    "brand_contact": "OpenBIM IFC4 · Single Source of Truth",
    "designer_default": "AI Architect Studio",
    "drafter_default": "OpenBIM Dossier Engine",
    "checker_default": "Role 7 Auto-QA",
    "approver_default": "Chủ trì Thiết kế",
}


def load_brand_config(company_dir: str | None = None, spec: dict[str, Any] | None = None) -> dict[str, str]:
    """Load white-label brand config from `company_dir/brand_config.json` or `spec['brand_config']`."""
    cfg = dict(DEFAULT_BRAND)
    if company_dir:
        cand = os.path.join(company_dir, "brand_config.json")
        if os.path.isfile(cand):
            try:
                with open(cand, encoding="utf-8") as fh:
                    raw = json.load(fh)
                if isinstance(raw, dict):
                    for k, v in raw.items():
                        if isinstance(v, str) and v.strip():
                            cfg[k] = v.strip()
            except Exception:
                pass
    if isinstance(spec, dict) and isinstance(spec.get("brand_config"), dict):
        for k, v in spec["brand_config"].items():
            if isinstance(v, str) and v.strip():
                cfg[k] = v.strip()
    return cfg


@dataclass
class SheetMeta:
    code: str
    title: str
    discipline: str
    scale_str: str = "1 : 75"
    sheet_index: int = 1
    total_sheets: int = 1
    stage: str = "TK THI CÔNG"
    spec_notes: list[str] = field(default_factory=list)
    rev_rows: list[tuple[str, str, str]] = field(default_factory=list)
    approval_status: str = "PRELIM"  # "PRELIM" | "APPROVED"
    legacy_code: str = ""
    brand_config: dict[str, str] | None = None
    doc_date: str = ""


# ---------------------------------------------------------------------------
# 3. DrawBoxLedger — Exact Glyph Bounding Box QA Tracker
# ---------------------------------------------------------------------------
@dataclass
class DrawBoxEntry:
    page_idx: int
    sheet_code: str
    text: str
    region: str
    x0: float
    y0: float
    x1: float
    y1: float
    clip_rect: tuple[float, float, float, float]
    group_id: str | None = None

    def area(self) -> float:
        return max(0.0, self.x1 - self.x0) * max(0.0, self.y1 - self.y0)


class DrawBoxLedger:
    """Records exact rendered text bounding boxes per page to detect overlaps and overflows at 0.01pt precision."""

    def __init__(self) -> None:
        self.current_page: int = 0
        self.page_codes: dict[int, str] = {}
        self.entries: list[DrawBoxEntry] = []
        self.geom_ops: list[dict[str, Any]] = []
        self.named_regions: dict[tuple[int, str], tuple[float, float, float, float]] = {}
        self.cross_refs: list[dict[str, Any]] = []

    def set_page_code(self, code: str) -> None:
        self.page_codes[self.current_page] = str(code or f"PAGE-{self.current_page + 1}")

    def advance_page(self) -> None:
        self.current_page += 1

    def record_text(
        self,
        text: str,
        x0: float,
        y0: float,
        x1: float,
        y1: float,
        *,
        region: str = "work",
        clip_rect: tuple[float, float, float, float] | None = None,
        group_id: str | None = None,
    ) -> None:
        s = str(text or "").strip()
        if not s or x1 <= x0 or y1 <= y0:
            return
        if clip_rect is None:
            clip_rect = (FRAME_X0, FRAME_Y0, TB_X0, FRAME_Y1) if region == "work" else (FRAME_X0, FRAME_Y0, FRAME_X1, FRAME_Y1)
        code = self.page_codes.get(self.current_page, f"PAGE-{self.current_page + 1}")
        self.entries.append(
            DrawBoxEntry(
                page_idx=self.current_page,
                sheet_code=code,
                text=s,
                region=region,
                x0=round(x0, 2),
                y0=round(y0, 2),
                x1=round(x1, 2),
                y1=round(y1, 2),
                clip_rect=tuple(round(v, 2) for v in clip_rect),  # type: ignore[arg-type]
                group_id=group_id,
            )
        )

    def entries_for_page(self, page_idx: int) -> list[DrawBoxEntry]:
        return [e for e in self.entries if e.page_idx == page_idx]

    def record_geom_op(
        self,
        op_type: str,
        pts: list[tuple[float, float]],
        *,
        extra: tuple[Any, ...] = (),
    ) -> None:
        if not pts:
            return
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        cx = 0.5 * (min(xs) + max(xs))
        cy = 0.5 * (min(ys) + max(ys))
        self.geom_ops.append({
            "page_idx": self.current_page,
            "op_type": op_type,
            "cx": round(cx, 2),
            "cy": round(cy, 2),
            "pts": [(round(px, 2), round(py, 2)) for px, py in pts],
            "extra": extra,
        })

    def register_region(self, name: str, rect: tuple[float, float, float, float]) -> None:
        x0, y0, x1, y1 = rect
        self.named_regions[(self.current_page, str(name))] = (
            round(min(x0, x1), 2),
            round(min(y0, y1), 2),
            round(max(x0, x1), 2),
            round(max(y0, y1), 2),
        )

    def record_cross_ref(self, ref_kind: str, target_sheet: str, label: str = "") -> None:
        tgt = str(target_sheet or "").strip().upper()
        if not tgt:
            return
        src = self.page_codes.get(self.current_page, f"PAGE-{self.current_page + 1}")
        self.cross_refs.append({
            "page_idx": self.current_page,
            "src_sheet": src,
            "ref_kind": str(ref_kind or "").strip().upper(),
            "target_sheet": tgt,
            "label": str(label or "").strip(),
        })

    def region_geometry_signature(
        self,
        page_idx: int,
        rect: tuple[float, float, float, float],
    ) -> dict[str, Any]:
        """Compute translation-invariant relative geometry signature inside `rect = (x0, y0, x1, y1)`."""
        x0, y0, x1, y1 = min(rect[0], rect[2]), min(rect[1], rect[3]), max(rect[0], rect[2]), max(rect[1], rect[3])
        rw = max(1e-6, x1 - x0)
        rh = max(1e-6, y1 - y0)
        matched = [
            op for op in self.geom_ops
            if op["page_idx"] == page_idx
            and (x0 - 0.5) <= op["cx"] <= (x1 + 0.5)
            and (y0 - 0.5) <= op["cy"] <= (y1 + 0.5)
        ]
        tokens: list[Any] = []
        type_counts: Counter[str] = Counter()
        for op in matched:
            otype = str(op["op_type"])
            type_counts[otype] += 1
            norm_pts = tuple(
                (
                    round(((px - x0) / rw) * 100.0 * 2.0) / 2.0,
                    round(((py - y0) / rh) * 100.0 * 2.0) / 2.0,
                )
                for px, py in op["pts"]
            )
            tokens.append((otype, norm_pts, op.get("extra", ())))
        digest = hashlib.sha1(repr(tokens).encode("utf-8")).hexdigest()
        return {
            "op_count": len(matched),
            "op_types": dict(type_counts),
            "sha1": digest,
        }

    def audit_page(self, page_idx: int, *, overlap_tol_pt2: float = 0.01, overflow_tol_pt: float = 0.5) -> dict[str, Any]:
        items = self.entries_for_page(page_idx)
        overlaps: list[dict[str, Any]] = []
        overflows: list[dict[str, Any]] = []

        for i, a in enumerate(items):
            cx0, cy0, cx1, cy1 = a.clip_rect
            if (
                a.x0 < cx0 - overflow_tol_pt
                or a.x1 > cx1 + overflow_tol_pt
                or a.y0 < cy0 - overflow_tol_pt
                or a.y1 > cy1 + overflow_tol_pt
            ):
                overflows.append({
                    "page_idx": page_idx,
                    "sheet_code": a.sheet_code,
                    "region": a.region,
                    "text": a.text,
                    "box": [a.x0, a.y0, a.x1, a.y1],
                    "clip_rect": list(a.clip_rect),
                })

            for b in items[i + 1 :]:
                if a.group_id is not None and a.group_id == b.group_id:
                    continue
                if a.region != b.region and a.region != "work" and b.region != "work":
                    continue
                ix = min(a.x1, b.x1) - max(a.x0, b.x0)
                iy = min(a.y1, b.y1) - max(a.y0, b.y0)
                if ix > 0.0 and iy > 0.0 and (ix * iy) > overlap_tol_pt2:
                    overlaps.append({
                        "page_idx": page_idx,
                        "sheet_code": a.sheet_code,
                        "area_pt2": round(ix * iy, 3),
                        "text_a": a.text,
                        "box_a": [a.x0, a.y0, a.x1, a.y1],
                        "text_b": b.text,
                        "box_b": [b.x0, b.y0, b.x1, b.y1],
                    })

        return {
            "page_idx": page_idx,
            "sheet_code": self.page_codes.get(page_idx, f"PAGE-{page_idx + 1}"),
            "entry_count": len(items),
            "overlap_count": len(overlaps),
            "overflow_count": len(overflows),
            "overlaps": overlaps,
            "overflows": overflows,
        }

    def audit_all(self) -> dict[str, Any]:
        pages = sorted(set(self.page_codes.keys()) | {e.page_idx for e in self.entries} | {g["page_idx"] for g in self.geom_ops})
        all_overlaps: list[dict[str, Any]] = []
        all_overflows: list[dict[str, Any]] = []
        per_page: list[dict[str, Any]] = []
        named_sigs: dict[str, dict[str, Any]] = {}
        for pidx in pages:
            rep = self.audit_page(pidx)
            per_page.append(rep)
            all_overlaps.extend(rep["overlaps"])
            all_overflows.extend(rep["overflows"])
            p_regs = {
                rname: self.region_geometry_signature(pidx, rrect)
                for (rp, rname), rrect in self.named_regions.items()
                if rp == pidx
            }
            if p_regs:
                named_sigs[str(pidx)] = p_regs
        return {
            "pages_audited": len(pages),
            "total_entries": len(self.entries),
            "total_geom_ops": len(self.geom_ops),
            "overlap_count": len(all_overlaps),
            "overflow_count": len(all_overflows),
            "overlaps": all_overlaps,
            "overflows": all_overflows,
            "cross_refs": list(self.cross_refs),
            "named_region_signatures": named_sigs,
            "per_page": per_page,
            "ok": (len(all_overlaps) == 0 and len(all_overflows) == 0),
        }

    def to_json(self, path: str) -> str:
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        payload = {
            "audit": self.audit_all(),
            "entries": [asdict(e) for e in self.entries],
        }
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, ensure_ascii=False, indent=2)
        return path


_LEDGER_TLS = threading.local()
_PATH_COORD_RE = re.compile(r"(-?\d+(?:\.\d+)?)\s+(-?\d+(?:\.\d+)?)\s+(?:m|l|c)")


def _xform_pt(c, x: float, y: float) -> tuple[float, float]:
    mat = getattr(c, "_currentMatrix", (1.0, 0.0, 0.0, 1.0, 0.0, 0.0))
    a, b, cm, d, e, f = mat
    return (a * x + cm * y + e, b * x + d * y + f)


def attach_ledger(c, ledger: DrawBoxLedger | None = None) -> DrawBoxLedger:
    """Attach a `DrawBoxLedger` + `CanvasRegionOpHasher` to a ReportLab canvas."""
    existing = getattr(c, "_dossier_ledger", None)
    if ledger is None and isinstance(existing, DrawBoxLedger):
        led = existing
    else:
        led = ledger or DrawBoxLedger()
        c._dossier_ledger = led
    _LEDGER_TLS.last_ledger = led
    if not getattr(c, "_dossier_showpage_hooked", False):
        orig_show_page = c.showPage
        orig_rect = c.rect
        orig_round_rect = c.roundRect
        orig_line = c.line
        orig_circle = c.circle
        orig_ellipse = c.ellipse
        orig_arc = c.arc
        orig_draw_path = c.drawPath

        def _tracked_show_page():
            cur = getattr(c, "_dossier_ledger", None)
            if cur is not None:
                cur.advance_page()
            return orig_show_page()

        def _tracked_rect(x, y, width, height, stroke=1, fill=0):
            cur = getattr(c, "_dossier_ledger", None)
            if cur is not None and (stroke or fill):
                x0, y0 = float(x), float(y)
                x1, y1 = x0 + float(width), y0 + float(height)
                cur.record_geom_op(
                    "rect",
                    [_xform_pt(c, x0, y0), _xform_pt(c, x1, y0), _xform_pt(c, x1, y1), _xform_pt(c, x0, y1)],
                    extra=(int(bool(stroke)), int(bool(fill))),
                )
            return orig_rect(x, y, width, height, stroke=stroke, fill=fill)

        def _tracked_round_rect(x, y, width, height, radius, stroke=1, fill=0):
            cur = getattr(c, "_dossier_ledger", None)
            if cur is not None and (stroke or fill):
                x0, y0 = float(x), float(y)
                x1, y1 = x0 + float(width), y0 + float(height)
                cur.record_geom_op(
                    "roundRect",
                    [_xform_pt(c, x0, y0), _xform_pt(c, x1, y0), _xform_pt(c, x1, y1), _xform_pt(c, x0, y1)],
                    extra=(round(float(radius), 1), int(bool(stroke)), int(bool(fill))),
                )
            return orig_round_rect(x, y, width, height, radius, stroke=stroke, fill=fill)

        def _tracked_line(x1, y1, x2, y2):
            cur = getattr(c, "_dossier_ledger", None)
            if cur is not None:
                cur.record_geom_op(
                    "line",
                    [_xform_pt(c, float(x1), float(y1)), _xform_pt(c, float(x2), float(y2))],
                )
            return orig_line(x1, y1, x2, y2)

        def _tracked_circle(x_cen, y_cen, r, stroke=1, fill=0):
            cur = getattr(c, "_dossier_ledger", None)
            if cur is not None and (stroke or fill):
                xc, yc, rv = float(x_cen), float(y_cen), float(r)
                cur.record_geom_op(
                    "circle",
                    [_xform_pt(c, xc - rv, yc - rv), _xform_pt(c, xc + rv, yc + rv)],
                    extra=(int(bool(stroke)), int(bool(fill))),
                )
            c._dossier_in_circle = True
            try:
                return orig_circle(x_cen, y_cen, r, stroke=stroke, fill=fill)
            finally:
                c._dossier_in_circle = False

        def _tracked_ellipse(x1, y1, x2, y2, stroke=1, fill=0):
            if not getattr(c, "_dossier_in_circle", False):
                cur = getattr(c, "_dossier_ledger", None)
                if cur is not None and (stroke or fill):
                    cur.record_geom_op(
                        "ellipse",
                        [_xform_pt(c, float(x1), float(y1)), _xform_pt(c, float(x2), float(y2))],
                        extra=(int(bool(stroke)), int(bool(fill))),
                    )
            return orig_ellipse(x1, y1, x2, y2, stroke=stroke, fill=fill)

        def _tracked_arc(x1, y1, x2, y2, startAng=0, extent=90):
            cur = getattr(c, "_dossier_ledger", None)
            if cur is not None:
                cur.record_geom_op(
                    "arc",
                    [_xform_pt(c, float(x1), float(y1)), _xform_pt(c, float(x2), float(y2))],
                    extra=(round(float(startAng), 1), round(float(extent), 1)),
                )
            return orig_arc(x1, y1, x2, y2, startAng=startAng, extent=extent)

        def _tracked_draw_path(aPath, stroke=1, fill=0, fillMode=None):
            cur = getattr(c, "_dossier_ledger", None)
            if cur is not None and (stroke or fill):
                try:
                    raw_code = str(aPath.getCode())
                    pts = [_xform_pt(c, float(mx), float(my)) for mx, my in _PATH_COORD_RE.findall(raw_code)]
                    if pts:
                        cur.record_geom_op("path", pts, extra=(int(bool(stroke)), int(bool(fill))))
                except Exception:
                    pass
            return orig_draw_path(aPath, stroke=stroke, fill=fill, fillMode=fillMode)

        c.showPage = _tracked_show_page
        c.rect = _tracked_rect
        c.roundRect = _tracked_round_rect
        c.line = _tracked_line
        c.circle = _tracked_circle
        c.ellipse = _tracked_ellipse
        c.arc = _tracked_arc
        c.drawPath = _tracked_draw_path
        c._dossier_showpage_hooked = True
    return led


def get_ledger(c) -> DrawBoxLedger | None:
    return getattr(c, "_dossier_ledger", None)


def get_last_ledger() -> DrawBoxLedger | None:
    return getattr(_LEDGER_TLS, "last_ledger", None)


def register_region(c, name: str, rect: tuple[float, float, float, float]) -> None:
    led = get_ledger(c)
    if led is not None:
        led.register_region(name, rect)


def record_cross_ref(c, ref_kind: str, target_sheet: str, label: str = "") -> None:
    led = get_ledger(c)
    if led is not None:
        led.record_cross_ref(ref_kind, target_sheet, label=label)


# ---------------------------------------------------------------------------
# 4. Tracked Text Primitives (Exact Width / Shrink / Wrap)
# ---------------------------------------------------------------------------
def _text_box(text: str, x: float, y: float, font_name: str, font_size: float, align: str = "left") -> tuple[float, float, float, float]:
    w = pdfmetrics.stringWidth(str(text or ""), font_name, font_size)
    if align == "center":
        x0, x1 = x - w * 0.5, x + w * 0.5
    elif align == "right":
        x0, x1 = x - w, x
    else:
        x0, x1 = x, x + w
    y0 = y - 0.16 * font_size
    y1 = y + 0.76 * font_size
    return x0, y0, x1, y1


def wrap_text_exact(text: str, font_name: str, font_size: float, max_w: float, max_lines: int = 4) -> list[str]:
    """Word-wrap text using exact ReportLab `stringWidth` metrics (never exceeds `max_w`)."""
    raw = str(text or "").strip()
    if not raw:
        return []
    words = raw.split()
    lines: list[str] = []
    cur = ""
    for w in words:
        cand = f"{cur} {w}".strip() if cur else w
        if pdfmetrics.stringWidth(cand, font_name, font_size) <= max_w:
            cur = cand
            continue
        if cur:
            lines.append(cur)
            if len(lines) >= max_lines:
                break
            cur = w
        else:
            # Single token wider than max_w: hard-split cleanly
            part = w
            while len(part) > 1 and pdfmetrics.stringWidth(part + "…", font_name, font_size) > max_w:
                part = part[:-1]
            lines.append(part + ("…" if len(part) < len(w) else ""))
            cur = ""
            if len(lines) >= max_lines:
                break
    if cur and len(lines) < max_lines:
        lines.append(cur)
    elif cur and len(lines) == max_lines and lines:
        last = lines[-1]
        while len(last) > 1 and pdfmetrics.stringWidth(last + "…", font_name, font_size) > max_w:
            last = last[:-1]
        lines[-1] = last.rstrip() + "…"
    return lines[:max_lines]


def shrink_to_fit(text: str, font_name: str, start_size: float, max_w: float, min_size: float = 4.6) -> tuple[str, float]:
    """Shrink font size until `text` fits `max_w`; truncate with ellipsis only below `min_size`."""
    s = str(text or "")
    fs = float(start_size)
    while fs > min_size and pdfmetrics.stringWidth(s, font_name, fs) > max_w:
        fs = round(fs - 0.2, 2)
    if pdfmetrics.stringWidth(s, font_name, fs) > max_w:
        trimmed = s
        while len(trimmed) > 1 and pdfmetrics.stringWidth(trimmed + "…", font_name, fs) > max_w:
            trimmed = trimmed[:-1]
        s = trimmed.rstrip() + "…"
    return s, fs


def draw_text(
    c,
    x: float,
    y: float,
    text: str,
    font_name: str,
    font_size: float,
    *,
    color_hex: str = Palette.INK,
    region: str = "work",
    clip_rect: tuple[float, float, float, float] | None = None,
    group_id: str | None = None,
    max_w: float | None = None,
    auto_shrink: bool = False,
) -> tuple[float, float, float, float]:
    s = str(text or "")
    fs = float(font_size)
    if max_w is not None and auto_shrink:
        s, fs = shrink_to_fit(s, font_name, fs, max_w)
    c.setFillColor(colors.HexColor(color_hex))
    c.setFont(font_name, fs)
    c.drawString(x, y, s)
    box = _text_box(s, x, y, font_name, fs, "left")
    led = get_ledger(c)
    if led is not None:
        led.record_text(s, *box, region=region, clip_rect=clip_rect, group_id=group_id)
    return box


def draw_centred_text(
    c,
    cx: float,
    y: float,
    text: str,
    font_name: str,
    font_size: float,
    *,
    color_hex: str = Palette.INK,
    region: str = "work",
    clip_rect: tuple[float, float, float, float] | None = None,
    group_id: str | None = None,
    max_w: float | None = None,
    auto_shrink: bool = False,
) -> tuple[float, float, float, float]:
    s = str(text or "")
    fs = float(font_size)
    if max_w is not None and auto_shrink:
        s, fs = shrink_to_fit(s, font_name, fs, max_w)
    c.setFillColor(colors.HexColor(color_hex))
    c.setFont(font_name, fs)
    c.drawCentredString(cx, y, s)
    box = _text_box(s, cx, y, font_name, fs, "center")
    led = get_ledger(c)
    if led is not None:
        led.record_text(s, *box, region=region, clip_rect=clip_rect, group_id=group_id)
    return box


def draw_right_text(
    c,
    rx: float,
    y: float,
    text: str,
    font_name: str,
    font_size: float,
    *,
    color_hex: str = Palette.INK,
    region: str = "work",
    clip_rect: tuple[float, float, float, float] | None = None,
    group_id: str | None = None,
    max_w: float | None = None,
    auto_shrink: bool = False,
) -> tuple[float, float, float, float]:
    s = str(text or "")
    fs = float(font_size)
    if max_w is not None and auto_shrink:
        s, fs = shrink_to_fit(s, font_name, fs, max_w)
    c.setFillColor(colors.HexColor(color_hex))
    c.setFont(font_name, fs)
    c.drawRightString(rx, y, s)
    box = _text_box(s, rx, y, font_name, fs, "right")
    led = get_ledger(c)
    if led is not None:
        led.record_text(s, *box, region=region, clip_rect=clip_rect, group_id=group_id)
    return box


# ---------------------------------------------------------------------------
# 5. Unified 60mm Right-Hand Title Block & Cover Sheet
# ---------------------------------------------------------------------------
def draw_unified_title_block(
    c,
    spec: dict[str, Any],
    meta: SheetMeta,
    f_reg: str,
    f_bld: str,
    *,
    company_dir: str | None = None,
) -> None:
    """Draw standardized A3 Landscape outer frame + 60mm 7-zone right-hand Vietnamese title block."""
    led = get_ledger(c)
    if led is not None:
        led.set_page_code(meta.code)

    brand = dict(meta.brand_config or load_brand_config(company_dir=company_dir, spec=spec))
    site = spec.get("site") or {}
    W = int(round(float(site.get("width_mm") or 5000)))
    D = int(round(float(site.get("depth_mm") or 15000)))
    occ_cnt = len([s for s in (spec.get("storeys") or []) if not s.get("is_roof")])

    c.saveState()
    # Outer & inner border frames
    c.setStrokeColor(colors.HexColor(Palette.INK))
    c.setLineWidth(PenWeights.FRAME_OUTER)
    c.rect(FRAME_X0 - 4.0, FRAME_Y0 - 4.0, FRAME_W + 8.0, FRAME_H + 8.0, fill=0, stroke=1)
    c.setLineWidth(PenWeights.FRAME_INNER)
    c.rect(FRAME_X0, FRAME_Y0, FRAME_W, FRAME_H, fill=0, stroke=1)

    # Title block vertical divider at TB_X0
    c.setLineWidth(1.05)
    c.line(TB_X0, FRAME_Y0, TB_X0, FRAME_Y1)

    # 7-Zone vertical boundaries from top (FRAME_Y1 = 827.72) to bottom (FRAME_Y0 = 14.17)
    y_z1_bot = FRAME_Y1 - 74.0     # Brand Header (74pt)
    y_z2_bot = y_z1_bot - 144.0    # Project & Item Info (144pt)
    y_z3_bot = y_z2_bot - 110.0    # Drawing Title Red Bold (110pt)
    y_z4_bot = y_z3_bot - 122.0    # Spec Notes & Unit (122pt)
    y_z5_bot = y_z4_bot - 92.0     # 4-Level Signoff Matrix (92pt)
    y_z6_bot = y_z5_bot - 142.0    # 2x4 Metadata Grid + Sheet No (142pt)
    # Zone 7: Revisions fills y_z6_bot down to FRAME_Y0 (~129pt)

    c.setStrokeColor(colors.HexColor("#334155"))
    c.setLineWidth(0.65)
    for yl in (y_z1_bot, y_z2_bot, y_z3_bot, y_z4_bot, y_z5_bot, y_z6_bot):
        c.line(TB_X0, yl, TB_X1, yl)

    inner_w = TB_WIDTH - 12.0
    tx_l = TB_X0 + 6.0
    tx_c = TB_X0 + TB_WIDTH * 0.5

    # --- ZONE 1: Brand Header ---
    z1_clip = (TB_X0, y_z1_bot, TB_X1, FRAME_Y1)
    c.setFillColor(colors.HexColor(Palette.SURFACE_BLUE if meta.approval_status == "APPROVED" else Palette.SURFACE_LIGHT))
    c.rect(TB_X0 + 0.5, y_z1_bot + 0.5, TB_WIDTH - 1.0, (FRAME_Y1 - y_z1_bot) - 1.0, fill=1, stroke=0)
    draw_centred_text(
        c, tx_c, FRAME_Y1 - 22.0, brand["brand_name"], f_bld, 9.6,
        color_hex=Palette.ACCENT_BLUE, region="title_block", clip_rect=z1_clip, max_w=inner_w, auto_shrink=True,
    )
    draw_centred_text(
        c, tx_c, FRAME_Y1 - 38.0, brand["brand_tagline"], f_bld, 6.6,
        color_hex=Palette.INK, region="title_block", clip_rect=z1_clip, max_w=inner_w, auto_shrink=True,
    )
    draw_centred_text(
        c, tx_c, FRAME_Y1 - 54.0, brand["brand_contact"], f_reg, 6.0,
        color_hex=Palette.INK_MUTED, region="title_block", clip_rect=z1_clip, max_w=inner_w, auto_shrink=True,
    )

    # --- ZONE 2: Project & Discipline Info ---
    z2_clip = (TB_X0, y_z2_bot, TB_X1, y_z1_bot)
    draw_text(
        c, tx_l, y_z1_bot - 14.0, "CÔNG TRÌNH:", f_bld, 6.6,
        color_hex=Palette.INK_MUTED, region="title_block", clip_rect=z2_clip,
    )
    proj_name = str(spec.get("name") or "CÔNG TRÌNH KIẾN TRÚC").upper()
    p_lines = wrap_text_exact(proj_name, f_bld, 8.0, inner_w, max_lines=3)
    for li, pl in enumerate(p_lines):
        draw_text(
            c, tx_l, y_z1_bot - 28.0 - li * 11.5, pl, f_bld, 8.0,
            color_hex=Palette.INK, region="title_block", clip_rect=z2_clip,
        )
    owner = str(spec.get("owner") or spec.get("client_name") or "Chủ đầu tư OpenBIM")
    addr = str((site.get("address") if isinstance(site, dict) else "") or spec.get("address") or "Việt Nam")
    pid = str(spec.get("project_id") or "ARCH-001")
    meta_rows_z2 = [
        f"Chủ đầu tư: {owner}",
        f"Địa điểm: {addr}",
        f"Mã hồ sơ: {pid}",
        f"Hạng mục: {meta.discipline}",
        f"Quy mô: {occ_cnt} tầng · {W}×{D} mm",
    ]
    for mi, mr in enumerate(meta_rows_z2):
        draw_text(
            c, tx_l, y_z1_bot - 70.0 - mi * 13.5, mr, f_reg, 6.4,
            color_hex=Palette.INK, region="title_block", clip_rect=z2_clip, max_w=inner_w, auto_shrink=True,
        )

    # --- ZONE 3: Drawing Title (Red Bold) ---
    z3_clip = (TB_X0, y_z3_bot, TB_X1, y_z2_bot)
    draw_text(
        c, tx_l, y_z2_bot - 14.0, "TÊN BẢN VẼ:", f_bld, 6.6,
        color_hex=Palette.INK_MUTED, region="title_block", clip_rect=z3_clip,
    )
    t_lines: list[str] = []
    for raw_part in str(meta.title or "").upper().split("\n"):
        t_lines.extend(wrap_text_exact(raw_part.strip(), f_bld, 8.6, inner_w, max_lines=3))
    t_lines = t_lines[:5]
    line_step = 13.5 if len(t_lines) <= 4 else 11.5
    t_fs = 8.6 if len(t_lines) <= 4 else 7.6
    for ti, tl in enumerate(t_lines):
        draw_text(
            c, tx_l, y_z2_bot - 31.0 - ti * line_step, tl, f_bld, t_fs,
            color_hex=Palette.ACCENT_RED, region="title_block", clip_rect=z3_clip, max_w=inner_w, auto_shrink=True,
        )

    # --- ZONE 4: Short Spec Notes & Units ---
    z4_clip = (TB_X0, y_z4_bot, TB_X1, y_z3_bot)
    draw_text(
        c, tx_l, y_z3_bot - 14.0, "THÔNG SỐ KỸ THUẬT & GHI CHÚ:", f_bld, 6.3,
        color_hex=Palette.INK_MUTED, region="title_block", clip_rect=z4_clip, max_w=inner_w, auto_shrink=True,
    )
    notes_list = list(meta.spec_notes or [])
    if not notes_list:
        notes_list = [
            "• Đơn vị kích thước: milimét (mm).",
            "• Cao độ: mét (m), ±0.000 nền tầng 1.",
            "• Kiểm tra hiện trường trước thi công.",
            f"• Đồng bộ DesignSpec -> IFC4 ({spec.get('revision', 'rev1')}).",
        ]
    note_y = y_z3_bot - 29.0
    for n_raw in notes_list[:6]:
        for nl in wrap_text_exact(str(n_raw), f_reg, 6.0, inner_w, max_lines=2):
            if note_y < y_z4_bot + 6.0:
                break
            draw_text(
                c, tx_l, note_y, nl, f_reg, 6.0,
                color_hex=Palette.INK, region="title_block", clip_rect=z4_clip, max_w=inner_w, auto_shrink=True,
            )
            note_y -= 11.5

    # --- ZONE 5: 4-Level Signoff Matrix ---
    z5_clip = (TB_X0, y_z5_bot, TB_X1, y_z4_bot)
    col_mid = TB_X0 + 82.0
    c.line(col_mid, y_z5_bot, col_mid, y_z4_bot)
    row_h5 = (y_z4_bot - y_z5_bot) / 4.0
    sign_roles = (
        ("Thiết kế", brand["designer_default"]),
        ("Vẽ", brand["drafter_default"]),
        ("Kiểm tra", brand["checker_default"]),
        ("Duyệt", brand["approver_default"]),
    )
    for ri, (role_lbl, person_lbl) in enumerate(sign_roles):
        ry_top = y_z4_bot - ri * row_h5
        ry_bot = ry_top - row_h5
        if ri > 0:
            c.line(TB_X0, ry_top, TB_X1, ry_top)
        cell_l = (TB_X0, ry_bot, col_mid, ry_top)
        cell_r = (col_mid, ry_bot, TB_X1, ry_top)
        draw_text(
            c, TB_X0 + 5.0, ry_bot + 7.5, role_lbl, f_bld, 6.3,
            color_hex=Palette.INK, region="title_block", clip_rect=cell_l, max_w=72.0, auto_shrink=True,
        )
        draw_text(
            c, col_mid + 5.0, ry_bot + 7.5, person_lbl, f_reg, 5.9,
            color_hex=Palette.INK_MUTED, region="title_block", clip_rect=cell_r, max_w=(TB_X1 - col_mid - 8.0), auto_shrink=True,
        )

    # --- ZONE 6: 2x4 Metadata Grid (Scale, Date, Format, Page X/N, Sheet Code, Stage) ---
    r6_1 = y_z5_bot - 30.0
    r6_2 = r6_1 - 30.0
    r6_3 = r6_2 - 48.0
    c.line(col_mid, r6_2, col_mid, y_z5_bot)
    c.line(col_mid, y_z6_bot, col_mid, r6_3)
    for ry in (r6_1, r6_2, r6_3):
        c.line(TB_X0, ry, TB_X1, ry)

    d_str = meta.doc_date or datetime.date.today().strftime("%d/%m/%Y")
    # Row 1: TỈ LỆ | NGÀY
    draw_text(c, TB_X0 + 5.0, y_z5_bot - 11.0, "TỈ LỆ:", f_bld, 5.8, color_hex=Palette.INK_MUTED, region="title_block", clip_rect=(TB_X0, r6_1, col_mid, y_z5_bot))
    draw_centred_text(c, TB_X0 + 41.0, r6_1 + 6.0, meta.scale_str, f_bld, 7.6, color_hex=Palette.INK, region="title_block", clip_rect=(TB_X0, r6_1, col_mid, y_z5_bot), max_w=72.0, auto_shrink=True)
    draw_text(c, col_mid + 5.0, y_z5_bot - 11.0, "NGÀY:", f_bld, 5.8, color_hex=Palette.INK_MUTED, region="title_block", clip_rect=(col_mid, r6_1, TB_X1, y_z5_bot))
    draw_centred_text(c, col_mid + (TB_X1 - col_mid) * 0.5, r6_1 + 6.0, d_str, f_reg, 7.0, color_hex=Palette.INK, region="title_block", clip_rect=(col_mid, r6_1, TB_X1, y_z5_bot), max_w=(TB_X1 - col_mid - 8.0), auto_shrink=True)

    # Row 2: KHỔ GIẤY | TỜ SỐ
    draw_text(c, TB_X0 + 5.0, r6_1 - 11.0, "KHỔ GIẤY:", f_bld, 5.8, color_hex=Palette.INK_MUTED, region="title_block", clip_rect=(TB_X0, r6_2, col_mid, r6_1))
    draw_centred_text(c, TB_X0 + 41.0, r6_2 + 6.0, "A3 ngang", f_bld, 7.2, color_hex=Palette.INK, region="title_block", clip_rect=(TB_X0, r6_2, col_mid, r6_1))
    draw_text(c, col_mid + 5.0, r6_1 - 11.0, "TỜ SỐ:", f_bld, 5.8, color_hex=Palette.INK_MUTED, region="title_block", clip_rect=(col_mid, r6_2, TB_X1, r6_1))
    page_str = f"{max(1, int(meta.sheet_index))}/{max(1, int(meta.total_sheets))}"
    draw_centred_text(c, col_mid + (TB_X1 - col_mid) * 0.5, r6_2 + 6.0, page_str, f_bld, 8.2, color_hex=Palette.ACCENT_RED, region="title_block", clip_rect=(col_mid, r6_2, TB_X1, r6_1), max_w=(TB_X1 - col_mid - 8.0), auto_shrink=True)

    # Row 3: BẢN VẼ SỐ (Full Span, Red Large — One Canonical Sheet Code Per Page)
    z6_code_clip = (TB_X0, r6_3, TB_X1, r6_2)
    draw_text(c, TB_X0 + 5.0, r6_2 - 11.0, "BẢN VẼ SỐ:", f_bld, 6.0, color_hex=Palette.INK_MUTED, region="title_block", clip_rect=z6_code_clip)
    code_disp = meta.code
    draw_centred_text(
        c, tx_c, r6_3 + 12.0, code_disp, f_bld, 15.0 if len(code_disp) <= 9 else 11.5,
        color_hex=Palette.ACCENT_RED, region="title_block", clip_rect=z6_code_clip, max_w=inner_w, auto_shrink=True,
    )

    # Row 4: GIAI ĐOẠN | TRẠNG THÁI
    draw_text(c, TB_X0 + 5.0, r6_3 - 11.0, "GIAI ĐOẠN:", f_bld, 5.8, color_hex=Palette.INK_MUTED, region="title_block", clip_rect=(TB_X0, y_z6_bot, col_mid, r6_3))
    draw_centred_text(c, TB_X0 + 41.0, y_z6_bot + 7.0, meta.stage, f_bld, 6.8, color_hex=Palette.INK, region="title_block", clip_rect=(TB_X0, y_z6_bot, col_mid, r6_3), max_w=72.0, auto_shrink=True)
    draw_text(c, col_mid + 5.0, r6_3 - 11.0, "TRẠNG THÁI:", f_bld, 5.8, color_hex=Palette.INK_MUTED, region="title_block", clip_rect=(col_mid, y_z6_bot, TB_X1, r6_3))
    st_lbl = "ĐÃ DUYỆT" if meta.approval_status == "APPROVED" else "SƠ BỘ"
    st_col = Palette.ACCENT_TEAL if meta.approval_status == "APPROVED" else Palette.ACCENT_AMBER
    draw_centred_text(c, col_mid + (TB_X1 - col_mid) * 0.5, y_z6_bot + 7.0, st_lbl, f_bld, 7.0, color_hex=st_col, region="title_block", clip_rect=(col_mid, y_z6_bot, TB_X1, r6_3))

    # --- ZONE 7: Revision Table ---
    rev_hdr_y = y_z6_bot - 16.0
    c.line(TB_X0, rev_hdr_y, TB_X1, rev_hdr_y)
    c_rev_1 = TB_X0 + 26.0
    c_rev_2 = TB_X0 + 76.0
    c.line(c_rev_1, FRAME_Y0, c_rev_1, y_z6_bot)
    c.line(c_rev_2, FRAME_Y0, c_rev_2, y_z6_bot)
    draw_centred_text(c, (TB_X0 + c_rev_1) * 0.5, rev_hdr_y + 4.5, "LẦN", f_bld, 5.6, color_hex=Palette.INK, region="title_block", clip_rect=(TB_X0, rev_hdr_y, c_rev_1, y_z6_bot))
    draw_centred_text(c, (c_rev_1 + c_rev_2) * 0.5, rev_hdr_y + 4.5, "NGÀY", f_bld, 5.6, color_hex=Palette.INK, region="title_block", clip_rect=(c_rev_1, rev_hdr_y, c_rev_2, y_z6_bot))
    draw_centred_text(c, (c_rev_2 + TB_X1) * 0.5, rev_hdr_y + 4.5, "NỘI DUNG SỬA ĐỔI", f_bld, 5.6, color_hex=Palette.INK, region="title_block", clip_rect=(c_rev_2, rev_hdr_y, TB_X1, y_z6_bot))

    revs = list(meta.rev_rows or [("01", d_str, "Phát hành hồ sơ BIM")])
    row_h7 = (rev_hdr_y - FRAME_Y0) / 4.0
    for r_idx in range(4):
        ry_b = rev_hdr_y - (r_idx + 1) * row_h7
        if r_idx < 3:
            c.line(TB_X0, ry_b, TB_X1, ry_b)
        if r_idx < len(revs):
            rv_no, rv_dt, rv_txt = revs[r_idx]
            draw_centred_text(c, (TB_X0 + c_rev_1) * 0.5, ry_b + 8.0, str(rv_no), f_reg, 5.6, region="title_block", clip_rect=(TB_X0, ry_b, c_rev_1, ry_b + row_h7), max_w=22.0, auto_shrink=True)
            draw_centred_text(c, (c_rev_1 + c_rev_2) * 0.5, ry_b + 8.0, str(rv_dt), f_reg, 5.4, region="title_block", clip_rect=(c_rev_1, ry_b, c_rev_2, ry_b + row_h7), max_w=46.0, auto_shrink=True)
            draw_text(c, c_rev_2 + 4.0, ry_b + 8.0, str(rv_txt), f_reg, 5.4, region="title_block", clip_rect=(c_rev_2, ry_b, TB_X1, ry_b + row_h7), max_w=(TB_X1 - c_rev_2 - 7.0), auto_shrink=True)

    c.restoreState()


def title_block_page_num_rect() -> tuple[float, float, float, float, float, float]:
    """Return `(patch_x, patch_y, patch_w, patch_h, text_cx, text_y)` for `TỜ SỐ` cell."""
    y_z1_bot = FRAME_Y1 - 74.0
    y_z2_bot = y_z1_bot - 144.0
    y_z3_bot = y_z2_bot - 110.0
    y_z4_bot = y_z3_bot - 122.0
    y_z5_bot = y_z4_bot - 92.0
    r6_1 = y_z5_bot - 30.0
    r6_2 = r6_1 - 30.0
    col_mid = TB_X0 + 82.0
    patch_x = col_mid + 1.5
    patch_y = r6_2 + 1.2
    patch_w = (TB_X1 - col_mid) - 3.0
    patch_h = (r6_1 - r6_2) - 13.5
    text_cx = col_mid + (TB_X1 - col_mid) * 0.5
    text_y = r6_2 + 6.0
    return (patch_x, patch_y, patch_w, patch_h, text_cx, text_y)


def draw_section_cover_sheet_unified(
    c,
    spec: dict[str, Any],
    code: str,
    section_title: str,
    toc_rows: list[tuple[str, str]],
    f_reg: str,
    f_bld: str,
    *,
    show_page: bool = True,
    sheet_index: int = 1,
    total_sheets: int = 1,
    subtitle: str = "",
    company_dir: str | None = None,
) -> None:
    """Render an A3 Landscape section divider cover sheet with multi-column TOC and DrawBoxLedger tracking."""
    led = get_ledger(c)
    if led is not None:
        led.set_page_code(code)

    brand = load_brand_config(company_dir=company_dir, spec=spec)
    c.saveState()
    c.setStrokeColor(colors.HexColor(Palette.INK))
    c.setLineWidth(PenWeights.FRAME_OUTER)
    c.rect(FRAME_X0 - 4.0, FRAME_Y0 - 4.0, FRAME_W + 8.0, FRAME_H + 8.0, fill=0, stroke=1)
    c.setLineWidth(PenWeights.FRAME_INNER)
    c.rect(FRAME_X0, FRAME_Y0, FRAME_W, FRAME_H, fill=0, stroke=1)

    cov_clip = (FRAME_X0, FRAME_Y0, FRAME_X1, FRAME_Y1)
    # Top brand strip
    c.setFillColor(colors.HexColor(Palette.SURFACE_HEADER))
    c.rect(FRAME_X0, FRAME_Y1 - 44.0, FRAME_W, 44.0, fill=1, stroke=0)
    draw_text(
        c, FRAME_X0 + 18.0, FRAME_Y1 - 27.0, f"{brand['brand_name']}  ·  {brand['brand_tagline']}",
        f_bld, 10.5, color_hex="#FFFFFF", region="cover", clip_rect=cov_clip,
    )
    draw_right_text(
        c, FRAME_X1 - 18.0, FRAME_Y1 - 27.0, f"{code}  |  TỜ {sheet_index}/{total_sheets}",
        f_bld, 10.5, color_hex="#FDE68A", region="cover", clip_rect=cov_clip,
    )

    # Full-width horizontal banner
    band_y = 515.0 if len(toc_rows) > 18 else 380.0
    c.setFillColor(colors.HexColor(Palette.INK))
    c.rect(FRAME_X0, band_y, FRAME_W, 24.0, fill=1, stroke=0)

    title_s, title_fs = shrink_to_fit(section_title, f_bld, 22.0, FRAME_W - 140.0, min_size=14.0)
    tw = pdfmetrics.stringWidth(title_s, f_bld, title_fs) + 34.0
    box_x = FRAME_X1 - 40.0 - tw
    c.setFillColor(colors.white)
    c.rect(box_x, band_y - 6.0, tw, 36.0, fill=1, stroke=0)
    draw_text(c, box_x + 17.0, band_y + 4.0, title_s, f_bld, title_fs, color_hex=Palette.ACCENT_RED, region="cover", clip_rect=cov_clip)

    if subtitle:
        draw_text(c, FRAME_X0 + 18.0, band_y + 34.0, subtitle, f_reg, 8.8, color_hex=Palette.INK_MUTED, region="cover", clip_rect=cov_clip, max_w=FRAME_W - 36.0, auto_shrink=True)

    # Multi-column TOC below banner (max 3 columns)
    avail_h = band_y - FRAME_Y0 - 68.0
    row_h = 17.0
    max_rows_per_col = max(6, int((avail_h - 40.0) // row_h))
    n_cols = 1 if len(toc_rows) <= max_rows_per_col else (2 if len(toc_rows) <= max_rows_per_col * 2 else 3)
    per_col = math.ceil(len(toc_rows) / n_cols)
    if per_col > max_rows_per_col:
        row_h = max(12.5, (avail_h - 38.0) / per_col)

    gap = 18.0
    col_w = min(420.0, (FRAME_W - 48.0 - (n_cols - 1) * gap) / n_cols)
    total_w = n_cols * col_w + (n_cols - 1) * gap
    start_x = FRAME_X0 + (FRAME_W - total_w) * 0.5
    top_y = band_y - 32.0

    for ci in range(n_cols):
        chunk = toc_rows[ci * per_col : (ci + 1) * per_col]
        if not chunk:
            continue
        cx = start_x + ci * (col_w + gap)
        c.setFillColor(colors.HexColor("#E2E8F0"))
        c.setStrokeColor(colors.HexColor("#334155"))
        c.setLineWidth(0.7)
        c.rect(cx, top_y, col_w, 20.0, fill=1, stroke=1)
        draw_centred_text(
            c, cx + col_w * 0.5, top_y + 6.5, f"DANH MỤC BẢN VẼ ({ci + 1}/{n_cols})",
            f_bld, 7.6, color_hex=Palette.INK, region="cover", clip_rect=(cx, top_y, cx + col_w, top_y + 20.0),
        )

        hdr_y = top_y - 17.0
        c.setFillColor(colors.HexColor(Palette.SURFACE_LIGHT))
        c.rect(cx, hdr_y, col_w, 17.0, fill=1, stroke=1)
        code_col_w = 72.0
        c.line(cx + code_col_w, hdr_y, cx + code_col_w, hdr_y + 17.0)
        draw_centred_text(c, cx + code_col_w * 0.5, hdr_y + 5.0, "SỐ HIỆU", f_bld, 6.8, region="cover", clip_rect=(cx, hdr_y, cx + code_col_w, hdr_y + 17.0))
        draw_text(c, cx + code_col_w + 6.0, hdr_y + 5.0, "TÊN BẢN VẼ", f_bld, 6.8, region="cover", clip_rect=(cx + code_col_w, hdr_y, cx + col_w, hdr_y + 17.0))

        for ri, (scode, stitle) in enumerate(chunk):
            ry = hdr_y - (ri + 1) * row_h
            c.setFillColor(colors.white if ri % 2 == 0 else colors.HexColor(Palette.SURFACE_LIGHT))
            c.rect(cx, ry, col_w, row_h, fill=1, stroke=1)
            c.line(cx + code_col_w, ry, cx + code_col_w, ry + row_h)
            fs_row = min(6.8, row_h * 0.48)
            draw_centred_text(
                c, cx + code_col_w * 0.5, ry + row_h * 0.28, scode, f_bld, fs_row,
                color_hex=Palette.ACCENT_RED, region="cover", clip_rect=(cx, ry, cx + code_col_w, ry + row_h), max_w=code_col_w - 6.0, auto_shrink=True,
            )
            draw_text(
                c, cx + code_col_w + 6.0, ry + row_h * 0.28, stitle, f_reg, fs_row,
                color_hex=Palette.INK, region="cover", clip_rect=(cx + code_col_w, ry, cx + col_w, ry + row_h), max_w=col_w - code_col_w - 10.0, auto_shrink=True,
            )

    draw_text(
        c, FRAME_X0 + 18.0, FRAME_Y0 + 10.0,
        f"Công trình: {spec.get('name', 'AI Architect')}  ·  Mã hồ sơ: {spec.get('project_id', 'ARCH-001')}  ·  Tập bản vẽ: {code}",
        f_reg, 7.2, color_hex=Palette.INK_MUTED, region="cover", clip_rect=cov_clip, max_w=FRAME_W - 36.0, auto_shrink=True,
    )
    c.restoreState()
    if show_page:
        c.showPage()


# ---------------------------------------------------------------------------
# 6. SmartTagPlacer — Global 2D AABB Obstacle-Aware Label Placer
# ---------------------------------------------------------------------------
class SmartTagPlacer:
    """Collision-free 2D tag/label placer registering walls, columns, bubbles, dims & prior tags as obstacles."""

    def __init__(self, bounds: tuple[float, float, float, float] | None = None) -> None:
        self.bounds: tuple[float, float, float, float] = bounds or (WORK_X0, WORK_Y0, WORK_X1, WORK_Y1)
        self.obstacles: list[tuple[float, float, float, float]] = []
        self.placed: list[tuple[float, float, float, float]] = []

    def register_obstacle(self, x0: float, y0: float, x1: float, y1: float, pad: float = 1.0) -> None:
        ax0, ax1 = min(x0, x1) - pad, max(x0, x1) + pad
        ay0, ay1 = min(y0, y1) - pad, max(y0, y1) + pad
        self.obstacles.append((ax0, ay0, ax1, ay1))

    def is_free(self, box: tuple[float, float, float, float], *, check_obstacles: bool = True) -> bool:
        x0, y0, x1, y1 = box
        bx0, by0, bx1, by1 = self.bounds
        if x0 < bx0 or x1 > bx1 or y0 < by0 or y1 > by1:
            return False
        for px0, py0, px1, py1 in self.placed:
            if not (x1 <= px0 or x0 >= px1 or y1 <= py0 or y0 >= py1):
                return False
        if check_obstacles:
            for ox0, oy0, ox1, oy1 in self.obstacles:
                if not (x1 <= ox0 or x0 >= ox1 or y1 <= oy0 or y0 >= oy1):
                    return False
        return True

    def place_tag(
        self,
        c,
        ax: float,
        ay: float,
        text: str,
        f_font: str,
        font_size: float = 5.4,
        color_hex: str = Palette.INK,
        leader_hex: str = Palette.GRID,
        prefer_offsets: tuple[tuple[float, float], ...] | None = None,
        draw_bg: bool = True,
        draw_leader: bool = True,
    ) -> tuple[float, float]:
        s = str(text or "").strip()
        w = max(12.0, pdfmetrics.stringWidth(s, f_font, font_size) + 4.0)
        h = font_size + 3.6

        # 8-direction expanding rings (plus caller preferences)
        candidates: list[tuple[float, float]] = list(prefer_offsets or ())
        for dist in (10.0, 20.0, 32.0, 46.0, 64.0, 86.0, 112.0):
            candidates.extend([
                (dist, dist * 0.55),
                (dist, -dist * 0.55 - h),
                (-w - dist, dist * 0.55),
                (-w - dist, -dist * 0.55 - h),
                (-w * 0.5, dist),
                (-w * 0.5, -dist - h),
                (dist * 1.15, 0.0),
                (-w - dist * 1.15, 0.0),
            ])

        chosen: tuple[float, float, tuple[float, float, float, float]] | None = None
        # Pass 1: Free of both placed tags and registered obstacles
        for dx, dy in candidates:
            lx, ly = ax + dx, ay + dy
            cand = (lx - 1.5, ly - 1.2, lx + w + 1.5, ly + h + 1.0)
            if self.is_free(cand, check_obstacles=True):
                chosen = (lx, ly, cand)
                break

        # Pass 2: Free of all previously placed tags (if obstacles fill entire small room)
        if chosen is None:
            for dx, dy in candidates:
                lx, ly = ax + dx, ay + dy
                cand = (lx - 1.5, ly - 1.2, lx + w + 1.5, ly + h + 1.0)
                if self.is_free(cand, check_obstacles=False):
                    chosen = (lx, ly, cand)
                    break

        # Pass 3: Guaranteed non-overlapping slot anywhere inside bounds (grid scan near anchor)
        if chosen is None:
            bx0, by0, bx1, by1 = self.bounds
            best_d2 = 1e18
            step_x = max(16.0, w * 0.6)
            step_y = max(11.0, h + 2.0)
            yy = by0 + 4.0
            while yy + h + 4.0 <= by1:
                xx = bx0 + 4.0
                while xx + w + 4.0 <= bx1:
                    cand = (xx - 1.5, yy - 1.2, xx + w + 1.5, yy + h + 1.0)
                    if self.is_free(cand, check_obstacles=False):
                        d2 = (xx + w * 0.5 - ax) ** 2 + (yy + h * 0.5 - ay) ** 2
                        if d2 < best_d2:
                            best_d2 = d2
                            chosen = (xx, yy, cand)
                    xx += step_x
                yy += step_y

        if chosen is None:
            lx = min(max(self.bounds[0] + 2.0, ax + 8.0), self.bounds[2] - w - 2.0)
            ly = min(max(self.bounds[1] + 2.0, ay + 6.0), self.bounds[3] - h - 2.0)
            chosen = (lx, ly, (lx - 1.5, ly - 1.2, lx + w + 1.5, ly + h + 1.0))

        lx, ly, rect_box = chosen
        self.placed.append(rect_box)

        c.saveState()
        if draw_leader:
            c.setStrokeColor(colors.HexColor(leader_hex))
            c.setLineWidth(PenWeights.LEADER)
            anchor_x = lx if lx >= ax else (lx + w if lx + w <= ax else lx + w * 0.5)
            anchor_y = ly + h * 0.35
            c.line(ax, ay, anchor_x, anchor_y)
            c.setFillColor(colors.HexColor(leader_hex))
            c.circle(ax, ay, 1.2, fill=1, stroke=0)
        if draw_bg:
            c.setFillColor(colors.white)
            c.setStrokeColor(colors.HexColor("#CBD5E1"))
            c.setLineWidth(0.25)
            c.rect(lx - 1.2, ly - 1.0, w, h - 0.5, fill=1, stroke=1)
        draw_text(
            c, lx + 0.8, ly + 1.1, s, f_font, font_size,
            color_hex=color_hex, region="work", clip_rect=self.bounds,
        )
        c.restoreState()
        return lx, ly


# ---------------------------------------------------------------------------
# 7. Callout Primitives & 3-Tier TCVN Dimension Chains
# ---------------------------------------------------------------------------
def draw_view_header(
    c,
    cx: float,
    y: float,
    title: str,
    scale_str: str,
    f_bld: str,
    *,
    f_reg: str | None = None,
    clip_rect: tuple[float, float, float, float] | None = None,
) -> None:
    """Draw uppercase view title + double red underline + red scale subtitle (`TỈ LỆ 1:XX`)."""
    t_up = str(title or "").upper()
    t_s, t_fs = shrink_to_fit(t_up, f_bld, 9.4, 340.0, min_size=6.8)
    tw = pdfmetrics.stringWidth(t_s, f_bld, t_fs)
    c.saveState()
    draw_centred_text(c, cx, y, t_s, f_bld, t_fs, color_hex=Palette.INK, region="work", clip_rect=clip_rect)
    c.setStrokeColor(colors.HexColor(Palette.ACCENT_RED_BRIGHT))
    c.setLineWidth(0.95)
    c.line(cx - tw * 0.5, y - 3.0, cx + tw * 0.5, y - 3.0)
    c.setLineWidth(0.45)
    c.line(cx - tw * 0.5, y - 5.2, cx + tw * 0.5, y - 5.2)
    draw_centred_text(
        c, cx, y - 14.5, f"TỈ LỆ {scale_str}", f_reg or f_bld, 7.2,
        color_hex=Palette.ACCENT_RED, region="work", clip_rect=clip_rect,
    )
    c.restoreState()


def draw_elevation_arrow(c, cx: float, cy: float, angle_deg: float, sheet_code: str, f_bld: str, *, record_ref: bool = True) -> None:
    """Draw standard architectural elevation direction marker pointing toward building facade."""
    if record_ref:
        record_cross_ref(c, "ELEV", sheet_code)
    r = 11.0
    c.saveState()
    c.translate(cx, cy)
    c.rotate(angle_deg)
    c.setFillColor(colors.white)
    c.setStrokeColor(colors.HexColor(Palette.INK))
    c.setLineWidth(0.8)
    c.circle(0, 0, r, fill=1, stroke=1)
    # Filled triangular arrowhead pointing +X
    c.setFillColor(colors.HexColor(Palette.INK))
    p = c.beginPath()
    p.moveTo(r + 6.0, 0.0)
    p.lineTo(r - 2.0, 6.5)
    p.lineTo(r - 2.0, -6.5)
    p.close()
    c.drawPath(p, fill=1, stroke=0)
    c.restoreState()
    draw_centred_text(c, cx, cy - 2.4, sheet_code, f_bld, 5.4, color_hex=Palette.ACCENT_RED, region="work")


def draw_section_cut_line(
    c,
    x1: float,
    y1: float,
    x2: float,
    y2: float,
    label: str,
    sheet_ref: str,
    f_bld: str,
    *,
    record_ref: bool = True,
) -> None:
    """Draw a dashed-dot architectural section cut line with endpoint bubbles (`1 / KT-33`)."""
    if record_ref:
        record_cross_ref(c, "SECTION", sheet_ref, label=label)
    c.saveState()
    c.setStrokeColor(colors.HexColor(Palette.ACCENT_RED_BRIGHT))
    c.setLineWidth(0.95)
    c.setDash([8, 3, 2, 3], 0)
    c.line(x1, y1, x2, y2)
    c.setDash()
    for px, py in ((x1, y1), (x2, y2)):
        c.setFillColor(colors.white)
        c.setStrokeColor(colors.HexColor(Palette.ACCENT_RED_BRIGHT))
        c.setLineWidth(0.9)
        c.circle(px, py, 9.5, fill=1, stroke=1)
        c.line(px - 9.5, py, px + 9.5, py)
        draw_centred_text(c, px, py + 2.2, label, f_bld, 5.2, color_hex=Palette.ACCENT_RED, region="work")
        draw_centred_text(c, px, py - 6.6, sheet_ref, f_bld, 4.8, color_hex=Palette.INK, region="work")
    c.restoreState()


def draw_detail_callout_box(
    c,
    x: float,
    y: float,
    w: float,
    h: float,
    ref_top: str,
    ref_sheet: str,
    f_bld: str,
    *,
    ref_kind: str = "WC_PLAN_3D",
    record_ref: bool = True,
) -> None:
    """Draw dashed red rounded rectangle callout with cross-sheet reference bubble."""
    if record_ref:
        record_cross_ref(c, ref_kind, ref_sheet, label=ref_top)
    c.saveState()
    c.setStrokeColor(colors.HexColor(Palette.ACCENT_RED_BRIGHT))
    c.setLineWidth(0.85)
    c.setDash(4, 2)
    c.roundRect(x, y, w, h, 4.0, fill=0, stroke=1)
    c.setDash()
    bx, by = x + w + 12.0, y + h - 4.0
    if bx + 12.0 > WORK_X1:
        bx = x - 12.0
    c.line(x + w if bx > x else x, y + h - 4.0, bx, by)
    c.setFillColor(colors.white)
    c.circle(bx, by, 10.0, fill=1, stroke=1)
    c.line(bx - 10.0, by, bx + 10.0, by)
    draw_centred_text(c, bx, by + 2.2, ref_top, f_bld, 5.0, color_hex=Palette.ACCENT_RED, region="work")
    draw_centred_text(c, bx, by - 6.5, ref_sheet, f_bld, 4.8, color_hex=Palette.INK, region="work")
    c.restoreState()


def draw_prelim_banner(
    c,
    msg: str,
    f_bld: str,
    *,
    x: float = WORK_X0,
    y: float = WORK_Y1 - 17.0,
    w: float | None = None,
    approved: bool = False,
) -> None:
    bw = min(w or WORK_W, WORK_W)
    c.saveState()
    if approved:
        c.setFillColor(colors.HexColor("#DCFCE7"))
        c.setStrokeColor(colors.HexColor("#15803D"))
        txt_col = "#14532D"
    else:
        c.setFillColor(colors.HexColor(Palette.SURFACE_WARN))
        c.setStrokeColor(colors.HexColor(Palette.ACCENT_RED_BRIGHT))
        txt_col = "#991B1B"
    c.setLineWidth(0.85)
    c.roundRect(x, y, bw, 16.0, 2.5, fill=1, stroke=1)
    draw_text(c, x + 7.0, y + 4.8, msg, f_bld, 6.6, color_hex=txt_col, region="work", max_w=bw - 14.0, auto_shrink=True)
    c.restoreState()


def draw_watermark(c, text: str, f_bld: str, *, cx: float = (WORK_X0 + WORK_X1) * 0.5, cy: float = (WORK_Y0 + WORK_Y1) * 0.5) -> None:
    """Draw a subtle diagonal translucent status watermark (not registered as a text collision obstacle)."""
    c.saveState()
    c.translate(cx, cy)
    c.rotate(24)
    c.setFillColor(colors.Color(0.75, 0.15, 0.15, alpha=0.10))
    c.setFont(f_bld, 30.0)
    c.drawCentredString(0, 0, text)
    c.restoreState()


def draw_3tier_dims_tcvn(
    c,
    ox: float,
    oy: float,
    width_mm: float,
    depth_mm: float,
    sc: float,
    x_axes: list[dict[str, Any]],
    y_axes: list[dict[str, Any]],
    f_reg: str,
    *,
    tier3_x_mm: list[float] | None = None,
    tier3_y_mm: list[float] | None = None,
    placer: SmartTagPlacer | None = None,
) -> None:
    """Draw 3-tier TCVN 5570 dimension chains (Tier 1 overall, Tier 2 grid spans, Tier 3 detail) with stagger."""

    def _draw_chain(coords: list[float], axis: str, line_pos: float, stagger_sign: int = 1) -> None:
        pts = sorted({round(float(v), 1) for v in coords})
        if len(pts) < 2:
            return
        c.saveState()
        c.setStrokeColor(colors.HexColor(Palette.GRID))
        c.setLineWidth(PenWeights.DIM_LINE)
        if axis == "x":
            c.line(ox + pts[0] * sc - 5.0, line_pos, ox + pts[-1] * sc + 5.0, line_pos)
            for p in pts:
                xp = ox + p * sc
                c.line(xp, line_pos - 4.0, xp, line_pos + 4.0)
                c.line(xp - 2.3, line_pos - 2.3, xp + 2.3, line_pos + 2.3)
            last_x1 = -1e9
            stagger_up = False
            for i in range(len(pts) - 1):
                d_mm = int(round(pts[i + 1] - pts[i]))
                if d_mm < 40:
                    continue
                xm = ox + 0.5 * (pts[i] + pts[i + 1]) * sc
                lbl = str(d_mm)
                lw = pdfmetrics.stringWidth(lbl, f_reg, 5.5)
                if xm - lw * 0.5 <= last_x1 + 2.0:
                    stagger_up = not stagger_up
                else:
                    stagger_up = False
                ty = line_pos + (10.5 * stagger_sign if stagger_up else 2.8)
                box = draw_centred_text(c, xm, ty, lbl, f_reg, 5.5, color_hex=Palette.INK, region="work")
                last_x1 = max(last_x1, box[2])
                if placer is not None:
                    placer.register_obstacle(*box)
        else:
            c.line(line_pos, oy + pts[0] * sc - 5.0, line_pos, oy + pts[-1] * sc + 5.0)
            for p in pts:
                yp = oy + p * sc
                c.line(line_pos - 4.0, yp, line_pos + 4.0, yp)
                c.line(line_pos - 2.3, yp - 2.3, line_pos + 2.3, yp + 2.3)
            last_y1 = -1e9
            stagger_out = False
            for i in range(len(pts) - 1):
                d_mm = int(round(pts[i + 1] - pts[i]))
                if d_mm < 40:
                    continue
                ym = oy + 0.5 * (pts[i] + pts[i + 1]) * sc
                lbl = str(d_mm)
                lw = pdfmetrics.stringWidth(lbl, f_reg, 5.5)
                if ym - lw * 0.5 <= last_y1 + 2.0:
                    stagger_out = not stagger_out
                else:
                    stagger_out = False
                tx = line_pos - (10.0 if stagger_out else 3.2)
                c.saveState()
                c.translate(tx, ym)
                c.rotate(90)
                c.setFillColor(colors.HexColor(Palette.INK))
                c.setFont(f_reg, 5.5)
                c.drawCentredString(0, 0, lbl)
                c.restoreState()
                box = (tx - 4.8, ym - lw * 0.5, tx + 1.5, ym + lw * 0.5)
                led = get_ledger(c)
                if led is not None:
                    led.record_text(lbl, *box, region="work")
                last_y1 = max(last_y1, box[3])
                if placer is not None:
                    placer.register_obstacle(*box)
        c.restoreState()

    x_grid = [float(a["coord_mm"]) for a in (x_axes or [])]
    y_grid = [float(a["coord_mm"]) for a in (y_axes or [])]
    # Bottom X tiers (Tier 3 inner, Tier 2 grid, Tier 1 overall)
    if tier3_x_mm:
        _draw_chain(tier3_x_mm, "x", oy - 12.0, stagger_sign=1)
    if len(x_grid) >= 2:
        _draw_chain(x_grid, "x", oy - 26.0, stagger_sign=1)
    _draw_chain([0.0, width_mm], "x", oy - 40.0, stagger_sign=1)

    # Left Y tiers
    if tier3_y_mm:
        _draw_chain(tier3_y_mm, "y", ox - 12.0)
    if len(y_grid) >= 2:
        _draw_chain(y_grid, "y", ox - 26.0)
    _draw_chain([0.0, depth_mm], "y", ox - 40.0)


# ---------------------------------------------------------------------------
# 8. VectorTable, HorizontalBarChart & LegendCard
# ---------------------------------------------------------------------------
@dataclass
class TableColumn:
    header: str
    width: float
    align: str = "left"  # "left" | "center" | "right"


class VectorTable:
    """Auto-wrapping, auto-paginating ReportLab vector table guaranteed free of column overlaps."""

    def __init__(
        self,
        columns: list[TableColumn],
        *,
        font_reg: str,
        font_bld: str,
        font_size: float = 6.4,
        header_bg: str = Palette.SURFACE_HEADER,
        header_fg: str = "#FFFFFF",
        stripe_bg: str = Palette.SURFACE_LIGHT,
        row_pad_y: float = 3.5,
        max_lines_per_cell: int = 4,
        min_row_h: float = 14.5,
    ) -> None:
        self.columns = columns
        self.font_reg = font_reg
        self.font_bld = font_bld
        self.font_size = font_size
        self.header_bg = header_bg
        self.header_fg = header_fg
        self.stripe_bg = stripe_bg
        self.row_pad_y = row_pad_y
        self.max_lines_per_cell = max_lines_per_cell
        self.min_row_h = min_row_h
        self.total_width = sum(col.width for col in columns)

    def _prepare_row(self, row_vals: list[Any], *, is_bold: bool = False) -> tuple[list[list[str]], float]:
        fname = self.font_bld if is_bold else self.font_reg
        wrapped_cells: list[list[str]] = []
        max_lines = 1
        for col, val in zip(self.columns, row_vals):
            txt = "" if val is None else str(val)
            lines = wrap_text_exact(txt, fname, self.font_size, max(12.0, col.width - 7.0), max_lines=self.max_lines_per_cell)
            if not lines and txt:
                lines = [txt]
            wrapped_cells.append(lines or [""])
            max_lines = max(max_lines, len(lines or [""]))
        line_h = self.font_size + 2.4
        row_h = max(self.min_row_h, max_lines * line_h + self.row_pad_y * 2.0)
        return wrapped_cells, row_h

    def draw_header(self, c, x: float, y_top: float) -> float:
        hdr_h = 18.0
        y_bot = y_top - hdr_h
        c.saveState()
        c.setFillColor(colors.HexColor(self.header_bg))
        c.setStrokeColor(colors.HexColor("#334155"))
        c.setLineWidth(PenWeights.TABLE_BORDER)
        c.rect(x, y_bot, self.total_width, hdr_h, fill=1, stroke=1)
        cx = x
        for col in self.columns:
            cell_clip = (cx, y_bot, cx + col.width, y_top)
            c.setStrokeColor(colors.HexColor("#64748B"))
            if cx > x:
                c.line(cx, y_bot, cx, y_top)
            draw_centred_text(
                c, cx + col.width * 0.5, y_bot + 5.5, col.header,
                self.font_bld, min(6.6, self.font_size + 0.2),
                color_hex=self.header_fg, region="work", clip_rect=cell_clip, max_w=col.width - 6.0, auto_shrink=True,
            )
            cx += col.width
        c.restoreState()
        return y_bot

    def draw_rows_fit(
        self,
        c,
        x: float,
        y_top: float,
        y_min: float,
        rows: list[dict[str, Any] | list[Any]],
        *,
        start_idx: int = 0,
    ) -> tuple[float, int]:
        """Draw header + as many rows as fit above `y_min`. Returns `(y_after, next_idx)`."""
        cur_y = self.draw_header(c, x, y_top)
        idx = start_idx
        line_h = self.font_size + 2.4
        c.saveState()
        while idx < len(rows):
            raw = rows[idx]
            if isinstance(raw, dict):
                vals = raw.get("cells") or []
                bg = raw.get("bg") or ("#FFFFFF" if idx % 2 == 0 else self.stripe_bg)
                fg = raw.get("fg") or Palette.INK
                is_bold = bool(raw.get("bold", False))
                cell_colors = raw.get("cell_colors") or {}
            else:
                vals = list(raw)
                bg = "#FFFFFF" if idx % 2 == 0 else self.stripe_bg
                fg = Palette.INK
                is_bold = False
                cell_colors = {}

            wrapped_cells, row_h = self._prepare_row(vals, is_bold=is_bold)
            if cur_y - row_h < y_min:
                break

            y_bot = cur_y - row_h
            c.setFillColor(colors.HexColor(bg))
            c.setStrokeColor(colors.HexColor("#CBD5E1"))
            c.setLineWidth(PenWeights.TABLE_BORDER)
            c.rect(x, y_bot, self.total_width, row_h, fill=1, stroke=1)

            cx = x
            fname = self.font_bld if is_bold else self.font_reg
            for ci, (col, lines) in enumerate(zip(self.columns, wrapped_cells)):
                if ci > 0:
                    c.setStrokeColor(colors.HexColor("#CBD5E1"))
                    c.line(cx, y_bot, cx, cur_y)
                cell_clip = (cx, y_bot, cx + col.width, cur_y)
                txt_col = cell_colors.get(ci, fg)
                y_line = cur_y - self.row_pad_y - self.font_size * 0.88
                for ln in lines:
                    if not ln:
                        y_line -= line_h
                        continue
                    if col.align == "right":
                        draw_right_text(c, cx + col.width - 3.5, y_line, ln, fname, self.font_size, color_hex=txt_col, region="work", clip_rect=cell_clip, max_w=col.width - 6.0, auto_shrink=True)
                    elif col.align == "center":
                        draw_centred_text(c, cx + col.width * 0.5, y_line, ln, fname, self.font_size, color_hex=txt_col, region="work", clip_rect=cell_clip, max_w=col.width - 6.0, auto_shrink=True)
                    else:
                        draw_text(c, cx + 3.5, y_line, ln, fname, self.font_size, color_hex=txt_col, region="work", clip_rect=cell_clip, max_w=col.width - 6.0, auto_shrink=True)
                    y_line -= line_h
                cx += col.width

            cur_y = y_bot
            idx += 1
        c.restoreState()
        return cur_y, idx


class HorizontalBarChart:
    """Clean horizontal percentage/cost breakdown bar chart with zero label collision."""

    def __init__(self, font_reg: str, font_bld: str) -> None:
        self.font_reg = font_reg
        self.font_bld = font_bld

    def draw(
        self,
        c,
        x: float,
        y_top: float,
        w: float,
        h: float,
        title: str,
        bars: list[tuple[str, float, str]],
        *,
        value_suffix: str = "%",
    ) -> None:
        c.saveState()
        c.setFillColor(colors.white)
        c.setStrokeColor(colors.HexColor("#334155"))
        c.setLineWidth(0.75)
        c.rect(x, y_top - h, w, h, fill=1, stroke=1)
        c.setFillColor(colors.HexColor(Palette.SURFACE_HEADER))
        c.rect(x, y_top - 18.0, w, 18.0, fill=1, stroke=0)
        draw_text(c, x + 7.0, y_top - 12.5, title, self.font_bld, 7.0, color_hex="#FFFFFF", region="work", clip_rect=(x, y_top - 18.0, x + w, y_top), max_w=w - 14.0, auto_shrink=True)

        if not bars:
            draw_centred_text(c, x + w * 0.5, y_top - h * 0.5, "Chưa có dữ liệu biểu đồ", self.font_reg, 7.0, color_hex=Palette.INK_MUTED, region="work", clip_rect=(x, y_top - h, x + w, y_top - 18.0))
            c.restoreState()
            return

        max_v = max(1e-6, max(float(v) for _, v, _ in bars))
        avail_h = h - 24.0
        n = len(bars)
        step_y = min(20.0, avail_h / max(1, n))
        bar_h = max(7.0, step_y * 0.58)
        lbl_w = min(130.0, w * 0.36)
        val_w = 46.0
        track_w = max(40.0, w - lbl_w - val_w - 18.0)

        for idx, (lbl, val, col_hex) in enumerate(bars[: int(avail_h // step_y)]):
            ry = y_top - 22.0 - (idx + 1) * step_y + (step_y - bar_h) * 0.5
            draw_text(
                c, x + 6.0, ry + 1.5, lbl, self.font_reg, 6.0,
                color_hex=Palette.INK, region="work", clip_rect=(x, ry - 2.0, x + lbl_w + 4.0, ry + bar_h + 2.0), max_w=lbl_w - 4.0, auto_shrink=True,
            )
            bx = x + lbl_w + 6.0
            c.setFillColor(colors.HexColor("#F1F5F9"))
            c.rect(bx, ry, track_w, bar_h, fill=1, stroke=0)
            bw = max(2.0, (float(val) / max_v) * track_w)
            c.setFillColor(colors.HexColor(col_hex))
            c.rect(bx, ry, bw, bar_h, fill=1, stroke=0)
            draw_right_text(
                c, x + w - 6.0, ry + 1.5, f"{float(val):.1f}{value_suffix}", self.font_bld, 6.0,
                color_hex=Palette.INK, region="work", clip_rect=(bx + track_w, ry - 2.0, x + w, ry + bar_h + 2.0),
            )
        c.restoreState()


class LegendCard:
    """Clean boxed legend card for symbols, line colors, or hatch swatches."""

    def __init__(self, font_reg: str, font_bld: str) -> None:
        self.font_reg = font_reg
        self.font_bld = font_bld

    def draw(
        self,
        c,
        x: float,
        y_top: float,
        w: float,
        title: str,
        items: list[tuple[str, str]],
    ) -> float:
        row_h = 14.0
        h = 22.0 + len(items) * row_h + 4.0
        y_bot = y_top - h
        c.saveState()
        c.setFillColor(colors.white)
        c.setStrokeColor(colors.HexColor("#334155"))
        c.setLineWidth(0.65)
        c.rect(x, y_bot, w, h, fill=1, stroke=1)
        c.setFillColor(colors.HexColor(Palette.SURFACE_HEADER))
        c.rect(x, y_top - 18.0, w, 18.0, fill=1, stroke=0)
        draw_text(c, x + 6.0, y_top - 12.5, title, self.font_bld, 6.8, color_hex="#FFFFFF", region="work", clip_rect=(x, y_top - 18.0, x + w, y_top), max_w=w - 12.0, auto_shrink=True)

        for idx, (col_hex, lbl) in enumerate(items):
            ry = y_top - 22.0 - (idx + 1) * row_h + 3.0
            c.setFillColor(colors.HexColor(col_hex))
            c.setStrokeColor(colors.HexColor(Palette.INK))
            c.setLineWidth(0.45)
            c.rect(x + 7.0, ry, 14.0, 8.0, fill=1, stroke=1)
            draw_text(
                c, x + 26.0, ry + 1.2, lbl, self.font_reg, 6.1,
                color_hex=Palette.INK, region="work", clip_rect=(x + 24.0, ry - 2.0, x + w - 4.0, ry + 10.0), max_w=w - 30.0, auto_shrink=True,
            )
        c.restoreState()
        return y_bot


# ---------------------------------------------------------------------------
# 9. TCVN 5570:2012 Vector Material Hatches, Detail Dims & Opening Markers
# ---------------------------------------------------------------------------
TCVN_MATERIAL_HATCHES: list[tuple[str, str]] = [
    ("brick", "Tường gạch đặc / gạch ống xây vữa"),
    ("rc", "Bê tông cốt thép (BTCT) đổ liền khối"),
    ("concrete_mortar", "Bê tông lót đá dăm / vữa xi măng"),
    ("earth", "Đất tự nhiên / đất nền đầm chặt"),
    ("sand", "Cát san lấp / lớp đệm cát phẳng"),
    ("stone_tile", "Đá tự nhiên Granite / gạch ốp lát"),
    ("steel", "Thép định hình / kim loại / nhôm"),
    ("wood", "Gỗ tự nhiên / gỗ kỹ thuật sấy khô"),
    ("glass", "Kính xây dựng / kính an toàn"),
    ("gypsum", "Trần / vách tấm thạch cao"),
    ("insulation", "Vật liệu cách nhiệt / bông khoáng"),
    ("water", "Lớp chống thấm / mặt chất lỏng"),
]

_HATCH_BG_DEFAULTS: dict[str, str] = {
    "brick": "#FEF2F2",
    "rc": "#E2E8F0",
    "concrete_mortar": "#F1F5F9",
    "earth": "#FEF3C7",
    "sand": "#FFFBEB",
    "stone_tile": "#F8FAFC",
    "steel": "#E2E8F0",
    "wood": "#FEF3C7",
    "glass": "#E0F2FE",
    "gypsum": "#F8FAFC",
    "insulation": "#FEF9C3",
    "water": "#DBEAFE",
}


def _clip_segment_to_rect(
    x1: float,
    y1: float,
    x2: float,
    y2: float,
    rx0: float,
    ry0: float,
    rx1: float,
    ry1: float,
) -> tuple[float, float, float, float] | None:
    """Exact Liang-Barsky 2D segment clip against `[rx0, rx1] x [ry0, ry1]`."""
    dx = x2 - x1
    dy = y2 - y1
    t0, t1 = 0.0, 1.0
    for p_val, q_val in ((-dx, x1 - rx0), (dx, rx1 - x1), (-dy, y1 - ry0), (dy, ry1 - y1)):
        if abs(p_val) < 1e-9:
            if q_val < 0.0:
                return None
        else:
            r_val = q_val / p_val
            if p_val < 0.0:
                if r_val > t1:
                    return None
                if r_val > t0:
                    t0 = r_val
            else:
                if r_val < t0:
                    return None
                if r_val < t1:
                    t1 = r_val
    if t1 - t0 <= 1e-6:
        return None
    return (x1 + t0 * dx, y1 + t0 * dy, x1 + t1 * dx, y1 + t1 * dy)


def draw_material_hatch_box(
    c,
    x: float,
    y: float,
    w: float,
    h: float,
    material: str = "brick",
    *,
    stroke_hex: str = "#334155",
    border_hex: str = "#0F172A",
    bg_hex: str | None = None,
    line_w: float = 0.38,
    border_w: float = 0.65,
    step: float | None = None,
) -> None:
    """Draw a vector-clipped TCVN 5570:2012 material hatch swatch/section block inside `(x, y, w, h)`."""
    if w <= 0.5 or h <= 0.5:
        return
    mat = str(material or "brick").strip().lower()
    fill_hex = bg_hex if bg_hex is not None else _HATCH_BG_DEFAULTS.get(mat, "#F8FAFC")
    rx0, ry0, rx1, ry1 = float(x), float(y), float(x + w), float(y + h)

    c.saveState()
    if fill_hex and fill_hex != "none":
        c.setFillColor(colors.HexColor(fill_hex))
        c.setStrokeColor(colors.HexColor(border_hex))
        c.setLineWidth(border_w)
        c.rect(rx0, ry0, w, h, fill=1, stroke=1 if border_w > 0 else 0)
    elif border_w > 0:
        c.setStrokeColor(colors.HexColor(border_hex))
        c.setLineWidth(border_w)
        c.rect(rx0, ry0, w, h, fill=0, stroke=1)

    c.setStrokeColor(colors.HexColor(stroke_hex))
    c.setLineWidth(line_w)

    def _diag45(offset_s: float) -> None:
        seg = _clip_segment_to_rect(rx0 + offset_s - h, ry0, rx0 + offset_s + h, ry0 + 2.0 * h, rx0, ry0, rx1, ry1)
        if seg is not None:
            c.line(*seg)

    def _diag135(offset_s: float) -> None:
        seg = _clip_segment_to_rect(rx0 + offset_s + h, ry0, rx0 + offset_s - h, ry0 + 2.0 * h, rx0, ry0, rx1, ry1)
        if seg is not None:
            c.line(*seg)

    span = w + h
    if mat == "brick":
        sp = step or max(4.5, min(8.5, min(w, h) * 0.34))
        s = -h
        while s <= span:
            _diag45(s)
            _diag45(s + sp * 0.28)
            s += sp
    elif mat == "rc":
        sp = step or max(4.8, min(8.0, min(w, h) * 0.34))
        idx_s = 0
        s = -h
        while s <= span:
            if idx_s % 2 == 1:
                c.setDash(2.5, 1.8)
            _diag45(s)
            c.setDash()
            idx_s += 1
            s += sp
        # Small aggregate triangles
        gx_step = max(8.0, sp * 1.4)
        gy_step = max(6.5, sp * 1.1)
        yy = ry0 + gy_step * 0.5
        row_k = 0
        while yy < ry1 - 2.0:
            xx = rx0 + gx_step * (0.45 if row_k % 2 == 0 else 0.85)
            while xx < rx1 - 2.5:
                p = c.beginPath()
                p.moveTo(xx, yy - 1.1)
                p.lineTo(xx + 2.1, yy - 0.6)
                p.lineTo(xx + 0.8, yy + 1.3)
                p.close()
                c.drawPath(p, fill=0, stroke=1)
                xx += gx_step
            yy += gy_step
            row_k += 1
    elif mat == "concrete_mortar":
        gx = max(5.5, min(10.0, w * 0.16))
        gy = max(4.5, min(8.0, h * 0.28))
        yy = ry0 + gy * 0.45
        rk = 0
        while yy < ry1 - 1.5:
            xx = rx0 + gx * (0.35 if rk % 2 == 0 else 0.75)
            ck = 0
            while xx < rx1 - 2.0:
                if (rk + ck) % 3 == 0 and xx + 2.2 < rx1 and yy + 1.8 < ry1:
                    p = c.beginPath()
                    p.moveTo(xx, yy - 0.9)
                    p.lineTo(xx + 2.0, yy - 0.4)
                    p.lineTo(xx + 0.8, yy + 1.2)
                    p.close()
                    c.drawPath(p, fill=0, stroke=1)
                else:
                    c.circle(xx, yy, 0.55, fill=1, stroke=0)
                xx += gx
                ck += 1
            yy += gy
            rk += 1
    elif mat == "earth":
        sp = step or max(6.5, min(11.0, min(w, h) * 0.45))
        s = 0.0
        grp = 0
        while s < w + h:
            for k in (-1.6, 0.0, 1.6):
                if grp % 2 == 0:
                    _diag45(s - h * 0.5 + k)
                else:
                    _diag135(s - h * 0.3 + k)
            s += sp
            grp += 1
    elif mat == "sand":
        gx = max(4.5, min(8.0, w * 0.14))
        gy = max(3.8, min(6.5, h * 0.25))
        c.setFillColor(colors.HexColor(stroke_hex))
        yy = ry0 + gy * 0.45
        rk = 0
        while yy < ry1 - 1.0:
            xx = rx0 + gx * (0.35 if rk % 2 == 0 else 0.8)
            while xx < rx1 - 1.2:
                c.circle(xx, yy, 0.48, fill=1, stroke=0)
                xx += gx
            yy += gy
            rk += 1
    elif mat == "stone_tile":
        sp = step or max(5.5, min(9.5, min(w, h) * 0.38))
        c.setDash(3.5, 2.0)
        s = -h
        while s <= span:
            _diag45(s)
            s += sp
        c.setDash()
    elif mat == "steel":
        sp = step or max(3.4, min(6.0, min(w, h) * 0.26))
        s = -h
        while s <= span:
            _diag45(s)
            s += sp
    elif mat == "wood":
        n_grain = max(2, min(5, int(h // 3.5)))
        for gi in range(1, n_grain + 1):
            yy = ry0 + (h * gi) / (n_grain + 1.0)
            mid_x = rx0 + w * 0.52
            p = c.beginPath()
            p.moveTo(rx0 + 0.8, yy)
            p.lineTo(mid_x - w * 0.12, yy + 0.9 * (1 if gi % 2 == 0 else -1))
            p.lineTo(rx1 - 0.8, yy)
            c.drawPath(p, fill=0, stroke=1)
        if min(w, h) >= 8.0:
            c.arc(rx0 + w * 0.32, ry0 + h * 0.2, rx0 + w * 0.68, ry0 + h * 0.8, 30, 120)
    elif mat == "glass":
        cx_g, cy_g = rx0 + w * 0.5, ry0 + h * 0.5
        d_len = min(w, h) * 0.36
        for off_g, sc_g in ((-d_len * 0.65, 0.65), (0.0, 1.0), (d_len * 0.65, 0.65)):
            seg = _clip_segment_to_rect(
                cx_g + off_g - d_len * sc_g,
                cy_g - d_len * sc_g,
                cx_g + off_g + d_len * sc_g,
                cy_g + d_len * sc_g,
                rx0 + 0.6,
                ry0 + 0.6,
                rx1 - 0.6,
                ry1 - 0.6,
            )
            if seg is not None:
                c.line(*seg)
    elif mat == "gypsum":
        sp = step or max(5.0, min(8.5, min(w, h) * 0.36))
        s = -h
        while s <= span:
            _diag45(s)
            _diag135(s)
            s += sp
    elif mat == "insulation":
        step_x = max(3.6, min(6.5, h * 0.55))
        p = c.beginPath()
        xx = rx0 + 1.0
        p.moveTo(xx, ry0 + 1.2)
        up = True
        while xx + step_x * 0.5 <= rx1 - 0.8:
            xx += step_x * 0.5
            p.lineTo(xx, (ry1 - 1.2) if up else (ry0 + 1.2))
            up = not up
        c.drawPath(p, fill=0, stroke=1)
    elif mat == "water":
        c.setStrokeColor(colors.HexColor("#0284C7"))
        c.setDash(3.2, 1.8)
        n_w = max(2, min(4, int(h // 3.5)))
        for wi in range(1, n_w + 1):
            yy = ry0 + (h * wi) / (n_w + 1.0)
            c.line(rx0 + 1.0, yy, rx1 - 1.0, yy)
        c.setDash()
    c.restoreState()


def _clip_line_y_minus_x_to_convex_poly(
    poly: list[tuple[float, float]],
    k_const: float,
) -> tuple[float, float, float, float] | None:
    """Intersect 45-degree line `y = x + k_const` with a convex polygon `poly`."""
    hits: list[tuple[float, float]] = []
    n = len(poly)
    for i in range(n):
        x1, y1 = poly[i]
        x2, y2 = poly[(i + 1) % n]
        f1 = y1 - x1 - k_const
        f2 = y2 - x2 - k_const
        if abs(f1) < 1e-7:
            hits.append((x1, y1))
        if f1 * f2 < 0.0:
            t = f1 / (f1 - f2)
            hits.append((x1 + t * (x2 - x1), y1 + t * (y2 - y1)))
    if len(hits) < 2:
        return None
    hits.sort(key=lambda p: (p[0], p[1]))
    p0, p1 = hits[0], hits[-1]
    if math.hypot(p1[0] - p0[0], p1[1] - p0[1]) < 0.6:
        return None
    return (p0[0], p0[1], p1[0], p1[1])


def draw_wall_polygon_hatch_45(
    c,
    poly: list[tuple[float, float]],
    *,
    spacing: float = 5.2,
    fill_hex: str = "#F1F5F9",
    hatch_hex: str = "#64748B",
    border_hex: str = "#0F172A",
    border_w: float = 0.80,
) -> None:
    """Draw a cut masonry wall polygon with paired 45° TCVN 5570 brick hatch lines."""
    if len(poly) < 3:
        return
    c.saveState()
    pth = c.beginPath()
    pth.moveTo(*poly[0])
    for pt in poly[1:]:
        pth.lineTo(*pt)
    pth.close()
    c.setFillColor(colors.HexColor(fill_hex))
    c.setStrokeColor(colors.HexColor(border_hex))
    c.setLineWidth(border_w)
    c.drawPath(pth, fill=1, stroke=0)

    vals = [py - px for px, py in poly]
    k_min, k_max = min(vals), max(vals)
    c.setStrokeColor(colors.HexColor(hatch_hex))
    c.setLineWidth(0.32)
    k = k_min + spacing * 0.35
    while k < k_max:
        for dk in (0.0, spacing * 0.28):
            seg = _clip_line_y_minus_x_to_convex_poly(poly, k + dk)
            if seg is not None:
                c.line(*seg)
        k += spacing

    c.setStrokeColor(colors.HexColor(border_hex))
    c.setLineWidth(border_w)
    c.drawPath(pth, fill=0, stroke=1)
    c.restoreState()


def draw_opening_mark_bubble(
    c,
    cx: float,
    cy: float,
    mark: str,
    f_bld: str,
    *,
    r: float = 6.4,
    clip_rect: tuple[float, float, float, float] | None = None,
    placer: SmartTagPlacer | None = None,
    anchor_pt: tuple[float, float] | None = None,
) -> tuple[float, float]:
    """Draw a TCVN opening mark bubble `(Đ1)` / `(S1)` with collision avoidance and DrawBoxLedger tracking."""
    mk = str(mark or "").strip()
    if not mk:
        return cx, cy
    is_win = mk.upper().startswith("S")
    stroke_col = "#0284C7" if is_win else Palette.ACCENT_RED
    bx, by = cx, cy

    if placer is not None:
        rad_pad = r + 1.2
        cands = [(0.0, 0.0)]
        for dist in (9.0, 15.0, 22.0, 30.0, 40.0):
            cands.extend([
                (0.0, dist), (0.0, -dist), (dist, 0.0), (-dist, 0.0),
                (dist * 0.75, dist * 0.75), (-dist * 0.75, dist * 0.75),
                (dist * 0.75, -dist * 0.75), (-dist * 0.75, -dist * 0.75),
            ])
        picked = None
        for dx, dy in cands:
            tx, ty = cx + dx, cy + dy
            box_try = (tx - rad_pad, ty - rad_pad, tx + rad_pad, ty + rad_pad)
            if placer.is_free(box_try, check_obstacles=True):
                picked = (tx, ty, box_try)
                break
        if picked is None:
            for dx, dy in cands:
                tx, ty = cx + dx, cy + dy
                box_try = (tx - rad_pad, ty - rad_pad, tx + rad_pad, ty + rad_pad)
                if placer.is_free(box_try, check_obstacles=False):
                    picked = (tx, ty, box_try)
                    break
        if picked is not None:
            bx, by, box_used = picked
            placer.placed.append(box_used)

    c.saveState()
    ax, ay = anchor_pt if anchor_pt is not None else (cx, cy)
    if math.hypot(bx - ax, by - ay) > r + 2.5:
        c.setStrokeColor(colors.HexColor(stroke_col))
        c.setLineWidth(0.35)
        ang = math.atan2(ay - by, ax - bx)
        c.line(bx + math.cos(ang) * r, by + math.sin(ang) * r, ax, ay)
    c.setFillColor(colors.white)
    c.setStrokeColor(colors.HexColor(stroke_col))
    c.setLineWidth(0.70)
    if is_win:
        c.roundRect(bx - r * 1.12, by - r * 0.85, r * 2.24, r * 1.70, r * 0.65, fill=1, stroke=1)
    else:
        c.circle(bx, by, r, fill=1, stroke=1)
    fs = 4.9 if len(mk) <= 3 else 4.3
    draw_centred_text(
        c, bx, by - fs * 0.34, mk, f_bld, fs,
        color_hex=stroke_col, region="work", clip_rect=clip_rect,
    )
    c.restoreState()
    return bx, by


def draw_linear_dim_tcvn(
    c,
    x1: float,
    y1: float,
    x2: float,
    y2: float,
    offset: float,
    label: str,
    f_reg: str,
    *,
    font_size: float = 5.3,
    color_hex: str = Palette.INK,
    line_hex: str = Palette.GRID,
    tick_size: float = 2.2,
    clip_rect: tuple[float, float, float, float] | None = None,
    group_id: str | None = None,
    draw_ext: bool = True,
) -> tuple[float, float, float, float]:
    """Draw a horizontal or vertical TCVN 5570 detail dimension line with 45° ticks and tracked label."""
    c.saveState()
    c.setStrokeColor(colors.HexColor(line_hex))
    c.setLineWidth(PenWeights.DIM_LINE)
    is_horiz = abs(x2 - x1) >= abs(y2 - y1)
    if is_horiz:
        xa, xb = (x1, x2) if x1 <= x2 else (x2, x1)
        yd = (0.5 * (y1 + y2)) + offset
        if draw_ext and abs(offset) > 2.5:
            sgn = 1.0 if offset >= 0 else -1.0
            c.line(xa, y1 + sgn * 1.5, xa, yd + sgn * 2.5)
            c.line(xb, y2 + sgn * 1.5, xb, yd + sgn * 2.5)
        c.line(xa - 3.0, yd, xb + 3.0, yd)
        for xp in (xa, xb):
            c.line(xp, yd - 3.0, xp, yd + 3.0)
            c.line(xp - tick_size, yd - tick_size, xp + tick_size, yd + tick_size)
        xm = 0.5 * (xa + xb)
        ty = yd + (2.4 if offset >= 0 else -(font_size + 2.2))
        lw = pdfmetrics.stringWidth(str(label), f_reg, font_size) + 2.4
        c.setFillColor(colors.white)
        c.rect(xm - lw * 0.5, ty - 0.8, lw, font_size + 1.4, fill=1, stroke=0)
        box = draw_centred_text(c, xm, ty, str(label), f_reg, font_size, color_hex=color_hex, region="work", clip_rect=clip_rect, group_id=group_id)
    else:
        ya, yb = (y1, y2) if y1 <= y2 else (y2, y1)
        xd = (0.5 * (x1 + x2)) + offset
        if draw_ext and abs(offset) > 2.5:
            sgn = 1.0 if offset >= 0 else -1.0
            c.line(x1 + sgn * 1.5, ya, xd + sgn * 2.5, ya)
            c.line(x2 + sgn * 1.5, yb, xd + sgn * 2.5, yb)
        c.line(xd, ya - 3.0, xd, yb + 3.0)
        for yp in (ya, yb):
            c.line(xd - 3.0, yp, xd + 3.0, yp)
            c.line(xd - tick_size, yp - tick_size, xd + tick_size, yp + tick_size)
        ym = 0.5 * (ya + yb)
        lw = pdfmetrics.stringWidth(str(label), f_reg, font_size)
        tx = xd + (font_size + 2.4 if offset >= 0 else -2.6)
        c.saveState()
        c.translate(tx, ym)
        c.rotate(90)
        c.setFillColor(colors.white)
        c.rect(-(lw + 2.4) * 0.5, -1.0, lw + 2.4, font_size + 1.6, fill=1, stroke=0)
        c.setFillColor(colors.HexColor(color_hex))
        c.setFont(f_reg, font_size)
        c.drawCentredString(0, 0, str(label))
        c.restoreState()
        box = (tx - font_size * 0.85, ym - lw * 0.5, tx + font_size * 0.25, ym + lw * 0.5)
        led = get_ledger(c)
        if led is not None:
            led.record_text(str(label), *box, region="work", clip_rect=clip_rect, group_id=group_id)
    c.restoreState()
    return box


def draw_level_flag_tcvn(
    c,
    x: float,
    y: float,
    elev_str: str,
    f_bld: str,
    *,
    side: str = "right",
    color_hex: str = Palette.ACCENT_RED,
    font_size: float = 5.3,
    clip_rect: tuple[float, float, float, float] | None = None,
) -> tuple[float, float, float, float]:
    """Draw TCVN elevation flag (baseline + inverted triangle pointer + upper shelf + text)."""
    c.saveState()
    c.setStrokeColor(colors.HexColor(color_hex))
    c.setLineWidth(0.55)
    dir_s = 1.0 if side == "right" else -1.0
    c.line(x - 6.0 * dir_s, y, x + 12.0 * dir_s, y)
    p = c.beginPath()
    p.moveTo(x, y)
    p.lineTo(x + 4.2 * dir_s, y + 4.8)
    p.lineTo(x - 4.2 * dir_s, y + 4.8)
    p.close()
    c.drawPath(p, fill=0, stroke=1)
    shelf_w = max(24.0, pdfmetrics.stringWidth(elev_str, f_bld, font_size) + 6.0)
    c.line(x - 4.2 * dir_s, y + 4.8, x + (4.2 + shelf_w) * dir_s, y + 4.8)
    if side == "right":
        box = draw_text(c, x + 5.0, y + 6.4, elev_str, f_bld, font_size, color_hex=color_hex, region="work", clip_rect=clip_rect)
    else:
        box = draw_right_text(c, x - 5.0, y + 6.4, elev_str, f_bld, font_size, color_hex=color_hex, region="work", clip_rect=clip_rect)
    c.restoreState()
    return box


def draw_compass_rose_tcvn(
    c,
    cx: float,
    cy: float,
    r: float,
    f_bld: str,
    *,
    north_deg: float = 90.0,
    clip_rect: tuple[float, float, float, float] | None = None,
) -> None:
    """Draw architectural North–South compass rose (`B` North / `N` South in Vietnamese)."""
    c.saveState()
    c.translate(cx, cy)
    c.setFillColor(colors.white)
    c.setStrokeColor(colors.HexColor(Palette.INK))
    c.setLineWidth(0.75)
    c.circle(0, 0, r, fill=1, stroke=1)
    c.circle(0, 0, r * 0.78, fill=0, stroke=1)
    c.saveState()
    c.rotate(north_deg - 90.0)
    # Dark North needle (+Y)
    c.setFillColor(colors.HexColor(Palette.ACCENT_RED))
    pn = c.beginPath()
    pn.moveTo(0.0, r * 0.92)
    pn.lineTo(-r * 0.24, 0.0)
    pn.lineTo(r * 0.24, 0.0)
    pn.close()
    c.drawPath(pn, fill=1, stroke=1)
    # Light South needle (-Y)
    c.setFillColor(colors.HexColor("#CBD5E1"))
    ps = c.beginPath()
    ps.moveTo(0.0, -r * 0.92)
    ps.lineTo(-r * 0.22, 0.0)
    ps.lineTo(r * 0.22, 0.0)
    ps.close()
    c.drawPath(ps, fill=1, stroke=1)
    c.line(-r * 0.85, 0.0, r * 0.85, 0.0)
    c.restoreState()
    c.restoreState()
    rad = math.radians(north_deg)
    nx, ny = cx + math.cos(rad) * (r + 5.5), cy + math.sin(rad) * (r + 5.5) - 2.0
    draw_centred_text(c, nx, ny, "B", f_bld, 6.2, color_hex=Palette.ACCENT_RED, region="work", clip_rect=clip_rect)
