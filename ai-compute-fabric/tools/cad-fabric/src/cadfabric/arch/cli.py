"""CLI entry point for `cadfabric arch`."""
from .. import tunables as _tn
import argparse
import json
import os
import sys
from . import engine, nl_planner, sandbox
from .render_views import find_main_interior_render


def cmd_setup(a):
    """Check the architecture environment for real (every library imported, Blender found); --install builds it; --backend docker builds the sandbox image."""
    from . import env_check
    if a.backend == "docker":
        img = sandbox.ensure_arch_image(log=print)
        print(f"OK  docker arch image: {img}")
        return 0
    if a.install:
        try:
            rep = env_check.install(target=a.target, wheelhouse=a.wheelhouse)
        except Exception as e:  # noqa: BLE001
            print("FAIL install: %s" % e)
            return 1
        print("installed into %s" % rep["target"])
    else:
        rep = env_check.check()
    rc = env_check.report(rep)
    if rc == 0 and a.backend != "local" and rep["python"] is None:
        return 1
    return rc


def cmd_validate(a):
    res = engine.validate_project(a.project, rev=a.rev)
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0 if res["ok"] else 2


def cmd_qto(a):
    res = engine.run_qto_and_estimate(a.project, rev=a.rev, pricebook_path=a.pricebook, backend=a.backend)
    print(json.dumps(res, ensure_ascii=False, indent=2))
    if getattr(a, "require_complete", False):
        est = res.get("estimate") or res.get("golden") or {}
        miss = (est.get("mode_2_detailed_boq_summary") or {}).get("missing_or_unapproved_items") or est.get("missing_items") or []
        if miss:
            return 3
    return 0


def cmd_build(a):
    try:
        res = engine.build_full_bim_package(
            a.project, rev=a.rev, mirror=bool(a.mirror_lot), pricebook_path=a.pricebook, backend=a.backend
        )
    except ValueError as e:
        print("VALIDATION ERROR:", e, file=sys.stderr)
        return 2
    except RuntimeError as e:
        print("BUILD ERROR:", e, file=sys.stderr)
        return 4
    print(json.dumps(res, ensure_ascii=False, indent=2))
    if not res["checks"]["all_ok"]:
        return 4
    if getattr(a, "require_complete", False) and res["estimate_summary"]["missing_gates_count"] > 0:
        return 3
    return 0


def cmd_approve(a):
    try:
        res = engine.record_role_approval(a.project, a.rev, a.role, a.by, license_id=a.license_id, note=a.note)
    except ValueError as e:
        print("APPROVAL REJECTED:", e, file=sys.stderr)
        return 2
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


def cmd_needs(a):
    """List the data the flow needs from the user and its status; --planning/--attach fill it in."""
    from . import data_needs as DN
    import shutil
    try:
        if a.planning:
            DN.save_planning(a.project, dict(kv.split("=", 1) for kv in a.planning))
        if a.location:
            DN.save_location(a.project, dict(kv.split("=", 1) for kv in a.location))
        for need, path in (x.split("=", 1) for x in (a.attach or [])):
            with open(path, "rb") as f:
                print(json.dumps(DN.save_attachment(a.project, need, os.path.basename(path), f.read()), ensure_ascii=False))
    except (ValueError, OSError) as e:
        print("KHÔNG LƯU ĐƯỢC:", e, file=sys.stderr)
        return 2
    items = DN.needs(a.project, a.rev)
    mark = {"du": "✓", "thieu": "✗", "gia_dinh": "~", "loi": "!"}
    for x in items:
        print("%s %-18s [%s] %s — %s" % (mark.get(x["status"], "?"), x["id"], x["step"], x["title_vi"], x["detail"]))
        if x["status"] != "du":
            print("    cần: " + x["how_vi"] + "  → " + x["put_in"])
    sm = DN.summary(items)
    print("\nđủ %d/%d; còn mở (chặn kết luận chuyên nghiệp): %s" % (sm["counts"]["du"], sm["total"], ", ".join(sm["blocking_open"]) or "không"))
    return 0 if sm["professional_grade"] else 1


def cmd_compare(a):
    """Machine-vs-person comparison: pack (blind), scan, template, score, table, backlog. Never scores by itself."""
    from . import compare_mode as C
    try:
        if a.action == "pack":
            res = C.blind_pack(a.machine, a.peer, a.out, trial=a.trial)
        elif a.action == "scan":
            res = C.scan_blind(a.out)
        elif a.action == "score":
            res = C.record_scores(a.out, a.scores, a.scorer, a.cert, a.code, dict(kv.split("=", 1) for kv in (a.value or [])))
        elif a.action == "table":
            res = C.results_table(a.out, a.out.rstrip("/\\") + ".KEY.json", a.scores)
        else:
            return 2
    except (ValueError, OSError, KeyError) as e:
        print("KHÔNG THỰC HIỆN ĐƯỢC:", e, file=sys.stderr)
        return 2
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


def cmd_render(a):
    res = engine.render_architectural_views(a.project, rev=a.rev, samples=a.samples)
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


def cmd_package(a):
    res = engine.package_handover_zip(a.project, rev=a.rev, out_zip=a.out)
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


def cmd_video(a):
    res = engine.render_architectural_video(
        a.project, rev=a.rev, out_mp4=a.out, samples=a.samples, frames_per_act=a.frames_per_act
    )
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


def cmd_diff(a):
    if getattr(a, "patch_file", ""):
        with open(a.patch_file, encoding="utf-8") as f:
            patch = json.load(f)
    else:
        patch = json.loads(a.patch_json) if a.patch_json else {"operations": []}
    meta = dict(patch.get("meta") or {})
    for k_cli, k_meta in (("reason", "reason"), ("requested_by", "requested_by"), ("source", "source")):
        if getattr(a, k_cli, ""):
            meta[k_meta] = getattr(a, k_cli)
    if meta:
        patch = dict(patch, meta=meta)
    res = engine.patch_and_diff(a.project, a.from_rev, a.to_rev, patch, pricebook_path=a.pricebook, backend=a.backend)
    if not (res.get("revision_log") or {}).get("reason_recorded"):
        print("CẢNH BÁO: bản sửa không ghi lý do (--reason / --requested-by / --source) — văn phòng không học được từ lần sửa này.", file=sys.stderr)
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


