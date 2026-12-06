# Lược đồ mục thư viện (bản nháp cho T0.14 — agent triển khai chốt lại)

Trường chung mọi mục: `id` (duy nhất), `library` (L1..L4), `name`, `status`, `sources[]` {`title`, `version`, `retrieved_on`, `url_or_ref`}, `license_status` (`ok` | `internal_only` | `unknown`), `verified_by`, `verified_on`, `notes`.

- **L1 standard_parts:** `standard` (vd ISO 4762), `equivalents[]` (vd DIN 912, ghi khác biệt nếu có), `size`, `dims{}` (mm, có dung sai nếu nguồn ghi), `generator` (hàm sinh hình), `cutout` (lỗ/cửa sổ cần khoét), `install_rules{}` (khoảng cách tới mép/đường chấn, độ dày tấm tối thiểu), `bom{}` (mô tả, đơn vị); `price` để trống — doanh nghiệp tự nhập.
- **L2 templates:** `layers[]` {tên, màu, kiểu nét, độ dày nét}, `linetypes[]`, `title_block` {tệp DXF, các trường điền tự động}, `sheet_sizes[]`, `dim_style{}`, `general_tolerance` (vd ISO 2768-m là *mặc định*), `material_note_format`, `dxf_export_profiles[]` (theo máy laser/chấn).
- **L3 verified_designs:** `family`, `generator`, `params_schema{}`, `validated_ranges{}`, `checks` (báo cáo DFM/assembly_audit đính kèm), `drawings[]`, `production_evidence[]` {ngày, số lượng, vấn đề} (bắt buộc cho `produced`).
- **L4 materials:** `grade` + `equivalents[]`, `density`, `E`, `yield`, `cte`, `sheet_thicknesses[]`, `min_bend_radius{}`, `k_factor_prior{}`, `process{}` (tốc độ cắt, thời gian chấn…) với cờ `calibrated: false` cho tới khi có số đo xưởng.
