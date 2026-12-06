# AGENT HANDOFF — cadfabric-onprem

Đọc theo thứ tự: `KE_HOACH_CADFABRIC_ONPREM.md` **§11** (hợp đồng bàn giao) → §0, §0.5, §0.6, §0.7, §4.12.

- Trạng thái: kế hoạch v2.0 đã chốt; **chưa có mã**. Việc đầu tiên: Giai đoạn 0 (§11.4, T0.1–T0.11).
- Không sửa `ai-compute-fabric/tools/cad-fabric` (chỉ đọc). Không đụng `apps/site-gateway/*.go`.
- Không push / PR / commit khi chưa được chủ dự án duyệt. Báo cáo bằng tiếng Việt, tách *đã đo* với *ước tính*.
- **Nguyên tắc sản phẩm:** *đưa, đừng hỏi* — không khảo sát/phỏng vấn nhu cầu; quyết định cái họ cần, làm ra, chạy bằng file của chính họ và đo hành vi (§0.5 mục 8).
- **Trọng tâm v2.1:** ba trụ cột (catalog, DFM, đầu ra xưởng) + định nghĩa *Shop-Ready* — §0.8. Mọi thứ khác hoãn (§0.8.6). Lộ trình hiện hành: §6.0. Giai đoạn 0 gồm T0.1–T0.13.

## Cập nhật 2026-12-02: hướng "bán xẻng + dữ liệu sạch"
Đọc `KE_HOACH_CADFABRIC_ONPREM.md` §0.6b. Chủ dự án chọn bán lớp kiểm chứng (verifier API/MCP) và dữ liệu sạch cho bên làm AI-CAD/báo giá; chỉ dữ liệu tầng A/E mới được phân phối. Chưa có bằng chứng ai mua: kiểm bằng hành vi, không hỏi.

## Cập nhật 2026-12-02 (v2.8): bản doanh nghiệp + 4 thư viện
Đọc §0.6c. Bản doanh nghiệp dựa trên `cadfabric` 0.18.0 (cài làm phụ thuộc, **không fork, không sửa**), thêm `libraries/` (L1 linh kiện tiêu chuẩn, L2 mẫu bản vẽ, L3 thiết kế đã kiểm chứng, L4 vật liệu). AI tra thư viện trước rồi mới thiết kế; LLM chỉ chọn mã, không tự gõ kích thước. Nhiệm vụ mới T0.14–T0.18 trong bảng §11.
