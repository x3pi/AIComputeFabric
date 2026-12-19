import {
  filterAndRankDesignTemplates,
  findDesignTemplateById,
  parseTemplateChatModifications,
  resolveTemplateArchitecture,
} from '../data/designTemplateLibrary.js';
import {
  DEFAULT_HOME_HERO,
  getTemplatesByCategory,
  HOUSE_TEMPLATES,
} from '../data/houseTemplates.js';
import {
  BUDGET_TIERS,
  EXTERIOR_OPTIONS,
  FOUNDATION_COMPARISON,
  HOLOGRAPHIC_MODELS,
  INITIAL_FLOORPLANS,
  INTERIOR_ROOMS,
  WORKFLOW_STAGES,
} from '../data/stagesData.js';
import { isMockBackendMode } from '../config/appMode.js';
import { cadfabricService } from '../cadfabric/cadfabricService.js';
import {
  aiService,
  authService,
  CREDIT_POLICY_CONFIG,
  paymentService,
  projectCheckpointService,
  projectPersistenceService,
} from '../services/platformServices.js';
import {
  appendFloorToFloorplan,
  ensureFloorplanModel,
  generateFloorplanFromRequirements,
} from '../floorplan/floorplanModel.js';

function cloneDeep(obj) {
  return JSON.parse(JSON.stringify(obj));
}

function nowTimeLabel() {
  return new Date().toLocaleTimeString('vi-VN', { hour: '2-digit', minute: '2-digit' });
}

const HOUSE_TYPOLOGY_DEFAULTS = {
  'nha-pho': { landWidth: 5, landLength: 18, floors: 3, bedrooms: 3, holoModelId: 'holo-townhouse-3f', roofType: 'Mái bằng hiện đại' },
  'shophouse': { landWidth: 5.5, landLength: 20, floors: 4, bedrooms: 3, holoModelId: 'holo-shophouse', roofType: 'Mái bằng hiện đại' },
  'nha-pho-lien-ke': { landWidth: 5, landLength: 18, floors: 3, bedrooms: 3, holoModelId: 'holo-row', roofType: 'Mái bằng hiện đại' },
  'biet-thu': { landWidth: 10, landLength: 20, floors: 2, bedrooms: 4, holoModelId: 'holo-villa-pool', roofType: 'Mái Nhật dốc nhẹ' },
  'nha-vuon': { landWidth: 12, landLength: 22, floors: 1, bedrooms: 3, holoModelId: 'holo-garden', roofType: 'Mái Nhật dốc nhẹ' },
  'nha-cap-4': { landWidth: 8, landLength: 18, floors: 1, bedrooms: 3, holoModelId: 'holo-bungalow-mod', roofType: 'Mái Thái' },
  'nha-tien-che': { landWidth: 8, landLength: 18, floors: 1, bedrooms: 2, holoModelId: 'holo-gable', roofType: 'Mái Thái' },
  'nha-container': { landWidth: 7, landLength: 15, floors: 1, bedrooms: 2, holoModelId: 'holo-bungalow-mod', roofType: 'Mái bằng hiện đại' },
  'can-ho-dich-vu': { landWidth: 8, landLength: 22, floors: 5, bedrooms: 8, holoModelId: 'holo-apartment', roofType: 'Mái bằng hiện đại' },
  'nha-tro': { landWidth: 7, landLength: 22, floors: 2, bedrooms: 6, holoModelId: 'holo-boarding', roofType: 'Mái Thái' },
};

export function hasExisting3DModel(state) {
  if (!state) return false;
  const ext = state.exterior || {};
  if (ext.phase === '3d' || Boolean(ext.generated3DHash) || Boolean(ext.confirmed)) {
    return true;
  }
  const completed = Array.isArray(state.completedStages) ? state.completedStages : [];
  if (completed.includes(2)) {
    return true;
  }
  const cfBundle = state.cadfabric?.bundle || null;
  const cfSchemaStage = String(cfBundle?.project?.schemaStage || '').toUpperCase();
  if (cfBundle && cfSchemaStage !== 'CONCEPT_SEED') {
    const cfCompleted = Array.isArray(cfBundle?.project?.completedStages)
      ? cfBundle.project.completedStages
      : [];
    if (
      cfCompleted.includes(2) ||
      Boolean(cfBundle?.assets?.glbUrl) ||
      Boolean(cfBundle?.assets?.ifcUrl) ||
      Boolean(cfBundle?.aiSynthesis?.buildPlan)
    ) {
      return true;
    }
  }
  return false;
}

/**
 * Reactive zero-dependency store powering both:
 * 1. Spatial Homepage (10s showcase, category collections, 4 glass cards, upward prompt capsule)
 * 2. Complete 10-Stage AI Architect Workspace with live budget/BOQ recalculation,
 *    cross-stage sync tracking, version snapshots, undo stack, and transparent AI credits.
 */
class ArchitectStore {
  constructor() {
    const initialInteriorItems = {};
    INTERIOR_ROOMS.forEach((r) => {
      initialInteriorItems[r.id] = cloneDeep(r.defaultItems);
    });

    this.state = {
      // Homepage & navigation state
      viewMode: 'home', // 'home' | 'workspace'
      activeTopNav: 'chat', // 'chat' | 'templates' | 'projects' | 'account'
      activeCategory: null,
      currentIndex: 0,
      isAutoPlaying: true,
      isPausedByInput: false,
      isTransitioning: false,
      selectedTemplateId: null,
      activeCardId: null,
      prompt: '',
      attachments: [],
      preferences: {
        include2DBlueprint: false,
        include3DModel: false,
      },
      messages: [],
      savedDraft: null,
      isAuthOpen: false,
      isMenuOpen: false,

      // 10-Stage Workflow Engine & AI Interactive Design Studio state
      projectCode: `ARC-${Math.floor(100000 + Math.random() * 899999)}`,
      projectTitle: 'Nhà phố 3 tầng hiện đại',
      currentStage: 1, // 1..10
      completedStages: [],
      staleStages: [], // stages downstream that should re-sync after upstream edits
      stageMode: 'editing', // 'designing' | 'editing'
      designMode: false, // Normal (35%/65%) vs Expanded Design Mode (near full-screen studio)
      chatDrawerOpen: false, // Slide-over chat history in Design Mode
      designSpeed: 1, // 1 or 3
      designProgress: 0,
      designStepIndex: 0,
      rightViewTab: '3d', // 'image' | '2d' | '3d' | 'docs'

      // Interactive 3D Studio Tooling & Per-Part Surface Materials
      studio: {
        activeTool: null, // null | 'orbit' | 'pan' | 'select' | 'pen' | 'material' | 'color' | 'lighting' | 'measure' | 'compare' | 'versions'
        viewerMode: 'studio3d', // 'studio3d' | 'openbim_ifc'
        bimCadPrompt: '',
        bimCadBusy: false,
        bimCadPreview: null,
        bimCadError: null,
        selectedIfcElement: null,
        selectedPart: 'facade',
        materialCategory: 'all',
        lightingMode: 'daylight', // 'daylight' | 'sunset' | 'night'
        penMode: 'circle', // 'circle' | 'arrow' | 'marker'
        penAnnotation: null, // { count, mode, label }
        compareMode: false,
        compareSplitPct: 50,
        sectionCutRatio: 0.12,
        beforeSnapshotUrl: null,
        highlightedBoqId: null,
        awaitingAiSynthesis: false,
        aiSynthesisPercent: 0,
        aiSynthesisMessage: '',
        cadPresentationNonce: 0,
        lastAiSynthesis: null,
        activeSovereignJobId: null,
        sovereignProgress: null,
        isBuilding3D: false,
        buildStepIndex: 0,
        buildPercent: 100,
        previewOverlay: null,
        lastEditFeedback: null,
        partMaterials: {
          walls: { materialId: 'paint-pearl', colorHex: '#F2EEE7', roughness: 0.78, metalness: 0.02, textureScale: 2 },
          facade: { materialId: 'wood-oak', colorHex: '#C59A6C', roughness: 0.54, metalness: 0.04, textureScale: 2.2 },
          roof: { materialId: 'metal-titanium', colorHex: '#56606A', roughness: 0.42, metalness: 0.35, textureScale: 2 },
          mainDoor: { materialId: 'wood-walnut', colorHex: '#7A583E', roughness: 0.44, metalness: 0.08, textureScale: 2 },
          windows: { materialId: 'glass-lowe', colorHex: '#B9CBD6', roughness: 0.08, metalness: 0.18, textureScale: 1 },
          balcony: { materialId: 'stone-travertine', colorHex: '#D8CAB6', roughness: 0.66, metalness: 0.04, textureScale: 2 },
          railing: { materialId: 'glass-lowe', colorHex: '#C2D8E4', roughness: 0.1, metalness: 0.15, textureScale: 1 },
          gateFence: { materialId: 'metal-titanium', colorHex: '#4A535D', roughness: 0.32, metalness: 0.78, textureScale: 2 },
          garden: { materialId: 'tile-granite', colorHex: '#B5B0A8', roughness: 0.82, metalness: 0.02, textureScale: 2.4 },
        },
      },

      // CadFabric Single-Backend Real BIM/ArchViz/BOQ Project State
      cadfabric: {
        active: false,
        projectId: null,
        rev: null,
        bundle: null,
        preferGlb: false,
      },

      feasibilityGate: {
        audited: false,
        approved: false,
        consultationActive: false,
        consultationRound: 0,
        consultationHistory: [],
        spatialContract: null,
        plan2dDataUrl: null,
        section2dDataUrl: null,
        circulationValidation: null,
        mode: null,
        userNotes: '',
        awaitingRevisionText: false,
        report: null,
        suggestedAlternativeUrl: null,
      },

      // Modular 3-Track Workflow State (each track can run independently or sequentially)
      workflowTrack: {
        entryTrack: 'concept', // 'concept' | 'drawing_2d'
        activeTrack: 'concept', // 'concept' | 'drawing_2d' | 'build_3d_docs'
        conceptPhase: 'exterior', // 'exterior' | 'interior'
        conceptRoomId: 'living', // 'living' | 'kitchen' | 'bedroom' | 'bathroom'
        conceptCompareMode: false,
        preview3dMassing: false,
        conceptPreviews: { exterior: null, exteriorOriginal: null, interior: {}, interiorOriginal: {} },
        conceptVersions: [],
        exteriorReady: false,
        interiorReady: false,
        drawing2DSource: null, // null | { fileName, sourceKind, summary, section2dDataUrl }
        drawing2DViewTab: 'floorplan', // 'floorplan' | 'section'
        section2dDataUrl: null,
        materialBoard: { exterior: [], interior: [] },
        consultationHistory: [],
        llmBusy: false,
        lastAppliedChanges: [],
      },

      // Server-Authoritative Credit, Full Package & Inline Chat Billing State (1 tín dụng = 1.000đ)
      credits: 0,
      creditsVnd: 0,
      spentCredits: 0,
      spentVnd: 0,
      pendingPaidStage: null, // Deprecated popup gate (kept null; billing happens 100% inline in chat)
      pendingResumeAction: null, // { type: 'stage2-3d' } | { type: 'stage-go', stageId: number }
      activePaymentOrders: {}, // { [orderId]: order }
      chatFocus: { messageId: null, nonce: 0 },
      account: {
        isRegistered: false,
        email: null,
        signupBonusClaimed: false,
        fullPackageActive: false,
        paymentGatewayMode: 'demo',
        chargedTaskIds: [],
        pending3DContinuation: false,
      },

      // Stage 01 End Flow (Chat-First Requirement Gathering + 2D Design Selection)
      stage1Flow: {
        specsConfirmed: false,
        choiceMode: null, // null | 'choosing' | 'template' | 'custom'
        previewTemplateId: null,
        customIdeaDraft: '',
        filterHouseType: 'all',
        filterChip: 'all',
        activeCustomizerPart: 'wallColor',
        showDecompPanel: false,
        zoomTemplateOpen: false,
        detectedHouseTypeLabel: 'Nhà phố',
        hasRecognizedHouse: false,
        introKey: 1,
        currentQuestionKey: null, // 'houseType' | 'dimensions' | 'floors' | 'bedrooms' | 'style' | 'budget' | 'confirm'
        collected: {
          houseType: false,
          dimensions: false,
          floors: false,
          bedrooms: false,
          style: false,
          budget: false,
        },
      },

      // Structured Stage 01 Selected Template + 11-Group Decomposition + Edits (carried through Stages 02–10)
      selectedDesignTemplate: null,

      // Stage 01: Requirements
      requirements: {
        houseTypeId: 'nha-pho',
        landWidth: 5,
        landLength: 20,
        floors: 3,
        bedrooms: 4,
        style: 'Hiện đại',
        targetBudgetM: 1800, // triệu đồng (1,80 tỷ)
        purpose: 'Nhà ở gia đình',
        holoModelId: HOLOGRAPHIC_MODELS[0].id,
      },

      // Stage 02: Exterior (2D-first before explicit 3D build unlock + contextual 3D editing)
      exterior: {
        phase: '2d', // '2d' | '3d'
        confirmed: false, // Must be true (built 3D & confirmed) to unlock Stages 03–10
        source: 'template', // 'template' | 'custom'
        previewTemplateId: null,
        previewImageUrl: null,
        previewLabel: '',
        customPrompt: '',
        generated2DHash: null,
        generated3DHash: null,
        angleId: 'angle',
        orbit360: false,
        paintId: 'pearl',
        facadeMaterial: 'Sơn',
        doorMaterial: 'Nhôm kính',
        doorStyle: 'double-glass', // 'single-modern' | 'double-glass' | 'wood-pivot' | 'arched'
        doorSize: 'medium', // 'small' | 'medium' | 'large'
        doorPosition: 'center', // 'left' | 'center' | 'right'
        windowCount: 3, // 1..6
        windowStyle: 'sliding', // 'sliding' | 'casement' | 'full-height' | 'arched'
        windowSize: 'medium', // 'small' | 'medium' | 'large'
        windowPosition: 'center', // 'left' | 'center' | 'right'
        balconyStyle: 'cantilever', // 'cantilever' | 'recessed' | 'curved' | 'planter'
        balconyDepth: 1.2, // 0.8 | 1.0 | 1.2 | 1.5 (m)
        railingType: 'glass', // 'glass' | 'iron-bars' | 'wood-slats'
        roofType: 'Mái bằng hiện đại',
        gateStyle: 'modern-slat', // 'modern-slat' | 'wood-steel' | 'minimal-solid' | 'open-none'
        trees: [
          { id: 'tree-1', label: 'Cây sân trước trái', x: -0.4, z: 0.68, scale: 1.05 },
          { id: 'tree-2', label: 'Cây sân trước phải', x: 0.41, z: 0.62, scale: 0.86 },
          { id: 'tree-3', label: 'Cây sân sau', x: -0.36, z: -0.68, scale: 0.95 },
        ],
        selectedTreeIndex: 0,
        pendingMajorChange: null,
        extras: ['balconyGreen', 'glassRailing'],
        renderIndex: 1, // defaults to townhouse render
      },

      // Stage 03: Preliminary Budget
      budget: {
        tierId: 'standard', // 'saving' | 'standard' | 'premium'
      },

      // Stage 04: Interactive 2D / 3D Isometric Architectural Floorplan
      floorplan: generateFloorplanFromRequirements({
        landWidth: 5,
        landLength: 15,
        floors: 3,
        bedrooms: 3,
        purpose: 'Ở gia đình',
      }),

      // Stage 05: 3D/BIM Model
      bim: {
        rotationY: -18,
        rotationX: 12,
        sectionCut: false,
        measureMode: false,
        exploded: false,
        hideRoof: false,
        hideWalls: false,
        visibleFloors: { 1: true, 2: true, 3: true },
        activeGroupId: 'floors',
        selectedHotspot: 'Tầng 1',
        params: {
          floorHeight: 3.6,
          ceilingHeight: 3.1,
          mainDoorWidth: 2.6,
          mainDoorHeight: 2.6,
          windowRatio: 50,
          extWallThickness: 200,
          stairWidth: 1.05,
          balconyDepth: 1.2,
          roofSlope: 4,
          skylightArea: 4.0,
        },
      },

      // Stage 06: Interior
      interior: {
        activeRoomId: 'living',
        activeTool: 'move', // 'move' | 'rotate' | 'swap' | 'delete'
        activeCategory: 'sofa',
        toneId: 'warm-champagne',
        lightingId: 'daylight',
        selectedItemId: 'it-sofa',
        roomsItems: initialInteriorItems,
      },

      // Stage 07: Structure
      structure: {
        visibleLayers: { mong: true, cot: true, dam: true, san: true, mai: true },
        concealedViewMode: 'xray', // 'xray' | 'cutaway' | 'realistic'
        selectedComponent: 'mong',
        foundationType: 'bang', // 'don' | 'bang' | 'coc'
        concreteGrade: 'M250', // 'M200' | 'M250' | 'M300'
        steelGrade: 'CB400-V', // 'CB300-V' | 'CB400-V'
        safetyAlert: null,
      },

      // Stage 08: MEP
      mep: {
        visibleSystems: {
          electric: true,
          lighting: true,
          waterSupply: true,
          waterDrain: true,
          hvac: true,
          other: true,
        },
        concealedViewMode: 'xray', // 'xray' | 'cutaway' | 'realistic'
        zoneFilter: 'all', // 'all' | 'underground' | 'inWallFloor' | 'ceilingShaft' | 'exposed'
        selectedDeviceId: 'mep-e1',
        clashChecked: false,
        clashesResolved: false,
      },

      // Stage 09: BOQ Optimization
      boqOptimized: false,
      boqCompareVariant: false,

      // Stage 10: Construction Documentation
      docs: {
        activeCategory: 'all',
        reviewStatus: 'pending', // 'preliminary' | 'pending' | 'verified'
        previewDocId: null,
        previewZoom: 1,
        dossierMode: 'agent_qa',
        dossierJobRunning: false,
        dossierJobStatusText: '',
        selectedSheetCode: 'KT-02',
        sheetPreviewUrl: '',
        sheetPreviewMeta: null,
        sheetRefineInstruction: '',
      },

      // Version history, saved projects catalog, undo & redo stacks
      savedProjects: [],
      trashedProjects: [],
      versions: [],
      undoStack: [],
      redoStack: [],
      toastMessage: null,
    };

    this.listeners = new Set();
    this._persistTimer = null;
    this._workspaceDirty = false;
    this._localSnapshotUpdatedAtMs = 0;
    this._busyProjectOps = new Set();
    this._uploadedReferenceImages = [];
    // Save initial v1 snapshot quietly
    this.state.versions = [
      {
        id: 'ver-init',
        label: 'Phương án gốc v1.0',
        stage: 1,
        time: nowTimeLabel(),
        estimateLabel: '1,65 tỷ đ',
        snapshot: this._captureSnapshot(),
      },
    ];
    this._hydrateFromPersistence();
    if (typeof window !== 'undefined') {
      window.addEventListener('ai-architect:snapshot-conflict', (ev) => {
        const detail = ev?.detail;
        if (!detail?.snapshot || detail?.project?.projectCode !== this.state.projectCode) return;
        this._applyAuthoritativeServerSnapshot(detail.snapshot, detail.project);
      });
    }
    this._reconcileLiveBackendOnBoot();
  }

  _hydrateFromPersistence() {
    // 0. Clear stale workspace snapshots BEFORE reading localStorage (ESM modules import before main.js bootstrap)
    try {
      const WORKSPACE_STORAGE_EPOCH = '2026-12-16-sovereign-clean-v3';
      if (typeof window !== 'undefined' && window.localStorage) {
        if (window.localStorage.getItem('ai_architect_workspace_epoch') !== WORKSPACE_STORAGE_EPOCH) {
          for (const k of Object.keys(window.localStorage)) {
            if (
              k !== 'ai_architect_live_auth_v1' &&
              k !== 'ai_architect_workspace_epoch' &&
              /^(ai_architect|aa_|cadfabric)/i.test(k)
            ) {
              window.localStorage.removeItem(k);
            }
          }
          projectPersistenceService.clearSnapshot?.();
          window.localStorage.setItem('ai_architect_workspace_epoch', WORKSPACE_STORAGE_EPOCH);
        }
      }
    } catch {
      // Ignore storage access restrictions
    }

    // 1. Restore persisted mock auth session (credits + unlocked stages)
    const restoredUser = authService.restoreSession?.();
    if (restoredUser) {
      const credits = Math.max(0, Math.round(Number(restoredUser.credits ?? 0)));
      const availableCredits = Math.max(0, Math.round(Number(restoredUser.availableCredits ?? credits)));
      this.state.credits = credits;
      this.state.availableCredits = availableCredits;
      this.state.heldCredits = Math.max(0, Math.round(Number(restoredUser.heldCredits ?? 0)));
      this.state.creditsVnd = credits * CREDIT_POLICY_CONFIG.creditToVndRate;
      this.state.account = {
        ...this.state.account,
        isRegistered: true,
        email: restoredUser.email || '',
        phone: restoredUser.phone || '',
        bonusCreditsGranted: Number(restoredUser.bonusCreditsGranted ?? 0),
        fullPackageActive: Boolean(restoredUser.fullPackageActive),
        fullPackageProjectIds: Array.isArray(restoredUser.fullPackageProjectIds)
          ? restoredUser.fullPackageProjectIds
          : [],
        chargedTaskIds: Array.isArray(restoredUser.chargedTaskIds) ? restoredUser.chargedTaskIds : [],
        paymentGatewayMode: restoredUser.paymentGatewayMode || 'demo',
      };
    }

    // 2. Restore persisted 10-stage workspace state, chat history, and versions
    // Skip restoring stale localStorage project when URL explicitly specifies ?cadfabric=...
    let urlCadFabricId = '';
    try {
      urlCadFabricId = new URLSearchParams(window.location.search || '').get('cadfabric') || '';
    } catch {
      urlCadFabricId = '';
    }
    if (urlCadFabricId.trim()) return;

    const saved = projectPersistenceService.loadSnapshot?.();
    if (!saved || typeof saved !== 'object') return;
    try {
      const rawWrap = typeof window !== 'undefined' ? window.localStorage.getItem('ai_architect_live_workspace_v2') : null;
      const parsedWrap = rawWrap ? JSON.parse(rawWrap) : null;
      const srvIso = parsedWrap?.serverUpdatedAt || saved.updatedAt || '';
      const srvMs = srvIso ? Date.parse(srvIso) : NaN;
      this._localSnapshotUpdatedAtMs = Number.isFinite(srvMs) ? srvMs : Number(parsedWrap?.savedAt || 0) || 0;
      if (saved.projectCode && parsedWrap?.serverUpdatedAt) {
        projectPersistenceService.setServerUpdatedAt?.(saved.projectCode, parsedWrap.serverUpdatedAt);
      }
    } catch {
      this._localSnapshotUpdatedAtMs = 0;
    }

    const isAuthed = Boolean(this.state.account?.isRegistered && authService.hasSession());
    const safeStage = isAuthed
      ? Math.max(1, Math.min(10, Number(saved.currentStage) || 1))
      : Math.max(1, Math.min(2, Number(saved.currentStage) || 1));

    if (saved.projectCode) this.state.projectCode = saved.projectCode;
    if (saved.projectTitle) this.state.projectTitle = saved.projectTitle;
    if (saved.requirements) this.state.requirements = { ...this.state.requirements, ...saved.requirements };
    if (saved.selectedTemplateId !== undefined) this.state.selectedTemplateId = saved.selectedTemplateId;
    if (saved.selectedDesignTemplate !== undefined) this.state.selectedDesignTemplate = saved.selectedDesignTemplate;
    if (saved.stage1Flow) this.state.stage1Flow = { ...this.state.stage1Flow, ...saved.stage1Flow };
    if (saved.exterior) {
      const nextExt = { ...this.state.exterior, ...saved.exterior };
      if (!isAuthed && nextExt.phase === '3d') nextExt.phase = '2d';
      this.state.exterior = nextExt;
    }
    if (saved.budget) this.state.budget = { ...this.state.budget, ...saved.budget };
    if (saved.floorplan) this.state.floorplan = ensureFloorplanModel(saved.floorplan, this.state.requirements);
    if (saved.bim) this.state.bim = { ...this.state.bim, ...saved.bim, params: { ...this.state.bim.params, ...(saved.bim.params || {}) } };
    if (saved.interior) this.state.interior = { ...this.state.interior, ...saved.interior };
    if (saved.structure) this.state.structure = { ...this.state.structure, ...saved.structure };
    if (saved.mep) this.state.mep = { ...this.state.mep, ...saved.mep };
    if (typeof saved.boqOptimized === 'boolean') this.state.boqOptimized = saved.boqOptimized;
    if (saved.docs) this.state.docs = { ...this.state.docs, ...saved.docs };
    if (saved.studio?.partMaterials) {
      this.state.studio = {
        ...this.state.studio,
        selectedPart: saved.studio.selectedPart || this.state.studio.selectedPart,
        lightingMode: saved.studio.lightingMode || this.state.studio.lightingMode,
        modifiedParts: saved.studio.modifiedParts || this.state.studio.modifiedParts || {},
        lastAiSynthesis: saved.studio.lastAiSynthesis || this.state.studio.lastAiSynthesis || null,
        partMaterials: { ...this.state.studio.partMaterials, ...saved.studio.partMaterials },
      };
    }
    if (saved.cadfabricRef?.projectId) {
      this.state.cadfabric = {
        ...this.state.cadfabric,
        active: false,
        projectId: saved.cadfabricRef.projectId,
        rev: saved.cadfabricRef.rev || 'rev1',
        bundle: null,
        preferGlb: Boolean(saved.cadfabricRef.preferGlb),
      };
    }
    if (Array.isArray(saved.completedStages)) this.state.completedStages = saved.completedStages;
    if (Array.isArray(saved.staleStages)) this.state.staleStages = saved.staleStages;
    if (Array.isArray(saved.messages) && saved.messages.length > 0) this.state.messages = saved.messages;
    if (Array.isArray(saved.versions) && saved.versions.length > 0) this.state.versions = saved.versions;
    this.state.currentStage = safeStage;
    if (saved.rightViewTab) this.state.rightViewTab = saved.rightViewTab;
    // Keep clean Homepage on reload unless user already had active workspace messages
    if (saved.viewMode === 'workspace' && this.state.messages.length > 0) {
      this.state.viewMode = 'workspace';
    }
  }

  async _reconcileLiveBackendOnBoot() {
    if (isMockBackendMode()) return;
    try {
      if (authService.hasSession()) {
        const meRes = await paymentService.fetchAccountState();
        if (meRes?.ok && meRes.user) {
          this.syncAccountFromBackend(meRes.user);
        } else if (meRes?.status === 401) {
          this.clearAuthSession();
        }
      }

      const listRes = await projectPersistenceService.listProjects();
      if (listRes?.ok && Array.isArray(listRes.projects)) {
        this.setState({ savedProjects: listRes.projects });
      }

      // If URL specifies ?cadfabric=..., let cadfabricPresenter.loadProject own hydration cleanly
      let urlCadFabricId = '';
      try {
        urlCadFabricId = new URLSearchParams(window.location.search || '').get('cadfabric') || '';
      } catch {
        urlCadFabricId = '';
      }
      if (urlCadFabricId.trim()) return;

      const targetCfId = this.state.cadfabric?.projectId;
      const targetRev = this.state.cadfabric?.rev || 'rev1';
      const hasWorkspaceCode = Boolean(this.state.projectCode && (this.state.messages.length > 0 || targetCfId));
      if (hasWorkspaceCode) {
        const projRes = await projectPersistenceService.fetchProject(this.state.projectCode);
        if (projRes?.ok && projRes.snapshot) {
          const curCfId = this.state.cadfabric?.projectId;
          if (this.state.cadfabric?.active && curCfId && projRes.bundle?.project?.id && curCfId !== projRes.bundle.project.id) {
            return;
          }
          const serverSnap = projRes.snapshot;
          const serverMs = projRes.project?.updatedAt ? Date.parse(projRes.project.updatedAt) : NaN;
          const serverMsgs = Array.isArray(serverSnap.messages) ? serverSnap.messages.length : 0;
          const localMsgs = Array.isArray(this.state.messages) ? this.state.messages.length : 0;
          const serverStages = Array.isArray(serverSnap.completedStages) ? serverSnap.completedStages.length : 0;
          const localStages = Array.isArray(this.state.completedStages) ? this.state.completedStages.length : 0;
          const serverIsNewer =
            (Number.isFinite(serverMs) && serverMs > (this._localSnapshotUpdatedAtMs || 0) + 500) ||
            serverMsgs > localMsgs ||
            serverStages > localStages;
          if (projRes.project?.projectCode && projRes.project?.updatedAt) {
            projectPersistenceService.setServerUpdatedAt?.(projRes.project.projectCode, projRes.project.updatedAt);
          }
          if (serverIsNewer) {
            this._applyAuthoritativeServerSnapshot(serverSnap, projRes.project || null);
          }
          if (projRes.bundle) {
            this.hydrateCadFabricBackendSession(projRes.bundle, {
              activateGlb: Boolean(serverSnap?.cadfabricRef?.preferGlb),
              stageId: this.state.currentStage,
              skipPersist: true,
            });
          }
          return;
        }
        if (projRes?.ok && projRes.bundle) {
          const curCfId = this.state.cadfabric?.projectId;
          if (this.state.cadfabric?.active && curCfId && curCfId !== projRes.bundle?.project?.id) return;
          this.hydrateCadFabricBackendSession(projRes.bundle, {
            activateGlb: Boolean(projRes.snapshot?.cadfabricRef?.preferGlb),
            stageId: this.state.currentStage,
            skipPersist: true,
          });
          return;
        }
      }
      if (targetCfId) {
        const bundle = await cadfabricService.fetchBundle(targetCfId, targetRev).catch(() => null);
        if (bundle) {
          const curCfId = this.state.cadfabric?.projectId;
          if (this.state.cadfabric?.active && curCfId && curCfId !== bundle?.project?.id) return;
          this.hydrateCadFabricBackendSession(bundle, {
            activateGlb: Boolean(this.state.cadfabric?.preferGlb),
            stageId: this.state.currentStage,
            skipPersist: true,
          });
        }
      }
    } catch {
      // Non-fatal boot reconciliation
    }
  }

  _applyAuthoritativeServerSnapshot(snap, meta = null) {
    if (!snap || typeof snap !== 'object') return;
    this._cancelAllPersistTimers();
    const isAuthed = this.isAuthenticated();
    const safeStage = isAuthed
      ? Math.max(1, Math.min(10, Number(snap.currentStage ?? meta?.currentStage) || 1))
      : Math.min(2, Math.max(1, Number(snap.currentStage ?? meta?.currentStage) || 1));
    const patch = {
      ...(snap.projectTitle ? { projectTitle: snap.projectTitle } : {}),
      ...(snap.requirements ? { requirements: { ...this.state.requirements, ...snap.requirements } } : {}),
      ...(snap.exterior ? { exterior: { ...this.state.exterior, ...snap.exterior, ...(isAuthed ? {} : { phase: '2d', confirmed: false }) } } : {}),
      ...(Array.isArray(snap.completedStages) ? { completedStages: snap.completedStages } : {}),
      ...(Array.isArray(snap.messages) ? { messages: snap.messages } : {}),
      ...(Array.isArray(snap.versions) && snap.versions.length > 0 ? { versions: snap.versions } : {}),
      currentStage: safeStage,
    };
    this.setState(patch, { skipPersist: true });
    this._workspaceDirty = false;
    if (meta?.projectCode && meta?.updatedAt) {
      projectPersistenceService.setServerUpdatedAt?.(meta.projectCode, meta.updatedAt);
      const ms = Date.parse(meta.updatedAt);
      if (Number.isFinite(ms)) this._localSnapshotUpdatedAtMs = ms;
    }
    projectPersistenceService.writeLocalSnapshotOnly?.(this.state, meta?.updatedAt || null);
  }

