import crypto from 'crypto';
import fs from 'fs';
import path from 'path';
import { SqliteStore } from './sqliteStore.ts';

export interface StoredProjectMeta {
  projectCode: string;
  ownerEmail: string;
  projectTitle: string;
  houseTypeId: string;
  houseTypeLabel: string;
  previewImageUrl: string;
  landWidth: number;
  landLength: number;
  floors: number;
  bedrooms: number;
  style: string;
  purpose: string;
  targetBudgetM: number;
  estimatedBudgetLabel: string;
  currentStage: number;
  completedStages: number[];
  cadfabricProjectId: string;
  activeRev: string;
  versionsCount: number;
  createdAt: string;
  updatedAt: string;
}

interface WorkspaceDbFile {
  schemaVersion: number;
  projects: Record<string, StoredProjectMeta>;
}

const HOUSE_TYPE_LABELS: Record<string, string> = {
  'nha-pho': 'Nhà phố',
  'nha-pho-lien-ke': 'Nhà phố liền kề',
  shophouse: 'Nhà phố kinh doanh (Shophouse)',
  'biet-thu': 'Biệt thự',
  'nha-cap-4': 'Nhà cấp 4',
  'nha-vuon': 'Nhà vườn',
  'nha-tien-che': 'Nhà tiền chế',
  'nha-container': 'Nhà container',
  'nha-tro': 'Nhà trọ',
  'can-ho-dich-vu': 'Căn hộ dịch vụ',
};

function writeJsonAtomic(filePath: string, data: unknown): void {
  const dir = path.dirname(filePath);
  if (!fs.existsSync(dir)) {
    fs.mkdirSync(dir, { recursive: true });
  }
  const tmpPath = `${filePath}.${process.pid}.${Date.now()}.${crypto.randomBytes(2).toString('hex')}.tmp`;
  fs.writeFileSync(tmpPath, JSON.stringify(data, null, 2), 'utf8');
  fs.renameSync(tmpPath, filePath);
}

function readJsonSafe<T>(filePath: string): T | null {
  try {
    if (!fs.existsSync(filePath)) return null;
    return JSON.parse(fs.readFileSync(filePath, 'utf8')) as T;
  } catch {
    return null;
  }
}

export function normalizeOwnerEmail(ownerEmail: string | null | undefined): string {
  const clean = String(ownerEmail || '').trim().toLowerCase();
  return clean || 'guest';
}

export function sanitizeProjectCode(raw: unknown): string | null {
  const clean = String(raw || '').trim().toUpperCase();
  if (/^ARC-[A-Z0-9]{4,12}$/.test(clean)) {
    return clean;
  }
  return null;
}

export const TRASH_RETENTION_MS = 7 * 24 * 60 * 60 * 1000;

export interface TrashedProjectInfo {
  trashId: string;
  projectCode: string;
  projectTitle: string;
  houseTypeId: string;
  previewImageUrl: string;
  deletedAt: string;
  expiresAt: string;
}

interface TrashManifest {
  version: 1;
  trashId: string;
  projectCode: string;
  ownerEmail: string;
  deletedAt: string;
  expiresAt: string;
  meta: StoredProjectMeta;
  snapshot: Record<string, any> | null;
  cadfabricProjectId: string;
  cadfabricMoved: boolean;
}

/** Move a file/dir; falls back to copy+remove when source and target are on different disks. */
function movePath(src: string, dst: string): void {
  fs.mkdirSync(path.dirname(dst), { recursive: true });
  try {
    fs.renameSync(src, dst);
  } catch (err: any) {
    if (err?.code !== 'EXDEV') throw err;
    fs.cpSync(src, dst, { recursive: true });
    fs.rmSync(src, { recursive: true, force: true });
  }
}

export class StaleSnapshotConflictError extends Error {
  readonly code = 'STALE_SNAPSHOT_CONFLICT';
  readonly serverProject: StoredProjectMeta;
  readonly serverSnapshot: Record<string, any> | null;

  constructor(serverProject: StoredProjectMeta, serverSnapshot: Record<string, any> | null) {
    super('STALE_SNAPSHOT_CONFLICT: Dự án đã có bản cập nhật mới hơn trên máy chủ.');
    this.name = 'StaleSnapshotConflictError';
    this.serverProject = serverProject;
    this.serverSnapshot = serverSnapshot;
  }
}

