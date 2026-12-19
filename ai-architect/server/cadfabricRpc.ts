import { spawn, type ChildProcessWithoutNullStreams } from 'child_process';
import { EventEmitter } from 'events';
import fs from 'fs';
import path from 'path';
import readline from 'readline';

export interface RpcProgressEvent {
  step: string;
  percent: number;
  message: string;
  elapsedMs?: number;
}

export interface JobStepTiming {
  step: string;
  message: string;
  percent: number;
  startedAt: number;
  endedAt?: number;
  durationMs?: number;
}

export interface RpcTimingEntry {
  id: string;
  cmd: string;
  lane: WorkerKind;
  mode: 'local-pool' | 'http';
  status: 'ok' | 'error';
  projectId?: string;
  rev?: string;
  startedAt: number;
  completedAt: number;
  queueWaitMs: number;
  totalMs: number;
  pythonMs?: number;
  error?: string;
}

export interface CommandTimingStats {
  cmd: string;
  lane: WorkerKind;
  count: number;
  okCount: number;
  errorCount: number;
  avgMs: number;
  p95Ms: number;
  minMs: number;
  maxMs: number;
  lastMs: number;
  lastPythonMs: number | null;
  lastStatus: 'ok' | 'error';
  lastAt: number;
}

export interface AsyncJobRecord {
  jobId: string;
  cmd: string;
  status: 'running' | 'done' | 'error';
  queueState?: 'queued' | 'active' | 'done' | 'error';
  step: string;
  percent: number;
  message: string;
  projectId?: string;
  rev?: string;
  ownerKey?: string;
  result?: any;
  error?: string;
  createdAt: number;
  startedAt?: number;
  completedAt?: number;
  queueWaitMs: number;
  elapsedMs: number;
  pythonDurationMs?: number;
  stepTimings: JobStepTiming[];
}

export interface LaneStats {
  poolSize: number;
  activeWorkers: number;
  busyWorkers: number;
  queued: number;
  completed: number;
  failed: number;
}

export interface RpcPoolStats {
  mode: 'local-pool' | 'http';
  backendUrl: string | null;
  maxQueueSize: number;
  jobsTracked: number;
  fast: LaneStats;
  interactive: LaneStats;
  heavy: LaneStats;
}

interface PendingReq {
  id: number;
  cmd: string;
  lane: WorkerKind;
  enqueuedAt: number;
  dispatchedAt: number;
  projectId?: string;
  rev?: string;
  timeoutMs: number;
  resolve: (val: any) => void;
  reject: (err: Error) => void;
  onProgress?: (ev: RpcProgressEvent) => void;
  timer: NodeJS.Timeout;
}

interface WorkerSlot {
  workerId: string;
  child: ChildProcessWithoutNullStreams;
  busy: boolean;
  seq: number;
  pending: PendingReq | null;
}

interface QueuedTask {
  cmd: string;
  args: Record<string, any>;
  enqueuedAt: number;
  timeoutMs: number;
  onProgress?: (ev: RpcProgressEvent) => void;
  resolve: (val: any) => void;
  reject: (err: Error) => void;
  queueTimer: NodeJS.Timeout;
}

interface LaneState {
  poolSize: number;
  slots: WorkerSlot[];
  queue: QueuedTask[];
  workerSeq: number;
  completed: number;
  failed: number;
}

type WorkerKind = 'fast' | 'interactive' | 'heavy';

const INTERACTIVE_CMDS = new Set([
  'create_project',
  'ui_upsert_project',
  'ui_run_stage',
  'floorplan_sync',
  'bim_params',
  'sync_all_stages',
  'consult_2d_concept',
  'import_dxf_floorplan',
  'import_2d_drawing_to_bim',
  'apply_project_pricebook',
  'interior_rerender_shot',
  'render_blueprint_archviz',
]);

const BATCH_GPU_CMDS = new Set([
  'run_step',
  'clash_check',
  'clash_resolve',
  'package_zip',
  'gauntlet_run_full_pipeline',
  'gauntlet_run_photoreal_pass',
  'gauntlet_build_blueprint_4panel',
  'audit_references',
  'audit_construction_readiness',
  'autofix_handover_blockers',
  'sovereign_targeted_refine',
  'export_showcase_video',
  'export_3d_turntable_video',
  'dossier_build_all',
  'dossier_run_parallel_agents',
  'dossier_grade_quality',
  'dossier_run_sovereign_studio',
  'dossier_targeted_refine',
  'dossier_visual_audit',
  'run_pipeline_qa_loop',
]);

