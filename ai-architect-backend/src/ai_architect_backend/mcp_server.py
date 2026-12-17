"""Zero-dependency Model Context Protocol (MCP) stdio server for AI Architect OpenBIM & OCP B-Rep."""
from __future__ import annotations

import json
import sys
from typing import Any

from . import mcp_tools

PROTOCOL_VERSION = "2024-11-05"
SERVER_INFO = {"name": "ai-architect-mcp", "version": "1.0.0"}


def handle_jsonrpc_message(msg: dict[str, Any]) -> dict[str, Any] | None:
    """Process one JSON-RPC 2.0 MCP message and return response dict (or None for notifications)."""
    method = str(msg.get("method") or "")
    msg_id = msg.get("id")
    params = msg.get("params") or {}

    if method == "notifications/initialized" or (msg_id is None and method.startswith("notifications/")):
        return None

    def _ok(result: dict[str, Any]) -> dict[str, Any]:
        return {"jsonrpc": "2.0", "id": msg_id, "result": result}

    def _err(code: int, message: str) -> dict[str, Any]:
        return {"jsonrpc": "2.0", "id": msg_id, "error": {"code": code, "message": message}}

    if method == "initialize":
        return _ok(
            {
                "protocolVersion": PROTOCOL_VERSION,
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": SERVER_INFO,
            }
        )

    if method == "ping":
        return _ok({})

    if method == "tools/list":
        return _ok({"tools": mcp_tools.list_tools()})

    if method == "tools/call":
        name = str(params.get("name") or "")
        arguments = params.get("arguments") or {}
        try:
            payload = mcp_tools.call_tool(name, arguments)
            return _ok(
                {
                    "content": [{"type": "text", "text": json.dumps(payload, ensure_ascii=False, indent=2)}],
                    "structuredContent": payload,
                    "isError": False,
                }
            )
        except Exception as exc:
            return _ok(
                {
                    "content": [{"type": "text", "text": json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False)}],
                    "isError": True,
                }
            )

    if msg_id is None:
        return None
    return _err(-32601, f"Method not found: {method}")


def _write_message(payload: dict[str, Any], framed: bool) -> None:
    body = json.dumps(payload, ensure_ascii=False)
    if framed:
        raw = body.encode("utf-8")
        sys.stdout.buffer.write(f"Content-Length: {len(raw)}\r\n\r\n".encode("ascii") + raw)
        sys.stdout.buffer.flush()
    else:
        sys.stdout.write(body + "\n")
        sys.stdout.flush()


def main() -> int:
    """Serve MCP over stdio (auto-detecting Content-Length framing vs newline JSON)."""
    stdin = sys.stdin.buffer
    while True:
        line = stdin.readline()
        if not line:
            return 0
        stripped = line.strip()
        if not stripped:
            continue

        framed = False
        raw_json: bytes
        if stripped.lower().startswith(b"content-length:"):
            framed = True
            length = int(stripped.split(b":", 1)[1].strip())
            while True:
                hdr = stdin.readline()
                if not hdr or hdr in (b"\r\n", b"\n"):
                    break
            raw_json = stdin.read(length)
        else:
            raw_json = stripped

        try:
            msg = json.loads(raw_json.decode("utf-8"))
        except Exception as exc:
            _write_message({"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": str(exc)}}, framed)
            continue

        resp = handle_jsonrpc_message(msg)
        if resp is not None:
            _write_message(resp, framed)


if __name__ == "__main__":
    raise SystemExit(main())
