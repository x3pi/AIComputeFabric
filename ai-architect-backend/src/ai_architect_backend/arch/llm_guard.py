"""LLM call guard: detect quota / rate-limit errors, retry with backoff, record events for Admin.

Provider CLIs (agy, claude, codex) print quota failures to stderr and may still exit 0 or print a
JSON-looking error object, which used to be mistaken for a real (empty) critic answer. Everything
here is provider-agnostic text matching on the combined CLI output.
"""

from __future__ import annotations

import json
import os
import re
import threading
import time
from typing import Any, Callable

# Specific markers only: a bare "429" or "quota" also appears in ordinary model answers.
_QUOTA_RE = re.compile(
    r"RESOURCE_EXHAUSTED"
    r"|\bHTTP[ /]?429\b"
    r"|\(code 429\)"
    r"|\bstatus(?:[ _]?code)?[\"'\s:=]+429\b"
    r"|Too Many Requests"
    r"|rate[ _-]?limit(?:ed| exceeded| reached)"
    r"|quota (?:exceeded|exhausted)"
    r"|check quota"
    r"|exceeded your current quota"
    r"|usage limit (?:reached|exceeded)"
    r"|insufficient_quota",
    re.IGNORECASE,
)

DEFAULT_RETRY_S = (30.0, 90.0)
_LOCK = threading.Lock()
_sleep: Callable[[float], None] = time.sleep  # replaced in tests


class LLMQuotaExhausted(RuntimeError):
    """The model provider refused the call for quota / rate-limit reasons, even after retries."""

    def __init__(self, role: str, model: str = "", detail: str = "") -> None:
        self.role = role
        self.model = model
        self.detail = detail
        super().__init__(
            f"Model LLM hết hạn mức (HTTP 429 / quota) ở bước {role}"
            + (f" — model {model}" if model else "")
            + ". Đã dừng để không chấm điểm giả; bấm 'Chạy tiếp' khi có lại hạn mức."
        )


def is_quota_error(text: Any) -> bool:
    return bool(text) and bool(_QUOTA_RE.search(str(text)))


def retry_delays() -> list[float]:
    raw = os.environ.get("AI_ARCHITECT_LLM_QUOTA_RETRY_S")
    if raw is None:
        return list(DEFAULT_RETRY_S)
    out: list[float] = []
    for part in raw.split(","):
        part = part.strip()
        if not part:
            continue
        try:
            out.append(max(0.0, float(part)))
        except ValueError:
            continue
    return out


def _events_path() -> str:
    from .. import admin_telemetry

    return admin_telemetry.resolve_llm_error_log()


def _excerpt(text: str) -> str:
    m = _QUOTA_RE.search(text or "")
    if not m:
        return (text or "")[-240:]
    a = max(0, m.start() - 80)
    return (text or "")[a : m.end() + 160].replace("\n", " ")


def record_llm_error(kind: str, *, role: str, provider: str = "", model: str = "", detail: str = "",
                     attempt: int = 0, will_retry: bool = False) -> None:
    """Append one event to the LLM error log read by the Admin dashboard (never raises)."""
    try:
        path = _events_path()
        os.makedirs(os.path.dirname(path), exist_ok=True)
        ev = {
            "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "kind": kind,
            "role": role,
            "provider": provider,
            "model": model,
            "attempt": attempt,
            "willRetry": will_retry,
            "detail": _excerpt(detail)[:400],
        }
        with _LOCK, open(path, "a", encoding="utf-8") as f:
            f.write(json.dumps(ev, ensure_ascii=False) + "\n")
    except Exception:
        pass


def call_with_quota_retry(
    fn: Callable[[], tuple[bool, str, float]],
    *,
    role: str,
    provider: str = "",
    model: str = "",
) -> tuple[bool, str, float, bool]:
    """Run fn(); on a quota error wait and retry. Returns (ok, output, total_seconds, quota_exhausted)."""
    delays = retry_delays()
    total = 0.0
    attempt = 0
    while True:
        ok, out, dt = fn()
        total = round(total + float(dt or 0.0), 2)
        if not is_quota_error(out):
            return ok, out, total, False
        will_retry = attempt < len(delays)
        record_llm_error("quota", role=role, provider=provider, model=model, detail=out,
                         attempt=attempt + 1, will_retry=will_retry)
        if not will_retry:
            return False, out, total, True
        _sleep(delays[attempt])
        attempt += 1