function messageMergeKey(m: any): string {
  if (!m || typeof m !== 'object') return '';
  const id = String(m.id || '').trim();
  if (id) return `id:${id}`;
  return `txt:${String(m.role || '')}|${String(m.text || '')}|${String(m.timeLabel || m.createdAt || '')}`;
}

function versionMergeKey(v: any): string {
  if (!v || typeof v !== 'object') return '';
  const id = String(v.id || '').trim();
  return id ? `id:${id}` : `lbl:${String(v.label || '')}|${String(v.stage || '')}|${String(v.time || '')}`;
}

/** Merge monotonic stages, messages, and versions when an older/partial snapshot saves without allowShrink. */
export function mergeNonDestructiveSnapshot(
  prevSnap: Record<string, any> | null,
  incomingSnap: Record<string, any>,
  existingMeta?: StoredProjectMeta
): Record<string, any> {
  const merged = { ...incomingSnap };

  const stageSet = new Set<number>();
  for (const src of [existingMeta?.completedStages, prevSnap?.completedStages, incomingSnap.completedStages]) {
    if (!Array.isArray(src)) continue;
    for (const n of src) {
      const num = Number(n);
      if (num >= 1 && num <= 10) stageSet.add(num);
    }
  }
  if (stageSet.size > 0 || Array.isArray(incomingSnap.completedStages)) {
    merged.completedStages = Array.from(stageSet).sort((a, b) => a - b);
  }
  if (existingMeta && Number(existingMeta.currentStage) > Number(merged.currentStage || 1)) {
    merged.currentStage = existingMeta.currentStage;
  }

  const prevMsgs = Array.isArray(prevSnap?.messages) ? prevSnap.messages : [];
  const incMsgs = Array.isArray(incomingSnap.messages) ? incomingSnap.messages : [];
  if (prevMsgs.length > incMsgs.length) {
    const seen = new Set<string>(prevMsgs.map(messageMergeKey).filter(Boolean));
    const outMsgs = [...prevMsgs];
    for (const m of incMsgs) {
      const key = messageMergeKey(m);
      if (key && seen.has(key)) continue;
      if (key) seen.add(key);
      outMsgs.push(m);
    }
    merged.messages = outMsgs.slice(-60);
  }

  const prevVers = Array.isArray(prevSnap?.versions) ? prevSnap.versions : [];
  const incVers = Array.isArray(incomingSnap.versions) ? incomingSnap.versions : [];
  if (prevVers.length > incVers.length) {
    const seenV = new Set<string>(prevVers.map(versionMergeKey).filter(Boolean));
    const outVers = [...prevVers];
    for (const v of incVers) {
      const key = versionMergeKey(v);
      if (key && seenV.has(key)) continue;
      if (key) seenV.add(key);
      outVers.push(v);
    }
    merged.versions = outVers.slice(0, 10);
  }

  return merged;
}

export class ProjectRepository {
  private readonly dbFile: string;
  private readonly workspacesDir: string;
  private readonly trashDir: string;
  private readonly sqliteStore: SqliteStore;
  private db: WorkspaceDbFile;
  private lastDataVersion: number;
  private readonly recentlyDeleted = new Map<string, number>();

  constructor(dataDir: string, sqliteStore?: SqliteStore) {
    this.dbFile = path.join(dataDir, 'workspace-db.json');
    this.workspacesDir = path.join(dataDir, 'workspaces');
    this.trashDir = path.join(dataDir, '.trash');
    this.sqliteStore = sqliteStore || new SqliteStore(dataDir);
    this.db = this.loadDb();
    this.lastDataVersion = this.sqliteStore.getDataVersion();
  }

  private syncFromSqlite(): void {
    const curVer = this.sqliteStore.getDataVersion();
    if (curVer === this.lastDataVersion) return;
    this.lastDataVersion = curVer;
    this.db = { schemaVersion: 2, projects: this.sqliteStore.listAllProjectMetas<StoredProjectMeta>() };
  }

