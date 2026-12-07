"""CadFabric `style` pipeline: Industrial Styling & Class-A Surface-to-B-Rep Engine.

Bridges digital clay / SubD quad cages (with semi-sharp character creases) and
3D Gordon curve networks directly to manufacturing-ready OpenCASCADE NURBS B-Rep
solids with automotive return flanges, stepped joggle shutoffs, multi-cavity optics,
B-side bosses/ribs, and Zebra isophote QA.
"""
import importlib

STYLE_VERSION = "0.2.0"

_LAZY_EXPORTS = {
    "SubDCage": ".subd_nurbs",
    "eval_structured_subd_grid": ".subd_nurbs",
    "fit_class_a_bspline_surface": ".subd_nurbs",
    "gordon_surface_grid": ".subd_nurbs",
    "surface_curvature_stats": ".subd_nurbs",
    "export_named_step": ".flange_bside",
    "export_shape_stl": ".flange_bside",
    "make_bside_screw_boss": ".flange_bside",
    "make_class_a_flanged_panel": ".flange_bside",
    "make_joggle_backing_strip": ".flange_bside",
    "make_louver_gill_cassette": ".flange_bside",
    "make_multi_cavity_headlamp": ".flange_bside",
    "audit_cagd_surface_fairness": ".metrology",
    "audit_dts_master_seam": ".metrology",
    "audit_reference_multiview": ".metrology",
    "audit_vehicle_packaging_and_r53": ".metrology",
    "run_full_style_metrology": ".metrology",
}


def __getattr__(name: str):
    mod_rel = _LAZY_EXPORTS.get(name)
    if mod_rel:
        mod = importlib.import_module(mod_rel, __name__)
        return getattr(mod, name)
    if name in ("asbuilt", "cli", "fit", "flange_bside", "metrology", "packs", "subd_nurbs", "zebra_qa"):
        return importlib.import_module(f".{name}", __name__)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")

__all__ = [
    "STYLE_VERSION",
    "SubDCage",
    "eval_structured_subd_grid",
    "fit_class_a_bspline_surface",
    "gordon_surface_grid",
    "surface_curvature_stats",
    "make_class_a_flanged_panel",
    "make_joggle_backing_strip",
    "make_louver_gill_cassette",
    "make_multi_cavity_headlamp",
    "make_bside_screw_boss",
    "export_named_step",
    "export_shape_stl",
    "audit_reference_multiview",
    "audit_dts_master_seam",
    "audit_cagd_surface_fairness",
    "audit_vehicle_packaging_and_r53",
    "run_full_style_metrology",
]

