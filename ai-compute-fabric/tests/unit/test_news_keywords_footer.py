"""News search words without an LLM (Qwen4 Uncensored rambles past the keyword) and the source footer never appearing twice."""
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "deploy", "demo"))
import aicf_tool_defs as D  # noqa: E402
import aicf_tools as T  # noqa: E402
import news_router as N  # noqa: E402

FOOT = "\n\n---\n*Nguồn dữ liệu: Open-Meteo (lấy lúc 02:21 07/12/2026). Phần còn lại do mô hình AI diễn giải.*"


@pytest.mark.parametrize("q,kw", [
    ("Tin tức giá vàng hôm nay thế nào?", "giá vàng"),
    ("Có tin gì mới về bão không?", "bão"),
    ("Cho tôi biết tin mới nhất về Apple", "Apple"),
    ("Tóm tắt tin tức bóng đá Việt Nam hôm nay", "bóng đá Việt Nam"),
    ("What is the latest news about Nvidia?", "Nvidia"),
    ("tin tức", "tin nóng"),  # nothing but the request wording: today's top stories
    ("hôm nay có tin gì", "tin nóng"),
    ("Hôm nay có tin gì mới không?", "tin nóng"),
    ("có gì hot hôm nay", "tin nóng"),
])
def test_news_keywords_keep_the_topic_only(q, kw):
    assert N.news_keywords(q) == kw


def test_router_sends_keywords_only_when_switched_on(monkeypatch):
    sent = []

    class Resp:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self):
            return json.dumps({"outputs": [{"outputs": [{"results": {"message": {"text": "- Bài A"}}}]}]}).encode()

    def fake_urlopen(req, timeout=0):
        sent.append(json.loads(req.data)["input_value"])
        return Resp()

    monkeypatch.setattr(N.urllib.request, "urlopen", fake_urlopen)

    class Cfg(N.Config):
        router_keywords = True
    N._fetch_news("Tin tức giá vàng hôm nay thế nào?", Cfg)
    Cfg.router_keywords = False
    N._fetch_news("Tin tức giá vàng hôm nay thế nào?", Cfg)
    assert sent == ["giá vàng", "Tin tức giá vàng hôm nay thế nào?"]


def test_old_footers_are_removed_from_history_before_the_model_sees_them():
    body = {"messages": [{"role": "user", "content": "Thời tiết Hà Nội?"},
                         {"role": "assistant", "content": "Hà Nội 26°C." + FOOT},
                         {"role": "user", "content": "còn ngày mai?"}]}
    out = T.inject(body, [D.Result("Thời tiết", "x", "Open-Meteo", "now")], None)
    assert out["messages"][2]["content"] == "Hà Nội 26°C."
    assert body["messages"][1]["content"].endswith(FOOT)  # the caller's body is not modified


def test_json_reply_that_already_has_a_footer_gets_no_second_one():
    reply = {"choices": [{"message": {"role": "assistant", "content": "Hà Nội 26°C." + FOOT}}]}
    out = json.loads(T.append_footer_json(json.dumps(reply).encode(), FOOT))
    assert out["choices"][0]["message"]["content"].count("Nguồn dữ liệu") == 1
    plain = {"choices": [{"message": {"role": "assistant", "content": "Hà Nội 26°C."}}]}
    assert json.loads(T.append_footer_json(json.dumps(plain).encode(), FOOT))["choices"][0]["message"]["content"].count("Nguồn dữ liệu") == 1


def sse(*contents, finish=True):
    evs = [b"data: " + json.dumps({"choices": [{"index": 0, "delta": {"content": c}, "finish_reason": None}]}, ensure_ascii=False).encode() + b"\n\n" for c in contents]
    if finish:
        evs.append(b"data: " + json.dumps({"choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}]}).encode() + b"\n\n")
    return b"".join(evs) + b"data: [DONE]\n\n"


def run_sse(stream):
    f = T.SSEFooter(FOOT)
    return (f.feed(stream) + f.finish()).decode()


def test_stream_gets_exactly_one_footer():
    assert run_sse(sse("Hà Nội ", "26°C.")).count("Nguồn dữ liệu") == 1


def test_stream_where_the_model_copied_a_footer_gets_no_second_one():
    assert run_sse(sse("Hà Nội 26°C.", "\n\n---\n*Nguồn dữ liệu: Open-Meteo", " (lấy lúc 02:21). Phần còn lại do mô hình AI diễn giải.*")).count("Nguồn dữ liệu") == 1


def test_time_labels_are_vietnam_time_even_on_a_utc_host(monkeypatch):
    import time
    from datetime import datetime
    from zoneinfo import ZoneInfo
    monkeypatch.setenv("TZ", "UTC")
    time.tzset()
    try:
        want = datetime.now(ZoneInfo("Asia/Ho_Chi_Minh")).strftime("%H:%M %d/%m/%Y")
        assert D.now_vn() == want and N.vn_now() == want
        assert time.strftime("%H:%M %d/%m/%Y") != want  # the host clock really is 7 h behind here
    finally:
        monkeypatch.undo()
        time.tzset()


def test_capture_writes_only_the_chosen_tenant_and_only_when_switched_on(tmp_path, monkeypatch):
    import hashlib
    body = json.dumps({"messages": [{"role": "user", "content": "xin chào"}]}).encode()
    T.process(body, "Bearer guest-key")
    assert list(tmp_path.iterdir()) == []  # env not set: nothing written
    monkeypatch.setenv("AICF_TOOLS_CAPTURE_DIR", str(tmp_path))
    monkeypatch.setenv("AICF_TOOLS_CAPTURE_SHA256", hashlib.sha256(b"guest-key").hexdigest())
    T.process(body, "Bearer other-key")
    T.process(body, "Bearer guest-key")
    files = list(tmp_path.iterdir())
    assert len(files) == 1 and (files[0].stat().st_mode & 0o777) == 0o600
    assert json.loads(files[0].read_text())["body"]["messages"][0]["content"] == "xin chào"


def test_tool_data_is_also_placed_right_after_the_question():
    body = {"messages": [{"role": "system", "content": "Bạn là Yub. " * 200}, {"role": "user", "content": "hôm nay có tin gì"}]}
    out = T.inject(body, [D.Result("Tin tức mới nhất", "- Bài A", "Google News", "09:48")], None)["messages"]
    assert "- Bài A" in out[0]["content"]  # still in the system prompt
    assert out[1]["content"].startswith("hôm nay có tin gì") and "- Bài A" in out[1]["content"] and "mới hơn mọi ghi nhớ" in out[1]["content"]
    multimodal = {"messages": [{"role": "user", "content": [{"type": "text", "text": "ảnh này là gì"}]}]}
    parts = T.inject(multimodal, [D.Result("Tin", "- Bài A", "Google News", "x")], None)["messages"][-1]["content"]
    assert parts[0]["text"] == "ảnh này là gì" and "- Bài A" in parts[-1]["text"]
