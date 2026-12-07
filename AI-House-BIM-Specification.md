# AI House BIM — Engineering-first design & construction estimation
**Đặc tả triển khai v0.1 | 06/12/2026 | Việt Nam**

Mục tiêu: AI thiết kế nhà từ ảnh/yêu cầu, tạo mô hình kỹ thuật có kích thước, bố trí từng phòng và thiết bị có thể mua, bóc tách vật tư đến cấp viên/thanh/chiếc khi đủ thông tin, dự toán và xuất bản vẽ. Blender chỉ diễn họa từ mô hình kỹ thuật đã duyệt. Tài liệu là đặc tả và fixture kiểm thử, không phải phần mềm đã triển khai, không phải hồ sơ xây dựng.

## Bắt đầu
1. Mở `CLAUDE.md` (Codex đọc `AGENTS.md`).
2. Đọc `docs/01_PRODUCT.md` và `02_ARCHITECTURE.md`.
3. Khóa schema, triển khai fixture nhỏ, chạy kiểm thử trước khi mở rộng.
4. Theo dõi milestone, nguồn và gate trong `docs/09_IMPLEMENTATION.md` và `10_REFERENCES.md`.

| File | Nội dung |
|---|---|
| 01_PRODUCT | Yêu cầu, vai trò, màn hình, phạm vi |
| 02_ARCHITECTURE | Kiến trúc, dữ liệu gốc, giao tiếp công cụ |
| 03_BUILDING | Thiết kế tham số, BIM, mặt bằng, diện tích |
| 04_QUANTITY | Gạch, thép, bê tông, hoàn thiện, BOM |
| 05_ROOMS_MEP | Phòng, WC, bếp, điện nước, phụ kiện |
| 06_COST_VIETNAM | Định mức, đơn giá, BOQ, mua hàng |
| 07_DATA_API | Data contract, API/CLI, provenance |
| 08_DRAWING_RENDER | CAD, IFC, Blender, web viewer |
| 09_IMPLEMENTATION | Multi-agent, roadmap, test và nghiệm thu |
| 10_REFERENCES | Repo, tiêu chuẩn, nguồn chính thức, giới hạn |
| examples/ | Fixture minh họa có kết quả mong đợi, không phải nhà thực |
| schemas/ | Schema JSON đầu vào mẫu |

Quyết định kỹ thuật đề xuất (chưa phải yêu cầu cứng): Python cho worker CAD/BIM, Rust tùy chọn cho dịch vụ/CLI, IFC4 cho MVP, SQLite cho local và PostgreSQL cho multiuser, TypeScript cho viewer. Chỉ đưa thêm tool sau khi chứng minh cần thiết. Không sử dụng giá demo như giá thị trường.


---

# Hướng dẫn bắt buộc cho AI triển khai

## Mission
Xây dựng AI House BIM theo tài liệu trong `docs/`. Quy trình giống build123d → STEP → Blender trong cơ khí, nhưng đối với nhà: thiết kế tham số → IFC/BREP → bóc khối lượng và bản vẽ → Blender. AI không tự tạo con số kỹ thuật không có nguồn.

## Quy tắc không được vi phạm
- Không suy ra kích thước thật, phòng bên trong hoặc kết cấu từ một ảnh mặt tiền. Gắn trạng thái `ASSUMED`/`MISSING`; yêu cầu xác nhận trước khi chuyển sang hồ sơ kỹ thuật. Không phát hành hồ sơ thi công chỉ từ AI.
- Geometry, quantity, giá, định mức và render là các lớp khác nhau. Không dùng mesh render để tính khối lượng chính thức. Không dùng LLM làm máy tính. Không hardcode giá thị trường, hệ số diện tích, cấp phối, thép chịu lực hoặc định mức chưa kiểm chứng.
- IFC GUID ổn định qua sửa đổi; nguồn dữ liệu và phiên bản phải truy xuất được. Không âm thầm mất cấu kiện khi chuyển định dạng; tạo báo cáo mapping và kiểm tra round-trip.
- Tách QTO net, consumption, purchase và cost; tránh tính trùng vật tư đã nằm trong đơn giá trọn gói. Dữ liệu thiếu là null + issue, không tự biến thành 0.
- Thép/kết cấu/điện nước cần đầu vào và kiểm tra của chuyên gia. Không tối ưu bằng cách tự giảm thép, móng, dầm, cột hoặc bỏ phụ kiện an toàn.
- Chỉ sử dụng thư viện sản phẩm theo điều khoản cấp phép. Mã sản phẩm, phụ kiện, giá, thời điểm và điều kiện thuế phải có nguồn. Không scrape khi không được phép.
- Dữ liệu mẫu có nhãn DEMO. Test PASS chỉ khi thực sự chạy và lưu log. Không nói đã triển khai tính năng nếu mới có mock, schema, TODO hoặc ảnh render.

## Trình tự làm việc
1. Đọc docs và tạo `STATUS.md`, `DECISIONS.md`, `SOURCES.lock.json`; kiểm tra môi trường, API và giấy phép từng dependency; pin phiên bản sau spike thực nghiệm.
2. Xây domain schema, unit system, revision, provenance. Lập bộ test số học độc lập trước.
3. Triển khai CLI deterministic cho fixture tường + WC + diện tích; xuất BOQ CSV/JSON. So sánh bằng phép tính tay trong examples.
4. Tạo IFC thật bằng IfcOpenShell, mở lại và kiểm tra GUID, opening, quantity, room containment; thử Bonsai/FreeCAD; ghi bằng chứng. Sau đó xuất GLB/ảnh, không làm ngược.
5. Mở rộng tới nhà nhiều tầng, thiết bị catalog, MEP, rebar theo bản thiết kế duyệt, dự toán Việt Nam và UI. Từng milestone phải đạt gate trong 09.
6. Không chạy song song các agent chỉnh cùng schema; lead duyệt interface và migration. Mỗi agent có nhánh, tests, phạm vi file, log và commit riêng.

## Khi hoàn thành một sprint
Báo cáo: task đã làm, file thay đổi, lệnh tái lập, test thật (pass/fail/skipped), dữ liệu nguồn, sai lệch, giới hạn, bước tiếp theo. Chỉ đánh dấu DONE khi acceptance đạt. Nếu thiếu dữ liệu thực, làm fixture có nhãn và báo BLOCKED đối với chức năng thật.

## Lệnh dự kiến (chưa tồn tại trong gói tài liệu)
`house validate input.json`, `house build input.json --out build/`, `house qto build/`, `house estimate build/ --pricebook prices.json`, `house export build/ --format ifc,dxf,glb`, `house render build/`. Implement và test CLI theo docs/07; không giả lập kết quả thành dữ liệu thật.


