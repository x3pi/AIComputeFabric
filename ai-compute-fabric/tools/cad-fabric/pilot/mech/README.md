# Chạy thử chế độ cơ khí (26/11/2026)

Câu hỏi: với build123d trong môi trường tách riêng, model nào dựng đúng một cụm cơ khí có đề ghi đủ kích thước?

## Cách đo
- Đề: `spec.md`, hộp giảm tốc bánh răng trụ một cấp, 10 chi tiết.
- Chấm: `check.py`, 47 mục đo trên nhân OpenCascade từ BREP, chạy ở container riêng, kết quả không đưa lại cho model.
- Bộ chấm đã kiểm: `validate_grader.sh` (lời giải tay `reference.py` đạt 47/47, 8 lỗi cài cắm đều bị bắt).
- Mỗi model 3 lượt, tối đa 8 vòng, cùng lời nhắc và công cụ (`cad run`, `inspect`, `interference` của text-to-cad 0.11.17).
- Claude: `claude -p --tools ""` (chỉ văn bản), model claude-opus-5-5. Qwen: Qwen3.8-27B Q4_K_M qua gateway, tắt thinking.

## Đợt 1: model nào dựng được [ĐO]
| | Claude Opus 5.5 | Qwen3.8-27B |
|---|---|---|
| Điểm từng lượt | 47/47, 47/47, 47/47 | không build được, cả 3 lượt (8 vòng mỗi lượt) |
| Vòng đạt | vòng 1 | - |
| Thời gian mỗi lượt (gồm build và chấm) | 967 / 218 / 152 s | 959 / 770 / 2238 s |
| Chi phí | 0,33 + 0,28 + 0,19 USD | chạy tại chỗ |

Chẩn đoán Qwen (`posthoc.py`, tắt assert do chính nó viết, KHÔNG tính là điểm): file tốt nhất lượt 1 đạt 28/47, lượt 3 đạt 30/47, lượt 2 không có file chạy được trong các file đã thử.
Lỗi thấy trong log: gọi sai API build123d (`Cylinder(r=...)`, `bd.rad`, `Align.BOTTOM`, `ShapeList.volume`, `dist_to_shape`), hiểu sai `align=Align.MIN` (lệch trục), sai pha bánh răng.

## Đợt 2: giảm chi phí model lớn mà không giảm điểm [ĐO]
Cùng đề, cùng bộ chấm, 3 lượt mỗi cách. Chi phí là `total_cost_usd` do `claude` CLI báo.

| Cách | Điểm 3 lượt | USD từng lượt | USD trung bình |
|---|---|---|---|
| Haiku 5.5 một mình | 47, 47, 47 | 0,052 / 0,039 / 0,047 | 0,046 |
| Opus 5.5 `--effort low` một mình | 47, 47, 47 | 0,192 / 0,137 / 0,133 | 0,154 |
| Sonnet 5.5 một mình | **46**, 47, 47 | 0,342 / 0,195 / 0,159 | 0,232 |
| Opus thiết kế + Qwen viết (`split.py`) | 47, 47, 47 | 0,199 / 0,217 / 0,290 | 0,235 |
| Opus mặc định một mình | 47, 47, 47 | 0,332 / 0,281 / 0,190 | 0,268 |

- Các cách một mình có thêm một vòng xác nhận DONE; `split.py` không có. Riêng vòng 1 của Opus mặc định trung bình 0,199 USD, thấp hơn cách kết hợp.
- Cách kết hợp: Opus viết mô-đun 4,7 đến 6,3 nghìn ký tự (hàm phụ, chỉ dẫn gần như từng lệnh, phép kiểm), nhiều hơn cả file khi tự làm (4,3 đến 5,2 nghìn). Qwen viết khoảng 1,5 đến 1,8 nghìn.
- Mã Qwen đúng ngay lần đầu ở cả 14 việc. Lượt 3 bị chặn vì phép kiểm bánh răng do Opus viết sai; Opus được gọi 2 lần để sửa phép kiểm, mã của việc đó giữ nguyên.
- Haiku không build được ở vòng 1 cả 3 lượt, đạt 47/47 sau 1 đến 2 vòng đọc lỗi từ công cụ.
- Sonnet lượt 1 tự báo DONE khi còn sai 1 mục (hình thân khai của pinion).
- Mẫu nhỏ, chi phí cùng một cách dao động lớn (cache, độ dài suy nghĩ). Chỉ chênh lệch của Haiku nằm ngoài khoảng của mọi cách khác.
- Chưa thử: chỉ dẫn ngắn hơn cho Qwen, Opus effort thấp làm người thiết kế, đề phải tự tính kích thước, việc có nhiều mã lặp.

