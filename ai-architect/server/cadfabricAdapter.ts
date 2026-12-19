import crypto from 'crypto';
import { execFile } from 'child_process';
import fs from 'fs';
import path from 'path';
import { promisify } from 'util';

const execFileAsync = promisify(execFile);

export interface CadFabricProjectSummary {
  id: string;
  name: string;
  projectCode: string;
  buildingType: string;
  dirPath: string;
  latestRev: string;
  revisions: string[];
  siteWidthM: number;
  siteLengthM: number;
  floorsCount: number;
  gfaM2: number;
  hasGlb: boolean;
  hasArchviz: boolean;
  featured: boolean;
  thumbnailUrl: string | null;
}

const MIME_MAP: Record<string, string> = {
  '.png': 'image/png',
  '.jpg': 'image/jpeg',
  '.jpeg': 'image/jpeg',
  '.webp': 'image/webp',
  '.svg': 'image/svg+xml',
  '.glb': 'model/gltf-binary',
  '.gltf': 'model/gltf+json',
  '.pdf': 'application/pdf',
  '.dxf': 'application/dxf',
  '.ifc': 'application/octet-stream',
  '.xlsx': 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
  '.csv': 'text/csv; charset=utf-8',
  '.json': 'application/json; charset=utf-8',
  '.md': 'text/markdown; charset=utf-8',
  '.txt': 'text/plain; charset=utf-8',
  '.mp4': 'video/mp4',
  '.zip': 'application/zip',
};

function round2(n: number): number {
  return Math.round((Number(n) || 0) * 100) / 100;
}

function clamp(v: number, lo: number, hi: number): number {
  return Math.max(lo, Math.min(hi, v));
}

function readJsonSafe<T = any>(filePath: string): T | null {
  try {
    if (!fs.existsSync(filePath)) return null;
    return JSON.parse(fs.readFileSync(filePath, 'utf8')) as T;
  } catch {
    return null;
  }
}

let _cachedBaseCatalogItems: Record<string, any> | null = null;
function getBaseCatalogItems(): Record<string, any> {
  if (_cachedBaseCatalogItems) return _cachedBaseCatalogItems;
  const cands = [
    path.resolve(process.cwd(), '../ai-architect-backend/src/ai_architect_backend/arch_libraries/catalog/base_catalog.json'),
    path.resolve(process.cwd(), 'ai-architect-backend/src/ai_architect_backend/arch_libraries/catalog/base_catalog.json'),
  ];
  for (const p of cands) {
    const doc = readJsonSafe<{ items?: Record<string, any> }>(p);
    if (doc?.items) {
      _cachedBaseCatalogItems = doc.items;
      return _cachedBaseCatalogItems;
    }
  }
  _cachedBaseCatalogItems = {};
  return _cachedBaseCatalogItems;
}

function readTextSafe(filePath: string, maxChars = 4000): string {
  try {
    if (!fs.existsSync(filePath)) return '';
    return fs.readFileSync(filePath, 'utf8').slice(0, maxChars);
  } catch {
    return '';
  }
}

function parseRevNum(revName: string): number {
  const m = /^rev(\d+)$/i.exec(revName);
  return m ? Number(m[1]) : 0;
}

function listProjectRevisions(projectDir: string): string[] {
  const revRoot = path.join(projectDir, 'revisions');
  if (!fs.existsSync(revRoot)) return [];
  try {
    const entries = fs.readdirSync(revRoot, { withFileTypes: true });
    return entries
      .filter((e) => e.isDirectory() && /^rev\d+$/i.test(e.name))
      .map((e) => e.name)
      .filter((rev) => fs.existsSync(path.join(revRoot, rev, 'design_spec.json')))
      .sort((a, b) => parseRevNum(b) - parseRevNum(a));
  } catch {
    return [];
  }
}

export function getMimeTypeForPath(filePath: string): string {
  const ext = path.extname(filePath).toLowerCase();
  return MIME_MAP[ext] || 'application/octet-stream';
}

function formatBytesLabel(filePath: string): string {
  try {
    const sz = fs.statSync(filePath).size;
    if (sz >= 1024 * 1024) {
      return `${(sz / (1024 * 1024)).toFixed(1).replace('.', ',')} MB`;
    }
    return `${Math.max(1, Math.round(sz / 1024))} KB`;
  } catch {
    return '—';
  }
}

export function getRuntimeProjectsRootDir(): string {
  const dir = process.env.AI_ARCHITECT_PROJECTS_ROOT
    ? path.resolve(process.env.AI_ARCHITECT_PROJECTS_ROOT)
    : path.resolve(process.cwd(), '.data', 'projects');
  if (!fs.existsSync(dir)) {
    fs.mkdirSync(dir, { recursive: true });
  }
  return dir;
}

export function getProjectsRootDir(): string {
  return process.env.CADFABRIC_PROJECTS_ROOT
    ? path.resolve(process.env.CADFABRIC_PROJECTS_ROOT)
    : path.resolve(process.cwd(), '..');
}

function getSearchRoots(): string[] {
  const runtimeRoot = getRuntimeProjectsRootDir();
  if (process.env.CADFABRIC_INCLUDE_EXTERNAL_SHOWCASE !== 'true') {
    return [runtimeRoot];
  }
  const baseRoot = getProjectsRootDir();
  const roots = [runtimeRoot, baseRoot];
  const showcaseDir = path.join(baseRoot, 'cadfabric-showcase');
  if (fs.existsSync(showcaseDir)) {
    roots.push(showcaseDir);
  }
  return Array.from(new Set(roots));
}

export function resolveProjectDir(projectId: string): string | null {
  const projects = discoverCadFabricProjects();
  const project = projects.find((p) => p.id === projectId);
  return project ? project.dirPath : null;
}

function versionQuery(projectDir?: string, relPath?: string): string {
  if (!projectDir || !relPath) return '';
  try {
    const full = path.resolve(projectDir, relPath);
    if (full.startsWith(projectDir + path.sep)) {
      return `&v=${Math.floor(fs.statSync(full).mtimeMs)}`;
    }
  } catch {
    // ignore missing/unreadable stat
  }
  return '';
}

function buildAssetUrl(projectId: string, relPath: string, download = false, projectDir?: string): string {
  const base = `/api/cadfabric/projects/${encodeURIComponent(projectId)}/asset?path=${encodeURIComponent(relPath)}`;
  const ver = versionQuery(projectDir, relPath);
  return `${base}${download ? '&download=1' : ''}${ver}`;
}

function buildThumbUrl(projectId: string, relPath: string, width = 480, projectDir?: string): string {
  return `/api/cadfabric/projects/${encodeURIComponent(projectId)}/thumb?path=${encodeURIComponent(relPath)}&w=${width}${versionQuery(projectDir, relPath)}`;
}

function findFirstExisting(projectDir: string, candidates: string[]): string | null {
  for (const rel of candidates) {
    const full = path.resolve(projectDir, rel);
    if (full.startsWith(projectDir + path.sep) && fs.existsSync(full) && fs.statSync(full).isFile()) {
      return rel;
    }
  }
  return null;
}

export function discoverCadFabricProjects(): CadFabricProjectSummary[] {
  const seenDirs = new Set<string>();
  const projects: CadFabricProjectSummary[] = [];

  for (const root of getSearchRoots()) {
    if (!fs.existsSync(root)) continue;
    let entries: fs.Dirent[] = [];
    try {
      entries = fs.readdirSync(root, { withFileTypes: true });
    } catch {
      continue;
    }

    for (const ent of entries) {
      if (!ent.isDirectory() || ent.name.startsWith('.')) continue;
      const dirPath = path.resolve(root, ent.name);
      if (seenDirs.has(dirPath)) continue;
      seenDirs.add(dirPath);

      const revisions = listProjectRevisions(dirPath);
      if (revisions.length === 0) continue;

      const latestRev = revisions[0];
      const revDir = path.join(dirPath, 'revisions', latestRev);
      const spec = readJsonSafe(path.join(revDir, 'design_spec.json'));
      if (!spec || typeof spec !== 'object') continue;

      const areas = readJsonSafe(path.join(revDir, 'cost', 'areas.json'));
      const nonRoofStoreys = (spec.storeys || []).filter((s: any) => !s.is_roof);
      const siteW = round2((spec.site?.width_mm || 5000) / 1000);
      const siteL = round2((spec.site?.depth_mm || 18000) / 1000);
      const gfaM2 = round2(areas?.gross_floor_area_m2 || siteW * siteL * Math.max(1, nonRoofStoreys.length) * 0.85);

      const id = ent.name;
      const thumbRel = findFirstExisting(dirPath, [
        `revisions/${latestRev}/sovereign_studio/renders/final_01_hero_front_192spp.png`,
        `revisions/${latestRev}/sovereign_studio/renders/01_hero_front.png`,
        `revisions/${latestRev}/ai_architect/01_facade_standalone.png`,
        `revisions/${latestRev}/archviz/renders/final/01_facade_shift_lens.png`,
        `revisions/${latestRev}/archviz/renders/photoreal_hero/01_facade_shift_lens.png`,
        `revisions/${latestRev}/renders/01_facade_shift_lens.png`,
        `revisions/${latestRev}/renders/02_axonometric_3d.png`,
      ]);
      const glbRel = findFirstExisting(dirPath, [
        `revisions/${latestRev}/sovereign_studio/sovereign_scene.glb`,
        `revisions/${latestRev}/ai_architect/building_standalone.glb`,
        `revisions/${latestRev}/build/building_visual_full.glb`,
        `revisions/${latestRev}/build/building.glb`,
      ]);
      const hasArchviz = Boolean(
        findFirstExisting(dirPath, [
          `revisions/${latestRev}/sovereign_studio/renders/final_01_hero_front_192spp.png`,
          `revisions/${latestRev}/ai_architect/01_facade_standalone.png`,
          `revisions/${latestRev}/archviz/renders/final/01_facade_shift_lens.png`,
          `revisions/${latestRev}/archviz/renders/final/04_shopfront_eyelevel.png`,
        ])
      );

      const featured = false;

      projects.push({
        id,
        name: spec.name || id,
        projectCode: spec.project_id || id.toUpperCase(),
        buildingType: spec.building_type || 'architecture',
        dirPath,
        latestRev,
        revisions,
        siteWidthM: siteW,
        siteLengthM: siteL,
        floorsCount: nonRoofStoreys.length || 1,
        gfaM2,
        hasGlb: Boolean(glbRel),
        hasArchviz,
        featured,
        thumbnailUrl: thumbRel ? buildThumbUrl(id, thumbRel, 480, dirPath) : null,
      });
    }
  }

  projects.sort((a, b) => {
    if (a.hasArchviz !== b.hasArchviz) return a.hasArchviz ? -1 : 1;
    return a.name.localeCompare(b.name, 'vi');
  });

  return projects;
}

export function resolveProjectAssetPath(projectId: string, relPath: string): string | null {
  const projects = discoverCadFabricProjects();
  const project = projects.find((p) => p.id === projectId);
  if (!project) return null;

  const cleaned = String(relPath || '').replace(/\\/g, '/').trim();
  if (!cleaned || cleaned.includes('\0')) return null;

  const projectRoot = path.resolve(project.dirPath);
  const target = path.resolve(projectRoot, cleaned);
  if (!target.startsWith(projectRoot + path.sep)) return null;

  try {
    const stat = fs.statSync(target);
    if (!stat.isFile()) return null;
    return target;
  } catch {
    return null;
  }
}

function mapSpaceKindToFloorplanKind(kind: string, name: string): string {
  const k = String(kind || '').toLowerCase();
  const n = String(name || '').toLowerCase();
  if (k === 'courtyard') return 'rearyard';
  if (k === 'stair_hall') return 'corridor';
  if (k === 'wc') return 'wc';
  if (k === 'balcony' || k === 'terrace') return 'balcony';
  if (k === 'laundry') return 'laundry';
  if (k === 'kitchen_dining' || n.includes('bếp')) return 'kitchen';
  if (k === 'dining_shop' || n.includes('sảnh') || n.includes('phục vụ') || n.includes('vip')) return 'living';
  if (n.includes('thờ')) return 'worship';
  if (n.includes('ngủ')) return 'bedroom';
  return 'living';
}

function mapFixtureSkuToCategory(
  sku: string,
  fx?: any
): { variant: string; subtype: string; label: string; w: number; h: number; heightM: number } {
  const s = String(sku || '').toUpperCase();
  const catItem = getBaseCatalogItems()[String(sku || '')] || {};
  const sizeMm = Array.isArray(fx?.size_mm) && fx.size_mm.length >= 3
    ? fx.size_mm
    : Array.isArray(catItem.bbox_mm) && catItem.bbox_mm.length >= 3
    ? catItem.bbox_mm
    : null;

  let subtype = String(fx?.subtype || '').trim().toLowerCase();
  let defaultLabel = 'Nội thất';
  let defW = 1.2;
  let defH = 0.6;
  let defZ = 0.75;

  if (s.includes('TOILET')) {
    subtype = subtype || 'toilet';
    defaultLabel = 'Bồn cầu 1 khối';
    defW = 0.39; defH = 0.7; defZ = 0.73;
  } else if (s.includes('BASIN') || s.includes('LAVABO')) {
    subtype = subtype || 'basin';
    defaultLabel = 'Lavabo tủ gương';
    defW = 0.6; defH = 0.46; defZ = 0.82;
  } else if (s.includes('SHOWER')) {
    subtype = subtype || 'shower';
    defaultLabel = 'Sen tắm đứng';
    defW = 0.9; defH = 0.9; defZ = 2.1;
  } else if (s.includes('BED-SINGLE')) {
    subtype = subtype || 'bed_single';
    defaultLabel = 'Giường đơn 1.2m';
    defW = 1.2; defH = 2.0; defZ = 0.9;
  } else if (s.includes('BED-QUEEN')) {
    subtype = subtype || 'bed';
    defaultLabel = 'Giường Queen 1.6m';
    defW = 1.6; defH = 2.0; defZ = 0.95;
  } else if (s.includes('BED')) {
    subtype = subtype || 'bed';
    defaultLabel = 'Giường đôi 1.8m';
    defW = 1.8; defH = 2.05; defZ = 0.95;
  } else if (s.includes('WARDROBE')) {
    subtype = subtype || 'wardrobe';
    defaultLabel = s.includes('1600') ? 'Tủ áo 1.6m' : 'Tủ áo 2.4m';
    defW = s.includes('1600') ? 1.6 : 2.4; defH = 0.6; defZ = 2.4;
  } else if (s.includes('VIP-ROUND')) {
    subtype = subtype || 'dining';
    defaultLabel = 'Bàn tròn VIP 10 ghế';
    defW = 1.8; defH = 1.8; defZ = 0.76;
  } else if (s.includes('DINING-TABLE')) {
    subtype = subtype || 'dining';
    defaultLabel = s.includes('8SEAT') ? 'Bàn ăn 8 ghế' : 'Bàn ăn 4 ghế';
    defW = s.includes('8SEAT') ? 2.2 : 1.2; defH = s.includes('8SEAT') ? 0.95 : 0.75; defZ = 0.75;
  } else if (s.includes('TEA-LOWTABLE')) {
    subtype = subtype || 'sofa';
    defaultLabel = 'Bộ bàn trà 6 chỗ';
    defW = 1.6; defH = 0.85; defZ = 0.68;
  } else if (s.includes('SOFA') || s.includes('LOBBY-LOUNGE')) {
    subtype = subtype || 'sofa';
    defaultLabel = 'Sofa phòng khách';
    defW = 2.6; defH = 1.65; defZ = 0.82;
  } else if (s.includes('STEAMER-COUNTER')) {
    subtype = subtype || 'kitchen';
    defaultLabel = 'Quầy bếp Inox 2.2m';
    defW = 2.2; defH = 0.75; defZ = 0.85;
  } else if (s.includes('ISLAND')) {
    subtype = subtype || 'kitchen';
    defaultLabel = 'Đảo bếp 2.2m';
    defW = 2.2; defH = 0.9; defZ = 0.88;
  } else if (s.includes('PANTRY') || s.includes('KIT-')) {
    subtype = subtype || 'kitchen';
    defaultLabel = 'Tủ bếp 2.8m';
    defW = 2.8; defH = 0.6; defZ = 0.86;
  } else if (s.includes('DESK') || s.includes('MEETING')) {
    subtype = subtype || 'desk';
    defaultLabel = s.includes('1200') ? 'Bàn làm việc 1.2m' : 'Bàn làm việc';
    defW = 1.2; defH = 0.6; defZ = 0.75;
  } else if (s.includes('TV-')) {
    subtype = subtype || 'tv_console';
    defaultLabel = 'Kệ TV 2.8m';
    defW = 2.8; defH = 0.42; defZ = 0.52;
  } else if (s.includes('ALTAR')) {
    subtype = subtype || 'altar';
    defaultLabel = 'Án gian thờ';
    defW = 1.75; defH = 0.81; defZ = 1.27;
  } else if (s.includes('ARMCHAIR')) {
    subtype = subtype || 'armchair';
    defaultLabel = 'Ghế đọc sách';
    defW = 0.82; defH = 0.84; defZ = 0.82;
  } else {
    subtype = subtype || 'cabinet';
    defaultLabel = String(fx?.label || fx?.name || 'Tủ / Kệ nội thất');
  }

  const w = sizeMm ? round2(Math.max(0.25, Number(sizeMm[0]) / 1000)) : defW;
  const h = sizeMm ? round2(Math.max(0.25, Number(sizeMm[1]) / 1000)) : defH;
  const heightM = sizeMm ? round2(Math.max(0.3, Number(sizeMm[2]) / 1000)) : defZ;
  const label = String(fx?.label || fx?.name || defaultLabel);

  return { variant: subtype, subtype, label, w, h, heightM };
}