---

# 01 — Product specification

## Đích sản phẩm
Một người dùng nhập ảnh tham khảo, kích thước đất, số tầng, công năng, địa điểm, ngân sách; AI đề xuất phương án nhà, chỉnh sửa bằng ngôn ngữ tự nhiên, tạo model kỹ thuật rồi hiển thị mô hình 3D. Người dùng bấm vào một phòng, tường, viên gạch hoặc bồn cầu để xem mã, kích thước, vật liệu, đơn giá và tác động khi thay thế. Có hai chế độ báo giá: nhanh theo m² quy đổi và chi tiết theo công tác/vật tư. Hai kết quả phải hiện riêng, không cộng lẫn.

## Đầu vào và mức độ tin cậy
- Site: kích thước, ranh đất, cao độ, hướng, địa chỉ cấp tỉnh/huyện phục vụ giá; khảo sát hiện trạng, quy hoạch, chỉ giới, yêu cầu pháp lý, địa chất khi có.
- Program: tầng, phòng, số người, công năng, diện tích mong muốn, yêu cầu tiếp cận, ánh sáng/thông gió, ngân sách và mức hoàn thiện.
- Reference: ảnh, bản vẽ CAD/IFC, kích thước chuẩn đo thực tế, tài liệu kết cấu và MEP đã duyệt.
- Catalog: sản phẩm thật, bản vẽ hãng, vật liệu, giá và điều kiện cung ứng; cho phép placeholder nhưng không dùng làm báo giá chốt.
- Phân loại dữ liệu: VERIFIED (có nguồn kiểm tra), USER_CONFIRMED, ASSUMED, MISSING. Approval kỹ sư là trạng thái riêng, không suy từ VERIFIED.

## Các chế độ
Concept: đề xuất hình thức, layout và khoảng giá; gắn cờ giả định. Design: mô hình tham số có kích thước, room schedule, kiểm tra xung đột. Estimate: khối lượng đo + định mức + báo giá có nguồn, hiển thị phần thiếu. Detailed: cấu kiện/thiết bị, phụ kiện, BBS, thi công/lắp đặt khi đủ hồ sơ được duyệt. Procurement: mã hàng và quy cách mua, lịch giao, không tự đặt hàng. As-built: ghi nhận thực tế, thay đổi, bảo trì (sau MVP).

## Vai trò và quyền
Chủ nhà: yêu cầu, xem, chọn phương án và thiết bị, duyệt ngân sách. Kiến trúc sư: layout/kiến trúc và duyệt bản vẽ. Kỹ sư kết cấu: hồ sơ chịu lực và cốt thép. Kỹ sư MEP: sizing, routing và kiểm tra mạng. QS/dự toán: quy tắc đo, định mức, BOQ và giá. Nhà thầu: biện pháp, hao hụt, đơn giá hợp đồng. Nhà cung cấp: catalogue/quote theo quyền; không sửa thiết kế. Admin: nguồn, phiên bản, audit. AI chỉ tạo proposal/patch, không ký duyệt thay chuyên gia.

## UX đề xuất
- Project overview: mặt tiền, tổng sàn, diện tích quy đổi, budget, phần đã có giá, phần thiếu giá, trạng thái duyệt.
- Split view: cây tầng/phòng/cấu kiện, 3D và bảng BOQ đồng bộ selection GUID; chế độ cutaway, mặt cắt, hide/show MEP, exploded, isolate.
- Room editor: mặt bằng 2D có kích thước; thiết bị, khoảng trống sử dụng, cổng điện/nước; gói tiết kiệm/tiêu chuẩn/cao cấp; thay đổi SKU và xem chênh lệch.
- Cost: drill-down công trình → tầng → phòng → công tác → vật tư/SKU → nguồn giá; toggle VAT, vận chuyển, nhân công, dự phòng theo scope.
- Change comparison: hiển thị trước/sau diện tích, khối lượng, giá, các lỗi phát sinh; phê duyệt rồi commit revision.
- Export center: IFC, DXF, PDF, BOQ Excel/CSV, BOM mua hàng, BBS, GLB, render/video. Không phát hành dưới nhãn thi công nếu chưa qua gate.

## Phạm vi mẫu
Nhà phố nhiều tầng, có cửa hàng trệt nếu người dùng muốn, phòng khách/bếp/ngủ/WC, cầu thang, ban công, sân thượng. Ảnh đã thảo luận chỉ là mẫu mặt tiền: lam, kính, cây xanh, biển hiệu; không cung cấp kích thước hay bố trí phía sau. Không giả định đã khảo sát. MVP ưu tiên 1 tầng + 1 WC trước, sau đó nhân rộng nhiều tầng và hệ kết cấu được cung cấp.


---

# 02 — Kiến trúc kỹ thuật

```mermaid
flowchart TD
 A[Ảnh, yêu cầu, khảo sát] --> B[AI planner: typed patch]
 B --> C[DesignSpec + Revision + Source registry]
 C --> D[Geometry workers: IfcOpenShell, build123d]
 D --> E[IFC + optional STEP/BREP]
 E --> F[Validation & QTO]
 C --> G[Catalog / Norm / Price snapshots]
 F --> H[BOQ, BOM, procurement]
 G --> H
 E --> I[DXF, PDF, GLB, Blender]
 H --> J[UI, báo giá, diff]
 I --> J
```

## Nguồn sự thật và vòng chỉnh sửa
DesignSpec (JSON có schema, tham số + relationships + overrides) là nguồn authoring của MVP; IFC là mô hình kỹ thuật chuẩn trao đổi và snapshot bất biến của revision đã build. STEP cho chi tiết cơ khí; file BLEND/GLB/DXF là dẫn xuất. Đừng để cả IFC và JSON tự sửa độc lập: nhập IFC ngoài tạo một revision mới, có mapping và review; chỉ hỗ trợ chỉnh sửa round-trip khi test chứng minh. Không coi IFC tự động là thiết kế tham số đầy đủ.

