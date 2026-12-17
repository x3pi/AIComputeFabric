"""Single-file per-project SQLite WAL transaction log, Preview -> Apply staging, and Undo/Redo/Rollback engine."""
from __future__ import annotations

import copy
import datetime as _dt
import json
import os
import sqlite3
import time
import uuid
import zlib
from typing import Any


def _utc_now() -> str:
    return _dt.datetime.now(_dt.timezone.utc).isoformat()


def history_db_path(project_dir: str) -> str:
    """Return path to the single SQLite history database for an AI Architect project."""
    return os.path.join(os.path.abspath(project_dir), "project_history.sqlite")


def _connect(project_dir: str) -> sqlite3.Connection:
    os.makedirs(os.path.abspath(project_dir), exist_ok=True)
    db_path = history_db_path(project_dir)
    conn = sqlite3.connect(db_path, timeout=15.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    conn.execute("PRAGMA busy_timeout=5000")
    return conn


def init_history_db(project_dir: str) -> str:
    """Ensure SQLite WAL schema exists and return DB file path."""
    with _connect(project_dir) as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS transactions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                tx_uid TEXT UNIQUE NOT NULL,
                rev TEXT NOT NULL,
                actor TEXT NOT NULL DEFAULT 'ai_chat',
                source TEXT NOT NULL DEFAULT 'chat',
                severity TEXT NOT NULL DEFAULT 'minor',
                status TEXT NOT NULL DEFAULT 'applied',
                prompt TEXT NOT NULL DEFAULT '',
                summary_json TEXT NOT NULL DEFAULT '[]',
                tool_calls_json TEXT NOT NULL DEFAULT '[]',
                metrics_json TEXT NOT NULL DEFAULT '{}',
                qa_json TEXT NOT NULL DEFAULT '{}',
                error_text TEXT,
                before_spec_z BLOB,
                after_spec_z BLOB,
                created_at TEXT NOT NULL,
                applied_at TEXT
            );
            CREATE INDEX IF NOT EXISTS idx_tx_rev_status_id
                ON transactions(rev, status, id);
            CREATE TABLE IF NOT EXISTS cursor_state (
                rev TEXT PRIMARY KEY,
                current_tx_uid TEXT,
                updated_at TEXT NOT NULL
            );
            """
        )
    return history_db_path(project_dir)


def _pack_spec(spec: dict[str, Any] | None) -> bytes | None:
    if spec is None:
        return None
    raw = json.dumps(spec, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return zlib.compress(raw, level=6)


def _unpack_spec(blob: bytes | None) -> dict[str, Any] | None:
    if not blob:
        return None
    return json.loads(zlib.decompress(blob).decode("utf-8"))


def _jloads(raw: str | None, default: Any) -> Any:
    if not raw:
        return default
    try:
        return json.loads(raw)
    except Exception:
        return default


def _row_to_dict(row: sqlite3.Row, *, include_specs: bool = False) -> dict[str, Any]:
    out: dict[str, Any] = {
        "id": int(row["id"]),
        "txUid": str(row["tx_uid"]),
        "rev": str(row["rev"]),
        "actor": str(row["actor"]),
        "source": str(row["source"]),
        "severity": str(row["severity"]),
        "status": str(row["status"]),
        "prompt": str(row["prompt"] or ""),
        "summaryVi": _jloads(row["summary_json"], []),
        "toolCalls": _jloads(row["tool_calls_json"], []),
        "metrics": _jloads(row["metrics_json"], {}),
        "qa": _jloads(row["qa_json"], {}),
        "error": row["error_text"],
        "createdAt": str(row["created_at"]),
        "appliedAt": row["applied_at"],
    }
    if include_specs:
        out["beforeSpec"] = _unpack_spec(row["before_spec_z"])
        out["afterSpec"] = _unpack_spec(row["after_spec_z"])
    return out


def _new_tx_uid(prefix: str = "tx") -> str:
    return f"{prefix}-{int(time.time())}-{uuid.uuid4().hex[:6]}"


def stage_preview(
    project_dir: str,
    rev: str = "rev1",
    *,
    actor: str = "ai_chat",
    source: str = "chat",
    severity: str = "major",
    prompt: str = "",
    summary_vi: list[str] | None = None,
    tool_calls: list[dict[str, Any]] | None = None,
    before_spec: dict[str, Any] | None = None,
    after_spec: dict[str, Any] | None = None,
    metrics: dict[str, Any] | None = None,
    qa: dict[str, Any] | None = None,
    preview_uid: str | None = None,
) -> dict[str, Any]:
    """Stage a pending `Preview` transaction inside `project_history.sqlite` without touching `design_spec.json`."""
    init_history_db(project_dir)
    tx_uid = preview_uid or _new_tx_uid("prev")
    now = _utc_now()
    with _connect(project_dir) as conn:
        conn.execute(
            """
            INSERT INTO transactions (
                tx_uid, rev, actor, source, severity, status, prompt,
                summary_json, tool_calls_json, metrics_json, qa_json,
                before_spec_z, after_spec_z, created_at
            ) VALUES (?, ?, ?, ?, ?, 'preview', ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                tx_uid,
                str(rev or "rev1"),
                str(actor or "ai_chat"),
                str(source or "chat"),
                str(severity or "major"),
                str(prompt or ""),
                json.dumps(list(summary_vi or []), ensure_ascii=False),
                json.dumps(list(tool_calls or []), ensure_ascii=False),
                json.dumps(dict(metrics or {}), ensure_ascii=False),
                json.dumps(dict(qa or {}), ensure_ascii=False),
                _pack_spec(before_spec),
                _pack_spec(after_spec),
                now,
            ),
        )
        row = conn.execute("SELECT * FROM transactions WHERE tx_uid = ?", (tx_uid,)).fetchone()
    return _row_to_dict(row, include_specs=False)


