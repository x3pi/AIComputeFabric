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

Mã nguồn hiện là bản 0.36.0 (ĐỌC `pyproject.toml`); bộ cài đóng gói sẵn có thể cũ hơn (trước đây ở 0.18), cần dựng lại (`packaging/build_linux_bundle.sh`) trước khi triển khai. **CHƯA KIỂM** cài 0.36 trên Windows.

**Chế độ kiến trúc/BIM nằm trong một môi trường Python riêng** (ifcopenshell, shapely, ezdxf, reportlab…, tổng 9 thư viện bắt buộc và 2 tùy chọn), không đi kèm mặc định trong bộ cài cơ khí.
- Kiểm: `cadfabric arch setup` (import thử từng thư viện, tìm Blender; thoát mã 1 nếu thiếu thư viện bắt buộc). `cadfabric doctor` cũng báo mục "architecture".
- Cài (Linux, ĐO: 30 s qua mạng, 16 s offline từ wheelhouse 328 MB): `cadfabric arch setup --install` (thêm `--wheelhouse <thư mục>` để cài không cần mạng). Khi cài ứng dụng bằng `install.sh`, thêm `--with-arch`; dựng bộ cài kèm thư viện kiến trúc bằng `ARCH_WHEELS=1 bash packaging/build_linux_bundle.sh`.
- Môi trường tạo ở `~/.local/share/cadfabric-arch` (Windows: `%LOCALAPPDATA%\cadfabric-arch`) và ứng dụng tự tìm ở đó; có thể trỏ nơi khác bằng biến `CADFABRIC_ARCH_PYTHON`.
- Blender 4.x (diễn họa, video) cài riêng và khai ở `blender` trong cấu hình; thiếu Blender thì phần dựng IFC, bản vẽ, dự toán vẫn chạy (ĐO: dự án thử dựng xong trong ~10 s).
- **Windows:** bộ cài hiện chỉ cài chế độ cơ khí; Python đi kèm (embeddable) không tạo được môi trường ảo. Cài Python 3.10+ đầy đủ rồi chạy `cadfabric arch setup --install`, hoặc dùng Docker (`cadfabric arch setup --backend docker`). **CHƯA KIỂM trên Windows.**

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
- Chi phí: các bước dùng mô hình hoặc Blender (diễn họa, video) tốn thời gian/tiền; không bật tự động cho mọi dự án. Quy trình vận hành chi tiết (sao lưu, nâng cấp, mô hình, trách nhiệm, sự cố) ở **Phần II, mục 11–13**.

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

## 8d. Trang "Chọn nội thất" cho khách: đổi, thêm, bỏ đồ theo từng phòng (có từ 13/12/2026)

Mở `http://<máy chủ>:<cổng>/choose` (cùng phiên đăng nhập với `/studio`). Khách thấy từng tầng, từng phòng, và với mỗi món có thể đổi:

- **Đổi món**: giường (đơn, 1m6, 1m8, king), tủ quần áo, tivi (55–85 inch), tủ lạnh, máy lạnh (treo tường 1–2 HP, âm trần), tủ bếp gia đình, bồn cầu, lavabo, khu tắm (sen, vách kính, bồn tắm). Chỉ đổi được sang món **cùng nhóm**; kích thước, giá và chênh lệch giá hiện ngay trên từng thẻ.
- **Thêm món**: nút "＋ Giường ngủ / Tivi / Máy lạnh…" của phòng. Máy tự tìm chỗ trống sát tường (lưng đồ quay vào tường, tránh cửa và đồ khác; tivi và máy lạnh treo ở độ cao riêng), thử tối đa 6 chỗ qua các cổng quy chuẩn rồi mới đưa ra. Hết chỗ thì báo, không đặt bừa.
- **Bỏ món**.