const HEAVY_CMDS = new Set([
  ...INTERACTIVE_CMDS,
  ...BATCH_GPU_CMDS,
]);

function clampInt(raw: string | undefined, fallback: number, min: number, max: number): number {
  const n = Number(raw);
  if (!Number.isFinite(n) || n <= 0) return fallback;
  return Math.max(min, Math.min(max, Math.round(n)));
}

class CadFabricRpcClient {
  private lanes: Record<WorkerKind, LaneState>;
  private maxQueueSize: number;
  private jobs = new Map<string, AsyncJobRecord>();
  private jobEvents = new EventEmitter();
  private recentTimings: RpcTimingEntry[] = [];
  private timingLogPath: string;
  private httpCounts: Record<WorkerKind, { busy: number; completed: number; failed: number }> = {
    fast: { busy: 0, completed: 0, failed: 0 },
    interactive: { busy: 0, completed: 0, failed: 0 },
    heavy: { busy: 0, completed: 0, failed: 0 },
  };

  constructor() {
    this.maxQueueSize = clampInt(process.env.AI_ARCHITECT_MAX_QUEUE_SIZE, 64, 4, 512);
    this.timingLogPath = path.join(process.cwd(), '.data', 'telemetry', 'backend_timings.jsonl');
    this.loadRecentTimings();
    this.lanes = {
      fast: {
        poolSize: clampInt(process.env.AI_ARCHITECT_FAST_WORKERS, 2, 1, 8),
        slots: [],
        queue: [],
        workerSeq: 0,
        completed: 0,
        failed: 0,
      },
      interactive: {
        poolSize: clampInt(process.env.AI_ARCHITECT_INTERACTIVE_WORKERS, 2, 1, 8),
        slots: [],
        queue: [],
        workerSeq: 0,
        completed: 0,
        failed: 0,
      },
      heavy: {
        poolSize: clampInt(process.env.AI_ARCHITECT_HEAVY_WORKERS, 2, 1, 8),
        slots: [],
        queue: [],
        workerSeq: 0,
        completed: 0,
        failed: 0,
      },
    };
  }

  private extractMetaFromArgs(args: Record<string, any> | undefined): { projectId?: string; rev?: string } {
    if (!args || typeof args !== 'object') return {};
    const projectId =
      (typeof args.projectId === 'string' && args.projectId.trim()) ||
      (typeof args.project_dir === 'string' && args.project_dir.trim()
        ? path.basename(args.project_dir.trim())
        : undefined);
    const rev = typeof args.rev === 'string' && args.rev.trim() ? args.rev.trim() : undefined;
    return { projectId, rev };
  }

  private loadRecentTimings(): void {
    try {
      if (!fs.existsSync(this.timingLogPath)) return;
      const lines = fs
        .readFileSync(this.timingLogPath, 'utf-8')
        .split('\n')
        .map((l) => l.trim())
        .filter(Boolean);
      const tail = lines.slice(-200);
      for (const line of tail) {
        try {
          const parsed = JSON.parse(line);
          if (parsed && typeof parsed.cmd === 'string' && Number.isFinite(parsed.totalMs)) {
            this.recentTimings.push(parsed);
          }
        } catch {
          // skip malformed jsonl line
        }
      }
    } catch {
      // ignore hydration errors
    }
  }

  private recordTiming(entry: RpcTimingEntry): void {
    this.recentTimings.push(entry);
    if (this.recentTimings.length > 200) {
      this.recentTimings.splice(0, this.recentTimings.length - 200);
    }
    try {
      fs.mkdirSync(path.dirname(this.timingLogPath), { recursive: true });
      fs.appendFile(this.timingLogPath, JSON.stringify(entry) + '\n', () => {});
    } catch {
      // non-fatal telemetry write
    }
    console.info(
      `[ai-architect-timing] cmd=${entry.cmd} lane=${entry.lane} status=${entry.status} totalMs=${entry.totalMs} pythonMs=${entry.pythonMs ?? '-'} queueWaitMs=${entry.queueWaitMs}${entry.projectId ? ` project=${entry.projectId}` : ''}`
    );
  }

  private getHttpBackendConfig() {
    const rawUrl = String(process.env.AI_ARCHITECT_BACKEND_URL || '').trim();
    if (!rawUrl) return null;
    return {
      baseUrl: rawUrl.replace(/\/+$/, ''),
      token: String(process.env.AI_ARCHITECT_BACKEND_TOKEN || '').trim(),
    };
  }

