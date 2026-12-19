import {
  filterAndRankDesignTemplates,
  findDesignTemplateById,
} from '../data/designTemplateLibrary.js';
import { isMockBackendMode } from '../config/appMode.js';
import { HOUSE_TEMPLATES } from '../data/houseTemplates.js';
import { WORKFLOW_STAGES } from '../data/stagesData.js';
import {
  aiService,
  buildRequestHash,
  CREDIT_POLICY_CONFIG,
  paymentService,
  stageAccessService,
} from '../services/platformServices.js';
import { architectStore, hasExisting3DModel } from '../state/store.js';
import { cadfabricService } from '../cadfabric/cadfabricService.js';
import { ensureFloorplanModel } from '../floorplan/floorplanModel.js';

/**
 * Unified AI Design Process Controller across all 10 Stages:
 * - Stages 03–10 keep existing behavior intact.
 * - Stage 02 now enters 2D Exterior Preview first:
 *   • Existing template -> ZERO AI calls, immediate 2D display + explicit "Tiếp tục dựng mô hình 3D" button.
 *   • Custom idea -> Single consolidated Demo/AI request gated by real async promise resolution
 *     (animation holds smoothly at ~94% until the actual result resolves, never fake-completing early!).
 *   • Clicking "Tiếp tục dựng mô hình 3D" checks account registration (shows configurable credit/token offer)
 *     and only builds 3D after user confirms.
 */
function clearedTransientStudioPatch(state) {
  const curTool = state?.studio?.activeTool;
  if (curTool === 'measure' || curTool === 'pen') {
    return { studio: { ...state.studio, activeTool: null } };
  }
  return {};
}

class AIStageRunner {
  constructor() {
    this.rafId = null;
    this.lastTimestamp = 0;
    this.progress = 0;
    this.runningStageId = null;
    this.activeAbortController = null;
    this.awaitingRealResult = false;
    this.cadSequenceFinished = false;
    this.pendingResultData = null;
    this.pendingCompletionHandler = null;
    this._pendingSovereignJobId = null;
    this._pendingSovereignErrorHandler = null;
  }

  /**
   * Navigates to a stage with strict frontend + backend access control:
   * - Stage 01 & Stage 02 (2D image): guest-accessible (no account required).
   * - Stage 02 3D build & Stages 03–10: strictly require authenticated account.
   */
  async goToStage(stageId, { forceRun = false, skipConfirm = false, targetTab = null } = {}) {
    const clamped = Math.max(1, Math.min(10, Number(stageId) || 1));
    const stageMeta = WORKFLOW_STAGES[clamped - 1];
    if (!stageMeta) return false;

    const state = architectStore.getState();
    const isAuthed = architectStore.isAuthenticated();

    // Strict guest gate for protected engineering Stages 03, 05, 07–10 BEFORE cancelling/mutating anything
    // Track 1 (Stage 01, Stage 02 2D, Stage 06 Concept Interior), Track 2 (Stage 04 2D Floorplan & Upload),
    // and any project already imported independently from 2D drawing remain smoothly accessible!
    const hasIndependent2DProject = Boolean(
      state.cadfabric?.active && state.workflowTrack?.entryTrack === 'drawing_2d'
    );
    const isIndependentGuestStage = clamped === 1 || clamped === 2 || clamped === 4 || clamped === 6 || hasIndependent2DProject;
    if (!isIndependentGuestStage && !isAuthed) {
      architectStore.postStageLoginPrompt({ stageId: clamped, targetTab });
      return false;
    }

    // Backend authoritative check for protected stages (3, 5, 7..10)
    if (!isIndependentGuestStage) {
      const authCheck = await stageAccessService.authorizeStage(clamped, {
        action: 'view',
        projectId: state.projectCode,
      });
      if (!authCheck.ok || !authCheck.allowed) {
        if (authCheck.status === 401 || authCheck.code === 'AUTH_REQUIRED') {
          architectStore.clearAuthSession();
          architectStore.postStageLoginPrompt({ stageId: clamped, targetTab });
          return false;
        }
        architectStore.showToast(authCheck.error || 'Chưa thể xác minh quyền truy cập giai đoạn này.');
        return false;
      }
      if (authCheck.user) {
        architectStore.syncAccountFromBackend(authCheck.user);
      }
    }

    // Never interrupt an active Sovereign 3D build mid-flight, but allow independent entry to Stage 04 (2D Drawings) & Stage 06 (Interior)
    const isSovereignBuilding = Boolean(
      state.studio?.gauntletBusy || state.studio?.activeSovereignJobId || this._pendingSovereignJobId
    );
    if (clamped >= 3 && isSovereignBuilding) {
      const sovPct = Math.round(Number(state.studio?.sovereignProgress?.percent || 0));
      architectStore.showToast(
        `Đang hoàn thiện mô hình 3D (GĐ 02 · ${sovPct}%). Vui lòng chờ vẽ xong 100% trước khi chuyển sang GĐ ${String(clamped).padStart(2, '0')}.`
      );
      return false;
    }
    if (
      clamped >= 3 &&
      clamped !== 4 &&
      clamped !== 6 &&
      !state.completedStages.includes(2) &&
      !state.completedStages.includes(4) &&
      !state.cadfabric?.active
    ) {
      architectStore.showToast('Hãy chốt ý tưởng/ảnh đầu vào hoặc nạp bản vẽ 2D trước khi xuất 3D & hồ sơ kỹ thuật.');
      return false;
    }

    // Keep modular 3-track indicator synchronized with stage navigation
    const nextActiveTrack =
      clamped === 4
        ? 'drawing_2d'
        : clamped === 1 || (clamped === 2 && state.exterior?.phase !== '3d') || (clamped === 6 && !hasExisting3DModel(state))
        ? 'concept'
        : 'build_3d_docs';
    architectStore.setWorkflowTrack({
      activeTrack: nextActiveTrack,
      ...(clamped === 6 ? { conceptPhase: 'interior' } : {}),
    });

    this.cancel();

    const freshState = architectStore.getState();
    const alreadyDone = freshState.completedStages.includes(clamped);
    const stillAuthed = architectStore.isAuthenticated();

    // Clicking the stage already open in editing mode -> restore view silently, zero new messages
    if (
      freshState.currentStage === clamped &&
      freshState.activeTopNav === 'chat' &&
      !forceRun &&
      freshState.stageMode !== 'designing'
    ) {
      if (targetTab && freshState.rightViewTab !== targetTab) {
        architectStore.setState({ rightViewTab: targetTab });
      }
      return true;
    }

    // Stage 02 special rule: open existing 3D directly when already built; otherwise 2D preview first (no auto-3D build)
    const hasBuilt3D = hasExisting3DModel(freshState);
    if (clamped === 2 && !forceRun && stillAuthed && hasBuilt3D) {
      architectStore.setState({
        ...clearedTransientStudioPatch(freshState),
        currentStage: 2,
        stageMode: 'editing',
        rightViewTab: targetTab || '3d',
        pendingPaidStage: null,
        activeTopNav: 'chat',
        designProgress: 100,
        exterior: {
          ...freshState.exterior,
          phase: '3d',
          generated3DHash:
            freshState.exterior?.generated3DHash ||
            (freshState.cadfabric?.projectId
              ? `cf-${freshState.cadfabric.projectId}-${freshState.cadfabric.rev || 'rev1'}`
              : 'existing-3d'),
        },
      });
      return true;
    }

    if (clamped === 2 && !forceRun && (freshState.exterior?.phase !== '3d' || !stillAuthed)) {
      const tpl =
        findDesignTemplateById(freshState.selectedDesignTemplate?.templateId) ||
        findDesignTemplateById(freshState.stage1Flow?.previewTemplateId) ||
        findDesignTemplateById(freshState.exterior?.previewTemplateId) ||
        filterAndRankDesignTemplates(freshState.requirements).items[0] ||
        HOUSE_TEMPLATES[0];
      const alreadyHasStage2Msg = freshState.messages.some(
        (m) => m.role === 'assistant' && m.actionKey === `s2-2d-ready-${tpl.id}`
      );
      this.enterStage2FromTemplate(tpl.id, {
        silentIfAlreadyInStage2: alreadyDone || alreadyHasStage2Msg,
      });
      return true;
    }

    // Stage 03 (authenticated): 3D Financial Analysis HUD on existing 3D house
    if (clamped === 3) {
      architectStore.setState({
        ...clearedTransientStudioPatch(freshState),
        currentStage: 3,
        stageMode: 'editing',
        rightViewTab: targetTab || stageMeta.defaultTab,
        pendingPaidStage: null,
        activeTopNav: 'chat',
        designProgress: alreadyDone && !forceRun ? 100 : 0,
        staleStages: (freshState.staleStages || []).filter((s) => s !== 3),
      });
      architectStore.postMissingStageInputPrompt(3);
      return true;
    }

    // Stage 04 (authenticated): Interactive floorplan studio synced with current specs
    // Never auto-mark Stage 04 as completed just for opening it!
    if (clamped === 4) {
      const syncedFp = ensureFloorplanModel(freshState.floorplan, freshState.requirements);
      const remainingStale = freshState.staleStages.filter((s) => s !== 4);
      architectStore.setState({
        ...clearedTransientStudioPatch(freshState),
        currentStage: 4,
        stageMode: 'editing',
        rightViewTab: targetTab || (syncedFp.viewMode === '2d' ? '2d' : '3d'),
        pendingPaidStage: null,
        activeTopNav: 'chat',
        designProgress: alreadyDone ? 100 : freshState.designProgress,
        staleStages: remainingStale,
        floorplan: syncedFp,
      });
      if (!freshState.cadfabric?.active) {
        architectStore.postMissingStageInputPrompt(4);
      }
      return true;
    }

    // If user clicks an already completed stage and didn't request re-run, open directly in editing mode
    if (alreadyDone && !forceRun) {
      architectStore.setState({
        ...clearedTransientStudioPatch(freshState),
        currentStage: clamped,
        stageMode: 'editing',
        rightViewTab: targetTab || stageMeta.defaultTab,
        pendingPaidStage: null,
        activeTopNav: 'chat',
      });
      return true;
    }

    // Authenticated users can freely open any stage 01–10 (no forced lock on skipped stages).
    // If upstream inputs are missing, ask for supplementary details in chat while running/opening cleanly.
    architectStore.setState({ pendingPaidStage: null });
    if (clamped >= 5 && !freshState.cadfabric?.active) {
      architectStore.postMissingStageInputPrompt(clamped);
    }
    this.startDesigning(clamped, { targetTab, forceRun });
    return true;
  }