  private loadDb(): WorkspaceDbFile {
    const sqlProjects = this.sqliteStore.listAllProjectMetas<StoredProjectMeta>();
    if (Object.keys(sqlProjects).length > 0) {
      return { schemaVersion: 2, projects: sqlProjects };
    }
    const parsed = readJsonSafe<WorkspaceDbFile>(this.dbFile);
    if (parsed && parsed.projects && typeof parsed.projects === 'object') {
      return {
        schemaVersion: Number(parsed.schemaVersion) || 1,
        projects: parsed.projects,
      };
    }
    return { schemaVersion: 2, projects: {} };
  }

  private persistDb(): void {
    writeJsonAtomic(this.dbFile, this.db);
  }

  private snapshotPath(projectCode: string): string {
    return path.join(this.workspacesDir, `${projectCode}.json`);
  }

  private canAccess(meta: StoredProjectMeta, ownerEmail: string | null): boolean {
    const norm = normalizeOwnerEmail(ownerEmail);
    if (!norm || norm === 'guest') return false;
    return meta.ownerEmail === norm;
  }

  claimGuestProjects(
    guestOwnerKey: string,
    userEmail: string,
    options: { skipEmptyDrafts?: boolean } = {}
  ): number {
    this.syncFromSqlite();
    const guestNorm = normalizeOwnerEmail(guestOwnerKey);
    const userNorm = normalizeOwnerEmail(userEmail);
    if (!guestNorm.startsWith('guest:') || !userNorm || userNorm === 'guest') return 0;
    const skipEmptyDrafts = Boolean(options?.skipEmptyDrafts);
    let moved = 0;
    for (const [code, meta] of Object.entries(this.db.projects)) {
      if (meta.ownerEmail !== guestNorm) continue;
      if (skipEmptyDrafts) {
        const stg = Number(meta.currentStage || 1);
        const done = Array.isArray(meta.completedStages) ? meta.completedStages : [];
        if (stg <= 1 && done.every((n) => Number(n) <= 1)) continue;
      }
      const updatedMeta: StoredProjectMeta = {
        ...meta,
        ownerEmail: userNorm,
        updatedAt: new Date().toISOString(),
      };
      const snap =
        this.sqliteStore.getProjectRecord<StoredProjectMeta>(code)?.snapshot ||
        readJsonSafe<Record<string, any>>(this.snapshotPath(code)) ||
        { projectCode: code };
      this.sqliteStore.upsertProjectRecord(updatedMeta, snap);
      writeJsonAtomic(this.snapshotPath(code), snap);
      this.db.projects[code] = updatedMeta;
      moved += 1;
    }
    if (moved > 0) {
      this.persistDb();
    }
    return moved;
  }

  canAccessCadFabricProject(cadfabricProjectId: string, ownerEmail: string | null): boolean {
    this.syncFromSqlite();
    const cleanId = String(cadfabricProjectId || '').trim();
    if (!cleanId) return false;
    const norm = normalizeOwnerEmail(ownerEmail);
    if (!norm || norm === 'guest') return false;
    if (norm === 'presenter@cadfabric.local') return true;
    const matching = Object.values(this.db.projects).filter(
      (m) => m.cadfabricProjectId === cleanId
    );
    if (matching.length === 0) return false;
    return matching.some((m) => this.canAccess(m, norm));
  }

  generateUniqueProjectCode(): string {
    for (let i = 0; i < 40; i++) {
      const num = 100000 + crypto.randomInt(0, 899999);
      const candidate = `ARC-${num}`;
      if (!this.db.projects[candidate]) return candidate;
    }
    return `ARC-${Date.now().toString().slice(-6)}`;
  }

