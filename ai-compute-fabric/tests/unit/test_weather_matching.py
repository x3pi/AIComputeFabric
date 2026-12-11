"""Weather questions the tools router recognises (deploy/demo/aicf_tool_defs.py, aicf_tools.py). Pure logic: no network, no gateway."""
import io
import json
import os
import sys
from contextlib import redirect_stderr

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "deploy", "demo"))
import aicf_tool_defs as D  # noqa: E402
import aicf_tools as T  # noqa: E402
import aicf_tools_config as C  # noqa: E402


@pytest.fixture(autouse=True)
def all_tools_on(tmp_path, monkeypatch):
    monkeypatch.setattr(C, "PATH", str(tmp_path / "none.json"))  # missing file = defaults: everything on
    monkeypatch.setattr(C, "_cache", None)


def place(q):
    return json.loads(D.match_weather(q))


@pytest.mark.parametrize("q,where", [
    ("hôm nay Hà Nội bao nhiêu độ", "Hà Nội"),
    ("Hà Nội nóng không", "Hà Nội"),
    ("Sài Gòn mưa không", "Sài Gòn"),
    ("nhiệt độ Đà Nẵng", "Đà Nẵng"),
    ("nhiệt độ ở Huế hôm nay", "Huế"),
    ("Đà Nẵng có cần mang ô không", "Đà Nẵng"),
    ("tối nay Hải Phòng có mưa không", "Hải Phòng"),
    ("độ ẩm ở Cần Thơ bây giờ", "Cần Thơ"),   # "Cần" must survive: only "cần mang ô" is a stop phrase
    ("Gió Linh hôm nay trời thế nào", "Gió Linh"),
])
def test_everyday_phrasings_are_recognised_with_their_place(q, where):
    assert place(q)["place"] == where and not place(q)["default"]


@pytest.mark.parametrize("q", ["hôm nay trời thế nào", "ngoài trời bao nhiêu độ", "mấy độ rồi", "trời ra sao", "mai có mưa không", "có bão không", "hôm nay nóng không"])
def test_questions_without_a_place_default_to_hanoi_and_say_so(q):
    o = place(q)
    assert o["place"] == "Hà Nội" and o["default"]


def test_tomorrow_and_week_are_read_from_the_question():
    assert place("mai có mưa không")["tomorrow"] and place("sáng mai Huế nóng không")["tomorrow"] and place("ngày mai Huế trời thế nào")["tomorrow"]
    assert place("tối nay Huế mưa không")["tomorrow"] is False
    assert place("tuần này Huế có mưa không")["days"] == 7


@pytest.mark.parametrize("q", [
    "nhiệt độ GPU bao nhiêu", "nhiệt độ CPU hiện tại là bao nhiêu độ", "nhiệt độ sôi của nước", "nhiệt độ là gì", "độ ẩm là gì",
    "đổi 100 độ F sang bao nhiêu độ C", "góc này bao nhiêu độ", "cơm nóng không", "tin nóng hôm nay", "máy chủ có nóng không",
    "viết hàm Python tính nhiệt độ trung bình", "thiết kế bình chịu nhiệt độ ở 200 độ", "nhiệt độ tối đa của motor là bao nhiêu", "xoay khối này bao nhiêu độ",
    "vát cạnh bao nhiêu độ thì đẹp", "canh nóng không nhỉ", "tôi đang nóng lòng chờ kết quả", "nhiệt độ phòng máy chủ",
])
def test_hardware_food_units_and_definitions_are_not_weather(q):
    assert D.match_weather(q) is None


def test_the_old_phrasings_still_work():
    for q in ("Thời tiết Hà Nội hôm nay thế nào?", "dự báo thời tiết tuần này ở Huế", "weather in Hanoi", "ngày mai Sài Gòn có mưa không"):
        assert D.match_weather(q)


def test_long_messages_are_documents_not_questions():
    assert not any(t.name == "weather" for t, _ in T.plan({"messages": [{"role": "user", "content": "Hà Nội nóng không? " + "x" * 700}]})[0])


def msgs(*pairs):
    return {"messages": [{"role": r, "content": c} for r, c in pairs]}


def weather_q(body):
    return [json.loads(q) for t, q in T.plan(body)[0] if t.name == "weather"]


