# KẾ HOẠCH XÂY DỰNG ĐƯỜNG ỐNG THIẾT KẾ KIẾN TRÚC & BIM (`cadfabric arch`) TRONG HỆ SINH THÁI `CADFABRIC`

**Ngày lập:** 2026-12-06  
**Phiên bản đề xuất:** v1.1 (Bổ sung nghiên cứu các nền tảng Generative BIM, OpenBIM & nghiên cứu học thuật 2024–2026 trên thế giới)  
**Nền tảng tích hợp:** `cadfabric v0.19.7` (`ai-compute-fabric/tools/cad-fabric`) + Hạ tầng suy luận cục bộ `AIComputeFabric` (`site-gateway` / Qwen) + Mô hình 4 thư viện từ `cadfabric-onprem`  
**Trạng thái:** TÀI LIỆU NGHIÊN CỨU & KẾ HOẠCH KỸ THUẬT — chưa sửa đổi mã nguồn `cadfabric`.

**Quy ước nhãn bằng chứng xuyên suốt tài liệu:**
- **`[ĐÃ ĐO]`**: Đã kiểm chứng trực tiếp trong mã nguồn `cadfabric v0.19.7`, `cadfabric-onprem` hoặc gói `AI-House-BIM-v0.1.zip`.
- **`[NGHIÊN CỨU QUỐC TẾ]`**: Đúc kết từ các sản phẩm thương mại, mã nguồn mở OpenBIM và bài báo khoa học 2024–2026 có dẫn nguồn.
- **`[THIẾT KẾ]`**: Kiến trúc đề xuất mới dành cho đường ống `cadfabric arch`.
- **`[GIẢ ĐỊNH]`**: Ước tính kỹ thuật/thị trường cần đo lại ở bước Spike (Giai đoạn M0).
- **`[CẦN XÁC MINH]`**: Pháp lý, giấy phép thư viện hoặc hiệu lực văn bản nhà nước cần kiểm tra bản gốc trước khi nạp dữ liệu thật.

---

