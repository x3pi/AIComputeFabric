import { isMockBackendMode } from '../config/appMode.js';
import {
  filterAndRankDesignTemplates,
  findDesignTemplateById,
} from '../data/designTemplateLibrary.js';
import { HOUSE_TEMPLATES } from '../data/houseTemplates.js';
import { apiClient } from './apiClient.js';
import { mockBackendService } from './mockBackendService.js';

/**
 * Configurable credit & token conversion policy (never hardcoded in UI text).
 * Adjust `vndPerToken`, `signupBonusVnd`, or stage costs here and UI copy updates automatically.
 */
export function sanitizeNetworkImageUrl(url) {
  if (!url || typeof url !== 'string') return null;
  const trimmed = url.trim();
  if (!trimmed || /^(data:|blob:)/i.test(trimmed)) return null;
  return trimmed;
}

export const CREDIT_POLICY_CONFIG = {
  get demoMode() {
    return isMockBackendMode();
  },
  creditToVndRate: 500, // 1 credit = 500đ
  signupBonusCredits: 1000, // 1.000 credit = 500.000đ
  signupBonusVnd: 500000,
  stage2Custom2DCostCredits: 0,
  stage2Build3DCostCredits: 150, // 150 credit / lượt tiêu chuẩn
  stage2Build3DCostVnd: 75000,
  fullPackageCredits: 4000, // 2.000.000đ · Tương đương 4.000 credit (GĐ 05–10)
  fullPackageVnd: 2000000,
  customTopupMinVnd: 50000,
  customTopupMaxVnd: 50000000,
  topupPackages: [
    { id: 'pack_200', label: '200 credit', credits: 200, amountVnd: 100000 },
    { id: 'pack_500', label: '500 credit', credits: 500, amountVnd: 250000 },
    { id: 'pack_1000', label: '1.000 credit', credits: 1000, amountVnd: 500000 },
    { id: 'pack_2000', label: '2.000 credit', credits: 2000, amountVnd: 1000000 },
    { id: 'pack_4000', label: '4.000 credit', credits: 4000, amountVnd: 2000000 },
  ],
  projectCheckpointKey: 'ai_architect_project_checkpoint_v1',
};

export function formatCredits(credits) {
  return `${Math.max(0, Math.round(Number(credits) || 0)).toLocaleString('vi-VN')} credit`;
}

export function getTokensForVnd(amountVnd, config = CREDIT_POLICY_CONFIG) {
  const rate = Number(config.creditToVndRate) > 0 ? Number(config.creditToVndRate) : 500;
  return Math.max(0, Math.floor((Number(amountVnd) || 0) / rate));
}

/**
 * Deterministic lightweight hash for caching identical AI requests without extra libraries.
 */
export function buildRequestHash(payload) {
  const raw = JSON.stringify(payload);
  let hash = 2166136261;
  for (let i = 0; i < raw.length; i += 1) {
    hash ^= raw.charCodeAt(i);
    hash = Math.imul(hash, 16777619);
  }
  return `h_${(hash >>> 0).toString(36)}`;
}

/**
 * Matches existing HOUSE_TEMPLATES against confirmed Stage 01 specifications
 * without invoking any AI service.
 */
export function getRecommendedHouseTemplates(requirements = {}) {
  const floors = Number(requirements.floors) || 3;
  const styleLower = String(requirements.style || '').toLowerCase();
  const area = (Number(requirements.landWidth) || 5) * (Number(requirements.landLength) || 20);
  const purposeLower = String(requirements.purpose || '').toLowerCase();

  const scored = HOUSE_TEMPLATES.map((tpl, index) => {
    let score = 0;
    if (floors === 1 && ['nha-cap-4', 'nha-vuon', 'nha-container', 'nha-tien-che'].includes(tpl.id)) {
      score += 5;
    } else if (floors >= 2 && floors <= 3 && ['nha-pho', 'nha-pho-lien-ke', 'biet-thu', 'shophouse'].includes(tpl.id)) {
      score += 5;
    } else if (floors >= 4 && ['can-ho-dich-vu', 'shophouse', 'nha-pho'].includes(tpl.id)) {
      score += 5;
    }

    if (area >= 140 && ['biet-thu', 'nha-vuon'].includes(tpl.id)) score += 3;
    if (area <= 110 && ['nha-pho', 'nha-pho-lien-ke', 'shophouse', 'nha-cap-4'].includes(tpl.id)) score += 2;

    if (purposeLower.includes('kinh doanh') && ['shophouse', 'nha-pho', 'can-ho-dich-vu'].includes(tpl.id)) {
      score += 5;
    }
    if (purposeLower.includes('nghỉ dưỡng') && ['biet-thu', 'nha-vuon', 'nha-container'].includes(tpl.id)) {
      score += 5;
    }
    if (purposeLower.includes('cho thuê') && ['can-ho-dich-vu', 'nha-tro', 'shophouse'].includes(tpl.id)) {
      score += 5;
    }

    if (styleLower.includes('mái nhật') || styleLower.includes('mái thái')) {
      if (['biet-thu', 'nha-cap-4', 'nha-vuon'].includes(tpl.id)) score += 3;
    }
    if (styleLower.includes('hiện đại') && ['nha-pho', 'biet-thu', 'nha-pho-lien-ke', 'shophouse'].includes(tpl.id)) {
      score += 2;
    }

    return { tpl, score, index };
  });

  return scored
    .sort((a, b) => b.score - a.score || a.index - b.index)
    .map((entry) => entry.tpl);
}

function pickDemoExteriorAsset({ requirements, customPrompt = '', preferredTemplateId = null }) {
  if (preferredTemplateId) {
    const designTpl = findDesignTemplateById(preferredTemplateId);
    if (designTpl) return designTpl;
    const exactHome = HOUSE_TEMPLATES.find((t) => t.id === preferredTemplateId);
    if (exactHome) return exactHome;
  }
  const lower = String(customPrompt || '').toLowerCase();
  if (lower.includes('shophouse') || lower.includes('kinh doanh')) {
    return findDesignTemplateById('tp-shophouse-kinh-doanh') || HOUSE_TEMPLATES.find((t) => t.id === 'shophouse') || HOUSE_TEMPLATES[0];
  }
  if (lower.includes('gara')) {
    return findDesignTemplateById('tp-gara-hong-san-vuon') || HOUSE_TEMPLATES[0];
  }
  if (lower.includes('bo cong') || lower.includes('cong')) {
    return findDesignTemplateById('tp-bo-cong-lam-go') || HOUSE_TEMPLATES[0];
  }
  if (lower.includes('biệt thự') || lower.includes('villa') || lower.includes('hồ bơi')) {
    return HOUSE_TEMPLATES.find((t) => t.id === 'biet-thu') || HOUSE_TEMPLATES[0];
  }
  if (lower.includes('cấp 4') || lower.includes('1 tầng') || lower.includes('mái ngói')) {
    return HOUSE_TEMPLATES.find((t) => t.id === 'nha-cap-4') || HOUSE_TEMPLATES[0];
  }
  if (lower.includes('vườn') || lower.includes('sân vườn')) {
    return findDesignTemplateById('tp-cong-san-vuon') || HOUSE_TEMPLATES.find((t) => t.id === 'nha-vuon') || HOUSE_TEMPLATES[0];
  }
  if (lower.includes('container')) {
    return HOUSE_TEMPLATES.find((t) => t.id === 'nha-container') || HOUSE_TEMPLATES[0];
  }
  const rankedDesign = filterAndRankDesignTemplates(requirements);
  if (rankedDesign.items[0]) return rankedDesign.items[0];
  const recommended = getRecommendedHouseTemplates(requirements);
  return recommended[0] || HOUSE_TEMPLATES[0];
}

