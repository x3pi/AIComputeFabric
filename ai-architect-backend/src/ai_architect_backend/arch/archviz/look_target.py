"""Look target: a client reference image -> measurable colour targets per facade part -> gate G16 + scene tuner.

The reference is usually a concept image (often AI-generated), so pixels are NOT copied; what is copied is the look
of each material class (wall, wood, shopfront glass with the lit interior behind it, curtains...) as a CIELAB colour.

  1. Every ArchViz run writes `reports/look_probe.json`: for the look shots, the ray-cast sample points of each look
     zone (archviz_rules.look_target.zones, by material) and the building front box in the frame.
  2. `extract_look_target` maps those points into the reference through the building box (ours: projected from the
     model; reference: detected on the sky, or given by a reviewer), samples a trimmed mean colour per zone and writes
     `inputs/reference/look_target.json` (status PROPOSED) plus an evidence image with every sampled point.
  3. A reviewer approves it once (`arch look-target --approve`). From then on `inject_look_zones` adds the zones with
     the reference colours as G12 colour zones (so `arch tune` can move data knobs toward them) and G16 reports the
     ΔE76 per zone.

Pure host module (PIL + numpy)."""
import datetime
import json
import os

LOOK_FILE = os.path.join("inputs", "reference", "look_target.json")


def _srgb_to_lab_arr(rgb):
    import numpy as np
    c = np.asarray(rgb, dtype=float) / 255.0
    c = np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)
    m = np.array([[0.4124, 0.3576, 0.1805], [0.2126, 0.7152, 0.0722], [0.0193, 0.1192, 0.9505]])
    xyz = c @ m.T / np.array([0.95047, 1.0, 1.08883])
    f = np.where(xyz > 0.008856, np.cbrt(xyz), 7.787 * xyz + 16.0 / 116.0)
    return np.stack([116 * f[..., 1] - 16, 500 * (f[..., 0] - f[..., 1]), 200 * (f[..., 1] - f[..., 2])], -1)


def detect_ref_box(img, facade_h_over_w: float = None, sky_min_b: float = 8.0, sky_min_l: float = 55.0,
                   min_height_frac: float = 0.8, ground_row_std: float = 9.0) -> list:
    """[x0, y0, x1, y1] (0..1) of the main building in a frontal reference.
    Sides and top: pixels that are not sky (bluish and bright) seen from the top edge, then the run of columns around
    the centre whose built height is >= min_height_frac of the centre column's (lower neighbours are left out).
    Bottom: where the sky beside a free-standing facade meets the ground; else the street (sidewalk/road rows are uniform across the facade width: lightness std < ground_row_std),
    scanning up from the image bottom. Concept images rarely keep the design's proportions, so the model's
    h/w (`facade_h_over_w`) is only a fallback when no street band is found. None = cannot tell (ask a reviewer)."""
    import numpy as np
    a = np.asarray(img.convert("RGB").resize((240, max(1, int(240 * img.size[1] / img.size[0])))), dtype=float)
    lab = _srgb_to_lab_arr(a)
    sky = (lab[..., 2] < -sky_min_b) & (lab[..., 0] > sky_min_l)
    h, w = sky.shape
    top = np.zeros(w, dtype=int)
    for x in range(w):
        nz = np.where(~sky[:, x])[0]
        top[x] = nz[0] if len(nz) else h
    built = h - top
    cx = w // 2
    if built[cx] < h * 0.2:
        return None
    thr = built[cx] * min_height_frac
    x0 = cx
    while x0 > 0 and built[x0 - 1] >= thr:
        x0 -= 1
    x1 = cx
    while x1 < w - 1 and built[x1 + 1] >= thr:
        x1 += 1
    if x1 - x0 < w * 0.15:
        return None
    y0 = float(np.median(top[x0:x1 + 1]))
    # free-standing facade (sky on both sides): the sky reaches the ground right beside the building
    side = [top[x] for x in list(range(max(0, x0 - 4), x0 - 1)) + list(range(x1 + 2, min(w, x1 + 5)))]
    if len(side) >= 4 and min(side) > y0 + (h - y0) * 0.6 and max(side) < h - 2:  # ... and the ground is in frame
        y1s = float(np.median(side))
        return [round(x0 / w, 4), round(y0 / h, 4), round((x1 + 1) / w, 4), round(min(1.0, y1s / h), 4)]
    # street band: from the bottom, rows whose lightness is uniform across the WHOLE width (a street runs past the
    # neighbours too; a plain facade wall alone does not make a band)
    row_std = lab[:, :, 0].std(axis=1)
    y = h - 1
    while y > y0 + (h - y0) * 0.5 and row_std[y] < ground_row_std:
        y -= 1
    y1 = None
    if y < h - 3:  # found a street band of at least a few rows
        # walk up past single noisy rows (paving joints) until 3 consecutive non-uniform rows = the facade
        yy = y
        while yy > y0 + (h - y0) * 0.5 and not all(row_std[yy - k] >= ground_row_std for k in range(3)):
            yy -= 1
        y1 = float(yy + 1)
    elif facade_h_over_w:
        y1 = y0 + (x1 + 1 - x0) * float(facade_h_over_w)
        if y1 > h * 1.02:
            return None
    if y1 is None or y1 - y0 < h * 0.2:
        return None
    return [round(x0 / w, 4), round(y0 / h, 4), round((x1 + 1) / w, 4), round(min(1.0, y1 / h), 4)]


