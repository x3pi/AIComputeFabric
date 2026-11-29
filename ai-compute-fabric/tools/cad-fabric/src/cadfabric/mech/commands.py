"""Short messages that steer a CAD project instead of describing a design."""
import re, unicodedata

RUN = ("duyệt", "approve", "chạy", "run", "dựng", "build", "duyệt và chạy", "duyệt & dựng")
CONTINUE = ("tiếp tục", "tiếp", "tiếp tục dựng", "dựng tiếp", "làm tiếp", "chạy tiếp", "continue", "resume")
REPLAN = ("lập lại kế hoạch", "lập kế hoạch lại", "replan")
_POLITE = r"(?:\s+(?:nhé|nha|nhe|nhá|đi|ạ|giúp tôi|giúp mình|cho tôi))+$"
_REVISION_RE = re.compile(
    r"(?:sửa\s+(?:thiết\s+kế|đi|luôn|lại|trực\s+tiếp|trên\s+file|file|mô\s+hình)|"
    r"áp\s+dụng(?:\s+vào|\s+luôn)?|khoan\s+(?:thêm|lưới\s+lọc|lỗ)|"
    r"đổi\s+diện|đối\s+diện|kh[ớp]p\s+với|ôm\s+khít|kín\s+nước|thẳng\s+hàng|đồng\s+tâm|"
    r"trực\s+tiếp\s+trên\s+file|sửa\s+trên\s+file|\bcq\.Workplane\b|"
    r"đổi\s+kết\s+cấu|thay\s+bằng|đổi\s+sang|nâng\s+cấp|chỉnh\s+lại|tính\s+lại|"
    r"cải\s+thiện|cải\s+tiến|điều\s+chỉnh|gia\s+cố|làm\s+lại\s+thiết\s+kế|"
    r"(?:thay|đổi)\s+(?:cột|trụ|dầm|vật\s+liệu)|"
    r"cập\s+nhật\s+(?:thiết\s+kế|bản\s+vẽ|spec)|tối\s+ưu\s+hóa|tối\s+ưu\s+lại|"
    r"\b(?:revise|redesign|modify\s+spec|recalculate|upgrade)\b)",
    re.I,
)


def command(text):
    """-> "run", "continue", "replan" or "". Only a message that IS the command counts: "tiếp tục nhưng đổi cửa" is not one."""
    s = " ".join(unicodedata.normalize("NFC", str(text or "")).lower().split())
    s = re.sub(_POLITE, "", re.sub(r"[\s.!…,;]+$", "", s))
    s = re.sub(r"[\s.!…,;]+$", "", s)
    return "run" if s in RUN else "continue" if s in CONTINUE else "replan" if s in REPLAN else ""


_COMPARATIVE_EDIT_RE = re.compile(
    r"\b(dày\s+hơn|mỏng\s+hơn|dài\s+hơn|ngắn\s+hơn|rộng\s+hơn|hẹp\s+hơn|cao\s+hơn|thấp\s+hơn|"
    r"to\s+hơn|nhỏ\s+hơn|lớn\s+hơn|cũ|hiện\s+tại|vừa\s+dựng|đang\s+có)\b",
    re.I,
)
_NEW_EXPLICIT_RE = re.compile(
    r"(?:\b(?:dựng|thiết\s+kế|vẽ|tạo|làm|thêm)\b[^.?!]{0,60}\bmới\b|"
    r"^\W*(?:hãy\s+|giúp\s+(?:tôi\s+|mình\s+)?|vui\s+lòng\s+)?(?:thiết\s+kế|dựng|vẽ|tạo)\s+"
    r"(?:một|1|chiếc|quả|bình|cốc|ly|ghế|bàn|hộp|bộ)\b)",
    re.I,
)


def is_revision_request(text):
    """True when the message explicitly asks to revise/recalculate/redesign the existing assembly spec & plan."""
    s = " ".join(unicodedata.normalize("NFC", str(text or "")).split())
    if not s or command(s):
        return False
    return bool(_REVISION_RE.search(s))


def is_new_design_request(text):
    """True when the user clearly asks to create a brand-new standalone object/file/scene rather than editing the active part."""
    s = " ".join(unicodedata.normalize("NFC", str(text or "")).split())
    if not s or command(s) or is_revision_request(s) or "@" in s:
        return False
    if re.match(r"^/new\b", s, re.I):
        return True
    low = s.lower()
    if _COMPARATIVE_EDIT_RE.search(low) and not re.search(r"\bmới\b", low):
        return False
    return bool(_NEW_EXPLICIT_RE.search(low))
