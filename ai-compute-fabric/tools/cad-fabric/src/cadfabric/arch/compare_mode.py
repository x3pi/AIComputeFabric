"""Machine-vs-person comparison tooling (W2). It never scores: it hides the source, locks the rubric before anyone scores,
records WHO scored (name + certificate), and tabulates only what people entered. Anything missing stays CHUA_KIEM.
Output made from synthetic packages must be built with trial=True: every file then carries the label 'DU LIEU THU LUONG, KHONG PHAI SO LIEU NGUOI'."""
import csv
import datetime
import hashlib
import json
import os
import random
import re
import shutil

TRIAL_LABEL = "DỮ LIỆU THỬ LUỒNG, KHÔNG PHẢI SỐ LIỆU NGƯỜI"
TELLTALE = re.compile(rb"cadfabric|claude|anthropic|ifcopenshell|cadquery|blender|build123d|qwen|llama", re.I)
NAME_TELLTALE = re.compile(r"cadfabric|claude|machine|may_|ai_|auto|rev\d|\bifc\b|generated", re.I)
CHUA_KIEM = "CHƯA KIỂM"


def load_rubric(path: str = None) -> dict:
    p = path or os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "arch_libraries", "compare", "rubric.json")
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def rubric_sha(rubric: dict) -> str:
    return hashlib.sha256(json.dumps(rubric, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()


def _files(d: str) -> list:
    out = []
    for r, _ds, fs in os.walk(d):
        out += [os.path.join(r, f) for f in sorted(fs) if not f.startswith(".")]
    return sorted(out)


def blind_pack(machine_dir: str, peer_dir: str, out_dir: str, rubric: dict = None, seed=None, trial: bool = False) -> dict:
    """Copy both packages to out_dir/<code>/NN.ext with random codes, neutral names, one fixed mtime. The sealed key
    (code -> source) goes to out_dir/../<out>.KEY.json, NOT inside the pack handed to the scorer. The rubric hash is locked here."""
    rubric = rubric or load_rubric()
    rng = random.Random(seed)
    codes = ["P" + "".join(rng.choice("ABCDEFGHJKMNPQRSTUVWXYZ23456789") for _ in range(5)) for _ in range(2)]
    while codes[0] == codes[1]:
        codes[1] = "P" + "".join(rng.choice("ABCDEFGHJKMNPQRSTUVWXYZ23456789") for _ in range(5))
    srcs = [("machine", machine_dir), ("person", peer_dir)]
    rng.shuffle(srcs)
    if os.path.isdir(out_dir):
        shutil.rmtree(out_dir)
    key = {}
    stamp = 1767225600                                              # fixed mtime (2026-01-01) so file times tell nothing
    for code, (who, d) in zip(codes, srcs):
        os.makedirs(os.path.join(out_dir, code))
        key[code] = who
        for i, f in enumerate(_files(d), 1):
            dst = os.path.join(out_dir, code, "%02d%s" % (i, os.path.splitext(f)[1].lower()))
            shutil.copyfile(f, dst)
            os.utime(dst, (stamp, stamp))
    lock = {"rubric_sha256": rubric_sha(rubric), "locked_at": datetime.datetime.now().isoformat(timespec="seconds"), "trial": trial}
    with open(os.path.join(out_dir, "rubric.json"), "w", encoding="utf-8") as f:
        json.dump(rubric, f, ensure_ascii=False, indent=1)
    with open(os.path.join(out_dir, "rubric.lock.json"), "w", encoding="utf-8") as f:
        json.dump(lock, f, indent=1)
    keyp = out_dir.rstrip("/\\") + ".KEY.json"
    with open(keyp, "w", encoding="utf-8") as f:
        json.dump({"key": key, "trial": trial, **lock, "warning": "KHÔNG đưa tệp này cho người chấm trước khi chấm xong"}, f, ensure_ascii=False, indent=1)
    if trial:
        for code in codes:
            with open(os.path.join(out_dir, code, "00_NHAN.txt"), "w", encoding="utf-8") as f:
                f.write(TRIAL_LABEL + "\n")
    return {"codes": codes, "key_file": keyp, "rubric_sha256": lock["rubric_sha256"], "trial": trial}


def scan_blind(out_dir: str) -> dict:
    """What could still reveal the source: tool names in file names or bytes (PDF Producer, PNG/EXIF text, DXF headers), size skew.
    Cannot scrub binary metadata: it reports, the person decides."""
    leaks, stats = [], {}
    for code in sorted(d for d in os.listdir(out_dir) if os.path.isdir(os.path.join(out_dir, d))):
        n = tot = 0
        for f in _files(os.path.join(out_dir, code)):
            n += 1
            tot += os.path.getsize(f)
            if NAME_TELLTALE.search(os.path.basename(f)):
                leaks.append({"file": os.path.relpath(f, out_dir), "why": "tên tệp"})
            with open(f, "rb") as fh:
                m = TELLTALE.search(fh.read())
            if m:
                leaks.append({"file": os.path.relpath(f, out_dir), "why": "nội dung chứa %r" % m.group(0).decode("latin-1")})
        stats[code] = {"files": n, "bytes": tot}
    return {"leaks": leaks, "clean": not leaks, "per_pack": stats}


def score_template(out_dir: str, path: str) -> None:
    rb = load_rubric(os.path.join(out_dir, "rubric.json"))
    cols = ["goi", "nguoi_cham", "so_chung_chi"] + [c["id"] for c in rb["criteria"] + rb["extra_fields"]]
    codes = sorted(d for d in os.listdir(out_dir) if os.path.isdir(os.path.join(out_dir, d)))
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(cols)
        for c in codes:
            w.writerow([c] + [""] * (len(cols) - 1))


def record_scores(out_dir: str, path: str, scorer: str, cert_no: str, code: str, values: dict) -> dict:
    """Add one scorer's row. Refused when the rubric changed after lock, or the scorer is anonymous. Values are what the person typed."""
    if not str(scorer or "").strip() or not str(cert_no or "").strip():
        raise ValueError("người chấm phải có họ tên và số chứng chỉ")
    lock = json.load(open(os.path.join(out_dir, "rubric.lock.json"), encoding="utf-8"))
    rb = load_rubric(os.path.join(out_dir, "rubric.json"))
    if rubric_sha(rb) != lock["rubric_sha256"]:
        raise ValueError("biểu mẫu chấm đã bị sửa sau khi khóa: không ghi điểm")
    if not os.path.isdir(os.path.join(out_dir, code)):
        raise ValueError("không có gói %r" % code)
    ids = {c["id"] for c in rb["criteria"] + rb["extra_fields"]}
    bad = set(values) - ids
    if bad:
        raise ValueError("tiêu chí không có trong biểu mẫu: " + ", ".join(sorted(bad)))
    for k, v in values.items():
        try:
            float(v)
        except (TypeError, ValueError):
            raise ValueError("%s phải là số" % k)
    exists = os.path.isfile(path)
    if not exists:
        score_template(out_dir, path)
    rows = list(csv.DictReader(open(path, encoding="utf-8-sig", newline="")))
    cols = list(rows[0].keys()) if rows else ["goi", "nguoi_cham", "so_chung_chi"] + sorted(ids)
    rows = [r for r in rows if r.get("goi") != code or r.get("nguoi_cham")]
    rows.append(dict({c: "" for c in cols}, goi=code, nguoi_cham=str(scorer).strip(), so_chung_chi=str(cert_no).strip(), **{k: str(v) for k, v in values.items()}))
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        w.writerows(rows)
    return {"rows": len(rows)}


def results_table(out_dir: str, key_path: str, scores_path: str, machine_facts: dict = None) -> dict:
    """Unseal after scoring: one row per pack with its source, the people's entries, and machine-side facts (run time, cost, manual
    interventions) only if given. Empty cells are CHUA_KIEM, never filled."""
    key = json.load(open(key_path, encoding="utf-8"))
    rb = load_rubric(os.path.join(out_dir, "rubric.json"))
    rows = list(csv.DictReader(open(scores_path, encoding="utf-8-sig", newline=""))) if os.path.isfile(scores_path) else []
    ids = [c["id"] for c in rb["criteria"] + rb["extra_fields"]]
    table = []
    for code, who in sorted(key["key"].items()):
        mine = [r for r in rows if r.get("goi") == code and r.get("nguoi_cham")]
        row = {"goi": code, "nguon": who, "so_nguoi_cham": len(mine)}
        for i in ids:
            vals = [float(r[i]) for r in mine if str(r.get(i, "")).strip() != ""]
            row[i] = round(sum(vals) / len(vals), 2) if vals else CHUA_KIEM
        for k in ("thoi_gian_chay_phut", "chi_phi_mo_hinh_usd", "so_lan_can_thiep_tay"):
            row[k] = (machine_facts or {}).get(k, CHUA_KIEM) if who == "machine" else "—"
        table.append(row)
    return {"trial": bool(key.get("trial")), "label": TRIAL_LABEL if key.get("trial") else "", "rows": table}


def backlog_csv(defects: list, path: str) -> int:
    """defects: [{pack, ma_loi, mo_ta, muc: 1-3, buoc_lien_quan}] typed by scorers -> CSV ordered by severity then step."""
    rows = sorted(defects, key=lambda d: (int(d.get("muc", 3)), str(d.get("buoc_lien_quan", ""))))
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["thu_tu", "muc", "buoc_lien_quan", "mo_ta", "goi", "ma_loi"])
        for i, d in enumerate(rows, 1):
            w.writerow([i, d.get("muc", 3), d.get("buoc_lien_quan", ""), d.get("mo_ta", ""), d.get("pack", ""), d.get("ma_loi", "")])
    return len(rows)
