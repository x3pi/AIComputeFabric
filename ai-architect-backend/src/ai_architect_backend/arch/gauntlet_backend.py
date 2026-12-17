"""Autonomous Server-Side Photorealistic Gauntlet Backend (`gauntlet_backend.py`).

Bridges OpenBIM + CAD Hybrid + 5-Channel PBR + Blender 4.2 Cycles RTX 3060 OPTIX directly into
the `ai-architect` web backend using local `agy` CLI (Nano Banana `image-generator` + Gemini 4)
or `gemini_api` when configured, guarded by:
  1. Strict AST Zone Sandbox (`validate_zone_code_ast`) preventing unsafe imports/IO in zone scripts.
  2. Cross-process + thread GPU/AGY exclusive queue lock (`gauntlet_exclusive_lock`).
  3. Deterministic `design_spec.json` geometry/palette SHA-256 caching to conserve API/CLI quota.
"""
from __future__ import annotations

import ast
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
import os
import re
import shutil
import subprocess
import threading
import time
from typing import Any

from PIL import Image

from .. import advisors
from ..process_env import NOWIN
from . import engine as E, gauntlet_pipeline
from .flow_io import _read_json, _write_json

try:
    import fcntl
except ImportError:
    fcntl = None  # type: ignore[assignment]


_INPROC_LOCK = threading.Lock()
_LOCK_FILE_PATH = "/tmp/ai_architect_gauntlet.lock"

ALLOWED_ZONE_IMPORTS = frozenset({"math", "random", "typing", "bpy", "bmesh", "mathutils"})
FORBIDDEN_ZONE_CALLS = frozenset({
    "eval",
    "exec",
    "compile",
    "__import__",
    "open",
    "input",
    "breakpoint",
    "globals",
    "locals",
    "vars",
    "getattr",
    "setattr",
    "delattr",
})
FORBIDDEN_ZONE_ATTRS = frozenset({"system", "popen", "Popen", "run", "call", "check_output", "unlink", "remove"})


def validate_zone_code_ast(source_or_path: str) -> dict[str, Any]:
    """Validate a Blender `zone_*.py` plugin strictly via AST allowlisting before execution."""
    if "\n" not in source_or_path and len(source_or_path) < 512 and os.path.isfile(source_or_path):
        with open(source_or_path, "r", encoding="utf-8") as f:
            code = f.read()
        label = os.path.basename(source_or_path)
    else:
        code = str(source_or_path or "")
        label = "<inline>"

    errors: list[str] = []
    try:
        tree = ast.parse(code, filename=label)
    except SyntaxError as exc:
        return {"ok": False, "errors": [f"SyntaxError in {label}: line {exc.lineno}: {exc.msg}"]}

    has_apply_zone = False
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == "apply_zone":
            has_apply_zone = True
        elif isinstance(node, ast.Import):
            for alias in node.names:
                root = str(alias.name or "").split(".")[0]
                if root not in ALLOWED_ZONE_IMPORTS:
                    errors.append(f"Disallowed import `{alias.name}` in {label}")
        elif isinstance(node, ast.ImportFrom):
            root = str(node.module or "").split(".")[0]
            if root not in ALLOWED_ZONE_IMPORTS:
                errors.append(f"Disallowed import-from `{node.module}` in {label}")
        elif isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name) and node.func.id in FORBIDDEN_ZONE_CALLS:
                errors.append(f"Forbidden builtin call `{node.func.id}()` in {label}")
            elif isinstance(node.func, ast.Attribute) and node.func.attr in FORBIDDEN_ZONE_ATTRS:
                errors.append(f"Forbidden attribute call `.{node.func.attr}()` in {label}")
        elif isinstance(node, ast.Name) and node.id in ("__builtins__", "__loader__", "__spec__"):
            errors.append(f"Forbidden dunder reference `{node.id}` in {label}")

    if not has_apply_zone:
        errors.append(f"Missing required `def apply_zone(ctx: dict) -> dict:` entry point in {label}")

    return {"ok": len(errors) == 0, "errors": errors, "file": label}


@contextmanager
def gauntlet_exclusive_lock():
    """Serialize heavy Cycles GPU + AGY CLI workloads across threads and worker processes."""
    _INPROC_LOCK.acquire()
    fd = None
    try:
        if fcntl is not None:
            fd = open(_LOCK_FILE_PATH, "a+", encoding="utf-8")
            fcntl.flock(fd.fileno(), fcntl.LOCK_EX)
        yield
    finally:
        if fd is not None:
            try:
                if fcntl is not None:
                    fcntl.flock(fd.fileno(), fcntl.LOCK_UN)
            finally:
                fd.close()
        _INPROC_LOCK.release()