### Stack
- IfcOpenShell Python API: IFC4 MVP, spatial hierarchy, material, openings, type/occurrence, geometry, quantity, cost. Thử IFC4.3 theo nhu cầu trao đổi; không mặc định mọi viewer đều hỗ trợ.
- build123d: chi tiết cửa, lam, khung, phụ kiện chế tạo và hình học BREP; chuyển bằng adapter có kiểm chứng đơn vị/tọa độ/thể tích. Không mặc định chuyển STEP trực tiếp thành IFC có ngữ nghĩa. Nếu cần mesh IFC thì vẫn giữ BREP và mapping ở dữ liệu nguồn.
- FreeCAD/Bonsai: kiểm tra trực quan và đối chiếu; FreeCAD Reinforcement là adapter tùy chọn cho BBS. Không bắt buộc GUI cho runtime.
- Ifc5D và cost API: tận dụng QTO/cost utilities; engine định mức Việt Nam tự phát triển, không kỳ vọng có sẵn đầy đủ.
- OpenCascade (qua bindings) và polygon kernel (Shapely hoặc tương đương): boolean, mặt cắt, diện tích; dùng dung sai được cấu hình và báo cáo.
- Python workers chạy riêng môi trường dependency (IFC, OCC, Blender, FreeCAD) nếu ABI xung đột; orchestrator gọi process qua JSON/manifest. Rust service tùy chọn, không port kernel trong MVP. DB SQLite local; PostgreSQL nếu multiuser. Web viewer That Open/Three.js; có thể dùng UI khác theo nhu cầu.
- OpenSeesPy/Code_Aster tùy chọn cho phân tích kết cấu; không đồng nghĩa đã thiết kế thép đúng tiêu chuẩn. Gate độc lập do kỹ sư kiểm tra.

## Module boundaries
`domain`, `geometry`, `ifc_adapter`, `catalog`, `rooms`, `mep`, `structure_import`, `qto`, `norms`, `pricing`, `procurement`, `checks`, `drawings`, `render`, `api`, `viewer`, `tests`. Mỗi module input/output typed; không đọc giá trực tiếp từ geometry. Artifact manifest chứa revision, tool/version, checksum, mapping, warnings, build status. Incremental rebuild theo dependency DAG; cache theo hash input và version. MEP/kết cấu phải đánh dấu dirty khi đổi layout/diện tích/tải trọng.

## Đơn vị và chính xác
Canonical lengths integer mm hoặc decimal m theo schema; boundary adapter chuyển đơn vị rõ ràng, area m², volume m³, mass kg, tiền VND decimal/integer. Không dùng float cho tiền; quy tắc làm tròn theo line/tax được version hóa. Hình học có tolerance được thử nghiệm (ví dụ 1 mm ở MVP, không phải dung sai thi công). Mốc tọa độ site/local, Z-up; lưu transform của từng tầng và cấu kiện. Không dùng diện tích từ pixel hoặc mesh render làm QTO chính thức.


---

# 03 — Building, layout và diện tích

## Pipeline authoring
1. Parse brief thành DesignSpec có nguồn và issues; nếu ảnh: tách nhà trung tâm, xác định mặt đứng/đường nét/cửa/ban công, gắn giả định cho tỷ lệ. Chỉ scale khi có kích thước thực. Ảnh không đủ suy ra chiều sâu, hệ chịu lực hoặc phòng.
2. Định nghĩa site, grid, cao độ, tầng, footprint polygon, khoảng lùi và vùng không được xây từ dữ liệu đã xác nhận. Cho phép nhà không vuông, giếng trời, thông tầng, cầu thang, sân, mái, tầng lửng.
3. Room graph: yêu cầu adjacency, diện tích min/max được cung cấp, circulation, cửa, ánh sáng; sinh phương án bằng constraint solver/heuristic và kiểm tra polygon overlaps. Không xem solver là phê duyệt quy chuẩn.
4. Tạo wall baseline + layer thickness, chiều cao, junction rules; tạo opening boolean cho cửa/cửa sổ; dùng quan hệ IFC void/fill. Mô hình slab có polygon và holes; cầu thang có bậc và chiếu nghỉ; facade lam/kính/planter/signage có cấu kiện riêng. Cột/dầm/móng lấy từ thiết kế được duyệt hoặc placeholder concept.
5. IFC hierarchy IfcProject → IfcSite → IfcBuilding → IfcBuildingStorey; IfcSpace cho phòng. IfcWall, IfcSlab, IfcColumn, IfcBeam, IfcFooting, IfcRoof, IfcStair, IfcDoor, IfcWindow; IfcOpeningElement và relation. Lưu type, material, classification, GUID, revision. Không đếm cả type và occurrence.
6. Kiểm tra solid, giao cắt, lỗ mở, tầng, connectivity, object count, boundary; ghi issue theo GUID. Lưu quantity set đúng schema khi có; custom quantity gắn ruleset/version.

## Area Engine
Các diện tích khác nhau phải có method ID: site area, footprint, gross floor, net room, usable, external/balcony, void, roof actual surface, contract-equivalent. Đo polygon ở mặt phẳng/độ cao quy định; loại/trừ lỗ mở và khoảng thông tầng theo rule được chọn; không suy diện tích sàn chỉ từ đất. Không cộng diện tích phòng thành gross nếu thiếu tường và giao thông. Đối chiếu các phần rời nhau và không đếm hai lần.

Contract equivalent = tổng từng diện tích thành phần × hệ số hợp đồng; móng, mái, ban công, tầng lửng, sân có rule riêng. Hệ số không phải giá trị pháp lý mặc định. Ví dụ DEMO: 4 sàn 100 m² = 400 m²; móng 100×0,5 và mái 100×0,3 = 80 m²; tổng quy đổi 480 m²; 6 triệu/m² → 2,88 tỷ theo scope giả định. Không cộng kết quả này với dự toán chi tiết.

## Structural interface
Nhập structural design revision có nguồn: section, concrete class, material, reinforcement schedule, cover, anchorage, lap, bending, loads, geotechnical assumptions. Tạo IfcReinforcingBar/nhóm có multiplicity rõ. Kiểm tra geometry/cover/collision theo thông số duyệt; tách kiểm tra structural analysis, code compliance và người phê duyệt. Khi thêm tầng, đổi nhịp hoặc tải: invalidation toàn bộ vùng ảnh hưởng; không báo giá chốt khi phần chịu lực chưa xác định.

## Output
Mặt bằng có kích thước và room labels, mặt đứng, mặt cắt, schedule cửa, diện tích theo tầng, bảng vật liệu, danh sách issues, IFC; revision change map. Dữ liệu thiếu phải xuất rõ ra report.


---

# 04 — Quantity takeoff, vật tư và BOM

## Bốn lớp số lượng
1. Geometry QTO: khối lượng hình học gross/net, deduction, method, GUID và revision.
2. Consumption: khối lượng thi công từ QTO × định mức/cấp phối được duyệt hoặc BOM cấu kiện. Hao hụt đã nằm trong định mức phải có flag.
3. Purchase: quy cách mua (bao, thùng, cây, cuộn), làm tròn, cut plan, vật tư tồn kho, hao hụt bổ sung có lý do.
4. Cost: số lượng theo scope × đơn giá đúng đơn vị. Một line có price basis (work, material, installed, purchase); không tính hai lần.

