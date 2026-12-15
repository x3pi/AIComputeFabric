"""SQLite & disk User/Project Administration store for AI Architect Backend."""
from __future__ import annotations

import json
import os
import shutil
import sqlite3
import time
from typing import Any


def _repo_root() -> str:
    # .../ai-architect-backend/src/ai_architect_backend/admin_store.py -> repo root
    here = os.path.abspath(os.path.dirname(__file__))
    return os.path.abspath(os.path.join(here, "..", "..", ".."))


def resolve_sqlite_db_path() -> str:
    env_p = os.environ.get("AI_ARCHITECT_SQLITE_DB", "").strip()
    if env_p:
        return os.path.abspath(env_p)
    return os.path.join(_repo_root(), "ai-architect", ".data", "ai-architect.sqlite")


def resolve_projects_root() -> str:
    env_p = os.environ.get("AI_ARCHITECT_PROJECTS_ROOT", "").strip()
    if env_p:
        return os.path.abspath(env_p)
    data_dir = os.path.dirname(resolve_sqlite_db_path())
    return os.path.join(data_dir, "projects")


def _connect(db_path: str) -> sqlite3.Connection:
    conn = sqlite3.connect(db_path, timeout=5.0, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout = 5000;")
    return conn


def _iso_now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime()) + f".{int((time.time() % 1) * 1000):03d}Z"


def _safe_remove_dir(root_dir: str, child_name: str) -> bool:
    name = str(child_name or "").strip()
    if not name or name in (".", "..") or os.sep in name or "/" in name or "\\" in name:
        return False
    base = os.path.abspath(root_dir)
    target = os.path.abspath(os.path.join(base, name))
    if not target.startswith(base + os.sep):
        return False
    if os.path.isdir(target):
        shutil.rmtree(target, ignore_errors=True)
        return True
    if os.path.exists(target):
        try:
            os.remove(target)
            return True
        except OSError:
            return False
    return False


def _remove_workspace_mirror(data_dir: str, project_code: str) -> None:
    code = str(project_code or "").strip()
    if not code or "/" in code or "\\" in code or ".." in code:
        return
    snap = os.path.join(data_dir, "workspaces", f"{code}.json")
    if os.path.isfile(snap):
        try:
            os.remove(snap)
        except OSError:
            pass
    wdb = os.path.join(data_dir, "workspace-db.json")
    if os.path.isfile(wdb):
        try:
            with open(wdb, encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict) and isinstance(data.get("projects"), dict) and code in data["projects"]:
                data["projects"].pop(code, None)
                tmp = f"{wdb}.{os.getpid()}.tmp"
                with open(tmp, "w", encoding="utf-8") as f:
                    json.dump(data, f, ensure_ascii=False, indent=2)
                os.replace(tmp, wdb)
        except (OSError, ValueError, TypeError):
            pass