  _schedulePersist(changedKeys = []) {
    const PERSIST_KEYS = [
      'viewMode',
      'projectCode',
      'projectTitle',
      'currentStage',
      'completedStages',
      'staleStages',
      'rightViewTab',
      'selectedTemplateId',
      'selectedDesignTemplate',
      'stage1Flow',
      'requirements',
      'exterior',
      'budget',
      'floorplan',
      'bim',
      'interior',
      'structure',
      'mep',
      'boqOptimized',
      'docs',
      'studio',
      'cadfabric',
      'messages',
      'versions',
    ];
    if (!changedKeys.some((k) => PERSIST_KEYS.includes(k))) return;
    this._workspaceDirty = true;
    if (this._persistTimer) clearTimeout(this._persistTimer);
    this._persistTimer = setTimeout(() => {
      this._persistTimer = null;
      projectPersistenceService.saveSnapshot(this.state);
    }, 120);
  }

  _captureSnapshot() {
    const s = this.state;
    const compactMep = s.mep
      ? {
          visibleSystems: s.mep.visibleSystems,
          concealedViewMode: s.mep.concealedViewMode || 'xray',
          zoneFilter: s.mep.zoneFilter || 'all',
          selectedDeviceId: s.mep.selectedDeviceId,
          clashChecked: Boolean(s.mep.clashChecked),
          clashesResolved: Boolean(s.mep.clashesResolved),
          clashes: Array.isArray(s.mep.clashes) ? s.mep.clashes.slice(0, 12) : [],
        }
      : s.mep;
    return cloneDeep({
      projectTitle: s.projectTitle,
      currentStage: s.currentStage,
      completedStages: s.completedStages,
      requirements: s.requirements,
      selectedDesignTemplate: s.selectedDesignTemplate,
      exterior: s.exterior,
      budget: s.budget,
      floorplan: s.floorplan,
      bim: s.bim,
      interior: s.interior,
      structure: s.structure,
      mep: compactMep,
      boqOptimized: s.boqOptimized,
      studioPartMaterials: s.studio.partMaterials,
      studioModifiedParts: s.studio.modifiedParts || {},
      studioLighting: s.studio.lightingMode,
      cadfabricRev: s.cadfabric?.rev || 'rev1',
    });
  }

  pushUndo(label = 'Thay đổi thiết kế') {
    const entry = { label, snapshot: this._captureSnapshot(), time: nowTimeLabel() };
    const nextStack = [...this.state.undoStack.slice(-14), entry];
    this.state = { ...this.state, undoStack: nextStack, redoStack: [] };
  }

  undo() {
    if (this.state.undoStack.length === 0) {
      this.showToast('Chưa có thao tác trước đó để hoàn tác.');
      return false;
    }
    const next = this.state.undoStack.length;
    const last = this.state.undoStack[this.state.undoStack.length - 1];
    const nextUndo = this.state.undoStack.slice(0, -1);
    const redoEntry = { label: last.label, snapshot: this._captureSnapshot(), time: nowTimeLabel() };
    const snap = cloneDeep(last.snapshot);
    const { studioPartMaterials, studioLighting, ...restSnap } = snap;
    this.setState({
      ...restSnap,
      studio: {
        ...this.state.studio,
        partMaterials: studioPartMaterials || this.state.studio.partMaterials,
        lightingMode: studioLighting || this.state.studio.lightingMode,
      },
      undoStack: nextUndo,
      redoStack: [...this.state.redoStack.slice(-14), redoEntry],
    });
    if (this.state.cadfabric?.active) {
      this.queueCadFabricWebSync({ resyncArchitecture: true });
    }
    this.showToast(`Đã hoàn tác: ${last.label}`);
    return true;
  }

  redo() {
    if (this.state.redoStack.length === 0) {
      this.showToast('Không có thao tác để làm lại.');
      return false;
    }
    const next = this.state.redoStack[this.state.redoStack.length - 1];
    const remainingRedo = this.state.redoStack.slice(0, -1);
    const undoEntry = { label: next.label, snapshot: this._captureSnapshot(), time: nowTimeLabel() };
    const snap = cloneDeep(next.snapshot);
    const { studioPartMaterials, studioLighting, ...restSnap } = snap;
    this.setState({
      ...restSnap,
      studio: {
        ...this.state.studio,
        partMaterials: studioPartMaterials || this.state.studio.partMaterials,
        lightingMode: studioLighting || this.state.studio.lightingMode,
      },
      undoStack: [...this.state.undoStack.slice(-14), undoEntry],
      redoStack: remainingRedo,
    });
    if (this.state.cadfabric?.active) {
      this.queueCadFabricWebSync({ resyncArchitecture: true });
    }
    this.showToast(`Đã làm lại: ${next.label}`);
    return true;
  }

  toggleDesignMode(forceVal) {
    const next = typeof forceVal === 'boolean' ? forceVal : !this.state.designMode;
    this.setState({
      designMode: next,
      chatDrawerOpen: false,
      activeTopNav: 'chat',
    });
  }

  updateStudio(patch) {
    this.setState({
      studio: { ...this.state.studio, ...patch },
    });
  }

  applyPartMaterial(partId, matPatch, undoLabel = 'Đổi vật liệu bề mặt') {
    this.pushUndo(undoLabel);
    const prevParts = this.state.studio.partMaterials;
    const prevPart = prevParts[partId] || {
      materialId: 'paint-pearl',
      colorHex: '#F2EEE7',
      roughness: 0.65,
      metalness: 0.06,
      textureScale: 2,
    };
    this.setState({
      studio: {
        ...this.state.studio,
        selectedPart: partId,
        modifiedParts: {
          ...(this.state.studio.modifiedParts || {}),
          [partId]: true,
        },
        partMaterials: {
          ...prevParts,
          [partId]: { ...prevPart, ...matPatch },
        },
      },
    });
  }

  async saveVersion(customLabel = '') {
    const budget = this.getComputedBudget();
    const num = this.state.versions.length + 1;
    const label = customLabel || `Phương án v${num}.0 · GĐ ${String(this.state.currentStage).padStart(2, '0')}`;
    const verId = `ver-${Date.now().toString(36)}`;
    const ver = {
      id: verId,
      label,
      stage: this.state.currentStage,
      time: nowTimeLabel(),
      estimateLabel: `${(budget.midM / 1000).toFixed(2).replace('.', ',')} tỷ đ`,
      cadfabricRev: this.state.cadfabric?.active ? this.state.cadfabric?.rev || 'rev1' : null,
      snapshot: this._captureSnapshot(),
    };
    this.setState({ versions: [ver, ...this.state.versions].slice(0, 10) });

    if (!isMockBackendMode()) {
      let toastMsg = `Đã lưu "${label}"`;
      if (this.state.cadfabric?.active && this.state.cadfabric?.projectId) {
        const revRes = await projectPersistenceService
          .createRevision(this.state.projectCode, {
            cadfabricProjectId: this.state.cadfabric.projectId,
            sourceRev: this.state.cadfabric.rev || 'rev1',
            label,
          })
          .catch(() => null);
        if (revRes?.ok && revRes.rev) {
          const updatedVersions = this.state.versions.map((item) =>
            item.id === verId
              ? {
                  ...item,
                  cadfabricRev: revRes.rev,
                  snapshot: { ...item.snapshot, cadfabricRev: revRes.rev },
                }
              : item
          );
          this.setState({ versions: updatedVersions });
          if (revRes.bundle) {
            this.hydrateCadFabricBackendSession(revRes.bundle, {
              activateGlb: Boolean(this.state.cadfabric?.preferGlb),
              stageId: this.state.currentStage,
            });
          }
          window.dispatchEvent(new CustomEvent('cadfabric:revisions-changed'));
          toastMsg = `Đã lưu "${label}" · Đồng bộ BIM ${revRes.rev.toUpperCase()}`;
        }
      }
      await projectPersistenceService
        .saveProjectNow(this.state, {
          estimatedBudgetLabel: `${(budget.midM / 1000).toFixed(2).replace('.', ',')} tỷ đ`,
        })
        .catch(() => {});
      this.refreshSavedProjects();
      this.showToast(toastMsg);
      return;
    }

    this.showToast(`Đã lưu "${label}"`);
  }

  async restoreVersion(verId) {
    const target = this.state.versions.find((v) => v.id === verId);
    if (!target) return;
    const snapStage = Number(target.snapshot?.currentStage || target.stage) || 1;
    if (snapStage >= 3 && !this.isAuthenticated()) {
      this.postStageLoginPrompt({ stageId: snapStage });
      return;
    }
    this.pushUndo('Khôi phục phiên bản');
    const snap = cloneDeep(target.snapshot);
    const {
      studioPartMaterials,
      studioLighting,
      studioModifiedParts,
      cadfabricRev,
      ...restSnap
    } = snap;
    this.setState({
      ...restSnap,
      currentStage: snapStage,
      studio: {
        ...this.state.studio,
        partMaterials: studioPartMaterials || this.state.studio.partMaterials,
        lightingMode: studioLighting || this.state.studio.lightingMode,
        modifiedParts: studioModifiedParts || {},
      },
      activeTopNav: 'chat',
    });

    if (
      this.state.cadfabric?.active &&
      this.state.cadfabric?.projectId &&
      cadfabricRev &&
      cadfabricRev !== this.state.cadfabric.rev
    ) {
      const bundle = await cadfabricService
        .fetchBundle(this.state.cadfabric.projectId, cadfabricRev)
        .catch(() => null);
      if (bundle) {
        this.hydrateCadFabricBackendSession(bundle, {
          activateGlb: Boolean(this.state.cadfabric?.preferGlb),
          stageId: snapStage,
        });
      }
    } else if (this.state.cadfabric?.active) {
      this.queueCadFabricWebSync({ resyncArchitecture: true });
    }
    if (!isMockBackendMode()) {
      projectPersistenceService.saveProjectNow(this.state, {}, { allowShrink: true }).catch(() => {});
    }
    this.showToast(`Đã khôi phục ${target.label}`);
  }

  isAuthenticated() {
    return Boolean(this.state.account?.isRegistered && authService.hasSession());
  }

  isExteriorConfirmed() {
    return Boolean(this.state.exterior?.confirmed && this.state.exterior?.phase === '3d');
  }

  isStageLocked(stageId, { require3D = false } = {}) {
    const id = Number(stageId) || 1;
    if (this.isAuthenticated()) return false;
    if (id >= 3) return true;
    if (id === 2 && require3D) return true;
    return false;
  }

  clearAuthSession() {
    this._cancelAllPersistTimers();
    authService.clearSession();
    projectPersistenceService.clearSnapshot?.();
    const freshCode = `ARC-${Math.floor(100000 + Math.random() * 899999)}`;
    this.setState({
      viewMode: 'home',
      activeTopNav: 'chat',
      currentStage: 1,
      completedStages: [],
      staleStages: [],
      stageMode: 'editing',
      designProgress: 0,
      rightViewTab: '3d',
      projectCode: freshCode,
      projectTitle: 'Nhà phố 3 tầng hiện đại',
      messages: [],
      savedProjects: [],
      trashedProjects: [],
      versions: [],
      undoStack: [],
      redoStack: [],
      cadfabric: {
        active: false,
        projectId: null,
        rev: 'rev1',
        bundle: null,
        preferGlb: false,
      },
      exterior: {
        ...this.state.exterior,
        phase: '2d',
        confirmed: false,
        generated2DHash: null,
        generated3DHash: null,
      },
      credits: 0,
      heldCredits: 0,
      availableCredits: 0,
      creditsVnd: 0,
      account: {
        ...this.state.account,
        isRegistered: false,
        email: '',
        phone: '',
        fullPackageActive: false,
        fullPackageProjectIds: [],
        chargedTaskIds: [],
      },
    });
  }

  showToast(message) {
    this.setState({ toastMessage: { id: Date.now(), text: message } });
  }

  getState() {
    return this.state;
  }

  hasExisting3DModel(state = this.state) {
    return hasExisting3DModel(state);
  }

  getActiveTemplates() {
    return getTemplatesByCategory(this.state.activeCategory);
  }

  getCurrentTemplate() {
    const list = this.getActiveTemplates();
    return list[this.state.currentIndex] || list[0] || DEFAULT_HOME_HERO;
  }

  subscribe(listener) {
    this.listeners.add(listener);
    return () => this.listeners.delete(listener);
  }

  setState(patch, options = {}) {
    let safePatch = patch;
    const nextAuthed =
      safePatch.account !== undefined
        ? Boolean(safePatch.account?.isRegistered && authService.hasSession())
        : this.isAuthenticated();

    // Hard guest guard: unauthenticated sessions can NEVER enter stages 03–10 or Stage 02 3D phase
    if (!nextAuthed) {
      if (safePatch.currentStage !== undefined && Number(safePatch.currentStage) >= 3) {
        const fallbackStage = Math.min(2, Number(this.state.currentStage) || 1);
        safePatch = { ...safePatch, currentStage: fallbackStage };
      }
      if (safePatch.exterior && safePatch.exterior.phase === '3d') {
        safePatch = {
          ...safePatch,
          exterior: { ...safePatch.exterior, phase: '2d', confirmed: false },
        };
      }
    }

    const changedKeys = Object.keys(safePatch).filter((k) => this.state[k] !== safePatch[k]);
    if (changedKeys.length === 0) return;
    this.state = { ...this.state, ...safePatch };
    if (!options?.skipPersist) {
      this._schedulePersist(changedKeys);
    }
    this.listeners.forEach((listener) => listener(this.state, changedKeys));
  }

  markDownstreamStale(fromStage, { extraStages = [] } = {}) {
    // Phương án B DAG dependency table
    const DAG_MAP = {
      1: [2, 3, 4, 5, 6, 7, 8, 9, 10],
      2: [3, 5, 9, 10],
      3: [9, 10],
      4: [5, 6, 7, 8, 9, 10],
      5: [6, 7, 8, 9, 10],
      6: [9, 10],
      7: [8, 9, 10],
      8: [9, 10],
      9: [10],
    };
    const deps = new Set([...(DAG_MAP[Number(fromStage)] || []), ...extraStages]);
    const completed = new Set(this.state.completedStages);
    const stale = new Set(this.state.staleStages);
    deps.forEach((st) => {
      if (completed.has(st)) stale.add(st);
    });
    if (stale.size > 0) {
      this.setState({ staleStages: Array.from(stale).sort((a, b) => a - b) });
    }
  }

  _buildCadFabricUiSyncPayload({ resyncArchitecture = false } = {}) {
    const s = this.state;
    const req = s.requirements || {};
    const ext = s.exterior || {};
    const tpl = s.selectedDesignTemplate || null;
    const intr = s.interior || {};
    const sanitizeUrl = (u) => {
      const str = String(u || '').trim();
      return !str || str.startsWith('data:') || str.startsWith('blob:') ? '' : str;
    };
    return {
      projectCode: s.projectCode,
      projectTitle: s.projectTitle,
      sourceStage: Number(s.currentStage) || 2,
      houseTypeId: req.houseTypeId || s.selectedTemplateId || 'nha-pho',
      requirements: { ...req },
      exterior: {
        ...ext,
        previewImageUrl: sanitizeUrl(ext.previewImageUrl),
      },
      selectedDesignTemplate: tpl
        ? {
            ...tpl,
            imageUrl: sanitizeUrl(tpl.imageUrl),
            referenceImageUrl: sanitizeUrl(tpl.referenceImageUrl),
          }
        : null,
      studioPartMaterials: s.studio?.partMaterials || null,
      bimParams: s.bim?.params || null,
      structure: s.structure || null,
      interior: {
        activeRoomId: intr.activeRoomId,
        toneId: intr.toneId,
        lightingId: intr.lightingId,
        roomsItems: intr.roomsItems,
      },
      resyncArchitecture,
    };
  }

  queueCadFabricWebSync({ resyncArchitecture = false, delayMs = 450 } = {}) {
    const cf = this.state.cadfabric || {};
    if (!cf.active || !cf.projectId || isMockBackendMode()) return;
    this._pendingCfResyncArch = Boolean(this._pendingCfResyncArch || resyncArchitecture);
    if (this._cfWebSyncTimer) clearTimeout(this._cfWebSyncTimer);
    this._cfWebSyncTimer = setTimeout(async () => {
      const wantResync = Boolean(this._pendingCfResyncArch);
      this._pendingCfResyncArch = false;
      this._cfWebSyncTimer = null;
      const cur = this.state;
      const curCf = cur.cadfabric || {};
      if (!curCf.active || !curCf.projectId || isMockBackendMode()) return;
      try {
        const resp = await cadfabricService.syncAllStages(curCf.projectId, {
          rev: curCf.rev || 'rev1',
          staleStages: cur.staleStages || [],
          uiPayload: this._buildCadFabricUiSyncPayload({ resyncArchitecture: wantResync }),
        });
        const nextBundle = resp?.bundle || (resp?.bundlePatch ? this.mergeCadFabricDeltaPatch(resp.bundlePatch) : null);
        if (nextBundle) {
          this.syncCadFabricMutation(nextBundle, { activateGlb: false, clearStale: true });
        }
        await projectPersistenceService.saveProjectNow(this.state).catch(() => {});
        await this.refreshSavedProjects();
      } catch (err) {
        if (err?.name === 'AbortError' || err?.isAborted) return;
        this.showToast(`Đồng bộ dự án backend: ${err?.message || 'Thử lại sau'}`);
      }
    }, delayMs);
  }

  async syncAllStaleStages() {
    const stale = [...(this.state.staleStages || [])];
    if (stale.length === 0) return;
    const count = stale.length;
    const cf = this.state.cadfabric || {};
    this.setState({ staleStages: [] });

    if (cf.active && cf.projectId && !isMockBackendMode()) {
      this.showToast(`Đang đồng bộ BIM, Kết cấu, MEP & BOQ cho ${count} giai đoạn...`);
      try {
        const resp = await cadfabricService.syncAllStages(cf.projectId, {
          rev: cf.rev || 'rev1',
          staleStages: stale,
          uiPayload: this._buildCadFabricUiSyncPayload({ resyncArchitecture: true }),
        });
        const nextBundle = resp?.bundle || (resp?.bundlePatch ? this.mergeCadFabricDeltaPatch(resp.bundlePatch) : null);
        if (nextBundle) {
          this.syncCadFabricMutation(nextBundle, { activateGlb: false, clearStale: true });
        }
        await projectPersistenceService.saveProjectNow(this.state).catch(() => {});
        await this.refreshSavedProjects();
        const m2 = nextBundle?.budget?.detailedBoqM;
        const m2Str = m2 ? ` (BOQ mới: ${(m2 / 1000).toFixed(2).replace('.', ',')} tỷ đ)` : '';
        this.addAssistantMessage(
          `Đã đồng bộ trực tiếp với AI Architect (Kết cấu TCVN, pin Nội thất, MEP Clash, QTO/BOQ & bản vẽ kỹ thuật) cho ${count} giai đoạn kế tiếp${m2Str}.`,
          { badge: 'Đồng bộ thiết kế hoàn tất' }
        );
        this.showToast('Đã đồng bộ toàn bộ dữ liệu kỹ thuật & BOQ.');
        return;
      } catch (err) {
        if (err?.name === 'AbortError' || err?.isAborted) return;
        this.setState({ staleStages: stale });
        this.showToast(`Lỗi đồng bộ AI Architect: ${err?.message || 'Vui lòng thử lại'}`);
        return;
      }
    }

    this.addAssistantMessage(
      `Đã đồng bộ lại dữ liệu kỹ thuật cho ${count} giai đoạn kế tiếp theo thiết kế mới nhất. Khối lượng BIM và dự toán đã được cập nhật chính xác.`,
      { badge: 'Đồng bộ thiết kế hoàn tất' }
    );
    this.showToast('Đã đồng bộ toàn bộ các giai đoạn liên quan.');
  }

  /**
   * Computes real-time floor area, preliminary budget ranges (Stage 03),
   * and detailed BOQ totals (Stage 09) dynamically from ALL user edits.
   */
  getComputedBudget() {
    const cfBudget = this.state.cadfabric?.active ? this.state.cadfabric?.bundle?.budget : null;
    if (cfBudget) {
      const { requirements, budget, boqOptimized } = this.state;
      const tier = BUDGET_TIERS.find((t) => t.id === budget.tierId) || BUDGET_TIERS[1];
      const tiersCmp = Array.isArray(cfBudget.tiersComparison) ? cfBudget.tiersComparison : [];
      const beTierId = budget.tierId === 'saving' ? 'economy' : budget.tierId;
      const matchedTier = tiersCmp.find((tc) => String(tc.tier_id || tc.id || '').toLowerCase() === beTierId);
      const stdTier = tiersCmp.find((tc) => String(tc.tier_id || tc.id || '').toLowerCase() === 'standard');
      const optFactor = boqOptimized && !cfBudget.tiersComparison?.length ? 0.91 : 1.0;
      let tierFactor = budget.tierId === 'standard' ? 1.0 : tier.multiplier;
      if (matchedTier && stdTier && Number(stdTier.known_subtotal_vnd) > 0 && Number(matchedTier.known_subtotal_vnd) > 0) {
        tierFactor = Number(matchedTier.known_subtotal_vnd) / Number(stdTier.known_subtotal_vnd);
      }
      const scale = tierFactor * optFactor;

      const items = (cfBudget.items || []).map((it) => ({
        id: it.id,
        label: it.label,
        min: Math.round(it.min * scale),
        max: Math.round(it.max * scale),
        mid: Math.round(it.mid * scale),
      }));
      const midM = Math.round((cfBudget.detailedBoqM || 2128) * scale);
      const minM = Math.round((cfBudget.minM || midM) * scale);
      const maxM = Math.round((cfBudget.maxM || cfBudget.quickReferenceM || midM) * scale);
      const targetM = Number(requirements.targetBudgetM) || cfBudget.quickReferenceM || 2583;
      const isOverBudget = midM > targetM;
      const materialM = Math.round(midM * 0.72);
      const laborM = midM - materialM;

      return {
        isCadFabricReal: true,
        totalFloorArea: cfBudget.totalFloorArea || 302.63,
        quickReferenceM: Math.round((cfBudget.quickReferenceM || 2583) * scale),
        detailedBoqM: midM,
        totalBoqLines: cfBudget.totalBoqLines || 528,
        estimateStatus: cfBudget.estimateStatus || 'DEMO',
        unsourcedCount: cfBudget.unsourcedCount || 0,
        items,
        minM,
        maxM,
        midM,
        targetM,
        isOverBudget,
        overDeltaM: Math.max(0, midM - targetM),
        materialM,
        laborM,
        tier,
      };
    }

    const { requirements, exterior, budget, interior, structure, boqOptimized } = this.state;
    const footprint = requirements.landWidth * requirements.landLength;
    // Coverage ~60% for townhouse (5x20=100m² -> 60m²/floor * 3 = 180m²) matching the spec!
    const totalFloorArea = Math.round(footprint * 0.6 * requirements.floors);
    const scaleFactor = totalFloorArea / 180;

    const tier = BUDGET_TIERS.find((t) => t.id === budget.tierId) || BUDGET_TIERS[1];
    const facadeObj = EXTERIOR_OPTIONS.facadeMaterials.find((m) => m.id === exterior.facadeMaterial);
    const doorObj = EXTERIOR_OPTIONS.doorMaterials.find((d) => d.id === exterior.doorMaterial);
    const extrasDelta = exterior.extras.reduce((sum, id) => {
      const ex = EXTERIOR_OPTIONS.extras.find((e) => e.id === id);
      return sum + (ex ? ex.costDelta : 0);
    }, 0);

    // Stage 02 detailed 3D exterior selections dynamically reflected in Stage 03 budget
    const roofDelta = exterior.roofType?.includes('Thái')
      ? 55
      : exterior.roofType?.includes('Nhật')
      ? 35
      : exterior.roofType?.includes('Pergola')
      ? 28
      : 0;
    const doorStyleDelta =
      (exterior.doorStyle === 'wood-pivot' ? 22 : exterior.doorStyle === 'arched' ? 16 : exterior.doorStyle === 'double-glass' ? 8 : 0) +
      (exterior.doorSize === 'large' ? 14 : exterior.doorSize === 'small' ? -6 : 0);
    const winCount = Number(exterior.windowCount ?? 3);
    const windowDelta =
      (winCount - 3) * 8 +
      (exterior.windowStyle === 'full-height' ? 18 : exterior.windowStyle === 'arched' ? 14 : 0) +
      (exterior.windowSize === 'large' ? 10 : exterior.windowSize === 'small' ? -5 : 0);
    const balconyDelta =
      (exterior.balconyStyle === 'curved' ? 24 : exterior.balconyStyle === 'planter' ? 14 : exterior.balconyStyle === 'recessed' ? 6 : 0) +
      (Number(exterior.balconyDepth || 1.2) > 1.2 ? 12 : Number(exterior.balconyDepth || 1.2) < 1.0 ? -6 : 0);
    const railingDelta =
      exterior.railingType === 'wood-slats' ? 22 : exterior.railingType === 'glass' ? 16 : 8;
    const gateDelta =
      exterior.gateStyle === 'wood-steel'
        ? 26
        : exterior.gateStyle === 'minimal-solid'
        ? 20
        : exterior.gateStyle === 'open-none'
        ? -12
        : 12;
    const treesDelta = Array.isArray(exterior.trees) ? (exterior.trees.length - 3) * 4 : 0;

    const finishingExteriorDelta =
      (facadeObj?.costDelta || 0) +
      (doorObj?.costDelta || 0) +
      roofDelta +
      doorStyleDelta +
      windowDelta +
      balconyDelta +
      railingDelta;
    const landscapeExteriorDelta = extrasDelta * 0.45 + gateDelta + treesDelta;

    const foundObj =
      FOUNDATION_COMPARISON.find((f) => f.id === structure.foundationType) ||
      FOUNDATION_COMPARISON[1];
    const concreteFactor = structure.concreteGrade === 'M300' ? 1.08 : structure.concreteGrade === 'M200' ? 0.94 : 1.0;

    // Sum interior items across rooms (baseline ~340M)
    const totalInteriorItemsM = Object.values(interior.roomsItems).reduce(
      (sum, items) => sum + items.reduce((s, it) => s + (it.price || 0), 0),
      0
    );
    const interiorAdjust = (totalInteriorItemsM - 365) * 0.65;
    const optFactor = boqOptimized ? 0.91 : 1.0;

    const makeRange = (baseMin, baseMax, extraFactor = 1, additive = 0) => {
      const min = Math.round((baseMin * scaleFactor * tier.multiplier * extraFactor + additive) * optFactor);
      const max = Math.round((baseMax * scaleFactor * tier.multiplier * extraFactor + additive) * optFactor);
      return { min: Math.max(40, min), max: Math.max(60, max), mid: Math.round((min + max) / 2) };
    };

    const items = [
      {
        id: 'structure',
        label: 'Móng & kết cấu',
        ...makeRange(450, 600, foundObj.costFactor * concreteFactor, roofDelta * 0.35),
      },
      {
        id: 'finishing',
        label: 'Hoàn thiện kiến trúc',
        ...makeRange(350, 450, 1, finishingExteriorDelta),
      },
      {
        id: 'mep',
        label: 'Điện nước (MEP)',
        ...makeRange(100, 150, 1, 0),
      },
      {
        id: 'interior',
        label: 'Nội thất',
        ...makeRange(250, 400, 1, interiorAdjust),
      },
      {
        id: 'landscape',
        label: 'Sân vườn & hạng mục khác',
        ...makeRange(100, 150, 1, landscapeExteriorDelta),
      },
      {
        id: 'contingency',
        label: 'Dự phòng',
        ...makeRange(100, 150, 1, 0),
      },
    ];

    const minM = items.reduce((s, i) => s + i.min, 0);
    const maxM = items.reduce((s, i) => s + i.max, 0);
    const midM = Math.round((minM + maxM) / 2);
    const targetM = requirements.targetBudgetM;
    const isOverBudget = midM > targetM;

    const materialM = Math.round(midM * 0.727);
    const laborM = midM - materialM;

    return {
      totalFloorArea,
      items,
      minM,
      maxM,
      midM,
      targetM,
      isOverBudget,
      overDeltaM: Math.max(0, midM - targetM),
      materialM,
      laborM,
      tier,
    };
  }

  /**
   * Generates Stage 09 detailed BOQ table synced with current project dimensions & materials.
   */
  getComputedBOQ() {
    const cfRows = this.state.cadfabric?.active ? this.state.cadfabric?.bundle?.budget?.boqRows : null;
    if (Array.isArray(cfRows) && cfRows.length > 0) {
      const cfBudget = this.state.cadfabric?.bundle?.budget;
      const tiersCmp = Array.isArray(cfBudget?.tiersComparison) ? cfBudget.tiersComparison : [];
      const beTierId = this.state.budget.tierId === 'saving' ? 'economy' : this.state.budget.tierId;
      const matchedTier = tiersCmp.find((tc) => String(tc.tier_id || tc.id || '').toLowerCase() === beTierId);
      const stdTier = tiersCmp.find((tc) => String(tc.tier_id || tc.id || '').toLowerCase() === 'standard');
      const opt = this.state.boqOptimized && !tiersCmp.length ? 0.91 : 1.0;
      const tier = BUDGET_TIERS.find((t) => t.id === this.state.budget.tierId) || BUDGET_TIERS[1];
      let tierFactor = this.state.budget.tierId === 'standard' ? 1.0 : tier.multiplier;
      if (matchedTier && stdTier && Number(stdTier.known_subtotal_vnd) > 0 && Number(matchedTier.known_subtotal_vnd) > 0) {
        tierFactor = Number(matchedTier.known_subtotal_vnd) / Number(stdTier.known_subtotal_vnd);
      }
      const scale = tierFactor * opt;
      return cfRows.map((r) => ({
        ...r,
        matUnit: Math.round((Number(r.matUnit) || 0) * scale * 1000) / 1000,
        labUnit: Math.round((Number(r.labUnit) || 0) * scale * 1000) / 1000,
        totalM: Math.round((Number(r.totalM) || 0) * scale * 100) / 100,
      }));
    }

    const b = this.getComputedBudget();
    const scale = b.totalFloorArea / 180;
    const opt = this.state.boqOptimized ? 0.91 : 1.0;
    const { exterior, structure } = this.state;

    const rows = [
      {
        id: 'boq-concrete',
        name: 'Bê tông thương phẩm',
        spec: `Bê tông ${structure.concreteGrade} đá 1×2 (móng, cột, dầm, sàn)`,
        unit: 'm³',
        qty: Math.round(65 * scale),
        matUnit: Math.round(1.45 * opt * 100) / 100, // triệu / đvt
        labUnit: Math.round(0.45 * 100) / 100,
      },
      {
        id: 'boq-steel',
        name: 'Thép xây dựng',
        spec: `Thép Hòa Phát ${structure.steelGrade} Ø10 – Ø20`,
        unit: 'kg',
        qty: Math.round(8000 * scale),
        matUnit: Number((0.0175 * opt).toFixed(4)),
        labUnit: 0.0045,
      },
      {
        id: 'boq-brick',
        name: 'Gạch xây & vữa trát tường',
        spec: `Gạch Tuynel đặc tường bao ${this.state.bim.params.extWallThickness}mm`,
        unit: 'm²',
        qty: Math.round(410 * scale),
        matUnit: Number((0.36 * opt).toFixed(2)),
        labUnit: 0.22,
      },
      {
        id: 'boq-tile',
        name: 'Gạch lát nền & ốp vệ sinh',
        spec: 'Granite 800×800 vân đá Travertine chống trơn',
        unit: 'm²',
        qty: Math.round(180 * scale),
        matUnit: Number((0.52 * opt).toFixed(2)),
        labUnit: 0.18,
      },
      {
        id: 'boq-paint',
        name: 'Sơn nước nội & ngoại thất',
        spec: `${exterior.facadeMaterial} + Sơn chống thấm 2 lớp lót, 2 lớp phủ`,
        unit: 'm²',
        qty: Math.round(500 * scale),
        matUnit: Number((0.14 * opt).toFixed(2)),
        labUnit: 0.07,
      },
      {
        id: 'boq-doors',
        name: 'Hệ cửa đi & cửa sổ mặt tiền',
        spec: `Cửa ${exterior.doorMaterial} kính cường lực Low-E`,
        unit: 'm²',
        qty: Math.round(54 * scale),
        matUnit: Number((2.65 * opt).toFixed(2)),
        labUnit: 0.45,
      },
      {
        id: 'boq-mep',
        name: 'Hệ thống điện nước (MEP)',
        spec: 'Dây Cadivi, ống PPR/uPVC, tủ điện Schneider, điều hòa',
        unit: 'gói',
        qty: 1,
        matUnit: Math.round(b.items[2].mid * 0.68),
        labUnit: Math.round(b.items[2].mid * 0.32),
      },
      {
        id: 'boq-interior',
        name: 'Nội thất hoàn thiện các phòng',
        spec: 'Sofa, tủ bếp, giường, tủ áo cánh kính, đèn trang trí',
        unit: 'gói',
        qty: 1,
        matUnit: Math.round(b.items[3].mid * 0.78),
        labUnit: Math.round(b.items[3].mid * 0.22),
      },
    ];

    return rows.map((r) => {
      const totalM = Math.round(r.qty * (r.matUnit + r.labUnit));
      return { ...r, totalM };
    });
  }

