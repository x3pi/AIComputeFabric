"""Dual-use CAD exporters: BOM/Mass/CoM, 2D HLR Orthographic SVG & DXF, and 3MF mesh packaging.

Sandbox side (`build123d` + `OCP` + `ezdxf` inside `cadfabric-mech` Docker or `LocalBox`):
  - `compute_bom(compound, meta=None)` -> BOM rows + assembly mass/CoM summary
  - `export_bom_files(bom, json_path, csv_path)` -> `bom.json` & `bom.csv`
  - `export_drawing_svg_dxf(compound, svg_path=None, dxf_path=None, title="CadFabric Assembly", bom=None)`
Host side (pure Python stdlib, zero CAD kernel dependency):
  - `export_3mf_from_stl_tar(stl_tar_path, out_3mf_path, meta=None)` -> multi-part colored `.3mf`
"""
import csv
import fnmatch
import html
import io
import json
import os
import re
import struct
import tarfile
import xml.sax.saxutils as xmlu
import zipfile

MATERIALS_DENSITY_G_CM3 = {
    "steel": 7.85,
    "s355": 7.85,
    "q355": 7.85,
    "40cr": 7.85,
    "stainless": 7.93,
    "aluminum": 2.70,
    "aluminium": 2.70,
    "6061": 2.70,
    "bronze": 8.80,
    "brass": 8.50,
    "copper": 8.96,
    "titanium": 4.43,
    "concrete": 2.40,
    "pla": 1.24,
    "petg": 1.27,
    "abs": 1.04,
    "nylon": 1.14,
    "glass": 2.50,
    "rubber": 1.15,
    "wood": 0.65,
    "default": 7.85,
}


def _match_glob(name, pat):
    return fnmatch.fnmatchcase(str(name).lower(), str(pat).lower())


def _library_densities():
    try:
        from .. import materials as _mats
        return _mats.density_map()
    except ImportError:
        return {}


def infer_material(label, materials_map=None):
    """Resolve `(material_name, density_g_cm3)` from `META['MATERIALS']`, standard library, or name conventions."""
    lib_dens = _library_densities()
    if isinstance(materials_map, dict):
        for pat, mat in materials_map.items():
            if _match_glob(label, pat):
                if isinstance(mat, dict):
                    mname = str(mat.get("name") or "custom")
                    dens = float(mat.get("density") or lib_dens.get(mname.lower()) or MATERIALS_DENSITY_G_CM3.get(mname.lower(), 7.85))
                    return mname, dens
                mname = str(mat)
                dens = lib_dens.get(mname.lower()) or MATERIALS_DENSITY_G_CM3.get(mname.lower(), 7.85)
                return mname, dens
    up = str(label or "").upper()
    try:
        from .. import tunables as _tn
        _has_kw = _tn.has_keyword
    except ImportError:
        _has_kw = lambda _s, _g: False  # noqa: E731
    if _has_kw(up, "mech.exporter.concrete"):
        return "concrete", MATERIALS_DENSITY_G_CM3["concrete"]
    if "BUSH" in up or "BRONZE" in up:
        return "bronze", MATERIALS_DENSITY_G_CM3["bronze"]
    if "BRASS" in up:
        return "brass", MATERIALS_DENSITY_G_CM3["brass"]
    if "GLASS" in up:
        return "glass", MATERIALS_DENSITY_G_CM3["glass"]
    if _has_kw(up, "mech.exporter.aluminum"):
        return "aluminum", MATERIALS_DENSITY_G_CM3["aluminum"]
    if _has_kw(up, "mech.exporter.rubber"):
        return "rubber", MATERIALS_DENSITY_G_CM3["rubber"]
    if _has_kw(up, "mech.exporter.alloy_pin"):
        return "40Cr", MATERIALS_DENSITY_G_CM3["40cr"]
    low = str(label or "").lower()
    for mk in sorted((k for k in lib_dens if len(k) >= 4), key=len, reverse=True):
        if mk in low:
            return mk, lib_dens[mk]
    return "steel", MATERIALS_DENSITY_G_CM3["steel"]


def _part_kind(label, meta=None):
    """Classify part as 'purchased' or 'fabricated' strictly from `meta['PURCHASED']`."""
    if isinstance(meta, dict):
        if any(_match_glob(label, p) for p in (meta.get("PURCHASED") or ())):
            return "purchased"
    return "fabricated"