def _trimmed_mean_rgb(samples, trim: float = 0.2):
    """Mean of the samples closest (CIELAB) to the median: drops the `2*trim` share furthest from the typical colour
    (a frame, a lamp, a leaf caught where a wall was expected), whichever side they are on."""
    import numpy as np
    s = np.asarray(samples, dtype=float)
    if len(s) == 0:
        return None
    lab = _srgb_to_lab_arr(s)
    d = np.linalg.norm(lab - np.median(lab, axis=0), axis=1)
    n_keep = max(3, int(round(len(s) * (1.0 - 2.0 * trim))))
    return s[np.argsort(d)[:n_keep]].mean(axis=0)


def _erode_points(zones: dict, cells: int) -> dict:
    """Keep only probe points whose grid neighbours within `cells` steps all belong to the same zone: a reference
    is never laid out exactly like the model, so points near a material edge land on the neighbouring part."""
    if cells <= 0:
        return zones

    def step(vals):
        vs = sorted(set(round(v, 5) for v in vals))
        ds = [b - a for a, b in zip(vs, vs[1:]) if b - a > 1e-5]
        return min(ds) if ds else None
    allp = [p for pts in zones.values() for p in pts]
    du, dv = step(p[0] for p in allp), step(p[1] for p in allp)
    if not du or not dv:
        return zones
    owner = {}
    for zid, pts in zones.items():
        for u, v in pts:
            owner[(round(u / du), round(v / dv))] = zid
    out = {}
    for zid, pts in zones.items():
        keep = []
        for u, v in pts:
            i, j = round(u / du), round(v / dv)
            if all(owner.get((i + a, j + b)) == zid for a in range(-cells, cells + 1) for b in range(-cells, cells + 1)):
                keep.append([u, v])
        out[zid] = keep
    return out


def _row_features(img, box, n: int = 160):
    """Per-row structure of the facade inside `box` (0..1): mean lightness, horizontal texture (mullions, slats),
    share of dark pixels; each z-scored within the image so tone differences do not matter, only layout."""
    import numpy as np
    W, H = img.size
    x0, x1 = int(box[0] * W), int(box[2] * W)
    y0, y1 = int(box[1] * H), int(box[3] * H)
    m = (x1 - x0) // 10
    crop = img.crop((x0 + m, y0, max(x0 + m + 2, x1 - m), max(y0 + 2, y1))).convert("RGB").resize((120, n))
    lab = _srgb_to_lab_arr(np.asarray(crop, dtype=float))
    L = lab[..., 0]
    f = np.stack([L.mean(axis=1), np.abs(np.diff(L, axis=1)).mean(axis=1), (L < 35).mean(axis=1),
                  np.hypot(lab[..., 1], lab[..., 2]).mean(axis=1)], axis=1)
    return (f - f.mean(axis=0)) / (f.std(axis=0) + 1e-6)


