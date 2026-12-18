"""End-to-End Non-Destructive ArchViz Studio Pipeline & Packaging Orchestrator (`pipeline.py`).

Executes Milestones M0 -> M3 in one reproducible pipeline (`run_archviz_studio`):
  - M0 Baseline Audit: records SHA-256 of immutable `design.ifc`, `boq.xlsx`, DXFs & `issues.json`, plus baseline GLB texture/node stats.
  - M1/M2 Asset Sync, Qwen Art Direction (`$0` local worker), PBR Material Mapping, Scene Graph Composition & Headless Blender Render
    (Daylight `01..09` + Resort Twilight `Blue Hour 10..11` + `360°` Panorama + `FFmpeg` H.264 Walkthrough `MP4` + PBR `building_visual_web.glb`).
  - M3 Quantitative `G01..G10` Hard Gates, Before/After A/B Contact Sheet, External `Claude` 100-Pt Visual Critic, `usage.json`
    (`% Qwen vs % Claude`), and non-destructive `Ho_So_Ban_Giao_<rev>_ArchViz.zip` handover archive!
"""
from ... import tunables as _tn
import datetime
import glob
import json
import os
import shutil
import subprocess
import tempfile
import zipfile
from ... import config as _cf_config, viewers
from ...process_env import NOWIN
from .. import engine as arch_engine
from .. import flow_graph as _fg
from ..flow_record import recorded
from . import director, photoreal as photoreal_mod, qa, registry



def blender_timeout_s(project_dir: str = None) -> int:
    """Wall-clock limit for the Blender stills job: tunable `archviz.blender_timeout_s` (default, config, project, env)."""
    from ... import tunables
    return tunables.get("archviz.blender_timeout_s", project_dir)

def _collect_engineering_hashes(rdir: str) -> dict[str, str]:
    targets = {
        "design.ifc": os.path.join(rdir, "build", "design.ifc"),
        "boq.xlsx": os.path.join(rdir, "cost", "boq.xlsx"),
        "issues.json": os.path.join(rdir, "build", "issues.json"),
        "element_map.json": os.path.join(rdir, "build", "element_map.json"),
        "Ho_So_Ban_Ve_Kien_Truc_A3.pdf": os.path.join(rdir, "drawings", "Ho_So_Ban_Ve_Kien_Truc_A3.pdf"),
        "Ho_So_Ban_Ve_Dien_Nuoc_MEP_A3.pdf": os.path.join(rdir, "drawings", "Ho_So_Ban_Ve_Dien_Nuoc_MEP_A3.pdf"),
        "Ho_So_Ban_Ve_Ket_Cau_A3.pdf": os.path.join(rdir, "drawings", "Ho_So_Ban_Ve_Ket_Cau_A3.pdf"),
    }
    for dxf in sorted(glob.glob(os.path.join(rdir, "drawings", "*.dxf"))):
        targets[os.path.basename(dxf)] = dxf
    return {k: director.compute_file_sha256(p) for k, p in targets.items() if os.path.isfile(p)}


def _encode_mp4_walkthrough(frames_dir: str, out_mp4: str, fps: int = 18) -> str | None:
    ffmpeg_bin = shutil.which("ffmpeg")
    if not ffmpeg_bin or not os.path.isdir(frames_dir):
        return None
    pattern = os.path.join(frames_dir, "frame_%04d.png")
    if not os.path.isfile(os.path.join(frames_dir, "frame_0000.png")):
        return None
    os.makedirs(os.path.dirname(out_mp4), exist_ok=True)
    cmd = [
        ffmpeg_bin, "-y", "-framerate", str(fps), "-i", pattern,
        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "21", "-preset", "fast", out_mp4,
    ]
    r = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=_tn.get("arch.archviz.pipeline.encode_mp4_walkthrough.timeout_s"), **NOWIN)
    return out_mp4 if (r.returncode == 0 and os.path.isfile(out_mp4)) else None


def _reference_images(project_dir: str, rdir: str, fid_rules: dict) -> list:
    """Client reference photos (project inputs/ then revision inputs/), by glob patterns from archviz_rules.fidelity."""
    out = []
    for base in (project_dir, rdir):
        for pat in fid_rules.get("reference_globs") or []:
            for p in sorted(glob.glob(os.path.join(base, pat))):
                if p not in out:
                    out.append(p)
    return out


def parent_revision(rev_dir: str):
    """Revision this one was derived from (revision_log.json from_rev), or None."""
    try:
        with open(os.path.join(rev_dir, "revision_log.json"), encoding="utf-8") as f:
            return (json.load(f) or {}).get("from_rev") or None
    except (OSError, ValueError):
        return None


def _with_scene_override(spec_x: dict, scene_override: dict) -> dict:
    """Merge a scene_build_rules override (tuner candidate) into the spec's resolved `_scene_rules`."""
    if scene_override:
        spec_x["_scene_rules"] = director._deep_merge_rules(spec_x.get("_scene_rules") or {}, scene_override)
    return spec_x