def compute_bom(compound, meta=None):
    """Measure exact B-Rep volume, bbox, mass & CoM for every child in a build123d Compound."""
    from OCP.BRepGProp import BRepGProp
    from OCP.GProp import GProp_GProps

    mats_map = (meta or {}).get("MATERIALS") if isinstance(meta, dict) else None
    children = list(getattr(compound, "children", None) or [compound])
    items = []
    tot_vol = 0.0
    tot_mass = 0.0
    com_acc = [0.0, 0.0, 0.0]

    for idx, ch in enumerate(children):
        label = str(getattr(ch, "label", "") or ("part_%02d" % (idx + 1)))
        bb = ch.bounding_box()
        props = GProp_GProps()
        BRepGProp.VolumeProperties_s(ch.wrapped, props)
        vol = abs(float(props.Mass()))
        pnt = props.CentreOfMass()
        com = [round(pnt.X(), 2), round(pnt.Y(), 2), round(pnt.Z(), 2)]
        mat_name, rho = infer_material(label, mats_map)
        mass_kg = (vol * 1e-3) * rho * 1e-3  # mm^3 -> cm^3 -> g -> kg
        vflag = ch.is_valid
        valid = bool(vflag() if callable(vflag) else vflag)
        items.append({
            "item": idx + 1,
            "label": label,
            "kind": _part_kind(label, meta),
            "material": mat_name,
            "density_g_cm3": round(rho, 3),
            "volume_mm3": round(vol, 2),
            "mass_kg": round(mass_kg, 4),
            "bbox_mm": [round(float(bb.size.X), 2), round(float(bb.size.Y), 2), round(float(bb.size.Z), 2)],
            "bbox_min_mm": [round(float(bb.min.X), 2), round(float(bb.min.Y), 2), round(float(bb.min.Z), 2)],
            "bbox_max_mm": [round(float(bb.max.X), 2), round(float(bb.max.Y), 2), round(float(bb.max.Z), 2)],
            "com_mm": com,
            "valid": valid,
        })
        tot_vol += vol
        tot_mass += mass_kg
        com_acc[0] += mass_kg * com[0]
        com_acc[1] += mass_kg * com[1]
        com_acc[2] += mass_kg * com[2]

    abb = compound.bounding_box()
    overall_com = [round(c / tot_mass, 2) for c in com_acc] if tot_mass > 1e-9 else [0.0, 0.0, 0.0]
    return {
        "summary": {
            "total_parts": len(items),
            "total_volume_mm3": round(tot_vol, 2),
            "total_mass_kg": round(tot_mass, 3),
            "assembly_bbox_mm": [round(float(abb.size.X), 2), round(float(abb.size.Y), 2), round(float(abb.size.Z), 2)],
            "assembly_min_mm": [round(float(abb.min.X), 2), round(float(abb.min.Y), 2), round(float(abb.min.Z), 2)],
            "assembly_max_mm": [round(float(abb.max.X), 2), round(float(abb.max.Y), 2), round(float(abb.max.Z), 2)],
            "assembly_com_mm": overall_com,
        },
        "items": items,
    }


def export_bom_files(bom, json_path=None, csv_path=None):
    """Write `bom.json` and `bom.csv` from `compute_bom()` output."""
    if json_path:
        os.makedirs(os.path.dirname(os.path.abspath(json_path)), exist_ok=True)
        with open(json_path, "w", encoding="utf-8") as f:
            json.dump(bom, f, indent=2, ensure_ascii=False)
    if csv_path:
        os.makedirs(os.path.dirname(os.path.abspath(csv_path)), exist_ok=True)
        with open(csv_path, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["item", "label", "kind", "material", "density_g_cm3", "dx_mm", "dy_mm", "dz_mm", "volume_mm3", "mass_kg", "com_x", "com_y", "com_z", "valid"])
            for it in bom.get("items", []):
                bx, by, bz = it["bbox_mm"]
                cx, cy, cz = it["com_mm"]
                w.writerow([it["item"], it["label"], it["kind"], it["material"], it["density_g_cm3"],
                            bx, by, bz, it["volume_mm3"], it["mass_kg"], cx, cy, cz, it["valid"]])