  private deriveMetaFromSnapshot(
    code: string,
    owner: string,
    snapshot: Record<string, any>,
    extraMeta: Partial<StoredProjectMeta> = {},
    existing?: StoredProjectMeta
  ): StoredProjectMeta {
    const now = new Date().toISOString();
    const req = (snapshot.requirements && typeof snapshot.requirements === 'object' ? snapshot.requirements : {}) as Record<string, any>;
    const ext = (snapshot.exterior && typeof snapshot.exterior === 'object' ? snapshot.exterior : {}) as Record<string, any>;
    const tpl = (snapshot.selectedDesignTemplate && typeof snapshot.selectedDesignTemplate === 'object'
      ? snapshot.selectedDesignTemplate
      : {}) as Record<string, any>;
    const cfRef = (snapshot.cadfabricRef && typeof snapshot.cadfabricRef === 'object'
      ? snapshot.cadfabricRef
      : snapshot.cadfabric && typeof snapshot.cadfabric === 'object'
      ? snapshot.cadfabric
      : {}) as Record<string, any>;

    const houseTypeId = String(
      extraMeta.houseTypeId || req.houseTypeId || snapshot.selectedTemplateId || existing?.houseTypeId || 'nha-pho'
    );
    const houseTypeLabel = String(
      extraMeta.houseTypeLabel ||
        HOUSE_TYPE_LABELS[houseTypeId] ||
        existing?.houseTypeLabel ||
        'Nhà phố'
    );
    const landWidth = Math.max(2, Number(extraMeta.landWidth ?? req.landWidth ?? existing?.landWidth ?? 5));
    const landLength = Math.max(4, Number(extraMeta.landLength ?? req.landLength ?? existing?.landLength ?? 18));
    const floors = Math.max(1, Number(extraMeta.floors ?? req.floors ?? existing?.floors ?? 3));
    const bedrooms = Math.max(1, Number(extraMeta.bedrooms ?? req.bedrooms ?? existing?.bedrooms ?? 3));
    const rawCompleted = Array.isArray(snapshot.completedStages)
      ? snapshot.completedStages
      : Array.isArray(extraMeta.completedStages)
        ? extraMeta.completedStages
        : existing?.completedStages || [1];
    const completedStages = rawCompleted
      .map((n: unknown) => Number(n))
      .filter((n: number) => n >= 1 && n <= 10);

    const incomingCfId = String(
      extraMeta.cadfabricProjectId ||
        cfRef.projectId ||
        ''
    ).trim();
    const resolvedCfId = String(
      incomingCfId ||
        existing?.cadfabricProjectId ||
        `aa-${code.toLowerCase()}`
    );

    const resolvedRev = String(extraMeta.activeRev || cfRef.rev || existing?.activeRev || 'rev1');
    const resolvedPreview = String(
      extraMeta.previewImageUrl ||
        ext.previewImageUrl ||
        tpl.imageUrl ||
        tpl.image ||
        existing?.previewImageUrl ||
        ''
    );

    const nextOwner =
      existing && existing.ownerEmail && existing.ownerEmail !== 'guest' && !existing.ownerEmail.startsWith('guest:')
        ? existing.ownerEmail
        : owner;

    return {
      projectCode: code,
      ownerEmail: nextOwner,
      projectTitle: String(
        extraMeta.projectTitle ||
          snapshot.projectTitle ||
          existing?.projectTitle ||
          `${houseTypeLabel} ${landWidth}×${landLength}m`
      ),
      houseTypeId,
      houseTypeLabel,
      previewImageUrl: resolvedPreview,
      landWidth,
      landLength,
      floors,
      bedrooms,
      style: String(extraMeta.style || req.style || existing?.style || 'Hiện đại'),
      purpose: String(extraMeta.purpose || req.purpose || existing?.purpose || 'Nhà ở gia đình'),
      targetBudgetM: Number(extraMeta.targetBudgetM ?? req.targetBudgetM ?? existing?.targetBudgetM ?? 1800),
      estimatedBudgetLabel: String(
        extraMeta.estimatedBudgetLabel || existing?.estimatedBudgetLabel || ''
      ),
      currentStage: Math.max(1, Math.min(10, Number(extraMeta.currentStage ?? snapshot.currentStage ?? existing?.currentStage ?? 1))),
      completedStages: Array.from(new Set(completedStages)).sort((a, b) => a - b),
      cadfabricProjectId: resolvedCfId,
      activeRev: resolvedRev,
      versionsCount: Array.isArray(snapshot.versions)
        ? snapshot.versions.length
        : Number(extraMeta.versionsCount ?? existing?.versionsCount ?? 1),
      createdAt: existing?.createdAt || now,
      updatedAt: now,
    };
  }

