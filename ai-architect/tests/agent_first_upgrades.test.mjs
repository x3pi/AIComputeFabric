import test from 'node:test';
import assert from 'node:assert/strict';

import {
  findPreviousBeforeAiTxUid,
  formatHistoryActorBadge,
  isAiAuthoredTx,
  renderHistoryRollbackBar,
  renderHistoryTimelineList,
} from '../src/ui/historyTimelinePanel.js';
import { renderGameToolRails } from '../src/studio/studioToolbar.js';
import { renderStage07, renderStage08, renderStage10 } from '../src/ui/stages/renderStage06To10.js';

test('historyTimelinePanel identifies AI vs user transactions and resolves 1-click rollback target', () => {
  const txs = [
    { id: 3, txUid: 'tx_3', status: 'applied', actor: 'ai_agent', source: 'parametric_smart_roof', summaryVi: ['Mái Thái'], metrics: { tile_count: 1425, steel_framing_kg: 973.3 }, createdAt: '2026-12-17T10:00:00Z' },
    { id: 2, txUid: 'tx_2', status: 'applied', actor: 'ai_chat', source: 'chat', summaryVi: ['Đổi lam chắn nắng'], metrics: { louver_linear_m: 22.6 }, createdAt: '2026-12-17T09:55:00Z' },
    { id: 1, txUid: 'tx_1', status: 'applied', actor: 'user', source: 'slider', summaryVi: ['Chỉnh chiều cao tầng'], createdAt: '2026-12-17T09:50:00Z' },
  ];

  assert.equal(isAiAuthoredTx(txs[0]), true);
  assert.equal(isAiAuthoredTx(txs[2]), false);
  assert.equal(formatHistoryActorBadge(txs[0]).kind, 'ai');
  assert.equal(formatHistoryActorBadge(txs[2]).kind, 'user');
  assert.equal(findPreviousBeforeAiTxUid(txs, 'tx_3'), 'tx_2');

  const cfHist = { currentTxUid: 'tx_3', canUndo: true, canRedo: false, transactions: txs };
  const barHtml = renderHistoryRollbackBar(cfHist);
  assert.ok(barHtml.includes('data-cf-rollback-prev-ai="tx_2"'));

  const listHtml = renderHistoryTimelineList(cfHist, { compact: false });
  assert.ok(listHtml.includes('1425 ngói'));
  assert.ok(listHtml.includes('22.6 md'));
  assert.ok(listHtml.includes('data-cf-tx-rollback="tx_2"'));
  assert.ok(listHtml.includes('data-cf-tx-diff="tx_2"'));
});

test('renderGameToolRails enables Undo/Redo when SQLite cfHistory has canUndo/canRedo even if local undoStack is empty', () => {
  const mockState = {
    currentStage: 2,
    undoStack: [],
    redoStack: [],
    bim: { measureMode: false },
    studio: { activeTool: 'orbit', compareMode: false },
  };
  const htmlDisabled = renderGameToolRails(mockState, { canUndo: false, canRedo: false });
  assert.match(htmlDisabled, /data-studio-tool="undo"[\s\S]*?disabled/);

  const htmlEnabled = renderGameToolRails(mockState, { canUndo: true, canRedo: true });
  const undoMatch = htmlEnabled.match(/<button[^>]*data-studio-tool="undo"[\s\S]*?<\/button>/);
  const redoMatch = htmlEnabled.match(/<button[^>]*data-studio-tool="redo"[\s\S]*?<\/button>/);
  assert.ok(undoMatch && !undoMatch[0].includes('disabled'));
  assert.ok(redoMatch && !redoMatch[0].includes('disabled'));
});

