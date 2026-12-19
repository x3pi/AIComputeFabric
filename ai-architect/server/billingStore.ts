import crypto from 'crypto';
import fs from 'fs';
import {
  CREDIT_TO_VND,
  DATA_DIR,
  IS_LIVE_OTP_PROVIDER,
  IS_LIVE_PAYMENT_GATEWAY,
  LEDGER_FILE,
  SESSIONS_FILE,
  STAGE2_3D_COST_CREDITS,
} from './config.ts';
import { ProjectRepository } from './projectRepository.ts';
import { SqliteStore } from './sqliteStore.ts';
import type {
  AccountRecord,
  LedgerState,
  LedgerTxRecord,
  OtpChallenge,
  PaymentOrderRecord,
  SessionRecord,
  TaskEstimate,
} from './types.ts';

export function normalizeAccountRecord(raw: Partial<AccountRecord>, emailKey: string): AccountRecord {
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

export const sqliteStore = new SqliteStore(DATA_DIR);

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

export const ledger: LedgerState = loadLedger();
export const sessions = sqliteStore.loadActiveSessions();
let lastSqliteDataVersion = sqliteStore.getDataVersion();
export const otpChallenges = sqliteStore.loadActiveOtpChallenges() as Map<string, OtpChallenge>;
export const otpRateLimiter = new Map<
  string,
  { count: number; windowStart: number; lastSentAt: number }
>();

export function syncMemoryFromSqliteIfChanged(): void {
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

export function persistSessions(): void {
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

export const projectRepo = new ProjectRepository(DATA_DIR, sqliteStore);

export const purgeExpiredTrash = (): void => {
  try {
    const n = projectRepo.purgeExpiredTrash();
    if (n > 0) console.info(`[trash] purged ${n} expired project(s)`);
  } catch (err) {
    console.warn('[trash] purge failed', err);
  }
};

export function startTrashPurgeTimer(): void {
  // Permanently drop trash entries older than 7 days: at startup, then hourly.
  purgeExpiredTrash();
  setInterval(purgeExpiredTrash, 60 * 60 * 1000).unref();
}

export function persistLedger(): void {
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

export function isValidEmail(email: string): boolean {
  return /^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/.test(email) && email.length <= 160;
}

export function normalizePhone(raw: string): string {
  const cleaned = String(raw || '').replace(/[\s.-]+/g, '').trim();
  if (cleaned.startsWith('+84')) {
    return `0${cleaned.slice(3)}`;
  }
  if (cleaned.startsWith('84') && cleaned.length >= 10 && cleaned.length <= 11) {
    return `0${cleaned.slice(2)}`;
  }
  return cleaned;
}

export function isValidPhone(raw: string): boolean {
  const norm = normalizePhone(raw);
  return /^0[35789]\d{8}$/.test(norm);
}

export function isValidTaskId(hash: string): boolean {
  return /^[a-zA-Z0-9_:-]{3,96}$/.test(hash);
}

export function sanitizeProjectId(raw: unknown): string {
  const str = String(raw || 'default').trim().slice(0, 64);
  return /^[a-zA-Z0-9_-]+$/.test(str) ? str : 'default';
}

export function hashOtpCode(code: string, salt: string): string {
  return crypto.scryptSync(code, salt, 32).toString('hex');
}

export function maskEmail(email: string): string {
  const [name, domain] = email.split('@');
  if (!name || !domain) return email;
  const visible = name.slice(0, Math.min(2, name.length));
  return `${visible}***@${domain}`;
}

export function maskPhone(phone: string): string {
  if (!phone || phone.length < 7) return phone;
  return `${phone.slice(0, 3)}****${phone.slice(-3)}`;
}

export function findAccountByIdentifier(identifier: string): AccountRecord | null {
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

const HOLD_TTL_MS = 30 * 60 * 1000;

export function getHeldCreditsTotal(account: AccountRecord): number {
  const now = Date.now();
  let mutated = false;
  let total = 0;
  for (const h of Object.values(account.heldTasks || {})) {
    if (h.status !== 'held') continue;
    const heldTs = Date.parse(String(h.createdAt || h.updatedAt || ''));
    if (Number.isFinite(heldTs) && now - heldTs > HOLD_TTL_MS) {
      h.status = 'released';
      h.updatedAt = new Date(now).toISOString();
      mutated = true;
      continue;
    }
    total += Math.max(0, Number(h.credits) || 0);
  }
  if (mutated) {
    account.updatedAt = new Date(now).toISOString();
    persistLedger();
  }
  return total;
}

export function hasProjectFullPackage(account: AccountRecord, projectId: string): boolean {
  const pid = sanitizeProjectId(projectId);
  return Boolean(
    account.fullPackageProjects?.[pid]?.active ||
      account.fullPackageProjects?.default?.active ||
      account.fullPackageActive
  );
}

export function pushLedgerTx(
  account: AccountRecord,
  tx: Omit<LedgerTxRecord, 'id' | 'createdAt'>
): void {
  const entry: LedgerTxRecord = {
    id: `tx_${Date.now().toString(36)}_${crypto.randomBytes(2).toString('hex')}`,
    createdAt: new Date().toISOString(),
    ...tx,
  };
  account.ledgerHistory = [entry, ...(account.ledgerHistory || [])].slice(0, 100);
}

export function serializeUser(account: AccountRecord, extra: Record<string, unknown> = {}) {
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

export function serializeOrder(order: PaymentOrderRecord) {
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
export function classifyArchitecturalTask(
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

export function applyPaidOrder(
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
