"""Architectural Showcase Video Exporter (`video_showcase.py`).

Stitches rendered Cycles OPTIX views (`final_01`, `final_02`, `03_aerial`, `04_closeup`,
`05_twilight`, `07_interior`, `08_floorplan_cutaway`, `06_section_AA`) into a crisp
1080p/720p H.264 MP4 presentation reel via `ffmpeg` with subtle Ken Burns motion & crossfades.
"""
from __future__ import annotations

import json
import math
import os
import shutil
import subprocess
import tempfile
import time
from typing import Any

from ..process_env import NOWIN
from . import engine as E
from . import sovereign_3d_inspector as S3D


_SLIDE_CANDIDATES = (
    ("final_01_hero_front_192spp.png", "01_hero_front.png"),
    ("final_02_angle_34_192spp.png", "02_angle_34_hero.png"),
    ("03_aerial_axon.png",),
    ("04_closeup_material.png",),
    ("05_twilight_glow.png",),
    ("07_interior_hero.png",),
    ("08_floorplan_cutaway.png",),
    ("06_section_AA_cutaway.png",),
)


def _collect_showcase_images(rdir: str) -> list[str]:
    sov_rdir = os.path.join(rdir, "sovereign_studio", "renders")
    picked: list[str] = []
    seen: set[str] = set()
    if os.path.isdir(sov_rdir):
        for group in _SLIDE_CANDIDATES:
            for name in group:
                cand = os.path.join(sov_rdir, name)
                if os.path.isfile(cand) and os.path.getsize(cand) > 1000 and cand not in seen:
                    picked.append(cand)
                    seen.add(cand)
                    break
    if len(picked) < 2:
        for sub in (
            os.path.join(rdir, "gauntlet", "round_01_refined"),
            os.path.join(rdir, "renders", "archviz"),
            os.path.join(rdir, "renders", "quick"),
        ):
            if not os.path.isdir(sub):
                continue
            for fn in sorted(os.listdir(sub)):
                fl = fn.lower()
                if not fl.endswith((".png", ".jpg", ".jpeg")):
                    continue
                if any(bad in fl for bad in ("progression", "comparison", "before_vs_after", "00_showcase")):
                    continue
                fp = os.path.join(sub, fn)
                if os.path.isfile(fp) and fp not in seen:
                    picked.append(fp)
                    seen.add(fp)
    return picked


