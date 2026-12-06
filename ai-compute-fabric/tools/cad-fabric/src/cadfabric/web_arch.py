"""HTTP handlers for `cadfabric arch` mode in Web/Desktop UI (`web.py`)."""
import os
from .arch import engine as arch_engine


def build_action(sess, project_dir: str, body: dict):
    if not sess.local:
        return 403, {"error": "local only"}
    if not project_dir or not os.path.isdir(project_dir):
        return 400, {"error": "Chưa chọn thư mục dự án kiến trúc."}
    rev = str((body or {}).get("rev") or "rev1")
    mirror = bool((body or {}).get("mirror_lot", False))
    try:
        res = arch_engine.build_full_bim_package(project_dir, rev=rev, mirror=mirror)
        return 200, {"ok": True, "result": res}
    except Exception as e:  # noqa: BLE001
        return 400, {"error": str(e)[:400]}


def render_action(sess, project_dir: str, body: dict):
    if not sess.local:
        return 403, {"error": "local only"}
    if not project_dir or not os.path.isdir(project_dir):
        return 400, {"error": "Chưa chọn thư mục dự án kiến trúc."}
    rev = str((body or {}).get("rev") or "rev1")
    samples = int((body or {}).get("samples") or 96)
    try:
        res = arch_engine.render_architectural_views(project_dir, rev=rev, blender_exe=sess.blender_exe(), samples=samples)
        return 200, {"ok": True, "renders": res["renders"], "blend": res["blend"]}
    except Exception as e:  # noqa: BLE001
        return 500, {"error": str(e)[:400]}