  private resolvePythonEnv() {
    const repoRoot = path.resolve(process.cwd(), '..');
    const backendDir = process.env.AI_ARCHITECT_BACKEND_DIR
      ? path.resolve(process.env.AI_ARCHITECT_BACKEND_DIR)
      : path.join(repoRoot, 'ai-architect-backend');
    const venvPy = path.join(backendDir, '.venv', 'bin', 'python');
    const envPy = String(process.env.AI_ARCHITECT_PYTHON || '').trim();
    const pythonBin = envPy || (fs.existsSync(venvPy) ? venvPy : 'python3');
    const srcPath = path.join(backendDir, 'src');
    return { backendDir, pythonBin, srcPath };
  }

  private spawnWorkerSlot(kind: WorkerKind): WorkerSlot {
    const lane = this.lanes[kind];
    lane.workerSeq += 1;
    const workerId = `${kind}-${lane.workerSeq}`;
    const { backendDir, pythonBin, srcPath } = this.resolvePythonEnv();
    const env = {
      ...process.env,
      PYTHONPATH: process.env.PYTHONPATH ? `${srcPath}:${process.env.PYTHONPATH}` : srcPath,
      PYTHONUNBUFFERED: '1',
      CF_RPC_WORKER_KIND: kind,
    };

    const child = spawn(pythonBin, ['-m', 'ai_architect_backend.arch.aa_rpc_worker'], {
      cwd: backendDir,
      env,
      stdio: ['pipe', 'pipe', 'pipe'],
    });

    const slot: WorkerSlot = {
      workerId,
      child,
      busy: false,
      seq: 1,
      pending: null,
    };
    lane.slots.push(slot);

    const rl = readline.createInterface({ input: child.stdout });
    rl.on('line', (line) => {
      const trimmed = line.trim();
      if (!trimmed) return;
      let msg: any;
      try {
        msg = JSON.parse(trimmed);
      } catch {
        return;
      }

      const active = slot.pending;
      if (!active) return;

      if (msg.event === 'progress') {
        active.onProgress?.({
          step: String(msg.step || ''),
          percent: Number(msg.percent || 0),
          message: String(msg.message || ''),
          elapsedMs: Number.isFinite(Number(msg.elapsed_ms))
            ? Number(msg.elapsed_ms)
            : Date.now() - active.dispatchedAt,
        });
        return;
      }

      if (Number(msg.id) !== active.id) return;

      clearTimeout(active.timer);
      slot.pending = null;
      slot.busy = false;
      const completedAt = Date.now();
      const totalMs = Math.max(0, completedAt - active.enqueuedAt);
      const queueWaitMs = Math.max(0, active.dispatchedAt - active.enqueuedAt);
      const rawPy = Number(msg.duration_ms ?? msg.result?._backend_duration_ms);
      const pythonMs = Number.isFinite(rawPy) && rawPy >= 0 ? Math.round(rawPy * 10) / 10 : undefined;
      if (msg.ok) {
        lane.completed += 1;
        this.recordTiming({
          id: `t_${completedAt.toString(36)}_${Math.random().toString(36).slice(2, 6)}`,
          cmd: active.cmd,
          lane: active.lane,
          mode: 'local-pool',
          status: 'ok',
          projectId: active.projectId,
          rev: active.rev,
          startedAt: active.enqueuedAt,
          completedAt,
          queueWaitMs,
          totalMs,
          pythonMs,
        });
        active.resolve(msg.result);
      } else {
        lane.failed += 1;
        const errMsg = msg.error || `AI Architect ${kind} Python RPC error`;
        this.recordTiming({
          id: `t_${completedAt.toString(36)}_${Math.random().toString(36).slice(2, 6)}`,
          cmd: active.cmd,
          lane: active.lane,
          mode: 'local-pool',
          status: 'error',
          projectId: active.projectId,
          rev: active.rev,
          startedAt: active.enqueuedAt,
          completedAt,
          queueWaitMs,
          totalMs,
          pythonMs,
          error: String(errMsg).slice(0, 240),
        });
        active.reject(new Error(errMsg));
      }
      this.pumpQueue(kind);
    });

    child.stderr.on('data', (chunk) => {
      const txt = String(chunk || '').trim();
      if (txt) {
        console.warn(`[ai-architect-rpc:${workerId} stderr]`, txt.slice(0, 400));
      }
    });

    child.on('exit', (code) => {
      const idx = lane.slots.indexOf(slot);
      if (idx !== -1) lane.slots.splice(idx, 1);

      const active = slot.pending;
      if (active) {
        clearTimeout(active.timer);
        slot.pending = null;
        lane.failed += 1;
        const completedAt = Date.now();
        const errMsg = `AI Architect ${workerId} worker exited (code=${code})`;
        this.recordTiming({
          id: `t_${completedAt.toString(36)}_${Math.random().toString(36).slice(2, 6)}`,
          cmd: active.cmd,
          lane: active.lane,
          mode: 'local-pool',
          status: 'error',
          projectId: active.projectId,
          rev: active.rev,
          startedAt: active.enqueuedAt,
          completedAt,
          queueWaitMs: Math.max(0, active.dispatchedAt - active.enqueuedAt),
          totalMs: Math.max(0, completedAt - active.enqueuedAt),
          error: errMsg,
        });
        active.reject(new Error(errMsg));
      }
      slot.busy = false;
      this.pumpQueue(kind);
    });

    return slot;
  }

