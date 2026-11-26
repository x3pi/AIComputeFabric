# Chạy thử chế độ cơ khí (26/11/2026)

Câu hỏi: với build123d trong môi trường tách riêng, model nào dựng đúng một cụm cơ khí có đề ghi đủ kích thước?

## Cách đo
- Đề: `spec.md`, hộp giảm tốc bánh răng trụ một cấp, 10 chi tiết.
- Chấm: `check.py`, 47 mục đo trên nhân OpenCascade từ BREP, chạy ở container riêng, kết quả không đưa lại cho model.
- Bộ chấm đã kiểm: `validate_grader.sh` (lời giải tay `reference.py` đạt 47/47, 8 lỗi cài cắm đều bị bắt).
- Mỗi model 3 lượt, tối đa 8 vòng, cùng lời nhắc và công cụ (`cad run`, `inspect`, `interference` của text-to-cad 0.11.17).
- Claude: `claude -p --tools ""` (chỉ văn bản), model claude-opus-5-5. Qwen: Qwen3.8-27B Q4_K_M qua gateway, tắt thinking.

## Kết quả [ĐO]
| | Claude Opus 5.5 | Qwen3.8-27B |
|---|---|---|
| Điểm từng lượt | 47/47, 47/47, 47/47 | không build được, cả 3 lượt (8 vòng mỗi lượt) |
| Vòng đạt | vòng 1 | - |
| Thời gian mỗi lượt (gồm build và chấm) | 967 / 218 / 152 s | 959 / 770 / 2238 s |
| Chi phí | 0,33 + 0,28 + 0,19 USD | chạy tại chỗ |

Chẩn đoán Qwen (`posthoc.py`, tắt assert do chính nó viết, KHÔNG tính là điểm): file tốt nhất lượt 1 đạt 28/47, lượt 3 đạt 30/47, lượt 2 không có file chạy được trong các file đã thử.
Lỗi thấy trong log: gọi sai API build123d (`Cylinder(r=...)`, `bd.rad`, `Align.BOTTOM`, `ShapeList.volume`, `dist_to_shape`), hiểu sai `align=Align.MIN` (lệch trục), sai pha bánh răng.

## Giới hạn
- Một đề duy nhất, ghi đủ mọi kích thước. Chưa đo việc tự suy ra kích thước, đọc bản vẽ, hay đề mơ hồ.
- Đề và bộ chấm do một model Claude (khác bản được đo) viết.
- Claude đạt ngay vòng 1, trước khi thấy phản hồi công cụ: lượt thử này KHÔNG cho thấy text-to-cad có giúp ích hay không.
- Qwen không có công cụ tra API; vòng 1 của cả 3 lượt bị mất vì nó trả lời "tôi sẽ khám phá môi trường"; chưa thử CadQuery, chưa bật thinking. Kết quả là của tổ hợp Qwen + build123d + bộ chạy này.
- Đạt đề chưa có nghĩa là chế tạo được: đề không yêu cầu then, định vị dọc trục, phớt, chốt định vị.
- `cad step dfm` (CNC 3 trục, nhôm) trên file lượt 3: lỗi khe hẹp và góc sắc ở hai bánh răng (bánh răng thường không phay bằng dao ngón), vỏ nắp có cảnh báo lỗ sâu quá 4 lần đường kính.

## Chạy lại
```bash
docker build -t cadfabric-mech-pilot - < Dockerfile      # cần mạng một lần
sh validate_grader.sh
python3 pilot.py --model claude --rep 1                  # hoặc --model qwen
```
Mã do model sinh ra chỉ chạy trong container `--network none`. Kết quả nằm ở `runs/` (không đưa vào git).
Xoá: `docker rmi cadfabric-mech-view cadfabric-mech-pilot`.
`skill/` là hai tài liệu tham khảo lấy từ github.com/earthtojake/text-to-cad (MIT, xem `skill/LICENSE.text-to-cad`).
