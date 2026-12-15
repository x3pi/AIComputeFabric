"""A working folder the user chooses. The model and the advisors get READ access to text files inside it, nothing else.
Every path is relative to the folder and is resolved with realpath, so `..`, absolute paths and symlinks that point outside are refused.
Secrets are never readable (keys, .env, certificates, ssh/git folders). The only thing written is a new .step file, never over an existing one."""
import fnmatch, os, re

TEXT_EXT = {".txt", ".md", ".csv", ".tsv", ".json", ".yaml", ".yml", ".xml", ".ini", ".cfg", ".toml", ".log", ".py", ".dxf", ".step", ".stp", ".iges", ".igs", ".svg", ".html",
            ".htm", ".sql", ".js", ".ts", ".c", ".h", ".cpp", ".rst", ".tex", ".nc", ".gcode", ".scad", ".obj", ".stl"}
DENY_NAMES = ("*.pem", "*.key", "*.p12", "*.pfx", "*.crt", "*.cer", "id_rsa*", "id_ed25519*", ".env*", "key*.txt", "*secret*", "*password*", "*credential*", "*.kdbx", "*.sqlite", "*.db")
DENY_DIRS = {".git", ".ssh", ".gnupg", ".aws", ".config", "node_modules", "__pycache__", ".venv", "venv"}
IMAGE_EXT = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif", ".webp": "image/webp", ".bmp": "image/bmp", ".svg": "image/svg+xml"}
VIDEO_EXT = {".mp4": "video/mp4", ".webm": "video/webm"}
STEP_EXT = {".step", ".stp"}
STL_EXT = {".stl"}
TMF_EXT = {".3mf"}
GLB_EXT = {".glb"}
BLEND_EXT = {".blend"}
PDF_EXT = {".pdf"}
ZIP_EXT = {".zip"}
IFC_EXT = {".ifc"}
XLSX_EXT = {".xlsx"}
MAX_IMAGE = 32_000_000
MAX_VIDEO = 40_000_000
MAX_STEP = 200_000_000                      # 3D view; measured: a 201 MB assembly converts in about 30 s with 1.6 GB of memory
MAX_STEP_DRAWING = 20_000_000              # the 2D line drawing is far bigger than the file it comes from (45 MB of STEP gave 55 MB of SVG)
MAX_STL = 60_000_000
MAX_3MF = 60_000_000
MAX_GLB = 40_000_000
MAX_BLEND = 60_000_000
MAX_PDF = 30_000_000
MAX_ZIP = 80_000_000
MAX_READ = 60_000
MAX_LIST = 400
MAX_ATTACH_TOTAL = 90_000
MAX_ATTACH = 40                                   # files of one message: picked in the project (a whole folder counts file by file) and dropped
DROP_DOC_EXT = {".pdf", ".docx"}                # dropped into the chat: arrive as the text already taken out of them
MAX_DROP_BYTES = 80_000_000
_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 _.\-]{0,80}$")


def check_folder(path):
    """-> (clean absolute path, error). The folder itself must exist; it is stored as typed by the user (absolute)."""
    p = str(path or "").strip()
    if not p:
        return "", ""
    if len(p) > 400 or re.search(r"[\x00\r\n]", p):
        return None, "folder path is not valid"
    p = os.path.abspath(os.path.expanduser(p))
    if not os.path.isdir(p):
        return None, "folder does not exist: " + p
    if p in (os.path.abspath(os.sep), os.path.expanduser("~")) or (os.name == "nt" and re.match(r"^[A-Za-z]:\\?$", p)):
        return None, "choose a project folder, not a drive root or your whole home folder"
    return p, ""


def _denied(rel_parts):
    for part in rel_parts:
        low = part.lower()
        if low in DENY_DIRS:
            return True
        if any(fnmatch.fnmatch(low, pat) for pat in DENY_NAMES):
            return True
    return False


