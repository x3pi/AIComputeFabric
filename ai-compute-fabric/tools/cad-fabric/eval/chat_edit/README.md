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
