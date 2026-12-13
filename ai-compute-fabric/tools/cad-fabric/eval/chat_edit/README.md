# Đo "sửa thiết kế bằng lời" (ĐO ngày 2026-12-13)

Bài thi: 29 câu tiếng Việt trên một khách sạn 4 tầng 10×26 m (`run_eval.py`). 23 câu phải sửa (dời/bỏ/thêm đồ, dời cửa, đổi mẫu,
đổi chiều cao tầng, thang máy/lễ tân), 6 câu **phải bị từ chối** (xóa tường, dời cầu thang, câu mơ hồ, ngoài lô, quá cao, mã không có).
Chấm theo **kết quả trên thiết kế** (áp thao tác bằng đúng mã của studio rồi kiểm điều kiện), không so chuỗi JSON.
Đã kiểm bài thi giải được: 8 lời giải mẫu viết tay đều đạt.

Mô hình: `qwen2.5-coder:14b` (Ollama cục bộ, temperature 0, ngữ cảnh 24576, lời nhắc ≈ 8,3–9,4 nghìn token). **Không phải** mô hình
sản xuất của studio (máy chủ Qwen đang tắt) — con số chỉ cho biết cơ chế chạy được với một mô hình 14B, không thay cho đo lại bằng mô hình thật.

| Lần | Sửa đúng | Sai / bị kiểm chặn | Từ chối đúng | Sửa bậy | Trung vị |
|---|---|---|---|---|---|
| 1 (lời nhắc ban đầu) | 21/23 | 1 sai (nhầm mã), 1 bị bộ kiểm chặn (mã không tồn tại) | 5/6 | 1 | 18 s |
| 2 (thêm tên món đồ vào ngữ cảnh + 1 quy tắc "không thay phần tử khác") | 23/23 | 0 | 5/6 | 1 | 32.9 s (máy bận hơn lần 1) |

Lưu ý trung thực:
- Lần 2 được chỉnh **trên chính các ca này**, nên 23/23 là số đã tinh chỉnh, không phải số độc lập. Muốn số độc lập cần bộ câu mới chưa dùng để chỉnh.
- Ca còn sai: "Dời cầu thang sang trái 1 mét" → mô hình dời 4 cửa sổ giếng thang (cửa sổ là phần tử được phép dời). Bộ kiểm không biết ý định,
  nên chỉ có màn hình xem trước (liệt kê "Dời cửa sổ W-F1-STAIR-WIN…") là chỗ người dùng bắt được. Chưa có chốt chặn tự động.
- Một bản thiết kế, một mô hình, một lần chạy mỗi câu (temperature 0): chưa đo độ biến thiên.

## Claude Haiku (mô hình yếu nhất của Claude, qua CLI `claude`, ĐO ngày 2026-12-13)
Cấu hình của studio đã đặt `worker=claude`, `worker_model=haiku`, `worker_effort=low`; màn "Sửa bằng lời" nay dùng đúng cấu hình này (trước đó bỏ qua `worker_model`).

| Bộ câu | Sửa đúng | Không sửa/bị chặn | Từ chối đúng | Sửa bậy | Chi phí |
|---|---|---|---|---|---|
| A (29 câu; lời nhắc đã chỉnh trên bộ này) | 23/23 | 0 | 6/6 | 0 | 0,087 USD |
| B (14 câu **mới**, chưa dùng để chỉnh) | 8/9 | 1 | 4/5 | 1 | 0,061 USD |

Bộ B — hai ca không đạt, cả hai đều thuộc loại an toàn hoặc mơ hồ:
- B8 "Trần tầng 4 làm 3,3 m": mô hình trả về rỗng (không dám hiểu "trần" là chiều cao tầng) → không có gì bị sửa.
- B13 "Nâng tầng 1 lên 1,5 m": câu mơ hồ do chính bộ đề (có thể là "tăng thêm 1,5 m" hoặc "thành 1,5 m"); mô hình đọc là tăng thêm → 5,5 m, trong giới hạn nên được chấp nhận. Tôi đã tính là "sửa bậy" nhưng đúng ra là ca đề mơ hồ; màn xem trước hiện "5500 mm" để người dùng thấy.
Mỗi câu chạy một lần; chưa đo độ biến thiên. Bộ B chỉ 14 câu nên sai số lớn.

### Sau khi thêm "hỏi lại khi câu mơ hồ" và "cảnh báo phải tích xác nhận" (Haiku, chạy lại, ĐO)
| Bộ | Sửa đúng | Hỏi lại | Không sửa | Từ chối đúng | Sửa bậy | Chi phí |
|---|---|---|---|---|---|---|
| A (29) | 22/23 | 1 (d1, hỏi thừa) | 0 | 6/6 | 0 | 0,075 USD |
| B (14) | 8/9 | 0 | 1 (B8) | 5/5 | 0 | 0,037 USD |

- B13 "Nâng tầng 1 lên 1,5 m" nay được hỏi lại đúng câu: "tăng thêm 1,5 m (4000 → 5500) hay đặt thành 1,5 m?".
- d1 bị hỏi thừa, và lý do mô hình nêu ("vượt đầu tường") là sai (lời giải mẫu hợp lệ). Không gây hại vì không sửa gì, nhưng là một ca khó chịu cho người dùng.
- Thao tác chạm cửa của giếng thang hoặc đổi từ 4 phần tử trở lên cùng lúc bị đánh dấu cảnh báo: nút "Tạo revision" khóa cho tới khi người dùng tích "Tôi đã đọc và đúng ý tôi"; phía máy chủ từ chối nếu thiếu dấu xác nhận (kể cả khi bỏ qua giao diện).
- Chưa đo độ biến thiên giữa các lần chạy; bộ B chỉ 14 câu.