def resolve(root, rel):
    """-> (absolute real path, error). Never leaves `root`."""
    if not root:
        return None, "no working folder is set (choose one in Settings)"
    rel = str(rel or "").replace("\\", "/").strip("/")
    if re.search(r"[\x00\r\n]", rel) or re.match(r"^[A-Za-z]:", rel) or rel.startswith("~"):
        return None, "path must be relative to the working folder"
    parts = [x for x in rel.split("/") if x not in ("", ".")]
    if ".." in parts:
        return None, "path must stay inside the working folder"
    if _denied(parts):
        return None, "that file is protected and cannot be read"
    base = os.path.realpath(root)
    full = os.path.realpath(os.path.join(base, *parts))
    if full != base and not full.startswith(base + os.sep):
        return None, "path must stay inside the working folder"
    return full, ""


DOWNLOAD_KINDS = ("step", "stl", "3mf", "glb", "blend", "zip", "pdf", "ifc", "xlsx")  # CAD/BIM & handover deliverable files the browser may download


def kind_of(name):
    """How the file can be viewed: 'step' (drawn), 'stl', '3mf', 'glb', 'blend', 'pdf', 'zip', 'ifc', 'xlsx', 'image', 'video', 'text', or None."""
    e = os.path.splitext(name)[1].lower()
    return "step" if e in STEP_EXT else "stl" if e in STL_EXT else "3mf" if e in TMF_EXT else "glb" if e in GLB_EXT else "blend" if e in BLEND_EXT else "pdf" if e in PDF_EXT else "zip" if e in ZIP_EXT else "ifc" if e in IFC_EXT else "xlsx" if e in XLSX_EXT else "image" if e in IMAGE_EXT else "video" if e in VIDEO_EXT else "text" if e in TEXT_EXT else None


def binary_file(root, rel, kind):
    """-> (absolute path, mime, error) for an image, video, pdf, zip, stl, 3mf, glb, blend, or STEP file inside the folder, size-capped."""
    full, err = resolve(root, rel)
    if err:
        return None, None, err
    e = os.path.splitext(full)[1].lower()
    ok_ext = ((kind == "image" and e in IMAGE_EXT) or (kind == "video" and e in VIDEO_EXT) or (kind == "step" and e in STEP_EXT)
              or (kind == "pdf" and e in PDF_EXT) or (kind == "zip" and e in ZIP_EXT)
              or (kind == "stl" and e in STL_EXT) or (kind == "3mf" and e in TMF_EXT) or (kind == "glb" and e in GLB_EXT) or (kind == "blend" and e in BLEND_EXT))
    if not os.path.isfile(full) or not ok_ext:
        return None, None, "no such %s file: %s" % (kind, rel)
    try:
        cap = {"video": MAX_VIDEO, "image": MAX_IMAGE, "pdf": MAX_PDF, "zip": MAX_ZIP, "stl": MAX_STL, "3mf": MAX_3MF, "glb": MAX_GLB, "blend": MAX_BLEND}.get(kind, MAX_STEP)
        size = os.path.getsize(full)
        if size > cap:
            return None, None, "tệp quá lớn để xem trước (%.1f MB, tối đa %.0f MB)" % (size / 1e6, cap / 1e6)
    except OSError as ex:
        return None, None, str(ex)[:120]
    mime = (VIDEO_EXT.get(e) if kind == "video" else IMAGE_EXT.get(e) if kind == "image"
            else "application/pdf" if kind == "pdf" else "application/zip" if kind == "zip"
            else "model/stl" if kind == "stl" else "model/3mf" if kind == "3mf" else "model/gltf-binary" if kind == "glb" else "application/octet-stream")
    return full, mime, ""


def listing(root, rel=""):
    """-> ({path, entries:[{name, dir, size}], truncated}, error). One level; folders first."""
    full, err = resolve(root, rel)
    if err:
        return None, err
    if not os.path.isdir(full):
        return None, "not a folder: " + str(rel)
    rows = []
    try:
        names = sorted(os.listdir(full), key=lambda n: (not os.path.isdir(os.path.join(full, n)), n.lower()))
    except OSError as e:
        return None, str(e)[:120]
    base = os.path.realpath(root)
    for n in names:
        if n.startswith(".") or _denied([n]):
            continue
        p = os.path.realpath(os.path.join(full, n))
        if p != base and not p.startswith(base + os.sep):
            continue                                                            # a link that points outside is simply not shown
        d = os.path.isdir(p)
        try:
            size = None if d else os.path.getsize(p)
        except OSError:
            continue
        rows.append({"name": n, "dir": d, "size": size, "text": (not d) and os.path.splitext(n)[1].lower() in TEXT_EXT, "kind": None if d else kind_of(n)})
    return {"path": str(rel or "").replace("\\", "/").strip("/"), "entries": rows[:MAX_LIST], "truncated": len(rows) > MAX_LIST}, ""


