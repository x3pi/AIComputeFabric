"""What a person gives the flow: the brief (inputs/brief.txt) and the reference pictures (inputs/*.jpg|png|webp).

Rules kept deliberately small:
  - every change keeps the previous version in inputs/.history/ (the last HISTORY_KEEP of each name), so "undo" is one call;
  - writes are atomic (temp file + rename) and only ever inside <project>/inputs/;
  - a picture is accepted only if its first bytes really are JPEG / PNG / WebP and it is at most IMAGE_MAX_BYTES;
  - `state()` also says whether the brief is newer than the last "Đối chiếu đề bài" result, so the page can offer one button.
"""
import os
import re
import shutil
import time

BRIEF = "brief.txt"
BRIEF_MAX_CHARS = 20000
IMAGE_MAX_BYTES = 5_000_000
HISTORY_KEEP = 20
_IMG_EXT = (".jpg", ".jpeg", ".png", ".webp")
_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,80}$")
MATRIX = os.path.join("reports", "requirement_matrix.json")


def _inputs(project_dir: str) -> str:
    d = os.path.join(os.path.abspath(project_dir), "inputs")
    os.makedirs(d, exist_ok=True)
    return d


def _history(project_dir: str) -> str:
    d = os.path.join(_inputs(project_dir), ".history")
    os.makedirs(d, exist_ok=True)
    return d


def _stash(project_dir: str, name: str) -> None:
    """Copy the current <name> into .history/<ts>__<name> and drop the oldest beyond HISTORY_KEEP."""
    src = os.path.join(_inputs(project_dir), name)
    if not os.path.isfile(src):
        return
    h = _history(project_dir)
    stamp = time.time_ns()
    dst = os.path.join(h, "%d__%s" % (stamp, name))
    while os.path.exists(dst):                               # two changes in the same instant must not overwrite each other
        stamp += 1
        dst = os.path.join(h, "%d__%s" % (stamp, name))
    shutil.copy2(src, dst)
    mine = sorted(f for f in os.listdir(h) if f.endswith("__" + name))
    for old in mine[:-HISTORY_KEEP]:
        try:
            os.remove(os.path.join(h, old))
        except OSError:
            pass


def _atomic_write(path: str, data: bytes) -> None:
    tmp = path + ".tmp"
    with open(tmp, "wb") as f:
        f.write(data)
    os.replace(tmp, path)


def _newest_matrix(project_dir: str) -> float:
    best = 0.0
    rev_root = os.path.join(os.path.abspath(project_dir), "revisions")
    if os.path.isdir(rev_root):
        for r in os.listdir(rev_root):
            p = os.path.join(rev_root, r, MATRIX)
            if os.path.isfile(p):
                best = max(best, os.path.getmtime(p))
    return best


def _images(project_dir: str) -> list:
    d = _inputs(project_dir)
    out = []
    for n in sorted(os.listdir(d)):
        p = os.path.join(d, n)
        if os.path.isfile(p) and n.lower().endswith(_IMG_EXT):
            out.append({"name": n, "size": os.path.getsize(p), "mtime": os.path.getmtime(p)})
    return out


def state(project_dir: str) -> dict:
    d = _inputs(project_dir)
    bp = os.path.join(d, BRIEF)
    text, mt = "", None
    if os.path.isfile(bp):
        with open(bp, encoding="utf-8", errors="replace") as f:
            text = f.read()
        mt = os.path.getmtime(bp)
    h = _history(project_dir)
    mx = _newest_matrix(project_dir)
    return {"brief": text, "brief_mtime": mt, "brief_chars": len(text), "max_chars": BRIEF_MAX_CHARS,
            "can_undo": any(f.endswith("__" + BRIEF) for f in os.listdir(h)),
            "images": _images(project_dir), "image_max_bytes": IMAGE_MAX_BYTES,
            "matrix_mtime": mx or None, "needs_recheck": bool(mt and mx and mt > mx + 1)}


def save_brief(project_dir: str, text: str) -> dict:
    text = str(text if text is not None else "").replace("\r\n", "\n")
    if len(text) > BRIEF_MAX_CHARS:
        raise ValueError("đề bài dài quá %d ký tự" % BRIEF_MAX_CHARS)
    if not text.strip():
        raise ValueError("đề bài đang trống: không lưu (muốn bỏ, dùng Hoàn tác để quay lại bản trước)")
    bp = os.path.join(_inputs(project_dir), BRIEF)
    if os.path.isfile(bp):
        with open(bp, encoding="utf-8", errors="replace") as f:
            if f.read().replace("\r\n", "\n") == text:
                return state(project_dir)                    # nothing changed: no new history entry
        _stash(project_dir, BRIEF)
    _atomic_write(bp, text.encode("utf-8"))
    return state(project_dir)


def undo_brief(project_dir: str) -> dict:
    h = _history(project_dir)
    mine = sorted(f for f in os.listdir(h) if f.endswith("__" + BRIEF))
    if not mine:
        raise ValueError("không có bản trước để quay lại")
    last = os.path.join(h, mine[-1])
    with open(last, "rb") as f:
        prev = f.read()
    when = os.path.getmtime(last)                            # the history copy keeps the time that text was written
    _stash(project_dir, BRIEF)                               # so the undo itself can be undone
    bp = os.path.join(_inputs(project_dir), BRIEF)
    _atomic_write(bp, prev)
    os.utime(bp, (when, when))                               # same text, same time: "brief changed since the last check" goes away too
    os.remove(last)
    return state(project_dir)


def _sniff(data: bytes) -> str:
    if data[:3] == b"\xff\xd8\xff":
        return ".jpg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return ".png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return ".webp"
    return ""


def save_image(project_dir: str, name: str, data: bytes) -> dict:
    if len(data) > IMAGE_MAX_BYTES:
        raise ValueError("ảnh lớn quá (tối đa %d MB)" % (IMAGE_MAX_BYTES // 1_000_000))
    kind = _sniff(data)
    if not kind:
        raise ValueError("chỉ nhận ảnh JPG, PNG hoặc WebP")
    name = os.path.basename(str(name or "")).strip()
    stem = os.path.splitext(name)[0] or "anh_mau"
    name = re.sub(r"[^A-Za-z0-9._-]", "_", stem)[:60].strip("._-") or "anh_mau"
    name += kind
    if not _NAME.match(name):
        raise ValueError("tên tệp ảnh không hợp lệ")
    p = os.path.join(_inputs(project_dir), name)
    if os.path.isfile(p):
        _stash(project_dir, name)
    _atomic_write(p, data)
    return state(project_dir)


def delete_image(project_dir: str, name: str) -> dict:
    name = os.path.basename(str(name or ""))
    if not _NAME.match(name) or not name.lower().endswith(_IMG_EXT):
        raise ValueError("tên ảnh không hợp lệ")
    p = os.path.join(_inputs(project_dir), name)
    if os.path.isfile(p):
        os.remove(p)
    return state(project_dir)


def image_bytes(project_dir: str, name: str) -> tuple:
    name = os.path.basename(str(name or ""))
    if not _NAME.match(name) or not name.lower().endswith(_IMG_EXT):
        raise ValueError("tên ảnh không hợp lệ")
    p = os.path.join(_inputs(project_dir), name)
    if not os.path.isfile(p):
        raise ValueError("không có ảnh này")
    with open(p, "rb") as f:
        data = f.read()
    return data, {".jpg": "image/jpeg", ".png": "image/png", ".webp": "image/webp"}[_sniff(data) or ".jpg"]