def get_users_overview(search: str = "") -> dict[str, Any]:
    """Return user accounts, balances, active sessions, orders summary, and saved projects."""
    db_path = resolve_sqlite_db_path()
    projects_root = resolve_projects_root()
    if not os.path.isfile(db_path):
        return {
            "ok": True,
            "available": False,
            "dbPath": db_path,
            "projectsRoot": projects_root,
            "summary": {
                "totalAccounts": 0,
                "totalCredits": 0,
                "vipAccounts": 0,
                "activeSessions": 0,
                "totalProjects": 0,
                "totalOrders": 0,
            },
            "users": [],
            "projects": [],
        }

    q = str(search or "").strip().lower()
    now_ms = int(time.time() * 1000)
    with _connect(db_path) as conn:
        acc_rows = conn.execute(
            "SELECT email, phone, credits, signup_bonus_granted, full_package_active, payload_json, created_at, updated_at "
            "FROM accounts ORDER BY updated_at DESC"
        ).fetchall()
        proj_rows = conn.execute(
            "SELECT project_code, owner_email, project_title, house_type_id, current_stage, cadfabric_project_id, active_rev, created_at, updated_at "
            "FROM projects ORDER BY updated_at DESC"
        ).fetchall()
        sess_rows = conn.execute(
            "SELECT email, COUNT(*) AS cnt FROM auth_sessions WHERE expires_at > ? GROUP BY email",
            (now_ms,),
        ).fetchall()
        order_cnt_row = conn.execute("SELECT COUNT(*) AS cnt FROM payment_orders").fetchone()
        order_total = int(order_cnt_row["cnt"]) if order_cnt_row else 0

    sess_by_email = {str(r["email"]): int(r["cnt"]) for r in sess_rows}
    proj_by_email: dict[str, int] = {}
    projects_out: list[dict[str, Any]] = []
    for r in proj_rows:
        owner = str(r["owner_email"] or "guest")
        proj_by_email[owner] = proj_by_email.get(owner, 0) + 1
        projects_out.append(
            {
                "projectCode": str(r["project_code"]),
                "ownerEmail": owner,
                "projectTitle": str(r["project_title"]),
                "houseTypeId": str(r["house_type_id"]),
                "currentStage": int(r["current_stage"] or 1),
                "cadfabricProjectId": str(r["cadfabric_project_id"] or ""),
                "activeRev": str(r["active_rev"] or "rev1"),
                "createdAt": str(r["created_at"] or ""),
                "updatedAt": str(r["updated_at"] or ""),
            }
        )

    total_credits = 0
    vip_accounts = 0
    users_all: list[dict[str, Any]] = []
    for r in acc_rows:
        email = str(r["email"])
        phone = str(r["phone"] or "")
        credits = int(r["credits"] or 0)
        vip = bool(r["full_package_active"])
        total_credits += credits
        if vip:
            vip_accounts += 1
        try:
            payload = json.loads(r["payload_json"] or "{}")
        except (ValueError, TypeError):
            payload = {}
        ledger_hist = payload.get("ledgerHistory") if isinstance(payload, dict) else []
        recent_ledger = list(ledger_hist[:3]) if isinstance(ledger_hist, list) else []
        item = {
            "email": email,
            "phone": phone,
            "credits": credits,
            "signupBonusGranted": bool(r["signup_bonus_granted"]),
            "fullPackageActive": vip,
            "projectCount": proj_by_email.get(email, 0),
            "activeSessions": sess_by_email.get(email, 0),
            "createdAt": str(r["created_at"] or ""),
            "updatedAt": str(r["updated_at"] or ""),
            "recentLedger": recent_ledger,
        }
        if not q or q in email.lower() or q in phone.lower():
            users_all.append(item)

    if q:
        filtered_projects = [
            p
            for p in projects_out
            if q in p["projectCode"].lower()
            or q in p["ownerEmail"].lower()
            or q in p["projectTitle"].lower()
        ]
    else:
        filtered_projects = projects_out

    return {
        "ok": True,
        "available": True,
        "dbPath": db_path,
        "projectsRoot": projects_root,
        "summary": {
            "totalAccounts": len(acc_rows),
            "totalCredits": total_credits,
            "vipAccounts": vip_accounts,
            "activeSessions": sum(sess_by_email.values()),
            "totalProjects": len(proj_rows),
            "totalOrders": order_total,
        },
        "users": users_all,
        "projects": filtered_projects,
    }