def _dtw_rows(fa, fb, band: float = 0.2, step_penalty: float = 0.3):
    """Monotonic row alignment model->reference (dynamic time warping). Returns map[i] = reference row for model
    row i. `band` = largest shift as a share of the height (floors are similar, never wildly different)."""
    import numpy as np
    n, m = len(fa), len(fb)
    cost = ((fa[:, None, :] - fb[None, :, :]) ** 2).sum(axis=2)
    D = np.full((n + 1, m + 1), np.inf)
    D[0, 0] = 0.0
    bw = max(2, int(band * max(n, m)))
    for i in range(1, n + 1):
        jc = int(round(i * m / n))
        for j in range(max(1, jc - bw), min(m, jc + bw) + 1):
            D[i, j] = cost[i - 1, j - 1] + min(D[i - 1, j - 1], D[i - 1, j] + step_penalty, D[i, j - 1] + step_penalty)
    i, j, path = n, m, []
    while i > 0 and j > 0:
        path.append((i - 1, j - 1))
        k = int(np.argmin([D[i - 1, j - 1], D[i - 1, j] + step_penalty, D[i, j - 1] + step_penalty]))
        i, j = (i - 1, j - 1) if k == 0 else ((i - 1, j) if k == 1 else (i, j - 1))
    mp = np.zeros(n)
    cnt = np.zeros(n)
    for a, b in path:
        mp[a] += b
        cnt[a] += 1
    return mp / np.maximum(cnt, 1)


