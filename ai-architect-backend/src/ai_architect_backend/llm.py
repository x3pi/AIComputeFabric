"""OpenAI-compatible chat client (stdlib only) with JSON-Schema constrained decoding & prefix-cached Best-of-N batching."""
import concurrent.futures, json, socket, time, urllib.error, urllib.request
from . import activity, config, trace, tunables


def tcp_probe(url: str, timeout: float = None) -> None:
    """Open (and close) a TCP connection with its own short timeout, so a dead host fails in seconds, not after the read timeout."""
    import urllib.parse
    u = urllib.parse.urlparse(url)
    host, port = u.hostname, u.port or (443 if u.scheme == "https" else 80)
    try:
        socket.create_connection((host, port), timeout=timeout if timeout is not None else tunables.get("llm.connect_timeout_s")).close()
    except OSError as e:
        raise urllib.error.URLError(e)


class LLM:
    def __init__(self, cfg=None, timeout=None):
        self.cfg = cfg or config.load()
        self.url, self.model, self.key, self.timeout = self.cfg["url"], self.cfg["model"], config.read_key(self.cfg), (timeout if timeout is not None else tunables.get("llm.request_timeout_s"))

    def chat(self, messages, tools=None, think=False, max_tokens=4000, temperature=0.3, model=None, response_format=None):
        """-> assistant message dict (content, tool_calls, _usage). Retries 429/502/503 and degrades unsupported response_format."""
        body = {"messages": messages, "max_tokens": max_tokens, "temperature": temperature, "chat_template_kwargs": {"enable_thinking": think}}
        m_use = model if model else self.model
        if m_use:
            body["model"] = m_use
        if tools:
            body["tools"] = tools
        rf = response_format
        headers = {"Content-Type": "application/json"}
        if self.key:
            headers["Authorization"] = "Bearer " + self.key
        stream = not tools                                  # answers in pieces show that the model is alive; tool calls stay in one piece
        with activity.track("Qwen", "model", self.timeout) as act:
            retry_max = tunables.get("llm.retry_max")
            for attempt in range(retry_max):
                if rf is not None:
                    body["response_format"] = rf
                else:
                    body.pop("response_format", None)
                if stream:
                    body.update(stream=True, stream_options={"include_usage": True})
                else:
                    body.pop("stream", None); body.pop("stream_options", None)
                req = urllib.request.Request(self.url, json.dumps(body).encode(), headers)
                try:
                    act.waiting()
                    tcp_probe(self.url)
                    with urllib.request.urlopen(req, timeout=self.timeout) as r:
                        if stream and "text/event-stream" in (r.headers.get("Content-Type") or ""):
                            m, usage = read_stream(r, act)
                        else:
                            d = json.loads(r.read())
                            m, usage = d["choices"][0]["message"], d.get("usage", {})
                    act.add_usage(m_use or "", usage)
                    break
                except urllib.error.HTTPError as e:
                    msg = e.read()[:300]
                    low_msg = msg.lower()
                    if e.code in (400, 422) and rf is not None and any(k in low_msg for k in (b"response_format", b"json_schema", b"grammar", b"schema")):
                        rf = {"type": "json_object"} if isinstance(rf, dict) and rf.get("type") == "json_schema" else None
                        continue
                    if e.code == 400 and stream and b"stream" in low_msg:       # a server without streaming: ask again the plain way
                        stream = False
                        continue
                    permanent = any(str(mk).lower().encode() in low_msg for mk in tunables.get("llm.permanent_503_markers"))
                    if e.code not in (429, 502, 503) or attempt == retry_max - 1 or permanent:
                        raise RuntimeError("LLM HTTP %d: %r%s" % (e.code, msg, " (lỗi vĩnh viễn: không có máy chủ mô hình phục vụ — không thử lại)" if permanent else ""))
                    pause = int(e.headers.get("Retry-After") or tunables.get("llm.retry_base_pause_s")) + tunables.get("llm.retry_step_pause_s") * attempt
                    act.retry("máy chủ bận (HTTP %d), tự thử lại sau %d s (lần %d/%d)" % (e.code, pause, attempt + 2, retry_max))
                    time.sleep(pause)
                except urllib.error.URLError as e:
                    raise RuntimeError("cannot reach the LLM at %s: %s" % (self.url, e.reason))
        out = {"role": "assistant", "content": m.get("content") or ""}
        if m.get("tool_calls"):
            out["tool_calls"] = m["tool_calls"]
        out["_usage"] = usage or {}
        return out

    def chat_batch(self, messages, n=4, think=False, max_tokens=4000, temperature=0.55, model=None, response_format=None):
        """Generate `n` diverse candidates sharing prompt KV-cache prefill (`n=k` when supported, else concurrent requests)."""
        k = max(1, int(n))
        if k == 1:
            return [self.chat(messages, think=think, max_tokens=max_tokens, temperature=temperature, model=model, response_format=response_format)]
        body = {
            "messages": messages,
            "n": k,
            "max_tokens": max_tokens,
            "temperature": max(0.35, float(temperature)),
            "chat_template_kwargs": {"enable_thinking": think},
        }
        m_use = model if model else self.model
        if m_use:
            body["model"] = m_use
        if response_format is not None:
            body["response_format"] = response_format
        headers = {"Content-Type": "application/json"}
        if self.key:
            headers["Authorization"] = "Bearer " + self.key
        try:
            req = urllib.request.Request(self.url, json.dumps(body).encode(), headers)
            with activity.track("Qwen", "model", self.timeout) as act:
                with urllib.request.urlopen(req, timeout=self.timeout) as r:
                    d = json.loads(r.read())
                act.add_usage(m_use or "", d.get("usage") or {})
            choices = d.get("choices") or []
            if len(choices) >= k:
                usage = d.get("usage") or {}
                out = []
                for idx, ch in enumerate(choices[:k]):
                    msg = ch.get("message") or {}
                    out.append({
                        "role": "assistant",
                        "content": msg.get("content") or "",
                        "_usage": usage if idx == 0 else {},
                    })
                return out
        except trace.BudgetExceeded:
            raise
        except Exception:  # noqa: BLE001 — fall back to concurrent single-choice calls (still prefix-cached by SGLang/llama.cpp)
            pass

        with concurrent.futures.ThreadPoolExecutor(max_workers=min(k, 8)) as pool:
            futs = [
                pool.submit(
                    trace.in_context(self.chat),
                    messages,
                    think=think,
                    max_tokens=max_tokens,
                    temperature=max(0.35, float(temperature)) + 0.04 * i,
                    model=model,
                    response_format=response_format,
                )
                for i in range(k)
            ]
            return [f.result() for f in futs]


