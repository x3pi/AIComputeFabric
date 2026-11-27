"""The two model roles. worker(): the local model (streamed, so long answers do not hit a gateway header timeout). strong(): the configured advisor."""
import json, os, time, urllib.error, urllib.request
from .. import activity, advisors, config


def worker(cfg, system, user, max_tokens=12000, temperature=0.2, model=None, effort=None, worker_id=None):
    """-> (text, usage)"""
    wid = str(worker_id or cfg.get("worker") or "qwen").strip()
    eff_s = str(effort if effort is not None else (cfg.get("worker_effort") or "")).strip().lower()
    use_model = str((model if model is not None else (cfg.get("worker_model") or cfg.get("model"))) or "").strip()
    if wid not in ("qwen", "nothink", "think", ""):
        txt, u = advisors.chat_model(cfg, wid, None, system, user, timeout=900, max_tokens=max_tokens, temperature=temperature,
                                     submodel=use_model or None, effort=eff_s or None)
        u = u or {}
        return txt or "", {"input": u.get("input", 0), "cache_read": u.get("cache_read", 0),
                           "cache_write": u.get("cache_write", 0), "output": u.get("output", 0),
                           "usd": u.get("usd", 0), "finish": "stop"}
    think = (wid == "think" and not eff_s) or eff_s in ("think", "medium", "high", "xhigh", "max")
    body = {"messages": [{"role": "system", "content": system}, {"role": "user", "content": user}], "max_tokens": max_tokens, "temperature": temperature,
            "chat_template_kwargs": {"enable_thinking": think}, "stream": True, "stream_options": {"include_usage": True}}
    if use_model:
        body["model"] = use_model
    headers = {"Content-Type": "application/json"}
    key = config.read_key(cfg)
    if key:
        headers["Authorization"] = "Bearer " + key
    req = urllib.request.Request(cfg["url"], json.dumps(body).encode(), headers)
    with activity.track("Qwen", "model", 900) as act:
        for attempt in range(30):
            try:
                text, usage, finish = [], {}, None
                act.waiting()
                with urllib.request.urlopen(req, timeout=900) as r:
                    for raw in r:
                        if not raw.startswith(b"data:") or raw[5:].strip() == b"[DONE]":
                            act.data()
                            continue
                        d = json.loads(raw[5:]); usage = d.get("usage") or usage
                        for c in d.get("choices") or []:
                            delta = c.get("delta") or {}
                            text.append(delta.get("content") or ""); finish = c.get("finish_reason") or finish
                            act.data(delta.get("content") or "", delta.get("reasoning_content") or "")
                if not finish:
                    raise RuntimeError("the local model's answer stopped without a finish reason")
                return "".join(text), {"input": usage.get("prompt_tokens", 0), "output": usage.get("completion_tokens", 0), "usd": 0, "finish": finish}
            except urllib.error.HTTPError as e:                                  # 429 / 503: a shared server is busy
                if e.code not in (429, 502, 503) or attempt == 29:
                    raise RuntimeError("local model HTTP %d" % e.code)
                act.retry("máy chủ bận (HTTP %d), tự thử lại sau 60 s (lần %d/30)" % (e.code, attempt + 2))
                time.sleep(60)


def stage_effort(stage, primary_effort="", followup_effort="auto", preset=""):
    """Pick the advisor reasoning effort for a mech stage.

    Heavy up-front architecture stages (`plan-design`, `plan`) keep `primary_effort`.
    Follow-up stages (`plan-assembly`, `advice-*`, `fix`) step down when
    `followup_effort` is `"auto"` (or use the explicit override) to save tokens.
    """
    st = str(stage or "").strip().lower()
    prim = str(primary_effort or "").strip().lower()
    fu = str(followup_effort or "auto").strip().lower()
    if not st or st in ("plan-design", "plan", "spec-requirements", "spec-autocheck"):
        return prim
    if fu and fu != "auto":
        return fu
    if st.startswith("advice") or st == "spec":
        return "low"
    if st in ("plan-assembly", "fix") or st.startswith("fix"):
        return "medium"
    return prim


def strong(cfg, advisor_id, system, user, model=None, effort=None, timeout=3600, stage=None, followup_effort=None):
    """-> (text, usage with 'usd'). Raises RuntimeError."""
    base_id, sp_model, sp_eff = advisors.parse_model_spec(advisor_id, cfg)
    m_over = str((model if model is not None else sp_model) or "").strip()
    e_raw = str((effort if effort is not None else sp_eff) or "").strip()
    if not advisors.valid_model_override(m_over):
        raise RuntimeError("invalid advisor model %r" % m_over)
    if not advisors.valid_effort_override(e_raw, cfg):
        raise RuntimeError("invalid advisor effort %r" % e_raw)
    if base_id in ("codex", "agy"):
        base = {"id": base_id, "type": "cli", "preset": base_id, "external": True}
    elif base_id in ("qwen", "nothink", "think"):
        base = {"id": base_id, "type": "api", "kind": "openai", "url": cfg["url"], "model": cfg.get("model") or "",
                "key_file": cfg.get("key_file"), "think": base_id == "think", "external": False}
    else:
        base = advisors.find(cfg, base_id)
        if base is None:
            raise RuntimeError("no advisor %r in the settings (use agy, codex, or add one: cadfabric configure --advisor-cli claude)" % advisor_id)
    adv = dict(base)
    fu_cfg = cfg.get("followup_effort", "auto") if followup_effort is None else followup_effort
    e_over = stage_effort(stage, e_raw or adv.get("effort", ""), fu_cfg, adv.get("preset", ""))
    if m_over:
        adv["model"] = m_over
    elif adv.get("preset") == "agy" and not adv.get("model"):
        dm = advisors.agy_direct_model()
        if dm:
            adv["model"] = dm
    if e_over:
        e_clean = advisors.normalize_effort_for(adv, e_over, cfg)
        if adv.get("type") == "cli" and adv.get("preset") in advisors.CLI_PRESETS:
            if e_clean:
                adv["effort"] = e_clean
            else:
                adv.pop("effort", None)
        elif adv.get("type") == "api" and adv.get("kind") == "openai":
            adv["think"] = (e_clean == "think")
    if adv.get("preset") == "claude":
        adv["stream"] = True
    os.environ.setdefault("CLAUDE_CODE_MAX_OUTPUT_TOKENS", "128000")         # reasoning counts against this too
    os.environ.setdefault("CADFABRIC_CLI_CHARS", "400000")
    text, err, usage = advisors.ask_metered(adv, user, cfg, timeout, system=system, max_tokens=64000)
    if err:
        e = RuntimeError("advisor %s: %s" % (advisor_id, err)); e.usd = usage.get("usd", 0)
        raise e
    return text, usage