// In-memory result cache keyed by normalized input hash (prevents redundant AI requests)
const exteriorResultCache = new Map();

export const aiService = {
  demoMode: CREDIT_POLICY_CONFIG.demoMode,

  async getTemplates() {
    return HOUSE_TEMPLATES;
  },

  async createProjectDraftSession(draft) {
    // Homepage stage persists locally in state; ready for Step 2 backend dispatch.
    return { draftId: draft.id, accepted: true };
  },

  getCachedResult(cacheKey) {
    return exteriorResultCache.get(cacheKey) || null;
  },

  /**
   * Builds a compact payload containing ONLY confirmed project specs + current custom request
   * (never sends full chat history).
   */
  buildCompactExteriorPayload({ requirements, customPrompt = '', attachments = [], templateId = null }) {
    return {
      specs: {
        landWidth: requirements.landWidth,
        landLength: requirements.landLength,
        floors: requirements.floors,
        bedrooms: requirements.bedrooms,
        style: requirements.style,
        targetBudgetM: requirements.targetBudgetM,
        purpose: requirements.purpose,
      },
      customPrompt: String(customPrompt || '').trim(),
      templateId: templateId || null,
      attachments: (attachments || []).map((f) => ({
        name: f.name,
        kind: f.kind,
        size: f.size,
      })),
    };
  },

  /**
   * Single consolidated request for Stage 02 2D exterior generation (Demo Mode by default).
   * - Reuses cached result immediately if inputs are unchanged.
   * - Does NOT call live external AI in Demo Mode.
   * - Does NOT auto-retry on failure.
   */
  async generateExterior2D({
    requirements = {},
    customPrompt = '',
    attachments = [],
    referenceImages = [],
    templateId = null,
    selectedDesignTemplate = null,
    exterior = {},
    projectCode = '',
    projectTitle = '',
    cadfabricProjectId = null,
    rev = 'rev1',
    signal,
  } = {}) {
    const compactPayload = this.buildCompactExteriorPayload({
      requirements,
      customPrompt,
      attachments,
      templateId,
    });
    const normalizedRefs = (
      Array.isArray(referenceImages) && referenceImages.length > 0
        ? referenceImages
        : (attachments || []).filter((a) => Boolean(a?.dataUrl))
    )
      .filter((img) => typeof img?.dataUrl === 'string' && img.dataUrl.startsWith('data:image/'))
      .slice(0, 8)
      .map((img, i) => ({
        name: String(img.name || `ref_${i + 1}.jpg`),
        role: String(img.role || 'reference'),
        dataUrl: img.dataUrl,
      }));
    const fullPayload = {
      ...compactPayload,
      projectCode,
      projectTitle,
      houseTypeId: requirements.houseTypeId || selectedDesignTemplate?.houseType || null,
      cadfabricProjectId: cadfabricProjectId || null,
      rev: rev || 'rev1',
      referenceImages: normalizedRefs,
      exterior: {
        previewTemplateId: exterior?.previewTemplateId || templateId || null,
        previewImageUrl: sanitizeNetworkImageUrl(exterior?.previewImageUrl || selectedDesignTemplate?.referenceImageUrl || null),
        roofType: exterior?.roofType || '',
        railingType: exterior?.railingType || 'glass',
        gateStyle: exterior?.gateStyle || 'modern-slat',
        balconyDepth: exterior?.balconyDepth ?? 1.2,
      },
      selectedDesignTemplate: selectedDesignTemplate
        ? {
            ...selectedDesignTemplate,
            referenceImageUrl: sanitizeNetworkImageUrl(selectedDesignTemplate.referenceImageUrl),
            imageUrl: sanitizeNetworkImageUrl(selectedDesignTemplate.imageUrl),
            customFacadeSpec: selectedDesignTemplate.customFacadeSpec || null,
          }
        : null,
    };
    const hash = buildRequestHash({
      task: 'stage2_2d',
      ...compactPayload,
      houseTypeId: fullPayload.houseTypeId,
      refImageCount: normalizedRefs.length,
    });

    const cached = exteriorResultCache.get(hash);
    if (cached && cached.bundle) {
      return { ...cached, fromCache: true, hash };
    }

    const demoAsset = pickDemoExteriorAsset({
      requirements,
      customPrompt,
      preferredTemplateId: templateId,
    });

    // Unified Mock Backend Mode: 0 external AI calls, deterministic local simulation & cache
    if (isMockBackendMode()) {
      const mockRes = await mockBackendService.generateExterior2D({
        requirements,
        customPrompt,
        attachments,
        templateId,
        signal,
      });
      const result = { ...mockRes, hash };
      exteriorResultCache.set(hash, result);
      return result;
    }

    try {
      const response = await apiClient.request('/ai/architect/exterior-2d', {
        method: 'POST',
        signal,
        headers: getAuthHeaders(),
        body: JSON.stringify(fullPayload),
      });
      const result = {
        hash,
        mode: 'live',
        imageUrl: response?.imageUrl || exterior?.previewImageUrl || demoAsset.image,
        templateId: response?.templateId || templateId || demoAsset.id,
        label: response?.label || `Phối cảnh 2D · ${demoAsset.name}`,
        summary: response?.summary || 'Đã hoàn tất tạo hình ảnh ngoại thất 2D.',
        projectId: response?.projectId || null,
        rev: response?.rev || 'rev1',
        bundle: response?.bundle || null,
        payloadSent: fullPayload,
      };
      exteriorResultCache.set(hash, result);
      return { ...result, fromCache: false };
    } catch (err) {
      if (err?.name === 'AbortError') throw err;
      const fallback = await mockBackendService.generateExterior2D({
        requirements,
        customPrompt,
        attachments,
        templateId,
        signal,
      });
      return { ...fallback, hash, fromFallback: true };
    }
  },

  /**
   * Single consolidated request for Stage 02 3D model build (explicitly triggered ONLY after user confirms).
   * - Reuses cached 3D build if inputs unchanged.
   * - Runs CadFabric Python intake + fast standalone GLB generation on backend.
   */
  async generateExterior3D({
    requirements = {},
    exterior = {},
    interior = null,
    conceptConsultation = null,
    referenceImages = [],
    selectedDesignTemplate = null,
    studioPartMaterials = null,
    projectCode = '',
    projectTitle = '',
    cadfabricProjectId = null,
    rev = 'rev1',
    feasibilityDecision = null,
    feasibilityReport = null,
    approvedSpatialContract = null,
    plan2dDataUrl = null,
    section2dDataUrl = null,
    concept3dDataUrl = null,
    onProgress,
    signal,
  } = {}) {
    const normalizedRefs = (Array.isArray(referenceImages) ? referenceImages : [])
      .filter((img) => typeof img?.dataUrl === 'string' && img.dataUrl.startsWith('data:image/'))
      .slice(0, 8)
      .map((img, i) => ({
        name: String(img.name || `ref_${i + 1}.jpg`),
        role: String(img.role || 'reference'),
        dataUrl: img.dataUrl,
      }));
    const compactPayload = {
      projectCode,
      projectTitle,
      houseTypeId: requirements.houseTypeId || selectedDesignTemplate?.houseType || null,
      cadfabricProjectId: cadfabricProjectId || null,
      rev: rev || 'rev1',
      referenceImages: normalizedRefs,
      feasibilityDecision: feasibilityDecision || null,
      feasibilityReport: feasibilityReport || null,
      approvedSpatialContract: approvedSpatialContract || null,
      plan2dDataUrl: plan2dDataUrl || null,
      section2dDataUrl: section2dDataUrl || null,
      concept3dDataUrl: concept3dDataUrl || null,
      interior: interior || null,
      conceptConsultation: conceptConsultation || null,
      specs: {
        landWidth: requirements.landWidth,
        landLength: requirements.landLength,
        floors: requirements.floors,
        bedrooms: requirements.bedrooms,
        style: requirements.style,
        purpose: requirements.purpose,
        targetBudgetM: requirements.targetBudgetM,
        houseTypeId: requirements.houseTypeId || selectedDesignTemplate?.houseType || null,
      },
      exterior: {
        source: exterior.source || 'template',
        previewTemplateId: exterior.previewTemplateId || selectedDesignTemplate?.templateId || null,
        previewImageUrl: sanitizeNetworkImageUrl(exterior.previewImageUrl || selectedDesignTemplate?.referenceImageUrl || selectedDesignTemplate?.imageUrl || null),
        customPrompt: exterior.customPrompt || '',
        roofType: exterior.roofType || '',
        roofKind: exterior.roofKind || selectedDesignTemplate?.roofKind || '',
        roofColorHex: exterior.roofColorHex || '',
        facadeMaterial: exterior.facadeMaterial || '',
        facadeMaterialLabel: exterior.facadeMaterialLabel || '',
        facadeAccentHex: exterior.facadeAccentHex || '',
        paintColorHex: exterior.paintColorHex || '',
        paintColorLabel: exterior.paintColorLabel || '',
        doorMaterial: exterior.doorMaterial || '',
        railingType: exterior.railingType || 'glass',
        gateStyle: exterior.gateStyle || 'modern-slat',
        balconyStyle: exterior.balconyStyle || 'cantilever',
        balconyDepth: exterior.balconyDepth ?? 1.2,
        doorStyle: exterior.doorStyle || 'glass-sliding',
        doorSize: exterior.doorSize || 'medium',
        doorPosition: exterior.doorPosition || 'center',
        windowCount: exterior.windowCount ?? 3,
        windowStyle: exterior.windowStyle || 'modern-alu',
        windowSize: exterior.windowSize || 'medium',
        windowPosition: exterior.windowPosition || 'center',
        customNotes: Array.isArray(exterior.customNotes) ? exterior.customNotes : [],
        trees: Array.isArray(exterior.trees) ? exterior.trees : [],
      },
      selectedDesignTemplate: selectedDesignTemplate
        ? {
            templateId: selectedDesignTemplate.templateId,
            name: selectedDesignTemplate.name,
            houseType: selectedDesignTemplate.houseType,
            referenceImageUrl: sanitizeNetworkImageUrl(selectedDesignTemplate.referenceImageUrl || selectedDesignTemplate.imageUrl || null),
            customFacadeSpec: selectedDesignTemplate.customFacadeSpec || null,
            architecture: selectedDesignTemplate.architecture || null,
            customEdits: selectedDesignTemplate.customEdits || {},
            editNotes: selectedDesignTemplate.editNotes || [],
          }
        : null,
      studioPartMaterials: studioPartMaterials || null,
    };
    const hash = buildRequestHash({
      task: 'stage2_3d',
      specs: compactPayload.specs,
      tpl: compactPayload.selectedDesignTemplate?.templateId || null,
      edits: compactPayload.selectedDesignTemplate?.customEdits || {},
      ext: compactPayload.exterior,
      refImageCount: normalizedRefs.length,
    });

    const cached = exteriorResultCache.get(hash);
    if (cached && cached.bundle) {
      return { ...cached, fromCache: true, hash };
    }

    if (isMockBackendMode()) {
      const mockRes = await mockBackendService.generateExterior3D({
        requirements,
        exterior,
        selectedDesignTemplate,
        signal,
      });
      const result = { ...mockRes, hash };
      exteriorResultCache.set(hash, result);
      return result;
    }

    const response = await apiClient.request('/ai/architect/exterior-3d', {
      method: 'POST',
      signal,
      headers: getAuthHeaders(),
      body: JSON.stringify({ ...compactPayload, async: true, useAi: true }),
    });

    let finalPayload = response;
    if (response?.async && response?.jobId) {
      finalPayload = await new Promise((resolve, reject) => {
        let settled = false;
        let pollTimer = null;
        let source = null;

        const cleanup = () => {
          if (pollTimer) {
            window.clearTimeout(pollTimer);
            pollTimer = null;
          }
          if (source) {
            try {
              source.close();
            } catch {
              // ignore close error
            }
            source = null;
          }
          signal?.removeEventListener('abort', onAbort);
        };

        const finishDone = (ev) => {
          if (settled) return;
          settled = true;
          cleanup();
          resolve({
            ok: true,
            ready3D: true,
            projectId: ev.projectId || ev.result?.projectId,
            rev: ev.rev || ev.result?.rev || 'rev1',
            glbUrl: ev.bundle?.assets?.glbUrl || null,
            aiSynthesis: ev.aiSynthesis || ev.result?.aiSynthesis || ev.bundle?.aiSynthesis || null,
            sovereignJobId: ev.sovereignJobId || ev.result?.sovereignJobId || null,
            sovereignJob: ev.sovereignJob || ev.result?.sovereignJob || null,
            bundle: ev.bundle || null,
          });
        };

        const finishErr = (msg) => {
          if (settled) return;
          settled = true;
          cleanup();
          reject(new Error(msg || 'Không thể dựng mô hình 3D từ AI trên máy chủ.'));
        };

        const onAbort = () => {
          if (settled) return;
          settled = true;
          cleanup();
          const err = new Error('Aborted');
          err.name = 'AbortError';
          reject(err);
        };
        if (signal?.aborted) {
          onAbort();
          return;
        }
        signal?.addEventListener('abort', onAbort, { once: true });

        const schedulePollFallback = () => {
          if (settled || pollTimer) return;
          const poll = async () => {
            if (settled) return;
            try {
              const snap = await apiClient.request(
                `/cadfabric/v2/jobs/${encodeURIComponent(response.jobId)}`,
                { signal, headers: getAuthHeaders() }
              );
              if (snap?.status === 'done') {
                finishDone(snap);
                return;
              }
              if (snap?.status === 'error') {
                finishErr(snap.error || snap.message);
                return;
              }
              onProgress?.(snap);
            } catch (e) {
              if (e?.name === 'AbortError') return;
            }
            if (!settled) pollTimer = window.setTimeout(poll, 1200);
          };
          pollTimer = window.setTimeout(poll, 1000);
        };

        source = new EventSource(
          `/api/cadfabric/v2/jobs/${encodeURIComponent(response.jobId)}/stream`
        );
        source.onmessage = (event) => {
          if (settled) return;
          try {
            const ev = JSON.parse(event.data);
            if (ev?.done) {
              if (ev.status === 'error') finishErr(ev.error || ev.message);
              else finishDone(ev);
            } else {
              onProgress?.(ev);
            }
          } catch {
            // ignore keepalive frame
          }
        };
        source.onerror = () => {
          try {
            source?.close();
          } catch {
            // ignore
          }
          source = null;
          schedulePollFallback();
        };
      });
    }

    const result = { hash, mode: 'live', ready3D: true, ...finalPayload };
    exteriorResultCache.set(hash, result);
    return { ...result, fromCache: false };
  },

  /**
   * Shared 10-Stage Simulation Engine entrypoint (Mock mode runs locally with 0 AI tokens;
   * Live mode forwards to backend without modifying any UI component).
   */
  getStageSimulationPlan(stageId) {
    return mockBackendService.getStageSimulationPlan(stageId);
  },

  async simulateStage(stageId, opts = {}) {
    if (isMockBackendMode()) {
      return mockBackendService.simulateStageDesign(stageId, opts);
    }
    const st = opts.state || {};
    const req = st.requirements || {};
    try {
      return await apiClient.request(`/ai/architect/stages/${encodeURIComponent(stageId)}/run`, {
        method: 'POST',
        headers: getAuthHeaders(),
        body: JSON.stringify({
          stageId,
          projectCode: st.projectCode || 'default',
          projectTitle: st.projectTitle || '',
          houseTypeId: req.houseTypeId || st.selectedDesignTemplate?.houseType || null,
          requirements: req,
          exterior: st.exterior ? { ...st.exterior, previewImageUrl: sanitizeNetworkImageUrl(st.exterior.previewImageUrl) } : {},
          selectedDesignTemplate: st.selectedDesignTemplate
            ? {
                ...st.selectedDesignTemplate,
                referenceImageUrl: sanitizeNetworkImageUrl(st.selectedDesignTemplate.referenceImageUrl),
                imageUrl: sanitizeNetworkImageUrl(st.selectedDesignTemplate.imageUrl),
                customFacadeSpec: st.selectedDesignTemplate.customFacadeSpec || null,
              }
            : null,
          studioPartMaterials: st.studio?.partMaterials || null,
          cadfabricProjectId: st.cadfabric?.projectId || null,
          rev: st.cadfabric?.rev || 'rev1',
          tierId: st.budget?.tierId || 'standard',
          floorplan: Number(stageId) === 4 ? st.floorplan || null : null,
          bimParams: Number(stageId) === 5 ? st.bim?.params || null : null,
          structure: Number(stageId) === 7 ? st.structure || null : null,
        }),
      });
    } catch {
      return mockBackendService.simulateStageDesign(stageId, opts);
    }
  },

  /**
   * Shared keyword + project-state chat responder across all 10 stages (Mock mode = 0 AI tokens).
   */
  evaluateStageChat(payload) {
    return mockBackendService.evaluateStageChatResponse(payload);
  },

  async dispatchGenerationJob(draft) {
    if (isMockBackendMode()) {
      return { ok: true, mode: 'mock', jobId: `mock_job_${Date.now().toString(36)}`, draftId: draft.id };
    }
    return apiClient.request('/ai/architect/jobs', {
      method: 'POST',
      headers: getAuthHeaders(),
      body: JSON.stringify({
        draftId: draft.id,
        prompt: draft.prompt,
        stageId: draft.stageId || 2,
        projectCode: draft.projectCode || 'default',
        projectTitle: draft.projectTitle || '',
        houseTypeId: draft.houseTypeId || null,
        requirements: draft.requirements || {},
        cadfabricProjectId: draft.cadfabricProjectId || null,
        rev: draft.rev || 'rev1',
        selectedTemplateId: draft.selectedTemplateId,
        preferences: draft.preferences,
        attachmentMeta: (draft.attachments || []).map((item) => ({
          name: item.name,
          mimeType: item.mimeType,
          size: item.size,
          kind: item.kind,
        })),
      }),
    });
  },
};