function buildMappedFloorplan(spec: any, projectId: string, rev: string, areas: any) {
  const siteW = round2((spec.site?.width_mm || 5000) / 1000);
  const siteL = round2((spec.site?.depth_mm || 18000) / 1000);
  const nonRoofStoreys = (spec.storeys || []).filter((s: any) => !s.is_roof);

  const floors = nonRoofStoreys.map((storey: any, idx: number) => {
    const floorNumber = idx + 1;
    const storeyId = storey.id;

    // Note: design_spec.json has y=0 at street front and y=siteL at rear.
    // floorplanModel.js expects y=0 at rear and y=buildingLength at street front.
    const rooms = (spec.spaces || [])
      .filter((sp: any) => sp.storey_id === storeyId && Array.isArray(sp.rect_mm))
      .map((sp: any) => {
        const [rx, ry, rw, rh] = sp.rect_mm.map((v: number) => v / 1000);
        const fpX = round2(rx);
        const fpY = round2(siteL - ry - rh);
        const w = round2(rw);
        const h = round2(rh);
        const kind = mapSpaceKindToFloorplanKind(sp.kind, sp.name);
        return {
          id: sp.id,
          name: sp.name,
          kind,
          x: clamp(fpX, 0, Math.max(0, siteW - 0.3)),
          y: clamp(fpY, 0, Math.max(0, siteL - 0.3)),
          w: Math.max(0.5, w),
          h: Math.max(0.5, h),
          locked: false,
          area: round2(w * h),
        };
      });

    const wallIdToMapped = new Map<string, any>();
    const walls = (spec.walls || [])
      .filter((w: any) => w.storey_id === storeyId && Array.isArray(w.start_mm) && Array.isArray(w.end_mm))
      .map((w: any) => {
        const x1 = round2(w.start_mm[0] / 1000);
        const y1 = round2(siteL - w.start_mm[1] / 1000);
        const x2 = round2(w.end_mm[0] / 1000);
        const y2 = round2(siteL - w.end_mm[1] / 1000);
        const mapped = {
          id: w.id,
          x1,
          y1,
          x2,
          y2,
          thickness: round2((w.thickness_mm || 110) / 1000),
          height: round2((w.height_mm || storey.height_mm || 3400) / 1000),
          isExterior: Boolean(w.is_exterior),
        };
        wallIdToMapped.set(w.id, { raw: w, mapped });
        return mapped;
      });

    const openings = (spec.openings || [])
      .filter((op: any) => op.storey_id === storeyId)
      .map((op: any) => {
        const host = wallIdToMapped.get(op.host_wall_id);
        if (!host) return null;
        const raw = host.raw;
        const dx = (raw.end_mm[0] - raw.start_mm[0]) / 1000;
        const dy = (raw.end_mm[1] - raw.start_mm[1]) / 1000;
        const wallLen = Math.hypot(dx, dy);
        if (wallLen < 0.2) return null;

        const widthM = clamp(round2((op.width_mm || 900) / 1000), 0.5, Math.max(0.6, wallLen - 0.1));
        const offM = (op.offset_mm || 0) / 1000;
        const centerDist = clamp(offM + widthM / 2, widthM / 2 + 0.02, wallLen - widthM / 2 - 0.02);
        const offsetRatio = clamp(centerDist / wallLen, 0.08, 0.92);
        const isWindow = String(op.kind || '').toLowerCase() === 'window';

        return {
          id: op.id,
          kind: isWindow ? 'window' : 'door',
          variant: widthM >= 2.0 ? 'glass' : widthM >= 1.4 ? 'double' : 'single',
          wallId: host.mapped.id,
          offsetT: round2(offsetRatio),
          width: widthM,
          height: round2((op.height_mm || (isWindow ? 1400 : 2200)) / 1000),
          sill: isWindow ? round2((op.sill_height_mm ?? op.sill_mm ?? 900) / 1000) : 0,
          swingSide: 1,
          hinge: 'left',
          label: op.sku || (isWindow ? 'Cửa sổ' : 'Cửa đi'),
        };
      })
      .filter(Boolean);

    const stairs = (spec.stairs || [])
      .filter((st: any) => st.storey_id === storeyId && Array.isArray(st.rect_mm))
      .map((st: any) => {
        const [sx, sy, sw, sh] = st.rect_mm.map((v: number) => v / 1000);
        return {
          id: st.id,
          variant: 'u-shape',
          label: `Cầu thang ${st.num_risers || 21} bậc`,
          x: round2(sx),
          y: round2(siteL - sy - sh),
          w: round2(sw),
          h: round2(sh),
          rotation: 0,
          locked: true,
          syncFloors: true,
        };
      });

    const shafts = (spec.mep_shafts || []).map((sh: any) => {
      const [sx, sy, sw, shh] = (sh.rect_mm || [200, 8000, 450, 450]).map((v: number) => v / 1000);
      return {
        id: `${sh.id}-${storeyId}`,
        label: sh.id.includes('EXHAUST') ? 'Hộp hút khói bếp' : 'Trục kỹ thuật nước',
        x: round2(sx),
        y: round2(siteL - sy - shh),
        w: Math.max(0.35, round2(sw)),
        h: Math.max(0.35, round2(shh)),
      };
    });

    const roomById = new Map<string, any>();
    rooms.forEach((r: any) => {
      if (r?.id) roomById.set(r.id, r);
    });

    const furniture = (spec.fixtures || [])
      .filter((fx: any) => {
        if (fx.storey_id !== storeyId || !Array.isArray(fx.pos_mm)) return false;
        const skuU = String(fx.sku || '').toUpperCase();
        if (skuU.startsWith('LIGHT-') || skuU.startsWith('MEP-')) return false;
        return true;
      })
      .map((fx: any) => {
        const meta = mapFixtureSkuToCategory(fx.sku, fx);
        const rotDeg = Number(fx.rot_deg) || 0;
        const swapRot = Math.abs(rotDeg) % 180 === 90;
        const effW = swapRot ? meta.h : meta.w;
        const effH = swapRot ? meta.w : meta.h;
        let cx = fx.pos_mm[0] / 1000;
        let cy = siteL - fx.pos_mm[1] / 1000;
        const hostRoom = fx.space_id ? roomById.get(fx.space_id) : null;
        if (hostRoom) {
          const rPad = 0.04;
          const minCx = hostRoom.x + effW / 2 + rPad;
          const maxCx = hostRoom.x + hostRoom.w - effW / 2 - rPad;
          const minCy = hostRoom.y + effH / 2 + rPad;
          const maxCy = hostRoom.y + hostRoom.h - effH / 2 - rPad;
          if (minCx <= maxCx) cx = clamp(cx, minCx, maxCx);
          else cx = clamp(cx, hostRoom.x + 0.1, hostRoom.x + hostRoom.w - 0.1);
          if (minCy <= maxCy) cy = clamp(cy, minCy, maxCy);
          else cy = clamp(cy, hostRoom.y + 0.1, hostRoom.y + hostRoom.h - 0.1);
        } else {
          cx = clamp(cx, effW / 2 + 0.05, Math.max(effW / 2 + 0.05, siteW - effW / 2 - 0.05));
          cy = clamp(cy, effH / 2 + 0.05, Math.max(effH / 2 + 0.05, siteL - effH / 2 - 0.05));
        }
        return {
          id: fx.id,
          ifcGuid: fx.ifc_guid || undefined,
          sku: fx.sku || undefined,
          roomId: fx.space_id || undefined,
          variant: meta.variant,
          subtype: meta.subtype,
          label: meta.label,
          dimsLabel: `${meta.w.toFixed(2)}×${meta.h.toFixed(2)}m`,
          x: round2(cx - meta.w / 2),
          y: round2(cy - meta.h / 2),
          w: meta.w,
          h: meta.h,
          heightM: meta.heightM,
          rotation: rotDeg,
        };
      });

    const storeyAreaInfo = (areas?.storeys || []).find((a: any) => a.storey_id === storeyId);
    const totalArea = round2(storeyAreaInfo?.gross_area_m2 || rooms.reduce((s: number, r: any) => s + r.area, 0));

    const bpZones = Array.isArray(spec.blueprint_3d?.floorplanZones)
      ? spec.blueprint_3d.floorplanZones.filter((z: any) => Number(z.floor || 1) === floorNumber)
      : [];
    const bimCols2d = (spec.columns || [])
      .filter((col: any) => col.storey_id === storeyId && Array.isArray(col.center_mm))
      .map((col: any) => [
        round2(col.center_mm[0] / 1000),
        round2(siteL - col.center_mm[1] / 1000),
      ]);
    const bpCols2d = Array.isArray(spec.blueprint_3d?.structuralColumns2d) && floorNumber === 1
      ? spec.blueprint_3d.structuralColumns2d
      : [];

    return {
      floorNumber,
      name: storey.name || `Tầng ${floorNumber}`,
      heightM: round2((storey.height_mm || 3400) / 1000),
      ceilingHeight: round2((storey.height_mm || 3400) / 1000),
      rooms,
      architecturalZones: bpZones,
      structuralColumns: [...bimCols2d, ...bpCols2d],
      walls,
      openings,
      stairs,
      shafts,
      furniture,
      skylights: [],
      plants: [],
      dimensions: [],
      notes: [
        {
          id: `note-${storeyId}`,
          text: `${storey.name} · ${totalArea} m² (AI Architect ${rev})`,
          x: round2(siteW * 0.5),
          y: -1.4,
        },
      ],
    };
  });

  return {
    version: 3,
    source: 'cadfabric',
    projectId,
    rev,
    buildingWidth: siteW,
    buildingLength: siteL,
    activeFloor: 1,
    displayScope: 'floor',
    overviewMode: 'sheet',
    viewMode: '2d',
    activeTool: 'select',
    showUnderlay: false,
    showFurniture: true,
    showDimensions: true,
    snapEnabled: true,
    gridStep: 0.1,
    designedFloors: [],
    allFloorsCompleted: false,
    selectedItem: null,
    layers: {
      boundary: { visible: true, locked: true },
      overall: { visible: true, locked: false },
      walls: { visible: true, locked: false },
      openings: { visible: true, locked: false },
      stairs: { visible: true, locked: true },
      furniture: { visible: true, locked: false },
      dimensions: { visible: true, locked: false },
      notes: { visible: true, locked: false },
      shafts: { visible: true, locked: true },
    },
    floors,
    validationIssues: [],
    lastUpdatedAt: Date.now(),
  };
}

