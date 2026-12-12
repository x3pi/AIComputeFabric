# Prompt giao cho agent: hoàn thành production cho cadfabric (luồng kiến trúc)

Đưa nguyên văn tài liệu này cho agent. Thư mục làm việc: `ai-compute-fabric/tools/cad-fabric`, nhánh `feat/cadfabric-mech-mode`. Tham khảo thêm: `docs/KE-HOACH-HOAN-THIEN-LUONG-KIEN-TRUC.md`, `docs/LUONG-XU-LY.md` (mục 8).

## MỤC TIÊU

Đưa cadfabric (đường ống kiến trúc 12 bước) tới trạng thái production theo định nghĩa ở mục "TIÊU CHÍ XONG". Trả lời bằng tiếng Việt.

## QUY TẮC LÀM VIỆC (bắt buộc)

- Ghi rõ mỗi con số là ĐO hay ƯỚC. Không bịa số, không "dự kiến", không nói đã xong khi chưa chạy.
- Việc nào bất khả thi hoặc cần dữ liệu/chữ ký của chủ dự án thì nói ngay từ đầu giai đoạn đó, đánh dấu "CHỜ BẠN", làm phần còn lại, không tự điền.
- Không commit/push khi chưa hỏi (riêng giai đoạn 1 đã được phép commit cục bộ theo nhóm, không push).
- Không kill ứng dụng của người dùng; dừng tiến trình do mình tạo bằng pid (không dùng `pkill -f`). Ứng dụng đang cài ở cổng 8900 chỉ được đụng ở giai đoạn 4 và phải có bản sao lưu + lệnh quay lại.
- Sau mỗi lần thử đột biến (sửa mã để xem test có bắt không) phải khôi phục và xóa `__pycache__`.
- Loại trừ hạ tầng trước khi đổ lỗi cho mô hình (GPU/VRAM, đĩa, RAM, tiến trình treo).
- Không làm lại bước đã xong và đã kiểm; nói rõ bước nào làm lại và vì sao.
- Mỗi giai đoạn kết thúc bằng báo cáo ngắn: đã làm, bằng chứng (lệnh + kết quả), chưa làm, rủi ro. Chỉ dừng hỏi khi gặp quyết định thật sự của chủ dự án.
- Máy chạy test: python máy chủ không có pytest/thư viện, dùng `PYTHONPATH=src python3 -m unittest …`; test kiến trúc dùng `.venv-arch/bin/python`; ứng dụng chạy bằng `.venv/bin/python -m cadfabric app …`.

## GIAI ĐOẠN 1 — Bảo toàn công việc

1. Chạy `git status`; commit thay đổi hiện tại thành nhóm: (a) luồng 4 bước mới + `data_needs` + sửa cổng A2 + test; (b) API/CLI; (c) giao diện; (d) tài liệu. Thông điệp commit theo mẫu các commit trước, kết thúc bằng dòng `Co-Authored-By` theo hướng dẫn của phiên.
2. Xác nhận cây sạch. Chưa push.

## GIAI ĐOẠN 2 — Kiểm chứng toàn bộ (không bỏ qua lỗi)

1. Chạy TOÀN BỘ bộ test trên cả python máy chủ và `.venv-arch`. Phân loại từng lỗi: (i) có sẵn từ trước (thiếu thư viện, `pypdf`…): chứng minh bằng cách chạy trên bản trước; (ii) do thay đổi mới. Sửa nhóm (ii) tới hết. Nhóm (i): liệt kê, và cài thư viện thiếu vào đúng venv nếu được để chúng chạy thật, không để "bỏ qua".
2. Chạy lại kiểm tương phản giao diện (studio + chat) và `tests/test_theme.py`.
3. Chuẩn: 0 test lỗi do thay đổi mới; danh sách lỗi có sẵn nêu rõ số lượng và nguyên nhân.

## GIAI ĐOẠN 3 — Chạy trọn luồng thật trên dự án thật