def extract_look_target(project_dir: str, rev: str, ref_path: str, cfg: dict, shot: str = None, ref_box: list = None,
                        zone_boxes: dict = None) -> dict:
    """Write inputs/reference/look_target.json (PROPOSED) + an evidence JPG; returns the record."""
    import numpy as np
    from PIL import Image, ImageDraw
    probe_p = os.path.join(project_dir, "revisions", rev, "archviz", "reports", "look_probe.json")
    if not os.path.isfile(probe_p):
        raise FileNotFoundError(f"chưa có {probe_p}: chạy `arch archviz` cho {rev} trước (với archviz_rules.look_target)")
    with open(probe_p, encoding="utf-8") as f:
        probe = json.load(f)
    shots = [s for s in probe if (shot is None or s.startswith(shot))]
    if not shots:
        raise ValueError(f"look_probe.json không có ảnh {shot or ''} (có: {list(probe)})")
    sname = sorted(shots)[0]
    pr = probe[sname]
    box = pr.get("box_uv")
    if not box:
        raise ValueError("không xác định được khung nhà trong ảnh của mình (box_uv rỗng)")
    img = Image.open(ref_path).convert("RGB")
    W, H = img.size
    res = pr.get("res") or [1, 1]
    h_over_w = ((box[3] - box[1]) * res[1]) / max(1e-6, (box[2] - box[0]) * res[0])
    rbox = ref_box or detect_ref_box(img, facade_h_over_w=h_over_w)
    box_src = "reviewer" if ref_box else "auto_sky"
    if not rbox:
        raise ValueError("không tự nhận được khung nhà trên ảnh mẫu: truyền --ref-box x0,y0,x1,y1 (tỉ lệ 0..1)")
    # vertical alignment: floor heights in a concept image rarely match the design -> align row structure (DTW)
    # between our own render of the same shot and the reference; linear when our render is missing
    vmap, NROW = None, 160
    rdir = os.path.join(project_dir, "revisions", rev, "archviz", "renders")
    own = next((os.path.join(rdir, d, sname) for d in ("final", "") if os.path.isfile(os.path.join(rdir, d, sname))), None)
    if own and cfg.get("align", "rows") == "rows":
        own_img = Image.open(own).convert("RGB")
        vmap = _dtw_rows(_row_features(own_img, box, NROW), _row_features(img, rbox, NROW), float(cfg.get("align_band", 0.2)))

    def t_ref(t):
        if vmap is None:
            return t
        k = min(NROW - 1, max(0, t * NROW - 0.5))
        k0 = int(k)
        k1 = min(NROW - 1, k0 + 1)
        return (vmap[k0] + (vmap[k1] - vmap[k0]) * (k - k0) + 0.5) / NROW
    px = np.asarray(img, dtype=float)
    r = int(cfg.get("sample_radius_px", 2))
    zones, ev = {}, img.copy()
    dr = ImageDraw.Draw(ev)
    dr.rectangle((rbox[0] * W, rbox[1] * H, rbox[2] * W, rbox[3] * H), outline=(255, 0, 255), width=3)
    palette = [(255, 60, 60), (60, 200, 255), (255, 200, 0), (120, 255, 120), (255, 120, 255), (255, 255, 255)]
    raw = pr.get("zones") or {}
    min_n = int(cfg.get("min_samples", 25))
    eroded = {c: _erode_points(raw, c) for c in range(int(cfg.get("erode_cells", 2)), -1, -1)}
    erode_used = {}
    for zid in raw:  # deepest erosion that still leaves enough points, per zone
        for c in sorted(eroded, reverse=True):
            if len(eroded[c].get(zid) or []) >= min_n or c == 0:
                erode_used[zid] = c
                break
    for zi, zid in enumerate(sorted(raw)):
        pts = eroded[erode_used[zid]].get(zid) or []
        samples = []
        zb = (zone_boxes or {}).get(zid)
        if zb:  # reviewer drew where this part is on the reference: sample that region on a grid instead
            bx0, by0, bx1, by1 = (int(zb[0] * W), int(zb[1] * H), int(zb[2] * W), int(zb[3] * H))
            nx, ny = 12, 8
            for a in range(nx):
                for b in range(ny):
                    x = int(bx0 + (a + 0.5) * (bx1 - bx0) / nx)
                    y = int(by0 + (b + 0.5) * (by1 - by0) / ny)
                    if r <= x < W - r and r <= y < H - r:
                        samples.append(px[y - r:y + r + 1, x - r:x + r + 1].reshape(-1, 3).mean(axis=0))
            dr.rectangle((bx0, by0, bx1, by1), outline=palette[zi % len(palette)], width=3)
            pts = []
        for u, v in pts:
            s = (u - box[0]) / max(1e-6, box[2] - box[0])
            t = (v - box[1]) / max(1e-6, box[3] - box[1])
            if not (0.0 <= s <= 1.0 and 0.0 <= t <= 1.0):
                continue
            x = int(round((rbox[0] + s * (rbox[2] - rbox[0])) * W))
            y = int(round((rbox[1] + t_ref(t) * (rbox[3] - rbox[1])) * H))
            if not (r <= x < W - r and r <= y < H - r):
                continue
            samples.append(px[y - r:y + r + 1, x - r:x + r + 1].reshape(-1, 3).mean(axis=0))
            col = palette[zi % len(palette)]
            dr.ellipse((x - 3, y - 3, x + 3, y + 3), outline=col, width=2)
        rec = {"samples": len(samples), "erode_cells": erode_used[zid]} if not zb else {"samples": len(samples), "reviewer_box": list(zb)}
        if len(samples) >= int(cfg.get("min_samples", 25)):
            m = _trimmed_mean_rgb(samples, float(cfg.get("trim", 0.2)))
            lab = _srgb_to_lab_arr(m.reshape(1, 3))[0]
            slab = _srgb_to_lab_arr(np.asarray(samples, dtype=float))
            # mean distance to the median colour: a 50/50 mix of two parts must read as spread (a median would not)
            spread = float(np.mean(np.linalg.norm(slab - np.median(slab, axis=0), axis=1)))
            reliable = spread <= float(cfg.get("spread_max", 15.0))
            rec.update({"target_hex": "#%02X%02X%02X" % tuple(int(round(c)) for c in m),
                        "lab": [round(float(lab[0]), 1), round(float(lab[1]), 1), round(float(lab[2]), 1)],
                        "spread_de": round(spread, 1), "reliable": reliable})
            if not reliable:
                rec["note"] = ("màu trên ảnh mẫu ở các điểm của vùng này lẫn nhiều thứ (ảnh mẫu bố trí khác thiết kế): "
                               "không dùng trừ khi người duyệt chọn rõ (--zones)")
        else:
            rec["note"] = "quá ít điểm rơi vào khung nhà trên ảnh mẫu: không dùng vùng này"
        zones[zid] = rec
        flag = "" if rec.get("reliable", False) else "  (KHÔNG DÙNG)"
        dr.text((10, 10 + zi * 18), f"{zid}: {rec.get('target_hex', '-')} n={len(samples)} spread={rec.get('spread_de', '-')}{flag}",
                fill=palette[zi % len(palette)])
    out_dir = os.path.join(project_dir, os.path.dirname(LOOK_FILE))
    os.makedirs(out_dir, exist_ok=True)
    ev_p = os.path.join(out_dir, f"look_target_evidence_{os.path.splitext(sname)[0]}.jpg")
    ev.save(ev_p, quality=88)
    rec_all = {"schema": 1, "status": "PROPOSED", "shot_prefix": sname.split("_")[0] + "_", "shot": sname,
               "reference": os.path.abspath(ref_path), "reference_box": rbox, "reference_box_source": box_src, "vertical_align": "rows_dtw" if vmap is not None else "linear",
               "model_box_uv": box, "from_rev": rev, "zones": zones, "evidence": ev_p,
               "created_at": datetime.datetime.now().isoformat(timespec="seconds")}
    with open(os.path.join(project_dir, LOOK_FILE), "w", encoding="utf-8") as f:
        json.dump(rec_all, f, ensure_ascii=False, indent=2)
    return rec_all


