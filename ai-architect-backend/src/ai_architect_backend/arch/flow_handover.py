"""Clean handover package (what a reader of the design gets) and the assumption register. Split out of dashboard.py."""
import datetime
import glob
import json
import os
import re
import shutil

from . import engine as E
from .flow_io import _read_json


def _D():
    """dashboard, imported late (it imports this module); keeps `dashboard.asset_slots` the one place to look and patch."""
    from . import dashboard
    return dashboard

# What a reader of the design gets: the newest drawings, cost, BIM model and FINAL renders only. No quick check renders,
# no intermediate passes, no Blender/web working files. (12-09: the full zips mixed in 8 old block renders and 360 MB of
# working files.) Sources are files of this revision; missing ones are skipped and listed in the readme.
CLEAN_ITEMS = [
    ("drawings/Ho_So_Tron_Bo_A3.pdf", "01_Ban_Ve/Ho_So_Tron_Bo_A3.pdf"),
    ("drawings/Ho_So_Ban_Ve_Kien_Truc_A3.pdf", "01_Ban_Ve/Ban_Ve_Kien_Truc_A3.pdf"),
    ("drawings/Ho_So_Ban_Ve_Dien_Nuoc_MEP_A3.pdf", "01_Ban_Ve/Ho_So_Ban_Ve_Dien_Nuoc_MEP_A3.pdf"),
    ("drawings/Ho_So_Ban_Ve_Ket_Cau_A3.pdf", "01_Ban_Ve/Ho_So_Ban_Ve_Ket_Cau_A3.pdf"),
    ("drawings/*.dxf", "02_Ban_Ve_AutoCAD_DXF/"),
    ("cost/boq.xlsx", "03_Du_Toan/Du_Toan_BOQ.xlsx"),
    ("cost/bbs.csv", "03_Du_Toan/Bang_Thong_Ke_Cot_Thep_BBS.csv"),
    ("cost/Ho_So_Du_Toan_A3.pdf", "03_Du_Toan/Ho_So_Du_Toan_A3.pdf"),
    ("cost/estimate.pdf", "03_Du_Toan/Du_Toan_Tom_Tat.pdf"),
    ("cost/bom_procurement.csv", "03_Du_Toan/Danh_Muc_Vat_Tu_Mua_Sam.csv"),
    ("cost/COBie_Handover.xlsx", "05_Mo_Hinh_BIM/COBie_Handover.xlsx"),
    ("sovereign_studio/renders/00_showcase_6cam.png", "04_Anh_Phoi_Canh/00_showcase_6cam.png"),
    ("sovereign_studio/renders/sovereign_progression_strip.png", "04_Anh_Phoi_Canh/sovereign_progression_strip.png"),
    ("sovereign_studio/renders/final_*.png", "04_Anh_Phoi_Canh/"),
    ("sovereign_studio/renders/0*.png", "04_Anh_Phoi_Canh/"),
    ("archviz/renders/final/*.png", "04_Anh_Phoi_Canh/"),
    ("archviz/panorama/*", "04_Anh_Phoi_Canh/360/"),
    ("archviz/video/*.mp4", "04_Anh_Phoi_Canh/Video/"),
    ("build/design.ifc", "05_Mo_Hinh_BIM/Mo_Hinh_BIM.ifc"),
    ("sovereign_studio/sovereign_scene.glb", "05_Mo_Hinh_BIM/sovereign_scene.glb"),
    ("sovereign_studio/scene.blend", "05_Mo_Hinh_BIM/scene.blend"),
    ("build/QA_Issues.bcfzip", "06_Bao_Cao/QA_Issues.bcfzip"),
    ("cost/Thuyet_Minh_Ky_Thuat_va_Submittal.pdf", "06_Bao_Cao/Thuyet_Minh_Ky_Thuat_va_Submittal.pdf"),
    ("build/structure_handoff/*", "06_Bao_Cao/Ho_So_Chuyen_KS_Ket_Cau/"),
    ("build/Bao_Cao_Tham_Dinh_8_Buoc_Kien_Truc.md", "06_Bao_Cao/Bao_Cao_Tham_Dinh_8_Buoc.md"),
    ("archviz/reports/qa_report.md", "06_Bao_Cao/Kiem_Tra_Chat_Luong_Anh.md"),
    ("archviz/reports/So_Thieu_Mau_3D.md", "06_Bao_Cao/Danh_Sach_Mon_Con_Thieu_Mau_3D.md"),
    ("archviz/assets/THIRD_PARTY_LICENSES.md", "06_Bao_Cao/Giay_Phep_Mau_3D.md"),
]


