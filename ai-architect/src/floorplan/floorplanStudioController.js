/**
 * Stage 04 — Interactive Architectural Floorplan Studio Controller
 *
 * Combines:
 *  - AutoCAD Architecture precision drawing/snapping tools (12-tool floating left CAD bar)
 *  - Floorplanner clean visual 2D editing & Snap-to-Wall
 *  - The Sims Build Mode interactive room drag/resize/swap/nudge with live validation
 *  - Sweet Home 3D unified 2D Top-Down <-> 3D Isometric Three.js synchronization
 *  - 6-Phase 00–60s AI Agent live CAD drawing choreography & targeted chat edit cursor
 */

import { cadfabricService } from '../cadfabric/cadfabricService.js';
import {
  applyRoomResizeOrMove,
  clamp,
  cloneFloorplan,
  computeFloorplanMetrics,
  computeFurnitureWallDistances,
  DOOR_VARIANTS,
  ensureFloorplanModel,
  FLOORPLAN_LAYERS_META,
  FURNITURE_VARIANTS,
  generateFurnitureForRoom,
  getOpeningGeometry,
  getRoomKindMeta,
  nextFpId,
  parseFloorplanChatCommand,
  ROOM_KINDS,
  round2,
  roundM,
  snapOpeningToNearestWall,
  STAIR_VARIANTS,
  swapTwoRooms,
  syncFloorWallsAndOpenings,
  validateFloorplanIntegrity,
  WINDOW_VARIANTS,
} from './floorplanModel.js';
import { exportFloorplanDxf, exportFloorplanPdf, exportFloorplanSvg } from './floorplanExporter.js';
import { FloorplanIso3DEngine } from './floorplanIso3DEngine.js';

const CAD_TOOLS = [
  { id: 'select', short: 'Chọn', label: 'Chọn đối tượng (Select)', icon: 'select', cursorType: 'pointer' },
  { id: 'wall', short: 'Vẽ tường', label: 'Vẽ tường ngăn (Wall)', icon: 'wall', cursorType: 'crosshair' },
  { id: 'room', short: 'Tạo phòng', label: 'Tạo phòng mới (Room)', icon: 'room', cursorType: 'crosshair' },
  { id: 'door', short: 'Cửa đi', label: 'Thêm cửa đi (Door)', icon: 'door', cursorType: 'pen' },
  { id: 'window', short: 'Cửa sổ', label: 'Thêm cửa sổ (Window)', icon: 'window', cursorType: 'pen' },
  { id: 'stair', short: 'Cầu thang', label: 'Cầu thang (Stair)', icon: 'stair', cursorType: 'pen' },
  { id: 'furniture', short: 'Nội thất', label: 'Nội thất (Furniture)', icon: 'furniture', cursorType: 'pen' },
  { id: 'dimension', short: 'Đo kích thước', label: 'Đo kích thước (Dimension)', icon: 'dimension', cursorType: 'crosshair' },
  { id: 'text', short: 'Ghi chú', label: 'Thêm ghi chú (Note)', icon: 'text', cursorType: 'pen' },
  { id: 'layers', short: 'Lớp bản vẽ', label: 'Quản lý lớp bản vẽ (Layers)', icon: 'layers', cursorType: 'pointer' },
  { id: 'delete', short: 'Xóa', label: 'Xóa đối tượng (Delete)', icon: 'delete', cursorType: 'crosshair' },
];

const AI_FLOOR_STEPS = [
  { id: 0, startP: 0.0, endP: 0.14, tool: 'dimension', cursor: 'crosshair', label: 'Vẽ đường bao khu đất & lưới trục' },
  { id: 1, startP: 0.14, endP: 0.30, tool: 'wall', cursor: 'pen', label: 'Vẽ hệ tường bao 220mm & tường ngăn 110mm' },
  { id: 2, startP: 0.30, endP: 0.48, tool: 'room', cursor: 'crosshair', label: 'Phân chia phòng công năng, sân & giếng trời' },
  { id: 3, startP: 0.48, endP: 0.64, tool: 'door', cursor: 'pen', label: 'Bố trí cửa đi, cửa sổ & cầu thang' },
  { id: 4, startP: 0.64, endP: 0.80, tool: 'furniture', cursor: 'pointer', label: 'Vẽ nội thất nét mảnh & cây xanh' },
  { id: 5, startP: 0.80, endP: 0.92, tool: 'dimension', cursor: 'crosshair', label: 'Tính toán đường kích thước & diện tích m²' },
  { id: 6, startP: 0.92, endP: 1.0, tool: 'text', cursor: 'pointer', label: 'Hoàn thiện ghi chú & kiểm tra bản vẽ CAD' },
];

const FLOOR_DRAW_DURATION_S = 10.5;

const PX_PER_M = 46; // Base SVG coordinate scale (46 SVG units = 1 meter)

function escapeHtml(text) {
  return String(text ?? '')
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;');
}

function toolIconSvg(name) {
  switch (name) {
    case 'select':
      return `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M5 3l14 9-6.5 1.8L10 20 5 3z"/></svg>`;
    case 'move':
      return `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M12 2v20M2 12h20M9 5l3-3 3 3M9 19l3 3 3-3M5 9l-3 3 3 3M19 9l3 3-3 3"/></svg>`;
    case 'wall':
      return `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="5" width="18" height="14" rx="1.5"/><path d="M3 10h18M3 14.5h18M9 5v5M15 10v4.5M11 14.5V19"/></svg>`;
    case 'room':
      return `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="3.5" y="3.5" width="17" height="17" rx="1.5"/><path d="M11 3.5V14h9.5M3.5 13h4.5"/></svg>`;
    case 'door':
      return `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M5 20V5h9"/><path d="M5 20a14 14 0 0 1 14-14"/><path d="M19 6v14M4 20h16"/></svg>`;
    case 'window':
      return `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="3.5" y="5" width="17" height="14" rx="1.5"/><path d="M12 5v14M3.5 12h17"/></svg>`;
    case 'stair':
      return `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M4 20h4v-4h4v-4h4V8h4V4"/></svg>`;
    case 'furniture':
      return `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M4 11V8a2 2 0 0 1 2-2h12a2 2 0 0 1 2 2v3"/><path d="M2.5 11.5h19v5.5h-19z"/><path d="M5 17v2.5M19 17v2.5"/></svg>`;
    case 'dimension':
      return `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M4 12h16M4 7v10M20 7v10M7.5 9.5L4 12l3.5 2.5M16.5 9.5L20 12l-3.5 2.5"/></svg>`;
    case 'text':
      return `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M4 6V4h16v2M12 4v16M9 20h6"/></svg>`;
    case 'layers':
      return `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3l9 4.5-9 4.5-9-4.5L12 3z"/><path d="M3 12l9 4.5 9-4.5"/><path d="M3 16.5L12 21l9-4.5"/></svg>`;
    case 'delete':
      return `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13M10 11v6M14 11v6"/></svg>`;
    case 'zoomIn':
      return `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><circle cx="11" cy="11" r="7"/><path d="M21 21l-4.3-4.3M11 8v6M8 11h6" stroke-linecap="round"/></svg>`;
    case 'zoomOut':
      return `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><circle cx="11" cy="11" r="7"/><path d="M21 21l-4.3-4.3M8 11h6" stroke-linecap="round"/></svg>`;
    case 'pan':
      return `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M18 11V6a1.5 1.5 0 0 0-3 0v4M15 10V4.5a1.5 1.5 0 0 0-3 0V10M12 10V5.5a1.5 1.5 0 0 0-3 0V11M9 11V8a1.5 1.5 0 0 0-3 0v7a6 6 0 0 0 12 0v-4a1.5 1.5 0 0 0-3 0"/></svg>`;
    case 'rotate':
      return `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M20 12a8 8 0 1 1-2.34-5.66L20 8.5"/><path d="M20 4v4.5h-4.5"/></svg>`;
    case 'center':
      return `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><circle cx="12" cy="12" r="3"/><path d="M12 2v4M12 18v4M2 12h4M18 12h4"/></svg>`;
    case 'fit':
      return `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5"/></svg>`;
    case 'fullscreen':
      return `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M8 3H3v5M16 3h5v5M8 21H3v-5M16 21h5v-5"/></svg>`;
    case 'undo':
      return `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M9 14L4 9l5-5"/><path d="M4 9h10.5a5.5 5.5 0 0 1 0 11H11"/></svg>`;
    case 'redo':
      return `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M15 14l5-5-5-5"/><path d="M20 9H9.5a5.5 5.5 0 0 0 0 11H13"/></svg>`;
    case 'eye':
      return `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M2 12s3.5-6 10-6 10 6 10 6-3.5 6-10 6-10-6-10-6z"/><circle cx="12" cy="12" r="2.8"/></svg>`;
    case 'eyeOff':
      return `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><path d="M3 3l18 18M10.6 10.6a2.5 2.5 0 0 0 3.4 3.4M6.5 6.8C4 8.5 2 12 2 12s3.5 6 10 6c1.9 0 3.6-.5 5-1.3M9.9 5.2A10.7 10.7 0 0 1 12 5c6.5 0 10 7 10 7a17 17 0 0 1-2.8 3.6"/></svg>`;
    case 'lock':
      return `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><rect x="5" y="11" width="14" height="9" rx="2"/><path d="M8 11V7a4 4 0 0 1 8 0v4"/></svg>`;
    case 'unlock':
      return `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><rect x="5" y="11" width="14" height="9" rx="2"/><path d="M8 11V7a4 4 0 0 1 7.6-1.7"/></svg>`;
    default:
      return '';
  }
}

function libraryThumbSvg(category, variantId) {
  if (category === 'door') {
    if (variantId === 'double') {
      return `<svg viewBox="0 0 40 28"><line x1="4" y1="22" x2="36" y2="22" stroke="currentColor" stroke-width="2"/><path d="M8 22 V10 A12 12 0 0 1 20 22" fill="none" stroke="#E5C692" stroke-width="1.4"/><path d="M32 22 V10 A12 12 0 0 0 20 22" fill="none" stroke="#E5C692" stroke-width="1.4"/></svg>`;
    }
    if (variantId === 'sliding') {
      return `<svg viewBox="0 0 40 28"><line x1="4" y1="14" x2="22" y2="14" stroke="#E5C692" stroke-width="2.4"/><line x1="18" y1="18" x2="36" y2="18" stroke="#7dd3fc" stroke-width="2.4"/></svg>`;
    }
    if (variantId === 'glass') {
      return `<svg viewBox="0 0 40 28"><rect x="5" y="10" width="30" height="8" rx="1.5" fill="rgba(125,211,252,0.22)" stroke="#7dd3fc" stroke-width="1.6"/><line x1="20" y1="10" x2="20" y2="18" stroke="#E5C692" stroke-width="1.5"/></svg>`;
    }
    return `<svg viewBox="0 0 40 28"><line x1="6" y1="22" x2="34" y2="22" stroke="currentColor" stroke-width="2"/><line x1="10" y1="22" x2="10" y2="7" stroke="#E5C692" stroke-width="2"/><path d="M10 7 A15 15 0 0 1 25 22" fill="none" stroke="#E5C692" stroke-width="1.3" stroke-dasharray="2.5 2"/></svg>`;
  }
  if (category === 'window') {
    if (variantId === 'panoramic') {
      return `<svg viewBox="0 0 40 28"><rect x="4" y="10" width="32" height="8" fill="rgba(125,211,252,0.28)" stroke="#7dd3fc" stroke-width="1.5"/><line x1="15" y1="10" x2="15" y2="18" stroke="#7dd3fc" stroke-width="1.2"/><line x1="25" y1="10" x2="25" y2="18" stroke="#7dd3fc" stroke-width="1.2"/></svg>`;
    }
    if (variantId === 'sliding') {
      return `<svg viewBox="0 0 40 28"><rect x="6" y="10" width="28" height="8" fill="none" stroke="currentColor" stroke-width="1.4"/><line x1="8" y1="13" x2="22" y2="13" stroke="#7dd3fc" stroke-width="2"/><line x1="18" y1="16" x2="32" y2="16" stroke="#7dd3fc" stroke-width="2"/></svg>`;
    }
    return `<svg viewBox="0 0 40 28"><rect x="7" y="11" width="26" height="6" fill="rgba(125,211,252,0.22)" stroke="#7dd3fc" stroke-width="1.5"/><line x1="7" y1="14" x2="33" y2="14" stroke="#E5C692" stroke-width="1"/></svg>`;
  }
  if (category === 'stair') {
    if (variantId === 'spiral') {
      return `<svg viewBox="0 0 40 28"><circle cx="20" cy="14" r="10" fill="none" stroke="#E5C692" stroke-width="1.5"/><circle cx="20" cy="14" r="2.2" fill="#E5C692"/><path d="M20 14 L20 4 M20 14 L29 10 M20 14 L27 21 M20 14 L12 20 M20 14 L11 11" stroke="currentColor" stroke-width="1.1"/></svg>`;
    }
    if (variantId === 'l-shape') {
      return `<svg viewBox="0 0 40 28"><path d="M8 23 H32 V14 H18 V5 H8 Z" fill="rgba(229,198,146,0.12)" stroke="#E5C692" stroke-width="1.5"/><path d="M8 10 H18 M8 14 H18 M23 14 V23 M28 14 V23" stroke="currentColor" stroke-width="1.1"/></svg>`;
    }
    if (variantId === 'u-shape') {
      return `<svg viewBox="0 0 40 28"><rect x="8" y="4" width="24" height="20" fill="rgba(229,198,146,0.12)" stroke="#E5C692" stroke-width="1.5"/><line x1="20" y1="10" x2="20" y2="24" stroke="#E5C692" stroke-width="1.4"/><path d="M8 10 H32 M8 15 H32 M8 20 H32" stroke="currentColor" stroke-width="1"/></svg>`;
    }
    return `<svg viewBox="0 0 40 28"><rect x="12" y="4" width="16" height="20" fill="rgba(229,198,146,0.12)" stroke="#E5C692" stroke-width="1.5"/><path d="M12 8 H28 M12 12 H28 M12 16 H28 M12 20 H28" stroke="currentColor" stroke-width="1.1"/></svg>`;
  }
  // Furniture
  if (variantId === 'bed') {
    return `<svg viewBox="0 0 40 28"><rect x="9" y="4" width="22" height="20" rx="2" fill="rgba(229,198,146,0.15)" stroke="#E5C692" stroke-width="1.4"/><rect x="12" y="6.5" width="7" height="4.5" rx="1" fill="currentColor" opacity="0.7"/><rect x="21" y="6.5" width="7" height="4.5" rx="1" fill="currentColor" opacity="0.7"/><line x1="9" y1="14" x2="31" y2="14" stroke="#E5C692" stroke-width="1.1"/></svg>`;
  }
  if (variantId === 'sofa') {
    return `<svg viewBox="0 0 40 28"><rect x="6" y="8" width="28" height="12" rx="2.5" fill="rgba(229,198,146,0.15)" stroke="#E5C692" stroke-width="1.4"/><line x1="6" y1="12" x2="34" y2="12" stroke="currentColor" stroke-width="1.2"/><line x1="15" y1="12" x2="15" y2="20" stroke="currentColor" stroke-width="1"/><line x1="25" y1="12" x2="25" y2="20" stroke="currentColor" stroke-width="1"/></svg>`;
  }
  if (variantId === 'dining') {
    return `<svg viewBox="0 0 40 28"><rect x="10" y="9" width="20" height="10" rx="1.5" fill="rgba(229,198,146,0.16)" stroke="#E5C692" stroke-width="1.4"/><circle cx="15" cy="6" r="2" fill="currentColor"/><circle cx="25" cy="6" r="2" fill="currentColor"/><circle cx="15" cy="22" r="2" fill="currentColor"/><circle cx="25" cy="22" r="2" fill="currentColor"/></svg>`;
  }
  if (variantId === 'kitchen') {
    return `<svg viewBox="0 0 40 28"><rect x="5" y="9" width="30" height="10" rx="1.2" fill="rgba(229,198,146,0.14)" stroke="#E5C692" stroke-width="1.4"/><rect x="8" y="11" width="8" height="6" rx="1" fill="none" stroke="#7dd3fc" stroke-width="1.2"/><circle cx="26" cy="14" r="2.2" fill="none" stroke="currentColor" stroke-width="1.2"/><circle cx="31" cy="14" r="1.8" fill="none" stroke="currentColor" stroke-width="1.2"/></svg>`;
  }
  if (variantId === 'sanitary') {
    return `<svg viewBox="0 0 40 28"><rect x="7" y="9" width="12" height="10" rx="1.5" fill="rgba(125,211,252,0.18)" stroke="#7dd3fc" stroke-width="1.3"/><ellipse cx="27" cy="15" rx="4.5" ry="6" fill="rgba(125,211,252,0.18)" stroke="#7dd3fc" stroke-width="1.3"/></svg>`;
  }
  return `<svg viewBox="0 0 40 28"><rect x="7" y="10" width="26" height="8" rx="1" fill="rgba(229,198,146,0.15)" stroke="#E5C692" stroke-width="1.4"/><line x1="7" y1="10" x2="33" y2="18" stroke="currentColor" stroke-width="0.9" opacity="0.65"/></svg>`;
}

function computeCorridorClearanceMm(floor) {
  if (!floor || !Array.isArray(floor.rooms)) return null;
  const corridors = floor.rooms.filter((r) => r && r.kind === 'corridor');
  if (corridors.length === 0) return null;
  let minDimM = Infinity;
  for (const c of corridors) {
    const w = Number(c.w) || 0;
    const h = Number(c.h) || 0;
    const pass = Math.min(w, h);
    if (pass > 0 && pass < minDimM) minDimM = pass;
  }
  return Number.isFinite(minDimM) ? Math.round(minDimM * 1000) : null;
}

export class Stage4FloorplanStudioController {
  constructor(mountEl, { store, onSequenceComplete, onConfirmToStage5, onRequestAddFloor, onSpeedChange, onSkipSequence } = {}) {
    this.mountEl = mountEl;
    this.store = store;
    this.onSequenceComplete = onSequenceComplete || null;
    this.onConfirmToStage5 = onConfirmToStage5 || null;
    this.onRequestAddFloor = onRequestAddFloor || null;
    this.onSpeedChange = onSpeedChange || null;
    this.onSkipSequence = onSkipSequence || null;
    this.bimFamiliesBySku = {};

    this.destroyed = false;
    this.isoEngine = null;
    this.layersPanelOpen = false;
    this.isFullscreen = false;
    this.panMode = false;
    this.pip3dEnabled = typeof window !== 'undefined' ? window.innerWidth >= 900 : false;
    this.pip3dCollapsed = false;
    this._pipSyncRaf = null;
    this._pipPendingFp = null;

    // 2D Viewport transform (pan & zoom)
    this.zoom = 1;
    this.panX = 0;
    this.panY = 0;
    this.viewRotationDeg = 0;
    this.hasInitializedViewport = false;

    // Interactive drag / draw / swap state
    this.dragState = null; // { kind: 'pan'|'room-move'|'room-resize'|'opening'|'furniture'|'wall'|'stair'|'draw-wall'|'draw-room'|'draw-dim', ... }
    this.pendingSwapProposal = null; // { floorNumber, roomAId, roomBId, roomAName, roomBName }
    this.pendingNoteInput = null; // { x, y }
    this.liveGuides = null; // alignment lines / distance labels / snap point during drag
    this.validationBanner = null;
    this.validationTimer = null;

    // Multi-touch pinch state
    this.activePointers = new Map();
    this.pinchStartDist = null;
    this.pinchStartZoom = 1;

    // AI Agent 8-step sequential floor drawing state
    this.aiDrawActive = false;
    this.aiDrawFloorNumber = 1;
    this.aiDrawProgress = 1; // 0..1
    this.aiDrawSpeed = 1;
    this.aiDrawRaf = null;
    this.aiDrawLastTs = 0;
    this.aiLastHudStep = -1;
    this.aiLastHudPct = -1;
    this.aiLastCursorType = '';
    this.aiCursor = { visible: false, x: 50, y: 50, type: 'crosshair', label: '', activeTool: null };

    // Targeted AI Chat edit animation state
    this.aiChatAnimTimer = null;

    // 3D Projected label DOM cache (avoids layout thrash on OrbitControls frame updates)
    this._labelDomKey = '';
    this._labelNodes = new Map();

    // ViewCube orientation state (3D mode)
    this.cubeOrientation = { azimuthDeg: 38, polarDeg: 52 };
    this._isSyncing = false;
    this._cachedSyncedFp = null;
    this._pendingFloorTransitionDir = 0;
    this._pendingAutoDraw = false;

    this.buildShell();
    this.bindEvents();
    this.syncFromStore({ fromConstructor: true });

    // Auto-start sequential Floor 1 drawing on first entry into Stage 04
    const initState = this.store.getState();
    const initFp = this.getFloorplan();
    const designed = Array.isArray(initFp.designedFloors) ? initFp.designedFloors : [];
    const s4Done = Array.isArray(initState.completedStages) && initState.completedStages.includes(4);
    const shouldAutoDraw =
      (designed.length === 0 || (initState.stageMode === 'designing' && !s4Done)) &&
      initFp.displayScope !== 'overview';
    if (shouldAutoDraw) {
      this._pendingAutoDraw = true;
      window.requestAnimationFrame(() => {
        this._pendingAutoDraw = false;
        if (!this.destroyed) {
          this.startFloorDrawSequence(initFp.activeFloor || 1);
        }
      });
    }
  }

  getFloorplan() {
    const state = this.store.getState();
    const fp = ensureFloorplanModel(state.floorplan, state.requirements);
    if (fp !== state.floorplan) {
      // Cache without synchronous store.setState inside render/constructor to prevent re-entrant double-mount
      if (!this._cachedSyncedFp || this._cachedSyncedFp.floors.length !== fp.floors.length || Math.abs(this._cachedSyncedFp.buildingWidth - fp.buildingWidth) > 0.05 || Math.abs(this._cachedSyncedFp.buildingLength - fp.buildingLength) > 0.05) {
        this._cachedSyncedFp = fp;
        window.queueMicrotask(() => {
          if (this.destroyed) return;
          const cur = this.store.getState();
          const latest = ensureFloorplanModel(cur.floorplan, cur.requirements);
          if (latest !== cur.floorplan) {
            this.store.setState({ floorplan: this._cachedSyncedFp || latest });
          }
        });
      }
      return this._cachedSyncedFp;
    }
    this._cachedSyncedFp = null;
    return fp;
  }

  commitFloorplan(nextFp, { recordUndo = true, markStale = true, label = 'Chỉnh sửa mặt bằng' } = {}) {
    this._cachedSyncedFp = null;
    if (recordUndo && typeof this.store.pushUndo === 'function') {
      this.store.pushUndo(label);
    }
    this._isSyncing = true;
    try {
      this.store.setState({ floorplan: nextFp });
      if (markStale && typeof this.store.markDownstreamStale === 'function') {
        this.store.markDownstreamStale(4);
      }
    } finally {
      this._isSyncing = false;
    }
    this.renderAll();

    const cf = this.store.getState().cadfabric;
    if (cf?.active && cf?.projectId && markStale) {
      if (this._cfSyncTimer) window.clearTimeout(this._cfSyncTimer);
      this._cfSyncTimer = window.setTimeout(async () => {
        this._cfSyncTimer = null;
        const cur = this.store.getState();
        if (!cur.cadfabric?.active || !cur.cadfabric?.projectId) return;
        try {
          const res = await cadfabricService.syncFloorplan(cur.cadfabric.projectId, {
            rev: cur.cadfabric.rev || 'rev1',
            floorplan: nextFp,
            freeze: false,
          });
          if (res?.ok && res.bundle) {
            this.store.syncCadFabricMutation?.(res.bundle);
          }
          if (res?.checks && !res.checks.all_ok) {
            const firstErr = (res.checks.results || []).find((r) => !r.ok);
            if (firstErr?.summary) {
              this.showWarning(`Kiểm tra AI Architect: ${firstErr.summary}`);
            }
          }
        } catch (err) {
          if (err?.name === 'AbortError' || err?.isAborted) return;
          this.showWarning(`Đồng bộ 2D AI Architect: ${err?.message || 'Lỗi đồng bộ'}`);
        }
      }, 450);
    }
  }