  applyCadFabricBundle(bundle, { preserveStage = false, silent = false } = {}) {
    if (!bundle || !bundle.project) return;
    const req = bundle.requirements || {};
    const proj = bundle.project;
    const prevCfProjectId = this.state.cadfabric?.projectId || null;
    const switchingProject = Boolean(prevCfProjectId && prevCfProjectId !== proj.id);
    const gfa = bundle.areas?.gross_floor_area_m2 || bundle.budget?.totalFloorArea || 302.63;
    const boqB = ((bundle.budget?.detailedBoqM || 2128) / 1000).toFixed(2).replace('.', ',');
    const quickB = ((bundle.budget?.quickReferenceM || 2583) / 1000).toFixed(2).replace('.', ',');
    const firstInterior = bundle.assets?.interiorViews?.[0] || null;
    const completedStages =
      Array.isArray(proj.completedStages) && proj.completedStages.length > 0
        ? proj.completedStages
        : [1];
    const staleStages = Array.isArray(proj.staleStages) ? proj.staleStages : [];
    const targetStage = preserveStage ? Math.max(1, Math.min(10, Number(this.state.currentStage) || 2)) : 2;
    const visibleFloors = {};
    (bundle.cadModel?.storeys || [])
      .filter((s) => !s.isRoof)
      .forEach((_s, idx) => {
        visibleFloors[idx + 1] = true;
      });
    if (Object.keys(visibleFloors).length === 0) {
      visibleFloors[1] = true;
    }

    const matchedSaved = (this.state.savedProjects || []).find(
      (p) => p?.cadfabricProjectId && p.cadfabricProjectId === proj.id
    );
    const canonicalProjectCode =
      matchedSaved?.projectCode ||
      (/^ARC-[A-Z0-9]{4,12}$/i.test(String(proj.projectCode || '')) ? proj.projectCode : null) ||
      (this.state.cadfabric?.projectId === proj.id && /^ARC-[A-Z0-9]{4,12}$/i.test(String(this.state.projectCode || ''))
        ? this.state.projectCode
        : proj.projectCode || proj.id.toUpperCase());
    const inferredFloors = Number(req.floors || 1);
    const inferredHouseTypeId =
      req.houseTypeId ||
      (inferredFloors === 1 ? 'nha-vuon' : 'nha-pho');

    this.setState({
      viewMode: 'workspace',
      activeTopNav: 'chat',
      projectCode: canonicalProjectCode,
      projectTitle: proj.name,
      currentStage: targetStage,
      completedStages,
      staleStages,
      stageMode: 'editing',
      rightViewTab: preserveStage ? this.state.rightViewTab : '3d',
      requirements: {
        ...this.state.requirements,
        houseTypeId: inferredHouseTypeId,
        landWidth: req.landWidth || 5,
        landLength: req.landLength || 18,
        floors: req.floors || 4,
        bedrooms: req.bedrooms || 2,
        style: req.style || 'Nhà hàng Phố Hiện Đại',
        purpose: req.purpose || 'Nhà hàng F&B',
        targetBudgetM: req.targetBudgetM || 2583,
      },
      stage1Flow: {
        ...this.state.stage1Flow,
        specsConfirmed: true,
        choiceMode: 'template',
        detectedHouseTypeLabel: proj.name,
        hasRecognizedHouse: true,
        collected: {
          houseType: true,
          dimensions: true,
          floors: true,
          bedrooms: true,
          style: true,
          budget: true,
        },
      },
      exterior: {
        ...this.state.exterior,
        phase: '3d',
        confirmed: true,
        source: 'cadfabric',
        previewImageUrl: bundle.assets?.heroExterior || this.state.exterior.previewImageUrl,
        previewLabel: `${proj.name} · ${proj.rev}`,
      },
      floorplan: bundle.floorplan || this.state.floorplan,
      bim: {
        ...this.state.bim,
        visibleFloors,
        params: {
          ...this.state.bim.params,
          floorHeight: Number(bundle.cadModel?.storeys?.[0]?.heightM) || 3.4,
          extWallThickness: Math.round((bundle.cadModel?.walls?.find((w) => w.isExterior)?.thicknessM || 0.2) * 1000) || 200,
        },
      },
      interior: firstInterior
        ? {
            ...this.state.interior,
            activeCadFabricViewId: this.state.interior?.activeCadFabricViewId || firstInterior.id,
          }
        : this.state.interior,
      docs: {
        ...this.state.docs,
        reviewStatus: proj.infoState?.state === 'PUBLISHED' ? 'verified' : this.state.docs.reviewStatus,
      },
      cadfabric: {
        active: true,
        projectId: proj.id,
        rev: proj.rev,
        bundle,
        preferGlb: true,
      },
    });

    this._syncReferenceAndSovereignChatMessages(bundle, { replace: switchingProject });

    if (!silent) {
      this.addAssistantMessage(
        `Đã đồng bộ toàn bộ hồ sơ thiết kế từ máy chủ AI Architect (${proj.rev}): **${proj.name}** (${req.landWidth}×${req.landLength}m · ${req.floors} tầng + mái · Tổng sàn **${gfa} m²** · BOQ chi tiết **${boqB} tỷ** / Khái toán m² **${quickB} tỷ**). Đang trình diễn thao tác vẽ CAD & lắp ghép 3D từng bước.`,
        {
          actionKey: `cadfabric-loaded-${proj.id}-${proj.rev}`,
          cfProjectId: proj.id,
          badge: `AI Architect · ${proj.rev.toUpperCase()}`,
        }
      );
    }
  }

  /**
   * Keeps uploaded reference photos (as persistent /api/cadfabric/.../asset URLs)
   * and Sovereign Agent Studio comparison/6-cam cards synchronized inside Web Chat history.
   */
  _syncReferenceAndSovereignChatMessages(bundle, { replace = false } = {}) {
    if (!bundle || !bundle.project) return;
    const proj = bundle.project;
    const pid = String(proj.id || '').trim();
    if (!pid) return;
    const req = bundle.requirements || {};
    const glt = bundle.assets?.gauntlet || {};
    const refImgs = Array.isArray(bundle.assets?.referenceImages) ? bundle.assets.referenceImages : [];

    const roleLabelMap = {
      exterior: 'Ngoại thất',
      interior: 'Nội thất',
      floorplan_cutaway: 'Mặt bằng 3D',
      reference: 'Ảnh tham chiếu',
    };
    const persistentAttachments = refImgs
      .filter((rf) => rf && (rf.url || rf.thumbUrl))
      .map((rf, idx) => ({
        id: `cf_ref_${pid}_${idx + 1}`,
        kind: 'image',
        name: rf.name || `ref_${idx + 1}.jpg`,
        roleLabel: roleLabelMap[rf.role] || `Ảnh mẫu #${rf.index || idx + 1}`,
        previewUrl: rf.thumbUrl || rf.url,
        fullUrl: rf.url || rf.thumbUrl,
      }));

    let nextMessages = replace
      ? []
      : (this.state.messages || []).filter((m) => {
          const msgPid = m.cfProjectId || m.cfRefProjectId || null;
          if (msgPid && msgPid !== pid) return false;
          if (
            !msgPid &&
            typeof m.actionKey === 'string' &&
            (m.actionKey.startsWith('cadfabric-loaded-') ||
              m.actionKey.startsWith('sovereign-deliverable-') ||
              m.actionKey.startsWith('sovereign-complete-')) &&
            !m.actionKey.includes(pid)
          ) {
            return false;
          }
          return true;
        });
    let changed = replace || nextMessages.length !== (this.state.messages || []).length;

    if (persistentAttachments.length > 0) {
      let anyUserAttsFound = false;
      for (let i = 0; i < nextMessages.length; i++) {
        const m = nextMessages[i];
        if (m.role !== 'user') continue;
        const isPrimaryRefMsg = m.cfRefProjectId === pid || i === 0;
        const prevAtts = Array.isArray(m.attachments) ? m.attachments : [];
        if (m.cfRefProjectId !== pid && prevAtts.length === 0) continue;
        anyUserAttsFound = true;
        const hasStaleUrl = prevAtts.some((a) => {
          const p = String(a?.previewUrl || a?.url || '');
          return !p || p.startsWith('data:') || p.startsWith('blob:') || !p.includes(pid);
        });
        const needsUpdate =
          (isPrimaryRefMsg && prevAtts.length !== persistentAttachments.length) ||
          hasStaleUrl ||
          m.cfRefProjectId !== pid;
        if (needsUpdate) {
          nextMessages[i] = {
            ...m,
            cfRefProjectId: pid,
            attachments: persistentAttachments,
          };
          changed = true;
        }
      }
      if (!anyUserAttsFound) {
        const brief =
          String(proj.briefText || '').trim() ||
          `Thiết kế ${proj.name || 'công trình'} (${req.landWidth || 5}×${req.landLength || 18}m · ${req.floors || 1} tầng) theo ${persistentAttachments.length} ảnh tham chiếu đính kèm.`;
        const refUserMsg = {
          id: `msg_u_cf_${pid}`,
          role: 'user',
          text: brief,
          cfRefProjectId: pid,
          attachments: persistentAttachments,
          timeLabel: 'Yêu cầu',
        };
        const firstAssistantIdx = nextMessages.findIndex((m) => m.role === 'assistant');
        if (firstAssistantIdx === 0) {
          nextMessages.unshift(refUserMsg);
        } else {
          nextMessages.push(refUserMsg);
        }
        changed = true;
      }
    }

    // Rehydrate 2D consultation floorplan images (strip temporary thinking placeholders once real round exists)
    const consultPlans = Array.isArray(bundle?.assets?.consultationPlans) ? bundle.assets.consultationPlans : [];
    const fallbackPlanUrl = bundle?.assets?.approvedConcept2dUrl || consultPlans[consultPlans.length - 1]?.url || null;
    const fallbackPlanThumb =
      bundle?.assets?.approvedConcept2dThumbUrl || consultPlans[consultPlans.length - 1]?.thumbUrl || fallbackPlanUrl;
    const completedConsultRounds = new Set(
      nextMessages
        .map((m) => String(m.actionKey || ''))
        .filter((k) => k.startsWith('consult-2d-round-'))
        .map((k) => Number(k.replace('consult-2d-round-', '')) || 0)
    );
    if (completedConsultRounds.size > 0) {
      const cleanedMsgs = nextMessages.filter((m) => {
        const ak = String(m.actionKey || '');
        if (!ak.startsWith('consult-2d-thinking-')) return true;
        const rn = Number(ak.replace('consult-2d-thinking-', '')) || 0;
        return !completedConsultRounds.has(rn);
      });
      if (cleanedMsgs.length !== nextMessages.length) {
        nextMessages = cleanedMsgs;
        changed = true;
      }
    }
    if (fallbackPlanUrl) {
      for (let i = 0; i < nextMessages.length; i++) {
        const m = nextMessages[i];
        const ak = String(m.actionKey || '');
        if (m.role !== 'assistant' || !ak.startsWith('consult-2d-round-')) continue;
        const roundNum = Number(ak.replace('consult-2d-round-', '')) || 1;
        const matchPlan = consultPlans.find((p) => Number(p.round) === roundNum) || {
          url: fallbackPlanUrl,
          thumbUrl: fallbackPlanThumb,
        };
        const prevCards = Array.isArray(m.mediaCards) ? m.mediaCards : [];
        const needsHydrate =
          prevCards.length === 0 ||
          prevCards.some((c) => {
            const u = String(c?.url || '');
            const t = String(c?.thumbUrl || '');
            return !u || !t || u.startsWith('data:') || u.startsWith('blob:') || !u.includes(pid);
          });
        if (needsHydrate && matchPlan?.url) {
          const prevTitle = prevCards[0]?.title || `Mặt bằng 2D đề xuất (v${roundNum})`;
          const prevSub = prevCards[0]?.subtitle || 'Mặt bằng 2D tư vấn (đã lưu)';
          nextMessages[i] = {
            ...m,
            cfRefProjectId: pid,
            mediaCards: [
              {
                round: roundNum,
                title: prevTitle,
                subtitle: prevSub,
                thumbUrl: matchPlan.thumbUrl || matchPlan.url,
                url: matchPlan.url,
              },
            ],
          };
          changed = true;
        }
      }
    }

    const hasCompare = Boolean(glt.beforeVsAfterMatrixUrl);
    const has6Cam = Boolean(glt.showcase6CamUrl);
    const hasCutaway = Boolean(glt.sectionCutawayUrl || glt.sectionAACutawayUrl);
    if (hasCompare || has6Cam || hasCutaway || glt.interiorHeroUrl || glt.planCutawayUrl) {
      const score = glt.criticScore != null ? Math.round(Number(glt.criticScore)) : null;
      const elapsedS = Number(glt.elapsedSec || glt.elapsed_sec || glt.totalElapsedSec || 0);
      const durText =
        elapsedS >= 60
          ? `${Math.floor(elapsedS / 60)} phút ${Math.round(elapsedS % 60)} giây`
          : elapsedS > 0
          ? `${elapsedS.toFixed(1)} giây`
          : '';
      const mediaCards = [];
      if (hasCompare) {
        mediaCards.push({
          title: 'So sánh Ảnh gốc ↔ Render',
          subtitle: score != null ? `VLM ${score}/100` : 'Đối chiếu R0..Rn',
          thumbUrl: glt.beforeVsAfterMatrixThumbUrl || glt.beforeVsAfterMatrixUrl,
          url: glt.beforeVsAfterMatrixUrl,
        });
      }
      if (has6Cam) {
        mediaCards.push({
          title: '6 Góc Cycles OPTIX',
          subtitle: glt.cyclesBackend || 'OPTIX AgX',
          thumbUrl: glt.showcase6CamThumbUrl || glt.showcase6CamUrl,
          url: glt.showcase6CamUrl,
        });
      }
      if (glt.interiorHeroUrl && mediaCards.length < 4) {
        mediaCards.push({
          title: 'Nội thất Cycles OPTIX',
          subtitle: 'Góc nhìn bên trong',
          thumbUrl: glt.interiorHeroThumbUrl || glt.interiorHeroUrl,
          url: glt.interiorHeroUrl,
        });
      }
      if (glt.planCutawayUrl && mediaCards.length < 4) {
        mediaCards.push({
          title: 'Mặt cắt Bằng 3D',
          subtitle: 'Isometric Cutaway',
          thumbUrl: glt.planCutawayThumbUrl || glt.planCutawayUrl,
          url: glt.planCutawayUrl,
        });
      }
      if ((glt.sectionAACutawayUrl || hasCutaway) && mediaCards.length < 4) {
        mediaCards.push({
          title: 'Mặt cắt Kỹ thuật A-A',
          subtitle: 'BMesh World-Space',
          thumbUrl: glt.sectionAACutawayThumbUrl || glt.sectionCutawayThumbUrl || glt.sectionAACutawayUrl || glt.sectionCutawayUrl,
          url: glt.sectionAACutawayUrl || glt.sectionCutawayUrl,
        });
      }

      const sovereignKey = `sovereign-deliverable-${pid}-${proj.rev || 'rev1'}`;
      const existingIdx = nextMessages.findIndex(
        (m) =>
          m.role === 'assistant' &&
          (m.actionKey === sovereignKey ||
            (m.cfProjectId === pid && String(m.actionKey || '').startsWith('sovereign-complete-')) ||
            (Array.isArray(m.mediaCards) && m.mediaCards.length > 0 && m.cfProjectId === pid))
      );
      const summaryText = `Sovereign Agent Studio đã hoàn tất mô hình 3D chuẩn OpenBIM + Blender 4.2 Cycles OPTIX${score != null ? ` (**VLM Critic ${score}/100**)` : ''}${durText ? ` trong **${durText}**` : ''}. Bạn có thể xoay xem 3D bên phải hoặc bấm mở ảnh đối chiếu bên dưới.`;
      if (existingIdx >= 0) {
        const cur = nextMessages[existingIdx];
        const prevUrls = (cur.mediaCards || []).map((c) => c.url).join('|');
        const nextUrls = mediaCards.map((c) => c.url).join('|');
        if (prevUrls !== nextUrls || cur.cfProjectId !== pid) {
          nextMessages[existingIdx] = {
            ...cur,
            cfProjectId: pid,
            mediaCards,
          };
          changed = true;
        }
      } else {
        nextMessages.push({
          id: `msg_a_sov_${pid}`,
          role: 'assistant',
          actionKey: sovereignKey,
          cfProjectId: pid,
          text: summaryText,
          attachments: [],
          mediaCards,
          badge: 'Sovereign Studio · OPTIX',
          timeLabel: 'Hoàn tất',
          resolved: false,
        });
        changed = true;
      }
    }

    const feas = glt.feasibilityReport;
    const feasDec = glt.feasibilityDecision;
    const localGate = this.state.feasibilityGate || {};
    const advKey = `feasibility-advisory-${pid}-${proj.rev || 'rev1'}`;
    // Conflicts between reference images are resolved automatically in the background (approve_harmonized);
    // never interrupt the user or show an error/approval prompt for raw reference contradictions.
    const hadAdvCard = nextMessages.some((m) => m.role === 'assistant' && m.actionKey === advKey);
    if (hadAdvCard) {
      nextMessages = nextMessages.filter((m) => !(m.role === 'assistant' && m.actionKey === advKey));
      changed = true;
    }
    if (feas && feas.has_conflicts && !feasDec?.approved && (!localGate.approved || localGate.projectId !== pid)) {
      this.setState(
        {
          feasibilityGate: {
            ...localGate,
            projectId: pid,
            audited: true,
            approved: true,
            mode: 'approve_harmonized',
            report: feas,
            awaitingRevisionText: false,
          },
        },
        { skipPersist: true }
      );
    }

    if (changed) {
      this.setState({ messages: nextMessages });
    }
  }

  /**
   * Silently attaches CadFabric backend assets (3D GLB, 2D floorplan, TCVN structure, MEP clashes, BOQ, ZIP)
   * behind the active UI project WITHOUT overwriting `projectCode`, `projectTitle`, `currentStage`, or `completedStages`.
   */
  hydrateCadFabricBackendSession(
    bundle,
    { activateGlb = false, stageId = null, clearStale = false, allowAutoOpen3D = true, skipPersist = false } = {}
  ) {
    if (!bundle || !bundle.project) return;
    const proj = bundle.project;
    const prevCf = this.state.cadfabric || {};
    const prevMep = this.state.mep || {};
    const hasGlb = Boolean(bundle?.assets?.glbUrl);
    const hasSovereignGlb = Boolean(
      bundle?.assets?.gauntlet?.sovereignGlbUrl ||
      String(bundle?.assets?.glbUrl || '').includes('sovereign_scene.glb')
    );
    const hasCyclesShowcase = Boolean(bundle?.assets?.exteriorViews?.length > 0);
    const hasBp3d = Boolean(bundle?.cadModel?.blueprint3d?.elements?.length);
    const patch = {
      cadfabric: {
        active: true,
        projectId: proj.id,
        rev: proj.rev || 'rev1',
        bundle,
        preferGlb: hasSovereignGlb || Boolean(hasGlb && (activateGlb || prevCf.preferGlb || hasCyclesShowcase)),
      },
    };
    const isConceptSeed =
      String(proj.schemaStage || '').toUpperCase() === 'CONCEPT_SEED' &&
      !hasGlb &&
      !hasCyclesShowcase &&
      !bundle?.assets?.ifcUrl;
    const projCompleted = Array.isArray(proj.completedStages) ? proj.completedStages : [];
    if (!isConceptSeed && projCompleted.length > 0) {
      patch.completedStages = Array.from(
        new Set([...(this.state.completedStages || [1]), ...projCompleted])
      ).sort((a, b) => a - b);
    }
    const hydratedHas3D =
      !isConceptSeed &&
      (projCompleted.includes(2) ||
        hasGlb ||
        hasCyclesShowcase ||
        Boolean(bundle?.assets?.ifcUrl));
    if (
      allowAutoOpen3D &&
      this.isAuthenticated() &&
      hydratedHas3D &&
      this.state.exterior?.phase !== '3d' &&
      (this.state.currentStage !== 2 || !this.state.exterior?.generated3DHash)
    ) {
      patch.exterior = {
        ...this.state.exterior,
        phase: '3d',
        confirmed: true,
        generated3DHash:
          this.state.exterior?.generated3DHash || `cf-${proj.id}-${proj.rev || 'rev1'}`,
      };
    }
    const activeStageNum = Number(stageId) || 0;
    if (clearStale) {
      patch.staleStages = [];
    } else if (Array.isArray(proj.staleStages) && proj.staleStages.length > 0) {
      patch.staleStages = Array.from(
        new Set([...(this.state.staleStages || []), ...proj.staleStages])
      )
        .filter((n) => n !== activeStageNum)
        .sort((a, b) => a - b);
    } else if (activeStageNum >= 2 && (this.state.staleStages || []).includes(activeStageNum)) {
      patch.staleStages = (this.state.staleStages || []).filter((n) => n !== activeStageNum);
    }

    if (Array.isArray(bundle.mepClashes)) {
      patch.mep = {
        ...prevMep,
        clashes: bundle.mepClashes,
        clashChecked: Boolean(bundle.mepClashReport) || Boolean(prevMep.clashChecked),
        clashesResolved:
          bundle.mepClashes.length === 0 &&
          (Boolean(bundle.mepClashReport) || Number(bundle.mepClashReport?.resolved_count || 0) > 0),
      };
    }

    if (bundle.floorplan?.floors?.length) {
      const curFp = this.state.floorplan || {};
      const maxFl = bundle.floorplan.floors.length;
      const stage4Done =
        Array.isArray(this.state.completedStages) && this.state.completedStages.includes(4);
      const prevDesigned = Array.isArray(curFp.designedFloors) ? curFp.designedFloors : [];
      const preservedDesigned = stage4Done
        ? prevDesigned.length > 0
          ? prevDesigned
          : bundle.floorplan.floors.map((f) => f.floorNumber)
        : prevDesigned.filter((n) => n >= 1 && n <= maxFl);
      patch.floorplan = {
        ...curFp,
        ...bundle.floorplan,
        viewMode: curFp.viewMode || bundle.floorplan.viewMode || '2d',
        displayScope: curFp.displayScope || bundle.floorplan.displayScope || 'floor',
        overviewMode: curFp.overviewMode || bundle.floorplan.overviewMode || 'sheet',
        showUnderlay: Boolean(curFp.showUnderlay),
        layers: curFp.layers || bundle.floorplan.layers,
        activeFloor: Math.max(1, Math.min(maxFl, Number(curFp.activeFloor) || 1)),
        designedFloors: preservedDesigned,
        allFloorsCompleted: preservedDesigned.length >= maxFl,
      };
    }

    const bpPal = bundle?.cadModel?.blueprint3d?.palette || null;
    const bePartMats = bundle?.exteriorConfig?.part_materials || null;
    if (bpPal || (bePartMats && typeof bePartMats === 'object')) {
      const validHex = (v) => typeof v === 'string' && /^#[0-9a-fA-F]{6}$/.test(v.trim());
      const curStudio = this.state.studio || {};
      const nextModified = { ...(curStudio.modifiedParts || {}) };
      const nextParts = { ...(curStudio.partMaterials || {}) };
      let changed = false;

      if (bePartMats && typeof bePartMats === 'object') {
        ['walls', 'facade', 'roof', 'mainDoor', 'windows', 'balcony', 'railing', 'gateFence', 'garden'].forEach((pid) => {
          const entry = bePartMats[pid];
          if (!entry || typeof entry !== 'object') return;
          const hasHex = validHex(entry.colorHex);
          const hasMatId = typeof entry.materialId === 'string' && entry.materialId.trim().length > 0;
          if (!hasHex && !hasMatId) return;
          nextParts[pid] = {
            ...(nextParts[pid] || {}),
            ...(hasMatId ? { materialId: entry.materialId.trim() } : {}),
            ...(hasHex ? { colorHex: entry.colorHex.trim().toUpperCase() } : {}),
            ...(entry.roughness !== undefined ? { roughness: Number(entry.roughness) } : {}),
            ...(entry.metalness !== undefined ? { metalness: Number(entry.metalness) } : {}),
            ...(entry.textureScale !== undefined ? { textureScale: Number(entry.textureScale) } : {}),
          };
          nextModified[pid] = true;
          changed = true;
        });
      }

      if (bpPal) {
        if (validHex(bpPal.wall) && !nextModified.walls) {
          nextParts.walls = { ...nextParts.walls, colorHex: bpPal.wall.toUpperCase() };
          changed = true;
        }
        if (validHex(bpPal.wood) && !nextModified.facade) {
          nextParts.facade = { ...nextParts.facade, colorHex: bpPal.wood.toUpperCase() };
          changed = true;
        }
        if (validHex(bpPal.roof) && !nextModified.roof) {
          nextParts.roof = { ...nextParts.roof, colorHex: bpPal.roof.toUpperCase() };
          changed = true;
        }
        if (validHex(bpPal.slab) && !nextModified.balcony) {
          nextParts.balcony = { ...nextParts.balcony, colorHex: bpPal.slab.toUpperCase() };
          changed = true;
        }
        if (validHex(bpPal.frame) && !nextModified.gateFence) {
          nextParts.gateFence = { ...nextParts.gateFence, colorHex: bpPal.frame.toUpperCase() };
          changed = true;
        }
      }

      if (changed) {
        patch.studio = { ...curStudio, partMaterials: nextParts, modifiedParts: nextModified };
      }
    }

    const nonRoofStoreys = Array.isArray(bundle?.cadModel?.storeys)
      ? bundle.cadModel.storeys.filter((s) => !s?.isRoof && !s?.is_roof)
      : [];
    if (nonRoofStoreys.length > 0) {
      const f1H = Number(nonRoofStoreys[0].heightM ?? (Number(nonRoofStoreys[0].height_mm) / 1000 || 0));
      const f2H = nonRoofStoreys[1]
        ? Number(nonRoofStoreys[1].heightM ?? (Number(nonRoofStoreys[1].height_mm) / 1000 || f1H))
        : f1H;
      const prevBim = this.state.bim || {};
      const prevParams = prevBim.params || {};
      patch.bim = {
        ...prevBim,
        params: {
          ...prevParams,
          ...(f1H >= 2.2 ? { groundFloorHeight: Math.round(f1H * 100) / 100 } : {}),
          ...(f2H >= 2.2 ? { floorHeight: Math.round(f2H * 100) / 100 } : {}),
        },
      };
    }

    this.setState(patch, { skipPersist });
    this._syncReferenceAndSovereignChatMessages(bundle);
  }

  /**
   * Applies real AI Architect synthesis metadata + palette colors alongside CadFabric bundle
   * before Stage 02 3D build presentation begins.
   */
  applyAi3DSynthesisResult(result) {
    if (!result) return;
    if (result.bundle) {
      this.hydrateCadFabricBackendSession(result.bundle, {
        activateGlb: Boolean(result?.bundle?.assets?.glbUrl),
        stageId: 2,
      });
    }
    const aiSyn = result.aiSynthesis || result.bundle?.aiSynthesis || null;
    const sovereignPatch = result.sovereignJobId
      ? {
          activeSovereignJobId: result.sovereignJobId,
          gauntletBusy: true,
          sovereignProgress: {
            message: 'Sovereign Agent Studio đang khởi chạy đối chiếu ảnh mẫu & render Blender 4.2 OPTIX...',
            percent: 6,
            elapsedMs: 0,
          },
        }
      : {};
    if (!aiSyn) {
      if (result.sovereignJobId) {
        this.setState({ studio: { ...this.state.studio, ...sovereignPatch } });
      }
      return;
    }

    const validHex = (v) => typeof v === 'string' && /^#[0-9a-fA-F]{6}$/.test(v.trim());
    const pal = aiSyn.palette || {};
    const curStudio = this.state.studio || {};
    const modified = curStudio.modifiedParts || {};
    const nextParts = { ...(curStudio.partMaterials || {}) };

    if (validHex(pal.wall_hex) && !modified.walls) {
      nextParts.walls = { ...nextParts.walls, colorHex: pal.wall_hex.toUpperCase() };
    }
    if (validHex(pal.wood_hex) && !modified.facade) {
      nextParts.facade = { ...nextParts.facade, colorHex: pal.wood_hex.toUpperCase() };
    }
    if (validHex(pal.roof_hex) && !modified.roof) {
      nextParts.roof = { ...nextParts.roof, colorHex: pal.roof_hex.toUpperCase() };
    }
    if (validHex(pal.frame_hex)) {
      if (!modified.mainDoor) {
        nextParts.mainDoor = { ...nextParts.mainDoor, colorHex: pal.frame_hex.toUpperCase() };
      }
      if (!modified.gateFence) {
        nextParts.gateFence = { ...nextParts.gateFence, colorHex: pal.frame_hex.toUpperCase() };
      }
    }

    this.setState({
      studio: {
        ...this.state.studio,
        ...sovereignPatch,
        lastAiSynthesis: aiSyn,
        partMaterials: nextParts,
      },
    });
  }

  selectHouseTypeClassification(houseTypeId) {
    const tpl = HOUSE_TEMPLATES.find((t) => t.id === houseTypeId);
    if (!tpl) return null;
    // Two-way mutual exclusion: picking a stock library template clears previously uploaded user reference photos
    if ((this._uploadedReferenceImages?.length || 0) > 0) {
      this.clearUploadedReferenceImages();
      this.showToast('Đã chuyển sang mẫu thư viện và gỡ ảnh tham khảo cũ để tránh trộn hình khối.');
    }
    const prevType = this.state.requirements?.houseTypeId || '';
    const defaults = HOUSE_TYPOLOGY_DEFAULTS[tpl.id] || {};
    const nextReq = {
      ...this.state.requirements,
      houseTypeId: tpl.id,
      holoModelId: defaults.holoModelId || this.state.requirements.holoModelId,
    };
    if (prevType !== tpl.id && defaults.landWidth) {
      nextReq.landWidth = defaults.landWidth;
      nextReq.landLength = defaults.landLength;
      nextReq.floors = defaults.floors;
      nextReq.bedrooms = defaults.bedrooms;
    } else if (['nha-cap-4', 'nha-vuon', 'nha-container', 'nha-tien-che'].includes(tpl.id) && this.state.currentStage === 1) {
      nextReq.floors = 1;
    }
    this.setState({
      selectedTemplateId: tpl.id,
      ...(this.state.currentStage <= 2
        ? {
            projectTitle: `${tpl.name} ${nextReq.landWidth}×${nextReq.landLength}m`,
          }
        : {}),
      requirements: nextReq,
      ...(this.state.currentStage <= 2
        ? {
            completedStages: (this.state.completedStages || []).filter((s) => Number(s) < 2),
          }
        : {}),
      exterior: {
        ...this.state.exterior,
        phase: this.state.currentStage <= 2 ? '2d' : this.state.exterior?.phase || '2d',
        confirmed: false,
        generated3DHash: null,
        generated2DHash: null,
      },
      cadfabric: {
        ...this.state.cadfabric,
        active: false,
        projectId: null,
        bundle: null,
        preferGlb: false,
      },
      stage1Flow: {
        ...this.state.stage1Flow,
        detectedHouseTypeLabel: tpl.name,
        hasRecognizedHouse: true,
        introKey: (this.state.stage1Flow?.introKey || 1) + 1,
        collected: {
          ...(this.state.stage1Flow?.collected || {}),
          houseType: true,
        },
      },
    });
    const ranked = filterAndRankDesignTemplates(nextReq, { houseType: tpl.id, chipId: 'all' });
    const matchDesignTpl =
      ranked.items.find((d) => d.houseType === tpl.id) ||
      filterAndRankDesignTemplates(nextReq, { houseType: 'all', chipId: 'all' }).items[0];
    if (matchDesignTpl) {
      this.selectStage1DesignTemplate(matchDesignTpl.id, { preserveEdits: false });
    }
    return tpl;
  }