  /**
   * Stage 02 Entry via Library Template:
   * - ZERO AI calls! Uses existing local template image directly in 2D Exterior Preview.
   * - Posts explicit "Tiếp tục dựng mô hình 3D" button in chat (no auto-3D).
   * - Never auto-marks skipped Stage 01 or Stage 02 as completed merely from previewing.
   */
  enterStage2FromTemplate(templateId, { silentIfAlreadyInStage2 = false } = {}) {
    this.cancel();
    const state = architectStore.getState();
    const uploadedRefs = architectStore.getUploadedReferenceImages?.() || [];
    const hasCustomUpload =
      uploadedRefs.length > 0 ||
      state.selectedDesignTemplate?.source === 'custom-upload' ||
      Boolean(state.selectedDesignTemplate?.isCustomUpload) ||
      String(templateId || '').startsWith('custom-');

    const candidateTpl = findDesignTemplateById(templateId) || findDesignTemplateById(state.selectedDesignTemplate?.templateId);
    const tpl = hasCustomUpload
      ? (candidateTpl && (candidateTpl.source === 'custom-upload' || candidateTpl.isCustomUpload)
          ? candidateTpl
          : {
              id: state.selectedDesignTemplate?.templateId || 'custom-user-refs',
              source: 'custom-upload',
              isCustomUpload: true,
              name: state.projectTitle || 'Thiết kế tùy chỉnh theo ảnh tham khảo',
              shortName: state.selectedDesignTemplate?.shortName || 'Thiết kế tùy chỉnh theo ảnh',
              image: uploadedRefs[0]?.dataUrl || state.selectedDesignTemplate?.referenceImageUrl || '',
            })
      : (candidateTpl ||
          filterAndRankDesignTemplates(state.requirements).items[0] ||
          HOUSE_TEMPLATES.find((t) => t.id === templateId) ||
          HOUSE_TEMPLATES[0]);

    // Ensure selectedDesignTemplate is populated only when using a library template (never wipe uploaded user refs!)
    if (!hasCustomUpload && tpl && state.selectedDesignTemplate?.templateId !== tpl.id) {
      architectStore.selectStage1DesignTemplate(tpl.id, { preserveEdits: true });
    }

    const latest = architectStore.getState();
    const isRefUploadNow = hasCustomUpload || tpl.source === 'custom-upload' || Boolean(tpl.isCustomUpload);
    const isTemplateChanged = Boolean(latest.exterior?.previewTemplateId && latest.exterior.previewTemplateId !== tpl.id);
    const prevCf = latest.cadfabric || {};

    architectStore.setState({
      currentStage: 2,
      stageMode: 'editing',
      rightViewTab: 'image',
      activeTopNav: 'chat',
      designProgress: 100,
      ...(isTemplateChanged
        ? {
            cadfabric: {
              ...prevCf,
              active: false,
              projectId: null,
              bundle: null,
              preferGlb: false,
            },
          }
        : {}),
      exterior: {
        ...latest.exterior,
        phase: '2d',
        source: isRefUploadNow ? 'custom-upload' : 'template',
        ...(isTemplateChanged || !hasExisting3DModel(latest)
          ? { confirmed: false, generated3DHash: null }
          : {}),
        previewTemplateId: tpl.id,
        previewImageUrl: (isRefUploadNow && uploadedRefs[0]?.dataUrl) ? uploadedRefs[0].dataUrl : tpl.image,
        previewLabel: isRefUploadNow
          ? `Ảnh tham khảo người dùng · ${latest.projectTitle || tpl.name}`
          : `Ngoại thất 2D · ${tpl.name}`,
      },
    });

    // Silently initialize / sync backend project draft on CadFabric (no blocking, preserves UI flow)
    const syncedState = architectStore.getState();
    aiService
      .generateExterior2D({
        requirements: syncedState.requirements,
        referenceImages: architectStore.getUploadedReferenceImages(),
        templateId: tpl.id,
        selectedDesignTemplate: syncedState.selectedDesignTemplate,
        exterior: syncedState.exterior,
        projectCode: syncedState.projectCode,
        projectTitle: syncedState.projectTitle,
        cadfabricProjectId: syncedState.cadfabric?.projectId || null,
        rev: syncedState.cadfabric?.rev || 'rev1',
      })
      .then((res) => {
        if (res?.bundle) {
          architectStore.hydrateCadFabricBackendSession(res.bundle, {
            activateGlb: false,
            stageId: 2,
            allowAutoOpen3D: false,
          });
        }
      })
      .catch(() => {});

    const uploadedRefsCount = (architectStore.getUploadedReferenceImages?.() || []).length;
    const isRefUpload = tpl.source === 'custom-upload' || uploadedRefsCount > 0;
    const needs2DConsult = isRefUpload && uploadedRefsCount >= 1 && !architectStore.getState().feasibilityGate?.approved;
    if (!silentIfAlreadyInStage2 && !needs2DConsult) {
      const msgTxt = isRefUpload
        ? 'Đã chốt bộ ảnh tham khảo của bạn. Bạn có muốn chỉnh sửa thêm hay tiếp tục dựng mô hình 3D?'
        : `Đã chốt mẫu "${tpl.shortName || tpl.name}". Bạn có muốn chỉnh sửa thêm hay tiếp tục dựng mô hình 3D?`;
      architectStore.addAssistantMessage(
        msgTxt,
        {
          actionKey: `s2-2d-ready-${tpl.id}`,
          actionCta: {
            label: `Bắt đầu dựng 3D (${CREDIT_POLICY_CONFIG.stage2Build3DCostCredits} credit) →`,
            actionType: 's2-start-3d',
            highlight: true,
          },
        }
      );
    }
  }

  /**
   * Stage 02 Entry / Update via Custom Idea:
   * - Consolidates confirmed specs + custom prompt + attachments into ONE request.
   * - Checks input-hash cache first (instant reuse if unchanged!).
   * - Runs 3D-Game AI Drawing Canvas animation; holds smoothly at ~94% until async promise resolves!
   */
  async runStage2CustomExterior({ customPrompt = '', attachments = [] } = {}) {
    this.cancel();
    const state = architectStore.getState();
    const abortController = new AbortController();
    this.activeAbortController = abortController;

    // Preview target asset hint for the reveal pass (still gated on real/demo promise!)
    const fallbackTpl =
      findDesignTemplateById(state.exterior?.previewTemplateId) ||
      filterAndRankDesignTemplates(state.requirements).items[0] ||
      HOUSE_TEMPLATES[0];

    architectStore.setState({
      currentStage: 2,
      stageMode: 'designing',
      designMode: false,
      rightViewTab: 'image',
      activeTopNav: 'chat',
      designProgress: 12,
      designStepIndex: 0,
      designSpeed: 1,
      studio: {
        ...state.studio,
        awaitingAiSynthesis: true,
        isBuilding3D: false,
        aiSynthesisPercent: 18,
        aiSynthesisMessage: 'Máy chủ AI Architect đang khởi tạo hồ sơ & thiết kế mặt tiền 2D...',
      },
      exterior: {
        ...state.exterior,
        phase: '2d',
        source: 'custom',
        customPrompt: String(customPrompt || state.exterior?.customPrompt || '').trim(),
        previewImageUrl: state.exterior?.previewImageUrl || fallbackTpl.image,
        previewLabel: 'Đang dựng phối cảnh ngoại thất 2D...',
      },
    });

    this.runningStageId = 2;
    this.progress = 0;
    this.lastTimestamp = 0;
    this.awaitingRealResult = true;
    this.cadSequenceFinished = false;
    this.pendingResultData = null;

    const finalize2D = (result) => {
      if (result?.bundle) {
        architectStore.hydrateCadFabricBackendSession(result.bundle, { activateGlb: false, stageId: 2 });
      }
      const cur = architectStore.getState();
      const completed = Array.from(new Set([...cur.completedStages, 2])).sort((a, b) => a - b);
      architectStore.setState({
        currentStage: 2,
        stageMode: 'editing',
        designProgress: 100,
        completedStages: completed,
        studio: {
          ...cur.studio,
          awaitingAiSynthesis: false,
          isBuilding3D: false,
        },
        exterior: {
          ...cur.exterior,
          phase: '2d',
          source: 'custom',
          previewTemplateId: result.templateId,
          previewImageUrl: result.imageUrl,
          previewLabel: result.label,
          generated2DHash: result.hash,
        },
      });

      architectStore.addAssistantMessage(
        'Đã hoàn thành phương án mặt tiền 2D. Bạn có muốn chỉnh thêm hay bắt đầu dựng mô hình 3D?',
        {
          actionKey: `s2-2d-custom-${result.hash || 'ok'}`,
          actionCta: {
            label: `Bắt đầu dựng 3D (${CREDIT_POLICY_CONFIG.stage2Build3DCostCredits} credit) →`,
            actionType: 's2-start-3d',
            highlight: true,
          },
        }
      );
    };

    this.pendingCompletionHandler = finalize2D;

    try {
      const result = await aiService.generateExterior2D({
        requirements: state.requirements,
        customPrompt,
        attachments,
        referenceImages: architectStore.getUploadedReferenceImages(),
        templateId: state.stage1Flow?.previewTemplateId || null,
        selectedDesignTemplate: state.selectedDesignTemplate,
        exterior: state.exterior,
        projectCode: state.projectCode,
        projectTitle: state.projectTitle,
        cadfabricProjectId: state.cadfabric?.projectId || null,
        rev: state.cadfabric?.rev || 'rev1',
        signal: abortController.signal,
      });

      if (abortController.signal.aborted) {
        architectStore.updateStudio({ awaitingAiSynthesis: false });
        return;
      }

      // Phase 2 prerequisite: hydrate real server bundle BEFORE mounting CAD cursor presentation
      if (result?.bundle) {
        architectStore.hydrateCadFabricBackendSession(result.bundle, { activateGlb: false, stageId: 2 });
      }

      // Update target image immediately so gallery/preview state matches returned asset
      architectStore.setState({
        exterior: {
          ...architectStore.getState().exterior,
          previewImageUrl: result.imageUrl,
          previewTemplateId: result.templateId,
          previewLabel: result.label,
        },
      });

      this.pendingResultData = result;
      this.awaitingRealResult = false;
      this.cadSequenceFinished = false;

      // Stage 02 2D finishes cleanly to 2D preview — reserve 3D CAD cursor presentation strictly for Stage 02 3D build (no double 3D presentation)
      architectStore.updateStudio({ awaitingAiSynthesis: false, isBuilding3D: false });
      this.cancel();
      finalize2D(result);
    } catch (err) {
      architectStore.updateStudio({ awaitingAiSynthesis: false, isBuilding3D: false });
      if (err?.name === 'AbortError') return;
      // No auto-retry on failure — cleanly restore editing mode & inform user
      this.cancel();
      architectStore.setState({
        currentStage: 2,
        stageMode: 'editing',
        designProgress: 0,
      });
      architectStore.addAssistantMessage(
        `Chưa thể tạo phối cảnh ngoại thất 2D lúc này (${err?.message || 'lỗi kết nối'}). Hệ thống không tự động gửi lại để tránh tốn credit — bạn có thể thử gửi lại khi sẵn sàng.`,
        { badge: 'Tạm dừng xử lý' }
      );
    }
  }