const ACCEPTED_MIME_PREFIXES = ['image/', 'video/', 'application/pdf', 'application/dxf', 'image/vnd.dxf', 'text/plain'];
const ACCEPTED_FILE_EXTS = ['.dxf', '.dwg', '.ifc', '.pdf', '.png', '.jpg', '.jpeg', '.webp'];

export const uploadService = {
  validateFiles(fileList, maxSizeMb = 50) {
    const maxBytes = maxSizeMb * 1024 * 1024;
    const validFiles = [];
    const rejectedNames = [];

    Array.from(fileList || []).forEach((file) => {
      const lowerName = String(file.name || '').toLowerCase();
      const okMime = Boolean(file.type) && ACCEPTED_MIME_PREFIXES.some((prefix) => file.type.startsWith(prefix));
      const okExt = ACCEPTED_FILE_EXTS.some((ext) => lowerName.endsWith(ext));
      if ((okMime || okExt) && file.size <= maxBytes) {
        validFiles.push(file);
      } else {
        rejectedNames.push(file.name);
      }
    });

    return { validFiles, rejectedNames };
  },

  async uploadWithConsent(files, endpoint = '/api/uploads') {
    const formData = new FormData();
    files.forEach((f) => formData.append('files', f));
    const response = await fetch(endpoint, { method: 'POST', body: formData });
    if (!response.ok) throw new Error('Tải tệp lên thất bại.');
    return response.json();
  },
};

