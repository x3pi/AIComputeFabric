"""Sun study for a building: solar position (NOAA algorithm), facade orientation, and per-opening direct-sun hours with self-shading.

Convention (same as adaptive_advisor): spec.site.north_angle_deg = n means the model +Y axis points to true bearing n (degrees clockwise
from north). Bearing of a model direction (dx, dy) = (n + atan2(dx, dy)) mod 360, so the front wall's outward normal (-Y) has bearing n+180.

Direct sun reaching an opening = sun above `min_sun_elevation_deg` AND the ray from a point 60 mm outside the opening centre toward the sun
hits none of the building's own shading elements (walls, slabs, beams, louvers, railings, ...). NOT modelled: neighbouring buildings,
trees, cloud, glass transmittance, diffuse light. Results are therefore an upper bound on direct sun hours.
"""
import datetime
import json
import math
import os

import numpy as np


def solar_position(lat_deg, lon_deg, date, minutes_local, utc_offset_h):
    """-> (azimuth_deg clockwise from north, elevation_deg). NOAA general solar position (fractional-year equations)."""
    doy = date.timetuple().tm_yday
    hour = minutes_local / 60.0
    g = 2 * math.pi / 365.0 * (doy - 1 + (hour - 12) / 24.0)
    eqt = 229.18 * (0.000075 + 0.001868 * math.cos(g) - 0.032077 * math.sin(g) - 0.014615 * math.cos(2 * g) - 0.040849 * math.sin(2 * g))
    decl = (0.006918 - 0.399912 * math.cos(g) + 0.070257 * math.sin(g) - 0.006758 * math.cos(2 * g) + 0.000907 * math.sin(2 * g)
            - 0.002697 * math.cos(3 * g) + 0.00148 * math.sin(3 * g))
    tst = (minutes_local + eqt + 4 * lon_deg - 60 * utc_offset_h) % 1440          # true solar time, minutes
    ha = math.radians(tst / 4 - 180)
    lat = math.radians(lat_deg)
    cz = math.sin(lat) * math.sin(decl) + math.cos(lat) * math.cos(decl) * math.cos(ha)
    zen = math.acos(max(-1, min(1, cz)))
    elev = 90 - math.degrees(zen)
    # azimuth from north, clockwise
    az = math.degrees(math.atan2(math.sin(ha), math.cos(ha) * math.sin(lat) - math.tan(decl) * math.cos(lat))) + 180
    return az % 360, elev


def sun_vector_model(az_deg, elev_deg, north_deg):
    """Unit vector from the building TOWARD the sun in model axes (x,y,z)."""
    a = math.radians(az_deg - north_deg)         # bearing relative to model +Y, clockwise  => x = sin, y = cos
    e = math.radians(elev_deg)
    return np.array([math.sin(a) * math.cos(e), math.cos(a) * math.cos(e), math.sin(e)])


def bearing_of(dx, dy, north_deg):
    return (north_deg + math.degrees(math.atan2(dx, dy))) % 360


def _utc_offset(site, lon, rules):
    """Clock offset only shifts the printed hours, but the day's shape depends on it: spec.site.utc_offset_h, else the rule's default
    inside the default country's longitude band, else the nearest 15-degree meridian."""
    if site.get("utc_offset_h") is not None:
        return float(site["utc_offset_h"])
    lo, hi = rules.get("default_lon_band", [102.0, 110.0])
    return float(rules["utc_offset_h"]) if lo <= lon <= hi else float(round(lon / 15.0))


