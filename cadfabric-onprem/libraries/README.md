# Thư viện doanh nghiệp (L1–L4) — AI tra ở đây TRƯỚC khi thiết kế

Đặc tả: `KE_HOACH_CADFABRIC_ONPREM.md` §0.6c. Chưa có dữ liệu thật nào ở đây; các nhiệm vụ T0.14–T0.18 sẽ nạp.

| Thư mục | Thư viện |
|---|---|
| `standard_parts/` | L1 — linh kiện & chi tiết tiêu chuẩn (ISO/DIN/JIS) + thương mại |
| `templates/` | L2 — layer, kiểu nét, khung tên, dung sai chung, hồ sơ xuất DXF |
| `verified_designs/` | L3 — họ tham số & cụm lắp đã kiểm chứng / đã sản xuất |
| `materials/` | L4 — vật liệu & thông số gia công |

**Quy tắc (áp cho mọi thư viện):**
- `base/` = ta cung cấp (nguồn công khai, đã kiểm). `company/` = doanh nghiệp tự nạp, **không rời LAN**, ghi đè `base/` khi trùng mã.
- Mỗi mục có `status`: `draft` | `verified` | `produced` (chỉ L3). AI mặc định chỉ dùng `verified`.
- Mỗi số có `source` (tài liệu, phiên bản, ngày) và `license_status`. Không chép văn bản tiêu chuẩn; không gói CAD của hãng; không đưa mã GPL vào bản bán.
- Sửa một số bất kỳ thì test phải đỏ (kiểm đột biến).