/**
 * Independent Smart Contract Service Adapter (EVM / Viem / Wagmi ready).
 * Never prompts wallet connection on homepage and never embeds private keys.
 */
export const smartContractService = {
  isConfigured: false,
  getNetworkConfig() {
    return null;
  },
  async prepareOwnershipProof(draftHash) {
    return { status: 'unconfigured', draftHash };
  },
};

// Auth & live project persistence helpers
const LIVE_AUTH_STORAGE_KEY = 'ai_architect_live_auth_v1';
const LIVE_WORKSPACE_STORAGE_KEY = 'ai_architect_live_workspace_v2';
let inMemoryAuthToken = null;
let inMemoryPresenterUser = null;
let liveSyncTimer = null;
const recentlyDeletedProjectCodes = new Set();
const serverUpdatedAtByCode = new Map();

function readLocalJson(key) {
  try {
    const raw = window.localStorage.getItem(key);
    return raw ? JSON.parse(raw) : null;
  } catch {
    return null;
  }
}

function writeLocalJson(key, val) {
  try {
    window.localStorage.setItem(key, JSON.stringify(val));
  } catch {
    // Ignore storage quota / private mode errors
  }
}

function removeLocalKey(key) {
  try {
    window.localStorage.removeItem(key);
  } catch {
    // Ignore
  }
}

