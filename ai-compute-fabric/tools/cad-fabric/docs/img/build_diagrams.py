"""Sinh các sơ đồ SVG của hướng dẫn tích hợp (chạy: python3 build_diagrams.py). Chữ nằm trong SVG nên sửa ở đây rồi chạy lại."""
from xml.sax.saxutils import escape as E

FONT = "font-family=\"'Noto Sans','DejaVu Sans',Arial,sans-serif\""
C = {"nguoi": ("#fff4d6", "#d19a00"), "may": ("#e3f0ff", "#2f6fb5"), "cong": ("#fde2e2", "#c0392b"), "ok": ("#e1f5e4", "#2e8b46"), "xam": ("#f1f1f1", "#888")}


def head(w, h, title):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" {FONT}>'
            f'<defs><marker id="a" markerUnits="userSpaceOnUse" markerWidth="12" markerHeight="12" refX="11" refY="6" orient="auto"><path d="M0,0 L12,6 L0,12 z" fill="#555"/></marker></defs>'
            f'<rect width="{w}" height="{h}" fill="#fff"/><text x="{w/2}" y="30" font-size="20" font-weight="700" text-anchor="middle">{E(title)}</text>')


def box(x, y, w, h, lines, kind, size=13, bold_first=True, rx=10):
    f, s = C[kind]
    out = f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{rx}" fill="{f}" stroke="{s}" stroke-width="2"/>'
    n = len(lines)
    y0 = y + h / 2 - (n - 1) * (size + 3) / 2 + size * 0.35
    for i, t in enumerate(lines):
        out += f'<text x="{x+w/2}" y="{y0+i*(size+3)}" font-size="{size}" text-anchor="middle"{" font-weight=\"700\"" if (i == 0 and bold_first) else ""}>{E(t)}</text>'
    return out


def arrow(x1, y1, x2, y2, dash=False):
    return f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="#555" stroke-width="2.5" marker-end="url(#a)"{" stroke-dasharray=\"6 4\"" if dash else ""}/>'


def text(x, y, t, size=12, anchor="middle", bold=False, fill="#333"):
    return f'<text x="{x}" y="{y}" font-size="{size}" text-anchor="{anchor}" fill="{fill}"{" font-weight=\"700\"" if bold else ""}>{E(t)}</text>'


