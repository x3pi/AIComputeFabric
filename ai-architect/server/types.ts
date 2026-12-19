import type { Request } from 'express';

export interface TopupPack {
  id: string;
  label: string;
  credits: number;
  amountVnd: number;
}

export type TaskTier = 'free' | 'light' | 'standard' | 'heavy';

export interface TaskEstimate {
  tier: TaskTier;
  tierLabel: string;
  title: string;
  estimatedCredits: number;
  estimatedDuration: string;
  coveredByPackage: boolean;
  requiresConfirmation: boolean;
  reason: string;
}

export interface TaskHoldRecord {
  taskId: string;
  taskType: string;
  tier: TaskTier;
  projectId: string;
  credits: number;
  status: 'held' | 'committed' | 'released';
  createdAt: string;
  updatedAt: string;
  heldAt?: string;
  resolvedAt?: string;
}

export interface LedgerTxRecord {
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

export interface ProjectPackageEntitlement {
  projectId: string;
  active: boolean;
  orderId: string;
  activatedAt: string;
}

export interface AccountRecord {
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

export interface PaymentOrderRecord {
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

export interface LedgerState {
  accounts: Record<string, AccountRecord>;
  orders: Record<string, PaymentOrderRecord>;
  claimedBonusKeys: Record<string, string>;
  processedTxIds: Record<string, string>;
}

export interface SessionRecord {
  email: string;
  expiresAt: number;
}

export interface OtpChallenge {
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

export interface AuthedRequest extends Request {
  authedAccount?: AccountRecord;
}