function stripHeavyInlineDataUrls(obj) {
  if (!obj || typeof obj !== 'object') return obj;
  if (Array.isArray(obj)) {
    return obj.map((item) => stripHeavyInlineDataUrls(item));
  }
  const out = {};
  for (const [k, v] of Object.entries(obj)) {
    // Privacy Rule 1: never send user data:/blob: image URLs in network persistence payloads
    if (typeof v === 'string' && /^(data:|blob:)/i.test(v.trim())) {
      out[k] = null;
      continue;
    }
    if (v && typeof v === 'object') {
      out[k] = stripHeavyInlineDataUrls(v);
    } else {
      out[k] = v;
    }
  }
  return out;
}

export function extractPersistedWorkspaceSnapshot(state) {
  if (!state || typeof state !== 'object') return null;
  const recentMessages = Array.isArray(state.messages)
    ? state.messages.slice(-60).map((m) => stripHeavyInlineDataUrls(m))
    : [];
  const versions = Array.isArray(state.versions)
    ? state.versions.slice(0, 10).map((v) => ({
        ...v,
        snapshot: v.snapshot ? stripHeavyInlineDataUrls(v.snapshot) : undefined,
      }))
    : [];

  return {
    viewMode: state.viewMode || 'home',
    projectCode: state.projectCode || 'ARC-000128',
    projectTitle: state.projectTitle || 'Nhà phố 3 tầng hiện đại',
    currentStage: Number(state.currentStage) || 1,
    completedStages: Array.isArray(state.completedStages) ? state.completedStages : [],
    staleStages: Array.isArray(state.staleStages) ? state.staleStages : [],
    rightViewTab: state.rightViewTab || '3d',
    selectedTemplateId: state.selectedTemplateId ?? null,
    selectedDesignTemplate: state.selectedDesignTemplate
      ? stripHeavyInlineDataUrls(state.selectedDesignTemplate)
      : null,
    stage1Flow: state.stage1Flow ? { ...state.stage1Flow } : undefined,
    requirements: state.requirements ? { ...state.requirements } : undefined,
    exterior: state.exterior ? stripHeavyInlineDataUrls(state.exterior) : undefined,
    budget: state.budget ? { ...state.budget } : undefined,
    floorplan: state.floorplan ? stripHeavyInlineDataUrls(state.floorplan) : undefined,
    bim: state.bim ? { ...state.bim } : undefined,
    interior: state.interior ? stripHeavyInlineDataUrls(state.interior) : undefined,
    structure: state.structure ? { ...state.structure } : undefined,
    mep: state.mep ? { ...state.mep } : undefined,
    boqOptimized: Boolean(state.boqOptimized),
    docs: state.docs ? { ...state.docs } : undefined,
    studio: state.studio
      ? {
          selectedPart: state.studio.selectedPart || 'facade',
          lightingMode: state.studio.lightingMode || 'daylight',
          modifiedParts: state.studio.modifiedParts || {},
          partMaterials: state.studio.partMaterials || {},
          lastAiSynthesis: state.studio.lastAiSynthesis || null,
        }
      : undefined,
    cadfabricRef: {
      active: Boolean(state.cadfabric?.active),
      projectId: state.cadfabric?.projectId || null,
      rev: state.cadfabric?.rev || 'rev1',
      preferGlb: Boolean(state.cadfabric?.preferGlb),
    },
    messages: recentMessages,
    versions,
  };
}

function getAuthHeaders() {
  return inMemoryAuthToken
    ? {
        'Content-Type': 'application/json',
        Authorization: `Bearer ${inMemoryAuthToken}`,
      }
    : { 'Content-Type': 'application/json' };
}

async function parseJsonSafe(response) {
  try {
    return await response.json();
  } catch {
    return {};
  }
}

export const projectCheckpointService = {
  save(snapshot) {
    try {
      window.sessionStorage.setItem(
        CREDIT_POLICY_CONFIG.projectCheckpointKey,
        JSON.stringify({ savedAt: Date.now(), snapshot })
      );
    } catch {
      // Ignore storage restrictions in embedded iframes
    }
  },
  load() {
    try {
      const raw = window.sessionStorage.getItem(CREDIT_POLICY_CONFIG.projectCheckpointKey);
      if (!raw) return null;
      const parsed = JSON.parse(raw);
      return parsed?.snapshot || null;
    } catch {
      return null;
    }
  },
  clear() {
    try {
      window.sessionStorage.removeItem(CREDIT_POLICY_CONFIG.projectCheckpointKey);
    } catch {
      // Ignore
    }
  },
};

