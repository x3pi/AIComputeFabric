# Luồng xử lý của cadfabric (kiến trúc) — bản đồ, hợp đồng vào/ra, cấu trúc module

Tài liệu này mô tả **đúng mã hiện tại**; bảng hợp đồng bên dưới được sinh từ
`src/cadfabric/arch_libraries/studio/flow_contract.json` và có test so khớp (`tests/test_flow_contract.py`).

## 1. Ba cửa vào, một bộ chạy

| Cửa vào | Cách chạy | Ghi lịch sử |
|---|---|---|
| Trang `/studio` (nút Chạy) | `dashboard.run_flow` — **bộ chạy duy nhất**, theo dữ liệu `flow_steps.json` | `<rev>/flow/state.json` + `flow/runs/<id>/events.jsonl` |
| Khung chat / lệnh CLI lẻ (`arch build`, `arch render`…) | gọi thẳng hàm `engine.*` | decorator `@recorded` biến lời gọi thành "lần chạy 1 bước" cùng nhật ký |
| `cadfabric arch auto` | `engine.run_auto_studio` = lập phương án (nếu cần) + tạo bản mới đổi phong cách + **gọi `run_flow`** (loại `archviz`/`package` theo tham số, truyền tham số từng bước) | như `/studio`, tên người chạy `arch auto` |

Từ bản này `arch auto` tôn trọng cấu hình luồng (bước bị tắt, điểm dừng, hợp đồng vào/ra) và chạy thêm bước `requirements`. Khác biệt đã biết so với bản cũ: `checks` trong kết quả chỉ còn `{all_ok, failed}` (không còn toàn bộ báo cáo cổng); chạy gặp lỗi/điểm dừng thì `run_auto_studio` ném `RuntimeError` nêu bước lỗi thay vì trả kết quả dở; sau vòng họp có `apply` thì các bước sau (`requirements`, `package`) chạy lần hai trên bản mới.

## 2. Dãy bước và hợp đồng vào/ra

Thứ tự cố định (`dashboard.STEP_FUNCS`; `validate_flow` từ chối thứ tự khác). Mỗi bước nhận `(project_dir, rev, params, log)` và **phải trả về dict**.