  buildShell() {
    this.mountEl.innerHTML = `
      <div class="s4-studio-root" data-s4-studio>
        <!-- Row 1: Horizontal Floor Selector (Tổng thể | Tầng 1 | Tầng 2 | ...) + View Mode + Export + Expand -->
        <div class="s4-top-bar">
          <div class="s4-floor-pills" data-s4-floor-pills role="tablist" aria-label="Chọn tầng mặt bằng"></div>
          <div class="s4-top-right">
            <span class="s4-sync-badge" data-s4-sync-badge hidden></span>
            <div class="s4-mode-group">
              <button type="button" class="s4-mode-btn is-active" data-s4-view-mode="2d">2D CAD</button>
              <button type="button" class="s4-mode-btn" data-s4-view-mode="3d">3D</button>
            </div>
            <button type="button" class="s4-exp-btn" data-s4-replay-floor title="Trình diễn lại quá trình vẽ mặt bằng 2D">▶ Trình diễn lại 2D</button>
            <div class="s4-export-group" role="group" aria-label="Xuất bản vẽ">
              <button type="button" class="s4-exp-btn" data-s4-export="svg" title="Xuất file vector SVG">SVG</button>
              <button type="button" class="s4-exp-btn" data-s4-export="pdf" title="Xuất bản vẽ PDF">PDF</button>
              <button type="button" class="s4-exp-btn" data-s4-export="dxf" title="Xuất bản vẽ CAD DXF">DXF</button>
            </div>
            <button type="button" class="s4-expand-btn" data-s4-nav="fullscreen" data-s4-expand-btn title="Phóng to / Thu nhỏ Design Mode">
              ${toolIconSvg('fullscreen')}
              <span>Phóng to</span>
            </button>
            <div class="s4-top-actions" data-s4-top-actions></div>
          </div>
        </div>

        <!-- Row 2: Horizontal CAD Editing Toolbar ABOVE the Drawing Sheet -->
        <div class="s4-horiz-toolbar-bar" data-s4-toolbar-wrap>
          <div class="s4-horiz-toolbar" data-s4-left-toolbar role="toolbar" aria-label="Công cụ chỉnh sửa mặt bằng 2D"></div>
          <div class="s4-horiz-nav" data-s4-right-nav role="toolbar" aria-label="Điều hướng và lịch sử"></div>
        </div>

        <!-- Contextual Visual Component Library Strip (Door / Window / Stair / Furniture) -->
        <div class="s4-library-strip" data-s4-library-strip hidden></div>

        <!-- Main White-Paper Architectural Drawing Stage -->
        <div class="s4-canvas-stage" data-s4-stage>
          <!-- 2D Interactive White Architectural CAD SVG Viewport -->
          <div class="s4-svg-layer is-cad-paper" data-s4-2d-layer>
            <svg class="s4-cad-svg" data-s4-svg xmlns="http://www.w3.org/2000/svg"></svg>
          </div>

          <!-- 3D Isometric Three.js Viewport (Shared Data Model — Zero backdrop-filter over WebGL) -->
          <div class="s4-3d-layer" data-s4-3d-layer hidden></div>

          <!-- Live 3D PiP Controls (when 2D mode is active) -->
          <div class="s4-pip-header" data-s4-pip-header hidden>
            <span class="s4-pip-title">3D Live</span>
            <span class="s4-pip-actions">
              <button type="button" class="s4-pip-btn" data-s4-view-mode="3d" title="Mở rộng toàn màn hình 3D">⤢</button>
              <button type="button" class="s4-pip-btn" data-s4-pip-collapse title="Thu gọn cửa sổ 3D PiP">—</button>
            </span>
          </div>
          <button type="button" class="s4-pip-restore-btn" data-s4-pip-restore hidden title="Hiện cửa sổ 3D Live góc phải">
            3D Live ◳
          </button>

          <!-- Crisp Screen-Projected 3D Room Labels & Overview Floor Level Badges -->
          <div class="s4-3d-labels-layer" data-s4-3d-labels hidden></div>

          <!-- Whole-House All-Floors 2D Architectural CAD Sheet (Tổng thể) -->
          <div class="s4-2d-sheet-layer" data-s4-sheet-layer hidden></div>

          <!-- Compact Whole-House Overview Sub-Mode Bar (shown in Tổng thể) -->
          <div class="s4-overview-bar" data-s4-overview-bar hidden>
            <button type="button" class="s4-ov-btn is-active" data-s4-overview-mode="sheet">Mặt bằng 2D tất cả tầng</button>
            <button type="button" class="s4-ov-btn" data-s4-overview-mode="stacked">3D Xếp chồng</button>
            <button type="button" class="s4-ov-btn" data-s4-overview-mode="exploded">3D Tách lớp</button>
          </div>

          <!-- 3D ViewCube + XYZ Axis Gizmo (visible only in 3D mode) -->
          <div class="s4-viewcube-wrap" data-s4-viewcube hidden>
            <div class="s4-viewcube-faces">
              <button type="button" class="s4-vc-btn" data-s4-cam="top">TOP</button>
              <button type="button" class="s4-vc-btn" data-s4-cam="iso">ISO</button>
              <button type="button" class="s4-vc-btn" data-s4-cam="front">TRƯỚC</button>
              <button type="button" class="s4-vc-btn" data-s4-cam="right">PHẢI</button>
              <button type="button" class="s4-vc-btn" data-s4-cam="back">SAU</button>
              <button type="button" class="s4-vc-btn" data-s4-cam="left">TRÁI</button>
            </div>
            <div class="s4-xyz-axes" data-s4-xyz>
              <span class="axis-x">X</span>
              <span class="axis-y">Y</span>
              <span class="axis-z">Z</span>
            </div>
          </div>

          <!-- Selected Object Property Inspector Bar (shows & edits room/door/window/furniture/wall/stair/note params) -->
          <div class="s4-context-toolbar" data-s4-context-bar hidden></div>

          <!-- Sims-style Swap Confirmation Proposal Bar -->
          <div class="s4-swap-bar" data-s4-swap-bar hidden></div>

          <!-- Inline Text Note Creator Popover -->
          <div class="s4-note-popover" data-s4-note-pop hidden></div>

          <!-- Validation Warning Toast (inline, non-blocking) -->
          <div class="s4-validation-toast" data-s4-warn hidden></div>

          <!-- Collapsible 9-Layer Management Panel -->
          <div class="s4-layers-popover" data-s4-layers-pop hidden></div>

          <!-- AI Agent Live Floor Drawing Progress Banner (Minimized inside right panel by default) -->
          <div class="s4-ai-draw-hud" data-s4-ai-hud hidden></div>

          <!-- AI Agent Cursor Overlay -->
          <div class="s4-ai-cursor" data-s4-ai-cursor hidden></div>
        </div>

        <!-- Bottom Compact Geometry Metrics & Integrity Validation Strip -->
        <div class="s4-bottom-bar">
          <div class="s4-metrics-strip" data-s4-metrics></div>
          <div class="s4-bottom-controls">
            <button type="button" class="s4-integrity-badge" data-s4-integrity title="Kiểm tra chồng lấn phòng, ranh giới đất và đồng trục cầu thang"></button>
            <button type="button" class="s4-underlay-btn" data-s4-toggle-underlay title="Hiển thị lớp mờ mặt bằng tầng dưới để căn chỉnh">
              <span>Lớp mờ tầng dưới</span>
            </button>
          </div>
        </div>
      </div>
    `;

    this.rootEl = this.mountEl.querySelector('[data-s4-studio]');
    this.stageEl = this.mountEl.querySelector('[data-s4-stage]');
    this.svgLayerEl = this.mountEl.querySelector('[data-s4-2d-layer]');
    this.svgEl = this.mountEl.querySelector('[data-s4-svg]');
    this.isoLayerEl = this.mountEl.querySelector('[data-s4-3d-layer]');
    this.pipHeaderEl = this.mountEl.querySelector('[data-s4-pip-header]');
    this.pipRestoreBtnEl = this.mountEl.querySelector('[data-s4-pip-restore]');
    this.labels3DEl = this.mountEl.querySelector('[data-s4-3d-labels]');
    this.sheetLayerEl = this.mountEl.querySelector('[data-s4-sheet-layer]');
    this.overviewBarEl = this.mountEl.querySelector('[data-s4-overview-bar]');
    this.metricsEl = this.mountEl.querySelector('[data-s4-metrics]');
    this.topActionsEl = this.mountEl.querySelector('[data-s4-top-actions]');
    this.syncBadgeEl = this.mountEl.querySelector('[data-s4-sync-badge]');
    this.toolbarWrapEl = this.mountEl.querySelector('[data-s4-toolbar-wrap]');
    this.leftToolbarEl = this.mountEl.querySelector('[data-s4-left-toolbar]');
    this.rightNavEl = this.mountEl.querySelector('[data-s4-right-nav]');
    this.viewCubeEl = this.mountEl.querySelector('[data-s4-viewcube]');
    this.contextBarEl = this.mountEl.querySelector('[data-s4-context-bar]');
    this.swapBarEl = this.mountEl.querySelector('[data-s4-swap-bar]');
    this.notePopEl = this.mountEl.querySelector('[data-s4-note-pop]');
    this.warnEl = this.mountEl.querySelector('[data-s4-warn]');
    this.layersPopEl = this.mountEl.querySelector('[data-s4-layers-pop]');
    this.aiHudEl = this.mountEl.querySelector('[data-s4-ai-hud]');
    this.aiCursorEl = this.mountEl.querySelector('[data-s4-ai-cursor]');
    this.libraryStripEl = this.mountEl.querySelector('[data-s4-library-strip]');
    this.floorPillsEl = this.mountEl.querySelector('[data-s4-floor-pills]');
    this.underlayBtn = this.mountEl.querySelector('[data-s4-toggle-underlay]');
    this.integrityBtn = this.mountEl.querySelector('[data-s4-integrity]');
    this.expandBtn = this.mountEl.querySelector('[data-s4-expand-btn]');
  }

  /**
   * Called by workspaceController whenever store updates while Stage 04 is active.
   */
  syncFromStore({ fromConstructor = false } = {}) {
    if (this.destroyed || this._isSyncing) return;
    const state = this.store.getState();
    const fp = this.getFloorplan();

    if (
      state.stageMode === 'designing' &&
      !fromConstructor &&
      !this.aiDrawActive &&
      !this._pendingAutoDraw &&
      typeof this.onSequenceComplete === 'function'
    ) {
      window.queueMicrotask(() => {
        if (!this.destroyed && this.store.getState().stageMode === 'designing') {
          this.onSequenceComplete();
        }
      });
    }

    this.renderAll();

    const is3DViewport =
      (fp.displayScope === 'overview' && fp.overviewMode !== 'sheet') ||
      (fp.displayScope !== 'overview' && fp.viewMode === '3d');

    if (is3DViewport) {
      this.ensureIsoEngine();
      this.isoEngine?.syncFromFloorplan(fp, {
        floorTransitionDir: this._pendingFloorTransitionDir || 0,
      });
      this._pendingFloorTransitionDir = 0;
    }
  }

  /**
   * Runs the 8-step geometry-tracked AI Agent floor drawing sequence for a specific floor (1..N).
   * Zero per-frame geometry rebuilds — uses GPU-friendly setBuildProgress(0..1) + 3D screen projection.
   */
  startFloorDrawSequence(floorNumber) {
    this.stopAiDrawingSequence({ finalize: false });

    const fp = cloneFloorplan(this.getFloorplan());
    const targetFloor = fp.floors.find((f) => f.floorNumber === floorNumber) || fp.floors[0];
    if (!targetFloor) return;

    fp.displayScope = 'floor';
    fp.activeFloor = targetFloor.floorNumber;
    fp.selectedItem = null;

    this._isSyncing = true;
    try {
      this.store.setState({ floorplan: fp });
    } finally {
      this._isSyncing = false;
    }

    this.aiDrawActive = true;
    this.aiDrawFloorNumber = targetFloor.floorNumber;
    this.aiDrawProgress = 0.01;
    this.aiDrawLastTs = 0;
    this.aiLastHudStep = -1;
    this.aiLastHudPct = -1;
    this.aiLastCursorType = '';
    this.aiDrawSpeed = this.store.getState().designSpeed || this.aiDrawSpeed || 1;
    this.aiCursor.visible = true;

    this.renderAll();

    if (fp.viewMode === '3d') {
      this.ensureIsoEngine();
      this.isoEngine?.syncFromFloorplan(fp, {
        floorTransitionDir: this._pendingFloorTransitionDir || 0,
      });
      this._pendingFloorTransitionDir = 0;
      this.isoEngine?.setBuildProgress(0.01);
    }

    const tick = (ts) => {
      if (this.destroyed || !this.aiDrawActive) return;
      if (!this.aiDrawLastTs) this.aiDrawLastTs = ts;
      const dtS = Math.min(0.08, (ts - this.aiDrawLastTs) / 1000);
      this.aiDrawLastTs = ts;

      const speed = this.aiDrawSpeed || 1;
      this.aiDrawProgress = Math.min(1, this.aiDrawProgress + (dtS * speed) / FLOOR_DRAW_DURATION_S);

      const step =
        AI_FLOOR_STEPS.find((s) => this.aiDrawProgress >= s.startP && this.aiDrawProgress < s.endP) ||
        AI_FLOOR_STEPS[AI_FLOOR_STEPS.length - 1];

      const curFp = this.getFloorplan();
      if (curFp.viewMode === '3d' && this.isoEngine) {
        this.isoEngine.setBuildProgress(this.aiDrawProgress);
      } else {
        this.renderSvg2D();
      }

      this.updateAiCursorForProgress(this.aiDrawProgress, step, curFp);
      this.updateAiHudLightweight(step, this.aiDrawProgress);

      if (this.aiDrawProgress >= 1) {
        this.completeFloorDrawSequence(this.aiDrawFloorNumber);
        return;
      }
      this.aiDrawRaf = window.requestAnimationFrame(tick);
    };

    this.aiDrawRaf = window.requestAnimationFrame(tick);
  }

  completeFloorDrawSequence(floorNumber) {
    this.stopAiDrawingSequence({ finalize: true });

    const fp = cloneFloorplan(this.getFloorplan());
    const designedSet = new Set(Array.isArray(fp.designedFloors) ? fp.designedFloors : []);
    designedSet.add(floorNumber);
    fp.designedFloors = Array.from(designedSet).sort((a, b) => a - b);
    fp.allFloorsCompleted = fp.designedFloors.length >= fp.floors.length;

    this._isSyncing = true;
    try {
      this.store.setState({ floorplan: fp });
    } finally {
      this._isSyncing = false;
    }

    this.renderAll();

    // Find next undesigned floor sequentially from bottom to top
    const nextFloorObj = fp.floors.find((f) => !fp.designedFloors.includes(f.floorNumber));
    if (nextFloorObj) {
      this.store.addAssistantMessage(
        `Đã hoàn thành mặt bằng tầng ${floorNumber}. Bạn muốn điều chỉnh hay tiếp tục tầng ${nextFloorObj.floorNumber}?`,
        {
          actionKey: `s4-floor-done-${floorNumber}`,
          actionCta: {
            label: 'Xác nhận & tiếp tục →',
            actionType: 's4-next-floor',
            highlight: true,
          },
        }
      );
    } else {
      this.store.addAssistantMessage(
        `Đã hoàn thành mặt bằng tất cả ${fp.floors.length} tầng. Bạn có thể xem tổng thể 3D, tách lớp từng tầng hoặc chốt để sang Giai đoạn 05.`,
        {
          actionKey: 's4-all-floors-done',
          actionButtons: [
            { id: 's4-view-overview', label: 'Xem tổng thể 3D', actionType: 's4-view-overview' },
            { id: 's4-confirm-to-s5', label: 'Chốt mặt bằng & sang GĐ 05 →', actionType: 's4-confirm-to-s5', highlight: true },
          ],
        }
      );
    }

    window.dispatchEvent(
      new CustomEvent('stage4:floor-draw-complete', { detail: { floorNumber } })
    );

    if (this.store.getState().stageMode === 'designing' && typeof this.onSequenceComplete === 'function') {
      this.onSequenceComplete();
    }
  }

  stopAiDrawingSequence({ finalize = true } = {}) {
    this.aiDrawActive = false;
    this.aiDrawProgress = 1;
    if (this.aiDrawRaf !== null) {
      window.cancelAnimationFrame(this.aiDrawRaf);
      this.aiDrawRaf = null;
    }
    this.aiCursor.visible = false;
    this.aiCursor.activeTool = null;
    if (this.aiHudEl) this.aiHudEl.hidden = true;
    if (this.aiCursorEl) this.aiCursorEl.hidden = true;
    if (finalize && this.isoEngine) {
      this.isoEngine.setBuildProgress(1);
    }
  }

  /**
   * Advances to the next undesigned floor with upward 3D lift transition & 8-step AI drawing.
   */
  proceedToNextFloor() {
    const fp = this.getFloorplan();
    const designed = Array.isArray(fp.designedFloors) ? fp.designedFloors : [];
    const nextFloorObj = fp.floors.find((f) => !designed.includes(f.floorNumber));
    if (!nextFloorObj) {
      this.openOverviewMode('sheet');
      return;
    }
    this._pendingFloorTransitionDir = 1;
    this.startFloorDrawSequence(nextFloorObj.floorNumber);
  }

  /**
   * Switches to any specific floor (1..N) with smooth transition (zero reload, zero AI call).
   */
  switchToFloor(floorNumber) {
    const cur = this.getFloorplan();
    const exists = cur.floors.find((f) => f.floorNumber === floorNumber);
    if (!exists) return;

    this.stopAiDrawingSequence({ finalize: true });

    const dir =
      cur.displayScope === 'overview'
        ? 1
        : floorNumber > cur.activeFloor
          ? 1
          : floorNumber < cur.activeFloor
            ? -1
            : 0;
    this._pendingFloorTransitionDir = dir;

    const next = cloneFloorplan(cur);
    next.displayScope = 'floor';
    next.activeFloor = floorNumber;
    next.selectedItem = null;
    this.pendingSwapProposal = null;

    const designed = Array.isArray(next.designedFloors) ? next.designedFloors : [];
    if (!designed.includes(floorNumber)) {
      this.startFloorDrawSequence(floorNumber);
      return;
    }

    this._isSyncing = true;
    try {
      this.store.setState({ floorplan: next });
    } finally {
      this._isSyncing = false;
    }
    this.renderAll();
  }

  /**
   * Opens Whole-House Overview (`Tổng thể`) in All-Floors 2D CAD Sheet (default), Stacked 3D, or Exploded 3D.
   */
  openOverviewMode(subMode = 'sheet') {
    this.stopAiDrawingSequence({ finalize: true });
    const cur = this.getFloorplan();
    const prevWasOverview3D =
      cur.displayScope === 'overview' && cur.overviewMode !== 'sheet' && subMode !== 'sheet';

    const next = cloneFloorplan(cur);
    next.displayScope = 'overview';
    next.overviewMode = subMode === 'exploded' || subMode === 'stacked' ? subMode : 'sheet';
    next.selectedItem = null;
    if (next.overviewMode !== 'sheet') {
      next.viewMode = '3d';
    }
    this.pendingSwapProposal = null;

    this._isSyncing = true;
    try {
      this.store.setState({ floorplan: next });
    } finally {
      this._isSyncing = false;
    }

    // Smooth in-place Explode/Stack animation without rebuilding Three.js meshes!
    if (prevWasOverview3D && this.isoEngine) {
      this.renderTopBar(next);
      this.renderBottomBar(next);
      this.renderOverviewBar(next);
      this.isoEngine.animateOverviewExplode(next.overviewMode === 'exploded');
      return;
    }

    this.renderAll();
  }

  setSpeed(speed) {
    this.aiDrawSpeed = speed === 3 ? 3 : 1;
    this.renderTopBar(this.getFloorplan());
    if (this.aiDrawActive) {
      const step =
        AI_FLOOR_STEPS.find((s) => this.aiDrawProgress >= s.startP && this.aiDrawProgress < s.endP) ||
        AI_FLOOR_STEPS[AI_FLOOR_STEPS.length - 1];
      this.aiLastHudStep = -1;
      this.updateAiHudLightweight(step, this.aiDrawProgress);
    }
  }

  updateAiCursorForProgress(progress, step, fp) {
    const W = fp.buildingWidth || 5;
    const L = fp.buildingLength || 15;
    const floor = fp.floors.find((f) => f.floorNumber === fp.activeFloor) || fp.floors[0];
    const t = clamp((progress - step.startP) / Math.max(0.01, step.endP - step.startP), 0, 1);

    let mx = W * 0.5;
    let my = L * 0.5;
    let elevY = 0.2;
    let actionLabel = step.label;

    if (step.id === 0 || step.id === 1) {
      const p = t * 4;
      if (p < 1) { mx = W * p; my = 0; }
      else if (p < 2) { mx = W; my = L * (p - 1); }
      else if (p < 3) { mx = W * (1 - (p - 2)); my = L; }
      else { mx = 0; my = L * (1 - (p - 3)); }
      elevY = step.id === 0 ? 0.05 : 0.25;
      actionLabel = step.id === 0 ? `Khung đất ${W.toFixed(1)}×${L.toFixed(1)}m` : 'Vẽ tường bao 220mm & tường ngăn';
    } else if (step.id === 2 && floor?.rooms?.length) {
      const idx = Math.min(floor.rooms.length - 1, Math.floor(t * floor.rooms.length));
      const r = floor.rooms[idx];
      const sub = (t * floor.rooms.length) % 1;
      mx = r.x + r.w * (0.2 + 0.6 * sub);
      my = r.y + r.h * 0.5;
      elevY = 0.18;
      actionLabel = `${r.name} · ${round2(r.w * r.h)} m²`;
    } else if (step.id === 3 && floor) {
      if (t < 0.7 && floor.openings.length > 0) {
        const idx = Math.min(floor.openings.length - 1, Math.floor((t / 0.7) * floor.openings.length));
        const geom = getOpeningGeometry(floor.openings[idx], floor.walls);
        if (geom) {
          mx = geom.cx;
          my = geom.cy;
          elevY = 0.65;
          actionLabel = `Đặt ${floor.openings[idx].label || 'Cửa'}`;
        }
      } else if (floor.stairs[0]) {
        const st = floor.stairs[0];
        mx = st.x + st.w * 0.5;
        my = st.y + st.h * 0.5;
        elevY = 0.7;
        actionLabel = 'Bố trí cầu thang liên tầng';
      }
    } else if (step.id === 4 && floor?.furniture?.length) {
      const idx = Math.min(floor.furniture.length - 1, Math.floor(t * floor.furniture.length));
      const item = floor.furniture[idx];
      mx = item.x + item.w * 0.5;
      my = item.y + item.h * 0.5;
      elevY = 0.45;
      actionLabel = `Bố trí ${item.label}`;
    } else if (step.id === 5 && floor?.rooms?.length) {
      const idx = Math.min(floor.rooms.length - 1, Math.floor(t * floor.rooms.length));
      const r = floor.rooms[idx];
      mx = r.x + r.w * 0.5;
      my = r.y + r.h * 0.5;
      elevY = 0.35;
      actionLabel = `Đo ${r.name} (${round2(r.w)}×${round2(r.h)}m)`;
    } else {
      mx = W * 0.5;
      my = L * 0.5;
      elevY = 0.6;
      actionLabel = `Hoàn thiện bản vẽ Tầng ${fp.activeFloor}`;
    }

    const pt =
      fp.viewMode === '3d' && this.isoEngine
        ? this.isoEngine.projectModelPointToScreen(mx, my, elevY)
        : this.modelToStagePx(mx, my);

    this.aiCursor = {
      visible: pt.visible !== false,
      x: pt.x,
      y: pt.y,
      type: step.cursor,
      label: actionLabel,
      activeTool: step.tool,
    };

    if (this.aiCursorEl) {
      this.aiCursorEl.hidden = !this.aiCursor.visible;
      this.aiCursorEl.style.transform = `translate3d(${Math.round(this.aiCursor.x)}px, ${Math.round(this.aiCursor.y)}px, 0)`;
      if (this.aiLastCursorType !== this.aiCursor.type) {
        this.aiLastCursorType = this.aiCursor.type;
        const icon =
          this.aiCursor.type === 'crosshair'
            ? `<svg class="s4-cur-svg" viewBox="0 0 28 28"><line x1="14" y1="2" x2="14" y2="26" stroke="#0284C7" stroke-width="1.6"/><line x1="2" y1="14" x2="26" y2="14" stroke="#0284C7" stroke-width="1.6"/><rect x="11" y="11" width="6" height="6" fill="none" stroke="#181C22" stroke-width="1.3"/></svg>`
            : this.aiCursor.type === 'pen'
              ? `<svg class="s4-cur-svg" viewBox="0 0 24 24" fill="none" stroke="#0284C7" stroke-width="2"><path d="M12 19l7-7 3 3-7 7-3-3z"/><path d="M18 13l-1.5-7.5L2 2l3.5 14.5L13 18l5-5z"/></svg>`
              : `<svg class="s4-cur-svg" viewBox="0 0 24 24" fill="#0284C7" stroke="#FFFFFF" stroke-width="1.5"><path d="M4 3l14 8.5-6.2 1.8L9.6 20 4 3z"/></svg>`;
        this.aiCursorEl.innerHTML = `${icon}<span class="s4-cur-pill" data-s4-cur-pill></span>`;
      }
      const pill = this.aiCursorEl.querySelector('[data-s4-cur-pill]');
      if (pill && pill.textContent !== this.aiCursor.label) {
        pill.textContent = this.aiCursor.label;
      }
    }
  }

  updateAiHudLightweight(step, progress) {
    if (!this.aiHudEl) return;
    const pct = Math.round(progress * 100);
    const sp = this.aiDrawSpeed || 1;
    if (this.aiLastHudStep !== step.id) {
      this.aiLastHudStep = step.id;
      this.aiHudEl.hidden = false;
      this.aiHudEl.innerHTML = `
        <div class="s4-ai-hud-row">
          <span class="s4-ai-phase-tag">AI ĐANG VẼ TẦNG ${this.aiDrawFloorNumber} · BƯỚC ${step.id + 1}/${AI_FLOOR_STEPS.length}</span>
          <span class="s4-ai-phase-text">${escapeHtml(step.label)}</span>
          <span class="s4-ai-phase-pct" data-s4-hud-pct>${pct}%</span>
          <div class="s4-ai-hud-controls">
            <button type="button" class="s4-speed-btn ${sp === 1 ? 'is-active' : ''}" data-s4-speed="1">1x</button>
            <button type="button" class="s4-speed-btn ${sp === 3 ? 'is-active' : ''}" data-s4-speed="3">3x</button>
            <button type="button" class="s4-skip-btn" data-s4-skip>Bỏ qua</button>
          </div>
        </div>
        <div class="s4-ai-progress-track">
          <div class="s4-ai-progress-fill" data-s4-hud-fill style="width:${pct}%"></div>
        </div>
      `;
      this.leftToolbarEl?.querySelectorAll('[data-s4-tool]').forEach((btn) => {
        btn.classList.toggle('is-active', btn.dataset.s4Tool === step.tool);
      });
      this.aiLastHudPct = pct;
    } else if (this.aiLastHudPct !== pct) {
      this.aiLastHudPct = pct;
      const pctEl = this.aiHudEl.querySelector('[data-s4-hud-pct]');
      const fillEl = this.aiHudEl.querySelector('[data-s4-hud-fill]');
      if (pctEl) pctEl.textContent = `${pct}%`;
      if (fillEl) fillEl.style.width = `${pct}%`;
    }
  }