Ngoài ra trang cho chỉnh **từng chi tiết**, không chỉ các nhóm đồ trên:
- **Mọi món trong phòng** đều đổi được: món thuộc nhóm thì đổi trong nhóm; món không thuộc nhóm thì đổi sang món cùng loại có kích thước gần nhất.
- **Dời / xoay**: mũi tên Bắc–Nam–Đông–Tây theo bước 5, 10 hoặc 50 cm và nút xoay 90°; mỗi lần bấm máy kiểm lại ngay (không đè lên đồ khác, không ra khỏi phòng).
- **Cửa và cửa sổ** của tầng: đổi mẫu (chỉ mẫu **cùng kích thước lỗ mở**, vì lỗ trên tường không đổi), dời dọc tường, bỏ.
- **Thêm món khác**: ô tìm kiếm trong toàn danh mục (đồ rời, tủ bếp, thiết bị vệ sinh, tủ âm tường, thiết bị cơ điện).
- **Màu sắc**: đổi màu tường ngoài, gờ chỉ, khung cửa, gỗ ốp, mái bằng bảng 14 màu quen dùng hoặc chọn màu bất kỳ; màu vào ảnh phối cảnh, mặt đứng và bản vẽ khi dựng lại. **Gạch lát chưa đổi được** vì mô hình hiện dùng một vật liệu sàn chung, chưa có vật liệu theo từng phòng.
- Cùng các thao tác này gõ bằng lời ở `/studio` cũng được (thêm thao tác `set_palette`).

Mỗi lựa chọn đi qua **xem trước** (thay đổi, cổng quy chuẩn trước/sau, gợi ý, chênh lệch giá) và chỉ ghi khi người có **tên** bấm xác nhận; kết quả là revision mới, revision cũ giữ nguyên, nhật ký ghi ai chọn và lý do. Sau khi hồ sơ đã chốt, đổi đồ vẫn được và tạo revision mới; việc ký lại các vai bị ảnh hưởng (ví dụ đổi máy lạnh thì cơ điện) là **quy trình của văn phòng, phần mềm chưa tự bắt buộc** (CHƯA KIỂM).

Điều cần biết:
1. **Giá trong danh mục mới là giá tạm** (`DEMO_PLACEHOLDER`), kích thước theo cỡ phổ biến, không phải hàng của nhà cung cấp nào. Văn phòng thay bằng giá và mẫu thật qua `office_standards/catalog.json` (cùng mã SKU thì bản của văn phòng thắng; nhóm đổi được khai trong `option_groups`).
2. Máy lạnh khách chọn được so với **tải lạnh tính toán của phòng** (thiếu hoặc dư hơn gấp đôi thì có ghi chú). Cổng M1 vẫn tự tính các thiết bị điều hòa của nó; hai thứ này chưa được nối làm một.
3. Chỗ đặt tự động chỉ xét tường, cửa, đồ khác; vẫn cần nhìn lại trên bản vẽ/ảnh. Đồ mới nằm trong chuẩn: không đè lên đồ khác (kiểm cả độ cao nên tivi treo được phía trên ghế thấp).
4. Trang này **chưa có đăng nhập và phân quyền theo người**: ai mở được trang đều đổi được. Muốn mở cho khách bên ngoài phải đặt sau đăng nhập của văn phòng.
5. Sau mỗi lần xác nhận, máy dựng lại IFC, bản vẽ và dự toán của revision mới; **ảnh diễn họa không tự dựng lại** (chạy bước Diễn họa).

## 8e. Sửa trực tiếp trên mô hình 3D, giỏ thay đổi, so sánh và quay lại bản cũ (có từ 13/12/2026)

Trang `/choose` nay là trang chỉnh sửa có hai nửa: bên trái là mô hình 3D của bản hiện tại, bên phải là danh sách để sửa.

