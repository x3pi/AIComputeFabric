# Kế hoạch hoàn thiện cadfabric (bản 2)

Căn cứ: `BAO-CAO-DANH-GIA-DU-AN-CADFABRIC.pdf` (12/12/2026), `DANH-GIA-THAY-THE-DICH-VU-CHUYEN-NGHIEP.pdf` (13/12/2026), phiên bản 0.36.0, nhánh `feat/cadfabric-mech-mode`; cộng với đọc mã `arch/data_needs.py`, `web_arch.py`.

Nhãn: **ĐO** = đã chạy/đếm · **ĐỌC** = đọc từ mã/tài liệu · **CHƯA KIỂM** = chưa làm được. Không có số ngày/tháng vì chưa có dữ liệu để ước tính.

> **Thay đổi so với bản 1:** bản 1 liệt kê "quyết định cần chủ dự án chốt" (chọn loại công trình, tìm KTS, tìm người ký…). Sai hướng. Đây là cadfabric là **sản phẩm**: việc nào cần dữ liệu hay người ngoài thì **pipeline phải tự nêu ra cho người dùng ở lúc vận hành** (khung "Cần bạn cung cấp", bước `decisions`), không phải câu hỏi cho người làm dự án. Kế hoạch này chỉ gồm việc **đội phát triển làm trong mã/dữ liệu**.

---

## 0. Nhận định

Hai báo cáo thống nhất: chưa thay được dịch vụ chuyên nghiệp. Phần "chưa" chia hai loại:

| Loại | Ví dụ | Cách xử lý trong kế hoạch này |
|---|---|---|
| **Pipeline chưa đòi/ghi nhận đủ** thứ cần từ bên ngoài | quy chuẩn 0/43 chưa có người xác nhận, thủ tục địa phương, nhà bên cạnh, so với người thật | Thêm/hoàn thiện mục trong khung "Cần bạn cung cấp" + cổng chặn ở bước liên quan (W1–W3) |
| **Phần mềm thật sự còn thiếu** | bản vẽ thi công chi tiết, suy tường ngoài 25/32, quy tắc va chạm mới chỉnh trên 2 bộ, nợ hardcode, độ ổn định | Viết mã + test + đột biến (W4–W6) |

Phần bên ngoài (KTS, người ký, đơn giá, bản tính) **không phải việc của đội phát triển phải đi tìm**; việc của ta là làm cho pipeline: (a) nói rõ cần gì, vì sao, đặt ở đâu; (b) không giả vờ có khi chưa có; (c) ghi lại ai cung cấp/xác nhận, khi nào; (d) chặn phát hành khi thiếu.

---

## 1. Hiện trạng (rút từ hai báo cáo + đọc mã)

**Đã chắc (ĐO):** pipeline 16 bước chạy trọn 48 phút trên dự án mẫu; IFC4 23.762 thực thể, 0 vi phạm EXPRESS; 18/18 cổng; va chạm 3D, ghép nhiều IFC, nắng, nhập IFC (2 IFC Revit công khai), kiểm kết cấu đối chiếu, hồ sơ phép 13 mục; 1.274 + 1.152 test, 0 lỗi do thay đổi mới (33 và 20 lỗi có sẵn); cơ khí 9/9 bước trên 1 bài đơn giản.

**Khung "Cần bạn cung cấp" hiện có 7 mục (ĐỌC `data_needs.py`):** `planning_cert` (bước site), `site_location` (sun), `site_survey` (site), `norm_verification` (codecheck), `unit_prices` (build), `structure_calc` (build), `signers` (decisions). Mỗi mục có: bước dùng, vì sao, cách cung cấp, trạng thái (đủ / giả định / thiếu / lỗi), nơi đặt tệp.

**Còn hở (ĐO/CHƯA KIỂM):** quy chuẩn 0/43 xác nhận; đơn giá DEMO; nắng dựa toạ độ giả định và chưa có nhà bên cạnh; hồ sơ phép sẵn sàng nộp = KHÔNG, chưa đối chiếu thủ tục địa phương; chưa có phép so máy–người; suy tường ngoài 25/32; không khôi phục cầu thang/lan can/MEP/mặt dựng khi nhập IFC; quy tắc "tiếp xúc có chủ ý" mới chỉnh trên 2 bộ; tải kho 20 kN/m² là giả định không nguồn; chi phí worker yếu dao động 0,04–0,14 USD; còn 145 phép so ngưỡng hình học chưa phân loại, 37 danh sách từ khóa, 22 timeout mặc định, 4 `time.sleep`; 8900 chưa chạy thử bước thật (tránh ghi vào dự án thật); nhánh hơn `main` 126 commit, chưa push; đĩa 93%.