## MỤC LỤC
1. [Đánh giá chuyên sâu gói `AI-House-BIM v0.1` — Có gì đáng học và cái gì cần tránh?](#1-đánh-giá-chuyên-sâu-gói-ai-house-bim-v01--có-gì-đáng-học-và-cái-gì-cần-tránh)
2. [Nghiên cứu tinh hoa thế giới (2024–2026) & 6 Ý tưởng đột phá đưa vào `cadfabric arch`](#2-nghiên-cứu-tinh-hoa-thế-giới-20242026--6-ý-tưởng-đột-phá-đưa-vào-cadfabric-arch)
3. [Đối chiếu hiện trạng `cadfabric v0.19.7` & Lý do phải tách đường ống `arch` riêng](#3-đối-chiếu-hiện-trạng-cadfabric-v0197--lý-do-phải-tách-đường-ống-arch-riêng)
4. [Kiến trúc tổng thể đường ống `cadfabric arch` (7 tầng xử lý)](#4-kiến-trúc-tổng-thể-đường-ống-cadfabric-arch-7-tầng-xử-lý)
5. [Thiết kế tích hợp vào mã nguồn `cadfabric` (Module, CLI, Web API & Giao diện)](#5-thiết-kế-tích-hợp-vào-mã-nguồn-cadfabric-module-cli-web-api--giao-diện)
6. [Định vị mũi nhọn sản phẩm (MVP Wedge) & Ranh giới "Nói KHÔNG"](#6-định-vị-mũi-nhọn-sản-phẩm-mvp-wedge--ranh-giới-nói-không)
7. [Lộ trình triển khai theo giai đoạn (M0 → M5), Cổng nghiệm thu & Quản trị rủi ro](#7-lộ-trình-triển-khai-theo-giai-đoạn-m0--m5-cổng-nghiệm-thu--quản-trị-rủi-ro)
8. [Nguồn tham khảo & Nghiên cứu đối chiếu](#8-nguồn-tham-khảo--nghiên-cứu-đối-chiếu)

---

## 1. Đánh giá chuyên sâu gói `AI-House-BIM v0.1` — Có gì đáng học và cái gì cần tránh?

### 1.1. Bản chất thực tế của tài liệu đầu vào `[ĐÃ ĐO]`
Qua giải nén và đối chiếu toàn bộ `AI-House-BIM-v0.1.zip` (17 tệp) với `AI-House-BIM-Specification.md`:
- `AI-House-BIM-Specification.md` là bản gộp đầy đủ của các tệp trong gói `.zip` (`CLAUDE.md`, `docs/01_PRODUCT.md` → `10_REFERENCES.md`, `examples/expected.md`, `VERIFICATION.md`).
- Trong gói `.zip` có thêm tệp JSON Schema mẫu (`schemas/project.schema.json` dùng Draft 2020-12) và 1 bộ dữ liệu kiểm thử số học độc lập (`examples/demo.json`).
- **Chưa có bất kỳ dòng mã CAD/BIM, IFC hay CLI nào được viết** — đúng như tác giả tự công bố minh bạch trong `VERIFICATION.md`.
- **Đánh giá tổng quát:** Dù chưa có code, đây là **một bản đặc tả kiến trúc phần mềm BIM chất lượng cao, thực dụng và tỉnh táo**. Khác hẳn các dự án "AI vẽ nhà" phong trào (chỉ sinh ảnh 2D hoặc lưới 3D rỗng rồi dùng LLM đoán mò diện tích/giá tiền), tài liệu đặt đúng nền tảng **Engineering-First (Kỹ thuật đi trước, Diễn họa đi sau)** — trùng khớp 100% với triết lý cốt lõi của `cadfabric`.

---

### 1.2. Bảy (07) tư tưởng cốt lõi CỰC KỲ ĐÁNG HỌC từ `AI-House-BIM`

| # | Điểm tinh hoa từ `AI-House-BIM` | Giải thích kỹ thuật | Giá trị khi đưa vào `cadfabric arch` |
|---|---|---|---|
| **1** | **Nguồn sự thật đơn nhất: `DesignSpec JSON` → `IFC4` → Dẫn xuất (`DXF / GLB / Blender / BOQ`)** | `DesignSpec` (JSON có schema chặt) là nguồn authoring duy nhất. `IFC4` là mô hình kỹ thuật chuẩn mở và snapshot bất biến theo từng `Revision`. Blender, GLB, DXF chỉ là sản phẩm phái sinh một chiều; **cấm sửa kích thước tường/cột trong Blender** và **cấm lấy lưới render để tính khối lượng**. | Giải quyết triệt để điểm yếu của LLM nhỏ (Qwen): thay vì bắt Qwen viết code dựng hình 3D phức tạp dễ gãy, Qwen chỉ đọc/sinh các bản vá JSON có kiểu (`Typed Patch`), còn hình học do Kernel tất định biên dịch. |
| **2** | **Tách 4 lớp Khối lượng & Chi phí + Chống tính trùng (`Scope Ledger`)** | Tách rời: **(1) Geometry QTO** (hình học thuần gross/net) → **(2) Consumption** (hao phí định mức/cấp phối) → **(3) Purchase** (làm tròn theo quy cách thương mại: viên, bao, thùng, cây) → **(4) Cost** (nhân đơn giá theo `Scope Ledger`). Đồng thời **tách hẳn 2 chế độ báo giá**: Khái toán nhanh theo m² quy đổi hợp đồng vs. Dự toán chi tiết BOQ — hiển thị song song, tuyệt đối không cộng lẫn. | Giúp bảng BOQ/BOM của `cadfabric` đủ độ tin cậy làm việc thật với kiến trúc sư, QS và chủ nhà; tránh lỗi kinh điển tính tiền cả m³ bê tông thương phẩm lẫn xi măng/cát/đá thành phần, hoặc tính trùng phụ kiện đi kèm bồn cầu. |
| **3** | **Trạng thái tin cậy dữ liệu (`Epistemic Status`) & Luật thép `Null ≠ 0`** | Mọi kích thước, mã hàng (SKU), định mức và đơn giá đều mang nhãn: `VERIFIED`, `USER_CONFIRMED`, `ASSUMED`, `MISSING` (và `STALE` cho báo giá hết hạn) — tách biệt hoàn toàn với trạng thái `ENGINEER_APPROVED`. Khi thiếu đơn giá hoặc chưa có bảng thép, kết quả bắt buộc là `null` + cờ `INCOMPLETE`, hiển thị tổng phần đã biết + danh sách hạng mục thiếu, **không bao giờ ép `null` thành `0 VND`**. | Trong xây dựng, biến hạng mục thiếu giá thành `0 đồng` gây báo giá hớ hàng trăm triệu đồng. Cơ chế này nâng tầm quy ước `[ĐÃ ĐO]` / `[GIẢ ĐỊNH]` của AICF thành kiểm soát ở cấp độ trường dữ liệu (field-level). |
| **4** | **Chặn ảo giác từ một tấm ảnh mặt tiền (`Image-to-BIM Guardrail`)** | Từ 1 bức ảnh phối cảnh mặt tiền trên mạng không thể biết chiều sâu khu đất, bố trí phòng bên trong hay kết cấu chịu lực. AI chỉ được phép trích xuất nhịp điệu mặt đứng, vật liệu, tỷ lệ ước đoán gắn nhãn `ASSUMED`, và **chặn xuất bản vẽ kỹ thuật** cho đến khi người dùng xác nhận kích thước đất/lưới trục. | Rất quan trọng khi tích hợp tính năng kéo-thả ảnh tham khảo vốn có sẵn của `cadfabric` (`web_page.html` cho phép thả tới 3 ảnh cho Cố vấn nhìn). |
| **5** | **Không gian phòng bậc nhất (`IfcSpace`) + Vùng thao tác (`Clearance`) & Đồ thị cổng MEP (`Port Graph`)** | Phòng không chỉ là khoảng trống giữa các tường, mà là thực thể `IfcSpace` có polygon kín, lớp hoàn thiện sàn/tường/trần và vùng không gian sử dụng (`clearance volume` trước bồn cầu, lavabo, cánh cửa mở). Hệ thống điện-nước lưu dạng đồ thị cổng (`Port` có tọa độ, đường kính, lưu chất, `rough-in`) thay vì coi "hai mesh chạm nhau là đã nối ống". | Tận dụng trực tiếp thế mạnh kiểm va chạm B-Rep (`assembly_audit.py`) của `cadfabric` để bắt lỗi kiến trúc thực tế: mở cửa đập vào bồn cầu, đổi mã bồn cầu lệch tâm thoát sàn 300mm vs 400mm. |
| **6** | **Định danh `IFC GUID` bền vững xuyên suốt các phiên bản (`Revision Diff`)** | Mỗi tường, sàn, cửa, thiết bị có `GUID` ổn định qua các lần chỉnh sửa. Cho phép: (a) bấm chọn trên Web Viewer 3D → sáng dòng tương ứng trong bảng BOQ và mặt bằng 2D; (b) so sánh `rev1` vs `rev2` trên cùng một `Price Snapshot` để biết chính xác việc "nới rộng phòng khách thêm 1m" làm tăng bao nhiêu m² xây tô và bao nhiêu triệu đồng. | Hoàn toàn ăn khớp với cơ chế chọn chi tiết `@id` trong `viewer3d.js` hiện tại của `cadfabric`, nhưng nâng lên chuẩn trao đổi quốc tế openBIM (`IFC4`). |
| **7** | **Kiểm thử "Golden Fixture" tính tay độc lập + Kiểm thử âm (`Negative Tests`)** | Bộ test số học được tính độc lập bằng công thức giải tích trước khi viết code engine (`examples/demo.json` & `expected.md`), đồng thời bắt buộc test các ca lỗi (xóa giá → báo thiếu giá chứ không ra 0; sai đơn vị m² vs cái → từ chối; chạy lại không đổi spec → ra đúng cùng GUID và khối lượng). | Đồng điệu 100% với triết lý `requirements.json` và kiểm thử đột biến của `cadfabric mech`. Bộ `demo.json` trong gói zip có thể dùng ngay làm Unit Test đầu tiên của Giai đoạn M0. |

---

### 1.3. Năm (05) điểm hạn chế / bẫy kỹ thuật trong `AI-House-BIM` KHÔNG NÊN bê nguyên

1. **Bẫy ôm đồm 9 sản phẩm lớn trong 1 lộ trình (Scope Creep nghiêm trọng):**
   - Tài liệu đặt mục tiêu làm cùng lúc: nhận diện ảnh mặt tiền, giải mặt bằng tự động, dựng BIM IFC4, xếp từng viên gạch, thống kê cốt thép (BBS), phân tích kết cấu (`OpenSeesPy`/`Code_Aster`), đi tuyến ống MEP toàn nhà, cắt ván tủ bếp (nesting), số hóa định mức Bộ Xây dựng và cổng đa người dùng PostgreSQL.
   - **Bài học từ `cadfabric-onprem` (mục R5):** Ôm quá rộng ở v1 chắc chắn vỡ tiến độ. Phải cắt gọn theo nguyên tắc *Một mũi nhọn sắc bén trước* (xem Phần 6).
2. **Bẫy "Xếp và cắt Boolean từng viên gạch xây 3D" cho toàn bộ căn nhà:**
   - Trong `docs/04_QUANTITY.md`, tài liệu đề xuất sinh từng hàng gạch xây, cắt boolean với lỗ cửa và tối ưu mảnh gạch cắt thừa. Với nhà phố 4 tầng (~60.000–90.000 viên gạch ống), chạy boolean từng viên gạch làm chậm hệ thống hàng chục lần mà **không phản ánh thực tế thi công xây thô tại Việt Nam** (vật tư xây thô luôn mua và quyết toán theo m² hoặc m³ tường xây ròng × định mức viên + m³ vữa + % hao hụt).
   - **Điều chỉnh thực tế:** Gạch xây tường thô chỉ tính giải tích ròng theo chiều dày (tường 100/200); riêng **gạch ốp lát hoàn thiện (sàn nhà, tường WC khổ lớn 600×600, 800×800, 600×1200)** mới chạy chia lưới 2D (`Shapely`) để tính số viên nguyên/cắt và số thùng cần mua!
3. **Bẫy xung đột thư viện C++ (OCCT ABI Conflict) nếu cài thẳng vào tiến trình chính `cadfabric`:**
   - `cadfabric` hiện dùng `cadquery>=2.4` (`OCP 7.9`) ở tiến trình host `[ĐÃ ĐO]`, trong khi `ifcopenshell` đóng gói sẵn nhân OpenCASCADE C++ riêng. Nhập chung trong một tiến trình dễ xung đột ABI C++ và làm phình bộ cài desktop.
   - **Giải pháp:** Cô lập nhân `IfcOpenShell + Shapely + OR-Tools + ezdxf + build123d` vào **Sandbox riêng (`cadfabric-arch` Docker hoặc môi trường con `LocalBox`)**.
4. **Không cần xây mới Web Viewer (`ThatOpen/React`) và API Server (`FastAPI/PostgreSQL`):**
   - `cadfabric v0.19.7` đã có sẵn ~70% hạ tầng nền `[ĐÃ ĐO]`: máy chủ local (`web.py`), cửa sổ desktop (`pywebview`), trình xem 3D 60fps chạy Web Worker + BVH (`viewer3d.js` + `mesh_worker.js`), hệ thống Cố vấn + Qwen local (`advisors.py`), và studio Cycles AgX (`blender_studio.py`).
5. **Cảnh báo về số hiệu văn bản pháp lý trong tài liệu `[CẦN XÁC MINH]`:**
   - Các mã thông tư `TT 36/37/38/2026/TT-BXD` trong tài liệu bắt buộc phải kiểm tra văn bản gốc trên Công báo Chính phủ / Cổng Bộ Xây dựng trước khi nạp dữ liệu thật; mặc định coi định mức nhà nước là nguồn tham chiếu kỹ thuật, cho phép doanh nghiệp nạp đơn giá thực tế địa phương.

---

## 2. Nghiên cứu tinh hoa thế giới (2024–2026) & 6 Ý tưởng đột phá đưa vào `cadfabric arch` `[NGHIÊN CỨU QUỐC TẾ]`

Trước khi chốt kiến trúc cho `cadfabric arch`, chúng tôi đã khảo sát các nền tảng Generative BIM thương mại thành công nhất hiện nay (**Higharc, Hypar, TestFit, Finch 3D, Snaptrude, Rayon.design, Autodesk Forma**), hệ sinh thái OpenBIM (**IfcOpenShell, Bonsai/BlenderBIM, TopologicPy, IfcTester/IDS**) và các công trình nghiên cứu học thuật mới nhất (**Text2BIM** của ĐH Kỹ thuật Munich - *ASCE JCCE 2025/2026*, **MCP4IFC** - *arXiv:2511.05533*, **Holodeck**, **HouseDiffusion**, **LayoutGPT** và bộ benchmark **BIBIMBAP / BIM-Edit**).

Dưới đây là **6 ý tưởng đột phá đã được kiểm chứng trên thế giới** (mà gói `AI-House-BIM v0.1` chưa khai thác sâu) cần tích hợp thẳng vào thiết kế `cadfabric arch`:

### Ý tưởng 1: Kiến trúc "Space-First Non-Manifold Topology" (Học từ `TopologicPy` & `Snaptrude`)
- **Vấn đề kinh điển của BIM truyền thống:** Dựng từng bức tường rời rạc trước rồi mới tìm phòng làm phát sinh hàng loạt lỗi giao góc tường (L/T/X-junction), đếm trùng thể tích vữa/gạch ở góc, hở khe 0.5mm làm không nhận diện được phòng kín, và không biết mặt nào của bức tường thuộc phòng nào.
- **Giải pháp đột phá từ `TopologicPy` (Non-Manifold CellComplex):**
  - Biểu diễn mỗi tầng nhà dưới dạng **Phân hoạch phẳng tô-pô (`Planar CellComplex` / Half-Edge Graph)**: trong đó **Phòng (`Cell`) là thực thể gốc**, còn **Đoạn tường (`Shared Edge/Face`) là biên giới chung giữa đúng 2 Cell** (`left_cell` và `right_cell`, với không gian bên ngoài nhà là cell đặc biệt `EXTERIOR`, giếng trời là `VOID`).
  - **Lợi ích tự động 100% theo toán học:**
    1. Không bao giờ có 2 phòng chồng lấn nhau (do tính chất phân hoạch phẳng).
    2. Cạnh phân cách giữa `Phòng ngủ` và `EXTERIOR` **tự động** nhận cấu tạo Tường bao `200mm` + sơn chống thấm ngoài trời mặt ngoài + sơn nội thất mặt trong!
    3. Cạnh phân cách giữa `Phòng ngủ` và `WC` **tự động** nhận Tường ngăn `100mm` + ốp gạch chống thấm ở mặt `WC` + sơn nội thất ở mặt `Phòng ngủ`!
    4. Tự động trích xuất ngay **Đồ thị Giao thông (Space Syntax Graph)** để kiểm tra mọi phòng đều đi tới được cửa chính mà không phải đi xuyên qua phòng ngủ khác hoặc WC!

### Ý tưởng 2: Bộ giải Mặt bằng Lai 2 Giai đoạn — `LLM Bubble Graph` + `Google OR-Tools CP-SAT` (Học từ `Finch 3D`, `TestFit` & `Holodeck`)
- **Bằng chứng từ nghiên cứu học thuật (`LayoutGPT`, `Holodeck`, `HouseDiffusion`):** Khi bắt LLM tự nhẩm tọa độ $(x, y, w, h)$ của nhiều phòng trên một khu đất, LLM rất hay mắc lỗi cộng nhầm kích thước, tạo phòng siêu hẹp (như hành lang rộng 0.5m) hoặc phòng đè lên nhau.
- **Giải pháp chuẩn công nghiệp:** Tách bài toán sinh mặt bằng thành 2 bước rõ ràng:
  1. **Bước 2A — LLM lập Đồ thị Quan hệ Công năng (`Program & Adjacency Graph`):** Cố vấn/Qwen đọc yêu cầu của chủ nhà và sinh ra danh sách phòng kèm ràng buộc tô-pô: diện tích tối thiểu/mong muốn, tỷ lệ khung hình hợp lý, quan hệ kề nhau bắt buộc (`Bếp` kề `Phòng ăn`, `WC` gom gần `Trục hộp kỹ thuật`), và yêu cầu tiếp xúc mặt thoáng (`Phòng khách` giáp mặt tiền, `Phòng ngủ` phải giáp mặt ngoài hoặc `Giếng trời`).
  2. **Bước 2B — Bộ giải Ràng buộc Số nguyên `OR-Tools CP-SAT` (`ortools.sat.python.cp_model`):** Dùng hàm toàn cục `AddNoOverlap2D`, biến khoảng (`NewIntervalVar`) và ràng buộc logic có điều kiện (`OnlyEnforceIf`) để giải tọa độ lưới chính xác trong **chưa đầy 0,5–2 giây**!
  - **Trải nghiệm vượt trội (Học từ `Finch 3D` / `TestFit`):** Thay vì chỉ trả về 1 mặt bằng duy nhất (được ăn cả ngã về không), `CP-SAT` sinh ra **3 phương án mặt bằng khác nhau đều hợp lệ toán học** (ví dụ: *Phương án A: Cầu thang dọc nhà tối ưu phòng khách rộng*; *Phương án B: Cầu thang giữa nhà kẹp giếng trời thông gió đối lưu*; *Phương án C: Ưu tiên gara ô tô tầng trệt*) dưới dạng thẻ 2D trực quan để người dùng chọn 1 chạm trước khi dựng 3D BIM!

### Ý tưởng 3: Bản vẽ 2D "Smart SVG + CSS Stylesheet" nhúng trực tiếp `data-guid` (Học từ `Bonsai / BlenderBIM` & `Rayon.design`)
- **Cách làm cũ:** Xuất bản vẽ 2D thành ảnh PNG tĩnh hoặc chỉ xuất file DXF bắt người dùng mở AutoCAD bên ngoài mới xem được.
- **Cách làm hiện đại của `Bonsai (IfcOpenShell)` + `Rayon.design`:**
  - Bộ sinh bản vẽ 2D của `cadfabric arch` xuất ra tệp **SVG ngữ nghĩa (Smart SVG)**: mỗi bức tường, cánh cửa, thiết bị, vùng phòng trong SVG đều mang thuộc tính `data-guid="<IFC_GlobalId>"`, `data-ifc-class="IfcWall"` và class CSS chuẩn.
  - **Ba chế độ hiển thị tức thì chỉ bằng cách đổi 1 tệp CSS ngay trên giao diện `CadFabric`:**
    1. **`technical-tcvn.css` (Chế độ Hồ sơ Kỹ thuật):** Nền trắng, nét cắt tường đen đậm `0.40mm`, nét thấy mảnh `0.13mm`, hatch gạch chéo chuẩn xây dựng — in thẳng ra PDF A3/A1 hoặc chuyển sang DXF.
    2. **`presentation-pastel.css` (Chế độ Trình bày Chủ nhà kiểu Rayon):** Đổ màu pastel sang trọng theo loại phòng (phòng khách kem ấm, WC xanh nhạt, ban công/cây xanh lá dịu, bóng đổ nhẹ dưới tường) — đẹp ngay lập tức để gửi khách duyệt phương án!
    3. **`audit-heatmap.css` (Chế độ Kiểm toán Dự toán & Độ tin cậy):** Tô xanh lá các cấu kiện `VERIFIED`, tô vàng `ASSUMED`, tô đỏ các cấu kiện đang `MISSING` giá hoặc vi phạm cổng kiểm!
  - Đặc biệt: Bấm chuột vào bất kỳ phòng/cửa nào trên bản vẽ 2D SVG ngay trong tab của `CadFabric` sẽ **đồng bộ chọn luôn vật thể đó trên khung 3D `viewer3d.js` và cuộn tới đúng dòng tiền trong bảng BOQ!**

### Ý tưởng 4: Mô hình "Ngôi nhà là Đồ thị Tri thức Sống" & Lật/Nhân bản theo Lô đất (Học từ `Higharc`)
- **Bài học triệu đô từ `Higharc` (Mỹ):** Giá trị thương mại lớn nhất trong thiết kế nhà ở dân dụng không phải vẽ 1 căn nhà duy nhất từ con số 0, mà là **Lan truyền thay đổi tức thời (Live Graph Propagation)**!
- Áp dụng vào `cadfabric arch`:
  - Khi thiết kế dưới dạng đồ thị tham số: một thao tác như *"Đổi chiều cao tầng 1 từ 3.6m lên 3.9m"* sẽ tự động kéo cao cột/tường tầng 1, **tự động cộng thêm 2 bậc vào cầu thang bộ**, nới ô thông tầng sàn tầng 2 để giữ thông thủy đầu người $\ge 2.1\text{m}$, nâng cốt toàn bộ tầng 2–mái lên `+300mm`, cập nhật mặt cắt 2D và tính lại khối lượng gạch/bê tông/sơn!
  - Hỗ trợ lệnh 1 chạm **`Lật đối xứng mặt bằng (Mirror Lot)`** theo hướng nắng/phong thủy hoặc **Co giãn theo khổ đất mới** (ví dụ lấy phương án mẫu `5×18m` đã kiểm chứng trong `AL3` co sang lô đất thật `4.8×17.5m` của khách trong 3 giây).

### Ý tưởng 5: Kiểm tra Khí hậu Nhiệt đới Việt Nam — Nắng Tây, Phòng Mù & Thông gió Giếng trời (Học từ `Autodesk Forma` + Kiến trúc Nhiệt đới VN)
- Đây là điểm chạm thực tế "ăn điểm tuyệt đối" với chủ nhà và kiến trúc sư Việt Nam mà các phần mềm ngoại nhập không chú ý:
  - Dựa vào `north_angle_deg` (hướng khu đất) đã có trong `DesignSpec`, bổ sung mô-đun tất định nhẹ `tropical_climate.py` (chạy trong vài chục mili-giây bằng hình học tia mặt trời, không cần mô phỏng CFD nặng):
    1. **Cảnh báo Nắng Tây (`west_sun_exposure`):** Phát hiện mảng kính lớn hoặc phòng ngủ nằm ở hướng Tây / Tây Bắc (góc phương vị $240^\circ - 300^\circ$) không có ban công đua hoặc lam che nắng → tự động gợi ý gắn module **Lam chắn nắng tham số (`build123d` louver)** hoặc tường 2 lớp cách nhiệt!
    2. **Phát hiện "Phòng ngủ mù" (`daylight_and_ventilation_check`):** Kiểm tra mọi phòng ở chính (`Phòng ngủ`, `Phòng khách`) phải có ít nhất 1 cửa sổ mở ra mặt ngoài hoặc thông ra `Giếng trời (VOID)` với tỷ lệ diện tích cửa sổ / diện tích sàn $\ge 10\%$, đồng thời chấm điểm đường thông gió xuyên phòng (từ mặt tiền qua giếng trời/sân sau).

### Ý tưởng 6: Chuẩn hóa Kiểm định Dữ liệu BIM bằng `buildingSMART IDS` (`IfcTester`) & Giao thức Tác tử Ngữ nghĩa (Học từ `MCP4IFC` & `Text2BIM`)
- Các nghiên cứu **Text2BIM** (ĐH Kỹ thuật Munich, *ASCE 2025/2026*) và **MCP4IFC** (*arXiv:2511.05533*) cùng bộ benchmark **BIBIMBAP** đều chứng minh: thay vì để AI sửa trực tiếp tệp IFC thô, cần cung cấp các **toán tử ngữ nghĩa bậc cao** (`add_storey`, `split_room`, `place_opening`, `swap_fixture_sku`, `assign_wall_layer_set`) kèm bộ kiểm định chuẩn mở **`IfcTester` chạy tệp quy tắc `.ids` (Information Delivery Specification của buildingSMART)**.
- Nhờ dùng chuẩn `.ids`, bất kỳ công ty tư vấn thiết kế nào dùng `cadfabric arch` cũng có thể định nghĩa bộ quy chuẩn bàn giao BIM riêng của công ty bằng tệp XML `.ids` tiêu chuẩn quốc tế mà không cần sửa một dòng code Python nào của phần mềm!

---

## 3. Đối chiếu hiện trạng `cadfabric v0.19.7` & Lý do phải tách đường ống `arch` riêng

### 3.1. Ba chế độ thiết kế song song trong `cadfabric`

Hiện tại `cadfabric v0.19.7` có 2 chế độ trong `config.py` và `docqa.py` `[ĐÃ ĐO]`. Việc bổ sung `arch` tạo thành kiềng 3 chân hoàn chỉnh mà không làm rối từng miền:

| Tiêu chí | Chế độ `scene` (`scene3d.py`) `[ĐÃ ĐO]` | Chế độ `mech` (`src/cadfabric/mech/`) `[ĐÃ ĐO]` | Chế độ `arch` đề xuất (`src/cadfabric/arch/`) `[THIẾT KẾ]` |
|---|---|---|---|
| **Mục đích chính** | Cảnh đồ họa 3D, khớp động, in 3D đa màu (`.3mf`) | Chi tiết & cụm máy cơ khí chính xác, đồ gá, vỏ kim loại | Thiết kế kiến trúc nhà ở/công trình, mặt bằng, BIM, bản vẽ xây dựng & dự toán |
| **Cách AI tạo hình** | Cố vấn lập `plan.json` + Qwen viết `bpy/bmesh` hoặc công thức `bxlib` | Cố vấn lập `plan.py` + Qwen viết mã Python `build123d` cho từng chi tiết | AI lập Đồ thị phòng + `CP-SAT` giải mặt bằng + AI vá **`DesignSpec JSON`**; Kernel biên dịch ra BIM + B-Rep |
| **Biểu diễn lõi (Source of Truth)** | Lưới đa giác Blender (`.blend`) | Khối đặc 2-manifold B-Rep (`*.brep`, `assembly.step`) | **`CellComplex` + `DesignSpec JSON` + `IFC4` (`IfcOpenShell`)** + `.step` chi tiết gia công |
| **Ngữ nghĩa không gian** | Danh sách vật thể + khớp quay/trượt | Chi tiết lắp ghép + ràng buộc tiếp xúc `MATES` | Phân cấp **`Site → Building → Storey → IfcSpace`** + Tường biên chung + `Void/Fill` + `MEP Port` |
| **Bản vẽ 2D kỹ thuật** | Không có bản vẽ kỹ thuật | Hình chiếu 3 góc HLR cơ khí (`exporters.py` → SVG/DXF) | **Smart SVG (3 giao diện CSS) + DXF + PDF**: Mặt bằng tầng, Mặt đứng, Mặt cắt kiến trúc |
| **Khối lượng & Giá** | Đếm đỉnh / kiểm bàn in `.3mf` | BOM khối lượng kg & tâm khối lượng (`compute_bom`) | **Area Engine (m² sàn/thông thủy/quy đổi) + QTO 4 lớp + BOQ/BOM VND (`Decimal`)** |
| **Diễn họa Blender** | Vật liệu cơ bản + chuyển động khớp | Studio sản phẩm (`blender_studio.py` Cycles AgX) | **Ánh sáng Mặt trời theo hướng đất (`Nishita Sky`) + Camera 2 điểm tụ (`Shift Lens`) + Mặt cắt Dollhouse** |

### 3.2. Tận dụng tối đa hạ tầng sẵn có của `cadfabric v0.19.7` `[ĐÃ ĐO]`

| Thành phần sẵn có trong `cadfabric` | Cách tái sử dụng trực tiếp cho đường ống `arch` |
|---|---|
| `advisors.py` + `llm.py` | Giữ nguyên bộ chọn **Cố vấn** (Claude / Antigravity `agy` / Codex) và **Thực thi** (Qwen qua `site-gateway`), chế độ tự hạ effort ở bước phụ (`followup_effort="auto"`), kiểm soát trần USD và cờ xác nhận bảo mật `ask_external`. |
| `mech/sandbox.py` (`Box` & `LocalBox`) | Tái sử dụng 95% cơ chế chạy container Docker `--network none` giới hạn RAM/CPU/PIDs (tạo ảnh `cadfabric-arch`) và cơ chế `LocalBox` khi chạy venv cục bộ. |
| `static/viewer3d.js` + `mesh_worker.js` | Giữ nguyên viewer Three.js 60fps chạy Web Worker + BVH, chọn raycast xuyên lớp, khung bao `Box3Helper`, nút `✏ Sửa (@id)` và thanh kéo tách lớp (`Explode`). Bổ sung **bộ lọc Tầng & thanh trượt cắt mặt phẳng ngang Z (Floor Cutaway)** + đồng bộ chọn chéo với tab Mặt bằng 2D Smart SVG và bảng BOQ. |
| `mech/blender_studio.py` + `blender_video.py` | Mở rộng thành `arch/blender_arch.py`: giữ nguyên khởi tạo GPU OptiX/CUDA + AgX color management, bổ sung Sun/Sky theo hướng nhà, ống kính `shift_y` chống méo tường đứng và camera walkthrough. |
| `ledger.py` + `lessons.py` + `skills.py` | Giữ nguyên sổ làm việc ngoài lời nhắc, nén ngữ cảnh bằng code và cơ chế rút bài học có duyệt. Thêm các `builtin_skills` chuyên ngành kiến trúc Việt Nam. |
| `docqa.py` + `dropbridge.py` | Đọc hồ sơ nhiệm vụ thiết kế (PDF/Word), bảng báo giá đính kèm và kéo-thả ảnh mặt tiền / sơ đồ thửa đất vào khung chat. |
| Mô hình 4 thư viện (`cadfabric-onprem/libraries/`) | Kế thừa nguyên vẹn cơ chế *"Tra cứu trước, thiết kế sau — 2 lớp `base/` và `company/` — trạng thái `draft`/`verified`"* sang 4 thư viện Kiến trúc (`AL1..AL4`). |

---

## 4. Kiến trúc tổng thể đường ống `cadfabric arch` (7 tầng xử lý)

### 4.1. Sơ đồ luồng dữ liệu tổng thể

```mermaid
flowchart TD
    subgraph UI["Giao diện CadFabric (Web / Desktop App / CLI `cadfabric arch`)"]
        U1["Đầu vào: Mô tả nhu cầu, Kích thước đất, Hướng nhà, Ảnh tham khảo, PDF/DXF"]
        U2["Chọn 1 trong 3 Phương án Mặt bằng 2D sinh nhanh (Top-3 Layout Options)"]
        U3["Khung làm việc đồng bộ @GUID: 3D Cutaway + Mặt bằng Smart SVG (CSS) + Bảng BOQ"]
    end

    subgraph AI_LAYER["Tầng Điều Phối AI (Chỉ sinh Đồ thị Công năng & SpecPatch JSON có kiểu)"]
        D["Cố vấn (Claude / AGY / Codex)<br/>Phân tích đề bài/ảnh, lập Đồ thị Công năng (Bubble Graph) & duyệt cuối"]
        W["Thực thi nội bộ (Qwen Local qua AICF Gateway)<br/>Tra cứu 4 thư viện, dịch yêu cầu sửa @GUID thành SpecPatch JSON"]
    end

    subgraph LIBS["4 Thư viện Kiến trúc (`arch_libraries/` - base & company)"]
        AL1["AL1: Catalog Cửa, Thiết bị WC/Bếp, Gạch ốp lát (kèm rough-in & clearance)"]
        AL2["AL2: Mẫu bản vẽ Kiến trúc VN + CSS Smart SVG + Quy tắc `.ids`"]
        AL3["AL3: Họ mặt bằng & Module không gian chuẩn (Nhà phố, Cụm WC, Cụm Thang)"]
        AL4["AL4: Cấu tạo tường/sàn đa lớp, Định mức tham chiếu & Snapshot Giá địa phương"]
    end

    subgraph SANDBOX["Sandbox Cô Lập `cadfabric-arch` (Docker `--network none` hoặc `LocalBox`)"]
        S1["1. Intake & Epistemic Triage<br/>Gắn nhãn VERIFIED / USER_CONFIRMED / ASSUMED / MISSING"]
        S2["2. Space-First Solver (`OR-Tools CP-SAT` + `CellComplex` 2D)<br/>Giải Top-3 mặt bằng không chồng lấn -> Phân hoạch Phòng & Tường biên chung"]
        S3["3. Hybrid BIM & B-Rep Compiler<br/>`IfcOpenShell` (IFC4, GUID ổn định) + `build123d` (Lam chắn nắng, Thang, Cửa)"]
        S4["4. 6 Cổng Kiểm Kiến Trúc & Khí Hậu (`arch_checks.py` + `IfcTester IDS`)<br/>Topo, Va chạm mở cửa, Thông thủy thang, Ranh đất, Nắng Tây/Phòng mù, IFC/MEP"]
        S5["5. Area, QTO 4 lớp & Dự toán VN (`Decimal`)<br/>m² sàn/quy đổi, Bê tông/Xây tô/Ốp lát thực, Scope Ledger, Luật Null ≠ 0"]
        S6["6. Bộ Xuất Đa Kênh Đồng Bộ GUID<br/>`design.ifc` | Smart `*.svg` + `*.dxf` + `*.pdf` | `building.glb` + `element_map.json` | `boq.xlsx`"]
    end

    subgraph RENDER["Tầng Diễn Họa Phái Sinh (Read-Only Geometry)"]
        B["Headless Blender 4.x Cycles GPU AgX (`blender_arch.py`)<br/>Nishita Sun theo hướng đất + Camera Shift-Lens 2 điểm tụ + Dollhouse + MP4"]
    end

    U1 --> D --> S1 --> S2
    LIBS --> D
    LIBS --> W
    S2 -- "3 phương án 2D nhanh (<2s)" --> U2
    U2 -- "Chốt phương án / Sửa tiếp" --> S3
    W -- "SpecPatch JSON" --> S2
    S3 --> S4
    S4 -- "Trượt cổng kiểm (Triage)" --> W
    LIBS --> S5
    S4 -- "Đạt 6 cổng" --> S5 --> S6
    S6 --> U3
    S6 --> B --> U3
```

---

### 4.2. Chi tiết 7 tầng kỹ thuật trong đường ống

#### Tầng 1: Tiếp nhận đầu vào & Phân loại độ tin cậy (`intake.py`)
- Nhận yêu cầu bằng tiếng Việt tự nhiên + tệp đính kèm (ảnh mặt tiền mẫu, sơ đồ thửa đất, bảng yêu cầu phòng).
- Gắn trạng thái tin cậy rõ ràng trên từng tham số: `VERIFIED`, `USER_CONFIRMED`, `ASSUMED`, `MISSING`.
- **Quy tắc chống ảo giác từ ảnh mặt tiền (`Image-to-BIM Guardrail`):** Khi người dùng thả ảnh mặt tiền tham khảo, Cố vấn chỉ trích xuất phong cách, bảng vật liệu mặt đứng (lam gỗ, kính, bồn cây, mái) và nhịp chia mặt tiền gắn nhãn `ASSUMED`; nếu thiếu kích thước đất và số tầng thì hỏi ngắn gọn ngay trên chat chứ tuyệt đối không tự bịa diện tích đất.

#### Tầng 2: Bốn (04) Thư viện Kiến trúc "Tra cứu trước, Thiết kế sau" (`arch_libraries/`)
Mỗi thư viện chia 2 lớp `base/` (mặc định đi kèm phần mềm, nguồn công khai đã kiểm) và `company/` (do văn phòng kiến trúc/nhà thầu tự nạp, ưu tiên hơn `base/`, không rời mạng nội bộ):
1. **`AL1 — catalog/` (Cấu kiện & Thiết bị mua sẵn):**
   - Cửa đi, cửa sổ, cửa cuốn, vách kính; thiết bị vệ sinh (bồn cầu, lavabo, sen tắm), thiết bị bếp, gạch ốp lát khổ chuẩn.
   - Lưu đầy đủ: `bbox_mm`, vùng thao tác trước/bên (`clearance_box_mm`), danh sách cổng kết nối `ports[]` (cấp nước, thoát nước kèm tâm xả `rough_in_mm`, điện), phụ kiện đi kèm bộ (`bundled_accessories` để không tính tiền trùng), nguồn datasheet và cờ `verified | placeholder`.
2. **`AL2 — templates/` (Tiêu chuẩn Bản vẽ Kiến trúc, CSS Smart SVG & Quy tắc `.ids`):**
   - Bộ Layer CAD chuẩn kiến trúc Việt Nam (`A-GRID`, `A-WALL-CUT`, `A-WALL-HATCH`, `A-COLS`, `A-DOOR`, `A-WIND`, `A-STRS`, `A-FURN`, `A-DIMS`, `A-ANNO-ROOM`, `A-TITL`), khung tên A3/A1 DXF/SVG, 3 stylesheet CSS (`technical-tcvn.css`, `presentation-pastel.css`, `audit-heatmap.css`), và tệp kiểm định thông tin BIM `arch_baseline.ids`.
3. **`AL3 — archetypes/` (Họ Mặt bằng & Module Không gian đã kiểm chứng):**
   - **Module Cụm WC chuẩn** (`wc_1400x2200`, `wc_1800x2600`, `wc_master_2400x3000`, `wc_under_stair`) đã bố trí sẵn thiết bị và kiểm đạt cửa mở + độ dốc.
   - **Module Cụm Thang bộ + Giếng trời** (`stair_u_turn`, `stair_l_shape`, `stair_straight_skylight`) đã kiểm đạt công thức bước chân $2h + b \in [600, 650]\text{ mm}$ và thông thủy $\ge 2100\text{ mm}$.
   - **Họ Mặt bằng Nhà phố / Biệt thự mẫu** có tham số co giãn và hỗ trợ lật đối xứng (`mirror_lot`).
4. **`AL4 — norms_materials/` (Tổ hợp Lớp cấu tạo, Định mức & Snapshot Bảng giá):**
   - Các hệ tường/sàn/mái đa lớp (`WALL_EXT_220`, `WALL_INT_110`, `WALL_WC_WATERPROOF`, `SLAB_ROOF_INSULATED`), khối lượng riêng vật liệu, định mức tiêu hao vật tư tham chiếu và bảng giá địa phương kèm `source_id`, `effective_from/to`, trạng thái VAT và cờ `DEMO | VERIFIED | STALE`.

#### Tầng 3: Giải Mặt bằng `CP-SAT` + Đồ thị `CellComplex` & Đặc tả `DesignSpec` (`cpsat_layout.py` + `cell_topology.py`)
- **Đơn vị chuẩn hóa:** Kích thước dài/tọa độ dùng **số nguyên milimét (`int mm`)**; tiền tệ dùng **`decimal.Decimal` VND**; diện tích/thể tích xuất báo cáo làm tròn minh bạch từ số đo chính xác.
- **Hai con đường khởi tạo `DesignSpec` linh hoạt:**
  - *Đường 1 (Nhanh & Chắc nhất cho nhà phố phổ thông):* Chọn họ mẫu gần nhất từ `AL3` → co giãn tham số theo lô đất thật + gắn module WC/Thang chuẩn.
  - *Đường 2 (Đề bài tùy biến / Sáng tạo phương án):* Cố vấn sinh `ProgramGraph` → `cpsat_layout.py` (`OR-Tools CP-SAT`) giải ra **Top-3 phương án phân bổ không gian 2D** thỏa mãn không chồng lấn, tiếp giáp đúng công năng và có mặt thoáng lấy sáng → người dùng chọn 1 phương án để chuyển thành `CellComplex`!
- **Biểu diễn `CellComplex` & Định danh `IFC GUID` bền vững:**
  - Từ phân hoạch phòng 2D, `cell_topology.py` tự động suy ra từng đoạn tường kèm `left_space_id` và `right_space_id` để gán đúng chiều dày tường (200mm ngoài nhà / 100mm ngăn phòng) và đúng lớp hoàn thiện riêng cho từng mặt tường!
  - Mọi thực thể sinh `GlobalId` IFC tất định qua `UUIDv5(project_id, logical_key)`. Sửa phòng ở Tầng 3 không bao giờ làm đổi `GUID` của Tầng 1–2, và thay đổi chiều cao tầng tự động lan truyền sang số bậc cầu thang + cao độ các tầng trên (cơ chế *Live Propagation* học từ `Higharc`).

#### Tầng 4: Trình biên dịch Kép `IFC4 + B-Rep` trong Sandbox (`ifc_builder.py` + `detail_brep.py`)
Chạy hoàn toàn bên trong container `cadfabric-arch` (`--network none`) hoặc `LocalBox`:
1. **Nhánh BIM toàn nhà (`IfcOpenShell` — chuẩn IFC4):**
   - Tạo cây phân cấp chuẩn: `IfcProject → IfcSite → IfcBuilding → IfcBuildingStorey → IfcSpace`.
   - Sinh `IfcWall`, `IfcSlab` (có lỗ mở cầu thang/giếng trời), `IfcColumn`, `IfcBeam`, `IfcStair`, `IfcRoof`, `IfcDoor`, `IfcWindow`, đục lỗ bằng `IfcOpeningElement` (`IfcRelVoidsElement` + `IfcRelFillsElement`), đặt thiết bị `IfcSanitaryTerminal` / `IfcFurniture` kèm `IfcDistributionPort`, và ghi đầy đủ `Qto_*BaseQuantities` + `IfcRelSpaceBoundary`.
2. **Nhánh Chi tiết Chế tạo Cơ khí - Kiến trúc (`build123d` / OpenCASCADE):**
   - Phát huy lợi thế độc quyền của `cadfabric`: các cấu kiện như **hệ lam chắn nắng hướng Tây, cầu thang xương cá thép tấm, lan can kính/sắt mỹ thuật, mái kính canopy** được dựng B-Rep chính xác bằng `build123d`, xuất file `.step` gửi thẳng xưởng cơ khí gia công VÀ đồng bộ hình học + `GUID` vào file `design.ifc` chung!

#### Tầng 5: Sáu (06) Cổng Kiểm Chứng Độc Lập (`arch_checks.py` + `tropical_climate.py` + `IfcTester`)
Không tin lời AI tự nhận "đã đúng"; mọi bản dựng phải chạy qua 6 cổng kiểm tất định:
- **Cổng A1 — Bảo toàn diện tích & Lưu thông (`topology_and_circulation`):** Các phòng không chồng lấn; tổng diện tích phòng + tường + ô trống khớp diện tích sàn (`< 0.1%`); đồ thị lưu thông liên thông từ cửa chính tới mọi phòng (không có phòng bị bít kín hoặc phải đi qua WC mới vào được phòng ngủ).
- **Cổng A2 — Quét va chạm Mở cửa & Vùng thao tác (`clearance_and_door_swing`):** Quét cung mở cánh cửa 2D/3D không quẹt bồn cầu/lavabo/bậc thang; hộp thao tác `clearance_box` trước thiết bị WC/bếp không bị xâm phạm; hành lang đủ rộng.
- **Cổng A3 — Cầu thang & Thông thủy đầu người (`stair_and_headroom`):** Tổng chiều cao bậc khớp cốt tầng; các bậc đều nhau; $2h + b \in [600, 650]\text{ mm}$; chiều cao thông thủy tại mép dầm/lỗ sàn tầng trên $\ge 2100\text{ mm}$.
- **Cổng A4 — Ranh đất & Chỉ giới đầu vào (`site_envelope_check`):** Không vượt ranh đất/khoảng lùi và mật độ xây dựng theo thông số người dùng nhập *(ghi rõ nhãn đối chiếu tham số đầu vào, không thay thế thẩm duyệt cấp phép)*.
- **Cổng A5 — Vi khí hậu Nhiệt đới: Nắng Tây & Phòng Mù (`tropical_climate_check`):** Kiểm tra mọi phòng ngủ/phòng khách đều có cửa sổ tiếp xúc mặt thoáng hoặc giếng trời (diện tích lấy sáng $\ge 10\%$ diện tích sàn); cảnh báo các mảng kính/phòng hướng Tây chưa có giải pháp che nắng.
- **Cổng A6 — Toàn vẹn IFC Round-trip, `IDS` & Cổng MEP (`ifc_ids_and_port_audit`):** Mở lại `design.ifc` bằng `IfcOpenShell`, chạy `ifctester` đối chiếu bộ quy tắc `arch_baseline.ids`, kiểm không mất/trùng `GUID`, và kiểm `rough-in` thiết bị vệ sinh tương thích với cổng chờ cấp/thoát nước.

#### Tầng 6: Engine Diện tích, Khối lượng 4 lớp & Dự toán Minh bạch (`qto_engine.py` + `cost_vn.py`)
1. **`AreaEngine`:** Tính tách biệt có `method_id`: diện tích đất, diện tích xây dựng trệt, tổng sàn GFA, diện tích thông thủy từng phòng NFA, ô thông tầng, và **diện tích quy đổi m² hợp đồng** (bảng hệ số móng/sàn/mái/ban công/sân chỉnh sửa được).
2. **`QTOEngine` (Khối lượng hình học ròng — Không đếm trùng):**
   - **Bê tông & Cốp pha:** Trừ giao cắt đúng thứ tự ưu tiên (Cột → Dầm → Sàn); cốp pha đo đúng diện tích mặt tiếp xúc thực.
   - **Xây, Trát & Sơn:** Tường xây tính ròng theo chiều dày (100/200) trừ lỗ mở cửa; diện tích trát/bả/sơn lấy trực tiếp từ các mặt `CellComplex` của từng phòng + má cửa.
   - **Ốp lát hoàn thiện (`TileLayout2D`):** Chia lưới viên gạch thực tế cho sàn nhà và tường WC theo khổ gạch `AL1`, tính viên nguyên, viên cắt và số thùng mua.
   - **Cốt thép:** Để `UNSPECIFIED_NEED_STRUCTURAL_DESIGN` khi chưa có thiết kế kết cấu được duyệt; chỉ tính khối lượng `kg` và tối ưu cắt cây thép 11.7m (`OR-Tools cutting stock`) khi kỹ sư nhập bảng thống kê thép.
3. **`CostEngine` (`Decimal` VND + `Scope Ledger` + `Null ≠ 0`):**
   - Xuất song song **Báo giá khái toán nhanh theo m² quy đổi** và **Dự toán chi tiết BOQ + BOM mua hàng**, tách rõ vật tư nhà thầu cấp vs. chủ nhà cấp, giữ nguyên `null` + cảnh báo đỏ cho mọi hạng mục thiếu giá.

#### Tầng 7: Smart SVG 2D, Web Viewer 3D Cắt Tầng & Diễn Họa Blender Cycles AgX
1. **Bản vẽ 2D đa định dạng (`drawings_2d.py` → Smart `.svg`, `.dxf`, `.pdf`):**
   - Xuất Mặt bằng các tầng, Mặt đứng, Mặt cắt dọc/ngang kèm thống kê cửa & diện tích phòng. Bản `.svg` nhúng `data-guid` và đổi giao diện tức thì bằng 3 tệp CSS (`technical-tcvn.css`, `presentation-pastel.css`, `audit-heatmap.css`); bản `.dxf` chia đúng Layer `AL2` mở sạch trên AutoCAD/QCAD.
2. **Khung xem 3D cắt tầng trên `viewer3d.js`:**
   - Xuất `building.glb` + `element_map.json`. Nâng cấp nhẹ `viewer3d.js` thêm thanh chọn **`Tất cả | Tầng 1 | Tầng 2 | ... | Mặt cắt Z`** (`clippingPlanes`), ẩn/hiện lớp Kết cấu/Nội thất/MEP, và đồng bộ chọn `@GUID` 3 chiều giữa **3D ↔ Mặt bằng 2D Smart SVG ↔ Bảng BOQ**.
3. **Diễn họa Kiến trúc (`blender_arch.py` — Cycles GPU + AgX):**
   - Tích hợp bầu trời vật lý **Nishita Sky** xoay đúng hướng nắng của khu đất (nắng sáng 09:00, nắng chiều 16:30, hoặc phối cảnh tối bật đèn nội thất 3000K), camera kiến trúc **Shift-Lens 2 điểm tụ** giữ thẳng tắp các cạnh đứng của tòa nhà, ảnh mặt cắt phối cảnh tầng (**3D Dollhouse Floorplan**) và video bay dạo quanh nhà (`.mp4`). Các vật thể trang trí thêm ở cảnh render (cây ngoài phố, xe, người) tự động gắn cờ `NOT_IN_BOQ_SCOPE`.

---

## 5. Thiết kế tích hợp vào mã nguồn `cadfabric` (Module, CLI, Web API & Giao diện)

### 5.1. Cấu trúc thư mục mới trong `ai-compute-fabric/tools/cad-fabric` `[THIẾT KẾ]`

Toàn bộ phần mở rộng nằm gọn trong `src/cadfabric/arch/`, `src/cadfabric/arch_libraries/` và `src/cadfabric/web_arch.py`, giữ nguyên tính mô-đun sạch của `cadfabric`:

```text
ai-compute-fabric/tools/cad-fabric/
├── src/cadfabric/
│   ├── arch/                          # [MỚI] Đường ống Kiến trúc & BIM độc lập
│   │   ├── __init__.py
│   │   ├── Dockerfile                 # Ảnh sandbox `cadfabric-arch` (python:3.12-slim + ifcopenshell + ifctester + shapely + ortools + ezdxf + build123d + openpyxl)
│   │   ├── cli.py                     # CLI `cadfabric arch ...`
│   │   ├── engine.py                  # Điều phối dự án kiến trúc (Plan, Options, Revision, SpecPatch, Build, Triage, Diff)
│   │   ├── sandbox.py                 # Tái dùng giao diện Box & LocalBox cho ảnh `cadfabric-arch`
│   │   ├── spec_schema.py             # JSON Schema `DesignSpec`, `SpecPatch`, `EpistemicStatus`, `GUID` (UUIDv5) & Live Propagation
│   │   ├── cpsat_layout.py            # Bộ giải `OR-Tools CP-SAT` sinh Top-3 phương án mặt bằng từ Đồ thị Công năng
│   │   ├── cell_topology.py           # Phân hoạch phẳng `CellComplex` (`Shapely`): phòng, tường biên chung, đồ thị lưu thông, chia gạch lát
│   │   ├── ifc_builder.py             # Trình biên dịch `IfcOpenShell` (IFC4: Project/Site/Building/Storey/Space/Wall/Slab/Opening/Port)
│   │   ├── detail_brep.py             # Cầu nối `build123d` -> STEP + IFC cho cấu kiện gia công (lam chắn nắng, thang thép, lan can, cửa)
│   │   ├── arch_checks.py             # Cổng kiểm A1..A4 & A6 (`IfcTester IDS` + kiểm va chạm mở cửa/thang/rough-in)
│   │   ├── tropical_climate.py        # Cổng kiểm A5: Nắng Tây, lấy sáng tự nhiên (Phòng mù) & thông gió giếng trời
│   │   ├── qto_engine.py              # Engine diện tích (`AreaEngine`) & bóc tách khối lượng 4 lớp (`QTOEngine`)
│   │   ├── cost_vn.py                 # Engine dự toán `Decimal` VND, `Scope Ledger`, khái toán m² & BOQ/BOM Excel/CSV
│   │   ├── drawings_2d.py             # Sinh Mặt bằng, Mặt đứng, Mặt cắt -> Smart SVG (nhúng `data-guid` + CSS), DXF, PDF
│   │   ├── viewer_bridge.py           # Xuất `building.glb` + `element_map.json` đồng bộ `viewer3d.js`
│   │   ├── blender_arch.py            # Headless Blender 4.x Cycles AgX (Nishita Sun, Shift-Lens, Dollhouse Cutaway, Video MP4)
│   │   ├── lib_store.py               # Công cụ tra cứu 4 thư viện kiến trúc (`arch_lib_search`, `arch_lib_get`)
│   │   └── prompts.py                 # System prompts cho Cố vấn (ProgramGraph/DesignSpec) & Qwen Worker (SpecPatch)
│   ├── arch_libraries/                # [MỚI] 4 thư viện Kiến trúc mặc định (`base/`) đi kèm gói cài đặt
│   │   ├── catalog/                   # AL1: Cửa, thiết bị WC/bếp, gạch ốp lát chuẩn
│   │   ├── templates/                 # AL2: Layer DXF, khung tên A3/A1, 3 tệp CSS Smart SVG, `arch_baseline.ids`
│   │   ├── archetypes/                # AL3: Họ mặt bằng nhà phố & module Cụm WC / Cụm Thang đã kiểm chứng
│   │   └── norms_materials/           # AL4: Cấu tạo tường/sàn đa lớp & định mức/giá DEMO có nhãn
│   ├── builtin_skills/                # Bổ sung 3 skill chuẩn mở dành cho Kiến trúc:
│   │   ├── arch-vietnam-townhouse/    # Bố cục nhà phố nhiệt đới VN, giếng trời, cầu thang, chống nắng Tây
│   │   ├── arch-wetroom-mep/          # Quy tắc bố trí WC, bếp, độ dốc thoát sàn, hộp gen kỹ thuật
│   │   └── arch-drawing-standards/    # Quy ước trình bày mặt bằng, mặt đứng, mặt cắt kiến trúc
│   └── web_arch.py                    # [MỚI] HTTP handlers mỏng cho UI (tương đương `web_mech.py`)
└── tests/
    ├── test_arch_golden_fixture.py    # Kiểm thử đối chiếu bộ `demo.json` / `expected.md` từ `AI-House-BIM`
    ├── test_arch_cpsat_topology.py    # Kiểm thử bộ giải mặt bằng CP-SAT & bảo toàn diện tích CellComplex
    ├── test_arch_ifc_ids_roundtrip.py # Kiểm thử tạo IFC4, mở lại kiểm GUID, opening, chạy `IfcTester` IDS
    ├── test_arch_checks_mutation.py   # Kiểm thử đột biến 6 cổng kiến trúc & vi khí hậu (cửa va bồn cầu, phòng mù, thang hụt đầu...)
    └── test_arch_cost_negative.py     # Kiểm thử âm: giá null != 0, sai đơn vị từ chối, chống tính trùng Scope Ledger
```

### 5.2. Chỉ chạm nhẹ đúng 5 điểm nối trong mã nguồn `cadfabric` hiện hữu

1. **`src/cadfabric/config.py`**: Mở rộng `design_mode` từ `("scene", "mech")` thành `("scene", "mech", "arch")`; thêm cấu hình `arch_region` và `arch_pricebook`.
2. **`src/cadfabric/docqa.py`**: Cập nhật `infer_design_mode()` nhận diện lệnh `/arch`, `/bim`, `/nha` trên khung chat.
3. **`src/cadfabric/cli.py`**: Thêm 3 dòng điều hướng lệnh con `cadfabric arch ...` sang `arch.cli.main` (giống hệt `mech` tại dòng 370).
4. **`src/cadfabric/web.py`**: Nối các route `/api/arch/*` sang `web_arch.py` và điều hướng luồng chat khi `eff_mode == "arch"`.
5. **`src/cadfabric/web_page.html` & `src/cadfabric/static/viewer3d.js`**: Thêm mục `"Kiến trúc & BIM (arch)"`, thanh cắt tầng Z-clip trên 3D viewer, và tab xem Mặt bằng Smart SVG (chuyển đổi 3 chế độ CSS) + Bảng BOQ đồng bộ `@GUID`.

### 5.3. Bộ lệnh dòng lệnh `cadfabric arch`

```bash
# 1. Khởi tạo ảnh sandbox Docker `cadfabric-arch` (hoặc kiểm tra LocalBox venv)
cadfabric arch setup

# 2. Kiểm tra schema DesignSpec, quy tắc IDS và liệt kê các trường ASSUMED / MISSING
cadfabric arch validate --project DIR

# 3. Từ yêu cầu tự nhiên (+ ảnh/file) -> sinh Top-3 phương án mặt bằng 2D hoặc lập DesignSpec rev1
cadfabric arch plan     --project DIR --request "Nhà phố 3 tầng 5x18m hướng Tây Nam, sân trước 3m, 3 PN, 3 WC" [--options 3]

# 4. Biên dịch tất định ra IFC4 + STEP chi tiết + chạy 6 cổng kiểm A1..A6 + xuất GLB & Smart SVG
cadfabric arch build    --project DIR [--rev rev1] [--mirror-lot]

# 5. Bóc tách diện tích & khối lượng 4 lớp (chạy độc lập 100%, không gọi AI)
cadfabric arch qto      --project DIR [--rev rev1]

# 6. Tính khái toán m² quy đổi & dự toán chi tiết BOQ/BOM theo bảng giá được chọn
cadfabric arch estimate --project DIR [--rev rev1] [--pricebook company_hcm_2026Q4.json]

# 7. Xuất trọn gói hồ sơ bàn giao (IFC4, Smart SVG, DXF chuẩn Layer, PDF, BOQ.xlsx, BOM.csv)
cadfabric arch export   --project DIR --format ifc,svg,dxf,pdf,boq,glb

# 8. Diễn họa kiến trúc bằng Blender Cycles AgX (mặt tiền theo hướng nắng, dollhouse cutaway, video)
cadfabric arch render   --project DIR --views facade_afternoon,floor1_dollhouse,living_room [--video]

# 9. So sánh chênh lệch diện tích, khối lượng và chi phí giữa 2 phương án trên cùng bảng giá
cadfabric arch diff     --project DIR --from rev1 --to rev2

# 10. Mở trực tiếp dự án trong cửa sổ Desktop/Web CadFabric
cadfabric arch view     --project DIR
```

---

## 6. Định vị mũi nhọn sản phẩm (MVP Wedge) & Ranh giới "Nói KHÔNG"

### 6.1. Mũi nhọn v1: **Thiết kế Phương án Kỹ thuật, Phân tích Nhiệt đới & Bóc tách Dự toán Nhà ở Dân dụng Việt Nam (Nhà phố / Liền kề / Biệt thự phố 1–5 tầng)**
- **Giải quyết đúng nỗi đau thực tế tại Việt Nam:** Hiện nay một văn phòng kiến trúc nhỏ hoặc nhà thầu thiết kế - thi công trọn gói mất 3–7 ngày để lên 2–3 phương án mặt bằng cho chủ nhà, dựng lại 3D, xuất mặt cắt và ngồi bóc khái toán/dự toán Excel (và mỗi lần chủ nhà đổi ý "dời cầu thang", "thêm phòng vệ sinh" là phải sửa tay lại cả bản vẽ lẫn file Excel dự toán).
- **Lời hứa sản phẩm của `cadfabric arch`:**
  1. Nhập kích thước đất + hướng nhà + nhu cầu phòng → nhận ngay **3 phương án mặt bằng 2D tối ưu bằng `CP-SAT`** (đã kiểm không phòng mù, thang đi lọt đầu, cửa không cấn thiết bị) trong vài chục giây.
  2. Chốt phương án → xuất ngay **mô hình BIM chuẩn `design.ifc` (IFC4)** (mở tiếp được trong Revit/ArchiCAD/SketchUp/Bonsai), **bản vẽ 2D Smart SVG/DXF/PDF**, **bảng khái toán m² + BOQ minh bạch** và **ảnh phối cảnh mặt tiền + mặt cắt tầng 3D Cycles AgX**.
  3. Chủ nhà muốn sửa chi tiết → bấm vào tường/phòng trên 2D/3D, gõ tiếng Việt → **Qwen chạy nội bộ** cập nhật lại đồng bộ cả mô hình 3D, bản vẽ 2D lẫn bảng chênh lệch tiền (`diff`) mà không lộ hồ sơ khách hàng!

### 6.2. Bảng phân định phạm vi rõ ràng (Làm ở v1 vs. Hoãn v2+ vs. Nói KHÔNG)

| Hạng mục | Giai đoạn v1 (Tập trung làm xuất sắc) | Giai đoạn v2+ (Mở rộng sau khi v1 đạt cổng) | NÓI KHÔNG tuyệt đối (Ranh giới an toàn) |
|---|---|---|---|
| **Kiến trúc & Mặt bằng** | Đất chữ nhật & đa giác (nở hậu/thóp hậu), nhà 1–5 tầng, giếng trời, thang bộ, ban công, mái bằng/mái dốc đơn, lam che nắng | Biệt thự giao mái phức tạp nhiều cấp, tầng hầm có đường dốc cong, thang máy gia đình chi tiết | Chung cư cao tầng, bệnh viện, kết cấu nhịp lớn |
| **Giải mặt bằng tự động** | Họ mẫu tham số `AL3` + Bộ giải `OR-Tools CP-SAT` sinh Top-3 phương án mặt bằng vuông góc/lưới trục | Tối ưu hình học đa giác xiên phức tạp bằng thuật toán tiến hóa / đồ thị `TopologicPy` 3D đầy đủ | Dùng Diffusion sinh ảnh mặt bằng 2D bitmap mờ không có kích thước kỹ thuật |
| **Gạch xây & Ốp lát** | Xây tường tính giải tích ròng + định mức; **chia lưới viên thực tế cho gạch lát sàn & ốp WC** | Ghép vân đá đối xứng (bookmatch), lát xương cá phức tạp | Cắt Boolean 3D từng viên gạch ống xây thô toàn nhà |
| **Kết cấu & Cốt thép** | Cột/dầm/sàn theo tiết diện sơ bộ (`CONCEPT_PLACEHOLDER`) hoặc do kỹ sư nhập; bóc bê tông & cốp pha chính xác | Nhập bảng thống kê thép (BBS) đã duyệt → dựng `IfcReinforcingBar` + tối ưu cắt thép cây 11.7m | **Cấm AI tự tính kết cấu chịu lực, tự giảm thép hoặc phát hành bản vẽ kết cấu thi công** |
| **Điện nước (MEP)** | Khai báo trục hộp kỹ thuật (`MEP Shaft`), gắn cổng `Port` thiết bị WC/Bếp, kiểm khoảng cách & `rough-in` bồn cầu | Tự động đi tuyến ống cấp/thoát nhánh trong sàn âm WC, đếm phụ kiện co/tê/van khóa | **Cấm LLM tự chọn tiết diện cáp tổng, CB bảo vệ hoặc tính toán thủy lực trục chính** |
| **Dự toán & Giá** | 2 chế độ (m² quy đổi & BOQ/BOM); `Decimal` VND; luật `Null ≠ 0`; nạp CSV/JSON bảng giá công ty | Trợ lý đối chiếu công bố giá vật liệu Sở Xây dựng theo quý (có người duyệt) | Tự scrape web không phép hoặc để LLM tự đoán mò đơn giá thị trường |

---

## 7. Lộ trình triển khai theo giai đoạn (M0 → M5), Cổng nghiệm thu & Quản trị rủi ro

### 7.1. Bảng lộ trình 6 mốc triển khai (Milestones & Exit Gates)

| Mốc | Hạng mục triển khai cụ thể | Cổng nghiệm thu bắt buộc (Exit Gate — phải có bằng chứng test chạy thật) |
|---|---|---|
| **M0: Spike Hạ tầng, Schema & Golden Fixture** | 1. Đóng gói ảnh Docker `cadfabric-arch` (`ifcopenshell`, `ifctester`, `shapely`, `ortools`, `ezdxf`, `build123d`, `openpyxl`) + `LocalBox`; đo RAM & tốc độ khởi động.<br/>2. Chốt `design_spec.schema.json` v0.1, `sources.lock.json`, luật `GUID` UUIDv5.<br/>3. Viết `qto_engine.py` + `cost_vn.py` nền tảng và CLI `validate / qto / estimate`. | - `cadfabric arch setup` chạy sạch, không đụng môi trường `cadquery` của host.<br/>- Chạy khớp **100% đáp án tính tay độc lập** trong `examples/demo.json` & `expected.md` của gói `AI-House-BIM-v0.1.zip` (tường net `13.0 m²`, gạch mua `929 viên`, tiền `1.393.500 VND`, vữa `0.238776 m³`, thép D12 `8.87814 kg`, tổng thiết bị WC `10.700.000 VND`).<br/>- Pass toàn bộ **Negative Tests** (`null` giá không thành `0`, sai đơn vị bị từ chối). |
| **M1: Lõi `CellComplex` + `IFC4` + Smart SVG cho 1 Tầng & 1 Cụm WC** | 1. Xây dựng `cell_topology.py` + `ifc_builder.py`: phân hoạch phòng, tự động gán tường ngoài/trong, đục lỗ cửa `IfcOpeningElement`, phòng `IfcSpace` và thiết bị WC từ `AL1`.<br/>2. Viết cổng kiểm `A1` (bảo toàn diện tích), `A2` (va chạm mở cửa & clearance WC), `A6` (`IfcTester` IDS).<br/>3. Xuất `design.ifc`, mặt bằng **Smart SVG (3 giao diện CSS)** + `.dxf`, và `building.glb` + `element_map.json`. | - Mở lại `design.ifc` bằng `IfcOpenShell` & `IfcTester`: đạt 100% quy tắc `arch_baseline.ids`, cửa gắn đúng quan hệ `Void/Fill`, sai lệch khối lượng `< 0.1%`.<br/>- Cố ý đặt bồn cầu cản cánh cửa → cổng `A2` bắt lỗi chính xác.<br/>- Chạy lại `build` 2 lần không đổi spec → `IFC GUID` giống hệt 100%. |
| **M2: Bộ giải Mặt bằng `CP-SAT` + Nhà Phố Nhiều Tầng + Cổng Khí Hậu Nhiệt Đới** | 1. Xây dựng `cpsat_layout.py` sinh **Top-3 phương án mặt bằng** từ `ProgramGraph`.<br/>2. Mở rộng nhà nhiều tầng, giếng trời, ban công, cầu thang bộ + cổng `A3` ($2h+b$, thông thủy $\ge 2100\text{ mm}$), `A4` (ranh đất) và `A5` (`tropical_climate.py` bắt lỗi phòng mù & nắng Tây).<br/>3. Nối `detail_brep.py` (`build123d`) dựng hệ lam chắn nắng & lan can.<br/>4. Nâng cấp `viewer3d.js` (thanh cắt tầng Z-clip) + đồng bộ chọn `@GUID` giữa 3D, Smart SVG 2D và bảng BOQ + sửa nhanh `SpecPatch` bằng Qwen local + lệnh `arch diff`. | - Với 5 đề bài nhà phố khác nhau (`4×14m`, `5×18m`, `5×20m`, `6×15m`, đất nở hậu), `CP-SAT` giải ra phương án hợp lệ trong `< 3 giây`, không chồng lấn, không có phòng ngủ mù.<br/>- Thay đổi chiều cao tầng 1 → cầu thang và cao độ tầng trên tự động cập nhật (*Live Propagation*).<br/>- Sửa 1 tường/cửa qua `@GUID` bằng Qwen local giữ nguyên `GUID` các tầng khác; `arch diff` báo đúng chênh lệch tiền. |
| **M3: Hồ Sơ Bản Vẽ Kiến Trúc Đầy Đủ & Diễn Họa Cycles Mặt Trời Thực** | 1. Hoàn thiện `drawings_2d.py`: Mặt bằng các tầng, Mặt đứng chính/bên, Mặt cắt dọc qua thang & WC, thống kê cửa, khung tên tự động, xuất PDF/DXF sạch.<br/>2. Xây dựng `blender_arch.py`: Nishita Sun theo hướng đất, camera `shift_y` 2 điểm tụ, render mặt cắt tầng 3D (`dollhouse`) và video walkthrough MP4. | - Mở tệp `.dxf` trên QCAD/LibreCAD/AutoCAD: đúng chuẩn Layer `AL2`, chữ tiếng Việt rõ, kích thước đo lại khớp `DesignSpec` tới `1 mm`.<br/>- Render mặt tiền nắng chiều và mặt cắt tầng bằng Cycles GPU AgX không làm lệch kích thước cấu kiện. |
| **M4: Hoàn Thiện 4 Thư Viện, Chia Gạch Ốp Lát & Đồ Thị Cổng MEP** | 1. Nạp dữ liệu chuẩn có nguồn cho `AL1..AL4` (3 gói vật tư Tiết kiệm / Tiêu chuẩn / Cao cấp + cơ chế nạp thư viện riêng `company/`).<br/>2. Hoàn thiện `TileLayout2D` tính gạch lát sàn/ốp WC thực tế.<br/>3. Thêm đồ thị `Port` cấp/thoát nước từ thiết bị về hộp gen kỹ thuật + kiểm đổi SKU lệch `rough-in`. | - Đổi mã bồn cầu sai tâm thoát sàn (`300 mm` vs `400 mm`) → cảnh báo ngay lỗi tương thích lắp đặt và chênh lệch giá/phụ kiện.<br/>- 100% mã vật tư trong BOM truy được về nguồn `AL1/AL4`, số mã do LLM tự bịa = `0`. |
| **M5: Kiểm Chứng Đối Chiếu Dự Án Thực Tế (Pilot Nghiệm Thu)** | Đưa 2–3 hồ sơ nhà phố đã được Kiến trúc sư thiết kế và QS bóc dự toán thực tế vào chạy đối chiếu độc lập trên `cadfabric arch`. | - Đối chiếu diện tích sàn, khối lượng bê tông/xây trát/ốp lát giữa phần mềm và hồ sơ QS thật; mọi sai lệch `> 2%` phải truy nguyên và giải thích rõ bằng quy tắc đo bóc. |

---

### 7.2. Quản trị rủi ro kỹ thuật & Pháp lý

| # | Rủi ro | Mức độ | Biện pháp phòng ngừa trong thiết kế |
|---|---|---|---|
| **1** | **LLM nhẩm tọa độ mặt bằng bị chồng phòng hoặc tạo phòng méo dị dạng** | Cao | **Không để LLM tính tọa độ:** LLM chỉ sinh đồ thị quan hệ phòng (`Bubble Graph`), việc giải tọa độ do `OR-Tools CP-SAT` đảm nhiệm kèm ràng buộc tỷ lệ khung hình phòng và kiểm tra lại bằng `CellComplex`. |
| **2** | **Xung đột thư viện C++ (`IfcOpenShell` vs `CadQuery/OCP`) làm hỏng `cadfabric` hiện tại** | Cao | Đóng gói tách biệt hoàn toàn trong container `cadfabric-arch` (hoặc venv phụ `CADFABRIC_ARCH_PYTHON`). Không thêm bất kỳ gói C++ nặng nào vào `pyproject.toml` gốc của `cadfabric`. |
| **3** | **Bản vẽ 2D xuất từ cắt 3D bị rối nét tam giác, chữ kích thước đè lên nhau** | Trung bình – Cao | Sinh mặt bằng trực tiếp từ **hình học tô-pô 2D sạch của `CellComplex`** ra **Smart SVG + DXF** (đường thẳng, cung tròn chuẩn CAD, thuật toán xếp tầng đường dim tự động tránh đè nhãn), chỉ dùng phép cắt chiếu 3D cho các cấu kiện đặc biệt trên mặt cắt/mặt đứng. |
| **4** | **Rủi ro trách nhiệm pháp lý nếu chủ nhà đem bản vẽ AI ra xây thẳng không có kỹ sư** | Rất cao | Mọi khung tên bản vẽ PDF/DXF và trang bìa Excel BOQ tự động in đóng dấu cảnh báo rõ: *"HỒ SƠ PHƯƠNG ÁN KIẾN TRÚC & KHÁI TOÁN KỸ THUẬT — Không thay thế Hồ sơ Thiết kế Kỹ thuật Thi công, Thẩm tra Kết cấu chịu lực, PCCC và Giấy phép Xây dựng"*, kèm bảng kê chi tiết mọi mục đang ở trạng thái `ASSUMED` / `MISSING`. |
| **5** | **Bảng giá vật tư địa phương hết hạn gây lệch dự toán** | Trung bình | Lưu `effective_to` bắt buộc trên từng snapshot giá trong `AL4`; quá hạn tự động gắn cờ `STALE` và hiện cảnh báo cam trên bảng dự toán. |

---

### 7.3. Năm (05) quyết định kiến trúc cần Chủ dự án chốt trước khi khởi động M0

1. **Vị trí tích hợp mã nguồn:** Đặt trực tiếp thành chế độ thứ 3 tại `ai-compute-fabric/tools/cad-fabric/src/cadfabric/arch/` (để dùng chung ngay một cửa sổ `CadFabric App` cho cả Cơ khí, Đồ họa 3D và Kiến trúc), hay tách sang repo/gói riêng kiểu `cadfabric-arch/` giống như `cadfabric-onprem/`?
2. **Phân khúc công trình ưu tiên số 1 ở M1–M2:** Chốt khóa mục tiêu đầu tiên là **Nhà phố / Liền kề Việt Nam (ngang 4–6m, cao 1–5 tầng, có giếng trời)**, hay bạn muốn nhắm tới loại hình khác (nhà vườn 1–2 tầng ở tỉnh, cải tạo nội thất căn hộ chung cư, hoặc nhà xưởng khung thép tiền chế — vốn rất gần với mảng cơ khí sẵn có)?
3. **Chính sách gọi Cố vấn (Online vs. 100% Air-Gapped):** Cho phép gọi Cố vấn mạnh (Claude / AGY / Codex) ở bước phân tích đề bài / ảnh mặt tiền đầu tiên rồi Qwen local xử lý toàn bộ các vòng sửa sau, hay yêu cầu chạy **100% Offline ngay từ bước đầu bằng Qwen local + Bộ giải `CP-SAT` + Thư viện `AL3`**?
4. **Bộ tiêu chuẩn Layer & Khung tên mẫu (`AL2`):** Bạn đã có sẵn một bộ file CAD (`.dxf`/`.dwg`) nhà phố mẫu của kiến trúc sư Việt Nam mà bạn ưng ý về nét vẽ/khung tên để lấy làm chuẩn vàng cho `AL2` ngay ở M0 chưa?
5. **Nguồn dữ liệu đơn giá khởi điểm (`AL4`):** Giai đoạn M0–M2 chỉ nạp bộ đơn giá tham khảo gắn nhãn `DEMO` + mở tính năng nhập file Excel/CSV báo giá của nhà thầu, hay cần xây luôn công cụ nạp định mức/đơn giá công bố của một địa phương cụ thể (ví dụ TP.HCM hoặc Hà Nội)?

---

## 8. Nguồn tham khảo & Nghiên cứu đối chiếu

1. **Gói đặc tả đầu vào của dự án:** `AI-House-BIM-Specification.md` & `AI-House-BIM-v0.1.zip` (`schemas/project.schema.json`, `examples/demo.json`, `examples/expected.md`).
2. **Mã nguồn & tài liệu nội bộ hệ sinh thái AICF:** `ai-compute-fabric/tools/cad-fabric` (`v0.19.7`), `cadfabric-onprem/KE_HOACH_CADFABRIC_ONPREM.md` (`v2.8`), `KE_HOACH_HAI_AGENT_QWEN_CODEX_CAD.md`.
3. **Nền tảng Generative BIM & Không gian thương mại tiêu biểu:**
   - **Higharc** — Kiến trúc biểu diễn nhà ở dạng đồ thị không gian tham số (*Home as a Spatial Graph*), tự động lan truyền thay đổi sang bản vẽ thi công và BOM: https://www.higharc.com/
   - **TestFit & Finch 3D** — Tối ưu hóa mặt bằng công năng và chỉ tiêu quy hoạch thời gian thực đa phương án: https://www.testfit.io/ · https://www.finch3d.com/
   - **Hypar** — Kiến trúc biên dịch hàm thiết kế tòa nhà từ JSON Schema mở (`Elements`): https://hypar.io/
   - **Snaptrude & Rayon.design** — Thiết kế mặt bằng từ không gian phòng (*Space-first BIM*) và trình bày bản vẽ kiến trúc 2D hiện đại trên trình duyệt: https://www.snaptrude.com/ · https://www.rayon.design/
4. **Hệ sinh thái OpenBIM & Hình học Tô-pô mã nguồn mở:**
   - **IfcOpenShell, Ifc5D, IfcTester (`IDS` standard) & Bonsai (BlenderBIM)** — Tạo mô hình IFC4, kiểm định thông tin bằng buildingSMART IDS và xuất bản vẽ 2D Smart SVG định kiểu bằng CSS: https://docs.ifcopenshell.org/ · https://bonsaibim.org/
   - **TopologicPy** — Mô hình hóa Tô-pô phi đa tạp (*Non-Manifold Topology: CellComplex, Cell, Shared Face, Space Syntax*) cho quy hoạch không gian kiến trúc và kết nối IFC: https://topologic.app/ · https://topologicpy.readthedocs.io/
   - **Google OR-Tools (`CP-SAT`)** — Bộ giải ràng buộc nguyên 2D (`AddNoOverlap2D`, ràng buộc kề cạnh & cắt vật tư `Cutting Stock`): https://developers.google.com/optimization/cp/cp_solver
5. **Bài báo khoa học & Benchmark AI-BIM mới nhất (2024–2026):**
   - Du, C.-Y., Esser, S., Nousias, S., & Borrmann, A. (2025/2026). *"Text2BIM: Generating Building Models Using a Large Language Model-based Multi-Agent Framework."* Technical University of Munich, *ASCE Journal of Computing in Civil Engineering*.
   - Nithyanantham, B. K., et al. (2025). *"MCP4IFC: IFC-Based Building Design Using Large Language Models."* *arXiv:2511.05533*.
   - Yang, Y., et al. (2024). *"Holodeck: Language Guided Generation of 3D Embodied AI Environments."* *CVPR 2024* (Kiến trúc LLM lập đồ thị quan hệ không gian + bộ giải ràng buộc va chạm tất định).
   - Shabani, M. A., et al. *"HouseDiffusion: Vector Floorplan Generation via a Diffusion Model with Discrete and Continuous Denoising."* *CVPR*.