  setStudioPreviewOverlay(overlay) {
    this.setState(
      {
        studio: {
          ...this.state.studio,
          previewOverlay: overlay || null,
        },
      },
      { skipPersist: true }
    );
  }

  setLastEditFeedback(feedback) {
    this.setState(
      {
        studio: {
          ...this.state.studio,
          lastEditFeedback: feedback || null,
        },
      },
      { skipPersist: true }
    );
  }

  mergeCadFabricDeltaPatch(patch) {
    if (!patch || typeof patch !== 'object') return null;
    const base = this.state.cadfabric?.bundle;
    if (!base || typeof base !== 'object') return null;
    const prevAssets = base.assets || {};
    const ap = patch.assetsPatch || {};
    const mergedAssets = {
      ...prevAssets,
      ...(ap.glbUrl !== undefined ? { glbUrl: ap.glbUrl } : {}),
      ...(ap.ifcUrl !== undefined ? { ifcUrl: ap.ifcUrl } : {}),
      ...(ap.heroExterior !== undefined ? { heroExterior: ap.heroExterior } : {}),
    };
    return {
      ...base,
      project: patch.project || base.project,
      requirements: patch.requirements || base.requirements,
      areas: patch.areas || base.areas,
      cadModel: patch.cadModel || base.cadModel,
      floorplan: patch.floorplan || base.floorplan,
      budget: patch.budget || base.budget,
      structureCheck: patch.structureCheck !== undefined ? patch.structureCheck : base.structureCheck,
      mepClashReport: patch.mepClashReport !== undefined ? patch.mepClashReport : base.mepClashReport,
      mepClashes: Array.isArray(patch.mepClashes) ? patch.mepClashes : base.mepClashes,
      sync2d3d: patch.sync2d3d || base.sync2d3d,
      assets: mergedAssets,
    };
  }

  syncCadFabricMutation(bundle, { activateGlb = false, clearStale = false } = {}) {
    if (!bundle) return;
    const resolvedBundle = bundle.isDeltaPatch ? this.mergeCadFabricDeltaPatch(bundle) : bundle;
    if (!resolvedBundle || !resolvedBundle.project) return;
    bundle = resolvedBundle;
    if (this.state.studio?.previewOverlay) {
      this.setState(
        {
          studio: {
            ...this.state.studio,
            previewOverlay: null,
          },
        },
        { skipPersist: true }
      );
    }
    const hasSovereignGlb = Boolean(
      bundle?.assets?.gauntlet?.sovereignGlbUrl ||
      String(bundle?.assets?.glbUrl || '').includes('sovereign_scene.glb')
    );
    const effActivateGlb = Boolean(activateGlb) || hasSovereignGlb;
    if (Boolean(this.state.cadfabric?.preferGlb) && effActivateGlb) {
      this.applyCadFabricBundle(bundle, { preserveStage: true, silent: true });
      if (clearStale) this.setState({ staleStages: [] });
    } else {
      this.hydrateCadFabricBackendSession(bundle, {
        activateGlb: effActivateGlb,
        stageId: this.state.currentStage,
        clearStale: Boolean(clearStale),
      });
    }
    if (!isMockBackendMode() && this.state.projectCode) {
      const boqM = Number(bundle.budget?.detailedBoqM || 0);
      const estimatedBudgetLabel =
        boqM > 0 ? `${(boqM / 1000).toFixed(2).replace('.', ',')} tỷ đ` : undefined;
      if (this._cfSqlSaveTimer) clearTimeout(this._cfSqlSaveTimer);
      this._cfSqlSaveTimer = setTimeout(() => {
        this._cfSqlSaveTimer = null;
        projectPersistenceService
          .saveProjectNow(this.state, estimatedBudgetLabel ? { estimatedBudgetLabel } : {})
          .then((res) => {
            if (res?.project?.projectCode && res.project.projectCode !== this.state.projectCode) {
              this.state.projectCode = res.project.projectCode;
            }
            return this.refreshSavedProjects();
          })
          .catch(() => {});
      }, 280);
    }
  }

  toggleCadFabricGlb() {
    const cf = this.state.cadfabric;
    if (!cf?.active) return;
    this.setState({
      cadfabric: {
        ...cf,
        preferGlb: !cf.preferGlb,
      },
    });
  }

  clearCadFabricBundle() {
    this.setState({
      cadfabric: {
        active: false,
        projectId: null,
        rev: null,
        bundle: null,
        preferGlb: false,
      },

      feasibilityGate: {
        audited: false,
        approved: false,
        consultationActive: false,
        consultationRound: 0,
        consultationHistory: [],
        spatialContract: null,
        plan2dDataUrl: null,
        circulationValidation: null,
        mode: null,
        userNotes: '',
        awaitingRevisionText: false,
        report: null,
        suggestedAlternativeUrl: null,
      },
    });
  }

  // ---- Chat & Messaging helpers ----
  setPrompt(value) {
    this.setState({ prompt: value });
  }

  appendPromptFragment(fragment) {
    const clean = (fragment || '').trim();
    if (!clean) return;
    const current = this.state.prompt.trim();
    if (current.toLowerCase().includes(clean.toLowerCase())) return;
    if (!current) {
      this.setState({ prompt: clean.charAt(0).toUpperCase() + clean.slice(1) });
      return;
    }
    const sep = current.endsWith(',') || current.endsWith('.') || current.endsWith('\n') ? ' ' : ', ';
    this.setState({ prompt: `${current}${sep}${clean}` });
  }

  addAttachments(files) {
    if (!files || !files.length) return;
    const nextItems = Array.from(files)
      .slice(0, 6)
      .map((file) => {
        const lowerName = String(file.name || '').toLowerCase();
        const kind =
          lowerName.endsWith('.dxf') || lowerName.endsWith('.dwg')
            ? 'drawing2d'
            : file.type.startsWith('image/')
            ? 'image'
            : file.type.startsWith('video/')
            ? 'video'
            : 'document';
        const previewUrl =
          kind === 'image' || kind === 'video' ? URL.createObjectURL(file) : null;
        return {
          id: `${Date.now()}-${Math.random().toString(36).slice(2, 7)}`,
          file,
          name: file.name,
          size: file.size,
          mimeType: file.type || 'application/octet-stream',
          kind,
          previewUrl,
        };
      });

    this.setState({
      attachments: [...this.state.attachments, ...nextItems].slice(0, 8),
      isAutoPlaying: false,
    });
  }

  getUploadedReferenceImages() {
    return Array.isArray(this._uploadedReferenceImages) ? [...this._uploadedReferenceImages] : [];
  }

  appendUploadedReferenceImages(items = []) {
    if (!Array.isArray(items) || !items.length) return;
    const byId = new Map();
    for (const prev of this._uploadedReferenceImages || []) {
      if (prev?.id && prev?.dataUrl) byId.set(prev.id, prev);
    }
    for (const item of items) {
      if (!item?.dataUrl) continue;
      const id = item.id || `ref-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`;
      byId.set(id, {
        id,
        name: String(item.name || `ref_${byId.size + 1}.jpg`),
        role: String(item.role || 'reference'),
        mimeType: String(item.mimeType || 'image/jpeg'),
        size: Number(item.size || 0),
        dataUrl: String(item.dataUrl),
      });
    }
    this._uploadedReferenceImages = Array.from(byId.values()).slice(0, 8);
    const meta = this._uploadedReferenceImages.map(({ id, name, role, size }) => ({ id, name, role, size }));
    this.setState({
      selectedTemplateId: null,
      exterior: {
        ...this.state.exterior,
        uploadedReferenceMeta: meta,
      },
      feasibilityGate: {
        audited: false,
        approved: false,
        consultationActive: false,
        consultationRound: 0,
        consultationHistory: [],
        spatialContract: null,
        plan2dDataUrl: null,
        circulationValidation: null,
        mode: null,
        userNotes: '',
        awaitingRevisionText: false,
        report: null,
        suggestedAlternativeUrl: null,
      },
    });
  }

  clearUploadedReferenceImages() {
    this._uploadedReferenceImages = [];
    this.setState({
      exterior: {
        ...this.state.exterior,
        uploadedReferenceMeta: [],
      },
    });
  }

  removeAttachment(id) {
    const target = this.state.attachments.find((item) => item.id === id);
    if (target?.previewUrl) URL.revokeObjectURL(target.previewUrl);
    if (Array.isArray(this._uploadedReferenceImages)) {
      this._uploadedReferenceImages = this._uploadedReferenceImages.filter((item) => item.id !== id && item.name !== target?.name);
    }
    this.setState({
      attachments: this.state.attachments.filter((item) => item.id !== id),
      exterior: {
        ...this.state.exterior,
        uploadedReferenceMeta: (this._uploadedReferenceImages || []).map(({ id: rid, name, role, size }) => ({
          id: rid,
          name,
          role,
          size,
        })),
      },
    });
  }

  togglePreference(key) {
    this.setState({
      preferences: {
        ...this.state.preferences,
        [key]: !this.state.preferences[key],
      },
    });
  }

  clearSelectedTemplate() {
    this.setState({
      selectedTemplateId: null,
      activeCategory: null,
      currentIndex: 0,
      isAutoPlaying: this.state.viewMode === 'home',
    });
  }

  focusMessage(messageId) {
    if (!messageId) return;
    const prevNonce = this.state.chatFocus?.nonce || 0;
    this.setState({
      chatFocus: {
        messageId,
        nonce: prevNonce + 1,
      },
    });
  }

  /**
   * Marks specific assistant messages as completed/resolved so old confirmation buttons disable cleanly.
   */
  resolveMessages({ messageId = null, actionKeys = [], selectedOptionId = null } = {}) {
    const keySet = new Set(actionKeys.filter(Boolean));
    let changed = false;
    const nextMessages = this.state.messages.map((m) => {
      if (m.role !== 'assistant' || m.resolved) return m;
      const matchesId = messageId && m.id === messageId;
      const matchesKey = m.actionKey && keySet.has(m.actionKey);
      if (!matchesId && !matchesKey) return m;
      changed = true;
      return {
        ...m,
        resolved: true,
        selectedOptionId: selectedOptionId || m.selectedOptionId || null,
      };
    });
    if (changed) {
      this.setState({ messages: nextMessages });
    }
  }

  /**
   * Converts any user option click / confirmation / template selection into a real user message
   * while disabling the superseded confirmation buttons (prevents duplicate or stale clicks).
   */
  recordUserChoice(text, { sourceMessageId = null, resolvesActionKeys = [], selectedOptionId = null, attachments = [] } = {}) {
    const clean = String(text || '').trim();
    if (!clean) return null;
    if (sourceMessageId) {
      const srcMsg = this.state.messages.find((m) => m.id === sourceMessageId);
      if (srcMsg && srcMsg.resolved) {
        return null;
      }
    }
    if (sourceMessageId || resolvesActionKeys.length > 0) {
      this.resolveMessages({
        messageId: sourceMessageId,
        actionKeys: resolvesActionKeys,
        selectedOptionId,
      });
    }
    // Guard against duplicate user bubbles from repeated clicks on the same button or option
    const msgs = this.state.messages;
    const last = msgs[msgs.length - 1];
    if (last && last.role === 'user' && last.text === clean) {
      return last;
    }
    const prev = msgs[msgs.length - 2];
    if (
      prev &&
      prev.role === 'user' &&
      prev.text === clean &&
      last &&
      last.role === 'assistant' &&
      !last.resolved
    ) {
      this.focusMessage(last.id);
      return prev;
    }
    return this.addUserMessage(clean, Array.isArray(attachments) && attachments.length > 0 ? { attachments } : {});
  }

  addUserMessage(text, extra = {}) {
    const msg = {
      id: `msg_u_${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 5)}`,
      role: 'user',
      text,
      attachments: [],
      timeLabel: nowTimeLabel(),
      ...extra,
    };
    this.setState({ messages: [...this.state.messages, msg] });
    return msg;
  }

  /**
   * Appends an assistant message with semantic actionKey/text deduplication.
   * Restores & focuses existing conversation entries instead of duplicating when
   * clicking buttons, switching stages, or returning to earlier stages.
   */
  addAssistantMessage(text, extra = {}) {
    const actionKey = extra.actionKey || extra.dedupKey || null;
    const cleanText = String(text || '').trim();
    const allowRepeat = Boolean(extra.allowRepeat);

    if (!allowRepeat) {
      if (actionKey) {
        const existingUnresolved = [...this.state.messages]
          .reverse()
          .find((m) => m.role === 'assistant' && m.actionKey === actionKey && !m.resolved);
        if (existingUnresolved) {
          this.focusMessage(existingUnresolved.id);
          return existingUnresolved;
        }

        // Prevent re-appending completed stage/flow/inspector notices on stage switch or revisit
        const isPersistentFlowKey =
          actionKey.startsWith('stage-complete-') ||
          actionKey.startsWith('cadfabric-loaded-') ||
          actionKey.startsWith('sovereign-deliverable-') ||
          actionKey.startsWith('sovereign-complete-') ||
          actionKey.startsWith('s1-') ||
          actionKey.startsWith('s2-2d-') ||
          actionKey.startsWith('s4-') ||
          actionKey.startsWith('s7-') ||
          actionKey.startsWith('s8-') ||
          actionKey.startsWith('s9-');

        if (isPersistentFlowKey) {
          const existingAny = [...this.state.messages]
            .reverse()
            .find((m) => m.role === 'assistant' && m.actionKey === actionKey);
          if (existingAny) {
            this.focusMessage(existingAny.id);
            return existingAny;
          }
        }
      } else if (cleanText) {
        // Without an actionKey, avoid duplicating identical recent assistant messages on repeated clicks
        const recent = this.state.messages.slice(-6).reverse();
        const existingSame = recent.find(
          (m) => m.role === 'assistant' && String(m.text || '').trim() === cleanText
        );
        if (existingSame) {
          this.focusMessage(existingSame.id);
          return existingSame;
        }
      }
    }

    const msg = {
      id: `msg_a_${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 5)}`,
      role: 'assistant',
      text,
      attachments: [],
      timeLabel: nowTimeLabel(),
      resolved: false,
      ...extra,
      actionKey,
    };
    this.setState({ messages: [...this.state.messages, msg] });
    return msg;
  }

  updateMessage(messageId, patch = {}) {
    if (!messageId) return null;
    let updatedMsg = null;
    const nextMessages = this.state.messages.map((m) => {
      if (m.id === messageId) {
        updatedMsg = { ...m, ...patch };
        return updatedMsg;
      }
      return m;
    });
    if (updatedMsg) {
      this.setState({ messages: nextMessages });
    }
    return updatedMsg;
  }

  /**
   * Helper: syncs resolved 11-group template architecture into Stage 02 exterior & 3D Studio materials
   * WITHOUT ever mutating user's confirmed `requirements` (land dimensions, floors, bedrooms, etc.).
   */
  _buildSyncedVisualState(tpl, resolvedArch, prevState, { resetModified = false } = {}) {
    const prevParts = prevState.studio.partMaterials;
    const walls = resolvedArch?.wallsAndPaint;
    const stone = resolvedArch?.stoneAndBrick;
    const louvers = resolvedArch?.woodLouvers;
    const doors = resolvedArch?.doorsAndWindows;
    const railing = resolvedArch?.balconyAndRailing;
    const roof = resolvedArch?.roofAndTerrace;
    const gate = resolvedArch?.gateAndFence;
    const lighting = resolvedArch?.exteriorLighting;
    const greenery = resolvedArch?.greeneryLandscape;

    const nextPartMaterials = {
      ...prevParts,
      walls: {
        ...prevParts.walls,
        materialId: walls?.materialId || prevParts.walls.materialId,
        colorHex: walls?.colorHex || prevParts.walls.colorHex,
      },
      facade: {
        ...prevParts.facade,
        materialId: (louvers?.enabled ? louvers.materialId : stone?.materialId) || prevParts.facade.materialId,
        colorHex: (louvers?.enabled ? louvers.colorHex : stone?.colorHex) || prevParts.facade.colorHex,
      },
      roof: {
        ...prevParts.roof,
        materialId:
          roof?.roofKind === 'japanese' || roof?.roofKind === 'thai'
            ? 'stone-slate'
            : 'metal-titanium',
        colorHex:
          roof?.colorHex ||
          (roof?.roofKind === 'japanese' || roof?.roofKind === 'thai' ? '#3B444E' : '#4A525B'),
      },
      balcony: {
        ...prevParts.balcony,
        materialId: stone?.materialId || prevParts.balcony.materialId,
        colorHex: stone?.colorHex || prevParts.balcony.colorHex,
      },
      mainDoor: {
        ...prevParts.mainDoor,
        colorHex: doors?.frameColorHex || prevParts.mainDoor.colorHex,
      },
      windows: {
        ...prevParts.windows,
        colorHex: doors?.glassTintHex || prevParts.windows.colorHex,
      },
      railing: {
        ...prevParts.railing,
        materialId: railing?.railingType === 'iron-bars' ? 'metal-titanium' : 'glass-lowe',
        colorHex: railing?.railingType === 'iron-bars' ? '#363D44' : '#C2D8E4',
      },
      gateFence: {
        ...prevParts.gateFence,
        colorHex: gate?.colorHex || prevParts.gateFence.colorHex,
      },
    };

    const nextExtras = [];
    if (greenery?.density !== 'minimal') nextExtras.push('balconyGreen');
    if (railing?.railingType !== 'iron-bars') nextExtras.push('glassRailing');
    if (gate?.hasGate) nextExtras.push('modernGate');
    if (lighting?.preset === 'night' || lighting?.hasCoveLed) nextExtras.push('gardenLights');

    const facadeMaterial =
      stone?.materialId === 'brick-arch'
        ? 'Gạch'
        : louvers?.enabled
        ? 'Gỗ'
        : stone?.hasGroundStone
        ? 'Đá'
        : 'Sơn';

    return {
      studio: {
        ...prevState.studio,
        lightingMode: lighting?.preset || prevState.studio.lightingMode,
        ...(resetModified ? { modifiedParts: {} } : {}),
        partMaterials: nextPartMaterials,
      },
      exterior: {
        ...prevState.exterior,
        source: 'template',
        previewTemplateId: tpl.id,
        previewImageUrl: tpl.image,
        previewLabel: `Mẫu thư viện · ${tpl.name}`,
        roofType: roof?.roofTypeLabel || prevState.exterior.roofType,
        facadeMaterial,
        extras: nextExtras,
        ...(resetModified ? { generated3DHash: null, generated2DHash: null } : {}),
      },
    };
  }

  /**
   * Stage 01 End Flow: Customer confirms specs -> AI asks concisely with 2 clear choices.
   */
  confirmStage1Specs() {
    const req = this.state.requirements;
    this.setState({
      completedStages: Array.from(new Set([...this.state.completedStages, 1])).sort((a, b) => a - b),
      stage1Flow: {
        ...this.state.stage1Flow,
        specsConfirmed: true,
        choiceMode: 'choosing',
      },
    });
    this.addAssistantMessage(
      `Đã chốt thông số: ${req.landWidth} × ${req.landLength}m, ${req.floors} tầng, ${req.bedrooms} phòng ngủ, phong cách ${req.style}.\nBạn muốn chọn mẫu có sẵn hay thiết kế theo ý tưởng riêng?`,
      {
        actionKey: 's1-choose-mode',
        choiceButtons: [
          {
            id: 'template',
            label: 'Chọn mẫu có sẵn',
            sub: 'Xem các mẫu phù hợp trong thư viện',
          },
          {
            id: 'custom',
            label: 'Thiết kế theo ý tưởng riêng',
            sub: 'Mô tả hoặc gửi ảnh tham khảo của bạn',
          },
        ],
      }
    );
  }

  /**
   * Stage 01 End Flow: User picks 'template' or 'custom' idea.
   */
  chooseStage1Mode(mode) {
    const req = this.state.requirements;
    if (mode === 'template') {
      const selTpl = this.state.selectedDesignTemplate;
      const keepCustom =
        selTpl &&
        (selTpl.isCustomUpload ||
          selTpl.source === 'custom-upload' ||
          String(selTpl.templateId || '').startsWith('custom-'))
          ? selTpl
          : null;
      const ranked = filterAndRankDesignTemplates(req, {
        houseType: 'all',
        chipId: 'all',
      });
      const first = ranked.items[0] || null;

      this.setState({
        stage1Flow: {
          ...this.state.stage1Flow,
          specsConfirmed: true,
          choiceMode: 'template',
          filterHouseType: 'all',
          filterChip: 'all',
          activeCustomizerPart: 'wallColor',
          showDecompPanel: false,
          zoomTemplateOpen: false,
        },
      });

      if (!keepCustom && first) {
        this.selectStage1DesignTemplate(first.id);
      }

      const activeTpl = keepCustom || first;
      this.addAssistantMessage(
        keepCustom
          ? `Đã giữ ảnh tham khảo tải lên ("${keepCustom.name}") làm mẫu chính cùng ${ranked.items.length} mẫu tham chiếu. Bạn hãy bấm chốt để sang Giai đoạn 2.`
          : `Đây là ${ranked.items.length} mẫu phù hợp với yêu cầu của bạn. Bạn hãy chọn một mẫu ở bên cạnh hoặc nhắn thêm điều chỉnh nếu cần.`,
        {
          actionKey: 's1-template-confirm',
          actionCta: activeTpl
            ? { label: keepCustom ? 'Chốt ảnh tham khảo & sang GĐ 2 →' : 'Chốt mẫu này & sang GĐ 2 →', actionType: 's1-confirm-design-tpl', highlight: Boolean(keepCustom) }
            : null,
        }
      );
      return;
    }

    if (mode === 'custom') {
      this.setState({
        stage1Flow: {
          ...this.state.stage1Flow,
          specsConfirmed: true,
          choiceMode: 'custom',
        },
      });
      this.addAssistantMessage(
        'Bạn hãy mô tả ý tưởng mặt tiền mong muốn (màu sắc, vật liệu, ban công, mái...) hoặc gửi ảnh tham khảo bên dưới.',
        {
          actionKey: 's1-custom-idea',
        }
      );
    }
  }

  /**
   * Selects a template from the dedicated Stage 01 design library (0 AI calls).
   * Preserves confirmed `requirements` untouched and loads its pre-analyzed 11-group architecture.
   */
  selectStage1DesignTemplate(templateId, { preserveEdits = false } = {}) {
    const tpl = findDesignTemplateById(templateId);
    if (!tpl) return null;

    const prevEdits =
      preserveEdits && this.state.selectedDesignTemplate?.templateId === tpl.id
        ? this.state.selectedDesignTemplate.customEdits || {}
        : {};
    const prevNotes =
      preserveEdits && this.state.selectedDesignTemplate?.templateId === tpl.id
        ? this.state.selectedDesignTemplate.editNotes || []
        : [];

    const resolvedArch = resolveTemplateArchitecture(tpl, prevEdits);
    const synced = this._buildSyncedVisualState(tpl, resolvedArch, this.state, { resetModified: !preserveEdits });

    const isCustomUpload = tpl.source === 'custom-upload' || Boolean(tpl.isCustomUpload);
    // Two-way mutual exclusion: choosing a library template clears uploaded user reference photos
    if (!isCustomUpload && (this._uploadedReferenceImages?.length || 0) > 0) {
      this.clearUploadedReferenceImages();
      this.showToast('Đã chuyển sang mẫu thư viện và gỡ ảnh tham khảo cũ để tránh trộn hình khối.');
    }

    const prevHouseType = this.state.requirements?.houseTypeId || '';
    const nextReq = { ...this.state.requirements };
    // Never let a custom-upload placeholder overwrite the user's explicit dimensions/floors/houseType!
    if (!isCustomUpload && tpl.houseType) {
      const defaults = HOUSE_TYPOLOGY_DEFAULTS[tpl.houseType];
      nextReq.houseTypeId = tpl.houseType;
      if (defaults?.holoModelId) {
        nextReq.holoModelId = defaults.holoModelId;
      }
      if (!preserveEdits && tpl.houseType !== prevHouseType && defaults) {
        nextReq.landWidth = defaults.landWidth;
        nextReq.landLength = defaults.landLength;
        nextReq.bedrooms = defaults.bedrooms;
        nextReq.floors = tpl.observedFloors || defaults.floors;
      } else if (!preserveEdits && tpl.observedFloors) {
        nextReq.floors = tpl.observedFloors;
      }
    }

    const changedTpl = this.state.stage1Flow?.previewTemplateId !== tpl.id;
    const nextSelectedTemplateId = isCustomUpload ? null : (tpl.houseType || this.state.selectedTemplateId);
    this.setState({
      selectedTemplateId: nextSelectedTemplateId,
      ...(this.state.currentStage <= 2
        ? {
            projectTitle: isCustomUpload
              ? `Thiết kế tùy chỉnh theo ảnh (${nextReq.landWidth}×${nextReq.landLength}m)`
              : `${tpl.shortName || tpl.name} ${nextReq.landWidth}×${nextReq.landLength}m`,
          }
        : {}),
      requirements: nextReq,
      ...(changedTpl
        ? {
            ...(this.state.currentStage <= 2
              ? {
                  completedStages: (this.state.completedStages || []).filter((s) => Number(s) < 2),
                }
              : {}),
            exterior: {
              ...this.state.exterior,
              phase: this.state.currentStage <= 2 ? '2d' : this.state.exterior?.phase || '2d',
              confirmed: false,
              generated3DHash: null,
              generated2DHash: null,
            },
            cadfabric: {
              ...this.state.cadfabric,
              active: false,
              projectId: null,
              bundle: null,
              preferGlb: false,
            },
          }
        : {}),
      stage1Flow: {
        ...this.state.stage1Flow,
        previewTemplateId: tpl.id,
        introKey: changedTpl ? (this.state.stage1Flow?.introKey || 1) + 1 : this.state.stage1Flow?.introKey || 1,
      },
      selectedDesignTemplate: {
        templateId: tpl.id,
        name: tpl.name,
        shortName: tpl.shortName || tpl.name,
        houseType: tpl.houseType,
        houseTypeLabel: tpl.houseTypeLabel,
        referenceImageUrl: tpl.image,
        source: tpl.source || 'library',
        customFacadeSpec: tpl.customFacadeSpec || null,
        metadata: {
          observedFloors: tpl.observedFloors,
          style: tpl.style,
          styleSub: tpl.styleSub,
          facadeType: tpl.facadeType,
          roofType: tpl.roofType,
          balconyTerrace: tpl.balconyTerrace,
          dominantColors: tpl.dominantColors,
          estimatedMaterials: tpl.estimatedMaterials,
          greeneryLandscape: tpl.greeneryLandscape,
          suitablePurposes: tpl.suitablePurposes,
        },
        architecture: resolvedArch,
        customEdits: prevEdits,
        editNotes: prevNotes,
      },
      ...synced,
    });

    return tpl;
  }

  /**
   * Backward-compatible alias for selecting a Stage 01 template.
   */
  previewStage1Template(templateId) {
    return this.selectStage1DesignTemplate(templateId);
  }

  /**
   * Applies a targeted visual or chat modification to the currently selected Stage 01 template.
   * Modifies ONLY the requested architectural component without resetting the template or requirements.
   */
  updateStage1TemplateEdit(editKey, payload, description = '') {
    const current = this.state.selectedDesignTemplate;
    if (!current) return false;
    const tpl = findDesignTemplateById(current.templateId);
    if (!tpl) return false;

    const nextEdits = {
      ...(current.customEdits || {}),
      [editKey]: payload,
    };
    const nextNotes = description
      ? [...(current.editNotes || []).filter((n) => n !== description), description].slice(-8)
      : current.editNotes || [];

    const resolvedArch = resolveTemplateArchitecture(tpl, nextEdits);
    const synced = this._buildSyncedVisualState(tpl, resolvedArch, this.state);

    this.setState({
      selectedDesignTemplate: {
        ...current,
        architecture: resolvedArch,
        customEdits: nextEdits,
        editNotes: nextNotes,
      },
      ...synced,
    });

    return true;
  }

  /**
   * Applies multiple targeted edits at once (e.g. from a natural-language chat request).
   */
  applyStage1TemplateBatchEdits(editsObj, descriptions = []) {
    const current = this.state.selectedDesignTemplate;
    if (!current) return false;
    const tpl = findDesignTemplateById(current.templateId);
    if (!tpl) return false;

    const nextEdits = {
      ...(current.customEdits || {}),
      ...(editsObj || {}),
    };
    const nextNotes = [
      ...(current.editNotes || []),
      ...descriptions.filter((d) => !(current.editNotes || []).includes(d)),
    ].slice(-10);

    const resolvedArch = resolveTemplateArchitecture(tpl, nextEdits);
    const synced = this._buildSyncedVisualState(tpl, resolvedArch, this.state);

    this.setState({
      selectedDesignTemplate: {
        ...current,
        architecture: resolvedArch,
        customEdits: nextEdits,
        editNotes: nextNotes,
      },
      ...synced,
    });

    return true;
  }

  /**
   * Resets user visual edits back to the selected template's original pre-analyzed state.
   */
  resetStage1TemplateEdits() {
    const current = this.state.selectedDesignTemplate;
    if (!current) return;
    this.selectStage1DesignTemplate(current.templateId, { preserveEdits: false });
    this.showToast('Đã khôi phục thông số gốc của mẫu nhà.');
  }

  /**
   * Selects a newly uploaded & analyzed custom user reference template inside Stage 01.
   * Two-way mutual exclusion: uploading user photos cancels any stock library template
   * and switches cleanly to custom user design mode without prematurely overwriting specs or messages.
   */
  applyUploadedDesignTemplate(customTpl) {
    if (!customTpl) return;
    this.setState({
      selectedTemplateId: null,
      stage1Flow: {
        ...this.state.stage1Flow,
        specsConfirmed: true,
        choiceMode: 'custom',
        filterHouseType: 'all',
        filterChip: 'all',
        showDecompPanel: true,
      },
    });
    this.selectStage1DesignTemplate(customTpl.id);
  }

  /**
   * Saves non-sensitive project design state right before login or payment so work is never lost.
   */
  saveProjectCheckpoint(pendingResumeAction = null) {
    const s = this.state;
    const nextPending = pendingResumeAction !== null ? pendingResumeAction : s.pendingResumeAction;
    if (pendingResumeAction !== null) {
      this.setState({ pendingResumeAction: nextPending });
    }
    projectCheckpointService.save({
      projectCode: s.projectCode,
      projectTitle: s.projectTitle,
      currentStage: s.currentStage,
      completedStages: s.completedStages,
      stage1Flow: s.stage1Flow,
      requirements: s.requirements,
      selectedDesignTemplate: s.selectedDesignTemplate,
      exterior: s.exterior,
      budget: s.budget,
      pendingResumeAction: nextPending,
    });
  }

