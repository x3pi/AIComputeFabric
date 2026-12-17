/**
 * Stage 04 — Unified Architectural Floorplan Geometry Model & Validation Engine
 *
 * Single source of truth shared between:
 *  - 2D Top-Down Interactive CAD SVG Canvas
 *  - 3D Isometric Cutaway Three.js Renderer
 *  - AI Agent 60s Drawing Choreography
 *  - AI Chat Natural-Language Targeted Floorplan Edits
 *  - Stage 05 3D/BIM Handoff
 *
 * Coordinate system (meters):
 *  X: 0 .. buildingWidth  (left -> right)
 *  Y: 0 .. buildingLength (0 = rear/back, buildingLength = front/street facade)
 */

import {
  buildPlanarGraphFromWalls,
  reconcileRoomsFromPlanarFaces,
} from './planarGraphEngine.js';

export { buildPlanarGraphFromWalls, reconcileRoomsFromPlanarFaces };

export const FLOORPLAN_LAYERS_META = [
  { id: 'boundary', label: 'Ranh giới xây dựng', defaultVisible: true, defaultLocked: true },
  { id: 'overall', label: 'Mặt bằng tổng thể', defaultVisible: true, defaultLocked: false },
  { id: 'walls', label: 'Tường và vách', defaultVisible: true, defaultLocked: false },
  { id: 'openings', label: 'Cửa và cửa sổ', defaultVisible: true, defaultLocked: false },
  { id: 'stairs', label: 'Cầu thang', defaultVisible: true, defaultLocked: true },
  { id: 'furniture', label: 'Nội thất', defaultVisible: true, defaultLocked: false },
  { id: 'dimensions', label: 'Kích thước', defaultVisible: true, defaultLocked: false },
  { id: 'notes', label: 'Ghi chú', defaultVisible: true, defaultLocked: false },
  { id: 'shafts', label: 'Trục kỹ thuật', defaultVisible: true, defaultLocked: true },
];

export const ROOM_KINDS = [
  { id: 'living', label: 'Phòng khách', fill: 'rgba(229, 198, 146, 0.14)', accent: '#E5C692', minW: 2.6, minH: 2.8, minArea: 10 },
  { id: 'kitchen', label: 'Bếp & Ăn', fill: 'rgba(218, 179, 120, 0.13)', accent: '#DFBA82', minW: 2.2, minH: 2.2, minArea: 7.5 },
  { id: 'bedroom', label: 'Phòng ngủ', fill: 'rgba(196, 214, 232, 0.12)', accent: '#B8D4EE', minW: 2.2, minH: 2.4, minArea: 6.5 },
  { id: 'master', label: 'PN Master', fill: 'rgba(232, 206, 162, 0.15)', accent: '#ECCB92', minW: 2.8, minH: 3.0, minArea: 10 },
  { id: 'office', label: 'Phòng làm việc', fill: 'rgba(182, 216, 204, 0.12)', accent: '#A8D8C8', minW: 1.8, minH: 2.0, minArea: 4.5 },
  { id: 'worship', label: 'Phòng thờ', fill: 'rgba(222, 188, 142, 0.13)', accent: '#DFB67E', minW: 1.8, minH: 2.0, minArea: 4.5 },
  { id: 'wc', label: 'WC / Tắm', fill: 'rgba(148, 198, 224, 0.14)', accent: '#8CC4E2', minW: 1.2, minH: 1.4, minArea: 2.0 },
  { id: 'garage', label: 'Sân trước / Gara', fill: '#F3F4F6', accent: '#6B7280', minW: 2.2, minH: 1.8, minArea: 5.0 },
  { id: 'rearyard', label: 'Sân sau / Tiểu cảnh', fill: '#EEF6F0', accent: '#4D8B5B', minW: 1.2, minH: 1.0, minArea: 1.5 },
  { id: 'balcony', label: 'Ban công / Sân thượng', fill: '#EEF6F0', accent: '#4D8B5B', minW: 1.2, minH: 1.1, minArea: 2.0 },
  { id: 'corridor', label: 'Hành lang / Sảnh thang', fill: '#F8F9FA', accent: '#9CA3AF', minW: 1.0, minH: 1.2, minArea: 1.8 },
  { id: 'laundry', label: 'Giặt phơi / Kho', fill: '#F3F4F6', accent: '#6B7280', minW: 1.2, minH: 1.4, minArea: 2.0 },
];

export const DOOR_VARIANTS = [
  { id: 'single', label: 'Cửa đơn', defaultWidth: 0.9, height: 2.2 },
  { id: 'double', label: 'Cửa đôi', defaultWidth: 1.6, height: 2.3 },
  { id: 'sliding', label: 'Cửa trượt', defaultWidth: 1.8, height: 2.3 },
  { id: 'glass', label: 'Cửa kính', defaultWidth: 2.2, height: 2.4 },
];

export const WINDOW_VARIANTS = [
  { id: 'casement', label: 'Cửa mở', defaultWidth: 1.2, height: 1.4, sill: 0.9 },
  { id: 'sliding', label: 'Cửa trượt', defaultWidth: 1.6, height: 1.4, sill: 0.9 },
  { id: 'panoramic', label: 'Cửa kính lớn', defaultWidth: 2.4, height: 1.9, sill: 0.45 },
];

export const STAIR_VARIANTS = [
  { id: 'straight', label: 'Thang thẳng', defaultW: 1.1, defaultH: 3.4 },
  { id: 'l-shape', label: 'Thang chữ L', defaultW: 1.9, defaultH: 2.8 },
  { id: 'u-shape', label: 'Thang chữ U', defaultW: 2.2, defaultH: 3.0 },
  { id: 'spiral', label: 'Thang xoắn', defaultW: 1.8, defaultH: 1.8 },
];

export const FURNITURE_VARIANTS = [
  { id: 'bed', subtype: 'bed', sku: 'FURN-BED-DOUBLE-1800', label: 'Giường đôi 1.8m', defaultW: 1.8, defaultH: 2.05, heightM: 0.95 },
  { id: 'bed_single', subtype: 'bed_single', sku: 'FURN-BED-SINGLE-1200', label: 'Giường đơn 1.2m', defaultW: 1.2, defaultH: 2.0, heightM: 0.9 },
  { id: 'wardrobe', subtype: 'wardrobe', sku: 'FURN-WARDROBE-GLASS-2400', label: 'Tủ áo 2.4m', defaultW: 2.4, defaultH: 0.6, heightM: 2.4 },
  { id: 'sofa', subtype: 'sofa', sku: 'FURN-SOFA-LIVING-SET', label: 'Sofa phòng khách', defaultW: 2.6, defaultH: 1.65, heightM: 0.82 },
  { id: 'dining', subtype: 'dining', sku: 'FURN-DINING-TABLE-4SEAT', label: 'Bàn ăn 4 ghế', defaultW: 1.2, defaultH: 0.75, heightM: 0.75 },
  { id: 'kitchen', subtype: 'kitchen', sku: 'KIT-HOME-CABINET-2800', label: 'Tủ bếp 2.8m', defaultW: 2.8, defaultH: 0.6, heightM: 0.86 },
  { id: 'desk', subtype: 'desk', sku: 'FURN-BEDROOM-DESK-1200', label: 'Bàn làm việc 1.2m', defaultW: 1.2, defaultH: 0.6, heightM: 0.75 },
  { id: 'tv_console', subtype: 'tv_console', sku: 'FURN-TV-WALL-CONSOLE-2800', label: 'Kệ TV 2.8m', defaultW: 2.8, defaultH: 0.42, heightM: 0.52 },
  { id: 'altar', subtype: 'altar', sku: 'FURN-ALTAR-HERITAGE-1750', label: 'Án gian thờ', defaultW: 1.75, defaultH: 0.81, heightM: 1.27 },
  { id: 'toilet', subtype: 'toilet', sku: 'SAN-TOILET-1PC-305', label: 'Bồn cầu 1 khối', defaultW: 0.39, defaultH: 0.7, heightM: 0.73 },
  { id: 'basin', subtype: 'basin', sku: 'SAN-BASIN-CABINET-600', label: 'Lavabo tủ gương', defaultW: 0.6, defaultH: 0.46, heightM: 0.82 },
  { id: 'shower', subtype: 'shower', sku: 'SAN-SHOWER-RAIN-900', label: 'Sen tắm đứng', defaultW: 0.9, defaultH: 0.9, heightM: 2.1 },
];

let uidSeq = 1;
export function nextFpId(prefix = 'fp') {
  uidSeq += 1;
  return `${prefix}_${uidSeq.toString(36)}_${Math.random().toString(36).slice(2, 5)}`;
}

export function roundM(val, step = 0.05) {
  return Math.round(val / step) * step;
}

export function round2(val) {
  return Math.round(val * 100) / 100;
}

export function clamp(val, min, max) {
  return Math.max(min, Math.min(max, val));
}

export function getRoomKindMeta(kind) {
  return ROOM_KINDS.find((k) => k.id === kind) || ROOM_KINDS[2];
}

export function createDefaultLayersState() {
  const out = {};
  FLOORPLAN_LAYERS_META.forEach((l) => {
    out[l.id] = { visible: l.defaultVisible, locked: l.defaultLocked };
  });
  return out;
}

export function cloneFloorplan(fp) {
  return JSON.parse(JSON.stringify(fp));
}

/**
 * Generates wall segments cleanly from the building envelope and room partitions
 * without duplicating shared walls.
 */
