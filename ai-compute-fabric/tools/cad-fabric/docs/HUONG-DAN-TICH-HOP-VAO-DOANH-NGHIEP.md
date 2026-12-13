# Hướng dẫn tích hợp cadfabric vào luồng vận hành của doanh nghiệp thiết kế

Dành cho trưởng phòng thiết kế/chủ trì và người quản trị máy. Phần nào đã kiểm trong mã ghi **ĐO/ĐỌC**; phần là đề xuất quy trình ghi **ĐỀ XUẤT** (chưa thử ở doanh nghiệp thật).

## 1. Nguyên tắc (không đổi)

- **Máy làm bản nháp, người rà soát và ký.** Mọi xác nhận pháp lý cần tên người + số chứng chỉ hành nghề; máy không bao giờ ký hay xác nhận hộ.
- Thiếu dữ liệu → máy nói rõ cần gì và chặn "kết luận chuyên nghiệp"; không tự bịa số.
- Dữ liệu của văn phòng (giá, người ký, ngưỡng đã xác nhận) nhập **một lần**, mọi dự án kế thừa.

**Cách đọc các sơ đồ:** ô vàng = việc của **người**, ô xanh dương = việc của **máy**, ô đỏ = **cổng chặn** (chưa đạt thì không đi tiếp), ô xanh lá = chặng/kết quả. Mũi tên nét đứt là "chuyển giao" giữa người và máy.

![Đường ống một dự án: 7 chặng](img/so-do-duong-ong-7-chang.svg)

*Hình 1. Đường ống 7 chặng. Mỗi chặng có phần người làm, phần máy làm và một cổng ra.*

## 2. Cài đặt (ĐỌC từ README)

| Máy | Cách |
|---|---|
| Ubuntu 22.04/24.04 | giải nén `cadfabric-linux-<ver>.tar.gz`, chạy `bash install.sh`, mở **CadFabric** từ menu |
| Windows (nhiều máy, offline, không cần quản trị) | bộ cài `cadfabric-windows-<ver>.zip` mang sẵn Python riêng |
| Máy chủ nội bộ | `cadfabric serve --port 8765`; mặc định nghe `127.0.0.1`, mỗi lần chạy in một URL có mã truy cập |

Hiện bộ cài đóng gói còn ở bản 0.18; bản 0.36 cần dựng lại (`packaging/build_linux_bundle.sh`) trước khi triển khai. **CHƯA KIỂM** cài 0.36 trên Windows.

Kiến trúc/BIM cần môi trường `.venv-arch` (ifcopenshell, cadquery…): chạy `cadfabric arch setup` để kiểm.

## 3. Thiết lập văn phòng một lần (người quản trị + trưởng phòng)

Thư mục chuẩn văn phòng: `$CADFABRIC_OFFICE_DIR`, mặc định `<thư mục dữ liệu>/office_standards`. Đặt trên ổ chung và sao lưu như tài sản của văn phòng.

| Việc | Ai | Làm ở đâu | Tệp tạo ra |
|---|---|---|---|
| Bảng giá chung có nguồn + ngày hiệu lực | QS / dự toán | `/studio` → "Đơn giá" → tick "Lưu vào bảng giá chung" (hoặc tải mẫu Excel, điền, nhập lại) | `pricebook.json` |
| Danh bạ người ký (kiến trúc, kết cấu, cơ điện, dự toán) | chủ trì | `/studio` → "Người ký", để tick "nhớ vào danh bạ" | `signers.json` |
| Xác nhận ngưỡng quy chuẩn (43 ngưỡng) | người có chứng chỉ | `/studio` → "Xác nhận ngưỡng": tick nhóm cùng điều khoản, ghi họ tên, chứng chỉ, điều khoản, bấm xác nhận | `design_rules.json` |
| Chuẩn riêng (kiểu nội thất, kịch bản…) | chủ trì | theo `docs/GIAI-PHAP-TRANH-HARDCODE.md` | các JSON trong thư mục |

![Thiết lập văn phòng một lần, mọi dự án kế thừa](img/so-do-thiet-lap-van-phong.svg)

*Hình 2. Thư mục chuẩn văn phòng nhập một lần; mỗi dự án kế thừa và chỉ nhập phần khác biệt.*

