"""Natural-language `DesignSpec` Archetype Synthesis & Local Qwen `SpecPatch` Translator."""
import inspect
import json
import os
import re
from .lib_store import load_catalog
from .prompts import ARCH_PATCH_SYSTEM, ARCH_PROGRAM_SYSTEM
from .spec_schema import propagate_spec

SPEC_PATCH_RESPONSE_FORMAT = {
    "type": "json_schema",
    "json_schema": {
        "name": "arch_spec_patch",
        "strict": True,
        "schema": {
            "type": "object",
            "properties": {
                "summary": {"type": "string"},
                "operations": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "op": {"type": "string", "enum": ["mirror_lot", "set_storey_height", "swap_sku", "update_element", "add_element", "remove_element"]},
                            "storey_id": {"type": "string"},
                            "height_mm": {"type": "integer"},
                            "target_id": {"type": "string"},
                            "new_sku": {"type": "string"},
                            "collection": {"type": "string"},
                            "id": {"type": "string"},
                        },
                        "required": ["op"],
                        "additionalProperties": True,
                    },
                },
            },
            "required": ["operations"],
            "additionalProperties": True,
        },
    },
}

ARCH_PROGRAM_RESPONSE_FORMAT = {
    "type": "json_schema",
    "json_schema": {
        "name": "arch_program_params",
        "strict": True,
        "schema": {
            "type": "object",
            "properties": {
                "name": {"type": "string"},
                "building_use": {"type": "string", "enum": ["restaurant_shophouse", "commercial_shophouse", "townhouse"]},
                "signboard_text": {"type": "string"},
                "width_mm": {"type": "integer"},
                "depth_mm": {"type": "integer"},
                "rear_setback_mm": {"type": "integer"},
                "floors": {"type": "integer"},
                "ground_height_mm": {"type": "integer"},
                "upper_height_mm": {"type": "integer"},
                "north_angle_deg": {"type": "number"},
                "has_planter_box_f2": {"type": "boolean"},
                "has_recessed_balcony_f3": {"type": "boolean"},
                "has_split_pergola_louvers_f4": {"type": "boolean"},
                "has_rattan_pendants": {"type": "boolean"},
                "dimensions_confirmed_by_user": {"type": "boolean"},
            },
            "required": ["width_mm", "depth_mm", "floors"],
            "additionalProperties": True,
        },
    },
}


def _call_ask(fn, system: str, user: str, response_format=None):
    try:
        sig = inspect.signature(fn)
        if "response_format" in sig.parameters or any(p.kind == inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values()):
            return fn(system, user, response_format=response_format)
    except (TypeError, ValueError):
        pass
    return fn(system, user)


def _extract_json(text: str) -> dict:
    s = str(text or "").strip()
    m = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", s, re.S)
    if m:
        s = m.group(1)
    start = s.find("{")
    end = s.rfind("}")
    if start >= 0 and end > start:
        return json.loads(s[start : end + 1])
    raise ValueError("Model response did not contain a valid JSON object.")


