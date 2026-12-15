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
        `revisions/${latestRev}/ai_architect/01_facade_standalone.png`,
        `revisions/${latestRev}/archviz/renders/final/01_facade_shift_lens.png`,
        `revisions/${latestRev}/archviz/renders/photoreal_hero/01_facade_shift_lens.png`,
        `revisions/${latestRev}/renders/01_facade_shift_lens.png`,
        `revisions/${latestRev}/renders/02_axonometric_3d.png`,
      ]);
      const glbRel = findFirstExisting(dirPath, [
        `revisions/${latestRev}/ai_architect/building_standalone.glb`,
        `revisions/${latestRev}/build/building_visual_full.glb`,
        `revisions/${latestRev}/build/building.glb`,
      ]);
      const hasArchviz = Boolean(
        findFirstExisting(dirPath, [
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

function mapFixtureSkuToCategory(sku: string): { variant: string; label: string; w: number; h: number } {
  const s = String(sku || '').toUpperCase();
  if (s.includes('VIP-ROUND')) return { variant: 'dining', label: 'Bàn tròn VIP 10 ghế', w: 1.8, h: 1.8 };
  if (s.includes('DINING-TABLE')) return { variant: 'dining', label: 'Bộ bàn ăn 4 ghế', w: 1.4, h: 0.9 };
  if (s.includes('TEA-LOWTABLE')) return { variant: 'sofa', label: 'Bàn trà thư giãn', w: 1.5, h: 0.9 };
  if (s.includes('STEAMER-COUNTER')) return { variant: 'kitchen', label: 'Quầy tráng bánh cuốn nóng', w: 2.2, h: 0.85 };
  if (s.includes('PANTRY') || s.includes('KIT-')) return { variant: 'kitchen', label: 'Khu bếp chế biến Inox', w: 2.0, h: 0.75 };
  if (s.includes('BASIN') || s.includes('TOILET') || s.includes('SAN-')) {
    return { variant: 'sanitary', label: s.includes('BASIN') ? 'Lavabo rửa tay' : 'Thiết bị vệ sinh', w: 0.7, h: 0.65 };
  }
  return { variant: 'cabinet', label: 'Nội thất chuyên dụng', w: 1.2, h: 0.6 };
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

    const furniture = (spec.fixtures || [])
      .filter((fx: any) => fx.storey_id === storeyId && Array.isArray(fx.pos_mm))
      .map((fx: any) => {
        const meta = mapFixtureSkuToCategory(fx.sku);
        const cx = fx.pos_mm[0] / 1000;
        const cy = siteL - fx.pos_mm[1] / 1000;
        return {
          id: fx.id,
          variant: meta.variant,
          label: meta.label,
          x: clamp(round2(cx - meta.w / 2), 0.1, Math.max(0.2, siteW - meta.w - 0.1)),
          y: clamp(round2(cy - meta.h / 2), 0.1, Math.max(0.2, siteL - meta.h - 0.1)),
          w: meta.w,
          h: meta.h,
          rotation: Number(fx.rot_deg) || 0,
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

  const mepRuns = (spec.mep_runs || []).map((r: any) => ({
    id: r.id,
    storeyId: r.storey_id,
    system: r.system,
    diameterM: Math.max(0.025, round2((r.diameter_mm || 40) / 1000)),
    startM: (r.start_mm || [0, 0, 0]).map((v: number) => round2(v / 1000)),
    endM: (r.end_mm || [0, 0, 1000]).map((v: number) => round2(v / 1000)),
  }));

  const elecPanels = (spec.elec_panels || []).map((ep: any) => ({
    id: ep.id,
    storeyId: ep.storey_id,
    name: ep.name,
    breaker: ep.breaker || '',
    feederCable: ep.feeder_cable || '',
    posM: (ep.pos_mm || [1150, 8300, 1500]).map((v: number) => round2(v / 1000)),
  }));

  const rawElecRuns = spec.elec_runs || [];
  const elecRuns = rawElecRuns.map((r: any) => ({
    id: r.id,
    storeyId: r.storey_id,
    circuitType: r.circuit_type,
    diameterM: Math.max(0.016, round2((r.diameter_mm || 20) / 1000)),
    startM: (r.start_mm || [0, 0, 0]).map((v: number) => round2(v / 1000)),
    endM: (r.end_mm || [0, 0, 1000]).map((v: number) => round2(v / 1000)),
  }));

  const elecDevices = (spec.elec_devices || []).map((d: any) => ({
    id: d.id,
    storeyId: d.storey_id,
    spaceId: d.space_id,
    kind: d.kind,
    label: d.label || d.kind,
    posM: (d.pos_mm || [0, 0, 0]).map((v: number) => round2(v / 1000)),
    powerW: Number(d.power_w) || 0,
  }));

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
    elecPanels,
    elecRuns,
    elecDevices,
    subsystemRuns,
    fixtures,
    interiorElements,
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

  const hasStandalone = Boolean(
    findFirstExisting(projectDir, [
      `${revPrefix}/ai_architect/00_hero_photoreal.png`,
      `${revPrefix}/ai_architect/01_facade_standalone.png`,
    ])
  );

  const exteriorCandidates: Array<{ id: string; label: string; paths: string[] }> = hasStandalone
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

  const interiorCandidates = [
    {
      id: 'cf-int-f1',
      shotPrefix: '05_',
      roomId: 'SP-F1-FRONT',
      label: isUiResidential ? 'Phòng khách & Bếp Tầng 1' : 'Sảnh phục vụ Tầng 1',
      area: '24,0 m²',
      storeyId: 'F1',
      paths: [
        `${revPrefix}/ai_architect/05_interior_rerender.png`,
        `${revPrefix}/archviz/renders/final/05_interior_restaurant_hall.png`,
        `${revPrefix}/renders/05_interior_restaurant_hall.png`,
      ],
    },
    {
      id: 'cf-int-f2',
      shotPrefix: '06_',
      roomId: 'SP-F2-FRONT',
      label: isUiResidential ? 'Phòng ngủ Master Tầng 2' : 'Không gian ẩm thực Tầng 2',
      area: '22,5 m²',
      storeyId: 'F2',
      paths: [
        `${revPrefix}/ai_architect/06_interior_rerender.png`,
        `${revPrefix}/archviz/renders/final/06_interior_f2_dining_lounge.png`,
        `${revPrefix}/renders/06_interior_f2_dining_lounge.png`,
      ],
    },
    {
      id: 'cf-int-vip',
      shotPrefix: '08_',
      roomId: 'SP-F3-FRONT',
      label: 'Phòng VIP Tầng 3',
      area: '15,6 m²',
      storeyId: 'F3',
      paths: [
        `${revPrefix}/renders/08_interior_vip_banquet_suite.png`,
        `${revPrefix}/ai_architect/08_interior_rerender.png`,
      ],
    },
    {
      id: 'cf-int-atrium',
      shotPrefix: '09_',
      roomId: 'SP-F1-HALL',
      label: 'Sảnh thang & giếng trời',
      area: '18,0 m²',
      storeyId: 'F1',
      paths: [
        `${revPrefix}/renders/09_interior_staircase_atrium.png`,
        `${revPrefix}/ai_architect/09_interior_rerender.png`,
      ],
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
  const mepElecDxfRel = findFirstExisting(projectDir, [
    `${revPrefix}/documents/ho_so_xin_phep/07_dien_nuoc/E01_Dien_Chieu_Sang_Dong_Luc_Tu_Dien.dxf`,
    `${revPrefix}/drawings/E01_Dien_Chieu_Sang_Dong_Luc_Tu_Dien.dxf`,
  ]);
  const boqXlsxRel = findFirstExisting(projectDir, [`${revPrefix}/cost/boq.xlsx`]);
  const cobieXlsxRel = findFirstExisting(projectDir, [`${revPrefix}/cost/COBie_Handover.xlsx`]);
  const submittalPdfRel = findFirstExisting(projectDir, [`${revPrefix}/cost/Thuyet_Minh_Ky_Thuat_va_Submittal.pdf`]);
  const bcfZipRel = findFirstExisting(projectDir, [`${revPrefix}/build/QA_Issues.bcfzip`]);
  const estPdfRel = findFirstExisting(projectDir, [`${revPrefix}/cost/estimate.pdf`]);
  const qtoCsvRel = findFirstExisting(projectDir, [`${revPrefix}/cost/qto.csv`]);
  const fullZipRel = findFirstExisting(projectDir, [
    `Ho_So_Ban_Giao_${rev}_Full.zip`,
    `Ho_So_Ban_Giao_${rev}_AIArchitect.zip`,
    `Ho_So_Phuong_An_${projectId}_${rev}.zip`,
  ]);

  const firstSheetUrl = drawings[0]?.url || exteriorViews[0]?.url || null;
  const projDisplayName = String(spec.name || projectId);
  const qtoGroupCount = Math.max(
    12,
    (spec.walls || []).length + (spec.columns || []).length + (spec.slabs || []).length
  );
  const archPdfPreviewUrl = archPdfRel ? buildAssetUrl(projectId, archPdfRel, false, projectDir) : null;
  const estPdfPreviewUrl = estPdfRel ? buildAssetUrl(projectId, estPdfRel, false, projectDir) : archPdfPreviewUrl;
  const footingCount = (spec.footings || []).length;
  const colCount = (spec.columns || []).length;
  const beamCount = (spec.beams || []).length;

  const deliverables = [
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
      previewUrl: exteriorViews.find((v) => v.id === 'axonometric')?.url || firstSheetUrl,
      previewType: 'image',
    },
    {
      id: 'doc-interior',
      docCategory: 'render',
      title: 'Phối cảnh ArchViz & Nội thất',
      formats: ['PNG', 'BLENDER'],
      pages: `${Math.max(1, exteriorViews.length + interiorViews.length)} góc phối cảnh`,
      size: exteriorViews[0] ? formatBytesLabel(path.join(projectDir, exteriorViews[0].relPath)) : '—',
      summary: isUiResidential
        ? `Phối cảnh kiến trúc mặt tiền, không gian nội thất các phòng và ánh sáng tự nhiên của ${projDisplayName}.`
        : 'Ảnh render Cycles ArchViz mặt tiền, góc phố, blue-hour và nội thất các tầng nhà hàng.',
      downloadUrl: exteriorViews[0] ? buildAssetUrl(projectId, exteriorViews[0].relPath, true) : null,
      previewUrl: interiorViews[0]?.url || exteriorViews[0]?.url || null,
      previewType: 'image',
    },
    {
      id: 'doc-structure',
      docCategory: 'structure',
      title: 'Hồ sơ kết cấu (Móng · Cột · Dầm)',
      formats: [structDxfRel ? 'DXF' : 'JSON'],
      pages: `${footingCount} móng · ${colCount} cột · ${beamCount} dầm`,
      size: structDxfRel ? formatBytesLabel(path.join(projectDir, structDxfRel)) : '—',
      summary: `Bản vẽ kết cấu móng, định vị ${colCount} cột và ${beamCount} dầm khung BTCT theo TCVN 5574:2018.`,
      downloadUrl: structDxfRel ? buildAssetUrl(projectId, structDxfRel, true) : null,
      previewUrl: drawings.find((d) => d.kind === 'svg')?.url || firstSheetUrl,
      previewType: 'image',
    },
    {
      id: 'doc-mep',
      docCategory: 'mep',
      title: isUiResidential ? 'Hồ sơ MEP (Điện · Nước · ĐHKK)' : 'Hồ sơ MEP (Điện · Nước · Hút khói)',
      formats: [mepElecDxfRel ? 'DXF' : 'JSON'],
      pages: `${(spec.mep_runs || []).length} tuyến ống nước · ${(spec.elec_runs || []).length} tuyến điện`,
      size: mepElecDxfRel ? formatBytesLabel(path.join(projectDir, mepElecDxfRel)) : '—',
      summary: isUiResidential
        ? 'Sơ đồ cấp thoát nước trục đứng, cấp điện chiếu sáng – ổ cắm, điều hòa không khí & tiếp địa an toàn.'
        : 'Sơ đồ cấp thoát nước, bẫy mỡ bếp F&B, trục hút khói bếp, tủ điện MSB & mạch báo cháy.',
      downloadUrl: mepElecDxfRel ? buildAssetUrl(projectId, mepElecDxfRel, true) : null,
      previewUrl: exteriorViews.find((v) => v.id === 'section-dollhouse')?.url || drawings.find((d) => d.kind === 'svg')?.url || firstSheetUrl,
      previewType: 'image',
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
      previewUrl: null,
      previewType: 'boq',
    },
    {
      id: 'doc-estimate',
      docCategory: 'boq',
      title: 'Bảng dự toán thi công (PDF)',
      formats: [estPdfRel ? 'PDF' : 'JSON'],
      pages: 'Báo cáo tổng hợp',
      size: estPdfRel ? formatBytesLabel(path.join(projectDir, estPdfRel)) : '—',
      summary: 'Dự toán tách rõ Mode 1 (khái toán m²) và Mode 2 (BOQ chi tiết), kèm kiểm tra sai lệch phạm vi.',
      downloadUrl: estPdfRel ? buildAssetUrl(projectId, estPdfRel, true) : null,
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
      formats: [fullZipRel ? 'ZIP' : 'IFC', 'DXF', 'PDF'],
      pages: `Revision ${rev.toUpperCase()}`,
      size: fullZipRel ? formatBytesLabel(path.join(projectDir, fullZipRel)) : '—',
      summary: 'Gói bàn giao đầy đủ bản vẽ CAD/BIM, báo cáo kiểm định, dự toán Excel/PDF và hồ sơ kỹ thuật.',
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

  return {
    heroExterior: exteriorViews[0]?.url || null,
    exteriorViews,
    interiorViews,
    glbUrl,
    ifcUrl: ifcRel ? buildAssetUrl(projectId, ifcRel) : null,
    boqXlsxUrl: boqXlsxRel ? buildAssetUrl(projectId, boqXlsxRel, true) : null,
    cobieXlsxUrl: cobieXlsxRel ? buildAssetUrl(projectId, cobieXlsxRel, true) : null,
    submittalPdfUrl: submittalPdfRel ? buildAssetUrl(projectId, submittalPdfRel, true) : null,
    bcfZipUrl: bcfZipRel ? buildAssetUrl(projectId, bcfZipRel, true) : null,
    archPdfUrl: archPdfRel ? buildAssetUrl(projectId, archPdfRel, true) : null,
    archDxfUrl: archDxfRel ? buildAssetUrl(projectId, archDxfRel, true) : null,
    structDxfUrl: structDxfRel ? buildAssetUrl(projectId, structDxfRel, true) : null,
    mepDxfUrl: mepElecDxfRel ? buildAssetUrl(projectId, mepElecDxfRel, true) : null,
    estPdfUrl: estPdfRel ? buildAssetUrl(projectId, estPdfRel, true) : null,
    drawings,
    deliverables,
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

export function buildCadFabricPresentationBundle(projectId: string, requestedRev?: string) {
  const projects = discoverCadFabricProjects();
  const project = projects.find((p) => p.id === projectId);
  if (!project) return null;

  const rev =
    requestedRev && project.revisions.includes(requestedRev) ? requestedRev : project.latestRev;
  const revDir = path.join(project.dirPath, 'revisions', rev);
  const spec = readJsonSafe(path.join(revDir, 'design_spec.json'));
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

  const completedStages: number[] = [1];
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

  const staleStages: number[] = Array.isArray(spec?.ui_meta?.stale_stages)
    ? Array.from(
        new Set(
          spec.ui_meta.stale_stages
            .map((n: any) => Number(n))
            .filter((n: number) => Number.isFinite(n) && n >= 2 && n <= 10)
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

  return {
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
      scorecard: scorecard || null,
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
    budget,
    structureCheck: structureCheck || null,
    mepClashReport: clashReport || null,
    mepClashes: Array.isArray(clashReport?.clashes) ? clashReport.clashes : [],
    sync2d3d: (() => {
      const gateX3 = Array.isArray(checkReport?.results)
        ? checkReport.results.find((r: any) => r?.gate === 'X3_2d_3d_parameter_sync')
        : null;
      return {
        ok: gateX3 ? Boolean(gateX3.ok) : true,
        summary: gateX3?.summary || 'Thông số 2D, 3D và OpenBIM đồng bộ',
        params: spec.blueprint_3d?.syncParams || null,
        site: { widthM: cadModel.site.widthM, depthM: cadModel.site.depthM },
        storeysCount: cadModel.storeys.filter((s: any) => !s.isRoof).length,
      };
    })(),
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
