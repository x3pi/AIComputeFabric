# Phân loại va chạm cứng ARC–MEP trên 9 dự án (13/12/2026)

Nhãn: **ĐO** = chạy thật · **ĐỌC** = suy từ mã/quy tắc · **CHƯA KIỂM** = chưa xác nhận bởi người. Dữ liệu: 9 dự án sinh tự động (không phải dự án thật), IFC dựng bởi bước `build`, va chạm tính bằng giao khối chính xác. Tệp: `ketqua-chay-9-loai/triage.json`, mã `triage_all.py`.

## 1. Kết quả (ĐO)

Cột "cứng" gồm các va chạm hard giữa kiến trúc và cơ điện; "mềm" là cặp đã khai báo cho phép (đèn/ổ cắm/tủ lắp âm tường–sàn) nên không tính là lỗi.

| Dự án | ARC–MEP cứng | Cắt ngang tường/sàn (cần lỗ chờ) | Nằm trọn trong tường/sàn (≥80% đoạn) | Lỗi bố trí khả năng cao (dây/ống xuyên khung cửa) | Cần xem | ARC–MEP mềm (cho phép) |
|---|---|---|---|---|---|---|
| clinic | 149 | 132 | 14 | 0 | 3 | 251 |
| fnb_shophouse | 129 | 115 | 13 | 0 | 1 | 176 |
| high_rise_tower | 1011 | 780 | 47 | 149 | 35 | 1976 |
| kindergarten | 106 | 94 | 12 | 0 | 0 | 202 |
| light_industrial | 210 | 195 | 10 | 2 | 3 | 240 |
| mini_hotel | 312 | 279 | 25 | 0 | 8 | 350 |
| office | 189 | 166 | 11 | 12 | 0 | 290 |
| townhouse | 143 | 132 | 9 | 0 | 2 | 83 |
| villa | 221 | 212 | 6 | 0 | 3 | 216 |
| **Tổng 9 dự án** | **2470** | **2105** | **147** | **163** | **55** | **3784** |

**Đọc kết quả:** trong 2.470 va chạm cứng ARC–MEP, **2.105 (85%) là ống/dây cắt ngang tường hoặc sàn mà mô hình chưa khoét lỗ** — việc cần là đặt lỗ chờ/ống lồng, không phải sửa thiết kế. **147 (6%)** nằm trọn trong tường/sàn (đi âm có chủ ý hay vẽ sai tuyến, cần người xác định). **163 (7%)** là lỗi bố trí khả năng cao: gần như toàn bộ là dây điện (`COND-POWER`) đi xuyên khung cửa sổ — tập trung ở tháp 9 tầng (149) và office (12). **55 (2%)** còn lại cần xem (thiết bị cắm vào tường–sàn, lưới không kín). 3.784 va chạm mềm được coi là cho phép theo `clash_rules.json`.

Số lỗ chờ thật sự cần làm nhỏ hơn số va chạm: nhiều tuyến cắt cùng một tường/sàn. Số cấu kiện chủ bị xuyên (toàn dự án, mọi bộ môn) ở loại "cắt ngang": clinic 21, fnb_shophouse 15, tháp 85, kindergarten 14, light_industrial 15, mini_hotel 41, office 25, townhouse 15, villa 17.

## 2. Toàn bộ va chạm (mọi cặp bộ môn) theo loại phân loại — ĐO

| Loại phân loại | Số va chạm (cộng 9 dự án) |
|---|---|
| tiep_xuc_cho_phep | 3784 |
| xuyen_vach_san | 2105 |
| xuyen_dam_cot | 976 |
| thiet_bi_trung_dam_cot | 440 |
| chua_chung_minh | 293 |
| day_xuyen_cua | 163 |
| nam_trong_vach_san | 147 |
| kien_truc_trung_ket_cau | 144 |
| thiet_bi_trong_vach_san | 44 |
| khac | 11 |
| xuyen_mong | 10 |

Tổng khớp với `counts.total` của từng dự án (kiểm bằng test: mỗi va chạm vào đúng một loại).

## 3. Cách phân loại (ĐỌC — quy tắc là DỮ LIỆU, `arch_libraries/coordination/clash_triage.json`)

- Dựa vào cặp lớp IFC (ống/dây/ống gió × tường/sàn; thiết bị × dầm/cột; cửa/lan can × dầm/cột…) và, khi giao khối chính xác, **tỉ lệ thể tích đoạn MEP nằm trong cấu kiện kia** (`a_inside_frac`/`b_inside_frac`, trường mới của `clash3d`). Cắt ngang → ít phần trăm; nằm trong → gần 100%.
- Mỗi va chạm vào **đúng một** loại; không bỏ va chạm nào; không đổi ngưỡng để làm số đẹp hơn. Thứ tự ưu tiên: kết cấu (dầm/cột/móng) cao hơn lỗ chờ.
- Bước `coordination` giờ ghi `build/clash_triage.json` và nới giới hạn báo cáo từ 500 lên 20.000 (tunable `arch.clash_report_max`) để phân loại đủ danh sách. Trước đó báo cáo chỉ liệt kê 500 va chạm đầu nên tháp 9 tầng (4.135 va chạm) bị cắt.
- 5 test (đột biến: bỏ điều kiện tỉ lệ → test hỏng, đã thử).

## 4. Giới hạn — nói thẳng

1. **CHƯA KIỂM bởi người**: "cần lỗ chờ" là suy luận vật lý (ống cắt ngang tường/sàn thường cần lỗ chờ), quy tắc mang nhãn ASSUMED. Kỹ sư cơ điện/kết cấu phải duyệt từng loại, nhất là vách ngăn cháy và sàn có yêu cầu chống thấm.
2. Mô hình tự sinh có thể khác dự án thật: ống xuyên sàn ở bản này là chỗ **mô hình chưa khoét lỗ**, không chứng minh gì về dự án người thiết kế.
3. "Nằm trọn trong" và "lỗi bố trí" là gợi ý ưu tiên xem, không phải kết luận lỗi.
4. Quy tắc mới chỉ chỉnh dựa trên 9 mô hình này và 2 bộ IFC Revit trước đó; chưa đo trên bộ có đáp án do người đánh dấu. Chưa có phép đo "phân loại đúng bao nhiêu %".
5. Phần MEP–STR và ARC–STR cũng được phân loại (xem mục 2) nhưng báo cáo này chỉ đào sâu ARC–MEP theo yêu cầu.
6. Giao diện chưa hiển thị `clash_triage.json`; hiện chỉ có tệp và dòng log.
