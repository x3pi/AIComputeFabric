#!/usr/bin/env python3
"""Overnight End-to-End QA Runner for AI Architect (5 Flagship Vietnamese House Models).

Creates a fresh QA account via real Demo OTP API, unlocks Full Package per project,
and runs all 5 models sequentially through:
  1. Workspace project creation (`POST /api/projects`)
  2. Full Package demo activation (`POST /api/billing/orders` -> `demo-confirm`)
  3. Initial 2D + 3D OpenBIM synthesis (`POST /api/ai/architect/exterior-3d`)
  4. AI Chat Natural-Language Parametric Kits (Preview -> Apply)
  5. 1-Click Rollback + Re-apply verification (Model 1)
  6. MEP Clash Check & Resolve + Structural TCVN Sync + Structural Handoff & BBS guard (`Null != 0`)
  7. Full Technical Sync (`POST /api/cadfabric/v2/projects/:id/sync`)
  8. Full Sovereign Cycles RTX 3060 OPTIX Photorealistic Gauntlet (`POST /gauntlet/run`)
  9. Role 7 Construction Sign-Off Autofix & Audit (`POST /handover/autofix`, `POST /handover/audit`)
 10. Stage 10 Artifact URL verification (`HTTP 200` + byte size > 0 for PDF, DXF, IFC4, GLB, XLSX, CSV, ZIP)
 11. UI-compatible workspace snapshot persistence (`PUT /api/projects/:projectCode/state`)
 12. Progressive markdown + JSON reporting after every model.
"""
from __future__ import annotations

from datetime import datetime, timezone
import http.cookiejar
import json
import os
import sys
import time
import traceback
from typing import Any
import urllib.error
import urllib.parse
import urllib.request

BASE_URL = os.environ.get("AI_ARCHITECT_URL", "http://127.0.0.1:3000").rstrip("/")
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
AI_ARCHITECT_DIR = os.path.join(REPO_ROOT, "ai-architect")
DATA_DIR = os.path.join(AI_ARCHITECT_DIR, ".data")
RESULTS_JSON_PATH = os.path.join(DATA_DIR, "overnight_qa_20261217_results.json")
REPORT_MD_PATH = os.path.join(REPO_ROOT, "OVERNIGHT_TEST_REPORT_2026-12-17.md")

QA_ACCOUNT = {
    "email": "overnight.qa.2026@aiarchitect.vn",
    "phone": "0912345678",
}

MODELS: list[dict[str, Any]] = [
    {
        "index": 1,
        "slug": "mau-1-nha-pho-3t-5x16",
        "projectTitle": "Mẫu 1 · Nhà phố Hiện đại 3 tầng (5×16m, hướng Tây) · Auto Lam & Bếp chữ L",
        "houseTypeId": "nha-pho",
        "landWidth": 5,
        "landLength": 16,
        "floors": 3,
        "bedrooms": 3,
        "style": "Kiến trúc Hiện Đại",
        "targetBudgetM": 2200,
        "purpose": "Ở gia đình kết hợp không gian xanh",
        "prompt": (
            "Thiết kế nhà phố 3 tầng hiện đại mặt tiền 5m sâu 16m, hướng Tây, "
            "3 phòng ngủ, có phòng khách, bếp ăn, ban công trồng cây xanh và sân thượng."
        ),
        "chatCommands": [
            "mặt tiền hướng Tây nắng gắt thêm lam gỗ ngoài trời chắn nắng giúp anh",
            "bố trí tủ bếp chữ L dài 3.6m màu gỗ sồi",
        ],
        "testRollback": True,
        "approveBbs": False,
    },
    {
        "index": 2,
        "slug": "mau-2-biet-thu-2t-mai-nhat-10x15",
        "projectTitle": "Mẫu 2 · Biệt thự 2 tầng Mái Nhật (10×15m) · Cổng CNC 4 cánh & Đảo bếp",
        "houseTypeId": "biet-thu",
        "landWidth": 10,
        "landLength": 15,
        "floors": 2,
        "bedrooms": 4,
        "style": "Mái Nhật Hiện Đại",
        "targetBudgetM": 4200,
        "purpose": "Biệt thự gia đình sân vườn",
        "prompt": (
            "Thiết kế biệt thự 2 tầng hiện đại 10x15m phong cách Mái Nhật, "
            "4 phòng ngủ, phòng khách thông thoáng, bếp có đảo bếp trung tâm và sân vườn xung quanh."
        ),
        "chatCommands": [
            "đổi mái sang mái Nhật ngói xanh than",
            "làm cổng sắt CNC 4 cánh rộng 4m có mái che và hàng rào xung quanh",
            "thiết kế tủ bếp chữ L có đảo bếp trung tâm",
        ],
        "testRollback": False,
        "approveBbs": True,
    },
    {
        "index": 3,
        "slug": "mau-3-nha-vuon-cap4-mai-thai-10x14",
        "projectTitle": "Mẫu 3 · Nhà vườn Cấp 4 Mái Thái (10×14m, 1 tầng) · Cổng gỗ nan & Sân vườn",
        "houseTypeId": "nha-vuon",
        "landWidth": 10,
        "landLength": 14,
        "floors": 1,
        "bedrooms": 3,
        "style": "Nhà Vườn Mái Thái",
        "targetBudgetM": 1650,
        "purpose": "Nghỉ dưỡng gia đình 1 tầng",
        "prompt": (
            "Thiết kế nhà vườn cấp 4 1 tầng diện tích 10x14m mái Thái thoáng mát, "
            "3 phòng ngủ, phòng khách bếp mở và sân vườn cây xanh."
        ),
        "chatCommands": [
            "đổi sang mái Thái ngói đỏ truyền thống",
            "làm cổng khung thép ốp gỗ 2 cánh và hàng rào 3 mặt",
        ],
        "testRollback": False,
        "approveBbs": False,
    },
    {
        "index": 4,
        "slug": "mau-4-shophouse-4t-5x18",
        "projectTitle": "Mẫu 4 · Shophouse Thương mại 4 tầng (5×18m) · Lam nhôm & Bếp chữ U",
        "houseTypeId": "shophouse",
        "landWidth": 5,
        "landLength": 18,
        "floors": 4,
        "bedrooms": 3,
        "style": "Shophouse Hiện Đại",
        "targetBudgetM": 3400,
        "purpose": "Kinh doanh tầng trệt và ở các tầng trên",
        "prompt": (
            "Thiết kế shophouse 4 tầng mặt tiền 5m sâu 18m, tầng trệt kinh doanh kính rộng, "
            "3 tầng trên để ở gồm 3 phòng ngủ và sân thượng."
        ),
        "chatCommands": [
            "thêm lam nhôm xám chống nắng mặt tiền tầng trên",
            "bố trí bếp chữ U gọn gàng",
        ],
        "testRollback": False,
        "approveBbs": False,
    },
    {
        "index": 5,
        "slug": "mau-5-biet-thu-mansard-3t-9x16",
        "projectTitle": "Mẫu 5 · Biệt thự Tân cổ điển Mái Mansard 3 tầng (9×16m) · Cổng nhôm đúc & Đảo bếp",
        "houseTypeId": "biet-thu",
        "landWidth": 9,
        "landLength": 16,
        "floors": 3,
        "bedrooms": 4,
        "style": "Tân Cổ Điển Mái Mansard",
        "targetBudgetM": 5200,
        "purpose": "Biệt thự gia đình cao cấp",
        "prompt": (
            "Thiết kế biệt thự tân cổ điển 3 tầng 9x16m mái Mansard sang trọng, "
            "4 phòng ngủ, phòng thờ, bếp ăn có đảo bếp và sân vườn."
        ),
        "chatCommands": [
            "đổi sang mái Mansard kiểu Pháp",
            "làm cổng nhôm đúc 2 cánh sang trọng có mái che",
            "làm tủ bếp chữ L có đảo bếp đá trắng",
        ],
        "testRollback": False,
        "approveBbs": False,
    },
]