def read_text(root, rel, limit=MAX_READ):
    """-> (text, error). Only known text types; large files are cut and say so."""
    full, err = resolve(root, rel)
    if err:
        return None, err
    if not os.path.isfile(full):
        return None, "no such file: " + str(rel)
    if os.path.splitext(full)[1].lower() not in TEXT_EXT:
        return None, "only text files can be read (%s)" % ", ".join(sorted(TEXT_EXT)[:12]) + ", ..."
    try:
        with open(full, "rb") as f:
            raw = f.read(limit + 1)
    except OSError as e:
        return None, str(e)[:120]
    if b"\x00" in raw[:4096]:
        return None, "this file is binary"
    cut = len(raw) > limit
    text = raw[:limit].decode("utf-8", errors="replace")
    return text + ("\n[... cut at %d bytes ...]" % limit if cut else ""), ""


def _note_use(report, name, text, sent, rest=None):
    """For the caller that tells the person what was sent: `rest` is the part that did not fit (empty when pieces were picked by relevance)."""
    if report is not None:
        report.append({"name": name, "chars": len(text), "sent": sent, "rest": text[sent:] if rest is None else rest})


def attachments(root, rels, query="", per_file=MAX_READ, total=MAX_ATTACH_TOTAL, report=None):
    """Turn selected files (text, PDF, Word .docx) into one text block for the prompt. -> (block, files used, error)."""
    out, used, left = [], [], total
    for rel in rels or []:
        ext = os.path.splitext(str(rel))[1].lower()
        name = str(rel).replace("\\", "/")
        cap = min(per_file, max(left, 0))
        if ext in (".pdf", ".docx"):
            try:
                from . import docqa
                text, info, note = docqa.extract(root, rel)
            except ImportError:
                text, info, note = None, "", "document parser not included in standalone arch backend"
            if text is None:
                return "", [], "%s: %s" % (rel, note or "cannot read document")
            meta = ", ".join(x for x in (info, note) if x)
            hdr = name + ((" [" + meta + "]") if meta else "")
        else:
            text, err = read_text(root, rel, limit=1_200_000)
            if err:
                return "", [], "%s: %s" % (rel, err)
            hdr = name
        take, rest = text, None
        if len(text) > cap:
            if query and ext in (".pdf", ".docx") and cap:
                try:
                    from . import docqa
                    take, rest = docqa.fit_document(text, query, cap), ""
                except ImportError:
                    take = text[:cap] + "\n[... cut here: only the first %d characters of this file are included ...]" % cap
            else:
                take = text[:cap] + "\n[... cut here: only the first %d characters of this file are included ...]" % cap
        _note_use(report, name, text, min(len(text), len(take) if rest == "" else cap), rest)
        if not cap:
            continue
        out.append("----- FILE: %s -----\n%s" % (hdr, take))
        used.append(name)
        left -= min(len(take), cap)
    return ("\n\n".join(out) if out else ""), used, ""


def search(root, needle, rel="", max_hits=30):
    """Case-insensitive substring search in text files. -> (lines, error)."""
    full, err = resolve(root, rel)
    if err:
        return None, err
    needle = str(needle or "").strip().lower()
    if len(needle) < 2:
        return None, "search text is too short"
    base, hits, scanned = os.path.realpath(root), [], 0
    for d, dirs, files in os.walk(full):
        dirs[:] = [x for x in dirs if not x.startswith(".") and not _denied([x])]
        for n in sorted(files):
            if n.startswith(".") or _denied([n]) or os.path.splitext(n)[1].lower() not in TEXT_EXT:
                continue
            p = os.path.realpath(os.path.join(d, n))
            if not p.startswith(base + os.sep):
                continue
            scanned += 1
            if scanned > 500:
                return hits, ""
            try:
                with open(p, encoding="utf-8", errors="replace") as f:
                    for i, line in enumerate(f, 1):
                        if needle in line.lower():
                            hits.append("%s:%d: %s" % (os.path.relpath(p, base).replace("\\", "/"), i, line.strip()[:200]))
                            if len(hits) >= max_hits:
                                return hits, ""
            except OSError:
                continue
    return hits, ""


