"""Controlled 1-Zone x 1-Camera x N-Round Visual Closed-Loop Pilot (`gauntlet_visual_pilot.py`).

Directly measures wall-clock time, OPTIX single-camera render speed, VLM image-reading critic
latency & defects, AST-sandboxed agent zone refinement latency, visual score progression, and
estimated cloud API USD cost before scaling to all 4 zones.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import time
from typing import Any

from PIL import Image, ImageDraw, ImageFont

from .. import advisors
from ..process_env import NOWIN
from . import engine as E, gauntlet_backend, gauntlet_pipeline, llm_guard, polyhaven_photoreal_cache
from .flow_io import _write_json


# Reference cloud API rates (USD per 1M tokens) to estimate real production cost when using cloud Gemini API
_CLOUD_USD_PER_M_TOKENS: dict[str, tuple[float, float]] = {
    "gemini_flash_est": (0.15, 0.60),   # (input $/1M, output $/1M)
    "gemini_pro_est": (1.25, 5.00),
}


def _estimate_call_usd(prompt_chars: int, n_images: int, out_chars: int, tier: str = "gemini_flash_est") -> float:
    in_tok = (prompt_chars / 4.0) + n_images * 1290.0
    out_tok = max(120.0, out_chars / 4.0)
    in_rate, out_rate = _CLOUD_USD_PER_M_TOKENS.get(tier, (0.15, 0.60))
    return round((in_tok * in_rate + out_tok * out_rate) / 1_000_000.0, 5)


def _extract_first_json_object(text: str) -> dict[str, Any] | None:
    cleaned = re.sub(r"```(?:json)?", "", str(text or "")).replace("```", "").strip()
    start = cleaned.find("{")
    while start != -1:
        depth = 0
        in_str = False
        esc = False
        for i in range(start, len(cleaned)):
            ch = cleaned[i]
            if esc:
                esc = False
                continue
            if ch == "\\" and in_str:
                esc = True
                continue
            if ch == '"':
                in_str = not in_str
                continue
            if not in_str:
                if ch == "{":
                    depth += 1
                elif ch == "}":
                    depth -= 1
                    if depth == 0:
                        try:
                            obj = json.loads(cleaned[start : i + 1])
                            if isinstance(obj, dict):
                                return obj
                        except Exception:
                            break
        start = cleaned.find("{", start + 1)
    return None


def _extract_python_code_block(text: str) -> str | None:
    """Extract the complete Python zone script from fenced ```python ... ``` output."""
    raw = str(text or "")
    matches = re.findall(r"```(?:python|py)?\s*\n(.*?)```", raw, flags=re.DOTALL | re.IGNORECASE)
    candidates = [m.strip() for m in matches if "def apply_zone(" in m]
    if candidates:
        return max(candidates, key=len)
    if matches:
        biggest = max((m.strip() for m in matches), key=len)
        if "def " in biggest:
            return biggest
    stripped = raw.strip()
    if "def apply_zone(" in stripped and ("ctx" in stripped or "return {" in stripped):
        # Fallback if model emitted raw Python without markdown fences
        lines = stripped.splitlines()
        for idx, ln in enumerate(lines):
            if ln.startswith(("'''", '"""', "def ", "from ", "import ")):
                return "\n".join(lines[idx:]).strip()
    return None


def _summarize_front_arch_tags(spec: dict[str, Any]) -> str:
    """Summarize exact front-facing base element tags, counts, and Y-up bounds from `design_spec.json`."""
    bp = spec.get("blueprint_3d") or {}
    els = bp.get("elements") if isinstance(bp, dict) else []
    if not isinstance(els, list):
        els = []
    explicit_tags = {
        "door",
        "gate_leaf",
        "gate_pillar",
        "entrance_sconce",
        "railing",
        "railing_post",
        "railing_shoe",
        "balcony_cantilever_slab",
        "wood_soffit",
        "roof_slab",
        "planter_box",
        "stair_step",
    }
    grouped: dict[str, list[dict[str, Any]]] = {}
    for el in els:
        if not isinstance(el, dict):
            continue
        tag = str(el.get("tag") or "").strip()
        pos = el.get("pos") or [0.0, 0.0, 0.0]
        if len(pos) < 3:
            continue
        z_front = float(pos[2])
        if tag.startswith("fg_") or tag in explicit_tags or z_front >= 7.0:
            key = tag or str(el.get("partId") or "untagged")
            grouped.setdefault(key, []).append(el)

    if not grouped:
        return "(No tagged front elements extracted from blueprint_3d.elements.)"

    lines = [
        "Base front objects in `ctx['collections']['arch'].objects` are named `Box_<idx>_<tag>` (Y-up coords x=right, y=height, z=front):",
    ]
    # Prioritize fg_* tags and architectural trim tags first
    ordered_keys = sorted(grouped.keys(), key=lambda k: (0 if k.startswith("fg_") else (1 if k in explicit_tags else 2), k))
    for key in ordered_keys[:32]:
        items = grouped[key]
        xs = [float(i["pos"][0]) for i in items]
        ys = [float(i["pos"][1]) for i in items]
        zs = [float(i["pos"][2]) for i in items]
        sz0 = items[0].get("size") or [0.0, 0.0, 0.0]
        lines.append(
            f"- `{key}` (n={len(items)}): x={min(xs):.2f}..{max(xs):.2f}, "
            f"y={min(ys):.2f}..{max(ys):.2f}, z={min(zs):.2f}..{max(zs):.2f}, "
            f"size≈[{float(sz0[0]):.2f}, {float(sz0[1]):.2f}, {float(sz0[2]):.2f}]"
        )
    return "\n".join(lines)


def _run_agy_cli(
    prompt: str,
    *,
    model: str,
    add_dirs: list[str],
    timeout_s: int = 150,
) -> tuple[bool, str, float]:
    agy_exe = advisors.find_exe("agy")
    if not agy_exe:
        return False, "agy CLI not found", 0.0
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
    seen_dirs = set()
    for d in add_dirs:
        if d and os.path.isdir(d):
            ad = os.path.abspath(d)
            if ad not in seen_dirs:
                seen_dirs.add(ad)
                cmd.extend(["--add-dir", ad])
    t0 = time.monotonic()
    clean_env = {k: v for k, v in os.environ.items() if k != "CLAUDECODE"}
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            stdin=subprocess.DEVNULL,
            env=clean_env,
            timeout=timeout_s + 20,
            **NOWIN,
        )
        dt = round(time.monotonic() - t0, 2)
        out = ((proc.stdout or "") + "\n" + (proc.stderr or "")).strip()
        return proc.returncode == 0, out, dt
    except Exception as exc:
        return False, f"agy error: {exc}", round(time.monotonic() - t0, 2)


def _run_vlm_cli(
    prompt: str,
    *,
    provider: str = "auto",
    model: str = "auto",
    add_dirs: list[str],
    timeout_s: int = 180,
    role: str = "critic",
) -> tuple[bool, str, float]:
    """One VLM call with quota retry & cross-provider failover on 429/limit exhaustion."""
    prov_in = str(provider or "").strip()
    mid_in = str(model or "").strip()
    m_role = role if role in ("critic", "zone_fast", "orchestrator") else "critic"
    if not mid_in or mid_in.lower() == "auto" or prov_in.lower() in ("", "auto"):
        from .. import model_registry

        r_prov, r_mid = model_registry.resolve_sovereign_model(
            mid_in if mid_in and mid_in.lower() != "auto" else "auto",
            role=m_role,
        )
        if prov_in.lower() in ("", "auto"):
            prov_in = r_prov
        if not mid_in or mid_in.lower() == "auto":
            mid_in = r_mid
    ok, out, dt, _quota, _used_p, _used_m = llm_guard.call_with_provider_failover(
        lambda p, m: _run_vlm_cli_once(prompt, provider=p, model=m, add_dirs=add_dirs, timeout_s=timeout_s),
        primary_provider=prov_in or "agy",
        primary_model=mid_in,
        role=role,
        model_role=m_role,
    )
    return ok, out, dt


def _extract_prompt_image_paths(prompt: str, limit: int = 8) -> list[str]:
    seen: set[str] = set()
    imgs: list[str] = []
    for cand in re.findall(r"`([^`]+\.(?:png|jpe?g|webp))`", prompt or "", re.IGNORECASE):
        ap = os.path.abspath(cand)
        if ap not in seen and os.path.isfile(ap):
            seen.add(ap)
            imgs.append(ap)
            if len(imgs) >= limit:
                break
    return imgs


def _run_vlm_cli_once(
    prompt: str,
    *,
    provider: str = "agy",
    model: str,
    add_dirs: list[str],
    timeout_s: int = 180,
) -> tuple[bool, str, float]:
    prov = str(provider or "agy").strip().lower()
    if prov == "agy":
        return _run_agy_cli(prompt, model=model, add_dirs=add_dirs, timeout_s=timeout_s)

    seen_dirs = set()
    uniq_dirs: list[str] = []
    for d in add_dirs:
        if d and os.path.isdir(d):
            ad = os.path.abspath(d)
            if ad not in seen_dirs:
                seen_dirs.add(ad)
                uniq_dirs.append(ad)

    if prov == "claude":
        exe = advisors.find_exe("claude")
        if not exe:
            return _run_agy_cli(prompt, model=model, add_dirs=uniq_dirs, timeout_s=timeout_s)
        cmd = [exe, "-p", prompt, "--model", str(model), "--dangerously-skip-permissions"]
        for ad in uniq_dirs:
            cmd.extend(["--add-dir", ad])
    elif prov == "codex":
        exe = advisors.find_exe("codex")
        if not exe:
            return _run_agy_cli(prompt, model=model, add_dirs=uniq_dirs, timeout_s=timeout_s)
        cmd = [exe, "exec", "--dangerously-bypass-approvals-and-sandbox", "--skip-git-repo-check", "--ephemeral"]
        if model and model != "default":
            cmd.extend(["-m", str(model)])
        for img_p in _extract_prompt_image_paths(prompt, limit=8):
            cmd.append(f"--image={img_p}")
        cmd.append(prompt)
    else:
        return _run_agy_cli(prompt, model=model, add_dirs=uniq_dirs, timeout_s=timeout_s)

    t0 = time.monotonic()
    clean_env = {k: v for k, v in os.environ.items() if k != "CLAUDECODE"}
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            stdin=subprocess.DEVNULL,
            env=clean_env,
            timeout=timeout_s + 20,
            **NOWIN,
        )
        dt = round(time.monotonic() - t0, 2)
        out = ((proc.stdout or "") + "\n" + (proc.stderr or "")).strip()
        return proc.returncode == 0, out, dt
    except Exception as exc:
        return False, f"{prov} error: {exc}", round(time.monotonic() - t0, 2)