def log(msg: str) -> None:
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    print(f"[{ts}] {msg}", flush=True)


class ApiClient:
    def __init__(self, base_url: str) -> None:
        self.base_url = base_url.rstrip("/")
        self.token: str = ""
        self.cookie_jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.cookie_jar))

    def _headers(self, extra: dict[str, str] | None = None) -> dict[str, str]:
        hdrs = {
            "Accept": "application/json",
        }
        if self.token:
            hdrs["Authorization"] = f"Bearer {self.token}"
            hdrs["Cookie"] = f"aa_auth_token={self.token}"
        if extra:
            hdrs.update(extra)
        return hdrs

    def request_json(
        self,
        method: str,
        path: str,
        payload: dict[str, Any] | None = None,
        timeout: int = 120,
    ) -> tuple[int, dict[str, Any]]:
        url = path if path.startswith("http") else f"{self.base_url}{path}"
        data: bytes | None = None
        extra_hdrs: dict[str, str] = {}
        if payload is not None:
            data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            extra_hdrs["Content-Type"] = "application/json; charset=utf-8"
        req = urllib.request.Request(url, data=data, method=method.upper(), headers=self._headers(extra_hdrs))
        try:
            with self.opener.open(req, timeout=timeout) as resp:
                raw = resp.read().decode("utf-8", errors="replace")
                parsed = json.loads(raw) if raw.strip() else {}
                return resp.status, parsed if isinstance(parsed, dict) else {"data": parsed}
        except urllib.error.HTTPError as err:
            raw = err.read().decode("utf-8", errors="replace")
            try:
                parsed = json.loads(raw) if raw.strip() else {}
            except Exception:
                parsed = {"ok": False, "error": raw[:500]}
            return err.code, parsed if isinstance(parsed, dict) else {"ok": False, "data": parsed}

    def fetch_bytes_status(self, path: str, timeout: int = 90) -> tuple[int, int, str]:
        url = path if path.startswith("http") else f"{self.base_url}{path}"
        req = urllib.request.Request(url, method="GET", headers=self._headers({"Accept": "*/*"}))
        try:
            with self.opener.open(req, timeout=timeout) as resp:
                size = 0
                while True:
                    chunk = resp.read(65536)
                    if not chunk:
                        break
                    size += len(chunk)
                ctype = resp.headers.get("Content-Type", "")
                return resp.status, size, ctype
        except urllib.error.HTTPError as err:
            return err.code, 0, err.headers.get("Content-Type", "") if err.headers else ""
        except Exception:
            return 0, 0, ""


def authenticate_qa_account(client: ApiClient) -> dict[str, Any]:
    email = QA_ACCOUNT["email"]
    phone = QA_ACCOUNT["phone"]
    log(f"Đang đăng ký tài khoản QA mới qua OTP API: {email} / {phone}")
    st, req_res = client.request_json(
        "POST",
        "/api/auth/otp/request",
        {"mode": "register", "email": email, "phone": phone},
        timeout=30,
    )
    if st == 409 or req_res.get("code") == "ACCOUNT_EXISTS":
        log("Tài khoản đã tồn tại, chuyển sang đăng nhập OTP...")
        st, req_res = client.request_json(
            "POST",
            "/api/auth/otp/request",
            {"mode": "login", "identifier": email},
            timeout=30,
        )
    if st != 200 or not req_res.get("ok"):
        raise RuntimeError(f"OTP request thất bại (HTTP {st}): {req_res}")
    if not req_res.get("demoMode") or not req_res.get("demoOtpCode"):
        raise RuntimeError(f"Server không ở Demo OTP mode (demoMode={req_res.get('demoMode')}). Dừng để kiểm tra lại.")

    code = str(req_res["demoOtpCode"])
    challenge_id = str(req_res["challengeId"])
    st_v, ver_res = client.request_json(
        "POST",
        "/api/auth/otp/verify",
        {"challengeId": challenge_id, "code": code},
        timeout=30,
    )
    if st_v != 200 or not ver_res.get("ok") or not ver_res.get("token"):
        raise RuntimeError(f"OTP verify thất bại (HTTP {st_v}): {ver_res}")

    client.token = str(ver_res["token"])
    st_me, me_res = client.request_json("GET", "/api/billing/me", timeout=30)
    if st_me != 200 or not me_res.get("ok"):
        raise RuntimeError(f"Kiểm tra /api/billing/me thất bại (HTTP {st_me}): {me_res}")

    user = me_res.get("user") or ver_res.get("user") or {}
    if str(user.get("email") or "").lower() != email.lower():
        raise RuntimeError(f"Email sau đăng nhập không khớp: {user}")
    log(f"Đăng nhập thành công: {user.get('email')} · credits={user.get('credits')} · demoMode=True")
    return {
        "email": user.get("email"),
        "phone": user.get("phone") or phone,
        "credits": user.get("credits"),
        "signupBonusGranted": bool(user.get("signupBonusGranted")),
        "createdAt": user.get("createdAt"),
    }