- **Bấm vào mô hình 3D.** Bấm vào một món nội thất hoặc một cánh cửa, thẻ “Đang chọn” hiện ở bên phải với các nút Đổi / Dời-xoay / Bỏ. Bấm vào tường, sàn, cột hay thang thì trang chỉ báo là chưa sửa được bằng cách bấm (sửa bằng lời ở /studio). Nút chọn tầng, cắt lớp và X-quang giúp thấy được món nằm trong nhà.
- **Mặt bằng (kéo thả).** Nút “Mặt bằng” ở góc trên bên trái hình đổi sang bản vẽ mặt bằng của tầng đang chọn: phòng, tường, cửa, thang và từng món với đúng kích thước. Kéo một món để dời (bước 5 cm, hiện số cm đang dời); thả ra thì máy kiểm với thiết kế như mọi lần sửa khác rồi cho vào giỏ. Lăn chuột để phóng to, kéo nền để di chuyển. Mặt bằng thể hiện thiết kế **sau khi áp dụng giỏ**, món có trong giỏ viền cam đứt nét, nên người dùng thấy ngay kết quả mà không phải chờ dựng lại 3D. Nút “Xoay” quay món 90°. Máy từ chối món bị kéo ra khỏi phòng (quá bề dày tường) hoặc đè lên thang, với lý do bằng chữ.
- **Công trình lớn và nhiều loại công trình.** Đã chạy kiểm tra trên 12 dự án có sẵn (nhà phố, biệt thự nghỉ dưỡng, khách sạn 6 tầng, tòa văn phòng 12 tầng): danh sách, mặt bằng và kiểm tra vị trí chạy được trên cả 12, không món nào bị đánh dấu sai chỗ. Món giống nhau trong một phòng được đánh số theo vị trí (từ trên xuống, từ trái sang); rê chuột lên một dòng thì món sáng lên trên mặt bằng. Hộp thoại “Đổi” báo trước mẫu nào **không vừa chỗ** và vì sao, thay vì để bạn thử rồi bị từ chối. Thang máy, thiết bị mái và cơ điện cố định không sửa ở đây (sửa trong /studio). Khi một bản dựng lại cho thấy cổng trượt, màn hình nói rõ cổng nào là **đã trượt sẵn trước khi sửa** hoặc là phép kiểm mới mà bản cũ chưa từng chạy, để người dùng không hiểu nhầm là do thay đổi vừa làm.
- **Giỏ thay đổi.** Mỗi lần sửa, máy kiểm với thiết kế (cổng quy chuẩn, đè lên đồ khác, giá chênh) rồi bạn chọn “Thêm vào giỏ”. Máy kiểm món mới dựa trên thiết kế đã gồm các món trước trong giỏ, nên thêm tivi rồi dời tivi là hợp lệ. Tab Giỏ kiểm lại cả giỏ một lần, cộng chênh lệch giá, và tạo **một** bản mới có tên đợt thay đổi, tên người và lý do (ghi vào nhật ký bản). Muốn tạo bản ngay cho thay đổi lẻ vẫn có nút “Tạo bản mới ngay” khi giỏ trống. Món bỏ khỏi giỏ bị từ chối nếu món sau trong giỏ cần nó. Giỏ nằm ở `drafts/current.json` trong thư mục dự án, và chỉ gắn với bản mới nhất.
- **Các bản.** Tab Các bản liệt kê mọi bản kèm người tạo và lý do. “So với bản mới nhất” cho danh sách thêm/bỏ/sửa theo từng phần tử, màu, chiều cao tầng, số cổng đạt và chênh lệch chi phí đã có giá. “Quay lại” tạo một bản **mới** có nội dung của bản cũ; không xóa bản nào. Việc quay lại bị từ chối nếu nó đổi một phần tử đang bị khóa.
- **Giao diện.** Tầng chọn bằng nút ngắn (Tầng 1, Tầng 2…) và đồng bộ với hình 3D; có ô tìm món trong tầng; món giống nhau được đánh số; nút ghi chữ (Xem 3D, Đổi, Dời, Bỏ); rê chuột lên một dòng thì món sáng lên trong hình 3D; sau khi thêm vào giỏ có nút Hoàn tác; thanh dưới cùng luôn cho biết giỏ đang có bao nhiêu thay đổi; lần đầu mở có khung hướng dẫn 3 bước (ẩn được).
- **Nhiều người cùng làm.** Mỗi dự án chỉ có một người tạo bản mới tại một thời điểm; người thứ hai được báo ngay, không bị ghi đè. Sửa trên bản không còn là mới nhất bị từ chối; trang tự chuyển sang bản mới nhất khi có người tạo bản. Giỏ dùng chung và khóa khi ghi. Phím Esc bỏ chọn, phím Delete bỏ món đang chọn (vẫn qua bước kiểm tra). Phần so sánh có mục “Cần phát hành lại” (gợi ý theo loại thay đổi, người phụ trách vẫn phải xác nhận).
- **Phân quyền và link cho khách.** Có ba vai. *Kiến trúc sư* là người dùng mã truy cập chính ngay tại máy chủ (kể cả khi máy chủ mở ra mạng để khách vào): tạo bản mới, quay lại bản cũ, xoá giỏ, tạo và thu hồi link khách. *Khách* vào bằng link riêng: chỉ mở trang chỉnh nội thất, xem 3D, thử thay đổi và đưa vào giỏ như **đề xuất**; tên trên mỗi đề xuất là tên của link (khách không đổi được), khách chỉ thấy và chỉ bỏ được đề xuất của chính mình, tối đa 40 đề xuất, không tạo được bản, không vào được phần còn lại của ứng dụng (bị chặn trước khi tới bất kỳ chức năng nào). *Truy cập từ xa bằng mã chính* chỉ được xem và đề xuất. Nút “Chia sẻ cho khách” ở đầu trang tạo link theo tên người nhận và số ngày hiệu lực (mặc định 14, tối đa 90); link chỉ hiện đúng một lần lúc tạo (máy chỉ lưu bản băm), có thể thu hồi ngay. Link khách chỉ dùng được khi bật yêu cầu mã truy cập (Cài đặt → Truy cập) và máy chủ mở ra mạng. Kiến trúc sư xem đề xuất kèm tên người đề xuất trong tab Giỏ rồi tạo bản như thường lệ.
- **Còn hạn chế (nói thẳng với khách).** Hình 3D chỉ ẩn món bị bỏ trong giỏ; các thay đổi khác thấy ở tab Giỏ và khi đã tạo bản mới (dựng lại mô hình sau khi tạo bản). Giá là giá tạm (DEMO).