<!-- contract:begin -->
| # | Bước | Bắt buộc có trước | Đọc nếu có | Phải tạo ra |
|---|---|---|---|---|
| 1 | **interior** — Đề bài & phong cách | `design_spec.json` | — | `design_spec.json` |
| 2 | **site** — Khu đất | `design_spec.json` | — | `site/site_intake.json` |
| 3 | **build** — Dựng BIM | `design_spec.json` | — | `build/design.ifc`<br>`build/check_report.json`<br>`cost/estimate.json`<br>`build/element_map.json`<br>`cost/boq.xlsx`<br>`drawings/Ho_So_Ban_Ve_Kien_Truc_A3.pdf` |
| 4 | **edit** — Chỉnh sửa | `design_spec.json`<br>`build/design.ifc`<br>`build/element_map.json` | — | `edit/edit_summary.json` |
| 5 | **codecheck** — Tuân thủ | `design_spec.json`<br>`build/check_report.json` | `site/site_intake.json` | `build/codecheck.json`<br>`build/codecheck.md` |
| 6 | **coordination** — Va chạm 3D | `build/design.ifc` | `design_spec.json`<br>`build/check_report.json` | `build/clash_report.json`<br>`build/clash_report.csv`<br>`build/clash.bcf` |
| 7 | **sun** — Nắng | `design_spec.json` | `build/design.ifc`<br>`site/site_intake.json` | `build/sun_study.json` |
| 8 | **structure** — Kết cấu KS | `design_spec.json` | `inputs/data/structure_calc` | `build/structure_check.json` |
| 9 | **render** — Ảnh nhanh | `design_spec.json` | `build/design.ifc`<br>`build/model_inventory_blender.json` | `renders` |
| 10 | **archviz** — Diễn họa | `design_spec.json` | `build/design.ifc`<br>`build/issues.json`<br>`build/building_visual_full.glb`<br>`renders` | `archviz/scene/scene_manifest.json`<br>`archviz/reports/qa_report.json`<br>`archviz/renders/final` |
| 11 | **scorecard** — Bảng điểm | `design_spec.json` | `build/check_report.json`<br>`cost/estimate.json`<br>`build/visual_judge.json` | `build/stage_scorecard.json`<br>`build/quy_trinh_thiet_ke.json` |
| 12 | **documents** — Hồ sơ | `design_spec.json` | `drawings`<br>`site/site_intake.json`<br>`build/codecheck.json`<br>`cost/estimate.json` | `documents/danh_muc_ban_ve.csv`<br>`documents/thuyet_minh.md` |
| 13 | **permit** — Hồ sơ phép | `design_spec.json` | `drawings`<br>`build/structure_check.json`<br>`build/codecheck.md`<br>`site/site_intake.json`<br>`cost/estimate.json`<br>`approvals.json` | `documents/ho_so_xin_phep.json`<br>`documents/ho_so_xin_phep/INDEX.md` |
| 14 | **studio** — Họp bộ môn | `design_spec.json` | `build/check_report.json`<br>`archviz/reports/qa_report.json` | `@studio_round` |
| 15 | **requirements** — Đối chiếu đề | `design_spec.json` | `archviz/reports/qa_report.json`<br>`build/check_report.json` | `reports/requirement_matrix.json` |
| 16 | **decisions** — Duyệt | `design_spec.json` | `approvals.json`<br>`build/codecheck.json` | `decisions.json` |
| 17 | **package** — Đóng gói | `design_spec.json`<br>`build/design.ifc`<br>`cost/boq.xlsx`<br>`drawings/Ho_So_Ban_Ve_Kien_Truc_A3.pdf` | `renders`<br>`archviz/renders/final`<br>`reports/requirement_matrix.json` | `@package_zip` |
<!-- contract:end -->

Quy tắc kiểm soát (chế độ `contract` trong tài liệu luồng: `enforce` mặc định, `warn`, `off`):

1. **Trước bước** (`flow_contract.preflight`): thiếu tệp *Bắt buộc* → bước **không chạy**, lỗi ghi rõ tệp nào và bước nào tạo ra nó. Thiếu tệp *Đọc nếu có* → ghi cảnh báo "kết quả kém tin hơn", vẫn chạy.
2. **Sau bước** (`flow_contract.postcheck`): bước báo xong mà thiếu tệp *Phải tạo ra* → tính là **LỖI** (trước đây hiện "XONG" cho đến khi trang đọc lại đĩa).
3. Kết quả không phải dict → lỗi.
4. Cả hai lần kiểm đều ghi sự kiện `contract_check` vào nhật ký lần chạy, nên xem lại được vì sao một lần chạy dừng.
5. Hợp đồng chỉ khai điều đã đọc thấy trong mã (cột `evidence` trong JSON). Hợp đồng tự kiểm: `FC.validate` báo nếu một đầu vào bắt buộc không bước nào đứng trước tạo ra.

Đầu vào do **người** cung cấp (không phải bước máy): `inputs/brief.txt`, `inputs/*.jpg|png|webp` (`arch/inputs.py`: giới hạn 20 000 ký tự / 5 MB mỗi ảnh, kiểm magic bytes, ghi nguyên tử, giữ 20 bản lịch sử), và `design_spec.json` do `nl_planner` sinh từ đề bài.

## 3. Việc chưa kiểm chứng

- Hợp đồng đã chạy qua test với bước giả (không Blender, không IFC). **Chưa chạy một lần dựng thật** sau thay đổi này; cần chạy `arch build` + một luồng đầy đủ trên một dự án thật để chắc `produces` khớp mọi trường hợp (ví dụ `renders` khi Blender trả 0 ảnh).
- `uses` của `archviz` suy từ các chỗ `os.path.isfile` trong `pipeline.py`; chưa thử chạy archviz khi thiếu `build/`.

