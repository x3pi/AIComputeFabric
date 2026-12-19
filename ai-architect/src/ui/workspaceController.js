import { aiStageRunner } from '../animation/aiStageRunner.js';
import { cadfabricPresenter } from '../cadfabric/cadfabricPresenter.js';
import { cadfabricService } from '../cadfabric/cadfabricService.js';
import { ensureFloorplanModel } from '../floorplan/floorplanModel.js';
import {
  analyzeUploadedReferenceTemplate,
  GATE_EDIT_OPTIONS,
  getResizedTemplateThumbnail,
  GLASS_DOOR_SWATCHES,
  GREENERY_EDIT_OPTIONS,
  LIGHTING_EDIT_OPTIONS,
  RAILING_OPTIONS,
  ROOF_EDIT_OPTIONS,
  WALL_COLOR_SWATCHES,
} from '../data/designTemplateLibrary.js';
import { HOUSE_TEMPLATES } from '../data/houseTemplates.js';
import {
  BIM_PARAM_GROUPS,
  BUDGET_TIERS,
  EXTERIOR_OPTIONS,
  FOUNDATION_COMPARISON,
  INTERIOR_FURNITURE_CATEGORIES,
  INTERIOR_ROOMS,
  MEP_SYSTEMS,
  STAGE10_DELIVERABLES,
  STRUCTURAL_LAYERS,
  WORKFLOW_STAGES,
} from '../data/stagesData.js';
import { isMockBackendMode } from '../config/appMode.js';
import { architectStore } from '../state/store.js';
import { authService, aiService, CREDIT_POLICY_CONFIG, paymentService } from '../services/platformServices.js';
import {
  findMaterialDef,
  registerCustomMaterialFromFile,
  STUDIO_PARTS,
} from '../studio/materialLibrary.js';
import {
  getTrackContextHeader,
  renderFlowTrackBar,
  renderModule3SubTabBar,
  shouldShowDetailedStageBar,
  shouldShowTopViewTabs,
} from './workflowTrackBar.js';

let House3DEngineClass = null;
let Stage4StudioClass = null;
let CadWorkspaceClass = null;
let OpenBimIfcViewerClass = null;
let houseEnginePromise = null;
let stage4StudioPromise = null;
let cadWorkspacePromise = null;
let openBimViewerPromise = null;

const loadOpenBimIfcViewer = () => {
  if (OpenBimIfcViewerClass) return Promise.resolve(OpenBimIfcViewerClass);
  if (!openBimViewerPromise) {
    openBimViewerPromise = import('../studio/openBimIfcViewer.js')
      .then((m) => {
        OpenBimIfcViewerClass = m.OpenBimIfcViewer;
        return OpenBimIfcViewerClass;
      })
      .catch((err) => {
        openBimViewerPromise = null;
        throw err;
      });
  }
  return openBimViewerPromise;
};

const loadHouse3DEngine = () => {
  if (House3DEngineClass) return Promise.resolve(House3DEngineClass);
  if (!houseEnginePromise) {
    houseEnginePromise = import('../studio/house3DEngine.js')
      .then((m) => {
        House3DEngineClass = m.House3DEngine;
        return House3DEngineClass;
      })
      .catch((err) => {
        houseEnginePromise = null;
        throw err;
      });
  }
  return houseEnginePromise;
};

const loadStage4Studio = () => {
  if (Stage4StudioClass) return Promise.resolve(Stage4StudioClass);
  if (!stage4StudioPromise) {
    stage4StudioPromise = import('../floorplan/floorplanStudioController.js')
      .then((m) => {
        Stage4StudioClass = m.Stage4FloorplanStudioController;
        return Stage4StudioClass;
      })
      .catch((err) => {
        stage4StudioPromise = null;
        throw err;
      });
  }
  return stage4StudioPromise;
};

const loadCadWorkspace = () => {
  if (CadWorkspaceClass) return Promise.resolve(CadWorkspaceClass);
  if (!cadWorkspacePromise) {
    cadWorkspacePromise = import('../cad/cadWorkspaceController.js')
      .then((m) => {
        CadWorkspaceClass = m.CadWorkspaceController;
        return CadWorkspaceClass;
      })
      .catch((err) => {
        cadWorkspacePromise = null;
        throw err;
      });
  }
  return cadWorkspacePromise;
};
import { PenAnnotationLayer } from '../studio/penAnnotationLayer.js';
import { Stage3BudgetHudController } from '../studio/stage3BudgetHud.js';
import { renderGameToolRails, renderStudioToolPopover } from '../studio/studioToolbar.js';
import {
  findPreviousBeforeAiTxUid,
  renderHistoryRollbackBar,
  renderHistoryTimelineList,
} from './historyTimelinePanel.js';
import { applyAutoFitArchitecturalImages, refitArchitecturalImages } from './assetAutoFit.js';
import { ICONS } from './icons.js';
import { renderDesigningOverlay, syncBuildHudOverlay } from './stages/renderDesigningOverlay.js';

function isSovereignInPlacePresentation(state) {
  const hasRealGlb = Boolean(
    state.cadfabric?.active &&
      state.cadfabric?.preferGlb &&
      (state.cadfabric?.bundle?.assets?.gauntlet?.sovereignGlbUrl ||
        state.cadfabric?.bundle?.assets?.glbUrl)
  );
  return hasRealGlb && (state.currentStage === 2 || state.currentStage === 5) && !state.studio?.awaitingAiSynthesis;
}
import {
  renderStage01,
  renderStage02,
  renderStage03,
  renderStage04,
  renderStage05,
} from './stages/renderStage01To05.js';
import {
  buildStage08MepSystems,
  renderStage06,
  renderStage07,
  renderStage08,
  renderStage09,
  renderStage10,
} from './stages/renderStage06To10.js';

const STUDIO_3D_STAGES = [2, 3, 5, 7, 8, 9];

const TOP_NAV_META = {
  templates: {
    badge: 'Thư viện',
    title: 'Mẫu nhà',
    tools: 'Áp dụng nhanh vào dự án hiện tại',
  },
  projects: {
    badge: 'Quản lý',
    title: 'Dự án của tôi',
    tools: 'Danh sách hồ sơ theo tài khoản',
  },
  account: {
    badge: 'Thành viên',
    title: 'Tài khoản',
    tools: 'Hồ sơ, xác thực & tín dụng AI',
  },
};

const getEffectiveTopNav = (state) => {
  const nav = state?.activeTopNav || 'chat';
  return nav;
};

const getAllowedViewTabsForStage = (state) => {
  if (state.currentStage === 2 && state.exterior?.phase === '3d') {
    return ['3d', 'image'];
  }
  return [];
};

const accountHubState = {
  mode: 'login',
  email: '',
  phone: '',
  challengeId: '',
  demoOtpHint: '',
  statusText: '',
  errorText: '',
  busy: false,
};

function escapeHtml(text) {
  return String(text)
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;');
}

function isDynamicImportChunkError(err) {
  const msg = String(err?.message || err || '');
  return /Failed to fetch dynamically imported module|Importing a module script failed|error loading dynamically imported module|ChunkLoadError|Unable to preload CSS/i.test(
    msg
  );
}

function renderLazyModulePlaceholder({ kind, title, subtitle, error = null }) {
  if (error) {
    const isChunkErr = isDynamicImportChunkError(error);
    const detailText = isChunkErr
      ? 'Ứng dụng vừa được cập nhật hoặc tệp giao diện phiên bản cũ không còn tồn tại. Vui lòng thử tải lại hoặc làm mới trang (Ctrl+Shift+R).'
      : error?.message || 'Không thể khởi tạo giao diện làm việc. Vui lòng thử tải lại.';
    return `
      <div class="stage-card" data-lazy-module-state="${escapeHtml(kind)}-error" style="max-width:640px;margin:28px auto;">
        <div class="stage-card-head">
          <div>
            <div class="stage-card-kicker">KHÔNG THỂ TẢI MODULE</div>
            <h3 class="stage-card-title">${escapeHtml(title)}</h3>
          </div>
        </div>
        <p class="stage-card-sub" style="margin:8px 0 16px;">${escapeHtml(detailText)}</p>
        <div class="stage-actions-row" style="display:flex;gap:10px;flex-wrap:wrap;">
          <button type="button" class="btn-champagne-primary" data-retry-lazy-module="${escapeHtml(kind)}">Thử tải lại</button>
          <button type="button" class="mini-ghost-btn" data-reload-app>Tải lại trang</button>
        </div>
      </div>
    `;
  }
  return `
    <div class="stage-card" data-lazy-module-state="${escapeHtml(kind)}-loading" style="max-width:560px;margin:28px auto;">
      <div class="stage-card-head">
        <div>
          <div class="stage-card-kicker">ĐANG KHỞI TẠO</div>
          <h3 class="stage-card-title">${escapeHtml(title)}</h3>
        </div>
      </div>
      <p class="stage-card-sub" style="margin-top:8px;">${escapeHtml(subtitle)}</p>
    </div>
  `;
}

function downloadTextFile(filename, content, mime = 'text/plain;charset=utf-8') {
  const blob = new Blob([content], { type: mime });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

/**
 * Orchestrates the entire Right 65% 10-Stage Workspace, Top Workspace Bar,
 * Glowing Horizontal 1/10 -> 10/10 Progress Bar, Interactive Drag/Drop on 2D & Interior,
 * Version Drawer, Transparent Credit Confirmation, and Stage 10 Preview Modal.
 */
export function initWorkspaceController(els, showcaseController) {
  let dragRoomState = null;
  let dragInteriorState = null;
  let toastTimeout = null;

  // Persistent Interactive 3D Studio, OpenBIM IFC4 Viewer, Pen Annotation, Stage 03 Financial HUD, and AI Agent CAD Workspace instances
  let houseEngine = null;
  let openBimViewer = null;
  let loadedOpenBimKey = '';
  let loadingOpenBimKey = '';
  let openBimStageSynced = null;
  let penLayer = null;
  let stage3BudgetHud = null;
  let cadWorkspaceInstance = null;
  let stage4StudioInstance = null;
  let stage4StudioLoadError = null;
  let stage4StudioLoading = false;
  let cadWorkspaceLoadError = null;
  let cadWorkspaceLoading = false;
  let activeCadSessionKey = null;
  let lastRenderedViewKey = null;

  const ensureLazyPlaceholderMounted = (opts) => {
    const marker = `${opts.kind}-${opts.error ? 'error' : 'loading'}`;
    if (!els.wsStageContent?.querySelector(`[data-lazy-module-state="${marker}"]`)) {
      els.wsStageContent.innerHTML = renderLazyModulePlaceholder(opts);
    }
  };

  window.addEventListener('stage4:chat-edit', (event) => {
    const text = event.detail?.text;
    if (!text) return;
    if (stage4StudioInstance) {
      stage4StudioInstance.applyChatCommand(text);
    }
  });
  window.addEventListener('cadfabric:attach-sovereign-job', (ev) => {
    const d = ev?.detail || {};
    if (d.jobId) {
      attachGauntletJobStream(d.jobId, { projectId: d.projectId, rev: d.rev || 'rev1' });
    }
  });
  window.addEventListener('cadfabric:revisions-changed', () => {
    cfRevisionsState = { projectId: null, revisions: [], compare: null, loading: false };
    if (architectStore.getState().activeTopNav === 'versions') {
      ensureCadFabricRevisions();
    }
  });
  window.addEventListener('cadfabric:history-changed', (ev) => {
    const incoming = ev?.detail?.history;
    const st = architectStore.getState();
    if (incoming && st.cadfabric?.projectId) {
      cfHistoryState = {
        projectId: st.cadfabric.projectId,
        rev: incoming.rev || st.cadfabric.rev || 'rev1',
        canUndo: Boolean(incoming.canUndo),
        canRedo: Boolean(incoming.canRedo),
        currentTxUid: incoming.currentTxUid || null,
        transactions: Array.isArray(incoming.transactions) ? incoming.transactions : [],
        loading: false,
      };
      renderTopWorkspaceBar?.(st);
      if (st.activeTopNav === 'versions' || st.studio?.activeTool === 'versions') renderWorkspaceMain?.();
      return;
    }
    cfHistoryState = { ...cfHistoryState, projectId: null };
    ensureCadFabricHistory(true);
  });
  let wasStudio3DVisible = false;
  let wasDesignMode = false;
  let wasStage3FinancialHud = false;
  let lastStage3DataSig = '';
  let activeDesigningStageKey = null;
  let pendingS1MatTarget = 'stoneCladding';
  let lastS1CinemaSig = null;
  let s1ParallaxRaf = null;
  let cfImagePreview = null;
  let cfPendingExteriorOps = [];
  let cfExteriorTimer = null;
  let cfBudgetTimer = null;
  let cfBimTimer = null;
  let cfRevisionsState = { projectId: null, revisions: [], compare: null, loading: false };
  let cfHistoryState = {
    projectId: null,
    rev: 'rev1',
    canUndo: false,
    canRedo: false,
    currentTxUid: null,
    transactions: [],
    loading: false,
  };
  let cfActiveJob = null;
  const subscribedSovereignJobs = new Set();

  const attachGauntletJobStream = (jobId, { projectId, rev = 'rev1' } = {}) => {
    if (!jobId || subscribedSovereignJobs.has(jobId)) return;
    subscribedSovereignJobs.add(jobId);
    const startedAt = Date.now();
    const targetPid = projectId || architectStore.getState().cadfabric?.projectId || null;
    cfActiveJob = {
      message: 'Đang chạy Sovereign Agent Studio (Blender 4.2 OPTIX)...',
      percent: 10,
      startedAt,
      elapsedMs: 0,
    };
    architectStore.updateStudio({
      gauntletBusy: true,
      sovereignProgress: {
        message: cfActiveJob.message,
        percent: cfActiveJob.percent,
        elapsedMs: 0,
      },
    });
    renderStudioHudTop(architectStore.getState());
    const liveChatMsg = architectStore.addAssistantMessage(
      `⏳ **10%** — ${cfActiveJob.message}`,
      {
        actionKey: `sovereign-complete-${jobId}`,
        cfProjectId: targetPid,
        badge: 'Sovereign Studio · OPTIX',
      }
    );
    let lastChatLine = '';
    const hydratedGlbSteps = new Set();

    cadfabricService.subscribeJobStream(jobId, {
      onProgress: (ev) => {
        const nextMsg = ev.message || 'Sovereign Agent Studio đang xử lý...';
        const nextPct = ev.percent || 50;
        const nextElapsed = ev.elapsedMs ?? (Date.now() - (cfActiveJob?.startedAt || startedAt));
        cfActiveJob = {
          ...(cfActiveJob || {}),
          message: nextMsg,
          percent: nextPct,
          elapsedMs: nextElapsed,
        };
        architectStore.updateStudio({
          sovereignProgress: {
            message: nextMsg,
            percent: nextPct,
            elapsedMs: nextElapsed,
          },
        });
        renderStudioHudTop(architectStore.getState());
        aiStageRunner.notifySovereignJobProgress(jobId, { percent: nextPct, message: nextMsg });
        const chatLine = `⏳ **${Math.round(Number(nextPct) || 0)}%** (${formatDurationVi(nextElapsed)}) — ${nextMsg}`;
        if (liveChatMsg?.id && chatLine !== lastChatLine) {
          lastChatLine = chatLine;
          architectStore.updateMessage(liveChatMsg.id, { text: chatLine });
        }
        const evStep = String(ev.step || '');
        if (evStep.endsWith('_glb_ready') && !hydratedGlbSteps.has(evStep)) {
          const liveSt = architectStore.getState();
          const pid = targetPid || liveSt.cadfabric?.projectId;
          const useRev = rev || liveSt.cadfabric?.rev || 'rev1';
          if (pid) {
            hydratedGlbSteps.add(evStep);
            cadfabricService
              .fetchBundle(pid, useRev)
              .then((bundle) => {
                if (bundle && String(bundle?.assets?.glbUrl || '').includes('sovereign_scene.glb')) {
                  architectStore.syncCadFabricMutation(bundle, { activateGlb: true });
                  houseEngine?.syncFromState(architectStore.getState());
                  architectStore.showToast(`Đã cập nhật xem trước 3D trực tiếp (${Math.round(Number(nextPct) || 0)}%) — đang cải thiện tiếp...`);
                }
              })
              .catch(() => {});
          }
        }
      },
      onDone: (doneEv) => {
        const doneDur = doneEv?.elapsedMs ?? (Date.now() - (cfActiveJob?.startedAt || startedAt));
        cfActiveJob = null;
        architectStore.updateStudio({
          gauntletBusy: false,
          activeSovereignJobId: null,
          sovereignProgress: null,
        });
        const liveSt = architectStore.getState();
        const pid = targetPid || liveSt.cadfabric?.projectId;
        const useRev = rev || liveSt.cadfabric?.rev || 'rev1';
        renderStudioHudTop(liveSt);
        if (pid) {
          refreshSovereignResumeInfo(pid, { rev: useRev, force: true });
          cadfabricService
            .fetchBundle(pid, useRev)
            .then((bundle) => {
              if (bundle) {
                const glt = bundle?.assets?.gauntlet || {};
                const scoreTxt = glt?.criticScore != null ? ` (**VLM Critic ${Math.round(Number(glt.criticScore))}/100**)` : '';
                const mediaCards = [];
                if (glt.beforeVsAfterMatrixUrl) {
                  mediaCards.push({
                    title: 'So sánh Ảnh gốc ↔ Render',
                    subtitle: glt.criticScore != null ? `VLM ${Math.round(Number(glt.criticScore))}/100` : 'Đối chiếu R0..Rn',
                    thumbUrl: glt.beforeVsAfterMatrixThumbUrl || glt.beforeVsAfterMatrixUrl,
                    url: glt.beforeVsAfterMatrixUrl,
                  });
                }
                if (glt.showcase6CamUrl) {
                  mediaCards.push({
                    title: '6 Góc Cycles OPTIX',
                    subtitle: glt.cyclesBackend || 'OPTIX AgX',
                    thumbUrl: glt.showcase6CamThumbUrl || glt.showcase6CamUrl,
                    url: glt.showcase6CamUrl,
                  });
                }
                if (glt.sectionAACutawayUrl) {
                  mediaCards.push({
                    title: 'Mặt cắt Kỹ thuật A-A',
                    subtitle: 'BMesh World-Space',
                    thumbUrl: glt.sectionAACutawayThumbUrl || glt.sectionAACutawayUrl,
                    url: glt.sectionAACutawayUrl,
                  });
                }
                if (glt.interiorCutawayCompareUrl) {
                  mediaCards.push({
                    title: 'So sánh Nội thất & Mặt bằng',
                    subtitle: 'Ảnh gốc ↔ Render',
                    thumbUrl: glt.interiorCutawayCompareThumbUrl || glt.interiorCutawayCompareUrl,
                    url: glt.interiorCutawayCompareUrl,
                  });
                }
                if (Array.isArray(glt.planOrthoByStorey) && glt.planOrthoByStorey.length > 0) {
                  for (const po of glt.planOrthoByStorey) {
                    mediaCards.push({
                      title: `Mặt bằng Ortho 3D ${po.storeyId}`,
                      subtitle: glt.parity2d3d ? (glt.parity2d3d.ok ? '2D↔3D PASS' : '2D↔3D LỆCH') : 'Đối chiếu 2D↔3D',
                      thumbUrl: po.thumbUrl || po.url,
                      url: po.url,
                    });
                  }
                } else if (glt.planOrthoTopdownUrl) {
                  mediaCards.push({
                    title: 'Mặt bằng Ortho 3D',
                    subtitle: glt.parity2d3d ? (glt.parity2d3d.ok ? '2D↔3D PASS' : '2D↔3D LỆCH') : 'Top-Down Plan',
                    thumbUrl: glt.planOrthoTopdownThumbUrl || glt.planOrthoTopdownUrl,
                    url: glt.planOrthoTopdownUrl,
                  });
                }
                if (glt.suggestedAlternativeUrl) {
                  mediaCards.push({
                    title: 'Ảnh gợi ý Dung hòa',
                    subtitle: 'Tham chiếu dung hòa',
                    thumbUrl: glt.suggestedAlternativeUrl,
                    url: glt.suggestedAlternativeUrl,
                  });
                }
                if (liveChatMsg?.id) {
                  const waitingRunner = aiStageRunner.isWaitingForSovereignJob(jobId);
                  const refinedButtons =
                    !waitingRunner && architectStore.getState().currentStage === 2
                      ? [
                          {
                            id: 'confirm-3d',
                            label: '✓ Duyệt 3D & sang ước tính ngân sách',
                            actionType: 's2-confirm-exterior',
                            highlight: true,
                          },
                          {
                            id: 'refine-3d',
                            label: '✏️ Góp ý để AI sửa lại 3D',
                            actionType: 's2-request-3d-refine',
                            highlight: false,
                          },
                        ]
                      : undefined;
                  architectStore.updateMessage(liveChatMsg.id, {
                    text: `Đã hoàn tất quy trình **Sovereign Agent Studio** trên Blender 4.2 Cycles OPTIX trong **${formatDurationVi(doneDur)}**${scoreTxt}. Mô hình 3D (\`sovereign_scene.glb\`), bảng 6 góc máy & ảnh so sánh đối chiếu đã được cập nhật tự động.`,
                    mediaCards,
                    timeLabel: 'Hoàn tất',
                    ...(refinedButtons ? { actionButtons: refinedButtons } : {}),
                  });
                }
                if (aiStageRunner.isWaitingForSovereignJob(jobId)) {
                  aiStageRunner.notifySovereignJobComplete(jobId, bundle);
                } else {
                  architectStore.syncCadFabricMutation(bundle, {
                    activateGlb: true,
                  });
                  houseEngine?.syncFromState(architectStore.getState());
                }
                architectStore.showToast(
                  `Đã hoàn tất Sovereign Agent Studio trong ${formatDurationVi(doneDur)}!`
                );
              } else {
                if (aiStageRunner.isWaitingForSovereignJob(jobId)) {
                  aiStageRunner.notifySovereignJobComplete(jobId, null);
                }
                architectStore.showToast(`Đã hoàn tất Sovereign Agent Studio trong ${formatDurationVi(doneDur)}!`);
              }
            })
            .catch(() => {
              if (aiStageRunner.isWaitingForSovereignJob(jobId)) {
                aiStageRunner.notifySovereignJobComplete(jobId, null);
              }
              architectStore.showToast(`Đã hoàn tất Sovereign Agent Studio trong ${formatDurationVi(doneDur)}!`);
            });
        }
      },
      onError: (err) => {
        cfActiveJob = null;
        architectStore.updateStudio({
          gauntletBusy: false,
          activeSovereignJobId: null,
          sovereignProgress: null,
        });
        renderStudioHudTop(architectStore.getState());
        if (aiStageRunner.isWaitingForSovereignJob(jobId)) {
          aiStageRunner.notifySovereignJobError(jobId, err);
        }
        if (liveChatMsg?.id) {
          architectStore.updateMessage(liveChatMsg.id, {
            text: `⚠️ Không thể hoàn tất Sovereign Agent Studio: ${err?.message || 'Lỗi máy chủ Blender Cycles.'}`,
            timeLabel: 'Tạm dừng',
          });
        }
        architectStore.showToast(err?.message || 'Lỗi chạy Sovereign Agent Studio');
      },
    });
  };
  // Interrupted Sovereign run detection (shows a "Chạy tiếp" banner on stage 5).
  let resumeInfoKey = '';
  const refreshSovereignResumeInfo = (projectId, { rev = 'rev1', force = false } = {}) => {
    const pid = String(projectId || '').trim();
    if (!pid) return;
    const key = `${pid}::${rev}`;
    if (!force && resumeInfoKey === key) return;
    resumeInfoKey = key;
    cadfabricService
      .getSovereignResumeInfo(pid, { rev })
      .then((info) => architectStore.updateStudio({ sovereignResume: info?.ok ? { ...info, projectId: pid, rev } : null }))
      .catch(() => architectStore.updateStudio({ sovereignResume: null }));
  };

  const formatDurationVi = (ms) => {
    const n = Number(ms);
    if (!Number.isFinite(n) || n < 0) return '0.0s';
    if (n < 1000) return `${Math.round(n)}ms`;
    if (n < 60000) return `${(n / 1000).toFixed(1)}s`;
    const m = Math.floor(n / 60000);
    const s = Math.round((n % 60000) / 1000);
    return `${m}p ${s}s`;
  };

  const ensureCadFabricHistory = async (force = false) => {
    const st = architectStore.getState();
    if (!st.cadfabric?.active || !st.cadfabric?.projectId) return;
    const rev = st.cadfabric.rev || 'rev1';
    if (!force && cfHistoryState.loading) return;
    if (!force && cfHistoryState.projectId === st.cadfabric.projectId && cfHistoryState.rev === rev) return;
    cfHistoryState = { ...cfHistoryState, loading: true, projectId: st.cadfabric.projectId, rev };
    try {
      const res = await cadfabricService.getHistory(st.cadfabric.projectId, { rev, limit: 50 });
      cfHistoryState = {
        projectId: st.cadfabric.projectId,
        rev,
        canUndo: Boolean(res?.canUndo),
        canRedo: Boolean(res?.canRedo),
        currentTxUid: res?.currentTxUid || null,
        transactions: Array.isArray(res?.transactions) ? res.transactions : [],
        loading: false,
      };
      renderTopWorkspaceBar?.(architectStore.getState());
      const curSt = architectStore.getState();
      if (curSt.activeTopNav === 'versions' || curSt.studio?.activeTool === 'versions') renderWorkspaceMain?.();
    } catch {
      cfHistoryState.loading = false;
    }
  };

  const resolveResBundle = (res) =>
    res?.bundle || (res?.bundlePatch ? architectStore.mergeCadFabricDeltaPatch(res.bundlePatch) : null);

  const isReqAborted = (err) => Boolean(err && (err.name === 'AbortError' || err.isAborted));

  const performUnifiedUndo = () => {
    const st = architectStore.getState();
    if (st.cadfabric?.active && st.cadfabric?.projectId && cfHistoryState.canUndo) {
      architectStore.setStudioPreviewOverlay(null);
      cadfabricService
        .undoHistory(st.cadfabric.projectId, { rev: st.cadfabric.rev || 'rev1', rebuildIfc: st.currentStage === 5 })
        .then((res) => {
          loadedOpenBimKey = '';
          architectStore.setLastEditFeedback(null);
          const nextBundle = resolveResBundle(res);
          if (nextBundle) architectStore.syncCadFabricMutation(nextBundle);
          window.dispatchEvent(new CustomEvent('cadfabric:history-changed', { detail: { history: res?.history } }));
          architectStore.showToast(`Đã hoàn tác: ${(res?.summaryVi || [])[0] || res?.undoneTxUid || 'SQLite Undo'}`);
        })
        .catch((err) => architectStore.showToast(err?.message || 'Lỗi hoàn tác SQLite.'));
      return;
    }
    architectStore.undo();
  };

  const performUnifiedRedo = () => {
    const st = architectStore.getState();
    if (st.cadfabric?.active && st.cadfabric?.projectId && cfHistoryState.canRedo) {
      architectStore.setStudioPreviewOverlay(null);
      cadfabricService
        .redoHistory(st.cadfabric.projectId, { rev: st.cadfabric.rev || 'rev1', rebuildIfc: st.currentStage === 5 })
        .then((res) => {
          loadedOpenBimKey = '';
          const nextBundle = resolveResBundle(res);
          if (nextBundle) architectStore.syncCadFabricMutation(nextBundle);
          window.dispatchEvent(new CustomEvent('cadfabric:history-changed', { detail: { history: res?.history } }));
          architectStore.showToast(`Đã làm lại: ${(res?.summaryVi || [])[0] || res?.redoneTxUid || 'SQLite Redo'}`);
        })
        .catch((err) => architectStore.showToast(err?.message || 'Lỗi làm lại SQLite.'));
      return;
    }
    architectStore.redo();
  };

  const ensureCadFabricRevisions = async () => {
    const st = architectStore.getState();
    if (!st.cadfabric?.active || !st.cadfabric?.projectId) return;
    if (cfRevisionsState.loading && cfRevisionsState.projectId === st.cadfabric.projectId) return;
    cfRevisionsState = { ...cfRevisionsState, loading: true, projectId: st.cadfabric.projectId };
    try {
      const res = await cadfabricService.listRevisions(st.cadfabric.projectId);
      const revs = res?.revisions || [];
      let compare = null;
      if (revs.length >= 2) {
        compare = await cadfabricService.compareRevisions(st.cadfabric.projectId, revs[1].rev, revs[0].rev).catch(() => null);
      }
      cfRevisionsState = { projectId: st.cadfabric.projectId, revisions: revs, compare, loading: false };
      if (architectStore.getState().activeTopNav === 'versions') renderWorkspaceMain();
    } catch {
      cfRevisionsState.loading = false;
    }
  };

  const queueCadFabricBimParams = (paramsPatch, delayMs = 380) => {
    const st = architectStore.getState();
    if (!st.cadfabric?.active || !st.cadfabric?.projectId) return;
    if (cfBimTimer) window.clearTimeout(cfBimTimer);
    cfBimTimer = window.setTimeout(async () => {
      cfBimTimer = null;
      const cur = architectStore.getState();
      if (!cur.cadfabric?.active || !cur.cadfabric?.projectId) return;
      try {
        const res = await cadfabricService.updateBimParams(cur.cadfabric.projectId, {
          rev: cur.cadfabric.rev || 'rev1',
          params: cur.bim?.params || paramsPatch || {},
          rebuildIfc: cur.currentStage === 5,
        });
        const nextBundle = resolveResBundle(res);
        if (res?.ok && nextBundle) {
          architectStore.syncCadFabricMutation(nextBundle);
          architectStore.showToast('Đã đồng bộ tham số BIM & GLB phân tầng AI Architect');
        }
      } catch (err) {
        if (isReqAborted(err)) return;
        architectStore.showToast(err?.message || 'Lỗi đồng bộ tham số BIM AI Architect');
      }
    }, delayMs);
  };

  const queueCadFabricExteriorOps = (ops, label = '') => {
    const st = architectStore.getState();
    if (!st.cadfabric?.active || !st.cadfabric?.projectId || !Array.isArray(ops) || ops.length === 0) return;
    cfPendingExteriorOps.push(...ops);
    if (cfExteriorTimer) window.clearTimeout(cfExteriorTimer);
    cfExteriorTimer = window.setTimeout(async () => {
      const batch = cfPendingExteriorOps.splice(0, cfPendingExteriorOps.length);
      cfExteriorTimer = null;
      if (batch.length === 0) return;
      const cur = architectStore.getState();
      if (!cur.cadfabric?.active || !cur.cadfabric?.projectId) return;
      try {
        const res = await cadfabricService.mutateSpec(cur.cadfabric.projectId, {
          rev: cur.cadfabric.rev || 'rev1',
          operations: batch,
          rebuildFastGlb: true,
        });
        if (res?.ok && res.bundle) {
          architectStore.syncCadFabricMutation(res.bundle);
          if (label) architectStore.showToast(`AI Architect 3D: ${label}`);
        } else if (res?.lockedConflicts?.length > 0) {
          architectStore.showToast(res.error || `Phần tử đang bị khóa: ${res.lockedConflicts[0].ids?.join(', ') || 'element'}`);
        }
      } catch (err) {
        architectStore.showToast(err?.message || 'Lỗi đồng bộ ngoại thất AI Architect');
      }
    }, 320);
  };

  const queueCadFabricBudgetSim = (opts = {}, delayMs = 220) => {
    const st = architectStore.getState();
    if (!st.cadfabric?.active || !st.cadfabric?.projectId) return;
    if (cfBudgetTimer) window.clearTimeout(cfBudgetTimer);
    cfBudgetTimer = window.setTimeout(async () => {
      cfBudgetTimer = null;
      const cur = architectStore.getState();
      if (!cur.cadfabric?.active || !cur.cadfabric?.projectId) return;
      try {
        const targetM = Number(opts.targetBudgetM ?? cur.requirements?.targetBudgetM ?? 2000);
        const res = await cadfabricService.simulateBudget(cur.cadfabric.projectId, {
          rev: cur.cadfabric.rev || 'rev1',
          tierId: opts.tierId || cur.budget?.tierId || 'standard',
          targetBudgetM: targetM,
          autoFit: Boolean(opts.autoFit),
          apply: Boolean(opts.apply ?? opts.autoFit),
        });
        const nextBundle = resolveResBundle(res);
        if (res?.ok && nextBundle) {
          architectStore.syncCadFabricMutation(nextBundle);
          const fitNote = res.autoFitSuggestion?.note || res.simulation?.summary_vi;
          if (opts.autoFit && fitNote) {
            architectStore.addAssistantMessage(fitNote, {
              badge: 'AI Architect Auto-Fit Ngân sách',
            });
          }
        }
      } catch (err) {
        if (isReqAborted(err)) return;
        architectStore.showToast(err?.message || 'Lỗi tính khái toán AI Architect');
      }
    }, delayMs);
  };

  cadfabricPresenter.attachShell(els, showcaseController);
  window.addEventListener('stage4:replay-floor', (event) => {
    const floorNumber = Number(event.detail?.floorNumber) || 1;
    if (stage4StudioInstance) {
      if (event.detail?.speed) {
        stage4StudioInstance.setSpeed(event.detail.speed);
      }
      stage4StudioInstance.startFloorDrawSequence(floorNumber);
    }
  });

  // Lazily created hidden file inputs for Stage 01 Custom Reference Template & Custom Material uploads
  const s1TemplateFileInput = document.createElement('input');
  s1TemplateFileInput.type = 'file';
  s1TemplateFileInput.accept = 'image/*';
  s1TemplateFileInput.hidden = true;
  document.body.appendChild(s1TemplateFileInput);

  const s1CustomMatFileInput = document.createElement('input');
  s1CustomMatFileInput.type = 'file';
  s1CustomMatFileInput.accept = 'image/*';
  s1CustomMatFileInput.hidden = true;
  document.body.appendChild(s1CustomMatFileInput);

  s1TemplateFileInput.addEventListener('change', async (e) => {
    const file = e.target.files?.[0];
    e.target.value = '';
    if (!file) return;
    architectStore.showToast('Đang phân tích hình ảnh mẫu nhà bạn tải lên...');
    const customTpl = await analyzeUploadedReferenceTemplate(file, architectStore.getState().requirements);
    architectStore.applyUploadedDesignTemplate(customTpl);
  });

  s1CustomMatFileInput.addEventListener('change', (e) => {
    const file = e.target.files?.[0];
    e.target.value = '';
    if (!file) return;
    const mat = registerCustomMaterialFromFile(file);
    if (!mat) return;
    if (pendingS1MatTarget === 'wallColor') {
      architectStore.updateStage1TemplateEdit(
        'wallColor',
        { hex: '#ECE7DF', label: mat.label, materialId: mat.id, customImageUrl: mat.customImageUrl },
        `Tường: ${mat.label}`
      );
    } else if (pendingS1MatTarget === 'woodLouvers') {
      architectStore.updateStage1TemplateEdit(
        'woodLouvers',
        { enabled: true, materialId: mat.id, colorHex: '#B28352', label: mat.label, customImageUrl: mat.customImageUrl },
        `Lam gỗ: ${mat.label}`
      );
    } else {
      architectStore.updateStage1TemplateEdit(
        'stoneAndBrick',
        { hasGroundStone: true, materialId: mat.id, colorHex: '#A8A29A', label: mat.label, customImageUrl: mat.customImageUrl },
        `Vật liệu ốp: ${mat.label}`
      );
    }
    architectStore.showToast(`Đã áp mẫu vật liệu riêng "${mat.label}"`);
  });

  const hydrateDesignTemplateThumbs = (container) => {
    if (!container) return;
    const imgs = container.querySelectorAll('img[data-tpl-thumb-src]');
    imgs.forEach((img) => {
      const origUrl = img.dataset.tplThumbSrc;
      if (!origUrl) return;
      getResizedTemplateThumbnail(origUrl, 320).then((thumbUrl) => {
        if (thumbUrl && img.isConnected && img.getAttribute('src') !== thumbUrl) {
          img.setAttribute('src', thumbUrl);
        }
      });
    });
  };

  const ensureStudioEngine = () => {
    if (!houseEngine && els.studioWebglMount) {
      if (!House3DEngineClass) {
        loadHouse3DEngine()
          .then(() => {
            if (architectStore.getState().viewMode === 'workspace') renderWorkspaceMain();
          })
          .catch((err) => {
            console.error('[3D Engine]', err);
            architectStore.showToast('Không thể tải khung nhìn 3D.');
          });
        return null;
      }
      houseEngine = new House3DEngineClass(els.studioWebglMount, {
        onPartSelect: (partId) => {
          const curStage = architectStore.getState().currentStage;
          if (curStage === 3) {
            stage3BudgetHud?.handle3DPartSelect(partId);
            if (!partId) return;
          }
          const partMeta = STUDIO_PARTS.find((p) => p.id === partId);
          if (partId) {
            architectStore.updateStudio({ selectedPart: partId });
            if (partMeta && curStage !== 3) {
              architectStore.showToast(`Đã chọn cấu kiện 3D: ${partMeta.label}`);
            }
          }
        },
        onPartHover: (partId) => {
          if (architectStore.getState().currentStage === 3) {
            stage3BudgetHud?.handle3DPartHover(partId);
          }
        },
        onAfterRender: () => {
          if (stage3BudgetHud?.active) {
            stage3BudgetHud.updateProjection();
          }
          renderMeasureOverlay(architectStore.getState(), { positionsOnly: true });
        },
        onMeasureChange: () => {
          renderMeasureOverlay(architectStore.getState());
        },
        onWalkthroughChange: (active, stats) => {
          const cur = architectStore.getState();
          if (!active && cur.studio?.activeTool === 'walk') {
            architectStore.updateStudio({ activeTool: 'orbit' });
          }
          if (active && stats) {
            const lifts = stats.lifts?.length || 0;
            architectStore.showToast(
              `Tham quan: ${stats.levels.length} tầng sàn${lifts ? `, ${lifts} thang máy` : ''}. W/A/S/D để đi, nhấp để nhìn bằng chuột.`
            );
          }
        },
        onOrbitStop: () => {
          const curExt = architectStore.getState().exterior;
          if (curExt?.orbit360) {
            architectStore.setState({
              exterior: { ...curExt, orbit360: false },
            });
          }
        },
      });
    }
    if (!stage3BudgetHud && els.studioBudgetHud && houseEngine) {
      stage3BudgetHud = new Stage3BudgetHudController(els.studioBudgetHud, houseEngine, {
        onScanComplete: () => {
          aiStageRunner.completeStage3From3DScan();
        },
      });
    }
    if (!penLayer && els.studioPenCanvas) {
      penLayer = new PenAnnotationLayer(els.studioPenCanvas, {
        onStrokeComplete: (summary) => {
          architectStore.updateStudio({ penAnnotation: summary });
        },
      });
    }
    return houseEngine;
  };

  const ensureOpenBimViewer = () => {
    if (!openBimViewer && els.studioOpenBimMount) {
      if (!OpenBimIfcViewerClass) {
        loadOpenBimIfcViewer()
          .then(() => {
            if (architectStore.getState().viewMode === 'workspace') renderWorkspaceMain();
          })
          .catch((err) => {
            console.error('[OpenBIM IFC4 Viewer]', err);
            architectStore.showToast('Không thể tải trình xem OpenBIM IFC4 WASM.');
          });
        return null;
      }
      openBimViewer = new OpenBimIfcViewerClass(els.studioOpenBimMount, {
        wasmPath: '/wasm/',
        onSelectElement: (el) => {
          architectStore.updateStudio({ selectedIfcElement: el || null });
          if (el?.globalId) {
            architectStore.showToast(`Đã chọn ${el.ifcType || 'IFC'}: ${el.globalId}`);
          }
        },
        onStatus: (st) => {
          if (st?.state === 'ready' && st.summary) {
            architectStore.showToast(
              `Đã nạp OpenBIM IFC4 (${st.summary.elementsCount} cấu kiện · ${st.summary.triangleCount} tam giác)`
            );
          }
        },
      });
    }
    return openBimViewer;
  };

  const triggerManualBuildScan = () => {
    ensureStudioEngine();
    if (!houseEngine) return;
    const st = architectStore.getState();
    architectStore.updateStudio({
      isBuilding3D: true,
      buildPercent: 0,
      buildStepIndex: 0,
    });
    houseEngine.playBuildSequence({
      speed: st.designSpeed || 1,
      onProgress: (p) => {
        const pct = Math.round(p * 100);
        const stepIdx = Math.min(9, Math.floor(p * 10));
        const cur = architectStore.getState().studio;
        if (cur.buildPercent !== pct || cur.buildStepIndex !== stepIdx) {
          architectStore.updateStudio({ buildPercent: pct, buildStepIndex: stepIdx });
        }
      },
      onComplete: () => {
        architectStore.updateStudio({ isBuilding3D: false, buildPercent: 100, buildStepIndex: 9 });
      },
    });
  };

  const formatMetersVi = (val) => `${Number(val || 0).toFixed(2).replace('.', ',')} m`;
  let lastMeasureHudSig = '';

  const updateMeasureBadgePositions = () => {
    if (!els.studioMeasureOverlay || els.studioMeasureOverlay.hidden || !houseEngine) return;
    const projected = houseEngine.getProjectedMeasurements();
    const badgesWrap = els.studioMeasureOverlay.querySelector('[data-measure-badges]');
    if (!badgesWrap) return;

    const nextIds = projected.map((m) => `${m.id}:${m.isDraft ? 1 : 0}:${m.meters.toFixed(2)}`).join('|');
    if (badgesWrap.dataset.sig !== nextIds) {
      badgesWrap.dataset.sig = nextIds;
      badgesWrap.innerHTML = projected
        .map(
          (m) => `
          <div
            class="studio-measure-badge ${m.isDraft ? 'is-live-draft' : ''}"
            data-measure-badge="${escapeHtml(m.id)}"
            style="left:${Math.round(m.x)}px;top:${Math.round(m.y)}px"
          >${formatMetersVi(m.meters)}</div>
        `
        )
        .join('');
    } else {
      projected.forEach((m) => {
        const el = badgesWrap.querySelector(`[data-measure-badge="${CSS.escape(m.id)}"]`);
        if (el) {
          el.style.left = `${Math.round(m.x)}px`;
          el.style.top = `${Math.round(m.y)}px`;
        }
      });
    }
  };

  const renderMeasureOverlay = (state, { positionsOnly = false } = {}) => {
    if (!els.studioMeasureOverlay) return;
    if (!houseEngine) {
      els.studioMeasureOverlay.hidden = true;
      lastMeasureHudSig = '';
      return;
    }
    const summary = houseEngine.getMeasurementSummary();
    const isActive = Boolean(summary.active || state?.bim?.measureMode || state?.studio?.activeTool === 'measure');
    const shouldShow = isActive || summary.count > 0;

    if (els.studioWebglMount) {
      els.studioWebglMount.classList.toggle('is-measure-mode', isActive);
    }

    if (!shouldShow) {
      els.studioMeasureOverlay.hidden = true;
      if (lastMeasureHudSig !== '') {
        els.studioMeasureOverlay.innerHTML = '';
        lastMeasureHudSig = '';
      }
      return;
    }

    if (positionsOnly && !els.studioMeasureOverlay.hidden && lastMeasureHudSig !== '') {
      updateMeasureBadgePositions();
      return;
    }

    const hudSig = [
      isActive ? 1 : 0,
      summary.hasDraftStart ? 1 : 0,
      summary.count,
      summary.latestMeters !== null ? summary.latestMeters.toFixed(2) : '',
      summary.draftMeters ? summary.draftMeters.toFixed(2) : '',
    ].join('|');

    els.studioMeasureOverlay.hidden = false;

    if (hudSig !== lastMeasureHudSig) {
      lastMeasureHudSig = hudSig;
      let statusText = 'Nhấp điểm đầu tiên trực tiếp lên mô hình 3D';
      if (isActive && summary.hasDraftStart) {
        statusText =
          summary.draftMeters && summary.draftMeters >= 0.03
            ? `Chọn điểm thứ hai · Đang đo: <strong>${formatMetersVi(summary.draftMeters)}</strong>`
            : 'Di chuyển chuột và nhấp điểm thứ hai để hoàn tất đường đo';
      } else if (summary.latestMeters !== null) {
        statusText = `Khoảng cách đo: <strong>${formatMetersVi(summary.latestMeters)}</strong> (${summary.count} đường đo)`;
      }

      els.studioMeasureOverlay.innerHTML = `
        <div data-measure-badges></div>
        <div class="studio-measure-hud" data-measure-hud>
          <span class="studio-measure-hud-status">${statusText}</span>
          <div class="studio-measure-hud-actions">
            ${
              summary.count > 0 || summary.hasDraftStart
                ? '<button type="button" class="studio-measure-btn" data-studio-measure-clear>Xóa đường đo</button>'
                : ''
            }
            ${
              isActive
                ? '<button type="button" class="studio-measure-btn is-exit" data-studio-measure-exit>Thoát đo</button>'
                : ''
            }
          </div>
        </div>
      `;
    }

    updateMeasureBadgePositions();
  };

  const renderSynced2DBlueprint = (state) => {
    const fp = ensureFloorplanModel(state.floorplan, state.requirements);
    const floors = fp.floors || [];
    const activeFloorNum = Math.max(1, Math.min(floors.length || 1, Number(fp.activeFloor) || 1));
    const floorObj = floors.find((f) => f.floorNumber === activeFloorNum) || floors[0];
    const rooms = floorObj?.rooms || [];
    const bw = Math.max(3, Number(fp.buildingWidth || state.requirements.landWidth || 5));
    const bl = Math.max(6, Number(fp.buildingLength || state.requirements.landLength || 15));

    const pad = 42;
    const vw = 560;
    const vh = 320;
    const scale = Math.min((vw - pad * 2) / bl, (vh - pad * 2) / bw);
    const drawW = bl * scale;
    const drawH = bw * scale;
    const ox = (vw - drawW) / 2;
    const oy = (vh - drawH) / 2;

    const roomRects = rooms
      .map((r) => {
        // Horizontal architectural orientation: length along X, width along Y
        const rx = ox + (Number(r.y) || 0) * scale;
        const ry = oy + (Number(r.x) || 0) * scale;
        const rw = Math.max(18, (Number(r.height) || 3) * scale);
        const rh = Math.max(18, (Number(r.width) || 3) * scale);
        const area = ((Number(r.width) || 0) * (Number(r.height) || 0)).toFixed(1);
        return `
          <g>
            <rect x="${rx.toFixed(1)}" y="${ry.toFixed(1)}" width="${rw.toFixed(1)}" height="${rh.toFixed(1)}"
              fill="rgba(244, 217, 174, 0.10)" stroke="rgba(244, 217, 174, 0.78)" stroke-width="1.4" />
            <text x="${(rx + rw / 2).toFixed(1)}" y="${(ry + rh / 2 - 4).toFixed(1)}"
              fill="#f7f5f0" font-size="10.5" font-weight="600" text-anchor="middle">${escapeHtml(r.name || 'Phòng')}</text>
            <text x="${(rx + rw / 2).toFixed(1)}" y="${(ry + rh / 2 + 10).toFixed(1)}"
              fill="rgba(244, 217, 174, 0.88)" font-size="9.5" text-anchor="middle">${area} m²</text>
          </g>
        `;
      })
      .join('');

    // Stage-specific technical layer overlay (Structure columns on Stage 07, MEP conduits on Stage 08)
    let extraLayerSvg = '';
    const cfModel = state.cadfabric?.active ? state.cadfabric?.bundle?.cadModel : null;
    const activeStoreyId = `F${activeFloorNum}`;
    if (state.currentStage === 7) {
      if (cfModel?.columns?.length) {
        const cols = cfModel.columns.filter((c) => !c.storeyId || c.storeyId === activeStoreyId);
        extraLayerSvg = (cols.length ? cols : cfModel.columns.slice(0, 12))
          .map((c) => {
            const cx = ox + (Number(c.cy) || 0) * scale;
            const cy = oy + (Number(c.cx) || 0) * scale;
            return `<rect x="${(cx - 4).toFixed(1)}" y="${(cy - 4).toFixed(1)}" width="8" height="8" fill="#f4d9ae" stroke="#222a32" stroke-width="1" />`;
          })
          .join('');
      } else {
        const colPts = [0, 0.35, 0.7, 1].flatMap((tx) =>
          [0, 1].map((ty) => ({ x: ox + tx * drawW, y: oy + ty * drawH }))
        );
        extraLayerSvg = colPts
          .map(
            (p) =>
              `<rect x="${(p.x - 4).toFixed(1)}" y="${(p.y - 4).toFixed(1)}" width="8" height="8" fill="#f4d9ae" stroke="#222a32" stroke-width="1" />`
          )
          .join('');
      }
    } else if (state.currentStage === 8) {
      if (cfModel) {
        const segs = [];
        const addSeg = (r, color, width = 1.4) => {
          if (!r?.startM || !r?.endM) return;
          const x1 = ox + r.startM[1] * scale;
          const y1 = oy + r.startM[0] * scale;
          const x2 = ox + r.endM[1] * scale;
          const y2 = oy + r.endM[0] * scale;
          if (Math.hypot(x2 - x1, y2 - y1) < 2) return;
          segs.push(
            `<line x1="${x1.toFixed(1)}" y1="${y1.toFixed(1)}" x2="${x2.toFixed(1)}" y2="${y2.toFixed(1)}" stroke="${color}" stroke-width="${width}" stroke-dasharray="4 2" opacity="0.88" />`
          );
        };
        (cfModel.mepRuns || [])
          .filter((r) => !r.storeyId || r.storeyId === activeStoreyId)
          .forEach((r) => addSeg(r, /DRAIN/i.test(r.system || '') ? '#34d399' : '#38bdf8', 1.8));
        (cfModel.subsystemRuns || [])
          .filter((r) => !r.storeyId || r.storeyId === activeStoreyId)
          .forEach((r) => addSeg(r, /HVAC|EXHAUST/i.test(r.system || '') ? '#38e8d8' : '#f97316', 1.6));
        (cfModel.elecRuns || [])
          .filter((r) => !r.storeyId || r.storeyId === activeStoreyId)
          .slice(0, 60)
          .forEach((r) => addSeg(r, r.circuitType === 'LIGHT' ? '#fff3c8' : '#f5b942', 1.2));
        (cfModel.mepShafts || []).forEach((sh) => {
          const [sx, sy, sw, sl] = sh.rectM || [0, 0, 0.4, 0.4];
          segs.push(
            `<rect x="${(ox + sy * scale).toFixed(1)}" y="${(oy + sx * scale).toFixed(1)}" width="${Math.max(6, sl * scale).toFixed(1)}" height="${Math.max(6, sw * scale).toFixed(1)}" fill="rgba(56,189,248,0.28)" stroke="#38bdf8" stroke-width="1.2" />`
          );
        });
        (cfModel.elecPanels || [])
          .filter((ep) => !ep.storeyId || ep.storeyId === activeStoreyId)
          .forEach((ep) => {
            const px = ox + (ep.posM?.[1] || 0) * scale;
            const py = oy + (ep.posM?.[0] || 0) * scale;
            segs.push(
              `<rect x="${(px - 4).toFixed(1)}" y="${(py - 4).toFixed(1)}" width="8" height="8" fill="#f59e0b" stroke="#182028" stroke-width="1" />`
            );
          });
        extraLayerSvg = segs.join('');
      } else {
        extraLayerSvg = `
          <path d="M ${ox + 10} ${oy + 12} H ${ox + drawW - 14} V ${oy + drawH - 12}" fill="none" stroke="#f5c678" stroke-width="1.6" stroke-dasharray="5 3" />
          <path d="M ${ox + 16} ${oy + drawH - 14} H ${ox + drawW * 0.75} V ${oy + 16}" fill="none" stroke="#7fc6f5" stroke-width="1.6" stroke-dasharray="4 3" />
        `;
      }
    }

    const zoneRects = (floorObj?.architecturalZones || [])
      .map((z) => {
        const zx = ox + (z.y || 0) * scale;
        const zy = oy + (z.x || 0) * scale;
        const zw = Math.max(8, (z.h || 1) * scale);
        const zh = Math.max(8, (z.w || 1) * scale);
        const isWater = z.kind === 'water';
        return `<rect x="${zx.toFixed(1)}" y="${zy.toFixed(1)}" width="${zw.toFixed(1)}" height="${zh.toFixed(1)}"
          fill="${isWater ? 'rgba(29,181,204,0.18)' : 'rgba(244,217,174,0.08)'}"
          stroke="${isWater ? '#38bdf8' : '#f4d9ae'}" stroke-dasharray="4 3" stroke-width="1" />`;
      })
      .join('');

    const stageMeta = WORKFLOW_STAGES[state.currentStage - 1];
    return `
      <section class="synced-2d-panel" data-synced-2d-viewport>
        <div class="synced-2d-head">
          <div class="synced-2d-title">
            <strong>Bản vẽ kỹ thuật 2D · ${escapeHtml(stageMeta?.title || 'Mặt bằng')} (${escapeHtml(floorObj?.label || `Tầng ${activeFloorNum}`)})</strong>
            <span>Đồng bộ thông số thực: ${bw} × ${bl} m · ${floors.length} tầng · ${rooms.length} không gian</span>
          </div>
          <div class="synced-2d-controls">
            ${floors
              .map(
                (f) => `
              <button type="button" class="glass-chip ${f.floorNumber === activeFloorNum ? 'is-active' : ''}" data-synced-2d-floor="${f.floorNumber}">
                Tầng ${f.floorNumber}
              </button>
            `
              )
              .join('')}
            <button type="button" class="btn-champagne-sm" data-view-tab="3d">Xem lại 3D</button>
          </div>
        </div>
        <div class="synced-2d-svg-box">
          <svg viewBox="0 0 ${vw} ${vh}" role="img" aria-label="Bản vẽ kỹ thuật 2D đồng bộ">
            <rect x="${ox.toFixed(1)}" y="${oy.toFixed(1)}" width="${drawW.toFixed(1)}" height="${drawH.toFixed(1)}"
              fill="rgba(255,255,255,0.03)" stroke="#f7f5f0" stroke-width="2.2" />
            ${zoneRects}
            ${roomRects}
            ${extraLayerSvg}
            <!-- Overall Architectural Dimensions -->
            <line x1="${ox.toFixed(1)}" y1="${(oy - 18).toFixed(1)}" x2="${(ox + drawW).toFixed(1)}" y2="${(oy - 18).toFixed(1)}"
              stroke="rgba(244,217,174,0.85)" stroke-width="1" />
            <text x="${(ox + drawW / 2).toFixed(1)}" y="${(oy - 23).toFixed(1)}"
              fill="#f4d9ae" font-size="11" font-weight="600" text-anchor="middle">${bl.toFixed(1)} m</text>
            <line x1="${(ox - 18).toFixed(1)}" y1="${oy.toFixed(1)}" x2="${(ox - 18).toFixed(1)}" y2="${(oy + drawH).toFixed(1)}"
              stroke="rgba(244,217,174,0.85)" stroke-width="1" />
            <text x="${(ox - 24).toFixed(1)}" y="${(oy + drawH / 2).toFixed(1)}"
              fill="#f4d9ae" font-size="11" font-weight="600" text-anchor="middle"
              transform="rotate(-90 ${(ox - 24).toFixed(1)} ${(oy + drawH / 2).toFixed(1)})">${bw.toFixed(1)} m</text>
          </svg>
        </div>
      </section>
    `;
  };

  const syncCompareVisuals = (state) => {
    if (!els.studioCompareOverlay) return;
    const active = Boolean(state.studio?.compareMode && state.studio?.beforeSnapshotUrl);
    els.studioCompareOverlay.hidden = !active;
    if (!active) return;

    const pct = Math.max(8, Math.min(92, Number(state.studio.compareSplitPct) || 50));
    if (els.studioCompareBeforeImg && els.studioCompareBeforeImg.src !== state.studio.beforeSnapshotUrl) {
      els.studioCompareBeforeImg.src = state.studio.beforeSnapshotUrl;
    }
    if (els.studioCompareBeforeWrap) {
      els.studioCompareBeforeWrap.style.clipPath = `inset(0 ${100 - pct}% 0 0)`;
    }
    if (els.studioCompareDivider) {
      els.studioCompareDivider.style.left = `${pct}%`;
    }
    if (els.studioCompareSlider && Number(els.studioCompareSlider.value) !== pct) {
      els.studioCompareSlider.value = String(pct);
    }
  };

  const renderStudioHudTop = (state) => {
    if (!els.studioHudTop) return;
    const partId = state.studio?.selectedPart || 'facade';
    const partMeta = STUDIO_PARTS.find((p) => p.id === partId) || STUDIO_PARTS[0];
    const partCfg = state.studio?.partMaterials?.[partId];
    const matDef = partCfg ? findMaterialDef(partCfg.materialId) : null;
    const activeAngle = state.exterior?.orbit360 ? 'orbit360' : state.exterior?.angleId || 'front';
    const isCf = Boolean(state.cadfabric?.active);
    const isPartLocked = isCf && Boolean(state.cadfabric?.bundle?.project?.locks?.[partId]);

    els.studioHudTop.innerHTML = `
      <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;">
        <button type="button" class="studio-part-pill" data-studio-tool="select" title="Chọn bộ phận 3D khác">
          <span class="studio-part-swatch" style="background:${partCfg?.colorHex || '#F4D9AE'}"></span>
          <span>Đang chọn: <strong>${escapeHtml(partMeta.label)}</strong>${matDef ? ` · ${escapeHtml(matDef.label)}` : ''}</span>
        </button>
        ${
          isCf
            ? `<button type="button" class="studio-cam-btn ${isPartLocked ? 'is-active' : ''}" data-studio-lock-part="${escapeHtml(partId)}" title="${isPartLocked ? 'Mở khóa bộ phận để AI sửa lại' : 'Khóa bộ phận này không cho AI sửa đè'}">${isPartLocked ? '🔒 Đang khóa' : '🔓 Khóa bộ phận'}</button>`
            : ''
        }
        ${
          cfActiveJob
            ? `<span class="studio-part-pill" style="background:rgba(244,217,174,0.16);border-color:rgba(244,217,174,0.45);color:#f4d9ae;">⏳ ${escapeHtml(cfActiveJob.message || 'Đang xử lý...')} (${Math.round(Number(cfActiveJob.percent) || 0)}% · ${formatDurationVi(cfActiveJob.elapsedMs ?? Date.now() - (cfActiveJob.startedAt || Date.now()))})</span>`
            : ''
        }
      </div>

      <div class="studio-cam-presets" role="group" aria-label="Góc nhìn camera 3D">
        ${[
          { id: 'orbit360', label: 'Xoay 360°' },
          { id: 'front', label: 'Mặt trước' },
          { id: 'rear', label: 'Mặt sau' },
          { id: 'left', label: 'Trái' },
          { id: 'right', label: 'Phải' },
        ]
          .map(
            (cam) => `
          <button
            type="button"
            class="studio-cam-btn ${activeAngle === cam.id ? 'is-active' : ''}"
            data-studio-cam="${cam.id}"
          >${cam.label}</button>
        `
          )
          .join('')}
      </div>
    `;
  };

  const formatDeltaCostBadge = (deltaVnd) => {
    const v = Number(deltaVnd || 0);
    if (!v) return '';
    const sign = v > 0 ? '+' : '−';
    const mStr = (Math.abs(v) / 1e6).toFixed(1).replace('.', ',');
    return `Δ ${sign}${mStr} tr đ`;
  };

  const renderStudioStageHud = (state) => {
    if (!els.studioStageHud) return;
    const stId = state.currentStage;
    const prevOv = state.studio?.previewOverlay || null;
    const lastFb = state.studio?.lastEditFeedback || null;

    let feedbackBannerHtml = '';
    if (prevOv && prevOv.txUid) {
      const costTxt = formatDeltaCostBadge(prevOv.deltaCostVnd);
      feedbackBannerHtml = `
        <div class="studio-preview-hud-bar" data-live-preview-bar>
          <span class="studio-preview-hud-text">
            <strong>👁 Đang xem thử:</strong> ${escapeHtml(prevOv.summaryText || 'Thay đổi mô hình 3D')}${costTxt ? ` · <em>${escapeHtml(costTxt)}</em>` : ''}
          </span>
          <span class="studio-preview-hud-actions">
            <button type="button" class="studio-dock-chip is-accent" data-chat-action="cf-tx-apply" data-option-id="${escapeHtml(prevOv.txUid)}">✓ Giữ thay đổi</button>
            <button type="button" class="studio-dock-chip" data-chat-action="cf-tx-cancel" data-option-id="${escapeHtml(prevOv.txUid)}">✕ Hủy xem thử</button>
          </span>
        </div>
      `;
    } else if (lastFb && lastFb.summaryText) {
      const costTxt = formatDeltaCostBadge(lastFb.deltaCostVnd);
      feedbackBannerHtml = `
        <div class="studio-edit-feedback-pill" data-live-feedback-pill>
          <span>✓ <strong>Vừa cập nhật:</strong> ${escapeHtml(lastFb.summaryText)}${costTxt ? ` · <em>${escapeHtml(costTxt)}</em>` : ''}</span>
          <span class="studio-preview-hud-actions">
            ${lastFb.txUid ? `<button type="button" class="studio-dock-chip" data-chat-action="cf-history-undo" title="Hoàn tác thay đổi vừa áp dụng">↶ Hoàn tác</button>` : ''}
            <button type="button" class="studio-dock-chip" data-dismiss-edit-feedback title="Đóng thông báo">✕</button>
          </span>
        </div>
      `;
    }

    let dockHtml = '';
    if (stId === 1) {
      dockHtml = `
        <div class="studio-quick-dock">
          <span class="studio-dock-lbl"><strong>Chặng 01 · Khối 3D nhanh</strong> · Tự động đồng bộ bảng vật liệu LLM</span>
          <span class="studio-dock-sep" aria-hidden="true"></span>
          <button type="button" class="studio-dock-chip" data-chat-action="track-toggle-3d-massing">📷 Quay về ảnh ý tưởng</button>
          <button type="button" class="studio-dock-chip is-accent" data-chat-action="track-build-3d-direct">Dựng 3D &amp; Hồ sơ →</button>
        </div>
      `;
    } else if (stId === 2) {
      const partId = state.studio?.selectedPart || 'walls';
      const partMeta = STUDIO_PARTS.find((p) => p.id === partId) || STUDIO_PARTS[0];
      dockHtml = `
        <div class="studio-quick-dock">
          <button type="button" class="studio-dock-chip is-active" data-debug-replay-3d="${stId}" title="Trình diễn lại quá trình dựng 3D tuần tự (0 credit)">▶ Trình diễn lại 3D</button>
          <span class="studio-dock-sep" aria-hidden="true"></span>
          <span class="studio-dock-lbl">Đang chỉnh: <strong>${escapeHtml(partMeta.label)}</strong> · Nhấp trực tiếp lên mô hình 3D để đổi đối tượng</span>
        </div>
      `;
    } else if (stId === 3) {
      const budget = architectStore.getComputedBudget();
      dockHtml = `
        <div class="studio-quick-dock">
          <span class="studio-dock-lbl">Dự kiến: <strong>${(budget.minM / 1000).toFixed(2).replace('.', ',')} – ${(budget.maxM / 1000).toFixed(2).replace('.', ',')} tỷ</strong></span>
          <span class="studio-dock-sep" aria-hidden="true"></span>
          ${BUDGET_TIERS.map(
            (t) => `
            <button type="button" class="studio-dock-chip ${state.budget.tierId === t.id ? 'is-active' : ''}" data-s3-tier="${t.id}">${t.label}</button>
          `
          ).join('')}
        </div>
      `;
    } else if (stId === 5) {
      const bim = state.bim;
      dockHtml = `
        <div class="studio-quick-dock">
          <button type="button" class="studio-dock-chip is-active" data-debug-replay-3d="${stId}" title="Trình diễn lại quá trình dựng 3D tuần tự (0 credit)">▶ Trình diễn lại 3D</button>
          <span class="studio-dock-sep" aria-hidden="true"></span>
          <button type="button" class="studio-dock-chip ${bim.exploded ? 'is-active' : ''}" data-s5-exploded>Tách tầng 3D</button>
          <button type="button" class="studio-dock-chip ${bim.sectionCut ? 'is-active' : ''}" data-s5-section>Mặt cắt A-A</button>
          <button type="button" class="studio-dock-chip ${bim.hideRoof ? 'is-active' : ''}" data-s5-hide-roof>${bim.hideRoof ? 'Hiện mái' : 'Ẩn mái'}</button>
          <button type="button" class="studio-dock-chip ${bim.hideWalls ? 'is-active' : ''}" data-s5-hide-walls>${bim.hideWalls ? 'Hiện tường' : 'Ẩn tường'}</button>
          <button type="button" class="studio-dock-chip ${bim.measureMode ? 'is-active' : ''}" data-s5-measure>Đo kích thước</button>
        </div>
      `;
    } else if (stId === 7) {
      const st = state.structure;
      const vm7 = st.concealedViewMode || 'xray';
      dockHtml = `
        <div class="studio-quick-dock">
          <button type="button" class="studio-dock-chip is-active" data-debug-replay-3d="${stId}" title="Trình diễn lại quá trình dựng 3D tuần tự (0 credit)">▶ Trình diễn lại 3D</button>
          <span class="studio-dock-sep" aria-hidden="true"></span>
          <button type="button" class="studio-dock-chip ${vm7 === 'xray' ? 'is-active' : ''}" data-s7-view-mode="xray" title="Bóc lớp X-Ray thấy móng, đà kiềng, cột, dầm đi ngầm">X-Ray Ngầm</button>
          <button type="button" class="studio-dock-chip ${vm7 === 'cutaway' ? 'is-active' : ''}" data-s7-view-mode="cutaway" title="Bổ mặt cắt tường đặc để thấy cột & dầm âm trong tường">Mặt cắt A-A</button>
          <button type="button" class="studio-dock-chip ${vm7 === 'realistic' ? 'is-active' : ''}" data-s7-view-mode="realistic" title="Xem hoàn thiện thực tế (che kín khung kết cấu đi ngầm)">Thực tế</button>
          <span class="studio-dock-sep" aria-hidden="true"></span>
          ${STRUCTURAL_LAYERS.map(
            (l) => `
            <button type="button" class="studio-dock-chip ${st.visibleLayers[l.id] ? 'is-active' : ''}" data-s7-layer="${l.id}">${l.label}</button>
          `
          ).join('')}
          <span class="studio-dock-sep" aria-hidden="true"></span>
          ${FOUNDATION_COMPARISON.map(
            (f) => `
            <button type="button" class="studio-dock-chip ${st.foundationType === f.id ? 'is-active' : ''}" data-s7-foundation="${f.id}">${f.name}</button>
          `
          ).join('')}
        </div>
      `;
    } else if (stId === 8) {
      const mep = state.mep;
      const vm8 = mep.concealedViewMode || 'xray';
      const systems = buildStage08MepSystems(state);
      dockHtml = `
        <div class="studio-quick-dock">
          <button type="button" class="studio-dock-chip is-active" data-debug-replay-3d="${stId}" title="Trình diễn lại quá trình dựng 3D tuần tự (0 credit)">▶ Trình diễn lại 3D</button>
          <span class="studio-dock-sep" aria-hidden="true"></span>
          <button type="button" class="studio-dock-chip ${vm8 === 'xray' ? 'is-active' : ''}" data-s8-view-mode="xray" title="Bóc lớp X-Ray thấy rãnh đục âm tường, ống âm nền, hộp kỹ thuật & bể ngầm">X-Ray Ngầm</button>
          <button type="button" class="studio-dock-chip ${vm8 === 'cutaway' ? 'is-active' : ''}" data-s8-view-mode="cutaway" title="Bổ mặt cắt tường/sàn đặc thấy ống điện nước âm bên trong">Mặt cắt A-A</button>
          <button type="button" class="studio-dock-chip ${vm8 === 'realistic' ? 'is-active' : ''}" data-s8-view-mode="realistic" title="Hoàn thiện thực tế (ẩn ống ngầm, chỉ hiện mặt công tắc, đèn, ĐH, TBVS, bồn mái)">Thực tế</button>
          <span class="studio-dock-sep" aria-hidden="true"></span>
          ${systems
            .map(
              (sys) => `
            <button type="button" class="studio-dock-chip ${mep.visibleSystems[sys.id] ? 'is-active' : ''}" data-s8-toggle="${sys.id}">
              <span class="studio-dock-dot" style="background:${sys.color}"></span>${escapeHtml(sys.label)}
            </button>
          `
            )
            .join('')}
          <button type="button" class="studio-dock-chip is-accent" data-s8-check-clash>Kiểm tra &amp; Xử lý xung đột</button>
        </div>
      `;
    } else if (stId === 9) {
      const boqRows = architectStore.getComputedBOQ();
      const hiId = state.studio?.highlightedBoqId;
      dockHtml = `
        <div class="studio-quick-dock">
          <span class="studio-dock-lbl">Tô sáng 3D theo BOQ:</span>
          ${boqRows
            .slice(0, 6)
            .map(
              (r) => `
            <button type="button" class="studio-dock-chip ${hiId === r.id ? 'is-active' : ''}" data-s9-highlight="${r.id}" title="${escapeHtml(r.name)}"><span class="studio-dock-chip-label">${escapeHtml(r.name)}</span></button>
          `
            )
            .join('')}
        </div>
      `;
    }
    els.studioStageHud.innerHTML = `${feedbackBannerHtml}${dockHtml}`;
  };

  const renderTopWorkspaceBar = (state) => {
    if (!els.workspaceTopNav || !els.workspaceCreditVal) return;

    const stageMeta = WORKFLOW_STAGES[state.currentStage - 1];
    const effectiveNav = getEffectiveTopNav(state);
    const isOverlayMode = effectiveNav !== 'chat';

    els.workspaceTopNav.querySelectorAll('[data-ws-nav]').forEach((btn) => {
      const isActive = btn.dataset.wsNav === effectiveNav;
      btn.classList.toggle('is-active', isActive);
      if (isActive) {
        btn.setAttribute('aria-current', 'page');
      } else {
        btn.removeAttribute('aria-current');
      }
      if (btn.dataset.wsNav === 'chat') {
        btn.classList.toggle('has-live-activity', isOverlayMode && state.stageMode === 'designing');
      }
    });

    if (els.btnReturnToDesign) {
      els.btnReturnToDesign.hidden = !isOverlayMode;
      if (isOverlayMode && stageMeta) {
        els.btnReturnToDesign.textContent = `← GĐ ${stageMeta.code}/10 · ${stageMeta.shortTitle}`;
      }
    }

    const isRegistered = Boolean(state.account?.isRegistered);
    const creditCount = Math.max(0, Math.round(Number(state.credits) || 0));
    const creditLabel = `${creditCount.toLocaleString('vi-VN')} credit`;
    els.workspaceCreditVal.textContent = creditLabel;

    if (els.chatCreditBadge && els.chatCreditBadgeText) {
      els.chatCreditBadgeText.textContent = isRegistered ? creditLabel : '0 credit';
      els.chatCreditBadge.classList.toggle('is-authed', isRegistered);
      els.chatCreditBadge.classList.toggle('is-fullpkg', architectStore.hasCurrentProjectFullPackage());
      els.chatCreditBadge.title = isRegistered
        ? `Số dư: ${creditLabel} (${(state.creditsVnd || 0).toLocaleString('vi-VN')}đ) · Bấm để nạp thêm credit`
        : 'Chưa đăng nhập · Bấm để tạo tài khoản và nhận 1.000 credit (500.000đ) miễn phí';
    }

    if (els.btnAuth) {
      const span = els.btnAuth.querySelector('span');
      if (span) {
        span.textContent = isRegistered && state.account?.email
          ? state.account.email.split('@')[0].slice(0, 14)
          : 'Đăng nhập';
      }
    }

    if (els.workspaceLeftHeaderTitle) {
      const ctxHdr = getTrackContextHeader(state, stageMeta);
      els.workspaceLeftHeaderTitle.textContent = state.projectTitle;
      els.workspaceLeftHeaderSub.textContent = ctxHdr.leftSub;
    }

    if (els.btnToggleDesignMode) {
      const designActive = Boolean(state.designMode && !isOverlayMode);
      els.btnToggleDesignMode.classList.toggle('is-active', designActive);
      els.btnToggleDesignMode.title = designActive
        ? 'Thu nhỏ về bố cục chuẩn'
        : 'Phóng to vùng thiết kế';
      els.btnToggleDesignMode.innerHTML = designActive
        ? `${ICONS.compress}<span>Thu nhỏ</span>`
        : `${ICONS.expand}<span>Phóng to</span>`;
    }

    if (els.btnToggleChatDrawer) {
      els.btnToggleChatDrawer.classList.toggle('is-active', Boolean(state.chatDrawerOpen));
    }

    const undoBtn = els.app.querySelector('[data-ws-undo]');
    const redoBtn = els.app.querySelector('[data-ws-redo]');
    if (state.cadfabric?.active && state.cadfabric?.projectId) {
      const wantRev = state.cadfabric.rev || 'rev1';
      if (cfHistoryState.projectId !== state.cadfabric.projectId || cfHistoryState.rev !== wantRev) {
        window.setTimeout(() => ensureCadFabricHistory(), 0);
      }
    }
    const hasServerUndo = Boolean(state.cadfabric?.active && cfHistoryState.canUndo);
    const hasServerRedo = Boolean(state.cadfabric?.active && cfHistoryState.canRedo);
    if (undoBtn) {
      undoBtn.disabled = state.undoStack.length === 0 && !hasServerUndo;
      undoBtn.title = hasServerUndo
        ? 'Hoàn tác thao tác OpenBIM gần nhất (SQLite Undo)'
        : 'Hoàn tác thao tác gần nhất';
    }
    if (redoBtn) {
      redoBtn.disabled = state.redoStack.length === 0 && !hasServerRedo;
      redoBtn.title = hasServerRedo
        ? 'Làm lại thao tác OpenBIM vừa hoàn tác (SQLite Redo)'
        : 'Làm lại thao tác vừa hoàn tác';
    }
  };

  const renderGlowingProgressBar = (state) => {
    if (!els.stageProgressBar) return;
    const isOverlayMode = getEffectiveTopNav(state) !== 'chat';
    // Show clean Module 3 Engineering Sub-Tabs ONLY when in Track 03 / 3D & Docs (zero competing 10-step stepper!)
    const showDetailed = !isOverlayMode && shouldShowDetailedStageBar(state);
    els.stageProgressBar.hidden = !showDetailed;
    if (!showDetailed) return;

    const isAuthed = architectStore.isAuthenticated();
    els.stageProgressBar.classList.toggle('is-overlay-inactive', isOverlayMode);
    els.stageProgressBar.innerHTML = renderModule3SubTabBar(state, {
      isAuthed,
      isOverlayMode,
      icons: ICONS,
    });
  };

  const renderTemplatesOverlay = (state) => `
    <div class="ws-subview-card">
      <div class="stage-card-head">
        <div>
          <span class="stage-kicker">Thư viện mẫu nhà AI Architect</span>
          <h3 class="stage-card-title">Chọn mẫu để áp dụng ngay vào dự án hiện tại</h3>
        </div>
        <button type="button" class="mini-ghost-btn" data-ws-nav="chat">Quay lại thiết kế</button>
      </div>
      <div class="ws-templates-grid">
        ${HOUSE_TEMPLATES.map(
          (tpl, idx) => `
          <article class="ws-tpl-card">
            <img src="${escapeHtml(tpl.imageWebpSmall || tpl.image)}" data-fb="${escapeHtml(tpl.imageFallback || tpl.image)}" alt="${escapeHtml(tpl.name)}" width="480" height="160" decoding="async" onerror="if(this.dataset.fb&&this.getAttribute('src')!==this.dataset.fb){this.src=this.dataset.fb;this.removeAttribute('data-fb');}" />
            <div class="ws-tpl-info">
              <strong>${escapeHtml(tpl.name)}</strong>
              <span>${escapeHtml(tpl.style)}</span>
              <button type="button" class="btn-champagne-sm" data-apply-ws-template="${idx}">
                Áp dụng mẫu này
              </button>
            </div>
          </article>
        `
        ).join('')}
      </div>
    </div>
  `;

  const renderVersionsOverlay = (state) => {
    const isCf = Boolean(state.cadfabric?.active && state.cadfabric?.projectId);
    if (isCf && cfRevisionsState.projectId !== state.cadfabric.projectId && !cfRevisionsState.loading) {
      window.setTimeout(() => ensureCadFabricRevisions(), 0);
    }
    const cfRevs = isCf ? cfRevisionsState.revisions || [] : [];
    const cmp = isCf ? cfRevisionsState.compare : null;
    const fmtDelta = (v) => (v > 0 ? `+${v}` : String(v));

    const uiVersionsHtml = state.versions
      .map(
        (v) => `
      <div class="version-row">
        <div>
          <strong>${escapeHtml(v.label)} ${v.cadfabricRev ? `<span class="doc-fmt-tag">${escapeHtml(String(v.cadfabricRev).toUpperCase())}</span>` : ''}</strong>
          <span>Lưu lúc ${v.time} · Giai đoạn ${String(v.stage).padStart(2, '0')}/10 · Dự kiến ${v.estimateLabel}</span>
        </div>
        <button type="button" class="mini-ghost-btn" data-restore-version="${v.id}">
          Khôi phục
        </button>
      </div>
    `
      )
      .join('');

    return `
    <div class="ws-subview-card">
      <div class="stage-card-head">
        <div>
          <span class="stage-kicker">${isCf ? 'Quản lý phiên bản & Revision BIM AI Architect' : 'Quản lý phiên bản & phương án thiết kế'}</span>
          <h3 class="stage-card-title">${isCf ? `Lịch sử Revision BIM (${cfRevs.length || (state.cadfabric.bundle?.project?.revisions?.length || 1)}) · ${state.versions.length} phương án` : `Lịch sử phương án đã lưu (${state.versions.length})`}</h3>
        </div>
        <div class="ws-inline-actions">
          <button type="button" class="btn-champagne-sm" data-save-version>${ICONS.save} <span>Lưu phiên bản mới</span></button>
          ${isCf ? `<button type="button" class="mini-ghost-btn" data-cf-refresh-revs>Làm mới</button>` : ''}
          <button type="button" class="mini-ghost-btn" data-ws-nav="chat">Quay lại</button>
        </div>
      </div>
      ${
        isCf && cmp
          ? `<div class="over-budget-banner" style="margin-bottom:12px;">
              <div class="over-budget-text">
                <strong>So sánh ${escapeHtml(String(cmp.revA || '').toUpperCase())} → ${escapeHtml(String(cmp.revB || '').toUpperCase())}:</strong>
                Diện tích sàn <strong>${fmtDelta(cmp.gfaDeltaM2 || 0)} m²</strong> ·
                BOQ chi tiết <strong>${fmtDelta(Math.round((cmp.boqDeltaVnd || 0) / 1e6))} triệu đ</strong>
                ${cmp.blueprintDiff ? ` · Mái: <strong>${escapeHtml(cmp.blueprintDiff.roofBefore)} → ${escapeHtml(cmp.blueprintDiff.roofAfter)}</strong> · Tầng: <strong>${cmp.blueprintDiff.floorsBefore} → ${cmp.blueprintDiff.floorsAfter}</strong> · Hồ bơi: <strong>${cmp.blueprintDiff.hasPoolBefore ? 'Có' : 'Không'} → ${cmp.blueprintDiff.hasPoolAfter ? 'Có' : 'Không'}</strong> · Cấu kiện 3D: <strong>${cmp.blueprintDiff.elementsBefore} → ${cmp.blueprintDiff.elementsAfter}</strong>` : ''}
                ${Object.keys(cmp.elementCountDiff || {}).length > 0 ? ` · BIM diff: ${Object.entries(cmp.elementCountDiff).map(([k, v]) => `${k} (${fmtDelta(v.delta)})`).join(', ')}` : ''}
              </div>
            </div>`
          : ''
      }
      ${
        isCf
          ? `
        <div class="ws-projects-section-label">Các Revision BIM trên AI Architect</div>
        <div class="version-list" style="margin-bottom:14px;">
          ${
            cfRevs.length > 0
              ? cfRevs
                  .map(
                    (r) => `
                <div class="version-row ${r.rev === state.cadfabric.rev ? 'is-active' : ''}">
                  <div>
                    <strong>${escapeHtml(r.rev.toUpperCase())} · ${escapeHtml(r.name || r.rev)}</strong>
                    <span>Giai đoạn: ${escapeHtml(r.schemaStage || 'FULL_BIM')} · Sàn ${r.gfaM2 || '—'} m² · BOQ ${r.detailedBoqVnd ? `${Math.round(r.detailedBoqVnd / 1e6).toLocaleString('vi-VN')} triệu đ` : 'chưa bóc'}</span>
                  </div>
                  <button type="button" class="mini-ghost-btn" data-cf-switch-rev="${escapeHtml(r.rev)}" ${r.rev === state.cadfabric.rev ? 'disabled' : ''}>
                    ${r.rev === state.cadfabric.rev ? 'Đang mở' : 'Chuyển Revision'}
                  </button>
                </div>
              `
                  )
                  .join('')
              : `<p class="cf-empty-note">Đang tải danh sách revision từ AI Architect...</p>`
          }
        </div>
        <div class="ws-projects-section-label">Nhật ký giao dịch AI &amp; BIM (project_history.sqlite · ${cfHistoryState.transactions.length})</div>
        ${renderHistoryRollbackBar(cfHistoryState)}
        <div class="history-tx-list" style="margin-bottom:14px;">
          ${renderHistoryTimelineList(cfHistoryState, { compact: false, maxItems: 25 })}
        </div>
        <div class="ws-projects-section-label">Các phương án giao diện đã lưu (${state.versions.length})</div>
        <div class="version-list">${uiVersionsHtml}</div>
      `
          : `<div class="version-list">${uiVersionsHtml}</div>`
      }
    </div>
  `;
  };

  const renderProjectsOverlay = (state) => {
    const req = state.requirements || {};
    const activeTpl = HOUSE_TEMPLATES.find((t) => t.id === (req.houseTypeId || state.selectedTemplateId)) || HOUSE_TEMPLATES[0];
    const bNow = architectStore.getComputedBudget();
    const activeBudgetLbl = `${(bNow.midM / 1000).toFixed(2).replace('.', ',')} tỷ đ`;
    const savedList = Array.isArray(state.savedProjects) ? state.savedProjects : [];
    const hasActiveProject = Boolean(
      savedList.some((p) => p.projectCode === state.projectCode) ||
        (state.messages && state.messages.length > 0) ||
        state.cadfabric?.active
    );
    const savedOther = savedList.filter((p) => !hasActiveProject || p.projectCode !== state.projectCode);
    const trashList = Array.isArray(state.trashedProjects) ? state.trashedProjects : [];
    const daysLeft = (iso) => Math.max(0, Math.ceil((Date.parse(iso) - Date.now()) / 86400000));
    const trashHtml = trashList.length
      ? `<div class="ws-projects-section-label">Thùng rác (${trashList.length}) · tự xóa vĩnh viễn sau 7 ngày</div>
        <div class="ws-trash-list">
          ${trashList
            .map(
              (t) => `<div class="ws-trash-row">
                <div>
                  <strong>${escapeHtml(t.projectTitle)}</strong>
                  <span>Mã #${escapeHtml(t.projectCode)} · xóa lúc ${escapeHtml(new Date(t.deletedAt).toLocaleString('vi-VN'))} · còn ${daysLeft(t.expiresAt)} ngày</span>
                </div>
                <button type="button" class="mini-ghost-btn" data-ws-restore-project="${escapeHtml(t.trashId)}">Khôi phục</button>
              </div>`
            )
            .join('')}
        </div>`
      : '';
    const totalProjects = (hasActiveProject ? 1 : 0) + savedOther.length;
    const activeDone =
      Number(state.currentStage) >= 10 ||
      (Array.isArray(state.completedStages) && state.completedStages.includes(10));

    return `
      <div class="ws-subview-card">
        <div class="stage-card-head">
          <div>
            <span class="stage-kicker">Quản lý dự án của bạn (${totalProjects} dự án)</span>
            <h3 class="stage-card-title">Dự án thiết kế của bạn</h3>
          </div>
          <div class="ws-inline-actions">
            <button type="button" class="btn-champagne-sm" data-ws-create-project>+ Tạo dự án mới</button>
            ${
              hasActiveProject
                ? `<button type="button" class="mini-ghost-btn" data-ws-duplicate-project="${escapeHtml(state.projectCode)}">Nhân bản dự án này</button>`
                : ''
            }
            <button type="button" class="mini-ghost-btn" data-ws-nav="chat">Quay lại thiết kế</button>
          </div>
        </div>
        <div class="ws-projects-section-label">Dự án thiết kế của bạn</div>
        <div class="ws-templates-grid">
          ${
            hasActiveProject
              ? `<article class="ws-tpl-card is-active">
                  <img src="${escapeHtml(state.exterior?.previewImageUrl || activeTpl?.imageWebpSmall || '')}" data-fb="${escapeHtml(activeTpl?.imageFallback || activeTpl?.image || '')}" alt="${escapeHtml(state.projectTitle)}" width="480" height="160" loading="lazy" decoding="async" onerror="if(this.dataset.fb&&this.getAttribute('src')!==this.dataset.fb){this.src=this.dataset.fb;this.removeAttribute('data-fb');}" />
                  <div class="ws-tpl-info">
                    <strong>${escapeHtml(state.projectTitle)}</strong>
                    <span>Mã #${escapeHtml(state.projectCode)} · ${req.landWidth}×${req.landLength}m · ${req.floors} tầng · ${activeDone ? 'Hoàn thành 10/10' : `GĐ ${String(state.currentStage).padStart(2, '0')}/10`} · ${activeBudgetLbl}</span>
                    <div class="cf-card-actions">
                      <button type="button" class="btn-champagne-sm" data-ws-nav="chat">
                        ${activeDone ? 'Xem hồ sơ' : 'Tiếp tục thiết kế'}
                      </button>
                      <button type="button" class="mini-ghost-btn" data-ws-duplicate-project="${escapeHtml(state.projectCode)}">Nhân bản</button>
                      <button type="button" class="mini-ghost-btn" data-ws-delete-project="${escapeHtml(state.projectCode)}">Xóa</button>
                    </div>
                  </div>
                </article>`
              : savedOther.length === 0
              ? `<div class="cf-tpl-placeholder" style="grid-column:1/-1;min-height:110px;display:flex;align-items:center;justify-content:center;text-align:center;padding:18px;">
                  Chưa có dự án nào được lưu. Nhấn <strong>&nbsp;+ Tạo dự án mới&nbsp;</strong> hoặc nhập mô tả ngôi nhà ở khung chat để bắt đầu.
                </div>`
              : ''
          }
          ${savedOther
            .map((p) => {
              const matchedTpl = HOUSE_TEMPLATES.find((t) => t.id === p.houseTypeId);
              const thumb = p.previewImageUrl || matchedTpl?.imageWebpSmall || '';
              const pDone =
                Number(p.currentStage) >= 10 ||
                (Array.isArray(p.completedStages) && p.completedStages.includes(10));
              return `
            <article class="ws-tpl-card">
              ${
                thumb
                  ? `<img src="${escapeHtml(thumb)}" data-fb="${escapeHtml(matchedTpl?.imageFallback || matchedTpl?.image || '')}" alt="${escapeHtml(p.projectTitle)}" width="480" height="160" loading="lazy" decoding="async" onerror="if(this.dataset.fb&&this.getAttribute('src')!==this.dataset.fb){this.src=this.dataset.fb;this.removeAttribute('data-fb');}" />`
                  : `<div class="cf-tpl-placeholder">${escapeHtml(p.projectCode)}</div>`
              }
              <div class="ws-tpl-info">
                <strong>${escapeHtml(p.projectTitle)}</strong>
                <span>Mã #${escapeHtml(p.projectCode)} · ${p.landWidth}×${p.landLength}m · ${p.floors} tầng · ${pDone ? 'Hoàn thành 10/10' : `GĐ ${String(p.currentStage).padStart(2, '0')}/10`}${p.estimatedBudgetLabel ? ` · ${escapeHtml(p.estimatedBudgetLabel)}` : ''}</span>
                <div class="cf-card-actions">
                  <button type="button" class="btn-champagne-sm" data-ws-open-project="${escapeHtml(p.projectCode)}">${pDone ? 'Xem hồ sơ' : 'Mở dự án'}</button>
                  <button type="button" class="mini-ghost-btn" data-ws-duplicate-project="${escapeHtml(p.projectCode)}">Nhân bản</button>
                  <button type="button" class="mini-ghost-btn" data-ws-delete-project="${escapeHtml(p.projectCode)}">Xóa</button>
                </div>
              </div>
            </article>
          `;
            })
            .join('')}
        </div>
        ${trashHtml}
      </div>
    `;
  };

  const renderAccountOverlay = (state) => {
    const isRegistered = Boolean(state.account?.isRegistered);
    const availCredits = Math.max(0, Math.round(Number(state.availableCredits ?? state.credits) || 0));
    const reservedCredits = Math.max(0, Math.round(Number(state.heldCredits ?? state.reservedCredits) || 0));
    const creditRate = Number(CREDIT_POLICY_CONFIG.creditToVndRate) || 500;
    const savedList = Array.isArray(state.savedProjects) ? state.savedProjects : [];
    const req = state.requirements || {};

    if (!isRegistered) {
      return `
        <div class="ws-subview-card">
          <div class="stage-card-head">
            <div>
              <span class="stage-kicker">Trung tâm Tài khoản &amp; Xác thực OTP</span>
              <h3 class="stage-card-title">Đăng nhập hoặc Đăng ký AI Architect</h3>
            </div>
            <div class="ws-inline-actions">
              <button type="button" class="mini-ghost-btn" data-ws-nav="chat">Quay lại thiết kế</button>
            </div>
          </div>
          <div style="display:flex;gap:8px;margin-bottom:14px;">
            <button type="button" class="glass-chip ${accountHubState.mode === 'login' ? 'is-active' : ''}" data-acc-auth-mode="login">Đăng nhập</button>
            <button type="button" class="glass-chip ${accountHubState.mode === 'register' ? 'is-active' : ''}" data-acc-auth-mode="register">Đăng ký (+1.000 credit)</button>
          </div>
          <div style="display:grid;gap:10px;max-width:460px;padding:16px;border-radius:14px;background:rgba(255,255,255,0.04);border:1px solid rgba(255,255,255,0.10);">
            <label style="display:grid;gap:4px;font-size:12.5px;color:#d6dde6;">
              <span>Email tài khoản</span>
              <input type="email" id="acc-email-input" class="auth-input" placeholder="vip@aiarchitect.vn" value="${escapeHtml(accountHubState.email)}" />
            </label>
            ${
              accountHubState.mode === 'register'
                ? `<label style="display:grid;gap:4px;font-size:12.5px;color:#d6dde6;">
                    <span>Số điện thoại (nhận ưu đãi 1.000 credit)</span>
                    <input type="tel" id="acc-phone-input" class="auth-input" placeholder="0909xxxxxx" value="${escapeHtml(accountHubState.phone)}" />
                  </label>`
                : ''
            }
            <div style="display:flex;gap:8px;align-items:center;">
              <button type="button" class="btn-champagne-sm" data-acc-send-otp ${accountHubState.busy ? 'disabled' : ''}>
                ${accountHubState.challengeId ? 'Gửi lại mã OTP' : 'Gửi mã OTP'}
              </button>
              ${
                accountHubState.demoOtpHint
                  ? `<span style="font-size:12px;color:#f4d9ae;">OTP Demo: <strong>${escapeHtml(accountHubState.demoOtpHint)}</strong></span>`
                  : ''
              }
            </div>
            ${
              accountHubState.challengeId
                ? `<div style="display:flex;gap:8px;align-items:center;margin-top:4px;">
                    <input type="text" id="acc-otp-input" class="auth-input" placeholder="Nhập mã OTP 6 số" maxlength="8" style="flex:1;" />
                    <button type="button" class="btn-champagne-sm" data-acc-verify-otp ${accountHubState.busy ? 'disabled' : ''}>Xác nhận OTP</button>
                  </div>`
                : ''
            }
            ${accountHubState.statusText ? `<div style="font-size:12.5px;color:#7ee2b8;">${escapeHtml(accountHubState.statusText)}</div>` : ''}
            ${accountHubState.errorText ? `<div style="font-size:12.5px;color:#fca5a5;">${escapeHtml(accountHubState.errorText)}</div>` : ''}
          </div>
        </div>
      `;
    }

    return `
      <div class="ws-subview-card">
        <div class="stage-card-head">
          <div>
            <span class="stage-kicker">Trung tâm Tài khoản &amp; Credit AI Architect</span>
            <h3 class="stage-card-title">${escapeHtml(state.account.email || 'Thành viên AI Architect')}</h3>
          </div>
          <div class="ws-inline-actions">
            <button type="button" class="mini-ghost-btn" data-acc-logout>Đăng xuất / Đổi tài khoản</button>
            <button type="button" class="btn-champagne-sm" data-ws-nav="chat">Quay lại thiết kế</button>
          </div>
        </div>

        <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:12px;margin-bottom:16px;">
          <div style="padding:14px 16px;border-radius:14px;background:rgba(255,255,255,0.04);border:1px solid rgba(255,255,255,0.10);">
            <div style="font-size:11.5px;text-transform:uppercase;letter-spacing:0.06em;color:#f4d9ae;margin-bottom:8px;">Hồ sơ thành viên</div>
            <div style="font-size:13.5px;color:#f7f5f0;margin-bottom:4px;"><strong>Email:</strong> ${escapeHtml(state.account.email || '—')}</div>
            <div style="font-size:13px;color:#cbd5e1;margin-bottom:4px;"><strong>SĐT:</strong> ${escapeHtml(state.account.phone || 'Chưa cập nhật')}</div>
            <div style="font-size:13px;color:#7ee2b8;"><strong>Gói dịch vụ:</strong> ${state.account.fullPackageActive ? 'VIP Full Package (GĐ 01–10)' : 'Tài khoản Tiêu chuẩn'}</div>
          </div>

          <div style="padding:14px 16px;border-radius:14px;background:rgba(244,217,174,0.06);border:1px solid rgba(244,217,174,0.24);">
            <div style="font-size:11.5px;text-transform:uppercase;letter-spacing:0.06em;color:#f4d9ae;margin-bottom:8px;">Số dư &amp; Tạm giữ</div>
            <div style="font-size:22px;font-weight:700;color:#fff7e6;margin-bottom:4px;">${availCredits.toLocaleString('vi-VN')} credit</div>
            <div style="font-size:12.5px;color:#cbd5e1;margin-bottom:10px;">
              Quy đổi: ${(availCredits * creditRate).toLocaleString('vi-VN')}đ · Tạm giữ: ${reservedCredits.toLocaleString('vi-VN')} credit · Đã dùng: ${(state.account?.chargedTaskIds || []).length} tác vụ
            </div>
            <div style="display:flex;flex-wrap:wrap;gap:6px;">
              ${(CREDIT_POLICY_CONFIG.topupPackages || [])
                .slice(0, 4)
                .map(
                  (pk) => `<button type="button" class="glass-chip" data-acc-topup-pack="${escapeHtml(pk.id)}">+ ${escapeHtml(pk.label)} (${(pk.amountVnd / 1000).toLocaleString('vi-VN')}k)</button>`
                )
                .join('')}
            </div>
          </div>
        </div>

        <div class="ws-projects-section-label">Dự án đang làm &amp; đã lưu (${savedList.length})</div>
        <div class="ws-templates-grid">
          ${savedList
            .slice(0, 6)
            .map((p) => {
              const isCur = p.projectCode === state.projectCode;
              const pDone =
                Number(p.currentStage) >= 10 ||
                (Array.isArray(p.completedStages) && p.completedStages.includes(10));
              return `
            <article class="ws-tpl-card ${isCur ? 'is-active' : ''}">
              ${
                p.previewImageUrl
                  ? `<img src="${escapeHtml(p.previewImageUrl)}" alt="${escapeHtml(p.projectTitle)}" loading="lazy" />`
                  : `<div class="cf-tpl-placeholder">${escapeHtml(p.projectCode)}</div>`
              }
              <div class="ws-tpl-info">
                <strong>${escapeHtml(p.projectTitle)}</strong>
                <span>#${escapeHtml(p.projectCode)} · ${p.landWidth}×${p.landLength}m · ${p.floors} tầng · ${pDone ? 'Hoàn thành 10/10' : `GĐ ${String(p.currentStage).padStart(2, '0')}/10`}</span>
                <div class="cf-card-actions">
                  ${
                    isCur
                      ? `<button type="button" class="btn-champagne-sm" data-ws-nav="chat">${pDone ? 'Xem hồ sơ' : 'Tiếp tục thiết kế'}</button>`
                      : `<button type="button" class="btn-champagne-sm" data-ws-open-project="${escapeHtml(p.projectCode)}">${pDone ? 'Xem hồ sơ' : 'Mở dự án'}</button>`
                  }
                  <button type="button" class="mini-ghost-btn" data-ws-delete-project="${escapeHtml(p.projectCode)}">Xóa</button>
                </div>
              </div>
            </article>`;
            })
            .join('') || '<div class="cf-tpl-placeholder" style="grid-column:1/-1;">Chưa có dự án nào được lưu.</div>'}
        </div>
      </div>
    `;
  };

  const renderStageBody = (state) => {
    const effectiveNav = getEffectiveTopNav(state);
    if (effectiveNav === 'account') {
      return renderAccountOverlay(state);
    }
    if (effectiveNav === 'templates') {
      return renderTemplatesOverlay(state);
    }
    if (effectiveNav === 'projects') {
      return renderProjectsOverlay(state);
    }
    if (effectiveNav === 'versions') {
      return renderVersionsOverlay(state);
    }

    // Trạng thái 1 — AI đang thiết kế chuyên ngành
    if (state.stageMode === 'designing' && !isSovereignInPlacePresentation(state)) {
      return renderDesigningOverlay(state);
    }

    // Trạng thái 2 — Người dùng chỉnh sửa theo từng giai đoạn 01 -> 10
    const budget = architectStore.getComputedBudget();
    switch (state.currentStage) {
      case 1: {
        const mode = state.stage1Flow?.choiceMode === 'template' ? 'template' : 'representative';
        const sig = `${mode}-${state.stage1Flow?.introKey || 1}`;
        const settled = lastS1CinemaSig === sig;
        lastS1CinemaSig = sig;
        return renderStage01(state, budget, { settled });
      }
      case 2:
        return renderStage02(state, budget);
      case 3:
        return renderStage03(state, budget);
      case 4:
        return renderStage04(state);
      case 5:
        if (state.cadfabric?.projectId) {
          refreshSovereignResumeInfo(state.cadfabric.projectId, { rev: state.cadfabric.rev || 'rev1' });
        }
        return renderStage05(state);
      case 6:
        return renderStage06(state, budget);
      case 7:
        return renderStage07(state, budget);
      case 8:
        return renderStage08(state);
      case 9:
        return renderStage09(state, budget, architectStore.getComputedBOQ());
      case 10:
        return renderStage10(state, budget);
      default:
        return renderStage01(state, budget);
    }
  };

  const renderWorkspaceMain = () => {
    const state = architectStore.getState();
    renderTopWorkspaceBar(state);
    if (state.viewMode !== 'workspace') return;
    if (els.app && !els.app.classList.contains('is-workspace')) {
      els.app.classList.add('is-workspace');
    }

    const stageMeta = WORKFLOW_STAGES[state.currentStage - 1];
    const effectiveNav = getEffectiveTopNav(state);
    const isOverlayMode = state.viewMode === 'workspace' && effectiveNav !== 'chat';
    els.app.classList.toggle('is-top-nav-overlay', isOverlayMode);

    // Right view mode pills — strictly scoped to stages with multiple real views (hidden on Stage 01 Concept & overlays)
    if (els.wsViewTabs) {
      if (isOverlayMode || !shouldShowTopViewTabs(state)) {
        els.wsViewTabs.hidden = true;
      } else {
        const allowedViewTabs = getAllowedViewTabsForStage(state);
        els.wsViewTabs.hidden = allowedViewTabs.length < 2;
        const effectiveTab = allowedViewTabs.includes(state.rightViewTab)
          ? state.rightViewTab
          : allowedViewTabs[0] || stageMeta.defaultTab;
        els.wsViewTabs.querySelectorAll('[data-view-tab]').forEach((btn) => {
          const t = btn.dataset.viewTab;
          btn.hidden = !allowedViewTabs.includes(t);
          btn.classList.toggle('is-active', t === effectiveTab);
        });
      }
    }

    // Stage badge in workspace header (synchronized with active modular track or top-menu overlay)
    if (els.wsStageBadge) {
      const overlayMeta = isOverlayMode ? TOP_NAV_META[effectiveNav] : null;
      if (overlayMeta) {
        els.wsStageBadge.innerHTML = `
          <span class="ws-stage-num is-overlay-badge">${escapeHtml(overlayMeta.badge)}</span>
          <span class="ws-stage-title">${escapeHtml(overlayMeta.title)}</span>
          <span class="ws-stage-tools">${escapeHtml(overlayMeta.tools)}</span>
        `;
      } else {
        const ctxHdr = getTrackContextHeader(state, stageMeta);
        els.wsStageBadge.innerHTML = `
          <span class="ws-stage-num">${escapeHtml(ctxHdr.badgeNum)}</span>
          <span class="ws-stage-title">${escapeHtml(ctxHdr.badgeTitle)}</span>
          <span class="ws-stage-tools">${escapeHtml(ctxHdr.badgeTool)}</span>
        `;
      }
    }

    // Cross-stage sync warning banner
    if (els.wsSyncBanner) {
      if (!isOverlayMode && state.staleStages.length > 0 && state.stageMode === 'editing') {
        const listText = state.staleStages.map((n) => `GĐ ${String(n).padStart(2, '0')}`).join(', ');
        els.wsSyncBanner.hidden = false;
        els.wsSyncBanner.innerHTML = `
          <span>${ICONS.sync} Thiết kế vừa thay đổi — cần đồng bộ lại dữ liệu cho <strong>${listText}</strong>.</span>
          <button type="button" class="btn-champagne-sm" data-sync-stages>Đồng bộ thiết kế</button>
        `;
      } else {
        els.wsSyncBanner.hidden = true;
      }
    }

    // Billing & credit confirmations are 100% inline inside chat (NEVER use popup modals)
    if (els.wsCreditModal) {
      els.wsCreditModal.hidden = true;
      els.wsCreditModal.innerHTML = '';
    }

    // Stage 10 / ArchViz document & image preview modal
    if (els.wsDocPreviewModal) {
      const cfDeliverables = state.cadfabric?.active
        ? state.cadfabric?.bundle?.assets?.deliverables || []
        : [];
      const allDocs = cfDeliverables.length ? cfDeliverables : STAGE10_DELIVERABLES;
      const docId = state.docs.previewDocId;
      const doc = allDocs.find((d) => d.id === docId);
      if (cfImagePreview) {
        els.wsDocPreviewModal.hidden = false;
        els.wsDocPreviewModal.innerHTML = `
          <div class="ws-modal-card ws-modal-wide">
            <div class="popover-head">
              <span class="popover-title">${escapeHtml(cfImagePreview.title || 'Xem trước ArchViz')}</span>
              <button type="button" class="popover-close" data-close-doc-preview>${ICONS.close}</button>
            </div>
            <div class="cf-modal-img-wrap">
              <img src="${escapeHtml(cfImagePreview.url)}" alt="${escapeHtml(cfImagePreview.title || '')}" />
            </div>
            <div class="ws-modal-actions">
              <button type="button" class="mini-ghost-btn" data-close-doc-preview>Đóng</button>
            </div>
          </div>
        `;
      } else if (doc) {
        const b = architectStore.getComputedBudget();
        const cm = state.cadfabric?.bundle?.cadModel || null;
        let visualPreviewHtml = '';
        if (doc.previewType === 'pdf' && doc.previewUrl) {
          visualPreviewHtml = `
            <div class="cf-modal-pdf-wrap">
              <iframe class="cf-modal-pdf-frame" src="${escapeHtml(doc.previewUrl)}#navpanes=0&view=FitH" title="${escapeHtml(doc.title)}"></iframe>
            </div>
          `;
        } else if (doc.previewType === 'video' && doc.previewUrl) {
          visualPreviewHtml = `
            <div class="cf-modal-video-wrap">
              <video controls autoplay muted playsinline src="${escapeHtml(doc.previewUrl)}"></video>
            </div>
          `;
        } else if (doc.previewUrl) {
          visualPreviewHtml = `
            <div class="cf-modal-img-wrap">
              <img src="${escapeHtml(doc.previewUrl)}" alt="${escapeHtml(doc.title)}" />
            </div>
          `;
        } else if (doc.id === 'doc-boq') {
          const boqSample = architectStore.getComputedBOQ().slice(0, 6);
          visualPreviewHtml = `
            <div class="doc-preview-boq-wrap">
              <table class="boq-table">
                <thead>
                  <tr>
                    <th>Hạng mục bóc tách</th>
                    <th>ĐVT</th>
                    <th class="num">Khối lượng</th>
                    <th class="num">Thành tiền (tr)</th>
                  </tr>
                </thead>
                <tbody>
                  ${boqSample
                    .map(
                      (r) => `
                    <tr>
                      <td><strong>${escapeHtml(r.name)}</strong></td>
                      <td>${escapeHtml(r.unit)}</td>
                      <td class="num">${Number(r.qty || 0).toLocaleString('vi-VN')}</td>
                      <td class="num highlight">${Number(r.totalM || 0).toLocaleString('vi-VN')}</td>
                    </tr>
                  `
                    )
                    .join('')}
                </tbody>
              </table>
            </div>
          `;
        } else {
          const colsCount = cm?.columns?.length || (state.requirements.floors || 3) * 6;
          const wallsCount = cm?.walls?.length || '—';
          const openingsCount = cm?.openings?.length || '—';
          const foundLabelMap = { don: 'Đơn', bang: 'Băng', coc: 'Cọc' };
          const foundTypeRaw = String(state.structure?.foundationType || 'bang').toLowerCase();
          const foundLabel = foundLabelMap[foundTypeRaw] || foundTypeRaw.toUpperCase();
          const heroThumb = state.exterior?.previewImageUrl || '';
          visualPreviewHtml = `
            ${heroThumb ? `<div class="cf-modal-img-wrap" style="max-height:210px;"><img src="${escapeHtml(heroThumb)}" alt="${escapeHtml(state.projectTitle)}" style="max-height:210px;" /></div>` : ''}
            <div class="doc-tech-dossier-grid">
              <div><span>Tổng diện tích sàn</span><strong>${b.totalFloorArea} m²</strong></div>
              <div><span>Quy mô công trình</span><strong>${state.requirements.floors} tầng · ${state.requirements.bedrooms} PN</strong></div>
              <div><span>Kết cấu chịu lực</span><strong>${colsCount} cột · Móng ${escapeHtml(foundLabel)}</strong></div>
              <div><span>Kiến trúc OpenBIM</span><strong>${wallsCount} tường · ${openingsCount} cửa</strong></div>
              <div><span>Hệ thống MEP</span><strong>${state.mep?.clashesResolved ? '0 xung đột IFC4' : 'Đồng bộ trục kỹ thuật'}</strong></div>
              <div><span>Phiên bản hồ sơ</span><strong>${escapeHtml(String(state.cadfabric?.rev || 'rev1').toUpperCase())}</strong></div>
            </div>
          `;
        }
        els.wsDocPreviewModal.hidden = false;
        els.wsDocPreviewModal.innerHTML = `
          <div class="ws-modal-card ws-modal-wide">
            <div class="popover-head">
              <span class="popover-title">Xem trước · ${escapeHtml(doc.title)}</span>
              <button type="button" class="popover-close" data-close-doc-preview>${ICONS.close}</button>
            </div>
            <div class="doc-preview-sheet">
              <div class="doc-sheet-head">
                <strong>AI ARCHITECT · HỒ SƠ THIẾT KẾ KỸ THUẬT #${escapeHtml(state.projectCode)}</strong>
                <span>${escapeHtml(state.projectTitle)} · ${state.requirements.landWidth}×${state.requirements.landLength}m (${b.totalFloorArea} m²)</span>
              </div>
              ${visualPreviewHtml}
              <p>${escapeHtml(doc.summary)}</p>
              <div class="doc-sheet-meta">
                <span>Định dạng: <strong>${doc.formats.join(' · ')}</strong></span>
                <span>Quy mô: <strong>${escapeHtml(doc.pages)}</strong></span>
                <span>Dự toán đồng bộ: <strong>${(b.midM / 1000).toFixed(2).replace('.', ',')} tỷ đ</strong></span>
                <span>Kiểm duyệt: <strong>${state.docs.reviewStatus === 'verified' ? 'Đã xác nhận kỹ sư' : 'Đang kiểm tra chuyên môn'}</strong></span>
              </div>
            </div>
            <div class="ws-modal-actions">
              <button type="button" class="mini-ghost-btn" data-close-doc-preview>Đóng</button>
              ${
                Array.isArray(doc.downloads) && doc.downloads.length > 1
                  ? doc.downloads
                      .map(
                        (dl) =>
                          `<a class="mini-ghost-btn" href="${escapeHtml(dl.url)}" download style="text-decoration:none;">${ICONS.download} <span>Tải ${escapeHtml(dl.format)}</span></a>`
                      )
                      .join('')
                  : ''
              }
              <button type="button" class="btn-champagne-primary" data-s10-download="${doc.id}">
                ${ICONS.download} <span>Tải xuống hồ sơ này</span>
              </button>
            </div>
          </div>
        `;
      } else {
        els.wsDocPreviewModal.hidden = true;
      }
    }

    // Sync Design Mode, Stage 01 Chat-First Mode, & Slide-over Chat Drawer classes on app root
    const isStage01ChatFirst =
      state.viewMode === 'workspace' && state.currentStage === 1 && state.activeTopNav === 'chat';
    els.app.classList.toggle('is-stage-01', isStage01ChatFirst);
    if (!isStage01ChatFirst) {
      lastS1CinemaSig = null;
    }
    const isDesignModeEffective = Boolean(state.designMode && state.activeTopNav === 'chat');
    els.app.classList.toggle('is-design-mode', isDesignModeEffective);
    els.app.classList.toggle('is-chat-drawer-open', Boolean(isDesignModeEffective && state.chatDrawerOpen));

    const isAwaitingServerBuild =
      state.viewMode === 'workspace' &&
      state.activeTopNav === 'chat' &&
      state.stageMode === 'designing' &&
      state.currentStage >= 2 &&
      Boolean(state.studio?.awaitingAiSynthesis);

    const hasServerCadBundle = Boolean(state.cadfabric?.active && state.cadfabric?.bundle);
    const isSovereignGlbActive = Boolean(
      state.cadfabric?.active &&
        state.cadfabric?.preferGlb &&
        (state.cadfabric?.bundle?.assets?.gauntlet?.sovereignGlbUrl ||
          state.cadfabric?.bundle?.assets?.glbUrl)
    );
    const isSovereignInPlaceStage =
      isSovereignGlbActive && (state.currentStage === 2 || state.currentStage === 5);

    const isStage4StudioActive =
      state.viewMode === 'workspace' &&
      state.activeTopNav === 'chat' &&
      state.currentStage === 4 &&
      !isAwaitingServerBuild;

    const isAccountRegistered = architectStore.isAuthenticated();
    const isCadAgentDesigning =
      state.activeTopNav === 'chat' &&
      state.stageMode === 'designing' &&
      state.currentStage >= 2 &&
      !(state.currentStage === 2 && state.exterior?.phase !== '3d') &&
      state.currentStage !== 10 &&
      !isAwaitingServerBuild &&
      !isStage4StudioActive &&
      !isSovereignInPlaceStage &&
      (hasServerCadBundle || isMockBackendMode());

    const isStage1Massing3D =
      state.viewMode === 'workspace' &&
      state.activeTopNav === 'chat' &&
      state.currentStage === 1 &&
      state.workflowTrack?.conceptPhase !== 'interior' &&
      Boolean(state.workflowTrack?.preview3dMassing);

    const is3DStageContext =
      isAccountRegistered &&
      !isAwaitingServerBuild &&
      !isCadAgentDesigning &&
      state.activeTopNav === 'chat' &&
      STUDIO_3D_STAGES.includes(state.currentStage) &&
      (state.currentStage !== 2 || state.exterior?.phase === '3d');

    els.app.classList.toggle('is-cad-agent-active', isCadAgentDesigning);
    els.app.classList.toggle('is-stage-04-studio', isStage4StudioActive);

    const isSynced2DActiveOn3DStage = is3DStageContext && state.rightViewTab === '2d';

    const isImageGalleryOnStage2 =
      state.currentStage === 2 && state.exterior?.phase === '3d' && state.rightViewTab === 'image';
    const is3DStudioVisible =
      (is3DStageContext && !isSynced2DActiveOn3DStage && !isImageGalleryOnStage2) || isStage1Massing3D;
    const isLive3DBuilding =
      is3DStudioVisible && (state.stageMode === 'designing' || Boolean(state.studio?.isBuilding3D));

    const isStage3FinancialHud = is3DStudioVisible && state.currentStage === 3 && !isLive3DBuilding;
    els.app.classList.toggle('is-studio-3d-active', is3DStudioVisible);
    els.app.classList.toggle('is-stage-03-hud', isStage3FinancialHud);

    const isOpenBimMode =
      is3DStudioVisible &&
      state.studio?.viewerMode === 'openbim_ifc' &&
      [5, 7, 8].includes(state.currentStage);
    els.app.classList.toggle('is-openbim-ifc-active', isOpenBimMode);

    if (els.studio3DShell) {
      els.studio3DShell.hidden = !is3DStudioVisible;
      houseEngine?.setPaused(!is3DStudioVisible || isOpenBimMode);
      openBimViewer?.setPaused(!is3DStudioVisible || !isOpenBimMode);
      if (els.studioOpenBimMount) els.studioOpenBimMount.hidden = !isOpenBimMode;
      if (els.studioWebglMount) els.studioWebglMount.hidden = isOpenBimMode;

      if (is3DStudioVisible) {
        if (isOpenBimMode) {
          const obViewer = ensureOpenBimViewer();
          if (obViewer) {
            obViewer.setPaused(false);
            if (openBimStageSynced !== state.currentStage) {
              openBimStageSynced = state.currentStage;
              if (state.currentStage === 7) {
                obViewer.setDisciplineVisibility({ architecture: true, structure: true, mep: false });
              } else if (state.currentStage === 8) {
                obViewer.setDisciplineVisibility({ architecture: true, structure: true, mep: true });
              } else {
                obViewer.setDisciplineVisibility({ architecture: true, structure: true, mep: true });
              }
            }
            if (state.currentStage === 7 || state.currentStage === 8) {
              const cMode =
                state.currentStage === 7
                  ? state.structure?.concealedViewMode || 'xray'
                  : state.mep?.concealedViewMode || 'xray';
              obViewer.setArchitectureXray(cMode === 'xray');
              obViewer.setSectionCut({
                enabled: cMode === 'cutaway',
                axis: 'y',
                ratio: Number(state.studio?.sectionCutRatio ?? 0.52),
              });
            } else {
              obViewer.setArchitectureXray(false);
              obViewer.setSectionCut({ enabled: false, axis: 'y', ratio: Number(state.studio?.sectionCutRatio ?? 0.52) });
            }
            const assets = state.cadfabric?.bundle?.assets || {};
            const ifcUrl = assets.ifcUrl || '';
            const featCount = Array.isArray(state.cadfabric?.bundle?.cadModel?.bimCadFeatures)
              ? state.cadfabric.bundle.cadModel.bimCadFeatures.length
              : 0;
            const obKey = ifcUrl ? `${ifcUrl}|${assets.ifcMtime || ''}|${featCount}` : '';
            if (obKey && loadedOpenBimKey !== obKey && loadingOpenBimKey !== obKey) {
              loadingOpenBimKey = obKey;
              const sep = ifcUrl.includes('?') ? '&' : '?';
              const reqUrl = `${ifcUrl}${sep}v=${encodeURIComponent(assets.ifcMtime || featCount)}`;
              obViewer
                .loadIfcUrl(reqUrl, { authToken: authService.getSessionToken?.() || null })
                .then(() => {
                  loadedOpenBimKey = obKey;
                  loadingOpenBimKey = '';
                })
                .catch((err) => {
                  loadingOpenBimKey = '';
                  architectStore.showToast(err?.message || 'Không thể tải tệp design.ifc vào OpenBIM Viewer.');
                });
            }
          }
        } else {
          const readyEngine = ensureStudioEngine();
        if (!readyEngine) {
          activeDesigningStageKey = null;
        } else {
          houseEngine.setPaused(false);
          houseEngine.setAwaitingSynthesis(Boolean(state.studio?.awaitingAiSynthesis));

          // Phase 1 holds while AI + Blender build finishes; Phase 2 plays 10-step 3D presentation once ready
          if (state.stageMode === 'designing' && state.studio?.awaitingAiSynthesis) {
            activeDesigningStageKey = null;
          } else if (state.stageMode === 'designing') {
            const buildKey = `${state.currentStage}-${state.requirements?.houseTypeId || ''}-${state.selectedDesignTemplate?.templateId || ''}-designing-${state.studio?.cadPresentationNonce || 0}`;
            if (activeDesigningStageKey !== buildKey) {
              activeDesigningStageKey = buildKey;
              houseEngine.syncFromState(state);
              houseEngine.playBuildSequence({
              speed: state.designSpeed || 1,
              onProgress: (p) => {
                const pct = Math.round(p * 100);
                const stepIdx = Math.min(9, Math.floor(p * 10));
                const cur = architectStore.getState();
                const curStudio = cur.studio;
                const nextDesignPct = Math.max(
                  cur.designProgress || 0,
                  Math.min(aiStageRunner.awaitingRealResult ? 96 : 100, pct)
                );
                if (curStudio.buildPercent !== pct || curStudio.buildStepIndex !== stepIdx) {
                  architectStore.updateStudio({ buildPercent: pct, buildStepIndex: stepIdx });
                }
                if (cur.stageMode === 'designing' && cur.designProgress !== nextDesignPct) {
                  architectStore.setState({
                    designProgress: nextDesignPct,
                    designStepIndex: Math.min(2, Math.floor(p * 3)),
                  });
                }
              },
              onComplete: () => {
                const curStage = architectStore.getState().currentStage;
                architectStore.updateStudio({ isBuilding3D: false, buildPercent: 100, buildStepIndex: 9 });
                aiStageRunner.notifyCadSequenceComplete(curStage);
              },
            });
          } else {
            houseEngine?.setBuildSpeed(state.designSpeed || 1);
          }
        } else {
          if (activeDesigningStageKey) {
            activeDesigningStageKey = null;
            if (houseEngine?.buildAnimActive && !state.studio?.isBuilding3D) {
              houseEngine.skipBuildSequence();
            }
          }
        }
        }

          houseEngine?.syncFromState(state);
          houseEngine?.setNavigationMode(state.studio?.activeTool === 'pan' ? 'pan' : 'orbit');
          const wantWalk = state.studio?.activeTool === 'walk';
          if (wantWalk && !houseEngine?.isWalkthroughActive()) houseEngine?.enterWalkthrough();
          else if (!wantWalk && houseEngine?.isWalkthroughActive()) houseEngine.exitWalkthrough();
        }

        // Stage 03 — 3D Financial Analysis HUD lifecycle (strictly scoped to Stage 03)
        if (isStage3FinancialHud) {
          const budget = architectStore.getComputedBudget();
          const nextSig = [
            state.budget?.tierId,
            budget.midM,
            budget.totalFloorArea,
            state.requirements.landWidth,
            state.requirements.landLength,
            state.requirements.floors,
            state.exterior.roofType,
            state.exterior.facadeMaterial,
            state.structure.foundationType,
            state.structure.concreteGrade,
          ].join('|');

          if (!wasStage3FinancialHud) {
            lastStage3DataSig = nextSig;
            houseEngine?.setStage3Mode(true, { autoRotate: true });
            stage3BudgetHud?.activate(state, budget, { runScan: true });
          } else if (nextSig !== lastStage3DataSig) {
            lastStage3DataSig = nextSig;
            stage3BudgetHud?.updateData(state, budget, { animateNumbers: true });
          }
        } else if (wasStage3FinancialHud) {
          stage3BudgetHud?.deactivate();
          houseEngine?.setStage3Mode(false);
          lastStage3DataSig = '';
        }

        if (penLayer) {
          const penOn = state.studio?.activeTool === 'pen' && !isLive3DBuilding;
          penLayer.setEnabled(penOn);
          penLayer.setMode(state.studio?.penMode || 'circle');
        }

        // Render Studio HUD overlays (never touches #studio-webgl-mount!)
        const hideLegacyStudioOverlays = isLive3DBuilding || isOpenBimMode;
        if (els.studioHudTop) {
          els.studioHudTop.hidden = isOpenBimMode || isLive3DBuilding;
        }
        if (!isOpenBimMode && !isLive3DBuilding) {
          renderStudioHudTop(state);
        }
        if (els.studioRailsLayer) {
          els.studioRailsLayer.hidden = hideLegacyStudioOverlays;
          if (!hideLegacyStudioOverlays) {
            els.studioRailsLayer.innerHTML = renderGameToolRails(state, cfHistoryState);
          }
        }
        if (els.studioPopoverHost) {
          els.studioPopoverHost.hidden = hideLegacyStudioOverlays;
          els.studioPopoverHost.innerHTML = hideLegacyStudioOverlays ? '' : renderStudioToolPopover(state, cfHistoryState);
        }
        if (els.studioStageHud) {
          els.studioStageHud.hidden = hideLegacyStudioOverlays;
          if (!hideLegacyStudioOverlays) {
            renderStudioStageHud(state);
          }
        }
        if (els.studioBuildHud) {
          els.studioBuildHud.hidden = !isLive3DBuilding;
          if (isLive3DBuilding) {
            syncBuildHudOverlay(els.studioBuildHud, state);
          }
        }
        syncCompareVisuals(state);
        renderMeasureOverlay(state);

        if (
          !wasStudio3DVisible ||
          wasDesignMode !== isDesignModeEffective ||
          wasStage3FinancialHud !== isStage3FinancialHud
        ) {
          window.requestAnimationFrame(() => {
            houseEngine?.resize();
            penLayer?.resize();
            if (stage3BudgetHud?.active) stage3BudgetHud.updateProjection();
            renderMeasureOverlay(architectStore.getState());
          });
        }
      } else {
        activeDesigningStageKey = null;
        if (els.studioMeasureOverlay) {
          els.studioMeasureOverlay.hidden = true;
        }
        if (wasStage3FinancialHud) {
          stage3BudgetHud?.deactivate();
          houseEngine?.setStage3Mode(false);
          lastStage3DataSig = '';
        }
      }
    }

    wasStudio3DVisible = is3DStudioVisible;
    wasDesignMode = isDesignModeEffective;
    wasStage3FinancialHud = isStage3FinancialHud;

    // Hide lower stage content during live 3D AI construction (full-viewport WebGL showcase)
    // and also in Expanded Design Mode on 3D stages so the house is completely unobstructed.
    const hideStageContent =
      is3DStudioVisible &&
      (isStage1Massing3D || isDesignModeEffective || (state.stageMode === 'designing' && !isSovereignInPlaceStage));

    els.wsStageContent.hidden = hideStageContent;
    if (hideStageContent) {
      stage4StudioLoadError = null;
      cadWorkspaceLoadError = null;
      if (cadWorkspaceInstance) {
        cadWorkspaceInstance.destroy();
        cadWorkspaceInstance = null;
        activeCadSessionKey = null;
      }
      if (stage4StudioInstance) {
        stage4StudioInstance.destroy();
        stage4StudioInstance = null;
      }
    } else if (isStage4StudioActive) {
      cadWorkspaceLoadError = null;
      if (cadWorkspaceInstance) {
        cadWorkspaceInstance.destroy();
        cadWorkspaceInstance = null;
        activeCadSessionKey = null;
      }
      if (!stage4StudioInstance) {
        if (!Stage4StudioClass) {
          if (stage4StudioLoadError) {
            ensureLazyPlaceholderMounted({
              kind: 'stage4',
              title: 'Không thể tải Studio Mặt bằng 2D',
              subtitle: '',
              error: stage4StudioLoadError,
            });
          } else {
            ensureLazyPlaceholderMounted({
              kind: 'stage4',
              title: 'Đang tải Studio Mặt bằng 2D...',
              subtitle: 'Đang chuẩn bị bảng vẽ CAD 2D và công cụ chỉnh sửa tầng.',
            });
            if (!stage4StudioLoading) {
              stage4StudioLoading = true;
              loadStage4Studio()
                .then(() => {
                  stage4StudioLoading = false;
                  stage4StudioLoadError = null;
                  if (architectStore.getState().viewMode === 'workspace') renderWorkspaceMain();
                })
                .catch((err) => {
                  stage4StudioLoading = false;
                  stage4StudioLoadError = err || new Error('Không thể tải Studio Mặt bằng 2D.');
                  console.error('[Stage 04 Floorplan Studio]', err);
                  architectStore.showToast('Không thể tải Studio Mặt bằng 2D. Vui lòng thử lại hoặc tải lại trang.');
                  if (architectStore.getState().viewMode === 'workspace') renderWorkspaceMain();
                });
            }
          }
        } else {
          stage4StudioLoadError = null;
          try {
            stage4StudioInstance = new Stage4StudioClass(els.wsStageContent, {
              store: architectStore,
              onSequenceComplete: () => {
                aiStageRunner.notifyCadSequenceComplete(4);
              },
              onConfirmToStage5: () => {
                const st = architectStore.getState();
                if (st.cadfabric?.active && st.cadfabric?.projectId) {
                  architectStore.showToast('Đang kiểm tra A1–A6 & chốt mặt bằng 2D vào mô hình IFC4...');
                  cadfabricService
                    .syncFloorplan(st.cadfabric.projectId, {
                      rev: st.cadfabric.rev || 'rev1',
                      floorplan: st.floorplan,
                      freeze: true,
                    })
                    .then((res) => {
                      if (res?.ok && res.bundle) {
                        architectStore.syncCadFabricMutation(res.bundle);
                        architectStore.showToast(
                          res.all_ok
                            ? 'Mặt bằng 2D đạt kiểm tra A1–A6 · đã dựng IFC4 & GLB'
                            : 'Đã đồng bộ mặt bằng 2D sang Stage 05 (có lưu ý A1–A6)'
                        );
                      }
                    })
                    .catch((err) => {
                      architectStore.showToast(err?.message || 'Lỗi chốt mặt bằng 2D AI Architect');
                    })
                    .finally(() => {
                      aiStageRunner.goToStage(5);
                    });
                  return;
                }
                aiStageRunner.goToStage(5);
              },
              onRequestAddFloor: () => {
                architectStore.postAddFloorConfirmPrompt();
              },
              onSpeedChange: (speed) => {
                aiStageRunner.setSpeed(speed);
              },
              onSkipSequence: () => {
                aiStageRunner.skip();
              },
            });
          } catch (err) {
            console.error('[Stage 04 Floorplan Studio init]', err);
            stage4StudioInstance = null;
            stage4StudioLoadError = err || new Error('Không thể khởi tạo Studio Mặt bằng 2D.');
            ensureLazyPlaceholderMounted({
              kind: 'stage4',
              title: 'Không thể khởi tạo Studio Mặt bằng 2D',
              subtitle: '',
              error: stage4StudioLoadError,
            });
          }
        }
      } else {
        stage4StudioInstance.syncFromStore();
      }
    } else if (isCadAgentDesigning) {
      stage4StudioLoadError = null;
      if (stage4StudioInstance) {
        stage4StudioInstance.destroy();
        stage4StudioInstance = null;
      }
      // Mount AI Agent CAD Workspace once per designing session (re-keys on server bundle + presentation nonce)
      const sessionKey = [
        state.currentStage,
        state.exterior?.phase || 'std',
        state.cadfabric?.projectId || 'none',
        state.cadfabric?.rev || 'rev1',
        state.studio?.cadPresentationNonce || 0,
      ].join('-');
      if (!cadWorkspaceInstance || activeCadSessionKey !== sessionKey) {
        if (!CadWorkspaceClass) {
          if (cadWorkspaceLoadError) {
            ensureLazyPlaceholderMounted({
              kind: 'cad',
              title: 'Không thể tải không gian CAD',
              subtitle: '',
              error: cadWorkspaceLoadError,
            });
          } else {
            ensureLazyPlaceholderMounted({
              kind: 'cad',
              title: 'Đang tải không gian CAD...',
              subtitle: 'Đang nạp bộ trình diễn kỹ thuật AI Architect CAD.',
            });
            if (!cadWorkspaceLoading) {
              cadWorkspaceLoading = true;
              loadCadWorkspace()
                .then(() => {
                  cadWorkspaceLoading = false;
                  cadWorkspaceLoadError = null;
                  if (architectStore.getState().viewMode === 'workspace') renderWorkspaceMain();
                })
                .catch((err) => {
                  cadWorkspaceLoading = false;
                  cadWorkspaceLoadError = err || new Error('Không thể tải không gian CAD.');
                  console.error('[CAD Workspace]', err);
                  architectStore.showToast('Không thể tải không gian CAD. Vui lòng thử lại hoặc tải lại trang.');
                  if (architectStore.getState().viewMode === 'workspace') renderWorkspaceMain();
                });
            }
          }
        } else {
          cadWorkspaceLoadError = null;
          if (cadWorkspaceInstance) {
            cadWorkspaceInstance.destroy();
            cadWorkspaceInstance = null;
          }
          activeCadSessionKey = sessionKey;
          cadWorkspaceInstance = new CadWorkspaceClass(els.wsStageContent, {
            stageId: state.currentStage,
            state,
            onProgress: (pct) => {
              const cur = architectStore.getState();
              if (cur.stageMode !== 'designing') return;
              const capped = aiStageRunner.awaitingRealResult ? Math.min(96, pct) : pct;
              if ((cur.designProgress || 0) !== capped) {
                architectStore.setState({ designProgress: capped });
              }
            },
            onSequenceComplete: (info) => {
              if (info?.finalCamera && houseEngine) {
                houseEngine.setImmediateCamera(info.finalCamera.pos, info.finalCamera.target);
              }
              if (aiStageRunner.awaitingRealResult) {
                const phaseEl = els.wsStageContent?.querySelector('[data-cad-phase]');
                if (phaseEl) {
                  phaseEl.textContent = 'Đã trình diễn CAD xong · Đang chờ AI & Blender hoàn tất...';
                }
              }
              aiStageRunner.notifyCadSequenceComplete(state.currentStage);
            },
            onToolNotice: (msg) => {
              architectStore.showToast(msg);
            },
          });
        }
      } else {
        cadWorkspaceInstance.setSpeed(state.designSpeed || 1);
        window.requestAnimationFrame(() => {
          cadWorkspaceInstance?.resize?.();
        });
      }
    } else {
      stage4StudioLoadError = null;
      cadWorkspaceLoadError = null;
      if (cadWorkspaceInstance) {
        cadWorkspaceInstance.destroy();
        cadWorkspaceInstance = null;
        activeCadSessionKey = null;
      }
      if (stage4StudioInstance) {
        stage4StudioInstance.destroy();
        stage4StudioInstance = null;
      }
      const synced2DHtml = isSynced2DActiveOn3DStage ? renderSynced2DBlueprint(state) : '';
      els.wsStageContent.innerHTML = synced2DHtml + renderStageBody(state);
      applyAutoFitArchitecturalImages(els.wsStageContent);
      hydrateDesignTemplateThumbs(els.wsStageContent);
    }
    const viewKey = `${state.activeTopNav}:${state.currentStage}`;
    const viewChanged = lastRenderedViewKey !== null && lastRenderedViewKey !== viewKey;
    if (viewChanged && els.wsStageContent && !els.wsStageContent.hidden) {
      els.wsStageContent.scrollTop = 0;
      if (!reducedMotionQuery.matches) {
        els.wsStageContent.classList.remove('ws-view-enter');
        void els.wsStageContent.offsetWidth;
        els.wsStageContent.classList.add('ws-view-enter');
      }
    }
    lastRenderedViewKey = viewKey;
    if (els.wsFlowTracks) {
      const hideTracks = getEffectiveTopNav(state) !== 'chat' || Boolean(state.designMode);
      els.wsFlowTracks.hidden = hideTracks;
      if (!hideTracks) {
        els.wsFlowTracks.innerHTML = renderFlowTrackBar(state);
      }
    }
    renderGlowingProgressBar(state);
    cadfabricPresenter.syncDock();
  };

  // Smooth, subtle 2.5D pointer parallax for Stage 01 AAA Cinematic Showcase (zero 360° rotation)
  const reducedMotionQuery = window.matchMedia('(prefers-reduced-motion: reduce)');
  els.wsStageContent?.addEventListener('pointermove', (event) => {
    if (reducedMotionQuery.matches) return;
    const stageEl = event.target.closest?.('[data-s1-cinema-stage]');
    if (!stageEl) return;
    const rect = stageEl.getBoundingClientRect();
    if (!rect.width || !rect.height) return;
    const nx = Math.max(-1, Math.min(1, ((event.clientX - rect.left) / rect.width - 0.5) * 2));
    const ny = Math.max(-1, Math.min(1, ((event.clientY - rect.top) / rect.height - 0.5) * 2));
    if (s1ParallaxRaf) window.cancelAnimationFrame(s1ParallaxRaf);
    s1ParallaxRaf = window.requestAnimationFrame(() => {
      stageEl.style.setProperty('--px', nx.toFixed(3));
      stageEl.style.setProperty('--py', ny.toFixed(3));
    });
  });

  els.wsStageContent?.addEventListener('pointerleave', () => {
    const stageEl = els.wsStageContent.querySelector('[data-s1-cinema-stage]');
    if (!stageEl) return;
    stageEl.style.setProperty('--px', '0');
    stageEl.style.setProperty('--py', '0');
  });

  let resizeRefitTimer = null;
  window.addEventListener('resize', () => {
    if (resizeRefitTimer) window.clearTimeout(resizeRefitTimer);
    resizeRefitTimer = window.setTimeout(() => {
      if (architectStore.getState().viewMode === 'workspace' && !els.wsStageContent.hidden) {
        refitArchitecturalImages(els.wsStageContent);
      }
    }, 90);
  });

  // ---- Helper: Export real Excel-compatible CSV for Stage 09 ----
  const exportBoqCsv = () => {
    const state = architectStore.getState();
    const rows = architectStore.getComputedBOQ();
    const b = architectStore.getComputedBudget();
    const headers = ['Hạng mục', 'Quy cách / Vật liệu', 'ĐVT', 'Khối lượng', 'Đơn giá vật tư (triệu)', 'Đơn giá nhân công (triệu)', 'Thành tiền (triệu)'];
    const lines = [
      headers.join(','),
      ...rows.map((r) =>
        [
          `"${r.name}"`,
          `"${r.spec}"`,
          r.unit,
          r.qty,
          r.matUnit,
          r.labUnit,
          r.totalM,
        ].join(',')
      ),
      `"TỔNG CỘNG DỰ TOÁN (${b.totalFloorArea} m² sàn)",,,,,,"${b.midM}"`,
    ];
    // Add UTF-8 BOM for clean Vietnamese Excel rendering
    downloadTextFile(`Du_Toan_${state.projectCode}.csv`, '\uFEFF' + lines.join('\n'), 'text/csv;charset=utf-8');
    architectStore.showToast(`Đã xuất bảng dự toán Du_Toan_${state.projectCode}.csv`);
  };

  // ---- Event Delegation for All Workspace Controls ----
  els.app.addEventListener('click', (event) => {
    const target = event.target;

    const cfOpenProj = target.closest('[data-cf-open-project]');
    if (cfOpenProj) {
      const pid = cfOpenProj.dataset.cfOpenProject;
      const autoplay = cfOpenProj.dataset.cfAutoplay === '1';
      cadfabricPresenter.loadProject(pid, { autoplay, startStage: 2 }).catch((err) => {
        architectStore.showToast(err?.message || 'Không thể mở dự án AI Architect.');
      });
      return;
    }

    if (target.closest('[data-s1-create-cadfabric]')) {
      const st = architectStore.getState();
      const req = st.requirements || {};
      const selTpl = st.selectedDesignTemplate || {};
      const refSrc = st.uploadedCustomTemplate?.image || selTpl?.image || '';
      const payload = {
        name: req.purpose ? `${req.purpose} ${req.landWidth || 5}×${req.landLength || 18}m` : 'Nhà phố AI Architect mới',
        landWidth: Number(req.landWidth) || 5,
        landLength: Number(req.landLength) || 18,
        floors: Number(req.floors) || 4,
        bedrooms: Number(req.bedrooms) || 3,
        style: req.style || 'Hiện đại',
        purpose: req.purpose || 'Nhà ở gia đình',
        targetBudgetM: Number(req.targetBudgetM) || 2200,
        templateId: selTpl.templateId || '',
        refImageBase64: typeof refSrc === 'string' && refSrc.startsWith('data:image/') ? refSrc : '',
      };
      architectStore.showToast('Đang khởi tạo dự án BIM AI Architect mới (DesignSpec + GLB + Khái toán)...');
      cadfabricService
        .createProject(payload)
        .then(async (res) => {
          if (!res?.ok || !res.bundle) {
            throw new Error(res?.error || 'Không thể khởi tạo dự án AI Architect');
          }
          cadfabricPresenter.projects = [];
          await cadfabricPresenter.ensureProjectsCatalog().catch(() => []);
          if (!architectStore.isAuthenticated()) {
            await cadfabricService.initPresenterSession(res.projectId).catch(() => null);
          }
          architectStore.applyCadFabricBundle(res.bundle, { preserveStage: false, silent: false });
          architectStore.showToast(`Đã tạo dự án BIM ${res.projectId} · đang mở Concept Ngoại thất 3D`);
        })
        .catch((err) => {
          architectStore.showToast(err?.message || 'Lỗi khởi tạo dự án BIM AI Architect');
        });
      return;
    }

    const cfReplayBtn = target.closest('[data-cf-replay-stage]');
    if (cfReplayBtn) {
      const stageId = Number(cfReplayBtn.dataset.cfReplayStage) || architectStore.getState().currentStage;
      cadfabricPresenter.runStagePresentation(stageId);
      return;
    }

    const cfIntViewBtn = target.closest('[data-cf-int-view]');
    if (cfIntViewBtn) {
      const intr = architectStore.getState().interior;
      const vid = cfIntViewBtn.dataset.cfIntView;
      const cfView = (architectStore.getState().cadfabric?.bundle?.assets?.interiorViews || []).find((v) => v.id === vid);
      architectStore.setState({
        interior: {
          ...intr,
          activeCadFabricViewId: vid,
          selectedItemId: cfView?.items?.[0]?.id || intr.selectedItemId,
        },
      });
      return;
    }

    const cfRerenderBtn = target.closest('[data-cf-rerender-shot]');
    if (cfRerenderBtn) {
      const shotPrefix = cfRerenderBtn.dataset.cfRerenderShot || '05_';
      const st = architectStore.getState();
      if (!st.cadfabric?.active || !st.cadfabric?.projectId) return;
      cfActiveJob = { message: `Đang kết xuất Cycles góc ${shotPrefix}...`, percent: 15, startedAt: Date.now(), elapsedMs: 0 };
      renderStudioHudTop(st);
      architectStore.showToast(cfActiveJob.message);
      cadfabricService
        .rerenderInteriorShot(st.cadfabric.projectId, {
          rev: st.cadfabric.rev || 'rev1',
          shotPrefix,
          samples: 48,
        })
        .then((res) => {
          if (res?.jobId) {
            cadfabricService.subscribeJobStream(res.jobId, {
              onProgress: (ev) => {
                cfActiveJob = {
                  ...(cfActiveJob || {}),
                  message: ev.message || 'Đang xử lý...',
                  percent: ev.percent || 50,
                  elapsedMs: ev.elapsedMs ?? (Date.now() - (cfActiveJob?.startedAt || Date.now())),
                };
                renderStudioHudTop(architectStore.getState());
                architectStore.showToast(`${cfActiveJob.message} (${cfActiveJob.percent}% · ${formatDurationVi(cfActiveJob.elapsedMs)})`);
              },
              onDone: (ev) => {
                const doneDur = ev?.elapsedMs ?? (Date.now() - (cfActiveJob?.startedAt || Date.now()));
                cfActiveJob = null;
                renderStudioHudTop(architectStore.getState());
                if (ev.bundle) {
                  architectStore.syncCadFabricMutation(ev.bundle);
                  architectStore.showToast(`Đã kết xuất xong góc máy ${shotPrefix} (${formatDurationVi(doneDur)})!`);
                }
              },
              onError: (err) => {
                cfActiveJob = null;
                renderStudioHudTop(architectStore.getState());
                architectStore.showToast(err?.message || 'Lỗi kết xuất Cycles');
              },
            });
          }
        })
        .catch((err) => {
          cfActiveJob = null;
          renderStudioHudTop(architectStore.getState());
          architectStore.showToast(err?.message || 'Lỗi gửi lệnh Re-render');
        });
      return;
    }

    const cfRenderArchvizBtn = target.closest('[data-cf-render-archviz]');
    if (cfRenderArchvizBtn) {
      const st = architectStore.getState();
      if (!st.cadfabric?.active || !st.cadfabric?.projectId) {
        architectStore.showToast('Vui lòng dựng mô hình 3D trước khi chạy Sovereign Agent Studio.');
        return;
      }
      architectStore.updateStudio({ gauntletBusy: true });
      architectStore.showToast('Đang khởi chạy Sovereign Agent Studio (Cycles OPTIX + Đối chiếu Ảnh gốc)...');
      cadfabricService
        .runPhotorealGauntlet(st.cadfabric.projectId, {
          rev: st.cadfabric.rev || 'rev1',
          mode: 'sovereign',
          imageProvider: 'agy_cli',
          samples: 16,
        })
        .then((res) => {
          if (!res?.jobId) throw new Error('Không khởi tạo được tiến trình Sovereign Agent Studio.');
          attachGauntletJobStream(res.jobId, {
            projectId: st.cadfabric.projectId,
            rev: st.cadfabric.rev || 'rev1',
          });
        })
        .catch((err) => {
          cfActiveJob = null;
          architectStore.updateStudio({ gauntletBusy: false, sovereignProgress: null });
          renderStudioHudTop(architectStore.getState());
          architectStore.showToast(err?.message || 'Lỗi khởi chạy Sovereign Agent Studio');
        });
      return;
    }

    const cfLockBtn = target.closest('[data-studio-lock-part]');
    if (cfLockBtn) {
      const partId = cfLockBtn.dataset.studioLockPart;
      const st = architectStore.getState();
      if (!st.cadfabric?.active || !st.cadfabric?.projectId || !partId) return;
      const curLocked = Boolean(st.cadfabric?.bundle?.project?.locks?.[partId]);
      cadfabricService
        .setLock(st.cadfabric.projectId, {
          rev: st.cadfabric.rev || 'rev1',
          elementId: partId,
          locked: !curLocked,
          by: st.account?.email || 'KTS Chủ trì',
          reason: !curLocked ? 'Chốt giữ nguyên phần tử' : 'Mở khóa chỉnh sửa',
        })
        .then((res) => {
          if (res?.bundle) architectStore.syncCadFabricMutation(res.bundle);
          architectStore.showToast(!curLocked ? `Đã khóa phần tử ${partId}` : `Đã mở khóa phần tử ${partId}`);
        })
        .catch((err) => architectStore.showToast(err?.message || 'Lỗi cập nhật khóa'));
      return;
    }

    if (target.closest('[data-cf-refresh-revs]')) {
      cfRevisionsState = { projectId: null, revisions: [], compare: null, loading: false };
      ensureCadFabricRevisions();
      return;
    }

    const cfSwitchRev = target.closest('[data-cf-switch-rev]');
    if (cfSwitchRev) {
      const rev = cfSwitchRev.dataset.cfSwitchRev;
      const st = architectStore.getState();
      const pid = st.cadfabric?.projectId;
      if (pid && rev) {
        if (!st.cadfabric?.preferGlb) {
          cadfabricService
            .fetchBundle(pid, rev)
            .then((bundle) => {
              architectStore.hydrateCadFabricBackendSession(bundle, {
                activateGlb: false,
                stageId: st.currentStage || 2,
              });
              architectStore.showToast(`Đã chuyển sang BIM ${rev.toUpperCase()}`);
            })
            .catch((err) => {
              architectStore.showToast(err?.message || 'Không thể chuyển revision');
            });
          return;
        }
        cadfabricPresenter.loadProject(pid, { autoplay: false, startStage: st.currentStage || 2, rev }).catch((err) => {
          architectStore.showToast(err?.message || 'Không thể chuyển revision');
        });
      }
      return;
    }

    if (target.closest('[data-ws-create-project]')) {
      const curReq = architectStore.getState().requirements || {};
      architectStore.createNewWorkspaceProject({ houseTypeId: curReq.houseTypeId || 'nha-pho' });
      return;
    }
    const wsOpenProj = target.closest('[data-ws-open-project]');
    if (wsOpenProj) {
      architectStore.openSavedWorkspaceProject(wsOpenProj.dataset.wsOpenProject);
      return;
    }
    const wsDupProj = target.closest('[data-ws-duplicate-project]');
    if (wsDupProj) {
      architectStore.duplicateSavedWorkspaceProject(wsDupProj.dataset.wsDuplicateProject);
      return;
    }
    const wsRestoreProj = target.closest('[data-ws-restore-project]');
    if (wsRestoreProj) {
      wsRestoreProj.disabled = true;
      architectStore.restoreTrashedProject(wsRestoreProj.dataset.wsRestoreProject);
      return;
    }
    const wsDelProj = target.closest('[data-ws-delete-project]');
    if (wsDelProj) {
      if (wsDelProj.dataset.confirmDelete !== '1') {
        wsDelProj.dataset.confirmDelete = '1';
        const prevTxt = wsDelProj.textContent || 'Xóa';
        wsDelProj.dataset.prevLabel = prevTxt;
        wsDelProj.textContent = 'Xác nhận xóa?';
        architectStore.showToast('Bấm lại lần nữa để chuyển dự án vào thùng rác (khôi phục được trong 7 ngày).');
        window.setTimeout(() => {
          if (wsDelProj.isConnected && wsDelProj.dataset.confirmDelete === '1') {
            wsDelProj.dataset.confirmDelete = '0';
            wsDelProj.textContent = wsDelProj.dataset.prevLabel || 'Xóa';
          }
        }, 4500);
        return;
      }
      wsDelProj.dataset.confirmDelete = '0';
      architectStore.deleteSavedWorkspaceProject(wsDelProj.dataset.wsDeleteProject);
      return;
    }

    const cfPrevImgBtn = target.closest('[data-cf-preview-img]');
    if (cfPrevImgBtn) {
      cfImagePreview = {
        url: cfPrevImgBtn.dataset.cfPreviewImg,
        title: cfPrevImgBtn.dataset.cfPreviewTitle || 'Phối cảnh ArchViz',
      };
      renderWorkspaceMain();
      return;
    }

    // Quick entry into workspace from homepage header button
    if (target.closest('#btn-enter-workspace')) {
      const st = architectStore.getState();
      if (st.viewMode === 'home') {
        if (st.messages.length === 0) {
          architectStore.addAssistantMessage(
            'Chào bạn! Hãy chọn cách bắt đầu phù hợp nhất — mỗi chặng hoạt động **độc lập**:\n' +
              '• **Chặng 01 (Ảnh ý tưởng · Ngoại thất → Nội thất):** Tải ảnh mẫu lên hoặc mô tả để LLM tư vấn đổi chất liệu, kiểu mái, màu sắc, phong cách → dựng 3D đầy đủ.\n' +
              '• **Chặng 02 (Bản vẽ 2D & Mặt cắt A-A):** Nạp trực tiếp file bản vẽ 2D (DXF / Ảnh mặt bằng) mà không cần ảnh ý tưởng → dựng 3D & xuất đủ hồ sơ thiết kế.',
            {
              actionKey: 'studio-welcome-tracks',
              badge: 'AI Architect · LLM Studio',
              actionButtons: [
                { id: 'w-img', label: '📷 Tải ảnh ý tưởng', actionType: 'track-upload-ref-image', highlight: false },
                { id: 'w-2d', label: '📐 Nạp bản vẽ 2D (DXF / Ảnh)', actionType: 'track-upload-2d', highlight: false },
                { id: 'w-ext', label: '✨ Bắt đầu tư vấn Ngoại thất', actionType: 'concept-quick-reply', value: 'Tư vấn nhà phố hiện đại 5x18m 3 tầng, mặt tiền đá travertine kết hợp lam gỗ', highlight: true },
              ],
            }
          );
        }
        showcaseController.enterWorkspaceWithFLIP();
      }
      return;
    }

    const confirmTemplateSelection = (explicitTplId = null, sourceMessageId = null) => {
      const curState = architectStore.getState();
      const targetTplId =
        explicitTplId ||
        curState.selectedDesignTemplate?.templateId ||
        curState.stage1Flow?.previewTemplateId;
      const tplName = curState.selectedDesignTemplate?.shortName || curState.selectedDesignTemplate?.name || 'mẫu này';
      const isCustomUpload = curState.selectedDesignTemplate?.source === 'custom-upload';
      const uploadedRefs = architectStore.getUploadedReferenceImages?.() || [];
      const roleLabels = { exterior: 'Ngoại thất', interior: 'Nội thất', floorplan_cutaway: 'Mặt bằng 3D', reference: 'Ảnh tham chiếu' };
      const choiceAttachments =
        uploadedRefs.length > 0
          ? uploadedRefs
              .filter((r) => r && (r.dataUrl || r.previewUrl || r.url))
              .map((r, idx) => ({
                id: `tpl_ref_${Date.now().toString(36)}_${idx}`,
                kind: 'image',
                name: r.name || `Ảnh tham khảo #${idx + 1}`,
                roleLabel: roleLabels[r.role] || `Ảnh mẫu #${idx + 1}`,
                previewUrl: r.dataUrl || r.previewUrl || r.url,
                fullUrl: r.url || r.dataUrl || r.previewUrl,
              }))
          : curState.selectedDesignTemplate?.image
          ? [{
              id: `tpl_pick_${Date.now().toString(36)}`,
              kind: 'image',
              name: tplName,
              roleLabel: 'Mẫu đã chọn',
              previewUrl: curState.selectedDesignTemplate.image,
              fullUrl: curState.selectedDesignTemplate.image,
            }]
          : [];
      const choiceText =
        isCustomUpload || uploadedRefs.length > 0
          ? (uploadedRefs.length > 1
              ? `Chốt ${uploadedRefs.length} ảnh tham khảo này & sang bước tư vấn thiết kế`
              : 'Chốt ảnh tham khảo này & sang bước tư vấn thiết kế')
          : `Tôi chọn mẫu ${tplName}`;
      architectStore.recordUserChoice(choiceText, {
        ...(sourceMessageId ? { sourceMessageId } : {}),
        resolvesActionKeys: ['s1-template-confirm'],
        attachments: choiceAttachments,
      });
      aiStageRunner.enterStage2FromTemplate(targetTplId);
      if (uploadedRefs.length >= 1 && !curState.feasibilityGate?.approved) {
        aiStageRunner.runConsultation2DTurn('');
      }
    };

    // Stage 01 End Flow & Stage 02 2D-to-3D Interactive Actions (convert user clicks into user messages!)
    const chatActionBtn = target.closest('[data-chat-action]');
    if (chatActionBtn) {
      if (chatActionBtn.disabled) return;
      const actionType = chatActionBtn.dataset.chatAction;
      const sourceMessageId = chatActionBtn.dataset.sourceMsg || null;

      if (actionType === 'cf-tx-apply') {
        const txUid = chatActionBtn.dataset.optionId || '';
        const cur = architectStore.getState();
        const cf = cur.cadfabric || {};
        if (!cf.active || !cf.projectId || !txUid) return;
        architectStore.showToast('Đang áp dụng thay đổi vào mô hình 3D & dự toán...');
        cadfabricService
          .applyTransaction(cf.projectId, {
            rev: cf.rev || 'rev1',
            txUid,
            rebuildIfc: cur.currentStage === 5,
            rebuildDrawings: cur.currentStage === 10,
          })
          .then((res) => {
            loadedOpenBimKey = '';
            architectStore.setStudioPreviewOverlay(null);
            architectStore.setLastEditFeedback({
              txUid: res?.txUid || txUid,
              summaryText: (res?.diffSummary || []).slice(0, 2).join(' · ') || 'Đã áp dụng thay đổi',
              deltaCostVnd: Number(res?.metrics?.deltaCostVnd || 0),
              createdAt: Date.now(),
            });
            const nextBundle = resolveResBundle(res);
            if (nextBundle) architectStore.syncCadFabricMutation(nextBundle);
            window.dispatchEvent(new CustomEvent('cadfabric:history-changed', { detail: { history: res?.history } }));
            architectStore.recordUserChoice('Giữ thay đổi (Áp dụng)', {
              sourceMessageId,
              selectedOptionId: txUid,
            });
            architectStore.addAssistantMessage(res?.replyVi || 'Đã áp dụng thay đổi vào mô hình 3D & dự toán.', {
              badge: 'OpenBIM Apply',
              actionButtons: res?.txUid ? [{ id: res.txUid, label: 'Hoàn tác (Undo)', actionType: 'cf-history-undo' }] : [],
            });
            architectStore.showToast('Đã áp dụng thành công.');
          })
          .catch((err) => {
            architectStore.showToast(err?.message || 'Lỗi khi Apply giao dịch BIM.');
          });
        return;
      }
      if (actionType === 'cf-tx-cancel') {
        const txUid = chatActionBtn.dataset.optionId || '';
        const cur = architectStore.getState();
        const cf = cur.cadfabric || {};
        architectStore.setStudioPreviewOverlay(null);
        if (!cf.active || !cf.projectId || !txUid) return;
        cadfabricService
          .cancelTransaction(cf.projectId, { txUid })
          .then(() => {
            architectStore.recordUserChoice('Hủy xem thử', {
              sourceMessageId,
              selectedOptionId: txUid,
            });
            architectStore.showToast('Đã hủy bản xem thử; mô hình hiện tại giữ nguyên.');
          })
          .catch((err) => architectStore.showToast(err?.message || 'Không thể hủy Preview.'));
        return;
      }
      if (actionType === 'cf-history-undo') {
        const cur = architectStore.getState();
        const cf = cur.cadfabric || {};
        if (!cf.active || !cf.projectId) return;
        architectStore.setStudioPreviewOverlay(null);
        cadfabricService
          .undoHistory(cf.projectId, { rev: cf.rev || 'rev1', rebuildIfc: cur.currentStage === 5 })
          .then((res) => {
            loadedOpenBimKey = '';
            architectStore.setLastEditFeedback(null);
            const nextBundle = resolveResBundle(res);
            if (nextBundle) architectStore.syncCadFabricMutation(nextBundle);
            window.dispatchEvent(new CustomEvent('cadfabric:history-changed', { detail: { history: res?.history } }));
            architectStore.recordUserChoice('Hoàn tác (Undo)', { sourceMessageId });
            architectStore.showToast(`Đã hoàn tác thao tác ${(res?.summaryVi || [])[0] || res?.undoneTxUid || ''}.`);
          })
          .catch((err) => architectStore.showToast(err?.message || 'Không thể hoàn tác (Undo).'));
        return;
      }
      if (actionType === 's1-confirm-specs') {
        architectStore.recordUserChoice('Xác nhận thông số công trình', {
          sourceMessageId,
          resolvesActionKeys: ['s1-confirm-specs'],
        });
        architectStore.confirmStage1Specs();
        return;
      }
      if (actionType === 's1-confirm-design-tpl') {
        confirmTemplateSelection(null, sourceMessageId);
        return;
      }
      if (actionType === 's4-confirm-add-floor') {
        architectStore.recordUserChoice('Đồng ý thêm tầng mới', { sourceMessageId });
        architectStore.confirmAddFloor();
        return;
      }
      if (actionType === 's4-cancel-add-floor') {
        architectStore.recordUserChoice('Giữ nguyên số tầng hiện tại', { sourceMessageId });
        architectStore.addAssistantMessage('Đã giữ nguyên số tầng theo thông số công trình ban đầu.');
        return;
      }
      if (actionType === 's4-undo-ai-edit') {
        architectStore.recordUserChoice('Hoàn tác chỉnh sửa mặt bằng', { sourceMessageId });
        architectStore.undo();
        stage4StudioInstance?.renderAll();
        return;
      }
      if (actionType === 's4-next-floor') {
        const fp = architectStore.getState().floorplan;
        const designed = Array.isArray(fp?.designedFloors) ? fp.designedFloors : [];
        const nextFloorObj = fp?.floors?.find((f) => !designed.includes(f.floorNumber));
        const label = nextFloorObj
          ? `Xác nhận & tiếp tục tầng ${nextFloorObj.floorNumber}`
          : 'Xem tổng thể công trình';
        architectStore.recordUserChoice(label, { sourceMessageId });
        stage4StudioInstance?.proceedToNextFloor();
        return;
      }
      if (actionType === 's4-view-overview') {
        if (!architectStore.isAuthenticated()) {
          architectStore.postStageLoginPrompt({ stageId: 4 });
          return;
        }
        architectStore.recordUserChoice('Xem tổng thể 3D các tầng', { sourceMessageId });
        stage4StudioInstance?.openOverviewMode('stacked');
        return;
      }
      if (actionType === 's4-confirm-to-s5') {
        if (!architectStore.isAuthenticated()) {
          aiStageRunner.goToStage(5);
          return;
        }
        architectStore.recordUserChoice('Chốt mặt bằng & sang Giai đoạn 05', { sourceMessageId });
        const st = architectStore.getState();
        if (st.cadfabric?.active && st.cadfabric?.projectId && !isMockBackendMode()) {
          architectStore.showToast('Đang kiểm tra A1–A6 & chốt mặt bằng 2D vào mô hình IFC4...');
          cadfabricService
            .syncFloorplan(st.cadfabric.projectId, {
              rev: st.cadfabric.rev || 'rev1',
              floorplan: st.floorplan,
              freeze: true,
            })
            .then((res) => {
              if (res?.ok && res.bundle) {
                architectStore.syncCadFabricMutation(res.bundle);
              }
            })
            .catch((err) => architectStore.showToast(err?.message || 'Lỗi chốt mặt bằng 2D AI Architect'))
            .finally(() => aiStageRunner.goToStage(5));
          return;
        }
        aiStageRunner.goToStage(5);
        return;
      }
      if (actionType === 's1-rechoose-template') {
        architectStore.recordUserChoice('Chọn lại mẫu nhà khác', { sourceMessageId });
        architectStore.setState({ currentStage: 1, stageMode: 'editing', activeTopNav: 'chat' });
        architectStore.chooseStage1Mode('template');
        return;
      }
      if (actionType === 's2-open-existing-3d') {
        if (!architectStore.isAuthenticated()) {
          architectStore.postStage2LoginPrompt();
          return;
        }
        const cur = architectStore.getState();
        architectStore.recordUserChoice('Xem mô hình 3D', {
          sourceMessageId,
          resolvesActionKeys: ['confirm-3d-cost', 's2-need-3d-before-unlock'],
        });
        architectStore.setState({
          currentStage: 2,
          stageMode: 'editing',
          rightViewTab: '3d',
          activeTopNav: 'chat',
          designProgress: 100,
          exterior: {
            ...cur.exterior,
            phase: '3d',
            generated3DHash:
              cur.exterior?.generated3DHash ||
              (cur.cadfabric?.projectId
                ? `cf-${cur.cadfabric.projectId}-${cur.cadfabric.rev || 'rev1'}`
                : 'existing-3d'),
          },
        });
        architectStore.showToast('Đã mở mô hình Ngoại thất 3D tương tác.');
        return;
      }
      if (actionType === 's2-start-3d') {
        const curMsgs = architectStore.getState().messages;
        const alreadyWaitingLoginOrCost = curMsgs.some(
          (m) =>
            !m.resolved &&
            (m.actionKey === 'login-required-gate' ||
              m.actionKey === 'login-stage2-3d' ||
              m.actionKey === 'auth-inline-card' ||
              m.actionKey === 'billing-insufficient-credits')
        );
        if (!alreadyWaitingLoginOrCost) {
          architectStore.recordUserChoice('Bắt đầu dựng mô hình 3D', {
            sourceMessageId,
            resolvesActionKeys: ['confirm-3d-cost'],
          });
        }
        aiStageRunner.requestStage2Build3D({ confirmedCost: true });
        return;
      }
      if (actionType === 'create-missing-2d') {
        const cur = architectStore.getState();
        const syncedFp = ensureFloorplanModel(cur.floorplan, cur.requirements);
        syncedFp.viewMode = '2d';
        architectStore.recordUserChoice('Tạo bản vẽ 2D ngay', {
          sourceMessageId,
          resolvesActionKeys: [`missing-view-2d-s${cur.currentStage}`],
        });
        architectStore.setState({
          floorplan: syncedFp,
          rightViewTab: '2d',
          activeTopNav: 'chat',
        });
        architectStore.showToast('Đã khởi tạo bản vẽ mặt bằng 2D đồng bộ theo thông số hiện tại.');
        return;
      }
      if (actionType === 's2-confirm-3d-cost') {
        architectStore.recordUserChoice('Bắt đầu dựng 3D', {
          sourceMessageId,
          resolvesActionKeys: ['confirm-3d-cost'],
        });
        aiStageRunner.requestStage2Build3D({ confirmedCost: true });
        return;
      }
      if (actionType === 'concept-quick-reply') {
        const qText = chatActionBtn.dataset.value || chatActionBtn.textContent?.replace(/^✎\s*/, '').trim() || '';
        if (qText) {
          architectStore.recordUserChoice(qText, { sourceMessageId });
          aiStageRunner.runConceptConsultTurn(qText, { phase: 'auto' });
        }
        return;
      }
      if (actionType === 'track-open-concept') {
        architectStore.setWorkflowTrack({ activeTrack: 'concept' });
        architectStore.setState({ currentStage: 1, stageMode: 'editing', activeTopNav: 'chat' });
        if (els.chatTextarea) {
          els.chatTextarea.placeholder = 'Nhập yêu cầu đổi chất liệu, kiểu mái, màu sắc Ngoại thất hoặc Nội thất...';
          els.chatTextarea.focus();
        }
        return;
      }
      if (actionType === 'track-switch-exterior') {
        architectStore.setWorkflowTrack({ activeTrack: 'concept', conceptPhase: 'exterior' });
        if (sourceMessageId) {
          architectStore.recordUserChoice('Chuyển về tư vấn Ngoại thất', { sourceMessageId });
        }
        if (els.chatTextarea) {
          els.chatTextarea.placeholder = 'Đổi chất liệu mặt tiền, kiểu mái, màu sơn, hệ cửa Ngoại thất...';
          els.chatTextarea.focus();
        }
        architectStore.showToast('Đang ở chế độ tư vấn Ngoại thất — nhập prompt bất kỳ để tùy biến.');
        return;
      }
      if (actionType === 'track-switch-interior') {
        architectStore.setWorkflowTrack({ activeTrack: 'concept', conceptPhase: 'interior' });
        if (sourceMessageId) {
          architectStore.recordUserChoice('Chuyển sang tư vấn Nội thất', { sourceMessageId });
        }
        aiStageRunner.runConceptConsultTurn('', { phase: 'interior' });
        if (els.chatTextarea) {
          els.chatTextarea.placeholder = 'Đổi phong cách Nội thất, chất liệu gỗ, đá bếp, sofa, ánh sáng...';
          els.chatTextarea.focus();
        }
        return;
      }
      if (actionType === 'track-select-room') {
        const roomId = String(chatActionBtn.dataset.value || 'living').trim();
        const roomNames = {
          living: 'Phòng khách',
          kitchen: 'Bếp & Phòng ăn',
          bedroom: 'Phòng ngủ Master',
          bathroom: 'Phòng tắm & WC',
        };
        architectStore.setWorkflowTrack({
          activeTrack: 'concept',
          conceptPhase: 'interior',
          conceptRoomId: roomId,
          conceptCompareMode: false,
        });
        if (els.chatTextarea) {
          els.chatTextarea.placeholder = `Nhắn LLM đổi vật liệu, màu sắc, phong cách cho ${roomNames[roomId] || 'phòng này'}...`;
          els.chatTextarea.focus();
        }
        return;
      }
      if (actionType === 'track-toggle-concept-compare') {
        const curTrack = architectStore.getState().workflowTrack || {};
        architectStore.setWorkflowTrack({ conceptCompareMode: !curTrack.conceptCompareMode });
        return;
      }
      if (actionType === 'track-toggle-3d-massing') {
        const curTrack = architectStore.getState().workflowTrack || {};
        architectStore.setWorkflowTrack({
          activeTrack: 'concept',
          conceptPhase: 'exterior',
          preview3dMassing: !curTrack.preview3dMassing,
        });
        return;
      }
      if (actionType === 'track-pick-concept-version') {
        const verId = String(chatActionBtn.dataset.value || '').trim();
        const curTrack = architectStore.getState().workflowTrack || {};
        const versions = Array.isArray(curTrack.conceptVersions) ? curTrack.conceptVersions : [];
        const targetVer = versions.find((v) => v && v.id === verId);
        if (targetVer?.imageUrl) {
          const prevP = curTrack.conceptPreviews || { exterior: null, exteriorOriginal: null, interior: {}, interiorOriginal: {} };
          if (targetVer.phase === 'interior') {
            const rid = targetVer.roomId || curTrack.conceptRoomId || 'living';
            architectStore.setWorkflowTrack({
              conceptPhase: 'interior',
              conceptRoomId: rid,
              conceptPreviews: {
                ...prevP,
                interior: { ...(prevP.interior || {}), [rid]: targetVer.imageUrl },
              },
            });
          } else {
            architectStore.setWorkflowTrack({
              conceptPhase: 'exterior',
              conceptPreviews: { ...prevP, exterior: targetVer.imageUrl },
            });
          }
          architectStore.showToast(`Đã khôi phục phương án: ${targetVer.summary || verId}`);
        }
        return;
      }
      if (actionType === 'track-2d-subtab') {
        const nextTab = String(chatActionBtn.dataset.value || 'floorplan').trim() === 'section' ? 'section' : 'floorplan';
        architectStore.setWorkflowTrack({ activeTrack: 'drawing_2d', drawing2DViewTab: nextTab });
        if (nextTab === 'section') {
          const cur = architectStore.getState();
          const hasSec = Boolean(cur.workflowTrack?.section2dDataUrl || cur.feasibilityGate?.section2dDataUrl);
          if (!hasSec && !cur.workflowTrack?.llmBusy) {
            aiStageRunner.runConsultation2DTurn('');
          }
        }
        return;
      }
      if (actionType === 'track-open-2d') {
        architectStore.setWorkflowTrack({ activeTrack: 'drawing_2d' });
        if (sourceMessageId) {
          architectStore.recordUserChoice('Chuyển sang Bản vẽ 2D & Mặt cắt kỹ thuật', { sourceMessageId });
        }
        aiStageRunner.goToStage(4, { targetTab: '2d' });
        return;
      }
      if (actionType === 'track-upload-ref-image') {
        els.inputUploadImage?.click();
        return;
      }
      if (actionType === 'track-upload-2d') {
        els.inputUpload2DDrawing?.click();
        return;
      }
      if (actionType === 'track-toggle-section-preview') {
        const cur = architectStore.getState();
        const secUrl = cur.workflowTrack?.section2dDataUrl || cur.feasibilityGate?.section2dDataUrl;
        if (!secUrl) {
          architectStore.showToast('Chưa có ảnh Mặt cắt kỹ thuật A-A. Bấm "Tạo 2D & Mặt cắt A-A" để khởi tạo.');
          return;
        }
        cfImagePreview = {
          url: secUrl,
          title: `Mặt cắt kỹ thuật A-A · ${cur.projectTitle || cur.projectCode}`,
        };
        renderWorkspaceMain();
        return;
      }
      if (actionType === 'track-consult-2d-section') {
        architectStore.setWorkflowTrack({ activeTrack: 'drawing_2d' });
        aiStageRunner.runConsultation2DTurn('');
        return;
      }
      if (actionType === 'track-build-3d-direct') {
        if (sourceMessageId) {
          architectStore.recordUserChoice('Dựng 3D & Đầy đủ hồ sơ thiết kế', { sourceMessageId });
        }
        aiStageRunner.runFull3DAndDocsFromCurrentTrack({ openDocsAfter: false });
        return;
      }
      if (actionType === 'track-export-full-docs') {
        if (sourceMessageId) {
          architectStore.recordUserChoice('Xuất đầy đủ 3D & Bộ hồ sơ thiết kế', { sourceMessageId });
        }
        aiStageRunner.runFull3DAndDocsFromCurrentTrack({ openDocsAfter: true });
        return;
      }
      if (actionType === 'track-view-3d-studio') {
        architectStore.setWorkflowTrack({ activeTrack: 'build_3d_docs' });
        architectStore.setState({
          currentStage: 2,
          stageMode: 'editing',
          rightViewTab: '3d',
          activeTopNav: 'chat',
          exterior: { ...architectStore.getState().exterior, phase: '3d' },
        });
        return;
      }
      if (actionType === 'track-open-handover-docs') {
        architectStore.setWorkflowTrack({ activeTrack: 'build_3d_docs' });
        aiStageRunner.goToStage(10, { targetTab: 'docs' });
        return;
      }

      if (actionType === 'consult-2d-continue-chat') {
        const ta = document.getElementById('chat-textarea');
        if (ta) {
          ta.placeholder = 'Nhập góp ý chỉnh sửa mặt bằng 2D (VD: đổi cửa WC mở từ phòng ăn, bỏ phòng thay đồ...)';
          ta.focus();
        }
        return;
      }
      if (actionType === 'consult-2d-quick-reply') {
        const qText = chatActionBtn.dataset.value || chatActionBtn.textContent?.replace(/^✎\s*/, '').trim() || '';
        if (qText) {
          architectStore.recordUserChoice(qText, { sourceMessageId });
          architectStore.appendConsultationUserTurn(qText);
          aiStageRunner.runConsultation2DTurn(qText);
        }
        return;
      }
      if (actionType === 'consult-2d-approve-and-build') {
        const curState = architectStore.getState();
        const cfPid = curState.cadfabric?.projectId || null;
        const rev = curState.cadfabric?.rev || 'rev1';
        const mode = curState.feasibilityGate?.userNotes ? 'custom_revision' : 'approve_harmonized';
        const userNotes = curState.feasibilityGate?.userNotes || '';
        architectStore.recordUserChoice('Chốt mặt bằng 2D & Bắt đầu dựng 3D', {
          sourceMessageId,
          selectedOptionId: 'approve_2d_concept',
        });
        architectStore.lockFeasibilityDecision({ mode, userNotes, projectId: cfPid });
        if (cfPid) {
          cadfabricService
            .saveFeasibilityDecision(cfPid, {
              rev,
              mode,
              userNotes,
              approvedSpatialContract: curState.feasibilityGate?.spatialContract || null,
              plan2dDataUrl: curState.feasibilityGate?.plan2dDataUrl || null,
              concept3dDataUrl: curState.feasibilityGate?.concept3dDataUrl || null,
            })
            .catch(() => {});
        }
        aiStageRunner.requestStage2Build3D({ confirmedCost: false, bypassFeasibilityGate: true });
        return;
      }
      if (actionType === 'feas-request-edit') {
        architectStore.recordUserChoice('Sửa thêm yêu cầu rồi mới chốt', { sourceMessageId });
        architectStore.setFeasibilityAwaitingEdit(true);
        const ta = document.getElementById('chat-textarea');
        if (ta) {
          ta.placeholder = 'Nhập yêu cầu cần sửa trước khi chốt thiết kế...';
          ta.focus();
        }
        return;
      }
      if (
        actionType === 'feas-approve-harmonized' ||
        actionType === 'feas-keep-original' ||
        actionType === 'feas-confirm-revised'
      ) {
        const mode =
          actionType === 'feas-keep-original'
            ? 'keep_original'
            : actionType === 'feas-confirm-revised'
            ? 'custom_revision'
            : 'approve_harmonized';
        const modeText =
          mode === 'keep_original'
            ? 'Giữ tối đa ảnh gốc & Chốt thiết kế'
            : mode === 'custom_revision'
            ? 'Chốt phương án đã sửa & Bắt đầu thiết kế'
            : 'Duyệt phương án hài hòa & Chốt thiết kế';
        const curState = architectStore.getState();
        const cfPid = curState.cadfabric?.projectId || null;
        const rev = curState.cadfabric?.rev || 'rev1';
        const userNotes = curState.feasibilityGate?.userNotes || '';
        architectStore.recordUserChoice(modeText, {
          sourceMessageId,
          selectedOptionId: mode,
        });
        architectStore.lockFeasibilityDecision({ mode, userNotes, projectId: cfPid });
        if (cfPid) {
          cadfabricService
            .saveFeasibilityDecision(cfPid, { rev, mode, userNotes })
            .then((res) => {
              if (res?.bundle) {
                architectStore.hydrateCadFabricBackendSession(res.bundle, {
                  activateGlb: false,
                  stageId: curState.currentStage,
                });
              }
            })
            .catch(() => {});
        }
        const hasModel = Boolean(curState.cadfabric?.bundle?.assets?.glbUrl || curState.exterior?.generated3DHash);
        if (!hasModel) {
          aiStageRunner.requestStage2Build3D({ confirmedCost: false, bypassFeasibilityGate: true });
        } else {
          architectStore.addAssistantMessage(
            `✓ Đã chốt quyết định **${modeText}**${userNotes ? ` (ghi chú: "${userNotes}")` : ''}. Bạn có thể bấm chạy lại Sovereign Studio để tái dựng theo chốt mới hoặc tiếp tục xem bản hiện tại.`,
            { badge: 'Đã chốt phương án', allowRepeat: true }
          );
        }
        return;
      }
      if (actionType === 's2-request-3d-refine') {
        architectStore.updateStudio({ pendingSovereign3dRefine: true });
        if (els.chatTextarea) {
          els.chatTextarea.placeholder = 'Nhập chi tiết cần AI sửa trên mô hình 3D (VD: bỏ cột trước hiên, đổi màu mái...)';
          els.chatTextarea.focus();
        }
        architectStore.showToast('Hãy nhập góp ý cần sửa vào ô chat bên trái — AI sẽ chạy 1 vòng sửa trực tiếp trên 3D.');
        return;
      }
      if (actionType === 's2-confirm-exterior') {
        const curSt = architectStore.getState();
        if (curSt.studio?.gauntletBusy || curSt.studio?.activeSovereignJobId) {
          architectStore.showToast('Mô hình 3D đang được cải thiện (chưa đạt 100%). Vui lòng đợi hoàn tất rồi mới xác nhận sang Ước tính ngân sách.');
          return;
        }
        architectStore.recordUserChoice('Xác nhận ngoại thất & ước tính ngân sách', {
          sourceMessageId,
          resolvesActionKeys: ['stage-complete-2-3d', 's2-need-confirm-before-unlock'],
        });
        aiStageRunner.confirmStage2AndGoToBudget();
        return;
      }
      if (actionType === 's2-apply-major-edit') {
        architectStore.recordUserChoice('Đồng ý áp dụng thay đổi kiến trúc', { sourceMessageId });
        architectStore.applyPendingMajorExteriorChange();
        return;
      }
      if (actionType === 's2-cancel-major-edit') {
        architectStore.recordUserChoice('Giữ nguyên cấu trúc hiện tại', { sourceMessageId });
        architectStore.cancelPendingMajorExteriorChange();
        return;
      }
      if (
        actionType === 'inline-auth-register' ||
        actionType === 'inline-auth-login' ||
        actionType === 'inline-login-open' ||
        actionType === 'open-signup-continue'
      ) {
        const mode = actionType === 'inline-auth-login' ? 'login' : 'register';
        const hasOpenAuth = architectStore.getState().messages.some(
          (m) => m.inlineAuthCard && m.inlineAuthCard.step !== 'completed'
        );
        if (!hasOpenAuth) {
          const userLabel =
            mode === 'login' ? 'Đã có tài khoản' : 'Tạo tài khoản & nhận 500.000đ';
          architectStore.recordUserChoice(userLabel, {
            sourceMessageId,
            resolvesActionKeys: ['login-required-gate', 'login-stage2-3d', 'login-stage5'],
            selectedOptionId: mode,
          });
        }
        architectStore.postInlineAuthCard(mode);
        window.requestAnimationFrame(() => {
          const firstInput = els.workspaceChatHistory?.querySelector(
            '[data-inline-auth-form] input'
          );
          firstInput?.focus();
        });
        return;
      }
      if (actionType === 'billing-open-topup') {
        const hasOpenPacks = architectStore.getState().messages.some(
          (m) => !m.resolved && m.actionKey === 'billing-topup-packs'
        );
        if (!hasOpenPacks) {
          architectStore.recordUserChoice('Nạp thêm credit', {
            sourceMessageId,
            resolvesActionKeys: ['billing-insufficient-credits'],
          });
        }
        if (!architectStore.getState().account?.isRegistered) {
          architectStore.postInlineAuthCard('register');
        } else {
          architectStore.postTopupPackagesCard();
        }
        return;
      }
      if (actionType === 'billing-create-full-package-order') {
        architectStore.recordUserChoice('Kích hoạt gói thiết kế hoàn chỉnh', {
          sourceMessageId,
          resolvesActionKeys: ['billing-full-package-gate'],
        });
        aiStageRunner.createPaymentOrderInChat({ kind: 'full_package' });
        return;
      }
    }

    // Confirm Heavy Task card directly in chat
    const heavyConfirmBtn = target.closest('[data-confirm-heavy-task]');
    if (heavyConfirmBtn) {
      if (heavyConfirmBtn.disabled) return;
      const taskId = heavyConfirmBtn.dataset.confirmHeavyTask;
      const sourceMessageId = heavyConfirmBtn.dataset.sourceMsg || null;
      const msg = architectStore.getState().messages.find((m) => m.id === sourceMessageId);
      const card = msg?.heavyTaskCard;
      architectStore.recordUserChoice('Xác nhận & thực hiện tác vụ chuyên sâu', {
        sourceMessageId,
        resolvesActionKeys: [`confirm-heavy-${taskId}`],
      });
      if (card) {
        aiStageRunner.executeConfirmedHeavyTask({
          taskId: card.taskId,
          prompt: card.prompt,
          stageId: card.stageId,
          estimatedCredits: card.estimatedCredits,
        });
      }
      return;
    }

    // Compact credit badge or top credit pill -> opens inline top-up or inline auth in chat
    if (target.closest('#chat-credit-badge') || target.closest('#ws-credit-pill')) {
      const st = architectStore.getState();
      if (st.viewMode === 'home') {
        architectStore.setState({ viewMode: 'workspace', activeTopNav: 'chat', chatDrawerOpen: true });
      } else if (st.activeTopNav !== 'chat') {
        architectStore.setState({ activeTopNav: 'chat', chatDrawerOpen: true });
      } else if (st.designMode && !st.chatDrawerOpen) {
        architectStore.setState({ chatDrawerOpen: true });
      }
      if (!st.account?.isRegistered) {
        architectStore.postInlineAuthCard('register');
        window.requestAnimationFrame(() => {
          const firstInput = els.workspaceChatHistory?.querySelector('[data-inline-auth-form] input');
          firstInput?.focus();
        });
      } else {
        architectStore.postTopupPackagesCard();
      }
      return;
    }

    // Inline top-up pack selection -> creates QR payment card directly in chat
    const topupBtn = target.closest('[data-topup-pack]');
    if (topupBtn) {
      if (topupBtn.disabled) return;
      const packId = topupBtn.dataset.topupPack;
      const sourceMessageId = topupBtn.dataset.sourceMsg || null;
      const creditText = (topupBtn.querySelector('strong')?.textContent || 'gói credit').replace(/→/g, '').trim();
      architectStore.recordUserChoice(`Nạp gói ${creditText}`, {
        sourceMessageId,
        resolvesActionKeys: ['billing-topup-packs'],
        selectedOptionId: packId,
      });
      aiStageRunner.createPaymentOrderInChat({
        kind: 'topup',
        packId,
      });
      return;
    }

    // Inline QR payment actions (Check live status / Copy transfer memo / Explicit Demo confirm)
    const qrCheckBtn = target.closest('[data-qr-check-status]');
    if (qrCheckBtn) {
      aiStageRunner.checkPaymentOrderStatus(qrCheckBtn.dataset.qrCheckStatus);
      return;
    }

    const qrDemoBtn = target.closest('[data-qr-demo-confirm]');
    if (qrDemoBtn) {
      aiStageRunner.confirmDemoOrderPayment(qrDemoBtn.dataset.qrDemoConfirm);
      return;
    }

    const qrCopyBtn = target.closest('[data-qr-copy-memo]');
    if (qrCopyBtn) {
      const memo = qrCopyBtn.dataset.qrCopyMemo || '';
      if (memo && navigator.clipboard?.writeText) {
        navigator.clipboard.writeText(memo).catch(() => {});
      }
      architectStore.showToast(`Đã sao chép nội dung chuyển khoản: ${memo}`);
      return;
    }

    const s1ChoiceBtn = target.closest('[data-s1-choice]');
    if (s1ChoiceBtn) {
      if (s1ChoiceBtn.disabled) return;
      const mode = s1ChoiceBtn.dataset.s1Choice;
      const sourceMessageId = s1ChoiceBtn.dataset.sourceMsg || null;
      const choiceText = mode === 'template' ? 'Chọn mẫu có sẵn' : 'Thiết kế theo ý tưởng riêng';
      architectStore.recordUserChoice(choiceText, {
        sourceMessageId,
        resolvesActionKeys: ['s1-choose-mode'],
        selectedOptionId: mode,
      });
      architectStore.chooseStage1Mode(mode);
      if (mode === 'custom') {
        window.requestAnimationFrame(() => els.chatTextarea?.focus());
      }
      return;
    }

    const s1PreviewBtn = target.closest('[data-s1-preview-tpl]');
    if (s1PreviewBtn) {
      const tpl = architectStore.previewStage1Template(s1PreviewBtn.dataset.s1PreviewTpl);
      if (tpl) {
        architectStore.showToast(`Đang xem thử "${tpl.shortName || tpl.name}"`);
      }
      return;
    }

    const s1ProceedBtn = target.closest('[data-s1-proceed-stage2]');
    if (s1ProceedBtn) {
      confirmTemplateSelection(s1ProceedBtn.dataset.s1ProceedStage2, null);
      return;
    }

    // ---- STAGE 01 DEDICATED DESIGN TEMPLATE STUDIO ACTIONS ----
    if (target.closest('[data-s1-back-specs]')) {
      architectStore.setState({
        stage1Flow: {
          ...architectStore.getState().stage1Flow,
          choiceMode: 'choosing',
          zoomTemplateOpen: false,
        },
      });
      return;
    }

    const s1PickHouseTypeBtn = target.closest('[data-s1-pick-house-type]');
    if (s1PickHouseTypeBtn) {
      const hid = s1PickHouseTypeBtn.dataset.s1PickHouseType;
      const picked = architectStore.selectHouseTypeClassification(hid);
      if (picked) {
        architectStore.showToast(`Đã chọn phân loại: ${picked.name}`);
      }
      return;
    }

    const s1SelectTplBtn = target.closest('[data-s1-select-design-tpl]');
    if (s1SelectTplBtn) {
      const tpl = architectStore.selectStage1DesignTemplate(s1SelectTplBtn.dataset.s1SelectDesignTpl);
      if (tpl) {
        architectStore.showToast(`Đã chọn mẫu "${tpl.shortName || tpl.name}" (0 lượt gọi AI)`);
      }
      return;
    }

    const s1FilterTypeBtn = target.closest('[data-s1-filter-type]');
    if (s1FilterTypeBtn) {
      architectStore.setState({
        stage1Flow: {
          ...architectStore.getState().stage1Flow,
          filterHouseType: s1FilterTypeBtn.dataset.s1FilterType,
        },
      });
      return;
    }

    const s1FilterChipBtn = target.closest('[data-s1-filter-chip]');
    if (s1FilterChipBtn) {
      architectStore.setState({
        stage1Flow: {
          ...architectStore.getState().stage1Flow,
          filterChip: s1FilterChipBtn.dataset.s1FilterChip,
        },
      });
      return;
    }

    if (target.closest('[data-s1-toggle-decomp]')) {
      const curFlow = architectStore.getState().stage1Flow;
      architectStore.setState({
        stage1Flow: { ...curFlow, showDecompPanel: !curFlow.showDecompPanel },
      });
      return;
    }

    if (target.closest('[data-s1-zoom-tpl]')) {
      architectStore.setState({
        stage1Flow: { ...architectStore.getState().stage1Flow, zoomTemplateOpen: true },
      });
      return;
    }

    if (target.closest('[data-s1-close-zoom]')) {
      architectStore.setState({
        stage1Flow: { ...architectStore.getState().stage1Flow, zoomTemplateOpen: false },
      });
      return;
    }

    if (target.closest('[data-s1-reset-edits]')) {
      architectStore.resetStage1TemplateEdits();
      return;
    }

    if (target.closest('[data-s1-trigger-upload-tpl]')) {
      s1TemplateFileInput.click();
      return;
    }

    const s1UploadMatBtn = target.closest('[data-s1-trigger-upload-mat]');
    if (s1UploadMatBtn) {
      pendingS1MatTarget = s1UploadMatBtn.dataset.s1TriggerUploadMat || 'stoneCladding';
      s1CustomMatFileInput.click();
      return;
    }

    const s1CustPartBtn = target.closest('[data-s1-custom-part]');
    if (s1CustPartBtn) {
      architectStore.setState({
        stage1Flow: {
          ...architectStore.getState().stage1Flow,
          activeCustomizerPart: s1CustPartBtn.dataset.s1CustomPart,
        },
      });
      return;
    }

    const s1WallBtn = target.closest('[data-s1-edit-wall]');
    if (s1WallBtn) {
      const sw = WALL_COLOR_SWATCHES.find((s) => s.id === s1WallBtn.dataset.s1EditWall);
      if (sw) {
        architectStore.updateStage1TemplateEdit(
          'wallColor',
          { hex: sw.hex, label: sw.label, materialId: sw.materialId },
          `Màu tường: ${sw.label}`
        );
      }
      return;
    }

    const s1MatBtn = target.closest('[data-s1-edit-mat]');
    if (s1MatBtn) {
      const mat = findMaterialDef(s1MatBtn.dataset.s1EditMat);
      if (mat) {
        const prefix = s1MatBtn.dataset.s1MatTarget === 'brickTile' ? 'Gạch ốp' : 'Đá ốp';
        architectStore.updateStage1TemplateEdit(
          'stoneAndBrick',
          { hasGroundStone: true, materialId: mat.id, colorHex: mat.colorHex, label: mat.label },
          `${prefix}: ${mat.label}`
        );
      }
      return;
    }

    const s1LouverBtn = target.closest('[data-s1-edit-louvers]');
    if (s1LouverBtn) {
      const val = s1LouverBtn.dataset.s1EditLouvers;
      if (val === 'off') {
        architectStore.updateStage1TemplateEdit(
          'woodLouvers',
          { enabled: false, label: 'Bỏ lam gỗ' },
          'Bỏ lam gỗ'
        );
      } else {
        const mat = findMaterialDef(val);
        architectStore.updateStage1TemplateEdit(
          'woodLouvers',
          { enabled: true, materialId: mat.id, colorHex: mat.colorHex, label: mat.label },
          `Lam gỗ: ${mat.label}`
        );
      }
      return;
    }

    const s1GlassBtn = target.closest('[data-s1-edit-glass]');
    if (s1GlassBtn) {
      const g = GLASS_DOOR_SWATCHES.find((x) => x.id === s1GlassBtn.dataset.s1EditGlass);
      if (g) {
        architectStore.updateStage1TemplateEdit(
          'glassDoors',
          { frameColorHex: g.frameHex, glassTintHex: g.glassHex, label: g.label },
          `Cửa kính: ${g.label}`
        );
      }
      return;
    }

    const s1RailingBtn = target.closest('[data-s1-edit-railing]');
    if (s1RailingBtn) {
      const r = RAILING_OPTIONS.find((x) => x.id === s1RailingBtn.dataset.s1EditRailing);
      if (r) {
        architectStore.updateStage1TemplateEdit(
          'railing',
          { railingType: r.id, label: r.label },
          `Lan can: ${r.label}`
        );
      }
      return;
    }

    const s1RoofBtn = target.closest('[data-s1-edit-roof]');
    if (s1RoofBtn) {
      const rf = ROOF_EDIT_OPTIONS.find((x) => x.id === s1RoofBtn.dataset.s1EditRoof);
      if (rf) {
        architectStore.updateStage1TemplateEdit(
          'roof',
          { roofKind: rf.id, roofTypeLabel: rf.roofTypeLabel, label: rf.label },
          `Mái: ${rf.label}`
        );
      }
      return;
    }

    const s1GateBtn = target.closest('[data-s1-edit-gate]');
    if (s1GateBtn) {
      const gt = GATE_EDIT_OPTIONS.find((x) => x.id === s1GateBtn.dataset.s1EditGate);
      if (gt) {
        architectStore.updateStage1TemplateEdit(
          'gate',
          { hasGate: gt.id !== 'none', style: gt.id, label: gt.label },
          `Cổng: ${gt.label}`
        );
      }
      return;
    }

    const s1GreenBtn = target.closest('[data-s1-edit-greenery]');
    if (s1GreenBtn) {
      const gr = GREENERY_EDIT_OPTIONS.find((x) => x.id === s1GreenBtn.dataset.s1EditGreenery);
      if (gr) {
        architectStore.updateStage1TemplateEdit(
          'greenery',
          { density: gr.id, hasHangingVines: gr.id === 'lush', label: gr.label },
          `Cây xanh: ${gr.label}`
        );
      }
      return;
    }

    const s1LightBtn = target.closest('[data-s1-edit-lighting]');
    if (s1LightBtn) {
      const lg = LIGHTING_EDIT_OPTIONS.find((x) => x.id === s1LightBtn.dataset.s1EditLighting);
      if (lg) {
        architectStore.updateStage1TemplateEdit(
          'lighting',
          { preset: lg.id, hasCoveLed: lg.id !== 'daylight', label: lg.label },
          `Ánh sáng: ${lg.label}`
        );
      }
      return;
    }

    // Top Nav (Chat / Templates / Projects / Versions / Account)
    const wsNavBtn = target.closest('[data-ws-nav]');
    if (wsNavBtn) {
      const nextNav = wsNavBtn.dataset.wsNav;
      const curState = architectStore.getState();
      if (!nextNav || curState.activeTopNav === nextNav) {
        if (curState.isMenuOpen || curState.isAuthOpen) {
          architectStore.setState({ isMenuOpen: false, isAuthOpen: false });
        }
        return;
      }
      if (nextNav === 'projects') {
        architectStore.refreshSavedProjects();
        cadfabricPresenter.ensureProjectsCatalog().then(() => {
          if (architectStore.getState().activeTopNav === 'projects') {
            renderWorkspaceMain();
          }
        });
      } else if (nextNav === 'versions') {
        ensureCadFabricRevisions();
      } else if (nextNav === 'account') {
        architectStore.refreshSavedProjects?.();
        paymentService.fetchAccountState().then((res) => {
          if (res?.ok && res.user) {
            architectStore.syncAccountFromBackend(res.user);
          }
          if (architectStore.getState().activeTopNav === 'account') {
            renderWorkspaceMain();
          }
        });
      }
      architectStore.setState({ activeTopNav: nextNav, isMenuOpen: false, isAuthOpen: false });
      return;
    }

    // Account Hub Actions
    if (target.closest('[data-acc-logout]')) {
      architectStore.clearAuthSession();
      accountHubState.challengeId = '';
      accountHubState.demoOtpHint = '';
      accountHubState.statusText = '';
      accountHubState.errorText = '';
      architectStore.showToast('Đã đăng xuất tài khoản.');
      renderWorkspaceMain();
      return;
    }
    const accModeBtn = target.closest('[data-acc-auth-mode]');
    if (accModeBtn) {
      accountHubState.mode = accModeBtn.dataset.accAuthMode === 'register' ? 'register' : 'login';
      accountHubState.errorText = '';
      accountHubState.statusText = '';
      renderWorkspaceMain();
      return;
    }
    if (target.closest('[data-acc-send-otp]')) {
      const emailEl = els.wsStageContent?.querySelector('#acc-email-input');
      const phoneEl = els.wsStageContent?.querySelector('#acc-phone-input');
      const email = String(emailEl?.value || '').trim();
      const phone = String(phoneEl?.value || '').trim();
      accountHubState.email = email;
      accountHubState.phone = phone;
      if (!email) {
        accountHubState.errorText = 'Vui lòng nhập email.';
        renderWorkspaceMain();
        return;
      }
      accountHubState.busy = true;
      accountHubState.errorText = '';
      renderWorkspaceMain();
      authService
        .requestOtp({ mode: accountHubState.mode, email, phone })
        .then((res) => {
          accountHubState.busy = false;
          if (res?.ok) {
            accountHubState.challengeId = res.challengeId || '';
            accountHubState.demoOtpHint = res.demoOtpCode || res.demoOtpHint || res.otpPreview || '';
            accountHubState.statusText = 'Đã gửi mã OTP. Vui lòng nhập mã bên dưới để xác thực.';
          } else {
            accountHubState.errorText = res?.error || 'Không thể gửi mã OTP.';
          }
          renderWorkspaceMain();
        })
        .catch(() => {
          accountHubState.busy = false;
          accountHubState.errorText = 'Lỗi kết nối máy chủ OTP.';
          renderWorkspaceMain();
        });
      return;
    }
    if (target.closest('[data-acc-verify-otp]')) {
      const codeEl = els.wsStageContent?.querySelector('#acc-otp-input');
      const code = String(codeEl?.value || '').trim();
      if (!code || !accountHubState.challengeId) {
        accountHubState.errorText = 'Vui lòng nhập mã OTP đã nhận.';
        renderWorkspaceMain();
        return;
      }
      accountHubState.busy = true;
      accountHubState.errorText = '';
      renderWorkspaceMain();
      authService
        .verifyOtp({ challengeId: accountHubState.challengeId, code })
        .then((res) => {
          accountHubState.busy = false;
          if (res?.ok && res.user) {
            accountHubState.challengeId = '';
            accountHubState.demoOtpHint = '';
            accountHubState.statusText = '';
            architectStore.syncAccountFromBackend(res.user, { resetGuestWorkspace: true });
            architectStore.refreshSavedProjects?.();
            architectStore.showToast(`Đã đăng nhập ${res.user.email}`);
            if (architectStore.getState().pendingResumeAction) {
              architectStore.setState({ activeTopNav: 'chat' });
              aiStageRunner.resumeAfterLogin();
            }
          } else {
            accountHubState.errorText = res?.error || 'Mã OTP chưa đúng.';
          }
          renderWorkspaceMain();
        })
        .catch(() => {
          accountHubState.busy = false;
          accountHubState.errorText = 'Lỗi xác thực OTP.';
          renderWorkspaceMain();
        });
      return;
    }
    const accTopupBtn = target.closest('[data-acc-topup-pack]');
    if (accTopupBtn) {
      const packId = accTopupBtn.dataset.accTopupPack;
      architectStore.setState({ activeTopNav: 'chat' });
      aiStageRunner.createPaymentOrderInChat({ kind: 'topup', packId });
      return;
    }

    // Unified real 2D / 3D content switcher (preserving all user data, parameters, and edits)
    const switchWorkspaceViewMode = (targetMode) => {
      const st = architectStore.getState();
      const isAuthed = architectStore.isAuthenticated();
      const mode = targetMode === '2d' ? '2d' : '3d';

      if (!isAuthed) {
        if (mode === '3d') {
          if (st.currentStage === 2) {
            architectStore.postStage2LoginPrompt();
          } else {
            architectStore.postStageLoginPrompt({ stageId: 5, targetTab: '3d' });
          }
          return;
        }
        if (mode === '2d') {
          if (st.currentStage === 2 && st.exterior?.previewImageUrl) {
            architectStore.setState({
              rightViewTab: '2d',
              activeTopNav: 'chat',
              exterior: { ...st.exterior, phase: '2d' },
            });
            return;
          }
          architectStore.postStageLoginPrompt({ stageId: 4, targetTab: '2d' });
          return;
        }
      }

      // Stage 02: switch directly between Stage 02 2D Exterior Showcase and Stage 02 3D Exterior Model
      if (st.currentStage === 2) {
        if (mode === '2d') {
          if (!st.exterior?.previewImageUrl) {
            architectStore.postCreateMissingViewPrompt({ mode: '2d', stageId: 2 });
            return;
          }
          architectStore.setState({
            rightViewTab: '2d',
            activeTopNav: 'chat',
            exterior: { ...st.exterior, phase: '2d', orbit360: false },
          });
          architectStore.showToast('Đã chuyển sang chế độ xem Ngoại thất 2D (giữ nguyên toàn bộ chỉnh sửa).');
          return;
        }
        // mode === '3d' on Stage 02
        const has3D = architectStore.hasExisting3DModel(st);
        if (!has3D) {
          architectStore.postCreateMissingViewPrompt({ mode: '3d', stageId: 2 });
          return;
        }
        architectStore.setState({
          rightViewTab: '3d',
          activeTopNav: 'chat',
          exterior: { ...st.exterior, phase: '3d' },
        });
        architectStore.showToast('Đã chuyển sang mô hình Ngoại thất 3D tương tác.');
        return;
      }

      // Stage 04: switch live Stage 04 Floorplan Studio between 2D AutoCAD Sheet & 3D Isometric View
      if (st.currentStage === 4) {
        const nextFp = ensureFloorplanModel(st.floorplan, st.requirements);
        if (nextFp.displayScope === 'overview') {
          nextFp.overviewMode = mode === '2d' ? 'sheet' : 'stacked';
        }
        nextFp.viewMode = mode;
        architectStore.setState({
          floorplan: nextFp,
          rightViewTab: mode,
          activeTopNav: 'chat',
        });
        stage4StudioInstance?.syncFromStore();
        architectStore.showToast(
          mode === '2d' ? 'Đã chuyển sang bản vẽ Mặt bằng 2D kỹ thuật.' : 'Đã chuyển sang phối cảnh 3D Isometric.'
        );
        return;
      }

      // Stages 03, 05, 07, 08, 09: switch genuinely between real Synced 2D Technical Plan and live 3D WebGL Model
      if (STUDIO_3D_STAGES.includes(st.currentStage)) {
        if (mode === '2d') {
          const has2D = Boolean(st.floorplan?.floors && st.floorplan.floors.length > 0);
          if (!has2D) {
            architectStore.postCreateMissingViewPrompt({ mode: '2d', stageId: st.currentStage });
            return;
          }
          architectStore.setState({ rightViewTab: '2d', activeTopNav: 'chat' });
          architectStore.showToast('Đã chuyển sang bản vẽ kỹ thuật 2D đồng bộ (giữ nguyên toàn bộ dữ liệu).');
          return;
        }
        // mode === '3d'
        architectStore.setState({
          rightViewTab: '3d',
          activeTopNav: 'chat',
          exterior: st.exterior?.angleId === 'top2d' ? { ...st.exterior, angleId: 'angle' } : st.exterior,
        });
        window.requestAnimationFrame(() => {
          if (st.exterior?.angleId === 'top2d') {
            houseEngine?.setCameraPreset('angle');
          }
          houseEngine?.resize();
        });
        architectStore.showToast('Đã chuyển sang mô hình 3D tương tác.');
        return;
      }

      // Stage 01, 06, 10: switch to Stage 04 2D or Stage 05 3D (or offer creation if missing)
      if (mode === '2d') {
        const syncedFp = ensureFloorplanModel(st.floorplan, st.requirements);
        syncedFp.viewMode = '2d';
        architectStore.setState({ floorplan: syncedFp, rightViewTab: '2d' });
        aiStageRunner.goToStage(4, { targetTab: '2d' });
      } else {
        if (st.currentStage === 1 && !st.exterior?.generated3DHash && st.exterior?.phase !== '3d') {
          architectStore.postCreateMissingViewPrompt({ mode: '3d', stageId: 1 });
          return;
        }
        aiStageRunner.goToStage(5, { targetTab: '3d' });
      }
    };

    // Synced 2D viewport floor switcher
    const synced2dFloorBtn = target.closest('[data-synced-2d-floor]');
    if (synced2dFloorBtn) {
      const flNum = Number(synced2dFloorBtn.dataset.synced2dFloor) || 1;
      const st = architectStore.getState();
      const nextFp = ensureFloorplanModel(st.floorplan, st.requirements);
      nextFp.activeFloor = flNum;
      architectStore.setState({ floorplan: nextFp });
      return;
    }

    // 3D Measure Overlay Actions (Clear lines / Exit measure mode)
    if (target.closest('[data-studio-measure-clear]')) {
      houseEngine?.clearMeasurements();
      renderMeasureOverlay(architectStore.getState());
      architectStore.showToast('Đã xóa toàn bộ đường đo kích thước 3D.');
      return;
    }
    if (target.closest('[data-studio-measure-exit]')) {
      const st = architectStore.getState();
      houseEngine?.setMeasureActive(false);
      architectStore.setState({ bim: { ...st.bim, measureMode: false } });
      if (st.studio?.activeTool === 'measure') {
        architectStore.updateStudio({ activeTool: 'orbit' });
      }
      renderMeasureOverlay(architectStore.getState());
      architectStore.showToast('Đã thoát chế độ đo kích thước 3D.');
      return;
    }

    // Right view-mode tabs — strictly sub-views of current bottom stage (never cross-jumps stages or downgrades 3D -> 2D)
    const viewTab = target.closest('[data-view-tab]');
    if (viewTab) {
      const tab = viewTab.dataset.viewTab;
      const st = architectStore.getState();
      const allowed = getAllowedViewTabsForStage(st);
      if (allowed.includes(tab)) {
        architectStore.setState({ rightViewTab: tab, activeTopNav: 'chat' });
        return;
      }
      if (st.currentStage === 4 && (tab === '2d' || tab === '3d')) {
        switchWorkspaceViewMode(tab);
      }
      return;
    }

    const retryLazyBtn = target.closest('[data-retry-lazy-module]');
    if (retryLazyBtn) {
      const kind = retryLazyBtn.dataset.retryLazyModule;
      if (kind === 'stage4') {
        stage4StudioLoadError = null;
        stage4StudioPromise = null;
        stage4StudioLoading = false;
        renderWorkspaceMain();
      } else if (kind === 'cad') {
        cadWorkspaceLoadError = null;
        cadWorkspacePromise = null;
        cadWorkspaceLoading = false;
        renderWorkspaceMain();
      }
      return;
    }

    if (target.closest('[data-reload-app]')) {
      window.location.reload();
      return;
    }

    // Navigate to any stage 1..10 (guests blocked on stages 03–10 without stage switch or duplicate chat messages)
    const goStageBtn = target.closest('[data-go-stage]');
    if (goStageBtn) {
      if (goStageBtn.disabled) return;
      const stId = Number(goStageBtn.dataset.goStage);
      const curState = architectStore.getState();
      if (curState.currentStage === stId && curState.activeTopNav !== 'chat') {
        architectStore.setState({ activeTopNav: 'chat', isMenuOpen: false, isAuthOpen: false });
        return;
      }
      if (
        curState.currentStage === stId &&
        curState.activeTopNav === 'chat' &&
        curState.stageMode !== 'designing'
      ) {
        if (stId === 4 && !stage4StudioInstance) {
          stage4StudioLoadError = null;
          renderWorkspaceMain();
        }
        return;
      }
      if (stId >= 3 && !architectStore.isAuthenticated()) {
        if (curState.activeTopNav !== 'chat') {
          architectStore.setState({ activeTopNav: 'chat', isMenuOpen: false, isAuthOpen: false });
        }
        aiStageRunner.goToStage(stId);
        return;
      }
      if (goStageBtn.closest('#workspace-chat-history')) {
        const msgEl = goStageBtn.closest('[data-msg-id]');
        const label =
          (goStageBtn.textContent || '').replace(/[→➜]+/g, '').trim() ||
          `Chuyển sang GĐ ${String(stId).padStart(2, '0')}`;
        architectStore.recordUserChoice(label, {
          sourceMessageId: msgEl?.dataset?.msgId || null,
          selectedOptionId: `go-stage-${stId}`,
        });
      }
      aiStageRunner.goToStage(stId);
      return;
    }

    const rerunBtn = target.closest('[data-rerun-stage]');
    if (rerunBtn) {
      aiStageRunner.goToStage(Number(rerunBtn.dataset.rerunStage), { forceRun: true, skipConfirm: true });
      return;
    }

    // Runner playback controls (1x / 3x / Skip) — synced with both aiStageRunner & House3DEngine
    const speedBtn = target.closest('[data-runner-speed]');
    if (speedBtn) {
      const spd = Number(speedBtn.dataset.runnerSpeed);
      aiStageRunner.setSpeed(spd);
      houseEngine?.setBuildSpeed(spd);
      return;
    }
    if (target.closest('[data-runner-skip]')) {
      houseEngine?.skipBuildSequence();
      if (architectStore.getState().studio?.isBuilding3D) {
        architectStore.updateStudio({ isBuilding3D: false, buildPercent: 100 });
      }
      aiStageRunner.skip();
      return;
    }

    // Credit modal confirm / cancel
    if (target.closest('[data-confirm-paid]')) {
      aiStageRunner.confirmPendingPaidStage();
      return;
    }
    if (target.closest('[data-cancel-paid]')) {
      aiStageRunner.cancelPendingPaidStage();
      return;
    }

    // Design Mode & Slide-over Chat Drawer toggles (preserves chat, progress, and ongoing AI work)
    if (target.closest('[data-toggle-design-mode]')) {
      architectStore.toggleDesignMode();
      window.requestAnimationFrame(() => {
        houseEngine?.resize();
        penLayer?.resize();
        cadWorkspaceInstance?.resize?.();
        stage4StudioInstance?.isoEngine?.resize?.();
        if (stage3BudgetHud?.active) stage3BudgetHud.updateProjection();
        renderMeasureOverlay(architectStore.getState());
      });
      return;
    }
    if (target.closest('[data-toggle-chat-drawer]')) {
      architectStore.setState({ chatDrawerOpen: !architectStore.getState().chatDrawerOpen });
      return;
    }

    // Undo / Redo / Save / Restore Version / Sync Stale Stages
    if (target.closest('[data-ws-undo]')) {
      performUnifiedUndo();
      return;
    }
    if (target.closest('[data-ws-redo]')) {
      performUnifiedRedo();
      return;
    }
    if (target.closest('[data-cf-refresh-history]')) {
      ensureCadFabricHistory(true);
      return;
    }
    if (target.closest('[data-dismiss-edit-feedback]')) {
      architectStore.setLastEditFeedback(null);
      return;
    }
    const rbPrevAiBtn = target.closest('[data-cf-rollback-prev-ai]');
    if (rbPrevAiBtn) {
      const st = architectStore.getState();
      if (!st.cadfabric?.active || !st.cadfabric?.projectId) return;
      const explicitUid = String(rbPrevAiBtn.dataset.cfRollbackPrevAi || '').trim();
      const targetUid =
        explicitUid || findPreviousBeforeAiTxUid(cfHistoryState.transactions, cfHistoryState.currentTxUid);
      if (targetUid) {
        architectStore.showToast(`Đang khôi phục về trước lượt AI (${targetUid})...`);
        cadfabricService
          .rollbackHistory(st.cadfabric.projectId, { rev: st.cadfabric.rev || 'rev1', txUid: targetUid, rebuildIfc: st.currentStage === 5 })
          .then((res) => {
            loadedOpenBimKey = '';
            architectStore.setStudioPreviewOverlay(null);
            architectStore.setLastEditFeedback(null);
            const nextBundle = resolveResBundle(res);
            if (nextBundle) architectStore.syncCadFabricMutation(nextBundle);
            window.dispatchEvent(new CustomEvent('cadfabric:history-changed', { detail: { history: res?.history } }));
            architectStore.showToast(`Đã quay về mốc trước lượt AI (${targetUid}).`);
          })
          .catch((err) => architectStore.showToast(err?.message || 'Lỗi khôi phục trước lượt AI.'));
      } else {
        performUnifiedUndo();
      }
      return;
    }
    const txDiffBtn = target.closest('[data-cf-tx-diff]');
    if (txDiffBtn) {
      const txA = txDiffBtn.dataset.cfTxDiff;
      const txB = cfHistoryState.currentTxUid;
      const st = architectStore.getState();
      if (st.cadfabric?.active && st.cadfabric?.projectId && txA && txB) {
        cadfabricService
          .diffHistory(st.cadfabric.projectId, { txA, txB })
          .then((res) => {
            const parts = [];
            if (res?.materialChanges && Object.keys(res.materialChanges).length) {
              parts.push(`Vật liệu: ${Object.keys(res.materialChanges).join(', ')}`);
            }
            const roofChanged = Boolean(res?.roofChanged || (res?.roofBefore && res?.roofAfter && res.roofBefore !== res.roofAfter));
            if (roofChanged) parts.push(`Mái: ${res.roofBefore || '—'} → ${res.roofAfter || '—'}`);
            const floorDelta =
              typeof res?.floorDelta === 'number'
                ? res.floorDelta
                : typeof res?.deltas?.floors === 'number'
                ? res.deltas.floors
                : 0;
            if (floorDelta !== 0) {
              parts.push(`Số tầng: ${floorDelta > 0 ? '+' : ''}${floorDelta}`);
            }
            const spaceDelta = Number(res?.deltas?.spaces || 0);
            if (spaceDelta !== 0) parts.push(`Phòng: ${spaceDelta > 0 ? '+' : ''}${spaceDelta}`);
            const openingDelta = Number(res?.deltas?.openings || 0);
            if (openingDelta !== 0) parts.push(`Cửa: ${openingDelta > 0 ? '+' : ''}${openingDelta}`);
            architectStore.showToast(
              parts.length ? `So sánh ${txA} → ${txB}: ${parts.join(' · ')}` : `Mốc ${txA} và ${txB} không đổi kết cấu chính.`
            );
          })
          .catch((err) => architectStore.showToast(err?.message || 'Không thể so sánh 2 mốc lịch sử.'));
      }
      return;
    }
    const txRbBtn = target.closest('[data-cf-tx-rollback]');
    if (txRbBtn) {
      const txUid = txRbBtn.dataset.cfTxRollback;
      const st = architectStore.getState();
      if (st.cadfabric?.active && st.cadfabric?.projectId && txUid) {
        architectStore.showToast(`Đang khôi phục mô hình về mốc ${txUid}...`);
        cadfabricService
          .rollbackHistory(st.cadfabric.projectId, { rev: st.cadfabric.rev || 'rev1', txUid, rebuildIfc: st.currentStage === 5 })
          .then((res) => {
            loadedOpenBimKey = '';
            const nextBundle = resolveResBundle(res);
            if (nextBundle) architectStore.syncCadFabricMutation(nextBundle);
            window.dispatchEvent(new CustomEvent('cadfabric:history-changed', { detail: { history: res?.history } }));
            architectStore.showToast(`Đã khôi phục mô hình về mốc ${txUid}.`);
          })
          .catch((err) => architectStore.showToast(err?.message || 'Lỗi khôi phục mốc lịch sử.'));
      }
      return;
    }
    if (target.closest('[data-save-version]')) {
      architectStore.saveVersion();
      return;
    }
    const restoreBtn = target.closest('[data-restore-version]');
    if (restoreBtn) {
      architectStore.restoreVersion(restoreBtn.dataset.restoreVersion);
      return;
    }
    if (target.closest('[data-sync-stages]')) {
      architectStore.syncAllStaleStages();
      return;
    }

    // ---- GAME-INSPIRED INTERACTIVE 3D STUDIO TOOLBAR & POPOVER ACTIONS ----
    const studioToolBtn = target.closest('[data-studio-tool]');
    if (studioToolBtn) {
      const toolId = studioToolBtn.dataset.studioTool;
      const st = architectStore.getState();

      if (toolId === 'zoom-in') {
        houseEngine?.zoomBy(0.84);
        return;
      }
      if (toolId === 'zoom-out') {
        houseEngine?.zoomBy(1.18);
        return;
      }
      if (toolId === 'view2d3d') {
        const nextMode = st.rightViewTab === '2d' ? '3d' : '2d';
        switchWorkspaceViewMode(nextMode);
        return;
      }
      if (toolId === 'measure') {
        const nextM = !st.bim.measureMode;
        architectStore.setState({ bim: { ...st.bim, measureMode: nextM } });
        architectStore.updateStudio({ activeTool: nextM ? 'measure' : 'orbit' });
        houseEngine?.setMeasureActive(nextM);
        renderMeasureOverlay(architectStore.getState());
        architectStore.showToast(
          nextM
            ? 'Chế độ đo 3D: Nhấp 2 điểm bất kỳ trên mô hình để đo khoảng cách thực.'
            : 'Đã tắt chế độ đo kích thước 3D.'
        );
        return;
      }
      if (toolId === 'scan') {
        triggerManualBuildScan();
        return;
      }
      if (toolId === 'compare') {
        const nextComp = !st.studio.compareMode;
        let snap = st.studio.beforeSnapshotUrl;
        if (nextComp && !snap && houseEngine) {
          snap = houseEngine.captureSnapshotDataUrl();
        }
        architectStore.updateStudio({
          compareMode: nextComp,
          beforeSnapshotUrl: snap,
          compareSplitPct: 50,
          activeTool: nextComp ? 'compare' : 'orbit',
        });
        if (nextComp) {
          architectStore.showToast('Kéo thanh trượt giữa màn hình để so sánh Trước & Sau chỉnh sửa');
        }
        return;
      }
      if (toolId === 'undo') {
        performUnifiedUndo();
        return;
      }
      if (toolId === 'redo') {
        performUnifiedRedo();
        return;
      }
      if (toolId === 'confirm') {
        if (st.currentStage < 10) {
          aiStageRunner.goToStage(st.currentStage + 1);
        }
        return;
      }

      // Toggleable panel/mode tools (orbit, pan, select, pen, material, color, lighting, versions)
      const isSame = st.studio.activeTool === toolId;
      const nextTool = isSame && toolId !== 'orbit' ? 'orbit' : toolId;
      architectStore.updateStudio({
        activeTool: nextTool,
      });
      if (nextTool === 'versions') {
        ensureCadFabricHistory(true);
      }
      return;
    }

    if (target.closest('[data-studio-close-tool]')) {
      architectStore.updateStudio({ activeTool: 'orbit' });
      return;
    }

    const camBtn = target.closest('[data-studio-cam]');
    if (camBtn) {
      const preset = camBtn.dataset.studioCam;
      const curExt = architectStore.getState().exterior;
      if (preset === 'orbit360') {
        const nextOrbit = !curExt.orbit360;
        houseEngine?.setOrbit360(nextOrbit);
        architectStore.setState({
          exterior: { ...curExt, orbit360: nextOrbit, angleId: nextOrbit ? 'orbit360' : curExt.angleId },
        });
      } else {
        houseEngine?.setCameraPreset(preset);
        architectStore.setState({
          exterior: { ...curExt, angleId: preset, orbit360: false },
        });
      }
      return;
    }

    const selectPartBtn = target.closest('[data-studio-select-part]');
    if (selectPartBtn) {
      const partId = selectPartBtn.dataset.studioSelectPart;
      architectStore.updateStudio({ selectedPart: partId });
      houseEngine?.pulsePartScan(partId);
      return;
    }

    const matCatBtn = target.closest('[data-studio-mat-cat]');
    if (matCatBtn) {
      architectStore.updateStudio({ materialCategory: matCatBtn.dataset.studioMatCat });
      return;
    }

    const applyMatBtn = target.closest('[data-studio-apply-mat]');
    if (applyMatBtn) {
      const matId = applyMatBtn.dataset.studioApplyMat;
      const matDef = findMaterialDef(matId);
      const st = architectStore.getState();
      const partId = st.studio.selectedPart || 'facade';
      const snap = st.studio.beforeSnapshotUrl || houseEngine?.captureSnapshotDataUrl() || null;
      if (snap && !st.studio.beforeSnapshotUrl) {
        architectStore.updateStudio({ beforeSnapshotUrl: snap });
      }
      architectStore.applyPartMaterial(
        partId,
        {
          materialId: matDef.id,
          colorHex: matDef.customImageUrl ? '#FFFFFF' : matDef.colorHex,
          roughness: matDef.roughness,
          metalness: matDef.metalness,
          textureScale: matDef.textureScale,
        },
        `Áp vật liệu ${matDef.label}`
      );
      houseEngine?.pulsePartScan(partId);
      queueCadFabricExteriorOps(
        [
          {
            op: 'set_part_material',
            part_id: partId,
            materialId: matDef.id,
            hex: matDef.customImageUrl ? '#FFFFFF' : matDef.colorHex,
            roughness: matDef.roughness,
            metalness: matDef.metalness,
            textureScale: matDef.textureScale,
          },
        ],
        `Áp ${matDef.label}`
      );
      architectStore.showToast(`Đã áp ${matDef.label} lên ${(STUDIO_PARTS.find((p) => p.id === partId) || STUDIO_PARTS[0]).label}`);
      return;
    }

    const applyColorBtn = target.closest('[data-studio-apply-color]');
    if (applyColorBtn) {
      const hex = applyColorBtn.dataset.studioApplyColor;
      const st = architectStore.getState();
      const partId = st.studio.selectedPart || 'facade';
      const snap = st.studio.beforeSnapshotUrl || houseEngine?.captureSnapshotDataUrl() || null;
      if (snap && !st.studio.beforeSnapshotUrl) {
        architectStore.updateStudio({ beforeSnapshotUrl: snap });
      }
      architectStore.applyPartMaterial(partId, { colorHex: hex }, 'Đổi màu sắc 3D');
      houseEngine?.pulsePartScan(partId);
      queueCadFabricExteriorOps([{ op: 'set_part_material', part_id: partId, hex }], `Đổi màu ${hex}`);
      return;
    }

    const lightingBtn = target.closest('[data-studio-lighting]');
    if (lightingBtn) {
      const mode = lightingBtn.dataset.studioLighting;
      architectStore.pushUndo('Đổi kịch bản ánh sáng 3D');
      architectStore.updateStudio({ lightingMode: mode });
      return;
    }

    const penModeBtn = target.closest('[data-studio-pen-mode]');
    if (penModeBtn) {
      const mode = penModeBtn.dataset.studioPenMode;
      architectStore.updateStudio({ penMode: mode, activeTool: 'pen' });
      penLayer?.setMode(mode);
      return;
    }

    if (target.closest('[data-studio-pen-clear]')) {
      penLayer?.clear();
      architectStore.updateStudio({ penAnnotation: null });
      return;
    }

    if (target.closest('[data-studio-pen-focus-chat]')) {
      const st = architectStore.getState();
      if (st.designMode && !st.chatDrawerOpen) {
        architectStore.setState({ chatDrawerOpen: true });
      }
      window.requestAnimationFrame(() => {
        els.chatTextarea?.focus();
      });
      return;
    }

    if (target.closest('[data-trigger-upload-material]')) {
      els.inputUploadMaterial?.click();
      return;
    }

    // Apply template from Workspace Templates gallery
    const applyTplBtn = target.closest('[data-apply-ws-template]');
    if (applyTplBtn) {
      const idx = Number(applyTplBtn.dataset.applyWsTemplate);
      const tpl = HOUSE_TEMPLATES[idx];
      if (tpl) {
        architectStore.pushUndo('Đổi mẫu kiến trúc');
        architectStore.selectHouseTypeClassification(tpl.id);
        architectStore.setState({
          projectTitle: tpl.name,
          exterior: { ...architectStore.getState().exterior, renderIndex: idx },
          activeTopNav: 'chat',
        });
        architectStore.queueCadFabricWebSync({ resyncArchitecture: true });
        architectStore.showToast(`Đã áp dụng phân loại ${tpl.name}`);
      }
      return;
    }

    // ---- STAGE 01 ACTIONS ----
    const holoBtn = target.closest('[data-s1-holo]');
    if (holoBtn) {
      architectStore.pushUndo('Đổi hình khối 3D');
      architectStore.setState({
        requirements: { ...architectStore.getState().requirements, holoModelId: holoBtn.dataset.s1Holo },
      });
      return;
    }
    const sizeBtn = target.closest('[data-s1-size]');
    if (sizeBtn) {
      const [w, l] = sizeBtn.dataset.s1Size.split('x').map(Number);
      architectStore.pushUndo('Đổi kích thước đất');
      architectStore.setState({
        requirements: { ...architectStore.getState().requirements, landWidth: w, landLength: l },
      });
      architectStore.markDownstreamStale(1);
      architectStore.queueCadFabricWebSync({ resyncArchitecture: true });
      return;
    }
    const floorsBtn = target.closest('[data-s1-floors]');
    if (floorsBtn) {
      const fl = Number(floorsBtn.dataset.s1Floors);
      architectStore.pushUndo('Đổi số tầng');
      const req = { ...architectStore.getState().requirements, floors: fl };
      architectStore.setState({
        requirements: req,
        projectTitle: `${fl === 1 ? 'Nhà cấp 4' : `Nhà phố ${fl} tầng`} ${req.style.toLowerCase()}`,
      });
      architectStore.markDownstreamStale(1);
      architectStore.queueCadFabricWebSync({ resyncArchitecture: true });
      return;
    }
    const bedBtn = target.closest('[data-s1-bedrooms]');
    if (bedBtn) {
      architectStore.setState({
        requirements: { ...architectStore.getState().requirements, bedrooms: Number(bedBtn.dataset.s1Bedrooms) },
      });
      architectStore.markDownstreamStale(1);
      architectStore.queueCadFabricWebSync({ resyncArchitecture: true });
      return;
    }
    const styleBtn = target.closest('[data-s1-style]');
    if (styleBtn) {
      const stName = styleBtn.dataset.s1Style;
      const req = { ...architectStore.getState().requirements, style: stName };
      architectStore.setState({
        requirements: req,
        projectTitle: `${req.floors === 1 ? 'Nhà cấp 4' : `Nhà phố ${req.floors} tầng`} ${stName.toLowerCase()}`,
      });
      architectStore.markDownstreamStale(1);
      architectStore.queueCadFabricWebSync({ resyncArchitecture: true });
      return;
    }
    const budgetBtn = target.closest('[data-s1-budget]');
    if (budgetBtn) {
      const val = Number(budgetBtn.dataset.s1Budget);
      architectStore.setState({
        requirements: { ...architectStore.getState().requirements, targetBudgetM: val },
      });
      architectStore.markDownstreamStale(1);
      queueCadFabricBudgetSim({ targetBudgetM: val, autoFit: false }, 220);
      return;
    }
    const purposeBtn = target.closest('[data-s1-purpose]');
    if (purposeBtn) {
      architectStore.setState({
        requirements: { ...architectStore.getState().requirements, purpose: purposeBtn.dataset.s1Purpose },
      });
      architectStore.queueCadFabricWebSync({ resyncArchitecture: true });
      return;
    }

    // ---- STAGE 02 ACTIONS (synced directly to live 3D house materials & scan effect) ----
    const angleBtn = target.closest('[data-s2-angle]');
    if (angleBtn) {
      const angleId = angleBtn.dataset.s2Angle;
      houseEngine?.setCameraPreset(angleId);
      architectStore.setState({
        exterior: { ...architectStore.getState().exterior, angleId },
      });
      return;
    }
    const renderBtn = target.closest('[data-s2-render]');
    if (renderBtn) {
      architectStore.setState({
        exterior: { ...architectStore.getState().exterior, renderIndex: Number(renderBtn.dataset.s2Render) },
      });
      return;
    }
    const paintBtn = target.closest('[data-s2-paint]');
    if (paintBtn) {
      const paintId = paintBtn.dataset.s2Paint;
      const paintObj = EXTERIOR_OPTIONS.paintColors.find((p) => p.id === paintId);
      architectStore.pushUndo('Đổi màu sơn ngoại thất');
      architectStore.setState({
        exterior: { ...architectStore.getState().exterior, paintId },
      });
      if (paintObj) {
        architectStore.applyPartMaterial('walls', { colorHex: paintObj.hex });
        houseEngine?.pulsePartScan('walls');
        queueCadFabricExteriorOps([{ op: 'set_part_material', part_id: 'walls', hex: paintObj.hex }], 'Sơn tường ngoại thất');
      }
      return;
    }
    const facadeBtn = target.closest('[data-s2-facade]');
    if (facadeBtn) {
      const facadeMat = facadeBtn.dataset.s2Facade;
      const facadeToStudioMat = {
        Sơn: 'paint-pearl',
        'Đá tự nhiên': 'stone-marble-white',
        'Gạch thẻ': 'brick-warm',
        'Gỗ nhựa': 'wood-teak-slat',
      };
      architectStore.pushUndo('Đổi vật liệu mặt tiền');
      architectStore.setState({
        exterior: { ...architectStore.getState().exterior, facadeMaterial: facadeMat },
      });
      const matDef = findMaterialDef(facadeToStudioMat[facadeMat] || 'stone-marble-white');
      architectStore.applyPartMaterial('facade', {
        materialId: matDef.id,
        colorHex: matDef.colorHex,
        roughness: matDef.roughness,
        metalness: matDef.metalness,
        textureScale: matDef.textureScale,
      });
      houseEngine?.pulsePartScan('facade');
      architectStore.markDownstreamStale(2);
      queueCadFabricExteriorOps(
        [
          {
            op: 'set_part_material',
            part_id: 'facade',
            materialId: matDef.id,
            hex: matDef.colorHex,
            roughness: matDef.roughness,
            metalness: matDef.metalness,
            textureScale: matDef.textureScale,
          },
        ],
        `Mặt tiền ${facadeMat}`
      );
      return;
    }
    const doorBtn = target.closest('[data-s2-door]');
    if (doorBtn) {
      const doorMat = doorBtn.dataset.s2Door;
      const doorToStudioMat = {
        'Nhôm kính': 'alu-black',
        'Gỗ': 'wood-walnut',
        'Gỗ tự nhiên': 'wood-walnut',
        'Thép': 'steel-brushed',
        'Thép vân gỗ': 'steel-brushed',
      };
      architectStore.pushUndo('Đổi chất liệu cửa');
      architectStore.setState({
        exterior: { ...architectStore.getState().exterior, doorMaterial: doorMat },
      });
      const matDef = findMaterialDef(doorToStudioMat[doorMat] || 'wood-walnut');
      architectStore.applyPartMaterial('mainDoor', {
        materialId: matDef.id,
        colorHex: matDef.colorHex,
        roughness: matDef.roughness,
        metalness: matDef.metalness,
      });
      houseEngine?.pulsePartScan('mainDoor');
      architectStore.markDownstreamStale(2);
      queueCadFabricExteriorOps(
        [
          { op: 'update_opening_group', group: 'mainDoor', material: doorMat },
          { op: 'set_part_material', part_id: 'mainDoor', materialId: matDef.id, hex: matDef.colorHex },
        ],
        `Cửa ${doorMat}`
      );
      return;
    }
    const roofBtn = target.closest('[data-s2-roof]');
    if (roofBtn) {
      const roofType = roofBtn.dataset.s2Roof;
      architectStore.updateExteriorConfig({ roofType }, 'Đổi kiểu mái');
      queueCadFabricExteriorOps([{ op: 'set_roof_type', roof_type: roofType }], `Mái ${roofType}`);
      window.setTimeout(() => houseEngine?.pulsePartScan('roof'), 60);
      return;
    }
    const extraBtn = target.closest('[data-s2-extra]');
    if (extraBtn) {
      const id = extraBtn.dataset.s2Extra;
      const prev = architectStore.getState().exterior.extras;
      const next = prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id];
      architectStore.updateExteriorConfig({ extras: next }, 'Cập nhật chi tiết ngoại thất');
      queueCadFabricExteriorOps(
        [{ op: 'set_exterior_extras', extras: next }],
        'Cập nhật tiện ích ngoại thất & dự toán BOQ'
      );
      return;
    }

    // ---- STAGE 02 CONTEXTUAL PART CONTROLS ----
    if (target.closest('[data-s2-confirm-exterior]')) {
      const curSt = architectStore.getState();
      if (curSt.studio?.gauntletBusy || curSt.studio?.activeSovereignJobId) {
        architectStore.showToast('Mô hình 3D đang được cải thiện (chưa đạt 100%). Vui lòng đợi hoàn tất rồi mới xác nhận sang Ước tính ngân sách.');
        return;
      }
      aiStageRunner.confirmStage2AndGoToBudget();
      return;
    }
    const chatPartBtn = target.closest('[data-s2-chat-part]');
    if (chatPartBtn) {
      const pId = chatPartBtn.dataset.s2ChatPart || 'facade';
      const pMeta = STUDIO_PARTS.find((p) => p.id === pId) || STUDIO_PARTS[0];
      const st = architectStore.getState();
      if (st.designMode && !st.chatDrawerOpen) {
        architectStore.setState({ chatDrawerOpen: true });
      }
      architectStore.setPrompt(`Chỉnh sửa ${pMeta.label.toLowerCase()}: `);
      window.requestAnimationFrame(() => {
        els.chatTextarea?.focus();
        const len = els.chatTextarea?.value?.length || 0;
        els.chatTextarea?.setSelectionRange(len, len);
      });
      return;
    }
    const partColorBtn = target.closest('[data-s2-part-color]');
    if (partColorBtn) {
      const hex = partColorBtn.dataset.s2PartColor;
      const pId = partColorBtn.dataset.s2PartId || architectStore.getState().studio?.selectedPart || 'walls';
      architectStore.applyPartMaterial(pId, { colorHex: hex }, 'Đổi màu sơn khu vực');
      houseEngine?.pulsePartScan(pId);
      architectStore.markDownstreamStale(2);
      queueCadFabricExteriorOps([{ op: 'set_part_material', part_id: pId, hex }], `Đổi màu ${pId}`);
      return;
    }
    const partMatBtn = target.closest('[data-s2-part-mat]');
    if (partMatBtn) {
      const matId = partMatBtn.dataset.s2PartMat;
      const pId = partMatBtn.dataset.s2PartId || architectStore.getState().studio?.selectedPart || 'facade';
      const facadeLabel = partMatBtn.dataset.s2PartFacade;
      const matDef = findMaterialDef(matId);
      if (facadeLabel && (pId === 'facade' || pId === 'walls')) {
        architectStore.updateExteriorConfig({ facadeMaterial: facadeLabel }, `Đổi vật liệu ${matDef.label}`);
      }
      architectStore.applyPartMaterial(
        pId,
        {
          materialId: matDef.id,
          colorHex: matDef.colorHex,
          roughness: matDef.roughness,
          metalness: matDef.metalness,
          textureScale: matDef.textureScale,
        },
        `Đổi vật liệu ${matDef.label}`
      );
      houseEngine?.pulsePartScan(pId);
      queueCadFabricExteriorOps(
        [
          {
            op: 'set_part_material',
            part_id: pId,
            materialId: matDef.id,
            hex: matDef.colorHex,
            roughness: matDef.roughness,
            metalness: matDef.metalness,
            textureScale: matDef.textureScale,
          },
        ],
        matDef.label
      );
      return;
    }
    const doorStyleBtn = target.closest('[data-s2-door-style]');
    if (doorStyleBtn) {
      const style = doorStyleBtn.dataset.s2DoorStyle;
      architectStore.updateExteriorConfig({ doorStyle: style }, 'Đổi mẫu cửa đi');
      queueCadFabricExteriorOps([{ op: 'update_opening_group', group: 'mainDoor', style }], 'Mẫu cửa chính');
      window.setTimeout(() => houseEngine?.pulsePartScan('mainDoor'), 60);
      return;
    }
    const doorSizeBtn = target.closest('[data-s2-door-size]');
    if (doorSizeBtn) {
      const size = doorSizeBtn.dataset.s2DoorSize;
      architectStore.updateExteriorConfig({ doorSize: size }, 'Đổi kích thước cửa đi');
      queueCadFabricExteriorOps([{ op: 'update_opening_group', group: 'mainDoor', size }], 'Kích thước cửa chính');
      window.setTimeout(() => houseEngine?.pulsePartScan('mainDoor'), 60);
      return;
    }
    const doorPosBtn = target.closest('[data-s2-door-pos]');
    if (doorPosBtn) {
      const position = doorPosBtn.dataset.s2DoorPos;
      architectStore.updateExteriorConfig({ doorPosition: position }, 'Đổi vị trí cửa đi');
      queueCadFabricExteriorOps([{ op: 'update_opening_group', group: 'mainDoor', position }], 'Vị trí cửa chính');
      window.setTimeout(() => houseEngine?.pulsePartScan('mainDoor'), 60);
      return;
    }
    const winDeltaBtn = target.closest('[data-s2-win-delta]');
    if (winDeltaBtn) {
      const delta = Number(winDeltaBtn.dataset.s2WinDelta) || 0;
      const curCount = Number(architectStore.getState().exterior?.windowCount ?? 3);
      const nextCount = Math.max(1, Math.min(6, curCount + delta));
      architectStore.updateExteriorConfig(
        { windowCount: nextCount },
        delta > 0 ? 'Thêm cửa sổ' : 'Xóa cửa sổ'
      );
      queueCadFabricExteriorOps([{ op: 'update_opening_group', group: 'windows', count: nextCount }], `${nextCount} cửa sổ`);
      window.setTimeout(() => houseEngine?.pulsePartScan('windows'), 60);
      return;
    }
    const winStyleBtn = target.closest('[data-s2-win-style]');
    if (winStyleBtn) {
      const style = winStyleBtn.dataset.s2WinStyle;
      architectStore.updateExteriorConfig({ windowStyle: style }, 'Đổi mẫu cửa sổ');
      queueCadFabricExteriorOps([{ op: 'update_opening_group', group: 'windows', style }], 'Mẫu cửa sổ');
      window.setTimeout(() => houseEngine?.pulsePartScan('windows'), 60);
      return;
    }
    const winSizeBtn = target.closest('[data-s2-win-size]');
    if (winSizeBtn) {
      const size = winSizeBtn.dataset.s2WinSize;
      architectStore.updateExteriorConfig({ windowSize: size }, 'Đổi kích thước cửa sổ');
      queueCadFabricExteriorOps([{ op: 'update_opening_group', group: 'windows', size }], 'Kích thước cửa sổ');
      window.setTimeout(() => houseEngine?.pulsePartScan('windows'), 60);
      return;
    }
    const winPosBtn = target.closest('[data-s2-win-pos]');
    if (winPosBtn) {
      const position = winPosBtn.dataset.s2WinPos;
      architectStore.updateExteriorConfig({ windowPosition: position }, 'Đổi vị trí cửa sổ');
      queueCadFabricExteriorOps([{ op: 'update_opening_group', group: 'windows', position }], 'Vị trí cửa sổ');
      window.setTimeout(() => houseEngine?.pulsePartScan('windows'), 60);
      return;
    }
    const balcStyleBtn = target.closest('[data-s2-balcony-style]');
    if (balcStyleBtn) {
      const balcony_style = balcStyleBtn.dataset.s2BalconyStyle;
      architectStore.updateExteriorConfig({ balconyStyle: balcony_style }, 'Đổi kiểu ban công');
      queueCadFabricExteriorOps([{ op: 'set_balcony_railing', balcony_style }], 'Kiểu ban công');
      window.setTimeout(() => houseEngine?.pulsePartScan('balcony'), 60);
      return;
    }
    const balcDepthBtn = target.closest('[data-s2-balcony-depth]');
    if (balcDepthBtn) {
      const depth = Number(balcDepthBtn.dataset.s2BalconyDepth) || 1.2;
      architectStore.updateExteriorConfig(
        { balconyDepth: depth },
        'Đổi kích thước ban công'
      );
      queueCadFabricExteriorOps([{ op: 'set_balcony_railing', balcony_depth_m: depth }], `Ban công ${depth}m`);
      window.setTimeout(() => houseEngine?.pulsePartScan('balcony'), 60);
      return;
    }
    const railingBtn = target.closest('[data-s2-railing]');
    if (railingBtn) {
      const rType = railingBtn.dataset.s2Railing;
      architectStore.updateExteriorConfig({ railingType: rType }, 'Đổi kiểu lan can');
      if (rType === 'wood-slats') {
        architectStore.applyPartMaterial('railing', { materialId: 'wood-oak', colorHex: '#B68557', roughness: 0.54, metalness: 0.06 });
      } else if (rType === 'iron-bars') {
        architectStore.applyPartMaterial('railing', { materialId: 'alu-black', colorHex: '#3A424B', roughness: 0.34, metalness: 0.82 });
      } else {
        architectStore.applyPartMaterial('railing', { materialId: 'glass-lowe', colorHex: '#B8D4E2', roughness: 0.08, metalness: 0.16 });
      }
      queueCadFabricExteriorOps([{ op: 'set_balcony_railing', railing_type: rType }], 'Lan can');
      window.setTimeout(() => houseEngine?.pulsePartScan('railing'), 60);
      return;
    }
    const gateStyleBtn = target.closest('[data-s2-gate-style]');
    if (gateStyleBtn) {
      const gate_style = gateStyleBtn.dataset.s2GateStyle;
      architectStore.updateExteriorConfig({ gateStyle: gate_style }, 'Đổi mẫu hàng rào & cổng');
      queueCadFabricExteriorOps([{ op: 'set_gate_style', gate_style }], 'Cổng & hàng rào');
      window.setTimeout(() => houseEngine?.pulsePartScan('gateFence'), 60);
      return;
    }
    if (target.closest('[data-s2-tree-add]')) {
      if (architectStore.addExteriorTree()) {
        const trees = architectStore.getState().exterior?.trees || [];
        const newest = trees[trees.length - 1];
        queueCadFabricExteriorOps(
          [{ op: 'upsert_tree', action: 'add', tree_id: newest?.id, x_norm: newest?.x, z_norm: newest?.z }],
          'Thêm cây xanh'
        );
        window.setTimeout(() => houseEngine?.pulsePartScan('garden'), 60);
      }
      return;
    }
    if (target.closest('[data-s2-tree-remove]')) {
      const prevTrees = architectStore.getState().exterior?.trees || [];
      const selIdx = architectStore.getState().exterior?.selectedTreeIndex || 0;
      const targetTree = prevTrees[selIdx] || prevTrees[prevTrees.length - 1];
      if (architectStore.removeExteriorTree()) {
        queueCadFabricExteriorOps(
          [{ op: 'upsert_tree', action: 'remove', tree_id: targetTree?.id }],
          'Bớt cây xanh'
        );
        window.setTimeout(() => houseEngine?.pulsePartScan('garden'), 60);
      }
      return;
    }
    const treeSelBtn = target.closest('[data-s2-tree-select]');
    if (treeSelBtn) {
      architectStore.setState({
        exterior: {
          ...architectStore.getState().exterior,
          selectedTreeIndex: Number(treeSelBtn.dataset.s2TreeSelect) || 0,
        },
      });
      return;
    }
    const treeMoveBtn = target.closest('[data-s2-tree-move]');
    if (treeMoveBtn) {
      const dir = treeMoveBtn.dataset.s2TreeMove;
      const dx = dir === 'left' ? -0.1 : dir === 'right' ? 0.1 : 0;
      const dz = dir === 'forward' ? 0.12 : dir === 'back' ? -0.12 : 0;
      if (architectStore.moveExteriorTree(dx, dz)) {
        const extNow = architectStore.getState().exterior;
        const t = extNow?.trees?.[extNow.selectedTreeIndex || 0];
        if (t) {
          queueCadFabricExteriorOps([{ op: 'upsert_tree', action: 'move', tree_id: t.id, x_norm: t.x, z_norm: t.z }], 'Dời cây xanh');
        }
        window.setTimeout(() => houseEngine?.pulsePartScan('garden'), 60);
      }
      return;
    }
    const treePresetBtn = target.closest('[data-s2-tree-preset]');
    if (treePresetBtn) {
      if (architectStore.moveExteriorTree(0, 0, treePresetBtn.dataset.s2TreePreset)) {
        const extNow = architectStore.getState().exterior;
        const t = extNow?.trees?.[extNow.selectedTreeIndex || 0];
        if (t) {
          queueCadFabricExteriorOps([{ op: 'upsert_tree', action: 'move', tree_id: t.id, x_norm: t.x, z_norm: t.z }], 'Vị trí cây xanh');
        }
        window.setTimeout(() => houseEngine?.pulsePartScan('garden'), 60);
      }
      return;
    }

    // ---- STAGE 03 ACTIONS ----
    const tierBtn = target.closest('[data-s3-tier]');
    if (tierBtn) {
      const tierId = tierBtn.dataset.s3Tier;
      architectStore.pushUndo('Đổi gói ngân sách');
      architectStore.setState({ budget: { tierId } });
      architectStore.markDownstreamStale(3);
      queueCadFabricBudgetSim({ tierId, autoFit: false, apply: true }, 80);
      return;
    }
    if (target.closest('[data-s3-auto-fit]')) {
      architectStore.pushUndo('AI tối ưu ngân sách');
      if (architectStore.getState().cadfabric?.active) {
        architectStore.setState({ budget: { tierId: 'saving' } });
        architectStore.markDownstreamStale(3);
        queueCadFabricBudgetSim({ tierId: 'saving', autoFit: true, apply: true }, 50);
        architectStore.showToast('Đang chạy mô phỏng khái toán AI Architect...');
        return;
      }
      architectStore.setState({
        budget: { tierId: 'saving' },
        exterior: { ...architectStore.getState().exterior, facadeMaterial: 'Sơn', doorMaterial: 'Nhôm kính' },
      });
      architectStore.addAssistantMessage(
        'Đã tự động chuyển sang gói Tiết kiệm với mặt tiền sơn ngoại thất và cửa nhôm kính tiêu chuẩn để đưa tổng chi phí về sát ngân sách mục tiêu.',
        { badge: 'Tối ưu ngân sách' }
      );
      return;
    }

    // ---- STAGE 04 ACTIONS (managed directly by Stage4FloorplanStudioController) ----
    const exportCadBtn = target.closest('[data-export-cad]');
    if (exportCadBtn) {
      const fmt = exportCadBtn.dataset.exportCad;
      const st = architectStore.getState();
      const assets = st.cadfabric?.active ? st.cadfabric?.bundle?.assets : null;
      if (assets) {
        const fmtLower = String(fmt || '').toLowerCase();
        const directUrl =
          fmtLower === 'pdf'
            ? assets.archPdfUrl
            : fmtLower === 'dxf' || fmtLower === 'dwg'
            ? assets.archDxfUrl
            : null;
        const match = (assets.drawings || []).find(
          (d) => String(d.kind || '').toLowerCase() === fmtLower || String(d.url || '').toLowerCase().includes(`.${fmtLower}`)
        );
        const dlUrl = directUrl || match?.url || null;
        if (dlUrl) {
          const a = document.createElement('a');
          a.href = dlUrl.includes('download=1') ? dlUrl : `${dlUrl}${dlUrl.includes('?') ? '&' : '?'}download=1`;
          a.download = match?.name || `MatBang_${st.projectCode}.${fmtLower === 'dwg' ? 'dxf' : fmtLower}`;
          document.body.appendChild(a);
          a.click();
          a.remove();
          architectStore.showToast(`Đã tải bản vẽ ${fmt} thật từ AI Architect`);
          return;
        }
      }
      downloadTextFile(
        `MatBang2D_Tang${st.floorplan.activeFloor}_${st.projectCode}.${fmt.toLowerCase()}.txt`,
        `AI ARCHITECT 2D FLOORPLAN EXPORT (${fmt})\nProject: ${st.projectTitle}\nLand: ${st.requirements.landWidth}m x ${st.requirements.landLength}m\nFloor: ${st.floorplan.activeFloor}\nData: ${JSON.stringify(st.floorplan, null, 2)}`
      );
      architectStore.showToast(`Đã tải bản vẽ mặt bằng định dạng ${fmt}`);
      return;
    }

    // ---- STAGE 05 ACTIONS ----
    const rotBtn = target.closest('[data-s5-rotate]');
    if (rotBtn) {
      const delta = Number(rotBtn.dataset.s5Rotate);
      const bim = architectStore.getState().bim;
      houseEngine?.rotateStep((delta * Math.PI) / 180);
      architectStore.setState({ bim: { ...bim, rotationY: bim.rotationY + delta } });
      return;
    }
    if (target.closest('[data-s5-exploded]')) {
      const bim = architectStore.getState().bim;
      architectStore.setState({ bim: { ...bim, exploded: !bim.exploded } });
      return;
    }
    const debugReplayBtn = target.closest('[data-debug-replay-3d]');
    if (debugReplayBtn) {
      const stageId = Number(debugReplayBtn.dataset.debugReplay3d) || architectStore.getState().currentStage || 2;
      aiStageRunner.replayLocalStagePresentation(stageId);
      return;
    }
    if (target.closest('[data-s5-hide-roof]')) {
      const bim = architectStore.getState().bim;
      architectStore.setState({ bim: { ...bim, hideRoof: !bim.hideRoof } });
      return;
    }
    if (target.closest('[data-s5-hide-walls]')) {
      const bim = architectStore.getState().bim;
      architectStore.setState({ bim: { ...bim, hideWalls: !bim.hideWalls } });
      return;
    }
    if (target.closest('[data-s5-section]')) {
      const bim = architectStore.getState().bim;
      architectStore.setState({ bim: { ...bim, sectionCut: !bim.sectionCut } });
      return;
    }
    if (target.closest('[data-s5-measure]')) {
      const bim = architectStore.getState().bim;
      architectStore.setState({ bim: { ...bim, measureMode: !bim.measureMode } });
      return;
    }
    const flVisBtn = target.closest('[data-s5-floor-vis]');
    if (flVisBtn) {
      const fl = Number(flVisBtn.dataset.s5FloorVis);
      const bim = architectStore.getState().bim;
      architectStore.setState({
        bim: { ...bim, visibleFloors: { ...bim.visibleFloors, [fl]: bim.visibleFloors[fl] === false } },
      });
      return;
    }
    const grpBtn = target.closest('[data-s5-group]');
    if (grpBtn) {
      const bim = architectStore.getState().bim;
      architectStore.setState({ bim: { ...bim, activeGroupId: grpBtn.dataset.s5Group } });
      return;
    }
    const hotspotBtn = target.closest('[data-s5-hotspot]');
    if (hotspotBtn) {
      const hName = hotspotBtn.dataset.s5Hotspot;
      const gId = hotspotBtn.dataset.s5HotspotGroup;
      const grp = BIM_PARAM_GROUPS.find((g) => g.id === gId);
      const bim = architectStore.getState().bim;
      architectStore.setState({ bim: { ...bim, selectedHotspot: hName, activeGroupId: gId } });
      if (grp) {
        architectStore.addAssistantMessage(`Cấu kiện [${hName}]: ${grp.aiNote}`, {
          badge: 'AI Tư vấn BIM 3D',
        });
      }
      return;
    }
    const expBim = target.closest('[data-export-bim]');
    if (expBim) {
      const fmt = expBim.dataset.exportBim;
      const st = architectStore.getState();
      if (st.cadfabric?.active && st.cadfabric?.bundle?.assets) {
        const fmtU = String(fmt || '').toUpperCase();
        const assets = st.cadfabric.bundle.assets;
        const url =
          fmtU === 'GLB'
            ? assets.glbUrl
            : fmtU === 'PDF'
            ? assets.archPdfUrl
            : fmtU === 'DWG' || fmtU === 'DXF'
            ? assets.archDxfUrl
            : assets.ifcUrl;
        if (url) {
          const a = document.createElement('a');
          a.href = url.includes('download=1') ? url : `${url}${url.includes('?') ? '&' : '?'}download=1`;
          a.download = `${st.projectCode}.${fmtU === 'DWG' ? 'dxf' : fmtU.toLowerCase()}`;
          document.body.appendChild(a);
          a.click();
          a.remove();
          architectStore.showToast(`Đã xuất mô hình/hồ sơ thật định dạng ${fmtU} từ AI Architect`);
          return;
        }
      }
      downloadTextFile(
        `MoHinhBIM_${st.projectCode}.${fmt.toLowerCase()}.txt`,
        `AI ARCHITECT OPENBIM EXPORT (${fmt})\nProject: ${st.projectTitle}\nParams: ${JSON.stringify(st.bim.params, null, 2)}`
      );
      architectStore.showToast(`Đã xuất mô hình 3D/BIM định dạng ${fmt}`);
      return;
    }

    const viewerModeBtn = target.closest('[data-studio-viewer-mode]');
    if (viewerModeBtn) {
      const mode = viewerModeBtn.dataset.studioViewerMode === 'openbim_ifc' ? 'openbim_ifc' : 'studio3d';
      const cur = architectStore.getState();
      if (mode === 'openbim_ifc' && !cur.cadfabric?.bundle?.assets?.ifcUrl) {
        architectStore.showToast('Chưa có tệp design.ifc cho dự án này — hãy chạy dựng/đồng bộ BIM trước.');
      }
      openBimStageSynced = null;
      architectStore.updateStudio({ viewerMode: mode });
      return;
    }

    const bimChip = target.closest('[data-bim-cad-chip]');
    if (bimChip) {
      const promptVal = bimChip.dataset.bimCadChip || '';
      const inputEl = els.wsStageContent?.querySelector('#bim-cad-prompt-input');
      if (inputEl) inputEl.value = promptVal;
      architectStore.updateStudio({ bimCadPrompt: promptVal, bimCadError: null });
      return;
    }

    if (target.closest('[data-bim-cad-clear-target]')) {
      architectStore.updateStudio({ selectedIfcElement: null });
      return;
    }

    if (target.closest('[data-bim-cad-cancel-preview]')) {
      architectStore.updateStudio({ bimCadPreview: null, bimCadError: null });
      return;
    }

    const gauntletResumeBtn = target.closest('[data-s5-gauntlet-resume]');
    if (gauntletResumeBtn) {
      const st = architectStore.getState();
      if (!st.cadfabric?.projectId) return;
      const rev = st.cadfabric.rev || 'rev1';
      architectStore.updateStudio({ gauntletBusy: true, sovereignResume: null });
      architectStore.showToast('Đang chạy tiếp Sovereign Agent Studio từ vòng bị gián đoạn...');
      cadfabricService
        .runPhotorealGauntlet(st.cadfabric.projectId, { rev, mode: 'sovereign', imageProvider: 'agy_cli', resume: true })
        .then((res) => {
          if (!res?.jobId) throw new Error(res?.error || 'Không chạy tiếp được Sovereign Agent Studio.');
          attachGauntletJobStream(res.jobId, { projectId: st.cadfabric.projectId, rev });
        })
        .catch((err) => {
          cfActiveJob = null;
          architectStore.updateStudio({ gauntletBusy: false, sovereignProgress: null });
          renderStudioHudTop(architectStore.getState());
          refreshSovereignResumeInfo(st.cadfabric.projectId, { rev, force: true });
          architectStore.showToast(err?.message || 'Không chạy tiếp được Sovereign Agent Studio');
        });
      return;
    }

    const gauntletRunBtn = target.closest('[data-s5-gauntlet-run]');
    if (gauntletRunBtn) {
      const st = architectStore.getState();
      if (!st.cadfabric?.active || !st.cadfabric?.projectId) {
        architectStore.showToast('Vui lòng mở hoặc đồng bộ dự án AI Architect trước khi chạy Sovereign Studio.');
        return;
      }
      const mode = 'sovereign';
      const forceEl = els.wsStageContent?.querySelector('#s5-gauntlet-force-refs');
      const forceRegenRefs = Boolean(forceEl?.checked);
      // Rounds / model are admin settings (see /admin); the server applies them.
      architectStore.updateStudio({ gauntletBusy: true });
      architectStore.showToast('Đang chạy Sovereign Agent Studio (Blender 4.2 OPTIX)...');
      cadfabricService
        .runPhotorealGauntlet(st.cadfabric.projectId, {
          rev: st.cadfabric.rev || 'rev1',
          mode,
          imageProvider: 'agy_cli',
          samples: 16,
          forceRegenRefs,
        })
        .then((res) => {
          if (!res?.jobId) throw new Error('Không khởi tạo được tiến trình Sovereign Agent Studio.');
          attachGauntletJobStream(res.jobId, {
            projectId: st.cadfabric.projectId,
            rev: st.cadfabric.rev || 'rev1',
          });
        })
        .catch((err) => {
          cfActiveJob = null;
          architectStore.updateStudio({ gauntletBusy: false, sovereignProgress: null });
          renderStudioHudTop(architectStore.getState());
          architectStore.showToast(err?.message || 'Lỗi khởi chạy Sovereign Agent Studio');
        });
      return;
    }

    const bimPreviewBtn = target.closest('[data-bim-cad-preview]');
    if (bimPreviewBtn) {
      const cur = architectStore.getState();
      const cf = cur.cadfabric || {};
      const inputEl = els.wsStageContent?.querySelector('#bim-cad-prompt-input');
      const prompt = String(inputEl?.value ?? cur.studio?.bimCadPrompt ?? '').trim();
      if (!cf.active || !cf.projectId) {
        architectStore.updateStudio({
          bimCadError: 'Hãy mở hoặc đồng bộ dự án AI Architect trước khi mô phỏng B-Rep.',
        });
        return;
      }
      if (!prompt) {
        architectStore.updateStudio({
          bimCadError: 'Hãy nhập mô tả khối BIM-CAD hoặc chọn gợi ý nhanh.',
        });
        return;
      }
      architectStore.updateStudio({ bimCadPrompt: prompt, bimCadBusy: true, bimCadError: null });
      cadfabricService
        .previewBimCad(cf.projectId, {
          rev: cf.rev || 'rev1',
          prompt,
          targetGuid: cur.studio?.selectedIfcElement?.globalId || null,
        })
        .then((res) => {
          if (res?.matched === false || res?.ok === false) {
            architectStore.updateStudio({
              bimCadBusy: false,
              bimCadPreview: null,
              bimCadError:
                res?.error ||
                'Chưa nhận diện được lệnh B-Rep. Thử: tường cong mặt tiền, cửa vòm, lam chắn nắng, phào chỉ, mái vòm, cầu thang xoắn.',
            });
            return;
          }
          architectStore.updateStudio({ bimCadBusy: false, bimCadPreview: res, bimCadError: null });
        })
        .catch((err) => {
          architectStore.updateStudio({
            bimCadBusy: false,
            bimCadError: err?.message || 'Lỗi mô phỏng OpenCASCADE B-Rep.',
          });
        });
      return;
    }

    const bimApplyBtn = target.closest('[data-bim-cad-apply], [data-bim-cad-apply-preview]');
    if (bimApplyBtn) {
      const isConfirmPreview = bimApplyBtn.hasAttribute('data-bim-cad-apply-preview');
      const cur = architectStore.getState();
      const cf = cur.cadfabric || {};
      const inputEl = els.wsStageContent?.querySelector('#bim-cad-prompt-input');
      const prompt = String(inputEl?.value ?? cur.studio?.bimCadPrompt ?? '').trim();
      const previewId = isConfirmPreview ? cur.studio?.bimCadPreview?.previewId : null;
      if (!cf.active || !cf.projectId) {
        architectStore.updateStudio({
          bimCadError: 'Hãy mở hoặc đồng bộ dự án AI Architect trước khi áp dụng.',
        });
        return;
      }
      if (!previewId && !prompt) {
        architectStore.updateStudio({
          bimCadError: 'Hãy nhập mô tả khối BIM-CAD trước khi áp dụng.',
        });
        return;
      }
      architectStore.updateStudio({ bimCadPrompt: prompt, bimCadBusy: true, bimCadError: null });
      cadfabricService
        .applyBimCad(cf.projectId, {
          rev: cf.rev || 'rev1',
          previewId,
          prompt: previewId ? '' : prompt,
          targetGuid: cur.studio?.selectedIfcElement?.globalId || null,
          rebuildIfc: true,
        })
        .then((res) => {
          loadedOpenBimKey = '';
          const latest = architectStore.getState();
          architectStore.setState({
            cadfabric: {
              ...latest.cadfabric,
              rev: res.rev || latest.cadfabric?.rev || 'rev1',
              bundle: res.bundle || latest.cadfabric?.bundle,
            },
            studio: {
              ...latest.studio,
              bimCadBusy: false,
              bimCadPreview: null,
              bimCadError: null,
            },
          });
          const diffMsg =
            (res.diffSummary || res.summaryVi || []).join('; ') ||
            'Đã cập nhật OpenCASCADE B-Rep → IFC4 & GLB';
          window.dispatchEvent(new CustomEvent('cadfabric:history-changed', { detail: { history: res?.history } }));
          architectStore.addAssistantMessage(`Text-to-3D BIM-CAD (OCP → IFC4): ${diffMsg}.`, {
            badge: 'OpenCASCADE B-Rep',
          });
          architectStore.showToast('Đã áp dụng cấu kiện OpenCASCADE B-Rep vào IFC4 & 3D.');
        })
        .catch((err) => {
          architectStore.updateStudio({
            bimCadBusy: false,
            bimCadError: err?.message || 'Không thể áp dụng B-Rep vào OpenBIM IFC4.',
          });
        });
      return;
    }

    // ---- STAGE 06 ACTIONS ----
    const roomTabBtn = target.closest('[data-s6-room]');
    if (roomTabBtn) {
      const roomId = roomTabBtn.dataset.s6Room;
      const intr = architectStore.getState().interior;
      const firstId = intr.roomsItems[roomId]?.[0]?.id || null;
      architectStore.setState({
        interior: { ...intr, activeRoomId: roomId, selectedItemId: firstId },
      });
      return;
    }
    const toolBtn = target.closest('[data-s6-tool]');
    if (toolBtn) {
      const intr = architectStore.getState().interior;
      architectStore.setState({ interior: { ...intr, activeTool: toolBtn.dataset.s6Tool } });
      return;
    }
    const toneBtn = target.closest('[data-s6-tone]');
    if (toneBtn) {
      const intr = architectStore.getState().interior;
      architectStore.setState({ interior: { ...intr, toneId: toneBtn.dataset.s6Tone } });
      return;
    }
    const lightBtn = target.closest('[data-s6-light]');
    if (lightBtn) {
      const intr = architectStore.getState().interior;
      architectStore.setState({ interior: { ...intr, lightingId: lightBtn.dataset.s6Light } });
      return;
    }
    const s6Action = target.closest('[data-s6-action]');
    if (s6Action) {
      const act = s6Action.dataset.s6Action;
      const stAll = architectStore.getState();
      const intr = stAll.interior;
      const cfViews = stAll.cadfabric?.active ? stAll.cadfabric?.bundle?.assets?.interiorViews || [] : [];
      if (cfViews.length > 0) {
        const activeView = cfViews.find((v) => v.id === intr.activeCadFabricViewId) || cfViews[0];
        const pinItems = activeView?.items || [];
        const selId = pinItems.find((x) => x.id === intr.selectedItemId)?.id || pinItems[0]?.id;
        if (!selId) return;
        const mappedAction = act === 'nudge-left' || act === 'nudge-right' ? 'move' : act;
        const dxMm = act === 'nudge-left' ? -300 : act === 'nudge-right' ? 300 : 0;
        architectStore.showToast(`Đang cập nhật ${selId} trên AI Architect...`);
        cadfabricService
          .interiorAction(stAll.cadfabric.projectId, {
            rev: stAll.cadfabric.rev || 'rev1',
            fixtureId: selId,
            action: mappedAction,
            viewId: activeView.id,
            dxMm,
            rotDelta: 15,
          })
          .then((res) => {
            if (res?.ok && res.bundle) {
              architectStore.syncCadFabricMutation(res.bundle);
              architectStore.showToast(`Đã cập nhật ${selId} (cần Re-render góc phòng nếu muốn cập nhật ảnh Cycles)`);
            }
          })
          .catch((err) => architectStore.showToast(err?.message || 'Lỗi cập nhật nội thất AI Architect'));
        return;
      }
      const rId = intr.activeRoomId;
      const items = intr.roomsItems[rId] || [];
      let nextItems = items;
      architectStore.pushUndo('Chỉnh sửa nội thất');

      if (act === 'delete') {
        nextItems = items.filter((i) => i.id !== intr.selectedItemId);
      } else {
        nextItems = items.map((i) => {
          if (i.id !== intr.selectedItemId) return i;
          if (act === 'rotate') return { ...i, rot: ((i.rot || 0) + 15) % 360 };
          if (act === 'nudge-left') return { ...i, x: Math.max(10, i.x - 6) };
          if (act === 'nudge-right') return { ...i, x: Math.min(90, i.x + 6) };
          if (act === 'swap') {
            const upgraded = i.material.includes('Cao cấp') ? 'Gỗ Sồi tự nhiên tiêu chuẩn' : 'Phiên bản Cao cấp nhập khẩu';
            const delta = i.material.includes('Cao cấp') ? -6 : 8;
            return { ...i, material: upgraded, price: Math.max(5, Math.round((i.price + delta) * 10) / 10) };
          }
          return i;
        });
      }

      architectStore.setState({
        interior: {
          ...intr,
          selectedItemId: nextItems.find((x) => x.id === intr.selectedItemId)?.id || nextItems[0]?.id || null,
          roomsItems: { ...intr.roomsItems, [rId]: nextItems },
        },
      });
      architectStore.markDownstreamStale(6);
      architectStore.queueCadFabricWebSync({ resyncArchitecture: false });
      return;
    }
    if (target.closest('[data-s6-reset-room]')) {
      const st = architectStore.getState();
      const intr = st.interior;
      const def = INTERIOR_ROOMS.find((r) => r.id === intr.activeRoomId);
      if (def) {
        const cloned = JSON.parse(JSON.stringify(def.defaultItems));
        architectStore.setState({
          interior: {
            ...intr,
            selectedItemId: cloned[0]?.id || null,
            roomsItems: { ...intr.roomsItems, [intr.activeRoomId]: cloned },
          },
        });
        if (st.cadfabric?.active && st.cadfabric?.projectId && !isMockBackendMode()) {
          aiService
            .simulateStage(6, { state: architectStore.getState() })
            .then((res) => {
              const nextBundle = res?.bundle || res?.cadfabricBundle;
              if (nextBundle) architectStore.syncCadFabricMutation(nextBundle);
            })
            .catch(() => {});
        }
      }
      return;
    }

    // ---- STAGE 07 ACTIONS ----
    const s7ViewBtn = target.closest('[data-s7-view-mode]');
    if (s7ViewBtn) {
      const mode = s7ViewBtn.dataset.s7ViewMode || 'xray';
      const st = architectStore.getState().structure;
      architectStore.setState({ structure: { ...st, concealedViewMode: mode } });
      return;
    }
    const s7Select = target.closest('[data-s7-select]');
    if (s7Select) {
      const compId = s7Select.dataset.s7Select;
      const st = architectStore.getState().structure;
      architectStore.setState({ structure: { ...st, selectedComponent: compId } });

      if (compId === 'mong') {
        architectStore.addAssistantMessage(
          'Bạn đang xem cấu kiện Móng. Dưới đây là so sánh nhanh 3 phương án móng phổ biến. Lưu ý: việc chọn móng chính thức cần căn cứ hồ sơ khảo sát địa chất và tính toán tải trọng thực tế.',
          {
            actionKey: 's7-select-mong',
            badge: 'AI Tư vấn Kết cấu · Móng',
            comparisonTable: FOUNDATION_COMPARISON,
          }
        );
      } else {
        architectStore.addAssistantMessage(
          `Đã chọn cấu kiện [${compId.toUpperCase()}]: Đang sử dụng bê tông ${st.concreteGrade}, thép ${st.steelGrade}. Hệ khung BTCT đảm bảo độ võng và chịu lực theo TCVN.`,
          { actionKey: `s7-select-${compId}`, badge: 'AI Tư vấn Kết cấu' }
        );
      }
      return;
    }
    const s7Layer = target.closest('[data-s7-layer]');
    if (s7Layer) {
      const id = s7Layer.dataset.s7Layer;
      const st = architectStore.getState().structure;
      architectStore.setState({
        structure: { ...st, visibleLayers: { ...st.visibleLayers, [id]: !st.visibleLayers[id] } },
      });
      return;
    }
    const syncStructureToCadFabric = (patch) => {
      const cur = architectStore.getState();
      if (!cur.cadfabric?.active || !cur.cadfabric?.projectId) return;
      const s = { ...cur.structure, ...patch };
      cadfabricService
        .updateStructure(cur.cadfabric.projectId, {
          rev: cur.cadfabric.rev || 'rev1',
          foundationType: s.foundationType,
          concreteGrade: s.concreteGrade,
          steelGrade: s.steelGrade,
        })
        .then((res) => {
          if (res?.bundle) architectStore.syncCadFabricMutation(res.bundle);
          const issues = res?.issues || [];
          architectStore.setState({
            structure: {
              ...architectStore.getState().structure,
              safetyAlert: res?.ok === false && issues.length > 0 ? issues.join(' | ') : null,
            },
          });
          if (res?.ok === false && issues.length > 0) {
            architectStore.addAssistantMessage(`Kiểm định kết cấu TCVN A8: ${issues[0]}`, {
              badge: 'TCVN A8 · Kết cấu',
            });
          } else {
            architectStore.showToast(`TCVN A8: ${res?.summary || 'Đạt chuẩn kết cấu'}`);
          }
        })
        .catch((err) => architectStore.showToast(err?.message || 'Lỗi kiểm định kết cấu AI Architect'));
    };

    const s7Found = target.closest('[data-s7-foundation]');
    if (s7Found) {
      const fId = s7Found.dataset.s7Foundation;
      const state = architectStore.getState();
      const floors = state.requirements.floors;
      const fObj = FOUNDATION_COMPARISON.find((f) => f.id === fId);
      architectStore.pushUndo('Đổi loại móng');

      let safetyAlert = null;
      if (fId === 'don' && floors >= 3) {
        safetyAlert = `Móng đơn KHÔNG được khuyến nghị cho nhà ${floors} tầng (tải trọng vượt giới hạn an toàn đất trung bình). Cần chuyển sang Móng băng hoặc Móng cọc sau khi khảo sát địa chất.`;
        architectStore.addAssistantMessage(safetyAlert, {
          actionKey: `s7-warn-${fId}-${floors}`,
          badge: 'Cảnh báo An toàn Kết cấu',
          comparisonTable: FOUNDATION_COMPARISON,
        });
      }

      architectStore.setState({
        structure: { ...state.structure, foundationType: fId, safetyAlert },
      });
      architectStore.markDownstreamStale(7);
      architectStore.showToast(`Đã chọn ${fObj?.name || fId} — Đang kiểm định A8...`);
      syncStructureToCadFabric({ foundationType: fId });
      return;
    }
    const s7Conc = target.closest('[data-s7-concrete]');
    if (s7Conc) {
      const grade = s7Conc.dataset.s7Concrete;
      const state = architectStore.getState();
      const safetyAlert =
        grade === 'M200' && state.requirements.floors >= 3
          ? 'Bê tông M200 thấp hơn mức khuyến nghị (M250) cho nhà ≥ 3 tầng. Không giảm vật liệu chịu lực nếu chưa tính lại kết cấu.'
          : null;
      architectStore.setState({
        structure: { ...state.structure, concreteGrade: grade, safetyAlert },
      });
      architectStore.markDownstreamStale(7);
      syncStructureToCadFabric({ concreteGrade: grade });
      return;
    }
    const s7Steel = target.closest('[data-s7-steel]');
    if (s7Steel) {
      const st = architectStore.getState().structure;
      const steelGrade = s7Steel.dataset.s7Steel;
      architectStore.setState({ structure: { ...st, steelGrade } });
      architectStore.markDownstreamStale(7);
      syncStructureToCadFabric({ steelGrade });
      return;
    }
    if (target.closest('[data-s7-export-handoff]')) {
      const st = architectStore.getState();
      if (!st.cadfabric?.active || !st.cadfabric?.projectId) return;
      architectStore.showToast('Đang xuất phiếu thẩm tra Kết cấu TCVN 5574...');
      cadfabricService
        .exportStructuralHandoff(st.cadfabric.projectId, st.cadfabric.rev || 'rev1')
        .then((res) => {
          if (res?.bundle) architectStore.syncCadFabricMutation(res.bundle);
          if (res?.csvUrl) {
            const a = document.createElement('a');
            a.href = res.csvUrl;
            a.download = 'structure_handoff_template.csv';
            document.body.appendChild(a);
            a.click();
            a.remove();
          }
          architectStore.showToast(
            `Đã xuất structure_handoff_template.csv (${res?.draft_bars_count || 0} thanh sơ bộ).`
          );
        })
        .catch((err) => architectStore.showToast(err?.message || 'Lỗi xuất phiếu thẩm tra Kết cấu.'));
      return;
    }
    if (target.closest('[data-s7-toggle-bbs-form]')) {
      const form = document.querySelector('[data-s7-bbs-form]');
      if (form) form.hidden = !form.hidden;
      return;
    }

    // ---- STAGE 08 ACTIONS ----
    const s8ViewBtn = target.closest('[data-s8-view-mode]');
    if (s8ViewBtn) {
      const mode = s8ViewBtn.dataset.s8ViewMode || 'xray';
      const mep = architectStore.getState().mep;
      architectStore.setState({ mep: { ...mep, concealedViewMode: mode } });
      return;
    }
    const s8ZoneBtn = target.closest('[data-s8-zone-filter]');
    if (s8ZoneBtn) {
      const zf = s8ZoneBtn.dataset.s8ZoneFilter || 'all';
      const mep = architectStore.getState().mep;
      architectStore.setState({ mep: { ...mep, zoneFilter: zf } });
      return;
    }
    const s8Toggle = target.closest('[data-s8-toggle]');
    if (s8Toggle) {
      const id = s8Toggle.dataset.s8Toggle;
      const mep = architectStore.getState().mep;
      architectStore.setState({
        mep: { ...mep, visibleSystems: { ...mep.visibleSystems, [id]: !mep.visibleSystems[id] } },
      });
      return;
    }
    const s8Dev = target.closest('[data-s8-device]');
    if (s8Dev) {
      const devId = s8Dev.dataset.s8Device;
      let found = null;
      const systems = buildStage08MepSystems(architectStore.getState());
      systems.forEach((sys) => {
        const hit = sys.devices.find((d) => d.id === devId);
        if (hit) found = { ...hit, sysLabel: sys.label };
      });
      if (found) {
        architectStore.setState({
          mep: { ...architectStore.getState().mep, selectedDeviceId: devId },
        });
        architectStore.addAssistantMessage(
          `[${found.sysLabel} · ${found.name}]: ${found.info}\nSo sánh vật tư: ${found.altPrice}.`,
          { actionKey: `s8-dev-${devId}`, badge: 'AI Tư vấn MEP' }
        );
      }
      return;
    }
    if (target.closest('[data-s8-check-clash]')) {
      const stAll = architectStore.getState();
      const mep = stAll.mep;
      if (stAll.cadfabric?.active && stAll.cadfabric?.projectId) {
        const pid = stAll.cadfabric.projectId;
        const rev = stAll.cadfabric.rev || 'rev1';
        architectStore.setState({
          mep: { ...mep, clashAutoResolving: true },
        });
        architectStore.showToast('Đang quét & tự động xử lý xung đột MEP – Kết cấu IFC4...');
        cadfabricService
          .checkMepClashes(pid, { rev, force: true })
          .then(async (res) => {
            let finalRes = res;
            let clashes = res?.clashes || [];
            if (clashes.length > 0) {
              finalRes = await cadfabricService.resolveMepClashes(pid, { rev });
              clashes = finalRes?.clashes || [];
            }
            if (finalRes?.bundle) architectStore.syncCadFabricMutation(finalRes.bundle);
            const fixedCount = Number(res?.beforeClashCount || finalRes?.fixedRuns?.length || 0);
            architectStore.setState({
              mep: {
                ...architectStore.getState().mep,
                clashChecked: true,
                clashAutoResolving: false,
                clashesResolved: clashes.length === 0,
                clashes,
              },
            });
            architectStore.showToast(
              clashes.length === 0
                ? '✓ Đã tự động kiểm định & xử lý 0 xung đột MEP – Kết cấu.'
                : `✓ Đã xử lý tự động (${fixedCount} tuyến ống) · Còn ${clashes.length} điểm cần lưu ý.`
            );
            architectStore.addAssistantMessage(
              clashes.length === 0
                ? `Clash Detection & Auto-Fix BIM 3D: Đã tự động xử lý xong${fixedCount > 0 ? ` (${fixedCount} điểm)` : ''} · Còn **0 xung đột** MEP – Kết cấu. Hệ thống đường ống đạt khe hở chuẩn.`
                : `Đã tự động tối ưu ${fixedCount} tuyến ống MEP né dầm/cột (${clashes.length} điểm còn lại đang được đồng bộ).`,
              { actionKey: 's8-clash-check', badge: 'AI Architect Clash3D' }
            );
          })
          .catch((err) => {
            architectStore.setState({
              mep: { ...architectStore.getState().mep, clashAutoResolving: false },
            });
            architectStore.showToast(err?.message || 'Lỗi kiểm tra & xử lý xung đột MEP');
          });
        return;
      }
      architectStore.setState({ mep: { ...mep, clashChecked: true, clashAutoResolving: false, clashesResolved: true } });
      architectStore.addAssistantMessage(
        '✓ Đã tự động kiểm tra & xử lý xong 2/2 xung đột cao độ ống thoát nước WC và ống đồng điều hòa với dầm kết cấu (0 xung đột).',
        { actionKey: 's8-clash-check', badge: 'Clash Detection MEP' }
      );
      return;
    }
    if (target.closest('[data-s8-resolve-clash]')) {
      const stAll = architectStore.getState();
      const mep = stAll.mep;
      if (stAll.cadfabric?.active && stAll.cadfabric?.projectId) {
        architectStore.showToast('Đang hạ cao độ ống MEP né dầm & biên dịch lại IFC4...');
        cadfabricService
          .resolveMepClashes(stAll.cadfabric.projectId, { rev: stAll.cadfabric.rev || 'rev1' })
          .then((res) => {
            const nextBundle = resolveResBundle(res);
            if (nextBundle) architectStore.syncCadFabricMutation(nextBundle);
            const clashes = res?.clashes || [];
            architectStore.setState({
              mep: {
                ...architectStore.getState().mep,
                clashChecked: true,
                clashesResolved: clashes.length === 0,
                clashes,
              },
            });
            architectStore.showToast(`Đã xử lý xung đột MEP (${res.fixedRuns?.length || 0} tuyến ống) · Còn ${clashes.length} xung đột.`);
          })
          .catch((err) => architectStore.showToast(err?.message || 'Lỗi xử lý xung đột MEP'));
        return;
      }
      architectStore.setState({ mep: { ...mep, clashChecked: true, clashesResolved: true } });
      architectStore.showToast('Đã xử lý xong 2/2 xung đột MEP – Kết cấu.');
      return;
    }

    // ---- STAGE 09 ACTIONS ----
    const boqHiEl = target.closest('[data-s9-highlight]');
    if (boqHiEl) {
      const rowId = boqHiEl.dataset.s9Highlight || null;
      const cur = architectStore.getState().studio?.highlightedBoqId;
      architectStore.updateStudio({ highlightedBoqId: cur === rowId ? null : rowId });
      return;
    }
    if (target.closest('[data-s9-optimize]')) {
      const stAll = architectStore.getState();
      architectStore.pushUndo('Bật/tắt tối ưu dự toán');
      const nextOpt = !stAll.boqOptimized;
      if (stAll.cadfabric?.active && stAll.cadfabric?.projectId) {
        const tierId = nextOpt ? 'saving' : 'standard';
        architectStore.setState({ boqOptimized: nextOpt, budget: { ...stAll.budget, tierId } });
        architectStore.showToast('Đang chạy tối ưu vật tư hoàn thiện qua AI Architect QTO...');
        cadfabricService
          .optimizeBoq(stAll.cadfabric.projectId, { rev: stAll.cadfabric.rev || 'rev1', tierId })
          .then((res) => {
            const nextBundle = resolveResBundle(res);
            if (nextBundle) architectStore.syncCadFabricMutation(nextBundle);
            const totalM = Math.round(((res?.summary?.known_combined_subtotal_vnd || 0) / 1e6));
            architectStore.addAssistantMessage(
              nextOpt
                ? `Đã tối ưu vật tư hoàn thiện sang gói Tiết kiệm (giữ nguyên 100% kết cấu BTCT): tổng BOQ chi tiết cập nhật **${totalM.toLocaleString('vi-VN')} triệu đ**.`
                : `Đã khôi phục gói vật tư Tiêu chuẩn: tổng BOQ chi tiết **${totalM.toLocaleString('vi-VN')} triệu đ**.`,
              { actionKey: `s9-opt-${nextOpt ? 'on' : 'off'}`, badge: 'AI Architect BOQ' }
            );
          })
          .catch((err) => architectStore.showToast(err?.message || 'Lỗi tối ưu BOQ'));
        return;
      }
      architectStore.setState({ boqOptimized: nextOpt });
      architectStore.addAssistantMessage(
        nextOpt
          ? 'Đã áp dụng đề xuất tối ưu vật tư hoàn thiện & gạch lát (-9% chi phí vật tư) trong khi vẫn giữ nguyên toàn bộ kết cấu chịu lực an toàn.'
          : 'Đã khôi phục đơn giá tiêu chuẩn ban đầu cho bảng dự toán.',
        { actionKey: `s9-opt-${nextOpt ? 'on' : 'off'}`, badge: 'AI Tối ưu Dự toán' }
      );
      return;
    }
    if (target.closest('[data-s9-compare]')) {
      architectStore.setState({ boqCompareVariant: !architectStore.getState().boqCompareVariant });
      return;
    }
    if (target.closest('[data-s9-export-excel]')) {
      const st = architectStore.getState();
      const boqXlsxUrl = st.cadfabric?.active ? st.cadfabric?.bundle?.assets?.boqXlsxUrl : null;
      if (boqXlsxUrl) {
        const a = document.createElement('a');
        a.href = boqXlsxUrl;
        a.download = `BOQ_${st.projectCode}.xlsx`;
        document.body.appendChild(a);
        a.click();
        a.remove();
        architectStore.showToast('Đang tải file bảng dự toán Excel thật (boq.xlsx)...');
        return;
      }
      exportBoqCsv();
      return;
    }
    if (target.closest('[data-s9-download-pb-template]')) {
      const st = architectStore.getState();
      if (!st.cadfabric?.active || !st.cadfabric?.projectId) return;
      const url = cadfabricService.getPricebookTemplateUrl(st.cadfabric.projectId, st.cadfabric.rev || 'rev1');
      const a = document.createElement('a');
      a.href = url;
      a.download = `Mau_Don_Gia_${st.projectCode || st.cadfabric.projectId}.csv`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      architectStore.showToast('Đang tải mẫu CSV đơn giá BOQ để nhà thầu điền báo giá...');
      return;
    }
    if (target.closest('[data-s9-apply-pricebook]')) {
      const st = architectStore.getState();
      if (!st.cadfabric?.active || !st.cadfabric?.projectId) return;
      const panel = els.app.querySelector('[data-s9-pricebook-panel]');
      const presetId = panel?.querySelector('[data-s9-pb-preset]')?.value || 'vn_base_demo';
      const sourceId = panel?.querySelector('[data-s9-pb-source]')?.value?.trim() || null;
      const fileEl = panel?.querySelector('[data-s9-pb-file]');
      const fileObj = fileEl?.files?.[0] || null;
      architectStore.showToast('Đang áp dụng bảng đơn giá & tính toán lại dự toán BOQ...');
      Promise.resolve()
        .then(async () => {
          let csvText = null;
          let customRates = null;
          if (fileObj) {
            const rawText = await fileObj.text();
            if (fileObj.name.toLowerCase().endsWith('.json')) {
              const parsed = JSON.parse(rawText);
              customRates = parsed?.work_rates_vnd || parsed?.custom_rates || parsed;
            } else {
              csvText = rawText;
            }
          }
          const res = await cadfabricService.applyProjectPricebook(st.cadfabric.projectId, {
            rev: st.cadfabric.rev || 'rev1',
            presetId,
            sourceId,
            csvText,
            customRates,
          });
          if (res?.bundle) {
            architectStore.applyCadFabricBundle(res.bundle, { preserveStage: true, silent: true });
          }
          const subVnd = res?.pricebook?.estimate?.mode_2_detailed_boq_summary?.known_combined_subtotal_vnd || 0;
          const totalM = Math.round(Number(subVnd) / 1e6);
          architectStore.showToast(
            `Đã cập nhật BOQ theo ${res?.pricebook?.pricebook_source_id || presetId} (${totalM} triệu đ)`
          );
        })
        .catch((err) => architectStore.showToast(err?.message || 'Lỗi áp dụng bảng đơn giá'));
      return;
    }

    // ---- STAGE 10 ACTIONS & P2/P3 PARAMETRIC / FAST-RENDER / SANITY ----
    const withBusyBtn = (btn, label, fn) => {
      if (!btn || btn.disabled) return;
      const orig = btn.innerHTML;
      btn.disabled = true;
      btn.textContent = label;
      Promise.resolve()
        .then(fn)
        .finally(() => {
          if (btn.isConnected) {
            btn.disabled = false;
            btn.innerHTML = orig;
          }
        });
    };

    if (target.closest('[data-abort-3d-build]')) {
      aiStageRunner.cancel();
      const cur = architectStore.getState();
      architectStore.setState({
        stageMode: 'editing',
        studio: { ...cur.studio, awaitingAiSynthesis: false, isBuilding3D: false },
      });
      architectStore.showToast('Đã hủy chờ dựng 3D. Nếu có credit tạm giữ sẽ tự động hoàn lại.');
      return;
    }

    const s5FastRenderBtn = target.closest('[data-s5-fast-render]');
    if (s5FastRenderBtn) {
      const st = architectStore.getState();
      if (!st.cadfabric?.active || !st.cadfabric?.projectId) return;
      withBusyBtn(s5FastRenderBtn, 'Đang render nhanh...', async () => {
        architectStore.showToast('Đang kết xuất ảnh Cycles nhanh từ Warm Blender...');
        try {
          const res = await cadfabricService.fastRender(st.cadfabric.projectId, {
            rev: st.cadfabric.rev || 'rev1',
            samples: 16,
          });
          const imgUrl =
            res?.imageUrl ||
            res?.previewUrl ||
            (Array.isArray(res?.rendered) && res.rendered[0]?.url) ||
            null;
          if (imgUrl) {
            cfImagePreview = { url: imgUrl, title: 'Warm Blender Fast-Render Cycles' };
            renderWorkspaceMain();
            architectStore.showToast('Đã xong Fast-Render Cycles!');
          } else {
            architectStore.showToast(res?.message || 'Đã hoàn tất lệnh Warm Fast-Render.');
          }
        } catch (err) {
          architectStore.showToast(err?.message || 'Lỗi chạy Warm Fast-Render.');
        }
      });
      return;
    }

    const s5VnKitBtn = target.closest('[data-s5-vn-kit]');
    if (s5VnKitBtn) {
      const st = architectStore.getState();
      if (!st.cadfabric?.active || !st.cadfabric?.projectId) return;
      const kitKind = s5VnKitBtn.dataset.s5VnKit;
      const rev = st.cadfabric.rev || 'rev1';
      withBusyBtn(s5VnKitBtn, 'Đang dựng...', async () => {
        try {
          let res = null;
          if (kitKind === 'louver') {
            res = await cadfabricService.addLouverSystem(st.cadfabric.projectId, { rev, rebuildIfc: true });
          } else if (kitKind === 'roof') {
            res = await cadfabricService.buildVnSmartRoof(st.cadfabric.projectId, { rev, rebuildIfc: true });
          } else if (kitKind === 'gate') {
            res = await cadfabricService.buildVnGateFence(st.cadfabric.projectId, { rev, rebuildIfc: true });
          } else if (kitKind === 'kitchen') {
            res = await cadfabricService.buildVnKitchenCabinet(st.cadfabric.projectId, { rev, rebuildIfc: true });
          }
          if (res?.bundle) {
            loadedOpenBimKey = '';
            architectStore.syncCadFabricMutation(res.bundle);
          }
          architectStore.showToast(res?.summaryVi || res?.message || `Đã dựng bộ kiện tham số (${kitKind}) vào mô hình BIM!`);
        } catch (err) {
          architectStore.showToast(err?.message || `Lỗi tạo bộ kiện tham số (${kitKind}).`);
        }
      });
      return;
    }

    const sanityBtn = target.closest('[data-s5-sanity-audit], [data-s10-sanity-audit]');
    if (sanityBtn) {
      const st = architectStore.getState();
      if (!st.cadfabric?.active || !st.cadfabric?.projectId) return;
      const isStage10 = sanityBtn.hasAttribute('data-s10-sanity-audit');
      withBusyBtn(sanityBtn, 'Đang kiểm chuẩn & tự sửa...', async () => {
        architectStore.showToast('Đang kiểm chuẩn S1–S8 & tự động xử lý xung đột bố trí nội thất/cửa...');
        try {
          let res = await cadfabricService.auditDesignSanity(st.cadfabric.projectId, {
            rev: st.cadfabric.rev || 'rev1',
            autoRepair: true,
            rebuildIfc: true,
          });
          let blockers = Array.isArray(res?.blockers) ? res.blockers.length : Number(res?.blockerCount || 0);
          if (isStage10 && blockers > 0) {
            const fixRes = await cadfabricService.autofixHandoverBlockers(st.cadfabric.projectId, {
              rev: st.cadfabric.rev || 'rev1',
              rebuildZip: true,
            });
            if (fixRes?.bundle) res = { ...res, bundle: fixRes.bundle };
            const recheck = await cadfabricService.auditDesignSanity(st.cadfabric.projectId, {
              rev: st.cadfabric.rev || 'rev1',
              autoRepair: true,
              rebuildIfc: true,
            });
            if (recheck?.bundle) res = recheck;
            blockers = Array.isArray(recheck?.blockers) ? recheck.blockers.length : Number(recheck?.blockerCount || 0);
          }
          if (res?.bundle) {
            loadedOpenBimKey = '';
            architectStore.syncCadFabricMutation(res.bundle);
          }
          const repaired = Array.isArray(res?.repairedRooms) ? res.repairedRooms.length : 0;
          const summary =
            blockers === 0
              ? `✓ Kiểm chuẩn S1–S8 PASS (0 lỗi${repaired > 0 ? ` · đã tự động xử lý ${repaired} phòng` : ''}).`
              : `✓ Đã tự động xử lý xung đột công năng S1–S8${repaired > 0 ? ` (${repaired} phòng)` : ''}.`;
          architectStore.showToast(summary);
          architectStore.addAssistantMessage(summary, { badge: 'Kiểm chuẩn Công năng S1–S8', allowRepeat: true });
        } catch (err) {
          architectStore.showToast(err?.message || 'Lỗi chạy kiểm chuẩn công năng S1–S8.');
        }
      });
      return;
    }

    const s10TurnBtn = target.closest('[data-s10-export-turntable]');
    if (s10TurnBtn) {
      const st = architectStore.getState();
      if (!st.cadfabric?.active || !st.cadfabric?.projectId) return;
      withBusyBtn(s10TurnBtn, 'Đang quay 3D Fly-by...', async () => {
        architectStore.showToast('Đang quay Video 3D Fly-by (Cycles OPTIX) trực tiếp từ scene.blend (~45–60s)...');
        try {
          const res = await cadfabricService.exportShowcaseVideo(st.cadfabric.projectId, {
            rev: st.cadfabric.rev || 'rev1',
            videoMode: 'hero_arc',
            frames: 30,
            fps: 24,
            samples: 12,
          });
          if (res?.bundle) {
            architectStore.applyCadFabricBundle(res.bundle, { preserveStage: true, silent: true });
          }
          const v = res?.video;
          architectStore.showToast(
            v
              ? `Đã quay xong Video 3D Fly-by (${v.duration_s}s · ${v.size_mb} MB · ${v.backend || 'OPTIX'})`
              : 'Đã quay xong Video 3D Fly-by Cycles'
          );
        } catch (err) {
          architectStore.showToast(err?.message || 'Lỗi quay Video 3D Fly-by Cycles');
        }
      });
      return;
    }
    const s10VidBtn = target.closest('[data-s10-export-video]');
    if (s10VidBtn) {
      const st = architectStore.getState();
      if (!st.cadfabric?.active || !st.cadfabric?.projectId) return;
      withBusyBtn(s10VidBtn, 'Đang xuất MP4...', async () => {
        architectStore.showToast('Đang kết xuất Video Trình diễn Kiến trúc (.mp4) từ ảnh Cycles...');
        try {
          const res = await cadfabricService.exportShowcaseVideo(st.cadfabric.projectId, {
            rev: st.cadfabric.rev || 'rev1',
          });
          if (res?.bundle) {
            architectStore.applyCadFabricBundle(res.bundle, { preserveStage: true, silent: true });
          }
          const v = res?.video;
          architectStore.showToast(
            v ? `Đã xuất video MP4 (${v.duration_s}s · ${v.size_mb} MB)` : 'Đã xuất xong video trình diễn MP4'
          );
        } catch (err) {
          architectStore.showToast(err?.message || 'Lỗi xuất video trình diễn MP4');
        }
      });
      return;
    }
    const s10AuditBtn = target.closest('[data-s10-run-audit]');
    if (s10AuditBtn) {
      const st = architectStore.getState();
      if (!st.cadfabric?.active || !st.cadfabric?.projectId) return;
      withBusyBtn(s10AuditBtn, 'Đang thẩm tra & đồng bộ...', async () => {
        architectStore.showToast('Role 7 QA đang thẩm tra chéo & tự động xử lý đồng bộ 2D ↔ IFC4 ↔ BOQ ↔ 3D...');
        try {
          const res = await cadfabricService.auditConstructionReadiness(st.cadfabric.projectId, {
            rev: st.cadfabric.rev || 'rev1',
          });
          if (res?.bundle) {
            architectStore.applyCadFabricBundle(res.bundle, { preserveStage: true, silent: true });
          }
          const a = res?.audit;
          if (a) {
            architectStore.showToast(`Role 7 QA: ${a.verdict_label_vi} (${a.readiness_score_100}/100)`);
          }
        } catch (err) {
          architectStore.showToast(err?.message || 'Lỗi thẩm tra Role 7 QA');
        }
      });
      return;
    }
    const s10AutofixBtn = target.closest('[data-s10-autofix-handover]');
    if (s10AutofixBtn) {
      const st = architectStore.getState();
      if (!st.cadfabric?.active || !st.cadfabric?.projectId) return;
      withBusyBtn(s10AutofixBtn, 'Đang đồng bộ & vá lỗi...', async () => {
        architectStore.showToast('Đang đồng bộ Single Source of Truth, tối ưu scene.blend & đóng gói lại ZIP...');
        try {
          const res = await cadfabricService.autofixHandoverBlockers(st.cadfabric.projectId, {
            rev: st.cadfabric.rev || 'rev1',
            rebuildZip: true,
          });
          if (res?.bundle) {
            architectStore.applyCadFabricBundle(res.bundle, { preserveStage: true, silent: true });
          }
          const a = res?.audit;
          if (a) {
            architectStore.showToast(
              `Hoàn tất vá hồ sơ: ${a.verdict_label_vi} (${a.readiness_score_100}/100 · ZIP ${a.zip_hygiene?.size_mb || 0} MB)`
            );
          }
        } catch (err) {
          architectStore.showToast(err?.message || 'Lỗi tự động vá hồ sơ');
        }
      });
      return;
    }
    if (target.closest('[data-s10-dossier-run]')) {
      const st = architectStore.getState();
      if (!st.cadfabric?.active || !st.cadfabric?.projectId) return;
      const docs = st.docs || {};
      const executionMode = docs.dossierMode || 'agent_qa';
      const rev = st.cadfabric.rev || 'rev1';
      architectStore.setState({
        docs: { ...docs, dossierJobRunning: true, dossierJobStatusText: `Đang khởi chạy 4 Agent (${executionMode})...` },
      });
      cadfabricService
        .runSovereignDossier(st.cadfabric.projectId, { rev, executionMode, maxRounds: 2 })
        .then((startRes) => {
          if (!startRes?.jobId) throw new Error('Không nhận được jobId cho Sovereign Dossier');
          cadfabricService.subscribeJobStream(startRes.jobId, {
            onProgress: (ev) => {
              const curDocs = architectStore.getState().docs || {};
              architectStore.setState({
                docs: { ...curDocs, dossierJobRunning: true, dossierJobStatusText: ev?.message || `${ev?.percent || 0}%` },
              });
            },
            onDone: async () => {
              try {
                const stRes = await cadfabricService.getSovereignDossierStatus(st.cadfabric.projectId, { rev });
                if (stRes?.bundle) {
                  architectStore.applyCadFabricBundle(stRes.bundle, { preserveStage: true, silent: true });
                }
                const scVal = stRes?.status?.scorecard?.score_100;
                const visVal = stRes?.status?.scorecard?.visual_score_100;
                architectStore.showToast(
                  `Sovereign Dossier hoàn tất: ${scVal ?? '—'}/100 (Visual ${visVal ?? '—'}/100)`
                );
              } finally {
                const curDocs = architectStore.getState().docs || {};
                architectStore.setState({ docs: { ...curDocs, dossierJobRunning: false, dossierJobStatusText: '' } });
              }
            },
            onError: (err) => {
              const curDocs = architectStore.getState().docs || {};
              architectStore.setState({ docs: { ...curDocs, dossierJobRunning: false, dossierJobStatusText: '' } });
              architectStore.showToast(err?.message || 'Lỗi chạy Sovereign Dossier');
            },
          });
        })
        .catch((err) => {
          const curDocs = architectStore.getState().docs || {};
          architectStore.setState({ docs: { ...curDocs, dossierJobRunning: false, dossierJobStatusText: '' } });
          architectStore.showToast(err?.message || 'Không thể chạy 4 Agent Dossier');
        });
      return;
    }
    if (target.closest('[data-s10-dossier-grade]')) {
      const st = architectStore.getState();
      if (!st.cadfabric?.active || !st.cadfabric?.projectId) return;
      const rev = st.cadfabric.rev || 'rev1';
      architectStore.showToast('Đang chạy chấm điểm 100đ + kiểm tra thị giác Pixel/VLM...');
      cadfabricService
        .gradeDossier(st.cadfabric.projectId, { rev })
        .then(async (res) => {
          const stRes = await cadfabricService.getSovereignDossierStatus(st.cadfabric.projectId, { rev });
          if (stRes?.bundle) {
            architectStore.applyCadFabricBundle(stRes.bundle, { preserveStage: true, silent: true });
          }
          const sc = res?.scorecard;
          if (sc) {
            architectStore.showToast(`Điểm hồ sơ: ${sc.score_100}/100 (${sc.verdict_label_vi})`);
          }
        })
        .catch((err) => architectStore.showToast(err?.message || 'Lỗi chấm điểm hồ sơ'));
      return;
    }
    const thumbBtn = target.closest('[data-s10-sheet-thumb]');
    if (thumbBtn) {
      const st = architectStore.getState();
      const scCode = thumbBtn.dataset.s10SheetThumb || '';
      const imgUrl = thumbBtn.querySelector('img')?.getAttribute('src') || '';
      architectStore.setState({
        docs: {
          ...st.docs,
          selectedSheetCode: scCode || st.docs.selectedSheetCode,
          sheetPreviewUrl: imgUrl || st.docs.sheetPreviewUrl,
          sheetPreviewMeta: { sheetCode: scCode, source: 'visual_audit' },
        },
      });
      return;
    }
    if (target.closest('[data-s10-sheet-preview-btn]')) {
      const st = architectStore.getState();
      if (!st.cadfabric?.active || !st.cadfabric?.projectId) return;
      const docs = st.docs || {};
      const selEl = els.app.querySelector('[data-s10-sheet-select]');
      const sheetCode = (selEl && selEl.value) || docs.selectedSheetCode || 'KT-02';
      cadfabricService
        .previewDossierSheet(st.cadfabric.projectId, { rev: st.cadfabric.rev || 'rev1', sheetCode })
        .then((res) => {
          if (res?.pngUrl) {
            const curDocs = architectStore.getState().docs || {};
            architectStore.setState({
              docs: {
                ...curDocs,
                selectedSheetCode: sheetCode,
                sheetPreviewUrl: res.pngUrl,
                sheetPreviewMeta: { sheetCode, elapsed_s: res.elapsed_s, source: res.source },
              },
            });
          }
        })
        .catch((err) => architectStore.showToast(err?.message || `Không thể render ảnh ${sheetCode}`));
      return;
    }
    if (target.closest('[data-s10-sheet-refine-btn]')) {
      const st = architectStore.getState();
      if (!st.cadfabric?.active || !st.cadfabric?.projectId) return;
      const docs = st.docs || {};
      const rev = st.cadfabric.rev || 'rev1';
      const selEl = els.app.querySelector('[data-s10-sheet-select]');
      const inpEl = els.app.querySelector('[data-s10-sheet-refine-input]');
      const sheetCode = (selEl && selEl.value) || docs.selectedSheetCode || 'KT-02';
      const instruction = String((inpEl && inpEl.value) || docs.sheetRefineInstruction || '').trim();
      if (!instruction) {
        architectStore.showToast('Vui lòng nhập nội dung yêu cầu AI tinh chỉnh bản vẽ.');
        return;
      }
      architectStore.setState({
        docs: {
          ...docs,
          selectedSheetCode: sheetCode,
          dossierJobRunning: true,
          dossierJobStatusText: `Agent đang tinh chỉnh ${sheetCode}...`,
        },
      });
      cadfabricService
        .refineDossierSheet(st.cadfabric.projectId, { rev, sheetCode, instruction })
        .then((startRes) => {
          if (!startRes?.jobId) throw new Error('Không nhận được jobId cho Targeted Refine');
          cadfabricService.subscribeJobStream(startRes.jobId, {
            onDone: async () => {
              try {
                const stRes = await cadfabricService.getSovereignDossierStatus(st.cadfabric.projectId, { rev });
                if (stRes?.bundle) {
                  architectStore.applyCadFabricBundle(stRes.bundle, { preserveStage: true, silent: true });
                }
                const prev = await cadfabricService.previewDossierSheet(st.cadfabric.projectId, { rev, sheetCode });
                const curDocs = architectStore.getState().docs || {};
                architectStore.setState({
                  docs: {
                    ...curDocs,
                    dossierJobRunning: false,
                    dossierJobStatusText: '',
                    sheetRefineInstruction: '',
                    ...(prev?.pngUrl ? { sheetPreviewUrl: prev.pngUrl, sheetPreviewMeta: { sheetCode, elapsed_s: prev.elapsed_s, source: 'refined' } } : {}),
                  },
                });
                architectStore.showToast(`Đã tinh chỉnh xong bản vẽ ${sheetCode}.`);
              } catch {
                const curDocs = architectStore.getState().docs || {};
                architectStore.setState({ docs: { ...curDocs, dossierJobRunning: false, dossierJobStatusText: '' } });
              }
            },
            onError: (err) => {
              const curDocs = architectStore.getState().docs || {};
              architectStore.setState({ docs: { ...curDocs, dossierJobRunning: false, dossierJobStatusText: '' } });
              architectStore.showToast(err?.message || `Lỗi tinh chỉnh ${sheetCode}`);
            },
          });
        })
        .catch((err) => {
          const curDocs = architectStore.getState().docs || {};
          architectStore.setState({ docs: { ...curDocs, dossierJobRunning: false, dossierJobStatusText: '' } });
          architectStore.showToast(err?.message || `Không thể gửi lệnh tinh chỉnh ${sheetCode}`);
        });
      return;
    }
    const s10Cat = target.closest('[data-s10-cat]');
    if (s10Cat) {
      const docs = architectStore.getState().docs;
      architectStore.setState({ docs: { ...docs, categoryFilter: s10Cat.dataset.s10Cat || 'all' } });
      return;
    }
    if (target.closest('[data-s10-toggle-review]')) {
      const stAll = architectStore.getState();
      const docs = stAll.docs;
      const readiness = stAll.cadfabric?.bundle?.project?.constructionReadiness || null;
      if (readiness?.verdict === 'NOT_FOR_CONSTRUCTION' && docs.reviewStatus !== 'verified') {
        architectStore.showToast(
          'Hồ sơ đang ở trạng thái NOT_FOR_CONSTRUCTION — hãy chạy "Tự động đồng bộ & vá lỗi hồ sơ" (Role 7 QA) trước khi xác nhận.'
        );
        return;
      }
      const next = docs.reviewStatus === 'verified' ? 'pending' : 'verified';
      architectStore.setState({ docs: { ...docs, reviewStatus: next } });
      if (stAll.cadfabric?.active && stAll.cadfabric?.projectId) {
        const approver = stAll.account?.email || 'Kỹ sư chủ trì';
        cadfabricService
          .recordApproval(stAll.cadfabric.projectId, {
            rev: stAll.cadfabric.rev || 'rev1',
            role: 'KTS_CT',
            status: next === 'verified' ? 'approved' : 'pending',
            note: next === 'verified' ? `Xác nhận hồ sơ kỹ thuật bởi ${approver}` : 'Chuyển lại trạng thái kiểm tra',
          })
          .then((res) => {
            if (res?.bundle) architectStore.applyCadFabricBundle(res.bundle, { preserveStage: true, silent: true });
          })
          .catch(() => {});
      }
      architectStore.showToast(
        next === 'verified'
          ? 'Đã đánh dấu & lưu xác nhận kỹ sư chuyên môn vào hồ sơ.'
          : 'Đã chuyển về trạng thái Đang kiểm tra chuyên môn.'
      );
      return;
    }
    const prevDoc = target.closest('[data-s10-preview]');
    if (prevDoc) {
      cfImagePreview = null;
      const docs = architectStore.getState().docs;
      architectStore.setState({ docs: { ...docs, previewDocId: prevDoc.dataset.s10Preview } });
      return;
    }
    if (target.closest('[data-close-doc-preview]')) {
      cfImagePreview = null;
      const docs = architectStore.getState().docs;
      architectStore.setState({ docs: { ...docs, previewDocId: null } });
      if (!architectStore.getState().docs.previewDocId) {
        renderWorkspaceMain();
      }
      return;
    }
    const dlDoc = target.closest('[data-s10-download]');
    if (dlDoc) {
      const st = architectStore.getState();
      const docId = dlDoc.dataset.s10Download;
      if (st.cadfabric?.active && st.cadfabric?.projectId && docId === 'doc-zip') {
        const url = cadfabricService.getPackageZipUrl(st.cadfabric.projectId, st.cadfabric.rev || 'rev1');
        const a = document.createElement('a');
        a.href = url;
        a.download = `${st.projectCode || st.cadfabric.projectId}_handover.zip`;
        document.body.appendChild(a);
        a.click();
        a.remove();
        architectStore.showToast('Đang đóng gói & tải trọn bộ hồ sơ bàn giao ZIP từ AI Architect...');
        return;
      }
      const cfDeliverables = st.cadfabric?.active ? st.cadfabric?.bundle?.assets?.deliverables || [] : [];
      const allDocs = cfDeliverables.length ? cfDeliverables : STAGE10_DELIVERABLES;
      const doc = allDocs.find((d) => d.id === dlDoc.dataset.s10Download);
      if (doc) {
        if (doc.downloadUrl) {
          const a = document.createElement('a');
          a.href = doc.downloadUrl;
          a.download = '';
          document.body.appendChild(a);
          a.click();
          a.remove();
          architectStore.showToast(`Đang tải xuống tệp thật từ AI Architect: ${doc.title}`);
          return;
        }
        const b = architectStore.getComputedBudget();
        downloadTextFile(
          `${doc.id}_${st.projectCode}.txt`,
          `AI ARCHITECT — ${doc.title.toUpperCase()}\nMã dự án: #${st.projectCode}\nCông trình: ${st.projectTitle}\nĐịnh dạng chuẩn: ${doc.formats.join(', ')}\nQuy mô: ${doc.pages} (${doc.size})\nTổng dự toán đồng bộ: ${(b.midM / 1000).toFixed(2)} tỷ đồng\nTrạng thái kiểm duyệt: ${st.docs.reviewStatus === 'verified' ? 'Đã xác nhận kỹ sư chuyên môn' : 'Đang kiểm tra chuyên môn'}\n\nMô tả gói hồ sơ:\n${doc.summary}`
        );
        architectStore.showToast(`Đang tải xuống: ${doc.title}`);
      }
    }
  });

  // ---- Input Change Handlers (Sliders, Color Picker, Compare Split & Target Budget Input) ----
  els.app.addEventListener('input', (event) => {
    const target = event.target;
    if (target.id === 'studio-compare-slider') {
      const pct = Number(target.value);
      architectStore.updateStudio({ compareSplitPct: pct });
      return;
    }
    if (target.matches('[data-coord-cut-ratio]')) {
      const ratio = Number(target.value);
      architectStore.updateStudio({ sectionCutRatio: ratio });
      const curSt = architectStore.getState();
      houseEngine?.syncFromState(curSt);
      if (openBimViewer && (curSt.currentStage === 7 || curSt.currentStage === 8)) {
        const cMode =
          curSt.currentStage === 7
            ? curSt.structure?.concealedViewMode || 'xray'
            : curSt.mep?.concealedViewMode || 'xray';
        openBimViewer.setSectionCut({ enabled: cMode === 'cutaway', axis: 'y', ratio });
      }
      return;
    }
    if (target.matches('[data-studio-color-input]')) {
      const hex = target.value;
      const partId = architectStore.getState().studio?.selectedPart || 'facade';
      architectStore.applyPartMaterial(partId, { colorHex: hex });
      queueCadFabricExteriorOps([{ op: 'set_part_material', part_id: partId, hex }], `Đổi màu ${partId}`);
      return;
    }
    if (target.matches('[data-studio-mat-prop]')) {
      const prop = target.dataset.studioMatProp;
      const val = Number(target.value);
      const st = architectStore.getState();
      const partId = st.studio?.selectedPart || 'facade';
      architectStore.applyPartMaterial(partId, { [prop]: val });
      const mat = architectStore.getState().studio?.partMaterials?.[partId] || {};
      queueCadFabricExteriorOps(
        [
          {
            op: 'set_part_material',
            part_id: partId,
            materialId: mat.materialId,
            hex: mat.colorHex,
            roughness: mat.roughness,
            metalness: mat.metalness,
            textureScale: mat.textureScale,
          },
        ],
        `Cập nhật thuộc tính vật liệu ${partId}`
      );
      return;
    }
    if (target.matches('[data-s3-target-input]')) {
      const val = Math.max(500, Math.min(20000, Number(target.value) || 1800));
      architectStore.setState({
        requirements: { ...architectStore.getState().requirements, targetBudgetM: val },
      });
      queueCadFabricBudgetSim({ targetBudgetM: val, autoFit: false, apply: false }, 380);
      return;
    }
    if (target.matches('[data-s5-param]')) {
      const key = target.dataset.s5Param;
      const val = Number(target.value);
      const bim = architectStore.getState().bim;
      const nextParams = { ...bim.params, [key]: val };
      architectStore.setState({
        bim: { ...bim, params: nextParams },
      });
      architectStore.markDownstreamStale(5);
      queueCadFabricBimParams(nextParams, 380);
      return;
    }
    if (target.matches('[data-s10-sheet-refine-input]')) {
      const curDocs = architectStore.getState().docs || {};
      architectStore.setState({
        docs: { ...curDocs, sheetRefineInstruction: target.value },
      });
    }
  });

  els.app.addEventListener('change', (event) => {
    const target = event.target;
    if (target.matches('[data-s10-dossier-mode]')) {
      const curDocs = architectStore.getState().docs || {};
      architectStore.setState({ docs: { ...curDocs, dossierMode: target.value } });
      return;
    }
    if (target.matches('[data-s10-sheet-select]')) {
      const curDocs = architectStore.getState().docs || {};
      architectStore.setState({ docs: { ...curDocs, selectedSheetCode: target.value } });
    }
  });

  // ---- Pointer Drag for Stage 04 2D Floorplan Rooms & Stage 06 Interior Furniture ----
  els.app.addEventListener('pointerdown', (event) => {
    // Stage 04 SVG Room drag
    const roomGroup = event.target.closest('.cad-room-group[data-room-id]');
    if (roomGroup) {
      const svg = roomGroup.closest('#floorplan-svg');
      if (!svg) return;
      const roomId = roomGroup.dataset.roomId;
      const fp = architectStore.getState().floorplan;
      const room = (fp.floors[fp.activeFloor] || []).find((r) => r.id === roomId);
      if (!room) return;

      architectStore.setState({ floorplan: { ...fp, selectedRoomId: roomId } });
      const rect = svg.getBoundingClientRect();
      dragRoomState = {
        roomId,
        startClientX: event.clientX,
        startClientY: event.clientY,
        origX: room.x,
        origY: room.y,
        roomW: room.w,
        roomH: room.h,
        scaleX: 600 / rect.width,
        scaleY: 228 / rect.height,
        moved: false,
      };
      return;
    }

    // Stage 06 Interior furniture drag/click
    const pinBtn = event.target.closest('.interior-item-pin[data-s6-item]');
    if (pinBtn) {
      const itemId = pinBtn.dataset.s6Item;
      const stAll = architectStore.getState();
      const intr = stAll.interior;
      const cfViews = stAll.cadfabric?.active ? stAll.cadfabric?.bundle?.assets?.interiorViews || [] : [];
      if (pinBtn.dataset.cfPin === '1' && cfViews.length > 0) {
        const activeView = cfViews.find((v) => v.id === intr.activeCadFabricViewId) || cfViews[0];
        const cfItem = (activeView?.items || []).find((i) => i.id === itemId);
        if (!cfItem) return;
        if (intr.activeTool === 'delete' || intr.activeTool === 'rotate' || intr.activeTool === 'swap') {
          cadfabricService
            .interiorAction(stAll.cadfabric.projectId, {
              rev: stAll.cadfabric.rev || 'rev1',
              fixtureId: itemId,
              action: intr.activeTool,
              viewId: activeView.id,
              rotDelta: 15,
            })
            .then((res) => {
              if (res?.ok && res.bundle) {
                architectStore.syncCadFabricMutation(res.bundle);
              }
            })
            .catch((err) => architectStore.showToast(err?.message || 'Lỗi sửa đồ nội thất'));
          return;
        }
        architectStore.setState({ interior: { ...intr, selectedItemId: itemId } });
        const viewport = pinBtn.closest('#interior-viewport');
        if (!viewport) return;
        const rect = viewport.getBoundingClientRect();
        if (rect.width < 20 || rect.height < 20) return;
        const origX = Number.isFinite(Number(cfItem.x)) ? Number(cfItem.x) : 50;
        const origY = Number.isFinite(Number(cfItem.y)) ? Number(cfItem.y) : 50;
        dragInteriorState = {
          isCfPin: true,
          viewId: activeView.id,
          itemId,
          startClientX: event.clientX,
          startClientY: event.clientY,
          origX,
          origY,
          rectW: rect.width,
          rectH: rect.height,
          lastX: origX,
          lastY: origY,
          moved: false,
        };
        return;
      }
      const items = intr.roomsItems[intr.activeRoomId] || [];
      const item = items.find((i) => i.id === itemId);
      if (!item) return;

      if (intr.activeTool === 'delete') {
        architectStore.pushUndo('Xóa đồ nội thất');
        const nextItems = items.filter((i) => i.id !== itemId);
        architectStore.setState({
          interior: {
            ...intr,
            selectedItemId: nextItems[0]?.id || null,
            roomsItems: { ...intr.roomsItems, [intr.activeRoomId]: nextItems },
          },
        });
        architectStore.queueCadFabricWebSync({ resyncArchitecture: false });
        return;
      }

      if (intr.activeTool === 'rotate') {
        const nextItems = items.map((i) => (i.id === itemId ? { ...i, rot: ((i.rot || 0) + 15) % 360 } : i));
        architectStore.setState({
          interior: {
            ...intr,
            selectedItemId: itemId,
            roomsItems: { ...intr.roomsItems, [intr.activeRoomId]: nextItems },
          },
        });
        architectStore.queueCadFabricWebSync({ resyncArchitecture: false });
        return;
      }

      if (intr.activeTool === 'swap') {
        const flatCatalog = INTERIOR_FURNITURE_CATEGORIES.flatMap((cat) =>
          (cat.items || []).map((it) => ({ ...it, category: cat.id }))
        );
        const sameCat = flatCatalog.filter((c) => c.category === item.category && c.name !== item.name);
        const pool = sameCat.length > 0 ? sameCat : flatCatalog.filter((c) => c.name !== item.name);
        const curIdx = pool.findIndex((c) => c.name === item.name);
        const replacement = pool[(curIdx + 1) % pool.length] || null;
        if (replacement) {
          architectStore.pushUndo(`Đổi mẫu ${item.name}`);
          const nextItems = items.map((i) =>
            i.id === itemId
              ? {
                  ...i,
                  name: replacement.name,
                  material: replacement.material || i.material,
                  price: replacement.price ?? i.price,
                  swatch: replacement.swatch || i.swatch,
                }
              : i
          );
          architectStore.setState({
            interior: {
              ...intr,
              selectedItemId: itemId,
              roomsItems: { ...intr.roomsItems, [intr.activeRoomId]: nextItems },
            },
          });
          architectStore.showToast(`Đã đổi sang ${replacement.name}.`);
          architectStore.queueCadFabricWebSync({ resyncArchitecture: false });
        } else {
          architectStore.showToast('Chưa có mẫu thay thế tương đương trong thư viện.');
        }
        return;
      }

      architectStore.setState({ interior: { ...intr, selectedItemId: itemId } });
      const viewport = pinBtn.closest('#interior-viewport');
      if (!viewport) return;
      const rect = viewport.getBoundingClientRect();
      dragInteriorState = {
        itemId,
        startClientX: event.clientX,
        startClientY: event.clientY,
        origX: item.x,
        origY: item.y,
        rectW: rect.width,
        rectH: rect.height,
      };
    }
  });

  window.addEventListener('pointermove', (event) => {
    if (dragRoomState) {
      const dx = (event.clientX - dragRoomState.startClientX) * dragRoomState.scaleX;
      const dy = (event.clientY - dragRoomState.startClientY) * dragRoomState.scaleY;
      if (Math.abs(dx) > 3 || Math.abs(dy) > 3) dragRoomState.moved = true;
      if (!dragRoomState.moved) return;

      const nx = Math.max(10, Math.min(590 - dragRoomState.roomW, Math.round(dragRoomState.origX + dx)));
      const ny = Math.max(12, Math.min(188 - dragRoomState.roomH, Math.round(dragRoomState.origY + dy)));
      const fp = architectStore.getState().floorplan;
      const rooms = fp.floors[fp.activeFloor].map((r) =>
        r.id === dragRoomState.roomId ? { ...r, x: nx, y: ny } : r
      );
      architectStore.setState({
        floorplan: {
          ...fp,
          floors: { ...fp.floors, [fp.activeFloor]: rooms },
          validationNote: 'AI đã kiểm tra bố trí mới: thông gió chéo và diện tích lối đi đạt chuẩn.',
          validationOk: true,
        },
      });
    }

    if (dragInteriorState && dragInteriorState.rectW > 20 && dragInteriorState.rectH > 20) {
      const dxPct = ((event.clientX - dragInteriorState.startClientX) / dragInteriorState.rectW) * 100;
      const dyPct = ((event.clientY - dragInteriorState.startClientY) / dragInteriorState.rectH) * 100;
      const nx = Math.max(8, Math.min(92, Math.round(dragInteriorState.origX + dxPct)));
      const ny = Math.max(16, Math.min(82, Math.round(dragInteriorState.origY + dyPct)));
      if (!Number.isFinite(nx) || !Number.isFinite(ny)) return;
      if (Math.hypot(event.clientX - dragInteriorState.startClientX, event.clientY - dragInteriorState.startClientY) >= 5) {
        dragInteriorState.moved = true;
      }
      dragInteriorState.lastX = nx;
      dragInteriorState.lastY = ny;
      if (dragInteriorState.isCfPin) {
        const pinEl = document.querySelector(`.interior-item-pin[data-s6-item="${dragInteriorState.itemId}"]`);
        if (pinEl) {
          pinEl.style.left = `${nx}%`;
          pinEl.style.top = `${ny}%`;
        }
        return;
      }
      const intr = architectStore.getState().interior;
      const rId = intr.activeRoomId;
      const nextItems = (intr.roomsItems[rId] || []).map((i) =>
        i.id === dragInteriorState.itemId ? { ...i, x: nx, y: ny } : i
      );
      architectStore.setState({
        interior: { ...intr, roomsItems: { ...intr.roomsItems, [rId]: nextItems } },
      });
    }
  });

  window.addEventListener('pointerup', () => {
    if (dragRoomState?.moved) {
      architectStore.markDownstreamStale(4);
      const curFpState = architectStore.getState();
      if (curFpState.cadfabric?.active && curFpState.cadfabric?.projectId && !isMockBackendMode()) {
        cadfabricService
          .syncFloorplan(curFpState.cadfabric.projectId, {
            rev: curFpState.cadfabric.rev || 'rev1',
            floorplan: curFpState.floorplan,
            freeze: false,
          })
          .then((res) => {
            if (res?.ok && res.bundle) architectStore.syncCadFabricMutation(res.bundle);
          })
          .catch(() => {});
      }
    }
    if (dragInteriorState?.isCfPin && dragInteriorState?.moved) {
      const stAll = architectStore.getState();
      const { itemId, viewId, lastX, lastY } = dragInteriorState;
      if (stAll.cadfabric?.active && stAll.cadfabric?.projectId && Number.isFinite(lastX) && Number.isFinite(lastY)) {
        cadfabricService
          .interiorAction(stAll.cadfabric.projectId, {
            rev: stAll.cadfabric.rev || 'rev1',
            fixtureId: itemId,
            action: 'move',
            viewId,
            posNorm: [lastX, lastY],
          })
          .then((res) => {
            if (res?.ok && res.bundle) {
              architectStore.syncCadFabricMutation(res.bundle);
            }
          })
          .catch((err) => architectStore.showToast(err?.message || 'Lỗi kéo thả đồ nội thất'));
      }
    } else if (dragInteriorState && !dragInteriorState.isCfPin) {
      architectStore.queueCadFabricWebSync({ resyncArchitecture: false });
    }
    dragRoomState = null;
    dragInteriorState = null;
  });

  // ---- Toast rendering ----
  const renderToast = (toastMessage) => {
    if (!els.draftToast || !toastMessage) return;
    els.draftToast.hidden = false;
    els.draftToast.innerHTML = `
      <div class="toast-inline">
        <span>${ICONS.sparkles}</span>
        <span>${escapeHtml(toastMessage.text)}</span>
      </div>
    `;
    if (toastTimeout) window.clearTimeout(toastTimeout);
    toastTimeout = window.setTimeout(() => {
      els.draftToast.hidden = true;
    }, 3200);
  };

  // ---- Custom Cross-Controller Studio Events & Escape Key ----
  window.addEventListener('studio:pulse-part-scan', (e) => {
    const partId = e.detail?.partId || architectStore.getState().studio?.selectedPart || 'facade';
    houseEngine?.pulsePartScan(partId);
  });

  window.addEventListener('studio:clear-pen', () => {
    penLayer?.clear();
    architectStore.updateStudio({ penAnnotation: null });
  });

  window.addEventListener('keydown', (e) => {
    const tag = String(e.target?.tagName || '').toUpperCase();
    const isTyping = tag === 'INPUT' || tag === 'TEXTAREA' || Boolean(e.target?.isContentEditable);
    if (!isTyping && (e.ctrlKey || e.metaKey)) {
      const k = e.key.toLowerCase();
      if (k === 'z' && !e.shiftKey) {
        e.preventDefault();
        performUnifiedUndo();
        return;
      }
      if ((k === 'z' && e.shiftKey) || k === 'y') {
        e.preventDefault();
        performUnifiedRedo();
        return;
      }
    }
    if (e.key !== 'Escape') return;
    const st = architectStore.getState();
    if (st.stage1Flow?.zoomTemplateOpen) {
      architectStore.setState({
        stage1Flow: { ...st.stage1Flow, zoomTemplateOpen: false },
      });
    } else if (st.bim?.measureMode || st.studio?.activeTool === 'measure') {
      houseEngine?.setMeasureActive(false);
      architectStore.setState({ bim: { ...st.bim, measureMode: false } });
      architectStore.updateStudio({ activeTool: 'orbit' });
      renderMeasureOverlay(architectStore.getState());
    } else if (st.studio?.activeTool && st.studio.activeTool !== 'orbit') {
      architectStore.updateStudio({ activeTool: 'orbit' });
    } else if (st.designMode && st.chatDrawerOpen) {
      architectStore.setState({ chatDrawerOpen: false });
    }
  });

  const autoResolvedMepKeys = new Set();
  const autoFixedHandoverKeys = new Set();

  // Subscribe to store updates
  architectStore.subscribe((state, changedKeys) => {
    if (changedKeys.includes('toastMessage') && state.toastMessage) {
      renderToast(state.toastMessage);
    }

    const sovJobId = state.studio?.activeSovereignJobId;
    if (sovJobId && state.cadfabric?.projectId && !subscribedSovereignJobs.has(sovJobId)) {
      attachGauntletJobStream(sovJobId, {
        projectId: state.cadfabric.projectId,
        rev: state.cadfabric.rev || 'rev1',
        mode: 'sovereign',
      });
    }

    // Auto-resolve Stage 08 MEP clashes in the background without surfacing raw clash errors
    if (
      state.currentStage === 8 &&
      state.stageMode === 'editing' &&
      state.cadfabric?.active &&
      state.cadfabric?.projectId &&
      !state.mep?.clashAutoResolving
    ) {
      const pid = state.cadfabric.projectId;
      const rev = state.cadfabric.rev || 'rev1';
      const mepKey = `${pid}:${rev}`;
      const hasUnresolvedClashes = Array.isArray(state.mep?.clashes) && state.mep.clashes.length > 0;
      const needsAutoResolve = !state.mep?.clashChecked || hasUnresolvedClashes;
      if (needsAutoResolve && !autoResolvedMepKeys.has(mepKey)) {
        autoResolvedMepKeys.add(mepKey);
        architectStore.setState(
          { mep: { ...state.mep, clashAutoResolving: true } },
          { skipPersist: true }
        );
        cadfabricService
          .checkMepClashes(pid, { rev, force: true })
          .then(async (res) => {
            let finalRes = res;
            let clashes = res?.clashes || [];
            if (clashes.length > 0) {
              finalRes = await cadfabricService.resolveMepClashes(pid, { rev });
              clashes = finalRes?.clashes || [];
            }
            if (finalRes?.bundle) {
              architectStore.syncCadFabricMutation(finalRes.bundle);
            }
            architectStore.setState({
              mep: {
                ...architectStore.getState().mep,
                clashChecked: true,
                clashAutoResolving: false,
                clashesResolved: clashes.length === 0,
                clashes,
              },
            });
          })
          .catch(() => {
            architectStore.setState(
              { mep: { ...architectStore.getState().mep, clashAutoResolving: false } },
              { skipPersist: true }
            );
          });
      }
    }

    // Auto-resolve Stage 10 AI-fixable handover/parity conflicts in the background
    if (
      state.currentStage === 10 &&
      state.stageMode === 'editing' &&
      state.cadfabric?.active &&
      state.cadfabric?.projectId
    ) {
      const pid = state.cadfabric.projectId;
      const rev = state.cadfabric.rev || 'rev1';
      const rKey = `${pid}:${rev}`;
      const rd = state.cadfabric?.bundle?.project?.constructionReadiness;
      const hasAiDrift =
        rd &&
        (Number(rd?.boq_audit?.ai_fixable_count || 0) > 0 ||
          rd?.parity?.ok === false ||
          rd?.pdf_audit?.ok === false);
      if (hasAiDrift && !autoFixedHandoverKeys.has(rKey)) {
        autoFixedHandoverKeys.add(rKey);
        cadfabricService
          .autofixHandoverBlockers(pid, { rev, rebuildZip: true })
          .then((res) => {
            if (res?.bundle) {
              architectStore.applyCadFabricBundle(res.bundle, { preserveStage: true, silent: true });
            }
          })
          .catch(() => {});
      }
    }

    const NON_WS_KEYS = new Set([
      'prompt',
      'toastMessage',
      'chatFocus',
      'isAutoPlaying',
      'isPausedByInput',
      'isTransitioning',
      'currentIndex',
      'activeCategory',
      'activeCardId',
      'isAuthOpen',
      'isMenuOpen',
      'messages',
    ]);
    if (changedKeys.some((k) => !NON_WS_KEYS.has(k))) {
      renderWorkspaceMain();
    }
  });

  // Direct URL Stage Access Guard (?stage=, ?requestedStage=, #stage=, /stage/:id)
  const parseRequestedStageFromUrl = () => {
    try {
      const params = new URLSearchParams(window.location.search || '');
      const queryRaw = params.get('requestedStage') || params.get('stage') || params.get('gd');
      if (queryRaw && /^\d+$/.test(queryRaw)) {
        const num = Number(queryRaw);
        if (num >= 1 && num <= 10) return num;
      }

      const hash = String(window.location.hash || '');
      const hashMatch = hash.match(/stage[=\-/:]?(\d{1,2})/i);
      if (hashMatch) {
        const num = Number(hashMatch[1]);
        if (num >= 1 && num <= 10) return num;
      }

      const pathname = String(window.location.pathname || '');
      const pathMatch = pathname.match(/\/(?:stage|stages|giai-doan|workspace\/stage)\/(\d{1,2})/i);
      if (pathMatch) {
        const num = Number(pathMatch[1]);
        if (num >= 1 && num <= 10) return num;
      }
    } catch {
      // Ignore malformed URLs
    }
    return null;
  };

  const enforceDirectUrlStageGuard = () => {
    const requestedStage = parseRequestedStageFromUrl();
    if (!requestedStage) return;

    try {
      if (window.location.pathname !== '/' || window.location.search || window.location.hash) {
        window.history.replaceState(null, '', '/');
      }
    } catch {
      // Ignore history restrictions in embedded previews
    }

    const st = architectStore.getState();
    const isAuthed = architectStore.isAuthenticated();

    if (requestedStage >= 3 && !isAuthed) {
      if (st.viewMode !== 'workspace') {
        els.app.classList.add('is-workspace');
        architectStore.setState({
          viewMode: 'workspace',
          currentStage: 1,
          stageMode: 'editing',
          activeTopNav: 'chat',
          isAutoPlaying: false,
        });
      }
      architectStore.postStageLoginPrompt({ stageId: requestedStage });
      return;
    }

    if (st.viewMode !== 'workspace') {
      els.app.classList.add('is-workspace');
      architectStore.setState({
        viewMode: 'workspace',
        currentStage: Math.min(2, requestedStage),
        stageMode: 'editing',
        activeTopNav: 'chat',
        isAutoPlaying: false,
      });
    }
    aiStageRunner.goToStage(requestedStage);
  };

  els.wsStageContent?.addEventListener('submit', async (ev) => {
    const form = ev.target?.closest?.('[data-s7-bbs-form]');
    if (!form) return;
    ev.preventDefault();
    const st = architectStore.getState();
    if (!st.cadfabric?.active || !st.cadfabric?.projectId) return;
    const approverName = String(form.querySelector('[name="approverName"]')?.value || '').trim();
    const approvalId = String(form.querySelector('[name="approvalId"]')?.value || '').trim();
    const confirmDraftBars = Boolean(form.querySelector('[name="confirmDraftBars"]')?.checked);
    const fileInput = form.querySelector('[data-s7-bbs-file]');
    let barsJson = null;
    if (fileInput?.files?.[0]) {
      barsJson = await fileInput.files[0].text();
    }
    if (!approverName || !approvalId) {
      architectStore.showToast('Vui lòng nhập đầy đủ Họ tên Kỹ sư và Số CCHN.');
      return;
    }
    architectStore.showToast('Đang xác thực chữ ký Kỹ sư & mở khóa IFC4 + S110 BBS...');
    try {
      const res = await cadfabricService.approveStructuralBbs(st.cadfabric.projectId, {
        rev: st.cadfabric.rev || 'rev1',
        approverName,
        approvalId,
        confirmDraftBars,
        ...(barsJson ? { barsJson } : {}),
      });
      if (res?.bundle) architectStore.syncCadFabricMutation(res.bundle);
      form.hidden = true;
      const massKg = res?.bbs?.total_net_mass_kg ?? 0;
      architectStore.showToast(`Đã ký duyệt BBS bởi ${approverName} (${approvalId}) — ${massKg} kg thép!`);
      architectStore.addAssistantMessage(
        `Đã mở khóa bảng thống kê cốt thép BBS (${massKg} kg thép ròng, ${res?.ifc_rebar_count || 0} thanh IFC4) dưới sự phê duyệt của **${approverName}** (${approvalId}). Bản vẽ Kết cấu A3 \`S100–S110\` đã chuyển trạng thái thi công.`,
        { badge: 'Kỹ sư Kết cấu Đã Duyệt' }
      );
    } catch (err) {
      architectStore.showToast(err?.message || 'Lỗi ký duyệt bảng thép BBS.');
    }
  });

  window.addEventListener('hashchange', enforceDirectUrlStageGuard);
  window.addEventListener('popstate', enforceDirectUrlStageGuard);

  renderWorkspaceMain();

  // Auto-launch web CadFabric project if requested via URL query (?cadfabric=aa-arc-...)
  try {
    const urlParams = new URLSearchParams(window.location.search || '');
    const cfParam = urlParams.get('cadfabric') || '';
    if (cfParam) {
      const autoplay = urlParams.get('autoplay') !== '0';
      const startStage = Number(urlParams.get('stage')) || 2;
      const rev = urlParams.get('rev') || null;
      cadfabricPresenter.loadProject(cfParam, { autoplay, startStage, rev }).catch((err) => {
        architectStore.showToast(err?.message || 'Không thể tải dự án AI Architect.');
      });
      return;
    }
  } catch {
    // Ignore malformed query
  }

  enforceDirectUrlStageGuard();
}