---

## 2. Nguyên tắc

1. **Pipeline nêu nhu cầu, không bắt hỏi.** Mọi thứ cần từ người dùng là một mục `data_needs` có đủ: vì sao, đặt ở đâu, trạng thái. Không khảo sát, không phỏng vấn.
2. **Không giả lập người.** Xác nhận, chấm điểm, ký phải có tên người thật; mô hình không đóng vai họ. Phần mềm ghi lại ai/khi nào, không tự điền.
3. **Thiếu thì nói thiếu.** Không dùng số mặc định rồi gọi là "đạt". Trạng thái "giả định" phải hiện cạnh mọi kết quả phụ thuộc nó.
4. **Tổng quát, không hardcode.** Quy tắc nằm trong JSON có ghi đè theo văn phòng/thiết kế; thông số vận hành trong `tunables.json`; không gắn cứng loại công trình hay địa phương.
5. **Mỗi sửa có test và thử đột biến** (xoá `__pycache__` sau khi khôi phục).
6. **Số đo trước, nhận định sau.** Không đưa số ước lượng.
7. **Phân biệt hạ tầng với mô hình** trước khi đổ lỗi chất lượng.
8. **Không push và không chạy bước tốn phí trên dự án thật khi chưa được đồng ý** (đây là quy tắc sẵn có, không phải câu hỏi mới).

---

## 3. Các làn việc (tất cả là việc dev)

### W1 — Hoàn thiện khung "Cần bạn cung cấp" (nơi pipeline nói cần gì)

Hiện 7 mục. Bổ sung và làm chặt:

| # | Việc | Nghiệm thu |
|---|---|---|
| 1.1 | Mục mới `permit_local`: "Thủ tục hồ sơ của địa phương nộp". Người dùng chọn/đặt địa phương và tải danh mục thủ tục; `permit_requirements.json` hiện là bản tham khảo chung, mục này đánh dấu rõ **chưa đối chiếu** tới khi có tệp + người đối chiếu | `permit` không bao giờ ghi "sẵn sàng nộp" khi mục này chưa đủ; test + đột biến |
| 1.2 | Mục mới `site_context`: nhà bên cạnh/đối diện, cây (khối đơn giản nhập hoặc nạp IFC khối). Bước `sun` đọc khi có; khi không có thì ghi "cận trên, chưa xét bối cảnh" ngay trên kết quả | Có ca test nhà đối diện che nắng khớp đáp án giải tích |
| 1.3 | Mục mới `peer_package` (tuỳ chọn): người dùng tải bản của người làm (KTS/đơn vị thiết kế) cho cùng đề bài để so — xem W2 | Mục chỉ hiện ở chế độ so; không chặn luồng thường |
| 1.4 | Mục `structure_calc`: tải kho/hoạt tải nhận từ bản tính; khi chưa có thì giả định 20 kN/m² phải **hiện đỏ trong báo cáo kết cấu và danh sách thiếu**, không chỉ nằm trong mã | Test: có giả định → xuất hiện ở khung và ở `permit` |
| 1.5 | Mỗi mục ghi **ai cung cấp/xác nhận, khi nào, băm tệp**; sửa sau khi đã duyệt làm vô hiệu chữ ký liên quan | Log không sửa lặng lẽ; test chữ ký khớp vân tay thiết kế |
| 1.6 | Trên `/studio`, mỗi bước hiện đúng các mục còn thiếu của nó (đã có `for_step`) và chặn bước phát hành khi mục *blocking* chưa đủ | Chụp lại khung ở 4 trạng thái (đủ/giả định/thiếu/lỗi) |

### W2 — Chế độ so máy–người, nằm trong sản phẩm

Báo cáo nói chưa có phép so đối đầu. Việc của ta là **làm sẵn công cụ để người dùng có thể so khi họ có điều kiện**, không đi tìm KTS.