def _gate_line(path: str, label: str) -> str:
    d = _read_json(path, None)
    if not isinstance(d, dict):
        return f"  - {label}: chưa chạy"
    g = d.get("gates") if isinstance(d.get("gates"), dict) else d
    passed, total = g.get("passed"), g.get("total")
    bad = [x.get("gate") for x in (g.get("results") or g.get("gates") or []) if isinstance(x, dict)
           and (x.get("ok") is False or x.get("status") == "FAIL")]
    return f"  - {label}: {passed}/{total} cổng đạt" + (f" — KHÔNG ĐẠT: {', '.join(map(str, bad))}" if bad else "")


_COLL_VI = {"columns": "cột", "beams": "dầm", "footings": "móng", "slabs": "sàn", "spaces": "phòng/sân", "walls": "tường",
            "openings": "cửa", "stairs": "cầu thang", "mep_runs": "ống nước", "mep_fittings": "phụ kiện ống", "elec_runs": "tuyến điện",
            "elec_devices": "thiết bị điện", "elec_panels": "tủ điện", "subsystem_devices": "thiết bị hệ phụ", "subsystem_runs": "tuyến hệ phụ",
            "facade_elements": "chi tiết mặt tiền", "interior_elements": "chi tiết nội thất", "mep_shafts": "hộp kỹ thuật"}


def render_health(project_dir: str, rev: str) -> dict | None:
    """The fixed-formula render score of this revision: the one in its QA report, else computed now from that report."""
    from .archviz import director, health
    rdir = os.path.abspath(E.rev_dir(project_dir, rev))
    qa = _read_json(os.path.join(rdir, "archviz", "reports", "qa_report.json"), None)
    if not qa:
        return None
    if (qa.get("health_score") or {}).get("score") is not None:
        return qa["health_score"]
    try:
        return health.score(qa, _D().asset_slots(project_dir, rev).get("fixtures"), director.load_archviz_rules({}))
    except Exception:  # noqa: BLE001
        return None


