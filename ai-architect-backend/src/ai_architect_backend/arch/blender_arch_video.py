"""Headless Blender 4.2 Cycles OptiX 4-Act Architectural Showcase Video Renderer (`cadfabric arch video`).

Renders 4 continuous cosine-eased 24fps camera acts from `<project>/revisions/<rev>/build/architecture_studio.blend`
(or builds the scene directly from `design_spec.json` if `.blend` is not yet built):
  - Act 1: Sunlit Front Facade Crane-Down & Push-In (Rooftop Canopy/Louvers -> Ground-Floor Shopfront)
  - Act 2: Ground-Floor Luxury Restaurant Interior Dolly Walkthrough (Oak tables, cane chairs, rattan lamps, heritage wall)
  - Act 3: 3D Longitudinal Section Dollhouse Sweep across all 4 Storeys (East boundary wall cutaway)
  - Act 4: Aerial 3/4 Orbit Reveal of the full 3D OpenBIM Building, Skylight & Courtyard

Usage:
  blender -b <blend_or_empty> --python blender_arch_video.py -- <design_spec.json> <frames_dir> [samples] [frames_per_act]
"""
import json
import math
import os
import sys
import bpy
from mathutils import Vector


def _ease_cos(t: float) -> float:
    t = max(0.0, min(1.0, float(t)))
    return 0.5 - 0.5 * math.cos(math.pi * t)


def _lerp3(a: tuple, b: tuple, u: float) -> Vector:
    return Vector((
        a[0] + (b[0] - a[0]) * u,
        a[1] + (b[1] - a[1]) * u,
        a[2] + (b[2] - a[2]) * u,
    ))


def _enable_gpu_optix(samples: int = 24):
    sc = bpy.context.scene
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
                    if dtype == "OPTIX":
                        try:
                            cy.denoiser = "OPTIX"
                        except Exception:
                            pass
                    break
            except Exception:
                continue
    except Exception:
        pass
    if not gpu_ok:
        cy.device = "CPU"

    cy.samples = int(samples)
    cy.use_adaptive_sampling = True
    cy.adaptive_threshold = 0.025
    cy.use_denoising = True
    cy.max_bounces = 5
    cy.diffuse_bounces = 3
    cy.glossy_bounces = 3
    cy.transmission_bounces = 5
    cy.transparent_max_bounces = 8
    sc.render.use_persistent_data = True
    sc.render.resolution_x = 1280
    sc.render.resolution_y = 720
    sc.render.resolution_percentage = 100
    sc.render.fps = 24
    sc.render.image_settings.file_format = "PNG"


def _keyframe_camera_act(cam, n_frames: int, loc_fn, target_fn, lens: float, shift_y: float = 0.0):
    sc = bpy.context.scene
    cam.animation_data_clear()
    cam.data.animation_data_clear()
    cam.data.lens = lens
    cam.data.shift_y = shift_y

    sc.frame_start = 1
    sc.frame_end = n_frames
    for f in range(1, n_frames + 1):
        u = _ease_cos((f - 1) / max(1, n_frames - 1))
        loc = loc_fn(u)
        tgt = target_fn(u)
        cam.location = loc
        direction = tgt - loc
        cam.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
        cam.keyframe_insert(data_path="location", frame=f)
        cam.keyframe_insert(data_path="rotation_euler", frame=f)


