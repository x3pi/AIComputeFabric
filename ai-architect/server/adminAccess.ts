import crypto from 'crypto';
import type { NextFunction, Request, Response } from 'express';

/**
 * Admin-only gate for operator/debug data (backend timing telemetry, …).
 *
 * Allowed when either:
 *  - AA_ADMIN_TOKEN is set and the request carries it (header `X-Admin-Token`
 *    or `Authorization: Admin <token>`), or
 *  - the request comes straight from the loopback interface with no proxy
 *    headers (operator on the server machine itself).
 * A request relayed by a reverse proxy is never treated as local.
 */
const LOOPBACK = new Set(['127.0.0.1', '::1', '::ffff:127.0.0.1']);

function safeEqual(a: string, b: string): boolean {
  const ab = Buffer.from(a);
  const bb = Buffer.from(b);
  return ab.length === bb.length && crypto.timingSafeEqual(ab, bb);
}

export function isAdminRequest(req: Request): boolean {
  const expected = String(process.env.AA_ADMIN_TOKEN || '').trim();
  if (expected) {
    const auth = String(req.headers.authorization || '');
    const given = String(req.headers['x-admin-token'] || (auth.startsWith('Admin ') ? auth.slice(6) : '')).trim();
    if (given && safeEqual(given, expected)) return true;
  }
  const proxied = Boolean(req.headers['x-forwarded-for'] || req.headers['x-real-ip'] || req.headers.forwarded);
  return !proxied && LOOPBACK.has(String(req.socket.remoteAddress || ''));
}

export function requireAdmin(req: Request, res: Response, next: NextFunction): void {
  if (isAdminRequest(req)) {
    next();
    return;
  }
  res.status(403).json({ ok: false, error: 'Chỉ dành cho quản trị viên.' });
}