  _computeStage23DHash(state) {
    return buildRequestHash({
      task: 'stage2_3d',
      bpVer: 'bp3d_v3',
      projectCode: state.projectCode || 'default',
      specs: {
        houseTypeId: state.requirements.houseTypeId || '',
        holoModelId: state.requirements.holoModelId || '',
        landWidth: state.requirements.landWidth,
        landLength: state.requirements.landLength,
        floors: state.requirements.floors,
        bedrooms: state.requirements.bedrooms,
        style: state.requirements.style,
      },
      exterior: {
        source: state.exterior?.source || 'template',
        previewTemplateId: state.exterior?.previewTemplateId || null,
        previewImageUrl: state.exterior?.previewImageUrl || state.selectedDesignTemplate?.imageUrl || '',
        customPrompt: state.exterior?.customPrompt || '',
        roofType: state.exterior?.roofType || '',
        roofKind: state.exterior?.roofKind || '',
        facadeMaterial: state.exterior?.facadeMaterial || '',
        railingType: state.exterior?.railingType || 'glass',
        gateStyle: state.exterior?.gateStyle || 'modern-slat',
        balconyStyle: state.exterior?.balconyStyle || 'cantilever',
        balconyDepth: state.exterior?.balconyDepth ?? 1.2,
        doorStyle: state.exterior?.doorStyle || 'glass-sliding',
        windowStyle: state.exterior?.windowStyle || 'modern-alu',
        windowCount: state.exterior?.windowCount ?? 3,
      },
        selectedDesignTemplate: state.selectedDesignTemplate
        ? {
            templateId: state.selectedDesignTemplate.templateId,
            imageUrl: state.selectedDesignTemplate.imageUrl || state.selectedDesignTemplate.referenceImageUrl || '',
            customFacadeSpec: state.selectedDesignTemplate.customFacadeSpec || null,
            customEdits: state.selectedDesignTemplate.customEdits || {},
            editNotes: state.selectedDesignTemplate.editNotes || [],
          }
        : null,
      feasibilityDecision: state.feasibilityGate?.approved
        ? {
            approved: true,
            mode: state.feasibilityGate.mode || 'approve_harmonized',
            userNotes: state.feasibilityGate.userNotes || '',
          }
        : null,
      approvedSpatialContract: state.feasibilityGate?.spatialContract || null,
      plan2dDataUrl: state.feasibilityGate?.plan2dDataUrl || null,
      concept3dDataUrl: state.feasibilityGate?.concept3dDataUrl || null,
    });
  }

  async runConceptConsultTurn(userMessage = '', { phase = 'auto', roomId = null } = {}) {
    if (this._conceptConsultInFlight) return false;
    this._conceptConsultInFlight = true;
    const state = architectStore.getState();
    const track = state.workflowTrack || {};
    const uploadedRefs = architectStore.getUploadedReferenceImages?.() || [];
    const curPhase = phase === 'exterior' || phase === 'interior' ? phase : track.conceptPhase || 'exterior';
    const activeRoomId = roomId || track.conceptRoomId || 'living';
    const activePreviewUrl =
      curPhase === 'interior'
        ? track.conceptPreviews?.interior?.[activeRoomId] || null
        : track.conceptPreviews?.exterior || state.exterior?.previewImageUrl || null;
    const baseImageDataUrl =
      typeof activePreviewUrl === 'string' && activePreviewUrl.startsWith('data:image/')
        ? activePreviewUrl
        : uploadedRefs[0]?.dataUrl || null;

    architectStore.setWorkflowTrack({
      llmBusy: true,
      activeTrack: 'concept',
      conceptPhase: curPhase,
      conceptRoomId: activeRoomId,
    });
    const pendingMsg = architectStore.addAssistantMessage(
      curPhase === 'interior'
        ? 'LLM Kiến trúc sư đang phân tích phong cách & vật liệu Nội thất theo yêu cầu của bạn...'
        : 'LLM Kiến trúc sư đang phân tích ảnh ý tưởng & cập nhật chất liệu, kiểu dáng Ngoại thất...',
      { badge: curPhase === 'interior' ? 'LLM Tư vấn Nội thất' : 'LLM Tư vấn Ngoại thất', allowRepeat: true }
    );

    try {
      const res = await cadfabricService.consultConcept({
        userMessage: String(userMessage || ''),
        phase,
        currentPhase: curPhase,
        roomId: activeRoomId,
        requirements: state.requirements || {},
        exterior: state.exterior || {},
        interior: state.interior || {},
        referenceImages: uploadedRefs.map((im) => ({
          name: im.name,
          role: im.role,
          dataUrl: im.dataUrl,
        })),
        baseImageDataUrl,
        generateVisual: true,
        chatHistory: track.consultationHistory || [],
        projectId: state.cadfabric?.projectId || null,
      });
      if (res?.ok) {
        architectStore.applyConceptConsultationResult(res, userMessage, {
          pendingMessageId: pendingMsg?.id || null,
        });
        return true;
      }
      throw new Error(res?.error || 'Chưa nhận được phản hồi tư vấn từ LLM.');
    } catch (err) {
      if (err?.name === 'AbortError' || err?.isAborted) {
        return false;
      }
      architectStore.setWorkflowTrack({ llmBusy: false });
      const msg = `Chưa thể kết nối LLM tư vấn lúc này (${err instanceof Error ? err.message : 'lỗi mạng'}). Bạn có thể thử gửi lại hoặc chuyển thẳng sang Bản vẽ 2D / Dựng 3D.`;
      if (pendingMsg?.id) {
        architectStore.updateMessage(pendingMsg.id, { text: msg, badge: 'LLM Tư vấn' });
      } else {
        architectStore.addAssistantMessage(msg, { badge: 'LLM Tư vấn', allowRepeat: true });
      }
      return false;
    } finally {
      this._conceptConsultInFlight = false;
    }
  }

  async import2DDrawingFile(file, { buildFullDocs = false } = {}) {
    if (!file) return false;
    if (this._import2DInFlight) return false;
    this._import2DInFlight = true;

    const state = architectStore.getState();
    const fileName = String(file.name || 'drawing_2d.dxf');
    const lowerName = fileName.toLowerCase();
    const isCad = lowerName.endsWith('.dxf') || lowerName.endsWith('.dwg');

    architectStore.setWorkflowTrack({
      entryTrack: 'drawing_2d',
      activeTrack: 'drawing_2d',
      llmBusy: true,
    });
    architectStore.addUserMessage(`Nạp bản vẽ kỹ thuật 2D: ${fileName}`, [
      { id: `u2d_${Date.now()}`, name: fileName, kind: 'drawing2d', size: file.size || 0 },
    ]);
    const pendingMsg = architectStore.addAssistantMessage(
      isCad
        ? `Đang đọc bản vẽ CAD 2D (${fileName}), trích xuất tường · phòng · mặt cắt kỹ thuật A-A & dựng mô hình OpenBIM 3D...`
        : `Đang vector hóa ảnh bản vẽ 2D (${fileName}), trích xuất công năng · mặt cắt kỹ thuật A-A & dựng mô hình OpenBIM 3D...`,
      { badge: 'Bản vẽ 2D → 3D OpenBIM', allowRepeat: true }
    );

    const readFileAsDataUrl = (f) =>
      new Promise((resolve, reject) => {
        const reader = new FileReader();
        reader.onload = () => resolve(String(reader.result || ''));
        reader.onerror = () => reject(new Error('Không thể đọc tệp bản vẽ 2D.'));
        reader.readAsDataURL(f);
      });
    const readFileAsText = (f) =>
      new Promise((resolve, reject) => {
        const reader = new FileReader();
        reader.onload = () => resolve(String(reader.result || ''));
        reader.onerror = () => reject(new Error('Không thể đọc tệp DXF.'));
        reader.readAsText(f);
      });

    try {
      const payload = {
        fileName,
        mimeType: file.type || (lowerName.endsWith('.dxf') ? 'application/dxf' : 'image/png'),
        floors: Number(state.requirements?.floors || 2),
        landWidth: Number(state.requirements?.landWidth || 5),
        landLength: Number(state.requirements?.landLength || 16),
        projectCode: state.projectCode,
        projectTitle: `Dự án từ bản vẽ 2D · ${fileName}`,
        buildFullDocs,
      };
      if (lowerName.endsWith('.dxf')) {
        payload.textContent = await readFileAsText(file);
      } else {
        payload.dataUrl = await readFileAsDataUrl(file);
      }

      const res = await cadfabricService.import2DDrawing(payload);
      if (!res?.ok) {
        throw new Error(res?.error || 'Không thể chuyển đổi bản vẽ 2D sang OpenBIM 3D.');
      }
      architectStore.applyImported2DDrawingResult(res, fileName, {
        pendingMessageId: pendingMsg?.id || null,
      });
      architectStore.showToast(`Đã nạp bản vẽ 2D "${fileName}" → dựng xong OpenBIM 3D & Mặt cắt A-A!`);
      return true;
    } catch (err) {
      architectStore.setWorkflowTrack({ llmBusy: false });
      const errText = `Không thể nạp bản vẽ 2D "${fileName}": ${err instanceof Error ? err.message : 'Vui lòng kiểm tra lại định dạng DXF/PNG/JPG.'}`;
      if (pendingMsg?.id) {
        architectStore.updateMessage(pendingMsg.id, { text: errText, badge: 'Bản vẽ 2D → 3D' });
      } else {
        architectStore.addAssistantMessage(errText, { badge: 'Bản vẽ 2D → 3D', allowRepeat: true });
      }
      architectStore.showToast(errText);
      return false;
    } finally {
      this._import2DInFlight = false;
    }
  }

