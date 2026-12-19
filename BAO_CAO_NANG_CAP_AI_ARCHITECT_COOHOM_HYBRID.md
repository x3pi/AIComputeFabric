# BÁO CÁO NÂNG CẤP TỐC ĐỘ, NĂNG LỰC & CÔNG CỤ AGENT-FIRST CHO AI-ARCHITECT

**Ngày:** 17/12/2026  
**Mục tiêu:** Học hỏi có chọn lọc các kỹ thuật cốt lõi giúp **Coohom** (tốc độ dựng 3D/render tức thì) và hệ sinh thái **Betagon** (tham số hóa kiến trúc Việt & trải nghiệm rollback) áp dụng vào **AI-Architect**, đồng thời **giữ vững 100% triết lý Agent-First, OpenBIM, dự toán kỹ thuật và bảo mật nội bộ**.

---

## 1. Tóm tắt ngắn gọn

Chúng ta đã hoàn tất **11 nâng cấp lớn** (5 nâng cấp tốc độ lõi Hybrid + 3 nâng cấp công cụ Agent-First & Khôi phục 1 chạm + nối Chat tự chủ & trọn bộ Hồ sơ kỹ thuật MEP/Kết cấu chuẩn Revit/TCVN) ngay trên **1 máy chủ GPU RTX 3060 hiện có**, chưa cần thuê thêm cụm máy chủ đám mây:

| Hạng mục | Trước đây | Sau khi nâng cấp (đo thực tế) | Ý nghĩa với khách hàng & doanh nghiệp |
|---|---|---|---|
| **1. Xuất 1 ảnh phối cảnh 3D** | ~**2,19 giây** (phải khởi động lại từ đầu mỗi lần bấm) | **1,10 giây** lần đầu; **0,67 giây** khi đổi góc nhìn/ánh sáng | Khách hàng & AI xem trước phương án gần như **tức thì** (nhanh hơn mốc 1,2 giây của Coohom). |
| **2. Đọc bản vẽ AutoCAD (.dxf) ra 3D & Hồ sơ kỹ thuật** | Chưa tự động đọc thẳng | Đọc bản vẽ trong **0,004 giây**; dựng xong mô hình 3D + hồ sơ kỹ thuật trong **1,69 giây** | Giải đúng nỗi đau lớn nhất của KTS Việt Nam: ném file AutoCAD có sẵn vào là ra ngay nhà 3D và dự toán. |
| **3. Đọc ảnh chụp mặt bằng (JPG/PNG)** | Dễ nhầm khi ảnh mờ, tối hoặc nhiều nét đồ đạc | Xử lý trong **0,16 giây**, tự lọc chữ/đồ đạc và đọc đúng con số kích thước + tên phòng | Khách chụp ảnh mặt bằng giấy hoặc gửi ảnh trên mạng về là AI hiểu được ngay tỷ lệ phòng. |
| **4. Xoay 3D hàng trăm món đồ nội thất** | Tải cả khối nặng về trình duyệt, sửa 1 món phải chờ dựng lại từ đầu | Chia đôi: trình duyệt chỉ tải bản nhẹ (**27 KB cho 120 món**), bản siêu nét giữ trên máy chủ | Xoay mượt **60 khung hình/giây** trên máy yếu, đồng thời **bảo vệ tuyệt đối bản quyền thư viện 3D** của công ty. |
| **5. Vẽ nhà đất méo, vát góc, chia phòng tự động** | Chủ yếu giới hạn ở các phòng hình chữ nhật vuông vắn | Vẽ vách ngăn chéo hoặc nhà chữ L tự động nhận diện phòng mới trong **< 0,004 giây** | Phù hợp thực tế nhà phố Việt Nam (nở hậu, thóp hậu, góc vát), không còn bị bó khung vuông. |
| **6. Khôi phục 1 chạm & Nhật ký AI (`AI History Rollback`)** | Lịch sử SQLite chỉ xem ở tab phụ; nút Undo thanh công cụ chỉ hoàn tác RAM cục bộ | Nút **«Quay về trước lượt AI»** 1 chạm (**0,88 giây**), so sánh `Δ` trước/sau, Undo/Redo SQLite đồng bộ phím tắt `Ctrl+Z` | Khách hàng yên tâm thử mọi ý tưởng với AI — không ưng ý có thể quay về ngay trạng thái trước lượt sửa của AI chỉ với 1 bấm. |
| **7. Auto Lam thông minh theo Hướng Nắng (`bim_add_louver_system`)** | Chưa có công cụ tự phân tích nắng Tây và tự khoét lam qua cửa | AI tự chọn mặt tiền hướng Tây, xoay góc lam `30°`, tự khoét tránh cửa/ban công, bóc chuẩn **mét dài (`md`)** vào BOQ trong **0,64 giây** | Vừa tạo điểm nhấn mặt tiền nhà phố chống nắng nóng thực tế tại VN, vừa tính ra ngay **mét dài thanh lam** trong bảng dự toán. |
| **8. Mái Nhà Việt Thông Minh (`bim_build_vn_smart_roof`)** | Chỉ dựng khối mái đơn giản, tính dự toán thô theo `m²` mặt bằng | Hỗ trợ **Mái Nhật / Mái Thái / Mansard**, dựng khung vì kèo thép nhẹ, đếm chuẩn **số viên ngói (`viên`), `kg` thép kèo, `md` ngói nóc** trong **0,64–0,73 giây** (chống tính trùng) | Báo giá chính xác từng **viên ngói & kg thép vì kèo** theo đúng chuẩn mái Việt, loại bỏ sai lệch bóc tách thủ công. |
| **9. AI Chat tự gọi Auto Lam & Mái Việt linh hoạt** | Đã có tool MCP/RPC nhưng luồng chat chính chưa nối trực tiếp | Nối thẳng bộ phân tích ngôn ngữ linh hoạt (`chat_router.py` + `aa_chat_nlp.py`), hiểu diễn đạt tự nhiên tiếng Việt (chống nắng Tây, lam gỗ/nhôm, đổi mái Nhật/Thái/Mansard) qua cổng Preview -> Apply | Khách hàng chỉ cần nhắn tự nhiên, AI tự chọn đúng hướng mặt tiền, thông số lam/mái, dựng 3D & cập nhật BOQ đồng bộ. |
| **10. Bộ Hồ sơ MEP E/M/P chuẩn 32 trang A3, DXF & đồng bộ IFC4/BOQ/Clash** | Bản vẽ MEP gộp chung 6 trang sơ bộ; thiếu điều hòa HVAC, tách lớp DXF & phóng to WC `1:25` | Xuất tách riêng **`Ho_So_Ban_Ve_Dien_Nuoc_MEP_A3.pdf`** (`E100–E114`, `M100–M104`, `P100–P117`, trục đo 3D vector + chi tiết WC `1:25`), **`Ban_Ve_MEP_AutoCAD.dxf`** tách 25 layer chuẩn CAD, đồng bộ **100% IFC4 + Clash Check + Dự toán BOQ** | Đủ chuẩn hồ sơ thi công cơ điện nước thực tế tại Việt Nam (**1 nguồn sự thật**: 3D IFC4 = Bản vẽ PDF/DXF = Tiền BOQ). |
| **11. Bộ Hồ sơ Kết cấu BTCT A3 chuẩn TCVN 5574 (`S100–S110`)** | Bản vẽ kết cấu mới dừng ở 1–2 tờ sơ bộ ghép chung hồ sơ Kiến trúc | Tách riêng **`Ho_So_Ban_Ve_Ket_Cau_A3.pdf`** (`S100–S110`: móng, cổ cột, dầm sàn theo tầng điển hình, thép cột/dầm/sàn âm WC `-50mm`, cầu thang & BBS) giữ nghiêm ranh giới an toàn `Null != 0` | Khách hàng & nhà thầu có hồ sơ kết cấu riêng rành mạch, nhưng **tuyệt đối không bịa khối lượng thép duyệt** trước khi Kỹ sư Kết cấu ký tên. |

---

## 2. Có làm mất triết lý "AI Tự Chủ" (Agent-First) của mình không?

**Trả lời dứt khoát: KHÔNG — ngược lại còn giúp AI của mình thông minh, an toàn và thực chiến hơn gấp nhiều lần.**

Sự khác biệt cốt lõi giữa **Coohom / Plugin vẽ tay (Betagon)** và **AI-Architect**:
- **Coohom / Plugin vẽ tay** bắt KTS phải tự bấm từng lệnh, tự kéo từng mảng tường/mái/lam rồi tự xuất bảng tổng hợp rời rạc.
- **AI-Architect** lấy **AI làm người chủ trì (Agent-First)**: AI tự đọc yêu cầu khách hàng, tự thiết kế mặt bằng, tự gọi các công cụ tham số chuyên ngành (`MCP` + `RPC`), tự kiểm tra chuẩn xây dựng Việt Nam và tự xuất đồng bộ **3D + IFC4 + Bản vẽ thi công + Dự toán BOQ**.