export function buildWallsForFloor(floorNumber, W, L, rooms, customWalls = []) {
  const walls = [];
  const wallH = floorNumber === 1 ? 3.5 : 3.2;
  const extT = 0.22;
  const intT = 0.11;

  // 4 exterior envelope walls (back, right, front, left)
  walls.push(
    { id: `w_f${floorNumber}_rear`, x1: 0, y1: 0, x2: W, y2: 0, thickness: extT, height: wallH, isExterior: true, side: 'rear' },
    { id: `w_f${floorNumber}_right`, x1: W, y1: 0, x2: W, y2: L, thickness: extT, height: wallH, isExterior: true, side: 'right' },
    { id: `w_f${floorNumber}_front`, x1: 0, y1: L, x2: W, y2: L, thickness: extT, height: wallH, isExterior: true, side: 'front' },
    { id: `w_f${floorNumber}_left`, x1: 0, y1: 0, x2: 0, y2: L, thickness: extT, height: wallH, isExterior: true, side: 'left' }
  );

  // Deduplicate internal partition edges derived from rooms
  const segMap = new Map();
  const addInternalSeg = (x1, y1, x2, y2) => {
    const ax = round2(x1);
    const ay = round2(y1);
    const bx = round2(x2);
    const by = round2(y2);
    if (Math.hypot(bx - ax, by - ay) < 0.25) return;
    // Skip if lying on exterior envelope
    const eps = 0.08;
    if (
      (Math.abs(ay) < eps && Math.abs(by) < eps) ||
      (Math.abs(ay - L) < eps && Math.abs(by - L) < eps) ||
      (Math.abs(ax) < eps && Math.abs(bx) < eps) ||
      (Math.abs(ax - W) < eps && Math.abs(bx - W) < eps)
    ) {
      return;
    }
    const p1 = ax < bx || (ax === bx && ay <= by) ? `${ax},${ay}` : `${bx},${by}`;
    const p2 = ax < bx || (ax === bx && ay <= by) ? `${bx},${by}` : `${ax},${ay}`;
    const key = `${p1}|${p2}`;
    if (!segMap.has(key)) {
      segMap.set(key, {
        id: `w_f${floorNumber}_i${segMap.size + 1}`,
        x1: ax < bx || (ax === bx && ay <= by) ? ax : bx,
        y1: ax < bx || (ax === bx && ay <= by) ? ay : by,
        x2: ax < bx || (ax === bx && ay <= by) ? bx : ax,
        y2: ax < bx || (ax === bx && ay <= by) ? by : ay,
        thickness: intT,
        height: wallH - 0.1,
        isExterior: false,
      });
    }
  };

  rooms.forEach((r) => {
    if (r.kind === 'corridor' || r.kind === 'balcony' || r.kind === 'garage' || r.kind === 'rearyard') {
      if (r.kind === 'balcony' || r.kind === 'garage') {
        addInternalSeg(r.x, r.y, r.x + r.w, r.y);
      } else if (r.kind === 'rearyard') {
        addInternalSeg(r.x, r.y + r.h, r.x + r.w, r.y + r.h);
      }
      return;
    }
    addInternalSeg(r.x, r.y, r.x + r.w, r.y);
    addInternalSeg(r.x + r.w, r.y, r.x + r.w, r.y + r.h);
    addInternalSeg(r.x, r.y + r.h, r.x + r.w, r.y + r.h);
    addInternalSeg(r.x, r.y, r.x, r.y + r.h);
  });

  segMap.forEach((seg) => walls.push(seg));
  customWalls.forEach((cw) => walls.push(cw));
  return walls;
}

/**
 * Generates standard architectural furniture inside a room based on its kind & bounds.
 */
export function generateFurnitureForRoom(room, floorNumber) {
  const items = [];
  const pad = 0.25;
  const cx = room.x + room.w / 2;
  const cy = room.y + room.h / 2;

  if (room.kind === 'living') {
    const sofaW = clamp(room.w * 0.56, 1.6, 2.5);
    const sofaH = 0.9;
    items.push({
      id: nextFpId('furn'),
      variant: 'sofa',
      label: 'Sofa chính',
      roomId: room.id,
      x: round2(room.x + pad),
      y: round2(cy - sofaH / 2),
      w: round2(Math.min(sofaW, room.w - pad * 2)),
      h: sofaH,
      rotation: 0,
    });
    if (room.w >= 3.2 && room.h >= 3.0) {
      items.push({
        id: nextFpId('furn'),
        variant: 'cabinet',
        label: 'Kệ TV',
        roomId: room.id,
        x: round2(room.x + room.w - 0.55 - pad),
        y: round2(cy - 0.8),
        w: 0.45,
        h: 1.6,
        rotation: 90,
      });
    }
  } else if (room.kind === 'kitchen') {
    const kW = clamp(room.w - pad * 2, 1.5, 3.0);
    items.push({
      id: nextFpId('furn'),
      variant: 'kitchen',
      label: 'Hệ tủ bếp',
      roomId: room.id,
      x: round2(room.x + pad),
      y: round2(room.y + pad),
      w: round2(kW),
      h: 0.65,
      rotation: 0,
    });
    if (room.h >= 2.6) {
      const dW = clamp(room.w * 0.52, 1.2, 1.75);
      items.push({
        id: nextFpId('furn'),
        variant: 'dining',
        label: 'Bàn ăn 6 ghế',
        roomId: room.id,
        x: round2(cx - dW / 2),
        y: round2(room.y + room.h - 1.25),
        w: round2(dW),
        h: 0.9,
        rotation: 0,
      });
    }
  } else if (room.kind === 'bedroom' || room.kind === 'master') {
    const bedW = room.w >= 3.2 ? (room.kind === 'master' ? 1.8 : 1.6) : 1.2;
    const bedH = 2.0;
    const fitW = round2(Math.min(bedW, room.w - pad * 2));
    const fitH = round2(Math.min(bedH, room.h - pad * 2));
    items.push({
      id: nextFpId('furn'),
      variant: bedW <= 1.25 ? 'bed_single' : 'bed',
      subtype: bedW <= 1.25 ? 'bed_single' : 'bed',
      sku: bedW <= 1.25 ? 'FURN-BED-SINGLE-1200' : (bedW <= 1.65 ? 'FURN-BED-QUEEN-1600' : 'FURN-BED-DOUBLE-1800'),
      label: bedW <= 1.25 ? 'Giường đơn 1.2m' : (bedW <= 1.65 ? 'Giường Queen 1.6m' : 'Giường đôi 1.8m'),
      roomId: room.id,
      x: round2(clamp(cx - fitW / 2, room.x + 0.08, room.x + room.w - fitW - 0.08)),
      y: round2(clamp(room.y + pad + 0.08, room.y + 0.08, room.y + room.h - fitH - 0.08)),
      w: fitW,
      h: fitH,
      heightM: 0.95,
      rotation: 0,
    });
    if (room.h >= 3.2 && room.w >= 2.8) {
      const cabW = room.w >= 3.6 ? 2.4 : 1.6;
      items.push({
        id: nextFpId('furn'),
        variant: 'wardrobe',
        subtype: 'wardrobe',
        sku: cabW >= 2.2 ? 'FURN-WARDROBE-GLASS-2400' : 'FURN-WARDROBE-1600',
        label: cabW >= 2.2 ? 'Tủ áo 2.4m' : 'Tủ áo 1.6m',
        roomId: room.id,
        x: round2(room.x + pad),
        y: round2(room.y + room.h - 0.6 - pad),
        w: round2(Math.min(cabW, room.w - pad * 2)),
        h: 0.6,
        heightM: 2.4,
        rotation: 0,
      });
    }
  } else if (room.kind === 'office' || room.kind === 'worship') {
    const isWorship = room.kind === 'worship';
    const tW = round2(Math.min(isWorship ? 1.75 : 1.2, room.w - pad * 2));
    items.push({
      id: nextFpId('furn'),
      variant: isWorship ? 'altar' : 'desk',
      subtype: isWorship ? 'altar' : 'desk',
      sku: isWorship ? 'FURN-ALTAR-HERITAGE-1750' : 'FURN-BEDROOM-DESK-1200',
      label: isWorship ? 'Án gian thờ' : 'Bàn làm việc 1.2m',
      roomId: room.id,
      x: round2(cx - tW / 2),
      y: round2(room.y + pad + 0.1),
      w: tW,
      h: isWorship ? 0.81 : 0.6,
      heightM: isWorship ? 1.27 : 0.75,
      rotation: 0,
    });
  } else if (room.kind === 'wc') {
    items.push({
      id: nextFpId('furn'),
      variant: 'toilet',
      subtype: 'toilet',
      sku: 'SAN-TOILET-1PC-305',
      label: 'Bồn cầu 1 khối',
      roomId: room.id,
      x: round2(room.x + 0.12),
      y: round2(room.y + 0.14),
      w: 0.39,
      h: 0.7,
      heightM: 0.73,
      rotation: 0,
    });
    items.push({
      id: nextFpId('furn'),
      variant: 'basin',
      subtype: 'basin',
      sku: 'SAN-BASIN-CABINET-600',
      label: 'Lavabo tủ gương',
      roomId: room.id,
      x: round2(room.x + 0.12),
      y: round2(clamp(room.y + room.h - 0.62, room.y + 0.95, room.y + room.h - 0.5)),
      w: 0.6,
      h: 0.46,
      heightM: 0.82,
      rotation: 0,
    });
  }

  return items;
}

/**
 * Generates a realistic architectural floorplan matching confirmed building specs.
 * Dynamically adapts to 1..N floors, landWidth × landLength, bedrooms, and houseType.
 */
