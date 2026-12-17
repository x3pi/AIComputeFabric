"""Import a structural engineer's results and compare them with the model's pre-sized members.

The machine NEVER certifies structure. It reads what a licensed engineer produced (CSV/JSON in inputs/data/structure_calc/), checks
it against design_spec member by member, and reports where the model is smaller than the engineer's section, which members are
missing on either side and which members the engineer reports above capacity (utilisation > limit). Changing the model stays a person's decision.

Accepted files (first match wins): structure_results.json  {"engineer": {...optional}, "members": [ {...} ]}
                                   structure_results.csv   header with member_id, type, b_mm, h_mm (or thickness_mm), [utilization], [rebar], [load_case], [note]
Column aliases are data (COLUMN_ALIASES below is only a header-name map, no engineering values).
"""
import csv
import hashlib
import json
import os

COLUMN_ALIASES = {
    "member_id": ("member_id", "id", "ma", "mã", "tên", "ten", "member"),
    "type": ("type", "loai", "loại", "kind"),
    "b_mm": ("b_mm", "b", "width_mm", "rong_mm"),
    "h_mm": ("h_mm", "h", "depth_mm", "cao_mm"),
    "thickness_mm": ("thickness_mm", "t_mm", "day_mm", "dày_mm"),
    "utilization": ("utilization", "dcr", "ratio", "he_so_su_dung", "hệ số sử dụng"),
    "rebar": ("rebar", "thep", "thép", "reinforcement"),
    "load_case": ("load_case", "to_hop", "tổ hợp", "combo"),
    "note": ("note", "ghi_chu", "ghi chú", "ghichu"),
}
TYPES = {"column": ("column", "cot", "cột", "c"), "beam": ("beam", "dam", "dầm", "bm"), "footing": ("footing", "mong", "móng", "ftg", "pile_cap"), "slab": ("slab", "san", "sàn")}
FILES = ("structure_results.json", "structure_results.csv")


def _key(header):
    h = str(header or "").strip().lower()
    for k, al in COLUMN_ALIASES.items():
        if h in al:
            return k
    return None


def _num(x):
    try:
        if x is None or str(x).strip() == "":
            return None
        return float(str(x).replace(",", ".").strip())
    except ValueError:
        return None


def _type(x, mid=""):
    t = str(x or "").strip().lower()
    for k, al in TYPES.items():
        if t in al:
            return k
    m = str(mid).lower()
    for k, pre in (("column", "c-"), ("beam", "bm-"), ("footing", "ftg-")):
        if m.startswith(pre):
            return k
    return None


def load_results(pd: str) -> dict:
    """-> {"file", "sha256", "engineer": {...}, "members": [normalised], "errors": [...]} or None when no results file exists."""
    d = os.path.join(os.path.abspath(pd), "inputs", "data", "structure_calc")
    for fn in FILES:
        p = os.path.join(d, fn)
        if not os.path.isfile(p):
            continue
        with open(p, "rb") as fh:
            raw = fh.read()
        out = {"file": "inputs/data/structure_calc/" + fn, "sha256": hashlib.sha256(raw).hexdigest(), "engineer": {}, "members": [], "errors": []}
        rows = []
        try:
            if fn.endswith(".json"):
                j = json.loads(raw.decode("utf-8-sig"))
                out["engineer"] = j.get("engineer") or {} if isinstance(j, dict) else {}
                rows = (j.get("members") if isinstance(j, dict) else j) or []
            else:
                txt = raw.decode("utf-8-sig")
                dialect = csv.Sniffer().sniff(txt.splitlines()[0], delimiters=",;\t") if txt.strip() else csv.excel
                for r in csv.DictReader(txt.splitlines(), dialect=dialect):
                    rows.append({_key(k) or k: v for k, v in r.items()})
        except Exception as e:  # noqa: BLE001 - report, never crash the flow
            out["errors"].append("không đọc được %s: %s" % (fn, e))
            return out
        for i, r in enumerate(rows, 1):
            r = {(_key(k) or k): v for k, v in r.items()}
            mid = str(r.get("member_id") or "").strip()
            if not mid:
                out["errors"].append("dòng %d thiếu member_id" % i)
                continue
            t = _type(r.get("type"), mid)
            if t is None:
                out["errors"].append("%s: không rõ loại cấu kiện (%r)" % (mid, r.get("type")))
                continue
            m = {"member_id": mid, "type": t, "b_mm": _num(r.get("b_mm")), "h_mm": _num(r.get("h_mm")), "thickness_mm": _num(r.get("thickness_mm")),
                 "utilization": _num(r.get("utilization")), "rebar": (str(r.get("rebar")).strip() if r.get("rebar") not in (None, "") else None),
                 "load_case": r.get("load_case") or None, "note": r.get("note") or None}
            if t in ("column", "beam") and (m["b_mm"] is None or m["h_mm"] is None):
                out["errors"].append("%s: thiếu b_mm/h_mm" % mid); continue
            if t in ("slab",) and m["thickness_mm"] is None:
                out["errors"].append("%s: thiếu thickness_mm" % mid); continue
            out["members"].append(m)
        return out
    return None


