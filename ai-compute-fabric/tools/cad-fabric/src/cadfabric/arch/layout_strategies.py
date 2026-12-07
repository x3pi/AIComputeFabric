"""Multi-Typology Structural Grid & Layout Strategy Helpers (Wide Villas, Mini-Hotels, Offices, Clinics, Kindergartens, Light Industrial)."""
import math


def compute_x_grid_axes(width_mm: int, typology_id: str) -> list[dict]:
    """Compute structural X-grid axes (`A, B, ...`) appropriate for lot width & typology.
    - Narrow urban lots (`W <= 7600mm`): classic 2-axis frame `[100, W-100]`.
    - Light industrial portal frame (`light_industrial`): clear span up to 14m before adding center column.
    - Wide lots (`W > 7600mm`): multi-bay RC grid keeping bay spans ~3.6m–5.8m.
    """
    W = int(width_mm)
    tid = str(typology_id or "townhouse").lower()
    if W <= 7600 or (tid == "light_industrial" and W <= 14000):
        return [{"label": "A", "coord_mm": 100}, {"label": "B", "coord_mm": W - 100}]

    max_bay = 12000 if tid == "light_industrial" else 5600
    n_bays = max(2, int(math.ceil((W - 200) / float(max_bay))))
    n_bays = min(n_bays, 5)
    labels = ["A", "B", "C", "D", "E", "F"]
    axes = []
    span = (W - 200) / float(n_bays)
    for i in range(n_bays + 1):
        coord = 100 if i == 0 else ((W - 100) if i == n_bays else int(round((100 + i * span) / 50.0) * 50))
        axes.append({"label": labels[i], "coord_mm": coord})
    return axes