| # | Việc | Nghiệm thu |
|---|---|---|
| 2.1 | Lệnh/trang "so sánh": nhận bản của người (qua `peer_package`) và bản máy cùng đề bài; đóng gói **che nguồn** (mã ngẫu nhiên, bỏ dấu vết công cụ, cùng định dạng) | Người chấm không phân biệt được nguồn qua tên tệp/siêu dữ liệu (kiểm bằng quét metadata) |
| 2.2 | Biểu mẫu chấm cố định trước (rubric trong JSON, ghi đè được): đủ/thiếu tài liệu, đúng quy chuẩn theo người chấm, khả thi thi công, đáp ứng đề bài, số lỗi phải sửa trước khi ký | Rubric khoá theo băm trước khi mở kết quả |
| 2.3 | Ghi giờ công và báo giá **do người nhập** (không ước lượng thay); ghi thời gian chạy, chi phí mô hình, số lần can thiệp tay phía máy từ bộ đếm sẵn có | Bảng kết quả mỗi ô có nguồn; ô thiếu ghi CHƯA KIỂM |
| 2.4 | Ghi **thời gian sửa lại** của người rà soát bản máy (số có giá trị nhất) | Trường riêng trong biểu mẫu |
| 2.5 | Lỗi người chấm nêu → xuất backlog có thứ tự (đầu vào cho W4/W5) | Xuất CSV |

Điểm phê bình bằng mô hình ở bước archviz tiếp tục gắn nhãn "mô hình chấm, không phải chuẩn nghề".

### W3 — Xác nhận quy chuẩn và dữ liệu có nguồn

Tổng quát cho **mọi loại công trình có trong `arch_libraries/typologies/`**, không chọn riêng một loại.

| # | Việc | Nghiệm thu |
|---|---|---|
| 3.1 | Công cụ xác nhận ngưỡng hàng loạt trong `/studio`: mỗi ngưỡng hiện điều khoản gốc, giá trị đã nạp, nút xác nhận/sửa/từ chối; ghi tên người + số chứng chỉ + ngày | Ngưỡng chỉ thành "đã xác nhận" khi có tên; test + đột biến |
| 3.2 | Mọi chỗ ghi "đạt cổng" kèm tỉ lệ ngưỡng đã xác nhận (hiện 0/43) | Không còn chỗ hiện "đạt" trần trụi (quét test) |
| 3.3 | Đơn giá: dòng thiếu nguồn/ngày → dự toán ghi "thiếu đơn giá", không dùng số DEMO để ra tổng "hoàn chỉnh"; bỏ nhãn DEMO chỉ khi 100% dòng dùng có nguồn | Test dòng thiếu → không có tổng hoàn chỉnh |
| 3.4 | Toạ độ: khi `site_location` đã USER_CONFIRMED thì không đoán thành phố từ tên dự án; chưa có thì giữ nhãn giả định (đã có phần lớn, rà lại) | Test cả hai nhánh |
| 3.5 | Nhập văn bản quy chuẩn toàn văn để người xác nhận đối chiếu (đính kèm vào `norm_verification`, có băm) | Tệp gắn với ngưỡng |

### W4 — Bản vẽ thi công chi tiết (phần mềm còn thiếu thật)

Hiện A3/DXF mặt bằng, mặt cắt; chưa có chi tiết nút, bảng thống kê đầy đủ. Thứ tự làm theo lát nhỏ, mỗi lát đo được; ưu tiên cuối cùng lấy từ backlog W2.5 khi có, trước đó làm lát không phụ thuộc người chấm:

1. Bảng thống kê (cửa, cửa sổ, cấu kiện, hoàn thiện) sinh từ IFC; kiểm số lượng khớp mô hình 100%.
2. Chi tiết nút phổ biến theo thư viện JSON (không hardcode hình trong mã).
3. Quy ước lớp/nét/khung tên qua `dxf_layers.json`, `themes.json`.

Nghiệm thu mỗi lát: test có đáp án đếm độc lập + thử đột biến.

### W5 — Độ tin cậy trên nhiều dự án khác loại