def cmd_studio(a):
    from .studio import runner
    if a.show:
        pl, src = runner.load_pipeline(a.project or None)
        from .studio import tools as st_tools
        print(json.dumps({"source": src, "errors": runner.validate_pipeline(pl, a.project or None), "pipeline": pl,
                          "checks": st_tools.load_checks(a.project or None), "checks_layers": st_tools.checks_source(a.project or None)},
                         ensure_ascii=False, indent=2))
        return 0
    if a.validate:
        with open(a.validate, encoding="utf-8") as f:
            errs = runner.validate_pipeline(json.load(f))
        print(json.dumps({"ok": not errs, "errors": errs}, ensure_ascii=False, indent=2))
        return 0 if not errs else 2
    if a.decide:
        print(json.dumps(runner.decide(a.project, a.rev, a.round, a.decide, a.decision, a.by, a.note), ensure_ascii=False, indent=2))
        return 0
    if a.apply_round:
        print(json.dumps(runner.apply_round(a.project, a.rev, a.apply_round, build=not a.no_build), ensure_ascii=False, indent=2))
        return 0
    res = runner.run_studio(a.project, rev=a.rev or None, apply=a.apply, max_rounds=a.rounds or None, build=not a.no_build)
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


def cmd_learn(a):
    from . import practice_learning as pl
    if a.approve:
        out = pl.approve(a.approve, a.by)
    elif a.reject:
        out = pl.reject(a.reject, a.reason or "")
    elif a.checklist:
        out = pl.review_checklist()
    else:
        out = pl.scan(a.root if not a.project else [a.project])
        led = pl.load_ledger()
        out["ledger"] = {k: {"status": v["status"], "kind": v["kind"], "text_vi": v["text_vi"]} for k, v in led["proposals"].items()}
    print(json.dumps(out, ensure_ascii=False, indent=2, default=str))
    return 0


def cmd_prices_template(a):
    from .inputs_intake import price_template
    tpl = price_template(a.project, a.rev)
    out = a.out or os.path.join(a.project, "bang_gia_can_nhap.json")
    with open(out, "w", encoding="utf-8") as f:
        json.dump(tpl, f, ensure_ascii=False, indent=2)
    print(json.dumps({"template": os.path.abspath(out), "codes_to_price": sorted(tpl["work_rates_vnd"]),
                      "engineer_items_not_prices": sorted(tpl["_cho_ky_su_khong_phai_gia"]),
                      "next": f"điền price_vnd + source_id + effective_from rồi lưu thành {os.path.join(os.path.abspath(a.project), 'pricebook.json')}"},
                     ensure_ascii=False, indent=2))
    return 0


def cmd_import_ifc(a):
    """Import an external IFC as a new revision (runs in the architecture Python: needs ifcopenshell)."""
    import subprocess
    from . import sandbox
    from ..cq_backend import NOWIN
    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    env = dict(os.environ, PYTHONPATH=os.pathsep.join([root] + [x for x in [os.environ.get("PYTHONPATH")] if x]))
    argv = [sandbox.local_arch_python(), "-m", "cadfabric.arch.ifc_import", a.ifc, a.project, "--rev", a.rev] + (["--name", a.name] if a.name else [])
    r = subprocess.run(argv, capture_output=True, text=True, env=env, timeout=_tn.get("arch.cli.import_ifc.timeout_s"), **NOWIN)
    print((r.stdout or r.stderr).strip())
    return r.returncode


def cmd_geotech(a):
    from .inputs_intake import geotech_template, validate_geotech
    if a.template:
        out = a.template
        with open(out, "w", encoding="utf-8") as f:
            json.dump(geotech_template(), f, ensure_ascii=False, indent=2)
        print(json.dumps({"template": os.path.abspath(out)}, ensure_ascii=False))
        return 0
    with open(a.file, encoding="utf-8") as f:
        g = json.load(f)
    errs = validate_geotech(g)
    if errs:
        print(json.dumps({"ok": False, "rejected": errs}, ensure_ascii=False, indent=2))
        return 2
    patch = {"operations": [{"op": "set_geotech", "geotech": g}]}
    res = engine.patch_and_diff(a.project, a.from_rev, a.to_rev, patch, backend=a.backend)
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


def cmd_plan(a):
    import base64
    import mimetypes
    import os
    from .. import advisors, config
    from ..llm import LLM
    cfg = config.load()
    llm = LLM(cfg)
    imgs = []
    for pth in (getattr(a, "image", None) or []):
        if not os.path.isfile(pth):
            print(f"IMAGE NOT FOUND: {pth}", file=sys.stderr)
            return 2
        mime = mimetypes.guess_type(pth)[0] or "image/jpeg"
        with open(pth, "rb") as fi:
            imgs.append({"name": os.path.basename(pth), "mime": mime, "data": base64.b64encode(fi.read()).decode("ascii")})

    chosen = a.advisor or cfg["planner"]
    mode, p_mod, p_eff = advisors.parse_model_spec(chosen, cfg)
    if imgs and not a.advisor:
        adv_obj = {"id": mode, "type": "cli", "preset": mode} if mode in ("codex", "agy") else advisors.find(cfg, mode)
        if mode not in ("qwen", "nothink", "think") and not advisors.can_see_images(adv_obj):
            for cand in ("agy", "claude", "qwen"):
                if cand == "qwen" or advisors.find_exe(cand, cfg):
                    mode, p_mod, p_eff = cand, None, None
                    break

    eff_mode = "nothink" if mode == "qwen" else mode

    def ask_fn(system, user, **_kw):
        reply, usage = advisors.chat_model(
            cfg, eff_mode, llm, system, user, timeout=_tn.get("arch.cli.ask_fn.timeout_s"), max_tokens=8192, temperature=0.1,
            images=imgs or None, vision=bool(imgs), submodel=p_mod or None, effort=p_eff or None,
        )
        return reply, usage or {}

    req_txt = " ".join(a.request)
    res = nl_planner.plan_from_nl(
        req_txt, a.project, ask_fn,
        has_reference_image=bool(imgs),
        profile=getattr(a, "profile", "") or "",
    )
    print(json.dumps({
        "ok": True,
        "advisor_used": mode,
        "workflow_profile": res.get("workflow_profile"),
        "winner_strategy": res.get("winner_strategy"),
        "options_path": res.get("options_path"),
        "images_used": [im["name"] for im in imgs],
        "extracted_params": res.get("params") or {},
        "spec_path": res["spec_path"],
        "usage": res["usage"],
    }, ensure_ascii=False, indent=2))
    return 0