## 9. Điều cadfabric không làm (nói rõ với nhân viên và khách)

- Không thay chữ ký hay trách nhiệm pháp lý của người hành nghề.
- Không tính kết cấu, cơ điện chi tiết thay kỹ sư; chỉ sơ bộ và đối chiếu bản tính.
- Không đưa ra đơn giá; chỉ dùng giá văn phòng nhập, có nguồn và ngày.
- Không kết luận khoảng cách thoát nạn: sơ đồ PC-01 chỉ đo đường chim bay; ngưỡng do KS PCCC nhập.
- Không bảo đảm tuân thủ quy chuẩn: "đạt cổng" chỉ có nghĩa đạt theo ngưỡng đang dùng; chỉ ngưỡng đã xác nhận mới có giá trị tham chiếu.

## 10. Xử lý sự cố nhanh

| Hiện tượng | Nguyên nhân thường gặp | Xử lý |
|---|---|---|
| Bước báo thiếu thư viện (ifcopenshell, shapely…) | chưa cài môi trường kiến trúc, hoặc cài thiếu | `cadfabric arch setup` cho biết thư viện nào thiếu; `cadfabric arch setup --install` cài đủ |
| Báo hết RAM/đĩa khi diễn họa | mô hình lớn / đĩa đầy | giải phóng, chạy lại; có kiểm trước khi chạy |
| "Sẵn sàng nộp" không bật | còn mục chặn | `arch needs` hoặc xem khung "Việc tiếp theo" |
| Chữ ký "không còn khớp" | thiết kế đã đổi sau khi ký | tạo rev mới và ký lại; không sửa tay |
| Bảng giá báo lỗi | thiếu nguồn/ngày, số sai | sửa theo thông báo nêu đúng dòng; DEMO bị từ chối |

---

# Phần II. Quy trình vận hành cadfabric trong doanh nghiệp

Phần này là **quy trình** (ai làm gì, khi nào, ghi lại ở đâu). Nhãn: **ĐỌC** = đọc từ mã; **ĐO** = đã chạy và có số; **ĐỀ XUẤT** = quy trình tôi đề nghị, chưa thử ở doanh nghiệp thật (doanh nghiệp chỉnh theo thực tế).

## 11. Quy trình vận hành

### 11.1 Ngày đầu: checklist cho người quản trị máy (ĐỀ XUẤT)

| # | Việc | Cách kiểm đã xong |
|---|---|---|
| 1 | Cài cadfabric (mục 2) trên **một** máy làm máy chủ của văn phòng | mở được `/studio`, không báo lỗi |
| 2 | Chạy `cadfabric arch setup` (nếu thiếu: `cadfabric arch setup --install`) | mọi dòng OK (9 thư viện bắt buộc); Blender OK nếu cần diễn họa |
| 3 | Đặt thư mục chuẩn văn phòng trên ổ chung: biến `CADFABRIC_OFFICE_DIR` (mặc định `<thư mục dữ liệu>/office_standards`) | thư mục tồn tại, có quyền ghi cho đúng nhóm |
| 4 | Ghi lại **4 chỗ** cần sao lưu (mục 11.3) và đặt lịch sao lưu | có một bản sao thử mở được |
| 5 | Cấu hình mô hình (mục 11.5) và chính sách gửi dữ liệu ra ngoài | có người trưởng phòng ký chấp thuận bằng văn bản |
| 6 | Chạy một dự án mẫu (mục 8b) và so với kết quả đã công bố | cùng số cổng đạt, cùng danh sách mục chặn |
| 7 | Tạo danh bạ người ký và nhập bảng giá (mục 3) | `arch needs` không còn báo thiếu giá và người ký |
| 8 | Phổ biến mục 9 ("điều cadfabric không làm") cho cả nhóm | có biên bản |