## 4. Cấu trúc module `arch/` (luồng)

| Module | Việc |
|---|---|
| `dashboard.py` | cấu hình luồng (nạp/kiểm/lưu), cài đặt các bước (`STEP_FUNCS`, 17 bước cập nhật 2026-12-14), trạng thái từ đĩa, `run_flow`, vai AI, mẫu 3D (`asset_slots`). Còn ~760 dòng (trước đây ~1130) |
| `flow_contract.py` | hợp đồng vào/ra (mục 2) |
| `flow_runs.py` | lịch sử chạy: nhật ký sự kiện, dấu vân tay đầu ra, run còn sống không, rerun, dọn |
| `flow_locks.py` | khoá phần tử |
| `flow_handover.py` | hồ sơ gọn bàn giao + sổ giả định |
| `flow_io.py` | đọc/ghi JSON nguyên tử, thời gian |
| `flow_graph.py`, `flow_record.py` | sơ đồ luồng; ghi lịch sử cho lời gọi ngoài `run_flow` |

`dashboard.py` vẫn re-export mọi tên đã chuyển (`dashboard.set_lock`, `dashboard.list_runs`…) nên code và test cũ không đổi.

## 5. Nợ cấu trúc còn lại

| # | Vấn đề | Đề xuất |
|---|---|---|
| 1 | `dashboard.py` còn lẫn cài đặt bước (`_step_*`) với bộ chạy và trạng thái | tách `flow_steps_impl.py`; cần chuyển chỗ `mock.patch.dict(D.STEP_FUNCS…)` của 11 test |
| 2 | `web.py` ~4440 dòng | tách route theo miền như `web_arch.py`, `web_mech.py`, `web_files.py` |
| 3 | Ba miền (`arch`, `mech`, `style`) + 40+ tệp phẳng ở gốc `cadfabric/` | gom `core/`, `agents/`, `web/` (đụng rất nhiều import, làm riêng một đợt) |

## 6. Đối chiếu chuẩn nghề và giao diện kiểm soát (2026-12-12)

Tra cứu (nguồn thứ cấp, chưa đọc văn bản gốc của chuẩn): RIBA Plan of Work 2020 chia 8 giai đoạn (0 Strategic Definition … 7 Use), mỗi giai đoạn có kết quả, công việc cốt lõi và **trao đổi thông tin** cuối giai đoạn, có **cổng giai đoạn** để biết cần những việc và hồ sơ nào; ISO 19650 mô tả môi trường dữ liệu chung với 4 trạng thái thông tin (Work in progress, Shared, Published, Archive), chuyển trạng thái phải qua kiểm tra/phê duyệt; thực hành duyệt có người đặt điểm kiểm theo mức hậu quả và khả năng đảo ngược, cho người duyệt đủ ngữ cảnh để không đồng ý, và ghi lại quyết định. Chưa lấy được danh mục hồ sơ từng giai đoạn từ bản RIBA gốc.

Áp dụng vào luồng:

| Chuẩn | Trước | Nay |
|---|---|---|
| Trao đổi thông tin cuối giai đoạn | đầu vào ngầm hiểu | hợp đồng vào/ra từng bước (mục 2), hiện ✓/✗ ngay trên bước |
| Cổng giai đoạn | cổng kỹ thuật nằm trong `build`/`archviz`, luồng không nói bước nào phục vụ bước chuẩn nào | `serves` trong hợp đồng: chip S0.3, S2.1… trên mỗi bước (kèm trạng thái từ `quy_trinh_thiet_ke.json` nếu đã chấm) |
| 4 trạng thái thông tin | không có | thanh `Đang làm → Chia sẻ → Đã phát hành → Lưu trữ` suy từ tệp: có báo cáo cổng đạt = Chia sẻ; đủ chữ ký đúng bản thiết kế = Đã phát hành; có bản mới hơn = Lưu trữ. Đây là tên gọi trạng thái, **không phải chứng nhận** tuân thủ ISO 19650 |
| Điểm kiểm có người | `pause_before` có sẵn | giữ; bổ sung lý do chặn/cũ ngay trên bước để người duyệt đủ ngữ cảnh |

