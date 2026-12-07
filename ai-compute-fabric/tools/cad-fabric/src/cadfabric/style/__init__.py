"""CadFabric `style` pipeline: Industrial Styling & Class-A Surface-to-B-Rep Engine.

Bridges digital clay / SubD quad cages (with semi-sharp character creases) and
3D Gordon curve networks directly to manufacturing-ready OpenCASCADE NURBS B-Rep
solids with automotive return flanges, stepped joggle shutoffs, multi-cavity optics,
B-side bosses/ribs, and Zebra isophote QA.
"""
from .subd_nurbs import (
    SubDCage,
    eval_structured_subd_grid,
    fit_class_a_bspline_surface,
    gordon_surface_grid,
    surface_curvature_stats,
)
from .flange_bside import (
    export_named_step,
    export_shape_stl,
    make_bside_screw_boss,
    make_class_a_flanged_panel,
    make_joggle_backing_strip,
    make_louver_gill_cassette,
    make_multi_cavity_headlamp,
)

from .metrology import (
    audit_cagd_surface_fairness,
    audit_dts_master_seam,
    audit_reference_multiview,
    audit_vehicle_packaging_and_r53,
    run_full_style_metrology,
)

STYLE_VERSION = "0.2.0"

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

