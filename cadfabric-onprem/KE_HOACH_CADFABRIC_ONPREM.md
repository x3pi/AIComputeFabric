# KẾ HOẠCH TRIỂN KHAI DỰ ÁN `CADFABRIC ON-PREMISE`
**Sản phẩm:** Trạm AI Kỹ thuật CAD, Phân tích DFM & Báo giá Tự động Chạy Nội Bộ (**Zero-Leak / Air-Gapped Factory Appliance**)  
**Phiên bản kế hoạch:** v2.8 **CHỐT ĐỂ BÀN GIAO — bản doanh nghiệp dựa trên `cadfabric` + 4 thư viện tra cứu trước khi thiết kế (§0.6c), tập trung 3 trụ cột (§0.8)** · **Ngày chốt:** 2026-12-02  
**Trạng thái:** CHỈ LÀ KẾ HOẠCH — chưa có dòng mã nào được thực thi.  
**Mức chốt:** ✅ **Đã chốt để triển khai: Giai đoạn 0 (Tuần 1–2, xác minh)** gồm: spike trải phẳng, cổng chất lượng dữ liệu + Gold v0.1, nạp NIST/BenDFM, đo parser trên mẫu ABC, thêm `fid` vào mesh, đọc giấy phép, chuẩn bị bộ trình diễn mang tới xưởng. ⏸ **Chưa khóa: Sprint 1–4 đầy đủ** — chỉ khóa sau khi Giai đoạn 0 đạt các cổng ở §10 và chủ dự án trả lời 5 quyết định mở ở §10.  
**Nền tảng kế thừa:** `cadfabric v0.18.0` tại `ai-compute-fabric/tools/cad-fabric` (CadQuery/OCP 7.9 `cadquery>=2.4`, `viewer3d.js`, `stepmesh.py`, `mech/assembly_audit.py`, 16 Standard Skills). *`build123d` chỉ là thư viện mã do model sinh ra chạy trong sandbox, không phải dependency lõi.* + `AIComputeFabric` (`site-gateway` + Local Qwen Inference)

---

## 0. Kết quả rà soát kế hoạch v1.0 (đối chiếu mã `cadfabric` 0.18.0)

**Quy ước nhãn:** `[ĐÃ ĐO]` = đã kiểm chứng trong repo; `[GIẢ ĐỊNH]` = chưa đo, phải đo ở pilot; `[CẦN XÁC MINH]` = khẳng định chưa có bằng chứng. Mọi con số tiền, % tiết kiệm, ROI bên dưới mặc định là **`[GIẢ ĐỊNH]`** trừ khi ghi khác.

| # | Phát hiện | Mức | Xử lý trong v1.1 |
|---|---|---|---|
| R1 | `viewer3d.js`, `stepmesh.py` (OCP), `mech/assembly_audit.py` tồn tại `[ĐÃ ĐO]`. Nhưng `stepmesh` chỉ xuất mảng tam giác theo **`part`**, **không có `face_id`** B-Rep → "bấm cảnh báo, camera bay tới mặt lỗi" chưa làm được | Cao | Thêm task S1-T0: mở rộng mesh để mỗi tam giác mang `fid` (chỉ số `TopExp` ổn định). Cần sửa `cadfabric` (patch upstream hoặc wrapper) |
| R2 | Lõi dùng **CadQuery/OCP**, không phải `build123d 0.13` | Trung | Sửa mô tả; `dfm_analyzer` gọi OCP trực tiếp như `stepmesh` |
| R3 | `web.py` là `http.server` một file, **một token dùng chung**, mặc định bind `127.0.0.1`; **chưa có tài khoản/RBAC** | Cao | `portal.py` là việc xây mới (users, session, RBAC, audit), không phải wrapper mỏng. Quyết định kiến trúc ở §3.3 |
| R4 | `RobotArm6DOF` (58 chi tiết) và `SmartSensorBox` **không có trong repo** (chỉ có `examples/mech/spider`) `[CẦN XÁC MINH]` | Cao | Kịch bản 2, 3 chỉ demo sau khi dựng lại và tự chạy đạt thật. Số "6/6 PASS, 14/14 PASS, 42.3 mm³" là minh họa, **không phải kết quả đã đo** |
| R5 | Phạm vi 12 tuần quá rộng: 4 công nghệ (CNC, tấm, FDM, ép nhựa) + RFQ + portal + license + đóng gói | Cao | MVP: **chỉ CNC 3 trục** ở Sprint 1–2; tấm kim loại Sprint 3; FDM/ép nhựa **ngoài phạm vi v1** |
| R6 | KPI "≥90% nhận diện đúng" không có tập chuẩn, không nói precision/recall | Cao | Định nghĩa ground truth sinh bằng tham số (§6.1) |
| R7 | "0 bytes egress" và "$0 chi phí" là tuyên bố chưa có cách chứng minh | Cao | Cơ chế chứng minh ở §3.4 (firewall + bộ đếm gói); "$0" đổi thành "không phí token cloud; vẫn có điện + phần cứng" |
| R8 | Giá đối thủ, giá gói, ROI 2–4 tháng, giảm 85–90% **không có nguồn** | Trung | Chuyển thành `[GIẢ ĐỊNH]`; bỏ giá đối thủ; đo thật ở pilot |
| R9 | Thiếu: đơn vị inch/mm, STEP hỏng, OCCT crash, timeout, PDF scan cần OCR/vision, prompt injection từ PDF, giấy phép phân phối | Trung | Thêm §4.11 và §8 |
| R10 | Ed25519 + hardware fingerprint trên mã Python **dễ bị gỡ** | Thấp | Nói thẳng: license ngăn dùng vượt phạm vi vô ý, không ngăn kẻ cố ý; không đầu tư chống crack ở v1 |
| R11 | Chế độ `mech` cần "cố vấn" (vd. Claude CLI) → **mâu thuẫn Air-Gapped** | Cao | Rủi ro #5 ở §8: cấu hình offline = Qwen local hoặc tắt; không hứa dựng CAD phức tạp offline |

---

## 0.5. Nguyên tắc sản phẩm — "đơn giản đến mức không cần hướng dẫn"

Lấy cảm hứng từ tư tưởng Steve Jobs: **tập trung, nói KHÔNG, tích hợp đầu-cuối, chăm từng chi tiết**. Áp dụng cụ thể:

1. **Một lời hứa duy nhất:** *"Thả file STEP vào — nhận về gói sẵn sàng gửi xưởng."* Gói gồm: lỗi DFM tô trên 3D, báo giá, bản vẽ 2D, DXF trải phẳng + vạch chấn, BOM. Một màn hình, một thao tác chính (thả file), một nút ra (**"Xuất gói cho xưởng"** → 1 file ZIP).
2. **Một mũi nhọn trước, không dàn trải:** v1 chỉ làm **vỏ/giá kim loại tấm** (laser + chấn) làm sản phẩm chủ lực, vì đầu ra (DXF, vạch chấn) xưởng dùng được ngay và hình học trải phẳng là xác định (khác với giờ phay CNC vốn mờ). Phay CNC là thứ hai (Sprint 2). **Nói KHÔNG** (ngoài v1): FDM, ép nhựa, text-to-CAD tự do, chế độ nhiều tùy chọn.
3. **Tích hợp đầu-cuối:** SKU chủ lực là **AI CAD Box** (phần cứng + OS + model + phần mềm đã chỉnh sẵn, cắm điện là chạy). BYO-GPU là SKU phụ. Không bắt khách cài Docker, chọn model, chỉnh cờ.
4. **Mặc định thông minh, ít cài đặt:** Admin chỉ có 3 thứ: *bảng giá, logo, tài khoản*. Mọi thứ khác tự cấu hình. Không hiện từ "LLM", "token", "B-Rep" trên giao diện; dùng ngôn ngữ xưởng.
5. **Thông báo là một câu người xưởng hiểu trong 5 giây**, kèm hậu quả và gợi ý: *"Vách dày 0,6 mm — dao Ø6 sẽ rung, đề xuất ≥ 1,0 mm."* Không để lộ log thô.
6. **Demo chính là sản phẩm:** không có "chế độ demo" riêng; kịch bản 15 phút chạy trên đúng bản khách sẽ dùng.
7. **Phép thử cho mọi tính năng:** (a) chủ xưởng hiểu trong 5 giây? (b) bỏ nó đi sản phẩm có tệ hơn không? Nếu không → cắt.
8. **ĐƯA, ĐỪNG HỎI (nguyên tắc Jobs):** không khảo sát, không "anh chị cần gì?". Người xưởng không biết mình cần một trạm AI kiểm DFM + đồ gá cho tới khi thấy nó chạy trên chính chi tiết của họ. Vì vậy: (a) *chúng ta quyết định* họ thực sự cần gì — **bỏ sót giờ báo giá và đồ gá mất ngày, rủi ro lộ file NDA** — rồi làm ra bản có chính kiến; (b) đưa tận tay, chạy bằng **file của chính họ**; (c) học từ **hành vi** (họ mang file nào, bấm xuất gì, quay lại không), **không** từ câu trả lời. Phần mềm không có form phản hồi/khảo sát; tín hiệu đến từ thao tác (§4.9).
9. **Đẹp nhưng trung thực:** tinh tế không có nghĩa phóng đại — vẫn dán nhãn *ước tính* cho mọi con số chưa kiểm chứng (§0 quy ước nhãn).

---

## 0.6. Quyết định mũi nhọn (v1.5): "Thiết kế tấm kim loại **đã được kiểm chứng sản xuất được**"

**Câu hỏi:** mũi nhọn nào đáng đồng tiền nhất, ưu tiên hướng *tương lai* hơn hiện tại/quá khứ.

**Bằng chứng tra cứu được (2026-12-02) và giới hạn:**
- Không tìm được so sánh độc lập quy mô thị trường tấm kim loại vs phay CNC; các ước tính thị trường tấm lệch nhau gấp ~5 lần giữa các hãng (≈\$16–21 tỉ so với ≈\$87 tỉ) do khác phạm vi `[không dùng làm căn cứ]`.
- Không tìm được số liệu số xưởng tấm/tủ điện ở Việt Nam. Chỉ thấy danh bạ nhà cung cấp, nhiều xưởng hướng tới khách FDI `[chưa định lượng]`.
- Nguồn duy nhất về độ khó báo giá là blog của hãng phần mềm (có lợi ích): tấm *dễ tự động hóa hơn* phay vì không công đoạn nào quá ~30% chi phí và thời gian chấn/gá chuẩn hóa; phay khó vì thời gian dồn vào một công đoạn và phụ thuộc gá/dao/dung sai. Đây là **chủ trương của hãng, không phải đo độc lập** `[GIẢ ĐỊNH]`.
- Hệ quả: *"đáng đồng tiền nhất" không thể chứng minh bằng số liệu hiện có.* Đây là **quyết định có điều kiện bị bác bỏ** (xem bên dưới), không phải kết luận đã kiểm chứng.

**Báo giá tấm kim loại tự động là thị trường *hiện tại* và đã có đối thủ cloud** (vd. Paperless Parts). Chỉ bán "báo giá nhanh hơn" là cạnh tranh ở quá khứ/hiện tại. Cái *chưa có và đang tới* là: (1) AI sinh thiết kế (LLM-CAD) ngày càng phổ biến nhưng **không ai đảm bảo bản sinh ra sản xuất được**; (2) khách có NDA/quốc phòng/bán dẫn không thể dùng cloud.