### 11.2 Nhịp vận hành (ĐỀ XUẤT)

| Chu kỳ | Việc | Người |
|---|---|---|
| Mỗi dự án, đầu dự án | mở thư mục dự án riêng; nhập đề bài; chạy `cadfabric arch needs <dự án>` để biết còn thiếu gì | kiến trúc sư |
| Mỗi dự án, mỗi lần đổi | luôn tạo `rev` mới (sửa tay tệp thiết kế là **không được**); xem chênh lệch bằng `arch diff` | kiến trúc sư |
| Mỗi dự án, trước khi ký | chạy lại toàn bộ cổng, xem "Đối chiếu đề bài" và danh sách mục chặn | chủ trì |
| Hằng ngày | sao lưu tự động (11.3); xem nhật ký lỗi của máy chủ nếu có người báo sự cố | quản trị máy |
| Hằng tuần | rà các mẫu 3D "chờ duyệt giấy phép" (11.7); rà các ghi chép chạy thử (mục 13) | trưởng phòng |
| Hằng quý | rà bảng giá (hạn hiệu lực, nguồn); thử **khôi phục** từ bản sao lưu; xem lại ngưỡng quy chuẩn đã xác nhận có văn bản mới | QS; quản trị máy; người có chứng chỉ |
| Khi có phiên bản mới | làm theo 11.4 | quản trị máy |

### 11.3 Sao lưu và khôi phục

Bốn nơi chứa dữ liệu của văn phòng (ĐỌC từ mã):

| Nơi | Chứa gì | Mặc định |
|---|---|---|
| Thư mục dự án | thiết kế, các `rev`, bản vẽ, IFC, chữ ký, nhật ký chênh lệch, lựa chọn mẫu 3D theo dự án (`inputs/asset_choices.json`) | thư mục bạn tự chọn cho từng dự án |
| Thư mục chuẩn văn phòng | bảng giá, danh bạ người ký, ngưỡng đã xác nhận, chuẩn riêng | `<thư mục dữ liệu>/office_standards` hoặc `CADFABRIC_OFFICE_DIR` |
| Thư mục dữ liệu | **kho mẫu 3D** (`archviz_cache`: mẫu tải về và mẫu của văn phòng, kèm giấy phép và người duyệt), lịch sử hội thoại | Linux `~/.local/share/cadfabric`; Windows `%LOCALAPPDATA%\cadfabric` |
| Tệp cấu hình | mô hình dùng, ngân sách, cờ gửi ra ngoài | Linux `~/.config/cadfabric/config.json`; Windows `%APPDATA%\cadfabric` |

Quy trình (ĐỀ XUẤT):
1. Sao lưu hằng ngày cả bốn nơi sang ổ khác máy chủ; giữ tối thiểu 30 bản ngày và 12 bản tháng.
2. **Tệp khóa mô hình** (`key_file`) không đưa vào bản sao lưu chung; để trong kho bí mật của doanh nghiệp.
3. Hằng quý khôi phục thử vào một máy trống và mở một dự án cũ; chỉ coi sao lưu là dùng được sau lần thử đó.
4. Dự án đã phát hành: lưu bản nén bất biến (chỉ đọc) của thư mục dự án cùng gói bàn giao; mã băm trong chữ ký giúp phát hiện sửa đổi sau khi ký.

Khôi phục mẫu 3D đã gỡ: "Bộ sưu tập của tôi" chỉ **đánh dấu** gỡ chứ không xóa tệp (ĐỌC), nên có thể đưa mẫu trở lại trạng thái dùng.

### 11.4 Nâng cấp phiên bản (ĐỀ XUẤT; CHƯA KIỂM trên Windows của doanh nghiệp)

1. Sao lưu (11.3) rồi mới nâng cấp. Giữ bộ cài cũ để quay lại.
2. Nâng cấp **trên một máy thử trước**, không phải máy chủ đang dùng.
3. Mở dự án mẫu (8b) và một dự án thật đã xong; so số cổng đạt và danh sách mục chặn với trước khi nâng cấp. Khác nhau thì dừng và ghi lại.
4. Chạy `cadfabric arch setup` để chắc môi trường kiến trúc đủ.
5. Chỉ sau đó mới nâng cấp máy chủ chính, ngoài giờ làm việc. Nhớ: bản mã hiện tại là 0.36.0 nhưng bộ cài đóng gói sẵn có thể cũ hơn (mục 2); dựng lại bộ cài trước khi triển khai.
6. Mỗi `rev` không bị ghi đè, nhưng việc dự án cũ mở được dưới phiên bản mới là **CHƯA KIỂM** cho mọi phiên bản: luôn thử bước 3.