function buildCadModel(spec: any) {
  const widthM = round2((spec.site?.width_mm || 5000) / 1000);
  const depthM = round2((spec.site?.depth_mm || 18000) / 1000);

  const storeys = (spec.storeys || []).map((st: any, index: number) => ({
    id: st.id,
    name: st.name || st.id,
    index,
    elevationM: round2((st.elevation_mm || 0) / 1000),
    heightM: round2((st.height_mm || 3400) / 1000),
    isRoof: Boolean(st.is_roof),
  }));

  const storeyElevMap = new Map<string, number>();
  const storeyHeightMap = new Map<string, number>();
  storeys.forEach((s: any) => {
    storeyElevMap.set(s.id, s.elevationM);
    storeyHeightMap.set(s.id, s.heightM);
  });

  const xAxes = (spec.grids?.x_axes || []).map((ax: any) => ({
    label: ax.label,
    m: round2((ax.coord_mm || 0) / 1000),
  }));
  const yAxes = (spec.grids?.y_axes || []).map((ax: any) => ({
    label: ax.label,
    m: round2((ax.coord_mm || 0) / 1000),
  }));

  const slabs = (spec.slabs || []).map((sl: any) => ({
    id: sl.id,
    storeyId: sl.storey_id,
    elevationM: storeyElevMap.get(sl.storey_id) ?? 0,
    rectM: (sl.rect_mm || [0, 0, 5000, 16500]).map((v: number) => round2(v / 1000)),
    thicknessM: round2((sl.thickness_mm || 120) / 1000),
    voidRectsM: (sl.void_rects_mm || []).map((vr: number[]) => vr.map((v) => round2(v / 1000))),
  }));

  const walls = (spec.walls || []).map((w: any) => ({
    id: w.id,
    storeyId: w.storey_id,
    elevationM: storeyElevMap.get(w.storey_id) ?? 0,
    x1: round2((w.start_mm?.[0] || 0) / 1000),
    y1: round2((w.start_mm?.[1] || 0) / 1000),
    x2: round2((w.end_mm?.[0] || 0) / 1000),
    y2: round2((w.end_mm?.[1] || 0) / 1000),
    thicknessM: round2((w.thickness_mm || 200) / 1000),
    heightM: w.height_mm ? round2(w.height_mm / 1000) : (storeyHeightMap.get(w.storey_id) ?? 3.4),
    isExterior: Boolean(w.is_exterior),
  }));

  const wallById = new Map<string, any>();
  walls.forEach((w: any) => wallById.set(w.id, w));

  const openings = (spec.openings || [])
    .map((op: any) => {
      const host = wallById.get(op.host_wall_id);
      if (!host) return null;
      return {
        id: op.id,
        storeyId: op.storey_id,
        elevationM: storeyElevMap.get(op.storey_id) ?? 0,
        hostWallId: op.host_wall_id,
        kind: String(op.kind || 'door').toLowerCase(),
        sku: op.sku || op.id,
        offsetM: round2((op.offset_mm || 0) / 1000),
        widthM: round2((op.width_mm || 900) / 1000),
        heightM: round2((op.height_mm || 2200) / 1000),
        sillM: String(op.kind || '').toLowerCase() === 'window' ? round2((op.sill_height_mm ?? op.sill_mm ?? 900) / 1000) : 0,
        wall: { x1: host.x1, y1: host.y1, x2: host.x2, y2: host.y2, thicknessM: host.thicknessM },
      };
    })
    .filter(Boolean);

  const spaces = (spec.spaces || []).map((sp: any) => ({
    id: sp.id,
    storeyId: sp.storey_id,
    elevationM: storeyElevMap.get(sp.storey_id) ?? 0,
    name: sp.name,
    kind: sp.kind,
    rectM: (sp.rect_mm || [0, 0, 2000, 2000]).map((v: number) => round2(v / 1000)),
  }));

  const stairs = (spec.stairs || []).map((st: any) => ({
    id: st.id,
    storeyId: st.storey_id,
    elevationM: storeyElevMap.get(st.storey_id) ?? 0,
    rectM: (st.rect_mm || [3100, 5900, 1700, 5650]).map((v: number) => round2(v / 1000)),
    layout: st.layout || 'u_turn_y',
    numRisers: Number(st.num_risers) || 21,
    totalRiseM: round2((st.total_rise_mm || 3500) / 1000),
  }));

  const railings = (spec.railings || []).map((r: any) => ({
    id: r.id,
    storeyId: r.storey_id,
    elevationM: storeyElevMap.get(r.storey_id) ?? 0,
    x1: round2((r.start_mm?.[0] || 0) / 1000),
    y1: round2((r.start_mm?.[1] || 0) / 1000),
    x2: round2((r.end_mm?.[0] || 0) / 1000),
    y2: round2((r.end_mm?.[1] || 0) / 1000),
    heightM: round2((r.height_mm || 1100) / 1000),
    style: r.style || 'tempered_glass',
  }));

  const facadeElements = (spec.facade_elements || []).map((fe: any) => ({
    id: fe.id,
    storeyId: fe.storey_id,
    kind: fe.kind,
    name: fe.name,
    bboxMinM: (fe.bbox_min_mm || [0, 0, 0]).map((v: number) => round2(v / 1000)),
    bboxMaxM: (fe.bbox_max_mm || [1000, 1000, 1000]).map((v: number) => round2(v / 1000)),
  }));

  const footings = (spec.footings || []).map((ft: any) => ({
    id: ft.id,
    rectM: (ft.rect_mm || [0, 0, 1000, 500]).map((v: number) => round2(v / 1000)),
    thicknessM: round2((ft.thickness_mm || 600) / 1000),
    topZM: round2((ft.top_z_mm ?? -350) / 1000),
    foundationType: ft.foundation_type || 'pile_cap',
  }));

  const columns = (spec.columns || []).map((col: any) => {
    const st = storeys.find((s: any) => s.id === col.storey_id);
    return {
      id: col.id,
      storeyId: col.storey_id,
      elevationM: st?.elevationM ?? 0,
      heightM: st?.heightM ?? 3.4,
      cx: round2((col.center_mm?.[0] || 0) / 1000),
      cy: round2((col.center_mm?.[1] || 0) / 1000),
      sx: round2((col.size_mm?.[0] || 200) / 1000),
      sy: round2((col.size_mm?.[1] || 300) / 1000),
    };
  });

  const beams = (spec.beams || []).map((bm: any) => {
    const st = storeys.find((s: any) => s.id === bm.storey_id);
    const elev = (st?.elevationM ?? 0) + (st?.heightM ?? 3.4);
    return {
      id: bm.id,
      storeyId: bm.storey_id,
      topZM: round2(elev),
      x1: round2((bm.start_mm?.[0] || 0) / 1000),
      y1: round2((bm.start_mm?.[1] || 0) / 1000),
      x2: round2((bm.end_mm?.[0] || 0) / 1000),
      y2: round2((bm.end_mm?.[1] || 0) / 1000),
      w: round2((bm.size_mm?.[0] || 200) / 1000),
      h: round2((bm.size_mm?.[1] || 400) / 1000),
    };
  });

  const mepShafts = (spec.mep_shafts || []).map((sh: any) => ({
    id: sh.id,
    rectM: (sh.rect_mm || [200, 8150, 500, 350]).map((v: number) => round2(v / 1000)),
  }));

  const r3 = (v: number) => Math.round((Number(v || 0) / 1000) * 1000) / 1000;
  const mepRuns = (spec.mep_runs || []).map((r: any) => ({
    id: r.id,
    storeyId: r.storey_id,
    system: r.system,
    diameterM: Math.max(0.02, r3(r.diameter_mm || 40)),
    slopePct: Number(r.slope_pct) || 0,
    installMode: String(r.install_mode || ''),
    startM: (r.start_mm || [0, 0, 0]).map((v: number) => r3(v)),
    endM: (r.end_mm || [0, 0, 1000]).map((v: number) => r3(v)),
  }));

  const mepFittings = (spec.mep_fittings || []).map((ft: any) => ({
    id: ft.id,
    storeyId: ft.storey_id,
    system: ft.system,
    kind: ft.kind,
    posM: (ft.pos_mm || [0, 0, 0]).map((v: number) => r3(v)),
  }));

  const elecPanels = (spec.elec_panels || []).map((ep: any) => ({
    id: ep.id,
    storeyId: ep.storey_id,
    name: ep.name,
    breaker: ep.breaker || '',
    feederCable: ep.feeder_cable || '',
    installMode: String(ep.install_mode || 'RECESSED_IN_WALL'),
    wallNormal: Array.isArray(ep.wall_normal) ? ep.wall_normal.map((v: number) => Number(v) || 0) : null,
    posM: (ep.pos_mm || [1150, 8300, 1500]).map((v: number) => r3(v)),
  }));

  const rawElecRuns = spec.elec_runs || [];
  const elecRuns = rawElecRuns.map((r: any) => ({
    id: r.id,
    storeyId: r.storey_id,
    circuitType: r.circuit_type,
    diameterM: Math.max(0.016, r3(r.diameter_mm || 20)),
    installMode: String(r.install_mode || ''),
    startM: (r.start_mm || [0, 0, 0]).map((v: number) => r3(v)),
    endM: (r.end_mm || [0, 0, 1000]).map((v: number) => r3(v)),
  }));

  const elecDevices = (spec.elec_devices || []).map((d: any) => ({
    id: d.id,
    storeyId: d.storey_id,
    spaceId: d.space_id,
    kind: d.kind,
    label: d.label || d.kind,
    unitType: d.unit_type || null,
    installMode: String(d.install_mode || 'FLUSH_IN_WALL'),
    wallNormal: Array.isArray(d.wall_normal) ? d.wall_normal.map((v: number) => Number(v) || 0) : null,
    chaseXyM: Array.isArray(d.chase_xy_mm) ? d.chase_xy_mm.map((v: number) => r3(v)) : null,
    posM: (d.pos_mm || [0, 0, 0]).map((v: number) => r3(v)),
    powerW: Number(d.power_w) || 0,
  }));

  const mepEquipment = (spec.mep_equipment || []).map((eq: any) => ({
    id: eq.id,
    kind: eq.kind,
    storeyId: eq.storey_id,
    label: eq.label || eq.kind,
    description: eq.description || '',
    posM: (eq.pos_mm || [0, 0, 0]).map((v: number) => r3(v)),
    sizeM: (eq.size_mm || [600, 600, 600]).map((v: number) => r3(v)),
    portsM: eq.ports_mm
      ? Object.fromEntries(
          Object.entries(eq.ports_mm).map(([pk, pv]: [string, any]) => [
            pk,
            Array.isArray(pv) ? pv.map((v: number) => r3(v)) : [0, 0, 0],
          ])
        )
      : undefined,
    specs: eq.specs || {},
  }));

  const classifyWetKind = (sku: string): string | null => {
    const u = String(sku || '').toUpperCase();
    if (u.includes('SHOWER-GLASS-PARTITION') || u.includes('ISLAND-WATERFALL')) return null;
    if (u.includes('TOILET')) return 'TOILET';
    if (u.includes('BASIN') || u.includes('LAVABO')) return 'BASIN';
    if (u.includes('SHOWER')) return 'SHOWER';
    if (u.includes('BATHTUB') || u.includes('TUB')) return 'BATHTUB';
    if (u.includes('KIT-') && (u.includes('CABINET') || u.includes('PANTRY') || u.includes('STEAMER') || u.includes('SINK'))) return 'KITCHEN';
    if (u.includes('WASH') || u.includes('LAUNDRY')) return 'LAUNDRY';
    return null;
  };
  const wetFixtures = (spec.fixtures || [])
    .map((fx: any) => {
      const kind = classifyWetKind(fx.sku || '');
      if (!kind) return null;
      const elevM = storeyElevMap.get(fx.storey_id) ?? 0;
      const pmm = fx.pos_mm || [0, 0, 0];
      const smm = Array.isArray(fx.size_mm) && fx.size_mm.length === 3 ? fx.size_mm : [600, 600, 800];
      return {
        id: fx.id,
        storeyId: fx.storey_id,
        spaceId: fx.space_id || '',
        sku: fx.sku,
        kind,
        posM: [r3(pmm[0]), r3(pmm[1]), Math.round(elevM * 1000) / 1000],
        sizeM: [r3(smm[0]), r3(smm[1]), r3(smm[2])],
        rotDeg: Number(fx.rot_deg) || 0,
      };
    })
    .filter(Boolean);

  const subsystemRuns = (spec.subsystem_runs || []).map((r: any) => ({
    id: r.id,
    storeyId: r.storey_id,
    subsystemId: r.subsystem_id,
    system: r.system,
    label: r.label,
    diameterM: Math.max(0.025, round2((r.diameter_mm || 30) / 1000)),
    startM: (r.start_mm || [0, 0, 0]).map((v: number) => round2(v / 1000)),
    endM: (r.end_mm || [0, 0, 1000]).map((v: number) => round2(v / 1000)),
  }));

  const fixtures = (spec.fixtures || []).map((fx: any) => ({
    id: fx.id,
    storeyId: fx.storey_id,
    spaceId: fx.space_id,
    sku: fx.sku,
    elevationM: storeyElevMap.get(fx.storey_id) ?? 0,
    posM: (fx.pos_mm || [0, 0, 0]).map((v: number) => round2(v / 1000)),
    rotDeg: Number(fx.rot_deg) || 0,
    finishHex: fx.finish_hex || '#B8895A',
  }));

  const interiorElements = (spec.interior_elements || []).map((ie: any) => ({
    id: ie.id,
    storeyId: ie.storey_id,
    spaceId: ie.space_id,
    kind: ie.kind,
    name: ie.name,
    bboxMinM: (ie.bbox_min_mm || [0, 0, 0]).map((v: number) => round2(v / 1000)),
    bboxMaxM: (ie.bbox_max_mm || [1000, 1000, 1000]).map((v: number) => round2(v / 1000)),
  }));

  return {
    site: {
      widthM,
      depthM,
      frontSetbackM: round2((spec.site?.front_setback_mm || 0) / 1000),
      rearSetbackM: round2((spec.site?.rear_setback_mm || 0) / 1000),
    },
    grids: { xAxes, yAxes },
    storeys,
    slabs,
    walls,
    openings,
    spaces,
    stairs,
    railings,
    facadeElements,
    footings,
    columns,
    beams,
    mepShafts,
    mepRuns,
    mepFittings,
    mepEquipment,
    wetFixtures,
    mepWaterSystem: spec.mep_water_system || null,
    mepSleeves: spec.mep_sleeves || [],
    elecPanels,
    elecRuns,
    elecDevices,
    elecSchedule: spec.elec_schedule || null,
    elecElv: spec.elec_elv || null,
    structuralDetailing: spec.structural_detailing || null,
    subsystemRuns,
    fixtures,
    interiorElements,
    bimCadFeatures: Array.isArray(spec.bim_cad_features) ? spec.bim_cad_features : [],
    lightingAndAtmosphere: spec.lighting_and_atmosphere || null,
    facadeGrammar: spec.facade_grammar || null,
    blueprint3d: spec.blueprint_3d || null,
    counts: {
      walls: walls.length,
      openings: openings.length,
      spaces: spaces.length,
      columns: columns.length,
      beams: beams.length,
      footings: footings.length,
      mepRuns: mepRuns.length,
      elecRuns: rawElecRuns.length,
      elecDevices: (spec.elec_devices || []).length,
      subsystemRuns: subsystemRuns.length,
      fixtures: fixtures.length,
      interiorElements: interiorElements.length,
    },
  };
}

function buildBudgetAndBoq(projectDir: string, revPrefix: string, estimate: any, areas: any, spec?: any) {
  const m1 = estimate?.mode_1_quick_contract_m2_reference || {};
  const m2 = estimate?.mode_2_detailed_boq_summary || {};
  const wbs = m2.by_wbs_known_vnd || {};
  const quickEstDoc = readJsonSafe<any>(path.join(projectDir, revPrefix, 'cost', 'quick_estimate.json'));
  const elemMapDoc = readJsonSafe<any>(path.join(projectDir, revPrefix, 'build', 'element_map.json')) || {};
  const elementsDict = elemMapDoc.elements && typeof elemMapDoc.elements === 'object' ? elemMapDoc.elements : {};
  const workToIfcClasses = new Map<string, Set<string>>();
  const workToElemIds = new Map<string, string[]>();
  for (const [eid, el] of Object.entries<any>(elementsDict)) {
    const cls = String(el?.ifc_class || '');
    for (const cl of el?.cost_lines || []) {
      const wc = String(cl?.work_code || '');
      if (!wc) continue;
      if (!workToIfcClasses.has(wc)) workToIfcClasses.set(wc, new Set());
      if (cls) workToIfcClasses.get(wc)!.add(cls);
      const arr = workToElemIds.get(wc) || [];
      if (arr.length < 24) arr.push(eid);
      workToElemIds.set(wc, arr);
    }
  }

  const toM = (vnd: unknown) => Math.round((Number(vnd) || 0) / 1e6);
  const hasEstimate = Boolean(estimate);
  const isFnb = spec?.building_type === 'fnb_shophouse';

  const structureM = toM(wbs['02_STRUCTURE']);
  const finishingM =
    toM(wbs['03_MASONRY_FINISH']) +
    toM(wbs['04_TILING_WATERPROOF']) +
    toM(wbs['04_FINISHES']) +
    toM(wbs['05_DOORS_FACADE']);
  const mepM = toM(wbs['06_SANITARY_MEP_KITCHEN']);
  const interiorM = toM(wbs['07_LOOSE_INTERIOR']) || toM(m2.known_loose_furniture_subtotal_vnd);
  const landscapeM = toM(wbs['08_LANDSCAPE_AND_SITEWORKS']);

  const detailedBoqM = hasEstimate
    ? toM(m2.known_combined_subtotal_vnd) || structureM + finishingM + mepM + interiorM + landscapeM
    : 0;
  const quickReferenceM =
    toM(quickEstDoc?.tier_adjusted_total_vnd) ||
    toM(m1.quick_reference_total_vnd) ||
    toM(quickEstDoc?.quick_reference_total_vnd) ||
    0;

  const missingLines = Array.isArray(estimate?.missing_lines) ? estimate.missing_lines : [];
  const missingCount = missingLines.length;
  const hasMissingItems = missingCount > 0;
  const contingencyM = detailedBoqM > 0 ? Math.round(detailedBoqM * 0.05) : 0;

  const items = [
    {
      id: 'structure',
      label: 'Móng & kết cấu BTCT',
      min: Math.round(structureM * 0.96),
      max: Math.round(structureM * 1.06),
      mid: structureM,
    },
    {
      id: 'finishing',
      label: 'Xây trát, ốp lát & mặt tiền',
      min: Math.round(finishingM * 0.95),
      max: Math.round(finishingM * 1.08),
      mid: finishingM,
    },
    {
      id: 'mep',
      label: isFnb ? 'Hệ thống MEP & Bếp F&B' : 'Hệ thống MEP (Điện · Nước · ĐHKK)',
      min: Math.round(mepM * 0.95),
      max: Math.round(mepM * 1.08),
      mid: mepM,
    },
    {
      id: 'interior',
      label: 'Nội thất & trang trí không gian',
      min: Math.round(interiorM * 0.94),
      max: Math.round(interiorM * 1.1),
      mid: interiorM,
    },
    {
      id: 'landscape',
      label: 'Cảnh quan sân vườn & hạ tầng ngoài nhà',
      min: Math.round(landscapeM * 0.9),
      max: Math.round(landscapeM * 1.15),
      mid: landscapeM,
    },
    {
      id: 'contingency',
      label: hasMissingItems ? `Dự phòng (${missingCount} mục chờ hồ sơ Null)` : 'Dự phòng & biến động vật tư',
      min: contingencyM,
      max: Math.round(contingencyM * 1.6),
      mid: contingencyM,
    },
  ];

  // Group raw BOQ lines by work_code + unit while preserving `Null != 0`
  const grouped = new Map<string, any>();
  const rawLines = Array.isArray(estimate?.boq_lines) ? estimate.boq_lines : [];
  for (const ln of rawLines) {
    const code = ln.work_code || ln.description || 'ITEM';
    const key = `${ln.wbs || 'WBS'}::${code}::${ln.unit || ''}`;
    const existing = grouped.get(key);
    const qtyMissing = ln.qty === null || ln.qty === undefined;
    const priceMissing = ln.line_total_vnd === null || ln.line_total_vnd === undefined;
    const qty = qtyMissing ? 0 : Number(ln.qty) || 0;
    const lineTotalVnd = priceMissing ? 0 : Number(ln.line_total_vnd) || 0;
    if (!existing) {
      grouped.set(key, {
        id: `cf-boq-${code.toLowerCase().replace(/[^a-z0-9]+/g, '-')}`,
        wbs: ln.wbs || '00',
        code,
        name: ln.description || code,
        spec: `${ln.wbs || ''} · ${code}`,
        unit: ln.unit || 'lần',
        qty,
        qtyMissing,
        priceMissing,
        unitPriceVnd: ln.unit_price_vnd != null ? Number(ln.unit_price_vnd) : null,
        totalVnd: lineTotalVnd,
        count: 1,
      });
    } else {
      existing.qty += qty;
      existing.qtyMissing = existing.qtyMissing || qtyMissing;
      existing.priceMissing = existing.priceMissing || priceMissing;
      existing.totalVnd += lineTotalVnd;
      existing.count += 1;
    }
  }

  const mapWbsToParts = (wbsCode: string, code: string, ifcClasses?: Set<string>): string[] => {
    const u = `${wbsCode} ${code}`.toUpperCase();
    const classes = Array.from(ifcClasses || []).join(' ').toUpperCase();
    const combined = `${u} ${classes}`;
    if (combined.includes('FOOTING') || combined.includes('FOUNDATION') || combined.includes('PILE') || combined.includes('EXCAV')) {
      return ['struct:mong'];
    }
    if (combined.includes('IFCCOLUMN') || combined.includes('COLUMN') || combined.includes('COT_')) {
      return ['struct:cot'];
    }
    if (combined.includes('IFCBEAM') || combined.includes('BEAM') || combined.includes('DAM_')) {
      return ['struct:dam'];
    }
    if (combined.includes('IFCSLAB') || combined.includes('02_STRUCTURE') || combined.includes('CONCRETE') || combined.includes('REBAR') || combined.includes('FORMWORK')) {
      return ['struct:san', 'struct:cot', 'struct:dam'];
    }
    if (
      combined.includes('ELEC') ||
      combined.includes('LIGHT') ||
      combined.includes('PANEL') ||
      combined.includes('CABLE') ||
      combined.includes('FIRE') ||
      combined.includes('ELV') ||
      combined.includes('EARTHING')
    ) {
      return ['mep:electric', 'mep:lighting', 'mep:other'];
    }
    if (
      combined.includes('PLUMB') ||
      combined.includes('WATER') ||
      combined.includes('DRAIN') ||
      combined.includes('PIPE') ||
      combined.includes('PPR') ||
      combined.includes('PVC') ||
      combined.includes('SEPTIC') ||
      combined.includes('GREASE')
    ) {
      return ['mep:waterSupply', 'mep:waterDrain'];
    }
    if (combined.includes('HVAC') || combined.includes('DUCT') || combined.includes('EXHAUST') || combined.includes('AIRCON')) {
      return ['mep:hvac'];
    }
    if (
      combined.includes('FURN') ||
      combined.includes('INTERIOR') ||
      combined.includes('07_INTERIOR') ||
      combined.includes('KITCHEN') ||
      combined.includes('WARDROBE') ||
      combined.includes('BED') ||
      combined.includes('SOFA') ||
      combined.includes('SANITARY') ||
      combined.includes('TOILET') ||
      combined.includes('BASIN')
    ) {
      return ['interior'];
    }
    if (combined.includes('STAIR') || combined.includes('IFCSTAIR')) {
      return ['stairs'];
    }
    if (combined.includes('RAILING') || combined.includes('BALUSTRADE') || combined.includes('BALCONY')) {
      return ['railing', 'balcony'];
    }
    if (combined.includes('ROOF') || combined.includes('PERGOLA') || combined.includes('TRUSS') || combined.includes('IFCROOF')) {
      return ['roof', 'struct:mai'];
    }
    if (combined.includes('DOOR') || combined.includes('IFCDOOR')) return ['mainDoor'];
    if (combined.includes('WIN') || combined.includes('GLAZ') || combined.includes('IFCWINDOW')) return ['windows'];
    if (combined.includes('GATE') || combined.includes('FENCE')) return ['gateFence'];
    if (combined.includes('TREE') || combined.includes('GARDEN') || combined.includes('LANDSCAPE') || combined.includes('POOL')) {
      return ['garden'];
    }
    if (combined.includes('LOUVER') || combined.includes('STONE') || combined.includes('CLAD') || combined.includes('FACADE')) {
      return ['facade'];
    }
    return ['walls'];
  };

  const allGrouped = Array.from(grouped.values());
  const pricedGroups = allGrouped
    .filter((g) => !g.priceMissing && !g.qtyMissing)
    .sort((a, b) => b.totalVnd - a.totalVnd)
    .slice(0, 42);
  const missingGroups = allGrouped.filter((g) => g.priceMissing || g.qtyMissing);
  const boqRows = [...pricedGroups, ...missingGroups]
    .map((g) => {
      const hasPrice = !g.priceMissing && g.unitPriceVnd != null;
      const totalM = hasPrice ? round2(g.totalVnd / 1e6) : null;
      const unitM = hasPrice && g.unitPriceVnd > 0 ? Math.round((g.unitPriceVnd / 1e6) * 1000) / 1000 : hasPrice ? 0 : null;
      const matUnit = unitM != null ? Math.round(unitM * 0.72 * 1000) / 1000 : null;
      const labUnit = unitM != null ? Math.round(unitM * 0.28 * 1000) / 1000 : null;
      const ifcSet = workToIfcClasses.get(g.code);
      return {
        id: g.id,
        name: g.count > 1 ? `${g.name.replace(/\s*\([^)]*\)\s*/g, ' ').trim()} (×${g.count})` : g.name,
        spec: g.spec,
        unit: g.unit,
        qty: g.qtyMissing ? null : round2(g.qty),
        matUnit,
        labUnit,
        totalM,
        isMissing: Boolean(g.qtyMissing || g.priceMissing),
        boqPartMapping: mapWbsToParts(g.wbs, g.code, ifcSet),
        elementIds: workToElemIds.get(g.code) || [],
      };
    });

  return {
    totalFloorArea: round2(areas?.gross_floor_area_m2 || 0),
    quickReferenceM,
    detailedBoqM,
    totalBoqLines: rawLines.length,
    estimateStatus: estimate?.estimate_status || (hasEstimate ? 'PARTIAL' : 'PENDING'),
    missingCount,
    hasMissingItems,
    unsourcedCount: Array.isArray(estimate?.unsourced_price_codes)
      ? estimate.unsourced_price_codes.length
      : 0,
    items,
    boqRows,
    minM: Math.min(detailedBoqM || quickReferenceM, quickReferenceM || detailedBoqM),
    maxM: Math.max(detailedBoqM, quickReferenceM),
    midM: detailedBoqM || quickReferenceM,
    materialM: Math.round((detailedBoqM || quickReferenceM) * 0.72),
    laborM: Math.round((detailedBoqM || quickReferenceM) * 0.28),
    tiersComparison: Array.isArray(estimate?.material_tiers_comparison)
      ? estimate.material_tiers_comparison
      : [],
  };
}