def assumption_register(project_dir: str, rev: str) -> str:
    """'Giả định & chưa kiểm' page: what came from the brief, what the machine laid out or assumed, what is missing,
    estimates and what was not checked. Everything is read from this revision's own files."""
    rdir = os.path.abspath(E.rev_dir(project_dir, rev))
    spec = _read_json(os.path.join(rdir, "design_spec.json"), {}) or {}
    reg = [r for r in spec.get("epistemic_registry") or [] if isinstance(r, dict)]
    by = lambda st: [r for r in reg if r.get("status") == st]  # noqa: E731
    counts = {}
    for k, v in spec.items():
        if k != "epistemic_registry" and isinstance(v, list) and v and isinstance(v[0], dict) and "status" in v[0]:
            for x in v:
                counts.setdefault(k, {}).setdefault(str(x.get("status")), 0)
                counts[k][str(x.get("status"))] += 1
    L = [f"GIẢ ĐỊNH & CHƯA KIỂM — {spec.get('name') or os.path.basename(os.path.abspath(project_dir))} (bản {rev})",
         "Đọc trang này trước khi dùng bất kỳ con số nào trong hồ sơ. Mọi dòng dưới đây đọc từ dữ liệu của chính bản này.", "",
         "A. LẤY TỪ ĐỀ BÀI"]
    L += [f"  - {r.get('note')}" for r in by("USER_CONFIRMED")] or ["  - (không có mục nào ghi là lấy từ đề bài)"]
    rm = _read_json(os.path.join(rdir, "reports", "requirement_matrix.json"), {}) or {}
    if rm.get("site_assumed"):
        L += ["", "A2. DỮ KIỆN KHU ĐẤT ĐỀ BÀI KHÔNG NÓI — MÁY TỰ ĐẶT, CẦN XÁC NHẬN"]
        L += [f"  - {a['label']}: {a['evidence']}" for a in rm["site_assumed"]]
        if spec.get("site", {}).get("status") == "USER_CONFIRMED":
            L.append("  - Nhãn 'USER_CONFIRMED' của khu đất trong mô hình chỉ đúng với các số đề bài có ghi, không đúng với các mục trên.")
    if rm.get("conflicts"):
        L += ["", "A3. XUNG ĐỘT YÊU CẦU — KHÔNG TỰ GIẢI QUYẾT, CẦN NGƯỜI QUYẾT"]
        L += [f"  - {', '.join(c['rows'])}: {c['why']} ({c['by']})" for c in rm["conflicts"]]
    n_sp = len(spec.get("spaces") or [])
    st_style = ((spec.get("interior_studio") or {}).get("style_id"))
    L += ["", "B. MÁY TỰ XẾP — CHƯA CÓ NGƯỜI DUYỆT",
          f"  - Chia phòng: {n_sp} phòng/sân do máy xếp từ đề bài. Nhãn 'USER_CONFIRMED' trên sàn/phòng chỉ có nghĩa kích thước"
          " khu đất lấy từ đề bài; cách chia phòng chưa ai duyệt."]
    if st_style:
        L.append(f"  - Phong cách nội thất: {st_style} (máy chọn theo loại công trình và tên dự án).")
    L += ["", "C. GIẢ ĐỊNH — CẦN KỸ SƯ KIỂM"]
    L += [f"  - {r.get('note')}" for r in by("ASSUMED")] or ["  - (không có)"]
    assumed = [f"{_COLL_VI.get(k, k)} {c['ASSUMED']}" for k, c in sorted(counts.items()) if c.get("ASSUMED")]
    if assumed:
        L.append("  - Số phần tử mang nhãn giả định: " + ", ".join(assumed) + ".")
    L += ["", "D. CÒN THIẾU"]
    L += [f"  - {r.get('note')}" for r in by("MISSING")] or ["  - (không có mục nào ghi là thiếu)"]
    miss = [f"{_COLL_VI.get(k, k)} {c['MISSING']}" for k, c in sorted(counts.items()) if c.get("MISSING")]
    if miss:
        L.append("  - Phần tử ghi là thiếu: " + ", ".join(miss) + ".")
    L += ["", "E. ƯỚC LƯỢNG", "  - Dự toán là sơ bộ: đơn giá lấy từ thư viện giá, chưa được duyệt chính thức."]
    h = render_health(project_dir, rev)
    qa = _read_json(os.path.join(rdir, "archviz", "reports", "qa_report.json"), {}) or {}
    panel = (qa.get("visual_critic_100pt") or {}).get("panel") or {}
    L += ["", "F. ẢNH DIỄN HỌA"]
    if h and h.get("score") is not None:
        L.append(f"  - Điểm đo (công thức cố định, cùng ảnh -> cùng điểm): {h['score']}/100 = {h['formula']}")
        L += [f"      {f['points']:+d}  {f['what']}" for f in (h.get("findings") or [])]
    else:
        L.append("  - Điểm đo: chưa có (chưa chạy diễn họa)")
    if panel.get("median") is not None:
        L.append(f"  - Nhận xét AI (tham khảo, không dùng để so phiên bản): trung vị {panel.get('median')}/100 từ {panel.get('totals')};"
                 " cùng một bộ ảnh từng lệch 7 điểm giữa hai lượt chấm.")
    chk = _read_json(os.path.join(rdir, "build", "check_report.json"), {}) or {}
    unk = [g.get("gate") for g in chk.get("results") or [] if g.get("ok") is None]
    nc = list((h or {}).get("not_checked") or []) + ([f"cổng kỹ thuật không đo được: {', '.join(unk)}"] if unk else [])
    unc = [x for x in rm.get("rows") or [] if x.get("status") == "unchecked"]
    if unc:
        nc.append(f"{len(unc)} yêu cầu đề bài máy chưa có cách đo (xem 00_YEU_CAU_DE_BAI.txt): "
                  + "; ".join(str(x.get("requirement"))[:50] for x in unc[:6]))
    elif not rm:
        nc.append("chưa chạy bước đối chiếu đề bài (ma trận yêu cầu)")
    L += ["", "G. CHƯA KIỂM"] + ([f"  - {x}" for x in nc] or ["  - (mọi phép kiểm tự động của bản này đã chạy)"])
    L += ["  - Ngoài phạm vi kiểm tự động: bản vẽ riêng PCCC/chống sét/thông gió/ELV, thuyết minh tính toán, cốt thép, địa chất."]
    return "\n".join(L) + "\n"