| # | Việc | Nghiệm thu |
|---|---|---|
| 5.1 | Chạy 16 bước trên mọi typology có sẵn (villa, townhouse, clinic, office, kindergarten, mini_hotel, light_industrial, high_rise_tower, fnb_shophouse) | Bảng dự án × bước: xong/lỗi/thời gian; mỗi lỗi có nguyên nhân |
| 5.2 | Suy tường ngoài khi IFC thiếu `IsExternal` (25/32; 7 sai là tường lùi vào, sân thượng, lô gia): thử hướng hình học khác | Đo trên **tập có đáp án lớn hơn 32 tường**; không tuyên bố tốt hơn nếu chưa đo trên tập mới |
| 5.3 | Quy tắc "tiếp xúc có chủ ý" chỉnh với nhiều bộ IFC hơn, tách ca có khả năng là lỗ chờ chưa khoét | Số ca "cứng" giảm vì lý do ghi được, không vì nới ngưỡng; ghi bộ nào đã dùng để chỉnh |
| 5.4 | Nhập IFC: khôi phục cầu thang, lan can; thử IFC từ phần mềm khác ngoài Revit khi có tệp công khai | Bảng đếm độc lập vs đã nhập như mục 7b-6 |
| 5.5 | Phân loại 187 vi phạm EXPRESS của IFC Clinic: lỗi dữ liệu nguồn hay lỗi bộ nhập của ta | Bảng phân loại |
| 5.6 | Cơ khí: thêm bài phức tạp dần; đo chi phí/tỉ lệ đạt trên **nhiều lần chạy** (0,04–0,14 USD mới 2 lần) | Phân phối, không một số |
| 5.7 | Ổn định: chạy lặp, rò bộ nhớ/đĩa; kiểm đĩa trước archviz (đĩa 93%, một lần chạy tạo hàng chục ảnh 7–11 MB + gói 94 MB) | Cảnh báo trước khi chạy; không crash không rõ nguyên nhân |

### W6 — Nợ kỹ thuật và hardcode

| # | Việc | Nghiệm thu |
|---|---|---|
| 6.1 | Phân loại 33 + 20 test lỗi có sẵn: sửa hoặc đánh dấu bỏ qua tự động kèm lý do (thiếu cadquery trong env kiến trúc, OCP xung đột, test cần mạng) | Số lỗi không rõ nguyên nhân = 0; so tập tên test như báo cáo |
| 6.2 | `time.sleep(<số>)` 4 chỗ → tunables | Chốt chặn giảm 4 |
| 6.3 | 145 phép so ngưỡng hình học: phân loại "định nghĩa hình học" (giữ) và "luật/chuẩn" (đưa JSON); phần "luật" đi vào luồng xác nhận W3.1 | Bảng phân loại; chốt chặn không tăng |
| 6.4 | Chạy lại tác vụ dài thật (render, build cơ khí) sau đợt chuyển 84 timeout (báo cáo ghi chưa làm) | Chạy xong, hành vi không đổi |
| 6.5 | Chạy lại trọn 16 bước sau các sửa cuối (mục 2 báo cáo đo đủ 12 bước ở thời điểm đó) | Một lần 16/16 có thời gian từng bước |
| 6.6 | Chạy thử bước thật trên **bản sao** dự án qua bản cài 8900 (báo cáo ghi CHƯA KIỂM) | Báo cáo từng bước, dự án gốc không đổi |
| 6.7 | Tách nhánh 126 commit thành PR theo chủ đề (nhập IFC; va chạm/nắng; hồ sơ phép/kết cấu; tunables; cơ khí) | PR xanh riêng; **chỉ push khi được đồng ý** |

### W7 — Cách trình bày với người dùng/cấp trên

- Mô tả sản phẩm đúng định vị: *"máy làm bản nháp, người có chứng chỉ rà soát và ký"*; mọi bản phát hành mang dấu "BẢN NHÁP" tới khi đủ chữ ký (đã có ở mục lục hồ sơ phép).
- Khi có số từ chế độ so (W2), mới đưa số so máy–người; trước đó chỉ trích số **ĐO** từ báo cáo.
- Demo trên tệp của chính người xem (`import-ifc`), không dùng mô tả chung.
- Không hứa thay thế dịch vụ, tuân thủ quy chuẩn hay giá trị pháp lý.

---

## 4. Thứ tự

```
W6.1, 6.5, 6.6 (nền sạch) ─► W1 (khung cần-cung-cấp đủ) ─► W3 (xác nhận, đơn giá) ─┐
                                        │                                         ├─► W7
                                        └─► W2 (chế độ so) ──► backlog ─► W4 ─────┘
W5 và W6.2–6.4 chạy song song (chỉ cần dev)
W6.7 (tách PR) làm khi cần chia sẻ; push chờ đồng ý
```