def approve_look_target(project_dir: str, by: str, zones: list = None) -> dict:
    """Approve the proposed target. `zones` = the reviewer's explicit choice (may include zones marked unreliable);
    default = the zones that measured reliable."""
    p = os.path.join(project_dir, LOOK_FILE)
    with open(p, encoding="utf-8") as f:
        rec = json.load(f)
    zr = rec.get("zones") or {}
    if zones:
        unknown = [z for z in zones if z not in zr or not zr[z].get("target_hex")]
        if unknown:
            raise ValueError(f"vùng không có màu đích: {unknown}")
        rec["use_zones"] = list(zones)
    else:
        rec["use_zones"] = sorted(z for z, v in zr.items() if v.get("target_hex") and v.get("reliable", True))
    rec["status"] = "APPROVED"
    rec["approved_by"] = by
    rec["approved_at"] = datetime.datetime.now().isoformat(timespec="seconds")
    with open(p, "w", encoding="utf-8") as f:
        json.dump(rec, f, ensure_ascii=False, indent=2)
    return rec


def load_approved(project_dir: str) -> dict:
    p = os.path.join(project_dir, LOOK_FILE)
    if not os.path.isfile(p):
        return None
    with open(p, encoding="utf-8") as f:
        rec = json.load(f)
    return rec if rec.get("status") == "APPROVED" else None


