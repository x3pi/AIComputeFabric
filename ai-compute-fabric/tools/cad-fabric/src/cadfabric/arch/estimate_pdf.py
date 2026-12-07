"""Standalone Vector `estimate.pdf` Generator (`AI-House-BIM` Section 06 & 08 — `estimate.pdf`)."""
import os
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas as pdf_canvas
from .drawings_2d import _register_pdf_fonts


def export_estimate_pdf(qto_data: dict, est_data: dict, out_pdf_path: str) -> str:
    """Export reproducible Vietnamese Cost, Material-Tier & Anti-Fabrication Gate report (`estimate.pdf`)."""
    os.makedirs(os.path.dirname(os.path.abspath(out_pdf_path)), exist_ok=True)
    f_reg, f_bld = _register_pdf_fonts()
    pw, ph = A4  # 595.27 x 841.89 pt
    c = pdf_canvas.Canvas(out_pdf_path, pagesize=(pw, ph))

    # Header banner
    c.setFillColor(colors.HexColor("#0F172A"))
    c.rect(28, ph - 82, pw - 56, 54, fill=1, stroke=0)
    c.setFillColor(colors.white)
    c.setFont(f_bld, 12.0)
    c.drawString(40, ph - 50, "BÁO CÁO DỰ TOÁN, GÓI VẬT TƯ & TRẠNG THÁI HỒ SƠ (ESTIMATE.PDF)")
    c.setFont(f_reg, 8.2)
    c.setFillColor(colors.HexColor("#CBD5E1"))
    c.drawString(
        40, ph - 68,
        f"Mã dự án: {est_data['project_id']}  |  Nguồn giá: {est_data['pricebook_source_id']} [{est_data['pricebook_status']}]  |  Độ phủ: {est_data['coverage']['coverage_pct']}%",
    )

    y = ph - 106
    m1 = est_data["mode_1_quick_contract_m2_reference"]
    m2 = est_data["mode_2_detailed_boq_summary"]

    # Mode 1 Box
    c.setFillColor(colors.HexColor("#F8FAFC"))
    c.setStrokeColor(colors.HexColor("#CBD5E1"))
    c.rect(28, y - 54, pw - 56, 54, fill=1, stroke=1)
    c.setFillColor(colors.HexColor("#0F172A"))
    c.setFont(f_bld, 9.0)
    c.drawString(38, y - 16, "I. CHẾ ĐỘ 1 — KHÁI TOÁN NHANH THEO M² QUY ĐỔI (THAM KHẢO ĐỘC LẬP, KHÔNG CỘNG VỚI CHẾ ĐỘ 2)")
    c.setFont(f_reg, 8.2)
    c.drawString(38, y - 33, f"• Tổng diện tích quy đổi hợp đồng: {m1['contract_equivalent_m2']:.2f} m²   ×   Đơn giá DEMO: {m1['rate_vnd_per_m2']:,} VND/m²")
    c.setFont(f_bld, 8.8)
    c.setFillColor(colors.HexColor("#1D4ED8"))
    c.drawString(38, y - 47, f"=> Tổng khái toán tham chiếu theo m²: {m1['quick_reference_total_vnd']:,} VND (Chưa gồm VAT)")

    # Mode 2 WBS Breakdown Table
    y -= 74
    c.setFillColor(colors.HexColor("#1E293B"))
    c.rect(28, y - 20, pw - 56, 20, fill=1, stroke=0)
    c.setFillColor(colors.white)
    c.setFont(f_bld, 8.8)
    c.drawString(38, y - 14, "II. CHẾ ĐỘ 2 — DỰ TOÁN CHI TIẾT THEO MÔ HÌNH OPENBIM (PHƯƠNG PHÁP A — LUẬT NULL != 0)")

    y -= 20
    for idx, (wbs_k, vnd) in enumerate(sorted((m2.get("by_wbs_known_vnd") or {}).items())):
        y -= 18
        c.setFillColor(colors.HexColor("#FFFFFF" if idx % 2 == 0 else "#F8FAFC"))
        c.rect(28, y, pw - 56, 18, fill=1, stroke=1)
        c.setFillColor(colors.HexColor("#0F172A"))
        c.setFont(f_reg, 8.0)
        c.drawString(38, y + 5, wbs_k)
        c.setFont(f_bld, 8.0)
        c.drawRightString(pw - 38, y + 5, f"{vnd:,} VND")

    y -= 22
    c.setFillColor(colors.HexColor("#FEF3C7"))
    c.rect(28, y, pw - 56, 22, fill=1, stroke=1)
    c.setFillColor(colors.HexColor("#92400E"))
    c.setFont(f_bld, 8.5)
    c.drawString(38, y + 7, "TẠM TÍNH CÁC HẠNG MỤC ĐÃ ĐỦ DỮ LIỆU (XÂY DỰNG + MEP + NỘI THẤT RỜI)")
    c.drawRightString(pw - 38, y + 7, f"{m2['known_combined_subtotal_vnd']:,} VND")

    # Material Tiers Comparison (`Economy / Standard / Premium`)
    tiers = est_data.get("material_tiers_comparison") or []
    if tiers:
        y -= 32
        c.setFillColor(colors.HexColor("#1E293B"))
        c.rect(28, y, pw - 56, 20, fill=1, stroke=0)
        c.setFillColor(colors.white)
        c.setFont(f_bld, 8.6)
        c.drawString(38, y + 6, "III. SO SÁNH 3 GÓI VẬT TƯ HOÀN THIỆN (KHÔNG THAY ĐỔI KẾT CẤU CHỊU LỰC)")
        for t in tiers:
            y -= 20
            c.setFillColor(colors.white)
            c.rect(28, y, pw - 56, 20, fill=1, stroke=1)
            c.setFillColor(colors.HexColor("#0F172A"))
            c.setFont(f_bld, 7.8)
            c.drawString(38, y + 6, f"{t['label']} (BH {t['warranty_months']} tháng)")
            c.drawRightString(pw - 145, y + 6, f"{t['known_subtotal_vnd']:,} VND")
            c.setFont(f_reg, 7.6)
            c.drawRightString(pw - 38, y + 6, f"Chênh lệch: {t['delta_vs_standard_vnd']:+,} VND")

    # Method B Summary
    mb = est_data.get("method_b_resources") or {}
    if mb.get("resource_lines"):
        y -= 32
        c.setFillColor(colors.HexColor("#1E293B"))
        c.rect(28, y, pw - 56, 20, fill=1, stroke=0)
        c.setFillColor(colors.white)
        c.setFont(f_bld, 8.6)
        c.drawString(38, y + 6, "IV. HAO PHÍ VẬT TƯ RỜI & NHÂN CÔNG CHÍNH (PHƯƠNG PHÁP B — THAM CHIẾU MUA VẬT TƯ)")
        for rln in mb["resource_lines"][:8]:
            y -= 17
            c.setFillColor(colors.HexColor("#F8FAFC"))
            c.rect(28, y, pw - 56, 17, fill=1, stroke=1)
            c.setFillColor(colors.HexColor("#0F172A"))
            c.setFont(f_reg, 7.5)
            c.drawString(38, y + 5, rln["name"][:52])
            c.drawRightString(pw - 155, y + 5, f"Định mức: {rln['consumption_net']} {rln['consumption_unit']}")
            c.setFont(f_bld, 7.5)
            c.drawRightString(pw - 38, y + 5, f"Mua: {rln['purchase_qty_rounded']} {rln['purchase_pack_unit']}")

    # Missing / Unapproved Gates Box (`Null != 0`)
    miss = m2.get("missing_or_unapproved_items") or []
    y -= 28
    box_h = max(56, 24 + len(miss) * 15)
    c.setFillColor(colors.HexColor("#FEF2F2" if miss else "#ECFDF5"))
    c.setStrokeColor(colors.HexColor("#DC2626" if miss else "#16A34A"))
    c.rect(28, max(36, y - box_h), pw - 56, box_h, fill=1, stroke=1)
    c.setFillColor(colors.HexColor("#991B1B" if miss else "#166534"))
    c.setFont(f_bld, 8.2)
    top_m = max(36, y - box_h) + box_h - 15
    if miss:
        c.drawString(38, top_m, f"V. HẠNG MỤC CHƯA CHỐT GIÁ TRỊ ({len(miss)} CỔNG BẮT BUỘC CHUYÊN GIA DUYỆT — GIỮ NGUYÊN NULL != 0):")
        c.setFont(f_reg, 7.4)
        for mi, m_it in enumerate(miss[:4]):
            c.drawString(38, top_m - (mi + 1) * 14, f"• [{m_it['work_code']}] {m_it['description'][:76]}")
    else:
        c.drawString(38, top_m, "V. TẤT CẢ CÁC DÒNG TRONG PHẠM VI ĐÃ CÓ ĐỦ HỒ SƠ DUYỆT & ĐƠN GIÁ.")

    c.showPage()
    c.save()
    return out_pdf_path

