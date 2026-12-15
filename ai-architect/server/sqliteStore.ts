import fs from 'fs';
import path from 'path';
import { DatabaseSync } from 'node:sqlite';

export interface SqliteStats {
  accounts: number;
  orders: number;
  sessions: number;
  otpChallenges: number;
  projects: number;
}

function readJsonFileSafe<T>(filePath: string): T | null {
  try {
    if (!fs.existsSync(filePath)) return null;
    return JSON.parse(fs.readFileSync(filePath, 'utf8')) as T;
  } catch {
    return null;
  }
}

export class SqliteStore {
  public readonly dbPath: string;
  private readonly dataDir: string;
  private readonly db: DatabaseSync;

  constructor(dataDir: string) {
    this.dataDir = path.resolve(dataDir);
    if (!fs.existsSync(this.dataDir)) {
      fs.mkdirSync(this.dataDir, { recursive: true });
    }
    this.dbPath = path.join(this.dataDir, 'ai-architect.sqlite');
    this.db = new DatabaseSync(this.dbPath);
    this.initSchema();
    this.migrateLegacyJsonFiles();
  }

  private initSchema(): void {
    this.db.exec(`
      PRAGMA journal_mode = WAL;
      PRAGMA synchronous = NORMAL;
      PRAGMA foreign_keys = ON;
      PRAGMA busy_timeout = 5000;

      CREATE TABLE IF NOT EXISTS accounts (
        email TEXT PRIMARY KEY,
        phone TEXT NOT NULL DEFAULT '',
        credits INTEGER NOT NULL DEFAULT 0,
        signup_bonus_granted INTEGER NOT NULL DEFAULT 0,
        full_package_active INTEGER NOT NULL DEFAULT 0,
        payload_json TEXT NOT NULL,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
      );

      CREATE TABLE IF NOT EXISTS payment_orders (
        order_id TEXT PRIMARY KEY,
        owner_email TEXT NOT NULL,
        project_id TEXT NOT NULL DEFAULT '',
        kind TEXT NOT NULL,
        pack_id TEXT NOT NULL,
        amount_vnd INTEGER NOT NULL,
        credits_granted INTEGER NOT NULL,
        transfer_memo TEXT NOT NULL,
        status TEXT NOT NULL,
        applied INTEGER NOT NULL DEFAULT 0,
        payload_json TEXT NOT NULL,
        created_at TEXT NOT NULL,
        paid_at TEXT NOT NULL DEFAULT ''
      );

      CREATE TABLE IF NOT EXISTS claimed_bonuses (
        claim_key TEXT PRIMARY KEY,
        owner_email TEXT NOT NULL,
        created_at TEXT NOT NULL DEFAULT ''
      );

      CREATE TABLE IF NOT EXISTS processed_webhooks (
        external_tx_id TEXT PRIMARY KEY,
        order_id TEXT NOT NULL,
        created_at TEXT NOT NULL DEFAULT ''
      );

      CREATE TABLE IF NOT EXISTS auth_sessions (
        token TEXT PRIMARY KEY,
        email TEXT NOT NULL,
        expires_at INTEGER NOT NULL
      );

      CREATE TABLE IF NOT EXISTS otp_challenges (
        challenge_id TEXT PRIMARY KEY,
        target_email TEXT NOT NULL,
        expires_at INTEGER NOT NULL,
        payload_json TEXT NOT NULL
      );

      CREATE TABLE IF NOT EXISTS projects (
        project_code TEXT PRIMARY KEY,
        owner_email TEXT NOT NULL,
        project_title TEXT NOT NULL,
        house_type_id TEXT NOT NULL,
        current_stage INTEGER NOT NULL DEFAULT 1,
        cadfabric_project_id TEXT NOT NULL,
        active_rev TEXT NOT NULL DEFAULT 'rev1',
        meta_json TEXT NOT NULL,
        snapshot_json TEXT NOT NULL,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
      );

      CREATE INDEX IF NOT EXISTS idx_projects_owner
        ON projects (owner_email, updated_at DESC);
      CREATE INDEX IF NOT EXISTS idx_orders_owner
        ON payment_orders (owner_email, created_at DESC);
    `);
  }