def clean_package(project_dir: str, rev: str) -> dict:
    """<project>/Ho_So_Phuong_An_<project>_<rev>.zip: the clean set a person outside the studio reads (CLEAN_ITEMS),
    with a readme whose gate counts are read from this revision's own reports (never typed by hand)."""
    import zipfile
    rdir = os.path.abspath(E.rev_dir(project_dir, rev))
    spec = _read_json(os.path.join(rdir, "design_spec.json"), {}) or {}
    name = os.path.basename(os.path.abspath(project_dir))
    out = os.path.join(project_dir, f"Ho_So_Phuong_An_{name}_{rev}.zip")
    files, missing = [], []
    for src, arc in CLEAN_ITEMS:
        hits = sorted(glob.glob(os.path.join(rdir, src)))
        hits = [h for h in hits if os.path.isfile(h)]
        if not hits:
            missing.append(src)
        for h in hits:
            files.append((h, arc + os.path.basename(h) if arc.endswith("/") else arc))
    site = spec.get("site") or {}
    n_st = sum(1 for s in spec.get("storeys") or [] if not s.get("is_roof"))
    from . import req_matrix
    rm = _read_json(os.path.join(rdir, "reports", "requirement_matrix.json"), {}) or {}
    readme = "\n".join([
        f"HỒ SƠ PHƯƠNG ÁN — {spec.get('name') or name} (bản {rev})",
        f"Lô {site.get('width_mm', 0) / 1000:.1f} x {site.get('depth_mm', 0) / 1000:.1f} m · {n_st} tầng · Xuất ngày {datetime.date.today():%d/%m/%Y}",
        "", "TRẠNG THÁI: BẢN PHƯƠNG ÁN — dùng để duyệt hướng thiết kế, chưa phải hồ sơ thi công hay xin phép.", "",
        "Kiểm tra (đọc từ báo cáo của chính bản này):",
        _gate_line(os.path.join(rdir, "build", "check_report.json"), "Kỹ thuật (kiến trúc, kết cấu sơ bộ, cơ điện)"),
        _gate_line(os.path.join(rdir, "archviz", "reports", "qa_report.json"), "Ảnh diễn họa"),
    ] + ([f"  - Điểm đo ảnh (công thức cố định): {hs['score']}/100"] if (hs := render_health(project_dir, rev)) and hs.get("score") is not None else [])
      + ([f"  - Đề bài: {req_matrix.summary_line(rm)} — từng dòng trong 00_YEU_CAU_DE_BAI.txt"] if rm.get("rows") else []) + [
        "", "Giả định, phần máy tự xếp, ước lượng và mục chưa kiểm: xem 00_GIA_DINH_VA_CHUA_KIEM.txt", "",
        "Nội dung:",
        "  01_Ban_Ve              Bản vẽ A3 (PDF)",
        "  02_Ban_Ve_AutoCAD_DXF  Kiến trúc, kết cấu, điện, cấp thoát nước (AutoCAD)",
        "  03_Du_Toan             Dự toán BOQ (Excel), tóm tắt (PDF), danh mục vật tư",
        "  04_Anh_Phoi_Canh       Ảnh render Sovereign Studio OPTIX (ngoại thất, nội thất, mặt cắt)",
        "  05_Mo_Hinh_BIM         Mô hình IFC4, Web GLB & file nguồn Blender (scene.blend)",
        "  06_Bao_Cao             Thẩm định, kiểm tra ảnh, món chưa có mẫu 3D, giấy phép mẫu",
        "", "Chưa gồm: bản vẽ riêng PCCC/chống sét/thông gió/ELV, thuyết minh tính toán, kết cấu cốt thép, khảo sát địa chất.",
        "Dự toán là sơ bộ: đơn giá chưa được duyệt chính thức.",
    ] + (["", "Không có trong bản này: " + ", ".join(missing)] if missing else [])) + "\n"
    tmp = out + ".tmp"
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("00_DOC_TRUOC.txt", readme)
        z.writestr("00_GIA_DINH_VA_CHUA_KIEM.txt", assumption_register(project_dir, rev))
        extra = 2
        if rm.get("rows") or rm.get("error"):
            z.writestr("00_YEU_CAU_DE_BAI.txt", req_matrix.as_text(rm))
            extra = 3
        seen = set()
        for src, arc in files:
            if arc not in seen:
                seen.add(arc)
                z.write(src, arc)
    os.replace(tmp, out)
    return {"zip": out, "files": len(seen) + extra, "mb": round(os.path.getsize(out) / 1e6, 1), "missing": missing}