1. Chọn dự án kiến trúc thật (nếu cần, hỏi chủ dự án; mặc định dùng bản sao dự án demo). Kiểm hạ tầng trước: RAM trống, VRAM, đĩa, Blender chạy được, GPU không bị ứng dụng khác chiếm.
2. Chạy đủ 12 bước bằng bộ chạy thật (không giả lập): `interior → site → build → codecheck → render → archviz → scorecard → documents → studio → requirements → decisions → package`, bằng `cadfabric pipeline run` hoặc nút trên `/studio`. Ghi thời gian từng bước (đo), dung lượng đầu ra, và mọi cảnh báo hợp đồng vào/ra.
3. Kiểm đầu ra thật: mở ảnh render/diễn họa, kiểm khớp thiết kế (mã băm ảnh khớp bản thiết kế), IFC mở được, PDF A3 mở được, thuyết minh và danh mục bản vẽ đủ tệp, gói bàn giao không lẫn ảnh nháp.
4. Dựng lại dự án demo gốc để xác nhận cổng A2 và 15 cổng còn lại (16/16).
5. Thử các nhánh lỗi: thiếu `design_spec`, thiếu `check_report`, dừng giữa chừng bằng nút Dừng, chạy lại từ giữa. Mỗi nhánh phải báo lỗi rõ, không treo, không để trạng thái nửa vời.
6. Đường ống cơ khí: chạy thật `plan → build → check → export` trên một yêu cầu đơn giản (cần cố vấn AI và hộp cát CadQuery). Nếu cố vấn AI tốn tiền thì nêu chi phí ước và hỏi chủ dự án trước khi chạy. Không chạy được thì ghi "chưa kiểm chứng".

## GIAI ĐOẠN 4 — Cài đặt và Windows

1. Sao lưu bản cài ở cổng 8900 (đường dẫn + checksum) và ghi lệnh quay lại.
2. Dựng gói cài (cùng cách đã dùng cho bộ cài Windows ngoại tuyến), cài lên bản 8900, kiểm: trang chủ, `/studio`, khung "Cần bạn cung cấp", chạy một bước, token tắt trên localhost.
3. Thử trên máy Windows .33 theo quy trình cũ: cài, mở, chạy một dự án; kiểm nút "Khung chat" (cửa sổ pywebview), đường dẫn có dấu tiếng Việt, dừng tiến trình đúng. Không với tới Windows thì ghi "chưa kiểm chứng trên Windows".
4. Có lỗi thì quay lại bản sao lưu và báo.

## GIAI ĐOẠN 5 — Độ bền vận hành

1. Giới hạn và dữ liệu xấu: tệp tải lên (5 MB), tên tệp có dấu/đường dẫn lạ, hai tab cùng lưu chỉ tiêu quy hoạch, đĩa đầy (mô phỏng bằng thư mục nhỏ), JSON hỏng trong `inputs/data` → không sập, báo rõ.
2. Bảo mật cục bộ: Host allow-list, CSRF, token khi `--allow-remote`, thoát thư mục (`../`, đường dẫn tuyệt đối) ở mọi API mới (`data_needs`, `step_files`, `renders`). Dùng skill `security-review` cho phần thay đổi.
3. Hiệu năng ở dự án thật: thời gian mở `/studio`, API `data_needs`, `step_files`; liệt kê số đo, không ước.
4. Nhật ký: lịch sử chạy dọn theo `keep_runs`, không phình đĩa; ghi dung lượng thư mục `flow/` sau 20 lần chạy.
5. Nghi vấn đã biết: giả định kết cấu "residential, 11 kN/m²" cho nhà kho. Đọc `arch/struct_presize.py`, xác nhận hay bác bỏ bằng mã/dữ liệu, sửa nếu là lỗi thật và có test.

## GIAI ĐOẠN 6 — Dữ liệu và chữ ký của chủ dự án (CHỜ BẠN, không tự làm thay)

Gửi chủ dự án một danh sách ngắn, đánh số, mỗi mục nói rõ: cần gì, đặt ở đâu, dùng ở bước nào:

- a. Văn bản quy chuẩn/tiêu chuẩn toàn văn cho loại công trình đầu tiên + người xác nhận từng ngưỡng (hiện 0/43 `VERIFIED`). Khi nhận: đối chiếu từng ngưỡng với điều khoản, cập nhật `design_rules.json` văn phòng với `status: VERIFIED` + điều khoản; ngưỡng không tìm được điều khoản thì giữ `ASSUMED`.
- b. `pricebook.json` có `source_id` và `effective_from` thật (thay bộ DEMO).
- c. Khảo sát địa chất/địa hình; chỉ tiêu quy hoạch + tên giấy tờ.
- d. Bản tính kết cấu của kỹ sư có chứng chỉ.
- e. Tên và số chứng chỉ 4 vai ký. Chữ ký thực hiện bằng `cadfabric arch approve`; agent không ký thay.
- f. Một KTS chấm bộ đối chiếu 10–20 ca (đúng/sai từng cổng, điểm từng mục).

Khi một mục đến: nối vào luồng và kiểm, khung "Cần bạn cung cấp" chuyển sang "đủ", bước liên quan đổi kết quả. Mục chưa đến thì để trạng thái thiếu, không giả lập.

## GIAI ĐOẠN 7 — Bước còn thiếu so với chuẩn nghề

Làm theo thứ tự; mỗi bước có hợp đồng vào/ra, test, và MỘT ca có đáp án để đối chiếu số đo.

1. `coordination`: kiểm va chạm 3D tổng quát KT–KC–MEP trên IFC, xuất CSV/BCF.
2. `analysis`: giờ nắng/bóng đổ và ánh sáng ngày; kiểm độ chính xác bằng một ca có đáp án trước khi tin.
3. `permit_pack`: gói hồ sơ xin phép, CHỈ khi chủ dự án cung cấp danh mục thành phần và mẫu hiện hành; chưa có thì dừng và nói.
4. `structure_check`: xuất mô hình giải tích cho kỹ sư và nhập kết quả về để đối chiếu; không tự thay kỹ sư tính.
5. Bộ đối chiếu (golden set): khi có KTS chấm, chạy và báo tỉ lệ đồng thuận; cập nhật mỗi khi đổi luật.
6. Kiểm IFC bằng bộ kiểm/bộ xem độc lập (`ifcopenshell` validate hoặc phần mềm ngoài); không có công cụ thì ghi "chưa kiểm chứng ngoài".

## TIÊU CHÍ XONG

Đạt hết mới được nói "sẵn sàng production"; thiếu mục nào thì nói đúng mục đó.

- [ ] Mọi thay đổi đã commit cục bộ; push chỉ khi chủ dự án đồng ý.
- [ ] Toàn bộ test: 0 lỗi do thay đổi mới; lỗi có sẵn được liệt kê kèm nguyên nhân.
- [ ] Đã chạy trọn 12 bước thật trên một dự án thật, đầu ra kiểm bằng mắt/công cụ, có số đo thời gian.
- [ ] 16/16 cổng đạt trên dự án demo gốc sau dựng lại.
- [ ] Bản cài 8900 đã cập nhật, có sao lưu và lệnh quay lại; Windows đã thử hoặc ghi rõ chưa thử.
- [ ] Các nhánh lỗi, giới hạn tải lên, bảo mật đường dẫn đã được thử.
- [ ] Khung "Cần bạn cung cấp" nêu mục đã đủ và mục còn chờ chủ dự án.
- [ ] Kết luận cuối ghi riêng 2 mức:
  1. "Dùng cho bản nháp / hồ sơ đề xuất nội bộ": đạt hay chưa.
  2. "Dùng phát hành thi công / chào giá": chỉ đạt khi a–e ở giai đoạn 6 đã đủ và có chữ ký người.

Máy không chứng nhận tuân thủ quy chuẩn.

## BÁO CÁO CUỐI

Một bảng: từng tiêu chí → trạng thái (ĐẠT / CHƯA / CHỜ BẠN) → bằng chứng. Sau bảng là danh sách việc cần chủ dự án làm, theo thứ tự ưu tiên.
