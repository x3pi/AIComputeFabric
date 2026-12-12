# Xem xét trải nghiệm nhập dữ liệu (13/12/2026)

Nhãn: **ĐO** chạy thật · **ĐỌC** từ mã · **CHƯA KIỂM** chưa thử với người dùng thật. Không có thử nghiệm với người dùng; mọi nhận xét về "dễ" là từ rà soát màn hình và test, không phải quan sát người làm.

## 1. Vấn đề gốc (từ ví dụ bạn dán)
Mục "Đơn giá" bảo người dùng "tạo `pricebook.json`" — tức tự viết tệp JSON đúng khóa, đúng kiểu số, đúng mã công việc. Với dân thiết kế/QS đó là rào cản, và dễ sai mà không biết sai ở đâu. Rà cả 9 mục thì cùng kiểu lỗi: chỉ dẫn kỹ thuật (đường dẫn tệp), ô trống không có ví dụ, lỗi báo chung chung.

## 2. Đã sửa (ĐO: test + chụp màn hình trang `/studio` thật bằng Chrome không giao diện)

| Việc | Trước | Sau |
|---|---|---|
| **Đơn giá** | tự viết `pricebook.json` | Bảng đúng các mã dự án này dùng (47 mã ở dự án thử): khối lượng, đơn vị, giá mẫu DEMO để so cỡ số (không bao giờ tự chép vào bảng giá), ô nhập giá. Ghi nguồn + ngày hiệu lực. Bấm Lưu là xong |
| Nhập nhiều giá một lúc | không có | **Tải mẫu Excel/CSV** đã điền sẵn mã/tên/đơn vị/khối lượng → điền cột giá → **nhập lại**; xem trước rồi mới Lưu. Hiểu cả `.xlsx` và `.csv` (dấu `,` `;` hoặc tab) |
| Định dạng số/ngày | chỉ số nguyên thuần | Chấp nhận `1.700.000`, `1,700,000`, `1700000đ`, `1 700 000 VND`; ngày `01/10/2026` hoặc `2026-10-01` |
| Báo lỗi | không có | Lỗi nêu **đúng dòng/ô** ("CONCRETE…: không đọc được số 'abc'"), ô đỏ; nhiều lỗi hiện cùng lúc |
| Nhập nhầm đơn vị | không phát hiện | Cảnh báo (không chặn) khi giá lệch ≥4 lần so với giá mẫu: ví dụ nhập 2.150 thay vì 215.000 |
| Cột giá trong tệp upload | — | Tìm theo tiêu đề; **không bao giờ đọc nhầm cột giá mẫu DEMO làm giá của bạn** (lỗi này tôi tự gây ra rồi bắt được bằng test) |
| Đã có giá một phần | im lặng | "Mới 3/47 mã có giá của bạn, 44 mã còn lại dùng giá mẫu" — trạng thái "đang giả định", dự toán chưa chốt |
| Hạng mục không nhập giá được | lẫn vào | Liệt kê riêng ("chờ kỹ sư/địa chất"), kèm lý do |
| Dự toán sau khi nhập | giá catalog thiết bị không thể ghi đè | Nay ghi đè được; **ĐO** khi nhập đủ mã, `unsourced_price_codes` = rỗng (dự toán vẫn "chưa đủ" nếu còn hạng mục chờ kỹ sư — đúng) |
| **Vị trí lô đất** | gõ hai số + nguồn | Ô **dán toạ độ hoặc liên kết Google Maps** tự điền; hiểu `21.03, 105.85`, `21,03 105,85`, `21.03N 105.85E`, `21°1'48"N 105°51'12"E`, link `@lat,lon` và `?q=`; không đoán khi mơ hồ ("Hà Nội" bị từ chối kèm ví dụ) |
| Chỉ tiêu quy hoạch, thủ tục địa phương | ô trống | Ô có ví dụ (VD: 60; VD: 3000 = 3 m) và đơn vị rõ |
| Xác nhận quy chuẩn | "sửa `design_rules.json`" | Danh sách 43 ngưỡng ngay trên trang: họ tên, số chứng chỉ, điều khoản, bấm Xác nhận/Từ chối |
| Chỉ dẫn kỹ thuật | đường dẫn tệp hiện cho mọi mục | Ẩn ở mục có form (người dùng không cần biết tệp lưu ở đâu) |
| Biết bắt đầu từ đâu | phải đọc 9 thẻ | Khung đầu trang: "**Việc tiếp theo:** …" (mục chặn đầu tiên) |