  async runFull3DAndDocsFromCurrentTrack({ openDocsAfter = false } = {}) {
    const state = architectStore.getState();
    const cf = state.cadfabric || {};

    // Case 1: Already have an OpenBIM project (e.g. independently imported from 2D drawing or already built)
    if (cf.active && cf.projectId) {
      const pendingMsg = architectStore.addAssistantMessage(
        'Đang xuất đồng bộ mô hình 3D, Kết cấu TCVN, Hệ thống MEP, Dự toán BOQ & Bộ bản vẽ thi công A3...',
        { badge: 'Xuất 3D & Hồ sơ đầy đủ', allowRepeat: true }
      );
      architectStore.setWorkflowTrack({ activeTrack: 'build_3d_docs', llmBusy: true });
      try {
        const res = await cadfabricService.syncAllStages(cf.projectId, {
          rev: cf.rev || 'rev1',
          staleStages: [3, 4, 5, 6, 7, 8, 9, 10],
          uiPayload: {
            projectCode: state.projectCode,
            projectTitle: state.projectTitle,
            requirements: state.requirements,
            exterior: state.exterior,
            interior: state.interior,
            structure: state.structure,
          },
        });
        if (res?.bundle) {
          architectStore.hydrateCadFabricBackendSession(res.bundle, {
            activateGlb: true,
            stageId: openDocsAfter ? 10 : 2,
            allowAutoOpen3D: !openDocsAfter,
          });
        }
        architectStore.setState({
          currentStage: openDocsAfter ? 10 : 2,
          stageMode: 'editing',
          rightViewTab: openDocsAfter ? 'docs' : '3d',
          activeTopNav: 'chat',
          completedStages: [1, 2, 3, 4, 5, 6, 7, 8, 9, 10],
          staleStages: [],
        });
        architectStore.setWorkflowTrack({ activeTrack: 'build_3d_docs', llmBusy: false });
        const summaryMsg =
          '✓ Đã xuất hoàn chỉnh **Mô hình 3D OpenBIM (GLB + IFC4)** cùng toàn bộ **Hồ sơ thiết kế kỹ thuật** (Kiến trúc, Kết cấu, MEP, Dự toán BOQ & Bộ bản vẽ A3 PDF/DXF/ZIP)!';
        const btns = [
          { id: 'open_3d_view', label: '🧊 Xem 3D & IFC4', actionType: 'track-view-3d-studio', highlight: openDocsAfter },
          { id: 'open_stage10_docs', label: '📦 Mở Bộ hồ sơ & Tải ZIP', actionType: 'track-open-handover-docs', highlight: !openDocsAfter },
        ];
        if (pendingMsg?.id) {
          architectStore.updateMessage(pendingMsg.id, { text: summaryMsg, actionButtons: btns });
        } else {
          architectStore.addAssistantMessage(summaryMsg, { badge: 'Xuất 3D & Hồ sơ đầy đủ', actionButtons: btns });
        }
        return true;
      } catch (err) {
        architectStore.setWorkflowTrack({ llmBusy: false });
        const errMsg = `Lỗi đồng bộ hồ sơ thiết kế: ${err instanceof Error ? err.message : 'Vui lòng thử lại.'}`;
        if (pendingMsg?.id) architectStore.updateMessage(pendingMsg.id, { text: errMsg });
        architectStore.showToast(errMsg);
        return false;
      }
    }

    // Case 2: Starting directly from Track 1 Concept / Images -> build 3D directly (independent of mandatory 2D step!)
    architectStore.setWorkflowTrack({ activeTrack: 'build_3d_docs' });
    await this.requestStage2Build3D({ confirmedCost: false, bypassFeasibilityGate: true });
    return true;
  }

  async runConsultation2DTurn(userMessage = '') {
    const state = architectStore.getState();
    const uploadedRefs = architectStore.getUploadedReferenceImages?.() || [];
    const gate = state.feasibilityGate || {};
    if (this._stage2AuditInFlight) return;
    this._stage2AuditInFlight = true;
    const nextRound = Math.max(1, Number(gate.consultationRound || 0) + 1);
    const statusKey = `consult-2d-thinking-${nextRound}`;
    architectStore.addAssistantMessage(
      nextRound === 1
        ? uploadedRefs.length > 0
          ? 'Kiến trúc sư Tư vấn 2D đang phân tích ảnh tham khảo & phác thảo mặt bằng 2D để trao đổi cùng bạn...'
          : 'Kiến trúc sư Tư vấn 2D đang phân tích yêu cầu & phác thảo mặt bằng 2D các tầng để trao đổi cùng bạn...'
        : 'Kiến trúc sư Tư vấn 2D đang chỉnh sửa mặt bằng 2D theo góp ý của bạn...',
      { actionKey: statusKey, badge: 'Kiến trúc sư Tư vấn 2D', allowRepeat: true }
    );
    try {
      const res = await cadfabricService.consult2DConcept({
        referenceImages: uploadedRefs.map((im) => ({
          name: im.name,
          role: im.role,
          dataUrl: im.dataUrl,
        })),
        landWidth: state.requirements?.landWidth || 8,
        landLength: state.requirements?.landLength || 8,
        floors: state.requirements?.floors || 1,
        prompt: state.prompt || state.exterior?.customPrompt || '',
        chatHistory: gate.consultationHistory || [],
        currentContract: gate.spatialContract || null,
        userMessage: String(userMessage || ''),
        roundIdx: nextRound,
        projectId: state.cadfabric?.projectId || null,
        generate3dPreview: true,
      });
      architectStore.resolveMessages({ actionKeys: [statusKey] });
      if (res?.ok && res?.spatialContract) {
        architectStore.postConsultation2DMessage({
          round: res.round || nextRound,
          replyVi: res.replyVi || '',
          report: res.feasibilityReport || null,
          spatialContract: res.spatialContract,
          validation: res.circulationValidation || null,
          plan2dUrl: res.plan2dAssetUrl || res.plan2dDataUrl || null,
          plan2dThumbUrl: res.plan2dThumbUrl || res.plan2dAssetUrl || res.plan2dDataUrl || null,
          plan2dDataUrl: res.plan2dDataUrl || null,
          plan2dByStoreyUrls: res.plan2dByStoreyDataUrls || null,
          section2dUrl: res.section2dAssetUrl || res.section2dDataUrl || null,
          section2dThumbUrl: res.section2dThumbUrl || res.section2dAssetUrl || res.section2dDataUrl || null,
          section2dDataUrl: res.section2dDataUrl || null,
          concept3dUrl: res.concept3dAssetUrl || res.concept3dDataUrl || null,
          concept3dThumbUrl: res.concept3dThumbUrl || res.concept3dAssetUrl || res.concept3dDataUrl || null,
          concept3dDataUrl: res.concept3dDataUrl || null,
          designSanity: res.designSanity || null,
          ergonomicValidation: res.ergonomicValidation || null,
          quickReplies: res.suggestedQuickReplies || [],
          isExistingProject: false,
        });
        return true;
      }
      architectStore.addAssistantMessage(
        res?.error || 'Chưa nhận được phản hồi mặt bằng 2D, bạn có thể nhập lại yêu cầu hoặc bấm tiếp tục.',
        { badge: 'Kiến trúc sư Tư vấn 2D', allowRepeat: true }
      );
      return false;
    } catch (err) {
      architectStore.resolveMessages({ actionKeys: [statusKey] });
      architectStore.addAssistantMessage(
        `Lỗi kết nối Tư vấn 2D: ${err instanceof Error ? err.message : 'Vui lòng thử lại.'}`,
        { badge: 'Kiến trúc sư Tư vấn 2D', allowRepeat: true }
      );
      return false;
    } finally {
      this._stage2AuditInFlight = false;
    }
  }