def export_architectural_showcase_video(
    project_dir: str,
    rev: str = "rev1",
    *,
    fps: int = 30,
    seconds_per_slide: float = 3.0,
    width: int = 1280,
    height: int = 720,
    out_path: str | None = None,
) -> dict[str, Any]:
    """Export MP4 architectural showcase video from final Cycles/ArchViz renders via `ffmpeg`."""
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("Không tìm thấy `ffmpeg` trên máy chủ để xuất video.")

    rdir = os.path.abspath(E.rev_dir(os.path.abspath(project_dir), rev))
    slides = _collect_showcase_images(rdir)
    if not slides:
        raise FileNotFoundError("Chưa có ảnh render phối cảnh 3D để dựng video trình diễn.")

    target = os.path.abspath(
        out_path or os.path.join(rdir, "sovereign_studio", "renders", "05_Video_Trinh_Dien_Kien_Truc.mp4")
    )
    os.makedirs(os.path.dirname(target), exist_ok=True)

    fps_i = max(24, min(60, int(fps)))
    dur = max(2.0, min(8.0, float(seconds_per_slide)))
    w_i = max(640, int(width) - (int(width) % 2))
    h_i = max(360, int(height) - (int(height) % 2))
    fade_s = min(0.55, dur * 0.25)
    frames_per_slide = int(round(dur * fps_i))

    # Pass single frame `-i sp` into `zoompan=d=frames_per_slide` (never `-loop 1`, which multiplies duration by ~75x!)
    cmd_inputs: list[str] = []
    for sp in slides:
        cmd_inputs.extend(["-i", sp])

    n = len(slides)
    if n == 1:
        vf = (
            f"scale={w_i}:{h_i}:force_original_aspect_ratio=decrease,"
            f"pad={w_i}:{h_i}:(ow-iw)/2:(oh-ih)/2:color=#141820,"
            f"zoompan=z='min(zoom+0.0007,1.06)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames_per_slide}:s={w_i}x{h_i}:fps={fps_i},format=yuv420p"
        )
        cmd = [
            ffmpeg, "-y", "-v", "error", *cmd_inputs,
            "-vf", vf,
            "-c:v", "libx264", "-preset", "fast", "-crf", "20", "-movflags", "+faststart",
            target,
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=180, **NOWIN)
    else:
        filters: list[str] = []
        for idx in range(n):
            filters.append(
                f"[{idx}:v]scale={w_i}:{h_i}:force_original_aspect_ratio=decrease,"
                f"pad={w_i}:{h_i}:(ow-iw)/2:(oh-ih)/2:color=#141820,"
                f"zoompan=z='min(zoom+0.0007,1.06)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames_per_slide}:s={w_i}x{h_i}:fps={fps_i},"
                f"setsar=1,format=yuv420p[s{idx}]"
            )
        prev_lbl = "s0"
        for idx in range(1, n):
            offset = round(idx * (dur - fade_s), 3)
            out_lbl = "vout" if idx == n - 1 else f"x{idx}"
            filters.append(f"[{prev_lbl}][s{idx}]xfade=transition=fade:duration={fade_s:.2f}:offset={offset:.3f}[{out_lbl}]")
            prev_lbl = out_lbl
        cmd = [
            ffmpeg, "-y", "-v", "error", *cmd_inputs,
            "-filter_complex", ";".join(filters),
            "-map", "[vout]",
            "-c:v", "libx264", "-preset", "fast", "-crf", "20", "-pix_fmt", "yuv420p", "-movflags", "+faststart",
            target,
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=240, **NOWIN)
        if proc.returncode != 0:
            # Fallback simple scale+pad+concat filtergraph (uses explicit `-loop 1 -t dur`)
            fb_inputs: list[str] = []
            fb_filters: list[str] = []
            streams = ""
            for idx, sp in enumerate(slides):
                fb_inputs.extend(["-loop", "1", "-t", f"{dur:.2f}", "-i", sp])
                fb_filters.append(
                    f"[{idx}:v]scale={w_i}:{h_i}:force_original_aspect_ratio=decrease,"
                    f"pad={w_i}:{h_i}:(ow-iw)/2:(oh-ih)/2:color=#141820,setsar=1,fps={fps_i},format=yuv420p[fb{idx}]"
                )
                streams += f"[fb{idx}]"
            fb_filters.append(f"{streams}concat=n={n}:v=1:a=0[vout]")
            fb_cmd = [
                ffmpeg, "-y", "-v", "error", *fb_inputs,
                "-filter_complex", ";".join(fb_filters),
                "-map", "[vout]",
                "-c:v", "libx264", "-preset", "fast", "-crf", "20", "-pix_fmt", "yuv420p", "-movflags", "+faststart",
                target,
            ]
            proc = subprocess.run(fb_cmd, capture_output=True, text=True, timeout=180, **NOWIN)

    if proc.returncode != 0 or not os.path.isfile(target) or os.path.getsize(target) < 4096:
        raise RuntimeError(f"Xuất video MP4 thất bại (rc={proc.returncode}): {(proc.stderr or '')[-400:]}")

    total_dur = round(n * dur - max(0, n - 1) * fade_s, 2)
    fsize = os.path.getsize(target)
    return {
        "ok": True,
        "video_path": target,
        "file_name": os.path.basename(target),
        "size_bytes": int(fsize),
        "size_mb": round(fsize / (1024 * 1024), 2),
        "slides_count": n,
        "slides": [os.path.basename(s) for s in slides],
        "duration_s": total_dur,
        "resolution": f"{w_i}x{h_i}",
    }


