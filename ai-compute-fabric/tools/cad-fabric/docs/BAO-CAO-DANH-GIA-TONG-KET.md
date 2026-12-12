# Báo cáo tổng kết và đánh giá dự án cadfabric (luồng kiến trúc + cơ khí)

Ngày: 2026-12-12 · Nhánh `feat/cadfabric-mech-mode` · Phiên bản `0.36.0` · Chưa push.
Cách đọc: **[ĐO]** = đã chạy/đếm trong phiên này; **[ĐỌC]** = đọc từ mã/tài liệu, chưa chạy lại; **[CHƯA KIỂM]** = chưa làm được. Không có số ước nào trong báo cáo này.

## 1. Kết luận một đoạn

Hệ thống chạy được trọn đường ống 12 bước trên dự án thật, tạo ra IFC, bản vẽ A3/DXF, dự toán, ảnh diễn họa và gói bàn giao. Mức dùng hiện tại: **bản nháp / hồ sơ đề xuất nội bộ: ĐẠT có điều kiện** (xem mục 6). **Phát hành thi công / chào giá: CHƯA ĐẠT**, vì dữ liệu và chữ ký của chủ dự án chưa có (0/43 ngưỡng quy chuẩn được xác nhận, đơn giá còn nhãn DEMO, chưa có bản tính của kỹ sư kết cấu, chưa có người ký). Máy không chứng nhận tuân thủ quy chuẩn.

## 2. Quy mô [ĐO]

| Hạng mục | Số |
|---|---|
| Mã Python trong `src/` | 74.603 dòng, 190 tệp |
| Mô-đun kiến trúc (`arch/`) | 71 tệp |
| Thư viện luật/dữ liệu JSON (`arch_libraries/`) | 37 tệp |
| Bộ kiểm thử | 80 tệp, 20.803 dòng; chạy 1.229 test trên `.venv-arch` |
| Commit | 451 tổng, 115 commit trước `main` trên nhánh này |
| Tài liệu | `LUONG-XU-LY.md`, kế hoạch hoàn thiện, prompt production, hướng dẫn cài Windows/Ubuntu |

## 3. Đã đạt (có bằng chứng)

1. **Chạy trọn 12 bước thật** `interior → site → build → codecheck → render → archviz → scorecard → documents → studio → requirements → decisions → package` trên bản sao `banh-cuon-cao-bang-bim` rev2, exit 0 [ĐO]. Thời gian: `archviz` 2748 s, `render` 88 s, `build` 6,9 s, các bước còn lại < 3 s; tổng khoảng 46 phút.
2. **Đầu ra mở được** [ĐO]: IFC4 (23.762 thực thể, 5 tầng, 19 không gian, 32 tường); PDF A3 9 trang; gói bàn giao gọn 32 tệp, kiểm zip không lỗi, không lẫn ảnh nháp; hai ảnh render xem bằng mắt khớp thiết kế (4 tầng, bồn cây tầng 2, cầu thang).
3. **Cổng kiểm**: dự án `nha-hang-banh-cuon-cao-bang-v037` đạt 18/18 cổng với mã hiện tại [ĐO].
4. **Nhánh lỗi** [ĐO]: thiếu `design_spec`, thiếu `check_report`, rev không tồn tại, chạy lại từ giữa, dừng giữa chừng (trạng thái `stopped`, không nửa vời): đều báo rõ, không treo.
5. **Bảo mật cục bộ** [ĐO]: thoát thư mục qua `step_files`, `renders`, `shot`, `inputs/image` bị chặn; Host lạ, POST thiếu `X-Requested-With`, sai Origin đều 403; tệp 6 MB bị từ chối (413).
6. **Hiệu năng** [ĐO, localhost, 3 lần đo]: `/`, `/studio`, `data_needs`, `step_files`, `renders`, `flow/graph`, `runs` đều ≤ 12 ms.
7. **Nhật ký**: 24 lần chạy chiếm 252 KB thư mục `flow/`; dọn theo `keep_runs` còn 5 lần = 52 KB [ĐO].
8. **Khung "Cần bạn cung cấp"** hiển thị đúng trạng thái: 1 mục đủ, 1 giả định, 4 chờ [ĐO].

## 4. Lỗi tìm ra và đã sửa trong phiên này (đều có test, đã thử đột biến, đã commit cục bộ)