export function generateFloorplanFromRequirements(requirements = {}) {
  const W = clamp(Number(requirements.landWidth) || 5, 3.6, 18);
  const L = clamp(Number(requirements.landLength) || 15, 7, 28);
  const floorCount = clamp(Math.round(Number(requirements.floors) || 3), 1, 7);
  const targetBedrooms = clamp(Math.round(Number(requirements.bedrooms) || 3), 1, 8);

  // Shared vertical core (Staircase + Technical Shaft) synchronized across all floors
  const stairW = clamp(round2(W * 0.42), 1.85, 2.55);
  const stairH = clamp(round2(L * 0.2), 2.5, 3.3);
  const stairX = round2(W - stairW - 0.12);
  const stairY = round2(L * 0.42);

  const shaftW = 0.7;
  const shaftH = 0.55;
  const shaftX = round2(Math.max(0.12, stairX - shaftW - 0.1));
  const shaftY = round2(stairY + 0.15);

  const floors = [];
  let bedroomsRemaining = targetBedrooms;

  for (let f = 1; f <= floorCount; f += 1) {
    const rooms = [];
    const customWalls = [];
    const openings = [];
    const notes = [];
    const dimensions = [];

    const hasFrontYard = f === 1 && L >= 11;
    const hasRearYard = f === 1 && L >= 12.5;
    const rearYardH = hasRearYard ? clamp(round2(L * 0.095), 1.2, 1.9) : 0;
    const frontZoneH = hasFrontYard ? clamp(round2(L * 0.16), 2.0, 3.0) : f > 1 ? clamp(round2(L * 0.11), 1.3, 1.8) : 0;
    const mainEndY = round2(L - frontZoneH);
    const stairEndY = round2(stairY + stairH);

    if (f === 1) {
      // Ground floor: Optional Rear Yard + Rear Kitchen + WC + Middle Stair/Hall + Front Living + Optional Front Yard/Garage
      const wcW = clamp(round2(W * 0.36), 1.5, 2.2);
      const rearAvailH = round2(stairY - rearYardH);
      const wcH = clamp(round2(rearAvailH * 0.38), 1.5, 2.1);

      if (hasRearYard) {
        rooms.push({
          id: `r_f1_rearyard`,
          name: 'Sân sau',
          kind: 'rearyard',
          x: 0,
          y: 0,
          w: round2(W),
          h: rearYardH,
        });
      }

      if (W >= 6.8) {
        // Wide villa / townhouse layout
        rooms.push({
          id: `r_f1_kitchen`,
          name: 'Bếp & Ăn',
          kind: 'kitchen',
          x: 0,
          y: rearYardH,
          w: round2(W - wcW),
          h: rearAvailH,
        });
        rooms.push({
          id: `r_f1_wc`,
          name: 'WC Chung',
          kind: 'wc',
          x: round2(W - wcW),
          y: rearYardH,
          w: round2(wcW),
          h: wcH,
        });
        if (bedroomsRemaining >= 4 || floorCount === 1) {
          rooms.push({
            id: `r_f1_bed`,
            name: 'Phòng ngủ 1',
            kind: 'bedroom',
            x: round2(W - wcW),
            y: round2(rearYardH + wcH),
            w: round2(wcW),
            h: round2(rearAvailH - wcH),
          });
          bedroomsRemaining = Math.max(0, bedroomsRemaining - 1);
        } else {
          rooms.push({
            id: `r_f1_laundry`,
            name: 'Kho / Giặt phơi',
            kind: 'laundry',
            x: round2(W - wcW),
            y: round2(rearYardH + wcH),
            w: round2(wcW),
            h: round2(rearAvailH - wcH),
          });
        }
      } else {
        // Classic urban townhouse layout (4m–6.5m width)
        const kH = round2(Math.max(2.4, rearAvailH - wcH));
        const actualWcH = round2(Math.max(1.4, rearAvailH - kH));
        const wcSplitY = round2(rearYardH + kH);
        rooms.push({
          id: `r_f1_kitchen`,
          name: 'Bếp & Phòng ăn',
          kind: 'kitchen',
          x: 0,
          y: rearYardH,
          w: round2(W),
          h: kH,
        });
        rooms.push({
          id: `r_f1_wc`,
          name: 'WC Tầng 1',
          kind: 'wc',
          x: 0,
          y: wcSplitY,
          w: round2(Math.min(wcW, W * 0.44)),
          h: actualWcH,
        });
        rooms.push({
          id: `r_f1_hall_back`,
          name: 'Sảnh thang',
          kind: 'corridor',
          x: round2(Math.min(wcW, W * 0.44)),
          y: wcSplitY,
          w: round2(W - Math.min(wcW, W * 0.44)),
          h: actualWcH,
        });
      }

      // Middle corridor beside stairs
      rooms.push({
        id: `r_f1_corridor`,
        name: 'Hành lang thang',
        kind: 'corridor',
        x: 0,
        y: stairY,
        w: round2(stairX),
        h: stairH,
      });

      // Front living room
      rooms.push({
        id: `r_f1_living`,
        name: 'Phòng khách',
        kind: 'living',
        x: 0,
        y: stairEndY,
        w: round2(W),
        h: round2(mainEndY - stairEndY),
      });

      if (hasFrontYard) {
        rooms.push({
          id: `r_f1_garage`,
          name: 'Sân trước / Để xe',
          kind: 'garage',
          x: 0,
          y: mainEndY,
          w: round2(W),
          h: round2(L - mainEndY),
        });
      }
    } else if (f === floorCount && floorCount >= 3 && bedroomsRemaining <= 1) {
      // Top floor (tum / rooftop floor): Rear Laundry/WC + Middle Hall + Front Worship/Office + Rooftop Terrace
      const wcW = clamp(round2(W * 0.36), 1.5, 2.2);
      if (bedroomsRemaining === 1) {
        rooms.push({
          id: `r_f${f}_bed_rear`,
          name: `Phòng ngủ ${targetBedrooms}`,
          kind: 'bedroom',
          x: 0,
          y: 0,
          w: round2(W),
          h: round2(stairY),
        });
        bedroomsRemaining = 0;
      } else {
        rooms.push({
          id: `r_f${f}_laundry`,
          name: 'Giặt phơi & Sân sau',
          kind: 'laundry',
          x: 0,
          y: 0,
          w: round2(W - wcW),
          h: round2(stairY),
        });
        rooms.push({
          id: `r_f${f}_wc`,
          name: `WC Tầng ${f}`,
          kind: 'wc',
          x: round2(W - wcW),
          y: 0,
          w: round2(wcW),
          h: round2(stairY),
        });
      }

      rooms.push({
        id: `r_f${f}_corridor`,
        name: 'Sảnh thang',
        kind: 'corridor',
        x: 0,
        y: stairY,
        w: round2(stairX),
        h: stairH,
      });

      rooms.push({
        id: `r_f${f}_worship`,
        name: 'Phòng thờ',
        kind: 'worship',
        x: 0,
        y: stairEndY,
        w: round2(W),
        h: round2(mainEndY - stairEndY),
      });

      rooms.push({
        id: `r_f${f}_terrace`,
        name: 'Sân thượng trước',
        kind: 'balcony',
        x: 0,
        y: mainEndY,
        w: round2(W),
        h: round2(L - mainEndY),
      });
    } else {
      // Sleeping / Intermediate floor (Floor 2, 3, ...)
      const wcH = clamp(round2(stairY * 0.34), 1.5, 2.0);
      const wcW = clamp(round2(W * 0.42), 1.6, 2.4);
      const bedNumRear = targetBedrooms - bedroomsRemaining + 1;
      const rearBedName = f === 2 && bedroomsRemaining >= 2 ? 'Phòng ngủ 2' : `Phòng ngủ ${bedNumRear}`;
      const isRearOffice = bedroomsRemaining <= 1 && f >= 3;

      rooms.push({
        id: `r_f${f}_rear`,
        name: isRearOffice ? 'Phòng làm việc' : rearBedName,
        kind: isRearOffice ? 'office' : 'bedroom',
        x: 0,
        y: 0,
        w: round2(W),
        h: round2(Math.max(2.6, stairY - wcH)),
      });
      if (!isRearOffice && bedroomsRemaining > 0) bedroomsRemaining -= 1;

      rooms.push({
        id: `r_f${f}_wc`,
        name: `WC Tầng ${f}`,
        kind: 'wc',
        x: 0,
        y: round2(Math.max(2.6, stairY - wcH)),
        w: round2(wcW),
        h: round2(stairY - Math.max(2.6, stairY - wcH)),
      });

      rooms.push({
        id: `r_f${f}_hall_mid`,
        name: 'Sảnh tầng',
        kind: 'corridor',
        x: round2(wcW),
        y: round2(Math.max(2.6, stairY - wcH)),
        w: round2(W - wcW),
        h: round2(stairY - Math.max(2.6, stairY - wcH)),
      });

      rooms.push({
        id: `r_f${f}_corridor`,
        name: 'Hành lang thang',
        kind: 'corridor',
        x: 0,
        y: stairY,
        w: round2(stairX),
        h: stairH,
      });

      const isMaster = f === 2;
      const frontBedName = isMaster
        ? 'Phòng ngủ Master'
        : bedroomsRemaining > 0
        ? `Phòng ngủ ${targetBedrooms - bedroomsRemaining + 1}`
        : 'Phòng làm việc';
      const frontKind = isMaster ? 'master' : bedroomsRemaining > 0 ? 'bedroom' : 'office';
      if (bedroomsRemaining > 0) bedroomsRemaining -= 1;

      rooms.push({
        id: `r_f${f}_front`,
        name: frontBedName,
        kind: frontKind,
        x: 0,
        y: stairEndY,
        w: round2(W),
        h: round2(mainEndY - stairEndY),
      });

      if (frontZoneH > 0) {
        rooms.push({
          id: `r_f${f}_balcony`,
          name: 'Ban công trước',
          kind: 'balcony',
          x: 0,
          y: mainEndY,
          w: round2(W),
          h: round2(L - mainEndY),
        });
      }
    }

    const walls = buildWallsForFloor(f, W, L, rooms, customWalls);

    // Place realistic openings snapped to actual walls
    const frontWall = walls.find((w) => w.side === 'front');
    const rearWall = walls.find((w) => w.side === 'rear');

    // Main front door or balcony glass door
    if (f === 1) {
      // Find partition between living and front yard (or front exterior wall if no yard)
      const living = rooms.find((r) => r.kind === 'living');
      const livingFrontWall =
        walls.find(
          (w) =>
            !w.isExterior &&
            Math.abs(w.y1 - w.y2) < 0.05 &&
            living &&
            Math.abs(w.y1 - (living.y + living.h)) < 0.08
        ) || frontWall;

      if (livingFrontWall) {
        openings.push({
          id: `op_f1_main_door`,
          kind: 'door',
          variant: 'glass',
          label: 'Cửa chính',
          wallId: livingFrontWall.id,
          offsetT: 0.5,
          width: clamp(round2(W * 0.44), 1.6, 2.8),
          height: 2.4,
          sillHeight: 0,
          swingSide: -1,
          swingDir: 'in',
          hinge: 'left',
          isMainDoor: true,
        });
      }
      if (hasFrontYard && frontWall) {
        openings.push({
          id: `op_f1_gate`,
          kind: 'door',
          variant: 'double',
          label: 'Cổng chính',
          wallId: frontWall.id,
          offsetT: 0.5,
          width: clamp(round2(W * 0.52), 2.0, 3.2),
          height: 2.3,
          sillHeight: 0,
          swingSide: -1,
          swingDir: 'in',
          hinge: 'left',
        });
      }
    } else {
      const frontRoom = rooms.find((r) => r.id === `r_f${f}_front` || r.kind === 'worship');
      const balconyWall =
        walls.find(
          (w) =>
            !w.isExterior &&
            Math.abs(w.y1 - w.y2) < 0.05 &&
            frontRoom &&
            Math.abs(w.y1 - (frontRoom.y + frontRoom.h)) < 0.08
        ) || frontWall;

      if (balconyWall) {
        openings.push({
          id: `op_f${f}_balcony_door`,
          kind: 'door',
          variant: 'sliding',
          label: 'Cửa ban công',
          wallId: balconyWall.id,
          offsetT: 0.38,
          width: clamp(round2(W * 0.36), 1.4, 2.2),
          height: 2.3,
          sillHeight: 0,
          swingSide: -1,
          swingDir: 'in',
          hinge: 'left',
        });
        if (W >= 4.4) {
          openings.push({
            id: `op_f${f}_front_win`,
            kind: 'window',
            variant: 'panoramic',
            label: 'Cửa sổ mặt tiền',
            wallId: balconyWall.id,
            offsetT: 0.78,
            width: clamp(round2(W * 0.24), 1.0, 1.8),
            height: 1.6,
            sillHeight: 0.65,
            swingSide: 1,
            swingDir: 'out',
            hinge: 'left',
          });
        }
      }
    }

    // Rear ventilation window
    if (rearWall) {
      openings.push({
        id: `op_f${f}_rear_win`,
        kind: 'window',
        variant: 'sliding',
        label: 'Cửa sổ sau',
        wallId: rearWall.id,
        offsetT: 0.48,
        width: clamp(round2(W * 0.34), 1.1, 2.0),
        height: 1.4,
        sillHeight: 0.9,
        swingSide: -1,
        swingDir: 'out',
        hinge: 'left',
      });
    }

    // Interior room doors on horizontal interior walls
    const intWalls = walls.filter((w) => !w.isExterior);
    intWalls.forEach((iw, idx) => {
      const len = Math.hypot(iw.x2 - iw.x1, iw.y2 - iw.y1);
      if (len < 1.2) return;
      const alreadyHas = openings.some((o) => o.wallId === iw.id);
      if (alreadyHas) return;
      // Add door to bedroom / kitchen / WC internal partitions
      if (idx < 4) {
        openings.push({
          id: `op_f${f}_int_${idx + 1}`,
          kind: 'door',
          variant: 'single',
          label: 'Cửa thông phòng',
          wallId: iw.id,
          offsetT: len > 2.4 ? 0.28 : 0.5,
          width: len < 1.6 ? 0.75 : 0.9,
          height: 2.15,
          sillHeight: 0,
          swingSide: 1,
          swingDir: 'in',
          hinge: 'left',
        });
      }
    });

    // Synchronized Staircase + Technical Shaft
    const stairs = [
      {
        id: `stair_f${f}`,
        variant: 'u-shape',
        label: 'Cầu thang bộ',
        x: stairX,
        y: stairY,
        w: stairW,
        h: stairH,
        rotation: 0,
        locked: true,
        syncFloors: true,
      },
    ];

    const shafts = [
      {
        id: `shaft_f${f}`,
        label: 'Hộp KT',
        x: shaftX,
        y: shaftY,
        w: shaftW,
        h: shaftH,
        locked: true,
        syncFloors: true,
      },
    ];

    // Synchronized Skylight (Giếng trời) beside staircase core across all floors
    const skylightW = clamp(round2(W * 0.24), 0.95, 1.45);
    const skylightH = clamp(round2(stairH * 0.46), 1.05, 1.55);
    const skylights = [
      {
        id: `sky_f${f}`,
        label: 'Giếng trời',
        x: round2(clamp(stairX - skylightW - 0.16, 0.18, Math.max(0.18, W - skylightW - 0.18))),
        y: round2(clamp(stairY + stairH - skylightH - 0.15, 0.2, Math.max(0.2, L - skylightH - 0.2))),
        w: skylightW,
        h: skylightH,
        syncFloors: true,
      },
    ];

    // Subtle CAD greenery (trees / planters) in Sân trước, Sân sau, Ban công, Giếng trời
    const plants = [];
    if (hasFrontYard) {
      plants.push(
        { id: `pl_f${f}_fl`, x: round2(0.45), y: round2(L - 0.55), r: 0.36 },
        { id: `pl_f${f}_fr`, x: round2(W - 0.45), y: round2(L - 0.55), r: 0.38 }
      );
    }
    if (hasRearYard) {
      plants.push(
        { id: `pl_f${f}_rl`, x: round2(0.48), y: round2(Math.min(0.55, rearYardH * 0.48)), r: 0.32 },
        { id: `pl_f${f}_rr`, x: round2(W - 0.48), y: round2(Math.min(0.55, rearYardH * 0.48)), r: 0.34 }
      );
    }
    if (f > 1 && frontZoneH > 0) {
      plants.push(
        { id: `pl_f${f}_bl`, x: round2(0.38), y: round2(L - 0.38), r: 0.26 },
        { id: `pl_f${f}_br`, x: round2(W - 0.38), y: round2(L - 0.38), r: 0.26 }
      );
    }
    if (f === 1 && skylights[0]) {
      plants.push({
        id: `pl_f${f}_sky`,
        x: round2(skylights[0].x + skylights[0].w * 0.5),
        y: round2(skylights[0].y + skylights[0].h * 0.5),
        r: 0.28,
      });
    }

    // Furniture for each room
    const furniture = [];
    rooms.forEach((r) => {
      furniture.push(...generateFurnitureForRoom(r, f));
    });

    notes.push({
      id: `note_f${f}_entry`,
      x: round2(W * 0.5),
      y: round2(L + 0.65),
      text: f === 1 ? '▲ LỐI VÀO CHÍNH (MẶT TIỀN)' : `MẶT TIỀN TẦNG ${f}`,
    });

    floors.push({
      floorNumber: f,
      name: f === 1 ? 'Tầng 1 (Trệt)' : f === floorCount && floorCount >= 3 ? `Tầng ${f} (Tum / Sân thượng)` : `Tầng ${f}`,
      heightM: f === 1 ? 3.5 : 3.2,
      rooms,
      walls,
      openings,
      stairs,
      shafts,
      skylights,
      plants,
      furniture,
      dimensions,
      notes,
    });
  }

  return {
    version: 3,
    buildingWidth: W,
    buildingLength: L,
    activeFloor: 1,
    viewMode: '2d', // Default to crisp architectural 2D CAD sheet; toggle seamlessly to 3D Isometric
    displayScope: 'floor', // 'floor' | 'overview'
    overviewMode: 'sheet', // 'sheet' (All-Floors 2D CAD) | 'stacked' | 'exploded'
    designedFloors: [], // sequential completion: [1], [1, 2], ..., [1..N]
    allFloorsCompleted: false,
    showUnderlay: false,
    layers: createDefaultLayersState(),
    floors,
    selectedItem: null, // { type: 'room'|'wall'|'opening'|'stair'|'furniture'|'note'|'dimension'|'shaft'|'skylight', id }
    activeTool: 'select',
    activeLibraryVariant: null,
    lastUpdatedAt: Date.now(),
  };
}

