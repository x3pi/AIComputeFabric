# Học từ mã nguồn mở để nâng bộ dựng hình ai-architect — 2026-12-16

Nguồn đã clone (shallow, chỉ ĐỌC, chưa chạy code của họ) tại `/mnt/2d4726e7-046b-47c7-b9a9-d2a9cc0cfc8d/Work/oss_refs/`:

| Repo | Giấy phép (đã đọc file LICENSE) | Commit cuối | Quy mô |
|---|---|---|---|
| `building_tools` (ranjian0) | MIT | 2025-05-16 | ~10k dòng Python |
| `infinigen` (princeton-vl), gồm Infinigen 1 + `infinigen2` | BSD-3 | 2026-12-09 | 1194 file .py, ~378k dòng |

Lưu ý giấy phép: trong Infinigen có vài file GPL (`assets/materials/plastic/*.py`) và submodule tuỳ chọn `infinigen_gpl` (kernel perf của cây/hạt). `procfunc` (thư viện nền của infinigen2) chưa xác nhận được giấy phép và ghim `bpy==4.2.0` + Python 3.11. Nguyên tắc: **học ý tưởng và viết lại trong code của mình, không chép nguyên, không thêm phụ thuộc procfunc.**

## 1. Hiện trạng bộ dựng hình (đã đọc code)

- Tường có lỗ mở = ghép hộp: đoạn tường, bậu (sill box), lanh tô (lintel box); khung = hộp; kính = 1 hộp (`arch/blender_arch.py` ~1404-1460).
- Vòm cửa = 9 hộp nhỏ xếp theo cung (`blender_arch.py` ~1440).
- Mái dốc = 5 mặt theo bounding box chữ nhật, không dày, không vươn, không ngói (`_add_pitched_roof`, `blender_arch.py:885`).
- Đã có: `add_sweep_profile`, `add_array_instance`, `apply_bevel` cho zone gauntlet (`blender_gauntlet_runner.py:155-260`); weathering = mảng tông + bẩn chân tường theo độ cao (`archviz/blender_archviz.py:262`); rèm sóng; bậc thang đạt chuẩn (`stair_studio.py`).
- Chưa có: kiểm chất lượng mesh trước render (zero-area, non-manifold, flipped, UV), mòn cạnh, mái theo đa giác bất kỳ.

## 2. Bài học áp dụng được (xếp theo tác động lên ảnh)