  /**
   * Chat-Native Stage 02 3D Build Gate (Section 6.2, 6.3, 6.4, 6.9):
   * - If not logged in -> posts Section 6.2 account prompt inside chat (no modal).
   * - If this exact 3D model was already built/charged -> opens 3D with 0 credit deduction.
   * - If not yet explicitly confirmed -> checks live backend balance & posts compact confirmation.
   * - On explicit confirmation -> HOLDS 150 credits at backend during build, COMMITS only on success,
   *   and RELEASES automatically on failure or cancellation.
   */
  async requestStage2Build3D({ confirmedCost = false, bypassFeasibilityGate = false } = {}) {
    let state = architectStore.getState();

    // 1. Account gate before 3D modeling (Stage 01 & Stage 02 2D stay 100% guest-friendly)
    if (!architectStore.isAuthenticated()) {
      architectStore.postStage2LoginPrompt();
      return;
    }

    // 1b. Authoritative backend authorization for Stage 02 3D build
    const authCheck = await stageAccessService.authorizeStage(2, {
      action: 'build_3d',
      projectId: state.projectCode,
    });
    if (!authCheck.ok || !authCheck.allowed) {
      if (authCheck.status === 401 || authCheck.code === 'AUTH_REQUIRED') {
        architectStore.clearAuthSession();
        architectStore.postStage2LoginPrompt();
        return;
      }
      architectStore.showToast(authCheck.error || 'Chưa thể xác minh quyền dựng mô hình 3D.');
      return;
    }
    if (authCheck.user) {
      architectStore.syncAccountFromBackend(authCheck.user);
      state = architectStore.getState();
    }

    // 1c. Interactive Multi-Turn 2D + AI 3D Concept Consultant Gate (runs BEFORE 3D for new designs!)
    const existing3D = hasExisting3DModel(state);
    if (
      !bypassFeasibilityGate &&
      !existing3D &&
      !state.feasibilityGate?.approved
    ) {
      await this.runConsultation2DTurn('');
      return;
    }

    const taskHash = this._computeStage23DHash(state);
    const cached3DRes = aiService.getCachedResult(taskHash);
    const hasBlueprintReady = Boolean(
      cached3DRes?.bundle?.cadModel?.blueprint3d?.elements?.length ||
        state.cadfabric?.bundle?.cadModel?.blueprint3d?.elements?.length
    );
    const hasGlbOrBpReady = Boolean(
      hasBlueprintReady ||
        cached3DRes?.bundle?.assets?.glbUrl ||
        state.cadfabric?.bundle?.assets?.glbUrl
    );
    const alreadyBuiltOrCharged =
      (hasGlbOrBpReady &&
        (state.exterior?.generated3DHash === taskHash ||
          Boolean(cached3DRes) ||
          (state.account?.chargedTaskIds || []).includes(taskHash))) ||
      hasExisting3DModel(state);

    // 2. Viewing/re-opening an already generated 3D model is strictly FREE (0 credit)
    if (alreadyBuiltOrCharged) {
      if (cached3DRes?.bundle) {
        architectStore.hydrateCadFabricBackendSession(cached3DRes.bundle, { activateGlb: false, stageId: 2 });
      }
      const curState = architectStore.getState();
      architectStore.setState({
        currentStage: 2,
        stageMode: 'editing',
        rightViewTab: '3d',
        activeTopNav: 'chat',
        pendingResumeAction: null,
        exterior: {
          ...curState.exterior,
          phase: '3d',
          generated3DHash: taskHash,
        },
      });
      architectStore.showToast('Mở lại mô hình 3D đã tạo — miễn phí (0 credit).');
      return;
    }

    // 3. Sync authoritative balance from backend before confirming or holding
    const liveAccount = await paymentService.fetchAccountState();
    if (liveAccount.ok && liveAccount.user) {
      architectStore.syncAccountFromBackend(liveAccount.user);
      state = architectStore.getState();
    } else if (liveAccount.status === 401) {
      architectStore.clearAuthSession();
      architectStore.postStage2LoginPrompt();
      return;
    }

    const costCredits = CREDIT_POLICY_CONFIG.stage2Build3DCostCredits;
    const availableBalance = state.availableCredits ?? state.credits;

    // 4. Insufficient credits -> Section 6.5 inline chat notice + top-up trigger
    if (availableBalance < costCredits) {
      architectStore.postInsufficientCreditsPrompt(availableBalance, costCredits, {
        type: 'stage2-3d',
        confirmed: Boolean(confirmedCost),
      });
      return;
    }

    // 5. Require explicit user confirmation in chat before holding/deducting credits
    if (!confirmedCost) {
      architectStore.saveProjectCheckpoint({ type: 'stage2-3d', confirmed: false });
      architectStore.post3DCostConfirmPrompt();
      return;
    }

    // 6. Server-side atomic credit HOLD (150 credit) — only committed after 3D succeeds
    const holdRes = await paymentService.holdTaskCredits({
      taskId: taskHash,
      taskType: 'stage2_build_3d',
      stageId: 2,
      projectId: state.projectCode,
      approvedMaxCredits: costCredits,
    });

    if (!holdRes.ok) {
      if (holdRes.code === 'INSUFFICIENT_CREDITS' || holdRes.status === 402) {
        if (holdRes.user) architectStore.syncAccountFromBackend(holdRes.user);
        architectStore.postInsufficientCreditsPrompt(
          holdRes.credits ?? architectStore.getState().credits,
          holdRes.requiredCredits || costCredits,
          { type: 'stage2-3d', confirmed: true }
        );
        return;
      }
      if (holdRes.status === 401) {
        architectStore.postStage2LoginPrompt();
        return;
      }
      architectStore.addAssistantMessage(
        holdRes.error || 'Chưa thể kiểm tra credit lúc này. Vui lòng thử lại.',
        { actionKey: 'billing-hold-error' }
      );
      return;
    }

    const hasActiveHold = !holdRes.alreadyCharged && Number(holdRes.heldCredits) > 0;
    if (holdRes.user) {
      architectStore.syncAccountFromBackend(holdRes.user);
    }

    // 7. Phase 1: Wait on backend AI Architect + OpenBIM + Blender synthesis BEFORE presenting 3D on web
    this.cancel();
    const abortController = new AbortController();
    this.activeAbortController = abortController;

    const latestBeforeBuild = architectStore.getState();
    architectStore.setState({
      currentStage: 2,
      stageMode: 'designing',
      designMode: false,
      rightViewTab: '3d',
      activeTopNav: 'chat',
      designProgress: 6,
      designStepIndex: 0,
      designSpeed: 1,
      pendingResumeAction: null,
      studio: {
        ...latestBeforeBuild.studio,
        awaitingAiSynthesis: true,
        isBuilding3D: false,
        buildPercent: 0,
        buildStepIndex: 0,
        aiSynthesisPercent: 8,
        aiSynthesisMessage: 'Đang kết nối AI Kiến trúc sư & gửi hồ sơ thiết kế...',
      },
      exterior: {
        ...latestBeforeBuild.exterior,
        phase: '3d',
      },
    });

    this.awaitingRealResult = true;
    this.pendingResultData = null;

    const finalize3D = async (result) => {
      architectStore.applyAi3DSynthesisResult(result);
      let deductedNow = 0;
      if (hasActiveHold) {
        const commitRes = await paymentService.commitTaskCredits(taskHash);
        if (commitRes.ok) {
          deductedNow = Number(commitRes.deductedCredits) || 0;
          if (commitRes.user) {
            architectStore.syncAccountFromBackend(commitRes.user);
          }
        }
      }

      const cur = architectStore.getState();
      const completed = Array.from(new Set([...cur.completedStages, 2])).sort((a, b) => a - b);

      architectStore.setState({
        currentStage: 2,
        stageMode: 'editing',
        designProgress: 100,
        spentCredits: deductedNow > 0 ? (cur.spentCredits || 0) + deductedNow : cur.spentCredits || 0,
        spentVnd:
          deductedNow > 0
            ? (cur.spentVnd || 0) + deductedNow * CREDIT_POLICY_CONFIG.creditToVndRate
            : cur.spentVnd || 0,
        completedStages: completed,
        studio: {
          ...cur.studio,
          awaitingAiSynthesis: false,
          isBuilding3D: false,
          buildPercent: 100,
          buildStepIndex: 9,
        },
        exterior: {
          ...cur.exterior,
          phase: '3d',
          generated3DHash: result.hash || taskHash,
        },
      });

      const remainingCredits = architectStore.getState().credits;
      const receiptLine =
        deductedNow > 0
          ? `✓ Hoàn thành · −${deductedNow.toLocaleString('vi-VN')} credit · Còn lại ${remainingCredits.toLocaleString('vi-VN')} credit`
          : null;
      const aiSyn = result?.aiSynthesis || result?.bundle?.aiSynthesis;
      const planBlocks = [];
      if (aiSyn?.style_label_vi) {
        planBlocks.push(`🎨 Phong cách phân tích: ${aiSyn.style_label_vi}`);
      }
      if (Array.isArray(aiSyn?.detected_elements_vi) && aiSyn.detected_elements_vi.length > 0) {
        planBlocks.push(`🔍 Thành phần ảnh: ${aiSyn.detected_elements_vi.slice(0, 4).join(' · ')}`);
      }
      if (Array.isArray(aiSyn?.build_steps_vi) && aiSyn.build_steps_vi.length > 0) {
        planBlocks.push(`📐 Kế hoạch dựng 3D: ${aiSyn.build_steps_vi.slice(0, 4).join(' → ')}`);
      }
      if (aiSyn?.rationale_vi) {
        planBlocks.push(`💡 Thuyết minh AI: ${aiSyn.rationale_vi}`);
      }
      const aiRationale = planBlocks.length > 0 ? `\n\n${planBlocks.join('\n')}` : '';
      const criticScore = Number(result?.bundle?.assets?.gauntlet?.criticScore ?? 0);
      const lowScoreWarn =
        criticScore > 0 && criticScore < 75
          ? `\n\n⚠️ **AI tự đánh giá độ khớp ${Math.round(criticScore)}/100** — bạn hãy kiểm tra kỹ mô hình 3D ở bên phải hoặc bấm **Góp ý để AI sửa lại 3D** trước khi chốt sang ngân sách.`
          : '';

      architectStore.addAssistantMessage(
        `Đã dựng xong mô hình ngoại thất 3D. Nhấp trực tiếp lên từng bộ phận trên mô hình hoặc bấm **Góp ý để AI sửa lại 3D**, sau đó xác nhận để sang ước tính ngân sách.${lowScoreWarn}${aiRationale}`,
        {
          actionKey: 'stage-complete-2-3d',
          metaLine: receiptLine,
          actionButtons: [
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
          ],
        }
      );
    };

    this.pendingCompletionHandler = finalize3D;
    this.startDesigning(2, { gatedByAsyncResult: true });

    try {
      const result = await aiService.generateExterior3D({
        requirements: latestBeforeBuild.requirements,
        exterior: latestBeforeBuild.exterior,
        interior: latestBeforeBuild.interior || null,
        conceptConsultation: latestBeforeBuild.workflowTrack
          ? {
              entryTrack: latestBeforeBuild.workflowTrack.entryTrack || 'concept',
              conceptPhase: latestBeforeBuild.workflowTrack.conceptPhase || 'exterior',
              materialBoard: latestBeforeBuild.workflowTrack.materialBoard || null,
              lastAppliedChanges: latestBeforeBuild.workflowTrack.lastAppliedChanges || [],
            }
          : null,
        referenceImages: architectStore.getUploadedReferenceImages(),
        selectedDesignTemplate: latestBeforeBuild.selectedDesignTemplate,
        studioPartMaterials: latestBeforeBuild.studio?.partMaterials || null,
        projectCode: latestBeforeBuild.projectCode,
        projectTitle: latestBeforeBuild.projectTitle,
        cadfabricProjectId: latestBeforeBuild.cadfabric?.projectId || null,
        rev: latestBeforeBuild.cadfabric?.rev || 'rev1',
        feasibilityDecision: latestBeforeBuild.feasibilityGate?.approved
          ? {
              approved: true,
              mode: latestBeforeBuild.feasibilityGate.mode || 'approve_harmonized',
              userNotes: latestBeforeBuild.feasibilityGate.userNotes || '',
            }
          : null,
        feasibilityReport: latestBeforeBuild.feasibilityGate?.report || null,
        approvedSpatialContract: latestBeforeBuild.feasibilityGate?.spatialContract || null,
        plan2dDataUrl: latestBeforeBuild.feasibilityGate?.plan2dDataUrl || null,
        section2dDataUrl:
          latestBeforeBuild.workflowTrack?.section2dDataUrl ||
          latestBeforeBuild.feasibilityGate?.section2dDataUrl ||
          null,
        concept3dDataUrl: latestBeforeBuild.feasibilityGate?.concept3dDataUrl || null,
        onProgress: (ev) => {
          if (abortController.signal.aborted) return;
          const pct = Math.max(8, Math.min(98, Number(ev?.percent) || 20));
          architectStore.updateStudio({
            awaitingAiSynthesis: true,
            aiSynthesisPercent: pct,
            aiSynthesisMessage: ev?.message || 'AI đang tổng hợp mô hình 3D...',
          });
          architectStore.setState({
            designProgress: Math.min(45, Math.max(8, Math.round(pct * 0.45))),
          });
        },
        signal: abortController.signal,
      });

      if (abortController.signal.aborted) {
        architectStore.updateStudio({ awaitingAiSynthesis: false, isBuilding3D: false });
        if (hasActiveHold) {
          const rel = await paymentService.releaseTaskCredits(taskHash, 'aborted');
          if (rel.ok && rel.user) architectStore.syncAccountFromBackend(rel.user);
        }
        return;
      }

      const hasPendingSovereign = Boolean(
        result?.sovereignJobId &&
          !String(result?.bundle?.assets?.glbUrl || '').includes('sovereign_scene.glb')
      );

      architectStore.applyAi3DSynthesisResult(result);
      this.pendingResultData = result;

      if (hasPendingSovereign) {
        if (this.rafId !== null) {
          window.cancelAnimationFrame(this.rafId);
          this.rafId = null;
        }
        this.runningStageId = null;
        this.awaitingRealResult = true;
        this.cadSequenceFinished = false;
        this._pendingSovereignJobId = result.sovereignJobId;
        this._pendingSovereignErrorHandler = async (sovErr) => {
          if (hasActiveHold) {
            try {
              const releaseRes = await paymentService.releaseTaskCredits(taskHash, 'failed');
              if (releaseRes.ok && releaseRes.user) {
                architectStore.syncAccountFromBackend(releaseRes.user);
              }
            } catch {
              // ignore release fallback
            }
          }
          architectStore.addAssistantMessage(
            `Chưa thể hoàn tất Sovereign 3D Studio (${sovErr?.message || 'lỗi kết nối Blender'}). Credit tạm giữ đã được giải phóng, không bị trừ.`,
            { actionKey: 'stage2-3d-failed' }
          );
        };
        const curBeforeWait = architectStore.getState();
        architectStore.setState({
          currentStage: 2,
          stageMode: 'editing',
          rightViewTab: '3d',
          designProgress: 12,
          studio: {
            ...curBeforeWait.studio,
            awaitingAiSynthesis: false,
            isBuilding3D: false,
            gauntletBusy: true,
            activeSovereignJobId: result.sovereignJobId,
          },
          exterior: {
            ...curBeforeWait.exterior,
            phase: '3d',
          },
        });
        return;
      }

      this.awaitingRealResult = false;
      this.cadSequenceFinished = false;

      if (result.fromCache || (!result?.bundle && !isMockBackendMode())) {
        architectStore.updateStudio({ awaitingAiSynthesis: false, isBuilding3D: false });
        this.cancel();
        await finalize3D(result);
        return;
      }

      // Backend AI + OpenBIM + Blender finished cleanly; release Phase 1 -> launch Phase 2 CAD cursor replay
      const latestCur = architectStore.getState();
      architectStore.setState({
        designProgress: 0,
        designStepIndex: 0,
        studio: {
          ...latestCur.studio,
          awaitingAiSynthesis: false,
          isBuilding3D: true,
          buildPercent: 0,
          buildStepIndex: 0,
          aiSynthesisPercent: 100,
          aiSynthesisMessage: 'Máy chủ đã dựng xong OpenBIM & Blender · Bắt đầu trình diễn CAD...',
          cadPresentationNonce: (latestCur.studio?.cadPresentationNonce || 0) + 1,
        },
      });
    } catch (err) {
      architectStore.updateStudio({ awaitingAiSynthesis: false, isBuilding3D: false });
      // Failed or cancelled 3D build MUST release held credits immediately
      if (hasActiveHold) {
        const releaseRes = await paymentService.releaseTaskCredits(taskHash, err?.name === 'AbortError' ? 'cancelled' : 'failed');
        if (releaseRes.ok && releaseRes.user) {
          architectStore.syncAccountFromBackend(releaseRes.user);
        }
      }
      if (err?.name === 'AbortError') return;
      this.cancel();
      architectStore.setState({
        currentStage: 2,
        stageMode: 'editing',
        designProgress: 0,
        exterior: {
          ...architectStore.getState().exterior,
          phase: '2d',
        },
      });
      architectStore.addAssistantMessage(
        `Chưa thể dựng mô hình 3D lúc này (${err?.message || 'lỗi kết nối'}). Credit tạm giữ đã được giải phóng, không bị trừ.`,
        { actionKey: 'stage2-3d-failed' }
      );
    }
  }

