import { APP_CONFIG } from '../config/appMode.js';
import {
  filterAndRankDesignTemplates,
  findDesignTemplateById,
} from '../data/designTemplateLibrary.js';
import { HOUSE_TEMPLATES } from '../data/houseTemplates.js';
import {
  BUDGET_TIERS,
  INTERIOR_ROOMS,
  WORKFLOW_STAGES,
} from '../data/stagesData.js';

const DB_KEY = `${APP_CONFIG.storagePrefix}_db`;
const WORKSPACE_KEY = `${APP_CONFIG.storagePrefix}_workspace`;
const SESSION_KEY = `${APP_CONFIG.storagePrefix}_session`;

const MOCK_CREDIT_POLICY = {
  creditToVndRate: 500,
  signupBonusCredits: 1000,
  signupBonusVnd: 500000,
  stage2Build3DCostCredits: 150,
  fullPackageCredits: 4000,
  fullPackageVnd: 2000000,
  topupPackages: [
    { id: 'pack_200', label: '200 credit', credits: 200, amountVnd: 100000 },
    { id: 'pack_500', label: '500 credit', credits: 500, amountVnd: 250000 },
    { id: 'pack_1000', label: '1.000 credit', credits: 1000, amountVnd: 500000 },
    { id: 'pack_2000', label: '2.000 credit', credits: 2000, amountVnd: 1000000 },
    { id: 'pack_4000', label: '4.000 credit', credits: 4000, amountVnd: 2000000 },
  ],
};

/**
 * Shared 10-Stage Simulation Engine Blueprint (JSON configuration used across ALL 10 stages).
 * Drives realistic step progression, timing, deliverables, and contextual summaries with 0 AI tokens.
 */
export const STAGE_SIMULATION_PLANS = {
  1: {
    stageId: 1,
    code: '01',
    durationMs: 1400,
    steps: [
      'Phân tích kích thước khu đất và hệ số mật độ xây dựng',
      'Đối chiếu công năng phòng theo số tầng và ngân sách',
      'Xếp hạng mẫu kiến trúc tương thích từ thư viện nội bộ',
    ],
  },
  2: {
    stageId: 2,
    code: '02',
    durationMs: 2400,
    steps: [
      'Dựng khung khối kiến trúc mặt tiền theo tỷ lệ khu đất',
      'Phân bổ cửa đi, cửa sổ, ban công và vật liệu hoàn thiện',
      'Hoàn thiện ánh sáng và kiểm tra cân đối ngoại thất',
    ],
  },
  3: {
    stageId: 3,
    code: '03',
    durationMs: 1600,
    steps: [
      'Quét tổng diện tích sàn xây dựng và hệ số móng – mái',
      'Phân bổ tỷ trọng 9 hạng mục chi phí theo mức hoàn thiện',
      'Đồng bộ khoảng ngân sách sơ bộ lên mô hình 3D',
    ],
  },
  4: {
    stageId: 4,
    code: '04',
    durationMs: 1800,
    steps: [
      'Bố trí trục giao thông, cầu thang và thông tầng theo tầng',
      'Phân vùng không gian phòng khách, bếp, ngủ và WC chuẩn kích thước',
      'Đồng bộ bản vẽ 2D kỹ thuật và mô hình 3D Isometric',
    ],
  },
  5: {
    stageId: 5,
    code: '05',
    durationMs: 2200,
    steps: [
      'Khởi tạo lưới trục BIM và khối tầng đồng bộ với mặt bằng',
      'Gắn thông số chiều cao tầng, độ dày tường, ban công và cửa',
      'Kiểm tra xung đột không gian và kích hoạt chế độ mặt cắt/tách tầng',
    ],
  },
  6: {
    stageId: 6,
    code: '06',
    durationMs: 1900,
    steps: [
      'Phân tích ánh sáng tự nhiên và bố cục nội thất từng phòng',
      'Sắp đặt đồ nội thất chuẩn kích thước theo phong cách đã chọn',
      'Đồng bộ vật liệu hoàn thiện nội thất vào bảng dự toán',
    ],
  },
  7: {
    stageId: 7,
    code: '07',
    durationMs: 2100,
    steps: [
      'Tính toán tải trọng công trình theo số tầng và nhịp kết cấu',
      'Lập phương án móng, lưới cột, dầm sàn và mác bê tông',
      'Hiển thị khung kết cấu chịu lực trực quan trên mô hình 3D',
    ],
  },
  8: {
    stageId: 8,
    code: '08',
    durationMs: 2000,
    steps: [
      'Bố trí tuyến cấp điện, chiếu sáng và điều hòa theo phòng',
      'Thiết kế trục hộp kỹ thuật cấp nước và thoát nước đứng',
      'Kiểm tra xung đột tuyến ống MEP với hệ dầm – cột kết cấu',
    ],
  },
  9: {
    stageId: 9,
    code: '09',
    durationMs: 1700,
    steps: [
      'Bóc tách khối lượng bê tông, cốt thép, gạch xây và hoàn thiện',
      'Áp đơn giá thị trường theo gói hoàn thiện đang chọn',
      'Lập bảng BOQ chi tiết và đề xuất phương án tối ưu ngân sách',
    ],
  },
  10: {
    stageId: 10,
    code: '10',
    durationMs: 1600,
    steps: [
      'Tổng hợp bộ bản vẽ kiến trúc, kết cấu, MEP và BOQ đồng bộ',
      'Đánh số ký hiệu bản vẽ theo tiêu chuẩn hồ sơ xin phép & thi công',
      'Đóng gói tài liệu sẵn sàng xem trước và tải xuống',
    ],
  },
};

// Safe in-memory fallback when localStorage is blocked
const memoryStorage = new Map();

function readStorage(key) {
  try {
    if (typeof window !== 'undefined' && window.localStorage) {
      const raw = window.localStorage.getItem(key);
      if (raw !== null) return JSON.parse(raw);
    }
  } catch {
    // Fallback to memory storage
  }
  return memoryStorage.has(key) ? memoryStorage.get(key) : null;
}

