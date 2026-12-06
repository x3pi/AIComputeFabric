# CadFabric On-Premise (`cadfabric-onprem`)

**Trạm AI Kỹ thuật Cơ khí & Phân tích DFM / Báo giá Nội bộ (Zero-Leak / Air-Gapped)** dành cho nhà máy sản xuất, xưởng CNC, kim loại tấm, khuôn mẫu và doanh nghiệp phần cứng có yêu cầu bảo mật NDA nghiêm ngặt.

## Tài liệu chính

- **Agent triển khai: đọc [AGENT_HANDOFF.md](./AGENT_HANDOFF.md) trước.**
- Xem kế hoạch tổng thể chi tiết (Kiến trúc kỹ thuật, Lộ trình 12 tuần, Mô hình kinh doanh On-Premise và Kế hoạch Showcase): [KE_HOACH_CADFABRIC_ONPREM.md](./KE_HOACH_CADFABRIC_ONPREM.md)

## Cấu trúc thư mục dự án

```text
cadfabric-onprem/
├── KE_HOACH_CADFABRIC_ONPREM.md   # Kế hoạch triển khai & Showcase chi tiết
├── README.md                      # Tài liệu nhập môn
├── docs/                          # Tài liệu kỹ thuật, bán hàng & quy chuẩn xưởng
├── src/
│   └── cadfabric_onprem/          # Lõi mở rộng (DFM B-Rep, trải phẳng tấm, bản vẽ/DXF, BOM chi phí, catalog, datalake, RFQ Parser, RBAC/License)
├── libraries/                     # 4 thư viện AI tra trước khi thiết kế (§0.6c)
├── deploy/                        # Đóng gói Docker Compose & ISO/USB Air-Gapped
├── showcase/                      # 4 kịch bản demo & bộ dữ liệu STEP/PCB/Assembly mẫu
└── tests/                         # Bộ test hình học, báo giá và air-gapped security
```

## Nền tảng kế thừa

- **CAD Core & B-Rep Audit:** `cadfabric` v0.18.0 (`build123d 0.13`, OpenCASCADE, `assembly_audit` 6 cổng, `viewer3d.js`, Bộ 16 Standard Skills).
- **Local AI Inference & Gateway:** `AIComputeFabric` (`site-gateway`, cụm Qwen local chi phí 0 USD token ra ngoài).