def test_follow_up_with_a_new_place_keeps_the_day():
    [o] = weather_q(msgs(("user", "Ngày mai Hà Nội có mưa không?"), ("assistant", "Có."), ("user", "Còn Đà Nẵng thì sao?")))
    assert o["place"] == "Đà Nẵng" and o["tomorrow"] and not o["default"]


def test_follow_up_with_only_a_time_keeps_the_place():
    [o] = weather_q(msgs(("user", "Thời tiết Huế hôm nay"), ("assistant", "…"), ("user", "ngày mai thì sao?")))
    assert o["place"] == "Huế" and o["tomorrow"]
    [o] = weather_q(msgs(("user", "Thời tiết Huế hôm nay"), ("assistant", "…"), ("user", "cuối tuần thì sao")))
    assert o["place"] == "Huế" and o["days"] == 7 and not o["tomorrow"]


@pytest.mark.parametrize("prev,q", [
    ("Viết cho tôi một bài thơ", "Còn Đà Nẵng thì sao?"),          # earlier question was not about weather
    ("Thời tiết Hà Nội hôm nay", "Còn cái này thì sao?"),            # not a place
    ("Thời tiết Hà Nội hôm nay", "Còn việc thanh toán thì sao?"),
    ("Thời tiết Hà Nội hôm nay", "Còn một cái bảng rất dài với nhiều cột và nhiều dòng dữ liệu cần xử lý thì sao?"),
])
def test_follow_up_needs_a_weather_question_before_it_and_a_place_after_it(prev, q):
    assert weather_q(msgs(("user", prev), ("assistant", "…"), ("user", q))) == []


def test_follow_up_respects_the_admin_switch_and_agent_loops(tmp_path, monkeypatch):
    p = tmp_path / "c.json"
    p.write_text(json.dumps({"tools": {"weather": False}}))
    monkeypatch.setattr(C, "PATH", str(p))
    monkeypatch.setattr(C, "_cache", None)
    assert weather_q(msgs(("user", "Thời tiết Hà Nội"), ("assistant", "…"), ("user", "Còn Huế thì sao?"))) == []
    monkeypatch.setattr(C, "PATH", str(tmp_path / "none.json"))
    monkeypatch.setattr(C, "_cache", None)
    assert weather_q(msgs(("user", "Thời tiết Hà Nội"), ("assistant", "…"), ("tool", "x"))) == []  # last message is not the user's


def log_of(body):
    buf = io.StringIO()
    with redirect_stderr(buf):
        T.process(json.dumps(body).encode(), "Bearer x")
    return buf.getvalue()


def test_a_miss_is_logged_with_its_shape_but_never_its_words():
    secret = "mật khẩu của tôi là hunter2 và trời hôm nay ra sao hả bạn ơi"
    out = log_of(msgs(("user", secret)))
    assert "weather" in out and "last=" not in out  # recognised: the normal line, no shape needed
    out = log_of(msgs(("user", "trời đẹp quá, viết một bài thơ về mùa thu giúp tôi với hunter2")))
    assert "tools decision: none (last=user len=" in out and "weatherish=1" in out and "hunter2" not in out
    out = log_of(msgs(("user", "viết hàm sắp xếp mảng")))
    assert "weatherish=0" in out
    out = log_of({"messages": [{"role": "user", "content": "x"}, {"role": "assistant", "content": "y"}], "tools": [{"type": "function"}]})
    assert "last=assistant" in out and "tools=1" in out


def test_host_without_langflow_keeps_weather_and_drops_only_news(tmp_path, monkeypatch):
    monkeypatch.setenv("NEWS_FLOW_ID_FILE", str(tmp_path / "missing.id"))  # like server1: no Langflow flow on this host
    monkeypatch.setattr(T, "NEWS_READY", True)
    buf = io.StringIO()
    with redirect_stderr(buf):
        T.configure_from_env(("127.0.0.1", 9))
    assert T.NEWS_READY is False and "news tool OFF" in buf.getvalue()
    assert T.N.Config.upstream == ("127.0.0.1", 9)  # key checks still reach the gateway
    names = [t.name for t, _ in T.plan(msgs(("user", "Thời tiết Hà Nội hôm nay thế nào?")))[0]]
    assert "weather" in names
    assert T.plan(msgs(("user", "/tin giá vàng hôm nay")))[0] == []  # forced news falls back to plain chat