Giao diện `/studio` (tab Luồng và Đường ống): khung Vào/ra mỗi bước; khung đỏ "Chưa chạy được" nêu tệp thiếu, bước nào tạo ra, kèm nút chạy từ bước đó; khung vàng "Đầu ra cũ hơn <bước/bản thiết kế>" (`stale_because`); ⛔ / ⟳ trên nút bước; nút Chạy bước này / Chạy từ đây hỏi lại thay vì chạy rồi lỗi khi thiếu đầu vào.

Chưa làm: bước người chọn phương án (S1.2) và ký phát hành (S4.2) vẫn nằm ngoài luồng máy (đã có ô chọn phương án và `approve` riêng); sửa trực tiếp tệp đầu ra của một bước (cố ý chưa làm: sửa thiết kế nên đi qua patch → bản mới có ghi sổ, để đảo ngược được).

## 7. Nhiều loại đường ống trong một dự án (2026-12-12)

Bộ chạy luồng (`arch/dashboard.py`: tệp bước nhiều lớp, lịch sử chạy, hợp đồng vào/ra, ngân sách, điểm dừng) dùng chung. Mỗi loại việc là một **hồ sơ đường ống** (`pipelines/`):

| Hồ sơ | Bước (id duy nhất toàn hệ thống) | Tệp bước của dự án | Thư mục làm việc |
|---|---|---|---|
| `arch` Kiến trúc & BIM | `interior … package` (17 bước, mục 2) | `flow_steps.json` | `revisions/revN/` (trạng thái ở `revisions/revN/flow/`) |
| `mech` Cơ khí (CadQuery) | `mech_plan`, `mech_requirements`, `mech_approve` (điểm dừng chờ người), `mech_build`, `mech_check`, `mech_audit`, `mech_export`, `mech_render`, `mech_animate` | `flow_steps.mech.json` | chính thư mục dự án (phiên bản duy nhất `main`; trạng thái ở `flow/`) |

**Chọn đường ống:** `<dự án>/pipeline.json` `{"active": "mech"}`. Chưa có tệp thì nhận ra theo nội dung thư mục (`revisions/` → arch; `spec.md`/`plan.py`/`part.py`/`request.md` → mech); mơ hồ hoặc trống thì giữ mặc định cũ là arch. Đổi đường ống chỉ ghi tệp đó: bước, trạng thái và lịch sử của đường ống kia nằm riêng nên đổi lại là thấy nguyên. Cách đổi: ô chọn trên đầu `/studio`, `cadfabric pipeline use <id>`, hoặc `POST /api/pipelines/select`.

**Bố cục module**
```
cadfabric/
  pipelines/            hồ sơ đường ống (mới)
    base.py             Profile: id, tệp bước, hợp đồng, hàm bước, cách nhận ra dự án, khả năng giao diện (caps)
    registry.py         danh sách hồ sơ · pipeline.json · for_project / select / describe
    arch_profile.py     hồ sơ kiến trúc (trỏ vào arch_libraries/studio/ như cũ)
    mech_profile.py     hồ sơ cơ khí
    mech_steps.py       hàm của từng bước cơ khí = một lệnh `cadfabric mech <lệnh>`
    data/mech/          steps.json + contract.json của cơ khí
  arch/                 nghiệp vụ kiến trúc + bộ chạy luồng dùng chung (dashboard, flow_*)
  mech/                 nghiệp vụ cơ khí; runtime.py dựng Project từ cài đặt (CLI và đường ống dùng chung)
```
**Thêm một loại đường ống mới** (vd. điện, kết cấu): (1) `pipelines/data/<id>/steps.json` + `contract.json` với id bước có tiền tố riêng; (2) `pipelines/<id>_steps.py` có `FUNCS = {id: hàm(project_dir, rev, params, log) -> dict}`, hàm phải `raise` khi không làm được việc; (3) `pipelines/<id>_profile.py` rồi thêm vào `registry.all_profiles`; (4) tham số mới thêm vào `_PARAM_SPEC` (có kiểm giá trị). Không cần sửa bộ chạy, API hay trang.