def render_single_pilot_camera(
    project_dir: str,
    rev: str,
    out_png_path: str,
    *,
    camera_name: str = "01_hero_front.png",
    light_mode: str = "blue_hour",
    samples: int = 24,
    res_scale: float = 1.0,
    apply_zones: bool = True,
) -> dict[str, Any]:
    """Render exactly 1 Cycles OPTIX camera (`~3-6s`) for rapid visual closed-loop iteration."""
    blender = shutil.which("blender") or "/home/pi/.local/bin/blender"
    if not blender or not os.path.isfile(blender):
        raise RuntimeError("Blender 4.2 executable not found")

    spec, spath = E.load_spec(project_dir, rev)
    rdir = os.path.dirname(os.path.abspath(spath))
    gdir = os.path.join(rdir, "gauntlet")
    pbr_res = gauntlet_pipeline.ensure_default_pbr_packs(gdir)
    z_res = gauntlet_pipeline.scaffold_gauntlet_zones(project_dir, rev, overwrite=False)
    ph_pack = polyhaven_photoreal_cache.ensure_photoreal_pack(download=False)

    os.makedirs(os.path.dirname(os.path.abspath(out_png_path)), exist_ok=True)
    storeys = spec.get("storeys") or []
    z_datums_m = sorted(
        {round(float(s.get("elevation_mm") or 0.0) / 1000.0, 3) for s in storeys}
        | {round((float(s.get("elevation_mm") or 0.0) + float(s.get("height_mm") or 900.0)) / 1000.0, 3) for s in storeys[-1:]}
    )

    job_path = os.path.join(os.path.dirname(os.path.abspath(out_png_path)), "pilot_job.json")
    _write_json(
        job_path,
        {
            "spec_path": os.path.abspath(spath),
            "out_dir": os.path.dirname(os.path.abspath(out_png_path)),
            "pbr_dir": os.path.abspath(pbr_res["pbr_dir"]),
            "photoreal_pack": ph_pack,
            "zone_paths": z_res["zone_paths"],
            "apply_zones": bool(apply_zones),
            "samples": int(samples),
            "res_scale": float(res_scale),
            "cut_x_ratio": 0.0,
            "z_datums_m": z_datums_m,
            "single_camera": camera_name,
            "single_light_mode": light_mode,
            "single_out_path": os.path.abspath(out_png_path),
        },
    )

    runner = os.path.join(os.path.dirname(os.path.abspath(__file__)), "blender_gauntlet_runner.py")
    t0 = time.monotonic()
    proc = subprocess.run([blender, "-b", "--factory-startup", "--python", runner, "--", job_path], capture_output=True, text=True, timeout=180, **NOWIN)
    render_s = round(time.monotonic() - t0, 2)
    out_txt = (proc.stdout or "") + "\n" + (proc.stderr or "")
    if proc.returncode != 0 or "GAUNTLET_RENDER_OK:" not in out_txt or not os.path.isfile(out_png_path):
        raise RuntimeError(f"Single-camera Blender render failed (rc={proc.returncode}):\n{out_txt[-1000:]}")
    marker = out_txt.split("GAUNTLET_RENDER_OK:", 1)[1].strip().splitlines()[0].strip()
    parsed = json.loads(marker)
    return {
        "ok": True,
        "render_s": render_s,
        "cycles_backend": parsed.get("cycles_backend"),
        "png_path": out_png_path,
        "mesh_qa": parsed.get("mesh_qa") or {},
        "zone_reports": parsed.get("zone_reports") or [],
    }


def vlm_visual_critique(
    render_path: str,
    ref_path: str,
    round_idx: int,
    *,
    model: str = "auto",
) -> dict[str, Any]:
    """Ask a real Vision-Language Model (`agy -p`) to inspect both `render_path` and `ref_path` side-by-side."""
    prompt = (
        f"You are an uncompromising Lead Architectural Look-Dev Critic (Pilot Round {round_idx}).\n"
        f"Inspect BOTH images carefully:\n"
        f"1) CURRENT BLENDER RENDER: `{os.path.abspath(render_path)}`\n"
        f"2) TARGET NANO BANANA REFERENCE: `{os.path.abspath(ref_path)}`\n\n"
        "Compare the front facade architecture, proportions, F1/F2/F3 openings & mullions, teak wood louvers & soffits, "
        "dark stone left blade wall & sconces, glass balcony railings, warm interior glow, and material realism.\n"
        "Focus ONLY on concrete visual defects actionable inside `zone_02_facade_openings.py` (which adds/adjusts facade joinery, mullions, "
        "louvers, balcony railings, sconces, soffit lights, stone/wood facade trims, and can tune/hide overlapping crude base facade meshes).\n"
        "Return ONLY ONE valid JSON object (no markdown fences) matching:\n"
        '{"visual_score_100": <int 0-100>, "summary": "<1 concise sentence>", '
        '"critical_defects": [{"object_or_area": "...", "issue": "...", "fix_instruction": "..."}], '
        '"major_defects": [{"object_or_area": "...", "issue": "...", "fix_instruction": "..."}], '
        '"minor_defects": [{"object_or_area": "...", "issue": "...", "fix_instruction": "..."}]}\n'
        "Be honest and strict: do not inflate scores."
    )
    add_dirs = [os.path.dirname(os.path.abspath(render_path)), os.path.dirname(os.path.abspath(ref_path))]
    ok, raw, critic_s = _run_agy_cli(prompt, model=model, add_dirs=add_dirs, timeout_s=90)
    parsed = _extract_first_json_object(raw)
    if parsed is None and ok:
        # Retry once asking strictly for JSON
        ok2, raw2, s2 = _run_agy_cli(prompt + "\nIMPORTANT: Output raw JSON ONLY.", model=model, add_dirs=add_dirs, timeout_s=75)
        critic_s = round(critic_s + s2, 2)
        parsed = _extract_first_json_object(raw2)
        raw = raw2

    if not parsed:
        return {
            "ok": False,
            "critic_s": critic_s,
            "visual_score_100": 50,
            "summary": "VLM critic non-JSON fallback.",
            "critical_defects": [{"object_or_area": "facade", "issue": raw[:200], "fix_instruction": "Inspect facade alignment and retry."}],
            "major_defects": [],
            "minor_defects": [],
            "est_usd_flash": _estimate_call_usd(len(prompt), 2, len(raw), "gemini_flash_est"),
            "est_usd_pro": _estimate_call_usd(len(prompt), 2, len(raw), "gemini_pro_est"),
        }

    score = int(max(0, min(100, int(parsed.get("visual_score_100") or 50))))
    crit = list(parsed.get("critical_defects") or [])
    maj = list(parsed.get("major_defects") or [])
    min_d = list(parsed.get("minor_defects") or [])
    return {
        "ok": True,
        "critic_s": critic_s,
        "visual_score_100": score,
        "summary": str(parsed.get("summary") or ""),
        "critical_defects": crit,
        "major_defects": maj,
        "minor_defects": min_d,
        "est_usd_flash": _estimate_call_usd(len(prompt), 2, len(raw), "gemini_flash_est"),
        "est_usd_pro": _estimate_call_usd(len(prompt), 2, len(raw), "gemini_pro_est"),
    }


def _apply_deterministic_parity_guardrail(
    score: int,
    critical_defects: list[dict[str, Any]],
    parity_2d_3d: dict[str, Any] | None,
) -> tuple[int, list[dict[str, Any]]]:
    """Enforce deterministic 2D<->3D geometric violations onto VLM scores & defect tickets."""
    if not isinstance(parity_2d_3d, dict) or parity_2d_3d.get("ok", True):
        return score, critical_defects
    merged = list(critical_defects)
    for viol in (parity_2d_3d.get("violations") or []):
        if not isinstance(viol, dict):
            continue
        merged.append({
            "target_zone": str(viol.get("target_zone") or "zone_01"),
            "object_or_area": str(viol.get("object_or_area") or "2d_3d_parity"),
            "issue": str(viol.get("issue") or "Deterministic 2D<->3D parity violation"),
            "fix_instruction": str(viol.get("fix_instruction") or "Fix geometry inside mod_0X to match 2D contract bounds."),
        })
    if not (parity_2d_3d.get("violations") or []) and not merged:
        merged.append({
            "target_zone": "zone_01",
            "object_or_area": "2d_3d_parity",
            "issue": "Deterministic 2D<->3D geometric parity check failed.",
            "fix_instruction": "Align building envelope, balconies, lights, and stairs with layout_2d.",
        })
    return min(int(score), 68), merged