def uploads(items, query="", per_file=MAX_READ, total=MAX_ATTACH_TOTAL, report=None):
    """Files dropped into the chat (name + text, no path on disk). -> (block, names, error). Same limits as attachments."""
    if not isinstance(items, list) or len(items) > 8:
        return "", [], "at most 8 dropped files"
    out, names, left = [], [], total
    for it in items:
        name = os.path.basename(str((it or {}).get("name", "")).replace("\\", "/")) if isinstance(it, dict) else ""
        text = it.get("text") if isinstance(it, dict) else None
        if not name or len(name) > 120 or re.search(r"[\x00\r\n]", name) or not isinstance(text, str):
            return "", [], "bad dropped file"
        if os.path.splitext(name)[1].lower() not in TEXT_EXT | DROP_DOC_EXT:
            return "", [], "%s: only text, PDF and Word files can be dropped" % name
        if _denied([name]):
            return "", [], "%s: that file is protected" % name
        if "\x00" in text[:4096]:
            return "", [], "%s: this file is binary" % name
        limit = min(per_file, max(left, 0))
        whole, rest = text, None
        if len(text) > limit:
            if query and limit and os.path.splitext(name)[1].lower() in DROP_DOC_EXT:
                try:
                    from . import docqa
                    text, rest = docqa.fit_document(text, query, limit), ""
                except ImportError:
                    text = text[:limit] + "\n[... cut here: only the first %d characters of this file are included ...]" % limit
            else:
                text = text[:limit] + "\n[... cut here: only the first %d characters of this file are included ...]" % limit
        _note_use(report, name, whole, min(len(whole), len(text) if rest == "" else limit), rest)
        out.append("----- FILE (dropped): %s -----\n%s" % (name, text)); names.append(name); left -= min(len(text), limit)
    return "\n\n".join(out), names, ""


IMG_MAGIC = {"image/png": b"\x89PNG", "image/jpeg": b"\xff\xd8\xff", "image/gif": b"GIF8", "image/webp": b"RIFF"}
MAX_SEND_IMAGES, MAX_SEND_IMAGE_BYTES = 3, 1_500_000


def images(items):
    """Pictures sent with a message ({name, mime, data=base64}). Checked by size, type and magic bytes. -> (list of {name, mime, data}, error)."""
    import base64, binascii
    if not isinstance(items, list) or len(items) > MAX_SEND_IMAGES:
        return [], "at most %d pictures" % MAX_SEND_IMAGES
    out = []
    for it in items:
        if not isinstance(it, dict):
            return [], "bad picture"
        name = os.path.basename(str(it.get("name", "")).replace("\\", "/"))[:120]
        mime, data = it.get("mime"), it.get("data")
        if mime not in IMG_MAGIC or not isinstance(data, str) or not name or re.search(r"[\x00\r\n]", name):
            return [], "%s: only png, jpg, gif or webp pictures" % (name or "?")
        try:
            raw = base64.b64decode(data, validate=True)
        except (binascii.Error, ValueError):
            return [], "%s: not a valid picture" % name
        if len(raw) > MAX_SEND_IMAGE_BYTES:
            return [], "%s: larger than %d KB" % (name, MAX_SEND_IMAGE_BYTES // 1000)
        if not raw.startswith(IMG_MAGIC[mime]):
            return [], "%s: the file is not really %s" % (name, mime)
        out.append({"name": name, "mime": mime, "data": data})
    return out, ""


def new_step_path(root, name):
    """A fresh path for a STEP export inside the folder (never an existing file). -> (path, error)."""
    n = str(name or "part").strip()
    n = re.sub(r"\.(step|stp)$", "", n, flags=re.I)
    if not _NAME.match(n):
        return None, "file name may only use letters, digits, space, - _ ."
    base = os.path.realpath(root or "")
    if not root or not os.path.isdir(base):
        return None, "no working folder is set (choose one in Settings)"
    for i in range(0, 100):
        p = os.path.join(base, n + ("" if i == 0 else "-%d" % i) + ".step")
        if not os.path.exists(p):
            return p, ""
    return None, "too many files with that name"