def pipeline():
    W, H = 1340, 600
    s = head(W, H, "Đường ống một dự án: 7 chặng, người quyết định và ký, máy chuẩn bị và kiểm")
    stages = [
        ("1. Tiếp nhận", ["Nhập đề bài,", "chọn loại công trình"], ["Lập chương trình,", "sinh phương án"], "Người chọn\nphương án"),
        ("2. Dữ liệu vào", ["Quy hoạch, toạ độ,", "khảo sát, nhà lân cận"], ["Hiện \"Việc tiếp theo\",", "kiểm số hợp lệ"], "Mục chặn\nphải \"đủ\""),
        ("3. Dựng & kiểm", ["Xem kết quả,", "sửa đề → rev mới"], ["IFC, bản vẽ, dự toán nháp,", "cổng quy chuẩn, nắng"], "Đạt kèm nhãn\n\"xác nhận X/43\""),
        ("4. Rà bộ môn", ["KTS/kỹ sư xem va chạm,", "đưa bản tính kết cấu"], ["Phân loại va chạm,", "đối chiếu bản tính"], "Kết cấu mở khi\ncó bản tính kỹ sư"),
        ("5. Dự toán", ["QS nhập/kiểm giá", "còn thiếu"], ["Dự toán nháp,", "nhãn giá có nguồn"], "Tổng chốt khi\nđủ giá có nguồn"),
        ("6. Hồ sơ xin phép", ["Đối chiếu thủ tục", "địa phương (tên + CC)"], ["Gói hồ sơ,", "thống kê khớp IFC"], "Sẵn sàng nộp khi\nđã đối chiếu"),
        ("7. Ký & phát hành", ["4 vai ký:", "KT, KC, CĐ, dự toán"], ["Gắn chữ ký vào", "mã băm bản thiết kế"], "Gói bàn giao\nkiểm byte"),
    ]
    x0, bw, gap = 30, 150, 36
    ytop = 80
    s += text(18, 150, "NGƯỜI", 13, "start", True, "#a87800") if False else ""
    for i, (name, nguoi, may, gate) in enumerate(stages):
        x = x0 + i * (bw + gap)
        # pipe segment
        s += box(x, ytop, bw, 56, [name], "ok", 15)
        if i < len(stages) - 1:
            s += arrow(x + bw, ytop + 28, x + bw + gap, ytop + 28)
        s += box(x, ytop + 84, bw, 84, ["NGƯỜI LÀM"] + nguoi, "nguoi", 12)
        s += box(x, ytop + 196, bw, 84, ["MÁY LÀM"] + may, "may", 12)
        s += arrow(x + bw / 2, ytop + 56, x + bw / 2, ytop + 82, True)
        s += arrow(x + bw / 2, ytop + 168, x + bw / 2, ytop + 194, True)
        gl = gate.split("\n")
        s += box(x, ytop + 308, bw, 70, ["CỔNG RA"] + gl, "cong", 12)
        s += arrow(x + bw / 2, ytop + 280, x + bw / 2, ytop + 306, True)
    ly = H - 110
    s += box(30, ly, 1280, 86, ["Cổng chặn tổng: cả 9 loại công trình chạy thử đều dừng ở 12 việc chặn (chưa chọn phương án, 4 vai chưa ký, 7 mục dữ liệu) cho tới khi có người nhập.",
                                "Máy không bao giờ ký hay xác nhận hộ: mọi xác nhận cần họ tên + số chứng chỉ (+ điều khoản). Sửa thiết kế sau khi ký → chữ ký không còn khớp → tạo rev mới, ký lại."], "xam", 13, False)
    return s + "</svg>"


def office():
    W, H = 1300, 560
    s = head(W, H, "Thiết lập văn phòng một lần, mọi dự án kế thừa")
    s += box(30, 90, 380, 420, [""], "xam", 12, False)
    s += text(220, 118, "THƯ MỤC CHUẨN VĂN PHÒNG", 15, "middle", True)
    s += text(220, 138, "(đặt trên ổ chung, sao lưu hằng ngày)", 11)
    items = [("pricebook.json", "Bảng giá chung", "QS nhập; có nguồn + ngày hiệu lực"),
             ("signers.json", "Danh bạ người ký", "chọn thay vì gõ lại 4 vai"),
             ("design_rules.json", "43 ngưỡng quy chuẩn", "người có chứng chỉ xác nhận theo điều khoản")]
    for i, (fn, t, d) in enumerate(items):
        y = 160 + i * 112
        s += box(55, y, 330, 94, [fn, t, d], "ok", 12)
    s += arrow(410, 300, 556, 300)
    s += text(483, 285, "kế thừa", 12)
    for j in range(3):
        y = 90 + j * 145
        s += box(560, y, 330, 125, [f"Dự án {chr(65+j)}", "kế thừa giá, người ký, ngưỡng", "chỉ nhập phần khác biệt" if j == 0 else ("sửa riêng một mã giá" if j == 1 else "dùng nguyên văn phòng")], "may", 13)
    s += box(940, 90, 330, 190, ["Quy tắc kế thừa", "• Giá dự án thắng giá văn phòng (từng mã)", "• Nguồn của CẢ HAI được ghi lại", "• Ngày hiệu lực lấy ngày CŨ hơn", "• Nhãn DEMO bị từ chối", "• Máy không có thư mục: chạy như cũ"], "xam", 12)
    s += box(940, 305, 330, 205, ["Điều máy không làm", "• Không tự điền giá/số hộ người", "• Danh bạ không ký thay: dự án vẫn", "  cần chọn/ghi người ký của mình", "• Xác nhận ngưỡng cần tên + chứng chỉ", "  + điều khoản; thiếu một thứ là", "  không ghi gì"], "cong", 12)
    return s + "</svg>"


