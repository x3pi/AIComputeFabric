"""Permit pack: assemble what the revision already has into a numbered folder + index, and say plainly what is missing or waiting for a person.

The checklist is DATA (arch_libraries/norms_materials/permit_requirements.json, overridable per office/design). This module only
maps checklist items to files, owner data needs and signatures. It never writes a form, never signs, and the index is stamped DRAFT.
Statuses per item: co_san | co_san_gia_dinh (file exists but rests on unsupplied/unverified owner data) | thieu | cho_nguoi_dung (needs a document only the owner can supply) | cho_ky (file exists, signature missing).
"""
import csv
import glob
import hashlib
import json
import os
import shutil


def _sha8(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()[:8]


def _match(base, patterns):
    out = []
    for pat in patterns or []:
        for p in sorted(glob.glob(os.path.join(base, pat))):
            if os.path.isfile(p) and p not in out:
                out.append(p)
    return out


def assess(pd: str, rev: str, rules: dict, needs: list, approvals: dict, spec_sha: str, signers: dict) -> dict:
    rd = os.path.join(os.path.abspath(pd), "revisions", rev)
    ud = os.path.join(os.path.abspath(pd), rules.get("user_docs_dir", "inputs/data/permit_docs"))
    nstat = {n["id"]: n for n in needs}
    items = []
    for it in rules["items"]:
        files = _match(rd, it.get("files"))
        ufiles = _match(ud, it.get("user_files"))
        role = it.get("sign")
        a = (approvals or {}).get(role) or {}
        signed = bool(a) and a.get("spec_sha256") == spec_sha
        stale = bool(a) and not signed
        need = nstat.get(it.get("need")) if it.get("need") else None
        notes = [it["note"]] if it.get("note") else []
        if it["kind"] == "user_form":
            status = "co_san" if ufiles else "cho_nguoi_dung"
            if not ufiles:
                notes.append("đặt tệp vào %s (tên bắt đầu: %s)" % (rules.get("user_docs_dir"), ", ".join(it.get("user_files") or [])))
        else:
            status = "co_san" if files else "thieu"
            if need and need.get("status") not in ("du", None):
                if status == "co_san":
                    status = "co_san_gia_dinh"          # the file exists but rests on data the owner has not supplied/verified
                notes.append("dữ liệu đầu vào '%s' đang %s: %s" % (need["id"], need["status"], need.get("detail") or ""))
            if it["kind"] == "engineer" and files:
                try:
                    with open(files[0], encoding="utf-8") as ff:
                        st = json.load(ff).get("status")
                except (OSError, ValueError):
                    st = None
                if st != "khop":
                    status = "cho_nguoi_dung"; notes.append("bản đối chiếu kết cấu: %s" % (st or "không đọc được"))
        if role and status in ("co_san", "co_san_gia_dinh"):
            if not signed:
                status = "cho_ky" if status == "co_san" else status
                notes.append(("chữ ký cũ không còn khớp thiết kế hiện tại (%s)" % role) if stale else "chưa có người ký vai %s trên thiết kế này" % role)
        items.append({"id": it["id"], "label": it["label"], "kind": it["kind"], "status": status, "files": [os.path.relpath(p, os.path.abspath(pd)) for p in files + ufiles],
                      "sign_role": role, "signer": (a.get("approver_name") if signed else None), "notes": notes})
    c = {}
    for i in items:
        c[i["status"]] = c.get(i["status"], 0) + 1
    local = nstat.get("permit_local")
    local_ok = bool(local) and local.get("status") == "du"   # absent need counts as NOT matched: never "ready" on the generic checklist
    ready = all(i["status"] == "co_san" for i in items) and local_ok
    return {"local_procedure_matched": local_ok, "local_procedure_detail": (local or {}).get("detail", "không có mục permit_local"),
            **{"schema": "cadfabric.permit_pack.v1", "revision": rev, "spec_sha256": spec_sha, "stamp": "BẢN NHÁP: không phải hồ sơ nộp cho tới khi người có thẩm quyền rà soát và ký",
            "checklist_status": rules.get("status"), "disclaimer": rules.get("disclaimer"), "counts": c, "ready_to_submit": ready, "items": items}}


def build(pd: str, rev: str, report: dict, out_dir: str) -> dict:
    """Copy available files into out_dir/NN_<item id>/ and write INDEX.md + index.csv. Returns {"copied", "bytes"}."""
    if os.path.isdir(out_dir):
        shutil.rmtree(out_dir)
    os.makedirs(out_dir)
    n = tot = 0
    rows = []
    for k, it in enumerate(report["items"], 1):
        for rel in it["files"]:
            src = os.path.join(os.path.abspath(pd), rel)
            dst_dir = os.path.join(out_dir, "%02d_%s" % (k, it["id"]))
            os.makedirs(dst_dir, exist_ok=True)
            dst = os.path.join(dst_dir, os.path.basename(src))
            shutil.copy2(src, dst); n += 1; tot += os.path.getsize(dst)
            rows.append([k, it["id"], rel, _sha8(dst), os.path.getsize(dst)])
    with open(os.path.join(out_dir, "index.csv"), "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f); w.writerow(["stt", "muc", "tep_nguon", "sha256_8", "byte"]); w.writerows(rows)
    lab = {"co_san": "CÓ SẴN", "co_san_gia_dinh": "CÓ NHƯNG DỰA TRÊN GIẢ ĐỊNH", "thieu": "THIẾU", "cho_nguoi_dung": "CHỜ NGƯỜI DÙNG", "cho_ky": "CHỜ KÝ"}
    L = ["# Hồ sơ xin phép — mục lục (%s)" % report["revision"], "", "**%s**" % report["stamp"], "", "Danh mục: %s. %s" % (report["checklist_status"], report.get("disclaimer") or ""),
         "Vân tay thiết kế (spec sha256): `%s`" % report["spec_sha256"][:16], "", "| # | Mục | Trạng thái | Tệp | Ghi chú |", "|---|---|---|---|---|"]
    for k, it in enumerate(report["items"], 1):
        L.append("| %d | %s | **%s** | %s | %s |" % (k, it["label"], lab.get(it["status"], it["status"]), "<br>".join("`%s`" % os.path.basename(x) for x in it["files"]) or "—", "<br>".join(it["notes"]) or ""))
    L += ["", "Tổng: " + ", ".join("%s %d" % (lab.get(s, s), v) for s, v in sorted(report["counts"].items())), "Sẵn sàng nộp: **%s**" % ("CÓ" if report["ready_to_submit"] else "CHƯA"),
          "Đối chiếu thủ tục địa phương: **%s** — %s" % ("ĐÃ" if report.get("local_procedure_matched") else "CHƯA", report.get("local_procedure_detail", ""))]
    with open(os.path.join(out_dir, "INDEX.md"), "w", encoding="utf-8") as idxf:
        idxf.write("\n".join(L) + "\n")
    return {"copied": n, "bytes": tot}
