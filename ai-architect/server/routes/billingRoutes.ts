import crypto from 'crypto';
import type { Express, Request, Response } from 'express';
import { requireAuth } from '../authMiddleware.ts';
import {
  applyPaidOrder,
  classifyArchitecturalTask,
  getHeldCreditsTotal,
  hasProjectFullPackage,
  isValidTaskId,
  ledger,
  persistLedger,
  pushLedgerTx,
  sanitizeProjectId,
  serializeOrder,
  serializeUser,
} from '../billingStore.ts';
import {
  CREDIT_TO_VND,
  CUSTOM_TOPUP_MAX_VND,
  CUSTOM_TOPUP_MIN_VND,
  FULL_PACKAGE_SPEC,
  IS_LIVE_PAYMENT_GATEWAY,
  TOPUP_CATALOG,
} from '../config.ts';
import type { AuthedRequest, PaymentOrderRecord } from '../types.ts';

export function registerBillingRoutes(app: Express): void {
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
}