| # | Lỗi | Hậu quả khi chưa sửa | Sửa |
|---|---|---|---|
| 1 | `archviz` bị giới hạn cứng 1200 s | Run thật (9/11 ảnh mất ~18 phút, đủ bộ 2748 s) bị cắt, thông báo không nói lý do | Mặc định 3600 s, chỉnh bằng `CADFABRIC_ARCHVIZ_TIMEOUT`, thông báo nêu rõ hết giờ |
| 2 | `--only` / `--skip` sai tên bước | Báo "done", không chạy gì | Báo lỗi + liệt kê bước hợp lệ |
| 3 | `data_needs` nhận `rev=../../..` | Thoát thư mục dự án | Từ chối 400 |
| 4 | Tên tệp tiếng Việt có dấu bị từ chối | Người dùng Việt không đính kèm được | Nhận chữ Unicode; vẫn chặn `../`, `/`, `\`, tên ẩn |
| 5 | Lưu chỉ tiêu quy hoạch từ 2 tab không khóa | Mất dữ liệu của nhau (test đột biến thất bại 3/3 khi bỏ khóa) | Khóa luồng |
| 6 | JSON hỏng báo "thiếu" | Gây hiểu lầm; lần lưu sau ghi đè mất dấu | Báo "lỗi" + sao lưu `.corrupt-<giờ>` |
| 7 | Nhà kho/xưởng rơi lặng lẽ vào "residential 11 kN/m²" | Kết cấu sơ bộ thấp tải | Có nhóm `warehouse`; loại công trình không nhận ra được ghi rõ trong báo cáo |
| 8 | `test_req_matrix` | Sai thứ tự sau khi thêm bước `decisions` | Sửa test |

Lưu ý về #7: 20 kN/m² cho kho là **số giả định tôi đặt tạm**, không có nguồn; kỹ sư kết cấu phải thay bằng tải hàng hóa thật.

## 5. Chưa đạt / rủi ro còn lại

**Lỗi có sẵn từ trước, không do thay đổi mới** (so với `3e64bff`, danh sách y hệt) [ĐO]:
- Python máy chủ 51 lỗi; `.venv-arch` 38 lỗi; `.venv` 20 lỗi. Nguyên nhân thấy trong log: thiếu `cadquery` (5), CAD worker crash/hết RAM (3), thiếu `pypdf` ở `.venv-arch`, vài test docqa/fabric/scene3d/materials phụ thuộc môi trường. Tôi chưa cài thư viện thiếu nên chưa biết bao nhiêu test sẽ chạy thật.

**Cổng kiểm trên dự án cũ:** `banh-cuon-cao-bang-bim` (A1, A2, A3, C1) và 3 nhà hàng cũ (A1, A2, A3) trượt cổng thang/lưu thông. Bản gốc `banh-cuon-cao-bang-bim` trượt y hệt trên mã trước thay đổi, nên đây là vấn đề thiết kế cũ chưa dựng lại, không phải hồi quy. Ba nhà hàng cũ tôi chưa chạy trên mã trước. Tiêu chí "16/16 trên demo gốc" **chưa đạt** theo đúng chữ; chỉ `v037` (18/18) đạt.

**Chưa kiểm chứng [CHƯA KIỂM]:**
- Cài lên bản đang chạy ở cổng 8900 và thử trên Windows .33 (Giai đoạn 4). Tôi cố ý không khởi động lại ứng dụng đang chạy của bạn.
- Đường ống cơ khí `plan → build → check → export` bằng cố vấn AI thật (có tốn tiền; chỉ test bằng đối tượng giả).
- Bước chấm điểm bằng mô hình ở `archviz`: máy chủ LLM `192.168.1.70:18080` đang tắt, hai lần gọi báo lỗi kết nối; pipeline vẫn chạy xong nhưng không có điểm phê bình mô hình.
- Cổng kiểm đã đối chiếu mã băm ảnh với thiết kế ở mức gói bàn giao (có cơ chế), nhưng tôi chỉ xem bằng mắt 2 ảnh, chưa tự kiểm băm từng ảnh.
- Giai đoạn 7 (kiểm va chạm 3D tổng quát, phân tích nắng/ánh sáng, gói hồ sơ xin phép, nhập kết quả kết cấu, bộ đối chiếu có KTS chấm, kiểm IFC bằng công cụ ngoài) chưa làm.

**Rủi ro vận hành:**
- Máy dùng: CPU lõi 4 từng gây segfault ngẫu nhiên (ghi chú cũ); các lần chạy phiên này không gặp.
- Đĩa dự án còn 23 GB (93%); một lần chạy đầy đủ `archviz` sinh ~94 MB gói + hàng chục ảnh PNG 7–11 MB.
- Mọi commit chưa push; một số tính năng nằm ở nhánh dài (115 commit trước `main`), khó review một lần.

## 6. Đánh giá theo hai mức dùng

| Mức | Kết luận | Điều kiện / lý do |
|---|---|---|
| Bản nháp / hồ sơ đề xuất nội bộ | **ĐẠT có điều kiện** | Đường ống chạy trọn, đầu ra mở được, lỗi được báo rõ. Điều kiện: dùng dự án dựng lại theo bộ cổng mới (như `v037`); chỉ tin kết quả đã ghi "ASSUMED" như giả định, không như kết luận |
| Phát hành thi công / chào giá | **CHƯA ĐẠT** | Cần mục a–e ở Giai đoạn 6 và chữ ký người |

## 7. Việc chủ dự án cần làm, theo ưu tiên

1. **Quyết:** có cho cài lên cổng 8900 (sẽ sao lưu + lệnh quay lại, nhưng cần khởi động lại ứng dụng) và thử trên Windows .33 không.
2. **Quyết:** có chạy đường ống cơ khí thật không (tôi sẽ nêu chi phí cố vấn AI trước khi chạy).
3. **Bật lại** máy chủ LLM `192.168.1.70:18080` nếu muốn có điểm phê bình mô hình ở `archviz`.
4. **Cung cấp** (CHỜ BẠN): văn bản quy chuẩn toàn văn + người xác nhận ngưỡng (0/43); `pricebook.json` có `source_id` và `effective_from` thật; chỉ tiêu quy hoạch + khảo sát địa chất; bản tính kết cấu của kỹ sư có chứng chỉ (kèm tải kho thật); tên và số chứng chỉ 4 vai ký (ký bằng `cadfabric arch approve`); một KTS chấm 10–20 ca đối chiếu.
5. **Cho phép push** sau khi xem 7 commit cục bộ; cân nhắc tách PR vì nhánh dài.
6. **Quyết** có cài `pypdf`/`cadquery` vào `.venv-arch` để các test hiện bị lỗi môi trường chạy thật.
