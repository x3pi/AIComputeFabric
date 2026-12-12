# Kế hoạch hoàn thiện luồng kiến trúc lên chuẩn kiến trúc sư chuyên nghiệp

Ngày: 2026-12-12. Cách đọc: **[ĐO]** = đọc thấy trong mã/dữ liệu của dự án demo; **[CHƯA XÁC MINH]** = chỉ thấy nhắc tới trong mã hoặc dựa trên hiểu biết chung, phải kiểm lại trước khi tin; **[ƯỚC]** = ước lượng công sức, không phải số đo.

## 1. Hiện trạng (đã đọc thấy)

Luồng máy 8 bước: `interior → build → render → archviz → scorecard → studio → requirements → package` ([ĐO] `flow_steps.json`). Máy đã làm:

- 16 cổng kỹ thuật trong `build/check_report.json`: topology/lưu thông (A1), cung mở cửa và vùng thao tác (A2), cầu thang (A3), ranh đất/khoảng lùi (A4), vi khí hậu nhiệt đới (A5), IFC4/IDS/cổng MEP (A6), số ô kính (X4), sơ bộ kết cấu theo tải (A8), phối hợp KT↔KC (C1), tải cơ điện (M1), chương trình công năng (P1), IFC = hình học dựng (X1), bản vẽ = hình học dựng (X2), báo cháy/thoát nạn (D1), chống sét (D2), thông gió (D3). [ĐO]
- Quy trình thiết kế chuẩn 17 mục S0.1…S4.2 (theo giai đoạn kiểu RIBA) với trạng thái trên dự án demo: [ĐO]
  - Máy xong, chờ chữ ký người: S0.1, S1.2, S2.2–S2.5, S3.1, S3.2, S3.4.
  - Máy xong không cần ký: S0.3, S1.1, S3.3.
  - **Thiếu dữ liệu: S0.2** (chưa có khảo sát địa chất, móng/cọc chỉ là giả định).
  - **Thiếu đầu ra: S1.3** (demo chưa có ảnh phối cảnh).
  - **Cổng trượt: S2.1 và S4.1** (A2 trượt).
  - **Chờ người: S4.2** (thiếu 4 chữ ký).
- Hồ sơ: PDF A3, DXF các tầng/mặt đứng-cắt/điện/cấp thoát nước/kết cấu, bảng thống kê cửa, BOQ xlsx, dự toán PDF, IFC, ảnh. [ĐO]

Điểm yếu cần nói thẳng (đều thấy trong chính dữ liệu của dự án):
1. Ngưỡng của cổng A1…A6 ghi `status: ASSUMED`, "chưa đối chiếu toàn văn TCVN/QCVN, kỹ sư của công ty phải xác nhận" ([ĐO] `design_rules_vn.json`). Tức là máy kiểm theo ngưỡng tự đặt, không phải theo điều khoản đã được người xác nhận.
2. Đơn giá dự toán mẫu mang nhãn demo (`source_id: DEMO-VN-…-NOT-OFFICIAL-QUOTE`). [ĐO] Dự toán chưa phải số dùng được để chào giá.
3. Kết cấu mới ở mức **sơ bộ** (A8, "giả định"); chưa có phân tích tải gió/động đất hay tổ hợp tải. Chỉ thấy tên A8/struct_presize, không thấy mô-đun phân tích. [CHƯA XÁC MINH phần "không có", cần tìm kỹ trước khi làm]
4. Hai quyết định của người (chọn phương án S1.2, ký phát hành S4.2) nằm ngoài luồng máy: luồng không dừng chờ và không ghi lại ai quyết khi nào trong cùng sổ chạy.
5. Chưa đo được chất lượng so với kiến trúc sư thật: không có bộ đối chứng. Điểm "critic" 54–66 từng thấy chỉ là điểm của chính mô hình chấm ảnh, không phải chuẩn nghề.

## 2. Khoảng cách so với một đồ án chuyên nghiệp (nhóm theo giai đoạn)

