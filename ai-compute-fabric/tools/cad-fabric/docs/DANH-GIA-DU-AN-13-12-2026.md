# Đánh giá dự án cadfabric (13/12/2026)

Phiên bản `0.36.0`, nhánh `feat/cadfabric-mech-mode`, **14 commit cục bộ chưa push**. Nhãn: **ĐO** = đã chạy/đếm trong đợt này · **ĐỌC** = đọc từ mã/tài liệu · **CHƯA KIỂM** = chưa kiểm chứng. Tài liệu này thay các báo cáo tổng kết cũ (đã xóa; còn trong lịch sử git).

## 1. Kết luận

1. cadfabric là **máy làm bản nháp hồ sơ kỹ thuật cho nhà dân dụng/công trình nhỏ–vừa**: nhanh, nhất quán, truy vết được. **Chưa** thay được dịch vụ thiết kế chuyên nghiệp.
2. Nguyên tắc vận hành đã có trong mã: *máy chuẩn bị và kiểm, người quyết và ký*. Thiếu dữ liệu thì ghi "thiếu/giả định" và chặn kết luận, không tự điền.
3. Điều chưa chứng minh vẫn là điều quyết định giá trị thương mại: chất lượng so với kiến trúc sư, tuân thủ quy chuẩn, giá trị pháp lý. Cần người thật làm cùng đề bài và ký xác nhận (mục 6).

## 2. Quy mô và độ tin cậy mã

| Chỉ số | Giá trị | Nhãn |
|---|---|---|
| Mã nguồn Python (`src`) | ~77.000 dòng | ĐO |
| Số test | 1.186 (37 bỏ qua) | ĐO |
| Test lỗi trên môi trường hệ thống | 52 (22 fail + 30 error) | ĐO |
| — trong đó do đợt này | 1 (đã sửa: lệnh con IFC thiếu cờ không-cửa-sổ, `test_nowindow` nay đạt) | ĐO |
| — còn lại | 51, danh sách tên giống hệt trước đợt này; nguyên nhân gộp: thiếu thư viện trong Python hệ thống (ifcopenshell, cadquery, reportlab, shapely, OCP, ezdxf, pypdf), CAD worker hết RAM, cấu hình web/CLI | ĐO |
| Test của phần đợt này | đạt: `test_flow_pro`, `test_pricebook_io`, `test_clash_triage`, `test_compare_mode`, `test_sun_study`, `test_ifc_schedule`, `test_clash3d`, `test_opening_size_pricing`, `test_dashboard`, `test_tunables`, `test_hardcode_budget` | ĐO |
| Kiểm đột biến (cố ý làm hỏng mã, xem test có bắt không) | đã làm cho các sửa chính; **biết yếu**: `final_closed_total` của dự toán sống sót, bài kiểm cửa/cửa sổ theo kích thước yếu | ĐO |
| Chưa chạy trên Windows | bộ cài Windows kiểm lần cuối ở bản 0.18 | CHƯA KIỂM |

Cách chạy test: `PYTHONPATH=src python3 -m unittest discover -s tests -t .` (hệ thống) và `.venv-arch/bin/python` cho test cần ifcopenshell/cadquery.

## 3. Chạy 9 loại công trình — ĐO

9 loại (clinic, fnb_shophouse, high_rise_tower, kindergarten, light_industrial, mini_hotel, office, townhouse, villa) × 8 bước xác định (build, codecheck, coordination, sun, structure, documents, permit, decisions): **72/72 chạy không ngoại lệ**, 13–24 s/dự án, tháp 9 tầng 90 s. Bảng đầy đủ: `ban-giao-cadfabric/ketqua-chay-9-loai/bang.md`.

- Dự án sinh tự động, không phải dự án thật; chưa chứng minh gì cho công trình khác loại.
- 8 bước còn lại (interior, site, render, archviz, scorecard, studio, requirements, package) **không chạy** (Blender/mô hình, tốn phí): CHƯA KIỂM 16/16 bước.
- Cả 9 dự án đều có **12 việc chặn phát hành**: chưa chọn phương án, 4 vai chưa ký, 7 mục dữ liệu chưa cung cấp.
- Bảng thống kê trích từ IFC khớp mô hình 9/9.

