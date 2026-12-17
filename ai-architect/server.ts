import 'dotenv/config';
import crypto from 'crypto';
import fs from 'fs';
import path from 'path';
import { fileURLToPath } from 'url';
import express, { type Request, type Response, type NextFunction } from 'express';
import { performance } from 'perf_hooks';
import { createServer as createViteServer } from 'vite';
import { isAdminRequest, requireAdmin } from './server/adminAccess.ts';
import { ADMIN_DASHBOARD_HTML } from './server/adminPage.ts';
import {
  buildCadFabricPresentationBundle,
  discoverCadFabricProjects,
  getMimeTypeForPath,
  getOrCreateWebpThumb,
  getProjectsRootDir,
  getRuntimeProjectsRootDir,
  resolveProjectAssetPath,
  resolveProjectDir,
  sanitizePublicAiSynthesis,
} from './server/cadfabricAdapter.ts';

function sanitizeJobSnap(snap: any) {
  if (!snap || typeof snap !== 'object') return snap;
  if (!snap.result || typeof snap.result !== 'object' || !snap.result.aiSynthesis) return snap;
  return {
    ...snap,
    result: {
      ...snap.result,
      aiSynthesis: sanitizePublicAiSynthesis(snap.result.aiSynthesis),
    },
  };
}
import { cadfabricRpc } from './server/cadfabricRpc.ts';
import { ProjectRepository, TRASH_RETENTION_MS } from './server/projectRepository.ts';
import { SqliteStore } from './server/sqliteStore.ts';

const PORT = Number(process.env.PORT) || 3000;
const IS_PROD = process.env.NODE_ENV === 'production';

// Authoritative server-side credit policy (1 credit = 500đ)
const CREDIT_TO_VND = 500;
const SIGNUP_BONUS_CREDITS = 1000; // 1.000 credit = 500.000đ (granted ONCE per eligible account)
const STAGE2_3D_COST_CREDITS = 150; // Standard Task: 150 credit/lượt tiêu chuẩn
const CUSTOM_TOPUP_MIN_VND = 50000;
const CUSTOM_TOPUP_MAX_VND = 50000000;

interface TopupPack {
  id: string;
  label: string;
  credits: number;
  amountVnd: number;
}

const TOPUP_CATALOG: Record<string, TopupPack> = {
  pack_200: { id: 'pack_200', label: 'Gói nạp 200 credit', credits: 200, amountVnd: 100000 },
  pack_500: { id: 'pack_500', label: 'Gói nạp 500 credit', credits: 500, amountVnd: 250000 },
  pack_1000: { id: 'pack_1000', label: 'Gói nạp 1.000 credit', credits: 1000, amountVnd: 500000 },
  pack_2000: { id: 'pack_2000', label: 'Gói nạp 2.000 credit', credits: 2000, amountVnd: 1000000 },
  pack_4000: { id: 'pack_4000', label: 'Gói nạp 4.000 credit', credits: 4000, amountVnd: 2000000 },
};

const FULL_PACKAGE_SPEC = {
  id: 'full_package',
  label: 'GÓI THIẾT KẾ HOÀN CHỈNH',
  credits: 4000, // 2.000.000đ = tương đương 4.000 credit
  amountVnd: 2000000,
};

const IS_LIVE_PAYMENT_GATEWAY = Boolean(
  process.env.PAYMENT_GATEWAY_API_KEY && process.env.PAYMENT_WEBHOOK_SECRET
);
const IS_LIVE_OTP_PROVIDER = Boolean(
  process.env.OTP_PROVIDER_API_KEY && process.env.OTP_PROVIDER_ENDPOINT
);

type TaskTier = 'free' | 'light' | 'standard' | 'heavy';

interface TaskEstimate {
  tier: TaskTier;
  tierLabel: string;
  title: string;
  estimatedCredits: number;
  estimatedDuration: string;
  coveredByPackage: boolean;
  requiresConfirmation: boolean;
  reason: string;
}

interface TaskHoldRecord {
  taskId: string;
  taskType: string;
  tier: TaskTier;
  projectId: string;
  credits: number;
  status: 'held' | 'committed' | 'released';
  createdAt: string;
  updatedAt: string;
}

interface LedgerTxRecord {
  id: string;
  type: 'signup_bonus' | 'topup' | 'package_activate' | 'hold' | 'debit' | 'release' | 'refund';
  amountCredits: number;
  balanceAfter: number;
  projectId?: string;
  taskId?: string;
  orderId?: string;
  note: string;
  createdAt: string;
}

interface ProjectPackageEntitlement {
  projectId: string;
  active: boolean;
  orderId: string;
  activatedAt: string;
}

interface AccountRecord {
  email: string;
  phone: string;
  credits: number;
  signupBonusGranted: boolean;
  fullPackageActive: boolean; // backward-compatible flag (true if any project or default project active)
  fullPackageProjects: Record<string, ProjectPackageEntitlement>;
  chargedTasks: Record<string, { cost: number; chargedAt: string; tier?: TaskTier }>;
  heldTasks: Record<string, TaskHoldRecord>;
  ledgerHistory: LedgerTxRecord[];
  createdAt: string;
  updatedAt: string;
}

interface PaymentOrderRecord {
  orderId: string;
  ownerEmail: string;
  projectId: string;
  kind: 'topup' | 'full_package';
  packId: string;
  label: string;
  amountVnd: number;
  creditsGranted: number;
  transferMemo: string;
  status: 'pending' | 'paid' | 'failed';
  demoMode: boolean;
  confirmedVia?: 'demo' | 'webhook';
  applied: boolean;
  qrPayload: string;
  bankInfo: {
    bankCode: string;
    accountNo: string;
    accountName: string;
  };
  createdAt: string;
  paidAt?: string;
}

interface LedgerState {
  accounts: Record<string, AccountRecord>;
  orders: Record<string, PaymentOrderRecord>;
  claimedBonusKeys: Record<string, string>;
  processedTxIds: Record<string, string>;
}

interface SessionRecord {
  email: string;
  expiresAt: number;
}

interface OtpChallenge {
  challengeId: string;
  mode: 'register' | 'login';
  email: string;
  phone: string;
  targetEmail: string; // canonical account email key
  salt: string;
  codeHash: string;
  attempts: number;
  maxAttempts: number;
  resendCount: number;
  maxResends: number;
  lastSentAt: number;
  expiresAt: number;
  demoMode: boolean;
}

const APP_ROOT = path.dirname(fileURLToPath(import.meta.url));
const DATA_DIR = path.resolve(APP_ROOT, '.data');
const LEDGER_FILE = path.join(DATA_DIR, 'billing-ledger.json');
const SESSIONS_FILE = path.join(DATA_DIR, 'auth-sessions.json');

function normalizeAccountRecord(raw: Partial<AccountRecord>, emailKey: string): AccountRecord {
  const now = new Date().toISOString();
  return {
    email: raw.email || emailKey,
    phone: raw.phone || '',
    credits: Math.max(0, Math.round(Number(raw.credits) || 0)),
    signupBonusGranted: Boolean(raw.signupBonusGranted),
    fullPackageActive: Boolean(raw.fullPackageActive),
    fullPackageProjects:
      raw.fullPackageProjects && typeof raw.fullPackageProjects === 'object'
        ? raw.fullPackageProjects
        : {},
    chargedTasks:
      raw.chargedTasks && typeof raw.chargedTasks === 'object' ? raw.chargedTasks : {},
    heldTasks: raw.heldTasks && typeof raw.heldTasks === 'object' ? raw.heldTasks : {},
    ledgerHistory: Array.isArray(raw.ledgerHistory) ? raw.ledgerHistory : [],
    createdAt: raw.createdAt || now,
    updatedAt: raw.updatedAt || now,
  };
}

function loadLedgerFromDiskFallback(): LedgerState {
  try {
    if (fs.existsSync(LEDGER_FILE)) {
      const raw = fs.readFileSync(LEDGER_FILE, 'utf8');
      const parsed = JSON.parse(raw);
      const normalizedAccounts: Record<string, AccountRecord> = {};
      if (parsed?.accounts && typeof parsed.accounts === 'object') {
        for (const [key, value] of Object.entries(parsed.accounts)) {
          normalizedAccounts[key] = normalizeAccountRecord(value as Partial<AccountRecord>, key);
        }
      }
      return {
        accounts: normalizedAccounts,
        orders: parsed?.orders && typeof parsed.orders === 'object' ? parsed.orders : {},
        claimedBonusKeys:
          parsed?.claimedBonusKeys && typeof parsed.claimedBonusKeys === 'object'
            ? parsed.claimedBonusKeys
            : {},
        processedTxIds:
          parsed?.processedTxIds && typeof parsed.processedTxIds === 'object'
            ? parsed.processedTxIds
            : {},
      };
    }
  } catch {
    // Fall back to fresh in-memory ledger if disk unavailable
  }
  return { accounts: {}, orders: {}, claimedBonusKeys: {}, processedTxIds: {} };
}

const sqliteStore = new SqliteStore(DATA_DIR);

function loadLedger(): LedgerState {
  const sqlState = sqliteStore.loadLedgerState();
  const hasSqlData =
    Object.keys(sqlState.accounts).length > 0 ||
    Object.keys(sqlState.orders).length > 0 ||
    Object.keys(sqlState.claimedBonusKeys).length > 0;
  if (hasSqlData) {
    const normalizedAccounts: Record<string, AccountRecord> = {};
    for (const [k, v] of Object.entries(sqlState.accounts)) {
      normalizedAccounts[k] = normalizeAccountRecord(v as Partial<AccountRecord>, k);
    }
    return {
      accounts: normalizedAccounts,
      orders: sqlState.orders as Record<string, PaymentOrderRecord>,
      claimedBonusKeys: sqlState.claimedBonusKeys,
      processedTxIds: sqlState.processedTxIds,
    };
  }
  return loadLedgerFromDiskFallback();
}

const ledger: LedgerState = loadLedger();
const sessions = sqliteStore.loadActiveSessions();
let lastSqliteDataVersion = sqliteStore.getDataVersion();
const otpChallenges = sqliteStore.loadActiveOtpChallenges() as Map<string, OtpChallenge>;
const otpRateLimiter = new Map<string, { count: number; windowStart: number; lastSentAt: number }>();

const SESSION_TTL_MS = 7 * 24 * 60 * 60 * 1000;
const OTP_TTL_MS = 5 * 60 * 1000;
const OTP_RESEND_COOLDOWN_MS = 25 * 1000;
const OTP_MAX_ATTEMPTS = 5;
const OTP_MAX_RESENDS = 5;
const OTP_RATE_WINDOW_MS = 15 * 60 * 1000;
const OTP_MAX_PER_WINDOW = 8;

function syncMemoryFromSqliteIfChanged(): void {
  try {
    const curVer = sqliteStore.getDataVersion();
    if (curVer === lastSqliteDataVersion) return;
    lastSqliteDataVersion = curVer;

    const sqlState = sqliteStore.loadLedgerState();
    const normalizedAccounts: Record<string, AccountRecord> = {};
    for (const [k, v] of Object.entries(sqlState.accounts)) {
      normalizedAccounts[k] = normalizeAccountRecord(v as Partial<AccountRecord>, k);
    }
    ledger.accounts = normalizedAccounts;
    ledger.orders = sqlState.orders as Record<string, PaymentOrderRecord>;
    ledger.claimedBonusKeys = sqlState.claimedBonusKeys;
    ledger.processedTxIds = sqlState.processedTxIds;

    const latestSessions = sqliteStore.loadActiveSessions();
    sessions.clear();
    for (const [tok, rec] of latestSessions.entries()) {
      sessions.set(tok, rec);
    }
  } catch {
    // Non-fatal
  }
}

function persistSessions(): void {
  try {
    sqliteStore.replaceAllSessions(sessions);
    lastSqliteDataVersion = sqliteStore.getDataVersion();
    if (!fs.existsSync(DATA_DIR)) {
      fs.mkdirSync(DATA_DIR, { recursive: true });
    }
    const obj: Record<string, SessionRecord> = {};
    const now = Date.now();
    for (const [tok, rec] of sessions.entries()) {
      if (rec.expiresAt > now) {
        obj[tok] = rec;
      }
    }
    const tmp = `${SESSIONS_FILE}.${process.pid}.${Date.now()}.tmp`;
    fs.writeFileSync(tmp, JSON.stringify(obj, null, 2), 'utf8');
    fs.renameSync(tmp, SESSIONS_FILE);
  } catch {
    // Non-fatal
  }
}

const projectRepo = new ProjectRepository(DATA_DIR, sqliteStore);
// Permanently drop trash entries older than 7 days: at startup, then hourly.
const purgeExpiredTrash = () => {
  try {
    const n = projectRepo.purgeExpiredTrash();
    if (n > 0) console.info(`[trash] purged ${n} expired project(s)`);
  } catch (err) {
    console.warn('[trash] purge failed', err);
  }
};
purgeExpiredTrash();
setInterval(purgeExpiredTrash, 60 * 60 * 1000).unref();

function persistLedger(): void {
  try {
    sqliteStore.saveFullLedgerState(ledger);
    lastSqliteDataVersion = sqliteStore.getDataVersion();
    if (!fs.existsSync(DATA_DIR)) {
      fs.mkdirSync(DATA_DIR, { recursive: true });
    }
    const tmp = `${LEDGER_FILE}.${process.pid}.${Date.now()}.tmp`;
    fs.writeFileSync(tmp, JSON.stringify(ledger, null, 2), 'utf8');
    fs.renameSync(tmp, LEDGER_FILE);
  } catch {
    // Non-fatal in read-only containers; ledger remains active in SQLite/memory
  }
}

function isValidEmail(email: string): boolean {
  return /^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/.test(email) && email.length <= 160;
}

function normalizePhone(raw: string): string {
  const cleaned = String(raw || '').replace(/[\s.-]+/g, '').trim();
  if (cleaned.startsWith('+84')) {
    return `0${cleaned.slice(3)}`;
  }
  if (cleaned.startsWith('84') && cleaned.length >= 10 && cleaned.length <= 11) {
    return `0${cleaned.slice(2)}`;
  }
  return cleaned;
}

function isValidPhone(raw: string): boolean {
  const norm = normalizePhone(raw);
  return /^0[35789]\d{8}$/.test(norm);
}

function isValidTaskId(hash: string): boolean {
  return /^[a-zA-Z0-9_:-]{3,96}$/.test(hash);
}

function sanitizeProjectId(raw: unknown): string {
  const str = String(raw || 'default').trim().slice(0, 64);
  return /^[a-zA-Z0-9_-]+$/.test(str) ? str : 'default';
}

function hashOtpCode(code: string, salt: string): string {
  return crypto.scryptSync(code, salt, 32).toString('hex');
}

function maskEmail(email: string): string {
  const [name, domain] = email.split('@');
  if (!name || !domain) return email;
  const visible = name.slice(0, Math.min(2, name.length));
  return `${visible}***@${domain}`;
}

function maskPhone(phone: string): string {
  if (!phone || phone.length < 7) return phone;
  return `${phone.slice(0, 3)}****${phone.slice(-3)}`;
}

function findAccountByIdentifier(identifier: string): AccountRecord | null {
  const trimmed = String(identifier || '').trim().toLowerCase();
  if (!trimmed) return null;
  if (ledger.accounts[trimmed]) return ledger.accounts[trimmed];
  const normPhone = normalizePhone(trimmed);
  if (isValidPhone(normPhone)) {
    for (const acc of Object.values(ledger.accounts)) {
      if (acc.phone && normalizePhone(acc.phone) === normPhone) {
        return acc;
      }
    }
  }
  return null;
}

function getHeldCreditsTotal(account: AccountRecord): number {
  return Object.values(account.heldTasks || {})
    .filter((h) => h.status === 'held')
    .reduce((sum, h) => sum + Math.max(0, Number(h.credits) || 0), 0);
}

function hasProjectFullPackage(account: AccountRecord, projectId: string): boolean {
  const pid = sanitizeProjectId(projectId);
  return Boolean(
    account.fullPackageProjects?.[pid]?.active ||
      account.fullPackageProjects?.default?.active ||
      account.fullPackageActive
  );
}

function pushLedgerTx(account: AccountRecord, tx: Omit<LedgerTxRecord, 'id' | 'createdAt'>): void {
  const entry: LedgerTxRecord = {
    id: `tx_${Date.now().toString(36)}_${crypto.randomBytes(2).toString('hex')}`,
    createdAt: new Date().toISOString(),
    ...tx,
  };
  account.ledgerHistory = [entry, ...(account.ledgerHistory || [])].slice(0, 100);
}

function serializeUser(account: AccountRecord, extra: Record<string, unknown> = {}) {
  const heldCredits = getHeldCreditsTotal(account);
  const availableCredits = Math.max(0, account.credits - heldCredits);
  const fullPackageProjectIds = Object.keys(account.fullPackageProjects || {}).filter(
    (pid) => account.fullPackageProjects[pid]?.active
  );
  return {
    email: account.email,
    phone: account.phone,
    credits: account.credits,
    heldCredits,
    availableCredits,
    vndValue: account.credits * CREDIT_TO_VND,
    fullPackageActive: Boolean(account.fullPackageActive || fullPackageProjectIds.length > 0),
    fullPackageProjectIds,
    signupBonusGranted: account.signupBonusGranted,
    otpMode: IS_LIVE_OTP_PROVIDER ? 'live' : 'demo',
    paymentGatewayMode: IS_LIVE_PAYMENT_GATEWAY ? 'live' : 'demo',
    chargedTaskIds: Object.keys(account.chargedTasks || {}),
    recentTransactions: (account.ledgerHistory || []).slice(0, 15),
    ...extra,
  };
}

function serializeOrder(order: PaymentOrderRecord) {
  return {
    orderId: order.orderId,
    projectId: order.projectId,
    kind: order.kind,
    packId: order.packId,
    label: order.label,
    amountVnd: order.amountVnd,
    creditsGranted: order.creditsGranted,
    transferMemo: order.transferMemo,
    status: order.status,
    demoMode: order.demoMode,
    confirmedVia: order.confirmedVia || null,
    qrPayload: order.qrPayload,
    bankInfo: order.bankInfo,
    createdAt: order.createdAt,
    paidAt: order.paidAt || null,
  };
}

/**
 * Rule-based 4-tier task complexity & credit classifier (ZERO AI calls).
 */