function buildInteriorPinsFromSpec(projectDir: string, revPrefix: string, spec: any) {
  const pinsPath = path.join(projectDir, revPrefix, 'ai_architect', 'interior_pins.json');
  const cached = readJsonSafe<any>(pinsPath);
  if (cached && cached.views) {
    return cached;
  }
  const spacesById = new Map<string, any>();
  (spec.spaces || []).forEach((sp: any) => spacesById.set(sp.id, sp));
  const views: Record<string, any[]> = {};
  const rules = [
    { id: 'cf-int-f1', storeyId: 'F1', kinds: new Set(['dining_shop', 'living', 'kitchen_dining']), fallback: 'SP-F1-FRONT' },
    { id: 'cf-int-f2', storeyId: 'F2', kinds: new Set(['dining_shop', 'bedroom', 'living']), fallback: 'SP-F2-FRONT' },
    { id: 'cf-int-vip', storeyId: 'F3', kinds: new Set(['dining_shop', 'bedroom', 'vip']), fallback: 'SP-F3-FRONT' },
    { id: 'cf-int-atrium', storeyId: 'F1', kinds: new Set(['stair_hall', 'corridor']), fallback: 'SP-F1-HALL' },
  ];
  for (const r of rules) {
    const seen = new Set<string>();
    const list: any[] = [];
    for (const fx of spec.fixtures || []) {
      if (fx.storey_id !== r.storeyId) continue;
      const sp = spacesById.get(fx.space_id || '');
      const spKind = String(sp?.kind || '').toLowerCase();
      if (sp && !r.kinds.has(spKind) && fx.space_id !== r.fallback && r.id !== 'cf-int-atrium') continue;
      const pos = fx.pos_mm || [2500, 6000, 0];
      const rect = sp?.rect_mm;
      const nx = rect ? (Number(pos[0]) - Number(rect[0])) / Math.max(400, Number(rect[2])) : Number(pos[0]) / 5000;
      const ny = rect ? (Number(pos[1]) - Number(rect[1])) / Math.max(400, Number(rect[3])) : Number(pos[1]) / 18000;
      let px = Math.round(Math.max(8, Math.min(92, 12 + nx * 76)));
      let py = Math.round(Math.max(18, Math.min(84, 32 + ny * 46)));
      while (seen.has(`${px},${py}`)) {
        px = Math.min(92, px + 5);
        if (px >= 92) {
          px = 14;
          py = Math.min(84, py + 6);
        }
      }
      seen.add(`${px},${py}`);
      const sku = String(fx.sku || 'FURNITURE');
      list.push({
        id: fx.id,
        elementId: fx.id,
        name: fx.name || sku.replace(/^FURN-/, '').replace(/-/g, ' '),
        sku,
        storeyId: r.storeyId,
        spaceId: fx.space_id || '',
        material: fx.finish_hex || '#5C4033',
        price: 6.5,
        costVnd: 6500000,
        x: px,
        y: py,
        rot: Number(fx.rot_deg) || 0,
      });
      if (list.length >= 12) break;
    }
    views[r.id] = list;
  }
  return { views, needs_rerender: {} };
}