test('renderStage10 renders multi-format direct download links and renderStage07 shows BBS sign-off status', () => {
  const baseState = {
    projectCode: 'AA-TEST',
    projectTitle: 'Nhà phố Test',
    requirements: { floors: 4, landWidth: 5.5, landLength: 16.0 },
    structure: { selectedComponent: 'mong', visibleLayers: { mong: true }, concreteGrade: 'M250', steelGrade: 'CB400-V', foundationType: 'bang' },
    studio: { viewerMode: 'studio3d' },
    docs: { activeCategory: 'all', reviewStatus: 'pending' },
    cadfabric: {
      active: true,
      projectId: 'aa-test',
      rev: 'rev1',
      bundle: {
        project: {
          structuralBbsStatus: { approved: false, draftBarsCount: 11 },
          constructionReadiness: { verdict: 'READY_FOR_ENGINEER_SIGN_OFF', readiness_score_100: 96, parity: { checked_tables: 6 } },
        },
        assets: {
          deliverables: [
            {
              id: 'doc-mep',
              docCategory: 'mep',
              title: 'Hồ sơ MEP (Điện E100 · ĐHKK M100 · Nước P100)',
              pages: '32 trang A3',
              size: '197 KB',
              summary: 'MEP A3 PDF + DXF',
              formats: ['PDF', 'DXF'],
              downloads: [
                { format: 'PDF', label: 'Hồ sơ MEP A3 PDF', url: '/api/cadfabric/projects/aa-test/asset?path=mep.pdf&download=1', size: '197 KB' },
                { format: 'DXF', label: 'Bản vẽ MEP DXF', url: '/api/cadfabric/projects/aa-test/asset?path=mep.dxf&download=1', size: '84 KB' },
              ],
            },
          ],
        },
      },
    },
  };
  const budget = { midM: 2500, items: [{ min: 450, max: 520 }] };

  const html10 = renderStage10(baseState, budget);
  assert.ok(html10.includes('doc-fmt-tag is-downloadable'));
  assert.ok(html10.includes('↓ PDF'));
  assert.ok(html10.includes('↓ DXF'));

  const html07Prelim = renderStage07(baseState, budget);
  assert.ok(html07Prelim.includes('data-s7-export-handoff'));
  assert.ok(html07Prelim.includes('data-s7-toggle-bbs-form'));
  assert.ok(html07Prelim.includes('SƠ BỘ:'));

  const approvedState = structuredClone(baseState);
  approvedState.cadfabric.bundle.project.structuralBbsStatus = {
    approved: true,
    approverName: 'KS. Trần Minh Quân',
    approvalId: 'CCHN-009911',
    totalNetMassKg: 4820.5,
  };
  const html07Approved = renderStage07(approvedState, budget);
  assert.ok(html07Approved.includes('ĐÃ PHÊ DUYỆT:'));
  assert.ok(html07Approved.includes('KS. Trần Minh Quân'));
  assert.ok(html07Approved.includes('4820.5 kg'));
});

test('deleteSavedWorkspaceProject cancels pending sync timers and skips saving deleted project on switch', async () => {
  const fs = await import('node:fs');
  const path = await import('node:path');
  const storeSrc = fs.readFileSync(path.resolve('src/state/store.js'), 'utf8');
  const platSrc = fs.readFileSync(path.resolve('src/services/platformServices.js'), 'utf8');
  assert.match(storeSrc, /async deleteSavedWorkspaceProject\(projectCode\)[\s\S]*?_cancelAllPersistTimers\(\)/);
  assert.match(storeSrc, /async deleteSavedWorkspaceProject\(projectCode\)[\s\S]*?openSavedWorkspaceProject\(nextProj\.projectCode,\s*\{\s*skipSaveCurrent:\s*true\s*\}\)/);
  assert.match(platSrc, /cancelPendingSync\(projectCode = null\)/);
  assert.match(platSrc, /recentlyDeletedProjectCodes\.has/);
});

test('syncAccountFromBackend resets unconfirmed guest drafts and Account Hub OTP login passes resetGuestWorkspace', async () => {
  const fs = await import('node:fs');
  const path = await import('node:path');
  const storeSrc = fs.readFileSync(path.resolve('src/state/store.js'), 'utf8');
  const wsCtrlSrc = fs.readFileSync(path.resolve('src/ui/workspaceController.js'), 'utf8');
  assert.match(storeSrc, /syncAccountFromBackend\(user,\s*\{\s*resetGuestWorkspace = false\s*\}\s*=\s*\{\}\)/);
  assert.match(storeSrc, /isUnconfirmedGuestDraft/);
  assert.match(wsCtrlSrc, /syncAccountFromBackend\(res\.user,\s*\{\s*resetGuestWorkspace:\s*true\s*\}\)/);
});

