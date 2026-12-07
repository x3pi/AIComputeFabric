# Chế độ cơ khí (`cadfabric mech`)

Dùng cho thiết kế cơ khí có kích thước đo được. Luồng đồ hoạ Blender không thay đổi.

```
cố vấn lập danh sách kiểm từ spec.md -> cố vấn lập kế hoạch -> duyệt (app: tự động, mặc định; lệnh cadfabric mech: bạn gõ approve)
  -> mỗi chi tiết: Qwen làm -> máy kiểm -> (kẹt) cố vấn gợi ý -> Qwen sửa -> (vẫn kẹt) cố vấn làm nốt
  -> lắp ráp -> máy kiểm -> (chưa đạt) cố vấn sửa
```

## Cần có

- Docker (mã do model viết chỉ chạy trong container không mạng, không gắn thư mục của máy).
- Một cố vấn trong cài đặt cadfabric, ví dụ `cadfabric configure --advisor-cli claude`.
- Model thực thi local đã cấu hình (`url`, `key_file`, mặc định Qwen qua gateway hoặc model thực thi đã phân bổ trong Cài đặt).

## Thư mục dự án

| Tệp | Ai viết | Nội dung |
|---|---|---|
| `spec.md` | bạn, hoặc cố vấn từ `--request` | yêu cầu đo được |
| `hw.py` (không bắt buộc) | bạn | linh kiện mua sẵn, kích thước thật |
| `requirements.json` | cố vấn, bạn sửa được | danh sách phép đo cho từng yêu cầu; model thiết kế không sửa được |
| `check_auto.py` | cố vấn (AI viết mã), bạn phải đọc | phép kiểm riêng cho sản phẩm, chạy trong sandbox |
| `check.py` (không bắt buộc) | bạn | máy kiểm riêng; đọc `*.brep` và `meta.json`, in `GRADE {json}` |
| `plan.py`, `plan.md` | cố vấn | hằng số, hàm trợ giúp, danh sách việc, phép lắp (viết hai bước; bước thiết kế được giữ lại nếu bước lắp ráp lỗi) |
| `work/` | máy | trạng thái, mọi câu trả lời của model |
| `out/` | máy | `assembly.step`, `stl.tar`, `model.py`, `report.md` |

## Kiểm tra: chung cho mọi máy

Mỗi dự án luôn được kiểm cơ bản (mỗi chi tiết là một khối hợp lệ, không chồng thể tích) hoặc bằng `check.py` riêng nếu có. Ngoài ra, `requirements.json` mô tả bằng **dữ liệu** những gì cần đo, để không phải viết mã kiểm cho từng máy.

```json
{"requirements": [
  {"id": "R1", "text": "Tấm đế 60 x 60 x 6", "check": "bbox", "part": "plate", "size": [60, 60, 6]},
  {"id": "R2", "text": "4 lỗ M3 xuyên suốt", "check": "hole", "part": "plate", "diameter": 3.4, "axis": "z", "count": 4,
   "positions": [[15.5, 15.5], [-15.5, 15.5], [-15.5, -15.5], [15.5, -15.5]], "through": true},
  {"id": "R3", "text": "Chịu mô-men 0,4 Nm", "check": null, "why": "cần tính bền"}
]}
```

| `check` | Đo gì | Trường |
|---|---|---|
| `parts` | số chi tiết theo tên | `part`, `count` |
| `bbox` | kích thước bao | `part`, `size`; `tol`, `any_order` |
| `extent` | vị trí trong hệ toạ độ | `part`; `x`/`y`/`z` = [min, max] |
| `hole` | lỗ tròn: cỡ, số lượng, vị trí, xuyên, độ sâu | `part`, `diameter`; `axis`, `count`, `positions`, `through`, `depth`, `tol` |
| `cylinder` | trục, chốt, vấu | như `hole`, thay `depth` bằng `length` |
| `mass` | khối lượng | `part`, `density`; `min`, `max` |
| `distance` | khoảng cách nhỏ nhất (khe hở) | `a`, `b`; `min`, `max`; `near` (chỉ xét cặp kề nhau: khe ghép giữa các tấm) |
| `no_overlap` | hai nhóm chi tiết không lấn nhau | `a`, `b` |
| `fits` | nằm lọt bàn in / phôi | `part`, `box` |
| `valid` | khối B-rep hợp lệ, kín, đúng số khối | `part`; `solids` (mặc định 1) |
| `bound` | một cạnh hoặc một kích thước của hộp bao (đỉnh cao nhất, bề rộng phủ bì…) | `part`; `xmin`…`zmax`, `dx`/`dy`/`dz` = [thấp, cao]; `group` (đo chung nhiều chi tiết) |
| `wall` | bề dày thành, đo theo pháp tuyến tại ~600 điểm lấy mẫu | `part`; `min` (chỗ mỏng nhất), `nominal` [thấp, cao] (trung vị theo diện tích), `within` (chỉ một vùng) |
| `symmetric` | đối xứng gương (cặp trái/phải hoặc tự đối xứng) | `a`, `plane`; `b` hoặc `swap` ["_L", "_R"] (mọi cặp một lần), `at`, `tol` |
| `com` | trọng tâm (khối lượng riêng đều) | `part`; `x`/`y`/`z` = [thấp, cao] |
| `probe` | một đường thẳng song song trục gặp vật liệu ở đâu (cao độ cục bộ, lỗ thông) | `part`, `axis`, `at`; `from` "-"/"+", `hit` [thấp, cao] hoặc `miss: true` |
| `connected` | các chi tiết liền một khối / nối về chi tiết gốc (không lơ lửng), có thể qua chi tiết khác | `part`; `to`, `max_gap` |

