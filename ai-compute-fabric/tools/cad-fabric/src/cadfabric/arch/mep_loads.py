"""MEP design loads per space (role: KS cơ điện): lighting by the lumen method, cooling by W/m², sockets by density.

Generic for every typology: no design number lives in this file. Every value (lux, W/m², luminaire flux, AC unit
sizes, keywords that map a room name to its use) comes from `mep_design_loads_vn.json`, overridable by the company
library and by `spec["mep_design_overrides"]`. Before this, every room >= 14 m² got exactly 4 downlights and one
18-24k BTU unit, so a 208 m² office floor zone had ~5 lux-equivalent lighting and ~1/5 of its cooling.

Gates:
  M1_mep_design_loads  installed lighting reaches the target lux, installed cooling covers the load (per space)
  P1_space_program     support uses (pantry/storage/WC/kitchen) do not swallow a storey of a non-F&B building
"""
import math
import re

from .lib_store import load_mep_design_loads


def classify_use(space: dict, spec: dict, rules: dict) -> str:
    if space.get("use") and space["use"] in rules["uses"]:
        return space["use"]
    kind = str(space.get("kind") or "")
    if kind in set(rules.get("kind_locked") or []):
        return rules.get("kind_fallback", {}).get(kind, "circulation")
    name = " " + str(space.get("name") or "").lower() + " "
    best = None  # (position, -len(keyword), use): the room's leading function word wins
    for use, kws in rules.get("use_keywords", {}).items():
        for kw in kws:
            m = re.search(r"(?<!\w)" + re.escape(kw.strip().lower()) + r"(?!\w)", name)
            if m:
                cand = (m.start(), -len(kw.strip()), use)
                best = cand if best is None or cand < best else best
    if best:
        return best[2]
    fb = rules.get("kind_fallback", {}).get(kind, "living")
    if fb in ("dining", "living"):
        typ = str(spec.get("typology_id") or spec.get("building_type") or "").lower()
        fb = rules.get("typology_default_use", {}).get(typ, fb)
    return fb


def lighting_design(area_m2: float, use_r: dict, rules: dict) -> dict:
    lum = rules["luminaires"][use_r["luminaire"]]
    lc = rules["lighting_calc"]
    eff = float(lum["lumen"]) * float(lc["utilisation_factor"]) * float(lc["maintenance_factor"])
    n = max(1, int(math.ceil(float(use_r["lux"]) * area_m2 / eff))) if use_r["lux"] > 0 else 0
    return {"luminaire": use_r["luminaire"], "count": n, "target_lux": use_r["lux"], "lumen_eff": eff}


def achieved_lux(count: int, area_m2: float, lumen: float, rules: dict) -> float:
    lc = rules["lighting_calc"]
    return count * lumen * float(lc["utilisation_factor"]) * float(lc["maintenance_factor"]) / max(area_m2, 0.01)


def cooling_design(area_m2: float, use_r: dict, rules: dict) -> dict:
    q_kw = area_m2 * float(use_r.get("cooling_w_m2") or 0) / 1000.0
    fam = use_r.get("ac_family", "none")
    if q_kw <= 0 or fam == "none" or area_m2 < float(rules["cooling_calc"].get("ac_min_area_m2", 0)):
        return {"load_kw": round(q_kw, 2), "units": [], "family": "none"}
    if fam == "auto":
        fam = "cassette" if area_m2 > float(rules["ac_units"].get("auto_cassette_above_m2", 1e9)) else "wall"
    opts = sorted(rules["ac_units"][fam], key=lambda u: u["kw"])
    n = int(math.ceil(q_kw / opts[-1]["kw"]))
    unit = next(u for u in opts if n * u["kw"] >= q_kw - 1e-9)
    return {"load_kw": round(q_kw, 2), "units": [dict(unit, family=fam)] * n, "family": fam}


def grid_points(rect: list, n: int, inset_frac: float = 0.0) -> list:
    """`n`+ points on a regular grid matching the room aspect (lighting / cassette layout)."""
    rx, ry, rw, rd = [float(v) for v in rect]
    if n <= 0:
        return []
    nx = max(1, int(round(math.sqrt(n * rw / max(rd, 1.0)))))
    ny = int(math.ceil(n / nx))
    return [(rx + (i + 0.5) * rw / nx, ry + (j + 0.5 + inset_frac) * rd / ny) for j in range(ny) for i in range(nx)][: max(n, nx * ny)]


def design_space(space: dict, spec: dict, rules: dict) -> dict:
    rx, ry, rw, rd = [float(v) for v in space["rect_mm"]]
    area = rw * rd / 1e6
    use = classify_use(space, spec, rules)
    ur = rules["uses"][use]
    return {"space_id": space["id"], "storey_id": space["storey_id"], "name": space.get("name", ""), "use": use,
            "area_m2": round(area, 2), "lighting": lighting_design(area, ur, rules), "cooling": cooling_design(area, ur, rules),
            "sockets": int(math.ceil(area * float(ur.get("sockets_per_m2") or 0)))}