def get_transaction(
    project_dir: str,
    tx_uid: str,
    *,
    include_specs: bool = False,
) -> dict[str, Any] | None:
    """Fetch a single transaction record from SQLite."""
    if not os.path.isfile(history_db_path(project_dir)):
        return None
    with _connect(project_dir) as conn:
        row = conn.execute("SELECT * FROM transactions WHERE tx_uid = ?", (str(tx_uid),)).fetchone()
        if row is None:
            return None
        return _row_to_dict(row, include_specs=include_specs)


def cancel_preview(project_dir: str, tx_uid: str) -> dict[str, Any]:
    """Cancel a staged `preview` transaction without modifying the BIM model."""
    init_history_db(project_dir)
    with _connect(project_dir) as conn:
        row = conn.execute("SELECT * FROM transactions WHERE tx_uid = ?", (str(tx_uid),)).fetchone()
        if row is None:
            return {"ok": False, "error": f"Không tìm thấy transaction `{tx_uid}`."}
        if row["status"] != "preview":
            return {"ok": False, "error": f"Transaction `{tx_uid}` đang ở trạng thái `{row['status']}`, không thể hủy."}
        conn.execute("UPDATE transactions SET status = 'cancelled' WHERE tx_uid = ?", (str(tx_uid),))
        rev = str(row["rev"])
    return {
        "ok": True,
        "txUid": str(tx_uid),
        "status": "cancelled",
        "rev": rev,
        "history": list_transactions(project_dir, rev=rev, limit=30),
    }


def mark_rolled_back(project_dir: str, tx_uid: str, error_msg: str = "") -> None:
    """Mark a failed apply transaction as `rolled_back` with diagnostic reason."""
    if not tx_uid or not os.path.isfile(history_db_path(project_dir)):
        return
    with _connect(project_dir) as conn:
        conn.execute(
            "UPDATE transactions SET status = 'rolled_back', error_text = ? WHERE tx_uid = ?",
            (str(error_msg or "")[:1000], str(tx_uid)),
        )