def _hlr_polylines(shape, proj_dir, up_dir=(0.0, 0.0, 1.0), deflection=0.25):
    """Project 3D B-Rep shape onto 2D view plane via OCCT `HLRBRep_Algo` -> `(visible_polys, hidden_polys)`."""
    from OCP.HLRBRep import HLRBRep_Algo, HLRBRep_HLRToShape
    from OCP.HLRAlgo import HLRAlgo_Projector
    from OCP.gp import gp_Ax2, gp_Pnt, gp_Dir
    from OCP.BRepAdaptor import BRepAdaptor_Curve
    from OCP.BRepLib import BRepLib
    from OCP.GCPnts import GCPnts_QuasiUniformDeflection
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopAbs import TopAbs_EDGE
    from OCP.TopoDS import TopoDS

    to_edge = getattr(TopoDS, "Edge_s", TopoDS.Edge)
    dx, dy, dz = proj_dir
    vx = gp_Dir(float(dx), float(dy), float(dz))
    ux, uy, uz = up_dir
    ax = gp_Ax2(gp_Pnt(0.0, 0.0, 0.0), vx, gp_Dir(float(ux), float(uy), float(uz)))
    hlr = HLRBRep_Algo()
    hlr.Add(shape.wrapped)
    hlr.Projector(HLRAlgo_Projector(ax))
    hlr.Update()
    hlr.Hide()
    h2s = HLRBRep_HLRToShape(hlr)

    def extract(comp):
        polys = []
        if comp is None:
            return polys
        try:
            BRepLib.BuildCurves3d_s(comp)
        except Exception:
            pass
        exp = TopExp_Explorer(comp, TopAbs_EDGE)
        while exp.More():
            edge = to_edge(exp.Current())
            try:
                curv = BRepAdaptor_Curve(edge)
                algo = GCPnts_QuasiUniformDeflection(curv, float(deflection))
                if algo.IsDone() and algo.NbPoints() >= 2:
                    pts = []
                    for i in range(1, algo.NbPoints() + 1):
                        p = algo.Value(i)
                        pts.append((float(p.X()), float(p.Y())))
                    polys.append(pts)
            except Exception:
                pass
            exp.Next()
        return polys

    vis = extract(h2s.VCompound()) + extract(h2s.OutLineVCompound())
    hid = extract(h2s.HCompound()) + extract(h2s.OutLineHCompound())
    return vis, hid


def _bounds_2d(polys):
    xs = [p[0] for poly in polys for p in poly]
    ys = [p[1] for poly in polys for p in poly]
    if not xs:
        return 0.0, 1.0, 0.0, 1.0
    return min(xs), max(xs), min(ys), max(ys)