  /**
   * Executes a Vietnamese natural-language floor plan edit command from Stage 04 Chat.
   * Animates the AI cursor to the target component, updates ONLY affected parts, and posts concise confirmation.
   */
  applyChatCommand(promptText) {
    const fp = this.getFloorplan();
    const cmd = parseFloorplanChatCommand(promptText, fp);

    if (!cmd || !cmd.matched) {
      this.store.addAssistantMessage(
        'Mình chưa nhận diện rõ hạng mục mặt bằng cần đổi. Bạn có thể nói cụ thể như: "Đổi phòng ngủ với phòng làm việc", "Cho phòng khách rộng thêm 1 mét", "Chuyển cửa chính sang bên trái" hoặc "Bố trí lại tầng 2 thành 3 phòng ngủ".'
      );
      return;
    }

    if (fp.displayScope === 'overview' || (cmd.targetFloorNumber && cmd.targetFloorNumber !== fp.activeFloor)) {
      const switched = cloneFloorplan(fp);
      switched.displayScope = 'floor';
      if (cmd.targetFloorNumber) switched.activeFloor = cmd.targetFloorNumber;
      this.store.setState({ floorplan: switched });
      this.renderAll();
    }

    const targets =
      cmd.cursorTargets && cmd.cursorTargets.length > 0
        ? cmd.cursorTargets
        : [{ x: fp.buildingWidth * 0.5, y: fp.buildingLength * 0.5, label: 'Đang cập nhật mặt bằng' }];

    if (this.aiChatAnimTimer) window.clearTimeout(this.aiChatAnimTimer);

    const projectTarget = (t) => {
      const cur = this.getFloorplan();
      return cur.viewMode === '3d' && this.isoEngine
        ? this.isoEngine.projectModelPointToScreen(t.x, t.y, 0.4)
        : this.modelToStagePx(t.x, t.y);
    };

    const firstTarget = projectTarget(targets[0]);
    this.aiCursor = {
      visible: true,
      x: firstTarget.x,
      y: firstTarget.y,
      type: 'pen',
      label: targets[0].label || 'Đang điều chỉnh...',
      activeTool: cmd.toolId || 'select',
    };
    this.renderLeftToolbar();
    this.renderAiHudAndCursor();

    this.aiChatAnimTimer = window.setTimeout(() => {
      if (this.destroyed) return;
      const curFp = this.getFloorplan();
      const updated = cmd.apply(cloneFloorplan(curFp));
      if (updated) {
        this.commitFloorplan(updated, {
          recordUndo: true,
          markStale: true,
          label: cmd.summary,
        });
      }

      if (targets.length > 1) {
        const secondPt = projectTarget(targets[1]);
        this.aiCursor = {
          ...this.aiCursor,
          x: secondPt.x,
          y: secondPt.y,
          label: targets[1].label || 'Hoàn tất cập nhật',
        };
        this.renderAiHudAndCursor();
      }

      this.aiChatAnimTimer = window.setTimeout(() => {
        if (this.destroyed) return;
        this.aiCursor.visible = false;
        this.aiCursor.activeTool = null;
        this.renderLeftToolbar();
        this.renderAiHudAndCursor();

        const latestFp = this.getFloorplan();
        const nextUndesigned = latestFp.floors.find(
          (f) => !(latestFp.designedFloors || []).includes(f.floorNumber)
        );
        const btns = [{ id: 's4-undo-ai-edit', label: 'Hoàn tác', actionType: 's4-undo-ai-edit' }];
        if (nextUndesigned) {
          btns.push({
            id: 's4-next-floor',
            label: `Tiếp tục tầng ${nextUndesigned.floorNumber} →`,
            actionType: 's4-next-floor',
            highlight: true,
          });
        } else {
          btns.push({
            id: 's4-confirm-to-s5',
            label: 'Xác nhận & sang GĐ 05 →',
            actionType: 's4-confirm-to-s5',
            highlight: true,
          });
        }

        this.store.addAssistantMessage(cmd.summary, {
          metaLine: `✓ Đã đồng bộ bản vẽ 2D CAD & mô hình 3D`,
          actionButtons: btns,
        });
      }, 480);
    }, 520);
  }

  ensureIsoEngine() {
    if (this.isoEngine || !this.isoLayerEl) return;
    this.isoEngine = new FloorplanIso3DEngine(this.isoLayerEl, {
      onSelectItem: (item) => {
        if (this.aiDrawActive) return;
        if (item?.type === 'floor-jump' && item.floorNumber) {
          this.switchToFloor(item.floorNumber);
          return;
        }
        const next = cloneFloorplan(this.getFloorplan());
        next.selectedItem = item ? { type: item.type, id: item.id } : null;
        this._isSyncing = true;
        try {
          this.store.setState({ floorplan: next });
        } finally {
          this._isSyncing = false;
        }
        this.renderContextBar();
        this.isoEngine?.syncFromFloorplan(next);
      },
      onCameraChange: (orient) => {
        this.cubeOrientation = orient;
        this.updateViewCubeAxisHint();
      },
      onFrameProject: (proj) => {
        this.updateProjected3DLabels(proj);
      },
    });
  }

  updateViewCubeAxisHint() {
    const xyz = this.mountEl.querySelector('[data-s4-xyz]');
    if (!xyz) return;
    xyz.style.transform = `rotate(${Math.round(-this.cubeOrientation.azimuthDeg)}deg)`;
  }

  showWarning(msg, { notifyChat = false } = {}) {
    if (this.warnEl) {
      this.warnEl.textContent = msg;
      this.warnEl.hidden = false;
      if (this.validationTimer) window.clearTimeout(this.validationTimer);
      this.validationTimer = window.setTimeout(() => {
        if (this.warnEl) this.warnEl.hidden = true;
      }, 3800);
    }
    if (notifyChat && msg) {
      this.store.addAssistantMessage(`Lưu ý: ${msg}`, {
        actionKey: 's4-validation-warn',
      });
    }
  }

  // ---- Coordinate Conversions (Model Meters <-> SVG / Stage Pixels) ----
  getViewBox() {
    const fp = this.getFloorplan();
    const W = fp.buildingWidth * PX_PER_M;
    const L = fp.buildingLength * PX_PER_M;
    const padX = 110;
    const padY = 92;
    const baseW = W + padX * 2;
    const baseH = L + padY * 2;
    const vbW = baseW / this.zoom;
    const vbH = baseH / this.zoom;
    const cx = W / 2 - this.panX;
    const cy = L / 2 - this.panY;
    return { x: cx - vbW / 2, y: cy - vbH / 2, w: vbW, h: vbH, W, L };
  }

  clientToModel(clientX, clientY) {
    const rect = this.svgEl.getBoundingClientRect();
    if (!rect.width || !rect.height) return { x: 0, y: 0 };
    const vb = this.getViewBox();
    const scale = Math.min(rect.width / vb.w, rect.height / vb.h);
    const renderedW = vb.w * scale;
    const renderedH = vb.h * scale;
    const offsetX = rect.left + (rect.width - renderedW) / 2;
    const offsetY = rect.top + (rect.height - renderedH) / 2;
    const svgX = vb.x + (clientX - offsetX) / scale;
    const svgY = vb.y + (clientY - offsetY) / scale;
    return { x: svgX / PX_PER_M, y: svgY / PX_PER_M };
  }

  modelToStagePx(mx, my) {
    const rect = this.svgEl?.getBoundingClientRect();
    const stageRect = this.stageEl?.getBoundingClientRect();
    if (!rect || !stageRect || !rect.width || !rect.height) return { x: 120, y: 120 };
    const vb = this.getViewBox();
    const scale = Math.min(rect.width / vb.w, rect.height / vb.h);
    const renderedW = vb.w * scale;
    const renderedH = vb.h * scale;
    const offsetX = rect.left - stageRect.left + (rect.width - renderedW) / 2;
    const offsetY = rect.top - stageRect.top + (rect.height - renderedH) / 2;
    return {
      x: offsetX + (mx * PX_PER_M - vb.x) * scale,
      y: offsetY + (my * PX_PER_M - vb.y) * scale,
    };
  }

  // ---- Main Render Pipeline ----
  renderAll() {
    if (this.destroyed) return;
    const fp = this.getFloorplan();
    const isOverview = fp.displayScope === 'overview';
    const isSheet = isOverview && (fp.overviewMode || 'sheet') === 'sheet';
    const is3D = isOverview ? !isSheet : fp.viewMode === '3d';
    const showPip3D = !is3D && !isSheet && !isOverview && this.pip3dEnabled && !this.pip3dCollapsed;

    this.svgLayerEl.hidden = is3D || isSheet;
    this.isoLayerEl.hidden = !(is3D || showPip3D);
    this.isoLayerEl.classList.toggle('is-pip', showPip3D);
    if (this.pipHeaderEl) this.pipHeaderEl.hidden = !showPip3D;
    if (this.pipRestoreBtnEl) {
      this.pipRestoreBtnEl.hidden = is3D || isSheet || isOverview || !this.pip3dEnabled || !this.pip3dCollapsed;
    }
    if (this.labels3DEl) this.labels3DEl.hidden = !is3D;
    if (this.sheetLayerEl) this.sheetLayerEl.hidden = !isSheet;
    if (this.overviewBarEl) this.overviewBarEl.hidden = !isOverview;
    this.viewCubeEl.hidden = !is3D;
    if (this.toolbarWrapEl) this.toolbarWrapEl.hidden = isOverview;

    if (this.expandBtn) {
      this.expandBtn.classList.toggle('is-active', this.isFullscreen);
      const lbl = this.expandBtn.querySelector('span');
      if (lbl) lbl.textContent = this.isFullscreen ? 'Thu nhỏ' : 'Phóng to';
    }

    this.rootEl.querySelectorAll('[data-s4-view-mode]').forEach((btn) => {
      const modeVal = btn.dataset.s4ViewMode;
      const active = isOverview
        ? (modeVal === '2d' && isSheet) || (modeVal === '3d' && !isSheet)
        : modeVal === fp.viewMode;
      btn.classList.toggle('is-active', active);
    });

    this.renderTopBar(fp);
    this.renderOverviewBar(fp);
    this.renderLeftToolbar();
    this.renderRightNav();
    this.renderBottomBar(fp);
    this.renderLayersPopover(fp);
    this.renderLibraryStrip(fp);
    this.renderContextBar();
    this.renderSwapBar();
    this.renderNotePopover();
    this.renderAiHudAndCursor();

    if (isSheet) {
      this.renderAllFloors2DSheet(fp);
    } else if (is3D) {
      const transitionDir = this._pendingFloorTransitionDir || 0;
      this._pendingFloorTransitionDir = 0;
      this.ensureIsoEngine();
      window.requestAnimationFrame(() => {
        if (this.destroyed) return;
        this.isoEngine?.resize();
        this.isoEngine?.syncFromFloorplan(fp, { floorTransitionDir: transitionDir });
      });
    } else {
      this.renderSvg2D();
      if (showPip3D) {
        this.ensureIsoEngine();
        window.requestAnimationFrame(() => {
          if (this.destroyed) return;
          this.isoEngine?.resize();
          this.isoEngine?.syncFromFloorplan(fp, { floorTransitionDir: 0 });
        });
      }
    }
  }

  _schedulePip3DSync(fp) {
    if (this.destroyed || !this.pip3dEnabled || this.pip3dCollapsed || fp?.viewMode === '3d') return;
    this._pipPendingFp = fp;
    if (this._pipSyncRaf) return;
    this._pipSyncRaf = window.requestAnimationFrame(() => {
      this._pipSyncRaf = null;
      if (this.destroyed || !this._pipPendingFp || !this.isoEngine) return;
      this.isoEngine.syncFromFloorplan(this._pipPendingFp, { floorTransitionDir: 0 });
      this._pipPendingFp = null;
    });
  }

  renderOverviewBar(fp) {
    if (!this.overviewBarEl) return;
    const isOverview = fp.displayScope === 'overview';
    this.overviewBarEl.hidden = !isOverview;
    if (!isOverview) return;
    const curMode = fp.overviewMode || 'sheet';
    this.overviewBarEl.querySelectorAll('[data-s4-overview-mode]').forEach((btn) => {
      btn.classList.toggle('is-active', btn.dataset.s4OverviewMode === curMode);
    });
  }

  updateProjected3DLabels(proj) {
    if (!this.labels3DEl || this.labels3DEl.hidden || !proj) return;
    const fp = this.getFloorplan();
    const isOverview = fp.displayScope === 'overview';

    if (!isOverview && this.aiDrawActive && this.aiDrawProgress < 0.8) {
      if (this._labelDomKey !== 'hidden-during-draw') {
        this._labelDomKey = 'hidden-during-draw';
        this._labelNodes.clear();
        this.labels3DEl.innerHTML = '';
      }
      return;
    }

    if (isOverview) {
      const badges = proj.floorBadges || [];
      const key = `ov:${badges.map((b) => b.floorNumber).join(',')}`;
      if (this._labelDomKey !== key) {
        this._labelDomKey = key;
        this._labelNodes.clear();
        this.labels3DEl.innerHTML = badges
          .map(
            (b) => `
            <button type="button" class="s4-3d-floor-badge" data-s4-3d-floor="${b.floorNumber}">
              <strong>Tầng ${b.floorNumber}</strong>
              <span>${b.area} m² · Mở sửa</span>
            </button>
          `
          )
          .join('');
        this.labels3DEl.querySelectorAll('[data-s4-3d-floor]').forEach((el) => {
          this._labelNodes.set(`f:${el.dataset.s43dFloor}`, el);
        });
      }
      badges.forEach((b) => {
        const el = this._labelNodes.get(`f:${b.floorNumber}`);
        if (!el) return;
        el.hidden = !b.visible;
        if (b.visible) {
          el.style.transform = `translate3d(${Math.round(b.x)}px, ${Math.round(b.y)}px, 0) translate(-100%, -50%)`;
        }
      });
      return;
    }

    const labels = proj.roomLabels || [];
    const showNotes = fp.layers?.dimensions?.visible !== false;
    if (!showNotes) {
      if (this._labelDomKey !== 'muted-dims') {
        this._labelDomKey = 'muted-dims';
        this._labelNodes.clear();
        this.labels3DEl.innerHTML = '';
      }
      return;
    }

    const key = `fl:${fp.activeFloor}:${labels.map((l) => `${l.id}:${l.name}:${l.w}x${l.h}:${l.isSelected ? 1 : 0}`).join('|')}`;
    if (this._labelDomKey !== key) {
      this._labelDomKey = key;
      this._labelNodes.clear();
      this.labels3DEl.innerHTML = labels
        .map(
          (l) => `
          <button type="button" class="s4-3d-room-label ${l.isSelected ? 'is-selected' : ''}" data-s4-3d-room="${l.id}">
            <span class="s4-3d-room-name">${escapeHtml(l.name)}</span>
            <span class="s4-3d-room-dim">${l.w}×${l.h}m · ${l.area} m²</span>
          </button>
        `
        )
        .join('');
      this.labels3DEl.querySelectorAll('[data-s4-3d-room]').forEach((el) => {
        this._labelNodes.set(`r:${el.dataset.s43dRoom}`, el);
      });
    }

    labels.forEach((l) => {
      const el = this._labelNodes.get(`r:${l.id}`);
      if (!el) return;
      el.hidden = !l.visible;
      if (l.visible) {
        el.style.transform = `translate3d(${Math.round(l.x)}px, ${Math.round(l.y)}px, 0) translate(-50%, -50%)`;
      }
    });
  }

  /**
   * Renders the Whole-House All-Floors 2D Architectural Sheet (`Tổng thể -> Mặt bằng 2D tất cả tầng`)
   * in crisp white-paper architectural CAD style showing every floor 1..N side-by-side.
   */
  renderAllFloors2DSheet(fp) {
    if (!this.sheetLayerEl) return;
    const m = computeFloorplanMetrics(fp);
    const W = fp.buildingWidth || 5;
    const L = fp.buildingLength || 15;
    const Wpx = W * PX_PER_M;
    const Lpx = L * PX_PER_M;
    const padX = 76;
    const padY = 66;

    const cardsHtml = fp.floors
      .map((fl) => {
        const floorArea = round2(W * L);
        const roomNames = fl.rooms
          .filter((r) => r.kind !== 'corridor')
          .map((r) => r.name)
          .slice(0, 5)
          .join(' · ');

        const innerSvg = this.buildCadDrawingInnerSvg(fp, fl, { forExport: true, compact: true });

        return `
          <button type="button" class="s4-sheet-card" data-s4-sheet-floor="${fl.floorNumber}">
            <div class="s4-sheet-card-head">
              <strong>MẶT BẰNG TẦNG ${fl.floorNumber}</strong>
              <span>${floorArea} m² · ${fl.rooms.length} không gian</span>
            </div>
            <div class="s4-sheet-svg-wrap">
              <svg viewBox="${-padX} ${-padY} ${Wpx + padX * 2} ${Lpx + padY * 2}" xmlns="http://www.w3.org/2000/svg">
                ${innerSvg}
              </svg>
            </div>
            <div class="s4-sheet-card-foot">
              <span>${escapeHtml(roomNames || fl.name)}</span>
              <span class="s4-sheet-edit-cta">Mở sửa tầng ${fl.floorNumber} →</span>
            </div>
          </button>
        `;
      })
      .join('');

    this.sheetLayerEl.innerHTML = `
      <div class="s4-sheet-header">
        <div class="s4-sheet-title">
          <strong>Hồ sơ mặt bằng 2D CAD · ${fp.floors.length} tầng</strong>
          <span>Khu đất ${W.toFixed(1)} × ${L.toFixed(1)}m · Tổng sàn ${m.totalGFA} m² · Chọn bất kỳ tầng nào để chỉnh sửa chi tiết</span>
        </div>
      </div>
      <div class="s4-sheet-grid">${cardsHtml}</div>
    `;
  }

  renderTopBar(fp) {
    const m = computeFloorplanMetrics(fp);
    const isOverview = fp.displayScope === 'overview';
    if (this.metricsEl) {
      const activeFl = fp.floors.find((f) => f.floorNumber === fp.activeFloor) || fp.floors[0];
      const corrMm = computeCorridorClearanceMm(activeFl);
      const corrChip =
        corrMm != null
          ? `<span class="s4-metric-chip ${corrMm >= 850 ? 'is-ok' : 'is-warn'}" title="Chuẩn thông thủy hành lang ≥ 850mm"><strong>Hành lang</strong> ${corrMm}mm ${corrMm >= 850 ? '✓' : '⚠'}</span>`
          : '';
      this.metricsEl.innerHTML = `
        <span class="s4-metric-chip"><strong>${isOverview ? 'Tổng thể' : `Tầng ${m.activeFloorNumber}`}</strong> ${isOverview ? `${fp.floors.length} tầng` : `${m.activeFloorArea} m²`}</span>
        <span class="s4-metric-chip"><strong>Khu đất</strong> ${fp.buildingWidth.toFixed(1)}×${fp.buildingLength.toFixed(1)}m</span>
        <span class="s4-metric-chip"><strong>Tổng sàn</strong> ${m.totalGFA} m²</span>
        <span class="s4-metric-chip"><strong>Tường</strong> ${m.wallLengthM} m</span>
        <span class="s4-metric-chip"><strong>Cửa</strong> ${m.doorCount + m.windowCount}</span>
        ${corrChip}
      `;
    }

    if (this.syncBadgeEl) {
      const sync = this.store.getState().cadfabric?.bundle?.sync2d3d;
      if (sync) {
        const isOk = sync.ok !== false;
        const wM = Number(sync.site?.widthM ?? fp.buildingWidth ?? 0).toFixed(1).replace(/\.0$/, '');
        const dM = Number(sync.site?.depthM ?? fp.buildingLength ?? 0).toFixed(1).replace(/\.0$/, '');
        const stN = sync.storeysCount || fp.floors?.length || 1;
        this.syncBadgeEl.hidden = false;
        this.syncBadgeEl.classList.toggle('is-ok', isOk);
        this.syncBadgeEl.classList.toggle('is-warn', !isOk);
        this.syncBadgeEl.title = sync.summary || 'Thông số 2D, 3D và OpenBIM đồng bộ';
        this.syncBadgeEl.textContent = isOk
          ? `✓ 2D ↔ 3D · ${wM}×${dM}m · ${stN}T`
          : '⚠ Cần đồng bộ 2D ↔ 3D';
      } else {
        this.syncBadgeEl.hidden = true;
      }
    }

    if (this.topActionsEl) {
      if (this.aiDrawActive) {
        const sp = this.aiDrawSpeed || 1;
        this.topActionsEl.innerHTML = `
          <div class="s4-speed-group">
            <button type="button" class="s4-speed-btn ${sp === 1 ? 'is-active' : ''}" data-s4-speed="1">1x</button>
            <button type="button" class="s4-speed-btn ${sp === 3 ? 'is-active' : ''}" data-s4-speed="3">3x</button>
            <button type="button" class="s4-skip-btn" data-s4-skip>Bỏ qua</button>
          </div>
        `;
      } else {
        const designed = Array.isArray(fp.designedFloors) ? fp.designedFloors : [];
        const nextUndesigned = fp.floors.find((f) => !designed.includes(f.floorNumber));
        if (nextUndesigned && !isOverview) {
          this.topActionsEl.innerHTML = `
            <button type="button" class="s4-confirm-btn" data-s4-next-floor-btn>
              Tiếp tục Tầng ${nextUndesigned.floorNumber} →
            </button>
          `;
        } else {
          this.topActionsEl.innerHTML = `
            <button type="button" class="s4-confirm-btn" data-s4-confirm-s5>
              Chốt mặt bằng → GĐ 05
            </button>
          `;
        }
      }
    }
  }

  renderLeftToolbar() {
    const fp = this.getFloorplan();
    const activeId = this.aiDrawActive ? this.aiCursor.activeTool : fp.activeTool || 'select';
    this.leftToolbarEl.innerHTML = CAD_TOOLS.map((tool) => {
      const isAct = tool.id === activeId || (tool.id === 'layers' && this.layersPanelOpen);
      return `
        <button
          type="button"
          class="s4-tool-btn ${isAct ? 'is-active' : ''}"
          data-s4-tool="${tool.id}"
          title="${escapeHtml(tool.label)}"
          aria-label="${escapeHtml(tool.label)}"
        >
          ${toolIconSvg(tool.icon)}
          <span class="s4-tool-lbl">${escapeHtml(tool.short || tool.label)}</span>
        </button>
      `;
    }).join('');
  }

  renderRightNav() {
    const st = this.store.getState();
    const canUndo = (st.undoStack?.length || 0) > 0;
    const canRedo = (st.redoStack?.length || 0) > 0;

    const btns = [
      { id: 'undo', icon: 'undo', tip: 'Hoàn tác (Undo)', disabled: !canUndo },
      { id: 'redo', icon: 'redo', tip: 'Làm lại (Redo)', disabled: !canRedo },
      { id: 'zoom-in', icon: 'zoomIn', tip: 'Phóng to' },
      { id: 'zoom-out', icon: 'zoomOut', tip: 'Thu nhỏ' },
      { id: 'rotate', icon: 'rotate', tip: 'Xoay bản vẽ 90°' },
      { id: 'fit', icon: 'fit', tip: 'Vừa khung màn hình' },
    ];

    this.rightNavEl.innerHTML = btns
      .map(
        (b) => `
        <button
          type="button"
          class="s4-nav-btn ${b.active ? 'is-active' : ''}"
          data-s4-nav="${b.id}"
          title="${escapeHtml(b.tip)}"
          aria-label="${escapeHtml(b.tip)}"
          ${b.disabled ? 'disabled' : ''}
        >
          ${toolIconSvg(b.icon)}
        </button>
      `
      )
      .join('');
  }

  renderBottomBar(fp) {
    const isOverview = fp.displayScope === 'overview';
    const designed = Array.isArray(fp.designedFloors) ? fp.designedFloors : [];

    // Horizontal floor selector: Tổng thể | Tầng 1 | Tầng 2 | Tầng 3... | +
    if (this.floorPillsEl) {
      this.floorPillsEl.innerHTML = `
        <button
          type="button"
          class="s4-floor-pill s4-overview-pill ${isOverview ? 'is-active' : ''}"
          data-s4-overview-tab
          role="tab"
          aria-selected="${isOverview ? 'true' : 'false'}"
        >
          Tổng thể
        </button>
        ${fp.floors
          .map((fl) => {
            const isAct = !isOverview && fl.floorNumber === fp.activeFloor;
            const isDone = designed.includes(fl.floorNumber);
            return `
              <button
                type="button"
                class="s4-floor-pill ${isAct ? 'is-active' : ''} ${isDone ? 'is-done' : ''}"
                data-s4-floor="${fl.floorNumber}"
                role="tab"
                aria-selected="${isAct ? 'true' : 'false'}"
              >
                <span class="s4-floor-dot"></span>
                <span>Tầng ${fl.floorNumber}</span>
              </button>
            `;
          })
          .join('')}
        <button type="button" class="s4-floor-add" data-s4-add-floor title="Đề xuất thêm tầng mới">+</button>
      `;
    }

    // Geometry Integrity Validation Badge
    if (this.integrityBtn) {
      const validation = validateFloorplanIntegrity(fp);
      this.lastValidation = validation;
      this.integrityBtn.classList.toggle('is-ok', validation.valid);
      this.integrityBtn.classList.toggle('is-warn', !validation.valid);
      this.integrityBtn.innerHTML = validation.valid
        ? `<span>✓ Hợp lệ kỹ thuật</span>`
        : `<span>⚠ ${validation.issues.length} cảnh báo hình học</span>`;
    }

    if (this.underlayBtn) {
      this.underlayBtn.classList.toggle('is-active', Boolean(fp.showUnderlay));
      this.underlayBtn.disabled = isOverview || fp.activeFloor <= 1;
    }
  }