  private getOrCreateIdleSlot(kind: WorkerKind): WorkerSlot | null {
    const lane = this.lanes[kind];
    // Reclaim any dead slots first
    lane.slots = lane.slots.filter((s) => !s.child.killed && s.child.exitCode === null);
    const idle = lane.slots.find((s) => !s.busy);
    if (idle) return idle;
    if (lane.slots.length < lane.poolSize) {
      return this.spawnWorkerSlot(kind);
    }
    return null;
  }

  private dispatchOnSlot(kind: WorkerKind, slot: WorkerSlot, task: QueuedTask): void {
    const lane = this.lanes[kind];
    const id = slot.seq++;
    slot.busy = true;
    const dispatchedAt = Date.now();
    const { projectId, rev } = this.extractMetaFromArgs(task.args);

    const timer = setTimeout(() => {
      if (slot.pending?.id === id) {
        slot.pending = null;
        slot.busy = false;
        lane.failed += 1;
        try {
          slot.child.kill('SIGKILL');
        } catch {
          // ignore
        }
        const idx = lane.slots.indexOf(slot);
        if (idx !== -1) lane.slots.splice(idx, 1);
        const completedAt = Date.now();
        const errMsg = `AI Architect ${kind} RPC timeout (${task.cmd}, ${task.timeoutMs}ms)`;
        this.recordTiming({
          id: `t_${completedAt.toString(36)}_${Math.random().toString(36).slice(2, 6)}`,
          cmd: task.cmd,
          lane: kind,
          mode: 'local-pool',
          status: 'error',
          projectId,
          rev,
          startedAt: task.enqueuedAt,
          completedAt,
          queueWaitMs: Math.max(0, dispatchedAt - task.enqueuedAt),
          totalMs: Math.max(0, completedAt - task.enqueuedAt),
          error: errMsg,
        });
        task.reject(new Error(errMsg));
        this.pumpQueue(kind);
      }
    }, task.timeoutMs);

    slot.pending = {
      id,
      cmd: task.cmd,
      lane: kind,
      enqueuedAt: task.enqueuedAt,
      dispatchedAt,
      projectId,
      rev,
      timeoutMs: task.timeoutMs,
      resolve: task.resolve,
      reject: task.reject,
      onProgress: task.onProgress,
      timer,
    };

    try {
      slot.child.stdin.write(JSON.stringify({ id, cmd: task.cmd, args: task.args }) + '\n');
    } catch (err) {
      clearTimeout(timer);
      slot.pending = null;
      slot.busy = false;
      lane.failed += 1;
      const idx = lane.slots.indexOf(slot);
      if (idx !== -1) lane.slots.splice(idx, 1);
      const completedAt = Date.now();
      const errObj = err instanceof Error ? err : new Error(String(err));
      this.recordTiming({
        id: `t_${completedAt.toString(36)}_${Math.random().toString(36).slice(2, 6)}`,
        cmd: task.cmd,
        lane: kind,
        mode: 'local-pool',
        status: 'error',
        projectId,
        rev,
        startedAt: task.enqueuedAt,
        completedAt,
        queueWaitMs: Math.max(0, dispatchedAt - task.enqueuedAt),
        totalMs: Math.max(0, completedAt - task.enqueuedAt),
        error: errObj.message.slice(0, 240),
      });
      task.reject(errObj);
      this.pumpQueue(kind);
    }
  }

