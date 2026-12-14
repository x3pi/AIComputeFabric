"""HTTP authentication, CSRF, Host/Origin validation, and public settings helpers for `cadfabric.web`."""
import hmac
import urllib.parse
from http import cookies

from . import advisors, config, viewers, web_arch


_ACCESS = {"url": "", "local": True}        # the link with the token, set by serve(); shown in Cài đặt only while a token is required

_NEED_TOKEN_PAGE = """<!doctype html><meta charset="utf-8"><title>CadFabric</title><body style="font:16px system-ui;max-width:560px;margin:12vh auto;padding:0 20px;color:#1f2328;background:#fffaf3">
<h2>Cần liên kết truy cập</h2><p>Trang này đang bật <b>yêu cầu mã truy cập</b>. Mở app bằng liên kết có kèm mã:</p>
<ul><li>trên máy chạy app: Cài đặt → <i>Yêu cầu mã truy cập</i> hiện liên kết để sao chép;</li><li>hoặc dòng <code>cadfabric app: http://…/?t=…</code> in ra khi khởi động.</li></ul>
<p style="color:#5f6b7a;font-size:14px">Không muốn dùng mã khi chỉ chạy trên máy này: bỏ chọn ở Cài đặt (hoặc <code>"require_token": false</code> trong tệp cấu hình).</p></body>"""


def public_settings(cfg):
    """What the settings dialog may see. The key is never sent back, only whether one is set."""
    try:
        has_key = bool(config.read_key(cfg))
    except SystemExit:
        has_key = False
    req_tok = cfg.get("require_token") if isinstance(cfg.get("require_token"), bool) else (not _ACCESS["local"])
    return {
        "url": cfg["url"], "model": cfg["model"], "planner": cfg["planner"], "worker": cfg.get("worker") or "qwen",
        "design_mode": cfg.get("design_mode") or "mech", "planner_model": cfg.get("planner_model") or "",
        "planner_effort": cfg.get("planner_effort") or "", "followup_effort": cfg.get("followup_effort") or "auto",
        "worker_model": cfg.get("worker_model") or "", "worker_effort": cfg.get("worker_effort") or "",
        "mech_budget_usd": float(cfg.get("mech_budget_usd") if cfg.get("mech_budget_usd") is not None else 10.0),
        "mech_auto_run": cfg.get("mech_auto_run", True) is not False,
        "mech_auto_eng": bool(cfg.get("mech_auto_eng", False)),
        "mech_route": cfg.get("mech_route", "advisor"),
        "mech_web_search": bool(cfg.get("mech_web_search", False)),
        "mech_auto_library": cfg.get("mech_auto_library", True) is not False,
        "mech_library_web": cfg.get("mech_library_web", True) is not False,
        "ask_external": cfg.get("ask_external", True) is not False,
        "require_token": req_tok,
        "access_url": _ACCESS["url"] if req_tok else "",
        "advisor_hours": config.advisor_seconds(cfg) // 3600,
        "agent_hours": config.agent_seconds(cfg) // 3600,
        "auto_rounds": config.auto_rounds(cfg), "auto_review_usd": config.auto_usd(cfg),
        "mech_agent_edit": cfg.get("mech_agent_edit", True) is not False,
        "mech_edit_budget_usd": float(cfg.get("mech_edit_budget_usd") or 5.0),
        "relay": cfg.get("relay") or {}, "has_key": has_key, "advisors": advisors.meta(cfg),
        "models": advisors.models_meta(cfg), "availability": advisors.availability(cfg),
        "viewer": cfg.get("viewer") or {"kind": "auto", "command": ""}, "viewer_label": viewers.resolve(cfg)[1],
        "viewers_detected": viewers.detected(), "workspace": cfg.get("workspace") or "",
        "lessons_auto": bool(cfg.get("lessons_auto", True)),
        "configured": bool(cfg.get("_path")), "config_path": cfg.get("_path") or config.user_config_path(),
    }


def cookie_name(port):
    """Browsers share cookies between all ports of 127.0.0.1, so each window's server needs its own cookie name."""
    return "cft%d" % port


def token_required(sess) -> bool:
    """One setting for every machine (Cài đặt → Truy cập). Unset: local=False, --allow-remote=True; explicit bool overrides."""
    v = sess.cfg.get("require_token")
    return v if isinstance(v, bool) else (not sess.local)


def authenticate_request(handler, sess, token, hosts, query, token_required_fn=token_required):
    """Verify Host header, access token/customer cookie, and set per-request role. Returns bool (fresh query token) or None if rejected."""
    host = (handler.headers.get("Host") or "").lower()
    handler._guest = None
    handler._cookie_val = token
    web_arch.set_request_role("")
    if host not in hosts:
        handler._send(403, {"error": "bad host"})
        return None
    if not token_required_fn(sess):
        web_arch.set_request_role("staff")
        sf = (handler.headers.get("Sec-Fetch-Site") or "").lower()
        mode = (handler.headers.get("Sec-Fetch-Mode") or "").lower()
        if sf == "cross-site" and mode not in ("navigate", ""):
            handler._send(403, {"error": "cross-site request refused"})
            return None
        return False
    c = cookies.SimpleCookie(handler.headers.get("Cookie") or "")
    name = cookie_name(handler.server.server_address[1])
    given = (query.get("t") or [None])[0] or (c[name].value if name in c else "")
    if given and not hmac.compare_digest(given, token):
        from .arch import access as _access
        g = _access.verify(web_arch._arch_project(sess.cfg.get("workspace") or ""), given)
        if g:
            handler._guest, handler._cookie_val = g, given
            web_arch.set_request_role("guest", g["name"])
            return "t" in query
    if not given or not hmac.compare_digest(given, token):
        if "text/html" in (handler.headers.get("Accept") or ""):
            handler._send(401, _NEED_TOKEN_PAGE.encode("utf-8"), "text/html; charset=utf-8")
            return None
        handler._send(401, {"error": "access token required: the access link is in Cài đặt → Truy cập (or the URL printed by `cadfabric serve`)"})
        return None
    ip = handler.client_address[0] if handler.client_address else ""
    web_arch.set_request_role(web_arch.staff_or_remote(sess.local, ip))
    return "t" in query


def check_guest_gate(handler, method, path) -> bool:
    """Restrict guest/customer links strictly to furnishing editor endpoints."""
    from .arch import access as _access
    if handler._guest and not _access.allowed(method, path):
        handler._send(403, {"error": "link của khách chỉ mở trang chỉnh nội thất"})
        return False
    return True


def check_csrf(handler, hosts) -> bool:
    """Require X-Requested-With header and allowed Origin on mutating POST requests."""
    if handler.headers.get("X-Requested-With") != "cadfabric":
        handler._send(403, {"error": "missing X-Requested-With"})
        return False
    o = handler.headers.get("Origin")
    if o and urllib.parse.urlparse(o).netloc.lower() not in hosts:
        handler._send(403, {"error": "bad origin"})
        return False
    return True