| # | Bài học | Nguồn để đọc | Áp dụng vào ai-architect | Ưu tiên |
|---|---|---|---|---|
| L1 | **Khoét lỗ mở ngay trên mesh tường** thay vì ghép hộp: chia mặt → inset khung → đẩy kính lùi vào (window_depth) → mặt hông = má cửa (reveal). Infinigen2 thêm: vát mép miệng (chamfer ~6 mm), gắn nhãn mặt bậu `is_sill`, xoá nắp, thêm khối chặn sáng phía sau. | `building_tools/btools/building/window/window_types.py` (`create_window_split`, `make_window_inset`, `add_window_depth`); `infinigen/src/infinigen2/scenes/room/wall_cutouts.py` (`_inset_cutout_split`) | Bước dựng tường trong `blender_arch.build_scene_from_spec`: mỗi tường là 1 mesh, lỗ mở cắt từ `spec.openings` (IFC vẫn là nguồn chuẩn). Bóng đổ trong má cửa là thứ làm ảnh "thật" nhất. | P1 |
| L2 | **Nẹp/chỉ viền quanh miệng lỗ** = quét một profile dọc theo đường viền lỗ, góc nhọn giữ sắc, góc bo chia mịn. Thư viện profile: trim, skirting, staircase-profile. | `wall_cutouts.py` (`cutout_trim_rand`), `infinigen2/curves/skirting_board_profile.py` (`trim_profile`, `skirting_profile`) | Thư viện profile JSON (phào, chỉ, gờ ô văng, len chân tường) + dùng `add_sweep_profile` có sẵn; tham số trong `arch_libraries`, không hardcode. | P1 |
| L3 | **Kiểu lấp ô (fill) là dữ liệu**: panel (ô pa-nô), glass panes (chia ô kính), louver (lá sách), bars (song) — mỗi kiểu là 1 hàm trên 1 mặt. | `building_tools/btools/building/fill/fill_types.py`, `fill_props.py` | Cửa đi, cửa sổ, cửa chớp, lam, hàng rào lấy kiểu fill từ catalog SKU / facade_grammar. | P1 |
| L4 | **Vòm thật** (cung tròn trên cạnh trên khung, có độ sâu) | `building_tools/btools/building/arch.py` | Thay 9 hộp `arch_top`. | P2 |
| L5 | **Mái theo straight skeleton cho đa giác bất kỳ** (chữ L, chữ U, có lỗ), có `thickness`, `outset` (vươn mái), `border`; gable/hip; thuần Python 932 dòng. | `building_tools/btools/utils/util_skeleton.py`, `building/roof/roof_types.py` | Thay `_add_pitched_roof`; thêm: ngói rải bằng instance theo hàng, máng xối + diềm mái bằng sweep. MIT → có thể viết lại sát logic. | P1 |
| L6 | **Hệ lan can**: trụ góc + 3 kiểu lấp (con tiện / thanh ngang / tường đặc), tay vịn nghiêng theo cầu thang, thanh dưới. Infinigen thêm kiểu kính và tay vịn tròn/vuông. | `building_tools/btools/building/railing/railing.py`; `infinigen/src/infinigen/assets/objects/elements/staircases/straight.py` (tham số handrail) | `spec.railings` → sinh lan can thật; chiều cao/khe hở vẫn kiểm theo quy chuẩn hiện có. | P2 |
| L7 | **Đa dạng cầu thang** (thẳng, L, U, xoắn, cong, công-xôn; đỡ bằng bản đặc/đố/dầm biên/cột) | `infinigen/.../elements/staircases/*.py` | Chỉ lấy biến thể HÌNH; số liệu bậc vẫn do `stair_studio` + gate quyết định (tham số của Infinigen là ngẫu nhiên, không theo chuẩn). | P3 |
| L8 | **Nhóm vật liệu theo mặt trong 1 mesh** (SLABS, WALLS, FRAME, WINDOW_PANES, LOUVERS, ROOF, ROOF_HANGS…) | `building_tools/btools/building/materialgroup.py` | Ít object hơn, ánh xạ vật liệu ổn định cho override/look-target/G-gates. | P2 |
| L9 | **Cặp hàm `x(params)` tất định + `x_rand(rng)` lấy mẫu**, kết quả trả NamedTuple; `--trace codegen` đóng băng lựa chọn ngẫu nhiên thành code. | khắp `infinigen2/` (vd. `objects/window.py`: `window` / `window_rand`), `docs/source/Infinigen2.md` | Mọi cấu kiện kit: tham số trong JSON (người dùng chỉnh được), mặc định tự động, có seed; agent chỉ sửa tham số đã đóng băng chứ không viết hình học tay. | P1 (khuôn) |
| L10 | **Vật liệu = nền + mặt nạ hao mòn**: mòn cạnh (bevel/pointiness), xước, vết bắn, nứt; preset gạch (mạch lõm, masonry có displacement). | `infinigen2/shaders/masks/edgewear.py`, `scratches.py`, `cracks.py`, `composites/bricks.py`, `displacements/masonry.py` | Mở rộng `_apply_weathering`: thêm mòn cạnh, displacement cho gạch/đá. Vệt nước mưa dưới bậu/ô văng KHÔNG có trong Infinigen → phải tự làm (dùng nhãn `is_sill` của L1). | P2 |
| L11 | **Kiểm lỗi trước khi render**: mesh_quality (zero-area, cạnh 0, non-manifold, pháp tuyến lật), uv_coords, backfacing, finite_geometry, material_nodes, shader_complexity, displacement, object_transform, visibility. | `infinigen2/exporters/render_error_check/*.py` (mỗi file 40-180 dòng, numpy `foreach_get`) | Gate mới chạy trước Cycles, rẻ, chặn lỗi trước khi tốn GPU; viết kèm mutation test như các gate khác. | P1 (rẻ) |
| L12 | **Cây & cây leo**: khung cây (recursive paths + space colonization) → curve-to-mesh bán kính theo `rev depth` → instance lá; scatter ivy/moss/grass/ground leaves. | `infinigen/src/infinigen/assets/objects/trees/README.md`, `tree.py`, `branch.py`; `assets/scatters/ivy.py`, `moss.py`; lá `infinigen2/objects/leaf_*.py` | Lấp "asset gap" cây (monstera/cây chậu đang BLOCKED), dây leo mặt tiền, bồn cây. Tránh kernel perf GPL. | P2 |
| L13 | **Đặt đồ có kiểm va chạm**: fcl/trimesh, snap_to_plane, thử lại. | `infinigen2/scenes/placement/collision.py`, `snap.py`, `retry.py` | Đồ trang trí nhỏ (decor) sau khi `cpsat_layout` đặt đồ chính. | P3 |
| L14 | **Camera & bầu trời**: khung hình theo khoảng cách đối tượng, góc phòng; Nishita / Hosek-Wilkie + đèn mặt trời màu ấm theo độ cao mặt trời. | `infinigen2/cameras/framing.py`, `lighting/sky_lighting.py` | So với `setup_cycles_sun_sky` + `sun_study`; lấy công thức màu nắng theo cao độ. | P3 |
| L15 | **Chi tiết nội thất**: len chân tường, trần (lưới đèn, giếng trời, thanh đèn), đồ treo tường, cửa đi (pa-nô/lá sách/kính/khuôn). | `infinigen2/scenes/room/skirting.py`, `ceiling_features.py`, `wall_mounts.py`, `objects/door.py`; `infinigen/.../elements/doors/casing.py` | Interior studio. | P3 |