  private pumpQueue(kind: WorkerKind): void {
    const lane = this.lanes[kind];
    while (lane.queue.length > 0) {
      const slot = this.getOrCreateIdleSlot(kind);
      if (!slot) break;
      const next = lane.queue.shift()!;
      clearTimeout(next.queueTimer);
      this.dispatchOnSlot(kind, slot, next);
    }
  }

  private async callViaHttp(
    kind: WorkerKind,
    cmd: string,
    args: Record<string, any>,
    timeoutMs: number,
    onProgress?: (ev: RpcProgressEvent) => void
  ): Promise<any> {
    const cfg = this.getHttpBackendConfig()!;
    const stats = this.httpCounts[kind];
    stats.busy += 1;
    const startedAt = Date.now();
    const { projectId, rev } = this.extractMetaFromArgs(args);
    const ctrl = new AbortController();
    const timer = setTimeout(() => ctrl.abort(), timeoutMs + 5000);

    try {
      const headers: Record<string, string> = { 'Content-Type': 'application/json' };
      if (cfg.token) headers.Authorization = `Bearer ${cfg.token}`;

      const resp = await fetch(`${cfg.baseUrl}/rpc/stream`, {
        method: 'POST',
        headers,
        body: JSON.stringify({ cmd, args, timeout_ms: timeoutMs }),
        signal: ctrl.signal,
      });

      if (!resp.ok || !resp.body) {
        const text = await resp.text().catch(() => '');
        throw new Error(`HTTP backend error (${resp.status}): ${text.slice(0, 300)}`);
      }

      const reader = resp.body.getReader();
      const decoder = new TextDecoder('utf-8');
      let buf = '';
      let finalDone: { ok: boolean; duration_ms?: number; result?: any; error?: string } | null = null;

      while (true) {
        const { value, done } = await reader.read();
        if (done) break;
        buf += decoder.decode(value, { stream: true });
        let nl = buf.indexOf('\n');
        while (nl !== -1) {
          const line = buf.slice(0, nl).trim();
          buf = buf.slice(nl + 1);
          if (line) {
            const ev = JSON.parse(line);
            if (ev.event === 'ping') {
              // Keepalive heartbeat for long-running Sovereign/Blender RPC streams
            } else if (ev.event === 'progress') {
              onProgress?.({
                step: String(ev.step || ''),
                percent: Number(ev.percent || 0),
                message: String(ev.message || ''),
                elapsedMs: Number.isFinite(Number(ev.elapsed_ms))
                  ? Number(ev.elapsed_ms)
                  : Date.now() - startedAt,
              });
            } else if (ev.event === 'done') {
              finalDone = ev;
            }
          }
          nl = buf.indexOf('\n');
        }
      }

      const trailing = buf.trim();
      if (trailing && !finalDone) {
        const ev = JSON.parse(trailing);
        if (ev.event === 'done') finalDone = ev;
      }

      if (!finalDone) {
        throw new Error(`HTTP backend closed stream without result (${cmd})`);
      }
      if (!finalDone.ok) {
        throw new Error(finalDone.error || `HTTP backend error (${cmd})`);
      }

      stats.completed += 1;
      const completedAt = Date.now();
      const rawPy = Number(finalDone.duration_ms ?? finalDone.result?._backend_duration_ms);
      const pythonMs = Number.isFinite(rawPy) && rawPy >= 0 ? Math.round(rawPy * 10) / 10 : undefined;
      this.recordTiming({
        id: `t_${completedAt.toString(36)}_${Math.random().toString(36).slice(2, 6)}`,
        cmd,
        lane: kind,
        mode: 'http',
        status: 'ok',
        projectId,
        rev,
        startedAt,
        completedAt,
        queueWaitMs: 0,
        totalMs: Math.max(0, completedAt - startedAt),
        pythonMs,
      });
      return finalDone.result;
    } catch (err) {
      stats.failed += 1;
      const completedAt = Date.now();
      this.recordTiming({
        id: `t_${completedAt.toString(36)}_${Math.random().toString(36).slice(2, 6)}`,
        cmd,
        lane: kind,
        mode: 'http',
        status: 'error',
        projectId,
        rev,
        startedAt,
        completedAt,
        queueWaitMs: 0,
        totalMs: Math.max(0, completedAt - startedAt),
        error: (err instanceof Error ? err.message : String(err)).slice(0, 240),
      });
      throw err;
    } finally {
      clearTimeout(timer);
      stats.busy = Math.max(0, stats.busy - 1);
    }
  }

