"""Introduction film of a revision (`cadfabric arch cinematic`).

How a visualisation studio makes one, done by the machine with the same scene as the stills:
  * each shot is a slow camera move (slider, orbit, crane, pan) that lands on the framing of a finished still, so the
    film shows the design the stills were checked on (archviz_rules.cinematic.shots, data);
  * Cycles path tracing at 1080p with motion blur and depth of field, then compositor finishing (lamp glow, vignette);
  * ffmpeg cuts: crossfades, a title on the opening shot, H.264 for any player.
The AI photoreal pass of the stills is NOT applied: frame-by-frame diffusion flickers.
`preview=True` renders one frame per shot: a storyboard to check framing, and the measured seconds per frame.
"""
from ... import tunables as _tn
import glob, json, os, shutil, subprocess, tempfile, time

from ...cq_backend import NOWIN
from .. import engine as arch_engine
from . import director, registry


def _hdri_paths(approved_reg: dict) -> dict:
    blender_bin = arch_engine._resolve_blender()
    vd = sorted(glob.glob(os.path.join(os.path.dirname(os.path.realpath(blender_bin)), "[0-9]*.[0-9]*", "datafiles", "studiolights", "world")))
    wd = vd[-1] if vd else ""
    return {"daylight": (approved_reg.get("hdri_daylight_clear") or {}).get("entry_file") or os.path.join(wd, "courtyard.exr"),
            "golden_hour": (approved_reg.get("hdri_golden_sunset") or {}).get("entry_file") or os.path.join(wd, "sunset.exr"),
            "blue_hour": (approved_reg.get("hdri_blue_hour_dusk") or {}).get("entry_file") or os.path.join(wd, "night.exr")}


def blender_job(project_dir: str, rev: str, cfg: dict = None) -> dict:
    """The job the last ArchViz run gave Blender (archviz/scene/archviz_job.json). Older revisions without it: rebuilt
    from the same inputs the ArchViz run uses, offline and without any model call (art direction is not in the job)."""
    rdir = arch_engine.rev_dir(project_dir, rev)
    saved = os.path.join(rdir, "archviz", "scene", "archviz_job.json")
    if os.path.isfile(saved):
        with open(saved, encoding="utf-8") as f:
            return json.load(f)
    from ... import config as _cf
    from ..lib_store import render_spec_extras
    from . import asset_search, look_target
    cfg = cfg or _cf.load()
    spec, _ = arch_engine.load_spec(project_dir, rev)
    av_rules = look_target.inject_look_zones(director.load_archviz_rules(spec), project_dir)
    reg = registry.load_approved_registry(cfg, allow_redistribution_only=False)
    reg = {a: r for a, r in reg.items() if r.get("commercial_render") and (r.get("redistribute_model") or r.get("kind") == "model_3d")}
    return {
        "spec": dict(spec, **render_spec_extras(spec)),
        "archviz_dir": os.path.join(rdir, "archviz"),
        "samples": 128,
        "material_mapping": director.build_material_mapping(reg),
        "scene_manifest": director.compose_archviz_scene_manifest(spec, reg, seed=42, choices=asset_search.load_choices(project_dir)),
        "hdri_paths": _hdri_paths(reg),
        "shots": [],
        "archviz_rules": av_rules,
        "placeholder_candidates": director.placeholder_candidates(reg, av_rules),
        "render_only_asset_ids": sorted(a for a, r in reg.items() if not r.get("redistribute_model")),
        "glb_strip_asset_ids": [],
    }


def plan(job: dict, override: dict = None) -> dict:
    p = json.loads(json.dumps((job.get("archviz_rules") or {}).get("cinematic") or {}))
    for k, v in (override or {}).items():
        p[k] = v
    if not p.get("shots"):
        raise ValueError("archviz_rules.cinematic.shots trống: không có cảnh quay nào")
    return p