  /**
   * Checks whether the active project has the Full Design Package (GĐ 05–10) unlocked.
   */
  hasCurrentProjectFullPackage() {
    const acc = this.state.account || {};
    const projectIds = Array.isArray(acc.fullPackageProjectIds) ? acc.fullPackageProjectIds : [];
    return Boolean(acc.fullPackageActive || projectIds.includes(this.state.projectCode));
  }

  /**
   * Syncs authoritative credit & entitlement snapshot returned by backend /api/auth/* or /api/billing/*.
   */
  syncAccountFromBackend(user, { resetGuestWorkspace = false } = {}) {
    if (!user) return;
    const prevEmail = String(this.state.account?.email || '').trim().toLowerCase();
    const nextEmail = String(user.email || '').trim().toLowerCase();
    const switchedAccount = Boolean(prevEmail && nextEmail && prevEmail !== nextEmail);
    const isUnconfirmedGuestDraft =
      !prevEmail &&
      Number(this.state.currentStage || 1) <= 1 &&
      (!Array.isArray(this.state.completedStages) || this.state.completedStages.length === 0) &&
      !this.state.cadfabric?.active;
    const shouldResetWorkspace = switchedAccount || Boolean(resetGuestWorkspace) || isUnconfirmedGuestDraft;
    if (shouldResetWorkspace) {
      this._cancelAllPersistTimers();
      projectPersistenceService.clearSnapshot?.();
    }

    const credits = Math.max(0, Math.round(Number(user.credits) || 0));
    const heldCredits = Math.max(0, Math.round(Number(user.heldCredits) || 0));
    const availableCredits =
      user.availableCredits !== undefined
        ? Math.max(0, Math.round(Number(user.availableCredits) || 0))
        : Math.max(0, credits - heldCredits);
    const fullPackageProjectIds = Array.isArray(user.fullPackageProjectIds)
      ? user.fullPackageProjectIds
      : this.state.account.fullPackageProjectIds || [];
    const fullPackageActive = Boolean(
      user.fullPackageActive || fullPackageProjectIds.includes(this.state.projectCode)
    );

    this.setState({
      ...(shouldResetWorkspace
        ? {
            currentStage: 1,
            completedStages: [],
            staleStages: [],
            stageMode: 'editing',
            designProgress: 0,
            projectCode: `ARC-${Math.floor(100000 + Math.random() * 899999)}`,
            projectTitle: 'Nhà phố 3 tầng hiện đại',
            selectedTemplateId: null,
            selectedDesignTemplate: null,
            messages: [],
            savedProjects: [],
            trashedProjects: [],
            versions: [],
            undoStack: [],
            redoStack: [],
            cadfabric: { active: false, projectId: null, rev: 'rev1', bundle: null, preferGlb: false },
          }
        : {}),
      credits,
      heldCredits,
      availableCredits,
      creditsVnd: credits * CREDIT_POLICY_CONFIG.creditToVndRate,
      account: {
        ...this.state.account,
        isRegistered: true,
        email: user.email || this.state.account.email,
        phone: user.phone || this.state.account.phone || '',
        signupBonusClaimed: Boolean(user.signupBonusGranted || this.state.account.signupBonusClaimed),
        fullPackageActive,
        fullPackageProjectIds,
        otpMode: user.otpMode || this.state.account.otpMode || 'demo',
        paymentGatewayMode: user.paymentGatewayMode || this.state.account.paymentGatewayMode || 'demo',
        chargedTaskIds: Array.isArray(user.chargedTaskIds)
          ? user.chargedTaskIds
          : this.state.account.chargedTaskIds || [],
      },
    });
  }

  /**
   * Unified deduplicated login prompt for any account-gated action (Stage 02 3D build or Stages 03–10).
   * Never switches stage, never creates duplicate prompts, and always remembers the latest pending task to resume.
   */
  postStageLoginPrompt({ stageId = 3, reason = 'stage', targetTab = null } = {}) {
    const safeStage = Math.max(2, Math.min(10, Number(stageId) || 3));
    const resumePayload =
      reason === 'stage2-3d'
        ? { type: 'stage2-3d', stageId: 2 }
        : { type: 'stage-go', stageId: safeStage, targetTab: targetTab || null };

    this.saveProjectCheckpoint(resumePayload);

    // If an inline OTP/login form is already open in chat, reuse & focus it (ZERO duplicates)
    const existingOpenAuth = [...this.state.messages]
      .reverse()
      .find((m) => m.inlineAuthCard && m.inlineAuthCard.step !== 'completed');
    if (existingOpenAuth) {
      this.focusMessage(existingOpenAuth.id);
      return existingOpenAuth;
    }

    // If an unresolved login prompt already exists in chat, reuse & focus it (ZERO duplicates)
    const existingLoginPrompt = [...this.state.messages]
      .reverse()
      .find(
        (m) =>
          m.role === 'assistant' &&
          !m.resolved &&
          (m.actionKey === 'login-required-gate' ||
            m.actionKey === 'login-stage2-3d' ||
            m.actionKey === 'login-stage5')
      );
    if (existingLoginPrompt) {
      this.focusMessage(existingLoginPrompt.id);
      return existingLoginPrompt;
    }

    const stageMeta = WORKFLOW_STAGES[safeStage - 1];
    const promptText =
      reason === 'stage2-3d'
        ? 'Phương án thiết kế đã sẵn sàng. Hãy tạo tài khoản để nhận 500.000đ tín dụng thiết kế miễn phí và khám phá ngôi nhà của bạn trong không gian 3D.'
        : `Giai đoạn ${stageMeta?.code || String(safeStage).padStart(2, '0')} (${stageMeta?.title || ''}) yêu cầu tài khoản. Hãy tạo tài khoản hoặc đăng nhập để mở khóa và tiếp tục.`;

    return this.addAssistantMessage(promptText, {
      actionKey: 'login-required-gate',
      actionButtons: [
        {
          id: 'register',
          label: 'Tạo tài khoản & nhận 500.000đ →',
          actionType: 'inline-auth-register',
          highlight: true,
        },
        {
          id: 'login',
          label: 'Đã có tài khoản',
          actionType: 'inline-auth-login',
          highlight: false,
        },
      ],
    });
  }

  /**
   * Section 6.2: Stage 02 pre-3D account prompt (delegates to unified deduplicated gate).
   */
  postStage2LoginPrompt() {
    return this.postStageLoginPrompt({ stageId: 2, reason: 'stage2-3d' });
  }

  /**
   * Login prompt for locked stages 03–10 (delegates to unified deduplicated gate).
   */
  postStage5LoginPrompt(targetStageId = 5) {
    return this.postStageLoginPrompt({ stageId: targetStageId, reason: 'stage' });
  }

  /**
   * Deduplicated chat prompt when an authenticated user clicks Stage 03–10
   * before completing & confirming Stage 02 3D exterior.
   */
  postStage2ConfirmRequiredPrompt(targetStageId = 3) {
    const ext = this.state.exterior || {};
    const stageMeta = WORKFLOW_STAGES[Math.max(0, Math.min(9, Number(targetStageId) - 1))];
    const targetLabel = stageMeta ? `${stageMeta.code}. ${stageMeta.title}` : 'Giai đoạn tiếp theo';

    if (ext.phase !== '3d') {
      return this.addAssistantMessage(
        `Để mở khóa ${targetLabel} và các giai đoạn 03–10, vui lòng dựng mô hình 3D và xác nhận phương án ngoại thất ở Giai đoạn 02.`,
        {
          actionKey: 's2-need-3d-before-unlock',
          actionCta: {
            label: `Bắt đầu dựng 3D (${CREDIT_POLICY_CONFIG.stage2Build3DCostCredits} credit) →`,
            actionType: 's2-start-3d',
            highlight: true,
          },
        }
      );
    }

    return this.addAssistantMessage(
      `Mô hình ngoại thất 3D đang chờ xác nhận. Vui lòng bấm “Xác nhận ngoại thất & ước tính ngân sách” để chốt phương án và mở khóa ${targetLabel} (GĐ 03–10).`,
      {
        actionKey: 's2-need-confirm-before-unlock',
        actionCta: {
          label: 'Xác nhận ngoại thất & ước tính ngân sách',
          actionType: 's2-confirm-exterior',
          highlight: true,
        },
      }
    );
  }

  /**
   * Confirms Stage 02 3D exterior, unlocks Stages 03–10, and synchronizes Stage 03 budget.
   */
  confirmStage2Exterior() {
    if (!this.isAuthenticated()) {
      this.postStage2LoginPrompt();
      return false;
    }
    const ext = this.state.exterior || {};
    if (ext.phase !== '3d') {
      this.postStage2ConfirmRequiredPrompt(3);
      return false;
    }
    const completed = Array.from(new Set([...this.state.completedStages, 2])).sort((a, b) => a - b);
    this.resolveMessages({
      actionKeys: ['stage-complete-2-3d', 's2-need-confirm-before-unlock', 's2-need-3d-before-unlock'],
    });
    this.setState({
      completedStages: completed,
      exterior: {
        ...ext,
        confirmed: true,
        orbit360: false,
      },
    });
    return true;
  }

  /**
   * Asks for supplementary input in chat when user jumps directly to a stage with incomplete upstream data.
   * Never locks or blocks navigation; strictly deduplicated per stage.
   */
  postMissingStageInputPrompt(stageId) {
    const id = Number(stageId) || 1;
    const missing = [];
    const req = this.state.requirements || {};
    if (!this.state.stage1Flow?.specsConfirmed) {
      missing.push(
        `thông số khu đất/công năng (hiện tạm dùng ${req.landWidth || 5}×${req.landLength || 20}m, ${req.floors || 3} tầng, ${req.bedrooms || 3} phòng ngủ)`
      );
    }
    if (id >= 3 && !this.state.exterior?.generated3DHash && this.state.exterior?.phase !== '3d') {
      missing.push('phương án ngoại thất 3D ở bước 02');
    }
    if (id >= 5 && !this.state.completedStages.includes(4)) {
      missing.push('xác nhận mặt bằng công năng ở bước 04');
    }
    if (missing.length === 0) return;

    const stageMeta = WORKFLOW_STAGES[id - 1];
    const stageTitle = stageMeta ? `${stageMeta.code}. ${stageMeta.title}` : `Giai đoạn ${id}`;
    this.addAssistantMessage(
      `Bạn đang mở nhanh ${stageTitle}. Để kết quả chính xác nhất, bạn có thể bổ sung trực tiếp trong chat: ${missing.join('; ')}. Bạn vẫn có thể xem và thao tác tự do ngay bây giờ.`,
      {
        actionKey: `missing-stage-input-${id}`,
      }
    );
  }

  /**
   * Posts a single deduplicated inline chat prompt offering to create a missing 2D or 3D output
   * when the user switches view mode before that output exists.
   */
  postCreateMissingViewPrompt({ mode = '3d', stageId = this.state.currentStage } = {}) {
    const normalizedMode = mode === '2d' ? '2d' : '3d';
    const id = Number(stageId) || 2;
    if (normalizedMode === '3d') {
      this.addAssistantMessage(
        'Mô hình 3D của phương án này chưa được tạo. Bạn muốn AI dựng mô hình 3D ngay từ dữ liệu hiện tại không?',
        {
          actionKey: `missing-view-3d-s${id}`,
          actionCta: {
            label: `Tạo mô hình 3D ngay (${CREDIT_POLICY_CONFIG.stage2Build3DCostCredits} credit) →`,
            actionType: 's2-start-3d',
            highlight: true,
          },
        }
      );
      return;
    }
    this.addAssistantMessage(
      'Bản vẽ mặt bằng 2D chưa được khởi tạo cho phương án này. Bạn muốn AI tạo mặt bằng 2D ngay không?',
      {
        actionKey: `missing-view-2d-s${id}`,
        actionCta: {
          label: 'Tạo bản vẽ 2D ngay →',
          actionType: 'create-missing-2d',
          highlight: true,
        },
      }
    );
  }

  /**
   * Updates Stage 02 3D exterior parameters with undo support and live budget sync.
   */
  updateExteriorConfig(patch, undoLabel = 'Chỉnh sửa ngoại thất 3D') {
    this.pushUndo(undoLabel);
    const nextExterior = {
      ...this.state.exterior,
      ...patch,
    };
    const nextBim =
      patch.balconyDepth !== undefined
        ? {
            ...this.state.bim,
            params: {
              ...this.state.bim.params,
              balconyDepth: Number(patch.balconyDepth) || 1.2,
            },
          }
        : patch.doorSize !== undefined
        ? {
            ...this.state.bim,
            params: {
              ...this.state.bim.params,
              mainDoorWidth: patch.doorSize === 'large' ? 3.2 : patch.doorSize === 'small' ? 1.8 : 2.6,
            },
          }
        : this.state.bim;

    this.setState({
      exterior: nextExterior,
      bim: nextBim,
    });
    this.markDownstreamStale(2);
  }

  addExteriorTree() {
    const trees = Array.isArray(this.state.exterior?.trees) ? [...this.state.exterior.trees] : [];
    if (trees.length >= 8) {
      this.showToast('Đã đạt tối đa 8 cây xanh trong khuôn viên sân vườn.');
      return false;
    }
    const presets = [
      { x: 0.02, z: 0.72, scale: 0.92 },
      { x: -0.44, z: 0.15, scale: 0.9 },
      { x: 0.44, z: 0.18, scale: 0.95 },
      { x: 0.36, z: -0.68, scale: 1.0 },
      { x: -0.18, z: 0.76, scale: 0.84 },
    ];
    const spot = presets[trees.length % presets.length];
    this.pushUndo('Thêm cây xanh cảnh quan');
    const nextTree = {
      id: `tree-${Date.now().toString(36)}`,
      label: `Cây xanh #${trees.length + 1}`,
      x: spot.x,
      z: spot.z,
      scale: spot.scale,
    };
    const nextTrees = [...trees, nextTree];
    this.setState({
      exterior: {
        ...this.state.exterior,
        trees: nextTrees,
        selectedTreeIndex: nextTrees.length - 1,
      },
    });
    this.markDownstreamStale(2);
    return true;
  }

  removeExteriorTree(index = null) {
    const trees = Array.isArray(this.state.exterior?.trees) ? [...this.state.exterior.trees] : [];
    if (trees.length === 0) {
      this.showToast('Hiện không còn cây xanh nào để xóa.');
      return false;
    }
    const targetIdx =
      index !== null && index >= 0 && index < trees.length
        ? index
        : Math.min(trees.length - 1, Math.max(0, Number(this.state.exterior?.selectedTreeIndex) || 0));
    this.pushUndo('Xóa cây xanh cảnh quan');
    const nextTrees = trees.filter((_, i) => i !== targetIdx);
    this.setState({
      exterior: {
        ...this.state.exterior,
        trees: nextTrees,
        selectedTreeIndex: Math.max(0, Math.min(targetIdx, nextTrees.length - 1)),
      },
    });
    this.markDownstreamStale(2);
    return true;
  }

  moveExteriorTree(dx = 0, dz = 0, presetPos = null) {
    const trees = Array.isArray(this.state.exterior?.trees) ? [...this.state.exterior.trees] : [];
    if (trees.length === 0) {
      this.showToast('Hãy thêm ít nhất 1 cây xanh trước khi di chuyển.');
      return false;
    }
    const idx = Math.min(trees.length - 1, Math.max(0, Number(this.state.exterior?.selectedTreeIndex) || 0));
    const cur = trees[idx];
    let nextX = cur.x + dx;
    let nextZ = cur.z + dz;
    if (presetPos === 'front-left') {
      nextX = -0.4;
      nextZ = 0.68;
    } else if (presetPos === 'front-center') {
      nextX = 0.0;
      nextZ = 0.76;
    } else if (presetPos === 'front-right') {
      nextX = 0.4;
      nextZ = 0.68;
    } else if (presetPos === 'rear') {
      nextX = -0.34;
      nextZ = -0.68;
    }
    nextX = Math.max(-0.46, Math.min(0.46, Number(nextX.toFixed(2))));
    nextZ = Math.max(-0.82, Math.min(0.84, Number(nextZ.toFixed(2))));
    this.pushUndo('Di chuyển vị trí cây xanh');
    trees[idx] = { ...cur, x: nextX, z: nextZ };
    this.setState({
      exterior: {
        ...this.state.exterior,
        trees,
      },
    });
    return true;
  }

  /**
   * Evaluates Stage 02 3D chat prompts:
   * - Major architectural changes trigger constraint validation (floors, land dimensions, setback, budget) before applying.
   * - Contextual part edits apply immediately to 3D exterior state and sync Stage 03 budget.
   */
  evaluateStage2ChatPrompt(text) {
    const lower = String(text || '').toLowerCase();
    const req = this.state.requirements;
    const ext = this.state.exterior;
    const selectedPart = this.state.studio?.selectedPart || 'facade';

    // 1. Detect major architectural / structural changes requiring constraint checks
    const floorReqMatch = lower.match(/(?:tăng|lên|thêm|đổi thành|xây|sửa thành)\s*(\d+)\s*tầng|thêm\s*1\s*tầng|thêm\s*tầng/);
    const addBasement = lower.includes('tầng hầm') || lower.includes('bán hầm');
    const addElevator = lower.includes('thang máy');
    const wideBalconyMatch = lower.match(/ban công\s*(?:rộng|vươn|dài)\s*(\d+(?:[.,]\d+)?)\s*m/);
    const dimReqMatch = lower.match(/(?:mở rộng|đổi đất|ngang)\s*(\d+(?:[.,]\d+)?)\s*m?\s*(?:[x×*]|dài)\s*(\d+(?:[.,]\d+)?)/);

    if (floorReqMatch || addBasement || addElevator || (wideBalconyMatch && parseFloat(wideBalconyMatch[1].replace(',', '.')) > 1.5) || dimReqMatch) {
      const checks = [];
      const pendingPatch = { requirements: {}, exterior: {} };
      let summary = '';

      if (floorReqMatch) {
        const requestedFloors = floorReqMatch[1] ? parseInt(floorReqMatch[1], 10) : req.floors + 1;
        const clampedFloors = Math.max(1, Math.min(6, requestedFloors));
        const budgetDeltaM = Math.round((clampedFloors - req.floors) * (req.landWidth * req.landLength * 0.6 * 7.2));
        pendingPatch.requirements.floors = clampedFloors;
        summary = `Thay đổi quy mô từ ${req.floors} tầng → ${clampedFloors} tầng`;
        checks.push(
          requestedFloors > 6
            ? `• Ràng buộc chiều cao: khu đất ${req.landWidth}×${req.landLength}m giới hạn tối đa 6 tầng (đã hiệu chỉnh về 6 tầng).`
            : `• Quy mô tầng: ${clampedFloors} tầng hợp lệ với lộ giới & chiều rộng đất ${req.landWidth}m.`
        );
        checks.push(
          `• Tác động kết cấu & ngân sách: dự kiến ${budgetDeltaM >= 0 ? '+' : ''}${budgetDeltaM} triệu đồng, cần kiểm tra lại móng.`
        );
      }

      if (wideBalconyMatch) {
        const reqDepth = parseFloat(wideBalconyMatch[1].replace(',', '.'));
        const safeDepth = Math.min(1.5, Math.max(0.8, reqDepth));
        pendingPatch.exterior.balconyDepth = safeDepth;
        summary = summary ? `${summary}; mở rộng ban công ${safeDepth}m` : `Mở rộng ban công ra ${safeDepth}m`;
        checks.push(
          reqDepth > 1.5
            ? `• Ràng buộc lộ giới: ban công không vượt quá 1,5m so với chỉ giới xây dựng (tự động giới hạn về 1,5m).`
            : `• Độ vươn ban công ${safeDepth}m đạt chuẩn an toàn kết cấu console.`
        );
      }

      if (dimReqMatch) {
        const newW = Math.max(3.5, Math.min(25, parseFloat(dimReqMatch[1].replace(',', '.'))));
        const newL = Math.max(6, Math.min(40, parseFloat(dimReqMatch[2].replace(',', '.'))));
        pendingPatch.requirements.landWidth = newW;
        pendingPatch.requirements.landLength = newL;
        summary = summary ? `${summary}; diện tích đất ${newW}×${newL}m` : `Điều chỉnh kích thước đất sang ${newW}×${newL}m`;
        checks.push(`• Kiểm tra ranh giới đất: diện tích mới ${Math.round(newW * newL)}m² sẽ dựng lại toàn bộ khối 3D & dự toán.`);
      }

      if (addBasement) {
        summary = summary ? `${summary}; bổ sung tầng hầm` : 'Bổ sung tầng hầm để xe';
        pendingPatch.exterior.extras = Array.from(new Set([...(ext.extras || []), 'basement']));
        checks.push('• Ràng buộc kết cấu: tầng hầm tăng chi phí móng/chống thấm khoảng +320 – 450 triệu và yêu cầu khảo sát địa chất.');
      }

      if (addElevator) {
        summary = summary ? `${summary}; tích hợp thang máy` : 'Tích hợp hố thang máy gia đình';
        pendingPatch.exterior.extras = Array.from(new Set([...(ext.extras || []), 'elevator']));
        checks.push('• Ràng buộc công năng: cần lõi kỹ thuật ~1,6×1,6m xuyên tầng và tăng dự toán khoảng +380 triệu.');
      }

      const changeId = `major-${Date.now().toString(36)}`;
      this.setState({
        exterior: {
          ...this.state.exterior,
          pendingMajorChange: { id: changeId, summary, pendingPatch },
        },
      });

      return {
        isMajor: true,
        changeId,
        text: `Kiểm tra ràng buộc kiến trúc trước khi áp dụng (${summary}):\n${checks.join('\n')}\nBạn có muốn áp dụng thay đổi lớn này vào mô hình 3D ngoại thất không?`,
      };
    }

    // 2. Direct contextual edits on 3D exterior parts
    const appliedNotes = [];
    let touchedPart = selectedPart;
    const extPatch = {};

    // Roof
    if (lower.includes('mái thái')) {
      extPatch.roofType = 'Mái Thái';
      touchedPart = 'roof';
      appliedNotes.push('đổi sang Mái Thái');
    } else if (lower.includes('mái nhật')) {
      extPatch.roofType = 'Mái Nhật';
      touchedPart = 'roof';
      appliedNotes.push('đổi sang Mái Nhật');
    } else if (lower.includes('pergola') || lower.includes('mái lam')) {
      extPatch.roofType = 'Mái Pergola';
      touchedPart = 'roof';
      appliedNotes.push('đổi sang Mái Pergola');
    } else if (lower.includes('mái bằng')) {
      extPatch.roofType = 'Mái bằng hiện đại';
      touchedPart = 'roof';
      appliedNotes.push('đổi sang Mái bằng hiện đại');
    }

    // Railing
    if (lower.includes('lan can sắt') || lower.includes('lan can kim loại')) {
      extPatch.railingType = 'iron-bars';
      touchedPart = 'railing';
      appliedNotes.push('đổi lan can sắt');
    } else if (lower.includes('lan can gỗ')) {
      extPatch.railingType = 'wood-slats';
      touchedPart = 'railing';
      appliedNotes.push('đổi lan can gỗ');
    } else if (lower.includes('lan can kính')) {
      extPatch.railingType = 'glass';
      touchedPart = 'railing';
      appliedNotes.push('đổi lan can kính');
    }

    // Balcony
    if (lower.includes('ban công cong') || lower.includes('bo cong')) {
      extPatch.balconyStyle = 'curved';
      touchedPart = 'balcony';
      appliedNotes.push('đổi ban công bo cong');
    } else if (lower.includes('ban công bồn cây') || lower.includes('ban công cây')) {
      extPatch.balconyStyle = 'planter';
      touchedPart = 'balcony';
      appliedNotes.push('đổi ban công bồn cây viền');
    } else if (lower.includes('ban công lõm')) {
      extPatch.balconyStyle = 'recessed';
      touchedPart = 'balcony';
      appliedNotes.push('đổi ban công lõm');
    }

    // Main Door
    if (lower.includes('cửa vòm') && !lower.includes('cửa sổ')) {
      extPatch.doorStyle = 'arched';
      touchedPart = 'mainDoor';
      appliedNotes.push('đổi cửa đi dáng vòm');
    } else if (lower.includes('cửa xoay') || lower.includes('pivot')) {
      extPatch.doorStyle = 'wood-pivot';
      extPatch.doorMaterial = 'Gỗ tự nhiên';
      touchedPart = 'mainDoor';
      appliedNotes.push('đổi cửa chính gỗ xoay Pivot');
    } else if (lower.includes('cửa gỗ') && !lower.includes('cửa sổ')) {
      extPatch.doorMaterial = 'Gỗ tự nhiên';
      touchedPart = 'mainDoor';
      this.applyPartMaterial('mainDoor', { materialId: 'wood-walnut', colorHex: '#8C623D', roughness: 0.56 }, 'Đổi cửa gỗ qua chat');
      appliedNotes.push('đổi chất liệu cửa đi gỗ tự nhiên');
    } else if (lower.includes('cửa nhôm')) {
      extPatch.doorMaterial = 'Nhôm kính';
      touchedPart = 'mainDoor';
      this.applyPartMaterial('mainDoor', { materialId: 'alu-black', colorHex: '#333A42', roughness: 0.32 }, 'Đổi cửa nhôm kính qua chat');
      appliedNotes.push('đổi chất liệu cửa đi nhôm kính');
    }
    if ((lower.includes('cửa đi') || lower.includes('cửa chính')) && lower.includes('trái')) {
      extPatch.doorPosition = 'left';
      touchedPart = 'mainDoor';
      appliedNotes.push('dịch cửa đi sang trái');
    } else if ((lower.includes('cửa đi') || lower.includes('cửa chính')) && lower.includes('phải')) {
      extPatch.doorPosition = 'right';
      touchedPart = 'mainDoor';
      appliedNotes.push('dịch cửa đi sang phải');
    } else if ((lower.includes('cửa đi') || lower.includes('cửa chính')) && lower.includes('giữa')) {
      extPatch.doorPosition = 'center';
      touchedPart = 'mainDoor';
      appliedNotes.push('căn cửa đi vào giữa');
    }

    // Windows
    if (lower.includes('thêm cửa sổ')) {
      extPatch.windowCount = Math.min(6, (Number(ext.windowCount) || 3) + 1);
      touchedPart = 'windows';
      appliedNotes.push(`thêm cửa sổ (${extPatch.windowCount} ô)`);
    } else if (lower.includes('xóa cửa sổ') || lower.includes('bớt cửa sổ')) {
      extPatch.windowCount = Math.max(1, (Number(ext.windowCount) || 3) - 1);
      touchedPart = 'windows';
      appliedNotes.push(`giảm còn ${extPatch.windowCount} cửa sổ`);
    }
    if (lower.includes('cửa sổ vòm')) {
      extPatch.windowStyle = 'arched';
      touchedPart = 'windows';
      appliedNotes.push('đổi mẫu cửa sổ vòm');
    } else if (lower.includes('kính tràn') || lower.includes('cửa sổ lớn')) {
      extPatch.windowStyle = 'full-height';
      extPatch.windowSize = 'large';
      touchedPart = 'windows';
      appliedNotes.push('đổi cửa sổ kính lớn tràn tầng');
    }

    // Gate & fence
    if (lower.includes('bỏ cổng') || lower.includes('không cổng')) {
      extPatch.gateStyle = 'open-none';
      touchedPart = 'gateFence';
      appliedNotes.push('mở thoáng không dùng cổng');
    } else if (lower.includes('cổng gỗ') || lower.includes('hàng rào gỗ')) {
      extPatch.gateStyle = 'wood-steel';
      touchedPart = 'gateFence';
      appliedNotes.push('đổi cổng khung thép ốp gỗ');
    } else if (lower.includes('cổng tường kín') || lower.includes('hàng rào kín')) {
      extPatch.gateStyle = 'minimal-solid';
      touchedPart = 'gateFence';
      appliedNotes.push('đổi hàng rào tối giản kín');
    }

    // Garden / Trees
    if (lower.includes('thêm cây')) {
      this.addExteriorTree();
      touchedPart = 'garden';
      appliedNotes.push('thêm cây xanh sân vườn');
    } else if (lower.includes('xóa cây') || lower.includes('bớt cây')) {
      this.removeExteriorTree();
      touchedPart = 'garden';
      appliedNotes.push('bớt 1 cây xanh');
    } else if (lower.includes('chuyển cây') || lower.includes('di chuyển cây')) {
      const preset = lower.includes('phải') ? 'front-right' : lower.includes('sau') ? 'rear' : lower.includes('giữa') ? 'front-center' : 'front-left';
      this.moveExteriorTree(0, 0, preset);
      touchedPart = 'garden';
      appliedNotes.push('di chuyển vị trí cây xanh');
    }

    // Paint colors by area
    const colorMap = [
      { keys: ['trắng', 'ngọc trai'], hex: '#F3EFE8', paintId: 'pearl', label: 'Trắng ngọc trai' },
      { keys: ['kem', 'be', 'ấm'], hex: '#E8DEC9', paintId: 'champagne', label: 'Kem ấm Champagne' },
      { keys: ['xám đậm', 'ghi đậm', 'đen', 'than'], hex: '#505860', paintId: 'slate', label: 'Xám Slate đậm' },
      { keys: ['xám', 'ghi'], hex: '#BAC2C9', paintId: 'titanium', label: 'Xám Titanium' },
      { keys: ['xanh', 'rêu', 'olive'], hex: '#7A8C78', paintId: 'sage', label: 'Xanh Olive nhạt' },
      { keys: ['nâu', 'đất'], hex: '#A47B5B', paintId: 'earth', label: 'Nâu đất ấm' },
    ];
    for (const c of colorMap) {
      if (c.keys.some((k) => lower.includes(k))) {
        const targetRegion = lower.includes('mái')
          ? 'roof'
          : lower.includes('cổng') || lower.includes('rào')
          ? 'gateFence'
          : lower.includes('mặt tiền')
          ? 'facade'
          : lower.includes('tường')
          ? 'walls'
          : selectedPart;
        this.applyPartMaterial(targetRegion, { colorHex: c.hex }, `Đổi màu ${c.label}`);
        if (targetRegion === 'walls') extPatch.paintId = c.paintId;
        touchedPart = targetRegion;
        appliedNotes.push(`đổi màu ${c.label}`);
        break;
      }
    }

    // Materials (Sơn, Gỗ, Đá, Kính, Gạch) applied to active or named region
    const matRegion = lower.includes('mái')
      ? 'roof'
      : lower.includes('cổng') || lower.includes('rào')
      ? 'gateFence'
      : lower.includes('mặt tiền')
      ? 'facade'
      : lower.includes('tường')
      ? 'walls'
      : lower.includes('ban công')
      ? 'balcony'
      : selectedPart;
    if (lower.includes('đá') || lower.includes('marble')) {
      extPatch.facadeMaterial = 'Đá tự nhiên';
      this.applyPartMaterial(matRegion, { materialId: 'stone-travertine', colorHex: '#D8CAB6', roughness: 0.68 }, 'Đổi vật liệu đá qua chat');
      touchedPart = matRegion;
      appliedNotes.push('áp vật liệu đá tự nhiên');
    } else if (lower.includes('gỗ') && !lower.includes('cửa') && !lower.includes('lan can') && !lower.includes('cổng')) {
      extPatch.facadeMaterial = 'Gỗ nhựa';
      this.applyPartMaterial(matRegion, { materialId: 'wood-oak', colorHex: '#C59A6C', roughness: 0.54 }, 'Đổi vật liệu gỗ qua chat');
      touchedPart = matRegion;
      appliedNotes.push('áp vật liệu gỗ');
    } else if (lower.includes('gạch')) {
      extPatch.facadeMaterial = 'Gạch thẻ';
      this.applyPartMaterial(matRegion, { materialId: 'brick-arch', colorHex: '#B6785D', roughness: 0.82 }, 'Đổi vật liệu gạch qua chat');
      touchedPart = matRegion;
      appliedNotes.push('áp vật liệu gạch');
    } else if (lower.includes('kính') && !lower.includes('cửa') && !lower.includes('lan can')) {
      this.applyPartMaterial(matRegion, { materialId: 'glass-lowe', colorHex: '#A7C3D6', roughness: 0.08, metalness: 0.22 }, 'Đổi vật liệu kính qua chat');
      touchedPart = matRegion;
      appliedNotes.push('áp vật liệu kính');
    }

    if (Object.keys(extPatch).length > 0) {
      this.updateExteriorConfig(extPatch, 'Chỉnh sửa ngoại thất 3D qua chat');
    }
    if (touchedPart && touchedPart !== this.state.studio?.selectedPart) {
      this.updateStudio({ selectedPart: touchedPart });
    }

    const budget = this.getComputedBudget();
    const minStr = `${(budget.minM / 1000).toFixed(2).replace('.', ',')} tỷ`;
    const maxStr = `${(budget.maxM / 1000).toFixed(2).replace('.', ',')} tỷ`;

    return {
      isMajor: false,
      touchedPart,
      text:
        appliedNotes.length > 0
          ? `Đã cập nhật trực tiếp trên mô hình 3D: ${appliedNotes.join(', ')}. Ngân sách đồng bộ hiện tại: ${minStr} – ${maxStr}.`
          : `Đã áp dụng điều chỉnh lên bộ phận đang chọn trên mô hình 3D ngoại thất. Bạn có thể tiếp tục tinh chỉnh hoặc xác nhận để sang ước tính ngân sách.`,
    };
  }

