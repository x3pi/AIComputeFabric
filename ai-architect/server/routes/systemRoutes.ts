import type { Express, Request, Response } from 'express';
import {
  evaluateStageAccess,
  getOptionalAuthedAccount,
} from '../authMiddleware.ts';
import {
  sanitizeProjectId,
  serializeUser,
  sqliteStore,
} from '../billingStore.ts';
import { cadfabricRpc } from '../cadfabricRpc.ts';
import {
  CREDIT_TO_VND,
  CUSTOM_TOPUP_MAX_VND,
  CUSTOM_TOPUP_MIN_VND,
  FULL_PACKAGE_SPEC,
  IS_LIVE_OTP_PROVIDER,
  IS_LIVE_PAYMENT_GATEWAY,
  SIGNUP_BONUS_CREDITS,
  STAGE2_3D_COST_CREDITS,
  TOPUP_CATALOG,
} from '../config.ts';

export function registerSystemRoutes(app: Express): void {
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
}