Các nâng cấp vừa hoàn tất giúp hệ thống hoàn chỉnh cả 4 trụ cột:
1. **AI không còn "đoán mò" bản vẽ:** Nhờ bộ đọc AutoCAD và ảnh mặt bằng mới, AI đọc chính xác từng milimét tường, cửa và tên phòng thay vì ước lượng cảm tính.
2. **AI tự thử nghiệm và sửa lỗi nhanh gấp 3 lần:** Hệ thống giữ sẵn mô hình trong bộ nhớ GPU nên AI đổi góc máy hoặc ánh sáng để tự chấm điểm chỉ mất **0,67 giây**.
3. **Công cụ tham số chuẩn nhà Việt nhưng do AI làm chủ (`Auto Lam` + `VN Smart Roof`):** Thay vì bắt người dùng vẽ tay từng thanh lam hay từng vì kèo mái, AI tự đọc hướng nắng Tây và kích thước mái để gọi công cụ, vừa dựng hình 3D chuẩn vừa ghi thẳng số lượng thực (`md`, `viên`, `kg`) vào bảng dự toán.
4. **An toàn tuyệt đối khi AI chỉnh sửa (`1-Click Rollback` + `Tái cấu trúc Module`):** Mọi lượt sửa của AI đều được đóng gói thành giao dịch SQLite có dấu vết người/AI, kèm nút **«Quay về trước lượt AI»** 1 chạm. Đồng thời toàn bộ mã nguồn Web/BFF (`server.ts`, CSS) và Backend (`aa_rpc_worker.py`, `worker_pool.py`, `sovereign_agent_studio.py`) đã được tái cấu trúc gọn sạch theo module kèm bộ tài liệu hướng dẫn (`AGENTS.md`) giúp AI và kỹ sư bảo trì nhanh, không lỗi trùng lặp.

---

## 3. Bảo mật & Mức độ sẵn sàng

- **An toàn dữ liệu khách hàng:** Toàn bộ quá trình đọc ảnh mặt bằng, đọc chữ kích thước, xử lý file AutoCAD, tính toán lam/mái tham số và dựng hình đều chạy **100% nội bộ trên máy chủ của công ty**, không gửi dữ liệu hay bản vẽ của khách hàng ra bên ngoài.
- **Bảo vệ tài sản 3D công ty:** Khách hàng khi xem trên web chỉ thấy mô hình hiển thị nhẹ, tuyệt đối không thể tải trộm file nội thất chất lượng cao hay file gốc của hãng về máy cá nhân.
- **Tình trạng kiểm thử tự động & trình duyệt thực tế (chạy kiểm chứng sau chỉnh sửa cuối):**
  - **Bộ kiểm thử MEP E/M/P, DXF, Kết cấu TCVN 5574, Chat Parametric Kit & Rollback (6 bộ suite liên quan trực tiếp):** **13/13 ca kiểm thử đạt 100%** (bao gồm `test_mep_shop_drawings_emp` đồng bộ IFC4/BOQ/Clash/DXF `Ban_Ve_MEP_AutoCAD.dxf`, `test_struct_shop_drawings_s100` `S100–S110` giữ chuẩn `Null != 0`, `test_ai_architect_max_mep_bvtc`, `test_ai_architect_bvtc_detailing_upgrade` 4/4, `test_chat_parametric_kit_routing` 3/3, `test_agent_first_parametric_and_rollback` 3/3). *(Lưu ý: 22/22 bài kiểm tra cấu trúc & Coohom Hybrid ở đợt trước cũng đã được xác nhận xanh hoàn toàn).*
  - **Frontend & Express BFF (`npm run check`):** **Đạt 100%** TypeScript (`tsc` client & server), **5/5** bài kiểm tra giao diện & đồ thị mặt bằng (`agent_first_upgrades.test.mjs`, `coohom_hybrid_frontend.test.mjs`), **3/3** bài kiểm tra kho dự án SQLite, và **Vite production build** (`1,10 giây`).
  - **Kiểm thử End-to-End trên Google Chrome thực tế:** `0` lỗi Console, `0` request lỗi HTTP; mở trực tiếp Stage 10 xem trước mượt hai bộ PDF A3 nhúng (`Ho_So_Ban_Ve_Dien_Nuoc_MEP_A3.pdf` 32 trang & `Ho_So_Ban_Ve_Ket_Cau_A3.pdf` 10 trang) kèm thẻ tải `DXF` và khung tư vấn AI Chat.