### 11.5 Mô hình, chi phí, dữ liệu gửi ra ngoài

Cấu hình (`config.json` hoặc hộp thoại cài đặt): `worker`, `worker_model`, `worker_effort` cho việc "sửa bằng lời" và các bước phụ; `planner`, `planner_model` cho việc lập kế hoạch; `ask_external`.

- `ask_external` mặc định **bật**: máy hỏi trước khi gửi nội dung ra dịch vụ ngoài (ĐỌC). Doanh nghiệp quyết định tắt hay giữ theo chính sách bảo mật; **đừng tắt** khi dự án có thông tin khách hàng mà chưa có chấp thuận.
- Cái được gửi ra khi dùng mô hình ngoài: bản tóm tắt thiết kế (mã phần tử, SKU, tên và hình chữ nhật các phòng, vị trí đồ) và câu người dùng gõ. Không có tệp IFC hay ảnh. (ĐỌC từ `patch_from_nl`.) Câu gõ không nên chứa thông tin cá nhân.
- Chi phí đo cho "sửa bằng lời" với Claude Haiku: khoảng **0,003–0,004 USD một câu** (ĐO: 0,087 USD / 29 câu; 0,061 USD / 14 câu). Mô hình cục bộ (Qwen/Ollama) không tốn tiền nhưng chậm hơn (trung vị 18–33 s một câu với bản 14B, ĐO). Hãy đặt ngân sách tháng cho dịch vụ ngoài và xem hóa đơn hằng tháng.
- Độ chính xác: xem `eval/chat_edit/README.md`. Mô hình có thể hiểu sai; vì vậy **không có sửa nào được ghi nếu người dùng chưa xem trước và bấm xác nhận**, và có những thao tác bắt buộc tích "Tôi đã đọc".
- Đổi mô hình hoặc nâng phiên bản mô hình: chạy lại bộ đo (`eval/chat_edit/run_eval.py cf:<mô hình>`) rồi mới đổi cho cả văn phòng.

### 11.6 Quy trình "sửa thiết kế bằng lời" (SOP cho nhân viên)

1. **Khi nào dùng:** chỉnh nội thất, cửa, chiều cao tầng, thêm thang máy hoặc quầy lễ tân trên một `rev` **chưa ký**. Đổi hình khối, số tầng, lô đất: sửa đề bài và dựng lại, không dùng chức năng này.
2. **Sau khi đã ký:** mọi sửa đổi tạo `rev` mới và **ký lại**; chữ ký cũ không còn khớp là đúng thiết kế.
3. Gõ câu ngắn, nêu **mã phần tử** (FX-…, D-…) nếu biết; nêu rõ hướng và đơn vị ("sang phải 30 cm").
4. Đọc màn hình xem trước: danh sách thay đổi, cổng quy chuẩn trước/sau, cổng nào trượt thêm, cảnh báo. Có "Máy cần hỏi lại" thì sửa câu cho rõ rồi xem trước lại; máy chưa đổi gì.
5. Có cảnh báo (cửa của giếng thang, từ 4 phần tử trở lên) thì đọc từng dòng; chỉ tích khi đúng ý.
6. Cổng trượt thêm: không áp dụng cho tới khi hiểu vì sao; phần tử đang khóa: người khóa mở khóa hoặc xin ý kiến.
7. Điền **ô tên đầu trang** (bắt buộc: máy từ chối nếu thiếu) rồi bấm "Tạo revision mới": chờ dựng xong (dự án thử mất cỡ chục giây; dự án lớn lâu hơn, chưa đo), xem lại bản vẽ và "Đối chiếu đề bài".
8. Sai thì không "hoàn tác" trên chỗ cũ; mở lại `rev` trước và tạo `rev` mới từ đó.
9. Chức năng này chỉ chạy khi mở `/studio` **trên chính máy chủ** (ĐỌC: bị từ chối khi chạy với `--allow-remote`). Người ở máy khác dùng điều khiển từ xa (RDP) vào máy chủ hoặc dùng chung một máy làm việc.

### 11.7 Quy trình mẫu 3D riêng của văn phòng

