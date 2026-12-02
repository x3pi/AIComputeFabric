# KẾ HOẠCH TRIỂN KHAI DỰ ÁN `CADFABRIC ON-PREMISE`
**Sản phẩm:** Trạm AI Kỹ thuật CAD, Phân tích DFM & Báo giá Tự động Chạy Nội Bộ (**Zero-Leak / Air-Gapped Factory Appliance**)  
**Phiên bản kế hoạch:** v1.0 · **Ngày lập:** 2026-12-02  
**Nền tảng kế thừa:** `cadfabric v0.18.0` (OpenCASCADE / `build123d 0.13` / `viewer3d.js` / Bộ 16 Standard Skills) + `AIComputeFabric` (`site-gateway` + Local Qwen Inference)

---

## 1. Tầm nhìn, Định vị Sản phẩm & Lợi thế Cạnh tranh

### 1.1. Bài toán thực tế khiến nhà máy sẵn sàng trả tiền lớn
Các xưởng gia công CNC, kim loại tấm, khuôn mẫu, và doanh nghiệp sản xuất xuất khẩu (FDI Nhật, Hàn, Âu, Mỹ; chuỗi cung ứng ô tô, y tế, quốc phòng, thiết bị công nghiệp) đang đối mặt với 3 nút thắt trực tiếp làm mất hợp đồng và tăng phế phẩm:

1. **Ràng buộc NDA & Bảo mật tuyệt đối (Cấm Cloud):** Bản vẽ 2D PDF, file 3D STEP, và BOM của khách hàng đều bị cấm đưa lên ChatGPT, Claude hay các nền tảng SaaS Cloud (như DigiFabster, Paperless Parts bản cloud, Zoo, AdamCAD).
2. **Nút thắt DFM & Báo giá chậm:** Mỗi ngày phòng báo giá nhận hàng chục RFQ gồm file STEP + PDF. Kỹ sư phải mở phần mềm CAD nặng để soi từng lỗi (thành quá mỏng, góc phay dao không tới, lỗ sâu quá tỷ lệ L/D, lỗ sát mép chấn tấm) rồi tính khối lượng phôi/giờ máy thủ công mất **1–2 ngày** → mất đơn vào tay đối thủ trả lời trong vài giờ.
3. **Lỗi lắp ghép & dựng đồ gá lặp đi lặp lại:** Kỹ sư mất hàng tuần để kiểm giao thoa cụm nhiều chi tiết, dựng vỏ hộp theo PCB, hoặc thiết kế đồ gá phay/hàn tùy biến cho từng mã hàng mới.

### 1.2. Định vị sản phẩm (`cadfabric-onprem`)
> **"Trạm AI Kỹ thuật Nội bộ — Cắm dây LAN là chạy, rút dây Internet vẫn kiểm DFM, báo giá, kiểm toán lắp ghép và dựng CAD 3D chính xác."**

Khác với các tool "text-to-3D" chỉ sinh hình minh họa, `cadfabric-onprem` kết hợp:
- **Hình học chính xác tuyệt đối bằng OpenCASCADE B-Rep** (đo đạc vật lý thật trên file STEP: thể tích, độ dày thành, bán kính góc lõm, lỗ khoan, va chạm 3D, hành trình trượt).
- **Trí tuệ AI chạy 100% trong mạng LAN** (Qwen local qua `site-gateway`) để đọc bản vẽ PDF/RFQ, tóm tắt lỗi DFM, và sinh mã CAD tham số `build123d` với **chi phí API cloud = \$0**.

### 1.3. So sánh định vị với đối thủ quốc tế