def resolve_location(spec, rules):
    s = (spec or {}).get("site") or {}
    if s.get("latitude_deg") is not None and s.get("longitude_deg") is not None:
        lon = float(s["longitude_deg"])
        from_ifc = str(s.get("location_source") or "").upper().startswith("IFC")
        return {"lat": float(s["latitude_deg"]), "lon": lon, "name": (spec or {}).get("name") or s.get("name") or "toạ độ trong design_spec",
                "status": "FROM_IFC" if from_ifc else "USER_CONFIRMED", "utc_offset_h": _utc_offset(s, lon, rules),
                "note": "toạ độ lấy từ IfcSite của tệp IFC nhập (chưa ai xác nhận)" if from_ifc else
                        ("toạ độ do người dùng nhập; nguồn: " + str(s["location_source"])[5:].strip()) if str(s.get("location_source") or "").startswith("USER:")
                        else "toạ độ nhập trong design_spec.site"}
    L = rules["locations"]
    hay = " ".join(str(x) for x in (s.get("city"), s.get("name"), (spec or {}).get("name"), (spec or {}).get("project_id")) if x).lower().replace("-", " ").replace("_", " ")
    for key, c in L["cities"].items():
        if any(k in hay for k in c["keywords"]):
            return {"lat": c["lat"], "lon": c["lon"], "name": c["name"], "status": "ASSUMED", "utc_offset_h": float(rules["utc_offset_h"]),
                    "note": "đoán theo tên dự án/lô đất là %s (tâm thành phố, làm tròn 0,01°); nhập site.latitude_deg/longitude_deg để thay" % c["name"]}
    c = L["cities"][L["default"]]
    return {"lat": c["lat"], "lon": c["lon"], "name": c["name"], "status": "ASSUMED", "utc_offset_h": float(rules["utc_offset_h"]),
            "note": "KHÔNG có vị trí trong dữ liệu; tạm dùng %s. Kết quả chỉ để minh hoạ cho tới khi nhập toạ độ thật" % c["name"]}


def _tri_hit(orig, d, tris, tmax=1e9):
    """Möller–Trumbore, one ray vs N triangles (N,3,3) -> bool any hit with t in (1e-6, tmax)."""
    e1 = tris[:, 1] - tris[:, 0]; e2 = tris[:, 2] - tris[:, 0]
    p = np.cross(d, e2)
    det = np.einsum("ij,ij->i", e1, p)
    ok = np.abs(det) > 1e-12
    inv = np.where(ok, 1.0 / np.where(ok, det, 1.0), 0.0)
    t_ = orig - tris[:, 0]
    u = np.einsum("ij,ij->i", t_, p) * inv
    q = np.cross(t_, e1)
    v = (q @ d) * inv
    t = np.einsum("ij,ij->i", e2, q) * inv
    return bool(np.any(ok & (u >= 0) & (v >= 0) & (u + v <= 1) & (t > 1e-6) & (t < tmax)))


class Occluders:
    def __init__(self, meshes, classes):
        self.items = []
        for m in meshes.values():
            if m["cls"] in classes:
                tr = m["verts"][m["faces"]]
                self.items.append((m["min"], m["max"], tr))

    def blocked(self, orig, d):
        for lo, hi, tr in self.items:                                   # ray vs AABB (slab test) first
            with np.errstate(divide="ignore", invalid="ignore"):
                t1 = (lo - orig) / d; t2 = (hi - orig) / d
            tn = np.nanmax(np.minimum(t1, t2)); tf = np.nanmin(np.maximum(t1, t2))
            inside = np.all((orig >= lo) & (orig <= hi))
            if (tf >= max(tn, 0)) or inside:
                if _tri_hit(orig, d, tr):
                    return True
        return False