def unlock_full_package(client: ApiClient, project_id: str) -> None:
    st, order_res = client.request_json(
        "POST",
        "/api/billing/orders",
        {"kind": "full_package", "projectId": project_id},
        timeout=30,
    )
    if st not in (200, 201) or not order_res.get("ok"):
        raise RuntimeError(f"Tạo đơn Full Package cho `{project_id}` lỗi (HTTP {st}): {order_res}")
    if order_res.get("alreadyActive"):
        return
    order_id = (order_res.get("order") or {}).get("orderId")
    if not order_id:
        raise RuntimeError(f"Không nhận được orderId cho `{project_id}`: {order_res}")
    st_c, conf_res = client.request_json(
        "POST",
        f"/api/billing/orders/{urllib.parse.quote(order_id)}/demo-confirm",
        {},
        timeout=30,
    )
    if st_c != 200 or not conf_res.get("ok"):
        raise RuntimeError(f"Xác nhận thanh toán demo cho `{order_id}` lỗi (HTTP {st_c}): {conf_res}")


def run_chat_preview_apply(client: ApiClient, cf_id: str, rev: str, message: str) -> dict[str, Any]:
    t0 = time.monotonic()
    st_p, prev = client.request_json(
        "POST",
        f"/api/cadfabric/v2/projects/{urllib.parse.quote(cf_id)}/chat-edit",
        {
            "rev": rev,
            "message": message,
            "stageId": 2,
            "executionMode": "preview",
        },
        timeout=120,
    )
    if st_p != 200 or prev.get("ok") is False:
        raise RuntimeError(f"Chat preview `{message}` lỗi (HTTP {st_p}): {prev}")

    tx_uid = str(prev.get("txUid") or prev.get("previewId") or prev.get("txId") or prev.get("tx_id") or "").strip()
    if tx_uid:
        st_a, app_res = client.request_json(
            "POST",
            f"/api/cadfabric/v2/projects/{urllib.parse.quote(cf_id)}/tx/apply",
            {
                "rev": rev,
                "txUid": tx_uid,
                "rebuildIfc": True,
                "rebuildDrawings": False,
            },
            timeout=150,
        )
        if st_a != 200 or not app_res.get("ok"):
            raise RuntimeError(f"tx/apply `{tx_uid}` cho `{message}` lỗi (HTTP {st_a}): {app_res}")
        final_res = app_res
        mode_used = "preview->tx/apply"
    else:
        st_a, app_res = client.request_json(
            "POST",
            f"/api/cadfabric/v2/projects/{urllib.parse.quote(cf_id)}/chat-edit",
            {
                "rev": rev,
                "message": message,
                "stageId": 2,
                "executionMode": "apply",
            },
            timeout=150,
        )
        if st_a != 200 or not app_res.get("ok"):
            raise RuntimeError(f"chat-edit apply cho `{message}` lỗi (HTTP {st_a}): {app_res}")
        final_res = app_res
        tx_uid = str(app_res.get("txUid") or tx_uid or "")
        mode_used = "apply"

    tools = []
    for cand in (
        prev.get("tool"),
        prev.get("matchedTool"),
        final_res.get("tool"),
        prev.get("appliedOps"),
        final_res.get("appliedOps"),
    ):
        if isinstance(cand, str) and cand:
            tools.append(cand)
        elif isinstance(cand, list):
            for op in cand:
                if isinstance(op, dict) and (op.get("tool") or op.get("op")):
                    tools.append(str(op.get("tool") or op.get("op")))

    return {
        "message": message,
        "mode": mode_used,
        "txUid": tx_uid,
        "tools": list(dict.fromkeys(tools)),
        "diffSummary": final_res.get("diffSummary") or prev.get("diffSummary") or [],
        "replyVi": str(final_res.get("replyVi") or prev.get("replyVi") or "")[:300],
        "durationSec": round(time.monotonic() - t0, 2),
    }


def poll_job(client: ApiClient, job_id: str, label: str, max_wait_s: int = 5400, poll_s: int = 15) -> dict[str, Any]:
    deadline = time.monotonic() + max_wait_s
    last_marker = ""
    while time.monotonic() < deadline:
        st, job = client.request_json("GET", f"/api/cadfabric/v2/jobs/{urllib.parse.quote(job_id)}", timeout=60)
        if st == 200 and job.get("ok"):
            status = str(job.get("status") or "")
            step = str(job.get("step") or "")
            pct = job.get("percent", 0)
            msg = str(job.get("message") or "")
            marker = f"{status}|{step}|{pct}"
            if marker != last_marker:
                log(f"  [{label}] {status} · {pct}% · {step} — {msg[:120]}")
                last_marker = marker
            if status == "done":
                return job
            if status == "error":
                raise RuntimeError(f"Job `{job_id}` ({label}) lỗi: {job.get('error') or msg}")
        else:
            log(f"  [{label}] Poll HTTP {st}: {str(job)[:150]}")
        time.sleep(poll_s)
    raise TimeoutError(f"Job `{job_id}` ({label}) quá thời gian chờ {max_wait_s}s.")


