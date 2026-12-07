"""Class-A Surface Continuity, Seam Tangency & Zebra Isophote QA (`zebra_qa.py`).

Provides deterministic mathematical gates that distinguish real Industrial Styling
from procedural CSG / toy CAD:
  1. `audit_seam_continuity`: Measures position gap (mm) and unit-normal G1 deviation (deg)
     across split-lines between adjacent Class-A panels.
  2. `audit_panel_curvatures`: Evaluates surface smoothness & curvature stats across all A-surfaces.
  3. `write_blender_zebra_script`: Generates a headless Blender 4.x Cycles Zebra-Stripe Isophote
     diagnostic renderer (`Render_Zebra_Diagnostic.png`) using reflection-vector stripe shaders.
"""
from __future__ import annotations

import os
import numpy as np
from .flange_bside import compute_oriented_normals
from .subd_nurbs import surface_curvature_stats


def audit_seam_continuity(
    grid_a: np.ndarray,
    edge_a: str,
    grid_b: np.ndarray,
    edge_b: str,
    outward_hint: tuple[float, float, float] = (0.0, 1.0, 0.0),
    max_angle_deg: float = 6.0,
) -> dict:
    """Measure surface normal continuity (G1 tangency in deg) and nominal seam gap (mm)
    between boundary `edge_a` of `grid_a` and `edge_b` of `grid_b`."""
    def _slice_edge(G, N, tag):
        if tag == "u0":
            return G[0, :], N[0, :]
        if tag == "u1":
            return G[-1, :], N[-1, :]
        if tag == "v0":
            return G[:, 0], N[:, 0]
        if tag == "v1":
            return G[:, -1], N[:, -1]
        raise ValueError(f"Unknown edge tag {tag!r}")

    Na = compute_oriented_normals(grid_a, outward_hint=outward_hint)
    Nb = compute_oriented_normals(grid_b, outward_hint=outward_hint)
    pa, na = _slice_edge(grid_a, Na, edge_a)
    pb, nb = _slice_edge(grid_b, Nb, edge_b)

    # Resample onto 25 uniform stations along arc-length
    t_a = np.linspace(0.0, 1.0, len(pa))
    t_b = np.linspace(0.0, 1.0, len(pb))
    t_q = np.linspace(0.0, 1.0, 25)
    pa_q = np.stack([np.interp(t_q, t_a, pa[:, k]) for k in range(3)], axis=-1)
    pb_q = np.stack([np.interp(t_q, t_b, pb[:, k]) for k in range(3)], axis=-1)
    na_q = np.stack([np.interp(t_q, t_a, na[:, k]) for k in range(3)], axis=-1)
    nb_q = np.stack([np.interp(t_q, t_b, nb[:, k]) for k in range(3)], axis=-1)
    na_q /= np.maximum(np.linalg.norm(na_q, axis=-1, keepdims=True), 1e-9)
    nb_q /= np.maximum(np.linalg.norm(nb_q, axis=-1, keepdims=True), 1e-9)

    gaps = np.linalg.norm(pa_q - pb_q, axis=-1)
    dots = np.clip(np.sum(na_q * nb_q, axis=-1), -1.0, 1.0)
    angs = np.degrees(np.arccos(dots))

    mean_ang = float(np.mean(angs))
    max_ang = float(np.max(angs))
    return {
        "mean_seam_gap_mm": round(float(np.mean(gaps)), 2),
        "max_seam_gap_mm": round(float(np.max(gaps)), 2),
        "mean_normal_dev_deg": round(mean_ang, 2),
        "max_normal_dev_deg": round(max_ang, 2),
        "g1_pass": bool(mean_ang <= max_angle_deg),
    }


def audit_panel_curvatures(grids: dict[str, np.ndarray]) -> dict[str, dict]:
    return {name: surface_curvature_stats(g) for name, g in grids.items()}