def cmd_edit(a):
    from .. import advisors, config
    from ..llm import LLM
    cfg = config.load()
    llm = LLM(cfg)
    wmode, w_mod, w_eff = advisors.parse_model_spec(a.worker or cfg.get("worker") or "qwen", cfg)
    spec, _ = engine.load_spec(a.project, a.from_rev)

    def ask_worker(system, user, **_kw):
        reply, usage = advisors.chat_model(
            cfg, wmode, llm, system, user, timeout=_tn.get("arch.cli.ask_worker.timeout_s"), max_tokens=2048, temperature=0.1,
            submodel=w_mod or None, effort=w_eff or None,
        )
        return reply, usage or {}

    patch, usage = nl_planner.patch_from_nl(" ".join(a.request), spec, ask_worker)
    diff = engine.patch_and_diff(a.project, a.from_rev, a.to_rev, patch, backend=a.backend)
    built = engine.build_full_bim_package(a.project, rev=a.to_rev, backend=a.backend)
    print(json.dumps({"ok": built["checks"]["all_ok"], "patch": patch, "diff": diff, "worker_usage": usage}, ensure_ascii=False, indent=2))
    return 0 if built["checks"]["all_ok"] else 4


def cmd_review(a):
    import base64
    import os
    from .. import advisors, config, workspace as ws_mod
    from ..llm import LLM
    from . import adaptive_advisor, spec_schema
    cfg = config.load()
    llm = LLM(cfg)
    ext_id, ext_mod, ext_eff, ext_vis, ext_lbl = advisors.resolve_external_reviewer(
        cfg, a.advisor or "", confirm_external=True
    )
    use_id = ext_id or "think"
    use_lbl = ext_lbl or "Qwen Think"

    rdir = engine.rev_dir(a.project, a.rev)
    spec, _ = engine.load_spec(a.project, a.rev)
    chk_p = os.path.join(rdir, "build", "check_report.json")
    est_p = os.path.join(rdir, "cost", "estimate.json")
    chk = json.loads(open(chk_p, encoding="utf-8").read()) if os.path.isfile(chk_p) else {"passed": 0, "total": 0, "results": []}
    est_raw = json.loads(open(est_p, encoding="utf-8").read()) if os.path.isfile(est_p) else {}
    est_sum = {
        "mode_2_known_subtotal_vnd": (est_raw.get("mode_2_detailed_boq_summary") or {}).get("known_combined_subtotal_vnd"),
        "missing_gates_count": len((est_raw.get("mode_2_detailed_boq_summary") or {}).get("missing_or_unapproved_items") or []),
    }

    eval_imgs = []
    if ext_vis or not ext_id:
        for cp in (
            os.path.join(rdir, "renders", "02_axonometric_3d.png"),
            os.path.join(rdir, "renders", "01_facade_shift_lens.png"),
            find_main_interior_render(os.path.join(rdir, "renders")),
            os.path.join(rdir, "renders", "06_interior_master_elderly_suite.png"),
            os.path.join(rdir, "renders", "07_interior_kitchen_dining.png"),
            os.path.join(rdir, "renders", "03_section_dollhouse_3d.png"),
            os.path.join(rdir, "drawings", "sheets", "KT_Sheet-1.png"),
            os.path.join(rdir, "build", "som_visual_judge.png"),
        ):
            if len(eval_imgs) >= ws_mod.MAX_SEND_IMAGES:
                break
            if not os.path.isfile(cp):
                continue
            if os.path.getsize(cp) <= ws_mod.MAX_SEND_IMAGE_BYTES:
                with open(cp, "rb") as fi:
                    eval_imgs.append({"name": os.path.basename(cp), "mime": "image/png", "data": base64.b64encode(fi.read()).decode("ascii")})
            else:
                try:
                    import io
                    from PIL import Image as _PILImage
                    im_pil = _PILImage.open(cp).convert("RGB")
                    im_pil.thumbnail((1440, 1440))
                    buf_j = io.BytesIO()
                    im_pil.save(buf_j, format="JPEG", quality=86)
                    if buf_j.tell() <= ws_mod.MAX_SEND_IMAGE_BYTES:
                        eval_imgs.append({
                            "name": os.path.splitext(os.path.basename(cp))[0] + ".jpg",
                            "mime": "image/jpeg",
                            "data": base64.b64encode(buf_j.getvalue()).decode("ascii"),
                        })
                except Exception:  # noqa: BLE001
                    pass

    def ask_eval(system, user, images=None, **_kw):
        reply, usage = advisors.chat_model(
            cfg, use_id, llm, system, user, timeout=_tn.get("arch.cli.ask_eval.timeout_s"), max_tokens=2500, temperature=0.15,
            images=images or None, vision=bool(images),
            submodel=(ext_mod or None) if ext_id else None,
            effort=(ext_eff or None) if ext_id else None,
        )
        return reply, usage or {}

    rev_res = adaptive_advisor.run_post_build_evaluation(
        spec, chk, est_sum, ask_fn=ask_eval, render_images=eval_imgs, reviewer_label=use_lbl, save_dir=rdir
    )
    auto_ops = (rev_res.get("auto_fix_patch") or {}).get("operations") or []
    if getattr(a, "auto_fix", False) and rev_res.get("verdict") == "AUTO_FIX" and auto_ops:
        from . import dashboard
        patched = engine.apply_patch_with_geometry(spec, {"operations": dashboard.drop_locked_ops(a.project, auto_ops)}, backend=a.backend)
        with open(os.path.join(rdir, "design_spec.json"), "w", encoding="utf-8") as fsp:
            json.dump(patched, fsp, ensure_ascii=False, indent=2)
        built = engine.build_full_bim_package(a.project, rev=a.rev, backend=a.backend)
        rev_res["auto_fix_applied"] = True
        rev_res["post_fix_checks"] = built["checks"]
    print(json.dumps(rev_res, ensure_ascii=False, indent=2))
    return 0