  renderLayersPopover(fp) {
    if (!this.layersPopEl) return;
    this.layersPopEl.hidden = !this.layersPanelOpen;
    if (!this.layersPanelOpen) return;

    this.layersPopEl.innerHTML = `
      <div class="s4-layers-head">
        <span>Quản lý lớp bản vẽ CAD</span>
        <button type="button" class="s4-mini-close" data-s4-close-layers>×</button>
      </div>
      <div class="s4-layers-list">
        ${FLOORPLAN_LAYERS_META.map((meta) => {
          const lState = fp.layers?.[meta.id] || { visible: true, locked: false };
          return `
            <div class="s4-layer-row">
              <span class="s4-layer-name ${!lState.visible ? 'is-muted' : ''}">${escapeHtml(meta.label)}</span>
              <div class="s4-layer-actions">
                <button type="button" class="s4-layer-icon-btn ${lState.visible ? 'is-on' : ''}" data-s4-layer-vis="${meta.id}" title="${lState.visible ? 'Ẩn lớp' : 'Hiện lớp'}">
                  ${toolIconSvg(lState.visible ? 'eye' : 'eyeOff')}
                </button>
                <button type="button" class="s4-layer-icon-btn ${lState.locked ? 'is-locked' : ''}" data-s4-layer-lock="${meta.id}" title="${lState.locked ? 'Mở khóa lớp' : 'Khóa lớp'}">
                  ${toolIconSvg(lState.locked ? 'lock' : 'unlock')}
                </button>
              </div>
            </div>
          `;
        }).join('')}
      </div>
    `;
  }

  renderLibraryStrip(fp) {
    if (!this.libraryStripEl) return;
    const tool = fp.activeTool;
    const libraryMap = {
      door: { title: 'Cửa đi (Kéo thả hoặc nhấn lên tường)', items: DOOR_VARIANTS },
      window: { title: 'Cửa sổ (Kéo thả hoặc nhấn lên tường)', items: WINDOW_VARIANTS },
      stair: { title: 'Cầu thang (Kéo thả vào mặt bằng)', items: STAIR_VARIANTS },
      furniture: { title: 'Nội thất CAD (Kéo thả vào phòng)', items: FURNITURE_VARIANTS },
    };

    const config = libraryMap[tool];
    if (!config || this.aiDrawActive || fp.displayScope === 'overview') {
      this.libraryStripEl.hidden = true;
      return;
    }

    const activeVar = fp.activeLibraryVariant || config.items[0].id;
    this.libraryStripEl.hidden = false;
    this.libraryStripEl.innerHTML = `
      <span class="s4-lib-title">${escapeHtml(config.title)}</span>
      <div class="s4-lib-cards">
        ${config.items
          .map(
            (item) => `
          <button
            type="button"
            class="s4-lib-card ${activeVar === item.id ? 'is-active' : ''}"
            draggable="true"
            data-s4-lib-cat="${tool}"
            data-s4-lib-var="${item.id}"
          >
            <span class="s4-lib-thumb">${libraryThumbSvg(tool, item.id)}</span>
            <span class="s4-lib-label">${escapeHtml(item.label)}</span>
          </button>
        `
          )
          .join('')}
      </div>
    `;
  }

  renderContextBar() {
    if (!this.contextBarEl) return;
    const fp = this.getFloorplan();
    const sel = fp.selectedItem;
    if (!sel || this.aiDrawActive || fp.displayScope === 'overview') {
      this.contextBarEl.hidden = true;
      return;
    }

    const floor = fp.floors.find((f) => f.floorNumber === fp.activeFloor) || fp.floors[0];
    let title = '';
    let fieldsHtml = '';
    let actionsHtml = '';

    if (sel.type === 'room') {
      const r = floor.rooms.find((x) => x.id === sel.id);
      if (!r) { this.contextBarEl.hidden = true; return; }
      title = `Phòng · ${round2(r.w * r.h)} m²`;
      fieldsHtml = `
        <label class="s4-ctx-field">
          <span>Tên</span>
          <input type="text" class="s4-ctx-input" data-s4-ctx-room-name="${r.id}" value="${escapeHtml(r.name)}" maxlength="28" />
        </label>
        <label class="s4-ctx-field">
          <span>Loại</span>
          <select class="s4-ctx-select" data-s4-ctx-room-kind="${r.id}">
            ${ROOM_KINDS.map((k) => `<option value="${k.id}" ${k.id === r.kind ? 'selected' : ''}>${escapeHtml(k.label)}</option>`).join('')}
          </select>
        </label>
        <label class="s4-ctx-field">
          <span>Rộng (m)</span>
          <input type="number" step="0.1" min="1" max="${fp.buildingWidth}" class="s4-ctx-num" data-s4-ctx-room-w="${r.id}" value="${round2(r.w)}" />
        </label>
        <label class="s4-ctx-field">
          <span>Dài (m)</span>
          <input type="number" step="0.1" min="1" max="${fp.buildingLength}" class="s4-ctx-num" data-s4-ctx-room-h="${r.id}" value="${round2(r.h)}" />
        </label>
      `;
      actionsHtml = `
        <button type="button" class="s4-ctx-btn" data-s4-ctx="rotate-room">Xoay nội thất</button>
        <button type="button" class="s4-ctx-btn" data-s4-ctx="duplicate">Tách đôi</button>
        <button type="button" class="s4-ctx-btn is-danger" data-s4-ctx="delete">Xóa</button>
      `;
    } else if (sel.type === 'opening') {
      const op = floor.openings.find((x) => x.id === sel.id);
      const geom = op ? getOpeningGeometry(op, floor.walls) : null;
      if (!op || !geom) { this.contextBarEl.hidden = true; return; }
      title = op.label || (op.kind === 'door' ? 'Cửa đi' : 'Cửa sổ');
      fieldsHtml = `
        <label class="s4-ctx-field">
          <span>Rộng (m)</span>
          <input type="number" step="0.1" min="0.6" max="3.6" class="s4-ctx-num" data-s4-ctx-opening-w="${op.id}" value="${op.width.toFixed(2)}" />
        </label>
      `;
      actionsHtml = `
        ${op.kind === 'door' ? `<button type="button" class="s4-ctx-btn" data-s4-ctx="flip-opening">Đảo chiều</button>` : ''}
        <button type="button" class="s4-ctx-btn" data-s4-ctx="cycle-variant">Đổi mẫu</button>
        <button type="button" class="s4-ctx-btn" data-s4-ctx="duplicate">Nhân đôi</button>
        <button type="button" class="s4-ctx-btn is-danger" data-s4-ctx="delete">Xóa</button>
      `;
    } else if (sel.type === 'furniture') {
      const item = floor.furniture.find((x) => x.id === sel.id);
      if (!item) { this.contextBarEl.hidden = true; return; }
      title = item.label;
      fieldsHtml = `
        <label class="s4-ctx-field">
          <span>Rộng (m)</span>
          <input type="number" step="0.1" min="0.4" max="3.6" class="s4-ctx-num" data-s4-ctx-furn-w="${item.id}" value="${round2(item.w)}" />
        </label>
        <label class="s4-ctx-field">
          <span>Dài (m)</span>
          <input type="number" step="0.1" min="0.4" max="3.2" class="s4-ctx-num" data-s4-ctx-furn-h="${item.id}" value="${round2(item.h)}" />
        </label>
      `;
      actionsHtml = `
        <button type="button" class="s4-ctx-btn" data-s4-ctx="rotate-item">Xoay 90°</button>
        <button type="button" class="s4-ctx-btn" data-s4-ctx="duplicate">Nhân đôi</button>
        <button type="button" class="s4-ctx-btn is-danger" data-s4-ctx="delete">Xóa</button>
      `;
    } else if (sel.type === 'stair') {
      const st = floor.stairs.find((x) => x.id === sel.id);
      if (!st) { this.contextBarEl.hidden = true; return; }
      title = `${st.label} · ${round2(st.w)}×${round2(st.h)}m`;
      actionsHtml = `
        <button type="button" class="s4-ctx-btn" data-s4-ctx="cycle-stair">Đổi kiểu</button>
        <button type="button" class="s4-ctx-btn" data-s4-ctx="rotate-stair">Xoay 90°</button>
        <button type="button" class="s4-ctx-btn" data-s4-ctx="toggle-stair-lock">${st.locked ? 'Mở khóa tầng' : 'Khóa đồng trục'}</button>
      `;
    } else if (sel.type === 'wall') {
      const w = floor.walls.find((x) => x.id === sel.id);
      if (!w) { this.contextBarEl.hidden = true; return; }
      const len = round2(Math.hypot(w.x2 - w.x1, w.y2 - w.y1));
      title = `${w.isExterior ? 'Tường bao' : 'Tường ngăn'} · Dài ${len}m · Dày ${Math.round(w.thickness * 1000)}mm`;
      actionsHtml = `
        <button type="button" class="s4-ctx-btn" data-s4-ctx="toggle-wall-thick">Đổi dày 110/220mm</button>
        ${!w.isExterior ? `<button type="button" class="s4-ctx-btn is-danger" data-s4-ctx="delete">Xóa tường</button>` : ''}
      `;
    } else if (sel.type === 'note') {
      const item = floor.notes.find((x) => x.id === sel.id);
      if (!item) { this.contextBarEl.hidden = true; return; }
      title = 'Ghi chú';
      fieldsHtml = `
        <input type="text" class="s4-ctx-input s4-ctx-note-edit" data-s4-ctx-note-text="${item.id}" value="${escapeHtml(item.text)}" maxlength="48" />
      `;
      actionsHtml = `<button type="button" class="s4-ctx-btn is-danger" data-s4-ctx="delete">Xóa</button>`;
    } else if (sel.type === 'dimension') {
      const item = floor.dimensions.find((x) => x.id === sel.id);
      if (!item) { this.contextBarEl.hidden = true; return; }
      const dist = round2(Math.hypot(item.x2 - item.x1, item.y2 - item.y1));
      title = `Đường đo kích thước · ${dist} m`;
      actionsHtml = `<button type="button" class="s4-ctx-btn is-danger" data-s4-ctx="delete">Xóa</button>`;
    } else {
      this.contextBarEl.hidden = true;
      return;
    }

    this.contextBarEl.hidden = false;
    this.contextBarEl.innerHTML = `
      <span class="s4-ctx-title">${escapeHtml(title)}</span>
      ${fieldsHtml ? `<div class="s4-ctx-fields">${fieldsHtml}</div>` : ''}
      <div class="s4-ctx-actions">${actionsHtml}</div>
    `;
  }

  renderSwapBar() {
    if (!this.swapBarEl) return;
    if (!this.pendingSwapProposal) {
      this.swapBarEl.hidden = true;
      return;
    }
    const p = this.pendingSwapProposal;
    this.swapBarEl.hidden = false;
    this.swapBarEl.innerHTML = `
      <span>Đề xuất hoán đổi vị trí <strong>${escapeHtml(p.roomAName)}</strong> ↔ <strong>${escapeHtml(p.roomBName)}</strong>?</span>
      <div class="s4-swap-actions">
        <button type="button" class="s4-ctx-btn is-primary" data-s4-confirm-swap>Áp dụng</button>
        <button type="button" class="s4-ctx-btn" data-s4-cancel-swap>Hủy</button>
      </div>
    `;
  }

  renderNotePopover() {
    if (!this.notePopEl) return;
    if (!this.pendingNoteInput) {
      this.notePopEl.hidden = true;
      return;
    }
    const pt = this.modelToStagePx(this.pendingNoteInput.x, this.pendingNoteInput.y);
    this.notePopEl.hidden = false;
    this.notePopEl.style.left = `${clamp(pt.x, 120, Math.max(160, this.stageEl.clientWidth - 150))}px`;
    this.notePopEl.style.top = `${clamp(pt.y, 50, Math.max(80, this.stageEl.clientHeight - 80))}px`;
    this.notePopEl.innerHTML = `
      <form class="s4-note-form" data-s4-note-form>
        <input type="text" class="s4-note-input" data-s4-note-field placeholder="Nhập ghi chú bản vẽ..." maxlength="48" required />
        <button type="submit" class="s4-ctx-btn is-primary">Lưu</button>
        <button type="button" class="s4-ctx-btn" data-s4-note-cancel>Hủy</button>
      </form>
    `;
    window.requestAnimationFrame(() => {
      this.notePopEl.querySelector('[data-s4-note-field]')?.focus();
    });
  }

  renderAiHudAndCursor(stepObj = null) {
    if (this.aiHudEl) {
      if (!this.aiDrawActive) {
        this.aiHudEl.hidden = true;
      } else {
        const step =
          stepObj ||
          AI_FLOOR_STEPS.find((s) => this.aiDrawProgress >= s.startP && this.aiDrawProgress < s.endP) ||
          AI_FLOOR_STEPS[AI_FLOOR_STEPS.length - 1];
        this.aiLastHudStep = -1;
        this.updateAiHudLightweight(step, this.aiDrawProgress);
      }
    }

    if (this.aiCursorEl) {
      if (!this.aiCursor.visible) {
        this.aiCursorEl.hidden = true;
      } else {
        this.aiCursorEl.hidden = false;
        this.aiCursorEl.style.transform = `translate3d(${Math.round(this.aiCursor.x)}px, ${Math.round(this.aiCursor.y)}px, 0)`;
        const icon =
          this.aiCursor.type === 'crosshair'
            ? `<svg class="s4-cur-svg" viewBox="0 0 28 28"><line x1="14" y1="2" x2="14" y2="26" stroke="#0284C7" stroke-width="1.6"/><line x1="2" y1="14" x2="26" y2="14" stroke="#0284C7" stroke-width="1.6"/><rect x="11" y="11" width="6" height="6" fill="none" stroke="#181C22" stroke-width="1.3"/></svg>`
            : this.aiCursor.type === 'pen'
              ? `<svg class="s4-cur-svg" viewBox="0 0 24 24" fill="none" stroke="#0284C7" stroke-width="2"><path d="M12 19l7-7 3 3-7 7-3-3z"/><path d="M18 13l-1.5-7.5L2 2l3.5 14.5L13 18l5-5z"/></svg>`
              : `<svg class="s4-cur-svg" viewBox="0 0 24 24" fill="#0284C7" stroke="#FFFFFF" stroke-width="1.5"><path d="M4 3l14 8.5-6.2 1.8L9.6 20 4 3z"/></svg>`;
        this.aiCursorEl.innerHTML = `
          ${icon}
          ${this.aiCursor.label ? `<span class="s4-cur-pill" data-s4-cur-pill>${escapeHtml(this.aiCursor.label)}</span>` : ''}
        `;
      }
    }
  }

  // ---- 2D Architectural White-Paper CAD SVG Rendering ----
  buildCadDrawingInnerSvg(fp, floor, { forExport = false, compact = false } = {}) {
    const Wpx = fp.buildingWidth * PX_PER_M;
    const Lpx = fp.buildingLength * PX_PER_M;
    const layers = fp.layers || {};
    const sel = forExport ? null : fp.selectedItem;
    const uid = forExport ? `exp-f${floor.floorNumber}` : 'live';

    // 7-step progressive AI CAD reveal synced cleanly with AI_FLOOR_STEPS (0..1)
    const p = !forExport && this.aiDrawActive ? this.aiDrawProgress : 1;
    const showWalls = p >= 0.14;
    const wallRatio = p >= 0.30 ? 1 : clamp((p - 0.14) / 0.16, 0, 1);
    const showRooms = p >= 0.30;
    const roomRevealCount =
      p >= 0.48
        ? floor.rooms.length
        : Math.ceil(clamp((p - 0.30) / 0.18, 0, 1) * floor.rooms.length);
    const showOpenings = p >= 0.48;
    const openingRevealCount =
      p >= 0.64
        ? floor.openings.length
        : Math.ceil(clamp((p - 0.48) / 0.16, 0, 1) * floor.openings.length);
    const showStairs = p >= 0.48;
    const showFurniture = p >= 0.64;
    const furnRevealCount =
      p >= 0.80
        ? floor.furniture.length
        : Math.ceil(clamp((p - 0.64) / 0.16, 0, 1) * floor.furniture.length);
    const plantCountTotal = Array.isArray(floor.plants) ? floor.plants.length : 0;
    const plantRevealCount =
      p >= 0.80
        ? plantCountTotal
        : Math.ceil(clamp((p - 0.64) / 0.16, 0, 1) * plantCountTotal);
    const stairRevealCount =
      p >= 0.64
        ? floor.stairs.length
        : Math.ceil(clamp((p - 0.48) / 0.16, 0, 1) * floor.stairs.length);
    const showDetailedDims = p >= 0.80;
    const showNotes = p >= 0.90;

    const parts = [];

    parts.push(`
      <defs>
        <pattern id="s4-tile-${uid}" width="12" height="12" patternUnits="userSpaceOnUse">
          <path d="M 12 0 L 0 0 0 12" fill="none" stroke="#E2E8F0" stroke-width="0.6"/>
        </pattern>
        <pattern id="s4-shaft-${uid}" width="7" height="7" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
          <line x1="0" y1="0" x2="0" y2="7" stroke="#94A3B8" stroke-width="1.1"/>
        </pattern>
      </defs>
    `);

    // Building footprint white drafting paper sheet
    parts.push(`
      <rect
        x="0" y="0" width="${Wpx}" height="${Lpx}"
        fill="#FFFFFF"
        stroke="#CBD5E1"
        stroke-width="1"
        data-s4-bg="1"
      />
    `);

    // Site Boundary & Architectural Structural Grid Axes (A, B / 1, 2)
    if (layers.boundary?.visible !== false) {
      const boundDash =
        p < 0.14
          ? `stroke-dasharray="${Math.round(clamp(p / 0.14, 0.05, 1) * (Wpx + Lpx) * 2)} 3000"`
          : '';
      parts.push(`
        <rect
          x="-5" y="-5" width="${Wpx + 10}" height="${Lpx + 10}"
          fill="none"
          stroke="#94A3B8"
          stroke-width="0.9"
          stroke-dasharray="7 4"
        />
        <rect
          x="0" y="0" width="${Wpx}" height="${Lpx}"
          fill="none"
          stroke="#334155"
          stroke-width="1.2"
          ${boundDash}
        />
      `);
      if (!compact) {
        parts.push(`
          <g class="s4-axis-bubbles">
            <line x1="0" y1="-34" x2="0" y2="${Lpx + 18}" stroke="#CBD5E1" stroke-dasharray="5 3" stroke-width="0.8"/>
            <line x1="${Wpx}" y1="-34" x2="${Wpx}" y2="${Lpx + 18}" stroke="#CBD5E1" stroke-dasharray="5 3" stroke-width="0.8"/>
            <circle cx="0" cy="-46" r="10" fill="#FFFFFF" stroke="#334155" stroke-width="1.1"/>
            <text x="0" y="-42.5" text-anchor="middle" fill="#111827" font-size="9.5" font-weight="700">A</text>
            <circle cx="${Wpx}" cy="-46" r="10" fill="#FFFFFF" stroke="#334155" stroke-width="1.1"/>
            <text x="${Wpx}" y="-42.5" text-anchor="middle" fill="#111827" font-size="9.5" font-weight="700">B</text>
            <circle cx="-46" cy="0" r="10" fill="#FFFFFF" stroke="#334155" stroke-width="1.1"/>
            <text x="-46" y="3.5" text-anchor="middle" fill="#111827" font-size="9.5" font-weight="700">1</text>
            <circle cx="-46" cy="${Lpx}" r="10" fill="#FFFFFF" stroke="#334155" stroke-width="1.1"/>
            <text x="-46" y="${Lpx + 3.5}" text-anchor="middle" fill="#111827" font-size="9.5" font-weight="700">2</text>
          </g>
        `);
      }
    }

    // Optional Lower-Floor Underlay Reference (Interactive only)
    if (!forExport && fp.showUnderlay && floor.floorNumber > 1) {
      const lower = fp.floors.find((f) => f.floorNumber === floor.floorNumber - 1);
      if (lower) {
        parts.push(`<g class="s4-underlay-group" opacity="0.28" pointer-events="none">`);
        lower.walls.forEach((w) => {
          parts.push(
            `<line x1="${w.x1 * PX_PER_M}" y1="${w.y1 * PX_PER_M}" x2="${w.x2 * PX_PER_M}" y2="${w.y2 * PX_PER_M}" stroke="#0284C7" stroke-width="${Math.max(1.8, w.thickness * PX_PER_M * 0.65)}" stroke-dasharray="4 3"/>`
          );
        });
        lower.stairs.forEach((st) => {
          parts.push(
            `<rect x="${st.x * PX_PER_M}" y="${st.y * PX_PER_M}" width="${st.w * PX_PER_M}" height="${st.h * PX_PER_M}" fill="none" stroke="#0284C7" stroke-width="1.3" stroke-dasharray="4 3"/>`
          );
        });
        parts.push(`</g>`);
      }
    }

    // 1. Rooms Surface Fills (drawn first beneath furniture & walls)
    if (layers.overall?.visible !== false && showRooms) {
      floor.rooms.slice(0, roomRevealCount).forEach((r) => {
        const meta = getRoomKindMeta(r.kind);
        const isSel = sel?.type === 'room' && sel?.id === r.id;
        const rx = r.x * PX_PER_M;
        const ry = r.y * PX_PER_M;
        const rw = r.w * PX_PER_M;
        const rh = r.h * PX_PER_M;

        const baseFill = isSel
          ? 'rgba(14, 165, 233, 0.12)'
          : r.kind === 'wc'
            ? `url(#s4-tile-${uid})`
            : meta.fill || '#FFFFFF';

        parts.push(`
          <g class="s4-room-node ${isSel ? 'is-selected' : ''}" data-s4-item-type="room" data-s4-item-id="${r.id}">
            <rect
              x="${rx}" y="${ry}" width="${rw}" height="${rh}"
              fill="${baseFill}"
              stroke="${isSel ? '#0284C7' : '#CBD5E1'}"
              stroke-width="${isSel ? 2.2 : 0.7}"
            />
          </g>
        `);
      });
    }

    // 1b. Multi-volume Architectural Zones (pool, pergola, veranda, wing) & Structural Columns
    if (layers.overall?.visible !== false && showRooms && Array.isArray(floor.architecturalZones)) {
      floor.architecturalZones.forEach((z) => {
        const zx = z.x * PX_PER_M;
        const zy = z.y * PX_PER_M;
        const zw = z.w * PX_PER_M;
        const zh = z.h * PX_PER_M;
        const isWater = z.kind === 'water';
        parts.push(`
          <g class="s4-arch-zone" pointer-events="none">
            <rect x="${zx}" y="${zy}" width="${zw}" height="${zh}"
              fill="${isWater ? 'rgba(29, 181, 204, 0.16)' : 'rgba(244, 217, 174, 0.10)'}"
              stroke="${isWater ? '#0284C7' : '#B45309'}" stroke-dasharray="4 3" stroke-width="1.1" />
            <text x="${zx + zw * 0.5}" y="${zy + zh * 0.5 + 3}" text-anchor="middle"
              fill="${isWater ? '#0369A1' : '#78350F'}" font-size="8.5" font-weight="600">${escapeHtml(z.label || '')}</text>
          </g>
        `);
      });
    }
    if (layers.overall?.visible !== false && showWalls && Array.isArray(floor.structuralColumns)) {
      const colRevealCount =
        wallRatio >= 1
          ? floor.structuralColumns.length
          : Math.ceil(wallRatio * floor.structuralColumns.length);
      floor.structuralColumns.slice(0, colRevealCount).forEach(([cx, cy]) => {
        const px = cx * PX_PER_M;
        const py = cy * PX_PER_M;
        parts.push(`<rect x="${px - 3.5}" y="${py - 3.5}" width="7" height="7" fill="#1E293B" pointer-events="none" />`);
      });
    }

    // 2. Skylights (`Giếng trời`) Layer
    if (layers.overall?.visible !== false && showRooms && Array.isArray(floor.skylights)) {
      floor.skylights.forEach((sk) => {
        parts.push(this.renderSvgSkylight(sk));
      });
    }

    // 3. Greenery / Architectural Planters (`Cây xanh nhẹ`) Layer
    if (layers.furniture?.visible !== false && showFurniture && Array.isArray(floor.plants)) {
      floor.plants.slice(0, plantRevealCount).forEach((pl) => {
        parts.push(this.renderSvgPlant(pl));
      });
    }

    // 4. Thin-Line CAD Furniture Layer
    if (layers.furniture?.visible !== false && showFurniture) {
      floor.furniture.slice(0, furnRevealCount).forEach((item) => {
        parts.push(this.renderSvgFurniture(item, sel?.type === 'furniture' && sel?.id === item.id, floor));
      });
    }

    // 5. Stairs Layer
    if (layers.stairs?.visible !== false && showStairs) {
      floor.stairs.slice(0, stairRevealCount).forEach((st) => {
        parts.push(this.renderSvgStair(st, sel?.type === 'stair' && sel?.id === st.id));
      });
    }

    // 6. Technical Shafts Layer
    if (layers.shafts?.visible !== false && showStairs) {
      floor.shafts.forEach((sh) => {
        const sx = sh.x * PX_PER_M;
        const sy = sh.y * PX_PER_M;
        const sw = sh.w * PX_PER_M;
        const shPx = sh.h * PX_PER_M;
        parts.push(`
          <g data-s4-item-type="shaft" data-s4-item-id="${sh.id}">
            <rect x="${sx}" y="${sy}" width="${sw}" height="${shPx}" fill="url(#s4-shaft-${uid})" stroke="#475569" stroke-width="1.1"/>
            <line x1="${sx}" y1="${sy}" x2="${sx + sw}" y2="${sy + shPx}" stroke="#64748B" stroke-width="0.7"/>
            <line x1="${sx + sw}" y1="${sy}" x2="${sx}" y2="${sy + shPx}" stroke="#64748B" stroke-width="0.7"/>
            <text x="${sx + sw / 2}" y="${sy + shPx / 2 + 2.8}" text-anchor="middle" fill="#1E293B" font-size="7.5" font-weight="700" pointer-events="none">KT</text>
          </g>
        `);
      });
    }

    // 7. Solid Architectural Walls Layer (Black Exterior 220mm / Dark-Gray Interior 110mm)
    if (layers.walls?.visible !== false && showWalls) {
      const orderedWalls = [
        ...floor.walls.filter((w) => w.isExterior),
        ...floor.walls.filter((w) => !w.isExterior),
      ];
      const wCount = Math.max(1, orderedWalls.length);
      const wSpan = wCount <= 1 ? 1.0 : Math.min(0.42, Math.max(0.16, 2.2 / wCount));
      orderedWalls.forEach((w, idx) => {
        let localT = 1;
        if (wallRatio < 1) {
          const startAt = wCount <= 1 ? 0 : (idx / (wCount - 1)) * (1 - wSpan);
          localT = clamp((wallRatio - startAt) / wSpan, 0, 1);
          if (localT <= 0.001) return;
        }
        const isSel = sel?.type === 'wall' && sel?.id === w.id;
        const x1 = w.x1 * PX_PER_M;
        const y1 = w.y1 * PX_PER_M;
        let x2 = w.x2 * PX_PER_M;
        let y2 = w.y2 * PX_PER_M;
        if (localT < 1) {
          x2 = x1 + (x2 - x1) * localT;
          y2 = y1 + (y2 - y1) * localT;
        }
        const strokeW = Math.max(3.6, w.thickness * PX_PER_M);
        const wallColor = isSel ? '#0284C7' : w.isExterior ? '#181C22' : '#374151';
        parts.push(`
          <g class="s4-wall-node ${isSel ? 'is-selected' : ''}" data-s4-item-type="wall" data-s4-item-id="${w.id}">
            <line x1="${x1}" y1="${y1}" x2="${x2}" y2="${y2}" stroke="${wallColor}" stroke-width="${strokeW}" stroke-linecap="square"/>
          </g>
        `);
      });
    }

    // 8. Doors & Windows Layer (Clean White Wall Break + CAD Symbols)
    if (layers.openings?.visible !== false && showOpenings) {
      floor.openings.slice(0, openingRevealCount).forEach((op) => {
        parts.push(this.renderSvgOpening(op, floor.walls, sel?.type === 'opening' && sel?.id === op.id));
      });
    }

    // 9. Crisp Architectural Room Labels & Geometry-Computed Areas (Drawn ABOVE furniture/walls for maximum readability, ZERO glow)
    if (layers.overall?.visible !== false && showRooms) {
      floor.rooms.slice(0, roomRevealCount).forEach((r) => {
        const isSel = sel?.type === 'room' && sel?.id === r.id;
        const rx = r.x * PX_PER_M;
        const ry = r.y * PX_PER_M;
        const rw = r.w * PX_PER_M;
        const rh = r.h * PX_PER_M;
        const cx = rx + rw / 2;
        const cy = ry + rh / 2;
        const area = round2(r.w * r.h);
        const nameFs = rw < 78 ? 8.8 : compact ? 9.5 : 10.8;
        const subFs = rw < 78 ? 7.6 : compact ? 8.2 : 9.0;
        const pillW = Math.min(rw - 8, Math.max(66, r.name.length * (nameFs * 0.58) + 18));
        const pillH = showDetailedDims ? 26 : 16;

        parts.push(`
          <g class="s4-room-label-badge" pointer-events="none">
            <rect
              x="${cx - pillW / 2}"
              y="${cy - pillH / 2}"
              width="${pillW}"
              height="${pillH}"
              rx="2"
              fill="rgba(255, 255, 255, 0.86)"
            />
            <text
              x="${cx}"
              y="${showDetailedDims ? cy - 2.5 : cy + 3}"
              text-anchor="middle"
              fill="${isSel ? '#0369A1' : '#111827'}"
              font-size="${nameFs}"
              font-weight="700"
            >${escapeHtml(r.name)}</text>
            ${
              showDetailedDims
                ? `<text
                    x="${cx}"
                    y="${cy + 9.2}"
                    text-anchor="middle"
                    fill="${isSel ? '#0284C7' : '#475569'}"
                    font-size="${subFs}"
                    font-weight="600"
                  >${round2(r.w)}×${round2(r.h)}m · ${area} m²</text>`
                : ''
            }
          </g>
        `);
      });
    }

    // 10. Architectural Dimensions Layer (Overall Width/Length + Per-Zone X & Y Chains + Custom Dims)
    if (layers.dimensions?.visible !== false) {
      // Overall building width (Top) & length (Left)
      parts.push(this.renderDimLine(0, -24, Wpx, -24, `${fp.buildingWidth.toFixed(2)} m`, true));
      parts.push(this.renderDimLine(-24, 0, -24, Lpx, `${fp.buildingLength.toFixed(2)} m`, false));

      if (showDetailedDims) {
        // Right-side per-zone Y-chain dimensions
        const yBreaks = Array.from(
          new Set([
            0,
            ...floor.rooms.flatMap((r) => [round2(r.y), round2(r.y + r.h)]),
            round2(fp.buildingLength),
          ])
        )
          .filter((v) => v >= 0 && v <= fp.buildingLength + 0.05)
          .sort((a, b) => a - b);

        for (let i = 0; i < yBreaks.length - 1; i += 1) {
          const seg = round2(yBreaks[i + 1] - yBreaks[i]);
          if (seg < 0.45) continue;
          parts.push(
            this.renderDimLine(
              Wpx + 22,
              yBreaks[i] * PX_PER_M,
              Wpx + 22,
              yBreaks[i + 1] * PX_PER_M,
              `${seg.toFixed(2)} m`,
              false,
              true
            )
          );
        }

        // Bottom-side per-zone X-chain dimensions
        const xBreaks = Array.from(
          new Set([
            0,
            ...floor.rooms.flatMap((r) => [round2(r.x), round2(r.x + r.w)]),
            round2(fp.buildingWidth),
          ])
        )
          .filter((v) => v >= 0 && v <= fp.buildingWidth + 0.05)
          .sort((a, b) => a - b);

        if (xBreaks.length > 2) {
          for (let i = 0; i < xBreaks.length - 1; i += 1) {
            const seg = round2(xBreaks[i + 1] - xBreaks[i]);
            if (seg < 0.45) continue;
            parts.push(
              this.renderDimLine(
                xBreaks[i] * PX_PER_M,
                Lpx + 22,
                xBreaks[i + 1] * PX_PER_M,
                Lpx + 22,
                `${seg.toFixed(2)} m`,
                true,
                true
              )
            );
          }
        } else {
          parts.push(this.renderDimLine(0, Lpx + 22, Wpx, Lpx + 22, `${fp.buildingWidth.toFixed(2)} m`, true, true));
        }

        // Custom user dimensions
        floor.dimensions.forEach((d) => {
          const isSel = sel?.type === 'dimension' && sel?.id === d.id;
          const distM = round2(Math.hypot(d.x2 - d.x1, d.y2 - d.y1));
          const isHoriz = Math.abs(d.x2 - d.x1) >= Math.abs(d.y2 - d.y1);
          parts.push(`
            <g data-s4-item-type="dimension" data-s4-item-id="${d.id}" class="${isSel ? 'is-selected' : ''}">
              ${this.renderDimLine(
                d.x1 * PX_PER_M,
                d.y1 * PX_PER_M,
                d.x2 * PX_PER_M,
                d.y2 * PX_PER_M,
                `${distM} m`,
                isHoriz,
                false,
                isSel ? '#0284C7' : '#0F172A'
              )}
            </g>
          `);
        });
      }
    }

    // 11. Notes Layer
    if (layers.notes?.visible !== false && showNotes) {
      floor.notes.forEach((n) => {
        const isSel = sel?.type === 'note' && sel?.id === n.id;
        parts.push(`
          <g data-s4-item-type="note" data-s4-item-id="${n.id}" class="s4-note-node">
            <text
              x="${n.x * PX_PER_M}" y="${n.y * PX_PER_M}"
              text-anchor="middle"
              fill="${isSel ? '#0284C7' : '#334155'}"
              font-size="9.5"
              font-weight="700"
              letter-spacing="0.06em"
            >${escapeHtml(n.text)}</text>
          </g>
        `);
      });
    }

    // 12. Interactive Selected Room Handles & Live Drag Guides (Interactive only)
    if (!forExport && sel?.type === 'room' && !this.aiDrawActive) {
      const r = floor.rooms.find((x) => x.id === sel.id);
      if (r) {
        parts.push(this.renderSimsRoomOverlay(r));
      }
    }

    if (!forExport && this.liveGuides) {
      parts.push(this.renderLiveGuidesSvg(this.liveGuides));
    }

    return parts.join('');
  }