function buildAssetsAndDeliverables(projectId: string, projectDir: string, rev: string, spec: any) {
  const revPrefix = `revisions/${rev}`;

  const isUiResidential =
    projectId.startsWith('aa-') ||
    !String(spec.building_type || '').toLowerCase().includes('restaurant');

  const hasSovereign = Boolean(
    findFirstExisting(projectDir, [
      `${revPrefix}/sovereign_studio/renders/final_01_hero_front_192spp.png`,
      `${revPrefix}/sovereign_studio/renders/01_hero_front.png`,
    ])
  );

  const hasStandalone = Boolean(
    findFirstExisting(projectDir, [
      `${revPrefix}/ai_architect/00_hero_photoreal.png`,
      `${revPrefix}/ai_architect/01_facade_standalone.png`,
    ])
  );

  const exteriorCandidates: Array<{ id: string; label: string; paths: string[] }> = hasSovereign
    ? [
        {
          id: 'sovereign-hero-front',
          label: 'Hero Mặt tiền 192-spp 1080p (Sovereign Studio)',
          paths: [`${revPrefix}/sovereign_studio/renders/final_01_hero_front_192spp.png`, `${revPrefix}/sovereign_studio/renders/01_hero_front.png`],
        },
        {
          id: 'sovereign-hero-34',
          label: 'Hero Góc 3/4 192-spp 1080p (Sovereign Studio)',
          paths: [`${revPrefix}/sovereign_studio/renders/final_02_angle_34_192spp.png`, `${revPrefix}/sovereign_studio/renders/02_angle_34_hero.png`],
        },
        {
          id: 'sovereign-closeup',
          label: 'Cận cảnh Vật liệu PBR 5-Kênh & Đèn hắt',
          paths: [`${revPrefix}/sovereign_studio/renders/04_closeup_material.png`],
        },
        {
          id: 'sovereign-aerial',
          label: 'Phối cảnh Trục đo Toàn khối (Daylight)',
          paths: [`${revPrefix}/sovereign_studio/renders/03_aerial_axon.png`],
        },
        {
          id: 'sovereign-interior',
          label: 'Phối cảnh Nội thất Thực tế 3D (Cycles OPTIX)',
          paths: [`${revPrefix}/sovereign_studio/renders/07_interior_hero.png`],
        },
        {
          id: 'sovereign-plan-cutaway',
          label: 'Mặt cắt Bằng Bố trí Nội thất 3D (Isometric Cutaway)',
          paths: [`${revPrefix}/sovereign_studio/renders/08_floorplan_cutaway.png`],
        },
        {
          id: 'sovereign-plan-ortho',
          label: 'Mặt bằng Trực giao Kiểm chứng Tỷ lệ (Ortho Top-Down)',
          paths: [`${revPrefix}/sovereign_studio/renders/09_plan_ortho_topdown.png`],
        },
        {
          id: 'sovereign-suggested-alt',
          label: 'Phương án Gợi ý Thay thế Khả thi (Hài hòa Ảnh gốc)',
          paths: [`${revPrefix}/sovereign_studio/renders/suggested_harmonized_alternative.png`],
        },
        {
          id: 'sovereign-interior-compare',
          label: 'Đối chiếu Ảnh gốc ↔ Nội thất & Mặt cắt 3D',
          paths: [`${revPrefix}/sovereign_studio/renders/interior_cutaway_comparison.png`],
        },
        {
          id: 'sovereign-section-aa',
          label: 'Mặt cắt Thi công BMesh A-A (OpenBIM + MEP)',
          paths: [`${revPrefix}/sovereign_studio/renders/06_section_AA_cutaway.png`],
        },
        {
          id: 'sovereign-showcase',
          label: 'Bảng 6 Góc Máy Showcase (Sovereign + OpenBIM)',
          paths: [`${revPrefix}/sovereign_studio/renders/00_showcase_6cam.png`],
        },
      ]
    : hasStandalone
    ? [
        {
          id: 'hero-photoreal',
          label: 'Phối cảnh Kiến trúc chuẩn ảnh chụp · Góc mắt người',
          paths: [`${revPrefix}/ai_architect/00_hero_photoreal.png`],
        },
        {
          id: 'facade-standalone',
          label: 'Phối cảnh Ban ngày · Mặt tiền 3D (Cycles)',
          paths: [`${revPrefix}/ai_architect/01_facade_standalone.png`],
        },
        {
          id: 'axonometric-standalone',
          label: 'Phối cảnh Hoàng hôn · Toàn khối 3/4 (Cycles)',
          paths: [`${revPrefix}/ai_architect/02_axonometric_standalone.png`],
        },
        {
          id: 'blue-hour-standalone',
          label: 'Phối cảnh Chạng vạng · Đèn đêm (Cycles)',
          paths: [`${revPrefix}/ai_architect/10_blue_hour_standalone.png`],
        },
        {
          id: 'section-dollhouse',
          label: 'Mặt cắt không gian 3D (Dollhouse)',
          paths: [`${revPrefix}/renders/03_section_dollhouse_3d.png`],
        },
        {
          id: 'interior-f1',
          label: isUiResidential ? 'Nội thất Phòng khách & Bếp Tầng 1' : 'Nội thất Sảnh phục vụ Tầng 1',
          paths: [
            `${revPrefix}/ai_architect/05_interior_rerender.png`,
            `${revPrefix}/archviz/renders/final/05_interior_restaurant_hall.png`,
            `${revPrefix}/renders/05_interior_restaurant_hall.png`,
          ],
        },
        {
          id: 'interior-f2',
          label: isUiResidential ? 'Nội thất Phòng ngủ Master Tầng 2' : 'Nội thất Không gian Tầng 2',
          paths: [
            `${revPrefix}/ai_architect/06_interior_rerender.png`,
            `${revPrefix}/archviz/renders/final/06_interior_f2_dining_lounge.png`,
            `${revPrefix}/renders/06_interior_f2_dining_lounge.png`,
          ],
        },
      ]
    : [
        {
          id: 'facade-hero',
          label: 'Phối cảnh mặt tiền chính (ArchViz)',
          paths: [
            `${revPrefix}/archviz/renders/final/01_facade_shift_lens.png`,
            `${revPrefix}/archviz/renders/photoreal_hero/01_facade_shift_lens.png`,
            `${revPrefix}/renders/01_facade_shift_lens.png`,
          ],
        },
        {
          id: 'shopfront-eyelevel',
          label: 'Góc nhìn đường phố ngang tầm mắt',
          paths: [
            `${revPrefix}/archviz/renders/final/04_shopfront_eyelevel.png`,
            `${revPrefix}/archviz/renders/photoreal_hero/04_shopfront_eyelevel.png`,
            `${revPrefix}/renders/04_shopfront_eyelevel.png`,
          ],
        },
        {
          id: 'blue-hour',
          label: 'Phối cảnh đèn đêm (Blue Hour)',
          paths: [
            `${revPrefix}/archviz/renders/final/10_blue_hour_twilight_hero.png`,
            `${revPrefix}/archviz/renders/photoreal_hero/10_blue_hour_twilight_hero.png`,
          ],
        },
        {
          id: 'axonometric',
          label: 'Phối cảnh trục đo 3D toàn khối',
          paths: [
            `${revPrefix}/archviz/renders/final/02_axonometric_3d.png`,
            `${revPrefix}/renders/02_axonometric_3d.png`,
          ],
        },
        {
          id: 'section-dollhouse',
          label: 'Mặt cắt không gian 3D (Dollhouse)',
          paths: [`${revPrefix}/renders/03_section_dollhouse_3d.png`],
        },
      ];

  const exteriorViews = exteriorCandidates
    .map((c) => {
      const found = findFirstExisting(projectDir, c.paths);
      return found
        ? {
            id: c.id,
            label: c.label,
            url: buildAssetUrl(projectId, found, false, projectDir),
            thumbUrl: buildThumbUrl(projectId, found, 480, projectDir),
            relPath: found,
          }
        : null;
    })
    .filter(Boolean) as Array<{ id: string; label: string; url: string; thumbUrl: string; relPath: string }>;

  const dynamicIntCams = Array.isArray(spec.interior_cameras) ? spec.interior_cameras : [];
  const camIdAt = (idx: number, fallbacks: string[]) => {
    const dynId = dynamicIntCams[idx]?.id ? `${revPrefix}/ai_architect/${String(dynamicIntCams[idx].id)}` : null;
    return dynId ? [dynId, ...fallbacks] : fallbacks;
  };
  const interiorCandidates = [
    {
      id: 'cf-int-f1',
      shotPrefix: '05_',
      roomId: 'SP-F1-FRONT',
      label: dynamicIntCams[0]?.room_name || (isUiResidential ? 'Phòng khách & Bếp Tầng 1' : 'Sảnh phục vụ Tầng 1'),
      area: '24,0 m²',
      storeyId: dynamicIntCams[0]?.storey_id || 'F1',
      paths: camIdAt(0, [
        `${revPrefix}/sovereign_studio/renders/07_interior_hero.png`,
        `${revPrefix}/ai_architect/05_interior_living_room.png`,
        `${revPrefix}/ai_architect/05_interior_rerender.png`,
        `${revPrefix}/archviz/renders/final/05_interior_restaurant_hall.png`,
        `${revPrefix}/renders/05_interior_restaurant_hall.png`,
      ]),
    },
    {
      id: 'cf-int-f2',
      shotPrefix: '06_',
      roomId: 'SP-F2-FRONT',
      label: dynamicIntCams[1]?.room_name || (isUiResidential ? 'Phòng ngủ Master Tầng 2' : 'Không gian ẩm thực Tầng 2'),
      area: '22,5 m²',
      storeyId: dynamicIntCams[1]?.storey_id || 'F2',
      paths: camIdAt(1, [
        `${revPrefix}/ai_architect/06_interior_master_elderly_suite.png`,
        `${revPrefix}/ai_architect/06_interior_rerender.png`,
        `${revPrefix}/archviz/renders/final/06_interior_f2_dining_lounge.png`,
        `${revPrefix}/renders/06_interior_f2_dining_lounge.png`,
      ]),
    },
    {
      id: 'cf-int-vip',
      shotPrefix: '08_',
      roomId: 'SP-F3-FRONT',
      label: dynamicIntCams[2]?.room_name || (isUiResidential ? 'Bếp & Phòng ăn' : 'Phòng VIP Tầng 3'),
      area: '15,6 m²',
      storeyId: dynamicIntCams[2]?.storey_id || 'F3',
      paths: camIdAt(2, [
        `${revPrefix}/ai_architect/07_interior_kitchen_dining.png`,
        `${revPrefix}/renders/08_interior_vip_banquet_suite.png`,
        `${revPrefix}/ai_architect/08_interior_rerender.png`,
      ]),
    },
    {
      id: 'cf-int-atrium',
      shotPrefix: '09_',
      roomId: 'SP-F1-HALL',
      label: dynamicIntCams[3]?.room_name || 'Sảnh thang & giếng trời',
      area: '18,0 m²',
      storeyId: dynamicIntCams[3]?.storey_id || 'F1',
      paths: camIdAt(3, [
        `${revPrefix}/ai_architect/09_interior_staircase_atrium.png`,
        `${revPrefix}/renders/09_interior_staircase_atrium.png`,
        `${revPrefix}/ai_architect/09_interior_rerender.png`,
      ]),
    },
  ];

  const pinsDoc = buildInteriorPinsFromSpec(projectDir, revPrefix, spec);
  const interiorViews = interiorCandidates
    .map((c) => {
      const found = findFirstExisting(projectDir, c.paths);
      return found
        ? {
            id: c.id,
            shotPrefix: c.shotPrefix,
            roomId: c.roomId,
            label: c.label,
            area: c.area,
            storeyId: c.storeyId,
            url: buildAssetUrl(projectId, found, false, projectDir),
            thumbUrl: buildThumbUrl(projectId, found, 960, projectDir),
            items: pinsDoc.views?.[c.id] || [],
            needsRerender: Boolean(pinsDoc.needs_rerender?.[c.id]),
          }
        : null;
    })
    .filter(Boolean);

  const glbRel = findFirstExisting(projectDir, [
    `${revPrefix}/sovereign_studio/sovereign_scene.glb`,
    `${revPrefix}/ai_architect/building_standalone.glb`,
    `${revPrefix}/build/building_visual_full.glb`,
    `${revPrefix}/build/building.glb`,
  ]);
  const ifcRel = findFirstExisting(projectDir, [`${revPrefix}/build/design.ifc`]);

  // Drawing sheets + SVG plans
  const drawings: Array<{ id: string; label: string; url: string; thumbUrl?: string; kind: 'png' | 'svg' }> = [];
  const sheetsDir = path.join(projectDir, revPrefix, 'drawings', 'sheets');
  if (fs.existsSync(sheetsDir)) {
    try {
      const files = fs
        .readdirSync(sheetsDir)
        .filter((f) => /\.(png|jpg|webp)$/i.test(f))
        .sort();
      files.forEach((f, idx) => {
        const rel = `${revPrefix}/drawings/sheets/${f}`;
        drawings.push({
          id: `sheet-${idx + 1}`,
          label: `Bản vẽ kỹ thuật ${f.replace(/\.[^.]+$/, '')}`,
          url: buildAssetUrl(projectId, rel, false, projectDir),
          thumbUrl: buildThumbUrl(projectId, rel, 640, projectDir),
          kind: 'png',
        });
      });
    } catch {
      // Ignore
    }
  }

  const fpSvgDir = path.join(projectDir, revPrefix, 'documents', 'ho_so_xin_phep', '04_mat_bang_tang');
  if (fs.existsSync(fpSvgDir)) {
    try {
      const svgs = fs
        .readdirSync(fpSvgDir)
        .filter((f) => /\.svg$/i.test(f))
        .sort();
      svgs.forEach((f, idx) => {
        const rel = `${revPrefix}/documents/ho_so_xin_phep/04_mat_bang_tang/${f}`;
        drawings.push({
          id: `plan-svg-${idx + 1}`,
          label: `Mặt bằng TCVN ${f.replace(/\.svg$/i, '')}`,
          url: buildAssetUrl(projectId, rel, false, projectDir),
          kind: 'svg',
        });
      });
    } catch {
      // Ignore
    }
  }

  // Stage 10 real deliverables mapped cleanly
  const masterDossierPdfRel = findFirstExisting(projectDir, [
    `${revPrefix}/drawings/Ho_So_Tron_Bo_A3.pdf`,
    `${revPrefix}/documents/ho_so_xin_phep/08_ho_so_tong_hop/Ho_So_Tron_Bo_A3.pdf`,
  ]);
  const boqDossierPdfRel = findFirstExisting(projectDir, [
    `${revPrefix}/cost/Ho_So_Du_Toan_A3.pdf`,
    `${revPrefix}/drawings/Ho_So_Du_Toan_A3.pdf`,
  ]);
  const archPdfRel = findFirstExisting(projectDir, [
    `${revPrefix}/documents/ho_so_xin_phep/08_ho_so_tong_hop/Ho_So_Ban_Ve_Kien_Truc_A3.pdf`,
    `${revPrefix}/drawings/Ho_So_Ban_Ve_Kien_Truc_A3.pdf`,
  ]);
  const archDxfRel = findFirstExisting(projectDir, [
    `${revPrefix}/documents/ho_so_xin_phep/04_mat_bang_tang/A01_Mat_Bang_Cac_Tang.dxf`,
    `${revPrefix}/drawings/A01_Mat_Bang_Cac_Tang.dxf`,
  ]);
  const structDxfRel = findFirstExisting(projectDir, [
    `${revPrefix}/documents/ho_so_xin_phep/06_mong/S01_Ket_Cau_Mong_Cot_Dam.dxf`,
    `${revPrefix}/drawings/S01_Ket_Cau_Mong_Cot_Dam.dxf`,
  ]);
  const structPdfRel = findFirstExisting(projectDir, [
    `${revPrefix}/documents/ho_so_xin_phep/08_ho_so_tong_hop/Ho_So_Ban_Ve_Ket_Cau_A3.pdf`,
    `${revPrefix}/drawings/Ho_So_Ban_Ve_Ket_Cau_A3.pdf`,
  ]);
  const mepElecDxfRel = findFirstExisting(projectDir, [
    `${revPrefix}/drawings/Ban_Ve_MEP_AutoCAD.dxf`,
    `${revPrefix}/documents/ho_so_xin_phep/07_dien_nuoc/Ban_Ve_MEP_AutoCAD.dxf`,
    `${revPrefix}/documents/ho_so_xin_phep/07_dien_nuoc/E01_Dien_Chieu_Sang_Dong_Luc_Tu_Dien.dxf`,
    `${revPrefix}/drawings/E01_Dien_Chieu_Sang_Dong_Luc_Tu_Dien.dxf`,
  ]);
  const mepPdfRel = findFirstExisting(projectDir, [
    `${revPrefix}/documents/ho_so_xin_phep/08_ho_so_tong_hop/Ho_So_Ban_Ve_Dien_Nuoc_MEP_A3.pdf`,
    `${revPrefix}/drawings/Ho_So_Ban_Ve_Dien_Nuoc_MEP_A3.pdf`,
  ]);
  const boqXlsxRel = findFirstExisting(projectDir, [`${revPrefix}/cost/boq.xlsx`]);
  const cobieXlsxRel = findFirstExisting(projectDir, [`${revPrefix}/cost/COBie_Handover.xlsx`]);
  const submittalPdfRel = findFirstExisting(projectDir, [`${revPrefix}/cost/Thuyet_Minh_Ky_Thuat_va_Submittal.pdf`]);
  const bcfZipRel = findFirstExisting(projectDir, [`${revPrefix}/build/QA_Issues.bcfzip`]);
  const estPdfRel = findFirstExisting(projectDir, [`${revPrefix}/cost/estimate.pdf`]);
  const qtoCsvRel = findFirstExisting(projectDir, [`${revPrefix}/cost/qto.csv`]);
  const sovereignBlendRel = findFirstExisting(projectDir, [`${revPrefix}/sovereign_studio/scene.blend`]);
  const sovereignGlbRel = findFirstExisting(projectDir, [`${revPrefix}/sovereign_studio/sovereign_scene.glb`]);
  const showcaseVideoRel = findFirstExisting(projectDir, [`${revPrefix}/sovereign_studio/renders/05_Video_Trinh_Dien_Kien_Truc.mp4`]);
  const turntableVideoRel = findFirstExisting(projectDir, [`${revPrefix}/sovereign_studio/renders/05_Video_3D_Turntable_Kien_Truc.mp4`]);
  const fullZipRel = findFirstExisting(projectDir, [
    `Ho_So_Ban_Giao_${rev}_Full.zip`,
    `Ho_So_Ban_Giao_${rev}_AIArchitect.zip`,
    `Ho_So_Phuong_An_${projectId}_${rev}.zip`,
  ]);
  const bp4Rel = findFirstExisting(projectDir, [`${revPrefix}/gauntlet/stage01_blueprint_4panel.png`]);
  const bp4DxfRel = findFirstExisting(projectDir, [`${revPrefix}/gauntlet/stage01_blueprint_4panel.dxf`]);
  const nbSheetRel = findFirstExisting(projectDir, [`${revPrefix}/gauntlet/stage02_nano_banana_4tile_sheet.png`]);
  const interiorHeroRel = findFirstExisting(projectDir, [
    `${revPrefix}/sovereign_studio/renders/07_interior_hero.png`,
    `${revPrefix}/gauntlet/round_01_refined/07_interior_hero.png`,
  ]);
  const planCutawayRel = findFirstExisting(projectDir, [
    `${revPrefix}/sovereign_studio/renders/08_floorplan_cutaway.png`,
    `${revPrefix}/gauntlet/round_01_refined/08_floorplan_cutaway.png`,
  ]);
  const planOrthoRel = findFirstExisting(projectDir, [
    `${revPrefix}/sovereign_studio/renders/09_plan_ortho_topdown.png`,
    `${revPrefix}/gauntlet/round_01_refined/09_plan_ortho_topdown.png`,
  ]);
  const suggestedAltRel = findFirstExisting(projectDir, [
    `${revPrefix}/sovereign_studio/renders/suggested_harmonized_alternative.png`,
    `${revPrefix}/gauntlet/round_01_refined/suggested_harmonized_alternative.png`,
  ]);
  const interiorCutawayCompareRel = findFirstExisting(projectDir, [
    `${revPrefix}/sovereign_studio/renders/interior_cutaway_comparison.png`,
    `${revPrefix}/gauntlet/round_01_refined/interior_cutaway_comparison.png`,
  ]);
  const showcase6Rel = findFirstExisting(projectDir, [
    `${revPrefix}/sovereign_studio/renders/00_showcase_6cam.png`,
    `${revPrefix}/gauntlet/round_01_refined/00_showcase_6cam.png`,
  ]);
  const heroGltRel = findFirstExisting(projectDir, [
    `${revPrefix}/sovereign_studio/renders/final_01_hero_front_192spp.png`,
    `${revPrefix}/sovereign_studio/renders/01_hero_front.png`,
    `${revPrefix}/gauntlet/round_01_refined/01_hero_front.png`,
  ]);
  const twilightGltRel = findFirstExisting(projectDir, [
    `${revPrefix}/sovereign_studio/renders/final_02_angle_34_192spp.png`,
    `${revPrefix}/sovereign_studio/renders/05_twilight_glow.png`,
    `${revPrefix}/gauntlet/round_01_refined/05_twilight_glow.png`,
  ]);
  const sectionGltRel = findFirstExisting(projectDir, [
    `${revPrefix}/sovereign_studio/renders/06_section_AA_cutaway.png`,
    `${revPrefix}/gauntlet/round_01_refined/06_section_AA_cutaway.png`,
  ]);
  const matrixGltRel = findFirstExisting(projectDir, [
    `${revPrefix}/sovereign_studio/renders/sovereign_progression_strip.png`,
    `${revPrefix}/gauntlet/before_vs_after_matrix.png`,
  ]);

  const firstSheetUrl = drawings[0]?.url || exteriorViews[0]?.url || null;
  const projDisplayName = String(spec.name || projectId);
  const qtoGroupCount = Math.max(
    12,
    (spec.walls || []).length + (spec.columns || []).length + (spec.slabs || []).length
  );
  const archPdfPreviewUrl = archPdfRel ? buildAssetUrl(projectId, archPdfRel, false, projectDir) : null;
  const estPdfPreviewUrl = estPdfRel ? buildAssetUrl(projectId, estPdfRel, false, projectDir) : archPdfPreviewUrl;
  const signoffPdfRel = findFirstExisting(projectDir, [`${revPrefix}/build/00_Bien_Ban_Tham_Tra_Ky_Ket.pdf`]);
  const signoffMdRel = findFirstExisting(projectDir, [`${revPrefix}/build/00_Bien_Ban_Tham_Tra_Ky_Ket.md`]);
  const bbsCsvRel = findFirstExisting(projectDir, [`${revPrefix}/cost/bbs.csv`]);
  const handoffCsvRel = findFirstExisting(projectDir, [`${revPrefix}/build/structure_handoff/structure_handoff_template.csv`]);
  const handoffJsonRel = findFirstExisting(projectDir, [`${revPrefix}/build/structure_handoff/approved_rebar_template.json`]);
  const mepPlumbDxfRel = findFirstExisting(projectDir, [
    `${revPrefix}/documents/ho_so_xin_phep/07_dien_nuoc/M01_Cap_Thoat_Nuoc_Cac_Tang.dxf`,
    `${revPrefix}/drawings/M01_Cap_Thoat_Nuoc_Cac_Tang.dxf`,
  ]);
  const footingCount = (spec.footings || []).length;
  const colCount = (spec.columns || []).length;
  const beamCount = (spec.beams || []).length;

  const mkDl = (format: string, label: string, rel: string | null) =>
    rel
      ? {
          format,
          label,
          url: buildAssetUrl(projectId, rel, true, projectDir),
          size: formatBytesLabel(path.join(projectDir, rel)),
        }
      : null;

  const deliverables = [
    ...(masterDossierPdfRel
      ? [
          {
            id: 'doc-master-dossier',
            docCategory: 'arch',
            title: 'Hồ sơ Thiết kế Kỹ thuật Trọn bộ (KT-KC-MEP-DT · A3)',
            formats: ['PDF', boqDossierPdfRel ? 'DT-A3' : null].filter(Boolean),
            pages: 'All-in-One A3 Ngang · Bookmark 2 cấp',
            size: formatBytesLabel(path.join(projectDir, masterDossierPdfRel)),
            summary:
              'Bộ hồ sơ thi công hợp nhất 100% A3 ngang: Bìa KT-00, Kiến trúc (KT), Kết cấu (KC), Cơ điện-Nước (MEP) & Dự toán (DT).',
            downloadUrl: buildAssetUrl(projectId, masterDossierPdfRel, true, projectDir),
            downloads: [
              mkDl('PDF', 'Hồ sơ Trọn bộ A3 PDF', masterDossierPdfRel),
              mkDl('DT-A3', 'Hồ sơ Dự toán A3 PDF', boqDossierPdfRel),
            ].filter(Boolean),
            previewUrl: buildAssetUrl(projectId, masterDossierPdfRel, false, projectDir),
            previewType: 'pdf',
          },
        ]
      : []),
    ...(signoffPdfRel || signoffMdRel
      ? [
          {
            id: 'doc-signoff-audit',
            docCategory: 'arch',
            title: 'Biên bản Thẩm tra Hồ sơ Ký kết (Role 7 QA)',
            formats: [signoffPdfRel ? 'PDF' : null, signoffMdRel ? 'MD' : null].filter(Boolean),
            pages: 'Thẩm tra đa bộ môn & Ký đóng dấu',
            size: signoffPdfRel
              ? formatBytesLabel(path.join(projectDir, signoffPdfRel))
              : formatBytesLabel(path.join(projectDir, signoffMdRel!)),
            summary:
              'Báo cáo đối chiếu Chat 2D ↔ OpenBIM ↔ IFC4 ↔ BOQ ↔ 3D và tách bạch danh mục chờ Kỹ sư Hành nghề ký đóng dấu.',
            downloadUrl: buildAssetUrl(projectId, (signoffPdfRel || signoffMdRel)!, true, projectDir),
            downloads: [
              mkDl('PDF', 'Biên bản Thẩm tra Ký kết PDF', signoffPdfRel),
              mkDl('MD', 'Biên bản Thẩm tra Markdown', signoffMdRel),
            ].filter(Boolean),
            previewUrl: signoffPdfRel ? buildAssetUrl(projectId, signoffPdfRel, false, projectDir) : null,
            previewType: signoffPdfRel ? 'pdf' : 'dossier',
          },
        ]
      : []),
    {
      id: 'doc-arch',
      docCategory: 'arch',
      title: 'Hồ sơ kiến trúc A3 & DXF',
      formats: [archPdfRel ? 'PDF' : null, archDxfRel ? 'DXF' : null, 'SVG'].filter(Boolean),
      pages: `${drawings.length || 4} bản vẽ A3`,
      size: archPdfRel ? formatBytesLabel(path.join(projectDir, archPdfRel)) : '—',
      summary: `Bộ bản vẽ mặt bằng, mặt đứng, mặt cắt công trình ${projDisplayName} xuất trực tiếp từ AI Architect.`,
      downloadUrl: archPdfRel
        ? buildAssetUrl(projectId, archPdfRel, true)
        : archDxfRel
        ? buildAssetUrl(projectId, archDxfRel, true)
        : null,
      downloads: [
        mkDl('PDF', 'Hồ sơ kiến trúc A3 PDF', archPdfRel),
        mkDl('DXF', 'Mặt bằng kiến trúc AutoCAD DXF', archDxfRel),
      ].filter(Boolean),
      previewUrl: archPdfPreviewUrl || firstSheetUrl,
      previewType: archPdfPreviewUrl ? 'pdf' : 'image',
    },
    {
      id: 'doc-bim',
      docCategory: 'arch',
      title: 'Mô hình BIM OpenIFC & GLB 3D',
      formats: [ifcRel ? 'IFC4' : null, glbRel ? 'GLB' : null].filter(Boolean),
      pages: `${(spec.walls || []).length} tường · ${(spec.openings || []).length} cửa`,
      size: glbRel ? formatBytesLabel(path.join(projectDir, glbRel)) : '—',
      summary: 'Mô hình BIM chuẩn IFC4 & mô hình 3D đầy đủ vật liệu GLB đồng bộ GUID từng cấu kiện.',
      downloadUrl: ifcRel
        ? buildAssetUrl(projectId, ifcRel, true)
        : glbRel
        ? buildAssetUrl(projectId, glbRel, true)
        : null,
      downloads: [
        mkDl('IFC4', 'Mô hình BIM chuẩn IFC4', ifcRel),
        mkDl('GLB', 'Mô hình 3D Web GLB', glbRel),
      ].filter(Boolean),
      previewUrl: exteriorViews.find((v) => v.id === 'axonometric')?.url || firstSheetUrl,
      previewType: 'image',
    },
    {
      id: 'doc-interior',
      docCategory: 'render',
      title: 'Bộ ảnh Render Cycles OPTIX (Ngoại thất · Nội thất · Mặt cắt)',
      formats: ['PNG 192-spp', '6-CAM', 'MẶT CẮT'],
      pages: `${Math.max(1, exteriorViews.length)} góc phối cảnh Sovereign`,
      size: exteriorViews[0] ? formatBytesLabel(path.join(projectDir, exteriorViews[0].relPath)) : '—',
      summary: `Toàn bộ ảnh render Blender 4.2 OPTIX (${exteriorViews.length} góc ngoại thất, nội thất, mặt cắt A-A, mặt cắt bằng 3D & bảng 6 góc) của ${projDisplayName}.`,
      downloadUrl:
        (showcase6Rel ? buildAssetUrl(projectId, showcase6Rel, true, projectDir) : null) ||
        (exteriorViews[0] ? buildAssetUrl(projectId, exteriorViews[0].relPath, true, projectDir) : null),
      previewUrl: interiorViews[0]?.url || exteriorViews.find((v) => v.id === 'sovereign-showcase')?.url || exteriorViews[0]?.url || null,
      previewType: 'image',
    },
    {
      id: 'doc-structure',
      docCategory: 'structure',
      title: 'Hồ sơ kết cấu A3 & DXF (S100–S110 · TCVN 5574)',
      formats: [structPdfRel ? 'PDF' : null, structDxfRel ? 'DXF' : null, bbsCsvRel ? 'BBS CSV' : null].filter(Boolean).length
        ? ([structPdfRel ? 'PDF' : null, structDxfRel ? 'DXF' : null, bbsCsvRel ? 'BBS CSV' : null].filter(Boolean) as string[])
        : ['JSON'],
      pages: `${footingCount} móng · ${colCount} cột · ${beamCount} dầm`,
      size: structPdfRel
        ? formatBytesLabel(path.join(projectDir, structPdfRel))
        : structDxfRel
        ? formatBytesLabel(path.join(projectDir, structDxfRel))
        : '—',
      summary: `Bộ bản vẽ kết cấu A3 (S100–S110: móng, cổ cột, dầm sàn, cầu thang, BBS) định vị ${colCount} cột và ${beamCount} dầm BTCT theo TCVN 5574:2018.`,
      downloadUrl: structPdfRel
        ? buildAssetUrl(projectId, structPdfRel, true, projectDir)
        : structDxfRel
        ? buildAssetUrl(projectId, structDxfRel, true)
        : null,
      downloads: [
        mkDl('PDF', 'Hồ sơ Kết cấu A3 PDF (S100–S110)', structPdfRel),
        mkDl('DXF', 'Mặt bằng Kết cấu AutoCAD DXF', structDxfRel),
        mkDl('BBS CSV', 'Bảng thống kê cốt thép đã duyệt BBS', bbsCsvRel),
        mkDl('Handoff CSV', 'Phiếu gửi Kỹ sư Kết cấu', handoffCsvRel),
      ].filter(Boolean),
      previewUrl: structPdfRel
        ? buildAssetUrl(projectId, structPdfRel, false, projectDir)
        : drawings.find((d) => d.kind === 'svg')?.url || firstSheetUrl,
      previewType: structPdfRel ? 'pdf' : 'image',
    },
    {
      id: 'doc-mep',
      docCategory: 'mep',
      title: isUiResidential ? 'Hồ sơ MEP (Điện E100 · ĐHKK M100 · Nước P100)' : 'Hồ sơ MEP (Điện · Nước · Hút khói)',
      formats: [mepPdfRel ? 'PDF' : null, mepElecDxfRel ? 'DXF' : null].filter(Boolean).length
        ? ([mepPdfRel ? 'PDF' : null, mepElecDxfRel ? 'DXF' : null].filter(Boolean) as string[])
        : ['JSON'],
      pages: `${(spec.mep_runs || []).length} tuyến ống nước · ${(spec.elec_runs || []).length} tuyến điện`,
      size: mepPdfRel
        ? formatBytesLabel(path.join(projectDir, mepPdfRel))
        : mepElecDxfRel
        ? formatBytesLabel(path.join(projectDir, mepElecDxfRel))
        : '—',
      summary: isUiResidential
        ? 'Bộ hồ sơ thi công A3 tách riêng Điện (E100–E114), Điều hòa Thông gió (M100–M104) & Cấp Thoát Nước (P100–P117, chi tiết WC 1:25 + 3D).'
        : 'Sơ đồ cấp thoát nước, bẫy mỡ bếp F&B, trục hút khói bếp, tủ điện MSB & mạch báo cháy.',
      downloadUrl: mepPdfRel
        ? buildAssetUrl(projectId, mepPdfRel, true, projectDir)
        : mepElecDxfRel
        ? buildAssetUrl(projectId, mepElecDxfRel, true)
        : null,
      downloads: [
        mkDl('PDF', 'Hồ sơ MEP A3 PDF (E100/M100/P100)', mepPdfRel),
        mkDl('DXF', 'Bản vẽ MEP tách 25 lớp AutoCAD DXF', mepElecDxfRel),
        mkDl('P-DXF', 'Cấp thoát nước M01 DXF', mepPlumbDxfRel !== mepElecDxfRel ? mepPlumbDxfRel : null),
      ].filter(Boolean),
      previewUrl: mepPdfRel
        ? buildAssetUrl(projectId, mepPdfRel, false, projectDir)
        : exteriorViews.find((v) => v.id === 'section-dollhouse')?.url || drawings.find((d) => d.kind === 'svg')?.url || firstSheetUrl,
      previewType: mepPdfRel ? 'pdf' : 'image',
    },
    {
      id: 'doc-boq',
      docCategory: 'boq',
      title: 'Bảng bóc tách vật tư (QTO / BOQ)',
      formats: [boqXlsxRel ? 'XLSX' : null, qtoCsvRel ? 'CSV' : null].filter(Boolean),
      pages: `${qtoGroupCount} nhóm cấu kiện QTO`,
      size: boqXlsxRel ? formatBytesLabel(path.join(projectDir, boqXlsxRel)) : '—',
      summary: 'Bảng tính khối lượng bóc tách tự động từ mô hình IFC4 kèm công thức kiểm tra phạm vi vật tư.',
      downloadUrl: boqXlsxRel
        ? buildAssetUrl(projectId, boqXlsxRel, true)
        : qtoCsvRel
        ? buildAssetUrl(projectId, qtoCsvRel, true)
        : null,
      downloads: [
        mkDl('XLSX', 'Bảng dự toán BOQ Excel', boqXlsxRel),
        mkDl('CSV', 'Bảng khối lượng QTO CSV', qtoCsvRel),
        mkDl('PDF', 'Dự toán PDF', estPdfRel),
        mkDl('DT-A3', 'Hồ sơ Dự toán A3 PDF', boqDossierPdfRel),
      ].filter(Boolean),
      previewUrl: null,
      previewType: 'boq',
    },
    {
      id: 'doc-estimate',
      docCategory: 'boq',
      title: 'Bảng dự toán thi công (PDF)',
      formats: [estPdfRel ? 'PDF' : 'JSON', boqDossierPdfRel ? 'A3' : null].filter(Boolean),
      pages: 'Báo cáo tổng hợp',
      size: estPdfRel ? formatBytesLabel(path.join(projectDir, estPdfRel)) : '—',
      summary: 'Dự toán tách rõ Mode 1 (khái toán m²) và Mode 2 (BOQ chi tiết), kèm kiểm tra sai lệch phạm vi.',
      downloadUrl: estPdfRel ? buildAssetUrl(projectId, estPdfRel, true) : null,
      downloads: [
        mkDl('PDF', 'Dự toán tóm tắt PDF', estPdfRel),
        mkDl('A3', 'Hồ sơ Dự toán A3 (DT-00..DT-N)', boqDossierPdfRel),
      ].filter(Boolean),
      previewUrl: estPdfPreviewUrl,
      previewType: estPdfPreviewUrl ? 'pdf' : 'dossier',
    },
    ...(cobieXlsxRel
      ? [
          {
            id: 'doc-cobie',
            docCategory: 'bim',
            title: 'Bảng bàn giao thiết bị COBie (.xlsx)',
            formats: ['XLSX'],
            pages: '10 sheet COBie v2.4',
            size: formatBytesLabel(path.join(projectDir, cobieXlsxRel)),
            summary: 'Dữ liệu Facility, Floor, Space, Zone, Type, Component & System chuẩn quốc tế.',
            downloadUrl: buildAssetUrl(projectId, cobieXlsxRel, true),
            previewUrl: null,
            previewType: 'boq',
          },
        ]
      : []),
    ...(bcfZipRel
      ? [
          {
            id: 'doc-bcf',
            docCategory: 'bim',
            title: 'Nhật ký kiểm định OpenBIM (.bcfzip)',
            formats: ['BCFZIP'],
            pages: 'BCF 2.1 QA Topics',
            size: formatBytesLabel(path.join(projectDir, bcfZipRel)),
            summary: 'Danh sách điểm kiểm tra & góc nhìn 3D tương thích BIMcollab / Bonsai.',
            downloadUrl: buildAssetUrl(projectId, bcfZipRel, true),
            previewUrl: null,
            previewType: 'dossier',
          },
        ]
      : []),
    ...(sovereignBlendRel
      ? [
          {
            id: 'doc-sovereign-blend',
            docCategory: 'bim',
            title: 'Mô hình 3D gốc Blender & Web GLB (scene.blend · .glb)',
            formats: ['BLEND', 'GLB'],
            pages: 'Cycles OPTIX + OpenBIM Core',
            size: formatBytesLabel(path.join(projectDir, sovereignBlendRel)),
            summary: 'Mô hình 3D gốc đầy đủ vật liệu, nội thất, ánh sáng, OpenBIM Core và mô hình GLB cho trình xem Web 3D.',
            downloadUrl: buildAssetUrl(projectId, sovereignBlendRel, true, projectDir),
            previewUrl: exteriorViews[0]?.url || null,
            previewType: 'image',
          },
        ]
      : []),
    ...(showcaseVideoRel
      ? [
          {
            id: 'doc-showcase-video',
            docCategory: 'render',
            title: 'Video Trình diễn Phối cảnh Kiến trúc (.mp4)',
            formats: ['MP4'],
            pages: 'Video H.264 720p',
            size: formatBytesLabel(path.join(projectDir, showcaseVideoRel)),
            summary: 'Phim trình diễn tổng hợp các góc ngoại thất, nội thất 192 spp & mặt cắt công trình để gửi Chủ đầu tư.',
            downloadUrl: buildAssetUrl(projectId, showcaseVideoRel, true, projectDir),
            previewUrl: buildAssetUrl(projectId, showcaseVideoRel, false, projectDir),
            previewType: 'video',
          },
        ]
      : []),
    ...(turntableVideoRel
      ? [
          {
            id: 'doc-turntable-video',
            docCategory: 'render',
            title: 'Video 3D Fly-by / Turntable Cycles OPTIX (.mp4)',
            formats: ['MP4'],
            pages: 'Blender Cycles OPTIX 3D Camera Orbit',
            size: formatBytesLabel(path.join(projectDir, turntableVideoRel)),
            summary: 'Phim quay quỹ đạo camera 3D thực trực tiếp trong Blender 4.2 Cycles OPTIX từ mô hình scene.blend.',
            downloadUrl: buildAssetUrl(projectId, turntableVideoRel, true, projectDir),
            previewUrl: buildAssetUrl(projectId, turntableVideoRel, false, projectDir),
            previewType: 'video',
          },
        ]
      : []),
    ...(submittalPdfRel
      ? [
          {
            id: 'doc-submittal',
            docCategory: 'bim',
            title: 'Thuyết minh Kỹ thuật & Phiếu Thiết bị (Submittal PDF)',
            formats: ['PDF'],
            pages: 'Thuyết minh + Catalog SKU',
            size: formatBytesLabel(path.join(projectDir, submittalPdfRel)),
            summary: 'Thuyết minh thiết kế TCVN 5671:2012, kiểm định 16 cổng & bảng thông số cửa/thiết bị.',
            downloadUrl: buildAssetUrl(projectId, submittalPdfRel, true),
            previewUrl: buildAssetUrl(projectId, submittalPdfRel, false, projectDir),
            previewType: 'pdf',
          },
        ]
      : []),
    {
      id: 'doc-zip',
      docCategory: 'all',
      title: 'Trọn bộ hồ sơ bàn giao AI Architect',
      formats: [fullZipRel ? 'ZIP' : 'IFC', 'PDF', 'DXF', 'GLB', 'BLEND'],
      pages: `Revision ${rev.toUpperCase()}`,
      size: fullZipRel ? formatBytesLabel(path.join(projectDir, fullZipRel)) : '—',
      summary: 'Gói bàn giao thiết kế & thi công thuần túy: Bản vẽ PDF A3/DXF, Mô hình BIM (IFC4/GLB/Blender), Dự toán BOQ/COBie, Ảnh phối cảnh Render & Biên bản thẩm tra ký kết PDF.',
      downloadUrl: fullZipRel
        ? buildAssetUrl(projectId, fullZipRel, true)
        : archPdfRel
        ? buildAssetUrl(projectId, archPdfRel, true)
        : null,
      previewUrl: archPdfPreviewUrl || exteriorViews[0]?.url || firstSheetUrl,
      previewType: archPdfPreviewUrl ? 'pdf' : exteriorViews[0]?.url ? 'image' : 'dossier',
    },
  ];

  const glbUrl = glbRel ? buildAssetUrl(projectId, glbRel, false, projectDir) : null;
  const sovereignMetrics = readJsonSafe(path.join(projectDir, revPrefix, 'sovereign_studio', 'sovereign_metrics.json'));
  const spatialLayoutContract = readJsonSafe(path.join(projectDir, 'inputs', 'spatial_layout_contract.json'));
  const rawFeasibility =
    readJsonSafe(path.join(projectDir, 'inputs', 'reference_feasibility_report.json')) ||
    spatialLayoutContract?.feasibility_report ||
    null;
  const rawDecision = readJsonSafe(path.join(projectDir, 'inputs', 'feasibility_decision.json')) || null;
  const feasibilityDecision =
    rawDecision && typeof rawDecision === 'object'
      ? {
          approved: Boolean(rawDecision.approved),
          mode: String(rawDecision.mode || 'approve_harmonized'),
          userNotes: String(rawDecision.userNotes || ''),
          decidedAt: rawDecision.decidedAt || null,
        }
      : null;
  const feasibilityReport =
    rawFeasibility && typeof rawFeasibility === 'object'
      ? {
          has_conflicts: Boolean(rawFeasibility.has_conflicts),
          user_intent_preserved_pct:
            rawFeasibility.user_intent_preserved_pct != null ? Number(rawFeasibility.user_intent_preserved_pct) : null,
          summary_vi: typeof rawFeasibility.summary_vi === 'string' ? rawFeasibility.summary_vi : '',
          contradictions: Array.isArray(rawFeasibility.contradictions) ? rawFeasibility.contradictions.slice(0, 6) : [],
        }
      : null;
  const gauntletCritic = readJsonSafe(path.join(projectDir, revPrefix, 'gauntlet', 'round_01_refined', 'critic_report.json'));
  const gauntletMeta = readJsonSafe(path.join(projectDir, revPrefix, 'gauntlet', 'round_01_refined', 'gauntlet_meta.json'));
  const gauntletSummary = readJsonSafe(path.join(projectDir, revPrefix, 'gauntlet', 'gauntlet_summary.json'));
  const hasSovShowcase = Boolean(findFirstExisting(projectDir, [`${revPrefix}/sovereign_studio/renders/00_showcase_6cam.png`]));
  const collectStoreyCards = (
    subDirs: string[],
    re: RegExp,
    labelPrefix: string
  ): Array<{ storeyId: string; title: string; url: string; thumbUrl: string }> => {
    const byStorey = new Map<string, { storeyId: string; title: string; url: string; thumbUrl: string }>();
    for (const relDir of subDirs) {
      const absDir = path.join(projectDir, relDir);
      if (!fs.existsSync(absDir)) continue;
      for (const fn of fs.readdirSync(absDir)) {
        const m = fn.match(re);
        if (!m) continue;
        const sid = String(m[1]).toUpperCase();
        if (byStorey.has(sid)) continue;
        const rel = `${relDir}/${fn}`;
        byStorey.set(sid, {
          storeyId: sid,
          title: `${labelPrefix} ${sid}`,
          url: buildAssetUrl(projectId, rel, false, projectDir),
          thumbUrl: buildThumbUrl(projectId, rel, 640, projectDir),
        });
      }
    }
    return [...byStorey.values()].sort((a, b) => a.storeyId.localeCompare(b.storeyId, undefined, { numeric: true }));
  };
  const planOrthoByStorey = collectStoreyCards(
    [`${revPrefix}/sovereign_studio/renders`, `${revPrefix}/gauntlet/round_01_refined`],
    /^09_plan_ortho_(F\d+)\.png$/i,
    'Ortho 3D'
  );
  const plan2dByStorey = collectStoreyCards(
    [`${revPrefix}/sovereign_studio/plans_2d`],
    /^plan_2d_(F\d+)\.png$/i,
    'Mặt bằng 2D'
  );
  const parity2d3d = sovereignMetrics?.parity_2d_3d ?? gauntletMeta?.parity_2d_3d ?? null;
  const gauntlet = {
    ready: Boolean(showcase6Rel || bp4Rel),
    blueprint4PanelUrl: bp4Rel ? buildAssetUrl(projectId, bp4Rel, false, projectDir) : null,
    blueprint4PanelThumbUrl: bp4Rel ? buildThumbUrl(projectId, bp4Rel, 640, projectDir) : null,
    blueprint4PanelDxfUrl: bp4DxfRel ? buildAssetUrl(projectId, bp4DxfRel, true, projectDir) : null,
    nanoBanana4TileUrl: nbSheetRel ? buildAssetUrl(projectId, nbSheetRel, false, projectDir) : null,
    nanoBanana4TileThumbUrl: nbSheetRel ? buildThumbUrl(projectId, nbSheetRel, 640, projectDir) : null,
    showcase6CamUrl: showcase6Rel ? buildAssetUrl(projectId, showcase6Rel, false, projectDir) : null,
    showcase6CamThumbUrl: showcase6Rel ? buildThumbUrl(projectId, showcase6Rel, 640, projectDir) : null,
    heroFrontUrl: heroGltRel ? buildAssetUrl(projectId, heroGltRel, false, projectDir) : null,
    twilightGlowUrl: twilightGltRel ? buildAssetUrl(projectId, twilightGltRel, false, projectDir) : null,
    sectionAACutawayUrl: sectionGltRel ? buildAssetUrl(projectId, sectionGltRel, false, projectDir) : null,
    sectionAACutawayThumbUrl: sectionGltRel ? buildThumbUrl(projectId, sectionGltRel, 640, projectDir) : null,
    interiorHeroUrl: interiorHeroRel ? buildAssetUrl(projectId, interiorHeroRel, false, projectDir) : null,
    interiorHeroThumbUrl: interiorHeroRel ? buildThumbUrl(projectId, interiorHeroRel, 640, projectDir) : null,
    planCutawayUrl: planCutawayRel ? buildAssetUrl(projectId, planCutawayRel, false, projectDir) : null,
    planCutawayThumbUrl: planCutawayRel ? buildThumbUrl(projectId, planCutawayRel, 640, projectDir) : null,
    planOrthoTopdownUrl: planOrthoRel ? buildAssetUrl(projectId, planOrthoRel, false, projectDir) : null,
    planOrthoTopdownThumbUrl: planOrthoRel ? buildThumbUrl(projectId, planOrthoRel, 640, projectDir) : null,
    planOrthoByStorey,
    plan2dByStorey,
    parity2d3d,
    meshQa: sovereignMetrics?.mesh_qa ?? gauntletMeta?.mesh_qa ?? null,
    hasSpatialContract: Boolean(
      spatialLayoutContract &&
        ((Array.isArray(spatialLayoutContract.rooms) && spatialLayoutContract.rooms.length > 0) ||
          (spatialLayoutContract.storeys && Object.keys(spatialLayoutContract.storeys).length > 0))
    ),
    suggestedAlternativeUrl: suggestedAltRel ? buildAssetUrl(projectId, suggestedAltRel, false, projectDir) : null,
    suggestedAlternativeThumbUrl: suggestedAltRel ? buildThumbUrl(projectId, suggestedAltRel, 640, projectDir) : null,
    feasibilityReport,
    feasibilityDecision,
    interiorCutawayCompareUrl: interiorCutawayCompareRel ? buildAssetUrl(projectId, interiorCutawayCompareRel, false, projectDir) : null,
    interiorCutawayCompareThumbUrl: interiorCutawayCompareRel ? buildThumbUrl(projectId, interiorCutawayCompareRel, 640, projectDir) : null,
    beforeVsAfterMatrixUrl: matrixGltRel ? buildAssetUrl(projectId, matrixGltRel, false, projectDir) : null,
    beforeVsAfterMatrixThumbUrl: matrixGltRel ? buildThumbUrl(projectId, matrixGltRel, 640, projectDir) : null,
    sovereignBlendUrl: sovereignBlendRel ? buildAssetUrl(projectId, sovereignBlendRel, true, projectDir) : null,
    sovereignGlbUrl: sovereignGlbRel ? buildAssetUrl(projectId, sovereignGlbRel, true, projectDir) : null,
    showcaseVideoUrl: showcaseVideoRel ? buildAssetUrl(projectId, showcaseVideoRel, false, projectDir) : null,
    turntableVideoUrl: turntableVideoRel ? buildAssetUrl(projectId, turntableVideoRel, false, projectDir) : null,
    criticScore: (hasSovShowcase ? sovereignMetrics?.best_score : null) ?? gauntletCritic?.critic_score_100 ?? gauntletSummary?.critic_score_100 ?? null,
    provenanceSummary: gauntletCritic?.provenance_summary ?? gauntletSummary?.provenance_summary ?? null,
    cyclesBackend: (hasSovShowcase ? 'OPTIX' : null) ?? gauntletMeta?.cycles_backend ?? gauntletSummary?.cycles_backend ?? null,
    csgVolumeM3: gauntletSummary?.csg_volume_m3 ?? null,
    maxRounds: Number(sovereignMetrics?.max_rounds_setting ?? gauntletSummary?.max_rounds ?? 3),
    mode: (hasSovShowcase ? sovereignMetrics?.mode : null) ?? gauntletSummary?.mode ?? null,
    imageProvider: gauntletSummary?.image_provider ?? 'agy_cli',
    updatedAt: sovereignMetrics?.updated_at ?? gauntletSummary?.updated_at ?? null,
    totalWallS: sovereignMetrics?.total_wall_s ?? gauntletSummary?.elapsed_s ?? null,
    totalWallMin:
      sovereignMetrics?.total_wall_min ??
      (gauntletSummary?.elapsed_s != null ? Number((Number(gauntletSummary.elapsed_s) / 60).toFixed(2)) : null),
    finalRenderS: sovereignMetrics?.final_render_s ?? null,
    roundsExecuted: sovereignMetrics?.rounds_executed ?? null,
    bestRound: sovereignMetrics?.best_round ?? null,
    roundTimings: Array.isArray(sovereignMetrics?.rounds)
      ? sovereignMetrics.rounds.map((r: any) => ({
          round: r.round,
          label: r.label,
          renderS: r.render_s ?? null,
          agentS: r.agent_s ?? null,
          criticS: r.critic_s ?? null,
          score: r.visual_score_100 ?? null,
        }))
      : [],
  };

  const refManifest = readJsonSafe(path.join(projectDir, 'inputs', 'reference_manifest.json'));
  const referenceImages: Array<{ index: number; role: string; name: string; url: string; thumbUrl: string }> = [];
  if (Array.isArray(refManifest?.images)) {
    for (const item of refManifest.images) {
      const fn = String(item?.filename || (item?.path ? path.basename(String(item.path)) : '')).trim();
      if (!fn) continue;
      const rel = `inputs/${fn}`;
      if (!fs.existsSync(path.join(projectDir, rel))) continue;
      referenceImages.push({
        index: Number(item?.index || referenceImages.length + 1),
        role: String(item?.role || 'reference'),
        name: String(item?.name || fn),
        url: buildAssetUrl(projectId, rel, false, projectDir),
        thumbUrl: buildThumbUrl(projectId, rel, 640, projectDir),
      });
    }
  } else {
    const inputsDir = path.join(projectDir, 'inputs');
    if (fs.existsSync(inputsDir)) {
      const files = fs
        .readdirSync(inputsDir)
        .filter((f) => /\.(?:jpg|jpeg|png|webp)$/i.test(f) && !f.toLowerCase().includes('blueprint'))
        .sort();
      files.forEach((fn, idx) => {
        const rel = `inputs/${fn}`;
        referenceImages.push({
          index: idx + 1,
          role: idx === 0 ? 'exterior' : idx === 1 ? 'interior' : idx === 2 ? 'floorplan_cutaway' : 'reference',
          name: fn,
          url: buildAssetUrl(projectId, rel, false, projectDir),
          thumbUrl: buildThumbUrl(projectId, rel, 640, projectDir),
        });
      });
    }
  }

  const consultationPlans: Array<{ round: number; name: string; url: string; thumbUrl: string }> = [];
  const inputsDirForPlans = path.join(projectDir, 'inputs');
  if (fs.existsSync(inputsDirForPlans)) {
    const planFileRe = /^concept_2d_plan_v(\d+)(?:_(F\d+))?\.png$/i;
    const planFiles = fs
      .readdirSync(inputsDirForPlans)
      .filter((f) => planFileRe.test(f));
    planFiles.sort((a, b) => {
      const ma = a.match(planFileRe);
      const mb = b.match(planFileRe);
      const ra = Number(ma?.[1] || 0);
      const rb = Number(mb?.[1] || 0);
      if (ra !== rb) return ra - rb;
      return String(ma?.[2] || '').localeCompare(String(mb?.[2] || ''), undefined, { numeric: true });
    });
    for (const fn of planFiles) {
      const roundNum = Number(fn.match(planFileRe)?.[1] || 1);
      const rel = `inputs/${fn}`;
      consultationPlans.push({
        round: roundNum,
        name: fn,
        url: buildAssetUrl(projectId, rel, false, projectDir),
        thumbUrl: buildThumbUrl(projectId, rel, 640, projectDir),
      });
    }
  }
  const approvedPlanRel = findFirstExisting(projectDir, ['inputs/concept_2d_plan_approved.png']);
  const approvedConcept2dUrl = approvedPlanRel
    ? buildAssetUrl(projectId, approvedPlanRel, false, projectDir)
    : consultationPlans[consultationPlans.length - 1]?.url || null;
  const approvedConcept2dThumbUrl = approvedPlanRel
    ? buildThumbUrl(projectId, approvedPlanRel, 640, projectDir)
    : consultationPlans[consultationPlans.length - 1]?.thumbUrl || null;
  const approved3dRel = findFirstExisting(projectDir, ['inputs/concept_3d_preview_approved.png']);
  const approvedConcept3dUrl = approved3dRel
    ? buildAssetUrl(projectId, approved3dRel, false, projectDir)
    : null;
  const approvedConcept3dThumbUrl = approved3dRel
    ? buildThumbUrl(projectId, approved3dRel, 640, projectDir)
    : null;

  return {
    heroExterior: exteriorViews[0]?.url || referenceImages[0]?.url || null,
    exteriorViews,
    interiorViews,
    referenceImages,
    consultationPlans,
    approvedConcept2dUrl,
    approvedConcept2dThumbUrl,
    approvedConcept3dUrl,
    approvedConcept3dThumbUrl,
    glbUrl,
    ifcUrl: ifcRel ? buildAssetUrl(projectId, ifcRel) : null,
    boqXlsxUrl: boqXlsxRel ? buildAssetUrl(projectId, boqXlsxRel, true) : null,
    cobieXlsxUrl: cobieXlsxRel ? buildAssetUrl(projectId, cobieXlsxRel, true) : null,
    submittalPdfUrl: submittalPdfRel ? buildAssetUrl(projectId, submittalPdfRel, true) : null,
    bcfZipUrl: bcfZipRel ? buildAssetUrl(projectId, bcfZipRel, true) : null,
    archPdfUrl: archPdfRel ? buildAssetUrl(projectId, archPdfRel, true) : null,
    masterDossierPdfUrl: masterDossierPdfRel ? buildAssetUrl(projectId, masterDossierPdfRel, true) : null,
    boqDossierPdfUrl: boqDossierPdfRel ? buildAssetUrl(projectId, boqDossierPdfRel, true) : null,
    archDxfUrl: archDxfRel ? buildAssetUrl(projectId, archDxfRel, true) : null,
    structDxfUrl: structDxfRel ? buildAssetUrl(projectId, structDxfRel, true) : null,
    mepDxfUrl: mepElecDxfRel ? buildAssetUrl(projectId, mepElecDxfRel, true) : null,
    estPdfUrl: estPdfRel ? buildAssetUrl(projectId, estPdfRel, true) : null,
    bbsCsvUrl: bbsCsvRel ? buildAssetUrl(projectId, bbsCsvRel, true, projectDir) : null,
    handoffCsvUrl: handoffCsvRel ? buildAssetUrl(projectId, handoffCsvRel, true, projectDir) : null,
    handoffJsonUrl: handoffJsonRel ? buildAssetUrl(projectId, handoffJsonRel, true, projectDir) : null,
    showcaseVideoUrl: showcaseVideoRel ? buildAssetUrl(projectId, showcaseVideoRel, false, projectDir) : null,
    turntableVideoUrl: turntableVideoRel ? buildAssetUrl(projectId, turntableVideoRel, false, projectDir) : null,
    drawings,
    deliverables,
    gauntlet,
  };
}