  private runInTransaction(fn: () => void): void {
    this.db.exec('BEGIN IMMEDIATE;');
    try {
      fn();
      this.db.exec('COMMIT;');
    } catch (err) {
      try {
        this.db.exec('ROLLBACK;');
      } catch {
        // ignore rollback error
      }
      throw err;
    }
  }

  private migrateLegacyJsonFiles(): void {
    const accCount = Number((this.db.prepare('SELECT COUNT(*) AS c FROM accounts').get() as any)?.c || 0);
    if (accCount === 0) {
      const legacyLedger = readJsonFileSafe<any>(path.join(this.dataDir, 'billing-ledger.json'));
      if (legacyLedger && typeof legacyLedger === 'object') {
        this.saveFullLedgerState({
          accounts: legacyLedger.accounts || {},
          orders: legacyLedger.orders || {},
          claimedBonusKeys: legacyLedger.claimedBonusKeys || {},
          processedTxIds: legacyLedger.processedTxIds || {},
        });
      }
    }

    const sesCount = Number((this.db.prepare('SELECT COUNT(*) AS c FROM auth_sessions').get() as any)?.c || 0);
    if (sesCount === 0) {
      const legacySessions = readJsonFileSafe<Record<string, { email: string; expiresAt: number }>>(
        path.join(this.dataDir, 'auth-sessions.json')
      );
      if (legacySessions && typeof legacySessions === 'object') {
        const now = Date.now();
        this.runInTransaction(() => {
          const stmt = this.db.prepare(
            'INSERT OR REPLACE INTO auth_sessions (token, email, expires_at) VALUES (?, ?, ?)'
          );
          for (const [tok, rec] of Object.entries(legacySessions)) {
            if (rec && typeof rec.email === 'string' && Number(rec.expiresAt) > now) {
              stmt.run(tok, rec.email, Number(rec.expiresAt));
            }
          }
        });
      }
    }

    const projCount = Number((this.db.prepare('SELECT COUNT(*) AS c FROM projects').get() as any)?.c || 0);
    if (projCount === 0) {
      const legacyDb = readJsonFileSafe<{ projects?: Record<string, any> }>(
        path.join(this.dataDir, 'workspace-db.json')
      );
      if (legacyDb?.projects && typeof legacyDb.projects === 'object') {
        this.runInTransaction(() => {
          for (const [code, meta] of Object.entries(legacyDb.projects || {})) {
            if (!meta || typeof meta !== 'object') continue;
            const snapPath = path.join(this.dataDir, 'workspaces', `${code}.json`);
            const snap = readJsonFileSafe<Record<string, any>>(snapPath) || { projectCode: code };
            this.upsertProjectRow(meta, snap);
          }
        });
      }
    }
  }

  private upsertAccountRow(emailKey: string, acc: any): void {
    this.db
      .prepare(
        `INSERT OR REPLACE INTO accounts
          (email, phone, credits, signup_bonus_granted, full_package_active, payload_json, created_at, updated_at)
         VALUES (?, ?, ?, ?, ?, ?, ?, ?)`
      )
      .run(
        String(emailKey || acc.email || ''),
        String(acc.phone || ''),
        Math.max(0, Math.round(Number(acc.credits) || 0)),
        acc.signupBonusGranted ? 1 : 0,
        acc.fullPackageActive ? 1 : 0,
        JSON.stringify(acc),
        String(acc.createdAt || new Date().toISOString()),
        String(acc.updatedAt || new Date().toISOString())
      );
  }

  private upsertOrderRow(orderId: string, ord: any): void {
    this.db
      .prepare(
        `INSERT OR REPLACE INTO payment_orders
          (order_id, owner_email, project_id, kind, pack_id, amount_vnd, credits_granted, transfer_memo, status, applied, payload_json, created_at, paid_at)
         VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)`
      )
      .run(
        String(orderId || ord.orderId || ''),
        String(ord.ownerEmail || ''),
        String(ord.projectId || ''),
        String(ord.kind || 'topup'),
        String(ord.packId || ''),
        Math.round(Number(ord.amountVnd) || 0),
        Math.round(Number(ord.creditsGranted) || 0),
        String(ord.transferMemo || ''),
        String(ord.status || 'pending'),
        ord.applied ? 1 : 0,
        JSON.stringify(ord),
        String(ord.createdAt || new Date().toISOString()),
        String(ord.paidAt || '')
      );
  }