  listProjects(ownerEmail: string | null): StoredProjectMeta[] {
    this.syncFromSqlite();
    return Object.values(this.db.projects)
      .filter((meta) => this.canAccess(meta, ownerEmail))
      .sort((a, b) => String(b.updatedAt || '').localeCompare(String(a.updatedAt || '')));
  }

  getProject(
    rawCode: string,
    ownerEmail: string | null
  ): { meta: StoredProjectMeta; snapshot: Record<string, any> } | null {
    this.syncFromSqlite();
    const code = sanitizeProjectCode(rawCode);
    if (!code) return null;
    const sqlRec = this.sqliteStore.getProjectRecord<StoredProjectMeta>(code);
    if (sqlRec) {
      if (!this.canAccess(sqlRec.meta, ownerEmail)) return null;
      this.db.projects[code] = sqlRec.meta;
      return sqlRec;
    }
    const meta = this.db.projects[code];
    if (!meta || !this.canAccess(meta, ownerEmail)) return null;
    const snapshot = readJsonSafe<Record<string, any>>(this.snapshotPath(code));
    if (!snapshot) return null;
    return { meta, snapshot };
  }

  createProject(
    ownerEmail: string | null,
    init: Partial<StoredProjectMeta> & { snapshot?: Record<string, any> } = {}
  ): { meta: StoredProjectMeta; snapshot: Record<string, any> } {
    const norm = normalizeOwnerEmail(ownerEmail);
    const requested = sanitizeProjectCode(init.projectCode);
    const code = requested && !this.db.projects[requested] ? requested : this.generateUniqueProjectCode();
    const baseSnapshot: Record<string, any> =
      init.snapshot && typeof init.snapshot === 'object' ? { ...init.snapshot } : {};
    baseSnapshot.projectCode = code;
    if (init.projectTitle) baseSnapshot.projectTitle = init.projectTitle;

    const meta = this.deriveMetaFromSnapshot(code, norm, baseSnapshot, {
      ...init,
      cadfabricProjectId: init.cadfabricProjectId || `aa-${code.toLowerCase()}`,
      activeRev: init.activeRev || 'rev1',
    });

    this.sqliteStore.upsertProjectRecord(meta, baseSnapshot);
    writeJsonAtomic(this.snapshotPath(code), baseSnapshot);
    this.db.projects[code] = meta;
    this.persistDb();
    return { meta, snapshot: baseSnapshot };
  }

  private loadPrevSnapshot(code: string): Record<string, any> | null {
    return (
      this.sqliteStore.getProjectRecord<StoredProjectMeta>(code)?.snapshot ||
      readJsonSafe<Record<string, any>>(this.snapshotPath(code))
    );
  }

  private guardAndPrepareSnapshot(
    targetCode: string,
    targetMeta: StoredProjectMeta | undefined,
    incomingSnap: Record<string, any>,
    baseUpdatedAt?: string,
    allowShrink?: boolean
  ): Record<string, any> {
    if (!targetMeta) return incomingSnap;
    const prevSnap = this.loadPrevSnapshot(targetCode);
    if (!allowShrink && baseUpdatedAt) {
      const baseMs = Date.parse(baseUpdatedAt);
      const serverMs = Date.parse(targetMeta.updatedAt || '');
      if (Number.isFinite(baseMs) && Number.isFinite(serverMs) && serverMs > baseMs + 500) {
        throw new StaleSnapshotConflictError(targetMeta, prevSnap);
      }
    }
    if (!allowShrink && prevSnap) {
      return mergeNonDestructiveSnapshot(prevSnap, incomingSnap, targetMeta);
    }
    return incomingSnap;
  }

