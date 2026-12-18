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
import { renderStage07, renderStage10 } from '../src/ui/stages/renderStage06To10.js';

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