/**
 * Ensures any legacy state.floorplan object is upgraded cleanly to version 3 (with skylights, rear yard, greenery & 2D CAD defaults).
 */
export function ensureFloorplanModel(existingFp, requirements) {
  if (
    existingFp &&
    existingFp.source === 'cadfabric' &&
    Array.isArray(existingFp.floors) &&
    existingFp.floors.length > 0
  ) {
    return existingFp;
  }

  const reqW = clamp(Number(requirements?.landWidth) || 5, 3.6, 18);
  const reqL = clamp(Number(requirements?.landLength) || 15, 7, 28);
  const reqFloors = clamp(Math.round(Number(requirements?.floors) || 3), 1, 7);

  if (
    existingFp &&
    existingFp.version === 3 &&
    Array.isArray(existingFp.floors) &&
    existingFp.floors.length === reqFloors &&
    Math.abs((existingFp.buildingWidth || 0) - reqW) < 0.05 &&
    Math.abs((existingFp.buildingLength || 0) - reqL) < 0.05
  ) {
    return existingFp;
  }

  const generated = generateFloorplanFromRequirements(requirements);
  if (existingFp && existingFp.version >= 2) {
    generated.viewMode = existingFp.viewMode === '3d' ? '3d' : '2d';
    generated.displayScope = existingFp.displayScope || 'floor';
    generated.overviewMode = existingFp.overviewMode || 'sheet';
    generated.showUnderlay = Boolean(existingFp.showUnderlay);
    generated.layers = existingFp.layers || createDefaultLayersState();
    generated.activeFloor = clamp(existingFp.activeFloor || 1, 1, generated.floors.length);
    if (Array.isArray(existingFp.designedFloors)) {
      generated.designedFloors = existingFp.designedFloors.filter((n) => n >= 1 && n <= generated.floors.length);
      generated.allFloorsCompleted = generated.designedFloors.length >= generated.floors.length;
    }
  }
  return generated;
}

/**
 * Adds a new floor dynamically after user confirms in chat.
 * Preserves all existing floors and copies vertical stair/shaft alignment.
 */
export function appendFloorToFloorplan(fp) {
  const next = cloneFloorplan(fp);
  const newNum = next.floors.length + 1;
  const W = next.buildingWidth;
  const L = next.buildingLength;
  const refFloor = next.floors[next.floors.length - 1];
  const refStair = refFloor?.stairs?.[0] || {
    variant: 'u-shape',
    label: 'Cầu thang bộ',
    x: round2(W * 0.56),
    y: round2(L * 0.42),
    w: clamp(round2(W * 0.42), 1.85, 2.55),
    h: clamp(round2(L * 0.2), 2.5, 3.3),
    rotation: 0,
    locked: true,
    syncFloors: true,
  };
  const refShaft = refFloor?.shafts?.[0] || {
    label: 'Hộp KT',
    x: round2(Math.max(0.12, refStair.x - 0.8)),
    y: round2(refStair.y + 0.15),
    w: 0.7,
    h: 0.55,
    locked: true,
    syncFloors: true,
  };

  const frontH = clamp(round2(L * 0.12), 1.4, 2.0);
  const mainEndY = round2(L - frontH);
  const stairEndY = round2(refStair.y + refStair.h);
  const wcW = clamp(round2(W * 0.38), 1.5, 2.2);

  const rooms = [
    { id: `r_f${newNum}_rear`, name: `Phòng đa năng T${newNum}`, kind: 'office', x: 0, y: 0, w: round2(W - wcW), h: round2(refStair.y) },
    { id: `r_f${newNum}_wc`, name: `WC Tầng ${newNum}`, kind: 'wc', x: round2(W - wcW), y: 0, w: round2(wcW), h: round2(refStair.y) },
    { id: `r_f${newNum}_corridor`, name: 'Sảnh thang', kind: 'corridor', x: 0, y: refStair.y, w: round2(refStair.x), h: refStair.h },
    { id: `r_f${newNum}_front`, name: `Phòng ngủ T${newNum}`, kind: 'bedroom', x: 0, y: stairEndY, w: round2(W), h: round2(mainEndY - stairEndY) },
    { id: `r_f${newNum}_balcony`, name: 'Sân thượng', kind: 'balcony', x: 0, y: mainEndY, w: round2(W), h: round2(L - mainEndY) },
  ];

  const walls = buildWallsForFloor(newNum, W, L, rooms);
  const rearWall = walls.find((w) => w.side === 'rear');
  const frontPartition = walls.find((w) => !w.isExterior && Math.abs(w.y1 - mainEndY) < 0.08 && Math.abs(w.y2 - mainEndY) < 0.08);

  const openings = [];
  if (frontPartition) {
    openings.push({
      id: `op_f${newNum}_balc`,
      kind: 'door',
      variant: 'sliding',
      label: 'Cửa sân thượng',
      wallId: frontPartition.id,
      offsetT: 0.45,
      width: clamp(round2(W * 0.38), 1.4, 2.2),
      height: 2.3,
      sillHeight: 0,
      swingSide: -1,
      swingDir: 'in',
      hinge: 'left',
    });
  }
  if (rearWall) {
    openings.push({
      id: `op_f${newNum}_rwin`,
      kind: 'window',
      variant: 'sliding',
      label: 'Cửa sổ sau',
      wallId: rearWall.id,
      offsetT: 0.45,
      width: clamp(round2(W * 0.32), 1.1, 1.8),
      height: 1.4,
      sillHeight: 0.9,
      swingSide: -1,
      swingDir: 'out',
      hinge: 'left',
    });
  }

  const furniture = [];
  rooms.forEach((r) => furniture.push(...generateFurnitureForRoom(r, newNum)));

  const refSkylight = refFloor?.skylights?.[0];
  const skylights = refSkylight ? [{ ...refSkylight, id: `sky_f${newNum}` }] : [];
  const plants = [
    { id: `pl_f${newNum}_bl`, x: round2(0.38), y: round2(L - 0.38), r: 0.26 },
    { id: `pl_f${newNum}_br`, x: round2(W - 0.38), y: round2(L - 0.38), r: 0.26 },
  ];

  next.floors.push({
    floorNumber: newNum,
    name: `Tầng ${newNum}`,
    heightM: 3.2,
    rooms,
    walls,
    openings,
    stairs: [{ ...refStair, id: `stair_f${newNum}` }],
    shafts: [{ ...refShaft, id: `shaft_f${newNum}` }],
    skylights,
    plants,
    furniture,
    dimensions: [],
    notes: [{ id: `note_f${newNum}_entry`, x: round2(W * 0.5), y: round2(L + 0.65), text: `MẶT TIỀN TẦNG ${newNum}` }],
  });

  next.activeFloor = newNum;
  next.lastUpdatedAt = Date.now();
  return next;
}