## Brick Engine
Input: net wall polygons, thickness/layers, openings, junction ownership, brick actual dimensions, orientation, bond pattern, mortar joint, coursing offsets, cut/min-piece rule được duyệt. Ở concept: N_eq = A_net/[(L+j_v)(H+j_h)] cho tường một lớp gạch theo kiểu đặt giả định; V_mortar_approx = A_net*T − N_eq*L*H*T (mô hình vữa lý tưởng, không gồm vữa vào lỗ, mép và tổn thất). Không dùng cho mọi kiểu tường.
Detailed: sinh hàng gạch theo cao độ; clip từng module với polygon tường trừ cửa; gán ID theo wall/course/index; tách viên nguyên, viên cắt, mảnh tận dụng, lỗ, đầu nối và góc. Dùng thư viện polygon/boolean cho biên; kiểm tra union, không chồng lấn. Mô phỏng mạch vữa từ vùng còn lại hoặc quy tắc chi tiết. Tối ưu cắt theo kích thước viên gốc, hao cưa, tồn kho; số mảnh cắt không bằng số viên mua. Gạch rỗng: phân biệt thể tích bao ngoài, thể tích vật liệu, định mức vữa. Dữ liệu thiếu bond/size: chỉ estimate, không nhãn đếm từng viên. Instance pattern lưu dạng tham số, chỉ materialize 3D khi cần.

## Reinforcement Engine
Chỉ sinh từ bản thiết kế cốt thép duyệt. Lưu bar mark, grade, diameter, shape, centerline, bend radius, hook, lap/coupler, cover, count, member GUID. Chiều dài cắt theo đường tâm + quy tắc uốn đã duyệt, không cộng hook/lap hai lần. Mass = length × πd²/4 × density (đơn vị SI); dùng bảng khối lượng danh nghĩa hãng/tiêu chuẩn khi được chọn. BBS: mark, shape sketch, dimensions, number, cut length, total length/kg. Cutting stock theo chiều dài thương mại, kerf, giới hạn nối, mảnh dư; không tự thay cấu tạo thép để tối ưu. Test thép D12 dài 10 m ở 7850 kg/m³ ≈ 8,878 kg (demo). Thép buộc, con kê, coupler và phụ kiện tách BOM nếu không bao gồm công tác.

## Concrete / mortar / formwork
Bê tông theo solid volume và quy tắc xử lý giao dầm/sàn/cột đã chọn; báo gross/net, tránh đếm thể tích giao nhau. Có loại công tác, cấp bê tông, nguồn cấp phối, bơm hoặc trộn tại chỗ. Khi bê tông thương phẩm: mua m³, không cộng xi măng/cát/đá lần nữa. Khi trộn tại chỗ: m³ × approved mix quantities kg/m³ hoặc m³/m³, độ ẩm và yield theo hồ sơ. Bao xi măng làm tròn khi mua, không khi tính net. Vữa xây, trát, cán nền có định mức riêng. Cốp pha đo diện tích mặt tiếp xúc cần cốp pha, không lấy toàn bộ surface; phân biệt diện tích lắp, số lần luân chuyển, số tấm mua, chống đỡ và nhân công.

## Finishing Engine
Tường: phân lớp sơn/bả/trát/ốp, từng mặt, trừ lỗ mở, cộng jamb/reveal khi rule yêu cầu. Sơn dựa coverage, số lớp và hệ sản phẩm. Sàn/trần/mái/chống thấm: polygon có holes, độ dốc, upstand và lớp chồng mí. Tile layout: kích thước viên, grout, origin, pattern, cuts, kerf, reuse, box count, reserve; chia net diện tích và số viên thực. Không làm tròn m² trước khi tối ưu. Cửa: frame, sash, glass, handle, hinge, lock, seal; phụ kiện included hoặc separate; lam gỗ/nhôm, tay vịn, kính theo BOM và kích thước.

## QTO report
Mỗi record: id, revision, element GUID, room allocation, work code, material/product ID, quantity/units, gross/net, formula_id, parameters, source_id, tolerance, confidence, status. Phân bổ wall dùng chung giữa phòng theo rule, không double count khi group. Report công tác chưa đo được, giá chưa có, thiếu model, bất thường. So sánh bằng fixture độc lập; quantity engine không lấy AI text làm số liệu chính.


---

# 05 — Room, nội thất, thiết bị và MEP

## Room Engine
IfcSpace + boundary polygon, finish layers by surface, room type, openings, height, usage, equipment schedule. Mỗi room chứa thiết bị/furniture occurrence có transform, footprint, access/maintenance clearance volume, ports, mounting conditions. Kiểm tra không giao nhau với tường/cửa/hành lang trừ giao hợp lệ (gắn tường, ống trong tường); kiểm tra clearance bằng yêu cầu có nguồn, không tự đặt tiêu chuẩn. Đối tượng dùng chung phân bổ theo một rule. Bảng phòng: net area, perimeter, wall/ceiling finish, số lượng thiết bị, khối lượng và chi phí riêng, issues.

## Bathroom Engine
- Bồn cầu, lavabo/tủ lavabo, vòi, sen, gương, vách kính, phụ kiện giấy/khăn, phễu thoát sàn, quạt hút, đèn, ổ cắm nếu phù hợp, cửa.
- Từng SKU có kích thước thực, kiểu thoát (sàn/tường), rough-in, vị trí cấp thoát, mounting, điện nếu có, clearance. Không tự giả định chuẩn rough-in chung.
- Tách van khóa, dây cấp, siphon, gioăng, vít, sealant, khung treo, bộ xả, phụ kiện vách kính nếu không đi kèm bộ sản phẩm; dùng BOM relationship để tránh trùng. Cổng kết nối nước, điện và thoát phải có nguồn.
- Sàn/tường: tile layout, mạch, chống thấm, upstand, độ dốc, vữa, trần, lớp hoàn thiện. Dốc/thoát và chống thấm phải được kỹ sư/nhà thiết kế duyệt. Không xem fixture WC minh họa như bản thi công.
- Output: mặt bằng 2D, mặt đứng từng tường, detail lắp đặt, room BOQ, schedule SKU, port connectivity, phối cảnh từ model. Thay bồn cầu kiểm tra kích thước, rough-in, đường cấp/thoát, phụ kiện, giá, lead time và issue.