  shutdown() {
    (['fast', 'interactive', 'heavy'] as WorkerKind[]).forEach((kind) => {
      const lane = this.lanes[kind];
      while (lane.queue.length > 0) {
        const q = lane.queue.shift()!;
        clearTimeout(q.queueTimer);
        q.reject(new Error('AI Architect server shutting down'));
      }
      for (const slot of lane.slots) {
        if (slot.pending) {
          clearTimeout(slot.pending.timer);
          slot.pending = null;
        }
        if (!slot.child.killed) {
          try {
            slot.child.kill('SIGTERM');
          } catch {
            // ignore
          }
        }
      }
      lane.slots = [];
    });
  }

  call(
    cmd: string,
    args: Record<string, any> = {},
    {
      timeoutMs = 45000,
      queueTimeoutMs = 300000,
      onProgress,
    }: { timeoutMs?: number; queueTimeoutMs?: number; onProgress?: (ev: RpcProgressEvent) => void } = {}
  ): Promise<any> {
    const kind: WorkerKind = INTERACTIVE_CMDS.has(cmd)
      ? 'interactive'
      : BATCH_GPU_CMDS.has(cmd) || HEAVY_CMDS.has(cmd)
      ? 'heavy'
      : 'fast';

    if (this.getHttpBackendConfig()) {
      return this.callViaHttp(kind, cmd, args, timeoutMs, onProgress);
    }

    const lane = this.lanes[kind];
    const enqueuedAt = Date.now();
    return new Promise((resolve, reject) => {
      const idleSlot = lane.queue.length === 0 ? this.getOrCreateIdleSlot(kind) : null;
      if (idleSlot) {
        const noopTimer = setTimeout(() => {}, 0);
        clearTimeout(noopTimer);
        this.dispatchOnSlot(kind, idleSlot, {
          cmd,
          args,
          enqueuedAt,
          timeoutMs,
          onProgress,
          resolve,
          reject,
          queueTimer: noopTimer,
        });
        return;
      }

      if (lane.queue.length >= this.maxQueueSize) {
        lane.failed += 1;
        reject(
          new Error(
            `Hàng đợi xử lý ${kind} đang đầy (${lane.queue.length}/${this.maxQueueSize}). Vui lòng thử lại sau giây lát.`
          )
        );
        return;
      }

      const task: QueuedTask = {
        cmd,
        args,
        enqueuedAt,
        timeoutMs,
        onProgress,
        resolve,
        reject,
        queueTimer: null as unknown as NodeJS.Timeout,
      };

      task.queueTimer = setTimeout(() => {
        const idx = lane.queue.indexOf(task);
        if (idx !== -1) {
          lane.queue.splice(idx, 1);
          lane.failed += 1;
          reject(new Error(`AI Architect ${kind} queue wait timeout (${cmd})`));
        }
      }, queueTimeoutMs);

      lane.queue.push(task);
      const pos = lane.queue.length;
      onProgress?.({
        step: 'queued',
        percent: 2,
        message: `Đang xếp hàng chờ worker ${kind} (vị trí #${pos})...`,
      });
    });
  }

  getStats(): RpcPoolStats {
    const httpCfg = this.getHttpBackendConfig();
    if (httpCfg) {
      return {
        mode: 'http',
        backendUrl: httpCfg.baseUrl,
        maxQueueSize: this.maxQueueSize,
        jobsTracked: this.jobs.size,
        fast: {
          poolSize: this.lanes.fast.poolSize,
          activeWorkers: this.httpCounts.fast.busy > 0 ? 1 : 0,
          busyWorkers: this.httpCounts.fast.busy,
          queued: 0,
          completed: this.httpCounts.fast.completed,
          failed: this.httpCounts.fast.failed,
        },
        interactive: {
          poolSize: this.lanes.interactive.poolSize,
          activeWorkers: this.httpCounts.interactive.busy > 0 ? 1 : 0,
          busyWorkers: this.httpCounts.interactive.busy,
          queued: 0,
          completed: this.httpCounts.interactive.completed,
          failed: this.httpCounts.interactive.failed,
        },
        heavy: {
          poolSize: this.lanes.heavy.poolSize,
          activeWorkers: this.httpCounts.heavy.busy > 0 ? 1 : 0,
          busyWorkers: this.httpCounts.heavy.busy,
          queued: 0,
          completed: this.httpCounts.heavy.completed,
          failed: this.httpCounts.heavy.failed,
        },
      };
    }

    const snapLane = (kind: WorkerKind): LaneStats => {
      const lane = this.lanes[kind];
      const live = lane.slots.filter((s) => !s.child.killed && s.child.exitCode === null);
      return {
        poolSize: lane.poolSize,
        activeWorkers: live.length,
        busyWorkers: live.filter((s) => s.busy).length,
        queued: lane.queue.length,
        completed: lane.completed,
        failed: lane.failed,
      };
    };

    return {
      mode: 'local-pool',
      backendUrl: null,
      maxQueueSize: this.maxQueueSize,
      jobsTracked: this.jobs.size,
      fast: snapLane('fast'),
      interactive: snapLane('interactive'),
      heavy: snapLane('heavy'),
    };
  }

