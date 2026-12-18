import crypto from 'crypto';
import type { Express, Request, Response } from 'express';
import {
  appendCookie,
  checkOtpRateLimit,
  dispatchLiveOtp,
  readCookie,
} from '../authMiddleware.ts';
import {
  findAccountByIdentifier,
  hashOtpCode,
  isValidEmail,
  isValidPhone,
  ledger,
  maskEmail,
  maskPhone,
  normalizePhone,
  otpChallenges,
  persistLedger,
  persistSessions,
  projectRepo,
  pushLedgerTx,
  serializeUser,
  sessions,
  sqliteStore,
} from '../billingStore.ts';
import {
  IS_LIVE_OTP_PROVIDER,
  OTP_MAX_ATTEMPTS,
  OTP_MAX_RESENDS,
  OTP_RESEND_COOLDOWN_MS,
  OTP_TTL_MS,
  SESSION_TTL_MS,
  SIGNUP_BONUS_CREDITS,
} from '../config.ts';
import type { OtpChallenge } from '../types.ts';

export function registerAuthRoutes(app: Express): void {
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
      const existingCount = projectRepo.listProjects(account.email).length;
      if (challenge.mode === 'register' || existingCount === 0) {
        projectRepo.claimGuestProjects(guestCookie, account.email, {
          skipEmptyDrafts: challenge.mode === 'login',
        });
      }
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
}