## Kitchen / furniture / interior
Bếp: cabinet parametric, panel, edge band, bản lề/ray/tay nắm, mặt bàn, sink/faucet/siphon, hob/hood, refrigerator/oven, ổ điện, cấp thoát nước, thông gió. Tủ gỗ có cut list, nesting và tấm mua; không suy từ m² tủ khi có BOM. Phòng khách/ngủ: sofa, giường, tủ, bàn, rèm, đèn, điều hòa; thiết bị loose vs fixed; scope giá nội thất rời rõ ràng. Balcony/roof: planter, rail, pergola, bồn nước/solar nếu yêu cầu, chống thấm/thoát; tải trọng chuyển cho kết cấu.

## MEP graph
Nodes = ports (position/orientation, type, size, medium, flow direction, voltage hoặc phase nếu phù hợp). Edges = segments/fittings/connection. IfcDistributionPort, IfcDistributionSystem và API system.connect_port. Fixture IfcSanitaryTerminal; furniture IfcFurniture; pipe segment/fitting, valve, cable/conduit, electrical equipment theo class hợp lệ schema. Port IDs trong domain liên kết GUID, không tự coi đường mesh chạm nhau là kết nối.
- Plumbing: định tuyến supply/drain/vent từ fixture đến riser/nguồn/xả; tính centerline lengths theo segment, elbows/tees/reducers/couplers, valves, brackets, insulation. Tách cỡ ống theo approved design. Check flow, disconnected ports, slope, elevation, clearance, access and clashes; sizing/hydraulic calculations thuộc kỹ sư.
- Electrical: circuit schedule, panel, routes, cable/conduit length theo tuyến và số dây, boxes, breakers, outlets, switches, earthing; phân biệt m ống và m dây; không tự thiết kế tiết diện/CB từ LLM. Check circuit connectedness, load/protection theo tài liệu duyệt, môi trường ẩm.
- HVAC: indoor/outdoor unit, refrigerant/drain, duct/fitting, exhaust, electrical, supports; sizing từ thiết kế duyệt.

## Catalog Engine
SKU version, brand/model, locale, units, dimension drawing source, geometry URI/hash/license, parameters, ports, bundled accessories, compatible items, required extras, service clearances, price offers. Geometry từ nhà sản xuất (IFC/RFA/STEP nếu được phép) hoặc dựng simplified parametric envelope theo catalogue; mark accuracy and representation. Không dùng 3D model download chưa xác minh kích thước. Khi chưa có SKU: generic placeholder, estimate only; không bịa mã. Import qua CSV/JSON, adapter nhà cung cấp có phép; deduplicate theo manufacturer + SKU + variant, giữ mapping/asset provenance. Không giả định BIMobject API miễn phí hoặc quyền tái phân phối.

## Gói vật tư
Economy / Standard / Premium là danh sách sản phẩm có điều kiện tương thích, không phải tự đổi vật liệu kết cấu. So sánh tổng giá, bảo hành, lắp đặt, availability, dữ liệu thiếu. Alternative changes là proposal có validation. Không coi render giống sản phẩm là bằng chứng SKU thật.


---

# 06 — Dự toán, định mức và dữ liệu Việt Nam

## Source registry và pháp lý
Nguồn khởi đầu đã xác minh tên văn bản trên cổng Chính phủ: TT 38/2026/TT-BXD (định mức xây dựng), TT 37/2026/TT-BXD (phương pháp xác định định mức dự toán và chỉ tiêu kinh tế kỹ thuật), TT 36/2026/TT-BXD (chi phí đầu tư xây dựng), VBHN 89/2026/VBHN-TT-BXD (chi phí). Xem URL tại 10_REFERENCES. Trước khi nhập dữ liệu: tải tài liệu gốc và phụ lục từ nguồn chính thức, kiểm tra hiệu lực, thay thế/sửa đổi, phạm vi áp dụng, phiên bản ngày chốt và quy định chuyển tiếp. Không suy rằng mọi nhà dân tư nhân bắt buộc áp dụng cùng định mức dự án vốn nhà nước. Định mức có thể dùng làm tham khảo hoặc theo cơ sở hợp đồng đã chọn.

## Data pipeline
1. Ingest official documents and attachments, hash, URL, date, issuer, effective dates, legal scope, supersedes, license/terms. Giữ bản nguyên gốc và extraction riêng. Parse bảng định mức có human review, mapping công tác, đơn vị, điều kiện thi công, vật liệu, nhân công, máy; giữ page/table/cell locator. Không đưa dữ liệu OCR chưa đối chiếu vào production.
2. Catalogue/price: giá công bố Sở Xây dựng theo địa phương, kỳ; báo giá nhà cung cấp/hãng, nhân công, ca máy, phí vận chuyển. Ghi currency, VAT included/excluded, location, unit, pack, validity, minimum order, source, quote ID, stock as-of nếu có. Không coi giá công bố là giá bán chắc chắn. Giá hết hạn = STALE, thiếu giá = MISSING.
3. Chọn ruleset theo loại công trình, location, hợp đồng; không tự đổi định mức khi người dùng đổi tỉnh. Người có quyền phê duyệt mapping QTO → work code. Snapshot immutable khi xuất báo giá; cập nhật giá tạo revision mới, không sửa báo giá cũ.

## Hai cách dự toán chi tiết (chọn theo scope)
A. Work-based: BOQ công tác × đơn giá công tác. Đơn giá có thể đã gồm vật liệu, nhân công, ca máy. Tách breakdown nếu có để tạo BOM nhưng không cộng lại vào tổng.
B. Resource-based: QTO × norm/BOM → consumption/purchase × resource price + labor + machinery + logistics + installation. Dùng scope ledger để đảm bảo mỗi vật tư/công tác chỉ thanh toán một lần. Vật tư chủ nhà cung cấp vẫn xuất BOM, cost responsibility riêng. Phân biệt installed cost, supply only, purchase rounded. Giá theo m² chỉ là phương án tham chiếu độc lập.

## Công thức
Direct = sum(line_qty × unit_price) với line scope hợp lệ; indirect/site, overhead, margin, contingency, tax theo rule version và hợp đồng; không hardcode % hoặc cộng VAT hai lần. Dùng Decimal và rounding policy. Tổng hiển thị subtotal đã có giá, hạng mục thiếu giá, mức coverage theo số line/scope, không hiển thị total chốt khi còn phần trọng yếu thiếu. Nếu có min/max được kiểm chứng, cho range; không tự đặt uncertainty %.