  startAsyncJob(
    cmd: string,
    args: Record<string, any>,
    meta: {
      projectId?: string;
      rev?: string;
      step?: string;
      ownerKey?: string;
      timeoutMs?: number;
      onDone?: (job: AsyncJobRecord) => void;
    } = {}
  ): AsyncJobRecord {
    const jobId = `job_${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 7)}`;
    const now = Date.now();
    const initStep = meta.step || cmd;
    const initMsg = 'Đang khởi chạy tác vụ AI Architect Backend...';
    const job: AsyncJobRecord = {
      jobId,
      cmd,
      status: 'running',
      queueState: 'active',
      step: initStep,
      percent: 5,
      message: initMsg,
      projectId: meta.projectId,
      rev: meta.rev,
      ownerKey: meta.ownerKey,
      createdAt: now,
      queueWaitMs: 0,
      elapsedMs: 0,
      stepTimings: [
        {
          step: initStep,
          message: initMsg,
          percent: 5,
          startedAt: now,
          durationMs: 0,
        },
      ],
    };
    this.jobs.set(jobId, job);

    // Prune only finished old jobs (> 2 hours); never prune running Sovereign/Gauntlet jobs
    const cutoff = Date.now() - 2 * 60 * 60 * 1000;
    for (const [k, v] of this.jobs.entries()) {
      if (v.status !== 'running' && v.createdAt < cutoff) this.jobs.delete(k);
    }

    const defaultTimeoutMs = cmd === 'gauntlet_run_full_pipeline' ? 3600000 : 240000;
    this.call(cmd, args, {
      timeoutMs: meta.timeoutMs ?? defaultTimeoutMs,
      onProgress: (ev) => {
        const ts = Date.now();
        job.queueState = ev.step === 'queued' ? 'queued' : 'active';
        if (!job.startedAt && ev.step !== 'queued') {
          job.startedAt = ts;
          job.queueWaitMs = Math.max(0, ts - job.createdAt);
        }
        const nextStep = ev.step || job.step;
        const lastStep = job.stepTimings[job.stepTimings.length - 1];
        if (!lastStep || lastStep.step !== nextStep) {
          if (lastStep && !lastStep.endedAt) {
            lastStep.endedAt = ts;
            lastStep.durationMs = Math.max(0, ts - lastStep.startedAt);
          }
          job.stepTimings.push({
            step: nextStep,
            message: ev.message,
            percent: ev.percent,
            startedAt: ts,
            durationMs: 0,
          });
        } else {
          lastStep.message = ev.message;
          lastStep.percent = ev.percent;
          lastStep.durationMs = Math.max(0, ts - lastStep.startedAt);
        }
        job.step = nextStep;
        job.percent = ev.percent;
        job.message = ev.message;
        job.elapsedMs = Math.max(0, ts - job.createdAt);
        this.jobEvents.emit(jobId, this.snapshotJob(job));
      },
    })
      .then((result) => {
        const ts = Date.now();
        job.status = 'done';
        job.queueState = 'done';
        job.percent = 100;
        job.completedAt = ts;
        job.elapsedMs = Math.max(0, ts - job.createdAt);
        const rawPy = Number(result?._backend_duration_ms);
        if (Number.isFinite(rawPy) && rawPy >= 0) {
          job.pythonDurationMs = Math.round(rawPy * 10) / 10;
        }
        const lastStep = job.stepTimings[job.stepTimings.length - 1];
        if (lastStep && !lastStep.endedAt) {
          lastStep.endedAt = ts;
          lastStep.percent = 100;
          lastStep.durationMs = Math.max(0, ts - lastStep.startedAt);
        }
        job.message = `Hoàn tất đồng bộ dữ liệu kỹ thuật (${(job.elapsedMs / 1000).toFixed(1)}s).`;
        job.result = result;
        if (!job.projectId && result?.projectId) {
          job.projectId = String(result.projectId);
        }
        const snap = this.snapshotJob(job);
        if (typeof meta.onDone === 'function') {
          try {
            meta.onDone(snap);
          } catch {
            // non-fatal post-completion hook
          }
        }
        this.jobEvents.emit(jobId, snap);
      })
      .catch((err) => {
        const ts = Date.now();
        job.status = 'error';
        job.queueState = 'error';
        job.completedAt = ts;
        job.elapsedMs = Math.max(0, ts - job.createdAt);
        const lastStep = job.stepTimings[job.stepTimings.length - 1];
        if (lastStep && !lastStep.endedAt) {
          lastStep.endedAt = ts;
          lastStep.durationMs = Math.max(0, ts - lastStep.startedAt);
        }
        job.error = err instanceof Error ? err.message : String(err);
        job.message = job.error;
        this.jobEvents.emit(jobId, this.snapshotJob(job));
      });

    return this.snapshotJob(job);
  }