def compute_gauntlet_spec_hash(spec: dict[str, Any]) -> str:
    """Compute a stable SHA-256 fingerprint of the project envelope, facade, and palette."""
    bp = spec.get("blueprint_3d") or {}
    payload = {
        "site": spec.get("site"),
        "storeys": spec.get("storeys"),
        "plan": spec.get("architectural_plan"),
        "facade_grammar_source": (spec.get("facade_grammar") or {}).get("source"),
        "palette": bp.get("palette"),
        "elem_count": len(bp.get("elements") or []),
    }
    raw = json.dumps(payload, sort_keys=True, ensure_ascii=False, default=str).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:16]


def parse_agy_generated_image_paths(stdout_text: str) -> dict[str, str]:
    """Extract generated image file paths (`contact_sheet`, `wood_pbr`, `stone_pbr`) from `agy -p` output."""
    txt = str(stdout_text or "").strip()
    out: dict[str, str] = {}

    # 1. Try JSON object blocks first
    for m in re.finditer(r"\{[^{}]{10,2000}\}", txt, flags=re.S):
        try:
            obj = json.loads(m.group(0))
        except Exception:
            continue
        if isinstance(obj, dict):
            for key_src, key_dst in (
                ("contact_sheet", "contact_sheet"),
                ("sheet", "contact_sheet"),
                ("4tile", "contact_sheet"),
                ("wood", "wood_pbr"),
                ("wood_pbr", "wood_pbr"),
                ("teak", "wood_pbr"),
                ("stone", "stone_pbr"),
                ("stone_pbr", "stone_pbr"),
                ("basalt", "stone_pbr"),
            ):
                val = obj.get(key_src)
                if isinstance(val, str) and val.strip():
                    out.setdefault(key_dst, val.strip())

    # 2. Fallback regex scan for absolute .png/.jpg/.webp paths
    found_paths = re.findall(r"(/[^\s\"'`<>()]+?\.(?:png|jpe?g|webp))", txt, flags=re.I)
    for fp in found_paths:
        fl = os.path.basename(fp).lower()
        if ("4tile" in fl or "sheet" in fl or "contact" in fl) and "contact_sheet" not in out:
            out["contact_sheet"] = fp
        elif ("wood" in fl or "teak" in fl) and "wood_pbr" not in out:
            out["wood_pbr"] = fp
        elif ("stone" in fl or "basalt" in fl or "slate" in fl) and "stone_pbr" not in out:
            out["stone_pbr"] = fp

    return out


def _convert_to_png(src_path: str, dst_path: str) -> str:
    os.makedirs(os.path.dirname(os.path.abspath(dst_path)), exist_ok=True)
    with Image.open(src_path) as im:
        im.convert("RGB").save(dst_path, format="PNG")
    return dst_path


def _run_agy_prompt(
    prompt: str,
    *,
    model: str = "auto",
    add_dirs: list[str] | None = None,
    timeout_s: int = 240,
) -> tuple[bool, str]:
    agy_exe = advisors.find_exe("agy")
    if not agy_exe:
        return False, "Antigravity CLI (`agy`) not found on PATH."
    resolved_model = str(model or "").strip()
    if not resolved_model or resolved_model.lower() == "auto":
        from .. import model_registry

        _, resolved_model = model_registry.resolve_sovereign_model("auto", role="critic")
    cmd = [
        agy_exe,
        "-p",
        prompt,
        "--model",
        resolved_model,
        "--dangerously-skip-permissions",
        "--output-format",
        "text",
        "--print-timeout",
        f"{int(timeout_s)}s",
    ]
    for d in add_dirs or []:
        if d and os.path.isdir(d):
            cmd.extend(["--add-dir", os.path.abspath(d)])
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout_s + 20, **NOWIN)
        combined = ((proc.stdout or "") + "\n" + (proc.stderr or "")).strip()
        return proc.returncode == 0, combined
    except Exception as exc:
        return False, f"agy execution error: {exc}"