  upsertSnapshot(
    rawCode: string,
    ownerEmail: string | null,
    payload: {
      meta?: Partial<StoredProjectMeta>;
      snapshot: Record<string, any>;
      baseUpdatedAt?: string;
      allowShrink?: boolean;
    }
  ): StoredProjectMeta {
    this.syncFromSqlite();
    const norm = normalizeOwnerEmail(ownerEmail);
    const sanitized = sanitizeProjectCode(rawCode);
    const incomingCfId = String(
      payload.meta?.cadfabricProjectId ||
        payload.snapshot?.cadfabricRef?.projectId ||
        payload.snapshot?.cadfabric?.projectId ||
        ''
    ).trim();

    let code = sanitized;
    if (!code || !this.db.projects[code]) {
      if (incomingCfId && norm !== 'guest') {
        const match = Object.values(this.db.projects).find(
          (m) => m.ownerEmail === norm && m.cadfabricProjectId === incomingCfId
        );
        if (match) {
          code = match.projectCode;
        }
      }
      if (!code) {
        code = sanitized || this.generateUniqueProjectCode();
      }
    }

    const existing = this.db.projects[code];
    if (existing && !this.canAccess(existing, ownerEmail)) {
      throw new Error('Bạn không có quyền ghi đè dự án của tài khoản khác.');
    }
    if (!existing && this.isRecentlyDeleted(code, ownerEmail)) {
      throw new Error('PROJECT_RECENTLY_DELETED: Dự án vừa được chuyển vào Thùng rác.');
    }
    if (
      existing &&
      incomingCfId &&
      existing.cadfabricProjectId &&
      existing.cadfabricProjectId !== incomingCfId
    ) {
      const otherMatch = Object.values(this.db.projects).find(
        (m) => m.ownerEmail === norm && m.cadfabricProjectId === incomingCfId
      );
      if (otherMatch) {
        const snap = this.guardAndPrepareSnapshot(
          otherMatch.projectCode,
          otherMatch,
          { ...payload.snapshot, projectCode: otherMatch.projectCode },
          payload.baseUpdatedAt,
          payload.allowShrink
        );
        const meta = this.deriveMetaFromSnapshot(
          otherMatch.projectCode,
          norm,
          snap,
          payload.meta || {},
          otherMatch
        );
        this.sqliteStore.upsertProjectRecord(meta, snap);
        writeJsonAtomic(this.snapshotPath(otherMatch.projectCode), snap);
        this.db.projects[otherMatch.projectCode] = meta;
        this.persistDb();
        return meta;
      }
    }

    const snap = this.guardAndPrepareSnapshot(
      code,
      existing,
      { ...payload.snapshot, projectCode: code },
      payload.baseUpdatedAt,
      payload.allowShrink
    );
    const meta = this.deriveMetaFromSnapshot(code, norm, snap, payload.meta || {}, existing);
    this.sqliteStore.upsertProjectRecord(meta, snap);
    writeJsonAtomic(this.snapshotPath(code), snap);
    this.db.projects[code] = meta;
    this.persistDb();
    return meta;
  }

  updateActiveRev(rawCode: string, ownerEmail: string | null, rev: string): StoredProjectMeta | null {
    const code = sanitizeProjectCode(rawCode);
    if (!code) return null;
    const existing = this.db.projects[code];
    if (!existing || !this.canAccess(existing, ownerEmail)) return null;
    existing.activeRev = String(rev || 'rev1').trim() || 'rev1';
    existing.updatedAt = new Date().toISOString();
    const curSnap = this.sqliteStore.getProjectRecord<StoredProjectMeta>(code)?.snapshot ||
      readJsonSafe<Record<string, any>>(this.snapshotPath(code)) || { projectCode: code };
    this.sqliteStore.upsertProjectRecord(existing, curSnap);
    this.db.projects[code] = existing;
    this.persistDb();
    return existing;
  }