def _font(name: str) -> str:
    try:
        return subprocess.run(["fc-match", "-f", "%{file}", name], capture_output=True, text=True, timeout=_tn.get("arch.archviz.cinematic.font.timeout_s"), **NOWIN).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def encode(frames_dir: str, shots: list, out_mp4: str, p: dict, title: str = "", subtitle: str = "") -> dict:
    """Shot clips -> one film with crossfades; title over the opening shot. Returns what was encoded."""
    ff = shutil.which("ffmpeg")
    if not ff:
        raise RuntimeError("không có ffmpeg")
    fps, crf, xf = int(p.get("fps") or 24), int(p.get("crf") or 17), float(p.get("crossfade_s") or 0.0)
    clips, durs = [], []
    with tempfile.TemporaryDirectory(prefix="cf-cine-") as td:
        for s in shots:
            files = sorted(glob.glob(os.path.join(frames_dir, f"{s['id']}_*.png")))
            if len(files) < max(2, int(s.get("frames") or 0)):
                continue                                           # a shot not fully rendered is left out, not cut short
            c = os.path.join(td, f"{s['id']}.mp4")
            subprocess.run([ff, "-y", "-loglevel", "error", "-framerate", str(fps), "-i", os.path.join(frames_dir, f"{s['id']}_%04d.png"),
                            "-c:v", "libx264", "-crf", str(crf), "-preset", "slow", "-pix_fmt", "yuv420p", c], check=True, timeout=_tn.get("arch.archviz.cinematic.encode.timeout_s"), **NOWIN)
            clips.append(c)
            durs.append(len(files) / fps)
        if not clips:
            raise RuntimeError("chưa có cảnh quay nào render đủ khung hình")
        args = [ff, "-y", "-loglevel", "error"]
        for c in clips:
            args += ["-i", c]
        fc, last, t = [], "[0:v]", durs[0]
        for i in range(1, len(clips)):
            f = min(xf, durs[i - 1] / 3, durs[i] / 3)
            nxt = f"[x{i}]"
            fc.append(f"{last}[{i}:v]xfade=transition=fade:duration={f:.3f}:offset={t - f:.3f}{nxt}")
            last, t = nxt, t + durs[i] - f
        tt = p.get("title") or {}
        if tt.get("enabled", True) and title:
            font = _font(str(tt.get("font") or "DejaVu Sans:bold"))
            tf, sf = os.path.join(td, "t.txt"), os.path.join(td, "s.txt")
            with open(tf, "w", encoding="utf-8") as f:
                f.write(title)
            with open(sf, "w", encoding="utf-8") as f:
                f.write(subtitle or "")
            d = float(tt.get("seconds") or 3.5)
            alpha = f"if(lt(t,0.6),t/0.6,if(lt(t,{d - 0.6:.2f}),1,max(0,({d:.2f}-t)/0.6)))"
            ff_font = f"fontfile='{font}':" if font else ""
            fc.append(f"{last}drawtext={ff_font}textfile='{tf}':fontcolor=white:fontsize=h/13:x=(w-text_w)/2:y=h*0.40:"
                      f"shadowcolor=black@0.6:shadowx=3:shadowy=3:alpha='{alpha}':enable='lt(t,{d:.2f})'[tt]")
            last = "[tt]"
            if subtitle:
                fc.append(f"{last}drawtext={ff_font}textfile='{sf}':fontcolor=white:fontsize=h/30:x=(w-text_w)/2:y=h*0.40+h/10:"
                          f"shadowcolor=black@0.6:shadowx=2:shadowy=2:alpha='{alpha}':enable='lt(t,{d:.2f})'[ts]")
                last = "[ts]"
        if fc:
            args += ["-filter_complex", ";".join(fc), "-map", last]
        args += ["-c:v", "libx264", "-crf", str(crf), "-preset", "slow", "-pix_fmt", "yuv420p", "-movflags", "+faststart", out_mp4]
        subprocess.run(args, check=True, timeout=_tn.get("arch.archviz.cinematic.encode.timeout_s"), **NOWIN)
    return {"mp4": out_mp4, "shots": len(clips), "seconds": round(t, 2)}


def render(project_dir: str, rev: str, preview: bool = False, override: dict = None, cfg: dict = None, log=print) -> dict:
    job = blender_job(project_dir, rev, cfg)
    p = plan(job, override)
    vdir = os.path.join(job["archviz_dir"], "video")
    frames_dir = os.path.join(vdir, "cinematic_preview" if preview else "cinematic_frames")
    p["frames_dir"] = frames_dir
    if preview:
        p.setdefault("preview_frames", [0.5])
    job = dict(job, cinematic=p, shots=[])
    blender_bin = arch_engine._resolve_blender()
    script = os.path.join(os.path.dirname(os.path.abspath(__file__)), "blender_archviz.py")
    from ...proc import oom_first
    t0 = time.time()
    with tempfile.TemporaryDirectory(prefix="cf-cine-job-") as td:
        jp, op = os.path.join(td, "job.json"), os.path.join(td, "out.json")
        with open(jp, "w", encoding="utf-8") as f:
            json.dump(job, f, ensure_ascii=False)
        r = subprocess.run(oom_first([blender_bin, "--background", "--python", script, "--", jp, op]),
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=float(p.get("timeout_h") or 30) * 3600, **NOWIN)
        if not os.path.isfile(op):
            raise RuntimeError(f"Blender dừng (rc={r.returncode}):\n{(r.stdout or '')[-2000:]}")
        with open(op, encoding="utf-8") as f:
            res = (json.load(f) or {}).get("cinematic") or {}
    res["wall_seconds"] = round(time.time() - t0, 1)
    spf = res.get("sec_per_frame") or []
    if spf:
        res["measured_sec_per_frame"] = round(sum(spf) / len(spf), 1)
        total = sum(int(s.get("frames") or 0) for s in res.get("shots") or [])
        res["full_film_frames"] = total
    with open(os.path.join(frames_dir, "result.json"), "w", encoding="utf-8") as f:
        json.dump({k: v for k, v in res.items() if k != "poses"}, f, ensure_ascii=False, indent=1)
    if not preview:
        spec = job["spec"]
        name = os.path.basename(os.path.abspath(project_dir))
        out = os.path.join(vdir, f"Video_Gioi_Thieu_{name}_{rev}.mp4")
        tt = p.get("title") or {}
        res["film"] = encode(frames_dir, res.get("shots") or [], out, p,
                             title=str(spec.get(tt.get("text_from") or "signboard_text") or spec.get("name") or ""),
                             subtitle=str(spec.get(tt.get("subtitle_from") or "name") or ""))
    return res
