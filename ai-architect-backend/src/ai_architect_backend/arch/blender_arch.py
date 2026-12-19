"""Headless Blender 4.2 Cycles GPU + AgX Photorealistic Architectural Renderer (`cadfabric arch render`).

Reads `DesignSpec` (`design_spec.json`) and generates 5 studio-grade architectural renders:
  1. `01_facade_shift_lens.png` — 2-point shift-lens front elevation matching reference photography 1:1
  2. `02_axonometric_3d.png` — 3/4 exterior aerial view of the full 5.0 x 18.0 m BIM building + skylight + service yard
  3. `03_section_dollhouse_3d.png` — Longitudinal 3D cutaway revealing all 4 restaurant storeys, VIP suites & show kitchen
  4. `04_shopfront_eyelevel.png` — Pedestrian eye-level view of the ground-floor restaurant & honey-oak signage box
  5. `05_interior_restaurant_hall.png` — Ground-floor traditional-modern luxury restaurant hall looking toward heritage counter
"""
import json
import math
import os
import sys
import bmesh
import bpy
from mathutils import Euler, Matrix, Vector

_ARCH_DIR = os.path.dirname(os.path.abspath(__file__))
if _ARCH_DIR not in sys.path:
    sys.path.insert(0, _ARCH_DIR)
import blender_interior  # noqa: E402
import blender_fastops as _fops  # noqa: E402


def _hex_rgba(h: str, alpha: float = 1.0):
    h = str(h or "#F5ECDF").lstrip("#")
    return (
        pow(int(h[0:2], 16) / 255.0, 2.2),
        pow(int(h[2:4], 16) / 255.0, 2.2),
        pow(int(h[4:6], 16) / 255.0, 2.2),
        alpha,
    )


def make_mat(name: str, hex_c: str, roughness: float = 0.65, metallic: float = 0.0, emission_strength: float = 0.0, coat: float = 0.0):
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    rgba = _hex_rgba(hex_c)
    bsdf.inputs["Base Color"].default_value = rgba
    bsdf.inputs["Roughness"].default_value = roughness
    bsdf.inputs["Metallic"].default_value = metallic
    if coat > 0.0 and "Coat Weight" in bsdf.inputs:
        bsdf.inputs["Coat Weight"].default_value = coat
    if emission_strength > 0.0 and "Emission Color" in bsdf.inputs:
        bsdf.inputs["Emission Color"].default_value = rgba
        bsdf.inputs["Emission Strength"].default_value = emission_strength
    return mat


def curtain_pleat_runs(x0: float, x1: float, rule: dict) -> list:
    """Pleat-centre runs [(xa, xb, pitch)] for a sheer curtain over [x0, x1] (data: scene_build_rules.sheer_curtain).
    open_fraction 0 = closed across the glass; otherwise the curtain is drawn to the side(s), folds compressed."""
    span = max(0.0, x1 - x0)
    of = min(0.95, max(0.0, float(rule.get("open_fraction", 0.0))))
    if of <= 0.0 or span <= 0.0:
        return [(x0, x1, float(rule.get("pleat_pitch_m", 0.08)))]
    pitch = float(rule.get("stacked_pitch_m", 0.05))
    stack = rule.get("stack", "both_sides")
    covered = max(float(rule.get("min_stack_m", 0.2)), span * (1.0 - of))
    if stack == "both_sides":
        w = min(span / 2.0, covered / 2.0)
        return [(x0, x0 + w, pitch), (x1 - w, x1, pitch)]
    w = min(span, covered)
    return [(x0, x0 + w, pitch)] if stack == "left" else [(x1 - w, x1, pitch)]


def curtain_wave_rows(xa: float, xb: float, pitch: float, rule: dict, seed: int = 0) -> list:
    """Soft fabric folds of one curtain run (data: scene_build_rules.sheer_curtain.folds): a continuous wave across
    [xa, xb], one full period per `pitch`, each fold with its own depth (deterministic jitter), deeper toward the hem
    (`hem_flare`) and pinched at the heading tape. -> rows [(v, [(x, dy), ...])], v = 0 at the hem .. 1 at the top;
    dy = offset from the curtain line (m). Pure (no bpy) so it is tested without Blender."""
    f = rule.get("folds") or {}
    amp = float(f.get("amplitude_m", 0.035))
    jit = float(f.get("amplitude_jitter", 0.35))
    spf = max(4, int(f.get("samples_per_fold", 10)))
    flare = float(f.get("hem_flare", 0.35))
    head = float(f.get("heading_pinch", 0.55))
    rows_v = [float(v) for v in (f.get("rows") or [0.0, 0.04, 0.25, 0.5, 0.75, 0.93, 0.97, 1.0])]
    span = max(1e-6, xb - xa)
    n_fold = max(1, int(round(span / max(0.02, pitch))))
    # per-fold depth: cheap deterministic hash (same scene every build)
    depth = [1.0 + jit * (((i * 7919 + seed * 104729) % 1000) / 500.0 - 1.0) for i in range(n_fold + 1)]
    out = []
    for v in rows_v:
        scale = (1.0 + flare * (1.0 - v)) * (head if v >= 0.97 else 1.0)
        pts = []
        for k in range(n_fold * spf + 1):
            t = k / float(spf)                # fold index (float)
            i = min(n_fold - 1, int(t))
            u = t - i
            d = depth[i] * (1.0 - u) + depth[i + 1] * u
            pts.append((xa + span * k / float(n_fold * spf), amp * scale * d * math.sin(2.0 * math.pi * t)))
        out.append((v, pts))
    return out


def make_arch_glass_mat(name: str, tint_hex: str = "#DFEEF4", ior: float = 1.52, roughness: float = 0.015, refl_boost: float = 0.16):
    """Physically-based Fresnel architectural glass that passes shadow rays cleanly into the interior."""
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()

    lp = nt.nodes.new("ShaderNodeLightPath")
    fresnel = nt.nodes.new("ShaderNodeFresnel")
    fresnel.inputs["IOR"].default_value = ior

    math_max = nt.nodes.new("ShaderNodeMath")
    math_max.operation = "MAXIMUM"
    math_max.inputs[1].default_value = refl_boost

    transp = nt.nodes.new("ShaderNodeBsdfTransparent")
    transp.inputs["Color"].default_value = _hex_rgba(tint_hex)

    glossy = nt.nodes.new("ShaderNodeBsdfGlossy")
    glossy.inputs["Color"].default_value = (0.96, 0.98, 1.0, 1.0)
    glossy.inputs["Roughness"].default_value = roughness

    mix_glass = nt.nodes.new("ShaderNodeMixShader")
    mix_shadow = nt.nodes.new("ShaderNodeMixShader")
    out = nt.nodes.new("ShaderNodeOutputMaterial")

    nt.links.new(fresnel.outputs["Fac"], math_max.inputs[0])
    nt.links.new(math_max.outputs["Value"], mix_glass.inputs["Fac"])
    nt.links.new(transp.outputs["BSDF"], mix_glass.inputs[1])
    nt.links.new(glossy.outputs["BSDF"], mix_glass.inputs[2])

    # Shadow rays pass through cleanly so sunlight illuminates floor & tables inside
    nt.links.new(lp.outputs["Is Shadow Ray"], mix_shadow.inputs["Fac"])
    nt.links.new(mix_glass.outputs["Shader"], mix_shadow.inputs[1])
    nt.links.new(transp.outputs["BSDF"], mix_shadow.inputs[2])
    nt.links.new(mix_shadow.outputs["Shader"], out.inputs["Surface"])
    return mat


def _link_col(obj, collection):
    if collection is not None:
        for col in list(obj.users_collection):
            col.objects.unlink(obj)
        collection.objects.link(obj)


def _new_mesh_object(name: str, bm, mat, collection, location=(0.0, 0.0, 0.0), rotation=(0.0, 0.0, 0.0)):
    """Create an object straight from a bmesh via `bpy.data`.

    `bpy.ops.mesh.primitive_*_add` + `transform_apply` trigger a full view-layer update per call, so scene
    build time grew quadratically with object count: the 12-storey tower (~5k boxes) never finished building
    within the 900 s render timeout. Data-API creation is O(1) per object.
    """
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    obj = bpy.data.objects.new(name, me)
    obj.location = location
    obj.rotation_euler = rotation
    if mat:
        me.materials.append(mat)
    (collection or bpy.context.collection).objects.link(obj)
    return obj


def add_box(name: str, min_xyz_m: tuple, max_xyz_m: tuple, mat, collection=None):
    x0, y0, z0 = min_xyz_m
    x1, y1, z1 = max_xyz_m
    sx, sy, sz = max(0.004, x1 - x0), max(0.004, y1 - y0), max(0.004, z1 - z0)
    cx, cy, cz = (x0 + x1) * 0.5, (y0 + y1) * 0.5, (z0 + z1) * 0.5
    bm = bmesh.new()
    bm.loops.layers.uv.new("UVMap")
    bmesh.ops.create_cube(bm, size=1.0, calc_uvs=True)
    bmesh.ops.scale(bm, vec=(sx, sy, sz), verts=bm.verts)  # same as primitive_cube_add + transform_apply(scale)
    return _new_mesh_object(name, bm, mat, collection, location=(cx, cy, cz))


def add_cyl(name: str, r: float, depth: float, loc: tuple, mat, collection=None, rot_euler=(0.0, 0.0, 0.0), vertices: int = 24):
    bm = bmesh.new()
    bm.loops.layers.uv.new("UVMap")
    bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=vertices, radius1=r, radius2=r, depth=depth, calc_uvs=True)
    return _new_mesh_object(name, bm, mat, collection, location=loc, rotation=rot_euler)


def _add_boxes_batched(name: str, boxes: list, mat, collection=None):
    """Merge many axis-aligned boxes `(min_xyz_m, max_xyz_m)` into a single O(1) Blender mesh object."""
    if not boxes:
        return None
    bm = bmesh.new()
    bm.loops.layers.uv.new("UVMap")
    for mn, mx in boxes:
        x0, y0, z0 = mn
        x1, y1, z1 = mx
        sx, sy, sz = max(0.004, x1 - x0), max(0.004, y1 - y0), max(0.004, z1 - z0)
        cx, cy, cz = 0.5 * (x0 + x1), 0.5 * (y0 + y1), 0.5 * (z0 + z1)
        xf = Matrix.Translation((cx, cy, cz)) @ Matrix.Diagonal((sx, sy, sz, 1.0))
        bmesh.ops.create_cube(bm, size=1.0, matrix=xf, calc_uvs=True)
    return _new_mesh_object(name, bm, mat, collection)


def _build_unitized_curtain_wall_tower(
    spec: dict,
    W: float,
    D: float,
    front_sb_m: float,
    rear_sb: float,
    occ_storeys: list,
    z_roof_m: float,
    mats: dict,
    col_main,
    col_east_wall,
    col_decor,
):
    """Build Grade-A Unitized Curtain Wall facade, stone podium, cantilevered entrance canopy,
    champagne vertical fins, rooftop crown screen, and granite urban plaza using batched O(1) bmesh objects.
    """
    try:
        from .lib_store import load_facade_profiles
    except ImportError:
        from lib_store import load_facade_profiles
    fprof_doc = load_facade_profiles(spec=spec)
    fp = (fprof_doc.get("profiles") or {}).get("unitized_curtain_wall") or {}
    mull_pitch = max(1.0, float(fp.get("mullion_spacing_mm") or 1500) / 1000.0)
    fin_pitch = max(1.8, float(fp.get("fin_spacing_mm") or 3000) / 1000.0)
    fin_depth = max(0.12, float(fp.get("fin_depth_mm") or 240) / 1000.0)
    crown_h = max(1.8, float(fp.get("crown_height_mm") or 2600) / 1000.0)

    y_f = front_sb_m
    y_r = max(y_f + 2.0, D - rear_sb)
    h_f1 = occ_storeys[0]["height_mm"] / 1000.0 if occ_storeys else 4.8
    z_podium_top = (occ_storeys[1]["elevation_mm"] + occ_storeys[1]["height_mm"]) / 1000.0 if len(occ_storeys) >= 2 else h_f1

    # 1. Honed Granite Podium Framing Piers + Cornice Expression Band (F1..F2)
    podium_boxes = [
        ((0.0, y_f - 0.12, 0.0), (1.05, y_f + 0.35, z_podium_top)),
        ((W - 1.05, y_f - 0.12, 0.0), (W, y_f + 0.35, z_podium_top)),
        ((-0.10, y_f - 0.16, h_f1 - 0.35), (W + 0.10, y_f + 0.28, h_f1 + 0.25)),
        ((-0.14, y_f - 0.18, z_podium_top - 0.28), (W + 0.14, y_r + 0.18, z_podium_top + 0.18)),
        ((0.0, y_r - 0.35, 0.0), (1.05, y_r + 0.12, z_podium_top)),
        ((W - 1.05, y_r - 0.35, 0.0), (W, y_r + 0.12, z_podium_top)),
    ]
    _add_boxes_batched("FAC_CW_Podium_Granite", podium_boxes, mats["podium_granite"], col_main)

    # 2. Sculptural Cantilevered Entrance Canopy at Ground Lobby
    canopy_fe = next((fe for fe in (spec.get("facade_elements") or []) if fe.get("kind") == "entry_canopy"), None)
    if canopy_fe:
        cx0, cy0, cz0 = [v / 1000.0 for v in canopy_fe["bbox_min_mm"]]
        cx1, cy1, cz1 = [v / 1000.0 for v in canopy_fe["bbox_max_mm"]]
    else:
        cx0, cx1 = W * 0.18, W * 0.82
        cy0, cy1 = y_f - 3.2, y_f + 0.12
        cz0, cz1 = h_f1 - 0.48, h_f1 - 0.12
    can_frame = [
        ((cx0, cy0, cz0), (cx1, cy0 + 0.16, cz1)),
        ((cx0, cy0, cz0), (cx0 + 0.18, cy1, cz1)),
        ((cx1 - 0.18, cy0, cz0), (cx1, cy1, cz1)),
    ]
    n_tie = max(2, int(round((cx1 - cx0) / 4.0)))
    for ti in range(n_tie + 1):
        tx = cx0 + 0.25 + ti * ((cx1 - cx0 - 0.50) / max(1, n_tie))
        can_frame.append(((tx - 0.04, cy0 + 0.12, cz0 + 0.04), (tx + 0.04, cy1, cz1 - 0.04)))
    _add_boxes_batched("FAC_CW_EntryCanopy_Frame", can_frame, mats["spandrel_metal"], col_main)
    add_box("FAC_CW_EntryCanopy_Glass", (cx0 + 0.18, cy0 + 0.16, cz1 - 0.06), (cx1 - 0.18, cy1, cz1 - 0.02), mats["curtain_glass"], col_main)
    add_box("FAC_CW_EntryCanopy_LED", (cx0 + 0.35, cy0 + 0.18, cz0 - 0.015), (cx1 - 0.35, cy0 + 0.28, cz0 + 0.015), mats["cove_led"], col_main)
    # Minimalist steel-portal lobby columns supporting the cantilevered drop-off canopy
    add_cyl("FAC_CW_CanopyCol_L", 0.16, cz0, (cx0 + 0.22, cy0 + 0.22, cz0 * 0.5), mats["podium_granite"], col_main, vertices=20)
    add_cyl("FAC_CW_CanopyCol_R", 0.16, cz0, (cx1 - 0.22, cy0 + 0.22, cz0 * 0.5), mats["podium_granite"], col_main, vertices=20)

    # 3. 4-Sided Unitized Curtain Wall: Vision Glass + Metallic Spandrel Bands + Mullions/Transoms + Vertical Fins
    def _build_cw_wall(tag: str, along_x: bool, fixed_coord: float, sign_out: float, span_a: float, span_b: float, target_col, include_f1: bool = False):
        glass_boxes, spandrel_boxes, mull_boxes, fin_boxes = [], [], [], []
        n_m = max(4, int(round((span_b - span_a) / mull_pitch)))
        step_m = (span_b - span_a) / n_m
        n_f = max(2, int(round((span_b - span_a) / fin_pitch)))
        step_f = (span_b - span_a) / n_f

        start_idx = 0 if include_f1 else 1
        for st_i in occ_storeys[start_idx:]:
            zb = st_i["elevation_mm"] / 1000.0
            sh = st_i["height_mm"] / 1000.0
            z_sp0, z_sp1 = zb - 0.34, zb + 0.42
            z_gl0, z_gl1 = z_sp1, zb + sh - 0.34
            z_tr = z_gl0 + (z_gl1 - z_gl0) * 0.58

            if along_x:
                # Curtain wall plane sits slightly outside the structural slab edge (`fixed_coord + sign_out * 0.08`)
                yo = fixed_coord + sign_out * 0.08
                spandrel_boxes.append(((span_a, min(fixed_coord, yo) - 0.06, z_sp0), (span_b, max(fixed_coord, yo) + 0.06, z_sp1)))
                glass_boxes.append(((span_a + 0.08, yo - 0.015, z_gl0), (span_b - 0.08, yo + 0.015, z_gl1)))
                mull_boxes.append(((span_a, yo - 0.055, z_tr - 0.03), (span_b, yo + 0.055, z_tr + 0.03)))
                for mi in range(n_m + 1):
                    mx = span_a + mi * step_m
                    mull_boxes.append(((mx - 0.032, yo - 0.06, z_sp0), (mx + 0.032, yo + 0.06, zb + sh - 0.30)))
                for fi in range(n_f + 1):
                    fx = span_a + fi * step_f
                    fy0 = yo if sign_out > 0 else (yo - fin_depth)
                    fy1 = (yo + fin_depth) if sign_out > 0 else yo
                    fin_boxes.append(((fx - 0.025, fy0, z_sp0), (fx + 0.025, fy1, zb + sh - 0.30)))
            else:
                xo = fixed_coord + sign_out * 0.08
                spandrel_boxes.append(((min(fixed_coord, xo) - 0.06, span_a, z_sp0), (max(fixed_coord, xo) + 0.06, span_b, z_sp1)))
                glass_boxes.append(((xo - 0.015, span_a + 0.08, z_gl0), (xo + 0.015, span_b - 0.08, z_gl1)))
                mull_boxes.append(((xo - 0.055, span_a, z_tr - 0.03), (xo + 0.055, span_b, z_tr + 0.03)))
                for mi in range(n_m + 1):
                    my = span_a + mi * step_m
                    mull_boxes.append(((xo - 0.06, my - 0.032, z_sp0), (xo + 0.06, my + 0.032, zb + sh - 0.30)))
                for fi in range(n_f + 1):
                    fy = span_a + fi * step_f
                    fx0 = xo if sign_out > 0 else (xo - fin_depth)
                    fx1 = (xo + fin_depth) if sign_out > 0 else xo
                    fin_boxes.append(((fx0, fy - 0.025, z_sp0), (fx1, fy + 0.025, zb + sh - 0.30)))

        _add_boxes_batched(f"FAC_CW_{tag}_Glass", glass_boxes, mats["curtain_glass"], target_col)
        _add_boxes_batched(f"FAC_CW_{tag}_Spandrels", spandrel_boxes, mats["spandrel_metal"], target_col)
        _add_boxes_batched(f"FAC_CW_{tag}_Mullions", mull_boxes, mats["alu_charcoal"], target_col)
        _add_boxes_batched(f"FAC_CW_{tag}_Fins", fin_boxes, mats["champagne_fin"], target_col)

    _build_cw_wall("Front", True, y_f, -1.0, 0.0, W, col_main, include_f1=False)
    _build_cw_wall("Rear", True, y_r, 1.0, 0.0, W, col_main, include_f1=False)
    _build_cw_wall("West", False, 0.0, -1.0, y_f, y_r, col_main, include_f1=True)
    _build_cw_wall("East", False, W, 1.0, y_f, y_r, col_east_wall, include_f1=True)

    # 4. Rooftop Architectural Crown Screen + Illuminated Crown Trim
    z_c0, z_c1 = z_roof_m + 0.08, z_roof_m + crown_h
    crown_dark = [
        ((-0.08, y_f - 0.14, z_c1 - 0.24), (W + 0.08, y_f + 0.20, z_c1)),
        ((-0.08, y_r - 0.20, z_c1 - 0.24), (W + 0.08, y_r + 0.14, z_c1)),
        ((-0.14, y_f - 0.12, z_c1 - 0.24), (0.20, y_r + 0.12, z_c1)),
        ((0.0, y_f - 0.08, z_c0), (0.65, y_f + 0.35, z_c1)),
        ((W - 0.65, y_f - 0.08, z_c0), (W, y_f + 0.35, z_c1)),
        ((0.0, y_r - 0.35, z_c0), (0.65, y_r + 0.08, z_c1)),
        ((W - 0.65, y_r - 0.35, z_c0), (W, y_r + 0.08, z_c1)),
    ]
    _add_boxes_batched("FAC_CW_Crown_Frame", crown_dark, mats["spandrel_metal"], col_main)
    _add_boxes_batched("FAC_CW_Crown_East", [((W - 0.20, y_f - 0.12, z_c1 - 0.24), (W + 0.14, y_r + 0.12, z_c1))], mats["spandrel_metal"], col_east_wall)

    crown_louvers = []
    for xi in range(1, max(6, int(round(W / 0.65)))):
        lx = xi * (W / max(6, int(round(W / 0.65))))
        crown_louvers.append(((lx - 0.025, y_f - 0.10, z_c0), (lx + 0.025, y_f + 0.12, z_c1 - 0.24)))
        crown_louvers.append(((lx - 0.025, y_r - 0.12, z_c0), (lx + 0.025, y_r + 0.10, z_c1 - 0.24)))
    for yi in range(1, max(6, int(round((y_r - y_f) / 0.70)))):
        ly = y_f + yi * ((y_r - y_f) / max(6, int(round((y_r - y_f) / 0.70))))
        crown_louvers.append(((-0.10, ly - 0.025, z_c0), (0.12, ly + 0.025, z_c1 - 0.24)))
    _add_boxes_batched("FAC_CW_Crown_Louvers", crown_louvers, mats["champagne_fin"], col_main)
    add_box("FAC_CW_Crown_LED", (0.70, y_f - 0.13, z_c1 - 0.29), (W - 0.70, y_f - 0.05, z_c1 - 0.23), mats["cove_led"], col_main)

    # 5. Flanking Architectural Street Planters & Framing Urban Trees (never blocking front elevation center)
    pl_boxes = []
    for px_t in (-3.2, W + 3.2):
        pl_boxes.append(((px_t - 1.35, y_f - 5.2, 0.0), (px_t + 1.35, y_f - 2.6, 0.52)))
        add_cyl(f"CTX_PlazaTreeTrunk_{px_t:.0f}", 0.14, 2.8, (px_t, y_f - 3.9, 1.8), mats["dark_timber"], col_decor, vertices=10)
        for ci, (ox, oy, oz, rr) in enumerate(((0.0, 0.0, 4.1, 1.45), (0.65, -0.45, 3.6, 1.05), (-0.55, 0.45, 3.7, 1.1))):
            _fops.primitive_ico_sphere_add(subdivisions=2, radius=rr, location=(px_t + ox, y_f - 3.9 + oy, oz))
            cn = bpy.context.active_object
            _fops.shade_smooth()
            cn.name = f"CTX_PlazaTreeCanopy_{px_t:.0f}_{ci}"
            cn.scale = (1.0, 1.0, 0.78)
            cn.data.materials.append(mats["foliage_mid" if ci % 2 == 0 else "foliage_bright"])
            _link_col(cn, col_decor)
    for bx in (W * 0.22, W * 0.78):
        add_cyl(f"CTX_PlazaBollard_{bx:.1f}", 0.08, 0.72, (bx, y_f - 4.2, 0.36), mats["alu_charcoal"], col_decor, vertices=12)
        add_cyl(f"CTX_PlazaBollardGlow_{bx:.1f}", 0.085, 0.12, (bx, y_f - 4.2, 0.75), mats["cove_led"], col_decor, vertices=12)
    _add_boxes_batched("CTX_PlazaPlanters", pl_boxes, mats["podium_granite"], col_decor)


