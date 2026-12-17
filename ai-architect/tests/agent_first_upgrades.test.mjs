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