  duplicateProject(
    rawCode: string,
    ownerEmail: string | null,
    runtimeProjectsRoot: string
  ): { meta: StoredProjectMeta; snapshot: Record<string, any> } {
    const found = this.getProject(rawCode, ownerEmail);
    if (!found) {
      throw new Error('Không tìm thấy dự án để nhân bản.');
    }
    const norm = normalizeOwnerEmail(ownerEmail);
    const newCode = this.generateUniqueProjectCode();
    const newCfId = `aa-${newCode.toLowerCase().replace(/[^a-z0-9-]+/g, '-')}`;

    const clonedSnap: Record<string, any> = JSON.parse(JSON.stringify(found.snapshot));
    clonedSnap.projectCode = newCode;
    clonedSnap.projectTitle = `${found.meta.projectTitle} (Bản sao)`;
    if (clonedSnap.cadfabricRef && typeof clonedSnap.cadfabricRef === 'object') {
      clonedSnap.cadfabricRef = {
        ...clonedSnap.cadfabricRef,
        projectId: newCfId,
      };
    }

    // Safely clone runtime CadFabric project directory if it belongs inside runtimeProjectsRoot
    const oldCfId = String(found.meta.cadfabricProjectId || '').trim();
    if (oldCfId && runtimeProjectsRoot) {
      const rootAbs = path.resolve(runtimeProjectsRoot);
      const srcCfDir = path.resolve(rootAbs, oldCfId);
      const dstCfDir = path.resolve(rootAbs, newCfId);
      if (
        srcCfDir.startsWith(rootAbs + path.sep) &&
        dstCfDir.startsWith(rootAbs + path.sep) &&
        fs.existsSync(srcCfDir)
      ) {
        fs.cpSync(srcCfDir, dstCfDir, { recursive: true });
      }
    }

    const meta = this.deriveMetaFromSnapshot(newCode, norm, clonedSnap, {
      projectTitle: clonedSnap.projectTitle,
      estimatedBudgetLabel: found.meta.estimatedBudgetLabel,
      cadfabricProjectId: newCfId,
      activeRev: found.meta.activeRev,
    });
    this.sqliteStore.upsertProjectRecord(meta, clonedSnap);
    writeJsonAtomic(this.snapshotPath(newCode), clonedSnap);
    this.db.projects[newCode] = meta;
    this.persistDb();
    return { meta, snapshot: clonedSnap };
  }

  /**
   * Soft delete: the project leaves the user's list but its snapshot and CAD folder are
   * moved to <data>/.trash/<trashId>/ and can be restored for TRASH_RETENTION_MS.
   */
  deleteProject(
    rawCode: string,
    ownerEmail: string | null,
    runtimeProjectsRoot: string
  ): { trashId: string; expiresAt: string } | null {
    this.syncFromSqlite();
    const code = sanitizeProjectCode(rawCode);
    if (!code) return null;
    const existing = this.db.projects[code];
    if (!existing) return null;
    if (!this.canAccess(existing, ownerEmail)) {
      throw new Error('Bạn không có quyền xóa dự án của tài khoản khác.');
    }

    const now = Date.now();
    const trashId = `${code}-${now}`;
    const entryDir = path.join(this.trashDir, trashId);
    fs.mkdirSync(entryDir, { recursive: true });

    const snapFile = this.snapshotPath(code);
    const snapshot =
      this.sqliteStore.getProjectRecord(code)?.snapshot || readJsonSafe<Record<string, any>>(snapFile);
    if (fs.existsSync(snapFile)) {
      movePath(snapFile, path.join(entryDir, 'workspace.json'));
    }

    const cfId = String(existing.cadfabricProjectId || '').trim();
    let cadfabricMoved = false;
    if (cfId && cfId.startsWith('aa-') && runtimeProjectsRoot) {
      const rootAbs = path.resolve(runtimeProjectsRoot);
      const cfDir = path.resolve(rootAbs, cfId);
      if (cfDir.startsWith(rootAbs + path.sep) && fs.existsSync(cfDir)) {
        movePath(cfDir, path.join(entryDir, 'cadfabric'));
        cadfabricMoved = true;
      }
    }

    const manifest: TrashManifest = {
      version: 1,
      trashId,
      projectCode: code,
      ownerEmail: existing.ownerEmail,
      deletedAt: new Date(now).toISOString(),
      expiresAt: new Date(now + TRASH_RETENTION_MS).toISOString(),
      meta: existing,
      snapshot,
      cadfabricProjectId: cfId,
      cadfabricMoved,
    };
    writeJsonAtomic(path.join(entryDir, 'manifest.json'), manifest);

    this.sqliteStore.deleteProjectRecord(code);
    delete this.db.projects[code];
    this.recentlyDeleted.set(`${existing.ownerEmail}:${code}`, Date.now() + 60_000);
    this.persistDb();
    return { trashId, expiresAt: manifest.expiresAt };
  }

  isRecentlyDeleted(rawCode: string, ownerEmail: string | null, now = Date.now()): boolean {
    const code = sanitizeProjectCode(rawCode);
    if (!code) return false;
    const norm = normalizeOwnerEmail(ownerEmail);
    const key = `${norm}:${code}`;
    const exp = this.recentlyDeleted.get(key);
    if (!exp) return false;
    if (exp <= now) {
      this.recentlyDeleted.delete(key);
      return false;
    }
    return true;
  }