def generate_stage02_references(
    project_dir: str,
    rev: str = "rev1",
    *,
    provider: str = "agy_cli",
    agy_model: str = "auto",
    force: bool = False,
    progress_cb=None,
) -> dict[str, Any]:
    """Generate/cache Nano Banana 4-tile reference sheet & 5-channel PBR packs using `agy_cli`, `gemini_api`, or fallback."""
    spec, spath = E.load_spec(project_dir, rev)
    rdir = os.path.dirname(os.path.abspath(spath))
    gdir = os.path.join(rdir, "gauntlet")
    ref_dir = os.path.join(gdir, "ref_tiles")
    os.makedirs(gdir, exist_ok=True)

    spec_hash = compute_gauntlet_spec_hash(spec)
    cache_path = os.path.join(gdir, "gauntlet_cache.json")
    cache_doc = _read_json(cache_path, {}) or {}

    sheet_png = os.path.join(gdir, "stage02_nano_banana_4tile_sheet.png")
    wood_png = os.path.join(gdir, "pbr_warm_teak_wood.png")
    stone_png = os.path.join(gdir, "pbr_dark_basalt_stone.png")
    bp_png = os.path.join(gdir, "stage01_blueprint_4panel.png")

    has_pbr = os.path.isfile(os.path.join(gdir, "pbr", "warm_teak_wood", "ao.png"))
    has_sheet = os.path.isfile(sheet_png) and os.path.isfile(os.path.join(ref_dir, "ref_tile_1_front.png"))
    need_sheet = (provider == "agy_cli") or bool(cache_doc.get("has_sheet"))
    has_cached_refs = (
        cache_doc.get("spec_hash") == spec_hash
        and has_pbr
        and (has_sheet or not need_sheet)
    )
    if has_cached_refs and not force:
        return {
            "ok": True,
            "cache_hit": True,
            "provider_used": cache_doc.get("provider_used", provider),
            "spec_hash": spec_hash,
            "sheet_png": sheet_png,
            "ref_tiles_dir": ref_dir,
            "pbr_dir": os.path.join(gdir, "pbr"),
        }

    warnings: list[str] = []
    provider_used = provider
    custom_albedos: dict[str, str] = {}
    if os.path.isfile(wood_png):
        custom_albedos["warm_teak_wood"] = wood_png
    if os.path.isfile(stone_png):
        custom_albedos["architectural_stone"] = stone_png

    if provider == "gemini_api":
        api_key = os.environ.get("GEMINI_API_KEY") or ""
        if not api_key:
            warnings.append("GEMINI_API_KEY chưa được cấu hình — chuyển sang reuse/procedural PBR.")
            provider_used = "reuse_or_procedural"
        else:
            try:
                from google import genai  # noqa: F401
                warnings.append("gemini_api adapter stub: dùng reuse_or_procedural nếu chưa cấu hình model ảnh trực tiếp.")
                provider_used = "reuse_or_procedural"
            except Exception:
                warnings.append("Gói `google-genai` chưa được cài đặt — chuyển sang agy_cli hoặc procedural PBR.")
                provider_used = "reuse_or_procedural"

    if provider == "agy_cli":
        if callable(progress_cb):
            progress_cb("stage02_agy", 28, "AGY CLI đang gọi Nano Banana sinh tờ 4-Tile Reference & PBR vật liệu...")
        site = spec.get("site") or {}
        w_m = round(float(site.get("width_mm") or 5000.0) / 1000.0, 1)
        d_m = round(float(site.get("depth_mm") or 18000.0) / 1000.0, 1)
        floors = len([s for s in (spec.get("storeys") or []) if not s.get("is_roof")]) or 3
        style_id = ((spec.get("architectural_plan") or {}).get("style_id")) or "hien_dai"
        ref_note = f"Base your massing on CAD blueprint `{bp_png}`." if os.path.isfile(bp_png) else ""
        prompt = (
            f"Use your `image-generator` subagent (Nano Banana) to generate 3 images for a {w_m}m x {d_m}m {floors}-story "
            f"Vietnamese architectural project (`{spec.get('name', 'Modern Townhouse')}`, style `{style_id}`). {ref_note}\n"
            "1) A 16:9 2x2 grid 4-tile photorealistic reference contact sheet (TL: Front twilight elevation, TR: 3/4 golden hour street view, "
            "BL: Elevated aerial 3/4 massing view, BR: Close-up facade balcony/louver/stone/greenery detail).\n"
            "2) A 1:1 flat seamless top-down PBR albedo texture of warm natural teak wood planks/louvers (even diffused light).\n"
            "3) A 1:1 flat seamless top-down PBR albedo texture of dark charcoal split basalt cladding stone (even diffused light).\n"
            'Reply ONLY with one JSON object on its own line: {"contact_sheet":"/abs/path1","wood_pbr":"/abs/path2","stone_pbr":"/abs/path3"}.'
        )
        ok_agy, out_agy = _run_agy_prompt(prompt, model=agy_model, add_dirs=[gdir], timeout_s=240)
        paths = parse_agy_generated_image_paths(out_agy)
        if ok_agy and paths.get("contact_sheet") and os.path.isfile(paths["contact_sheet"]):
            _convert_to_png(paths["contact_sheet"], sheet_png)
            if paths.get("wood_pbr") and os.path.isfile(paths["wood_pbr"]):
                _convert_to_png(paths["wood_pbr"], wood_png)
                custom_albedos["warm_teak_wood"] = wood_png
            if paths.get("stone_pbr") and os.path.isfile(paths["stone_pbr"]):
                _convert_to_png(paths["stone_pbr"], stone_png)
                custom_albedos["architectural_stone"] = stone_png
            provider_used = "agy_cli"
        else:
            warnings.append(f"AGY CLI Stage 02 fallback to local cached/procedural assets: {out_agy[:220]}")
            provider_used = "reuse_or_procedural"

    # Ensure 4-tile slice & 5-channel PBR packs exist
    sliced = None
    if os.path.isfile(sheet_png):
        sliced = gauntlet_pipeline.slice_4tile_contact_sheet(sheet_png, ref_dir)
    pbr_res = gauntlet_pipeline.ensure_default_pbr_packs(gdir, custom_albedos=custom_albedos)

    _write_json(
        cache_path,
        {
            **cache_doc,
            "spec_hash": spec_hash,
            "provider_used": provider_used,
            "has_sheet": os.path.isfile(sheet_png),
            "updated_at": datetime.now(timezone.utc).isoformat(),
        },
    )
    return {
        "ok": True,
        "cache_hit": False,
        "provider_used": provider_used,
        "spec_hash": spec_hash,
        "sheet_png": sheet_png if os.path.isfile(sheet_png) else None,
        "ref_tiles_dir": ref_dir if os.path.isdir(ref_dir) else None,
        "sliced": sliced,
        "pbr_dir": pbr_res["pbr_dir"],
        "warnings": warnings,
    }