@recorded("archviz", "rev3")
def run_archviz_studio(
    project_dir: str,
    rev: str = "rev3",
    samples: int = 64,
    seed: int = 42,
    sync_assets: bool = True,
    run_critic: bool = True,
    update_viewer_glb: bool = False,
    reuse_renders: bool = False,
    out_zip: str = None,
    shots: list = None,
    rules_override: dict = None,
    _repair_round: int = 0,
    photoreal: bool = None,
) -> dict:
    """`shots`: optional file-name prefixes (e.g. ["01_", "04_", "05_interior"]) = hero-slice mode (M1): only those
    stills, no panorama/video; delivery gate checks only what that scope produces.
    `update_viewer_glb` (opt-in): copy the ArchViz GLB/renders over the revision's own files (baseline kept as backup)."""
    cfg = _cf_config.load()
    rdir = arch_engine.rev_dir(project_dir, rev)
    spec, _ = arch_engine.load_spec(project_dir, rev)
    base_spec_snapshot = json.loads(json.dumps(spec))

    _fg.mark("baseline")
    # --- M0: BASELINE INVENTORY & IMMUTABLE ENGINEERING HASH SNAPSHOT ---
    pre_hashes = _collect_engineering_hashes(rdir)
    _iss_p = os.path.join(rdir, "build", "issues.json")
    pre_issues = json.load(open(_iss_p, encoding="utf-8")) if os.path.isfile(_iss_p) else None
    av_rules = director.load_archviz_rules(spec)
    # rules_override (tuner / sweeps): archviz_rules keys, plus optional "scene_build_rules" for the scene build
    scene_override = dict((rules_override or {}).get("scene_build_rules") or {})
    if rules_override:
        av_rules = director._deep_merge_rules(av_rules, {k: v for k, v in rules_override.items() if k != "scene_build_rules"})
    # approved client reference (inputs/reference/look_target.json) -> G12 colour zones the tuner can move toward
    from . import look_target as _look
    look_approved = _look.load_approved(project_dir)
    av_rules = _look.inject_look_zones(av_rules, project_dir)
    base_glb_path = os.path.join(rdir, "build", "building_visual_full.glb")
    if not os.path.isfile(base_glb_path):
        base_glb_path = os.path.join(rdir, "build", "building.glb")
    baseline_glb_info = qa.inspect_glb_binary(base_glb_path)

    archviz_dir = os.path.join(rdir, "archviz")
    reports_dir = os.path.join(archviz_dir, "reports")
    scene_dir = os.path.join(archviz_dir, "scene")
    assets_dir = os.path.join(archviz_dir, "assets")
    video_dir = os.path.join(archviz_dir, "video")
    for d in (reports_dir, scene_dir, assets_dir, video_dir):
        os.makedirs(d, exist_ok=True)

    # Preserve untouched copy of baseline renders & baseline GLB for honest Before/After A/B comparison!
    baseline_renders_backup = os.path.join(archviz_dir, "renders", "baseline_before")
    src_renders_dir = os.path.join(rdir, "renders")
    if os.path.isdir(src_renders_dir) and not os.path.isdir(baseline_renders_backup):
        os.makedirs(baseline_renders_backup, exist_ok=True)
        for fn in sorted(os.listdir(src_renders_dir)):
            if fn.endswith(".png"):
                shutil.copy2(os.path.join(src_renders_dir, fn), os.path.join(baseline_renders_backup, fn))

    baseline_report = {
        "project_id": spec.get("project_id"),
        "revision": rev,
        "timestamp_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "engineering_sha256": pre_hashes,
        "baseline_glb": baseline_glb_info,
    }
    with open(os.path.join(reports_dir, "baseline.json"), "w", encoding="utf-8") as fb:
        json.dump(baseline_report, fb, ensure_ascii=False, indent=2)

    # --- M1: SYNC VERIFIED CC0 ASSETS, QWEN ART DIRECTION & SCENE GRAPH COMPOSITION ---
    _fg.mark("sync_assets")
    sync_report = registry.sync_curated_cc0_assets(cfg) if sync_assets else {"skipped_sync": True}
    # Download before drawing: every furniture / plant / lamp type nobody chose for gets the best fitting real model
    # (asset_search.fixture_choice.auto_choose). Runs before the registry is read so new downloads are in this scene.
    _fg.mark("auto_choose")
    from . import asset_search as _as
    try:
        auto_choices = _as.auto_choose(project_dir, rev, cfg=cfg, online=bool(sync_assets)) if not _repair_round else {"skipped": "repair round"}
    except Exception as e:  # noqa: BLE001 - never stop the render over a catalog problem
        auto_choices = {"error": str(e)[:300]}
    # Then every category the data rules place (street trees / lamps, people, motorbikes) that still has no approved
    # model: find, filter (name / tag / real size) and import one (asset_search.category_fill).
    _fg.mark("auto_fill")
    try:
        fill_report = _as.auto_fill_categories(av_rules, spec.get("typology_id") or "", cfg=cfg, online=bool(sync_assets)) \
            if not _repair_round else {"skipped": "repair round"}
    except Exception as e:  # noqa: BLE001 - never stop the render over a catalog problem
        fill_report = {"error": str(e)[:300]}
    # Render-only licensed assets (vault, redistribute_model = false) may be rendered but are stripped from the
    # delivered GLB/.blend inside Blender (render_only_asset_ids).
    _fg.mark("compose_scene")
    approved_reg = registry.load_approved_registry(cfg, allow_redistribution_only=False)
    # Textures/HDRIs end up embedded in the GLB and cannot be stripped -> render-only applies to 3D models only.
    approved_reg = {a: r for a, r in approved_reg.items() if r.get("commercial_render") and (r.get("redistribute_model") or r.get("kind") == "model_3d")}
    render_only_ids = sorted(a for a, r in approved_reg.items() if not r.get("redistribute_model"))
    coverage = director.asset_coverage(approved_reg, av_rules)

    ledger = director.TokenUsageLedger()
    art_dir = director.generate_art_direction(spec, approved_reg, ledger=ledger, cfg=cfg, use_qwen_worker=True)
    mat_map = director.build_material_mapping(approved_reg)
    from . import asset_search
    scene_man = director.compose_archviz_scene_manifest(spec, approved_reg, seed=seed, choices=asset_search.load_choices(project_dir))

    with open(os.path.join(scene_dir, "art_direction.json"), "w", encoding="utf-8") as f:
        json.dump(art_dir, f, ensure_ascii=False, indent=2)
    with open(os.path.join(scene_dir, "material_mapping.json"), "w", encoding="utf-8") as f:
        json.dump(mat_map, f, ensure_ascii=False, indent=2)
    with open(os.path.join(scene_dir, "scene_manifest.json"), "w", encoding="utf-8") as f:
        json.dump(scene_man, f, ensure_ascii=False, indent=2)

    lic_md = registry.export_third_party_licenses_md(scene_man["used_asset_ids"], approved_reg)
    lic_md_path = os.path.join(assets_dir, "THIRD_PARTY_LICENSES.md")
    with open(lic_md_path, "w", encoding="utf-8") as f:
        f.write(lic_md)
    with open(os.path.join(assets_dir, "asset_manifest.json"), "w", encoding="utf-8") as f:
        json.dump({aid: approved_reg[aid] for aid in scene_man["used_asset_ids"] if aid in approved_reg}, f, ensure_ascii=False, indent=2)

    # Resolve HDRI paths (prefer downloaded Poly Haven CC0 HDRIs; fall back cleanly to Blender 4.2 built-in `.exr` studio worlds)
    blender_bin = arch_engine._resolve_blender()
    # Blender ships its data under a "<major>.<minor>" folder next to the binary (4.2, 5.3, ...): do not hard-code it.
    _bl_ver_dirs = sorted(glob.glob(os.path.join(os.path.dirname(os.path.realpath(blender_bin)), "[0-9]*.[0-9]*", "datafiles", "studiolights", "world")))
    bl_world_dir = _bl_ver_dirs[-1] if _bl_ver_dirs else os.path.join(os.path.dirname(blender_bin), "4.2", "datafiles", "studiolights", "world")
    hdri_paths = {
        "daylight": (approved_reg.get("hdri_daylight_clear") or {}).get("entry_file") or os.path.join(bl_world_dir, "courtyard.exr"),
        "golden_hour": (approved_reg.get("hdri_golden_sunset") or {}).get("entry_file") or os.path.join(bl_world_dir, "sunset.exr"),
        "blue_hour": (approved_reg.get("hdri_blue_hour_dusk") or {}).get("entry_file") or os.path.join(bl_world_dir, "night.exr"),
    }

    # BEFORE for iteration A/B: snapshot the previous full ArchViz run (renders + its critic panel) before overwriting.
    prev_dir = os.path.join(archviz_dir, "renders", "previous_run")
    old_finals = sorted(glob.glob(os.path.join(archviz_dir, "renders", "final", "*.png")))
    if old_finals and not shots and not reuse_renders and _repair_round == 0:
        shutil.rmtree(prev_dir, ignore_errors=True)
        os.makedirs(prev_dir, exist_ok=True)
        for fp in old_finals:
            shutil.copy2(fp, os.path.join(prev_dir, os.path.basename(fp)))
        try:
            with open(os.path.join(reports_dir, "critic_panel.json"), encoding="utf-8") as f:
                prev_panel = json.load(f)
            with open(os.path.join(prev_dir, "critic_panel.json"), "w", encoding="utf-8") as f:
                json.dump(prev_panel, f, ensure_ascii=False, indent=2)
        except (OSError, ValueError):
            pass

    _fg.mark("blender_render")
    # --- M2: HEADLESS BLENDER ARCHVIZ RENDER, 360° PANORAMA, WALKTHROUGH FRAMES & PBR WEB GLB (with idempotent resume support!) ---
    cached_web_glb = os.path.join(archviz_dir, "viewer", "building_visual_web.glb")
    cached_pano = os.path.join(archviz_dir, "panorama", "living_lounge_360.png")
    cached_mp4 = os.path.join(video_dir, "walkthrough_approach.mp4")
    cached_finals = sorted(glob.glob(os.path.join(archviz_dir, "renders", "final", "*.png")))
    if reuse_renders and os.path.isfile(cached_web_glb) and len(cached_finals) >= 5:
        bl_res = {
            "renders": cached_finals,
            "panorama_360": cached_pano if os.path.isfile(cached_pano) else "",
            "frames_dir": "",
            "blend": os.path.join(scene_dir, "architecture_studio_archviz.blend"),
            "web_glb": cached_web_glb,
            "pbr_stats": {"resumed_from_cache": True},
            "instancing_stats": {"resumed_from_cache": True},
        }
        mp4_path = cached_mp4 if os.path.isfile(cached_mp4) else None
    else:
        script_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "blender_archviz.py")
        with tempfile.TemporaryDirectory(prefix="cf-archviz-") as tmpd:
            job_json = os.path.join(tmpd, "archviz_job.json")
            out_json = os.path.join(tmpd, "archviz_out.json")
            with open(job_json, "w", encoding="utf-8") as fj:
                from ..lib_store import render_spec_extras
                json.dump({
                    "spec": _with_scene_override(dict(spec, **render_spec_extras(spec)), scene_override),
                    "archviz_dir": archviz_dir,
                    "samples": samples,
                    "material_mapping": mat_map,
                    "scene_manifest": scene_man,
                    "hdri_paths": hdri_paths,
                    "shots": list(shots or []),
                    "archviz_rules": av_rules,
                    "placeholder_candidates": director.placeholder_candidates(approved_reg, av_rules),
                    "render_only_asset_ids": render_only_ids,
                    "glb_strip_asset_ids": sorted(a for a, r in approved_reg.items()
                                                  if r.get("category") in set((av_rules.get("gates") or {}).get("glb_strip_categories") or [])),
                }, fj, ensure_ascii=False)
            try:   # the film (arch cinematic) is shot from the same scene inputs as these stills
                shutil.copy2(job_json, os.path.join(scene_dir, "archviz_job.json"))
            except OSError:
                pass
            cmd = [blender_bin, "--background", "--python", script_path, "--", job_json, out_json]
            from ...proc import oom_first
            tmo = blender_timeout_s(project_dir)
            try:
                r = subprocess.run(oom_first(cmd), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=tmo, **NOWIN)
            except subprocess.TimeoutExpired as e:
                raise RuntimeError(f"Blender ArchViz bị dừng sau {tmo} giây (quá giới hạn thời gian, KHÔNG phải lỗi dựng). "
                                   f"Tăng CADFABRIC_ARCHVIZ_TIMEOUT (giây) hoặc giảm --samples / số góc ảnh rồi chạy lại.") from e
            if not os.path.isfile(out_json):
                raise RuntimeError(f"Blender ArchViz engine failed (rc={r.returncode}):\n{(r.stdout or '')[-1500:]}")
            with open(out_json, encoding="utf-8") as fo:
                bl_res = json.load(fo)

        mp4_path = _encode_mp4_walkthrough(bl_res.get("frames_dir", ""), cached_mp4)
        shutil.rmtree(os.path.join(video_dir, "_frames"), ignore_errors=True)

    # Record what Blender actually placed (primitive-group replacements resolved against real geometry).
    scene_man["resolved_group_replacements"] = list(((bl_res.get("instancing_stats") or {}).get("group_replacements")) or [])
    ph_res = ((bl_res.get("instancing_stats") or {}).get("placeholders")) or {}
    scene_man["resolved_placeholders"] = list(ph_res.get("clusters") or [])
    scene_man["used_asset_ids"] = sorted(set(scene_man["used_asset_ids"])
                                         | {r["asset_id"] for r in scene_man["resolved_group_replacements"] if r.get("status") == "REPLACED"}
                                         | {r["asset_id"] for r in scene_man["resolved_placeholders"] if r.get("status") == "REPLACED"})
    with open(os.path.join(scene_dir, "scene_manifest.json"), "w", encoding="utf-8") as f:
        json.dump(scene_man, f, ensure_ascii=False, indent=2)
    with open(lic_md_path, "w", encoding="utf-8") as f:
        f.write(registry.export_third_party_licenses_md(scene_man["used_asset_ids"], approved_reg))
    with open(os.path.join(reports_dir, "asset_coverage.json"), "w", encoding="utf-8") as f:
        json.dump(coverage, f, ensure_ascii=False, indent=2)
    gap_reg = director.asset_gap_register(approved_reg, av_rules, coverage)
    with open(os.path.join(reports_dir, "asset_gaps.json"), "w", encoding="utf-8") as f:
        json.dump(gap_reg, f, ensure_ascii=False, indent=2)
    with open(os.path.join(reports_dir, "So_Thieu_Mau_3D.md"), "w", encoding="utf-8") as f:
        f.write(director.asset_gap_markdown(gap_reg, str(spec.get("project_id") or ""), rev))

    _fg.mark("photoreal")
    # --- M2.5: STAGE-2 GEOMETRY-LOCKED PHOTOREAL STUDIO PASS (`renders/cycles_truth/` -> `renders/photoreal_hero/` -> `renders/final/`) ---
    photoreal_res = photoreal_mod.run_photoreal_pass(
        archviz_dir=archviz_dir,
        spec=spec,
        rendered_files=list(bl_res.get("renders") or []),
        passes=bl_res.get("passes") or {},
        rules=av_rules,
        seed=seed,
        enabled=photoreal,
    )

    _fg.mark("postfx")
    # --- Post-fx (no AI; archviz_rules.postfx.shots maps a file-name prefix to a profile): graded copies go to
    #     renders/post/ so the delivered renders/final set and the gates are untouched. ---
    postfx_res = {"enabled": False}
    try:
        pfx = av_rules.get("postfx") or {}
        if pfx.get("enabled") and pfx.get("shots"):
            from . import postfx as _postfx
            final_d, post_d = os.path.join(archviz_dir, "renders", "final"), os.path.join(archviz_dir, "renders", "post")
            os.makedirs(post_d, exist_ok=True)
            done = []
            for fn in sorted(os.listdir(final_d)):
                prof = next((pr for pre, pr in pfx["shots"].items() if fn.startswith(pre)), None)
                if prof and fn.lower().endswith(".png"):
                    _postfx.process(os.path.join(final_d, fn), os.path.join(post_d, fn), (pfx.get("profiles") or {}).get(prof) or {})
                    done.append(fn)
            postfx_res = {"enabled": True, "files": done}
    except Exception as e:  # noqa: BLE001 - a grading problem never stops the delivery
        postfx_res = {"enabled": True, "error": str(e)[:300]}

    # Build Before/After A/B Contact Sheet comparing `baseline_before` vs `renders/final`!
    crit_rules = av_rules.get("critic") or {}
    before_srcs = {"baseline": (baseline_renders_backup if os.path.isdir(baseline_renders_backup) else src_renders_dir, "BASELINE"),
                   "previous_run": (prev_dir, "LẦN ARCHVIZ TRƯỚC")}
    parent_rev = parent_revision(rdir)
    if parent_rev:
        before_srcs["parent_run"] = (os.path.join(project_dir, "revisions", parent_rev, "archviz", "renders", "final"), f"ARCHVIZ {parent_rev}")
    ab_sheet, ab_before = None, None
    for key in crit_rules.get("ab_before") or ["baseline"]:
        bdir, blabel = before_srcs.get(key, (None, None))
        if bdir and os.path.isdir(bdir):
            ab_sheet = qa.build_before_after_contact_sheet(bdir, os.path.join(archviz_dir, "renders", "final"),
                                                           os.path.join(reports_dir, "before_after_comparison.png"), blabel)
            if ab_sheet:
                ab_before = key
                break

    _fg.mark("gates")
    # --- M3: VERIFY `G01..G10` HARD GATES, RUN EXTERNAL VISUAL CRITIC & WRITE `usage.json` ---
    post_hashes = _collect_engineering_hashes(rdir)
    post_spec, _ = arch_engine.load_spec(project_dir, rev)
    issues_path = os.path.join(rdir, "build", "issues.json")
    issues_data = json.load(open(issues_path, encoding="utf-8")) if os.path.isfile(issues_path) else {}
    archviz_glb_info = qa.inspect_glb_binary(bl_res["web_glb"])

    all_renders = list(bl_res.get("renders") or [])
    if bl_res.get("panorama_360") and os.path.isfile(bl_res["panorama_360"]):
        all_renders.append(bl_res["panorama_360"])

    qa_json_path = os.path.join(reports_dir, "qa_report.json")
    qa_md_path = os.path.join(reports_dir, "qa_report.md")
    usage_json_path = os.path.join(reports_dir, "usage.json")

    req_files = [
        os.path.join(scene_dir, "art_direction.json"),
        os.path.join(scene_dir, "scene_manifest.json"),
        os.path.join(scene_dir, "material_mapping.json"),
        lic_md_path,
        bl_res["web_glb"],
    ]
    if not shots:
        req_files.append(bl_res.get("panorama_360") or "")
    if not shots:
        req_files.append(mp4_path or os.path.join(video_dir, "walkthrough_approach.mp4"))
    if ab_sheet:
        req_files.append(ab_sheet)

    gates_res = qa.evaluate_g01_to_g10_gates(
        pre_hashes=pre_hashes,
        post_hashes=post_hashes,
        base_spec=base_spec_snapshot,
        post_spec=post_spec,
        issues_data=issues_data,
        scene_manifest=scene_man,
        approved_reg=approved_reg,
        baseline_glb_info=baseline_glb_info,
        archviz_glb_info=archviz_glb_info,
        render_files=all_renders,
        required_delivery_files=req_files,
        pre_issues_data=pre_issues,
        rules=(director._deep_merge_rules(av_rules, {"gates": {"min_render_files": len(shots)}}) if shots else av_rules),
        render_only_stripped=("render_only_stripped_objects" in (bl_res.get("instancing_stats") or {})),
    )

    # G11 (deterministic): placeholder leak + painted facade chroma measured on ray-cast masks.
    final_dir = os.path.join(archviz_dir, "renders", "final")
    fid_rules = av_rules.get("fidelity") or {}
    paint_rows = qa.measure_paint_fidelity({s: [z for z in zs if z.get("source", "cladding") == "cladding"] for s, zs in (bl_res.get("paint_masks") or {}).items()},
                                           final_dir, dict(fid_rules.get("paint_check") or {}, evidence_dir=reports_dir))
    g11 = qa.evaluate_g11_fidelity(bl_res.get("instancing_stats") or {}, paint_rows, av_rules)
    gates_res = qa.append_gate(gates_res, g11)
    # G12 (deterministic): frame composition + scene colour zones from the typology scene recipe (data).
    sck = av_rules.get("scene_checks") or {}
    scene_color_rows = qa.measure_paint_fidelity({s: [z for z in zs if z.get("source") == "scene"] for s, zs in (bl_res.get("paint_masks") or {}).items()},
                                                 final_dir, dict(fid_rules.get("paint_check") or {}, min_samples=sck.get("min_samples", 30),
                                                                 evidence_dir=reports_dir))
    g12 = qa.evaluate_g12_scene(bl_res.get("scene_frames") or {}, scene_color_rows, sck, final_dir, reports_dir)
    gates_res = qa.append_gate(gates_res, g12)
    if bl_res.get("look_probe"):
        with open(os.path.join(reports_dir, "look_probe.json"), "w", encoding="utf-8") as f_lp:
            json.dump(bl_res["look_probe"], f_lp, ensure_ascii=False)
    gates_res = qa.append_gate(gates_res, qa.evaluate_g13_design_furniture(scene_man.get("resolved_group_replacements") or [], av_rules))
    from ..lib_store import load_catalog as _lc_g14
    gates_res = qa.append_gate(gates_res, qa.evaluate_g14_model_consistency(
        post_spec, _lc_g14()["items"], (bl_res.get("instancing_stats") or {}).get("model_inventory")))
    g15 = qa.evaluate_g15_photoreal_edge_lock(photoreal_res, av_rules)
    gates_res = qa.append_gate(gates_res, g15)
    gates_res = qa.append_gate(gates_res, _look.evaluate_g16_look(scene_color_rows, av_rules.get("look_target") or {}, look_approved))

    # One bounded Auto-Repair round: G11 failure codes -> rule overrides (data) -> re-render the hero slice only.
    repair_rec = None
    ar = av_rules.get("auto_repair") or {}
    if g11["status"] == "FAIL" and ar.get("enabled") and _repair_round < int(ar.get("max_rounds", 1)):
        codes = sorted({str(i).split(":", 1)[0] for i in g11["issues"]} & set((ar.get("actions") or {}).keys()))
        if codes:
            ovr = dict(rules_override or {})
            for c in codes:
                ovr = director._deep_merge_rules(ovr, ar["actions"][c])
            tmp_zip = os.path.join(tempfile.gettempdir(), f"cf-archviz-repair-{os.getpid()}.zip")
            try:
                rep_res = run_archviz_studio(project_dir, rev=rev, samples=samples, seed=seed, sync_assets=False, run_critic=False,
                                             update_viewer_glb=False, out_zip=tmp_zip, shots=list(ar.get("shots") or ["01_"]),
                                             rules_override=ovr, _repair_round=_repair_round + 1, photoreal=photoreal)
                g11_after = next((g for g in rep_res["gates"]["gates"] if g["gate"] == "G11_reference_and_cladding_fidelity"), None)
                repair_rec = {"trigger_codes": codes, "trigger_issues": g11["issues"], "rules_override": ovr,
                              "shots": list(ar.get("shots") or ["01_"]), "g11_after": g11_after}
                if g11_after is not None:
                    g11_after = dict(g11_after, summary="[sau 1 vòng tự sửa] " + g11_after["summary"], auto_repaired_from=g11["issues"])
                    gates_res = qa.append_gate({"gates": [g for g in gates_res["gates"] if g["gate"] != g11["gate"]]}, g11_after)
                ab_sheet = qa.build_before_after_contact_sheet(
                    baseline_renders_backup if os.path.isdir(baseline_renders_backup) else src_renders_dir,
                    final_dir, os.path.join(reports_dir, "before_after_comparison.png")) or ab_sheet
            except Exception as exc:  # noqa: BLE001 - repair is best effort; the failing gate stays FAIL
                repair_rec = {"trigger_codes": codes, "error": str(exc)[:300]}
            finally:
                if os.path.isfile(tmp_zip):
                    os.remove(tmp_zip)

    blue_hero = next((p for p in all_renders if "10_blue_hour" in os.path.basename(p)), all_renders[0] if all_renders else "")
    stair_hero = next((p for p in all_renders if "09_interior" in os.path.basename(p) or "05_interior" in os.path.basename(p)), "")
    measured = {
        "paint_and_cladding": [{k: r.get(k) for k in ("zone_id", "shot", "mean_hex", "albedo_hex", "delta_c", "status")} for r in paint_rows],
        "scene_frame_share": [{k: r.get(k) for k in ("shot", "class", "share", "status")} for r in g12.get("frame") or [] if r.get("class")],
        "scene_colors": [{k: r.get(k) for k in ("zone_id", "shot", "mean_hex", "albedo_hex", "delta_c", "delta_l", "status")} for r in scene_color_rows],
    }
    prev_panel = None
    try:
        with open(os.path.join(prev_dir, "critic_panel.json"), encoding="utf-8") as f:
            prev_panel = json.load(f)
    except (OSError, ValueError):
        pass
    if run_critic:
        runs = []
        for _i in range(max(1, int(crit_rules.get("runs", 1)))):
            runs.append(qa.run_visual_critic_100pt(spec, ab_sheet or "", blue_hero, stair_hero, gates_res, ledger=ledger, cfg=cfg,
                                                   reference_paths=_reference_images(project_dir, rdir, fid_rules),
                                                   facade_path=next((p for p in all_renders if os.path.basename(p).startswith("01_")), ""),
                                                   cladding=bl_res.get("cladding_zones") or [], audit=bool(fid_rules.get("critic_audit")),
                                                   measured=measured))
        critic_res = qa.aggregate_critic_panel(runs, float(crit_rules.get("target_score_100", 85)), prev_panel,
                                                  min_delta=float(crit_rules.get("min_significant_delta", 0)))
        critic_res["ab_before"] = ab_before
        if (critic_res.get("panel") or {}).get("scored"):
            with open(os.path.join(reports_dir, "critic_panel.json"), "w", encoding="utf-8") as f:
                json.dump(critic_res["panel"], f, ensure_ascii=False, indent=2)
    else:
        critic_res = {"skipped": True}

    from .. import practice_learning
    practice_learning.log_event(project_dir, "archviz", {
        "rev": rev, "scope": list(shots or []) or "all",
        "failed_gates": practice_learning.gate_failures(gates_res["gates"]),
        "unknown_gates": [g["gate"] for g in gates_res["gates"] if g.get("status") == "UNKNOWN"],
        "critic_total": critic_res.get("total_score_100"), "critic_breakdown": critic_res.get("rubric_breakdown"),
        "critic_limitations": (critic_res.get("remaining_limitations_vi") or [])[:8],
        "asset_blocked": coverage["blocked"],
    })
    usage_summary = ledger.summary()
    with open(usage_json_path, "w", encoding="utf-8") as fu:
        json.dump(usage_summary, fu, ensure_ascii=False, indent=2)
    with open(os.path.join(rdir, "usage.json"), "w", encoding="utf-8") as fu2:
        json.dump(usage_summary, fu2, ensure_ascii=False, indent=2)

    qa_full = {
        "project_id": spec.get("project_id"),
        "revision": rev,
        "gates": gates_res,
        "asset_coverage": coverage,
        "asset_gaps": gap_reg["blocked"],
        "baseline_glb": baseline_glb_info,
        "archviz_glb": archviz_glb_info,
        "pbr_stats": bl_res.get("pbr_stats"),
        "instancing_stats": bl_res.get("instancing_stats"),
        "visual_critic_100pt": critic_res,
        "paint_fidelity": paint_rows,
        "scene_g12": {k: g12.get(k) for k in ("status", "summary", "frame", "scene_colors", "warnings")},
        "photoreal": photoreal_res,
        "auto_repair": repair_rec,
        "token_usage": usage_summary,
    }
    try:  # measured, fixed-formula score (the critic is an opinion; see health.py)
        from . import health
        from .. import dashboard as _D
        qa_full["health_score"] = health.score(qa_full, _D.asset_slots(project_dir, rev, cfg).get("fixtures"), av_rules)
    except Exception as e:  # noqa: BLE001 - a scoring problem never loses the render
        qa_full["health_score"] = {"score": None, "error": str(e)[:300]}
    with open(qa_json_path, "w", encoding="utf-8") as fq:
        json.dump(qa_full, fq, ensure_ascii=False, indent=2)
    hsr = qa_full["health_score"]

    md_lines = [
        f"# ARCHVIZ QA & HARD GATE REPORT (`{rev}`)",
        "",
        f"- **Phạm vi:** {'hero slice ' + ', '.join(shots) + ' (không panorama/video)' if shots else 'bộ đầy đủ'}",
        f"- **Hard Gates (`G01..G{gates_res['total']:02d}`):** PASS {gates_res['passed']} · FAIL {gates_res['failed']} · UNKNOWN {gates_res['unknown']} / {gates_res['total']}",
        f"- **GLB PBR Upgrade:** `{baseline_glb_info.get('textures_count', 0)}` textures → **`{archviz_glb_info.get('textures_count', 0)}` PBR textures / `{archviz_glb_info.get('images_count', 0)}` embedded images** (`{archviz_glb_info.get('size_mb')} MB`)",
        (f"- **Điểm đo (công thức cố định):** **{hsr['score']}/100** — {hsr['formula']}"
         + (f"; chưa kiểm: {', '.join(hsr['not_checked'])}" if hsr.get("not_checked") else "")) if hsr.get("score") is not None
        else f"- **Điểm đo:** không tính được ({hsr.get('error')})",
        f"- **Nhận xét AI, tham khảo (dao động giữa các lượt đến ~7 điểm) — External Visual Critic (`{critic_res.get('reviewer_model', 'N/A')}`):** **`{critic_res.get('total_score_100', 'N/A')}/100`** (mục tiêu {critic_res.get('target_score_100', 'N/A')}; đạt: {critic_res.get('meets_target', False)}; điểm có ý nghĩa: {critic_res.get('score_meaningful', 'N/A')})",
        (f"- **Hội đồng critic:** {(critic_res.get('panel') or {}).get('runs')} lần chấm, điểm {(critic_res.get('panel') or {}).get('totals')}, "
         f"trung vị {(critic_res.get('panel') or {}).get('median')}, dao động {(critic_res.get('panel') or {}).get('spread')}"
         + (f"; so lần trước {critic_res['panel'].get('previous_median')}: {critic_res['panel'].get('delta_vs_previous'):+} "
            f"({'vượt dải nhiễu' if critic_res['panel'].get('significant') else 'trong dải nhiễu'})"
            if (critic_res.get('panel') or {}).get('delta_vs_previous') is not None else "")
         + f"; ảnh BEFORE: {critic_res.get('ab_before') or 'không có'}") if critic_res.get("panel") else "- Hội đồng critic: không chạy",
        f"- **Thư viện asset MVP thiếu (BLOCKED):** {', '.join(coverage['blocked']) or 'không'}",
        f"- **Stage-2 Photoreal Lock (`G15`):** {g15.get('summary', 'không chạy')}",
        f"- **Thay khối primitive bằng mẫu thật:** {sum(1 for r in scene_man['resolved_group_replacements'] if r.get('status') == 'REPLACED')} thay · {sum(1 for r in scene_man['resolved_group_replacements'] if r.get('status') != 'REPLACED')} giữ placeholder",
        f"- **Token Split (`Qwen Local Worker` vs `External Advisor`):** **`Qwen = {usage_summary['qwen_token_share_pct']}%` (`{usage_summary['qwen_local_tokens']:,}` tok)** · External = `{usage_summary['external_token_share_pct']}%` (`{usage_summary['external_advisor_tokens']:,}` tok)",
        "",
        f"## Bảng Kiểm định {gates_res['total']} Cổng Cứng",
        "| Gate | Kết quả | Chi tiết đo đạc |",
        "| :--- | :---: | :--- |",
    ]
    for g in gates_res["gates"]:
        md_lines.append(f"| `{g['gate']}` | **{g.get('status', 'PASS' if g['ok'] else 'FAIL')}** | {g['summary']} |")
    with open(qa_md_path, "w", encoding="utf-8") as fm:
        fm.write("\n".join(md_lines) + "\n")

    # Refresh 8-Stage Architectural Scorecard so `S8` reflects final ArchViz PBR + Critic + Gate metrics
    scorecard_files = []
    try:
        sc_out = arch_engine.generate_project_scorecard(project_dir, rev=rev)
        for p_sc in (sc_out.get("json_path"), sc_out.get("markdown_path")):
            if p_sc and os.path.isfile(p_sc):
                scorecard_files.append(p_sc)
    except Exception:
        pass

    # Optionally update live viewer GLB & renders in `rdir` AFTER `G01` verified engineering immutability!
    if update_viewer_glb and os.path.isfile(bl_res["web_glb"]):
        # Keep baseline GLB backed up as `building_visual_baseline.glb`
        orig_glb = os.path.join(rdir, "build", "building_visual_full.glb")
        bak_glb = os.path.join(rdir, "build", "building_visual_baseline.glb")
        if os.path.isfile(orig_glb) and not os.path.isfile(bak_glb):
            shutil.copy2(orig_glb, bak_glb)
        shutil.copy2(bl_res["web_glb"], orig_glb)
        os.makedirs(src_renders_dir, exist_ok=True)
        for rf in bl_res.get("renders") or []:
            if os.path.isfile(rf):
                shutil.copy2(rf, os.path.join(src_renders_dir, os.path.basename(rf)))

    # --- PACKAGE `Ho_So_Ban_Giao_<rev>_ArchViz.zip` (Section 17 folder structure!) ---
    _fg.mark("package")
    zip_out = out_zip or os.path.join(project_dir, f"Ho_So_Ban_Giao_{rev}_ArchViz.zip")
    manifest_entries = []
    with zipfile.ZipFile(zip_out, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        def _zadd(src_p: str, arc_p: str, role_tag: str):
            if not os.path.isfile(src_p):
                return
            zf.write(src_p, arc_p)
            manifest_entries.append({
                "archive_path": arc_p,
                "size_bytes": os.path.getsize(src_p),
                "sha256": director.compute_file_sha256(src_p),
                "role": role_tag,
            })

        # 01..06 Immutable baseline technical folders
        _zadd(os.path.join(rdir, "drawings", "Ho_So_Ban_Ve_Kien_Truc_A3.pdf"), "01_Ban_Ve_PDF_A3/Ho_So_Ban_Ve_Kien_Truc_A3.pdf", "ENGINEERING")
        _zadd(os.path.join(rdir, "drawings", "Ho_So_Ban_Ve_Dien_Nuoc_MEP_A3.pdf"), "01_Ban_Ve_PDF_A3/Ho_So_Ban_Ve_Dien_Nuoc_MEP_A3.pdf", "ENGINEERING")
        _zadd(os.path.join(rdir, "drawings", "Ho_So_Ban_Ve_Ket_Cau_A3.pdf"), "01_Ban_Ve_PDF_A3/Ho_So_Ban_Ve_Ket_Cau_A3.pdf", "ENGINEERING")
        _zadd(os.path.join(rdir, "drawings", "opening_schedule.csv"), "01_Ban_Ve_PDF_A3/Bang_Thong_Ke_Cua.csv", "ENGINEERING")
        for dxf in sorted(glob.glob(os.path.join(rdir, "drawings", "*.dxf"))):
            _zadd(dxf, f"02_Ban_Ve_AutoCAD_DXF/{os.path.basename(dxf)}", "ENGINEERING")
        for bf in ("design.ifc", "element_map.json", "issues.json", "building_visual_baseline.glb", "stage_scorecard.json", "Bao_Cao_Tham_Dinh_8_Buoc_Kien_Truc.md"):
            _zadd(os.path.join(rdir, "build", bf), f"03_Mo_Hinh_3D_Day_Du/{bf}", "ENGINEERING")
        for cf in ("boq.xlsx", "estimate.pdf", "estimate.json", "bom_procurement.csv"):
            _zadd(os.path.join(rdir, "cost", cf), f"04_Du_Toan_BOQ_Excel/{cf}", "ENGINEERING")
        for sf in sorted(glob.glob(os.path.join(rdir, "build", "details_step", "*.step"))):
            _zadd(sf, f"05_Chi_Tiet_Co_Khi_STEP/{os.path.basename(sf)}", "ENGINEERING")
        if os.path.isdir(baseline_renders_backup):
            for fn in sorted(os.listdir(baseline_renders_backup)):
                _zadd(os.path.join(baseline_renders_backup, fn), f"06_Anh_Phoi_Canh_Baseline/{fn}", "BASELINE")

        # 07_ArchViz Studio Deliverables
        for sub_root, _, files in os.walk(archviz_dir):
            for fn in sorted(files):
                full_p = os.path.join(sub_root, fn)
                rel_p = os.path.relpath(full_p, archviz_dir).replace("\\", "/")
                if rel_p.startswith("renders/baseline_before/") or rel_p.endswith(".blend1"):
                    continue
                _zadd(full_p, f"07_ArchViz/{rel_p}", "ARCHVIZ_APPROVED")

        deliv_man = {
            "schema_version": "archviz.delivery_manifest.v1",
            "project_id": spec.get("project_id"),
            "revision": rev,
            "generated_at_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
            "gates": {"pass": gates_res["passed"], "fail": gates_res["failed"], "unknown": gates_res["unknown"], "total": gates_res["total"]},
            "scope": {"shots": list(shots or [])} if shots else {"shots": "all"},
            "token_usage": usage_summary,
            "files_count": len(manifest_entries),
            "files": manifest_entries,
        }
        deliv_path = os.path.join(archviz_dir, "delivery_manifest.json")
        with open(deliv_path, "w", encoding="utf-8") as fd:
            json.dump(deliv_man, fd, ensure_ascii=False, indent=2)
        zf.write(deliv_path, "delivery_manifest.json")

    _fg.mark(None)
    return {
        "revision": rev,
        "archviz_dir": archviz_dir,
        "zip_path": zip_out,
        "zip_size_mb": round(os.path.getsize(zip_out) / (1024.0 * 1024.0), 2),
        "sync_report": sync_report,
        "auto_choices": auto_choices,
        "auto_fill": fill_report,
        "postfx": postfx_res,
        "gates": gates_res,
        "asset_coverage": coverage,
        "asset_gaps": gap_reg["blocked"],
        "baseline_glb": baseline_glb_info,
        "archviz_glb": archviz_glb_info,
        "visual_critic_100pt": critic_res,
        "paint_fidelity": paint_rows,
        "scene_g12": {k: g12.get(k) for k in ("status", "summary", "frame", "scene_colors", "warnings")},
        "photoreal": photoreal_res,
        "auto_repair": repair_rec,
        "token_usage": usage_summary,
        "before_after_sheet": ab_sheet,
        "panorama_360": bl_res.get("panorama_360"),
        "walkthrough_mp4": mp4_path,
        "renders": bl_res.get("renders"),
    }