  private readTrashEntry(trashId: string): TrashManifest | null {
    if (!/^[A-Za-z0-9][A-Za-z0-9_-]{1,40}-\d{10,16}$/.test(String(trashId || ''))) return null;
    return readJsonSafe<TrashManifest>(path.join(this.trashDir, trashId, 'manifest.json'));
  }

  listTrash(ownerEmail: string | null): TrashedProjectInfo[] {
    const norm = normalizeOwnerEmail(ownerEmail);
    if (!norm || norm === 'guest' || !fs.existsSync(this.trashDir)) return [];
    const out: TrashedProjectInfo[] = [];
    for (const name of fs.readdirSync(this.trashDir)) {
      const m = this.readTrashEntry(name);
      if (!m || m.ownerEmail !== norm) continue;
      if (Date.parse(m.expiresAt) <= Date.now()) continue;
      out.push({
        trashId: m.trashId,
        projectCode: m.projectCode,
        projectTitle: m.meta?.projectTitle || m.projectCode,
        houseTypeId: m.meta?.houseTypeId || '',
        previewImageUrl: m.meta?.previewImageUrl || '',
        deletedAt: m.deletedAt,
        expiresAt: m.expiresAt,
      });
    }
    return out.sort((a, b) => b.deletedAt.localeCompare(a.deletedAt));
  }

  restoreProject(
    trashId: string,
    ownerEmail: string | null,
    runtimeProjectsRoot: string
  ): StoredProjectMeta {
    this.syncFromSqlite();
    const m = this.readTrashEntry(trashId);
    const norm = normalizeOwnerEmail(ownerEmail);
    if (!m || m.ownerEmail !== norm || Date.parse(m.expiresAt) <= Date.now()) {
      throw new Error('Không tìm thấy dự án trong Thùng rác (có thể đã quá 7 ngày).');
    }
    const code = m.projectCode;
    if (this.db.projects[code]) {
      throw new Error(`Mã dự án #${code} đang được dùng, không thể khôi phục đè.`);
    }
    const entryDir = path.join(this.trashDir, trashId);

    if (m.cadfabricMoved && m.cadfabricProjectId && runtimeProjectsRoot) {
      const rootAbs = path.resolve(runtimeProjectsRoot);
      const cfDir = path.resolve(rootAbs, m.cadfabricProjectId);
      const src = path.join(entryDir, 'cadfabric');
      if (!cfDir.startsWith(rootAbs + path.sep)) throw new Error('Đường dẫn dự án CAD không hợp lệ.');
      if (fs.existsSync(cfDir)) throw new Error('Thư mục CAD của dự án đã tồn tại, không thể khôi phục đè.');
      if (fs.existsSync(src)) movePath(src, cfDir);
    }
    const snapSrc = path.join(entryDir, 'workspace.json');
    if (fs.existsSync(snapSrc)) movePath(snapSrc, this.snapshotPath(code));

    const meta: StoredProjectMeta = { ...m.meta, updatedAt: new Date().toISOString() };
    const snapshot = m.snapshot || readJsonSafe<Record<string, any>>(this.snapshotPath(code)) || {};
    this.sqliteStore.upsertProjectRecord(meta, snapshot);
    this.db.projects[code] = meta;
    this.recentlyDeleted.delete(`${norm}:${code}`);
    this.persistDb();
    fs.rmSync(entryDir, { recursive: true, force: true });
    return meta;
  }

  /** Permanently removes trash entries older than the retention window. Returns how many were removed. */
  purgeExpiredTrash(now = Date.now()): number {
    if (!fs.existsSync(this.trashDir)) return 0;
    let removed = 0;
    for (const name of fs.readdirSync(this.trashDir)) {
      const m = this.readTrashEntry(name);
      if (!m) continue; // never touch what we did not write
      if (Date.parse(m.expiresAt) > now) continue;
      fs.rmSync(path.join(this.trashDir, name), { recursive: true, force: true });
      removed += 1;
    }
    return removed;
  }
}