def elevation_camera_distance(W: float, total_h_m: float, c: dict) -> float:
    """Street elevation (shot 01) camera distance from data (scene_build_rules.cameras.elevation_01).
    fill_height set: the building takes that share of the frame height (vertical FOV from lens / sensor fit),
    but never closer than needed to keep `fill_width_max` of the frame width. Else the legacy max() rule."""
    lens = float(c.get("lens", 46.0))
    res = tuple(c.get("res") or (1200, 1720))
    sens = float(c.get("sensor_mm", 36.0))  # Blender AUTO fit: sensor spans the larger image side
    sens_v = sens if res[1] >= res[0] else sens * res[1] / res[0]
    sens_h = sens if res[0] >= res[1] else sens * res[0] / res[1]
    if c.get("fill_height"):
        d_h = total_h_m * lens / (float(c["fill_height"]) * sens_v)
        d_w = W * lens / (float(c.get("fill_width_max", 0.9)) * sens_h)
        return max(float(c.get("dist_floor_m", 6.0)), d_h, d_w)
    return max(float(c.get("dist_min_m", 18.0)), total_h_m * float(c.get("dist_per_height", 1.76)), W * float(c.get("dist_per_width", 2.55)))


def baseline_ab_cameras(W: float, D: float, total_h_m: float, front_sb_cam: float, elev_dist: float, cam_rules: dict = None) -> dict:
    """Single source of the baseline exterior cameras (street-front, non-estate sites) so ArchViz renders its A/B
    shots from exactly the same camera (CLAUDE_ARCHVIZ_ENGINE §8.1/§15). Shot 01 framing is data
    (scene_build_rules.cameras.elevation_01); without it the legacy constants apply."""
    c = (cam_rules or {}).get("elevation_01") or {}
    if c:
        elev_dist = elevation_camera_distance(W, total_h_m, c)
    lens = float(c.get("lens", 46.0))
    eye = float(c.get("eye_height_m", 1.85))
    sens = float(c.get("sensor_mm", 36.0))
    sh_min, sh_max = (c.get("shift_range") or (0.08, 0.24))
    shift = max(float(sh_min), min(float(sh_max), (total_h_m * 0.5 - eye) / (elev_dist * sens / lens)))
    return {
        "01": {"res": tuple(c.get("res") or (1200, 1720)), "lens": lens, "shift_y": shift,
               "loc": (W * 0.5, front_sb_cam - elev_dist, eye), "rot_deg": (90.0, 0.0, 0.0), "distance_m": round(elev_dist, 2)},
        "04": {"res": (1500, 1120), "lens": 34.0, "shift_y": 0.09,
               "loc": (W * 0.5 - W * 0.22, front_sb_cam - max(7.2, W * 1.48), 1.65), "rot_deg": (90.0, 0.0, -8.2)},
    }


def apply_camera_params(sc, cam, p: dict) -> None:
    sc.render.resolution_x, sc.render.resolution_y = p["res"]
    cam.data.type = "PERSP"
    cam.data.lens = p["lens"]
    cam.data.shift_y = p["shift_y"]
    cam.location = Vector(p["loc"])
    cam.rotation_euler = Euler(tuple(math.radians(a) for a in p["rot_deg"]), "XYZ")


def point_at(obj, target_xyz: tuple):
    direction = Vector(target_xyz) - obj.location
    obj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()



def _render_main_interior(sc, cam, view: dict, renders_dir: str, out_files: list):
    """Main interior shot from `render_views.main_interior_view` (space chosen by the building's programme)."""
    sc.render.resolution_x = 1500
    sc.render.resolution_y = 1050
    cam.data.lens = float(view.get("lens_mm") or 24.0)
    cam.data.shift_y = 0.0
    lx, ly, lz = [v / 1000.0 for v in view["location_mm"]]
    tx, ty, tz = [v / 1000.0 for v in view["target_mm"]]
    cam.location = Vector((lx, ly, lz))
    point_at(cam, (tx, ty, tz))
    p = os.path.join(renders_dir, view["id"])
    sc.render.filepath = p
    bpy.ops.render.render(write_still=True)
    out_files.append(p)

def setup_cycles_sun_sky(W: float, samples: int = 160):
    sc = bpy.context.scene
    sc.unit_settings.system = "METRIC"
    sc.unit_settings.scale_length = 1.0
    sc.render.engine = "CYCLES"

    cy = sc.cycles
    cy.device = "GPU"
    gpu_ok = False
    try:
        prefs = bpy.context.preferences.addons["cycles"].preferences
        for dtype in ("OPTIX", "CUDA"):
            try:
                prefs.compute_device_type = dtype
                prefs.get_devices()
                gpus = [d for d in prefs.devices if d.type == dtype]
                if gpus:
                    for d in prefs.devices:
                        d.use = (d.type == dtype)
                    gpu_ok = True
                    break
            except Exception:
                continue
    except Exception:
        pass
    if not gpu_ok:
        cy.device = "CPU"

    cy.samples = int(samples)
    cy.use_adaptive_sampling = True
    cy.adaptive_threshold = 0.018
    cy.use_denoising = True
    cy.max_bounces = 10
    cy.diffuse_bounces = 5
    cy.glossy_bounces = 5
    cy.transmission_bounces = 8
    cy.transparent_max_bounces = 12

    try:
        sc.view_settings.view_transform = "AgX"
        sc.view_settings.look = "AgX - Medium High Contrast"
        sc.view_settings.exposure = 0.15
    except Exception:
        pass

    # Clear Daylight Sky Gradient matching reference photograph (#7BB2E8 -> #A9CEEF)
    world = bpy.data.worlds.new("ArchSkyWorld")
    sc.world = world
    world.use_nodes = True
    nt = world.node_tree
    nt.nodes.clear()
    tex_coord = nt.nodes.new("ShaderNodeTexCoord")
    sep_xyz = nt.nodes.new("ShaderNodeSeparateXYZ")
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position = 0.0
    ramp.color_ramp.elements[0].color = _hex_rgba("#B6D4F0")  # Bright airy horizon
    ramp.color_ramp.elements[1].position = 0.48
    ramp.color_ramp.elements[1].color = _hex_rgba("#76ACE3")  # Crisp daytime blue sky
    bg = nt.nodes.new("ShaderNodeBackground")
    bg.inputs["Strength"].default_value = 0.85
    out = nt.nodes.new("ShaderNodeOutputWorld")
    nt.links.new(tex_coord.outputs["Generated"], sep_xyz.inputs["Vector"])
    nt.links.new(sep_xyz.outputs["Z"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], bg.inputs["Color"])
    nt.links.new(bg.outputs["Background"], out.inputs["Surface"])

    # Warm Tropical Morning Sun from Upper-Left-Front shining squarely onto the -Y front facade!
    _fops.light_add(type="SUN", location=(-6.5, -19.5, 21.5))
    sun = bpy.context.active_object
    sun.name = "TropicalMorningSun"
    point_at(sun, (W * 0.55, 1.5, 7.2))
    sun.data.energy = 5.4
    sun.data.angle = math.radians(1.6)
    sun.data.color = (1.0, 0.94, 0.85)


def lathe_weave(profile: list, segments: int = 36, rings: int = 14, band_every: int = 2, rib_every: int = 3,
                scale: float = 1.0, solid: bool = False):
    """Pure geometry of a woven basket: the (drop_m, radius_m) profile (drop measured down from the top) is resampled
    into `rings` rings and spun into `segments` columns; a quad is kept when it lies on a horizontal band
    (ring % band_every == 0) or a vertical rib (column % rib_every == 0) - the gaps read as an open weave.
    solid=True keeps every quad (inner glowing liner). Returns (verts [(x, y, z)], faces [(a, b, c, d)])."""
    prof = sorted((float(d), float(r)) for d, r in profile)
    total = prof[-1][0] - prof[0][0]
    pts = []
    for k in range(rings + 1):
        d = prof[0][0] + total * k / rings
        for (d0, r0), (d1, r1) in zip(prof, prof[1:]):
            if d0 <= d <= d1:
                t = 0.0 if d1 == d0 else (d - d0) / (d1 - d0)
                pts.append((d, (r0 + (r1 - r0) * t) * scale))
                break
    verts = []
    for d, r in pts:
        for i in range(segments):
            a = 2.0 * math.pi * i / segments
            verts.append((r * math.cos(a), r * math.sin(a), -d))
    faces = []
    for k in range(len(pts) - 1):
        for i in range(segments):
            if solid or k % max(1, band_every) == 0 or i % max(1, rib_every) == 0:
                a, b = k * segments + i, k * segments + (i + 1) % segments
                faces.append((a, b, b + segments, a + segments))
    return verts, faces


def townhouse_kit_boxes(x0: float, x1: float, y0: float, depth: float, h: float, kit: dict) -> list:
    """Street-front townhouse massing for context (CONTEXT_ASSUMED, no BOQ): a body set back by `recess_m`
    behind per-storey slab bands, dark recessed glazing per storey, balcony rails every `balcony_every` storeys
    from the 2nd, a dark ground-floor shopfront and optional downlight discs under the bands.
    -> [(tag, (x,y,z min), (x,y,z max), material_key)] with material_key in body/band/glass/rail/light."""
    sh = float(kit.get("storey_h_m", 3.4))
    band_h = float(kit.get("slab_band_h_m", 0.22))
    proj = float(kit.get("slab_proj_m", 0.25))
    rec = float(kit.get("recess_m", 0.9))
    side = float(kit.get("side_wall_m", 0.25))
    every = max(1, int(kit.get("balcony_every", 1)))
    rails = [float(z) for z in (kit.get("rail_heights_m") or [0.35, 0.7, 1.05])]
    out = [("Body", (x0, y0 + rec, 0.0), (x1, y0 + depth, h), "body")]
    if x1 - x0 > 2.0 * side + 0.5:
        out.append(("SideL", (x0, y0, 0.0), (x0 + side, y0 + rec, h), "body"))
        out.append(("SideR", (x1 - side, y0, 0.0), (x1, y0 + rec, h), "body"))
    gx0, gx1 = x0 + side + 0.15, x1 - side - 0.15
    k, z = 0, 0.0
    mull = 0.045
    while z + sh <= h + 1e-6:
        zt = z + sh
        if zt < h - 0.05:
            out.append((f"Band{k}", (x0, y0 - proj, zt - band_h), (x1, y0 + rec, zt), "band"))
            if kit.get("downlights", True):
                for dx_l in (-0.28 * (x1 - x0), 0.28 * (x1 - x0)) if (x1 - x0) >= 3.2 else (0.0,):
                    cx = 0.5 * (x0 + x1) + dx_l
                    out.append((f"Light{k}_{dx_l:.1f}", (cx - 0.09, y0 + 0.25, zt - band_h - 0.012), (cx + 0.09, y0 + 0.43, zt - band_h), "light"))
        if gx1 - gx0 > 0.4:
            gz0 = z + (0.05 if k == 0 else 0.25)
            gz1 = zt - band_h - 0.20
            if gz1 > gz0 + 0.4:
                gy = y0 + rec - 0.04
                out.append((f"InteriorBack{k}", (gx0, gy + 0.45, gz0), (gx1, gy + 0.52, gz1), "interior"))
                out.append((f"Glass{k}", (gx0, gy, gz0), (gx1, gy + 0.03, gz1), "glass"))
                # Aluminum window perimeter frame & vertical mullions so glazing reads as real windows, never black slabs.
                out.append((f"FrameL{k}", (gx0, gy - 0.03, gz0), (gx0 + mull, gy + 0.04, gz1), "frame"))
                out.append((f"FrameR{k}", (gx1 - mull, gy - 0.03, gz0), (gx1, gy + 0.04, gz1), "frame"))
                out.append((f"FrameB{k}", (gx0, gy - 0.03, gz0), (gx1, gy + 0.04, gz0 + mull), "frame"))
                out.append((f"FrameT{k}", (gx0, gy - 0.03, gz1 - mull), (gx1, gy + 0.04, gz1), "frame"))
                n_pan = max(2, min(4, int(round((gx1 - gx0) / 1.15))))
                for mi in range(1, n_pan):
                    mx = gx0 + (gx1 - gx0) * (mi / n_pan)
                    out.append((f"Mullion{k}_{mi}", (mx - 0.02, gy - 0.025, gz0), (mx + 0.02, gy + 0.035, gz1), "frame"))
                if k > 0 and gz1 - gz0 > 1.4:
                    hz = gz0 + 0.72 * (gz1 - gz0)
                    out.append((f"Transom{k}", (gx0, gy - 0.025, hz - 0.02), (gx1, gy + 0.035, hz + 0.02), "frame"))
        if k >= 1 and (k - 1) % every == 0 and zt < h + 1e-6:
            for j, zr in enumerate(rails):
                out.append((f"Rail{k}_{j}", (x0 + side, y0 - 0.02, z + zr), (x1 - side, y0 + 0.02, z + zr + 0.035), "rail"))
            # Vertical rail stanchions anchoring horizontal bars cleanly into the slab band
            for sp_i in range(max(2, int(round((x1 - x0) / 1.2)) + 1)):
                rx = x0 + side + (x1 - x0 - 2.0 * side) * (sp_i / max(1, max(2, int(round((x1 - x0) / 1.2)))))
                out.append((f"Post{k}_{sp_i}", (rx - 0.018, y0 - 0.02, z), (rx + 0.018, y0 + 0.02, z + max(rails)), "rail"))
        z, k = zt, k + 1
    return out


def lane_dash_boxes(x_from: float, x_to: float, y_curb: float, z_top: float, rule: dict) -> list:
    """Dashed lane lines painted on the road, `lines` = offsets (m) from the curb edge into the road.
    -> [((x,y,z min), (x,y,z max))]; dashes start at a multiple of the period so they do not slide with x_from."""
    dash, gap = float(rule.get("dash_m", 3.0)), float(rule.get("gap_m", 6.0))
    wid, th = float(rule.get("width_m", 0.15)), float(rule.get("thickness_m", 0.004))
    period = dash + gap
    if period <= 0 or dash <= 0:
        return []
    out = []
    for off in rule.get("lines") or [3.5]:
        yc = y_curb - float(off)
        x = math.floor(x_from / period) * period
        while x < x_to:
            a, b = max(x, x_from), min(x + dash, x_to)
            if b > a:
                out.append(((a, yc - wid / 2.0, z_top), (b, yc + wid / 2.0, z_top + th)))
            x += period
    return out