/** Strip internal model/provider identifiers before exposing aiSynthesis to end users. */
export function sanitizePublicAiSynthesis(raw: any): Record<string, any> | null {
  if (!raw || typeof raw !== 'object') return null;
  const out: Record<string, any> = { ...raw };
  delete out.model_used;
  delete out.vision_model_used;
  delete out.planner_model_used;
  if (out.visual_analysis && typeof out.visual_analysis === 'object') {
    const va = { ...out.visual_analysis };
    delete va.vision_model_used;
    delete va.model_used;
    out.visual_analysis = va;
  }
  if (out.build_plan && typeof out.build_plan === 'object') {
    const bp = { ...out.build_plan };
    delete bp.planner_model_used;
    delete bp.model_used;
    out.build_plan = bp;
  }
  return out;
}

const MAX_BUNDLE_CACHE_ENTRIES = 24;
const bundleCache = new Map<string, { sig: string; bundle: any; ts: number }>();

function statStampFast(p: string): string {
  try {
    if (!fs.existsSync(p)) return '0';
    const st = fs.statSync(p);
    return `${st.mtimeMs}:${st.size}`;
  } catch {
    return '0';
  }
}

function computeBundleCacheSig(projectDir: string, rev: string, revDir: string): string {
  const paths = [
    path.join(revDir, 'design_spec.json'),
    path.join(revDir, 'cost', 'estimate.json'),
    path.join(revDir, 'cost', 'areas.json'),
    path.join(revDir, 'cost', 'quick_estimate.json'),
    path.join(revDir, 'build', 'design.ifc'),
    path.join(revDir, 'build', 'structure_check.json'),
    path.join(revDir, 'build', 'check_report.json'),
    path.join(revDir, 'build', 'construction_readiness_audit.json'),
    path.join(revDir, 'reports', 'clash_report.json'),
    path.join(revDir, 'drawings', 'dossier_quality_scorecard.json'),
    path.join(revDir, 'sovereign_studio', 'sovereign_metrics.json'),
    path.join(revDir, 'sovereign_dossier', 'dossier_live_status.json'),
    path.join(revDir, 'approvals.json'),
    path.join(revDir, 'flow', 'state.json'),
    path.join(projectDir, 'inputs', 'locks.json'),
    path.join(projectDir, 'inputs', 'ui_design_context.json'),
    path.join(projectDir, 'pricebook.json'),
    path.join(revDir, 'drawings'),
    path.join(revDir, 'sovereign_studio', 'renders'),
    path.join(revDir, 'archviz', 'renders'),
    path.join(revDir, 'ai_architect'),
    path.join(revDir, 'cost'),
    path.join(revDir, 'build'),
    path.join(projectDir, 'inputs'),
    path.join(projectDir, `Ho_So_Ban_Giao_${rev}_Full.zip`),
    path.join(projectDir, `Ho_So_Ban_Giao_${rev}_AIArchitect.zip`),
  ];
  return paths.map((p) => statStampFast(p)).join('|');
}