/**
 * Geometry helper: projection of point (px, py) onto wall segment.
 */
export function projectPointToWall(wall, px, py) {
  const dx = wall.x2 - wall.x1;
  const dy = wall.y2 - wall.y1;
  const lenSq = dx * dx + dy * dy;
  if (lenSq < 1e-6) return { t: 0.5, x: wall.x1, y: wall.y1, dist: Math.hypot(px - wall.x1, py - wall.y1), len: 0 };
  const rawT = ((px - wall.x1) * dx + (py - wall.y1) * dy) / lenSq;
  const t = clamp(rawT, 0, 1);
  const x = wall.x1 + dx * t;
  const y = wall.y1 + dy * t;
  return { t, x, y, dist: Math.hypot(px - x, py - y), len: Math.sqrt(lenSq) };
}

/**
 * Computes world coordinates & angle of an opening on its attached wall.
 */
export function getOpeningGeometry(opening, walls) {
  const wall = walls.find((w) => w.id === opening.wallId);
  if (!wall) return null;
  const dx = wall.x2 - wall.x1;
  const dy = wall.y2 - wall.y1;
  const len = Math.hypot(dx, dy);
  if (len < 0.2) return null;
  const ux = dx / len;
  const uy = dy / len;
  const nx = -uy;
  const ny = ux;
  const halfW = Math.min(opening.width / 2, len * 0.45);
  const minT = Math.min(0.45, (halfW + 0.08) / len);
  const t = clamp(opening.offsetT, minT, 1 - minT);
  const cx = wall.x1 + dx * t;
  const cy = wall.y1 + dy * t;
  return {
    wall,
    len,
    t,
    cx,
    cy,
    x1: cx - ux * halfW,
    y1: cy - uy * halfW,
    x2: cx + ux * halfW,
    y2: cy + uy * halfW,
    ux,
    uy,
    nx,
    ny,
    angleRad: Math.atan2(dy, dx),
    angleDeg: (Math.atan2(dy, dx) * 180) / Math.PI,
    thickness: wall.thickness,
  };
}

/**
 * Snap-to-Wall algorithm for Doors & Windows.
 * Finds nearest valid wall segment (long enough for opening width), clamps offset safely away from corners,
 * and ensures zero overlap with existing openings on that wall.
 */
export function snapOpeningToNearestWall(floor, px, py, width, ignoreOpeningId = null, maxSnapDist = 2.5) {
  let best = null;
  for (const wall of floor.walls) {
    const len = Math.hypot(wall.x2 - wall.x1, wall.y2 - wall.y1);
    if (len < width + 0.2) continue;
    const proj = projectPointToWall(wall, px, py);
    if (proj.dist > maxSnapDist) continue;
    const minT = (width / 2 + 0.1) / len;
    const clampedT = clamp(proj.t, minT, 1 - minT);

    // Check overlap with other openings on the same wall
    const overlap = floor.openings.some((o) => {
      if (o.id === ignoreOpeningId || o.wallId !== wall.id) return false;
      const distAlong = Math.abs(o.offsetT - clampedT) * len;
      return distAlong < (o.width + width) / 2 + 0.08;
    });
    if (overlap) continue;

    if (!best || proj.dist < best.dist) {
      best = {
        wallId: wall.id,
        offsetT: round2(clampedT),
        dist: proj.dist,
        x: wall.x1 + (wall.x2 - wall.x1) * clampedT,
        y: wall.y1 + (wall.y2 - wall.y1) * clampedT,
      };
    }
  }
  return best;
}

function rectsOverlap(a, b, tol = 0.05) {
  return (
    a.x + tol < b.x + b.w &&
    a.x + a.w - tol > b.x &&
    a.y + tol < b.y + b.h &&
    a.y + a.h - tol > b.y
  );
}

/**
 * Validates a room move / resize against architectural constraints:
 *  - Inside building envelope
 *  - Minimum room size & area
 *  - No overlap with locked stairs / technical shafts
 *  - If overlapping another room -> returns a swap proposal when dragged onto it, or blocks invalid overlap
 */
export function validateRoomCandidate(fp, floor, candidateRoom, mode = 'move') {
  const W = fp.buildingWidth;
  const L = fp.buildingLength;
  const kindMeta = getRoomKindMeta(candidateRoom.kind);

  if (
    candidateRoom.x < -0.02 ||
    candidateRoom.y < -0.02 ||
    candidateRoom.x + candidateRoom.w > W + 0.02 ||
    candidateRoom.y + candidateRoom.h > L + 0.02
  ) {
    return { ok: false, reason: 'Phòng vượt ra ngoài ranh giới xây dựng.' };
  }

  const area = round2(candidateRoom.w * candidateRoom.h);
  if (candidateRoom.w < Math.min(1.1, kindMeta.minW * 0.7) || candidateRoom.h < Math.min(1.1, kindMeta.minH * 0.7)) {
    return { ok: false, reason: `Kích thước ${candidateRoom.name} nhỏ hơn mức tối thiểu cho phép.` };
  }
  if (area < Math.max(1.6, kindMeta.minArea * 0.6)) {
    return { ok: false, reason: `Diện tích ${candidateRoom.name} (${area} m²) quá nhỏ để bố trí công năng.` };
  }

  // Protect locked stairs & technical shafts
  const stairsLocked = fp.layers?.stairs?.locked !== false;
  if (stairsLocked && candidateRoom.kind !== 'corridor') {
    for (const st of floor.stairs) {
      if (st.locked && rectsOverlap(candidateRoom, st, 0.08)) {
        return { ok: false, reason: 'Không thể đè lên khu vực cầu thang đã khóa liên tầng.' };
      }
    }
  }

  const shaftsLocked = fp.layers?.shafts?.locked !== false;
  if (shaftsLocked && candidateRoom.kind !== 'corridor') {
    for (const sh of floor.shafts) {
      if (sh.locked && rectsOverlap(candidateRoom, sh, 0.06)) {
        return { ok: false, reason: 'Không thể che khuất hộp trục kỹ thuật liên tầng.' };
      }
    }
  }

  // Check overlap with other rooms
  const overlappingRooms = floor.rooms.filter(
    (other) => other.id !== candidateRoom.id && rectsOverlap(candidateRoom, other, 0.08)
  );

  if (overlappingRooms.length > 0) {
    if (mode === 'move') {
      // Find room with largest overlap area to propose an intuitive Sims-style swap
      let bestTarget = overlappingRooms[0];
      let bestArea = 0;
      overlappingRooms.forEach((other) => {
        const ox = Math.max(0, Math.min(candidateRoom.x + candidateRoom.w, other.x + other.w) - Math.max(candidateRoom.x, other.x));
        const oy = Math.max(0, Math.min(candidateRoom.y + candidateRoom.h, other.y + other.h) - Math.max(candidateRoom.y, other.y));
        if (ox * oy > bestArea) {
          bestArea = ox * oy;
          bestTarget = other;
        }
      });

      if (bestTarget && bestTarget.kind !== 'corridor' && bestTarget.kind !== 'balcony' && bestTarget.kind !== 'garage') {
        return {
          ok: false,
          canProposeSwap: true,
          swapTarget: bestTarget,
          reason: `Đề xuất hoán đổi vị trí "${candidateRoom.name}" và "${bestTarget.name}"?`,
        };
      }
    }
    return {
      ok: false,
      reason: `Vị trí bị chồng lấn với "${overlappingRooms[0].name}".`,
    };
  }

  return { ok: true };
}

/**
 * Refits walls & keeps openings valid after a floor's rooms change.
 */
export function syncFloorWallsAndOpenings(fp, floor) {
  const customWalls = floor.walls.filter((w) => w.isCustom);
  const prevWallsById = new Map(floor.walls.map((w) => [w.id, w]));
  const nextWalls = buildWallsForFloor(floor.floorNumber, fp.buildingWidth, fp.buildingLength, floor.rooms, customWalls);

  // Re-attach existing openings to closest matching wall
  const validOpenings = [];
  floor.openings.forEach((op) => {
    const stillExact = nextWalls.find((w) => w.id === op.wallId);
    if (stillExact) {
      validOpenings.push(op);
      return;
    }
    const oldWall = prevWallsById.get(op.wallId);
    if (!oldWall) return;
    const oldX = oldWall.x1 + (oldWall.x2 - oldWall.x1) * op.offsetT;
    const oldY = oldWall.y1 + (oldWall.y2 - oldWall.y1) * op.offsetT;
    const tempFloor = { walls: nextWalls, openings: validOpenings };
    const snap = snapOpeningToNearestWall(tempFloor, oldX, oldY, op.width, op.id, 1.8);
    if (snap) {
      validOpenings.push({ ...op, wallId: snap.wallId, offsetT: snap.offsetT });
    }
  });

  floor.walls = nextWalls;
  floor.openings = validOpenings;
  rebuildPlanarGraphForFloor(floor);
}

/**
 * Compute Half-Edge Planar Graph & closed-cycle room polygons for a floor
 * without breaking backwards-compatible `x, y, w, h` room rectangles.
 */
export function rebuildPlanarGraphForFloor(floor, { reconcileRooms = false } = {}) {
  if (!floor || !Array.isArray(floor.walls)) return null;
  const graph = buildPlanarGraphFromWalls(floor.walls);
  floor.planarGraph = {
    nodes: graph.nodes,
    edges: graph.edges,
    wallFootprints: graph.wallFootprints,
    stats: graph.stats,
  };
  if (reconcileRooms && graph.faces.length > 0) {
    floor.rooms = reconcileRoomsFromPlanarFaces(graph.faces, floor.rooms || [], floor.floorNumber || 1);
  }
  return floor.planarGraph;
}