def gates():
    W, H = 1400, 610
    s = head(W, H, "Cái gì chặn cái gì: 9 mục dữ liệu và 4 chữ ký")
    needs = [("planning_cert", "Chỉ tiêu quy hoạch", "site", True), ("site_survey", "Khảo sát địa chất", "site", True),
             ("norm_verification", "Xác nhận 43 ngưỡng", "codecheck", True), ("unit_prices", "Đơn giá có nguồn + ngày", "build", True),
             ("structure_calc", "Bản tính kết cấu của kỹ sư", "build", True), ("permit_local", "Thủ tục địa phương", "permit", True),
             ("signers", "Người ký + chứng chỉ", "decisions", True), ("site_location", "Toạ độ lô đất", "sun", False), ("site_context", "Nhà lân cận, cây", "sun", False)]
    s += text(200, 70, "Mục dữ liệu (/studio → Cần bạn cung cấp)", 14, "middle", True)
    for i, (k, t, st, blk) in enumerate(needs):
        y = 85 + i * 56
        s += box(30, y, 340, 46, [t, f"bước {st} · {'CHẶN' if blk else 'không chặn, ghi \"chưa xét\"'}"], "cong" if blk else "xam", 12)
        if blk:
            s += arrow(370, y + 23, 596, 232 + i * 18)
    s += box(600, 220, 240, 150, ["Cổng", "kết luận chuyên nghiệp", "& \"sẵn sàng nộp\""], "cong", 14)
    s += box(600, 85, 240, 100, ["Chọn phương án", "(người, có ghi lại)"], "nguoi", 13)
    s += arrow(720, 185, 720, 215)
    s += box(600, 410, 240, 100, ["Việc tiếp theo", "(khung đầu trang /studio)", "chỉ mục chặn đầu tiên"], "may", 12)
    s += arrow(720, 410, 720, 375, True)
    s += arrow(840, 295, 960, 295)
    s += box(960, 130, 400, 330, ["Phát hành", "", "4 chữ ký, mỗi chữ ký cần họ tên + chứng chỉ:", "Kiến trúc · Kết cấu · Cơ điện · Dự toán", "", "Chữ ký gắn với mã băm của bản thiết kế", "Sửa thiết kế → chữ ký hết khớp → rev mới", "", "→ Gói bàn giao kiểm byte"], "ok", 13)
    s += text(700, 585, "ĐO: 9/9 loại công trình chạy thử dừng ở cổng này khi chưa có người nhập dữ liệu và ký.", 12, "middle", False, "#555")
    return s + "</svg>"


def rollout():
    W, H = 1400, 330
    s = head(W, H, "Triển khai theo giai đoạn (đề xuất, chưa thử ở doanh nghiệp thật)")
    ph = [("Tuần 1–2", ["Một máy, một người", "chạy trên dự án đã xong", "so với hồ sơ cũ"]), ("Tuần 3–4", ["Thiết lập văn phòng", "bảng giá chung, danh bạ", "xác nhận ngưỡng đang dùng"]),
          ("Tuần 5–8", ["1–2 dự án thật", "song song cách làm cũ", "arch compare, chấm mù"]), ("Quyết định", ["Đạt tiêu chí chấp nhận?", "≥90% ngưỡng xác nhận,", "chấm không thấp hơn cách cũ"])]
    for i, (n, l) in enumerate(ph):
        x = 40 + i * 340
        s += box(x, 90, 290, 40, [n], "ok", 15)
        s += box(x, 140, 290, 120, l, "may", 13, False)
        if i < 3:
            s += arrow(x + 290, 110, x + 340, 110)
    s += text(W / 2, 300, "Không mở rộng khi chưa đạt tiêu chí; kết quả đo (thời gian tiết kiệm, lỗi bắt được/bỏ sót, chỗ người dùng vấp) ghi lại mỗi giai đoạn.", 12, "middle", False, "#555")
    return s + "</svg>"


for name, fn in (("so-do-duong-ong-7-chang", pipeline), ("so-do-thiet-lap-van-phong", office), ("so-do-cong-chan", gates), ("so-do-trien-khai", rollout)):
    open(name + ".svg", "w", encoding="utf-8").write(fn())
    print(name)