  renderSvg2D() {
    if (!this.svgEl) return;
    const fp = this.getFloorplan();
    const floor = fp.floors.find((f) => f.floorNumber === fp.activeFloor) || fp.floors[0];
    if (!floor) return;

    const vb = this.getViewBox();
    this.svgEl.setAttribute('viewBox', `${vb.x} ${vb.y} ${vb.w} ${vb.h}`);

    const Wpx = fp.buildingWidth * PX_PER_M;
    const Lpx = fp.buildingLength * PX_PER_M;

    const innerDrawing = this.buildCadDrawingInnerSvg(fp, floor, { forExport: false });

    this.svgEl.innerHTML = `
      <defs>
        <pattern id="s4-cad-grid-sub" width="${PX_PER_M / 2}" height="${PX_PER_M / 2}" patternUnits="userSpaceOnUse">
          <path d="M ${PX_PER_M / 2} 0 L 0 0 0 ${PX_PER_M / 2}" fill="none" stroke="#F1F5F9" stroke-width="0.7"/>
        </pattern>
        <pattern id="s4-cad-grid-main" width="${PX_PER_M}" height="${PX_PER_M}" patternUnits="userSpaceOnUse">
          <rect width="${PX_PER_M}" height="${PX_PER_M}" fill="url(#s4-cad-grid-sub)"/>
          <path d="M ${PX_PER_M} 0 L 0 0 0 ${PX_PER_M}" fill="none" stroke="#E2E8F0" stroke-width="0.85"/>
        </pattern>
      </defs>
      <rect x="${vb.x - 500}" y="${vb.y - 500}" width="${vb.w + 1000}" height="${vb.h + 1000}" fill="url(#s4-cad-grid-main)" data-s4-bg="1"/>
      <g transform="rotate(${this.viewRotationDeg}, ${Wpx / 2}, ${Lpx / 2})">
        ${innerDrawing}
      </g>
    `;
  }

  renderSvgSkylight(sk) {
    const x = sk.x * PX_PER_M;
    const y = sk.y * PX_PER_M;
    const w = sk.w * PX_PER_M;
    const h = sk.h * PX_PER_M;
    return `
      <g class="s4-skylight-node" pointer-events="none">
        <rect x="${x}" y="${y}" width="${w}" height="${h}" fill="#F0F9FF" stroke="#64748B" stroke-width="1" stroke-dasharray="4 3"/>
        <line x1="${x}" y1="${y}" x2="${x + w}" y2="${y + h}" stroke="#94A3B8" stroke-width="0.9" stroke-dasharray="3 2"/>
        <line x1="${x + w}" y1="${y}" x2="${x}" y2="${y + h}" stroke="#94A3B8" stroke-width="0.9" stroke-dasharray="3 2"/>
        <rect x="${x + w / 2 - 26}" y="${y + h / 2 - 6.5}" width="52" height="13" rx="2" fill="rgba(255,255,255,0.9)"/>
        <text x="${x + w / 2}" y="${y + h / 2 + 2.8}" text-anchor="middle" fill="#0369A1" font-size="7.2" font-weight="700">${escapeHtml(sk.label || 'GIẾNG TRỜI')}</text>
      </g>
    `;
  }

  renderSvgPlant(pl) {
    const cx = pl.x * PX_PER_M;
    const cy = pl.y * PX_PER_M;
    const r = Math.max(7, (pl.r || 0.35) * PX_PER_M);
    return `
      <g class="s4-plant-node" pointer-events="none">
        <circle cx="${cx}" cy="${cy}" r="${r}" fill="rgba(111, 168, 118, 0.22)" stroke="#5B9A68" stroke-width="1"/>
        <circle cx="${cx - r * 0.28}" cy="${cy - r * 0.2}" r="${r * 0.45}" fill="rgba(111, 168, 118, 0.26)" stroke="#5B9A68" stroke-width="0.7"/>
        <circle cx="${cx + r * 0.28}" cy="${cy + r * 0.18}" r="${r * 0.4}" fill="rgba(111, 168, 118, 0.2)" stroke="#5B9A68" stroke-width="0.7"/>
        <circle cx="${cx}" cy="${cy}" r="1.8" fill="#3F7A4D"/>
      </g>
    `;
  }

  renderDimLine(x1, y1, x2, y2, label, isHoriz, subtle = false, color = null) {
    const stroke = color || (subtle ? '#64748B' : '#1E293B');
    const textCol = color || (subtle ? '#334155' : '#0F172A');
    const mx = (x1 + x2) / 2;
    const my = (y1 + y2) / 2;
    const tick = 4;
    const angle = (Math.atan2(y2 - y1, x2 - x1) * 180) / Math.PI;
    const textRot = isHoriz ? 0 : angle < -45 || angle > 45 ? -90 : 0;
    return `
      <g class="s4-dim-line" pointer-events="none">
        <line x1="${x1}" y1="${y1}" x2="${x2}" y2="${y2}" stroke="${stroke}" stroke-width="${subtle ? 0.85 : 1}"/>
        <line x1="${x1 - tick}" y1="${y1 + tick}" x2="${x1 + tick}" y2="${y1 - tick}" stroke="${stroke}" stroke-width="1.2"/>
        <line x1="${x2 - tick}" y1="${y2 + tick}" x2="${x2 + tick}" y2="${y2 - tick}" stroke="${stroke}" stroke-width="1.2"/>
        <rect x="${mx - 23}" y="${my - 7.5}" width="46" height="14" rx="2" fill="#FFFFFF" transform="rotate(${textRot}, ${mx}, ${my})"/>
        <text x="${mx}" y="${my + 3}" text-anchor="middle" fill="${textCol}" font-size="${subtle ? 8.6 : 9.6}" font-weight="700" transform="rotate(${textRot}, ${mx}, ${my})">${escapeHtml(label)}</text>
      </g>
    `;
  }

  renderSvgOpening(op, walls, isSel) {
    const geom = getOpeningGeometry(op, walls);
    if (!geom) return '';
    const cx = geom.cx * PX_PER_M;
    const cy = geom.cy * PX_PER_M;
    const wPx = Math.min(op.width, geom.len - 0.1) * PX_PER_M;
    const tPx = Math.max(5.5, geom.thickness * PX_PER_M + 1.6);
    const stroke = isSel ? '#0284C7' : op.kind === 'window' ? '#1E293B' : '#111827';
    const arcCol = isSel ? '#0284C7' : '#64748B';

    if (op.kind === 'window') {
      return `
        <g transform="translate(${cx}, ${cy}) rotate(${geom.angleDeg})" data-s4-item-type="opening" data-s4-item-id="${op.id}" class="s4-opening-node ${isSel ? 'is-selected' : ''}">
          <rect x="${-wPx / 2}" y="${-tPx / 2}" width="${wPx}" height="${tPx}" fill="#FFFFFF" stroke="${stroke}" stroke-width="${isSel ? 1.8 : 1.1}"/>
          <line x1="${-wPx / 2 + 1.5}" y1="-1.4" x2="${wPx / 2 - 1.5}" y2="-1.4" stroke="${isSel ? '#0284C7' : '#0EA5E9'}" stroke-width="1"/>
          <line x1="${-wPx / 2 + 1.5}" y1="1.4" x2="${wPx / 2 - 1.5}" y2="1.4" stroke="${isSel ? '#0284C7' : '#0EA5E9'}" stroke-width="1"/>
        </g>
      `;
    }

    const swing = (op.swingSide || 1) >= 0 ? 1 : -1;
    const hingeLeft = op.hinge !== 'right';
    let inner = `<rect x="${-wPx / 2}" y="${-tPx / 2 - 0.6}" width="${wPx}" height="${tPx + 1.2}" fill="#FFFFFF"/>`;

    if (op.variant === 'sliding' || op.variant === 'glass') {
      inner += `
        <line x1="${-wPx / 2}" y1="-1.8" x2="${wPx * 0.08}" y2="-1.8" stroke="${stroke}" stroke-width="1.9"/>
        <line x1="${-wPx * 0.08}" y1="1.8" x2="${wPx / 2}" y2="1.8" stroke="${op.variant === 'glass' ? '#0284C7' : stroke}" stroke-width="1.9"/>
      `;
    } else if (op.variant === 'double') {
      const half = wPx / 2;
      const sy = swing * half;
      inner += `
        <line x1="${-half}" y1="0" x2="${-half}" y2="${sy}" stroke="${stroke}" stroke-width="1.9"/>
        <path d="M ${-half} ${sy} A ${half} ${half} 0 0 ${swing > 0 ? 0 : 1} 0 0" fill="none" stroke="${arcCol}" stroke-width="0.95" stroke-dasharray="3 2"/>
        <line x1="${half}" y1="0" x2="${half}" y2="${sy}" stroke="${stroke}" stroke-width="1.9"/>
        <path d="M ${half} ${sy} A ${half} ${half} 0 0 ${swing > 0 ? 1 : 0} 0 0" fill="none" stroke="${arcCol}" stroke-width="0.95" stroke-dasharray="3 2"/>
      `;
    } else {
      const hx = hingeLeft ? -wPx / 2 : wPx / 2;
      const ex = hingeLeft ? wPx / 2 : -wPx / 2;
      const sy = swing * wPx;
      const sweep = (hingeLeft && swing > 0) || (!hingeLeft && swing < 0) ? 0 : 1;
      inner += `
        <line x1="${hx}" y1="0" x2="${hx}" y2="${sy}" stroke="${stroke}" stroke-width="1.9"/>
        <path d="M ${hx} ${sy} A ${wPx} ${wPx} 0 0 ${sweep} ${ex} 0" fill="none" stroke="${arcCol}" stroke-width="1" stroke-dasharray="3 2"/>
      `;
    }

    return `
      <g transform="translate(${cx}, ${cy}) rotate(${geom.angleDeg})" data-s4-item-type="opening" data-s4-item-id="${op.id}" class="s4-opening-node ${isSel ? 'is-selected' : ''}">
        ${inner}
      </g>
    `;
  }

  renderSvgStair(st, isSel) {
    const x = st.x * PX_PER_M;
    const y = st.y * PX_PER_M;
    const w = st.w * PX_PER_M;
    const h = st.h * PX_PER_M;
    const stroke = isSel ? '#0284C7' : '#1F2937';
    let inner = '';

    if (st.variant === 'spiral') {
      const r = Math.min(w, h) * 0.46;
      const spokes = [];
      for (let i = 0; i < 12; i += 1) {
        const a = (i / 12) * Math.PI * 2;
        spokes.push(
          `<line x1="${w / 2}" y1="${h / 2}" x2="${w / 2 + Math.cos(a) * r}" y2="${h / 2 + Math.sin(a) * r}" stroke="#64748B" stroke-width="0.9"/>`
        );
      }
      inner = `
        <circle cx="${w / 2}" cy="${h / 2}" r="${r}" fill="#F8FAFC" stroke="${stroke}" stroke-width="1.4"/>
        ${spokes.join('')}
        <circle cx="${w / 2}" cy="${h / 2}" r="4.5" fill="${stroke}"/>
      `;
    } else {
      const steps = 10;
      const lines = [];
      for (let i = 1; i < steps; i += 1) {
        const ly = (h / steps) * i;
        lines.push(`<line x1="1" y1="${ly}" x2="${w - 1}" y2="${ly}" stroke="#64748B" stroke-width="0.85"/>`);
      }
      inner = `
        <rect x="0" y="0" width="${w}" height="${h}" fill="#F8FAFC" stroke="${stroke}" stroke-width="${isSel ? 2 : 1.35}"/>
        ${lines.join('')}
        ${st.variant === 'u-shape' ? `<line x1="${w / 2}" y1="${h * 0.22}" x2="${w / 2}" y2="${h}" stroke="${stroke}" stroke-width="1.8"/>` : ''}
        <path d="M ${w * 0.25} ${h * 0.86} L ${w * 0.25} ${h * 0.16} l -4.5 6.5 m 4.5 -6.5 l 4.5 6.5" fill="none" stroke="${stroke}" stroke-width="1.2"/>
        <text x="${w * 0.74}" y="${h * 0.56}" text-anchor="middle" fill="#334155" font-size="7.2" font-weight="700" pointer-events="none">LÊN</text>
      `;
    }

    return `
      <g transform="translate(${x}, ${y}) rotate(${st.rotation || 0}, ${w / 2}, ${h / 2})" data-s4-item-type="stair" data-s4-item-id="${st.id}" class="s4-stair-node ${isSel ? 'is-selected' : ''}">
        ${inner}
      </g>
    `;
  }

  _checkFurnitureViolation(item, floor) {
    if (!floor || !Array.isArray(floor.rooms)) return false;
    const rotDeg = Number(item.rotation || 0);
    const swapRot = Math.abs(rotDeg) % 180 === 90;
    const effW = swapRot ? item.h : item.w;
    const effH = swapRot ? item.w : item.h;
    const cx = item.x + item.w * 0.5;
    const cy = item.y + item.h * 0.5;
    const x0 = cx - effW * 0.5;
    const y0 = cy - effH * 0.5;
    const x1 = cx + effW * 0.5;
    const y1 = cy + effH * 0.5;
    const hostRoom = item.roomId
      ? floor.rooms.find((r) => r.id === item.roomId)
      : floor.rooms.find((r) => cx >= r.x && cx <= r.x + r.w && cy >= r.y && cy <= r.y + r.h);
    if (hostRoom) {
      const tol = 0.06;
      if (x0 < hostRoom.x - tol || x1 > hostRoom.x + hostRoom.w + tol || y0 < hostRoom.y - tol || y1 > hostRoom.y + hostRoom.h + tol) {
        return true;
      }
    }
    for (const other of floor.furniture || []) {
      if (!other || other.id === item.id) continue;
      const oRot = Number(other.rotation || 0);
      const oSwap = Math.abs(oRot) % 180 === 90;
      const oW = oSwap ? other.h : other.w;
      const oH = oSwap ? other.w : other.h;
      const ocx = other.x + other.w * 0.5;
      const ocy = other.y + other.h * 0.5;
      const ix = Math.max(0, Math.min(x1, ocx + oW * 0.5) - Math.max(x0, ocx - oW * 0.5));
      const iy = Math.max(0, Math.min(y1, ocy + oH * 0.5) - Math.max(y0, ocy - oH * 0.5));
      if (ix * iy > 0.015) return true;
    }
    return false;
  }

  setBimFamilies(families = []) {
    const map = {};
    for (const f of Array.isArray(families) ? families : []) {
      if (f && f.sku) map[f.sku] = f;
      if (f && f.family_id) map[f.family_id] = f;
    }
    this.bimFamiliesBySku = map;
    return map;
  }