| Giai đoạn | KTS chuyên nghiệp có | Luồng hiện tại | Khoảng cách |
|---|---|---|---|
| S0 Nhiệm vụ & quy hoạch | Nhiệm vụ thiết kế có chữ ký chủ đầu tư; chứng chỉ/thông tin quy hoạch (chỉ giới, hệ số, tầng cao); khảo sát địa hình & địa chất | Đề bài tự do + A4 kiểm ranh/khoảng lùi theo **thông số do người nhập** | Không có bước **thu nhận và kiểm nguồn** dữ liệu khu đất; không biết số liệu quy hoạch đến từ giấy tờ nào |
| S1 Ý tưởng | Phân tích khu đất (nắng, gió, tầm nhìn, giao thông), ≥2 phương án so sánh, chủ đầu tư chọn | Có 3 phương án Pareto, vi khí hậu A5 | Phân tích **định lượng** (giờ nắng, bóng đổ, hướng gió) chưa thành báo cáo riêng; chọn phương án chưa là điểm dừng của luồng |
| S2 Cơ sở | Mặt bằng/mặt cắt/mặt đứng, kết cấu sơ bộ, PCCC, cơ điện sơ bộ, khái toán | Có (A1–A8, D1–D3, M1) | Tuân thủ quy chuẩn chưa có **điều khoản dẫn chiếu + xác nhận người**; ánh sáng tự nhiên, năng lượng, âm học chưa thành cổng |
| S3 Kỹ thuật | Phối hợp liên bộ môn bằng mô hình, bản vẽ kỹ thuật đủ bộ, chi tiết cấu tạo, bóc khối lượng | IFC, bản vẽ, BOQ | Phối hợp mới ở mức C1 (cột↔cửa); chưa thấy kiểm va chạm 3D tổng quát KT-KC-MEP [CHƯA XÁC MINH]; thiếu danh mục bản vẽ/khung tên có số hiệu-phiên bản, bảng hoàn thiện, thuyết minh |
| S4 Phát hành | KCS, ký phát hành, hồ sơ trình thẩm định/xin phép đúng mẫu | S4.1/S4.2, gói bàn giao | Chưa có **bộ hồ sơ xin phép/thẩm duyệt** theo mẫu pháp lý; chữ ký chưa gắn danh tính/chứng chỉ |
| Xuyên suốt | Quản lý thay đổi, sổ quyết định, hồ sơ có truy vết | revision, diff, nhật ký chạy, learning log | Chưa có **tác động của mỗi thay đổi** (diện tích, chi phí, cổng nào đổi trạng thái) thành báo cáo; chưa có bộ đối chứng chất lượng |

## 3. Bước và kỹ thuật nên bổ sung (theo thứ tự ưu tiên)

Nguyên tắc: máy **chuẩn bị và kiểm**, người **quyết và ký**. Không bước nào tự tuyên bố "đạt quy chuẩn" hay thay thế chữ ký hành nghề.

### P1 — Làm cho kết luận hiện có đáng tin (không thêm tính năng lớn)
1. **Thư viện quy chuẩn có nguồn và xác nhận.** Mỗi luật = (id, điều khoản dẫn chiếu, văn bản + năm, ngưỡng, `status: ASSUMED | VERIFIED`, người xác nhận, ngày). Cổng báo "đạt theo luật VERIFIED" khác với "đạt theo luật ASSUMED"; thẻ hồ sơ ghi rõ tỉ lệ luật đã xác nhận. Cần **người cung cấp văn bản gốc**: tôi chỉ tra được nguồn thứ cấp, không có toàn văn. Đây là việc làm trước hết vì mọi kết quả khác đứng trên nó.
2. **Hai điểm dừng người trong luồng:** `decision_option` (chọn phương án, S1.2) và `release` (ký phát hành, S4.2) thành bước có `pause_before`, ghi người-quyết-định-lúc-nào vào sổ chạy. Hạ tầng dừng đã có.
3. **Sửa cổng A2 trượt** trên dự án thật rồi tìm nguyên nhân gốc (hiện cả S2.1 và S4.1 đang chặn). Đây là lỗi hình học/luật, không phải thiếu tính năng.
4. **Đơn giá có nguồn và thời điểm:** bảng đơn giá nạp từ nguồn công bố của địa phương (người cung cấp), mỗi dòng có ngày hiệu lực; dự toán hiện cả khoảng bất định, không chỉ một con số.

### P2 — Bước phân tích kỹ thuật còn thiếu (thêm bước vào luồng)
5. `site` — **Thu nhận dữ liệu khu đất:** biểu mẫu nhập + đính kèm giấy tờ (quy hoạch, khảo sát), mỗi số liệu gắn nguồn; thiếu nguồn thì A4/S0.2 báo "giả định", không âm thầm dùng số mặc định.
6. `analysis` — **Phân tích môi trường định lượng:** giờ nắng/bóng đổ theo mùa trên mặt bằng và mặt đứng; ánh sáng tự nhiên (hệ số ánh sáng ngày) cho phòng chính; thông gió tự nhiên theo hướng gió chủ đạo. Đầu ra là bản đồ/biểu bảng trong gói hồ sơ. Ban đầu dùng Blender đã có để mô phỏng bóng/ánh sáng; độ chính xác phải kiểm với một ca có đáp án trước khi tin.
7. `codecheck` — **Rà soát tuân thủ có dẫn điều khoản:** tập trung 4 nhóm lõi: quy hoạch (hệ số, khoảng lùi, tầng cao), PCCC (thoát nạn, khoảng cách, bậc chịu lửa), tiếp cận (người khuyết tật), thông gió-chiếu sáng. Xuất bảng "điều khoản → giá trị đo → kết quả → trạng thái luật".
8. `coordination` — **Kiểm va chạm 3D tổng quát** giữa cấu kiện kiến trúc, kết cấu và đường MEP trên IFC (hiện C1 chỉ kiểm cột↔cửa), kèm danh sách va chạm xuất ra BCF/CSV để người xử lý.
9. `structure_check` — nếu muốn vượt "sơ bộ": xuất mô hình giải tích để **kỹ sư kết cấu** chạy bằng phần mềm của họ; máy nhập lại kết quả (tiết diện, thép) và đối chiếu. Không tự thay kỹ sư tính móng, gió, động đất.