def _openings(spec):
    """-> [{id, kind, storey, host, centre(model mm xyz), normal(outward xy unit), width, height, bearing}]"""
    walls = {w["id"]: w for w in spec.get("walls") or []}
    elev = {s["id"]: float(s.get("elevation_mm") or 0) for s in spec.get("storeys") or []}
    cen = {}
    for sl in spec.get("slabs") or []:
        pts = sl.get("outline_mm") or sl.get("polygon_mm") or sl.get("points_mm")
        if pts:
            a = np.array(pts, dtype=float)
            cen[sl.get("storey_id")] = a[:, :2].mean(0)
    allp = np.array([[*w["start_mm"][:2]] for w in walls.values()] + [[*w["end_mm"][:2]] for w in walls.values()], dtype=float)
    centre_all = allp.mean(0) if len(allp) else np.zeros(2)
    n = float((spec.get("site") or {}).get("north_angle_deg") or 0.0)
    out = []
    for o in spec.get("openings") or []:
        w = walls.get(o.get("host_wall_id"))
        if not w or not w.get("is_exterior"):
            continue
        a = np.array(w["start_mm"][:2], dtype=float); b = np.array(w["end_mm"][:2], dtype=float)
        L = np.linalg.norm(b - a)
        if L < 1:
            continue
        u = (b - a) / L
        nrm = np.array([u[1], -u[0]])
        c0 = cen.get(w.get("storey_id"), centre_all)
        mid = (a + b) / 2
        if np.dot(mid - c0, nrm) < 0:
            nrm = -nrm
        pos = float(o.get("offset_mm") or 0) + float(o.get("width_mm") or 0) / 2
        xy = a + u * pos
        sill = float(o.get("sill_mm") if o.get("sill_mm") is not None else 0)
        z = elev.get(o.get("storey_id"), elev.get(w.get("storey_id"), 0.0)) + sill + float(o.get("height_mm") or 0) / 2
        out.append({"id": o["id"], "kind": o.get("kind"), "storey": o.get("storey_id"), "host": w["id"], "xy": xy, "z": z, "normal": nrm,
                    "width_mm": o.get("width_mm"), "height_mm": o.get("height_mm"), "bearing_deg": round(bearing_of(nrm[0], nrm[1], n), 1)})
    return out


def context_meshes(spec):
    """Neighbouring masses the user entered (spec["site_context"]["blocks"], model mm) as box meshes in the shading class."""
    out = {}
    cls = "IfcBuildingElementProxy"
    for i, b in enumerate(((spec.get("site_context") or {}).get("blocks")) or []):
        x0, y0, x1, y1 = [float(v) for v in b["rect_mm"]]
        z0 = float(b.get("z0_mm", 0.0)); z1 = z0 + float(b["height_mm"])
        v = np.array([[x, y, z] for x in (x0, x1) for y in (y0, y1) for z in (z0, z1)], dtype=float)
        f = np.array([[0, 1, 3], [0, 3, 2], [4, 6, 7], [4, 7, 5], [0, 4, 5], [0, 5, 1], [2, 3, 7], [2, 7, 6], [0, 2, 6], [0, 6, 4], [1, 5, 7], [1, 7, 3]])
        out["ctx%d" % i] = {"cls": cls, "verts": v, "faces": f, "min": v.min(0), "max": v.max(0)}
    return out