## 2b. Đã làm thêm sau bản đầu (ĐO bằng test, giao diện CHƯA bấm tay)
- **Bảng giá chung văn phòng** (kế thừa, dự án sửa riêng từng mã, ghi nguồn của cả hai).
- **Nhà lân cận** nhập theo phía + khoảng cách + chiều cao (m) thay vì hình chữ nhật mm.
- **Danh bạ người ký** của văn phòng (chọn thay vì gõ lại).
- **Xác nhận ngưỡng theo nhóm** cùng một điều khoản (vẫn cần tên + chứng chỉ + điều khoản; hoặc không ghi gì).

## 3. Còn khó (nói thẳng)

(các mục 1, 4, 5, 6 dưới đây đã xử lý ở 2b; còn lại vẫn mở)


1. **Bối cảnh lân cận** (`site_context`): phải gõ hình chữ nhật theo toạ độ mô hình (mm) — khó và dễ sai. Cần vẽ/chọn trên mặt bằng hoặc nhập "cách ranh đất X m, cao Y m, rộng Z m". CHƯA làm.
2. **Chỉ tiêu quy hoạch**: vẫn gõ tay 6 số. Có thể đọc từ ảnh/PDF giấy phép quy hoạch rồi để người **xác nhận** từng số (không tự điền thẳng). CHƯA làm.
3. **Bản tính kết cấu, khảo sát địa chất**: chỉ đính kèm tệp; máy không đọc nội dung nên không báo "thiếu số nào". Cần mẫu tối thiểu (ví dụ bảng tải/tiết diện) để kiểm tính đầy đủ.
4. **Người ký**: gõ tay 4 vai; chưa nhớ giữa các dự án của cùng văn phòng (nên có danh bạ văn phòng, chọn từ danh sách).
5. **Bảng giá giữa các dự án**: bảng giá lưu theo từng dự án; một văn phòng nên có **bảng giá chung** nạp một lần, dự án kế thừa và chỉ sửa chỗ khác. CHƯA làm.
6. **Xác nhận 43 ngưỡng** vẫn là 43 lần bấm; nên có xác nhận theo nhóm cùng văn bản.
7. **Chưa kiểm**: chưa chạy qua tay người dùng thật; chưa thử trên màn hình hẹp/điện thoại; chưa thử Windows. Bấm nút thật trong trình duyệt (tải mẫu, nhập tệp) chưa được tự động hoá — các đường API tương ứng đã kiểm bằng test; riêng bước tải/chọn tệp trên trình duyệt chưa chạy thật.

## 4. Nguyên tắc dùng để thiết kế phần nhập (để giữ cho các mục sau)
- **Hiện đúng thứ cần nhập**, không bắt người dùng biết tên tệp/khóa.
- **Chấp nhận cách người ta thật sự viết** (dấu chấm nghìn, link bản đồ, ngày dd/mm/yyyy).
- **Báo lỗi tại ô sai**, nêu ví dụ đúng.
- **Chặn lỗi chắc chắn, cảnh báo lỗi có thể**: nhập nhầm đơn vị chỉ cảnh báo.
- **Không bao giờ tự điền hộ giá/số của người** (giá mẫu chỉ để tham chiếu).
- **Cho nhập hàng loạt qua Excel** khi có hơn ~10 ô.
- **Nói trạng thái từng phần** ("3/47"), không chỉ đủ/thiếu.

## 5. Đề xuất tiếp (theo lợi ích/chi phí)
1. Bảng giá chung của văn phòng + dự án kế thừa.
2. Nhập bối cảnh lân cận theo khoảng cách/chiều cao thay vì toạ độ mm.
3. Danh bạ người ký của văn phòng.
4. Gợi ý số từ giấy tờ quy hoạch (đọc PDF/ảnh), người xác nhận từng số.
5. Thử với 2–3 người trong văn phòng làm thật một dự án, ghi lại chỗ họ vấp (không phỏng vấn trước; xem hành vi).
