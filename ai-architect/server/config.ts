import path from 'path';
import { fileURLToPath } from 'url';
import type { TopupPack } from './types.ts';

export const PORT = Number(process.env.PORT) || 3000;
export const IS_PROD = process.env.NODE_ENV === 'production';

// Resolve ai-architect/ root (one level up from server/)
export const APP_ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
export const DATA_DIR = path.resolve(APP_ROOT, '.data');
export const LEDGER_FILE = path.join(DATA_DIR, 'billing-ledger.json');
export const SESSIONS_FILE = path.join(DATA_DIR, 'auth-sessions.json');

// Authoritative server-side credit policy (1 credit = 500đ)
export const CREDIT_TO_VND = 500;
export const SIGNUP_BONUS_CREDITS = 1000; // 1.000 credit = 500.000đ (granted ONCE per eligible account)
export const STAGE2_3D_COST_CREDITS = 150; // Standard Task: 150 credit/lượt tiêu chuẩn
export const CUSTOM_TOPUP_MIN_VND = 50000;
export const CUSTOM_TOPUP_MAX_VND = 50000000;

export const TOPUP_CATALOG: Record<string, TopupPack> = {
  pack_200: { id: 'pack_200', label: 'Gói nạp 200 credit', credits: 200, amountVnd: 100000 },
  pack_500: { id: 'pack_500', label: 'Gói nạp 500 credit', credits: 500, amountVnd: 250000 },
  pack_1000: { id: 'pack_1000', label: 'Gói nạp 1.000 credit', credits: 1000, amountVnd: 500000 },
  pack_2000: { id: 'pack_2000', label: 'Gói nạp 2.000 credit', credits: 2000, amountVnd: 1000000 },
  pack_4000: { id: 'pack_4000', label: 'Gói nạp 4.000 credit', credits: 4000, amountVnd: 2000000 },
};

export const FULL_PACKAGE_SPEC = {
  id: 'full_package',
  label: 'GÓI THIẾT KẾ HOÀN CHỈNH',
  credits: 4000, // 2.000.000đ = tương đương 4.000 credit
  amountVnd: 2000000,
};

export const IS_LIVE_PAYMENT_GATEWAY = Boolean(
  process.env.PAYMENT_GATEWAY_API_KEY && process.env.PAYMENT_WEBHOOK_SECRET
);
export const IS_LIVE_OTP_PROVIDER = Boolean(
  process.env.OTP_PROVIDER_API_KEY && process.env.OTP_PROVIDER_ENDPOINT
);

export const SESSION_TTL_MS = 7 * 24 * 60 * 60 * 1000;
export const OTP_TTL_MS = 5 * 60 * 1000;
export const OTP_RESEND_COOLDOWN_MS = 25 * 1000;
export const OTP_MAX_ATTEMPTS = 5;
export const OTP_MAX_RESENDS = 5;
export const OTP_RATE_WINDOW_MS = 15 * 60 * 1000;
export const OTP_MAX_PER_WINDOW = 8;