`part` nhận mẫu tên (`leg_*`) hoặc `@all` (cả cụm, không dùng cho `hole`/`cylinder`). Dung sai mặc định 0,2 mm.

- **Chưa kiểm không phải là đạt.** Yêu cầu có `check: null`, mục viết sai, và số yêu cầu có ở đầu dòng trong `spec.md` (`R4: …`) nhưng thiếu trong danh sách đều được liệt kê "CHƯA KIỂM" trong `plan.md`, thẻ duyệt, thẻ kết quả và `report.md`.
- Nếu `spec.md` không đánh số kiểu `R1`, `R2` đầu dòng, máy không phát hiện được yêu cầu bị bỏ sót; bạn phải tự đối chiếu (có dòng lưu ý).
- Danh sách được duyệt cùng kế hoạch: sửa nó thì phải duyệt lại. Nó được lập riêng, trước bản thiết kế; model thiết kế chỉ được cho biết tên chi tiết (lúc sửa lỗi thì thấy các phép kiểm đang trượt).
- Đổi `spec.md` rồi lập lại kế hoạch: danh sách chưa ai sửa tay được lập lại; danh sách đã sửa tay được giữ và có cảnh báo.
- Dự án đã có `check.py` thì không tự lập danh sách. Dự án cũ: `cadfabric mech requirements --project DIR`, hoặc nút **Lập danh sách kiểm từ spec.md** ở thẻ kết quả.
### `check_auto.py`: mã kiểm do AI viết

Khi còn yêu cầu mà danh sách không đo được (hoặc đề có lắp ghép, khớp, ổ bi, vít…), cố vấn được nhờ viết thêm `check_auto.py`. Đây là **mã do AI viết, có thể sai**, nên **chỉ để tham khảo**: chạy một lần trên mô hình được giao, trong container riêng; kết quả hiện ở thẻ kết quả và `report.md` nhưng **không tính vào đạt/trượt và không kích hoạt vòng sửa**. Vì vậy lỗi thật mà chỉ mã này phát hiện sẽ không tự sửa: đọc kết quả rồi sửa bằng `@tên_chi_tiết`, hoặc biến phép đó thành mục trong `requirements.json` / `check.py`. Bỏ qua bằng `plan --no-auto-check`.

- Bị từ chối (nhờ viết lại một lần) nếu: nhập thư viện bị cấm; có phép **đạt khi không có chi tiết nào của sản phẩm** (chạy thử với một khối giả); khai báo phép kiểm mà không chạy; gọi hàm không tồn tại (chạy thử lần hai với khối thế chỗ đúng tên). Bị từ chối cả hai lần thì không dùng, có dòng lưu ý và các yêu cầu giữ nguyên "chưa kiểm".
- Yêu cầu chỉ được mã này kiểm **không bị coi là đã đo**: nằm ở mục riêng "chỉ kiểm bằng mã do AI viết", kèm lý do danh sách không đo được; thẻ kết quả không hiện dấu xanh.
- Chỉ đúng số mới tính: phép `R3a` không nói gì về `R3` hay `R3b`.
- Các cổng trên **không** phát hiện được phép kiểm sai về nội dung (ví dụ ghi cứng kích thước thay vì đo hình, hay trượt trên hình đúng).
- Tệp sinh trước khi có các cổng này, hoặc sửa tay, không được chạy thử lại.

- Chưa có phép kiểm cho: bo góc/vát, ren, rãnh, hình không tròn, khớp quay và va chạm khi chuyển động (quét nhiều tư thế), thể tích khoang rỗng, độ bền, độ nhám. Muốn đo những thứ này thì viết `check.py` (ví dụ `examples/mech/spider/check.py`).
- `wall` là phép **lấy mẫu**: chỗ mỏng nằm giữa hai điểm mẫu có thể bị bỏ sót; kết quả ghi số điểm và % diện tích dưới ngưỡng để phân biệt một điểm ở mép với cả một vùng mỏng.

### Độ mạnh của danh sách kiểm (đột biến hình học)