test('3-layer stale-overwrite protection: _workspaceDirty, skipPersist, server-wins boot, and baseUpdatedAt 409 handling', async () => {
  const fs = await import('node:fs');
  const path = await import('node:path');
  const storeSrc = fs.readFileSync(path.resolve('src/state/store.js'), 'utf8');
  const platSrc = fs.readFileSync(path.resolve('src/services/platformServices.js'), 'utf8');
  assert.match(storeSrc, /setState\(patch,\s*options\s*=\s*\{\}\)/);
  assert.match(storeSrc, /if\s*\(!options\?\.skipPersist\)\s*\{\s*this\._schedulePersist\(changedKeys\)/);
  assert.match(storeSrc, /this\._workspaceDirty\s*=\s*true/);
  assert.match(storeSrc, /if\s*\(!skipSaveCurrent\s*&&\s*this\._workspaceDirty/);
  assert.match(storeSrc, /_applyAuthoritativeServerSnapshot\(serverSnap/);
  assert.match(platSrc, /baseUpdatedAt/);
  assert.match(platSrc, /STALE_SNAPSHOT_CONFLICT/);
  assert.match(platSrc, /ai-architect:snapshot-conflict/);
});

test('renderStage10 renders Sovereign Dossier Console with 4 discipline cards, dual-layer score, Null!=0 holds & refine bar', () => {
  const state = {
    projectCode: 'AA-SOV-1526',
    projectTitle: 'Nhà phố Sovereign',
    requirements: { floors: 2, landWidth: 5.0, landLength: 15.5 },
    docs: { activeCategory: 'all', reviewStatus: 'pending', dossierMode: 'agent_qa', selectedSheetCode: 'P-06-02' },
    cadfabric: {
      active: true,
      projectId: 'aa-sov-1526',
      rev: 'rev1',
      bundle: {
        project: {
          dossierScorecard: {
            score_100: 100,
            visual_score_100: 95.5,
            combined_score_100: 99.1,
            dimensions: {
              KT: { score: 25, max_score: 25, ok: true },
              KC: { score: 25, max_score: 25, ok: true },
              MEP: { score: 20, max_score: 20, ok: true },
              DT: { score: 15, max_score: 15, ok: true },
            },
          },
          dossierParallelReport: {
            concurrency: { distinct_threads: 4, parallel_overlap_detected: true, speedup_ratio: 2.94, total_wall_s: 4.5 },
            agents: {
              KT: { ok: true, status: 'PASSED', sheet_count: 52, elapsed_s: 4.0, sheet_codes: ['KT-02'] },
              KC: { ok: true, status: 'PASSED', sheet_count: 33, elapsed_s: 3.6, sheet_codes: ['KC-04'] },
              MEP: { ok: true, status: 'PASSED', sheet_count: 51, elapsed_s: 3.0, sheet_codes: ['ME-01-03', 'P-06-02'] },
              DT: { ok: true, status: 'PASSED', sheet_count: 14, elapsed_s: 2.6, sheet_codes: ['DT-01'] },
            },
          },
          dossierVisualAudit: {
            mode: 'vlm_plus_pixel',
            visual_score_100: 95.5,
            per_discipline: { KT: 96, KC: 95, MEP: 94, DT: 97 },
            audited_sheets: [{ discipline: 'MEP', sheet_code: 'P-06-02', assetUrl: '/api/cadfabric/projects/p/asset?path=p.png', pixel_qa: { pixel_score_100: 98 } }],
            defects: [],
          },
          dossierArbitration: {
            ai_fixable_conflicts: [],
            engineer_signoff_holds: [{ code: 'STRUCTURAL_REBAR_UNSPECIFIED', message: 'Chờ KS ký BBS' }],
          },
        },
        assets: { deliverables: [] },
      },
    },
  };
  const budget = { midM: 1200, items: [] };
  const html = renderStage10(state, budget);
  assert.ok(html.includes('data-s10-sovereign-dossier-panel'));
  for (const disc of ['KT', 'KC', 'MEP', 'DT']) {
    assert.ok(html.includes(`data-s10-agent-card="${disc}"`));
  }
  assert.ok(html.includes('100/100'));
  assert.ok(html.includes('95.5/100'));
  assert.ok(html.includes('Cổng chờ Kỹ sư (Null != 0): <strong>1</strong>'));
  assert.ok(html.includes('data-s10-sheet-refine-btn'));
  assert.ok(html.includes('P-06-02'));
});

test('renderStage07 and renderStage08 expose concealed 3D display modes (xray, cutaway, realistic) and MEP installation zone filters', () => {
  const state = {
    projectCode: 'AA-CONCEALED-01',
    projectTitle: 'Nhà phố Đi Ngầm 3D',
    requirements: { floors: 3, landWidth: 5.0, landLength: 18.0 },
    studio: { viewerMode: 'studio3d', sectionCutRatio: 0.18 },
    structure: {
      visibleLayers: { mong: true, cot: true, dam: true, san: true, mai: true },
      concealedViewMode: 'cutaway',
      selectedComponent: 'cot',
      foundationType: 'bang',
      concreteGrade: 'M250',
      steelGrade: 'CB400-V',
      safetyAlert: null,
    },
    mep: {
      visibleSystems: { electric: true, lighting: true, waterSupply: true, waterDrain: true, hvac: true, other: true },
      concealedViewMode: 'xray',
      zoneFilter: 'inWallFloor',
      selectedDeviceId: 'mep-e1',
      clashChecked: true,
      clashesResolved: true,
    },
    cadfabric: { active: false },
  };
  const budget = { midM: 2100, items: [{ min: 420, max: 490 }] };

  const html07 = renderStage07(state, budget);
  assert.ok(html07.includes('data-s7-view-mode="xray"'));
  assert.ok(html07.includes('data-s7-view-mode="cutaway"'));
  assert.ok(html07.includes('data-s7-view-mode="realistic"'));
  assert.ok(html07.includes('data-coord-cut-ratio'));

  const html08 = renderStage08(state);
  assert.ok(html08.includes('data-s8-view-mode="xray"'));
  assert.ok(html08.includes('data-s8-view-mode="cutaway"'));
  assert.ok(html08.includes('data-s8-view-mode="realistic"'));
  for (const zf of ['all', 'underground', 'inWallFloor', 'ceilingShaft', 'exposed']) {
    assert.ok(html08.includes(`data-s8-zone-filter="${zf}"`));
  }
});

test('P0-P3 UX fixes: Stage 03 foundation IDs, Stage 05/10 parametric/sanity controls, abort button, and BFF/WS invariants', async () => {
  const { computeStage3EngineeringBreakdown } = await import('../src/studio/stage3BudgetHud.js');
  const { renderStage05 } = await import('../src/ui/stages/renderStage01To05.js');
  const { renderDesigningOverlay } = await import('../src/ui/stages/renderDesigningOverlay.js');
  const { cadfabricService } = await import('../src/cadfabric/cadfabricService.js');

  for (const fnName of ['subscribeJobStream', 'streamOrPollJob', 'fastRender', 'importDxf', 'auditDesignSanity']) {
    assert.equal(typeof cadfabricService[fnName], 'function', `cadfabricService.${fnName} should be a function`);
  }

  const baseState = {
    requirements: { landWidth: 5, landLength: 16, floors: 3 },
    exterior: { roofType: 'Mái bằng hiện đại', facadeMaterial: 'Đá' },
    bim: {
      activeGroupId: 'geometry',
      params: { floorHeight: 3.3 },
      visibleFloors: { 1: true, 2: true, 3: true },
    },
  };
  const cocHud = computeStage3EngineeringBreakdown({ ...baseState, structure: { foundationType: 'coc' } }, { midM: 1800 });
  const bangHud = computeStage3EngineeringBreakdown({ ...baseState, structure: { foundationType: 'bang' } }, { midM: 1800 });
  const donHud = computeStage3EngineeringBreakdown({ ...baseState, structure: { foundationType: 'don' } }, { midM: 1800 });
  const findFound = (res) => (res?.items || []).find((c) => c.id === 'foundation');
  assert.ok(findFound(cocHud).specNote.includes('Móng cọc'));
  assert.ok(findFound(bangHud).specNote.includes('Móng băng'));
  assert.ok(findFound(donHud).specNote.includes('Móng đơn'));
  assert.ok(findFound(cocHud).qty > findFound(bangHud).qty && findFound(bangHud).qty > findFound(donHud).qty);

  const html05 = renderStage05({
    ...baseState,
    cadfabric: { active: true, projectId: 'demo-proj', rev: 'rev1', bundle: {} },
    studio: { viewerMode: 'studio3d' },
  });
  assert.ok(html05.includes('data-s5-fast-render'));
  assert.ok(html05.includes('data-s5-vn-kit="louver"'));
  assert.ok(html05.includes('data-s5-vn-kit="roof"'));
  assert.ok(html05.includes('data-s5-vn-kit="gate"'));
  assert.ok(html05.includes('data-s5-vn-kit="kitchen"'));
  assert.ok(html05.includes('data-s5-sanity-audit'));

  const waitHtml = renderDesigningOverlay({
    currentStage: 2,
    designProgress: 25,
    requirements: { landWidth: 5, landLength: 16, floors: 3, bedrooms: 3, style: 'Hiện đại' },
    studio: { awaitingAiSynthesis: true, aiSynthesisPercent: 25, aiSynthesisMessage: 'Đang dựng...' },
  });
  assert.ok(waitHtml.includes('data-abort-3d-build'));

  const { readFileSync } = await import('node:fs');
  const wsSrc = readFileSync(new URL('../src/ui/workspaceController.js', import.meta.url), 'utf8');
  assert.ok(!wsSrc.includes('cadfabricService.streamOrPollJob('), 'workspaceController should use subscribeJobStream');
  assert.ok(!wsSrc.includes('els.wsStageScroll?.addEventListener'), 'BBS submit listener must target wsStageContent');
  assert.ok(wsSrc.includes('els.wsStageContent?.addEventListener(\'submit\''));
  assert.ok(wsSrc.includes('chatActionBtn.dataset.value'), 'consult-2d-quick-reply must reference chatActionBtn');
});

test('silent conflict auto-resolution: feasibility prompts suppressed, Stage 08 auto-resolves, BFF auto-chains clash/handover/sanity fixes', async () => {
  const { readFileSync } = await import('node:fs');
  const storeSrc = readFileSync(new URL('../src/state/store.js', import.meta.url), 'utf8');
  const routesSrc = readFileSync(new URL('../server/routes/cadfabricV2Routes.ts', import.meta.url), 'utf8');
  const wsSrc = readFileSync(new URL('../src/ui/workspaceController.js', import.meta.url), 'utf8');

  assert.ok(!storeSrc.includes("actionKey: 'pre-design-feasibility-gate'"), 'must not show pre-design conflict prompt');
  assert.ok(routesSrc.includes('if (autoResolve && beforeClashCount > 0)'), 'BFF clash-check must auto-resolve');
  assert.ok(routesSrc.includes('if (autoFix && hasAiBlockers)'), 'BFF handover/audit must auto-fix AI blockers');
  assert.ok(routesSrc.includes("req.body?.autoRepair !== false"), 'BFF sanity/audit must default autoRepair=true');
  assert.ok(wsSrc.includes('autoResolvedMepKeys'), 'Stage 08 must auto-resolve clashes in background');
  assert.ok(wsSrc.includes('autoFixedHandoverKeys'), 'Stage 10 must auto-fix AI handover drift in background');

  const html08Unresolved = renderStage08({
    projectCode: 'AA-MEP-AUTO',
    projectTitle: 'Auto Clash Fix',
    requirements: { floors: 2, landWidth: 5, landLength: 16 },
    mep: {
      visibleSystems: { electric: true, lighting: true, waterSupply: true, waterDrain: true, hvac: true, other: true },
      concealedViewMode: 'xray',
      zoneFilter: 'all',
      clashChecked: false,
      clashesResolved: false,
    },
    cadfabric: { active: true, projectId: 'demo', bundle: { mepClashes: [{ id: 'C1', title: 'Beam hit' }] } },
  });
  assert.ok(!html08Unresolved.includes('data-s8-resolve-clash'), 'must not require manual resolve button');
  assert.ok(!html08Unresolved.includes('Beam hit'), 'must not expose raw clash error list to user');
});

test('3-lane RPC pool, opt-in autoSovereign, live 3D preview overlay & fast delta apply invariants', async () => {
  const { readFileSync } = await import('node:fs');
  const rpcSrc = readFileSync(new URL('../server/cadfabricRpc.ts', import.meta.url), 'utf8');
  const authSrc = readFileSync(new URL('../server/authMiddleware.ts', import.meta.url), 'utf8');
  const aiRoutesSrc = readFileSync(new URL('../server/routes/aiArchitectRoutes.ts', import.meta.url), 'utf8');
  const storeSrc = readFileSync(new URL('../src/state/store.js', import.meta.url), 'utf8');
  const engineSrc = readFileSync(new URL('../src/studio/house3DEngine.js', import.meta.url), 'utf8');
  const wsSrc = readFileSync(new URL('../src/ui/workspaceController.js', import.meta.url), 'utf8');

  assert.ok(rpcSrc.includes("type WorkerKind = 'fast' | 'interactive' | 'heavy'"));
  assert.ok(rpcSrc.includes('const INTERACTIVE_CMDS = new Set'));
  assert.ok(rpcSrc.includes('const BATCH_GPU_CMDS = new Set'));
  assert.ok(authSrc.includes('meta?.payload?.autoSovereign === true'));
  assert.ok(aiRoutesSrc.includes('payload?.autoSovereign === true'));
  assert.ok(storeSrc.includes('setStudioPreviewOverlay(overlay)'));
  assert.ok(storeSrc.includes('setLastEditFeedback(feedback)'));
  assert.ok(storeSrc.includes('sourceStage: Number(s.currentStage) || 2'));
  assert.ok(engineSrc.includes('state.studio?.previewOverlay?.blueprint3d'));
  assert.ok(wsSrc.includes('studio-preview-hud-bar'));
  assert.ok(wsSrc.includes('studio-edit-feedback-pill'));
  assert.ok(wsSrc.includes('rebuildIfc: cur.currentStage === 5'));
});

test('Phase 2 UX & perf: AbortController coalescing, delta bundle merge, Stage 04 3D PiP & Stage 01 3D massing', async () => {
  const { readFileSync } = await import('node:fs');
  const svcSrc = readFileSync(new URL('../src/cadfabric/cadfabricService.js', import.meta.url), 'utf8');
  const storeSrc = readFileSync(new URL('../src/state/store.js', import.meta.url), 'utf8');
  const fpSrc = readFileSync(new URL('../src/floorplan/floorplanStudioController.js', import.meta.url), 'utf8');
  const s1Src = readFileSync(new URL('../src/ui/stages/renderStage01To05.js', import.meta.url), 'utf8');
  const wsSrc = readFileSync(new URL('../src/ui/workspaceController.js', import.meta.url), 'utf8');

  assert.ok(svcSrc.includes('abortableJsonRequest'));
  assert.ok(svcSrc.includes("bundleMode = 'delta'"));
  assert.ok(storeSrc.includes('mergeCadFabricDeltaPatch(patch)'));
  assert.ok(fpSrc.includes('computeCorridorClearanceMm'));
  assert.ok(fpSrc.includes('data-s4-pip-header'));
  assert.ok(fpSrc.includes('_schedulePip3DSync'));
  assert.ok(s1Src.includes('track-toggle-3d-massing'));
  assert.ok(wsSrc.includes('isStage1Massing3D'));
});