/**
 * Add a custom wall segment (e.g., diagonal/splitting wall) and immediately run
 * Half-Edge Cycle Detection to split/create closed Room polygons.
 */
export function addWallAndDetectRooms(fp, floorNumber, wallSeg) {
  const next = cloneFloorplan(fp);
  const floor = next.floors.find((f) => f.floorNumber === floorNumber);
  if (!floor || !wallSeg) return null;
  const wall = {
    id: wallSeg.id || nextFpId('wall'),
    x1: round2(Number(wallSeg.x1) || 0),
    y1: round2(Number(wallSeg.y1) || 0),
    x2: round2(Number(wallSeg.x2) || 0),
    y2: round2(Number(wallSeg.y2) || 0),
    thickness: Number(wallSeg.thickness) || 0.11,
    height: Number(wallSeg.height) || (floorNumber === 1 ? 3.5 : 3.2),
    isExterior: Boolean(wallSeg.isExterior),
    isCustom: true,
  };
  floor.walls.push(wall);
  rebuildPlanarGraphForFloor(floor, { reconcileRooms: true });
  next.lastUpdatedAt = Date.now();
  return next;
}

/**
 * Swaps two rooms' functions, names, and refits furniture inside the swapped footprints.
 */
export function swapTwoRooms(fp, floorNumber, roomAId, roomBId) {
  const next = cloneFloorplan(fp);
  const floor = next.floors.find((f) => f.floorNumber === floorNumber);
  if (!floor) return null;
  const a = floor.rooms.find((r) => r.id === roomAId);
  const b = floor.rooms.find((r) => r.id === roomBId);
  if (!a || !b) return null;

  const tmpName = a.name;
  const tmpKind = a.kind;
  a.name = b.name;
  a.kind = b.kind;
  b.name = tmpName;
  b.kind = tmpKind;

  // Regenerate furniture neatly inside both swapped rooms
  floor.furniture = floor.furniture.filter((item) => item.roomId !== a.id && item.roomId !== b.id);
  floor.furniture.push(...generateFurnitureForRoom(a, floorNumber));
  floor.furniture.push(...generateFurnitureForRoom(b, floorNumber));
  syncFloorWallsAndOpenings(next, floor);
  next.lastUpdatedAt = Date.now();
  return next;
}

/**
 * Resizes a room and smoothly adjusts touching adjacent room when sharing an interior edge,
 * keeping everything inside building bounds with zero overlap.
 */
export function applyRoomResizeOrMove(fp, floorNumber, roomId, nextRect, mode = 'resize') {
  const next = cloneFloorplan(fp);
  const floor = next.floors.find((f) => f.floorNumber === floorNumber);
  if (!floor) return { ok: false, reason: 'Không tìm thấy tầng.' };
  const room = floor.rooms.find((r) => r.id === roomId);
  if (!room) return { ok: false, reason: 'Không tìm thấy phòng.' };

  const W = next.buildingWidth;
  const L = next.buildingLength;
  const snapped = {
    ...room,
    x: roundM(clamp(nextRect.x, 0, W - 0.8), 0.1),
    y: roundM(clamp(nextRect.y, 0, L - 0.8), 0.1),
    w: roundM(clamp(nextRect.w, 1.0, W), 0.1),
    h: roundM(clamp(nextRect.h, 1.0, L), 0.1),
  };

  // Clamp right/bottom edge inside building envelope
  if (snapped.x + snapped.w > W) snapped.w = round2(W - snapped.x);
  if (snapped.y + snapped.h > L) snapped.h = round2(L - snapped.y);

  // If resizing pushes cleanly into a single adjacent neighbor along a shared edge, try shrinking neighbor!
  if (mode === 'resize') {
    const overlapping = floor.rooms.filter((o) => o.id !== room.id && rectsOverlap(snapped, o, 0.06));
    if (overlapping.length === 1) {
      const nb = overlapping[0];
      const deltaYTop = room.y - snapped.y;
      const deltaYBot = snapped.y + snapped.h - (room.y + room.h);
      const deltaXLeft = room.x - snapped.x;
      const deltaXRight = snapped.x + snapped.w - (room.x + room.w);

      if (Math.abs(deltaYBot) > 0.04 && Math.abs(nb.y - (room.y + room.h)) < 0.15) {
        const nextNbH = round2(nb.h - deltaYBot);
        if (nextNbH >= 1.2) {
          nb.y = round2(snapped.y + snapped.h);
          nb.h = nextNbH;
        }
      } else if (Math.abs(deltaYTop) > 0.04 && Math.abs(nb.y + nb.h - room.y) < 0.15) {
        const nextNbH = round2(nb.h - deltaYTop);
        if (nextNbH >= 1.2) {
          nb.h = nextNbH;
        }
      } else if (Math.abs(deltaXRight) > 0.04 && Math.abs(nb.x - (room.x + room.w)) < 0.15) {
        const nextNbW = round2(nb.w - deltaXRight);
        if (nextNbW >= 1.2) {
          nb.x = round2(snapped.x + snapped.w);
          nb.w = nextNbW;
        }
      } else if (Math.abs(deltaXLeft) > 0.04 && Math.abs(nb.x + nb.w - room.x) < 0.15) {
        const nextNbW = round2(nb.w - deltaXLeft);
        if (nextNbW >= 1.2) {
          nb.w = nextNbW;
        }
      }
    }
  }

  const check = validateRoomCandidate(next, floor, snapped, mode);
  if (!check.ok) {
    return check;
  }

  const dx = snapped.x - room.x;
  const dy = snapped.y - room.y;
  room.x = snapped.x;
  room.y = snapped.y;
  room.w = snapped.w;
  room.h = snapped.h;

  // Keep room's furniture neatly clamped inside the updated room bounds
  floor.furniture.forEach((fItem) => {
    if (fItem.roomId !== room.id) return;
    fItem.x = round2(clamp(fItem.x + dx, room.x + 0.12, Math.max(room.x + 0.12, room.x + room.w - fItem.w - 0.12)));
    fItem.y = round2(clamp(fItem.y + dy, room.y + 0.12, Math.max(room.y + 0.12, room.y + room.h - fItem.h - 0.12)));
  });

  syncFloorWallsAndOpenings(next, floor);
  next.lastUpdatedAt = Date.now();
  return { ok: true, floorplan: next };
}

/**
 * Computes distance from a furniture item to its containing room's 4 walls (for alignment guides).
 */
export function computeFurnitureWallDistances(floor, item, fp) {
  const cx = item.x + item.w / 2;
  const cy = item.y + item.h / 2;
  const hostRoom =
    floor.rooms.find(
      (r) => cx >= r.x && cx <= r.x + r.w && cy >= r.y && cy <= r.y + r.h
    ) || { x: 0, y: 0, w: fp.buildingWidth, h: fp.buildingLength };

  return {
    hostRoom,
    left: round2(Math.max(0, item.x - hostRoom.x)),
    right: round2(Math.max(0, hostRoom.x + hostRoom.w - (item.x + item.w))),
    top: round2(Math.max(0, item.y - hostRoom.y)),
    bottom: round2(Math.max(0, hostRoom.y + hostRoom.h - (item.y + item.h))),
  };
}

/**
 * Live auto-computed architectural metrics for Stage 04 metrics strip & Stage 05 handoff.
 */
export function computeFloorplanMetrics(fp) {
  if (!fp || !Array.isArray(fp.floors)) {
    return {
      activeFloorArea: 0,
      totalGFA: 0,
      wallLengthM: 0,
      doorCount: 0,
      windowCount: 0,
      roomCount: 0,
      floorCount: 0,
      roomsSummary: [],
    };
  }

  let totalGFA = 0;
  let totalWallLength = 0;
  let totalDoors = 0;
  let totalWindows = 0;

  fp.floors.forEach((f) => {
    totalGFA += fp.buildingWidth * fp.buildingLength;
    f.walls.forEach((w) => {
      totalWallLength += Math.hypot(w.x2 - w.x1, w.y2 - w.y1);
    });
    f.openings.forEach((o) => {
      if (o.kind === 'door') totalDoors += 1;
      else if (o.kind === 'window') totalWindows += 1;
    });
  });

  const active = fp.floors.find((f) => f.floorNumber === fp.activeFloor) || fp.floors[0];
  const activeWallLen = active
    ? active.walls.reduce((sum, w) => sum + Math.hypot(w.x2 - w.x1, w.y2 - w.y1), 0)
    : 0;
  const activeDoors = active ? active.openings.filter((o) => o.kind === 'door').length : 0;
  const activeWindows = active ? active.openings.filter((o) => o.kind === 'window').length : 0;

  return {
    activeFloorNumber: active?.floorNumber || 1,
    activeFloorArea: round2(fp.buildingWidth * fp.buildingLength),
    totalGFA: round2(totalGFA),
    wallLengthM: round2(activeWallLen),
    totalWallLengthM: round2(totalWallLength),
    doorCount: activeDoors,
    windowCount: activeWindows,
    totalDoors,
    totalWindows,
    roomCount: active ? active.rooms.length : 0,
    floorCount: fp.floors.length,
    roomsSummary: active
      ? active.rooms.map((r) => ({
          id: r.id,
          name: r.name,
          kind: r.kind,
          w: round2(r.w),
          h: round2(r.h),
          area: round2(r.w * r.h),
        }))
      : [],
  };
}

/**
 * Parses Vietnamese natural-language floorplan modification commands in Stage 04 chat.
 * Returns a targeted patch + AI Agent cursor choreography targets without calling external AI.
 */