Không việc nào ở trên cần chờ người ngoài mới bắt đầu được: người ngoài chỉ xuất hiện **lúc vận hành**, qua các mục W1.

---

## 5. Tiêu chí xong (đều kiểm bằng số đo)

| Mốc | Điều kiện | Cách kiểm |
|---|---|---|
| M1 Nền sạch | 16/16 bước chạy lại; mọi lỗi test có nguyên nhân; chạy thử được trên bản sao qua 8900 | Báo cáo chạy + so tập tên test lỗi |
| M2 Khung cần-cung-cấp đủ | 10 mục (7 cũ + `permit_local`, `site_context`, `peer_package`) có trạng thái đúng ở 4 kịch bản; mục *blocking* chưa đủ → bước phát hành bị chặn | Test + ảnh chụp `/studio` |
| M3 Không còn "đạt" trần trụi | Mọi kết quả phụ thuộc giả định/ngưỡng chưa xác nhận đều kèm nhãn | Quét test toàn bộ đầu ra |
| M4 Chế độ so dùng được | Chạy so trên hai bộ giả (do ta dựng chỉ để thử luồng, ghi rõ "không phải số liệu người") cho đúng bảng và che nguồn thật | Quét metadata, đối chiếu bảng |
| M5 Bản vẽ chi tiết lát 1 | Bảng thống kê khớp mô hình 100% | Test đếm độc lập + đột biến |
| M6 Độ tin cậy | Bảng typology × bước công bố nguyên trạng | W5.1 |

Không mốc nào dùng người giả hay mô hình chấm để tuyên bố "đạt".

---

## 6. Rủi ro

| Rủi ro | Biện pháp |
|---|---|
| Dữ liệu thử của chế độ so bị đọc nhầm là số liệu thật | Gắn nhãn "dữ liệu thử luồng" cứng trên đầu ra và trong tên tệp |
| Chỉnh quy tắc vừa với bộ mẫu (overfit) | Mỗi lần chỉnh đo lại trên bộ khác; ghi bộ đã dùng |
| "Đạt cổng" bị đọc thành "tuân thủ quy chuẩn" | W3.2 |
| Điểm phê bình mô hình bị coi như chuẩn nghề | Giữ nhãn; số chính thức chỉ từ người chấm |
| Chi phí mô hình yếu dao động | Báo phân phối nhiều lần chạy |
| Đĩa đầy giữa lần render | W5.7 |
| Lỗi hạ tầng bị đổ cho mô hình | Canary + cùng đường nạp trước khi kết luận |
| Pipeline thêm mục mới làm hỏng test thứ tự/hợp đồng bước | Cập nhật test hợp đồng cùng lúc (đã gặp ở đợt trước) |

---

## 7. Việc làm đầu tiên (không cần ai quyết)

1. W6.1 + W6.5 + W6.6: sạch nền, chạy lại 16 bước, thử trên bản sao.
2. W1.1–W1.2, W1.4: ba mục mới vào khung "Cần bạn cung cấp" và hiện đỏ giả định tải kho.
3. W3.2: gắn tỉ lệ xác nhận vào mọi chỗ ghi "đạt".
4. W5.1: bảng typology × bước.

---

## 8. Trạng thái thực hiện (cập nhật 13/12/2026, nhánh `feat/cadfabric-mech-mode`, commit cục bộ, chưa push)

Nhãn: **XONG** = có mã + test + đột biến · **MỘT PHẦN** · **CHƯA** (lý do ghi bên cạnh).