Quy tắc: bảng giá phải có **nguồn và ngày hiệu lực**, nhãn DEMO bị từ chối; dự án có thể sửa riêng từng mã (giá dự án thắng giá văn phòng; nguồn của cả hai được ghi, ngày lấy cái cũ hơn). Đặt chu kỳ rà lại bảng giá (ĐỀ XUẤT: mỗi quý).

## 4. Luồng một dự án

| Chặng | Việc của người | Cadfabric làm | Cổng ra |
|---|---|---|---|
| 1. Tiếp nhận | Nhập đề bài (brief), chọn loại công trình | Lập chương trình, sinh phương án | Người **chọn phương án** (ghi lại) |
| 2. Dữ liệu đầu vào | Mở `/studio` mục "Cần bạn cung cấp": chỉ tiêu quy hoạch (6 số), toạ độ lô (dán link bản đồ), khảo sát địa chất (đính kèm), nhà lân cận (phía/khoảng cách/cao) | Hiện "Việc tiếp theo"; kiểm số hợp lệ; ghi nguồn | 9 mục `needs`; mục chặn phải "đủ" |
| 3. Dựng và kiểm | Xem kết quả, sửa đề bài/rev mới nếu cần | Dựng IFC, bản vẽ (mặt bằng, **4 mặt đứng, mặt cắt dọc và ngang, sơ đồ thoát nạn sơ bộ**), dự toán nháp, kiểm cổng quy chuẩn, phối hợp 3D, nắng, kết cấu sơ bộ | Cổng đạt **kèm nhãn "ngưỡng xác nhận X/43"** |
| 4. Rà bộ môn | KTS/kỹ sư xem va chạm đã phân loại (cần lỗ chờ / lỗi bố trí), đưa **bản tính kết cấu** | Phân loại va chạm; đối chiếu bản tính | Kết cấu chuyển từ "chờ dữ liệu" khi có bản tính của kỹ sư |
| 5. Dự toán | QS nhập/kiểm giá còn thiếu | Dự toán; không có tổng chốt nếu giá chưa có nguồn | Tổng chốt chỉ khi đủ giá có nguồn và hết hạng mục chờ kỹ sư |
| 6. Hồ sơ xin phép | Đối chiếu danh mục thủ tục địa phương (ghi tên + chứng chỉ) | Gói hồ sơ, bảng thống kê khớp IFC | "Sẵn sàng nộp" chỉ khi đối chiếu địa phương xong |
| 7. Ký và phát hành | 4 vai ký (kiến trúc, kết cấu, cơ điện, dự toán) | Gắn chữ ký vào mã băm của bản thiết kế; sửa thiết kế sau đó làm chữ ký không còn khớp | Gói bàn giao kiểm byte |

![Cái gì chặn cái gì](img/so-do-cong-chan.svg)

*Hình 3. Bảy mục dữ liệu chặn kết luận; hai mục còn lại không chặn nhưng ghi "chưa xét". Phát hành cần 4 chữ ký có chứng chỉ.*

**ĐO**: ở 9 loại công trình chạy thử, luồng tới bước 7 luôn dừng ở 12 việc chặn (chưa chọn phương án, chưa ký, 7 mục dữ liệu) — đúng thiết kế khi chưa có người nhập.

## 5. Vai trò

| Vai | Quyền/việc |
|---|---|
| Trưởng phòng / chủ trì | thiết lập văn phòng, chọn phương án, chịu trách nhiệm xuất hồ sơ |
| Kiến trúc sư | nhập đề bài, dữ liệu lô đất, rà bản vẽ, ký vai kiến trúc |
| Kỹ sư kết cấu, cơ điện | cung cấp bản tính, rà va chạm của bộ môn, ký vai của mình |
| QS | bảng giá, dự toán, ký vai dự toán |
| Người xác nhận quy chuẩn | phải có chứng chỉ; xác nhận ngưỡng theo điều khoản |
| Quản trị máy | cài đặt, sao lưu thư mục văn phòng và dự án, cập nhật phiên bản |

## 6. Vận hành hàng ngày