## Báo cáo
- BOQ theo WBS: chuẩn bị, móng, kết cấu, xây tô, mái, chống thấm, cửa, MEP, hoàn thiện, nội thất, thiết bị, lắp đặt, chi phí khác. Theo tầng/phòng/công tác; không nhân đôi khi drill-down.
- BOM/Procurement: SKU, spec, net, consumption, purchase, pack, spare, waste, supplier, quote, required date, stock, lead time (nếu biết), unit price, tax, delivery, responsibility. Không tự đặt hàng.
- Compare revisions: delta quantity, delta price, delta scope, tax, missing; lý do và ảnh hưởng geometry/MEP/structure. So sánh 2 estimate cùng price snapshot để tách hiệu ứng thiết kế.
- Export Excel (openpyxl), CSV, PDF; totals reproducible từ line data, kèm assumptions, exclusions, quote expiration, reviewer, legal source, revision hash.

## Anti-fabrication gates
Không có nguồn định mức: chỉ manual approved estimate hoặc unknown. Không có supplier SKU: generic. Không có cấp phối: chỉ bê tông m³, không tính kg xi măng. Không có BBS: thép UNKNOWN, không giả định kg/m² làm số liệu chốt. Nếu dùng suất vốn tham khảo, phải có nguồn và nhãn sơ bộ. Không tự sinh báo giá thị trường từ LLM.


---

# 07 — Data contract và API/CLI

## Entities
Project(id, region, brief, units); Revision(id, parent, spec_hash, status, timestamp, author); Site; Storey; Room; Element(id, ifc_guid, class, type_id, placement, shape_spec, material_layers, status, source_ids); Opening(host_id, polygon, fill_id); ProductType; ProductOccurrence; Port; Connection; NormRecord; PriceOffer; QuantityRecord; BOMLine; CostLine; Approval; Issue; Artifact; Source.
Source fields: source_id, kind, uri, issuer, retrieved_at, effective_from/to, locator, sha256, license, review_state. Every quantity and price line has revision and source refs. Distinguish observed/user-approved/assumed/missing data from engineering approval. No null→zero coercion. Store stable IDs, use unique constraints, foreign keys, schema migrations.

## Geometry contracts
`build(spec, revision) -> ifc, optional_brep, element_map, geometry_issues`; `qto(model, ruleset) -> quantities, issues`; `expand_bom(quantities, catalog, norms) -> consumption`; `purchase(consumption, packaging, stock, policy) -> purchase_lines`; `estimate(boq, price_snapshot, scope) -> cost_lines, coverage, totals, missing`; `render(model, mapping, scene) -> derived_artifacts`. All deterministic except AI concept generation; render seed/settings recorded. Geometry/QTO run independent of AI. IDs for repeated instances include parent and stable course/index or bar mark.

## CLI proposed
- `house validate spec.json` -> structured issues and exit code.
- `house build spec.json --out build/rev1` -> IFC + manifest.
- `house qto build/rev1 --rules rules.json` -> qto.json/csv.
- `house estimate build/rev1 --pricebook prices.json --scope scope.json` -> estimate.json/csv + missing.
- `house export build/rev1 --format ifc,dxf,glb` -> artifacts.
- `house render build/rev1 --preset facade` -> image/video via Blender background.
- `house diff rev1 rev2` -> geometry/cost deltas; `house audit rev1` -> source and checks.
Exit 0 success, 2 invalid input, 3 missing mandatory data/blocked, 4 geometry/adapter failure; partial results with issue statuses. CLI contracts are proposals to implement, not commands included here.

## Service endpoints proposed
POST /projects; POST /projects/{id}/revisions (typed patch + base revision); POST /revisions/{id}/build; GET /jobs/{id}; GET /revisions/{id}/elements, /rooms, /qto, /boq, /bom, /issues, /artifacts; POST /revisions/{id}/estimate (price snapshot and scope); POST /revisions/{id}/approval (role gated); GET /compare?from=&to=; GET /catalog?category=&region=; POST /catalog/import; GET /prices/snapshots. Build jobs idempotent by hash. Optimistic locking; immutable signed-off snapshot. Validate all AI patches, permissions, numeric range and unknown fields.

## Security & operations
Local-first MVP. No executing arbitrary LLM Python in main service: use allowlisted typed actions; if code generation needed, isolated worker with read-only inputs, bounded CPU/RAM/time, no secrets/network by default. Escape imported CSV formulas, sanitize paths/assets, prevent zip-slip, version backups, ACL by project, audit approval and supplier data. Handle IFC untrusted large files with limits. No scraping or downloading without license/permission review. Record dependency versions, platform (macOS arm64/Linux), deterministic fixture logs. Do not send private plans to remote AI without authorization.


---

# 08 — Bản vẽ, CAD, Blender và viewer

## Drawing engine
Sinh mặt bằng từng tầng bằng section plane và projection từ IFC/geometry chính xác; mặt đứng theo trục hướng nhìn, mặt cắt kiến trúc/kết cấu; xử lý hidden lines, layer, lineweight, hatch, dimension, annotation, opening tags, room tags, scale, title block, revision. Không dùng ảnh render/vector trace làm bản CAD chính. Test bản vẽ với known dimensions và cross-section areas. DXF qua ezdxf; DWG chỉ nếu có converter/SDK hợp pháp và round-trip test. PDF xuất từ vector drawing; file STEP chi tiết gia công, không thay IFC cho cả nhà. AutoCAD dùng DXF/DWG tương thích, không là dependency bắt buộc.

## Blender adapter
Import IFC qua Bonsai hoặc chuyển geometry bằng IfcConvert/adapter sang mesh/GLB; preserve element identity bằng manifest/metadata; map units & Z-up; validate bbox, count and transform. Render từ cùng revision với báo giá. Tạo camera mặt tiền, 3/4, từng phòng, exploded floor, cutaway, walkthrough video. Chất liệu, đèn, cây, rèm và decor có thể thêm ở render layer; nếu là vật tư cần mua phải tồn tại trong catalog/model, nếu chỉ decor gắn NOT_IN_SCOPE và thể hiện rõ. Không chỉnh kích thước kết cấu trong Blender để đẹp hơn. Dùng Blender background script, lưu settings, camera, asset hash. Render preview nhanh và final theo máy người dùng. AI sinh ảnh chỉ hỗ trợ concept/moodboard, không dùng làm QTO.

## Viewer
IFC/GLB + GUID map; That Open/Three.js. Click object → properties, quantities, cost lines and product info. Room/floor filters, measure, clipping plane, isolated room, hide structure/MEP, show pipes and bars, select line in BOQ → highlight model. Instancing/tiled chunks/LOD; không đưa từng viên gạch dưới dạng riêng vào toàn bộ model nếu không cần, dùng pattern virtualization. Measurement web chỉ để xem, số lượng chính thức từ core. Test mapping không mất GUID khi export. UI có cảnh báo giả định và revision.