def verify_artifacts(client: ApiClient, cf_id: str, bundle: dict[str, Any] | None) -> dict[str, Any]:
    urls_to_check: list[dict[str, Any]] = []
    docs = (bundle or {}).get("docs") or []
    for doc in docs:
        doc_id = doc.get("id") or doc.get("title") or "doc"
        if doc.get("url"):
            urls_to_check.append({"label": f"{doc_id}:main", "url": doc["url"], "format": doc.get("format")})
        for dl in doc.get("downloads") or []:
            if dl.get("url"):
                urls_to_check.append({
                    "label": f"{doc_id}:{dl.get('format') or dl.get('label')}",
                    "url": dl["url"],
                    "format": dl.get("format") or dl.get("label"),
                })

    assets = (bundle or {}).get("assets") or {}
    if assets.get("glbUrl"):
        urls_to_check.append({"label": "3d:GLB", "url": assets["glbUrl"], "format": "GLB"})
    if assets.get("heroExterior"):
        urls_to_check.append({"label": "render:heroExterior", "url": assets["heroExterior"], "format": "PNG"})
    urls_to_check.append({
        "label": "handover:package.zip",
        "url": f"/api/cadfabric/v2/projects/{urllib.parse.quote(cf_id)}/package.zip",
        "format": "ZIP",
    })

    seen = set()
    checked: list[dict[str, Any]] = []
    failed: list[dict[str, Any]] = []
    for item in urls_to_check:
        u = str(item["url"])
        if u in seen:
            continue
        seen.add(u)
        st, size, ctype = client.fetch_bytes_status(u, timeout=120)
        ok = st == 200 and size > 0
        rec = {"label": item["label"], "format": item["format"], "status": st, "bytes": size, "contentType": ctype, "ok": ok}
        checked.append(rec)
        if not ok:
            failed.append(rec)
    return {
        "totalChecked": len(checked),
        "okCount": len(checked) - len(failed),
        "failedCount": len(failed),
        "failed": failed,
        "items": checked,
    }