def commit_transaction(
    project_dir: str,
    rev: str = "rev1",
    *,
    tx_uid: str | None = None,
    actor: str = "ai_chat",
    source: str = "chat",
    severity: str = "minor",
    prompt: str = "",
    summary_vi: list[str] | None = None,
    tool_calls: list[dict[str, Any]] | None = None,
    before_spec: dict[str, Any] | None = None,
    after_spec: dict[str, Any] | None = None,
    metrics: dict[str, Any] | None = None,
    qa: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Commit a transaction (either promoting an existing `preview` or recording an applied mutation)."""
    init_history_db(project_dir)
    rev_s = str(rev or "rev1")
    now = _utc_now()
    uid = str(tx_uid or _new_tx_uid("tx"))

    with _connect(project_dir) as conn:
        # Linear history: new applied commit supersedes any previously undone redo branch
        conn.execute(
            "UPDATE transactions SET status = 'superseded' WHERE rev = ? AND status = 'undone'",
            (rev_s,),
        )
        existing = conn.execute("SELECT id FROM transactions WHERE tx_uid = ?", (uid,)).fetchone()
        if existing is not None:
            conn.execute(
                """
                UPDATE transactions
                SET status = 'applied',
                    applied_at = ?,
                    summary_json = COALESCE(NULLIF(?, '[]'), summary_json),
                    tool_calls_json = COALESCE(NULLIF(?, '[]'), tool_calls_json),
                    metrics_json = CASE WHEN ? != '{}' THEN ? ELSE metrics_json END,
                    qa_json = CASE WHEN ? != '{}' THEN ? ELSE qa_json END,
                    before_spec_z = COALESCE(?, before_spec_z),
                    after_spec_z = COALESCE(?, after_spec_z)
                WHERE tx_uid = ?
                """,
                (
                    now,
                    json.dumps(list(summary_vi or []), ensure_ascii=False),
                    json.dumps(list(tool_calls or []), ensure_ascii=False),
                    json.dumps(dict(metrics or {}), ensure_ascii=False),
                    json.dumps(dict(metrics or {}), ensure_ascii=False),
                    json.dumps(dict(qa or {}), ensure_ascii=False),
                    json.dumps(dict(qa or {}), ensure_ascii=False),
                    _pack_spec(before_spec),
                    _pack_spec(after_spec),
                    uid,
                ),
            )
        else:
            conn.execute(
                """
                INSERT INTO transactions (
                    tx_uid, rev, actor, source, severity, status, prompt,
                    summary_json, tool_calls_json, metrics_json, qa_json,
                    before_spec_z, after_spec_z, created_at, applied_at
                ) VALUES (?, ?, ?, ?, ?, 'applied', ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    uid,
                    rev_s,
                    str(actor or "ai_chat"),
                    str(source or "chat"),
                    str(severity or "minor"),
                    str(prompt or ""),
                    json.dumps(list(summary_vi or []), ensure_ascii=False),
                    json.dumps(list(tool_calls or []), ensure_ascii=False),
                    json.dumps(dict(metrics or {}), ensure_ascii=False),
                    json.dumps(dict(qa or {}), ensure_ascii=False),
                    _pack_spec(before_spec),
                    _pack_spec(after_spec),
                    now,
                    now,
                ),
            )
        conn.execute(
            """
            INSERT INTO cursor_state (rev, current_tx_uid, updated_at)
            VALUES (?, ?, ?)
            ON CONFLICT(rev) DO UPDATE SET current_tx_uid = excluded.current_tx_uid, updated_at = excluded.updated_at
            """,
            (rev_s, uid, now),
        )
        row = conn.execute("SELECT * FROM transactions WHERE tx_uid = ?", (uid,)).fetchone()
    return _row_to_dict(row, include_specs=False)


def list_transactions(
    project_dir: str,
    rev: str = "rev1",
    *,
    limit: int = 50,
    include_previews: bool = False,
) -> dict[str, Any]:
    """Return audit timeline + cursor flags (`canUndo`, `canRedo`) for a project revision."""
    db_path = history_db_path(project_dir)
    rev_s = str(rev or "rev1")
    if not os.path.isfile(db_path):
        return {
            "ok": True,
            "dbPath": db_path,
            "rev": rev_s,
            "currentTxUid": None,
            "canUndo": False,
            "canRedo": False,
            "count": 0,
            "transactions": [],
        }

    with _connect(project_dir) as conn:
        cur_row = conn.execute("SELECT current_tx_uid FROM cursor_state WHERE rev = ?", (rev_s,)).fetchone()
        current_uid = str(cur_row["current_tx_uid"]) if cur_row and cur_row["current_tx_uid"] else None

        can_undo = (
            conn.execute(
                "SELECT COUNT(1) AS c FROM transactions WHERE rev = ? AND status = 'applied' AND before_spec_z IS NOT NULL",
                (rev_s,),
            ).fetchone()["c"]
            > 0
        )
        can_redo = (
            conn.execute(
                "SELECT COUNT(1) AS c FROM transactions WHERE rev = ? AND status = 'undone' AND after_spec_z IS NOT NULL",
                (rev_s,),
            ).fetchone()["c"]
            > 0
        )
        if include_previews:
            rows = conn.execute(
                "SELECT * FROM transactions WHERE rev = ? AND status != 'superseded' ORDER BY id DESC LIMIT ?",
                (rev_s, max(1, int(limit))),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM transactions WHERE rev = ? AND status IN ('applied', 'undone', 'rolled_back') ORDER BY id DESC LIMIT ?",
                (rev_s, max(1, int(limit))),
            ).fetchall()

    items = [_row_to_dict(r, include_specs=False) for r in rows]
    return {
        "ok": True,
        "dbPath": db_path,
        "rev": rev_s,
        "currentTxUid": current_uid,
        "canUndo": bool(can_undo),
        "canRedo": bool(can_redo),
        "count": len(items),
        "transactions": items,
    }