_TURNTABLE_BLENDER_SCRIPT = '''import json, math, os, sys, time, bpy

argv = sys.argv[sys.argv.index("--") + 1:]
frames_dir = argv[0]
meta_path = argv[1]
mode = argv[2]
n_frames = max(6, int(argv[3]))
samples = max(4, int(argv[4]))
width = max(320, int(argv[5]))
height = max(240, int(argv[6]))
req_light = argv[7] if len(argv) > 7 else "auto"

blend_dir = os.path.dirname(bpy.data.filepath) if bpy.data.filepath else os.getcwd()
if blend_dir not in sys.path:
    sys.path.insert(0, blend_dir)
import scene_core as SC  # noqa: E402

brief_p = os.path.join(blend_dir, "brief.json")
brief = {}
if os.path.isfile(brief_p):
    with open(brief_p, encoding="utf-8") as bf:
        brief = json.load(bf) or {}

manifest_p = os.path.join(blend_dir, "resources_manifest.json")
hdris = {}
if os.path.isfile(manifest_p):
    with open(manifest_p, encoding="utf-8") as mf:
        man = json.load(mf) or {}
        hdris = ((man.get("polyhaven_pack") or {}).get("hdris")) or {}

sc = bpy.context.scene
backend = SC.configure_cycles_optix(sc, samples=samples)
eff_light = str(req_light or "auto").strip().lower()
if eff_light in ("", "auto"):
    eff_light = str(brief.get("lighting_mode") or "daylight").strip().lower()
hdri_p = hdris.get(eff_light) or hdris.get("daylight") or hdris.get("blue_hour")
SC.setup_hdri_world(sc, eff_light, hdri_p)
sc.render.resolution_x = width
sc.render.resolution_y = height
sc.render.resolution_percentage = 100
sc.render.image_settings.file_format = "PNG"
sc.render.image_settings.color_mode = "RGB"
sc.render.use_persistent_data = True
sc.cycles.use_denoising = True
sc.cycles.max_bounces = 6
sc.cycles.diffuse_bounces = 3
sc.cycles.glossy_bounces = 3
sc.cycles.transmission_bounces = 4
sc.cycles.transparent_max_bounces = 6

cam_obj = sc.camera
if cam_obj is None or cam_obj.type != "CAMERA":
    cam_data = bpy.data.cameras.new("TurntableCam")
    cam_obj = bpy.data.objects.new("TurntableCam", cam_data)
    sc.collection.objects.link(cam_obj)
    sc.camera = cam_obj

pcore = brief.get("primary_core") or {"cx": 0.0, "cz": 0.0, "sx": 8.0, "sz": 8.0, "y0": 0.2}
cx = float(pcore.get("cx", 0.0))
cz = float(pcore.get("cz", 0.0))
sx = max(4.0, float(pcore.get("sx", 8.0)))
sz = max(4.0, float(pcore.get("sz", 8.0)))
y0 = float(pcore.get("y0", 0.2))
fh = float(brief.get("floor_height_m") or 3.4)
floors = max(1, int(brief.get("floors") or 1))
span_y = max(3.5, floors * fh + 0.9)

hero_dist = max(12.2, span_y * 1.95, sx * 1.78)
radius = max(sz * 0.5 + hero_dist, sx * 0.5 + hero_dist * 0.92)
tgt_yup = (cx, y0 + span_y * (0.43 if floors == 1 else 0.48), cz + sz * (0.14 if mode == "hero_arc" else 0.0))
base_eye_y = (1.65 if floors == 1 else 2.25) if mode == "hero_arc" else (y0 + span_y * 0.95 + 2.4)

def _cam_pose(idx: int):
    t = 0.0 if n_frames <= 1 else float(idx) / float(n_frames - 1)
    if mode == "orbit_360":
        ang = math.radians(-35.0 + 360.0 * (float(idx) / float(n_frames)))
        r = radius * 1.04
        ey = base_eye_y + 0.65 * math.sin(2.0 * math.pi * t)
        lens = 28.0
    else:
        # Smooth ease-in-out architectural hero fly-by arc (-32 deg -> +40 deg across front facade)
        u = 0.5 - 0.5 * math.cos(math.pi * t)
        ang = math.radians(-32.0 + 72.0 * u)
        r = radius * (1.00 - 0.05 * math.sin(math.pi * u))
        ey = base_eye_y + (1.10 if floors == 1 else 1.80) * math.sin(math.pi * u)
        lens = 30.0
    pos = (cx + r * math.sin(ang), ey, cz + r * math.cos(ang))
    return pos, lens

# Clear any tall foreground trees inside the camera sweep corridor BEFORE persistent-data BVH lock
from mathutils import Vector as _Vec
_building_obj_names = set()
for _bcn in ("Sov_Structure", "Sov_Facade", "BIM_OpenBIM_Core", "Sov_Interior"):
    _bc = bpy.data.collections.get(_bcn)
    if _bc is not None:
        for _bo in _bc.all_objects:
            _building_obj_names.add(_bo.name)

hidden_trees = []
cam_pts = [_Vec(SC.to_b(*_cam_pose(k)[0])) for k in range(0, n_frames, max(1, n_frames // 10))]
tgt_b = _Vec(SC.to_b(*tgt_yup))
front_b_y = -(cz + sz * 0.5)
for obj in bpy.data.objects:
    if obj.type != "MESH" or obj.hide_render or not obj.data or obj.name in _building_obj_names:
        continue
    wcs = [obj.matrix_world @ _Vec(co) for co in obj.bound_box]
    h_m = max(v.z for v in wcs) - min(v.z for v in wcs)
    if h_m < 2.2:
        continue
    oc = sum(wcs, _Vec((0.0, 0.0, 0.0))) / 8.0
    # Never hide lush forest backdrop behind the building front plane (Blender +Y is rear, -Y is front)
    if oc.y > front_b_y + 1.2:
        continue
    obstructs = False
    for cp in cam_pts:
        if (oc - cp).length < 6.0:
            obstructs = True
            break
        seg = tgt_b - cp
        slen = seg.length
        if slen > 0.5:
            proj = max(0.0, min(1.0, (oc - cp).dot(seg) / (slen * slen)))
            if 0.02 < proj < 0.85:
                closest = cp + seg * proj
                if (oc.xy - closest.xy).length < 4.2:
                    obstructs = True
                    break
    if obstructs:
        obj.hide_render = True
        hidden_trees.append(obj.name)

os.makedirs(frames_dir, exist_ok=True)
t0 = time.monotonic()
frame_times = []
for i in range(n_frames):
    ft0 = time.monotonic()
    pos_yup, lens_mm = _cam_pose(i)
    SC.point_camera(cam_obj, pos_yup, tgt_yup, lens_mm=lens_mm, shift_y=0.03, use_dof=False)
    sc.render.filepath = os.path.join(frames_dir, f"frame_{i:04d}.png")
    bpy.ops.render.render(write_still=True)
    frame_times.append(round(time.monotonic() - ft0, 2))

total_render_s = round(time.monotonic() - t0, 2)
with open(meta_path, "w", encoding="utf-8") as mf:
    json.dump({
        "ok": True,
        "backend": backend,
        "mode": mode,
        "rendered_frames": n_frames,
        "total_render_s": total_render_s,
        "avg_frame_s": round(sum(frame_times) / max(1, len(frame_times)), 2),
        "hidden_obstructing_trees": sorted(set(hidden_trees)),
    }, mf, ensure_ascii=False, indent=2)
print("TURNTABLE_RENDER_OK:" + json.dumps({"backend": backend, "frames": n_frames, "render_s": total_render_s}))
'''