def write_reports(report_data: dict[str, Any]) -> None:
    os.makedirs(DATA_DIR, exist_ok=True)
    tmp_json = f"{RESULTS_JSON_PATH}.tmp"
    with open(tmp_json, "w", encoding="utf-8") as f:
        json.dump(report_data, f, ensure_ascii=False, indent=2)
    os.replace(tmp_json, RESULTS_JSON_PATH)

    acct = report_data.get("account") or {}
    models = report_data.get("models") or []
    completed = sum(1 for m in models if m.get("status") == "ok")
    failed = sum(1 for m in models if m.get("status") == "error")
    running = sum(1 for m in models if m.get("status") == "running")

    lines = [
        "# BÁO CÁO CHẠY THỬ QUA ĐÊM 5 MẪU NHÀ — AI ARCHITECT",
        "",
        f"- **Cập nhật lúc:** {report_data.get('updatedAt')}",
        f"- **Bắt đầu lúc:** {report_data.get('startedAt')}",
        f"- **Trạng thái chung:** `{report_data.get('overallStatus')}` ({completed}/5 hoàn tất · {running} đang chạy · {failed} lỗi)",
        "",
        "## 1. Tài khoản dùng để kiểm tra sáng mai",
        f"- **URL ứng dụng:** http://localhost:3000",
        f"- **Email:** `{acct.get('email', QA_ACCOUNT['email'])}`",
        f"- **Số điện thoại:** `{acct.get('phone', QA_ACCOUNT['phone'])}`",
        f"- **Chế độ đăng nhập:** OTP Demo mode (nhấn *Đã có tài khoản* -> nhập email/SĐT -> mã OTP 6 số hiển thị trực tiếp trên khung xác thực để đăng nhập)",
        f"- **Credits còn lại sau khi chạy:** `{acct.get('finalCredits', acct.get('credits'))}`",
        "",
        "## 2. Bảng tổng hợp 5 mẫu kiểm thử",
        "",
        "| # | Tên mẫu | Mã dự án / CF | Trạng thái | Thời gian | Dự toán BOQ | MEP (Trang / Clash) | Kết cấu S100–S110 & BBS | Render Sovereign | Role 7 QA | Kiểm tra tải file |",
        "|---|---|---|---|---|---|---|---|---|---|---|",
    ]

    for m in models:
        boq_lbl = m.get("estimatedBudgetLabel") or "—"
        mep_str = f"{m.get('mepPages', '—')} trang · Clash {m.get('clashRemaining', '—')}"
        bbs_str = f"{m.get('structPages', '—')} trang · {m.get('bbsStatus', '—')}"
        sov_str = f"{m.get('sovereignRendersCount', 0)} ảnh ({m.get('sovereignDurationSec', '—')}s)"
        qa_str = m.get("role7Verdict") or "—"
        art_str = f"{m.get('artifactOkCount', 0)}/{m.get('artifactTotalChecked', 0)} OK"
        codes = f"`{m.get('projectCode') or '—'}` / `{m.get('cadfabricProjectId') or '—'}`"
        dur_str = f"{m.get('totalDurationSec', '—')}s"
        lines.append(
            f"| {m.get('index')} | {m.get('projectTitle')} | {codes} | `{m.get('status')}` | {dur_str} | {boq_lbl} | {mep_str} | {bbs_str} | {sov_str} | {qa_str} | {art_str} |"
        )

    lines.append("")
    lines.append("## 3. Chi tiết từng mẫu & log kiểm chứng")
    for m in models:
        lines.append("")
        lines.append(f"### Mẫu {m.get('index')}: {m.get('projectTitle')}")
        lines.append(f"- **Trạng thái:** `{m.get('status')}` · **Project Code:** `{m.get('projectCode')}` · **CadFabric ID:** `{m.get('cadfabricProjectId')}`")
        if m.get("error"):
            lines.append(f"- **Lỗi ghi nhận:** `{m.get('error')}`")
        if m.get("chatResults"):
            lines.append("- **AI Chat Parametric Kits (Preview -> Apply):**")
            for cr in m["chatResults"]:
                lines.append(f"  - \"{cr.get('message')}\" -> `{cr.get('mode')}` · tools=`{cr.get('tools')}` · {cr.get('durationSec')}s · diff={cr.get('diffSummary')}")
        if m.get("rollbackResult"):
            rb = m["rollbackResult"]
            lines.append(f"- **Kiểm tra Rollback 1 chạm:** `ok={rb.get('ok')}` · rollback tới `{rb.get('rolledBackTo')}` · re-apply=`{rb.get('reappliedOk')}`")
        if m.get("bbsGuardResult"):
            bg = m["bbsGuardResult"]
            lines.append(f"- **Ranh giới an toàn BBS (`Null != 0`):** Chặn AI tự duyệt=`{bg.get('aiSelfApproveBlocked')}` (HTTP {bg.get('aiSelfApproveHttp')}) · Duyệt kỹ sư=`{bg.get('humanApproved')}`")
        if m.get("artifactsFailed"):
            lines.append(f"- **Tệp tải bị lỗi ({len(m['artifactsFailed'])}):** `{m['artifactsFailed']}`")

    tmp_md = f"{REPORT_MD_PATH}.tmp"
    with open(tmp_md, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    os.replace(tmp_md, REPORT_MD_PATH)


def extract_metrics_from_bundle(bundle: dict[str, Any] | None) -> dict[str, Any]:
    docs = (bundle or {}).get("docs") or []
    mep_pages = None
    struct_pages = None
    for d in docs:
        did = str(d.get("id") or "")
        if did == "doc-mep":
            mep_pages = d.get("pageCount") or d.get("pages")
        elif did == "doc-structure":
            struct_pages = d.get("pageCount") or d.get("pages")
    budget = (bundle or {}).get("budget") or {}
    boq_m = float(budget.get("detailedBoqM") or 0)
    boq_lbl = f"{(boq_m / 1000):.2f}".replace(".", ",") + " tỷ đ" if boq_m > 0 else None
    renders = ((bundle or {}).get("assets") or {}).get("renders") or []
    bbs = (bundle or {}).get("structuralBbsStatus") or {}
    qa = (bundle or {}).get("constructionReadiness") or (bundle or {}).get("handoverAudit") or {}
    return {
        "estimatedBudgetLabel": boq_lbl,
        "mepPages": mep_pages,
        "structPages": struct_pages,
        "bbsStatus": bbs.get("status") or ("APPROVED" if bbs.get("approved") else "PENDING_ENGINEER_BBS (Null!=0)"),
        "sovereignRendersCount": len(renders) if isinstance(renders, list) else 0,
        "qaFromBundle": qa,
    }


def run_one_model(client: ApiClient, model_cfg: dict[str, Any], rec: dict[str, Any], report_data: dict[str, Any]) -> None:
    t_start = time.monotonic()
    idx = model_cfg["index"]
    log(f"================ BẮT ĐẦU MẪU {idx}: {model_cfg['projectTitle']} ================")
    rec["status"] = "running"
    rec["startedAt"] = datetime.now(timezone.utc).isoformat()
    write_reports(report_data)

    # 1. Create Workspace Project
    st_p, proj_res = client.request_json(
        "POST",
        "/api/projects",
        {
            "projectTitle": model_cfg["projectTitle"],
            "houseTypeId": model_cfg["houseTypeId"],
            "landWidth": model_cfg["landWidth"],
            "landLength": model_cfg["landLength"],
            "floors": model_cfg["floors"],
            "bedrooms": model_cfg["bedrooms"],
            "style": model_cfg["style"],
            "targetBudgetM": model_cfg["targetBudgetM"],
            "purpose": model_cfg["purpose"],
        },
        timeout=30,
    )
    if st_p not in (200, 201) or not proj_res.get("ok"):
        raise RuntimeError(f"POST /api/projects thất bại (HTTP {st_p}): {proj_res}")
    project_code = str((proj_res.get("project") or {}).get("projectCode") or "").strip()
    if not project_code:
        raise RuntimeError(f"Thiếu projectCode sau khi tạo dự án: {proj_res}")
    rec["projectCode"] = project_code
    log(f"[Mẫu {idx}] Đã tạo Workspace projectCode={project_code}")

    # 2. Unlock Full Package for Workspace projectCode
    unlock_full_package(client, project_code)
    log(f"[Mẫu {idx}] Đã kích hoạt Full Package (demo) cho {project_code}")

    # 3. Build initial 2D + 3D OpenBIM (with autoSovereign=False so we run Parametric Kits BEFORE Sovereign)
    requirements = {
        "houseTypeId": model_cfg["houseTypeId"],
        "landWidth": model_cfg["landWidth"],
        "landLength": model_cfg["landLength"],
        "floors": model_cfg["floors"],
        "bedrooms": model_cfg["bedrooms"],
        "style": model_cfg["style"],
        "targetBudgetM": model_cfg["targetBudgetM"],
        "purpose": model_cfg["purpose"],
    }
    st_3d, res_3d = client.request_json(
        "POST",
        "/api/ai/architect/exterior-3d",
        {
            "projectCode": project_code,
            "projectTitle": model_cfg["projectTitle"],
            "houseTypeId": model_cfg["houseTypeId"],
            "requirements": requirements,
            "prompt": model_cfg["prompt"],
            "autoSovereign": False,
            "useAi": True,
        },
        timeout=300,
    )
    if st_3d != 200 or not res_3d.get("ok"):
        raise RuntimeError(f"POST /api/ai/architect/exterior-3d thất bại (HTTP {st_3d}): {res_3d}")
    cf_id = str(res_3d.get("projectId") or "").strip()
    rev = str(res_3d.get("rev") or "rev1").strip()
    if not cf_id:
        raise RuntimeError(f"Thiếu cadfabricProjectId sau exterior-3d: {res_3d}")
    rec["cadfabricProjectId"] = cf_id
    rec["rev"] = rev
    if cf_id != project_code:
        unlock_full_package(client, cf_id)
    log(f"[Mẫu {idx}] Dựng 2D/3D OpenBIM xong: cfId={cf_id}, rev={rev}")
    write_reports(report_data)

    # 4. Run AI Chat Natural-Language Parametric Kits (Preview -> Apply)
    chat_results: list[dict[str, Any]] = []
    for cmd in model_cfg["chatCommands"]:
        log(f"[Mẫu {idx}] AI Chat Preview->Apply: '{cmd}'")
        cr = run_chat_preview_apply(client, cf_id, rev, cmd)
        chat_results.append(cr)
        log(f"[Mẫu {idx}] -> {cr['mode']} OK ({cr['durationSec']}s), tools={cr['tools']}")
    rec["chatResults"] = chat_results

    # 5. Rollback verification (Model 1)
    if model_cfg.get("testRollback"):
        st_h, hist = client.request_json(
            "GET",
            f"/api/cadfabric/v2/projects/{urllib.parse.quote(cf_id)}/history?rev={urllib.parse.quote(rev)}&limit=20",
            timeout=60,
        )
        txs = (hist.get("transactions") or []) if st_h == 200 else []
        applied_txs = [t for t in txs if t.get("status") == "applied" and t.get("txUid")]
        if len(applied_txs) < 2:
            raise RuntimeError(f"Không đủ lịch sử giao dịch để test rollback (found={len(applied_txs)}): {hist}")
        # Roll back to the transaction before the last applied chat command
        target_tx = applied_txs[1] if applied_txs[0].get("txUid") == hist.get("currentTxUid") else applied_txs[-2]
        target_uid = str(target_tx["txUid"])
        st_rb, rb_res = client.request_json(
            "POST",
            f"/api/cadfabric/v2/projects/{urllib.parse.quote(cf_id)}/history/rollback",
            {"rev": rev, "txUid": target_uid, "rebuildIfc": True},
            timeout=120,
        )
        if st_rb != 200 or not rb_res.get("ok"):
            raise RuntimeError(f"Rollback về `{target_uid}` thất bại (HTTP {st_rb}): {rb_res}")
        # Re-apply the last chat command so final deliverable preserves all enhancements
        re_cmd = model_cfg["chatCommands"][-1]
        re_cr = run_chat_preview_apply(client, cf_id, rev, re_cmd)
        rec["rollbackResult"] = {
            "ok": True,
            "rolledBackTo": target_uid,
            "reappliedOk": True,
            "reappliedTxUid": re_cr.get("txUid"),
        }
        log(f"[Mẫu {idx}] Rollback 1 chạm & Re-apply OK (rolledBackTo={target_uid})")

    # 6. MEP Clash Check & Auto-Resolve + Structural TCVN Sync & Handoff
    st_cc, cc_res = client.request_json(
        "POST",
        f"/api/cadfabric/v2/projects/{urllib.parse.quote(cf_id)}/mep/clash-check",
        {"rev": rev, "force": True},
        timeout=90,
    )
    if st_cc != 200:
        raise RuntimeError(f"mep/clash-check thất bại (HTTP {st_cc}): {cc_res}")
    st_cr, cr_res = client.request_json(
        "POST",
        f"/api/cadfabric/v2/projects/{urllib.parse.quote(cf_id)}/mep/clash-resolve",
        {"rev": rev},
        timeout=120,
    )
    if st_cr != 200:
        raise RuntimeError(f"mep/clash-resolve thất bại (HTTP {st_cr}): {cr_res}")
    rec["clashRemaining"] = cr_res.get("remaining_clashes") or cr_res.get("remainingClashes") or 0

    st_str, str_res = client.request_json(
        "PATCH",
        f"/api/cadfabric/v2/projects/{urllib.parse.quote(cf_id)}/structure",
        {"rev": rev},
        timeout=90,
    )
    if st_str != 200:
        raise RuntimeError(f"PATCH /structure thất bại (HTTP {st_str}): {str_res}")

    st_ho, ho_res = client.request_json(
        "POST",
        f"/api/cadfabric/v2/projects/{urllib.parse.quote(cf_id)}/structure/handoff",
        {"rev": rev},
        timeout=90,
    )
    if st_ho != 200 or not ho_res.get("csvUrl"):
        raise RuntimeError(f"structure/handoff thất bại (HTTP {st_ho}): {ho_res}")

    if model_cfg.get("approveBbs"):
        # Verify Null != 0 anti-AI-self-approval guard FIRST
        st_ai, ai_res = client.request_json(
            "POST",
            f"/api/cadfabric/v2/projects/{urllib.parse.quote(cf_id)}/structure/approve-bbs",
            {
                "rev": rev,
                "approverName": "AI",
                "approvalId": "AI-AUTO-001",
                "confirmDraftBars": True,
            },
            timeout=60,
        )
        if st_ai != 400:
            raise RuntimeError(f"Cảnh báo bảo mật: AI self-approval không bị chặn HTTP 400 (HTTP {st_ai}): {ai_res}")
        st_hum, hum_res = client.request_json(
            "POST",
            f"/api/cadfabric/v2/projects/{urllib.parse.quote(cf_id)}/structure/approve-bbs",
            {
                "rev": rev,
                "approverName": "KS. Nguyễn Minh Đức (QA Demo)",
                "approvalId": "CCHN-XD-2026-8899",
                "approvedDate": "2026-12-17",
                "confirmDraftBars": True,
            },
            timeout=90,
        )
        if st_hum != 200 or hum_res.get("ok") is False:
            raise RuntimeError(f"Ký duyệt BBS mẫu thất bại (HTTP {st_hum}): {hum_res}")
        rec["bbsGuardResult"] = {
            "aiSelfApproveBlocked": True,
            "aiSelfApproveHttp": st_ai,
            "humanApproved": True,
        }
        log(f"[Mẫu {idx}] BBS Guard (chặn AI HTTP 400) + Ký duyệt kỹ sư demo OK")
    else:
        rec["bbsGuardResult"] = {
            "aiSelfApproveBlocked": None,
            "aiSelfApproveHttp": None,
            "humanApproved": False,
        }

    # 7. Full Technical Sync (Arch PDF/DXF, MEP 32p PDF/DXF, Struct S100-S110 PDF, IFC4, BOQ)
    log(f"[Mẫu {idx}] Đang chạy sync toàn bộ hồ sơ kỹ thuật & BOQ...")
    st_sync, sync_res = client.request_json(
        "POST",
        f"/api/cadfabric/v2/projects/{urllib.parse.quote(cf_id)}/sync",
        {
            "rev": rev,
            "uiPayload": {
                "projectCode": project_code,
                "projectTitle": model_cfg["projectTitle"],
                "houseTypeId": model_cfg["houseTypeId"],
                "requirements": requirements,
            },
        },
        timeout=240,
    )
    if st_sync != 200 or sync_res.get("ok") is False:
        raise RuntimeError(f"POST /sync thất bại (HTTP {st_sync}): {sync_res}")
    write_reports(report_data)

    # 8. Full Sovereign Cycles RTX 3060 OPTIX Photorealistic Gauntlet
    log(f"[Mẫu {idx}] Khởi chạy Sovereign Cycles OPTIX Gauntlet (16 spp)...")
    t_sov = time.monotonic()
    st_g, g_res = client.request_json(
        "POST",
        f"/api/cadfabric/v2/projects/{urllib.parse.quote(cf_id)}/gauntlet/run",
        {
            "rev": rev,
            "mode": "sovereign",
            "imageProvider": "agy_cli",
            "samples": 16,
            "forceRegenRefs": False,
        },
        timeout=60,
    )
    if st_g not in (200, 202) or not g_res.get("ok") or not g_res.get("jobId"):
        raise RuntimeError(f"POST /gauntlet/run thất bại (HTTP {st_g}): {g_res}")
    job_id = str(g_res["jobId"])
    rec["sovereignJobId"] = job_id
    write_reports(report_data)
    poll_job(client, job_id, f"Mẫu {idx} Sovereign", max_wait_s=5400, poll_s=15)
    rec["sovereignDurationSec"] = round(time.monotonic() - t_sov, 1)
    log(f"[Mẫu {idx}] Sovereign Cycles hoàn tất trong {rec['sovereignDurationSec']}s")

    # 9. Role 7 Construction Sign-Off Autofix & Audit
    st_af, af_res = client.request_json(
        "POST",
        f"/api/cadfabric/v2/projects/{urllib.parse.quote(cf_id)}/handover/autofix",
        {"rev": rev, "rebuildZip": True},
        timeout=300,
    )
    if st_af != 200 or not af_res.get("ok"):
        raise RuntimeError(f"handover/autofix thất bại (HTTP {st_af}): {af_res}")

    st_au, au_res = client.request_json(
        "POST",
        f"/api/cadfabric/v2/projects/{urllib.parse.quote(cf_id)}/handover/audit",
        {"rev": rev},
        timeout=180,
    )
    if st_au != 200 or not au_res.get("ok"):
        raise RuntimeError(f"handover/audit thất bại (HTTP {st_au}): {au_res}")

    bundle = au_res.get("bundle") or af_res.get("bundle") or {}
    audit = au_res.get("audit") or {}
    metrics = extract_metrics_from_bundle(bundle)
    rec.update({k: v for k, v in metrics.items() if k != "qaFromBundle"})
    verdict = audit.get("verdict") or audit.get("overall_status") or ("PASS" if audit.get("ready_for_signoff") else "REVIEW")
    score = audit.get("score_pct") or audit.get("score")
    rec["role7Verdict"] = f"{verdict} ({score}%)" if score is not None else str(verdict)
    rec["mepPdfAudit"] = audit.get("mep_pdf_audit")
    rec["structPdfAudit"] = audit.get("struct_pdf_audit")

    # 10. Verify every Stage 10 Downloadable Artifact URL
    art_check = verify_artifacts(client, cf_id, bundle)
    rec["artifactTotalChecked"] = art_check["totalChecked"]
    rec["artifactOkCount"] = art_check["okCount"]
    rec["artifactsFailed"] = art_check["failed"]
    if art_check["failedCount"] > 0:
        raise RuntimeError(f"Có {art_check['failedCount']} artifact tải lỗi/rỗng: {art_check['failed']}")

    # 11. Persist UI-compatible workspace snapshot at Stage 10
    hero_url = ((bundle.get("assets") or {}).get("heroExterior")) or ""
    now_iso = datetime.now(timezone.utc).isoformat()
    hhmm_now = datetime.now().strftime("%H:%M")
    msg_summary = [
        {
            "id": f"msg_u_init_{project_code}",
            "role": "user",
            "text": model_cfg["prompt"],
            "templateName": model_cfg["projectTitle"],
            "attachments": [],
            "timeLabel": hhmm_now,
            "createdAt": rec.get("startedAt") or now_iso,
        },
        {
            "id": f"msg_a_3d_{project_code}",
            "role": "assistant",
            "badge": "OpenBIM 2D/3D",
            "text": f"Đã khởi tạo mô hình 2D/3D OpenBIM (`{cf_id}` · `{rev}` · {model_cfg['landWidth']}×{model_cfg['landLength']}m · {model_cfg['floors']} tầng).",
            "attachments": [],
            "timeLabel": hhmm_now,
            "createdAt": rec.get("startedAt") or now_iso,
            "resolved": True,
        },
    ]
    for k_idx, cr in enumerate(chat_results, 1):
        msg_summary.append({
            "id": f"msg_u_chat_{project_code}_{k_idx}",
            "role": "user",
            "text": cr["message"],
            "attachments": [],
            "timeLabel": hhmm_now,
            "createdAt": now_iso,
        })
        diffs_txt = "\n".join(f"• {d}" for d in (cr.get("diffSummary") or [])) or (cr.get("replyVi") or "Đã áp dụng thay đổi.")
        msg_summary.append({
            "id": f"msg_a_chat_{project_code}_{k_idx}",
            "role": "assistant",
            "badge": "AI Parametric Kit",
            "text": f"Đã thực thi `{cr.get('mode')}` ({cr.get('durationSec')}s):\n{diffs_txt}",
            "attachments": [],
            "timeLabel": hhmm_now,
            "createdAt": now_iso,
            "resolved": True,
        })
    if rec.get("rollbackResult"):
        msg_summary.append({
            "id": f"msg_u_rb_{project_code}",
            "role": "user",
            "text": "Quay về trước lượt AI gần nhất (Kiểm tra Rollback 1 chạm)",
            "attachments": [],
            "timeLabel": hhmm_now,
            "createdAt": now_iso,
        })
        msg_summary.append({
            "id": f"msg_a_rb_{project_code}",
            "role": "assistant",
            "badge": "Rollback 1 chạm",
            "text": f"Đã khôi phục về `{rec['rollbackResult'].get('rolledBackTo')}` và áp dụng lại lệnh cuối thành công.",
            "attachments": [],
            "timeLabel": hhmm_now,
            "createdAt": now_iso,
            "resolved": True,
        })
    msg_summary.append({
        "id": f"msg_a_done_{project_code}",
        "role": "assistant",
        "badge": f"Hoàn tất GĐ 10 · {rec['role7Verdict']}",
        "text": (
            f"Đã hoàn tất chạy kiểm thử QA toàn vòng đời Mẫu {idx} "
            f"(MEP Clash: {rec.get('clashRemaining', 0)}, BBS: {rec.get('bbsStatus')}, Role 7 QA: {rec['role7Verdict']})."
        ),
        "attachments": [],
        "timeLabel": hhmm_now,
        "createdAt": now_iso,
        "resolved": True,
    })
    snapshot = {
        "viewMode": "workspace",
        "projectCode": project_code,
        "projectTitle": model_cfg["projectTitle"],
        "houseTypeId": model_cfg["houseTypeId"],
        "currentStage": 10,
        "completedStages": [1, 2, 3, 4, 5, 6, 7, 8, 9, 10],
        "staleStages": [],
        "rightViewTab": "3d",
        "stage1Flow": {
            "specsConfirmed": True,
            "choiceMode": "template",
            "detectedHouseTypeLabel": model_cfg["projectTitle"],
            "hasRecognizedHouse": True,
            "collected": {
                "houseType": True,
                "dimensions": True,
                "floors": True,
                "bedrooms": True,
                "style": True,
                "budget": True,
            },
        },
        "requirements": requirements,
        "exterior": {
            "phase": "3d",
            "confirmed": True,
            "source": "cadfabric",
            "previewImageUrl": hero_url,
            "previewLabel": f"{model_cfg['projectTitle']} · {rev}",
            "customPrompt": model_cfg["prompt"],
            "angleId": "angle",
            "orbit360": False,
        },
        "cadfabricRef": {
            "active": True,
            "projectId": cf_id,
            "rev": rev,
            "preferGlb": True,
        },
        "messages": msg_summary,
    }
    st_save, save_res = client.request_json(
        "PUT",
        f"/api/projects/{urllib.parse.quote(project_code)}/state",
        {
            "meta": {
                "projectTitle": model_cfg["projectTitle"],
                "houseTypeId": model_cfg["houseTypeId"],
                "landWidth": model_cfg["landWidth"],
                "landLength": model_cfg["landLength"],
                "floors": model_cfg["floors"],
                "bedrooms": model_cfg["bedrooms"],
                "style": model_cfg["style"],
                "targetBudgetM": model_cfg["targetBudgetM"],
                "estimatedBudgetLabel": rec.get("estimatedBudgetLabel") or "",
                "previewImageUrl": hero_url,
                "currentStage": 10,
                "completedStages": [1, 2, 3, 4, 5, 6, 7, 8, 9, 10],
                "cadfabricProjectId": cf_id,
                "activeRev": rev,
            },
            "snapshot": snapshot,
        },
        timeout=30,
    )
    if st_save != 200 or not save_res.get("ok"):
        raise RuntimeError(f"Lưu workspace snapshot Stage 10 thất bại (HTTP {st_save}): {save_res}")

    rec["status"] = "ok"
    rec["completedAt"] = datetime.now(timezone.utc).isoformat()
    rec["totalDurationSec"] = round(time.monotonic() - t_start, 1)
    log(
        f"================ HOÀN TẤT MẪU {idx} ({rec['totalDurationSec']}s) · "
        f"BOQ={rec.get('estimatedBudgetLabel')} · Art={rec['artifactOkCount']}/{rec['artifactTotalChecked']} ================"
    )


def main() -> int:
    client = ApiClient(BASE_URL)
    report_data: dict[str, Any] = {
        "startedAt": datetime.now(timezone.utc).isoformat(),
        "updatedAt": datetime.now(timezone.utc).isoformat(),
        "overallStatus": "running",
        "baseUrl": BASE_URL,
        "account": {"email": QA_ACCOUNT["email"], "phone": QA_ACCOUNT["phone"]},
        "models": [
            {
                "index": m["index"],
                "slug": m["slug"],
                "projectTitle": m["projectTitle"],
                "status": "pending",
            }
            for m in MODELS
        ],
    }
    write_reports(report_data)

    acct_info = authenticate_qa_account(client)
    report_data["account"] = acct_info
    write_reports(report_data)

    for idx, model_cfg in enumerate(MODELS):
        rec = report_data["models"][idx]
        try:
            run_one_model(client, model_cfg, rec, report_data)
        except Exception as exc:
            rec["status"] = "error"
            rec["error"] = f"{type(exc).__name__}: {exc}"
            rec["traceback"] = traceback.format_exc()
            rec["completedAt"] = datetime.now(timezone.utc).isoformat()
            log(f"[MẪU {model_cfg['index']} LỖI] {rec['error']}")
        report_data["updatedAt"] = datetime.now(timezone.utc).isoformat()
        _, me_now = client.request_json("GET", "/api/billing/me", timeout=30)
        if isinstance(me_now, dict) and isinstance(me_now.get("user"), dict):
            report_data["account"]["finalCredits"] = me_now["user"].get("credits")
        write_reports(report_data)

    ok_count = sum(1 for m in report_data["models"] if m.get("status") == "ok")
    report_data["overallStatus"] = "completed_all_ok" if ok_count == len(MODELS) else f"completed_{ok_count}_of_{len(MODELS)}"
    report_data["completedAt"] = datetime.now(timezone.utc).isoformat()
    report_data["updatedAt"] = report_data["completedAt"]
    write_reports(report_data)
    log(f"HOÀN TẤT CHƯƠNG TRÌNH QA QUA ĐÊM: {report_data['overallStatus']}")
    return 0 if ok_count == len(MODELS) else 1


if __name__ == "__main__":
    sys.exit(main())