def cmd_interior(a):
    from . import interior_studio as ist_mod
    if a.list_styles:
        styles = ist_mod.load_all_interior_styles()
        print(json.dumps({"styles": list(styles.values())}, ensure_ascii=False, indent=2))
        return 0
    to_rev = a.to_rev or a.from_rev
    if to_rev != a.from_rev:
        diff = engine.patch_and_diff(
            a.project, a.from_rev, to_rev,
            {"operations": [{"op": "enable_interior_studio", "style_id": a.style or ""}]},
            backend=a.backend,
        )
    else:
        spec, sp_path = engine.load_spec(a.project, a.from_rev)
        spec = ist_mod.synthesize_interior_studio(spec, style_id=a.style or "")
        with open(sp_path, "w", encoding="utf-8") as fo:
            json.dump(spec, fo, ensure_ascii=False, indent=2)
        diff = {"to_rev": to_rev, "in_place": True}
    built = engine.build_full_bim_package(a.project, rev=to_rev, backend=a.backend)
    out = {
        "revision": to_rev,
        "interior_studio": (engine.load_spec(a.project, to_rev)[0]).get("interior_studio"),
        "diff": diff,
        "checks": built["checks"],
        "estimate_summary": built["estimate_summary"],
    }
    if a.render:
        out["renders"] = engine.render_architectural_views(a.project, rev=to_rev, samples=a.samples)
    if a.review:
        cmd_review(argparse.Namespace(project=a.project, rev=to_rev, advisor=a.advisor, auto_fix=False, backend=a.backend))
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0 if built["checks"]["all_ok"] else 1


def cmd_archviz(a):
    from .archviz import pipeline as avz_pipeline, registry as avz_reg
    if a.sync_only:
        res = avz_reg.sync_curated_cc0_assets()
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0
    res = avz_pipeline.run_archviz_studio(
        project_dir=a.project,
        rev=a.rev,
        samples=a.samples,
        seed=a.seed,
        sync_assets=not a.offline,
        run_critic=not a.no_critic,
        update_viewer_glb=bool(a.publish_to_rev) and not a.keep_baseline_glb,
        reuse_renders=a.reuse_renders,
        out_zip=a.out,
        shots=[x for x in (a.shots or "").split(",") if x.strip()] or None,
        photoreal=(False if getattr(a, "no_photoreal", False) else (True if getattr(a, "photoreal", False) else None)),
    )
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0 if res["gates"]["all_ok"] else 2


def cmd_tune(a):
    """G12 scene tuner: measure -> try data candidates -> proposal; --approve-to-rev turns an approved proposal
    into a normal traced revision (spec archviz_overrides / scene_overrides)."""
    from .archviz import tuner
    prop_path = os.path.join(a.project, "revisions", a.rev, "archviz", "tuning", "proposal.json")
    if a.approve_to_rev:
        with open(prop_path, encoding="utf-8") as f:
            prop = json.load(f)
        if not prop.get("accepted_override"):
            print("Đề xuất không có thay đổi nào để duyệt.", file=sys.stderr)
            return 3
        patch = tuner.approval_patch(prop)
        patch["meta"]["requested_by"] = a.requested_by or "KTS_CT"
        res = engine.patch_and_diff(a.project, a.rev, a.approve_to_rev, patch)
        prop["status"] = f"APPROVED -> {a.approve_to_rev}"
        with open(prop_path, "w", encoding="utf-8") as f:
            json.dump(prop, f, ensure_ascii=False, indent=2)
        print(json.dumps({"approved_to": a.approve_to_rev, "patch": patch, "revision_log": res.get("revision_log")}, ensure_ascii=False, indent=2))
        return 0
    prop = tuner.tune_scene(a.project, a.rev, samples=a.samples, max_candidates=a.max_candidates or None,
                            log=lambda m: print(m, file=sys.stderr, flush=True))
    print(json.dumps({k: prop.get(k) for k in ("status", "total_badness_before", "total_badness_after", "accepted_override",
                                               "untunable", "log", "evidence", "proposal_path")}, ensure_ascii=False, indent=2))
    return 0


def cmd_look_target(a):
    """Client reference image -> measurable colour targets per facade part (inputs/reference/look_target.json).
    Needs a previous `arch archviz` of --rev (it writes reports/look_probe.json). --approve marks it reviewed;
    only an approved target is used by gate G16 and by `arch tune`."""
    from .archviz import director, look_target
    if a.approve:
        zs = [z.strip() for z in (a.zones or "").split(",") if z.strip()] or None
        rec = look_target.approve_look_target(a.project, a.approved_by or "KTS_CT", zones=zs)
        print(json.dumps({k: rec.get(k) for k in ("status", "approved_by", "approved_at", "use_zones", "zones", "evidence")},
                         ensure_ascii=False, indent=2))
        return 0
    if not a.ref:
        print("--ref <ảnh mẫu> là bắt buộc (hoặc --approve)", file=sys.stderr)
        return 2
    with open(os.path.join(a.project, "revisions", a.rev, "design_spec.json"), encoding="utf-8") as f:
        spec = json.load(f)
    cfg = director.load_archviz_rules(spec).get("look_target") or {}
    box = [float(v) for v in a.ref_box.split(",")] if a.ref_box else None
    if box is not None and len(box) != 4:
        print("--ref-box dạng x0,y0,x1,y1 (tỉ lệ 0..1 của ảnh mẫu)", file=sys.stderr)
        return 2
    zboxes = {}
    for item in a.zone_box or []:
        try:
            zid, vals = item.split("=", 1)
            zboxes[zid.strip()] = [float(v) for v in vals.split(",")]
            assert len(zboxes[zid.strip()]) == 4
        except (ValueError, AssertionError):
            print(f"--zone-box dạng LOOK_WOOD=x0,y0,x1,y1 (0..1): {item}", file=sys.stderr)
            return 2
    rec = look_target.extract_look_target(a.project, a.rev, a.ref, cfg, shot=a.shot or None, ref_box=box, zone_boxes=zboxes)
    print(json.dumps(rec, ensure_ascii=False, indent=2))
    return 0