**Giao diện:** mục nào của hồ sơ không có (`caps`) thì ẩn: khóa phần tử, tab Nội thất & cây, đối chiếu đề bài, họp bộ môn, sơ đồ ArchViz chỉ có ở `arch`. "Chạy đường ống" của `mech` chạy tiếp từ bước chưa xong (bước tốn tiền cố vấn, không chạy lại từ đầu).

**Chưa kiểm chứng / còn nợ:** các hàm bước cơ khí mới thử bằng giả lập (`tests/test_pipelines.py`) và qua giao diện trên một thư mục cơ khí chỉ có `spec.md`; chưa chạy thật `plan → build` (cần cố vấn AI và hộp cát CadQuery). Đề bài của cơ khí nhập ở ô "Yêu cầu thiết kế" của bước 1 (chưa có trình sửa ảnh/đề bài riêng như kiến trúc). `arch/` còn chứa bộ chạy dùng chung: nên tách sang `flow/` khi có loại thứ ba.

## 8. Bước chuẩn nghề và dữ liệu cần người cung cấp (2026-12-12)

Đánh giá hiện trạng: `docs/DANH-GIA-DU-AN-13-12-2026.md` (kế hoạch cũ đã thực hiện, xem lịch sử git). Luồng kiến trúc từ 8 lên 12 bước; nguyên tắc: **máy chuẩn bị và kiểm, người quyết và ký**; thiếu số liệu thì ghi "thiếu/giả định", không tự điền.

| Bước | Việc | Đầu ra |
|---|---|---|
| `site` (sau `interior`) | tính diện tích đất, mật độ, hệ số sử dụng, số tầng, khoảng lùi từ `design_spec` và đối chiếu với chỉ tiêu quy hoạch **người nhập**; không có chỉ tiêu thì từng mục ghi `chua_co_chi_tieu` | `site/site_intake.json` |
| `codecheck` (sau `build`) | bảng cổng → quy chuẩn nêu trong tiêu đề cổng → kết quả; đếm ngưỡng `VERIFIED`/`ASSUMED`; kết luận "đạt theo ngưỡng chưa xác nhận" khác "đạt đã xác nhận" | `build/codecheck.json`, `.md` |
| `documents` (trước `studio`) | danh mục bản vẽ (số hiệu, định dạng, ngày, sha256, bản thiết kế) và thuyết minh nháp, mỗi mục ghi tệp nguồn, không gọi mô hình | `documents/danh_muc_ban_ve.csv`, `thuyet_minh.md` |
| `decisions` (trước `package`) | tổng hợp việc người còn phải làm: chọn phương án, chữ ký đúng bản thiết kế (chữ ký cũ lệch bản bị nêu), số chứng chỉ, cổng trượt, dữ liệu thiếu; **không ký** | `decisions.json` |

`decisions` mặc định **không dừng** luồng (giữ quyết định 12-09 "chạy trọn quy trình"); bật `pause_before` trong `flow_steps.json` nếu muốn dừng chờ người.

**Dữ liệu cần cung cấp** (`arch/data_needs.py`, API `/api/arch/data_needs`, lệnh `cadfabric arch needs --project …`, khung "📥 Cần bạn cung cấp" ở tab Đường ống). Mỗi mục nối vào tệp mà luồng thật sự đọc:

