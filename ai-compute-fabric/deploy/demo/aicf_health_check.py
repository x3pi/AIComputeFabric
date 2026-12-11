#!/usr/bin/env python3
"""Answer canary + disk check for a merged llama.cpp engine; reloads the model once when the answers go bad.

Why: on 2026-12-07 a full disk on the RPC (Windows) node left half-written tensor-cache files that ggml-rpc-server loaded
without a size check. The engine stayed "healthy" (/health ok) while answering garbage for days. /health cannot see that,
so this asks questions with a fixed answer at temperature 0 and checks the disks.

Run every few minutes (systemd timer). Writes a JSON summary (no secrets) for the status page.
Env: AICF_ENGINE_URL (http://127.0.0.1:18090), AICF_GATEWAY_URL (http://127.0.0.1:18080), AICF_ADMIN_TOKEN,
     AICF_HEALTH_FILE, AICF_HEALTH_STATE, AICF_WIN_SSH ("user@host" with key auth, optional), AICF_DISK_MIN_GB (20),
     AICF_RELOAD_MIN_INTERVAL_S (3600).
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
import urllib.request
from datetime import datetime
from zoneinfo import ZoneInfo

ENGINE = os.environ.get("AICF_ENGINE_URL", "http://127.0.0.1:18090")
GATEWAY = os.environ.get("AICF_GATEWAY_URL", "http://127.0.0.1:18080")
OUT = os.environ.get("AICF_HEALTH_FILE", "/srv/aicf/demo/health/health.json")
STATE = os.environ.get("AICF_HEALTH_STATE", "/srv/aicf/demo/health/state.json")
DISK_MIN_GB = float(os.environ.get("AICF_DISK_MIN_GB", "20"))
RELOAD_EVERY = float(os.environ.get("AICF_RELOAD_MIN_INTERVAL_S", "3600"))

OFF = {"chat_template_kwargs": {"enable_thinking": False, "reasoning_effort": "off"}, "reasoning_effort": "off"}


def post(url: str, body: dict, timeout: float = 120, headers: dict | None = None) -> dict:
    h = {"Content-Type": "application/json", **(headers or {})}
    with urllib.request.urlopen(urllib.request.Request(url, json.dumps(body).encode(), h), timeout=timeout) as r:
        return json.load(r)


def get(url: str, timeout: float = 10, headers: dict | None = None) -> dict:
    with urllib.request.urlopen(urllib.request.Request(url, headers=headers or {}), timeout=timeout) as r:
        return json.load(r)


def canary(ask=None) -> tuple[bool, list[str]]:
    """True when the model completes known facts and repeats itself at temperature 0."""
    ask = ask or (lambda p, b: post(ENGINE + p, b))
    problems = []
    try:
        raw = [ask("/completion", {"prompt": "The capital of France is", "n_predict": 8, "temperature": 0})["content"] for _ in range(2)]
        if "Paris" not in raw[0]:
            problems.append("France -> %r" % raw[0][:40])
        if raw[0] != raw[1]:
            problems.append("temp-0 answer changed between two runs")
        b = {"messages": [{"role": "user", "content": "2+2=? Chỉ ghi số."}], "max_tokens": 16, "temperature": 0, **OFF}
        two = ask("/v1/chat/completions", b)["choices"][0]["message"].get("content") or ""
        if "4" not in two:
            problems.append("2+2 -> %r" % two[:40])
    except Exception as e:  # engine down or loading: not a wrong answer, /health and the guard handle that
        return True, ["engine not reachable (%s): canary skipped" % type(e).__name__]
    return not problems, problems


def disk_free_gb(path: str = "/") -> float:
    return shutil.disk_usage(path).free / 1e9


def windows_free_gb(target: str) -> float | None:
    if not target:
        return None
    try:
        out = subprocess.run(["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=8", target,
                              "powershell -NoProfile -Command \"[math]::Round((Get-PSDrive C).Free/1GB,1)\""],
                             capture_output=True, text=True, timeout=40).stdout.strip()
        return float(out.replace(",", ".").splitlines()[-1])
    except (OSError, ValueError, IndexError, subprocess.TimeoutExpired):
        return None


def reload_model(token: str) -> str:
    hdr = {"Authorization": "Bearer " + token}
    topo = get(GATEWAY + "/api/cluster/topology", headers=hdr)
    keys = ("mode", "model", "primary_worker_id", "rpc_worker_ids", "tensor_split", "kv_type", "rpc_port")
    body = {k: topo[k] for k in keys if k in topo}
    post(GATEWAY + "/api/cluster/topology", body, timeout=600, headers=hdr)
    return body.get("model", "?")


def vn(ts: float, fmt: str = "%Y-%m-%d %H:%M:%S") -> str:
    """Vietnam time: server1's clock is UTC, the people reading the page are in Vietnam."""
    return datetime.fromtimestamp(ts, ZoneInfo("Asia/Ho_Chi_Minh")).strftime(fmt)


def load(path: str) -> dict:
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def save(path: str, data: dict) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def run(now: float | None = None, ask=None, reload=None, sleep=time.sleep, win_free=None, local_free=None) -> dict:
    now = now or time.time()
    st = load(STATE)
    ok, problems = canary(ask)
    first_problems = [] if ok else list(problems)
    action = ""
    seen_bad = not ok
    if not ok:
        sleep(30)  # one retry: a single odd answer under load is not worth a reload
        ok, problems = canary(ask)
    if not ok:
        if now - st.get("last_reload", 0) >= RELOAD_EVERY:
            try:
                token = os.environ.get("AICF_ADMIN_TOKEN") or os.environ.get("ADMIN_TOKEN", "")
                model = (reload or (lambda: reload_model(token)))()
                st["last_reload"] = now
                action = "reloaded %s" % model
                for _ in range(60):  # wait for the engine to answer again
                    sleep(5)
                    ok2, p2 = canary(ask)
                    if not any("not reachable" in p for p in p2):
                        ok, problems = ok2, p2
                        break
            except Exception as e:
                action = "reload failed: %s" % e
        else:
            action = "reload skipped: already reloaded at %s" % vn(st["last_reload"], "%H:%M")
    lf = (local_free or disk_free_gb)()
    wf = (win_free or (lambda: windows_free_gb(os.environ.get("AICF_WIN_SSH", ""))))()
    disks = {"server1": round(lf, 1), "windows": None if wf is None else round(wf, 1)}
    low = [k for k, v in disks.items() if v is not None and v < DISK_MIN_GB]
    status = "ok" if ok and not low else ("disk_low" if ok else "answers_bad")
    res = {"status": status, "answers_ok": ok, "problems": problems, "action": action, "disk_free_gb": disks,
           "disk_min_gb": DISK_MIN_GB, "disk_low": low, "checked_at": vn(now) + " (giờ VN)"}
    if seen_bad:  # remembered even when the reload fixed it
        st["last_bad"] = res["checked_at"] + ("" if ok else " (still bad)") + (" - " + "; ".join(first_problems) if first_problems else "")
    res["last_bad"] = st.get("last_bad", "")
    save(STATE, st)
    save(OUT, res)
    return res


if __name__ == "__main__":
    r = run()
    print(json.dumps(r, ensure_ascii=False))
    sys.exit(0 if r["status"] == "ok" else 1)