def inject_look_zones(av_rules: dict, project_dir: str) -> dict:
    """av_rules with the approved look zones appended to scene_checks.color_zones (flag look=True). Unchanged when
    there is no approved target."""
    rec = load_approved(project_dir)
    cfg = av_rules.get("look_target") or {}
    if not rec:
        return av_rules
    zdefs = {z["zone_id"]: z for z in cfg.get("zones") or [] if isinstance(z, dict) and z.get("zone_id")}
    tol = float(cfg.get("lightness_tol", 6.0))
    extra = []
    for zid, zr in (rec.get("zones") or {}).items():
        if not zr.get("target_hex") or zid not in zdefs or zid not in (rec.get("use_zones") or rec.get("zones") or {}):
            continue
        z = dict(zdefs[zid])
        z.update({"albedo_hex": zr["target_hex"], "shots": [rec.get("shot_prefix") or "01_"], "look": True,
                  "delta_c_warn": float(z.get("delta_c_warn", cfg.get("delta_c_warn", 5.0))),
                  "delta_c_fail": float(z.get("delta_c_fail", cfg.get("delta_c_fail", 15.0))),
                  "lightness_min_warn": -tol, "lightness_max_warn": tol})
        extra.append(z)
    out = dict(av_rules)
    sck = dict(out.get("scene_checks") or {})
    sck["color_zones"] = [z for z in (sck.get("color_zones") or []) if not (isinstance(z, dict) and z.get("look"))] + extra
    out["scene_checks"] = sck
    return out


def evaluate_g16_look(scene_color_rows: list, cfg: dict, approved: dict) -> dict:
    """G16: rendered colour of each look zone vs the approved reference colour (ΔE76 on the same facade parts).
    No approved reference -> PASS with 'không áp dụng' (nothing to compare, nothing claimed)."""
    from . import qa
    if not approved:
        return qa._gate("G16_look_target", "PASS", "Không có ảnh mẫu đã duyệt (inputs/reference/look_target.json): không áp dụng.", [],
                        rows=[])
    rows = [r for r in scene_color_rows or [] if r.get("look")]
    warn_e, fail_e = float(cfg.get("delta_e_warn", 8.0)), float(cfg.get("delta_e_fail", 15.0))
    issues, warns, out_rows = [], [], []
    for r in rows:
        de = r.get("delta_e76")
        st = "UNKNOWN" if de is None else ("FAIL" if de > fail_e else "WARN" if de > warn_e else "PASS")
        out_rows.append({"zone_id": r.get("zone_id"), "shot": r.get("shot"), "render_hex": r.get("mean_hex"),
                         "reference_hex": r.get("albedo_hex"), "delta_e76": de, "delta_l": r.get("delta_l"),
                         "delta_c": r.get("delta_c"), "status": st})
        if st == "FAIL":
            issues.append(f"{r.get('zone_id')} ΔE={de} (ảnh {r.get('mean_hex')} vs mẫu {r.get('albedo_hex')})")
        elif st == "WARN":
            warns.append(f"{r.get('zone_id')} ΔE={de}")
    if not out_rows:
        return qa._gate("G16_look_target", "UNKNOWN", "Có ảnh mẫu đã duyệt nhưng không đo được vùng nào trong ảnh render.", [],
                        rows=[])
    enforce = cfg.get("enforce", "warn")
    st = "FAIL" if (issues and enforce == "fail") else "PASS"
    mean_de = round(sum(r["delta_e76"] for r in out_rows if r["delta_e76"] is not None) /
                    max(1, sum(1 for r in out_rows if r["delta_e76"] is not None)), 2)
    summ = f"{len(out_rows)} vùng so với ảnh mẫu, ΔE76 trung bình {mean_de}" + \
        (f"; vượt ngưỡng (enforce={enforce}): {issues}" if issues else "") + (f"; cảnh báo: {warns}" if warns else "")
    return qa._gate("G16_look_target", st, summ, issues if enforce == "fail" else [], warnings=warns + issues,
                    rows=out_rows, mean_delta_e76=mean_de)