def export_architectural_3d_turntable_video(
    project_dir: str,
    rev: str = "rev1",
    *,
    mode: str = "hero_arc",
    frames: int = 30,
    fps: int = 24,
    samples: int = 12,
    width: int = 960,
    height: int = 540,
    lighting: str = "auto",
    out_path: str | None = None,
) -> dict[str, Any]:
    """Render a real Blender 4.2 Cycles OPTIX 3D camera turntable/fly-by MP4 from `scene.blend`."""
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("Không tìm thấy `ffmpeg` trên máy chủ để đóng gói video 3D.")

    blender = shutil.which("blender") or "/home/pi/.local/bin/blender"
    if not blender or not os.path.isfile(blender):
        raise RuntimeError("Không tìm thấy Blender 4.2 trên máy chủ để quay video 3D Cycles.")

    rdir = os.path.abspath(E.rev_dir(os.path.abspath(project_dir), rev))
    bpath = S3D.resolve_blend_path(os.path.abspath(project_dir), rev)
    sdir = os.path.dirname(bpath)

    # Ensure scene_core.py is synced and present beside scene.blend
    sc_path = os.path.join(sdir, "scene_core.py")
    if not os.path.isfile(sc_path):
        from . import sovereign_agent_studio as SAS
        with open(sc_path, "w", encoding="utf-8") as sf:
            sf.write(SAS._SCENE_CORE_SRC)

    mode_clean = "orbit_360" if str(mode or "").strip().lower() in {"orbit_360", "360", "orbit"} else "hero_arc"
    n_frames = max(8, min(90, int(frames)))
    fps_out = max(18, min(60, int(fps)))
    samples_i = max(4, min(64, int(samples)))
    w_i = max(480, int(width) - (int(width) % 2))
    h_i = max(270, int(height) - (int(height) % 2))
    src_fps = max(4, min(12, int(round(n_frames / 5.0))))

    target = os.path.abspath(
        out_path or os.path.join(rdir, "sovereign_studio", "renders", "05_Video_3D_Turntable_Kien_Truc.mp4")
    )
    os.makedirs(os.path.dirname(target), exist_ok=True)

    t_start = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="aa_3d_turntable_") as td:
        frames_dir = os.path.join(td, "frames")
        py_p = os.path.join(td, "render_turntable.py")
        meta_p = os.path.join(td, "meta.json")
        with open(py_p, "w", encoding="utf-8") as f:
            f.write(_TURNTABLE_BLENDER_SCRIPT)

        b_cmd = [
            blender, "-b", "--factory-startup", bpath,
            "--python", py_p, "--",
            frames_dir, meta_p, mode_clean, str(n_frames), str(samples_i), str(w_i), str(h_i), str(lighting or "auto"),
        ]
        b_proc = subprocess.run(b_cmd, capture_output=True, text=True, timeout=420, **NOWIN)
        if b_proc.returncode != 0 or not os.path.isfile(meta_p):
            err_tail = ((b_proc.stdout or "") + "\n" + (b_proc.stderr or ""))[-600:]
            raise RuntimeError(f"Quay khung hình 3D Cycles thất bại (rc={b_proc.returncode}): {err_tail}")

        with open(meta_p, encoding="utf-8") as mf:
            meta = json.load(mf)

        pattern = os.path.join(frames_dir, "frame_%04d.png")
        vf = f"minterpolate=fps={fps_out}:mi_mode=mci:mc_mode=aobmc:me_mode=bidir:vsbmc=1,scale={w_i}:{h_i},setsar=1,format=yuv420p"
        ff_cmd = [
            ffmpeg, "-y", "-v", "error",
            "-framerate", str(src_fps),
            "-i", pattern,
            "-vf", vf,
            "-c:v", "libx264", "-preset", "fast", "-crf", "19",
            "-pix_fmt", "yuv420p", "-movflags", "+faststart",
            target,
        ]
        ff_proc = subprocess.run(ff_cmd, capture_output=True, text=True, timeout=120, **NOWIN)
        if ff_proc.returncode != 0 or not os.path.isfile(target) or os.path.getsize(target) < 4096:
            # Fallback direct fps conversion without minterpolate
            fb_cmd = [
                ffmpeg, "-y", "-v", "error",
                "-framerate", str(src_fps),
                "-i", pattern,
                "-r", str(fps_out),
                "-c:v", "libx264", "-preset", "fast", "-crf", "19",
                "-pix_fmt", "yuv420p", "-movflags", "+faststart",
                target,
            ]
            ff_proc = subprocess.run(fb_cmd, capture_output=True, text=True, timeout=120, **NOWIN)
            if ff_proc.returncode != 0 or not os.path.isfile(target) or os.path.getsize(target) < 4096:
                raise RuntimeError(f"Đóng gói video 3D MP4 thất bại (rc={ff_proc.returncode}): {(ff_proc.stderr or '')[-400:]}")

    fsize = os.path.getsize(target)
    total_wall_s = round(time.monotonic() - t_start, 2)
    duration_s = round(float(n_frames) / float(src_fps), 2)
    return {
        "ok": True,
        "video_path": target,
        "file_name": os.path.basename(target),
        "size_bytes": int(fsize),
        "size_mb": round(fsize / (1024 * 1024), 2),
        "mode": mode_clean,
        "lighting": lighting,
        "rendered_frames": n_frames,
        "src_fps": src_fps,
        "fps": fps_out,
        "samples": samples_i,
        "duration_s": duration_s,
        "resolution": f"{w_i}x{h_i}",
        "backend": meta.get("backend"),
        "render_s": meta.get("total_render_s"),
        "avg_frame_s": meta.get("avg_frame_s"),
        "total_wall_s": total_wall_s,
        "hidden_obstructing_trees": meta.get("hidden_obstructing_trees") or [],
    }