  /**
   * Section 6.3 & 6.4: Evaluates a Heavy Task prompt via backend rules (0 AI calls)
   * and displays the compact Heavy Task confirmation card directly inside chat.
   */
  async requestHeavyTaskInChat(promptText) {
    let state = architectStore.getState();
    const stageId = state.currentStage || 2;
    const taskId = buildRequestHash({
      task: 'heavy_task',
      project: state.projectCode,
      stageId,
      prompt: String(promptText || '').trim().toLowerCase(),
    });

    if (!state.account?.isRegistered) {
      architectStore.saveProjectCheckpoint({
        type: 'heavy-task',
        taskId,
        prompt: promptText,
        stageId,
        confirmed: false,
      });
      architectStore.postStage2LoginPrompt();
      return;
    }

    const estRes = await paymentService.estimateTask({
      taskType: 'heavy_redesign',
      stageId,
      projectId: state.projectCode,
      prompt: promptText,
      isMajorChange: true,
    });

    if (!estRes.ok) {
      if (estRes.status === 401) {
        architectStore.postStage2LoginPrompt();
        return;
      }
      architectStore.addAssistantMessage(
        estRes.error || 'Chưa thể ước tính chi phí tác vụ lúc này. Vui lòng thử lại.'
      );
      return;
    }

    if (estRes.user) {
      architectStore.syncAccountFromBackend(estRes.user);
      state = architectStore.getState();
    }

    architectStore.postHeavyTaskConfirmPrompt({
      taskId,
      prompt: promptText,
      estimate: estRes.estimate,
      availableCredits: estRes.availableCredits ?? state.credits,
      stageId,
    });
  }

  /**
   * Executes a user-confirmed Heavy Task using atomic backend Hold -> Commit / Release.
   */
  async executeConfirmedHeavyTask({ taskId, prompt, stageId = 2, estimatedCredits = 280 }) {
    const state = architectStore.getState();
    if (!state.account?.isRegistered) {
      architectStore.postStage2LoginPrompt();
      return;
    }

    const holdRes = await paymentService.holdTaskCredits({
      taskId,
      taskType: 'heavy_redesign',
      stageId,
      projectId: state.projectCode,
      prompt,
      isMajorChange: true,
      approvedMaxCredits: Number(estimatedCredits) || 280,
    });

    if (!holdRes.ok) {
      if (holdRes.code === 'INSUFFICIENT_CREDITS' || holdRes.status === 402) {
        if (holdRes.user) architectStore.syncAccountFromBackend(holdRes.user);
        architectStore.postInsufficientCreditsPrompt(
          holdRes.credits ?? architectStore.getState().credits,
          holdRes.requiredCredits || estimatedCredits,
          {
            type: 'heavy-task',
            taskId,
            prompt,
            stageId,
            estimatedCredits: holdRes.requiredCredits || estimatedCredits,
            confirmed: true,
          }
        );
        return;
      }
      if (holdRes.code === 'EXCEEDS_APPROVED_BUDGET' && holdRes.estimate) {
        architectStore.postHeavyTaskConfirmPrompt({
          taskId,
          prompt,
          estimate: holdRes.estimate,
          availableCredits: architectStore.getState().credits,
          stageId,
        });
        return;
      }
      architectStore.addAssistantMessage(holdRes.error || 'Chưa thể khởi chạy tác vụ chuyên sâu.');
      return;
    }

    const hasActiveHold = !holdRes.alreadyCharged && Number(holdRes.heldCredits) > 0;
    if (holdRes.user) architectStore.syncAccountFromBackend(holdRes.user);

    architectStore.setState({ pendingResumeAction: null });
    architectStore.applyNaturalLanguagePrompt(prompt);

    try {
      const curHeavy = architectStore.getState();
      const jobRes = await aiService.dispatchGenerationJob({
        id: taskId,
        prompt,
        stageId,
        projectCode: curHeavy.projectCode,
        projectTitle: curHeavy.projectTitle,
        houseTypeId: curHeavy.requirements?.houseTypeId,
        requirements: curHeavy.requirements,
        cadfabricProjectId: curHeavy.cadfabric?.projectId || null,
        rev: curHeavy.cadfabric?.rev || 'rev1',
        selectedTemplateId: curHeavy.selectedDesignTemplate?.templateId || null,
        preferences: curHeavy.preferences,
        attachments: [],
      });
      if (!jobRes || jobRes.ok === false) {
        throw new Error(jobRes?.error || 'Tác vụ chuyên sâu thất bại trên máy chủ.');
      }
      if (jobRes?.bundle) {
        architectStore.hydrateCadFabricBackendSession(jobRes.bundle, { activateGlb: false, stageId });
      }

      let deducted = 0;
      if (hasActiveHold) {
        const commitRes = await paymentService.commitTaskCredits(taskId);
        if (commitRes.ok) {
          deducted = Number(commitRes.deductedCredits) || 0;
          if (commitRes.user) architectStore.syncAccountFromBackend(commitRes.user);
        }
      }

      architectStore.markDownstreamStale(stageId);
      const remaining = architectStore.getState().credits;
      const receiptLine =
        deducted > 0
          ? `✓ Hoàn thành · −${deducted.toLocaleString('vi-VN')} credit · Còn lại ${remaining.toLocaleString('vi-VN')} credit`
          : '✓ Hoàn thành · Không trừ thêm credit';

      architectStore.addAssistantMessage(
        'Đã hoàn tất cập nhật chuyên sâu toàn bộ phương án kiến trúc & mô hình 3D theo yêu cầu của bạn.',
        {
          actionKey: `heavy-done-${taskId}`,
          metaLine: receiptLine,
        }
      );
    } catch {
      if (hasActiveHold) {
        const rel = await paymentService.releaseTaskCredits(taskId, 'failed');
        if (rel.ok && rel.user) architectStore.syncAccountFromBackend(rel.user);
      }
      architectStore.addAssistantMessage(
        'Tác vụ chuyên sâu chưa thể hoàn tất. Credit tạm giữ đã được giải phóng.'
      );
    }
  }