export function parseFloorplanChatCommand(rawText, fp) {
  const text = String(rawText || '').trim();
  const lower = text.toLowerCase();
  if (!text || !fp || !Array.isArray(fp.floors)) return null;

  // Detect explicit floor mention (e.g. "tầng 2")
  const floorMatch = lower.match(/tầng\s*(\d+)/);
  const targetFloorNum = floorMatch
    ? clamp(Number(floorMatch[1]), 1, fp.floors.length)
    : fp.activeFloor || 1;
  const floor = fp.floors.find((f) => f.floorNumber === targetFloorNum) || fp.floors[0];

  const findRoomByKeywords = (fl, phrase) => {
    const p = phrase.toLowerCase();
    const matchers = [
      { keys: ['phòng khách', 'khách'], kinds: ['living'] },
      { keys: ['bếp', 'phòng ăn', 'ăn'], kinds: ['kitchen'] },
      { keys: ['master', 'ngủ chính'], kinds: ['master'] },
      { keys: ['phòng ngủ', 'ngủ'], kinds: ['bedroom', 'master'] },
      { keys: ['làm việc', 'văn phòng', 'học'], kinds: ['office'] },
      { keys: ['phòng thờ', 'thờ'], kinds: ['worship'] },
      { keys: ['wc', 'vệ sinh', 'tắm', 'toilet'], kinds: ['wc'] },
      { keys: ['ban công', 'sân thượng'], kinds: ['balcony'] },
      { keys: ['gara', 'sân trước', 'để xe'], kinds: ['garage'] },
    ];
    for (const m of matchers) {
      if (m.keys.some((k) => p.includes(k))) {
        const hit = fl.rooms.find((r) => m.kinds.includes(r.kind) || m.keys.some((k) => r.name.toLowerCase().includes(k)));
        if (hit) return hit;
      }
    }
    return null;
  };

  // 1) Re-layout a floor into N bedrooms: "Bố trí lại tầng 2 thành 3 phòng ngủ"
  const relayoutBedMatch = lower.match(/(?:bố trí|sắp xếp|chia|thiết kế lại).*?(\d+)\s*phòng ngủ/);
  if (relayoutBedMatch) {
    const count = clamp(Number(relayoutBedMatch[1]), 2, 4);
    const flNum = floorMatch ? clamp(Number(floorMatch[1]), 1, fp.floors.length) : Math.min(2, fp.floors.length);
    return {
      matched: true,
      toolId: 'room',
      targetFloorNumber: flNum,
      summary: `Đã bố trí lại mặt bằng tầng ${flNum} thành ${count} phòng ngủ hợp lý.`,
      cursorTargets: [
        { x: fp.buildingWidth * 0.5, y: fp.buildingLength * 0.25, label: 'Phân chia phòng sau' },
        { x: fp.buildingWidth * 0.5, y: fp.buildingLength * 0.72, label: 'Phân chia phòng trước' },
      ],
      apply: (draft) => {
        const fl = draft.floors.find((f) => f.floorNumber === flNum);
        if (!fl) return draft;
        const W = draft.buildingWidth;
        const L = draft.buildingLength;
        const st = fl.stairs[0];
        const stairY = st ? st.y : round2(L * 0.42);
        const stairEndY = st ? round2(st.y + st.h) : round2(L * 0.62);
        const frontH = clamp(round2(L * 0.1), 1.2, 1.6);
        const mainEndY = round2(L - frontH);
        const nextRooms = [];

        if (count === 2) {
          const wcH = 1.6;
          nextRooms.push(
            { id: `r_f${flNum}_b1`, name: 'Phòng ngủ 1', kind: 'bedroom', x: 0, y: 0, w: round2(W), h: round2(Math.max(2.6, stairY - wcH)) },
            { id: `r_f${flNum}_wc`, name: `WC Tầng ${flNum}`, kind: 'wc', x: 0, y: round2(Math.max(2.6, stairY - wcH)), w: round2(W * 0.42), h: round2(stairY - Math.max(2.6, stairY - wcH)) },
            { id: `r_f${flNum}_hall`, name: 'Sảnh thang', kind: 'corridor', x: 0, y: stairY, w: round2(st ? st.x : W * 0.55), h: round2(st ? st.h : L * 0.2) },
            { id: `r_f${flNum}_b2`, name: 'Phòng ngủ Master', kind: 'master', x: 0, y: stairEndY, w: round2(W), h: round2(mainEndY - stairEndY) },
            { id: `r_f${flNum}_balc`, name: 'Ban công', kind: 'balcony', x: 0, y: mainEndY, w: round2(W), h: round2(L - mainEndY) }
          );
        } else {
          // 3 or 4 bedrooms: split rear zone & front zone smartly
          const halfW = round2(W / 2);
          const wcH = 1.5;
          const rearH = round2(Math.max(2.5, stairY - wcH));
          nextRooms.push(
            { id: `r_f${flNum}_b1`, name: 'Phòng ngủ 1', kind: 'bedroom', x: 0, y: 0, w: halfW, h: rearH },
            { id: `r_f${flNum}_b2`, name: 'Phòng ngủ 2', kind: 'bedroom', x: halfW, y: 0, w: round2(W - halfW), h: rearH },
            { id: `r_f${flNum}_wc`, name: `WC Tầng ${flNum}`, kind: 'wc', x: 0, y: rearH, w: round2(W * 0.42), h: round2(stairY - rearH) },
            { id: `r_f${flNum}_hall`, name: 'Sảnh thang', kind: 'corridor', x: 0, y: stairY, w: round2(st ? st.x : W * 0.55), h: round2(st ? st.h : L * 0.2) }
          );
          if (count >= 4) {
            nextRooms.push(
              { id: `r_f${flNum}_b3`, name: 'Phòng ngủ 3', kind: 'bedroom', x: 0, y: stairEndY, w: halfW, h: round2(mainEndY - stairEndY) },
              { id: `r_f${flNum}_b4`, name: 'Phòng ngủ 4', kind: 'bedroom', x: halfW, y: stairEndY, w: round2(W - halfW), h: round2(mainEndY - stairEndY) }
            );
          } else {
            nextRooms.push({
              id: `r_f${flNum}_b3`,
              name: 'Phòng ngủ 3 (Master)',
              kind: 'master',
              x: 0,
              y: stairEndY,
              w: round2(W),
              h: round2(mainEndY - stairEndY),
            });
          }
          nextRooms.push({
            id: `r_f${flNum}_balc`,
            name: 'Ban công',
            kind: 'balcony',
            x: 0,
            y: mainEndY,
            w: round2(W),
            h: round2(L - mainEndY),
          });
        }

        fl.rooms = nextRooms;
        fl.furniture = [];
        fl.rooms.forEach((r) => fl.furniture.push(...generateFurnitureForRoom(r, flNum)));
        syncFloorWallsAndOpenings(draft, fl);
        draft.activeFloor = flNum;
        draft.lastUpdatedAt = Date.now();
        return draft;
      },
    };
  }

  // 2) Swap 2 rooms: "Đổi phòng ngủ với phòng làm việc", "Đổi chỗ phòng khách và bếp"
  if (lower.includes('đổi') && (lower.includes('với') || lower.includes('và') || lower.includes('chỗ'))) {
    const parts = lower.split(/\s+(?:với|và)\s+/);
    if (parts.length >= 2) {
      let targetFl = floor;
      let roomA = findRoomByKeywords(targetFl, parts[0]);
      let roomB = findRoomByKeywords(targetFl, parts[1]);
      if (!roomA || !roomB) {
        // Search across all floors to find the floor containing both
        for (const fl of fp.floors) {
          const a = findRoomByKeywords(fl, parts[0]);
          const b = findRoomByKeywords(fl, parts[1]);
          if (a && b && a.id !== b.id) {
            targetFl = fl;
            roomA = a;
            roomB = b;
            break;
          }
        }
      }
      // If user asks to swap with a room type not on this floor (e.g. bedroom <-> office), convert or swap
      if (roomA && roomB && roomA.id !== roomB.id) {
        return {
          matched: true,
          toolId: 'move',
          targetFloorNumber: targetFl.floorNumber,
          affectedIds: [roomA.id, roomB.id],
          summary: `Đã hoán đổi ${roomA.name} và ${roomB.name} tại tầng ${targetFl.floorNumber}.`,
          cursorTargets: [
            { x: roomA.x + roomA.w / 2, y: roomA.y + roomA.h / 2, label: roomA.name },
            { x: roomB.x + roomB.w / 2, y: roomB.y + roomB.h / 2, label: roomB.name },
          ],
          apply: (draft) => swapTwoRooms(draft, targetFl.floorNumber, roomA.id, roomB.id) || draft,
        };
      }
      // Fallback: swap front & rear main rooms on active floor if user says "đổi phòng ngủ với phòng làm việc"
      const functionalRooms = floor.rooms.filter((r) => !['corridor', 'wc', 'balcony', 'garage'].includes(r.kind));
      if (functionalRooms.length >= 2) {
        const rA = functionalRooms[0];
        const rB = functionalRooms[functionalRooms.length - 1];
        return {
          matched: true,
          toolId: 'move',
          targetFloorNumber: floor.floorNumber,
          affectedIds: [rA.id, rB.id],
          summary: `Đã cập nhật và hoán đổi vị trí ${rA.name} với ${rB.name} trên tầng ${floor.floorNumber}.`,
          cursorTargets: [
            { x: rA.x + rA.w / 2, y: rA.y + rA.h / 2, label: rA.name },
            { x: rB.x + rB.w / 2, y: rB.y + rB.h / 2, label: rB.name },
          ],
          apply: (draft) => swapTwoRooms(draft, floor.floorNumber, rA.id, rB.id) || draft,
        };
      }
    }
  }

  // 3) Expand / Resize a room: "Cho phòng khách rộng thêm 1 mét"
  if (lower.includes('rộng thêm') || lower.includes('mở rộng') || lower.includes('tăng diện tích') || lower.includes('thu nhỏ')) {
    const numMatch = lower.match(/(\d+(?:[.,]\d+)?)\s*(?:m|mét|met)?/);
    const rawDelta = numMatch ? Number(numMatch[1].replace(',', '.')) : 1.0;
    const isShrink = lower.includes('thu nhỏ') || lower.includes('giảm');
    const delta = clamp(rawDelta, 0.3, 2.5) * (isShrink ? -1 : 1);

    let targetFl = floor;
    let room = findRoomByKeywords(targetFl, lower);
    if (!room) {
      for (const fl of fp.floors) {
        const hit = findRoomByKeywords(fl, lower);
        if (hit) {
          targetFl = fl;
          room = hit;
          break;
        }
      }
    }
    if (!room) room = floor.rooms.find((r) => r.kind === 'living' || r.kind === 'master' || r.kind === 'bedroom');

    if (room) {
      return {
        matched: true,
        toolId: 'select',
        targetFloorNumber: targetFl.floorNumber,
        affectedIds: [room.id],
        summary: `Đã ${isShrink ? 'thu gọn' : 'mở rộng'} ${room.name} thêm ${Math.abs(delta).toFixed(1).replace('.', ',')} m tại tầng ${targetFl.floorNumber}.`,
        cursorTargets: [
          { x: room.x + room.w / 2, y: room.y + room.h, label: `Kéo biên ${room.name}` },
        ],
        apply: (draft) => {
          const fl = draft.floors.find((f) => f.floorNumber === targetFl.floorNumber);
          const rm = fl?.rooms.find((r) => r.id === room.id);
          if (!fl || !rm) return draft;
          // Prefer expanding along Y (length) into front yard/balcony or adjacent room
          const tryBottom = applyRoomResizeOrMove(
            draft,
            targetFl.floorNumber,
            rm.id,
            { x: rm.x, y: rm.y, w: rm.w, h: rm.h + delta },
            'resize'
          );
          if (tryBottom.ok) {
            tryBottom.floorplan.activeFloor = targetFl.floorNumber;
            return tryBottom.floorplan;
          }
          const tryTop = applyRoomResizeOrMove(
            draft,
            targetFl.floorNumber,
            rm.id,
            { x: rm.x, y: Math.max(0, rm.y - delta), w: rm.w, h: rm.h + delta },
            'resize'
          );
          if (tryTop.ok) {
            tryTop.floorplan.activeFloor = targetFl.floorNumber;
            return tryTop.floorplan;
          }
          return draft;
        },
      };
    }
  }

  // 4) Move main door: "Chuyển cửa chính sang bên trái" / "bên phải" / "giữa"
  if (lower.includes('cửa chính') || (lower.includes('cửa') && (lower.includes('sang trái') || lower.includes('bên trái') || lower.includes('sang phải') || lower.includes('bên phải')))) {
    const fl1 = fp.floors[0];
    const mainDoor = fl1.openings.find((o) => o.isMainDoor) || fl1.openings.find((o) => o.kind === 'door');
    if (mainDoor) {
      const targetT = lower.includes('trái') ? 0.28 : lower.includes('phải') ? 0.72 : 0.5;
      const dirLabel = lower.includes('trái') ? 'bên trái' : lower.includes('phải') ? 'bên phải' : 'chính giữa';
      const geom = getOpeningGeometry(mainDoor, fl1.walls);
      return {
        matched: true,
        toolId: 'door',
        targetFloorNumber: 1,
        affectedIds: [mainDoor.id],
        summary: `Đã chuyển ${mainDoor.label || 'cửa chính'} sang ${dirLabel} mặt tiền tầng 1.`,
        cursorTargets: geom
          ? [
              { x: geom.cx, y: geom.cy, label: 'Chọn cửa chính' },
              { x: fp.buildingWidth * targetT, y: geom.cy, label: `Snap sang ${dirLabel}` },
            ]
          : [],
        apply: (draft) => {
          const dFl = draft.floors[0];
          const op = dFl.openings.find((o) => o.id === mainDoor.id);
          if (op) {
            op.offsetT = targetT;
            op.hinge = lower.includes('phải') ? 'right' : 'left';
          }
          draft.activeFloor = 1;
          draft.lastUpdatedAt = Date.now();
          return draft;
        },
      };
    }
  }

  // 5) Add window for a room: "Thêm cửa sổ cho phòng ngủ"
  if (lower.includes('thêm cửa sổ') || lower.includes('mở cửa sổ') || lower.includes('bổ sung cửa sổ')) {
    let targetFl = floor;
    let room = findRoomByKeywords(targetFl, lower);
    if (!room) {
      for (const fl of fp.floors) {
        const hit = findRoomByKeywords(fl, lower);
        if (hit) {
          targetFl = fl;
          room = hit;
          break;
        }
      }
    }
    if (!room) room = floor.rooms[0];

    const variant = lower.includes('lớn') || lower.includes('kính') ? 'panoramic' : lower.includes('trượt') ? 'sliding' : 'casement';
    const px = room.x + room.w;
    const py = room.y + room.h * 0.5;
    return {
      matched: true,
      toolId: 'window',
      targetFloorNumber: targetFl.floorNumber,
      summary: `Đã bổ sung cửa sổ cho ${room.name} (tầng ${targetFl.floorNumber}).`,
      cursorTargets: [{ x: px, y: py, label: `Snap cửa sổ · ${room.name}` }],
      apply: (draft) => {
        const fl = draft.floors.find((f) => f.floorNumber === targetFl.floorNumber);
        if (!fl) return draft;
        const width = variant === 'panoramic' ? 1.8 : 1.2;
        const snap =
          snapOpeningToNearestWall(fl, px, py, width, null, 4) ||
          snapOpeningToNearestWall(fl, room.x, py, width, null, 4) ||
          snapOpeningToNearestWall(fl, room.x + room.w * 0.5, room.y, width, null, 4);
        if (snap) {
          fl.openings.push({
            id: nextFpId('win'),
            kind: 'window',
            variant,
            label: `Cửa sổ ${room.name}`,
            wallId: snap.wallId,
            offsetT: snap.offsetT,
            width,
            height: variant === 'panoramic' ? 1.7 : 1.4,
            sillHeight: variant === 'panoramic' ? 0.5 : 0.9,
            swingSide: 1,
            swingDir: 'out',
            hinge: 'left',
          });
        }
        draft.activeFloor = targetFl.floorNumber;
        draft.lastUpdatedAt = Date.now();
        return draft;
      },
    };
  }

  // 6) Move staircase: "Đưa cầu thang về cuối nhà" / "ra giữa nhà"
  if (lower.includes('cầu thang')) {
    const toRear = lower.includes('cuối') || lower.includes('sau');
    const toLeft = lower.includes('trái');
    const targetY = toRear ? 0.2 : round2(fp.buildingLength * 0.42);
    const targetX = toLeft ? 0.12 : round2(fp.buildingWidth - (floor.stairs[0]?.w || 2.1) - 0.12);
    return {
      matched: true,
      toolId: 'stair',
      targetFloorNumber: floor.floorNumber,
      summary: `Đã đồng bộ di chuyển cầu thang ${toRear ? 'về cuối nhà' : toLeft ? 'sang bên trái' : 'về giữa nhà'} trên toàn bộ ${fp.floors.length} tầng.`,
      cursorTargets: [
        { x: targetX + 1.0, y: targetY + 1.4, label: 'Đồng bộ trục thang liên tầng' },
      ],
      apply: (draft) => {
        draft.floors.forEach((fl) => {
          fl.stairs.forEach((st) => {
            st.x = targetX;
            st.y = targetY;
          });
          fl.shafts.forEach((sh) => {
            sh.x = round2(clamp(toLeft ? targetX + (fl.stairs[0]?.w || 2.1) + 0.1 : Math.max(0.12, targetX - sh.w - 0.1), 0.1, draft.buildingWidth - sh.w - 0.1));
            sh.y = round2(targetY + 0.15);
          });
        });
        draft.lastUpdatedAt = Date.now();
        return draft;
      },
    };
  }

  // 7) Rename / Change room function: "Đổi phòng làm việc thành phòng thờ"
  const convertMatch = lower.match(/(?:đổi|chuyển)\s+(.+?)\s+thành\s+(.+)/);
  if (convertMatch) {
    const srcRoom = findRoomByKeywords(floor, convertMatch[1]);
    const destKindObj = ROOM_KINDS.find((k) => convertMatch[2].includes(k.label.toLowerCase()) || (k.id === 'worship' && convertMatch[2].includes('thờ')) || (k.id === 'office' && convertMatch[2].includes('làm việc')) || (k.id === 'bedroom' && convertMatch[2].includes('ngủ')));
    if (srcRoom && destKindObj) {
      return {
        matched: true,
        toolId: 'room',
        targetFloorNumber: floor.floorNumber,
        affectedIds: [srcRoom.id],
        summary: `Đã chuyển ${srcRoom.name} thành ${destKindObj.label} tại tầng ${floor.floorNumber}.`,
        cursorTargets: [{ x: srcRoom.x + srcRoom.w / 2, y: srcRoom.y + srcRoom.h / 2, label: destKindObj.label }],
        apply: (draft) => {
          const fl = draft.floors.find((f) => f.floorNumber === floor.floorNumber);
          const rm = fl?.rooms.find((r) => r.id === srcRoom.id);
          if (fl && rm) {
            rm.kind = destKindObj.id;
            rm.name = destKindObj.label;
            fl.furniture = fl.furniture.filter((i) => i.roomId !== rm.id);
            fl.furniture.push(...generateFurnitureForRoom(rm, floor.floorNumber));
          }
          draft.lastUpdatedAt = Date.now();
          return draft;
        },
      };
    }
  }

  return null;
}