def _spec_summary_counts(spec: dict[str, Any]) -> dict[str, Any]:
    storeys = [s for s in (spec.get("storeys") or []) if not s.get("is_roof") and str(s.get("id", "")).upper() != "ROOF"]
    spaces = spec.get("spaces") or []
    ext = spec.get("exterior") or {}
    ext_cfg = spec.get("exterior_config") or {}
    part_mats = ext_cfg.get("part_materials") or spec.get("part_materials") or {}
    return {
        "floors": len(storeys),
        "spacesCount": len(spaces),
        "wallsCount": len(spec.get("walls") or []),
        "openingsCount": len(spec.get("openings") or []),
        "bimCadCount": len(spec.get("bim_cad_features") or []),
        "roofType": str(ext.get("roofType") or ext_cfg.get("roof_kind") or ""),
        "hasPool": bool(ext.get("hasPool") or (spec.get("template_3d_context") or {}).get("has_pool")),
        "partMaterials": copy.deepcopy(part_mats),
    }


def diff_transactions(project_dir: str, tx_a: str, tx_b: str) -> dict[str, Any]:
    """Compare two stored transactions (or compare a tx's `beforeSpec` vs `afterSpec` if `tx_a == tx_b`)."""
    rec_a = get_transaction(project_dir, tx_a, include_specs=True)
    rec_b = get_transaction(project_dir, tx_b, include_specs=True)
    if not rec_a or not rec_b:
        return {"ok": False, "error": "Không tìm thấy transaction để so sánh."}

    spec_a = rec_a.get("beforeSpec") if tx_a == tx_b else (rec_a.get("afterSpec") or rec_a.get("beforeSpec"))
    spec_b = rec_b.get("afterSpec") or rec_b.get("beforeSpec")
    if not spec_a or not spec_b:
        return {"ok": False, "error": "Transaction không chứa snapshot spec để so sánh."}

    ca = _spec_summary_counts(spec_a)
    cb = _spec_summary_counts(spec_b)

    mat_changes: dict[str, dict[str, Any]] = {}
    all_parts = sorted(set(ca["partMaterials"].keys()) | set(cb["partMaterials"].keys()))
    for p in all_parts:
        if ca["partMaterials"].get(p) != cb["partMaterials"].get(p):
            mat_changes[p] = {"before": ca["partMaterials"].get(p), "after": cb["partMaterials"].get(p)}

    bim_ids_a = {str(f.get("id")) for f in (spec_a.get("bim_cad_features") or [])}
    bim_ids_b = {str(f.get("id")) for f in (spec_b.get("bim_cad_features") or [])}

    return {
        "ok": True,
        "txA": tx_a,
        "txB": tx_b,
        "deltas": {
            "floors": cb["floors"] - ca["floors"],
            "spaces": cb["spacesCount"] - ca["spacesCount"],
            "walls": cb["wallsCount"] - ca["wallsCount"],
            "openings": cb["openingsCount"] - ca["openingsCount"],
            "bimCadFeatures": cb["bimCadCount"] - ca["bimCadCount"],
        },
        "bimCadAdded": sorted(bim_ids_b - bim_ids_a),
        "bimCadRemoved": sorted(bim_ids_a - bim_ids_b),
        "roofBefore": ca["roofType"],
        "roofAfter": cb["roofType"],
        "materialChanges": mat_changes,
    }