- **Một dự án = một thư mục**; mỗi sửa đổi là một `rev` mới (`rev1`, `rev2`…), không ghi đè. Chữ ký gắn với mã băm từng `rev`.
- Lệnh thường dùng: `cadfabric arch needs <dự án>` (còn thiếu gì; thoát mã 1 khi còn mục chặn), `arch build`, `arch approve`, `arch package`, `arch diff` (rev mới + chênh lệch diện tích/giá), `arch prices-template`.
- Phân quyền theo người dùng **chưa có** trong cadfabric: ai vào được máy chủ là thấy và sửa được mọi dự án. Hãy phân quyền ở mức thư mục/ổ chung của doanh nghiệp (ĐỀ XUẤT).
- Sao lưu: thư mục văn phòng + thư mục dự án hằng ngày (ĐỀ XUẤT). Lưu bảng giá khi đã có tệp cũ sẽ tạo bản `.bak-<giờ>` (ĐỌC từ mã); các tệp khác nên sao lưu như trên.
- Bảo mật: mặc định chỉ `127.0.0.1`. Mở cho mạng nội bộ cần đặt rõ máy chủ/cổng và mã truy cập; đừng đưa ra internet. **ĐỌC** từ `web.py`: mọi yêu cầu cần mã, yêu cầu ghi cần tiêu đề chống giả mạo.
- Chi phí: các bước dùng mô hình hoặc Blender (diễn họa, video) tốn thời gian/tiền; không bật tự động cho mọi dự án.

## 7. Triển khai theo giai đoạn (ĐỀ XUẤT)

1. **Tuần 1–2, một máy, một người.** Cài, chạy `cadfabric arch needs` trên dự án đã xong, so kết quả với hồ sơ cũ. Mục tiêu: hiểu các nhãn "giả định/đã xác nhận".
2. **Tuần 3–4, thiết lập văn phòng.** Nhập bảng giá chung, danh bạ người ký; người có chứng chỉ xác nhận các ngưỡng đang dùng thật.
3. **Tuần 5–8, 1–2 dự án thật song song với cách làm cũ.** Dùng `arch compare` (hồ sơ máy vs hồ sơ người, chấm mù) để có số thật. Ghi: thời gian tiết kiệm, lỗi máy bắt được, lỗi máy bỏ sót, chỗ người dùng vấp.
4. **Quyết định mở rộng** theo ngưỡng chấp nhận ở mục 8.

![Triển khai theo giai đoạn](img/so-do-trien-khai.svg)

*Hình 4. Bốn giai đoạn triển khai; chỉ mở rộng khi đạt tiêu chí ở mục 8.*

## 8. Tiêu chí chấp nhận trước khi dùng cho hồ sơ thật (ĐỀ XUẤT, doanh nghiệp tự chỉnh)

- ≥ 90% ngưỡng đang dùng có người xác nhận (hiện 0/43).
- Bản vẽ/hồ sơ của ít nhất 2 dự án chạy song song được kiến trúc sư độc lập chấm không thấp hơn cách làm cũ (đo bằng `arch compare`).
- Mọi dự án phát hành có 4 chữ ký đúng người, đúng chứng chỉ, và gói bàn giao kiểm byte đạt.
- Không có trường hợp bản nháp bị gửi ra ngoài thiếu nhãn BẢN NHÁP.

## 8b. Xem một dự án mẫu trước khi dùng

`cadfabric-showcase/TRUNG-BAY-CADFABRIC.pdf`: một khách sạn 5 tầng dựng từ thư mục trống, kèm ảnh, bản vẽ, số đo và cả những chỗ chưa đạt. Dùng nó để nhân viên biết "bản nháp tốt" trông thế nào và đâu là phần người phải làm. Tái tạo bằng hai lệnh ở cuối tài liệu đó.

## 8c. Sửa thiết kế bằng lời và thêm mẫu 3D của văn phòng (có từ 13/12/2026)