## Đợt 3: đề khó, hộp giảm tốc 2 cấp (`tasks/reducer2`, 129 mục) [ĐO]
Bộ chấm: lời giải tay đạt 129/129, 15 lỗi cài cắm đều bị bắt (`tasks/reducer2/validate_grader.sh`).

| Cách (1 lượt) | Điểm | USD cloud |
|---|---|---|
| Haiku + phản hồi kiểm | 129 | 0,079 |
| Haiku một mình | 122 (tự báo xong) | 0,141 |
| Opus low + phản hồi | 129 | 0,381 |
| Sonnet một mình | 129 | 0,413 |
| Sonnet + phản hồi | 129 | 0,494 |
| Opus mặc định | 129 | 0,783 |
| Opus low một mình | 129 | 0,977 |

Các lượt "+ phản hồi" đều đạt ở file đầu tiên build được, nên phản hồi kiểm chưa hề được dùng.
Qwen một mình (+ phản hồi): dừng ở vòng 7/10, chưa build được; câu trả lời bị cắt ở giới hạn 12000 token của bộ chạy.

### Qwen + model mạnh
- Opus viết lại lời giải thành file tham số (`tasks/reducer2/lib_opus.py`): 0,696 USD, một lần (cộng 0,629 USD lời giải gốc).
- `configure.py` (Qwen chỉ chỉnh khối tham số), đề mới v1 (0,55 kW, 1400 v/ph, i=12,5): **129/129**, 7 vòng, 1164 s, 0 USD cloud.
- v2: dừng giữa chừng sau vài vòng chưa build được; v3, cách "bản mẫu + cố vấn" (`advisor_runs.sh`): chưa chạy.
- Mỗi con số là 1 lượt.

Lỗi bộ chạy đã sửa: gọi Qwen không streaming bị gateway trả 502 sau 120 s rồi gọi lại, nên thời gian Qwen ở đợt 1 và 2 bị đội lên (điểm không đổi).

## Giới hạn
- Một đề duy nhất, ghi đủ mọi kích thước. Chưa đo việc tự suy ra kích thước, đọc bản vẽ, hay đề mơ hồ.
- Đề và bộ chấm do một model Claude (khác bản được đo) viết.
- Opus đạt ngay vòng 1, trước khi thấy phản hồi công cụ; phản hồi lỗi chỉ thấy rõ tác dụng ở Haiku (đợt 2). Chưa tách riêng tác dụng của text-to-cad so với chạy Python thường.
- Qwen không có công cụ tra API; vòng 1 của cả 3 lượt bị mất vì nó trả lời "tôi sẽ khám phá môi trường"; chưa thử CadQuery, chưa bật thinking. Kết quả là của tổ hợp Qwen + build123d + bộ chạy này.
- Đạt đề chưa có nghĩa là chế tạo được: đề không yêu cầu then, định vị dọc trục, phớt, chốt định vị.
- `cad step dfm` (CNC 3 trục, nhôm) trên file lượt 3: lỗi khe hẹp và góc sắc ở hai bánh răng (bánh răng thường không phay bằng dao ngón), vỏ nắp có cảnh báo lỗ sâu quá 4 lần đường kính.

## Chạy lại
```bash
docker build -t cadfabric-mech-pilot - < Dockerfile      # cần mạng một lần
sh validate_grader.sh
python3 pilot.py --model claude --rep 1                  # hoặc --model qwen; thêm --claude-model sonnet|haiku, --effort low
sh baselines.sh                                          # ba mốc Claude rẻ hơn
python3 split.py --rep 1                                 # Claude thiết kế, Qwen viết
```
Mã do model sinh ra chỉ chạy trong container `--network none`. Kết quả nằm ở `runs/` (không đưa vào git).
Xoá: `docker rmi cadfabric-mech-view cadfabric-mech-pilot`.
`skill/` là hai tài liệu tham khảo lấy từ github.com/earthtojake/text-to-cad (MIT, xem `skill/LICENSE.text-to-cad`).