| Tiêu chí | Paperless Parts / DigiFabster (Cloud) | Zoo / AdamCAD (Cloud) | **CadFabric On-Premise** |
|---|---|---|---|
| **Triển khai & Bảo mật** | SaaS Cloud (Mỹ/Âu) | SaaS Cloud | **100% On-Premise / Air-Gapped LAN** |
| **Chi phí AI vận hành** | Tính ẩn vào phí gói cao (\$415–\$1.000+/tháng) | Thu theo seat/token cloud | **\$0 token cloud** (dùng GPU nội bộ + Qwen) |
| **Phân tích DFM B-Rep** | Có (mạnh ở báo giá gia công) | Không chuyên | **OpenCASCADE B-Rep + highlight trực tiếp trên 3D** |
| **Tự dựng CAD / Đồ gá / Vỏ** | Không (chỉ đọc & báo giá) | Có (chi tiết đơn lẻ) | **Cụm đa chi tiết + kiểm toán B-Rep 6 cổng + DXF/BOM** |
| **Tùy biến tiêu chuẩn nhà máy** | Quy tắc báo giá | Hạn chế | **Nạp tri thức nhà máy qua Skill chuẩn + `MATE_RULES`** |

---

## 2. Mô hình Kinh doanh, Gói Sản phẩm & Định giá On-Premise

### 2.1. Ba gói sản phẩm bán B2B

| Gói sản phẩm | Đối tượng khách hàng | Cấu thành bàn giao | Giá tham chiếu |
|---|---|---|---|
| **1. Software Appliance (BYO-GPU)** | Nhà máy đã có máy chủ GPU hoặc workstation RTX | Bộ cài Docker Compose Air-Gapped + `cadfabric-onprem` + `site-gateway` + license ký số offline (5–25 user LAN) | **\$3.600 – \$12.000 / năm** |
| **2. Turnkey "AI CAD Box"** *(Biên cao nhất)* | Chủ xưởng CNC/kim loại tấm không có đội IT AI | Máy trạm/server mini cài sẵn hệ điều hành, GPU, model Qwen tối ưu, OpenCASCADE & màn hình Web LAN — cắm điện là chạy | **\$12.000 – \$35.000 / bộ** *(năm đầu; gia hạn bảo trì 20%/năm)* |
| **3. Factory Knowledge Pack (Add-on)** | Doanh nghiệp muốn tự động hóa sản phẩm đặc thù | Đóng gói bảng giá máy/vật liệu, catalog linh kiện thương mại (`hw.py`), và bộ **Custom Skills** riêng của nhà máy | **\$2.500 – \$8.000 / gói triển khai** |

### 2.2. Bài toán ROI thuyết phục chủ xưởng trong 30 giây
- Một xưởng CNC 20 máy nhận ~150 RFQ/tháng; mỗi báo giá & soi lỗi DFM tốn trung bình **45 phút** công kỹ sư/sale → ~112 giờ/tháng.
- `cadfabric-onprem` rút xuống còn **5 phút/RFQ** (giảm ~90% thời gian), giảm tỷ lệ sót lỗi DFM/va chạm phải làm lại phôi.
- Chỉ cần tránh **1–2 lô phôi sai/năm** hoặc **chốt thêm 2 đơn hàng/tháng** nhờ báo giá trong 15 phút thay vì 2 ngày → khách hoàn vốn gói Phần mềm trong **2–4 tháng**.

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
3. **Bảo vệ bản quyền phần mềm (Offline Ed25519 License):**
   - Tập tin license ký số bằng khóa bí mật Ed25519 (chỉ khóa công khai nằm trong bản cài on-premise), ràng buộc theo hardware fingerprint máy chủ, số lượng user đồng thời (seat limit), danh sách module đã mua và ngày hết hạn.

---

## 4. Thiết kế Kỹ thuật Chi tiết 4 Module Cốt lõi

Dự án `cadfabric-onprem` giữ lõi CAD của `cadfabric v0.18.0` làm dependency sạch và phát triển 4 module mới trong `src/cadfabric_onprem/`:

### 4.1. `dfm_analyzer.py` — Bộ phân tích DFM hình học OpenCASCADE
Nhận đầu vào `assembly.step` (hoặc chi tiết đơn `.step`) + chọn công nghệ (`cnc_3axis`, `sheet_metal`, `fdm_print`, `injection_mold`):
1. **Kiểm tra thành mỏng (`thin_walls`):** Lấy mẫu pháp tuyến bề mặt đối diện (ray/projection distance giữa cặp face đối nghịch bằng `BRepExtrema` / `BRepIntCurveSurface_Inter`) → đánh dấu chính xác danh sách `face_id` vi phạm ngưỡng tối thiểu (ví dụ CNC Nhôm `< 1.0 mm`, In 3D `< 1.2 mm`).
2. **Nhận diện lỗ khoan & hốc sâu (`holes` & `pockets`):** Phân tích bề mặt trụ (`GeomAbs_Cylinder`) lõm: trích xuất đường kính `D`, chiều sâu `L`, tỷ lệ `L/D` (cảnh báo mũi khoan sâu `L/D > 4`), phát hiện lỗ bít/ren không chuẩn hoặc góc bo lõm đứng `R_fillet` quá nhỏ (`< 1.5 mm` gây kẹt dao phay CNC).
3. **Kiểm tra kim loại tấm (`sheet_metal`):** Xác định chiều dày tấm chuẩn `t`, các bán kính uốn `R_in < t`, và khoảng cách lỗ tới mép đường uốn (`< 2.5*t + R_in`).
4. **Tính đặc trưng gia công (`machining_metrics`):** Hộp bao phôi gốc (`stock_bbox_mm`), thể tích chi tiết (`part_vol_mm3`), thể tích vật liệu phải cắt bỏ (`removed_vol_mm3`), diện tích bề mặt, số hướng tiếp cận dao chính (số lần gá phôi ước tính).
5. **Xuất JSON kèm ánh xạ trực tiếp sang `viewer3d.js`:** Trả về `issues[]` gồm `severity` (`critical | warn | info`), `rule_id`, `message`, `face_ids[]`, `edge_ids[]`, `point_mm [x, y, z]`, để frontend tô sáng và phóng camera thẳng tới vị trí lỗi trên mô hình 3D.

### 4.2. `quoting.py` — Engine tính giá tự động theo cấu hình nhà máy
- Cho phép nhà máy cấu hình file `shop_rates.yaml` / giao diện Admin:
  - Đơn giá vật liệu (`Al 6061`, `SUS304`, `S45C`, `POM`, `ABS`, `Thép SS400`) theo kg + hệ số hao hụt phôi.
  - Đơn giá giờ máy (`Phay CNC 3 trục`, `Tiện CNC`, `Cắt Laser Fiber`, `Chấn CNC`, `In 3D FDM/SLA`).
  - Phí lập trình CAM / gá đặt cố định (`setup_fee`) + bảng giảm giá theo số lượng (`qty = 1, 10, 50, 100, 500`).
- Tự động tính **Chi phí phôi + Thời gian gia công ước tính + Chi phí hoàn thiện bề mặt (anodize, mạ, sơn)** → xuất bảng chi tiết minh bạch và **PDF Báo giá + Báo cáo DFM có logo riêng của nhà máy**.

### 4.3. `rfq_parser.py` — Trích xuất bản vẽ 2D PDF & RFQ bằng Qwen Local
- Nhận bản vẽ PDF/hình ảnh khách gửi kèm STEP.
- Dùng Qwen local + quy tắc regex kiểm chéo để trích xuất có cấu trúc: `material`, `surface_finish` (Anodize, Zinc, Powder Coat), `tightest_tolerance_mm`, `thread_callouts` (`M3`, `M6`, `G1/4`), `quantity`, `delivery_notes`.
- Tự động điền sẵn vào form Báo giá & cảnh báo ngay nếu bản vẽ đòi dung sai `< ±0.02 mm` nhưng gia công bằng phương pháp không phù hợp.

