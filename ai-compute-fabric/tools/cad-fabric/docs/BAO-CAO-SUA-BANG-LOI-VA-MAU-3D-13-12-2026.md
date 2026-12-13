# Báo cáo: sửa thiết kế bằng lời và thêm mẫu 3D của văn phòng

Ngày 13/12/2026 · cadfabric, nhánh `feat/cadfabric-mech-mode` · nhãn: **ĐO** = đã chạy và có số; **ĐỌC** = đọc từ mã; **CHƯA KIỂM** = chưa kiểm được; **ĐỀ XUẤT** = ý kiến của tôi.

## 1. Mục tiêu
Làm cho cadfabric dễ dùng hơn: người dùng nói điều cần đổi bằng tiếng Việt thay vì sửa tệp thiết kế, và văn phòng tự thêm mẫu 3D của mình vào bộ sưu tập (ngoài mẫu tìm trên Internet).

## 2. Sửa thiết kế bằng lời
**Luồng (ĐỌC + ĐO trên giao diện thật bằng Chrome tự động):** gõ câu → máy hiểu thành các **thao tác có sẵn** → xem trước (liệt kê thay đổi, số cổng quy chuẩn trước/sau, cảnh báo) → bấm tạo revision mới → máy kiểm lại lần nữa, ghi nhật ký và chênh lệch chi phí, dựng lại. Bản cũ giữ nguyên.

**Thao tác được phép:** thêm, dời, bỏ đồ nội thất; dời, bỏ cửa; đổi mẫu; đổi chiều cao tầng; thêm thang máy; thêm quầy lễ tân. Mọi thao tác được kiểm với thiết kế: mã có thật, SKU có trong danh mục, vị trí nằm trong một phòng của đúng tầng, cửa nằm trong tường, chiều cao 2,4–6 m. Tường, sàn, cầu thang không có thao tác nào.

**An toàn (ĐO bằng test, phá thử từng chỗ):**
| Chốt chặn | Test bắt được khi phá |
|---|---|
| Kiểm mọi thao tác trước khi áp dụng (kể cả lúc áp dụng lần hai) | có |
| Phần tử đang khóa chặn việc áp dụng | có |
| Thang máy không vừa → báo "không có chỗ", không áp dụng | có |
| Cửa của giếng thang, hoặc ≥ 4 phần tử cùng lúc → bắt buộc tích xác nhận; máy chủ kiểm lại | có |
| Câu mơ hồ → máy hỏi lại, không ghi gì | có |

## 3. Độ chính xác khi hiểu câu tiếng Việt (ĐO)
Bài thi: 29 câu (bộ A) trên khách sạn 4 tầng 10×26 m, thêm 14 câu mới (bộ B) viết sau khi đã chỉnh lời nhắc. Chấm theo **kết quả trên thiết kế**, không so chuỗi. Bài thi giải được (lời giải mẫu viết tay đều đạt).

| Mô hình | Bộ | Sửa đúng | Từ chối đúng | Sửa bậy | Chi phí |
|---|---|---|---|---|---|
| qwen2.5-coder:14b (cục bộ, lời nhắc đầu) | A | 21/23 | 5/6 | 1 | 0 |
| qwen2.5-coder:14b (sau chỉnh) | A | 23/23 | 5/6 | 1 | 0 |
| Claude Haiku | A | 23/23 | 6/6 | 0 | 0,087 USD |
| Claude Haiku | B (mới) | 8/9 | 4/5 | 1 | 0,061 USD |
| Claude Haiku, sau thêm hỏi lại + cảnh báo | A | 22/23 (1 hỏi thừa) | 6/6 | 0 | 0,075 USD |
| Claude Haiku, sau thêm hỏi lại + cảnh báo | B | 8/9 (1 không sửa) | 5/5 | 0 | 0,037 USD |

**Giới hạn trung thực:** lời nhắc đã được chỉnh trên bộ A, nên số bộ A không độc lập; bộ B độc lập nhưng chỉ 14 câu. Mỗi câu chạy một lần, chưa đo độ biến thiên. Mô hình sản xuất Qwen đang tắt nên chưa đo. Ca "hỏi thừa" d1 kèm lý do sai của mô hình. Qwen 14B vẫn lách "dời cầu thang" thành "dời cửa sổ giếng thang"; Haiku không lách, và nay chốt chặn cảnh báo đã bắt loại thao tác này.

## 4. Thêm mẫu 3D của văn phòng
**Luồng:** `/studio` → Công cụ → "Thêm mẫu 3D của tôi": chọn tệp GLB/GLTF/FBX/OBJ/BLEND (≤ 40 MB), nhóm, giấy phép, kích thước thật. Blender đưa về mét thật, **không kéo méo** (khai lệch tỉ lệ quá 25% thì từ chối). Giấy phép lạ bị cách ly; giấy phép bắt ghi tác giả thì phải điền nguồn. Mẫu ở trạng thái chờ cho tới khi **một người có tên** duyệt giấy phép (máy không tự duyệt).

**Phát hiện (ĐO):** mẫu đã duyệt **không tự vào cảnh**: giường không có luật dựng nào, ghế bị luật "dùng đúng sản phẩm thiết kế nêu" chặn. Con đường dùng thật là người có tên gán mẫu cho một SKU (có sẵn từ trước, giao diện gợi ý "có sẵn trong máy"). Thử với giường tải lên, gán cho `FURN-BED-DOUBLE-1800`: cả 6 giường trong cảnh dùng mẫu của văn phòng, mỗi lần dùng ghi tên người chọn. Có test hồi quy; phá thử 2 chỗ, test đều bắt.

## 5. Kiểm toàn bộ (ĐO)
1.383 test bằng môi trường đầy đủ: **không lỗi ở phần kiến trúc**. 33 lỗi còn lại thuộc cơ khí (thiếu `cadquery`, `OCP` lệch phiên bản trong môi trường này); `test_style_pipeline` lỗi cả khi bỏ thay đổi của tôi. Bằng Python hệ thống: 51 lỗi do thiếu thư viện, bằng đúng mốc trước.

## 6. Điều chưa làm được / cần người
- **CHƯA KIỂM:** thử tay `/studio` trong Chrome thật; cài trên Windows; đo lại với mô hình sản xuất (Qwen) và độ biến thiên giữa các lần chạy.
- Cần người: kiến trúc sư xác nhận 43 ngưỡng quy chuẩn (hiện 0/43); nguồn cho 60 mã giá; tên người ký, tên người duyệt giấy phép mẫu.
- Hỏi thừa (d1) và câu "Trần tầng 4 làm 3,3 m" bị bỏ qua (B8) cho thấy mô hình yếu vẫn có lúc không hiểu; thiệt hại chỉ là phải gõ lại, không có sửa sai nào lọt qua xác nhận.

## 7. Đề xuất bước tiếp
1. Một buổi thử tay 30 phút với kiến trúc sư thật trên `/studio` (ghi lại câu họ gõ thật để làm bộ C, bộ đo độc lập).
2. Đo lại với Qwen sản xuất khi máy chủ bật, và lặp 3 lần mỗi câu để biết độ biến thiên.
3. Sửa bedroom khách sạn (giường đôi, tủ, bàn) và mẫu 3D quầy lễ tân thật để yêu cầu R5 đạt.
4. Nối việc loại bỏ trên cửa tường chung với đường dựng thường (hiện chỉ script trưng bày gọi).