def cmd_asset_import(a):
    from .archviz import vault
    phys = None
    if a.phys_size:
        try:
            phys = [int(float(v)) for v in a.phys_size.lower().replace("×", "x").split("x")]
            assert len(phys) == 3
        except (ValueError, AssertionError):
            print("--phys-size dạng LxWxH (mm), ví dụ 450x520x820", file=sys.stderr)
            return 2
    res = vault.import_asset(a.path, a.kind, a.category, a.license, asset_id=a.id or None,
                             tags=[t.strip() for t in (a.tags or "").split(",") if t.strip()], phys_size_mm=phys,
                             mount_type=a.mount, approved_by=a.approved_by or None, source_note=a.source or "",
                             max_triangles=a.max_triangles)
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0 if res["review_status"] != "QUARANTINED" else 3


def cmd_asset_approve(a):
    from .archviz import vault
    print(json.dumps(vault.approve_asset(a.asset_id, a.by), ensure_ascii=False, indent=2))
    return 0


def cmd_scorecard(a):
    res = engine.generate_project_scorecard(a.project, rev=a.rev, backend=a.backend)
    print(json.dumps({
        "ok": True,
        "json_path": res["json_path"],
        "markdown_path": res["markdown_path"],
        "overall_score_100": res["scorecard"]["overall_score_100"],
        "overall_status": res["scorecard"]["overall_status"],
        "process_markdown_path": res.get("process_markdown_path"),
        "current_design_stage": res.get("current_stage"),
        "stages": [
            {"stage_id": s["stage_id"], "score_100": s["score_100"], "status": s["status"]}
            for s in res["scorecard"]["stages"]
        ],
    }, ensure_ascii=False, indent=2))
    return 0


def cmd_auto_studio(a):
    def _plan_cb(brief_txt, proj_dir, prof_id):
        from .. import advisors, config
        from ..llm import LLM
        import base64
        import mimetypes
        cfg = config.load()
        llm = LLM(cfg)
        imgs = []
        for pth in (getattr(a, "image", None) or []):
            if not os.path.isfile(pth):
                raise FileNotFoundError(f"IMAGE NOT FOUND: {pth}")
            mime = mimetypes.guess_type(pth)[0] or "image/jpeg"
            with open(pth, "rb") as fi:
                imgs.append({"name": os.path.basename(pth), "mime": mime, "data": base64.b64encode(fi.read()).decode("ascii")})
        chosen = a.advisor or cfg["planner"]
        mode, p_mod, p_eff = advisors.parse_model_spec(chosen, cfg)
        eff_mode = "nothink" if mode == "qwen" else mode

        def ask_fn(system, user, **_kw):
            reply, usage = advisors.chat_model(
                cfg, eff_mode, llm, system, user, timeout=_tn.get("arch.cli.ask_fn.timeout_s"), max_tokens=8192, temperature=0.1,
                images=imgs or None, vision=bool(imgs), submodel=p_mod or None, effort=p_eff or None,
            )
            return reply, usage or {}

        return nl_planner.plan_from_nl(brief_txt, proj_dir, ask_fn, has_reference_image=bool(imgs), profile=prof_id or "")

    res = engine.run_auto_studio(
        project_dir=a.project,
        rev=a.rev,
        to_rev=a.to_rev,
        brief=a.brief,
        profile=a.profile,
        style=a.style,
        samples=a.samples,
        archviz_mode=a.archviz,
        offline=a.offline,
        run_critic=a.critic,
        studio_apply=a.studio_apply,
        package=not a.no_package,
        pricebook_path=a.pricebook,
        backend=a.backend,
        plan_fn=_plan_cb if a.brief.strip() else None,
    )
    print(json.dumps(res, ensure_ascii=False, indent=2, default=str))
    return 0 if res.get("ok") else 4