  renderSvgFurniture(item, isSel, floor = null) {
    const x = item.x * PX_PER_M;
    const y = item.y * PX_PER_M;
    const w = item.w * PX_PER_M;
    const h = item.h * PX_PER_M;
    const rot = Number(item.rotation || 0);
    const sub = String(item.subtype || item.variant || 'cabinet').toLowerCase();
    const hasViolation = this._checkFurnitureViolation(item, floor);
    const stroke = hasViolation ? '#DC2626' : (isSel ? '#0284C7' : '#334155');
    const fill = hasViolation ? 'rgba(239, 68, 68, 0.12)' : (isSel ? 'rgba(14, 165, 233, 0.14)' : '#FFFFFF');
    const dashAttr = hasViolation ? ' stroke-dasharray="4 2"' : '';
    let inner = '';
    const famSvg = this.bimFamiliesBySku?.[item.sku]?.plan_2d_svg || '';
    if (famSvg) {
      const stripped = famSvg.replace(/^<svg[^>]*>/i, '').replace(/<\/svg>\s*$/i, '');
      inner = `<g transform="scale(${(w / 100).toFixed(4)}, ${(h / 100).toFixed(4)})" opacity="0.95">${stripped}</g>`;
    }

    if (inner) {
      // Unified BIM Family SVG block takes precedence
    } else if (sub === 'toilet') {
      inner = `
        <rect x="${w * 0.08}" y="${h * 0.06}" width="${w * 0.84}" height="${h * 0.28}" rx="2.5" fill="${fill}" stroke="${stroke}" stroke-width="${isSel ? 1.5 : 1.0}"${dashAttr}/>
        <ellipse cx="${w * 0.5}" cy="${h * 0.64}" rx="${w * 0.42}" ry="${h * 0.34}" fill="${fill}" stroke="${stroke}" stroke-width="${isSel ? 1.5 : 1.0}"${dashAttr}/>
        <circle cx="${w * 0.5}" cy="${h * 0.62}" r="${Math.min(w, h) * 0.10}" fill="none" stroke="${stroke}" stroke-width="0.7"/>
      `;
    } else if (sub === 'basin') {
      inner = `
        <rect x="0" y="0" width="${w}" height="${h}" rx="2" fill="${fill}" stroke="${stroke}" stroke-width="${isSel ? 1.5 : 1.0}"${dashAttr}/>
        <ellipse cx="${w * 0.5}" cy="${h * 0.56}" rx="${w * 0.34}" ry="${h * 0.30}" fill="#F8FAFC" stroke="${stroke}" stroke-width="0.85"/>
        <circle cx="${w * 0.5}" cy="${h * 0.24}" r="1.8" fill="${stroke}"/>
      `;
    } else if (sub === 'shower') {
      inner = `
        <rect x="0" y="0" width="${w}" height="${h}" rx="2" fill="rgba(224, 242, 254, 0.45)" stroke="${stroke}" stroke-width="${isSel ? 1.5 : 1.0}"${dashAttr}/>
        <line x1="2" y1="2" x2="${w - 2}" y2="${h - 2}" stroke="#64748B" stroke-width="0.65" stroke-dasharray="3 2"/>
        <line x1="${w - 2}" y1="2" x2="2" y2="${h - 2}" stroke="#64748B" stroke-width="0.65" stroke-dasharray="3 2"/>
        <circle cx="${w * 0.5}" cy="${h * 0.5}" r="3.2" fill="none" stroke="${stroke}" stroke-width="0.9"/>
      `;
    } else {
      inner = `<rect x="0" y="0" width="${w}" height="${h}" rx="2" fill="${fill}" stroke="${stroke}" stroke-width="${isSel ? 1.6 : 1.0}"${dashAttr}/>`;
      if (sub === 'bed' || sub === 'bed_single') {
        const isSingle = sub === 'bed_single' || item.w < 1.35;
        inner += `
          <rect x="0" y="0" width="${w}" height="${Math.max(4, h * 0.06)}" rx="1" fill="#E2E8F0" stroke="${stroke}" stroke-width="0.8"/>
          ${isSingle
            ? `<rect x="${w * 0.18}" y="${h * 0.09}" width="${w * 0.64}" height="${h * 0.18}" rx="2" fill="#F8FAFC" stroke="${stroke}" stroke-width="0.8"/>`
            : `<rect x="${w * 0.08}" y="${h * 0.09}" width="${w * 0.38}" height="${h * 0.18}" rx="2" fill="#F8FAFC" stroke="${stroke}" stroke-width="0.8"/>
               <rect x="${w * 0.54}" y="${h * 0.09}" width="${w * 0.38}" height="${h * 0.18}" rx="2" fill="#F8FAFC" stroke="${stroke}" stroke-width="0.8"/>`}
          <line x1="0" y1="${h * 0.38}" x2="${w}" y2="${h * 0.38}" stroke="${stroke}" stroke-width="0.85"/>
          <line x1="0" y1="${h * 0.45}" x2="${w}" y2="${h * 0.45}" stroke="${stroke}" stroke-width="0.6" stroke-dasharray="3 2"/>
        `;
      } else if (sub === 'wardrobe') {
        inner += `
          <line x1="0" y1="${h * 0.5}" x2="${w}" y2="${h * 0.5}" stroke="${stroke}" stroke-width="0.6" stroke-dasharray="3 2"/>
          <line x1="0" y1="0" x2="${w}" y2="${h}" stroke="#94A3B8" stroke-width="0.6"/>
          <line x1="${w}" y1="0" x2="0" y2="${h}" stroke="#94A3B8" stroke-width="0.6"/>
        `;
      } else if (sub === 'sofa') {
        inner += `
          <line x1="0" y1="${h * 0.28}" x2="${w}" y2="${h * 0.28}" stroke="${stroke}" stroke-width="0.9"/>
          <line x1="${w * 0.33}" y1="${h * 0.28}" x2="${w * 0.33}" y2="${h}" stroke="${stroke}" stroke-width="0.75"/>
          <line x1="${w * 0.66}" y1="${h * 0.28}" x2="${w * 0.66}" y2="${h}" stroke="${stroke}" stroke-width="0.75"/>
        `;
      } else if (sub === 'dining') {
        const cR = 4.2;
        inner += `
          <circle cx="${w * 0.25}" cy="-5.5" r="${cR}" fill="#FFFFFF" stroke="${stroke}" stroke-width="0.85"/>
          <circle cx="${w * 0.5}" cy="-5.5" r="${cR}" fill="#FFFFFF" stroke="${stroke}" stroke-width="0.85"/>
          <circle cx="${w * 0.75}" cy="-5.5" r="${cR}" fill="#FFFFFF" stroke="${stroke}" stroke-width="0.85"/>
          <circle cx="${w * 0.25}" cy="${h + 5.5}" r="${cR}" fill="#FFFFFF" stroke="${stroke}" stroke-width="0.85"/>
          <circle cx="${w * 0.5}" cy="${h + 5.5}" r="${cR}" fill="#FFFFFF" stroke="${stroke}" stroke-width="0.85"/>
          <circle cx="${w * 0.75}" cy="${h + 5.5}" r="${cR}" fill="#FFFFFF" stroke="${stroke}" stroke-width="0.85"/>
        `;
      } else if (sub === 'kitchen') {
        inner += `
          <rect x="${w * 0.08}" y="${h * 0.16}" width="${w * 0.26}" height="${h * 0.68}" rx="1.5" fill="#F8FAFC" stroke="${stroke}" stroke-width="0.85"/>
          <circle cx="${w * 0.21}" cy="${h * 0.5}" r="2" fill="none" stroke="${stroke}" stroke-width="0.7"/>
          <circle cx="${w * 0.70}" cy="${h * 0.5}" r="${Math.min(w, h) * 0.2}" fill="none" stroke="${stroke}" stroke-width="0.85"/>
          <circle cx="${w * 0.85}" cy="${h * 0.5}" r="${Math.min(w, h) * 0.16}" fill="none" stroke="${stroke}" stroke-width="0.85"/>
        `;
      } else if (sub === 'desk') {
        inner += `
          <rect x="${w * 0.25}" y="${h * 0.12}" width="${w * 0.5}" height="${h * 0.32}" rx="1.5" fill="#F1F5F9" stroke="${stroke}" stroke-width="0.7"/>
          <circle cx="${w * 0.5}" cy="${h + 6}" r="5.5" fill="#FFFFFF" stroke="${stroke}" stroke-width="0.85"/>
        `;
      } else if (sub === 'tv_console') {
        inner += `<line x1="${w * 0.12}" y1="${h * 0.25}" x2="${w * 0.88}" y2="${h * 0.25}" stroke="#0F172A" stroke-width="2.0"/>`;
      } else if (sub === 'altar') {
        inner += `
          <rect x="${w * 0.08}" y="${h * 0.15}" width="${w * 0.84}" height="${h * 0.7}" rx="1" fill="none" stroke="${stroke}" stroke-width="0.7"/>
          <circle cx="${w * 0.5}" cy="${h * 0.5}" r="3.5" fill="none" stroke="#92400E" stroke-width="0.9"/>
        `;
      } else if (sub === 'sanitary') {
        // Legacy fallback: render distinct oval toilet + cistern rather than twin blob
        inner += `
          <rect x="${w * 0.12}" y="${h * 0.08}" width="${w * 0.76}" height="${h * 0.28}" rx="2" fill="#F8FAFC" stroke="${stroke}" stroke-width="0.8"/>
          <ellipse cx="${w * 0.5}" cy="${h * 0.65}" rx="${w * 0.36}" ry="${h * 0.30}" fill="#F8FAFC" stroke="${stroke}" stroke-width="0.8"/>
        `;
      } else {
        inner += `
          <line x1="0" y1="0" x2="${w}" y2="${h}" stroke="#94A3B8" stroke-width="0.65"/>
          <line x1="${w}" y1="0" x2="0" y2="${h}" stroke="#94A3B8" stroke-width="0.65"/>
        `;
      }
    }

    // Upright CAD info label + dimensions (`W×H m`)
    const effPxW = Math.abs(rot) % 180 === 90 ? h : w;
    const effPxH = Math.abs(rot) % 180 === 90 ? w : h;
    const dimText = `${Number(item.w).toFixed(2)}×${Number(item.h).toFixed(2)}m`;
    const shortLbl = escapeHtml(String(item.label || ''));
    let labelSvg = '';
    if (sub === 'toilet' || sub === 'basin') {
      const tinyTxt = sub === 'toilet' ? 'WC' : 'LAV';
      labelSvg = `
        <g transform="rotate(${-rot}, ${w / 2}, ${h / 2})" pointer-events="none">
          <text x="${w / 2}" y="${h / 2 + 2.2}" text-anchor="middle" fill="#1E293B" font-size="6.0" font-weight="700">${tinyTxt}</text>
        </g>
      `;
    } else if (effPxW >= 34 && effPxH >= 18) {
      const fsLbl = clamp(effPxW / 12.5, 6.2, 8.6);
      const fsDim = Math.max(5.8, fsLbl - 0.9);
      const showTwoLines = effPxH >= 32;
      labelSvg = `
        <g transform="rotate(${-rot}, ${w / 2}, ${h / 2})" pointer-events="none">
          <text x="${w / 2}" y="${showTwoLines ? h / 2 - 1.5 : h / 2 + 2.5}" text-anchor="middle" fill="${hasViolation ? '#B91C1C' : '#0F172A'}" font-size="${fsLbl.toFixed(1)}" font-weight="700" stroke="#FFFFFF" stroke-width="2" paint-order="stroke">${shortLbl}</text>
          ${showTwoLines ? `<text x="${w / 2}" y="${h / 2 + 7.5}" text-anchor="middle" fill="${hasViolation ? '#DC2626' : '#475569'}" font-size="${fsDim.toFixed(1)}" font-weight="600" stroke="#FFFFFF" stroke-width="1.8" paint-order="stroke">${dimText}</text>` : ''}
        </g>
      `;
    }

    const warnDot = hasViolation
      ? `<circle cx="${w - 2}" cy="2" r="3.5" fill="#DC2626" stroke="#FFFFFF" stroke-width="1" pointer-events="none"/>`
      : '';

    return `
      <g transform="translate(${x}, ${y}) rotate(${rot}, ${w / 2}, ${h / 2})" data-s4-item-type="furniture" data-s4-item-id="${item.id}" class="s4-furn-node ${isSel ? 'is-selected' : ''} ${hasViolation ? 'is-collision' : ''}">
        <title>${shortLbl} (${dimText})${hasViolation ? ' · Cảnh báo: chạm tường hoặc chồng đồ' : ''}</title>
        ${inner}
        ${labelSvg}
        ${warnDot}
      </g>
    `;
  }

  renderSimsRoomOverlay(r) {
    const x = r.x * PX_PER_M;
    const y = r.y * PX_PER_M;
    const w = r.w * PX_PER_M;
    const h = r.h * PX_PER_M;
    const cx = x + w / 2;
    const cy = y + h / 2;

    const handles = [
      { id: 'nw', hx: x, hy: y },
      { id: 'n', hx: cx, hy: y },
      { id: 'ne', hx: x + w, hy: y },
      { id: 'e', hx: x + w, hy: cy },
      { id: 'se', hx: x + w, hy: y + h },
      { id: 's', hx: cx, hy: y + h },
      { id: 'sw', hx: x, hy: y + h },
      { id: 'w', hx: x, hy: cy },
    ];

    const arrows = [
      { dir: 'up', ax: cx, ay: y - 18, sym: '↑' },
      { dir: 'down', ax: cx, ay: y + h + 18, sym: '↓' },
      { dir: 'left', ax: x - 18, ay: cy, sym: '←' },
      { dir: 'right', ax: x + w + 18, ay: cy, sym: '→' },
    ];

    return `
      <g class="s4-sims-overlay">
        <rect x="${x}" y="${y}" width="${w}" height="${h}" fill="none" stroke="#0284C7" stroke-width="2.2" stroke-dasharray="6 3" pointer-events="none"/>
        <g class="s4-move-gizmo" data-s4-room-move="${r.id}">
          <circle cx="${cx}" cy="${cy - 22}" r="11" fill="#FFFFFF" stroke="#0284C7" stroke-width="1.6"/>
          <text x="${cx}" y="${cy - 18.2}" text-anchor="middle" fill="#0284C7" font-size="12" font-weight="700" pointer-events="none">✥</text>
        </g>
        ${handles
          .map(
            (hd) => `
          <rect
            class="s4-resize-handle s4-h-${hd.id}"
            data-s4-resize-room="${r.id}"
            data-s4-resize-dir="${hd.id}"
            x="${hd.hx - 5}" y="${hd.hy - 5}" width="10" height="10" rx="2"
            fill="#FFFFFF" stroke="#0284C7" stroke-width="1.8"
          />
        `
          )
          .join('')}
        ${arrows
          .map(
            (ar) => `
          <g class="s4-nudge-btn" data-s4-nudge-room="${r.id}" data-s4-nudge-dir="${ar.dir}">
            <circle cx="${ar.ax}" cy="${ar.ay}" r="10" fill="#FFFFFF" stroke="#334155" stroke-width="1.2"/>
            <text x="${ar.ax}" y="${ar.ay + 3.6}" text-anchor="middle" fill="#0F172A" font-size="10.5" font-weight="700" pointer-events="none">${ar.sym}</text>
          </g>
        `
          )
          .join('')}
      </g>
    `;
  }

  renderLiveGuidesSvg(g) {
    const out = [];
    if (g.ghostRect) {
      const r = g.ghostRect;
      const color = g.ghostValid ? '#0284C7' : g.ghostSwap ? '#D97706' : '#DC2626';
      const fill = g.ghostValid
        ? 'rgba(2,132,199,0.14)'
        : g.ghostSwap
          ? 'rgba(217,119,6,0.16)'
          : 'rgba(220,38,38,0.14)';
      out.push(`
        <rect
          x="${r.x * PX_PER_M}" y="${r.y * PX_PER_M}"
          width="${r.w * PX_PER_M}" height="${r.h * PX_PER_M}"
          fill="${fill}"
          stroke="${color}" stroke-width="2" stroke-dasharray="5 3"
          pointer-events="none"
        />
        <rect x="${(r.x + r.w / 2) * PX_PER_M - 48}" y="${(r.y + r.h / 2) * PX_PER_M - 10}" width="96" height="18" rx="3" fill="#FFFFFF" stroke="${color}" stroke-width="0.9" pointer-events="none"/>
        <text x="${(r.x + r.w / 2) * PX_PER_M}" y="${(r.y + r.h / 2) * PX_PER_M + 2.5}" text-anchor="middle" fill="${color}" font-size="10" font-weight="700" pointer-events="none">
          ${round2(r.w)}×${round2(r.h)}m (${round2(r.w * r.h)} m²)
        </text>
      `);
    }
    if (g.drawLine) {
      const l = g.drawLine;
      const dist = round2(Math.hypot(l.x2 - l.x1, l.y2 - l.y1));
      out.push(`
        <line x1="${l.x1 * PX_PER_M}" y1="${l.y1 * PX_PER_M}" x2="${l.x2 * PX_PER_M}" y2="${l.y2 * PX_PER_M}" stroke="#0284C7" stroke-width="3.2" stroke-dasharray="6 3" pointer-events="none"/>
        <rect x="${((l.x1 + l.x2) / 2) * PX_PER_M - 24}" y="${((l.y1 + l.y2) / 2) * PX_PER_M - 20}" width="48" height="16" rx="3" fill="#FFFFFF" stroke="#0284C7" stroke-width="0.9" pointer-events="none"/>
        <text x="${((l.x1 + l.x2) / 2) * PX_PER_M}" y="${((l.y1 + l.y2) / 2) * PX_PER_M - 8.5}" text-anchor="middle" fill="#0284C7" font-size="10" font-weight="700" pointer-events="none">${dist} m</text>
      `);
    }
    if (g.snapDot) {
      out.push(`
        <circle cx="${g.snapDot.x * PX_PER_M}" cy="${g.snapDot.y * PX_PER_M}" r="6" fill="rgba(2,132,199,0.22)" stroke="#0284C7" stroke-width="2" pointer-events="none"/>
      `);
    }
    if (g.wallDistances) {
      const { item, hostRoom, left, right, top, bottom } = g.wallDistances;
      const icx = (item.x + item.w / 2) * PX_PER_M;
      const icy = (item.y + item.h / 2) * PX_PER_M;
      out.push(`
        <g pointer-events="none">
          <line x1="${hostRoom.x * PX_PER_M}" y1="${icy}" x2="${item.x * PX_PER_M}" y2="${icy}" stroke="#0284C7" stroke-width="1" stroke-dasharray="3 2"/>
          <text x="${((hostRoom.x + item.x) / 2) * PX_PER_M}" y="${icy - 4}" text-anchor="middle" fill="#0369A1" font-size="8.8" font-weight="700">${left}m</text>
          <line x1="${(item.x + item.w) * PX_PER_M}" y1="${icy}" x2="${(hostRoom.x + hostRoom.w) * PX_PER_M}" y2="${icy}" stroke="#0284C7" stroke-width="1" stroke-dasharray="3 2"/>
          <text x="${((item.x + item.w + hostRoom.x + hostRoom.w) / 2) * PX_PER_M}" y="${icy - 4}" text-anchor="middle" fill="#0369A1" font-size="8.8" font-weight="700">${right}m</text>
          <line x1="${icx}" y1="${hostRoom.y * PX_PER_M}" x2="${icx}" y2="${item.y * PX_PER_M}" stroke="#0284C7" stroke-width="1" stroke-dasharray="3 2"/>
          <text x="${icx + 14}" y="${((hostRoom.y + item.y) / 2) * PX_PER_M}" fill="#0369A1" font-size="8.8" font-weight="700">${top}m</text>
          <line x1="${icx}" y1="${(item.y + item.h) * PX_PER_M}" x2="${icx}" y2="${(hostRoom.y + hostRoom.h) * PX_PER_M}" stroke="#0284C7" stroke-width="1" stroke-dasharray="3 2"/>
          <text x="${icx + 14}" y="${((item.y + item.h + hostRoom.y + hostRoom.h) / 2) * PX_PER_M}" fill="#0369A1" font-size="8.8" font-weight="700">${bottom}m</text>
        </g>
      `);
    }
    return out.join('');
  }

  // ---- Real CAD Export (SVG, PDF, DXF — zero fake .dwg) ----
  async handleExport(format) {
    const fp = this.getFloorplan();
    const activeFloor = fp.floors.find((f) => f.floorNumber === fp.activeFloor) || fp.floors[0];
    if (!activeFloor) return;

    const st = this.store.getState();
    const baseMeta = {
      projectTitle: st.projectName || st.selectedHouseType?.name || 'AI Architect',
      projectCode: st.projectCode || 'ARC-001',
    };

    try {
      const cf = st.cadfabric;
      if (cf?.active && cf?.bundle?.assets) {
        const assets = cf.bundle.assets;
        const drawings = assets.drawings || [];
        const fmtLower = String(format || '').toLowerCase();
        const directUrl =
          fmtLower === 'pdf'
            ? assets.archPdfUrl
            : fmtLower === 'dxf' || fmtLower === 'dwg'
            ? assets.archDxfUrl
            : null;
        const match = drawings.find(
          (d) =>
            String(d.kind || '').toLowerCase() === fmtLower ||
            String(d.url || '').toLowerCase().includes(`.${fmtLower}`)
        );
        const dlUrl = directUrl || match?.url || null;
        if (dlUrl) {
          const a = document.createElement('a');
          a.href = dlUrl.includes('download=1') ? dlUrl : `${dlUrl}${dlUrl.includes('?') ? '&' : '?'}download=1`;
          a.download = match?.name || `MatBang_Tang${activeFloor.floorNumber}.${fmtLower === 'dwg' ? 'dxf' : fmtLower}`;
          document.body.appendChild(a);
          a.click();
          a.remove();
          this.store.showToast(`Đã tải bản vẽ ${fmtLower.toUpperCase()} thật từ AI Architect`);
          return;
        }
      }
      if (format === 'svg') {
        const innerSvgMarkup = this.buildCadDrawingInnerSvg(fp, activeFloor, { forExport: true });
        exportFloorplanSvg(fp, activeFloor.floorNumber, { ...baseMeta, innerSvgMarkup });
        this.store.showToast(`Đã xuất file bản vẽ SVG (Tầng ${activeFloor.floorNumber})`);
      } else if (format === 'dxf') {
        exportFloorplanDxf(fp, activeFloor.floorNumber, baseMeta);
        this.store.showToast(`Đã xuất file CAD DXF chuẩn (Tầng ${activeFloor.floorNumber})`);
      } else if (format === 'pdf') {
        const innerSvgMarkup = this.buildCadDrawingInnerSvg(fp, activeFloor, { forExport: true });
        await exportFloorplanPdf(fp, activeFloor.floorNumber, { ...baseMeta, innerSvgMarkup });
        this.store.showToast(`Đã xuất hồ sơ bản vẽ PDF (Tầng ${activeFloor.floorNumber})`);
      }
    } catch (err) {
      this.showWarning(`Không thể xuất file ${String(format).toUpperCase()}: ${err?.message || 'Lỗi không xác định'}`);
    }
  }