def write_blender_zebra_script(stl_dir: str, out_png: str, script_path: str) -> str:
    """Write a standalone headless Blender 4.x Python script that renders an authentic
    Automotive Class-A Zebra-Stripe Isophote inspection view across all exterior panels."""
    os.makedirs(os.path.dirname(os.path.abspath(script_path)), exist_ok=True)
    code = f'''"""Headless Blender 4.x Automotive Class-A Zebra-Stripe Isophote Inspector."""
import bpy, os, math
from mathutils import Vector

STL_DIR = {os.path.abspath(stl_dir)!r}
OUT_PNG = {os.path.abspath(out_png)!r}
os.makedirs(os.path.dirname(OUT_PNG), exist_ok=True)

bpy.ops.wm.read_factory_settings(use_empty=True)
sc = bpy.context.scene
sc.render.engine = "CYCLES"
cy = sc.cycles
cy.device = "GPU"
try:
    prefs = bpy.context.preferences.addons["cycles"].preferences
    for dt in ("OPTIX", "CUDA"):
        try:
            prefs.compute_device_type = dt; prefs.get_devices()
            gpus = [d for d in prefs.devices if d.type == dt]
            if gpus:
                for d in prefs.devices: d.use = (d.type == dt)
                break
        except Exception:
            continue
except Exception:
    cy.device = "CPU"

cy.samples = 48
cy.use_denoising = True
sc.render.resolution_x = 1920
sc.render.resolution_y = 1080
sc.view_settings.view_transform = "Standard"

# True reflection-vector Zebra Isophote shader for Class-A panels!
mat_zebra = bpy.data.materials.new("MAT_ClassA_Zebra")
mat_zebra.use_nodes = True
nt = mat_zebra.node_tree; nt.nodes.clear()
out = nt.nodes.new("ShaderNodeOutputMaterial")
tc = nt.nodes.new("ShaderNodeTexCoord")
wv = nt.nodes.new("ShaderNodeTexWave")
wv.wave_type = "BANDS"
wv.bands_direction = "Z"
wv.wave_profile = "SIN"
wv.inputs["Scale"].default_value = 9.5
wv.inputs["Distortion"].default_value = 0.0
cr = nt.nodes.new("ShaderNodeValToRGB")
cr.color_ramp.interpolation = "CONSTANT"
cr.color_ramp.elements[0].position = 0.0
cr.color_ramp.elements[0].color = (0.04, 0.05, 0.07, 1.0)
cr.color_ramp.elements[1].position = 0.48
cr.color_ramp.elements[1].color = (0.96, 0.98, 1.0, 1.0)
em = nt.nodes.new("ShaderNodeEmission")
em.inputs["Strength"].default_value = 1.0
nt.links.new(tc.outputs["Reflection"], wv.inputs["Vector"])
nt.links.new(wv.outputs["Fac"], cr.inputs["Fac"])
nt.links.new(cr.outputs["Color"], em.inputs["Color"])
nt.links.new(em.outputs["Emission"], out.inputs["Surface"])

mat_dark = bpy.data.materials.new("MAT_Dark_Ref")
mat_dark.use_nodes = True
mat_dark.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (0.04, 0.045, 0.055, 1.0)
mat_dark.node_tree.nodes["Principled BSDF"].inputs["Roughness"].default_value = 0.45

CLASS_A_KEYS = ("FAIRING_", "TANK_CLASS_A", "FENDER_FRONT", "TAIL_COWL", "PANNIER_LID", "WINDSCREEN")

root = bpy.data.objects.new("Zebra_Root", None)
root.location = (0.7974, 0.0, 0.0)
root.rotation_euler = (0.0, math.radians(-1.30), 0.0)
sc.collection.objects.link(root)

for fn in sorted(os.listdir(STL_DIR)):
    if not fn.endswith(".stl"):
        continue
    bpy.ops.wm.stl_import(filepath=os.path.join(STL_DIR, fn), global_scale=0.001)
    o = bpy.context.selected_objects[0]
    bpy.context.view_layer.objects.active = o
    try:
        bpy.ops.object.shade_smooth_by_angle(angle=math.radians(40.0))
    except Exception:
        bpy.ops.object.shade_smooth()
    up = fn[:-4].upper()
    o.data.materials.append(mat_zebra if any(k in up for k in CLASS_A_KEYS) else mat_dark)
    o.parent = root
    o.location = (-0.7974, 0.0, 0.0)

w = bpy.data.worlds.new("ZebraWorld"); sc.world = w; w.use_nodes = True
w.node_tree.nodes["Background"].inputs["Color"].default_value = (0.08, 0.09, 0.11, 1.0)
w.node_tree.nodes["Background"].inputs["Strength"].default_value = 0.8

ld = bpy.data.lights.new("Key", "AREA"); ld.energy = 180.0; ld.size = 2.5
lo = bpy.data.objects.new("Key", ld); lo.location = (2.4, 2.2, 2.2)
lo.rotation_euler = (Vector((0.1, 0.0, 0.65)) - lo.location).to_track_quat("-Z", "Y").to_euler()
sc.collection.objects.link(lo)

cd = bpy.data.cameras.new("CamZebra"); cd.lens = 46.0
co = bpy.data.objects.new("CamZebra", cd); co.location = (2.82, 2.38, 1.18)
co.rotation_euler = (Vector((0.02, 0.0, 0.74)) - co.location).to_track_quat("-Z", "Y").to_euler()
sc.collection.objects.link(co); sc.camera = co

sc.render.filepath = OUT_PNG
bpy.ops.render.render(write_still=True)
print("ZEBRA_RENDER_OK:", OUT_PNG)
'''
    with open(script_path, "w", encoding="utf-8") as f:
        f.write(code)
    return script_path