def sign_awning_boxes(x0: float, x1: float, y_front: float, z_under: float, aw: dict):
    """Slatted timber awning under a sign box (data: scene_build_rules.sign_awning). Slats run out from the facade
    (along -Y) on a back ledger and a front fascia beam, carried by brackets; the tilt drops the outer edge.
    Returns (slat boxes, frame boxes) as ((x0, y0, z0), (x1, y1, z1)) in metres."""
    depth = float(aw.get("depth_m", 0.6))
    drop = float(aw.get("drop_m", 0.06))
    sw, gap, st = float(aw.get("slat_w_m", 0.045)), float(aw.get("slat_gap_m", 0.035)), float(aw.get("slat_t_m", 0.03))
    fall = depth * math.tan(math.radians(float(aw.get("tilt_deg", 6.0))))
    z_top = z_under - drop
    n = max(2, int((x1 - x0 - 0.1) // (sw + gap)))
    pitch = (x1 - x0 - 0.1 - sw) / max(1, n - 1)
    slats = []
    for i in range(n):
        xa = x0 + 0.05 + i * pitch
        slats.append(((xa, y_front - depth, z_top - st - fall * 0.5), (xa + sw, y_front, z_top - fall * 0.5)))
    bh, bw = float(aw.get("beam_h_m", 0.12)), float(aw.get("beam_w_m", 0.06))
    frame = [((x0, y_front - 0.08, z_top - st - bh), (x1, y_front, z_top - st)),                       # back ledger
             ((x0, y_front - depth, z_top - st - bh - fall), (x1, y_front - depth + bw, z_top - st - fall))]  # fascia
    nb = max(2, int(aw.get("brackets", 4)))
    for b in range(nb):
        bx = x0 + 0.15 + b * ((x1 - x0 - 0.30) / (nb - 1))
        frame.append(((bx - 0.03, y_front - depth + bw, z_top - st - bh * 0.9 - fall * 0.5), (bx + 0.03, y_front, z_top - st - fall * 0.3)))
    return slats, frame


def pack_planter_band(slot_long: float, slot_short: float, variants: list, rule: dict, seed: int = 7, slot_h: float = 0.0) -> list:
    """Pure: densely pack real-size plant variants along a planter band (no pots). variants = [{key, w, d, h}] in m.
    Eligible: h >= min_h_m and short side <= slot_short * max_overhang_ratio (foliage may spill over the lip), and
    with `slot_h` given, h <= slot_h * max_height_ratio (a tall plant never walls off the glazing above the planter).
    Each unit turns its long side along the band; pitch = along_size * (1 - overlap); rows across the slot =
    clamp(round(slot_short / mean short side), 1, max_rows), odd rows staggered by half a pitch.
    Returns [{key, along, across, yaw_deg, scale}] centred on the slot (along in [-L/2, L/2])."""
    import random as _random
    rng = _random.Random(seed)
    over = float(rule.get("max_overhang_ratio", 1.6))
    h_cap = float(slot_h) * float(rule["max_height_ratio"]) if slot_h > 0 and rule.get("max_height_ratio") else float("inf")
    elig = [v for v in variants if float(v["h"]) >= float(rule.get("min_h_m", 0.15)) and float(v["h"]) <= h_cap
            and min(float(v["w"]), float(v["d"])) <= max(0.05, slot_short) * over]
    if not elig or slot_long <= 0:
        return []
    s_lo, s_hi = (rule.get("scale_jitter") or [0.9, 1.1])[:2]
    overlap = min(0.8, max(0.0, float(rule.get("overlap", 0.3))))
    mean_short = sum(min(float(v["w"]), float(v["d"])) for v in elig) / len(elig)
    rows = max(1, min(int(rule.get("max_rows", 2)), int(round(max(0.05, slot_short) / max(0.05, mean_short)))))
    jit = float(rule.get("yaw_jitter_deg", 15.0))
    out = []
    for r in range(rows):
        across = ((r + 0.5) / rows - 0.5) * slot_short
        cursor = -slot_long * 0.5
        first = True
        while cursor < slot_long * 0.5:
            v = elig[rng.randrange(len(elig))]
            s = rng.uniform(float(s_lo), float(s_hi))
            w, d = float(v["w"]) * s, float(v["d"]) * s
            along_sz = max(w, d)
            yaw = (0.0 if w >= d else 90.0) + rng.choice((0.0, 180.0)) + rng.uniform(-jit, jit)
            if first and r % 2 == 1:
                cursor -= along_sz * (1.0 - overlap) * 0.5
            first = False
            c = min(slot_long * 0.5, max(-slot_long * 0.5, cursor + along_sz * 0.5))
            out.append({"key": v["key"], "along": round(c, 4), "across": round(across, 4), "yaw_deg": round(yaw, 2), "scale": round(s, 4)})
            cursor += max(0.05, along_sz * (1.0 - overlap))
    return out


def group_names_by_regex(names: list, pattern: str) -> dict:
    """Pure: {matched prefix: [names]} for names whose START matches `pattern` (re.match). Instances of one placed
    asset (e.g. AVZ_CTX_Lamp_0_0, AVZ_CTX_Lamp_0_1) group under the prefix the pattern matches (AVZ_CTX_Lamp_0)."""
    import re as _re
    rx = _re.compile(pattern)
    out = {}
    for n in names:
        m = rx.match(n)
        if m:
            out.setdefault(m.group(0), []).append(n)
    return out


def preset_light_location(bmin: tuple, bmax: tuple, spec: dict) -> tuple:
    """Pure: where a preset light sits on a target bbox. anchor: top (centre of the top face) | front_bottom
    (front = min-Y face, the street side; bottom edge) | centre; offset_m added in world metres."""
    cx, cy, cz = [(a + b) * 0.5 for a, b in zip(bmin, bmax)]
    anchor = spec.get("anchor", "top")
    if anchor == "top":
        base = (cx, cy, bmax[2])
    elif anchor == "front_bottom":
        base = (cx, bmin[1], bmin[2])
    else:
        base = (cx, cy, cz)
    off = spec.get("offset_m") or [0.0, 0.0, 0.0]
    return tuple(round(base[k] + float(off[k]), 4) for k in range(3))


def sky_gradient_stops(stops: list) -> list:
    """Pure: data stops [[z, hex]] (z = view-direction height, -1 nadir .. 1 zenith) -> sorted [(t, hex)] with
    t = (z + 1) / 2 in [0, 1] for a ColorRamp."""
    out = sorted((max(0.0, min(1.0, (float(z) + 1.0) * 0.5)), str(h)) for z, h in stops)
    return [(round(t, 5), h) for t, h in out]


def _mesh_object(name: str, verts: list, faces: list, loc: tuple, mat, col):
    me = bpy.data.meshes.new(name)
    me.from_pydata(verts, [], faces)
    me.update()
    ob = bpy.data.objects.new(name, me)
    ob.location = loc
    me.materials.append(mat)
    for p in me.polygons:
        p.use_smooth = True
    if col is not None:
        col.objects.link(ob)
    else:
        bpy.context.scene.collection.objects.link(ob)
    return ob


_DEFAULT_PENDANT_SHAPE = {"profile": [[0.0, 0.05], [0.04, 0.12], [0.12, 0.19], [0.22, 0.215], [0.27, 0.20]],
                          "segments": 36, "rings": 14, "band_every": 2, "rib_every": 3, "liner_scale": 0.9}


def _add_rattan_pendant(tag: str, lx: float, ly: float, z_ceil: float, mats: dict, col, cord_len: float = 0.34, energy: float = 65.0,
                        shape: dict = None):
    """Woven rattan basket pendant: open weave (lathe_weave) over a glowing liner + warm bulb and point light.
    Shape is data (scene_build_rules.pendants.shape: profile, weave density, liner scale)."""
    sh = dict(_DEFAULT_PENDANT_SHAPE, **(shape or {}))
    add_cyl(f"Cord_{tag}", 0.006, cord_len, (lx, ly, z_ceil - cord_len * 0.5), mats["alu_charcoal"], col, vertices=10)
    add_cyl(f"Canopy_{tag}", 0.045, 0.025, (lx, ly, z_ceil - 0.012), mats["alu_charcoal"], col, vertices=16)
    z_top = z_ceil - cord_len
    wv, wf = lathe_weave(sh["profile"], int(sh["segments"]), int(sh["rings"]), int(sh["band_every"]), int(sh["rib_every"]))
    _mesh_object(f"RattanBand_{tag}_weave", wv, wf, (lx, ly, z_top), mats["rattan_weave"], col)
    lv, lf = lathe_weave(sh["profile"], int(sh["segments"]) // 2, max(4, int(sh["rings"]) // 2), scale=float(sh["liner_scale"]), solid=True)
    _mesh_object(f"RattanBand_{tag}_liner", lv, lf, (lx, ly, z_top), mats["rattan_glow"], col)
    depth = max(d for d, _r in sh["profile"])

    # Warm glowing Edison bulb inside basket
    _fops.primitive_uv_sphere_add(segments=16, ring_count=10, radius=0.042, location=(lx, ly, z_top - depth * 0.63))
    bulb = bpy.context.active_object
    bulb.data.materials.append(mats["bulb_warm"])
    _link_col(bulb, col)

    _fops.light_add(type="POINT", location=(lx, ly, z_top - depth * 0.78))
    lt = bpy.context.active_object
    lt.data.energy = energy
    lt.data.shadow_soft_size = 0.16
    lt.data.color = (1.0, 0.73, 0.38)
    _link_col(lt, col)


def _add_dome_pendant(tag: str, lx: float, ly: float, z_ceil: float, col, rule: dict):
    """Solid metal dome pendant (e.g. a second, darker row behind the glass). Shape, colour, cord, light: data
    (scene_build_rules.pendants.second_row)."""
    prof = rule.get("profile") or [[0.0, 0.03], [0.05, 0.09], [0.13, 0.15], [0.17, 0.165]]
    cord = float(rule.get("cord_len_m", 0.75))
    shell = make_mat(f"DomePendant_{rule.get('color_hex', '#2B2B2B')}", rule.get("color_hex") or "#2B2B2B",
                     roughness=float(rule.get("roughness", 0.35)), metallic=float(rule.get("metallic", 0.6)))
    add_cyl(f"Cord_{tag}", 0.005, cord, (lx, ly, z_ceil - cord * 0.5), shell, col, vertices=10)
    z_top = z_ceil - cord
    v, f = lathe_weave(prof, 32, 8, scale=1.0, solid=True)
    _mesh_object(f"DomePendant_{tag}", v, f, (lx, ly, z_top), shell, col)
    depth = max(d for d, _r in prof)
    _fops.light_add(type="POINT", location=(lx, ly, z_top - depth * 0.85))
    lt = bpy.context.active_object
    lt.data.energy = float(rule.get("energy", 25.0))
    lt.data.shadow_soft_size = 0.08
    lt.data.color = (1.0, 0.76, 0.45)
    _link_col(lt, col)


def design_chairs_world(fx: dict, seat: dict) -> list:
    """Chairs of a placed set in metres from the resolved catalog seating (same maths as seating.world_chairs)."""
    rot = math.radians(float(fx.get("rot_deg", 0) or 0))
    c, s = math.cos(rot), math.sin(rot)
    px, py = float(fx["pos_mm"][0]), float(fx["pos_mm"][1])
    cw, cd, ch = seat["chair_bbox_mm"]
    out = []
    for sl in seat.get("slots") or []:
        bx, by = sl["back"]
        wbx, wby = c * bx - s * by, s * bx + c * by
        out.append({"x": (px + c * sl["x"] - s * sl["y"]) / 1000.0, "y": (py + s * sl["x"] + c * sl["y"]) / 1000.0,
                    "yaw": math.atan2(wby, wbx) - math.pi / 2.0, "w": cw / 1000.0, "d": cd / 1000.0, "h": ch / 1000.0,
                    "seat_h": float(seat.get("seat_height_mm", 450)) / 1000.0})
    return out


def _tbl_rot(bb, fx):
    """Table bbox [w, d, h] in world axes for a fixture rotated 0/90/180/270."""
    if not bb:
        return None
    return [bb[1], bb[0], bb[2]] if int(fx.get("rot_deg", 0) or 0) % 180 == 90 else list(bb)


def _add_design_chair(prefix: str, idx: int, chm: dict, z0: float, mats: dict, col):
    """A chair at the REAL size of the design chair product (bbox w x d x h): seat, back on the +y local side,
    4 legs; rotated by yaw about its centre. Part names `{prefix}Seat_{i}`, `{prefix}Back_{i}`, `{prefix}Leg_{i}_{k}`."""
    w, d, h, sh = chm["w"], chm["d"], chm["h"], chm["seat_h"]
    cy_, sy_ = math.cos(chm["yaw"]), math.sin(chm["yaw"])
    parts = [(f"{prefix}Seat_{idx}", (0.0, 0.0, sh - 0.02), (w, d, 0.04), mats["honey_oak"]),
             (f"{prefix}Back_{idx}", (0.0, d * 0.5 - 0.02, (sh + h) * 0.5), (w * 0.94, 0.04, h - sh), mats["honey_oak"])]
    for k, (lx, ly) in enumerate(((-1, -1), (1, -1), (-1, 1), (1, 1))):
        parts.append((f"{prefix}Leg_{idx}_{k}", (lx * (w * 0.5 - 0.03), ly * (d * 0.5 - 0.03), (sh - 0.04) * 0.5), (0.035, 0.035, sh - 0.04), mats["oak_timber"]))
    for name, (lx, ly, lz), (sx, sz_y, sz), mat in parts:
        ob = add_box(name, (-sx / 2, -sz_y / 2, -sz / 2), (sx / 2, sz_y / 2, sz / 2), mat, col)
        ob.location = (chm["x"] + cy_ * lx - sy_ * ly, chm["y"] + sy_ * lx + cy_ * ly, z0 + lz)
        ob.rotation_euler = (0.0, 0.0, chm["yaw"])


def _add_dining_set_4pax(tag: str, cx: float, cy: float, z0: float, mats: dict, col, chairs: list = None, table_mm: list = None):
    """Honey-oak rectangular dining table + chairs + tabletop condiments. With catalog seating the table is the
    catalog bbox and the chairs are the design chair product at real size (`chairs` from design_chairs_world)."""
    if table_mm:
        hx, hy, th = table_mm[0] / 2000.0, table_mm[1] / 2000.0, (float(table_mm[2]) / 1000.0 if len(table_mm) > 2 else 0.76)
    else:
        hx, hy, th = 0.58, 0.36, 0.76  # legacy table (1.16 x 0.72 m)
    add_box(f"{tag}_Top", (cx - hx, cy - hy, z0 + th - 0.04), (cx + hx, cy + hy, z0 + th), mats["honey_oak"], col)
    add_box(f"{tag}_Apron", (cx - hx + 0.06, cy - hy + 0.06, z0 + th - 0.10), (cx + hx - 0.06, cy + hy - 0.06, z0 + th - 0.04), mats["oak_timber"], col)
    for lx_off in (-1, 1):
        for ly_off in (-1, 1):
            add_cyl(f"{tag}_Leg_{lx_off}_{ly_off}", 0.022, th - 0.04, (cx + lx_off * (hx - 0.08), cy + ly_off * (hy - 0.07), z0 + (th - 0.04) / 2), mats["oak_timber"], col, vertices=12)

    # Ceramic dipping sauce set & chopstick holder on table
    add_cyl(f"{tag}_TeaPot", 0.05, 0.09, (cx - 0.08, cy, z0 + th + 0.045), mats["ceramic_white"], col, vertices=14)
    add_cyl(f"{tag}_Bowl1", 0.045, 0.04, (cx + 0.10, cy - 0.08, z0 + th + 0.02), mats["ceramic_white"], col, vertices=14)

    if chairs is not None:  # design chairs from the catalog seating (real product size)
        for idx_c, chm in enumerate(chairs):
            _add_design_chair(f"{tag}_Ch", idx_c, chm, z0, mats, col)
        return
    # legacy (no seating data): 4 Chairs (2 on front -Y side, 2 on back +Y side) facing the table
    chair_specs = [
        (cx - 0.29, cy - 0.44, 1.0),
        (cx + 0.29, cy - 0.44, 1.0),
        (cx - 0.29, cy + 0.44, -1.0),
        (cx + 0.29, cy + 0.44, -1.0),
    ]
    for idx_c, (chx, chy, dir_y) in enumerate(chair_specs):
        # Seat cushion + oak frame
        add_box(f"{tag}_ChSeat_{idx_c}", (chx - 0.21, chy - 0.20, z0 + 0.43), (chx + 0.21, chy + 0.20, z0 + 0.47), mats["honey_oak"], col)
        for sx in (-0.18, 0.18):
            for sy in (-0.17, 0.17):
                leg_h = 0.79 if (sy * dir_y < 0) else 0.44
                add_cyl(f"{tag}_ChLeg_{idx_c}_{sx}_{sy}", 0.015, leg_h, (chx + sx, chy + sy, z0 + leg_h * 0.5), mats["oak_timber"], col, vertices=10)
        # Curved/woven cane backrest on outer side (-dir_y)
        back_y = chy - dir_y * 0.17
        add_box(f"{tag}_ChBack_{idx_c}", (chx - 0.20, back_y - 0.015, z0 + 0.61), (chx + 0.20, back_y + 0.015, z0 + 0.79), mats["honey_oak"], col)
        add_box(f"{tag}_ChCane_{idx_c}", (chx - 0.16, back_y - 0.018, z0 + 0.64), (chx + 0.16, back_y + 0.018, z0 + 0.76), mats["cane_natural"], col)


def _add_planter_hedge(tag: str, x0: float, x1: float, y_front: float, z_top: float, mats: dict, col):
    """Layered lush tropical foliage hedge arching naturally along any planter box `[x0..x1]` at `z_top`."""
    span = max(0.6, x1 - x0)
    leaf_mats = [mats["foliage_deep"], mats["foliage_mid"], mats["foliage_bright"]]
    add_box(f"{tag}_Soil", (x0 + 0.10, y_front + 0.04, z_top - 0.14), (x1 - 0.10, y_front + 0.44, z_top - 0.01), mats["dark_timber"], col)
    n_clusters = max(6, int(round(span / 0.14)))
    for i in range(n_clusters):
        cx = x0 + 0.16 + i * ((span - 0.32) / max(1, n_clusters - 1))
        for layer in range(4):
            ang_z = math.radians(-35.0 + 24.0 * ((i * 3 + layer * 5) % 4) - 10.0)
            tilt_x = math.radians(32.0 + 14.0 * (layer % 3))
            roll_y = math.radians(-18.0 + 12.0 * ((i + layer) % 4))
            ly = y_front + 0.12 + 0.08 * layer + 0.04 * math.sin(i * 1.9 + layer)
            lz = z_top + 0.04 + 0.09 * layer + 0.05 * math.cos(i * 1.4)
            _fops.primitive_ico_sphere_add(subdivisions=2, radius=0.18 + 0.025 * (layer % 2), location=(cx, ly, lz))
            lf = bpy.context.active_object
            _fops.shade_smooth()
            lf.name = f"{tag}_Leaf_{i}_{layer}"
            lf["cf_slot"] = "planter_band"
            lf.scale = (0.92, 1.35, 0.24)
            lf.rotation_euler = Euler((tilt_x, roll_y, ang_z), "XYZ")
            lf.data.materials.append(leaf_mats[(i + layer) % 3])
            _link_col(lf, col)


def _add_pitched_roof(name: str, x0: float, y0: float, x1: float, y1: float, z0: float, z_ridge: float, mat, col):
    """Build a watertight 4-slope hipped/gable tile roof mesh from spec bounding box."""
    import bmesh
    bm = bmesh.new()
    xm = (x0 + x1) * 0.5
    inset_y = min(1.4, (y1 - y0) * 0.22)
    v0 = bm.verts.new((x0, y0, z0))
    v1 = bm.verts.new((x1, y0, z0))
    v2 = bm.verts.new((x1, y1, z0))
    v3 = bm.verts.new((x0, y1, z0))
    vr_f = bm.verts.new((xm, y0 + inset_y, z_ridge))
    vr_b = bm.verts.new((xm, y1 - inset_y, z_ridge))
    bm.faces.new((v0, v1, vr_f))
    bm.faces.new((v1, v2, vr_b, vr_f))
    bm.faces.new((v2, v3, vr_b))
    bm.faces.new((v3, v0, vr_f, vr_b))
    bm.faces.new((v3, v2, v1, v0))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    ob = bpy.data.objects.new(name, me)
    ob.data.materials.append(mat)
    _link_col(ob, col)
    return ob


def _add_terrace_tropical_palms(x_base: float, y_base: float, z_base: float, mats: dict, col, tag: str):
    """Tall architectural Strelitzia / tropical palm fronds behind F4 glass balustrade."""
    leaf_mats = [mats["foliage_deep"], mats["foliage_mid"], mats["foliage_bright"]]
    for fi in range(9):
        az = math.radians(-65.0 + fi * 17.0)
        tilt = math.radians(22.0 + 6.0 * (fi % 3))
        h = 0.75 + 0.12 * (fi % 3)
        lx = x_base + 0.22 * math.sin(az)
        ly = y_base + 0.18 * math.cos(az)
        lz = z_base + h
        _fops.primitive_ico_sphere_add(subdivisions=2, radius=0.28, location=(lx, ly, lz))
        fr = bpy.context.active_object
        fr.name = f"PalmFrond_{tag}_{fi}"
        fr.scale = (0.48, 0.18, 2.35)
        fr.rotation_euler = Euler((tilt * math.cos(az), tilt * math.sin(az), az), "XYZ")
        fr.data.materials.append(leaf_mats[fi % 3])
        _link_col(fr, col)


def scene_rules(spec: dict) -> dict:
    """Merged scene-build rules handed in by the caller (spec['_scene_rules']); else the packaged base JSON."""
    r = spec.get("_scene_rules")
    if isinstance(r, dict) and r:
        return r
    p = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "arch_libraries", "norms_materials", "scene_build_rules.json")
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def _glass_for_storey(srules: dict, storey_id: str, glass_mats: dict, fallback):
    by = ((srules.get("glass") or {}).get("by_storey")) or {}
    key = by.get(storey_id) or by.get("ground" if storey_id == "F1" else "upper")
    return glass_mats.get(key) or fallback


def tag_placeholders(srules: dict) -> dict:
    """Tag procedural loose-item meshes (by material name -> category) with cf_placeholder so ArchViz must
    replace or remove them; the leak gate counts what is left."""
    cats = ((srules.get("placeholders") or {}).get("material_categories")) or {}
    counts: dict = {}
    for ob in bpy.data.objects:
        if ob.type != "MESH" or not ob.data.materials:
            continue
        for m in ob.data.materials:
            cat = cats.get(m.name) if m else None
            if cat:
                ob["cf_placeholder"] = cat
                counts[cat] = counts.get(cat, 0) + 1
                break
    return counts


def build_scene_from_spec(spec: dict):
    srules = scene_rules(spec)
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)

    col_main = bpy.data.collections.new("BIM_Main")
    col_east_wall = bpy.data.collections.new("BIM_CutawayWall_East")
    col_decor = bpy.data.collections.new("Decor_NotInBOQ")
    bpy.context.scene.collection.children.link(col_main)
    bpy.context.scene.collection.children.link(col_east_wall)
    bpy.context.scene.collection.children.link(col_decor)

    pal = spec.get("palette") or {}
    mats = {
        "stucco_cream": make_mat("WallPrimary", pal.get("wall_hex") or "#FBF4E6", roughness=0.70),
        "plinth_white": make_mat("TrimStone", pal.get("trim_hex") or "#FCFBF8", roughness=0.52),
        "concrete_slab": make_mat("ConcreteSlab", "#DED7CC", roughness=0.80),
        "floor_tile": make_mat("FloorTileTerrazzo", "#EDE4D3", roughness=0.26, coat=0.25),
        "wc_tile": make_mat("WcStoneTile", "#D7E0DF", roughness=0.25),
        "honey_oak": make_mat("AccentWood", pal.get("wood_hex") or "#DBA36A", roughness=0.45),
        "oak_timber": make_mat("WarmOakSoffit", "#C2854C", roughness=0.48),
        "dark_timber": make_mat("RoastedWalnut", "#7A4B24", roughness=0.52),
        "roof_tile": make_mat("RoofTile", pal.get("roof_hex") or "#9A3412", roughness=0.58),
        "cane_natural": make_mat("NaturalCaneWeave", "#DFB37C", roughness=0.62),
        "alu_charcoal": make_mat("FrameMetal", pal.get("frame_hex") or "#23262B", roughness=0.28, metallic=0.72),
        "fabric_sofa": make_mat("UpholsteryLinen", "#D6CFC4", roughness=0.78),
        "clear_glass": make_arch_glass_mat("ClearArchGlass", "#E4F0F5", ior=1.50, roughness=0.012, refl_boost=0.12),
        "dark_window_glass": make_arch_glass_mat("UpperReflectiveGlass", "#BDD4E0", ior=1.54, roughness=0.010, refl_boost=0.24),
        "curtain_glass": make_arch_glass_mat("CurtainWallLowEGlass", "#5C89AB", ior=1.56, roughness=0.012, refl_boost=0.30),
        "spandrel_metal": make_mat("SpandrelDarkPanel", "#1E293B", roughness=0.22, metallic=0.78),
        "champagne_fin": make_mat("ChampagneAluFin", "#C4CBD3", roughness=0.26, metallic=0.84),
        "podium_granite": make_mat("PodiumHonedGranite", "#D5DAE0", roughness=0.38, coat=0.22),
        "balustrade_glass": make_arch_glass_mat("TemperedBalustradeGlass", "#9CC4D4", ior=1.52, roughness=0.015, refl_boost=0.22),
        "sheer_curtain": make_arch_glass_mat("SheerWhiteVoile", "#FAF8F4", ior=1.08, roughness=0.42, refl_boost=0.58),
        "rattan_weave": make_mat("RattanWeave", "#CE8E46", roughness=0.62, emission_strength=1.1),
        "rattan_glow": make_mat("RattanInnerGlow", "#ECA34B", roughness=0.55, emission_strength=3.2),
        "bulb_warm": make_mat("WarmEdisonBulb", "#FFE09E", roughness=0.15, emission_strength=22.0),
        "cove_led": make_mat("WarmCoveLED", "#FFCA7A", roughness=0.25, emission_strength=6.5),
        "sign_white_3d": make_mat("SignCrispWhite", "#FDFCFA", roughness=0.24, emission_strength=0.18, coat=0.35),
        "foliage_deep": make_mat("FoliageDeep", "#184A17", roughness=0.44, coat=0.2),
        "foliage_mid": make_mat("FoliageEmerald", "#2B6E22", roughness=0.46, coat=0.2),
        "foliage_bright": make_mat("FoliageLime", "#458F30", roughness=0.48, coat=0.15),
        "ceramic_white": make_mat("CeramicPorcelain", "#F8FAFC", roughness=0.12, coat=0.5),
        "stainless": make_mat("BrushedSS304", "#E2E8F0", roughness=0.20, metallic=0.92),
        "sidewalk": make_mat("SidewalkStone", "#DDD5C9", roughness=0.78),
        "sidewalk_joint": make_mat("PaverJoint", "#BEB5A8", roughness=0.85),
        "asphalt": make_mat("StreetAsphalt", "#585D66", roughness=0.86),
        "lawn_grass": make_mat("ResortLawnGrass", "#3E7C2B", roughness=0.76),
        "earth_surround": make_mat("CountrysideMeadow", "#6D8556", roughness=0.88),
        "koi_water": make_arch_glass_mat("KoiPondWater", "#0F766E", ior=1.333, roughness=0.025, refl_boost=0.30),
        "basalt_stone": make_mat("BasaltNonSlipStone", "#6B7280", roughness=0.68),
        "red_boundary": make_mat("RedBoundaryCoping", "#C8372D", roughness=0.45),
    }
    glass_mats = {k: make_arch_glass_mat(g.get("name") or f"Glass_{k}", g.get("tint_hex") or "#E4F0F5", ior=float(g.get("ior") or 1.5),
                                         roughness=float(g.get("roughness") or 0.012), refl_boost=float(g.get("refl_boost") or 0.12))
                  for k, g in (((srules.get("glass") or {}).get("materials")) or {}).items()}
    pend_r = srules.get("pendants") or {}
    if pend_r.get("bulb_emission") is not None:
        bsdf_b = next((n for n in mats["bulb_warm"].node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)
        if bsdf_b and "Emission Strength" in bsdf_b.inputs:
            bsdf_b.inputs["Emission Strength"].default_value = float(pend_r["bulb_emission"])

    W = spec["site"]["width_mm"] / 1000.0
    D = spec["site"]["depth_mm"] / 1000.0
    rear_sb = spec["site"].get("rear_setback_mm", 1500) / 1000.0
    storeys = {s["id"]: s for s in spec.get("storeys") or []}
    estate = spec.get("estate_site") if isinstance(spec.get("estate_site"), dict) and spec["estate_site"].get("enabled") else None

    if estate and estate.get("boundary_polygon_mm"):
        import bmesh
        poly_m = [[pt[0] / 1000.0, pt[1] / 1000.0] for pt in estate["boundary_polygon_mm"]]
        min_xm, min_ym, max_xm, max_ym = [v / 1000.0 for v in estate["bbox_mm"]]
        # Surrounding rural meadow base
        add_box("CTX_CountrysideMeadow", (min_xm - 22.0, min_ym - 22.0, -0.32), (max_xm + 22.0, max_ym + 22.0, -0.15), mats["earth_surround"], col_decor)
        # Exact polygonal lush lawn parcel (`LS-LAWN-CARPET`)
        bm_l = bmesh.new()
        top_vs = [bm_l.verts.new((px, py, -0.02)) for px, py in poly_m]
        bot_vs = [bm_l.verts.new((px, py, -0.18)) for px, py in poly_m]
        bm_l.faces.new(top_vs)
        bm_l.faces.new(list(reversed(bot_vs)))
        for idx_p in range(len(poly_m)):
            jn = (idx_p + 1) % len(poly_m)
            bm_l.faces.new((top_vs[idx_p], top_vs[jn], bot_vs[jn], bot_vs[idx_p]))
        bmesh.ops.recalc_face_normals(bm_l, faces=bm_l.faces)
        me_l = bpy.data.meshes.new("LS-LAWN-CARPET")
        bm_l.to_mesh(me_l)
        bm_l.free()
        ob_l = bpy.data.objects.new("LS-LAWN-CARPET", me_l)
        ob_l.data.materials.append(mats["lawn_grass"])
        _link_col(ob_l, col_main)

        # Villa stone veranda apron & plinth
        add_box("CTX_VillaVerandaApron", (-0.85, -1.65, -0.01), (W + 0.85, D + 0.85, 0.14), mats["plinth_white"], col_main)

        # Front rural road along `road_segment_mm`
        rseg_m = [[p[0] / 1000.0, p[1] / 1000.0] for p in (estate.get("road_segment_mm") or [estate["boundary_polygon_mm"][0], estate["boundary_polygon_mm"][1]])]
        rx1, ry1 = rseg_m[0]
        rx2, ry2 = rseg_m[1]
        r_ang = math.atan2(ry2 - ry1, rx2 - rx1)
        r_len = max(12.0, math.hypot(rx2 - rx1, ry2 - ry1) + 14.0)
        nx_r, ny_r = math.sin(r_ang) * 3.2, -math.cos(r_ang) * 3.2
        if (0.5 * (rx1 + rx2) + nx_r - W * 0.5) ** 2 + (0.5 * (ry1 + ry2) + ny_r - D * 0.5) ** 2 < (0.5 * (rx1 + rx2) - W * 0.5) ** 2 + (0.5 * (ry1 + ry2) - D * 0.5) ** 2:
            nx_r, ny_r = -nx_r, -ny_r
        _fops.primitive_cube_add(size=1.0, location=(0.5 * (rx1 + rx2) + nx_r, 0.5 * (ry1 + ry2) + ny_r, -0.09))
        rd_ob = bpy.context.active_object
        rd_ob.name = "CTX_RuralAccessRoad"
        rd_ob.scale = (r_len, 5.2, 0.12)
        rd_ob.rotation_euler = Euler((0.0, 0.0, r_ang), "XYZ")
        rd_ob.data.materials.append(mats["asphalt"])
        _link_col(rd_ob, col_decor)

        ls_map = {x["id"]: x for x in (spec.get("landscape_elements") or [])}
        gate_xy_m = [v / 1000.0 for v in (estate.get("gate_pos_mm") or [0.0, min_ym * 1000.0])]

        # Perimeter Fence (`LS-FENCE-PERIM_*`) with stone base, architectural dark slats & terracotta-red coping marker
        for idx_e in range(len(poly_m)):
            pa, pb = poly_m[idx_e], poly_m[(idx_e + 1) % len(poly_m)]
            seg_len = math.hypot(pb[0] - pa[0], pb[1] - pa[1])
            ang_e = math.atan2(pb[1] - pa[1], pb[0] - pa[0])
            mx_e, my_e = 0.5 * (pa[0] + pb[0]), 0.5 * (pa[1] + pb[1])
            # Leave clear opening at main gate on road edge
            if idx_e == estate.get("road_edge_index", 0):
                for sub_i, (p_s, p_t) in enumerate(((pa, [gate_xy_m[0] - 2.5 * math.cos(ang_e), gate_xy_m[1] - 2.5 * math.sin(ang_e)]), ([gate_xy_m[0] + 2.5 * math.cos(ang_e), gate_xy_m[1] + 2.5 * math.sin(ang_e)], pb))):
                    sl = math.hypot(p_t[0] - p_s[0], p_t[1] - p_s[1])
                    if sl > 0.8:
                        _fops.primitive_cube_add(size=1.0, location=(0.5 * (p_s[0] + p_t[0]), 0.5 * (p_s[1] + p_t[1]), 0.42))
                        fb = bpy.context.active_object
                        fb.name = f"LS-FENCE-PERIM_Front_{sub_i}"
                        fb.scale = (sl, 0.24, 0.88)
                        fb.rotation_euler = Euler((0.0, 0.0, ang_e), "XYZ")
                        fb.data.materials.append(mats["sidewalk"])
                        _link_col(fb, col_main)
                        _fops.primitive_cube_add(size=1.0, location=(0.5 * (p_s[0] + p_t[0]), 0.5 * (p_s[1] + p_t[1]), 0.90))
                        fc = bpy.context.active_object
                        fc.name = f"LS-FENCE-PERIM_CapFront_{sub_i}"
                        fc.scale = (sl, 0.30, 0.08)
                        fc.rotation_euler = Euler((0.0, 0.0, ang_e), "XYZ")
                        fc.data.materials.append(mats["red_boundary"])
                        _link_col(fc, col_main)
            else:
                _fops.primitive_cube_add(size=1.0, location=(mx_e, my_e, 0.55))
                fb = bpy.context.active_object
                fb.name = f"LS-FENCE-PERIM_Wall_{idx_e}"
                fb.scale = (seg_len, 0.24, 1.15)
                fb.rotation_euler = Euler((0.0, 0.0, ang_e), "XYZ")
                fb.data.materials.append(mats["sidewalk"])
                _link_col(fb, col_main)
                _fops.primitive_cube_add(size=1.0, location=(mx_e, my_e, 1.16))
                fc = bpy.context.active_object
                fc.name = f"LS-FENCE-PERIM_Cap_{idx_e}"
                fc.scale = (seg_len, 0.30, 0.08)
                fc.rotation_euler = Euler((0.0, 0.0, ang_e), "XYZ")
                fc.data.materials.append(mats["red_boundary"])
                _link_col(fc, col_main)

        # Main Resort Entrance Gate (`LS-GATE-MAIN_*`)
        for side_g in (-2.5, 2.5):
            px_g = gate_xy_m[0] + side_g * math.cos(r_ang)
            py_g = gate_xy_m[1] + side_g * math.sin(r_ang)
            add_box(f"LS-GATE-MAIN_Pillar_{side_g}", (px_g - 0.28, py_g - 0.28, 0.0), (px_g + 0.28, py_g + 0.28, 2.55), mats["plinth_white"], col_main)
        _fops.primitive_cube_add(size=1.0, location=(gate_xy_m[0], gate_xy_m[1], 2.55))
        gt_roof = bpy.context.active_object
        gt_roof.name = "LS-GATE-MAIN_Canopy"
        gt_roof.scale = (5.8, 1.2, 0.18)
        gt_roof.rotation_euler = Euler((0.0, 0.0, r_ang), "XYZ")
        gt_roof.data.materials.append(mats["oak_timber"])
        _link_col(gt_roof, col_main)
        _fops.primitive_cube_add(size=1.0, location=(gate_xy_m[0], gate_xy_m[1], 1.15))
        gt_leaf = bpy.context.active_object
        gt_leaf.name = "LS-GATE-MAIN_Leaves"
        gt_leaf.scale = (4.5, 0.08, 2.10)
        gt_leaf.rotation_euler = Euler((0.0, 0.0, r_ang), "XYZ")
        gt_leaf.data.materials.append(mats["honey_oak"])
        _link_col(gt_leaf, col_main)

        # Paved Stone Driveway & Covered Carport (`LS-DRIVEWAY-PARKING_*`)
        drv = ls_map.get("LS-DRIVEWAY-PARKING")
        if drv:
            pkx, pky = drv["pos_mm"][0] / 1000.0, drv["pos_mm"][1] / 1000.0
            add_box("LS-DRIVEWAY-PARKING_Pad", (pkx - 3.0, pky - 3.0, -0.01), (pkx + 3.0, pky + 3.0, 0.04), mats["basalt_stone"], col_main)
            pts_d = [[p[0] / 1000.0, p[1] / 1000.0] for p in (drv.get("path_mm") or [])]
            for id_p in range(len(pts_d) - 1):
                da, db = pts_d[id_p], pts_d[id_p + 1]
                dl = math.hypot(db[0] - da[0], db[1] - da[1])
                dang = math.atan2(db[1] - da[1], db[0] - da[0])
                _fops.primitive_cube_add(size=1.0, location=(0.5 * (da[0] + db[0]), 0.5 * (da[1] + db[1]), 0.01))
                dob = bpy.context.active_object
                dob.name = f"LS-DRIVEWAY-PARKING_Seg_{id_p}"
                dob.scale = (dl + 0.6, 3.6, 0.04)
                dob.rotation_euler = Euler((0.0, 0.0, dang), "XYZ")
                dob.data.materials.append(mats["basalt_stone"])
                _link_col(dob, col_main)

        # Barrier-Free 1:12 Elderly Accessibility Ramp (`LS-RAMP-ELDERLY_*`) with Dual Stainless Handrails & Veranda Landing Bridge
        rmp = ls_map.get("LS-RAMP-ELDERLY")
        if rmp:
            rx_m, ry_m = rmp["pos_mm"][0] / 1000.0, rmp["pos_mm"][1] / 1000.0
            _fops.primitive_cube_add(size=1.0, location=(rx_m, ry_m, 0.06))
            rob = bpy.context.active_object
            rob.name = "LS-RAMP-ELDERLY_Slope"
            rob.scale = (5.4, 1.38, 0.14)
            rob.rotation_euler = Euler((0.0, math.radians(-2.2), 0.0), "XYZ")
            rob.data.materials.append(mats["sidewalk"])
            _link_col(rob, col_main)
            fsb_m = float(spec.get("site", {}).get("setback_front_mm", 0.0)) / 1000.0
            add_box("LS-RAMP-ELDERLY_Landing", (rx_m + 2.65, ry_m - 0.69, 0.0), (rx_m + 4.35, fsb_m + 0.15, 0.16), mats["sidewalk"], col_main)
            for ry_off in (-0.64, 0.64):
                for hz in (0.72, 0.92):
                    add_box(f"LS-RAMP-ELDERLY_Rail_{ry_off}_{hz}", (rx_m - 2.65, ry_m + ry_off - 0.02, hz - 0.02), (rx_m + 2.65, ry_m + ry_off + 0.02, hz + 0.02), mats["stainless"], col_main)
                for px_i in (-2.5, -0.8, 0.9, 2.5):
                    add_cyl(f"LS-RAMP-ELDERLY_Post_{ry_off}_{px_i}", 0.02, 0.94, (rx_m + px_i, ry_m + ry_off, 0.47), mats["stainless"], col_main, vertices=10)

        # Ecological Koi Pond & Timber Viewing Deck (`LS-KOI-POND_*`)
        koi = ls_map.get("LS-KOI-POND")
        if koi:
            kx_m, ky_m = koi["pos_mm"][0] / 1000.0, koi["pos_mm"][1] / 1000.0
            kw_m, kd_m = koi["size_mm"][0] / 1000.0, koi["size_mm"][1] / 1000.0
            add_box("LS-KOI-POND_Rim", (kx_m - kw_m * 0.5 - 0.25, ky_m - kd_m * 0.5 - 0.25, -0.02), (kx_m + kw_m * 0.5 + 0.25, ky_m + kd_m * 0.5 + 0.25, 0.16), mats["basalt_stone"], col_main)
            add_box("LS-KOI-POND_Water", (kx_m - kw_m * 0.48, ky_m - kd_m * 0.48, 0.02), (kx_m + kw_m * 0.48, ky_m + kd_m * 0.48, 0.13), mats["koi_water"], col_main)
            add_box("LS-KOI-POND_Deck", (kx_m - kw_m * 0.5 - 1.65, ky_m - kd_m * 0.48, 0.02), (kx_m - kw_m * 0.46, ky_m + kd_m * 0.48, 0.19), mats["honey_oak"], col_main)
            for bi in range(10):
                ang_b = bi * (2.0 * math.pi / 10.0)
                bx_p = kx_m + math.cos(ang_b) * (kw_m * 0.49)
                by_p = ky_m + math.sin(ang_b) * (kd_m * 0.49)
                _fops.primitive_ico_sphere_add(subdivisions=2, radius=0.32 + 0.08 * (bi % 3), location=(bx_p, by_p, 0.14))
                rk = bpy.context.active_object
                rk.name = f"LS-KOI-POND_Boulder_{bi}"
                rk.scale = (1.2, 0.9, 0.65)
                rk.data.materials.append(mats["basalt_stone"])
                _link_col(rk, col_main)

        # Garden Tea & Meditation Pavilion (`LS-TEA-PAVILION_*`)
        pav = ls_map.get("LS-TEA-PAVILION")
        if pav:
            vx_m, vy_m = pav["pos_mm"][0] / 1000.0, pav["pos_mm"][1] / 1000.0
            add_box("LS-TEA-PAVILION_Deck", (vx_m - 2.1, vy_m - 2.1, -0.01), (vx_m + 2.1, vy_m + 2.1, 0.18), mats["oak_timber"], col_main)
            for cx_p in (-1.75, 1.75):
                for cy_p in (-1.75, 1.75):
                    add_box(f"LS-TEA-PAVILION_Col_{cx_p}_{cy_p}", (vx_m + cx_p - 0.10, vy_m + cy_p - 0.10, 0.18), (vx_m + cx_p + 0.10, vy_m + cy_p + 0.10, 2.55), mats["dark_timber"], col_main)
            _add_pitched_roof("LS-TEA-PAVILION_Roof", vx_m - 2.45, vy_m - 2.45, vx_m + 2.45, vy_m + 2.45, 2.55, 3.55, mats["roof_tile"], col_main)
            add_box("LS-TEA-PAVILION_TeaTable", (vx_m - 0.75, vy_m - 0.45, 0.18), (vx_m + 0.75, vy_m + 0.45, 0.62), mats["honey_oak"], col_main)

        # 1.5m Non-Slip Elderly Walking Loop + Benches (`LS-WALK-PATH_*`) & Bollards (`LS-GARDEN-LIGHTS_*`)
        wlk = ls_map.get("LS-WALK-PATH")
        if wlk and wlk.get("loop_mm"):
            lp_m = [[p[0] / 1000.0, p[1] / 1000.0] for p in wlk["loop_mm"]]
            for iw in range(len(lp_m)):
                wa, wb = lp_m[iw], lp_m[(iw + 1) % len(lp_m)]
                wl = math.hypot(wb[0] - wa[0], wb[1] - wa[1])
                wang = math.atan2(wb[1] - wa[1], wb[0] - wa[0])
                _fops.primitive_cube_add(size=1.0, location=(0.5 * (wa[0] + wb[0]), 0.5 * (wa[1] + wb[1]), 0.015))
                wob = bpy.context.active_object
                wob.name = f"LS-WALK-PATH_Seg_{iw}"
                wob.scale = (wl + 0.4, 1.50, 0.04)
                wob.rotation_euler = Euler((0.0, 0.0, wang), "XYZ")
                wob.data.materials.append(mats["sidewalk"])
                _link_col(wob, col_main)
                if iw % 2 == 0:
                    bx_m = 0.5 * (wa[0] + wb[0]) + math.sin(wang) * 1.15
                    by_m = 0.5 * (wa[1] + wb[1]) - math.cos(wang) * 1.15
                    add_box(f"LS-WALK-PATH_Bench_{iw}", (bx_m - 0.70, by_m - 0.28, 0.02), (bx_m + 0.70, by_m + 0.28, 0.46), mats["honey_oak"], col_main)

        glights = ls_map.get("LS-GARDEN-LIGHTS")
        if glights and glights.get("points_mm"):
            for ig, gpt in enumerate(glights["points_mm"]):
                gx_l, gy_l = gpt[0] / 1000.0, gpt[1] / 1000.0
                add_cyl(f"LS-GARDEN-LIGHTS_Post_{ig}", 0.07, 0.58, (gx_l, gy_l, 0.29), mats["alu_charcoal"], col_main, vertices=12)
                add_cyl(f"LS-GARDEN-LIGHTS_Glow_{ig}", 0.075, 0.10, (gx_l, gy_l, 0.62), mats["cove_led"], col_main, vertices=12)

        # Orchard & Shade Trees (`LS-TREES-ORCHARD_*`) + Raised Senior Herb Beds (+0.65m)
        trees = ls_map.get("LS-TREES-ORCHARD")
        if trees and trees.get("trees_mm"):
            leaf_palette = [mats["foliage_deep"], mats["foliage_mid"], mats["foliage_bright"]]
            for it, (tx_m, ty_m, th_mm) in enumerate(trees["trees_mm"]):
                tx, ty, tr = tx_m / 1000.0, ty_m / 1000.0, max(1.3, (th_mm / 1000.0) * 0.46)
                trunk_h = tr * 1.35
                add_cyl(f"LS-TREES-ORCHARD_Trunk_{it}", 0.14, trunk_h, (tx, ty, trunk_h * 0.5), mats["dark_timber"], col_main, vertices=10)
                for cl_i, (ox_c, oy_c, oz_c, sc_c) in enumerate(((0.0, 0.0, trunk_h + tr * 0.55, 1.0), (tr * 0.42, -tr * 0.25, trunk_h + tr * 0.30, 0.72), (-tr * 0.38, tr * 0.32, trunk_h + tr * 0.35, 0.76))):
                    _fops.primitive_ico_sphere_add(subdivisions=2, radius=tr * sc_c, location=(tx + ox_c, ty + oy_c, oz_c))
                    can = bpy.context.active_object
                    _fops.shade_smooth()
                    can.name = f"LS-TREES-ORCHARD_Canopy_{it}_{cl_i}"
                    can.scale = (1.05, 1.05, 0.78)
                    can.data.materials.append(leaf_palette[(it + cl_i) % 3])
                    _link_col(can, col_main)
        for hb_i in range(3):
            hx0 = W * 0.18 + hb_i * 3.2
            hy0 = D + 2.6
            if hx0 + 2.2 < max_xm - 2.0 and hy0 + 1.1 < max_ym - 2.0:
                add_box(f"LS-TREES-ORCHARD_RaisedHerbBed_{hb_i}", (hx0, hy0, 0.0), (hx0 + 2.2, hy0 + 0.95, 0.65), mats["oak_timber"], col_main)
                _add_planter_hedge(f"LS-TREES-ORCHARD_HerbFoliage_{hb_i}", hx0, hx0 + 2.2, hy0 + 0.25, 0.68, mats, col_main)
    else:
        standalone_mode = bool(
            spec.get("standalone_showcase")
            or ((spec.get("context") or {}).get("mode") == "standalone")
            or os.environ.get("CADFABRIC_STANDALONE_SHOWCASE") in ("1", "true", "yes")
        )
        add_box("CTX_ShopPlinth", (0.0, -0.12, 0.0), (W, 0.30, 0.12), mats["plinth_white"], col_main)
        if not standalone_mode:
            # 0. Urban Street, Stone Paver Sidewalk, White Plinth Step & Out-of-Camera Reflection Trees!
            ext_side = 12.0 if (spec.get("facade_profile") == "unitized_curtain_wall" or spec.get("typology_id") == "high_rise_tower") else 9.0
            # Street context reaches past every camera frustum (no "model on a table" edge); extent is data.
            ext_side = max(ext_side, float(((srules.get("context") or {}).get("ground_extent_m")) or 0.0))
            add_box("CTX_Sidewalk", (-ext_side, -6.5 if ext_side > 10 else -2.65, -0.14), (W + ext_side, 0.25, 0.0), mats["sidewalk"], col_decor)
            paver_grooves = [
                ((sx_i * 0.80 - 0.008, -6.5 if ext_side > 10 else -2.65, -0.002), (sx_i * 0.80 + 0.008, 0.0, 0.002))
                for sx_i in range(-14, 30) if -ext_side <= sx_i * 0.80 <= W + ext_side
            ]
            _add_boxes_batched("CTX_PaverGrooves", paver_grooves, mats["sidewalk_joint"], col_decor)
            add_box("CTX_Curb", (-ext_side, -6.65 if ext_side > 10 else -2.80, -0.22), (W + ext_side, -6.5 if ext_side > 10 else -2.65, 0.01), mats["plinth_white"], col_decor)
            _road_far = float(((srules.get("context") or {}).get("road_far_m")) or 24.0)
            add_box("CTX_Asphalt", (-max(16.0, ext_side), -_road_far, -0.24), (W + max(16.0, ext_side), -6.65 if ext_side > 10 else -2.80, -0.12), mats["asphalt"], col_decor)
            _rm = (srules.get("context") or {}).get("road_markings") or {}
            if _rm.get("enabled"):
                _dashes = lane_dash_boxes(-max(16.0, ext_side), W + max(16.0, ext_side), -6.65 if ext_side > 10 else -2.80, -0.12, _rm)
                if _dashes:
                    _add_boxes_batched("CTX_LaneMarkings", _dashes, make_mat("RoadMarkingPaint", _rm.get("hex") or "#ECECE6", roughness=0.6), col_decor)
            add_box("CTX_GroundRear", (-ext_side, 0.0, -0.20), (W + ext_side, D + 8.0, -0.02), mats["sidewalk"], col_decor)

            ctx_r = srules.get("context") or {}
            if (ctx_r.get("reflection_trees") or {}).get("enabled"):
                # Legacy: invisible-to-camera spheres for green glass reflections (off by default: they show in glass).
                for tx_tree, ty_tree, tz_tree, tr_rad in [(-3.2, -9.5, 4.2, 2.2), (3.8, -10.5, 5.4, 2.5), (7.8, -8.8, 4.8, 2.1)]:
                    _fops.primitive_ico_sphere_add(subdivisions=3, radius=tr_rad, location=(tx_tree, ty_tree, tz_tree))
                    tr_obj = bpy.context.active_object
                    _fops.shade_smooth()
                    tr_obj.name = f"ReflStreetTree_{tx_tree}"
                    tr_obj.data.materials.append(mats["foliage_bright"])
                    tr_obj.visible_camera = False
                    tr_obj.visible_shadow = False
                    _link_col(tr_obj, col_decor)
            adj = ctx_r.get("adjacent_buildings") or {}
            aw = adj.get("apply_when") or {}
            if adj.get("enabled") and spec.get("typology_id") not in (aw.get("typology_not_in") or []):
                tot_h = max([st["elevation_mm"] + st["height_mm"] for st in (spec.get("storeys") or [])] or [9000]) / 1000.0
                hr = adj.get("height_ratio") or [1.0, 1.0]
                gap, aw_m = float(adj.get("gap_m") or 0.0), float(adj.get("width_m") or 6.0)
                y0a = float(adj.get("front_offset_m") or 0.0)
                ad = max(4.0, D * float(adj.get("depth_ratio") or 0.9))
                adj_mat = make_mat("ContextAdjacentFacade", adj.get("albedo_hex") or "#D9D4CB", roughness=float(adj.get("roughness") or 0.85))
                skip_k = aw.get("skip_sides_with") or []
                site_d = spec.get("site") or {}
                # A row of simple street-front blocks per side: widths/heights cycle through the data lists.
                widths = adj.get("widths_m") or [aw_m]
                hl = adj.get("height_ratios_left") or [hr[0]]
                hrr = adj.get("height_ratios_right") or [hr[-1]]
                n_side = int(adj.get("count_per_side") or 1)
                win_mat = make_mat("ContextWindowDark", adj.get("window_hex") or "#3A3F45", roughness=0.25) if adj.get("window_bands") else None
                kit = adj.get("townhouse_kit") or {}
                if kit.get("enabled"):
                    ctx_glass = make_arch_glass_mat("ContextGlazingDark", tint_hex=kit.get("glass_hex") or "#89A3B5", ior=1.52, roughness=0.03, refl_boost=0.22)
                    kit_mats = {
                        "body": adj_mat,
                        "band": make_mat("ContextSlabBand", kit.get("band_hex") or adj.get("albedo_hex") or "#F2F0EA", roughness=0.7),
                        "glass": ctx_glass,
                        "frame": make_mat("ContextAluFrame", kit.get("frame_hex") or "#24272B", roughness=0.35, metallic=0.65),
                        "interior": make_mat("ContextInteriorShade", kit.get("interior_hex") or "#4B443C", roughness=0.85),
                        "rail": make_mat("ContextRail", kit.get("rail_hex") or "#E8E8E4", roughness=0.32, metallic=0.45),
                        "light": make_mat("ContextDownlight", kit.get("downlight_hex") or "#FFE7C2", roughness=0.5, emission_strength=float(kit.get("downlight_emission", 6.0))),
                    }
                for side, hlist, sgn in (("L", hl, -1), ("R", hrr, 1)):
                    if (side == "L" and skip_k and float(site_d.get(skip_k[0]) or 0) > 0) or \
                            (side == "R" and len(skip_k) > 1 and float(site_d.get(skip_k[1]) or 0) > 0):
                        continue
                    edge = -gap if side == "L" else W + gap
                    for k in range(n_side):
                        bw = float(widths[k % len(widths)])
                        bh = tot_h * float(hlist[k % len(hlist)])
                        x0b, x1b = (edge - bw, edge) if side == "L" else (edge, edge + bw)
                        if kit.get("enabled"):
                            for tag, bmin, bmax, mk in townhouse_kit_boxes(x0b, x1b, y0a, ad, bh, kit):
                                add_box(f"CTX_AdjacentBuilding_{side}{k}_{tag}", bmin, bmax, kit_mats[mk], col_decor)
                            edge = x0b if side == "L" else x1b
                            continue
                        add_box(f"CTX_AdjacentBuilding_{side}{k}", (x0b, y0a, 0.0), (x1b, y0a + ad, bh), adj_mat, col_decor)
                        if win_mat is not None:
                            # dark window bands per storey (3.4 m) so blocks read as buildings, not plain massing
                            zf = 3.4
                            while zf + 1.6 < bh:
                                add_box(f"CTX_AdjacentWin_{side}{k}_{zf:.1f}", (x0b + 0.35, y0a - 0.03, zf), (x1b - 0.35, y0a, zf + 1.5), win_mat, col_decor)
                                zf += 3.4
                        edge = x0b if side == "L" else x1b

    # 1. Slabs & Floors (with exact N-void 2D subtraction for stairwell, glass home-lift & atrium openings!)
    try:
        from .stair_studio import split_rect_around_voids
    except ImportError:
        from stair_studio import split_rect_around_voids
    for sl in spec.get("slabs") or []:
        st = storeys[sl["storey_id"]]
        z_top = st["elevation_mm"] / 1000.0
        t_m = sl.get("thickness_mm", 120) / 1000.0
        fmat = mats["floor_tile"] if sl["storey_id"] != "ROOF" else mats["stucco_cream"]
        voids = sl.get("void_rects_mm") or []
        if not voids:
            x, y, sw, sd = [v / 1000.0 for v in sl["rect_mm"]]
            add_box(sl["id"], (x, y, z_top - t_m), (x + sw, y + sd, z_top), fmat, col_main)
        else:
            sub_rects = split_rect_around_voids(sl["rect_mm"], voids, min_strip=45.0)
            for p_idx, (px_mm, py_mm, pw_mm, pd_mm) in enumerate(sub_rects):
                x, y, sw, sd = px_mm / 1000.0, py_mm / 1000.0, pw_mm / 1000.0, pd_mm / 1000.0
                add_box(f"{sl['id']}_part_{p_idx}", (x, y, z_top - t_m), (x + sw, y + sd, z_top), fmat, col_main)

    # 1B. Thin room-zone floor finish pads (+3mm) matching `spec["spaces"]` so interior floor zones align 1:1 with 2D plans
    mat_floor_oak = make_mat("RoomFloorWarmOak", "#D8C3A5", roughness=0.42, coat=0.14)
    mat_floor_kit = make_mat("RoomFloorKitchenStone", "#E2DDD5", roughness=0.32, coat=0.22)
    mat_floor_ter = make_mat("RoomFloorTerraceSlate", "#B8C0C8", roughness=0.68)
    for sp_f in spec.get("spaces") or []:
        st_f = storeys.get(sp_f.get("storey_id"))
        rm_f = sp_f.get("rect_mm")
        if not st_f or st_f.get("is_roof") or not isinstance(rm_f, (list, tuple)) or len(rm_f) < 4:
            continue
        sk = str(sp_f.get("kind") or "").lower()
        sx0, sy0, ssw, ssd = [float(v) / 1000.0 for v in rm_f[:4]]
        if ssw < 0.4 or ssd < 0.4:
            continue
        zf_top = float(st_f.get("elevation_mm") or 0.0) / 1000.0
        if any(tok in sk for tok in ("wc", "bath", "toilet")):
            pad_mat, pad_tag = mats["wc_tile"], "wc_floor"
        elif any(tok in sk for tok in ("bed", "study", "worship")):
            pad_mat, pad_tag = mat_floor_oak, "bed_floor"
        elif "kitchen" in sk:
            pad_mat, pad_tag = mat_floor_kit, "kit_floor"
        elif any(tok in sk for tok in ("balcony", "terrace", "porch", "yard", "court", "garage")):
            pad_mat, pad_tag = mat_floor_ter, "ter_floor"
        else:
            continue
        add_box(f"{sp_f['id']}_{pad_tag}", (sx0 + 0.02, sy0 + 0.02, zf_top + 0.001), (sx0 + ssw - 0.02, sy0 + ssd - 0.02, zf_top + 0.006), pad_mat, col_main)

    # 2. Walls & Openings (with East boundary wall isolated for Dollhouse Cutaway!)
    front_sb_m = spec["site"].get("front_setback_mm", 0) / 1000.0
    occ_storeys = [s for s in (spec.get("storeys") or []) if not s.get("is_roof")]
    roof_st = next((s for s in (spec.get("storeys") or []) if s.get("is_roof")), occ_storeys[-1])
    z_roof_m = roof_st["elevation_mm"] / 1000.0
    z_top_max = (roof_st["elevation_mm"] + roof_st["height_mm"]) / 1000.0
    roof_style = str(pal.get("roof_style") or "flat_parapet")
    crown_side = str(pal.get("crown_side") or "full")
    is_tower_cw = (
        spec.get("facade_profile") == "unitized_curtain_wall"
        or spec.get("typology_id") == "high_rise_tower"
        or (spec.get("building_type") == "office" and len(occ_storeys) >= 6)
    )

    openings_by_wall = {}
    for op in spec.get("openings") or []:
        openings_by_wall.setdefault(op["host_wall_id"], []).append(op)

    for w in spec.get("walls") or []:
        st = storeys[w["storey_id"]]
        z0 = (st["elevation_mm"] + int(w.get("base_offset_mm", 0))) / 1000.0
        wh = (w.get("height_mm") or (st["height_mm"] - 120)) / 1000.0
        x1, y1 = w["start_mm"][0] / 1000.0, w["start_mm"][1] / 1000.0
        x2, y2 = w["end_mm"][0] / 1000.0, w["end_mm"][1] / 1000.0
        t = w.get("thickness_mm", 100) / 1000.0
        is_east_boundary = (abs(x1 - (W - 0.10)) < 0.16 and abs(x2 - (W - 0.10)) < 0.16 and abs(y2 - y1) > 2.0)
        target_col = col_east_wall if is_east_boundary else col_main
        w_mat = mats["basalt_stone"] if (is_tower_cw and w.get("is_exterior") and w.get("storey_id") != "F1") else (mats["podium_granite"] if is_tower_cw else mats["stucco_cream"])

        L = math.hypot(x2 - x1, y2 - y1)
        yaw = math.atan2(y2 - y1, x2 - x1)
        ux, uy = math.cos(yaw), math.sin(yaw)
        nx, ny = -uy * (t * 0.5), ux * (t * 0.5)

        ops = sorted(openings_by_wall.get(w["id"], []), key=lambda o: o["offset_mm"])
        if not ops:
            add_box(w["id"], (min(x1, x2) - abs(nx), min(y1, y2) - abs(ny), z0),
                    (max(x1, x2) + abs(nx), max(y1, y2) + abs(ny), z0 + wh), w_mat, target_col)
        else:
            cursor = 0.0
            for idx_o, op in enumerate(ops):
                off = op["offset_mm"] / 1000.0
                ow = op["width_mm"] / 1000.0
                oh = op["height_mm"] / 1000.0
                sill = int(op.get("sill_height_mm", 0)) / 1000.0
                if off > cursor + 0.02:
                    pxa, pya = x1 + ux * cursor, y1 + uy * cursor
                    pxb, pyb = x1 + ux * off, y1 + uy * off
                    add_box(f"{w['id']}_seg{idx_o}", (min(pxa, pxb) - abs(nx), min(pya, pyb) - abs(ny), z0),
                            (max(pxa, pxb) + abs(nx), max(pya, pyb) + abs(ny), z0 + wh), w_mat, target_col)
                px1, py1 = x1 + ux * off, y1 + uy * off
                px2, py2 = x1 + ux * (off + ow), y1 + uy * (off + ow)
                if sill > 0.02:
                    add_box(f"{w['id']}_sill{idx_o}", (min(px1, px2) - abs(nx), min(py1, py2) - abs(ny), z0),
                            (max(px1, px2) + abs(nx), max(py1, py2) + abs(ny), z0 + sill), w_mat, target_col)
                if z0 + wh > z0 + sill + oh + 0.02:
                    add_box(f"{w['id']}_lintel{idx_o}", (min(px1, px2) - abs(nx), min(py1, py2) - abs(ny), z0 + sill + oh),
                            (max(px1, px2) + abs(nx), max(py1, py2) + abs(ny), z0 + wh), w_mat, target_col)

                gx0, gx1 = min(px1, px2), max(px1, px2)
                gy0, gy1 = min(py1, py2), max(py1, py2)
                oz0, oz1 = max(0.12 if w["storey_id"] == "F1" else z0, z0 + sill), z0 + sill + oh
                frame_boxes = [
                    ((gx0 - 0.03, gy0 - 0.045, oz1 - 0.055), (gx1 + 0.03, gy1 + 0.045, oz1)),
                    ((gx0 - 0.03, gy0 - 0.045, oz0), (gx1 + 0.03, gy1 + 0.045, oz0 + 0.045)),
                ]
                # pane count resolved on the host from the catalog SKU / bays / glazing_max_pane_width_mm (glazing.py)
                n_bays = int((spec.get("_glazing_bays") or {}).get(op["id"]) or op.get("bays") or max(1, math.ceil(ow / 1.5 - 1e-6)))
                for bi in range(n_bays + 1):
                    mx = gx0 + (gx1 - gx0) * (bi / max(1, n_bays))
                    my = gy0 + (gy1 - gy0) * (bi / max(1, n_bays))
                    mw = 0.034 if bi in (0, n_bays) else 0.026
                    frame_boxes.append(((mx - mw, my - 0.045, oz0), (mx + mw, my + 0.045, oz1)))
                _add_boxes_batched(f"{op['id']}_Frame", frame_boxes, mats["alu_charcoal"], target_col)
                if op.get("arch_top"):
                    arch_r = min(0.55, (gx1 - gx0) * 0.22)
                    arch_boxes = []
                    for ai in range(9):
                        a0 = math.pi * ai / 9.0
                        a1 = math.pi * (ai + 1) / 9.0
                        axm = (gx0 + gx1) * 0.5 + ((gx1 - gx0) * 0.46) * math.cos((a0 + a1) * 0.5)
                        azm = oz1 - arch_r + arch_r * math.sin((a0 + a1) * 0.5)
                        arch_boxes.append(((axm - 0.07, gy0 - 0.05, azm - 0.03), (axm + 0.07, gy1 + 0.05, azm + 0.03)))
                    _add_boxes_batched(f"{op['id']}_Arch", arch_boxes, mats["plinth_white"], target_col)
                g_mat = _glass_for_storey(srules, w["storey_id"], glass_mats, mats["clear_glass"] if w["storey_id"] == "F1" else mats["dark_window_glass"])
                op_sku_u = str(op.get("sku") or "").upper()
                is_int_solid_door = (
                    str(op.get("kind") or "").lower() == "door"
                    and not bool(w.get("is_exterior"))
                    and not any(tok in op_sku_u for tok in ("GLASS", "SHOP", "SLIDE", "ALUM", "BALC", "LOGGIA"))
                )
                if is_int_solid_door:
                    # Solid oak interior door leaf pivoted 38° matching exact 2D `hinge_side` & `swing_dir`
                    hs_d = str(op.get("hinge_side") or "start").lower()
                    sw_d = str(op.get("swing_dir") or "in_pos")
                    hx_d = (px2 if hs_d == "end" else px1)
                    hy_d = (py2 if hs_d == "end" else py1)
                    t_dx, t_dy = (-ux, -uy) if hs_d == "end" else (ux, uy)
                    s_eff = sw_d if hs_d != "end" else ("in_neg" if sw_d == "in_pos" else "in_pos")
                    n_dx, n_dy = (-t_dy, t_dx) if s_eff == "in_pos" else (t_dy, -t_dx)
                    ang_open = math.radians(38.0)
                    dx_l = t_dx * math.cos(ang_open) + n_dx * math.sin(ang_open)
                    dy_l = t_dy * math.cos(ang_open) + n_dy * math.sin(ang_open)
                    leaf_len = max(0.45, ow - 0.08)
                    oh_leaf = max(1.85, (oz1 - oz0) - 0.04)
                    ja_x, ja_y = hx_d + t_dx * 0.04, hy_d + t_dy * 0.04
                    lcx, lcy = ja_x + dx_l * (leaf_len * 0.5), ja_y + dy_l * (leaf_len * 0.5)
                    leaf_yaw = math.atan2(dy_l, dx_l)
                    import bmesh as _bm_dl
                    bm_dl = _bm_dl.new()
                    bm_dl.loops.layers.uv.new("UVMap")
                    _bm_dl.ops.create_cube(bm_dl, size=1.0, calc_uvs=True)
                    _bm_dl.ops.scale(bm_dl, vec=(leaf_len, 0.042, oh_leaf), verts=bm_dl.verts)
                    _new_mesh_object(f"IntDoorLeaf_{op['id']}", bm_dl, mats["oak_timber"], target_col, location=(lcx, lcy, oz0 + oh_leaf * 0.5), rotation=(0.0, 0.0, leaf_yaw))
                    hcx = ja_x + dx_l * max(0.25, leaf_len - 0.09)
                    hcy = ja_y + dy_l * max(0.25, leaf_len - 0.09)
                    bm_dh = _bm_dl.new()
                    bm_dh.loops.layers.uv.new("UVMap")
                    _bm_dl.ops.create_cube(bm_dh, size=1.0, calc_uvs=True)
                    _bm_dl.ops.scale(bm_dh, vec=(0.11, 0.095, 0.032), verts=bm_dh.verts)
                    _new_mesh_object(f"IntDoorHandle_{op['id']}", bm_dh, mats["stainless"], target_col, location=(hcx, hcy, oz0 + 1.015), rotation=(0.0, 0.0, leaf_yaw))
                else:
                    add_box(f"{op['id']}_glass", (gx0, gy0 - 0.006, oz0 + 0.04), (gx1, gy1 + 0.006, oz1 - 0.05), g_mat, target_col)
                if op.get("sheer_curtain") and abs(y2 - y1) < 0.05:
                    n_sl = int(op.get("side_louvers") or 0)
                    cur_span = max(0.8, (gx1 - gx0) - (0.11 * n_sl if n_sl > 0 else 0.0))
                    # continuous wave-fold fabric (curtain_wave_rows, data-driven), inside the glass, smooth shaded
                    c_rule = srules.get("sheer_curtain") or {}
                    import bmesh as _bmesh_c          # build_scene_from_spec imports bmesh locally further down
                    c_bm = _bmesh_c.new()
                    uv_l = c_bm.loops.layers.uv.new("UVMap")
                    zc0, zc1 = oz0 + 0.06, oz1 - 0.06
                    for ri, (cx_a, cx_b, pitch) in enumerate(curtain_pleat_runs(gx0 + 0.05, gx0 + cur_span - 0.05, c_rule)):
                        rows = curtain_wave_rows(cx_a, cx_b, pitch, c_rule, seed=ri + len(op["id"]))
                        grid = [[c_bm.verts.new((x, gy0 + 0.10 + dy, zc0 + (zc1 - zc0) * v)) for x, dy in pts] for v, pts in rows]
                        for r0, r1, (v0, _p0), (v1, _p1) in zip(grid, grid[1:], rows, rows[1:]):
                            ncol = len(r0) - 1
                            for k in range(ncol):
                                fc = c_bm.faces.new((r0[k], r0[k + 1], r1[k + 1], r1[k]))
                                fc.smooth = True
                                for lp, uvv in zip(fc.loops, ((k / ncol, v0), ((k + 1) / ncol, v0), ((k + 1) / ncol, v1), (k / ncol, v1))):
                                    lp[uv_l].uv = uvv
                    if len(c_bm.faces):
                        me_c = bpy.data.meshes.new(f"{op['id']}_Pleats")
                        c_bm.to_mesh(me_c)
                        ob_c = bpy.data.objects.new(f"{op['id']}_Pleats", me_c)
                        ob_c.data.materials.append(mats["sheer_curtain"])
                        _link_col(ob_c, col_decor)
                    c_bm.free()
                if int(op.get("side_louvers") or 0) > 0 and abs(y2 - y1) < 0.05:
                    n_sl = int(op["side_louvers"])
                    for si in range(n_sl):
                        sx_s = gx1 - 0.06 - si * 0.105
                        add_box(f"{op['id']}_SideLv_{si}", (sx_s - 0.016, gy0 - 0.06, oz0 + 0.04), (sx_s + 0.016, gy0 + 0.02, oz1 - 0.04), mats["plinth_white"], col_main)
                if w["storey_id"] == "F1" and ow >= 3.2 and op["kind"] == "door":
                    add_box(f"{op['id']}_Escutcheon", (gx0 + 0.055, gy0 - 0.055, oz0 + 0.94), (gx0 + 0.085, gy0 - 0.042, oz0 + 1.12), mats["stainless"], target_col)
                    add_box(f"{op['id']}_Lever", (gx0 + 0.065, gy0 - 0.075, oz0 + 1.04), (gx0 + 0.195, gy0 - 0.052, oz0 + 1.065), mats["stainless"], target_col)
                cursor = off + ow
            if L > cursor + 0.02:
                pxa, pya = x1 + ux * cursor, y1 + uy * cursor
                add_box(f"{w['id']}_tail", (min(pxa, x2) - abs(nx), min(pya, y2) - abs(ny), z0),
                        (max(pxa, x2) + abs(nx), max(pya, y2) + abs(ny), z0 + wh), w_mat, target_col)

    # 3. 100% Spec-Driven Facade Frame, Compositional Facade Elements & Railings!

    if is_tower_cw:
        _build_unitized_curtain_wall_tower(
            spec, W, D, front_sb_m, rear_sb, occ_storeys, z_roof_m, mats, col_main, col_east_wall, col_decor
        )
    else:
        pil_w = min(0.38, max(0.24, W * 0.072))
        h_left_pil = (z_roof_m + 0.22) if (roof_style == "asymmetric_parapet" and crown_side == "right") else z_top_max
        h_right_pil = (z_roof_m + 0.22) if (roof_style == "asymmetric_parapet" and crown_side == "left") else z_top_max
        add_box("FAC_Pilaster_Left", (0.0, front_sb_m - 0.06, 0.0), (pil_w, front_sb_m + 0.25, h_left_pil), mats["stucco_cream"], col_main)
        add_box("FAC_Pilaster_Right", (W - pil_w, front_sb_m - 0.06, 0.0), (W, front_sb_m + 0.25, h_right_pil), mats["stucco_cream"], col_east_wall)

        for st_i in occ_storeys[1:]:
            zb = st_i["elevation_mm"] / 1000.0
            add_box(f"FAC_Spandrel_{st_i['id']}", (0.0, front_sb_m - 0.052, zb - 0.28), (W, front_sb_m + 0.24, zb + 0.12), mats["stucco_cream"], col_main)

        if roof_style == "asymmetric_parapet":
            if crown_side == "right":
                add_box("FAC_Crown_Asym", (W * 0.48, front_sb_m - 0.06, z_roof_m + 0.16), (W, front_sb_m + 0.28, z_top_max), mats["stucco_cream"], col_main)
            else:
                add_box("FAC_Crown_Asym", (0.0, front_sb_m - 0.06, z_roof_m + 0.16), (W * 0.52, front_sb_m + 0.28, z_top_max), mats["stucco_cream"], col_main)
        elif roof_style == "flat_parapet":
            add_box("FAC_Crown_Full", (0.0, front_sb_m - 0.06, z_roof_m + 0.12), (W, front_sb_m + 0.28, z_top_max), mats["stucco_cream"], col_main)
        elif roof_style in ("pitched_tile", "hip_japanese", "gable_thai") and not any(fe.get("kind") == "pitched_roof" for fe in (spec.get("facade_elements") or [])):
            bpoly = (spec.get("site") or {}).get("buildable_polygon_mm") or []
            if len(bpoly) >= 3:
                bx0_r = min(float(p[0]) for p in bpoly) / 1000.0
                bx1_r = max(float(p[0]) for p in bpoly) / 1000.0
                by0_r = min(float(p[1]) for p in bpoly) / 1000.0
                by1_r = max(float(p[1]) for p in bpoly) / 1000.0
            else:
                bx0_r, bx1_r = 0.0, W
                by0_r, by1_r = front_sb_m, max(front_sb_m + 2.0, D - rear_sb)
            slope_k = 0.28 if "thai" in roof_style else 0.22
            ridge_h = min(2.8, max(1.3, (bx1_r - bx0_r) * slope_k))
            _add_pitched_roof("ROOF_AUTO_PITCHED", bx0_r - 0.45, by0_r - 0.45, bx1_r + 0.45, by1_r + 0.45, z_roof_m, z_roof_m + ridge_h, mats["roof_tile"], col_main)
            add_box("ROOF_AUTO_FASCIA_F", (bx0_r - 0.47, by0_r - 0.47, z_roof_m - 0.14), (bx1_r + 0.47, by0_r - 0.35, z_roof_m + 0.04), mats["alu_charcoal"], col_main)
            add_box("ROOF_AUTO_FASCIA_B", (bx0_r - 0.47, by1_r + 0.35, z_roof_m - 0.14), (bx1_r + 0.47, by1_r + 0.47, z_roof_m + 0.04), mats["alu_charcoal"], col_main)
            add_box("ROOF_AUTO_FASCIA_L", (bx0_r - 0.47, by0_r - 0.47, z_roof_m - 0.14), (bx0_r - 0.35, by1_r + 0.47, z_roof_m + 0.04), mats["alu_charcoal"], col_main)
            add_box("ROOF_AUTO_FASCIA_R", (bx1_r + 0.35, by0_r - 0.47, z_roof_m - 0.14), (bx1_r + 0.47, by1_r + 0.47, z_roof_m + 0.04), mats["alu_charcoal"], col_main)

    # Render every declarative `facade_elements` item from `spec`
    for fe in spec.get("facade_elements") or []:
        fkind = str(fe.get("kind") or "")
        fx0, fy0, fz0 = [v / 1000.0 for v in fe["bbox_min_mm"]]
        fx1, fy1, fz1 = [v / 1000.0 for v in fe["bbox_max_mm"]]
        fid = fe["id"]

        if fkind in ("signage_planter", "signage_box"):
            add_box(f"{fid}_Core", (fx0 + 0.04, fy0 + 0.025, fz0 + 0.04), (fx1 - 0.04, fy1, fz1 - 0.04), mats["dark_timber"], col_main)
            in_x0, in_x1 = fx0 + 0.11, fx1 - 0.11
            n_planks = max(12, int(round((in_x1 - in_x0) / 0.16)))
            plank_pitch = (in_x1 - in_x0) / n_planks
            for pi in range(n_planks):
                pxa = in_x0 + pi * plank_pitch + 0.004
                pxb = in_x0 + (pi + 1) * plank_pitch - 0.004
                add_box(f"{fid}_Plank_{pi}", (pxa, fy0 + 0.012, fz0 + 0.08), (pxb, fy0 + 0.032, fz1 - 0.08), mats["honey_oak"], col_main)
            add_box(f"{fid}_Top", (fx0, fy0 - 0.015, fz1 - 0.085), (fx1, fy1, fz1), mats["honey_oak"], col_main)
            add_box(f"{fid}_Bot", (fx0, fy0 - 0.015, fz0), (fx1, fy1, fz0 + 0.085), mats["honey_oak"], col_main)
            add_box(f"{fid}_L", (fx0, fy0 - 0.015, fz0), (fx0 + 0.11, fy1, fz1), mats["honey_oak"], col_main)
            add_box(f"{fid}_R", (fx1 - 0.11, fy0 - 0.015, fz0), (fx1, fy1, fz1), mats["honey_oak"], col_main)
            aw = dict(srules.get("sign_awning") or {})
            if aw.get("enabled"):
                aw_boxes, aw_dark = sign_awning_boxes(fx0, fx1, fy0, fz0, aw)
                _add_boxes_batched(f"{fid}_Awning_Slats", aw_boxes, mats["honey_oak"], col_main)
                _add_boxes_batched(f"{fid}_Awning_Frame", aw_dark, mats["oak_timber"], col_main)
            elif fe.get("dentils", True):
                n_den = max(16, int(round((fx1 - fx0) / 0.11)))
                for di in range(n_den):
                    dx = fx0 + 0.10 + di * ((fx1 - fx0 - 0.20) / max(1, n_den - 1))
                    add_box(f"{fid}_Dentil_{di}", (dx - 0.012, fy0 + 0.05, fz0 - 0.10), (dx + 0.012, fy1, fz0), mats["oak_timber"], col_main)
                for bi in range(5):
                    bx = fx0 + 0.22 + bi * ((fx1 - fx0 - 0.44) / 4.0)
                    add_box(f"{fid}_Corbel_{bi}", (bx - 0.045, fy0 + 0.02, fz0 - 0.16), (bx + 0.045, fy1 + 0.06, fz0), mats["honey_oak"], col_main)
            sb_txt = str(fe.get("text") or spec.get("signboard_text") or "").strip()
            if sb_txt:
                bpy.ops.object.text_add(location=((fx0 + fx1) * 0.5, fy0 - 0.022, (fz0 + fz1) * 0.5 - 0.04), rotation=(math.radians(90.0), 0.0, 0.0))
                txt_obj = bpy.context.active_object
                txt_obj.name = f"{fid}_TEXT_3D"
                txt_obj.data.body = sb_txt
                txt_obj.data.align_x = "CENTER"
                txt_obj.data.align_y = "CENTER"
                txt_obj.data.space_character = 1.03
                txt_obj.data.extrude = 0.032
                txt_obj.data.bevel_depth = 0.003
                ttf_bold = "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf"
                if os.path.isfile(ttf_bold):
                    txt_obj.data.font = bpy.data.fonts.load(ttf_bold)
                # fit the MEASURED text block to the board (data: scene_build_rules.signage), not a per-char guess
                sg = srules.get("signage") or {}
                txt_obj.data.size = 1.0
                bpy.context.view_layer.update()
                tw, th = max(1e-3, txt_obj.dimensions.x), max(1e-3, txt_obj.dimensions.y)
                fit_w = float(sg.get("text_width_ratio", 0.78)) * (fx1 - fx0) / tw
                fit_h = float(sg.get("text_max_height_ratio", 0.42)) * (fz1 - fz0) / th
                txt_obj.data.size = max(float(sg.get("min_size_m", 0.15)), min(fit_w, fit_h))
                txt_obj.data.materials.append(mats["sign_white_3d"])
                _link_col(txt_obj, col_main)
            if fe.get("has_planter", fkind == "signage_planter"):
                _add_planter_hedge(fid, max(0.0, fx0), min(W, fx1), fy0, fz1, mats, col_decor)

        elif fkind == "planter_hedge" and not is_tower_cw:
            rmp_gap = next((it["pos_mm"][0] / 1000.0 for it in (spec.get("landscape_elements") or []) if it.get("id") == "LS-RAMP-ELDERLY"), None)
            if rmp_gap is not None and fe.get("storey_id") == "F1" and fx0 < rmp_gap + 4.40 and fx1 > rmp_gap + 2.60:
                for seg_i, (sx0_p, sx1_p) in enumerate(((fx0, rmp_gap + 2.60), (rmp_gap + 4.40, fx1))):
                    if sx1_p - sx0_p >= 0.45:
                        add_box(f"{fid}_Box_{seg_i}", (sx0_p, fy0, fz0), (sx1_p, fy1, fz1), mats["plinth_white"], col_main)
                        _add_planter_hedge(f"{fid}_{seg_i}", sx0_p, sx1_p, fy0, fz1, mats, col_decor)
            else:
                add_box(f"{fid}_Box", (fx0, fy0, fz0), (fx1, fy1, fz1), mats["plinth_white"], col_main)
                _add_planter_hedge(fid, fx0, fx1, fy0, fz1, mats, col_decor)

        elif fkind == "wood_soffit" and not is_tower_cw:
            n_sp = max(8, int((fx1 - fx0) / 0.16))
            pw = (fx1 - fx0) / n_sp
            for spi in range(n_sp):
                add_box(f"{fid}_Plank_{spi}", (fx0 + spi * pw + 0.003, fy0, fz0), (fx0 + (spi + 1) * pw - 0.003, fy1, fz1), mats["oak_timber"], col_main)

        elif fkind == "pergola" and not is_tower_cw:
            add_box(f"{fid}_FrontBeam", (fx0, fy0, fz0), (fx1, fy0 + 0.10, fz1), mats["oak_timber"], col_main)
            add_box(f"{fid}_SideBeam", (fx0, fy0, fz0), (fx0 + 0.10, fy1, fz1), mats["oak_timber"], col_main)
            add_box(f"{fid}_MidBeam", (fx0, (fy0 + fy1) * 0.45, fz0 - 0.04), (fx1, (fy0 + fy1) * 0.45 + 0.09, fz1 - 0.04), mats["dark_timber"], col_main)
            n_raf = max(10, int(fe.get("rafters") or round((fx1 - fx0) / 0.095)))
            for ri in range(n_raf):
                rx = fx0 + 0.10 + ri * ((fx1 - fx0 - 0.16) / max(1, n_raf - 1))
                add_box(f"{fid}_Rafter_{ri}", (rx - 0.016, fy0 + 0.02, fz0 + 0.02), (rx + 0.016, fy1, fz1 - 0.01), mats["honey_oak"], col_main)
            st_pg = storeys.get(fe.get("storey_id"))
            if st_pg and (fx1 - fx0) >= 1.4:
                z_ter = st_pg["elevation_mm"] / 1000.0 + 0.18
                _add_terrace_tropical_palms(fx0 + 0.55, front_sb_m + 0.55, z_ter, mats, col_decor, f"{fid}_L")
                _add_terrace_tropical_palms(fx1 - 0.45, front_sb_m + 0.60, z_ter, mats, col_decor, f"{fid}_R")

        elif fkind == "louver_screen":
            n_lv = max(6, int(fe.get("blades") or round((fx1 - fx0) / 0.125)))
            for bi in range(n_lv):
                bx = fx0 + 0.03 + bi * ((fx1 - fx0 - 0.06) / max(1, n_lv - 1))
                add_box(f"{fid}_Blade_{bi}", (bx - 0.022, fy0, fz0), (bx + 0.022, fy1, fz1), mats["honey_oak"], col_main)

        elif fkind == "pitched_roof":
            _add_pitched_roof(fid, fx0, fy0, fx1, fy1, fz0, fz1, mats["roof_tile"], col_main)

        elif fkind == "skylight":
            add_box(fid, (fx0, fy0, fz0), (fx1, fy1, fz1), mats["clear_glass"], col_main)
        elif fkind in ("entry_canopy", "tower_crown"):
            # Handled seamlessly by `_build_unitized_curtain_wall_tower` when `is_tower_cw` is active
            if not is_tower_cw:
                add_box(fid, (fx0, fy0, fz0), (fx1, fy1, fz1), mats["alu_charcoal"], col_main)

    # Render every declarative `railings` item from `spec` (supporting both X-axis and Y-axis balustrades, and leaving barrier-free ramp opening on F1!)
    rmp_rail_x = next((it["pos_mm"][0] / 1000.0 for it in (spec.get("landscape_elements") or []) if it.get("id") == "LS-RAMP-ELDERLY"), None)
    for rl in spec.get("railings") or []:
        st_r = storeys.get(rl["storey_id"])
        if not st_r:
            continue
        sx_r, sy_r = rl["start_mm"][0] / 1000.0, rl["start_mm"][1] / 1000.0
        ex_r, ey_r = rl["end_mm"][0] / 1000.0, rl["end_mm"][1] / 1000.0
        rz0 = st_r["elevation_mm"] / 1000.0 + (0.01 if "-STAIR-" in str(rl.get("id", "")) else 0.10)
        rh = rl.get("height_mm", 1100) / 1000.0
        rstyle = str(rl.get("style") or "tempered_glass")
        along_y = abs(ey_r - sy_r) > abs(ex_r - sx_r)
        if along_y:
            ry0, ry1 = min(sy_r, ey_r), max(sy_r, ey_r)
            rx = 0.5 * (sx_r + ex_r)
            if ry1 - ry0 < 0.25:
                continue
            add_box(f"{rl['id']}_Glass", (rx - 0.009, ry0, rz0), (rx + 0.009, ry1, rz0 + rh), mats["balustrade_glass"], col_main)
            add_box(f"{rl['id']}_Cap", (rx - 0.018, ry0, rz0 + rh - 0.015), (rx + 0.018, ry1, rz0 + rh + 0.015), mats["stainless"], col_main)
            continue

        rx0_full, rx1_full = min(sx_r, ex_r), max(sx_r, ex_r)
        ry = 0.5 * (sy_r + ey_r)
        if rmp_rail_x is not None and rl["storey_id"] == "F1" and rx0_full < rmp_rail_x + 4.40 and rx1_full > rmp_rail_x + 2.60:
            rail_segs = [(s0, s1) for (s0, s1) in ((rx0_full, rmp_rail_x + 2.60), (rmp_rail_x + 4.40, rx1_full)) if s1 - s0 >= 0.45]
        else:
            rail_segs = [(rx0_full, rx1_full)]
        for seg_idx, (rx0, rx1) in enumerate(rail_segs):
            rsuf = f"_{seg_idx}" if len(rail_segs) > 1 else ""
            if rstyle == "iron_baluster":
                add_box(f"{rl['id']}{rsuf}_Top", (rx0, ry - 0.025, rz0 + rh - 0.045), (rx1, ry + 0.025, rz0 + rh), mats["alu_charcoal"], col_main)
                add_box(f"{rl['id']}{rsuf}_Bot", (rx0, ry - 0.02, rz0), (rx1, ry + 0.02, rz0 + 0.035), mats["alu_charcoal"], col_main)
                n_bars = max(4, int(round((rx1 - rx0) / 0.12)))
                for bi in range(n_bars):
                    bx = rx0 + 0.04 + bi * ((rx1 - rx0 - 0.08) / max(1, n_bars - 1))
                    add_box(f"{rl['id']}{rsuf}_Bar_{bi}", (bx - 0.008, ry - 0.008, rz0 + 0.035), (bx + 0.008, ry + 0.008, rz0 + rh - 0.045), mats["alu_charcoal"], col_main)
            elif rstyle == "solid_parapet":
                add_box(f"{rl['id']}{rsuf}_Wall", (rx0, ry - 0.08, rz0), (rx1, ry + 0.08, rz0 + rh), mats["stucco_cream"], col_main)
            else:
                add_box(f"{rl['id']}{rsuf}_Glass", (rx0, ry - 0.009, rz0), (rx1, ry + 0.009, rz0 + rh), mats["balustrade_glass"], col_main)
                add_box(f"{rl['id']}{rsuf}_Cap", (rx0, ry - 0.018, rz0 + rh - 0.015), (rx1, ry + 0.018, rz0 + rh + 0.015), mats["stainless"], col_main)
                n_div = max(1, int(round((rx1 - rx0) / 1.45)) - 1)
                for di in range(1, n_div + 1):
                    dx = rx0 + (rx1 - rx0) * (di / (n_div + 1))
                    add_box(f"{rl['id']}{rsuf}_Div_{di}", (dx - 0.014, ry - 0.015, rz0), (dx + 0.014, ry + 0.015, rz0 + rh), mats["stainless"], col_main)

    imats = blender_interior.build_style_materials(spec, make_mat, make_arch_glass_mat)
    bevel_m = float(((spec.get("interior_studio") or {}).get("corner_bevel_mm") or 22)) / 1000.0

    # 4. Architectural Monolithic Sloped-Waist & Solid-Oak U-Turn Staircases (`spec["stairs"]`)
    for st_it in spec.get("stairs") or []:
        st = storeys[st_it["storey_id"]]
        z_base_mm = float(st["elevation_mm"])
        tot_rise_mm = float(st_it.get("total_rise_mm") or st["height_mm"])
        blender_interior.build_architectural_stair_3d(bpy, spec, st_it, z_base_mm, tot_rise_mm, imats, mats, _link_col, col_main)

    f1_tables = [fx for fx in (spec.get("fixtures") or []) if fx["storey_id"] == "F1" and "DINING-TABLE" in fx["sku"]]
    if len(f1_tables) >= 4:
        for px_box in (W * 0.31, W * 0.69):
            add_box(f"F1_IndoorPlanter_{px_box:.2f}", (px_box - 0.58, front_sb_m + 1.58, 0.12), (px_box + 0.58, front_sb_m + 1.82, 0.78), mats["oak_timber"], col_decor)
            if ((srules.get("indoor_planters") or {}).get("mode") or "pot_only") != "procedural":
                continue  # plant comes from the asset library (ArchViz), never a sphere blob
            for fi in range(6):
                fx_l = px_box - 0.42 + fi * 0.17
                _fops.primitive_ico_sphere_add(subdivisions=2, radius=0.13, location=(fx_l, front_sb_m + 1.70, 0.88))
                plf = bpy.context.active_object
                _fops.shade_smooth()
                plf.scale = (0.95, 0.85, 0.65)
                plf.data.materials.append(mats["foliage_bright" if fi % 2 == 0 else "foliage_mid"])
                _link_col(plf, col_decor)

    if spec.get("interior_elements"):
        blender_interior.build_interior_elements_3d(bpy, Euler, spec, imats, mats, add_box, add_cyl, _link_col, col_main)

    with open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "arch_libraries", "tunables", "keyword_rules.json"), encoding="utf-8") as _kf:
        _bespoke_skus = tuple((json.load(_kf).get("groups") or {}).get("arch.blender_bespoke_skus") or ())
    _spec_ctx_fx = {
        "walls": spec.get("walls") or [],
        "openings": spec.get("openings") or [],
        "spaces": spec.get("spaces") or [],
        "fixtures": spec.get("fixtures") or [],
        "storeys": spec.get("storeys") or [],
    }
    ist_active = bool((spec.get("interior_studio") or {}).get("enabled"))
    for fx in spec.get("fixtures") or []:
        px, py, pz = [v / 1000.0 for v in fx["pos_mm"]]
        sku = str(fx.get("sku") or "")
        if ist_active or any(k in sku for k in _bespoke_skus):
            _seat_b = (spec.get("_seating") or {}).get(sku)
            if blender_interior.build_bespoke_fixture_3d(
                bpy,
                Euler,
                dict(fx, _design_chairs=bool(_seat_b), _spec_ctx=_spec_ctx_fx),
                imats,
                mats,
                add_box,
                add_cyl,
                _link_col,
                col_main,
                bevel_m=bevel_m,
            ):
                if _seat_b:  # bespoke table, design chairs at catalog product size
                    for ci, chm in enumerate(design_chairs_world(fx, _seat_b)):
                        _add_design_chair(f"{fx['id']}_Ch", ci, chm, pz, mats, col_main)
                continue
        if "PENDANT" in sku:
            if is_tower_cw and "RATTAN" in sku:
                continue
            n_l = max(1, int(fx.get("qty") or 1))
            if n_l >= 4 and fx["storey_id"] == "F1":
                n_front = min(4, n_l)
                for li in range(n_front):
                    lx = 0.88 + li * ((W - 1.76) / max(1, n_front - 1))
                    _pf = pend_r.get("front_row_f1") or {}
                    _add_rattan_pendant(f"{fx['id']}_F_{li}", lx, py, pz, mats, col_main, cord_len=float(_pf.get("cord_len_m", 0.32)), energy=float(_pf.get("energy", 75.0)), shape=(srules.get("pendants") or {}).get("shape"))
                if n_l > 4:
                    for dy_l in (py + 2.8, py + 4.8):
                        for dx_l in (W * 0.30, W * 0.70):
                            _pi = pend_r.get("inner_rows") or {}
                            _add_rattan_pendant(f"{fx['id']}_In_{dy_l:.1f}_{dx_l:.1f}", dx_l, dy_l, pz + 0.65, mats, col_decor, cord_len=float(_pi.get("cord_len_m", 0.72)), energy=float(_pi.get("energy", 55.0)), shape=(srules.get("pendants") or {}).get("shape"))
            else:
                _sr = pend_r.get("second_row") or {}
                _sr_on = bool(_sr.get("enabled")) and any(z in str(fx.get("space_id") or "") for z in (_sr.get("space_id_contains") or ["BALCONY"]))
                for li in range(n_l):
                    lx = (0.88 + li * ((W - 1.76) / max(1, n_l - 1))) if n_l > 1 else px
                    _pr = pend_r.get("front_row") or {}
                    _add_rattan_pendant(f"{fx['id']}_{li}", lx, py, pz, mats, col_main, cord_len=float(_pr.get("cord_len_m", 0.32)), energy=float(_pr.get("energy", 80.0)), shape=(srules.get("pendants") or {}).get("shape"))
                    if _sr_on:
                        _add_dome_pendant(f"{fx['id']}_R2_{li}", lx, py + float(_sr.get("offset_y_m", 1.6)), pz, col_decor, _sr)
        elif ((spec.get("_render_profiles") or {}).get(sku) or {}).get("kind") == "shelf_screen":
            # open display: low shelving + full-width glass screen above (sightline into the kitchen stays open)
            rp = spec["_render_profiles"][sku]
            hw_m = float((rp.get("bbox_mm") or [3100])[0]) / 2000.0
            sh, sd, top = float(rp.get("shelf_height_m", 1.15)), float(rp.get("shelf_depth_m", 0.42)), float(rp.get("screen_top_m", 2.7))
            add_box(f"{fx['id']}_Cabinet", (px - hw_m, py - sd / 2, pz), (px + hw_m, py + sd / 2, pz + sh), mats["honey_oak"], col_decor)
            add_box(f"{fx['id']}_Top", (px - hw_m - 0.02, py - sd / 2 - 0.02, pz + sh), (px + hw_m + 0.02, py + sd / 2 + 0.02, pz + sh + 0.04), mats["dark_timber"], col_decor)
            for li, lz in enumerate(rp.get("shelf_levels_m") or []):
                add_box(f"{fx['id']}_Niche_{li}", (px - hw_m + 0.06, py - sd / 2 - 0.005, pz + float(lz)), (px + hw_m - 0.06, py - sd / 2 + 0.02, pz + float(lz) + 0.02), mats["cove_led"], col_decor)
            nv = int(rp.get("vessels_per_level", 5))
            for vi in range(nv):
                vx = px - hw_m + (vi + 0.5) * (2 * hw_m / max(1, nv))
                add_cyl(f"{fx['id']}_Vessel_{vi}", 0.075, 0.24, (vx, py, pz + sh + 0.16), mats["ceramic_white" if vi % 2 == 0 else "cane_natural"], col_decor, vertices=16)
            g_m = _glass_for_storey(srules, fx["storey_id"], glass_mats, mats["clear_glass"])
            add_box(f"{fx['id']}_GlassScreen", (px - hw_m, py - 0.006, pz + sh + 0.04), (px + hw_m, py + 0.006, pz + top), g_m, col_decor)
            ms = max(0.4, float(rp.get("mullion_spacing_m", 0.8)))
            n_m = max(1, int(round(2 * hw_m / ms)))
            for mi in range(n_m + 1):
                mx_ = px - hw_m + mi * (2 * hw_m / n_m)
                add_box(f"{fx['id']}_Mullion_{mi}", (mx_ - 0.018, py - 0.02, pz + sh), (mx_ + 0.018, py + 0.02, pz + top), mats["dark_timber"], col_decor)
            add_box(f"{fx['id']}_Head", (px - hw_m, py - 0.03, pz + top), (px + hw_m, py + 0.03, pz + top + 0.06), mats["dark_timber"], col_decor)
            if rp.get("reception_counter"):
                add_box(f"{fx['id']}_Counter", (px - 1.10, py - 0.95, pz), (px + 1.10, py - 0.45, pz + 1.02), mats["honey_oak"], col_decor)
                add_box(f"{fx['id']}_CounterTop", (px - 1.13, py - 0.98, pz + 1.02), (px + 1.13, py - 0.42, pz + 1.07), mats["plinth_white"], col_decor)
        elif "DISPLAY-HERITAGE" in sku:
            add_box(f"{fx['id']}_Backdrop", (px - 1.55, py - 0.12, pz), (px + 1.55, py + 0.14, pz + 3.25), mats["dark_timber"], col_decor)
            for sh_z in (1.15, 1.75, 2.35):
                add_box(f"{fx['id']}_Shelf_{sh_z}", (px - 1.40, py - 0.34, pz + sh_z), (px + 1.40, py - 0.08, pz + sh_z + 0.04), mats["honey_oak"], col_decor)
                add_box(f"{fx['id']}_LED_{sh_z}", (px - 1.35, py - 0.15, pz + sh_z + 0.45), (px + 1.35, py - 0.10, pz + sh_z + 0.48), mats["cove_led"], col_decor)
                for vi in range(5):
                    vx = px - 1.05 + vi * 0.52
                    add_cyl(f"{fx['id']}_Vessel_{sh_z}_{vi}", 0.07, 0.22, (vx, py - 0.22, pz + sh_z + 0.15), mats["ceramic_white" if vi % 2 == 0 else "cane_natural"], col_decor, vertices=16)
            add_box(f"{fx['id']}_Counter", (px - 1.10, py - 0.95, pz), (px + 1.10, py - 0.45, pz + 1.02), mats["honey_oak"], col_decor)
            add_box(f"{fx['id']}_CounterTop", (px - 1.13, py - 0.98, pz + 1.02), (px + 1.13, py - 0.42, pz + 1.07), mats["plinth_white"], col_decor)
        elif "VIP-ROUND" in sku:
            add_cyl(f"{fx['id']}_Top", 0.90, 0.05, (px, py, pz + 0.74), mats["dark_timber"], col_main, vertices=32)
            add_cyl(f"{fx['id']}_LazySusan", 0.48, 0.025, (px, py, pz + 0.775), mats["plinth_white"], col_main, vertices=28)
            add_cyl(f"{fx['id']}_Pedestal", 0.28, 0.72, (px, py, pz + 0.36), mats["honey_oak"], col_main, vertices=24)
            _seat = (spec.get("_seating") or {}).get(sku)
            if _seat:
                for ci, chm in enumerate(design_chairs_world(fx, _seat)):
                    _add_design_chair(f"{fx['id']}_VipCh", ci, chm, pz, mats, col_main)
            else:
                for ci in range(8):
                    ang = 2.0 * math.pi * ci / 8.0
                    add_cyl(f"{fx['id']}_VipCh_{ci}", 0.21, 0.45, (px + 1.12 * math.cos(ang), py + 1.12 * math.sin(ang), pz + 0.225), mats["cane_natural"], col_main, vertices=16)
        elif "DINING-TABLE" in sku:
            _seat = (spec.get("_seating") or {}).get(sku)
            _add_dining_set_4pax(fx["id"], px, py, pz, mats, col_decor if fx["storey_id"] == "F1" else col_main,
                                 chairs=design_chairs_world(fx, _seat) if _seat else None,
                                 table_mm=(_tbl_rot(_seat.get("bbox_mm"), fx) if _seat else None))
        elif "SOFA-LIVING" in sku:
            add_box(f"{fx['id']}_SofaMain", (px - 1.25, py - 0.42, pz + 0.05), (px + 1.25, py + 0.45, pz + 0.44), mats["fabric_sofa"], col_main)
            add_box(f"{fx['id']}_SofaBack", (px - 1.25, py + 0.25, pz + 0.44), (px + 1.25, py + 0.45, pz + 0.82), mats["fabric_sofa"], col_main)
            add_box(f"{fx['id']}_Chaise", (px - 1.25, py - 1.15, pz + 0.05), (px - 0.45, py - 0.42, pz + 0.44), mats["fabric_sofa"], col_main)
            add_box(f"{fx['id']}_CoffeeTbl", (px - 0.15, py - 1.05, pz + 0.04), (px + 0.95, py - 0.50, pz + 0.38), mats["honey_oak"], col_main)
        elif "BED-DOUBLE" in sku:
            add_box(f"{fx['id']}_Frame", (px - 0.95, py - 1.02, pz), (px + 0.95, py + 1.02, pz + 0.32), mats["honey_oak"], col_main)
            add_box(f"{fx['id']}_Mattress", (px - 0.88, py - 0.95, pz + 0.32), (px + 0.88, py + 0.92, pz + 0.56), mats["plinth_white"], col_main)
            add_box(f"{fx['id']}_Headboard", (px - 0.98, py + 0.92, pz), (px + 0.98, py + 1.04, pz + 1.05), mats["dark_timber"], col_main)
        elif "OFFICE-DESK" in sku:
            add_box(f"{fx['id']}_Top", (px - 1.15, py - 0.58, pz + 0.71), (px + 1.15, py + 0.58, pz + 0.75), mats["honey_oak"], col_main)
            add_box(f"{fx['id']}_LegL", (px - 1.12, py - 0.54, pz), (px - 1.04, py + 0.54, pz + 0.71), mats["alu_charcoal"], col_main)
            add_box(f"{fx['id']}_LegR", (px + 1.04, py - 0.54, pz), (px + 1.12, py + 0.54, pz + 0.71), mats["alu_charcoal"], col_main)
        elif "TOILET" in sku or "BASIN" in sku:
            add_box(fx["id"], (px - 0.22, py - 0.28, pz), (px + 0.22, py + 0.28, pz + 0.72), mats["ceramic_white"], col_main)
        elif "STEAMER" in sku or "PANTRY" in sku or "CABINET" in sku:
            add_box(fx["id"], (px - 0.95, py - 0.32, pz), (px + 0.95, py + 0.32, pz + 0.88), mats["stainless" if "STEAMER" in sku else "honey_oak"], col_main)
        elif "WATER-SOLAR" in sku:
            add_box(fx["id"], (px - 0.90, py - 0.65, pz), (px + 0.90, py + 0.65, pz + 1.15), mats["stainless"], col_main)
        else:
            add_box(fx["id"], (px - 0.65, py - 0.42, pz), (px + 0.65, py + 0.42, pz + 0.68), mats["honey_oak"], col_main)

    # Dynamic warm interior lighting across occupied storeys (skipped when Interior Studio provides calibrated per-room Cove AREA lights!)
    if not ist_active:
        for idx_st, st_o in enumerate(occ_storeys):
            z_fl_l = (st_o["elevation_mm"] + st_o["height_mm"] * 0.72) / 1000.0
            e_val = 185.0 if idx_st == 0 else 105.0
            for ly in (front_sb_m + 2.5, D * 0.35, D * 0.72):
                _fops.light_add(type="POINT", location=(W * 0.5, min(D - 1.5, ly), z_fl_l))
                pl = bpy.context.active_object
                pl.data.energy = e_val if ly < D * 0.45 else 75.0
                pl.data.shadow_soft_size = 0.45
                pl.data.color = (1.0, 0.76, 0.44)
                _link_col(pl, col_main)

    # 6. Full 3D Engineering M&E Systems (`MEP_3D_Systems` — Individually BIM-ID-named Water Supply, Sanitary 2% Drain, Conduits, Outlets, Switches, LEDs, AC & MSB/DB Panels)
    import bmesh

    col_mep = bpy.data.collections.new("MEP_3D_Systems")
    bpy.context.scene.collection.children.link(col_mep)
    mep_mats = {
        "cw": make_mat("MEP_ColdWater_PPR", "#0284C7", roughness=0.35),
        "san": make_mat("MEP_Sanitary_uPVC", "#EA580C", roughness=0.40),
        "light": make_mat("MEP_Conduit_Lighting", "#16A34A", roughness=0.42),
        "power": make_mat("MEP_Conduit_Power", "#DC2626", roughness=0.38),
        "panel": make_mat("MEP_Switchboard_Steel", "#334155", roughness=0.30, metallic=0.75),
        "outlet": make_mat("MEP_Outlet_16A_20A", "#F59E0B", roughness=0.30),
        "outlet_ip44": make_mat("MEP_Outlet_IP44", "#06B6D4", roughness=0.32),
        "power_32a": make_mat("MEP_Power_32A_Industrial", "#DC2626", roughness=0.30),
        "switch": make_mat("MEP_Wall_Switch", "#10B981", roughness=0.32),
        "led": make_mat("MEP_LED_Downlight", "#FACC15", roughness=0.25),
        "ac": make_mat("MEP_AC_SplitUnit", "#CBD5E1", roughness=0.28),
        "exhaust": make_mat("MEP_Exhaust_Fan", "#8B5CF6", roughness=0.35),
        "fitting": make_mat("MEP_Pipe_Fitting", "#0369A1", roughness=0.32),
        "slot_dark": make_mat("MEP_Socket_PinDark", "#111827", roughness=0.45),
        "rc_struct": make_mat("STRUCT_RC_Concrete_C25", "#64748B", roughness=0.72),
        "sub_fire": make_mat("MEP_Sub_Fire", "#E11D48", roughness=0.32),
        "sub_ltg": make_mat("MEP_Sub_Lightning", "#EAB308", roughness=0.30, metallic=0.55),
        "sub_hvac": make_mat("MEP_Sub_HVAC_Plumb", "#06B6D4", roughness=0.35),
        "sub_elv": make_mat("MEP_Sub_ELV_Backup", "#8B5CF6", roughness=0.35),
    }

    walls_by_st = {}
    for w_it in spec.get("walls") or []:
        walls_by_st.setdefault(w_it.get("storey_id", ""), []).append(w_it)
    st_info = {s["id"]: s for s in (spec.get("storeys") or [])}

    def _snap_wall_device(center_mm, storey_id: str, depth_m: float, width_m: float, height_m: float):
        """General 2D wall-face auto-alignment: snaps any wall device flush onto its nearest X or Y host wall face."""
        px, py, pz = float(center_mm[0]), float(center_mm[1]), float(center_mm[2])
        best_d = 650.0
        best_wall = None
        for w_it in walls_by_st.get(storey_id, ()):
            s1, s2 = w_it["start_mm"], w_it["end_mm"]
            x1, y1, x2, y2 = float(s1[0]), float(s1[1]), float(s2[0]), float(s2[1])
            dx, dy = x2 - x1, y2 - y1
            L2 = dx * dx + dy * dy
            if L2 < 1.0:
                continue
            t = max(0.0, min(1.0, ((px - x1) * dx + (py - y1) * dy) / L2))
            qx, qy = x1 + t * dx, y1 + t * dy
            dist = math.hypot(px - qx, py - qy)
            if dist < best_d:
                best_d = dist
                best_wall = (x1, y1, x2, y2, qx, qy, float(w_it.get("thickness_mm", 200)))
        cx, cy, cz = px / 1000.0, py / 1000.0, pz / 1000.0
        if not best_wall:
            return (cx, cy, cz), (depth_m, width_m, height_m), "x"
        x1, y1, x2, y2, qx, qy, th_mm = best_wall
        half_th_m = (th_mm * 0.5) / 1000.0
        if abs(x2 - x1) <= abs(y2 - y1):
            # Wall runs predominantly along Y -> normal is +/- X
            sgn = 1.0 if px >= qx else -1.0
            if abs(px - qx) < 1.0:
                sgn = 1.0 if (qx / 1000.0) < (W * 0.5) else -1.0
            cx = (qx / 1000.0) + sgn * (half_th_m + depth_m * 0.5 + 0.004)
            return (cx, cy, cz), (depth_m, width_m, height_m), ("+x" if sgn > 0 else "-x")
        else:
            # Wall runs predominantly along X -> normal is +/- Y
            sgn = 1.0 if py >= qy else -1.0
            if abs(py - qy) < 1.0:
                sgn = 1.0 if (qy / 1000.0) < (D * 0.5) else -1.0
            cy = (qy / 1000.0) + sgn * (half_th_m + depth_m * 0.5 + 0.004)
            return (cx, cy, cz), (width_m, depth_m, height_m), ("+y" if sgn > 0 else "-y")

    import re as _re
    _mep_batches = {}

    def _get_mep_batch(group_name: str, mat_obj, secondary_mat=None):
        entry = _mep_batches.get(group_name)
        if entry is None:
            bm = bmesh.new()
            entry = (bm, mat_obj, secondary_mat)
            _mep_batches[group_name] = entry
        return entry[0]

    def _flush_mep_batches():
        for gname, (bm, mat_obj, sec_mat) in _mep_batches.items():
            if len(bm.verts) == 0:
                bm.free()
                continue
            me = bpy.data.meshes.new(gname)
            bm.to_mesh(me)
            bm.free()
            ob = bpy.data.objects.new(gname, me)
            ob.data.materials.append(mat_obj)
            if sec_mat is not None:
                ob.data.materials.append(sec_mat)
            col_mep.objects.link(ob)
        _mep_batches.clear()

    def _extract_sid(obj_name: str, fallback: str = "F1") -> str:
        m_s = _re.search(r"(?:^|[-_])(F\d+|ROOF)(?:[-_]|$)", str(obj_name or ""))
        return m_s.group(1) if m_s else fallback

    def _add_mep_tube_obj(obj_name: str, p1_mm, p2_mm, r_m: float, mat_obj, batch_key: str = ""):
        v1 = Vector((p1_mm[0] / 1000.0, p1_mm[1] / 1000.0, p1_mm[2] / 1000.0))
        v2 = Vector((p2_mm[0] / 1000.0, p2_mm[1] / 1000.0, p2_mm[2] / 1000.0))
        dv = v2 - v1
        L = dv.length
        if L < 0.015:
            return
        mid = (v1 + v2) * 0.5
        quat = dv.to_track_quat("Z", "Y")
        mat_xform = quat.to_matrix().to_4x4()
        mat_xform.translation = mid
        if batch_key:
            bm = _get_mep_batch(batch_key, mat_obj)
            bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=8, radius1=r_m, radius2=r_m, depth=L, matrix=mat_xform)
            return
        bm = bmesh.new()
        bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=8, radius1=r_m, radius2=r_m, depth=L, matrix=mat_xform)
        me = bpy.data.meshes.new(obj_name)
        bm.to_mesh(me)
        bm.free()
        ob = bpy.data.objects.new(obj_name, me)
        ob.data.materials.append(mat_obj)
        col_mep.objects.link(ob)

    def _add_mep_device_obj(
        obj_name: str,
        center_mm,
        size_m,
        mat_obj,
        is_disc: bool = False,
        snap_wall_storey: str = "",
        socket_pins: bool = False,
        batch_key: str = "",
    ):
        cx, cy, cz = center_mm[0] / 1000.0, center_mm[1] / 1000.0, center_mm[2] / 1000.0
        eff_sz = size_m
        n_dir = "+x"
        if snap_wall_storey:
            (cx, cy, cz), eff_sz, n_dir = _snap_wall_device(center_mm, snap_wall_storey, size_m[0], size_m[1], size_m[2])
        bm = _get_mep_batch(batch_key, mat_obj, mep_mats["slot_dark"] if socket_pins else None) if batch_key else bmesh.new()
        if is_disc:
            mat_xform = Matrix.Translation(Vector((cx, cy, cz)))
            bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=10, radius1=eff_sz[0] * 0.5, radius2=eff_sz[0] * 0.5, depth=eff_sz[2], matrix=mat_xform)
        else:
            xf = Matrix.Translation(Vector((cx, cy, cz))) @ Matrix.Diagonal((eff_sz[0], eff_sz[1], eff_sz[2], 1.0))
            bmesh.ops.create_cube(bm, size=1.0, matrix=xf)
            if socket_pins:
                for off_s in (-0.24, 0.24):
                    if n_dir in ("+x", "-x"):
                        sgn = 1.0 if n_dir == "+x" else -1.0
                        xf_p = Matrix.Translation(Vector((cx + sgn * (eff_sz[0] * 0.5 + 0.004), cy + off_s * eff_sz[1], cz))) @ Matrix.Diagonal((0.012, eff_sz[1] * 0.22, eff_sz[2] * 0.34, 1.0))
                    else:
                        sgn = 1.0 if n_dir == "+y" else -1.0
                        xf_p = Matrix.Translation(Vector((cx + off_s * eff_sz[0], cy + sgn * (eff_sz[1] * 0.5 + 0.004), cz))) @ Matrix.Diagonal((eff_sz[0] * 0.22, 0.012, eff_sz[2] * 0.34, 1.0))
                    rc = bmesh.ops.create_cube(bm, size=1.0, matrix=xf_p)
                    v_set = set(rc["verts"])
                    for v in rc["verts"]:
                        for f in v.link_faces:
                            if all(fv in v_set for fv in f.verts):
                                f.material_index = 1
        if batch_key:
            return
        me = bpy.data.meshes.new(obj_name)
        bm.to_mesh(me)
        bm.free()
        ob = bpy.data.objects.new(obj_name, me)
        ob.data.materials.append(mat_obj)
        if socket_pins:
            ob.data.materials.append(mep_mats["slot_dark"])
        col_mep.objects.link(ob)

    # 6A. Reinforced Concrete Structural Frame (`columns`, `beams`, `footings`) batched per storey for 60fps GLB!
    for col_it in spec.get("columns") or []:
        sid_c = col_it.get("storey_id", "F1")
        st_c = st_info.get(sid_c)
        if not st_c:
            continue
        z0_m = float(st_c.get("elevation_mm", 0.0)) / 1000.0
        hc_m = max(0.20, float(st_c.get("height_mm", 3400.0)) / 1000.0 - 0.02)
        cb_m = max(0.12, float(col_it["size_mm"][0]) / 1000.0 - 0.016)
        cd_m = max(0.12, float(col_it["size_mm"][1]) / 1000.0 - 0.016)
        _add_mep_device_obj(
            col_it["id"],
            [col_it["center_mm"][0], col_it["center_mm"][1], (z0_m + hc_m * 0.5) * 1000.0],
            (cb_m, cd_m, hc_m),
            mep_mats["rc_struct"],
            batch_key=f"COL-STRUCT-{sid_c}",
        )

    for bm_it in spec.get("beams") or []:
        sid_b = bm_it.get("storey_id", "F1")
        st_b = st_info.get(sid_b)
        if not st_b:
            continue
        z_top_mm = float(st_b.get("elevation_mm", 0.0) + st_b.get("height_mm", 3400.0))
        bb_m = max(0.12, float(bm_it["size_mm"][0]) / 1000.0 - 0.016)
        bh_m = max(0.16, float(bm_it["size_mm"][1]) / 1000.0 - 0.012)
        s1, s2 = bm_it["start_mm"], bm_it["end_mm"]
        dx_m, dy_m = abs(s2[0] - s1[0]) / 1000.0, abs(s2[1] - s1[1]) / 1000.0
        sx_m = max(bb_m, dx_m - 0.016) if dx_m >= dy_m else bb_m
        sy_m = bb_m if dx_m >= dy_m else max(bb_m, dy_m - 0.016)
        b_pref = "BMX" if dx_m >= dy_m else "BMY"
        _add_mep_device_obj(
            bm_it["id"],
            [0.5 * (s1[0] + s2[0]), 0.5 * (s1[1] + s2[1]), z_top_mm - bh_m * 500.0 - 6.0],
            (sx_m, sy_m, bh_m),
            mep_mats["rc_struct"],
            batch_key=f"{b_pref}-STRUCT-{sid_b}",
        )

    for ft_it in spec.get("footings") or []:
        rx, ry, rw, rd = ft_it["rect_mm"]
        fh_mm = float(ft_it.get("thickness_mm", 450))
        top_z_mm = float(ft_it.get("top_z_mm", -350))
        _add_mep_device_obj(
            ft_it["id"],
            [rx + rw * 0.5, ry + rd * 0.5, top_z_mm - fh_mm * 0.5],
            (rw / 1000.0, rd / 1000.0, fh_mm / 1000.0),
            mep_mats["rc_struct"],
            batch_key="FTG-STRUCT-F1",
        )

    # 6B. Core Water Supply, Sanitary 2% Drainage Pipes & Fittings (batched per storey/system)
    for run in spec.get("mep_runs") or []:
        rm = max(0.015, float(run.get("diameter_mm", 32)) / 2000.0)
        is_cw = "CW" in str(run.get("system", "")) or "WATER" in str(run.get("system", ""))
        sid_r = run.get("storey_id") or _extract_sid(run["id"])
        _add_mep_tube_obj(
            run["id"], run["start_mm"], run["end_mm"], rm,
            mep_mats["cw" if is_cw else "san"],
            batch_key=f"PIPE-{'CW' if is_cw else 'DRAIN'}-{sid_r}",
        )

    for fit in spec.get("mep_fittings") or []:
        is_cw_f = "CW" in str(fit.get("system", "")) or "WATER" in str(fit.get("system", ""))
        f_sz = 0.075 if is_cw_f else 0.135
        sid_f = fit.get("storey_id") or _extract_sid(fit["id"])
        _add_mep_device_obj(
            fit["id"], fit["pos_mm"], (f_sz, f_sz, f_sz),
            mep_mats["fitting" if is_cw_f else "san"], is_disc=True,
            batch_key=f"FIT-{'CW' if is_cw_f else 'DRAIN'}-{sid_f}",
        )

    # 6C. Electrical Conduits, MSB/DB Switchboards, Outlets, Switches, Lighting & HVAC
    for er in spec.get("elec_runs") or []:
        rm = max(0.012, float(er.get("diameter_mm", 20)) / 2000.0)
        is_lt = er.get("circuit_type") == "LIGHT"
        sid_e = er.get("storey_id") or _extract_sid(er["id"])
        _add_mep_tube_obj(
            er["id"], er["start_mm"], er["end_mm"], rm,
            mep_mats["light" if is_lt else "power"],
            batch_key=f"COND-{'LIGHT' if is_lt else 'POWER'}-{sid_e}",
        )

    for pnl in spec.get("elec_panels") or []:
        sz = (0.22, 0.50, 0.70) if "MSB" in pnl["id"] else (0.15, 0.36, 0.45)
        _add_mep_device_obj(pnl["id"], pnl["pos_mm"], sz, mep_mats["panel"], snap_wall_storey=pnl.get("storey_id", ""))

    for dv in spec.get("elec_devices") or []:
        dk = dv.get("kind", "")
        did = dv["id"]
        dpos = dv["pos_mm"]
        dsid = dv.get("storey_id", "") or _extract_sid(did)
        if dk in ("OUTLET_16A", "OUTLET_COUNTER_20A"):
            _add_mep_device_obj(did, dpos, (0.055, 0.185, 0.125), mep_mats["outlet"], snap_wall_storey=dsid, socket_pins=True, batch_key=f"EL-OUTLET-{dsid}")
        elif dk == "OUTLET_IP44":
            _add_mep_device_obj(did, dpos, (0.075, 0.175, 0.145), mep_mats["outlet_ip44"], snap_wall_storey=dsid, socket_pins=True, batch_key=f"EL-IP44-{dsid}")
        elif dk == "POWER_32A_STEAMER":
            _add_mep_device_obj(did, dpos, (0.150, 0.220, 0.280), mep_mats["power_32a"], snap_wall_storey=dsid, socket_pins=True, batch_key=f"EL-PWR32A-{dsid}")
        elif dk == "SWITCH":
            _add_mep_device_obj(did, dpos, (0.048, 0.135, 0.135), mep_mats["switch"], snap_wall_storey=dsid, batch_key=f"EL-SWITCH-{dsid}")
        elif dk == "LED_DOWNLIGHT":
            _add_mep_device_obj(did, dpos, (0.180, 0.180, 0.055), mep_mats["led"], is_disc=True, batch_key=f"EL-LED-{dsid}")
        elif dk == "AC_INVERTER":
            _add_mep_device_obj(did, dpos, (0.260, 0.920, 0.300), mep_mats["ac"], snap_wall_storey=dsid, batch_key=f"HVAC-AC-{dsid}")
        elif dk == "EXHAUST_FAN":
            _add_mep_device_obj(did, dpos, (0.260, 0.260, 0.090), mep_mats["exhaust"], batch_key=f"HVAC-EXH-{dsid}")
        else:
            _add_mep_device_obj(did, dpos, (0.080, 0.160, 0.130), mep_mats["outlet"], snap_wall_storey=dsid, batch_key=f"EL-MISC-{dsid}")

    # 6D. Modular Subsystem 3D Meshes batched per `(prefix, storey)`
    def _sub_mat(sid_sub: str):
        if "fire" in sid_sub:
            return mep_mats["sub_fire"]
        if "lightning" in sid_sub:
            return mep_mats["sub_ltg"]
        if "hvac" in sid_sub or "grease" in sid_sub:
            return mep_mats["sub_hvac"]
        return mep_mats["sub_elv"]

    def _sub_prefix(sid_sub: str, is_run: bool) -> str:
        if "fire" in sid_sub:
            return "FIRERUN" if is_run else "FIRE-DEV"
        if "lightning" in sid_sub:
            return "LTGRUN" if is_run else "LTG-DEV"
        if "hvac" in sid_sub or "grease" in sid_sub:
            return "DUCT" if is_run else "HVAC-DEV"
        return "ELVRUN" if is_run else "ELV-DEV"

    for srun in spec.get("subsystem_runs") or []:
        sid_sub = str(srun.get("subsystem_id") or "")
        rm = max(0.013, float(srun.get("diameter_mm", 20)) / 2000.0)
        sid_sr = srun.get("storey_id") or _extract_sid(srun["id"])
        _add_mep_tube_obj(
            srun["id"], srun["start_mm"], srun["end_mm"], rm, _sub_mat(sid_sub),
            batch_key=f"{_sub_prefix(sid_sub, True)}-{sid_sr}",
        )

    for sdev in spec.get("subsystem_devices") or []:
        sid_sub = str(sdev.get("subsystem_id") or "")
        sz_mm = sdev.get("size_mm") or [180, 180, 140]
        sz_m = (max(0.065, sz_mm[0] / 1000.0), max(0.065, sz_mm[1] / 1000.0), max(0.065, sz_mm[2] / 1000.0))
        sid_sd = sdev.get("storey_id") or _extract_sid(sdev["id"])
        _add_mep_device_obj(
            sdev["id"], sdev["pos_mm"], sz_m, _sub_mat(sid_sub),
            batch_key=f"{_sub_prefix(sid_sub, False)}-{sid_sd}",
        )

    _flush_mep_batches()

    # Conceal diagnostic M&E pipes during beauty marketing renders, then unhide before saving .blend & .glb!
    col_mep.hide_render = True
    bpy.context.scene["cf_placeholder_counts"] = json.dumps(tag_placeholders(srules))

    return col_east_wall, col_mep, W, D


