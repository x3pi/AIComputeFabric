"""Quantitative `G01..G10` Hard Gates, Binary GLB PBR Inspector, Before/After A/B Contact Sheet & 100-Pt Visual Critic (`qa.py`)."""
from ... import tunables as _tn
import json
import math
import os
import struct
import numpy as np
from PIL import Image, ImageDraw, ImageFont
from ... import advisors, config
from ...llm import LLM
from .director import TokenUsageLedger, _extract_json_obj, compute_file_sha256


def inspect_glb_binary(glb_path: str) -> dict:
    """Parse glTF 2.0 binary `.glb` header & JSON chunk directly to measure exact node, mesh, material, texture & image counts!"""
    if not os.path.isfile(glb_path):
        return {"valid": False, "error": "missing_file"}
    size_b = os.path.getsize(glb_path)
    with open(glb_path, "rb") as f:
        hdr = f.read(20)
        if len(hdr) < 20:
            return {"valid": False, "error": "truncated_header"}
        magic, version, total_len, chunk_len, chunk_type = struct.unpack("<IIIII", hdr)
        if magic != 0x46546C67 or version != 2 or chunk_type != 0x4E4F534A:
            return {"valid": False, "error": f"invalid_gltf_header(magic={hex(magic)},v={version})"}
        jbytes = f.read(chunk_len)
    g = json.loads(jbytes.decode("utf-8"))
    nodes = g.get("nodes") or []
    return {
        "valid": True,
        "size_bytes": size_b,
        "size_mb": round(size_b / (1024.0 * 1024.0), 2),
        "nodes_count": len(nodes),
        "meshes_count": len(g.get("meshes") or []),
        "materials_count": len(g.get("materials") or []),
        "textures_count": len(g.get("textures") or []),
        "images_count": len(g.get("images") or []),
        "sample_node_names": [n.get("name", "") for n in nodes[:12]],
    }


def inspect_render_exposure(img_path: str) -> dict:
    """Quantitative histogram audit (`G07_render`): rejects black frames, blown-out white frames, or corrupt resolutions."""
    if not os.path.isfile(img_path):
        return {"ok": False, "file": os.path.basename(img_path), "error": "missing"}
    im = Image.open(img_path).convert("RGB")
    w, h = im.size
    arr = np.asarray(im, dtype=np.float32)
    luma = 0.2126 * arr[:, :, 0] + 0.7152 * arr[:, :, 1] + 0.0722 * arr[:, :, 2]
    mean_l = float(np.mean(luma))
    p99 = float(np.percentile(luma, 99))
    clipped_hi = float(np.mean(luma >= 253.0) * 100.0)
    clipped_lo = float(np.mean(luma <= 2.0) * 100.0)
    is_blue_hour = "blue_hour" in os.path.basename(img_path).lower()
    min_mean = 10.0 if is_blue_hour else 22.0
    ok = (w >= 800 and h >= 500) and (min_mean <= mean_l <= 242.0) and (clipped_hi <= 28.0) and (clipped_lo <= (75.0 if is_blue_hour else 45.0))
    return {
        "ok": bool(ok),
        "file": os.path.basename(img_path),
        "resolution": [w, h],
        "mean_luma": round(mean_l, 1),
        "p99_luma": round(p99, 1),
        "clipped_white_pct": round(clipped_hi, 2),
        "clipped_black_pct": round(clipped_lo, 2),
    }


