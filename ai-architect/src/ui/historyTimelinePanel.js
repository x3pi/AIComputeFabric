/**
 * Pure HTML renderers & helpers for 1-Click AI History Rollback & Checkpoint Diff.
 * Zero DOM globals so it runs cleanly in both browser and Node unit tests.
 */

function escapeHtml(text) {
  return String(text ?? '')
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;');
}

export function isAiAuthoredTx(tx) {
  if (!tx || typeof tx !== 'object') return false;
  const actor = String(tx.actor || '').toLowerCase();
  const source = String(tx.source || '').toLowerCase();
  if (actor.includes('ai') || actor.includes('agent')) return true;
  if (source.includes('ai') || source.includes('parametric') || source === 'chat' || source === 'mcp') return true;
  return false;
}

export function formatHistoryActorBadge(tx) {
  if (isAiAuthoredTx(tx)) {
    return { label: '🤖 AI Agent', kind: 'ai' };
  }
  return { label: '👤 Người dùng', kind: 'user' };
}

/**
 * Find the applied transaction immediately preceding the latest applied AI-authored tx.
 * Enables 1-click "Quay về trước lượt AI" rollback.
 */
export function findPreviousBeforeAiTxUid(transactions = [], currentTxUid = null) {
  const applied = (Array.isArray(transactions) ? transactions : []).filter(
    (t) => t && t.status === 'applied' && t.txUid
  );
  if (applied.length < 2) return null;

  // Locate current position (transactions from SQLite may be newest-first or oldest-first)
  const sortedNewestFirst = [...applied].sort((a, b) => Number(b.id || 0) - Number(a.id || 0));
  const curIdx = currentTxUid
    ? Math.max(0, sortedNewestFirst.findIndex((t) => t.txUid === currentTxUid))
    : 0;
  const latestAiIdx = sortedNewestFirst.findIndex((t, idx) => idx >= curIdx && isAiAuthoredTx(t));
  if (latestAiIdx < 0) return null;
  const prev = sortedNewestFirst[latestAiIdx + 1];
  return prev?.txUid || null;
}

export function renderHistoryRollbackBar(cfHistory = null) {
  const txs = Array.isArray(cfHistory?.transactions) ? cfHistory.transactions : [];
  const prevAiTxUid = findPreviousBeforeAiTxUid(txs, cfHistory?.currentTxUid || null);
  const canUndo = Boolean(cfHistory?.canUndo);
  const canRedo = Boolean(cfHistory?.canRedo);
  const canRollbackPrevAi = Boolean(prevAiTxUid || canUndo);

  return `
    <div class="history-tx-actions" style="display:flex;gap:6px;margin-bottom:8px;flex-wrap:wrap;align-items:center;">
      <button type="button" class="studio-mini-chip" data-ws-undo ${!canUndo ? 'disabled' : ''}>↶ Undo</button>
      <button type="button" class="studio-mini-chip" data-ws-redo ${!canRedo ? 'disabled' : ''}>↷ Redo</button>
      <button
        type="button"
        class="studio-mini-chip is-accent"
        data-cf-rollback-prev-ai="${escapeHtml(prevAiTxUid || '')}"
        ${!canRollbackPrevAi ? 'disabled' : ''}
        title="Khôi phục tức thì về trạng thái ngay trước lượt chỉnh sửa gần nhất của AI"
      >⏮ Quay về trước lượt AI</button>
      <button type="button" class="studio-mini-chip" data-cf-refresh-history title="Tải lại lịch sử SQLite">↻</button>
    </div>
  `;
}

function renderMetricPills(tx) {
  const m = tx?.metrics && typeof tx.metrics === 'object' ? tx.metrics : {};
  const pills = [];
  if (typeof m.delta_cost_vnd === 'number' && m.delta_cost_vnd !== 0) {
    const sign = m.delta_cost_vnd > 0 ? '+' : '−';
    const mVnd = (Math.abs(m.delta_cost_vnd) / 1e6).toFixed(1).replace('.', ',');
    pills.push(`${sign}${mVnd} tr đ`);
  }
  if (typeof m.louver_linear_m === 'number') {
    pills.push(`Lam ${m.louver_linear_m} md`);
  }
  if (typeof m.tile_count === 'number') {
    pills.push(`${m.tile_count} ngói`);
  }
  if (typeof m.steel_framing_kg === 'number') {
    pills.push(`${m.steel_framing_kg} kg thép`);
  }
  if (!pills.length) return '';
  return `<div class="history-metric-pills" style="display:flex;gap:4px;flex-wrap:wrap;margin-top:3px;">${pills
    .map((p) => `<span class="doc-fmt-tag">${escapeHtml(p)}</span>`)
    .join('')}</div>`;
}

export function renderHistoryTimelineList(cfHistory = null, { compact = false, maxItems = 12 } = {}) {
  const txList = Array.isArray(cfHistory?.transactions) ? cfHistory.transactions : [];
  const currentTxUid = cfHistory?.currentTxUid || null;
  if (!txList.length) {
    return `<p class="cf-empty-note" style="font-size:11px;opacity:0.75;margin:4px 0;">Chưa có giao dịch chỉnh sửa nào trong project_history.sqlite.</p>`;
  }

  const rowCls = compact ? 'studio-ver-item' : 'history-tx-row';
  const btnCls = compact ? 'studio-mini-chip' : 'mini-ghost-btn';

  return txList
    .slice(0, maxItems)
    .map((tx) => {
      const badge = formatHistoryActorBadge(tx);
      const isCurrent = tx.txUid === currentTxUid;
      const canRb = !isCurrent && tx.status === 'applied';
      const canDiff = Boolean(currentTxUid && tx.txUid && tx.txUid !== currentTxUid);
      const ts = compact
        ? String(tx.createdAt || '').slice(11, 19)
        : String(tx.createdAt || '').slice(0, 19).replace('T', ' ');
      return `
        <div class="${rowCls} ${isCurrent ? 'is-current' : ''}">
          <div>
            <strong>${escapeHtml((tx.summaryVi && tx.summaryVi[0]) || tx.prompt || tx.txUid)}</strong>
            <span class="history-badge-status is-${escapeHtml(badge.kind)}">${escapeHtml(badge.label)} · ${escapeHtml(tx.status)} · ${escapeHtml(ts)}</span>
            ${renderMetricPills(tx)}
          </div>
          <div style="display:flex;gap:4px;align-items:center;flex-shrink:0;">
            ${canDiff ? `<button type="button" class="${btnCls}" data-cf-tx-diff="${escapeHtml(tx.txUid)}" title="So sánh với mốc hiện tại">Δ</button>` : ''}
            ${
              canRb
                ? `<button type="button" class="${btnCls}" data-cf-tx-rollback="${escapeHtml(tx.txUid)}">${compact ? 'Quay về' : 'Quay về mốc này'}</button>`
                : isCurrent
                ? `<span class="doc-fmt-tag">${compact ? 'Hiện tại' : 'Mốc hiện tại'}</span>`
                : ''
            }
          </div>
        </div>
      `;
    })
    .join('');
}