  // ---- Interaction & Event Binding ----
  bindEvents() {
    this._onClick = (event) => {
      const target = event.target;

      // Debug Replay 2D sequential floor drawing
      if (target.closest('[data-s4-replay-floor]')) {
        const cur = this.getFloorplan();
        this.startFloorDrawSequence(cur.activeFloor || 1);
        return;
      }

      // Real CAD Export Buttons (SVG / PDF / DXF)
      const exportBtn = target.closest('[data-s4-export]');
      if (exportBtn) {
        this.handleExport(exportBtn.dataset.s4Export);
        return;
      }

      // Integrity Validation Badge Details
      if (target.closest('[data-s4-integrity]')) {
        const v = this.lastValidation || validateFloorplanIntegrity(this.getFloorplan());
        if (v.valid) {
          this.store.showToast('Bản vẽ hợp lệ: không chồng lấn phòng, không vượt ranh giới đất, cầu thang đồng trục.');
        } else {
          this.showWarning(v.issues.map((i) => i.message).join(' | '));
        }
        return;
      }

      if (target.closest('[data-s4-pip-collapse]')) {
        this.pip3dCollapsed = true;
        this.renderAll();
        return;
      }
      if (target.closest('[data-s4-pip-restore]')) {
        this.pip3dEnabled = true;
        this.pip3dCollapsed = false;
        this.renderAll();
        return;
      }

      // 2D / 3D Mode Switch
      const viewModeBtn = target.closest('[data-s4-view-mode]');
      if (viewModeBtn) {
        const mode = viewModeBtn.dataset.s4ViewMode;
        if (mode === '3d' && !this.store.isAuthenticated()) {
          this.store.postStage2LoginPrompt();
          return;
        }
        const cur = this.getFloorplan();
        if (cur.displayScope === 'overview') {
          this.openOverviewMode(mode === '2d' ? 'sheet' : 'stacked');
          return;
        }
        const next = cloneFloorplan(cur);
        next.viewMode = mode === '3d' ? '3d' : '2d';
        this._isSyncing = true;
        try {
          this.store.setState({ floorplan: next });
        } finally {
          this._isSyncing = false;
        }
        this.renderAll();
        return;
      }

      // Top View quick button
      if (target.closest('[data-s4-top-view]')) {
        const fp = this.getFloorplan();
        const is3DNow =
          (fp.displayScope === 'overview' && fp.overviewMode !== 'sheet') ||
          (fp.displayScope !== 'overview' && fp.viewMode === '3d');
        if (is3DNow) {
          this.isoEngine?.setCameraPreset('top', true);
        } else {
          this.viewRotationDeg = 0;
          this.panX = 0;
          this.panY = 0;
          this.zoom = 1;
          this.renderSvg2D();
          this.renderContextBar();
        }
        return;
      }

      // ViewCube camera faces
      const camBtn = target.closest('[data-s4-cam]');
      if (camBtn) {
        this.isoEngine?.setCameraPreset(camBtn.dataset.s4Cam, true);
        return;
      }

      // Whole-House Overview sub-mode switcher (2D Sheet / Stacked 3D / Exploded 3D)
      const ovModeBtn = target.closest('[data-s4-overview-mode]');
      if (ovModeBtn) {
        const targetSubMode = ovModeBtn.dataset.s4OverviewMode;
        if (targetSubMode !== 'sheet' && !this.store.isAuthenticated()) {
          this.store.postStage2LoginPrompt();
          return;
        }
        this.openOverviewMode(targetSubMode);
        return;
      }

      // Clicking a floor badge in 3D Overview or floor card in All-Floors 2D Sheet jumps straight to that floor
      const jumpFloorEl = target.closest('[data-s4-3d-floor], [data-s4-sheet-floor]');
      if (jumpFloorEl) {
        const num = Number(jumpFloorEl.dataset.s43dFloor || jumpFloorEl.dataset.s4SheetFloor);
        if (num) this.switchToFloor(num);
        return;
      }

      // Clicking a 3D projected room label selects the room directly (zero AI call)
      const room3DEl = target.closest('[data-s4-3d-room]');
      if (room3DEl && !this.aiDrawActive) {
        const roomId = room3DEl.dataset.s43dRoom;
        const next = cloneFloorplan(this.getFloorplan());
        next.selectedItem = { type: 'room', id: roomId };
        this._isSyncing = true;
        try {
          this.store.setState({ floorplan: next });
        } finally {
          this._isSyncing = false;
        }
        this.renderContextBar();
        this.isoEngine?.syncFromFloorplan(next);
        return;
      }

      // AI draw speed / skip
      const speedBtn = target.closest('[data-s4-speed]');
      if (speedBtn) {
        const sp = Number(speedBtn.dataset.s4Speed) === 3 ? 3 : 1;
        this.setSpeed(sp);
        if (typeof this.onSpeedChange === 'function') this.onSpeedChange(sp);
        return;
      }
      if (target.closest('[data-s4-skip]')) {
        if (this.aiDrawActive) {
          this.completeFloorDrawSequence(this.aiDrawFloorNumber);
        } else {
          this.stopAiDrawingSequence({ finalize: true });
          this.renderAll();
        }
        if (typeof this.onSkipSequence === 'function') this.onSkipSequence();
        return;
      }

      // Top bar "Tiếp tục Tầng k+1 →" quick button
      if (target.closest('[data-s4-next-floor-btn]')) {
        this.proceedToNextFloor();
        return;
      }

      // Confirm Floorplan -> Stage 05
      if (target.closest('[data-s4-confirm-s5]')) {
        if (typeof this.onConfirmToStage5 === 'function') {
          this.onConfirmToStage5();
        }
        return;
      }

      // Horizontal CAD Tools
      const toolBtn = target.closest('[data-s4-tool]');
      if (toolBtn && !this.aiDrawActive) {
        const toolId = toolBtn.dataset.s4Tool;
        if (toolId === 'layers') {
          this.layersPanelOpen = !this.layersPanelOpen;
          this.renderAll();
          return;
        }
        const next = cloneFloorplan(this.getFloorplan());
        next.activeTool = toolId;
        this.panMode = false;
        if (toolId === 'door') next.activeLibraryVariant = DOOR_VARIANTS[0].id;
        else if (toolId === 'window') next.activeLibraryVariant = WINDOW_VARIANTS[0].id;
        else if (toolId === 'stair') next.activeLibraryVariant = STAIR_VARIANTS[0].id;
        else if (toolId === 'furniture') next.activeLibraryVariant = FURNITURE_VARIANTS[0].id;
        else next.activeLibraryVariant = null;
        if (['wall', 'room', 'door', 'window', 'stair', 'furniture', 'dimension', 'text'].includes(toolId) && next.viewMode === '3d') {
          next.viewMode = '2d';
        }
        this._isSyncing = true;
        try {
          this.store.setState({ floorplan: next });
        } finally {
          this._isSyncing = false;
        }
        this.renderAll();
        return;
      }

      // Library Card Selection
      const libCard = target.closest('[data-s4-lib-var]');
      if (libCard) {
        const next = cloneFloorplan(this.getFloorplan());
        next.activeTool = libCard.dataset.s4LibCat;
        next.activeLibraryVariant = libCard.dataset.s4LibVar;
        this._isSyncing = true;
        try {
          this.store.setState({ floorplan: next });
        } finally {
          this._isSyncing = false;
        }
        this.renderLibraryStrip(next);
        return;
      }

      // Navigation / Undo / Redo / Fullscreen Design Mode
      const navBtn = target.closest('[data-s4-nav]');
      if (navBtn) {
        this.handleNavAction(navBtn.dataset.s4Nav);
        return;
      }

      // Whole-House Overview Tab (`Tổng thể`) — defaults to crisp All-Floors 2D CAD Sheet
      if (target.closest('[data-s4-overview-tab]')) {
        this.openOverviewMode(this.getFloorplan().overviewMode || 'sheet');
        return;
      }

      // Floor Switch Pills (`Tầng 1 | Tầng 2 | ...`)
      const floorPill = target.closest('[data-s4-floor]');
      if (floorPill) {
        const num = Number(floorPill.dataset.s4Floor);
        this.switchToFloor(num);
        return;
      }

      // Add Floor (+) -> Ask Confirmation in Chat
      if (target.closest('[data-s4-add-floor]')) {
        if (typeof this.onRequestAddFloor === 'function') {
          this.onRequestAddFloor();
        }
        return;
      }

      // Underlay Toggle
      if (target.closest('[data-s4-toggle-underlay]')) {
        const next = cloneFloorplan(this.getFloorplan());
        next.showUnderlay = !next.showUnderlay;
        this.store.setState({ floorplan: next });
        this.renderAll();
        return;
      }

      // Layers Popover Toggle / Close / Eye / Lock
      if (target.closest('[data-s4-toggle-layers]') || target.closest('[data-s4-close-layers]')) {
        this.layersPanelOpen = !this.layersPanelOpen;
        this.renderAll();
        return;
      }
      const visBtn = target.closest('[data-s4-layer-vis]');
      if (visBtn) {
        const id = visBtn.dataset.s4LayerVis;
        const next = cloneFloorplan(this.getFloorplan());
        next.layers[id] = { ...(next.layers[id] || { visible: true, locked: false }), visible: !next.layers[id]?.visible };
        this.store.setState({ floorplan: next });
        this.renderAll();
        return;
      }
      const lockBtn = target.closest('[data-s4-layer-lock]');
      if (lockBtn) {
        const id = lockBtn.dataset.s4LayerLock;
        const next = cloneFloorplan(this.getFloorplan());
        next.layers[id] = { ...(next.layers[id] || { visible: true, locked: false }), locked: !next.layers[id]?.locked };
        this.store.setState({ floorplan: next });
        this.renderAll();
        return;
      }

      // Directional Nudge Arrows (↑ ↓ ← →)
      const nudgeBtn = target.closest('[data-s4-nudge-room]');
      if (nudgeBtn) {
        const roomId = nudgeBtn.dataset.s4NudgeRoom;
        const dir = nudgeBtn.dataset.s4NudgeDir;
        this.handleRoomNudge(roomId, dir);
        return;
      }

      // Swap Proposal Confirm / Cancel
      if (target.closest('[data-s4-confirm-swap]')) {
        const p = this.pendingSwapProposal;
        this.pendingSwapProposal = null;
        if (p) {
          const swapped = swapTwoRooms(this.getFloorplan(), p.floorNumber, p.roomAId, p.roomBId);
          if (swapped) {
            this.commitFloorplan(swapped, { label: `Hoán đổi ${p.roomAName} và ${p.roomBName}` });
            this.store.showToast(`Đã hoán đổi ${p.roomAName} ↔ ${p.roomBName}`);
          }
        }
        return;
      }
      if (target.closest('[data-s4-cancel-swap]')) {
        this.pendingSwapProposal = null;
        this.renderSwapBar();
        return;
      }

      // Note Popover Cancel
      if (target.closest('[data-s4-note-cancel]')) {
        this.pendingNoteInput = null;
        this.renderNotePopover();
        return;
      }

      // Contextual Object Inspector Actions
      const ctxBtn = target.closest('[data-s4-ctx]');
      if (ctxBtn) {
        this.handleContextAction(ctxBtn.dataset.s4Ctx);
        return;
      }
    };

    // Direct parameter editing inside Selected Object Inspector
    this._onChange = (event) => {
      const target = event.target;
      const fp = this.getFloorplan();

      // 1) Room kind dropdown
      const selEl = target.closest('[data-s4-ctx-room-kind]');
      if (selEl) {
        const roomId = selEl.dataset.s4CtxRoomKind;
        const nextKind = selEl.value;
        const kindMeta = getRoomKindMeta(nextKind);
        const next = cloneFloorplan(fp);
        const floor = next.floors.find((f) => f.floorNumber === next.activeFloor);
        const room = floor?.rooms.find((r) => r.id === roomId);
        if (floor && room) {
          room.kind = nextKind;
          room.name = kindMeta.label;
          floor.furniture = floor.furniture.filter((i) => i.roomId !== room.id);
          floor.furniture.push(...generateFurnitureForRoom(room, floor.floorNumber));
          syncFloorWallsAndOpenings(next, floor);
          this.commitFloorplan(next, { label: `Đổi công năng thành ${kindMeta.label}` });
        }
        return;
      }

      // 2) Room name input
      const roomNameEl = target.closest('[data-s4-ctx-room-name]');
      if (roomNameEl) {
        const roomId = roomNameEl.dataset.s4CtxRoomName;
        const val = roomNameEl.value.trim();
        if (!val) return;
        const next = cloneFloorplan(fp);
        const floor = next.floors.find((f) => f.floorNumber === next.activeFloor);
        const room = floor?.rooms.find((r) => r.id === roomId);
        if (room) {
          room.name = val;
          this.commitFloorplan(next, { label: `Đổi tên phòng thành ${val}` });
        }
        return;
      }

      // 3) Room width / length numeric inputs (validated through geometry engine)
      const roomWEl = target.closest('[data-s4-ctx-room-w]');
      const roomHEl = target.closest('[data-s4-ctx-room-h]');
      if (roomWEl || roomHEl) {
        const roomId = (roomWEl || roomHEl).dataset[roomWEl ? 's4CtxRoomW' : 's4CtxRoomH'];
        const floor = fp.floors.find((f) => f.floorNumber === fp.activeFloor);
        const room = floor?.rooms.find((r) => r.id === roomId);
        if (!room) return;
        const nextVal = Number((roomWEl || roomHEl).value);
        if (!Number.isFinite(nextVal) || nextVal < 1) return;
        const cand = {
          x: room.x,
          y: room.y,
          w: roomWEl ? round2(clamp(nextVal, 1, fp.buildingWidth - room.x)) : room.w,
          h: roomHEl ? round2(clamp(nextVal, 1, fp.buildingLength - room.y)) : room.h,
        };
        const res = applyRoomResizeOrMove(fp, fp.activeFloor, roomId, cand, 'resize');
        if (res.ok && res.floorplan) {
          this.commitFloorplan(res.floorplan, { label: `Cập nhật kích thước ${room.name}` });
        } else {
          this.showWarning(res.reason || 'Kích thước vượt ranh giới hoặc chồng lấn phòng khác.');
          this.renderContextBar();
        }
        return;
      }

      // 4) Door / Window width numeric input
      const opWEl = target.closest('[data-s4-ctx-opening-w]');
      if (opWEl) {
        const opId = opWEl.dataset.s4CtxOpeningW;
        const val = Number(opWEl.value);
        if (!Number.isFinite(val)) return;
        const next = cloneFloorplan(fp);
        const floor = next.floors.find((f) => f.floorNumber === next.activeFloor);
        const op = floor?.openings.find((o) => o.id === opId);
        if (op) {
          op.width = round2(clamp(val, 0.6, 3.6));
          this.commitFloorplan(next, { label: `Đổi chiều rộng ${op.label || 'cửa'}` });
        }
        return;
      }

      // 5) Furniture width / length numeric inputs
      const furnWEl = target.closest('[data-s4-ctx-furn-w]');
      const furnHEl = target.closest('[data-s4-ctx-furn-h]');
      if (furnWEl || furnHEl) {
        const furnId = (furnWEl || furnHEl).dataset[furnWEl ? 's4CtxFurnW' : 's4CtxFurnH'];
        const val = Number((furnWEl || furnHEl).value);
        if (!Number.isFinite(val)) return;
        const next = cloneFloorplan(fp);
        const floor = next.floors.find((f) => f.floorNumber === next.activeFloor);
        const item = floor?.furniture.find((i) => i.id === furnId);
        if (item) {
          if (furnWEl) item.w = round2(clamp(val, 0.4, Math.min(3.6, fp.buildingWidth - item.x - 0.1)));
          if (furnHEl) item.h = round2(clamp(val, 0.4, Math.min(3.2, fp.buildingLength - item.y - 0.1)));
          this.commitFloorplan(next, { label: `Cập nhật kích thước ${item.label}` });
        }
        return;
      }

      // 6) Note text input
      const noteEl = target.closest('[data-s4-ctx-note-text]');
      if (noteEl) {
        const noteId = noteEl.dataset.s4CtxNoteText;
        const val = noteEl.value.trim();
        if (!val) return;
        const next = cloneFloorplan(fp);
        const floor = next.floors.find((f) => f.floorNumber === next.activeFloor);
        const note = floor?.notes.find((n) => n.id === noteId);
        if (note) {
          note.text = val;
          this.commitFloorplan(next, { label: `Sửa ghi chú "${val}"` });
        }
      }
    };

    // Note Form Submit
    this._onSubmit = (event) => {
      const form = event.target.closest('[data-s4-note-form]');
      if (!form) return;
      event.preventDefault();
      const text = form.querySelector('[data-s4-note-field]')?.value?.trim();
      if (text && this.pendingNoteInput) {
        const next = cloneFloorplan(this.getFloorplan());
        const floor = next.floors.find((f) => f.floorNumber === next.activeFloor);
        if (floor) {
          floor.notes.push({
            id: nextFpId('note'),
            x: round2(this.pendingNoteInput.x),
            y: round2(this.pendingNoteInput.y),
            text,
          });
          this.commitFloorplan(next, { label: `Thêm ghi chú "${text}"` });
        }
      }
      this.pendingNoteInput = null;
      this.renderNotePopover();
    };

    // Library Drag & Drop onto 2D Floorplan
    this._onDragStart = (event) => {
      const card = event.target.closest('[data-s4-lib-var]');
      if (!card || !event.dataTransfer) return;
      event.dataTransfer.setData(
        'application/json',
        JSON.stringify({ cat: card.dataset.s4LibCat, variant: card.dataset.s4LibVar })
      );
      event.dataTransfer.effectAllowed = 'copy';
    };

    this._onDragOver = (event) => {
      if (this.aiDrawActive) return;
      event.preventDefault();
      if (event.dataTransfer) event.dataTransfer.dropEffect = 'copy';
    };

    this._onDrop = (event) => {
      if (this.aiDrawActive) return;
      event.preventDefault();
      let payload = null;
      try {
        payload = JSON.parse(event.dataTransfer?.getData('application/json') || 'null');
      } catch {
        payload = null;
      }
      if (!payload) return;
      const pt = this.clientToModel(event.clientX, event.clientY);
      this.placeLibraryComponent(payload.cat, payload.variant, pt.x, pt.y);
    };

    // Pointer Interactions on 2D SVG Canvas (Select, Drag, Resize, Snap-to-Wall, Draw, Pan, Pinch-to-Zoom)
    this._onPointerDown = (event) => {
      if (this.aiDrawActive) return;
      const fp = this.getFloorplan();
      if (fp.viewMode !== '2d') return;

      this.activePointers.set(event.pointerId, { x: event.clientX, y: event.clientY });
      if (this.activePointers.size === 2) {
        const pts = Array.from(this.activePointers.values());
        this.pinchStartDist = Math.hypot(pts[1].x - pts[0].x, pts[1].y - pts[0].y);
        this.pinchStartZoom = this.zoom;
        this.dragState = null;
        return;
      }

      const target = event.target;
      const modelPt = this.clientToModel(event.clientX, event.clientY);
      const floor = fp.floors.find((f) => f.floorNumber === fp.activeFloor);
      if (!floor) return;

      // 1) Pan mode or middle-button
      if (this.panMode || event.button === 1) {
        this.dragState = { kind: 'pan', startX: event.clientX, startY: event.clientY, initPanX: this.panX, initPanY: this.panY };
        this.svgEl.setPointerCapture?.(event.pointerId);
        return;
      }

      // 2) Sims Resize Handle
      const resizeHandle = target.closest('[data-s4-resize-room]');
      if (resizeHandle) {
        event.stopPropagation();
        const room = floor.rooms.find((r) => r.id === resizeHandle.dataset.s4ResizeRoom);
        if (room) {
          this.dragState = {
            kind: 'room-resize',
            roomId: room.id,
            dir: resizeHandle.dataset.s4ResizeDir,
            startModel: modelPt,
            origRect: { x: room.x, y: room.y, w: room.w, h: room.h },
          };
          this.svgEl.setPointerCapture?.(event.pointerId);
        }
        return;
      }

      // 3) Sims Center 4-Way Move Gizmo
      const moveGizmo = target.closest('[data-s4-room-move]');
      if (moveGizmo) {
        event.stopPropagation();
        const room = floor.rooms.find((r) => r.id === moveGizmo.dataset.s4RoomMove);
        if (room) {
          this.dragState = {
            kind: 'room-move',
            roomId: room.id,
            startModel: modelPt,
            origRect: { x: room.x, y: room.y, w: room.w, h: room.h },
          };
          this.svgEl.setPointerCapture?.(event.pointerId);
        }
        return;
      }

      // 4) Placement / Drawing Tools
      const tool = fp.activeTool || 'select';
      if (tool === 'wall') {
        this.dragState = { kind: 'draw-wall', start: { x: roundM(modelPt.x, 0.1), y: roundM(modelPt.y, 0.1) } };
        this.svgEl.setPointerCapture?.(event.pointerId);
        return;
      }
      if (tool === 'room') {
        this.dragState = { kind: 'draw-room', start: { x: roundM(modelPt.x, 0.1), y: roundM(modelPt.y, 0.1) } };
        this.svgEl.setPointerCapture?.(event.pointerId);
        return;
      }
      if (tool === 'dimension') {
        this.dragState = { kind: 'draw-dim', start: { x: roundM(modelPt.x, 0.1), y: roundM(modelPt.y, 0.1) } };
        this.svgEl.setPointerCapture?.(event.pointerId);
        return;
      }
      if (tool === 'text') {
        this.pendingNoteInput = { x: modelPt.x, y: modelPt.y };
        this.renderNotePopover();
        return;
      }
      if (['door', 'window', 'stair', 'furniture'].includes(tool)) {
        const variant =
          fp.activeLibraryVariant ||
          (tool === 'door' ? 'single' : tool === 'window' ? 'casement' : tool === 'stair' ? 'u-shape' : 'bed');
        this.placeLibraryComponent(tool, variant, modelPt.x, modelPt.y);
        return;
      }

      // 5) Direct Item Click / Drag (Opening, Furniture, Stair, Wall, Room, Note, Dimension)
      const itemEl = target.closest('[data-s4-item-type]');
      if (itemEl) {
        const type = itemEl.dataset.s4ItemType;
        const id = itemEl.dataset.s4ItemId;

        if (tool === 'delete') {
          this.deleteEntityByRef({ type, id });
          return;
        }

        // Select item
        const next = cloneFloorplan(fp);
        next.selectedItem = { type, id };
        this.store.setState({ floorplan: next });
        this.renderSvg2D();
        this.renderContextBar();

        // Check layer lock before dragging
        const layerKey =
          type === 'room' ? 'overall' : type === 'opening' ? 'openings' : type === 'wall' ? 'walls' : type === 'stair' ? 'stairs' : type === 'shaft' ? 'shafts' : type === 'furniture' ? 'furniture' : 'notes';
        if (fp.layers?.[layerKey]?.locked) {
          return;
        }

        if (type === 'opening') {
          const op = floor.openings.find((x) => x.id === id);
          if (op) {
            this.dragState = { kind: 'opening', id, orig: { ...op } };
            this.svgEl.setPointerCapture?.(event.pointerId);
          }
        } else if (type === 'furniture') {
          const item = floor.furniture.find((x) => x.id === id);
          if (item) {
            this.dragState = { kind: 'furniture', id, startModel: modelPt, orig: { x: item.x, y: item.y } };
            this.svgEl.setPointerCapture?.(event.pointerId);
          }
        } else if (type === 'stair') {
          const st = floor.stairs.find((x) => x.id === id);
          if (st && !st.locked) {
            this.dragState = { kind: 'stair', id, startModel: modelPt, orig: { x: st.x, y: st.y } };
            this.svgEl.setPointerCapture?.(event.pointerId);
          }
        } else if (type === 'wall') {
          const w = floor.walls.find((x) => x.id === id);
          if (w && !w.isExterior) {
            this.dragState = { kind: 'wall', id, startModel: modelPt, orig: { x1: w.x1, y1: w.y1, x2: w.x2, y2: w.y2 } };
            this.svgEl.setPointerCapture?.(event.pointerId);
          }
        } else if (type === 'room' && tool === 'move') {
          const r = floor.rooms.find((x) => x.id === id);
          if (r) {
            this.dragState = { kind: 'room-move', roomId: r.id, startModel: modelPt, origRect: { x: r.x, y: r.y, w: r.w, h: r.h } };
            this.svgEl.setPointerCapture?.(event.pointerId);
          }
        }
        return;
      }

      // Clicked background -> Deselect or Pan
      if (fp.selectedItem) {
        const next = cloneFloorplan(fp);
        next.selectedItem = null;
        this.store.setState({ floorplan: next });
        this.renderSvg2D();
        this.renderContextBar();
      }
      this.dragState = { kind: 'pan', startX: event.clientX, startY: event.clientY, initPanX: this.panX, initPanY: this.panY };
      this.svgEl.setPointerCapture?.(event.pointerId);
    };

    this._onPointerMove = (event) => {
      if (this.activePointers.has(event.pointerId)) {
        this.activePointers.set(event.pointerId, { x: event.clientX, y: event.clientY });
      }
      if (this.activePointers.size === 2 && this.pinchStartDist) {
        const pts = Array.from(this.activePointers.values());
        const dist = Math.hypot(pts[1].x - pts[0].x, pts[1].y - pts[0].y);
        this.zoom = clamp(this.pinchStartZoom * (dist / this.pinchStartDist), 0.55, 3.4);
        this.renderSvg2D();
        this.renderContextBar();
        return;
      }

      if (!this.dragState) return;
      const fp = this.getFloorplan();
      const floor = fp.floors.find((f) => f.floorNumber === fp.activeFloor);
      if (!floor) return;

      if (this.dragState.kind === 'pan') {
        const rect = this.svgEl.getBoundingClientRect();
        const vb = this.getViewBox();
        const scale = Math.min(rect.width / vb.w, rect.height / vb.h) || 1;
        this.panX = this.dragState.initPanX + (event.clientX - this.dragState.startX) / scale;
        this.panY = this.dragState.initPanY + (event.clientY - this.dragState.startY) / scale;
        this.renderSvg2D();
        this.renderContextBar();
        return;
      }

      const pt = this.clientToModel(event.clientX, event.clientY);

      if (this.dragState.kind === 'room-move') {
        const dx = pt.x - this.dragState.startModel.x;
        const dy = pt.y - this.dragState.startModel.y;
        const cand = {
          x: roundM(this.dragState.origRect.x + dx, 0.1),
          y: roundM(this.dragState.origRect.y + dy, 0.1),
          w: this.dragState.origRect.w,
          h: this.dragState.origRect.h,
        };
        const res = applyRoomResizeOrMove(fp, fp.activeFloor, this.dragState.roomId, cand, 'move');
        this.dragState.lastCandidate = cand;
        this.dragState.lastResult = res;
        this.liveGuides = {
          ghostRect: cand,
          ghostValid: res.ok,
          ghostSwap: Boolean(res.canProposeSwap),
        };
        this.renderSvg2D();
        return;
      }

      if (this.dragState.kind === 'room-resize') {
        const dx = pt.x - this.dragState.startModel.x;
        const dy = pt.y - this.dragState.startModel.y;
        const o = this.dragState.origRect;
        const dir = this.dragState.dir;
        const cand = { ...o };
        if (dir.includes('e')) cand.w = Math.max(1.0, roundM(o.w + dx, 0.1));
        if (dir.includes('s')) cand.h = Math.max(1.0, roundM(o.h + dy, 0.1));
        if (dir.includes('w')) {
          const nw = Math.max(1.0, roundM(o.w - dx, 0.1));
          cand.x = round2(o.x + (o.w - nw));
          cand.w = nw;
        }
        if (dir.includes('n')) {
          const nh = Math.max(1.0, roundM(o.h - dy, 0.1));
          cand.y = round2(o.y + (o.h - nh));
          cand.h = nh;
        }
        const res = applyRoomResizeOrMove(fp, fp.activeFloor, this.dragState.roomId, cand, 'resize');
        this.dragState.lastCandidate = cand;
        this.dragState.lastResult = res;
        this.liveGuides = { ghostRect: cand, ghostValid: res.ok };
        this.renderSvg2D();
        return;
      }

      if (this.dragState.kind === 'opening') {
        const op = floor.openings.find((x) => x.id === this.dragState.id);
        if (!op) return;
        const snap = snapOpeningToNearestWall(floor, pt.x, pt.y, op.width, op.id, 3.0);
        if (snap) {
          op.wallId = snap.wallId;
          op.offsetT = snap.offsetT;
          this.dragState.didMutate = true;
          this.liveGuides = { snapDot: { x: snap.x, y: snap.y } };
          this.renderSvg2D();
          this.renderContextBar();
          this._schedulePip3DSync(fp);
        }
        return;
      }

      if (this.dragState.kind === 'furniture') {
        const item = floor.furniture.find((x) => x.id === this.dragState.id);
        if (!item) return;
        const dx = pt.x - this.dragState.startModel.x;
        const dy = pt.y - this.dragState.startModel.y;
        item.x = roundM(clamp(this.dragState.orig.x + dx, 0.1, fp.buildingWidth - item.w - 0.1), 0.05);
        item.y = roundM(clamp(this.dragState.orig.y + dy, 0.1, fp.buildingLength - item.h - 0.1), 0.05);
        this.dragState.didMutate = true;
        const distInfo = computeFurnitureWallDistances(floor, item, fp);
        this.liveGuides = { wallDistances: { item, ...distInfo } };
        this.renderSvg2D();
        this.renderContextBar();
        this._schedulePip3DSync(fp);
        return;
      }

      if (this.dragState.kind === 'stair') {
        const st = floor.stairs.find((x) => x.id === this.dragState.id);
        if (!st) return;
        const dx = pt.x - this.dragState.startModel.x;
        const dy = pt.y - this.dragState.startModel.y;
        const nx = roundM(clamp(this.dragState.orig.x + dx, 0.1, fp.buildingWidth - st.w - 0.1), 0.1);
        const ny = roundM(clamp(this.dragState.orig.y + dy, 0.1, fp.buildingLength - st.h - 0.1), 0.1);
        // Keep stairs vertically synchronized across all floors!
        fp.floors.forEach((fl) => {
          fl.stairs.forEach((s) => {
            s.x = nx;
            s.y = ny;
          });
        });
        this.dragState.didMutate = true;
        this.renderSvg2D();
        return;
      }

      if (this.dragState.kind === 'wall') {
        const w = floor.walls.find((x) => x.id === this.dragState.id);
        if (!w) return;
        const dx = roundM(pt.x - this.dragState.startModel.x, 0.1);
        const dy = roundM(pt.y - this.dragState.startModel.y, 0.1);
        const isHoriz = Math.abs(this.dragState.orig.y2 - this.dragState.orig.y1) < 0.05;
        if (isHoriz) {
          const ny = clamp(this.dragState.orig.y1 + dy, 0.6, fp.buildingLength - 0.6);
          w.y1 = ny;
          w.y2 = ny;
        } else {
          const nx = clamp(this.dragState.orig.x1 + dx, 0.6, fp.buildingWidth - 0.6);
          w.x1 = nx;
          w.x2 = nx;
        }
        this.dragState.didMutate = true;
        this.renderSvg2D();
        this._schedulePip3DSync(fp);
        return;
      }

      if (this.dragState.kind === 'draw-wall' || this.dragState.kind === 'draw-dim') {
        let ex = roundM(clamp(pt.x, 0, fp.buildingWidth), 0.1);
        let ey = roundM(clamp(pt.y, 0, fp.buildingLength), 0.1);
        // Ortho snap when close to horizontal/vertical
        if (Math.abs(ex - this.dragState.start.x) < 0.25) ex = this.dragState.start.x;
        if (Math.abs(ey - this.dragState.start.y) < 0.25) ey = this.dragState.start.y;
        this.dragState.end = { x: ex, y: ey };
        this.liveGuides = { drawLine: { x1: this.dragState.start.x, y1: this.dragState.start.y, x2: ex, y2: ey } };
        this.renderSvg2D();
        return;
      }

      if (this.dragState.kind === 'draw-room') {
        const ex = roundM(clamp(pt.x, 0, fp.buildingWidth), 0.1);
        const ey = roundM(clamp(pt.y, 0, fp.buildingLength), 0.1);
        const rect = {
          x: Math.min(this.dragState.start.x, ex),
          y: Math.min(this.dragState.start.y, ey),
          w: round2(Math.abs(ex - this.dragState.start.x)),
          h: round2(Math.abs(ey - this.dragState.start.y)),
        };
        this.dragState.rect = rect;
        this.liveGuides = { ghostRect: rect, ghostValid: rect.w >= 1.2 && rect.h >= 1.2 };
        this.renderSvg2D();
      }
    };

    this._onPointerUp = (event) => {
      this.activePointers.delete(event.pointerId);
      if (this.activePointers.size < 2) {
        this.pinchStartDist = null;
      }
      if (!this.dragState) return;
      const ds = this.dragState;
      this.dragState = null;
      this.liveGuides = null;

      const fp = this.getFloorplan();
      const floor = fp.floors.find((f) => f.floorNumber === fp.activeFloor);

      if (ds.kind === 'room-move' || ds.kind === 'room-resize') {
        const res = ds.lastResult;
        if (res?.ok && res.floorplan) {
          this.commitFloorplan(res.floorplan, { label: ds.kind === 'room-move' ? 'Di chuyển phòng' : 'Thay đổi kích thước phòng' });
        } else if (res?.canProposeSwap && res.swapTarget) {
          const srcRoom = floor?.rooms.find((r) => r.id === ds.roomId);
          this.pendingSwapProposal = {
            floorNumber: fp.activeFloor,
            roomAId: ds.roomId,
            roomBId: res.swapTarget.id,
            roomAName: srcRoom?.name || 'Phòng A',
            roomBName: res.swapTarget.name,
          };
          this.renderSwapBar();
          this.renderSvg2D();
        } else if (res && !res.ok) {
          this.showWarning(res.reason || 'Vị trí phòng không hợp lệ — đã hoàn tác về vị trí cũ.', { notifyChat: true });
          this.renderSvg2D();
        } else {
          this.renderSvg2D();
        }
        return;
      }

      if ((ds.kind === 'opening' || ds.kind === 'furniture' || ds.kind === 'stair' || ds.kind === 'wall') && ds.didMutate) {
        this.commitFloorplan(cloneFloorplan(fp), { label: 'Cập nhật vị trí đối tượng' });
        return;
      }

      if (ds.kind === 'draw-wall' && ds.end) {
        const len = Math.hypot(ds.end.x - ds.start.x, ds.end.y - ds.start.y);
        if (len >= 0.4 && floor) {
          const next = cloneFloorplan(fp);
          const nFl = next.floors.find((f) => f.floorNumber === fp.activeFloor);
          const wallId = nextFpId('wall');
          nFl.walls.push({
            id: wallId,
            x1: ds.start.x,
            y1: ds.start.y,
            x2: ds.end.x,
            y2: ds.end.y,
            thickness: 0.11,
            height: nFl.heightM - 0.1,
            isExterior: false,
            isCustom: true,
          });
          next.selectedItem = { type: 'wall', id: wallId };
          this.commitFloorplan(next, { label: 'Vẽ tường ngăn mới' });
        } else {
          this.renderSvg2D();
        }
        return;
      }

      if (ds.kind === 'draw-dim' && ds.end) {
        const len = Math.hypot(ds.end.x - ds.start.x, ds.end.y - ds.start.y);
        if (len >= 0.3 && floor) {
          const next = cloneFloorplan(fp);
          const nFl = next.floors.find((f) => f.floorNumber === fp.activeFloor);
          nFl.dimensions.push({
            id: nextFpId('dim'),
            x1: ds.start.x,
            y1: ds.start.y,
            x2: ds.end.x,
            y2: ds.end.y,
          });
          this.commitFloorplan(next, { label: 'Thêm đường đo kích thước' });
        } else {
          this.renderSvg2D();
        }
        return;
      }

      if (ds.kind === 'draw-room' && ds.rect) {
        if (ds.rect.w >= 1.2 && ds.rect.h >= 1.2 && floor) {
          const next = cloneFloorplan(fp);
          const nFl = next.floors.find((f) => f.floorNumber === fp.activeFloor);
          const roomId = nextFpId('room');
          const newRoom = {
            id: roomId,
            name: 'Phòng mới',
            kind: 'office',
            x: ds.rect.x,
            y: ds.rect.y,
            w: ds.rect.w,
            h: ds.rect.h,
          };
          nFl.rooms.push(newRoom);
          nFl.furniture.push(...generateFurnitureForRoom(newRoom, nFl.floorNumber));
          syncFloorWallsAndOpenings(next, nFl);
          next.selectedItem = { type: 'room', id: roomId };
          this.commitFloorplan(next, { label: 'Tạo phòng mới' });
        } else {
          this.showWarning('Kéo rộng ít nhất 1.2m × 1.2m để tạo phòng mới.');
          this.renderSvg2D();
        }
        return;
      }

      this.renderSvg2D();
    };

    // Mouse Wheel Zoom on 2D SVG
    this._onWheel = (event) => {
      const fp = this.getFloorplan();
      if (fp.viewMode !== '2d') return;
      event.preventDefault();
      const factor = event.deltaY < 0 ? 1.12 : 0.9;
      this.zoom = clamp(this.zoom * factor, 0.55, 3.4);
      this.renderSvg2D();
      this.renderContextBar();
    };

    // Keyboard Arrow Keys to adjust selected room (works in both 3D Isometric & 2D modes)
    this._onKeyDown = (event) => {
      if (this.destroyed || this.aiDrawActive) return;
      const tag = event.target?.tagName?.toLowerCase();
      if (tag === 'input' || tag === 'textarea' || tag === 'select' || event.target?.isContentEditable) return;

      const fp = this.getFloorplan();
      if (fp.displayScope === 'overview') return;

      if (event.key === 'Escape' && fp.selectedItem) {
        const next = cloneFloorplan(fp);
        next.selectedItem = null;
        this._isSyncing = true;
        try {
          this.store.setState({ floorplan: next });
        } finally {
          this._isSyncing = false;
        }
        this.renderAll();
        return;
      }

      if (fp.selectedItem?.type !== 'room') return;
      const dirMap = {
        ArrowUp: 'up',
        ArrowDown: 'down',
        ArrowLeft: 'left',
        ArrowRight: 'right',
      };
      const dir = dirMap[event.key];
      if (dir) {
        event.preventDefault();
        this.handleRoomNudge(fp.selectedItem.id, dir);
      }
    };

    this.rootEl.addEventListener('click', this._onClick);
    this.rootEl.addEventListener('change', this._onChange);
    this.rootEl.addEventListener('submit', this._onSubmit);
    this.rootEl.addEventListener('dragstart', this._onDragStart);
    this.svgLayerEl.addEventListener('dragover', this._onDragOver);
    this.svgLayerEl.addEventListener('drop', this._onDrop);
    this.svgEl.addEventListener('pointerdown', this._onPointerDown);
    this.svgEl.addEventListener('pointermove', this._onPointerMove);
    this.svgEl.addEventListener('pointerup', this._onPointerUp);
    this.svgEl.addEventListener('pointercancel', this._onPointerUp);
    this.svgEl.addEventListener('wheel', this._onWheel, { passive: false });
    window.addEventListener('keydown', this._onKeyDown);
  }