  private upsertProjectRow(meta: any, snapshot: Record<string, any>): void {
    const now = new Date().toISOString();
    this.db
      .prepare(
        `INSERT OR REPLACE INTO projects
          (project_code, owner_email, project_title, house_type_id, current_stage, cadfabric_project_id, active_rev, meta_json, snapshot_json, created_at, updated_at)
         VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)`
      )
      .run(
        String(meta.projectCode || ''),
        String(meta.ownerEmail || 'guest'),
        String(meta.projectTitle || meta.projectCode || ''),
        String(meta.houseTypeId || 'nha-pho'),
        Math.max(1, Math.min(10, Number(meta.currentStage) || 1)),
        String(meta.cadfabricProjectId || ''),
        String(meta.activeRev || 'rev1'),
        JSON.stringify(meta),
        JSON.stringify(snapshot || {}),
        String(meta.createdAt || now),
        String(meta.updatedAt || now)
      );
  }

  loadLedgerState(): {
    accounts: Record<string, any>;
    orders: Record<string, any>;
    claimedBonusKeys: Record<string, string>;
    processedTxIds: Record<string, string>;
  } {
    const accounts: Record<string, any> = {};
    const accRows = this.db.prepare('SELECT email, payload_json FROM accounts').all() as Array<{
      email: string;
      payload_json: string;
    }>;
    for (const r of accRows) {
      try {
        accounts[r.email] = JSON.parse(r.payload_json);
      } catch {
        // skip corrupted row
      }
    }

    const orders: Record<string, any> = {};
    const ordRows = this.db.prepare('SELECT order_id, payload_json FROM payment_orders').all() as Array<{
      order_id: string;
      payload_json: string;
    }>;
    for (const r of ordRows) {
      try {
        orders[r.order_id] = JSON.parse(r.payload_json);
      } catch {
        // skip
      }
    }

    const claimedBonusKeys: Record<string, string> = {};
    const bonRows = this.db.prepare('SELECT claim_key, owner_email FROM claimed_bonuses').all() as Array<{
      claim_key: string;
      owner_email: string;
    }>;
    for (const r of bonRows) {
      claimedBonusKeys[r.claim_key] = r.owner_email;
    }

    const processedTxIds: Record<string, string> = {};
    const txRows = this.db
      .prepare('SELECT external_tx_id, order_id FROM processed_webhooks')
      .all() as Array<{ external_tx_id: string; order_id: string }>;
    for (const r of txRows) {
      processedTxIds[r.external_tx_id] = r.order_id;
    }

    return { accounts, orders, claimedBonusKeys, processedTxIds };
  }

  saveFullLedgerState(state: {
    accounts: Record<string, any>;
    orders: Record<string, any>;
    claimedBonusKeys: Record<string, string>;
    processedTxIds: Record<string, string>;
  }): void {
    const now = new Date().toISOString();
    this.runInTransaction(() => {
      for (const [k, acc] of Object.entries(state.accounts || {})) {
        if (acc && typeof acc === 'object') this.upsertAccountRow(k, acc);
      }
      for (const [oid, ord] of Object.entries(state.orders || {})) {
        if (ord && typeof ord === 'object') this.upsertOrderRow(oid, ord);
      }
      const bonStmt = this.db.prepare(
        'INSERT OR REPLACE INTO claimed_bonuses (claim_key, owner_email, created_at) VALUES (?, ?, ?)'
      );
      for (const [ck, owner] of Object.entries(state.claimedBonusKeys || {})) {
        bonStmt.run(ck, String(owner || ''), now);
      }
      const txStmt = this.db.prepare(
        'INSERT OR REPLACE INTO processed_webhooks (external_tx_id, order_id, created_at) VALUES (?, ?, ?)'
      );
      for (const [txId, oid] of Object.entries(state.processedTxIds || {})) {
        txStmt.run(txId, String(oid || ''), now);
      }
    });
  }