**Quyết định:** một miền, một đường ống, hai đầu vào:
- **Miền (khóa v1, thu hẹp ở §0.9):** **vỏ hộp, tủ điện, vỏ máy, giá đỡ** bằng **kim loại tấm** (laser + chấn); tấm đế đồ gá là mở rộng (§0.7).
- **Lõi giá trị = bộ kiểm chứng sản xuất được** (DFM + trải phẳng + DXF/vạch chấn + BOM) chạy **offline**. Đây là phần xưởng trả tiền *ngay hôm nay* và cũng là **"người chấm" cho thiết kế do AI sinh** trong tương lai.
- **Cửa 1 (doanh thu sớm, Sprint 1–3):** thả STEP của khách → kiểm DFM + gói xưởng. Đồng thời sinh dữ liệu cho `datalake`.
- **Cửa 2 (hướng tương lai, từ Sprint 3, chỉ mở khi cửa 1 đạt cổng):** *mô tả yêu cầu → AI điền tham số vào **họ mẫu tham số đã kiểm chứng*** (hộp/giá/tấm) → bộ kiểm chứng chấm → vòng sửa → gói xưởng. Dùng **mẫu tham số + LLM chỉ điền tham số** thay vì LLM viết mã CAD tự do: chạy được với model nhỏ, offline, tránh mâu thuẫn "cố vấn cloud" (Rủi ro #5) và tránh kết quả Qwen đơn lẻ 0/3 ở bài CAD tự do khó. *Chưa đo*: phải thử trên Qwen thật trước khi hứa.
- **Moat theo thời gian:** mỗi thiết kế được kiểm + phản hồi của xưởng làm kho dữ liệu `datalake` giàu hơn; càng nhiều người dùng, người chấm càng chuẩn và AI sinh càng ít lỗi.
- **Để sau (nói KHÔNG ở v1):** phay CNC nhiều trục, ép nhựa, FDM, băng tải đầy đủ. Phay CNC chỉ làm ở Sprint 2 như *mở rộng của cùng bộ kiểm chứng* nếu pilot cần.

**Điều kiện đảo quyết định — đo bằng HÀNH VI, không hỏi:** mời xưởng *"mang 3 chi tiết khó nhất của anh chị tới chạy thử 15 phút"* và ghi lại: họ **tự chọn mang chi tiết tấm hay chi tiết phay**, xuất gói nào, có mang thêm file/hẹn chạy lại không. Nếu phần lớn file họ tự mang là chi tiết **phay** và họ bỏ qua đầu ra tấm → chuyển mũi nhọn sang phay CNC, giữ nguyên bộ kiểm chứng và `datalake`. Mẫu nhỏ (vài xưởng) nên đây là *tín hiệu định hướng*, không phải bằng chứng thống kê.

**Nguồn:** https://www.paperlessparts.com/blog/automating-sheet-metal-quoting-is-easier-than-machining/ · https://www.bystronic.com/tha/en/quotation-software-manufacturing-reduce-quote-time · https://www.cloudnc.com/blog/why-quoting-is-the-bottleneck-in-manufacturing · https://straitsresearch.com/report/sheet-metal-fabrication-services-market · https://www.gminsights.com/industry-analysis/sheet-metal-fabrication-services-market

---

## 0.6b. QUYẾT ĐỊNH CỦA CHỦ DỰ ÁN (2026-12-02): "BÁN XẺNG + DỮ LIỆU SẠCH" (v2.7)

**Quyết định (do chủ dự án chọn):** đi theo hướng *bán xẻng thay vì đào vàng*: không cạnh tranh làm người thiết kế/báo giá thay xưởng, mà cung cấp **lớp kiểm chứng + dữ liệu sạch** cho những ai đang dùng AI làm việc đó. Hướng này **bổ sung, không thay** §0.6 (xưởng pilot vẫn cần để hiệu chỉnh).

**"Xẻng" gồm hai món (xếp theo độ chắc `[lập luận, chưa đo]`):**
1. **Verifier + exporter** (lõi): STEP/tham số vào → báo cáo DFM giải thích được, DXF hợp lệ, bản vẽ, BOM; gọi được qua **API/MCP/SDK** và chạy offline. Đây là "người đo" của §0.7c.
2. **Dữ liệu sạch + bộ đánh giá (benchmark) tôn tấm:** Gold/Silver/Bronze, nhãn kiểm chứng, data card, phiên bản bất biến (§4.12).
Món phụ trợ: rulebook/hồ sơ xuất DXF theo xưởng (giữ chân), catalog kiểm chứng (hào lũy, làm sau).

**Giới hạn pháp lý của "bán dữ liệu" — phải nhìn thẳng:**
- Theo §4.10 chỉ dữ liệu **tầng A (NIST, BenDFM sau khi đọc giấy phép)** và **tầng E (tự sinh)** mới có thể phân phối. ABC/Fusion là nội bộ; GrabCAD/Misumi cấm. ⇒ *thứ bán được* chủ yếu là **dữ liệu ta tự sinh có đáp án + nhãn kiểm chứng**, không phải kho CAD thu từ Internet.
- Dữ liệu từ xưởng pilot chỉ dùng khi có **thỏa thuận bằng văn bản** (phạm vi, ẩn danh, quyền phân phối); mặc định *không* rời khỏi xưởng.
- Giá trị của "dữ liệu sạch" nằm ở **nhãn đúng và kiểm chứng được** (mutation test, G0–G7), không ở số lượng.

**Rủi ro nói thẳng:**
- Chưa chứng minh có bên nào **mua** verifier hoặc bộ dữ liệu; số bên mua tiềm năng ở Việt Nam chưa đếm được `[CẦN XÁC MINH]`.
- Hãng CAD lớn (Autodesk, Siemens) đang xây AI trong CAD và có thể tự làm lớp kiểm. Lợi thế còn lại của ta: **offline/NDA, quy tắc theo từng xưởng, nhãn kiểm chứng độc lập** `[GIẢ ĐỊNH]`.
- "Bán xẻng" cần uy tín về độ đúng: một lỗi DFM sai công khai làm mất niềm tin cả sản phẩm.

**Kiểm chứng bằng hành vi (không hỏi):**
1. Mở verifier thành MCP/API; tự dùng trong agent của ta trước.
2. Cho vài bên làm AI-CAD/báo giá/đại lý dùng thử **trên file của họ**; ghi số lần gọi, loại file, có quay lại không, lỗi nào họ bỏ qua.
3. Cổng đảo: nếu sau thời gian thử không ai gọi lại ⇒ quay về sản phẩm trọn gói cho xưởng (§0.6, §0.7c) và giữ dữ liệu làm tài sản nội bộ.

**Việc bổ sung cho Giai đoạn 0 (đề xuất, agent triển khai gộp vào bảng §11):**
- *Đọc xong giấy phép BenDFM/Zenodo* và ghi `allowed_use`, `redistribute` vào `sources.yaml` (đã nằm trong T0.x về giấy phép).
- *Bọc verifier thành API/MCP tối thiểu* (một lệnh: STEP → JSON báo cáo + DXF) sau khi spike trải phẳng đạt cổng.
- *Định nghĩa "gói dữ liệu bán được"*: chỉ tầng A/E, kèm data card, giấy phép, hash, ví dụ lỗi cố ý.

---

## 0.6c. BẢN DOANH NGHIỆP: `cadfabric` + 4 THƯ VIỆN — "TRA CỨU TRƯỚC, THIẾT KẾ SAU" (v2.8, chủ dự án chốt 2026-12-02)

**Quyết định:** tạo bản mới cho doanh nghiệp **dựa trên `cadfabric` 0.18.0**, nằm trong thư mục riêng `cadfabric-onprem/`. **Không fork, không sửa** `ai-compute-fabric/tools/cad-fabric`: cài `cadfabric` làm phụ thuộc (ghim phiên bản) và bọc thêm một tầng doanh nghiệp. Tầng này có **4 thư viện dữ liệu** mà AI **phải tra trước** rồi mới thiết kế và vẽ.

**Hiện trạng `cadfabric` (đã đọc mã 2026-12-02) `[ĐÃ ĐO]`:**
- Linh kiện mua ngoài nằm trong `hw.py` **do model tự viết cho từng dự án**, kích thước "danh nghĩa", tự ghi là phải kiểm lại (`examples/mech/spider/hw.py`). Chưa có thư viện dùng chung.
- Đã có: bảng sức bền bu lông ISO 898-1 (`mech/englib_structural.py`), kiểm vòng lỗ/độ ăn ren (`mech/checklib.py`), kiểu lắp `rigid_bolted` (`mech/assembly_audit.py`), `meta["PURCHASED"]` cho BOM (`mech/prompts.py`), MCP `mech/agent_tools.py`, Skills (`skills.py`, **chỉ là lời khuyên dạng chữ**, không phải dữ liệu đã kiểm).
- ⇒ Các thư viện mới phải là **dữ liệu có cấu trúc + công cụ tra cứu trả giá trị đã kiểm**, *không* đưa vào dạng Skill.

### Bốn thư viện (thư mục `libraries/`)
| # | Thư viện | Chứa gì | v1 làm | Để sau / nói KHÔNG |
|---|---|---|---|---|
| L1 | **Linh kiện & chi tiết tiêu chuẩn** (`standard_parts/`) | Bu lông, đai ốc, long đền, chốt (ISO/DIN/JIS), ổ bi, bánh răng, phụ kiện ống; + linh kiện thương mại (§0.8.2) | Vít ISO 4762/7380/10642, đai ốc ISO 4032, long đền ISO 7089, M3–M8; bảng đối chiếu DIN tương đương; linh kiện vỏ tủ (T0.13) | Ổ bi, bánh răng, JIS: sau khi tầng đầu đạt cổng. Phụ kiện đường ống: ngoài mũi nhọn v1. **Khối kiến trúc/nội thất: KHÔNG** (ngoài ngành, Jobs: tập trung) |
| L2 | **Bộ mẫu thiết kế chuẩn — CAD Templates** (`templates/`) | Hệ layer, kiểu nét, khung tên, khổ giấy, kiểu ghi kích thước, dung sai chung, ghi chú vật liệu, hồ sơ xuất DXF theo máy | 1 bộ mặc định theo ISO (khổ ISO 5457, dung sai chung ISO 2768 làm *mặc định*, layer CUT/BEND_UP/BEND_DOWN/DIM/TITLE) + **doanh nghiệp nạp khung tên DXF của mình** | Mẫu DWG gốc của AutoCAD (định dạng đóng) — chỉ nhận DXF |
| L3 | **Kho thiết kế & cụm lắp đã kiểm chứng** (`verified_designs/`) | Họ tham số (mã + lược đồ tham số + **khoảng tham số đã kiểm**), báo cáo kiểm, bản vẽ, **bằng chứng đã sản xuất** | Họ mẫu tôn tấm theo §0.7d (vỏ tủ, giá đỡ, máng cáp) ở trạng thái `verified_sim`; doanh nghiệp nạp sản phẩm cũ của họ | Khuôn mẫu ép (ngoài v1) |
| L4 | **Vật liệu & thông số gia công** (`materials/`) | Khối lượng riêng, E, giới hạn chảy, hệ số giãn nở nhiệt, độ dày tấm thương mại, bán kính uốn tối thiểu, K-factor tiên nghiệm; tốc độ cắt laser/thời gian chấn | ~5 vật liệu tấm (thép CT3/SPCC, mạ kẽm SECC/SGCC, inox 304, nhôm 5052) — *tên mác phải đối chiếu nguồn*; thông số gia công là **tiên nghiệm công khai, nhãn "chưa hiệu chuẩn"** | Thông số cắt gọt phay chi tiết — khi mở lại CNC |

### Quy tắc chung cho cả 4 thư viện
1. **Hai lớp:** `base/` (ta cung cấp, nguồn công khai, đã kiểm) và `company/` (doanh nghiệp tự nạp; **không rời LAN**; ưu tiên hơn `base/` khi trùng mã).
2. **Trạng thái tin cậy mỗi mục:** `draft` → `verified` (xác minh kép + đo lại bằng OCCT/kiểm tính) → với L3 thêm `produced` (có bằng chứng sản xuất: ngày, số lượng, vấn đề gặp). **AI mặc định chỉ dùng `verified`**; dùng `draft` thì gắn cờ đỏ trên bản vẽ/BOM.
3. **Nguồn bắt buộc:** mỗi số có `source` (tài liệu, phiên bản, ngày) và `license_status`. Văn bản tiêu chuẩn ISO/DIN/JIS **có bản quyền**: chỉ lưu *giá trị kích thước* tự nhập + nguồn đối chiếu, không chép văn bản/bảng nguyên trang `[CẦN XÁC MINH pháp lý]`. Thư viện mở GPL (FreeCAD Fasteners GPLv2, BOLTS LGPL/GPL) **không** đưa mã vào bản bán; `bd_warehouse` chỉ dùng sau khi đọc LICENSE.
4. **Kiểm đột biến:** sửa một số trong bất kỳ thư viện nào thì test phải đỏ.
5. **Nạp từ doanh nghiệp có kiểm:** mục mới của doanh nghiệp đi qua cùng cổng; thiếu nguồn/không đo lại được thì ở `draft`.

### Luồng "tra cứu trước, thiết kế sau" (AI là người đọc/chọn; engine là người đo)
1. **Hiểu yêu cầu** (Qwen): trích loại sản phẩm, kích thước chính, vật liệu, số lượng, tiêu chuẩn khách yêu cầu.
2. **Tra L3 trước:** có họ đã kiểm chứng tương tự? → **sao chép + đổi tham số**; nếu tham số nằm ngoài khoảng đã kiểm → cảnh báo và hạ trạng thái về `draft`.
3. **Không có trong L3:** thiết kế mới, nhưng **mọi linh kiện mua ngoài lấy từ L1** (`hw.py` được **sinh tự động** từ thư viện, model không tự gõ kích thước), vật liệu từ L4.
4. **Tra cứu có cấu trúc** (lọc theo tiêu chuẩn/cỡ/vật liệu + từ khóa), trả về **danh sách ngắn ứng viên kèm mã**; LLM chỉ chọn mã. Phù hợp model nhỏ (ngữ cảnh ngắn).
5. **Kiểm:** bộ kiểm DFM + `assembly_audit` + quy tắc lắp của linh kiện L1 (khoảng cách tới mép/đường chấn).
6. **Vẽ:** bản vẽ và DXF áp **mẫu L2** (layer, khung tên điền tự động từ dự án, dung sai chung, ghi chú vật liệu từ L4).
7. **BOM & giá:** khối lượng từ L4, linh kiện từ L1, đơn giá doanh nghiệp tự nhập.
8. **Học lại:** sản phẩm đã sản xuất xong → **người duyệt** mới được nạp vào L3 (`produced`).

**Thước đo "làm tốt" (đo, không hứa):** trên bộ yêu cầu thử, *số kích thước linh kiện do LLM tự gõ = 0*; 100% bản vẽ có khung tên/layer đúng mẫu; tỉ lệ yêu cầu được trả lời bằng họ L3 có sẵn; mọi khối lượng/giá truy được về nguồn L4/đơn giá.

**Gắn với cadfabric:** công cụ MCP mới `lib_search`, `lib_get`, `lib_cutout`, `template_apply` bọc ngoài `mech/agent_tools.py`; hậu xử lý DXF của `mech/exporters.py` bằng `ezdxf` để áp L2; L1 điền `meta["PURCHASED"]` và BOM. Tất cả qua wrapper (quyết định D3), không vá upstream.

---

## 0.7. Mũi nhọn thách thức thứ hai (v1.6): **AI tự thiết kế đồ gá cho đúng chi tiết khách vừa thả vào**

**Vì sao chọn cái này** (so với các ứng viên đã cân nhắc):
| Ứng viên | Gây ấn tượng | Ăn tiền | Khả thi với tài sản hiện có | Kết luận |
|---|---|---|---|---|
| **Tự thiết kế đồ gá (hàn/kiểm/phay) từ STEP chi tiết** | Cao: thả chi tiết → ra cả cụm đồ gá lắp được | Cao: mỗi mã hàng mới cần một bộ; hiện mất ngày–tuần (nỗi đau §1.1 mục 3) `[GIẢ ĐỊNH]` | Trung bình–cao: tái dùng `assembly_audit`, tia tiếp cận (§4.6a), DXF tấm, catalog, `datalake` | **CHỌN** |
| Dựng 3D từ bản vẽ 2D PDF cũ | Rất cao | Cao | Thấp: tái dựng 2D→3D chưa đáng tin; Qwen đọc chú thích chứ không dựng hình khối | Không, quá rủi ro cho v1 |
| Cell robot/băng tải tự động hóa trọn gói | Rất cao | Rất cao (giá trị dự án lớn) | Thấp–trung: cần động học, chọn linh kiện hãng (giấy phép catalog §4.8) | Hướng v2, sau khi có catalog sạch |
| "Báo giá tự học" (sai số giảm theo dữ liệu xưởng) | Trung bình, khó trình diễn | Cao | Cao (đã nằm trong §4.9) | Giữ làm tính năng nền, không phải mũi nhọn |

**Sản phẩm (Cửa 3 — bổ sung cho Cửa 1 & 2 ở §0.6):** thả STEP chi tiết (ưu tiên chi tiết tấm đã hàn/chấn) → chọn mục đích (*đồ gá hàn / đồ gá kiểm / đồ gá phay*) → hệ thống đề xuất **một cụm đồ gá hoàn chỉnh**: tấm đế cắt laser (kèm DXF), chốt định vị 3-2-1, kẹp, khối đỡ, BOM linh kiện mua sẵn từ `catalog/` (chỉ họ đã xác minh giấy phép), bản vẽ, và **báo cáo kiểm chứng**.

**Thiết kế kỹ thuật (hình học xác định là chính, AI chỉ hỗ trợ):**
1. **Chọn chuẩn định vị 3-2-1:** từ B-Rep chọn 3 mặt phẳng trực giao tốt nhất (diện tích lớn, ít tính năng, ổn định), ưu tiên mặt đã gia công/mặt chuẩn; xếp hạng bằng hàm điểm có thể giải thích.
2. **Đặt chốt/khối đỡ/kẹp** từ mẫu tham số (họ có sẵn trong catalog), cách mặt chuẩn đủ xa mép và lỗ.
3. **Kiểm chứng bằng đo hình học (không chỉ tin AI):**
   - chi tiết đặt vào được và **lấy ra được** theo ít nhất một hướng (quét tia/lướt dọc hướng — tái dùng thuật toán tiếp cận §4.6a);
   - không va chạm giữa đồ gá và chi tiết ngoài các điểm tiếp xúc định vị (tái dùng `assembly_audit`);
   - **đường mối hàn/vị trí gia công còn tiếp cận được** (đầu mỏ hàn/dao theo hướng khai báo), đồ gá không che;
   - tấm đế nằm lọt phôi/ bàn laser, DXF hợp lệ.
4. **Vòng sửa:** kiểm chứng trượt → thử phương án kế (đổi mặt chuẩn/vị trí) tối đa N lần; hết phương án → báo rõ lý do, không giả vờ thành công.
5. **Vai trò LLM:** chỉ diễn giải yêu cầu ("hàn mép dài này", "lấy theo hướng +Z"), điền tham số mẫu và viết giải thích dễ hiểu; **không** quyết định hình học.

**Giới hạn phải nói thẳng (không hứa quá):** không mô phỏng biến dạng nhiệt khi hàn, không tính lực kẹp/độ cứng (không FEA), không thay kỹ sư duyệt; v1 chỉ chi tiết tấm/prismatic cỡ vừa và đồ gá tấm phẳng + chốt/kẹp chuẩn. Đồ gá phức tạp nhiều chi tiết, robot hàn, kiểm dung sai CMM nằm ngoài phạm vi.

**Màn trình diễn "gây ấn tượng" (chỉ dùng kết quả chạy thật):** thả một chi tiết hộp tấm → trong vài chục giây hiện đồ gá hàn: tấm đế, 3 điểm chặn, 2 chốt, 2 kẹp; bật *"Lấy chi tiết ra"* thấy đường trượt không va; bật *"Tiếp cận mối hàn"* thấy đường tia đi qua; bấm **Xuất gói đồ gá** (DXF + BOM + bản vẽ). Thời gian thực đo ở pilot `[không hứa số]`.

**Tiêu chí nghiệm thu và cổng dừng:**
- Trên bộ chi tiết có đáp án (do kỹ sư xưởng thiết kế đồ gá tham chiếu cho cùng bộ chi tiết), đo: *tỉ lệ đề xuất qua kiểm chứng hình học*, *tỉ lệ kỹ sư chấp nhận không sửa / sửa nhẹ / làm lại* `[mục tiêu chốt ở Sprint 3; chưa có số đo]`.
- **Spike 2 tuần (đầu Sprint 3, sau khi cửa 1 đạt cổng):** 5 chi tiết thật của pilot; nếu không đạt mức *kỹ sư chấp nhận ≥ một nửa số chi tiết* `[ngưỡng đề xuất, chốt cùng pilot]` thì đóng băng, giữ phần kiểm chứng (khả năng lấy ra/tiếp cận) như một tính năng DFM riêng — vẫn có giá trị.
- Mọi đề xuất kỹ sư sửa/từ chối được ghi vào `datalake` (`FixtureFeedback`) làm nhãn chất lượng cao theo §4.12.

**Mô hình tiền (giả thuyết, chưa kiểm chứng):** bán dạng **Fixture Pack** cộng thêm gói Appliance, hoặc tính theo số đồ gá xuất ra; giá trị cảm nhận là giờ kỹ sư tiết kiệm trên mỗi mã hàng mới. Không xác nhận bằng câu hỏi: đưa đồ gá chạy trên chi tiết của xưởng và quan sát họ có **dùng/xuất/sửa** không; giá trị tính từ thời gian thao tác thật đo được, không từ lời khai.

**Rủi ro:** (1) đồ gá "đúng hình học" nhưng sai thực tế gia công (biến dạng, độ lặp) → luôn kỹ sư duyệt, không tuyên bố an toàn; (2) catalog chốt/kẹp vướng giấy phép hãng → dùng họ mẫu tự sinh theo kích thước chuẩn; (3) khối lượng công việc lớn → chỉ mở sau cổng cửa 1 và theo spike.

---

## 0.7b. PHẢN BIỆN (2026-12-02): "trải phẳng" KHÔNG còn là điểm khác biệt — định vị lại

**Phản biện của chủ dự án:** nếu đơn giản thì xưởng đã có công cụ tự động sẵn. **Đúng.** Tra cứu xác nhận: có sẵn nhiều công cụ nạp STEP và trải phẳng/nhận diện uốn tự động — bộ phần mềm tấm kim loại của Hexagon (Radan) có trải phẳng tự động kèm kiểm ràng buộc sản xuất và báo giá ([Hexagon](https://hexagon.com/products/product-groups/hexagon-sheet-metal-fabrication-suite)), goCAD quảng cáo tự nhận diện đường bao, vạch uốn, lỗ từ STEP ([goCAD](https://gocad.de/en/sheet-metal-quoting-software)), Bendline xuất DXF cắt được kèm lớp CUT/BEND từ STEP, và các add-in SolidWorks. *(Tất cả là trang của nhà cung cấp, tự khai; TruTops, SigmaNEST, BySoft, Paperless Parts chưa kiểm chứng riêng.)* Vì vậy câu "tính năng đáng tiền nhất = trải phẳng" **bị rút lại**: trải phẳng đơn thuần chỉ là điều kiện cần.

**Cái còn lại có thể khác biệt (đều là giả thuyết, chưa đo):**
1. **Chịu được file STEP xấu của khách.** Diễn đàn người dùng (Inventor, SolidWorks, Onshape, Fusion) ghi nhiều ca STEP không trải được: báo chồng chéo ở hình phẳng, không nhận diện được uốn, thân thể gồm nhiều body, mặt thừa/khuyết tật nhỏ gần đường uốn ([ví dụ SolidWorks](https://forum.solidworks.com/thread/221858)). *(Giai thoại, không phải khảo sát.)* Giá trị nếu đúng: **không chỉ trải được, mà khi không trải được thì nói rõ vì sao và sửa/đề xuất gì** — hiện công cụ thường chỉ báo lỗi.
2. **Chạy hoàn toàn nội bộ (air-gapped)**: tìm được nhiều nền tảng báo giá cloud tuyên bố tuân thủ ITAR/CMMC (Paperless Parts, Xometry, AMFG…), nhưng **không tìm thấy** sản phẩm báo giá tấm kim loại chạy hoàn toàn offline được xác minh — *một lần tìm kiếm, chưa đủ để kết luận là không tồn tại.*
3. **Gói trọn một chạm**: DFM + trải phẳng + linh kiện tự khoét + bản vẽ + BOM chi phí + kiểm hợp lệ — thay vì ghép 3–4 công cụ.
4. **Hiệu chuẩn bằng dữ liệu của chính xưởng** (§4.9): thứ công cụ đóng gói khó làm cho từng xưởng.
5. **Thị trường địa phương** (giá, tiếng Việt, hỗ trợ tại chỗ, không cần bộ CAM đắt) `[giả định chưa kiểm chứng: xưởng nhỏ có thể chưa có bộ CAM đầy đủ]`.

**Hệ quả cho khách mục tiêu (cập nhật §0.9):** xưởng đã có bộ CAM đầy đủ và quy trình thông suốt **không phải ICP**. ICP = xưởng **chưa có** hoặc **có nhưng thất bại với file của khách**. Lời mời đổi thành: *"Mang 3 file STEP mà phần mềm hiện tại của anh chị trải không ra hoặc ra sai."* — vừa tìm đúng nỗi đau, vừa chứng minh khác biệt bằng hành vi.

**Hệ quả cho ưu tiên kỹ thuật:** tính năng ưu tiên số 1 là **"nhận diện tấm kim loại từ khối đặc và trải phẳng *đáng tin trên STEP xấu*, kèm giải thích khi thất bại"**, không phải trải phẳng sạch. Bộ thử Gold phải **cố ý gồm STEP xấu** (nhiều body, mặt thừa, khuyết tật gần uốn, đơn vị sai) — thêm vào T0.8/T0.10 và §4.12 (G5). Nếu sau spike mà tỉ lệ thành công trên STEP xấu **không vượt** được công cụ phổ biến (so sánh trực tiếp trên cùng file) thì lợi thế này không tồn tại và phải đổi định vị (xem điều kiện đảo §0.6).

---

## 0.7c. LỢI THẾ THẬT CỦA AI & QUY TRÌNH MŨI NHỌN: "Email RFQ → báo giá nháp" (v2.2)

### Nguyên tắc phân vai (quan trọng nhất)
- **Hình học, trải phẳng, tính giá = máy tất định** (OpenCASCADE + quy tắc). Ở đây AI chỉ làm sai, không làm tốt hơn.
- **AI (LLM/VLM chạy cục bộ) = người ĐỌC và người NÓI:** hiểu đầu vào lộn xộn của con người và viết đầu ra cho con người. Đây là việc công cụ tất định không làm được.

### Lợi thế thật của AI trong xưởng tấm kim loại (xếp theo độ tin cậy `[giả định, chưa đo]`)
1. **Đọc RFQ không có cấu trúc:** email, PDF/ảnh bản vẽ, Excel BOM, ghi chú; trộn tiếng Việt/Anh/Nhật/Hàn → trích `vật liệu, độ dày, số lượng, hoàn thiện, dung sai, ren, tiêu chuẩn, hạn giao`. Hiện kỹ sư đọc rồi gõ lại tay.
2. **Đối chiếu chéo tài liệu:** bản vẽ ghi 1,5 mm SECC nhưng STEP đo ra 2,0 mm → cờ cảnh báo. Máy hình học biết số đo; AI biết điều khách *viết*; hai thứ lệch nhau mới là lỗi thật.
3. **Viết thư trả lời cho khách:** báo giá nháp + câu hỏi làm rõ + giải thích DFM bằng ngôn ngữ của khách, bớt vòng email qua lại.
4. **Học từ chỉnh sửa của chính xưởng** (cách xưởng đặt câu, mặc định vật liệu, hệ số) — qua phản hồi hành vi (§4.9), không hỏi.
Không dùng AI để: đo, trải phẳng, tính giá, quyết định hình học, hay thay kỹ sư duyệt.

### Quy trình cụ thể cần tự động hóa (một quy trình, một xưởng)
**"RFQ → báo giá nháp"** của xưởng tấm kim loại / tủ điện (ICP-A, §0.9):
```
Hộp thư RFQ (email + STEP/PDF/Excel)
  → [AI] đọc & trích yêu cầu (có độ tin cậy + trích đoạn nguồn)
  → [Máy] đo STEP: trải phẳng, DFM, DXF, lỗ/uốn/linh kiện (§0.8)
  → [AI+Máy] đối chiếu bản vẽ ↔ STEP, cờ lệch
  → [Máy] tính giá có nguồn từng dòng (BOM chi phí)
  → [AI] soạn thư báo giá/câu hỏi bằng ngôn ngữ khách
  → [NGƯỜI] duyệt 1 chạm (sửa được) → gửi
```
- **Người luôn duyệt** trước khi gửi khách (v1). Mọi trường AI trích ra là *gợi ý màu vàng* chờ xác nhận (rủi ro #2).
- **Đo hiệu quả bằng nhật ký hành vi, không hỏi:** thời gian từ lúc RFQ vào đến lúc nháp được duyệt/gửi; tỉ lệ trường AI bị sửa; tỉ lệ nháp được gửi gần như nguyên; sai số báo giá về sau (`JobActual`). Mốc so sánh = chính dữ liệu của xưởng trước khi dùng.
- **Chạy 100% nội bộ:** RFQ chứa file NDA; model chạy cục bộ (Qwen qua `site-gateway`), không gửi cloud. Đây là điều kiện để đưa AI vào được hộp thư của khách nhạy cảm.

### Câu chuyện bán (chỉ nói khi đã đo được)
*"Hộp thư RFQ của anh chị tự biến thành báo giá nháp, kèm DXF và lỗi cần hỏi lại khách — file không rời mạng nội bộ."* Không hứa số phút/phần trăm cho tới khi đo ở xưởng thật.

### Thực tế & rủi ro cần nói thẳng
- **Không độc quyền:** các nền tảng báo giá cloud đã dùng AI đọc RFQ; khác biệt chỉ có thể là *offline*, *đọc tiếng Việt/đa ngữ*, *gắn với hình học và catalog*, *học theo xưởng* — **chưa kiểm chứng**.
- **Độ chính xác đọc bản vẽ tiếng Việt/scan chưa đo** (kế hoạch trước chỉ ghi `pypdf` không OCR; cần VLM; Qwen đơn lẻ từng thất bại ở bài CAD khó — đọc tài liệu là bài khác, phải đo riêng).
- **Phải có bộ chuẩn:** bản vẽ/RFQ có đáp án (tự sinh bản vẽ có giá trị đã biết rồi làm xuống cấp có kiểm soát — §4.12; ca thật từ pilot) để đo độ chính xác theo từng trường.
- **Hệ quả lịch:** RFQ Copilot **được đưa lên khỏi danh sách hoãn** (§0.8.6): vẫn sau lõi tấm của S1, mở ở S2 như "cửa vào AI" bản tối giản (email+PDF/Excel → trường + thư nháp), không làm portal/license trước nó.

---

## 0.7d. AI TỰ ĐỘNG HÓA THIẾT KẾ CAD — điểm mạnh đáng tiền & giới hạn (v2.3)

### Bằng chứng nội bộ phải nhìn thẳng (từ pilot `cadfabric` mech, đã đo trước đây)
- Bài CAD cơ khí chính xác + phức tạp: mô hình đắt (Opus) đạt 47/47 yêu cầu; **Qwen cục bộ chạy đơn lẻ 0/3 bài khó**; cho Qwen làm phần việc rồi mô hình đắt chỉ sửa **không tiết kiệm được chi phí**, Haiku làm một mình rẻ nhất (3/3).
- ⇒ **"AI tự vẽ CAD tự do offline bằng Qwen" không phải điểm bán** và không được hứa. Đây là kết luận đã có số đo, không phải ý kiến.

### Vậy điểm mạnh đáng tiền của AI thiết kế CAD nằm ở đâu (hướng khả thi, chưa đo đầy đủ)
AI **không thiết kế từ con số 0**; AI **cấu hình thiết kế lặp lại** và để máy tất định kiểm chứng:
1. **Thiết kế theo biến thể (configure-to-order):** xưởng/OEM làm đi làm lại cùng họ chi tiết (hộp, tủ, giá đỡ, tấm đế) chỉ khác kích thước/linh kiện. AI đọc yêu cầu (lời, bảng thiết bị, kích thước bo mạch) → **chọn họ mẫu tham số đã kiểm chứng + điền tham số** → máy dựng + kiểm. Tiền nằm ở **giờ kỹ sư mỗi biến thể** và **tốc độ có bản thiết kế để báo giá**. *(Phép đo: giờ thật trước/sau ở xưởng, không hứa trước.)*
2. **Thiết kế đã "sản xuất được trên chính máy của xưởng":** ràng buộc từ `rulebook` + dao/khuôn chấn của xưởng (§0.8.3) **áp lúc thiết kế**, không để lỗi mới bị bắt sau. Công cụ CAD phổ thông không biết máy của xưởng này; đây là chỗ AI+rulebook cục bộ có thể khác biệt.
3. **Tự bố trí linh kiện từ catalog:** PCB/đầu nối/PEM/gioăng → tự đặt, tự khoét cửa sổ, tự kiểm khoảng cách tới mép/uốn (§0.8.2) — công việc nhàm, nhiều lỗi nếu làm tay.
4. **Vòng tự sửa có người chấm:** thiết kế → bộ kiểm Shop-Ready (§0.8.1) → nếu đỏ, AI đề xuất đổi tham số → chạy lại tối đa N lần → báo rõ nếu không đạt. Bộ chấm tất định là thứ biến AI "đoán" thành kết quả đáng tin.
5. **Lan truyền thay đổi:** khách đổi kích thước → sinh lại DXF/bản vẽ/BOM/giá cùng lúc, không vẽ lại.

### Giới hạn phải nói thẳng
- Chỉ **họ chi tiết đã có mẫu** (v1: vỏ/hộp tấm, giá chữ L/U/Z, tấm đế đồ gá). Ngoài họ → "chưa hỗ trợ", **không** để Qwen tự do viết mã CAD rồi hứa đúng.
- Thiết kế mới hoàn toàn, cơ cấu chuyển động phức tạp, tính bền/FEA: ngoài phạm vi; giữ vai trò kỹ sư.
- Mỗi họ mẫu tốn công xây và kiểm chứng (đây là "vốn" của sản phẩm) → mỗi họ phải có thước đo giá trị trước khi đầu tư.

### Cách chứng minh (trước khi bán chữ "AI thiết kế")
- Bộ thử: ≥10 họ × nhiều đặc tả bằng lời (tiếng Việt/Anh), có đáp án kiểm tra được bằng bộ kiểm.
- Thước đo: **tỉ lệ thiết kế qua cổng Shop-Ready không cần người sửa**, đo riêng với (a) Qwen cục bộ điền tham số vào mẫu, (b) đối chứng: Qwen viết mã tự do (kỳ vọng thấp theo pilot trước). Chỉ công bố số đã đo.
- Kiểm bằng hành vi ở xưởng: họ dùng/sửa/bỏ bản thiết kế AI nháp ra sao (§4.9), không khảo sát.
- **Điều kiện dừng:** nếu Qwen điền tham số mẫu vẫn không đủ tin cậy, quay về "người chọn mẫu, máy kiểm" — vẫn là sản phẩm có giá trị, chỉ bớt chữ AI.

### Liên hệ với các mũi nhọn khác
Đây chính là **Cửa 2** (§0.6) được định nghĩa rõ lại; đồ gá (§0.7) là một họ mẫu; RFQ→báo giá (§0.7c) là cửa vào cấp yêu cầu cho nó. Bộ chấm tất định (§0.8) là lõi dùng chung cho cả ba.

---

## 0.7e. BÀI TOÁN LÀM NÊN "KHÁC HẠNG" — Shop Twin: "chấn được thật không, tốn bao nhiêu, trên máy CỦA TÔI?" (v2.4)

**Quyết định vai trò LLM:** Qwen/model yếu chỉ là **chất keo rẻ** (đọc RFQ, điền tham số mẫu, soạn thư) — mọi đầu ra của nó đều có người duyệt hoặc bộ chấm tất định kiểm lại, nên model yếu chấp nhận được và thay được. **Giá trị và rào cản nằm ở engine hình học + dữ liệu**, không ở LLM.

### Bài toán chọn để thắng: *Khả thi chấn thật trên máy và dụng cụ thật của xưởng*
Vấn đề đau thật của xưởng tấm: một chi tiết trải phẳng đúng vẫn **không chấn được** vì chạm punch/die/gá sau hoặc vì thứ tự uốn sai — chỉ phát hiện khi đã cắt và đứng bên máy chấn. Kiến thức này nay nằm trong đầu thợ chấn giỏi.
- **Mức 1:** nhận diện + trải phẳng (cần nhưng không khác biệt, §0.7b).
- **Mức 2 (lõi):** với **bộ dụng cụ thật của xưởng** (profile punch/die, chiều rộng V, chiều dài tối đa, tải trọng), kiểm *chấn được hay không*: va chạm chi tiết–dụng cụ trong lúc quay, cánh quá ngắn so với V, hộp kín không rút ra được.
- **Mức 3:** **tìm thứ tự chấn khả thi** + hướng lật chi tiết + số lần gá/lật → cho **thời gian chấn có cơ sở** (đưa vào báo giá).
- **Mức 4 (rào cản dữ liệu):** **hiệu chỉnh theo kết quả thật của xưởng** (`BendActual`, phế phẩm, thứ tự thợ thực chọn): bù uốn/góc dội, thứ tự ưa dùng, dụng cụ hay dùng — thứ phần mềm đóng gói không học được riêng cho từng xưởng.

### Vì sao đây là bài toán "khác hạng" (lập luận, chưa chứng minh)
1. **Có đáp án để đo:** BenDFM ghi nhãn khả thi bằng mô phỏng chấn kể cả va chạm punch–part, gồm hình gấp + trải ([arXiv 2603.13102](https://arxiv.org/abs/2603.13102)); đúng loại kiểm chứng khách quan mà phần "AI nói chuyện" không có. *(Giấy phép chưa đọc; nhãn là mô phỏng, không phải xưởng thật.)*
2. **Tất định, không cần LLM mạnh:** hình học + tìm kiếm + dữ liệu. Đúng thế mạnh OpenCASCADE.
3. **Hậu quả tiền thật:** phế phẩm và làm lại; thợ chấn giỏi hiếm.
4. **Liên thông cả chuỗi:** kết quả chấn đi vào báo giá (thời gian chấn), vào thiết kế (tự tránh cấu hình không chấn được — §0.7d), vào đồ gá.
5. **Khó chép:** cần thư viện dụng cụ + dữ liệu chấn thực + hiệu chỉnh theo xưởng.

### Thực tế phải nói thẳng
- **Đã có mô phỏng chấn trong các bộ CAM lớn** (bài Fabricator về lợi ích mô phỏng chấn: [The Fabricator](https://thefabricator.com/thefabricator/article/cadcamsoftware/the-virtues-of-bend-simulation-for-press-brakes-and-helping-a-shops-downstream)). Khác biệt của ta **chưa được chứng minh**: phải so trực tiếp trên *cùng file* (nhất là STEP xấu) với công cụ xưởng đang có; nếu không hơn thì định vị phải đổi.
- **Dụng cụ chấn là dữ liệu nhà sản xuất/xưởng** (profile punch/die): chưa có nguồn công khai chuẩn đã xác minh `[CẦN TÌM]`; phương án: xưởng cung cấp profile (bản vẽ/đo) hoặc dùng bộ tham số chuẩn công khai, ghi rõ giới hạn.
- **Ước lượng độ khó:** va chạm quét bằng OCCT làm được; tìm thứ tự chấn là bài toán tìm kiếm tổ hợp (cần cắt tỉa/giới hạn số uốn, ví dụ ≤ 10); độ chính xác mức xưởng thật `[chưa biết]`.

### Spike kiểm chứng (2 tuần, sau spike trải phẳng)
- **Dữ liệu:** tập con BenDFM (nhãn khả thi) sau khi qua cổng chất lượng §4.12.
- **Làm:** kiểm khả thi chấn mức 2 với bộ dụng cụ tham chiếu; đo precision/recall theo từng loại lỗi (va chạm punch–part, cánh ngắn, tự giao sau trải); đặt **ngưỡng trước khi chạy**.
- **Đối chứng:** ít nhất 1 công cụ sẵn có của một xưởng pilot trên cùng ≥10 file.
- **Cổng:** không vượt công cụ sẵn có / không đạt ngưỡng → hạ xuống "kiểm khả thi cơ bản" (tính năng DFM) và đổi trục khác biệt sang STEP xấu + offline + gói trọn.

### Khớp với kế hoạch
Mức 2–3 thuộc trụ cột B (§0.8.3, thêm quy tắc va chạm dụng cụ vào `rulebook` + mô-đun `bend_sim.py`); thời gian chấn nuôi trụ cột C (§0.8.4 BOM chi phí); mức 4 dùng `datalake` (§4.9). LLM chỉ ở rìa (§0.7c, §0.7d).

---

## 0.7f. TRẢI NGHIỆM "CHỈ CẦN PROMPT": mô tả → sản phẩm ứng ý, sản xuất được (v2.5)

**Chủ dự án chọn hướng:** khách chỉ viết một mô tả; nhận lại sản phẩm đúng ý, đã kiểm chứng sản xuất được, có giá và gói gửi xưởng.

### Định vị so với những gì đã có (tra cứu 2026-12-02; tất cả là trang nhà cung cấp/bài viết, tự khai)
- **Cấu hình trực tuyến theo mẫu + báo giá tức thì + đặt hàng đã tồn tại:** [Protocase Designer](https://www.protocase.com/design/protocase-designer.php) (mẫu vỏ/tấm/giá, thư viện khoét lỗ, kiểm tra sản xuất được, giá tức thì, sản xuất 2–3 ngày theo hãng); DigiKey/Precision Engineering có cấu hình tương tự. → *mô hình "mẫu tham số + kiểm tra + giá" là đúng và đã được thị trường chấp nhận*, nhưng giao diện là **chọn mẫu và chỉnh số**, không phải prompt.
- **Text-to-CAD đã có nhiều sản phẩm** (Zoo, AdamCAD, CADScribe, SelfCAD, Flux cho vỏ quanh PCB…) nhưng các bài đánh giá ghi giới hạn ở linh kiện công nghiệp/lắp ráp nhiều chi tiết; thiếu **ý định (intent)** hơn là thiếu hình học; "sản xuất được" **phụ thuộc quy trình** ([bài thử 7 công cụ](https://www.wevolver.com/article/we-tested-7-text-to-cad-tools-are-they-actually-useful-for-engineers), [Fabbaloo](https://www.fabbaloo.com/news/prompt2cad-expands-ai-cad-capabilities-with-improved-step-model-generation)). Không tìm thấy sản phẩm rõ ràng làm *prompt → vỏ tấm sản xuất được trên máy của một xưởng cụ thể, chạy nội bộ* `[một lần tìm, chưa kết luận]`.
- ⇒ **Khoảng trống:** *prompt* (đầu vào) + *kiểm chứng sản xuất theo máy/giá/dụng cụ của chính xưởng* (§0.7e) + *chạy nội bộ*.

### Làm sao đảm bảo "ứng ý" mà KHÔNG hỏi khách (nguyên tắc Jobs)
Hỏi dồn thì khách bỏ đi; đoán mò thì sai ý. Giải pháp: **hiện ra, đừng hỏi**.
1. Khách viết một câu ("hộp nhôm cho bo mạch này, có cổng USB-C, gắn tường, ngoài trời"). Hệ thống **dùng mặc định thông minh** và trong vài giây hiện **3D + giá + thời gian giao** của phương án tốt nhất, kèm 2 biến thể khác biệt rõ (vd. nhỏ gọn / dễ lắp / rẻ nhất).
2. Khách **chỉnh bằng lời tiếp** ("rộng thêm 20 mm", "thêm gioăng chống nước", "đổi sang inox"); mỗi lần chỉnh máy dựng lại và kiểm lại, giá đổi theo thời gian thực.
3. Chỉ khi thật sự mơ hồ *và không thể suy ra từ ảnh xem trước* mới hỏi — tối đa một câu, có sẵn lựa chọn mặc định.
4. Thứ không làm được thì nói thẳng "chưa hỗ trợ" thay vì đưa sản phẩm sai.
5. Cổng **Shop-Ready (§0.8.1) xanh** mới cho phép bấm "Đặt/Gửi xưởng". Đỏ → hệ thống tự sửa hoặc giải thích bằng một câu.
Đo "ứng ý" bằng **hành vi**: tỉ lệ chốt ở lượt đầu, số lượt chỉnh trung bình, tỉ lệ đặt hàng, tỉ lệ kỹ sư xưởng phải sửa nháp (§4.9). Không hứa số trước khi đo.

### Phạm vi để lời hứa "chỉ cần prompt" là đúng
- Chỉ **họ sản phẩm đã có mẫu và đã kiểm chứng** (§0.7d): vỏ/hộp tấm, giá chữ L/U/Z, tấm đế đồ gá. "Menu" ẩn trong hệ thống; ngoài menu → trả lời trung thực.
- LLM (Qwen/yếu) chỉ **diễn giải prompt → họ mẫu + tham số** và soạn lời giải thích; độ chính xác kiểm bằng bộ chấm tất định, không nhờ cậy vào LLM.

### Quyết định kiến trúc cần chốt (xung đột với "Zero-Leak")
Khách *của xưởng* tự gõ prompt đòi cổng web hướng ra ngoài, mâu thuẫn với mạng nội bộ khép kín.
- **v1 (đề xuất):** *nhân viên xưởng* gõ prompt cùng khách ngồi cạnh / qua điện thoại; khách xem màn hình, chỉnh bằng lời nhân viên. Giữ nguyên mạng nội bộ.
- **v2 (sau khi v1 chứng minh):** cổng khách hàng tách riêng (vùng DMZ), chỉ nhận prompt/ảnh xem trước, **không bao giờ** lộ bảng giá nội bộ hay file xưởng; cần đánh giá an ninh riêng.

### Rủi ro
Prompt mơ hồ → sản phẩm không ứng ý (giảm bằng hiện-ra-đừng-hỏi + chỉnh lặp); kỳ vọng "vẽ gì cũng được" (giảm bằng thông điệp rõ về phạm vi); độ tin cậy của Qwen yếu (giảm bằng bộ chấm + người duyệt); đối thủ mẫu-cấu-hình đã quen (Protocase) — khác biệt phải chứng minh bằng hành vi thật.

---

## 0.7g. ĐỐI THỦ CHUẨN ĐỂ VƯỢT: Protocase Designer (v2.6)

**Quyết định:** chọn **một** đối thủ làm thước đo — **Protocase Designer** — và vượt bằng *prompt + kiểm chứng theo máy của xưởng + chạy nội bộ*. Đối thủ "thật" ở thị trường mục tiêu vẫn là **hiện trạng** (Excel + CAD đang có + làm tay); Protocase là *chuẩn mực để so sánh sản phẩm*, không phải đối thủ trực tiếp tại Việt Nam `[giả định — chưa kiểm chứng họ có bán ở thị trường này]`.

### Vì sao chọn Protocase (lập luận)
- Là hình mẫu đã được thị trường chấp nhận cho đúng chuỗi ta muốn: thiết kế vỏ tấm tùy chỉnh → kiểm tra sản xuất được → giá tức thì → đặt hàng; có thư viện khoét lỗ/linh kiện, nhận STEP, xuất bản vẽ ở bản doanh nghiệp (theo trang của hãng: [Designer](https://www.protocase.com/design/protocase-designer.php), [báo giá](https://www.protocase.com/price/protocase-designer.php)).
- Giao diện là **công cụ CAD cần học + chọn mẫu + chỉnh số** → điểm yếu mà *prompt* có thể vượt rõ nhất.
- Vượt được một đối thủ có sản phẩm thật dễ chứng minh hơn vượt "text-to-CAD" chung chung (thiếu sản xuất).
- Không chọn Paperless Parts làm chuẩn chính: họ mạnh ở báo giá cho xưởng (RFQ, báo giá) — đối thủ phần mềm gần với §0.7c, nhưng không phải chuỗi thiết kế-prompt; dùng làm chuẩn phụ cho báo giá.

### Ta vượt họ ở đâu (và KHÔNG vượt ở đâu — nói thẳng)
| Trục | Protocase Designer | Ta (mục tiêu) | Vượt? |
|---|---|---|---|
| Đầu vào | Học CAD, chọn mẫu, chỉnh số | **Một câu mô tả**, chỉnh bằng lời | Mục tiêu vượt |
| Ngôn ngữ | tiếng Anh | tiếng Việt (và Anh/Nhật) | Mục tiêu vượt `[giả định thị trường]` |
| Kiểm tra sản xuất | theo **dây chuyền Protocase** | theo **máy, dụng cụ, giá của chính xưởng khách** (§0.7e, §0.8.3) | Khác biệt cốt lõi |
| Nơi chạy | web của hãng (file lên họ) | **trong mạng xưởng, file không rời đi** | Mục tiêu vượt |
| File STEP xấu | không rõ | cố ý chịu được + giải thích khi thất bại (§0.7b) | Phải chứng minh |
| Đầu ra | đơn hàng của hãng | DXF + bản vẽ + BOM chi phí **của xưởng** | Khác mô hình |
| Thư viện linh kiện | **rộng, trưởng thành** | ~30 mã (§0.8.2) | **Ta thua** |
| Sản xuất & giao hàng | **họ sản xuất 2–3 ngày (theo hãng)** | xưởng của khách tự sản xuất | Không so |
| Thương hiệu, độ tin cậy lâu năm | có | chưa có | **Ta thua** |
⇒ Khẩu hiệu đúng: **"Biến mọi xưởng tấm kim loại thành một Protocase có prompt — chạy trong nhà xưởng."** Không tuyên bố hơn họ ở thư viện hay quy mô.

### Giao thức so sánh đối đầu (đo, không tranh luận)
1. Bộ **≥ 10 đặc tả vỏ/giá** đa dạng (ví dụ hộp có PCB + USB-C; giá chữ U có PEM; hộp ngoài trời có gioăng), viết bằng lời + file mẫu.
2. Mỗi đặc tả làm **tay bằng Protocase Designer** (dùng bản miễn phí theo trang hãng; **không** gửi dữ liệu thật, không đặt hàng, không vi phạm điều khoản — đọc điều khoản trước) và **bằng hệ thống của ta**.
3. Đo: *thời gian từ mô tả đến bản xem trước có giá*, *số thao tác/lượt chỉnh*, *số lỗi sản xuất bị bắt vs bị lọt* (đối chiếu kỹ sư xưởng), *độ ứng ý* (bản đầu có dùng được không, kỹ sư xưởng chấm mù).
4. **Ngưỡng thắng đặt trước khi chạy** `[chốt cùng pilot]`; công bố cả những trục thua. Chỉ dùng kết quả đã đo trong tài liệu bán hàng.
5. Lặp lại khi hai bên đổi phiên bản.

### Rủi ro
Sản phẩm của họ có thể tốt hơn tôi đang đánh giá (chỉ đọc trang hãng, chưa dùng thật); điều khoản của họ có thể hạn chế dùng để so sánh/đối chiếu; thị trường Việt Nam có thể không so ta với họ mà so với "người quen làm Excel"; vượt về prompt không đủ nếu xưởng không có khách cần *thiết kế mới* (chỉ nhận file có sẵn) — khi đó §0.7b/§0.7c (STEP xấu, RFQ) mới là giá trị chính.

---

## 0.8. TRỤ CỘT SỐ 1 — "Từ thiết kế thành sản phẩm thật" (ba thứ phải làm xuất sắc)

**Quyết định (v2.1):** toàn bộ nguồn lực dồn vào ba trụ cột dưới đây và **một định nghĩa duy nhất cho "xong"**. Mọi thứ khác (portal đa người dùng, license, bộ cài Appliance, RFQ Copilot, video showcase) **lùi lại cho tới khi ba trụ cột đạt cổng chất lượng**. Lý do: đây là thứ xưởng thực sự nhận về và trả tiền cho; phần còn lại chỉ là vỏ.

### 0.8.1. Định nghĩa "Sản phẩm thật" (Shop-Ready) — một cổng xanh/đỏ duy nhất trên giao diện
Một thiết kế chỉ được hiện **XANH "Sẵn sàng gửi xưởng"** khi **tất cả** đúng:
1. Không còn lỗi `hard` (không trải phẳng được, tự giao, không tiếp cận được…); mọi cảnh báo `rule` đã được sửa hoặc **miễn có lý do** (ghi vào audit).
2. Mọi linh kiện mua sẵn lấy từ `catalog/` với mã hàng, đã tự khoét đúng cửa sổ/lỗ và qua kiểm quy tắc lắp (khoảng cách tới mép/uốn, độ dày tối thiểu, vật liệu cho phép).
3. DXF trải phẳng qua bộ **kiểm tra hợp lệ** (đường bao kín, không trùng/giao, chu vi & diện tích khớp phép trải, lớp đúng hồ sơ xuất của xưởng đích).
4. Bản vẽ 2D sinh tự động với **độ phủ kích thước = 100% đặc trưng** và không chồng chéo.
5. BOM có giá cho **mọi** dòng, mỗi con số ghi nguồn (`catalog` / `shop_rates` / `giả định`) và có độ tin cậy.
6. Gói xuất **tái lập được**: cùng đầu vào + cùng phiên bản bộ quy tắc/giá → tệp đầu ra **giống từng byte** (kiểm thử xác định).
Thiếu một mục → ĐỎ kèm *đúng một câu* nói việc cần làm. Không có trạng thái "gần xong".

### 0.8.2. Trụ cột A — Thư viện linh kiện thương mại thật (`catalog/`): *đúng 100% hoặc không vào*
- **Sâu hơn rộng:** bắt đầu ~30 mã/3 họ theo nhu cầu thật; tăng dần. Ứng viên họ vỏ hộp: đai ốc/trụ ép tự khóa (PEM CLS/CLSS, SP cho inox), trụ đỡ, đầu nối panel (USB-C, RJ45, D-sub, M12 — cửa sổ khoét), gioăng (tiết diện tròn/D/băng xốp/silicone). Họ đồ gá/băng tải: nhôm định hình, ray trượt tuyến tính, xi lanh khí, chốt định vị, kẹp chuẩn. *(Danh sách họ cụ thể phải đối chiếu với catalog chính hãng; kết quả tra cứu hiện chỉ là dẫn hướng.)*
- **Mỗi mục bắt buộc có:** `mfr`, `part_no`, **nguồn chính thức** (URL tài liệu hãng, phiên bản, ngày tải — *không dùng bản sao không chính thức*; kết quả tra cứu thấy nhiều bản Scribd, chỉ coi là gợi ý), bảng kích thước + dung sai, **quy tắc lắp đặt** (PEM: kích thước lỗ, khoảng cách tâm-lỗ tới mép tối thiểu, độ dày tấm tối thiểu, khoảng cách tới đường uốn, vật liệu tấm cho phép; vi phạm khoảng cách tới mép thì số liệu hãng không còn đảm bảo), mô hình 3D tham số tự sinh, hàm `cutout()` trả đặc trưng cần khoét vào thiết kế, hàm `check()` nối vào bộ kiểm DFM, `license_status`, `price` (xưởng tự nhập hoặc nhập CSV bảng giá nhà cung cấp).
- **Xác minh kép:** mỗi con số đối chiếu **2 nơi** (bảng + bản vẽ của hãng); mô hình sinh ra được **đo lại bằng OCCT** (đường kính lỗ, chiều dài, bbox) so với bảng, sai quá dung sai → mục bị loại. **Kiểm thử đột biến:** sửa một số liệu trong bảng thì test phải đỏ.
- **Giấy phép:** không gói CAD của hãng (Misumi cấm tải hàng loạt/chuyển giao; PEM/Hiwin/Festo `[CẦN ĐỌC]`); chỉ lưu *sự kiện kỹ thuật tự nhập* + hình học tự sinh; cho phép xưởng nạp STEP của hãng vào kho **cục bộ**.
- **Thước đo xuất sắc:** kỹ sư chọn linh kiện → thiết kế tự có lỗ/cửa sổ + dòng BOM + kiểm quy tắc, **không phải gõ tay kích thước nào**.

### 0.8.3. Trụ cột B — Bộ kiểm DFM hình học chuyên sâu (`dfm_analyzer.py`, `flatten.py`): *đo được, giải thích được, đổi được*
- **Sự thật tra cứu:** các quy tắc DFM công khai **mâu thuẫn nhau** (chiều dài cánh tối thiểu 2,5–4×t; lỗ-tới-uốn `2t+R`, `2,5t+R` hay `3t+R` tùy nguồn; thành mỏng nhôm 0,5–0,8 mm; tỉ lệ sâu/rộng hốc 3:1 đến 6:1). Do đó **không có một "chân lý" cố định** → bộ kiểm dùng **rulebook cấu hình được** (`rulebook.yaml`): mỗi quy tắc có `id`, công thức, ngưỡng mặc định, **nguồn**, phiên bản, mức `hard` (bất khả thi vật lý) / `rule` (quy tắc xưởng) / `advice`. Mặc định lấy phía thận trọng + ghi rõ; xưởng chỉnh được và mọi chỉnh sửa lưu phiên bản.
- **Mỗi cảnh báo phải có:** quy tắc nào, **giá trị đo được**, ngưỡng, nguồn, vị trí 3D (`face_ids`), **đề xuất sửa bằng con số** ("tăng vách lên ≥ 1,0 mm"), mức nghiêm trọng. Không có hộp đen.
- **Phạm vi bắt buộc (tấm):** chiều dài cánh tối thiểu, lỗ-tới-uốn, lỗ-tới-mép, đường kính lỗ tối thiểu so với `t`, xẻ giảm uốn, khoảng cách giữa các rãnh/xẻ, bán kính uốn tối thiểu theo vật liệu, trải phẳng được hay không, tự giao sau trải, **quy tắc lắp PEM/chốt từ catalog**. **(phay):** vách mỏng, tỉ lệ sâu/rộng hốc, bán kính góc trong so với dao, **undercut/khả năng tiếp cận**, lỗ L/D, số lần gá.
- **Xuất sắc về độ chính xác:** precision/recall *theo từng quy tắc* trên bộ Gold; **ca sát ngưỡng** (0,95/1,00/1,05 mm) phải đúng; tỉ lệ cảnh báo giả được đặt ngân sách; p95 thời gian; chịu được STEP inch/hỏng/lớn (chạy tiến trình con có timeout). Mục tiêu số `[chốt ở Sprint 1 sau khi đo, chưa phải số đã đạt]`.
- **Tự học có kiểm soát:** phản hồi *chấp nhận/bỏ qua/miễn* của kỹ sư (§4.9) → đề xuất chỉnh ngưỡng cho rulebook của **chính xưởng đó**, Admin duyệt 1 chạm; luôn so trước/sau trên Gold.

### 0.8.4. Trụ cột C — Đầu ra chạm thẳng xưởng (`flat_dxf.py`, `drawing.py`, `bom_cost.py`): *xưởng mở ra là cắt được*
- **DXF theo "hồ sơ xuất" của từng xưởng đích** (`export_profiles/*.yaml`), vì thực tế **không có chuẩn chung**: tên lớp (mặc định `CUT`, `BEND_UP`, `BEND_DOWN`, `ENGRAVE`; các phần mềm CAD khác dùng tên khác như `IV_BEND`, `SHEETMETAL_BEND_LINES_UP`), kiểu đường (có hãng yêu cầu vạch uốn **không** để `Hidden`), phiên bản DXF (nhiều máy cần R12), đường bao ngoài là **polyline** kín, đơn vị mm, gốc tọa độ. Phải **hỏi bằng cách trình diễn**: cho xưởng thử 2–3 hồ sơ và ghi hồ sơ nào họ giữ (không khảo sát).
- **Bộ kiểm hợp lệ DXF (bắt buộc trước khi xuất):** đọc lại bằng `ezdxf`; mọi đường bao kín, không tự giao, không đường trùng/ thừa, không khe hở nhỏ, lỗ nằm trong biên, chu vi/diện tích khớp phép trải, vạch uốn đủ và đúng hướng/góc/bán kính. Nghiệm thu thật = mở và cắt/chấn thử ở xưởng pilot `[ngoài mã]`.
- **Bản vẽ 2D:** quy tắc ghi kích thước theo thông lệ ISO 129 (không kích thước trùng, không chồng, chọn chuẩn có ý nghĩa, ghi chú lỗ gom nhóm `4× Ø…`), 3 hình chiếu + hình trải kèm bảng uốn, khung tên có logo xưởng. **Độ phủ kích thước = 100%** đặc trưng (đếm tự động) và **kiểm chồng chéo** tự động; giá trị lấy từ mô hình nên không thể sai số, chỉ bố trí là phần cần kiểm.
- **BOM & chi phí:** phôi (kích thước chữ nhật bao + hao hụt), cắt laser (`chu vi/tốc độ(vật liệu,t)` + số lần đục), chấn (số nhát × thời gian + gá), ép linh kiện PEM, hoàn thiện; mỗi dòng có nguồn + độ tin cậy; sai số báo giá đo thật qua `JobActual` (§4.9) và **chỉ công bố khi đủ mẫu**.
- **Gói xuất:** ZIP gồm DXF, PDF/DXF bản vẽ, BOM (CSV + PDF), STEP, `manifest.json` (phiên bản bộ quy tắc/giá/catalog, checksum), tái lập từng byte.
- **Thước đo xuất sắc:** một chi tiết tấm, từ STEP tới gói xưởng, **không phải sửa tay** ở bất kỳ tệp nào trong ≥ phần lớn ca của Gold `[mục tiêu]`.

### 0.8.5. Bộ "Sản phẩm tham chiếu" — bằng chứng cuối cùng
3 sản phẩm hoàn chỉnh dựng end-to-end bằng chính hệ thống: (1) **hộp điện tử tấm có PEM + cửa sổ đầu nối + gioăng**; (2) **giá đỡ chữ U/Z có linh kiện**; (3) **tấm đế đồ gá có chốt/kẹp** (§0.7). Mỗi sản phẩm: mọi đầu ra, kiểm thử e2e trong CI, và **kỹ sư xưởng duyệt bằng mắt** bản in/DXF. Chỉ khi cả ba xanh theo §0.8.1 và được duyệt thì mới được gọi tên "sản phẩm thật" trong tài liệu bán hàng.

### 0.8.6. Hoãn lại (không làm cho tới khi ba trụ cột đạt cổng) — *ngoại lệ: RFQ Copilot bản tối giản mở ở S2, xem §0.7c*
Portal đa người dùng/RBAC/license (§4.4), bộ cài USB Appliance, video/showcase, mô-đun ép nhựa/FDM. **Nguyên tắc Air-Gapped vẫn giữ trong thiết kế** (không phụ thuộc cloud), chỉ hoãn đóng gói.

---

## 0.9. TỆP KHÁCH HÀNG MỤC TIÊU (ICP) — bán cho ai trước

> **Nhãn bằng chứng:** các tên doanh nghiệp dưới đây lấy từ **danh bạ tự khai** (Yellow Pages VN, JETRO) tìm được 2026-12-02, **chưa kiểm chứng** quy mô/thiết bị/doanh thu. Chúng chỉ là *danh sách mục tiêu để tiếp cận*, không phải khách hàng đã xác nhận. Quy mô thị trường và số lượng doanh nghiệp: **chưa có số liệu đáng tin**. Agent **không** tự liên hệ (§11.5); việc tiếp cận do chủ dự án.

### ICP-A (ưu tiên số 1): xưởng gia công tấm kim loại kiêm chế tạo tủ điện / vỏ máy
- **Là ai:** doanh nghiệp vừa và nhỏ, ước 20–200 nhân sự `[giả định]`, **có máy laser fiber + chấn CNC** (dấu hiệu nhận ra: tự khai dùng Bystronic, Amada, Trumpf…), làm tủ điện/vỏ thiết bị cho OEM và doanh nghiệp FDI, tập trung ở các cụm công nghiệp phía Nam (HCM, Bình Dương, Đồng Nai, Long An) và phía Bắc (Hà Nội, Bắc Ninh).
- **Người trong cuộc:** *người quyết định tiền* = chủ/giám đốc; *người ủng hộ* = trưởng kỹ thuật/phòng báo giá; *người dùng hàng ngày* = kỹ sư báo giá và người lập trình laser/chấn.
- **Dấu hiệu "đang đau" (quan sát được, không cần hỏi):** nhận nhiều RFQ biến thể (nhiều mã hộp/tủ gần giống nhau); báo giá còn làm tay trên Excel; phải mở CAD nặng chỉ để trải phẳng/khoét lỗ; khách FDI/OEM đòi bảo mật file; có lỗi uốn/lỗ sát uốn phải làm lại.
- **Điều kiện đủ (phải có để nhận):** có laser và chấn CNC; nhận file STEP/DXF từ khách; có ít nhất một người chuyên báo giá/lập trình; có máy tính trong mạng nội bộ; lượng RFQ đủ để tiết kiệm có ý nghĩa `[ngưỡng chốt khi có dữ liệu]`.
- **Loại trừ:** xưởng làm thủ công không có máy CNC; khách chỉ gửi bản vẽ giấy/PDF scan không có 3D; doanh nghiệp rất lớn đã có hệ thống kỹ thuật/ERP riêng (chu kỳ bán dài, v1 không nhắm).
- **Lời đề nghị:** "Bản trạm báo giá + trải phẳng + DXF chạy trong mạng nội bộ của anh chị; mang 3 file khó nhất, 15 phút." Không khảo sát (§0.5-8).
- **Điểm khởi đầu để tìm (chưa kiểm chứng, tự khai):** Minh Quang Mechanical, BBE Electricity, Fitek Vietnam, NP Viet Nam Mechanical, SEIKI Innovations Viet Nam, Viet Technology, Viet Laser, YASHIMA NBV, VIET STANDA; danh sách nhà cung cấp tấm kim loại do JETRO công bố (nhiều xưởng liên kết Nhật ở Đồng Nai, Bình Dương, Long An).

### ICP-B (thứ hai): nhà chế tạo thiết bị / tích hợp tự động hóa tự thiết kế vỏ & khung
- Tự thiết kế vỏ máy, khung, đồ gá nhưng **gửi đi gia công ngoài**; cần kiểm "sản xuất được" trước khi gửi để đỡ vòng sửa với xưởng.
- Dùng nhiều linh kiện hãng (nhôm định hình, ray, xi lanh) → trụ cột catalog (§0.8.2) có giá trị rõ; đồ gá (§0.7) là điểm vào.
- Người dùng chính: kỹ sư thiết kế cơ khí; người duyệt tiền: trưởng bộ phận kỹ thuật.
- Đưa vào **sau** ICP-A vì cần catalog sạch và giấy phép hãng rõ.

### ICP-C (cơ hội, không chờ): tổ chức ràng buộc NDA/an ninh (quốc phòng, y tế, bán dẫn)
- Trả giá cao nhất cho **air-gapped** nhưng chu kỳ bán dài, cần tuân thủ/đánh giá an ninh. Chỉ tiếp cận khi có quan hệ sẵn; **không** làm mũi nhọn v1.

### Không nhắm ở v1
Xưởng phay CNC tổng hợp; xưởng ép nhựa/in 3D; người dùng cá nhân; mua theo từng ghế dùng thử trên cloud.

### Cách bán (theo hành vi, không hỏi)
1. Giám đốc/kỹ thuật nhận lời mời "mang 3 file khó nhất" → chạy thử bằng **file của họ** trong mạng của họ.
2. Quan sát: file họ chọn, đầu ra họ xuất (DXF/BOM/bản vẽ), họ sửa gì, có hẹn chạy lại không (§0.5-8).
3. Tín hiệu mua = quay lại với file thứ hai / đưa cho người báo giá dùng thật / đồng ý pilot đổi dữ liệu. Đó là cổng §10-5.
4. Giá trị nói bằng ngôn ngữ chủ xưởng: *thời gian từ nhận file tới gửi báo giá*, *số vòng sửa với khách*, *file không rời mạng nội bộ* — **chỉ nêu số khi đã đo ở chính xưởng đó**.

---

## 1. Tầm nhìn, Định vị Sản phẩm & Lợi thế Cạnh tranh

### 1.1. Bài toán thực tế khiến nhà máy sẵn sàng trả tiền lớn
Các xưởng gia công CNC, kim loại tấm, khuôn mẫu, và doanh nghiệp sản xuất xuất khẩu (FDI Nhật, Hàn, Âu, Mỹ; chuỗi cung ứng ô tô, y tế, quốc phòng, thiết bị công nghiệp) đang đối mặt với 3 nút thắt `[GIẢ ĐỊNH — xác nhận qua phỏng vấn ≥3 xưởng ở Tuần 1–2]`:

1. **Ràng buộc NDA & Bảo mật tuyệt đối (Cấm Cloud):** Bản vẽ 2D PDF, file 3D STEP, và BOM của khách hàng đều bị cấm đưa lên ChatGPT, Claude hay các nền tảng SaaS Cloud (như DigiFabster, Paperless Parts bản cloud, Zoo, AdamCAD).
2. **Nút thắt DFM & Báo giá chậm:** Mỗi ngày phòng báo giá nhận hàng chục RFQ gồm file STEP + PDF. Kỹ sư phải mở phần mềm CAD nặng để soi từng lỗi (thành quá mỏng, góc phay dao không tới, lỗ sâu quá tỷ lệ L/D, lỗ sát mép chấn tấm) rồi tính khối lượng phôi/giờ máy thủ công mất **1–2 ngày** `[GIẢ ĐỊNH]` → mất đơn vào tay đối thủ trả lời trong vài giờ.
3. **Lỗi lắp ghép & dựng đồ gá lặp đi lặp lại:** Kỹ sư mất hàng tuần để kiểm giao thoa cụm nhiều chi tiết, dựng vỏ hộp theo PCB, hoặc thiết kế đồ gá phay/hàn tùy biến cho từng mã hàng mới.

### 1.2. Định vị sản phẩm (`cadfabric-onprem`)
> **"Trạm AI Kỹ thuật Nội bộ — Cắm dây LAN là chạy, rút dây Internet vẫn kiểm DFM, báo giá, kiểm toán lắp ghép và dựng CAD 3D chính xác."**

Khác với các tool "text-to-3D" chỉ sinh hình minh họa, `cadfabric-onprem` kết hợp:
- **Hình học chính xác tuyệt đối bằng OpenCASCADE B-Rep** (đo đạc vật lý thật trên file STEP: thể tích, độ dày thành, bán kính góc lõm, lỗ khoan, va chạm 3D, hành trình trượt).
- **Trí tuệ AI chạy 100% trong mạng LAN** (Qwen local qua `site-gateway`) để đọc bản vẽ PDF/RFQ, tóm tắt lỗi DFM, và sinh mã CAD tham số `build123d` với **không phát sinh phí token cloud** (vẫn có chi phí phần cứng + điện).

### 1.3. So sánh định vị với đối thủ quốc tế

| Tiêu chí | Paperless Parts / DigiFabster (Cloud) | Zoo / AdamCAD (Cloud) | **CadFabric On-Premise** |
|---|---|---|---|
| **Triển khai & Bảo mật** | SaaS Cloud (Mỹ/Âu) | SaaS Cloud | **100% On-Premise / Air-Gapped LAN** |
| **Chi phí AI vận hành** | Phí thuê bao `[CẦN NGUỒN — chưa dẫn]` | Thu theo seat/token cloud | **Không phí token cloud**; có chi phí GPU + điện |
| **Phân tích DFM B-Rep** | Có `[CẦN XÁC MINH]` | Không chuyên | **OpenCASCADE B-Rep + highlight trực tiếp trên 3D** |
| **Tự dựng CAD / Đồ gá / Vỏ** | Không (chỉ đọc & báo giá) | Có (chi tiết đơn lẻ) | **Cụm đa chi tiết + kiểm toán B-Rep 6 cổng + DXF/BOM** |
| **Tùy biến tiêu chuẩn nhà máy** | Quy tắc báo giá | Hạn chế | **Nạp tri thức nhà máy qua Skill chuẩn + `MATE_RULES`** |

---

## 2. Mô hình Kinh doanh, Gói Sản phẩm & Định giá On-Premise

> Toàn bộ giá/ROI trong mục này là **giả thuyết khởi điểm**, chưa kiểm chứng thị trường. Gate ở §6: không đầu tư Sprint 3–4 nếu chưa có ≥2 xưởng đồng ý pilot (LOI).

### 2.1. Ba gói sản phẩm bán B2B

| Gói sản phẩm | Đối tượng khách hàng | Cấu thành bàn giao | Giá tham chiếu |
|---|---|---|---|
| **1. Software Appliance (BYO-GPU)** | Nhà máy đã có máy chủ GPU hoặc workstation RTX | Bộ cài Docker Compose Air-Gapped + `cadfabric-onprem` + `site-gateway` + license ký số offline (5–25 user LAN) | **\$3.600 – \$12.000 / năm** |
| **2. Turnkey "AI CAD Box"** *(Biên cao nhất)* | Chủ xưởng CNC/kim loại tấm không có đội IT AI | Máy trạm/server mini cài sẵn hệ điều hành, GPU, model Qwen tối ưu, OpenCASCADE & màn hình Web LAN — cắm điện là chạy | **\$12.000 – \$35.000 / bộ** *(năm đầu; gia hạn bảo trì 20%/năm)* |
| **3. Factory Knowledge Pack (Add-on)** | Doanh nghiệp muốn tự động hóa sản phẩm đặc thù | Đóng gói bảng giá máy/vật liệu, catalog linh kiện thương mại (`hw.py`), và bộ **Custom Skills** riêng của nhà máy | **\$2.500 – \$8.000 / gói triển khai** |

### 2.2. Bài toán ROI thuyết phục chủ xưởng trong 30 giây
- Một xưởng CNC 20 máy nhận ~150 RFQ/tháng; mỗi báo giá & soi lỗi DFM tốn trung bình **45 phút** công kỹ sư/sale → ~112 giờ/tháng.
- `cadfabric-onprem` rút xuống còn **5 phút/RFQ** (giảm ~90% thời gian), giảm tỷ lệ sót lỗi DFM/va chạm phải làm lại phôi.
- Chỉ cần tránh **1–2 lô phôi sai/năm** hoặc **chốt thêm 2 đơn hàng/tháng** nhờ báo giá trong 15 phút thay vì 2 ngày → ước tính hoàn vốn 2–4 tháng `[GIẢ ĐỊNH — số RFQ, 45→5 phút, giá đơn hàng đều là số giả định; thay bằng số đo ở pilot]`.

---

## 3. Kiến trúc Hệ thống On-Premise & Bảo mật Air-Gapped

### 3.1. Sơ đồ kiến trúc 4 tầng trong mạng LAN nhà máy

```mermaid
flowchart LR
  subgraph LAN["Mang LAN Noi Bo Nha May (Zero Internet Egress)"]
    U["Trinh duyet Ky su / Sale / Quan ly"] -->|"HTTPS / Cookie + RBAC"| GW["CadFabric On-Prem Portal & RBAC"]
    GW -->|"OpenCASCADE B-Rep"| KERN["DFM Analyzer + Assembly Audit + Quoting"]
    GW -->|"Sandbox cach ly (network=none)"| SB["Docker build123d & Blender Cycles"]
    GW -->|"OpenAI-compatible LAN API"| LLM["AIComputeFabric site-gateway + Qwen Local GPU"]
    GW -->|"Offline Ed25519 Check"| LIC["License Gate & Immutable Audit Log"]
    KERN --> STORE["Luu tru Cuc bo: STEP / DXF / BOM / PDF Bao gia"]
  end
```

### 3.2. Cam kết kỹ thuật cho môi trường Air-Gapped
1. **Chặn 100% kết nối ra ngoài (`Zero-Leak`):** Mặc định tắt `web_search`, container CAD chạy `--network none`, mọi gọi model chỉ đi qua IP nội bộ `site-gateway`, có trang **Network & Privacy Audit Log** chứng minh `0 bytes` gửi ra Internet.
2. **Phân quyền phòng ban (RBAC):**
   - **Estimator / Sale:** Tải lên STEP + PDF RFQ, xem điểm DFM & highlight lỗi 3D, chỉnh bảng đơn giá/chiết khấu, xuất PDF Báo giá gửi khách.
   - **CAD Engineer:** Đầy đủ tính năng dựng CAD, chỉnh tham số, thiết kế đồ gá/vỏ hộp, kiểm toán B-Rep 6 cổng, xuất STEP/DXF/3MF.
   - **QA / Lead Engineer:** Duyệt gói thiết kế (`requirements.json`, `audit.json`), quản lý bộ Skill nội bộ nhà máy.
   - **Admin:** Quản lý tài khoản, bảng giá máy, cấu hình GPU và license offline.
3. **Bảo vệ bản quyền phần mềm (Offline Ed25519 License) — giới hạn đã thừa nhận:** license chỉ ngăn dùng vượt phạm vi vô ý; mã Python có thể bị gỡ kiểm tra, không chống crack ở v1.
   - Chi tiết:
   - Tập tin license ký số bằng khóa bí mật Ed25519 (chỉ khóa công khai nằm trong bản cài on-premise), ràng buộc theo hardware fingerprint máy chủ, số lượng user đồng thời (seat limit), danh sách module đã mua và ngày hết hạn.

### 3.3. Quyết định kiến trúc cần chốt trước Sprint 3 (Portal)
- **Phương án A (khuyến nghị):** `portal.py` là tiến trình riêng (reverse-proxy + tài khoản/session/RBAC/audit) đứng trước `cadfabric web` bind `127.0.0.1`. Không sửa `web.py` 3.400+ dòng; nhược: phải proxy route + stream.
- **Phương án B:** vá `web.py` thêm users. Nhanh hơn nhưng khó đồng bộ với upstream.
- Tài khoản lưu SQLite cục bộ, mật khẩu scrypt/argon2, khóa sau N lần sai, TLS bằng CA nội bộ (tái dùng kinh nghiệm PKI của AICF).

### 3.4. Chứng minh "Zero-Leak" (không chỉ tuyên bố)
1. Host đặt rule `nftables` **deny egress** mặc định, chỉ cho LAN; log + bộ đếm gói bị drop.
2. Trang Audit đọc **bộ đếm của firewall** (không phải số do chính ứng dụng tự báo) + liệt kê socket đang mở.
3. Kiểm thử tự động: chạy trọn kịch bản demo khi egress bị chặn; assert không lỗi do thiếu mạng và 0 gói drop từ tiến trình cadfabric.
4. Giới hạn trung thực: chỉ cam kết trên Appliance chuẩn, không với phần cứng/OS khách tự cài.

---

## 4. Thiết kế Kỹ thuật Chi tiết các Module Cốt lõi

Dự án `cadfabric-onprem` giữ lõi CAD của `cadfabric v0.18.0` làm dependency sạch và phát triển các module mới trong `src/cadfabric_onprem/`:

### 4.1. `dfm_analyzer.py` — Bộ phân tích DFM hình học OpenCASCADE
Nhận đầu vào `assembly.step` (hoặc chi tiết đơn `.step`) + chọn công nghệ (`cnc_3axis`, `sheet_metal`, `fdm_print`, `injection_mold`):
1. **Kiểm tra thành mỏng (`thin_walls`):** Lấy lưới điểm mẫu trên từng face, bắn tia theo pháp tuyến **vào trong vật thể** bằng `IntCurvesFace_ShapeIntersector` (O(số điểm); tránh `BRepExtrema` cho mọi cặp face vì O(n²)); khoảng cách tới giao điểm đầu tiên là độ dày cục bộ → đánh dấu chính xác danh sách `face_id` vi phạm ngưỡng tối thiểu (ví dụ CNC Nhôm `< 1.0 mm`, In 3D `< 1.2 mm`).
2. **Nhận diện lỗ khoan & hốc sâu (`holes` & `pockets`):** Phân tích bề mặt trụ (`GeomAbs_Cylinder`) lõm: trích xuất đường kính `D`, chiều sâu `L`, tỷ lệ `L/D` (cảnh báo mũi khoan sâu `L/D > 4`), phát hiện lỗ bít/ren không chuẩn hoặc góc bo lõm đứng `R_fillet` quá nhỏ (`< 1.5 mm` gây kẹt dao phay CNC).
3. **Kiểm tra kim loại tấm (`sheet_metal`):** Xác định chiều dày tấm chuẩn `t`, các bán kính uốn `R_in < t`, và khoảng cách lỗ tới mép đường uốn (`< 2.5*t + R_in`).
4. **Tính đặc trưng gia công (`machining_metrics`):** Hộp bao phôi gốc (`stock_bbox_mm`), thể tích chi tiết (`part_vol_mm3`), thể tích vật liệu phải cắt bỏ (`removed_vol_mm3`), diện tích bề mặt, số hướng tiếp cận dao chính (số lần gá phôi ước tính).
5. **Xuất JSON kèm ánh xạ trực tiếp sang `viewer3d.js`** *(phụ thuộc R1: `fid` phải được thêm vào `stepmesh`; `face_ids` phải trùng thứ tự `TopExp` giữa phân tích và dựng mesh — có test riêng)*: Trả về `issues[]` gồm `severity` (`critical | warn | info`), `rule_id`, `message`, `face_ids[]`, `edge_ids[]`, `point_mm [x, y, z]`, để frontend tô sáng và phóng camera thẳng tới vị trí lỗi trên mô hình 3D.

**Giới hạn phạm vi hình học (nói rõ với khách):** v1 hỗ trợ chi tiết phay 3 trục từ prismatic features (hộp, lỗ, hốc, vách). **Không** nhận diện: bề mặt tự do, chi tiết tiện, ren thật (STEP thường chỉ có lỗ thân), dung sai/PMI AP242. Ngoài phạm vi → trả `info: not_analyzed`, không đoán. Phải chuẩn hóa **đơn vị** (inch/mm) trước khi phân tích; cụm nhiều chi tiết phân tích từng solid.

### 4.2. `quoting.py` — Engine tính giá tự động theo cấu hình nhà máy
- Cho phép nhà máy cấu hình file `shop_rates.yaml` / giao diện Admin:
  - Đơn giá vật liệu (`Al 6061`, `SUS304`, `S45C`, `POM`, `ABS`, `Thép SS400`) theo kg + hệ số hao hụt phôi.
  - Đơn giá giờ máy (`Phay CNC 3 trục`, `Tiện CNC`, `Cắt Laser Fiber`, `Chấn CNC`, `In 3D FDM/SLA`).
  - Phí lập trình CAM / gá đặt cố định (`setup_fee`) + bảng giảm giá theo số lượng (`qty = 1, 10, 50, 100, 500`).
- **Mô hình thời gian máy (phải định nghĩa):** `t = setup + removed_vol / MRR(vật liệu, dao) + n_gá × t_gá`; MRR theo bảng cấu hình, **là ước lượng thô**. Ở pilot đối chiếu giờ máy thực của ≥10 chi tiết và công bố sai số đo được; trước đó báo giá ghi nhãn *"ước tính — cần kỹ sư duyệt"*. Giá trong `shop_rates.yaml` mẫu chỉ là placeholder.
- Tự động tính **Chi phí phôi + Thời gian gia công ước tính + Chi phí hoàn thiện bề mặt (anodize, mạ, sơn)** → xuất bảng chi tiết minh bạch và **PDF Báo giá + Báo cáo DFM có logo riêng của nhà máy**.

### 4.3. `rfq_parser.py` — Trích xuất bản vẽ 2D PDF & RFQ bằng Qwen Local
- Nhận bản vẽ PDF/hình ảnh khách gửi kèm STEP.
- Dùng Qwen local (hoặc model vision nếu bản vẽ scan — `pypdf` chỉ đọc PDF có lớp văn bản, **không OCR**; phải xác minh model vision trên GPU của Appliance) + quy tắc regex kiểm chéo để trích xuất có cấu trúc: `material`, `surface_finish` (Anodize, Zinc, Powder Coat), `tightest_tolerance_mm`, `thread_callouts` (`M3`, `M6`, `G1/4`), `quantity`, `delivery_notes`.
- Tự động điền sẵn vào form Báo giá & cảnh báo ngay nếu bản vẽ đòi dung sai `< ±0.02 mm` nhưng gia công bằng phương pháp không phù hợp.

### 4.4. `license_gate.py` & `portal.py` — Quản trị Multi-User LAN & License Offline
- Xác thực đăng nhập theo phiên trong mạng LAN, phân quyền theo vai trò (Estimator / Engineer / QA / Admin), ghi nhật ký thao tác (`audit_log.jsonl`).
- Xác minh chữ ký Ed25519 offline của tệp `license.lic`, tự khóa tính năng hết hạn mà **không làm mất dữ liệu dự án** đang lưu của nhà máy.

### 4.6. Bộ kiểm DFM chuyên sâu — bổ sung (undercut, góc phay, trải phẳng tấm)
**a) Undercut / khả năng tiếp cận dao (CNC 3 trục).** Với mỗi face, lấy lưới điểm mẫu; một face "tiếp cận được" từ hướng `d ∈ {±X, ±Y, ±Z}` nếu tia từ điểm mẫu theo `d` (cộng khoảng hở đường kính dao) không cắt phần vật thể nào. Face không tiếp cận được từ **bất kỳ** hướng nào trong tập hướng gá cho phép (1–2 lần gá) → `undercut_faces[]` (critical). Kết quả cũng cho **số lần gá tối thiểu ước tính**. Giới hạn: lưới mẫu có thể sót chi tiết nhỏ → báo `confidence`; kiểm bằng ground truth (§6.1).
**b) Góc phay / hốc:** `min_concave_fillet_r`, tỉ lệ sâu/rộng hốc (`depth/width`), góc trong sắc (R≈0) so với bán kính dao tiêu chuẩn của xưởng (cấu hình `tool_library`).
**c) Trải phẳng kim loại tấm (`flatten.py`):**
   - Nhận diện độ dày `t` (khoảng cách mặc định giữa cặp mặt phẳng song song lớn), phân loại mặt: *phẳng tấm* / *trụ uốn* (`R_out = R_in + t`) / *cạnh*.
   - Dựng đồ thị kề giữa các mặt phẳng qua các vùng uốn; duyệt từ mặt gốc, trải từng vùng uốn với **bù uốn** `BA = θ·(R_in + K·t)`; `K` và bảng khấu trừ uốn theo vật liệu/độ dày/khuôn chấn cấu hình được (mặc định là giá trị tham khảo, **chưa hiệu chuẩn** — xem §4.9).
   - Phát hiện không trải được (côn, vành cuộn chồng mép, rãnh thông gió tạo hình, vòng kín) → trả `not_flattenable` kèm lý do, không đoán.
   - Kiểm: lỗ gần đường uốn (`< 2.5t + R`), cánh uốn quá ngắn so với chiều rộng V khuôn, bán kính uốn nhỏ hơn tối thiểu vật liệu, chồng mép sau trải, hướng thớ cán nếu bản vẽ yêu cầu.
   - **Xác minh:** sinh tấm bằng tham số có đáp án giải tích (kích thước phôi phẳng tính tay) → so sánh; thêm kiểm chéo: diện tích phẳng × t ≈ thể tích tấm. **Spike 1 tuần ở Sprint 1 để quyết go/no-go** — nếu OCP không cho phép làm ổn định thì giới hạn v1 ở tấm có uốn góc trụ đơn giản (hộp, giá chữ L/U/Z).

### 4.7. Đầu ra chạm thẳng xưởng (`drawing.py`, `flat_dxf.py`, `bom_cost.py`)
> `cadfabric` đã có xuất DXF/SVG/3MF/BOM và phép chiếu HLR (`mech/exporters.py`, chạy trong sandbox có `ezdxf`) `[ĐÃ ĐO: có mã, chưa đánh giá chất lượng]`. **Việc đầu tiên là kiểm chất lượng và tái dùng**, không viết lại.
1. **Bản vẽ 2D tự động:** 3 hình chiếu + 1 trục đo (HLR, nét khuất đứt) + kích thước bao + ghi chú lỗ (`4× Ø3,4 THRU`, vị trí theo gốc chuẩn) + bảng bán kính uốn + khung tên có logo xưởng, xuất DXF + PDF. Giới hạn nói rõ: **không phải bản vẽ chế tạo có GD&T đầy đủ** — là bản vẽ tham chiếu, kỹ sư duyệt trước khi phát hành. Độ đặt kích thước tự động (không chồng chéo) là phần khó nhất → đo bằng kiểm tra tay trên bộ mẫu.
2. **DXF trải phẳng cho laser/chấn:** lớp `CUT` (biên + lỗ), `BEND_UP`/`BEND_DOWN` (nét đứt, kèm ghi góc & bán kính), `ENGRAVE` (mã chi tiết), đơn vị mm, gốc chuẩn tại góc phôi, gom nhiều chi tiết lên tấm (nesting) là **ngoài v1**. Kiểm: nạp lại DXF bằng `ezdxf`, so chu vi/diện tích với `flatten`; mở thử trên phần mềm laser của pilot.
3. **BOM kèm chi phí ước tính:** mỗi dòng có `loại` (`fabricated`/`purchased`/`standard`), vật liệu, khối lượng (= thể tích × tỉ trọng), đơn giá phôi, thời gian cắt laser (`chu vi / tốc độ(vật liệu, t) + số lần đục lỗ × t_đục`), thời gian chấn (`số nhát × t_nhát + gá`), hoàn thiện bề mặt, và **nguồn của từng con số** (`catalog` / `shop_rates` / `giả định`). Tổng có biên sai số hiển thị khi đã có dữ liệu hiệu chuẩn (§4.9), nếu chưa có thì ghi *"ước tính thô"*.

### 4.8. Thư viện linh kiện thương mại (`catalog/`)
- **Phạm vi hẹp, đi từ nhu cầu pilot:** chọn **~30 mã thuộc 3 họ** theo xưởng đầu tiên cần (không cố phủ hàng nghìn mã). Gợi ý ứng viên: *vỏ hộp:* đai ốc/trụ ép PEM, gioăng theo tiết diện, đầu nối panel (USB-C, RJ45, M12, D-sub — chỉ kích thước lỗ cắt); *đồ gá & băng tải:* nhôm định hình, ray/trượt tuyến tính, xi lanh khí, vòng bi.
- **Cấu trúc mỗi mục:** `mfr`, `part_no`, họ, bảng kích thước tham số, `cutout`/`hole` cần khoét, mô hình 3D tham số bằng CadQuery (sinh từ kích thước, không nhúng file hãng), `price` (để trống — xưởng tự nhập giá nhập), `source_url`, `license_status`. Tương thích định dạng `hw.py` hiện có của dự án `cadfabric` (linh kiện mua sẵn).
- **Giấy phép — rủi ro chính `[CẦN XÁC MINH]`:** CAD/catalog của PEM/Misumi/Hiwin/Festo có điều khoản riêng, thường cấm tái phân phối. Chiến lược: chỉ đưa **số liệu kích thước thực tế (sự kiện kỹ thuật) tự nhập từ datasheet công khai** + sinh hình học riêng; **không** gói file CAD của hãng; cho phép người dùng nhập STEP của hãng vào kho cục bộ. Kiểm điều khoản từng hãng trước khi bán; ghi vào `LICENSING_AND_THIRD_PARTY.md`.
- **Ràng buộc DFM từ linh kiện:** chọn PEM → tự kiểm kích thước lỗ lắp, khoảng cách tới mép/uốn, độ dày tấm tối thiểu; chọn đầu nối → tự sinh cửa sổ cắt vào vỏ.

### 4.9. Bộ thu thập dữ liệu chuyên sâu (`datalake/`) — yếu tố sống còn
**Vì sao sống còn:** lợi thế lâu dài không nằm ở thuật toán (đối thủ chép được) mà ở việc **báo giá và DFM của từng xưởng ngày càng chính xác nhờ dữ liệu thật của chính xưởng đó**, và ở bộ dữ liệu chuẩn để đánh giá/hồi quy. Nếu không đo được sai số thì mọi con số trong kế hoạch này mãi là `[GIẢ ĐỊNH]`.

**Nguyên tắc bắt buộc (Air-Gapped + NDA):**
- Dữ liệu **thuộc về xưởng**, lưu cục bộ, mã hóa đĩa, phân quyền theo vai trò. **Mặc định không gửi gì ra ngoài.** Chia sẻ về nhà cung cấp chỉ khi xưởng chủ động bật (opt-in), dưới dạng **gói tổng hợp ẩn danh** (đặc trưng số, không có hình học/PDF/tên khách), xuất ra file để xưởng xem nội dung trước khi chuyển bằng USB. Không dùng dữ liệu khách để huấn luyện bất kỳ model nào nếu hợp đồng không cho phép.
- **Thu thập không gây ma sát (kiểu Jobs):** ghi tự động từ thao tác đã có (bấm *chấp nhận / bỏ qua / sửa* trên mỗi cảnh báo; sửa giá trị trường PDF; duyệt/sửa báo giá). Chỉ hỏi người dùng khi tạo giá trị rõ ràng: *1 chạm* nhập "giờ máy thực tế" khi đóng lệnh, hoặc nhập CSV xuất từ ERP/MES.

**Những gì thu (sự kiện append-only, có phiên bản schema):**

| Thực thể | Nội dung | Dùng để |
|---|---|---|
| `Part` | hash file, đơn vị, đặc trưng hình học (bbox, thể tích, số mặt, số lỗ, số uốn, độ dày…) — *không lưu hình học nếu xưởng tắt* | thống kê, tìm chi tiết tương tự |
| `Analysis` | phiên bản thuật toán, thời gian chạy, lỗi/timeout | hiệu năng, hồi quy |
| `IssueFeedback` | từng cảnh báo DFM + hành động người dùng (đúng/sai/bỏ qua) + lý do | đo **precision thực tế**, hiệu chỉnh ngưỡng |
| `FieldFeedback` | giá trị Qwen trích từ PDF vs giá trị người sửa | đo độ chính xác trích xuất theo trường |
| `Quote` | báo giá dự đoán (từng thành phần), người duyệt, bản cuối gửi khách, thắng/thua + lý do | đo sai số báo giá, tỉ lệ thắng |
| `JobActual` | giờ máy thực, phôi dùng thực, phế phẩm, làm lại, ngày giao | **hiệu chuẩn MRR, giá giờ máy, hệ số hao hụt** |
| `BendActual` | phôi phẳng dự đoán vs kích thước thực sau cắt/chấn, góc đo | **hiệu chuẩn K-factor / bù uốn** theo vật liệu-độ dày-khuôn |
| `SystemTelemetry` | độ trễ, hàng đợi, lỗi OCCT, thời gian Qwen — chỉ cục bộ | vận hành, SLA |

**Vòng lặp hiệu chuẩn:** khi có đủ mẫu (ngưỡng ban đầu `≥ 30 lệnh` `[GIẢ ĐỊNH]`) → hồi quy đề xuất tham số mới (MRR, `K`, hệ số hao hụt) → **Admin duyệt 1 chạm** → áp dụng và lưu phiên bản; luôn so *trước/sau* trên dữ liệu giữ lại. Hiển thị trên Admin một chỉ số thật: *"Sai số báo giá của xưởng bạn: X% trên N đơn"* — chỉ hiện khi N đủ lớn.
**Bộ chuẩn đánh giá (golden set):** tập chi tiết + đáp án (sinh bằng tham số + ca thật đã ẩn danh) lưu trong `tests/golden/`, chạy trong CI để mọi thay đổi thuật toán đều đo precision/recall/sai số.
**Nguồn dữ liệu ban đầu (trước khi có khách):** (1) **pilot đổi dữ liệu**: xưởng pilot dùng miễn phí/giảm giá đổi lấy 20–50 lệnh lịch sử (STEP + báo giá + giờ máy thực) theo thỏa thuận NDA — đây là tài sản quan trọng nhất của Sprint 1–2; (2) bộ mô hình công khai (NIST test models, ABC…) *`[CẦN XÁC MINH giấy phép từng bộ]`* cho kiểm thử hình học; (3) dữ liệu sinh tham số `gen_parts.py`.
**Rủi ro dữ liệu:** thiên lệch (xưởng pilot không đại diện), nhãn nhiễu (người dùng bấm bừa), rò NDA (hash/ẩn danh sai), chi phí lưu trữ → có `retention policy`, sao lưu mã hóa, kiểm toán truy cập.

---

### 4.10. Thu thập dữ liệu công khai từ Internet (`datalake/ingest/`) — tra cứu ngày 2026-12-02
**Mục đích & giới hạn trung thực:** dữ liệu Internet giúp *khởi động* (kiểm thử độ bền parser, đáp án trải phẳng, tham số tiên nghiệm) khi chưa có xưởng pilot. Nó **không thay thế** dữ liệu thật của xưởng (`JobActual`, `BendActual`, thắng/thua báo giá): chính tác giả BenDFM nêu rõ dữ liệu công nghiệp bị thiên lệch người sống sót và khoảng cách synthetic→thực tế là vấn đề mở. Vì vậy mọi số "độ chính xác" từ dữ liệu công khai chỉ được gọi là *"trên bộ công khai/tổng hợp"*, không phải *"trên xưởng thật"*.

**Phân tầng nguồn theo giấy phép (đã tra cứu; phần chưa đọc hết điều khoản đánh `[CẦN ĐỌC]`):**

| Tầng | Nguồn | Nội dung & điều khoản đã thấy | Được phép làm |
|---|---|---|---|
| **A — dùng được, ưu tiên** | **NIST MBE PMI** (test case, CAD, STEP AP242) | NIST nêu dùng *không hạn chế*, xin ghi nguồn, không dùng logo NIST quảng bá | Kiểm thử STEP/PMI, đơn vị, parser; có thể gói vào golden set (kèm ghi nguồn) |
| **A — dùng được, ưu tiên** | **BenDFM** (arXiv 2603.13102, 03/2026): 20.000 chi tiết tấm uốn tổng hợp, STEP **gấp + trải phẳng**, nhãn JSON, bản con 6.000 chi tiết 7–10 uốn; tạo bằng mô phỏng PythonOCC | **Đáp án trải phẳng có sẵn** → ground truth cho `flatten.py`; giấy phép trên Zenodo `[CẦN ĐỌC]` | Đánh giá/hiệu chuẩn `flatten`, DFM uốn; xác nhận giấy phép trước khi gói |
| **B — nghiên cứu, giấy phép lẫn** | **ABC** (1 triệu mô hình STEP) | Gói/công cụ ghi MIT, nhưng *bản quyền từng mô hình thuộc người tạo, theo điều khoản Onshape 1.g.ii* — nguồn tự nhận chưa dứt khoát | Chỉ **nội bộ**: kiểm độ bền/tốc độ/timeout/đơn vị của parser. **Không** phân phối lại, **không** huấn luyện thương mại khi chưa có ý kiến pháp lý |
| **B — nghiên cứu** | **Fusion 360 Gallery** (reconstruction/segmentation/assembly) | Repo trỏ tới tệp giấy phép riêng `[CẦN ĐỌC]` | Như ABC cho tới khi đọc điều khoản |
| **C — CẤM cào/gói** | **GrabCAD** | Điều khoản cấm bot/crawler/scraper (bài 2013, `[CẦN ĐỌC bản hiện hành]`); mô hình "dùng cá nhân/phi thương mại" | **Không thu thập tự động. Không dùng.** |
| **C — CẤM cào/gói** | **Misumi** | CAD chỉ để thiết kế máy của chính người tải; cấm tải hàng loạt, cấm chuyển giao/công bố, cấm dùng để chào sản phẩm tương tự | **Không cào, không gói.** Chỉ kỹ sư xưởng tải từng mã cho dự án của chính họ |
| **C — chưa rõ** | **PEM, Hiwin, Festo** | PEM cho tải CAD miễn phí nhưng điều khoản chưa đọc; Hiwin/Festo chưa tìm thấy điều khoản CAD | Coi như tầng C cho tới khi đọc điều khoản; ghi `license_status` trong catalog |
| **D — sự kiện kỹ thuật** | Số liệu kích thước datasheet công khai, công thức, bảng tham khảo (K-factor, tốc độ cắt/lượng ăn dao) | K-factor công khai chỉ là *khoảng* (≈0,33–0,50, phụ thuộc R/t; không có bảng đáp án duy nhất); bảng uốn của SolidWorks/Inventor gắn với phần mềm; Machinery's Handbook là tuyển tập có bản quyền, có công thức `MRR = ap·ae·vf` và `vf = fz·z·n` | Chỉ dùng làm **giá trị tiên nghiệm** do ta tự nhập và ghi nguồn; không sao chép nguyên bảng; sẽ bị thay bằng số hiệu chuẩn thật (§4.9) |
| **E — tự tạo** | `gen_parts.py` và bộ sinh kiểu BenDFM cho tấm/CNC | Không vướng giấy phép | Ground truth chính cho DFM; nguồn dữ liệu huấn luyện/đánh giá an toàn pháp lý |

**Kiến trúc thu thập (chạy ở máy dựng có Internet, tách khỏi Appliance Air-Gapped):**
1. **`sources.yaml`** là sổ đăng ký nguồn: `url`, `license`, `tos_checked_on`, `allowed_use ∈ {eval, internal_test, train, none}`, `redistribute: true|false`, người xác nhận. Nguồn thiếu mục nào → bị từ chối.
2. **Bộ tải có kiểm soát:** chỉ tải từ allowlist, tôn trọng `robots.txt` và điều khoản, giới hạn tốc độ, `User-Agent` chung (không chứa thông tin cá nhân/dự án), ưu tiên **dump/Zenodo/GitHub release chính thức** thay vì cào trang. Không đăng nhập hộ, không vượt rào chặn.
3. **Provenance bắt buộc:** mỗi tệp có `sha256`, nguồn, ngày tải, tầng giấy phép; mọi bản ghi dẫn xuất mang theo `source_id`. **Cổng giấy phép trong CI** từ chối dùng dữ liệu ngoài `allowed_use` của nó.
4. **Kiểm sinh vòng tròn:** không đánh giá thuật toán bằng nhãn do chính thuật toán tạo. Nhãn yếu (weak label) từ máy phải được **lấy mẫu kiểm tay**; chỉ ground truth từ sinh tham số hoặc bộ có đáp án mới dùng cho precision/recall.
5. **Đường vào Appliance:** chỉ chuyển **sản phẩm dẫn xuất** (tham số tiên nghiệm, golden set được phép phân phối, manifest) qua gói ký số trên USB. Tệp tầng B/C **không bao giờ** nằm trong bản bán.
6. **Dữ liệu phi hình học:** bảng vật liệu (tỉ trọng), tiêu chuẩn kích thước (ISO/DIN) — dùng làm sự kiện, ghi nguồn; giá vật liệu/hãng thay đổi nên **không đóng băng** trong bản bán, xưởng tự nhập.

**Thứ tự thu thập:**
- **Tuần 1:** tải NIST PMI; tải BenDFM bản con 6.000 chi tiết (sau khi đọc giấy phép Zenodo) → dùng ngay cho spike trải phẳng (§4.6c).
- **Tuần 1–3:** lấy mẫu ABC (vài nghìn chi tiết, nội bộ) để đo *tỉ lệ đọc STEP thành công, thời gian phân tích p50/p95, tỉ lệ timeout/crash OCCT, lỗi đơn vị* — dữ liệu này đo trực tiếp rủi ro §4.11.
- **Song song:** đọc đầy đủ điều khoản Fusion 360 Gallery, Onshape, PEM, Hiwin, Festo; ghi vào `LICENSING_AND_THIRD_PARTY.md` và `sources.yaml`.
- **Sau Sprint 1:** mở rộng bộ sinh tấm (hem, lỗ gần uốn, flange ngắn) theo mức khó tăng dần; hiệu chuẩn tiên nghiệm K-factor theo R/t từ nguồn công khai, **đánh dấu "chưa hiệu chuẩn tại xưởng"**.

**Rủi ro riêng của dữ liệu công khai:** (1) pháp lý/giấy phép — giảm bằng sổ nguồn + cổng CI + ý kiến pháp lý trước khi bán; (2) synthetic→thực tế — giảm bằng dữ liệu pilot (§4.9) và nhãn rõ ràng "tổng hợp"; (3) thiên lệch người sống sót — bộ công khai toàn chi tiết "đẹp", nên bắt buộc có tập chi tiết lỗi tự sinh; (4) tuân thủ điều khoản trang web — tránh cào, ưu tiên bản phát hành chính thức.

---

### 4.11. An toàn đầu vào (STEP/PDF là dữ liệu không tin cậy)
- Mọi phân tích OCCT chạy **trong tiến trình con** có timeout + giới hạn RAM (OCCT có thể segfault/treo trên STEP hỏng); lỗi → `critical: analysis_failed`, không sập portal. Tái dùng `proc.py` của `cadfabric`.
- Giới hạn kích thước upload, số solid/face; hàng đợi công việc (OCCT CPU-bound, GPU Qwen chỉ vài slot) → định nghĩa số worker, không hứa "10 phiên đồng thời" khi chưa đo.
- **Prompt injection từ PDF:** văn bản PDF chỉ vào Qwen để trích **JSON theo schema cố định**, không bao giờ được thực thi hay nối vào prompt sinh mã; trường trích xuất là *gợi ý màu vàng* chờ người xác nhận.
- Mã CAD do model sinh chạy sandbox `--network none` như `cadfabric` đã làm.

### 4.12. Chất lượng dữ liệu — ưu tiên cao nhất (`datalake/quality/`)
**Nguyên tắc:** *ít mà đúng hơn nhiều mà bẩn.* Thu thập được phép **chậm**; không có chỉ tiêu số lượng theo ngày. Một bản ghi chỉ vào kho khi qua đủ cổng; nghi ngờ thì **loại**, không "sửa lén". Một nhãn sai trong bộ chuẩn làm hỏng mọi phép đo sau nó, nên bộ chuẩn nhỏ nhưng được kiểm tay còn quý hơn hàng nghìn bản ghi chưa kiểm.

**Ba hạng dữ liệu (không bao giờ trộn khi đánh giá):**
| Hạng | Điều kiện | Dùng để |
|---|---|---|
| **Gold** | Qua mọi cổng + **người kiểm tay từng bản ghi** (nhãn có 2 người độc lập đồng thuận hoặc đáp án giải tích) + **khóa phiên bản** | Đo precision/recall, sai số trải phẳng; **không** dùng để chỉnh ngưỡng |
| **Silver** | Qua cổng tự động G0–G5 + lấy mẫu kiểm tay theo lô | Hiệu chuẩn tham số, chỉnh ngưỡng (có tập dev riêng), huấn luyện nếu giấy phép cho phép |
| **Bronze** | Thô/chưa kiểm hoặc giấy phép hạn chế (vd. ABC) | Chỉ kiểm độ bền parser (crash/timeout/đơn vị); **cấm** làm nhãn |

**Các cổng bắt buộc (mỗi bản ghi; ghi lý do loại vào nhật ký):**
- **G0 Nguồn & giấy phép:** có trong `sources.yaml`, `allowed_use` đúng mục đích (§4.10).
- **G1 Hợp lệ hình học:** `BRepCheck_Analyzer` hợp lệ; là solid kín, thể tích > 0; không mặt suy biến; ghi lược đồ STEP (AP203/214/242); **đơn vị phát hiện và chuẩn hóa về mm**, kích thước nằm trong khoảng hợp lý; STEP sinh từ lưới tam giác (số mặt bất thường) bị loại. Nếu cần "chữa" hình học thì đánh dấu `healed=true` và hạ xuống Silver, không ghi đè im lặng.
- **G2 Khử trùng lặp & chống rò rỉ:** trùng chính xác (`sha256`) và gần trùng (chữ ký hình học: thể tích, diện tích, mô-men quán tính, biểu đồ loại mặt) bị gộp; **chia tập theo nhóm (họ chi tiết/nguồn), không chia ngẫu nhiên** để tập đánh giá không chứa biến thể của tập dev.
- **G3 Đúng phạm vi:** prismatic/tấm kim loại; loại bề mặt tự do, hữu cơ.
- **G4 Xác minh nhãn:**
  - *Dữ liệu sinh tham số:* nhãn lấy từ tham số bộ sinh **và** đo lại độc lập bằng hình học; lệch quá dung sai → loại bản ghi (không sửa nhãn).
  - *BenDFM:* kiểm chéo đáp án trải phẳng của họ với diện tích/thể tích (diện tích phẳng × t ≈ thể tích) và duyệt mẫu bằng tay trước khi nâng lên Gold.
  - *Dữ liệu xưởng thật:* **2 người kiểm độc lập** (kỹ sư + QA) trên mẫu; tính độ đồng thuận (Cohen's kappa) theo loại lỗi; bất đồng → người thứ ba phân xử, ghi mã lý do; loại nhãn kappa thấp thay vì dùng.
- **G5 Độ phủ & cân bằng:** ma trận độ dày × vật liệu × số uốn × loại đặc trưng × cỡ; báo ô trống; bắt buộc có **chi tiết sạch (không lỗi)** và ca *sát ngưỡng* (vd. vách 0,95/1,0/1,05 mm), vì ca dễ không đo được gì.
- **G6 Kiểm tay theo lô:** mỗi lô Silver lấy mẫu phân tầng để người xem; **tỉ lệ sai vượt ngưỡng → trả cả lô**. Ngưỡng và cỡ mẫu `[mục tiêu — chốt ở Sprint 1, không phải số đã đo]`.
- **G7 Dữ liệu thực tế xưởng (`JobActual`, `BendActual`):** khớp lệnh↔chi tiết bằng hash; kiểm đơn vị/ngoại lai/thiếu trường; đánh dấu làm lại/phế phẩm; **không đưa lệnh thiếu trường vào hiệu chuẩn**; chỉ hiệu chuẩn khi đủ mẫu và báo kèm khoảng tin cậy, không báo 1 con số trần.

**Quản lý phiên bản & tài liệu hóa:**
- Mỗi bản phát hành dữ liệu **bất biến**, có số phiên bản, `manifest` + hash toàn bộ; sửa bất kỳ nhãn nào = phiên bản mới + changelog.
- **Data card** đi kèm: nguồn, giấy phép, cách thu, cổng đã qua, số bị loại theo từng lý do, thiên lệch đã biết, phạm vi *không* áp dụng, mục đích dùng.
- Tập Gold: khóa, ghi log truy cập, chỉ làm mới bằng phiên bản mới; phát hiện và cấm ô nhiễm giữa dev/gold.

**Bộ kiểm PDF/bản vẽ cho `rfq_parser`:** chưa xác minh được nguồn bản vẽ kỹ thuật công khai có giấy phép phù hợp `[CẦN TÌM]`. Phương án an toàn: sinh bản vẽ từ `drawing.py` với **giá trị trường đã biết**, rồi làm xuống cấp có kiểm soát (mờ, nghiêng, nhiễu quét) để đo độ chính xác theo từng trường; ca thật chỉ lấy từ xưởng pilot theo thỏa thuận.

**Chỉ số chất lượng theo dõi (công bố trong data card):** tỉ lệ qua từng cổng và lý do loại, tỉ lệ trùng lặp, kappa theo loại lỗi, độ phủ ma trận G5, sai số nhãn phát hiện ở kiểm tay. Không đặt mục tiêu tuyệt đối vội — đo trước, rồi đặt ngưỡng.

**Kiểm thử chính hệ thống chất lượng (bắt buộc):** `tests/test_dataset_gates.py` chạy *kiểm thử đột biến*: cố tình bơm bản ghi hỏng (solid không kín, sai đơn vị ×25,4, bản sao gần giống ở tập khác, nhãn lệch tham số, lưới tam giác) và **khẳng định cổng phải loại**; cổng nào để lọt thì bị coi là lỗi.

**Nhịp độ:** lô nhỏ theo tuần, duyệt xong mới nhập; chấp nhận Gold v0.1 nhỏ (cỡ `[mục tiêu, chốt ở Sprint 1]`) kiểm tay kỹ trước khi mở rộng; **không** hạ cổng để đuổi tiến độ.

---

## 5. Cấu trúc Thư mục Dự án Mới (`cadfabric-onprem/`)

```text
cadfabric-onprem/
├── KE_HOACH_CADFABRIC_ONPREM.md
├── README.md
├── docs/
│   ├── ARCHITECTURE.md               # Kiến trúc dữ liệu DFM, Quoting & LAN Portal
│   ├── SALES_ONE_PAGER.md            # Tài liệu 2 trang gửi Giám đốc (chỉ dùng số đã đo)
│   └── LICENSING_AND_THIRD_PARTY.md  # Giấy phép Qwen, OCCT/LGPL, Blender/GPL, gateway; điều khoản phân phối
├── libraries/                        # 4 thư viện tra cứu trước khi thiết kế (§0.6c); mỗi cái có base/ + company/
│   ├── standard_parts/               # L1: linh kiện & chi tiết tiêu chuẩn (ISO/DIN/JIS) + thương mại
│   ├── templates/                    # L2: layer, kiểu nét, khung tên, dung sai chung, hồ sơ DXF
│   ├── verified_designs/             # L3: họ tham số & cụm lắp đã kiểm chứng/đã sản xuất
│   └── materials/                    # L4: vật liệu & thông số gia công (tiên nghiệm → hiệu chuẩn)
├── src/
│   └── cadfabric_onprem/
│       ├── __init__.py
│       ├── libs/                     # loader + lược đồ + tra cứu có cấu trúc + công cụ MCP lib_search/lib_get/lib_cutout/template_apply
│       ├── dfm_analyzer.py           # Phân tích B-Rep DFM, undercut, góc phay & ánh xạ face_id 3D
│       ├── flatten.py                # Trải phẳng kim loại tấm + bù uốn (§4.6c)
│       ├── bend_sim.py               # Khả thi chấn: va chạm dụng cụ, thứ tự chấn, thời gian chấn (§0.7e)
│       ├── drawing.py                # Bản vẽ 2D tự động (tái dùng HLR của cadfabric)
│       ├── flat_dxf.py               # DXF trải phẳng + lớp BEND_UP/BEND_DOWN
│       ├── bom_cost.py               # BOM + chi phí vật liệu/laser/chấn có nguồn từng số
│       ├── catalog/                  # Linh kiện thương mại tham số (PEM, đầu nối, nhôm định hình…)
│       ├── datalake/                 # Thu thập sự kiện, hiệu chuẩn, xuất ẩn danh opt-in (§4.9)
│       │   ├── ingest/               # Nạp dữ liệu công khai: sources.yaml, fetcher, provenance, cổng giấy phép (§4.10)
│       │   └── quality/              # Cổng G0–G7, khử trùng lặp, chia tập theo nhóm, data card, phiên bản bất biến (§4.12)
│       ├── quoting.py                # Engine tính giá theo máy/vật liệu/số lượng
│       ├── rfq_parser.py             # Đọc bản vẽ PDF/RFQ bằng Qwen local
│       ├── license_gate.py           # Xác thực Ed25519 offline & hardware lock
│       └── portal.py                 # Web LAN multi-user wrapper trên web.py
├── deploy/
│   ├── docker-compose.onprem.yml     # Stack khép kín: gateway + qwen + cadfabric + occt
│   └── install_appliance.sh          # Script cài 1-lệnh trên Ubuntu Server / USB offline
├── showcase/
│   ├── DEMO_SCRIPT.md                # Kịch bản thuyết trình & kiểm thử 15 phút
│   ├── gen_parts.py                  # Sinh STEP bằng CadQuery, lỗi gài theo tham số (ground truth)
│   ├── parts/                        # STEP đã sinh + ground_truth.json
│   └── run_showcase.py               # Script dựng sẵn toàn bộ dữ liệu demo sạch
└── tests/
    ├── test_dfm_analyzer.py
    ├── test_quoting.py
    ├── test_license_gate.py
    ├── test_flatten.py               # đáp án giải tích phôi phẳng
    ├── test_undercut.py
    ├── test_dataset_gates.py         # kiểm thử đột biến: bơm bản ghi hỏng, cổng phải loại
    ├── test_license_gate_ingest.py   # từ chối dùng dữ liệu ngoài allowed_use
    ├── test_datalake_privacy.py      # không ghi hình học/tên khách khi tắt; export ẩn danh
    ├── golden/                       # bộ chuẩn precision/recall/sai số báo giá
    ├── test_faceid_mapping.py        # face_id của DFM == fid mesh viewer
    └── test_egress_blocked.py        # chạy kịch bản khi egress bị chặn
```

---

## 6. Lộ trình Triển khai 12 Tuần (4 Sprint × 3 Tuần)

> **Thay thế bởi lộ trình v2.1 tập trung ba trụ cột (§6.0).** Bảng 4 Sprint cũ bên dưới chỉ còn là tham khảo cho phần *hoãn lại* (§0.8.6).

### 6.0. Lộ trình v2.1 (ưu tiên hiện hành)
| Giai đoạn | Trọng tâm | Đầu ra | Cổng nghiệm thu |
|---|---|---|---|
| **GĐ0 (Tuần 1–2)** | Xác minh nền: giấy phép, cổng dữ liệu, spike trải phẳng, `fid`, **rulebook v0 có nguồn**, **khung catalog + 3 mã mẫu xác minh kép** | §11.4 (T0.1–T0.13) | 5 cổng §10 + catalog mẫu qua kiểm đột biến |
| **S1 (Tuần 3–5)** | **B+C lõi tấm:** DFM tấm theo rulebook, `flatten`, `flat_dxf` + bộ kiểm hợp lệ + 2–3 hồ sơ xuất | Gold v0.1→v0.2, DXF hợp lệ | precision/recall theo từng quy tắc đo được; DXF qua kiểm hợp lệ; sai lệch trải phẳng vs đáp án theo ngưỡng đặt trước |
| **S2 (Tuần 6–8)** | **A+C:** catalog ~30 mã (PEM, đầu nối, gioăng) nối vào DFM; **bản vẽ 2D tự động**; **BOM + chi phí có nguồn**; gói ZIP tái lập; **RFQ Copilot tối giản (§0.7c): email/PDF/Excel → trường trích + thư nháp, người duyệt** Sản phẩm tham chiếu #1, #2 | Cổng Shop-Ready §0.8.1 xanh trên 2 sản phẩm; kỹ sư duyệt bản in/DXF |
| **S3 (Tuần 9–11)** | **B mở rộng + đồ gá:** DFM phay (vách mỏng, undercut, góc phay); đồ gá §0.7; hiệu chuẩn bằng dữ liệu xưởng | Sản phẩm tham chiếu #3 | 3/3 sản phẩm tham chiếu xanh; spike đồ gá theo ngưỡng §0.7 |
| **S4 (Tuần 12+)** | Chỉ khi S1–S3 đạt: mở các mục hoãn (§0.8.6) theo thứ tự giá trị | — | — |

### 6.0b. Bảng 4 Sprint cũ (tham khảo)

**Giả định nguồn lực:** 1 kỹ sư chính toàn thời gian + hỗ trợ hạ tầng GPU; ít hơn thì kéo dài ~1,5×. Cộng **buffer 20%** cho OCCT khó đoán.

**Song song Tuần 1–2 (không cần mã):** chuẩn bị *bộ trình diễn mang đi* và lời mời "mang 3 chi tiết khó nhất tới chạy thử"; chạy thử tại xưởng bằng file của họ (ẩn danh khi lưu) — xem đó là nguồn tập kiểm thử thật. **Không** phỏng vấn nhu cầu.

### 6.1. Cách đo KPI (áp cho Sprint 1)
- **Ground truth (hạng Gold/Silver, §4.12):** `gen_parts.py` sinh ≥30 chi tiết CadQuery với lỗi gài theo tham số (độ dày vách, R góc hốc, Ø/sâu lỗ…) kèm `ground_truth.json`, cộng ≥5 chi tiết thật từ pilot nếu có.
- Báo cáo **precision & recall riêng theo từng loại lỗi** + tỉ lệ cảnh báo giả trên chi tiết *không* có lỗi. Mục tiêu ban đầu: recall ≥90%, precision ≥85% `[mục tiêu, chưa đạt]`.
- Thời gian phân tích đo p50/p95 trên máy mục tiêu, không phải máy dev.

| Giai đoạn | Mục tiêu trọng tâm | Sản phẩm đầu ra (Deliverables) | Tiêu chí nghiệm thu (KPI) |
|---|---|---|---|
| **Sprint 1 (Tuần 1–3)** | **Mũi nhọn kim loại tấm:** DFM tấm + **trải phẳng (spike go/no-go tuần 1)** + `datalake` khung sự kiện + S1-T0 (`fid`) | `flatten.py`, `flat_dxf.py`, DFM tấm, `gen_parts.py` + ground truth ≥30 chi tiết, schema `datalake`, hợp đồng pilot đổi dữ liệu | Phôi phẳng sai lệch ≤ ngưỡng đặt ở spike so với đáp án giải tích `[mục tiêu]`; recall ≥90%/precision ≥85% (§6.1); p95 `< 5 giây`. **GATE:** spike thất bại → thu hẹp phạm vi tấm đơn giản |
| **Sprint 2 (Tuần 4–6)** | **DFM phay CNC** (thành mỏng, undercut, góc phay) + **3D viewer highlight** + **bản vẽ 2D + BOM chi phí** + **catalog 30 mã** + RFQ Copilot | `dfm_analyzer.py` CNC, `drawing.py`, `bom_cost.py`, `catalog/`, `rfq_parser.py`, PDF báo giá | Bấm cảnh báo → camera tới đúng mặt; bản vẽ & DXF mở được trên phần mềm của pilot; trích xuất PDF đo độ chính xác theo trường qua `FieldFeedback` |
| **Sprint 3 (Tuần 7–9)** | **Multi-User LAN Portal**, RBAC & License Offline; **vòng hiệu chuẩn dữ liệu** | `portal.py`, `license_gate.py`, bảng giá máy, Audit từ bộ đếm firewall (§3.4), `datalake` calibration + chỉ số sai số báo giá | 10 phiên đồng thời đo ở tải thật; `test_egress_blocked` pass; mỗi vai trò có test cho/cấm; sai số báo giá đo được trên dữ liệu pilot (báo cáo, không cần đạt). **GATE:** ≥2 LOI pilot |
| **Sprint 4 (Tuần 10–12)** | **Đóng gói Air-Gapped Appliance** & **Pilot Nhà máy** | `docker-compose.onprem.yml` (images `docker save`), USB offline kèm trọng số model, Showcase + video | Cài mới từ USB trên máy sạch không Internet: đo thời gian thật (mục tiêu `< 20 phút` — phụ thuộc chép hàng chục GB model, **chưa đo**); chạy thử 1–2 xưởng; báo cáo sai số báo giá vs thực tế |

---

## 7. Kế hoạch SHOWCASE

> **Điều kiện tiên quyết cho mọi demo:** chỉ trình chiếu kết quả đã **tự chạy lại và đạt thật**. Các số `6/6`, `14/14`, `42.3 mm^3`, `gap=1.00mm`, "15 giây" bên dưới là *kịch bản minh họa*; thay bằng số đo thật. `RobotArm6DOF`/`SmartSensorBox` phải được dựng lại (hiện không có trong repo) hoặc thay bằng dự án có thật. Không đưa số bịa vào video/one-pager.
 Ấn tượng ("Chốt đơn trong 15 phút")

> **Nguyên tắc vàng khi demo cho Chủ xưởng & Giám đốc Kỹ thuật:** Không nói nhiều về kiến trúc AI hay thuật ngữ mô hình ngôn ngữ. Hãy để họ **tự tay rút dây mạng LAN ra khỏi Internet** và nhìn thấy **báo giá + lỗi gia công + mô hình 3D thật hiện lên sau 15 giây**.

### 7.1. Bốn Kịch bản Demo Live Đắt giá nhất (Showstopper Demos)

> **Điều chỉnh theo mũi nhọn v1.2:** kịch bản chủ lực đầu tiên là **vỏ/giá kim loại tấm → DXF trải phẳng + vạch chấn + báo giá** (thả file, xem lỗi, xuất gói ZIP). Kịch bản 1 dưới đây (CNC) trở thành kịch bản thứ hai, chỉ trình chiếu sau Sprint 2.

#### Kịch bản 1 — *"Rút dây mạng: Soi 4 lỗi DFM & Ra Báo giá CNC trong 15 giây"* *(Mũi nhọn chốt Sale)*
- **Bối cảnh:** Lấy 1 file `STEP` cụm giá đỡ nhôm CNC thực tế được gài sẵn 4 lỗi kinh điển: (1) vách thành mỏng `0.6 mm`, (2) góc hốc vuông `R0.4 mm` dao `Ø6` không vào được, (3) lỗ `Ø3.0` sâu `28 mm` (`L/D = 9.3`), và (4) 1 lỗ ren sát mép ngoài có nguy cơ rách thành.
- **Thao tác demo trực tiếp:**
  1. Mời khách hàng **tự tay tắt Wi-Fi / rút cáp mạng ra khỏi Internet** (chỉ giữ mạng LAN nội bộ).
  2. Kéo thả file `STEP` + bản vẽ `PDF` đính kèm vào giao diện Web LAN.
  3. **Sau ~10–15 giây:**
     - Mô hình 3D hiện lên với **4 vùng lỗi được tô đỏ/vàng nhấp nháy ngay trên bề mặt chi tiết**; bấm từng dòng cảnh báo → camera 3D tự bay tới soi cận cảnh đúng lỗ sâu / góc hốc đó.
     - Bên cạnh là **Bảng dự toán chi phí phôi + giờ máy + số lần gá** cho lô `1 / 10 / 50 / 100` chiếc theo đúng bảng giá của xưởng, kèm nút tải **PDF Báo giá + Báo cáo DFM** mang thương hiệu nhà máy.
- **Thông điệp chốt:** *"Bình thường kỹ sư và sale mất nửa ngày để làm việc này và vẫn có thể sót 1 góc phay R0.4. Máy của anh chị làm trong 15 giây, không một byte dữ liệu nào rời khỏi nhà xưởng."*

#### Kịch bản 2 — *"Bắt lỗi va chạm cụm 58 chi tiết trước khi phay phôi thật"* *(Khẳng định năng lực Kỹ thuật B-Rep)*
- **Bối cảnh:** Dùng chính bộ dự án **Cánh tay Robot 6 bậc tự do (`RobotArm6DOF` — 58 chi tiết)** đã kiểm chứng trong `cadfabric`.
- **Thao tác demo:**
  1. Cho xem cụm Robot 6-DOF hoàn chỉnh đạt **6/6 B-Rep Audit PASS** + trình mô phỏng chuyển động gắp thả mượt trong trình duyệt.
  2. Cố tình dịch 1 chi tiết sai đi `1 mm` hoặc tháo rời 1 thanh dẫn hướng để nó "lơ lửng giả tạo".
  3. Chạy nút **Assembly Audit**: hệ thống ngay lập tức bắt chính xác **cặp chi tiết đâm xuyên (`42.3 mm^3`)** hoặc **chi tiết lơ lửng (`gap=1.00mm`)** chỉ trong vài giây.
- **Thông điệp chốt:** *"AI bình thường chỉ vẽ đẹp mắt chứ không đo được dung sai lắp ghép. CadFabric dùng hạt nhân hình học OpenCASCADE kiểm từng `0.05 mm` trước khi xưởng cắt phôi."*

#### Kịch bản 3 — *"Từ PCB STEP → Tự sinh Vỏ hộp Snap-Fit + Xuất DXF/3MF + Render Studio với 0 USD Cloud"* *(Khẳng định tự động hóa thiết kế)*
- **Bối cảnh:** Dùng kịch bản **SmartSensorBox** (`PCB_MAIN` 96×62 mm + tản nhiệt + cổng USB-C + gioăng silicone).
- **Thao tác demo:**
  1. Đặt đề bài tự nhiên bằng tiếng Việt: tạo vỏ hộp gài `snap_fit`, chừa cửa sổ USB-C, 4 trụ M3 và khe gió tản nhiệt cho bo mạch.
  2. Hệ thống tự nạp đúng skill `dfm-plastic-enclosure` & `electromechanical-packaging`, dùng **Qwen local (chi phí \$0.00 USD)** sinh toàn bộ chi tiết qua Docker OpenCASCADE, đạt **14/14 check PASS** và **6/6 Audit PASS**.
  3. Bấm xuất ngay tại chỗ **STEP + DXF + 3MF (đem đi in 3D test ngay trong xưởng)** + **ảnh render Cycles AgX chuẩn studio** để gửi cho khách duyệt mẫu trong ngày.

#### Kịch bản 4 — *"Đóng gói Kinh nghiệm Kỹ sư Trưởng thành Skill Nội bộ + Chứng minh 0-Byte Egress"* *(Khẳng định tính làm chủ dài hạn)*
- **Thao tác demo:**
  1. Mở tab **Skill** cho thấy bộ **16 Standard Skills** sạch sẽ; mở thêm 1 quy chuẩn mẫu riêng của xưởng (ví dụ: quy chuẩn đồ gá/dung sai của khách Nhật) cho hệ thống dùng ngay lập tức.
  2. Mở bảng **Security & Network Audit** hiển thị log trực tiếp: toàn bộ phiên dựng CAD, DFM, đọc PDF chạy tại IP LAN nội bộ — `External Cloud Calls: 0`, `Data Egress: 0 bytes`.

### 7.2. Kịch bản Video Showcase 90 giây (Dùng gửi Zalo / Email / LinkedIn / Website)
- **00:00 – 00:12 (Nỗi đau):** Cảnh kỹ sư mở hàng tá email RFQ + file STEP, đồng hồ quay nhanh mất 2 ngày báo giá, chèn chữ: *"Cấm đẩy file NDA lên Cloud. Báo giá chậm = mất đơn."*
- **00:12 – 00:35 (Cú "Rút dây mạng" & Kịch bản 1):** Cận cảnh rút cáp mạng / bật chế độ Offline → kéo thả file STEP → tô đỏ 4 lỗi DFM trên mô hình 3D → xuất PDF Báo giá lô 50 chiếc trong 15 giây.
- **00:35 – 00:55 (Kịch bản 2 & 3):** Xoay 3D cụm Cánh tay Robot 58 chi tiết (`6/6 Audit PASS`) + tự sinh vỏ hộp điện tử `SmartSensorBox` từ mô tả + ảnh render studio Cycles sắc nét.
- **00:55 – 01:15 (Chỉ số thực tế):** Hiện bảng đối chiếu: **Chi phí Cloud AI: \$0** · **Kiểm toán B-Rep: 6 cổng tự động** · **Rút ngắn thời gian báo giá & kiểm DFM: 85–90%**.
- **01:15 – 01:30 (CTA):** Hiện hình ảnh máy **AI CAD Box On-Premise** đặt ngay tại phòng kỹ thuật + lời mời **"Mang 3 file STEP khó nhất của xưởng bạn đến chạy thử tại chỗ trong 15 phút."**

### 7.3. Bộ "Demo Kit" chuẩn mang đi gặp khách hàng B2B
1. **Máy chủ Demo di động (hoặc kết nối VPN về trạm GPU tại văn phòng)** chạy sẵn `cadfabric-onprem` ở chế độ `Airplane / Air-Gapped`.
2. **Thư mục `showcase/parts/`** chứa sẵn 5 file STEP mẫu sạch đẹp cho 4 ngành:
   - Nhôm phay CNC nhiều hốc & lỗ sâu (bắt lỗi DFM).
   - Khay kim loại tấm có tai uốn & lỗ PEM (kiểm khoảng cách lỗ tới mép uốn + xuất DXF).
   - Vỏ nhựa `SmartSensorBox` (`snap_fit` + PCB + BOM `fabricated`/`purchased`).
   - Cụm lắp ghép Robot 6-DOF 58 chi tiết (`6/6 Audit PASS` + video chuyển động).
3. **1 hộp mẫu in 3D thật từ file `.3mf` của `SmartSensorBox`** cầm tận tay cho khách sờ thử độ khít ngàm gài và cổng USB-C.
4. **Phiếu đối chiếu ROI 1 trang** điền sẵn số RFQ/tháng của chính xưởng khách hàng.

### 7.4. Bảng chỉ số đo lường hiệu quả Showcase (Before vs After)

| Chỉ số vận hành tại xưởng | Quy trình truyền thống | Với `cadfabric-onprem` |
|---|---|---|
| **Thời gian soi DFM + lên báo giá 1 RFQ** | `[ĐO ở pilot]` | `[ĐO ở pilot]` (mục tiêu < 2 phút) |
| **Rủi ro lộ file STEP / NDA lên Internet** | Phụ thuộc kỷ luật nhân viên | Chặn ở tầng mạng trên Appliance có firewall deny-egress (§3.4) |
| **Phí token AI Cloud hàng tháng** | Tăng theo mức dùng | **\$0 phí token** (còn điện + khấu hao GPU) |
| **Tỷ lệ bỏ sót giao thoa cụm nhiều chi tiết** | Phụ thuộc mắt thường kỹ sư | **Chặn cứng bằng B-Rep Audit 6 cổng** |

---

## 8. Rủi ro Trọng yếu & Biện pháp Giảm thiểu

1. **Rủi ro #1: Thuật toán DFM đo sai hoặc chậm trên file STEP quá lớn (> 200 mặt / cụm nhiều chi tiết).**
   - *Giải pháp:* Chỉ chạy kiểm toán DFM chi tiết ở cấp từng Solid riêng biệt bằng BVH/AABB lọc trước trong OpenCASCADE, áp dụng timeout & trả kết quả theo từng mức ưu tiên (`bounding stock + holes` trước `< 2 giây`, `thin-wall raycast` sau).
2. **Rủi ro #2: Model Qwen local đọc sai dung sai bản vẽ PDF scan mờ.**
   - *Giải pháp:* Luôn tách **dữ liệu đo chắc chắn từ OpenCASCADE** (hình học, lỗ, thể tích) khỏi **dữ liệu gợi ý từ PDF** (đánh dấu màu vàng để Sale xác nhận 1 click trước khi bấm xuất PDF báo giá).
3. **Rủi ro #3: Khách ngại mua vì phần cứng GPU đắt.**
   - *Giải pháp:* Hai cấu hình: **(a) DFM + Quoting + Audit chỉ cần CPU** (không cần LLM — giá trị lõi, nên là cấu hình mặc định); **(b) thêm GPU** cho đọc RFQ/PDF + sinh CAD. Model nào chạy đủ tốt trên 1 GPU 16 GB là **`[CẦN ĐO]`** — kinh nghiệm AICF cho thấy 27B cần nhiều VRAM và ctx bị giới hạn; phải benchmark model nhỏ hơn trước khi chốt BOM phần cứng và giá.
4. **Rủi ro #4: Pháp lý/giấy phép khi đóng gói bán.** Kiểm giấy phép trọng số Qwen cho phân phối thương mại, OCCT (LGPL), Blender (GPL), `site-gateway`; ghi vào `docs/LICENSING_AND_THIRD_PARTY.md` trước khi bán bất kỳ gói nào.
5. **Rủi ro #5: Phụ thuộc "cố vấn" cloud.** Chế độ `mech` của `cadfabric` dùng cố vấn (vd. Claude CLI) — **mâu thuẫn Air-Gapped**. Bản on-prem phải chạy với cố vấn = Qwen local hoặc tắt; đo mức giảm chất lượng (pilot mech trước: Qwen đơn lẻ 0/3 bài CAD khó) và **không hứa** dựng CAD phức tạp offline. Hứa chắc chỉ DFM/Quoting/Audit (không cần LLM).
6. **Rủi ro #6: Trải phẳng không ổn định trên hình học thật** (hem, louvre, cong phức tạp) → spike go/no-go, giới hạn phạm vi, trả `not_flattenable` thay vì đoán.
7. **Rủi ro #7: Dữ liệu** — pilot ít/thiên lệch, nhãn nhiễu, lo ngại NDA làm xưởng từ chối chia sẻ → mặc định cục bộ, opt-in, ẩn danh kiểm duyệt được, hợp đồng rõ; nếu không có dữ liệu thật thì **mọi tuyên bố độ chính xác báo giá bị cấm** trong tài liệu bán hàng.
8. **Rủi ro #8c: Nhãn/dữ liệu bẩn** làm mọi số đo sai mà không ai biết → hạng Gold/Silver/Bronze, cổng G0–G7, 2 người kiểm, kiểm thử đột biến, phiên bản bất biến (§4.12).
8. **Rủi ro #8b: Dữ liệu công khai** — giấy phép lẫn (ABC/Fusion), cấm cào (GrabCAD/Misumi), synthetic≠thực tế (§4.10) → sổ nguồn, cổng CI, không gói tầng B/C.
8. **Rủi ro #8: Giấy phép catalog hãng** (§4.8) → chỉ số liệu kích thước + hình học tự sinh.
9. **Rủi ro #9: Thị trường.** Nhu cầu/giá chưa kiểm chứng; giảm bằng việc **đưa bản chạy thật cho xưởng dùng thử bằng file của họ** và quan sát hành vi (không khảo sát), cùng gate LOI ở Sprint 3.

---

## 9. Bước Hành động Ngay cho Sprint 1 (Tuần 1) — theo mũi nhọn kim loại tấm

**Song song, không cần mã:** (a) mời ≥3 xưởng kim loại tấm/CNC tới chạy thử 15 phút bằng file của họ (không phỏng vấn); (b) xin 5–10 file STEP/PDF thật ẩn danh + 20–50 lệnh lịch sử (STEP, báo giá, giờ máy thực); (c) soạn hợp đồng pilot đổi dữ liệu + NDA; (d) kiểm giấy phép Qwen/OCCT/Blender/gateway và điều khoản catalog hãng.

**Thứ tự kỹ thuật:**
0b. **Dựng cổng chất lượng G0–G6 + `test_dataset_gates.py` (đột biến) TRƯỚC khi nhập bất kỳ dữ liệu nào; phát hành Gold v0.1 nhỏ, kiểm tay từng bản ghi, kèm data card.**
0a. **Dựng `sources.yaml` + bộ tải + cổng giấy phép; tải NIST PMI và BenDFM; lấy mẫu ABC nội bộ đo tỉ lệ đọc/timeout (§4.10).**
0. **S1-T0:** chốt cách thêm `fid` vào `stepmesh` (patch upstream vs wrapper); cài `cadfabric` làm dependency từ wheel `dist/cadfabric-0.18.0-py3-none-any.whl`; kiểm `import OCP` trong venv dự án; viết `test_faceid_mapping.py` trước.
1. **Spike trải phẳng (go/no-go, hết tuần 1):** 3 chi tiết (chữ L, U, hộp 4 cánh) cộng một mẫu từ BenDFM (đáp án trải phẳng có sẵn, sau khi đọc giấy phép) → `flatten` → so đáp án; đồng thời đánh giá chất lượng DXF/HLR có sẵn trong `mech/exporters.py` và chốt phần tái dùng.
2. `showcase/gen_parts.py` (CadQuery, lỗi gài theo tham số) → ≥30 chi tiết + `ground_truth.json`; `tests/test_dfm_analyzer.py` đo precision/recall (§6.1).
3. `dfm_analyzer.py` phần tấm (độ dày, bán kính uốn, lỗ-gần-uốn) rồi `flat_dxf.py`.
4. Khung `datalake` (schema sự kiện, ghi cục bộ, test riêng tư) — đặt vào từ đầu để mọi tính năng sau ghi được phản hồi.
5. `quoting.py` + `bom_cost.py` bản đầu (mô hình cắt laser + chấn), mỗi con số ghi nguồn.
6. CNC (thành mỏng, undercut, góc phay) bắt đầu Sprint 2.

## 10. Tiêu chí "sẵn sàng triển khai" (Definition of Ready) và các quyết định còn mở

**Cổng ra Giai đoạn 0 (đạt hết mới khóa Sprint 1–4):**
1. Spike trải phẳng: sai lệch phôi phẳng so với đáp án nằm trong ngưỡng đã đặt trước khi chạy (ghi ngưỡng *trước*), hoặc quyết định thu hẹp phạm vi.
2. Parser đọc được mẫu ABC với tỉ lệ thành công/timeout đã đo; `fid` khớp mesh (test pass).
3. Cổng chất lượng G0–G6 qua kiểm thử đột biến; Gold v0.1 phát hành kèm data card.
4. Giấy phép: đã đọc nguyên văn BenDFM/Zenodo, Fusion, Onshape, PEM; kết luận ghi trong `LICENSING_AND_THIRD_PARTY.md`.
5. ≥3 xưởng đã chạy thử bằng file của chính họ; có ít nhất 1 tín hiệu **hành vi** cam kết (mang thêm file, hẹn chạy lại, hoặc đồng ý pilot đổi dữ liệu) — hoặc quyết định đổi chiến lược.

**Quyết định cần chủ dự án chốt trước khi viết mã:**
1. Mũi nhọn v1 = kim loại tấm (đề xuất) hay phay CNC.
2. Ai làm (số người, thời gian) — lộ trình 12 tuần giả định 1 kỹ sư toàn thời gian.
3. Có ít nhất 1 xưởng pilot cam kết chưa; nếu chưa, ai tìm và bằng kênh nào.
4. Patch `stepmesh` ở upstream `cadfabric` hay đóng gói wrapper riêng.
5. Phần cứng Appliance mục tiêu (để benchmark model và chốt giá) — hiện chưa đo.

**Chưa kiểm chứng (phải đo, không được coi là đã biết):** khả thi trải phẳng trên OCP; độ chính xác DFM; sai số giờ máy/báo giá; model nào chạy đủ tốt trên 1 GPU 16 GB; thời gian cài từ USB; giấy phép phân phối; nhu cầu và giá thị trường.

---

## Phụ lục — Nguồn đã tra cứu (2026-12-02; một số chỉ đọc đoạn trích, cần đọc nguyên văn trước khi dựa vào)
- ABC dataset: https://deep-geometry.github.io/abc-dataset · https://archive.nyu.edu/handle/2451/43778
- Fusion 360 Gallery: https://www.github.com/AutodeskAILab/Fusion360GalleryDataset
- NIST PMI test models: https://www.nist.gov/el/systems-integration-division-73400/mbe-pmi-validation-and-conformance-testing/download-free-cad
- BenDFM (tấm uốn, 20.000 chi tiết tổng hợp): https://arxiv.org/abs/2603.13102
- K-factor / bù uốn: https://help.solidworks.com/2022/English/SolidWorks/sldworks/c_K_Factor.htm · https://users.metu.edu.tr/sonmez/MECH%20114/Sheet%20Metal%20Work.pdf · https://thefabricator.com/thefabricator/article/bending/calculating-k-factors-for-the-press-brake
- Điều khoản CAD Misumi: https://us.misumi-ec.com/us/incadlibrary/detail/000024.html
- GrabCAD: https://grabcad.com/terms · https://blog.grabcad.com/blog/2013/07/03/almost-as-cool-as-3d-models-terms-of-service-update/
- Onshape: https://www.onshape.com/legal/terms-of-use
- Tốc độ cắt/lượng ăn dao: Machinery's Handbook 31st ed.; https://web.mae.ufl.edu/designlab/Advanced%20Manufacturing/Speeds%20and%20Feeds/Speeds%20and%20Feeds.htm


---

## 11. HỢP ĐỒNG BÀN GIAO CHO AGENT TRIỂN KHAI (v2.0 — đã chốt)

> Agent đọc **mục này trước**, rồi §0 → §0.5 → §0.6 → §0.7 → §4.12. Thứ tự ưu tiên khi mâu thuẫn: **§11 > §0.x > phần còn lại**. Nếu một giả định trong tài liệu sai khi gặp mã thật, **báo cáo và sửa tài liệu**, đừng làm theo mù quáng.

### 11.1. Bối cảnh & đường dẫn
- Dự án mới: `/mnt/2d4726e7-046b-47c7-b9a9-d2a9cc0cfc8d/Work/AIComputeFabric/cadfabric-onprem/` (nhánh `feat/cadfabric-mech-mode`; hiện chưa commit tài liệu).
- Lõi **chỉ đọc, không sửa** ở giai đoạn 0: `ai-compute-fabric/tools/cad-fabric/` (`src/cadfabric/stepmesh.py`, `mech/exporters.py`, `mech/assembly_audit.py`, `static/viewer3d.js`, wheel `dist/cadfabric-0.18.0-py3-none-any.whl`, venv `.venv` có `cadquery`/`OCP`). Docker có sẵn trên máy.
- **Không đụng** `ai-compute-fabric/apps/site-gateway/*.go` (đang có thay đổi chưa commit của việc khác; khi commit, không gộp các file đó).

### 11.2. Quyết định đã khóa (không hỏi lại)
| # | Quyết định |
|---|---|
| D1 | Mũi nhọn v1 = **kim loại tấm** (§0.6); đồ gá tự thiết kế = mũi nhọn thứ hai (§0.7), **chỉ mở sau cổng cửa 1**. CNC = Sprint 2, chỉ nếu pilot cần. |
| D2 | Chất lượng dữ liệu > số lượng (§4.12). Không hạ cổng để đuổi tiến độ. |
| D3 | `face_id`/`fid`: làm **wrapper trong `cadfabric-onprem`** (không sửa upstream); chỉ đề xuất patch upstream sau khi chạy được và có test. |
| D4 | Phần cứng chưa chốt: mặc định cấu hình **CPU-only** cho DFM/trải phẳng/báo giá; LLM là tùy chọn. Benchmark model trên máy dev hiện có, **chưa** chốt BOM/giá. |
| D5 | Dữ liệu công khai chỉ theo tầng ở §4.10. **Cấm** cào GrabCAD, Misumi, và bất kỳ nguồn tầng C nào. |
| D6 | Chưa có xưởng pilot: các việc cần người (mời xưởng chạy thử, ký NDA, xin dữ liệu thật) **do chủ dự án làm**; agent chỉ chuẩn bị tài liệu/mẫu. |

### 11.3. Quy tắc làm việc bắt buộc
1. **Bằng chứng:** mọi con số phải ghi *đã đo* (kèm lệnh/tệp tái lập) hay *ước tính/giả định*. Không bịa, không ngoại suy; việc không làm được thì nói thẳng ngay từ đầu. Báo cáo bằng **tiếng Việt**.
2. **Kiểm thử đột biến** cho mọi cổng/bộ kiểm: bơm lỗi có chủ đích, khẳng định bộ kiểm bắt được.
3. **Không đưa dữ liệu khách/thông tin cá nhân** vào bất kỳ yêu cầu ra ngoài nào; `User-Agent` tải dữ liệu là chuỗi chung.
4. **Không push, không mở PR, không commit mã** khi chưa được chủ dự án duyệt. Dùng `kill <pid>`/`pkill -x`, **không** `pkill -f`. Không xóa/ghi đè khi chưa xem đích. Không giết ứng dụng của người dùng.
5. **Không làm lại việc đã xong:** dùng lại sản phẩm có sẵn và nói rõ cái gì làm lại và vì sao.
6. Phát hiện sai khác với tài liệu → **cập nhật tài liệu + ghi vào §0** (bảng rà soát), không im lặng bỏ qua.

### 11.4. Giai đoạn 0 (Tuần 1–2) — danh sách việc, thứ tự và nghiệm thu
| ID | Việc | Phụ thuộc | Sản phẩm | Nghiệm thu |
|---|---|---|---|---|
| T0.1 | Khởi tạo `pyproject`, venv, cài `cadfabric` từ wheel; kiểm `import OCP`, chạy `stepmesh` trên 1 STEP | — | môi trường tái lập + README chạy | lệnh tái lập ghi trong README, chạy sạch |
| T0.2 | `sources.yaml` + bộ tải + cổng giấy phép (§4.10) | T0.1 | `datalake/ingest/` + `test_license_gate_ingest.py` | nguồn thiếu giấy phép bị từ chối; nguồn tầng C bị chặn (đột biến) |
| T0.3 | **Đọc nguyên văn** giấy phép: BenDFM/Zenodo, Fusion 360 Gallery, Onshape, GrabCAD, PEM, Hiwin, Festo | — | `docs/LICENSING_AND_THIRD_PARTY.md`, cập nhật `sources.yaml` | mỗi nguồn có kết luận + trích dẫn + ngày; chỗ chưa đọc được ghi `CHƯA ĐỌC ĐƯỢC` |
| T0.4 | Cổng chất lượng G0–G6 (§4.12) + `test_dataset_gates.py` đột biến | T0.1 | `datalake/quality/` | mọi bản ghi hỏng bơm vào đều bị loại; báo cáo cổng nào lọt (nếu có) |
| T0.5 | Tải **NIST PMI** và **BenDFM bản con** (nếu T0.3 cho phép); chạy qua cổng | T0.2–T0.4 | tập Bronze/Silver có manifest + provenance | báo cáo số bản ghi qua/loại theo lý do |
| T0.6 | Lấy mẫu **ABC** (nội bộ, Bronze): đo tỉ lệ đọc STEP, thời gian p50/p95, timeout/crash, lỗi đơn vị | T0.1, T0.3 | báo cáo đo thật | số liệu kèm lệnh tái lập; không dùng làm nhãn |
| T0.7 | `fid` wrapper + `test_faceid_mapping.py` (D3) | T0.1 | wrapper + test | `face_ids` DFM khớp `fid` mesh trên ≥ tập mẫu; test đột biến (đổi thứ tự) phải đỏ |
| T0.8 | **Spike trải phẳng** (L, U, hộp 4 cánh + mẫu BenDFM): ghi **ngưỡng sai lệch TRƯỚC khi chạy** | T0.5 | `flatten.py` thử nghiệm + báo cáo | báo cáo go/no-go theo ngưỡng đã ghi trước; nếu no-go: thu hẹp phạm vi (§4.6c) |
| T0.9 | Đánh giá chất lượng DXF/HLR có sẵn trong `mech/exporters.py`; chốt phần tái dùng | T0.1 | ghi chú đánh giá + ví dụ đầu ra | mở được DXF bằng `ezdxf`; liệt kê lỗi thấy được |
| T0.10 | Gold v0.1 nhỏ (kiểm tay từng bản ghi) + data card; `gen_parts.py` bản đầu có ground truth | T0.4, T0.8 | `tests/golden/`, data card | qua mọi cổng; chủ dự án/ kỹ sư xác nhận mẫu bằng mắt |
| T0.11 | Chuẩn bị **bộ trình diễn mang đi** cho người: kịch bản chạy thử 15 phút bằng file của xưởng, lời mời "mang 3 chi tiết khó nhất", ví dụ đầu ra mẫu (DXF/BOM/báo cáo) từ dữ liệu tự sinh, **nhật ký hành vi** (file nào được mang, đầu ra nào được xuất/sửa/bỏ), mẫu NDA + pilot đổi dữ liệu (để luật sư duyệt). **KHÔNG** soạn bảng câu hỏi/khảo sát | T0.8, T0.10 | `docs/`, `showcase/` | chủ dự án dùng được ngay; không tự gửi cho ai; không có form hỏi nhu cầu |
| T0.12 | `rulebook.yaml` v0: ≥15 quy tắc tấm + ≥6 quy tắc phay, mỗi quy tắc có công thức, ngưỡng mặc định thận trọng, **nguồn** (URL + ngày), mức hard/rule/advice; ghi rõ chỗ các nguồn mâu thuẫn | T0.3 | `rulebook/` + test nạp/đánh giá | mọi quy tắc có nguồn; test đột biến: ngưỡng đổi → kết quả đổi |
| T0.13 | Khung `catalog/` + **3 mã mẫu** (ví dụ 1 đai ốc PEM, 1 cửa sổ đầu nối, 1 gioăng) từ tài liệu **chính hãng**, xác minh kép + đo lại bằng OCCT | T0.1, T0.3 | `catalog/` + test | mô hình đo lại khớp bảng trong dung sai; sửa số liệu thì test đỏ; mã nào chưa xác minh được thì **không vào** |
| T0.14 | Khung `libraries/` (L1–L4): lược đồ mỗi thư viện, loader `base/`+`company/`, trạng thái `draft/verified/produced`, kiểm nguồn bắt buộc | T0.1 | `src/cadfabric_onprem/libs/` + test | mục thiếu nguồn bị giữ ở `draft`; `company/` ghi đè `base/`; đột biến lược đồ → test đỏ |
| T0.15 | L1 v0: vít ISO 4762/7380/10642, đai ốc ISO 4032, long đền ISO 7089 cỡ M3–M8; sinh hình CadQuery; **đọc LICENSE `bd_warehouse`** trước khi dùng làm nguồn đối chiếu | T0.14, T0.3 | `libraries/standard_parts/base/` + test | mỗi kích thước có 2 nguồn; hình đo lại bằng OCCT khớp bảng; sửa số → test đỏ |
| T0.16 | L2 v0: bộ mẫu mặc định (layer, kiểu nét, khung tên, ISO 2768 mặc định) áp lên DXF xuất từ `mech/exporters.py` bằng `ezdxf`; nhận khung tên DXF của doanh nghiệp | T0.9, T0.14 | `libraries/templates/base/` + `template_apply` | DXF ra mở được bằng `ezdxf`, đủ layer/khung tên; khung tên điền tự động từ dự án |
| T0.17 | L4 v0: ~5 vật liệu tấm (đối chiếu mác/nguồn), thông số gia công gắn nhãn "chưa hiệu chuẩn" | T0.14 | `libraries/materials/base/` + test | mọi số có nguồn; khối lượng tính từ L4 khớp tính tay trên mẫu |
| T0.18 | Công cụ tra cứu cho agent (`lib_search`, `lib_get`, `lib_cutout`) + `hw.py` sinh từ L1; thử trên Qwen local với 10 yêu cầu mẫu | T0.15 | wrapper MCP + báo cáo đo | **0 kích thước linh kiện do LLM tự gõ**; ghi số lần chọn sai mã (đo thật, không ước) |

**Cổng ra Giai đoạn 0** = 5 điều kiện ở §10. Agent **dừng và báo cáo** khi hoàn tất T0.1–T0.11 hoặc khi một cổng trượt; không tự sang Sprint 1.

### 11.5. Việc agent KHÔNG được tự làm
Liên hệ xưởng/khách (kể cả khảo sát hay hỏi nhu cầu); ký/gửi thỏa thuận; cào bất kỳ nguồn tầng C; dùng dữ liệu ABC/Fusion để huấn luyện hay phân phối; hứa/ghi số liệu tiếp thị chưa đo; sửa `cadfabric` upstream; push/PR/commit khi chưa được duyệt.

### 11.6. Định dạng báo cáo cuối mỗi giai đoạn
(1) Việc đã làm + lệnh tái lập; (2) **số liệu đã đo** (bảng, ghi rõ máy/phiên bản) tách khỏi (3) **ước tính/giả định**; (4) cái không làm được và vì sao; (5) sai khác với kế hoạch + đã cập nhật chỗ nào; (6) đề xuất bước tiếp, chờ duyệt.
