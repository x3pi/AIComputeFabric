#!/usr/bin/env python3
"""Autodesk Alias Class-A ("Strak") B-Rep Surface Auditor for STEP / build123d Models.

Usage:
  cad run ~/.gemini/config/skills/alias-class-a-surfacing/scripts/audit_class_a_brep.py <model.step> [--min-radius 1.3] [--json out.json]

Audits every B-rep face against the Autodesk Alias Golden Rules & Day 2–5 Class-A Specifications:
  1. B-Rep Validity & Single-Solid Watertightness (`is_valid`)
  2. Degenerate / Collapsed-Edge Singularity Detection (Golden Rule 6: 0 collapsed 3-sided NURBS poles)
  3. NURBS / Bézier Patch Topology (Golden Rules 2, 3, 9):
       - Single-span Bézier (`u_spans == 1 and v_spans == 1`) vs. multi-span ratio
       - High-degree (> 7) or knot-explosion (> 16 spans from CoS lofting) warnings
  4. Principal Curvature (`Principal Max` / `Gaussian`, Modules 2.8 & 3.14):
       - Minimum principal radius R_min = 1 / max(|k1|, |k2|) across sampled interior UV grids
       - Saddle / anticlastic ratio (Gaussian K = k1 * k2 < 0)
"""
import argparse
import json
from pathlib import Path
import sys

import build123d as bd
from OCP.BRep import BRep_Tool
from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.BRepLProp import BRepLProp_SLProps
from OCP.GeomAbs import (
    GeomAbs_BezierSurface,
    GeomAbs_BSplineSurface,
    GeomAbs_Cone,
    GeomAbs_Cylinder,
    GeomAbs_Plane,
    GeomAbs_Sphere,
    GeomAbs_Torus,
)
from OCP.TopExp import TopExp_Explorer
from OCP.TopAbs import TopAbs_EDGE


SURF_TYPE_NAMES = {
    GeomAbs_Plane: "Plane",
    GeomAbs_Cylinder: "Cylinder",
    GeomAbs_Cone: "Cone",
    GeomAbs_Sphere: "Sphere",
    GeomAbs_Torus: "Torus",
    GeomAbs_BezierSurface: "BezierSurface",
    GeomAbs_BSplineSurface: "BSplineSurface",
}


def audit_step(step_path: Path, min_radius_mm: float = 1.3, grid_n: int = 5) -> dict:
    shape = bd.import_step(str(step_path))
    solids = shape.solids()
    faces = shape.faces()

    valid_solids = sum(1 for s in solids if s.is_valid)
    type_counts: dict[str, int] = {}
    bezier_single_span = 0
    nurbs_multi_span = 0
    knot_explosion_faces = []
    high_degree_faces = []
    degenerate_nurbs_faces = []
    tight_radius_faces = []
    global_min_radius = float("inf")

    for idx, face in enumerate(faces):
        occ_face = face.wrapped
        adapt = BRepAdaptor_Surface(occ_face, True)
        stype = adapt.GetType()
        sname = SURF_TYPE_NAMES.get(stype, f"Other({int(stype)})")
        type_counts[sname] = type_counts.get(sname, 0) + 1

        # Golden Rule 6: Check for degenerate (0-length collapsed) edges on freeform NURBS/Bezier faces
        if stype in (GeomAbs_BezierSurface, GeomAbs_BSplineSurface):
            has_degen = any(BRep_Tool.Degenerated_s(e.wrapped) for e in face.edges())
            if has_degen:
                degenerate_nurbs_faces.append(idx)

        # Golden Rules 2, 3, 9: Inspect U/V degrees & spans
        if stype == GeomAbs_BezierSurface:
            bz = adapt.Bezier()
            udeg, vdeg = bz.UDegree(), bz.VDegree()
            bezier_single_span += 1
            if udeg > 7 or vdeg > 7:
                high_degree_faces.append({"face": idx, "u_deg": udeg, "v_deg": vdeg, "spans": [1, 1]})
        elif stype == GeomAbs_BSplineSurface:
            bs = adapt.BSpline()
            udeg, vdeg = bs.UDegree(), bs.VDegree()
            uspans = max(1, bs.NbUKnots() - 1)
            vspans = max(1, bs.NbVKnots() - 1)
            if uspans == 1 and vspans == 1:
                bezier_single_span += 1
            else:
                nurbs_multi_span += 1
            if udeg > 7 or vdeg > 7:
                high_degree_faces.append({"face": idx, "u_deg": udeg, "v_deg": vdeg, "spans": [uspans, vspans]})
            if uspans > 16 or vspans > 16:
                knot_explosion_faces.append({"face": idx, "u_deg": udeg, "v_deg": vdeg, "spans": [uspans, vspans]})

        # Modules 2.8 & 3.14: Sample Principal Max Curvature -> Minimum Radius R_min
        if stype != GeomAbs_Plane and face.area > 25.0:
            u0, u1 = adapt.FirstUParameter(), adapt.LastUParameter()
            v0, v1 = adapt.FirstVParameter(), adapt.LastVParameter()
            if (u1 - u0) > 1e-7 and (v1 - v0) > 1e-7:
                face_r_min = float("inf")
                for iu in range(1, grid_n + 1):
                    u = u0 + (u1 - u0) * (iu / (grid_n + 1))
                    for iv in range(1, grid_n + 1):
                        v = v0 + (v1 - v0) * (iv / (grid_n + 1))
                        props = BRepLProp_SLProps(adapt, u, v, 2, 1e-6)
                        if props.IsCurvatureDefined():
                            kmax = max(abs(props.MaxCurvature()), abs(props.MinCurvature()))
                            if 1e-6 < kmax < 1e4:
                                r_here = 1.0 / kmax
                                if r_here < face_r_min:
                                    face_r_min = r_here
                if face_r_min < global_min_radius:
                    global_min_radius = face_r_min
                if face_r_min < min_radius_mm:
                    tight_radius_faces.append({"face": idx, "type": sname, "r_min_mm": round(face_r_min, 3), "area_mm2": round(face.area, 1)})

    freeform_total = bezier_single_span + nurbs_multi_span
    single_span_pct = round(100.0 * bezier_single_span / freeform_total, 2) if freeform_total else 100.0

    report = {
        "file": str(step_path),
        "solid_count": len(solids),
        "valid_solids": valid_solids,
        "all_solids_valid": len(solids) > 0 and valid_solids == len(solids),
        "total_faces": len(faces),
        "surface_type_breakdown": type_counts,
        "freeform_class_a_metrics": {
            "single_span_bezier_faces": bezier_single_span,
            "multi_span_nurbs_faces": nurbs_multi_span,
            "single_span_ratio_pct": single_span_pct,
            "degenerate_collapsed_nurbs_faces": len(degenerate_nurbs_faces),
            "degree_gt_7_faces": len(high_degree_faces),
            "cos_knot_explosion_gt_16_spans_faces": len(knot_explosion_faces),
            "knot_explosion_samples": knot_explosion_faces[:10],
        },
        "principal_max_curvature_audit": {
            "target_min_radius_mm": min_radius_mm,
            "global_min_radius_sampled_mm": round(global_min_radius, 3) if global_min_radius < 1e9 else None,
            "faces_below_min_radius_count": len(tight_radius_faces),
            "tightest_faces_samples": sorted(tight_radius_faces, key=lambda d: d["r_min_mm"])[:10],
        },
        "golden_rules_gate_pass": (
            valid_solids == len(solids)
            and len(degenerate_nurbs_faces) == 0
            and len(knot_explosion_faces) == 0
        ),
    }
    return report


