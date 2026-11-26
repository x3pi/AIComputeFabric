"""The two model roles. worker(): the local model (streamed, so long answers do not hit a gateway header timeout). strong(): the configured advisor."""
import json, os, time, urllib.error, urllib.request
from .. import advisors, config


def worker(cfg, system, user, max_tokens=12000, temperature=0.2):
    """-> (text, usage)"""
    body = {"messages": [{"role": "system", "content": system}, {"role": "user", "content": user}], "max_tokens": max_tokens, "temperature": temperature,
            "chat_template_kwargs": {"enable_thinking": False}, "stream": True, "stream_options": {"include_usage": True}}
    if cfg.get("model"):
        body["model"] = cfg["model"]
    headers = {"Content-Type": "application/json"}
    key = config.read_key(cfg)
    if key:
        headers["Authorization"] = "Bearer " + key
    req = urllib.request.Request(cfg["url"], json.dumps(body).encode(), headers)
    for attempt in range(30):
        try:
            text, usage, finish = [], {}, None
            with urllib.request.urlopen(req, timeout=900) as r:
                for raw in r:
                    if not raw.startswith(b"data:") or raw[5:].strip() == b"[DONE]":
                        continue
                    d = json.loads(raw[5:]); usage = d.get("usage") or usage
                    for c in d.get("choices") or []:
                        text.append((c.get("delta") or {}).get("content") or ""); finish = c.get("finish_reason") or finish
            if not finish:
                raise RuntimeError("the local model's answer stopped without a finish reason")
            return "".join(text), {"input": usage.get("prompt_tokens", 0), "output": usage.get("completion_tokens", 0), "usd": 0, "finish": finish}
        except urllib.error.HTTPError as e:                                  # 429 / 503: a shared server is busy
            if e.code not in (429, 502, 503) or attempt == 29:
                raise RuntimeError("local model HTTP %d" % e.code)
            time.sleep(60)


def strong(cfg, advisor_id, system, user, model=None, effort=None, timeout=3600):
    """-> (text, usage with 'usd'). Raises RuntimeError."""
    base = advisors.find(cfg, advisor_id)
    if base is None:
        raise RuntimeError("no advisor %r in the settings (add one: cadfabric configure --advisor-cli claude)" % advisor_id)
    adv = dict(base)
    if model:
        adv["model"] = model
    if effort:
        adv["effort"] = effort
    os.environ.setdefault("CLAUDE_CODE_MAX_OUTPUT_TOKENS", "64000")          # reasoning counts against this too
    os.environ.setdefault("CADFABRIC_CLI_CHARS", "400000")
    text, err, usage = advisors.ask_metered(adv, user, cfg, timeout, system=system, max_tokens=32000)
    if err:
        e = RuntimeError("advisor %s: %s" % (advisor_id, err)); e.usd = usage.get("usd", 0)
        raise e
    return text, usage