def _model_members(spec: dict) -> dict:
    out = {}
    for c in spec.get("columns") or []:
        out[c["id"]] = {"type": "column", "size": sorted(map(float, c["size_mm"]))}
    for b in spec.get("beams") or []:
        out[b["id"]] = {"type": "beam", "size": [float(b["size_mm"][0]), float(b["size_mm"][1])]}      # (b, h): keep order
    for f in spec.get("footings") or []:
        out[f["id"]] = {"type": "footing", "thickness": float(f.get("thickness_mm") or 0), "rect": f.get("rect_mm")}
    for sl in spec.get("slabs") or []:
        if sl.get("elevated") is not False:
            out[sl["id"]] = {"type": "slab", "thickness": float(sl.get("thickness_mm") or 120)}
    return out


def compare(spec: dict, res: dict, rules: dict) -> dict:
    lim = float(rules["utilization_limit"]); tol = float(rules["size_tolerance_mm"])
    model = _model_members(spec)
    eng = {m["member_id"]: m for m in res["members"]}
    rows, counts = [], {"model_adequate": 0, "model_smaller": 0, "over_capacity": 0, "type_mismatch": 0, "only_in_engineer": 0, "only_in_model": 0}
    for mid, e in eng.items():
        mm = model.get(mid)
        row = {"member_id": mid, "type": e["type"], "engineer": {k: e[k] for k in ("b_mm", "h_mm", "thickness_mm", "rebar", "utilization", "load_case")}}
        if mm is None:
            row["result"] = "chi_co_trong_ban_tinh"; counts["only_in_engineer"] += 1
        elif mm["type"] != e["type"]:
            row["result"] = "khac_loai_cau_kien"; row["model_type"] = mm["type"]; counts["type_mismatch"] += 1
        else:
            if e["type"] == "column":
                es = sorted([e["b_mm"], e["h_mm"]]); ms = mm["size"]
                small = any(ms[i] + tol < es[i] for i in range(2)); row["model"] = {"size_mm": ms}
            elif e["type"] == "beam":
                es = [e["b_mm"], e["h_mm"]]; ms = mm["size"]
                small = ms[0] + tol < es[0] or ms[1] + tol < es[1]; row["model"] = {"size_mm": ms}
            elif e["type"] == "footing":
                es = [e["thickness_mm"] if e["thickness_mm"] is not None else e["h_mm"]]
                small = es[0] is not None and mm["thickness"] + tol < es[0]; row["model"] = {"thickness_mm": mm["thickness"]}
            elif e["type"] == "slab":
                es = [e["thickness_mm"]]
                small = es[0] is not None and mm["thickness"] + tol < es[0]; row["model"] = {"thickness_mm": mm["thickness"]}
            else:
                small = False
            row["result"] = "mo_hinh_nho_hon_ban_tinh" if small else "mo_hinh_khong_nho_hon"
            counts["model_smaller" if small else "model_adequate"] += 1
        u = e.get("utilization")
        if u is not None and u > lim:
            row["over_capacity"] = True; counts["over_capacity"] += 1
        rows.append(row)
    only_model = [mid for mid in model if mid not in eng]
    counts["only_in_model"] = len(only_model)
    return {"counts": counts, "rows": rows, "only_in_model": only_model[: int(rules["list_limit"])], "only_in_model_total": len(only_model)}


def build_report(pd: str, rev: str, spec: dict, rules: dict, signers: dict = None) -> dict:
    res = load_results(pd)
    base = {"schema": "cadfabric.structure_check.v1", "revision": rev, "limits": {"utilization_limit": rules["utilization_limit"], "size_tolerance_mm": rules["size_tolerance_mm"]},
            "disclaimer": "Máy chỉ đối chiếu số liệu kỹ sư cung cấp với mô hình; KHÔNG thẩm tra bản tính và KHÔNG xác nhận kết cấu an toàn."}
    if res is None:
        base.update(status="cho_du_lieu", message="chưa có structure_results.json/.csv trong inputs/data/structure_calc/; kết cấu vẫn là sơ bộ (giả định)")
        return base
    base.update(source={"file": res["file"], "sha256": res["sha256"]}, engineer=res["engineer"], parse_errors=res["errors"])
    sg = (signers or {}).get("structural") or {}
    base["registered_structural_signer"] = sg or None
    if not res["members"]:
        base.update(status="loi_du_lieu", message="không đọc được cấu kiện nào: " + "; ".join(res["errors"][:3]))
        return base
    cmp_ = compare(spec, res, rules)
    base.update(cmp_)
    c = cmp_["counts"]
    issues = c["model_smaller"] + c["over_capacity"] + c["type_mismatch"] + c["only_in_engineer"]
    base["status"] = "co_lech" if issues else "khop"
    base["message"] = ("%d/%d cấu kiện của kỹ sư khớp (mô hình không nhỏ hơn); %d mô hình nhỏ hơn, %d vượt khả năng theo kỹ sư, %d không có trong mô hình, %d cấu kiện mô hình chưa có trong bản tính"
                       % (c["model_adequate"], len(res["members"]), c["model_smaller"], c["over_capacity"], c["only_in_engineer"], cmp_["only_in_model_total"]))
    return base