def synthesize_typology_storey_plans(params: dict, typology: dict) -> list[dict] | None:
    """Synthesize typology-tailored `storey_plans` for typologies beyond classic townhouse/F&B/office/villa
    (mini_hotel, clinic, kindergarten, light_industrial), or return None to let the baseline generator handle it.
    """
    tid = str(typology.get("id") or "").lower()
    if tid not in ("mini_hotel", "clinic", "kindergarten", "light_industrial", "high_rise_tower"):
        return None

    floors = max(1, min(30, int(params.get("floors") or (12 if tid == "high_rise_tower" else (2 if tid == "light_industrial" else 4)))))
    h_gnd = max(3200, min(6000, int(params.get("ground_height_mm") or typology.get("default_ground_height_mm") or 3900)))
    h_up = max(3000, min(4800, int(params.get("upper_height_mm") or typology.get("default_upper_height_mm") or 3400)))
    sign_top = str(params.get("signboard_text") or "").strip()

    plans = []
    for fi in range(1, floors + 1):
        if tid == "high_rise_tower":
            if fi == 1:
                plans.append({
                    "name": "Tầng 1 (Sảnh Đón Lobby Thông Thoáng, Lễ Tân & Thương Mại)",
                    "height_mm": h_gnd,
                    "facade_zone": "flush",
                    "opening_style": "curtain_wall",
                    "opening_bays": 5,
                    "wood_soffit": True,
                    "signboard_text": sign_top,
                    "front_room_name": "Sảnh đón Lobby & Khu thương mại dịch vụ T1",
                    "front_room_kind": "dining_shop",
                    "front_furniture": "living_lounge",
                    "rear_room_name": "Phòng trực An ninh BMS, Lễ tân & Hậu cần T1",
                    "rear_room_kind": "dining_shop",
                    "rear_furniture": "office_desks",
                    "wc_count": 1,
                })
            elif fi == floors:
                plans.append({
                    "name": f"Tầng {fi} (Sàn Điều Hành Cấp Cao & Phòng Họp Toàn Cảnh)",
                    "height_mm": h_up,
                    "facade_zone": "recessed_balcony",
                    "recess_mm": 1500,
                    "opening_style": "curtain_wall",
                    "opening_bays": 5,
                    "railing_style": "tempered_glass",
                    "front_room_name": f"Phòng họp Hội đồng & Lounge Điều hành T{fi}",
                    "front_room_kind": "dining_shop",
                    "front_furniture": "vip_round",
                    "rear_room_name": f"Sàn văn phòng điều hành Bắc T{fi}",
                    "rear_room_kind": "dining_shop",
                    "rear_furniture": "office_desks",
                    "wc_count": 1,
                })
            else:
                plans.append({
                    "name": f"Tầng {fi} (Sàn Văn Phòng Điển Hình Không Gian Mở)",
                    "height_mm": h_up,
                    "facade_zone": "flush",
                    "opening_style": "curtain_wall",
                    "opening_bays": 5,
                    "front_room_name": f"Sàn văn phòng mở Khu Nam T{fi}",
                    "front_room_kind": "dining_shop",
                    "front_furniture": "office_desks",
                    "rear_room_name": f"Sàn văn phòng mở Khu Bắc T{fi}",
                    "rear_room_kind": "dining_shop",
                    "rear_furniture": "office_desks",
                    "wc_count": 1,
                })
        elif tid == "mini_hotel":
            if fi == 1:
                plans.append({
                    "name": "Tầng 1 (Sảnh Lễ Tân, Lounge & Bếp Ăn Sáng)",
                    "height_mm": h_gnd,
                    "facade_zone": "flush",
                    "opening_style": "shopfront",
                    "opening_bays": 4,
                    "wood_soffit": True,
                    "pendant_lamps": 4,
                    "signboard_text": sign_top,
                    "signboard_dentils": bool(sign_top),
                    "front_room_name": "Sảnh lễ tân & Lounge khách sạn T1",
                    "front_room_kind": "dining_shop",
                    "front_furniture": "living_lounge",
                    "rear_room_name": "Khu bếp sáng & Kho giặt là T1",
                    "rear_room_kind": "kitchen_dining",
                    "rear_furniture": "service_pantry",
                    "wc_count": 1,
                })
            else:
                plans.append({
                    "name": f"Tầng {fi} (Phòng Nghỉ Tiêu Chuẩn & Deluxe)",
                    "height_mm": h_up,
                    "facade_zone": "recessed_balcony" if fi >= 2 else "flush",
                    "recess_mm": 1350,
                    "opening_style": "sliding_window",
                    "opening_bays": 3,
                    "railing_style": "tempered_glass",
                    "wood_soffit": True,
                    "front_room_name": f"Phòng nghỉ Deluxe mặt tiền T{fi}",
                    "front_room_kind": "bedroom",
                    "front_furniture": "bedroom_suite",
                    "rear_room_name": f"Phòng nghỉ Standard sau T{fi}",
                    "rear_room_kind": "bedroom",
                    "rear_furniture": "bedroom_suite",
                    "wc_count": 2,
                })
        elif tid == "clinic":
            if fi == 1:
                plans.append({
                    "name": "Tầng 1 (Sảnh Đón Tiếp, Quầy Thuốc & Khám Tổng Quát)",
                    "height_mm": h_gnd,
                    "facade_zone": "flush",
                    "opening_style": "shopfront",
                    "opening_bays": 4,
                    "signboard_text": sign_top,
                    "front_room_name": "Sảnh đón tiếp & Chờ khám T1",
                    "front_room_kind": "dining_shop",
                    "front_furniture": "living_lounge",
                    "rear_room_name": "Phòng khám tổng quát & Xét nghiệm T1",
                    "rear_room_kind": "dining_shop",
                    "rear_furniture": "office_desks",
                    "wc_count": 1,
                })
            else:
                plans.append({
                    "name": f"Tầng {fi} (Phòng Thủ Thuật Chuyên Khoa & Tiệt Trùng)",
                    "height_mm": h_up,
                    "facade_zone": "flush",
                    "opening_style": "curtain_wall",
                    "opening_bays": 3,
                    "front_room_name": f"Phòng điều trị chuyên khoa trước T{fi}",
                    "front_room_kind": "dining_shop",
                    "front_furniture": "office_desks",
                    "rear_room_name": f"Phòng tiệt trùng / Chẩn đoán hình ảnh T{fi}",
                    "rear_room_kind": "dining_shop",
                    "rear_furniture": "office_desks",
                    "wc_count": 1,
                })
        elif tid == "kindergarten":
            if fi == 1:
                plans.append({
                    "name": "Tầng 1 (Sảnh Đón Trẻ, Lớp Nhà Trẻ & Bếp 1 Chiều)",
                    "height_mm": h_gnd,
                    "facade_zone": "flush",
                    "opening_style": "french_door",
                    "opening_bays": 4,
                    "signboard_text": sign_top,
                    "planter_hedge": True,
                    "front_room_name": "Sảnh đón trẻ & Phòng sinh hoạt T1",
                    "front_room_kind": "living",
                    "front_furniture": "living_lounge",
                    "rear_room_name": "Bếp ăn bán trú 1 chiều T1",
                    "rear_room_kind": "kitchen_dining",
                    "rear_furniture": "commercial_kitchen",
                    "wc_count": 1,
                })
            else:
                plans.append({
                    "name": f"Tầng {fi} (Khối Lớp Học Mầm Non & Hành Lang Sáng)",
                    "height_mm": h_up,
                    "facade_zone": "recessed_balcony",
                    "recess_mm": 1400,
                    "opening_style": "sliding_window",
                    "opening_bays": 4,
                    "railing_style": "iron_baluster",
                    "front_room_name": f"Lớp học mầm non phía trước T{fi}",
                    "front_room_kind": "living",
                    "front_furniture": "office_desks",
                    "rear_room_name": f"Lớp học mầm non phía sau T{fi}",
                    "rear_room_kind": "living",
                    "rear_furniture": "office_desks",
                    "wc_count": 2,
                })
        elif tid == "light_industrial":
            if fi == 1:
                plans.append({
                    "name": "Tầng 1 (Không Gian Xưởng / Kho Sản Xuất Nhịp Lớn)",
                    "height_mm": h_gnd,
                    "facade_zone": "flush",
                    "opening_style": "shopfront",
                    "opening_bays": 4,
                    "signboard_text": sign_top,
                    "front_room_name": "Khu xuất nhập hàng & Sảnh kỹ thuật T1",
                    "front_room_kind": "dining_shop",
                    "front_furniture": "none",
                    "rear_room_name": "Khu kho vận / Sản xuất chính T1",
                    "rear_room_kind": "dining_shop",
                    "rear_furniture": "none",
                    "wc_count": 1,
                })
            else:
                plans.append({
                    "name": f"Tầng {fi} (Văn Phòng Điều Hành & Kho Nhẹ)",
                    "height_mm": h_up,
                    "facade_zone": "flush",
                    "opening_style": "curtain_wall",
                    "opening_bays": 4,
                    "front_room_name": f"Văn phòng điều hành sản xuất T{fi}",
                    "front_room_kind": "dining_shop",
                    "front_furniture": "office_desks",
                    "rear_room_name": f"Kho vật tư nhẹ / Phòng kỹ thuật T{fi}",
                    "rear_room_kind": "laundry",
                    "rear_furniture": "none",
                    "wc_count": 1,
                })
    return plans


def solve_custom_floorplan_with_cpsat(width_mm: int, depth_mm: int, room_program: list, adjacencies: list = (), max_options: int = 3) -> list:
    """Thin wrapper over `cpsat_layout.solve_floorplan_options` for adaptive custom room zoning."""
    from .cpsat_layout import solve_floorplan_options
    return solve_floorplan_options(
        envelope_width_mm=int(width_mm),
        envelope_depth_mm=int(depth_mm),
        room_program=room_program,
        adjacencies=adjacencies,
        max_options=max_options,
    )