/**
 * Architectural geometry integrity validator across all floors:
 *  1. Room overlap detection (chồng lấn phòng)
 *  2. Site boundary overflow detection (vượt ranh giới đất)
 *  3. Vertical staircase alignment across floors 1..N (vị trí cầu thang giữa các tầng)
 */
export function validateFloorplanIntegrity(fp) {
  const issues = [];
  if (!fp || !Array.isArray(fp.floors)) {
    return { valid: true, issues };
  }
  const W = Number(fp.buildingWidth) || 5;
  const L = Number(fp.buildingLength) || 15;
  const tol = 0.06;

  fp.floors.forEach((fl) => {
    const rooms = fl.rooms || [];
    // 1. Boundary check for rooms & stairs
    rooms.forEach((r) => {
      if (r.x < -tol || r.y < -tol || r.x + r.w > W + tol || r.y + r.h > L + tol) {
        issues.push({
          severity: 'error',
          code: 'BOUNDARY_OVERFLOW',
          floorNumber: fl.floorNumber,
          message: `Tầng ${fl.floorNumber}: "${r.name}" vượt ranh giới đất (${W}×${L}m).`,
        });
      }
    });
    (fl.stairs || []).forEach((st) => {
      if (st.x < -tol || st.y < -tol || st.x + st.w > W + tol || st.y + st.h > L + tol) {
        issues.push({
          severity: 'error',
          code: 'STAIR_BOUNDARY',
          floorNumber: fl.floorNumber,
          message: `Tầng ${fl.floorNumber}: Cầu thang vượt ranh giới xây dựng.`,
        });
      }
    });

    // 2. Room-room overlap check
    for (let i = 0; i < rooms.length; i += 1) {
      for (let j = i + 1; j < rooms.length; j += 1) {
        if (rectsOverlap(rooms[i], rooms[j], 0.09)) {
          issues.push({
            severity: 'error',
            code: 'ROOM_OVERLAP',
            floorNumber: fl.floorNumber,
            message: `Tầng ${fl.floorNumber}: "${rooms[i].name}" chồng lấn với "${rooms[j].name}".`,
          });
        }
      }
    }
  });

  // 3. Cross-floor vertical staircase alignment check
  if (fp.floors.length > 1) {
    const baseStair = fp.floors[0]?.stairs?.[0];
    if (baseStair) {
      for (let i = 1; i < fp.floors.length; i += 1) {
        const fl = fp.floors[i];
        const st = fl.stairs?.[0];
        if (!st) continue;
        const dx = Math.abs(st.x - baseStair.x);
        const dy = Math.abs(st.y - baseStair.y);
        if (dx > 0.15 || dy > 0.15) {
          issues.push({
            severity: 'warning',
            code: 'STAIR_MISALIGNED',
            floorNumber: fl.floorNumber,
            message: `Tầng ${fl.floorNumber}: Vị trí cầu thang lệch trục tầng 1 (${round2(Math.hypot(dx, dy))}m).`,
          });
        }
      }
    }
  }

  return {
    valid: issues.length === 0,
    issues,
  };
}