## 4. Phân loại va chạm cứng ARC–MEP — ĐO (quy tắc ASSUMED)

2.470 va chạm cứng trên 9 dự án: 85% là ống/dây **cắt ngang tường/sàn** (cần lỗ chờ, không phải lỗi bố trí), 6% nằm trọn trong tường/sàn, 6,6% lỗi bố trí khả năng cao (chủ yếu dây điện xuyên cửa sổ), 2% cần xem. Quy tắc phân loại chưa kỹ sư nào xác nhận. Chi tiết: `ban-giao-cadfabric/BAO-CAO-PHAN-LOAI-VA-CHAM-ARC-MEP-13-12-2026.md`.

## 5. Khả năng vận hành thực tế

| Khía cạnh | Đánh giá |
|---|---|
| Tốc độ tạo bộ hồ sơ cơ sở | **ĐO** 7–35 s dựng; 6–55 s các bước kiểm. So với người: CHƯA KIỂM |
| Nhất quán/truy vết | **ĐO** mã băm thiết kế gắn chữ ký; gói bàn giao kiểm byte; thống kê khớp IFC |
| Trung thực về cái chưa biết | **ĐO** mọi kết quả phụ thuộc giả định có nhãn: nắng, tải sàn, ngưỡng quy chuẩn, đơn giá, thủ tục địa phương |
| **Nhập dữ liệu** (mới, 13/12) | Có bảng giá + mẫu Excel/CSV, bảng giá chung văn phòng, dán toạ độ/link bản đồ, nhà lân cận theo phía-khoảng cách-chiều cao, danh bạ người ký, xác nhận ngưỡng theo nhóm. **ĐO** bằng test và chụp trang thật; **CHƯA KIỂM** bấm tay trong trình duyệt và với người dùng thật |
| Chất lượng thiết kế so với KTS | CHƯA KIỂM: công cụ so (`arch compare`) có, thiếu bản của người và người chấm |
| Tuân thủ quy chuẩn | **CHƯA**: 0/43 ngưỡng có người xác nhận; công cụ xác nhận có, thiếu người có chứng chỉ |
| Kết cấu, cơ điện | Chỉ sơ bộ; kết luận chờ bản tính của kỹ sư (đúng thiết kế) |
| Dự toán | Nháp; không có tổng chốt khi đơn giá chưa có nguồn/ngày |
| Hồ sơ xin phép | "Sẵn sàng nộp" bị chặn tới khi đối chiếu thủ tục địa phương (có tên người + chứng chỉ) |

## 6. Rủi ro còn mở

1. Dùng bản nháp như hồ sơ chính thức: có nhãn BẢN NHÁP và cổng chặn, nhưng không ngăn được người cố ý bỏ qua. Cần quy trình (xem hướng dẫn tích hợp).
2. Máy ký/xác nhận hộ: **không làm**; mọi xác nhận cần tên + số chứng chỉ (+ điều khoản). Cần giữ nguyên.
3. Chỉnh quy tắc vừa với 2 bộ IFC mẫu: mọi chỉnh phải đo trên bộ khác.
4. RAM/đĩa khi diễn họa: đã có kiểm trước khi chạy, từng OOM.
5. Chưa có dữ liệu hành vi người dùng thật.
6. Công cụ phụ thuộc môi trường: thiếu `.venv-arch` thì nhiều bước/test không chạy.

## 7. Việc làm tiếp (theo ảnh hưởng)

1. Một KTS thật làm cùng một đề bài, chạy `arch compare` (cần người).
2. Người có chứng chỉ xác nhận 43 ngưỡng qua form (cần người).
3. 2–3 người trong văn phòng làm thử một dự án thật; ghi lại chỗ họ vấp (không phỏng vấn trước).
4. Kiểm tay giao diện `/studio` trên trình duyệt thật và trên Windows.
5. Chạy 16/16 bước và tách PR theo chủ đề; push **chỉ khi chủ dự án đồng ý**.