def main(argv=None):
    ap = argparse.ArgumentParser(prog="cadfabric arch", description="Architectural & OpenBIM design, QTO, drawings & Cycles rendering")
    sub = ap.add_subparsers(dest="subcmd", required=True)

    p = sub.add_parser("setup", help="Verify `.venv-arch` or build `cadfabric-arch` Docker sandbox")
    p.add_argument("--backend", default="auto", choices=("auto", "local", "docker"))
    p.add_argument("--install", action="store_true", help="create the architecture Python environment and install every required library")
    p.add_argument("--target", default=None, help="folder of the environment to create (default: the folder the app already searches)")
    p.add_argument("--wheelhouse", default=None, help="folder of .whl files: install offline (no Internet)")
    p.set_defaults(fn=cmd_setup)

    p = sub.add_parser("validate", help="Validate DesignSpec or Golden Fixture JSON")
    p.add_argument("--project", required=True)
    p.add_argument("--rev", default="rev1")
    p.set_defaults(fn=cmd_validate)

    p = sub.add_parser("qto", help="Compute 4-layer QTO & Decimal VND Estimate")
    p.add_argument("--project", required=True)
    p.add_argument("--rev", default="rev1")
    p.add_argument("--pricebook", default=None)
    p.add_argument("--require-complete", action="store_true", help="Exit 3 when mandatory engineering data (BBS/geotech) is missing")
    p.add_argument("--backend", default="auto", choices=("auto", "local", "docker"))
    p.set_defaults(fn=cmd_qto)

    p = sub.add_parser("build", help="Compile IFC4, STEP details, 6 Gates, Smart SVG/DXF/PDF, GLB & BOQ")
    p.add_argument("--project", required=True)
    p.add_argument("--rev", default="rev1")
    p.add_argument("--mirror-lot", action="store_true")
    p.add_argument("--pricebook", default=None)
    p.add_argument("--require-complete", action="store_true", help="Exit 3 when mandatory engineering data (BBS/geotech) is missing")
    p.add_argument("--backend", default="auto", choices=("auto", "local", "docker"))
    p.set_defaults(fn=cmd_build)

    p = sub.add_parser("approve", help="Record human professional sign-off (architect/structural/mep/qs) bound to spec SHA-256")
    p.add_argument("--project", required=True)
    p.add_argument("--rev", default="rev1")
    p.add_argument("--role", required=True, choices=("architect", "structural", "mep", "qs", "client", "fire", "qa_internal", "project_director", "bim"))
    p.add_argument("--by", required=True, help="Full name of licensed engineer/architect (AI names rejected)")
    p.add_argument("--license-id", default="")
    p.add_argument("--note", default="")
    p.set_defaults(fn=cmd_approve)

    p = sub.add_parser("needs", help="Data the flow needs from you (survey, planning figures, prices, signers) and what is missing; exit 1 while any blocking item is open")
    p.add_argument("--project", required=True)
    p.add_argument("--rev", default="rev1")
    p.add_argument("--location", nargs="*", metavar="KEY=VALUE", help="site coordinates, e.g. latitude_deg=21.03 longitude_deg=105.85 nguon='Google Maps'")
    p.add_argument("--planning", nargs="*", metavar="KEY=VALUE", help="planning figures, e.g. mat_do_xd_max_pct=60 nguon='CCQH số 12'")
    p.add_argument("--attach", nargs="*", metavar="NEED=FILE", help="attach a file, e.g. site_survey=dia_chat.pdf")
    p.set_defaults(fn=cmd_needs)
    p = sub.add_parser("compare", help="Machine-vs-person comparison tooling: blind pack, leak scan, scores by named people, unsealed table (never scores itself)")
    p.add_argument("action", choices=["pack", "scan", "score", "table"]); p.add_argument("--machine"); p.add_argument("--peer"); p.add_argument("--out", required=True)
    p.add_argument("--trial", action="store_true", help="mark synthetic packages: every file is labelled as flow-test data"); p.add_argument("--scores", default="scores.csv")
    p.add_argument("--scorer"); p.add_argument("--cert"); p.add_argument("--code"); p.add_argument("--value", action="append", help="criterion=number, repeatable")
    p.set_defaults(fn=cmd_compare)

    p = sub.add_parser("render", help="Render architectural views via Blender 4.x Cycles GPU + AgX")
    p.add_argument("--project", required=True)
    p.add_argument("--rev", default="rev1")
    p.add_argument("--samples", type=int, default=96)
    p.set_defaults(fn=cmd_render)

    p = sub.add_parser("package", help="Audit & bundle complete 2D + full 3D (GLB/Blend/IFC4/STEP) + BOQ handover ZIP")
    p.add_argument("--project", required=True)
    p.add_argument("--rev", default="rev1")
    p.add_argument("--out", default=None)
    p.set_defaults(fn=cmd_package)

    p = sub.add_parser("video", help="Render 4-act 24fps Cycles OptiX architectural showcase video (.mp4)")
    p.add_argument("--project", required=True)
    p.add_argument("--rev", default="rev1")
    p.add_argument("--samples", type=int, default=24)
    p.add_argument("--frames-per-act", type=int, default=60)
    p.add_argument("--out", default=None)
    p.set_defaults(fn=cmd_video)

    p = sub.add_parser("diff", help="Apply typed SpecPatch to create a new revision and diff areas/costs")
    p.add_argument("--project", required=True)
    p.add_argument("--from-rev", default="rev1")
    p.add_argument("--to-rev", default="rev2")
    p.add_argument("--patch-json", default="")
    p.add_argument("--patch-file", default="", help="SpecPatch JSON file (e.g. build/de_xuat_mo_rong_wc_patch.json)")
    p.add_argument("--pricebook", default=None)
    p.add_argument("--backend", default="auto", choices=("auto", "local", "docker"))
    p.add_argument("--reason", default="", help="Lý do sửa (ghi vào sổ sửa đổi revision_log.json)")
    p.add_argument("--requested-by", default="", help="Ai yêu cầu (vd. CDT, KS_KC, KTS_CT)")
    p.add_argument("--source", default="", help="client_comment | engineer_markup | architect_review | gate_failure | data_intake | other")
    p.set_defaults(fn=cmd_diff)

    p = sub.add_parser("studio", help="Họp phối hợp bộ môn nhiều vai theo quy trình dữ liệu (xem/sửa ở trang /studio)")
    p.add_argument("--project", default="")
    p.add_argument("--rev", default="")
    p.add_argument("--apply", action="store_true", help="CHẾ ĐỘ TỰ ĐỘNG: áp patch máy KHÔNG qua người duyệt (ghi rõ trong sổ). Thường dùng --decide + --apply-round")
    p.add_argument("--rounds", type=int, default=0)
    p.add_argument("--no-build", action="store_true")
    p.add_argument("--show", action="store_true", help="In quy trình đang hiệu lực và nguồn (base/office/project)")
    p.add_argument("--validate", default="", help="Kiểm tra một file quy trình JSON")
    p.add_argument("--decide", default="", help="Mã phiếu cần ra quyết định (vd R1-pccc_wc-1); cần --rev --round --decision --by")
    p.add_argument("--round", type=int, default=0)
    p.add_argument("--decision", default="", help="accept | reject | done | defer")
    p.add_argument("--by", default="", help="Tên người quyết định")
    p.add_argument("--note", default="")
    p.add_argument("--apply-round", type=int, default=0, help="Áp các patch đã được người duyệt của vòng N (cần --rev)")
    p.set_defaults(fn=cmd_studio)

    p = sub.add_parser("learn", help="Học từ lịch sử dự án: đề xuất chuẩn văn phòng có bằng chứng; chỉ áp dụng khi được duyệt")
    p.add_argument("--root", default=".", help="Thư mục chứa các dự án (mỗi dự án có revisions/)")
    p.add_argument("--project", default="", help="Chỉ quét một dự án")
    p.add_argument("--approve", default="", help="ID đề xuất cần duyệt")
    p.add_argument("--by", default="", help="Người duyệt (bắt buộc khi --approve)")
    p.add_argument("--reject", default="", help="ID đề xuất từ chối (sẽ không đề xuất lại)")
    p.add_argument("--reason", default="")
    p.add_argument("--checklist", action="store_true", help="In danh sách mục rà soát đã duyệt")
    p.set_defaults(fn=cmd_learn)

    p = sub.add_parser("prices-template", help="Write a fill-in pricebook for every work code this revision has no price for")
    p.add_argument("--project", required=True)
    p.add_argument("--rev", default="rev1")
    p.add_argument("--out", default="")
    p.set_defaults(fn=cmd_prices_template)

    p = sub.add_parser("import-ifc", help="Import an external IFC model as a new revision (design_spec + build/design.ifc + ifc_import_report.json); nothing is marked verified")
    p.add_argument("ifc")
    p.add_argument("--project", required=True)
    p.add_argument("--rev", default="rev1")
    p.add_argument("--name", default="")
    p.set_defaults(fn=cmd_import_ifc)

    p = sub.add_parser("geotech", help="Enter a signed geotechnical report as a new revision (or write a blank template)")
    p.add_argument("--project", required=True)
    p.add_argument("--template", default="", help="write a blank geotech template to this path and stop")
    p.add_argument("--file", default="")
    p.add_argument("--from-rev", default="rev1")
    p.add_argument("--to-rev", default="rev2")
    p.add_argument("--backend", default="auto", choices=("auto", "local", "docker"))
    p.set_defaults(fn=cmd_geotech)

    p = sub.add_parser("plan", help="Synthesize DesignSpec rev1 from natural-language architectural brief and optional facade image(s)")
    p.add_argument("--project", required=True)
    p.add_argument("--advisor", default=None)
    p.add_argument("--profile", default="", choices=("", "express", "studio_pro", "international_highrise"), help="Workflow rigor profile (auto-selected if omitted)")
    p.add_argument("--image", action="append", default=[], help="Reference facade photo/sketch path (repeatable)")
    p.add_argument("request", nargs="+")
    p.set_defaults(fn=cmd_plan)

    p = sub.add_parser("edit", help="Translate natural-language edit via Local Qwen into SpecPatch, rebuild & diff")
    p.add_argument("--project", required=True)
    p.add_argument("--from-rev", default="rev1")
    p.add_argument("--to-rev", default="rev2")
    p.add_argument("--worker", default=None)
    p.add_argument("--backend", default="auto", choices=("auto", "local", "docker"))
    p.add_argument("request", nargs="+")
    p.set_defaults(fn=cmd_edit)

    p = sub.add_parser("review", help="Run independent external advisor multimodal audit (3D renders + OpenBIM + BOQ) with optional auto-fix")
    p.add_argument("--project", required=True)
    p.add_argument("--rev", default="rev1")
    p.add_argument("--advisor", default=None, help="External advisor id (defaults to configured external advisor, e.g. claude/agy/codex)")
    p.add_argument("--auto-fix", action="store_true", help="Automatically apply objective SpecPatch fixes and rebuild IFC4/BOQ")
    p.add_argument("--backend", default="auto", choices=("auto", "local", "docker"))
    p.set_defaults(fn=cmd_review)

    p = sub.add_parser("interior", help="Activate Bespoke 5-Layer Interior Studio (Style DNA, Wall-Aware Millwork, Cove LED, Sheet NT-01, Multi-Room Renders)")
    p.add_argument("--project", default="")
    p.add_argument("--from-rev", default="rev1")
    p.add_argument("--to-rev", default="rev2")
    p.add_argument("--style", default="japandi_zen_resort", help="Interior Style DNA id (japandi_zen_resort, indochine_contemporary, modern_luxury, tropical_heritage_fnb, grade_a_office)")
    p.add_argument("--list-styles", action="store_true", help="List available Interior Style DNA packs")
    p.add_argument("--render", action="store_true", help="Render exterior + multi-room interior studio Cycles views (01..08)")
    p.add_argument("--samples", type=int, default=64)
    p.add_argument("--review", action="store_true", help="Run independent external advisor Interior Art Director critique")
    p.add_argument("--advisor", default=None)
    p.add_argument("--backend", default="auto", choices=("auto", "local", "docker"))
    p.set_defaults(fn=cmd_interior)

    p = sub.add_parser("archviz", help="Run Photorealistic ArchViz Studio (CC0 PBR Textures, 3D Botanicals/Props, Blue Hour, 360° Panorama, MP4 Walkthrough & G01-G10 Gates)")
    p.add_argument("--project", default="")
    p.add_argument("--rev", default="rev3")
    p.add_argument("--samples", type=int, default=64)
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--sync-only", action="store_true", help="Only sync & verify curated CC0 PBR/3D/HDRI assets into local cache")
    p.add_argument("--offline", action="store_true", help="Use only already-cached local CC0 assets without network sync")
    p.add_argument("--no-critic", action="store_true", help="Skip external model 100-pt visual critique (run only G01..G10 quantitative gates)")
    p.add_argument("--keep-baseline-glb", action="store_true", help="(default now) do not replace the revision's building_visual_full.glb")
    p.add_argument("--publish-to-rev", action="store_true", help="Opt-in: copy ArchViz GLB/renders over the revision's own build/renders (baseline backed up)")
    p.add_argument("--shots", default="", help="Hero-slice mode: comma-separated file-name prefixes, e.g. 01_,04_,05_interior (no panorama/video)")
    p.add_argument("--reuse-renders", action="store_true", help="Resume from already-rendered ArchViz outputs in archviz/")
    p.add_argument("--photoreal", action="store_true", help="Force-enable Stage-2 GPU SDXL ControlNet Photoreal Pass")
    p.add_argument("--no-photoreal", action="store_true", help="Disable Stage-2 Photoreal Pass (keep raw Cycles renders only)")
    p.add_argument("--out", default=None, help="Output path for Ho_So_Ban_Giao_<rev>_ArchViz.zip")
    p.set_defaults(fn=cmd_archviz)

    p = sub.add_parser("tune", help="Tự chỉnh cảnh theo cổng G12 (thử các núm dữ liệu, đo, ra đề xuất); --approve-to-rev để duyệt thành revision")
    p.add_argument("--project", required=True)
    p.add_argument("--rev", required=True)
    p.add_argument("--samples", type=int, default=24)
    p.add_argument("--max-candidates", type=int, default=0)
    p.add_argument("--approve-to-rev", default="", help="Duyệt đề xuất đã có: tạo revision mới (vd rev8) với ghi đè diễn hoạ")
    p.add_argument("--requested-by", default="")
    p.set_defaults(fn=cmd_tune)

    p = sub.add_parser("look-target", help="Ảnh mẫu của chủ đầu tư -> màu đích theo từng phần mặt tiền (G16, arch tune); --approve để duyệt")
    p.add_argument("--project", required=True)
    p.add_argument("--rev", default="", help="revision đã chạy arch archviz (lấy reports/look_probe.json)")
    p.add_argument("--ref", default="", help="ảnh mẫu (chụp/vẽ chính diện mặt tiền)")
    p.add_argument("--ref-box", default="", help="khung nhà chính trên ảnh mẫu x0,y0,x1,y1 (0..1); bỏ trống = tự nhận theo nền trời")
    p.add_argument("--shot", default="", help="tiền tố ảnh, vd 01_")
    p.add_argument("--zone-box", action="append", default=[], help="người duyệt khoanh phần đó trên ảnh mẫu: LOOK_WOOD=x0,y0,x1,y1 (0..1), lặp lại được")
    p.add_argument("--approve", action="store_true")
    p.add_argument("--approved-by", default="")
    p.add_argument("--zones", default="", help="khi --approve: chỉ dùng các vùng này (vd LOOK_WALL,LOOK_WOOD); bỏ trống = các vùng đo tin cậy")
    p.set_defaults(fn=cmd_look_target)

    p = sub.add_parser("asset-import", help="Nhập model/vật liệu của văn phòng vào kho asset (chuẩn hoá Blender, giấy phép, duyệt)")
    p.add_argument("path", help=".glb/.gltf/.fbx/.obj/.blend (model_3d) hoặc thư mục/.zip map (pbr_texture)")
    p.add_argument("--kind", required=True, choices=("model_3d", "pbr_texture"))
    p.add_argument("--category", required=True, help="vd furniture.dining_chair, people.standing, vehicle.motorbike, sanitary.wc, material.facade_tile")
    p.add_argument("--license", required=True, help="khoá trong license_policies của catalog: CC0-1.0, CC-BY-4.0, STUDIO_OWNED, STUDIO_PROPRIETARY ...")
    p.add_argument("--mount", default="floor", choices=("floor", "ceiling_hang", "wall_mount", "on_table"))
    p.add_argument("--phys-size", default="", help="kích thước thật LxWxH mm (scale đều theo chiều cao, lệch >25%% thì từ chối)")
    p.add_argument("--tags", default="")
    p.add_argument("--id", default="")
    p.add_argument("--source", default="", help="ghi nguồn / ghi công (bắt buộc với CC-BY)")
    p.add_argument("--approved-by", default="", help="tên người duyệt; bỏ trống = PENDING_REVIEW")
    p.add_argument("--max-triangles", type=int, default=None)
    p.set_defaults(fn=cmd_asset_import)

    p = sub.add_parser("asset-approve", help="Người có tên duyệt 1 asset PENDING_REVIEW trong kho")
    p.add_argument("asset_id")
    p.add_argument("--by", required=True)
    p.set_defaults(fn=cmd_asset_approve)

    p = sub.add_parser("scorecard", help="Generate/refresh Per-Building 8-Stage Architectural Audit Scorecard (S1-S8)")
    p.add_argument("--project", required=True)
    p.add_argument("--rev", default="rev1")
    p.add_argument("--backend", default="auto", choices=("auto", "local", "docker"))
    p.set_defaults(fn=cmd_scorecard)

    p = sub.add_parser("auto-studio", help="Single-command end-to-end autopilot (Plan -> Interior -> BIM -> Render -> ArchViz -> Studio -> Scorecard -> ZIP, stops at human sign-off)")
    p.add_argument("--project", required=True)
    p.add_argument("--rev", default="", help="Existing revision to process (auto-picks latest if omitted)")
    p.add_argument("--to-rev", default="", help="Optional derived revision to patch Interior Studio into cleanly")
    p.add_argument("--brief", default="", help="Natural-language brief when initializing a brand-new project")
    p.add_argument("--profile", default="", choices=("", "express", "studio_pro", "international_highrise"))
    p.add_argument("--style", default="", help="Interior Style DNA id (auto-resolved from typology if omitted)")
    p.add_argument("--advisor", default=None)
    p.add_argument("--image", action="append", default=[])
    p.add_argument("--samples", type=int, default=48)
    p.add_argument("--archviz", default="hero", choices=("hero", "full", "skip"))
    p.add_argument("--offline", action="store_true")
    p.add_argument("--critic", action="store_true")
    p.add_argument("--studio-apply", action="store_true")
    p.add_argument("--no-package", action="store_true")
    p.add_argument("--pricebook", default=None)
    p.add_argument("--backend", default="auto", choices=("auto", "local", "docker"))
    p.set_defaults(fn=cmd_auto_studio)

    args = ap.parse_args(argv)
    return args.fn(args)