def vlm_multi_angle_critique(
    front_png: str,
    angle34_png: str,
    ref_front: str,
    ref_angle34: str,
    round_idx: int,
    *,
    provider: str = "auto",
    model: str = "auto",
    extra_refs: list[dict[str, str]] | None = None,
    extra_renders: list[tuple[str, str]] | None = None,
    plan_2d_pngs: dict[str, str] | None = None,
    plan_ortho_by_storey: dict[str, str] | None = None,
    parity_2d_3d: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Multi-angle photorealism critic inspecting renders against ALL user reference photos / Nano Banana tiles & 2D floorplans."""
    extra_lines: list[str] = []
    add_dirs = [
        os.path.dirname(os.path.abspath(front_png)),
        os.path.dirname(os.path.abspath(ref_front)),
        os.path.dirname(os.path.abspath(ref_angle34)),
    ]
    seen_ref_paths = {os.path.abspath(ref_front), os.path.abspath(ref_angle34)}
    for item in extra_refs or []:
        if not isinstance(item, dict) or not item.get("path"):
            continue
        ep = os.path.abspath(str(item["path"]))
        if os.path.isfile(ep):
            add_dirs.append(os.path.dirname(ep))
            if ep not in seen_ref_paths:
                seen_ref_paths.add(ep)
                role_lbl = str(item.get("role") or "reference").upper()
                extra_lines.append(f"- ADDITIONAL USER REF [{role_lbl}]: `{ep}`")

    extra_render_lines: list[str] = []
    idx_counter = 5
    for pair in extra_renders or []:
        if not isinstance(pair, (list, tuple)) or len(pair) < 2:
            continue
        rlbl, rpath = str(pair[0]), os.path.abspath(str(pair[1]))
        if os.path.isfile(rpath):
            add_dirs.append(os.path.dirname(rpath))
            extra_render_lines.append(f"{idx_counter}) {rlbl}: `{rpath}`")
            idx_counter += 1

    for sid, p2d in sorted((plan_2d_pngs or {}).items()):
        if p2d and os.path.isfile(p2d):
            ap2 = os.path.abspath(p2d)
            add_dirs.append(os.path.dirname(ap2))
            extra_lines.append(f"- AUTHORITATIVE 2D PLAN [{sid}]: `{ap2}`")
    for sid, portho in sorted((plan_ortho_by_storey or {}).items()):
        if portho and os.path.isfile(portho):
            apo = os.path.abspath(portho)
            add_dirs.append(os.path.dirname(apo))
            extra_render_lines.append(f"{idx_counter}) RENDERED 3D ORTHO CUTAWAY [{sid}]: `{apo}`")
            idx_counter += 1

    parity_block = ""
    if isinstance(parity_2d_3d, dict) and parity_2d_3d:
        parity_block = (
            "\nDETERMINISTIC 2D<->3D GEOMETRIC PARITY REPORT:\n"
            + json.dumps(
                {
                    "ok": parity_2d_3d.get("ok"),
                    "footprint_ref_m": parity_2d_3d.get("footprint_ref_m"),
                    "footprint_actual_m": parity_2d_3d.get("footprint_actual_m"),
                    "outside_envelope_count": parity_2d_3d.get("outside_envelope_count"),
                    "exterior_envelope_closed_ok": parity_2d_3d.get("exterior_envelope_closed_ok"),
                    "stair_alignment_ok": parity_2d_3d.get("stair_alignment_ok"),
                    "violations": (parity_2d_3d.get("violations") or [])[:8],
                },
                ensure_ascii=False,
            )
            + "\nIf ANY storey 3D ortho cutaway disagrees with its `[AUTHORITATIVE 2D PLAN Fk]` or has floating balconies/lights outside the envelope, add an explicit defect routing to the owning zone (`zone_01` footprint/walls/stairs, `zone_02` balcony/doors/windows, `zone_03` lights, `zone_04a` interior).\n"
        )

    extra_block = (
        "\nADDITIONAL REFERENCE PHOTOS TO MATCH (interior styling, furniture, openings, floorplan spatial layout):\n"
        + "\n".join(extra_lines)
        + "\n"
        if extra_lines
        else ""
    )
    extra_render_block = (
        "\n" + "\n".join(extra_render_lines) if extra_render_lines else ""
    )

    prompt = (
        f"You are an uncompromising Lead Architectural Look-Dev & Photography Director (Round {round_idx}).\n"
        f"Inspect ALL renders and reference photos using `read_file`:\n"
        f"1) CURRENT BLENDER HERO FRONT: `{os.path.abspath(front_png)}`\n"
        f"2) TARGET REF PRIMARY (FRONT / EXTERIOR): `{os.path.abspath(ref_front)}`\n"
        f"3) CURRENT BLENDER 3/4 ANGLE: `{os.path.abspath(angle34_png)}`\n"
        f"4) TARGET REF SECONDARY: `{os.path.abspath(ref_angle34)}`"
        f"{extra_render_block}"
        f"{extra_block}"
        f"{parity_block}\n"
        "Compare strictly against the reference photo(s):\n"
        "- Overall architectural typology, floor count, roof overhang/form/soffit, facade composition, and exact proportions (`zone_02`).\n"
        "- Arches/porticos/openings/glazing frames/doors/balustrades/sconces/deck steps (`zone_02`).\n"
        "- PBR material colors/grain (stucco, oak/teak timber, metal fascia, glass reflections) and exact lighting/sky mood — match daylight/sunset/twilight in the target ref (`zone_03`).\n"
        "- Site landscaping (gravel/grass/paving stones/potted plants/trees) AND when interior/cutaway/2D plans are present, strictly verify: (a) ALL rooms and staircases specified in `spatial_layout_contract.json` across every storey `F1..Fn` are present and clearly legible; (b) ALL exterior walls across `F1..Fn` have accurate FLOOR-LEVEL walkthrough doors / balcony doors vs raised windows per the contract (zero windows cutting through solid doors or cooking hoods); (c) room width/depth proportions, stair vertical continuity across storeys, and furniture axis/count (`along_x` vs `along_z`) match references & 2D plans (`zone_04`).\n"
        "Return ONLY ONE valid JSON object (no markdown fences) matching:\n"
        '{"visual_score_100": <int 0-100>, "exterior_score_100": <int 0-100>, "interior_score_100": <int 0-100|null>, "cutaway_score_100": <int 0-100|null>, '
        '"priority_zone": "zone_02"|"zone_03"|"zone_04", '
        '"summary": "<1 concise sentence>", '
        '"layout_mismatch_defects": [{"room": "...", "severity": "critical|major", "expected_from_ref": "...", "actual_in_render": "...", "fix_instruction": "..."}], '
        '"critical_defects": [{"target_zone": "zone_02"|"zone_03"|"zone_04", "object_or_area": "...", "issue": "...", "fix_instruction": "..."}], '
        '"major_defects": [{"target_zone": "zone_02"|"zone_03"|"zone_04", "object_or_area": "...", "issue": "...", "fix_instruction": "..."}], '
        '"minor_defects": [{"target_zone": "zone_02"|"zone_03"|"zone_04", "object_or_area": "...", "issue": "...", "fix_instruction": "..."}]}\n'
        "Be strict and honest: score >= 88 ONLY when exterior AND (if supplied) interior layout proportions, ALL 4-wall exterior doors vs windows, visible bathroom/closet/bedroom/kitchen fixtures, lighting mood, and landscaping closely match the target reference photography."
    )
    ok, raw, critic_s = _run_vlm_cli(prompt, provider=provider, model=model, add_dirs=add_dirs, timeout_s=180)
    parsed = _extract_first_json_object(raw)
    if parsed is None and ok:
        ok2, raw2, s2 = _run_vlm_cli(
            prompt + "\nIMPORTANT: Output raw JSON ONLY.",
            provider=provider,
            model=model,
            add_dirs=add_dirs,
            timeout_s=120,
        )
        critic_s = round(critic_s + s2, 2)
        parsed = _extract_first_json_object(raw2)
        raw = raw2
    if isinstance(parsed, dict) and parsed.get("visual_score_100") is None:
        # an error object (e.g. a provider 429 payload) is not a critic answer
        parsed = None

    if not parsed:
        return {
            "ok": False,
            "scored": False,
            "quota_exhausted": llm_guard.is_quota_error(raw),
            "critic_s": critic_s,
            "visual_score_100": 55,
            "exterior_score_100": 55,
            "interior_score_100": None,
            "cutaway_score_100": None,
            "priority_zone": "zone_02",
            "summary": "VLM multi-angle critic non-JSON fallback.",
            "layout_mismatch_defects": [],
            "critical_defects": [],
            "major_defects": [{"target_zone": "zone_02", "object_or_area": "facade", "issue": raw[:200], "fix_instruction": "Refine lighting, architectural proportions, and materials to match reference."}],
            "minor_defects": [],
            "est_usd_flash": _estimate_call_usd(len(prompt), 4 + len(extra_lines), len(raw), "gemini_flash_est"),
            "est_usd_pro": _estimate_call_usd(len(prompt), 4 + len(extra_lines), len(raw), "gemini_pro_est"),
        }

    raw_score = int(max(0, min(100, int(parsed.get("visual_score_100") or 55))))
    ext_score = int(max(0, min(100, int(parsed.get("exterior_score_100") if parsed.get("exterior_score_100") is not None else raw_score))))
    int_score = int(max(0, min(100, int(parsed["interior_score_100"])))) if parsed.get("interior_score_100") is not None else None
    cut_score = int(max(0, min(100, int(parsed["cutaway_score_100"])))) if parsed.get("cutaway_score_100") is not None else None

    score = raw_score
    if int_score is not None and cut_score is not None:
        score = min(raw_score, int(round(0.45 * ext_score + 0.30 * int_score + 0.25 * cut_score)))
    elif int_score is not None:
        score = min(raw_score, int(round(0.60 * ext_score + 0.40 * int_score)))
    elif cut_score is not None:
        score = min(raw_score, int(round(0.60 * ext_score + 0.40 * cut_score)))

    layout_defects = list(parsed.get("layout_mismatch_defects") or [])
    critical_defects = list(parsed.get("critical_defects") or [])
    major_defects = list(parsed.get("major_defects") or [])
    for ld in layout_defects:
        if isinstance(ld, dict):
            entry = {
                "target_zone": "zone_04",
                "object_or_area": str(ld.get("room") or "interior_layout"),
                "issue": f"Expected {ld.get('expected_from_ref', '')}; got {ld.get('actual_in_render', '')}",
                "fix_instruction": str(ld.get("fix_instruction") or "Align interior room & furniture layout with reference."),
            }
            if str(ld.get("severity") or "").strip().lower() == "critical" or any(
                kw in (str(ld.get("expected_from_ref") or "") + " " + str(ld.get("room") or "")).lower()
                for kw in ("missing", "door", "bath", "wc", "shower", "vanity", "blocked", "hidden")
            ):
                critical_defects.append(entry)
            else:
                major_defects.append(entry)

    pzone = str(parsed.get("priority_zone") or "zone_02").strip().lower()
    if pzone not in ("zone_02", "zone_03", "zone_04"):
        pzone = "zone_02"
    score, critical_defects = _apply_deterministic_parity_guardrail(score, critical_defects, parity_2d_3d)
    return {
        "ok": True,
        "scored": True,
        "critic_s": critic_s,
        "visual_score_100": score,
        "exterior_score_100": ext_score,
        "interior_score_100": int_score,
        "cutaway_score_100": cut_score,
        "priority_zone": pzone,
        "summary": str(parsed.get("summary") or ""),
        "layout_mismatch_defects": layout_defects,
        "critical_defects": critical_defects,
        "major_defects": major_defects,
        "minor_defects": list(parsed.get("minor_defects") or []),
        "est_usd_flash": _estimate_call_usd(len(prompt), 4 + len(extra_lines), len(raw), "gemini_flash_est"),
        "est_usd_pro": _estimate_call_usd(len(prompt), 4 + len(extra_lines), len(raw), "gemini_pro_est"),
    }


def vlm_interior_cutaway_audit(
    interior_png: str | None,
    cutaway_34_png: str | None,
    plan_ortho_png: str | None,
    user_photos: list[dict[str, str]],
    contract_path: str | None,
    round_idx: int,
    *,
    provider: str = "auto",
    model: str = "auto",
    harmonized_guidance: str = "",
    plan_2d_pngs: dict[str, str] | None = None,
    plan_ortho_by_storey: dict[str, str] | None = None,
    parity_2d_3d: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Dedicated Sovereign Interior, 4-Wall Openings, Bathroom Visibility & Room-Proportion VLM Audit."""
    add_dirs: list[str] = []
    render_lines: list[str] = []
    base_renders: list[tuple[str, str | None]] = [
        ("CURRENT RENDERED INTERIOR CAMERA (07_interior_hero)", interior_png),
        ("CURRENT RENDERED 3/4 PLAN CUTAWAY (08_floorplan_cutaway)", cutaway_34_png),
        ("CURRENT RENDERED ORTHO TOP-DOWN PLAN (09_plan_ortho_topdown — LEFT=X-, RIGHT=X+, TOP=REAR, BOT=FRONT)", plan_ortho_png),
    ]
    for sid, portho in sorted((plan_ortho_by_storey or {}).items()):
        base_renders.append((f"RENDERED 3D ORTHO CUTAWAY [{sid}]", portho))
    for idx_r, (lbl, rp) in enumerate(base_renders, start=1):
        if rp and os.path.isfile(rp):
            ap = os.path.abspath(rp)
            add_dirs.append(os.path.dirname(ap))
            render_lines.append(f"{idx_r}) {lbl}: `{ap}`")

    ref_lines: list[str] = []
    for item in user_photos or []:
        if not isinstance(item, dict) or not item.get("path"):
            continue
        ap = os.path.abspath(str(item["path"]))
        if os.path.isfile(ap):
            add_dirs.append(os.path.dirname(ap))
            role_lbl = str(item.get("role") or "reference").upper()
            ref_lines.append(f"- USER REFERENCE [{role_lbl}]: `{ap}`")
    for sid, p2d in sorted((plan_2d_pngs or {}).items()):
        if p2d and os.path.isfile(p2d):
            ap2 = os.path.abspath(p2d)
            add_dirs.append(os.path.dirname(ap2))
            ref_lines.append(f"- AUTHORITATIVE 2D PLAN [{sid}]: `{ap2}`")

    contract_line = ""
    if contract_path and os.path.isfile(contract_path):
        cp = os.path.abspath(contract_path)
        add_dirs.append(os.path.dirname(cp))
        contract_line = f"- UNIFIED SPATIAL CONTRACT JSON (`rooms`, `wall_openings`, `room_fixtures`): `{cp}`\n"

    harm_block = (
        f"\n{harmonized_guidance.strip()}\n"
        "IMPORTANT RECONCILIATION RULE: If a [HARMONIZED_TARGET] reference or approved reconciliation override is present above, "
        "judge room placement & privacy against the APPROVED HARMONIZED LAYOUT (do NOT penalize the render for fixing contradictions in raw input photos!).\n"
        if str(harmonized_guidance or "").strip()
        else ""
    )

    prompt = (
        f"You are an uncompromising Lead Architectural Interior & BIM Plan-Accuracy Auditor (Interior Audit Round {round_idx}).\n"
        "Inspect EVERY current render, EVERY user reference photo, AND the spatial layout contract using `read_file` BEFORE answering:\n"
        + "\n".join(render_lines)
        + "\n\nTARGET GROUND-TRUTH REFERENCES:\n"
        + "\n".join(ref_lines)
        + "\n"
        + contract_line
        + harm_block
        + "\nAudit these 6 MANDATORY HARD GATES rigorously (never sugarcoat):\n"
        "1) `missing_rooms_or_zones`: Is EVERY room/zone listed in `spatial_layout_contract.json` (`rooms`, `storeys.F1..Fn`, `stairs`) clearly present, furnished, and visible? Verify key program zones (living, kitchen/dining, bedrooms, bathrooms/WC with vanity+shower+toilet, hallways/lobbies, balconies, and stairs when `floors > 1`) match the contract & references.\n"
        "2) `opening_mismatch_defects`: Audit ALL exterior walls across EVERY storey `F1..Fn` and interior partitions against `wall_openings` & `interior_doors` in `spatial_layout_contract.json`. Verify walkthrough exterior/balcony doors reach floor level (`sill=0`) while raised/clerestory windows use contract sill heights, and zero windows intersect solid doors or cabinetry/range hoods.\n"
        "3) `proportion_and_layout_defects`: Using the ORTHO TOP-DOWN PLAN(S) (`09_plan_ortho_F*.png`, `09_plan_ortho_topdown`) + `08_floorplan_cutaway` vs the 2D plan PNGs, reference photos, and `spatial_layout_contract.json`, check width/depth ratio of each room on every storey, zero geometry floating outside the building envelope, AND fixture sizing/orientation (`along_x` vs `along_z`).\n"
        "4) `visibility_and_obstruction_defects`: Are sanitary zones/wet rooms or staircases hidden behind overly tall opaque partitions or wrong cut heights? If `floors > 1`, verify stairwells remain aligned and unobstructed between F1..Fn; if `floors == 1`, verify zero stray stair blocks exist.\n"
        "5) `photorealism_and_material_defects`: Evaluate true ArchViz photorealism strictly:\n"
        "   - (a) Real 5-channel PBR surface detail: do wood floors/islands/cabinets/decks, stone counters, terrazzo/tile floors, linen fabrics, and exterior paving/gravel show visible natural wood grain, weave, speckles, and stone relief (NOT flat untextured solid beige/grey plastic)?\n"
        "   - (b) Furniture craft & bevels: do sofas/beds/chairs have soft rounded cushions, cabinets/islands have recessed toe-kicks + overhanging stone/wood tops + door reveals, and do dining chairs/armchairs/stools/railings look crafted/CC0 rather than blocky sharp-edged boxes?\n"
        "   - (c) Botanical foliage & window sightlines: are indoor/porch plants real detailed botanical foliage (zero crude low-poly triangular/diamond blade leaves)? And through the glazed openings of `07_interior_hero`, do you see lush layered exterior trees & garden (NOT a flat empty green void)?\n"
        "   - (d) Daylight mood & camera framing: does `07_interior_hero` have bright natural window daylight, warm subtle bounce/pendants, and wide architectural framing matching the target interior/brief (NOT jammed behind furniture)?\n"
        "6) `architectural_circulation_and_logic_defects`: Verify topological sanity against `spatial_layout_contract.json` (`rooms`, `storeys`, `interior_doors`, `wall_openings`, `stairs`). HARD CRITICAL FAIL if ANY of these appear in `08_floorplan_cutaway` or `09_plan_ortho_*`:\n"
        "   - Hollow empty useless wall shafts/voids or balconies/furniture floating detached outside the structural perimeter.\n"
        "   - Bathrooms/WC with 0 interior doors, isolated rooms unreachable from living/corridor circulation, or bath access routed through dead shafts.\n"
        "   - Exterior floor-level glass doors exiting directly out of a WC/shower where the contract specifies only a high frosted clerestory window.\n"
        "   - Interior partitions bisecting contracted facade arched/glazed bays.\n"
        "   - Missing or misaligned stairwell openings in multi-storey houses (`floors > 1`), or stray stairs in a 1-story house.\n\n"
        "Return ONLY ONE valid JSON object (no markdown fences):\n"
        "{\n"
        '  "interior_score_100": <int 0-100>,\n'
        '  "cutaway_score_100": <int 0-100>,\n'
        '  "proportion_score_100": <int 0-100>,\n'
        '  "opening_accuracy_score_100": <int 0-100>,\n'
        '  "craft_material_score_100": <int 0-100>,\n'
        '  "combined_score_100": <int 0-100>,\n'
        '  "summary": "<1 concise sentence summarizing exact remaining gaps>",\n'
        '  "missing_rooms_or_zones": [{"room": "...", "issue": "...", "fix_instruction": "..."}],\n'
        '  "opening_mismatch_defects": [{"wall": "left|right|rear|front|interior", "expected": "...", "actual": "...", "fix_instruction": "..."}],\n'
        '  "proportion_and_layout_defects": [{"room_or_item": "...", "severity": "critical|major", "expected_ratio_or_axis": "...", "actual": "...", "fix_instruction": "..."}],\n'
        '  "visibility_and_obstruction_defects": [{"area": "...", "issue": "...", "fix_instruction": "..."}],\n'
        '  "photorealism_and_material_defects": [{"area": "...", "severity": "critical|major", "issue": "...", "fix_instruction": "..."}],\n'
        '  "architectural_circulation_and_logic_defects": [{"area": "...", "issue": "...", "fix_instruction": "..."}],\n'
        '  "major_defects": [{"target_zone": "zone_04", "object_or_area": "...", "issue": "...", "fix_instruction": "..."}]\n'
        "}"
    )

    ok, raw, critic_s = _run_vlm_cli(
        prompt,
        provider=provider,
        model=model,
        add_dirs=list(dict.fromkeys(add_dirs)),
        timeout_s=180,
    )
    parsed = _extract_first_json_object(raw)
    if parsed is None and ok:
        ok2, raw2, s2 = _run_vlm_cli(
            prompt + "\nIMPORTANT: Output raw JSON ONLY.",
            provider=provider,
            model=model,
            add_dirs=list(dict.fromkeys(add_dirs)),
            timeout_s=120,
        )
        critic_s = round(critic_s + s2, 2)
        parsed = _extract_first_json_object(raw2)
        raw = raw2
    if isinstance(parsed, dict) and all(
        parsed.get(k) is None for k in ("interior_score_100", "cutaway_score_100", "combined_score_100")
    ):
        # an error object (e.g. a provider 429 payload) is not an audit answer
        parsed = None

    if not parsed:
        return {
            "ok": False,
            "scored": False,
            "quota_exhausted": llm_guard.is_quota_error(raw),
            "critic_s": critic_s,
            "interior_score_100": 55,
            "cutaway_score_100": 55,
            "proportion_score_100": 55,
            "opening_accuracy_score_100": 50,
            "craft_material_score_100": 50,
            "combined_score_100": 53,
            "summary": "VLM interior audit non-JSON fallback.",
            "missing_rooms_or_zones": [],
            "opening_mismatch_defects": [],
            "proportion_and_layout_defects": [],
            "visibility_and_obstruction_defects": [],
            "photorealism_and_material_defects": [],
            "critical_defects": [{"target_zone": "zone_04", "object_or_area": "interior_audit", "issue": raw[:200], "fix_instruction": "Inspect reference photos and fix interior layout, PBR materials, CC0 furniture craft, bathroom visibility, and side/rear exterior doors."}],
            "major_defects": [],
        }

    def _clamp(k: str, default: int = 60) -> int:
        v = parsed.get(k)
        return max(0, min(100, int(v if v is not None else default)))

    int_s = _clamp("interior_score_100", 65)
    cut_s = _clamp("cutaway_score_100", 65)
    prop_s = _clamp("proportion_score_100", cut_s)
    open_s = _clamp("opening_accuracy_score_100", cut_s)
    craft_s = _clamp("craft_material_score_100", int_s)
    if craft_s < 60:
        int_s = min(int_s, 58)
    weighted = int(round(0.22 * int_s + 0.22 * cut_s + 0.18 * prop_s + 0.16 * open_s + 0.22 * craft_s))
    comb_raw = _clamp("combined_score_100", weighted)
    comb = min(comb_raw, weighted)

    missing = list(parsed.get("missing_rooms_or_zones") or [])
    opening_err = list(parsed.get("opening_mismatch_defects") or [])
    prop_err = list(parsed.get("proportion_and_layout_defects") or [])
    vis_err = list(parsed.get("visibility_and_obstruction_defects") or [])
    photo_err = list(parsed.get("photorealism_and_material_defects") or [])
    circ_err = list(parsed.get("architectural_circulation_and_logic_defects") or [])
    major = list(parsed.get("major_defects") or [])
    critical: list[dict[str, Any]] = []

    for item in missing:
        if isinstance(item, dict):
            critical.append({
                "target_zone": "zone_04",
                "object_or_area": str(item.get("room") or "missing_room"),
                "issue": str(item.get("issue") or "Room/fixture missing in cutaway or interior"),
                "fix_instruction": str(item.get("fix_instruction") or ""),
            })
    for item in opening_err:
        if isinstance(item, dict):
            critical.append({
                "target_zone": "zone_02",
                "object_or_area": f"wall_{item.get('wall', 'exterior')}",
                "issue": f"Expected {item.get('expected', '')}; got {item.get('actual', '')}",
                "fix_instruction": str(item.get("fix_instruction") or ""),
            })
    for item in vis_err:
        if isinstance(item, dict):
            critical.append({
                "target_zone": "zone_04",
                "object_or_area": str(item.get("area") or "cutaway_visibility"),
                "issue": str(item.get("issue") or "Fixture obstructed or cut plane too high"),
                "fix_instruction": str(item.get("fix_instruction") or ""),
            })
    for item in prop_err:
        if isinstance(item, dict):
            entry = {
                "target_zone": "zone_04",
                "object_or_area": str(item.get("room_or_item") or "room_proportions"),
                "issue": f"Expected {item.get('expected_ratio_or_axis', '')}; got {item.get('actual', '')}",
                "fix_instruction": str(item.get("fix_instruction") or ""),
            }
            if str(item.get("severity") or "").lower() == "critical":
                critical.append(entry)
            else:
                major.append(entry)
    for item in photo_err:
        if isinstance(item, dict):
            issue_txt = str(item.get("issue") or "Photorealism/material craft defect")
            entry = {
                "target_zone": "zone_04",
                "object_or_area": str(item.get("area") or "photorealism_material"),
                "issue": issue_txt,
                "fix_instruction": str(item.get("fix_instruction") or ""),
            }
            ilow = issue_txt.lower()
            is_hard = str(item.get("severity") or "").lower() == "critical" or any(
                kw in ilow for kw in ("flat", "untextured", "diamond", "void", "plastic", "boxy")
            )
            if is_hard:
                critical.append(entry)
            else:
                major.append(entry)
    for item in circ_err:
        if isinstance(item, dict):
            critical.append({
                "target_zone": "zone_01",
                "object_or_area": str(item.get("area") or "circulation_topology"),
                "issue": str(item.get("issue") or "Architectural circulation/privacy logic violation"),
                "fix_instruction": str(item.get("fix_instruction") or ""),
            })

    comb, critical = _apply_deterministic_parity_guardrail(comb, critical, parity_2d_3d)
    return {
        "ok": True,
        "scored": True,
        "critic_s": critic_s,
        "interior_score_100": int_s,
        "cutaway_score_100": cut_s,
        "proportion_score_100": prop_s,
        "opening_accuracy_score_100": open_s,
        "craft_material_score_100": craft_s,
        "combined_score_100": comb,
        "summary": str(parsed.get("summary") or ""),
        "missing_rooms_or_zones": missing,
        "opening_mismatch_defects": opening_err,
        "proportion_and_layout_defects": prop_err,
        "visibility_and_obstruction_defects": vis_err,
        "photorealism_and_material_defects": photo_err,
        "architectural_circulation_and_logic_defects": circ_err,
        "critical_defects": critical,
        "major_defects": major,
    }


def agent_edit_zone_with_vision(
    zone_path: str,
    render_path: str,
    ref_path: str,
    critique: dict[str, Any],
    round_idx: int,
    *,
    front_tags_summary: str = "",
    last_runtime_error: str = "",
    extra_images: list[str] | None = None,
    model: str = "auto",
    timeout_s: int = 180,
) -> dict[str, Any]:
    """Ask a Zone Specialist (`agy -p`) in a single Vision+Code stdout turn to emit an upgraded `zone_*.py`."""
    zone_file = os.path.basename(zone_path)
    zone_stem = os.path.splitext(zone_file)[0]
    with open(zone_path, "r", encoding="utf-8") as zf:
        backup_code = zf.read()

    defects_json = json.dumps(
        {
            "visual_score_100": critique.get("visual_score_100"),
            "summary": critique.get("summary") or "",
            "critical_defects": critique.get("critical_defects") or [],
            "major_defects": critique.get("major_defects") or [],
            "minor_defects": (critique.get("minor_defects") or [])[:3],
        },
        ensure_ascii=False,
    )
    err_section = (
        f"\nCRITICAL: The previous generated script failed in Blender with this error — FIX IT:\n{last_runtime_error}\n\n"
        if last_runtime_error
        else ""
    )
    img_paths = [os.path.abspath(render_path), os.path.abspath(ref_path)]
    for ex in extra_images or []:
        if ex and os.path.isfile(ex):
            img_paths.append(os.path.abspath(ex))
    img_lines = "\n".join(f"   - `{p}`" for p in img_paths)

    prompt = (
        f"You are Gauntlet Specialist for `{zone_file}` (Round {round_idx}).\n"
        f"1) Visually inspect ONLY these {len(img_paths)} images using `read_file`:\n"
        f"{img_lines}\n"
        "2) DO NOT call `edit_file`, `write_file`, or `run_command`. Reply in ONE turn with ONLY a single fenced "
        f"```python ... ``` code block containing the COMPLETE updated `{zone_file}`.\n\n"
        f"{err_section}"
        f"3) VLM Critic defects to address (focus strictly on `{zone_stem}`'s domain):\n{defects_json}\n\n"
        f"4) Base front facade object inventory (`ctx['collections']['arch'].objects` named `Box_<idx>_<tag>`):\n{front_tags_summary}\n\n"
        "5) Available helpers in `ctx['helpers']` inside `apply_zone(ctx)` (ALL coords Y-up: x=right, y=height, z=front):\n"
        "- `add_box(col, name, cx, cy, cz, sx, sy, sz, mat, mat_kind='facade', allow_bevel=True)` -> returns bpy Object\n"
        "- `add_cyl(col, name, cx, cy, cz, rx, ry, h, segs, mat, mat_kind='frame')` -> returns bpy Object\n"
        "- `add_sweep_profile(col, name, profile_2d, path_3d_yup, mat, mat_kind='cornice', closed_profile=True)` -> sweeps 2D `[(u,v),...]` along 3D Y-up polyline\n"
        "- `add_array_instance(col, name, base_obj, count, offset_yup=(dx, dy, dz))` -> creates `count` linked copies PLUS `base_obj`\n"
        "- `apply_bevel(obj, width=0.015, segments=3, angle_limit_deg=30.0)`\n"
        "- `make_mat(name, mat_kind, hex_color)`, `get_mat(kind, hex_color)`, `set_bsdf(mat, roughness=..., metallic=..., emission_color=..., emission_strength=...)`\n"
        "- `wire_5channel_pbr(mat, pack_dir, tile_scale=0.65, normal_strength=0.45)` -> CC0 5-ch PBR (`white_stucco`, `dark_slate`, `warm_teak`, `paver_concrete`, `lawn_grass`)\n"
        "- `add_spot_light(col, name, pos_yup, target_yup, energy=55.0, color_hex='#FFBC6E', spot_deg=58.0, blend=0.55)` -> physical architectural spotlight cones\n"
        "- `place_photoreal_asset(col, name, asset_key, pos_yup, target_height_m=..., rot_z_deg=...)` -> CC0 3D assets (`tree_hero`, `shrub_a/b/c`, `fern`, `grass`, `potted_a/b`, `boulder`, `sofa`, `coffee_table`)\n"
        "- `hide_arch_by_tags(tags, collections_keys=('arch',))` and `hide_arch_in_yup_box(x0, x1, y0, y1, z0, z1, exclude_tags=())`\n\n"
        "6) Key Rules:\n"
        "- Use `hide_arch_by_tags(...)` / `hide_arch_in_yup_box(...)` instead of raw Blender axis checks!\n"
        "- STRICT AST SANDBOX: Only import from `['bmesh', 'bpy', 'math', 'mathutils', 'random', 'typing']`. NEVER use `os`, `sys`, `subprocess`, `open`, `eval`, `exec`, `getattr`, `setattr`, or `delattr`.\n"
        f"- `apply_zone(ctx)` MUST exist and return a dict containing `'ok': True`.\n\n"
        f"CURRENT `{zone_file}`:\n"
        f"```python\n{backup_code}\n```\n\n"
        f"Output ONLY ONE ```python ... ``` code block with the complete improved `{zone_file}`."
    )
    add_dirs = [os.path.dirname(p) for p in img_paths]
    ok, out, edit_s = _run_agy_cli(prompt, model=model, add_dirs=add_dirs, timeout_s=timeout_s)
    new_code = _extract_python_code_block(out)
    extract_failed = False

    if not new_code and ok:
        retry_prompt = (
            "Your previous reply did not contain a valid ```python ... ``` block with `def apply_zone(ctx)`.\n"
            f"Reply IMMEDIATELY with ONLY ONE complete ```python ... ``` block updating `{zone_file}`."
        )
        ok2, out2, s2 = _run_agy_cli(prompt + "\n\n" + retry_prompt, model=model, add_dirs=add_dirs, timeout_s=120)
        edit_s = round(edit_s + s2, 2)
        out = out2 or out
        new_code = _extract_python_code_block(out2)

    if not new_code:
        extract_failed = True
        new_code = backup_code

    chk = gauntlet_backend.validate_zone_code_ast(new_code)
    changed = (not extract_failed) and (new_code.strip() != backup_code.strip())
    if extract_failed or not chk["ok"]:
        with open(zone_path, "w", encoding="utf-8") as zf:
            zf.write(backup_code)
        errs = (["No fenced ```python``` block with apply_zone found"] if extract_failed else []) + list(chk.get("errors") or [])
        return {
            "ok": False,
            "changed": False,
            "restored_backup": True,
            "ast_errors": errs,
            "edit_s": edit_s,
            "summary": out[:300],
            "est_usd_flash": _estimate_call_usd(len(prompt), len(img_paths), len(out), "gemini_flash_est"),
            "est_usd_pro": _estimate_call_usd(len(prompt), len(img_paths), len(out), "gemini_pro_est"),
        }

    with open(zone_path, "w", encoding="utf-8") as zf:
        zf.write(new_code.rstrip() + "\n")

    return {
        "ok": True,
        "changed": changed,
        "restored_backup": False,
        "ast_errors": [],
        "edit_s": edit_s,
        "summary": f"Single-turn Vision+Code update ({len(new_code)} chars).",
        "est_usd_flash": _estimate_call_usd(len(prompt), len(img_paths), len(out), "gemini_flash_est"),
        "est_usd_pro": _estimate_call_usd(len(prompt), len(img_paths), len(out), "gemini_pro_est"),
    }


def _load_font(size: int = 16):
    for cand in (
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ):
        if os.path.isfile(cand):
            try:
                return ImageFont.truetype(cand, size=size)
            except Exception:
                pass
    return ImageFont.load_default()


def _compose_progression_strip(frames: list[tuple[str, str, str]], out_path: str, title: str) -> str:
    n = len(frames)
    cw, ch = 420, 236
    pad, hdr = 14, 56
    canvas = Image.new("RGB", (n * cw + (n + 1) * pad, ch + hdr + pad * 2 + 28), (15, 19, 27))
    draw = ImageDraw.Draw(canvas)
    f_hdr = _load_font(18)
    f_lbl = _load_font(13)
    f_sub = _load_font(12)
    draw.text((pad, 14), title, fill=(246, 232, 196), font=f_hdr)

    for idx, (label, sublabel, img_p) in enumerate(frames):
        px = pad + idx * (cw + pad)
        py = hdr + pad
        if os.path.isfile(img_p):
            tile = Image.open(img_p).convert("RGB").resize((cw, ch), Image.Resampling.LANCZOS)
            canvas.paste(tile, (px, py))
        draw.rectangle([px, py, px + cw, py + 24], fill=(12, 16, 22))
        draw.text((px + 8, py + 4), label, fill=(170, 214, 255), font=f_lbl)
        draw.rectangle([px, py + ch, px + cw, py + ch + 26], fill=(22, 28, 38))
        draw.text((px + 8, py + ch + 5), sublabel, fill=(235, 240, 248), font=f_sub)

    canvas.save(out_path, format="PNG")
    return out_path


def run_single_zone_visual_pilot(
    project_dir: str,
    rev: str = "rev1",
    *,
    max_rounds: int | None = None,
    samples: int = 24,
    critic_model: str = "auto",
    agent_model: str = "auto",
) -> dict[str, Any]:
    """Run and benchmark the 1-Zone x 1-Camera x N-Round Closed-Loop Visual Critic Pilot."""
    from .. import model_registry

    resolved_rounds = (
        max(1, min(25, int(max_rounds)))
        if max_rounds is not None
        else model_registry.get_gauntlet_max_rounds()
    )
    t_wall0 = time.monotonic()
    spec, spath = E.load_spec(project_dir, rev)
    rdir = os.path.dirname(os.path.abspath(spath))
    gdir = os.path.join(rdir, "gauntlet")
    pilot_dir = os.path.join(gdir, "pilot_zone02")
    os.makedirs(pilot_dir, exist_ok=True)

    # Remove stale round_*.png renders so all frames belong strictly to this run
    for fname in os.listdir(pilot_dir):
        if fname.startswith("round_") and fname.endswith(".png"):
            try:
                os.remove(os.path.join(pilot_dir, fname))
            except OSError:
                pass

    ref_path = os.path.join(gdir, "ref_tiles", "ref_tile_1_front.png")
    if not os.path.isfile(ref_path):
        raise FileNotFoundError(f"Missing Nano Banana reference tile: {ref_path}")

    front_tags_summary = _summarize_front_arch_tags(spec)
    z_res = gauntlet_pipeline.scaffold_gauntlet_zones(project_dir, rev, overwrite=False)
    zone02_path = next(p for p in z_res["zone_paths"] if "zone_02_" in os.path.basename(p))
    with open(zone02_path, "r", encoding="utf-8") as zf:
        zone02_orig = zf.read()

    # Round 0: Current Before baseline
    r0_png = os.path.join(pilot_dir, "round_00_before.png")
    r0_rend = render_single_pilot_camera(project_dir, rev, r0_png, camera_name="01_hero_front.png", light_mode="blue_hour", samples=samples, apply_zones=True)
    r0_crit = vlm_visual_critique(r0_png, ref_path, 0, model=critic_model)
    print(
        f"[PILOT R0] render={r0_rend['render_s']}s critic={r0_crit['critic_s']}s "
        f"score={r0_crit['visual_score_100']}/100 crit={len(r0_crit['critical_defects'])} maj={len(r0_crit['major_defects'])}",
        flush=True,
    )

    rounds: list[dict[str, Any]] = [{
        "round": 0,
        "label": "Round 0 (Before)",
        "png_path": r0_png,
        "render_s": r0_rend["render_s"],
        "critic_s": r0_crit["critic_s"],
        "agent_s": 0.0,
        "agent_changed": False,
        "visual_score_100": r0_crit["visual_score_100"],
        "critical_count": len(r0_crit["critical_defects"]),
        "major_count": len(r0_crit["major_defects"]),
        "summary": r0_crit["summary"],
        "critique": r0_crit,
        "est_usd_flash": r0_crit["est_usd_flash"],
        "est_usd_pro": r0_crit["est_usd_pro"],
    }]

    cur_png = r0_png
    cur_crit = r0_crit
    best_round = rounds[0]
    best_code = zone02_orig
    last_runtime_error = ""

    for r_idx in range(1, resolved_rounds + 1):
        with open(zone02_path, "r", encoding="utf-8") as zf:
            pre_round_code = zf.read()

        agy_calls_round = 1
        edit_res = agent_edit_zone_with_vision(
            zone02_path,
            cur_png,
            ref_path,
            cur_crit,
            r_idx,
            front_tags_summary=front_tags_summary,
            last_runtime_error=last_runtime_error,
            model=agent_model,
        )
        # In-round Self-Repair (1): if AST or extraction failed, ask agent once immediately with exact error
        if not edit_res.get("ok"):
            ast_err = "; ".join(edit_res.get("ast_errors") or []) or "Code extraction failed"
            rep_res = agent_edit_zone_with_vision(
                zone02_path,
                cur_png,
                ref_path,
                cur_crit,
                r_idx,
                front_tags_summary=front_tags_summary,
                last_runtime_error=f"AST/Extract error on previous draft (FIX WITHOUT using getattr/setattr/forbidden imports): {ast_err}",
                model=agent_model,
            )
            agy_calls_round += 1
            rep_res["edit_s"] = round(edit_res["edit_s"] + rep_res["edit_s"], 2)
            rep_res["est_usd_flash"] = round(edit_res["est_usd_flash"] + rep_res["est_usd_flash"], 5)
            rep_res["est_usd_pro"] = round(edit_res["est_usd_pro"] + rep_res["est_usd_pro"], 5)
            rep_res["self_repaired_in_round"] = bool(rep_res.get("ok"))
            edit_res = rep_res

        out_png = os.path.join(pilot_dir, f"round_{r_idx:02d}.png")
        try:
            rend_res = render_single_pilot_camera(project_dir, rev, out_png, camera_name="01_hero_front.png", light_mode="blue_hour", samples=samples, apply_zones=True)
            z02_rep = next((zr["report"] for zr in rend_res.get("zone_reports") or [] if "zone_02_" in zr.get("zone", "")), {})
            if z02_rep.get("ok") is False:
                tb = z02_rep.get("traceback") or ""
                raise RuntimeError(f"Zone 02 runtime error: {z02_rep.get('error')}\n{tb}")
            last_runtime_error = ""
        except Exception as exc:
            err_tail = str(exc)[-500:]
            # In-round Self-Repair (2): retry once in same round with Blender traceback before falling back
            rep_res = agent_edit_zone_with_vision(
                zone02_path,
                cur_png,
                ref_path,
                cur_crit,
                r_idx,
                front_tags_summary=front_tags_summary,
                last_runtime_error=f"Blender runtime error on previous draft (FIX THIS): {err_tail}",
                model=agent_model,
            )
            agy_calls_round += 1
            edit_res["edit_s"] = round(edit_res["edit_s"] + rep_res["edit_s"], 2)
            edit_res["est_usd_flash"] = round(edit_res["est_usd_flash"] + rep_res["est_usd_flash"], 5)
            edit_res["est_usd_pro"] = round(edit_res["est_usd_pro"] + rep_res["est_usd_pro"], 5)
            repaired_ok = False
            if rep_res.get("ok"):
                try:
                    rend_res = render_single_pilot_camera(project_dir, rev, out_png, camera_name="01_hero_front.png", light_mode="blue_hour", samples=samples, apply_zones=True)
                    z02_rep = next((zr["report"] for zr in rend_res.get("zone_reports") or [] if "zone_02_" in zr.get("zone", "")), {})
                    if z02_rep.get("ok") is False:
                        tb = z02_rep.get("traceback") or ""
                        raise RuntimeError(f"Zone 02 runtime error: {z02_rep.get('error')}\n{tb}")
                    repaired_ok = True
                    edit_res["changed"] = rep_res.get("changed", True)
                    edit_res["self_repaired_in_round"] = True
                    last_runtime_error = ""
                except Exception as exc2:
                    err_tail = str(exc2)[-500:]
            if not repaired_ok:
                # Restore pre-round code cleanly and record failed iteration without halting
                with open(zone02_path, "w", encoding="utf-8") as zf:
                    zf.write(pre_round_code)
                rend_res = render_single_pilot_camera(project_dir, rev, out_png, camera_name="01_hero_front.png", light_mode="blue_hour", samples=samples, apply_zones=True)
                edit_res["runtime_error_restored"] = err_tail
                edit_res["changed"] = False
                last_runtime_error = err_tail

        with open(zone02_path, "r", encoding="utf-8") as zf:
            round_code = zf.read()

        crit_res = vlm_visual_critique(out_png, ref_path, r_idx, model=critic_model)
        agy_calls_round += 1  # +1 for critic call
        rec = {
            "round": r_idx,
            "label": f"Round {r_idx}",
            "png_path": out_png,
            "render_s": rend_res["render_s"],
            "critic_s": crit_res["critic_s"],
            "agent_s": edit_res["edit_s"],
            "agent_changed": edit_res["changed"],
            "agy_calls_round": agy_calls_round,
            "visual_score_100": crit_res["visual_score_100"],
            "critical_count": len(crit_res["critical_defects"]),
            "major_count": len(crit_res["major_defects"]),
            "summary": crit_res["summary"],
            "critique": crit_res,
            "edit_res": edit_res,
            "est_usd_flash": round(crit_res["est_usd_flash"] + edit_res["est_usd_flash"], 5),
            "est_usd_pro": round(crit_res["est_usd_pro"] + edit_res["est_usd_pro"], 5),
        }
        rounds.append(rec)
        err_msg = edit_res.get("runtime_error_restored") or (",".join(edit_res.get("ast_errors") or []))
        err_part = f" err={err_msg[-120:]}" if err_msg else ""
        print(
            f"[PILOT R{r_idx}] render={rec['render_s']}s agent={rec['agent_s']}s critic={rec['critic_s']}s "
            f"changed={rec['agent_changed']} score={rec['visual_score_100']}/100 "
            f"crit={rec['critical_count']} maj={rec['major_count']}{err_part}",
            flush=True,
        )
        cur_png = out_png
        cur_crit = crit_res
        if rec["visual_score_100"] >= best_round["visual_score_100"]:
            best_round = rec
            best_code = round_code
        if len(crit_res["critical_defects"]) == 0 and crit_res["visual_score_100"] >= 90:
            break

    # Persist best code snapshot and restore best code if final round regressed
    best_code_path = os.path.join(pilot_dir, "zone_02_best_pilot.py")
    with open(best_code_path, "w", encoding="utf-8") as bcf:
        bcf.write(best_code)
    restored_best_at_end = False
    if rounds[-1]["round"] != best_round["round"] and rounds[-1]["visual_score_100"] < best_round["visual_score_100"]:
        with open(zone02_path, "w", encoding="utf-8") as zf:
            zf.write(best_code)
        restored_best_at_end = True

    total_wall_s = round(time.monotonic() - t_wall0, 2)
    total_flash_usd = round(sum(r["est_usd_flash"] for r in rounds), 4)
    total_pro_usd = round(sum(r["est_usd_pro"] for r in rounds), 4)
    agy_calls_total = 1 + sum(
        int(r.get("agy_calls_round") or 2) for r in rounds[1:]
    )

    frames = [("Target: Nano Banana", "Reference Tile 1", ref_path)]
    for r in rounds:
        frames.append((
            r["label"],
            f"VLM={r['visual_score_100']} | Crit={r['critical_count']} Maj={r['major_count']} | {r['render_s']}s",
            r["png_path"],
        ))
    strip_path = os.path.join(pilot_dir, "pilot_progression_strip.png")
    _compose_progression_strip(
        frames,
        strip_path,
        f"1-ZONE x 1-CAM CLOSED-LOOP PILOT · SCORE {rounds[0]['visual_score_100']} -> BEST {best_round['visual_score_100']} ({round(total_wall_s/60.0, 2)} min)",
    )

    # Save backup of initial zone_02 before pilot inside pilot_dir
    with open(os.path.join(pilot_dir, "zone_02_before_pilot.py"), "w", encoding="utf-8") as bf:
        bf.write(zone02_orig)

    summary = {
        "ok": True,
        "pilot_dir": pilot_dir,
        "strip_path": strip_path,
        "best_png_path": best_round["png_path"],
        "best_code_path": best_code_path,
        "restored_best_at_end": restored_best_at_end,
        "total_wall_s": total_wall_s,
        "total_wall_min": round(total_wall_s / 60.0, 2),
        "max_rounds_setting": resolved_rounds,
        "rounds_executed": len(rounds) - 1,
        "score_before": rounds[0]["visual_score_100"],
        "score_after": rounds[-1]["visual_score_100"],
        "best_round": best_round["round"],
        "best_score": best_round["visual_score_100"],
        "agy_cli_calls": agy_calls_total,
        "est_cloud_usd_flash": total_flash_usd,
        "est_cloud_usd_pro": total_pro_usd,
        "rounds": rounds,
    }
    metrics_path = os.path.join(pilot_dir, "pilot_metrics.json")
    _write_json(metrics_path, summary)
    return {**summary, "metrics_path": metrics_path}


def run_multi_zone_visual_gauntlet(
    project_dir: str,
    rev: str = "rev1",
    *,
    max_rounds: int | None = None,
    draft_samples: int = 32,
    final_samples: int = 192,
    critic_model: str = "auto",
    agent_model: str = "auto",
    target_score: int = 88,
) -> dict[str, Any]:
    """Flagship Multi-Zone x Multi-Angle Visual Closed-Loop Gauntlet + 192-spp Cinema Hero Showcase."""
    from .. import model_registry
    from .archviz import postfx

    resolved_rounds = (
        max(1, min(25, int(max_rounds)))
        if max_rounds is not None
        else model_registry.get_gauntlet_max_rounds()
    )
    t_wall0 = time.monotonic()
    spec, spath = E.load_spec(project_dir, rev)
    rdir = os.path.dirname(os.path.abspath(spath))
    gdir = os.path.join(rdir, "gauntlet")
    cine_dir = os.path.join(gdir, "cinema_gauntlet")
    os.makedirs(cine_dir, exist_ok=True)
    for fn in os.listdir(cine_dir):
        if fn.startswith(("round_", "final_")) and fn.endswith(".png"):
            try:
                os.remove(os.path.join(cine_dir, fn))
            except OSError:
                pass

    ref_front = os.path.join(gdir, "ref_tiles", "ref_tile_1_front.png")
    ref_angle = os.path.join(gdir, "ref_tiles", "ref_tile_2_angle34.png")
    if not os.path.isfile(ref_front) or not os.path.isfile(ref_angle):
        raise FileNotFoundError(f"Missing Nano Banana reference tiles in {os.path.dirname(ref_front)}")

    front_tags_summary = _summarize_front_arch_tags(spec)
    z_res = gauntlet_pipeline.scaffold_gauntlet_zones(project_dir, rev, overwrite=False)
    zone_map = {
        k: next(p for p in z_res["zone_paths"] if f"{k}_" in os.path.basename(p))
        for k in ("zone_01", "zone_02", "zone_03", "zone_04")
    }

    def _snapshot_zones() -> dict[str, str]:
        out = {}
        for k, p in zone_map.items():
            with open(p, "r", encoding="utf-8") as zf:
                out[k] = zf.read()
        return out

    def _restore_zones(snap: dict[str, str]) -> None:
        for k, code in snap.items():
            with open(zone_map[k], "w", encoding="utf-8") as zf:
                zf.write(code)

    def _render_pair(prefix: str, samples: int, res_scale: float = 1.0) -> tuple[dict[str, Any], dict[str, Any]]:
        pf = os.path.join(cine_dir, f"{prefix}_front.png")
        pa = os.path.join(cine_dir, f"{prefix}_angle34.png")
        rf = render_single_pilot_camera(project_dir, rev, pf, camera_name="01_hero_front.png", light_mode="blue_hour", samples=samples, res_scale=res_scale, apply_zones=True)
        ra = render_single_pilot_camera(project_dir, rev, pa, camera_name="02_angle_34_hero.png", light_mode="blue_hour", samples=samples, res_scale=res_scale, apply_zones=True)
        return rf, ra

    def _check_zone_err(rres: dict[str, Any], zkey: str) -> str | None:
        for zr in rres.get("zone_reports") or []:
            if f"{zkey}_" in str(zr.get("zone") or ""):
                rep = zr.get("report") or {}
                if rep.get("ok") is False:
                    return f"{zkey} runtime error: {rep.get('error')}\n{rep.get('traceback') or ''}"
        return None

    r0_rf, r0_ra = _render_pair("round_00_before", draft_samples)
    r0_crit = vlm_multi_angle_critique(r0_rf["png_path"], r0_ra["png_path"], ref_front, ref_angle, 0, model=critic_model)
    print(
        f"[CINEMA R0] render={round(r0_rf['render_s'] + r0_ra['render_s'], 2)}s critic={r0_crit['critic_s']}s "
        f"score={r0_crit['visual_score_100']}/100 priority={r0_crit['priority_zone']} "
        f"crit={len(r0_crit['critical_defects'])} maj={len(r0_crit['major_defects'])}",
        flush=True,
    )

    rounds: list[dict[str, Any]] = [{
        "round": 0,
        "label": "Round 0 (Photoreal Init)",
        "target_zone": r0_crit["priority_zone"],
        "png_path": r0_rf["png_path"],
        "angle34_path": r0_ra["png_path"],
        "render_s": round(r0_rf["render_s"] + r0_ra["render_s"], 2),
        "critic_s": r0_crit["critic_s"],
        "agent_s": 0.0,
        "agent_changed": False,
        "agy_calls_round": 1,
        "visual_score_100": r0_crit["visual_score_100"],
        "critical_count": len(r0_crit["critical_defects"]),
        "major_count": len(r0_crit["major_defects"]),
        "mesh_qa": r0_rf.get("mesh_qa") or {},
        "summary": r0_crit["summary"],
        "critique": r0_crit,
        "est_usd_flash": r0_crit["est_usd_flash"],
        "est_usd_pro": r0_crit["est_usd_pro"],
    }]

    cur_front = r0_rf["png_path"]
    cur_angle = r0_ra["png_path"]
    cur_crit = r0_crit
    best_round = rounds[0]
    best_snap = _snapshot_zones()
    last_runtime_error = ""
    cycle_order = ("zone_02", "zone_04", "zone_03")

    for r_idx in range(1, resolved_rounds + 1):
        # Choose priority zone from critic unless repeating same zone >2 times in a row without jump
        tzone = cur_crit.get("priority_zone") or cycle_order[(r_idx - 1) % len(cycle_order)]
        if r_idx >= 3 and rounds[-1].get("target_zone") == tzone and rounds[-2].get("target_zone") == tzone:
            tzone = cycle_order[(cycle_order.index(tzone) + 1) % len(cycle_order)] if tzone in cycle_order else "zone_04"
        zpath = zone_map[tzone]
        pre_snap = _snapshot_zones()

        agy_calls_round = 1
        edit_res = agent_edit_zone_with_vision(
            zpath,
            cur_front,
            ref_front,
            cur_crit,
            r_idx,
            front_tags_summary=front_tags_summary,
            last_runtime_error=last_runtime_error,
            extra_images=[cur_angle, ref_angle],
            model=agent_model,
            timeout_s=240,
        )
        if not edit_res.get("ok"):
            ast_err = "; ".join(edit_res.get("ast_errors") or []) or "Code extraction failed"
            rep_res = agent_edit_zone_with_vision(
                zpath,
                cur_front,
                ref_front,
                cur_crit,
                r_idx,
                front_tags_summary=front_tags_summary,
                last_runtime_error=f"AST/Extract error (FIX WITHOUT getattr/setattr/forbidden imports): {ast_err}",
                extra_images=[cur_angle, ref_angle],
                model=agent_model,
                timeout_s=180,
            )
            agy_calls_round += 1
            rep_res["edit_s"] = round(edit_res["edit_s"] + rep_res["edit_s"], 2)
            rep_res["est_usd_flash"] = round(edit_res["est_usd_flash"] + rep_res["est_usd_flash"], 5)
            rep_res["est_usd_pro"] = round(edit_res["est_usd_pro"] + rep_res["est_usd_pro"], 5)
            rep_res["self_repaired_in_round"] = bool(rep_res.get("ok"))
            edit_res = rep_res

        prefix = f"round_{r_idx:02d}"
        try:
            rf, ra = _render_pair(prefix, draft_samples)
            zerr = _check_zone_err(rf, tzone) or _check_zone_err(ra, tzone)
            if zerr:
                raise RuntimeError(zerr)
            last_runtime_error = ""
        except Exception as exc:
            err_tail = str(exc)[-500:]
            rep_res = agent_edit_zone_with_vision(
                zpath,
                cur_front,
                ref_front,
                cur_crit,
                r_idx,
                front_tags_summary=front_tags_summary,
                last_runtime_error=f"Blender runtime error on previous draft (FIX THIS): {err_tail}",
                extra_images=[cur_angle, ref_angle],
                model=agent_model,
                timeout_s=180,
            )
            agy_calls_round += 1
            edit_res["edit_s"] = round(edit_res["edit_s"] + rep_res["edit_s"], 2)
            edit_res["est_usd_flash"] = round(edit_res["est_usd_flash"] + rep_res["est_usd_flash"], 5)
            edit_res["est_usd_pro"] = round(edit_res["est_usd_pro"] + rep_res["est_usd_pro"], 5)
            repaired_ok = False
            if rep_res.get("ok"):
                try:
                    rf, ra = _render_pair(prefix, draft_samples)
                    zerr2 = _check_zone_err(rf, tzone) or _check_zone_err(ra, tzone)
                    if zerr2:
                        raise RuntimeError(zerr2)
                    repaired_ok = True
                    edit_res["changed"] = rep_res.get("changed", True)
                    edit_res["self_repaired_in_round"] = True
                    last_runtime_error = ""
                except Exception as exc2:
                    err_tail = str(exc2)[-500:]
            if not repaired_ok:
                _restore_zones(pre_snap)
                rf, ra = _render_pair(prefix, draft_samples)
                edit_res["runtime_error_restored"] = err_tail
                edit_res["changed"] = False
                last_runtime_error = err_tail

        crit_res = vlm_multi_angle_critique(rf["png_path"], ra["png_path"], ref_front, ref_angle, r_idx, model=critic_model)
        agy_calls_round += 1
        rec = {
            "round": r_idx,
            "label": f"Round {r_idx} ({tzone})",
            "target_zone": tzone,
            "png_path": rf["png_path"],
            "angle34_path": ra["png_path"],
            "render_s": round(rf["render_s"] + ra["render_s"], 2),
            "critic_s": crit_res["critic_s"],
            "agent_s": edit_res["edit_s"],
            "agent_changed": edit_res["changed"],
            "agy_calls_round": agy_calls_round,
            "visual_score_100": crit_res["visual_score_100"],
            "critical_count": len(crit_res["critical_defects"]),
            "major_count": len(crit_res["major_defects"]),
            "mesh_qa": rf.get("mesh_qa") or {},
            "summary": crit_res["summary"],
            "critique": crit_res,
            "edit_res": edit_res,
            "est_usd_flash": round(crit_res["est_usd_flash"] + edit_res["est_usd_flash"], 5),
            "est_usd_pro": round(crit_res["est_usd_pro"] + edit_res["est_usd_pro"], 5),
        }
        rounds.append(rec)
        print(
            f"[CINEMA R{r_idx} {tzone}] render={rec['render_s']}s agent={rec['agent_s']}s critic={rec['critic_s']}s "
            f"changed={rec['agent_changed']} score={rec['visual_score_100']}/100 "
            f"crit={rec['critical_count']} maj={rec['major_count']}",
            flush=True,
        )
        cur_front = rf["png_path"]
        cur_angle = ra["png_path"]
        cur_crit = crit_res
        if rec["visual_score_100"] >= best_round["visual_score_100"]:
            best_round = rec
            best_snap = _snapshot_zones()
        if len(crit_res["critical_defects"]) == 0 and crit_res["visual_score_100"] >= int(target_score):
            break

    # Restore best-scoring zone snapshot before rendering high-sample 192-spp Cinema Hero Pass
    _restore_zones(best_snap)
    f_rf, f_ra = _render_pair("final_raw", final_samples, res_scale=1.875)
    final_front_post = os.path.join(cine_dir, "final_01_hero_front_192spp.png")
    final_angle_post = os.path.join(cine_dir, "final_02_angle_34_192spp.png")
    twilight_cfg = {
        "contrast": 0.08,
        "saturation": 1.05,
        "gamma": 1.0,
        "bloom": {"threshold": 0.90, "radius_frac": 0.010, "strength": 0.12},
        "sharpen": {"radius_frac": 0.0005, "amount": 0.35, "threshold": 2},
        "vignette": 0.08,
    }
    postfx.process(f_rf["png_path"], final_front_post, twilight_cfg)
    postfx.process(f_ra["png_path"], final_angle_post, twilight_cfg)

    showcase_res = gauntlet_pipeline.render_6camera_gauntlet_pass(
        project_dir,
        rev,
        pass_name="round_02_photoreal_cinema",
        apply_zones=True,
        samples=96,
        res_scale=1.0,
    )

    total_wall_s = round(time.monotonic() - t_wall0, 2)
    frames = [("Target: Nano Banana", "Reference Tile 1", ref_front)]
    for r in rounds:
        frames.append((r["label"], f"VLM={r['visual_score_100']} | Crit={r['critical_count']} | {r['render_s']}s", r["png_path"]))
    frames.append(("Final 192-spp 1080p", f"Best R{best_round['round']} ({best_round['visual_score_100']}/100)", final_front_post))
    strip_path = os.path.join(cine_dir, "cinema_progression_strip.png")
    _compose_progression_strip(
        frames,
        strip_path,
        f"MULTI-ZONE PHOTOREAL GAUNTLET · SCORE {rounds[0]['visual_score_100']} -> BEST {best_round['visual_score_100']} ({round(total_wall_s/60.0, 2)} min)",
    )

    summary = {
        "ok": True,
        "cinema_dir": cine_dir,
        "strip_path": strip_path,
        "final_front_192spp": final_front_post,
        "final_angle_192spp": final_angle_post,
        "final_192spp_render_s": round(f_rf["render_s"] + f_ra["render_s"], 2),
        "showcase_grid": showcase_res["showcase_grid"],
        "showcase_dir": showcase_res["out_dir"],
        "mesh_qa": f_rf.get("mesh_qa") or {},
        "total_wall_s": total_wall_s,
        "total_wall_min": round(total_wall_s / 60.0, 2),
        "max_rounds_setting": resolved_rounds,
        "rounds_executed": len(rounds) - 1,
        "best_round": best_round["round"],
        "best_score": best_round["visual_score_100"],
        "agy_cli_calls": sum(int(r.get("agy_calls_round") or 1) for r in rounds),
        "est_cloud_usd_flash": round(sum(r["est_usd_flash"] for r in rounds), 4),
        "est_cloud_usd_pro": round(sum(r["est_usd_pro"] for r in rounds), 4),
        "rounds": rounds,
    }
    metrics_path = os.path.join(cine_dir, "cinema_metrics.json")
    _write_json(metrics_path, summary)
    return {**summary, "metrics_path": metrics_path}