export function buildCadFabricPresentationBundle(projectId: string, requestedRev?: string) {
  const projects = discoverCadFabricProjects();
  const project = projects.find((p) => p.id === projectId);
  if (!project) return null;

  const rev =
    requestedRev && project.revisions.includes(requestedRev) ? requestedRev : project.latestRev;
  const revDir = path.join(project.dirPath, 'revisions', rev);
  const specPath = path.join(revDir, 'design_spec.json');
  if (!fs.existsSync(specPath)) return null;

  const cacheKey = `${project.id}:${rev}`;
  const cacheSig = computeBundleCacheSig(project.dirPath, rev, revDir);
  const cached = bundleCache.get(cacheKey);
  if (cached && cached.sig === cacheSig) {
    return cached.bundle;
  }

  const spec = readJsonSafe(specPath);
  if (!spec) return null;

  const estimate = readJsonSafe(path.join(revDir, 'cost', 'estimate.json'));
  const areas = readJsonSafe(path.join(revDir, 'cost', 'areas.json'));
  const codecheck = readJsonSafe(path.join(revDir, 'build', 'codecheck.json'));
  const checkReport = readJsonSafe(path.join(revDir, 'build', 'check_report.json'));
  const structureCheck = readJsonSafe(path.join(revDir, 'build', 'structure_check.json'));
  const clashReport =
    readJsonSafe(path.join(revDir, 'reports', 'clash_report.json')) ||
    readJsonSafe(path.join(revDir, 'build', 'clash_report.json'));
  const scorecard = readJsonSafe(path.join(revDir, 'build', 'stage_scorecard.json'));
  const pipelineQaLoop = readJsonSafe(path.join(revDir, 'build', 'pipeline_qa_loop.json'));
  const constructionReadiness = readJsonSafe(path.join(revDir, 'build', 'construction_readiness_audit.json'));
  const approvals = readJsonSafe(path.join(revDir, 'approvals.json'));
  const flowState = readJsonSafe(path.join(revDir, 'flow', 'state.json'));
  const locksDoc = readJsonSafe(path.join(project.dirPath, 'inputs', 'locks.json'));
  const uiCtx = readJsonSafe(path.join(project.dirPath, 'inputs', 'ui_design_context.json'));
  const aiSynthesis = readJsonSafe(path.join(revDir, 'ai_synthesis.json'));
  const briefText = readTextSafe(path.join(project.dirPath, 'inputs', 'brief.txt'));

  const cadModel = buildCadModel(spec);
  const floorplan = buildMappedFloorplan(spec, project.id, rev, areas);
  const budget = buildBudgetAndBoq(project.dirPath, `revisions/${rev}`, estimate, areas, spec);
  const assets = buildAssetsAndDeliverables(project.id, project.dirPath, rev, spec);
  if (!assets.heroExterior && uiCtx?.previewImageUrl) {
    assets.heroExterior = uiCtx.previewImageUrl;
  }

  // Derive accurate completedStages & DAG staleStages from disk artifacts + mtimes
  const statMtime = (p: string): number => {
    try {
      return fs.existsSync(p) ? fs.statSync(p).mtimeMs : 0;
    } catch {
      return 0;
    }
  };
  const specMtime = statMtime(path.join(revDir, 'design_spec.json'));
  const ifcMtime = statMtime(path.join(revDir, 'build', 'design.ifc'));
  const structMtime = statMtime(path.join(revDir, 'build', 'structure_check.json'));
  const clashMtime = Math.max(
    statMtime(path.join(revDir, 'build', 'clash_report.json')),
    statMtime(path.join(revDir, 'reports', 'clash_report.json'))
  );
  const estMtime = statMtime(path.join(revDir, 'cost', 'estimate.json'));
  const zipMtime = Math.max(
    statMtime(path.join(project.dirPath, `Ho_So_Ban_Giao_${rev}_Full.zip`)),
    statMtime(path.join(project.dirPath, `Ho_So_Ban_Giao_${rev}_AIArchitect.zip`))
  );

  const isConceptSeedOnly =
    spec.schema_stage === 'CONCEPT_SEED' &&
    !assets.glbUrl &&
    assets.exteriorViews.length === 0 &&
    !assets.ifcUrl;

  const completedStages: number[] = [1];
  if (!isConceptSeedOnly) {
    if (assets.glbUrl || assets.exteriorViews.length > 0) completedStages.push(2);
    if (
      estimate ||
      fs.existsSync(path.join(revDir, 'cost', 'quick_estimate.json')) ||
      flowState?.steps?.aa_03_quick_budget?.status === 'ok'
    ) {
      completedStages.push(3);
    }
    if (
      checkReport ||
      codecheck ||
      spec.schema_stage === 'ARCHITECTURAL_FROZEN' ||
      spec.schema_stage === 'FULL_BIM' ||
      flowState?.steps?.aa_04_floorplan_freeze?.status === 'ok'
    ) {
      completedStages.push(4);
    }
    if (assets.ifcUrl || fs.existsSync(path.join(revDir, 'build', 'element_map.json'))) {
      completedStages.push(5);
    }
    if (assets.interiorViews.length > 0 || fs.existsSync(path.join(revDir, 'archviz', 'scene', 'scene_manifest.json'))) {
      completedStages.push(6);
    }
    if (structureCheck || flowState?.steps?.aa_07_structure_sync?.status === 'ok') {
      completedStages.push(7);
    }
    if (clashReport || flowState?.steps?.aa_08_mep_coord?.status === 'ok') {
      completedStages.push(8);
    }
    if (assets.boqXlsxUrl || (estimate?.boq_lines && estimate.boq_lines.length > 0)) {
      completedStages.push(9);
    }
    if (
      zipMtime > 0 ||
      fs.existsSync(path.join(revDir, 'decisions.json')) ||
      Boolean(scorecard)
    ) {
      completedStages.push(10);
    }
  }

  const staleStages: number[] = Array.isArray(spec?.ui_meta?.stale_stages)
    ? Array.from<number>(
        new Set<number>(
          (spec.ui_meta.stale_stages as unknown[])
            .map((n) => Number(n))
            .filter((n): n is number => Number.isFinite(n) && n >= 2 && n <= 10)
        )
      ).sort((a, b) => a - b)
    : [];

  const infoState = (() => {
    if (project.revisions.length > 0 && rev !== project.revisions[0]) {
      return { state: 'ARCHIVE', label: 'Lưu trữ' };
    }
    if (approvals?.is_construction_released && approvals?.current_spec_sha256) {
      return { state: 'PUBLISHED', label: 'Đã phát hành' };
    }
    if (checkReport?.all_ok || checkReport?.summary?.all_ok) {
      return { state: 'SHARED', label: 'Chia sẻ phối hợp' };
    }
    return { state: 'WIP', label: 'Đang làm' };
  })();

  const nonRoofStoreys = cadModel.storeys.filter((s: any) => !s.isRoof);
  const styleLabel =
    spec.interior_studio?.style_name_vi ||
    (spec.building_type === 'fnb_shophouse' ? 'Nhà hàng Phố Hiện Đại · Tropical Craft' : 'Kiến trúc Hiện Đại');
  const purposeLabel =
    spec.building_type === 'fnb_shophouse' ? 'Nhà hàng F&B · Kinh doanh ẩm thực' : 'Công trình kiến trúc BIM';

  const resultBundle = {
    ok: true,
    project: {
      id: project.id,
      projectCode: spec.project_id || project.projectCode,
      name: spec.name || project.name,
      rev,
      revisions: project.revisions,
      buildingType: spec.building_type || 'architecture',
      houseTypeId: spec.house_type_id || uiCtx?.houseTypeId || null,
      uiProjectCode: uiCtx?.uiProjectCode || null,
      templateId: spec.ui_template_id || uiCtx?.templateId || null,
      previewImageUrl: uiCtx?.previewImageUrl || assets.heroExterior || null,
      schemaStage: spec.schema_stage || (assets.ifcUrl ? 'FULL_BIM' : 'CONCEPT_SEED'),
      completedStages,
      staleStages,
      infoState,
      approvals: approvals || null,
      locks: locksDoc?.locks || {},
      briefText,
      palette: spec.palette || {},
      exteriorConfig: spec.exterior_config || null,
      epistemicRegistry: spec.epistemic_registry || [],
      codecheckSummary: codecheck
        ? {
            passed: Boolean(codecheck.passed ?? codecheck.ok ?? true),
            checksCount: Array.isArray(codecheck.checks) ? codecheck.checks.length : 0,
          }
        : null,
      structureSummary: structureCheck || null,
      structuralBbsStatus: (() => {
        const sdet = spec.structural_detailing || {};
        const sched = spec.approved_rebar_schedule || null;
        const approved = Boolean(sched && sched.approver_name && sched.approval_id && Array.isArray(sched.bars) && sched.bars.length > 0);
        return {
          approved,
          mode: sdet.mode || (approved ? 'ENGINEER_APPROVED' : 'PRELIMINARY_TCVN_5574'),
          approverName: sched?.approver_name || sdet.bbs_approver_name || null,
          approvalId: sched?.approval_id || sdet.bbs_approval_id || null,
          approvedDate: sched?.approved_date || null,
          draftBarsCount: Array.isArray(sdet.draft_bbs_template_bars) ? sdet.draft_bbs_template_bars.length : 0,
          approvedBarsCount: Array.isArray(sched?.bars) ? sched.bars.length : 0,
          totalNetMassKg: Number(estimate?.bbs_summary?.total_net_mass_kg ?? sdet?.total_net_mass_kg ?? 0) || null,
          totalPurchasedMassKg: Number(estimate?.bbs_summary?.total_purchased_stock_mass_kg ?? sdet?.total_purchased_stock_mass_kg ?? 0) || null,
          handoffCsvUrl: assets.handoffCsvUrl || null,
          handoffJsonUrl: assets.handoffJsonUrl || null,
          bbsCsvUrl: assets.bbsCsvUrl || null,
        };
      })(),
      scorecard: scorecard || null,
      dossierScorecard: readJsonSafe(path.join(revDir, 'drawings', 'dossier_quality_scorecard.json')) || null,
      dossierLiveStatus: readJsonSafe(path.join(revDir, 'sovereign_dossier', 'dossier_live_status.json')) || null,
      dossierArbitration: readJsonSafe(path.join(revDir, 'sovereign_dossier', 'dossier_arbitration_report.json')) || null,
      dossierParallelReport: (() => {
        const rep = readJsonSafe(path.join(revDir, 'drawings', 'dossier_parallel_agents_report.json'));
        if (!rep || typeof rep !== 'object') return null;
        const outAgents: Record<string, any> = {};
        for (const disc of ['KT', 'KC', 'MEP', 'DT']) {
          const ag = rep.agents?.[disc];
          if (ag && typeof ag === 'object') {
            outAgents[disc] = {
              ok: Boolean(ag.ok),
              status: ag.status || '',
              sheet_count: Number(ag.sheet_count || 0),
              elapsed_s: Number(ag.elapsed_s || 0),
              sheet_codes: Array.isArray(ag.sheet_codes) ? ag.sheet_codes.slice(0, 80) : [],
            };
          }
        }
        return {
          ok: Boolean(rep.ok),
          generated_at: rep.generated_at || '',
          concurrency: rep.concurrency || null,
          agents: outAgents,
        };
      })(),
      dossierVisualAudit: (() => {
        const va = readJsonSafe(path.join(revDir, 'drawings', 'dossier_visual_audit.json'));
        if (!va || typeof va !== 'object') return null;
        const toRelUrl = (absOrRel: string) => {
          if (!absOrRel) return null;
          const rel = path.isAbsolute(absOrRel) ? path.relative(project.dirPath, absOrRel) : absOrRel;
          if (!rel || rel.startsWith('..')) return null;
          return buildAssetUrl(projectId, rel.replace(/\\/g, '/'), false, project.dirPath);
        };
        return {
          ...va,
          contactSheetUrl: toRelUrl(String(va.contact_sheet_png || '')),
          audited_sheets: Array.isArray(va.audited_sheets)
            ? va.audited_sheets.map((s: any) => ({
                ...s,
                assetUrl: toRelUrl(String(s?.png_path || '')),
              }))
            : [],
        };
      })(),
      constructionReadiness: constructionReadiness || null,
    },
    requirements: {
      landWidth: cadModel.site.widthM,
      landLength: cadModel.site.depthM,
      floors: nonRoofStoreys.length || 1,
      bedrooms: (() => {
        const bedCnt = (spec.spaces || []).filter((sp: any) => String(sp.kind || '').toLowerCase() === 'bedroom').length;
        return bedCnt > 0 ? bedCnt : Number(uiCtx?.bedrooms) || Math.max(1, nonRoofStoreys.length);
      })(),
      style: styleLabel,
      purpose: purposeLabel,
      targetBudgetM: Number(spec.target_budget_m) || budget.quickReferenceM || 0,
    },
    areas: areas || {
      site_area_m2: round2(cadModel.site.widthM * cadModel.site.depthM),
      gross_floor_area_m2: budget.totalFloorArea,
      net_usable_indoor_m2: round2(budget.totalFloorArea * 0.83),
      building_footprint_m2: round2(cadModel.site.widthM * cadModel.site.depthM * 0.9),
      building_density_pct: 90,
    },
    assets,
    aiSynthesis: (() => {
      const sanitized = sanitizePublicAiSynthesis(aiSynthesis);
      const vf = spec.visual_fidelity || sanitized?.visual_fidelity || null;
      if (!sanitized && !vf) return null;
      return {
        ...(sanitized || {}),
        visualFidelity: vf,
      };
    })(),
    cadModel,
    floorplan,
    budget: {
      ...budget,
      pricebook: (() => {
        const pb = readJsonSafe(path.join(project.dirPath, 'pricebook.json')) || {};
        const rawStatus = String(pb.status || estimate?.pricebook_status || 'DEMO');
        return {
          sourceId: String(pb.source_id || estimate?.pricebook_source_id || 'VN_BASE_NORMS_DEMO_2026'),
          status: rawStatus,
          presetId: String(pb.preset_id || (rawStatus.toUpperCase() === 'DEMO' ? 'vn_base_demo' : 'custom')),
          effectiveFrom: pb.effective_from || null,
          effectiveTo: pb.effective_to || null,
          vatIncluded: Boolean(pb.vat_included ?? estimate?.vat_included ?? false),
          isDemo: rawStatus.toUpperCase() === 'DEMO',
          customRatesApplied: Number(pb.custom_rates_applied || 0),
          templateCsvUrl: `/api/cadfabric/v2/projects/${encodeURIComponent(projectId)}/boq/pricebook-template.csv?rev=${encodeURIComponent(rev)}`,
          presets: [
            { id: 'vn_base_demo', label: 'Đơn giá tham khảo chuẩn (Mặc định DEMO)' },
            { id: 'vn_hcm_2026', label: 'TP.HCM & Đông Nam Bộ (+8%)' },
            { id: 'vn_hn_2026', label: 'Hà Nội & Miền Bắc (+2%)' },
            { id: 'vn_central_2026', label: 'Đà Nẵng & Miền Trung (-4%)' },
            { id: 'contractor_custom', label: 'Bảng báo giá Nhà thầu chính thức (CSV/JSON)' },
          ],
        };
      })(),
    },
    structureCheck: structureCheck || null,
    pipelineQaLoop: pipelineQaLoop || null,
    mepClashReport: clashReport || null,
    mepClashes: Array.isArray(clashReport?.clashes) ? clashReport.clashes : [],
    sync2d3d: (() => {
      const gateX3 = Array.isArray(checkReport?.results)
        ? checkReport.results.find((r: any) => r?.gate === 'X3_2d_3d_parameter_sync')
        : null;
      const parity2d3d =
        assets.gauntlet?.parity2d3d ??
        readJsonSafe(path.join(revDir, 'sovereign_studio', 'sovereign_metrics.json'))?.parity_2d_3d ??
        null;
      const parityOk = parity2d3d && typeof parity2d3d === 'object' ? parity2d3d.ok !== false : true;
      const overallOk = (gateX3 ? Boolean(gateX3.ok) : true) && parityOk;
      return {
        ok: overallOk,
        summary:
          !parityOk && parity2d3d?.summary
            ? String(parity2d3d.summary)
            : gateX3?.summary || 'Thông số 2D, 3D và OpenBIM đồng bộ',
        parity2d3d: parity2d3d || null,
        params: spec.blueprint_3d?.syncParams || null,
        site: { widthM: cadModel.site.widthM, depthM: cadModel.site.depthM },
        storeysCount: cadModel.storeys.filter((s: any) => !s.isRoof).length,
      };
    })(),
  };

  if (bundleCache.size >= MAX_BUNDLE_CACHE_ENTRIES) {
    const oldestKey = bundleCache.keys().next().value;
    if (oldestKey !== undefined) bundleCache.delete(oldestKey);
  }
  bundleCache.set(cacheKey, { sig: cacheSig, bundle: resultBundle, ts: Date.now() });
  return resultBundle;
}