Không áp dụng: terrain, dưới nước, sinh vật, xuất USD/sim, chạy generator dòng lệnh (pipeline JSON của mình đã làm vai trò đó).

## 3. Thứ tự đề xuất

1. **Khuôn kit** (L9): `arch/kit/` — mỗi cấu kiện = hàm tất định + JSON tham số + `_rand` có seed + test.
2. **L11 gate mesh** — rẻ nhất, bảo vệ mọi bước sau.
3. **L1 + L2 + L3** (tường khoét lỗ, nẹp, fill) trên 1 project, A/B cùng camera.
4. **L5** mái skeleton + ngói instance + máng xối.
5. L6, L10, L12, rồi phần còn lại.

Mỗi bước: đo trước/sau trên cùng camera, cùng project; ghi thời gian render và số object/vertex thật. Chưa có số đo nào ở tài liệu này.

## 4. Chưa kiểm

- Chưa chạy building_tools hay Infinigen trên Blender 4.2.23 của máy này.
- Chưa xác nhận giấy phép `procfunc`.
- Lợi ích trên ảnh của từng bài học là dự đoán, cần A/B.

## 5. Kết quả pilot 2026-12-16 (ĐO THẬT)

### 5.1 Đã làm (chưa commit)
- `arch/kit/`: `meshplan.py`, `mesh_qa.py` (L11), `wall_opening.py` (L1), `profiles.py` (L2), `rules.py`, `blender_io.py`, `ab_wall_demo.py`.
- Tham số: `arch_libraries/kit/kit_rules.json` (base <- office <- by_style <- spec.kit_overrides).
- Test: `tests/test_ai_architect_kit.py` 13/13 OK (unittest). Mutation 4/4 bị bắt (winding má cửa, bỏ mặt má cửa, gắn nhãn bậu sai, bỏ định hướng casing).
- Blender 4.2.23 headless: 2 phong cách x 2 chiều đặt tường (kể cả biến đổi gương) -> 0 lỗi mesh, thể tích có dấu dương, slot vật liệu + thuộc tính `kit_group` đúng.

### 5.2 A/B cùng cảnh (mặt tiền TỔNG HỢP 5 m x 3 tầng, nắng xiên trái, Cycles 64 spp, OPTIX, 1280x720)
Ảnh: `/mnt/2d4726e7-046b-47c7-b9a9-d2a9cc0cfc8d/Work/oss_refs/kit_ab/ab_strip.png`, `ab_zoom.png`.

| | A: hộp (cách blender_arch.py) | B: kit hien_dai | C: kit tan_co_dien (casing) |
|---|---|---|---|
| object mặt tiền | 46 | 3 | 3 |
| đỉnh / mặt | 368 / 276 | 336 / 304 | 476 / 424 |
| lỗi mesh_qa | 0 | 0 | 0 |
| render (s) | 2.60 | 2.44 | 2.49 |
| khác A: sai khác TB / % px lệch >10 | - | 1.27 / 2.91% | 1.57 / 3.52% |

Kết luận thật: cách cũ VỐN đã đặt kính giữa tường nên đã có má cửa; kit thêm bậu, khung lùi trong má, chỉ viền (C) — đúng hình học, ít object hơn, nhưng thay đổi trên ảnh NHỎ (~3% pixel mặt tiền). Khoảng cách tới ảnh tham chiếu chủ yếu KHÔNG nằm ở cấu tạo lỗ cửa.

### 5.3 Pilot vòng lặp nhìn ảnh của agent Antigravity (compare-user-photo, zone 02, 5 vòng, đọc từ pilot_metrics.json)
- 7.16 phút, 11 lần gọi agy; điểm critic 42 -> 42 (dao động 38..48).
- CẢ 5 vòng code agent viết đều lỗi khi chạy trong Blender -> bị khôi phục -> ảnh không đổi (zone_02 trước = sau = 9761 byte). Agent không được xem traceback (bị cắt 240 ký tự, không đưa lại cho agent).
- Vì ảnh không đổi mà điểm vẫn lệch ±5 -> nhiễu của critic ~±5 điểm; cải tiến nhỏ hơn mức này không đo được bằng critic.

### 5.4 Ưu tiên lại (theo số đo)
1. Sửa vòng lặp: đưa traceback cho agent sửa lại trong cùng vòng (self-repair), chạy thử zone trước khi tính là xong.
2. Cây/cảnh quan (L12): cây "kẹo mút" là lỗi lộ nhất trong ảnh pilot.
3. Vật liệu + hao mòn (L10) và ánh sáng.
4. Nối kit vào blender_arch (cờ JSON) — giá trị thấp hơn dự đoán, làm sau.