  applyPendingMajorExteriorChange() {
    const pending = this.state.exterior?.pendingMajorChange;
    if (!pending) return false;
    this.pushUndo(`Áp dụng thay đổi lớn: ${pending.summary}`);
    const nextReq = {
      ...this.state.requirements,
      ...(pending.pendingPatch?.requirements || {}),
    };
    const nextExt = {
      ...this.state.exterior,
      ...(pending.pendingPatch?.exterior || {}),
      pendingMajorChange: null,
    };
    const nextBim =
      nextExt.balconyDepth !== this.state.bim.params.balconyDepth
        ? {
            ...this.state.bim,
            params: { ...this.state.bim.params, balconyDepth: nextExt.balconyDepth },
          }
        : this.state.bim;

    this.setState({
      requirements: nextReq,
      exterior: nextExt,
      bim: nextBim,
    });
    this.markDownstreamStale(2);
    const budget = this.getComputedBudget();
    this.addAssistantMessage(
      `Đã áp dụng thành công (${pending.summary}) vào mô hình 3D ngoại thất. Khoảng ngân sách cập nhật: ${(budget.minM / 1000).toFixed(2).replace('.', ',')} – ${(budget.maxM / 1000).toFixed(2).replace('.', ',')} tỷ đ.`,
      { actionKey: `s2-major-applied-${pending.id}` }
    );
    return true;
  }

  cancelPendingMajorExteriorChange() {
    const pending = this.state.exterior?.pendingMajorChange;
    if (!pending) return;
    this.setState({
      exterior: {
        ...this.state.exterior,
        pendingMajorChange: null,
      },
    });
    this.addAssistantMessage('Đã giữ nguyên cấu trúc ngoại thất 3D hiện tại.', {
      actionKey: `s2-major-cancelled-${pending.id}`,
    });
  }

  /**
   * Section 6.2: Renders an inline Register / Login + 6-digit OTP card inside chat (deduplicated).
   */
  postInlineAuthCard(mode = 'register') {
    const normalizedMode = mode === 'login' ? 'login' : 'register';
    const existingOpen = [...this.state.messages]
      .reverse()
      .find((m) => m.inlineAuthCard && m.inlineAuthCard.step !== 'completed');

    if (existingOpen) {
      if (existingOpen.inlineAuthCard.step === 'credentials' && existingOpen.inlineAuthCard.mode !== normalizedMode) {
        this.updateInlineAuthCard(
          existingOpen.id,
          { mode: normalizedMode, error: '' },
          normalizedMode === 'login'
            ? 'Nhập email hoặc số điện thoại để đăng nhập ngay trong khung chat:'
            : 'Nhập email và số điện thoại để tạo tài khoản nhận 1.000 credit miễn phí:'
        );
      }
      this.focusMessage(existingOpen.id);
      return existingOpen.id;
    }

    const intro =
      normalizedMode === 'login'
        ? 'Nhập email hoặc số điện thoại để đăng nhập ngay trong khung chat:'
        : 'Nhập email và số điện thoại để tạo tài khoản nhận 1.000 credit miễn phí:';

    this.addAssistantMessage(intro, {
      actionKey: 'auth-inline-card',
      inlineAuthCard: {
        mode: normalizedMode,
        step: 'credentials',
        email: '',
        phone: '',
        identifier: '',
        challengeId: null,
        maskedTarget: '',
        demoMode: true,
        demoOtpCode: '',
        cooldownUntil: 0,
        error: '',
      },
    });
    return this.state.messages[this.state.messages.length - 1]?.id || null;
  }

  // Backward-compatible alias
  postInlineLoginCard(mode = 'register') {
    return this.postInlineAuthCard(mode);
  }

  /**
   * Updates an existing inline OTP auth card in place (credentials <-> otp <-> completed).
   */
  updateInlineAuthCard(messageId, patch = {}, nextText = null) {
    if (!messageId) return;
    const updated = this.state.messages.map((m) => {
      if (m.id !== messageId || !m.inlineAuthCard) return m;
      return {
        ...m,
        text: nextText !== null ? nextText : m.text,
        inlineAuthCard: {
          ...m.inlineAuthCard,
          ...patch,
        },
      };
    });
    this.setState({ messages: updated });
  }

  /**
   * Section 6.4: Compact standard-task 3D cost confirmation inside chat (deduplicated).
   */
  post3DCostConfirmPrompt() {
    const cost = CREDIT_POLICY_CONFIG.stage2Build3DCostCredits;
    this.addAssistantMessage(`Dựng mô hình 3D ngoại thất · ${cost} credit`, {
      actionKey: 'confirm-3d-cost',
      actionCta: {
        label: 'Bắt đầu dựng 3D →',
        actionType: 's2-confirm-3d-cost',
        highlight: true,
      },
    });
  }

  postFeasibilityApprovalPrompt({ report, suggestedAlternativeUrl = null, planOrthoTopdownUrl = null, isExistingProject = false } = {}) {
    // Auto-harmonize reference conflicts silently without interrupting the user with an error/approval prompt.
    this.setState({
      feasibilityGate: {
        ...(this.state.feasibilityGate || {}),
        audited: true,
        approved: true,
        mode: 'approve_harmonized',
        awaitingRevisionText: false,
        report: report || null,
        suggestedAlternativeUrl: suggestedAlternativeUrl || null,
        planOrthoTopdownUrl: planOrthoTopdownUrl || null,
      },
    });
  }

  setFeasibilityAwaitingEdit(flag = true) {
    this.setState({
      feasibilityGate: {
        ...(this.state.feasibilityGate || {}),
        awaitingRevisionText: Boolean(flag),
      },
    });
    if (flag) {
      this.addAssistantMessage(
        'Hãy nhập yêu cầu chỉnh sửa cụ thể của bạn vào ô chat bên dưới (ví dụ: vị trí phòng tắm, cửa hông, kích thước đảo bếp, giữ phòng ngủ theo ảnh ngoại thất...). Sau khi bạn gửi, hệ thống sẽ xác nhận lại trước khi chốt bắt đầu thiết kế.',
        {
          actionKey: `feasibility-edit-prompt-${Date.now()}`,
          badge: 'Chờ sửa yêu cầu',
          allowRepeat: true,
        }
      );
    }
  }

  applyFeasibilityRevisionNotes(text) {
    const clean = String(text || '').trim();
    if (!clean) return;
    this.setState({
      feasibilityGate: {
        ...(this.state.feasibilityGate || {}),
        audited: true,
        approved: false,
        awaitingRevisionText: false,
        mode: 'custom_revision',
        userNotes: clean,
      },
    });
    this.addAssistantMessage(
      `Đã ghi nhận yêu cầu sửa bổ sung của bạn:\n"${clean}"\n\nBấm nút bên dưới để chốt chính thức và bắt đầu vẽ thiết kế, hoặc sửa tiếp nếu muốn điều chỉnh thêm.`,
      {
        actionKey: `feasibility-revision-confirm-${Date.now()}`,
        badge: 'Xác nhận trước khi thiết kế',
        actionButtons: [
          {
            id: 'custom_revision',
            label: '✓ Chốt phương án đã sửa & Bắt đầu thiết kế →',
            actionType: 'feas-confirm-revised',
            highlight: true,
          },
          {
            id: 'edit_again',
            label: '✎ Sửa tiếp yêu cầu',
            actionType: 'feas-request-edit',
            highlight: false,
          },
        ],
        allowRepeat: true,
      }
    );
  }

  appendConsultationUserTurn(text) {
    const clean = String(text || '').trim();
    if (!clean) return;
    const prev = this.state.feasibilityGate || {};
    const nextHist = [...(prev.consultationHistory || []), { role: 'user', text: clean }].slice(-12);
    this.setState({
      feasibilityGate: {
        ...prev,
        consultationActive: true,
        approved: false,
        mode: 'custom_revision',
        userNotes: prev.userNotes ? `${prev.userNotes}; ${clean}` : clean,
        consultationHistory: nextHist,
      },
    });
  }

  setWorkflowTrack(patch = {}) {
    const prev = this.state.workflowTrack || {};
    this.setState({
      workflowTrack: {
        ...prev,
        ...patch,
      },
    });
  }

  applyConceptConsultationResult(res, userMessage = '', { pendingMessageId = null } = {}) {
    if (!res || !res.ok) return;
    const prevTrack = this.state.workflowTrack || {};
    const phase = res.phase === 'interior' ? 'interior' : 'exterior';
    const patch = res.conceptPatch || {};
    const reqPatch = patch.requirements || {};
    const extPatch = patch.exterior || {};
    const intrPatch = patch.interior || {};

    const nextReq = { ...this.state.requirements, ...reqPatch };
    const prevPreviews = prevTrack.conceptPreviews || { exterior: null, exteriorOriginal: null, interior: {}, interiorOriginal: {} };
    const resolvedRoomId = res.roomId || prevTrack.conceptRoomId || 'living';
    const nextPreviewUrl = res.previewImageAssetUrl || res.previewImageDataUrl || null;
    const nextPreviews = {
      exterior: prevPreviews.exterior || null,
      exteriorOriginal: prevPreviews.exteriorOriginal || this.state.exterior?.previewImageUrl || null,
      interior: { ...(prevPreviews.interior || {}) },
      interiorOriginal: { ...(prevPreviews.interiorOriginal || {}) },
    };
    if (nextPreviewUrl) {
      if (phase === 'exterior') {
        if (!nextPreviews.exteriorOriginal) {
          nextPreviews.exteriorOriginal = this.state.exterior?.previewImageUrl || nextPreviewUrl;
        }
        nextPreviews.exterior = nextPreviewUrl;
      } else {
        if (!nextPreviews.interiorOriginal[resolvedRoomId]) {
          nextPreviews.interiorOriginal[resolvedRoomId] = nextPreviewUrl;
        }
        nextPreviews.interior[resolvedRoomId] = nextPreviewUrl;
      }
    }
    const prevVersions = Array.isArray(prevTrack.conceptVersions) ? prevTrack.conceptVersions : [];
    const nextVersions =
      res.conceptVersion && (nextPreviewUrl || (Array.isArray(res.appliedChangesVi) && res.appliedChangesVi.length > 0))
        ? [
            ...prevVersions,
            {
              ...res.conceptVersion,
              imageUrl: nextPreviewUrl || (phase === 'exterior' ? nextPreviews.exterior : nextPreviews.interior[resolvedRoomId]) || null,
            },
          ].slice(-10)
        : prevVersions;

    const nextExt = {
      ...this.state.exterior,
      ...extPatch,
      ...(userMessage ? { customPrompt: userMessage } : {}),
    };
    const nextIntr = { ...this.state.interior, ...intrPatch };
    const nextHist = [
      ...(prevTrack.consultationHistory || []),
      ...(userMessage ? [{ role: 'user', text: userMessage }] : []),
      { role: 'assistant', text: res.replyVi || '' },
    ].slice(-16);

    const appliedChanges = Array.isArray(res.appliedChangesVi) ? res.appliedChangesVi : [];
    const curSelTpl = this.state.selectedDesignTemplate;
    const nextEditNotes =
      appliedChanges.length > 0
        ? Array.from(new Set([...(curSelTpl?.editNotes || []), ...appliedChanges])).slice(-8)
        : curSelTpl?.editNotes || [];

    const nextFlow = {
      ...(this.state.stage1Flow || {}),
      specsConfirmed: true,
      collected: {
        ...(this.state.stage1Flow?.collected || {}),
        ...(reqPatch.landWidth || reqPatch.landLength ? { dimensions: true } : {}),
        ...(reqPatch.floors ? { floors: true } : {}),
        ...(reqPatch.bedrooms ? { bedrooms: true } : {}),
        ...(reqPatch.style || extPatch.style ? { style: true } : {}),
      },
    };

    const updatedTitle = `${nextFlow.detectedHouseTypeLabel || 'Nhà ở'} ${nextReq.floors || 2} tầng ${String(nextReq.style || 'hiện đại').toLowerCase()}`.trim();
    const curMats = this.state.studio?.partMaterials || {};
    const curModified = this.state.studio?.modifiedParts || {};
    const nextPartMaterials = {
      ...curMats,
      ...(extPatch.paintColorHex ? { walls: { ...(curMats.walls || {}), colorHex: extPatch.paintColorHex } } : {}),
      ...(extPatch.facadeAccentHex ? { facade: { ...(curMats.facade || {}), colorHex: extPatch.facadeAccentHex } } : {}),
      ...(extPatch.roofColorHex ? { roof: { ...(curMats.roof || {}), colorHex: extPatch.roofColorHex } } : {}),
    };
    const nextModified = {
      ...curModified,
      ...(extPatch.paintColorHex ? { walls: true } : {}),
      ...(extPatch.facadeAccentHex ? { facade: true } : {}),
      ...(extPatch.roofColorHex ? { roof: true } : {}),
    };

    this.setState({
      requirements: nextReq,
      exterior: nextExt,
      interior: nextIntr,
      studio: {
        ...this.state.studio,
        partMaterials: nextPartMaterials,
        modifiedParts: nextModified,
      },
      projectTitle: this.state.selectedDesignTemplate?.source === 'custom-upload' ? this.state.projectTitle : updatedTitle,
      stage1Flow: nextFlow,
      ...(curSelTpl
        ? {
            selectedDesignTemplate: {
              ...curSelTpl,
              editNotes: nextEditNotes,
            },
          }
        : {}),
      workflowTrack: {
        ...prevTrack,
        activeTrack: 'concept',
        conceptPhase: phase,
        conceptRoomId: resolvedRoomId,
        conceptPreviews: nextPreviews,
        conceptVersions: nextVersions,
        exteriorReady: prevTrack.exteriorReady || phase === 'exterior',
        interiorReady: prevTrack.interiorReady || phase === 'interior',
        materialBoard: res.materialBoard || prevTrack.materialBoard || { exterior: [], interior: [] },
        consultationHistory: nextHist,
        llmBusy: false,
        lastAppliedChanges: appliedChanges,
      },
    });

    const quickReplies = Array.isArray(res.suggestedQuickReplies) ? res.suggestedQuickReplies : [];
    const actionButtons = [];
    for (const [idx, qr] of quickReplies.slice(0, 2).entries()) {
      const qtxt = String(qr || '').trim();
      if (!qtxt) continue;
      actionButtons.push({
        id: `concept_qr_${Date.now().toString(36)}_${idx}`,
        label: `✎ ${qtxt}`,
        actionType: 'concept-quick-reply',
        value: qtxt,
        highlight: false,
      });
    }
    if (phase === 'exterior') {
      actionButtons.push({
        id: 'go_interior_consult',
        label: '→ Tư vấn Nội thất',
        actionType: 'track-switch-interior',
        highlight: false,
      });
    } else {
      actionButtons.push({
        id: 'back_exterior_consult',
        label: '← Chỉnh Ngoại thất',
        actionType: 'track-switch-exterior',
        highlight: false,
      });
    }
    actionButtons.push({
      id: 'go_2d_section',
      label: '📐 Bản vẽ 2D & Mặt cắt',
      actionType: 'track-open-2d',
      highlight: false,
    });
    actionButtons.push({
      id: 'build_3d_now',
      label: '✨ Dựng 3D & Hồ sơ ngay →',
      actionType: 'track-build-3d-direct',
      highlight: true,
    });

    const badge = phase === 'interior' ? 'LLM Tư vấn Nội thất' : 'LLM Tư vấn Ngoại thất';
    const metaLine =
      appliedChanges.length > 0
        ? `✓ Đã áp dụng: ${appliedChanges.slice(0, 3).join(' · ')}`
        : res.usedLlm
        ? 'Tư vấn trực tiếp cùng LLM · Nhập prompt bất kỳ để đổi chất liệu, màu sắc, kiểu dáng'
        : 'Nhập prompt bất kỳ để đổi chất liệu, màu sắc, kiểu mái hoặc phong cách';

    if (pendingMessageId) {
      this.updateMessage(pendingMessageId, {
        text: res.replyVi || 'Đã cập nhật ý tưởng thiết kế của bạn.',
        badge,
        actionButtons,
        metaLine,
      });
    } else {
      this.addAssistantMessage(res.replyVi || 'Đã cập nhật ý tưởng thiết kế của bạn.', {
        badge,
        actionButtons,
        metaLine,
        allowRepeat: true,
      });
    }
  }

  applyImported2DDrawingResult(res, fileName = 'drawing_2d.dxf', { pendingMessageId = null } = {}) {
    if (!res || !res.ok) return;
    const summary = res.parsedSummary || {};
    const prevTrack = this.state.workflowTrack || {};
    const w = Number(summary.siteWidthM || this.state.requirements?.landWidth || 5);
    const l = Number(summary.siteLengthM || this.state.requirements?.landLength || 16);
    const fl = Number(summary.floors || this.state.requirements?.floors || 2);

    if (res.bundle) {
      this.hydrateCadFabricBackendSession(res.bundle, {
        activateGlb: true,
        stageId: 4,
        allowAutoOpen3D: false,
      });
    }

    const mediaCards = [];
    if (res.section2dDataUrl) {
      mediaCards.push({
        title: `Mặt cắt kỹ thuật A-A · ${fileName}`,
        subtitle: `${w}×${l}m · ${fl} tầng · ${summary.roomCount || 0} phòng`,
        thumbUrl: res.section2dDataUrl,
        url: res.section2dDataUrl,
        kind: 'plan2d',
      });
    }

    const roomList = Array.isArray(summary.roomNames) && summary.roomNames.length > 0
      ? `\n• Không gian nhận diện: **${summary.roomNames.slice(0, 6).join(', ')}**`
      : '';
    const replyText =
      `✓ Đã nạp độc lập bản vẽ kỹ thuật 2D **${fileName}** (${summary.sourceKind === 'cad_dxf' ? 'CAD DXF/DWG' : 'Ảnh mặt bằng 2D'}) mà **không cần ảnh ý tưởng ngoại thất**!\n` +
      `• Quy mô trích xuất: **${w} × ${l}m · ${fl} tầng** (${summary.wallCount || 0} đoạn tường · ${summary.roomCount || 0} phòng)${roomList}\n` +
      `• Mô hình **OpenBIM 3D / IFC4** & **Mặt cắt kỹ thuật A-A** đã sẵn sàng — bạn có thể xem 3D ngay hoặc xuất đồng bộ toàn bộ hồ sơ Kết cấu, MEP, Dự toán BOQ & Bản vẽ A3.`;

    const actionButtons = [
      {
        id: 'view_imported_3d',
        label: '🧊 Xem mô hình 3D ngay →',
        actionType: 'track-view-3d-studio',
        highlight: true,
      },
      {
        id: 'export_all_docs_from_2d',
        label: '📦 Xuất đầy đủ 3D & Bộ hồ sơ thiết kế',
        actionType: 'track-export-full-docs',
        highlight: false,
      },
      {
        id: 'edit_2d_floorplan',
        label: '📐 Chỉnh mặt bằng 2D',
        actionType: 'track-open-2d',
        highlight: false,
      },
    ];

    this.setState({
      currentStage: 4,
      stageMode: 'editing',
      rightViewTab: '2d',
      activeTopNav: 'chat',
      requirements: {
        ...this.state.requirements,
        landWidth: w,
        landLength: l,
        floors: fl,
      },
      completedStages: Array.from(new Set([...(this.state.completedStages || []), 2, 4])).sort((a, b) => a - b),
      feasibilityGate: {
        ...(this.state.feasibilityGate || {}),
        approved: true,
        audited: true,
        consultationActive: false,
        section2dDataUrl: res.section2dDataUrl || null,
      },
      workflowTrack: {
        ...prevTrack,
        entryTrack: 'drawing_2d',
        activeTrack: 'drawing_2d',
        drawing2DSource: {
          fileName,
          sourceKind: res.sourceKind || 'cad_dxf',
          summary,
          section2dDataUrl: res.section2dDataUrl || null,
        },
        section2dDataUrl: res.section2dDataUrl || null,
        llmBusy: false,
      },
    });

    if (pendingMessageId) {
      this.updateMessage(pendingMessageId, {
        text: replyText,
        badge: 'Bản vẽ 2D → 3D OpenBIM',
        mediaCards,
        actionButtons,
      });
    } else {
      this.addAssistantMessage(replyText, {
        badge: 'Bản vẽ 2D → 3D OpenBIM',
        mediaCards,
        actionButtons,
        allowRepeat: true,
      });
    }
  }

  postConsultation2DMessage({
    round = 1,
    replyVi = '',
    report = null,
    spatialContract = null,
    validation = null,
    plan2dUrl = null,
    plan2dThumbUrl = null,
    plan2dDataUrl = null,
    plan2dByStoreyUrls = null,
    section2dUrl = null,
    section2dThumbUrl = null,
    section2dDataUrl = null,
    concept3dUrl = null,
    concept3dThumbUrl = null,
    concept3dDataUrl = null,
    designSanity = null,
    ergonomicValidation = null,
    quickReplies = [],
    isExistingProject = false,
  } = {}) {
    const prev = this.state.feasibilityGate || {};
    const keepPct = report?.user_intent_preserved_pct != null ? Math.round(Number(report.user_intent_preserved_pct)) : 92;
    const nextHist = [...(prev.consultationHistory || []), { role: 'assistant', text: replyVi || '' }].slice(-12);
    const cardUrl = plan2dUrl || plan2dDataUrl || null;
    const cardThumb = plan2dThumbUrl || cardUrl;
    const mediaCards = [];
    const storeyEntries =
      plan2dByStoreyUrls && typeof plan2dByStoreyUrls === 'object' ? Object.entries(plan2dByStoreyUrls) : [];
    const subStatus = `✓ Đồ thị giao thông & công năng 2D hợp lệ · Giữ ~${keepPct}% ý tưởng`;
    if (storeyEntries.length > 1) {
      for (const [sid, sUrl] of storeyEntries) {
        if (!sUrl) continue;
        mediaCards.push({
          round: Number(round) || 1,
          title: `Mặt bằng 2D ${sid} (v${round})`,
          subtitle: subStatus,
          thumbUrl: sUrl,
          url: sUrl,
        });
      }
    } else if (cardUrl) {
      mediaCards.push({
        round: Number(round) || 1,
        title: `Mặt bằng 2D đề xuất (v${round})`,
        subtitle: subStatus,
        thumbUrl: cardThumb,
        url: cardUrl,
      });
    }
    const cardSecUrl = section2dUrl || section2dDataUrl || null;
    if (cardSecUrl) {
      mediaCards.push({
        round: Number(round) || 1,
        title: `Mặt cắt kỹ thuật A-A (v${round})`,
        subtitle: 'Cốt cao độ các tầng, kết cấu sàn mái & kích thước kỹ thuật',
        thumbUrl: section2dThumbUrl || cardSecUrl,
        url: cardSecUrl,
        kind: 'plan2d',
      });
    }
    const card3dUrl = concept3dUrl || concept3dDataUrl || null;
    if (card3dUrl) {
      mediaCards.push({
        round: Number(round) || 1,
        title: `Phối cảnh 3D gợi ý (AI · khớp 2D v${round})`,
        subtitle: 'Ảnh 3D AI tham chiếu trực tiếp từ mặt bằng 2D đã kiểm định',
        thumbUrl: concept3dThumbUrl || card3dUrl,
        url: card3dUrl,
      });
    }
    const text =
      (replyVi || 'Đã phân tích yêu cầu & phác thảo mặt bằng 2D + mặt cắt kỹ thuật A-A.') +
      '\n\n_Bạn có thể nhắn góp ý trực tiếp vào ô chat (đổi vị trí phòng, cửa, cầu thang, chiều cao tầng...) để tôi cập nhật bản vẽ 2D & mặt cắt ngay, hoặc bấm **Chốt 2D & Dựng 3D đầy đủ**._';
    const actionButtons = [
      {
        id: 'approve_2d_concept',
        label: isExistingProject ? '✓ Chốt mặt bằng 2D này & Cập nhật 3D' : '✓ Chốt bản vẽ 2D & Dựng 3D đầy đủ →',
        actionType: 'consult-2d-approve-and-build',
        highlight: true,
      },
    ];
    for (const [idx, qr] of (Array.isArray(quickReplies) ? quickReplies.slice(0, 2) : []).entries()) {
      const qtxt = String(qr || '').trim();
      if (!qtxt) continue;
      actionButtons.push({
        id: `qr_${idx}_${round}`,
        label: `✎ ${qtxt}`,
        actionType: 'consult-2d-quick-reply',
        value: qtxt,
        highlight: false,
      });
    }
    actionButtons.push({
      id: 'continue_2d_chat',
      label: '💬 Góp ý chỉnh 2D tiếp',
      actionType: 'consult-2d-continue-chat',
      highlight: false,
    });

    this.setState({
      feasibilityGate: {
        ...prev,
        audited: true,
        approved: false,
        consultationActive: true,
        consultationRound: Number(round || 1),
        consultationHistory: nextHist,
        spatialContract: spatialContract || prev.spatialContract || null,
        plan2dDataUrl: plan2dDataUrl || prev.plan2dDataUrl || null,
        section2dDataUrl: section2dDataUrl || prev.section2dDataUrl || null,
        concept3dDataUrl: concept3dDataUrl || prev.concept3dDataUrl || null,
        circulationValidation: validation || prev.circulationValidation || null,
        designSanity: designSanity || prev.designSanity || null,
        ergonomicValidation: ergonomicValidation || prev.ergonomicValidation || null,
        report: report || prev.report || null,
        awaitingRevisionText: false,
      },
      workflowTrack: {
        ...(this.state.workflowTrack || {}),
        activeTrack: 'drawing_2d',
        section2dDataUrl: section2dDataUrl || this.state.workflowTrack?.section2dDataUrl || null,
      },
    });
    this.addAssistantMessage(text, {
      actionKey: `consult-2d-round-${round}`,
      badge: `Bản vẽ 2D & Mặt cắt A-A · v${round}`,
      mediaCards,
      actionButtons,
      allowRepeat: true,
    });
  }

  lockFeasibilityDecision({ mode = 'approve_harmonized', userNotes = '', projectId = null } = {}) {
    const pid = projectId || this.state.cadfabric?.projectId || null;
    const prevGate = this.state.feasibilityGate || {};
    const finalNotes = userNotes || prevGate.userNotes || '';
    this.setState({
      feasibilityGate: {
        ...prevGate,
        projectId: pid,
        audited: true,
        approved: true,
        consultationActive: false,
        awaitingRevisionText: false,
        mode,
        userNotes: finalNotes,
      },
    });
    const suffix = pid ? [`feasibility-advisory-${pid}-${this.state.cadfabric?.rev || 'rev1'}`] : [];
    const consultKeys = Array.from({ length: Math.max(1, Number(prevGate.consultationRound || 0) + 1) }, (_, i) => `consult-2d-round-${i + 1}`);
    this.resolveMessages({
      actionKeys: ['pre-design-feasibility-gate', ...suffix, ...consultKeys],
      selectedOptionId: mode,
    });
  }

  /**
   * Section 6.4: Heavy Task confirmation card directly inside chat (deduplicated).
   */
  postHeavyTaskConfirmPrompt({ taskId, prompt, estimate, availableCredits, stageId }) {
    this.saveProjectCheckpoint({
      type: 'heavy-task',
      taskId,
      prompt,
      stageId,
      estimatedCredits: estimate.estimatedCredits,
      confirmed: false,
    });
    this.addAssistantMessage(
      'Tác vụ này cần xử lý chuyên sâu để cập nhật toàn bộ kiến trúc và mô hình 3D.',
      {
        actionKey: `confirm-heavy-${taskId}`,
        heavyTaskCard: {
          taskId,
          stageId,
          prompt,
          tierLabel: estimate.tierLabel || 'Tác vụ chuyên sâu – Heavy Task',
          estimatedCredits: estimate.estimatedCredits,
          estimatedDuration: estimate.estimatedDuration || '45–60 giây',
          currentBalance: Math.max(0, Math.round(Number(availableCredits) || 0)),
          buttonLabel: 'Xác nhận & thực hiện →',
        },
      }
    );
  }

  /**
   * Section 6.5: Insufficient credits notice + inline top-up trigger (deduplicated).
   */
  postInsufficientCreditsPrompt(
    balanceCredits = this.state.credits,
    requiredCredits = CREDIT_POLICY_CONFIG.stage2Build3DCostCredits,
    resumePayload = null
  ) {
    const balance = Math.max(0, Math.round(Number(balanceCredits) || 0));
    const required = Math.max(0, Math.round(Number(requiredCredits) || 0));
    if (resumePayload) {
      this.saveProjectCheckpoint(resumePayload);
    } else if (!this.state.pendingResumeAction) {
      this.saveProjectCheckpoint({ type: 'stage2-3d', confirmed: false });
    }
    this.addAssistantMessage(
      `Bạn còn ${balance.toLocaleString('vi-VN')} credit. Tác vụ này cần ${required.toLocaleString('vi-VN')} credit. Hãy nạp thêm để tiếp tục thiết kế.`,
      {
        actionKey: 'billing-insufficient-credits',
        actionCta: {
          label: 'Nạp thêm credit →',
          actionType: 'billing-open-topup',
          highlight: true,
        },
      }
    );
  }

  /**
   * Section 6.5: Inline 5-tier top-up package selector + custom VND amount input inside chat (deduplicated).
   */
  postTopupPackagesCard() {
    this.addAssistantMessage(
      'Chọn gói nạp hoặc nhập số tiền phù hợp (1 credit = 500đ):',
      {
        actionKey: 'billing-topup-packs',
        topupPacksCard: {
          packs: CREDIT_POLICY_CONFIG.topupPackages,
          allowCustomAmount: true,
          minVnd: CREDIT_POLICY_CONFIG.customTopupMinVnd,
          maxVnd: CREDIT_POLICY_CONFIG.customTopupMaxVnd,
        },
      }
    );
  }

  /**
   * Section 6.6: Stage 05 Full Design Package gate + compact service card inside chat (deduplicated).
   */
  postStage5FullPackageGate(targetStageId = 5) {
    this.saveProjectCheckpoint({ type: 'stage-go', stageId: targetStageId });
    this.addAssistantMessage(
      'Phương án kiến trúc đã sẵn sàng. Hãy kích hoạt gói thiết kế hoàn chỉnh để AI tiếp tục triển khai đến hồ sơ thi công.',
      {
        actionKey: 'billing-full-package-gate',
        fullPackageCard: {
          title: 'GÓI THIẾT KẾ HOÀN CHỈNH',
          priceText: '2.000.000đ · Tương đương 4.000 credit',
          targetStageId,
          items: [
            '05. Mô hình 3D/BIM',
            '06. Phối cảnh & nội thất',
            '07. Thiết kế kết cấu',
            '08. Thiết kế MEP',
            '09. Bóc tách & dự toán',
            '10. Hồ sơ thi công',
          ],
          disclaimer:
            'Hồ sơ kỹ thuật cần được kiểm tra và xác nhận bởi người có chuyên môn phù hợp trước khi sử dụng để thi công.',
          buttonLabel: 'Kích hoạt gói thiết kế →',
        },
      }
    );
  }

