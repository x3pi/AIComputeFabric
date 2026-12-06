"""The two model roles. worker(): the local model (streamed, so long answers do not hit a gateway header timeout). strong(): the configured advisor."""
import json, os, time, urllib.error, urllib.parse, urllib.request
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
    if use_model and not advisors.foreign_to_gateway(use_model):
        body["model"] = use_model
    elif cfg.get("model"):
        body["model"] = cfg["model"]
    headers = {"Content-Type": "application/json"}
    key = config.read_key(cfg)
    if key:
        headers["Authorization"] = "Bearer " + key
    req = urllib.request.Request(cfg["url"], json.dumps(body).encode(), headers)
    is_loopback = (urllib.parse.urlparse(cfg["url"]).hostname or "").lower() in ("127.0.0.1", "localhost", "::1")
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
                    if not is_loopback and attempt < 29:
                        wait_s = min(30, 5 * (attempt + 1))
                        act.retry("luồng trả lời bị ngắt giữa chừng, tự thử lại sau %d s (lần %d/30)" % (wait_s, attempt + 2))
                        time.sleep(wait_s)
                        continue
                    raise RuntimeError("the local model's answer stopped without a finish reason")
                return "".join(text), {"input": usage.get("prompt_tokens", 0), "output": usage.get("completion_tokens", 0), "usd": 0, "finish": finish}
            except urllib.error.HTTPError as e:                                  # 429 / 502 / 503: a shared server is busy
                if e.code not in (408, 429, 500, 502, 503, 504) or attempt == 29:
                    raise RuntimeError("local model HTTP %d" % e.code)
                wait_s = min(60, 10 * (attempt + 1))
                act.retry("máy chủ bận (HTTP %d), tự thử lại sau %d s (lần %d/30)" % (e.code, wait_s, attempt + 2))
                time.sleep(wait_s)
            except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
                if is_loopback or attempt == 29:
                    raise RuntimeError("local model connection error: %s" % (getattr(e, "reason", None) or e))
                wait_s = min(30, 5 * (attempt + 1))
                act.retry("mất kết nối máy chủ, tự thử lại sau %d s (lần %d/30)" % (wait_s, attempt + 2))
                time.sleep(wait_s)


def worker_batch(cfg, system, user, k=4, max_tokens=12000, temperature=0.55, model=None, effort=None, worker_id=None):
    """Prefix-cached Best-of-N (`k` candidates) from the local worker -> `[(text, usage), ...]`."""
    from .. import llm as llm_mod
    wid = str(worker_id or cfg.get("worker") or "qwen").strip()
    eff_s = str(effort if effort is not None else (cfg.get("worker_effort") or "")).strip().lower()
    use_model = str((model if model is not None else (cfg.get("worker_model") or cfg.get("model"))) or "").strip()
    if wid in ("qwen", "nothink", "think", ""):
        think = (wid == "think" and not eff_s) or eff_s in ("think", "medium", "high", "xhigh", "max")
        client = llm_mod.LLM(cfg, timeout=900)
        m_pass = use_model if (use_model and not advisors.foreign_to_gateway(use_model)) else (cfg.get("model") or None)
        msgs = [{"role": "system", "content": system}, {"role": "user", "content": user}]
        outs = client.chat_batch(msgs, n=k, think=think, max_tokens=max_tokens, temperature=temperature, model=m_pass)
        return [
            (
                o.get("content") or "",
                {
                    "input": (o.get("_usage") or {}).get("prompt_tokens", 0),
                    "output": (o.get("_usage") or {}).get("completion_tokens", 0),
                    "usd": 0.0,
                    "finish": "stop",
                },
            )
            for o in outs
        ]
    import concurrent.futures
    with concurrent.futures.ThreadPoolExecutor(max_workers=min(int(k), 6)) as pool:
        futs = [pool.submit(worker, cfg, system, user, max_tokens=max_tokens, temperature=temperature + 0.04 * i, model=model, effort=effort, worker_id=worker_id) for i in range(int(k))]
        return [f.result() for f in futs]


def stage_effort(stage, primary_effort="", followup_effort="auto", preset=""):
    """Pick the advisor reasoning effort for a mech stage.

    Heavy up-front architecture stages (`plan-design`, `plan`) keep `primary_effort`.
    Follow-up stages (`plan-assembly`, `advice-*`, `fix`) step down when
    `followup_effort` is `"auto"` (or use the explicit override) to save tokens.
    """
    st = str(stage or "").strip().lower()
    prim = str(primary_effort or "").strip().lower()
    fu = str(followup_effort or "auto").strip().lower()
    if not st or st in ("plan-design", "plan", "spec-requirements", "spec-autocheck",
                         "spec-research", "spec-calc", "spec-revise", "plan-revise"):
        return prim
    if fu and fu != "auto":
        return fu
    if st.startswith("advice") or st == "spec":
        return "low"
    if st in ("plan-assembly", "fix") or st.startswith("fix"):
        return "medium"
    return prim


def strong(cfg, advisor_id, system, user, model=None, effort=None, timeout=None, stage=None, followup_effort=None, images=None, web=False):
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
                "key_file": cfg.get("key_file"), "think": base_id == "think", "stream": True, "external": False, "vision": True}
    else:
        base = advisors.find(cfg, base_id)
        if base is None:
            raise RuntimeError("no advisor %r in the settings (use agy, codex, or add one: cadfabric configure --advisor-cli claude)" % advisor_id)
    adv = dict(base)
    if web:
        adv["web"] = True
    fu_cfg = cfg.get("followup_effort", "auto") if followup_effort is None else followup_effort
    deep_repair = bool(stage) and (stage.startswith(("repair-", "rescue-")) or stage == "fix-think")
    e_over = "high" if deep_repair else stage_effort(stage, e_raw or adv.get("effort", ""), fu_cfg, adv.get("preset", ""))
    if m_over and not (base_id in ("qwen", "nothink", "think") and advisors.foreign_to_gateway(m_over)):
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
            if deep_repair:
                adv["think"] = (base_id != "nothink")
            elif e_raw:
                adv["think"] = (e_clean == "think")
            elif adv.get("think") and e_clean == "nothink":
                adv["think"] = False
    elif deep_repair and adv.get("type") == "api" and adv.get("kind") == "openai":
        adv["think"] = (base_id != "nothink")
    if adv.get("preset") == "claude":
        adv["stream"] = True
    os.environ.setdefault("CLAUDE_CODE_MAX_OUTPUT_TOKENS", "128000")         # reasoning counts against this too
    if adv.get("type") == "api" and adv.get("kind") == "openai":
        max_tok = (int(os.environ.get("CADFABRIC_OPENAI_THINK_MAX_TOKENS", "32768"))
                   if adv.get("think") else int(os.environ.get("CADFABRIC_OPENAI_STRONG_MAX_TOKENS", "16384")))
    else:
        max_tok = 64000
    extra = {"temperature": 0.35} if (deep_repair and adv.get("type") == "api" and adv.get("kind") == "openai") else {}
    text, err, usage = advisors.ask_metered(adv, user, cfg, timeout or config.advisor_seconds(cfg), system=system, max_tokens=max_tok, **({"images": images} if images else {}), **extra)
    if err:
        e = RuntimeError("advisor %s: %s" % (advisor_id, err)); e.usd = usage.get("usd", 0)
        raise e
    return text, usage