Khi bản dựng đạt mọi phép kiểm, máy tự làm sai mô hình có chủ đích, mỗi lần một chỗ (dời 1 chi tiết theo X/Y/Z, kéo dài theo một trục, lấp hết lỗ tròn, bỏ hẳn chi tiết; bước thay đổi = max(1 mm, 2% đường chéo chi tiết)) rồi đo lại bằng `requirements.json`. Thay đổi không phép kiểm nào phát hiện được liệt kê là **điểm mù** trong `report.md` và `work/mutation.json`. Không tốn token, không tính vào đạt/trượt; giới hạn 40 chi tiết và 300 giây (tuỳ chọn `mutation`, `mutation_parts`, `mutation_seconds`). Chạy lại cho dự án có sẵn: `cadfabric mech mutate --project DIR`. Điểm mù không phải lúc nào cũng là lỗi (vị trí một chi tiết mà spec để tự do thì dời vẫn đạt), nhưng là chỗ cần đọc lại spec. Các phép đột biến chỉ thay đổi cả chi tiết; sai ở mức chi tiết nhỏ (gân, ren, bán kính bo) không được thử.

## Lệnh

```bash
cadfabric mech setup                                   # dựng ảnh sandbox (một lần, cần mạng)
cadfabric mech plan    --project DIR [--request "..."] [--advisor agy:gemini-4-carbon@high]
cadfabric mech requirements --project DIR              # xem danh sách kiểm (chưa có thì nhờ cố vấn lập); plan --no-requirements để bỏ qua
cadfabric mech approve --project DIR                   # sau khi đọc plan.md; sửa spec/hw/plan/requirements thì phải duyệt lại
cadfabric mech run     --project DIR --budget-usd 10   # chạy tiếp được: việc đã đạt không làm lại
cadfabric mech edit    --project DIR --task leg --change "tăng bề dày thành thêm 1 mm"
cadfabric mech mutate  --project DIR                   # đo lại không gọi AI + độ mạnh danh sách kiểm (đột biến)
cadfabric mech status  --project DIR
cadfabric mech view    --project DIR                   # mở mô hình 3D (out/assembly.step) trong CadFabric
cadfabric mech animate --project DIR                   # dựng cảnh Blender khớp động (.blend/.glb) và xuất video MP4
```

`--advisor` nhận tên cố vấn đã cấu hình, tên có sẵn (`agy`, `codex`) hoặc dạng `tên[:model][@effort]` (ví dụ `agy:gemini-4-carbon@high`, `claude:opus@medium`).
`--followup-effort` mặc định là `auto`: giữ mức suy nghĩ cao ở bước thiết kế (`plan-design`), và tự hạ xuống `medium`/`low` ở các bước phụ (`plan-assembly`, `advice-*`, `fix`) để tiết kiệm 50–70% token model mạnh.
`--budget-usd` chặn **trước** mỗi lần gọi cố vấn; một lần gọi lớn có thể vượt trần. Chi phí lấy từ số CLI/API trả về; cố vấn không báo giá thì tính là 0.

## Giao diện Web/Desktop

Mở **Cài đặt → Phân bổ vai trò & Chế độ thiết kế**, chọn chế độ **Cơ khí chính xác (`mech`)**, phân bổ **Cố vấn** (model + reasoning effort), **Bước phụ / sửa lỗi** (`Tự động hạ effort` để tiết kiệm token), và **Thực thi** (Qwen local). Mặc định lập kế hoạch xong app **tự duyệt và cho Qwen dựng ngay**; bỏ chọn ô *Cơ khí: lập kế hoạch xong thì tự duyệt…* trong Cài đặt để tự xem kế hoạch và danh sách kiểm rồi bấm **Duyệt kế hoạch & Cho Qwen dựng**. Khi tự dựng, không ai xem trước danh sách kiểm và `check_auto.py`: hãy xem lại trong thẻ kết quả. App không tự dựng nếu dự án đã có kế hoạch mà `spec.md` không đổi (nội dung vừa nhắn chưa được đưa vào). Sửa riêng từng chi tiết bằng cú pháp `@tên_chi_tiết <yêu cầu>`, và mở STEP 3D hoặc xuất video Blender ngay trong giao diện.

## Mốc thời gian

Trong cửa sổ chat, mỗi câu hỏi (và mỗi nút bấm như duyệt, xuất video) có giờ gửi; mỗi câu trả lời, thẻ và mốc có giờ hiện ra và `+thời gian kể từ câu hỏi`; câu trả lời cuối ghi *hỏi … → xong …* và tổng thời gian. Chế độ cơ khí báo thêm từng mốc kèm thời gian riêng: đặc tả, danh sách kiểm, hai bước kế hoạch, từng chi tiết, từng vòng kiểm lắp ghép, từng lần sửa. Giờ được lưu cùng lịch sử.

## Giới hạn

- "Đạt" chỉ có nghĩa là qua được các phép kiểm đã liệt kê. Cố vấn có thể dịch sai một yêu cầu thành phép đo, nên hãy đọc danh sách trước khi duyệt. Không thay cho in thử, tính bền, đi dây hay đo linh kiện thật.
- Docker sandbox hiện chạy trên Linux/macOS (chưa chạy trên Windows).