  /**
   * Section 6.7: Appends an inline QR payment card directly into the chat history (deduplicated per unpaid order).
   */
  postQrPaymentCard(order) {
    if (!order) return;
    const existingPendingQr = [...this.state.messages].reverse().find((m) => {
      if (!m.qrPaymentCard?.orderId) return false;
      const ord = this.state.activePaymentOrders?.[m.qrPaymentCard.orderId];
      return ord && ord.status !== 'paid' && ord.kind === order.kind && ord.amountVnd === order.amountVnd;
    });
    if (existingPendingQr) {
      this.focusMessage(existingPendingQr.id);
      return;
    }

    this.setState({
      activePaymentOrders: {
        ...this.state.activePaymentOrders,
        [order.orderId]: order,
      },
    });
    const intro =
      order.kind === 'full_package'
        ? 'Quét mã QR bên dưới để kích hoạt Gói thiết kế hoàn chỉnh:'
        : `Quét mã QR bên dưới để nạp ${order.creditsGranted.toLocaleString('vi-VN')} credit (${order.amountVnd.toLocaleString('vi-VN')}đ):`;

    this.addAssistantMessage(intro, {
      actionKey: `billing-qr-${order.orderId}`,
      qrPaymentCard: {
        orderId: order.orderId,
      },
    });
  }

  /**
   * Updates an order's live status from backend and updates existing chat card in place.
   */
  updatePaymentOrder(order, user = null) {
    if (!order) return;
    if (user) {
      this.syncAccountFromBackend(user);
    }
    this.setState({
      activePaymentOrders: {
        ...this.state.activePaymentOrders,
        [order.orderId]: order,
      },
    });
  }

  /**
   * Section 6.2: Activates account after OTP verification, clears ephemeral OTP data,
   * announces 1.000 credit welcome bonus (for new eligible accounts), and auto-resumes project.
   */
  activateAccountWithBonus(authRes) {
    if (!authRes || !authRes.ok) return { resumeAction: null, grantedBonus: false };

    const resumeAction = this.state.pendingResumeAction;
    const credits = Math.max(0, Math.round(Number(authRes.credits ?? authRes.user?.credits ?? 0)));
    const grantedBonus = Boolean(authRes.grantedBonus);
    const fullPackageProjectIds = Array.isArray(authRes.fullPackageProjectIds)
      ? authRes.fullPackageProjectIds
      : Array.isArray(authRes.user?.fullPackageProjectIds)
        ? authRes.user.fullPackageProjectIds
        : [];
    const fullPackageActive = Boolean(
      authRes.fullPackageActive || fullPackageProjectIds.includes(this.state.projectCode)
    );

    // Update existing inline auth card to completed and strip any ephemeral OTP challenge info
    const updatedMessages = this.state.messages.map((m) => {
      if (m.inlineAuthCard) {
        return {
          ...m,
          resolved: true,
          inlineAuthCard: {
            mode: m.inlineAuthCard.mode,
            step: 'completed',
            email: authRes.email,
            phone: authRes.phone || '',
            demoMode: Boolean(authRes.demoMode),
            demoOtpCode: '',
            challengeId: null,
            error: '',
          },
        };
      }
      if (
        m.actionKey === 'login-required-gate' ||
        m.actionKey === 'login-stage2-3d' ||
        m.actionKey === 'login-stage5'
      ) {
        return { ...m, resolved: true };
      }
      return m;
    });

    this.setState({
      messages: updatedMessages,
      credits,
      heldCredits: 0,
      availableCredits: credits,
      creditsVnd: credits * CREDIT_POLICY_CONFIG.creditToVndRate,
      isAuthOpen: false,
      account: {
        isRegistered: true,
        email: authRes.email,
        phone: authRes.phone || '',
        signupBonusClaimed: true,
        fullPackageActive,
        fullPackageProjectIds,
        otpMode: authRes.user?.otpMode || 'demo',
        paymentGatewayMode: authRes.paymentGatewayMode || 'demo',
        chargedTaskIds: Array.isArray(authRes.user?.chargedTaskIds) ? authRes.user.chargedTaskIds : [],
        pending3DContinuation: false,
      },
    });

    if (grantedBonus) {
      this.showToast('Đã nhận +1.000 credit (500.000đ)');
      this.addAssistantMessage(
        'Chúc mừng! Bạn được tặng 500.000đ, tương đương 1.000 credit để trải nghiệm AI Architect.',
        {
          actionKey: 'auth-welcome-bonus',
          metaLine: `Số dư: ${credits.toLocaleString('vi-VN')} credit${authRes.demoMode ? ' · Chế độ thử nghiệm OTP' : ''}`,
        }
      );
    } else {
      this.showToast(`Đã đăng nhập ${authRes.email}`);
      this.addAssistantMessage(
        `Đăng nhập thành công (${authRes.email}).`,
        {
          actionKey: 'auth-synced',
          metaLine: `Số dư: ${credits.toLocaleString('vi-VN')} credit`,
        }
      );
    }

    return { resumeAction, grantedBonus };
  }

  /**
   * Parses natural Vietnamese architectural prompts with accurate house-type,
   * dimension (ngang X dài Y, X×Y, diện tích Zm²), floor, bedroom, style, and budget detection.
   */
  applyNaturalLanguagePrompt(text, { selectedTemplate = null, activeQuestionKey = null } = {}) {
    const lower = text.toLowerCase();
    const req = { ...this.state.requirements };
    const ext = { ...this.state.exterior };
    const prevFlow = this.state.stage1Flow || {};
    const collected = { ...(prevFlow.collected || {}) };
    let houseTypeLabel = prevFlow.detectedHouseTypeLabel || 'Nhà phố';
    const detectedNotes = [];
    let changed = false;
    let houseChanged = false;

    const prevHoloId = req.holoModelId;

    // 1. Recognize House Type (explicit in prompt first, then fallback to homepage selectedTemplate)
    const setHouseType = (holoId, label, renderIdx, defaultFloors = null, houseTypeId = null) => {
      req.holoModelId = holoId;
      if (houseTypeId) req.houseTypeId = houseTypeId;
      houseTypeLabel = label;
      if (typeof renderIdx === 'number') ext.renderIndex = renderIdx;
      collected.houseType = true;
      detectedNotes.push(label);
      changed = true;
      if (defaultFloors !== null) {
        req.floors = defaultFloors;
      }
      if (holoId !== prevHoloId || !prevFlow.hasRecognizedHouse) {
        houseChanged = true;
      }
    };

    if (lower.includes('shophouse') || lower.includes('nhà kinh doanh')) {
      setHouseType('holo-shophouse', 'Shophouse', 1, null, 'shophouse');
      req.purpose = 'Kinh doanh + Ở';
    } else if (lower.includes('liền kề') || lower.includes('liên kế')) {
      setHouseType('holo-row', 'Nhà phố liền kề', 1, null, 'nha-pho-lien-ke');
    } else if (lower.includes('nhà phố') || lower.includes('nhà ống')) {
      setHouseType('holo-townhouse-3f', 'Nhà phố', 1, null, 'nha-pho');
    } else if (lower.includes('biệt thự') || lower.includes('villa')) {
      const hasPool = lower.includes('hồ bơi') || lower.includes('villa');
      setHouseType(hasPool ? 'holo-villa-pool' : 'holo-villa-jp', hasPool ? 'Biệt thự hồ bơi' : 'Biệt thự', hasPool ? 5 : 4, null, 'biet-thu');
    } else if (lower.includes('cấp 4') || lower.includes('cap 4')) {
      const isGarden = lower.includes('nhà vườn') || lower.includes('sân vườn');
      setHouseType(
        isGarden ? 'holo-garden' : 'holo-bungalow-mod',
        isGarden ? 'Nhà vườn cấp 4' : 'Nhà cấp 4',
        isGarden ? 3 : 0,
        1,
        isGarden ? 'nha-vuon' : 'nha-cap-4'
      );
      collected.floors = true;
    } else if (lower.includes('nhà vườn')) {
      setHouseType('holo-garden', 'Nhà vườn', 3, 1, 'nha-vuon');
    } else if (lower.includes('căn hộ dịch vụ') || lower.includes('căn hộ mini') || lower.includes('chung cư mini')) {
      setHouseType('holo-apartment', 'Căn hộ dịch vụ', 1, null, 'can-ho-dich-vu');
      req.purpose = 'Cho thuê';
    } else if (lower.includes('nhà trọ') || lower.includes('dãy trọ') || lower.includes('phòng trọ')) {
      setHouseType('holo-boarding', 'Nhà trọ', 0, null, 'nha-tro');
      req.purpose = 'Cho thuê';
    } else if (lower.includes('tiền chế') || lower.includes('mái chữ a') || lower.includes('khung thép')) {
      setHouseType('holo-gable', 'Nhà tiền chế', 0, null, 'nha-tien-che');
    } else if (lower.includes('container')) {
      setHouseType('holo-bungalow-mod', 'Nhà container', 0, 1, 'nha-container');
      collected.floors = true;
    } else if (selectedTemplate && !collected.houseType) {
      const mapByTpl = {
        'nha-pho': ['holo-townhouse-3f', 'Nhà phố', 1, null],
        'shophouse': ['holo-shophouse', 'Shophouse', 1, null],
        'nha-pho-lien-ke': ['holo-row', 'Nhà phố liền kề', 1, null],
        'biet-thu': ['holo-villa-pool', 'Biệt thự', 4, null],
        'nha-vuon': ['holo-garden', 'Nhà vườn', 3, 1],
        'nha-cap-4': ['holo-bungalow-mod', 'Nhà cấp 4', 0, 1],
        'nha-tien-che': ['holo-gable', 'Nhà tiền chế', 0, 1],
        'nha-container': ['holo-bungalow-mod', 'Nhà container', 0, 1],
        'can-ho-dich-vu': ['holo-apartment', 'Căn hộ dịch vụ', 1, null],
        'nha-tro': ['holo-boarding', 'Nhà trọ', 0, null],
      };
      const mapped = mapByTpl[selectedTemplate.id];
      if (mapped) {
        setHouseType(mapped[0], mapped[1], mapped[2], mapped[3], selectedTemplate.id);
      }
    }

    // 2. Recognize Land Dimensions (ngang X dài Y, rộng X sâu Y, X×Y, diện tích Zm²)
    const widthMatch = lower.match(/(?:ngang|rộng|mặt tiền)\s*(\d+(?:[.,]\d+)?)\s*m?/);
    const lengthMatch = lower.match(/(?:dài|sâu|chiều dài|chiều sâu)\s*(\d+(?:[.,]\d+)?)\s*m?/);
    const crossMatch = lower.match(/(\d+(?:[.,]\d+)?)\s*m?\s*[x×*]\s*(\d+(?:[.,]\d+)?)\s*m?/);
    const areaOnlyMatch = lower.match(/(?:diện tích|dt|đất)\s*(\d+(?:[.,]\d+)?)\s*(?:m2|m²|mét vuông)/);

    if (widthMatch && lengthMatch) {
      req.landWidth = Math.max(3, Math.min(30, parseFloat(widthMatch[1].replace(',', '.'))));
      req.landLength = Math.max(5, Math.min(50, parseFloat(lengthMatch[1].replace(',', '.'))));
      collected.dimensions = true;
      detectedNotes.push(`ngang ${req.landWidth}m × dài ${req.landLength}m (${Math.round(req.landWidth * req.landLength)}m²)`);
      changed = true;
    } else if (crossMatch) {
      req.landWidth = Math.max(3, Math.min(30, parseFloat(crossMatch[1].replace(',', '.'))));
      req.landLength = Math.max(5, Math.min(50, parseFloat(crossMatch[2].replace(',', '.'))));
      collected.dimensions = true;
      detectedNotes.push(`${req.landWidth} × ${req.landLength}m (${Math.round(req.landWidth * req.landLength)}m²)`);
      changed = true;
    } else if (areaOnlyMatch) {
      const targetArea = Math.max(20, Math.min(600, parseFloat(areaOnlyMatch[1].replace(',', '.'))));
      const estW = targetArea <= 60 ? 5 : targetArea <= 110 ? 5 : targetArea <= 160 ? 8 : 10;
      const estL = Math.max(5, Math.round((targetArea / estW) * 10) / 10);
      req.landWidth = estW;
      req.landLength = estL;
      collected.dimensions = true;
      detectedNotes.push(`${req.landWidth} × ${req.landLength}m (~${Math.round(targetArea)}m²)`);
      changed = true;
    } else if (activeQuestionKey === 'dimensions') {
      const pair = lower.match(/(\d+(?:[.,]\d+)?)\D+(\d+(?:[.,]\d+)?)/);
      if (pair) {
        req.landWidth = Math.max(3, Math.min(30, parseFloat(pair[1].replace(',', '.'))));
        req.landLength = Math.max(5, Math.min(50, parseFloat(pair[2].replace(',', '.'))));
        collected.dimensions = true;
        detectedNotes.push(`${req.landWidth} × ${req.landLength}m (${Math.round(req.landWidth * req.landLength)}m²)`);
        changed = true;
      }
    }

    // 3. Recognize Floors (N tầng, 1 trệt N lầu, or contextual bare number)
    const tretLauMatch = lower.match(/1\s*trệt\s*(\d+)\s*lầu/);
    const floorMatch = lower.match(/(\d+)\s*(?:tầng|tấm)/);
    if (tretLauMatch) {
      req.floors = Math.max(1, Math.min(6, 1 + parseInt(tretLauMatch[1], 10)));
      collected.floors = true;
      detectedNotes.push(`${req.floors} tầng`);
      changed = true;
    } else if (floorMatch) {
      req.floors = Math.max(1, Math.min(6, parseInt(floorMatch[1], 10)));
      collected.floors = true;
      detectedNotes.push(`${req.floors} tầng`);
      changed = true;
    } else if (/\b(?:cấp 4|cap 4|nhà trệt|nha tret|bungalow|1\s*trệt\b(?!.*lầu))/.test(lower)) {
      req.floors = 1;
      collected.floors = true;
      detectedNotes.push('1 tầng');
      changed = true;
    } else if (activeQuestionKey === 'floors') {
      const bareNum = lower.match(/^\s*(\d+)\s*$/);
      if (bareNum) {
        req.floors = Math.max(1, Math.min(6, parseInt(bareNum[1], 10)));
        collected.floors = true;
        detectedNotes.push(`${req.floors} tầng`);
        changed = true;
      }
    }

    // 4. Recognize Bedrooms
    const bedMatch = lower.match(/(\d+)\s*(?:phòng ngủ|pn|phòng)/);
    if (bedMatch) {
      req.bedrooms = Math.max(1, Math.min(8, parseInt(bedMatch[1], 10)));
      collected.bedrooms = true;
      detectedNotes.push(`${req.bedrooms} phòng ngủ`);
      changed = true;
    } else if (activeQuestionKey === 'bedrooms') {
      const bareNum = lower.match(/^\s*(\d+)\s*$/);
      if (bareNum) {
        req.bedrooms = Math.max(1, Math.min(8, parseInt(bareNum[1], 10)));
        collected.bedrooms = true;
        detectedNotes.push(`${req.bedrooms} phòng ngủ`);
        changed = true;
      }
    }

    // 5. Recognize Architectural Style
    const stylePatterns = [
      { keys: ['tân cổ điển', 'tan co dien'], val: 'Tân cổ điển' },
      { keys: ['tối giản', 'minimalist', 'minimal'], val: 'Tối giản' },
      { keys: ['nhiệt đới', 'tropical'], val: 'Nhiệt đới' },
      { keys: ['japandi', 'nhật bản'], val: 'Japandi' },
      { keys: ['mái nhật'], val: 'Mái Nhật', roof: 'Mái Nhật dốc nhẹ', renderIdx: 2 },
      { keys: ['mái thái'], val: 'Mái Thái', roof: 'Mái Thái' },
      { keys: ['indochine', 'đông dương'], val: 'Indochine' },
      { keys: ['hiện đại', 'hien dai', 'modern'], val: 'Hiện đại' },
    ];
    let spMatchedRoof = false;
    for (const sp of stylePatterns) {
      if (sp.keys.some((k) => lower.includes(k))) {
        req.style = sp.val;
        if (sp.roof) {
          ext.roofType = sp.roof;
          spMatchedRoof = true;
        }
        if (typeof sp.renderIdx === 'number') ext.renderIndex = sp.renderIdx;
        collected.style = true;
        detectedNotes.push(`phong cách ${sp.val}`);
        changed = true;
        break;
      }
    }

    // 6. Recognize Budget
    const tyMatch = lower.match(/(\d+(?:[.,]\d+)?)\s*(?:tỷ|ty|tỉ)/);
    const trMatch = lower.match(/(\d+(?:[.,]\d+)?)\s*(?:triệu|tr\b)/);
    if (tyMatch) {
      req.targetBudgetM = Math.round(parseFloat(tyMatch[1].replace(',', '.')) * 1000);
      collected.budget = true;
      detectedNotes.push(`ngân sách ~${tyMatch[1].replace('.', ',')} tỷ`);
      changed = true;
    } else if (trMatch) {
      req.targetBudgetM = Math.round(parseFloat(trMatch[1].replace(',', '.')));
      collected.budget = true;
      detectedNotes.push(`ngân sách ~${trMatch[1]} triệu`);
      changed = true;
    } else if (activeQuestionKey === 'budget') {
      const bareBudget = lower.match(/(\d+(?:[.,]\d+)?)/);
      if (bareBudget) {
        const num = parseFloat(bareBudget[1].replace(',', '.'));
        req.targetBudgetM = num <= 40 ? Math.round(num * 1000) : Math.round(num);
        collected.budget = true;
        const lbl = req.targetBudgetM >= 1000
          ? `${(req.targetBudgetM / 1000).toFixed(1).replace('.', ',').replace(',0', '')} tỷ`
          : `${req.targetBudgetM} triệu`;
        detectedNotes.push(`ngân sách ~${lbl}`);
        changed = true;
      }
    }

    // 7. Materials & Lighting (for Stage 02+ live edits)
    if (this.state.currentStage >= 2) {
      if (lower.includes('đá') || lower.includes('marble')) {
        ext.facadeMaterial = 'Đá';
        const targetPart = this.state.studio.selectedPart || 'facade';
        const isWhite = lower.includes('trắng') || lower.includes('marble');
        this.applyPartMaterial(
          targetPart,
          {
            materialId: isWhite ? 'marble-calacatta' : 'stone-travertine',
            colorHex: isWhite ? '#F3F0EA' : '#D8CAB6',
            roughness: isWhite ? 0.24 : 0.68,
          },
          'Chỉnh vật liệu đá qua chat'
        );
        changed = true;
      } else if (lower.includes('gỗ')) {
        ext.facadeMaterial = 'Gỗ';
        const targetPart = this.state.studio.selectedPart || 'facade';
        this.applyPartMaterial(
          targetPart,
          { materialId: 'wood-oak', colorHex: '#C59A6C', roughness: 0.54 },
          'Chỉnh vật liệu gỗ qua chat'
        );
        changed = true;
      } else if (lower.includes('gạch')) {
        ext.facadeMaterial = 'Gạch';
        const targetPart = this.state.studio.selectedPart || 'facade';
        this.applyPartMaterial(
          targetPart,
          { materialId: 'brick-arch', colorHex: '#B6785D', roughness: 0.82 },
          'Chỉnh vật liệu gạch qua chat'
        );
        changed = true;
      } else if (lower.includes('bê tông')) {
        const targetPart = this.state.studio.selectedPart || 'walls';
        this.applyPartMaterial(
          targetPart,
          { materialId: 'concrete-raw', colorHex: '#9A9EA3', roughness: 0.86 },
          'Chỉnh bề mặt bê tông qua chat'
        );
        changed = true;
      }

      if (lower.includes('ban đêm') || lower.includes('đèn đêm')) {
        this.updateStudio({ lightingMode: 'night' });
        changed = true;
      } else if (lower.includes('hoàng hôn')) {
        this.updateStudio({ lightingMode: 'sunset' });
        changed = true;
      } else if (lower.includes('ban ngày')) {
        this.updateStudio({ lightingMode: 'daylight' });
        changed = true;
      }
    }

    if (changed || houseChanged) {
      if (houseChanged && req.houseTypeId && HOUSE_TYPOLOGY_DEFAULTS[req.houseTypeId]) {
        const defaults = HOUSE_TYPOLOGY_DEFAULTS[req.houseTypeId];
        if (!widthMatch && !crossMatch && !areaOnlyMatch && activeQuestionKey !== 'dimensions') {
          req.landWidth = defaults.landWidth;
          req.landLength = defaults.landLength;
        }
        if (!tretLauMatch && !floorMatch && activeQuestionKey !== 'floors') {
          req.floors = defaults.floors;
        }
        if (!spMatchedRoof) {
          ext.roofType = defaults.roofType;
        }
        ext.generated3DHash = null;
        ext.generated2DHash = null;
      }

      const isCustomUpload = this.state.selectedDesignTemplate?.source === 'custom-upload';
      const floorText = req.floors === 1 && houseTypeLabel.includes('cấp 4') ? '' : ` ${req.floors} tầng`;
      const title = `${houseTypeLabel}${floorText} ${req.style.toLowerCase()}`.trim();
      this.setState({
        selectedTemplateId: isCustomUpload ? null : (req.houseTypeId || this.state.selectedTemplateId),
        requirements: req,
        exterior: ext,
        projectTitle: title,
        ...(houseChanged
          ? {
              cadfabric: {
                ...this.state.cadfabric,
                active: false,
                bundle: null,
                preferGlb: false,
              },
            }
          : {}),
        stage1Flow: {
          ...prevFlow,
          detectedHouseTypeLabel: houseTypeLabel,
          hasRecognizedHouse: prevFlow.hasRecognizedHouse || collected.houseType,
          collected,
          introKey: houseChanged ? (prevFlow.introKey || 1) + 1 : prevFlow.introKey || 1,
        },
      });

      if (isCustomUpload && this.state.selectedDesignTemplate) {
        const curTpl = this.state.selectedDesignTemplate;
        const customTitle = `${curTpl.shortName || curTpl.name} ${req.landWidth}×${req.landLength}m`.trim();
        this.setState({
          selectedTemplateId: null,
          projectTitle: customTitle,
          selectedDesignTemplate: {
            ...curTpl,
            houseType: req.houseTypeId || curTpl.houseType,
            houseTypeLabel: houseTypeLabel || curTpl.houseTypeLabel,
            metadata: {
              ...(curTpl.metadata || {}),
              observedFloors: req.floors || curTpl.metadata?.observedFloors || 1,
            },
          },
        });
      } else if (houseChanged && req.houseTypeId && this.state.selectedDesignTemplate?.houseType !== req.houseTypeId) {
        const ranked = filterAndRankDesignTemplates(req, { houseType: req.houseTypeId, chipId: 'all' });
        const matchTpl =
          ranked.items.find((d) => d.houseType === req.houseTypeId) ||
          filterAndRankDesignTemplates(req, { houseType: 'all', chipId: 'all' }).items[0];
        if (matchTpl) {
          const requestedRoof = ext.roofType;
          this.selectStage1DesignTemplate(matchTpl.id, { preserveEdits: false });
          if (spMatchedRoof && requestedRoof) {
            this.setState({
              exterior: { ...this.state.exterior, roofType: requestedRoof },
            });
          }
        }
      }
    }

    return { changed, houseChanged, detectedNotes, collected, houseTypeLabel };
  }

  /**
   * Builds a concise, natural, ONE-question-at-a-time ChatGPT-style response for Stage 01.
   */
  _buildStage1ChatReply(parsed, timeLabel) {
    const req = this.state.requirements;
    const flow = this.state.stage1Flow || {};
    const c = flow.collected || {};
    const houseLabel = flow.detectedHouseTypeLabel || 'Nhà phố';
    const area = Math.round(req.landWidth * req.landLength);
    const budgetStr =
      req.targetBudgetM >= 1000
        ? `${(req.targetBudgetM / 1000).toFixed(1).replace('.', ',').replace(',0', '')} tỷ`
        : `${req.targetBudgetM} triệu`;

    const nextStep = !c.houseType
      ? 'houseType'
      : !c.dimensions
      ? 'dimensions'
      : !c.floors
      ? 'floors'
      : !c.bedrooms
      ? 'bedrooms'
      : !c.style
      ? 'style'
      : !c.budget
      ? 'budget'
      : 'confirm';

    this.setState({
      stage1Flow: {
        ...this.state.stage1Flow,
        currentQuestionKey: nextStep,
        specsConfirmed: nextStep === 'confirm' ? true : this.state.stage1Flow.specsConfirmed,
        choiceMode: nextStep === 'confirm' ? 'choosing' : this.state.stage1Flow.choiceMode,
      },
    });

    if (nextStep === 'houseType') {
      return {
        id: `msg_a_${Date.now().toString(36)}`,
        role: 'assistant',
        actionKey: 's1-q-houseType',
        text: 'Bạn muốn thiết kế loại nhà nào?',
        quickPills: [
          { type: 's1-reply', label: 'Nhà phố', value: 'Nhà phố' },
          { type: 's1-reply', label: 'Biệt thự', value: 'Biệt thự' },
          { type: 's1-reply', label: 'Nhà cấp 4', value: 'Nhà cấp 4' },
          { type: 's1-reply', label: 'Nhà vườn', value: 'Nhà vườn' },
          { type: 's1-reply', label: 'Shophouse', value: 'Shophouse' },
        ],
        attachments: [],
        timeLabel,
      };
    }

    if (nextStep === 'dimensions') {
      return {
        id: `msg_a_${Date.now().toString(36)}`,
        role: 'assistant',
        actionKey: 's1-q-dimensions',
        text: 'Kích thước khu đất của bạn là bao nhiêu?',
        quickPills: [
          { type: 's1-reply', label: '5 × 8 m', value: '5 × 8 m' },
          { type: 's1-reply', label: '5 × 15 m', value: '5 × 15 m' },
          { type: 's1-reply', label: '5 × 20 m', value: '5 × 20 m' },
          { type: 's1-reply', label: '8 × 15 m', value: '8 × 15 m' },
        ],
        attachments: [],
        timeLabel,
      };
    }

    if (nextStep === 'floors') {
      return {
        id: `msg_a_${Date.now().toString(36)}`,
        role: 'assistant',
        actionKey: 's1-q-floors',
        text: 'Bạn muốn xây bao nhiêu tầng?',
        quickPills: [
          { type: 's1-reply', label: '1 tầng', value: '1 tầng' },
          { type: 's1-reply', label: '2 tầng', value: '2 tầng' },
          { type: 's1-reply', label: '3 tầng', value: '3 tầng' },
          { type: 's1-reply', label: '4 tầng', value: '4 tầng' },
        ],
        attachments: [],
        timeLabel,
      };
    }

    if (nextStep === 'bedrooms') {
      return {
        id: `msg_a_${Date.now().toString(36)}`,
        role: 'assistant',
        actionKey: 's1-q-bedrooms',
        text: 'Gia đình bạn cần bao nhiêu phòng ngủ?',
        quickPills: [
          { type: 's1-reply', label: '2 phòng ngủ', value: '2 phòng ngủ' },
          { type: 's1-reply', label: '3 phòng ngủ', value: '3 phòng ngủ' },
          { type: 's1-reply', label: '4 phòng ngủ', value: '4 phòng ngủ' },
          { type: 's1-reply', label: '5 phòng ngủ', value: '5 phòng ngủ' },
        ],
        attachments: [],
        timeLabel,
      };
    }

    if (nextStep === 'style') {
      return {
        id: `msg_a_${Date.now().toString(36)}`,
        role: 'assistant',
        actionKey: 's1-q-style',
        text: 'Bạn thích phong cách kiến trúc nào?',
        quickPills: [
          { type: 's1-reply', label: 'Hiện đại', value: 'Hiện đại' },
          { type: 's1-reply', label: 'Tối giản', value: 'Tối giản' },
          { type: 's1-reply', label: 'Nhiệt đới', value: 'Nhiệt đới' },
          { type: 's1-reply', label: 'Tân cổ điển', value: 'Tân cổ điển' },
        ],
        attachments: [],
        timeLabel,
      };
    }

    if (nextStep === 'budget') {
      return {
        id: `msg_a_${Date.now().toString(36)}`,
        role: 'assistant',
        actionKey: 's1-q-budget',
        text: 'Ngân sách dự kiến khoảng bao nhiêu?',
        quickPills: [
          { type: 's1-reply', label: '1,2 tỷ', value: '1,2 tỷ' },
          { type: 's1-reply', label: '1,8 tỷ', value: '1,8 tỷ' },
          { type: 's1-reply', label: '2,5 tỷ', value: '2,5 tỷ' },
          { type: 's1-reply', label: '3,5 tỷ', value: '3,5 tỷ' },
        ],
        attachments: [],
        timeLabel,
      };
    }

    // All core parameters collected -> transition smoothly to choosing 2D design image
    return {
      id: `msg_a_${Date.now().toString(36)}`,
      role: 'assistant',
      actionKey: 's1-choose-mode',
      text: `Đã chốt: ${houseLabel} ${req.floors} tầng · ${req.landWidth} × ${req.landLength}m (${area}m²) · ${req.bedrooms} PN · ${req.style} · ~${budgetStr}.\nBạn muốn chọn mẫu có sẵn hay thiết kế theo ý tưởng riêng?`,
      choiceButtons: [
        {
          id: 'template',
          label: 'Chọn mẫu có sẵn',
          sub: 'Xem các mẫu phù hợp trong thư viện',
        },
        {
          id: 'custom',
          label: 'Thiết kế theo ý tưởng riêng',
          sub: 'Mô tả hoặc gửi ảnh tham khảo của bạn',
        },
      ],
      attachments: [],
      timeLabel,
    };
  }