| Mục | Tệp | Dùng ở |
|---|---|---|
| Chỉ tiêu quy hoạch | `inputs/data/planning_cert/planning.json` (+ giấy tờ đính kèm) | `site` |
| Khảo sát địa chất/địa hình | `inputs/data/site_survey/` | `site`, báo cáo S0.2 |
| Xác nhận ngưỡng quy chuẩn | `design_rules.json` của thư mục văn phòng (đặt `status: VERIFIED` + điều khoản) | `codecheck` |
| Đơn giá có nguồn | `<dự án>/pricebook.json` (đã có cơ chế nạp; thiếu `source_id`/`effective_from` bị từ chối) | `build` (dự toán) |
| Bản tính kết cấu của kỹ sư | `inputs/data/structure_calc/` | thuyết minh, `decisions` |
| Người ký + số chứng chỉ | `inputs/data/signers/signers.json` | `decisions` |

Chưa nối được: bản tính kết cấu và khảo sát địa chất chỉ **được ghi nhận và nêu trong hồ sơ**; máy chưa đọc nội dung chúng để đổi móng/cọc hay tiết diện. Danh mục `norm_verification` chỉ hiện trạng thái; việc xác nhận từng ngưỡng với điều khoản là việc của người có chuyên môn.

**Đã sửa cùng đợt:** cổng A2 trượt trên nhà một tầng: `upgrade_spec_vertical_circulation` thoát sớm khi không có cầu thang/chỉ một tầng nên bước dời bộ bàn ghế chắn cửa không bao giờ chạy; nay chạy cho mọi công trình (`stair_studio._clear_seating_pass`).

**Còn thiếu so với kế hoạch** (chưa làm): phân tích môi trường định lượng (nắng, bóng đổ, ánh sáng ngày), kiểm va chạm 3D tổng quát KT-KC-MEP, gói hồ sơ xin phép theo mẫu, bộ đối chiếu với KTS thật, kiểm IFC bằng phần mềm ngoài.

## Bộ bản vẽ kiến trúc do bước `build` sinh (cập nhật 13/12/2026)

Tất cả sinh từ **cùng một `design_spec.json`** với IFC; thư mục `revisions/<rev>/drawings/`.

| Số hiệu | Nội dung | Định dạng | Mô-đun |
|---|---|---|---|
| KT-00, KT-01, KT-03, KT-04, NT-01 | tổng mặt bằng, mặt bằng tầng, **mặt đứng chính trục 1 + mặt cắt dọc A-A**, chi tiết, nội thất | PDF A3 (`Ho_So_Ban_Ve_Kien_Truc_A3.pdf`) | `drawings_2d.py` |
| A01, A02 | mặt bằng; mặt đứng/mặt cắt A-A (DXF **sơ lược**: khung, cao độ, mảng mặt tiền, không có cửa) | DXF | `drawings_2d.py` |
| **KT-05** / `MD01–MD04` / **A03** | **4 mặt đứng** (trước, phải, sau, trái): cửa theo kích thước thật, mái, cấu kiện mặt tiền, cao độ, trục | PDF A3, SVG, DXF | `elevations_2d.py` |
| **KT-06** / `MC01–MC02` / **A04** | **mặt cắt ngang B-B (qua cầu thang) và C-C (qua phòng lớn nhất)**: sàn, tường cắt, ô cửa, cột, dầm, cầu thang sơ đồ | PDF A3, SVG, DXF | `elevations_2d.py` |
| **PC-01** | **sơ đồ thoát nạn sơ bộ** từng tầng: lối ra, thang, khoảng cách chim bay từ phòng tới lối gần nhất | PDF A3, SVG | `egress_2d.py` |
| KC-01…03, ME-01…07 | kết cấu, cấp thoát nước, điện | PDF/DXF | `drawings_mep_struct.py` |
| `elevation_check.json` | mỗi cửa trong spec nằm trên đúng **một** mặt đứng, hoặc trong nhà (`inside`), hoặc tường chéo (`skew_not_drawn`, không vẽ, có báo) | JSON | `elevations_2d.check_drawings` |
| `egress_check.json` | khoảng cách thoát nạn từng phòng; ngưỡng đọc từ `engineering_presize_vn.json › life_safety › egress_straight_line_max_m`, **để trống có chủ ý** → không kết luận đạt/không đạt cho tới khi KS PCCC điền | JSON | `egress_2d.py` |