  placeLibraryComponent(category, variant, mx, my) {
    const fp = cloneFloorplan(this.getFloorplan());
    const floor = fp.floors.find((f) => f.floorNumber === fp.activeFloor);
    if (!floor) return;

    if (category === 'door' || category === 'window') {
      const defs = category === 'door' ? DOOR_VARIANTS : WINDOW_VARIANTS;
      const def = defs.find((d) => d.id === variant) || defs[0];
      const snap = snapOpeningToNearestWall(floor, mx, my, def.defaultWidth, null, 3.2);
      if (!snap) {
        this.showWarning('Đưa cửa gần một đoạn tường đủ rộng để tự động bám tường (Snap to Wall).');
        return;
      }
      const id = nextFpId(category === 'door' ? 'door' : 'win');
      floor.openings.push({
        id,
        kind: category,
        variant: def.id,
        label: def.label,
        wallId: snap.wallId,
        offsetT: snap.offsetT,
        width: def.defaultWidth,
        height: def.height,
        sillHeight: def.sill || 0,
        swingSide: 1,
        swingDir: 'in',
        hinge: 'left',
      });
      fp.selectedItem = { type: 'opening', id };
      this.commitFloorplan(fp, { label: `Thêm ${def.label}` });
      this.store.showToast(`Đã gắn ${def.label} vào tường`);
      return;
    }

    if (category === 'stair') {
      const def = STAIR_VARIANTS.find((d) => d.id === variant) || STAIR_VARIANTS[0];
      const nx = roundM(clamp(mx - def.defaultW / 2, 0.1, fp.buildingWidth - def.defaultW - 0.1), 0.1);
      const ny = roundM(clamp(my - def.defaultH / 2, 0.1, fp.buildingLength - def.defaultH - 0.1), 0.1);
      // Update synchronized staircase variant & position across floors
      fp.floors.forEach((fl) => {
        if (fl.stairs.length > 0) {
          fl.stairs[0].variant = def.id;
          fl.stairs[0].label = def.label;
          fl.stairs[0].w = def.defaultW;
          fl.stairs[0].h = def.defaultH;
          fl.stairs[0].x = nx;
          fl.stairs[0].y = ny;
        } else {
          fl.stairs.push({
            id: `stair_f${fl.floorNumber}`,
            variant: def.id,
            label: def.label,
            x: nx,
            y: ny,
            w: def.defaultW,
            h: def.defaultH,
            rotation: 0,
            locked: true,
            syncFloors: true,
          });
        }
      });
      fp.selectedItem = { type: 'stair', id: floor.stairs[0]?.id };
      this.commitFloorplan(fp, { label: `Cập nhật ${def.label} liên tầng` });
      return;
    }

    if (category === 'furniture') {
      const def = FURNITURE_VARIANTS.find((d) => d.id === variant) || FURNITURE_VARIANTS[0];
      const fx = roundM(clamp(mx - def.defaultW / 2, 0.12, fp.buildingWidth - def.defaultW - 0.12), 0.05);
      const fy = roundM(clamp(my - def.defaultH / 2, 0.12, fp.buildingLength - def.defaultH - 0.12), 0.05);
      const hostRoom = floor.rooms.find(
        (r) => mx >= r.x && mx <= r.x + r.w && my >= r.y && my <= r.y + r.h
      );
      const id = nextFpId('furn');
      floor.furniture.push({
        id,
        sku: def.sku,
        subtype: def.subtype || def.id,
        variant: def.id,
        label: def.label,
        dimsLabel: `${def.defaultW.toFixed(2)}×${def.defaultH.toFixed(2)}m`,
        roomId: hostRoom?.id || null,
        x: fx,
        y: fy,
        w: def.defaultW,
        h: def.defaultH,
        heightM: def.heightM || 0.75,
        rotation: 0,
      });
      fp.selectedItem = { type: 'furniture', id };
      this.commitFloorplan(fp, { label: `Đặt ${def.label}` });
    }
  }

  handleRoomNudge(roomId, dir) {
    const fp = this.getFloorplan();
    const floor = fp.floors.find((f) => f.floorNumber === fp.activeFloor);
    const room = floor?.rooms.find((r) => r.id === roomId);
    if (!room) return;

    const step = 0.3;
    const nextRect = { x: room.x, y: room.y, w: room.w, h: room.h };
    if (dir === 'up') {
      nextRect.y = Math.max(0, room.y - step);
      nextRect.h = room.h + (room.y - nextRect.y);
    } else if (dir === 'down') {
      nextRect.h = room.h + step;
    } else if (dir === 'left') {
      nextRect.x = Math.max(0, room.x - step);
      nextRect.w = room.w + (room.x - nextRect.x);
    } else if (dir === 'right') {
      nextRect.w = room.w + step;
    }

    const res = applyRoomResizeOrMove(fp, fp.activeFloor, roomId, nextRect, 'resize');
    if (res.ok && res.floorplan) {
      this.commitFloorplan(res.floorplan, { label: `Mở rộng ${room.name}` });
    } else {
      // Try swap proposal if nudging into an adjacent functional room
      const moveCand = {
        x: dir === 'left' ? room.x - 1.2 : dir === 'right' ? room.x + 1.2 : room.x,
        y: dir === 'up' ? room.y - 1.2 : dir === 'down' ? room.y + 1.2 : room.y,
        w: room.w,
        h: room.h,
      };
      const swapCheck = applyRoomResizeOrMove(fp, fp.activeFloor, roomId, moveCand, 'move');
      if (swapCheck.canProposeSwap && swapCheck.swapTarget) {
        this.pendingSwapProposal = {
          floorNumber: fp.activeFloor,
          roomAId: room.id,
          roomBId: swapCheck.swapTarget.id,
          roomAName: room.name,
          roomBName: swapCheck.swapTarget.name,
        };
        this.renderSwapBar();
      } else {
        this.showWarning(res.reason || 'Không thể mở rộng thêm về hướng này.', { notifyChat: true });
      }
    }
  }

  handleNavAction(action) {
    const fp = this.getFloorplan();
    const is3D =
      (fp.displayScope === 'overview' && fp.overviewMode !== 'sheet') ||
      (fp.displayScope !== 'overview' && fp.viewMode === '3d');

    if (action === 'zoom-in') {
      if (is3D) this.isoEngine?.zoomBy(0.84);
      else {
        this.zoom = clamp(this.zoom * 1.18, 0.55, 3.4);
        this.renderSvg2D();
        this.renderContextBar();
      }
    } else if (action === 'zoom-out') {
      if (is3D) this.isoEngine?.zoomBy(1.18);
      else {
        this.zoom = clamp(this.zoom / 1.18, 0.55, 3.4);
        this.renderSvg2D();
        this.renderContextBar();
      }
    } else if (action === 'pan') {
      this.panMode = !this.panMode;
      this.isoEngine?.setPanMode(this.panMode);
      this.renderRightNav();
    } else if (action === 'rotate') {
      if (is3D) this.isoEngine?.rotateStep(Math.PI / 4);
      else {
        this.viewRotationDeg = (this.viewRotationDeg + 90) % 360;
        this.renderSvg2D();
      }
    } else if (action === 'center' || action === 'fit') {
      if (is3D) {
        this.isoEngine?.setCameraPreset('iso', true);
      } else {
        this.zoom = 1;
        this.panX = 0;
        this.panY = 0;
        if (action === 'fit') this.viewRotationDeg = 0;
        this.renderSvg2D();
        this.renderContextBar();
      }
    } else if (action === 'fullscreen') {
      this.isFullscreen = !this.isFullscreen;
      this.rootEl.classList.toggle('is-fullscreen', this.isFullscreen);
      if (this.expandBtn) {
        this.expandBtn.classList.toggle('is-active', this.isFullscreen);
        const lbl = this.expandBtn.querySelector('span');
        if (lbl) lbl.textContent = this.isFullscreen ? 'Thu nhỏ' : 'Phóng to';
      }
      this.renderRightNav();
      window.requestAnimationFrame(() => {
        this.isoEngine?.resize();
        this.renderSvg2D();
      });
    } else if (action === 'undo') {
      this.store.undo();
      this.renderAll();
    } else if (action === 'redo') {
      this.store.redo();
      this.renderAll();
    }
  }

  handleContextAction(action) {
    const fp = cloneFloorplan(this.getFloorplan());
    const sel = fp.selectedItem;
    if (!sel) return;
    const floor = fp.floors.find((f) => f.floorNumber === fp.activeFloor);
    if (!floor) return;

    if (action === 'delete') {
      this.deleteEntityByRef(sel);
      return;
    }

    if (sel.type === 'opening') {
      const op = floor.openings.find((x) => x.id === sel.id);
      if (!op) return;
      if (action === 'flip-opening') {
        op.swingSide = (op.swingSide || 1) * -1;
        if (op.swingSide === 1) op.hinge = op.hinge === 'left' ? 'right' : 'left';
      } else if (action === 'cycle-variant') {
        const list = op.kind === 'door' ? DOOR_VARIANTS : WINDOW_VARIANTS;
        const idx = list.findIndex((d) => d.id === op.variant);
        const nextDef = list[(idx + 1) % list.length];
        op.variant = nextDef.id;
        op.label = nextDef.label;
      } else if (action === 'widen-opening') {
        op.width = round2(clamp(op.width + 0.1, 0.6, 3.6));
      } else if (action === 'narrow-opening') {
        op.width = round2(clamp(op.width - 0.1, 0.6, 3.6));
      } else if (action === 'duplicate') {
        const clone = { ...op, id: nextFpId(op.kind), offsetT: clamp(op.offsetT + 0.16, 0.12, 0.88) };
        floor.openings.push(clone);
        fp.selectedItem = { type: 'opening', id: clone.id };
      }
      this.commitFloorplan(fp, { label: `Chỉnh sửa ${op.label}` });
      return;
    }

    if (sel.type === 'furniture') {
      const item = floor.furniture.find((x) => x.id === sel.id);
      if (!item) return;
      if (action === 'rotate-item') {
        item.rotation = ((item.rotation || 0) + 90) % 360;
      } else if (action === 'resize-up') {
        item.w = round2(clamp(item.w + 0.15, 0.5, 3.4));
        item.h = round2(clamp(item.h + 0.1, 0.45, 2.8));
      } else if (action === 'resize-down') {
        item.w = round2(clamp(item.w - 0.15, 0.45, 3.4));
        item.h = round2(clamp(item.h - 0.1, 0.4, 2.8));
      } else if (action === 'duplicate') {
        const clone = {
          ...item,
          id: nextFpId('furn'),
          x: round2(clamp(item.x + 0.35, 0.1, fp.buildingWidth - item.w - 0.1)),
          y: round2(clamp(item.y + 0.35, 0.1, fp.buildingLength - item.h - 0.1)),
        };
        floor.furniture.push(clone);
        fp.selectedItem = { type: 'furniture', id: clone.id };
      }
      this.commitFloorplan(fp, { label: `Chỉnh sửa ${item.label}` });
      return;
    }

    if (sel.type === 'stair') {
      const st = floor.stairs.find((x) => x.id === sel.id);
      if (!st) return;
      if (action === 'cycle-stair') {
        const idx = STAIR_VARIANTS.findIndex((s) => s.id === st.variant);
        const nextVar = STAIR_VARIANTS[(idx + 1) % STAIR_VARIANTS.length];
        fp.floors.forEach((fl) => {
          fl.stairs.forEach((s) => {
            s.variant = nextVar.id;
            s.label = nextVar.label;
          });
        });
      } else if (action === 'rotate-stair') {
        fp.floors.forEach((fl) => {
          fl.stairs.forEach((s) => {
            s.rotation = ((s.rotation || 0) + 90) % 360;
          });
        });
      } else if (action === 'toggle-stair-lock') {
        const nextLock = !st.locked;
        fp.floors.forEach((fl) => fl.stairs.forEach((s) => (s.locked = nextLock)));
        fp.layers.stairs = { ...(fp.layers.stairs || { visible: true }), locked: nextLock };
      }
      this.commitFloorplan(fp, { label: 'Cập nhật cầu thang' });
      return;
    }

    if (sel.type === 'wall') {
      const w = floor.walls.find((x) => x.id === sel.id);
      if (!w) return;
      if (action === 'toggle-wall-thick') {
        w.thickness = w.thickness > 0.15 ? 0.11 : 0.22;
        this.commitFloorplan(fp, { label: 'Đổi độ dày tường' });
      }
      return;
    }

    if (sel.type === 'room') {
      const r = floor.rooms.find((x) => x.id === sel.id);
      if (!r) return;
      if (action === 'rotate-room') {
        // Rotate furniture layout inside room 90 deg
        floor.furniture.forEach((item) => {
          if (item.roomId === r.id) item.rotation = ((item.rotation || 0) + 90) % 360;
        });
        this.commitFloorplan(fp, { label: `Xoay bố cục ${r.name}` });
      } else if (action === 'duplicate') {
        // Split room horizontally into two equal rooms
        if (r.h >= 2.6) {
          const halfH = round2(r.h / 2);
          r.h = halfH;
          const dupId = nextFpId('room');
          const dup = {
            id: dupId,
            name: `${r.name} (2)`,
            kind: r.kind,
            x: r.x,
            y: round2(r.y + halfH),
            w: r.w,
            h: halfH,
          };
          floor.rooms.push(dup);
          floor.furniture.push(...generateFurnitureForRoom(dup, floor.floorNumber));
          syncFloorWallsAndOpenings(fp, floor);
          fp.selectedItem = { type: 'room', id: dupId };
          this.commitFloorplan(fp, { label: `Tách đôi ${r.name}` });
        } else {
          this.showWarning('Phòng chưa đủ chiều dài để nhân đôi trong khuôn đất.');
        }
      }
    }
  }

  deleteEntityByRef(ref) {
    const fp = cloneFloorplan(this.getFloorplan());
    const floor = fp.floors.find((f) => f.floorNumber === fp.activeFloor);
    if (!floor || !ref) return;

    if (ref.type === 'opening') {
      floor.openings = floor.openings.filter((o) => o.id !== ref.id);
    } else if (ref.type === 'furniture') {
      floor.furniture = floor.furniture.filter((i) => i.id !== ref.id);
    } else if (ref.type === 'note') {
      floor.notes = floor.notes.filter((n) => n.id !== ref.id);
    } else if (ref.type === 'dimension') {
      floor.dimensions = floor.dimensions.filter((d) => d.id !== ref.id);
    } else if (ref.type === 'wall') {
      const target = floor.walls.find((w) => w.id === ref.id);
      if (target?.isExterior) {
        this.showWarning('Không thể xóa tường bao kết cấu bên ngoài.');
        return;
      }
      floor.walls = floor.walls.filter((w) => w.id !== ref.id);
      floor.openings = floor.openings.filter((o) => o.wallId !== ref.id);
    } else if (ref.type === 'room') {
      if (floor.rooms.length <= 1) {
        this.showWarning('Mỗi tầng cần giữ ít nhất 1 không gian công năng.');
        return;
      }
      floor.rooms = floor.rooms.filter((r) => r.id !== ref.id);
      floor.furniture = floor.furniture.filter((i) => i.roomId !== ref.id);
      syncFloorWallsAndOpenings(fp, floor);
    } else if (ref.type === 'stair' || ref.type === 'shaft') {
      this.showWarning('Cầu thang và trục kỹ thuật liên tầng được khóa bảo vệ.');
      return;
    }

    fp.selectedItem = null;
    this.commitFloorplan(fp, { label: 'Xóa đối tượng mặt bằng' });
  }

  destroy() {
    if (this.destroyed) return;
    this.destroyed = true;
    this.stopAiDrawingSequence();
    if (this.aiChatAnimTimer) window.clearTimeout(this.aiChatAnimTimer);
    if (this.validationTimer) window.clearTimeout(this.validationTimer);
    if (this.isoEngine) {
      this.isoEngine.dispose();
      this.isoEngine = null;
    }
    this.rootEl?.removeEventListener('click', this._onClick);
    this.rootEl?.removeEventListener('change', this._onChange);
    this.rootEl?.removeEventListener('submit', this._onSubmit);
    this.rootEl?.removeEventListener('dragstart', this._onDragStart);
    this.svgLayerEl?.removeEventListener('dragover', this._onDragOver);
    this.svgLayerEl?.removeEventListener('drop', this._onDrop);
    this.svgEl?.removeEventListener('pointerdown', this._onPointerDown);
    this.svgEl?.removeEventListener('pointermove', this._onPointerMove);
    this.svgEl?.removeEventListener('pointerup', this._onPointerUp);
    this.svgEl?.removeEventListener('pointercancel', this._onPointerUp);
    this.svgEl?.removeEventListener('wheel', this._onWheel);
    window.removeEventListener('keydown', this._onKeyDown);
    if (this.mountEl) {
      this.mountEl.innerHTML = '';
    }
  }
}