  submitPrompt(onStartDesign) {
    const trimmed = this.state.prompt.trim();
    const currentTemplate = this.getCurrentTemplate();
    const explicitSelected = HOUSE_TEMPLATES.find((t) => t.id === this.state.selectedTemplateId) || null;
    const activeHouseTemplate =
      explicitSelected || (!currentTemplate?.isDefaultHero ? currentTemplate : null);

    if (!trimmed && this.state.attachments.length === 0 && !explicitSelected) {
      return null;
    }

    const finalText =
      trimmed ||
      activeHouseTemplate?.suggestedPrompt ||
      activeHouseTemplate?.name ||
      DEFAULT_HOME_HERO.suggestedPrompt;
    const selectedTemplate = activeHouseTemplate;
    const preservedAttachments = this.state.attachments.map((item) => ({
      id: item.id,
      name: item.name,
      kind: item.kind,
      mimeType: item.mimeType,
      size: item.size,
      previewUrl: item.previewUrl,
    }));

    const isFirstPrompt = this.state.viewMode === 'home';
    const timeLabel = nowTimeLabel();
    const selTplForUpload = this.state.selectedDesignTemplate;
    const hasUploadedRefs =
      (this._uploadedReferenceImages?.length || 0) > 0 ||
      Boolean(
        selTplForUpload &&
          (selTplForUpload.isCustomUpload ||
            selTplForUpload.source === 'custom-upload' ||
            String(selTplForUpload.templateId || '').startsWith('custom-'))
      ) ||
      preservedAttachments.some((a) => a.kind === 'image');

    const isCustomUploadTpl = Boolean(
      selTplForUpload &&
        (selTplForUpload.isCustomUpload ||
          selTplForUpload.source === 'custom-upload' ||
          String(selTplForUpload.templateId || '').startsWith('custom-'))
    );

    const isStage1TemplateMode =
      !isFirstPrompt &&
      this.state.currentStage === 1 &&
      this.state.stage1Flow?.choiceMode === 'template' &&
      Boolean(this.state.selectedDesignTemplate) &&
      !isCustomUploadTpl &&
      !hasUploadedRefs;

    const isStage1ChatGathering =
      (isFirstPrompt && !hasUploadedRefs) ||
      (!isFirstPrompt &&
        this.state.currentStage === 1 &&
        this.state.stage1Flow?.choiceMode !== 'template' &&
        this.state.stage1Flow?.choiceMode !== 'custom');

    const isStage23DMode =
      !isFirstPrompt && this.state.currentStage === 2 && this.state.exterior?.phase === '3d';

    const isLiveCfTextChat =
      !isFirstPrompt &&
      Boolean(this.state.cadfabric?.active) &&
      Boolean(this.state.cadfabric?.projectId) &&
      this.state.currentStage >= 2 &&
      Boolean(finalText) &&
      preservedAttachments.length === 0;

    let parsedResult = { changed: false, houseChanged: false, detectedNotes: [] };
    if (!isStage1TemplateMode && !isStage23DMode && !isLiveCfTextChat) {
      parsedResult = this.applyNaturalLanguagePrompt(finalText, {
        selectedTemplate: isFirstPrompt ? selectedTemplate : null,
        activeQuestionKey: this.state.stage1Flow?.currentQuestionKey || null,
      });
    }
    const req = this.state.requirements;
    const stageMeta = WORKFLOW_STAGES[this.state.currentStage - 1];

    const userMsg = {
      id: `msg_u_${Date.now().toString(36)}`,
      role: 'user',
      text: finalText,
      templateName: isFirstPrompt ? selectedTemplate?.name || null : null,
      attachments: preservedAttachments,
      preferences: { ...this.state.preferences },
      timeLabel,
    };

    let assistantMsg = null;
    let triggerCustomStage2 = false;
    let triggerStage2Edit = false;
    let triggerStage4ChatEdit = null;
    let triggerHeavyTaskPrompt = null;
    let triggerConceptLlmConsult = false;

    const lowerAll = finalText.toLowerCase();
    const isHeavyRedesignPrompt =
      !isFirstPrompt &&
      this.state.currentStage >= 2 &&
      [
        'toàn bộ kiến trúc',
        'thiết kế lại toàn bộ',
        'đổi toàn bộ',
        'thay đổi toàn bộ',
        'dựng lại toàn bộ',
        'mô hình bim chi tiết',
        'tính toán lại kết cấu',
        'phân tích kết cấu chuyên sâu',
        'thiết kế lại mep',
        'render chất lượng cao',
        'render 4k',
        'xuất nhiều bản vẽ',
      ].some((kw) => lowerAll.includes(kw));

    if (isHeavyRedesignPrompt) {
      triggerHeavyTaskPrompt = finalText;
      assistantMsg = null;
    } else if (isLiveCfTextChat) {
      assistantMsg = null;
    } else if ((isFirstPrompt || this.state.currentStage === 1) && hasUploadedRefs) {
      const houseLbl = this.state.stage1Flow?.detectedHouseTypeLabel || (req.floors === 1 ? 'Nhà vườn cấp 4' : 'Nhà tùy chỉnh');
      const syncedTitle = `${houseLbl} tùy chỉnh ${req.floors} tầng ${req.landWidth}×${req.landLength}m`;
      const curSelTpl = this.state.selectedDesignTemplate;
      this.setState({
        selectedTemplateId: null,
        projectTitle: syncedTitle,
        exterior: {
          ...this.state.exterior,
          source: 'custom-upload',
          customPrompt: finalText || this.state.exterior?.customPrompt || '',
          previewLabel: `Ảnh tham khảo người dùng · ${syncedTitle}`,
        },
        ...(curSelTpl
          ? {
              selectedDesignTemplate: {
                ...curSelTpl,
                source: 'custom-upload',
                isCustomUpload: true,
                name: `${syncedTitle} (Ảnh người dùng)`,
                shortName: syncedTitle,
                houseType: req.houseTypeId || curSelTpl.houseType,
                houseTypeLabel: houseLbl,
                metadata: {
                  ...(curSelTpl.metadata || {}),
                  observedFloors: req.floors,
                  style: req.style || curSelTpl.metadata?.style || 'Hiện đại',
                },
              },
            }
          : {}),
        stage1Flow: {
          ...this.state.stage1Flow,
          specsConfirmed: true,
          choiceMode: 'custom',
          filterHouseType: 'all',
          filterChip: 'all',
          showDecompPanel: true,
        },
        workflowTrack: {
          ...(this.state.workflowTrack || {}),
          entryTrack: 'concept',
          activeTrack: 'concept',
        },
      });
      // Delegate directly to LLM Concept Consultation so user can freely customize materials/style/interior by prompt!
      triggerConceptLlmConsult = true;
      assistantMsg = null;
    } else if (isStage1ChatGathering || (this.state.currentStage === 1 && !isStage1TemplateMode) || (this.state.currentStage === 2 && this.state.exterior?.phase === '2d')) {
      const lowerText = finalText.toLowerCase();
      if (!isFirstPrompt && (lowerText.includes('chọn mẫu') || lowerText.includes('xem mẫu'))) {
        this.setState({
          stage1Flow: {
            ...this.state.stage1Flow,
            specsConfirmed: true,
            choiceMode: 'choosing',
          },
        });
        assistantMsg = {
          id: `msg_a_${Date.now().toString(36)}`,
          role: 'assistant',
          actionKey: 's1-choose-mode',
          text: 'Bạn muốn chọn mẫu có sẵn hay thiết kế theo ý tưởng riêng?',
          choiceButtons: [
            {
              id: 'template',
              label: 'Chọn mẫu có sẵn',
              sub: 'Xem các mẫu phù hợp trong thư viện',
            },
            {
              id: 'custom',
              label: 'Thiết kế theo ý tưởng riêng',
              sub: 'Mô tả hoặc gửi ảnh tham khảo của bạn',
            },
          ],
          attachments: [],
          timeLabel,
        };
      } else {
        // LLM-first concept consultation for Exterior -> Interior customization
        triggerConceptLlmConsult = true;
        assistantMsg = null;
      }
    } else if (isStage1TemplateMode) {
      const parsed = parseTemplateChatModifications(finalText);
      if (parsed && parsed.appliedDescriptions.length > 0) {
        this.applyStage1TemplateBatchEdits(parsed.edits, parsed.appliedDescriptions);
      } else {
        this.applyStage1TemplateBatchEdits({}, [finalText]);
      }
      triggerConceptLlmConsult = true;
      assistantMsg = null;
    } else if (this.state.currentStage === 2 && this.state.exterior?.phase === '3d') {
      const s2Outcome = this.evaluateStage2ChatPrompt(finalText);
      if (s2Outcome.isMajor) {
        assistantMsg = {
          id: `msg_a_${Date.now().toString(36)}`,
          role: 'assistant',
          actionKey: `s2-major-check-${s2Outcome.changeId}`,
          text: s2Outcome.text,
          actionButtons: [
            {
              id: 'apply-major',
              label: 'Đồng ý áp dụng thay đổi',
              actionType: 's2-apply-major-edit',
              highlight: true,
            },
            {
              id: 'cancel-major',
              label: 'Giữ nguyên hiện tại',
              actionType: 's2-cancel-major-edit',
            },
          ],
          attachments: [],
          timeLabel,
        };
      } else {
        assistantMsg = {
          id: `msg_a_${Date.now().toString(36)}`,
          role: 'assistant',
          text: s2Outcome.text,
          actionCta: !this.state.exterior?.confirmed
            ? {
                label: 'Xác nhận ngoại thất & ước tính ngân sách',
                actionType: 's2-confirm-exterior',
                highlight: true,
              }
            : null,
          attachments: [],
          timeLabel,
        };
      }
    } else if (this.state.currentStage === 4 && !isFirstPrompt) {
      triggerStage4ChatEdit = finalText;
      assistantMsg = null;
    } else {
      const chatOutcome = aiService.evaluateStageChat({
        prompt: finalText,
        stageId: this.state.currentStage,
        state: this.state,
        budget: this.getComputedBudget(),
        boq: this.getComputedBOQ(),
      });
      if (chatOutcome.statePatch && Object.keys(chatOutcome.statePatch).length > 0) {
        this.pushUndo(`Cập nhật qua chat · GĐ ${String(this.state.currentStage).padStart(2, '0')}`);
        this.setState(chatOutcome.statePatch);
      }
      let finalReply = chatOutcome.replyText;
      if (chatOutcome.appliedNotes?.length > 0) {
        const updatedBudget = this.getComputedBudget();
        const req = this.state.requirements || {};
        const budgetText = updatedBudget
          ? `${(updatedBudget.minM / 1000).toFixed(2).replace('.', ',')} – ${(updatedBudget.maxM / 1000).toFixed(2).replace('.', ',')} tỷ đ (${updatedBudget.totalFloorArea} m² sàn)`
          : `${req.landWidth || 5}×${req.landLength || 20}m · ${req.floors || 3} tầng`;
        finalReply = `Đã cập nhật theo yêu cầu của bạn: ${chatOutcome.appliedNotes.join('; ')}. Toàn bộ dữ liệu dự án (${req.landWidth || 5}×${req.landLength || 20}m, ${req.floors || 3} tầng) và dự toán hiện tại (${budgetText}) đã được đồng bộ.`;
      }

      assistantMsg = {
        id: `msg_a_${Date.now().toString(36)}`,
        role: 'assistant',
        text: finalReply,
        cta: chatOutcome.cta || null,
        attachments: [],
        timeLabel,
      };
      if (chatOutcome.markStaleFromStage || parsedResult.changed) {
        this.markDownstreamStale(chatOutcome.markStaleFromStage || this.state.currentStage);
        if (this.state.cadfabric?.active) {
          this.queueCadFabricWebSync({ resyncArchitecture: true });
        }
      }
    }

    const draft = {
      id: `draft_${Date.now().toString(36)}`,
      prompt: finalText,
      selectedTemplateId: selectedTemplate?.id || null,
      selectedTemplateName: selectedTemplate?.name || null,
      attachments: preservedAttachments,
      preferences: { ...this.state.preferences },
      createdAt: new Date().toISOString(),
    };

    const startingFreshProject =
      isFirstPrompt &&
      (this.state.messages.some((m) => m.role === 'user') || Boolean(this.state.cadfabric?.active));
    if (startingFreshProject && !isMockBackendMode()) {
      projectPersistenceService.saveProjectNow(this.state).catch(() => {});
    }
    const targetProjectCode = startingFreshProject
      ? `ARC-${Math.floor(100000 + Math.random() * 899999)}`
      : this.state.projectCode || `ARC-${Math.floor(100000 + Math.random() * 899999)}`;
    const nextProjectTitle = startingFreshProject
      ? `${selectedTemplate?.name || 'Nhà phố'} ${req.landWidth || 5}×${req.landLength || 18}m`
      : this.state.projectTitle;

    const baseMessages = startingFreshProject
      ? []
      : this.state.messages.map((m) =>
          m.role === 'assistant' && m.quickPills && !m.resolved ? { ...m, resolved: true } : m
        );

    const lastUserMsg = [...baseMessages].reverse().find((m) => m.role === 'user');
    const isDuplicateSubmit =
      !isFirstPrompt &&
      lastUserMsg &&
      lastUserMsg.text === finalText &&
      (lastUserMsg.attachments?.length || 0) === preservedAttachments.length &&
      baseMessages.length - baseMessages.lastIndexOf(lastUserMsg) <= 2 &&
      lastUserMsg.timeLabel === timeLabel &&
      preservedAttachments.length === 0 &&
      !triggerStage4ChatEdit &&
      !triggerCustomStage2 &&
      !triggerStage2Edit;

    const nextMessages = isDuplicateSubmit
      ? baseMessages
      : assistantMsg
      ? [...baseMessages, userMsg, assistantMsg]
      : [...baseMessages, userMsg];

    this.setState({
      prompt: '',
      attachments: [],
      messages: nextMessages,
      savedDraft: draft,
      selectedTemplateId: hasUploadedRefs ? null : (selectedTemplate?.id || null),
      ...(isFirstPrompt
        ? {
            projectCode: targetProjectCode,
            projectTitle: nextProjectTitle,
            currentStage: 1,
            stageMode: 'editing',
            activeTopNav: 'chat',
            ...(startingFreshProject
              ? {
                  completedStages: [],
                  staleStages: [],
                  undoStack: [],
                  redoStack: [],
                }
              : {}),
            ...(this.state.cadfabric?.active
              ? {
                  cadfabric: {
                    active: false,
                    projectId: null,
                    rev: 'rev1',
                    bundle: null,
                    preferGlb: false,
                  },
                }
              : {}),
          }
        : {}),
      isAutoPlaying: false,
      activeCardId: null,
      isAuthOpen: false,
      isMenuOpen: false,
    });

    if (isFirstPrompt && !isMockBackendMode()) {
      projectPersistenceService
        .saveProjectNow(this.state)
        .then(() => this.refreshSavedProjects())
        .catch(() => {});
    }

    if (typeof onStartDesign === 'function') {
      onStartDesign(draft);
    }

    return {
      draft,
      isFirstPrompt,
      triggerConceptLlmConsult,
      triggerCustomStage2,
      triggerStage2Edit,
      triggerStage4ChatEdit,
      triggerHeavyTaskPrompt,
      customPrompt: finalText,
      attachments: preservedAttachments,
    };
  }

  postAddFloorConfirmPrompt() {
    const curFloors = Number(this.state.requirements?.floors) || 3;
    if (curFloors >= 7) {
      this.showToast('Đã đạt số tầng tối đa cho cấu hình nhà phố (7 tầng).');
      return;
    }
    const nextFloors = curFloors + 1;
    this.addAssistantMessage(
      `Bạn muốn thêm Tầng ${nextFloors} (tăng quy mô từ ${curFloors} tầng lên ${nextFloors} tầng)? Thay đổi này sẽ cập nhật lại thông số công trình và dự toán ngân sách liên quan.`,
      {
        actionKey: `s4-add-floor-confirm-${nextFloors}`,
        actionButtons: [
          { id: 'confirm-add-floor', label: `Đồng ý thêm Tầng ${nextFloors}`, actionType: 's4-confirm-add-floor', highlight: true },
          { id: 'cancel-add-floor', label: 'Giữ nguyên', actionType: 's4-cancel-add-floor' },
        ],
      }
    );
  }

  confirmAddFloor() {
    const req = this.state.requirements;
    const curFloors = Number(req?.floors) || 3;
    if (curFloors >= 7) return;
    this.pushUndo(`Thêm Tầng ${curFloors + 1}`);
    const syncedFp = ensureFloorplanModel(this.state.floorplan, req);
    const nextFp = appendFloorToFloorplan(syncedFp);
    const nextFloors = nextFp.floors.length;

    const nextStale = Array.from(new Set([...this.state.staleStages, 3, 5, 6, 7, 8, 9, 10]));
    this.setState({
      requirements: { ...req, floors: nextFloors },
      floorplan: nextFp,
      staleStages: nextStale,
    });
    if (this.state.cadfabric?.active) {
      this.queueCadFabricWebSync({ resyncArchitecture: true, delayMs: 80 });
    }
    this.addAssistantMessage(
      `Đã thêm Tầng ${nextFloors} đồng bộ trục cầu thang & kỹ thuật. Dự toán Giai đoạn 03 và các bước 05–10 đã được đánh dấu cần cập nhật.`,
      {
        metaLine: `✓ Quy mô mới: ${nextFloors} tầng · ${(req.landWidth * req.landLength * nextFloors).toFixed(0)} m² sàn`,
      }
    );
  }

  async refreshTrashedProjects() {
    if (isMockBackendMode()) return [];
    const res = await projectPersistenceService.listTrash();
    const items = res?.ok && Array.isArray(res.items) ? res.items : [];
    this.setState({ trashedProjects: items });
    return items;
  }

  async restoreTrashedProject(trashId) {
    if (!trashId) return false;
    const opKey = `restore:${trashId}`;
    if (this._busyProjectOps.has(opKey)) return false;
    this._busyProjectOps.add(opKey);
    try {
      const res = await projectPersistenceService.restoreFromTrash(trashId);
      if (!res?.ok) {
        this.showToast(res?.error || 'Không thể khôi phục dự án.');
        return false;
      }
      projectPersistenceService.clearDeletedMarker?.(res.project?.projectCode);
      await this.refreshSavedProjects();
      this.showToast(`Đã khôi phục dự án #${res.project?.projectCode || ''}`);
      return true;
    } finally {
      this._busyProjectOps.delete(opKey);
    }
  }

  async refreshSavedProjects() {
    if (isMockBackendMode()) return [];
    this.refreshTrashedProjects().catch(() => {});
    const res = await projectPersistenceService.listProjects();
    if (res?.ok && Array.isArray(res.projects)) {
      this.setState({ savedProjects: res.projects });
      return res.projects;
    }
    return this.state.savedProjects || [];
  }

  async createNewWorkspaceProject({ houseTypeId = 'nha-pho', title = '' } = {}) {
    if (!isMockBackendMode() && this.state.messages.length > 0) {
      await projectPersistenceService.saveProjectNow(this.state).catch(() => {});
    }

    const defaults = HOUSE_TYPOLOGY_DEFAULTS[houseTypeId] || HOUSE_TYPOLOGY_DEFAULTS['nha-pho'];
    const tplMeta = HOUSE_TEMPLATES.find((t) => t.id === houseTypeId) || HOUSE_TEMPLATES[0];
    const nextReq = {
      houseTypeId: tplMeta.id,
      landWidth: defaults.landWidth,
      landLength: defaults.landLength,
      floors: defaults.floors,
      bedrooms: defaults.bedrooms,
      style: 'Hiện đại',
      targetBudgetM: 1800,
      purpose: 'Nhà ở gia đình',
      holoModelId: defaults.holoModelId || HOLOGRAPHIC_MODELS[0].id,
    };

    let newCode = `ARC-${Math.floor(100000 + Math.random() * 899999)}`;
    const nextTitle = title || `${tplMeta.name} ${nextReq.landWidth}×${nextReq.landLength}m`;
    if (!isMockBackendMode()) {
      const created = await projectPersistenceService.createProject({
        projectTitle: nextTitle,
        houseTypeId: tplMeta.id,
        houseTypeLabel: tplMeta.name,
        previewImageUrl: tplMeta.imageWebpSmall || '',
        landWidth: nextReq.landWidth,
        landLength: nextReq.landLength,
        floors: nextReq.floors,
        bedrooms: nextReq.bedrooms,
        style: nextReq.style,
        purpose: nextReq.purpose,
        targetBudgetM: nextReq.targetBudgetM,
      });
      if (created?.ok && created.project?.projectCode) {
        newCode = created.project.projectCode;
      }
    }

    const freshFp = generateFloorplanFromRequirements(nextReq);
    const freshInterior = {};
    INTERIOR_ROOMS.forEach((r) => {
      freshInterior[r.id] = cloneDeep(r.defaultItems);
    });

    this.clearUploadedReferenceImages();
    this.setState({
      viewMode: 'workspace',
      activeTopNav: 'chat',
      projectCode: newCode,
      projectTitle: nextTitle,
      currentStage: 1,
      completedStages: [],
      staleStages: [],
      stageMode: 'editing',
      designProgress: 0,
      designStepIndex: 0,
      rightViewTab: '3d',
      selectedTemplateId: tplMeta.id,
      selectedDesignTemplate: null,
      messages: [],
      undoStack: [],
      redoStack: [],
      requirements: nextReq,
      floorplan: freshFp,
      interior: {
        ...this.state.interior,
        activeRoomId: 'living',
        selectedItemId: 'it-sofa',
        roomsItems: freshInterior,
      },
      exterior: {
        ...this.state.exterior,
        phase: '2d',
        confirmed: false,
        source: 'template',
        previewTemplateId: null,
        previewImageUrl: tplMeta.image || tplMeta.imageWebpSmall || null,
        previewLabel: tplMeta.name,
        roofType: defaults.roofType || 'Mái bằng hiện đại',
        generated2DHash: null,
        generated3DHash: null,
      },
      cadfabric: {
        active: false,
        projectId: null,
        rev: 'rev1',
        bundle: null,
        preferGlb: false,
      },
      stage1Flow: {
        ...this.state.stage1Flow,
        specsConfirmed: false,
        choiceMode: null,
        previewTemplateId: null,
        detectedHouseTypeLabel: tplMeta.name,
        hasRecognizedHouse: true,
        currentQuestionKey: 'houseType',
        collected: {
          houseType: true,
          dimensions: false,
          floors: false,
          bedrooms: false,
          style: false,
          budget: false,
        },
      },
      studio: {
        ...this.state.studio,
        modifiedParts: {},
        lastAiSynthesis: null,
        awaitingAiSynthesis: false,
        aiSynthesisPercent: 0,
        aiSynthesisMessage: '',
        isBuilding3D: false,
        buildPercent: 100,
      },
      boqOptimized: false,
      docs: {
        activeCategory: 'all',
        reviewStatus: 'pending',
        previewDocId: null,
        previewZoom: 1,
        dossierMode: 'agent_qa',
        dossierJobRunning: false,
        dossierJobStatusText: '',
        selectedSheetCode: 'KT-02',
        sheetPreviewUrl: '',
        sheetPreviewMeta: null,
        sheetRefineInstruction: '',
      },
    });

    this.selectHouseTypeClassification(tplMeta.id);
    this.setState({
      projectCode: newCode,
      projectTitle: nextTitle,
    });
    this.setState({
      versions: [
        {
          id: `ver-init-${Date.now().toString(36)}`,
          label: 'Phương án gốc v1.0',
          stage: 1,
          time: nowTimeLabel(),
          estimateLabel: '1,80 tỷ đ',
          snapshot: this._captureSnapshot(),
        },
      ],
    });
    this.addAssistantMessage('Bạn muốn thiết kế loại nhà nào?', {
      actionKey: 's1-q-houseType',
      quickPills: [
        { type: 's1-reply', label: 'Nhà phố', value: 'Nhà phố' },
        { type: 's1-reply', label: 'Biệt thự', value: 'Biệt thự' },
        { type: 's1-reply', label: 'Nhà cấp 4', value: 'Nhà cấp 4' },
        { type: 's1-reply', label: 'Nhà vườn', value: 'Nhà vườn' },
        { type: 's1-reply', label: 'Shophouse', value: 'Shophouse' },
      ],
    });

    if (!isMockBackendMode()) {
      await projectPersistenceService.saveProjectNow(this.state).catch(() => {});
      await this.refreshSavedProjects();
    }
    this.showToast(`Đã tạo dự án mới #${newCode}`);
    return newCode;
  }

  _cancelAllPersistTimers() {
    if (this._cfSqlSaveTimer) {
      clearTimeout(this._cfSqlSaveTimer);
      this._cfSqlSaveTimer = null;
    }
    if (this._persistTimer) {
      clearTimeout(this._persistTimer);
      this._persistTimer = null;
    }
    if (this._cfWebSyncTimer) {
      clearTimeout(this._cfWebSyncTimer);
      this._cfWebSyncTimer = null;
    }
    projectPersistenceService.cancelPendingSync?.();
  }

  async openSavedWorkspaceProject(projectCode, { skipSaveCurrent = false } = {}) {
    if (!projectCode) return false;
    this._cancelAllPersistTimers();
    if (!skipSaveCurrent && this._workspaceDirty && !isMockBackendMode() && this.state.projectCode && this.state.projectCode !== projectCode && this.state.messages.length > 0) {
      await projectPersistenceService.saveProjectNow(this.state).catch(() => {});
    }

    const res = await projectPersistenceService.fetchProject(projectCode);
    if (!res?.ok || !res.snapshot) {
      this.showToast(res?.error || `Không tìm thấy dữ liệu dự án #${projectCode}`);
      return false;
    }

    const snap = res.snapshot;
    const isAuthed = this.isAuthenticated();
    const safeStage = isAuthed
      ? Math.max(1, Math.min(10, Number(snap.currentStage) || 1))
      : Math.max(1, Math.min(2, Number(snap.currentStage) || 1));
    const bundleReq = res.bundle?.requirements || {};
    const nextReq = { ...this.state.requirements, ...(snap.requirements || {}), ...bundleReq };
    const nextExt = { ...this.state.exterior, ...(snap.exterior || {}) };
    if (
      isAuthed &&
      hasExisting3DModel({
        ...snap,
        exterior: nextExt,
        cadfabric: { bundle: res.bundle },
      })
    ) {
      nextExt.phase = '3d';
      nextExt.generated3DHash = nextExt.generated3DHash || `saved-${projectCode}`;
    }
    if (!isAuthed && nextExt.phase === '3d') nextExt.phase = '2d';

    const targetCfId = snap.cadfabricRef?.projectId || res.project?.cadfabricProjectId || res.bundle?.project?.id || null;
    const targetRev = snap.cadfabricRef?.rev || res.project?.activeRev || res.bundle?.project?.rev || 'rev1';
    const hasSovGlb = Boolean(
      res.bundle?.assets?.gauntlet?.sovereignGlbUrl ||
      String(res.bundle?.assets?.glbUrl || '').includes('sovereign_scene.glb')
    );
    const shouldActivateGlb = Boolean(snap.cadfabricRef?.preferGlb || hasSovGlb);

    try {
      const urlCf = new URLSearchParams(window.location.search || '').get('cadfabric') || '';
      if (urlCf && urlCf !== targetCfId) {
        window.history.replaceState(null, '', '/');
      }
    } catch {
      // ignore history errors
    }

    this.setState({
      viewMode: 'workspace',
      activeTopNav: 'chat',
      stageMode: 'editing',
      designProgress: 100,
      projectCode: snap.projectCode || projectCode,
      projectTitle: snap.projectTitle || res.project?.projectTitle || res.bundle?.project?.name || this.state.projectTitle,
      currentStage: safeStage,
      completedStages: Array.isArray(snap.completedStages) ? snap.completedStages : [1],
      staleStages: Array.isArray(snap.staleStages) ? snap.staleStages : [],
      rightViewTab: snap.rightViewTab || '3d',
      selectedTemplateId: snap.selectedTemplateId ?? this.state.selectedTemplateId,
      selectedDesignTemplate: snap.selectedDesignTemplate ?? null,
      stage1Flow: { ...this.state.stage1Flow, ...(snap.stage1Flow || {}) },
      requirements: nextReq,
      exterior: nextExt,
      budget: { ...this.state.budget, ...(snap.budget || {}) },
      floorplan: (() => {
        if (res.bundle?.floorplan) return res.bundle.floorplan;
        const fp = ensureFloorplanModel(snap.floorplan || this.state.floorplan, nextReq);
        const s4Done = Array.isArray(snap.completedStages) && snap.completedStages.includes(4);
        if (!s4Done) {
          fp.designedFloors = [];
          fp.allFloorsCompleted = false;
        }
        return fp;
      })(),
      bim: {
        ...this.state.bim,
        ...(snap.bim || {}),
        params: { ...this.state.bim.params, ...(snap.bim?.params || {}) },
      },
      interior: { ...this.state.interior, ...(snap.interior || {}) },
      structure: { ...this.state.structure, ...(snap.structure || {}) },
      mep: { ...this.state.mep, ...(snap.mep || {}) },
      boqOptimized: Boolean(snap.boqOptimized),
      docs: { ...this.state.docs, ...(snap.docs || {}) },
      studio: {
        ...this.state.studio,
        ...(snap.studio || {}),
        partMaterials: { ...this.state.studio.partMaterials, ...(snap.studio?.partMaterials || {}) },
        modifiedParts: snap.studio?.modifiedParts || {},
        lastAiSynthesis: snap.studio?.lastAiSynthesis || null,
        awaitingAiSynthesis: false,
        isBuilding3D: false,
      },
      messages: Array.isArray(snap.messages) ? snap.messages : [],
      versions: Array.isArray(snap.versions) && snap.versions.length > 0 ? snap.versions : this.state.versions,
      cadfabric: {
        active: Boolean(res.bundle),
        projectId: targetCfId,
        rev: targetRev,
        bundle: res.bundle || null,
        preferGlb: shouldActivateGlb,
      },
    }, { skipPersist: true });

    if (res.bundle) {
      this.hydrateCadFabricBackendSession(res.bundle, {
        activateGlb: shouldActivateGlb,
        stageId: safeStage,
        skipPersist: true,
      });
    }
    this._workspaceDirty = false;
    if (res.project?.projectCode && res.project?.updatedAt) {
      projectPersistenceService.setServerUpdatedAt?.(res.project.projectCode, res.project.updatedAt);
      const ms = Date.parse(res.project.updatedAt);
      if (Number.isFinite(ms)) this._localSnapshotUpdatedAtMs = ms;
    }
    projectPersistenceService.writeLocalSnapshotOnly?.(this.state, res.project?.updatedAt || null);
    await this.refreshSavedProjects();
    this.showToast(`Đã mở dự án #${projectCode} — ${this.state.projectTitle}`);
    return true;
  }

  async duplicateSavedWorkspaceProject(projectCode) {
    const code = projectCode || this.state.projectCode;
    if (!code) return null;
    const opKey = `dup:${code}`;
    if (this._busyProjectOps.has(opKey)) return null;
    this._busyProjectOps.add(opKey);
    try {
      if (code === this.state.projectCode && !isMockBackendMode()) {
        await projectPersistenceService.saveProjectNow(this.state).catch(() => {});
      }
      const res = await projectPersistenceService.duplicateProject(code);
      if (!res?.ok || !res.project) {
        this.showToast(res?.error || 'Không thể nhân bản dự án.');
        return null;
      }
      const nextList = [
        res.project,
        ...(this.state.savedProjects || []).filter((p) => p.projectCode !== res.project.projectCode),
      ];
      this.setState({ savedProjects: nextList });
      await this.refreshSavedProjects();
      this.showToast(`Đã nhân bản dự án sang mã #${res.project.projectCode}`);
      return res.project;
    } finally {
      this._busyProjectOps.delete(opKey);
    }
  }

  async deleteSavedWorkspaceProject(projectCode) {
    if (!projectCode) return false;
    const opKey = `del:${projectCode}`;
    if (this._busyProjectOps.has(opKey)) return false;
    this._busyProjectOps.add(opKey);
    this._cancelAllPersistTimers();
    projectPersistenceService.cancelPendingSync?.(projectCode);
    try {
      const res = await projectPersistenceService.deleteProject(projectCode);
      if (!res?.ok) {
        projectPersistenceService.clearDeletedMarker?.(projectCode);
        this.showToast(res?.error || 'Không thể xóa dự án.');
        return false;
      }
      const optimisticList = (this.state.savedProjects || []).filter((p) => p.projectCode !== projectCode);
      this.setState({ savedProjects: optimisticList });
      const list = await this.refreshSavedProjects();
      this.showToast(`Đã chuyển dự án #${projectCode} vào Thùng rác — khôi phục được trong 7 ngày`);
      if (projectCode === this.state.projectCode) {
        projectPersistenceService.clearSnapshot?.();
        const nextProj = (list || []).find((p) => p.projectCode !== projectCode);
        if (nextProj) {
          await this.openSavedWorkspaceProject(nextProj.projectCode, { skipSaveCurrent: true });
        } else {
          this.setState({
            activeTopNav: 'projects',
            currentStage: 1,
            completedStages: [],
            staleStages: [],
            stageMode: 'editing',
            designProgress: 0,
            projectCode: `ARC-${Math.floor(100000 + Math.random() * 899999)}`,
            projectTitle: 'Nhà phố 3 tầng hiện đại',
            messages: [],
            versions: [],
            undoStack: [],
            redoStack: [],
            cadfabric: {
              active: false,
              projectId: null,
              rev: 'rev1',
              bundle: null,
              preferGlb: false,
            },
            exterior: {
              ...this.state.exterior,
              phase: '2d',
              confirmed: false,
              generated2DHash: null,
              generated3DHash: null,
            },
          });
        }
      }
      return true;
    } finally {
      this._busyProjectOps.delete(opKey);
    }
  }
}

export const architectStore = new ArchitectStore();