function writeStorage(key, value) {
  memoryStorage.set(key, value);
  try {
    if (typeof window !== 'undefined' && window.localStorage) {
      window.localStorage.setItem(key, JSON.stringify(value));
    }
  } catch {
    // Ignore storage quota or sandbox errors
  }
}

function removeStorage(key) {
  memoryStorage.delete(key);
  try {
    if (typeof window !== 'undefined' && window.localStorage) {
      window.localStorage.removeItem(key);
    }
  } catch {
    // Ignore
  }
}

function defaultDb() {
  return {
    users: {},
    emailIndex: {},
    phoneIndex: {},
    sessions: {},
    challenges: {},
    orders: {},
    holds: {},
    simulationCache: {},
  };
}

function loadDb() {
  const parsed = readStorage(DB_KEY);
  if (!parsed || typeof parsed !== 'object') return defaultDb();
  return {
    ...defaultDb(),
    ...parsed,
  };
}

function saveDb(db) {
  writeStorage(DB_KEY, db);
}

function normalizeEmail(email = '') {
  return String(email).trim().toLowerCase();
}

function normalizePhone(phone = '') {
  const digits = String(phone).replace(/\D+/g, '');
  if (digits.startsWith('84') && digits.length >= 10) return `0${digits.slice(2)}`;
  return digits;
}

function isValidEmail(email) {
  return /^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/.test(email);
}

function isValidPhone(phone) {
  return /^0\d{8,10}$/.test(phone);
}

function maskContact(contact) {
  if (!contact) return '';
  if (contact.includes('@')) {
    const [u, d] = contact.split('@');
    return `${u.slice(0, 2)}***@${d}`;
  }
  return `${contact.slice(0, 3)}****${contact.slice(-3)}`;
}

function makeHash(payload) {
  const raw = JSON.stringify(payload);
  let hash = 2166136261;
  for (let i = 0; i < raw.length; i += 1) {
    hash ^= raw.charCodeAt(i);
    hash = Math.imul(hash, 16777619);
  }
  return `mock_${(hash >>> 0).toString(36)}`;
}

function waitAbortable(ms, signal) {
  const safeMs = Math.max(0, Number(ms) || 0);
  return new Promise((resolve, reject) => {
    if (signal?.aborted) {
      reject(new DOMException('Aborted', 'AbortError'));
      return;
    }
    const timer = setTimeout(() => {
      resolve();
    }, safeMs);
    if (signal) {
      signal.addEventListener(
        'abort',
        () => {
          clearTimeout(timer);
          reject(new DOMException('Aborted', 'AbortError'));
        },
        { once: true }
      );
    }
  });
}

function buildPublicUser(user) {
  if (!user) return null;
  const credits = Math.max(0, Math.round(Number(user.credits) || 0));
  const heldCredits = Math.max(0, Math.round(Number(user.heldCredits) || 0));
  const availableCredits = Math.max(0, credits - heldCredits);
  return {
    id: user.id,
    email: user.email,
    phone: user.phone,
    credits,
    heldCredits,
    availableCredits,
    creditsVnd: credits * MOCK_CREDIT_POLICY.creditToVndRate,
    availableCreditsVnd: availableCredits * MOCK_CREDIT_POLICY.creditToVndRate,
    bonusCreditsGranted: Number(user.bonusCreditsGranted || 0),
    justGrantedBonus: Boolean(user.justGrantedBonus),
    fullPackageActive: Boolean(user.fullPackageActive),
    fullPackageProjectIds: Array.isArray(user.fullPackageProjectIds) ? user.fullPackageProjectIds : [],
    chargedTaskIds: Array.isArray(user.chargedTaskIds) ? user.chargedTaskIds : [],
    paymentGatewayMode: 'demo',
  };
}

