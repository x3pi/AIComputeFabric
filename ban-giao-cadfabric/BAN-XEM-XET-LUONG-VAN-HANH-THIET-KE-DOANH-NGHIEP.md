# Xem xét luồng vận hành thiết kế thực tế: cadfabric hỗ trợ được gì, ở bước nào

13/12/2026 · phiên bản 0.36.0 + 7 commit cục bộ. Nhãn: **ĐO** đã chạy/đếm · **ĐỌC** từ mã/tài liệu · **CHƯA KIỂM** chưa làm được. Đây là phân tích phạm vi hỗ trợ, **không có số tiết kiệm thời gian/chi phí** vì chưa có số đo phía doanh nghiệp.

Luồng chuẩn của một đơn vị thiết kế–xây dựng nhỏ–vừa (nhà ở, nhà phố, công trình dịch vụ) gồm 12 chặng. Mỗi chặng dưới đây nêu: việc của doanh nghiệp, cadfabric làm được gì (và bước nào của pipeline), phần vẫn của người, dữ liệu máy sẽ đòi, và mức bằng chứng.

## 1. Tổng quan

| # | Chặng | Mức hỗ trợ | Bước/chức năng cadfabric | Vẫn là việc của người |
|---|---|---|---|---|
| 1 | Tiếp nhận nhu cầu, đề bài | Một phần | \`arch plan\` (lập chương trình từ mô tả, ảnh tham chiếu), \`requirements\` | Hiểu chủ nhà, chốt ngân sách, gu |
| 2 | Khảo sát hiện trạng, pháp lý đất | Chỉ ghi nhận | \`site\` + khung "Cần bạn cung cấp" (chỉ tiêu quy hoạch, khảo sát, toạ độ, bối cảnh) | Đi khảo sát, lấy giấy tờ, xin chứng chỉ quy hoạch |
| 3 | Phương án/concept | Mạnh | \`optioneering\` (so phương án), \`interior\`, \`archviz\`, \`look-target\` | Chọn phương án, quyết định thẩm mỹ với chủ nhà |
| 4 | Triển khai kiến trúc | Mạnh (bản nháp) | \`build\`: IFC4, bản vẽ A3/DXF mặt bằng, **4 mặt đứng, mặt cắt dọc + 2 mặt cắt ngang, sơ đồ thoát nạn sơ bộ (từ 13/12)**, bảng thống kê cửa/cấu kiện | Chi tiết nút, bản vẽ thi công chi tiết, ký |
| 5 | Kết cấu | Sơ bộ + đối chiếu | \`struct_presize\`, \`structure\` (nhập kết quả kỹ sư, so với mô hình) | Tính, thẩm tra, ký (có chủ đích) |
| 6 | Cơ điện nước/PCCC | Sơ bộ | định tuyến điện, thoát nước, thoát nạn (\`life_safety\`) | KS cơ điện tính và ký |
| 7 | Phối hợp bộ môn | Mạnh nhưng cần phân loại | \`coordination\` (va chạm 3D KT–KC–MEP, ghép nhiều IFC) | Quyết định ca nào là lỗi thật |
| 8 | Kiểm tra quy chuẩn | Máy sàng lọc | \`codecheck\` (cổng + tỉ lệ ngưỡng xác nhận), xác nhận ngưỡng ở \`/studio\` | Người có chuyên môn xác nhận điều khoản; thẩm tra |
| 9 | Dự toán, chào giá | Nháp | \`build\` (QTO + dự toán), \`prices-template\` | Đơn giá có nguồn, thương lượng, chào giá |
| 10 | Hồ sơ xin phép | Lập danh mục, gom tệp | \`documents\`, \`permit\` (13 mục, trạng thái từng mục, mã băm) | Đối chiếu thủ tục địa phương, nộp, làm việc cơ quan cấp phép |
| 11 | Bàn giao, ký duyệt | Tổng hợp việc còn lại | \`decisions\`, \`package\`, \`arch approve\` (ký gắn mã băm thiết kế) | Ký, đóng dấu, chịu trách nhiệm |
| 12 | Thi công, giám sát, hoàn công | Ngoài phạm vi | (chỉ nhập IFC kiểm lại: \`import-ifc\`, \`coordination\`) | Giám sát, nghiệm thu, hoàn công |

## 2. Chi tiết từng chặng

### 2.1 Tiếp nhận và lập chương trình
- **Làm được (ĐỌC + ĐO một phần):** từ mô tả tự nhiên và ảnh tham chiếu, \`arch plan\` lập chương trình nhà; \`compile_building_program_to_spec\` sinh thiết kế cho 9 loại công trình có sẵn (**ĐO** 9/9 sinh và dựng được).
- **Hạn chế:** bước lập từ mô tả cần mô hình ngôn ngữ (cục bộ hoặc ngoài); chất lượng phụ thuộc mô hình, dao động chi phí 0,04–0,14 USD/bài ở mô hình yếu (ĐO, 2 lần).
- **Dùng thế nào:** KTS nhập đề bài, xem bản nháp để **hỏi lại chủ nhà** sớm, không coi là đề xuất cuối.

### 2.2 Khảo sát và dữ liệu đầu vào
- Khung "Cần bạn cung cấp" (**ĐO** 9 mục + 1 tuỳ chọn): chỉ tiêu quy hoạch, vị trí lô đất, khảo sát địa chất/đo đạc, xác nhận ngưỡng, đơn giá, bản tính kết cấu, thủ tục địa phương, bối cảnh lân cận, người ký.
- Mỗi mục nói **vì sao cần, đặt ở đâu, trạng thái (đủ/giả định/thiếu/lỗi)**; mục thiếu nằm trong danh sách chặn phát hành (**ĐO** 12 việc chặn ở cả 9 dự án chạy thử).
- Có nghĩa với doanh nghiệp: biến "quên xin giấy tờ" thành danh sách có trạng thái ở từng dự án. Người phụ trách: chủ trì dự án/điều phối hồ sơ.

### 2.3 Phương án và hình ảnh
- \`optioneering\` so nhiều phương án theo điểm; \`archviz\` dựng ảnh diễn họa (một lần chạy đủ 16 bước: 2.771 s cho diễn họa, **ĐO** ở báo cáo trước); \`look-target\` so với ảnh tham chiếu.
- **Điểm do mô hình chấm không phải chuẩn nghề** (nhãn cố định). Dùng cho họp nội bộ/chào phương án; chủ nhà quyết định.

### 2.4 Triển khai kiến trúc
- **ĐO** 9 loại: IFC dựng trong 7–35 s, 13–18 cổng kiểm đạt (theo ngưỡng chưa xác nhận), bản vẽ + bảng thống kê khớp mô hình 9/9. IFC4 mẫu 23.762 thực thể, 0 vi phạm EXPRESS (báo cáo trước).
- **Chưa có:** chi tiết nút, quy ước nét theo chuẩn công ty, bản vẽ thi công chi tiết (W4 lát 2–3). Đây là khoảng cách lớn nhất giữa "bản nháp" và "hồ sơ thi công".
- **Cách dùng:** KTS dùng IFC/bản vẽ làm nền, sửa tiếp bằng Revit/ArchiCAD hoặc yêu cầu sửa bằng ngôn ngữ (\`arch edit\`).

### 2.5 Kết cấu và cơ điện
- Máy chỉ **sơ bộ** (A = k·N/Rb, dầm L/12, sàn L/35, móng) và **đối chiếu** kết quả kỹ sư với mô hình; mọi kết quả ghi "GIẢ ĐỊNH" kèm tải sàn đang dùng (ví dụ nhà kho 20 kN/m² là giá trị tạm không có nguồn).
- **Không** thay kỹ sư: không tính gió, động đất, móng cuối cùng. 9/9 dự án chạy thử dừng ở "chờ dữ liệu của kỹ sư" (**ĐO**).
- Vai trò trong doanh nghiệp: KS kết cấu/cơ điện nhận bản nháp để **bắt đầu nhanh hơn** và nhập lại kết quả để máy kiểm khớp mô hình.

### 2.6 Phối hợp bộ môn
- **ĐO** va chạm 3D chạy 4–37 s mỗi dự án (tháp 9 tầng: 4.135 va chạm trong 37 s); ghép nhiều IFC bộ môn khác nhau, có cảnh báo khi hệ toạ độ không chung (**ĐO** trên bộ Clinic thật 7.250 cấu kiện).
- **Điểm yếu cần nói thẳng:** số va chạm cứng lớn (148–1.974 trên 9 dự án sinh tự động; gần như hoàn toàn ARC–MEP), phần lớn có thể là lỗ chờ chưa khoét. **CHƯA KIỂM** ca nào là lỗi thật. Trước khi giao cho người phối hợp cần phân loại (W5.3).
- Dùng được ngay: sàng danh sách để người có kinh nghiệm duyệt, không dùng như kết luận.

### 2.7 Kiểm tra quy chuẩn
- Cổng kiểm chạy tức thì (**ĐO** 13–18 cổng, đạt 100% ở 9 dự án) nhưng chỉ theo ngưỡng nạp sẵn: **0/43 ngưỡng có người xác nhận**. Mọi chỗ ghi "đạt" nay kèm "ngưỡng xác nhận X/43".
- Quy trình đề xuất: người thẩm tra (có chứng chỉ) mở \`/studio\`, với mỗi ngưỡng ghi điều khoản gốc + tên + số chứng chỉ → tỉ lệ tăng. Việc xác nhận ngưỡng là **một lần cho cả văn phòng** (lưu ở thư mục tiêu chuẩn văn phòng), dùng lại ở mọi dự án.
- Không thay thẩm tra/thẩm định của cơ quan chức năng.

### 2.8 Dự toán
- Có QTO và dự toán theo mã công việc; khi giá chưa có nguồn/ngày hiệu lực thì **không ra tổng chốt**. Doanh nghiệp cần nạp bảng giá của mình (\`pricebook.json\`, có mẫu bằng \`prices-template\`).
- Nên làm: QS doanh nghiệp dùng QTO để đối chiếu bóc khối lượng, không dùng số tiền demo.

### 2.9 Hồ sơ xin phép và bàn giao
- \`permit\` lập danh mục 13 mục, gom tệp, chỉ rõ mục có sẵn/giả định/chờ người dùng/chờ ký; **không bao giờ ghi "sẵn sàng nộp"** khi chưa đối chiếu thủ tục địa phương (ĐO, test + đột biến).
- \`package\` đóng gói bàn giao có mã băm; \`approve\` ghi chữ ký bốn vai gắn mã băm thiết kế → sửa thiết kế sau ký làm chữ ký lệch (ĐO, test).
- **Không** nộp thay, không làm việc với cơ quan cấp phép.

### 2.10 Khi có người làm song song: chế độ so
- \`arch compare\`: đóng gói bản máy và bản người **che nguồn**, khoá biểu mẫu chấm trước, người chấm ghi tên + chứng chỉ, mở khoá ra bảng; gồm giờ công, báo giá, thời gian sửa lại **do người nhập**. Công cụ chỉ chạy luồng, **chưa có số liệu người thật nào** (CHƯA KIỂM).

## 3. Mô hình vận hành đề xuất: "máy làm bản nháp, người rà soát và ký"

1. **Điều phối dự án** mở dự án, nhập đề bài, điền khung "Cần bạn cung cấp" (chỉ tiêu quy hoạch, khảo sát, toạ độ, thủ tục địa phương).
2. **KTS chủ trì** xem phương án máy dựng, chọn phương án (ghi người chọn), sửa.
3. **Máy** chạy build → codecheck → coordination → sun → documents → permit (8 bước này mất 13–24 s cho nhà thấp tầng và 90 s cho tháp 9 tầng, **ĐO**; không tính diễn họa).
4. **KS kết cấu / cơ điện** nhận IFC, tính, nhập kết quả; máy đối chiếu khớp mô hình.
5. **Người thẩm tra** xác nhận ngưỡng quy chuẩn; **QS** nhập đơn giá có nguồn.
6. **Bốn vai ký** bằng \`arch approve\`; chỉ khi \`decisions\` hết việc chặn mới đóng gói bàn giao.
7. Cùng lúc, **lưu lại** thời gian sửa lại của người rà soát để có số thật (chế độ so).

## 4. Hỗ trợ theo vai trò trong doanh nghiệp

| Vai | Được lợi | Phải làm | Không nên trông chờ |
|---|---|---|---|
| Chủ trì/KTS | bản nháp mô hình, bản vẽ, ảnh nhanh | chọn phương án, sửa, ký | quyết định thẩm mỹ, chi tiết thi công |
| KS kết cấu | bản sơ bộ, mô hình IFC để tính | nhập kết quả, ký | tính thay |
| KS cơ điện | tuyến sơ bộ, kiểm va chạm | tính, ký | thiết kế đầy đủ |
| QS | khối lượng bóc từ mô hình | nạp đơn giá có nguồn | giá chào |
| Thẩm tra/pháp chế | danh sách ngưỡng, cổng, truy vết | xác nhận điều khoản | thay thẩm định |
| Điều phối hồ sơ | danh mục 13 mục, việc còn thiếu | đối chiếu thủ tục địa phương, nộp | nộp thay |
| Quản lý | bảng trạng thái dự án, lịch sử chạy, chi phí mô hình | quyết định đưa vào quy trình | số tiết kiệm (chưa đo) |

## 5. Điều kiện để đưa vào dùng thật

1. Có ít nhất một KTS/KS có chứng chỉ chịu trách nhiệm rà soát và ký (**CHƯA CÓ** trong dữ liệu dự án).
2. Xác nhận bộ ngưỡng (0/43 hiện nay) và nạp bảng giá có nguồn.
3. Chạy song song với một dự án thật bằng chế độ so để có số: chất lượng, thời gian sửa lại, chi phí.
4. Phân loại va chạm cứng để người phối hợp tin danh sách.
5. Kiểm giao diện \`/studio\` bằng mắt (chưa làm được ở đợt này) và chạy thử trên Windows nếu doanh nghiệp dùng Windows (**CHƯA KIỂM** đợt này).
6. Đặt giới hạn dùng: nhà dân dụng/công trình nhỏ–vừa theo 9 loại có sẵn; công trình đặc thù (nhà máy phức tạp, cầu, hạ tầng) **ngoài phạm vi**.

## 6. Bản đồ dữ liệu: ai cung cấp gì, ở bước nào

| Dữ liệu | Người cung cấp | Bước dùng | Hiện trạng ở 9 dự án thử |
|---|---|---|---|
| Chỉ tiêu quy hoạch | điều phối hồ sơ | site | thiếu/giả định |
| Toạ độ lô đất | điều phối/khảo sát | sun | giả định (đoán từ tên) |
| Nhà lân cận, cây | khảo sát | sun | chưa xét |
| Khảo sát địa chất | khảo sát | site, kết cấu | thiếu |
| Xác nhận ngưỡng | thẩm tra | codecheck | 0/43 |
| Đơn giá | QS | build | thiếu/demo |
| Bản tính kết cấu | KS kết cấu | structure | chờ |
| Thủ tục địa phương | điều phối | permit | thiếu |
| Người ký, chứng chỉ | quản lý | decisions | thiếu |