def verify_mep_loads(spec: dict, company_dir: str = None) -> dict:
    rules = load_mep_design_loads(company_dir, spec)
    lums = rules["luminaires"]
    by_space = {}
    for d in spec.get("elec_devices") or []:
        by_space.setdefault(d.get("space_id"), []).append(d)
    errs = []
    n_sp = 0
    for sp in spec.get("spaces") or []:
        if sp.get("kind") in ("void", "courtyard"):
            continue
        n_sp += 1
        ds = design_space(sp, spec, rules)
        devs = by_space.get(sp["id"], [])
        lm = sum(float(lums.get(d.get("luminaire_type"), {}).get("lumen", 0)) for d in devs if d.get("kind") == "LED_DOWNLIGHT")
        lux = lm * float(rules["lighting_calc"]["utilisation_factor"]) * float(rules["lighting_calc"]["maintenance_factor"]) / max(ds["area_m2"], 0.01)
        tgt = ds["lighting"]["target_lux"]
        if tgt and lux < 0.9 * tgt:
            errs.append(f"[{sp['storey_id']}] {sp.get('name', sp['id'])} ({ds['use']}, {ds['area_m2']:.0f} m²): độ rọi ~{lux:.0f} lux < {tgt} lux")
        cap = sum(float(d.get("capacity_kw") or 0) for d in devs if d.get("kind") == "AC_INVERTER")
        if ds["cooling"]["load_kw"] > 0 and ds["cooling"]["units"] and cap < 0.95 * ds["cooling"]["load_kw"]:
            errs.append(f"[{sp['storey_id']}] {sp.get('name', sp['id'])}: công suất lạnh lắp {cap:.1f} kW < tải {ds['cooling']['load_kw']:.1f} kW")
    return {
        "gate": "M1_mep_design_loads",
        "title": "Cơ điện theo tải: độ rọi (phương pháp quang thông) & công suất lạnh theo m² (quy tắc sơ bộ, KS ME xác nhận)",
        "ok": not errs,
        "issues": errs[:40] + ([f"... và {len(errs) - 40} lỗi khác"] if len(errs) > 40 else []),
        "summary": f"{n_sp} không gian đạt độ rọi & công suất lạnh theo quy tắc" if not errs else f"{len(errs)} không gian thiếu chiếu sáng/làm lạnh",
    }


def verify_space_program(spec: dict, company_dir: str = None) -> dict:
    rules = load_mep_design_loads(company_dir, spec)
    pc = rules.get("program_checks") or {}
    typ = str(spec.get("typology_id") or spec.get("building_type") or "").lower()
    errs = []
    if typ in set(pc.get("applies_to_typologies") or []):  # scope is data: residential kitchens/WCs are main rooms
        share_max = float(pc.get("support_max_share_of_storey", 1.0))
        support = set(pc.get("support_uses") or [])
        tot, sup = {}, {}
        for sp in spec.get("spaces") or []:
            use = classify_use(sp, spec, rules)
            if use in ("circulation", "outdoor"):
                continue
            a = sp["rect_mm"][2] * sp["rect_mm"][3] / 1e6
            tot[sp["storey_id"]] = tot.get(sp["storey_id"], 0.0) + a
            if use in support:
                sup[sp["storey_id"]] = sup.get(sp["storey_id"], 0.0) + a
        for sid, a in sorted(sup.items()):
            if tot.get(sid) and a / tot[sid] > share_max:
                errs.append(f"[{sid}] Khu phụ trợ (pantry/kho/WC/bếp) chiếm {a / tot[sid] * 100:.0f}% diện tích sử dụng (> {share_max * 100:.0f}%): kiểm tra lại nhiệm vụ thiết kế")
    return {
        "gate": "P1_space_program",
        "title": "Chương trình công năng: khu phụ trợ không chiếm chỗ không gian chính",
        "ok": not errs,
        "issues": errs[:30],
        "summary": ("Tỷ lệ khu phụ trợ hợp lý trên mọi tầng" if typ in set(pc.get("applies_to_typologies") or []) else f"Không áp dụng cho loại công trình '{typ}' (program_checks.applies_to_typologies)") if not errs else f"{len(errs)} tầng có khu phụ trợ quá lớn",
    }


def size_feeder(p_calc_kw: float, rules: dict, force_3p: bool = False) -> dict:
    """Protective device + cable for a calculated load, from the rule tables (no ladder of hard-coded cases)."""
    ed = rules["electrical_distribution"]
    cos = float(ed["cos_phi"])
    i1 = p_calc_kw * 1000.0 / (float(ed["voltage_1p_v"]) * cos)
    three = force_3p or i1 > float(ed["single_phase_max_a"])
    i = p_calc_kw * 1000.0 / (math.sqrt(3) * float(ed["voltage_3p_v"]) * cos) if three else i1
    need = i * float(ed["design_margin"])
    rating = next((r for r in ed["breaker_ratings_a"] if r >= need), ed["breaker_ratings_a"][-1])
    btype = next(t for lim, t in ed["breaker_type_by_max_a"] if rating <= lim)
    amp = sorted(((float(k), float(v)) for k, v in ed["cable_cu_xlpe_ampacity_a"].items()))
    n_par = 1
    while True:
        sec = next((s for s, a in amp if n_par * a >= rating), None)
        if sec is not None:
            break
        n_par += 1
    sec_txt = f"{sec:g}"
    std = [s_ for s_, _a in amp]
    pe = f"{next((s_ for s_ in std if s_ >= sec / 2.0), sec):g}" if sec > 16 else sec_txt  # standard section, >= S/2
    cores = f"4x{sec_txt}+E{pe}" if three else f"2x{sec_txt}+E{pe}"
    cable = (f"{n_par} × " if n_par > 1 else "") + f"Cu/XLPE {cores} mm²"
    return {"phases": 3 if three else 1, "i_calc_a": round(i, 1), "breaker_a": rating,
            "breaker": f"{btype} {'3P' if three else '2P'}-{rating}A", "cable": cable, "parallel_runs": n_par}
