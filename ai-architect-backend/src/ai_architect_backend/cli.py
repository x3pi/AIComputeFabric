"""CLI interface (`ai-architect-cli`) sharing the exact same MCP tool schema & Preview -> Apply SQLite history."""
from __future__ import annotations

import argparse
import json
import sys
from typing import Any

from . import mcp_tools


def _print_json(data: Any) -> None:
    sys.stdout.write(json.dumps(data, ensure_ascii=False, indent=2) + "\n")
    sys.stdout.flush()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="ai-architect-cli", description="AI Architect OpenBIM + OCP B-Rep CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("tools", help="List all 40 MCP/CLI OpenBIM & Multimodal tools")

    p_call = sub.add_parser("call", help="Invoke any tool by name with JSON arguments")
    p_call.add_argument("tool_name")
    p_call.add_argument("--json", dest="json_args", default="{}", help="JSON object of arguments")

    p_t2b = sub.add_parser("text-to-bim", help="Create a full OpenBIM + 3D project from natural-language text")
    p_t2b.add_argument("prompt")
    p_t2b.add_argument("--projects-root", dest="projects_root", default=None)
    p_t2b.add_argument("--code", dest="project_code", default=None)

    p_t23 = sub.add_parser("text-to-3d", help="Generate OpenCASCADE B-Rep 3D (.glb/.step) from natural-language text")
    p_t23.add_argument("prompt")
    p_t23.add_argument("--out-glb", dest="out_glb_path", default=None)
    p_t23.add_argument("--out-step", dest="out_step_path", default=None)

    p_qa = sub.add_parser("qa", help="Run 3-Gate spatial, 3D audit & visual QA checks on a project")
    p_qa.add_argument("project_dir")
    p_qa.add_argument("--rev", default="rev1")

    p_hist = sub.add_parser("history", help="List SQLite transaction history for a project")
    p_hist.add_argument("project_dir")
    p_hist.add_argument("--rev", default="rev1")
    p_hist.add_argument("--limit", type=int, default=30)

    p_prev = sub.add_parser("preview", help="Simulate a Vietnamese BIM/CAD command in Preview mode")
    p_prev.add_argument("project_dir")
    p_prev.add_argument("prompt")
    p_prev.add_argument("--rev", default="rev1")
    p_prev.add_argument("--guid", dest="target_guid", default=None)

    p_apply = sub.add_parser("apply", help="Apply a staged preview tx_uid into design_spec.json, IFC4, GLB & SQLite")
    p_apply.add_argument("project_dir")
    p_apply.add_argument("tx_uid")
    p_apply.add_argument("--rev", default="rev1")

    p_undo = sub.add_parser("undo", help="Undo the latest applied BIM transaction")
    p_undo.add_argument("project_dir")
    p_undo.add_argument("--rev", default="rev1")

    p_redo = sub.add_parser("redo", help="Redo the most recently undone BIM transaction")
    p_redo.add_argument("project_dir")
    p_redo.add_argument("--rev", default="rev1")

    p_rb = sub.add_parser("rollback", help="Time-travel to a historical target tx_uid")
    p_rb.add_argument("project_dir")
    p_rb.add_argument("tx_uid")
    p_rb.add_argument("--rev", default="rev1")

    ns = parser.parse_args(argv)
    if ns.command == "tools":
        _print_json({"ok": True, "tools": mcp_tools.list_tools()})
        return 0
    if ns.command == "call":
        args = json.loads(ns.json_args or "{}")
        res = mcp_tools.call_tool(ns.tool_name, args)
        _print_json(res)
        return 0 if res.get("ok", True) else 1
    if ns.command == "text-to-bim":
        payload: dict[str, Any] = {"prompt": ns.prompt}
        if ns.projects_root:
            payload["projects_root"] = ns.projects_root
        if ns.project_code:
            payload["project_code"] = ns.project_code
        res = mcp_tools.call_tool("bim_text_to_project", payload)
        _print_json(res)
        return 0 if res.get("ok") else 1
    if ns.command == "text-to-3d":
        payload = {"prompt": ns.prompt}
        if ns.out_glb_path:
            payload["out_glb_path"] = ns.out_glb_path
        if ns.out_step_path:
            payload["out_step_path"] = ns.out_step_path
        res = mcp_tools.call_tool("bim_text_to_3d_brep", payload)
        _print_json(res)
        return 0 if res.get("ok") else 1
    if ns.command == "qa":
        sp = mcp_tools.call_tool("bim_validate_spatial_layout", {"project_dir": ns.project_dir, "rev": ns.rev})
        a3d = mcp_tools.call_tool("bim_audit_3d_scene", {"project_dir": ns.project_dir, "rev": ns.rev})
        vqa = mcp_tools.call_tool("bim_visual_qa_critic", {"project_dir": ns.project_dir, "rev": ns.rev, "use_vlm": False})
        combined = {
            "ok": bool(sp.get("ok") and a3d.get("ok") and vqa.get("passed")),
            "spatial": sp,
            "audit_3d": a3d,
            "visual_qa": vqa,
        }
        _print_json(combined)
        return 0 if combined["ok"] else 1
    if ns.command == "history":
        res = mcp_tools.call_tool("bim_history_list", {"project_dir": ns.project_dir, "rev": ns.rev, "limit": ns.limit})
        _print_json(res)
        return 0 if res.get("ok") else 1
    if ns.command == "preview":
        res = mcp_tools.call_tool(
            "bim_preview_chat_edit",
            {"project_dir": ns.project_dir, "rev": ns.rev, "prompt": ns.prompt, "actor": "cli", "source": "cli", **({"target_guid": ns.target_guid} if ns.target_guid else {})},
        )
        _print_json(res)
        return 0 if res.get("ok") else 1
    if ns.command == "apply":
        res = mcp_tools.call_tool("bim_tx_apply", {"project_dir": ns.project_dir, "rev": ns.rev, "tx_uid": ns.tx_uid})
        _print_json(res)
        return 0 if res.get("ok") else 1
    if ns.command == "undo":
        res = mcp_tools.call_tool("bim_history_undo", {"project_dir": ns.project_dir, "rev": ns.rev})
        _print_json(res)
        return 0 if res.get("ok") else 1
    if ns.command == "redo":
        res = mcp_tools.call_tool("bim_history_redo", {"project_dir": ns.project_dir, "rev": ns.rev})
        _print_json(res)
        return 0 if res.get("ok") else 1
    if ns.command == "rollback":
        res = mcp_tools.call_tool("bim_history_rollback", {"project_dir": ns.project_dir, "rev": ns.rev, "target_tx_uid": ns.tx_uid})
        _print_json(res)
        return 0 if res.get("ok") else 1
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