**Sửa bằng lời** (`/studio` → Đường ống → "Sửa thiết kế bằng lời"): gõ điều cần đổi, ví dụ "dời bàn ăn FX-F1-REAR-PT2 sang phải 30 cm", "thêm một thang máy", "tầng 2 cao 3,6 m".
1. Mô hình chỉ được trả lời bằng các thao tác có sẵn: thêm, dời, bỏ đồ và cửa; đổi mẫu; đổi chiều cao tầng; thêm thang máy hoặc quầy lễ tân. Mọi thao tác được kiểm lại với thiết kế (mã có thật, SKU có trong danh mục, vị trí nằm trong một phòng của tầng, cửa nằm trong tường, chiều cao 2,4–6 m); câu không hiểu thì trả về rỗng, không đoán.
2. Màn hình **xem trước** liệt kê từng thay đổi, số cổng quy chuẩn trước/sau và cổng nào bị trượt thêm. Chưa có gì được ghi.
3. Bấm "Tạo revision mới": máy kiểm lại lần nữa rồi tạo revision kế tiếp từ bản đang xem (bản cũ giữ nguyên), tôn trọng khóa phần tử, ghi nhật ký revision và chênh lệch chi phí, rồi dựng lại.
Mô hình dùng là mô hình **worker** trong cấu hình (`worker`, `worker_model`, `worker_effort`; ví dụ Claude Haiku). Câu mơ hồ được **hỏi lại** thay vì đoán; thao tác dễ hiểu nhầm (cửa của giếng thang, đổi từ 4 phần tử trở lên) phải tích "Tôi đã đọc" mới áp dụng được, và máy chủ kiểm lại dấu này. Số đo độ chính xác với Haiku nằm ở `eval/chat_edit/README.md` (29 + 14 câu; chạy lại bằng `eval/chat_edit/run_eval.py cf:claude:haiku`). Không có mô hình thì chỗ này báo lỗi rõ; phần kiểm và áp dụng vẫn dùng được khi gửi thao tác trực tiếp.

**Thêm mẫu 3D của văn phòng** (`/studio` → Công cụ → "Thêm mẫu 3D của tôi"): chọn tệp GLB, GLTF, FBX, OBJ hoặc BLEND (≤ 40 MB), chọn nhóm và giấy phép trong danh sách của văn phòng, khai kích thước thật nếu có.
- Máy đưa mẫu về mét thật bằng Blender và **không kéo méo**: kích thước khai lệch tỉ lệ mẫu quá 25% thì từ chối.
- Giấy phép lạ bị cách ly; giấy phép bắt buộc ghi tác giả thì phải điền nguồn; mẫu mua chỉ-dùng-render sẽ không bị đưa vào tệp 3D bàn giao.
- Mẫu mới ở trạng thái "chờ duyệt giấy phép" cho tới khi **một người có tên** bấm duyệt; máy không tự duyệt. Sau đó mẫu nằm trong "Bộ sưu tập của tôi" cùng mẫu tải từ Internet và được dùng khi dựng cảnh.

## 9. Điều cadfabric không làm (nói rõ với nhân viên và khách)

- Không thay chữ ký hay trách nhiệm pháp lý của người hành nghề.
- Không tính kết cấu, cơ điện chi tiết thay kỹ sư; chỉ sơ bộ và đối chiếu bản tính.
- Không đưa ra đơn giá; chỉ dùng giá văn phòng nhập, có nguồn và ngày.
- Không kết luận khoảng cách thoát nạn: sơ đồ PC-01 chỉ đo đường chim bay; ngưỡng do KS PCCC nhập.
- Không bảo đảm tuân thủ quy chuẩn: "đạt cổng" chỉ có nghĩa đạt theo ngưỡng đang dùng; chỉ ngưỡng đã xác nhận mới có giá trị tham chiếu.

## 10. Xử lý sự cố nhanh

| Hiện tượng | Nguyên nhân thường gặp | Xử lý |
|---|---|---|
| Bước báo thiếu thư viện (ifcopenshell, cadquery…) | chạy bằng Python hệ thống | `cadfabric arch setup`, dùng `.venv-arch` |
| Báo hết RAM/đĩa khi diễn họa | mô hình lớn / đĩa đầy | giải phóng, chạy lại; có kiểm trước khi chạy |
| "Sẵn sàng nộp" không bật | còn mục chặn | `arch needs` hoặc xem khung "Việc tiếp theo" |
| Chữ ký "không còn khớp" | thiết kế đã đổi sau khi ký | tạo rev mới và ký lại; không sửa tay |
| Bảng giá báo lỗi | thiếu nguồn/ngày, số sai | sửa theo thông báo nêu đúng dòng; DEMO bị từ chối |