def refine_4_zones_parallel(
    project_dir: str,
    rev: str = "rev1",
    *,
    mode: str = "fast",
    agy_model: str = "auto",
    progress_cb=None,
) -> dict[str, Any]:
    """Ensure and AST-validate 4 zone modules; when `mode == 'full_gauntlet'`, refine all 4 in parallel via `agy -p`."""
    scaffold = gauntlet_pipeline.scaffold_gauntlet_zones(project_dir, rev, overwrite=False)
    zone_paths = scaffold["zone_paths"]
    gdir = os.path.dirname(scaffold["zones_dir"])
    ref_dir = os.path.join(gdir, "ref_tiles")

    ast_reports: dict[str, Any] = {}
    if mode == "full_gauntlet":
        if callable(progress_cb):
            progress_cb("zones_parallel", 62, "Đang chạy song song 4 Chuyên gia AGY CLI tinh chỉnh Zone 01–04...")
        agy_exe = advisors.find_exe("agy")
        if agy_exe:
            zone_tasks = [
                (zone_paths[0], "Envelope & Roof Specialist", os.path.join(ref_dir, "ref_tile_3_aerial.png")),
                (zone_paths[1], "Facade & Joinery Specialist", os.path.join(ref_dir, "ref_tile_1_front.png")),
                (zone_paths[2], "Materials & Lighting TD", os.path.join(ref_dir, "ref_tile_4_detail_material.png")),
                (zone_paths[3], "Landscape & Interior Specialist", os.path.join(ref_dir, "ref_tile_2_angle34.png")),
            ]

            def _run_one_zone(item: tuple[str, str, str]) -> tuple[str, dict[str, Any]]:
                zpath, role, tile_p = item
                zname = os.path.basename(zpath)
                backup = open(zpath, "r", encoding="utf-8").read()
                ref_hint = f"Inspect `{tile_p}` if available." if os.path.isfile(tile_p) else ""
                prompt = (
                    f"You are Gauntlet {role}. Edit ONLY `{zpath}` cleanly to improve architectural fidelity while keeping "
                    f"`def apply_zone(ctx: dict) -> dict:` and ONLY importing from {sorted(ALLOWED_ZONE_IMPORTS)}. "
                    f"Never use os/sys/subprocess/open/eval. {ref_hint} Do NOT run Blender. Reply with OK."
                )
                ok_z, out_z = _run_agy_prompt(prompt, model=agy_model, add_dirs=[gdir], timeout_s=150)
                chk = validate_zone_code_ast(zpath)
                if not ok_z or not chk["ok"]:
                    with open(zpath, "w", encoding="utf-8") as bf:
                        bf.write(backup)
                    return zname, {"refined": False, "restored_backup": True, "ast_ok": True, "note": chk["errors"] or [out_z[:160]]}
                return zname, {"refined": True, "ast_ok": True}

            with ThreadPoolExecutor(max_workers=4) as ex:
                for zname, rep in ex.map(_run_one_zone, zone_tasks):
                    ast_reports[zname] = rep

    # Always run AST Sandbox audit on all 4 zone files
    all_ok = True
    for zp in zone_paths:
        zname = os.path.basename(zp)
        chk = validate_zone_code_ast(zp)
        if not chk["ok"]:
            all_ok = False
        ast_reports[zname] = {**ast_reports.get(zname, {}), "ast_sandbox": chk}

    return {"ok": all_ok, "mode": mode, "zone_paths": zone_paths, "reports": ast_reports}