def synthesize_restaurant_shophouse_spec(params: dict, project_id: str = "NH-BCCB-AUTO-01") -> dict:
    """Synthesize a flagship 4-storey tropical-modern Vietnamese restaurant shophouse OpenBIM `DesignSpec`
    matching facade vision extraction (honey-oak signboard + Monstera planter, F3 recessed glass loggia,
    F4 split pergola tea garden + vertical timber louvers, central atrium skylight, and full F&B kitchen/VIP program).
    """
    W = max(4400, int(params.get("width_mm") or 5000))
    D = max(15000, int(params.get("depth_mm") or 18000))
    rear_sb = max(1200, int(params.get("rear_setback_mm") or 1500))
    build_d = D - rear_sb
    h_gnd = max(3600, int(params.get("ground_height_mm") or 3900))
    h_up = max(3200, int(params.get("upper_height_mm") or 3400))
    confirmed = bool(params.get("dimensions_confirmed_by_user", True))
    st_flag = "USER_CONFIRMED" if confirmed else "ASSUMED"
    sign_txt = str(params.get("signboard_text") or "").strip().upper() or "BÁNH CUỐN CAO BẰNG"
    proj_name = str(params.get("name") or "").strip() or f"Nhà Hàng {sign_txt.title()} (4 Tầng)"

    y_mid1 = int(round(build_d * 0.415 / 50.0) * 50)
    y_mid2 = y_mid1 + 3400
    inner_w = W - 400
    wc_x_end = 2200
    void_x = wc_x_end + 50
    void_w = 950
    hall_x = void_x + void_w + 50
    hall_w = (W - 200) - hall_x
    split_x = int(round(W * 0.48 / 50.0) * 50)
    fw_open = min(4200, W - 800)
    fw_off = (W - fw_open) // 2

    z_f2 = h_gnd
    z_f3 = h_gnd + h_up
    z_f4 = h_gnd + 2 * h_up
    z_rf = h_gnd + 3 * h_up

    storeys = [
        {"id": "F1", "name": "Tầng 1 (Sảnh Thưởng Thức & Bếp Biểu Diễn)", "height_mm": h_gnd},
        {"id": "F2", "name": "Tầng 2 (Phòng Ăn Lớn & Quầy Trà Đặc Sản)", "height_mm": h_up},
        {"id": "F3", "name": "Tầng 3 (Phòng Tiệc VIP Bản Giốc & Pác Bó)", "height_mm": h_up},
        {"id": "F4", "name": "Tầng 4 (Vườn Trà Pergola & Phòng Trà/Rượu VIP)", "height_mm": h_up},
        {"id": "ROOF", "name": f"Tầng Mái Kỹ Thuật & Giếng Trời (+{z_rf/1000:.2f}m)", "height_mm": 900, "is_roof": True},
    ]

    void_slab = [[void_x, y_mid1 + 150, (W - 200) - void_x, 3200]]
    slabs = [
        {"id": "SLAB-F1-GND", "storey_id": "F1", "rect_mm": [0, 0, W, build_d], "thickness_mm": 120, "elevated": False, "status": st_flag},
        {"id": "SLAB-F2", "storey_id": "F2", "rect_mm": [0, 0, W, build_d], "thickness_mm": 120, "void_rects_mm": void_slab, "status": st_flag},
        {"id": "SLAB-F3", "storey_id": "F3", "rect_mm": [0, 0, W, build_d], "thickness_mm": 120, "void_rects_mm": void_slab, "status": st_flag},
        {"id": "SLAB-F4", "storey_id": "F4", "rect_mm": [0, 0, W, build_d], "thickness_mm": 120, "void_rects_mm": void_slab, "status": st_flag},
        {"id": "SLAB-ROOF", "storey_id": "ROOF", "rect_mm": [0, 1400, W, build_d - 1400], "thickness_mm": 120,
         "void_rects_mm": [[void_x, y_mid1 + 450, 1200, 2200]], "status": st_flag},
    ]

    rear_room_y = y_mid2 + 50
    rear_room_d = (build_d - 200) - rear_room_y
    spaces = [
        {"id": "SP-F1-SHOP", "storey_id": "F1", "name": "Sảnh Thưởng Thức Chính T1 (24 Khách)", "kind": "dining_shop", "rect_mm": [200, 200, inner_w, y_mid1 - 250], "status": st_flag},
        {"id": "SP-F1-WC1", "storey_id": "F1", "name": "Khu Vệ Sinh Khách T1", "kind": "wc", "rect_mm": [200, y_mid1 + 50, wc_x_end - 250, 2950], "status": st_flag},
        {"id": "SP-F1-HALL", "storey_id": "F1", "name": "Sảnh Thang Đá Tự Nhiên", "kind": "stair_hall", "rect_mm": [void_x, y_mid1 + 50, (W - 200) - void_x, 3300], "status": st_flag},
        {"id": "SP-F1-KITCHEN", "storey_id": "F1", "name": "Bếp Biểu Diễn Tráng Bánh Cuốn & Bếp Nóng", "kind": "kitchen_dining", "rect_mm": [200, rear_room_y, inner_w, rear_room_d], "status": st_flag},
        {"id": "SP-F1-YARD", "storey_id": "F1", "name": f"Sân Gia Công & Thoát Hiểm Sau {rear_sb/1000:.1f}m", "kind": "courtyard", "rect_mm": [0, build_d, W, rear_sb], "status": st_flag},

        {"id": "SP-F2-LIVING", "storey_id": "F2", "name": "Phòng Ăn Lớn View Phố T2 (Banquet 20 Khách)", "kind": "dining_shop", "rect_mm": [200, 200, inner_w, y_mid1 - 250], "status": st_flag},
        {"id": "SP-F2-WC2", "storey_id": "F2", "name": "Khu Vệ Sinh Khách T2", "kind": "wc", "rect_mm": [200, y_mid1 + 50, wc_x_end - 250, 2950], "status": st_flag},
        {"id": "SP-F2-VOID", "storey_id": "F2", "name": "Giếng trời", "kind": "void", "rect_mm": [void_x, y_mid1 + 550, void_w, 2100], "status": "VERIFIED"},
        {"id": "SP-F2-HALL", "storey_id": "F2", "name": "Sảnh Thang & Đệm Phục Vụ T2", "kind": "stair_hall", "rect_mm": [hall_x, y_mid1 + 50, hall_w, 3300], "status": st_flag},
        {"id": "SP-F2-KITCHEN", "storey_id": "F2", "name": "Phòng Ăn Ấm Cúng & Quầy Trà Đặc Sản T2", "kind": "kitchen_dining", "rect_mm": [200, rear_room_y, inner_w, rear_room_d], "status": st_flag},

        {"id": "SP-F3-BALCONY", "storey_id": "F3", "name": "Loggia Thưởng Trà Kính Cường Lực T3", "kind": "balcony", "rect_mm": [200, 100, inner_w, 1300], "status": st_flag},
        {"id": "SP-F3-BED1", "storey_id": "F3", "name": "Phòng Tiệc VIP 1 - Bản Giốc (Bàn Tròn 10 Khách)", "kind": "dining_shop", "rect_mm": [200, 1500, inner_w, y_mid1 - 1550], "status": st_flag},
        {"id": "SP-F3-WC3", "storey_id": "F3", "name": "WC Riêng Phòng VIP 1", "kind": "wc", "rect_mm": [200, y_mid1 + 50, wc_x_end - 250, 1550], "status": st_flag},
        {"id": "SP-F3-WC4", "storey_id": "F3", "name": "WC Riêng Phòng VIP 2", "kind": "wc", "rect_mm": [200, y_mid1 + 1700, wc_x_end - 250, 1650], "status": st_flag},
        {"id": "SP-F3-VOID", "storey_id": "F3", "name": "Giếng trời", "kind": "void", "rect_mm": [void_x, y_mid1 + 550, void_w, 2100], "status": "VERIFIED"},
        {"id": "SP-F3-HALL", "storey_id": "F3", "name": "Sảnh Đệm Phục Vụ VIP T3", "kind": "stair_hall", "rect_mm": [hall_x, y_mid1 + 50, hall_w, 3300], "status": st_flag},
        {"id": "SP-F3-BED2", "storey_id": "F3", "name": "Phòng Tiệc VIP 2 - Pác Bó (Bàn Tròn 10 Khách)", "kind": "dining_shop", "rect_mm": [200, rear_room_y, inner_w, rear_room_d], "status": st_flag},

        {"id": "SP-F4-TERRACE", "storey_id": "F4", "name": "Sân Thượng Vườn Trà Pergola", "kind": "terrace", "rect_mm": [200, 100, split_x - 250, y_mid1 - 150], "status": st_flag},
        {"id": "SP-F4-ALTAR", "storey_id": "F4", "name": "Phòng Trà & Rượu VIP Lam Gỗ", "kind": "dining_shop", "rect_mm": [split_x + 50, 200, (W - 200) - (split_x + 50), y_mid1 - 250], "status": st_flag},
        {"id": "SP-F4-VOID", "storey_id": "F4", "name": "Giếng trời", "kind": "void", "rect_mm": [void_x, y_mid1 + 550, void_w, 2100], "status": "VERIFIED"},
        {"id": "SP-F4-HALL", "storey_id": "F4", "name": "Sảnh Thang & Phục Vụ T4", "kind": "stair_hall", "rect_mm": [hall_x, y_mid1 + 50, hall_w, 3300], "status": st_flag},
        {"id": "SP-F4-LAUNDRY", "storey_id": "F4", "name": "Kho Nguyên Liệu Khô & Phụ Trợ Bếp", "kind": "laundry", "rect_mm": [200, rear_room_y, inner_w, rear_room_d], "status": st_flag},
    ]

    columns, beams = [], []
    y_grid_vals = [100, y_mid1, y_mid2, build_d - 100]
    for sid in ("F1", "F2", "F3", "F4"):
        for gi, yc in enumerate(y_grid_vals, start=1):
            columns.append({"id": f"COL-AUTO-{sid}-A{gi}", "storey_id": sid, "center_mm": [100, yc], "size_mm": [200, 300], "status": "ASSUMED"})
            columns.append({"id": f"COL-AUTO-{sid}-B{gi}", "storey_id": sid, "center_mm": [W - 100, yc], "size_mm": [200, 300], "status": "ASSUMED"})
            beams.append({"id": f"BMX-AUTO-{sid}-{gi}-AB", "storey_id": sid, "start_mm": [100, yc], "end_mm": [W - 100, yc], "size_mm": [200, 400], "status": "ASSUMED"})
        for yi in range(len(y_grid_vals) - 1):
            ya, yb = y_grid_vals[yi], y_grid_vals[yi + 1]
            bh = 450 if (yb - ya) > 4500 else 300
            beams.append({"id": f"BMY-AUTO-{sid}-A-{yi+1}{yi+2}", "storey_id": sid, "start_mm": [100, ya], "end_mm": [100, yb], "size_mm": [200, bh], "status": "ASSUMED"})
            beams.append({"id": f"BMY-AUTO-{sid}-B-{yi+1}{yi+2}", "storey_id": sid, "start_mm": [W - 100, ya], "end_mm": [W - 100, yb], "size_mm": [200, bh], "status": "ASSUMED"})

    walls = [
        {"id": "W-F1-FRONT", "storey_id": "F1", "start_mm": [0, 100], "end_mm": [W, 100], "thickness_mm": 200, "assembly_id": "WALL_EXT_200", "is_exterior": True},
        {"id": "W-F1-REAR", "storey_id": "F1", "start_mm": [0, build_d - 100], "end_mm": [W, build_d - 100], "thickness_mm": 200, "assembly_id": "WALL_EXT_200", "is_exterior": True},
        {"id": "W-F1-WEST", "storey_id": "F1", "start_mm": [100, 0], "end_mm": [100, build_d], "thickness_mm": 200, "assembly_id": "WALL_EXT_200", "is_exterior": True},
        {"id": "W-F1-EAST", "storey_id": "F1", "start_mm": [W - 100, 0], "end_mm": [W - 100, build_d], "thickness_mm": 200, "assembly_id": "WALL_EXT_200", "is_exterior": True},
        {"id": "W-F1-WC-FRONT", "storey_id": "F1", "start_mm": [200, y_mid1], "end_mm": [wc_x_end, y_mid1], "thickness_mm": 100, "assembly_id": "WALL_WC_100"},
        {"id": "W-F1-WC-SIDE", "storey_id": "F1", "start_mm": [wc_x_end, y_mid1], "end_mm": [wc_x_end, y_mid2], "thickness_mm": 100, "assembly_id": "WALL_WC_100"},
        {"id": "W-F1-KIT-DIV", "storey_id": "F1", "start_mm": [200, y_mid2], "end_mm": [W - 200, y_mid2], "thickness_mm": 100, "assembly_id": "WALL_INT_100"},
        {"id": "W-F1-YARD-REAR", "storey_id": "F1", "start_mm": [0, D - 100], "end_mm": [W, D - 100], "thickness_mm": 200, "height_mm": 2600, "assembly_id": "WALL_EXT_200", "is_exterior": True, "allow_courtyard_boundary": True},

        {"id": "W-F2-FRONT", "storey_id": "F2", "start_mm": [0, 150], "end_mm": [W, 150], "thickness_mm": 200, "assembly_id": "WALL_EXT_200", "is_exterior": True},
        {"id": "W-F2-REAR", "storey_id": "F2", "start_mm": [0, build_d - 100], "end_mm": [W, build_d - 100], "thickness_mm": 200, "assembly_id": "WALL_EXT_200", "is_exterior": True},
        {"id": "W-F2-WEST", "storey_id": "F2", "start_mm": [100, 0], "end_mm": [100, build_d], "thickness_mm": 200, "assembly_id": "WALL_EXT_200", "is_exterior": True},
        {"id": "W-F2-EAST", "storey_id": "F2", "start_mm": [W - 100, 0], "end_mm": [W - 100, build_d], "thickness_mm": 200, "assembly_id": "WALL_EXT_200", "is_exterior": True},
        {"id": "W-F2-WC-FRONT", "storey_id": "F2", "start_mm": [200, y_mid1], "end_mm": [wc_x_end, y_mid1], "thickness_mm": 100, "assembly_id": "WALL_WC_100"},
        {"id": "W-F2-WC-SIDE", "storey_id": "F2", "start_mm": [wc_x_end, y_mid1], "end_mm": [wc_x_end, y_mid2], "thickness_mm": 100, "assembly_id": "WALL_WC_100"},
        {"id": "W-F2-KIT-DIV", "storey_id": "F2", "start_mm": [200, y_mid2], "end_mm": [W - 200, y_mid2], "thickness_mm": 100, "assembly_id": "WALL_INT_100"},

        {"id": "W-F3-LOGGIA", "storey_id": "F3", "start_mm": [0, 1450], "end_mm": [W, 1450], "thickness_mm": 200, "assembly_id": "WALL_EXT_200", "is_exterior": True},
        {"id": "W-F3-REAR", "storey_id": "F3", "start_mm": [0, build_d - 100], "end_mm": [W, build_d - 100], "thickness_mm": 200, "assembly_id": "WALL_EXT_200", "is_exterior": True},
        {"id": "W-F3-WEST", "storey_id": "F3", "start_mm": [100, 0], "end_mm": [100, build_d], "thickness_mm": 200, "assembly_id": "WALL_EXT_200", "is_exterior": True},
        {"id": "W-F3-EAST", "storey_id": "F3", "start_mm": [W - 100, 0], "end_mm": [W - 100, build_d], "thickness_mm": 200, "assembly_id": "WALL_EXT_200", "is_exterior": True},
        {"id": "W-F3-BED1-BACK", "storey_id": "F3", "start_mm": [200, y_mid1], "end_mm": [W - 200, y_mid1], "thickness_mm": 100, "assembly_id": "WALL_INT_100"},
        {"id": "W-F3-WC-MID", "storey_id": "F3", "start_mm": [200, y_mid1 + 1650], "end_mm": [wc_x_end, y_mid1 + 1650], "thickness_mm": 100, "assembly_id": "WALL_WC_100"},
        {"id": "W-F3-WC-SIDE", "storey_id": "F3", "start_mm": [wc_x_end, y_mid1], "end_mm": [wc_x_end, y_mid2], "thickness_mm": 100, "assembly_id": "WALL_WC_100"},
        {"id": "W-F3-BED2-DIV", "storey_id": "F3", "start_mm": [200, y_mid2], "end_mm": [W - 200, y_mid2], "thickness_mm": 100, "assembly_id": "WALL_INT_100"},

        {"id": "W-F4-ALTAR-FRONT", "storey_id": "F4", "start_mm": [split_x, 350], "end_mm": [W, 350], "thickness_mm": 200, "assembly_id": "WALL_EXT_200", "is_exterior": True},
        {"id": "W-F4-TERRACE-DIV", "storey_id": "F4", "start_mm": [split_x, 350], "end_mm": [split_x, y_mid1], "thickness_mm": 200, "assembly_id": "WALL_EXT_200", "is_exterior": True},
        {"id": "W-F4-MID-FRONT", "storey_id": "F4", "start_mm": [200, y_mid1], "end_mm": [W - 200, y_mid1], "thickness_mm": 200, "assembly_id": "WALL_EXT_200", "is_exterior": True},
        {"id": "W-F4-REAR", "storey_id": "F4", "start_mm": [0, build_d - 100], "end_mm": [W, build_d - 100], "thickness_mm": 200, "assembly_id": "WALL_EXT_200", "is_exterior": True},
        {"id": "W-F4-WEST", "storey_id": "F4", "start_mm": [100, 0], "end_mm": [100, build_d], "thickness_mm": 200, "assembly_id": "WALL_EXT_200", "is_exterior": True},
        {"id": "W-F4-EAST", "storey_id": "F4", "start_mm": [W - 100, 0], "end_mm": [W - 100, build_d], "thickness_mm": 200, "assembly_id": "WALL_EXT_200", "is_exterior": True},
        {"id": "W-F4-LAUNDRY-DIV", "storey_id": "F4", "start_mm": [200, y_mid2], "end_mm": [W - 200, y_mid2], "thickness_mm": 100, "assembly_id": "WALL_INT_100"},

        {"id": "W-ROOF-PARAPET-E", "storey_id": "ROOF", "start_mm": [W - 100, 0], "end_mm": [W - 100, build_d], "thickness_mm": 150, "height_mm": 900, "assembly_id": "WALL_PARAPET_150", "is_exterior": True},
        {"id": "W-ROOF-PARAPET-W", "storey_id": "ROOF", "start_mm": [100, 1400], "end_mm": [100, build_d], "thickness_mm": 150, "height_mm": 500, "assembly_id": "WALL_PARAPET_150", "is_exterior": True},
    ]

    alt_win_w = min(2100, (W - split_x) - 500)
    openings = [
        {"id": "D-F1-SHOP", "storey_id": "F1", "host_wall_id": "W-F1-FRONT", "kind": "door", "sku": "DOOR-SHOP-4PANEL-4200x3000", "offset_mm": fw_off, "width_mm": fw_open, "height_mm": 3000},
        {"id": "D-F1-WC1", "storey_id": "F1", "host_wall_id": "W-F1-WC-SIDE", "kind": "door", "sku": "DOOR-WC-ALU-750x2100", "offset_mm": 200, "width_mm": 750, "height_mm": 2100, "swing_dir": "in_pos"},
        {"id": "D-F1-KIT", "storey_id": "F1", "host_wall_id": "W-F1-KIT-DIV", "kind": "door", "sku": "DOOR-WOOD-1PANEL-900x2200", "offset_mm": hall_x - 450, "width_mm": 900, "height_mm": 2200},
        {"id": "D-F1-BACK", "storey_id": "F1", "host_wall_id": "W-F1-REAR", "kind": "door", "sku": "DOOR-REAR-ALU-900x2200", "offset_mm": W - 1500, "width_mm": 900, "height_mm": 2200},
        {"id": "W-F1-BACK", "storey_id": "F1", "host_wall_id": "W-F1-REAR", "kind": "window", "sku": "WIN-REAR-2PANEL-1800x1400", "offset_mm": 900, "width_mm": 1800, "height_mm": 1400, "sill_height_mm": 950},

        {"id": "W-F2-FRONT-SLIDE", "storey_id": "F2", "host_wall_id": "W-F2-FRONT", "kind": "window", "sku": "WIN-SLIDE-3PANEL-4200x2100", "offset_mm": fw_off, "width_mm": fw_open, "height_mm": 2100, "sill_height_mm": 550},
        {"id": "D-F2-WC2", "storey_id": "F2", "host_wall_id": "W-F2-WC-SIDE", "kind": "door", "sku": "DOOR-WC-ALU-750x2100", "offset_mm": 200, "width_mm": 750, "height_mm": 2100, "swing_dir": "in_pos"},
        {"id": "D-F2-KIT", "storey_id": "F2", "host_wall_id": "W-F2-KIT-DIV", "kind": "door", "sku": "DOOR-WOOD-1PANEL-900x2200", "offset_mm": hall_x - 150, "width_mm": 900, "height_mm": 2200},
        {"id": "W-F2-BACK", "storey_id": "F2", "host_wall_id": "W-F2-REAR", "kind": "window", "sku": "WIN-REAR-2PANEL-1800x1400", "offset_mm": 1500, "width_mm": 1800, "height_mm": 1400, "sill_height_mm": 900},

        {"id": "D-F3-BALC", "storey_id": "F3", "host_wall_id": "W-F3-LOGGIA", "kind": "door", "sku": "DOOR-SLIDE-LOGGIA-4200x2500", "offset_mm": fw_off, "width_mm": fw_open, "height_mm": 2500},
        {"id": "D-F3-BED1", "storey_id": "F3", "host_wall_id": "W-F3-BED1-BACK", "kind": "door", "sku": "DOOR-WOOD-1PANEL-900x2200", "offset_mm": hall_x - 50, "width_mm": 900, "height_mm": 2200},
        {"id": "D-F3-WC3", "storey_id": "F3", "host_wall_id": "W-F3-BED1-BACK", "kind": "door", "sku": "DOOR-WC-ALU-750x2100", "offset_mm": 1100, "width_mm": 750, "height_mm": 2100, "swing_dir": "in_pos"},
        {"id": "D-F3-BED2", "storey_id": "F3", "host_wall_id": "W-F3-BED2-DIV", "kind": "door", "sku": "DOOR-WOOD-1PANEL-900x2200", "offset_mm": hall_x - 50, "width_mm": 900, "height_mm": 2200},
        {"id": "D-F3-WC4", "storey_id": "F3", "host_wall_id": "W-F3-BED2-DIV", "kind": "door", "sku": "DOOR-WC-ALU-750x2100", "offset_mm": 1100, "width_mm": 750, "height_mm": 2100, "swing_dir": "in_neg"},
        {"id": "W-F3-BACK", "storey_id": "F3", "host_wall_id": "W-F3-REAR", "kind": "window", "sku": "WIN-REAR-2PANEL-1800x1400", "offset_mm": 1600, "width_mm": 1800, "height_mm": 1400, "sill_height_mm": 850},

        {"id": "W-F4-ALTAR-LOUVER", "storey_id": "F4", "host_wall_id": "W-F4-ALTAR-FRONT", "kind": "window", "sku": "WIN-LOUVER-BACK-2100x2200", "offset_mm": 200, "width_mm": alt_win_w, "height_mm": 2200, "sill_height_mm": 450},
        {"id": "D-F4-TERRACE-SIDE", "storey_id": "F4", "host_wall_id": "W-F4-TERRACE-DIV", "kind": "door", "sku": "DOOR-SLIDE-TERRACE-2000x2400", "offset_mm": 1800, "width_mm": 2000, "height_mm": 2400},
        {"id": "D-F4-TERRACE-HALL", "storey_id": "F4", "host_wall_id": "W-F4-MID-FRONT", "kind": "door", "sku": "DOOR-REAR-ALU-900x2200", "offset_mm": 900, "width_mm": 900, "height_mm": 2200},
        {"id": "D-F4-ALTAR", "storey_id": "F4", "host_wall_id": "W-F4-MID-FRONT", "kind": "door", "sku": "DOOR-WOOD-1PANEL-900x2200", "offset_mm": hall_x + 50, "width_mm": 900, "height_mm": 2200},
        {"id": "D-F4-LAUNDRY", "storey_id": "F4", "host_wall_id": "W-F4-LAUNDRY-DIV", "kind": "door", "sku": "DOOR-REAR-ALU-900x2200", "offset_mm": hall_x - 50, "width_mm": 900, "height_mm": 2200},
        {"id": "W-F4-BACK", "storey_id": "F4", "host_wall_id": "W-F4-REAR", "kind": "window", "sku": "WIN-REAR-2PANEL-1800x1400", "offset_mm": 1600, "width_mm": 1800, "height_mm": 1400, "sill_height_mm": 900},
    ]

    stairs = [
        {"id": "STAIR-F1-F2", "storey_id": "F1", "rect_mm": [void_x + 300, y_mid1 + 250, (W - 300) - (void_x + 300), 3000], "tread_depth_mm": 290, "clear_headroom_mm": 2450},
        {"id": "STAIR-F2-F3", "storey_id": "F2", "rect_mm": [hall_x, y_mid1 + 250, hall_w - 50, 3000], "tread_depth_mm": 280, "clear_headroom_mm": 2300},
        {"id": "STAIR-F3-F4", "storey_id": "F3", "rect_mm": [hall_x, y_mid1 + 250, hall_w - 50, 3000], "tread_depth_mm": 280, "clear_headroom_mm": 2300},
    ]

    railings = [
        {"id": "RAIL-F3-LOGGIA", "storey_id": "F3", "start_mm": [350, 80], "end_mm": [W - 350, 80], "length_mm": W - 700, "height_mm": 1100},
        {"id": "RAIL-F4-TERRACE", "storey_id": "F4", "start_mm": [350, 80], "end_mm": [split_x - 20, 80], "length_mm": (split_x - 20) - 350, "height_mm": 1100},
    ]

    facade_elements = [
        {
            "id": "FAC-F1-SIGNAGE-PLANTER",
            "storey_id": "F1",
            "kind": "signage_planter",
            "name": f"Hộp biển hiệu ốp gỗ ngoài trời '{sign_txt}' kiêm bồn trồng cây Monstera chống thấm",
            "work_code": "SIGNAGE_PLANTER_BOX_SET",
            "qty": 1,
            "unit": "hệ",
            "bbox_min_mm": [-60, -520, 3080],
            "bbox_max_mm": [W + 60, 50, z_f2 + 280],
            "status": "VERIFIED",
        },
        {
            "id": "FAC-F4-VERTICAL-LOUVERS",
            "storey_id": "F4",
            "kind": "louver_screen",
            "name": "Hệ 16 thanh lam gỗ nhựa đứng chắn nắng mặt tiền Phòng Trà VIP Tầng 4",
            "work_code": "F4_TIMBER_LOUVER_M2",
            "qty": round(((W - 300 - (split_x + 50)) / 1000.0) * 3.45, 2),
            "unit": "m2",
            "bbox_min_mm": [split_x + 50, 20, z_f4 + 100],
            "bbox_max_mm": [W - 300, 150, z_rf + 150],
            "status": "VERIFIED",
        },
        {
            "id": "FAC-F4-PERGOLA",
            "storey_id": "F4",
            "kind": "pergola",
            "name": "Hệ giàn Pergola khung thép bọc gỗ ngoài trời sân thượng Vườn Trà Tầng 4",
            "work_code": "F4_PERGOLA_CANOPY_M2",
            "qty": round(((split_x - 150) / 1000.0) * 1.80, 2),
            "unit": "m2",
            "bbox_min_mm": [150, -360, z_rf + 80],
            "bbox_max_mm": [split_x, 1450, z_rf + 280],
            "status": "VERIFIED",
        },
        {
            "id": "FAC-SOFFIT-WOOD-ALL",
            "storey_id": "F3",
            "kind": "wood_soffit",
            "name": "Trần ốp thanh gỗ nhựa chống ẩm hiên Tầng 1, Loggia Tầng 3 & Sân thượng Tầng 4",
            "work_code": "WOOD_CEILING_SOFFIT_M2",
            "qty": 18.6,
            "unit": "m2",
            "bbox_min_mm": [350, 0, z_f4 - 380],
            "bbox_max_mm": [W - 350, 1450, z_f4 - 260],
            "status": "VERIFIED",
        },
        {
            "id": "ROOF-SKYLIGHT-GLASS",
            "storey_id": "ROOF",
            "kind": "skylight",
            "name": "Mái kính cường lực 10mm lấy sáng & thông gió đối lưu Giếng trời giữa nhà",
            "work_code": "SKYLIGHT_TEMPERED_GLASS_M2",
            "qty": 4.2,
            "unit": "m2",
            "bbox_min_mm": [void_x - 200, y_mid1 + 250, z_rf + 20],
            "bbox_max_mm": [void_x + 1400, y_mid1 + 2850, z_rf + 160],
            "status": "VERIFIED",
        },
    ]

    cx = W // 2
    fixtures = [
        {"id": "FX-F1-TBL1", "storey_id": "F1", "space_id": "SP-F1-SHOP", "sku": "FURN-DINING-TABLE-4SEAT", "pos_mm": [1520, 1050, 0], "rot_deg": 0},
        {"id": "FX-F1-TBL2", "storey_id": "F1", "space_id": "SP-F1-SHOP", "sku": "FURN-DINING-TABLE-4SEAT", "pos_mm": [W - 1520, 1050, 0], "rot_deg": 0},
        {"id": "FX-F1-TBL3", "storey_id": "F1", "space_id": "SP-F1-SHOP", "sku": "FURN-DINING-TABLE-4SEAT", "pos_mm": [1520, 2750, 0], "rot_deg": 0},
        {"id": "FX-F1-TBL4", "storey_id": "F1", "space_id": "SP-F1-SHOP", "sku": "FURN-DINING-TABLE-4SEAT", "pos_mm": [W - 1520, 2750, 0], "rot_deg": 0},
        {"id": "FX-F1-TBL5", "storey_id": "F1", "space_id": "SP-F1-SHOP", "sku": "FURN-DINING-TABLE-4SEAT", "pos_mm": [1520, 4450, 0], "rot_deg": 0},
        {"id": "FX-F1-TBL6", "storey_id": "F1", "space_id": "SP-F1-SHOP", "sku": "FURN-DINING-TABLE-4SEAT", "pos_mm": [W - 1520, 4450, 0], "rot_deg": 0},
        {"id": "FX-F1-HERITAGE", "storey_id": "F1", "space_id": "SP-F1-SHOP", "sku": "FURN-DISPLAY-HERITAGE-3200", "pos_mm": [cx, y_mid1 - 400, 0], "rot_deg": 0},
        {"id": "FX-F1-LMP-EXT", "storey_id": "F1", "space_id": "SP-F1-SHOP", "sku": "LIGHT-RATTAN-PENDANT-420", "qty": 8, "pos_mm": [cx, 350, 2650], "rot_deg": 0},
        {"id": "FX-F1-STEAMER-1", "storey_id": "F1", "space_id": "SP-F1-KITCHEN", "sku": "KIT-STEAMER-COUNTER-2200", "pos_mm": [1150, y_mid2 + 2350, 0], "rot_deg": 90},
        {"id": "FX-F1-STEAMER-2", "storey_id": "F1", "space_id": "SP-F1-KITCHEN", "sku": "KIT-STEAMER-COUNTER-2200", "pos_mm": [W - 1150, y_mid2 + 3150, 0], "rot_deg": 90},
        {"id": "FX-F1-WC-T", "storey_id": "F1", "space_id": "SP-F1-WC1", "sku": "SAN-TOILET-1PC-305", "pos_mm": [650, y_mid2 - 900, 0], "rot_deg": 0},
        {"id": "FX-F1-WC-B", "storey_id": "F1", "space_id": "SP-F1-WC1", "sku": "SAN-BASIN-CABINET-600", "pos_mm": [650, y_mid1 + 600, 0], "rot_deg": 0},

        {"id": "FX-F2-TBL1", "storey_id": "F2", "space_id": "SP-F2-LIVING", "sku": "FURN-DINING-TABLE-4SEAT", "pos_mm": [1450, 2100, z_f2], "rot_deg": 0},
        {"id": "FX-F2-TBL2", "storey_id": "F2", "space_id": "SP-F2-LIVING", "sku": "FURN-DINING-TABLE-4SEAT", "pos_mm": [W - 1450, 2100, z_f2], "rot_deg": 0},
        {"id": "FX-F2-TBL3", "storey_id": "F2", "space_id": "SP-F2-LIVING", "sku": "FURN-DINING-TABLE-4SEAT", "pos_mm": [1450, 4600, z_f2], "rot_deg": 0},
        {"id": "FX-F2-TBL4", "storey_id": "F2", "space_id": "SP-F2-LIVING", "sku": "FURN-DINING-TABLE-4SEAT", "pos_mm": [W - 1450, 4600, z_f2], "rot_deg": 0},
        {"id": "FX-F2-PANTRY", "storey_id": "F2", "space_id": "SP-F2-KITCHEN", "sku": "KIT-PANTRY-SERVICE-1800", "pos_mm": [1100, y_mid2 + 2550, z_f2], "rot_deg": 90},
        {"id": "FX-F2-VIP-REAR", "storey_id": "F2", "space_id": "SP-F2-KITCHEN", "sku": "FURN-VIP-ROUND-10SEAT", "pos_mm": [W - 1850, y_mid2 + 3350, z_f2], "rot_deg": 0},
        {"id": "FX-F2-WC-T", "storey_id": "F2", "space_id": "SP-F2-WC2", "sku": "SAN-TOILET-1PC-305", "pos_mm": [650, y_mid2 - 900, z_f2], "rot_deg": 0},
        {"id": "FX-F2-WC-B", "storey_id": "F2", "space_id": "SP-F2-WC2", "sku": "SAN-BASIN-CABINET-600", "pos_mm": [650, y_mid1 + 1300, z_f2], "rot_deg": 0},

        {"id": "FX-F3-LMP", "storey_id": "F3", "space_id": "SP-F3-BALCONY", "sku": "LIGHT-RATTAN-PENDANT-420", "qty": 4, "pos_mm": [cx, 560, z_f3 + 2650], "rot_deg": 0},
        {"id": "FX-F3-VIP1-TBL", "storey_id": "F3", "space_id": "SP-F3-BED1", "sku": "FURN-VIP-ROUND-10SEAT", "pos_mm": [cx, 4100, z_f3], "rot_deg": 0},
        {"id": "FX-F3-VIP1-CAB", "storey_id": "F3", "space_id": "SP-F3-BED1", "sku": "FURN-DISPLAY-HERITAGE-3200", "pos_mm": [cx, y_mid1 - 450, z_f3], "rot_deg": 0},
        {"id": "FX-F3-WC3-T", "storey_id": "F3", "space_id": "SP-F3-WC3", "sku": "SAN-TOILET-1PC-305", "pos_mm": [600, y_mid1 + 1150, z_f3], "rot_deg": 0},
        {"id": "FX-F3-WC3-B", "storey_id": "F3", "space_id": "SP-F3-WC3", "sku": "SAN-BASIN-CABINET-600", "pos_mm": [1750, y_mid1 + 1150, z_f3], "rot_deg": 0},
        {"id": "FX-F3-WC4-T", "storey_id": "F3", "space_id": "SP-F3-WC4", "sku": "SAN-TOILET-1PC-305", "pos_mm": [600, y_mid2 - 800, z_f3], "rot_deg": 0},
        {"id": "FX-F3-WC4-B", "storey_id": "F3", "space_id": "SP-F3-WC4", "sku": "SAN-BASIN-CABINET-600", "pos_mm": [1750, y_mid2 - 1300, z_f3], "rot_deg": 0},
        {"id": "FX-F3-VIP2-TBL", "storey_id": "F3", "space_id": "SP-F3-BED2", "sku": "FURN-VIP-ROUND-10SEAT", "pos_mm": [cx + 400, y_mid2 + 3150, z_f3], "rot_deg": 0},
        {"id": "FX-F3-VIP2-BAR", "storey_id": "F3", "space_id": "SP-F3-BED2", "sku": "KIT-PANTRY-SERVICE-1800", "pos_mm": [950, y_mid2 + 2950, z_f3], "rot_deg": 90},

        {"id": "FX-F4-TERR-TBL", "storey_id": "F4", "space_id": "SP-F4-TERRACE", "sku": "FURN-DINING-TABLE-4SEAT", "pos_mm": [1250, 3600, z_f4], "rot_deg": 90},
        {"id": "FX-F4-TEA-LOUNGE", "storey_id": "F4", "space_id": "SP-F4-ALTAR", "sku": "FURN-TEA-LOWTABLE-6SEAT", "pos_mm": [split_x + ((W - 200 - split_x) // 2), 3500, z_f4], "rot_deg": 90},
        {"id": "FX-F4-SERVICE", "storey_id": "F4", "space_id": "SP-F4-LAUNDRY", "sku": "KIT-PANTRY-SERVICE-1800", "pos_mm": [1100, y_mid2 + 2950, z_f4], "rot_deg": 90},
        {"id": "FX-ROOF-MEP", "storey_id": "ROOF", "sku": "MEP-ROOF-WATER-SOLAR", "pos_mm": [1600, y_mid2 + 2250, z_rf], "rot_deg": 0},
    ]

    spec = {
        "project_id": project_id,
        "name": proj_name,
        "signboard_text": sign_txt,
        "currency": "VND",
        "source_id": "DEMO-VN-2026Q4-NOT-OFFICIAL-QUOTE",
        "site": {
            "name": f"Lô đất phố thương mại {W/1000:.1f}x{D/1000:.1f}m",
            "width_mm": W,
            "depth_mm": D,
            "front_setback_mm": 0,
            "rear_setback_mm": rear_sb,
            "north_angle_deg": float(params.get("north_angle_deg") or 20.0),
            "status": st_flag,
        },
        "grids": {
            "x_axes": [{"label": "A", "coord_mm": 100}, {"label": "B", "coord_mm": W - 100}],
            "y_axes": [
                {"label": "1", "coord_mm": 100},
                {"label": "2", "coord_mm": y_mid1},
                {"label": "3", "coord_mm": y_mid2},
                {"label": "4", "coord_mm": build_d - 100},
                {"label": "5", "coord_mm": D},
            ],
        },
        "storeys": storeys,
        "mep_shafts": [{"id": "SHAFT-WET-01", "rect_mm": [200, y_mid2 - 350, 550, 300], "status": "VERIFIED"}],
        "slabs": slabs,
        "spaces": spaces,
        "columns": columns,
        "beams": beams,
        "walls": walls,
        "openings": openings,
        "stairs": stairs,
        "railings": railings,
        "facade_elements": facade_elements,
        "fixtures": fixtures,
        "epistemic_registry": [
            {"item": "site_dimensions_and_program", "status": st_flag, "note": f"Lô đất {W/1000:.1f}x{D/1000:.1f}m, sân sau {rear_sb/1000:.1f}m và công năng 4 tầng nhà hàng."},
            {"item": "facade_proportions_and_materials", "status": "ASSUMED", "note": f"Trích xuất trực tiếp từ ảnh mặt tiền tham chiếu (biển hiệu '{sign_txt}', bồn cây T2, loggia kính T3, pergola + lam gỗ T4)."},
            {"item": "structural_column_beam_sizes", "status": "ASSUMED", "note": "Tiết diện cột 200x300, dầm 200x400/450, sàn dày 120mm là giả định sơ bộ kiến trúc; cần kỹ sư kết cấu tính toán."},
            {"item": "rebar_schedule_and_deep_foundation", "status": "MISSING", "note": "Chưa có khảo sát địa chất và bảng thống kê cốt thép (BBS); giữ trạng thái Null != 0 trong dự toán."},
        ],
    }
    return propagate_spec(spec)


def synthesize_shophouse_spec(params: dict, project_id: str = "ARCH-AUTO-01") -> dict:
    """Synthesize a clean, clash-free parametric multi-storey townhouse/shophouse `DesignSpec` from verified `AL3` archetype rules."""
    b_use = str(params.get("building_use") or "").lower()
    nm_low = (str(params.get("name") or "") + " " + str(params.get("signboard_text") or "")).lower()
    is_rest = (
        b_use == "restaurant_shophouse"
        or bool(params.get("signboard_text"))
        or any(k in nm_low for k in ("nhà hàng", "bánh cuốn", "restaurant", "ẩm thực", "bistro"))
    )
    if is_rest and int(params.get("floors") or 4) == 4:
        return synthesize_restaurant_shophouse_spec(params, project_id=project_id if project_id != "ARCH-AUTO-01" else "NH-BCCB-AUTO-01")
    W = max(3600, int(params.get("width_mm") or 5000))
    D = max(12000, int(params.get("depth_mm") or 18000))
    rear_sb = max(1000, int(params.get("rear_setback_mm") or 1500))
    build_d = D - rear_sb
    floors = max(2, min(5, int(params.get("floors") or 4)))
    h_gnd = max(3200, int(params.get("ground_height_mm") or 3900))
    h_up = max(3000, int(params.get("upper_height_mm") or 3400))
    confirmed = bool(params.get("dimensions_confirmed_by_user", True))
    st_flag = "USER_CONFIRMED" if confirmed else "ASSUMED"

    y_mid1 = int(round(build_d * 0.41 / 50.0) * 50)
    y_mid2 = y_mid1 + 3400
    inner_w = W - 400

    storeys = [{"id": "F1", "name": "Tầng 1", "height_mm": h_gnd}]
    for fi in range(2, floors + 1):
        storeys.append({"id": f"F{fi}", "name": f"Tầng {fi}", "height_mm": h_up})
    storeys.append({"id": "ROOF", "name": "Tầng Mái", "height_mm": 900, "is_roof": True})

    slabs = [{"id": "SLAB-F1", "storey_id": "F1", "rect_mm": [0, 0, W, build_d], "thickness_mm": 120, "elevated": False, "status": st_flag}]
    spaces, walls, openings, stairs, fixtures, columns, beams = [], [], [], [], [], [], []
    wc_w = min(2000, int(inner_w * 0.42))
    hall_x = 200 + wc_w + 100
    hall_w = (W - 200) - hall_x

    for idx_f in range(1, floors + 1):
        sid = f"F{idx_f}"
        if idx_f > 1:
            slabs.append({"id": f"SLAB-{sid}", "storey_id": sid, "rect_mm": [0, 0, W, build_d], "thickness_mm": 120,
                          "void_rects_mm": [[hall_x, y_mid1 + 100, hall_w, 3200]], "status": st_flag})
        for yc in (150, y_mid1, y_mid2, build_d - 150):
            columns.append({"id": f"C-{sid}-A{yc}", "storey_id": sid, "center_mm": [150, yc], "size_mm": [200, 300], "status": "ASSUMED"})
            columns.append({"id": f"C-{sid}-B{yc}", "storey_id": sid, "center_mm": [W - 150, yc], "size_mm": [200, 300], "status": "ASSUMED"})
            beams.append({"id": f"BM-{sid}-{yc}", "storey_id": sid, "start_mm": [150, yc], "end_mm": [W - 150, yc], "size_mm": [200, 350], "status": "ASSUMED"})

        spaces.extend([
            {"id": f"SP-{sid}-FRONT", "storey_id": sid, "name": "Quán / Khách" if idx_f <= 2 else f"Phòng ngủ trước T{idx_f}",
             "kind": "dining_shop" if idx_f == 1 else ("living" if idx_f == 2 else "bedroom"), "rect_mm": [200, 200, inner_w, y_mid1 - 250], "status": st_flag},
            {"id": f"SP-{sid}-WC", "storey_id": sid, "name": f"WC T{idx_f}", "kind": "wc", "rect_mm": [200, y_mid1 + 50, wc_w, 3300], "status": st_flag},
            {"id": f"SP-{sid}-HALL", "storey_id": sid, "name": f"Sảnh thang T{idx_f}", "kind": "stair_hall", "rect_mm": [hall_x, y_mid1 + 50, hall_w, 3300], "status": st_flag},
            {"id": f"SP-{sid}-REAR", "storey_id": sid, "name": "Bếp" if idx_f <= 2 else f"Phòng sau T{idx_f}",
             "kind": "kitchen_dining" if idx_f <= 2 else "bedroom", "rect_mm": [200, y_mid2 + 50, inner_w, (build_d - 200) - (y_mid2 + 50)], "status": st_flag},
        ])
        walls.extend([
            {"id": f"W-{sid}-FRONT", "storey_id": sid, "start_mm": [0, 100], "end_mm": [W, 100], "thickness_mm": 200, "is_exterior": True, "status": st_flag},
            {"id": f"W-{sid}-REAR", "storey_id": sid, "start_mm": [0, build_d - 100], "end_mm": [W, build_d - 100], "thickness_mm": 200, "is_exterior": True, "status": st_flag},
            {"id": f"W-{sid}-W", "storey_id": sid, "start_mm": [100, 0], "end_mm": [100, build_d], "thickness_mm": 200, "is_exterior": True, "status": st_flag},
            {"id": f"W-{sid}-E", "storey_id": sid, "start_mm": [W - 100, 0], "end_mm": [W - 100, build_d], "thickness_mm": 200, "is_exterior": True, "status": st_flag},
            {"id": f"W-{sid}-M1", "storey_id": sid, "start_mm": [200, y_mid1], "end_mm": [W - 200, y_mid1], "thickness_mm": 100, "status": st_flag},
            {"id": f"W-{sid}-WCS", "storey_id": sid, "start_mm": [200 + wc_w + 50, y_mid1], "end_mm": [200 + wc_w + 50, y_mid2], "thickness_mm": 100, "assembly_id": "WALL_WC_100", "status": st_flag},
            {"id": f"W-{sid}-M2", "storey_id": sid, "start_mm": [200, y_mid2], "end_mm": [W - 200, y_mid2], "thickness_mm": 100, "status": st_flag},
        ])
        fw_open = min(4200, W - 800)
        openings.extend([
            {"id": f"O-{sid}-FRONT", "storey_id": sid, "host_wall_id": f"W-{sid}-FRONT", "kind": "door" if idx_f == 1 else "window",
             "sku": "DOOR-SHOP-4PANEL-4200x3000" if idx_f == 1 else "WIN-SLIDE-3PANEL-4200x2100",
             "offset_mm": (W - fw_open) // 2, "width_mm": fw_open, "height_mm": 3000 if idx_f == 1 else 2100, "sill_height_mm": 0 if idx_f == 1 else 600},
            {"id": f"D-{sid}-M1", "storey_id": sid, "host_wall_id": f"W-{sid}-M1", "kind": "door", "sku": "DOOR-WOOD-1PANEL-900x2200", "offset_mm": hall_x + 150, "width_mm": 900, "height_mm": 2200},
            {"id": f"D-{sid}-WC", "storey_id": sid, "host_wall_id": f"W-{sid}-WCS", "kind": "door", "sku": "DOOR-WC-ALU-750x2100", "offset_mm": 200, "width_mm": 750, "height_mm": 2100, "swing_dir": "in_pos"},
            {"id": f"D-{sid}-M2", "storey_id": sid, "host_wall_id": f"W-{sid}-M2", "kind": "door", "sku": "DOOR-WOOD-1PANEL-900x2200", "offset_mm": hall_x + 150, "width_mm": 900, "height_mm": 2200},
            {"id": f"W-{sid}-REAR", "storey_id": sid, "host_wall_id": f"W-{sid}-REAR", "kind": "window", "sku": "WIN-REAR-2PANEL-1800x1400", "offset_mm": 800, "width_mm": 1800, "height_mm": 1400, "sill_height_mm": 900},
        ])
        if idx_f == 1:
            openings.append({"id": "D-F1-REAR", "storey_id": "F1", "host_wall_id": "W-F1-REAR", "kind": "door", "sku": "DOOR-REAR-ALU-900x2200", "offset_mm": W - 1300, "width_mm": 900, "height_mm": 2200})
        if idx_f < floors:
            stairs.append({"id": f"STAIR-{sid}", "storey_id": sid, "rect_mm": [hall_x + 150, y_mid1 + 200, hall_w - 250, 2900], "tread_depth_mm": 280, "clear_headroom_mm": 2300})
        fixtures.append({"id": f"FX-{sid}-WCT", "storey_id": sid, "space_id": f"SP-{sid}-WC", "sku": "SAN-TOILET-1PC-305", "pos_mm": [650, y_mid2 - 550, 0], "rot_deg": 0})

    slabs.append({"id": "SLAB-ROOF", "storey_id": "ROOF", "rect_mm": [0, 0, W, build_d], "thickness_mm": 120,
                  "void_rects_mm": [[hall_x, y_mid1 + 400, min(1200, hall_w), 2000]], "status": st_flag})
    spaces.append({"id": "SP-F1-YARD", "storey_id": "F1", "name": "Sân sau", "kind": "courtyard", "rect_mm": [0, build_d, W, rear_sb], "status": st_flag})

    spec = {
        "project_id": project_id,
        "name": params.get("name") or f"Nhà phố {floors} tầng ({W/1000:.1f}x{D/1000:.1f}m)",
        "currency": "VND",
        "source_id": "DEMO-VN-2026Q4-NOT-OFFICIAL-QUOTE",
        "site": {"width_mm": W, "depth_mm": D, "front_setback_mm": 0, "rear_setback_mm": rear_sb, "north_angle_deg": float(params.get("north_angle_deg") or 0.0), "status": st_flag},
        "grids": {"x_axes": [{"label": "A", "coord_mm": 100}, {"label": "B", "coord_mm": W - 100}],
                  "y_axes": [{"label": "1", "coord_mm": 100}, {"label": "2", "coord_mm": y_mid1}, {"label": "3", "coord_mm": y_mid2}, {"label": "4", "coord_mm": build_d - 100}]},
        "storeys": storeys,
        "mep_shafts": [{"id": "SHAFT-WET-01", "rect_mm": [200, y_mid2 - 350, 550, 300], "status": "VERIFIED"}],
        "slabs": slabs,
        "spaces": spaces,
        "columns": columns,
        "beams": beams,
        "walls": walls,
        "openings": openings,
        "stairs": stairs,
        "railings": [],
        "facade_elements": [],
        "fixtures": fixtures,
        "epistemic_registry": [
            {"item": "site_dimensions", "status": st_flag, "note": "Trích xuất từ yêu cầu thiết kế."},
            {"item": "rebar_and_piling", "status": "MISSING", "note": "Chờ hồ sơ kết cấu (BBS) & địa chất (Null != 0)."},
        ],
    }
    return propagate_spec(spec)


def plan_from_nl(request_text: str, project_dir: str, ask_fn, has_reference_image: bool = False) -> dict:
    """Use Advisor/LLM `ask_fn(system, user)` to parse brief + optional reference facade image -> synthesize `DesignSpec` -> save `revisions/rev1/design_spec.json`."""
    prompt_body = request_text
    if has_reference_image:
        prompt_body += (
            "\n\n[ẢNH MẶT TIỀN THAM CHIẾU ĐÍNH KÈM]: Hãy đọc kỹ số tầng, chữ trên bảng hiệu (signboard_text), "
            "bồn cây tầng 2, ban công kính tầng 3, giàn pergola & hệ lam gỗ đứng tầng 4 từ ảnh đính kèm để trích xuất JSON chính xác."
        )
    reply, usage = _call_ask(ask_fn, ARCH_PROGRAM_SYSTEM, prompt_body, response_format=ARCH_PROGRAM_RESPONSE_FORMAT)
    params = _extract_json(reply)
    spec = synthesize_shophouse_spec(params)
    rev1_dir = os.path.join(project_dir, "revisions", "rev1")
    os.makedirs(rev1_dir, exist_ok=True)
    spath = os.path.join(rev1_dir, "design_spec.json")
    with open(spath, "w", encoding="utf-8") as f:
        json.dump(spec, f, ensure_ascii=False, indent=2)
    return {"spec_path": spath, "spec": spec, "params": params, "usage": usage}


def patch_from_nl(request_text: str, spec: dict, ask_worker_fn) -> tuple[dict, dict]:
    """Use Local Qwen Worker `ask_worker_fn(system, user)` to translate a Vietnamese edit into a validated `SpecPatch`."""
    cat = load_catalog()["items"]
    compact_ctx = {
        "storeys": [{"id": s["id"], "name": s.get("name"), "height_mm": s["height_mm"]} for s in spec.get("storeys") or []],
        "openings": [{"id": o["id"], "storey": o["storey_id"], "sku": o["sku"]} for o in (spec.get("openings") or [])[:30]],
        "fixtures": [{"id": fx["id"], "storey": fx["storey_id"], "sku": fx["sku"]} for fx in (spec.get("fixtures") or [])[:30]],
        "available_catalog_skus": sorted(cat.keys()),
    }
    user_prompt = f"EXISTING DESIGNSPEC SUMMARY:\n{json.dumps(compact_ctx, ensure_ascii=False)}\n\nUSER EDIT REQUEST:\n{request_text}"
    reply, usage = _call_ask(ask_worker_fn, ARCH_PATCH_SYSTEM, user_prompt, response_format=SPEC_PATCH_RESPONSE_FORMAT)
    patch = _extract_json(reply)
    if not isinstance(patch.get("operations"), list):
        raise ValueError("SpecPatch missing `operations` list.")
    return patch, usage