def run(spec, rules, meshes=None, ifc_path=None):
    n = float((spec.get("site") or {}).get("north_angle_deg") or 0.0)
    loc = resolve_location(spec, rules)
    ops = _openings(spec)
    occ = None
    if meshes is None and ifc_path:
        from .clash3d import _meshes
        meshes, _ = _meshes(ifc_path, set(rules["shade_classes"]))
    ctx = context_meshes(spec)
    if ctx:
        meshes = dict(meshes or {})
        meshes.update(ctx)
    if meshes is not None:
        occ = Occluders(meshes, set(rules["shade_classes"]) | ({"IfcBuildingElementProxy"} if ctx else set()))
    sc = spec.get("site_context") or {}
    ctx_status = ("da_xet: %d khối lân cận (%s)" % (len(ctx), sc.get("nguon", "")) if ctx else
                  ("da_khai_bao_khong_co_cong_trinh_lan_can (%s)" % sc.get("nguon", "") if sc.get("none") else "chua_xet: cận trên, chưa có số liệu nhà bên cạnh/cây"))
    step = int(rules["step_minutes"]); emin = float(rules["min_sun_elevation_deg"]); off = float(rules["sample_offset_mm"])
    lo, hi = rules["west_facing_deg"]
    res = {"location": loc, "north_angle_deg": n, "self_shading": occ is not None,
           "context_status": ctx_status,
           "not_modelled": ([] if (ctx or sc.get("none")) else ["nhà bên cạnh/đối diện"]) + ["cây", "mây", "độ truyền sáng của kính", "ánh sáng khuếch tán"], "dates": [], "openings": []}
    per = {o["id"]: {"id": o["id"], "kind": o["kind"], "storey": o["storey"], "host": o["host"], "bearing_deg": o["bearing_deg"],
                     "width_mm": o["width_mm"], "height_mm": o["height_mm"], "sun_hours": {}, "afternoon_hours": {}} for o in ops}
    for dd in rules["dates"]:
        date = datetime.date(2026, dd["month"], dd["day"])
        samples = []
        counts = {o["id"]: 0 for o in ops}; aft = {o["id"]: 0 for o in ops}
        for m in range(0, 1440, step):
            az, el = solar_position(loc["lat"], loc["lon"], date, m, loc["utc_offset_h"])
            if el < emin:
                continue
            samples.append((m, round(az, 1), round(el, 1)))
            sv = sun_vector_model(az, el, n)
            for o in ops:
                if np.dot([o["normal"][0], o["normal"][1], 0], sv) <= 1e-6:
                    continue                                                  # sun behind the facade
                org = np.array([o["xy"][0] + o["normal"][0] * off, o["xy"][1] + o["normal"][1] * off, o["z"]])
                if occ is not None and occ.blocked(org, sv):
                    continue
                counts[o["id"]] += 1
                if m / 60.0 >= rules["west_sun_afternoon_from_h"]:
                    aft[o["id"]] += 1
        h = step / 60.0
        for o in ops:
            per[o["id"]]["sun_hours"][dd["id"]] = round(counts[o["id"]] * h, 2)
            per[o["id"]]["afternoon_hours"][dd["id"]] = round(aft[o["id"]] * h, 2)
        res["dates"].append({"id": dd["id"], "label": dd["label"], "sunrise_h": round(samples[0][0] / 60, 2) if samples else None,
                             "sunset_h": round(samples[-1][0] / 60 + step / 60, 2) if samples else None,
                             "noon_elevation_deg": max((s[2] for s in samples), default=None)})
    res["openings"] = list(per.values())
    warn = []
    for o in res["openings"]:
        if lo <= o["bearing_deg"] <= hi and o["kind"] in ("window", "door", None, "glazed_door"):
            mx = max(o["afternoon_hours"].values() or [0])
            if mx >= rules["west_sun_warn_hours"]:
                warn.append({"opening": o["id"], "bearing_deg": o["bearing_deg"], "afternoon_sun_hours_max": mx,
                             "msg": "Cửa %s hướng ~%.0f° nhận nắng chiều tối đa %.2f giờ/ngày (ngưỡng tạm %.1f giờ): cân nhắc lam/chắn nắng" % (o["id"], o["bearing_deg"], mx, rules["west_sun_warn_hours"])})
    res["west_sun_warnings"] = warn
    by = {}
    for o in res["openings"]:
        k = "%d°" % (round(o["bearing_deg"] / 45) * 45 % 360)
        by.setdefault(k, 0)
        by[k] += 1
    res["openings_by_facade"] = by
    return res


def main(argv=None):
    """python -m cadfabric.arch.sun_study <design_spec.json> <model.ifc> <out.json> [--rules rules.json]"""
    import argparse, time
    ap = argparse.ArgumentParser(prog="sun_study"); ap.add_argument("spec"); ap.add_argument("ifc"); ap.add_argument("out"); ap.add_argument("--rules")
    a = ap.parse_args(argv)
    spec = json.load(open(a.spec, encoding="utf-8"))
    if a.rules:
        rules = json.load(open(a.rules, encoding="utf-8"))
    else:
        from .lib_store import load_sun_rules
        rules = load_sun_rules(spec=spec)
    t = time.time()
    r = run(spec, rules, ifc_path=a.ifc if os.path.isfile(a.ifc) else None)
    r["seconds"] = round(time.time() - t, 1)
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    json.dump(r, open(a.out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(json.dumps({"openings": len(r["openings"]), "warnings": len(r["west_sun_warnings"]), "seconds": r["seconds"], "location": r["location"]["name"], "status": r["location"]["status"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
