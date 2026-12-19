import { authService } from '../services/platformServices.js';

function cfHeaders(extra = {}) {
  const tok = authService.getSessionToken?.();
  return {
    'Content-Type': 'application/json',
    ...(tok ? { Authorization: `Bearer ${tok}` } : {}),
    ...(extra || {}),
  };
}

const inflightControllers = new Map();

function isAbortError(err) {
  return Boolean(err && (err.name === 'AbortError' || err.isAborted));
}

async function jsonRequest(url, options = {}) {
  const res = await fetch(url, {
    cache: 'no-store',
    credentials: 'same-origin',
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
      Boolean(data.bundle) ||
      Boolean(data.bundlePatch));
  if (!res.ok || (data.ok === false && !isBusinessValidationPayload)) {
    throw new Error(data.error || `Lỗi kết nối AI Architect (${res.status})`);
  }
  return data;
}

async function abortableJsonRequest(channelKey, url, options = {}) {
  const prev = inflightControllers.get(channelKey);
  if (prev) {
    try {
      prev.abort();
    } catch {
      // ignore
    }
  }
  const ctrl = typeof AbortController !== 'undefined' ? new AbortController() : null;
  if (ctrl) inflightControllers.set(channelKey, ctrl);
  try {
    return await jsonRequest(url, {
      ...options,
      ...(ctrl ? { signal: ctrl.signal } : {}),
    });
  } catch (err) {
    if (isAbortError(err)) {
      err.isAborted = true;
    }
    throw err;
  } finally {
    if (ctrl && inflightControllers.get(channelKey) === ctrl) {
      inflightControllers.delete(channelKey);
    }
  }
}

/**
 * Frontend API client for the unified CadFabric backend routes mounted on server.ts (V1 + V2).
 */
export const cadfabricService = {
  async listProjects() {
    const res = await fetch('/api/cadfabric/projects', {
      cache: 'no-store',
      credentials: 'same-origin',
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
      credentials: 'same-origin',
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
      credentials: 'same-origin',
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

  auditReferences(payload) {
    return jsonRequest('/api/cadfabric/v2/references/audit', {
      method: 'POST',
      body: JSON.stringify(payload || {}),
    });
  },

  consultConcept(payload) {
    return abortableJsonRequest('concept-consult', '/api/cadfabric/v2/concept/consult', {
      method: 'POST',
      body: JSON.stringify(payload || {}),
    });
  },

  consult2DConcept(payload) {
    return jsonRequest('/api/cadfabric/v2/references/consult-2d', {
      method: 'POST',
      body: JSON.stringify(payload || {}),
    });
  },

  import2DDrawing(payload) {
    return jsonRequest('/api/cadfabric/v2/import/2d-drawing', {
      method: 'POST',
      body: JSON.stringify(payload || {}),
    });
  },

  saveFeasibilityDecision(projectId, { rev = 'rev1', mode = 'approve_harmonized', userNotes = '', approvedSpatialContract = null, plan2dDataUrl = null, concept3dDataUrl = null } = {}) {
    return jsonRequest(`/api/cadfabric/v2/projects/${encodeURIComponent(projectId)}/feasibility/decide`, {
      method: 'POST',
      body: JSON.stringify({ rev, mode, userNotes, approvedSpatialContract, plan2dDataUrl, concept3dDataUrl }),
    });
  },

  mutateSpec(projectId, { rev = 'rev1', operations = [], createRevision = false, ackWarnings = true, rebuildFastGlb = true } = {}) {
    return jsonRequest(`/api/cadfabric/v2/projects/${encodeURIComponent(projectId)}/spec/mutate`, {
      method: 'PATCH',
      body: JSON.stringify({ rev, operations, createRevision, ackWarnings, rebuildFastGlb }),
    });
  },

  simulateBudget(projectId, { rev = 'rev1', tierId = 'standard', targetBudgetM = 0, autoFit = false, apply = false } = {}) {
    return abortableJsonRequest('budget-sim', `/api/cadfabric/v2/projects/${encodeURIComponent(projectId)}/budget/simulate`, {
      method: 'POST',
      body: JSON.stringify({ rev, tierId, targetBudgetM, autoFit, apply }),
    });
  },

  syncFloorplan(projectId, { rev = 'rev1', floorplan, freeze = true } = {}) {
    return abortableJsonRequest('floorplan-sync', `/api/cadfabric/v2/projects/${encodeURIComponent(projectId)}/floorplan`, {
      method: 'PUT',
      body: JSON.stringify({ rev, floorplan, freeze }),
    });
  },

  updateBimParams(projectId, { rev = 'rev1', params = {}, rebuildIfc = false, bundleMode = 'delta' } = {}) {
    return abortableJsonRequest('bim-params', `/api/cadfabric/v2/projects/${encodeURIComponent(projectId)}/bim-params`, {
      method: 'PATCH',
      body: JSON.stringify({ rev, params, rebuildIfc, bundleMode }),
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

  runPhotorealGauntlet(projectId, { rev = 'rev1', mode = 'fast', imageProvider = 'agy_cli', samples = 28, forceRegenRefs = false, resume = false } = {}) {
    return jsonRequest(`/api/cadfabric/v2/projects/${encodeURIComponent(projectId)}/gauntlet/run`, {
      method: 'POST',
      body: JSON.stringify({
        rev,
        mode,
        imageProvider,
        samples,
        forceRegenRefs,
        ...(resume ? { resume: true } : {}),
      }),
    });
  },

  getSovereignResumeInfo(projectId, { rev = 'rev1' } = {}) {
    return jsonRequest(
      `/api/cadfabric/v2/projects/${encodeURIComponent(projectId)}/gauntlet/resume-info?rev=${encodeURIComponent(rev)}`
    );
  },

  interiorAction(projectId, { rev = 'rev1', fixtureId, action = 'move', viewId = 'cf-int-f1', dxMm = 0, dyMm = 0, rotDelta = 15, newSku = null, finishHex = null, posNorm = null, bundleMode = 'delta' } = {}) {
    return jsonRequest(`/api/cadfabric/v2/projects/${encodeURIComponent(projectId)}/interior/action`, {
      method: 'POST',
      body: JSON.stringify({ rev, fixtureId, action, viewId, dxMm, dyMm, rotDelta, newSku, finishHex, posNorm, bundleMode }),
    });
  },

  updateStructure(projectId, { rev = 'rev1', foundationType, concreteGrade, steelGrade, bundleMode = 'delta' } = {}) {
    return jsonRequest(`/api/cadfabric/v2/projects/${encodeURIComponent(projectId)}/structure`, {
      method: 'PATCH',
      body: JSON.stringify({ rev, foundationType, concreteGrade, steelGrade, bundleMode }),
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

  syncAllStages(projectId, { rev = 'rev1', staleStages = [], uiPayload = null, bundleMode = 'delta' } = {}) {
    return abortableJsonRequest('sync-stages', `/api/cadfabric/v2/projects/${encodeURIComponent(projectId)}/sync`, {
      method: 'POST',
      body: JSON.stringify({ rev, staleStages, uiPayload, bundleMode }),
    });
  },

  getPackageZipUrl(projectId, rev = 'rev1') {
    return `/api/cadfabric/v2/projects/${encodeURIComponent(projectId)}/package.zip?rev=${encodeURIComponent(rev)}`;
  },

  auditConstructionReadiness(projectId, { rev = 'rev1' } = {}) {
    return jsonRequest(`/api/cadfabric/v2/projects/${encodeURIComponent(projectId)}/handover/audit`, {
      method: 'POST',
      body: JSON.stringify({ rev }),
    });
  },

  autofixHandoverBlockers(projectId, { rev = 'rev1', rebuildZip = true } = {}) {
    return jsonRequest(`/api/cadfabric/v2/projects/${encodeURIComponent(projectId)}/handover/autofix`, {
      method: 'POST',
      body: JSON.stringify({ rev, rebuildZip }),
    });
  },

  exportShowcaseVideo(
    projectId,
    { rev = 'rev1', videoMode = 'slideshow', fps = 30, secondsPerSlide = 3.0, frames = 30, samples = 12 } = {}
  ) {
    return jsonRequest(`/api/cadfabric/v2/projects/${encodeURIComponent(projectId)}/video/export`, {
      method: 'POST',
      body: JSON.stringify({ rev, videoMode, fps, secondsPerSlide, frames, samples }),
    });
  },

  applyProjectPricebook(projectId, payload = {}) {
    return jsonRequest(`/api/cadfabric/v2/projects/${encodeURIComponent(projectId)}/boq/pricebook`, {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  },

  getPricebookTemplateUrl(projectId, rev = 'rev1') {
    return `/api/cadfabric/v2/projects/${encodeURIComponent(projectId)}/boq/pricebook-template.csv?rev=${encodeURIComponent(rev)}`;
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

  chatEdit(
    projectId,
    {
      rev = 'rev1',
      message = '',
      stageId = 2,
      createRevision = false,
      targetGuid = null,
      selectedPart = null,
      penAnnotation = null,
      executionMode = null,
      bundleMode = 'delta',
    } = {}
  ) {
    return jsonRequest(`/api/cadfabric/v2/projects/${encodeURIComponent(projectId)}/chat-edit`, {
      method: 'POST',
      body: JSON.stringify({
        rev,
        message,
        stageId,
        createRevision,
        bundleMode,
        ...(targetGuid ? { targetGuid } : {}),
        ...(selectedPart ? { selectedPart } : {}),
        ...(penAnnotation ? { penAnnotation } : {}),
        ...(executionMode ? { executionMode } : {}),
      }),
    });
  },

  refineSovereign3D(projectId, { rev = 'rev1', instruction = '' } = {}) {
    return jsonRequest(`/api/cadfabric/v2/projects/${encodeURIComponent(projectId)}/sovereign/refine`, {
      method: 'POST',
      body: JSON.stringify({ rev, instruction }),
    });
  },

  getDossierPlan(projectId, { rev = 'rev1', mode = 'full' } = {}) {
    return jsonRequest(
      `/api/cadfabric/v2/projects/${encodeURIComponent(projectId)}/dossier/plan?rev=${encodeURIComponent(rev)}&mode=${encodeURIComponent(mode)}`
    );
  },

  runSovereignDossier(
    projectId,
    { rev = 'rev1', executionMode = 'agent_qa', maxRounds = 2, customInstruction = '', enableVlm = true, resume = false } = {}
  ) {
    return jsonRequest(`/api/cadfabric/v2/projects/${encodeURIComponent(projectId)}/dossier/sovereign/run`, {
      method: 'POST',
      body: JSON.stringify({ rev, executionMode, maxRounds, customInstruction, enableVlm, resume }),
    });
  },

  getSovereignDossierStatus(projectId, { rev = 'rev1' } = {}) {
    return jsonRequest(
      `/api/cadfabric/v2/projects/${encodeURIComponent(projectId)}/dossier/sovereign/status?rev=${encodeURIComponent(rev)}`
    );
  },

  gradeDossier(projectId, { rev = 'rev1', runColdSlaCheck = true, writeReports = true, runVisualCritic = true, enableVlm = true } = {}) {
    return jsonRequest(`/api/cadfabric/v2/projects/${encodeURIComponent(projectId)}/dossier/grade`, {
      method: 'POST',
      body: JSON.stringify({ rev, runColdSlaCheck, writeReports, runVisualCritic, enableVlm }),
    });
  },

  previewDossierSheet(projectId, { rev = 'rev1', sheetCode = 'KT-02' } = {}) {
    return jsonRequest(`/api/cadfabric/v2/projects/${encodeURIComponent(projectId)}/dossier/sheet-preview`, {
      method: 'POST',
      body: JSON.stringify({ rev, sheetCode }),
    });
  },

  refineDossierSheet(projectId, { rev = 'rev1', sheetCode = '', instruction = '', enableVlm = true } = {}) {
    return jsonRequest(`/api/cadfabric/v2/projects/${encodeURIComponent(projectId)}/dossier/refine`, {
      method: 'POST',
      body: JSON.stringify({ rev, sheetCode, instruction, enableVlm }),
    });
  },

  getHistory(projectId, { rev = 'rev1', limit = 50, includePreviews = false } = {}) {
    return jsonRequest(
      `/api/cadfabric/v2/projects/${encodeURIComponent(projectId)}/history?rev=${encodeURIComponent(rev)}&limit=${limit}&includePreviews=${includePreviews ? '1' : '0'}`
    );
  },

  undoHistory(projectId, { rev = 'rev1', rebuildIfc = true, bundleMode = 'delta' } = {}) {
    return jsonRequest(`/api/cadfabric/v2/projects/${encodeURIComponent(projectId)}/history/undo`, {
      method: 'POST',
      body: JSON.stringify({ rev, rebuildIfc, bundleMode }),
    });
  },

  redoHistory(projectId, { rev = 'rev1', rebuildIfc = true, bundleMode = 'delta' } = {}) {
    return jsonRequest(`/api/cadfabric/v2/projects/${encodeURIComponent(projectId)}/history/redo`, {
      method: 'POST',
      body: JSON.stringify({ rev, rebuildIfc, bundleMode }),
    });
  },

  rollbackHistory(projectId, { rev = 'rev1', txUid, rebuildIfc = true, bundleMode = 'delta' } = {}) {
    return jsonRequest(`/api/cadfabric/v2/projects/${encodeURIComponent(projectId)}/history/rollback`, {
      method: 'POST',
      body: JSON.stringify({ rev, txUid, rebuildIfc, bundleMode }),
    });
  },

  diffHistory(projectId, { txA, txB } = {}) {
    return jsonRequest(
      `/api/cadfabric/v2/projects/${encodeURIComponent(projectId)}/history/diff?txA=${encodeURIComponent(txA || '')}&txB=${encodeURIComponent(txB || '')}`
    );
  },

  addLouverSystem(projectId, payload = {}) {
    return jsonRequest(`/api/cadfabric/v2/projects/${encodeURIComponent(projectId)}/parametric/louver`, {
      method: 'POST',
      body: JSON.stringify(payload || {}),
    });
  },

  buildVnSmartRoof(projectId, payload = {}) {
    return jsonRequest(`/api/cadfabric/v2/projects/${encodeURIComponent(projectId)}/parametric/smart-roof`, {
      method: 'POST',
      body: JSON.stringify(payload || {}),
    });
  },

  buildVnGateFence(projectId, payload = {}) {
    return jsonRequest(`/api/cadfabric/v2/projects/${encodeURIComponent(projectId)}/parametric/gate-fence`, {
      method: 'POST',
      body: JSON.stringify(payload || {}),
    });
  },

  buildVnKitchenCabinet(projectId, payload = {}) {
    return jsonRequest(`/api/cadfabric/v2/projects/${encodeURIComponent(projectId)}/parametric/kitchen-cabinet`, {
      method: 'POST',
      body: JSON.stringify(payload || {}),
    });
  },

  exportStructuralHandoff(projectId, rev = 'rev1') {
    return jsonRequest(`/api/cadfabric/v2/projects/${encodeURIComponent(projectId)}/structure/handoff`, {
      method: 'POST',
      body: JSON.stringify({ rev }),
    });
  },

  approveStructuralBbs(projectId, payload = {}) {
    return jsonRequest(`/api/cadfabric/v2/projects/${encodeURIComponent(projectId)}/structure/approve-bbs`, {
      method: 'POST',
      body: JSON.stringify(payload || {}),
    });
  },

  previewTransaction(projectId, { rev = 'rev1', prompt = '', stageId = 5, targetGuid = null } = {}) {
    return jsonRequest(`/api/cadfabric/v2/projects/${encodeURIComponent(projectId)}/tx/preview`, {
      method: 'POST',
      body: JSON.stringify({ rev, prompt, stageId, ...(targetGuid ? { targetGuid } : {}) }),
    });
  },

  applyTransaction(projectId, { rev = 'rev1', txUid, rebuildIfc = true, rebuildDrawings = true, bundleMode = 'delta' } = {}) {
    return jsonRequest(`/api/cadfabric/v2/projects/${encodeURIComponent(projectId)}/tx/apply`, {
      method: 'POST',
      body: JSON.stringify({ rev, txUid, rebuildIfc, rebuildDrawings, bundleMode }),
    });
  },

  cancelTransaction(projectId, { txUid } = {}) {
    return jsonRequest(`/api/cadfabric/v2/projects/${encodeURIComponent(projectId)}/tx/cancel`, {
      method: 'POST',
      body: JSON.stringify({ txUid }),
    });
  },

  listBimCadTools() {
    return jsonRequest('/api/cadfabric/v2/bim-cad/tools');
  },

  previewBimCad(projectId, { rev = 'rev1', prompt = '', toolCalls = null, targetGuid = null } = {}) {
    return jsonRequest(`/api/cadfabric/v2/projects/${encodeURIComponent(projectId)}/bim-cad/preview`, {
      method: 'POST',
      body: JSON.stringify({
        rev,
        ...(prompt ? { prompt } : {}),
        ...(Array.isArray(toolCalls) && toolCalls.length ? { toolCalls } : {}),
        ...(targetGuid ? { targetGuid } : {}),
      }),
    });
  },

  applyBimCad(projectId, { rev = 'rev1', previewId = null, prompt = '', toolCalls = null, targetGuid = null, rebuildIfc = true } = {}) {
    return jsonRequest(`/api/cadfabric/v2/projects/${encodeURIComponent(projectId)}/bim-cad/apply`, {
      method: 'POST',
      body: JSON.stringify({
        rev,
        rebuildIfc,
        ...(previewId ? { previewId } : {}),
        ...(prompt ? { prompt } : {}),
        ...(Array.isArray(toolCalls) && toolCalls.length ? { toolCalls } : {}),
        ...(targetGuid ? { targetGuid } : {}),
      }),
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

  streamOrPollJob(jobId, handlers = {}) {
    return this.subscribeJobStream(jobId, handlers);
  },

  fastRender(projectId, { rev = 'rev1', camera = null, samples = 24, width = 960, height = 540 } = {}) {
    return jsonRequest(`/api/cadfabric/projects/${encodeURIComponent(projectId)}/fast-render`, {
      method: 'POST',
      body: JSON.stringify({ rev, ...(camera ? { camera } : {}), samples, width, height }),
    });
  },

  importDxf({ dxfContent, fileName = 'floorplan.dxf', projectId = null, projectTitle = '', rev = 'rev1' } = {}) {
    return jsonRequest('/api/cadfabric/import-dxf', {
      method: 'POST',
      body: JSON.stringify({
        dxfContent,
        fileName,
        ...(projectId ? { projectId } : {}),
        ...(projectTitle ? { projectTitle } : {}),
        rev,
      }),
    });
  },

  auditDesignSanity(projectId, { rev = 'rev1', autoRepair = false, rebuildIfc = false } = {}) {
    return jsonRequest(`/api/cadfabric/v2/projects/${encodeURIComponent(projectId)}/sanity/audit`, {
      method: 'POST',
      body: JSON.stringify({ rev, autoRepair, rebuildIfc }),
    });
  },

  validateSpatial(projectId, { rev = 'rev1' } = {}) {
    return jsonRequest(`/api/cadfabric/v2/projects/${encodeURIComponent(projectId)}/spatial/validate`, {
      method: 'POST',
      body: JSON.stringify({ rev }),
    });
  },

  repairSpatial(projectId, { rev = 'rev1', rebuildIfc = true } = {}) {
    return jsonRequest(`/api/cadfabric/v2/projects/${encodeURIComponent(projectId)}/spatial/repair`, {
      method: 'POST',
      body: JSON.stringify({ rev, rebuildIfc }),
    });
  },
};