def restore_spec_and_rebuild(
    project_dir: str,
    rev: str,
    target_spec: dict[str, Any],
    *,
    rebuild_ifc: bool = True,
    rebuild_glb: bool = True,
    rebuild_drawings: bool = False,
) -> dict[str, Any]:
    """Write `target_spec` under lock and synchronize QTO, BOQ, GLB, and IFC4."""
    from . import aa_glb_standalone, aa_template_3d, chat_edit, engine as E, ifc_builder
    from .cost_vn import estimate_project_cost, export_cost_deliverables
    from .flow_io import _write_json
    from .qto_engine import compute_project_qto

    _, spath = E.load_spec(project_dir, rev)
    restored = copy.deepcopy(target_spec)
    restored = E.propagate_spec(restored)
    if restored.get("blueprint_3d"):
        restored = aa_template_3d.refresh_spec_blueprint_3d(restored)

    with chat_edit.project_lock(project_dir, "khôi phục snapshot thiết kế BIM"):
        _write_json(spath, restored)

    rdir = os.path.dirname(os.path.abspath(spath))
    pb_path = E.project_pricebook(project_dir)
    qto = compute_project_qto(restored, pricebook_path=pb_path)
    est = estimate_project_cost(restored, qto, pricebook_path=pb_path)
    export_cost_deliverables(qto, est, os.path.join(rdir, "cost"))

    ifc_path = os.path.join(rdir, "build", "design.ifc")
    ifc_rebuilt = False
    if rebuild_ifc or os.path.isfile(ifc_path):
        os.makedirs(os.path.dirname(ifc_path), exist_ok=True)
        ifc_builder.compile_ifc4(restored, ifc_path)
        ifc_rebuilt = True

    glb_rebuilt = False
    if rebuild_glb:
        glb_path = os.path.join(rdir, "ai_architect", "building_standalone.glb")
        os.makedirs(os.path.dirname(glb_path), exist_ok=True)
        aa_glb_standalone.export_fast_standalone_glb(restored, glb_path)
        glb_rebuilt = True

    if rebuild_drawings:
        try:
            from . import aa_blueprint_drawings
            aa_blueprint_drawings.export_blueprint_technical_drawings(project_dir, rev)
        except Exception:
            pass

    return {"ifcRebuilt": ifc_rebuilt, "glbRebuilt": glb_rebuilt}


def undo_transaction(
    project_dir: str,
    rev: str = "rev1",
    *,
    rebuild_ifc: bool = True,
) -> dict[str, Any]:
    """Undo the most recent `applied` transaction for `rev` and rebuild synced BIM outputs."""
    init_history_db(project_dir)
    rev_s = str(rev or "rev1")
    with _connect(project_dir) as conn:
        row = conn.execute(
            "SELECT * FROM transactions WHERE rev = ? AND status = 'applied' AND before_spec_z IS NOT NULL ORDER BY id DESC LIMIT 1",
            (rev_s,),
        ).fetchone()
    if row is None:
        return {
            "ok": False,
            "error": "Không có thao tác nào để hoàn tác (Undo).",
            "rev": rev_s,
            "history": list_transactions(project_dir, rev=rev_s),
        }

    tx_uid = str(row["tx_uid"])
    before_spec = _unpack_spec(row["before_spec_z"])
    if before_spec is None:
        return {"ok": False, "error": f"Transaction `{tx_uid}` thiếu snapshot beforeSpec."}

    rebuild = restore_spec_and_rebuild(project_dir, rev_s, before_spec, rebuild_ifc=rebuild_ifc)
    now = _utc_now()
    with _connect(project_dir) as conn:
        conn.execute("UPDATE transactions SET status = 'undone' WHERE tx_uid = ?", (tx_uid,))
        prev_row = conn.execute(
            "SELECT tx_uid FROM transactions WHERE rev = ? AND status = 'applied' ORDER BY id DESC LIMIT 1",
            (rev_s,),
        ).fetchone()
        new_cur = str(prev_row["tx_uid"]) if prev_row else None
        conn.execute(
            """
            INSERT INTO cursor_state (rev, current_tx_uid, updated_at)
            VALUES (?, ?, ?)
            ON CONFLICT(rev) DO UPDATE SET current_tx_uid = excluded.current_tx_uid, updated_at = excluded.updated_at
            """,
            (rev_s, new_cur, now),
        )

    hist = list_transactions(project_dir, rev=rev_s)
    return {
        "ok": True,
        "rev": rev_s,
        "undoneTxUid": tx_uid,
        "currentTxUid": hist["currentTxUid"],
        "canUndo": hist["canUndo"],
        "canRedo": hist["canRedo"],
        "summaryVi": _jloads(row["summary_json"], []),
        "rebuild": rebuild,
        "history": hist,
    }