### P3 — Hồ sơ và pháp lý
10. `documents` — **Bộ bản vẽ có quản lý tài liệu:** danh mục bản vẽ (số hiệu, tên, tỷ lệ, phiên bản, ngày), khung tên thống nhất, bảng hoàn thiện, bảng thống kê cửa (đã có), mặt cắt đủ các vị trí trọng yếu.
11. `narrative` — **Thuyết minh thiết kế** sinh từ chính hồ sơ (giải pháp quy hoạch, kiến trúc, kết cấu, PCCC, vật liệu), mỗi câu dẫn về tệp/cổng chứng cứ; KTS đọc và sửa.
12. `permit_pack` — **Gói hồ sơ xin phép/thẩm duyệt** theo mẫu hiện hành. Danh mục thành phần và mẫu phải do người nắm quy định hiện hành cung cấp: tôi không tự suy ra thủ tục pháp lý.
13. **Chữ ký gắn danh tính:** ai ký, vai, số chứng chỉ do người nhập, đúng bản thiết kế (đã có sha256 của spec); ghi vào sổ, không để máy tạo chữ ký.

### P4 — Đo chất lượng và vận hành
14. **Bộ đối chiếu (golden set):** 10–20 ca có đáp án do KTS thật chấm (đúng/sai từng cổng, điểm từng mục). Chạy lại mỗi khi đổi luật hay mô hình; báo tỉ lệ đồng thuận với KTS. Không có bộ này thì "đạt chuẩn chuyên nghiệp" chỉ là lời nói. Cần KTS bỏ thời gian.
15. **Báo cáo tác động mỗi thay đổi:** sau mỗi patch → diện tích, chi phí, cổng đổi trạng thái, bản vẽ nào đổi (đã có diff, cần gộp thành một trang).
16. **Kiểm chứng ngoài:** mở IFC bằng bộ xem độc lập và chạy bộ kiểm IFC của bên thứ ba; thử `ifcopenshell` validate. Nếu không mở được ở phần mềm khác thì "IFC4" chỉ đúng trong nội bộ.

## 4. Thứ tự làm đề xuất và tiêu chí xong

| Pha | Gồm | Tiêu chí xong (kiểm được) | Công sức [ƯỚC] |
|---|---|---|---|
| P1 | mục 1–4 | Mọi cổng báo rõ luật VERIFIED/ASSUMED; S2.1/S4.1 không còn trượt oan; hai điểm dừng người có trong sổ chạy; dự toán hiện khoảng + nguồn | nhỏ–vừa; mục 1 phụ thuộc người đưa văn bản |
| P2 | mục 5–9 | Mỗi bước mới có hợp đồng vào/ra, test, và **một ca có đáp án** đối chiếu số đo | lớn (5–8 vừa, 9 phụ thuộc kỹ sư) |
| P3 | mục 10–13 | Gói hồ sơ qua bộ kiểm đủ thành phần theo danh mục do người cung cấp | vừa; pháp lý phụ thuộc người |
| P4 | mục 14–16 | Có số đồng thuận với KTS trên golden set; IFC mở được ở ≥1 phần mềm ngoài | vừa; cần KTS |

## 5. Việc cần bạn quyết/cung cấp trước khi bắt đầu
1. Văn bản quy chuẩn/tiêu chuẩn **toàn văn** bạn muốn dùng làm gốc (nhà ở/nhà hàng/nhà phố…, địa phương nào) và ai đứng ra xác nhận luật.
2. Loại công trình ưu tiên đạt chuẩn trước (hiện có thư viện: nhà kho nhẹ, shophouse F&B, phòng khám, cao ốc; chọn 1–2 loại đào sâu thay vì dàn trải).
3. Nguồn đơn giá bạn dùng và phạm vi địa phương.
4. Có KTS nào dành thời gian chấm bộ đối chiếu (mục 14) không.
5. Mức "chuyên nghiệp" nhắm tới: hồ sơ **đề xuất/xin ý kiến** (S0–S2), hay hồ sơ **thi công** (S3–S4). Nhắm thi công đòi hỏi kỹ sư có chứng chỉ ký, máy chỉ hỗ trợ.

## 6. Điều không hứa
- Máy không "chứng nhận tuân thủ" quy chuẩn hay thay chữ ký hành nghề.
- Các số thuật ngữ/quy chuẩn nêu trong tài liệu này (QCVN, TCVN…) lấy từ mã và ghi chú của dự án; số hiệu hiện hành phải được người có thẩm quyền kiểm lại trước khi dùng cho hồ sơ thật.