  /**
   * Creates a backend QR payment order (Full Package per project, fixed pack, or custom VND) inline in chat.
   */
  async createPaymentOrderInChat({ kind, packId, customAmountVnd }) {
    const state = architectStore.getState();
    if (!state.account?.isRegistered) {
      architectStore.postInlineAuthCard('register');
      return;
    }

    architectStore.saveProjectCheckpoint();
    const res = await paymentService.createOrder({
      kind,
      packId,
      customAmountVnd,
      projectId: state.projectCode,
    });
    if (!res.ok) {
      if (res.status === 401) {
        architectStore.postInlineAuthCard('login');
        return;
      }
      architectStore.addAssistantMessage(
        res.error || 'Chưa thể tạo mã QR thanh toán lúc này. Vui lòng thử lại.'
      );
      return;
    }

    if (res.alreadyActive && res.user) {
      architectStore.syncAccountFromBackend(res.user);
      architectStore.addAssistantMessage(
        'Gói thiết kế hoàn chỉnh cho dự án này đã được kích hoạt. AI đang tiếp tục triển khai công trình.'
      );
      this.resumeAfterPayment('full_package');
      return;
    }

    if (res.order) {
      architectStore.postQrPaymentCard(res.order);
    }
  }

  /**
   * Queries backend for real payment status (never fakes success on client).
   */
  async checkPaymentOrderStatus(orderId) {
    const res = await paymentService.checkOrderStatus(orderId);
    if (!res.ok) {
      architectStore.showToast(res.error || 'Chưa thể kiểm tra trạng thái thanh toán.');
      return;
    }
    architectStore.updatePaymentOrder(res.order, res.user);
    if (res.order?.status === 'paid') {
      this._handleVerifiedOrderPaid(res.order, res.user);
    } else {
      architectStore.showToast('Đang chờ xác nhận thanh toán từ hệ thống...');
    }
  }

  /**
   * Explicitly labeled Demo-Mode test confirmation (only active when backend has no live payment gateway).
   */
  async confirmDemoOrderPayment(orderId) {
    const res = await paymentService.confirmDemoOrder(orderId);
    if (!res.ok) {
      architectStore.showToast(res.error || 'Không thể xác nhận giao dịch thử nghiệm.');
      return;
    }
    architectStore.updatePaymentOrder(res.order, res.user);
    if (res.order?.status === 'paid') {
      this._handleVerifiedOrderPaid(res.order, res.user);
    }
  }

  _handleVerifiedOrderPaid(order, user) {
    if (user) {
      architectStore.syncAccountFromBackend(user);
    }
    const demoTag = order.confirmedVia === 'demo' ? ' · Chế độ thử nghiệm' : '';

    if (order.kind === 'full_package') {
      architectStore.addAssistantMessage(
        'Thanh toán thành công! AI sẽ tiếp tục thiết kế ngôi nhà của bạn.',
        {
          actionKey: `order-paid-${order.orderId}`,
          metaLine: `✓ Đã kích hoạt Gói thiết kế hoàn chỉnh (GĐ 05–10)${demoTag}`,
        }
      );
      architectStore.showToast('Đã kích hoạt Gói thiết kế hoàn chỉnh!');
      this.resumeAfterPayment('full_package');
    } else {
      const balance = architectStore.getState().credits;
      architectStore.addAssistantMessage(
        'Thanh toán thành công! AI sẽ tiếp tục thiết kế ngôi nhà của bạn.',
        {
          actionKey: `order-paid-${order.orderId}`,
          metaLine: `✓ Đã nạp +${order.creditsGranted.toLocaleString('vi-VN')} credit · Số dư: ${balance.toLocaleString('vi-VN')} credit${demoTag}`,
        }
      );
      architectStore.showToast(`Đã cộng +${order.creditsGranted.toLocaleString('vi-VN')} credit`);
      this.resumeAfterPayment('topup');
    }
  }

  /**
   * Section 6.7: Automatically resumes the exact pending task saved prior to login or payment
   * without asking the user to re-enter specs or re-type prompts.
   */
  resumeAfterPayment(kind) {
    const pending = architectStore.getState().pendingResumeAction;
    if (!pending) return;

    if (pending.type === 'stage-go' && pending.stageId >= 5) {
      if (architectStore.hasCurrentProjectFullPackage()) {
        const targetStage = pending.stageId;
        architectStore.setState({ pendingResumeAction: null });
        this.goToStage(targetStage, { skipConfirm: true });
      }
      return;
    }

    if (pending.type === 'stage2-3d' && kind === 'topup') {
      const credits = architectStore.getState().credits;
      if (credits >= CREDIT_POLICY_CONFIG.stage2Build3DCostCredits) {
        this.requestStage2Build3D({ confirmedCost: true });
      }
      return;
    }

    if (pending.type === 'heavy-task' && kind === 'topup') {
      const credits = architectStore.getState().credits;
      if (credits >= (pending.estimatedCredits || 280) && pending.confirmed) {
        this.executeConfirmedHeavyTask(pending);
      }
    }
  }

  /**
   * Automatically resumes the exact pending task immediately after OTP login/registration succeeds.
   */
  async resumeAfterLogin(resumeAction = null) {
    const pending = resumeAction || architectStore.getState().pendingResumeAction;
    if (!pending) return;

    if (pending.type === 'stage2-3d') {
      architectStore.setState({ pendingResumeAction: null });
      await this.requestStage2Build3D({ confirmedCost: Boolean(pending.confirmed) });
      return;
    }

    if (pending.type === 'stage-go' && Number(pending.stageId) >= 3) {
      const targetStage = Number(pending.stageId);
      const targetTab = pending.targetTab || null;
      architectStore.setState({ pendingResumeAction: null });
      await this.goToStage(targetStage, {
        skipConfirm: true,
        targetTab,
      });
      return;
    }

    if (pending.type === 'heavy-task' && pending.prompt) {
      architectStore.setState({ pendingResumeAction: null });
      await this.requestHeavyTaskInChat(pending.prompt);
    }
  }

  /**
   * Explicitly confirms Stage 02 3D exterior and advances to Stage 03 Preliminary Budget.
   */
  async confirmStage2AndGoToBudget() {
    const ok = architectStore.confirmStage2Exterior();
    if (!ok) return false;
    const budget = architectStore.getComputedBudget();
    architectStore.showToast(
      `Đã xác nhận ngoại thất 3D · Đồng bộ ngân sách ${(budget.minM / 1000).toFixed(2).replace('.', ',')} – ${(budget.maxM / 1000).toFixed(2).replace('.', ',')} tỷ`
    );
    return this.goToStage(3);
  }

  confirmPendingPaidStage() {
    const pending = architectStore.getState().pendingPaidStage;
    if (!pending) return;
    this.goToStage(pending.stageId, { forceRun: true, skipConfirm: true });
  }

  cancelPendingPaidStage() {
    architectStore.setState({ pendingPaidStage: null });
  }

  /**
   * Debug/Showcase replay: runs the client sequential 3D CAD presentation from the
   * already-hydrated server bundle at 0 credit cost and returns cleanly to 3D editing.
   */
  replayLocalStagePresentation(stageId) {
    const clamped = Math.max(2, Math.min(9, Number(stageId) || 2));
    const stageMeta = WORKFLOW_STAGES[clamped - 1];
    if (!stageMeta) return false;

    this.cancel();
    const cur = architectStore.getState();
    this.runningStageId = clamped;
    this.progress = 0;
    this.lastTimestamp = 0;
    this.awaitingRealResult = false;
    this.cadSequenceFinished = false;
    this.pendingResultData = { replayOnly: true };
    this.pendingCompletionHandler = () => {
      const latest = architectStore.getState();
      architectStore.setState({
        stageMode: 'editing',
        rightViewTab: '3d',
        designProgress: 100,
        studio: {
          ...latest.studio,
          awaitingAiSynthesis: false,
          isBuilding3D: false,
        },
      });
    };

    architectStore.setState({
      activeTopNav: 'chat',
      currentStage: clamped,
      stageMode: 'designing',
      rightViewTab: '3d',
      designProgress: 0,
      designStepIndex: 0,
      designSpeed: cur.designSpeed || 1,
      exterior: clamped === 2 ? { ...cur.exterior, phase: '3d' } : cur.exterior,
      studio: {
        ...cur.studio,
        awaitingAiSynthesis: false,
        isBuilding3D: false,
        cadPresentationNonce: (cur.studio?.cadPresentationNonce || 0) + 1,
      },
    });
    return true;
  }