1. **Ai tải:** nhân viên thiết kế, ở `/studio` → Công cụ → "Thêm mẫu 3D của tôi". Khai đúng nhóm, giấy phép, kích thước thật, tác giả/nguồn.
2. **Ai duyệt giấy phép:** một người **có tên** được trưởng phòng chỉ định (thường người quản lý thư viện), đối chiếu giấy phép gốc rồi bấm "Tôi duyệt giấy phép". Máy không tự duyệt; người tải và người duyệt nên là hai người (ĐỀ XUẤT).
3. **Loại giấy phép:** CC0, CC-BY (phải ghi tác giả), tự sở hữu, độc quyền, chỉ dùng render. Mẫu "chỉ dùng render" **không** nằm trong tệp 3D bàn giao khách. Giấy phép lạ bị cách ly, không dùng được.
4. **Đưa vào dự án:** mẫu đã duyệt chưa tự dùng. Ở tab **"Nội thất & cây"**, dòng của SKU cần đổi (ví dụ giường đôi) có nút "🔎 Tìm mẫu" và ô "Gợi ý"; mẫu của văn phòng hiện là "có sẵn trong máy". Người có tên (ô tên đầu trang) bấm dùng để gán; mỗi lần gán ghi tên người chọn (ĐO: giường tải lên được dùng cho cả 6 giường trong cảnh thử).
5. **Gỡ mẫu:** "Gỡ khỏi bộ sưu tập" (đánh dấu, không xóa). Từ lần dựng sau, mẫu không còn được dùng (ảnh đã dựng trước đó không tự đổi).
6. **Hằng tuần:** rà danh sách "chờ duyệt"; mẫu để quá 30 ngày thì hỏi người tải hoặc gỡ (ĐỀ XUẤT).

### 11.8 Truy vết: cái gì được ghi và cái gì chưa

| Được ghi (ĐỌC) | Ở đâu |
|---|---|
| Mỗi `rev`: **ai yêu cầu, lý do, các thao tác**, mã băm trước/sau, chênh lệch diện tích và chi phí. Với "sửa bằng lời": người = tên ở đầu trang, lý do = câu đã gõ (ĐO bằng test) | `revisions/<rev>/revision_log.json`; `arch diff` |
| Chữ ký 4 vai, gắn với mã băm của `rev` | gói bàn giao |
| Người xác nhận ngưỡng quy chuẩn, chứng chỉ, điều khoản | `design_rules.json` |
| Người duyệt giấy phép mẫu 3D | sổ đăng ký kho mẫu |
| Người gán mẫu cho phần tử/SKU | `inputs/asset_choices.json` (có lịch sử) |
| Thao tác khóa/mở khóa phần tử | tệp khóa của dự án (kèm tên) |

**Chưa có:** phân quyền theo người dùng và nhật ký "ai mở dự án nào" của cả máy chủ; ai vào được máy chủ là thấy mọi dự án. Doanh nghiệp bù bằng phân quyền thư mục/ổ chung và nhật ký của hệ điều hành (ĐỀ XUẤT). Ghi tên trong các ô "ghi họ tên" do người dùng tự gõ, **chưa có xác thực danh tính**: nên quy định bằng nội quy, và kiểm lại bằng chữ ký trên hồ sơ giấy.

### 11.9 Ai chịu trách nhiệm việc gì (ĐỀ XUẤT)

R = làm; A = chịu trách nhiệm cuối; C = được hỏi; I = được báo.

| Việc | Trưởng phòng | KTS | Kỹ sư KC/CĐ | QS | Người chứng chỉ | Quản trị máy |
|---|---|---|---|---|---|---|
| Cài đặt, nâng cấp, sao lưu | A | I | I | I | I | R |
| Bảng giá chung | A | C | I | R | I | I |
| Xác nhận ngưỡng quy chuẩn | A | C | C | I | R | I |
| Chọn phương án, nhập đề bài | A | R | C | I | I | I |
| Sửa thiết kế (bằng lời hoặc sửa đề bài) | A | R | C | I | I | I |
| Bản tính kết cấu, cơ điện | A | C | R | I | I | I |
| Dự toán | A | C | I | R | I | I |
| Duyệt giấy phép mẫu 3D | A | C | I | I | R (hoặc người được chỉ định) | I |
| Ký và phát hành | A | R | R | R | C | I |
| Cấu hình mô hình, ngân sách, chính sách gửi ra ngoài | A | I | I | I | I | R |

### 11.10 Sự cố và cách xử lý bổ sung