def export_drawing_svg_dxf(compound, svg_path=None, dxf_path=None, title="CadFabric Assembly", bom=None):
    """Export 4-view 2D engineering drawing (`Front`, `Top`, `Right`, `Iso`) as A3 `SVG` and `R2010 DXF`."""
    abb = compound.bounding_box()
    diag = max(10.0, float(abb.diagonal))
    defl = max(0.05, min(20.0, diag * 0.0015))
    # Right-handed HLR projections: Front (-Y -> +Z up), Top (+Z -> +X right), Right (+X -> +Z up), Iso
    views = [
        ("FRONT VIEW", (0.0, -1.0, 0.0), (1.0, 0.0, 0.0), (30.0, 175.0, 145.0, 100.0)),
        ("TOP VIEW", (0.0, 0.0, 1.0), (1.0, 0.0, 0.0), (30.0, 45.0, 145.0, 100.0)),
        ("RIGHT VIEW", (1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (205.0, 175.0, 145.0, 100.0)),
        ("ISOMETRIC", (1.0, -1.0, 0.8), (1.0, 1.0, 0.0), (205.0, 45.0, 145.0, 100.0)),
    ]
    projected = []
    for label, pdir, xdir, slot in views:
        vis, hid = _hlr_polylines(compound, pdir, xdir, deflection=defl)
        projected.append((label, vis, hid, slot))

    if svg_path:
        os.makedirs(os.path.dirname(os.path.abspath(svg_path)), exist_ok=True)
        w_mm, h_mm = 420.0, 297.0
        parts = [
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{w_mm}mm" height="{h_mm}mm" viewBox="0 0 {w_mm} {h_mm}">',
            '<rect x="0" y="0" width="420" height="297" fill="#ffffff"/>',
            '<rect x="10" y="10" width="400" height="277" fill="none" stroke="#1a1d24" stroke-width="0.6"/>',
        ]
        for label, vis, hid, (vx, vy, vw, vh) in projected:
            x0, x1, y0, y1 = _bounds_2d(vis + hid)
            span_x = max(1e-3, x1 - x0)
            span_y = max(1e-3, y1 - y0)
            sc = 0.86 * min(vw / span_x, vh / span_y)
            cx = vx + 0.5 * vw
            cy = (h_mm - vy - 0.5 * vh)
            mx = 0.5 * (x0 + x1)
            my = 0.5 * (y0 + y1)

            def tx(pt):
                return f"{cx + (pt[0] - mx) * sc:.2f},{cy - (pt[1] - my) * sc:.2f}"

            parts.append(f'<text x="{vx:.1f}" y="{h_mm - vy - vh - 3.0:.1f}" font-family="sans-serif" font-size="4.2" font-weight="600" fill="#222">{html.escape(label)}</text>')
            parts.append(f'<g fill="none" stroke="#8a93a0" stroke-width="0.22" stroke-dasharray="1.4,1.1">')
            for poly in hid:
                if len(poly) >= 2:
                    parts.append('<polyline points="' + " ".join(tx(p) for p in poly) + '"/>')
            parts.append('</g><g fill="none" stroke="#111827" stroke-width="0.42" stroke-linecap="round" stroke-linejoin="round">')
            for poly in vis:
                if len(poly) >= 2:
                    parts.append('<polyline points="' + " ".join(tx(p) for p in poly) + '"/>')
            parts.append("</g>")

        # Engineering title block
        sm = (bom or {}).get("summary") or {}
        dim_txt = f"{abb.size.X:.1f} x {abb.size.Y:.1f} x {abb.size.Z:.1f} mm"
        mass_txt = f"{sm.get('total_mass_kg', 0):.2f} kg | {sm.get('total_parts', len(getattr(compound, 'children', []) or [compound]))} parts"
        parts += [
            '<rect x="260" y="255" width="150" height="32" fill="#f8fafc" stroke="#1a1d24" stroke-width="0.5"/>',
            f'<text x="265" y="265" font-family="sans-serif" font-size="5.0" font-weight="700" fill="#0f172a">{html.escape(str(title)[:42])}</text>',
            f'<text x="265" y="274" font-family="monospace" font-size="3.6" fill="#334155">Overall: {html.escape(dim_txt)}</text>',
            f'<text x="265" y="282" font-family="monospace" font-size="3.6" fill="#334155">BOM: {html.escape(mass_txt)} | Units: mm</text>',
            "</svg>",
        ]
        with open(svg_path, "w", encoding="utf-8") as f:
            f.write("\n".join(parts))

    if dxf_path:
        import ezdxf
        os.makedirs(os.path.dirname(os.path.abspath(dxf_path)), exist_ok=True)
        doc = ezdxf.new("R2010")
        doc.units = ezdxf.units.MM
        msp = doc.modelspace()
        doc.layers.add("VISIBLE", color=7)
        doc.layers.add("HIDDEN", color=8, linetype="DASHED") if "DASHED" in doc.linetypes else doc.layers.add("HIDDEN", color=8)
        doc.layers.add("TEXT", color=3)
        offsets = {
            "FRONT VIEW": (0.0, 0.0),
            "TOP VIEW": (0.0, max(abb.size.Y, abb.size.Z) * 1.45 + 100.0),
            "RIGHT VIEW": (max(abb.size.X, abb.size.Y) * 1.45 + 100.0, 0.0),
            "ISOMETRIC": (max(abb.size.X, abb.size.Y) * 1.45 + 100.0, max(abb.size.Y, abb.size.Z) * 1.45 + 100.0),
        }
        for label, vis, hid, _ in projected:
            ox, oy = offsets[label]
            x0, x1, y0, y1 = _bounds_2d(vis + hid)
            for poly in hid:
                if len(poly) >= 2:
                    msp.add_lwpolyline([(ox + p[0] - x0, oy + p[1] - y0) for p in poly], dxfattribs={"layer": "HIDDEN"})
            for poly in vis:
                if len(poly) >= 2:
                    msp.add_lwpolyline([(ox + p[0] - x0, oy + p[1] - y0) for p in poly], dxfattribs={"layer": "VISIBLE"})
            msp.add_text(label, height=max(4.0, diag * 0.015), dxfattribs={"layer": "TEXT"}).set_placement((ox, oy - max(8.0, diag * 0.03)))
        doc.saveas(dxf_path)


def _parse_stl_triangles(raw_bytes):
    """Parse binary or ASCII STL bytes -> `(vertices_list, triangles_list)` with vertex deduplication."""
    verts = []
    vmap = {}
    tris = []

    def add_v(x, y, z):
        key = (round(float(x), 4), round(float(y), 4), round(float(z), 4))
        idx = vmap.get(key)
        if idx is None:
            idx = len(verts)
            vmap[key] = idx
            verts.append(key)
        return idx

    is_bin = len(raw_bytes) >= 84
    if is_bin:
        n_tris = struct.unpack("<I", raw_bytes[80:84])[0]
        if len(raw_bytes) == 84 + n_tris * 50:
            off = 84
            for _ in range(n_tris):
                vals = struct.unpack("<12fH", raw_bytes[off:off + 50])
                off += 50
                i0 = add_v(vals[3], vals[4], vals[5])
                i1 = add_v(vals[6], vals[7], vals[8])
                i2 = add_v(vals[9], vals[10], vals[11])
                if i0 != i1 and i1 != i2 and i2 != i0:
                    tris.append((i0, i1, i2))
            return verts, tris

    txt = raw_bytes.decode("utf-8", "ignore")
    tri_pts = []
    for m in re.finditer(r"vertex\s+([-+0-9.eE]+)\s+([-+0-9.eE]+)\s+([-+0-9.eE]+)", txt):
        tri_pts.append((float(m.group(1)), float(m.group(2)), float(m.group(3))))
        if len(tri_pts) == 3:
            i0 = add_v(*tri_pts[0]); i1 = add_v(*tri_pts[1]); i2 = add_v(*tri_pts[2])
            if i0 != i1 and i1 != i2 and i2 != i0:
                tris.append((i0, i1, i2))
            tri_pts.clear()
    return verts, tris


def _color_for_label(label, colors_map):
    if isinstance(colors_map, dict):
        for pat, hx in colors_map.items():
            if _match_glob(label, pat) and isinstance(hx, str):
                h = hx.lstrip("#")
                if len(h) == 6:
                    return "#" + h.upper() + "FF"
    return "#5E6873FF"


def export_3mf_from_stl_tar(stl_tar_path, out_3mf_path, meta=None):
    """Build a valid colored multi-object `.3mf` archive directly from `stl.tar` on the host (no Blender needed)."""
    if not os.path.isfile(stl_tar_path):
        raise RuntimeError("missing %s" % stl_tar_path)
    colors_map = (meta or {}).get("COLORS") if isinstance(meta, dict) else {}
    palette = ["#5E6873FF"]
    pal_idx = {"#5E6873FF": 0}
    objects = []
    oid = 2
    with tarfile.open(stl_tar_path, "r") as tf:
        for member in sorted(tf.getmembers(), key=lambda m: m.name):
            if not member.isfile() or not member.name.lower().endswith(".stl"):
                continue
            label = os.path.splitext(os.path.basename(member.name))[0]
            raw = tf.extractfile(member).read()
            verts, tris = _parse_stl_triangles(raw)
            if not verts or not tris:
                continue
            col = _color_for_label(label, colors_map)
            pidx = pal_idx.get(col)
            if pidx is None:
                pidx = len(palette)
                palette.append(col)
                pal_idx[col] = pidx
            objects.append((oid, label, pidx, verts, tris))
            oid += 1
    if not objects:
        raise RuntimeError("stl.tar contains no triangle meshes")

    model_lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<model unit="millimeter" xml:lang="en-US" xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02">',
        ' <metadata name="Application">CadFabric</metadata>',
        ' <resources>',
        '  <basematerials id="1">',
    ]
    for ci, hex8 in enumerate(palette):
        model_lines.append(f'   <base name="Mat_{ci}" displaycolor="{hex8}"/>')
    model_lines.append('  </basematerials>')
    for obj_id, label, pidx, verts, tris in objects:
        model_lines.append(f'  <object id="{obj_id}" name={xmlu.quoteattr(label)} type="model" pid="1" pindex="{pidx}">')
        model_lines.append('   <mesh><vertices>')
        for x, y, z in verts:
            model_lines.append(f'    <vertex x="{x:.4f}" y="{y:.4f}" z="{z:.4f}"/>')
        model_lines.append('   </vertices><triangles>')
        for a, b, c in tris:
            model_lines.append(f'    <triangle v1="{a}" v2="{b}" v3="{c}"/>')
        model_lines.append('   </triangles></mesh></object>')
    model_lines.append(' </resources><build>')
    for obj_id, _, _, _, _ in objects:
        model_lines.append(f'  <item objectid="{obj_id}"/>')
    model_lines.append(' </build></model>')

    content_types = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">\n'
        ' <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>\n'
        ' <Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/>\n'
        '</Types>\n'
    )
    rels = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">\n'
        ' <Relationship Target="/3D/3dmodel.model" Id="rel0" Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/>\n'
        '</Relationships>\n'
    )
    os.makedirs(os.path.dirname(os.path.abspath(out_3mf_path)), exist_ok=True)
    tmp_path = out_3mf_path + ".tmp.3mf"
    with zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", content_types)
        zf.writestr("_rels/.rels", rels)
        zf.writestr("3D/3dmodel.model", "\n".join(model_lines))
    os.replace(tmp_path, out_3mf_path)
    return out_3mf_path
