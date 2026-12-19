import crypto from 'crypto';
import type { NextFunction, Request, Response } from 'express';
import {
  hasProjectFullPackage,
  ledger,
  otpRateLimiter,
  projectRepo,
  sessions,
} from './billingStore.ts';
import { resolveProjectDir, sanitizePublicAiSynthesis } from './cadfabricAdapter.ts';
import { cadfabricRpc } from './cadfabricRpc.ts';
import {
  OTP_MAX_PER_WINDOW,
  OTP_RATE_WINDOW_MS,
  OTP_RESEND_COOLDOWN_MS,
  SESSION_TTL_MS,
} from './config.ts';
import type { AccountRecord, AuthedRequest } from './types.ts';

export function sanitizeJobSnap(snap: any) {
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

export function readCookie(req: Request, name: string): string {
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

export function appendCookie(res: Response, name: string, value: string, maxAgeSec: number): void {
  const encoded = encodeURIComponent(value);
  res.append('Set-Cookie', `${name}=${encoded}; Path=/; HttpOnly; SameSite=Lax; Max-Age=${maxAgeSec}`);
}

export function getOptionalAuthedAccount(req: Request): AccountRecord | null {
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

export function syncAuthCookieFromBearer(req: Request, res?: Response): void {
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

export function resolveProjectOwnerKey(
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

export function ensureCadFabricProjectOwnerRecord(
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
  if (existingByCode) {
    if (existingByCode.meta.cadfabricProjectId !== cadfabricProjectId) {
      try {
        projectRepo.upsertSnapshot(code, ownerKey, {
          meta: {
            cadfabricProjectId,
            activeRev: rev || existingByCode.meta.activeRev || 'rev1',
          },
          snapshot: {
            ...(existingByCode.snapshot || {}),
            cadfabricRef: { active: true, projectId: cadfabricProjectId, rev: rev || 'rev1' },
          },
        });
      } catch {
        // non-fatal
      }
    }
    return;
  }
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

export function evaluateStageAccess(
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

export function requireAuth(req: AuthedRequest, res: Response, next: NextFunction): void {
  const header = String(req.headers.authorization || '');
  const bearerToken = header.startsWith('Bearer ') ? header.slice(7).trim() : '';
  const cookieToken = !bearerToken ? readCookie(req, 'aa_auth_token') : '';
  const token = bearerToken || cookieToken;
  if (!token) {
    res.status(401).json({ ok: false, code: 'UNAUTHORIZED', error: 'Vui lòng đăng nhập để tiếp tục.' });
    return;
  }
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

export function checkOtpRateLimit(rateKey: string): { allowed: boolean; waitSec?: number; error?: string } {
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

export async function dispatchLiveOtp(target: { email: string; phone: string; code: string }): Promise<void> {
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

const autoSovereignMetaByParent = new Map<string, { ownerKey: string; payload: any; createdAt: number }>();
const autoSovereignJobByParent = new Map<string, any>();

export function registerAutoSovereignJobMeta(jobId: string, ownerKey: string, payload: any): void {
  autoSovereignMetaByParent.set(jobId, { ownerKey, payload, createdAt: Date.now() });
  if (autoSovereignMetaByParent.size > 200) {
    const cutoff = Date.now() - 4 * 60 * 60 * 1000;
    for (const [k, v] of autoSovereignMetaByParent.entries()) {
      if (v.createdAt < cutoff) {
        autoSovereignMetaByParent.delete(k);
        autoSovereignJobByParent.delete(k);
      }
    }
  }
}

export function ensureAutoSovereignForBuildJob(job: any) {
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
  const wantsAutoSovereign =
    meta?.payload?.autoSovereign === true || process.env.AI_ARCHITECT_AUTO_SOVEREIGN === '1';
  if (!pid || !wantsAutoSovereign) {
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
      ownerKey: meta.ownerKey,
      timeoutMs: 5400000,
    }
  );
  autoSovereignJobByParent.set(job.jobId, sovJob);
  return sovJob;
}