| Hiện tượng | Nguyên nhân thường gặp | Xử lý |
|---|---|---|
| "Sửa bằng lời" báo lỗi mô hình (ví dụ 401, 503, không kết nối) | khóa hết hạn, máy chủ mô hình tắt, mất mạng | kiểm cấu hình `worker`, khóa và địa chỉ; trong lúc chờ vẫn làm được bằng cách sửa đề bài; **không** sửa tay tệp thiết kế |
| Xem trước báo "chưa kiểm được cổng quy chuẩn" hoặc lỗi sandbox | chưa cài môi trường kiến trúc (xem trước chạy các cổng trong môi trường đó, như `arch build`; ĐO: ~2 s trên dự án thử) | `cadfabric arch setup --install`, rồi `cadfabric arch setup` phải báo OK; không áp dụng các sửa quan trọng khi cổng chưa kiểm |
| Nút "Tạo revision" bị khóa | có lỗi, phần tử khóa, hoặc còn cảnh báo chưa tích | đọc từng dòng trong khung xem trước |
| Thang máy báo "không có chỗ" | lô hẹp, sảnh không đủ khoảng trống (ĐO: lô 8 m không vừa thang 1000 kg) | đổi tải trọng/loại thang hoặc chỉnh mặt bằng; không ép |
| Tải mẫu 3D bị từ chối do kích thước | kích thước khai lệch tỉ lệ mẫu quá 25% | kiểm lại đơn vị của tệp; khai đúng kích thước thật |
| Mẫu đã duyệt nhưng không thấy trong cảnh | chưa ai gán cho SKU | gán ở tab "Nội thất & cây" (11.7 bước 4) |
| Chức năng sửa/tải bị từ chối "local only" | máy chủ mở với `--allow-remote` | mở `/studio` trên chính máy chủ |
| Dữ liệu dự án mất | không có sao lưu | khôi phục theo 11.3; nếu chưa có, ghi nhận để đưa vào bài học |

**Khi nào dừng và báo:** nếu máy chỉ ra một lỗi chuyên môn (cổng quy chuẩn trượt, va chạm) mà nhóm không đồng ý hoặc không hiểu, **không** bỏ qua bằng cách đổi ngưỡng. Báo người chứng chỉ; ngưỡng chỉ đổi bằng xác nhận có tên (mục 3).

## 12. Chạy thử 4–8 tuần (ĐỀ XUẤT) và điều kiện kết luận

| Tuần | Làm | Ghi lại |
|---|---|---|
| 1 | checklist 11.1; một dự án đã xong chạy lại bằng cadfabric | số cổng đạt, số mục chặn, điều khó hiểu |
| 2–3 | thiết lập văn phòng (mục 3); người chứng chỉ xác nhận các ngưỡng đang dùng | số ngưỡng đã xác nhận / 43 |
| 4–7 | 1–2 dự án thật chạy song song cách làm cũ; dùng `arch compare` chấm mù | mẫu ở mục 13 mỗi dự án |
| 8 | họp kết luận theo mục 8 | quyết định: mở rộng / giữ thử / dừng |

**Dừng hoặc quay lại** nếu: có hồ sơ gửi ra ngoài thiếu nhãn BẢN NHÁP; có chữ ký gắn nhầm bản; hoặc một lỗi quy chuẩn máy "đạt" mà người chứng chỉ chỉ ra là sai (ghi lại và dừng việc dùng cổng đó cho tới khi sửa).

## 13. Mẫu ghi chép trong lúc chạy thử

Tệp `docs/mau-ghi-chep-chay-thu.csv` (mở bằng Excel). Mỗi dòng một sự việc:

| Cột | Ý nghĩa |
|---|---|
| ngày, dự án, rev, người | khi nào, dự án nào, bản nào, ai |
| loại | `tiet_kiem` (máy nhanh hơn) / `bat_duoc_loi` / `bo_sot_loi` / `vap` (khó dùng) / `su_co` / `sua_bang_loi` |
| mô tả | nêu cụ thể; với `sua_bang_loi` chép nguyên câu đã gõ |
| phút_tiết_kiệm hoặc mất | ước tính của người dùng, ghi rõ là ước tính |
| kết_quả_câu_sửa | `dung` / `sai` / `hoi_lai` / `bi_chan` (chỉ cho `sua_bang_loi`) |

Các câu `sua_bang_loi` thật của nhân viên là **bộ đo độc lập** (bộ C) tốt nhất: cuối đợt chạy thử, chạy chúng qua `eval/chat_edit/run_eval.py` để biết độ chính xác trên cách nói thật của văn phòng, thay vì dựa vào số của người viết phần mềm.