### 4.4. `license_gate.py` & `portal.py` — Quản trị Multi-User LAN & License Offline
- Xác thực đăng nhập theo phiên trong mạng LAN, phân quyền theo vai trò (Estimator / Engineer / QA / Admin), ghi nhật ký thao tác (`audit_log.jsonl`).
- Xác minh chữ ký Ed25519 offline của tệp `license.lic`, tự khóa tính năng hết hạn mà **không làm mất dữ liệu dự án** đang lưu của nhà máy.

---

## 5. Cấu trúc Thư mục Dự án Mới (`cadfabric-onprem/`)

```text
cadfabric-onprem/
├── KE_HOACH_CADFABRIC_ONPREM.md
├── README.md
├── docs/
│   ├── ARCHITECTURE.md               # Kiến trúc dữ liệu DFM, Quoting & LAN Portal
│   └── SALES_ONE_PAGER.md            # Tài liệu 2 trang gửi Giám đốc nhà máy
├── src/
│   └── cadfabric_onprem/
│       ├── __init__.py
│       ├── dfm_analyzer.py           # Phân tích B-Rep DFM & ánh xạ face_id 3D
│       ├── quoting.py                # Engine tính giá theo máy/vật liệu/số lượng
│       ├── rfq_parser.py             # Đọc bản vẽ PDF/RFQ bằng Qwen local
│       ├── license_gate.py           # Xác thực Ed25519 offline & hardware lock
│       └── portal.py                 # Web LAN multi-user wrapper trên web.py
├── deploy/
│   ├── docker-compose.onprem.yml     # Stack khép kín: gateway + qwen + cadfabric + occt
│   └── install_appliance.sh          # Script cài 1-lệnh trên Ubuntu Server / USB offline
├── showcase/
│   ├── DEMO_SCRIPT.md                # Kịch bản thuyết trình & kiểm thử 15 phút
│   ├── parts/                        # File STEP có chủ đích chứa lỗi DFM để demo
│   └── run_showcase.py               # Script dựng sẵn toàn bộ dữ liệu demo sạch
└── tests/
    ├── test_dfm_analyzer.py
    ├── test_quoting.py
    └── test_license_gate.py
```

---

## 6. Lộ trình Triển khai 12 Tuần (4 Sprint × 3 Tuần)

| Giai đoạn | Mục tiêu trọng tâm | Sản phẩm đầu ra (Deliverables) | Tiêu chí nghiệm thu (KPI) |
|---|---|---|---|
| **Sprint 1 (Tuần 1–3)** | Lõi **DFM B-Rep** & **Quoting Engine** | `dfm_analyzer.py`, `quoting.py`, bộ test chuẩn với 10 chi tiết CNC/tấm lỗi mẫu | Nhận diện đúng `>= 90%` lỗ, thành mỏng, góc phay nhỏ trên bộ 10 STEP mẫu; thời gian phân tích `< 5 giây/chi tiết` |
| **Sprint 2 (Tuần 4–6)** | **3D DFM Viewer** & **PDF RFQ Copilot** | Highlight face/edge lỗi trên `viewer3d.js`, `rfq_parser.py`, xuất PDF Báo giá + DFM đẹp | Bấm vào cảnh báo DFM → camera zoom đúng vị trí lỗi 3D; trích xuất đúng vật liệu/số lượng/ren từ bản vẽ PDF mẫu |
| **Sprint 3 (Tuần 7–9)** | **Multi-User LAN Portal**, RBAC & License Offline | `portal.py`, `license_gate.py`, quản lý bảng giá máy, Audit Log `0-byte internet` | Hỗ trợ đồng thời 10 phiên trình duyệt LAN không nghẽn; kiểm thử chặn kết nối ngoài 100% Pass |
| **Sprint 4 (Tuần 10–12)** | **Đóng gói Air-Gapped Appliance** & **Pilot Nhà máy** | `docker-compose.onprem.yml`, bộ cài USB offline, Bộ Showcase hoàn chỉnh + Video 90s | Cài đặt mới từ USB trên máy sạch không Internet trong `< 20 phút`; chạy thử tại 1–2 xưởng cơ khí thật |