**Chưa vẽ** (ghi cả trên bản vẽ): phần nhìn thấy phía sau mặt cắt, kết cấu mái, chi tiết cầu thang (chỉ có sơ đồ), cửa trên tường chéo. Khoảng cách thoát nạn là đường chim bay: **cận dưới** của đường đi thực.

## Giai đoạn "Chỉnh sửa" (edit) trong đường ống (cập nhật 14/12/2026)

Chỉnh sửa bằng tay (trang `/choose`: kéo thả, tìm món trong bộ sưu tập, thay, bỏ, xoay, cao độ sàn, chuyển tầng, màu hoàn thiện riêng) là **Bước 4 của đường ống**, đứng **ngay sau `build` (Dựng BIM)** và **trước các bước tự kiểm tra (`codecheck`, `coordination`, `sun`, `structure`) + diễn họa (`render`, `archviz`)**. Khi người dùng sửa xong và chốt bản mới, chuỗi kiểm tra kỹ thuật và diễn họa tự động chạy trên đúng bố cục đã sửa; nếu bản đó chưa có `build/building.glb` thì bước báo lỗi rõ "chạy Dựng BIM trước" và nút mở trình chỉnh sửa trên `/studio` bị khoá.

- Bước `edit` (`arch/edit_stage.py`) **không sửa thiết kế**: nó ghi `edit/edit_summary.json` (thêm/bỏ/sửa gì so với bản trước, ai sửa, còn bao nhiêu thay đổi trong giỏ chưa lưu). Chạy cả luồng thì bước này chỉ ghi nhận.
- Việc sửa thật vẫn đi qua giỏ → 💾 Lưu (`change_set.commit`): tạo bản mới, dựng lại (`build`) và **ghi luôn `edit_summary.json` của bản mới**, nên trên `/studio` bước Chỉnh sửa hiện đã xong cho bản đó.
- Sau Lưu, nút "Chạy tiếp kiểm tra & hồ sơ" chạy tiếp từ `codecheck` (không dựng ảnh).
- Trên `/studio`, thẻ bước có nút "Mở trình chỉnh sửa" (`open_url` trong `flow_steps.json`).

### Tiêu chuẩn "chi tiết nào sửa được gì" (13/12/2026)

`arch_libraries/catalog/editable_attributes.json` (văn phòng ghi đè bằng tệp cùng tên trong `office_standards/`; module `arch/edit_schema.py`). Có **hai loại thay đổi** cho mọi chi tiết:

1. **Đổi đối tượng**: thay bằng chi tiết khác trong danh mục, giữ vị trí và hướng (mẫu cùng nhóm, rẻ hơn/đắt hơn, tìm từ bộ sưu tập). Đổi tivi 55 sang 65 cũng như đổi giường, cửa.
2. **Đổi thuộc tính**: chỉnh thông số của chính chi tiết (X, Y, xoay; cửa: vị trí trên tường).

Mỗi loại chi tiết (`by_category`) hoặc từng mã (`by_sku`) khai nó có những kiểu đổi đối tượng và thuộc tính nào; thêm loại mới là thêm một dòng dữ liệu. Trình chỉnh sửa vẽ bảng từ dữ liệu này (`furnish.state` gắn `edit` cho từng món/cửa), việc áp dụng đi qua `POST /api/arch/furnish/propose` với `kind: "attr"` rồi cùng cổng kiểm với kéo thả. Chỉ khai điều mã đã làm được (`implemented`); `tests/test_edit_schema.py` kiểm tệp khớp với mã và danh mục. Đã hỗ trợ đầy đủ **độ cao so với sàn (`elev_cm`)**, **chuyển tầng trực tiếp**, và **màu hoàn thiện riêng từng món (`finish_hex`)** (xem trực tiếp trong 3D và áp dụng vào ảnh diễn họa ArchViz; màu tường/mái tổng thể vẫn theo bảng màu công trình).