  loadActiveSessions(): Map<string, { email: string; expiresAt: number }> {
    const now = Date.now();
    this.db.prepare('DELETE FROM auth_sessions WHERE expires_at <= ?').run(now);
    const out = new Map<string, { email: string; expiresAt: number }>();
    const rows = this.db
      .prepare('SELECT token, email, expires_at FROM auth_sessions WHERE expires_at > ?')
      .all(now) as Array<{ token: string; email: string; expires_at: number }>;
    for (const r of rows) {
      out.set(r.token, { email: r.email, expiresAt: Number(r.expires_at) });
    }
    return out;
  }

  replaceAllSessions(sessions: Map<string, { email: string; expiresAt: number }>): void {
    const now = Date.now();
    this.runInTransaction(() => {
      this.db.exec('DELETE FROM auth_sessions;');
      const stmt = this.db.prepare(
        'INSERT INTO auth_sessions (token, email, expires_at) VALUES (?, ?, ?)'
      );
      for (const [tok, rec] of sessions.entries()) {
        if (rec.expiresAt > now) {
          stmt.run(tok, rec.email, rec.expiresAt);
        }
      }
    });
  }

  loadActiveOtpChallenges(): Map<string, any> {
    const now = Date.now();
    this.db.prepare('DELETE FROM otp_challenges WHERE expires_at <= ?').run(now);
    const out = new Map<string, any>();
    const rows = this.db
      .prepare('SELECT challenge_id, payload_json FROM otp_challenges WHERE expires_at > ?')
      .all(now) as Array<{ challenge_id: string; payload_json: string }>;
    for (const r of rows) {
      try {
        out.set(r.challenge_id, JSON.parse(r.payload_json));
      } catch {
        // skip
      }
    }
    return out;
  }

  upsertOtpChallenge(challenge: any): void {
    if (!challenge?.challengeId) return;
    this.db
      .prepare(
        'INSERT OR REPLACE INTO otp_challenges (challenge_id, target_email, expires_at, payload_json) VALUES (?, ?, ?, ?)'
      )
      .run(
        String(challenge.challengeId),
        String(challenge.targetEmail || challenge.email || ''),
        Number(challenge.expiresAt || Date.now() + 300000),
        JSON.stringify(challenge)
      );
  }

  deleteOtpChallenge(challengeId: string): void {
    this.db.prepare('DELETE FROM otp_challenges WHERE challenge_id = ?').run(String(challengeId));
  }

  listAllProjectMetas<T = any>(): Record<string, T> {
    const out: Record<string, T> = {};
    const rows = this.db.prepare('SELECT project_code, meta_json FROM projects').all() as Array<{
      project_code: string;
      meta_json: string;
    }>;
    for (const r of rows) {
      try {
        out[r.project_code] = JSON.parse(r.meta_json) as T;
      } catch {
        // skip
      }
    }
    return out;
  }

  getProjectRecord<T = any>(
    projectCode: string
  ): { meta: T; snapshot: Record<string, any> } | null {
    const row = this.db
      .prepare('SELECT meta_json, snapshot_json FROM projects WHERE project_code = ?')
      .get(projectCode) as { meta_json: string; snapshot_json: string } | undefined;
    if (!row) return null;
    try {
      return {
        meta: JSON.parse(row.meta_json) as T,
        snapshot: JSON.parse(row.snapshot_json) as Record<string, any>,
      };
    } catch {
      return null;
    }
  }

  upsertProjectRecord(meta: any, snapshot: Record<string, any>): void {
    this.upsertProjectRow(meta, snapshot);
  }

  deleteProjectRecord(projectCode: string): void {
    this.db.prepare('DELETE FROM projects WHERE project_code = ?').run(projectCode);
  }

  getDataVersion(): number {
    try {
      const row = this.db.prepare('PRAGMA data_version').get() as { data_version?: number } | undefined;
      return Number(row?.data_version || 0);
    } catch {
      return 0;
    }
  }

  getStats(): SqliteStats {
    const cnt = (tbl: string) =>
      Number((this.db.prepare(`SELECT COUNT(*) AS c FROM ${tbl}`).get() as any)?.c || 0);
    return {
      accounts: cnt('accounts'),
      orders: cnt('payment_orders'),
      sessions: cnt('auth_sessions'),
      otpChallenges: cnt('otp_challenges'),
      projects: cnt('projects'),
    };
  }
}