  startDesigning(stageId, { gatedByAsyncResult = false, targetTab = null, forceRun = false } = {}) {
    if (stageId >= 3 && !architectStore.isAuthenticated()) {
      architectStore.postStageLoginPrompt({ stageId });
      return;
    }
    if (!gatedByAsyncResult) {
      this.cancel();
    } else if (this.rafId !== null) {
      window.cancelAnimationFrame(this.rafId);
      this.rafId = null;
    }

    const stageMeta = WORKFLOW_STAGES[stageId - 1];
    if (!stageMeta) return;

    this.runningStageId = stageId;
    this.progress = 0;
    this.lastTimestamp = 0;
    this.cadSequenceFinished = false;

    if (!gatedByAsyncResult) {
      const curStateBeforeRun = architectStore.getState();
      architectStore.setState({
        ...clearedTransientStudioPatch(curStateBeforeRun),
        currentStage: stageId,
        stageMode: 'designing',
        designMode: false,
        designProgress: 0,
        designStepIndex: 0,
        designSpeed: 1,
        rightViewTab: targetTab || stageMeta.defaultTab,
        activeTopNav: 'chat',
      });
    }

    // Stages 02–10 execute real backend deliverable compilation FIRST (Phase 1 waiting),
    // then replay the animated CAD cursor strictly from the hydrated server bundle (Phase 2).
    if (stageId >= 2) {
      if (!gatedByAsyncResult) {
        const curBeforeStage = architectStore.getState();
        architectStore.updateStudio({
          awaitingAiSynthesis: true,
          isBuilding3D: false,
          aiSynthesisPercent: 15,
          aiSynthesisMessage:
            stageId === 10
              ? 'Đang đóng gói hồ sơ kỹ thuật (PDF A3, DXF, IFC4, BOQ XLSX & ZIP)...'
              : `Máy chủ AI Architect đang biên dịch dữ liệu GĐ ${stageMeta.code}/10 (${stageMeta.title})...`,
        });

        const abortController = new AbortController();
        this.activeAbortController = abortController;
        this.awaitingRealResult = true;
        this.cadSequenceFinished = false;
        aiService
          .simulateStage(stageId, {
            state: curBeforeStage,
            speed: curBeforeStage.designSpeed || 1,
            onStep: ({ stepIndex, progress }) => {
              if (this.runningStageId !== stageId) return;
              const curStageState = architectStore.getState();
              architectStore.setState({
                designStepIndex: stepIndex,
                designProgress: Math.max(curStageState.designProgress || 0, Math.min(45, Math.round(progress * 0.45))),
                studio: {
                  ...curStageState.studio,
                  aiSynthesisPercent: Math.max(15, Math.min(95, Number(progress) || 15)),
                },
              });
            },
          })
          .then((res) => {
            if (this.runningStageId !== stageId) return;
            if (res?.bundle) {
              architectStore.hydrateCadFabricBackendSession(res.bundle, {
                activateGlb: false,
                stageId,
              });
            }
            this.awaitingRealResult = false;
            this.cadSequenceFinished = false;

            const cur = architectStore.getState();
            const hasServerBundle = Boolean(cur.cadfabric?.active && cur.cadfabric?.bundle);
            const hasSovereignGlb = Boolean(
              cur.cadfabric?.bundle?.assets?.gauntlet?.sovereignGlbUrl ||
              String(cur.cadfabric?.bundle?.assets?.glbUrl || '').includes('sovereign_scene.glb')
            );
            const skipDuplicateStage5 =
              stageId === 5 &&
              !forceRun &&
              !hasSovereignGlb &&
              Boolean(cur.exterior?.generated3DHash) &&
              !(cur.staleStages || []).includes(5);
            if (stageId === 10 || skipDuplicateStage5 || (stageId !== 4 && !hasServerBundle && !isMockBackendMode())) {
              architectStore.updateStudio({ awaitingAiSynthesis: false, isBuilding3D: false });
              this.completeStage(stageId);
              return;
            }

            architectStore.setState({
              designProgress: 0,
              designStepIndex: 0,
              studio: {
                ...cur.studio,
                awaitingAiSynthesis: false,
                aiSynthesisPercent: 100,
                aiSynthesisMessage: `Đã hoàn tất biên dịch GĐ ${stageMeta.code}/10 · Đang trình diễn CAD...`,
                cadPresentationNonce: (cur.studio?.cadPresentationNonce || 0) + 1,
              },
            });
          })
          .catch(() => {
            if (this.runningStageId !== stageId) return;
            architectStore.updateStudio({ awaitingAiSynthesis: false, isBuilding3D: false });
            this.awaitingRealResult = false;
            this.completeStage(stageId);
          });
      }
      return;
    }

    // Stage 01 uses the shared Simulation Engine timing plan
    const s1Plan = aiService.getStageSimulationPlan(1);
    const s1Duration = Math.max(1200, Number(s1Plan?.durationMs) || 1400);
    const tick = (ts) => {
      if (this.runningStageId !== stageId) return;
      if (!this.lastTimestamp) this.lastTimestamp = ts;
      const dt = Math.min(80, ts - this.lastTimestamp);
      this.lastTimestamp = ts;

      const speed = architectStore.getState().designSpeed || 1;
      const ratePerMs = (100 / s1Duration) * speed;
      this.progress = Math.min(100, this.progress + dt * ratePerMs);

      const stepIdx = this.progress < 34 ? 0 : this.progress < 72 ? 1 : 2;
      architectStore.setState({
        designProgress: Math.round(this.progress),
        designStepIndex: stepIdx,
      });

      if (this.progress >= 100) {
        this.completeStage(stageId);
        return;
      }

      this.rafId = window.requestAnimationFrame(tick);
    };

    this.rafId = window.requestAnimationFrame(tick);
  }

  /**
   * Called by CadWorkspaceController once all real structured CAD commands have been executed.
   * Only completes if any pending async AI/Demo promise has also resolved!
   */
  notifyCadSequenceComplete(stageId) {
    if (this.runningStageId !== stageId) return;
    this.cadSequenceFinished = true;

    if (this.awaitingRealResult) {
      architectStore.showToast('Đã dựng xong hình học CAD — đang chờ đồng bộ kết quả thiết kế...');
      return;
    }

    if (typeof this.pendingCompletionHandler === 'function' && this.pendingResultData) {
      const handler = this.pendingCompletionHandler;
      const data = this.pendingResultData;
      this.cancel();
      handler(data);
      return;
    }

    this.completeStage(stageId);
  }

  setSpeed(speed) {
    architectStore.setState({ designSpeed: speed === 3 ? 3 : 1 });
  }

  skip() {
    if (!this.runningStageId) return;
    if (this.awaitingRealResult) {
      architectStore.showToast('Đang chờ kết quả thiết kế hoàn tất...');
      return;
    }
    const stageId = this.runningStageId;
    if (typeof this.pendingCompletionHandler === 'function' && this.pendingResultData) {
      const handler = this.pendingCompletionHandler;
      const data = this.pendingResultData;
      this.cancel();
      handler(data);
      return;
    }
    this.cancel();
    this.completeStage(stageId);
  }

  cancel() {
    if (this.rafId !== null) {
      window.cancelAnimationFrame(this.rafId);
      this.rafId = null;
    }
    if (this.activeAbortController) {
      this.activeAbortController.abort();
      this.activeAbortController = null;
    }
    this.runningStageId = null;
    this.lastTimestamp = 0;
    this.awaitingRealResult = false;
    this.cadSequenceFinished = false;
    this.pendingResultData = null;
    this.pendingCompletionHandler = null;
    this._pendingSovereignJobId = null;
    this._pendingSovereignErrorHandler = null;
  }

  isWaitingForSovereignJob(jobId) {
    return Boolean(jobId && this._pendingSovereignJobId && this._pendingSovereignJobId === jobId);
  }

  notifySovereignJobProgress(jobId, { percent, message } = {}) {
    if (!this.isWaitingForSovereignJob(jobId)) return;
    const pct = Math.max(12, Math.min(98, Number(percent) || 20));
    const prevSov = architectStore.getState().studio?.sovereignProgress || {};
    architectStore.updateStudio({
      awaitingAiSynthesis: false,
      isBuilding3D: false,
      gauntletBusy: true,
      sovereignProgress: {
        ...prevSov,
        percent: pct,
        message: message || 'Sovereign Agent Studio đang cải thiện mô hình 3D trực tiếp...',
      },
    });
    architectStore.setState({
      designProgress: pct,
    });
  }

  async notifySovereignJobComplete(jobId, finalBundle = null) {
    if (!this.isWaitingForSovereignJob(jobId)) return false;
    this._pendingSovereignJobId = null;
    this._pendingSovereignErrorHandler = null;

    if (finalBundle) {
      architectStore.syncCadFabricMutation(finalBundle, { activateGlb: true });
    }
    const mergedResult = {
      ...(this.pendingResultData || {}),
      bundle: finalBundle || this.pendingResultData?.bundle || null,
      fromCache: false,
    };
    const handler = this.pendingCompletionHandler;
    this.pendingResultData = null;
    this.pendingCompletionHandler = null;
    this.awaitingRealResult = false;
    this.cadSequenceFinished = true;

    if (typeof handler === 'function') {
      await handler(mergedResult);
    } else {
      this.completeStage(2);
    }
    return true;
  }

  async notifySovereignJobError(jobId, err = null) {
    if (!this.isWaitingForSovereignJob(jobId)) return false;
    const errHandler = this._pendingSovereignErrorHandler;
    this._pendingSovereignJobId = null;
    this._pendingSovereignErrorHandler = null;
    this.cancel();
    architectStore.updateStudio({ awaitingAiSynthesis: false, isBuilding3D: false });
    architectStore.setState({
      currentStage: 2,
      stageMode: 'editing',
      designProgress: 0,
      exterior: {
        ...architectStore.getState().exterior,
        phase: '2d',
      },
    });
    if (typeof errHandler === 'function') {
      await errHandler(err);
    }
    return true;
  }

  completeStage3From3DScan() {
    const state = architectStore.getState();
    if (state.currentStage !== 3) return;
    if (this.runningStageId === 3 && this.awaitingRealResult) {
      this.cadSequenceFinished = true;
      architectStore.setState({ designProgress: 96 });
      return;
    }
    if (state.completedStages.includes(3)) {
      if (state.designProgress < 100) {
        architectStore.setState({ designProgress: 100 });
      }
      return;
    }
    this.completeStage(3);
  }

  completeStage(stageId) {
    this.cancel();
    const state = architectStore.getState();
    const stageMeta = WORKFLOW_STAGES[stageId - 1];
    const nextMeta = stageId < 10 ? WORKFLOW_STAGES[stageId] : null;
    const completed = Array.from(new Set([...state.completedStages, stageId])).sort((a, b) => a - b);
    const remainingStale = state.staleStages.filter((s) => s !== stageId);

    architectStore.setState({
      ...clearedTransientStudioPatch(state),
      currentStage: stageId,
      stageMode: 'editing',
      designProgress: 100,
      completedStages: completed,
      staleStages: remainingStale,
    });

    // Post concise conversational completion note + next-stage CTA (deduplicated per stage)
    const stageSummaryMap = {
      1: 'Đã hoàn tất phân tích yêu cầu. Bạn có thể chọn mẫu nhà phù hợp để tiếp tục.',
      2: 'Đã hoàn tất ngoại thất. Bạn có thể tinh chỉnh vật liệu hoặc chuyển sang phân tích ngân sách.',
      3: 'Đã phân tích ngân sách sơ bộ trên mô hình 3D (ước tính sơ bộ, chưa phải dự toán chính thức).',
      4: 'Đã hoàn tất mặt bằng công năng 2D. Bạn có thể điều chỉnh phòng hoặc sang bước 3D/BIM.',
      5: 'Đã dựng mô hình kiến trúc 3D/BIM. Bạn có thể kiểm tra từng cấu kiện trước khi sang nội thất.',
      6: 'Đã hoàn tất phối cảnh nội thất từng phòng.',
      7: 'Đã hoàn thiện phương án kết cấu móng – cột – dầm – sàn – mái.',
      8: 'Đã bố trí hoàn chỉnh hệ thống điện nước (MEP).',
      9: 'Đã bóc tách khối lượng và lập dự toán chi tiết.',
      10: 'Bộ hồ sơ thi công đã sẵn sàng để bạn xem trước và tải xuống.',
    };

    const coveredByPackage = stageId >= 5 && architectStore.hasCurrentProjectFullPackage();

    architectStore.addAssistantMessage(stageSummaryMap[stageId] || `Đã hoàn tất giai đoạn ${stageMeta.code}.`, {
      actionKey: `stage-complete-${stageId}`,
      metaLine: coveredByPackage ? '✓ Đã bao gồm trong gói thiết kế' : null,
      cta: nextMeta ? { label: `Tiếp tục ${nextMeta.code}. ${nextMeta.title} →`, targetStage: nextMeta.id } : null,
    });

    window.dispatchEvent(
      new CustomEvent('cadfabric:stage-complete', { detail: { stageId } })
    );
  }
}

export const aiStageRunner = new AIStageRunner();

