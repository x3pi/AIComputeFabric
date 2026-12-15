import { spawn, type ChildProcessWithoutNullStreams } from 'child_process';
import { EventEmitter } from 'events';
import fs from 'fs';
import path from 'path';
import readline from 'readline';

export interface RpcProgressEvent {
  step: string;
  percent: number;
  message: string;
}

export interface AsyncJobRecord {
  jobId: string;
  status: 'running' | 'done' | 'error';
  queueState?: 'queued' | 'active' | 'done' | 'error';
  step: string;
  percent: number;
  message: string;
  projectId?: string;
  rev?: string;
  result?: any;
  error?: string;
  createdAt: number;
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
  heavy: LaneStats;
}

interface PendingReq {
  id: number;
  cmd: string;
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

type WorkerKind = 'fast' | 'heavy';

const HEAVY_CMDS = new Set([
  'create_project',
  'ui_upsert_project',
  'ui_run_stage',
  'floorplan_sync',
  'bim_params',
  'run_step',
  'sync_all_stages',
  'clash_check',
  'clash_resolve',
  'interior_rerender',
  'blender_render',
  'render_blueprint_archviz',
  'package_zip',
  'ai_intake_vision',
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
  private httpCounts: Record<WorkerKind, { busy: number; completed: number; failed: number }> = {
    fast: { busy: 0, completed: 0, failed: 0 },
    heavy: { busy: 0, completed: 0, failed: 0 },
  };

  constructor() {
    this.maxQueueSize = clampInt(process.env.AI_ARCHITECT_MAX_QUEUE_SIZE, 64, 4, 512);
    this.lanes = {
      fast: {
        poolSize: clampInt(process.env.AI_ARCHITECT_FAST_WORKERS, 2, 1, 8),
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
        });
        return;
      }

      if (Number(msg.id) !== active.id) return;

      clearTimeout(active.timer);
      slot.pending = null;
      slot.busy = false;
      if (msg.ok) {
        lane.completed += 1;
        active.resolve(msg.result);
      } else {
        lane.failed += 1;
        active.reject(new Error(msg.error || `AI Architect ${kind} Python RPC error`));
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
        active.reject(new Error(`AI Architect ${workerId} worker exited (code=${code})`));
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
        task.reject(new Error(`AI Architect ${kind} RPC timeout (${task.cmd}, ${task.timeoutMs}ms)`));
        this.pumpQueue(kind);
      }
    }, task.timeoutMs);

    slot.pending = {
      id,
      cmd: task.cmd,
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
      task.reject(err instanceof Error ? err : new Error(String(err)));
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
      let finalDone: { ok: boolean; result?: any; error?: string } | null = null;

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
            if (ev.event === 'progress') {
              onProgress?.({
                step: String(ev.step || ''),
                percent: Number(ev.percent || 0),
                message: String(ev.message || ''),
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
      return finalDone.result;
    } catch (err) {
      stats.failed += 1;
      throw err;
    } finally {
      clearTimeout(timer);
      stats.busy = Math.max(0, stats.busy - 1);
    }
  }

  shutdown() {
    (['fast', 'heavy'] as WorkerKind[]).forEach((kind) => {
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
    const kind: WorkerKind = HEAVY_CMDS.has(cmd) ? 'heavy' : 'fast';

    if (this.getHttpBackendConfig()) {
      return this.callViaHttp(kind, cmd, args, timeoutMs, onProgress);
    }

    const lane = this.lanes[kind];
    return new Promise((resolve, reject) => {
      const idleSlot = lane.queue.length === 0 ? this.getOrCreateIdleSlot(kind) : null;
      if (idleSlot) {
        const noopTimer = setTimeout(() => {}, 0);
        clearTimeout(noopTimer);
        this.dispatchOnSlot(kind, idleSlot, {
          cmd,
          args,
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
      heavy: snapLane('heavy'),
    };
  }

  startAsyncJob(
    cmd: string,
    args: Record<string, any>,
    meta: { projectId?: string; rev?: string; step?: string; timeoutMs?: number } = {}
  ): AsyncJobRecord {
    const jobId = `job_${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 7)}`;
    const job: AsyncJobRecord = {
      jobId,
      status: 'running',
      queueState: 'active',
      step: meta.step || cmd,
      percent: 5,
      message: 'Đang khởi chạy tác vụ AI Architect Backend...',
      projectId: meta.projectId,
      rev: meta.rev,
      createdAt: Date.now(),
    };
    this.jobs.set(jobId, job);

    // Prune old jobs (> 30 min)
    const cutoff = Date.now() - 30 * 60 * 1000;
    for (const [k, v] of this.jobs.entries()) {
      if (v.createdAt < cutoff) this.jobs.delete(k);
    }

    this.call(cmd, args, {
      timeoutMs: meta.timeoutMs ?? 240000,
      onProgress: (ev) => {
        job.queueState = ev.step === 'queued' ? 'queued' : 'active';
        job.step = ev.step || job.step;
        job.percent = ev.percent;
        job.message = ev.message;
        this.jobEvents.emit(jobId, { ...job });
      },
    })
      .then((result) => {
        job.status = 'done';
        job.queueState = 'done';
        job.percent = 100;
        job.message = 'Hoàn tất đồng bộ dữ liệu kỹ thuật.';
        job.result = result;
        this.jobEvents.emit(jobId, { ...job });
      })
      .catch((err) => {
        job.status = 'error';
        job.queueState = 'error';
        job.error = err instanceof Error ? err.message : String(err);
        job.message = job.error;
        this.jobEvents.emit(jobId, { ...job });
      });

    return { ...job };
  }

  getJob(jobId: string): AsyncJobRecord | null {
    return this.jobs.get(jobId) || null;
  }

  subscribeJob(jobId: string, cb: (job: AsyncJobRecord) => void): () => void {
    this.jobEvents.on(jobId, cb);
    return () => {
      this.jobEvents.off(jobId, cb);
    };
  }
}

export const cadfabricRpc = new CadFabricRpcClient();