def read_stream(r, act):
    """Server-sent events of a chat completion -> (message, usage). A stream that ends without a finish reason is an error, never a short answer."""
    text, usage, finish = [], {}, None
    for raw in r:
        if not raw.startswith(b"data:") or raw[5:].strip() == b"[DONE]":
            act.data()
            continue
        d = json.loads(raw[5:])
        if d.get("error"):
            raise RuntimeError("LLM stream error: %s" % str(d["error"])[:200])
        usage = d.get("usage") or usage
        for c in d.get("choices") or []:
            delta = c.get("delta") or {}
            text.append(delta.get("content") or "")
            act.data(delta.get("content") or "", delta.get("reasoning_content") or "")
            finish = c.get("finish_reason") or finish
    if not finish:
        raise RuntimeError("the model's answer stopped without a finish reason (connection cut?)")
    return {"content": "".join(text)}, usage


def probe(url, model="", key="", timeout=None):
    """Check an OpenAI-compatible endpoint without saving anything. -> {ok, models, detail}. Never raises."""
    from . import tunables as _tn
    timeout = _tn.get("llm.probe.timeout_s") if timeout is None else timeout
    base = url.split("/chat/completions")[0].rstrip("/")
    hdr = {"Authorization": "Bearer " + key} if key else {}
    models, detail = [], ""
    try:
        with urllib.request.urlopen(urllib.request.Request(base + "/models", headers=hdr), timeout=timeout) as r:
            models = [m.get("id", "") for m in json.loads(r.read()).get("data", []) if m.get("id")][:50]
    except urllib.error.HTTPError as e:
        detail = "GET /models -> HTTP %d" % e.code
        if e.code in (401, 403):
            return {"ok": False, "models": [], "detail": "server rejected the key (HTTP %d)" % e.code}
    except Exception as e:                                                   # noqa: BLE001 - report, do not crash the UI
        return {"ok": False, "models": [], "detail": "cannot reach %s (%s)" % (base, getattr(e, "reason", None) or type(e).__name__)}
    try:
        cfg = {"url": url, "model": model, "key_file": None}
        c = LLM.__new__(LLM); c.cfg, c.url, c.model, c.key, c.timeout = cfg, url, model, key, timeout
        m = c.chat([{"role": "user", "content": "Reply with the single word OK."}], max_tokens=16)
        return {"ok": True, "models": models, "detail": "answered: %r" % m["content"][:30]}
    except Exception as e:                                                   # noqa: BLE001
        why = "no answer within %ds (the server may be busy; try again)" % timeout if isinstance(e, (TimeoutError, socket.timeout)) or "timed out" in str(e) else str(e)[:200]
        return {"ok": False, "models": models, "detail": (detail + "; " if detail else "") + why}
