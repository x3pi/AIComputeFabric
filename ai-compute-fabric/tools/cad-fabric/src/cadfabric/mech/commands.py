"""Short messages that steer a CAD project instead of describing a design."""
import re, unicodedata

RUN = ("duyệt", "approve", "chạy", "run", "dựng", "build", "duyệt và chạy", "duyệt & dựng")
CONTINUE = ("tiếp tục", "tiếp", "tiếp tục dựng", "dựng tiếp", "làm tiếp", "chạy tiếp", "continue", "resume")
REPLAN = ("lập lại kế hoạch", "lập kế hoạch lại", "replan")
UNDO = ("hoàn tác", "hoàn tác lần sửa", "hoàn tác sửa", "undo")
CANCEL = ("huỷ kế hoạch", "hủy kế hoạch", "bỏ kế hoạch", "cancel plan")
REVIEW = ("tự hoàn thiện", "rà soát", "tự rà soát", "rà soát và hoàn thiện", "review")
_VIDEO_RE = re.compile(r"(?:bạn )?(?:hãy |giúp (?:tôi|mình) )?(?:xuất|tạo|render) (?:lại )?(?:video|animation)"
                       r"(?: (?:mới|blender|luôn|đi|nhé|nha|lại|giúp (?:tôi|mình)|cho (?:tôi|mình|bản mới)|của bản mới|bản mới))*")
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


_VIDEO_HEAD_RE = re.compile(r"(?:bạn )?(?:hãy |giúp (?:tôi|mình) )?(?:xuất|tạo|render|dựng) (?:lại )?(?:video|animation)\b\s*[:,\-–]?\s*(.+)$", re.S | re.I)


def video_words(text):
    """The look asked for in "xuất video <words>" ("xuất video: vỏ trong suốt, mặt cắt dọc"), "" for a plain "xuất video",
    None when the message is not a video request."""
    s = " ".join(unicodedata.normalize("NFC", str(text or "")).lower().split()).rstrip(" .!…,;")
    if _VIDEO_RE.fullmatch(s):
        return ""
    m = _VIDEO_HEAD_RE.match(" ".join(unicodedata.normalize("NFC", str(text or "")).split()))
    if not m or not re.match(r"(?:bạn |hãy |giúp )*(?:xuất|tạo|render|dựng) (?:lại )?(?:video|animation)\b", s):
        return None
    words = re.sub(_POLITE, "", m.group(1).strip().rstrip(" .!…,;"), flags=re.I).strip()
    return words


def same_request(text, request_path):
    """True when `text` is the request saved at `request_path` again (spaces, case and end punctuation aside)."""
    try:
        with open(request_path, encoding="utf-8") as f:
            saved = f.read()
    except (OSError, UnicodeDecodeError):
        return False
    norm = lambda t: " ".join(unicodedata.normalize("NFC", str(t or "")).lower().split()).rstrip(" .!…,;")
    return bool(norm(saved)) and norm(saved) == norm(text)


def command(text):
    """-> "run", "continue", "replan", "undo", "cancel", "review", "video" or "". Only a message that IS the command counts: "tiếp tục nhưng đổi cửa" is not one."""
    s = " ".join(unicodedata.normalize("NFC", str(text or "")).lower().split())
    s = re.sub(_POLITE, "", re.sub(r"[\s.!…,;]+$", "", s))
    s = re.sub(r"[\s.!…,;]+$", "", s)
    if video_words(text) == "":
        return "video"
    return "run" if s in RUN else "continue" if s in CONTINUE else "replan" if s in REPLAN else "undo" if s in UNDO else "cancel" if s in CANCEL else "review" if s in REVIEW else ""


_COMPARATIVE_EDIT_RE = re.compile(
    r"\b(dày\s+hơn|mỏng\s+hơn|dài\s+hơn|ngắn\s+hơn|rộng\s+hơn|hẹp\s+hơn|cao\s+hơn|thấp\s+hơn|"
    r"to\s+hơn|nhỏ\s+hơn|lớn\s+hơn|cũ|hiện\s+tại|vừa\s+dựng|đang\s+có)\b",
    re.I,
)
_NOT_NEW_RE = re.compile(r"\b(?:đừng|không|chớ|khỏi|ko)\b[^.,;?!]{0,30}\b(?:tạo|dựng|làm|thiết\s+kế|vẽ)\b[^.,;?!]{0,40}\bmới\b")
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
    if _NOT_NEW_RE.search(low):                                    # "đừng tạo bản mới": the opposite of asking for one
        return False
    if _COMPARATIVE_EDIT_RE.search(low) and not re.search(r"\bmới\b", low):
        return False
    return bool(_NEW_EXPLICIT_RE.search(low))