export const projectPersistenceService = {
  setServerUpdatedAt(projectCode, iso) {
    const clean = String(projectCode || '').trim().toUpperCase();
    const val = String(iso || '').trim();
    if (clean && val) serverUpdatedAtByCode.set(clean, val);
  },
  getServerUpdatedAt(projectCode) {
    const clean = String(projectCode || '').trim().toUpperCase();
    return clean ? serverUpdatedAtByCode.get(clean) || null : null;
  },
  writeLocalSnapshotOnly(state, serverUpdatedAt = null) {
    if (isMockBackendMode()) return;
    const snapshot = extractPersistedWorkspaceSnapshot(state);
    if (!snapshot?.projectCode) return;
    if (recentlyDeletedProjectCodes.has(String(snapshot.projectCode || '').trim().toUpperCase())) {
      return;
    }
    const tsMs = serverUpdatedAt ? Date.parse(serverUpdatedAt) : NaN;
    writeLocalJson(LIVE_WORKSPACE_STORAGE_KEY, {
      savedAt: Number.isFinite(tsMs) ? tsMs : Date.now(),
      serverUpdatedAt: serverUpdatedAt || this.getServerUpdatedAt(snapshot.projectCode) || null,
      snapshot,
    });
  },
  cancelPendingSync(projectCode = null) {
    if (liveSyncTimer) {
      clearTimeout(liveSyncTimer);
      liveSyncTimer = null;
    }
    const clean = String(projectCode || '').trim().toUpperCase();
    if (clean) {
      recentlyDeletedProjectCodes.add(clean);
      serverUpdatedAtByCode.delete(clean);
    }
  },
  clearDeletedMarker(projectCode = null) {
    const clean = String(projectCode || '').trim().toUpperCase();
    if (clean) recentlyDeletedProjectCodes.delete(clean);
  },
  saveSnapshot(state) {
    if (isMockBackendMode()) {
      mockBackendService.saveWorkspaceSnapshot(state);
      return;
    }
    const snapshot = extractPersistedWorkspaceSnapshot(state);
    if (!snapshot) return;
    if (recentlyDeletedProjectCodes.has(String(snapshot.projectCode || '').trim().toUpperCase())) {
      return;
    }
    writeLocalJson(LIVE_WORKSPACE_STORAGE_KEY, { savedAt: Date.now(), snapshot });

    const shouldSyncRemote =
      Boolean(snapshot.projectCode) &&
      (snapshot.messages.length > 0 ||
        snapshot.completedStages.length > 0 ||
        snapshot.cadfabricRef?.active);
    if (!shouldSyncRemote) return;

    if (liveSyncTimer) window.clearTimeout(liveSyncTimer);
    liveSyncTimer = window.setTimeout(() => {
      liveSyncTimer = null;
      this.saveProjectNow(state).catch(() => {});
    }, 350);
  },
  loadSnapshot() {
    if (isMockBackendMode()) {
      return mockBackendService.loadWorkspaceSnapshot();
    }
    const saved = readLocalJson(LIVE_WORKSPACE_STORAGE_KEY);
    return saved?.snapshot || null;
  },
  clearSnapshot() {
    this.cancelPendingSync();
    removeLocalKey(LIVE_WORKSPACE_STORAGE_KEY);
    if (isMockBackendMode()) {
      mockBackendService.clearWorkspaceSnapshot();
    }
  },
  async listProjects() {
    if (isMockBackendMode()) return { ok: true, projects: [] };
    try {
      const res = await fetch('/api/projects', { headers: getAuthHeaders(), cache: 'no-store' });
      const data = await parseJsonSafe(res);
      return { ok: res.ok && Boolean(data.ok), status: res.status, ...data };
    } catch {
      return { ok: false, projects: [] };
    }
  },
  async createProject(init = {}) {
    if (isMockBackendMode()) return { ok: false };
    try {
      const res = await fetch('/api/projects', {
        method: 'POST',
        headers: getAuthHeaders(),
        body: JSON.stringify(init),
      });
      const data = await parseJsonSafe(res);
      if (res.ok && data?.ok && data.project?.projectCode && data.project?.updatedAt) {
        this.setServerUpdatedAt(data.project.projectCode, data.project.updatedAt);
      }
      return { ok: res.ok && Boolean(data.ok), status: res.status, ...data };
    } catch {
      return { ok: false, error: 'Không thể tạo dự án mới trên máy chủ.' };
    }
  },
  async fetchProject(projectCode) {
    if (isMockBackendMode() || !projectCode) return { ok: false };
    try {
      const res = await fetch(`/api/projects/${encodeURIComponent(projectCode)}`, {
        headers: getAuthHeaders(),
        cache: 'no-store',
      });
      const data = await parseJsonSafe(res);
      if (res.ok && data?.ok && data.project?.projectCode && data.project?.updatedAt) {
        this.setServerUpdatedAt(data.project.projectCode, data.project.updatedAt);
      }
      return { ok: res.ok && Boolean(data.ok), status: res.status, ...data };
    } catch {
      return { ok: false, error: 'Không thể tải dữ liệu dự án từ máy chủ.' };
    }
  },
  async saveProjectNow(state, extraMeta = {}, options = {}) {
    if (isMockBackendMode()) return { ok: true };
    const snapshot = extractPersistedWorkspaceSnapshot(state);
    if (!snapshot?.projectCode) return { ok: false };
    const normCode = String(snapshot.projectCode || '').trim().toUpperCase();
    if (recentlyDeletedProjectCodes.has(normCode)) {
      return { ok: false, skippedDeleted: true };
    }
    const baseUpdatedAt =
      options?.force || options?.allowShrink ? undefined : this.getServerUpdatedAt(normCode) || undefined;
    writeLocalJson(LIVE_WORKSPACE_STORAGE_KEY, {
      savedAt: Date.now(),
      serverUpdatedAt: baseUpdatedAt || null,
      snapshot,
    });
    try {
      const res = await fetch(`/api/projects/${encodeURIComponent(snapshot.projectCode)}/state`, {
        method: 'PUT',
        headers: getAuthHeaders(),
        body: JSON.stringify({
          snapshot,
          meta: extraMeta,
          ...(baseUpdatedAt ? { baseUpdatedAt } : {}),
          ...(options?.allowShrink ? { allowShrink: true } : {}),
        }),
      });
      const data = await parseJsonSafe(res);
      if (res.status === 409 && data?.code === 'STALE_SNAPSHOT_CONFLICT') {
        if (data.project?.updatedAt) {
          this.setServerUpdatedAt(normCode, data.project.updatedAt);
        }
        if (data.snapshot) {
          writeLocalJson(LIVE_WORKSPACE_STORAGE_KEY, {
            savedAt: Date.now(),
            serverUpdatedAt: data.project?.updatedAt || null,
            snapshot: data.snapshot,
          });
          if (typeof window !== 'undefined' && typeof CustomEvent !== 'undefined') {
            window.dispatchEvent(
              new CustomEvent('ai-architect:snapshot-conflict', {
                detail: { project: data.project || null, snapshot: data.snapshot },
              })
            );
          }
        }
        return { ok: false, conflict: true, status: 409, ...data };
      }
      if (res.ok && data?.ok && data.project?.updatedAt) {
        this.setServerUpdatedAt(normCode, data.project.updatedAt);
      }
      return { ok: res.ok && Boolean(data.ok), status: res.status, ...data };
    } catch {
      return { ok: false };
    }
  },
  async duplicateProject(projectCode) {
    if (isMockBackendMode() || !projectCode) return { ok: false };
    try {
      const res = await fetch(`/api/projects/${encodeURIComponent(projectCode)}/duplicate`, {
        method: 'POST',
        headers: getAuthHeaders(),
      });
      const data = await parseJsonSafe(res);
      if (res.ok && data?.ok && data.project?.projectCode && data.project?.updatedAt) {
        this.setServerUpdatedAt(data.project.projectCode, data.project.updatedAt);
      }
      return { ok: res.ok && Boolean(data.ok), status: res.status, ...data };
    } catch {
      return { ok: false, error: 'Không thể nhân bản dự án.' };
    }
  },
  async createRevision(projectCode, payload = {}) {
    if (isMockBackendMode() || !projectCode) return { ok: false };
    try {
      const res = await fetch(`/api/projects/${encodeURIComponent(projectCode)}/revisions`, {
        method: 'POST',
        headers: getAuthHeaders(),
        body: JSON.stringify(payload),
      });
      const data = await parseJsonSafe(res);
      return { ok: res.ok && Boolean(data.ok), status: res.status, ...data };
    } catch {
      return { ok: false, error: 'Không thể tạo phiên bản BIM mới.' };
    }
  },
  async listTrash() {
    if (isMockBackendMode()) return { ok: true, items: [] };
    try {
      const res = await fetch('/api/projects/trash', { headers: getAuthHeaders(), cache: 'no-store' });
      const data = await parseJsonSafe(res);
      return { ok: res.ok && Boolean(data.ok), status: res.status, ...data };
    } catch {
      return { ok: false, items: [] };
    }
  },
  async restoreFromTrash(trashId) {
    if (isMockBackendMode() || !trashId) return { ok: false };
    try {
      const res = await fetch(`/api/projects/trash/${encodeURIComponent(trashId)}/restore`, {
        method: 'POST',
        headers: getAuthHeaders(),
      });
      const data = await parseJsonSafe(res);
      if (res.ok && data?.ok && data?.project?.projectCode) {
        this.clearDeletedMarker(data.project.projectCode);
      }
      return { ok: res.ok && Boolean(data.ok), status: res.status, ...data };
    } catch {
      return { ok: false, error: 'Không thể khôi phục dự án.' };
    }
  },
  async deleteProject(projectCode) {
    if (isMockBackendMode() || !projectCode) return { ok: false };
    this.cancelPendingSync(projectCode);
    try {
      const res = await fetch(`/api/projects/${encodeURIComponent(projectCode)}`, {
        method: 'DELETE',
        headers: getAuthHeaders(),
      });
      const data = await parseJsonSafe(res);
      if (!res.ok || !data?.ok) {
        this.clearDeletedMarker(projectCode);
      }
      return { ok: res.ok && Boolean(data.ok), status: res.status, ...data };
    } catch {
      this.clearDeletedMarker(projectCode);
      return { ok: false, error: 'Không thể xóa dự án.' };
    }
  },
};