export function buildCadFabricDeltaPatch(projectId: string, requestedRev?: string) {
  const full = buildCadFabricPresentationBundle(projectId, requestedRev);
  if (!full) return null;
  return {
    isDeltaPatch: true,
    projectId: full.project?.id || projectId,
    rev: full.project?.rev || requestedRev || 'rev1',
    project: full.project,
    requirements: full.requirements,
    areas: full.areas,
    cadModel: full.cadModel,
    floorplan: full.floorplan,
    budget: full.budget,
    structureCheck: full.structureCheck,
    mepClashReport: full.mepClashReport,
    mepClashes: full.mepClashes,
    sync2d3d: full.sync2d3d,
    assetsPatch: {
      glbUrl: full.assets?.glbUrl || null,
      ifcUrl: full.assets?.ifcUrl || null,
      heroExterior: full.assets?.heroExterior || null,
    },
  };
}

const THUMB_CACHE_DIR = path.resolve(process.cwd(), '.cache', 'cf-thumbs');
const thumbInflight = new Map<string, Promise<{ filePath: string; contentType: string } | null>>();

export async function getOrCreateWebpThumb(
  projectId: string,
  relPath: string,
  requestedWidth = 480
): Promise<{ filePath: string; contentType: string } | null> {
  const srcPath = resolveProjectAssetPath(projectId, relPath);
  if (!srcPath) return null;

  const ext = path.extname(srcPath).toLowerCase();
  if (ext === '.svg') {
    return { filePath: srcPath, contentType: 'image/svg+xml' };
  }
  if (!['.png', '.jpg', '.jpeg', '.webp'].includes(ext)) {
    return { filePath: srcPath, contentType: getMimeTypeForPath(srcPath) };
  }

  const widthPx = Math.max(160, Math.min(1280, Math.round(Number(requestedWidth) || 480)));
  let mtimeMs = 0;
  try {
    mtimeMs = Math.round(fs.statSync(srcPath).mtimeMs);
  } catch {
    return null;
  }

  const key = crypto
    .createHash('sha1')
    .update(`${srcPath}:${mtimeMs}:${widthPx}`)
    .digest('hex');
  const outPath = path.join(THUMB_CACHE_DIR, `${key}_${widthPx}.webp`);
  if (fs.existsSync(outPath)) {
    return { filePath: outPath, contentType: 'image/webp' };
  }

  if (!thumbInflight.has(outPath)) {
    const p = (async () => {
      try {
        fs.mkdirSync(THUMB_CACHE_DIR, { recursive: true });
        await execFileAsync(
          'python3',
          [
            '-c',
            'import sys; from PIL import Image; im = Image.open(sys.argv[1]); w = int(sys.argv[3]); im.thumbnail((w, w), Image.LANCZOS); im.save(sys.argv[2], "WEBP", quality=82, method=4)',
            srcPath,
            outPath,
            String(widthPx),
          ],
          { timeout: 15000 }
        );
        if (fs.existsSync(outPath)) {
          return { filePath: outPath, contentType: 'image/webp' };
        }
      } catch {
        // Fallback to original image if Pillow is unavailable
      }
      return { filePath: srcPath, contentType: getMimeTypeForPath(srcPath) };
    })().finally(() => {
      thumbInflight.delete(outPath);
    });
    thumbInflight.set(outPath, p);
  }

  return thumbInflight.get(outPath)!;
}