function classifyArchitecturalTask(
  account: AccountRecord,
  params: {
    taskType?: string;
    stageId?: number;
    projectId?: string;
    prompt?: string;
    isMajorChange?: boolean;
    localToolHandled?: boolean;
  }
): TaskEstimate {
  const taskType = String(params.taskType || '').trim().toLowerCase();
  const stageId = Number(params.stageId) || 2;
  const projectId = sanitizeProjectId(params.projectId);
  const promptLower = String(params.prompt || '').toLowerCase();
  const hasPkg = hasProjectFullPackage(account, projectId);

  // Group 01: Free frontend / cache / navigation actions
  if (
    taskType === 'view_template' ||
    taskType === 'view_history' ||
    taskType === 'camera_control' ||
    taskType === 'display_toggle' ||
    params.localToolHandled
  ) {
    return {
      tier: 'free',
      tierLabel: 'Tác vụ miễn phí',
      title: 'Thao tác hiển thị & xem lại thiết kế',
      estimatedCredits: 0,
      estimatedDuration: 'Tức thì',
      coveredByPackage: false,
      requiresConfirmation: false,
      reason: 'Thao tác frontend / dữ liệu có sẵn không gọi AI.',
    };
  }

  // Group 04: Heavy Task rules (major architectural overhaul, full BIM/structural/MEP recalculation, multi-drawing render)
  const heavyKeywords = [
    'toàn bộ kiến trúc',
    'thiết kế lại toàn bộ',
    'đổi toàn bộ',
    'thay đổi toàn bộ',
    'dựng lại toàn bộ',
    'mô hình bim chi tiết',
    'tính toán lại kết cấu',
    'phân tích kết cấu chuyên sâu',
    'thiết kế lại mep',
    'render chất lượng cao',
    'render 4k',
    'xuất nhiều bản vẽ',
    'nhiều phối cảnh cùng lúc',
  ];
  const isHeavyPrompt = heavyKeywords.some((kw) => promptLower.includes(kw));

  if (taskType === 'heavy_redesign' || params.isMajorChange || isHeavyPrompt) {
    const scopeBonus =
      (promptLower.includes('kết cấu') || promptLower.includes('mep') || promptLower.includes('bim') ? 60 : 0) +
      (promptLower.includes('4k') || promptLower.includes('nhiều') ? 40 : 0);
    const estimatedCredits = 280 + scopeBonus;
    return {
      tier: 'heavy',
      tierLabel: 'Tác vụ chuyên sâu – Heavy Task',
      title: 'Cập nhật chuyên sâu toàn bộ kiến trúc & mô hình 3D',
      estimatedCredits,
      estimatedDuration: scopeBonus > 0 ? '60–90 giây' : '45–60 giây',
      coveredByPackage: false,
      requiresConfirmation: true,
      reason: 'Tác vụ nhiều bước xử lý AI Agent & cập nhật đồng bộ nhiều thành phần kiến trúc.',
    };
  }

  // Standard stages 05–10 covered by Project Full Design Package (0 personal credit deduction)
  if (stageId >= 5 && stageId <= 10 && taskType === 'package_stage_standard') {
    if (hasPkg) {
      return {
        tier: 'standard',
        tierLabel: 'Gói thiết kế hoàn chỉnh',
        title: `Triển khai Giai đoạn ${String(stageId).padStart(2, '0')} theo gói`,
        estimatedCredits: 0,
        estimatedDuration: '15–30 giây',
        coveredByPackage: true,
        requiresConfirmation: false,
        reason: 'Đã bao gồm trong gói thiết kế hoàn chỉnh của dự án.',
      };
    }
  }

  // Group 03: Standard Task (Stage 02 3D build / rebuild / massing / new perspective)
  if (
    taskType === 'stage2_build_3d' ||
    taskType === 'stage2_rebuild_3d' ||
    taskType === 'new_perspective' ||
    taskType === 'massing_change' ||
    promptLower.includes('dựng lại 3d') ||
    promptLower.includes('đổi hình khối') ||
    promptLower.includes('phương án mới')
  ) {
    return {
      tier: 'standard',
      tierLabel: 'Tác vụ tiêu chuẩn',
      title: 'Dựng mô hình 3D ngoại thất',
      estimatedCredits: STAGE2_3D_COST_CREDITS,
      estimatedDuration: '15–25 giây',
      coveredByPackage: false,
      requiresConfirmation: true,
      reason: 'Dựng mô hình 3D ngoại thất tiêu chuẩn (150 credit/lượt).',
    };
  }

  // Group 02: Light Task (color/material/single-detail AI prompt tweak)
  if (taskType === 'light_ai_edit') {
    return {
      tier: 'light',
      tierLabel: 'Tác vụ nhẹ',
      title: 'Tinh chỉnh chi tiết ngoại thất bằng AI',
      estimatedCredits: 30,
      estimatedDuration: '8–15 giây',
      coveredByPackage: false,
      requiresConfirmation: true,
      reason: 'Điều chỉnh một phần thiết kế cần xử lý AI nhẹ.',
    };
  }

  return {
    tier: 'free',
    tierLabel: 'Tác vụ miễn phí',
    title: 'Cập nhật thông số trực tiếp',
    estimatedCredits: 0,
    estimatedDuration: 'Tức thì',
    coveredByPackage: false,
    requiresConfirmation: false,
    reason: 'Xử lý trực tiếp bằng công cụ sẵn có, không tiêu hao credit.',
  };
}

function applyPaidOrder(
  order: PaymentOrderRecord,
  confirmedVia: 'demo' | 'webhook',
  externalTxId?: string
): AccountRecord | null {
  const account = ledger.accounts[order.ownerEmail];
  if (!account) return null;

  if (externalTxId && ledger.processedTxIds[externalTxId]) {
    return account;
  }

  if (!order.applied) {
    order.status = 'paid';
    order.confirmedVia = confirmedVia;
    order.paidAt = new Date().toISOString();
    order.applied = true;
    if (externalTxId) {
      ledger.processedTxIds[externalTxId] = order.orderId;
    }

    if (order.kind === 'full_package') {
      const pid = sanitizeProjectId(order.projectId);
      account.fullPackageActive = true;
      account.fullPackageProjects = {
        ...(account.fullPackageProjects || {}),
        [pid]: {
          projectId: pid,
          active: true,
          orderId: order.orderId,
          activatedAt: order.paidAt,
        },
      };
      pushLedgerTx(account, {
        type: 'package_activate',
        amountCredits: 0,
        balanceAfter: account.credits,
        projectId: pid,
        orderId: order.orderId,
        note: `Kích hoạt Gói thiết kế hoàn chỉnh (Dự án #${pid})`,
      });
    } else if (order.kind === 'topup') {
      account.credits += order.creditsGranted;
      pushLedgerTx(account, {
        type: 'topup',
        amountCredits: order.creditsGranted,
        balanceAfter: account.credits,
        orderId: order.orderId,
        note: `Nạp +${order.creditsGranted.toLocaleString('vi-VN')} credit (${order.amountVnd.toLocaleString('vi-VN')}đ)`,
      });
    }

    account.updatedAt = new Date().toISOString();
    persistLedger();
  }
  return account;
}

interface AuthedRequest extends Request {
  authedAccount?: AccountRecord;
}

function readCookie(req: Request, name: string): string {
  const raw = String(req.headers.cookie || '');
  if (!raw) return '';
  for (const part of raw.split(';')) {
    const idx = part.indexOf('=');
    if (idx <= 0) continue;
    const k = part.slice(0, idx).trim();
    if (k === name) {
      try {
        return decodeURIComponent(part.slice(idx + 1).trim());
      } catch {
        return part.slice(idx + 1).trim();
      }
    }
  }
  return '';
}

function appendCookie(res: Response, name: string, value: string, maxAgeSec: number): void {
  const encoded = encodeURIComponent(value);
  res.append('Set-Cookie', `${name}=${encoded}; Path=/; HttpOnly; SameSite=Lax; Max-Age=${maxAgeSec}`);
}

function getOptionalAuthedAccount(req: Request): AccountRecord | null {
  const header = String(req.headers.authorization || '');
  const bearerTok = header.startsWith('Bearer ') ? header.slice(7).trim() : '';
  const cookieTok = readCookie(req, 'aa_auth_token');
  const token = bearerTok || cookieTok;
  if (!token) return null;
  const sess = sessions.get(token);
  if (!sess || sess.expiresAt < Date.now()) {
    if (sess) sessions.delete(token);
    return null;
  }
  return ledger.accounts[sess.email] || null;
}

function syncAuthCookieFromBearer(req: Request, res?: Response): void {
  if (!res || res.headersSent) return;
  const header = String(req.headers.authorization || '');
  const bearerTok = header.startsWith('Bearer ') ? header.slice(7).trim() : '';
  if (!bearerTok) return;
  const sess = sessions.get(bearerTok);
  if (!sess || sess.expiresAt < Date.now() || !ledger.accounts[sess.email]) return;
  if (readCookie(req, 'aa_auth_token') !== bearerTok) {
    appendCookie(res, 'aa_auth_token', bearerTok, Math.floor(SESSION_TTL_MS / 1000));
  }
}

function resolveProjectOwnerKey(
  req: Request,
  res: Response,
  { createGuestIfMissing = false } = {}
): string | null {
  const acc = getOptionalAuthedAccount(req);
  if (acc?.email) {
    syncAuthCookieFromBearer(req, res);
    return acc.email.toLowerCase();
  }
  const guestCookie = readCookie(req, 'aa_guest_id');
  if (/^guest:[a-f0-9]{16}$/.test(guestCookie)) {
    return guestCookie;
  }
  if (!createGuestIfMissing) return null;
  const freshGuest = `guest:${crypto.randomBytes(8).toString('hex')}`;
  appendCookie(res, 'aa_guest_id', freshGuest, 30 * 24 * 60 * 60);
  return freshGuest;
}

function ensureCadFabricProjectOwnerRecord(
  ownerKey: string,
  cadfabricProjectId: string,
  payload: Record<string, any> = {},
  rev = 'rev1'
): void {
  if (!ownerKey || !cadfabricProjectId) return;
  if (projectRepo.canAccessCadFabricProject(cadfabricProjectId, ownerKey)) return;
  const reqCode = String(payload?.projectCode || '').trim().toUpperCase();
  const code = /^ARC-[A-Z0-9]{4,12}$/.test(reqCode)
    ? reqCode
    : projectRepo.generateUniqueProjectCode();
  const existingByCode = projectRepo.getProject(code, ownerKey);
  if (existingByCode) return;
  try {
    projectRepo.createProject(ownerKey, {
      projectCode: code,
      projectTitle: String(payload?.projectTitle || payload?.prompt || '').trim().slice(0, 80) || undefined,
      cadfabricProjectId,
      activeRev: rev || 'rev1',
      snapshot: {
        projectCode: code,
        requirements: payload?.requirements,
        exterior: payload?.exterior,
        cadfabricRef: { active: true, projectId: cadfabricProjectId, rev: rev || 'rev1' },
      },
    });
  } catch {
    // non-fatal if another concurrent save already persisted this projectCode
  }
}

function evaluateStageAccess(
  stageId: number,
  action: string,
  account: AccountRecord | null,
  projectId: string
): {
  allowed: boolean;
  status: number;
  code?: string;
  requiresAuth: boolean;
  requiresFullPackage?: boolean;
  error?: string;
} {
  const normalizedAction = String(action || 'view').trim().toLowerCase();
  const isStage2Build3D =
    stageId === 2 && (normalizedAction === 'build_3d' || normalizedAction === '3d');
  const requiresAuth = stageId >= 3 || isStage2Build3D;

  if (!requiresAuth) {
    return { allowed: true, status: 200, requiresAuth: false };
  }

  if (!account) {
    return {
      allowed: false,
      status: 401,
      code: 'AUTH_REQUIRED',
      requiresAuth: true,
      error: isStage2Build3D
        ? 'Vui lòng đăng ký hoặc đăng nhập để dựng mô hình 3D.'
        : `Giai đoạn ${String(stageId).padStart(2, '0')} yêu cầu tài khoản. Vui lòng đăng ký hoặc đăng nhập để tiếp tục.`,
    };
  }

  return {
    allowed: true,
    status: 200,
    requiresAuth: true,
    requiresFullPackage: stageId >= 5 && !hasProjectFullPackage(account, projectId),
  };
}

function requireAuth(req: AuthedRequest, res: Response, next: NextFunction): void {
  const header = String(req.headers.authorization || '');
  if (!header.startsWith('Bearer ')) {
    res.status(401).json({ ok: false, code: 'UNAUTHORIZED', error: 'Vui lòng đăng nhập để tiếp tục.' });
    return;
  }
  const token = header.slice(7).trim();
  const sess = sessions.get(token);
  if (!sess || sess.expiresAt < Date.now()) {
    sessions.delete(token);
    res.status(401).json({ ok: false, code: 'SESSION_EXPIRED', error: 'Phiên đăng nhập đã hết hạn.' });
    return;
  }
  const account = ledger.accounts[sess.email];
  if (!account) {
    res.status(401).json({ ok: false, code: 'UNAUTHORIZED', error: 'Tài khoản không tồn tại.' });
    return;
  }
  req.authedAccount = account;
  syncAuthCookieFromBearer(req, res);
  next();
}

function checkOtpRateLimit(rateKey: string): { allowed: boolean; waitSec?: number; error?: string } {
  const now = Date.now();
  const record = otpRateLimiter.get(rateKey);
  if (!record || now - record.windowStart > OTP_RATE_WINDOW_MS) {
    otpRateLimiter.set(rateKey, { count: 1, windowStart: now, lastSentAt: now });
    return { allowed: true };
  }
  const sinceLast = now - record.lastSentAt;
  if (sinceLast < OTP_RESEND_COOLDOWN_MS) {
    const waitSec = Math.ceil((OTP_RESEND_COOLDOWN_MS - sinceLast) / 1000);
    return {
      allowed: false,
      waitSec,
      error: `Vui lòng đợi ${waitSec} giây trước khi gửi lại mã OTP.`,
    };
  }
  if (record.count >= OTP_MAX_PER_WINDOW) {
    return {
      allowed: false,
      error: 'Bạn đã yêu cầu mã OTP quá nhiều lần. Vui lòng thử lại sau ít phút.',
    };
  }
  record.count += 1;
  record.lastSentAt = now;
  return { allowed: true };
}

async function dispatchLiveOtp(target: { email: string; phone: string; code: string }): Promise<void> {
  const endpoint = process.env.OTP_PROVIDER_ENDPOINT;
  const apiKey = process.env.OTP_PROVIDER_API_KEY;
  if (!endpoint || !apiKey) return;
  const parsed = new URL(endpoint);
  if (parsed.protocol !== 'https:') {
    throw new Error('OTP provider endpoint must use HTTPS');
  }
  const resp = await fetch(endpoint, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      Authorization: `Bearer ${apiKey}`,
    },
    body: JSON.stringify({
      email: target.email,
      phone: target.phone,
      code: target.code,
    }),
  });
  if (!resp.ok) {
    throw new Error('Không thể gửi mã OTP từ nhà cung cấp.');
  }
}

