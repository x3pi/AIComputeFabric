"""Render health score: a FIXED formula over measured results, so the same pictures always get the same number
(2026-12-10: the LLM critic gave identical images 72 then 65). Severity of each kind of finding and the weights are
data (archviz_rules.health_score); every deduction is listed with its evidence, and checks that did not run are
listed as 'chưa kiểm', never scored as passed."""
from __future__ import annotations

DEFAULT = {
    "start": 100, "floor": 0,
    "weights": {"high": 10, "medium": 4, "low": 1},
    "severity": {"gate_fail": "high", "gate_unknown": "medium", "paint_fail": "medium", "paint_warn": "low",
                 "scene_fail": "medium", "scene_warn": "low", "photoreal_fallback": "low", "asset_gap": "low",
                 "fixture_drawn": "low"},
}
LABEL = {"high": "nặng", "medium": "vừa", "low": "nhẹ"}


def rules_of(av_rules: dict) -> dict:
    hs = dict(DEFAULT)
    data = (av_rules or {}).get("health_score") or {}
    for k, v in data.items():
        if k.startswith("_"):
            continue
        hs[k] = dict(DEFAULT.get(k) or {}, **v) if isinstance(v, dict) else v
    return hs


def score(qa: dict, fixtures: list = None, av_rules: dict = None) -> dict:
    """qa = qa_report.json content; fixtures = dashboard.asset_slots(...)['fixtures'] (None = not checked)."""
    hs = rules_of(av_rules)
    sev, w = hs["severity"], hs["weights"]
    found, not_checked = [], []

    def add(kind, what, evidence=""):
        s = sev.get(kind)
        if s in w:
            found.append({"kind": kind, "severity": s, "points": -int(w[s]), "what": what, "evidence": str(evidence)[:240]})

    gates = (qa or {}).get("gates") or {}
    if gates.get("gates"):
        for g in gates["gates"]:
            st = g.get("status") or ("PASS" if g.get("ok") else "FAIL")
            if st == "FAIL":
                add("gate_fail", f"cổng {g.get('gate')} không đạt", g.get("summary"))
            elif st == "UNKNOWN":
                add("gate_unknown", f"cổng {g.get('gate')} không đo được", g.get("summary"))
    else:
        not_checked.append("cổng G01–G16")
    paint = (qa or {}).get("paint_fidelity")
    if paint is None:
        not_checked.append("màu vật liệu so với thiết kế")
    for p in paint or []:
        if p.get("status") in ("FAIL", "WARN"):
            add("paint_fail" if p["status"] == "FAIL" else "paint_warn", f"màu {p.get('zone_id')} lệch ({p.get('shot')})",
                f"đo {p.get('mean_hex')} vs thiết kế {p.get('albedo_hex')}, ΔC {p.get('delta_c')}, ΔL {p.get('delta_l')}")
    g12 = (qa or {}).get("scene_g12")
    if not g12:
        not_checked.append("bố cục & màu cảnh (G12)")
    for r in ((g12 or {}).get("frame") or []):
        if r.get("status") in ("FAIL", "WARN") and r.get("class"):
            add("scene_fail" if r["status"] == "FAIL" else "scene_warn", f"khung hình: {r.get('class')} chiếm {round(100 * float(r.get('share') or 0))}% ({r.get('shot')})",
                f"giới hạn {r.get('limits')}")
    for r in ((g12 or {}).get("scene_colors") or []):
        if r.get("status") in ("FAIL", "WARN"):
            add("scene_fail" if r["status"] == "FAIL" else "scene_warn", f"màu cảnh {r.get('zone_id')} lệch ({r.get('shot')})",
                f"đo {r.get('mean_hex')} vs {r.get('albedo_hex')}, ΔC {r.get('delta_c')}")
    pr = (qa or {}).get("photoreal") or {}
    if pr.get("skipped") or not pr:
        not_checked.append("lượt photoreal" + (f" ({pr.get('reason')})" if pr.get("reason") else ""))
    for r in pr.get("results") or []:
        if r.get("fallback_to_cycles"):
            add("photoreal_fallback", f"ảnh {r.get('shot')} giữ bản Cycles (photoreal bị loại)", "; ".join(r.get("issues") or []))
    for gap in (qa or {}).get("asset_gaps") or []:
        add("asset_gap", f"thư viện thiếu nhóm mẫu {gap}", "asset_gaps")
    if fixtures is None:
        not_checked.append("đồ nội thất dùng mẫu thật")
    else:
        drawn = {}
        for f in fixtures:
            if f.get("status") in ("KHỐI_VẼ", "MẪU_KHÔNG_VỪA"):
                drawn.setdefault(f.get("sku") or f.get("id"), []).append(f)
        for sku, fs in sorted(drawn.items()):
            add("fixture_drawn", f"{fs[0].get('name') or sku}: còn khối tự vẽ ({len(fs)} món)", fs[0].get("status"))
    n = {s: sum(1 for x in found if x["severity"] == s) for s in ("high", "medium", "low")}
    raw = int(hs["start"]) - sum(int(w[s]) * n[s] for s in n)
    total = max(int(hs["floor"]), raw)
    formula = f"{hs['start']} − {w['high']}×{n['high']} (nặng) − {w['medium']}×{n['medium']} (vừa) − {w['low']}×{n['low']} (nhẹ) = {raw}" \
              + (f" → {total} (sàn)" if total != raw else "")
    found.sort(key=lambda x: (x["points"], x["kind"], x["what"]))
    return {"score": total, "formula": formula, "counts": n, "findings": found, "not_checked": not_checked,
            "weights": w, "method": "công thức cố định trên số đo (archviz_rules.health_score); cùng ảnh -> cùng điểm"}