## Deliverables per revision
`design.ifc`, `element-map.json`, `drawings/*.dxf`, `drawings/*.pdf`, `details/*.step` tùy scope, `qto.csv`, `boq.xlsx`, `bom.csv`, `bbs.csv` nếu có, `estimate.pdf`, `issues.json`, `preview.glb`, `render/*.png`, `video/*.mp4` tùy yêu cầu, `manifest.json`. Mỗi file ghi revision và checksum trong manifest; nếu không sinh được thì report NOT_GENERATED, không tạo placeholder file rồi gọi là hoàn thành.


---

# 09 — Roadmap, multi-agent và acceptance

## Sprint order (không ước lượng thời gian khi chưa benchmark)
| Milestone | Deliverable | Exit gate |
|---|---|---|
| M0 | Dependency spike, schema, source registry, CLI contract | Chạy trên môi trường mục tiêu, lock version/license, fixtures validate |
| M1 | Wall/opening, room, WC catalog, area and QTO/estimate | Golden fixture khớp; thiếu giá không thành 0; unit tests |
| M2 | IFC authoring and DXF/GLB export | Reopen IFC, schema + geometry validation, GUID/units round-trip, drawing kiểm kích thước |
| M3 | Nhà nhiều tầng, room graph, façade, brick/tile layout | Net/gross reconciled; cuts + purchase plan; overlaps check |
| M4 | Structural import, BBS, concrete, formwork | Engineer-provided schedule fixture; length/mass; no double count; approval gate |
| M5 | MEP graph, SKU substitution, kitchen/furniture | Port graph, fitting counts, clearance & incompatibility tests |
| M6 | Vietnam norm/price pipeline, cost and procurement | Verified source snapshots, manual review, scope ledger, stale/missing gate |
| M7 | UI, Blender render, revision comparison | Click GUID links QTO; same revision render/BOQ; delta reproducible |
| M8 | Pilot against completed approved project | QS/engineer compare actual takeoff and purchase; deviations explained; release approval |

## Agent plan
Lead owns schema, ADR, integration, gate and commits. A: IFC/geometry & drawings. B: area, bricks, concrete, finish. C: rebar/structural import and validation. D: room/catalog/kitchen/WC. E: MEP graph. F: norms/pricing/BOQ/procurement. G: Blender/viewer/UI. H: independent QA, security, licensing and source audit. After Lead freezes contracts, agents work on separate paths and fixtures. QA writes expected results independently; do not let engine compute its own expected values. For every dependency, verify docs and actual installed API, no imaginary methods. Agents submit interface changes as proposals before migration.

## Mandatory tests
- Units: mm↔m, kg↔tonne, m², m³, VAT/rounding; invalid negative and missing values; unit mismatch price refused.
- Geometry: wall door subtraction, shared corners, slab void, irregular footprint, hole overlaps, transformations and net/gross; tolerance check based on analytic models.
- Brick/tile: offset pattern, exact fit, boundary cut, two openings, corner junction, reuse/kerf, box count; physical coverage conservation.
- Rebar: centerline arc, bar multiplicity, mass, cutting with waste, approved schedule change invalidates related quantities; no assumption for missing rebar.
- Concrete: overlapping column/slab/beam, purchase ready-mix vs mixing on site, formwork contact; no component double charge.
- Room: two toilets same SKU but distinct occurrences; fixture + bundle accessories; replacing SKU with wrong drain position produces issue; room-area allocation no duplicate.
- MEP: open port, wrong diameter/medium, missing fitting, valid intentional connection, invalid clashes, routing length, circuit ownership; approvals separate.
- Cost: exact Decimal line totals; missing price yields incomplete estimate; expired quote warning; VAT included handling; packaged units; all-in price not charged twice; same snapshot diff; source trace.
- Exchange: IFC schema/reopen, expected class, GUID and quantities, bbox and units; DXF known lengths; GLB selection roundtrip; Blender dimensions unchanged.
- Security: unsafe file, malicious input, formula injection, arbitrary AI commands, permission checks; local-first.

## Acceptance thresholds
For analytic fixture counts exact; money exact per chosen rounding; analytic area/volume within 1e-6 relative for simple math and geometry within configured test tolerance (start with max 0.1% deviation for fixture boolean calculations; investigate any failure). These are software test targets, not construction tolerances. Every cost line has source or DEMO/unknown flag; every quantity has formula and element mapping. No silent drops. No structural approval inferred from geometry checks. Benchmark on target machines with recorded hardware/version: build time, QTO time, peak RAM, file size, viewer FPS; set target after baseline. Do not invent performance or QA pass rates.

## First AI task
Implement a CLI skeleton and a small deterministic QTO+cost fixture using `examples/demo.json`, `expected.md`, `schemas/project.schema.json`. Write actual tests before rendering. Next create a valid IFC of the sample wall/opening and WC placeholders from explicit inputs; compare QTO with analytic fixture. Do not try to create full four-story building at once. Generate `STATUS.md` with evidence, then extend modules.


---

# 10 — References and verification plan

## Verified entry points (checked 06/12/2026 from public web documentation)
| Source | URL | What to use / boundary |
|---|---|---|
| IfcOpenShell docs | https://docs.ifcopenshell.org/ | API and ecosystem; version pin required |
| IfcOpenShell repo | https://github.com/IfcOpenShell/IfcOpenShell | IFC geometry, Bonsai, Ifc5D and related tools |
| Intro / IfcConvert | https://docs.ifcopenshell.org/introduction.html | Geometry conversion, CLI; confirm per-format fidelity |
| Authoring API | https://docs.ifcopenshell.org/autoapi/ifcopenshell/api/index.html | Create model entities and relations |
| Cost API | https://docs.ifcopenshell.org/autoapi/ifcopenshell/api/cost/index.html | IFC cost schedules/items/quantities; not full local estimates |
| Ifc5D | https://docs.ifcopenshell.org/ifc5d.html | Utilities for cost data; check installed version |
| IfcEdit | https://docs.ifcopenshell.org/ifcedit.html | CLI and quantify; optional, check actual availability |
| MEP system API | https://docs.ifcopenshell.org/autoapi/ifcopenshell/api/system/index.html | Assign/connect ports; not hydraulic/electrical solver |
| Spatial containment | https://docs.ifcopenshell.org/autoapi/ifcopenshell/api/spatial/assign_container/index.html | Contain products in spatial elements |
| FreeCAD BIM docs | https://github.com/FreeCAD/FreeCAD-documentation/blob/main/wiki/BIM_Workbench.md | BIM workbench |
| FreeCAD Reinforcement docs | https://github.com/FreeCAD/FreeCAD-documentation/blob/main/wiki/Reinforcement_Workbench.md | Rebar families, BBS, BOM, cut lists |
| build123d | https://github.com/gumyr/build123d | Python CAD, STEP export, mechanical detail |
| IFC4.3 quantity sets | https://standards.buildingsmart.org/IFC/RELEASE/IFC4_3/HTML/concepts/Object_Definition/Quantity_Sets/content.html | Schema reference; check matching schema for IFC4 MVP |
| IFC4 sanitary terminal | https://standards.buildingsmart.org/IFC/RELEASE/IFC4/ADD2_TC1/HTML/schema/ifcplumbingfireprotectiondomain/lexical/ifcsanitaryterminal.htm | Fixture semantics and nesting |
| IFC4 reinforcing bar | https://standards.buildingsmart.org/IFC/RELEASE/IFC4/ADD2_TC1/HTML/schema/ifcstructuralelementsdomain/lexical/ifcreinforcingbar.htm | Bar semantics and mapped multiplicity |
| That Open | https://github.com/ThatOpen/engine_components | Web BIM viewer, dimensions and navigation |
| web-ifc | https://github.com/ThatOpen/engine_web-ifc | IFC parser in JS/WASM |
| OR-Tools example | https://github.com/google/or-tools/blob/stable/ortools/math_opt/samples/python/cutting_stock.py | Cutting stock approach, not construction-specific |