| Việc | Trạng thái | Ghi chú |
|---|---|---|
| W1.1 `permit_local` | XONG | chặn "sẵn sàng nộp" và phát hành; test + đột biến |
| W1.2 `site_context` | XONG | khối lân cận che nắng trong bước `sun`, kiểm bằng đáp án hình học độc lập; chưa nạp cây/IFC khối |
| W1.3 `peer_package` | XONG | chỉ hiện khi `compare=True` |
| W1.4 tải giả định | XONG | hiện trong chi tiết mục `structure_calc` (nên cả thuyết minh, danh sách thiếu) |
| W1.5 ghi ai/khi nào/băm | MỘT PHẦN | có thời điểm lưu + băm tệp; **chưa** làm "sửa sau khi duyệt vô hiệu chữ ký" cho các mục mới |
| W1.6 giao diện `/studio` | CHƯA | API có (`local`, `context`, `rule`), chưa có form/ảnh chụp 4 trạng thái |
| W2.1–2.5 chế độ so | XONG phần lõi | `arch/compare_mode.py` + `arch compare`; gói che nguồn, khóa biểu mẫu theo băm, người chấm có tên+chứng chỉ, bảng mở khóa, backlog CSV. Quét rò rỉ **chỉ báo, không xóa được** metadata nhị phân (PDF/ảnh). Chưa có trang web |
| W3.1 xác nhận ngưỡng | MỘT PHẦN | `confirm_rule` (tên, chứng chỉ, điều khoản, ngày) + API; chưa có giao diện hàng loạt |
| W3.2 không "đạt" trần trụi | XONG cho codecheck, thuyết minh, scorecard | quét toàn bộ đầu ra (M3) **chưa** làm |
| W3.3 đơn giá | MỘT PHẦN | bảng giá DEMO/giá catalog demo/dòng nền dưới bảng giá người dùng → không có tổng chốt. Đường "không thiếu dòng nhưng chưa nguồn" **chưa có test riêng** (đột biến sống sót) |
| W3.4 tọa độ | ĐÃ CÓ từ trước (test_site_location), không đổi | |
| W3.5 văn bản quy chuẩn toàn văn | CHƯA | |
| W4 lát 1 bảng thống kê | XONG | `arch/ifc_schedule.py`, khớp mô hình, khớp thiết kế (cửa/cửa sổ); lát 2, 3 (chi tiết nút, quy ước nét) CHƯA |
| W5.7 kiểm đĩa trước archviz | XONG | `arch.archviz.min_free_disk_gb` |
| W5.1–5.6 | CHƯA | cần chạy pipeline thật nhiều dự án (tốn thời gian/phí), không tự chạy |
| W6.1 phân loại test lỗi | xem mục dưới | |
| W6.2 `time.sleep` | XONG | 4 chỗ → tunables, mốc hardcode hạ |
| W6.3–6.7 | CHƯA | 6.7 chỉ push khi được đồng ý |

### W6.1 — kết quả đo (13/12/2026, Python hệ thống, không có `.venv-arch`)

Chạy toàn bộ `tests/` trước (commit `2445587`) và sau các thay đổi trên: **cùng 51 test lỗi (21 fail + 30 error), danh sách tên giống hệt** (diff rỗng); số test từ 1145 → 1154 (9 test mới đều đạt). Nguyên nhân gộp theo thông báo lỗi (ĐO):

| Nguyên nhân | Số test |
|---|---|
| Thiếu thư viện trong môi trường chạy: ifcopenshell 7, cadquery 5, reportlab 3, shapely/OCP/ezdxf/pypdf 1 mỗi loại | khoảng 19 |
| Worker CAD sập/hết RAM trong test (`test_fabric`, `test_bigstep`, `test_materials_3d`) | khoảng 15 |
| `docqa`, `scene3d`, `fabric` web/CLI (khẳng định về cổng/mã trạng thái/cấu hình máy) | khoảng 17 |

Chưa gắn "bỏ qua kèm lý do" cho từng test; việc còn lại của 6.1 là gắn `skipUnless` theo thư viện thiếu để số lỗi không rõ nguyên nhân = 0.

### Cập nhật cuối ngày 13/12/2026
- W1.6 / W3.1: **MỘT PHẦN** — form /studio cho `permit_local`, `site_context`, xác nhận từng ngưỡng (tên, chứng chỉ, điều khoản) có mã + test API; **chưa kiểm bằng mắt** (trình duyệt tự động không kết nối).
- W5.1: **XONG ở mức 8 bước không dùng mô hình/Blender**, 9 loại × 8 bước = 72/72 không lỗi (xem `ketqua-chay-9-loai/`). W6.5 (16/16) và W6.6 vẫn CHƯA.
- Phát hiện mới: va chạm cứng ARC–MEP rất nhiều ở mô hình tự sinh → cần phân loại (W5.3).
- Đã có hai báo cáo: `ai-compute-fabric/tools/cad-fabric/docs/DANH-GIA-DU-AN-13-12-2026.md`, `BAN-XEM-XET-LUONG-VAN-HANH-THIET-KE-DOANH-NGHIEP.md`.