export const authService = {
  setSessionToken(token, user = null) {
    inMemoryAuthToken = token || null;
    inMemoryPresenterUser = user || null;
    if (!isMockBackendMode() && token) {
      writeLocalJson(LIVE_AUTH_STORAGE_KEY, { token, user: user || null });
    }
  },

  getSessionToken() {
    this.hasSession();
    return inMemoryAuthToken || null;
  },

  hasSession() {
    if (inMemoryAuthToken && inMemoryPresenterUser) {
      return true;
    }
    if (isMockBackendMode()) {
      return mockBackendService.hasSession();
    }
    if (!inMemoryAuthToken) {
      const saved = readLocalJson(LIVE_AUTH_STORAGE_KEY);
      if (saved?.token) {
        inMemoryAuthToken = saved.token;
        inMemoryPresenterUser = saved.user || null;
      }
    }
    return Boolean(inMemoryAuthToken);
  },

  restoreSession() {
    if (isMockBackendMode()) {
      return mockBackendService.restoreSessionUser();
    }
    const saved = readLocalJson(LIVE_AUTH_STORAGE_KEY);
    if (saved?.token && saved?.user) {
      inMemoryAuthToken = saved.token;
      inMemoryPresenterUser = saved.user;
      return saved.user;
    }
    return null;
  },

  clearSession() {
    const prevHeaders = getAuthHeaders();
    inMemoryAuthToken = null;
    inMemoryPresenterUser = null;
    removeLocalKey(LIVE_AUTH_STORAGE_KEY);
    if (!isMockBackendMode() && prevHeaders.Authorization) {
      fetch('/api/auth/logout', { method: 'POST', headers: prevHeaders }).catch(() => {});
    }
    if (isMockBackendMode()) {
      mockBackendService.clearSession();
    }
  },

  async requestOtp({ mode = 'register', email = '', phone = '', identifier = '' }) {
    if (isMockBackendMode()) {
      return mockBackendService.requestOtp({ mode, email, phone, identifier });
    }
    try {
      const res = await fetch('/api/auth/otp/request', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ mode, email, phone, identifier }),
      });
      const data = await parseJsonSafe(res);
      return { ok: res.ok && Boolean(data.ok), status: res.status, ...data };
    } catch {
      return { ok: false, error: 'Không thể kết nối máy chủ gửi OTP. Vui lòng thử lại.' };
    }
  },

  async resendOtp(challengeId) {
    if (isMockBackendMode()) {
      return mockBackendService.resendOtp(challengeId);
    }
    try {
      const res = await fetch('/api/auth/otp/resend', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ challengeId }),
      });
      const data = await parseJsonSafe(res);
      return { ok: res.ok && Boolean(data.ok), status: res.status, ...data };
    } catch {
      return { ok: false, error: 'Không thể gửi lại mã OTP lúc này.' };
    }
  },

  async verifyOtp({ challengeId, code }) {
    if (isMockBackendMode()) {
      return mockBackendService.verifyOtp({ challengeId, code });
    }
    try {
      const res = await fetch('/api/auth/otp/verify', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ challengeId, code }),
      });
      const data = await parseJsonSafe(res);
      if (!res.ok || !data.ok) {
        return { ok: false, status: res.status, error: data.error || 'Mã OTP chưa chính xác.' };
      }
      inMemoryAuthToken = data.token || null;
      inMemoryPresenterUser = data.user || null;
      if (data.token) {
        writeLocalJson(LIVE_AUTH_STORAGE_KEY, { token: data.token, user: data.user || null });
      }
      return {
        ok: true,
        demoMode: Boolean(data.demoMode),
        user: data.user,
        email: data.user?.email || '',
        phone: data.user?.phone || '',
        credits: Number(data.user?.credits ?? 0),
        fullPackageActive: Boolean(data.user?.fullPackageActive),
        fullPackageProjectIds: Array.isArray(data.user?.fullPackageProjectIds)
          ? data.user.fullPackageProjectIds
          : [],
        grantedBonus: Boolean(data.user?.justGrantedBonus),
        bonusCredits: Number(data.user?.bonusCreditsGranted ?? 0),
        paymentGatewayMode: data.user?.paymentGatewayMode || 'demo',
      };
    } catch {
      return { ok: false, error: 'Không thể xác thực OTP lúc này. Vui lòng thử lại.' };
    }
  },
};