async function startServer() {
  const app = express();
  app.disable('x-powered-by');
  app.use((_req: Request, res: Response, next: NextFunction) => {
    res.setHeader('Cross-Origin-Opener-Policy', 'same-origin');
    res.setHeader('Cross-Origin-Embedder-Policy', 'require-corp');
    res.setHeader('Cross-Origin-Resource-Policy', 'same-origin');
    res.setHeader('X-Content-Type-Options', 'nosniff');
    next();
  });
  app.use('/api/projects', express.json({ limit: '5mb' }));
  app.use('/api/cadfabric', express.json({ limit: '25mb' }));
  app.use('/api/ai/architect', express.json({ limit: '25mb' }));
  app.use(express.json({ limit: '100kb' }));
  app.use(['/api/auth', '/api/billing', '/api/projects', '/api/ai/architect', '/api/cadfabric'], (_req: Request, _res: Response, next: NextFunction) => {
    syncMemoryFromSqliteIfChanged();
    next();
  });
  app.use(['/api/projects', '/api/billing', '/api/cadfabric/v2', '/api/cadfabric/projects'], (req: Request, res: Response, next: NextFunction) => {
    if (!req.path.endsWith('/asset') && !req.path.endsWith('/thumb')) {
      res.setHeader('Cache-Control', 'no-store');
    }
    next();
  });
  app.use('/api/cadfabric', (req: Request, res: Response, next: NextFunction) => {
    // Timing header is debug data: only for admins (see /admin dashboard).
    if (!isAdminRequest(req)) {
      next();
      return;
    }
    const startMs = performance.now();
    const origJson = res.json.bind(res);
    res.json = ((body: any) => {
      if (!res.headersSent) {
        res.setHeader('X-Backend-Duration-Ms', (performance.now() - startMs).toFixed(1));
      }
      return origJson(body);
    }) as Response['json'];
    next();
  });

  app.get('/api/system/health', (_req: Request, res: Response) => {
    res.json({
      ok: true,
      storage: 'sqlite-wal',
      dbStats: sqliteStore.getStats(),
      otpMode: IS_LIVE_OTP_PROVIDER ? 'live' : 'demo',
      paymentMode:
        IS_LIVE_PAYMENT_GATEWAY || Boolean(process.env.SEPAY_WEBHOOK_API_KEY) ? 'live' : 'demo',
      crossOriginIsolatedReady: true,
      workerPool: cadfabricRpc.getStats(),
    });
  });

  app.get('/api/system/workers', (_req: Request, res: Response) => {
    res.json({
      ok: true,
      ...cadfabricRpc.getStats(),
    });
  });

  // ---- Public policy info ----
  app.get('/api/billing/policy', (_req: Request, res: Response) => {
    res.json({
      ok: true,
      creditToVnd: CREDIT_TO_VND,
      signupBonusCredits: SIGNUP_BONUS_CREDITS,
      signupBonusVnd: SIGNUP_BONUS_CREDITS * CREDIT_TO_VND,
      stage2Build3DCostCredits: STAGE2_3D_COST_CREDITS,
      fullPackage: FULL_PACKAGE_SPEC,
      topupPackages: Object.values(TOPUP_CATALOG),
      customTopupMinVnd: CUSTOM_TOPUP_MIN_VND,
      customTopupMaxVnd: CUSTOM_TOPUP_MAX_VND,
      otpMode: IS_LIVE_OTP_PROVIDER ? 'live' : 'demo',
      paymentGatewayMode: IS_LIVE_PAYMENT_GATEWAY ? 'live' : 'demo',
      stageAccessPolicy: {
        guestStages: [1, 2],
        stage2RequiresAuthFor3D: true,
        authRequiredStages: [3, 4, 5, 6, 7, 8, 9, 10],
      },
    });
  });

  // ---- Authoritative Stage Access Control (Stages 01–02 2D public; Stage 02 3D & Stages 03–10 require auth) ----
  const handleStageAuthorize = (req: Request, res: Response) => {
    const rawStage = Number(req.params.stageId ?? req.body?.stageId ?? req.query?.stageId);
    if (!Number.isInteger(rawStage) || rawStage < 1 || rawStage > 10) {
      res.status(400).json({ ok: false, allowed: false, error: 'Giai đoạn không hợp lệ (1–10).' });
      return;
    }
    const action = String(req.body?.action ?? req.query?.action ?? 'view');
    const projectId = sanitizeProjectId(req.body?.projectId ?? req.query?.projectId);
    const account = getOptionalAuthedAccount(req);
    const decision = evaluateStageAccess(rawStage, action, account, projectId);

    if (!decision.allowed) {
      res.status(decision.status).json({
        ok: false,
        allowed: false,
        stageId: rawStage,
        action,
        code: decision.code || 'AUTH_REQUIRED',
        requiresAuth: true,
        error: decision.error,
      });
      return;
    }

    res.json({
      ok: true,
      allowed: true,
      stageId: rawStage,
      action,
      requiresAuth: decision.requiresAuth,
      requiresFullPackage: Boolean(decision.requiresFullPackage),
      user: account ? serializeUser(account) : null,
    });
  };

  app.get('/api/stages/:stageId/authorize', handleStageAuthorize);
  app.post('/api/stages/:stageId/authorize', handleStageAuthorize);
  app.get('/api/stages/:stageId', handleStageAuthorize);

  // ---- Step 1: Request 6-digit OTP (Register or Login) ----
  app.post('/api/auth/otp/request', async (req: Request, res: Response) => {
    const mode = req.body?.mode === 'login' ? 'login' : 'register';
    let email = String(req.body?.email || '').trim().toLowerCase();
    let phone = normalizePhone(String(req.body?.phone || ''));
    let targetEmail = email;

    if (mode === 'register') {
      if (!isValidEmail(email)) {
        res.status(400).json({ ok: false, error: 'Vui lòng nhập địa chỉ email hợp lệ.' });
        return;
      }
      if (!isValidPhone(phone)) {
        res.status(400).json({ ok: false, error: 'Vui lòng nhập số điện thoại Việt Nam hợp lệ (10 số).' });
        return;
      }
      const existingByEmail = ledger.accounts[email];
      const existingByPhone = findAccountByIdentifier(phone);
      if (existingByEmail || existingByPhone) {
        res.status(409).json({
          ok: false,
          code: 'ACCOUNT_EXISTS',
          error: 'Email hoặc số điện thoại này đã có tài khoản. Vui lòng chọn "Đã có tài khoản" để đăng nhập.',
        });
        return;
      }
      targetEmail = email;
    } else {
      const identifier = String(req.body?.identifier || email || phone || '').trim();
      if (!identifier) {
        res.status(400).json({ ok: false, error: 'Vui lòng nhập email hoặc số điện thoại.' });
        return;
      }
      const existing = findAccountByIdentifier(identifier);
      if (!existing) {
        res.status(404).json({
          ok: false,
          code: 'ACCOUNT_NOT_FOUND',
          error: 'Chưa tìm thấy tài khoản với thông tin này. Hãy chọn tạo tài khoản mới để nhận 1.000 credit miễn phí.',
        });
        return;
      }
      email = existing.email;
      phone = existing.phone;
      targetEmail = existing.email;
    }

    const rateCheck = checkOtpRateLimit(targetEmail);
    if (!rateCheck.allowed) {
      res.status(429).json({ ok: false, error: rateCheck.error, waitSec: rateCheck.waitSec || 25 });
      return;
    }

    const code = String(crypto.randomInt(100000, 1000000));
    const salt = crypto.randomBytes(16).toString('hex');
    const challengeId = `otp_${crypto.randomBytes(12).toString('hex')}`;

    if (IS_LIVE_OTP_PROVIDER) {
      try {
        await dispatchLiveOtp({ email, phone, code });
      } catch (err) {
        res.status(502).json({
          ok: false,
          error: err instanceof Error ? err.message : 'Chưa thể gửi mã OTP lúc này.',
        });
        return;
      }
    }

    const challenge: OtpChallenge = {
      challengeId,
      mode,
      email,
      phone,
      targetEmail,
      salt,
      codeHash: hashOtpCode(code, salt),
      attempts: 0,
      maxAttempts: OTP_MAX_ATTEMPTS,
      resendCount: 0,
      maxResends: OTP_MAX_RESENDS,
      lastSentAt: Date.now(),
      expiresAt: Date.now() + OTP_TTL_MS,
      demoMode: !IS_LIVE_OTP_PROVIDER,
    };
    otpChallenges.set(challengeId, challenge);
    sqliteStore.upsertOtpChallenge(challenge);

    res.json({
      ok: true,
      challengeId,
      mode,
      demoMode: challenge.demoMode,
      // Only surfaced in explicit Demo/Test mode when no external OTP gateway is configured
      demoOtpCode: challenge.demoMode ? code : undefined,
      maskedTarget: phone ? `${maskEmail(email)} · ${maskPhone(phone)}` : maskEmail(email),
      cooldownSec: Math.round(OTP_RESEND_COOLDOWN_MS / 1000),
      expiresInSec: Math.round(OTP_TTL_MS / 1000),
    });
  });

  // ---- Step 1b: Resend OTP on existing challenge ----
  app.post('/api/auth/otp/resend', async (req: Request, res: Response) => {
    const challengeId = String(req.body?.challengeId || '').trim();
    const challenge = otpChallenges.get(challengeId);
    if (!challenge) {
      res.status(404).json({ ok: false, error: 'Phiên xác thực OTP không tồn tại hoặc đã hết hạn.' });
      return;
    }
    if (challenge.resendCount >= challenge.maxResends) {
      res.status(429).json({ ok: false, error: 'Bạn đã vượt quá số lần gửi lại mã OTP cho phiên này.' });
      return;
    }
    const elapsed = Date.now() - challenge.lastSentAt;
    if (elapsed < OTP_RESEND_COOLDOWN_MS) {
      const waitSec = Math.ceil((OTP_RESEND_COOLDOWN_MS - elapsed) / 1000);
      res.status(429).json({ ok: false, error: `Vui lòng đợi ${waitSec} giây để gửi lại mã.`, waitSec });
      return;
    }

    const code = String(crypto.randomInt(100000, 1000000));
    const salt = crypto.randomBytes(16).toString('hex');

    if (IS_LIVE_OTP_PROVIDER) {
      try {
        await dispatchLiveOtp({ email: challenge.email, phone: challenge.phone, code });
      } catch (err) {
        res.status(502).json({
          ok: false,
          error: err instanceof Error ? err.message : 'Chưa thể gửi lại mã OTP lúc này.',
        });
        return;
      }
    }

    challenge.salt = salt;
    challenge.codeHash = hashOtpCode(code, salt);
    challenge.attempts = 0;
    challenge.resendCount += 1;
    challenge.lastSentAt = Date.now();
    challenge.expiresAt = Date.now() + OTP_TTL_MS;
    sqliteStore.upsertOtpChallenge(challenge);

    res.json({
      ok: true,
      challengeId,
      demoMode: challenge.demoMode,
      demoOtpCode: challenge.demoMode ? code : undefined,
      cooldownSec: Math.round(OTP_RESEND_COOLDOWN_MS / 1000),
      remainingResends: challenge.maxResends - challenge.resendCount,
    });
  });

  // ---- Step 2: Verify 6-digit OTP & grant 1.000 credit ONCE for eligible new accounts ----
  app.post('/api/auth/otp/verify', (req: Request, res: Response) => {
    const challengeId = String(req.body?.challengeId || '').trim();
    const rawCode = String(req.body?.code || '').replace(/\D+/g, '');

    const challenge = otpChallenges.get(challengeId);
    if (!challenge) {
      res.status(404).json({ ok: false, error: 'Mã xác thực không tồn tại hoặc đã hết hạn. Vui lòng gửi lại mã.' });
      return;
    }
    if (Date.now() > challenge.expiresAt) {
      otpChallenges.delete(challengeId);
      sqliteStore.deleteOtpChallenge(challengeId);
      res.status(410).json({ ok: false, error: 'Mã OTP đã hết hạn. Vui lòng yêu cầu mã mới.' });
      return;
    }
    if (!/^\d{6}$/.test(rawCode)) {
      res.status(400).json({ ok: false, error: 'Vui lòng nhập đủ 6 chữ số OTP.' });
      return;
    }
    if (challenge.attempts >= challenge.maxAttempts) {
      otpChallenges.delete(challengeId);
      sqliteStore.deleteOtpChallenge(challengeId);
      res.status(429).json({ ok: false, error: 'Bạn đã nhập sai quá số lần quy định. Vui lòng yêu cầu mã mới.' });
      return;
    }

    challenge.attempts += 1;
    const candidateHash = hashOtpCode(rawCode, challenge.salt);
    const expectedBuf = Buffer.from(challenge.codeHash, 'hex');
    const candBuf = Buffer.from(candidateHash, 'hex');
    const matched = expectedBuf.length === candBuf.length && crypto.timingSafeEqual(expectedBuf, candBuf);

    if (!matched) {
      const remaining = Math.max(0, challenge.maxAttempts - challenge.attempts);
      if (remaining === 0) {
        otpChallenges.delete(challengeId);
        sqliteStore.deleteOtpChallenge(challengeId);
      } else {
        sqliteStore.upsertOtpChallenge(challenge);
      }
      res.status(401).json({
        ok: false,
        error:
          remaining > 0
            ? `Mã OTP chưa chính xác. Còn ${remaining} lần thử.`
            : 'Bạn đã nhập sai quá 5 lần. Vui lòng yêu cầu mã OTP mới.',
      });
      return;
    }

    // Consume single-use OTP challenge immediately (never stored in ledger/chat)
    otpChallenges.delete(challengeId);
    sqliteStore.deleteOtpChallenge(challengeId);

    let account = ledger.accounts[challenge.targetEmail];
    let justGrantedBonus = false;

    if (!account) {
      const now = new Date().toISOString();
      const emailKey = `email:${challenge.email}`;
      const phoneKey = challenge.phone ? `phone:${normalizePhone(challenge.phone)}` : '';
      const alreadyClaimedBonus =
        Boolean(ledger.claimedBonusKeys[emailKey]) ||
        Boolean(phoneKey && ledger.claimedBonusKeys[phoneKey]);

      const initialCredits = alreadyClaimedBonus ? 0 : SIGNUP_BONUS_CREDITS;
      account = {
        email: challenge.email,
        phone: challenge.phone,
        credits: initialCredits,
        signupBonusGranted: !alreadyClaimedBonus,
        fullPackageActive: false,
        fullPackageProjects: {},
        chargedTasks: {},
        heldTasks: {},
        ledgerHistory: [],
        createdAt: now,
        updatedAt: now,
      };
      if (!alreadyClaimedBonus) {
        ledger.claimedBonusKeys[emailKey] = now;
        if (phoneKey) ledger.claimedBonusKeys[phoneKey] = now;
        justGrantedBonus = true;
        pushLedgerTx(account, {
          type: 'signup_bonus',
          amountCredits: SIGNUP_BONUS_CREDITS,
          balanceAfter: initialCredits,
          note: 'Tặng 500.000đ (1.000 credit) tài khoản mới',
        });
      }
      ledger.accounts[challenge.email] = account;
      persistLedger();
    }

    const token = crypto.randomBytes(32).toString('hex');
    sessions.set(token, { email: account.email, expiresAt: Date.now() + SESSION_TTL_MS });
    persistSessions();
    appendCookie(res, 'aa_auth_token', token, Math.floor(SESSION_TTL_MS / 1000));
    const guestCookie = readCookie(req, 'aa_guest_id');
    if (/^guest:[a-f0-9]{16}$/.test(guestCookie)) {
      projectRepo.claimGuestProjects(guestCookie, account.email);
    }

    res.json({
      ok: true,
      token,
      demoMode: challenge.demoMode,
      user: serializeUser(account, {
        justGrantedBonus,
        bonusCreditsGranted: justGrantedBonus ? SIGNUP_BONUS_CREDITS : 0,
      }),
    });
  });

  app.post('/api/auth/logout', (req: Request, res: Response) => {
    const header = String(req.headers.authorization || '');
    const bearerTok = header.startsWith('Bearer ') ? header.slice(7).trim() : '';
    const cookieTok = readCookie(req, 'aa_auth_token');
    const tok = bearerTok || cookieTok;
    if (tok && sessions.delete(tok)) {
      persistSessions();
    }
    appendCookie(res, 'aa_auth_token', '', 0);
    res.json({ ok: true });
  });

  // ---- Live Account Balance, Holds, Entitlements & Ledger History ----
  app.get('/api/billing/me', requireAuth, (req: AuthedRequest, res: Response) => {
    const account = req.authedAccount!;
    res.json({ ok: true, user: serializeUser(account) });
  });

  // ---- Rule-Based 4-Tier Task Cost Estimator (ZERO AI Calls) ----
  app.post('/api/billing/tasks/estimate', requireAuth, (req: AuthedRequest, res: Response) => {
    const account = req.authedAccount!;
    const estimate = classifyArchitecturalTask(account, {
      taskType: req.body?.taskType,
      stageId: req.body?.stageId,
      projectId: req.body?.projectId,
      prompt: req.body?.prompt,
      isMajorChange: Boolean(req.body?.isMajorChange),
      localToolHandled: Boolean(req.body?.localToolHandled),
    });
    const availableCredits = Math.max(0, account.credits - getHeldCreditsTotal(account));
    res.json({
      ok: true,
      estimate,
      availableCredits,
      sufficient: estimate.coveredByPackage || availableCredits >= estimate.estimatedCredits,
      user: serializeUser(account),
    });
  });

  // ---- Hold (Reserve) Credits Before Running a Confirmed Paid Task ----
  app.post('/api/billing/tasks/hold', requireAuth, (req: AuthedRequest, res: Response) => {
    const account = req.authedAccount!;
    const taskId = String(req.body?.taskId || '').trim();
    if (!isValidTaskId(taskId)) {
      res.status(400).json({ ok: false, error: 'Mã tác vụ không hợp lệ.' });
      return;
    }

    // Never double-charge an already committed taskId
    if (account.chargedTasks[taskId]) {
      res.json({
        ok: true,
        alreadyCharged: true,
        heldCredits: 0,
        coveredByPackage: false,
        user: serializeUser(account),
      });
      return;
    }

    // Reuse active hold for same taskId idempotently
    const existingHold = account.heldTasks[taskId];
    if (existingHold && existingHold.status === 'held') {
      res.json({
        ok: true,
        alreadyHeld: true,
        heldCredits: existingHold.credits,
        coveredByPackage: false,
        user: serializeUser(account),
      });
      return;
    }

    const projectId = sanitizeProjectId(req.body?.projectId);
    const estimate = classifyArchitecturalTask(account, {
      taskType: req.body?.taskType,
      stageId: req.body?.stageId,
      projectId,
      prompt: req.body?.prompt,
      isMajorChange: Boolean(req.body?.isMajorChange),
      localToolHandled: Boolean(req.body?.localToolHandled),
    });

    if (estimate.coveredByPackage || estimate.estimatedCredits === 0) {
      res.json({
        ok: true,
        alreadyCharged: false,
        heldCredits: 0,
        coveredByPackage: estimate.coveredByPackage,
        estimate,
        user: serializeUser(account),
      });
      return;
    }

    // Never exceed the maximum credit cost explicitly approved by user
    if (typeof req.body?.approvedMaxCredits === 'number' && estimate.estimatedCredits > req.body.approvedMaxCredits) {
      res.status(409).json({
        ok: false,
        code: 'EXCEEDS_APPROVED_BUDGET',
        requiredCredits: estimate.estimatedCredits,
        approvedMaxCredits: req.body.approvedMaxCredits,
        error: 'Chi phí dự kiến vượt quá hạn mức bạn đã xác nhận. Vui lòng xác nhận bổ sung trước khi tiếp tục.',
        estimate,
        user: serializeUser(account),
      });
      return;
    }

    const availableCredits = Math.max(0, account.credits - getHeldCreditsTotal(account));
    if (availableCredits < estimate.estimatedCredits) {
      res.status(402).json({
        ok: false,
        code: 'INSUFFICIENT_CREDITS',
        requiredCredits: estimate.estimatedCredits,
        credits: availableCredits,
        estimate,
        user: serializeUser(account),
      });
      return;
    }

    const now = new Date().toISOString();
    account.heldTasks[taskId] = {
      taskId,
      taskType: String(req.body?.taskType || 'standard'),
      tier: estimate.tier,
      projectId,
      credits: estimate.estimatedCredits,
      status: 'held',
      createdAt: now,
      updatedAt: now,
    };
    pushLedgerTx(account, {
      type: 'hold',
      amountCredits: estimate.estimatedCredits,
      balanceAfter: account.credits,
      projectId,
      taskId,
      note: `Tạm giữ ${estimate.estimatedCredits} credit · ${estimate.title}`,
    });
    account.updatedAt = now;
    persistLedger();

    res.json({
      ok: true,
      alreadyCharged: false,
      heldCredits: estimate.estimatedCredits,
      coveredByPackage: false,
      estimate,
      user: serializeUser(account),
    });
  });

  // ---- Commit Held Credits ONLY After Task Succeeds (Idempotent per taskId) ----
  app.post('/api/billing/tasks/commit', requireAuth, (req: AuthedRequest, res: Response) => {
    const account = req.authedAccount!;
    const taskId = String(req.body?.taskId || '').trim();
    if (!isValidTaskId(taskId)) {
      res.status(400).json({ ok: false, error: 'Mã tác vụ không hợp lệ.' });
      return;
    }

    if (account.chargedTasks[taskId]) {
      res.json({
        ok: true,
        alreadyCharged: true,
        deductedCredits: 0,
        user: serializeUser(account),
      });
      return;
    }

    const hold = account.heldTasks[taskId];
    if (!hold || hold.status !== 'held') {
      res.json({
        ok: true,
        alreadyCharged: false,
        deductedCredits: 0,
        user: serializeUser(account),
      });
      return;
    }

    const now = new Date().toISOString();
    const deduct = Math.min(account.credits, hold.credits);
    account.credits -= deduct;
    hold.status = 'committed';
    hold.updatedAt = now;
    account.chargedTasks[taskId] = {
      cost: deduct,
      chargedAt: now,
      tier: hold.tier,
    };
    pushLedgerTx(account, {
      type: 'debit',
      amountCredits: -deduct,
      balanceAfter: account.credits,
      projectId: hold.projectId,
      taskId,
      note: `Hoàn thành tác vụ (${hold.tier}) · −${deduct} credit`,
    });
    account.updatedAt = now;
    persistLedger();

    res.json({
      ok: true,
      alreadyCharged: false,
      deductedCredits: deduct,
      user: serializeUser(account),
    });
  });

  // ---- Release Held Credits (or Refund) if Task Fails or Is Cancelled ----
  app.post('/api/billing/tasks/release', requireAuth, (req: AuthedRequest, res: Response) => {
    const account = req.authedAccount!;
    const taskId = String(req.body?.taskId || '').trim();
    if (!isValidTaskId(taskId)) {
      res.status(400).json({ ok: false, error: 'Mã tác vụ không hợp lệ.' });
      return;
    }

    const now = new Date().toISOString();
    let releasedCredits = 0;

    const hold = account.heldTasks[taskId];
    if (hold && hold.status === 'held') {
      hold.status = 'released';
      hold.updatedAt = now;
      releasedCredits = hold.credits;
      pushLedgerTx(account, {
        type: 'release',
        amountCredits: 0,
        balanceAfter: account.credits,
        projectId: hold.projectId,
        taskId,
        note: `Giải phóng ${hold.credits} credit tạm giữ (tác vụ dừng/lỗi)`,
      });
      account.updatedAt = now;
      persistLedger();
    } else if (account.chargedTasks[taskId]) {
      const prev = account.chargedTasks[taskId];
      account.credits += prev.cost;
      delete account.chargedTasks[taskId];
      releasedCredits = prev.cost;
      pushLedgerTx(account, {
        type: 'refund',
        amountCredits: prev.cost,
        balanceAfter: account.credits,
        taskId,
        note: `Hoàn ${prev.cost} credit do tác vụ thất bại`,
      });
      account.updatedAt = now;
      persistLedger();
    }

    res.json({
      ok: true,
      released: releasedCredits > 0,
      releasedCredits,
      user: serializeUser(account),
    });
  });

  // ---- Create QR Payment Order (Full Package per Project, Fixed Pack, or Custom VND) ----
  app.post('/api/billing/orders', requireAuth, (req: AuthedRequest, res: Response) => {
    const account = req.authedAccount!;
    const kind = req.body?.kind === 'full_package' ? 'full_package' : 'topup';
    const projectId = sanitizeProjectId(req.body?.projectId);

    let packId = 'full_package';
    let label = FULL_PACKAGE_SPEC.label;
    let amountVnd = FULL_PACKAGE_SPEC.amountVnd;
    let creditsGranted = FULL_PACKAGE_SPEC.credits;

    if (kind === 'topup') {
      const customAmount = req.body?.customAmountVnd;
      if (customAmount !== undefined && customAmount !== null && customAmount !== '') {
        const parsed = Math.floor(Number(customAmount));
        if (!Number.isFinite(parsed) || parsed < CUSTOM_TOPUP_MIN_VND || parsed > CUSTOM_TOPUP_MAX_VND) {
          res.status(400).json({
            ok: false,
            error: `Số tiền nạp phải từ ${CUSTOM_TOPUP_MIN_VND.toLocaleString('vi-VN')}đ đến ${CUSTOM_TOPUP_MAX_VND.toLocaleString('vi-VN')}đ.`,
          });
          return;
        }
        const normalizedVnd = Math.floor(parsed / CREDIT_TO_VND) * CREDIT_TO_VND;
        const computedCredits = Math.floor(normalizedVnd / CREDIT_TO_VND);
        packId = `custom_${normalizedVnd}`;
        amountVnd = normalizedVnd;
        creditsGranted = computedCredits;
        label = `Nạp ${computedCredits.toLocaleString('vi-VN')} credit`;
      } else {
        const requestedId = String(req.body?.packId || 'pack_1000').trim();
        const pack = TOPUP_CATALOG[requestedId];
        if (!pack) {
          res.status(400).json({ ok: false, error: 'Gói nạp credit không hợp lệ.' });
          return;
        }
        packId = pack.id;
        label = pack.label;
        amountVnd = pack.amountVnd;
        creditsGranted = pack.credits;
      }
    } else if (hasProjectFullPackage(account, projectId)) {
      res.json({
        ok: true,
        alreadyActive: true,
        user: serializeUser(account),
      });
      return;
    }

    const shortCode = crypto.randomBytes(3).toString('hex').toUpperCase();
    const orderId = `ORD_${Date.now().toString(36).toUpperCase()}_${shortCode}`;
    const transferMemo = `AIARC ${kind === 'full_package' ? 'GOI' : 'NAP'} ${shortCode}`;
    const bankInfo = {
      bankCode: process.env.BANK_CODE || (IS_LIVE_PAYMENT_GATEWAY ? 'VIETQR' : 'DEMO-QR'),
      accountNo: process.env.BANK_ACCOUNT_NO || 'CHUA-KET-NOI-CONG-TT',
      accountName: process.env.BANK_ACCOUNT_NAME || 'AI ARCHITECT STUDIO',
    };
    const qrPayload = [
      'AIARCHITECT-QR',
      bankInfo.bankCode,
      bankInfo.accountNo,
      `AMT:${amountVnd}`,
      `MEMO:${transferMemo}`,
      `ORD:${orderId}`,
      IS_LIVE_PAYMENT_GATEWAY ? 'LIVE' : 'DEMO',
    ].join('|');

    const order: PaymentOrderRecord = {
      orderId,
      ownerEmail: account.email,
      projectId,
      kind,
      packId,
      label,
      amountVnd,
      creditsGranted,
      transferMemo,
      status: 'pending',
      demoMode: !IS_LIVE_PAYMENT_GATEWAY,
      applied: false,
      qrPayload,
      bankInfo,
      createdAt: new Date().toISOString(),
    };

    ledger.orders[orderId] = order;
    persistLedger();

    res.status(201).json({
      ok: true,
      order: serializeOrder(order),
      user: serializeUser(account),
    });
  });

  // ---- Check Payment Order Status (Owner-Verified) ----
  app.get('/api/billing/orders/:orderId/status', requireAuth, (req: AuthedRequest, res: Response) => {
    const account = req.authedAccount!;
    const orderId = String(req.params.orderId || '').trim();
    const order = ledger.orders[orderId];
    if (!order || order.ownerEmail !== account.email) {
      res.status(404).json({ ok: false, error: 'Không tìm thấy đơn thanh toán.' });
      return;
    }
    res.json({
      ok: true,
      order: serializeOrder(order),
      user: serializeUser(account),
    });
  });

  // ---- Explicit Demo-Mode Test Confirmation (Disabled Automatically in Live Gateway Mode) ----
  app.post('/api/billing/orders/:orderId/demo-confirm', requireAuth, (req: AuthedRequest, res: Response) => {
    if (IS_LIVE_PAYMENT_GATEWAY) {
      res.status(403).json({
        ok: false,
        error: 'Chế độ thử nghiệm đã tắt khi kết nối cổng thanh toán thật.',
      });
      return;
    }
    const account = req.authedAccount!;
    const orderId = String(req.params.orderId || '').trim();
    const order = ledger.orders[orderId];
    if (!order || order.ownerEmail !== account.email) {
      res.status(404).json({ ok: false, error: 'Không tìm thấy đơn thanh toán.' });
      return;
    }

    const updated = applyPaidOrder(order, 'demo') || account;
    res.json({
      ok: true,
      order: serializeOrder(order),
      user: serializeUser(updated),
    });
  });

  // ---- Live Payment Gateway Webhook (HMAC-SHA256 Verified + Deduplicated per Transaction) ----
  app.post('/api/billing/webhook', (req: Request, res: Response) => {
    if (!IS_LIVE_PAYMENT_GATEWAY || !process.env.PAYMENT_WEBHOOK_SECRET) {
      res.status(503).json({ ok: false, error: 'Cổng thanh toán chưa được cấu hình.' });
      return;
    }

    const signature = String(req.headers['x-webhook-signature'] || '');
    const expected = crypto
      .createHmac('sha256', process.env.PAYMENT_WEBHOOK_SECRET)
      .update(JSON.stringify(req.body || {}))
      .digest('hex');

    const sigBuf = Buffer.from(signature, 'utf8');
    const expBuf = Buffer.from(expected, 'utf8');
    if (sigBuf.length !== expBuf.length || !crypto.timingSafeEqual(sigBuf, expBuf)) {
      res.status(401).json({ ok: false, error: 'Chữ ký webhook không hợp lệ.' });
      return;
    }

    const orderId = String(req.body?.orderId || '').trim();
    const externalTxId = String(req.body?.transactionId || '').trim() || undefined;
    const paidAmount = Number(req.body?.amountVnd || 0);
    const order = ledger.orders[orderId];
    if (!order) {
      res.status(404).json({ ok: false, error: 'Order not found' });
      return;
    }
    if (paidAmount < order.amountVnd) {
      res.status(400).json({ ok: false, error: 'Số tiền thanh toán chưa đủ.' });
      return;
    }

    applyPaidOrder(order, 'webhook', externalTxId);
    res.json({ ok: true, orderId: order.orderId, status: order.status });
  });

  // ---- SePay / VietQR Production Webhook (API Key or HMAC Verified + Memo Matcher) ----
  app.post('/api/billing/sepay-webhook', (req: Request, res: Response) => {
    const sepayKey = String(process.env.SEPAY_WEBHOOK_API_KEY || '').trim();
    const hmacSecret = String(process.env.PAYMENT_WEBHOOK_SECRET || '').trim();
    if (!sepayKey && !hmacSecret) {
      res.status(503).json({ ok: false, error: 'SePay/VietQR webhook chưa được cấu hình.' });
      return;
    }

    let authed = false;
    if (sepayKey) {
      const authHdr = String(req.headers.authorization || '').trim();
      const expectedHdr = `Apikey ${sepayKey}`;
      const a = Buffer.from(authHdr, 'utf8');
      const b = Buffer.from(expectedHdr, 'utf8');
      if (a.length === b.length && crypto.timingSafeEqual(a, b)) {
        authed = true;
      }
    }
    if (!authed && hmacSecret) {
      const sig = String(req.headers['x-webhook-signature'] || '').trim();
      const exp = crypto.createHmac('sha256', hmacSecret).update(JSON.stringify(req.body || {})).digest('hex');
      const a = Buffer.from(sig, 'utf8');
      const b = Buffer.from(exp, 'utf8');
      if (a.length === b.length && crypto.timingSafeEqual(a, b)) {
        authed = true;
      }
    }
    if (!authed) {
      res.status(401).json({ ok: false, error: 'Xác thực SePay webhook không hợp lệ.' });
      return;
    }

    const content = String(
      req.body?.content || req.body?.description || req.body?.transferMemo || ''
    ).toUpperCase();
    const transferAmount = Number(req.body?.transferAmount ?? req.body?.amount ?? 0);
    const txId = String(
      req.body?.id ?? req.body?.referenceCode ?? req.body?.transactionId ?? ''
    ).trim();
    if (txId && ledger.processedTxIds[txId]) {
      res.json({ ok: true, orderId: ledger.processedTxIds[txId], applied: false, deduplicated: true });
      return;
    }

    const explicitOrderId = String(req.body?.orderId || '').trim();
    const order =
      (explicitOrderId ? ledger.orders[explicitOrderId] : null) ||
      Object.values(ledger.orders).find(
        (o) => o && o.transferMemo && content.includes(String(o.transferMemo).toUpperCase())
      ) ||
      null;

    if (!order) {
      res.status(404).json({ ok: false, error: 'Không tìm thấy đơn nạp khớp nội dung chuyển khoản.' });
      return;
    }
    if (transferAmount < order.amountVnd) {
      res.status(400).json({ ok: false, error: 'Số tiền chuyển khoản chưa đủ.' });
      return;
    }

    applyPaidOrder(order, 'webhook', txId || undefined);
    res.json({ ok: true, orderId: order.orderId, applied: true, status: order.status });
  });

  // ---- AI Architect Unified Workflow Routes (Backed by Sovereign Studio + OpenBIM) ----
  const autoSovereignMetaByParent = new Map<string, { ownerKey: string; payload: any }>();
  const autoSovereignJobByParent = new Map<string, any>();

  const ensureAutoSovereignForBuildJob = (job: any) => {
    const meta = job ? autoSovereignMetaByParent.get(job.jobId) : undefined;
    if (!job || job.cmd !== 'ui_upsert_project' || job.status !== 'done' || !meta) {
      return null;
    }
    const existing = autoSovereignJobByParent.get(job.jobId);
    if (existing) return existing;

    const pid = job.projectId || job.result?.projectId;
    const rev = job.rev || job.result?.rev || 'rev1';
    if (pid && meta?.ownerKey) {
      ensureCadFabricProjectOwnerRecord(meta.ownerKey, pid, meta.payload || {}, rev);
    }
    if (!pid || meta?.payload?.autoSovereign === false) {
      return null;
    }
    const projDir = resolveProjectDir(pid);
    if (!projDir) return null;

    const sovJob = cadfabricRpc.startAsyncJob(
      'gauntlet_run_full_pipeline',
      {
        project_dir: projDir,
        rev,
        mode: 'sovereign',
        image_provider: 'agy_cli',
        agy_model: 'auto',
        samples: 16,
        force_regen_refs: false,
      },
      {
        projectId: pid,
        rev,
        step: 'gauntlet_run_full_pipeline',
        timeoutMs: 5400000,
      }
    );
    autoSovereignJobByParent.set(job.jobId, sovJob);
    return sovJob;
  };

  app.post('/api/ai/architect/exterior-2d', async (req: Request, res: Response) => {
    try {
      const ownerKey = resolveProjectOwnerKey(req, res, { createGuestIfMissing: true })!;
      const payload = req.body || {};
      const requestedCfId = String(payload?.cadfabricProjectId || '').trim();
      if (requestedCfId && resolveProjectDir(requestedCfId) && !projectRepo.canAccessCadFabricProject(requestedCfId, ownerKey)) {
        res.status(403).json({ ok: false, error: 'Bạn không có quyền truy cập dự án này.' });
        return;
      }
      const result = await cadfabricRpc.call('ui_upsert_project', {
        projects_root: getRuntimeProjectsRootDir(),
        payload,
        build3d: false,
      });
      ensureCadFabricProjectOwnerRecord(ownerKey, result.projectId, payload, result.rev || 'rev1');
      const bundle = buildCadFabricPresentationBundle(result.projectId, result.rev || 'rev1');
      res.json({
        ok: true,
        projectId: result.projectId,
        rev: result.rev || 'rev1',
        houseTypeId: result.houseTypeId,
        imageUrl:
          payload?.exterior?.previewImageUrl ||
          payload?.previewImageUrl ||
          bundle?.project?.previewImageUrl ||
          bundle?.assets?.heroExterior ||
          null,
        templateId: payload?.templateId || payload?.selectedDesignTemplate?.templateId || null,
        summary: 'Đã đồng bộ phương án mặt tiền 2D với hệ thống kỹ thuật AI Architect.',
        bundle,
      });
    } catch (err) {
      res.status(400).json({
        ok: false,
        error: err instanceof Error ? err.message : 'Không thể khởi tạo phương án 2D.',
      });
    }
  });

  app.post('/api/ai/architect/exterior-3d', async (req: Request, res: Response) => {
    try {
      const ownerKey = resolveProjectOwnerKey(req, res, { createGuestIfMissing: true })!;
      const payload = req.body || {};
      const requestedCfId = String(payload?.cadfabricProjectId || '').trim();
      if (requestedCfId && resolveProjectDir(requestedCfId) && !projectRepo.canAccessCadFabricProject(requestedCfId, ownerKey)) {
        res.status(403).json({ ok: false, error: 'Bạn không có quyền truy cập dự án này.' });
        return;
      }
      const useAi = payload?.useAi !== false;
      if (payload?.async === true) {
        const job = cadfabricRpc.startAsyncJob(
          'ui_upsert_project',
          {
            projects_root: getRuntimeProjectsRootDir(),
            payload,
            build3d: true,
            useAi,
          },
          {
            rev: String(payload?.rev || 'rev1'),
            step: 'ai_build_3d',
            timeoutMs: 300000,
          }
        );
        autoSovereignMetaByParent.set(job.jobId, { ownerKey, payload });
        res.status(202).json({ ok: true, async: true, jobId: job.jobId, job });
        return;
      }

      const result = await cadfabricRpc.call(
        'ui_upsert_project',
        {
          projects_root: getRuntimeProjectsRootDir(),
          payload,
          build3d: true,
          useAi,
        },
        { timeoutMs: 300000 }
      );
      ensureCadFabricProjectOwnerRecord(ownerKey, result.projectId, payload, result.rev || 'rev1');
      const rev = result.rev || 'rev1';
      const bundle = buildCadFabricPresentationBundle(result.projectId, rev);
      let sovereignJob: any = null;
      if (payload?.autoSovereign !== false) {
        const projDir = resolveProjectDir(result.projectId);
        if (projDir) {
          sovereignJob = cadfabricRpc.startAsyncJob(
            'gauntlet_run_full_pipeline',
            {
              project_dir: projDir,
              rev,
              mode: 'sovereign',
              image_provider: 'agy_cli',
              agy_model: 'auto',
              samples: 16,
              force_regen_refs: false,
            },
            {
              projectId: result.projectId,
              rev,
              step: 'gauntlet_run_full_pipeline',
              timeoutMs: 5400000,
            }
          );
        }
      }
      res.json({
        ok: true,
        ready3D: true,
        projectId: result.projectId,
        rev,
        houseTypeId: result.houseTypeId,
        glbUrl: bundle?.assets?.glbUrl || null,
        aiSynthesis: sanitizePublicAiSynthesis(result.aiSynthesis) || bundle?.aiSynthesis || null,
        sovereignJobId: sovereignJob?.jobId || null,
        sovereignJob,
        bundle,
      });
    } catch (err) {
      res.status(400).json({
        ok: false,
        error: err instanceof Error ? err.message : 'Không thể dựng mô hình 3D trên AI Architect.',
      });
    }
  });

  app.post('/api/ai/architect/stages/:stageId/run', async (req: Request, res: Response) => {
    const stageId = Math.max(1, Math.min(10, Number(req.params.stageId || req.body?.stageId) || 1));
    const payload = req.body || {};
    try {
      const ownerKey = resolveProjectOwnerKey(req, res, { createGuestIfMissing: true })!;
      let projectId = String(payload.cadfabricProjectId || '').trim();
      let rev = String(payload.rev || 'rev1').trim() || 'rev1';
      let projectDir = projectId ? resolveProjectDir(projectId) : null;
      if (projectDir && !projectRepo.canAccessCadFabricProject(projectId, ownerKey)) {
        res.status(403).json({ ok: false, error: 'Bạn không có quyền truy cập dự án của tài khoản khác.' });
        return;
      }

      if (!projectDir) {
        const upserted = await cadfabricRpc.call(
          'ui_upsert_project',
          {
            projects_root: getRuntimeProjectsRootDir(),
            payload,
            build3d: stageId >= 2,
          },
          { timeoutMs: 90000 }
        );
        projectId = upserted.projectId;
        rev = upserted.rev || 'rev1';
        projectDir = upserted.projectDir || resolveProjectDir(projectId);
        ensureCadFabricProjectOwnerRecord(ownerKey, projectId, payload, rev);
      }

      if (!projectDir) {
        res.status(404).json({ ok: false, error: 'Không tìm thấy thư mục dự án AI Architect.' });
        return;
      }

      const stageResult = await cadfabricRpc.call(
        'ui_run_stage',
        {
          project_dir: projectDir,
          rev,
          stageId,
          payload,
        },
        { timeoutMs: 120000 }
      );
      const bundle = buildCadFabricPresentationBundle(projectId, rev);
      res.json({
        ok: true,
        stageId,
        projectId,
        rev,
        result: stageResult,
        bundle,
      });
    } catch (err) {
      res.status(400).json({
        ok: false,
        error: err instanceof Error ? err.message : `Không thể chạy Giai đoạn ${stageId} trên AI Architect.`,
      });
    }
  });

  app.post('/api/ai/architect/jobs', async (req: Request, res: Response) => {
    const payload = req.body || {};
    const stageId = Math.max(2, Math.min(10, Number(payload.stageId) || 2));
    try {
      const ownerKey = resolveProjectOwnerKey(req, res, { createGuestIfMissing: true })!;
      let projectId = String(payload.cadfabricProjectId || '').trim();
      let rev = String(payload.rev || 'rev1').trim() || 'rev1';
      let projectDir = projectId ? resolveProjectDir(projectId) : null;
      if (projectDir && !projectRepo.canAccessCadFabricProject(projectId, ownerKey)) {
        res.status(403).json({ ok: false, error: 'Bạn không có quyền truy cập dự án của tài khoản khác.' });
        return;
      }
      const promptText = String(payload.prompt || '').trim();

      if (!projectDir) {
        const upserted = await cadfabricRpc.call(
          'ui_upsert_project',
          {
            projects_root: getRuntimeProjectsRootDir(),
            payload,
            build3d: true,
          },
          { timeoutMs: 90000 }
        );
        projectId = upserted.projectId;
        rev = upserted.rev || 'rev1';
        projectDir = upserted.projectDir || resolveProjectDir(projectId);
        ensureCadFabricProjectOwnerRecord(ownerKey, projectId, payload, rev);
      } else if (promptText) {
        await cadfabricRpc.call(
          'chat_edit',
          {
            project_dir: projectDir,
            rev,
            message: promptText,
            stageId,
          },
          { timeoutMs: 90000 }
        );
      }

      if (projectDir && stageId >= 4) {
        await cadfabricRpc.call(
          'ui_run_stage',
          {
            project_dir: projectDir,
            rev,
            stageId,
            payload,
          },
          { timeoutMs: 120000 }
        );
      }

      const bundle = projectId ? buildCadFabricPresentationBundle(projectId, rev) : null;
      res.json({
        ok: true,
        mode: 'live',
        jobId: `cf_job_${Date.now().toString(36)}`,
        draftId: payload.draftId || null,
        projectId,
        rev,
        bundle,
      });
    } catch (err) {
      res.status(400).json({
        ok: false,
        error: err instanceof Error ? err.message : 'Không thể xử lý tác vụ thiết kế chuyên sâu.',
      });
    }
  });

  // ---- CadFabric Unified Backend Adapter Routes (Strict per-user ownership isolation) ----
  app.use('/api/cadfabric/projects/:projectId', (req: Request, res: Response, next: NextFunction) => {
    const projectId = String(req.params.projectId || '').trim();
    const ownerKey = resolveProjectOwnerKey(req, res);
    if (!projectRepo.canAccessCadFabricProject(projectId, ownerKey)) {
      res.status(403).json({ ok: false, error: 'Bạn không có quyền truy cập tài nguyên dự án của tài khoản khác.' });
      return;
    }
    next();
  });

  app.get('/api/cadfabric/projects', (req: Request, res: Response) => {
    const ownerKey = resolveProjectOwnerKey(req, res);
    const projects = discoverCadFabricProjects()
      .filter((p) => projectRepo.canAccessCadFabricProject(p.id, ownerKey))
      .map(({ dirPath: _dir, ...rest }) => rest);
    const preferred = projects[0] || null;
    res.json({
      ok: true,
      projects,
      defaultProjectId: preferred?.id || null,
    });
  });

  app.get('/api/cadfabric/projects/:projectId/bundle', (req: Request, res: Response) => {
    const projectId = String(req.params.projectId || '').trim();
    const rev = req.query.rev ? String(req.query.rev).trim() : undefined;
    const bundle = buildCadFabricPresentationBundle(projectId, rev);
    if (!bundle) {
      res.status(404).json({ ok: false, error: 'Không tìm thấy dự án AI Architect hoặc thiếu design_spec.json.' });
      return;
    }
    res.json(bundle);
  });

  app.get('/api/cadfabric/projects/:projectId/asset', (req: Request, res: Response) => {
    const projectId = String(req.params.projectId || '').trim();
    const relPath = String(req.query.path || '').trim();
    if (!relPath) {
      res.status(400).json({ ok: false, error: 'Thiếu tham số path.' });
      return;
    }
    const resolved = resolveProjectAssetPath(projectId, relPath);
    if (!resolved) {
      res.status(404).json({ ok: false, error: 'Không tìm thấy tệp tài nguyên hợp lệ.' });
      return;
    }
    res.setHeader('Content-Type', getMimeTypeForPath(resolved));
    res.setHeader('Cross-Origin-Resource-Policy', 'same-origin');
    res.setHeader('Cache-Control', 'private, max-age=3600');
    if (String(req.query.download || '') === '1') {
      const filename = path.basename(resolved).replace(/"/g, '');
      res.setHeader('Content-Disposition', `attachment; filename="${filename}"`);
    }
    res.sendFile(resolved);
  });

  app.get('/api/cadfabric/projects/:projectId/thumb', async (req: Request, res: Response) => {
    const projectId = String(req.params.projectId || '').trim();
    const relPath = String(req.query.path || '').trim();
    if (!relPath) {
      res.status(400).json({ ok: false, error: 'Thiếu tham số path.' });
      return;
    }
    const width = Number(req.query.w || 480);
    const thumb = await getOrCreateWebpThumb(projectId, relPath, width);
    if (!thumb) {
      res.status(404).json({ ok: false, error: 'Không tìm thấy ảnh hợp lệ.' });
      return;
    }
    res.setHeader('Content-Type', thumb.contentType);
    res.setHeader('Cross-Origin-Resource-Policy', 'same-origin');
    res.setHeader('Cache-Control', 'public, max-age=86400');
    res.sendFile(thumb.filePath);
  });

  app.post('/api/cadfabric/presenter-session', (req: Request, res: Response) => {
    const projectId = sanitizeProjectId(req.body?.projectId || 'nha-hang-banh-cuon-cao-bang-new');
    const email = 'presenter@cadfabric.local';
    const now = new Date().toISOString();
    const existing = ledger.accounts[email];
    const account: AccountRecord = existing || {
      email,
      phone: '0900000000',
      credits: 10000,
      signupBonusGranted: true,
      fullPackageActive: true,
      fullPackageProjects: {},
      chargedTasks: {},
      heldTasks: {},
      ledgerHistory: [],
      createdAt: now,
      updatedAt: now,
    };
    account.fullPackageActive = true;
    account.fullPackageProjects = {
      ...(account.fullPackageProjects || {}),
      [projectId]: {
        projectId,
        active: true,
        orderId: `CADFABRIC_SHOWCASE_${projectId}`,
        activatedAt: now,
      },
    };
    account.updatedAt = now;
    ledger.accounts[email] = account;

    const token = crypto.randomBytes(32).toString('hex');
    sessions.set(token, { email, expiresAt: Date.now() + SESSION_TTL_MS });
    persistLedger();
    persistSessions();
    appendCookie(res, 'aa_auth_token', token, Math.floor(SESSION_TTL_MS / 1000));

    res.json({
      ok: true,
      token,
      user: serializeUser(account),
    });
  });

  // ---- Workspace Project Repository & Data Management APIs (Strict per-user isolation) ----
  app.get('/api/projects', (req: Request, res: Response) => {
    const ownerKey = resolveProjectOwnerKey(req, res);
    const projects = ownerKey ? projectRepo.listProjects(ownerKey) : [];
    res.json({ ok: true, projects });
  });

  // Trash (soft delete, restorable for 7 days). Registered before /api/projects/:projectCode.
  app.get('/api/projects/trash', (req: Request, res: Response) => {
    const ownerKey = resolveProjectOwnerKey(req, res);
    res.json({ ok: true, retentionDays: TRASH_RETENTION_MS / 86400000, items: ownerKey ? projectRepo.listTrash(ownerKey) : [] });
  });

  app.post('/api/projects/trash/:trashId/restore', (req: Request, res: Response) => {
    const ownerKey = resolveProjectOwnerKey(req, res);
    try {
      if (!ownerKey) throw new Error('Không tìm thấy dự án trong Thùng rác.');
      const project = projectRepo.restoreProject(String(req.params.trashId || ''), ownerKey, getRuntimeProjectsRootDir());
      res.json({ ok: true, project });
    } catch (err) {
      res.status(409).json({ ok: false, error: err instanceof Error ? err.message : 'Không thể khôi phục dự án.' });
    }
  });

  app.post('/api/projects', (req: Request, res: Response) => {
    const ownerKey = resolveProjectOwnerKey(req, res, { createGuestIfMissing: true })!;
    try {
      const created = projectRepo.createProject(ownerKey, req.body || {});
      res.status(201).json({
        ok: true,
        project: created.meta,
        snapshot: created.snapshot,
      });
    } catch (err) {
      res.status(400).json({
        ok: false,
        error: err instanceof Error ? err.message : 'Không thể tạo dự án mới.',
      });
    }
  });

  app.get('/api/projects/:projectCode', (req: Request, res: Response) => {
    const ownerKey = resolveProjectOwnerKey(req, res);
    const found = ownerKey ? projectRepo.getProject(String(req.params.projectCode || ''), ownerKey) : null;
    if (!found) {
      res.status(404).json({ ok: false, error: 'Không tìm thấy dự án hoặc bạn không có quyền truy cập.' });
      return;
    }
    let bundle: ReturnType<typeof buildCadFabricPresentationBundle> | null = null;
    if (found.meta.cadfabricProjectId) {
      try {
        bundle = buildCadFabricPresentationBundle(
          found.meta.cadfabricProjectId,
          found.meta.activeRev || 'rev1'
        );
      } catch {
        bundle = null;
      }
    }
    res.json({
      ok: true,
      project: found.meta,
      snapshot: found.snapshot,
      bundle,
    });
  });

  app.put('/api/projects/:projectCode/state', (req: Request, res: Response) => {
    const ownerKey = resolveProjectOwnerKey(req, res, { createGuestIfMissing: true })!;
    const snapshot = req.body?.snapshot;
    if (!snapshot || typeof snapshot !== 'object') {
      res.status(400).json({ ok: false, error: 'Thiếu dữ liệu snapshot cần lưu.' });
      return;
    }
    try {
      const meta = projectRepo.upsertSnapshot(String(req.params.projectCode || ''), ownerKey, {
        meta: req.body?.meta && typeof req.body.meta === 'object' ? req.body.meta : undefined,
        snapshot,
      });
      res.json({ ok: true, project: meta });
    } catch (err) {
      res.status(403).json({
        ok: false,
        error: err instanceof Error ? err.message : 'Không thể lưu trạng thái dự án.',
      });
    }
  });

  app.post('/api/projects/:projectCode/duplicate', (req: Request, res: Response) => {
    const ownerKey = resolveProjectOwnerKey(req, res);
    try {
      const dup = projectRepo.duplicateProject(
        String(req.params.projectCode || ''),
        ownerKey,
        getRuntimeProjectsRootDir()
      );
      res.status(201).json({
        ok: true,
        project: dup.meta,
        snapshot: dup.snapshot,
      });
    } catch (err) {
      res.status(400).json({
        ok: false,
        error: err instanceof Error ? err.message : 'Không thể nhân bản dự án.',
      });
    }
  });

  app.post('/api/projects/:projectCode/revisions', async (req: Request, res: Response) => {
    const acc = getOptionalAuthedAccount(req);
    const ownerKey = resolveProjectOwnerKey(req, res);
    const code = String(req.params.projectCode || '').trim();
    const found = ownerKey ? projectRepo.getProject(code, ownerKey) : null;
    if (!found) {
      res.status(404).json({ ok: false, error: 'Không tìm thấy dự án hoặc bạn không có quyền tạo phiên bản.' });
      return;
    }
    const cfId = String(
      req.body?.cadfabricProjectId ||
        found.meta.cadfabricProjectId ||
        `aa-${code.toLowerCase().replace(/[^a-z0-9-]+/g, '-')}`
    ).trim();
    const projectDir = cfId ? resolveProjectDir(cfId) : null;
    if (!projectDir) {
      res.json({ ok: true, rev: null, bundle: null });
      return;
    }
    try {
      const sourceRev = String(req.body?.sourceRev || found.meta.activeRev || 'rev1').trim() || 'rev1';
      const label = String(req.body?.label || '').trim();
      const rpcRes = await cadfabricRpc.call('create_revision', {
        project_dir: projectDir,
        sourceRev,
        label,
        by: acc?.email || 'KTS Chủ trì',
      });
      const bundle = buildCadFabricPresentationBundle(cfId, rpcRes.rev);
      const updatedMeta = projectRepo.updateActiveRev(code, ownerKey, rpcRes.rev);
      res.json({
        ok: true,
        sourceRev: rpcRes.sourceRev,
        rev: rpcRes.rev,
        label: rpcRes.label,
        project: updatedMeta,
        bundle,
      });
    } catch (err) {
      res.status(400).json({
        ok: false,
        error: err instanceof Error ? err.message : 'Không thể tạo phiên bản BIM mới.',
      });
    }
  });

  app.delete('/api/projects/:projectCode', (req: Request, res: Response) => {
    const ownerKey = resolveProjectOwnerKey(req, res);
    try {
      const trashed = ownerKey
        ? projectRepo.deleteProject(
            String(req.params.projectCode || ''),
            ownerKey,
            getRuntimeProjectsRootDir()
          )
        : null;
      if (!trashed) {
        res.status(404).json({ ok: false, error: 'Không tìm thấy dự án để xóa.' });
        return;
      }
      res.json({ ok: true, trashed: true, trashId: trashed.trashId, restorableUntil: trashed.expiresAt });
    } catch (err) {
      res.status(403).json({
        ok: false,
        error: err instanceof Error ? err.message : 'Không thể xóa dự án.',
      });
    }
  });

  // ---- CadFabric V2 Two-Way Studio API Routes (Per-user ownership enforced) ----
  app.use('/api/cadfabric/v2/projects/:projectId', (req: Request, res: Response, next: NextFunction) => {
    const projectId = String(req.params.projectId || '').trim();
    const ownerKey = resolveProjectOwnerKey(req, res);
    if (!projectRepo.canAccessCadFabricProject(projectId, ownerKey)) {
      res.status(403).json({ ok: false, error: 'Bạn không có quyền truy cập mô hình của tài khoản khác.' });
      return;
    }
    next();
  });

  app.post('/api/cadfabric/v2/references/audit', async (req: Request, res: Response) => {
    try {
      const ownerKey = resolveProjectOwnerKey(req, res, { createGuestIfMissing: true })!;
      const body = req.body || {};
      const reqProjId = String(body.projectId || '').trim();
      let projectDir: string | null = null;
      if (reqProjId) {
        if (!projectRepo.canAccessCadFabricProject(reqProjId, ownerKey)) {
          res.status(403).json({ ok: false, error: 'Bạn không có quyền truy cập dự án này.' });
          return;
        }
        projectDir = resolveProjectDir(reqProjId);
      }
      const rpcRes = await cadfabricRpc.call(
        'audit_references',
        {
          ...(projectDir ? { project_dir: projectDir } : {}),
          rev: String(body.rev || 'rev1').trim(),
          landWidth: Number(body.landWidth || 8),
          landLength: Number(body.landLength || 8),
          floors: Number(body.floors || 1),
          reference_images: Array.isArray(body.referenceImages) ? body.referenceImages : [],
        },
        { timeoutMs: 120000 }
      );
      let suggestedAlternativeUrl: string | null = null;
      if (reqProjId && projectDir && rpcRes?.suggestedAlternativePath && typeof rpcRes.suggestedAlternativePath === 'string') {
        const prefix = projectDir.endsWith('/') ? projectDir : `${projectDir}/`;
        if (rpcRes.suggestedAlternativePath.startsWith(prefix)) {
          const rel = rpcRes.suggestedAlternativePath.slice(prefix.length);
          suggestedAlternativeUrl = `/api/cadfabric/projects/${encodeURIComponent(reqProjId)}/asset?path=${encodeURIComponent(rel)}`;
        }
      }
      res.json({
        ok: true,
        feasibilityReport: rpcRes?.feasibilityReport || { has_conflicts: false, contradictions: [] },
        suggestedAlternativeUrl,
      });
    } catch (err) {
      res.status(400).json({
        ok: false,
        error: err instanceof Error ? err.message : 'Không thể kiểm tra tính khả thi ảnh tham chiếu.',
      });
    }
  });

  app.post('/api/cadfabric/v2/references/consult-2d', async (req: Request, res: Response) => {
    try {
      const ownerKey = resolveProjectOwnerKey(req, res, { createGuestIfMissing: true })!;
      const body = req.body || {};
      const reqProjId = String(body.projectId || '').trim();
      let projectDir: string | null = null;
      if (reqProjId) {
        if (!projectRepo.canAccessCadFabricProject(reqProjId, ownerKey)) {
          res.status(403).json({ ok: false, error: 'Bạn không có quyền truy cập dự án này.' });
          return;
        }
        projectDir = resolveProjectDir(reqProjId);
      }
      const rpcRes = await cadfabricRpc.call(
        'consult_2d_concept',
        {
          ...(projectDir ? { project_dir: projectDir } : {}),
          rev: String(body.rev || 'rev1').trim(),
          landWidth: Number(body.landWidth || 8),
          landLength: Number(body.landLength || 8),
          floors: Number(body.floors || 1),
          prompt: String(body.prompt || ''),
          reference_images: Array.isArray(body.referenceImages) ? body.referenceImages : [],
          chat_history: Array.isArray(body.chatHistory) ? body.chatHistory : [],
          current_contract: body.currentContract || null,
          user_message: String(body.userMessage || ''),
          round_idx: Number(body.roundIdx || 1),
          generate_visual_2d: Boolean(body.generateVisual2d),
        },
        { timeoutMs: 180000 }
      );
      let plan2dAssetUrl: string | null = null;
      let plan2dThumbUrl: string | null = null;
      if (reqProjId && projectDir) {
        const roundNum = Math.max(1, Number(rpcRes?.round || body.roundIdx || 1));
        const candRels = [`inputs/concept_2d_plan_v${roundNum}.png`, 'inputs/concept_2d_plan_approved.png'];
        const foundRel = candRels.find((r) => fs.existsSync(path.join(projectDir, r)));
        if (foundRel) {
          const ts = Date.now();
          plan2dAssetUrl = `/api/cadfabric/projects/${encodeURIComponent(reqProjId)}/asset?path=${encodeURIComponent(foundRel)}&v=${ts}`;
          plan2dThumbUrl = `/api/cadfabric/projects/${encodeURIComponent(reqProjId)}/thumb?path=${encodeURIComponent(foundRel)}&w=640&v=${ts}`;
        }
      }
      res.json({
        ...rpcRes,
        ...(plan2dAssetUrl ? { plan2dAssetUrl, plan2dThumbUrl } : {}),
      });
    } catch (err) {
      res.status(400).json({
        ok: false,
        error: err instanceof Error ? err.message : 'Không thể trao đổi với Kiến trúc sư Tư vấn 2D.',
      });
    }
  });

  app.post('/api/cadfabric/v2/projects/:projectId/feasibility/decide', async (req: Request, res: Response) => {
    const projectId = String(req.params.projectId || '').trim();
    const projectDir = resolveProjectDir(projectId);
    if (!projectDir) {
      res.status(404).json({ ok: false, error: 'Không tìm thấy dự án AI Architect.' });
      return;
    }
    try {
      const rev = String(req.body?.rev || 'rev1').trim();
      const result = await cadfabricRpc.call('save_feasibility_decision', {
        project_dir: projectDir,
        rev,
        mode: String(req.body?.mode || 'approve_harmonized').trim(),
        user_notes: String(req.body?.userNotes || req.body?.user_notes || '').trim(),
        approved_spatial_contract: req.body?.approvedSpatialContract || null,
        plan2d_data_url: req.body?.plan2dDataUrl || null,
      });
      const bundle = buildCadFabricPresentationBundle(projectId, rev);
      res.json({ ok: true, decision: result?.decision || null, bundle });
    } catch (err) {
      res.status(400).json({
        ok: false,
        error: err instanceof Error ? err.message : 'Không thể lưu quyết định duyệt phương án.',
      });
    }
  });

  app.post('/api/cadfabric/v2/projects', async (req: Request, res: Response) => {
    try {
      const ownerKey = resolveProjectOwnerKey(req, res, { createGuestIfMissing: true })!;
      const result = await cadfabricRpc.call('create_project', {
        projects_root: getRuntimeProjectsRootDir(),
        payload: req.body || {},
      });
      if (req.body?.feasibilityDecision?.approved) {
        const pdir = resolveProjectDir(result.projectId);
        if (pdir) {
          await cadfabricRpc.call('save_feasibility_decision', {
            project_dir: pdir,
            rev: result.rev || 'rev1',
            mode: String(req.body.feasibilityDecision.mode || 'approve_harmonized'),
            user_notes: String(req.body.feasibilityDecision.userNotes || ''),
            approved_spatial_contract: req.body?.approvedSpatialContract || null,
            plan2d_data_url: req.body?.plan2dDataUrl || null,
          }).catch(() => {});
        }
      }
      ensureCadFabricProjectOwnerRecord(ownerKey, result.projectId, req.body || {}, result.rev || 'rev1');
      const bundle = buildCadFabricPresentationBundle(result.projectId, result.rev || 'rev1');
      res.status(201).json({
        ok: true,
        projectId: result.projectId,
        rev: result.rev || 'rev1',
        schemaStage: result.schema_stage || 'CONCEPT_SEED',
        bundle,
      });
    } catch (err) {
      res.status(400).json({
        ok: false,
        error: err instanceof Error ? err.message : 'Không thể khởi tạo dự án AI Architect.',
      });
    }
  });

  app.patch('/api/cadfabric/v2/projects/:projectId/spec/mutate', async (req: Request, res: Response) => {
    const projectId = String(req.params.projectId || '').trim();
    const projectDir = resolveProjectDir(projectId);
    if (!projectDir) {
      res.status(404).json({ ok: false, error: 'Không tìm thấy dự án AI Architect.' });
      return;
    }
    try {
      const rev = String(req.body?.rev || 'rev1').trim();
      const result = await cadfabricRpc.call('spec_mutate', {
        project_dir: projectDir,
        rev,
        operations: Array.isArray(req.body?.operations) ? req.body.operations : [],
        createRevision: Boolean(req.body?.createRevision),
        ackWarnings: req.body?.ackWarnings !== false,
        rebuildFastGlb: req.body?.rebuildFastGlb !== false,
        by: String(req.body?.by || ''),
      });
      const bundle = buildCadFabricPresentationBundle(projectId, result.rev || rev);
      res.json({
        ok: true,
        projectId,
        rev: result.rev || rev,
        diffSummary: result.diffSummary || [],
        diff: result.diff || {},
        bundle,
      });
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Không thể cập nhật thiết kế AI Architect.';
      if (msg.includes('đang bị khóa')) {
        res.json({
          ok: false,
          projectId,
          rev: String(req.body?.rev || 'rev1').trim(),
          lockedConflicts: [{ ids: [msg.replace(/^.*:\s*/, '')] }],
          error: msg,
        });
        return;
      }
      res.status(400).json({
        ok: false,
        error: msg,
      });
    }
  });

  app.post('/api/cadfabric/v2/projects/:projectId/budget/simulate', async (req: Request, res: Response) => {
    const projectId = String(req.params.projectId || '').trim();
    const projectDir = resolveProjectDir(projectId);
    if (!projectDir) {
      res.status(404).json({ ok: false, error: 'Không tìm thấy dự án AI Architect.' });
      return;
    }
    try {
      const rev = String(req.body?.rev || 'rev1').trim();
      const targetBudgetM = Number(req.body?.targetBudgetM || (Number(req.body?.targetVnd || 0) / 1_000_000) || 0);
      const result = await cadfabricRpc.call('budget_simulate', {
        project_dir: projectDir,
        rev,
        tierId: String(req.body?.tierId || 'standard'),
        targetBudgetM,
        autoFit: Boolean(req.body?.autoFit),
        apply: Boolean(req.body?.apply ?? req.body?.autoFit),
      });
      const bundle = buildCadFabricPresentationBundle(projectId, rev);
      res.json({
        ...result,
        bundle,
      });
    } catch (err) {
      res.status(400).json({
        ok: false,
        error: err instanceof Error ? err.message : 'Không thể tính khái toán AI Architect.',
      });
    }
  });

  app.put('/api/cadfabric/v2/projects/:projectId/floorplan', async (req: Request, res: Response) => {
    const projectId = String(req.params.projectId || '').trim();
    const projectDir = resolveProjectDir(projectId);
    if (!projectDir) {
      res.status(404).json({ ok: false, error: 'Không tìm thấy dự án AI Architect.' });
      return;
    }
    try {
      const rev = String(req.body?.rev || 'rev1').trim();
      const result = await cadfabricRpc.call('floorplan_sync', {
        project_dir: projectDir,
        rev,
        floorplan: req.body?.floorplan || {},
        freeze: req.body?.freeze !== false,
      });
      const bundle = buildCadFabricPresentationBundle(projectId, rev);
      res.json({ ...result, bundle });
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Không thể đồng bộ mặt bằng 2D AI Architect.';
      if (msg.includes('đang bị khóa')) {
        res.status(200).json({ ok: false, error: msg, lockedConflicts: [{ ids: [msg] }] });
        return;
      }
      res.status(400).json({ ok: false, error: msg });
    }
  });

  app.patch('/api/cadfabric/v2/projects/:projectId/bim-params', async (req: Request, res: Response) => {
    const projectId = String(req.params.projectId || '').trim();
    const projectDir = resolveProjectDir(projectId);
    if (!projectDir) {
      res.status(404).json({ ok: false, error: 'Không tìm thấy dự án AI Architect.' });
      return;
    }
    try {
      const rev = String(req.body?.rev || 'rev1').trim();
      const result = await cadfabricRpc.call('bim_params', {
        project_dir: projectDir,
        rev,
        params: req.body?.params || {},
        rebuildIfc: Boolean(req.body?.rebuildIfc),
      });
      const bundle = buildCadFabricPresentationBundle(projectId, rev);
      res.json({ ...result, bundle });
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Không thể cập nhật tham số BIM AI Architect.';
      if (msg.includes('đang bị khóa')) {
        res.status(200).json({ ok: false, error: msg, lockedConflicts: [{ ids: [msg] }] });
        return;
      }
      res.status(400).json({ ok: false, error: msg });
    }
  });

  app.post('/api/cadfabric/v2/projects/:projectId/interior/action', async (req: Request, res: Response) => {
    const projectId = String(req.params.projectId || '').trim();
    const projectDir = resolveProjectDir(projectId);
    if (!projectDir) {
      res.status(404).json({ ok: false, error: 'Không tìm thấy dự án AI Architect.' });
      return;
    }
    try {
      const rev = String(req.body?.rev || 'rev1').trim();
      const result = await cadfabricRpc.call('interior_action', {
        project_dir: projectDir,
        rev,
        fixtureId: req.body?.fixtureId,
        action: req.body?.action || 'move',
        viewId: req.body?.viewId || 'cf-int-f1',
        dxMm: Number(req.body?.dxMm || 0),
        dyMm: Number(req.body?.dyMm || 0),
        rotDelta: Number(req.body?.rotDelta || 15),
        newSku: req.body?.newSku || null,
        finishHex: req.body?.finishHex || null,
        posNorm: Array.isArray(req.body?.posNorm) ? req.body.posNorm : null,
      });
      const bundle = buildCadFabricPresentationBundle(projectId, rev);
      res.json({ ...result, bundle });
    } catch (err) {
      res.status(400).json({
        ok: false,
        error: err instanceof Error ? err.message : 'Không thể cập nhật nội thất AI Architect.',
      });
    }
  });

  app.post('/api/cadfabric/v2/projects/:projectId/interior/rerender', (req: Request, res: Response) => {
    const projectId = String(req.params.projectId || '').trim();
    const projectDir = resolveProjectDir(projectId);
    if (!projectDir) {
      res.status(404).json({ ok: false, error: 'Không tìm thấy dự án AI Architect.' });
      return;
    }
    const rev = String(req.body?.rev || 'rev1').trim();
    const job = cadfabricRpc.startAsyncJob(
      'interior_rerender_shot',
      {
        project_dir: projectDir,
        rev,
        shotPrefix: String(req.body?.shotPrefix || '05_'),
        samples: Number(req.body?.samples || 48),
      },
      { projectId, rev, step: 'interior_rerender_shot' }
    );
    res.status(202).json({ ok: true, jobId: job.jobId, job });
  });

  app.post('/api/cadfabric/v2/projects/:projectId/archviz/render', (req: Request, res: Response) => {
    const projectId = String(req.params.projectId || '').trim();
    const projectDir = resolveProjectDir(projectId);
    if (!projectDir) {
      res.status(404).json({ ok: false, error: 'Không tìm thấy dự án AI Architect.' });
      return;
    }
    const rev = String(req.body?.rev || 'rev1').trim();
    const job = cadfabricRpc.startAsyncJob(
      'gauntlet_run_full_pipeline',
      {
        project_dir: projectDir,
        rev,
        mode: 'sovereign',
        image_provider: 'agy_cli',
        agy_model: isAdminRequest(req) ? String(req.body?.agyModel || 'auto') : 'auto',
        samples: Number(req.body?.samples || 16),
      },
      { projectId, rev, step: 'gauntlet_run_full_pipeline', timeoutMs: 5400000 }
    );
    res.status(202).json({ ok: true, jobId: job.jobId, job });
  });

  app.get('/api/cadfabric/v2/admin/gauntlet-settings', requireAdmin, async (_req: Request, res: Response) => {
    try {
      const ov = await cadfabricRpc.call('admin_get_overview', {});
      const renderCfg = ov?.config?.roles?.render || {};
      const gmr = Number(renderCfg.gauntletMaxRounds ?? 3);
      res.json({
        ok: true,
        gauntletMaxRounds: Math.max(1, Math.min(25, Math.round(gmr || 3))),
        sovereignModel: String(renderCfg.sovereignModel || 'auto'),
        sovereignCriticModel: String(renderCfg.sovereignCriticModel || 'auto'),
        availableModels: Array.isArray(ov?.sovereign_models) ? ov.sovereign_models.map(String) : ['auto'],
      });
    } catch (err) {
      res.status(500).json({ ok: false, error: err instanceof Error ? err.message : 'Không đọc được cấu hình Gauntlet.' });
    }
  });

  app.patch('/api/cadfabric/v2/admin/gauntlet-settings', requireAdmin, async (req: Request, res: Response) => {
    const rawRounds = Number(req.body?.gauntletMaxRounds ?? req.body?.maxRounds ?? 3);
    const clamped = Math.max(1, Math.min(25, Math.round(Number.isFinite(rawRounds) ? rawRounds : 3)));
    const renderPatch: Record<string, unknown> = { gauntletMaxRounds: clamped };
    if (typeof req.body?.sovereignModel === 'string' && req.body.sovereignModel.trim()) {
      renderPatch.sovereignModel = req.body.sovereignModel.trim();
    }
    if (typeof req.body?.sovereignCriticModel === 'string' && req.body.sovereignCriticModel.trim()) {
      renderPatch.sovereignCriticModel = req.body.sovereignCriticModel.trim();
    }
    try {
      const saved = await cadfabricRpc.call('admin_save_config', {
        patch: { roles: { render: renderPatch } },
      });
      const outRender = saved?.config?.roles?.render || {};
      const outRounds = Number(outRender.gauntletMaxRounds ?? clamped);
      res.json({
        ok: true,
        gauntletMaxRounds: outRounds,
        sovereignModel: String(outRender.sovereignModel || renderPatch.sovereignModel || 'auto'),
        sovereignCriticModel: String(outRender.sovereignCriticModel || renderPatch.sovereignCriticModel || 'auto'),
      });
    } catch (err) {
      res.status(500).json({ ok: false, error: err instanceof Error ? err.message : 'Không lưu được cấu hình Gauntlet.' });
    }
  });

  // Operator-only: backend timing telemetry lives on the admin dashboard, never in the client UI.
  // The page itself holds no data; it asks for AA_ADMIN_TOKEN when the API answers 403.
  app.get('/admin', (_req: Request, res: Response) => {
    res.setHeader('Cache-Control', 'no-store');
    res.type('html').send(ADMIN_DASHBOARD_HTML);
  });

  app.get('/api/cadfabric/v2/admin/telemetry', requireAdmin, (req: Request, res: Response) => {
    const projectId = typeof req.query.projectId === 'string' ? req.query.projectId.trim() : '';
    const rev = typeof req.query.rev === 'string' && req.query.rev.trim() ? req.query.rev.trim() : 'rev1';
    const rawLimit = Number(req.query.limit ?? 25);
    const limit = Math.max(1, Math.min(100, Math.round(Number.isFinite(rawLimit) ? rawLimit : 25)));
    const summary = cadfabricRpc.getTelemetrySummary({ projectId: projectId || undefined, limit });

    let projectSovereignTimings: Record<string, any> | null = null;
    if (projectId) {
      const pDir = resolveProjectDir(projectId);
      if (pDir) {
        const readJsonOpt = (p: string) => {
          try {
            return fs.existsSync(p) ? JSON.parse(fs.readFileSync(p, 'utf-8')) : null;
          } catch {
            return null;
          }
        };
        const revPath = path.join(pDir, 'revisions', rev);
        const sov = readJsonOpt(path.join(revPath, 'sovereign_studio', 'sovereign_metrics.json'));
        const glt = readJsonOpt(path.join(revPath, 'gauntlet', 'gauntlet_summary.json'));
        if (sov || glt) {
          projectSovereignTimings = {
            projectId,
            rev,
            mode: sov?.mode ?? glt?.mode ?? null,
            totalWallS: sov?.total_wall_s ?? glt?.elapsed_s ?? null,
            totalWallMin:
              sov?.total_wall_min ??
              (glt?.elapsed_s != null ? Number((Number(glt.elapsed_s) / 60).toFixed(2)) : null),
            finalRenderS: sov?.final_render_s ?? null,
            roundsExecuted: sov?.rounds_executed ?? null,
            bestRound: sov?.best_round ?? null,
            bestScore: sov?.best_score ?? glt?.critic_score_100 ?? null,
            roundTimings: Array.isArray(sov?.rounds)
              ? sov.rounds.map((r: any) => ({
                  round: r.round,
                  label: r.label,
                  renderS: r.render_s ?? null,
                  agentS: r.agent_s ?? null,
                  criticS: r.critic_s ?? null,
                  score: r.visual_score_100 ?? null,
                }))
              : [],
          };
        }
      }
    }

    res.json({
      ok: true,
      generatedAt: new Date().toISOString(),
      ...summary,
      projectSovereignTimings,
    });
  });

  app.post('/api/cadfabric/v2/projects/:projectId/gauntlet/run', (req: Request, res: Response) => {
    const projectId = String(req.params.projectId || '').trim();
    const projectDir = resolveProjectDir(projectId);
    if (!projectDir) {
      res.status(404).json({ ok: false, error: 'Không tìm thấy dự án AI Architect.' });
      return;
    }
    const rev = String(req.body?.rev || 'rev1').trim();
    // Rounds and model are admin settings (/admin); 'auto' / undefined make the backend read them.
    const adminCaller = isAdminRequest(req);
    const maxRoundsRaw = adminCaller ? (req.body?.maxRounds ?? req.body?.max_rounds) : undefined;
    const mode = 'sovereign';
    const timeoutMs = 5400000;
    const job = cadfabricRpc.startAsyncJob(
      'gauntlet_run_full_pipeline',
      {
        project_dir: projectDir,
        rev,
        mode,
        image_provider: String(req.body?.imageProvider || req.body?.image_provider || 'agy_cli'),
        agy_model: adminCaller ? String(req.body?.agyModel || req.body?.agy_model || 'auto') : 'auto',
        samples: Number(req.body?.samples || 16),
        max_rounds: maxRoundsRaw != null ? Math.max(1, Math.min(25, Number(maxRoundsRaw) || 3)) : undefined,
        force_regen_refs: Boolean(req.body?.forceRegenRefs ?? req.body?.force_regen_refs ?? false),
      },
      { projectId, rev, step: 'gauntlet_run_full_pipeline', timeoutMs }
    );
    res.status(202).json({ ok: true, jobId: job.jobId, job });
  });

  app.patch('/api/cadfabric/v2/projects/:projectId/structure', async (req: Request, res: Response) => {
    const projectId = String(req.params.projectId || '').trim();
    const projectDir = resolveProjectDir(projectId);
    if (!projectDir) {
      res.status(404).json({ ok: false, error: 'Không tìm thấy dự án AI Architect.' });
      return;
    }
    try {
      const rev = String(req.body?.rev || 'rev1').trim();
      const result = await cadfabricRpc.call('structure_sync', {
        project_dir: projectDir,
        rev,
        foundationType: req.body?.foundationType || '',
        concreteGrade: req.body?.concreteGrade || '',
        steelGrade: req.body?.steelGrade || '',
      });
      const bundle = buildCadFabricPresentationBundle(projectId, rev);
      res.json({ ...result, bundle });
    } catch (err) {
      res.status(400).json({
        ok: false,
        error: err instanceof Error ? err.message : 'Không thể kiểm định kết cấu TCVN.',
      });
    }
  });

  app.post('/api/cadfabric/v2/projects/:projectId/mep/clash-check', async (req: Request, res: Response) => {
    const projectId = String(req.params.projectId || '').trim();
    const projectDir = resolveProjectDir(projectId);
    if (!projectDir) {
      res.status(404).json({ ok: false, error: 'Không tìm thấy dự án AI Architect.' });
      return;
    }
    try {
      const rev = String(req.body?.rev || 'rev1').trim();
      const result = await cadfabricRpc.call('clash_check', {
        project_dir: projectDir,
        rev,
        force: req.body?.force !== false,
      });
      const bundle = buildCadFabricPresentationBundle(projectId, rev);
      res.json({ ...result, bundle });
    } catch (err) {
      res.status(400).json({
        ok: false,
        error: err instanceof Error ? err.message : 'Không thể kiểm tra xung đột MEP 3D.',
      });
    }
  });

  app.post('/api/cadfabric/v2/projects/:projectId/mep/clash-resolve', async (req: Request, res: Response) => {
    const projectId = String(req.params.projectId || '').trim();
    const projectDir = resolveProjectDir(projectId);
    if (!projectDir) {
      res.status(404).json({ ok: false, error: 'Không tìm thấy dự án AI Architect.' });
      return;
    }
    try {
      const rev = String(req.body?.rev || 'rev1').trim();
      const result = await cadfabricRpc.call(
        'clash_resolve',
        {
          project_dir: projectDir,
          rev,
          clashIds: Array.isArray(req.body?.clashIds) ? req.body.clashIds : null,
        },
        { timeoutMs: 90000 }
      );
      const bundle = buildCadFabricPresentationBundle(projectId, rev);
      res.json({ ...result, bundle });
    } catch (err) {
      res.status(400).json({
        ok: false,
        error: err instanceof Error ? err.message : 'Không thể tự động xử lý xung đột MEP.',
      });
    }
  });

  app.post('/api/cadfabric/v2/projects/:projectId/boq/optimize', async (req: Request, res: Response) => {
    const projectId = String(req.params.projectId || '').trim();
    const projectDir = resolveProjectDir(projectId);
    if (!projectDir) {
      res.status(404).json({ ok: false, error: 'Không tìm thấy dự án AI Architect.' });
      return;
    }
    try {
      const rev = String(req.body?.rev || 'rev1').trim();
      const result = await cadfabricRpc.call('boq_optimize', {
        project_dir: projectDir,
        rev,
        tierId: String(req.body?.tierId || 'saving'),
      });
      const bundle = buildCadFabricPresentationBundle(projectId, rev);
      res.json({ ...result, bundle });
    } catch (err) {
      res.status(400).json({
        ok: false,
        error: err instanceof Error ? err.message : 'Không thể tối ưu BOQ AI Architect.',
      });
    }
  });

  app.post('/api/cadfabric/v2/projects/:projectId/approvals', async (req: Request, res: Response) => {
    const projectId = String(req.params.projectId || '').trim();
    const projectDir = resolveProjectDir(projectId);
    if (!projectDir) {
      res.status(404).json({ ok: false, error: 'Không tìm thấy dự án AI Architect.' });
      return;
    }
    try {
      const rev = String(req.body?.rev || 'rev1').trim();
      const result = await cadfabricRpc.call('record_approval', {
        project_dir: projectDir,
        rev,
        role: String(req.body?.role || 'architect'),
        approverName: String(req.body?.approverName || ''),
        licenseId: String(req.body?.licenseId || ''),
        note: String(req.body?.note || ''),
      });
      const bundle = buildCadFabricPresentationBundle(projectId, rev);
      res.json({ ...result, bundle });
    } catch (err) {
      res.status(400).json({
        ok: false,
        error: err instanceof Error ? err.message : 'Không thể ghi nhận phê duyệt kỹ sư.',
      });
    }
  });

  app.post('/api/cadfabric/v2/projects/:projectId/sync', async (req: Request, res: Response) => {
    const projectId = String(req.params.projectId || '').trim();
    const projectDir = resolveProjectDir(projectId);
    if (!projectDir) {
      res.status(404).json({ ok: false, error: 'Không tìm thấy dự án AI Architect.' });
      return;
    }
    try {
      const rev = String(req.body?.rev || 'rev1').trim();
      const staleStages = Array.isArray(req.body?.staleStages) ? req.body.staleStages : [];
      const uiPayload =
        req.body?.uiPayload && typeof req.body.uiPayload === 'object' ? req.body.uiPayload : null;
      const result = await cadfabricRpc.call(
        'sync_all_stages',
        { project_dir: projectDir, rev, staleStages, uiPayload },
        { timeoutMs: 90000 }
      );
      const bundle = buildCadFabricPresentationBundle(projectId, rev);
      const uiCode = String(uiPayload?.projectCode || bundle?.project?.projectCode || '').trim();
      if (uiCode && bundle) {
        const acc = getOptionalAuthedAccount(req);
        const existingRec = projectRepo.getProject(uiCode, acc?.email || null);
        if (existingRec) {
          const boqM = Number(bundle.budget?.detailedBoqM || 0);
          const budgetLbl = boqM > 0 ? `${(boqM / 1000).toFixed(2).replace('.', ',')} tỷ đ` : undefined;
          const nextSnap = {
            ...existingRec.snapshot,
            projectTitle: uiPayload?.projectTitle || bundle.project.name || existingRec.meta.projectTitle,
            requirements: uiPayload?.requirements || existingRec.snapshot.requirements,
          };
          const nonRoofCount = (bundle.cadModel?.storeys || []).filter((s: any) => !s.isRoof).length;
          projectRepo.upsertSnapshot(uiCode, acc?.email || null, {
            meta: {
              projectTitle: nextSnap.projectTitle,
              ...(budgetLbl ? { estimatedBudgetLabel: budgetLbl } : {}),
              floors: nonRoofCount || existingRec.meta.floors,
              landWidth: bundle.cadModel?.site?.widthM || existingRec.meta.landWidth,
              landLength: bundle.cadModel?.site?.depthM || existingRec.meta.landLength,
              activeRev: rev,
            },
            snapshot: nextSnap,
          });
        }
      }
      res.json({ ...result, bundle });
    } catch (err) {
      res.status(400).json({
        ok: false,
        error: err instanceof Error ? err.message : 'Không thể đồng bộ toàn bộ giai đoạn AI Architect.',
      });
    }
  });

  app.post('/api/cadfabric/v2/projects/:projectId/handover/audit', async (req: Request, res: Response) => {
    const ownerKey = resolveProjectOwnerKey(req, res, { createGuestIfMissing: true })!;
    const projectId = String(req.params.projectId || '').trim();
    if (!projectRepo.canAccessCadFabricProject(projectId, ownerKey)) {
      res.status(403).json({ ok: false, error: 'Bạn không có quyền truy cập dự án này.' });
      return;
    }
    const projectDir = resolveProjectDir(projectId);
    if (!projectDir) {
      res.status(404).json({ ok: false, error: 'Không tìm thấy dự án AI Architect.' });
      return;
    }
    try {
      const rev = String(req.body?.rev || 'rev1').trim();
      const audit = await cadfabricRpc.call(
        'audit_construction_readiness',
        { project_dir: projectDir, rev, write_reports: true },
        { timeoutMs: 120000 }
      );
      const bundle = buildCadFabricPresentationBundle(projectId, rev);
      res.json({ ok: true, audit, bundle });
    } catch (err) {
      res.status(400).json({
        ok: false,
        error: err instanceof Error ? err.message : 'Không thể chạy Role 7 thẩm tra hồ sơ thi công.',
      });
    }
  });

  app.post('/api/cadfabric/v2/projects/:projectId/handover/autofix', async (req: Request, res: Response) => {
    const ownerKey = resolveProjectOwnerKey(req, res, { createGuestIfMissing: true })!;
    const projectId = String(req.params.projectId || '').trim();
    if (!projectRepo.canAccessCadFabricProject(projectId, ownerKey)) {
      res.status(403).json({ ok: false, error: 'Bạn không có quyền truy cập dự án này.' });
      return;
    }
    const projectDir = resolveProjectDir(projectId);
    if (!projectDir) {
      res.status(404).json({ ok: false, error: 'Không tìm thấy dự án AI Architect.' });
      return;
    }
    try {
      const rev = String(req.body?.rev || 'rev1').trim();
      const result = await cadfabricRpc.call(
        'autofix_handover_blockers',
        { project_dir: projectDir, rev, rebuild_zip: req.body?.rebuildZip !== false },
        { timeoutMs: 240000 }
      );
      const bundle = buildCadFabricPresentationBundle(projectId, rev);
      res.json({ ok: true, result, audit: result?.audit || null, bundle });
    } catch (err) {
      res.status(400).json({
        ok: false,
        error: err instanceof Error ? err.message : 'Không thể tự động đồng bộ & vá lỗi hồ sơ bàn giao.',
      });
    }
  });

  app.post('/api/cadfabric/v2/projects/:projectId/video/export', async (req: Request, res: Response) => {
    const ownerKey = resolveProjectOwnerKey(req, res, { createGuestIfMissing: true })!;
    const projectId = String(req.params.projectId || '').trim();
    if (!projectRepo.canAccessCadFabricProject(projectId, ownerKey)) {
      res.status(403).json({ ok: false, error: 'Bạn không có quyền truy cập dự án này.' });
      return;
    }
    const projectDir = resolveProjectDir(projectId);
    if (!projectDir) {
      res.status(404).json({ ok: false, error: 'Không tìm thấy dự án AI Architect.' });
      return;
    }
    try {
      const rev = String(req.body?.rev || 'rev1').trim();
      const videoMode = String(req.body?.videoMode || 'slideshow').trim().toLowerCase();
      const isTurntable = videoMode === 'hero_arc' || videoMode === 'orbit_360' || videoMode === 'turntable';
      const video = isTurntable
        ? await cadfabricRpc.call(
            'export_3d_turntable_video',
            {
              project_dir: projectDir,
              rev,
              mode: videoMode === 'orbit_360' ? 'orbit_360' : 'hero_arc',
              frames: Number(req.body?.frames || 30),
              fps: Number(req.body?.fps || 24),
              samples: Number(req.body?.samples || 12),
              width: Number(req.body?.width || 960),
              height: Number(req.body?.height || 540),
              lighting: String(req.body?.lighting || 'auto'),
            },
            { timeoutMs: 420000 }
          )
        : await cadfabricRpc.call(
            'export_showcase_video',
            {
              project_dir: projectDir,
              rev,
              fps: Number(req.body?.fps || 30),
              seconds_per_slide: Number(req.body?.secondsPerSlide || 3.0),
              width: Number(req.body?.width || 1280),
              height: Number(req.body?.height || 720),
            },
            { timeoutMs: 240000 }
          );
      const bundle = buildCadFabricPresentationBundle(projectId, rev);
      res.json({ ok: true, video, bundle });
    } catch (err) {
      res.status(400).json({
        ok: false,
        error: err instanceof Error ? err.message : 'Không thể xuất video trình diễn kiến trúc.',
      });
    }
  });

  app.post('/api/cadfabric/v2/projects/:projectId/boq/pricebook', async (req: Request, res: Response) => {
    const ownerKey = resolveProjectOwnerKey(req, res, { createGuestIfMissing: true })!;
    const projectId = String(req.params.projectId || '').trim();
    if (!projectRepo.canAccessCadFabricProject(projectId, ownerKey)) {
      res.status(403).json({ ok: false, error: 'Bạn không có quyền truy cập dự án này.' });
      return;
    }
    const projectDir = resolveProjectDir(projectId);
    if (!projectDir) {
      res.status(404).json({ ok: false, error: 'Không tìm thấy dự án AI Architect.' });
      return;
    }
    try {
      const rev = String(req.body?.rev || 'rev1').trim();
      const result = await cadfabricRpc.call(
        'apply_project_pricebook',
        {
          project_dir: projectDir,
          rev,
          preset_id: req.body?.presetId ?? req.body?.preset_id ?? null,
          source_id: req.body?.sourceId ?? req.body?.source_id ?? null,
          effective_from: req.body?.effectiveFrom ?? req.body?.effective_from ?? null,
          effective_to: req.body?.effectiveTo ?? req.body?.effective_to ?? null,
          vat_included: Boolean(req.body?.vatIncluded ?? req.body?.vat_included ?? false),
          status: req.body?.status ?? null,
          regional_multiplier:
            req.body?.regionalMultiplier != null ? Number(req.body.regionalMultiplier) : undefined,
          csv_text: req.body?.csvText ?? req.body?.csv_text ?? null,
          custom_rates: req.body?.customRates ?? req.body?.custom_rates ?? null,
        },
        { timeoutMs: 120000 }
      );
      const bundle = buildCadFabricPresentationBundle(projectId, rev);
      res.json({ ok: true, pricebook: result, bundle });
    } catch (err) {
      res.status(400).json({
        ok: false,
        error: err instanceof Error ? err.message : 'Không thể áp dụng bảng đơn giá cho dự toán BOQ.',
      });
    }
  });

  app.get('/api/cadfabric/v2/projects/:projectId/boq/pricebook-template.csv', async (req: Request, res: Response) => {
    const ownerKey = resolveProjectOwnerKey(req, res, { createGuestIfMissing: true })!;
    const projectId = String(req.params.projectId || '').trim();
    if (!projectRepo.canAccessCadFabricProject(projectId, ownerKey)) {
      res.status(403).json({ ok: false, error: 'Bạn không có quyền truy cập dự án này.' });
      return;
    }
    const projectDir = resolveProjectDir(projectId);
    if (!projectDir) {
      res.status(404).json({ ok: false, error: 'Không tìm thấy dự án AI Architect.' });
      return;
    }
    try {
      const rev = String(req.query.rev || 'rev1').trim();
      const tpl = await cadfabricRpc.call(
        'get_pricebook_template',
        { project_dir: projectDir, rev },
        { timeoutMs: 30000 }
      );
      res.setHeader('Content-Type', 'text/csv; charset=utf-8');
      res.setHeader('Content-Disposition', `attachment; filename="Mau_Don_Gia_${projectId}.csv"`);
      res.send('\ufeff' + String(tpl?.csv_text || 'work_code,description,unit,current_price_vnd,custom_price_vnd\n'));
    } catch (err) {
      res.status(400).json({
        ok: false,
        error: err instanceof Error ? err.message : 'Không thể tạo mẫu CSV đơn giá.',
      });
    }
  });

  app.get('/api/cadfabric/v2/projects/:projectId/package.zip', async (req: Request, res: Response) => {
    const projectId = String(req.params.projectId || '').trim();
    const projectDir = resolveProjectDir(projectId);
    if (!projectDir) {
      res.status(404).json({ ok: false, error: 'Không tìm thấy dự án AI Architect.' });
      return;
    }
    try {
      const rev = String(req.query.rev || 'rev1').trim();
      const result = await cadfabricRpc.call(
        'package_zip',
        { project_dir: projectDir, rev },
        { timeoutMs: 120000 }
      );
      if (!result?.zip_path || !fs.existsSync(result.zip_path)) {
        res.status(404).json({ ok: false, error: 'Chưa tạo được gói ZIP hồ sơ bàn giao.' });
        return;
      }
      res.download(result.zip_path, path.basename(result.zip_path));
    } catch (err) {
      res.status(400).json({
        ok: false,
        error: err instanceof Error ? err.message : 'Không thể đóng gói ZIP AI Architect.',
      });
    }
  });

  app.get('/api/cadfabric/v2/projects/:projectId/revisions', async (req: Request, res: Response) => {
    const projectId = String(req.params.projectId || '').trim();
    const projectDir = resolveProjectDir(projectId);
    if (!projectDir) {
      res.status(404).json({ ok: false, error: 'Không tìm thấy dự án AI Architect.' });
      return;
    }
    try {
      const result = await cadfabricRpc.call('list_revisions', { project_dir: projectDir });
      res.json(result);
    } catch (err) {
      res.status(400).json({
        ok: false,
        error: err instanceof Error ? err.message : 'Không thể tải danh sách phiên bản.',
      });
    }
  });

  app.get('/api/cadfabric/v2/projects/:projectId/revisions/compare', async (req: Request, res: Response) => {
    const projectId = String(req.params.projectId || '').trim();
    const projectDir = resolveProjectDir(projectId);
    if (!projectDir) {
      res.status(404).json({ ok: false, error: 'Không tìm thấy dự án AI Architect.' });
      return;
    }
    try {
      const revA = String(req.query.a || 'rev1').trim();
      const revB = String(req.query.b || 'rev2').trim();
      const result = await cadfabricRpc.call('compare_revisions', {
        project_dir: projectDir,
        revA,
        revB,
      });
      res.json(result);
    } catch (err) {
      res.status(400).json({
        ok: false,
        error: err instanceof Error ? err.message : 'Không thể so sánh 2 phiên bản.',
      });
    }
  });

  app.get('/api/cadfabric/v2/projects/:projectId/locks', async (req: Request, res: Response) => {
    const projectId = String(req.params.projectId || '').trim();
    const projectDir = resolveProjectDir(projectId);
    if (!projectDir) {
      res.status(404).json({ ok: false, error: 'Không tìm thấy dự án AI Architect.' });
      return;
    }
    try {
      const result = await cadfabricRpc.call('get_locks', { project_dir: projectDir });
      res.json(result);
    } catch (err) {
      res.status(400).json({
        ok: false,
        error: err instanceof Error ? err.message : 'Không thể đọc danh sách khóa phần tử.',
      });
    }
  });

  app.post('/api/cadfabric/v2/projects/:projectId/locks', async (req: Request, res: Response) => {
    const projectId = String(req.params.projectId || '').trim();
    const projectDir = resolveProjectDir(projectId);
    if (!projectDir) {
      res.status(404).json({ ok: false, error: 'Không tìm thấy dự án AI Architect.' });
      return;
    }
    try {
      const rev = String(req.body?.rev || 'rev1').trim();
      const result = await cadfabricRpc.call('set_lock', {
        project_dir: projectDir,
        elementId: String(req.body?.elementId || ''),
        locked: req.body?.unlock === true ? false : req.body?.locked !== false,
        by: String(req.body?.by || 'KTS Chủ trì'),
        reason: String(req.body?.reason || ''),
      });
      const bundle = buildCadFabricPresentationBundle(projectId, rev);
      res.json({ ...result, bundle });
    } catch (err) {
      res.status(400).json({
        ok: false,
        error: err instanceof Error ? err.message : 'Không thể cập nhật khóa phần tử.',
      });
    }
  });

  app.get('/api/cadfabric/v2/bim-cad/tools', async (_req: Request, res: Response) => {
    try {
      const result = await cadfabricRpc.call('bim_cad_tools_list', {});
      res.json(result);
    } catch (err) {
      res.status(500).json({
        ok: false,
        error: err instanceof Error ? err.message : 'Không thể tải danh sách công cụ BIM-CAD.',
      });
    }
  });

  app.post('/api/cadfabric/v2/projects/:projectId/bim-cad/preview', async (req: Request, res: Response) => {
    const projectId = String(req.params.projectId || '').trim();
    const projectDir = resolveProjectDir(projectId);
    if (!projectDir) {
      res.status(404).json({ ok: false, error: 'Không tìm thấy dự án AI Architect.' });
      return;
    }
    try {
      const rev = String(req.body?.rev || 'rev1').trim();
      const result = await cadfabricRpc.call('bim_cad_preview', {
        project_dir: projectDir,
        rev,
        prompt: req.body?.prompt != null ? String(req.body.prompt) : undefined,
        toolCalls: Array.isArray(req.body?.toolCalls) ? req.body.toolCalls : undefined,
        targetGuid: req.body?.targetGuid ? String(req.body.targetGuid) : undefined,
      });
      res.json(result);
    } catch (err) {
      res.status(400).json({
        ok: false,
        error: err instanceof Error ? err.message : 'Không thể mô phỏng B-Rep BIM-CAD.',
      });
    }
  });

  app.post('/api/cadfabric/v2/projects/:projectId/bim-cad/apply', async (req: Request, res: Response) => {
    const projectId = String(req.params.projectId || '').trim();
    const projectDir = resolveProjectDir(projectId);
    if (!projectDir) {
      res.status(404).json({ ok: false, error: 'Không tìm thấy dự án AI Architect.' });
      return;
    }
    try {
      const rev = String(req.body?.rev || 'rev1').trim();
      const result = await cadfabricRpc.call('bim_cad_apply', {
        project_dir: projectDir,
        rev,
        previewId: req.body?.previewId ? String(req.body.previewId) : undefined,
        prompt: req.body?.prompt != null ? String(req.body.prompt) : undefined,
        toolCalls: Array.isArray(req.body?.toolCalls) ? req.body.toolCalls : undefined,
        targetGuid: req.body?.targetGuid ? String(req.body.targetGuid) : undefined,
        rebuildIfc: req.body?.rebuildIfc !== false,
      });
      const activeRev = String(result?.rev || rev);
      const bundle = buildCadFabricPresentationBundle(projectId, activeRev);
      res.json({ ...result, rev: activeRev, bundle });
    } catch (err) {
      res.status(400).json({
        ok: false,
        error: err instanceof Error ? err.message : 'Không thể áp dụng B-Rep BIM-CAD vào OpenBIM.',
      });
    }
  });

  app.post('/api/cadfabric/v2/projects/:projectId/chat-edit', async (req: Request, res: Response) => {
    const projectId = String(req.params.projectId || '').trim();
    const projectDir = resolveProjectDir(projectId);
    if (!projectDir) {
      res.status(404).json({ ok: false, error: 'Không tìm thấy dự án AI Architect.' });
      return;
    }
    try {
      const rev = String(req.body?.rev || 'rev1').trim();
      const result = await cadfabricRpc.call('chat_edit', {
        project_dir: projectDir,
        rev,
        message: String(req.body?.message || ''),
        stageId: Number(req.body?.stageId || 2),
        createRevision: Boolean(req.body?.createRevision),
        targetGuid: req.body?.targetGuid ? String(req.body.targetGuid) : undefined,
        executionMode: req.body?.executionMode ? String(req.body.executionMode) : 'apply',
      });
      const activeRev = String(result?.rev || rev);
      const shouldAttachBundle = Boolean(
        !result?.requiresConfirm &&
          !result?.isQuestion &&
          ((result?.diffSummary?.length || 0) > 0 ||
            (result?.appliedOps?.length || 0) > 0 ||
            result?.applied ||
            result?.createdRevision)
      );
      const bundle = shouldAttachBundle ? buildCadFabricPresentationBundle(projectId, activeRev) : null;
      res.json({ ...result, rev: activeRev, ...(bundle ? { bundle } : {}) });
    } catch (err) {
      res.status(400).json({
        ok: false,
        error: err instanceof Error ? err.message : 'Không thể thực thi lệnh chat BIM AI Architect.',
      });
    }
  });

  app.get('/api/cadfabric/v2/bim-families', async (req: Request, res: Response) => {
    try {
      const result = await cadfabricRpc.call('list_bim_families', {
        category: req.query?.category ? String(req.query.category) : undefined,
        subtype: req.query?.subtype ? String(req.query.subtype) : undefined,
      });
      res.json(result);
    } catch (err) {
      res.status(400).json({
        ok: false,
        error: err instanceof Error ? err.message : 'Không thể tải danh mục BIM Families.',
      });
    }
  });

  app.post('/api/cadfabric/v2/projects/:projectId/spatial/validate', async (req: Request, res: Response) => {
    const projectId = String(req.params.projectId || '').trim();
    const projectDir = resolveProjectDir(projectId);
    if (!projectDir) {
      res.status(404).json({ ok: false, error: 'Không tìm thấy dự án AI Architect.' });
      return;
    }
    try {
      const rev = String(req.body?.rev || 'rev1').trim();
      const result = await cadfabricRpc.call('spatial_validate', { project_dir: projectDir, rev });
      res.json({ ...result, rev });
    } catch (err) {
      res.status(400).json({
        ok: false,
        error: err instanceof Error ? err.message : 'Không thể kiểm tra hình học mặt bằng.',
      });
    }
  });

  app.post('/api/cadfabric/v2/projects/:projectId/spatial/repair', async (req: Request, res: Response) => {
    const projectId = String(req.params.projectId || '').trim();
    const projectDir = resolveProjectDir(projectId);
    if (!projectDir) {
      res.status(404).json({ ok: false, error: 'Không tìm thấy dự án AI Architect.' });
      return;
    }
    try {
      const rev = String(req.body?.rev || 'rev1').trim();
      const result = await cadfabricRpc.call('spatial_repair', {
        project_dir: projectDir,
        rev,
        rebuildIfc: req.body?.rebuildIfc !== false,
      });
      const activeRev = String(result?.rev || rev);
      const bundle = buildCadFabricPresentationBundle(projectId, activeRev);
      res.json({ ...result, rev: activeRev, bundle });
    } catch (err) {
      res.status(400).json({
        ok: false,
        error: err instanceof Error ? err.message : 'Không thể tự sửa bố trí mặt bằng & nội thất.',
      });
    }
  });

  app.post('/api/cadfabric/v2/projects/:projectId/spatial/audit-3d', async (req: Request, res: Response) => {
    const projectId = String(req.params.projectId || '').trim();
    const projectDir = resolveProjectDir(projectId);
    if (!projectDir) {
      res.status(404).json({ ok: false, error: 'Không tìm thấy dự án AI Architect.' });
      return;
    }
    try {
      const rev = String(req.body?.rev || 'rev1').trim();
      const result = await cadfabricRpc.call('audit_3d_scene', {
        project_dir: projectDir,
        rev,
        autoSanitize: Boolean(req.body?.autoSanitize),
      });
      res.json({ ...result, rev });
    } catch (err) {
      res.status(400).json({
        ok: false,
        error: err instanceof Error ? err.message : 'Không thể kiểm định hình học 3D.',
      });
    }
  });

  app.post('/api/cadfabric/v2/projects/:projectId/spatial/visual-qa', async (req: Request, res: Response) => {
    const projectId = String(req.params.projectId || '').trim();
    const projectDir = resolveProjectDir(projectId);
    if (!projectDir) {
      res.status(404).json({ ok: false, error: 'Không tìm thấy dự án AI Architect.' });
      return;
    }
    try {
      const rev = String(req.body?.rev || 'rev1').trim();
      const result = await cadfabricRpc.call('visual_qa_critic', {
        project_dir: projectDir,
        rev,
        useVlm: Boolean(req.body?.useVlm),
      });
      res.json({ ...result, rev });
    } catch (err) {
      res.status(400).json({
        ok: false,
        error: err instanceof Error ? err.message : 'Không thể chạy kiểm định thị giác đa góc.',
      });
    }
  });

  function sanitizeGenerateAssetPath(rawPath: unknown, ext: string): string | undefined {
    const raw = String(rawPath || '').trim();
    if (!raw) return undefined;
    const base = path.basename(raw).replace(/[^a-zA-Z0-9._-]/g, '_');
    const safeName = base.toLowerCase().endsWith(ext) ? base : `${base}${ext}`;
    const assetsDir = path.join(getRuntimeProjectsRootDir(), '_assets_3d');
    fs.mkdirSync(assetsDir, { recursive: true });
    return path.join(assetsDir, safeName);
  }

  function resolveSafeHttpImagePath(rawPath: unknown): string {
    const raw = String(rawPath || '').trim();
    if (!raw) {
      throw new Error('Thiếu đường dẫn ảnh đầu vào (image_path).');
    }
    const lower = raw.toLowerCase();
    if (lower.startsWith('http://') || lower.startsWith('https://') || lower.startsWith('data:') || lower.startsWith('ftp://')) {
      throw new Error('Đường dẫn ảnh từ xa không được phép theo chính sách xử lý nội bộ.');
    }
    const resolved = path.resolve(raw);
    const allowedRoots = [
      path.resolve(getRuntimeProjectsRootDir()),
      path.resolve(process.cwd(), 'public', 'assets'),
    ];
    const isInside = allowedRoots.some((root) => resolved === root || resolved.startsWith(root + path.sep));
    if (!isInside) {
      throw new Error('Đường dẫn ảnh ngoài phạm vi cho phép của máy chủ.');
    }
    return resolved;
  }

  app.post('/api/cadfabric/v2/generate/text-to-bim', async (req: Request, res: Response) => {
    try {
      const result = await cadfabricRpc.call('multimodal_text_to_bim', {
        ...(req.body || {}),
        projects_root: getRuntimeProjectsRootDir(),
      });
      res.json(result);
    } catch (err) {
      res.status(400).json({
        ok: false,
        error: err instanceof Error ? err.message : 'Không thể tạo dự án BIM từ văn bản.',
      });
    }
  });

  app.post('/api/cadfabric/v2/generate/image-to-bim', async (req: Request, res: Response) => {
    try {
      const mode = String(req.body?.mode || 'facade').toLowerCase();
      const cmd = mode === 'floorplan' ? 'multimodal_floorplan_image_to_bim' : 'multimodal_facade_image_to_bim';
      const safeImagePath = resolveSafeHttpImagePath(req.body?.image_path);
      const result = await cadfabricRpc.call(cmd, {
        ...(req.body || {}),
        image_path: safeImagePath,
        projects_root: getRuntimeProjectsRootDir(),
      });
      res.json(result);
    } catch (err) {
      res.status(400).json({
        ok: false,
        error: err instanceof Error ? err.message : 'Không thể dựng mô hình BIM từ ảnh đầu vào.',
      });
    }
  });

  app.post('/api/cadfabric/v2/generate/text-to-3d', async (req: Request, res: Response) => {
    try {
      const projectId = String(req.body?.projectId || '').trim();
      const projectDir = projectId ? resolveProjectDir(projectId) : undefined;
      const result = await cadfabricRpc.call('multimodal_text_to_3d_brep', {
        ...(req.body || {}),
        out_glb_path: sanitizeGenerateAssetPath(req.body?.out_glb_path, '.glb'),
        out_step_path: sanitizeGenerateAssetPath(req.body?.out_step_path, '.step'),
        project_dir: projectDir || undefined,
      });
      res.json(result);
    } catch (err) {
      res.status(400).json({
        ok: false,
        error: err instanceof Error ? err.message : 'Không thể tạo mô hình 3D B-Rep từ văn bản.',
      });
    }
  });

  app.post('/api/cadfabric/v2/generate/image-to-3d', async (req: Request, res: Response) => {
    try {
      const projectId = String(req.body?.projectId || '').trim();
      const projectDir = projectId ? resolveProjectDir(projectId) : undefined;
      const safeImagePath = resolveSafeHttpImagePath(req.body?.image_path);
      const result = await cadfabricRpc.call('multimodal_image_to_3d_asset', {
        ...(req.body || {}),
        image_path: safeImagePath,
        out_glb_path: sanitizeGenerateAssetPath(req.body?.out_glb_path, '.glb'),
        project_dir: projectDir || undefined,
      });
      res.json(result);
    } catch (err) {
      res.status(400).json({
        ok: false,
        error: err instanceof Error ? err.message : 'Không thể chuyển ảnh sang tài nguyên 3D.',
      });
    }
  });

  app.post('/api/cadfabric/v2/projects/:projectId/refine-to-image', async (req: Request, res: Response) => {
    const projectId = String(req.params.projectId || '').trim();
    const projectDir = resolveProjectDir(projectId);
    if (!projectDir) {
      res.status(404).json({ ok: false, error: 'Không tìm thấy dự án AI Architect.' });
      return;
    }
    try {
      const rev = String(req.body?.rev || 'rev1').trim();
      const safeImagePath = resolveSafeHttpImagePath(req.body?.image_path);
      const result = await cadfabricRpc.call('multimodal_refine_3d_to_image', {
        project_dir: projectDir,
        rev,
        image_path: safeImagePath,
        max_iters: Number(req.body?.max_iters || 3),
        target_score: Number(req.body?.target_score || 85),
        rebuild_ifc: req.body?.rebuildIfc !== false,
      });
      const bundle = buildCadFabricPresentationBundle(projectId, rev);
      res.json({ ...result, rev, bundle });
    } catch (err) {
      res.status(400).json({
        ok: false,
        error: err instanceof Error ? err.message : 'Không thể tinh chỉnh 3D theo ảnh tham chiếu.',
      });
    }
  });

  app.get('/api/cadfabric/v2/projects/:projectId/history', async (req: Request, res: Response) => {
    const projectId = String(req.params.projectId || '').trim();
    const projectDir = resolveProjectDir(projectId);
    if (!projectDir) {
      res.status(404).json({ ok: false, error: 'Không tìm thấy dự án AI Architect.' });
      return;
    }
    try {
      const rev = String(req.query?.rev || 'rev1').trim();
      const limit = Math.max(1, Math.min(200, Number(req.query?.limit || 50)));
      const includePreviews = req.query?.includePreviews === '1' || req.query?.includePreviews === 'true';
      const result = await cadfabricRpc.call('history_list', {
        project_dir: projectDir,
        rev,
        limit,
        includePreviews,
      });
      res.json(result);
    } catch (err) {
      res.status(400).json({
        ok: false,
        error: err instanceof Error ? err.message : 'Không thể tải lịch sử giao dịch SQLite.',
      });
    }
  });

  app.post('/api/cadfabric/v2/projects/:projectId/history/undo', async (req: Request, res: Response) => {
    const projectId = String(req.params.projectId || '').trim();
    const projectDir = resolveProjectDir(projectId);
    if (!projectDir) {
      res.status(404).json({ ok: false, error: 'Không tìm thấy dự án AI Architect.' });
      return;
    }
    try {
      const rev = String(req.body?.rev || 'rev1').trim();
      const result = await cadfabricRpc.call('history_undo', {
        project_dir: projectDir,
        rev,
        rebuildIfc: req.body?.rebuildIfc !== false,
      });
      const bundle = result?.ok ? buildCadFabricPresentationBundle(projectId, rev) : null;
      res.json({ ...result, rev, ...(bundle ? { bundle } : {}) });
    } catch (err) {
      res.status(400).json({
        ok: false,
        error: err instanceof Error ? err.message : 'Không thể hoàn tác (Undo) mô hình BIM.',
      });
    }
  });

  app.post('/api/cadfabric/v2/projects/:projectId/history/redo', async (req: Request, res: Response) => {
    const projectId = String(req.params.projectId || '').trim();
    const projectDir = resolveProjectDir(projectId);
    if (!projectDir) {
      res.status(404).json({ ok: false, error: 'Không tìm thấy dự án AI Architect.' });
      return;
    }
    try {
      const rev = String(req.body?.rev || 'rev1').trim();
      const result = await cadfabricRpc.call('history_redo', {
        project_dir: projectDir,
        rev,
        rebuildIfc: req.body?.rebuildIfc !== false,
      });
      const bundle = result?.ok ? buildCadFabricPresentationBundle(projectId, rev) : null;
      res.json({ ...result, rev, ...(bundle ? { bundle } : {}) });
    } catch (err) {
      res.status(400).json({
        ok: false,
        error: err instanceof Error ? err.message : 'Không thể làm lại (Redo) mô hình BIM.',
      });
    }
  });

  app.post('/api/cadfabric/v2/projects/:projectId/history/rollback', async (req: Request, res: Response) => {
    const projectId = String(req.params.projectId || '').trim();
    const projectDir = resolveProjectDir(projectId);
    if (!projectDir) {
      res.status(404).json({ ok: false, error: 'Không tìm thấy dự án AI Architect.' });
      return;
    }
    try {
      const rev = String(req.body?.rev || 'rev1').trim();
      const txUid = String(req.body?.txUid || req.body?.targetTxUid || '').trim();
      const result = await cadfabricRpc.call('history_rollback', {
        project_dir: projectDir,
        rev,
        txUid,
        rebuildIfc: req.body?.rebuildIfc !== false,
      });
      const bundle = result?.ok ? buildCadFabricPresentationBundle(projectId, rev) : null;
      res.json({ ...result, rev, ...(bundle ? { bundle } : {}) });
    } catch (err) {
      res.status(400).json({
        ok: false,
        error: err instanceof Error ? err.message : 'Không thể khôi phục về mốc lịch sử đã chọn.',
      });
    }
  });

  app.post('/api/cadfabric/v2/projects/:projectId/tx/preview', async (req: Request, res: Response) => {
    const projectId = String(req.params.projectId || '').trim();
    const projectDir = resolveProjectDir(projectId);
    if (!projectDir) {
      res.status(404).json({ ok: false, error: 'Không tìm thấy dự án AI Architect.' });
      return;
    }
    try {
      const rev = String(req.body?.rev || 'rev1').trim();
      const result = await cadfabricRpc.call('tx_preview', {
        project_dir: projectDir,
        rev,
        prompt: String(req.body?.prompt || req.body?.message || ''),
        stageId: Number(req.body?.stageId || 2),
        targetGuid: req.body?.targetGuid ? String(req.body.targetGuid) : undefined,
      });
      res.json(result);
    } catch (err) {
      res.status(400).json({
        ok: false,
        error: err instanceof Error ? err.message : 'Không thể mô phỏng Preview giao dịch BIM.',
      });
    }
  });

  app.post('/api/cadfabric/v2/projects/:projectId/tx/apply', async (req: Request, res: Response) => {
    const projectId = String(req.params.projectId || '').trim();
    const projectDir = resolveProjectDir(projectId);
    if (!projectDir) {
      res.status(404).json({ ok: false, error: 'Không tìm thấy dự án AI Architect.' });
      return;
    }
    try {
      const rev = String(req.body?.rev || 'rev1').trim();
      const txUid = String(req.body?.txUid || req.body?.previewId || '').trim();
      const result = await cadfabricRpc.call('tx_apply', {
        project_dir: projectDir,
        rev,
        txUid,
        rebuildIfc: req.body?.rebuildIfc !== false,
        rebuildDrawings: req.body?.rebuildDrawings !== false,
      });
      const activeRev = String(result?.rev || rev);
      const bundle = result?.ok ? buildCadFabricPresentationBundle(projectId, activeRev) : null;
      res.json({ ...result, rev: activeRev, ...(bundle ? { bundle } : {}) });
    } catch (err) {
      res.status(400).json({
        ok: false,
        error: err instanceof Error ? err.message : 'Không thể áp dụng giao dịch BIM vào IFC4.',
      });
    }
  });

  app.post('/api/cadfabric/v2/projects/:projectId/tx/cancel', async (req: Request, res: Response) => {
    const projectId = String(req.params.projectId || '').trim();
    const projectDir = resolveProjectDir(projectId);
    if (!projectDir) {
      res.status(404).json({ ok: false, error: 'Không tìm thấy dự án AI Architect.' });
      return;
    }
    try {
      const txUid = String(req.body?.txUid || req.body?.previewId || '').trim();
      const result = await cadfabricRpc.call('tx_cancel', {
        project_dir: projectDir,
        txUid,
      });
      res.json(result);
    } catch (err) {
      res.status(400).json({
        ok: false,
        error: err instanceof Error ? err.message : 'Không thể hủy bản xem trước BIM.',
      });
    }
  });

  app.get('/api/cadfabric/v2/jobs/:jobId', (req: Request, res: Response) => {
    const jobId = String(req.params.jobId || '').trim();
    const job = cadfabricRpc.getJob(jobId);
    if (!job) {
      res.status(404).json({ ok: false, error: 'Không tìm thấy tiến trình jobId.' });
      return;
    }
    const pid = job.projectId || job.result?.projectId;
    const rev = job.rev || job.result?.rev || 'rev1';
    const sovereignJob = ensureAutoSovereignForBuildJob(job);
    const bundle = job.status === 'done' && pid ? buildCadFabricPresentationBundle(pid, rev) : null;
    const cleanJob = sanitizeJobSnap(job);
    res.json({
      ok: true,
      ...cleanJob,
      projectId: pid,
      rev,
      aiSynthesis: sanitizePublicAiSynthesis(job.result?.aiSynthesis) || bundle?.aiSynthesis || null,
      sovereignJobId: sovereignJob?.jobId || null,
      sovereignJob,
      bundle,
    });
  });

  app.get('/api/cadfabric/v2/jobs/:jobId/stream', (req: Request, res: Response) => {
    const jobId = String(req.params.jobId || '').trim();
    const job = cadfabricRpc.getJob(jobId);
    if (!job) {
      res.status(404).json({ ok: false, error: 'Không tìm thấy tiến trình jobId.' });
      return;
    }

    res.setHeader('Content-Type', 'text/event-stream');
    res.setHeader('Cache-Control', 'no-cache');
    res.setHeader('Connection', 'keep-alive');
    res.flushHeaders?.();
    req.setTimeout(0);
    res.setTimeout(0);

    const sendEv = (payload: any) => {
      res.write(`data: ${JSON.stringify(payload)}\n\n`);
    };

    const emitBundleIfDone = (snap: any) => {
      const pid = snap.projectId || snap.result?.projectId;
      const rev = snap.rev || snap.result?.rev || 'rev1';
      const cleanSnap = sanitizeJobSnap(snap);
      if (snap.status === 'done' && pid) {
        const sovereignJob = ensureAutoSovereignForBuildJob(snap);
        const bundle = buildCadFabricPresentationBundle(pid, rev);
        sendEv({
          ...cleanSnap,
          projectId: pid,
          rev,
          done: true,
          aiSynthesis: sanitizePublicAiSynthesis(snap.result?.aiSynthesis) || bundle?.aiSynthesis || null,
          sovereignJobId: sovereignJob?.jobId || null,
          sovereignJob,
          bundle,
        });
        res.end();
      } else if (snap.status === 'done') {
        sendEv({ ...cleanSnap, done: true, aiSynthesis: sanitizePublicAiSynthesis(snap.result?.aiSynthesis) });
        res.end();
      } else if (snap.status === 'error') {
        sendEv({ ...snap, done: true });
        res.end();
      } else {
        sendEv({ ...snap, done: false });
      }
    };

    emitBundleIfDone(job);
    if (job.status !== 'running') return;

    let closed = false;
    const heartbeat = setInterval(() => {
      if (closed) return;
      const live = cadfabricRpc.getJob(jobId);
      if (!live) {
        cleanupStream();
        return;
      }
      if (live.status === 'running') {
        sendEv({ ...live, done: false });
      } else {
        emitBundleIfDone(live);
        cleanupStream();
      }
    }, 2000);

    let unsub: (() => void) | null = null;
    const cleanupStream = () => {
      if (closed) return;
      closed = true;
      clearInterval(heartbeat);
      unsub?.();
    };

    unsub = cadfabricRpc.subscribeJob(jobId, (snap) => {
      emitBundleIfDone(snap);
      if (snap.status !== 'running') cleanupStream();
    });
    req.on('close', cleanupStream);
  });

  app.get('/favicon.ico', (_req: Request, res: Response) => {
    res.status(204).end();
  });

  // ---- Direct URL Stage Access Guard (prevents guests bypassing stage 03–10 via direct path) ----
  app.get(
    ['/stage/:stageId', '/stages/:stageId', '/giai-doan/:stageId', '/workspace/stage/:stageId'],
    (req: Request, res: Response) => {
      const stageId = Number(req.params.stageId);
      if (Number.isInteger(stageId) && stageId >= 1 && stageId <= 10) {
        const account = getOptionalAuthedAccount(req);
        if (stageId >= 3 && !account) {
          res.redirect(302, `/?requestedStage=${stageId}`);
          return;
        }
        res.redirect(302, `/?requestedStage=${stageId}`);
        return;
      }
      res.redirect(302, '/');
    }
  );

  // ---- Vite Dev Middleware or Static Production Build ----
  const publicDir = path.resolve(APP_ROOT, 'public');
  const distDir = path.resolve(APP_ROOT, 'dist');
  const wasmStaticOpts = {
    maxAge: IS_PROD ? '1d' : '1h',
    fallthrough: true,
    setHeaders: (res: Response, filePath: string) => {
      if (filePath.endsWith('.wasm')) {
        res.setHeader('Content-Type', 'application/wasm');
      }
      res.setHeader('Cross-Origin-Resource-Policy', 'same-origin');
    },
  };
  app.use('/wasm', express.static(path.join(IS_PROD ? distDir : publicDir, 'wasm'), wasmStaticOpts));
  if (IS_PROD) {
    app.use('/wasm', express.static(path.join(publicDir, 'wasm'), wasmStaticOpts));
  }
  app.use('/wasm', (_req: Request, res: Response) => {
    res.status(404).end();
  });
  app.use('/assets', (_req: Request, res: Response, next: NextFunction) => {
    res.setHeader('Cross-Origin-Resource-Policy', 'cross-origin');
    next();
  });

  if (!IS_PROD) {
    app.use('/assets', express.static(path.join(publicDir, 'assets'), { maxAge: '1h', fallthrough: true }));
    app.use('/api', (_req: Request, res: Response) => {
      res.status(404).json({ ok: false, error: 'Không tìm thấy API endpoint.' });
    });
    const vite = await createViteServer({
      root: APP_ROOT,
      server: { middlewareMode: true },
      appType: 'spa',
    });
    app.use(vite.middlewares);
  } else {
    app.use('/assets', express.static(path.join(distDir, 'assets'), { maxAge: '1d', fallthrough: true }));
    app.use('/assets', express.static(path.join(publicDir, 'assets'), { maxAge: '1d', fallthrough: true }));
    app.use('/assets', (_req: Request, res: Response) => {
      res.status(404).end();
    });
    app.use('/api', (_req: Request, res: Response) => {
      res.status(404).json({ ok: false, error: 'Không tìm thấy API endpoint.' });
    });
    app.use(express.static(distDir));
    app.get('*', (_req: Request, res: Response) => {
      res.sendFile(path.join(distDir, 'index.html'));
    });
  }

  const httpServer = app.listen(PORT, '0.0.0.0', () => {
    console.log(
      `AI Architect server running on http://0.0.0.0:${PORT} (otp: ${IS_LIVE_OTP_PROVIDER ? 'live' : 'demo'}, payment: ${IS_LIVE_PAYMENT_GATEWAY ? 'live' : 'demo'})`
    );
  });
  httpServer.requestTimeout = 0;
  httpServer.keepAliveTimeout = 65000;
  const handleShutdown = () => {
    cadfabricRpc.shutdown();
    httpServer.close(() => process.exit(0));
  };
  process.once('SIGTERM', handleShutdown);
  process.once('SIGINT', handleShutdown);
}

startServer().catch((err) => {
  console.error('Failed to start server:', err);
  process.exit(1);
});