def redo_transaction(
    project_dir: str,
    rev: str = "rev1",
    *,
    rebuild_ifc: bool = True,
) -> dict[str, Any]:
    """Redo the earliest `undone` transaction for `rev` and rebuild synced BIM outputs."""
    init_history_db(project_dir)
    rev_s = str(rev or "rev1")
    with _connect(project_dir) as conn:
        row = conn.execute(
            "SELECT * FROM transactions WHERE rev = ? AND status = 'undone' AND after_spec_z IS NOT NULL ORDER BY id ASC LIMIT 1",
            (rev_s,),
        ).fetchone()
    if row is None:
        return {
            "ok": False,
            "error": "Không có thao tác nào để làm lại (Redo).",
            "rev": rev_s,
            "history": list_transactions(project_dir, rev=rev_s),
        }

    tx_uid = str(row["tx_uid"])
    after_spec = _unpack_spec(row["after_spec_z"])
    if after_spec is None:
        return {"ok": False, "error": f"Transaction `{tx_uid}` thiếu snapshot afterSpec."}

    rebuild = restore_spec_and_rebuild(project_dir, rev_s, after_spec, rebuild_ifc=rebuild_ifc)
    now = _utc_now()
    with _connect(project_dir) as conn:
        conn.execute(
            "UPDATE transactions SET status = 'applied', applied_at = ? WHERE tx_uid = ?",
            (now, tx_uid),
        )
        conn.execute(
            """
            INSERT INTO cursor_state (rev, current_tx_uid, updated_at)
            VALUES (?, ?, ?)
            ON CONFLICT(rev) DO UPDATE SET current_tx_uid = excluded.current_tx_uid, updated_at = excluded.updated_at
            """,
            (rev_s, tx_uid, now),
        )

    hist = list_transactions(project_dir, rev=rev_s)
    return {
        "ok": True,
        "rev": rev_s,
        "redoneTxUid": tx_uid,
        "currentTxUid": hist["currentTxUid"],
        "canUndo": hist["canUndo"],
        "canRedo": hist["canRedo"],
        "summaryVi": _jloads(row["summary_json"], []),
        "rebuild": rebuild,
        "history": hist,
    }


def rollback_to_transaction(
    project_dir: str,
    rev: str = "rev1",
    target_tx_uid: str = "",
    *,
    rebuild_ifc: bool = True,
) -> dict[str, Any]:
    """Time-travel to a historical transaction's state and log an append-only audit entry."""
    from . import engine as E

    init_history_db(project_dir)
    rev_s = str(rev or "rev1")
    rec = get_transaction(project_dir, target_tx_uid, include_specs=True)
    if rec is None:
        return {"ok": False, "error": f"Không tìm thấy mốc lịch sử `{target_tx_uid}`."}

    target_spec = rec.get("afterSpec") or rec.get("beforeSpec")
    if target_spec is None:
        return {"ok": False, "error": f"Mốc `{target_tx_uid}` không có dữ liệu snapshot."}

    cur_spec, _ = E.load_spec(project_dir, rev_s)
    rebuild = restore_spec_and_rebuild(project_dir, rev_s, target_spec, rebuild_ifc=rebuild_ifc)
    rb_tx = commit_transaction(
        project_dir,
        rev_s,
        actor="user",
        source="rollback",
        severity="major",
        prompt=f"Khôi phục mô hình về mốc {target_tx_uid}",
        summary_vi=[f"Khôi phục mô hình về mốc {target_tx_uid} ({rec.get('prompt') or 'không mô tả'})"],
        tool_calls=[{"tool": "rollback_to_transaction", "params": {"target_tx_uid": target_tx_uid}}],
        before_spec=cur_spec,
        after_spec=target_spec,
    )
    hist = list_transactions(project_dir, rev=rev_s)
    return {
        "ok": True,
        "rev": rev_s,
        "restoredToTxUid": target_tx_uid,
        "txUid": rb_tx["txUid"],
        "summaryVi": rb_tx["summaryVi"],
        "rebuild": rebuild,
        "history": hist,
    }
