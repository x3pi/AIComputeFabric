"""Architectural (`/api/arch/*`, `/api/pipelines*`) HTTP route dispatch tables extracted from `web.py`."""
from . import web_arch


_EDITOR_POST_NAMES = {
    "/api/arch/edit/propose": "edit_propose",
    "/api/arch/edit/apply": "edit_apply",
    "/api/arch/furnish/propose": "furnish_propose",
    "/api/arch/furnish/use_model": "furnish_use_model",
    "/api/arch/furnish/generate_model": "furnish_generate_model",
    "/api/arch/furnish/prewarm": "furnish_prewarm",
    "/api/arch/basket/add": "basket_add",
    "/api/arch/basket/remove": "basket_remove",
    "/api/arch/basket/clear": "basket_clear",
    "/api/arch/basket/commit": "basket_commit",
    "/api/arch/basket/approve": "basket_approve",
    "/api/arch/revert": "revert_post",
    "/api/arch/access/create": "access_create",
    "/api/arch/access/revoke": "access_revoke",
}

_ARCH_GET_DIRECT = {
    "/api/arch/basket": web_arch.basket_state,
    "/api/arch/basket/progress": web_arch.basket_progress,
    "/api/arch/revisions": web_arch.revisions_state,
    "/api/arch/compare": web_arch.compare_state,
    "/api/arch/access": web_arch.access_state,
    "/api/arch/furnish/snap": web_arch.furnish_snap,
    "/api/arch/furnish/models": web_arch.furnish_models,
    "/api/arch/furnish/gen_engines": web_arch.furnish_gen_engines,
    "/api/arch/furnish/prewarm": web_arch.furnish_prewarm_state,
    "/api/arch/furnish/fit": web_arch.furnish_fit,
    "/api/arch/furnish": web_arch.furnish_state,
    "/api/arch/studio": web_arch.studio_state,
    "/api/arch/edit_summary": web_arch.edit_summary_state,
    "/api/arch/flow": web_arch.flow_state,
    "/api/arch/job": web_arch.job_state,
    "/api/arch/locks": web_arch.locks_state,
    "/api/arch/assets": web_arch.assets_state,
    "/api/arch/assets/search": web_arch.assets_search,
    "/api/arch/roles": web_arch.roles_state,
    "/api/arch/runs": web_arch.runs_list,
    "/api/arch/runs/detail": web_arch.run_detail,
    "/api/arch/requirements": web_arch.requirements_state,
    "/api/arch/flow/graph": web_arch.flow_graph,
    "/api/arch/inputs": web_arch.inputs_state,
    "/api/arch/options": web_arch.options_state,
    "/api/arch/library": web_arch.library_state,
    "/api/arch/step_files": web_arch.step_files,
    "/api/arch/renders": web_arch.renders_state,
    "/api/arch/data_needs": web_arch.data_needs_state,
    "/api/arch/check_actions": web_arch.check_actions_state,
    "/api/pipelines": web_arch.pipelines_state,
}

_ARCH_GET_BIN_CACHED = {
    "/api/arch/glb": (web_arch.glb_file, "private, max-age=3600"),
    "/api/arch/furnish/model_glb": (web_arch.furnish_model_glb, "private, max-age=300"),
}

_ARCH_GET_IMG = {
    "/api/arch/assets/thumb": (web_arch.assets_thumb, "private, max-age=86400"),
    "/api/arch/shot": (web_arch.shot_image, ""),
    "/api/arch/inputs/image": (web_arch.inputs_image, ""),
}

_ARCH_LOCAL_POST = {
    "/api/arch/flow/save": web_arch.flow_save,
    "/api/arch/flow/run": web_arch.flow_run,
    "/api/arch/job/stop": web_arch.job_stop,
    "/api/arch/locks": web_arch.locks_set,
    "/api/arch/assets/import": web_arch.assets_import,
    "/api/arch/assets/choose": web_arch.assets_choose,
    "/api/arch/roles": web_arch.roles_save,
    "/api/arch/flow/rerun": web_arch.flow_rerun,
    "/api/arch/inputs/save": web_arch.inputs_save,
    "/api/arch/options/choose": web_arch.options_choose,
    "/api/arch/library/status": web_arch.library_set,
    "/api/arch/data_needs/save": web_arch.data_needs_save,
    "/api/arch/assets/upload": web_arch.assets_upload,
    "/api/arch/assets/approve": web_arch.assets_approve,
    "/api/pipelines/select": web_arch.pipelines_select,
    "/api/arch/studio/pipeline": web_arch.studio_save,
    "/api/arch/studio/decide": web_arch.studio_decide,
    "/api/arch/studio/apply": web_arch.studio_apply,
    "/api/arch/studio/run": web_arch.studio_run,
    "/api/arch/build": web_arch.build_action,
    "/api/arch/render": web_arch.render_action,
    "/api/arch/waivers": web_arch.waiver_set,
}

ARCH_LOCAL_POST_PATHS = tuple(_ARCH_LOCAL_POST.keys())


def dispatch_arch_get(handler, sess, path: str, query: dict) -> bool:
    """Serve GET `/api/arch/*` and `/api/pipelines` endpoints; return True if handled."""
    ws = sess.cfg.get("workspace") or ""
    fn = _ARCH_GET_DIRECT.get(path)
    if fn is not None:
        handler._send(*fn(sess, ws, query))
        return True
    bin_spec = _ARCH_GET_BIN_CACHED.get(path)
    if bin_spec is not None:
        bfn, cc = bin_spec
        code, body, ct = bfn(sess, ws, query)
        handler._send(code, body, ct, (("Cache-Control", cc),) if code == 200 else ())
        return True
    if path == "/api/arch/furnish/thumb":
        code_t, body_t, ct_t = web_arch.furnish_thumb(sess, ws, query)
        hdrs = (("Cache-Control", "private, max-age=3600"), ("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; sandbox")) if code_t == 200 else ()
        handler._send(code_t, body_t, ct_t, hdrs)
        return True
    img_spec = _ARCH_GET_IMG.get(path)
    if img_spec is not None:
        ifn, cc = img_spec
        code_t, body_t, ct_t = ifn(sess, ws, query)
        handler._send(code_t, body_t, ct_t, (("Cache-Control", cc),) if (code_t == 200 and cc) else ())
        return True
    if path == "/api/arch/element_map":
        code_am, body_am = web_arch.element_map_action(sess, ws, query)
        handler._send(code_am, body_am)
        return True
    return False


def dispatch_editor_post(handler, sess, path: str, body) -> bool:
    """Serve role-checked editor POST `/api/arch/*` endpoints; return True if handled."""
    attr = _EDITOR_POST_NAMES.get(path)
    if attr is None:
        return False
    fn = getattr(web_arch, attr)
    handler._send(*fn(sess, sess.cfg.get("workspace") or "", body if isinstance(body, dict) else {}))
    return True


def dispatch_arch_local_post(handler, sess, path: str, body) -> bool:
    """Serve local-only `/api/arch/*` and `/api/pipelines/select` POST endpoints; return True if handled."""
    fn = _ARCH_LOCAL_POST.get(path)
    if fn is None:
        return False
    handler._send(*fn(sess, sess.cfg.get("workspace") or "", body if isinstance(body, dict) else {}))
    return True