def update_user_account(
    email: str,
    *,
    credit_delta: int | None = None,
    set_credits: int | None = None,
    full_package_active: bool | None = None,
    note: str = "",
) -> dict[str, Any]:
    """Adjust user credits or VIP package flag inside SQLite (`accounts` table + payload_json audit)."""
    target_email = str(email or "").strip().lower()
    if not target_email:
        raise ValueError("Thiếu email tài khoản cần cập nhật.")
    db_path = resolve_sqlite_db_path()
    if not os.path.isfile(db_path):
        raise FileNotFoundError(f"Không tìm thấy cơ sở dữ liệu SQLite: {db_path}")

    with _connect(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE;")
        try:
            row = conn.execute(
                "SELECT email, phone, credits, full_package_active, payload_json, created_at FROM accounts WHERE lower(email) = ?",
                (target_email,),
            ).fetchone()
            if not row:
                raise ValueError(f"Không tìm thấy tài khoản '{email}'.")
            canonical_email = str(row["email"])
            old_credits = int(row["credits"] or 0)
            old_vip = bool(row["full_package_active"])

            if set_credits is not None:
                new_credits = max(0, int(set_credits))
            elif credit_delta is not None:
                new_credits = max(0, old_credits + int(credit_delta))
            else:
                new_credits = old_credits

            new_vip = old_vip if full_package_active is None else bool(full_package_active)
            now_iso = _iso_now()

            try:
                payload = json.loads(row["payload_json"] or "{}")
            except (ValueError, TypeError):
                payload = {}
            if not isinstance(payload, dict):
                payload = {}
            payload["email"] = canonical_email
            payload["credits"] = new_credits
            payload["fullPackageActive"] = new_vip
            payload["updatedAt"] = now_iso

            delta_applied = new_credits - old_credits
            if delta_applied != 0 or (full_package_active is not None and new_vip != old_vip):
                hist = payload.get("ledgerHistory")
                if not isinstance(hist, list):
                    hist = []
                desc = str(note or "").strip() or (
                    f"Admin Backend điều chỉnh ({delta_applied:+d} credit"
                    + (f", VIP={'Bật' if new_vip else 'Tắt'}" if new_vip != old_vip else "")
                    + ")"
                )
                hist.insert(
                    0,
                    {
                        "id": f"adm_{int(time.time() * 1000)}",
                        "type": "admin_adjust",
                        "delta": delta_applied,
                        "balanceAfter": new_credits,
                        "description": desc,
                        "createdAt": now_iso,
                    },
                )
                payload["ledgerHistory"] = hist[:40]

            conn.execute(
                "UPDATE accounts SET credits = ?, full_package_active = ?, payload_json = ?, updated_at = ? WHERE email = ?",
                (new_credits, 1 if new_vip else 0, json.dumps(payload, ensure_ascii=False), now_iso, canonical_email),
            )
            conn.execute("COMMIT;")
        except Exception:
            conn.execute("ROLLBACK;")
            raise

    return {
        "ok": True,
        "email": canonical_email,
        "credits": new_credits,
        "fullPackageActive": new_vip,
        "delta": delta_applied,
    }


def revoke_user_sessions(email: str) -> dict[str, Any]:
    """Invalidate all active login sessions for a user."""
    target_email = str(email or "").strip().lower()
    if not target_email:
        raise ValueError("Thiếu email tài khoản.")
    db_path = resolve_sqlite_db_path()
    if not os.path.isfile(db_path):
        return {"ok": True, "email": target_email, "revoked": 0}
    with _connect(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE;")
        try:
            cur = conn.execute("DELETE FROM auth_sessions WHERE lower(email) = ?", (target_email,))
            conn.execute("COMMIT;")
            return {"ok": True, "email": target_email, "revoked": int(cur.rowcount or 0)}
        except Exception:
            conn.execute("ROLLBACK;")
            raise


def delete_project(project_code: str) -> dict[str, Any]:
    """Delete a single saved project from SQLite, `.data/workspaces`, and `.data/projects`."""
    code = str(project_code or "").strip()
    if not code:
        raise ValueError("Thiếu mã dự án cần xóa.")
    db_path = resolve_sqlite_db_path()
    data_dir = os.path.dirname(db_path)
    projects_root = resolve_projects_root()

    cf_pid = ""
    if os.path.isfile(db_path):
        with _connect(db_path) as conn:
            conn.execute("BEGIN IMMEDIATE;")
            try:
                row = conn.execute(
                    "SELECT project_code, cadfabric_project_id FROM projects WHERE project_code = ?",
                    (code,),
                ).fetchone()
                if not row:
                    raise ValueError(f"Không tìm thấy dự án '{code}'.")
                cf_pid = str(row["cadfabric_project_id"] or "")
                conn.execute("DELETE FROM projects WHERE project_code = ?", (code,))
                conn.execute("COMMIT;")
            except Exception:
                conn.execute("ROLLBACK;")
                raise

    if cf_pid:
        _safe_remove_dir(projects_root, cf_pid)
    _remove_workspace_mirror(data_dir, code)
    return {"ok": True, "projectCode": code, "cadfabricProjectId": cf_pid}


def delete_user_account(email: str, *, delete_projects: bool = True) -> dict[str, Any]:
    """Delete a user account, active sessions, OTPs, and optionally all of their projects."""
    target_email = str(email or "").strip().lower()
    if not target_email:
        raise ValueError("Thiếu email tài khoản cần xóa.")
    db_path = resolve_sqlite_db_path()
    data_dir = os.path.dirname(db_path)
    projects_root = resolve_projects_root()
    if not os.path.isfile(db_path):
        raise FileNotFoundError(f"Không tìm thấy SQLite DB: {db_path}")

    proj_items: list[tuple[str, str]] = []
    with _connect(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE;")
        try:
            row = conn.execute("SELECT email FROM accounts WHERE lower(email) = ?", (target_email,)).fetchone()
            if not row:
                raise ValueError(f"Không tìm thấy tài khoản '{email}'.")
            canonical = str(row["email"])
            if delete_projects:
                p_rows = conn.execute(
                    "SELECT project_code, cadfabric_project_id FROM projects WHERE lower(owner_email) = ?",
                    (target_email,),
                ).fetchall()
                proj_items = [(str(r["project_code"]), str(r["cadfabric_project_id"] or "")) for r in p_rows]
                conn.execute("DELETE FROM projects WHERE lower(owner_email) = ?", (target_email,))
            conn.execute("DELETE FROM auth_sessions WHERE lower(email) = ?", (target_email,))
            conn.execute("DELETE FROM otp_challenges WHERE lower(target_email) = ?", (target_email,))
            conn.execute("DELETE FROM claimed_bonuses WHERE lower(owner_email) = ?", (target_email,))
            conn.execute("DELETE FROM accounts WHERE email = ?", (canonical,))
            conn.execute("COMMIT;")
        except Exception:
            conn.execute("ROLLBACK;")
            raise

    for code, cf_pid in proj_items:
        if cf_pid:
            _safe_remove_dir(projects_root, cf_pid)
        _remove_workspace_mirror(data_dir, code)

    return {"ok": True, "email": canonical, "deletedProjects": len(proj_items)}


def purge_all_projects() -> dict[str, Any]:
    """Delete ALL project records and disk workspaces/BIM folders while keeping user accounts intact."""
    db_path = resolve_sqlite_db_path()
    data_dir = os.path.dirname(db_path)
    projects_root = resolve_projects_root()

    removed_rows = 0
    if os.path.isfile(db_path):
        with _connect(db_path) as conn:
            conn.execute("BEGIN IMMEDIATE;")
            try:
                cur = conn.execute("DELETE FROM projects")
                removed_rows = int(cur.rowcount or 0)
                conn.execute("COMMIT;")
            except Exception:
                conn.execute("ROLLBACK;")
                raise

    removed_dirs = 0
    if os.path.isdir(projects_root):
        for name in os.listdir(projects_root):
            if _safe_remove_dir(projects_root, name):
                removed_dirs += 1

    removed_snaps = 0
    ws_dir = os.path.join(data_dir, "workspaces")
    if os.path.isdir(ws_dir):
        for name in os.listdir(ws_dir):
            if name.endswith(".json"):
                try:
                    os.remove(os.path.join(ws_dir, name))
                    removed_snaps += 1
                except OSError:
                    pass

    wdb = os.path.join(data_dir, "workspace-db.json")
    if os.path.isfile(wdb):
        try:
            tmp = f"{wdb}.{os.getpid()}.tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump({"projects": {}}, f, ensure_ascii=False, indent=2)
            os.replace(tmp, wdb)
        except OSError:
            pass

    return {
        "ok": True,
        "deletedRows": removed_rows,
        "deletedProjectDirs": removed_dirs,
        "deletedSnapshots": removed_snaps,
    }