def run_full_gauntlet_backend(
    project_dir: str,
    rev: str = "rev1",
    *,
    mode: str = "sovereign",
    image_provider: str = "agy_cli",
    agy_model: str = "auto",
    samples: int = 28,
    res_scale: float = 1.0,
    max_rounds: int | None = None,
    force_regen_refs: bool = False,
    progress_cb=None,
    resume: bool = False,
) -> dict[str, Any]:
    """Execute the unified Sovereign Agent-First OpenBIM + Blender 4.2 OPTIX Studio pipeline.

    resume=True continues an interrupted Sovereign run from the next round (see sovereign_resume_info).
    """
    from .. import model_registry
    from . import sovereign_agent_studio

    resolved_max_rounds = (
        max(1, min(25, int(max_rounds)))
        if max_rounds is not None
        else model_registry.get_gauntlet_max_rounds()
    )
    t0 = time.monotonic()
    with gauntlet_exclusive_lock():
        spec, spath = E.load_spec(project_dir, rev)
        rdir = os.path.dirname(os.path.abspath(spath))
        gdir = os.path.join(rdir, "gauntlet")
        spec_hash = compute_gauntlet_spec_hash(spec)

        if callable(progress_cb):
            progress_cb("stage01_blueprint", 12, "Đang biên dịch Manifold3D CSG & Bản vẽ CAD 4-Panel ANSI31...")
        bp_res = gauntlet_pipeline.build_4panel_cad_blueprint(project_dir, rev)

        has_user_refs = bool(sovereign_agent_studio._find_user_photos(project_dir, rdir))
        if has_user_refs and not force_regen_refs:
            pbr_res = gauntlet_pipeline.ensure_default_pbr_packs(gdir)
            ref_res = {"ok": True, "provider_used": "user_reference_photos", "pbr": pbr_res}
            if callable(progress_cb):
                progress_cb("stage02_refs", 28, "Đã khóa ảnh tham chiếu người dùng làm chuẩn đối chiếu thị giác...")
        else:
            if callable(progress_cb):
                progress_cb("stage02_refs", 28, "Đang chuẩn bị Nano Banana 4-Tile Reference & 5-Channel PBR...")
            ref_res = generate_stage02_references(
                project_dir,
                rev,
                provider=image_provider,
                agy_model=agy_model,
                force=force_regen_refs,
                progress_cb=progress_cb,
            )

        orch_model = str(agy_model or "auto").strip() or "auto"
        sov_res = sovereign_agent_studio.run_sovereign_studio(
            project_dir,
            rev,
            max_rounds=resolved_max_rounds,
            orchestrator_model=orch_model,
            draft_samples=max(16, int(samples)),
            final_samples=192,
            resume=bool(resume),
            progress_cb=(
                (lambda ev: progress_cb(
                    ev.get("stage", "sovereign"),
                    ev.get("pct", 60),
                    ev.get("message") or "Sovereign Agent đang dựng & render Blender 4.2 OPTIX...",
                ))
                if callable(progress_cb)
                else None
            ),
        )
        elapsed_s = round(time.monotonic() - t0, 1)
        if callable(progress_cb):
            progress_cb("done", 100, f"Hoàn tất Sovereign Agent Studio ({elapsed_s}s · VLM {sov_res.get('best_score')}/100)!")
        return {
            "ok": True,
            "mode": "sovereign",
            "max_rounds": resolved_max_rounds,
            "image_provider": ref_res.get("provider_used", image_provider),
            "spec_hash": spec_hash,
            "elapsed_s": elapsed_s,
            "csg_volume_m3": (bp_res.get("csg") or {}).get("csg_volume_m3"),
            "dxf_errors": bp_res.get("dxf_errors", 0),
            "critic_score_100": sov_res.get("best_score"),
            "blueprint": bp_res,
            "references": ref_res,
            "sovereign": sov_res,
        }