---

## 7. Kế hoạch SHOWCASE Ấn tượng ("Chốt đơn trong 15 phút")

> **Nguyên tắc vàng khi demo cho Chủ xưởng & Giám đốc Kỹ thuật:** Không nói nhiều về kiến trúc AI hay thuật ngữ mô hình ngôn ngữ. Hãy để họ **tự tay rút dây mạng LAN ra khỏi Internet** và nhìn thấy **báo giá + lỗi gia công + mô hình 3D thật hiện lên sau 15 giây**.

### 7.1. Bốn Kịch bản Demo Live Đắt giá nhất (Showstopper Demos)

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
| **Thời gian soi DFM + lên báo giá 1 RFQ** | 30 – 90 phút / chi tiết | **< 2 phút** (máy quét ~15 giây) |
| **Rủi ro lộ file STEP / NDA lên Internet** | Cao nếu nhân viên dùng ChatGPT | **0% (Air-Gapped LAN 100%)** |
| **Chi phí thuê token AI Cloud hàng tháng** | Tăng theo số nhân sự & kích thước file | **\$0 / tháng** |
| **Tỷ lệ bỏ sót giao thoa cụm nhiều chi tiết** | Phụ thuộc mắt thường kỹ sư | **Chặn cứng bằng B-Rep Audit 6 cổng** |

---

## 8. Rủi ro Trọng yếu & Biện pháp Giảm thiểu

1. **Rủi ro #1: Thuật toán DFM đo sai hoặc chậm trên file STEP quá lớn (> 200 mặt / cụm nhiều chi tiết).**
   - *Giải pháp:* Chỉ chạy kiểm toán DFM chi tiết ở cấp từng Solid riêng biệt bằng BVH/AABB lọc trước trong OpenCASCADE, áp dụng timeout & trả kết quả theo từng mức ưu tiên (`bounding stock + holes` trước `< 2 giây`, `thin-wall raycast` sau).
2. **Rủi ro #2: Model Qwen local đọc sai dung sai bản vẽ PDF scan mờ.**
   - *Giải pháp:* Luôn tách **dữ liệu đo chắc chắn từ OpenCASCADE** (hình học, lỗ, thể tích) khỏi **dữ liệu gợi ý từ PDF** (đánh dấu màu vàng để Sale xác nhận 1 click trước khi bấm xuất PDF báo giá).
3. **Rủi ro #3: Khách ngại mua vì phần cứng GPU đắt.**
   - *Giải pháp:* Tối ưu 2 cấu hình: bản **DFM + Quoting + B-Rep Audit** chạy cực nhanh chỉ bằng CPU + 1 GPU phổ thông (RTX 4060 Ti 16GB / 3090 / 4090) cho mô hình Qwen quantized gọn, giữ tổng chi phí hộp máy hợp lý.

---

## 9. Bước Hành động Ngay cho Sprint 1 (Tuần 1)

1. Xây dựng `src/cadfabric_onprem/dfm_analyzer.py` chạy trực tiếp trên lõi Docker/OpenCASCADE của `cadfabric` để trích xuất: `stock_bbox`, `part_volume`, `removed_volume_pct`, `cylindrical_holes` (đường kính, chiều sâu, `L/D`), `min_concave_fillet_r`, và `thin_wall_faces` (kèm danh sách `face_idx` để `viewer3d.js` tô màu).
2. Xây dựng bộ **4 chi tiết STEP mẫu có chủ đích gài lỗi DFM** trong `showcase/parts/` và bộ test tự động `tests/test_dfm_analyzer.py`.
3. Xây dựng `src/cadfabric_onprem/quoting.py` nhận JSON từ `dfm_analyzer` + bảng giá YAML mẫu để xuất báo giá JSON/Markdown/PDF đầu tiên.