## Additional candidates (not integration-tested; verify current license, API and compatibility)
- https://github.com/FreeCAD/FreeCAD — CAD/BIM; https://github.com/amrit3701/FreeCAD-Reinforcement — rebar addon.
- https://bonsaibim.org/ — BIM authoring/inspection; https://github.com/blender/blender — rendering; https://docs.blender.org/api/current/ — Python API.
- https://github.com/Open-Cascade-SAS/OCCT — geometry kernel; https://github.com/shapely/shapely — planar polygon operations; https://github.com/mozman/ezdxf — DXF; https://github.com/google/or-tools — layout/cutting optimization.
- https://github.com/mrdoob/three.js — viewer; https://github.com/ahujasid/blender-mcp — optional AI interaction, not required core; IfcMCP candidate check actual docs/version before adopting.
- https://www.bimobject.com/ — catalogue; https://www.bimroom.com/ — catalogue candidate. Obtain manufacturer datasheets and licensed assets directly; no assumption of public API/reuse rights. Vietnamese suppliers TOTO, INAX, Caesar, Viglacera, Kohler, Cadivi, Bình Minh, Schneider, Panasonic are candidate sources; verify product-by-product.
- https://openseespydoc.readthedocs.io/ — structural analysis candidate; https://www.code-aster.org/ — structural solver candidate. Integration and local engineering checks are not prebuilt.
- https://doi.org/10.1016/j.compstruc.2024.107321 — research on scalable open BIM structural analysis workflow; not validated for this house type.
- https://technical.buildingsmart.org/standards/ — openBIM standards discovery (IFC, IDS, BCF). Consider IfcTester for information requirements and BCF for issues. IDS checks do not prove load capacity.

## Official Vietnamese documents (entry pages checked; full annexes not ingested)
- TT 38/2026/TT-BXD — định mức xây dựng: https://vanban.chinhphu.vn/?docid=218632&pageid=27160
- TT 37/2026/TT-BXD — phương pháp xác định định mức dự toán và chỉ tiêu kinh tế kỹ thuật: https://vanban.chinhphu.vn/?classid=1&docid=218630&pageid=27160
- TT 36/2026/TT-BXD — chi phí đầu tư xây dựng: https://vanban.chinhphu.vn/?docid=218629&pageid=27160&typegroupid=6
- VBHN 89/2026/VBHN-TT-BXD — chi phí: https://vanban.chinhphu.vn/?docid=219715&pageid=27160
- Cổng Bộ Xây dựng: https://moc.gov.vn/ ; CSDL văn bản pháp luật: https://vbpl.vn/ ; công báo: https://congbao.chinhphu.vn/ . Retrieve local Sở Xây dựng price publications through official provincial sources for the actual region and quote date.

AI must verify full texts, annexes, amendments, applicability and legal scope as of estimate date. No regulatory clauses or exact norms are embedded in this package. Relevant QCVN/TCVN for structure, concrete, masonry, electrical, water, fire safety, accessibility and local planning must be selected by qualified professionals for project type and current edition. Do not invent codes or copy restricted standards. This package does not supply regulatory compliance or legal advice.


---

# Golden fixture — independently calculated, DEMO only
These are separate analytic examples, not a single complete house or construction plan. No actual product dimensions, layout/ports or structural approval supplied. Do not render a product with invented installation data as verified. No VAT or transport included.

- Wall gross area 5×3 = 15 m²; opening 1×2 = 2 m²; net 13 m²; net envelope volume 1.3 m³. Brick module 0.21×0.07 = 0.0147 m². Theoretical equivalent 13/0.0147 = 884.353741…; ceil = 885; purchase estimate ceil(884.353741…×1.05) = 929; cost 929×1,500 = 1,393,500 VND. Mortar ideal approximation = 1.3 − 884.353741…×0.2×0.06×0.1 = 0.23877551… m³. Actual layout and stock optimization not implemented; not exact brick count.
- Area example: 100 m² per floor, 400 m² gross four floors, equivalent 480 m²; price 2,880,000,000 VND for assumed scope, not market quote.
- WC room: floor net 6 m²; perimeter 10 m; gross wall finish before openings 27 m²; net finish missing opening geometry. Four separate fixture occurrences, subtotal 10,700,000 VND, equipment only. Not bathroom total. SKU values are fictional.
- Steel: 10 m × π×0.012²/4×7850 ≈ 8.87814 kg. No design or stock layout implied.

## Negative tests
Remove fixture price → known subtotal excludes missing line and estimate status incomplete, not zero price. Change units of price to m² while fixture count in pieces → reject. Missing opening location → analytical net wall is possible but detailed IFC and brick arrangement need user confirmation or explicit demo location. Add toilet with unknown rough-in → compatibility unresolved. Remove structural schedule → rebar quantity unknown, not zero. Ready-mix and component mix cannot both charge same concrete scope. Rebuild without design changes → same QTO and stable IDs. Change price only → geometry unchanged.


---

# Package verification

- JSON Schema Draft 2020-12 checked and demo input validated.
- Independent arithmetic check: net wall 13.0 m², brick purchase estimate 929, brick cost 1393500 VND, mortar ideal 0.23877551 m³, rebar mass 8.87814 kg; WC fixture subtotal 10,700,000 VND.
- No CAD/BIM code, IFC model, official norm tables, live pricing or engineering validation executed or included. All are implementation tasks.