function buildMockQrSvgDataUrl(orderCode, amountVnd) {
  const safeCode = String(orderCode || 'ARC').replace(/[^A-Z0-9-]/gi, '');
  const cells = [];
  let seed = 0;
  for (let i = 0; i < safeCode.length; i += 1) seed = (seed * 31 + safeCode.charCodeAt(i)) >>> 0;
  for (let r = 0; r < 11; r += 1) {
    for (let c = 0; c < 11; c += 1) {
      const inCorner =
        (r < 3 && c < 3) || (r < 3 && c > 7) || (r > 7 && c < 3);
      seed = (seed * 1664525 + 1013904223) >>> 0;
      const on = inCorner || (seed & 3) === 0;
      if (on) {
        cells.push(`<rect x="${16 + c * 12}" y="${16 + r * 12}" width="10" height="10" rx="2" fill="#232b34"/>`);
      }
    }
  }
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="164" height="164" viewBox="0 0 164 164"><rect width="164" height="164" rx="14" fill="#f7f5f0"/>${cells.join('')}<text x="82" y="158" text-anchor="middle" font-size="9" font-family="sans-serif" fill="#3a434d">${safeCode} · ${(Number(amountVnd) || 0).toLocaleString('vi-VN')}d</text></svg>`;
  return `data:image/svg+xml;charset=utf-8,${encodeURIComponent(svg)}`;
}

function pickLocalExteriorAsset({ requirements = {}, customPrompt = '', preferredTemplateId = null }) {
  if (preferredTemplateId) {
    const dt = findDesignTemplateById(preferredTemplateId);
    if (dt) return dt;
    const ht = HOUSE_TEMPLATES.find((t) => t.id === preferredTemplateId);
    if (ht) return ht;
  }
  const lower = String(customPrompt || '').toLowerCase();
  if (lower.includes('shophouse') || lower.includes('kinh doanh')) {
    return findDesignTemplateById('tp-shophouse-kinh-doanh') || HOUSE_TEMPLATES.find((t) => t.id === 'shophouse') || HOUSE_TEMPLATES[0];
  }
  if (lower.includes('gara')) {
    return findDesignTemplateById('tp-gara-hong-san-vuon') || HOUSE_TEMPLATES[0];
  }
  if (lower.includes('bo cong') || lower.includes('cong')) {
    return findDesignTemplateById('tp-bo-cong-lam-go') || HOUSE_TEMPLATES[0];
  }
  if (lower.includes('biệt thự') || lower.includes('villa')) {
    return HOUSE_TEMPLATES.find((t) => t.id === 'biet-thu') || HOUSE_TEMPLATES[0];
  }
  if (lower.includes('cấp 4') || lower.includes('1 tầng')) {
    return HOUSE_TEMPLATES.find((t) => t.id === 'nha-cap-4') || HOUSE_TEMPLATES[0];
  }
  if (lower.includes('vườn') || lower.includes('sân vườn')) {
    return findDesignTemplateById('tp-cong-san-vuon') || HOUSE_TEMPLATES.find((t) => t.id === 'nha-vuon') || HOUSE_TEMPLATES[0];
  }
  const ranked = filterAndRankDesignTemplates(requirements);
  return ranked.items[0] || HOUSE_TEMPLATES[0];
}

class UnifiedMockBackendService {
  constructor() {
    this.activeToken = readStorage(SESSION_KEY) || null;
  }

  // ---- SESSION HELPERS ----
  getToken() {
    if (!this.activeToken) {
      this.activeToken = readStorage(SESSION_KEY) || null;
    }
    return this.activeToken;
  }

  setToken(token) {
    this.activeToken = token || null;
    if (this.activeToken) writeStorage(SESSION_KEY, this.activeToken);
    else removeStorage(SESSION_KEY);
  }

  hasSession() {
    const token = this.getToken();
    if (!token) return false;
    const db = loadDb();
    return Boolean(db.sessions[token] && db.users[db.sessions[token]]);
  }

  clearSession() {
    const token = this.getToken();
    if (token) {
      const db = loadDb();
      delete db.sessions[token];
      saveDb(db);
    }
    this.setToken(null);
  }

  _getAuthedUser(db) {
    const token = this.getToken();
    if (!token) return null;
    const userId = db.sessions[token];
    if (!userId) return null;
    return db.users[userId] || null;
  }

  restoreSessionUser() {
    const db = loadDb();
    const user = this._getAuthedUser(db);
    if (!user) return null;
    return buildPublicUser({ ...user, justGrantedBonus: false });
  }

  // ---- 1. MOCK AUTH & OTP ----
  async requestOtp({ mode = 'register', email = '', phone = '', identifier = '' } = {}) {
    await waitAbortable(180);
    const db = loadDb();
    const normalizedMode = mode === 'login' ? 'login' : 'register';
    let targetEmail = normalizeEmail(email);
    let targetPhone = normalizePhone(phone);

    if (normalizedMode === 'login') {
      const idRaw = String(identifier || email || phone || '').trim();
      if (!idRaw) {
        return { ok: false, status: 400, error: 'Vui lòng nhập email hoặc số điện thoại đã đăng ký.' };
      }
      const asEmail = normalizeEmail(idRaw);
      const asPhone = normalizePhone(idRaw);
      const existingId = db.emailIndex[asEmail] || db.phoneIndex[asPhone];
      if (!existingId || !db.users[existingId]) {
        return {
          ok: false,
          status: 404,
          error: 'Không tìm thấy tài khoản này. Bạn hãy chọn "Tạo tài khoản & nhận 500.000đ".',
        };
      }
      const existingUser = db.users[existingId];
      targetEmail = existingUser.email;
      targetPhone = existingUser.phone;
    } else {
      if (!isValidEmail(targetEmail)) {
        return { ok: false, status: 400, error: 'Vui lòng nhập địa chỉ email hợp lệ.' };
      }
      if (!isValidPhone(targetPhone)) {
        return { ok: false, status: 400, error: 'Vui lòng nhập số điện thoại Việt Nam hợp lệ (9–11 số).' };
      }
      if (db.emailIndex[targetEmail] || db.phoneIndex[targetPhone]) {
        return {
          ok: false,
          status: 409,
          code: 'ACCOUNT_EXISTS',
          error: 'Email hoặc số điện thoại này đã có tài khoản. Vui lòng chọn "Đã có tài khoản" để đăng nhập.',
        };
      }
    }

    const challengeId = `otp_${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 6)}`;
    const demoOtpCode = String(Math.floor(100000 + Math.random() * 900000));
    db.challenges[challengeId] = {
      challengeId,
      mode: normalizedMode,
      email: targetEmail,
      phone: targetPhone,
      code: demoOtpCode,
      createdAt: Date.now(),
      expiresAt: Date.now() + 5 * 60 * 1000,
    };
    saveDb(db);

    return {
      ok: true,
      status: 200,
      challengeId,
      maskedTarget: maskContact(targetEmail || targetPhone),
      demoMode: true,
      demoOtpCode,
      expiresInSec: 300,
    };
  }

  async resendOtp(challengeId) {
    await waitAbortable(140);
    const db = loadDb();
    const challenge = db.challenges[challengeId];
    if (!challenge) {
      return { ok: false, status: 404, error: 'Phiên OTP đã hết hạn. Vui lòng gửi lại.' };
    }
    const nextCode = String(Math.floor(100000 + Math.random() * 900000));
    challenge.code = nextCode;
    challenge.expiresAt = Date.now() + 5 * 60 * 1000;
    saveDb(db);
    return {
      ok: true,
      status: 200,
      challengeId,
      maskedTarget: maskContact(challenge.email || challenge.phone),
      demoMode: true,
      demoOtpCode: nextCode,
    };
  }

  async verifyOtp({ challengeId, code } = {}) {
    await waitAbortable(200);
    const db = loadDb();
    const challenge = db.challenges[challengeId];
    if (!challenge) {
      return { ok: false, status: 404, error: 'Phiên xác thực OTP không tồn tại hoặc đã hết hạn.' };
    }
    if (Date.now() > challenge.expiresAt) {
      delete db.challenges[challengeId];
      saveDb(db);
      return { ok: false, status: 400, error: 'Mã OTP đã hết hạn. Vui lòng bấm gửi lại mã.' };
    }
    const cleanCode = String(code || '').replace(/\D+/g, '');
    if (cleanCode !== challenge.code) {
      return { ok: false, status: 400, error: 'Mã OTP chưa chính xác. Vui lòng kiểm tra lại.' };
    }

    let user = null;
    let justGrantedBonus = false;
    if (challenge.mode === 'login') {
      const uid = db.emailIndex[challenge.email] || db.phoneIndex[challenge.phone];
      user = db.users[uid] || null;
      if (!user) {
        return { ok: false, status: 404, error: 'Tài khoản không tồn tại.' };
      }
    } else {
      const uid = `usr_${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 6)}`;
      justGrantedBonus = true;
      user = {
        id: uid,
        email: challenge.email,
        phone: challenge.phone,
        credits: MOCK_CREDIT_POLICY.signupBonusCredits,
        heldCredits: 0,
        bonusCreditsGranted: MOCK_CREDIT_POLICY.signupBonusCredits,
        fullPackageActive: false,
        fullPackageProjectIds: [],
        chargedTaskIds: [],
        createdAt: new Date().toISOString(),
      };
      db.users[uid] = user;
      db.emailIndex[user.email] = uid;
      db.phoneIndex[user.phone] = uid;
    }

    delete db.challenges[challengeId];
    const token = `mock_tok_${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 10)}`;
    db.sessions[token] = user.id;
    saveDb(db);
    this.setToken(token);

    const publicUser = buildPublicUser({ ...user, justGrantedBonus });
    return {
      ok: true,
      status: 200,
      demoMode: true,
      token,
      user: publicUser,
      email: publicUser.email,
      phone: publicUser.phone,
      credits: publicUser.credits,
      fullPackageActive: publicUser.fullPackageActive,
      fullPackageProjectIds: publicUser.fullPackageProjectIds,
      grantedBonus: justGrantedBonus,
      bonusCredits: justGrantedBonus ? MOCK_CREDIT_POLICY.signupBonusCredits : 0,
      paymentGatewayMode: 'demo',
    };
  }

  // ---- 2. STAGE ACCESS AUTHORIZATION (STAGES 01–10) ----
  async authorizeStage(stageId, { action = 'view', projectId = 'default' } = {}) {
    const safeStage = Math.max(1, Math.min(10, Math.floor(Number(stageId) || 1)));
    const requiresAuth = safeStage >= 3 || (safeStage === 2 && action === 'build_3d');
    const db = loadDb();
    const user = this._getAuthedUser(db);

    if (requiresAuth && !user) {
      return {
        ok: false,
        allowed: false,
        status: 401,
        code: 'AUTH_REQUIRED',
        error: 'Vui lòng đăng ký hoặc đăng nhập để mở khóa mô hình 3D và các giai đoạn thiết kế.',
      };
    }

    return {
      ok: true,
      allowed: true,
      status: 200,
      stageId: safeStage,
      projectId,
      user: user ? buildPublicUser(user) : null,
    };
  }

  // ---- 3. CREDITS, TASK HOLD/COMMIT/RELEASE & MOCK QR BILLING ----
  async fetchAccountState() {
    const db = loadDb();
    const user = this._getAuthedUser(db);
    if (!user) return { ok: false, status: 401, code: 'UNAUTHORIZED' };
    return { ok: true, status: 200, user: buildPublicUser(user) };
  }

  async estimateTask({
    taskType = 'stage2_build_3d',
    stageId = 2,
    projectId = 'default',
    prompt = '',
    isMajorChange = false,
    localToolHandled = false,
  } = {}) {
    if (localToolHandled) {
      return {
        ok: true,
        status: 200,
        estimatedCredits: 0,
        estimatedVnd: 0,
        requiresConfirmation: false,
        estimatedDuration: 'Tức thì',
        title: 'Chỉnh sửa trực tiếp miễn phí',
      };
    }

    const lower = String(prompt || '').toLowerCase();
    let credits = MOCK_CREDIT_POLICY.stage2Build3DCostCredits;
    let title = 'Dựng mô hình 3D ngoại thất';
    let duration = '15–25 giây (Mô phỏng Demo)';

    if (taskType === 'heavy_ai_task' || isMajorChange) {
      if (lower.includes('4k') || lower.includes('render')) {
        credits = 220;
        title = 'Render phối cảnh chất lượng cao';
      } else if (lower.includes('kết cấu') || lower.includes('mep')) {
        credits = 260;
        title = 'Tính toán chuyên sâu Kết cấu / MEP';
      } else {
        credits = 280;
        title = 'Thiết kế lại kiến trúc tổng thể';
      }
      duration = '20–35 giây (Mô phỏng Demo)';
    }

    const db = loadDb();
    const user = this._getAuthedUser(db);
    const coveredByFullPackage =
      stageId >= 5 &&
      Boolean(
        user?.fullPackageActive || (user?.fullPackageProjectIds || []).includes(projectId)
      );
    const finalCredits = coveredByFullPackage ? 0 : credits;

    return {
      ok: true,
      status: 200,
      title,
      estimatedCredits: finalCredits,
      estimatedVnd: finalCredits * MOCK_CREDIT_POLICY.creditToVndRate,
      estimatedDuration: duration,
      requiresConfirmation: finalCredits > 0,
      coveredByFullPackage,
    };
  }

  async holdTaskCredits({
    taskId,
    taskType = 'stage2_build_3d',
    stageId = 2,
    projectId = 'default',
    approvedMaxCredits = MOCK_CREDIT_POLICY.stage2Build3DCostCredits,
  } = {}) {
    const db = loadDb();
    const user = this._getAuthedUser(db);
    if (!user) return { ok: false, status: 401, code: 'UNAUTHORIZED', error: 'Vui lòng đăng nhập.' };

    const safeTaskId = String(taskId || `task_${Date.now()}`);
    if ((user.chargedTaskIds || []).includes(safeTaskId)) {
      return {
        ok: true,
        status: 200,
        alreadyCharged: true,
        heldCredits: 0,
        user: buildPublicUser(user),
      };
    }

    const required = Math.max(0, Math.round(Number(approvedMaxCredits) || 0));
    const available = Math.max(0, (user.credits || 0) - (user.heldCredits || 0));
    if (available < required) {
      return {
        ok: false,
        status: 402,
        code: 'INSUFFICIENT_CREDITS',
        credits: available,
        requiredCredits: required,
        user: buildPublicUser(user),
        error: `Số dư hiện tại (${available} credit) không đủ cho tác vụ (${required} credit).`,
      };
    }

    user.heldCredits = (user.heldCredits || 0) + required;
    db.holds[safeTaskId] = {
      taskId: safeTaskId,
      userId: user.id,
      taskType,
      stageId,
      projectId,
      amount: required,
      createdAt: Date.now(),
    };
    saveDb(db);

    return {
      ok: true,
      status: 200,
      alreadyCharged: false,
      heldCredits: required,
      user: buildPublicUser(user),
    };
  }

  async commitTaskCredits(taskId) {
    const db = loadDb();
    const user = this._getAuthedUser(db);
    if (!user) return { ok: false, status: 401 };
    const hold = db.holds[taskId];
    if (!hold || hold.userId !== user.id) {
      return { ok: true, status: 200, deductedCredits: 0, user: buildPublicUser(user) };
    }
    const amt = Math.max(0, Number(hold.amount) || 0);
    user.heldCredits = Math.max(0, (user.heldCredits || 0) - amt);
    user.credits = Math.max(0, (user.credits || 0) - amt);
    user.chargedTaskIds = Array.from(new Set([...(user.chargedTaskIds || []), taskId]));
    delete db.holds[taskId];
    saveDb(db);
    return {
      ok: true,
      status: 200,
      deductedCredits: amt,
      user: buildPublicUser(user),
    };
  }

  async releaseTaskCredits(taskId) {
    const db = loadDb();
    const user = this._getAuthedUser(db);
    if (!user) return { ok: false, status: 401 };
    const hold = db.holds[taskId];
    if (hold && hold.userId === user.id) {
      user.heldCredits = Math.max(0, (user.heldCredits || 0) - (Number(hold.amount) || 0));
      delete db.holds[taskId];
      saveDb(db);
    }
    return { ok: true, status: 200, user: buildPublicUser(user) };
  }

  async createOrder({ kind = 'topup', packId, customAmountVnd, projectId = 'default' } = {}) {
    await waitAbortable(180);
    const db = loadDb();
    const user = this._getAuthedUser(db);
    if (!user) return { ok: false, status: 401, error: 'Vui lòng đăng nhập để tạo đơn thanh toán.' };

    let amountVnd = 0;
    let creditsGranted = 0;
    let label = '';

    if (kind === 'full_package') {
      amountVnd = MOCK_CREDIT_POLICY.fullPackageVnd;
      creditsGranted = MOCK_CREDIT_POLICY.fullPackageCredits;
      label = 'Gói thiết kế hoàn chỉnh (GĐ 05–10)';
    } else if (packId) {
      const pack = MOCK_CREDIT_POLICY.topupPackages.find((p) => p.id === packId);
      if (!pack) return { ok: false, status: 400, error: 'Gói nạp không hợp lệ.' };
      amountVnd = pack.amountVnd;
      creditsGranted = pack.credits;
      label = `Nạp ${pack.label}`;
    } else {
      amountVnd = Math.floor(Number(customAmountVnd) || 0);
      if (amountVnd < 50000) {
        return { ok: false, status: 400, error: 'Số tiền nạp tối thiểu là 50.000đ.' };
      }
      creditsGranted = Math.floor(amountVnd / MOCK_CREDIT_POLICY.creditToVndRate);
      label = `Nạp ${creditsGranted.toLocaleString('vi-VN')} credit`;
    }

    const orderId = `ORD-${Date.now().toString(36).toUpperCase()}`;
    const order = {
      orderId,
      userId: user.id,
      kind,
      projectId,
      label,
      amountVnd,
      creditsGranted,
      status: 'pending',
      paymentGatewayMode: 'demo',
      bankName: 'Vietcombank (Demo)',
      bankAccountNo: '0123456789',
      bankAccountName: 'AI ARCHITECT STUDIO',
      transferContent: `${orderId}`,
      qrImageUrl: buildMockQrSvgDataUrl(orderId, amountVnd),
      createdAt: new Date().toISOString(),
    };

    db.orders[orderId] = order;
    saveDb(db);

    return { ok: true, status: 200, order };
  }

  async checkOrderStatus(orderId) {
    const db = loadDb();
    const user = this._getAuthedUser(db);
    const order = db.orders[orderId];
    if (!order) return { ok: false, status: 404, error: 'Không tìm thấy đơn thanh toán.' };
    return {
      ok: true,
      status: 200,
      order,
      user: user ? buildPublicUser(user) : null,
    };
  }

  async confirmDemoOrder(orderId) {
    await waitAbortable(260);
    const db = loadDb();
    const user = this._getAuthedUser(db);
    if (!user) return { ok: false, status: 401, error: 'Phiên đăng nhập đã hết hạn.' };
    const order = db.orders[orderId];
    if (!order || order.userId !== user.id) {
      return { ok: false, status: 404, error: 'Không tìm thấy đơn thanh toán.' };
    }

    if (order.status !== 'paid') {
      order.status = 'paid';
      order.paidAt = new Date().toISOString();
      if (order.kind === 'full_package') {
        user.fullPackageActive = true;
        user.fullPackageProjectIds = Array.from(
          new Set([...(user.fullPackageProjectIds || []), order.projectId || 'default'])
        );
      } else {
        user.credits = (user.credits || 0) + (Number(order.creditsGranted) || 0);
      }
      saveDb(db);
    }

    return {
      ok: true,
      status: 200,
      order,
      user: buildPublicUser(user),
    };
  }

  // ---- 4. SHARED 10-STAGE AI SIMULATION ENGINE (ZERO GEMINI API CALLS) ----
  getStageSimulationPlan(stageId) {
    const id = Math.max(1, Math.min(10, Number(stageId) || 1));
    return STAGE_SIMULATION_PLANS[id] || STAGE_SIMULATION_PLANS[1];
  }

  async generateExterior2D({ requirements = {}, customPrompt = '', attachments = [], templateId = null, signal } = {}) {
    const payload = {
      task: 'stage2_2d',
      landWidth: requirements.landWidth,
      landLength: requirements.landLength,
      floors: requirements.floors,
      bedrooms: requirements.bedrooms,
      style: requirements.style,
      customPrompt: String(customPrompt || '').trim(),
      templateId: templateId || null,
      attachmentCount: (attachments || []).length,
    };
    const hash = makeHash(payload);
    const db = loadDb();
    if (db.simulationCache[hash]) {
      return { ...db.simulationCache[hash], fromCache: true, hash };
    }

    const asset = pickLocalExteriorAsset({
      requirements,
      customPrompt,
      preferredTemplateId: templateId,
    });

    await waitAbortable(2200, signal);

    const result = {
      hash,
      mode: 'mock',
      imageUrl: asset.image,
      templateId: asset.id,
      label: customPrompt
        ? `Phối cảnh 2D theo ý tưởng riêng (${asset.name})`
        : `Phối cảnh 2D · ${asset.name}`,
      summary: customPrompt
        ? `Đã tổng hợp thông số ${requirements.landWidth || 5}×${requirements.landLength || 20}m (${requirements.floors || 3} tầng, ${requirements.style || 'Hiện đại'}) và ý tưởng của bạn để dựng phương án ngoại thất 2D.`
        : `Đã tạo phương án ngoại thất 2D đồng bộ theo mẫu ${asset.name}.`,
      payloadSent: payload,
    };
    db.simulationCache[hash] = result;
    saveDb(db);
    return { ...result, fromCache: false };
  }

  async generateExterior3D({ requirements = {}, exterior = {}, selectedDesignTemplate = null, signal } = {}) {
    const payload = {
      task: 'stage2_3d',
      specs: {
        landWidth: requirements.landWidth,
        landLength: requirements.landLength,
        floors: requirements.floors,
        bedrooms: requirements.bedrooms,
        style: requirements.style,
      },
      exterior: {
        source: exterior.source || 'template',
        previewTemplateId: exterior.previewTemplateId || null,
        customPrompt: exterior.customPrompt || '',
        roofType: exterior.roofType || '',
        facadeMaterial: exterior.facadeMaterial || '',
      },
      templateId: selectedDesignTemplate?.templateId || null,
    };
    const hash = makeHash(payload);
    const db = loadDb();
    if (db.simulationCache[hash]) {
      return { ...db.simulationCache[hash], fromCache: true, hash };
    }

    await waitAbortable(2000, signal);

    const result = {
      hash,
      mode: 'mock',
      ready3D: true,
      payloadSent: payload,
    };
    db.simulationCache[hash] = result;
    saveDb(db);
    return { ...result, fromCache: false };
  }

  async simulateStageDesign(stageId, { state = {}, speed = 1, onStep, signal } = {}) {
    const plan = this.getStageSimulationPlan(stageId);
    const speedMult = speed === 3 ? 3 : 1;
    const stepMs = Math.max(180, Math.round(plan.durationMs / plan.steps.length / speedMult));

    for (let i = 0; i < plan.steps.length; i += 1) {
      if (typeof onStep === 'function') {
        onStep({
          stageId: plan.stageId,
          stepIndex: i,
          totalSteps: plan.steps.length,
          stepLabel: plan.steps[i],
          progress: Math.round(((i + 0.5) / plan.steps.length) * 100),
        });
      }
      await waitAbortable(stepMs, signal);
    }

    const req = state.requirements || {};
    return {
      ok: true,
      mode: 'mock',
      stageId: plan.stageId,
      code: plan.code,
      completedAt: new Date().toISOString(),
      specsSnapshot: {
        landWidth: req.landWidth || 5,
        landLength: req.landLength || 20,
        floors: req.floors || 3,
        bedrooms: req.bedrooms || 3,
        style: req.style || 'Hiện đại',
      },
    };
  }

  // ---- 5. KEYWORD & PROJECT-STATE CHAT ENGINE ACROSS STAGES 03–10 ----
  evaluateStageChatResponse({ prompt = '', stageId = 3, state = {}, budget = null, boq = null } = {}) {
    const text = String(prompt || '').trim();
    const lower = text.toLowerCase();
    const req = state.requirements || {};
    const stageMeta = WORKFLOW_STAGES[Math.max(0, Math.min(9, stageId - 1))];
    const nextStage = Math.min(10, stageId + 1);
    const nextMeta = WORKFLOW_STAGES[nextStage - 1];
    const statePatch = {};
    const appliedNotes = [];
    let markStaleFromStage = null;

    // Stage 03 — Budget tier & cost analysis keywords
    if (stageId === 3 || lower.includes('ngân sách') || lower.includes('gói hoàn thiện') || lower.includes('tiết kiệm') || lower.includes('cao cấp')) {
      let targetTierId = null;
      if (lower.includes('tiết kiệm') || lower.includes('cơ bản') || lower.includes('giảm chi phí')) {
        targetTierId = BUDGET_TIERS[0]?.id || 'saving';
      } else if (lower.includes('cao cấp') || lower.includes('sang trọng') || lower.includes('luxury')) {
        targetTierId = BUDGET_TIERS[2]?.id || 'premium';
      } else if (lower.includes('tiêu chuẩn') || lower.includes('trung bình')) {
        targetTierId = BUDGET_TIERS[1]?.id || 'standard';
      }
      if (targetTierId && targetTierId !== state.budget?.tierId) {
        const tierObj = BUDGET_TIERS.find((t) => t.id === targetTierId);
        statePatch.budget = { ...(state.budget || {}), tierId: targetTierId };
        appliedNotes.push(`chuyển sang gói hoàn thiện ${tierObj?.label || targetTierId}`);
        markStaleFromStage = 3;
      }
    }

    // Stage 05 — BIM parameters & view controls
    if (stageId === 5 || lower.includes('mặt cắt') || lower.includes('tách tầng') || lower.includes('ẩn mái') || lower.includes('đo kích thước')) {
      const nextBim = { ...(state.bim || {}), params: { ...(state.bim?.params || {}) } };
      let bimChanged = false;
      if (lower.includes('mặt cắt')) {
        nextBim.sectionCut = !lower.includes('tắt');
        appliedNotes.push(nextBim.sectionCut ? 'bật mặt cắt 3D' : 'tắt mặt cắt 3D');
        bimChanged = true;
      }
      if (lower.includes('tách tầng') || lower.includes('nổ tầng')) {
        nextBim.exploded = !lower.includes('tắt');
        appliedNotes.push(nextBim.exploded ? 'bật chế độ tách tầng BIM' : 'thu gọn mô hình về nguyên khối');
        bimChanged = true;
      }
      if (lower.includes('ẩn mái') || lower.includes('hiện mái')) {
        nextBim.hideRoof = lower.includes('ẩn mái');
        appliedNotes.push(nextBim.hideRoof ? 'ẩn mái để quan sát không gian bên trong' : 'hiển thị lại phần mái');
        bimChanged = true;
      }
      if (lower.includes('đo kích thước') || lower.includes('đo khoảng cách')) {
        nextBim.measureMode = !lower.includes('tắt');
        appliedNotes.push(nextBim.measureMode ? 'kích hoạt công cụ đo 2 điểm trên 3D' : 'tắt chế độ đo');
        bimChanged = true;
      }
      const heightMatch = lower.match(/cao\s*tầng\s*(\d(?:[.,]\d)?)|trần\s*cao\s*(\d(?:[.,]\d)?)/);
      if (heightMatch) {
        const hVal = Number((heightMatch[1] || heightMatch[2]).replace(',', '.'));
        if (hVal >= 2.8 && hVal <= 4.6) {
          nextBim.params.floorHeight = hVal;
          appliedNotes.push(`điều chỉnh chiều cao tầng thành ${hVal}m`);
          bimChanged = true;
          markStaleFromStage = 5;
        }
      }
      if (bimChanged) statePatch.bim = nextBim;
    }

    // Stage 06 — Interior room & style switching
    if (stageId === 6 || lower.includes('nội thất') || lower.includes('phòng khách') || lower.includes('bếp') || lower.includes('phòng ngủ')) {
      const nextInterior = { ...(state.interior || {}) };
      let intChanged = false;
      const roomMatch = INTERIOR_ROOMS.find((r) => lower.includes(r.name.toLowerCase()));
      if (roomMatch) {
        nextInterior.activeRoomId = roomMatch.id;
        appliedNotes.push(`chuyển phối cảnh sang ${roomMatch.name}`);
        intChanged = true;
      }
      if (lower.includes('tối giản') || lower.includes('minimal')) {
        nextInterior.style = 'Tối giản hiện đại';
        appliedNotes.push('đổi phong cách nội thất sang Tối giản hiện đại');
        intChanged = true;
      } else if (lower.includes('ấm cúng') || lower.includes('gỗ') || lower.includes('japandi')) {
        nextInterior.style = 'Japandi gỗ ấm';
        appliedNotes.push('đổi phong cách nội thất sang Japandi gỗ ấm');
        intChanged = true;
      } else if (lower.includes('sang trọng') || lower.includes('luxury')) {
        nextInterior.style = 'Luxury đương đại';
        appliedNotes.push('đổi phong cách nội thất sang Luxury đương đại');
        intChanged = true;
        markStaleFromStage = 6;
      }
      if (intChanged) statePatch.interior = nextInterior;
    }

    // Stage 07 — Structural foundation & concrete grade
    if (stageId === 7 || lower.includes('móng') || lower.includes('bê tông') || lower.includes('kết cấu')) {
      const nextStruct = { ...(state.structure || {}) };
      let structChanged = false;
      if (lower.includes('móng cọc')) {
        nextStruct.foundationType = 'coc';
        appliedNotes.push('chuyển phương án móng sang Móng cọc ép BTCT');
        structChanged = true;
      } else if (lower.includes('móng băng')) {
        nextStruct.foundationType = 'bang';
        appliedNotes.push('chuyển phương án móng sang Móng băng 2 phương');
        structChanged = true;
      } else if (lower.includes('móng đơn')) {
        nextStruct.foundationType = 'don';
        appliedNotes.push('chuyển phương án móng sang Móng đơn gia cố giằng');
        structChanged = true;
      }
      if (lower.includes('b30') || lower.includes('m350')) {
        nextStruct.concreteGrade = 'B30 (M350)';
        appliedNotes.push('nâng cấp mác bê tông B30 (M350)');
        structChanged = true;
      } else if (lower.includes('b25') || lower.includes('m300')) {
        nextStruct.concreteGrade = 'B25 (M300)';
        appliedNotes.push('chọn mác bê tông chuẩn B25 (M300)');
        structChanged = true;
      }
      if (structChanged) {
        statePatch.structure = nextStruct;
        markStaleFromStage = 7;
      }
    }

    // Stage 08 — MEP systems
    if (stageId === 8 || lower.includes('điện') || lower.includes('nước') || lower.includes('mep') || lower.includes('điều hòa') || lower.includes('mặt trời')) {
      const nextMep = { ...(state.mep || {}) };
      let mepChanged = false;
      if (lower.includes('nước') || lower.includes('thoát nước')) {
        nextMep.activeSystem = 'water';
        appliedNotes.push('hiển thị lớp hệ thống Cấp & Thoát nước');
        mepChanged = true;
      } else if (lower.includes('điều hòa') || lower.includes('thông gió') || lower.includes('hvac')) {
        nextMep.activeSystem = 'hvac';
        appliedNotes.push('hiển thị lớp Điều hòa & Thông gió');
        mepChanged = true;
      } else if (lower.includes('điện') || lower.includes('chiếu sáng') || lower.includes('mặt trời')) {
        nextMep.activeSystem = 'electric';
        appliedNotes.push('hiển thị lớp Cấp điện & Chiếu sáng');
        mepChanged = true;
      }
      if (mepChanged) statePatch.mep = nextMep;
    }

    // Stage 09 — BOQ & cost optimization
    if (stageId === 9 || lower.includes('dự toán') || lower.includes('bóc tách') || lower.includes('tối ưu')) {
      if (lower.includes('tối ưu') || lower.includes('giảm giá') || lower.includes('tiết kiệm')) {
        statePatch.boqOptimized = true;
        appliedNotes.push('bật phương án tối ưu vật tư giúp giảm ~8% chi phí BOQ');
      } else if (lower.includes('tiêu chuẩn') || lower.includes('nguyên bản')) {
        statePatch.boqOptimized = false;
        appliedNotes.push('khôi phục bảng bóc tách khối lượng tiêu chuẩn');
      }
    }

    // Stage 10 — Documentation review & export
    if (stageId === 10 && (lower.includes('kiểm duyệt') || lower.includes('xác nhận') || lower.includes('duyệt hồ sơ'))) {
      statePatch.docs = { ...(state.docs || {}), reviewStatus: 'verified' };
      appliedNotes.push('chuyển trạng thái bộ hồ sơ thi công sang Đã kiểm duyệt');
    }

    // Build rich, project-aware Vietnamese reply
    const budgetText = budget
      ? `${(budget.minM / 1000).toFixed(2).replace('.', ',')} – ${(budget.maxM / 1000).toFixed(2).replace('.', ',')} tỷ đ (${budget.totalFloorArea} m² sàn)`
      : `${req.landWidth || 5}×${req.landLength || 20}m · ${req.floors || 3} tầng`;

    let replyText = '';
    if (appliedNotes.length > 0) {
      replyText = `Đã cập nhật theo yêu cầu của bạn: ${appliedNotes.join('; ')}. Toàn bộ dữ liệu dự án (${req.landWidth || 5}×${req.landLength || 20}m, ${req.floors || 3} tầng) và dự toán hiện tại (${budgetText}) đã được đồng bộ.`;
    } else if (stageId === 3) {
      replyText = `Ngân sách sơ bộ hiện tại cho nhà ${req.landWidth || 5}×${req.landLength || 20}m (${req.floors || 3} tầng) ước tính ${budgetText}. Bạn có thể nhắn "chuyển sang gói tiết kiệm / cao cấp" hoặc nhấp từng hạng mục trên mô hình 3D để xem chi tiết.`;
    } else if (stageId === 5) {
      replyText = `Mô hình 3D/BIM đang đồng bộ ở tỷ lệ thực ${req.landWidth || 5}×${req.landLength || 20}m (${req.floors || 3} tầng). Bạn có thể thử lệnh "bật mặt cắt", "tách tầng", "ẩn mái" hoặc dùng thước đo 2 điểm trực tiếp trên mô hình.`;
    } else if (stageId === 6) {
      replyText = `Phối cảnh nội thất đang bám sát mặt bằng công năng ${req.floors || 3} tầng. Bạn có thể yêu cầu đổi sang phòng khách, phòng bếp, phòng ngủ hoặc đổi phong cách (Tối giản / Japandi / Luxury).`;
    } else if (stageId === 7) {
      replyText = `Hệ kết cấu hiện tại đang tính cho quy mô ${req.floors || 3} tầng (${state.structure?.concreteGrade || 'B25'}). Bạn có thể nhắn "đổi sang móng cọc / móng băng" hoặc "nâng bê tông B30" để cập nhật ngay mô hình và dự toán.`;
    } else if (stageId === 8) {
      replyText = `Hệ thống cơ điện MEP đã bố trí theo đúng vị trí bếp, WC và các phòng. Bạn có thể yêu cầu kiểm tra riêng lớp "điện chiếu sáng", "cấp thoát nước" hoặc "điều hòa thông gió".`;
    } else if (stageId === 9) {
      const boqTotal = boq?.grandTotalM
        ? `${(boq.grandTotalM / 1000).toFixed(2).replace('.', ',')} tỷ đ`
        : budgetText;
      replyText = `Tổng dự toán bóc tách BOQ hiện tại là ${boqTotal}. Bạn có thể nhắn "tối ưu chi phí" để AI đề xuất phương án tiết kiệm vật tư hoặc điều chỉnh hạng mục trực tiếp bên phải.`;
    } else if (stageId === 10) {
      replyText = `Bộ hồ sơ kỹ thuật 10 giai đoạn cho dự án #${state.projectCode || 'ARC-000128'} đã đồng bộ đầy đủ kiến trúc, kết cấu, MEP và BOQ. Bạn có thể xem trước từng tập bản vẽ hoặc tải xuống ngay bên phải.`;
    } else {
      replyText = `Đã ghi nhận yêu cầu "${text}" tại ${stageMeta?.code || '01'}. ${stageMeta?.title || 'Thiết kế'} và đồng bộ với toàn bộ hồ sơ dự án.`;
    }

    return {
      replyText,
      statePatch,
      appliedNotes,
      markStaleFromStage,
      cta:
        stageId < 10
          ? { label: `Tiếp tục ${nextMeta.code}. ${nextMeta.title} →`, targetStage: nextStage }
          : null,
    };
  }

  // ---- 6. SHARED WORKSPACE, HISTORY & VERSION PERSISTENCE (LocalStorage) ----
  saveWorkspaceSnapshot(state) {
    if (!state) return;
    const payload = {
      savedAt: Date.now(),
      projectCode: state.projectCode,
      projectTitle: state.projectTitle,
      viewMode: state.viewMode,
      currentStage: state.currentStage,
      completedStages: state.completedStages,
      staleStages: state.staleStages,
      rightViewTab: state.rightViewTab,
      selectedTemplateId: state.selectedTemplateId,
      selectedDesignTemplate: state.selectedDesignTemplate,
      stage1Flow: state.stage1Flow,
      requirements: state.requirements,
      exterior: state.exterior,
      budget: state.budget,
      floorplan: state.floorplan,
      bim: state.bim,
      interior: state.interior,
      structure: state.structure,
      mep: state.mep,
      boqOptimized: state.boqOptimized,
      docs: state.docs,
      studio: {
        selectedPart: state.studio?.selectedPart || 'facade',
        lightingMode: state.studio?.lightingMode || 'daylight',
        partMaterials: state.studio?.partMaterials,
      },
      messages: (state.messages || []).slice(-60),
      versions: (state.versions || []).slice(0, 10),
    };
    writeStorage(WORKSPACE_KEY, payload);
  }

  loadWorkspaceSnapshot() {
    return readStorage(WORKSPACE_KEY);
  }

  clearWorkspaceSnapshot() {
    removeStorage(WORKSPACE_KEY);
  }

  resetAllMockData() {
    removeStorage(DB_KEY);
    removeStorage(WORKSPACE_KEY);
    removeStorage(SESSION_KEY);
    this.activeToken = null;
  }
}

export const mockBackendService = new UnifiedMockBackendService();