def main():
    ap = argparse.ArgumentParser(description="Autodesk Alias Class-A B-Rep Surface Auditor")
    ap.add_argument("step_file", type=Path, help="Path to STEP AP214/AP242 file")
    ap.add_argument("--min-radius", type=float, default=1.3, help="Target minimum principal radius in mm (default: 1.3 mm hem radius)")
    ap.add_argument("--json", type=Path, default=None, help="Optional JSON report output path")
    args = ap.parse_args()

    if not args.step_file.exists():
        print(f"ERROR: File not found: {args.step_file}", file=sys.stderr)
        sys.exit(1)

    rep = audit_step(args.step_file, min_radius_mm=args.min_radius)
    if args.json:
        args.json.write_text(json.dumps(rep, indent=2), encoding="utf-8")

    fm = rep["freeform_class_a_metrics"]
    pm = rep["principal_max_curvature_audit"]
    print(f"=== ALIAS CLASS-A B-REP SURFACE AUDIT: {args.step_file.name} ===")
    print(f"  Solids Valid           : {rep['valid_solids']} / {rep['solid_count']} ({'PASS' if rep['all_solids_valid'] else 'FAIL'})")
    print(f"  Total Faces            : {rep['total_faces']} {rep['surface_type_breakdown']}")
    print(f"  Single-Span Bezier     : {fm['single_span_bezier_faces']} | Multi-Span NURBS: {fm['multi_span_nurbs_faces']} ({fm['single_span_ratio_pct']}% single-span)")
    print(f"  Degenerate 3-Sided     : {fm['degenerate_collapsed_nurbs_faces']} ({'PASS' if fm['degenerate_collapsed_nurbs_faces'] == 0 else 'WARN - Golden Rule 6'})")
    print(f"  Degree > 7 Faces       : {fm['degree_gt_7_faces']}")
    print(f"  CoS Knot Explosions>16 : {fm['cos_knot_explosion_gt_16_spans_faces']} ({'PASS' if fm['cos_knot_explosion_gt_16_spans_faces'] == 0 else 'WARN - Golden Rule 9'})")
    print(f"  Global Sampled R_min   : {pm['global_min_radius_sampled_mm']} mm (target >= {pm['target_min_radius_mm']} mm, {pm['faces_below_min_radius_count']} faces tighter)")
    print(f"  Golden Rules Hard Gate : {'PASS' if rep['golden_rules_gate_pass'] else 'REVIEW REQUIRED'}")


if __name__ == "__main__":
    main()