def main():
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    if len(argv) < 2:
        raise SystemExit("Usage: blender -b [<blend>] --python blender_arch_video.py -- <design_spec.json> <frames_dir> [samples] [frames_per_act]")
    spec_path = argv[0]
    frames_dir = os.path.abspath(argv[1])
    samples = int(argv[2]) if len(argv) >= 3 else 24
    n_per_act = int(argv[3]) if len(argv) >= 4 else 54

    with open(spec_path, encoding="utf-8") as f:
        spec = json.load(f)

    W = spec["site"]["width_mm"] / 1000.0
    D = spec["site"]["depth_mm"] / 1000.0
    # Camera paths were tuned for a 4-storey 5 m townhouse; scale them to the real massing so towers/wide villas
    # are framed too (each value is max(original, size-driven), so small buildings keep the original shots).
    H = max([(s_.get("elevation_mm", 0) + s_.get("height_mm", 0)) / 1000.0 for s_ in spec.get("storeys", [])] or [12.0])
    # Height-driven framing only for genuinely tall massing (> 20 m, ~6+ storeys): low-rise keeps the tuned shots.
    Ht = H if H > 20.0 else 0.0

    # If started without loading `architecture_studio.blend`, build the scene from `blender_arch.py`
    if "BIM_Main" not in bpy.data.collections:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import blender_arch
        blender_arch.build_scene_from_spec(spec)
        blender_arch.setup_cycles_sun_sky(W=W, samples=samples)

    _enable_gpu_optix(samples=samples)
    sc = bpy.context.scene
    col_east = bpy.data.collections.get("BIM_CutawayWall_East")

    cam = sc.camera
    if cam is None:
        bpy.ops.object.camera_add(location=(W * 0.5, -18.0, 4.0))
        cam = bpy.context.active_object
        sc.camera = cam

    os.makedirs(frames_dir, exist_ok=True)
    act_dirs = []

    # ---- Act 1: Sunlit Front Facade Crane-Down & Push-In ----
    if col_east:
        col_east.hide_render = False
    d1 = os.path.join(frames_dir, "act1")
    os.makedirs(d1, exist_ok=True)
    _keyframe_camera_act(
        cam,
        n_per_act,
        loc_fn=lambda u: _lerp3((W * 0.5 - 1.2, -max(19.5, 1.15 * W, 1.9 * Ht), max(11.8, 0.55 * Ht)), (W * 0.5 + 0.6, -max(9.2, 0.55 * W), 2.05), u),
        target_fn=lambda u: _lerp3((W * 0.5, 0.2, max(11.2, 0.5 * Ht)), (W * 0.5, 0.4, 2.85), u),
        lens=35.0,
    )
    sc.render.filepath = os.path.join(d1, "f_")
    bpy.ops.render.render(animation=True)
    act_dirs.append(d1)

    # ---- Act 2: Ground-Floor Luxury Restaurant Interior Walkthrough ----
    d2 = os.path.join(frames_dir, "act2")
    os.makedirs(d2, exist_ok=True)
    _keyframe_camera_act(
        cam,
        n_per_act,
        loc_fn=lambda u: _lerp3((W * 0.5, 0.35, 1.54), (W * 0.5, 3.10, 1.50), u),
        target_fn=lambda u: _lerp3((W * 0.5, 6.20, 1.62), (W * 0.5, 6.45, 1.68), u),
        lens=24.0,
    )
    sc.render.filepath = os.path.join(d2, "f_")
    bpy.ops.render.render(animation=True)
    act_dirs.append(d2)

    # ---- Act 3: 3D Longitudinal Section Dollhouse Elevator Sweep (All 4 Storeys!) ----
    if col_east:
        col_east.hide_render = True
    d3 = os.path.join(frames_dir, "act3")
    os.makedirs(d3, exist_ok=True)
    _keyframe_camera_act(
        cam,
        n_per_act,
        loc_fn=lambda u: _lerp3((W + max(17.5, 0.95 * D), D * 0.38, 3.6), (W + max(19.5, 1.0 * D), D * 0.45, max(10.8, Ht - 5.5)), u),
        target_fn=lambda u: _lerp3((W * 0.35, D * 0.36, 2.8), (W * 0.35, D * 0.45, max(9.2, Ht - 7.0)), u),
        lens=34.0,
    )
    sc.render.filepath = os.path.join(d3, "f_")
    bpy.ops.render.render(animation=True)
    act_dirs.append(d3)

    # ---- Act 4: Aerial 3/4 Orbit Reveal of Full 3D Building ----
    if col_east:
        col_east.hide_render = False
    d4 = os.path.join(frames_dir, "act4")
    os.makedirs(d4, exist_ok=True)

    def _orbit_loc(u: float) -> Vector:
        ang = math.radians(-58.0 + 38.0 * u)  # Smooth orbit from front-right street to 3/4 aerial
        rad = max(22.5, 1.25 * max(W, D), 2.1 * Ht) + 2.0 * u
        cx, cy = W * 0.5, D * 0.36
        return Vector((cx - rad * math.sin(ang), cy - rad * math.cos(ang), max(12.2, 0.72 * Ht) + 3.2 * u))

    _keyframe_camera_act(
        cam,
        n_per_act,
        loc_fn=_orbit_loc,
        target_fn=lambda u: _lerp3((W * 0.5, D * 0.25, max(6.2, 0.45 * Ht)), (W * 0.48, D * 0.38, max(7.0, 0.48 * Ht)), u),
        lens=35.0,
    )
    sc.render.filepath = os.path.join(d4, "f_")
    bpy.ops.render.render(animation=True)
    act_dirs.append(d4)

    print("ARCH_VIDEO_ACTS_OK:", json.dumps(act_dirs))


if __name__ == "__main__":
    main()