  private snapshotJob(job: AsyncJobRecord): AsyncJobRecord {
    const now = Date.now();
    const isRunning = job.status === 'running';
    return {
      ...job,
      elapsedMs: isRunning ? Math.max(0, now - job.createdAt) : job.elapsedMs,
      stepTimings: (job.stepTimings || []).map((st) => ({
        ...st,
        durationMs: st.endedAt ? st.durationMs : Math.max(0, now - st.startedAt),
      })),
    };
  }

  /** Running job of this server for a project (optionally a given command), if any. */
  findRunningJob(projectId: string, cmd?: string): AsyncJobRecord | null {
    const pid = String(projectId || '').trim().toLowerCase();
    for (const job of this.jobs.values()) {
      if (job.status !== 'running') continue;
      if (String(job.projectId || '').toLowerCase() !== pid) continue;
      if (cmd && job.cmd !== cmd) continue;
      return this.snapshotJob(job);
    }
    return null;
  }

  getJob(jobId: string): AsyncJobRecord | null {
    const job = this.jobs.get(jobId);
    return job ? this.snapshotJob(job) : null;
  }

  getTelemetrySummary({ projectId, limit = 25 }: { projectId?: string; limit?: number } = {}) {
    const pidFilter = String(projectId || '').trim().toLowerCase();
    const safeLimit = Math.max(1, Math.min(100, Math.round(Number(limit) || 25)));
    const filtered = pidFilter
      ? this.recentTimings.filter((t) => String(t.projectId || '').toLowerCase() === pidFilter)
      : this.recentTimings;

    const groups = new Map<string, RpcTimingEntry[]>();
    for (const entry of filtered) {
      if (!groups.has(entry.cmd)) groups.set(entry.cmd, []);
      groups.get(entry.cmd)!.push(entry);
    }

    const byCommand: CommandTimingStats[] = [];
    for (const [cmd, entries] of groups.entries()) {
      const sortedMs = entries.map((e) => e.totalMs).sort((a, b) => a - b);
      const count = entries.length;
      const okCount = entries.filter((e) => e.status === 'ok').length;
      const sum = sortedMs.reduce((acc, v) => acc + v, 0);
      const p95Idx = Math.min(sortedMs.length - 1, Math.floor(0.95 * (sortedMs.length - 1)));
      const last = entries[entries.length - 1];
      byCommand.push({
        cmd,
        lane: last.lane,
        count,
        okCount,
        errorCount: count - okCount,
        avgMs: Math.round((sum / count) * 10) / 10,
        p95Ms: sortedMs[p95Idx] ?? 0,
        minMs: sortedMs[0] ?? 0,
        maxMs: sortedMs[sortedMs.length - 1] ?? 0,
        lastMs: last.totalMs,
        lastPythonMs: last.pythonMs ?? null,
        lastStatus: last.status,
        lastAt: last.completedAt,
      });
    }
    byCommand.sort((a, b) => b.lastAt - a.lastAt || b.avgMs - a.avgMs);

    const activeJobs = Array.from(this.jobs.values())
      .filter((j) => j.status === 'running')
      .map((j) => this.snapshotJob(j));

    return {
      totalRecorded: filtered.length,
      byCommand,
      recentRuns: filtered.slice(-safeLimit).reverse(),
      activeJobs,
      pool: this.getStats(),
    };
  }

  subscribeJob(jobId: string, cb: (job: AsyncJobRecord) => void): () => void {
    this.jobEvents.on(jobId, cb);
    return () => {
      this.jobEvents.off(jobId, cb);
    };
  }
}

export const cadfabricRpc = new CadFabricRpcClient();