def build_before_after_contact_sheet(baseline_renders_dir: str, archviz_renders_dir: str, out_png: str,
                                    before_label: str = "BASELINE") -> str | None:
    """Create a side-by-side Before (`Baseline Solid-Color`) vs After (`ArchViz PBR + CC0 Botanicals + HDRI`) board."""
    pairs = []
    from ..render_views import find_main_interior_render
    main_int = os.path.basename(find_main_interior_render(archviz_renders_dir))
    for shot in ("01_facade_shift_lens.png", "02_axonometric_3d.png", "04_shopfront_eyelevel.png", main_int):
        p_old = os.path.join(baseline_renders_dir, shot)
        p_new = os.path.join(archviz_renders_dir, shot)
        if os.path.isfile(p_old) and os.path.isfile(p_new):
            pairs.append((shot, p_old, p_new))
    if not pairs:
        return None

    cell_w, cell_h = 720, 500
    pad, header_h = 20, 64
    board_w = pad * 3 + cell_w * 2
    board_h = header_h + len(pairs) * (cell_h + pad) + pad
    board = Image.new("RGB", (board_w, board_h), (18, 22, 28))
    draw = ImageDraw.Draw(board)
    try:
        _basic = getattr(getattr(ImageFont, "Layout", None), "BASIC", 0)
        font_hdr = ImageFont.truetype("/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf", 22, layout_engine=_basic)
        font_lbl = ImageFont.truetype("/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf", 15, layout_engine=_basic)
    except Exception:  # noqa: BLE001
        font_hdr = ImageFont.load_default()
        font_lbl = font_hdr

    draw.text((pad, 18), f"BEFORE ({before_label.lower()}, cùng camera)", fill=(203, 213, 225), font=font_hdr)
    draw.text((pad * 2 + cell_w, 18), "AFTER (ArchViz, cùng camera)", fill=(134, 239, 172), font=font_hdr)

    for idx, (shot, p_old, p_new) in enumerate(pairs):
        y0 = header_h + idx * (cell_h + pad)
        from PIL import ImageOps
        for x_cell, p_img in ((pad, p_old), (pad * 2 + cell_w, p_new)):
            im_c = ImageOps.contain(Image.open(p_img).convert("RGB"), (cell_w, cell_h), Image.Resampling.LANCZOS)  # keep aspect, no stretch
            board.paste(im_c, (x_cell + (cell_w - im_c.width) // 2, y0 + (cell_h - im_c.height) // 2))
        draw.rectangle([pad, y0, pad + 310, y0 + 28], fill=(15, 23, 42))
        draw.text((pad + 10, y0 + 5), f"{before_label} · {shot}", fill=(226, 232, 240), font=font_lbl)
        draw.rectangle([pad * 2 + cell_w, y0, pad * 2 + cell_w + 330, y0 + 28], fill=(20, 83, 45))
        draw.text((pad * 2 + cell_w + 10, y0 + 5), f"ARCHVIZ PBR · {shot}", fill=(240, 253, 244), font=font_lbl)

    os.makedirs(os.path.dirname(out_png), exist_ok=True)
    board.save(out_png, quality=92)
    return out_png


def build_before_after_contact_sheet_pair(p_before: str, p_after: str, out_jpg: str, labels=("TRƯỚC", "SAU")) -> str | None:
    """Two images side by side (same camera), labelled — tuner evidence."""
    from PIL import ImageOps
    try:
        a, b = Image.open(p_before).convert("RGB"), Image.open(p_after).convert("RGB")
    except OSError:
        return None
    a, b = ImageOps.contain(a, (900, 900)), ImageOps.contain(b, (900, 900))
    board = Image.new("RGB", (a.width + b.width + 30, max(a.height, b.height) + 50), (18, 22, 28))
    board.paste(a, (10, 40))
    board.paste(b, (a.width + 20, 40))
    d = ImageDraw.Draw(board)
    try:  # Vietnamese labels need a font with the diacritics
        fnt = ImageFont.truetype("/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf", 20,
                                 layout_engine=getattr(getattr(ImageFont, "Layout", None), "BASIC", 0))
    except Exception:  # noqa: BLE001
        fnt = ImageFont.load_default()
    d.text((14, 8), labels[0], fill=(226, 232, 240), font=fnt)
    d.text((a.width + 24, 8), labels[1], fill=(134, 239, 172), font=fnt)
    os.makedirs(os.path.dirname(out_jpg), exist_ok=True)
    board.save(out_jpg, quality=88)
    return out_jpg


def _numeric_leaves(obj, prefix: str = "") -> dict:
    out = {}
    if isinstance(obj, dict):
        for k, v in obj.items():
            out.update(_numeric_leaves(v, f"{prefix}.{k}" if prefix else str(k)))
    elif isinstance(obj, (list, tuple)):
        for i, v in enumerate(obj):
            out.update(_numeric_leaves(v, f"{prefix}[{i}]"))
    elif isinstance(obj, bool):
        out[prefix] = obj
    elif isinstance(obj, (int, float)):
        out[prefix] = float(obj)
    elif isinstance(obj, str):
        out[prefix] = obj
    return out


def geometry_deviation(base_spec: dict, post_spec: dict, collections: list, tol_mm: float) -> dict:
    """Element-by-element comparison of every numeric/string field (ids, GUIDs, coordinates, sizes).
    Reports the measured max deviation, not an assumed 0."""
    diffs, max_dev, n_el = [], 0.0, 0
    for coll in collections:
        b = {(x.get("ifc_guid") or x.get("id")): x for x in (base_spec.get(coll) or [])}
        p = {(x.get("ifc_guid") or x.get("id")): x for x in (post_spec.get(coll) or [])}
        if set(b) != set(p):
            diffs.append(f"{coll}: ids {len(b)} -> {len(p)}")
            continue
        for k, be in b.items():
            n_el += 1
            lb, lp = _numeric_leaves(be), _numeric_leaves(p[k])
            for path in set(lb) | set(lp):
                vb, vp = lb.get(path), lp.get(path)
                if isinstance(vb, float) and isinstance(vp, float) and not isinstance(vb, bool):
                    d = abs(vb - vp)
                    max_dev = max(max_dev, d if path.endswith("_mm") or "_mm[" in path or "mm" in path else 0.0)
                    if d > tol_mm:
                        diffs.append(f"{coll}/{k}.{path}: {vb} -> {vp}")
                elif vb != vp:
                    diffs.append(f"{coll}/{k}.{path}: {vb!r} -> {vp!r}")
    return {"diffs": diffs, "max_dev_mm": round(max_dev, 3), "elements": n_el}


def _door_points(spec: dict) -> list:
    walls_by_id = {w["id"]: w for w in (spec.get("walls") or [])}
    pts = []
    for op in spec.get("openings") or []:
        if op.get("kind") == "door" and op.get("host_wall_id") in walls_by_id:
            hw = walls_by_id[op["host_wall_id"]]
            x1, y1 = float(hw["start_mm"][0]), float(hw["start_mm"][1])
            x2, y2 = float(hw["end_mm"][0]), float(hw["end_mm"][1])
            L = max(1.0, math.hypot(x2 - x1, y2 - y1))
            off = float(op.get("offset_mm") or 0.0) + float(op.get("width_mm") or 900.0) * 0.5
            pts.append((op["storey_id"], (x1 + (x2 - x1) / L * off) / 1000.0, (y1 + (y2 - y1) / L * off) / 1000.0, op["id"]))
    return pts


def _gate(gid: str, status: str, summary: str, issues: list, **extra) -> dict:
    return {"gate": gid, "status": status, "ok": status == "PASS", "summary": summary, "issues": issues, **extra}


def evaluate_g01_to_g10_gates(
    pre_hashes: dict[str, str],
    post_hashes: dict[str, str],
    base_spec: dict,
    post_spec: dict,
    issues_data: dict,
    scene_manifest: dict,
    approved_reg: dict[str, dict],
    baseline_glb_info: dict,
    archviz_glb_info: dict,
    render_files: list[str],
    required_delivery_files: list[str],
    pre_issues_data: dict = None,
    rules: dict = None,
    render_only_stripped: bool = False,
) -> dict:
    """Hard gates G01..G10 (CLAUDE_ARCHVIZ_ENGINE §15). Each gate is PASS / FAIL / UNKNOWN from measured data;
    missing evidence is UNKNOWN, never PASS. Thresholds come from `archviz_rules.json` (gates)."""
    if rules is None:
        from .director import load_archviz_rules
        rules = load_archviz_rules(base_spec)
    G = rules.get("gates") or {}
    gates = []
    placements = list(scene_manifest.get("placements") or [])
    resolved = [r for r in (scene_manifest.get("resolved_group_replacements") or []) if r.get("status") == "REPLACED"]
    all_objs = placements + resolved

    # G01 input integrity: SHA-256 of engineering inputs unchanged.
    changed = sorted(k for k, v in pre_hashes.items() if post_hashes.get(k) != v)
    if len(pre_hashes) < 3:
        gates.append(_gate("G01_input_integrity", "UNKNOWN", f"Chỉ có {len(pre_hashes)} tệp kỹ thuật để băm (cần >= 3).", sorted(pre_hashes)))
    else:
        gates.append(_gate("G01_input_integrity", "FAIL" if changed else "PASS",
                           f"SHA-256 không đổi cho {len(pre_hashes)} tệp: {', '.join(sorted(pre_hashes))}." if not changed else f"Tệp bị đổi: {changed}", changed))

    # G02 geometry: every field of protected elements compared within tolerance.
    tol = float(G.get("geometry_tolerance_mm", 1.0))
    gd = geometry_deviation(base_spec, post_spec, G.get("geometry_collections") or [], tol)
    gates.append(_gate("G02_geometry_fidelity", "FAIL" if gd["diffs"] else ("PASS" if gd["elements"] else "UNKNOWN"),
                       f"So {gd['elements']} cấu kiện từng trường; sai lệch đo được lớn nhất {gd['max_dev_mm']} mm (dung sai {tol} mm)." if not gd["diffs"]
                       else f"{len(gd['diffs'])} sai khác hình học", gd["diffs"][:50], measured_max_dev_mm=gd["max_dev_mm"], tolerance_mm=tol))

    # G03 epistemic: original issues (code+field) and Null/BLOCKED states all still present; every new object has provenance & a known role.
    def _iss_keys(d):
        return {(i.get("code"), i.get("field"), i.get("severity")) for i in ((d or {}).get("issues") or [])}
    allowed_roles = set(G.get("allowed_roles") or [])
    unprov = [o["object_id"] for o in all_objs if not o.get("provenance")]
    badrole = [o["object_id"] for o in all_objs if o.get("role") not in allowed_roles]
    if pre_issues_data is None or not (issues_data or {}).get("issues") and not (pre_issues_data or {}).get("issues"):
        gates.append(_gate("G03_epistemic_preservation", "UNKNOWN" if not (unprov or badrole) else "FAIL",
                           "Không có ledger issues gốc để đối chiếu." + (f" Thiếu provenance/role: {len(unprov) + len(badrole)}" if (unprov or badrole) else ""), unprov + badrole))
    else:
        lost = sorted(str(k) for k in _iss_keys(pre_issues_data) - _iss_keys(issues_data))
        st = "FAIL" if (lost or unprov or badrole) else "PASS"
        gates.append(_gate("G03_epistemic_preservation", st,
                           f"Giữ {len(_iss_keys(pre_issues_data))}/{len(_iss_keys(pre_issues_data))} issues gốc; {len(all_objs)} đối tượng diễn họa đều có provenance & role hợp lệ." if st == "PASS"
                           else f"Mất issue: {len(lost)}; thiếu provenance: {len(unprov)}; role lạ: {len(badrole)}", lost + unprov + badrole))

    # G04 license: every used asset APPROVED with redistribution right (GLB is delivered).
    used = sorted(set(scene_manifest.get("used_asset_ids") or []) | {o["asset_id"] for o in resolved})
    # Render-only models (vault, redistribute_model = false) are allowed only when Blender confirmed it stripped them
    # from the delivered GLB/.blend; textures/HDRIs always need redistribution rights (they are embedded).
    render_only = [a for a in used if approved_reg.get(a) and not approved_reg[a].get("redistribute_model")]
    bad_lic = [a for a in used if not approved_reg.get(a) or approved_reg[a].get("review_status") != "APPROVED"
               or (not approved_reg[a].get("redistribute_model") and not (render_only_stripped and approved_reg[a].get("kind") == "model_3d"))]
    gates.append(_gate("G04_asset_license", "FAIL" if bad_lic else "PASS",
                       (f"{len(used)} asset dùng đều có bản ghi license APPROVED + quyền phân phối lại"
                        + (f"; {len(render_only)} mẫu chỉ-render đã gỡ khỏi GLB/.blend bàn giao." if render_only else "."))
                       if not bad_lic else f"Chưa duyệt license / không được phân phối lại: {bad_lic}", bad_lic, render_only_assets=render_only))

    # G05 material: GLB carries textures, every mapped PBR file exists on disk, and no real-size asset is distorted.
    tex_cnt = int(archviz_glb_info.get("textures_count") or 0)
    img_cnt = int(archviz_glb_info.get("images_count") or 0)
    missing_maps = []
    for aid in used:
        r = approved_reg.get(aid) or {}
        if r.get("kind") == "pbr_texture":
            for slot, f in (r.get("files") or {}).items():
                if r.get("local_dir") and not os.path.isfile(os.path.join(r["local_dir"], f.get("file", ""))):
                    missing_maps.append(f"{aid}:{slot}")
    lo, hi = G.get("scale_factor_range") or [0.8, 1.25]
    distorted = [f"{o['object_id']} x{o['scale_factor']}" for o in placements if o.get("scale_factor") and not (lo <= float(o["scale_factor"]) <= hi)]
    g05_iss = ([] if (tex_cnt > 0 and img_cnt > 0) else [f"GLB textures={tex_cnt}, images={img_cnt}"]) + missing_maps + distorted
    gates.append(_gate("G05_material_pbr", "FAIL" if g05_iss else "PASS",
                       f"GLB {tex_cnt} textures/{img_cnt} images; 0 map thiếu; 0 asset scale méo (khoảng {lo}-{hi})." if not g05_iss
                       else f"{len(missing_maps)} map thiếu; {len(distorted)} asset scale ngoài {lo}-{hi}; GLB tex={tex_cnt}", g05_iss[:60]))

    # G06 spatial: door zones + room containment for floor-standing objects; UNKNOWN without door data.
    doors = _door_points(base_spec)
    dz = float(G.get("door_clearance_m", 0.75))
    skip_rel = set(G.get("door_clearance_skip_relations") or [])
    spaces = {sp["id"]: sp for sp in (base_spec.get("spaces") or [])}
    margin = float(G.get("room_containment_margin_m", 0.05))
    contain_rel = set(G.get("room_containment_relations") or [])
    clashes, outside, unknown_room = [], [], []
    for o in all_objs:
        x, y = float(o["location_m"][0]), float(o["location_m"][1])
        if o.get("relation") not in skip_rel:
            for d_sid, dx, dy, did in doors:
                if d_sid == o.get("storey_id") and math.hypot(x - dx, y - dy) < dz:
                    clashes.append(f"{o['object_id']} cách cửa {did} {math.hypot(x - dx, y - dy):.2f} m < {dz} m")
        if o.get("relation") in contain_rel:
            sp = spaces.get(o.get("space_id"))
            if not sp:
                unknown_room.append(o["object_id"])
                continue
            rx, ry, rw, rd = [float(v) / 1000.0 for v in sp["rect_mm"]]
            if not (rx - margin <= x <= rx + rw + margin and ry - margin <= y <= ry + rd + margin):
                outside.append(f"{o['object_id']} ngoài phòng {sp['id']}")
    people = scene_manifest.get("people_figures") or []
    if not doors:
        st6 = "UNKNOWN"
    else:
        st6 = "FAIL" if (clashes or outside) else "PASS"
    gates.append(_gate("G06_spatial_clearance", st6,
                       (f"{len(all_objs)} đối tượng: 0 chặn cửa (r={dz} m, {len(doors)} cửa), 0 nằm ngoài phòng; {len(unknown_room)} không rõ phòng." if st6 == "PASS"
                        else ("Không có dữ liệu cửa để kiểm tra." if st6 == "UNKNOWN" else f"{len(clashes)} chặn cửa; {len(outside)} ngoài phòng"))
                       + (" Chưa kiểm tra người (không có mẫu người hợp lệ)." if not people else ""),
                       clashes + outside, people_checked=bool(people), unknown_room=unknown_room))

    # G07 render integrity: histogram check of every delivered frame.
    exp_audits = [inspect_render_exposure(p) for p in render_files]
    bad_renders = [a["file"] for a in exp_audits if not a["ok"]]
    min_r = int(G.get("min_render_files", 5))
    st7 = "FAIL" if bad_renders else ("PASS" if len(render_files) >= min_r else "FAIL")
    gates.append(_gate("G07_render_integrity", st7,
                       f"{len(render_files)} ảnh: 0 đen/cháy sáng theo histogram (chưa kiểm tra clipping hình học bằng mask)." if st7 == "PASS"
                       else (f"Ảnh lỗi phơi sáng: {bad_renders}" if bad_renders else f"Chỉ {len(render_files)} ảnh < {min_r}"),
                       bad_renders, exposure_metrics=exp_audits))

    # G08 viewer: binary GLB structure + budget (full glTF validator / viewer interaction not run here -> stated).
    glb_ok = bool(archviz_glb_info.get("valid")) and archviz_glb_info.get("meshes_count", 0) >= int(G.get("glb_min_meshes", 50)) and float(archviz_glb_info.get("size_mb", 999)) <= float(G.get("glb_max_mb", 65.0))
    gates.append(_gate("G08_viewer_glb", "PASS" if glb_ok else "FAIL",
                       f"GLB đọc được ({archviz_glb_info.get('size_mb')} MB, {archviz_glb_info.get('meshes_count')} meshes). Chưa chạy Khronos glTF-Validator & thử thao tác viewer.",
                       [] if glb_ok else [str(archviz_glb_info)]))

    # G09 BOQ isolation.
    zero_roles = set(G.get("zero_cost_roles") or [])
    polluted = [o["object_id"] for o in all_objs if (o.get("role") in zero_roles or o.get("relation") == "REPLACES_PRIMITIVE_GROUP") and int(o.get("boq_impact_vnd") or 0) != 0]
    boq_known = "boq.xlsx" in pre_hashes
    boq_hash_ok = boq_known and pre_hashes.get("boq.xlsx") == post_hashes.get("boq.xlsx")
    st9 = "UNKNOWN" if not boq_known else ("PASS" if (not polluted and boq_hash_ok) else "FAIL")
    gates.append(_gate("G09_boq_isolation", st9,
                       "boq.xlsx byte-identical; 0 đồng từ đối tượng diễn họa." if st9 == "PASS" else ("Không có boq.xlsx để băm." if st9 == "UNKNOWN" else "BOQ bị ảnh hưởng"),
                       polluted + ([] if (boq_hash_ok or not boq_known) else ["boq.xlsx hash modified"])))

    # G10 delivery: every listed file exists.
    missing_deliv = [os.path.basename(p) for p in required_delivery_files if not p or not os.path.isfile(p)]
    gates.append(_gate("G10_delivery_completeness", "FAIL" if missing_deliv else "PASS",
                       f"Đủ {len(required_delivery_files)} tệp bàn giao được liệt kê." if not missing_deliv else f"Thiếu tệp: {missing_deliv}", missing_deliv))

    counts = {k: sum(1 for g in gates if g["status"] == k) for k in ("PASS", "FAIL", "UNKNOWN")}
    return {"passed": counts["PASS"], "failed": counts["FAIL"], "unknown": counts["UNKNOWN"], "total": len(gates),
            "all_ok": counts["PASS"] == len(gates), "gates": gates}



def _srgb_to_lab(rgb) -> tuple:
    """sRGB (0..255) -> CIE L*a*b* (D65)."""
    def lin(c):
        c = c / 255.0
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = (lin(float(v)) for v in rgb[:3])
    x = (0.4124564 * r + 0.3575761 * g + 0.1804375 * b) / 0.95047
    y = (0.2126729 * r + 0.7151522 * g + 0.0721750 * b) / 1.0
    z = (0.0193339 * r + 0.1191920 * g + 0.9503041 * b) / 1.08883

    def f(t):
        return t ** (1.0 / 3.0) if t > 0.008856 else (7.787 * t + 16.0 / 116.0)
    fx, fy, fz = f(x), f(y), f(z)
    return (116.0 * fy - 16.0, 500.0 * (fx - fy), 200.0 * (fy - fz))


def _hex_to_rgb(h: str) -> tuple:
    h = (h or "#FFFFFF").lstrip("#")
    return tuple(int(h[k:k + 2], 16) for k in (0, 2, 4))


def measure_paint_fidelity(paint_masks: dict, renders_dir: str, pc: dict) -> list:
    """For each rendered shot + paint zone: mean colour of the pixels that the Blender ray-cast mask says are that
    paint (no guessed regions), compared with the design albedo in L*a*b*. ΔC (chroma, a*b*) is gated because L*
    depends on lighting/exposure; ΔL and ΔE76 are reported."""
    import math
    rows = []
    for shot, zones in (paint_masks or {}).items():
        img_p = os.path.join(renders_dir, shot)
        if not os.path.isfile(img_p):
            continue
        im = Image.open(img_p).convert("RGB")
        w, h = im.size
        px = im.load()
        for z in zones:
            pts = z.get("points_uv") or []
            row = {"shot": shot, "zone_id": z.get("zone_id"), "albedo_hex": z.get("albedo_hex"), "samples": len(pts),
                   "source": z.get("source") or "cladding", "look": bool(z.get("look"))}
            if len(pts) < int(pc.get("min_samples", 40)):
                row["status"] = "UNKNOWN"
                rows.append(row)
                continue
            acc = [0.0, 0.0, 0.0]
            for u, v in pts:
                c = px[min(w - 1, int(u * w)), min(h - 1, int(v * h))]
                for k in range(3):
                    acc[k] += c[k]
            mean = [a / len(pts) for a in acc]
            if pc.get("evidence_dir"):
                # evidence: the exact sampled pixels drawn on the render (reviewers can see what was measured)
                try:
                    ov = im.copy()
                    dr = ImageDraw.Draw(ov)
                    for u, v in pts:
                        x, y = int(u * w), int(v * h)
                        dr.ellipse((x - 3, y - 3, x + 3, y + 3), outline=(255, 0, 255), width=2)
                    os.makedirs(pc["evidence_dir"], exist_ok=True)
                    ev = os.path.join(pc["evidence_dir"], f"paint_mask_{z.get('zone_id')}_{os.path.splitext(shot)[0]}.jpg")
                    ov.thumbnail((1200, 1200))
                    ov.save(ev, quality=85)
                    row["evidence_png"] = ev
                except OSError:
                    pass
            L1, a1, b1 = _srgb_to_lab(mean)
            L0, a0, b0 = _srgb_to_lab(_hex_to_rgb(z.get("albedo_hex")))
            dc = math.hypot(a1 - a0, b1 - b0)
            row.update({"mean_hex": "#%02X%02X%02X" % tuple(int(round(v)) for v in mean),
                        "lab_render": [round(L1, 1), round(a1, 1), round(b1, 1)], "lab_design": [round(L0, 1), round(a0, 1), round(b0, 1)],
                        "delta_c": round(dc, 2), "delta_l": round(L1 - L0, 1), "delta_e76": round(math.sqrt(dc * dc + (L1 - L0) ** 2), 2),
                        # per-zone tolerance (e.g. grained wood) falls back to the paint_check defaults
                        "status": "FAIL" if dc > float(z.get("delta_c_fail") or pc.get("delta_c_fail", 12.0)) else (
                            "WARN" if dc > float(z.get("delta_c_warn") or pc.get("delta_c_warn", 6.0)) else "PASS")})
            if row["status"] == "PASS" and z.get("lightness_min_warn") is not None and row["delta_l"] < float(z["lightness_min_warn"]):
                row["status"] = "WARN"  # right hue but far darker than designed (e.g. near-black chairs)
                row["note"] = f"ΔL {row['delta_l']} < {z['lightness_min_warn']}"
            if row["status"] == "PASS" and z.get("lightness_max_warn") is not None and row["delta_l"] > float(z["lightness_max_warn"]):
                row["status"] = "WARN"  # right hue but washed out (e.g. a sidewalk pushed to white)
                row["note"] = f"ΔL {row['delta_l']} > {z['lightness_max_warn']}"
            for k_l in ("lightness_min_warn", "lightness_max_warn", "delta_c_warn"):
                if z.get(k_l) is not None:
                    row[k_l] = z[k_l]
            rows.append(row)
    return rows


def evaluate_g11_fidelity(instancing_stats: dict, paint_rows: list, rules: dict) -> dict:
    """G11 reference & cladding fidelity (deterministic part): no procedural placeholder of a fail category left in
    the delivered scene + painted facade chroma within threshold. No paint measurement -> UNKNOWN (never PASS)."""
    fid = rules.get("fidelity") or {}
    leak = ((instancing_stats or {}).get("placeholders") or {}).get("leak_by_category")
    issues = []
    if leak is None:
        issues.append("không có số liệu rò rỉ primitive (Blender không báo)")
    else:
        for cat in fid.get("leak_fail_categories") or []:
            if int(leak.get(cat) or 0) > 0:
                issues.append(f"placeholder_leak:{cat}={leak[cat]}")
    paint_fail = [r for r in paint_rows if r.get("status") == "FAIL"]
    for r in paint_fail:
        issues.append(f"paint_chroma:{r['zone_id']}@{r['shot']} ΔC={r['delta_c']} (đo {r['mean_hex']} vs {r['albedo_hex']})")
    measured = [r for r in paint_rows if r.get("status") in ("PASS", "WARN", "FAIL")]
    if issues and (leak is not None or paint_fail):
        st = "FAIL"
    elif leak is None or not measured:
        st = "UNKNOWN"
    else:
        st = "PASS"
    warn = [f"{r['zone_id']}@{r['shot']} ΔC={r['delta_c']}" for r in paint_rows if r.get("status") == "WARN"]
    summ = (f"0 khối giả còn sót ({', '.join(fid.get('leak_fail_categories') or [])}); màu sơn ΔC tối đa "
            f"{max([r['delta_c'] for r in measured] or [0])}" + (f"; cảnh báo: {warn}" if warn else "")) if st == "PASS" else (
            "; ".join(issues) if issues else "Chưa đo được màu sơn (không có mask / ảnh mặt tiền trong phạm vi render)")
    return _gate("G11_reference_and_cladding_fidelity", st, summ, issues, paint=paint_rows, placeholder_leak=leak)


_CLASS_COLORS = [(80, 140, 255), (90, 90, 90), (230, 150, 60), (60, 170, 80), (240, 220, 120), (200, 80, 200), (120, 220, 220)]


def _frame_value_status(v: float, lim: dict) -> str:
    if "min_fail" in lim and v < float(lim["min_fail"]) or "max_fail" in lim and v > float(lim["max_fail"]):
        return "FAIL"
    if "min_warn" in lim and v < float(lim["min_warn"]) or "max_warn" in lim and v > float(lim["max_warn"]):
        return "WARN"
    return "PASS"


def g12_item_key(row: dict) -> str:
    return f"frame_{row['class']}@{row['shot']}" if row.get("class") else f"scene_color:{row.get('zone_id')}@{row.get('shot')}"


def g12_item_badness(row: dict, unknown: float = 10.0) -> float:
    """How far one G12 item is outside its WARN band (0 = inside). Frame: percentage points outside min/max_warn.
    Colour: ΔC above delta_c_warn + ΔL outside lightness_min/max_warn (both CIELAB units). UNKNOWN = `unknown`."""
    if row.get("class"):
        v, lim = float(row.get("share") or 0.0) * 100.0, row.get("limits") or {}
        lo = float(lim["min_warn"]) * 100.0 if "min_warn" in lim else None
        hi = float(lim["max_warn"]) * 100.0 if "max_warn" in lim else None
        return round(max(0.0, (lo - v) if lo is not None else 0.0) + max(0.0, (v - hi) if hi is not None else 0.0), 3)
    if row.get("delta_c") is None:
        return unknown
    b = max(0.0, float(row["delta_c"]) - float(row.get("delta_c_warn") or 6.0))
    dl = float(row.get("delta_l") or 0.0)
    if row.get("lightness_min_warn") is not None:
        b += max(0.0, float(row["lightness_min_warn"]) - dl)
    if row.get("lightness_max_warn") is not None:
        b += max(0.0, dl - float(row["lightness_max_warn"]))
    return round(b, 3)


def evaluate_g12_scene(scene_frames: dict, scene_color_rows: list, checks: dict, renders_dir: str = None,
                       evidence_dir: str = None) -> dict:
    """G12 scene composition & scene colours (deterministic, ray-cast). Frame shares per class vs data limits
    (scene_checks.frame, keyed by shot prefix) + scene colour zones (sidewalk, curtain seen through glass, chairs...).
    enforce='warn' reports failures without failing the gate (thresholds not yet approved by the office)."""
    frame_rows, issues, warns = [], [], []
    for shot, fr in sorted((scene_frames or {}).items()):
        lims = next((v for k, v in (checks.get("frame") or {}).items() if shot.startswith(k)), {}) or {}
        fracs = fr.get("fractions") or {}
        for cls, lim in lims.items():
            if not isinstance(lim, dict):
                continue
            v = float(fracs.get(cls, 0.0))
            st = _frame_value_status(v, lim)
            frame_rows.append({"shot": shot, "class": cls, "share": round(v, 4), "limits": lim, "status": st})
            (issues if st == "FAIL" else warns if st == "WARN" else []).append(f"frame_{cls}:{shot} {v:.0%}")
        if renders_dir and evidence_dir and fr.get("grid_rows"):
            try:  # evidence: class map drawn over the render
                im = Image.open(os.path.join(renders_dir, shot)).convert("RGB")
                rows_g = fr["grid_rows"]
                gh, gw = len(rows_g), max(len(r) for r in rows_g)
                ov = Image.new("RGB", im.size)
                d = ImageDraw.Draw(ov)
                cw, ch = im.size[0] / gw, im.size[1] / gh
                for iy, r in enumerate(rows_g):
                    for ix, c in enumerate(r):
                        col = _CLASS_COLORS[int(c) % len(_CLASS_COLORS)] if c.isdigit() else (0, 0, 0)
                        d.rectangle((ix * cw, iy * ch, (ix + 1) * cw, (iy + 1) * ch), fill=col)
                out = Image.blend(im, ov, 0.45)
                dl = ImageDraw.Draw(out)
                for i, k in enumerate(fr.get("classes") or []):
                    dl.rectangle((10, 10 + i * 26, 30, 30 + i * 26), fill=_CLASS_COLORS[i % len(_CLASS_COLORS)])
                    dl.text((36, 12 + i * 26), f"{k} {fracs.get(k, 0):.0%}", fill=(255, 255, 255))
                os.makedirs(evidence_dir, exist_ok=True)
                ev = os.path.join(evidence_dir, f"scene_classes_{os.path.splitext(shot)[0]}.jpg")
                out.thumbnail((1200, 1200))
                out.save(ev, quality=85)
                frame_rows.append({"shot": shot, "evidence_png": ev})
            except OSError:
                pass
    for r in scene_color_rows or []:
        if r.get("status") == "FAIL":
            issues.append(f"scene_color:{r['zone_id']}@{r['shot']} ΔC={r.get('delta_c')} (đo {r.get('mean_hex')} vs {r.get('albedo_hex')})")
        elif r.get("status") == "WARN":
            warns.append(f"{r['zone_id']}@{r['shot']} ΔC={r.get('delta_c')} ΔL={r.get('delta_l')}")
    measured = [r for r in frame_rows if r.get("status")] + [r for r in scene_color_rows or [] if r.get("status") in ("PASS", "WARN", "FAIL")]
    enforce = checks.get("enforce", "fail")
    if not measured:
        st = "UNKNOWN"
        summ = "Chưa đo được bố cục/màu cảnh (không có ảnh nằm trong scene_checks)"
    elif issues and enforce == "fail":
        st = "FAIL"
        summ = "; ".join(issues)
    else:
        st = "PASS"
        summ = (f"Đo {len(measured)} mục bố cục/màu cảnh" + (f"; vượt ngưỡng (enforce=warn): {issues}" if issues else "")
                + (f"; cảnh báo: {warns}" if warns else ""))
    return _gate("G12_scene_composition", st, summ, issues, warnings=warns, frame=frame_rows, scene_colors=scene_color_rows or [],
                 enforce=enforce)


def evaluate_g13_design_furniture(resolved_groups: list, rules: dict) -> dict:
    """G13: furniture that the design places (and that renders as a real model with a design role) must keep the
    design's size. A real-size model replacing a design chair is measured against the design slot: plan footprint
    (longest side) and height. Limits are data (gates.design_furniture_fidelity); VISUAL_ONLY dressing is skipped."""
    cfg = (rules.get("gates") or {}).get("design_furniture_fidelity") or {}
    roles = set(cfg.get("roles") or ["APPROVED_PRODUCT", "ENGINEERING", "DESIGN_PROPOSAL"])
    fp_max = float(cfg.get("footprint_ratio_max", 1.10))
    h_max = float(cfg.get("height_ratio_max", 1.15))
    rows, issues = [], []
    for r in resolved_groups or []:
        if r.get("status") != "REPLACED" or r.get("role") not in roles:
            continue
        slot = r.get("slot_m") or [0, 0, 0]
        fp = float(r.get("footprint_ratio") or 0)
        hr = round(float(r.get("real_height_m") or 0) / float(slot[2]), 3) if float(slot[2] or 0) > 0 else None
        bad = fp > fp_max or (hr is not None and hr > h_max)
        rows.append({"object_id": r.get("object_id"), "asset_id": r.get("asset_id"), "slot_m": slot,
                     "footprint_ratio": fp, "height_ratio": hr, "ok": not bad})
        if bad:
            issues.append(f"{r.get('object_id')}: {r.get('asset_id')} footprint x{fp} (≤{fp_max}), height x{hr} (≤{h_max})")
    n_bad = len(issues)
    if not rows:
        return _gate("G13_design_furniture_fidelity", "PASS", "Không có đồ nội thất thiết kế nào được thay bằng mẫu thật.", [], rows=[])
    status = "FAIL" if n_bad and cfg.get("enforce", "fail") == "fail" else "PASS"
    summ = (f"{len(rows)} đồ nội thất của thiết kế được thay mẫu thật; {n_bad} lệch kích thước quá giới hạn "
            f"(mặt bằng ≤ x{fp_max}, cao ≤ x{h_max}) so với mô hình thiết kế.")
    return _gate("G13_design_furniture_fidelity", status, summ, issues[:40], rows=rows, warnings=issues[:40] if status == "PASS" else [])


def evaluate_g14_model_consistency(spec: dict, cat_items: dict, model_inventory: dict) -> dict:
    """G14: the 3D model the pictures are rendered from carries the SAME built geometry as the single geometry
    source (stair treads / landings / plan extent; real dining chairs per set), measured from the scene meshes."""
    from ..model_consistency import compare_inventory, expected_inventory
    if not model_inventory or model_inventory.get("error"):
        return _gate("G14_model_consistency", "FAIL", "Không đo được kiểm kê mô hình 3D: " + str((model_inventory or {}).get("error", "thiếu")), [])
    issues = compare_inventory(expected_inventory(spec, cat_items), model_inventory, "mô hình 3D")
    exp = expected_inventory(spec, cat_items)
    summ = (f"Mô hình 3D khớp hình học dựng: {len(exp['stairs'])} cầu thang, {sum(exp['chairs'].values())} ghế" if not issues
            else f"{len(issues)} sai lệch giữa mô hình 3D và hình học dựng")
    return _gate("G14_model_consistency", "FAIL" if issues else "PASS", summ, issues[:40])


def evaluate_g15_photoreal_edge_lock(photoreal_report: dict | None, rules: dict = None) -> dict:
    """G15: Stage-2 Photoreal Pass must keep strict geometric edge IoU, SSIM, and signboard typography fidelity
    against the untouched Blender Cycles truth renders archived in `renders/cycles_truth/`."""
    if not photoreal_report or photoreal_report.get("skipped"):
        why = (photoreal_report or {}).get("reason", "disabled")
        return _gate(
            "G15_photoreal_edge_lock",
            "PASS",
            f"Photoreal Pass không chạy ({why}); giữ nguyên ảnh Cycles gốc.",
            [],
        )
    rows = list(photoreal_report.get("results") or [])
    truth_dir = str(photoreal_report.get("cycles_truth_dir") or "")
    has_truth = bool(truth_dir and os.path.isdir(truth_dir))
    if not rows:
        return _gate("G15_photoreal_edge_lock", "UNKNOWN", "Photoreal Pass không có ảnh kết quả để kiểm định.", [])
    issues = []
    ious, ssims, sigs = [], [], []
    if not has_truth:
        issues.append("missing cycles_truth archive")
    for r in rows:
        if r.get("edge_iou") is not None:
            ious.append(float(r["edge_iou"]))
        if r.get("ssim") is not None:
            ssims.append(float(r["ssim"]))
        if r.get("signage_ssim") is not None:
            sigs.append(float(r["signage_ssim"]))
        if not r.get("ok") and not r.get("fallback_to_cycles"):
            issues.append(f"{r.get('shot')}: {', '.join(r.get('issues') or ['lock_failed'])}")
    n_fb = sum(1 for r in rows if r.get("fallback_to_cycles"))
    min_iou = round(min(ious), 3) if ious else None
    min_ssim = round(min(ssims), 3) if ssims else None
    min_sig = round(min(sigs), 3) if sigs else None
    st = "FAIL" if issues else "PASS"
    summ = (
        f"Khóa hình học {len(rows)} ảnh ({len(photoreal_report.get('promoted_shots') or [])} ảnh photoreal, {n_fb} fallback Cycles): "
        f"min Edge-IoU={min_iou}, min SSIM={min_ssim}"
        + (f", min Signage-SSIM={min_sig}" if min_sig is not None else "")
        if st == "PASS"
        else f"{len(issues)} ảnh vượt ngưỡng khóa hình học: {'; '.join(issues[:6])}"
    )
    return _gate(
        "G15_photoreal_edge_lock",
        st,
        summ,
        issues[:40],
        min_edge_iou=min_iou,
        min_ssim=min_ssim,
        min_signage_ssim=min_sig,
        promoted_count=len(photoreal_report.get("promoted_shots") or []),
        fallback_count=n_fb,
    )


def append_gate(gates_res: dict, gate: dict) -> dict:
    gates = list(gates_res.get("gates") or []) + [gate]
    counts = {k: sum(1 for g in gates if g["status"] == k) for k in ("PASS", "FAIL", "UNKNOWN")}
    return {"passed": counts["PASS"], "failed": counts["FAIL"], "unknown": counts["UNKNOWN"], "total": len(gates),
            "all_ok": counts["PASS"] == len(gates), "gates": gates}

def run_visual_critic_100pt(
    spec: dict,
    ab_sheet_path: str,
    blue_hour_path: str,
    stair_or_interior_path: str,
    gate_results: dict,
    ledger: TokenUsageLedger = None,
    cfg: dict = None,
    reference_paths: list = None,
    facade_path: str = "",
    cladding: list = None,
    audit: bool = False,
    measured: dict = None,
) -> dict:
    """Agent `A10_VisualCritic`: Independent external model (`Claude`) A/B evaluation using the 8-category 100-point rubric.
    With `reference_paths` (client photos) + `audit`, it must also compare the facade render 1:1 with the reference
    and return `facade_material_audit` per cladding zone (material family, orientation, colour, glass/lights)."""
    import base64
    import io
    c = cfg or config.load()
    ext_id, ext_mod, ext_eff, ext_vis, ext_lbl = advisors.resolve_external_reviewer(c, "qwen")
    use_id = ext_id or "claude"
    refs = [p for p in (reference_paths or []) if p and os.path.isfile(p)][:2]
    img_paths = [p for p in refs + [facade_path, ab_sheet_path, blue_hour_path, stair_or_interior_path] if p and os.path.isfile(p)]
    img_paths = list(dict.fromkeys(img_paths))
    imgs = []
    for cp in img_paths:
        try:
            im_pil = Image.open(cp).convert("RGB")
            im_pil.thumbnail((1440, 1440))
            buf_j = io.BytesIO()
            im_pil.save(buf_j, format="JPEG", quality=85)
            imgs.append({
                "name": ("REFERENCE_" if cp in refs else "") + os.path.splitext(os.path.basename(cp))[0] + ".jpg",
                "mime": "image/jpeg",
                "data": base64.b64encode(buf_j.getvalue()).decode("ascii"),
            })
        except Exception:  # noqa: BLE001
            pass

    sys_p = (
        "Bạn là Giám khảo Diễn họa Kiến trúc Độc lập (A10 Visual Critic). Quan sát bảng so sánh BEFORE vs AFTER, ảnh chập tối Blue Hour và ảnh Nội thất/Cầu thang. "
        "Chấm điểm khách quan theo đúng Rubric 100 điểm của ArchViz Studio: "
        "`geometry_fidelity` (/20), `material_pbr` (/15), `lighting_atmosphere` (/15), `furniture_props` (/15), "
        "`people_landscape` (/10), `camera_composition` (/10), `architectural_coherence` (/10), `technical_cleanliness` (/5). "
        "Trả về DUY NHẤT 1 JSON hợp lệ: "
        '{"total_score_100": 88, "rubric_breakdown": {"geometry_fidelity": 19, "material_pbr": 13, "lighting_atmosphere": 14, "furniture_props": 13, "people_landscape": 8, "camera_composition": 9, "architectural_coherence": 9, "technical_cleanliness": 4}, '
        '"ab_improvements_vi": ["..."], "remaining_limitations_vi": ["..."]}'
        " Nếu có `measured_by_raycast`: đó là SỐ ĐO máy (tỷ lệ khung hình theo lớp, màu đo trên đúng pixel của vật liệu); "
        "dùng để hiểu ảnh, không viết nhận xét trái với số đo."
    )
    if audit and refs:
        sys_p += (
            " ẢNH CÓ TIỀN TỐ REFERENCE_ LÀ ẢNH MẪU CỦA KHÁCH. So 1-1 ảnh mặt tiền render (01_...) với ảnh mẫu và thêm vào JSON khoá "
            '"facade_material_audit": {"overall_material_match_pct": <0-100>, "cladding_checks": [{"zone": "...", "expected": "...", '
            '"observed_material": "...", "observed_orientation": "vertical|horizontal|grid_panel|running_bond|stacked_bond|isotropic|mismatch", '
            '"color_deviation_note": "...", "status": "PASS|WARN|FAIL"}], "glass_and_lighting": {"observed_defects": "...", "status": "PASS|WARN|FAIL"}, '
            '"context_and_furniture": {"observed_defects": "...", "status": "PASS|WARN|FAIL"}}. '
            "Một mục cho mỗi vùng ốp trong `cladding_zones` VÀ mỗi vật liệu/hướng ốp thấy trong ảnh mẫu mà render thiếu. Chỉ ghi điều nhìn thấy; không đoán."
        )
    usr_p = json.dumps({
        "project": spec.get("name"),
        "cladding_zones": [{k: z.get(k) for k in ("zone_id", "label_vi", "material_family", "orientation", "module_mm", "joint_gap_mm", "albedo_hex")}
                           for z in (cladding or [])] if audit else None,
        "hard_gates": {g["gate"]: g.get("status", "PASS" if g.get("ok") else "FAIL") for g in gate_results["gates"]},
        "inspected_files": [x["name"] for x in imgs],
        "measured_by_raycast": measured or None,
    }, ensure_ascii=False)

    try:
        llm = LLM(c, timeout=_tn.get("arch.archviz.qa.run_visual_critic_100pt_2.timeout_s"))
        reply, u = advisors.chat_model(
            c, use_id, llm, sys_p, usr_p, timeout=_tn.get("arch.archviz.qa.run_visual_critic_100pt.timeout_s"), max_tokens=2600 if (audit and refs) else 1200, temperature=0.15,
            images=imgs if (imgs and (ext_vis if ext_id else True)) else None,
            vision=bool(imgs),
            submodel=ext_mod or None, effort=ext_eff or None,
        )
        if ledger is not None:
            ledger.record("A10_VisualCritic_External", use_id, ext_lbl or use_id, u)
        parsed = _extract_json_obj(reply)
        if isinstance(parsed, dict) and "total_score_100" in parsed:
            parsed["reviewer_model"] = ext_lbl or use_id
            return normalize_critic_result(parsed, gate_results, spec)
    except Exception as exc:  # noqa: BLE001
        return {
            "reviewer_model": ext_lbl or use_id,
            "total_score_100": None,
            "note": f"External critic skipped/unavailable: {str(exc)[:160]}",
            "ab_improvements_vi": [],
            "remaining_limitations_vi": [],
        }
    return {"reviewer_model": ext_lbl or use_id, "total_score_100": None, "ab_improvements_vi": [], "remaining_limitations_vi": []}



def aggregate_critic_panel(results: list, target: float = 85.0, previous: dict = None, min_delta: float = 0.0) -> dict:
    """Median of N independent critic runs (an LLM judgement drifts ~±3 between runs). The run whose total equals the
    median keeps its text; totals, per-rubric medians and the spread are recorded. With `previous` (last panel), the
    change is called significant only when it exceeds the larger of the two spreads, `min_delta` (data: critic.min_significant_delta,
    the drift measured between panels on the same images) and 1 point."""
    import statistics
    scored = [r for r in results if isinstance(r, dict) and r.get("total_score_100") is not None]
    if not scored:
        out = dict(results[0]) if results else {"total_score_100": None}
        out["panel"] = {"runs": len(results), "scored": 0}
        return out
    totals = sorted(float(r["total_score_100"]) for r in scored)
    med = statistics.median(totals)
    pick = min(scored, key=lambda r: abs(float(r["total_score_100"]) - med))
    keys = sorted({k for r in scored for k in (r.get("rubric_breakdown") or {})})
    rub = {}
    for k in keys:
        vals = [float(r["rubric_breakdown"][k]) for r in scored if (r.get("rubric_breakdown") or {}).get(k) is not None]
        rub[k] = statistics.median(vals) if vals else None
    out = dict(pick)
    out["total_score_100"] = med
    out["rubric_breakdown"] = rub
    panel = {"runs": len(results), "scored": len(scored), "totals": totals, "median": med, "min": totals[0], "max": totals[-1],
             "spread": round(totals[-1] - totals[0], 1), "aggregate": "median"}
    if previous and previous.get("median") is not None:
        delta = round(med - float(previous["median"]), 1)
        band = max(1.0, float(min_delta or 0), float(previous.get("spread") or 0), panel["spread"])
        panel["previous_median"] = previous["median"]
        panel["delta_vs_previous"] = delta
        panel["significant"] = abs(delta) > band
    out["panel"] = panel
    out["meets_target"] = bool(out.get("score_meaningful", True) and med >= target)
    return out


def normalize_critic_result(parsed: dict, gate_results: dict, spec: dict = None) -> dict:
    """Clamp each rubric item to its max, recompute the total from the items (the model's own total is kept only
    for reference), and mark the score meaningless when any hard gate FAILs (§15)."""
    from .director import load_archviz_rules
    crit = load_archviz_rules(spec).get("critic") or {}
    mx = crit.get("rubric_max") or {}
    bd = parsed.get("rubric_breakdown") or {}
    clean = {}
    for k, m in mx.items():
        try:
            clean[k] = max(0.0, min(float(m), float(bd.get(k))))
        except (TypeError, ValueError):
            clean[k] = None
    known = [v for v in clean.values() if v is not None]
    total = round(sum(known), 1) if len(known) == len(mx) else None
    ign = set(crit.get("meaningful_ignores_gates") or [])
    failed = [g["gate"] for g in gate_results.get("gates") or [] if (g.get("status") == "FAIL" or (not g.get("ok") and "status" not in g))
              and g["gate"] not in ign]
    target = float(crit.get("target_score_100", 85))
    parsed["model_reported_total"] = parsed.get("total_score_100")
    parsed["rubric_breakdown"] = clean
    parsed["total_score_100"] = total
    parsed["score_meaningful"] = not failed
    parsed["failed_hard_gates"] = failed
    parsed["target_score_100"] = target
    parsed["meets_target"] = bool(total is not None and total >= target and not failed)
    return parsed