export const paymentService = {
  async fetchAccountState() {
    if (isMockBackendMode()) {
      return mockBackendService.fetchAccountState();
    }
    if (!inMemoryAuthToken) return { ok: false, code: 'UNAUTHORIZED' };
    try {
      const res = await fetch('/api/billing/me', { headers: getAuthHeaders(), cache: 'no-store' });
      const data = await parseJsonSafe(res);
      return { ok: res.ok && Boolean(data.ok), status: res.status, ...data };
    } catch {
      return { ok: false, error: 'Không thể đồng bộ số dư credit.' };
    }
  },

  async estimateTask({
    taskType,
    stageId = 2,
    projectId = 'default',
    prompt = '',
    isMajorChange = false,
    localToolHandled = false,
  }) {
    if (isMockBackendMode()) {
      return mockBackendService.estimateTask({
        taskType,
        stageId,
        projectId,
        prompt,
        isMajorChange,
        localToolHandled,
      });
    }
    try {
      const res = await fetch('/api/billing/tasks/estimate', {
        method: 'POST',
        headers: getAuthHeaders(),
        body: JSON.stringify({
          taskType,
          stageId,
          projectId,
          prompt,
          isMajorChange,
          localToolHandled,
        }),
      });
      const data = await parseJsonSafe(res);
      return { ok: res.ok && Boolean(data.ok), status: res.status, ...data };
    } catch {
      return { ok: false, error: 'Không thể ước tính credit tác vụ lúc này.' };
    }
  },

  async holdTaskCredits({
    taskId,
    taskType,
    stageId = 2,
    projectId = 'default',
    prompt = '',
    isMajorChange = false,
    approvedMaxCredits,
  }) {
    if (isMockBackendMode()) {
      return mockBackendService.holdTaskCredits({
        taskId,
        taskType,
        stageId,
        projectId,
        prompt,
        isMajorChange,
        approvedMaxCredits,
      });
    }
    try {
      const res = await fetch('/api/billing/tasks/hold', {
        method: 'POST',
        headers: getAuthHeaders(),
        body: JSON.stringify({
          taskId,
          taskType,
          stageId,
          projectId,
          prompt,
          isMajorChange,
          approvedMaxCredits,
        }),
      });
      const data = await parseJsonSafe(res);
      return { ok: res.ok && Boolean(data.ok), status: res.status, ...data };
    } catch {
      return { ok: false, error: 'Không thể kiểm tra & tạm giữ credit với máy chủ.' };
    }
  },

  async commitTaskCredits(taskId) {
    if (isMockBackendMode()) {
      return mockBackendService.commitTaskCredits(taskId);
    }
    if (!inMemoryAuthToken) return { ok: false };
    try {
      const res = await fetch('/api/billing/tasks/commit', {
        method: 'POST',
        headers: getAuthHeaders(),
        body: JSON.stringify({ taskId }),
      });
      const data = await parseJsonSafe(res);
      return { ok: res.ok && Boolean(data.ok), status: res.status, ...data };
    } catch {
      return { ok: false, error: 'Không thể ghi nhận trừ credit.' };
    }
  },

  async releaseTaskCredits(taskId, reason = 'failed') {
    if (isMockBackendMode()) {
      return mockBackendService.releaseTaskCredits(taskId, reason);
    }
    if (!inMemoryAuthToken) return { ok: false };
    try {
      const res = await fetch('/api/billing/tasks/release', {
        method: 'POST',
        headers: getAuthHeaders(),
        body: JSON.stringify({ taskId, reason }),
      });
      const data = await parseJsonSafe(res);
      return { ok: res.ok && Boolean(data.ok), status: res.status, ...data };
    } catch {
      return { ok: false };
    }
  },

  async createOrder({ kind, packId, customAmountVnd, projectId = 'default' }) {
    if (isMockBackendMode()) {
      return mockBackendService.createOrder({ kind, packId, customAmountVnd, projectId });
    }
    try {
      const res = await fetch('/api/billing/orders', {
        method: 'POST',
        headers: getAuthHeaders(),
        body: JSON.stringify({ kind, packId, customAmountVnd, projectId }),
      });
      const data = await parseJsonSafe(res);
      return { ok: res.ok && Boolean(data.ok), status: res.status, ...data };
    } catch {
      return { ok: false, error: 'Không thể tạo mã QR thanh toán lúc này.' };
    }
  },

  async checkOrderStatus(orderId) {
    if (isMockBackendMode()) {
      return mockBackendService.checkOrderStatus(orderId);
    }
    try {
      const res = await fetch(`/api/billing/orders/${encodeURIComponent(orderId)}/status`, {
        headers: getAuthHeaders(),
      });
      const data = await parseJsonSafe(res);
      return { ok: res.ok && Boolean(data.ok), status: res.status, ...data };
    } catch {
      return { ok: false, error: 'Chưa thể kiểm tra trạng thái thanh toán.' };
    }
  },

  async confirmDemoOrder(orderId) {
    if (isMockBackendMode()) {
      return mockBackendService.confirmDemoOrder(orderId);
    }
    try {
      const res = await fetch(`/api/billing/orders/${encodeURIComponent(orderId)}/demo-confirm`, {
        method: 'POST',
        headers: getAuthHeaders(),
      });
      const data = await parseJsonSafe(res);
      return { ok: res.ok && Boolean(data.ok), status: res.status, ...data };
    } catch {
      return { ok: false, error: 'Không thể xác nhận giao dịch thử nghiệm.' };
    }
  },
};

export const stageAccessService = {
  async authorizeStage(stageId, { action = 'view', projectId = 'default' } = {}) {
    if (isMockBackendMode() && !(inMemoryAuthToken && inMemoryPresenterUser)) {
      return mockBackendService.authorizeStage(stageId, { action, projectId });
    }
    const safeStage = Math.max(1, Math.min(10, Math.floor(Number(stageId) || 1)));
    const safeAction = encodeURIComponent(String(action || 'view'));
    const safeProject = encodeURIComponent(String(projectId || 'default'));
    try {
      const res = await fetch(
        `/api/stages/${safeStage}/authorize?action=${safeAction}&projectId=${safeProject}`,
        { headers: getAuthHeaders() }
      );
      const data = await parseJsonSafe(res);
      if (res.status === 401) {
        inMemoryAuthToken = null;
        inMemoryPresenterUser = null;
        try {
          window.localStorage.removeItem(LIVE_AUTH_STORAGE_KEY);
        } catch {
          // ignore storage errors
        }
      }
      return {
        ok: res.ok && Boolean(data.ok),
        allowed: Boolean(res.ok && data.allowed),
        status: res.status,
        ...data,
      };
    } catch {
      return {
        ok: false,
        allowed: false,
        status: 0,
        code: 'NETWORK_ERROR',
        error: 'Không thể xác minh quyền truy cập giai đoạn lúc này.',
      };
    }
  },
};

export const workspace3dService = {
  isLoaded: false,
  async preloadEngine() {
    return { ready: false };
  },
};