def measure_model_inventory(spec: dict) -> dict:
    """What the Blender scene ACTUALLY contains, measured from its meshes (model_consistency inventory shape):
    stairs -> tread boxes in `{id}_Treads` (8 verts each), landing slab objects, plan bbox (mm) of treads + landings;
    chairs -> `{fixture}_ChSeat_i` / `{fixture}_VipChSeat_i` objects per fixture."""
    import re as _re
    from mathutils import Vector
    bpy.context.view_layer.update()  # matrix_world of objects placed by .location is stale until the depsgraph runs
    objs = {o.name: o for o in bpy.data.objects}

    def _bbox(names):
        xs, ys = [], []
        for n in names:
            o = objs.get(n)
            if o is None or o.type != "MESH":
                continue
            for v in o.data.vertices:
                w = o.matrix_world @ Vector(v.co)
                xs.append(w.x)
                ys.append(w.y)
        return [min(xs) * 1000.0, min(ys) * 1000.0, max(xs) * 1000.0, max(ys) * 1000.0] if xs else None

    stairs = {}
    for st in spec.get("stairs") or []:
        sid = st["id"]
        tr = objs.get(f"{sid}_Treads")
        lands = [n for n in (f"{sid}_LandingSlab", f"{sid}_LandingExtSlab") if n in objs]
        if tr is None and not lands:
            continue
        stairs[sid] = {"treads": (len(tr.data.vertices) // 8) if tr is not None else 0, "landings": len(lands),
                       "bbox_mm": _bbox(lands + ([tr.name] if tr is not None else []))}
    chairs = {}
    for n in objs:
        m = _re.match(r"^(.+?)_(?:Vip)?ChSeat_\d+$", n)
        if m:
            chairs[m.group(1)] = chairs.get(m.group(1), 0) + 1
    return {"stairs": stairs, "chairs": chairs}


def render_all_views(spec: dict, renders_dir: str, blend_out: str, samples: int = 160) -> list:
    os.makedirs(renders_dir, exist_ok=True)
    W = spec["site"]["width_mm"] / 1000.0
    col_east_wall, col_mep, W, D = build_scene_from_spec(spec)
    # measured inventory of the 3D model (checked against the geometry source by the engine: gate X3)
    try:
        inv_path = os.path.join(os.path.dirname(os.path.abspath(blend_out or os.path.join(renders_dir, "x"))), "model_inventory_blender.json")
        with open(inv_path, "w", encoding="utf-8") as f_inv:
            json.dump(measure_model_inventory(spec), f_inv, ensure_ascii=False, indent=2)
    except Exception as e_inv:  # an inventory failure must not look like a pass: the engine reports the missing file
        print("MODEL_INVENTORY_FAILED:", e_inv)
    # IMPORTANT: Set up Cycles Sun & Sky AFTER build_scene_from_spec() so `delete()` does not remove TropicalMorningSun!
    setup_cycles_sun_sky(W=W, samples=max(16, samples))
    sc = bpy.context.scene

    bpy.ops.object.camera_add(location=(W * 0.5, -26.5, 1.85))
    cam = bpy.context.active_object
    sc.camera = cam
    out_files = []

    total_h_m = max(
        [s["elevation_mm"] + s["height_mm"] for s in (spec.get("storeys") or [])]
        + [fe["bbox_max_mm"][2] for fe in (spec.get("facade_elements") or [])]
    ) / 1000.0
    front_sb_cam = spec["site"].get("front_setback_mm", 0) / 1000.0
    elev_dist = max(18.0, total_h_m * 1.76, W * 2.55)
    estate = spec.get("estate_site") if isinstance(spec.get("estate_site"), dict) and spec["estate_site"].get("enabled") else None

    standalone_mode = bool(
        spec.get("standalone_showcase")
        or ((spec.get("context") or {}).get("mode") == "standalone")
        or os.environ.get("CADFABRIC_STANDALONE_SHOWCASE") in ("1", "true", "yes")
    )
    if samples > 0:
        if estate and estate.get("bbox_mm"):
            min_xm, min_ym, max_xm, max_ym = [v / 1000.0 for v in estate["bbox_mm"]]
            est_cx, est_cy = 0.5 * (min_xm + max_xm), 0.5 * (min_ym + max_ym)
            est_span = max(max_xm - min_xm, max_ym - min_ym)

            # ---- View 1: Resort Villa & Front Garden / Ramp Hero Perspective (Landscape 16:11) ----
            sc.render.resolution_x = 1600
            sc.render.resolution_y = 1120
            cam.data.lens = 35.0
            cam.data.shift_y = 0.04
            cam.location = Vector((W * 0.56, max(min_ym + 2.2, -min(19.5, W * 1.35)), 2.35))
            point_at(cam, (W * 0.50, D * 0.25, total_h_m * 0.44))
            p1 = os.path.join(renders_dir, "01_facade_shift_lens.png")
            sc.render.filepath = p1
            bpy.ops.render.render(write_still=True)
            out_files.append(p1)

            # ---- View 2: Full 2,000 m² Bird's-Eye Aerial Masterplan (Red-Rimmed Parcel + Koi + Pavilion + Orchard) ----
            sc.render.resolution_x = 1600
            sc.render.resolution_y = 1200
            cam.data.shift_y = 0.0
            cam.data.lens = 32.0
            cam.location = Vector((est_cx + est_span * 0.52, min_ym - est_span * 0.58, est_span * 0.74))
            point_at(cam, (est_cx, est_cy, 1.2))
            p2 = os.path.join(renders_dir, "02_axonometric_3d.png")
            sc.render.filepath = p2
            bpy.ops.render.render(write_still=True)
            out_files.append(p2)

            # ---- View 3: 3D Longitudinal Section Cutaway (Showing F1 Senior Suite + Living + F2) ----
            col_east_wall.hide_render = True
            cam.data.lens = 34.0
            cam.location = Vector((W + max(16.0, D * 1.12), D * 0.46, total_h_m * 0.62))
            point_at(cam, (W * 0.42, D * 0.46, total_h_m * 0.42))
            p3 = os.path.join(renders_dir, "03_section_dollhouse_3d.png")
            sc.render.filepath = p3
            bpy.ops.render.render(write_still=True)
            out_files.append(p3)
            col_east_wall.hide_render = False

            # ---- View 4: Koi Pond, Tea Pavilion & Garden Walking Path Eye-Level View ----
            sc.render.resolution_x = 1500
            sc.render.resolution_y = 1120
            cam.data.lens = 28.0
            cam.data.shift_y = 0.0
            cam.location = Vector((min(max_xm - 2.2, W + 9.5), max(min_ym + 2.5, -10.5), 1.75))
            point_at(cam, (W * 0.55, D * 0.28, total_h_m * 0.36))
            p4 = os.path.join(renders_dir, "04_shopfront_eyelevel.png")
            sc.render.filepath = p4
            bpy.ops.render.render(write_still=True)
            out_files.append(p4)

            # ---- View 5+: Multi-Room Bespoke Interior Studio Cameras (`05..08`) or Default Ground Hall ----
            int_cams = spec.get("interior_cameras") or []
            if int_cams:
                sc.render.resolution_x = 1500
                sc.render.resolution_y = 1050
                for icam in int_cams:
                    cam.data.lens = float(icam.get("lens_mm") or 23.0)
                    cam.data.shift_y = 0.015
                    lx, ly, lz = [v / 1000.0 for v in icam["location_mm"]]
                    tx, ty, tz = [v / 1000.0 for v in icam["target_mm"]]
                    cam.location = Vector((lx, ly, lz))
                    point_at(cam, (tx, ty, tz))
                    pic_p = os.path.join(renders_dir, icam["id"])
                    sc.render.filepath = pic_p
                    bpy.ops.render.render(write_still=True)
                    out_files.append(pic_p)
            elif spec.get("main_interior_view"):
                _render_main_interior(sc, cam, spec["main_interior_view"], renders_dir, out_files)
            else:
                f1_front_sp = next((sp for sp in (spec.get("spaces") or []) if sp.get("storey_id") == "F1" and sp["id"] == "SP-F1-FRONT"), None)
                in_y0 = (f1_front_sp["rect_mm"][1] / 1000.0 + 0.55) if f1_front_sp else (front_sb_cam + 0.65)
                in_x0 = ((f1_front_sp["rect_mm"][0] + f1_front_sp["rect_mm"][2] * 0.5) / 1000.0) if f1_front_sp else (W * 0.5)
                sc.render.resolution_x = 1500
                sc.render.resolution_y = 1050
                cam.data.lens = 24.0
                cam.data.shift_y = 0.0
                cam.location = Vector((in_x0, in_y0, 1.52))
                point_at(cam, (in_x0, min(D - 1.2, in_y0 + 5.2), 1.38))
                p5 = os.path.join(renders_dir, "05_interior_restaurant_hall.png")
                sc.render.filepath = p5
                bpy.ops.render.render(write_still=True)
                out_files.append(p5)
        else:
            # ---- View 1: 2-Point Shift-Lens Front Elevation dynamically framed to `(W, total_h_m)` ----
            if standalone_mode:
                sc.render.film_transparent = True
                sc.render.image_settings.color_mode = 'RGBA'
            ab_cams = baseline_ab_cameras(W, D, total_h_m, front_sb_cam, elev_dist, scene_rules(spec).get("cameras"))
            apply_camera_params(sc, cam, ab_cams["01"])
            p1 = os.path.join(renders_dir, "01_facade_shift_lens.png")
            sc.render.filepath = p1
            bpy.ops.render.render(write_still=True)
            out_files.append(p1)

            # ---- View 2: 3/4 Exterior Aerial Perspective ----
            sc.render.resolution_x = 1600
            sc.render.resolution_y = 1200
            cam.data.shift_y = 0.0
            cam.data.lens = 36.0
            cam.location = Vector((W + max(14.0, total_h_m * 1.15), front_sb_cam - max(13.0, D * 0.92), total_h_m * 1.05))
            point_at(cam, (W * 0.45, D * 0.40, total_h_m * 0.45))
            p2 = os.path.join(renders_dir, "02_axonometric_3d.png")
            sc.render.filepath = p2
            bpy.ops.render.render(write_still=True)
            out_files.append(p2)

            # ---- View 3: 3D Longitudinal Section Cutaway (Dollhouse across all storeys) ----
            col_east_wall.hide_render = True
            cam.data.lens = 34.0
            cam.location = Vector((W + max(16.0, D * 1.15), D * 0.44, total_h_m * 0.57))
            point_at(cam, (W * 0.35, D * 0.44, total_h_m * 0.46))
            p3 = os.path.join(renders_dir, "03_section_dollhouse_3d.png")
            sc.render.filepath = p3
            bpy.ops.render.render(write_still=True)
            out_files.append(p3)
            col_east_wall.hide_render = False

            # ---- View 4: Pedestrian Eye-Level Approach ----
            apply_camera_params(sc, cam, ab_cams["04"])
            p4 = os.path.join(renders_dir, "04_shopfront_eyelevel.png")
            sc.render.filepath = p4
            bpy.ops.render.render(write_still=True)
            out_files.append(p4)
            if standalone_mode:
                sc.render.film_transparent = False

            # ---- View 5+: Multi-Room Bespoke Interior Studio Cameras (`05..08`) or Default Ground Hall ----
            int_cams = spec.get("interior_cameras") or []
            if int_cams:
                sc.render.resolution_x = 1500
                sc.render.resolution_y = 1050
                for icam in int_cams:
                    cam.data.lens = float(icam.get("lens_mm") or 23.0)
                    cam.data.shift_y = 0.015
                    lx, ly, lz = [v / 1000.0 for v in icam["location_mm"]]
                    tx, ty, tz = [v / 1000.0 for v in icam["target_mm"]]
                    cam.location = Vector((lx, ly, lz))
                    point_at(cam, (tx, ty, tz))
                    pic_p = os.path.join(renders_dir, icam["id"])
                    sc.render.filepath = pic_p
                    bpy.ops.render.render(write_still=True)
                    out_files.append(pic_p)
            elif spec.get("main_interior_view"):
                _render_main_interior(sc, cam, spec["main_interior_view"], renders_dir, out_files)
            else:
                sc.render.resolution_x = 1500
                sc.render.resolution_y = 1050
                cam.data.lens = 24.0
                cam.data.shift_y = 0.0
                cam.location = Vector((W * 0.5, front_sb_cam + 0.55, 1.52))
                point_at(cam, (W * 0.5, front_sb_cam + min(6.2, D * 0.36), 1.55))
                p5 = os.path.join(renders_dir, "05_interior_restaurant_hall.png")
                sc.render.filepath = p5
                bpy.ops.render.render(write_still=True)
                out_files.append(p5)

    if standalone_mode:
        import shutil
        aa_dir = os.path.join(os.path.dirname(os.path.abspath(renders_dir)), "ai_architect")
        os.makedirs(aa_dir, exist_ok=True)
        for src_name, dst_name in (
            ("01_facade_shift_lens.png", "01_facade_standalone.png"),
            ("02_axonometric_3d.png", "02_axonometric_standalone.png"),
        ):
            sp = os.path.join(renders_dir, src_name)
            if os.path.isfile(sp):
                shutil.copyfile(sp, os.path.join(aa_dir, dst_name))

    if blend_out:
        col_mep.hide_render = False
        col_mep.hide_viewport = False
        os.makedirs(os.path.dirname(os.path.abspath(blend_out)), exist_ok=True)
        bpy.ops.wm.save_as_mainfile(filepath=os.path.abspath(blend_out))
        # Always export the complete visual 3D GLB (including 3D signage mesh, louvers, furniture, foliage & 3D M&E systems!)
        full_glb_out = os.path.join(os.path.dirname(os.path.abspath(blend_out)), "building_visual_full.glb")
        for obj in list(bpy.data.objects):
            if obj.name.startswith("ReflStreetTree_") or obj.type in ("LIGHT", "CAMERA"):
                bpy.data.objects.remove(obj, do_unlink=True)
            elif standalone_mode and obj.name.startswith("CTX_") and obj.name != "CTX_ShopPlinth":
                bpy.data.objects.remove(obj, do_unlink=True)
            elif obj.type == "FONT":
                bpy.context.view_layer.objects.active = obj
                obj.select_set(True)
                bpy.ops.object.convert(target="MESH")
                obj.select_set(False)
        if standalone_mode:
            import aa_glb_standalone
            storeys = spec.get("storeys") or []
            for obj in list(bpy.data.objects):
                if obj.type == "MESH" and not obj.name.startswith("CF_STOREY_"):
                    mat_name = obj.data.materials[0].name if (obj.data and obj.data.materials and obj.data.materials[0]) else ""
                    zs = [(obj.matrix_world @ Vector(v)).z for v in obj.bound_box] if getattr(obj, "bound_box", None) else [0.0]
                    sid, pid = aa_glb_standalone.classify_cf_node(obj.name, mat_name, min(zs), max(zs), storeys)
                    obj.name = f"CF_STOREY_{sid}__CF_PART_{pid}__{obj.name}"
            aa_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(blend_out))), "ai_architect")
            os.makedirs(aa_dir, exist_ok=True)
            standalone_glb_out = os.path.join(aa_dir, "building_standalone.glb")
            bpy.ops.export_scene.gltf(filepath=standalone_glb_out, export_format="GLB", export_apply=True)
            import walk_tags
            walk_tags.annotate_glb_file(standalone_glb_out, spec=spec)
        bpy.ops.export_scene.gltf(filepath=full_glb_out, export_format="GLB", export_apply=True)
        import walk_tags
        walk_tags.annotate_glb_file(full_glb_out, spec=spec)
    return out_files


def main():
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    if len(argv) < 2:
        raise SystemExit("Usage: blender -b --python blender_arch.py -- <design_spec.json> <renders_dir> [blend_out] [samples]")
    spec_path = argv[0]
    renders_dir = argv[1]
    blend_out = argv[2] if len(argv) >= 3 else ""
    samples = int(argv[3]) if len(argv) >= 4 else 160
    with open(spec_path, encoding="utf-8") as f:
        spec = json.load(f)
    files = render_all_views(spec, renders_dir, blend_out, samples=samples)
    print("ARCH_RENDERS_OK:", json.dumps(files))


if __name__ == "__main__":
    main()
