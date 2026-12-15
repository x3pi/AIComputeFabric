import { authService } from '../services/platformServices.js';

function cfHeaders(extra = {}) {
  const tok = authService.getSessionToken?.();
  return {
    'Content-Type': 'application/json',
    ...(tok ? { Authorization: `Bearer ${tok}` } : {}),
    ...(extra || {}),
  };
}

async function jsonRequest(url, options = {}) {
  const res = await fetch(url, {
    cache: 'no-store',
    ...options,
    headers: cfHeaders(options.headers),
  });
  const data = await res.json().catch(() => ({}));
  const isBusinessValidationPayload =
    res.ok &&
    data.ok === false &&
    (Array.isArray(data.issues) ||
      Array.isArray(data.lockedConflicts) ||
      typeof data.replyVi === 'string' ||
      Boolean(data.bundle));
  if (!res.ok || (data.ok === false && !isBusinessValidationPayload)) {
    throw new Error(data.error || `Lỗi kết nối AI Architect (${res.status})`);
  }
  return data;
}

/**
 * Frontend API client for the unified CadFabric backend routes mounted on server.ts (V1 + V2).
 */
export const cadfabricService = {
  async listProjects() {
    const res = await fetch('/api/cadfabric/projects', {
      cache: 'no-store',
      headers: cfHeaders(),
    });
    if (!res.ok) {
      throw new Error(`Không thể tải danh sách dự án AI Architect (${res.status})`);
    }
    return res.json();
  },

  async fetchBundle(projectId, rev = null) {
    const qs = rev ? `?rev=${encodeURIComponent(rev)}` : '';
    const res = await fetch(`/api/cadfabric/projects/${encodeURIComponent(projectId)}/bundle${qs}`, {
      cache: 'no-store',
      headers: cfHeaders(),
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      throw new Error(err.error || `Không thể tải hồ sơ AI Architect (${res.status})`);
    }
    return res.json();
  },

  async initPresenterSession(projectId) {
    const res = await fetch('/api/cadfabric/presenter-session', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ projectId }),
    });
    const data = await res.json().catch(() => ({}));
    if (res.ok && data.ok && data.token) {
      authService.setSessionToken(data.token, data.user || null);
      return data;
    }
    return { ok: false, error: data.error || 'Không thể khởi tạo phiên trình diễn.' };
  },

  createProject(payload) {
    return jsonRequest('/api/cadfabric/v2/projects', {
      method: 'POST',
      body: JSON.stringify(payload || {}),
    });
  },

  mutateSpec(projectId, { rev = 'rev1', operations = [], createRevision = false, ackWarnings = true, rebuildFastGlb = true } = {}) {
    return jsonRequest(`/api/cadfabric/v2/projects/${encodeURIComponent(projectId)}/spec/mutate`, {
      method: 'PATCH',
      body: JSON.stringify({ rev, operations, createRevision, ackWarnings, rebuildFastGlb }),
    });
  },

  simulateBudget(projectId, { rev = 'rev1', tierId = 'standard', targetBudgetM = 0, autoFit = false, apply = false } = {}) {
    return jsonRequest(`/api/cadfabric/v2/projects/${encodeURIComponent(projectId)}/budget/simulate`, {
      method: 'POST',
      body: JSON.stringify({ rev, tierId, targetBudgetM, autoFit, apply }),
    });
  },

  syncFloorplan(projectId, { rev = 'rev1', floorplan, freeze = true } = {}) {
    return jsonRequest(`/api/cadfabric/v2/projects/${encodeURIComponent(projectId)}/floorplan`, {
      method: 'PUT',
      body: JSON.stringify({ rev, floorplan, freeze }),
    });
  },

  updateBimParams(projectId, { rev = 'rev1', params = {}, rebuildIfc = false } = {}) {
    return jsonRequest(`/api/cadfabric/v2/projects/${encodeURIComponent(projectId)}/bim-params`, {
      method: 'PATCH',
      body: JSON.stringify({ rev, params, rebuildIfc }),
    });
  },

  rerenderInteriorShot(projectId, { rev = 'rev1', shotPrefix = '05_', samples = 48 } = {}) {
    return jsonRequest(`/api/cadfabric/v2/projects/${encodeURIComponent(projectId)}/interior/rerender`, {
      method: 'POST',
      body: JSON.stringify({ rev, shotPrefix, samples }),
    });
  },

  renderArchvizShowcase(projectId, { rev = 'rev1', samples = 18, shots = null } = {}) {
    return jsonRequest(`/api/cadfabric/v2/projects/${encodeURIComponent(projectId)}/archviz/render`, {
      method: 'POST',
      body: JSON.stringify({ rev, samples, shots }),
    });
  },

  interiorAction(projectId, { rev = 'rev1', fixtureId, action = 'move', viewId = 'cf-int-f1', dxMm = 0, dyMm = 0, rotDelta = 15, newSku = null, finishHex = null, posNorm = null } = {}) {
    return jsonRequest(`/api/cadfabric/v2/projects/${encodeURIComponent(projectId)}/interior/action`, {
      method: 'POST',
      body: JSON.stringify({ rev, fixtureId, action, viewId, dxMm, dyMm, rotDelta, newSku, finishHex, posNorm }),
    });
  },

  updateStructure(projectId, { rev = 'rev1', foundationType, concreteGrade, steelGrade } = {}) {
    return jsonRequest(`/api/cadfabric/v2/projects/${encodeURIComponent(projectId)}/structure`, {
      method: 'PATCH',
      body: JSON.stringify({ rev, foundationType, concreteGrade, steelGrade }),
    });
  },

  checkMepClashes(projectId, { rev = 'rev1', force = true } = {}) {
    return jsonRequest(`/api/cadfabric/v2/projects/${encodeURIComponent(projectId)}/mep/clash-check`, {
      method: 'POST',
      body: JSON.stringify({ rev, force }),
    });
  },

  resolveMepClashes(projectId, { rev = 'rev1', clashIds = null } = {}) {
    return jsonRequest(`/api/cadfabric/v2/projects/${encodeURIComponent(projectId)}/mep/clash-resolve`, {
      method: 'POST',
      body: JSON.stringify({ rev, clashIds }),
    });
  },

  optimizeBoq(projectId, { rev = 'rev1', tierId = 'saving' } = {}) {
    return jsonRequest(`/api/cadfabric/v2/projects/${encodeURIComponent(projectId)}/boq/optimize`, {
      method: 'POST',
      body: JSON.stringify({ rev, tierId }),
    });
  },

  recordApproval(projectId, { rev = 'rev1', role = 'architect', approverName, licenseId = '', note = '' } = {}) {
    return jsonRequest(`/api/cadfabric/v2/projects/${encodeURIComponent(projectId)}/approvals`, {
      method: 'POST',
      body: JSON.stringify({ rev, role, approverName, licenseId, note }),
    });
  },

  syncAllStages(projectId, { rev = 'rev1', staleStages = [], uiPayload = null } = {}) {
    return jsonRequest(`/api/cadfabric/v2/projects/${encodeURIComponent(projectId)}/sync`, {
      method: 'POST',
      body: JSON.stringify({ rev, staleStages, uiPayload }),
    });
  },

  getPackageZipUrl(projectId, rev = 'rev1') {
    return `/api/cadfabric/v2/projects/${encodeURIComponent(projectId)}/package.zip?rev=${encodeURIComponent(rev)}`;
  },

  listRevisions(projectId) {
    return jsonRequest(`/api/cadfabric/v2/projects/${encodeURIComponent(projectId)}/revisions`);
  },

  compareRevisions(projectId, revA, revB) {
    return jsonRequest(
      `/api/cadfabric/v2/projects/${encodeURIComponent(projectId)}/revisions/compare?a=${encodeURIComponent(revA)}&b=${encodeURIComponent(revB)}`
    );
  },

  getLocks(projectId) {
    return jsonRequest(`/api/cadfabric/v2/projects/${encodeURIComponent(projectId)}/locks`);
  },

  setLock(projectId, { rev = 'rev1', elementId, locked = true, by = 'KTS Chủ trì', reason = '' } = {}) {
    return jsonRequest(`/api/cadfabric/v2/projects/${encodeURIComponent(projectId)}/locks`, {
      method: 'POST',
      body: JSON.stringify({ rev, elementId, locked, by, reason }),
    });
  },

  chatEdit(projectId, { rev = 'rev1', message = '', stageId = 2, createRevision = false } = {}) {
    return jsonRequest(`/api/cadfabric/v2/projects/${encodeURIComponent(projectId)}/chat-edit`, {
      method: 'POST',
      body: JSON.stringify({ rev, message, stageId, createRevision }),
    });
  },

  subscribeJobStream(jobId, { onProgress, onDone, onError } = {}) {
    if (!jobId) return () => {};
    let closed = false;
    let pollTimer = null;
    let es = null;

    const cleanup = () => {
      closed = true;
      if (pollTimer) {
        clearTimeout(pollTimer);
        pollTimer = null;
      }
      if (es) {
        try {
          es.close();
        } catch {
          // Ignore close errors
        }
        es = null;
      }
    };

    const startPollingFallback = () => {
      if (closed) return;
      const poll = async () => {
        if (closed) return;
        try {
          const data = await jsonRequest(`/api/cadfabric/v2/jobs/${encodeURIComponent(jobId)}`);
          if (closed) return;
          if (data.status === 'done' || data.done) {
            cleanup();
            onDone?.(data);
            return;
          }
          if (data.status === 'error') {
            cleanup();
            onError?.(new Error(data.error || 'Job error'));
            return;
          }
          onProgress?.(data);
        } catch {
          // Keep retrying briefly while job runs
        }
        if (!closed) {
          pollTimer = setTimeout(poll, 1500);
        }
      };
      pollTimer = setTimeout(poll, 800);
    };

    if (typeof EventSource === 'undefined') {
      startPollingFallback();
      return cleanup;
    }

    es = new EventSource(`/api/cadfabric/v2/jobs/${encodeURIComponent(jobId)}/stream`);
    es.onmessage = (ev) => {
      if (closed) return;
      try {
        const data = JSON.parse(ev.data);
        if (data.status === 'done' || data.done) {
          cleanup();
          if (data.status === 'error') onError?.(new Error(data.error || 'Job error'));
          else onDone?.(data);
        } else {
          onProgress?.(data);
        }
      } catch {
        // Ignore malformed frame
      }
    };
    es.onerror = () => {
      if (closed) return;
      if (es) {
        try {
          es.close();
        } catch {
          // Ignore
        }
        es = null;
      }
      startPollingFallback();
    };
    return cleanup;
  },
};
